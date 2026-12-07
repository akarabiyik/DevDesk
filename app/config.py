from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} ortam değişkeni tam sayı olmalı, alınan: {raw!r}") from exc


def _env_path(name: str, default: Path) -> Path:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path.resolve()


def load_env_file() -> None:
    """Varsa proje kökündeki .env dosyasını ortama yükler (değerleri ezmeden)."""
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(PROJECT_ROOT / ".env", override=False)


@dataclass(frozen=True)
class IndexConfig:
    """Parçalama ve TF-IDF indeks parametreleri."""

    chunk_max_words: int = 250
    chunk_min_words: int = 100
    min_token_length: int = 2
    max_results: int = 6
    tokenizer_version: int = 1

    def __post_init__(self) -> None:
        if self.chunk_max_words < 1:
            raise ValueError("chunk_max_words pozitif olmalı.")
        if self.chunk_min_words < 0 or self.chunk_min_words >= self.chunk_max_words:
            raise ValueError("chunk_min_words 0 ile chunk_max_words arasında olmalı.")
        if self.min_token_length < 1:
            raise ValueError("min_token_length en az 1 olmalı.")
        if self.max_results < 1:
            raise ValueError("max_results en az 1 olmalı.")

    def as_dict(self) -> dict:
        return {
            "chunk_max_words": self.chunk_max_words,
            "chunk_min_words": self.chunk_min_words,
            "min_token_length": self.min_token_length,
            "max_results": self.max_results,
            "tokenizer_version": self.tokenizer_version,
        }

    def fingerprint(self) -> str:
        """İndeksin içeriğini etkileyen ayarların özeti.

        max_results yalnızca arama davranışını etkilediği için özete dahil
        edilmez; değişmesi gereksiz indeks yenilemeye yol açmaz.
        """
        payload = {
            "chunk_max_words": self.chunk_max_words,
            "chunk_min_words": self.chunk_min_words,
            "min_token_length": self.min_token_length,
            "tokenizer_version": self.tokenizer_version,
        }
        encoded = json.dumps(payload, sort_keys=True).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    @classmethod
    def from_env(cls) -> "IndexConfig":
        return cls(
            chunk_max_words=_env_int("DEVDESK_CHUNK_MAX_WORDS", 250),
            chunk_min_words=_env_int("DEVDESK_CHUNK_MIN_WORDS", 100),
            min_token_length=_env_int("DEVDESK_MIN_TOKEN_LENGTH", 2),
            max_results=_env_int("DEVDESK_MAX_SEARCH_RESULTS", 6),
        )


@dataclass(frozen=True)
class Settings:
    docs_dir: Path
    data_dir: Path
    openai_model: str = "gpt-4o-mini"
    index: IndexConfig = field(default_factory=IndexConfig)
    max_agent_steps: int = 5

    def __post_init__(self) -> None:
        if self.max_agent_steps < 1:
            raise ValueError("max_agent_steps en az 1 olmalı.")
        if not self.openai_model.strip():
            raise ValueError("openai_model boş olamaz.")

    @classmethod
    def from_env(cls) -> "Settings":
        model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
        return cls(
            docs_dir=_env_path("DEVDESK_DOCS_DIR", PROJECT_ROOT / "docs"),
            data_dir=_env_path("DEVDESK_DATA_DIR", PROJECT_ROOT / "data"),
            openai_model=model,
            index=IndexConfig.from_env(),
            max_agent_steps=_env_int("DEVDESK_MAX_AGENT_STEPS", 5),
        )
