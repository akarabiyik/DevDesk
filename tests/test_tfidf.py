import unittest

from app.config import IndexConfig
from app.search.tfidf import TfidfIndex, tokenize
from tests.fakes import make_chunk


class TokenizeTests(unittest.TestCase):
    def test_turkish_case_folding(self):
        self.assertEqual(tokenize("İNDEKS"), ["indeks"])

    def test_diacritics_are_normalized(self):
        self.assertEqual(tokenize("yapılandırma"), tokenize("yapilandirma"))

    def test_identifiers_are_preserved(self):
        tokens = tokenize("POST /v1/tickets için ticket_id alanı")
        self.assertIn("post", tokens)
        self.assertIn("v1/tickets", tokens)
        self.assertIn("ticket_id", tokens)

    def test_stopwords_are_removed(self):
        self.assertNotIn("ve", tokenize("ticket ve proje"))


class SearchTests(unittest.TestCase):
    def setUp(self):
        chunks = [
            make_chunk(
                "c1",
                "04-api.md",
                "Ticket oluşturmak için POST /v1/tickets uç noktasını kullanın. "
                "project_id ve title zorunludur.",
            ),
            make_chunk(
                "c2",
                "05-cli.md",
                "Talepleri listelemek için devdesk tickets list komutunu çalıştırın.",
            ),
            make_chunk(
                "c3",
                "02-kurulum.md",
                "Kurulum için pip install devdesk komutunu çalıştırın.",
            ),
        ]
        self.index = TfidfIndex.build(
            chunks,
            IndexConfig(chunk_max_words=1000),
        )

    def test_relevant_chunk_ranks_first(self):
        hits = self.index.search("POST /v1/tickets ile ticket oluşturma")
        self.assertTrue(hits)
        self.assertEqual(hits[0].doc_path, "04-api.md")

    def test_cli_query_ranks_cli_document(self):
        hits = self.index.search("devdesk tickets list")
        self.assertTrue(hits)
        self.assertEqual(hits[0].doc_path, "05-cli.md")

    def test_no_match_returns_empty(self):
        self.assertEqual(self.index.search("zzzz bilinmeyen"), [])

    def test_top_k_limits_results(self):
        hits = self.index.search("ticket devdesk", top_k=1)
        self.assertEqual(len(hits), 1)


if __name__ == "__main__":
    unittest.main()
