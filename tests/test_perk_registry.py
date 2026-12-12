import json
from pathlib import Path
import re
import sys
import unittest

from lupa.lua53 import LuaRuntime

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from downgrade_formats import WURST_C_STR_RE, decode_wurst_string
from mpq_archive import MPQArchive
from project_config import load_paths
from ru_map import translate_lua


def register(source: str) -> list[tuple[str, str, str, int | str, str, int]]:
    lua = LuaRuntime()
    lua.execute("""
        rgb, qgb = {}, {}
        Am = {krc = function() return {} end}
        _h = {
            ArrayList_ArrayList_add = table.insert,
            LinkedList_LinkedList_add = table.insert,
            ArrayList_ArrayList_size = function(t) return #t end,
            ArrayList_ArrayList_get = function(t, i) return t[i+1] end,
            DraftPerk_DraftPerk_setReminderAbility = function(p, id) p.M_b = id end,
            DraftPerk_DraftPerk_setCleanup = function() end,
            intEnsure = function(n) return n end,
        }
        function FourCC(s) return (string.unpack(">I4", s)) end
        for i = 17, 90 do _G["NewPerk"..i] = {factory = function() return i end} end
    """)

    def decode(match: re.Match[bytes]) -> bytes:
        return json.dumps(decode_wurst_string(match).decode()).encode()

    def block(start: str, end: str) -> str:
        pos = source.index(start)
        return WURST_C_STR_RE.sub(decode, source[pos:source.index(end, pos)].encode()).decode()

    # v10.23 Wurst sets up the original cards before Lua overrides their text.
    lua.execute(block("function ZU()", "function aV()") + "\nZU()")
    lua.execute(block("Igb=_h[", "end _h["))
    vanilla = block("function hU()", "function iU()")
    for card in re.findall(r'(?:Gyg=\w+ )?\w+=\w+:\w+\(\)Hyg=.*?\(rgb,cyg\)', vanilla):
        # Record factory identities without instantiating the engine-dependent effects.
        lua.execute(re.sub(r'(?!Am:)(\b\w+:\w+)\(\)', r'"\1"', card))

    for name in ("NewPerks_OverrideVanillaDescriptions", "NewPerks_RegisterPerks"):
        pos = source.index("function " + name + "()")
        lua.execute(source[pos:source.index("\nend", pos) + 4])
        lua.globals()[name]()
    disabled = set(re.findall(r'pcall\(NewPerks_RemoveVanillaPerk, "(perk_\d+)"\)', source))
    return [
        (p.L_b, p.uGb, p.wGb, p.mrc, p.vGb, p.M_b)
        for p in lua.globals().rgb.values() if p.L_b not in disabled
    ]


class PerkRegistryTests(unittest.TestCase):
    def test_translation_keeps_real_draft_bindings(self):
        path = load_paths().base_map
        if not path.is_file():
            self.skipTest("Base map not present")
        source = MPQArchive.open(path).read("war3map.lua").decode("utf-8", "replace")
        names = json.loads((ROOT / "data/ru_perk_names.json").read_text("utf-8"))
        descriptions = json.loads((ROOT / "data/ru_perks.json").read_text("utf-8"))
        original = register(source)
        localized = register(translate_lua(source, "Test"))
        self.assertEqual(len(original), 76)
        self.assertEqual(len({card[0] for card in original}), 76)
        self.assertEqual({card[1] for card in original}, set(names))
        for (key, name, _, *bindings), card in zip(original, localized, strict=True):
            with self.subTest(perk=key):
                self.assertNotIn(None, bindings)
                self.assertEqual(card, (key, names[name], descriptions[name], *bindings))
