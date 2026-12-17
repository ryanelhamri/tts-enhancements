import tempfile
import unittest
from pathlib import Path

from tts_enhance.enhancements import ManifestError, load_all, load_enhancement, ordered, select


class EnhancementsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def make(self, eid, requires=(), field="LuaScript", find=b"old\n", replace=b"new\n", folder=None):
        d = self.root / (folder or eid)
        d.mkdir()
        (d / "01.find.txt").write_bytes(find)
        (d / "01.replace.txt").write_bytes(replace)
        req = ", ".join(f'"{r}"' for r in requires)
        (d / "manifest.toml").write_text("\n".join([
            f'id = "{eid}"', 'description = "d"', "mod = 1", 'mod_name = "M"',
            'object = { guid = "46ccee", nickname = "Yellow Machine" }', f'field = "{field}"',
            f"requires = [{req}]", "", "[[patch]]", 'find = "01.find.txt"', 'replace = "01.replace.txt"', "count = 1",
        ]) + "\n", encoding="utf-8")
        return d

    def test_load_normalises_line_endings_and_trailing_newline(self):
        e = load_enhancement(self.make("a", find=b"one\r\ntwo\r\n", replace=b"three\n"))
        self.assertEqual((e.patches[0].find, e.patches[0].replace), ("one\ntwo", "three"))
        self.assertEqual((e.mod, e.mod_name, e.guid, e.field), (1, "M", "46ccee", "LuaScript"))

    def test_id_must_match_folder(self):
        with self.assertRaisesRegex(ManifestError, "must match folder"):
            load_enhancement(self.make("a", folder="b"))

    def test_bad_field_and_noop_patch_are_rejected(self):
        with self.assertRaisesRegex(ManifestError, "field"):
            load_enhancement(self.make("a", field="Description"))
        with self.assertRaisesRegex(ManifestError, "patch 1"):
            load_enhancement(self.make("b", find=b"same\n", replace=b"same\n"))

    def test_ordered_puts_requirements_first_then_alphabetical(self):
        self.make("c")
        self.make("a", requires=["c"])
        self.make("b")
        self.assertEqual([e.id for e in ordered(load_all(self.root))], ["c", "a", "b"])

    def test_cycles_and_unknown_requirements_fail(self):
        self.make("a", requires=["b"])
        self.make("b", requires=["a"])
        with self.assertRaisesRegex(ManifestError, "cycle"):
            ordered(load_all(self.root))
        with self.assertRaisesRegex(ManifestError, "unknown"):
            ordered([load_enhancement(self.make("x", requires=["nope"]))])

    def test_select_only_skip_and_requirements(self):
        self.make("a")
        self.make("b", requires=["a"])
        self.make("c")
        enhs = ordered(load_all(self.root))
        self.assertEqual([e.id for e in select(enhs, only=["a", "c"])], ["a", "c"])
        self.assertEqual([e.id for e in select(enhs, skip=["c"])], ["a", "b"])
        with self.assertRaisesRegex(ManifestError, "unknown enhancement"):
            select(enhs, only=["zzz"])
        with self.assertRaisesRegex(ManifestError, "b needs a"):
            select(enhs, skip=["a"])

    def test_missing_folder(self):
        with self.assertRaises(ManifestError):
            load_all(self.root / "missing")

    def write_manifest(self, eid, object_line, patches_block=True):
        d = self.root / eid
        d.mkdir()
        (d / "01.find.txt").write_bytes(b"old\n")
        (d / "01.replace.txt").write_bytes(b"new\n")
        lines = [f'id = "{eid}"', 'description = "d"', "mod = 1", 'mod_name = "M"', object_line,
                 'field = "LuaScript"', "requires = []"]
        if patches_block:
            lines += ["", "[[patch]]", 'find = "01.find.txt"', 'replace = "01.replace.txt"', "count = 1"]
        (d / "manifest.toml").write_text("\n".join(lines) + "\n", encoding="utf-8")
        return d

    def test_invalid_utf8_patch_file_is_manifest_error(self):
        d = self.make("a", find=b"\xff\xfe bad")
        with self.assertRaisesRegex(ManifestError, "patch 1"):
            load_enhancement(d)

    def test_missing_guid_is_manifest_error(self):
        d = self.write_manifest("a", 'object = { nickname = "Yellow Machine" }')
        with self.assertRaisesRegex(ManifestError, "guid"):
            load_enhancement(d)

    def test_no_patches_is_manifest_error(self):
        d = self.write_manifest("a", 'object = { guid = "46ccee", nickname = "Yellow Machine" }', patches_block=False)
        with self.assertRaisesRegex(ManifestError, "at least one"):
            load_enhancement(d)
