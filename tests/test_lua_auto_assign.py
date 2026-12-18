import shutil
import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HARNESS = REPO / "tests" / "lua" / "auto_assign_harness.lua"
BLOCK = REPO / "enhancements" / "yellowscribe-auto-assign" / "01.replace.lua"


class AutoAssignLuaTest(unittest.TestCase):
    def test_scenarios(self):
        lua = next((p for p in map(shutil.which, ("lua5.2", "lua5.3", "lua5.4", "lua")) if p), None)
        if lua is None:
            self.skipTest("no Lua interpreter installed (CI installs lua5.2)")
        r = subprocess.run([lua, str(HARNESS), str(BLOCK)], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
