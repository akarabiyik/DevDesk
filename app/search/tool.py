from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .tfidf import TfidfIndex

MAX_QUERY_CHARS = 500
MAX_RESULTS = 3
MIN_K = 1


class SearchToolError(ValueError):
    """Arama aracına geçersiz girdi verildiğinde yükseltilir."""


@dataclass(frozen=True)
class SearchToolResult:
    chunk_id: str
    doc_path: str
    doc_title: str
    heading: str
    start_line: int
    end_line: int
    text: str
    score: float

    @property
    def snippet(self) -> str:
        compact = " ".join(self.text.split())
        if len(compact) <= 320:
            return compact
        return compact[:317].rstrip() + "..."

    def to_dict(self) -> dict:
        """Ajanın gördüğü araç çıktısı.

        `benzerlik_puani` TF-IDF kosinüs benzerliğidir; cevabın doğru olma
        olasılığı olarak yorumlanmamalıdır.
        """
        return {
            "chunk_id": self.chunk_id,
            "dosya_yolu": self.doc_path,
            "baslik": self.heading or self.doc_title,
            "baslangic_satiri": self.start_line,
            "bitis_satiri": self.end_line,
            "metin": self.text,
            "benzerlik_puani": round(self.score, 4),
        }


class DocumentSearchTool:
    """`belge_ara(sorgu, k=3)` aracı.

    Yalnızca izin verilen belge dizininden yüklenmiş belge parçalarını arar;
    dosya sistemi üzerinde dizin dışına çıkan parçaları sonuçlardan eler.
    """

    def __init__(self, index: TfidfIndex, docs_dir: Path):
        self._index = index
        self._docs_dir = Path(docs_dir).resolve()

    @property
    def docs_dir(self) -> Path:
        return self._docs_dir

    def __call__(self, sorgu: str, k: int = MAX_RESULTS) -> list[SearchToolResult]:
        if not isinstance(sorgu, str):
            raise SearchToolError("sorgu metin olmalı.")
        query = sorgu.strip()
        if not query:
            raise SearchToolError("sorgu boş olamaz.")
        if len(query) > MAX_QUERY_CHARS:
            raise SearchToolError(
                f"sorgu en fazla {MAX_QUERY_CHARS} karakter olabilir "
                f"(alınan: {len(query)})."
            )

        if isinstance(k, bool) or not isinstance(k, int):
            raise SearchToolError("k tam sayı olmalı.")
        if k < MIN_K:
            raise SearchToolError(f"k en az {MIN_K} olmalı.")
        limit = min(k, MAX_RESULTS)

        results: list[SearchToolResult] = []
        for hit in self._index.search(query, top_k=limit):
            if hit.score <= 0:
                continue
            if not self._is_allowed(hit.doc_path):
                continue
            results.append(
                SearchToolResult(
                    chunk_id=hit.chunk_id,
                    doc_path=hit.doc_path,
                    doc_title=hit.doc_title,
                    heading=hit.heading,
                    start_line=hit.start_line,
                    end_line=hit.end_line,
                    text=hit.text,
                    score=hit.score,
                )
            )
            if len(results) >= MAX_RESULTS:
                break
        return results

    def _is_allowed(self, doc_path: str) -> bool:
        try:
            candidate = (self._docs_dir / doc_path).resolve()
        except (OSError, ValueError):
            return False
        if candidate == self._docs_dir:
            return False
        return candidate.is_relative_to(self._docs_dir)
