import unittest
from pathlib import Path

from tts_enhance.enhancements import load_all, ordered

ENH = Path(__file__).resolve().parent.parent / "enhancements"
PATTERN_CALLS = ("match(", "gsub(", "gmatch(")


class EnhancementFilesTest(unittest.TestCase):
    def setUp(self):
        self.enhs = ordered(load_all(ENH))

    def test_the_five_forceorg_enhancements_load(self):
        self.assertEqual([e.id for e in self.enhs], [
            "yellowscribe-11e", "yellowscribe-auto-assign", "yellowscribe-timeout",
            "yellowscribe-tts2-window", "yellowscribe-unselect-fix"])
        for e in self.enhs:
            self.assertEqual((e.mod, e.guid, e.nickname), (3137407072, "46ccee", "Yellow Machine"))

    def test_patch_text_is_ascii(self):
        for e in self.enhs:
            for p in e.patches:
                self.assertTrue(p.find.isascii() and p.replace.isascii(), e.id)

    def test_inserted_lua_uses_no_lua_patterns(self):
        """TTS's MoonSharp throws 'pattern too complex' on ordinary names; added Lua must avoid patterns."""
        for e in self.enhs:
            if e.field != "LuaScript":
                continue
            for p in e.patches:
                existing = set(p.find.split("\n"))
                added = [line for line in p.replace.split("\n") if line not in existing]
                for line in added:
                    for call in PATTERN_CALLS:
                        self.assertNotIn(call, line, f"{e.id}: {line.strip()}")

    def test_no_personal_data(self):
        for path in ENH.rglob("*"):
            if path.is_file():
                text = path.read_text(encoding="utf-8")
                for bad in ("/home/", "\\Users\\", "snap/steam", "7656119"):
                    self.assertNotIn(bad, text, path)
