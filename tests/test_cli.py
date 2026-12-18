import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.fixtures import mod_text
from tts_enhance.__main__ import main
from tts_enhance.state import sha256_file


def write_enh(root: Path, eid: str, field: str, patches: list[tuple[str, str]],
              mod: int = 999, mod_name: str = "Fixture Mod") -> None:
    d = root / eid
    d.mkdir(parents=True)
    lines = [f'id = "{eid}"', f'description = "test {eid}"', f"mod = {mod}", f'mod_name = "{mod_name}"',
             'object = { guid = "46ccee", nickname = "Yellow Machine" }', f'field = "{field}"', "requires = []"]
    for n, (find, replace) in enumerate(patches, 1):
        (d / f"{n:02}.find.txt").write_text(find + "\n", encoding="utf-8")
        (d / f"{n:02}.replace.txt").write_text(replace + "\n", encoding="utf-8")
        lines += ["", "[[patch]]", f'find = "{n:02}.find.txt"', f'replace = "{n:02}.replace.txt"', "count = 1"]
    (d / "manifest.toml").write_text("\n".join(lines) + "\n", encoding="utf-8")


class CliTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.tts = root / "tts"
        (self.tts / "Mods" / "Workshop").mkdir(parents=True)
        self.mod = self.tts / "Mods" / "Workshop" / "999.json"
        self.stock = mod_text()
        self.mod.write_text(self.stock, encoding="utf-8", newline="")
        self.orig = self.mod.with_name("999.json.tts-enhance.orig")
        self.enh = root / "enhancements"
        write_enh(self.enh, "edition", "LuaScript",
                  [('    if edition == "10e" then', '    if edition == "10e" or edition == "11e" then')])
        write_enh(self.enh, "helper", "LuaScript",
                  [("function showAssociatedModel(_,_, button)",
                    "function helper()\nend\n\nfunction showAssociatedModel(_,_, button)")])
        write_enh(self.enh, "window", "XmlUI",
                  [('<VerticalLayout id="welcomeWindow" active="false" visibility="hidden">',
                    '<VerticalLayout id="welcomeWindow" active="false">')])

    def tearDown(self):
        self._tmp.cleanup()

    def cli(self, *args, running=False):
        out = io.StringIO()
        code = main([*args, "--tts-dir", str(self.tts), "--enhancements-dir", str(self.enh)],
                    out=out, platform="linux", running=running)
        return code, out.getvalue()

    def machine(self):
        data = json.loads(self.mod.read_text(encoding="utf-8"))
        return next(o for o in data["ObjectStates"] if o["GUID"] == "46ccee")

    def test_list(self):
        code, out = self.cli("list")
        self.assertEqual(code, 0)
        for eid in ("edition", "helper", "window"):
            self.assertIn(eid, out)

    def test_add_applies_everything_and_keeps_a_backup(self):
        code, out = self.cli("add")
        self.assertEqual(code, 0, out)
        m = self.machine()
        self.assertIn('or edition == "11e"', m["LuaScript"])
        self.assertIn("function helper()\r\nend\r\n\r\nfunction showAssociatedModel", m["LuaScript"])
        self.assertNotIn('visibility="hidden"', m["XmlUI"])
        self.assertEqual(self.orig.read_text(encoding="utf-8"), self.stock)

    def test_add_twice_changes_nothing_the_second_time(self):
        self.cli("add")
        first = sha256_file(self.mod)
        code, out = self.cli("add")
        self.assertEqual(code, 0)
        self.assertEqual(sha256_file(self.mod), first)
        self.assertEqual(out.count("already applied"), 3, out)
        self.assertEqual(self.orig.read_text(encoding="utf-8"), self.stock)

    def test_status_before_and_after(self):
        self.assertIn("edition: not applied", self.cli("status")[1])
        self.cli("add")
        code, out = self.cli("status")
        self.assertEqual(code, 0)
        self.assertEqual(out.count(": applied"), 3, out)

    def test_changed_mod_skips_only_that_enhancement(self):
        self.mod.write_text(self.stock.replace('if edition == \\"10e\\" then', "if edition ~= nil then"),
                            encoding="utf-8", newline="")
        code, out = self.cli("add")
        self.assertEqual(code, 1)
        self.assertIn("edition: not applied: Fixture Mod has changed", out)
        self.assertIn("helper: applied", out)
        self.assertEqual(self.cli("status")[0], 1)

    def test_remove_restores_the_original_bytes(self):
        self.cli("add")
        code, out = self.cli("remove")
        self.assertEqual(code, 0)
        self.assertIn("restored", out)
        self.assertEqual(self.mod.read_text(encoding="utf-8"), self.stock)
        self.assertFalse(self.orig.exists())

    def test_remove_after_steam_update_leaves_the_file_alone(self):
        self.cli("add")
        self.mod.write_text(self.stock, encoding="utf-8", newline="")  # Steam re-downloads the mod
        code, out = self.cli("remove")
        self.assertIn("Steam has already replaced", out)
        self.assertEqual(self.mod.read_text(encoding="utf-8"), self.stock)

    def test_refuses_while_tts_is_running(self):
        code, out = self.cli("add", running=True)
        self.assertEqual(code, 2)
        self.assertIn("Close it first", out)
        self.assertEqual(self.mod.read_text(encoding="utf-8"), self.stock)

    def test_force_overrides_the_running_check(self):
        self.assertEqual(self.cli("add", "--force", running=True)[0], 0)

    def test_only_and_skip(self):
        self.cli("add", "--only", "window")
        m = self.machine()
        self.assertNotIn("11e", m["LuaScript"])
        self.assertNotIn('visibility="hidden"', m["XmlUI"])
        self.cli("add", "--skip", "window,helper")
        self.assertIn("11e", self.machine()["LuaScript"])
        code, out = self.cli("add", "--only", "nope")
        self.assertEqual(code, 2)
        self.assertIn("unknown enhancement", out)

    def test_mod_not_downloaded(self):
        self.mod.unlink()
        code, out = self.cli("add")
        self.assertEqual(code, 0)
        self.assertIn("isn't downloaded", out)

    def test_half_downloaded_file(self):
        self.mod.write_text('{"ObjectStates": [', encoding="utf-8")
        code, out = self.cli("add")
        self.assertEqual(code, 1)
        self.assertIn("half-downloaded", out)

    def test_remove_with_corrupt_backup_touches_nothing(self):
        self.cli("add")
        patched = self.mod.read_text(encoding="utf-8")
        self.orig.write_text("something else entirely", encoding="utf-8")
        code, out = self.cli("remove")
        self.assertEqual(code, 1)
        self.assertIn("the backup copy doesn't match what was saved, so nothing was restored", out)
        self.assertIn("unsubscribe and resubscribe to Fixture Mod", out)
        self.assertEqual(self.mod.read_text(encoding="utf-8"), patched)

    def test_crash_after_the_mod_write_then_remove_restores_stock(self):
        with mock.patch("tts_enhance.__main__.record_write", side_effect=RuntimeError("simulated crash")):
            with self.assertRaises(RuntimeError):
                self.cli("add", "--only", "window")
        self.assertNotIn('visibility="hidden"', self.machine()["XmlUI"])
        code, out = self.cli("remove")
        self.assertEqual(code, 0, out)
        self.assertIn("restored the original file", out)
        self.assertEqual(self.mod.read_bytes(), self.stock.encode("utf-8"))
        self.assertFalse(self.orig.exists())

    def test_crash_after_the_mod_write_then_add_keeps_stock_backup(self):
        with mock.patch("tts_enhance.__main__.record_write", side_effect=RuntimeError("simulated crash")):
            with self.assertRaises(RuntimeError):
                self.cli("add", "--only", "window")
        self.assertEqual(self.cli("add")[0], 0)
        self.assertEqual(self.orig.read_bytes(), self.stock.encode("utf-8"))
        self.cli("remove")
        self.assertEqual(self.mod.read_bytes(), self.stock.encode("utf-8"))

    def test_add_refuses_when_backup_is_missing(self):
        self.cli("add", "--only", "window")
        self.orig.unlink()
        before = self.mod.read_bytes()
        code, out = self.cli("add")
        self.assertEqual(code, 1, out)
        self.assertIn("the backup copy is missing and this file already has enhancements in it, so it can't serve "
                      "as the stock copy. Delete", out)
        self.assertIn("999.json", out)
        self.assertIn("then run add again", out)
        self.assertEqual(self.mod.read_bytes(), before)
        self.assertFalse(self.orig.exists())

    def test_remove_with_missing_backup_touches_nothing(self):
        self.cli("add")
        patched = self.mod.read_bytes()
        self.orig.unlink()
        code, out = self.cli("remove")
        self.assertEqual(code, 1, out)
        self.assertIn("the backup copy is missing, so nothing was restored", out)
        self.assertEqual(self.mod.read_bytes(), patched)
        self.assertTrue(self.mod.with_name("999.json.tts-enhance.json").exists())

    def test_unreadable_mod_is_a_clean_error(self):
        if sys.platform == "win32" or os.geteuid() == 0:
            self.skipTest("chmod 000 doesn't block reads on Windows or for root")
        self.mod.chmod(0)
        try:
            code, out = self.cli("add")
            status_code, status_out = self.cli("status")
        finally:
            self.mod.chmod(0o644)
        self.assertEqual(code, 2, out)
        self.assertIn(f"error: couldn't read or write {self.mod}: Permission denied. Close TTS", out)
        self.assertNotIn("Traceback", out)
        self.assertEqual(status_code, 1, status_out)  # status reports it per mod and carries on
        self.assertIn(f"Fixture Mod: couldn't read or write {self.mod}", status_out)

    def test_non_utf8_mod_is_a_clean_error(self):
        self.mod.write_bytes(self.stock.encode("utf-8").replace(b"caf\xc3\xa9", b"caf\xe9"))
        code, out = self.cli("add")
        self.assertEqual(code, 1, out)
        self.assertIn("isn't UTF-8 text", out)
        code, out = self.cli("status")
        self.assertEqual(code, 1, out)
        self.assertIn("isn't UTF-8 text", out)

    def test_failed_save_reports_nothing_as_applied(self):
        err = PermissionError(13, "Permission denied", str(self.mod))
        with mock.patch("tts_enhance.__main__.write_raw_atomic", side_effect=err):
            code, out = self.cli("add")
        self.assertEqual(code, 2, out)
        self.assertIn(f"error: couldn't read or write {self.mod}: Permission denied.", out)
        self.assertNotIn(": applied", out)
        self.assertNotIn("Saved", out)
        self.assertEqual(self.mod.read_text(encoding="utf-8"), self.stock)

    def test_applied_lines_come_after_the_save(self):
        self.cli("add", "--only", "window")
        self.orig.unlink()
        code, out = self.cli("add")
        self.assertEqual(code, 1, out)
        self.assertIn("the backup copy is missing", out)
        self.assertNotIn(": applied", out)

    def test_status_with_one_bad_mod_carries_on(self):
        write_enh(self.enh, "aaa-other", "LuaScript", [("x", "y")], mod=998, mod_name="Other Mod")
        self.mod.with_name("998.json").write_text('{"ObjectStates": [', encoding="utf-8")
        code, out = self.cli("status")
        self.assertEqual(code, 1, out)
        self.assertIn("half-downloaded", out)
        self.assertIn("edition: not applied", out)
        self.assertIn("window: not applied", out)

    def test_remove_with_only_or_skip_notes_it_restores_the_whole_mod(self):
        self.cli("add")
        code, out = self.cli("remove", "--only", "window")
        self.assertEqual(code, 0, out)
        self.assertIn("remove always restores the whole mod", out)
        self.assertEqual(self.mod.read_text(encoding="utf-8"), self.stock)
        self.assertNotIn("whole mod", self.cli("remove")[1])

    def test_make_remove_does_not_pass_only_or_skip(self):
        makefile = (Path(__file__).resolve().parent.parent / "Makefile").read_text(encoding="utf-8")
        recipe = makefile.split("\nremove:\n", 1)[1].splitlines()[0]
        self.assertIn("tts_enhance remove", recipe)
        self.assertNotIn("SEL", recipe)

    def test_failed_swap_names_the_mod_not_the_temp_file(self):
        err = PermissionError(13, "Permission denied", str(self.mod) + ".ab12.tmp", None, str(self.mod))
        with mock.patch("tts_enhance.__main__.write_raw_atomic", side_effect=err):
            code, out = self.cli("add")
        self.assertEqual(code, 2, out)
        self.assertIn(f"couldn't read or write {self.mod}: Permission denied.", out)
        self.assertNotIn(".tmp", out)
