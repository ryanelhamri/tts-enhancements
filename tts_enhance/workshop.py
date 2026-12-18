"""Read a TTS Workshop file and rewrite one object's text field, leaving every other byte as it was."""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class WorkshopError(Exception):
    """The file or object isn't what an enhancement expects."""


def read_raw(path: Path) -> str:
    try:
        with open(path, encoding="utf-8", newline="") as f:  # newline="" keeps \r\n exactly
            return f.read()
    except UnicodeDecodeError as e:
        raise WorkshopError(f"{path} isn't UTF-8 text, so it isn't a mod file this tool can edit. "
                            "Load the mod in TTS once and try again.") from e


def replace_with_retry(src, dst, platform: str | None = None, replace=os.replace, sleep=time.sleep,
                       tries: int = 5, delay: float = 0.2) -> None:
    """os.replace, but on Windows try again for a moment if another program (Steam, OneDrive,
    antivirus) briefly has the file open."""
    platform = platform or sys.platform
    for attempt in range(1, tries + 1):
        try:
            replace(src, dst)
            return
        except PermissionError:
            if platform != "win32" or attempt == tries:
                raise
            sleep(delay)


def write_raw_atomic(path: Path, raw: str) -> None:
    """Write next to the target, then swap it in, so a crash can't leave a half-written mod."""
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        if path.exists():
            shutil.copymode(path, tmp)  # mkstemp makes 0600; keep the mod's own permissions
        replace_with_retry(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def parse(raw: str, path: Path | None = None) -> dict[str, Any]:
    where = path or "file"
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise WorkshopError(f"{where} isn't valid JSON ({e.msg}); it may be half-downloaded. "
                            "Load the mod in TTS once and try again.") from e
    if not isinstance(data, dict) or not isinstance(data.get("ObjectStates"), list):
        raise WorkshopError(f"{where} doesn't look like a TTS mod (no ObjectStates).")
    return data


def iter_objects(objs: Any) -> Iterator[dict]:
    for o in objs or []:
        if not isinstance(o, dict):
            continue
        yield o
        yield from iter_objects(o.get("ContainedObjects"))
        yield from iter_objects(o.get("ChildObjects"))
        states = o.get("States")
        if isinstance(states, dict):
            yield from iter_objects(list(states.values()))


def find_object(data: dict, guid: str, nickname: str) -> dict:
    objs = list(iter_objects(data.get("ObjectStates")))
    by_guid = [o for o in objs if o.get("GUID") == guid]
    if len(by_guid) == 1:
        return by_guid[0]
    by_name = [o for o in objs if nickname and o.get("Nickname") == nickname]
    if len(by_name) == 1:
        return by_name[0]
    raise WorkshopError(f"couldn't find exactly one object with GUID {guid} or name {nickname!r}")


@dataclass(frozen=True)
class FieldSpan:
    start: int
    end: int
    ensure_ascii: bool


_GUID_KEY = re.compile(r'"GUID"\s*:\s*"([^"\\]*)"')


def _occurrences(raw: str, sub: str) -> list[int]:
    out, i = [], raw.find(sub)
    while i != -1:
        out.append(i)
        i = raw.find(sub, i + 1)
    return out


def _guid_before(raw: str, pos: int) -> str | None:
    i = raw.rfind('"GUID"', 0, pos)
    while i != -1:
        m = _GUID_KEY.match(raw, i)
        if m:
            return m.group(1)
        i = raw.rfind('"GUID"', 0, i)
    return None


def locate_field(raw: str, obj: dict, field: str) -> FieldSpan:
    """Where obj[field]'s JSON-encoded text sits in raw (between its quotes)."""
    value = obj.get(field)
    if not isinstance(value, str) or not value:
        raise WorkshopError(f"object {obj.get('GUID')} has no {field}")
    key = re.compile(r'"%s"\s*:\s*"$' % re.escape(field))
    hits: list[int] = []
    enc = ""
    ensure_ascii = False
    for ensure_ascii in (False, True):
        enc = json.dumps(value, ensure_ascii=ensure_ascii)[1:-1]
        hits = [s for s in _occurrences(raw, enc)
                if raw[s + len(enc):s + len(enc) + 1] == '"'
                and key.search(raw, max(0, s - len(field) - 64), s)]
        if hits:
            break
    if not hits:
        raise WorkshopError(f"couldn't find object {obj.get('GUID')}'s {field} in the file text")
    if len(hits) > 1:
        hits = [s for s in hits if _guid_before(raw, s) == obj.get("GUID")]
        if len(hits) != 1:
            raise WorkshopError(f"object {obj.get('GUID')}'s {field} appears more than once and can't be told apart")
    return FieldSpan(hits[0], hits[0] + len(enc), ensure_ascii)


def replace_field(raw: str, span: FieldSpan, new_value: str) -> str:
    return raw[:span.start] + json.dumps(new_value, ensure_ascii=span.ensure_ascii)[1:-1] + raw[span.end:]


def check_only_field_changed(old_data: dict, new_raw: str, guid: str, nickname: str,
                             field: str, expected: str) -> dict:
    """Parse new_raw and confirm it equals old_data apart from obj[field] == expected. Returns the new data."""
    new_data = parse(new_raw)
    new_obj = find_object(new_data, guid, nickname)
    old_obj = find_object(old_data, guid, nickname)
    if new_obj.get(field) != expected:
        raise WorkshopError("internal check failed: the edited field doesn't hold the patched text; file left unchanged")
    patched = new_obj[field]
    new_obj[field] = old_obj[field]
    try:
        same = new_data == old_data
    finally:
        new_obj[field] = patched
    if not same:
        raise WorkshopError("internal check failed: the edit changed more than one field; file left unchanged")
    return new_data
