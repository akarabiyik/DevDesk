from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from ..llm.openai_client import TokenUsage


@dataclass(frozen=True)
class ApiCallRecord:
    index: int
    purpose: str
    duration_seconds: float | None
    usage: TokenUsage | None
    error: str | None = None

    def to_dict(self) -> dict:
        return {
            "index": self.index,
            "purpose": self.purpose,
            "duration_seconds": self.duration_seconds,
            "usage": None if self.usage is None else self.usage.to_dict(),
            "error": self.error,
        }

    @classmethod
    def from_dict(cls, payload: dict) -> "ApiCallRecord":
        usage_payload = payload.get("usage")
        usage = None
        if isinstance(usage_payload, dict):
            cached = usage_payload.get("cached_input_tokens")
            usage = TokenUsage(
                prompt_tokens=int(usage_payload.get("prompt_tokens", 0)),
                completion_tokens=int(usage_payload.get("completion_tokens", 0)),
                total_tokens=int(usage_payload.get("total_tokens", 0)),
                cached_input_tokens=None if cached is None else int(cached),
            )
        duration = payload.get("duration_seconds")
        return cls(
            index=int(payload["index"]),
            purpose=str(payload.get("purpose", "")),
            duration_seconds=None if duration is None else float(duration),
            usage=usage,
            error=None if payload.get("error") is None else str(payload["error"]),
        )


@dataclass(frozen=True)
class SourceRecord:
    source_id: int
    chunk_id: str
    doc_path: str
    doc_title: str
    heading: str
    start_line: int
    end_line: int
    score: float
    text: str

    def to_dict(self) -> dict:
        return {
            "source_id": self.source_id,
            "chunk_id": self.chunk_id,
            "doc_path": self.doc_path,
            "doc_title": self.doc_title,
            "heading": self.heading,
            "start_line": self.start_line,
            "end_line": self.end_line,
            "score": self.score,
            "text": self.text,
        }

    @classmethod
    def from_dict(cls, payload: dict) -> "SourceRecord":
        return cls(
            source_id=int(payload["source_id"]),
            chunk_id=str(payload["chunk_id"]),
            doc_path=str(payload["doc_path"]),
            doc_title=str(payload["doc_title"]),
            heading=str(payload.get("heading", "")),
            start_line=int(payload["start_line"]),
            end_line=int(payload["end_line"]),
            score=float(payload["score"]),
            text=str(payload["text"]),
        )


@dataclass(frozen=True)
class UsageSummary:
    input_tokens: int | None
    output_tokens: int | None
    cached_input_tokens: int | None
    total_tokens: int | None


def summarize_calls(calls: Sequence[ApiCallRecord]) -> UsageSummary:
    """Çağrıların token özeti.

    Herhangi bir çağrının kullanım bilgisi yoksa özet sıfır değil, bilinmiyor
    (None) olur; eksik ölçüm kısmi toplamla gizlenmez.
    """
    if not calls or any(call.usage is None for call in calls):
        return UsageSummary(None, None, None, None)
    usages = [call.usage for call in calls if call.usage is not None]
    cached = (
        None
        if any(usage.cached_input_tokens is None for usage in usages)
        else sum(int(usage.cached_input_tokens) for usage in usages if usage.cached_input_tokens is not None)
    )
    return UsageSummary(
        input_tokens=sum(usage.prompt_tokens for usage in usages),
        output_tokens=sum(usage.completion_tokens for usage in usages),
        cached_input_tokens=cached,
        total_tokens=sum(usage.total_tokens for usage in usages),
    )


@dataclass(frozen=True)
class RunRecord:
    run_id: str
    question_id: int
    question: str
    mode: str
    model: str
    answer: str | None
    status: str
    error: str | None
    started_at: str
    duration_seconds: float | None
    search_queries: tuple[str, ...]
    sources: tuple[SourceRecord, ...]
    calls: tuple[ApiCallRecord, ...]
    input_tokens: int | None
    output_tokens: int | None
    cached_input_tokens: int | None
    total_tokens: int | None
    estimated_cost: float | None
    cost_currency: str
    cost_note: str | None
    evidence_sufficient: bool | None
    evidence_note: str | None

    @property
    def completed(self) -> bool:
        return self.status == "completed"

    def to_dict(self) -> dict:
        return {
            "run_id": self.run_id,
            "question_id": self.question_id,
            "question": self.question,
            "mode": self.mode,
            "model": self.model,
            "answer": self.answer,
            "status": self.status,
            "error": self.error,
            "started_at": self.started_at,
            "duration_seconds": self.duration_seconds,
            "search_queries": list(self.search_queries),
            "sources": [source.to_dict() for source in self.sources],
            "calls": [call.to_dict() for call in self.calls],
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cached_input_tokens": self.cached_input_tokens,
            "total_tokens": self.total_tokens,
            "estimated_cost": self.estimated_cost,
            "cost_currency": self.cost_currency,
            "cost_note": self.cost_note,
            "evidence_sufficient": self.evidence_sufficient,
            "evidence_note": self.evidence_note,
        }

    @classmethod
    def from_dict(cls, payload: dict) -> "RunRecord":
        return cls(
            run_id=str(payload["run_id"]),
            question_id=int(payload["question_id"]),
            question=str(payload["question"]),
            mode=str(payload["mode"]),
            model=str(payload["model"]),
            answer=None if payload.get("answer") is None else str(payload["answer"]),
            status=str(payload["status"]),
            error=None if payload.get("error") is None else str(payload["error"]),
            started_at=str(payload["started_at"]),
            duration_seconds=(
                None
                if payload.get("duration_seconds") is None
                else float(payload["duration_seconds"])
            ),
            search_queries=tuple(str(item) for item in payload.get("search_queries", [])),
            sources=tuple(
                SourceRecord.from_dict(item) for item in payload.get("sources", [])
            ),
            calls=tuple(
                ApiCallRecord.from_dict(item) for item in payload.get("calls", [])
            ),
            input_tokens=_optional_int(payload.get("input_tokens")),
            output_tokens=_optional_int(payload.get("output_tokens")),
            cached_input_tokens=_optional_int(payload.get("cached_input_tokens")),
            total_tokens=_optional_int(payload.get("total_tokens")),
            estimated_cost=_optional_float(payload.get("estimated_cost")),
            cost_currency=str(payload.get("cost_currency", "USD")),
            cost_note=None if payload.get("cost_note") is None else str(payload["cost_note"]),
            evidence_sufficient=payload.get("evidence_sufficient"),
            evidence_note=(
                None if payload.get("evidence_note") is None else str(payload["evidence_note"])
            ),
        )


@dataclass(frozen=True)
class PreparationRecord:
    created_at: str
    index_duration_seconds: float | None
    document_count: int | None
    chunk_count: int | None
    analysis_calls: int | None
    input_tokens: int | None
    output_tokens: int | None
    cached_input_tokens: int | None
    estimated_cost: float | None
    cost_currency: str
    note: str | None

    def to_dict(self) -> dict:
        return {
            "created_at": self.created_at,
            "index_duration_seconds": self.index_duration_seconds,
            "document_count": self.document_count,
            "chunk_count": self.chunk_count,
            "analysis_calls": self.analysis_calls,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cached_input_tokens": self.cached_input_tokens,
            "estimated_cost": self.estimated_cost,
            "cost_currency": self.cost_currency,
            "note": self.note,
        }

    @classmethod
    def from_dict(cls, payload: dict) -> "PreparationRecord":
        return cls(
            created_at=str(payload["created_at"]),
            index_duration_seconds=_optional_float(payload.get("index_duration_seconds")),
            document_count=_optional_int(payload.get("document_count")),
            chunk_count=_optional_int(payload.get("chunk_count")),
            analysis_calls=_optional_int(payload.get("analysis_calls")),
            input_tokens=_optional_int(payload.get("input_tokens")),
            output_tokens=_optional_int(payload.get("output_tokens")),
            cached_input_tokens=_optional_int(payload.get("cached_input_tokens")),
            estimated_cost=_optional_float(payload.get("estimated_cost")),
            cost_currency=str(payload.get("cost_currency", "USD")),
            note=None if payload.get("note") is None else str(payload["note"]),
        )


def _optional_int(value) -> int | None:
    return None if value is None else int(value)


def _optional_float(value) -> float | None:
    return None if value is None else float(value)
