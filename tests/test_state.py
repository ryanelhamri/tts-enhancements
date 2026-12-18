import hashlib
import tempfile
import unittest
from pathlib import Path

from tts_enhance.state import (BACKUP_CORRUPT, BACKUP_MISSING, NOTHING, RESTORED, STEAM_REPLACED, BackupError,
                               is_our_output, prepare_backup, read_state, record_write, restore)


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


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

    def test_crash_before_record_write_still_counts_as_ours(self):
        prepare_backup(self.p, sha("patched"))
        self.p.write_text("patched")  # the mod write landed, then the run died before record_write
        self.assertEqual(read_state(self.p)["pending_sha256"], sha("patched"))
        self.assertEqual(restore(self.p), RESTORED)
        self.assertEqual(self.p.read_text(), "stock")

    def test_crash_before_record_write_then_add_keeps_the_stock_backup(self):
        prepare_backup(self.p, sha("patched"))
        self.p.write_text("patched")
        prepare_backup(self.p, sha("patched more"))
        self.assertEqual(self.orig().read_text(), "stock")
        self.p.write_text("patched more")
        record_write(self.p, ["b"])
        st = read_state(self.p)
        self.assertEqual(st["written_sha256"], sha("patched more"))
        self.assertNotIn("pending_sha256", st)
        self.assertEqual(restore(self.p), RESTORED)
        self.assertEqual(self.p.read_text(), "stock")

    def test_missing_backup_refuses_to_back_up_our_own_output(self):
        prepare_backup(self.p, sha("patched"))
        self.ours("patched", ["a"])
        self.orig().unlink()
        with self.assertRaises(BackupError) as cm:
            prepare_backup(self.p, sha("patched more"))
        self.assertIn("the backup copy is missing and this file already has enhancements in it", str(cm.exception))
        self.assertIn("1.json", str(cm.exception))
        self.assertFalse(self.orig().exists())
        self.assertEqual(self.p.read_text(), "patched")

    def test_restore_with_missing_backup_deletes_nothing(self):
        prepare_backup(self.p)
        self.ours("patched", ["a"])
        self.orig().unlink()
        self.assertEqual(restore(self.p), BACKUP_MISSING)
        self.assertEqual(self.p.read_text(), "patched")
        self.assertIsNotNone(read_state(self.p))

    def test_steam_update_after_a_pending_write_takes_a_fresh_backup(self):
        prepare_backup(self.p, sha("patched"))
        self.p.write_text("new stock from steam")
        prepare_backup(self.p, sha("new patched"))
        self.assertEqual(self.orig().read_text(), "new stock from steam")
        self.assertEqual(read_state(self.p)["applied"], [])
        self.assertEqual(restore(self.p), RESTORED)
        self.assertEqual(self.p.read_text(), "new stock from steam")

    def test_two_interrupted_runs_in_a_row_still_count_as_ours(self):
        prepare_backup(self.p, sha("patched"))
        self.p.write_text("patched")  # run 1: write landed, record_write never ran
        prepare_backup(self.p, sha("patched more"))  # run 2: the write then fails, file stays "patched"
        self.assertEqual(read_state(self.p)["written_sha256"], sha("patched"))
        self.assertEqual(restore(self.p), RESTORED)
        self.assertEqual(self.p.read_bytes(), b"stock")

    def test_backup_without_a_record_is_not_overwritten(self):
        prepare_backup(self.p, sha("patched"))
        self.ours("patched", ["a"])
        self.p.with_name("1.json.tts-enhance.json").unlink()
        with self.assertRaises(BackupError) as cm:
            prepare_backup(self.p, sha("patched more"))
        msg = str(cm.exception)
        self.assertIn("found a backup copy", msg)
        self.assertIn("1.json.tts-enhance.orig", msg)
        self.assertIn("its record is missing or unreadable, so nothing was changed", msg)
        self.assertEqual(self.orig().read_text(), "stock")

    def test_backup_with_an_unreadable_record_is_not_overwritten(self):
        prepare_backup(self.p, sha("patched"))
        self.ours("patched", ["a"])
        self.p.with_name("1.json.tts-enhance.json").write_text("{not json")
        with self.assertRaises(BackupError):
            prepare_backup(self.p, sha("patched more"))
        self.assertEqual(self.orig().read_text(), "stock")

    def test_restore_without_a_record_keeps_the_backup(self):
        prepare_backup(self.p)
        self.ours("patched", ["a"])
        self.p.with_name("1.json.tts-enhance.json").unlink()
        self.assertEqual(restore(self.p), NOTHING)
        self.assertEqual(self.orig().read_text(), "stock")
        self.assertEqual(self.p.read_text(), "patched")
