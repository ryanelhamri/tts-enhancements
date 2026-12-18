# TTS Enhancements — design

Date: 2026-12-17
Status: approved; built on branch build-tool

## Goal

A public GitHub repo of Tabletop Simulator (TTS) enhancements that friends can
clone and apply with one command (`make add`, or `add.bat` on Windows). The first
enhancements are the fixes and features built on 2026-12-17 for the Yellowscribe
army loader that ForceOrg bundles. The repo is meant to grow into a general suite.

Success looks like this: a friend on Windows, macOS or Linux clones the repo, closes
TTS, runs one command, and ForceOrg's Yellowscribe works with 11th-edition lists
and TTS 2.0 and has the Auto-assign button. When ForceOrg updates, they run the same
command again.

## Decisions

| Topic | Decision |
|---|---|
| Packaging | Patch recipes (anchored find/replace) applied by a Python tool. The repo never contains whole third-party scripts or mod files. |
| Platforms | Windows, macOS, Linux (Steam, snap, Flatpak) |
| Runtime | Python 3.11+, standard library only (`tomllib` for manifests) |
| Where patches land | In place, on the downloaded Workshop file. Re-run after a mod updates. |
| Selection | Everything applicable by default. `SKIP=` and `ONLY=` to opt out or narrow. |
| Repo visibility | Public, MIT licence for our own code |

## Repo layout

```
tts-enhancements/
  README.md
  LICENSE
  Makefile                  # add / remove / status / list / test (Linux, macOS)
  add.bat  remove.bat       # Windows double-click wrappers → py -m tts_enhance
  tts_enhance/
    __main__.py             # CLI: add | remove | status | list
    paths.py                # find the TTS data folder per OS
    workshop.py             # raw-text load/save of Workshop JSON, locate an object's field
    patching.py             # apply and verify find/replace patches
    state.py                # backups, fingerprints, applied record
    procs.py                # "is TTS running?" per OS
  enhancements/
    <id>/
      manifest.toml
      NN.find.<ext>
      NN.replace.<ext>
  tests/
    fixtures.py             # synthetic Workshop files (never real ForceOrg content)
    lua/                    # auto-assign harness run under Lua 5.2 in CI
  .github/workflows/tests.yml  # Python tests on Ubuntu/Windows/macOS + Lua 5.2 harness on Ubuntu
  docs/superpowers/specs/
```

## Commands

| Command | Behaviour |
|---|---|
| `add` | Apply every enhancement whose target mod is downloaded. `SKIP=a,b` and `ONLY=a,b` (Makefile) or `--skip`/`--only` (CLI). |
| `status` | Per enhancement: applied, not applied, mod not downloaded, or no longer fits (mod changed). Exits non-zero on "no longer fits". |
| `remove` | Restore each patched mod from its backup, but only if the file still matches what the tool last wrote. Otherwise report that Steam already replaced it. It always restores the whole mod, undoing every enhancement in it; with `--only`/`--skip` it prints a note saying so (to drop one: `remove`, then `add --skip <id>`). The Makefile `remove` target doesn't pass `SKIP`/`ONLY`. |
| `list` | Show ids and one-line descriptions. |

All commands accept `--tts-dir PATH` (or the `TTS_DIR` environment variable) and `--force`, which skips the TTS-running check.

## Enhancement format

```toml
id = "yellowscribe-11e"
description = "Treat 11th-edition lists like 10th (fixes 'attempt to concatenate a nil value')"
mod = 3137407072                      # Steam Workshop id (ForceOrg)
mod_name = "ForceOrg"
object = { guid = "46ccee", nickname = "Yellow Machine" }
field = "LuaScript"                   # or "XmlUI"
requires = []                         # ids that must be applied first

[[patch]]
find = "01.find.lua"
replace = "01.replace.lua"
count = 1
```

- `find`/`replace` files hold the text with `\n` line endings (one trailing newline is ignored). Matching tries `\r\n` and then `\n`. ForceOrg's script mixes the two, so a one-line anchor takes the ending of the line it sits on.
- An insertion is a patch whose `replace` is the original anchor text with new code added before or after it.

## Applying a patch

1. Parse the Workshop file as JSON. If parsing fails, stop and leave the file untouched.
2. Locate the object by `guid`, falling back to a unique `nickname` match. Locate the byte span of that object's `field` string inside the raw text. That span is the only text the enhancement may change.
3. Check each `[[patch]]` within the span:
   - `replace` text present → already applied, when `find` sits inside `replace` (an insertion) and no `find` remains outside it; otherwise only when `find` is gone entirely (so trimming and deletion patches aren't mistaken for applied).
   - `find` text present exactly `count` times → apply it.
   - otherwise → the mod has changed; the enhancement fails.
4. Each enhancement is all or nothing. If any of its patches fails, none of its edits are kept.
5. Check the result: the new raw text parses as JSON, and compared with the original, only the target object's target field has changed.
6. Write to a temporary file in the same folder and swap it in atomically.

Enhancements apply in dependency order (`requires`), then alphabetically by id. A patch whose prerequisite has failed is skipped with a message.

## Backups and state

- Before the first change to a mod file, copy it to `<file>.tts-enhance.orig` and record its SHA-256.
- Before each write, record the SHA-256 the new file will have as `pending_sha256` in `<file>.tts-enhance.json`. After writing, record the SHA-256 of the new file as `written_sha256`, drop `pending_sha256`, and record the list of applied ids.
- The file counts as the tool's own output when its hash equals `written_sha256` or `pending_sha256`. The pending hash covers a run cut short between the mod write and the state update, so a later `add` keeps the stock backup and a later `remove` still restores it. When `add` finds such an earlier pending write on disk, it promotes the file's hash to `written_sha256` before recording its own pending hash, so two interrupted runs in a row still leave the file recognised.
- If `.orig` exists but `<file>.tts-enhance.json` is missing or unreadable, `add` refuses and changes nothing rather than overwrite the backup; it tells the user to delete the backup copy if the mod file is fresh from Steam, or otherwise to unsubscribe and resubscribe first. `remove` reports nothing to undo and keeps `.orig`.
- `remove` restores `.orig` only when the file is the tool's own output. Before that, it checks the backup's own SHA-256, as described in the atomic-write bullet below. Then it deletes the state files.
- If the file is the tool's own output but `.orig` is missing, the tool refuses rather than guess: `add` won't take the patched file as a new stock copy, and tells the user to delete the mod file, load the mod in TTS once and run `add` again; `remove` reports that the backup is missing, deletes nothing and exits 1.
- If Steam updates the mod, the file's hash no longer matches, so `add` treats it as a fresh stock file: it takes a new backup and re-applies.
- Backups and the state file are written atomically (temp file plus swap). `remove` checks the backup against its recorded SHA-256 first, and if it doesn't match it touches nothing and reports that the backup is corrupt.

## Finding the TTS data folder

Order of precedence:

1. `--tts-dir` / `TTS_DIR`.
2. Candidate folders:
   - Windows: `%USERPROFILE%\Documents\My Games\Tabletop Simulator`, the OneDrive Documents equivalent, and `<library>\steamapps\common\Tabletop Simulator\Tabletop Simulator_Data` for each Steam library listed in `libraryfolders.vdf` (TTS's "Game Data" mod location).
   - macOS: `~/Library/Tabletop Simulator`
   - Linux: `~/.local/share/Tabletop Simulator`, `~/snap/steam/common/.local/share/Tabletop Simulator`, `~/.var/app/com.valvesoftware.Steam/.local/share/Tabletop Simulator`
3. Drop candidates that resolve to the same folder (`~/.steam/steam` is usually a symlink to `~/.local/share/Steam`). Keep only folders that contain `Mods/Workshop`. Prefer the one that has the target mod's `<id>.json`. If several still qualify, list them and ask for `TTS_DIR`.

## Safety

- Refuse to run while TTS is running. Windows: `tasklist /FI "IMAGENAME eq Tabletop Simulator.exe"`. macOS: `pgrep -f "Tabletop Simulator.app/Contents/MacOS/"` (exit 0 means running; `pgrep -x` can't work because macOS cuts process names to 16 characters). Linux: any `/proc/<pid>/exe` whose basename starts with "Tabletop Simulator", excluding the tool's own process. `--force` overrides.
- A file that can't be read or written (locked, no permission) stops the run with `couldn't read or write <file>: <reason>`, a hint to close TTS and let Steam/OneDrive/antivirus finish with the file, and exit 2. `status` reports an unreadable or invalid mod on its own line, exits 1 and carries on with the other mods. A mod file that isn't UTF-8 is reported as such, not as a traceback.
- On Windows, swapping a temp file into place retries up to 5 times, 0.2 s apart, when another program briefly holds the file (`PermissionError`).
- Mod not downloaded: print "Subscribe to <mod>, load it once in TTS, then run again", skip that enhancement, and continue with the rest.
- Never change TTS prefs, saves, or anything outside the target Workshop files. No network access.
- Messages name the enhancement and give the next step.
- Rewritten mod files keep their original permissions and are flushed to disk before being swapped in.

## Initial enhancements (from the 2026-12-17 session)

All target ForceOrg (3137407072), object Yellow Machine (46ccee).

| id | field | change |
|---|---|---|
| `yellowscribe-11e` | LuaScript | edition checks treat `"11e"` like `"10e"` (2 patches) |
| `yellowscribe-timeout` | LuaScript | request timeout 20 s → 180 s, for the TTS 2.0 permission prompt |
| `yellowscribe-tts2-window` | XmlUI | remove `visibility="hidden"` ×3; `active="false"` on loading/postLoading; `46ccee/` prefix on model-card handlers |
| `yellowscribe-unselect-fix` | LuaScript | nil-guard when unselecting a card with no linked models |
| `yellowscribe-auto-assign` | LuaScript | Auto-assign button and matcher (one model per weapon profile, consistent across squads, prefers bigger/newer sculpts, keeps champions on their own cards, no Lua patterns). |

None of these five depend on each other textually, so `requires` is empty for all of them. The field exists for future enhancements that build on another one's inserted code.

The patch text is taken from the stock ForceOrg file. On the maintainer's machine that is the backup `3137407072.json.bak-before-11e-patch`, and the final state of today's hand patches is the expected result.

## Testing

- `make test` runs unit tests with `unittest` (standard library):
  - applying patches to synthetic fixtures; running twice changes nothing
  - mod changed (find text missing or the wrong count) → the enhancement fails and the file is untouched
  - all-or-nothing within an enhancement; dependency ordering
  - only the target span changes; the rest of the file is byte-for-byte identical
  - `remove` restores; `remove` after a simulated Steam update does nothing
  - folder discovery against fake folder trees for each OS
- Lint rule: inserted Lua in `enhancements/` must not use `match(`, `gsub(` or `gmatch(` (MoonSharp throws "pattern too complex").
- CI (GitHub Actions on Ubuntu, Windows and macOS) runs the tests; on Ubuntu it also runs the real auto-assign Lua under Lua 5.2 against stubbed TTS APIs (`tests/lua/auto_assign_harness.lua`), which covers syntax and the matching rules.
- Acceptance on the maintainer's machine: restore the stock file from `.bak-before-11e-patch`, run `make add`, and confirm that the resulting Yellow Machine script and XML equal today's hand-patched ones. Then check it in TTS.

## Public-repo hygiene

- No real Workshop files, saves, logs or prefs in the repo or the fixtures.
- No personal data: no usernames in paths, no Steam ID, no email in content (git author metadata excepted).
- `find` texts are the minimal snippets needed to anchor each patch.
- The README credits ThePants999 (Yellowscribe) and the ForceOrg author. It explains that the repo patches your own downloaded copy, and suggests offering the fixes upstream.

## Deliberate shortcuts (and what a fuller version would do)

- **Windows needs Python installed.** A fuller version would ship a standalone `.exe` (for example PyInstaller) in GitHub Releases.
- **No automatic updating of the tool itself.** Friends run `git pull`. A fuller version could check for a newer release on `add`.
- **The permission-prompt reset from today is not included.** Changing TTS prefs is out of scope, and the README explains how to allow `yellowscribe.link` in TTS's Permissions tab instead.
- **Lua runs under standard Lua 5.2 in CI, not MoonSharp.** The real test is in TTS. A fuller version could run the scripts in MoonSharp itself in CI.

## Out of scope

Patching mods other than ForceOrg (the format supports it; none are planned yet), a GUI, editing saves, and changing TTS settings.
