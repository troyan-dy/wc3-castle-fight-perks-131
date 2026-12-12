"""Localize both perk registries, their reminder tooltips and the ban/choice UI."""
from __future__ import annotations

import json
from pathlib import Path
import re


_DATA = Path(__file__).resolve().parents[1] / "data"
_CARD = re.compile(
    r'(?P<start>addWithIcon\("perk_\d+",\s*|D\["perk_\d+"\]\s*=\s*\{\s*name\s*=\s*)'
    r'"(?P<name>[^"]+)"(?P<separator>,\s*(?:desc\s*=\s*)?)'
    r'(?:D\("[^"]*",\s*"[^"]*"\)|"[^"]*"(?:\s*\.\.\s*"[^"]*")*)'
)
_LABEL = re.compile(r"""(?:"[^"\n]*"|'Charges: [^']+')""")


def translate_perks(lua: str) -> str:
    names = json.loads((_DATA / "ru_perk_names.json").read_text("utf-8"))
    descriptions = json.loads((_DATA / "ru_perks.json").read_text("utf-8"))
    labels = json.loads((_DATA / "ru_perks_ui.json").read_text("utf-8"))
    names["Mana Leak"] = "Утечка маны"  # Disabled in the draft, still in the vanilla overrides.

    def card(match: re.Match[str]) -> str:
        key = match["name"]
        if key not in names:
            return match[0]
        title = json.dumps(names[key], ensure_ascii=False)
        desc = json.dumps(descriptions[key], ensure_ascii=False)
        return match["start"] + title + match["separator"] + desc

    lua = _CARD.sub(card, lua)
    labels.update({name: names[name] for name in ("Grand Alliance", "Grand Horde", "Luxury Tax")})

    def label(match: re.Match[str]) -> str:
        text = match[0][1:-1]
        return json.dumps(labels[text], ensure_ascii=False) if text in labels else match[0]

    lua = _LABEL.sub(label, lua)

    # WC3 1.31 scales offsets with the hint font. Anchor to the button so the two never overlap.
    for button, x in (("enable", "-0.105"), ("skip", "0.105")):
        lua = lua.replace(
            f"BlzFrameSetPoint(vote.{button}Hint, FRAMEPOINT_TOP, vote.root, FRAMEPOINT_TOP, {x}, -0.121)",
            f"BlzFrameSetPoint(vote.{button}Hint, FRAMEPOINT_TOP, vote.{button}, FRAMEPOINT_BOTTOM, 0.0, -0.003)",
        )

    # BAN, enemy and single letters are also used as internal keys.
    for prefix in ("BlzFrameSetText(grid.confirm, ", "BlzFrameSetText(win.BMc, ", "local buttonText = "):
        lua = lua.replace(prefix + '"BAN"', prefix + '"БАН"')
    lua = lua.replace('GetUnitName(tgt)) or "enemy"', 'GetUnitName(tgt)) or "враг"')
    return lua.replace('.. "g"', '.. " зол."').replace('.. "w"', '.. " древ."')
