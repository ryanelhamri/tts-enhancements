import io
import json
import tempfile
import unittest
from pathlib import Path

from tests.fixtures import mod_text
from tts_enhance.__main__ import main
from tts_enhance.state import sha256_file


def write_enh(root: Path, eid: str, field: str, patches: list[tuple[str, str]]) -> None:
    d = root / eid
    d.mkdir(parents=True)
    lines = [f'id = "{eid}"', f'description = "test {eid}"', "mod = 999", 'mod_name = "Fixture Mod"',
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
