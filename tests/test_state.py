import tempfile
import unittest
from pathlib import Path

from tts_enhance.state import (BACKUP_CORRUPT, NOTHING, RESTORED, STEAM_REPLACED, is_our_output, prepare_backup,
                               read_state, record_write, restore)


class StateTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.p = Path(self._tmp.name) / "1.json"
        self.p.write_text("stock")

    def tearDown(self):
        self._tmp.cleanup()

    def orig(self):
        return self.p.with_name("1.json.tts-enhance.orig")

    def ours(self, text, applied):
        self.p.write_text(text)
        record_write(self.p, applied)

    def test_first_backup_and_record(self):
        prepare_backup(self.p)
        self.assertEqual(self.orig().read_text(), "stock")
        self.ours("patched", ["a"])
        self.assertTrue(is_our_output(self.p))
        self.assertEqual(read_state(self.p)["applied"], ["a"])

    def test_backup_kept_while_file_is_our_output(self):
        prepare_backup(self.p)
        self.ours("patched", ["a"])
        prepare_backup(self.p)
        self.assertEqual(self.orig().read_text(), "stock")
        self.ours("patched more", ["b"])
        self.assertEqual(read_state(self.p)["applied"], ["a", "b"])

    def test_steam_update_takes_a_fresh_backup(self):
        prepare_backup(self.p)
        self.ours("patched", ["a"])
        self.p.write_text("new stock from steam")
        prepare_backup(self.p)
        self.assertEqual(self.orig().read_text(), "new stock from steam")
        self.assertEqual(read_state(self.p)["applied"], [])

    def test_restore(self):
        prepare_backup(self.p)
        self.ours("patched", ["a"])
        self.assertEqual(restore(self.p), RESTORED)
        self.assertEqual(self.p.read_text(), "stock")
        self.assertFalse(self.orig().exists())
        self.assertIsNone(read_state(self.p))

    def test_restore_after_steam_update_leaves_the_file(self):
        prepare_backup(self.p)
        self.ours("patched", ["a"])
        self.p.write_text("new stock from steam")
        self.assertEqual(restore(self.p), STEAM_REPLACED)
        self.assertEqual(self.p.read_text(), "new stock from steam")
        self.assertFalse(self.orig().exists())

    def test_restore_refuses_when_backup_was_altered(self):
        prepare_backup(self.p)
        self.ours("patched", ["a"])
        self.orig().write_text("tampered")
        self.assertEqual(restore(self.p), BACKUP_CORRUPT)
        self.assertEqual(self.p.read_text(), "patched")
        self.assertEqual(self.orig().read_text(), "tampered")
        self.assertIsNotNone(read_state(self.p))

    def test_no_temp_files_left_behind(self):
        prepare_backup(self.p)
        self.ours("patched", ["a"])
        self.assertEqual(list(self.p.parent.glob("*.tmp")), [])
        restore(self.p)
        self.assertEqual(list(self.p.parent.glob("*.tmp")), [])

    def test_bytes_preserved_exactly(self):
        stock = "caf\u00e9\r\n".encode("utf-8")
        self.p.write_bytes(stock)
        prepare_backup(self.p)
        self.assertEqual(self.orig().read_bytes(), stock)
        self.p.write_bytes(b"patched\r\n")
        record_write(self.p, ["a"])
        self.assertEqual(restore(self.p), RESTORED)
        self.assertEqual(self.p.read_bytes(), stock)

    def test_restore_without_state(self):
        self.assertEqual(restore(self.p), NOTHING)
