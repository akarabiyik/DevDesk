from __future__ import annotations

import json
import os
from pathlib import Path

from .records import PreparationRecord, RunRecord


class ExperimentStore:
    """Koşu kayıtlarını data/experiments/ altında tutar (Git'e dahil edilmez)."""

    def __init__(self, data_dir: Path):
        self.directory = Path(data_dir) / "experiments"
        self.runs_path = self.directory / "runs.jsonl"
        self.preparation_path = self.directory / "preparation.json"

    def append(self, record: RunRecord) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        with self.runs_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record.to_dict(), ensure_ascii=False) + "\n")

    def load(self) -> list[RunRecord]:
        if not self.runs_path.exists():
            return []
        records: list[RunRecord] = []
        for line in self.runs_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                records.append(RunRecord.from_dict(json.loads(line)))
            except (json.JSONDecodeError, KeyError, TypeError, ValueError):
                continue
        return records

    def save_preparation(self, record: PreparationRecord) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        temporary = self.preparation_path.with_name(self.preparation_path.name + ".tmp")
        temporary.write_text(
            json.dumps(record.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(temporary, self.preparation_path)

    def load_preparation(self) -> PreparationRecord | None:
        if not self.preparation_path.exists():
            return None
        try:
            payload = json.loads(self.preparation_path.read_text(encoding="utf-8"))
            return PreparationRecord.from_dict(payload)
        except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError):
            return None
