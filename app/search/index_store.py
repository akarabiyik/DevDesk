from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass
from pathlib import Path

from ..config import IndexConfig
from ..documents import chunk_documents, documents_manifest, load_documents
from ..utils import utc_now_iso
from .tfidf import TfidfIndex

INDEX_FORMAT_VERSION = 2
INDEX_FILENAME = "search_index.json"


@dataclass(frozen=True)
class IndexInfo:
    built_at: str | None
    document_count: int
    chunk_count: int
    reused: bool
    rebuilt: bool
    reasons: tuple[str, ...] = ()

    @property
    def is_empty(self) -> bool:
        return self.document_count == 0


class IndexManager:
    """TF-IDF indeksini data/ altında önbellekler.

    Önbellek; belge içerik özetleri ve parçalama/indeks yapılandırmasının özeti
    değişmediği sürece yeniden kullanılır. İndeks oluşturmak API çağrısı
    gerektirmez.
    """

    def __init__(self, docs_dir: Path, data_dir: Path, config: IndexConfig):
        self._docs_dir = Path(docs_dir)
        self._data_dir = Path(data_dir)
        self._config = config
        self._index_path = self._data_dir / INDEX_FILENAME
        self._lock = threading.RLock()
        self._index: TfidfIndex | None = None
        self._info: IndexInfo | None = None

    @property
    def index_path(self) -> Path:
        return self._index_path

    @property
    def config(self) -> IndexConfig:
        return self._config

    def get_index(self) -> tuple[TfidfIndex, IndexInfo]:
        with self._lock:
            if self._index is None or self._info is None:
                self._index, self._info = self._load_or_rebuild(force=False)
            return self._index, self._info

    def rebuild(self) -> IndexInfo:
        with self._lock:
            self._index, self._info = self._load_or_rebuild(force=True)
            return self._info

    def _load_or_rebuild(self, force: bool) -> tuple[TfidfIndex, IndexInfo]:
        documents = load_documents(self._docs_dir)
        manifest = documents_manifest(documents)
        config_hash = self._config.fingerprint()

        reasons: list[str] = []
        if force:
            reasons.append("kullanıcı yeniden işlemeyi istedi")
        else:
            cache = self._read_cache()
            if cache is None:
                reasons.append("önbellek bulunamadı")
            else:
                reasons = self._validate(cache, manifest, config_hash)
                if not reasons:
                    try:
                        index = TfidfIndex.from_dict(
                            {"chunks": cache["chunks"], "idf": cache["idf"]},
                            self._config,
                        )
                    except (KeyError, TypeError, ValueError):
                        reasons.append("önbellek içeriği bozuk")
                    else:
                        return index, IndexInfo(
                            built_at=cache.get("built_at"),
                            document_count=len(manifest),
                            chunk_count=index.chunk_count,
                            reused=True,
                            rebuilt=False,
                        )

        chunks = chunk_documents(documents, self._config)
        index = TfidfIndex.build(chunks, self._config)
        built_at = utc_now_iso()
        payload = {
            "format_version": INDEX_FORMAT_VERSION,
            "config_hash": config_hash,
            "config": self._config.as_dict(),
            "documents": manifest,
            "built_at": built_at,
            "chunks": index.to_dict()["chunks"],
            "idf": index.to_dict()["idf"],
        }
        self._write_cache(payload)
        return index, IndexInfo(
            built_at=built_at,
            document_count=len(manifest),
            chunk_count=index.chunk_count,
            reused=False,
            rebuilt=True,
            reasons=tuple(reasons),
        )

    def _read_cache(self) -> dict | None:
        if not self._index_path.exists():
            return None
        try:
            payload = json.loads(self._index_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        return payload if isinstance(payload, dict) else None

    def _validate(self, cache: dict, manifest: dict[str, dict], config_hash: str) -> list[str]:
        reasons: list[str] = []
        if cache.get("format_version") != INDEX_FORMAT_VERSION:
            reasons.append("önbellek biçimi değişti")
        if cache.get("config_hash") != config_hash:
            reasons.append("parçalama/indeks yapılandırması değişti")

        cached_documents = cache.get("documents")
        if not isinstance(cached_documents, dict):
            return reasons + ["önbellekteki belge listesi eksik"]

        for path in sorted(set(manifest) - set(cached_documents)):
            reasons.append(f"belge eklendi: {path}")
        for path in sorted(set(cached_documents) - set(manifest)):
            reasons.append(f"belge silindi: {path}")
        for path in sorted(set(manifest) & set(cached_documents)):
            cached_sha = (cached_documents.get(path) or {}).get("sha256")
            if cached_sha != manifest[path]["sha256"]:
                reasons.append(f"belge değişti: {path}")

        if manifest and not cache.get("chunks"):
            reasons.append("indeks boş")
        if manifest and not cache.get("idf"):
            reasons.append("indeks verisi eksik")
        return reasons

    def _write_cache(self, payload: dict) -> None:
        self._data_dir.mkdir(parents=True, exist_ok=True)
        temporary = self._index_path.with_name(self._index_path.name + ".tmp")
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )
        os.replace(temporary, self._index_path)
