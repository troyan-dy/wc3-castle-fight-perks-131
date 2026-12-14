"""Russian text for compiled Wurst strings, Lua messages and the game lobby."""
from __future__ import annotations

import json
from pathlib import Path
import re

import downgrade_formats as dfmt
from lua_compat import rawcode_to_int
from project_config import import_wc3mcp_modules
from ru_perks import translate_perks

DESCRIPTION = (
    "Выбирайте здания и один из 76 перков на раунд. Войска атакуют сами. "
    "Для дуэли займите место на Западе и выберите компьютер на Востоке. "
    "На разминке можно дополнить команды ботами через -fill1…-fill6. "
    "Castle Fight: Perks Edition v10.23 · castlefightperks.xyz"
)
_DATA = Path(__file__).resolve().parents[1] / "data"
_TAGS = {
    "air": "воздух", "ground": "земля", "melee": "ближний", "ranged": "стрелок",
    "mechanical": "механизм", "anti-air": "ПВО", "caster": "маг", "buff": "усиление",
    "special": "особое", "offensive": "атака", "siege": "осада", "tower": "башня",
    "legendary": "легенда", "unknown": "прочее",
}
_LITERAL = re.compile(r'''"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*' ''', re.VERBOSE)
_FILL_DIAGNOSTIC = re.compile(
    r'DisplayTextToPlayer\((?:cp|Player\(0\)), 0, 0,\s*"\|cff66ff66\[Fill(?: Pool| Diag| Bridge)?\]'
    r'.*(?:\n +\.\..*)*',
)


def translate_lobby(info: dfmt.W3iInfo) -> None:
    info.description = DESCRIPTION
    for player in info.players:
        player.name = player.name.replace("Player ", "Игрок ")
    forces = {"Western Force": "Запад", "Eastern Force": "Восток"}
    for force in info.forces:
        force.name = forces.get(force.name, force.name)


def bot_names(w3u: bytes) -> dict[int, str]:
    """Keep the original search terms for the bot's ASCII-only build/prio parser."""
    import_wc3mcp_modules()
    from wc3mcp.formats import objmods

    units = objmods.parse(w3u, levels=False)
    names = {}
    for unit in units.original + units.custom:
        fields = {m.id: m.value for m in unit.mods}
        name = fields.get(b"unam")
        tip = fields.get(b"utip", "")
        if not name and tip.startswith("Trains "):
            name = tip.removeprefix("Trains ").partition("(")[0].strip()
        if name:
            code = unit.base_id if unit.new_id == bytes(4) else unit.new_id
            names[rawcode_to_int(code)] = name
    return names


def translate_lua(lua: str, title: str, *, aliases: dict[int, str] | None = None) -> str:
    labels = json.loads((_DATA / "ru_ui.json").read_text("utf-8"))
    messages = json.loads((_DATA / "ru_messages.json").read_text("utf-8"))
    messages["Castle Fight: Perks Edition v10.23"] = title
    messages["TRIGSTR_2322"] = DESCRIPTION

    def translate_message(match: re.Match[str]) -> str:
        old = match[0][1:-1]
        if old not in messages:
            return match[0]
        return '"' + messages[old] + '"'

    def translate_label(match: re.Match[bytes]) -> bytes:
        word = dfmt.decode_wurst_string(match).decode("utf-8", "replace")
        target = match.string[match.start()-4:match.start()]
        # Only translate displayed tags and placements. The bot also matches "first" in Rescue Strike queries.
        if target in (b"DFb=", b"o7c=") and word in _TAGS:
            return json.dumps(_TAGS[word], ensure_ascii=False).encode()
        if word == "first" and target != b"lYe=":
            return match[0]
        if word in labels:
            return json.dumps(labels[word], ensure_ascii=False).encode()
        return match[0]

    lua = translate_perks(lua)
    lua = lua.replace(
        "'Bought the '..bought..' aura.'",
        "bought=='speed' and 'Купил ауру скорости.' or 'Купил ауру урона.'",
    ).replace("kind..' aura only'", "(kind=='speed' and 'только скорость' or 'только урон')")
    # Keep the actual team announcements and red errors, omit the five green developer traces.
    lua = _FILL_DIAGNOSTIC.sub("", lua)
    lua = _LITERAL.sub(translate_message, lua)
    # Insert a color per UTF-8 character, never between the two bytes of a Russian letter.
    lua = lua.replace(
        "for i = 1, #letters do\n                local ch = letters:sub(i, i)",
        r'for ch in letters:gmatch("[%z\1-\127\194-\244][\128-\191]*") do',
    )
    lua = dfmt.WURST_C_STR_RE.sub(translate_label, lua.encode()).decode()
    if aliases:
        entries = ",".join(f"[{key}]={json.dumps(name, ensure_ascii=False)}" for key, name in aliases.items())
        anchor = "function hb(esb,fsb,gsb)"
        lua = lua.replace(anchor, "_h.CF131_BotNames={" + entries + "} " + anchor)
        for field, rawcode in (("mzb", "qzb"), ("fHb", "HGb")):
            lua = lua.replace(
                f"(opc,qpc.{field},qpc)",
                f"(opc,_h.CF131_BotNames[qpc.{rawcode}] or qpc.{field},qpc)",
            )
            for slot in (267, 272, 275):
                lua = lua.replace(
                    f"wig[{slot}]=wig[250].{field}",
                    f"wig[{slot}]=_h.CF131_BotNames[wig[250].{rawcode}] or wig[250].{field}",
                )
    return lua
