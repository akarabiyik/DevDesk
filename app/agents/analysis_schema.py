from __future__ import annotations

from dataclasses import dataclass

from .errors import AgentError

DOC_TYPES = ("kurulum", "api", "yetki", "hata-giderme", "surum-notu")

DOC_TYPE_LABELS = {
    "kurulum": "Kurulum",
    "api": "API",
    "yetki": "Yetki",
    "hata-giderme": "Hata giderme",
    "surum-notu": "Sürüm notu",
}


class AnalysisValidationError(AgentError):
    """Model çıktısı beklenen şemaya uymadığında yükseltilir."""

    def __init__(self, problems: list[str] | tuple[str, ...]):
        self.problems = tuple(problems)
        super().__init__("Analiz çıktısı doğrulanamadı: " + "; ".join(self.problems))


@dataclass(frozen=True)
class KeyFact:
    fact: str
    chunk_ids: tuple[str, ...]

    def to_dict(self) -> dict:
        return {"fact": self.fact, "chunk_ids": list(self.chunk_ids)}

    @classmethod
    def from_dict(cls, payload: dict) -> "KeyFact":
        return cls(
            fact=str(payload["fact"]),
            chunk_ids=tuple(str(item) for item in payload["chunk_ids"]),
        )


@dataclass(frozen=True)
class AnalysisContent:
    doc_type: str
    headings: tuple[str, ...]
    version: str | None
    key_facts: tuple[KeyFact, ...]


def validate_analysis_payload(
    payload,
    allowed_chunk_ids: set[str] | frozenset[str],
    document_text: str,
) -> AnalysisContent:
    """Modelin JSON çıktısını doğrular; eksik/hatalı alanları düzeltmez."""
    if not isinstance(payload, dict):
        raise AnalysisValidationError(["Çıktı bir JSON nesnesi olmalı."])

    problems: list[str] = []

    doc_type = payload.get("doc_type")
    if "doc_type" not in payload:
        problems.append("doc_type alanı zorunlu.")
    elif not isinstance(doc_type, str):
        problems.append("doc_type metin olmalı.")
    elif doc_type not in DOC_TYPES:
        problems.append(
            f"doc_type geçersiz: {doc_type!r}. Geçerli değerler: {', '.join(DOC_TYPES)}."
        )

    headings: tuple[str, ...] = ()
    headings_raw = payload.get("headings")
    if "headings" not in payload:
        problems.append("headings alanı zorunlu.")
    elif not isinstance(headings_raw, list):
        problems.append("headings bir liste olmalı.")
    else:
        invalid = [item for item in headings_raw if not isinstance(item, str)]
        empty = [item for item in headings_raw if isinstance(item, str) and not item.strip()]
        if invalid:
            problems.append("headings yalnızca metin öğeleri içermeli.")
        elif empty:
            problems.append("headings boş metin içeremez.")
        else:
            headings = tuple(headings_raw)

    version: str | None = None
    if "version" not in payload:
        problems.append("version alanı zorunlu (sürüm yoksa null olmalı).")
    else:
        version_raw = payload["version"]
        if version_raw is not None:
            if not isinstance(version_raw, str) or not version_raw.strip():
                problems.append("version null veya boş olmayan bir metin olmalı.")
            elif version_raw not in document_text:
                problems.append(
                    f"version belgede açıkça bulunmuyor: {version_raw!r}."
                )
            else:
                version = version_raw

    key_facts: list[KeyFact] = []
    facts_raw = payload.get("key_facts")
    if "key_facts" not in payload:
        problems.append("key_facts alanı zorunlu.")
    elif not isinstance(facts_raw, list):
        problems.append("key_facts bir liste olmalı.")
    else:
        for position, item in enumerate(facts_raw):
            prefix = f"key_facts[{position}]"
            if not isinstance(item, dict):
                problems.append(f"{prefix} bir nesne olmalı.")
                continue
            fact = item.get("fact")
            if not isinstance(fact, str) or not fact.strip():
                problems.append(f"{prefix}.fact boş olmayan bir metin olmalı.")
                continue
            chunk_ids = item.get("chunk_ids")
            if not isinstance(chunk_ids, list) or not chunk_ids:
                problems.append(f"{prefix}.chunk_ids boş olmayan bir liste olmalı.")
                continue
            valid_ids: list[str] = []
            ids_ok = True
            for chunk_id in chunk_ids:
                if not isinstance(chunk_id, str):
                    problems.append(f"{prefix}.chunk_ids yalnızca metin içermeli.")
                    ids_ok = False
                elif chunk_id not in allowed_chunk_ids:
                    problems.append(
                        f"{prefix}.chunk_ids bilinmeyen kaynak kimliği içeriyor: {chunk_id!r}."
                    )
                    ids_ok = False
                else:
                    valid_ids.append(chunk_id)
            if ids_ok:
                key_facts.append(KeyFact(fact=fact, chunk_ids=tuple(valid_ids)))

    if problems:
        raise AnalysisValidationError(problems)

    return AnalysisContent(
        doc_type=doc_type,
        headings=headings,
        version=version,
        key_facts=tuple(key_facts),
    )
