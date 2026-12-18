import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tts_enhance.procs import tts_running


def fake_run(stdout="", returncode=0):
    calls = []

    def run(cmd, **kwargs):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, returncode, stdout=stdout, stderr="")
    return run, calls


class ProcsTest(unittest.TestCase):
    def test_windows_tasklist(self):
        run, calls = fake_run("Tabletop Simulator.exe   1234 Console  1  900,000 K\n")
        self.assertTrue(tts_running("win32", run=run))
        self.assertEqual(calls[0][0], "tasklist")
        run, _ = fake_run("INFO: No tasks are running which match the specified criteria.\n")
        self.assertFalse(tts_running("win32", run=run))

    def test_macos_pgrep(self):
        run, calls = fake_run(returncode=0)
        self.assertTrue(tts_running("darwin", run=run))
        # pgrep -x matches p_comm, which macOS cuts to 16 characters, so match the app path instead
        self.assertEqual(calls[0], ["pgrep", "-f", "Tabletop Simulator.app/Contents/MacOS/"])
        self.assertFalse(tts_running("darwin", run=fake_run(returncode=1)[0]))

    def test_missing_tool_counts_as_not_running(self):
        def run(cmd, **kwargs):
            raise FileNotFoundError(cmd[0])
        self.assertFalse(tts_running("darwin", run=run))

    @unittest.skipUnless(sys.platform.startswith("linux"), "builds a fake /proc with symlinks")
    def test_linux_proc_scan_ignores_own_process(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            for pid, exe in (("100", "/usr/bin/bash"),
                             ("200", "/games/Tabletop Simulator/Tabletop Simulator.x86_64")):
                (root / pid).mkdir()
                os.symlink(exe, root / pid / "exe")
            self.assertTrue(tts_running("linux", proc_root=root, self_pid=1))
            self.assertFalse(tts_running("linux", proc_root=root, self_pid=200))
