import tempfile
import unittest
from pathlib import Path

from app.config import IndexConfig
from app.search.index_store import INDEX_FILENAME, IndexManager


class IndexCacheTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.docs = self.root / "docs"
        self.docs.mkdir()
        self.doc = self.docs / "a.md"
        self.doc.write_text(
            "# A\n\nTicket API açıklaması ve project_id alanı.\n",
            encoding="utf-8",
        )
        self.data = self.root / "data"
        self.config = IndexConfig(chunk_max_words=500)

    def tearDown(self):
        self._tmp.cleanup()

    def manager(self, config: IndexConfig | None = None) -> IndexManager:
        return IndexManager(self.docs, self.data, config or self.config)

    def test_first_build_then_reuse(self):
        _, info = self.manager().get_index()
        self.assertTrue(info.rebuilt)
        path = self.data / INDEX_FILENAME
        self.assertTrue(path.exists())
        mtime = path.stat().st_mtime_ns

        _, reused = self.manager().get_index()
        self.assertTrue(reused.reused)
        self.assertFalse(reused.rebuilt)
        self.assertEqual(path.stat().st_mtime_ns, mtime)

    def test_changed_document_rebuilds(self):
        self.manager().get_index()
        self.doc.write_text("# A\n\nDeğişti.\n", encoding="utf-8")
        _, info = self.manager().get_index()
        self.assertTrue(info.rebuilt)
        self.assertIn("belge değişti: a.md", info.reasons)

    def test_added_and_removed_documents_rebuild(self):
        self.manager().get_index()
        extra = self.docs / "b.md"
        extra.write_text("# B\n\nYeni belge.\n", encoding="utf-8")
        _, info = self.manager().get_index()
        self.assertIn("belge eklendi: b.md", info.reasons)

        extra.unlink()
        _, info = self.manager().get_index()
        self.assertIn("belge silindi: b.md", info.reasons)

    def test_config_change_rebuilds(self):
        self.manager().get_index()
        changed = IndexConfig(chunk_max_words=300)
        _, info = self.manager(changed).get_index()
        self.assertTrue(info.rebuilt)
        self.assertIn("parçalama/indeks yapılandırması değişti", info.reasons)

    def test_force_rebuild(self):
        manager = self.manager()
        manager.get_index()
        info = manager.rebuild()
        self.assertTrue(info.rebuilt)
        self.assertIn("kullanıcı yeniden işlemeyi istedi", info.reasons)

    def test_corrupt_cache_rebuilds(self):
        self.data.mkdir(parents=True)
        (self.data / INDEX_FILENAME).write_text("bozuk json", encoding="utf-8")
        _, info = self.manager().get_index()
        self.assertTrue(info.rebuilt)
        self.assertIn("önbellek bulunamadı", info.reasons)


if __name__ == "__main__":
    unittest.main()
