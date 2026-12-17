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
