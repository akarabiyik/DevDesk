import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from app.config import IndexConfig
from app.experiments.pricing import Pricing, estimate_cost
from app.experiments.questions import QUESTIONS
from app.experiments.records import ApiCallRecord, summarize_calls
from app.experiments.report import build_context, render_report, write_report
from app.experiments.runner import (
    ExperimentRunner,
    build_preparation,
    main as runner_main,
)
from app.experiments.store import ExperimentStore
from app.llm.openai_client import AssistantMessage, LLMError, TokenUsage, ToolCall
from app.search.tfidf import TfidfIndex
from app.search.tool import DocumentSearchTool
from tests.fakes import FakeChatModel, make_chunk

QUESTION_TEXTS = [
    "Uygulama hangi Python sürümünü kullanıyor?",
    "Başlatma komutu ve varsayılan port nedir?",
    "Güncel talep oluşturma adresi nedir?",
    "Güncel sürümde zorunlu alanlar nelerdir?",
    "Hangi priority değerleri geçerlidir?",
    "Üye başkasının talebini görebilir mi?",
    "Üye talep kapatmaya çalışıp 403 aldı; neden?",
    "Dakikada 70 istek atınca 429 aldım; ne yapmalıyım?",
    "Eski POST /api/tickets adresini kullanabilir miyim?",
    "Redis hangi portta çalışıyor?",
    "Mobil uygulama desteği var mı?",
    "Yedekler kaç gün saklanıyor?",
]


def tool_call(query, *, call_id="call_1"):
    return AssistantMessage(
        content=None,
        tool_calls=(
            ToolCall(
                id=call_id,
                name="belge_ara",
                arguments=json.dumps({"sorgu": query}, ensure_ascii=False),
            ),
        ),
    )


def final_response(ids=(1,), *, answer="POST /v1/tickets kullanılır [1]."):
    return AssistantMessage(
        content=json.dumps(
            {
                "cevap": answer,
                "kaynak_kimlikleri": list(ids),
                "kanit_yeterli": True,
                "kanit_yeterliligi": "Arama ilgili parçayı döndürdü.",
            },
            ensure_ascii=False,
        )
    )


class ExperimentTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.index = TfidfIndex.build(
            [
                make_chunk(
                    "c1",
                    "a.md",
                    "Ticket için POST /v1/tickets kullanılır. project_id zorunludur.",
                ),
                make_chunk("c2", "b.md", "Hız sınırı dakikada 120 istektir."),
            ],
            IndexConfig(chunk_max_words=1000),
        )
        self.search_tool = DocumentSearchTool(self.index, self.root)
        self.store = ExperimentStore(self.root / "data")
        self.pricing = Pricing(
            input_per_million=10.0,
            cached_input_per_million=2.0,
            output_per_million=30.0,
            currency="USD",
        )

    def tearDown(self):
        self._tmp.cleanup()

    def runner(self, factory, pricing=None):
        return ExperimentRunner(
            chat_model_factory=factory,
            search_tool=self.search_tool,
            model="fake-model",
            pricing=pricing or self.pricing,
            store=self.store,
        )

    def test_questions_are_the_twelve_requested(self):
        self.assertEqual(len(QUESTIONS), 12)
        self.assertEqual([question.id for question in QUESTIONS], list(range(1, 13)))
        self.assertEqual([question.text for question in QUESTIONS], QUESTION_TEXTS)

    def test_unsourced_prompt_has_only_question_and_instruction(self):
        created = []

        def factory(model):
            fake = FakeChatModel([AssistantMessage(content="Kısa cevap.")])
            created.append(fake)
            return fake

        run = self.runner(factory).run(QUESTIONS[0], "A")
        self.assertEqual(run.status, "completed")
        self.assertEqual(run.answer, "Kısa cevap.")
        call = created[0].calls[0]
        self.assertEqual(len(call["messages"]), 1)
        self.assertEqual(call["messages"][0]["role"], "user")
        self.assertIn(QUESTIONS[0].text, call["messages"][0]["content"])
        self.assertIn("Kısa ve net cevap ver", call["messages"][0]["content"])
        self.assertIsNone(call["tools"])
        self.assertNotIn("belge_ara", call["messages"][0]["content"])
        self.assertNotIn("DevDesk", call["messages"][0]["content"])

    def test_each_question_is_an_independent_session(self):
        created = []

        def factory(model):
            fake = FakeChatModel([AssistantMessage(content="cevap")])
            created.append(fake)
            return fake

        runner = self.runner(factory)
        runner.run(QUESTIONS[0], "A")
        runner.run(QUESTIONS[1], "A")
        self.assertEqual(len(created), 2)
        second_prompt = created[1].calls[0]["messages"][0]["content"]
        self.assertIn(QUESTIONS[1].text, second_prompt)
        self.assertNotIn(QUESTIONS[0].text, second_prompt)

    def test_same_model_is_used_in_both_modes(self):
        models = []

        def factory_a(model):
            models.append(model)
            return FakeChatModel([AssistantMessage(content="A cevabı")])

        def factory_b(model):
            models.append(model)
            return FakeChatModel([tool_call("ticket"), final_response()])

        self.runner(factory_a).run(QUESTIONS[0], "A")
        self.runner(factory_b).run(QUESTIONS[0], "B")
        self.assertEqual(models, ["fake-model", "fake-model"])

    def test_sourced_mode_uses_tool_and_records_sources(self):
        factory = lambda model: FakeChatModel(
            [tool_call("ticket"), final_response()]
        )
        run = self.runner(factory).run(QUESTIONS[3], "B")
        self.assertEqual(run.status, "completed")
        self.assertEqual(run.mode, "B")
        self.assertEqual(run.search_queries, ("ticket",))
        self.assertEqual(len(run.sources), 1)
        self.assertEqual(run.sources[0].chunk_id, "c1")
        self.assertTrue(run.evidence_sufficient)
        self.assertEqual(len(run.calls), 2)
        self.assertEqual(run.calls[0].purpose, "kaynakli-ajan")

    def test_failed_api_call_is_error_not_answer(self):
        factory = lambda model: FakeChatModel([LLMError("bağlantı hatası")])
        run = self.runner(factory).run(QUESTIONS[0], "A")
        self.assertEqual(run.status, "error")
        self.assertIsNone(run.answer)
        self.assertIn("LLMError", run.error)
        self.assertEqual(len(run.calls), 1)
        self.assertIsNone(run.input_tokens)
        self.assertIsNone(run.estimated_cost)
        self.assertEqual(self.store.load()[0].status, "error")

    def test_missing_usage_is_unknown_not_zero(self):
        factory = lambda model: FakeChatModel(
            [AssistantMessage(content="cevap", usage=None)]
        )
        run = self.runner(factory).run(QUESTIONS[0], "A")
        self.assertIsNone(run.input_tokens)
        self.assertIsNone(run.output_tokens)
        self.assertIsNone(run.total_tokens)
        self.assertIsNone(run.estimated_cost)
        self.assertNotEqual(run.input_tokens, 0)

    def test_token_totals_and_cached_cost(self):
        usage = TokenUsage(
            prompt_tokens=1_000_000,
            completion_tokens=500_000,
            total_tokens=1_500_000,
            cached_input_tokens=400_000,
        )
        factory = lambda model: FakeChatModel(
            [AssistantMessage(content="cevap", usage=usage)]
        )
        run = self.runner(factory).run(QUESTIONS[0], "A")
        self.assertEqual(run.input_tokens, 1_000_000)
        self.assertEqual(run.output_tokens, 500_000)
        self.assertEqual(run.cached_input_tokens, 400_000)
        self.assertEqual(run.total_tokens, 1_500_000)
        self.assertAlmostEqual(run.estimated_cost, 21.8)

    def test_cost_components_with_cached_tokens(self):
        usage = TokenUsage(
            prompt_tokens=1_000_000,
            completion_tokens=500_000,
            total_tokens=1_500_000,
            cached_input_tokens=400_000,
        )
        estimate = estimate_cost(usage, self.pricing)
        self.assertAlmostEqual(estimate.input_cost, 6.0)
        self.assertAlmostEqual(estimate.cached_input_cost, 0.8)
        self.assertAlmostEqual(estimate.output_cost, 15.0)
        self.assertAlmostEqual(estimate.total, 21.8)

    def test_cost_is_unknown_without_prices(self):
        usage = TokenUsage(prompt_tokens=10, completion_tokens=5, total_tokens=15)
        estimate = estimate_cost(usage, Pricing())
        self.assertIsNone(estimate.total)
        self.assertIn("fiyat", estimate.note.lower())

    def test_cost_is_unknown_when_cached_price_missing(self):
        usage = TokenUsage(
            prompt_tokens=100,
            completion_tokens=10,
            total_tokens=110,
            cached_input_tokens=50,
        )
        pricing = Pricing(input_per_million=1.0, output_per_million=2.0)
        estimate = estimate_cost(usage, pricing)
        self.assertIsNone(estimate.total)
        self.assertIn("Önbellekli", estimate.note)

    def test_unreported_cache_prices_all_input_normally(self):
        usage = TokenUsage(
            prompt_tokens=1_000_000,
            completion_tokens=0,
            total_tokens=1_000_000,
            cached_input_tokens=None,
        )
        estimate = estimate_cost(usage, self.pricing)
        self.assertAlmostEqual(estimate.total, 10.0)
        self.assertIsNone(estimate.cached_input_cost)
        self.assertIn("bildirilmedi", estimate.note)

    def test_summarize_calls_is_unknown_if_any_call_lacks_usage(self):
        calls = [
            ApiCallRecord(1, "x", 0.1, TokenUsage(1, 2, 3)),
            ApiCallRecord(2, "x", 0.1, None),
        ]
        summary = summarize_calls(calls)
        self.assertIsNone(summary.input_tokens)
        self.assertIsNone(summary.total_tokens)

    def test_store_roundtrip(self):
        factory = lambda model: FakeChatModel([AssistantMessage(content="cevap")])
        run = self.runner(factory).run(QUESTIONS[0], "A")
        loaded = self.store.load()
        self.assertEqual(loaded, [run])

    def test_preparation_cost_is_separate_from_qa_cost(self):
        analysis = SimpleNamespace(
            doc_path="a.md",
            usage=[
                {
                    "prompt_tokens": 100_000,
                    "completion_tokens": 50_000,
                    "total_tokens": 150_000,
                    "cached_input_tokens": 0,
                }
            ],
        )
        analysis_store = SimpleNamespace(load_all=lambda: [analysis])
        preparation = build_preparation(
            analysis_store, self.pricing, 0.1, 6, 78
        )
        self.assertAlmostEqual(preparation.estimated_cost, 2.5)
        self.assertEqual(preparation.input_tokens, 100_000)

        usage = TokenUsage(
            prompt_tokens=1_000_000,
            completion_tokens=500_000,
            total_tokens=1_500_000,
            cached_input_tokens=400_000,
        )
        factory = lambda model: FakeChatModel(
            [AssistantMessage(content="cevap", usage=usage)]
        )
        run = self.runner(factory).run(QUESTIONS[0], "A")
        html = render_report(build_context([run], preparation, self.pricing))
        self.assertIn("21.800000 USD", html)
        self.assertIn("2.500000 USD", html)
        self.assertNotIn("24.300000 USD", html)

    def test_empty_report_has_empty_state_and_plan(self):
        html = render_report(build_context([], None, Pricing()))
        self.assertIn("Henüz gerçek koşu yok", html)
        self.assertIn("Örnek veya uydurma sonuç gösterilmez", html)
        self.assertNotIn("A/B cevapları", html)
        for question in QUESTIONS:
            self.assertIn(question.text, html)

    def test_report_shows_ab_side_by_side_and_sources(self):
        runner = self.runner(
            lambda model: FakeChatModel(
                [AssistantMessage(content="A cevabı")]
            )
        )
        runner.run(QUESTIONS[0], "A")
        runner_b = self.runner(
            lambda model: FakeChatModel([tool_call("ticket"), final_response()])
        )
        runner_b.run(QUESTIONS[0], "B")

        html = render_report(build_context(self.store.load(), None, self.pricing))
        self.assertIn("A cevabı", html)
        self.assertIn("POST /v1/tickets kullanılır [1].", html)
        self.assertIn("A · Kaynaksız", html)
        self.assertIn("B · Kaynaklı", html)
        self.assertIn("Kaynaklar (1)", html)
        self.assertIn("Ticket için POST /v1/tickets kullanılır.", html)

    def test_report_keeps_failed_runs_visible(self):
        factory = lambda model: FakeChatModel([LLMError("bağlantı hatası")])
        self.runner(factory).run(QUESTIONS[0], "A")
        html = render_report(build_context(self.store.load(), None, self.pricing))
        self.assertIn("Başarısız", html)
        self.assertIn("Cevap yok.", html)
        self.assertIn("LLMError: bağlantı hatası", html)

    def test_report_escapes_model_text(self):
        factory = lambda model: FakeChatModel(
            [AssistantMessage(content="<script>alert(1)</script>")]
        )
        self.runner(factory).run(QUESTIONS[0], "A")
        html = render_report(build_context(self.store.load(), None, self.pricing))
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)
        self.assertNotIn("<script>alert(1)</script>", html)

    def test_report_unknown_cost_is_not_zero(self):
        factory = lambda model: FakeChatModel(
            [AssistantMessage(content="cevap", usage=None)]
        )
        self.runner(factory).run(QUESTIONS[0], "A")
        html = render_report(build_context(self.store.load(), None, self.pricing))
        self.assertIn("Bilinmiyor", html)
        self.assertNotIn("0.000000 USD", html)

    def test_report_does_not_auto_grade(self):
        factory = lambda model: FakeChatModel([AssistantMessage(content="cevap")])
        self.runner(factory).run(QUESTIONS[0], "A")
        html = render_report(build_context(self.store.load(), None, self.pricing))
        self.assertIn('value="degerlendirilmedi" checked', html)
        self.assertIn("0 / 1 değerlendirildi", html)
        self.assertIn("Otomatik doğruluk puanı üretilmez", html)

    def test_write_report_creates_offline_file(self):
        output = self.root / "deney_raporu.html"
        path = write_report(output, [], None, Pricing())
        self.assertEqual(path, output)
        self.assertTrue(output.exists())
        self.assertIn("DevDesk A/B Deney Raporu", output.read_text(encoding="utf-8"))

    def test_dry_run_cli_makes_no_api_calls(self):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = runner_main([])
        self.assertEqual(code, 0)
        output = buffer.getvalue()
        self.assertIn("API çağrısı yapılmadı", output)
        self.assertIn("24 koşu", output)


if __name__ == "__main__":
    unittest.main()
