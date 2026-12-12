"""Russian names and tooltips for Castle Fight object data and the WTS table."""
from __future__ import annotations

import json
from pathlib import Path
import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from wc3mcp.formats import objmods


_TEXT_FIELDS = {
    "w3u": {b"unam", b"upro", b"utip", b"utub"},
    "w3t": {b"unam", b"utip", b"utub", b"ides"},
    "w3a": {b"anam", b"atp1", b"aub1", b"aut1", b"auu1", b"aret", b"arut"},
    "w3h": {b"fnam", b"ftip", b"fube"},
    "w3b": {b"bnam"},
    "w3d": {b"dnam"},
}
_DATA = Path(__file__).resolve().parents[1] / "data" / "ru_objects.json"
_CATALOG: dict[str, str] = json.loads(_DATA.read_text(encoding="utf-8"))
_PARTS = re.compile(r"(\|c[0-9a-f]{8}|\|r|\|n|\r\n?|\n)", re.IGNORECASE)
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_ENTRY = re.compile(r"(?ms)(^STRING \d+\r?\n\{\r?\n)(.*?)(\r?\n\})")


def _translate(text: str) -> str:
    """Keep control codes verbatim and use the map's numbers for every # slot."""
    parts = _PARTS.split(text)
    for i in range(0, len(parts), 2):
        phrase = parts[i].strip()
        template = _CATALOG.get(_NUMBER.sub("#", phrase))
        if template is not None:
            numbers = iter(_NUMBER.findall(phrase))
            translated = re.sub("#", lambda _: next(numbers), template)
            parts[i] = parts[i].replace(phrase, translated)
    return "".join(parts)


def translate_objects(om: objmods.ObjectMods, ext: str) -> None:
    from wc3mcp.formats import objmods

    fields = _TEXT_FIELDS.get(ext, ())
    for entry in om.original + om.custom:
        if ext == "w3u" and not any(m.id == b"unam" for m in entry.mods):
            tip = next((m.value for m in entry.mods if m.id == b"utip"), "")
            if isinstance(tip, str) and tip.startswith("Trains "):
                name = tip.removeprefix("Trains ").partition("(")[0].strip()
                if name in _CATALOG:
                    entry.mods.append(objmods.Mod(b"unam", objmods.STRING, _CATALOG[name]))
        for mod in entry.mods:
            if mod.id in fields and isinstance(mod.value, str):
                if mod.id == b"aub1" and entry.new_id in (b"A580", b"A581", b"AMpu"):
                    mod.value = mod.value.replace("20%", "15%")
                elif (entry.new_id, mod.id) in ((b"B78S", b"fube"), (b"AMq2", b"aub1")):
                    mod.value = mod.value.replace("for 10 seconds", "for 12 seconds")
                mod.value = _translate(mod.value)
                # Warcraft 1.31 treats ASCII commas as list separators in buff tooltips.
                if mod.id == b"ftip":
                    mod.value = re.sub(r", *", " · ", mod.value)
                elif mod.id == b"fube":
                    mod.value = mod.value.replace(",", "\u201a")


def translate_wts(raw: bytes) -> bytes:
    text = raw.decode("utf-8")
    return _ENTRY.sub(lambda m: m[1] + _translate(m[2]) + m[3], text).encode("utf-8")


def translate_skin(raw: bytes) -> bytes:
    fonts, header, strings = raw.decode("utf-8").partition("[Errors]")
    strings = re.sub(r"(?m)^(\w+=)([^\r\n]*)", lambda m: m[1] + _translate(m[2]), strings)
    return (fonts + header + strings).encode("utf-8")
