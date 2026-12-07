import tempfile
import unittest
from pathlib import Path

from app.config import PROJECT_ROOT, IndexConfig
from app.documents import Document, DocumentError, chunk_documents, load_documents


class ChunkingTests(unittest.TestCase):
    def test_heading_path_and_fenced_code(self):
        text = (
            "# DevDesk Rehberi\n\nGiriş metni.\n\n"
            "## Kurulum\n\nAdımlar burada.\n\n"
            "```bash\n# bu bir kod yorumu\necho merhaba\n```\n\n"
            "Son paragraf.\n"
        )
        document = Document(
            path="rehber.md",
            title="DevDesk Rehberi",
            sha256="abc",
            size=len(text),
            text=text,
        )
        chunks = chunk_documents([document], IndexConfig(chunk_max_words=1000))
        headings = {chunk.heading_path for chunk in chunks}
        self.assertIn(("DevDesk Rehberi", "Kurulum"), headings)
        joined = " ".join(" ".join(chunk.heading_path) for chunk in chunks)
        self.assertNotIn("bu bir kod yorumu", joined)
        for chunk in chunks:
            self.assertGreaterEqual(chunk.start_line, 1)
            self.assertGreaterEqual(chunk.end_line, chunk.start_line)

    def test_short_section_is_not_padded(self):
        text = "# Kısa\n\nBu bölüm yalnızca birkaç kelimeden oluşur ve doldurulmamalıdır.\n"
        document = Document(path="kisa.md", title="Kısa", sha256="abc", size=len(text), text=text)
        chunks = chunk_documents(
            [document],
            IndexConfig(chunk_max_words=250, chunk_min_words=100),
        )
        self.assertEqual(len(chunks), 1)
        self.assertLess(len(chunks[0].text.split()), 100)

    def test_long_section_splits_into_word_sized_chunks(self):
        line = " ".join(["kelime"] * 10)
        body = "\n".join(line for _ in range(20))  # 200 kelime
        text = f"# Uzun\n\n{body}\n"
        document = Document(path="uzun.md", title="Uzun", sha256="abc", size=len(text), text=text)
        chunks = chunk_documents(
            [document],
            IndexConfig(chunk_max_words=50, chunk_min_words=20),
        )
        self.assertEqual(len(chunks), 4)
        self.assertTrue(all(len(chunk.text.split()) == 50 for chunk in chunks))
        for previous, current in zip(chunks, chunks[1:]):
            self.assertLess(previous.end_line, current.start_line)

    def test_txt_is_treated_as_plain_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "notlar.txt").write_text(
                "# bu bir başlık değil\n\nDüz metin.\n",
                encoding="utf-8",
            )
            document = load_documents(root)[0]
            chunks = chunk_documents([document], IndexConfig(chunk_max_words=1000))
            self.assertEqual(len(chunks), 1)
            self.assertEqual(chunks[0].heading_path, ())


class SourceLocationTests(unittest.TestCase):
    def test_chunk_text_matches_original_lines_and_at_least_12_chunks(self):
        documents = load_documents(PROJECT_ROOT / "docs")
        total = 0
        for document in documents:
            source_lines = document.text.splitlines()
            for chunk in chunk_documents([document], IndexConfig()):
                expected = "\n".join(source_lines[chunk.start_line - 1:chunk.end_line])
                self.assertEqual(
                    chunk.text,
                    expected,
                    f"{document.path} {chunk.start_line}-{chunk.end_line}",
                )
                total += 1
        self.assertGreaterEqual(total, 12)

    def test_chunk_ids_are_stable_for_unchanged_documents(self):
        documents = load_documents(PROJECT_ROOT / "docs")
        first = [
            (chunk.doc_path, chunk.chunk_id, chunk.start_line, chunk.end_line)
            for chunk in chunk_documents(documents, IndexConfig())
        ]
        second = [
            (chunk.doc_path, chunk.chunk_id, chunk.start_line, chunk.end_line)
            for chunk in chunk_documents(documents, IndexConfig())
        ]
        self.assertEqual(first, second)

    def test_chunk_ids_change_when_document_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "a.md"
            path.write_text("# A\n\nİlk metin.\n", encoding="utf-8")
            before = {
                chunk.chunk_id
                for chunk in chunk_documents(load_documents(root), IndexConfig())
            }
            path.write_text("# A\n\nDeğişen metin.\n", encoding="utf-8")
            after = {
                chunk.chunk_id
                for chunk in chunk_documents(load_documents(root), IndexConfig())
            }
            self.assertTrue(before)
            self.assertTrue(before.isdisjoint(after))


class LoadDocumentsTests(unittest.TestCase):
    def test_only_markdown_and_txt_files_are_loaded(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.md").write_text("# A\n", encoding="utf-8")
            (root / "b.txt").write_text("B\n", encoding="utf-8")
            (root / "c.pdf").write_text("C\n", encoding="utf-8")
            (root / "d.py").write_text("print('d')\n", encoding="utf-8")
            paths = {document.path for document in load_documents(root)}
            self.assertEqual(paths, {"a.md", "b.txt"})

    def test_hash_changes_with_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "a.md"
            path.write_text("# A\n\nİlk içerik.\n", encoding="utf-8")
            first = load_documents(root)[0]
            path.write_text("# A\n\nDeğişen içerik.\n", encoding="utf-8")
            second = load_documents(root)[0]
            self.assertNotEqual(first.sha256, second.sha256)
            self.assertEqual(second.path, "a.md")

    def test_missing_folder_returns_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(load_documents(Path(tmp) / "yok"), [])

    def test_empty_folder_returns_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(load_documents(Path(tmp)), [])

    def test_unreadable_file_reports_path_and_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "bozuk.md").write_bytes(b"\xff\xfe\x00bozuk")
            with self.assertRaises(DocumentError) as context:
                load_documents(root)
            self.assertIn("bozuk.md", str(context.exception))


if __name__ == "__main__":
    unittest.main()
