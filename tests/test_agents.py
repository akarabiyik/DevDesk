import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from app.agents.analysis_schema import AnalysisValidationError
from app.agents.document_agent import (
    ANALYSIS_PROMPT_VERSION,
    AnalysisStore,
    DocumentAgent,
    chunks_fingerprint,
)
from app.agents.errors import AgentError
from app.agents.retrieval_agent import (
    INSUFFICIENT_ANSWER,
    RetrievalAgent,
)
from app.config import IndexConfig
from app.documents import Document
from app.llm.openai_client import AssistantMessage, LLMError, TokenUsage, ToolCall
from app.search.tfidf import TfidfIndex
from app.search.tool import DocumentSearchTool
from tests.fakes import FakeChatModel, make_chunk

DOCUMENT_TEXT = "# Kurulum\n\nDevDesk 2.4.0 sürümünde `devdesk serve` komutunu kullanın.\n"


def analysis_payload(
    chunk_ids,
    *,
    doc_type="kurulum",
    version="2.4.0",
    fact="Sunucu devdesk serve ile başlatılır.",
):
    return json.dumps(
        {
            "doc_type": doc_type,
            "headings": ["Kurulum"],
            "version": version,
            "key_facts": [{"fact": fact, "chunk_ids": list(chunk_ids)}],
        },
        ensure_ascii=False,
    )


def tool_call(query, k=None, *, call_id="call_1", name="belge_ara"):
    arguments = {"sorgu": query}
    if k is not None:
        arguments["k"] = k
    return AssistantMessage(
        content=None,
        tool_calls=(
            ToolCall(
                id=call_id,
                name=name,
                arguments=json.dumps(arguments, ensure_ascii=False),
            ),
        ),
    )


def final_response(
    ids=(1,),
    *,
    answer="POST /v1/tickets kullanın [1].",
    sufficient=True,
    note="Arama doğrudan ilgili parçayı döndürdü.",
):
    return AssistantMessage(
        content=json.dumps(
            {
                "cevap": answer,
                "kaynak_kimlikleri": list(ids),
                "kanit_yeterli": sufficient,
                "kanit_yeterliligi": note,
            },
            ensure_ascii=False,
        )
    )


class DocumentAgentTests(unittest.TestCase):
    def setUp(self):
        self.document = Document(
            path="a.md",
            title="Kurulum",
            sha256="hash-1",
            size=len(DOCUMENT_TEXT),
            text=DOCUMENT_TEXT,
        )
        self.chunks = [
            make_chunk(
                "a.md#hash-1#1",
                "a.md",
                DOCUMENT_TEXT,
                heading=("Kurulum",),
                start_line=3,
                end_line=3,
            )
        ]

    def test_analyze_parses_and_links_chunk_ids(self):
        response = AssistantMessage(
            content=analysis_payload(["a.md#hash-1#1"]),
            usage=TokenUsage(10, 5, 15),
        )
        chat = FakeChatModel([response])
        analysis = DocumentAgent(chat).analyze(self.document, self.chunks)
        self.assertEqual(analysis.doc_type, "kurulum")
        self.assertEqual(analysis.version, "2.4.0")
        self.assertEqual(analysis.key_facts[0].chunk_ids, ("a.md#hash-1#1",))
        self.assertEqual(analysis.prompt_version, ANALYSIS_PROMPT_VERSION)
        self.assertFalse(analysis.repair_attempted)
        self.assertIsNone(analysis.repair_succeeded)
        self.assertEqual(analysis.total_tokens, 15)
        self.assertEqual(chat.calls[0]["response_format"], {"type": "json_object"})
        self.assertIn("a.md#hash-1#1", chat.calls[0]["messages"][1]["content"])
        self.assertIn("veri niteliğindedir", chat.calls[0]["messages"][0]["content"])

    def test_no_chunks_raises(self):
        with self.assertRaises(AgentError):
            DocumentAgent(FakeChatModel([])).analyze(self.document, [])

    def test_invalid_output_triggers_one_repair(self):
        invalid = AssistantMessage(
            content='{"doc_type":"bilinmeyen","headings":[],"version":null,"key_facts":[]}',
            usage=TokenUsage(8, 4, 12),
        )
        valid = AssistantMessage(
            content=analysis_payload(["a.md#hash-1#1"]),
            usage=TokenUsage(9, 3, 12),
        )
        chat = FakeChatModel([invalid, valid])
        analysis = DocumentAgent(chat).analyze(self.document, self.chunks)
        self.assertTrue(analysis.repair_attempted)
        self.assertTrue(analysis.repair_succeeded)
        self.assertEqual(len(chat.calls), 2)
        self.assertEqual(analysis.total_tokens, 24)
        self.assertEqual([record["call"] for record in analysis.usage], ["initial", "repair"])
        repair_prompt = chat.calls[1]["messages"][-1]["content"]
        self.assertIn("doğrulanamadı", repair_prompt)
        self.assertIn("doc_type", repair_prompt)

    def test_unknown_chunk_id_triggers_repair(self):
        invalid = AssistantMessage(content=analysis_payload(["uydurma#1"]))
        valid = AssistantMessage(content=analysis_payload(["a.md#hash-1#1"]))
        chat = FakeChatModel([invalid, valid])
        analysis = DocumentAgent(chat).analyze(self.document, self.chunks)
        self.assertTrue(analysis.repair_attempted)
        self.assertEqual(analysis.key_facts[0].chunk_ids, ("a.md#hash-1#1",))

    def test_fenced_json_triggers_repair_instead_of_silent_cleanup(self):
        fenced = AssistantMessage(
            content="```json\n" + analysis_payload(["a.md#hash-1#1"]) + "\n```"
        )
        valid = AssistantMessage(content=analysis_payload(["a.md#hash-1#1"]))
        chat = FakeChatModel([fenced, valid])
        analysis = DocumentAgent(chat).analyze(self.document, self.chunks)
        self.assertTrue(analysis.repair_attempted)
        self.assertEqual(len(chat.calls), 2)

    def test_repair_failure_raises_and_stops_after_one_attempt(self):
        invalid = AssistantMessage(content="geçersiz json")
        chat = FakeChatModel(
            [
                invalid,
                invalid,
                AssistantMessage(content=analysis_payload(["a.md#hash-1#1"])),
            ]
        )
        with self.assertRaises(AnalysisValidationError):
            DocumentAgent(chat).analyze(self.document, self.chunks)
        self.assertEqual(len(chat.calls), 2)


class AnalysisStoreTests(unittest.TestCase):
    def _analysis(self, document, chunks):
        response = AssistantMessage(content=analysis_payload([chunks[0].chunk_id]))
        return DocumentAgent(FakeChatModel([response])).analyze(document, chunks)

    def test_store_roundtrip_and_staleness(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = AnalysisStore(Path(tmp))
            document = Document(
                path="a.md",
                title="Kurulum",
                sha256="hash-1",
                size=1,
                text=DOCUMENT_TEXT,
            )
            chunks = [make_chunk("a.md#hash-1#1", "a.md", DOCUMENT_TEXT)]
            analysis = self._analysis(document, chunks)
            store.save(analysis)

            loaded = store.load("a.md")
            self.assertEqual(loaded, analysis)
            fingerprint = chunks_fingerprint(chunks)
            self.assertTrue(loaded.is_current_for(document, fingerprint))
            self.assertFalse(
                loaded.is_current_for(replace(document, sha256="hash-2"), fingerprint)
            )
            self.assertFalse(loaded.is_current_for(document, "başka-özet"))
            self.assertFalse(
                replace(loaded, prompt_version=0).is_current_for(document, fingerprint)
            )
            self.assertIsNone(store.load("baska.md"))


class RetrievalAgentTests(unittest.TestCase):
    def setUp(self):
        chunks = [
            make_chunk(
                "c1",
                "04-api.md",
                "POST /v1/tickets ile ticket oluşturulur. project_id zorunludur.",
            ),
            make_chunk(
                "c2",
                "05-cli.md",
                "devdesk tickets list komutu talepleri listeler.",
            ),
        ]
        self.index = TfidfIndex.build(
            chunks,
            IndexConfig(chunk_max_words=1000),
        )
        self._tmp = tempfile.TemporaryDirectory()
        self.search_tool = DocumentSearchTool(self.index, Path(self._tmp.name))

    def tearDown(self):
        self._tmp.cleanup()

    def agent(self, chat, max_steps=5):
        return RetrievalAgent(chat, self.search_tool, max_steps=max_steps)

    def test_tool_is_called_and_sources_are_numbered(self):
        chat = FakeChatModel([tool_call("ticket oluşturma", 2), final_response()])
        result = self.agent(chat, max_steps=3).answer("Ticket nasıl oluştururum?")
        self.assertTrue(result.evidence_sufficient)
        self.assertEqual(result.source_ids, (1,))
        self.assertEqual(result.chunk_ids, ("c1",))
        self.assertEqual(result.sources[0].hit.doc_path, "04-api.md")
        self.assertEqual(result.sources[0].hit.start_line, 1)
        self.assertEqual(result.sources[0].hit.end_line, 5)
        self.assertEqual(result.answer, "POST /v1/tickets kullanın [1].")
        self.assertEqual(result.steps[0].query, "ticket oluşturma")
        self.assertEqual(result.steps[0].k, 2)
        self.assertEqual(result.searches, 1)
        self.assertEqual(
            chat.calls[0]["tool_choice"],
            {"type": "function", "function": {"name": "belge_ara"}},
        )
        self.assertEqual(chat.calls[1]["tool_choice"], "auto")
        payload = json.loads(chat.calls[1]["messages"][-1]["content"])
        self.assertEqual(payload["sonuclar"][0]["source_id"], 1)
        self.assertIn("benzerlik_puani", payload["sonuclar"][0])

    def test_text_without_tool_call_is_rejected(self):
        chat = FakeChatModel([AssistantMessage(content="Arama yapıyorum...")])
        with self.assertRaises(AgentError):
            self.agent(chat).answer("ticket")
        self.assertEqual(len(chat.calls), 1)

    def test_two_searches_then_answer(self):
        chat = FakeChatModel(
            [
                tool_call("ticket", call_id="c1"),
                tool_call("devdesk", call_id="c2"),
                final_response(ids=(1, 2), answer="Kaynak [1] ve [2]."),
            ]
        )
        result = self.agent(chat).answer("ticket ve devdesk")
        self.assertEqual(result.searches, 2)
        self.assertEqual(len(result.steps), 2)
        self.assertEqual(result.source_ids, (1, 2))

    def test_third_search_is_rejected_after_limit(self):
        chat = FakeChatModel(
            [
                tool_call("ticket", call_id="c1"),
                tool_call("devdesk", call_id="c2"),
                tool_call("api", call_id="c3"),
                final_response(),
            ]
        )
        result = self.agent(chat, max_steps=5).answer("ticket")
        self.assertEqual(result.searches, 2)
        self.assertIsNone(chat.calls[2]["tools"])
        rejected = json.loads(chat.calls[3]["messages"][-1]["content"])
        self.assertIn("Arama sınırı", rejected["error"])

    def test_duplicate_query_is_not_executed(self):
        chat = FakeChatModel(
            [
                tool_call("ticket", call_id="c1"),
                tool_call("ticket", call_id="c2"),
                final_response(),
            ]
        )
        result = self.agent(chat).answer("ticket")
        self.assertEqual(result.searches, 1)
        self.assertEqual(len(result.steps), 1)
        duplicate = json.loads(chat.calls[2]["messages"][-1]["content"])
        self.assertIn("Aynı sorgu", duplicate["error"])

    def test_unknown_tool_is_rejected(self):
        chat = FakeChatModel(
            [
                tool_call("ticket", call_id="c1", name="baska_arac"),
                tool_call("ticket", call_id="c2"),
                final_response(),
            ]
        )
        result = self.agent(chat).answer("ticket")
        self.assertEqual(result.searches, 1)
        tool_messages = [
            message
            for message in chat.calls[2]["messages"]
            if message["role"] == "tool"
        ]
        self.assertIn("Bilinmeyen araç", tool_messages[0]["content"])

    def test_invalid_k_is_rejected(self):
        chat = FakeChatModel(
            [
                tool_call("ticket", 0, call_id="c1"),
                tool_call("ticket", call_id="c2"),
                final_response(),
            ]
        )
        result = self.agent(chat).answer("ticket")
        self.assertEqual(result.searches, 1)
        tool_messages = [
            message
            for message in chat.calls[2]["messages"]
            if message["role"] == "tool"
        ]
        self.assertIn("k en az 1", tool_messages[0]["content"])

    def test_unknown_citation_falls_back_to_insufficient(self):
        chat = FakeChatModel(
            [tool_call("ticket"), final_response(ids=(2,), answer="Cevap [2].")]
        )
        result = self.agent(chat).answer("ticket")
        self.assertFalse(result.evidence_sufficient)
        self.assertEqual(result.answer, INSUFFICIENT_ANSWER)
        self.assertEqual(result.sources, ())
        self.assertIn("kaynak kimliği", result.evidence_note)

    def test_answer_must_cite_declared_sources(self):
        chat = FakeChatModel(
            [tool_call("ticket"), final_response(ids=(1,), answer="Kaynak yok.")]
        )
        result = self.agent(chat).answer("ticket")
        self.assertFalse(result.evidence_sufficient)
        self.assertIn("atıf", result.evidence_note)

    def test_insufficient_model_result_uses_fixed_answer(self):
        chat = FakeChatModel(
            [
                tool_call("ticket"),
                final_response(
                    ids=(),
                    answer="Kısmi bilgi var.",
                    sufficient=False,
                    note="Belgeler proje kimliğini açıklamıyor.",
                ),
            ]
        )
        result = self.agent(chat).answer("ticket")
        self.assertFalse(result.evidence_sufficient)
        self.assertEqual(result.answer, INSUFFICIENT_ANSWER)
        self.assertEqual(
            result.evidence_note,
            "Belgeler proje kimliğini açıklamıyor.",
        )

    def test_invalid_json_final_answer_falls_back_to_insufficient(self):
        chat = FakeChatModel(
            [tool_call("ticket"), AssistantMessage(content="düz metin")]
        )
        result = self.agent(chat).answer("ticket")
        self.assertFalse(result.evidence_sufficient)
        self.assertIn("JSON", result.evidence_note)

    def test_loop_limit_returns_insufficient_result(self):
        loop = [
            tool_call("ticket", call_id=f"c{i}") for i in range(5)
        ]
        result = self.agent(FakeChatModel(loop), max_steps=2).answer("ticket")
        self.assertFalse(result.evidence_sufficient)
        self.assertLessEqual(result.searches, 2)

    def test_llm_error_is_not_retried_with_another_model(self):
        chat = FakeChatModel([LLMError("model erişilemedi")])
        with self.assertRaises(LLMError):
            self.agent(chat).answer("ticket")
        self.assertEqual(len(chat.calls), 1)

    def test_malformed_tool_arguments_do_not_crash(self):
        chat = FakeChatModel(
            [
                AssistantMessage(
                    content=None,
                    tool_calls=(
                        ToolCall(
                            id="call_1",
                            name="belge_ara",
                            arguments="geçersiz json",
                        ),
                    ),
                ),
                tool_call("ticket", call_id="c2"),
                final_response(),
            ]
        )
        result = self.agent(chat).answer("ticket")
        self.assertTrue(result.evidence_sufficient)
        tool_messages = [
            message
            for message in chat.calls[2]["messages"]
            if message["role"] == "tool"
        ]
        self.assertIn("error", tool_messages[0]["content"])


if __name__ == "__main__":
    unittest.main()
