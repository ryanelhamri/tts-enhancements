import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

from tests.fixtures import MACHINE_LUA, mod, mod_text
from tts_enhance.workshop import (WorkshopError, check_only_field_changed, find_object, locate_field,
                                  parse, read_raw, replace_field, replace_with_retry, write_raw_atomic)


def flaky_replace(failures: int):
    calls = []

    def replace(src, dst):
        calls.append((src, dst))
        if len(calls) <= failures:
            raise PermissionError(13, "Access is denied", str(dst))
    return replace, calls


class WorkshopTest(unittest.TestCase):
    def test_read_and_atomic_write_keep_bytes_exactly(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "m.json"
            raw = mod_text().replace("\n", "\r\n")  # a file saved with Windows line breaks
            p.write_bytes(raw.encode("utf-8"))
            self.assertEqual(read_raw(p), raw)
            write_raw_atomic(p, raw)
            self.assertEqual(p.read_bytes(), raw.encode("utf-8"))
            self.assertEqual([x.name for x in Path(t).iterdir()], ["m.json"])  # no temp file left

    def test_find_object_by_guid_then_nickname(self):
        data = mod()
        self.assertEqual(find_object(data, "46ccee", "Yellow Machine")["Nickname"], "Yellow Machine")
        self.assertEqual(find_object(data, "zzzzzz", "Yellow Machine")["GUID"], "46ccee")
        self.assertEqual(find_object(data, "cccccc", "")["Nickname"], "Inside")  # inside a bag
        with self.assertRaises(WorkshopError):
            find_object(data, "zzzzzz", "Nobody")

    def test_locate_field_skips_identical_script_on_another_object(self):
        raw = mod_text()
        data = parse(raw)
        span = locate_field(raw, find_object(data, "46ccee", ""), "LuaScript")
        self.assertEqual(json.loads('"' + raw[span.start:span.end] + '"'), MACHINE_LUA)
        self.assertLess(raw.index('"GUID": "46ccee"'), span.start)

    def test_replace_field_changes_only_that_span(self):
        raw = mod_text()
        data = parse(raw)
        span = locate_field(raw, find_object(data, "46ccee", ""), "LuaScript")
        new_value = MACHINE_LUA + "-- added\r\n"
        new = replace_field(raw, span, new_value)
        self.assertEqual(new[:span.start], raw[:span.start])
        self.assertTrue(new.endswith(raw[span.end:]))
        new_data = check_only_field_changed(data, new, "46ccee", "", "LuaScript", new_value)
        self.assertEqual(find_object(new_data, "aaaaaa", "")["LuaScript"], MACHINE_LUA)

    def test_check_rejects_edits_outside_the_field(self):
        raw = mod_text()
        data = parse(raw)
        tampered = raw.replace('"SaveName": "Fixture"', '"SaveName": "Changed"')
        with self.assertRaisesRegex(WorkshopError, "more than one field"):
            check_only_field_changed(data, tampered, "46ccee", "", "LuaScript", MACHINE_LUA)

    def test_unicode_style_is_preserved(self):
        for ensure_ascii in (False, True):
            raw = mod_text(ensure_ascii=ensure_ascii)
            data = parse(raw)
            span = locate_field(raw, find_object(data, "46ccee", ""), "Description")
            self.assertEqual(span.ensure_ascii, ensure_ascii)
            new = replace_field(raw, span, "café changed")
            self.assertEqual("caf\\u00e9 changed" in new, ensure_ascii)

    def test_invalid_json_is_reported(self):
        with self.assertRaisesRegex(WorkshopError, "half-downloaded"):
            parse('{"ObjectStates": [')

    @unittest.skipIf(sys.platform == "win32", "POSIX permission bits")
    def test_atomic_write_keeps_file_mode(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "m.json"
            p.write_text("old", encoding="utf-8")
            os.chmod(p, 0o644)
            write_raw_atomic(p, mod_text())
            self.assertEqual(stat.S_IMODE(p.stat().st_mode), 0o644)

    def test_non_utf8_file_is_a_clean_error(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "m.json"
            p.write_bytes(b'{"ObjectStates": [], "x": "\xff\xfe"}')
            with self.assertRaises(WorkshopError) as cm:
                read_raw(p)
            self.assertIn("isn't UTF-8 text", str(cm.exception))

    def test_replace_retries_on_windows_until_it_works(self):
        replace, calls = flaky_replace(2)
        sleeps = []
        replace_with_retry("a.tmp", "a", platform="win32", replace=replace, sleep=sleeps.append)
        self.assertEqual(len(calls), 3)
        self.assertEqual(sleeps, [0.2, 0.2])

    def test_replace_gives_up_after_five_tries(self):
        replace, calls = flaky_replace(99)
        sleeps = []
        with self.assertRaises(PermissionError):
            replace_with_retry("a.tmp", "a", platform="win32", replace=replace, sleep=sleeps.append)
        self.assertEqual(len(calls), 5)
        self.assertEqual(len(sleeps), 4)

    def test_replace_does_not_retry_off_windows(self):
        replace, calls = flaky_replace(1)
        with self.assertRaises(PermissionError):
            replace_with_retry("a.tmp", "a", platform="linux", replace=replace, sleep=lambda s: None)
        self.assertEqual(len(calls), 1)
