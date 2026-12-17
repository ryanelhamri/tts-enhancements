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
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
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
    guid = obj.get("guid")
    if not isinstance(guid, str) or not guid:
        raise ManifestError(f"{mpath}: object.guid must be a non-empty string")
    nickname = obj.get("nickname", "")
    if not isinstance(nickname, str):
        raise ManifestError(f"{mpath}: object.nickname must be a string")
    requires = m.get("requires", [])
    if not isinstance(requires, list) or not all(isinstance(r, str) for r in requires):
        raise ManifestError(f"{mpath}: 'requires' must be a list of ids")
    raw_patches = m.get("patch", [])
    if not isinstance(raw_patches, list) or not raw_patches:
        raise ManifestError(f"{mpath}: at least one [[patch]] is required")
    patches = []
    for i, p in enumerate(raw_patches, 1):
        try:
            find = _read_patch_text(folder / p["find"])
            replace = _read_patch_text(folder / p["replace"])
        except (KeyError, TypeError, OSError, UnicodeDecodeError) as e:
            raise ManifestError(f"{mpath}: patch {i} files: {e}") from e
        count = p.get("count", 1)
        if not find or find == replace or not isinstance(count, int) or isinstance(count, bool) or count < 1:
            raise ManifestError(f"{mpath}: patch {i} is invalid (empty, a no-op, or a bad count)")
        patches.append(Patch(find, replace, count))
    return Enhancement(
        id=eid, description=need("description", str), mod=need("mod", int), mod_name=need("mod_name", str),
        guid=guid, nickname=nickname, field=field,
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
