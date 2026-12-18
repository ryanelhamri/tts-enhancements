"""Backup of the stock mod file, and a record of what this tool last wrote."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from collections.abc import Iterable
from pathlib import Path

from .workshop import replace_with_retry

RESTORED = "restored"
STEAM_REPLACED = "steam replaced"
NOTHING = "nothing to undo"
BACKUP_CORRUPT = "backup corrupt"
BACKUP_MISSING = "backup missing"


class BackupError(Exception):
    """The stock backup is gone and the mod file already holds our edits."""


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
        replace_with_retry(tmp, dst)
    except BaseException:
        _unlink_quiet(tmp)
        raise


def _write_state(mod_path: Path, state: dict) -> None:
    dst = _state(mod_path)
    tmp = _temp_beside(dst)
    try:
        Path(tmp).write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
        replace_with_retry(tmp, dst)
    except BaseException:
        _unlink_quiet(tmp)
        raise


def _hash_is_ours(mod_path: Path, st: dict | None) -> bool:
    """The file is what this tool last wrote, or was about to write when a run was cut short."""
    if not st or not mod_path.is_file():
        return False
    ours = {st.get("written_sha256"), st.get("pending_sha256")} - {None}
    return sha256_file(mod_path) in ours


def is_our_output(mod_path: Path) -> bool:
    return _hash_is_ours(mod_path, read_state(mod_path)) and _orig(mod_path).is_file()


def prepare_backup(mod_path: Path, pending_sha256: str | None = None) -> None:
    """Call before writing. Keeps the backup while the file is still what we last wrote;
    otherwise (first run, or Steam updated the mod) saves the current file as the new stock copy.
    Then records pending_sha256, the hash of what is about to be written, so a run cut short
    after the write still recognises the file as ours."""
    st = read_state(mod_path)
    if st is None and _orig(mod_path).is_file():
        raise BackupError(
            f"found a backup copy ({_orig(mod_path)}) but its record is missing or unreadable, so nothing was "
            f"changed. If {mod_path.name} is fresh from Steam, delete the backup copy and run add again; "
            "otherwise unsubscribe and resubscribe to the mod in Steam first.")
    if _hash_is_ours(mod_path, st):
        if not _orig(mod_path).is_file():
            raise BackupError(
                "the backup copy is missing and this file already has enhancements in it, so it can't serve "
                f"as the stock copy. Delete {mod_path} and load the mod in TTS once, then run add again.")
        # an earlier run may have been cut short after its write: promote what's on disk before
        # pending_sha256 is overwritten, so the file stays recognised if this write fails too
        st["written_sha256"] = sha256_file(mod_path)
    else:
        _atomic_copy(mod_path, _orig(mod_path))
        digest = sha256_file(mod_path)
        st = {"orig_sha256": digest, "written_sha256": digest, "applied": []}
    if pending_sha256 is not None:
        st["pending_sha256"] = pending_sha256
    _write_state(mod_path, st)


def record_write(mod_path: Path, applied_ids: Iterable[str]) -> None:
    st = read_state(mod_path) or {}
    st["written_sha256"] = sha256_file(mod_path)
    st.pop("pending_sha256", None)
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
    if not _hash_is_ours(mod_path, st):
        _cleanup(mod_path)
        return STEAM_REPLACED
    if not _orig(mod_path).is_file():
        return BACKUP_MISSING
    expected = st.get("orig_sha256")
    if expected is not None and sha256_file(_orig(mod_path)) != expected:
        return BACKUP_CORRUPT
    _atomic_copy(_orig(mod_path), mod_path)
    _cleanup(mod_path)
    return RESTORED
