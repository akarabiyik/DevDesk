from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from .config import IndexConfig

SUPPORTED_SUFFIXES = frozenset({".md", ".txt"})

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")


class DocumentError(RuntimeError):
    """Belge okuma veya parçalama sırasında oluşan hata."""


@dataclass(frozen=True)
class Document:
    path: str
    title: str
    sha256: str
    size: int
    text: str


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    doc_path: str
    doc_title: str
    heading_path: tuple[str, ...]
    start_line: int
    end_line: int
    text: str

    @property
    def heading(self) -> str:
        return " > ".join(self.heading_path)

    def to_dict(self) -> dict:
        return {
            "chunk_id": self.chunk_id,
            "doc_path": self.doc_path,
            "doc_title": self.doc_title,
            "heading_path": list(self.heading_path),
            "start_line": self.start_line,
            "end_line": self.end_line,
            "text": self.text,
        }


@dataclass
class _Section:
    heading_path: tuple[str, ...]
    lines: list[tuple[int, str]]


def load_documents(docs_dir: Path) -> list[Document]:
    """docs klasöründeki yalnızca Markdown ve TXT dosyalarını okur.

    Dosya satırları olduğu gibi korunur; her belgenin SHA-256 özeti alınır.
    Okunamayan dosya, adı ve nedeniyle birlikte DocumentError olarak bildirilir.
    """
    docs_dir = Path(docs_dir)
    if not docs_dir.exists():
        return []
    if not docs_dir.is_dir():
        raise DocumentError(f"Belge yolu bir klasör değil: {docs_dir}")

    try:
        candidates = [
            path
            for path in docs_dir.rglob("*")
            if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES
        ]
    except OSError as exc:
        raise DocumentError(f"Belge klasörü taranamadı: {docs_dir} ({exc})") from exc

    documents: list[Document] = []
    for path in sorted(candidates, key=lambda item: item.as_posix()):
        relative = path.relative_to(docs_dir).as_posix()
        try:
            raw = path.read_bytes()
            text = raw.decode("utf-8-sig")
        except (OSError, UnicodeDecodeError) as exc:
            raise DocumentError(f"Belge okunamadı: {relative} ({exc})") from exc
        documents.append(
            Document(
                path=relative,
                title=_document_title(
                    text,
                    path.stem,
                    parse_headings=path.suffix.lower() == ".md",
                ),
                sha256=hashlib.sha256(raw).hexdigest(),
                size=len(raw),
                text=text,
            )
        )
    return documents


def documents_manifest(documents: list[Document]) -> dict[str, dict]:
    return {
        document.path: {"sha256": document.sha256, "size": document.size}
        for document in documents
    }


def chunk_documents(documents: list[Document], config: IndexConfig) -> list[Chunk]:
    """Belgeleri önce başlıklara göre, sonra kelime hedefine göre parçalar.

    Her parçanın metni özgün dosya satırlarından birebir alınır; satır
    numaraları Python tarafında hesaplanır. Parça kimliği belge yolu, içerik
    özeti ve parça sırasından üretilir; belge değişmedikçe aynı kalır.
    """
    chunks: list[Chunk] = []
    for document in documents:
        sections = _sections(
            document.text,
            parse_headings=document.path.lower().endswith(".md"),
        )
        ordinal = 0
        for section in sections:
            parts = _split_lines(
                section.lines,
                max_words=config.chunk_max_words,
                min_words=config.chunk_min_words,
            )
            for part in parts:
                trimmed = _trim_blank_lines(part)
                if not trimmed:
                    continue
                body = "\n".join(text for _, text in trimmed)
                if not body.strip():
                    continue
                ordinal += 1
                chunks.append(
                    Chunk(
                        chunk_id=_chunk_id(document, ordinal),
                        doc_path=document.path,
                        doc_title=document.title,
                        heading_path=section.heading_path,
                        start_line=trimmed[0][0],
                        end_line=trimmed[-1][0],
                        text=body,
                    )
                )
    return chunks


def _chunk_id(document: Document, ordinal: int) -> str:
    # İçerik özeti kimliğe girer: belge değişirse eski parça kimlikleri geçersiz olur.
    return f"{document.path}#{document.sha256[:12]}#{ordinal}"


def _document_title(text: str, fallback: str, parse_headings: bool) -> str:
    if parse_headings:
        fenced = False
        for line in text.splitlines():
            if _FENCE_RE.match(line):
                fenced = not fenced
                continue
            if fenced:
                continue
            match = _HEADING_RE.match(line)
            if match and len(match.group(1)) == 1:
                return match.group(2).strip()
    return fallback


def _sections(text: str, parse_headings: bool) -> list[_Section]:
    if not parse_headings:
        lines = [(number, line) for number, line in enumerate(text.splitlines(), start=1)]
        return [_Section(heading_path=(), lines=lines)] if _has_content(lines) else []

    sections: list[_Section] = []
    stack: list[tuple[int, str]] = []
    current = _Section(heading_path=(), lines=[])
    fenced = False

    for line_number, line in enumerate(text.splitlines(), start=1):
        if _FENCE_RE.match(line):
            fenced = not fenced
        heading = None if fenced else _HEADING_RE.match(line)
        if heading:
            level = len(heading.group(1))
            title = heading.group(2).strip()
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, title))
            if _has_content(current.lines):
                sections.append(current)
            current = _Section(
                heading_path=tuple(item for _, item in stack),
                lines=[],
            )
            continue
        current.lines.append((line_number, line))

    if _has_content(current.lines):
        sections.append(current)
    return sections


def _has_content(lines: list[tuple[int, str]]) -> bool:
    return any(text.strip() for _, text in lines)


def _trim_blank_lines(lines: list[tuple[int, str]]) -> list[tuple[int, str]]:
    trimmed = list(lines)
    while trimmed and not trimmed[0][1].strip():
        trimmed.pop(0)
    while trimmed and not trimmed[-1][1].strip():
        trimmed.pop()
    return trimmed


def _word_count(lines: list[tuple[int, str]]) -> int:
    return sum(len(text.split()) for _, text in lines)


def _split_lines(
    lines: list[tuple[int, str]],
    max_words: int,
    min_words: int,
) -> list[list[tuple[int, str]]]:
    """Uzun bölümleri satır sınırlarını koruyarak kelime hedefine böler."""
    if not lines:
        return []
    total = _word_count(lines)
    if total <= max_words:
        return [lines]

    parts: list[list[tuple[int, str]]] = []
    start = 0
    count = len(lines)
    while start < count:
        remaining = _word_count(lines[start:])
        if remaining <= max_words:
            parts.append(lines[start:])
            break
        if remaining <= max_words + min_words:
            # Son iki parçayı dengeli böl: çok kısa bir kuyruk bırakma.
            target = remaining // 2
        else:
            target = max_words

        words = 0
        end = start
        while end < count and words < target:
            words += len(lines[end][1].split())
            end += 1
        if end == start:
            end = start + 1
        parts.append(lines[start:end])
        start = end
    return parts
