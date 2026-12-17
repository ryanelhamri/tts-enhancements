# TTS Enhancements Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build `tts-enhancements`, a cross-platform Python tool plus patch recipes that apply Tabletop Simulator mod enhancements in place with one command (`make add` / `add.bat`). It ships with the five ForceOrg Yellowscribe enhancements built on 2026-12-17.

**Architecture:** Each enhancement is a folder holding a TOML manifest and find/replace text files. The tool finds TTS's data folder, opens the Workshop JSON as raw text, locates one object's text field by JSON-encoding its decoded value and searching for it, patches the decoded text, and splices the re-encoded value back into the file. It then checks that nothing else changed, backs up the stock file, and writes the result atomically.

**Tech Stack:** Python 3.11+ standard library only (`tomllib`, `json`, `unittest`), Make, Windows `.bat` wrappers, GitHub Actions. Lua 5.2 is used in CI only, to run the auto-assign harness.

## Global Constraints

- Python 3.11 or newer, standard library only. Nothing to `pip install`.
- Platforms: Windows, macOS, Linux (Steam, snap, Flatpak).
- Patches land in place on `Mods/Workshop/<id>.json`. Re-running after a mod update re-applies them.
- Everything that applies is on by default. `SKIP=`/`ONLY=` (Makefile) and `--skip`/`--only` (CLI) take comma-separated ids.
- Edits touch only the target object's target field. Everything else in the file stays byte-for-byte identical. Read and write with `newline=""`.
- The repo is **public**:
  - no real Workshop files, saves, logs or prefs
  - no usernames in paths, no Steam ID, no email address in content
  - patch files contain only the snippets they anchor on
- Patch text files are ASCII. Inserted Lua must not call `match(`, `gsub(` or `gmatch(`, because TTS's MoonSharp engine throws "pattern too complex".
- Never touch TTS prefs or saves, and never access the network.
- **Commits need the maintainer's explicit approval** (maintainer's CLAUDE.md). Every "Commit" step means: stage the files, show `git diff --cached --stat` and the proposed message, and wait. Only run `git commit` once approval is given. If the maintainer has approved committing each task as it passes, go ahead. Commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Pushing to `main` and creating the GitHub repo are run by the maintainer. Give them the `!` command.

## File map

| File | Responsibility |
|---|---|
| `tts_enhance/paths.py` | find the TTS data folder per OS |
| `tts_enhance/workshop.py` | raw read/atomic write, find object, locate/replace a field's span, check that only it changed |
| `tts_enhance/patching.py` | find/replace patches: status check, line endings, all or nothing |
| `tts_enhance/enhancements.py` | load manifests, order by `requires`, select by `--only`/`--skip` |
| `tts_enhance/state.py` | stock backup, fingerprints, restore |
| `tts_enhance/procs.py` | is TTS running? |
| `tts_enhance/__main__.py` | CLI: `add`, `status`, `remove`, `list` |
| `enhancements/<id>/` | manifest + patch files (5 ForceOrg enhancements) |
| `tools/import_forceorg_patches.py` | maintainer tool: regenerate the ForceOrg patch files from a stock copy and a patched copy |
| `tests/` | unittest suites, synthetic fixtures, Lua harness |
| `Makefile`, `add.bat`, `remove.bat` | entry points |
| `.github/workflows/tests.yml` | CI on Ubuntu, Windows and macOS |

---

### Task 1: Scaffold the repo and find the TTS data folder

**Files:**
- Create: `.gitignore`, `.gitattributes`, `LICENSE`, `Makefile`, `tts_enhance/__init__.py`, `tts_enhance/paths.py`, `tests/__init__.py`, `tests/test_paths.py`

**Interfaces:**
- Produces: `TTSDirError(Exception)`; `steam_libraries(steam_root: Path) -> list[Path]`; `candidate_dirs(platform: str, home: Path, env: Mapping[str, str]) -> list[Path]`; `resolve_tts_dir(platform: str, home: Path, env: Mapping[str, str], explicit: str | None = None, mod_ids: set[int] | None = None) -> Path`

- [ ] **Step 1: Create a working branch**

```bash
cd ~/dev_folder/tts-enhancements && git switch -c build-tool
```

- [ ] **Step 2: Write the scaffold files**

`.gitignore`:
```
__pycache__/
*.pyc
.venv/
```

`.gitattributes`:
```
* text=auto eol=lf
*.bat text eol=crlf
```

`LICENSE`: the standard MIT licence text with `Copyright (c) 2026 tts-enhancements contributors`.

`tts_enhance/__init__.py`:
```python
"""Apply, check and undo Tabletop Simulator mod enhancements."""
```

`tests/__init__.py`: empty file.

`Makefile` (recipes are indented with a TAB):
```make
PY ?= python3
SEL = $(if $(ONLY),--only $(ONLY)) $(if $(SKIP),--skip $(SKIP))

.PHONY: add remove status list test
add:
	$(PY) -m tts_enhance add $(SEL)
remove:
	$(PY) -m tts_enhance remove $(SEL)
status:
	$(PY) -m tts_enhance status $(SEL)
list:
	$(PY) -m tts_enhance list
test:
	$(PY) -m unittest discover -s tests -t . -v
```

- [ ] **Step 3: Write the failing tests** in `tests/test_paths.py`

```python
import tempfile
import unittest
from pathlib import Path

from tts_enhance.paths import TTSDirError, resolve_tts_dir


def make_tts(d: Path, mod: int | None = None) -> Path:
    (d / "Mods" / "Workshop").mkdir(parents=True)
    if mod is not None:
        (d / "Mods" / "Workshop" / f"{mod}.json").write_text("{}")
    return d


class PathsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.home = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def win_env(self, **extra):
        env = {"USERPROFILE": str(self.home / "profile"), "PROGRAMFILES(X86)": str(self.home / "pf")}
        env.update(extra)
        return env

    def test_linux_default(self):
        d = make_tts(self.home / ".local/share/Tabletop Simulator")
        self.assertEqual(resolve_tts_dir("linux", self.home, {}), d)

    def test_linux_snap_steam(self):
        d = make_tts(self.home / "snap/steam/common/.local/share/Tabletop Simulator")
        self.assertEqual(resolve_tts_dir("linux", self.home, {}), d)

    def test_linux_flatpak_steam(self):
        d = make_tts(self.home / ".var/app/com.valvesoftware.Steam/.local/share/Tabletop Simulator")
        self.assertEqual(resolve_tts_dir("linux", self.home, {}), d)

    def test_macos(self):
        d = make_tts(self.home / "Library/Tabletop Simulator")
        self.assertEqual(resolve_tts_dir("darwin", self.home, {}), d)

    def test_windows_documents(self):
        d = make_tts(self.home / "profile/Documents/My Games/Tabletop Simulator")
        self.assertEqual(resolve_tts_dir("win32", self.home, self.win_env()), d)

    def test_windows_onedrive_documents(self):
        d = make_tts(self.home / "od/Documents/My Games/Tabletop Simulator")
        env = self.win_env(OneDrive=str(self.home / "od"))
        self.assertEqual(resolve_tts_dir("win32", self.home, env), d)

    def test_env_keys_are_case_insensitive(self):
        d = make_tts(self.home / "od/Documents/My Games/Tabletop Simulator")
        env = self.win_env(ONEDRIVE=str(self.home / "od"))
        self.assertEqual(resolve_tts_dir("win32", self.home, env), d)

    def test_game_data_folder_in_extra_steam_library(self):
        lib2 = self.home / "games" / "SteamLibrary"
        vdf = self.home / ".local/share/Steam/steamapps/libraryfolders.vdf"
        vdf.parent.mkdir(parents=True)
        escaped = str(lib2).replace("\\", "\\\\")
        vdf.write_text('"libraryfolders"\n{\n\t"1"\n\t{\n\t\t"path"\t\t"%s"\n\t}\n}\n' % escaped)
        d = make_tts(lib2 / "steamapps/common/Tabletop Simulator/Tabletop Simulator_Data")
        self.assertEqual(resolve_tts_dir("linux", self.home, {}), d)

    def test_two_folders_prefers_the_one_with_the_mod(self):
        make_tts(self.home / ".local/share/Tabletop Simulator")
        d = make_tts(self.home / "snap/steam/common/.local/share/Tabletop Simulator", mod=123)
        self.assertEqual(resolve_tts_dir("linux", self.home, {}, mod_ids={123}), d)

    def test_two_folders_without_a_tiebreak_asks_for_tts_dir(self):
        make_tts(self.home / ".local/share/Tabletop Simulator")
        make_tts(self.home / "snap/steam/common/.local/share/Tabletop Simulator")
        with self.assertRaisesRegex(TTSDirError, "TTS_DIR"):
            resolve_tts_dir("linux", self.home, {})

    def test_nothing_found(self):
        with self.assertRaisesRegex(TTSDirError, "Couldn't find"):
            resolve_tts_dir("linux", self.home, {})

    def test_explicit_and_env_override(self):
        d = make_tts(self.home / "custom")
        self.assertEqual(resolve_tts_dir("linux", self.home, {}, explicit=str(d)), d)
        self.assertEqual(resolve_tts_dir("linux", self.home, {"TTS_DIR": str(d)}), d)
        with self.assertRaisesRegex(TTSDirError, "no Mods/Workshop"):
            resolve_tts_dir("linux", self.home, {}, explicit=str(self.home / "nope"))
```

- [ ] **Step 4: Run them and watch them fail**

Run: `python3 -m unittest tests.test_paths -v`
Expected: `ModuleNotFoundError: No module named 'tts_enhance.paths'`

- [ ] **Step 5: Implement** `tts_enhance/paths.py`

```python
"""Find Tabletop Simulator's data folder: the one that contains Mods/Workshop."""
from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path


class TTSDirError(Exception):
    """No usable TTS data folder, or several and no way to choose."""


_VDF_PATH = re.compile(r'"path"\s+"((?:[^"\\]|\\.)*)"')


def _env(env: Mapping[str, str], key: str) -> str | None:
    """Look up an environment variable ignoring case (Windows keys are case-insensitive)."""
    if key in env:
        return env[key]
    for k, v in env.items():
        if k.upper() == key.upper():
            return v
    return None


def steam_libraries(steam_root: Path) -> list[Path]:
    """The Steam root plus every extra library listed in steamapps/libraryfolders.vdf."""
    libs = [steam_root]
    try:
        text = (steam_root / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return libs
    for m in _VDF_PATH.finditer(text):
        p = Path(m.group(1).replace("\\\\", "\\"))
        if p not in libs:
            libs.append(p)
    return libs


def _steam_roots(platform: str, home: Path, env: Mapping[str, str]) -> list[Path]:
    if platform == "win32":
        return [Path(_env(env, "PROGRAMFILES(X86)") or r"C:\Program Files (x86)") / "Steam"]
    if platform == "darwin":
        return [home / "Library" / "Application Support" / "Steam"]
    return [
        home / ".local" / "share" / "Steam",
        home / ".steam" / "steam",
        home / "snap" / "steam" / "common" / ".local" / "share" / "Steam",
        home / ".var" / "app" / "com.valvesoftware.Steam" / ".local" / "share" / "Steam",
    ]


def candidate_dirs(platform: str, home: Path, env: Mapping[str, str]) -> list[Path]:
    """Every place TTS might keep its data, most likely first. The paths may not exist."""
    if platform == "win32":
        profile = Path(_env(env, "USERPROFILE") or str(home))
        docs = [profile / "Documents"]
        for key in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
            value = _env(env, key)
            if value:
                docs.append(Path(value) / "Documents")
        dirs = [d / "My Games" / "Tabletop Simulator" for d in docs]
    elif platform == "darwin":
        dirs = [home / "Library" / "Tabletop Simulator"]
    else:
        dirs = [
            home / ".local" / "share" / "Tabletop Simulator",
            home / "snap" / "steam" / "common" / ".local" / "share" / "Tabletop Simulator",
            home / ".var" / "app" / "com.valvesoftware.Steam" / ".local" / "share" / "Tabletop Simulator",
        ]
    # TTS's "Game Data" mod location lives inside the game's install folder
    for root in _steam_roots(platform, home, env):
        for lib in steam_libraries(root):
            dirs.append(lib / "steamapps" / "common" / "Tabletop Simulator" / "Tabletop Simulator_Data")
    unique: list[Path] = []
    for d in dirs:
        if d not in unique:
            unique.append(d)
    return unique


def _has_workshop(d: Path) -> bool:
    return (d / "Mods" / "Workshop").is_dir()


def resolve_tts_dir(platform: str, home: Path, env: Mapping[str, str],
                    explicit: str | None = None, mod_ids: set[int] | None = None) -> Path:
    """Pick the TTS data folder: --tts-dir, then TTS_DIR, then the usual places."""
    chosen = explicit or _env(env, "TTS_DIR")
    if chosen:
        d = Path(chosen).expanduser()
        if not _has_workshop(d):
            raise TTSDirError(f"{d} has no Mods/Workshop folder. Point it at the folder that contains Mods.")
        return d
    found = [d for d in candidate_dirs(platform, home, env) if _has_workshop(d)]
    if not found:
        raise TTSDirError(
            "Couldn't find Tabletop Simulator's data folder. Open TTS and load the mod once, "
            "or set TTS_DIR to the folder that contains Mods/Workshop.")
    if len(found) == 1:
        return found[0]
    if mod_ids:
        with_mod = [d for d in found
                    if any((d / "Mods" / "Workshop" / f"{m}.json").is_file() for m in mod_ids)]
        if len(with_mod) == 1:
            return with_mod[0]
    listing = "\n  ".join(str(d) for d in found)
    raise TTSDirError(f"Found more than one TTS data folder:\n  {listing}\nSet TTS_DIR to the one you use.")
```

- [ ] **Step 6: Run the tests and watch them pass**

Run: `python3 -m unittest tests.test_paths -v`
Expected: 12 tests, `OK`

- [ ] **Step 7: Commit** (stage, propose, wait for approval)

```bash
git add .gitignore .gitattributes LICENSE Makefile tts_enhance/__init__.py tts_enhance/paths.py tests/__init__.py tests/test_paths.py
git commit -m "Add repo scaffold and TTS data folder discovery" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 2: Workshop file access (find, locate, splice, verify)

**Files:**
- Create: `tts_enhance/workshop.py`, `tests/fixtures.py`, `tests/test_workshop.py`

**Interfaces:**
- Produces: `WorkshopError(Exception)`; `read_raw(path: Path) -> str`; `write_raw_atomic(path: Path, raw: str) -> None`; `parse(raw: str, path: Path | None = None) -> dict`; `iter_objects(objs) -> Iterator[dict]`; `find_object(data: dict, guid: str, nickname: str) -> dict`; `FieldSpan(start: int, end: int, ensure_ascii: bool)`; `locate_field(raw: str, obj: dict, field: str) -> FieldSpan`; `replace_field(raw: str, span: FieldSpan, new_value: str) -> str`; `check_only_field_changed(old_data: dict, new_raw: str, guid: str, nickname: str, field: str, expected: str) -> dict` (returns the parsed new data)
- Produces (tests): `tests/fixtures.py` with `MACHINE_LUA: str`, `MACHINE_XML: str`, `mod() -> dict`, `mod_text(data: dict | None = None, ensure_ascii: bool = False) -> str`

- [ ] **Step 1: Write the fixture module** `tests/fixtures.py`

```python
"""Synthetic TTS mod files for tests. Never real ForceOrg content."""
from __future__ import annotations

import json

# CRLF lines plus one bare-LF line, like the real bundled Yellow Machine script
MACHINE_LUA = (
    "local ERROR_RED = { 1, 0.25, 0.25 }\r\n"
    "function formatWeapon(weaponProfile, number)\r\n"
    '    if edition == "10e" then\r\n'
    "        return 1\r\n"
    "    end\r\n"
    "end\n"
    "function showAssociatedModel(_,_, button)\r\n"
    "end\r\n"
)
MACHINE_XML = (
    '<Panel id="mainPanel">\r\n'
    '    <VerticalLayout id="welcomeWindow" active="false" visibility="hidden">\r\n'
    "</Panel>"
)


def mod() -> dict:
    return {
        "SaveName": "Fixture",
        "ObjectStates": [
            # same script as the machine, on an earlier object: locate_field must not pick this one
            {"GUID": "aaaaaa", "Name": "BlockSquare", "Nickname": "Other", "LuaScript": MACHINE_LUA, "XmlUI": ""},
            {"GUID": "46ccee", "Name": "BlockSquare", "Nickname": "Yellow Machine",
             "LuaScript": MACHINE_LUA, "XmlUI": MACHINE_XML,
             "Description": "caf\u00e9 \u2014 unicode stays put"},
            {"GUID": "bbbbbb", "Name": "Bag", "Nickname": "Bag", "ContainedObjects": [
                {"GUID": "cccccc", "Name": "Custom_Model", "Nickname": "Inside", "LuaScript": "print(1)"},
            ]},
        ],
    }


def mod_text(data: dict | None = None, ensure_ascii: bool = False) -> str:
    """TTS writes 2-space indented JSON; ForceOrg has raw unicode and \\u escapes, so test both."""
    return json.dumps(data or mod(), indent=2, ensure_ascii=ensure_ascii)
```

- [ ] **Step 2: Write the failing tests** in `tests/test_workshop.py`

```python
import json
import tempfile
import unittest
from pathlib import Path

from tests.fixtures import MACHINE_LUA, mod, mod_text
from tts_enhance.workshop import (WorkshopError, check_only_field_changed, find_object, locate_field,
                                  parse, read_raw, replace_field, write_raw_atomic)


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
            new = replace_field(raw, span, "caf\u00e9 changed")
            self.assertEqual("caf\\u00e9 changed" in new, ensure_ascii)

    def test_invalid_json_is_reported(self):
        with self.assertRaisesRegex(WorkshopError, "half-downloaded"):
            parse('{"ObjectStates": [')
```

- [ ] **Step 3: Run them and watch them fail**

Run: `python3 -m unittest tests.test_workshop -v`
Expected: `ModuleNotFoundError: No module named 'tts_enhance.workshop'`

- [ ] **Step 4: Implement** `tts_enhance/workshop.py`

```python
"""Read a TTS Workshop file and rewrite one object's text field, leaving every other byte as it was."""
from __future__ import annotations

import json
import os
import re
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class WorkshopError(Exception):
    """The file or object isn't what an enhancement expects."""


def read_raw(path: Path) -> str:
    with open(path, encoding="utf-8", newline="") as f:  # newline="" keeps \r\n exactly
        return f.read()


def write_raw_atomic(path: Path, raw: str) -> None:
    """Write next to the target, then swap it in, so a crash can't leave a half-written mod."""
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(raw)
        os.replace(tmp, path)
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
```

- [ ] **Step 5: Run the tests and watch them pass**

Run: `python3 -m unittest tests.test_workshop -v`
Expected: 7 tests, `OK`

- [ ] **Step 6: Commit** (stage, propose, wait for approval)

```bash
git add tts_enhance/workshop.py tests/fixtures.py tests/test_workshop.py
git commit -m "Add Workshop file access that edits one field in place" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 3: Find/replace patching

**Files:**
- Create: `tts_enhance/patching.py`, `tests/test_patching.py`

**Interfaces:**
- Produces: `Patch(find: str, replace: str, count: int = 1)` (frozen dataclass; texts use `"\n"` line endings); constants `PENDING = "pending"`, `ALREADY = "already applied"`, `CHANGED = "mod changed"`; `PatchError(Exception)`; `check_patch(target: str, patch: Patch) -> tuple[str, str | None, str | None]` (status, find form, replace form); `apply_patches(target: str, patches: Sequence[Patch]) -> tuple[str, list[str]]`

- [ ] **Step 1: Write the failing tests** in `tests/test_patching.py`

```python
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
```

- [ ] **Step 2: Run them and watch them fail**

Run: `python3 -m unittest tests.test_patching -v`
Expected: `ModuleNotFoundError: No module named 'tts_enhance.patching'`

- [ ] **Step 3: Implement** `tts_enhance/patching.py`

```python
"""Anchored find/replace patches that tolerate CRLF/LF and are safe to apply twice."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

PENDING = "pending"
ALREADY = "already applied"
CHANGED = "mod changed"


class PatchError(Exception):
    """A patch's expected text isn't there (the mod changed), so nothing was applied."""


@dataclass(frozen=True)
class Patch:
    find: str          # "\n" line endings; converted to the target's style when matching
    replace: str
    count: int = 1


def _line_ending_after(text: str, index: int) -> str:
    j = text.find("\n", index)
    return "\r\n" if j > 0 and text[j - 1] == "\r" else "\n"


def check_patch(target: str, patch: Patch) -> tuple[str, str | None, str | None]:
    """(status, find text as it appears in target, replace text in the same line-ending style)."""
    for nl in ("\r\n", "\n"):
        r = patch.replace.replace("\n", nl)
        if r in target and patch.find.replace("\n", nl) not in target.replace(r, ""):
            return ALREADY, None, None
    for nl in ("\r\n", "\n"):
        f = patch.find.replace("\n", nl)
        n = target.count(f)
        if n == 0:
            continue
        if n != patch.count:
            return CHANGED, None, None
        if "\n" not in patch.find:  # one-line anchor: use the ending of the line it sits on
            nl = _line_ending_after(target, target.index(f))
        return PENDING, f, patch.replace.replace("\n", nl)
    return CHANGED, None, None


def apply_patches(target: str, patches: Sequence[Patch]) -> tuple[str, list[str]]:
    """Apply every patch or none. Returns (new text, status per patch)."""
    plan = []
    for i, p in enumerate(patches, 1):
        status, f, r = check_patch(target, p)
        if status == CHANGED:
            raise PatchError(f"patch {i}: expected text not found exactly {p.count} time(s)")
        plan.append((status, f, r))
    out = target
    for status, f, r in plan:
        if status == PENDING:
            out = out.replace(f, r)
    for i, ((status, _, _), p) in enumerate(zip(plan, patches), 1):
        if status == PENDING and check_patch(out, p)[0] != ALREADY:
            raise PatchError(f"patch {i}: overlaps another patch in the same enhancement")
    return out, [s for s, _, _ in plan]
```

- [ ] **Step 4: Run the tests and watch them pass**

Run: `python3 -m unittest tests.test_patching -v`
Expected: 7 tests, `OK`

- [ ] **Step 5: Commit** (stage, propose, wait for approval)

```bash
git add tts_enhance/patching.py tests/test_patching.py
git commit -m "Add find/replace patching with line-ending handling" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 4: Enhancement manifests

**Files:**
- Create: `tts_enhance/enhancements.py`, `tests/test_enhancements.py`

**Interfaces:**
- Consumes: `Patch` from Task 3
- Produces: `ManifestError(Exception)`; `Enhancement(id, description, mod: int, mod_name, guid, nickname, field, requires: tuple[str, ...], patches: tuple[Patch, ...])`; `load_enhancement(folder: Path) -> Enhancement`; `load_all(root: Path) -> list[Enhancement]`; `ordered(enhs) -> list[Enhancement]`; `select(enhs, only: Sequence[str] = (), skip: Sequence[str] = ()) -> list[Enhancement]`

Manifest format (`manifest.toml`), with `mod_name` added for user-facing messages:
```toml
id = "<same as folder name>"
description = "<one line>"
mod = 3137407072
mod_name = "ForceOrg"
object = { guid = "46ccee", nickname = "Yellow Machine" }
field = "LuaScript"            # or "XmlUI"
requires = []

[[patch]]
find = "01.find.lua"
replace = "01.replace.lua"
count = 1
```
Patch files are read as UTF-8. `\r\n` is normalised to `\n`, and one trailing newline is dropped, so editors and git on Windows can't change what matches.

- [ ] **Step 1: Write the failing tests** in `tests/test_enhancements.py`

```python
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
```

- [ ] **Step 2: Run them and watch them fail**

Run: `python3 -m unittest tests.test_enhancements -v`
Expected: `ModuleNotFoundError: No module named 'tts_enhance.enhancements'`

- [ ] **Step 3: Implement** `tts_enhance/enhancements.py`

```python
"""Load enhancement folders: manifest.toml plus find/replace text files."""
from __future__ import annotations

import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from .patching import Patch

FIELDS = {"LuaScript", "XmlUI"}


class ManifestError(Exception):
    """An enhancement folder is malformed, or the selection doesn't make sense."""


@dataclass(frozen=True)
class Enhancement:
    id: str
    description: str
    mod: int
    mod_name: str
    guid: str
    nickname: str
    field: str
    requires: tuple[str, ...]
    patches: tuple[Patch, ...]


def _read_patch_text(path: Path) -> str:
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    return text[:-1] if text.endswith("\n") else text


def load_enhancement(folder: Path) -> Enhancement:
    mpath = folder / "manifest.toml"
    try:
        m = tomllib.loads(mpath.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise ManifestError(f"{mpath}: {e}") from e

    def need(key: str, typ: type):
        v = m.get(key)
        if not isinstance(v, typ) or isinstance(v, bool):
            raise ManifestError(f"{mpath}: '{key}' is missing or the wrong type")
        return v

    eid = need("id", str)
    if eid != folder.name:
        raise ManifestError(f"{mpath}: id '{eid}' must match folder name '{folder.name}'")
    field = need("field", str)
    if field not in FIELDS:
        raise ManifestError(f"{mpath}: field must be one of {sorted(FIELDS)}")
    obj = need("object", dict)
    requires = m.get("requires", [])
    if not isinstance(requires, list) or not all(isinstance(r, str) for r in requires):
        raise ManifestError(f"{mpath}: 'requires' must be a list of ids")
    patches = []
    for i, p in enumerate(need("patch", list), 1):
        try:
            find = _read_patch_text(folder / p["find"])
            replace = _read_patch_text(folder / p["replace"])
        except (KeyError, TypeError, OSError) as e:
            raise ManifestError(f"{mpath}: patch {i} files: {e}") from e
        count = p.get("count", 1)
        if not find or find == replace or not isinstance(count, int) or isinstance(count, bool) or count < 1:
            raise ManifestError(f"{mpath}: patch {i} is invalid (empty, a no-op, or a bad count)")
        patches.append(Patch(find, replace, count))
    return Enhancement(
        id=eid, description=need("description", str), mod=need("mod", int), mod_name=need("mod_name", str),
        guid=str(obj.get("guid", "")), nickname=str(obj.get("nickname", "")), field=field,
        requires=tuple(requires), patches=tuple(patches))


def load_all(root: Path) -> list[Enhancement]:
    if not root.is_dir():
        raise ManifestError(f"no enhancements folder at {root}")
    return [load_enhancement(d) for d in sorted(root.iterdir()) if (d / "manifest.toml").is_file()]


def ordered(enhs: Sequence[Enhancement]) -> list[Enhancement]:
    """Requirements first, otherwise alphabetical by id."""
    by_id = {e.id: e for e in enhs}
    out: list[Enhancement] = []
    done: set[str] = set()
    visiting: set[str] = set()

    def visit(e: Enhancement) -> None:
        if e.id in done:
            return
        if e.id in visiting:
            raise ManifestError(f"requires cycle at {e.id}")
        visiting.add(e.id)
        for r in e.requires:
            if r not in by_id:
                raise ManifestError(f"{e.id} requires unknown enhancement {r}")
            visit(by_id[r])
        visiting.discard(e.id)
        done.add(e.id)
        out.append(e)

    for e in sorted(enhs, key=lambda x: x.id):
        visit(e)
    return out


def select(enhs: Sequence[Enhancement], only: Sequence[str] = (), skip: Sequence[str] = ()) -> list[Enhancement]:
    ids = {e.id for e in enhs}
    unknown = [x for x in (*only, *skip) if x not in ids]
    if unknown:
        raise ManifestError("unknown enhancement(s): " + ", ".join(unknown) + ". Run 'list' to see the names.")
    chosen = [e for e in enhs if (not only or e.id in only) and e.id not in skip]
    chosen_ids = {e.id for e in chosen}
    for e in chosen:
        for r in e.requires:
            if r not in chosen_ids:
                raise ManifestError(f"{e.id} needs {r}; include {r} too, or skip {e.id}")
    return chosen
```

- [ ] **Step 4: Run the tests and watch them pass**

Run: `python3 -m unittest tests.test_enhancements -v`
Expected: 7 tests, `OK`

- [ ] **Step 5: Commit** (stage, propose, wait for approval)

```bash
git add tts_enhance/enhancements.py tests/test_enhancements.py
git commit -m "Add enhancement manifest loading, ordering and selection" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 5: Backups, fingerprints and restore

**Files:**
- Create: `tts_enhance/state.py`, `tests/test_state.py`

**Interfaces:**
- Produces: `sha256_file(path) -> str`; `read_state(mod_path) -> dict | None`; `is_our_output(mod_path) -> bool`; `prepare_backup(mod_path) -> None`; `record_write(mod_path, applied_ids: Iterable[str]) -> None`; constants `RESTORED = "restored"`, `STEAM_REPLACED = "steam replaced"`, `NOTHING = "nothing to undo"`; `restore(mod_path) -> str`. Files sit next to the mod: `<name>.tts-enhance.orig` and `<name>.tts-enhance.json`.

- [ ] **Step 1: Write the failing tests** in `tests/test_state.py`

```python
import tempfile
import unittest
from pathlib import Path

from tts_enhance.state import (NOTHING, RESTORED, STEAM_REPLACED, is_our_output, prepare_backup, read_state,
                               record_write, restore)


class StateTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.p = Path(self._tmp.name) / "1.json"
        self.p.write_text("stock")

    def tearDown(self):
        self._tmp.cleanup()

    def orig(self):
        return self.p.with_name("1.json.tts-enhance.orig")

    def ours(self, text, applied):
        self.p.write_text(text)
        record_write(self.p, applied)

    def test_first_backup_and_record(self):
        prepare_backup(self.p)
        self.assertEqual(self.orig().read_text(), "stock")
        self.ours("patched", ["a"])
        self.assertTrue(is_our_output(self.p))
        self.assertEqual(read_state(self.p)["applied"], ["a"])

    def test_backup_kept_while_file_is_our_output(self):
        prepare_backup(self.p)
        self.ours("patched", ["a"])
        prepare_backup(self.p)
        self.assertEqual(self.orig().read_text(), "stock")
        self.ours("patched more", ["b"])
        self.assertEqual(read_state(self.p)["applied"], ["a", "b"])

    def test_steam_update_takes_a_fresh_backup(self):
        prepare_backup(self.p)
        self.ours("patched", ["a"])
        self.p.write_text("new stock from steam")
        prepare_backup(self.p)
        self.assertEqual(self.orig().read_text(), "new stock from steam")
        self.assertEqual(read_state(self.p)["applied"], [])

    def test_restore(self):
        prepare_backup(self.p)
        self.ours("patched", ["a"])
        self.assertEqual(restore(self.p), RESTORED)
        self.assertEqual(self.p.read_text(), "stock")
        self.assertFalse(self.orig().exists())
        self.assertIsNone(read_state(self.p))

    def test_restore_after_steam_update_leaves_the_file(self):
        prepare_backup(self.p)
        self.ours("patched", ["a"])
        self.p.write_text("new stock from steam")
        self.assertEqual(restore(self.p), STEAM_REPLACED)
        self.assertEqual(self.p.read_text(), "new stock from steam")
        self.assertFalse(self.orig().exists())

    def test_restore_without_state(self):
        self.assertEqual(restore(self.p), NOTHING)
```

- [ ] **Step 2: Run them and watch them fail**

Run: `python3 -m unittest tests.test_state -v`
Expected: `ModuleNotFoundError: No module named 'tts_enhance.state'`

- [ ] **Step 3: Implement** `tts_enhance/state.py`

```python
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


def _write_state(mod_path: Path, state: dict) -> None:
    _state(mod_path).write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")


def is_our_output(mod_path: Path) -> bool:
    st = read_state(mod_path)
    return (bool(st) and mod_path.is_file() and _orig(mod_path).is_file()
            and st.get("written_sha256") == sha256_file(mod_path))


def prepare_backup(mod_path: Path) -> None:
    """Call before writing. Keeps the backup while the file is still what we last wrote;
    otherwise (first run, or Steam updated the mod) saves the current file as the new stock copy."""
    if is_our_output(mod_path):
        return
    shutil.copy2(mod_path, _orig(mod_path))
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
    if read_state(mod_path) is None:
        return NOTHING
    if not is_our_output(mod_path):
        _cleanup(mod_path)
        return STEAM_REPLACED
    fd, tmp = tempfile.mkstemp(prefix=mod_path.name + ".", suffix=".tmp", dir=mod_path.parent)
    os.close(fd)
    shutil.copy2(_orig(mod_path), tmp)
    os.replace(tmp, mod_path)
    _cleanup(mod_path)
    return RESTORED
```

- [ ] **Step 4: Run the tests and watch them pass**

Run: `python3 -m unittest tests.test_state -v`
Expected: 6 tests, `OK`

- [ ] **Step 5: Commit** (stage, propose, wait for approval)

```bash
git add tts_enhance/state.py tests/test_state.py
git commit -m "Add stock backups, fingerprints and restore" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 6: Detect a running TTS

**Files:**
- Create: `tts_enhance/procs.py`, `tests/test_procs.py`

**Interfaces:**
- Produces: `tts_running(platform: str = sys.platform, run=subprocess.run, proc_root: Path = Path("/proc"), self_pid: int | None = None) -> bool`

- [ ] **Step 1: Write the failing tests** in `tests/test_procs.py`

```python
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
        self.assertTrue(tts_running("darwin", run=fake_run(returncode=0)[0]))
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
```

- [ ] **Step 2: Run them and watch them fail**

Run: `python3 -m unittest tests.test_procs -v`
Expected: `ModuleNotFoundError: No module named 'tts_enhance.procs'`

- [ ] **Step 3: Implement** `tts_enhance/procs.py`

```python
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
            r = run(["pgrep", "-x", "Tabletop Simulator"], capture_output=True, text=True)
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
```

- [ ] **Step 4: Run the tests and watch them pass**

Run: `python3 -m unittest tests.test_procs -v`
Expected: 4 tests, `OK`

- [ ] **Step 5: Commit** (stage, propose, wait for approval)

```bash
git add tts_enhance/procs.py tests/test_procs.py
git commit -m "Add Tabletop Simulator running check" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 7: The CLI and entry points

**Files:**
- Create: `tts_enhance/__main__.py`, `add.bat`, `remove.bat`, `tests/test_cli.py`

**Interfaces:**
- Consumes: all of Tasks 1–6.
- Produces: `main(argv: list[str] | None = None, out=None, platform: str | None = None, home: Path | None = None, env=None, running: bool | None = None) -> int`. Exit codes: `0` OK, `1` something needs attention (an enhancement didn't fit, a file is unreadable), `2` fatal (TTS running, no TTS folder, bad selection).

- [ ] **Step 1: Write the failing tests** in `tests/test_cli.py`

```python
import io
import json
import tempfile
import unittest
from pathlib import Path

from tests.fixtures import mod_text
from tts_enhance.__main__ import main
from tts_enhance.state import sha256_file


def write_enh(root: Path, eid: str, field: str, patches: list[tuple[str, str]]) -> None:
    d = root / eid
    d.mkdir(parents=True)
    lines = [f'id = "{eid}"', f'description = "test {eid}"', "mod = 999", 'mod_name = "Fixture Mod"',
             'object = { guid = "46ccee", nickname = "Yellow Machine" }', f'field = "{field}"', "requires = []"]
    for n, (find, replace) in enumerate(patches, 1):
        (d / f"{n:02}.find.txt").write_text(find + "\n", encoding="utf-8")
        (d / f"{n:02}.replace.txt").write_text(replace + "\n", encoding="utf-8")
        lines += ["", "[[patch]]", f'find = "{n:02}.find.txt"', f'replace = "{n:02}.replace.txt"', "count = 1"]
    (d / "manifest.toml").write_text("\n".join(lines) + "\n", encoding="utf-8")


class CliTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.tts = root / "tts"
        (self.tts / "Mods" / "Workshop").mkdir(parents=True)
        self.mod = self.tts / "Mods" / "Workshop" / "999.json"
        self.stock = mod_text()
        self.mod.write_text(self.stock, encoding="utf-8", newline="")
        self.orig = self.mod.with_name("999.json.tts-enhance.orig")
        self.enh = root / "enhancements"
        write_enh(self.enh, "edition", "LuaScript",
                  [('    if edition == "10e" then', '    if edition == "10e" or edition == "11e" then')])
        write_enh(self.enh, "helper", "LuaScript",
                  [("function showAssociatedModel(_,_, button)",
                    "function helper()\nend\n\nfunction showAssociatedModel(_,_, button)")])
        write_enh(self.enh, "window", "XmlUI",
                  [('<VerticalLayout id="welcomeWindow" active="false" visibility="hidden">',
                    '<VerticalLayout id="welcomeWindow" active="false">')])

    def tearDown(self):
        self._tmp.cleanup()

    def cli(self, *args, running=False):
        out = io.StringIO()
        code = main([*args, "--tts-dir", str(self.tts), "--enhancements-dir", str(self.enh)],
                    out=out, platform="linux", running=running)
        return code, out.getvalue()

    def machine(self):
        data = json.loads(self.mod.read_text(encoding="utf-8"))
        return next(o for o in data["ObjectStates"] if o["GUID"] == "46ccee")

    def test_list(self):
        code, out = self.cli("list")
        self.assertEqual(code, 0)
        for eid in ("edition", "helper", "window"):
            self.assertIn(eid, out)

    def test_add_applies_everything_and_keeps_a_backup(self):
        code, out = self.cli("add")
        self.assertEqual(code, 0, out)
        m = self.machine()
        self.assertIn('or edition == "11e"', m["LuaScript"])
        self.assertIn("function helper()\r\nend\r\n\r\nfunction showAssociatedModel", m["LuaScript"])
        self.assertNotIn('visibility="hidden"', m["XmlUI"])
        self.assertEqual(self.orig.read_text(encoding="utf-8"), self.stock)

    def test_add_twice_changes_nothing_the_second_time(self):
        self.cli("add")
        first = sha256_file(self.mod)
        code, out = self.cli("add")
        self.assertEqual(code, 0)
        self.assertEqual(sha256_file(self.mod), first)
        self.assertEqual(out.count("already applied"), 3, out)
        self.assertEqual(self.orig.read_text(encoding="utf-8"), self.stock)

    def test_status_before_and_after(self):
        self.assertIn("edition: not applied", self.cli("status")[1])
        self.cli("add")
        code, out = self.cli("status")
        self.assertEqual(code, 0)
        self.assertEqual(out.count(": applied"), 3, out)

    def test_changed_mod_skips_only_that_enhancement(self):
        self.mod.write_text(self.stock.replace('if edition == \\"10e\\" then', "if edition ~= nil then"),
                            encoding="utf-8", newline="")
        code, out = self.cli("add")
        self.assertEqual(code, 1)
        self.assertIn("edition: not applied: Fixture Mod has changed", out)
        self.assertIn("helper: applied", out)
        self.assertEqual(self.cli("status")[0], 1)

    def test_remove_restores_the_original_bytes(self):
        self.cli("add")
        code, out = self.cli("remove")
        self.assertEqual(code, 0)
        self.assertIn("restored", out)
        self.assertEqual(self.mod.read_text(encoding="utf-8"), self.stock)
        self.assertFalse(self.orig.exists())

    def test_remove_after_steam_update_leaves_the_file_alone(self):
        self.cli("add")
        self.mod.write_text(self.stock, encoding="utf-8", newline="")  # Steam re-downloads the mod
        code, out = self.cli("remove")
        self.assertIn("Steam has already replaced", out)
        self.assertEqual(self.mod.read_text(encoding="utf-8"), self.stock)

    def test_refuses_while_tts_is_running(self):
        code, out = self.cli("add", running=True)
        self.assertEqual(code, 2)
        self.assertIn("Close it first", out)
        self.assertEqual(self.mod.read_text(encoding="utf-8"), self.stock)

    def test_force_overrides_the_running_check(self):
        self.assertEqual(self.cli("add", "--force", running=True)[0], 0)

    def test_only_and_skip(self):
        self.cli("add", "--only", "window")
        m = self.machine()
        self.assertNotIn("11e", m["LuaScript"])
        self.assertNotIn('visibility="hidden"', m["XmlUI"])
        self.cli("add", "--skip", "window,helper")
        self.assertIn("11e", self.machine()["LuaScript"])
        code, out = self.cli("add", "--only", "nope")
        self.assertEqual(code, 2)
        self.assertIn("unknown enhancement", out)

    def test_mod_not_downloaded(self):
        self.mod.unlink()
        code, out = self.cli("add")
        self.assertEqual(code, 0)
        self.assertIn("isn't downloaded", out)

    def test_half_downloaded_file(self):
        self.mod.write_text('{"ObjectStates": [', encoding="utf-8")
        code, out = self.cli("add")
        self.assertEqual(code, 1)
        self.assertIn("half-downloaded", out)
```

- [ ] **Step 2: Run them and watch them fail**

Run: `python3 -m unittest tests.test_cli -v`
Expected: `ModuleNotFoundError: No module named 'tts_enhance.__main__'`

- [ ] **Step 3: Implement** `tts_enhance/__main__.py`

```python
"""tts-enhance: apply, check and undo Tabletop Simulator enhancements.

Run from the repo folder:  python -m tts_enhance add | status | remove | list
"""
import sys

if sys.version_info < (3, 11):
    sys.exit("tts-enhance needs Python 3.11 or newer (this is %d.%d)." % sys.version_info[:2])

import argparse  # noqa: E402
import os  # noqa: E402
from pathlib import Path  # noqa: E402

from .enhancements import Enhancement, ManifestError, load_all, ordered, select  # noqa: E402
from .patching import ALREADY, CHANGED, PatchError, apply_patches, check_patch  # noqa: E402
from .paths import TTSDirError, resolve_tts_dir  # noqa: E402
from .procs import tts_running  # noqa: E402
from .state import NOTHING, RESTORED, STEAM_REPLACED, prepare_backup, record_write, restore  # noqa: E402
from .workshop import (WorkshopError, check_only_field_changed, find_object, locate_field,  # noqa: E402
                       parse, read_raw, replace_field, write_raw_atomic)

REPO = Path(__file__).resolve().parent.parent
EXIT_OK, EXIT_ATTENTION, EXIT_FATAL = 0, 1, 2


def _csv(s: str) -> tuple[str, ...]:
    return tuple(x.strip() for x in (s or "").split(",") if x.strip())


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="tts-enhance",
                                description="Apply, check and undo Tabletop Simulator enhancements.")
    p.add_argument("command", choices=["add", "status", "remove", "list"])
    p.add_argument("--only", default="", help="comma-separated enhancement ids to use (default: all)")
    p.add_argument("--skip", default="", help="comma-separated enhancement ids to leave out")
    p.add_argument("--tts-dir", help="TTS data folder (the one that contains Mods); or set TTS_DIR")
    p.add_argument("--force", action="store_true", help="run even if Tabletop Simulator seems to be open")
    p.add_argument("--enhancements-dir", default=str(REPO / "enhancements"), help=argparse.SUPPRESS)
    return p


def _mod_path(tts_dir: Path, mod: int) -> Path:
    return tts_dir / "Mods" / "Workshop" / f"{mod}.json"


def _by_mod(enhs: list[Enhancement]) -> dict[int, list[Enhancement]]:
    groups: dict[int, list[Enhancement]] = {}
    for e in enhs:
        groups.setdefault(e.mod, []).append(e)
    return groups


def cmd_list(enhs, out) -> int:
    for e in enhs:
        print(f"{e.id:30} {e.description}", file=out)
    return EXIT_OK


def _status(e: Enhancement, data: dict) -> str:
    text = find_object(data, e.guid, e.nickname).get(e.field) or ""
    results = [check_patch(text, p)[0] for p in e.patches]
    if all(r == ALREADY for r in results):
        return "applied"
    if any(r == CHANGED for r in results):
        return f"no longer fits ({e.mod_name} has changed)"
    return "not applied"


def cmd_status(enhs, tts_dir: Path, out) -> int:
    code = EXIT_OK
    for mod, group in _by_mod(enhs).items():
        path = _mod_path(tts_dir, mod)
        if not path.is_file():
            for e in group:
                print(f"{e.id}: {e.mod_name} isn't downloaded", file=out)
            continue
        data = parse(read_raw(path), path)
        for e in group:
            try:
                s = _status(e, data)
            except WorkshopError as ex:
                s = f"no longer fits ({ex})"
            if s.startswith("no longer fits"):
                code = EXIT_ATTENTION
            print(f"{e.id}: {s}", file=out)
    return code


def cmd_add(enhs, tts_dir: Path, out) -> int:
    code = EXIT_OK
    for mod, group in _by_mod(enhs).items():
        path = _mod_path(tts_dir, mod)
        name = group[0].mod_name
        if not path.is_file():
            print(f"{name} isn't downloaded: subscribe to it on the Steam Workshop, load it once in TTS, "
                  f"then run this again. Skipped: {', '.join(e.id for e in group)}", file=out)
            continue
        raw = read_raw(path)
        try:
            data = parse(raw, path)
        except WorkshopError as ex:
            print(f"{name}: {ex}", file=out)
            code = EXIT_ATTENTION
            continue
        new_raw, applied, failed = raw, [], set()
        for e in group:
            missing = [r for r in e.requires if r in failed]
            if missing:
                print(f"{e.id}: skipped because {', '.join(missing)} didn't apply", file=out)
                failed.add(e.id)
                code = EXIT_ATTENTION
                continue
            try:
                obj = find_object(data, e.guid, e.nickname)
                span = locate_field(new_raw, obj, e.field)
                before = obj[e.field]
                after, _ = apply_patches(before, e.patches)
                if after == before:
                    print(f"{e.id}: already applied", file=out)
                    applied.append(e.id)
                    continue
                candidate = replace_field(new_raw, span, after)
                data = check_only_field_changed(data, candidate, e.guid, e.nickname, e.field, after)
                new_raw = candidate
                applied.append(e.id)
                print(f"{e.id}: applied", file=out)
            except (PatchError, WorkshopError) as ex:
                failed.add(e.id)
                code = EXIT_ATTENTION
                print(f"{e.id}: not applied: {name} has changed since this enhancement was written ({ex}). "
                      "Your file was left as it is for this one.", file=out)
        if new_raw != raw:
            prepare_backup(path)
            write_raw_atomic(path, new_raw)
            record_write(path, applied)
            print(f"Saved {name}. In TTS, load it from Games > Workshop (not from a save).", file=out)
    return code


def cmd_remove(enhs, tts_dir: Path, out) -> int:
    for mod, group in _by_mod(enhs).items():
        name = group[0].mod_name
        result = restore(_mod_path(tts_dir, mod))
        print({RESTORED: f"{name}: restored the original file.",
               STEAM_REPLACED: f"{name}: Steam has already replaced the file with a fresh copy; nothing to undo.",
               NOTHING: f"{name}: nothing to undo."}[result], file=out)
    return EXIT_OK


def main(argv=None, out=None, platform=None, home=None, env=None, running=None) -> int:
    out = out or sys.stdout
    platform = platform or sys.platform
    args = build_parser().parse_args(argv)
    try:
        enhs = select(ordered(load_all(Path(args.enhancements_dir))), _csv(args.only), _csv(args.skip))
    except ManifestError as ex:
        print(f"error: {ex}", file=out)
        return EXIT_FATAL
    if args.command == "list":
        return cmd_list(enhs, out)
    if args.command in ("add", "remove") and not args.force:
        is_running = tts_running(platform) if running is None else running
        if is_running:
            print("Tabletop Simulator is running. Close it first (or use --force).", file=out)
            return EXIT_FATAL
    try:
        tts_dir = resolve_tts_dir(platform, home or Path.home(), os.environ if env is None else env,
                                  args.tts_dir, {e.mod for e in enhs})
    except TTSDirError as ex:
        print(f"error: {ex}", file=out)
        return EXIT_FATAL
    try:
        if args.command == "status":
            return cmd_status(enhs, tts_dir, out)
        if args.command == "add":
            return cmd_add(enhs, tts_dir, out)
        return cmd_remove(enhs, tts_dir, out)
    except WorkshopError as ex:
        print(f"error: {ex}", file=out)
        return EXIT_FATAL


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Write the Windows wrappers**

`add.bat`:
```bat
@echo off
setlocal
cd /d "%~dp0"
set "PY=py -3"
where py >nul 2>nul || set "PY=python"
%PY% --version >nul 2>nul
if errorlevel 1 (
  echo Python 3.11 or newer is needed. Get it from https://www.python.org/downloads/
  echo and tick "Add python.exe to PATH" while installing.
  pause
  exit /b 1
)
%PY% -m tts_enhance add %*
echo.
pause
```

`remove.bat`: the same file with `add %*` replaced by `remove %*`.

- [ ] **Step 5: Run the CLI tests and the full suite**

Run: `python3 -m unittest tests.test_cli -v && make test`
Expected: 12 CLI tests `OK`, then the whole suite `OK`.

- [ ] **Step 6: Commit** (stage, propose, wait for approval)

```bash
git add tts_enhance/__main__.py add.bat remove.bat tests/test_cli.py
git commit -m "Add the add/status/remove/list CLI and Windows wrappers" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 8: The five ForceOrg enhancements, verified against the real mod

**Files:**
- Create: `enhancements/yellowscribe-11e/manifest.toml`, `enhancements/yellowscribe-timeout/manifest.toml`, `enhancements/yellowscribe-tts2-window/manifest.toml`, `enhancements/yellowscribe-unselect-fix/manifest.toml`, `enhancements/yellowscribe-auto-assign/manifest.toml`, the patch files generated in Step 2, `tools/import_forceorg_patches.py`, `tests/test_enhancement_files.py`

**Interfaces:**
- Consumes: `load_all`, `apply_patches`, `Patch` from earlier tasks.
- Produces: enhancement ids `yellowscribe-11e`, `yellowscribe-timeout`, `yellowscribe-tts2-window`, `yellowscribe-unselect-fix`, `yellowscribe-auto-assign`. The auto-assign `01.replace.lua` is the inserted Lua block followed by the anchor line `function showAssociatedModel(_,_, button)`. Task 9's harness relies on that.

Source files on the maintainer's machine (TTS closed). Pass these paths as arguments; never commit them:
- STOCK: `~/snap/steam/common/.local/share/Tabletop Simulator/Mods/Workshop/3137407072.json.bak-before-11e-patch`
- PATCHED: `~/snap/steam/common/.local/share/Tabletop Simulator/Mods/Workshop/3137407072.json`

- [ ] **Step 1: Write the maintainer tool** `tools/import_forceorg_patches.py`

```python
"""Maintainer tool: regenerate the ForceOrg Yellowscribe patch files.

Takes a stock copy of ForceOrg's Workshop file and a copy with the enhancements hand-applied,
writes each enhancement's NN.find/NN.replace files, then checks that applying every patch to
the stock texts reproduces the patched texts exactly.

Usage: python tools/import_forceorg_patches.py STOCK.json PATCHED.json
"""
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
from tts_enhance.enhancements import load_all, ordered  # noqa: E402
from tts_enhance.patching import apply_patches  # noqa: E402

ENH = REPO / "enhancements"
GUID = "46ccee"


def machine(path: str) -> dict[str, str]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))

    def walk(objs):
        for o in objs or []:
            yield o
            yield from walk(o.get("ContainedObjects"))

    m = next(o for o in walk(data["ObjectStates"]) if o.get("GUID") == GUID)
    return {f: m[f].replace("\r\n", "\n") for f in ("LuaScript", "XmlUI")}


def line_with(text: str, needle: str) -> str:
    hits = [line for line in text.split("\n") if needle in line]
    assert len(hits) == 1, f"{needle!r}: {len(hits)} lines"
    return hits[0]


def block(text: str, first_line: str, last_line: str) -> str:
    lines = text.split("\n")
    a = lines.index(first_line)
    return "\n".join(lines[a:lines.index(last_line, a) + 1])


def once(text: str, snippet: str) -> str:
    assert text.count(snippet) == 1, f"{snippet[:60]!r} appears {text.count(snippet)} times"
    return snippet


def write(eid: str, n: int, ext: str, find: str, replace: str) -> None:
    d = ENH / eid
    d.mkdir(parents=True, exist_ok=True)
    for kind, text in (("find", find), ("replace", replace)):
        assert text.isascii(), f"{eid} {n:02}.{kind} is not ASCII"
        (d / f"{n:02}.{kind}.{ext}").write_text(text + "\n", encoding="utf-8", newline="\n")


def main(stock_path: str, patched_path: str) -> None:
    stock, final = machine(stock_path), machine(patched_path)
    S, F, SX, FX = stock["LuaScript"], final["LuaScript"], stock["XmlUI"], final["XmlUI"]

    write("yellowscribe-11e", 1, "lua",
          line_with(S, 'interpolate(edition == "10e" and WEAPON_ENTRY_TEMPLATE_10E'),
          line_with(F, 'interpolate((edition == "10e" or edition == "11e") and WEAPON_ENTRY_TEMPLATE_10E'))
    write("yellowscribe-11e", 2, "lua",
          line_with(S, 'if edition == "10e" then'),
          line_with(F, 'if edition == "10e" or edition == "11e" then'))

    write("yellowscribe-timeout", 1, "lua",
          once(S, "        || loadedData ~= nil,\n        20,"),
          once(F, "        || loadedData ~= nil,\n        180,"))

    for n, needle_stock, needle_final in (
            (1, 'onClick="selectModelGroup"', 'onClick="46ccee/selectModelGroup"'),
            (2, 'id="loading"', 'id="loading"'),
            (3, 'id="welcomeWindow"', 'id="welcomeWindow"'),
            (4, 'id="postLoading"', 'id="postLoading"')):
        write("yellowscribe-tts2-window", n, "xml", line_with(SX, needle_stock), line_with(FX, needle_final))

    write("yellowscribe-unselect-fix", 1, "lua",
          once(S, "        for _,modelData in ipairs(army[unitID].models.models[modelID].associatedModels) do\n"
                  "            getObjectFromGUID(modelData.GUID).highlightOff()\n"
                  "        end"),
          once(F, "        local assoc = army[unitID].models.models[modelID].associatedModels\n"
                  "        if assoc ~= nil then\n"
                  "            for _,modelData in ipairs(assoc) do\n"
                  "                local obj = getObjectFromGUID(modelData.GUID)\n"
                  "                if obj ~= nil then obj.highlightOff() end\n"
                  "            end\n"
                  "        end"))

    anchor = "function showAssociatedModel(_,_, button)"
    write("yellowscribe-auto-assign", 1, "lua",
          once(S, anchor), block(F, "--[[ AUTO-ASSIGN (local patch) ]]--", anchor))
    reset = "    self.createButton(RESET_YELLOWSCRIBE_BUTTON)"
    write("yellowscribe-auto-assign", 2, "lua",
          once(S, reset), once(F, reset + "\n    self.createButton(AUTO_ASSIGN_BUTTON)"))

    # applying everything to the stock texts must reproduce the patched texts exactly
    texts = {"LuaScript": S, "XmlUI": SX}
    for e in ordered(load_all(ENH)):
        texts[e.field], _ = apply_patches(texts[e.field], e.patches)
    assert texts["LuaScript"] == F, "LuaScript doesn't round-trip"
    assert texts["XmlUI"] == FX, "XmlUI doesn't round-trip"
    print("patch files written; stock + patches == patched for LuaScript and XmlUI")


if __name__ == "__main__":
    main(*sys.argv[1:3])
```

- [ ] **Step 2: Write the five manifests, then generate the patch files**

Each manifest has this shape. Only `id`, `description`, `field` and the number of `[[patch]]` blocks vary:

`enhancements/yellowscribe-11e/manifest.toml`:
```toml
id = "yellowscribe-11e"
description = "11th-edition lists load like 10th (fixes 'attempt to concatenate a nil value')"
mod = 3137407072
mod_name = "ForceOrg"
object = { guid = "46ccee", nickname = "Yellow Machine" }
field = "LuaScript"
requires = []

[[patch]]
find = "01.find.lua"
replace = "01.replace.lua"
count = 1

[[patch]]
find = "02.find.lua"
replace = "02.replace.lua"
count = 1
```

`enhancements/yellowscribe-timeout/manifest.toml`:
```toml
id = "yellowscribe-timeout"
description = "Wait 3 minutes (not 20 s) for yellowscribe.link, time to answer TTS 2.0's network prompt"
mod = 3137407072
mod_name = "ForceOrg"
object = { guid = "46ccee", nickname = "Yellow Machine" }
field = "LuaScript"
requires = []

[[patch]]
find = "01.find.lua"
replace = "01.replace.lua"
count = 1
```

`enhancements/yellowscribe-tts2-window/manifest.toml`:
```toml
id = "yellowscribe-tts2-window"
description = "Show Yellowscribe's code box in TTS 2.0 (visibility fix) and route card clicks to the machine"
mod = 3137407072
mod_name = "ForceOrg"
object = { guid = "46ccee", nickname = "Yellow Machine" }
field = "XmlUI"
requires = []

[[patch]]
find = "01.find.xml"
replace = "01.replace.xml"
count = 1

[[patch]]
find = "02.find.xml"
replace = "02.replace.xml"
count = 1

[[patch]]
find = "03.find.xml"
replace = "03.replace.xml"
count = 1

[[patch]]
find = "04.find.xml"
replace = "04.replace.xml"
count = 1
```

`enhancements/yellowscribe-unselect-fix/manifest.toml`:
```toml
id = "yellowscribe-unselect-fix"
description = "Clicking a pink card again unselects it, even before any model is linked"
mod = 3137407072
mod_name = "ForceOrg"
object = { guid = "46ccee", nickname = "Yellow Machine" }
field = "LuaScript"
requires = []

[[patch]]
find = "01.find.lua"
replace = "01.replace.lua"
count = 1
```

`enhancements/yellowscribe-auto-assign/manifest.toml`:
```toml
id = "yellowscribe-auto-assign"
description = "Auto-assign button: links every card to a matching model on the table (one model per weapon profile)"
mod = 3137407072
mod_name = "ForceOrg"
object = { guid = "46ccee", nickname = "Yellow Machine" }
field = "LuaScript"
requires = []

[[patch]]
find = "01.find.lua"
replace = "01.replace.lua"
count = 1

[[patch]]
find = "02.find.lua"
replace = "02.replace.lua"
count = 1
```

Then run (TTS closed):
```bash
W="$HOME/snap/steam/common/.local/share/Tabletop Simulator/Mods/Workshop"
python3 tools/import_forceorg_patches.py "$W/3137407072.json.bak-before-11e-patch" "$W/3137407072.json"
```
Expected: `patch files written; stock + patches == patched for LuaScript and XmlUI`

- [ ] **Step 3: Write the content tests** in `tests/test_enhancement_files.py`

```python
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
```

- [ ] **Step 4: Run the suite**

Run: `make test`
Expected: all tests `OK`, including 4 in `test_enhancement_files`.

- [ ] **Step 5: Acceptance run on a scratch copy of the real stock file**

```bash
W="$HOME/snap/steam/common/.local/share/Tabletop Simulator/Mods/Workshop"
SCRATCH="$(mktemp -d)"
mkdir -p "$SCRATCH/Mods/Workshop"
cp "$W/3137407072.json.bak-before-11e-patch" "$SCRATCH/Mods/Workshop/3137407072.json"
python3 -m tts_enhance status --tts-dir "$SCRATCH"            # expect 5x "not applied"
python3 -m tts_enhance add --tts-dir "$SCRATCH" --force       # expect 5x "applied", exit 0
python3 -I - "$SCRATCH/Mods/Workshop/3137407072.json" "$W/3137407072.json" <<'EOF'
import json, sys
a, b = (json.load(open(p, encoding="utf-8")) for p in sys.argv[1:3])
assert a == b, "tool output differs from the hand-patched file"
print("tool output == hand-patched ForceOrg (whole file, parsed)")
EOF
python3 -m tts_enhance add --tts-dir "$SCRATCH" --force       # expect 5x "already applied"
python3 -m tts_enhance remove --tts-dir "$SCRATCH" --force    # expect "restored"
cmp "$SCRATCH/Mods/Workshop/3137407072.json" "$W/3137407072.json.bak-before-11e-patch" && echo "restore is byte-exact"
rm -rf "$SCRATCH"
```
Expected: every check prints as noted. Here `--force` only skips the TTS-running check; the scratch copy isn't TTS's real file.

- [ ] **Step 6: Commit** (stage, propose, wait for approval)

```bash
git add enhancements tools/import_forceorg_patches.py tests/test_enhancement_files.py
git commit -m "Add the five ForceOrg Yellowscribe enhancements" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 9: Run the auto-assign Lua for real in CI

The spec planned a Python mirror of the matcher plus `luac -p`. Running the actual inserted Lua against stubbed TTS APIs tests the real code instead of a copy and also catches syntax errors, so it replaces both. The test skips locally when no Lua interpreter is installed. CI installs `lua5.2`.

**Files:**
- Create: `tests/lua/auto_assign_harness.lua`, `tests/test_lua_auto_assign.py`, `.github/workflows/tests.yml`

**Interfaces:**
- Consumes: `enhancements/yellowscribe-auto-assign/01.replace.lua` (inserted block plus the anchor line, from Task 8). It also relies on the globals that block reads: `army`, `YELLOW_STORAGE_GUID`, `ERROR_RED`, `self`, `getAllObjects`, `broadcastToAll`, `clone`.

- [ ] **Step 1: Write the harness** `tests/lua/auto_assign_harness.lua`

```lua
-- Runs the yellowscribe-auto-assign Lua outside TTS, with TTS's API stubbed out.
-- Usage: lua auto_assign_harness.lua path/to/yellowscribe-auto-assign/01.replace.lua

local f = assert(io.open(arg[1], "r"))
local source = f:read("*a")
f:close()
-- the replace text ends with the anchor line it is inserted before; drop that line
local anchorAt = source:find("function showAssociatedModel", 1, true)
assert(anchorAt, "anchor line not found")
source = source:sub(1, anchorAt - 1)

-- globals the Yellow Machine script provides
YELLOW_STORAGE_GUID = "43ecc1"
ERROR_RED = { 1, 0.25, 0.25 }
function clone(orig)
    if type(orig) ~= "table" then return orig end
    local copy = {}
    for k, v in pairs(orig) do copy[clone(k)] = clone(v) end
    return copy
end

local broadcasts, cardColors, objects = {}, {}, {}
function broadcastToAll(msg) broadcasts[#broadcasts + 1] = msg end
function getAllObjects() return objects end
self = { UI = { setAttribute = function(id, attr, value) cardColors[id] = value end } }

local chunk = assert((load or loadstring)(source, "=auto-assign"))
chunk()
assert(type(autoAssignModels) == "function", "autoAssignModels is not defined")

local guidCounter = 0
local function reset()
    for i = #objects, 1, -1 do objects[i] = nil end
    for i = #broadcasts, 1, -1 do broadcasts[i] = nil end
    for k in pairs(cardColors) do cardColors[k] = nil end
    army = nil
end

local function put(nickname, size, internal)
    guidCounter = guidCounter + 1
    local guid = string.format("g%05d", guidCounter)
    local obj = { name = internal or "Custom_Model" }
    obj.getGUID = function() return guid end
    obj.getName = function() return nickname end
    obj.getData = function() return { GUID = guid, Nickname = nickname, States = { ["2"] = {} } } end
    obj.getBoundsNormalized = function() return { size = { x = size or 1, y = 1, z = size or 1 } } end
    obj.highlightOn = function() end
    objects[#objects + 1] = obj
    return obj
end

local function card(name, ...)
    local weapons = {}
    for _, w in ipairs({ ... }) do weapons[#weapons + 1] = { name = w, number = 1 } end
    return { name = name, number = 1, weapons = weapons, abilities = {} }
end

local function unit(name, cards) return { name = name, models = { models = cards } } end

local function linked(model)
    assert(model.associatedModels and #model.associatedModels == 1, "expected exactly one linked model")
    return model.associatedModels[1]
end

local function expectName(model, want, label)
    local got = linked(model).Nickname
    if got ~= want then error(label .. ": expected '" .. want .. "', got '" .. tostring(got) .. "'", 2) end
end

local scenarios = {}

scenarios["one model per weapon profile; champion stays on its own card"] = function()
    put("Wych w/ Splinter Pistol + Hydra Gauntlets")
    put("Wych w/ Hydra Gauntlets")
    put("Wych w/ Splinter Pistol + Razorflails")
    put("Wych Hekatrix w/ Blast Pistol + Agoniser")
    put("Wych Hekatrix w/ Splinter Pistol + Hekatarii Blade")
    put("Wych 1")
    put("Wych", 1, "CardCustom") -- a datasheet card, never a model
    local hydra = card("Wych", "Hydra gauntlets", "Splinter pistol")
    local flails = card("Wych", "Razorflails", "Splinter pistol")
    local hekatrix = card("Hekatrix", "Agoniser", "Blast pistol")
    army = { u1 = unit("Wyches", { m1 = hydra, m2 = flails, m3 = hekatrix }) }
    autoAssignModels()
    expectName(hydra, "Wych w/ Splinter Pistol + Hydra Gauntlets", "hydra card")
    expectName(flails, "Wych w/ Splinter Pistol + Razorflails", "razorflail card")
    expectName(hekatrix, "Wych Hekatrix w/ Blast Pistol + Agoniser", "hekatrix card")
    assert(linked(hydra).States == nil, "States should be stripped")
    assert(cardColors["u1|m1"] == "#33ff33", "a linked card should turn green")
end

scenarios["bigger, newer sculpt wins; leader stays on its card"] = function()
    put("Mandrake", 0.9, "Custom_Assetbundle")
    put("Mandrake Warrior", 1.3)
    put("Mandrake Nightfiend", 1.3)
    local mandrake = card("Mandrake", "Baleblast", "Glimmersteel blade")
    local nightfiend = card("Nightfiend", "Baleblast", "Glimmersteel blade")
    army = { u1 = unit("Mandrakes", { m1 = mandrake, m2 = nightfiend }) }
    autoAssignModels()
    expectName(mandrake, "Mandrake Warrior", "mandrake card")
    expectName(nightfiend, "Mandrake Nightfiend", "nightfiend card")
end

scenarios["same profile in another squad follows a hand-linked choice"] = function()
    put("Wych w/ Splinter Pistol + Hydra Gauntlets")
    local handPicked = card("Wych", "Hydra gauntlets", "Splinter pistol")
    handPicked.associatedModels = { { GUID = "manual1", Nickname = "Wych w/ Razorflails" } }
    handPicked.associatedModelBounds = { size = { x = 1, y = 1, z = 1 } }
    local other = card("Wych", "Hydra gauntlets", "Splinter pistol")
    army = { a = unit("Wyches", { m1 = handPicked }), b = unit("Wyches", { m1 = other }) }
    autoAssignModels()
    assert(linked(other).GUID == "manual1", "expected the hand-linked model, got " .. tostring(linked(other).GUID))
    assert(linked(handPicked).GUID == "manual1", "a hand-linked card must not change")
end

scenarios["same profile in two squads gets the identical model"] = function()
    put("Wych w/ Splinter Pistol + Hydra Gauntlets")
    put("Wych w/ Splinter Pistol + Hydra Gauntlets")
    local a = card("Wych", "Hydra gauntlets", "Splinter pistol")
    local b = card("Wych", "Hydra gauntlets", "Splinter pistol")
    army = { a = unit("Wyches", { m1 = a }), b = unit("Wyches", { m1 = b }) }
    autoAssignModels()
    assert(linked(a).GUID == linked(b).GUID, "the squads got different models")
    assert(broadcasts[1]:find("1 matching another squad", 1, true), broadcasts[1])
end

scenarios["plural model names match singular cards"] = function()
    put("Scourges")
    local scourge = card("Scourge", "Dark lance")
    army = { u1 = unit("Scourges", { m1 = scourge }) }
    autoAssignModels()
    expectName(scourge, "Scourges", "scourge card")
end

scenarios["no match leaves the card for hand linking and says so"] = function()
    put("Archon", 1, "CardCustom")
    local archon = card("Archon", "Huskblade")
    army = { u1 = unit("Archon", { m1 = archon }) }
    autoAssignModels()
    assert(archon.associatedModels == nil, "the card should stay unlinked")
    assert(broadcasts[2] and broadcasts[2]:find("Archon: Archon", 1, true), tostring(broadcasts[2]))
end

scenarios["very long names are handled"] = function()
    put("Kabalite Sybariite w/ Splinter Pistol + Power Sword + Phantasm Granade Launcher " .. string.rep("x", 300))
    local c = card("Kabalite Sybariite", "Power sword")
    army = { u1 = unit("Kabalite Warriors", { m1 = c }) }
    autoAssignModels()
    assert(c.associatedModels ~= nil, "long-named model should still match")
end

local names = {}
for name in pairs(scenarios) do names[#names + 1] = name end
table.sort(names)
local failed = 0
for _, name in ipairs(names) do
    reset()
    local ok, err = pcall(scenarios[name])
    if ok then
        print("ok   " .. name)
    else
        failed = failed + 1
        print("FAIL " .. name .. "\n     " .. tostring(err))
    end
end
if failed > 0 then os.exit(1) end
print(#names .. " scenarios passed")
```

- [ ] **Step 2: Write the Python wrapper** `tests/test_lua_auto_assign.py`

```python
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
        r = subprocess.run([lua, str(HARNESS), str(BLOCK)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
```

- [ ] **Step 3: Run it locally**

Run: `python3 -m unittest tests.test_lua_auto_assign -v`
Expected locally: `skipped 'no Lua interpreter installed (CI installs lua5.2)'`. It runs for real in CI (Step 5).

- [ ] **Step 4: Write the CI workflow** `.github/workflows/tests.yml`

```yaml
name: tests
on: [push, pull_request]
jobs:
  test:
    strategy:
      fail-fast: false
      matrix:
        os: [ubuntu-latest, windows-latest, macos-latest]
    runs-on: ${{ matrix.os }}
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.11"
      - name: Install Lua (runs the auto-assign harness)
        if: runner.os == 'Linux'
        run: sudo apt-get update && sudo apt-get install -y lua5.2
      - run: python -m unittest discover -s tests -t . -v
```

- [ ] **Step 5: Commit** (stage, propose, wait for approval). CI first runs once the maintainer pushes (Task 10). If the Lua harness fails there, fix it before merging to `main`.

```bash
git add tests/lua/auto_assign_harness.lua tests/test_lua_auto_assign.py .github/workflows/tests.yml
git commit -m "Run the auto-assign Lua against stubbed TTS in CI" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 10: README, spec touch-ups, install on the maintainer's machine, publish

**Files:**
- Create: `README.md`
- Modify: `docs/superpowers/specs/2026-12-17-tts-enhancements-design.md`

- [ ] **Step 1: Write** `README.md`

````markdown
# TTS Enhancements

Fixes and extras for Tabletop Simulator mods, applied to **your own downloaded copy** with one command.

The first set improves the Yellowscribe army loader built into **ForceOrg**:

| Enhancement | What it does |
|---|---|
| `yellowscribe-11e` | 11th-edition lists load (fixes *attempt to concatenate a nil value*) |
| `yellowscribe-tts2-window` | the code-entry box shows up in TTS 2.0 |
| `yellowscribe-timeout` | waits 3 minutes for yellowscribe.link, so there's time to allow it in TTS 2.0's Permissions tab |
| `yellowscribe-unselect-fix` | clicking a pink card again unselects it |
| `yellowscribe-auto-assign` | **Auto-assign** button: links every card to a matching model on the table, one model per weapon profile, the same model across squads, newer sculpts preferred |

## Install

You need **Python 3.11+** ([python.org](https://www.python.org/downloads/); on Windows tick *Add python.exe to PATH*) and **git**, or use GitHub's *Code → Download ZIP*.

```
git clone https://github.com/ryanelhamri/tts-enhancements.git
cd tts-enhancements
```

1. In TTS, subscribe to ForceOrg and load it once so it's downloaded.
2. **Close Tabletop Simulator.**
3. Apply:
   - **Windows:** double-click `add.bat`
   - **macOS / Linux:** `make add`
4. In TTS, load ForceOrg from **Games → Workshop**, not from a save, because saves keep the old script.

When ForceOrg updates on Steam, run step 3 again.

## Commands

| | Windows | macOS / Linux |
|---|---|---|
| Apply everything | `add.bat` | `make add` |
| Leave some out | `py -m tts_enhance add --skip yellowscribe-auto-assign` | `make add SKIP=yellowscribe-auto-assign` |
| Only some | `py -m tts_enhance add --only yellowscribe-11e` | `make add ONLY=yellowscribe-11e` |
| What's applied? | `py -m tts_enhance status` | `make status` |
| Undo | `remove.bat` | `make remove` |
| List | `py -m tts_enhance list` | `make list` |

If TTS keeps its data somewhere unusual, set `TTS_DIR` to the folder that contains `Mods`, or pass `--tts-dir`.

## Using it in TTS

- The first time Yellowscribe fetches your list, TTS 2.0 asks for network access. Allow `yellowscribe.link` in the **Permissions** tab next to the chat.
- **Auto-assign:** put your models on the table, load your list, click **Auto-assign**. Green cards are linked. Any card it can't match is listed in chat; link it by hand. Cards you link by hand before clicking are kept, and other squads with the same weapon profile follow your choice.

## How it works

Each folder in `enhancements/` holds a `manifest.toml` and small find/replace files. The tool:
- finds TTS's data folder (Windows, macOS, Linux, Steam/snap/Flatpak)
- refuses to run while TTS is open
- changes only the target object's script or UI text
- checks that nothing else in the file changed
- backs up the original next to it (`*.tts-enhance.orig`)

If a mod update moves the code a patch anchors on, that enhancement is skipped with a message and the rest still apply.

## Writing an enhancement

1. Make a folder `enhancements/<id>/` with a `manifest.toml` (copy one of the existing ones).
2. Add `NN.find.*` / `NN.replace.*` pairs. `find` must appear exactly `count` times in the target. `replace` must be specific enough that it isn't already in the stock text. Keep both ASCII.
3. Lua that runs in TTS must not use `string.match`, `gsub` or `gmatch`. TTS's MoonSharp engine throws *pattern too complex* on ordinary model names.
4. `make test`.

## Credits

Yellowscribe is by **ThePants999**, and ForceOrg by its Workshop author. This repo contains only small patches that are applied to your own downloaded copy; it doesn't redistribute either mod. The fixes are offered in the hope they're useful upstream too.

MIT licence for the code in this repo.
````

- [ ] **Step 2: Update the spec** so it matches what was built. In `docs/superpowers/specs/2026-12-17-tts-enhancements-design.md`:
  - In **Enhancement format**: add `mod_name = "ForceOrg"` under `mod = 3137407072`.
  - Replace the bullet "`find`/`replace` files hold the exact text with `\n` line endings. The tool converts them to the target's line endings (ForceOrg uses `\r\n`)…" with: "`find`/`replace` files hold the text with `\n` line endings (one trailing newline is ignored). Matching tries `\r\n` and then `\n`. ForceOrg's script mixes the two, so a one-line anchor takes the ending of the line it sits on."
  - In **Applying a patch**, step 3, change "`replace` text already present → already applied" to "`replace` text present and `find` absent outside it → already applied".
  - In **Testing**, replace the last two bullets ("Python mirror tests…" and "CI (GitHub Actions, Ubuntu)…") with: "CI (GitHub Actions on Ubuntu, Windows and macOS) runs the tests; on Ubuntu it also runs the real auto-assign Lua under Lua 5.2 against stubbed TTS APIs (`tests/lua/auto_assign_harness.lua`), which covers syntax and the matching rules."
  - In **Deliberate shortcuts**, change the last bullet to: "**Lua runs under standard Lua 5.2 in CI, not MoonSharp.** The real test is in TTS. A fuller version could run the scripts in MoonSharp itself in CI."

- [ ] **Step 3: Full check**

Run: `make test && git status --short`
Expected: all tests `OK` (the Lua test skipped locally). Only the README and the spec are modified.

- [ ] **Step 4: Commit** (stage, propose, wait for approval)

```bash
git add README.md docs/superpowers/specs/2026-12-17-tts-enhancements-design.md
git commit -m "Add README and align the spec with the build" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

- [ ] **Step 5: Install on the maintainer's real ForceOrg** (ask the maintainer first, with TTS closed)

```bash
W="$HOME/snap/steam/common/.local/share/Tabletop Simulator/Mods/Workshop"
cp -p "$W/3137407072.json.bak-before-11e-patch" "$W/3137407072.json"   # back to stock
make add                                                               # expect 5x "applied"
make status                                                            # expect 5x "applied"
```
Then the maintainer loads ForceOrg from Workshop in TTS and checks a list end to end. The old `*.bak-before-*` files can be deleted afterwards, once the maintainer agrees.

- [ ] **Step 6: Publish** (the maintainer runs these; pushes to `main` and creating repos are theirs)

```
! cd ~/dev_folder/tts-enhancements && git switch main && git merge --ff-only build-tool
! cd ~/dev_folder/tts-enhancements && gh repo create tts-enhancements --public --source . --push
```
Expected: the repo is live and the `tests` workflow passes on all three OSes, including the Lua harness on Ubuntu.
