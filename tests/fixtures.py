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
             "Description": "café — unicode stays put"},
            {"GUID": "bbbbbb", "Name": "Bag", "Nickname": "Bag", "ContainedObjects": [
                {"GUID": "cccccc", "Name": "Custom_Model", "Nickname": "Inside", "LuaScript": "print(1)"},
            ]},
        ],
    }


def mod_text(data: dict | None = None, ensure_ascii: bool = False) -> str:
    """TTS writes 2-space indented JSON; ForceOrg has raw unicode and \\u escapes, so test both."""
    return json.dumps(data or mod(), indent=2, ensure_ascii=ensure_ascii)
