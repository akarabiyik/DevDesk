from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from ..config import Settings, load_env_file
from ..utils import utc_now_iso
from .pricing import Pricing
from .questions import QUESTIONS, Question
from .records import PreparationRecord, RunRecord
from .store import ExperimentStore

TEMPLATE_DIR = Path(__file__).resolve().parent


@dataclass(frozen=True)
class RunView:
    run: RunRecord
    status_label: str
    duration_display: str
    duration_pct: float | None
    cost_display: str
    cost_pct: float | None
    input_display: str
    output_display: str
    cached_display: str
    total_display: str


def build_context(
    runs: list[RunRecord],
    preparation: PreparationRecord | None,
    pricing: Pricing,
    generated_at: str | None = None,
) -> dict:
    views = _build_views(runs)
    by_question: dict[int, dict[str, RunView]] = {}
    for view in views:
        by_question.setdefault(view.run.question_id, {})[view.run.mode] = view

    question_rows = [
        {
            "question": question,
            "a": by_question.get(question.id, {}).get("A"),
            "b": by_question.get(question.id, {}).get("B"),
        }
        for question in QUESTIONS
    ]
    known_ids = {question.id for question in QUESTIONS}
    for question_id in sorted(set(by_question) - known_ids):
        text = next(
            view.run.question for view in views if view.run.question_id == question_id
        )
        question_rows.append(
            {
                "question": Question(question_id, text),
                "a": by_question.get(question_id, {}).get("A"),
                "b": by_question.get(question_id, {}).get("B"),
            }
        )

    completed = [view for view in views if view.run.completed]
    failed = [view for view in views if not view.run.completed]
    currency = runs[0].cost_currency if runs else pricing.currency

    duration_values = [run.duration_seconds for run in runs]
    cost_values = [run.estimated_cost for run in runs]
    summary = {
        "total": len(runs),
        "completed": len(completed),
        "failed": len(failed),
        "duration_display": _display_duration(
            _sum_or_none(duration_values) if runs else None
        ),
        "input_display": _display_int(_sum_or_none([r.input_tokens for r in runs]) if runs else None),
        "output_display": _display_int(_sum_or_none([r.output_tokens for r in runs]) if runs else None),
        "cost_display": _display_money(
            _sum_or_none(cost_values) if runs else None,
            currency,
        ),
    }

    return {
        "generated_at": generated_at or utc_now_iso(),
        "has_runs": bool(runs),
        "models": sorted({run.model for run in runs}),
        "questions": QUESTIONS,
        "question_rows": question_rows,
        "summary": summary,
        "duration_chart": [
            {
                "label": f"S{view.run.question_id} / {view.run.mode}",
                "pct": view.duration_pct,
                "display": view.duration_display,
                "failed": not view.run.completed,
            }
            for view in views
            if view.run.duration_seconds is not None
        ],
        "cost_chart": [
            {
                "label": f"S{view.run.question_id} / {view.run.mode}",
                "pct": view.cost_pct,
                "display": view.cost_display,
                "unknown": view.run.estimated_cost is None,
                "failed": not view.run.completed,
            }
            for view in views
        ],
        "preparation": preparation,
        "preparation_cost_display": (
            "Kayıt yok"
            if preparation is None
            else _display_money(preparation.estimated_cost, preparation.cost_currency)
        ),
        "qa_cost_display": _display_money(
            _sum_or_none(cost_values) if runs else None,
            currency,
        ),
        "pricing": pricing,
        "pricing_configured": pricing.configured,
        "evaluation": {
            "graded": 0,
            "ungraded": len(completed),
            "total": len(completed),
        },
    }


def render_report(context: dict) -> str:
    environment = Environment(
        loader=FileSystemLoader(str(TEMPLATE_DIR)),
        autoescape=select_autoescape(["html"]),
    )
    template = environment.get_template("report_template.html")
    return template.render(**context)


def write_report(
    path: Path,
    runs: list[RunRecord],
    preparation: PreparationRecord | None,
    pricing: Pricing,
) -> Path:
    path = Path(path)
    html = render_report(build_context(runs, preparation, pricing))
    path.write_text(html, encoding="utf-8")
    return path


def _build_views(runs: list[RunRecord]) -> list[RunView]:
    durations = [run.duration_seconds for run in runs if run.duration_seconds is not None]
    costs = [run.estimated_cost for run in runs if run.estimated_cost is not None]
    max_duration = max(durations, default=0.0)
    max_cost = max(costs, default=0.0)

    views: list[RunView] = []
    for run in runs:
        duration_pct = (
            None
            if run.duration_seconds is None or max_duration <= 0
            else run.duration_seconds / max_duration * 100
        )
        cost_pct = (
            None
            if run.estimated_cost is None or max_cost <= 0
            else run.estimated_cost / max_cost * 100
        )
        views.append(
            RunView(
                run=run,
                status_label="Tamamlandı" if run.completed else "Başarısız",
                duration_display=_display_duration(run.duration_seconds),
                duration_pct=duration_pct,
                cost_display=_display_money(run.estimated_cost, run.cost_currency),
                cost_pct=cost_pct,
                input_display=_display_int(run.input_tokens),
                output_display=_display_int(run.output_tokens),
                cached_display=(
                    "Sağlayıcı bildirmedi"
                    if run.cached_input_tokens is None
                    else _display_int(run.cached_input_tokens)
                ),
                total_display=_display_int(run.total_tokens),
            )
        )
    return views


def _sum_or_none(values) -> float | int | None:
    items = list(values)
    if not items or any(item is None for item in items):
        return None
    return sum(items)


def _display_int(value: int | None) -> str:
    if value is None:
        return "Bilinmiyor"
    return f"{value:,}".replace(",", ".")


def _display_duration(value: float | None) -> str:
    if value is None:
        return "Bilinmiyor"
    return f"{value:.2f} sn"


def _display_money(value: float | None, currency: str) -> str:
    if value is None:
        return "Bilinmiyor"
    return f"{value:.6f} {currency}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Deney raporunu çevrimdışı HTML olarak üretir.")
    parser.add_argument("--output", default="deney_raporu.html")
    args = parser.parse_args(argv)

    load_env_file()
    settings = Settings.from_env()
    pricing = Pricing.from_env()
    store = ExperimentStore(settings.data_dir)
    path = write_report(
        Path(args.output),
        store.load(),
        store.load_preparation(),
        pricing,
    )
    print(f"Rapor yazıldı: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
