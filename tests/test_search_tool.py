import tempfile
import unittest
from pathlib import Path

from app.config import IndexConfig
from app.search.tfidf import TfidfIndex
from app.search.tool import (
    MAX_QUERY_CHARS,
    MAX_RESULTS,
    DocumentSearchTool,
    SearchToolError,
)
from tests.fakes import make_chunk


class DocumentSearchToolTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.docs_dir = Path(self._tmp.name)
        chunks = [
            make_chunk(
                "doc-a#1",
                "a.md",
                "Ticket oluşturmak için POST /v1/tickets kullanılır. project_id zorunludur.",
            ),
            make_chunk(
                "doc-b#1",
                "b.md",
                "Hız sınırı dakikada 120 istektir; 429 yanıtı Retry-After başlığı döndürür.",
            ),
            make_chunk(
                "doc-c#1",
                "c.md",
                "Kurulum için pip install devdesk komutunu çalıştırın.",
            ),
            make_chunk(
                "doc-d#1",
                "d.md",
                "Webhook olayları ticket.created ve comment.created değerleridir.",
            ),
        ]
        self.index = TfidfIndex.build(chunks, IndexConfig(chunk_max_words=1000))
        self.tool = DocumentSearchTool(self.index, self.docs_dir)

    def tearDown(self):
        self._tmp.cleanup()

    def test_at_most_three_results_even_if_k_is_large(self):
        results = self.tool("ticket devdesk webhook kurulum", k=10)
        self.assertLessEqual(len(results), MAX_RESULTS)

    def test_result_fields_and_original_text(self):
        results = self.tool("POST /v1/tickets project_id", k=1)
        self.assertEqual(len(results), 1)
        payload = results[0].to_dict()
        self.assertEqual(
            set(payload),
            {
                "chunk_id",
                "dosya_yolu",
                "baslik",
                "baslangic_satiri",
                "bitis_satiri",
                "metin",
                "benzerlik_puani",
            },
        )
        self.assertEqual(payload["chunk_id"], "doc-a#1")
        self.assertEqual(payload["dosya_yolu"], "a.md")
        self.assertEqual(
            payload["metin"],
            "Ticket oluşturmak için POST /v1/tickets kullanılır. project_id zorunludur.",
        )
        self.assertGreater(payload["benzerlik_puani"], 0)
        self.assertLessEqual(payload["benzerlik_puani"], 1.0001)

    def test_zero_score_results_are_not_returned(self):
        self.assertEqual(self.tool("zzzz bulunmayan terim"), [])

    def test_k_limits_results(self):
        self.assertEqual(len(self.tool("ticket devdesk", k=1)), 1)

    def test_invalid_query(self):
        for query in ("", "   ", "a" * (MAX_QUERY_CHARS + 1)):
            with self.assertRaises(SearchToolError):
                self.tool(query, 3)

    def test_invalid_k(self):
        for k in (0, -1, "3", 2.5, True):
            with self.assertRaises(SearchToolError):
                self.tool("ticket", k)

    def test_path_traversal_is_rejected(self):
        index = TfidfIndex.build(
            [make_chunk("dis#1", "../gizli.md", "gizli belge içeriği")],
            IndexConfig(chunk_max_words=1000),
        )
        tool = DocumentSearchTool(index, self.docs_dir)
        self.assertEqual(tool("gizli belge"), [])

    def test_absolute_path_is_rejected(self):
        outside = (self.docs_dir.parent / "gizli.md").as_posix()
        index = TfidfIndex.build(
            [make_chunk("dis#1", outside, "gizli belge içeriği")],
            IndexConfig(chunk_max_words=1000),
        )
        tool = DocumentSearchTool(index, self.docs_dir)
        self.assertEqual(tool("gizli belge"), [])


if __name__ == "__main__":
    unittest.main()
