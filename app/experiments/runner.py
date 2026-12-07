from __future__ import annotations

import argparse
import os
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from ..agents.retrieval_agent import RetrievalAgent
from ..config import load_env_file
from ..llm.openai_client import ChatModel, TokenUsage
from ..search.tool import DocumentSearchTool
from ..utils import utc_now_iso
from .pricing import CostEstimate, Pricing, estimate_calls_cost
from .questions import QUESTIONS, Question
from .records import (
    ApiCallRecord,
    PreparationRecord,
    RunRecord,
    SourceRecord,
    summarize_calls,
)
from .store import ExperimentStore

MODES = ("A", "B")
MODE_LABELS = {"A": "Kaynaksız", "B": "Kaynaklı"}
UNSOURCED_INSTRUCTION = (
    "Kısa ve net cevap ver. Bilmiyorsan veya emin değilsen bunu açıkça söyle. "
    "Cevabında yalnızca soruya odaklan."
)

ChatModelFactory = Callable[[str], ChatModel]


class RecordingChatModel:
    """Model çağrılarını süre ve token kullanımıyla kaydeden sarmalayıcı."""

    def __init__(self, inner: ChatModel, purpose: str):
        self._inner = inner
        self.model = inner.model
        self._purpose = purpose
        self.calls: list[ApiCallRecord] = []
        self._counter = 0

    def complete(
        self,
        messages,
        tools=None,
        tool_choice=None,
        response_format=None,
    ):
        self._counter += 1
        started = time.perf_counter()
        try:
            message = self._inner.complete(
                messages,
                tools=tools,
                tool_choice=tool_choice,
                response_format=response_format,
            )
        except Exception as exc:
            self.calls.append(
                ApiCallRecord(
                    index=self._counter,
                    purpose=self._purpose,
                    duration_seconds=time.perf_counter() - started,
                    usage=None,
                    error=f"{type(exc).__name__}: {exc}",
                )
            )
            raise
        self.calls.append(
            ApiCallRecord(
                index=self._counter,
                purpose=self._purpose,
                duration_seconds=time.perf_counter() - started,
                usage=message.usage,
            )
        )
        return message


class ExperimentRunner:
    """A (kaynaksız) ve B (kaynaklı) modlarını aynı model ve ayarlarla koşar."""

    def __init__(
        self,
        chat_model_factory: ChatModelFactory,
        search_tool: DocumentSearchTool,
        model: str,
        pricing: Pricing,
        store: ExperimentStore,
        max_steps: int = 5,
    ):
        self._chat_model_factory = chat_model_factory
        self._search_tool = search_tool
        self._model = model
        self._pricing = pricing
        self._store = store
        self._max_steps = max_steps

    def run_all(
        self,
        questions: tuple[Question, ...] = QUESTIONS,
        modes: tuple[str, ...] = MODES,
    ) -> list[RunRecord]:
        runs: list[RunRecord] = []
        for question in questions:
            for mode in modes:
                runs.append(self.run(question, mode))
        return runs

    def run(self, question: Question, mode: str) -> RunRecord:
        if mode == "A":
            return self._run_unsourced(question)
        if mode == "B":
            return self._run_sourced(question)
        raise ValueError(f"Bilinmeyen mod: {mode}")

    def _run_unsourced(self, question: Question) -> RunRecord:
        started_at = utc_now_iso()
        started = time.perf_counter()
        recorder = RecordingChatModel(
            self._chat_model_factory(self._model),
            purpose="kaynaksiz-cevap",
        )
        answer: str | None = None
        error: str | None = None
        try:
            message = recorder.complete(
                [
                    {
                        "role": "user",
                        "content": f"{UNSOURCED_INSTRUCTION}\n\nSoru: {question.text}",
                    }
                ]
            )
            answer = (message.content or "").strip() or None
            if answer is None:
                error = "Model boş cevap döndürdü."
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
        duration = time.perf_counter() - started
        return self._record(
            question=question,
            mode="A",
            recorder=recorder,
            answer=answer,
            error=error,
            duration=duration,
            started_at=started_at,
        )

    def _run_sourced(self, question: Question) -> RunRecord:
        started_at = utc_now_iso()
        started = time.perf_counter()
        recorder = RecordingChatModel(
            self._chat_model_factory(self._model),
            purpose="kaynakli-ajan",
        )
        agent = RetrievalAgent(recorder, self._search_tool, max_steps=self._max_steps)
        answer: str | None = None
        error: str | None = None
        search_queries: tuple[str, ...] = ()
        sources: tuple[SourceRecord, ...] = ()
        evidence_sufficient: bool | None = None
        evidence_note: str | None = None
        try:
            result = agent.answer(question.text)
            answer = result.answer
            search_queries = tuple(step.query for step in result.steps)
            sources = tuple(
                SourceRecord(
                    source_id=source.source_id,
                    chunk_id=source.hit.chunk_id,
                    doc_path=source.hit.doc_path,
                    doc_title=source.hit.doc_title,
                    heading=source.hit.heading,
                    start_line=source.hit.start_line,
                    end_line=source.hit.end_line,
                    score=source.hit.score,
                    text=source.hit.text,
                )
                for source in result.sources
            )
            evidence_sufficient = result.evidence_sufficient
            evidence_note = result.evidence_note
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
        duration = time.perf_counter() - started
        return self._record(
            question=question,
            mode="B",
            recorder=recorder,
            answer=answer,
            error=error,
            duration=duration,
            started_at=started_at,
            search_queries=search_queries,
            sources=sources,
            evidence_sufficient=evidence_sufficient,
            evidence_note=evidence_note,
        )

    def _record(
        self,
        *,
        question: Question,
        mode: str,
        recorder: RecordingChatModel,
        answer: str | None,
        error: str | None,
        duration: float,
        started_at: str,
        search_queries: tuple[str, ...] = (),
        sources: tuple[SourceRecord, ...] = (),
        evidence_sufficient: bool | None = None,
        evidence_note: str | None = None,
    ) -> RunRecord:
        usage = summarize_calls(recorder.calls)
        cost = estimate_calls_cost(recorder.calls, self._pricing)
        record = RunRecord(
            run_id=f"q{question.id:02d}-{mode}-{uuid.uuid4().hex[:8]}",
            question_id=question.id,
            question=question.text,
            mode=mode,
            model=recorder.model,
            answer=answer,
            status="completed" if error is None else "error",
            error=error,
            started_at=started_at,
            duration_seconds=duration,
            search_queries=search_queries,
            sources=sources,
            calls=tuple(recorder.calls),
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cached_input_tokens=usage.cached_input_tokens,
            total_tokens=usage.total_tokens,
            estimated_cost=cost.total,
            cost_currency=cost.currency,
            cost_note=cost.note,
            evidence_sufficient=evidence_sufficient,
            evidence_note=evidence_note,
        )
        self._store.append(record)
        return record


def build_preparation(
    analysis_store,
    pricing: Pricing,
    index_duration_seconds: float | None,
    document_count: int | None,
    chunk_count: int | None,
) -> PreparationRecord:
    """Belge hazırlama (indeks + analiz) maliyetini soru-cevap maliyetinden ayırır."""
    calls: list[ApiCallRecord] = []
    for analysis in analysis_store.load_all():
        for usage_record in analysis.usage:
            cached = usage_record.get("cached_input_tokens")
            calls.append(
                ApiCallRecord(
                    index=len(calls) + 1,
                    purpose=f"belge-analizi:{analysis.doc_path}",
                    duration_seconds=None,
                    usage=TokenUsage(
                        prompt_tokens=int(usage_record.get("prompt_tokens", 0) or 0),
                        completion_tokens=int(usage_record.get("completion_tokens", 0) or 0),
                        total_tokens=int(usage_record.get("total_tokens", 0) or 0),
                        cached_input_tokens=None if cached is None else int(cached),
                    ),
                )
            )

    usage = summarize_calls(calls)
    cost: CostEstimate = estimate_calls_cost(calls, pricing)
    return PreparationRecord(
        created_at=utc_now_iso(),
        index_duration_seconds=index_duration_seconds,
        document_count=document_count,
        chunk_count=chunk_count,
        analysis_calls=len(calls) if calls else None,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        cached_input_tokens=usage.cached_input_tokens,
        estimated_cost=cost.total,
        cost_currency=cost.currency,
        note=cost.note,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="DevDesk A/B deney koşuları. Varsayılan olarak yalnızca plan gösterir."
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Gerçek API çağrıları yapar (ücretlidir); açık talimat olmadan kullanmayın.",
    )
    parser.add_argument(
        "--question",
        type=int,
        action="append",
        help="Yalnızca bu soru numarasını koş (birden fazla verilebilir).",
    )
    parser.add_argument(
        "--mode",
        choices=MODES,
        action="append",
        help="Yalnızca bu modu koş (A veya B; birden fazla verilebilir).",
    )
    args = parser.parse_args(argv)

    selected_questions = [
        question
        for question in QUESTIONS
        if not args.question or question.id in set(args.question)
    ]
    modes = tuple(dict.fromkeys(args.mode)) if args.mode else MODES
    total = len(selected_questions) * len(modes)

    if not args.live:
        print("Canlı koşu başlatılmadı; API çağrısı yapılmadı.")
        print(f"Planlanan: {len(selected_questions)} soru x {len(modes)} mod = {total} koşu")
        print("Modlar:", ", ".join(f"{mode} ({MODE_LABELS[mode]})" for mode in modes))
        print("Çalıştırmak için: python -m app.experiments.runner --live")
        return 0

    load_env_file()
    if not os.environ.get("OPENAI_API_KEY", "").strip():
        print("OPENAI_API_KEY tanımlı değil; canlı koşu başlatılmadı.")
        return 2

    from .. import create_app
    from .report import write_report

    app = create_app()
    services = app.extensions["services"]
    pricing = Pricing.from_env()
    store = ExperimentStore(services.settings.data_dir)

    index_started = time.perf_counter()
    index, info = services.index_manager.get_index()
    index_duration = time.perf_counter() - index_started
    preparation = build_preparation(
        services.analysis_store,
        pricing,
        index_duration,
        info.document_count,
        info.chunk_count,
    )
    store.save_preparation(preparation)

    runner = ExperimentRunner(
        chat_model_factory=services.chat_model_factory,
        search_tool=DocumentSearchTool(index, services.settings.docs_dir),
        model=services.settings.openai_model,
        pricing=pricing,
        store=store,
        max_steps=services.settings.max_agent_steps,
    )
    runs = runner.run_all(selected_questions, modes)
    report_path = write_report(
        Path("deney_raporu.html"),
        store.load(),
        preparation,
        pricing,
    )
    completed = sum(1 for run in runs if run.completed)
    print(f"{len(runs)} koşu bitti ({completed} tamamlandı). Rapor: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
