import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import create_app
from app.config import IndexConfig, Settings
from app.documents import chunk_documents, load_documents
from app.llm.openai_client import AssistantMessage, ToolCall
from tests.fakes import FakeChatModel


def _no_llm(_model):
    raise AssertionError("Bu istekte LLM çağrılmamalıydı.")


class RouteTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.docs = root / "docs"
        self.docs.mkdir()
        self.doc = self.docs / "a.md"
        self.doc.write_text(
            "# A Belgesi\n\nTicket için POST /v1/tickets kullanın.\n",
            encoding="utf-8",
        )
        self.data = root / "data"
        self.settings = Settings(
            docs_dir=self.docs,
            data_dir=self.data,
            openai_model="test-model",
            index=IndexConfig(chunk_max_words=500),
        )
        self.chunk_id = chunk_documents(
            load_documents(self.docs), self.settings.index
        )[0].chunk_id

    def tearDown(self):
        self._tmp.cleanup()

    def _analysis_response(self, fact="Ticket için POST /v1/tickets kullanılır."):
        payload = {
            "doc_type": "api",
            "headings": ["A Belgesi"],
            "version": None,
            "key_facts": [{"fact": fact, "chunk_ids": [self.chunk_id]}],
        }
        return AssistantMessage(content=json.dumps(payload, ensure_ascii=False))

    def _analysis_files(self):
        directory = self.data / "analyses"
        return sorted(directory.glob("*.json")) if directory.exists() else []

    def test_index_page_is_turkish_and_builds_local_index(self):
        app = create_app(settings=self.settings, chat_model_factory=_no_llm)
        response = app.test_client().get("/")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertIn("Belgeleri yeniden işle", page)
        self.assertIn("İndeks durumu", page)
        self.assertTrue((self.data / "search_index.json").exists())

    def test_rebuild_button(self):
        app = create_app(settings=self.settings, chat_model_factory=_no_llm)
        response = app.test_client().post("/index/rebuild", follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("İndeks yeniden işlendi", response.get_data(as_text=True))

    def test_document_page_renders_without_llm(self):
        app = create_app(settings=self.settings, chat_model_factory=_no_llm)
        response = app.test_client().get("/documents/a.md")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Belge Anlama Ajanı", response.get_data(as_text=True))

    def test_documents_page_does_not_trigger_paid_analysis(self):
        app = create_app(settings=self.settings, chat_model_factory=_no_llm)
        response = app.test_client().get("/documents")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._analysis_files(), [])

    def test_documents_page_lists_chunks_with_line_ranges(self):
        app = create_app(settings=self.settings, chat_model_factory=_no_llm)
        page = app.test_client().get("/documents").get_data(as_text=True)
        self.assertIn("Belgeler ve parçalar", page)
        self.assertIn("satır 3-3", page)
        self.assertIn("Ticket için POST /v1/tickets kullanın.", page)

    def test_search_trial_area_shows_query_and_source_cards(self):
        app = create_app(settings=self.settings, chat_model_factory=_no_llm)
        page = app.test_client().get("/search?q=ticket&k=3").get_data(as_text=True)
        self.assertIn("Arama denemesi", page)
        self.assertIn("Sorgu: <code>ticket</code>", page)
        self.assertIn("Benzerlik:", page)
        self.assertIn("Ticket için POST /v1/tickets kullanın.", page)
        self.assertIn(self.chunk_id, page)

    def test_search_trial_area_reports_empty_result(self):
        app = create_app(settings=self.settings, chat_model_factory=_no_llm)
        page = app.test_client().get("/search?q=zzzz&k=3").get_data(as_text=True)
        self.assertIn("sonuç bulunamadı", page)

    def test_search_trial_area_reports_limits(self):
        app = create_app(settings=self.settings, chat_model_factory=_no_llm)
        client = app.test_client()
        long_query = client.get("/search?q=" + "a" * 501).get_data(as_text=True)
        self.assertIn("en fazla 500", long_query)
        invalid_k = client.get("/search?q=ticket&k=abc").get_data(as_text=True)
        self.assertIn("k tam sayı olmalı", invalid_k)

    def test_ask_without_api_key_shows_turkish_error(self):
        app = create_app(settings=self.settings)
        with mock.patch.dict(os.environ):
            os.environ.pop("OPENAI_API_KEY", None)
            response = app.test_client().post("/ask", data={"question": "ticket"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("OPENAI_API_KEY", response.get_data(as_text=True))

    def test_ask_with_fake_model_returns_sources(self):
        responses = [
            AssistantMessage(
                content=None,
                tool_calls=(
                    ToolCall(
                        id="c1",
                        name="belge_ara",
                        arguments='{"sorgu":"ticket"}',
                    ),
                ),
            ),
            AssistantMessage(
                content=json.dumps(
                    {
                        "cevap": "POST /v1/tickets kullanın [1].",
                        "kaynak_kimlikleri": [1],
                        "kanit_yeterli": True,
                        "kanit_yeterliligi": "API referansı doğrudan eşleşti.",
                    },
                    ensure_ascii=False,
                )
            ),
        ]
        app = create_app(
            settings=self.settings,
            chat_model_factory=lambda model: FakeChatModel(list(responses)),
        )
        response = app.test_client().post(
            "/ask", data={"question": "Ticket nasıl oluşturulur?"}
        )
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertIn("Kaynaklar", page)
        self.assertIn("[1]", page)
        self.assertIn("Kanıt yeterli", page)

    def test_ask_insufficient_evidence_shows_status(self):
        responses = [
            AssistantMessage(
                content=None,
                tool_calls=(
                    ToolCall(
                        id="c1",
                        name="belge_ara",
                        arguments='{"sorgu":"zzzz"}',
                    ),
                ),
            ),
            AssistantMessage(
                content=json.dumps(
                    {
                        "cevap": "Verilen belgelerde yeterli bilgi bulunamadı.",
                        "kaynak_kimlikleri": [],
                        "kanit_yeterli": False,
                        "kanit_yeterliligi": "Eşleşen kaynak bulunamadı.",
                    },
                    ensure_ascii=False,
                )
            ),
        ]
        app = create_app(
            settings=self.settings,
            chat_model_factory=lambda model: FakeChatModel(list(responses)),
        )
        page = app.test_client().post(
            "/ask", data={"question": "Bilinmeyen konu nedir?"}
        ).get_data(as_text=True)
        self.assertIn("Kanıt yetersiz", page)
        self.assertIn("Verilen belgelerde yeterli bilgi bulunamadı.", page)

    def test_analyze_with_fake_model_shows_real_api_state(self):
        app = create_app(
            settings=self.settings,
            chat_model_factory=lambda model: FakeChatModel(
                [self._analysis_response()]
            ),
        )
        response = app.test_client().post(
            "/documents/a.md/analyze", follow_redirects=True
        )
        page = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Gerçek API sonucu", page)
        self.assertIn("Temel bilgiler", page)
        self.assertIn("Ticket için POST /v1/tickets kullanılır.", page)
        self.assertEqual(len(self._analysis_files()), 1)

    def test_saved_analysis_is_reused_without_model_call(self):
        calls = []

        def factory(model):
            calls.append(model)
            return FakeChatModel([self._analysis_response()])

        app = create_app(settings=self.settings, chat_model_factory=factory)
        client = app.test_client()
        client.post("/documents/a.md/analyze")
        self.assertEqual(len(calls), 1)

        response = client.post("/documents/a.md/analyze", follow_redirects=True)
        self.assertEqual(len(calls), 1)
        self.assertIn(
            "kayıtlı analiz yeniden kullanıldı",
            response.get_data(as_text=True),
        )

        page = client.get("/documents/a.md").get_data(as_text=True)
        self.assertIn("Kayıtlı sonuç", page)
        self.assertNotIn("Gerçek API sonucu", page)

    def test_force_reanalysis_calls_model_again(self):
        calls = []

        def factory(model):
            calls.append(model)
            return FakeChatModel([self._analysis_response()])

        app = create_app(settings=self.settings, chat_model_factory=factory)
        client = app.test_client()
        client.post("/documents/a.md/analyze")
        client.post("/documents/a.md/analyze", data={"force": "1"})
        self.assertEqual(len(calls), 2)

    def test_invalid_model_output_shows_error_and_saves_nothing(self):
        invalid = AssistantMessage(content="geçersiz json")
        app = create_app(
            settings=self.settings,
            chat_model_factory=lambda model: FakeChatModel([invalid, invalid]),
        )
        response = app.test_client().post(
            "/documents/a.md/analyze", follow_redirects=True
        )
        page = response.get_data(as_text=True)
        self.assertIn("Hata.", page)
        self.assertIn("düzeltme denemesi", page)
        self.assertEqual(self._analysis_files(), [])

    def test_stale_analysis_is_not_shown_as_current(self):
        app = create_app(
            settings=self.settings,
            chat_model_factory=lambda model: FakeChatModel(
                [self._analysis_response()]
            ),
        )
        client = app.test_client()
        client.post("/documents/a.md/analyze", follow_redirects=True)

        self.doc.write_text("# A Belgesi\n\nBelge değişti.\n", encoding="utf-8")
        page = client.get("/documents/a.md").get_data(as_text=True)
        self.assertIn("Eski analiz kullanılmıyor", page)
        self.assertNotIn('<span class="badge ok">Gerçek API sonucu</span>', page)
        self.assertNotIn('<span class="badge">Kayıtlı sonuç</span>', page)

    def test_analysis_text_is_not_part_of_the_search_index(self):
        app = create_app(
            settings=self.settings,
            chat_model_factory=lambda model: FakeChatModel(
                [self._analysis_response(fact="UYDURMA-OZET-KANITI")]
            ),
        )
        client = app.test_client()
        client.post("/documents/a.md/analyze")

        index, _ = app.extensions["services"].index_manager.get_index()
        self.assertEqual(index.search("UYDURMA-OZET-KANITI"), [])


if __name__ == "__main__":
    unittest.main()
