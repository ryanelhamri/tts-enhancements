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
    seen: set[Path] = set()
    for d in dirs:
        try:
            key = d.resolve(strict=False)  # ~/.steam/steam is usually a symlink to ~/.local/share/Steam
        except (OSError, RuntimeError):
            key = d
        if key not in seen:
            seen.add(key)
            unique.append(d)
    return unique


def _has_workshop(d: Path) -> bool:
    try:
        return (d / "Mods" / "Workshop").is_dir()
    except OSError:  # e.g. a parent folder we aren't allowed to look into
        return False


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
