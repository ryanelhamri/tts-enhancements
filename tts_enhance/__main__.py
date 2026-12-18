"""tts-enhance: apply, check and undo Tabletop Simulator enhancements.

Run from the repo folder:  python -m tts_enhance add | status | remove | list
"""
import sys

if sys.version_info < (3, 11):
    sys.exit("tts-enhance needs Python 3.11 or newer (this is %d.%d)." % sys.version_info[:2])

import argparse  # noqa: E402
import hashlib  # noqa: E402
import os  # noqa: E402
from pathlib import Path  # noqa: E402

from .enhancements import Enhancement, ManifestError, load_all, ordered, select  # noqa: E402
from .patching import ALREADY, CHANGED, PatchError, apply_patches, check_patch  # noqa: E402
from .paths import TTSDirError, resolve_tts_dir  # noqa: E402
from .procs import tts_running  # noqa: E402
from .state import (BACKUP_CORRUPT, BACKUP_MISSING, NOTHING, RESTORED, STEAM_REPLACED, BackupError,  # noqa: E402
                    prepare_backup, record_write, restore)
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
        try:
            data = parse(read_raw(path), path)
        except WorkshopError as ex:
            print(f"{group[0].mod_name}: {ex}", file=out)
            code = EXIT_ATTENTION
            continue
        except OSError as ex:
            print(f"{group[0].mod_name}: {_io_error(ex)}", file=out)
            code = EXIT_ATTENTION
            continue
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
        try:
            raw = read_raw(path)
            data = parse(raw, path)
        except WorkshopError as ex:
            print(f"{name}: {ex}", file=out)
            code = EXIT_ATTENTION
            continue
        new_raw, applied, changed, failed = raw, [], [], set()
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
                changed.append(e.id)
            except (PatchError, WorkshopError) as ex:
                failed.add(e.id)
                code = EXIT_ATTENTION
                print(f"{e.id}: not applied: {name} has changed since this enhancement was written ({ex}). "
                      "Your file was left as it is for this one.", file=out)
        if new_raw != raw:
            # write_raw_atomic writes UTF-8 with newline="", so this is the hash the file will have on disk
            new_sha = hashlib.sha256(new_raw.encode("utf-8")).hexdigest()
            try:
                prepare_backup(path, new_sha)
            except BackupError as ex:
                print(f"{name}: {ex}", file=out)
                code = EXIT_ATTENTION
                continue
            write_raw_atomic(path, new_raw)
            record_write(path, applied)
            for eid in changed:  # only now that the file is saved
                print(f"{eid}: applied", file=out)
            print(f"Saved {name}. In TTS, load it from Games > Workshop (not from a save).", file=out)
    return code


def cmd_remove(enhs, tts_dir: Path, out, selected: bool = False) -> int:
    code = EXIT_OK
    if selected:
        print("note: remove always restores the whole mod, undoing every enhancement in it. "
              "To drop just one, run remove, then add --skip <id>.", file=out)
    for mod, group in _by_mod(enhs).items():
        name = group[0].mod_name
        result = restore(_mod_path(tts_dir, mod))
        if result in (BACKUP_CORRUPT, BACKUP_MISSING):
            code = EXIT_ATTENTION
        print({RESTORED: f"{name}: restored the original file.",
               STEAM_REPLACED: f"{name}: Steam has already replaced the file with a fresh copy; nothing to undo.",
               NOTHING: f"{name}: nothing to undo.",
               BACKUP_CORRUPT: f"{name}: the backup copy doesn't match what was saved, so nothing was restored. "
                               f"In Steam, unsubscribe and resubscribe to {name} to get a fresh copy.",
               BACKUP_MISSING: f"{name}: the backup copy is missing, so nothing was restored. "
                               f"In Steam, unsubscribe and resubscribe to {name} to get a fresh copy."}[result],
              file=out)
    return code


def _io_error(ex: OSError) -> str:
    # a failed os.replace names the temp file first and the real file as filename2
    return (f"couldn't read or write {ex.filename2 or ex.filename or 'a file'}: {ex.strerror or ex}. "
            "Close TTS, let Steam/OneDrive/antivirus finish with the file, then try again.")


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
        return cmd_remove(enhs, tts_dir, out, selected=bool(args.only or args.skip))
    except WorkshopError as ex:
        print(f"error: {ex}", file=out)
        return EXIT_FATAL
    except OSError as ex:
        print(f"error: {_io_error(ex)}", file=out)
        return EXIT_FATAL


if __name__ == "__main__":
    sys.exit(main())
