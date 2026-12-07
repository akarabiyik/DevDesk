from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

from ..config import IndexConfig
from ..documents import Chunk

_TOKEN_RE = re.compile(r"[a-z0-9_]+(?:[./:_-][a-z0-9_]+)*")

_TRANSLATION = str.maketrans(
    {
        "ı": "i",
        "ş": "s",
        "ğ": "g",
        "ç": "c",
        "ö": "o",
        "ü": "u",
        "â": "a",
        "î": "i",
        "û": "u",
    }
)

# Normalleştirilmiş (küçük harf, aksanları kaldırılmış) biçimde tutulur.
_STOPWORDS = frozenset(
    {
        "ve",
        "bir",
        "bu",
        "da",
        "de",
        "ile",
        "icin",
        "mi",
        "mu",
        "ne",
        "nasil",
        "hangi",
        "olarak",
        "olan",
        "ama",
        "veya",
        "ki",
        "en",
        "daha",
        "gibi",
        "kadar",
        "sonra",
        "once",
        "her",
        "sey",
        "the",
        "and",
        "for",
        "with",
        "that",
        "this",
        "from",
        "are",
        "was",
        "were",
        "can",
        "will",
        "not",
        "you",
        "your",
        "our",
        "its",
        "a",
        "an",
        "of",
        "to",
        "in",
        "on",
        "is",
        "it",
        "as",
        "by",
        "or",
        "be",
        "at",
    }
)


def normalize_text(text: str) -> str:
    """Türkçe metni arama için sadeleştirir.

    Küçük harfe çevirir, aksanları kaldırır (yapılandırma == yapilandirma) ve
    böylece hem Türkçe karakter yazan hem de yazmayan kullanıcılar eşleşir.
    """
    folded = text.casefold()
    decomposed = unicodedata.normalize("NFKD", folded)
    without_marks = "".join(char for char in decomposed if not unicodedata.combining(char))
    return without_marks.translate(_TRANSLATION)


def tokenize(text: str, min_token_length: int = 2) -> list[str]:
    tokens: list[str] = []
    for match in _TOKEN_RE.finditer(normalize_text(text)):
        token = match.group(0).strip("._-/:")
        if len(token) < min_token_length or token in _STOPWORDS:
            continue
        tokens.append(token)
    return tokens


@dataclass(frozen=True)
class SearchHit:
    chunk_id: str
    doc_path: str
    doc_title: str
    heading_path: tuple[str, ...]
    start_line: int
    end_line: int
    score: float
    text: str

    @property
    def heading(self) -> str:
        return " > ".join(self.heading_path)

    @property
    def snippet(self) -> str:
        compact = " ".join(self.text.split())
        if len(compact) <= 320:
            return compact
        return compact[:317].rstrip() + "..."


class TfidfIndex:
    def __init__(self, chunk_records: list[dict], idf: dict[str, float], config: IndexConfig):
        self._config = config
        self._chunks = chunk_records
        self._idf = {str(token): float(value) for token, value in idf.items()}
        self._weights: list[dict[str, float]] = []
        self._norms: list[float] = []

        for record in chunk_records:
            tokens = record.get("tokens", {})
            weights: dict[str, float] = {}
            for token, count in tokens.items():
                idf_value = self._idf.get(token)
                if idf_value is None or count <= 0:
                    continue
                weights[token] = (1.0 + math.log(count)) * idf_value
            norm = math.sqrt(sum(weight * weight for weight in weights.values())) or 1.0
            self._weights.append(weights)
            self._norms.append(norm)

    @classmethod
    def build(cls, chunks: list[Chunk], config: IndexConfig) -> "TfidfIndex":
        token_counts = [
            Counter(
                tokenize(
                    "\n".join((*chunk.heading_path, chunk.text)),
                    config.min_token_length,
                )
            )
            for chunk in chunks
        ]
        chunk_total = len(chunks)
        document_frequency: Counter[str] = Counter()
        for counts in token_counts:
            document_frequency.update(counts.keys())

        idf = {
            token: math.log((1 + chunk_total) / (1 + frequency)) + 1.0
            for token, frequency in document_frequency.items()
        }
        records = [
            {
                "chunk_id": chunk.chunk_id,
                "doc_path": chunk.doc_path,
                "doc_title": chunk.doc_title,
                "heading_path": list(chunk.heading_path),
                "start_line": chunk.start_line,
                "end_line": chunk.end_line,
                "text": chunk.text,
                "tokens": dict(counts),
            }
            for chunk, counts in zip(chunks, token_counts)
        ]
        return cls(records, idf, config)

    @classmethod
    def from_dict(cls, payload: dict, config: IndexConfig) -> "TfidfIndex":
        chunks = payload["chunks"]
        idf = payload["idf"]
        if not isinstance(chunks, list):
            raise ValueError("chunks bir liste olmalı.")
        if not isinstance(idf, dict):
            raise ValueError("idf bir nesne olmalı.")
        for record in chunks:
            if not isinstance(record, dict) or not isinstance(record.get("tokens"), dict):
                raise ValueError("Parça kaydı geçersiz.")
        return cls(chunks, idf, config)

    def to_dict(self) -> dict:
        return {"chunks": self._chunks, "idf": self._idf}

    @property
    def chunk_count(self) -> int:
        return len(self._chunks)

    @property
    def document_count(self) -> int:
        return len({record["doc_path"] for record in self._chunks})

    @property
    def chunks(self) -> tuple[Chunk, ...]:
        """İndeksteki parçaları özgün metin ve satır aralıklarıyla döndürür."""
        return tuple(
            Chunk(
                chunk_id=str(record["chunk_id"]),
                doc_path=str(record["doc_path"]),
                doc_title=str(record["doc_title"]),
                heading_path=tuple(record.get("heading_path", [])),
                start_line=int(record["start_line"]),
                end_line=int(record["end_line"]),
                text=str(record["text"]),
            )
            for record in self._chunks
        )

    def search(self, query: str, top_k: int | None = None) -> list[SearchHit]:
        limit = top_k if top_k is not None else self._config.max_results
        limit = max(1, int(limit))

        query_counts = Counter(tokenize(query, self._config.min_token_length))
        query_weights = {
            token: (1.0 + math.log(count)) * self._idf[token]
            for token, count in query_counts.items()
            if token in self._idf
        }
        query_norm = math.sqrt(sum(weight * weight for weight in query_weights.values()))
        if not query_weights or query_norm == 0:
            return []

        scored: list[tuple[float, int]] = []
        for position, record in enumerate(self._chunks):
            weights = self._weights[position]
            dot = sum(weight * weights.get(token, 0.0) for token, weight in query_weights.items())
            if dot <= 0:
                continue
            score = dot / (query_norm * self._norms[position])
            scored.append((score, position))

        scored.sort(
            key=lambda item: (
                -item[0],
                self._chunks[item[1]]["doc_path"],
                self._chunks[item[1]]["start_line"],
            )
        )

        hits: list[SearchHit] = []
        for score, position in scored[:limit]:
            record = self._chunks[position]
            hits.append(
                SearchHit(
                    chunk_id=str(record["chunk_id"]),
                    doc_path=str(record["doc_path"]),
                    doc_title=str(record["doc_title"]),
                    heading_path=tuple(record.get("heading_path", [])),
                    start_line=int(record["start_line"]),
                    end_line=int(record["end_line"]),
                    score=score,
                    text=str(record["text"]),
                )
            )
        return hits
