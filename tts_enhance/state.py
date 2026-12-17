"""Backup of the stock mod file, and a record of what this tool last wrote."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from collections.abc import Iterable
from pathlib import Path

RESTORED = "restored"
STEAM_REPLACED = "steam replaced"
NOTHING = "nothing to undo"
BACKUP_CORRUPT = "backup corrupt"


def _orig(p: Path) -> Path:
    return p.with_name(p.name + ".tts-enhance.orig")


def _state(p: Path) -> Path:
    return p.with_name(p.name + ".tts-enhance.json")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_state(mod_path: Path) -> dict | None:
    try:
        return json.loads(_state(mod_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _temp_beside(dst: Path) -> str:
    fd, tmp = tempfile.mkstemp(prefix=dst.name + ".", suffix=".tmp", dir=dst.parent)
    os.close(fd)
    return tmp


def _unlink_quiet(p: str) -> None:
    try:
        os.unlink(p)
    except FileNotFoundError:
        pass


def _atomic_copy(src: Path, dst: Path) -> None:
    tmp = _temp_beside(dst)
    try:
        shutil.copy2(src, tmp)
        os.replace(tmp, dst)
    except BaseException:
        _unlink_quiet(tmp)
        raise


def _write_state(mod_path: Path, state: dict) -> None:
    dst = _state(mod_path)
    tmp = _temp_beside(dst)
    try:
        Path(tmp).write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, dst)
    except BaseException:
        _unlink_quiet(tmp)
        raise


def is_our_output(mod_path: Path) -> bool:
    st = read_state(mod_path)
    return (bool(st) and mod_path.is_file() and _orig(mod_path).is_file()
            and st.get("written_sha256") == sha256_file(mod_path))


def prepare_backup(mod_path: Path) -> None:
    """Call before writing. Keeps the backup while the file is still what we last wrote;
    otherwise (first run, or Steam updated the mod) saves the current file as the new stock copy."""
    if is_our_output(mod_path):
        return
    _atomic_copy(mod_path, _orig(mod_path))
    digest = sha256_file(mod_path)
    _write_state(mod_path, {"orig_sha256": digest, "written_sha256": digest, "applied": []})


def record_write(mod_path: Path, applied_ids: Iterable[str]) -> None:
    st = read_state(mod_path) or {}
    st["written_sha256"] = sha256_file(mod_path)
    st["applied"] = sorted(set(st.get("applied", [])) | set(applied_ids))
    _write_state(mod_path, st)


def _cleanup(mod_path: Path) -> None:
    for p in (_orig(mod_path), _state(mod_path)):
        try:
            p.unlink()
        except FileNotFoundError:
            pass


def restore(mod_path: Path) -> str:
    st = read_state(mod_path)
    if st is None:
        return NOTHING
    if not is_our_output(mod_path):
        _cleanup(mod_path)
        return STEAM_REPLACED
    expected = st.get("orig_sha256")
    if expected is not None and sha256_file(_orig(mod_path)) != expected:
        return BACKUP_CORRUPT
    _atomic_copy(_orig(mod_path), mod_path)
    _cleanup(mod_path)
    return RESTORED
