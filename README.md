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

On macOS, `python3` may be older than 3.11 even after installing a newer one. If so, run `python3.12 -m tts_enhance add` or `make add PY=python3.12` (use whichever version you installed).

Run it as your normal user, not as administrator or with `sudo`.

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
| Undo (the whole mod) | `remove.bat` | `make remove` |
| List | `py -m tts_enhance list` | `make list` |

Undo restores the mod's original file, so it removes every enhancement for that mod. To drop just one, undo, then apply again leaving that one out (`--skip <id>` / `SKIP=<id>`).

If TTS keeps its data somewhere unusual, set `TTS_DIR` to the folder that contains `Mods`, or pass `--tts-dir`. On Windows you can run `add.bat --tts-dir "D:\Games\Tabletop Simulator"` from a Command Prompt in this folder.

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
