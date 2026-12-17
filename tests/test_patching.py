import unittest

from tts_enhance.patching import ALREADY, CHANGED, PENDING, Patch, PatchError, apply_patches, check_patch


class PatchingTest(unittest.TestCase):
    def test_single_line_patch_applies_once_then_reports_already(self):
        p = Patch('if edition == "10e" then', 'if edition == "10e" or edition == "11e" then')
        text = 'x\r\nif edition == "10e" then\r\ny\r\n'
        new, statuses = apply_patches(text, [p])
        self.assertEqual(new, 'x\r\nif edition == "10e" or edition == "11e" then\r\ny\r\n')
        self.assertEqual(statuses, [PENDING])
        self.assertEqual(apply_patches(new, [p]), (new, [ALREADY]))

    def test_multi_line_find_matches_crlf_text(self):
        p = Patch("a,\n        20,", "a,\n        180,")
        self.assertEqual(apply_patches("a,\r\n        20,\r\n", [p])[0], "a,\r\n        180,\r\n")

    def test_multi_line_find_matches_lf_text(self):
        p = Patch("a,\n        20,", "a,\n        180,")
        self.assertEqual(apply_patches("a,\n        20,\n", [p])[0], "a,\n        180,\n")

    def test_insertion_uses_the_line_ending_around_the_anchor(self):
        p = Patch("function anchor()", "function added()\nend\n\nfunction anchor()")
        self.assertEqual(apply_patches("x\r\nfunction anchor()\r\nend\r\n", [p])[0],
                         "x\r\nfunction added()\r\nend\r\n\r\nfunction anchor()\r\nend\r\n")
        self.assertEqual(apply_patches("x\nfunction anchor()\nend\n", [p])[0],
                         "x\nfunction added()\nend\n\nfunction anchor()\nend\n")
        new = apply_patches("x\r\nfunction anchor()\r\n", [p])[0]
        self.assertEqual(check_patch(new, p)[0], ALREADY)

    def test_wrong_count_or_missing_text_means_mod_changed(self):
        p = Patch("needle", "pin", count=1)
        self.assertEqual(check_patch("no match here", p)[0], CHANGED)
        self.assertEqual(check_patch("needle needle", p)[0], CHANGED)

    def test_all_or_nothing(self):
        with self.assertRaisesRegex(PatchError, "patch 2"):
            apply_patches("alpha beta", [Patch("alpha", "ALPHA"), Patch("missing", "x")])

    def test_generic_replace_text_elsewhere_is_not_mistaken_for_applied(self):
        p = Patch('<a visibility="hidden">', "<a>")
        self.assertEqual(check_patch('<a>\n<a visibility="hidden">', p)[0], PENDING)

    def test_trimming_patch_is_pending_then_applies_then_already(self):
        p = Patch("local x = 1 -- old", "local x = 1")
        target = "a\nlocal x = 1 -- old\nb"
        self.assertEqual(check_patch(target, p)[0], PENDING)
        new, statuses = apply_patches(target, [p])
        self.assertEqual(new, "a\nlocal x = 1\nb")
        self.assertEqual(statuses, [PENDING])
        self.assertEqual(apply_patches(new, [p]), (new, [ALREADY]))

    def test_deletion_patch_removes_text_then_already(self):
        p = Patch("REMOVE ME ", "")
        new, statuses = apply_patches("keep REMOVE ME keep", [p])
        self.assertEqual(new, "keep keep")
        self.assertEqual(statuses, [PENDING])
        self.assertEqual(apply_patches(new, [p]), (new, [ALREADY]))
