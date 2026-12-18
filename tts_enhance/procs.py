"""Is Tabletop Simulator running? TTS can overwrite a mod file that's edited while it's open."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def tts_running(platform: str = sys.platform, run=subprocess.run,
                proc_root: Path = Path("/proc"), self_pid: int | None = None) -> bool:
    self_pid = os.getpid() if self_pid is None else self_pid
    try:
        if platform == "win32":
            r = run(["tasklist", "/FI", "IMAGENAME eq Tabletop Simulator.exe", "/NH"],
                    capture_output=True, text=True)
            return "tabletop simulator.exe" in (r.stdout or "").lower()
        if platform == "darwin":
            r = run(["pgrep", "-f", "Tabletop Simulator.app/Contents/MacOS/"], capture_output=True, text=True)
            return r.returncode == 0
    except OSError:
        return False
    if not proc_root.is_dir():
        return False
    for p in proc_root.iterdir():
        if not p.name.isdigit() or int(p.name) == self_pid:
            continue
        try:
            exe = os.readlink(p / "exe")
        except OSError:
            continue
        if os.path.basename(exe).startswith("Tabletop Simulator"):
            return True
    return False
