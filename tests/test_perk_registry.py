import json
from pathlib import Path
import re
import sys
import unittest

from lupa.lua53 import LuaRuntime

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from downgrade_formats import WURST_C_STR_RE, decode_wurst_string
from lua_compat import build_unit_cost_table, build_unit_meta_table, patch_war3map_lua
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
    @classmethod
    def setUpClass(cls):
        path = load_paths().base_map
        if not path.is_file():
            raise unittest.SkipTest("Base map not present")
        cls.source = MPQArchive.open(path).read("war3map.lua").decode("utf-8", "replace")
        cls.original = register(cls.source)

    def test_breaching_doctrine_on_131(self):
        paths = load_paths()
        units = MPQArchive.open(paths.base_map).read("war3map.w3u")
        costs = build_unit_cost_table(paths.unit_costs_json, units)
        meta = build_unit_meta_table(paths.unit_meta_json, units)
        source = self.source.replace("\r\n", "\n")

        def section(start, stop):
            i = source.index("function NewPerks_" + start + "(")
            return source[i:source.index("function NewPerks_" + stop + "(", i)]

        scenario = "--[==[\n]==]\n--W3P\n" + section("HasPermanentMarker", "ApplyStoneGlyph")
        scenario += section("BreachingWeapon", "GlassCannonIndex")
        lua = LuaRuntime()
        lua.execute("""
            function FourCC(s) return (string.unpack(">I4", s)) end
            function GetUnitTypeId(u) return u.id end
            function IsUnitType() return false end
            function GetOwningPlayer() return 0 end
            function GetPlayerId(p) return p end
            function NewPerks_HasPerk(p, id) return id == 'perk_10' end
            function GetUnitAbilityLevel(u, id) return u[id] or 0 end
            function UnitAddAbility(u, id) u[id] = 1 return true end
            function UnitMakeAbilityPermanent() end
            function BlzUnitHideAbility() end
            UNIT_WEAPON_BF_ATTACKS_ENABLED, UNIT_WEAPON_IF_ATTACK_ATTACK_TYPE = 1, 2
            function BlzGetUnitWeaponBooleanField() return false end
            function BlzGetUnitWeaponIntegerField() return 0 end
            function BlzGetUnitAttackCooldown() return 1 end
            function BlzGetUnitBaseDamage(u, w) return u[w] end
            function BlzSetUnitBaseDamage(u, dmg, w) u[w] = dmg end
            function BlzGetUnitDiceNumber() return 1 end
            function BlzGetUnitDiceSides() return 19 end
            NewPerks_RoundPhase = 'LIVE'
            function NewPerks_RoundTimeSec() return seconds end
        """)
        lua.execute(patch_war3map_lua(scenario, costs, meta))
        run = lua.eval("""
            function(id)
                local u = {id=FourCC(id), [0]=90, [1]=90}
                seconds = 0
                NewPerks_BreachingApply(u)
                NewPerks_BreachingPulse()
                local first, second = u[0], u[1]
                seconds = 60
                NewPerks_BreachingPulse()
                return GetUnitAbilityLevel(u, FourCC('A605')), first, second, u[0], u[1]
            end
        """)
        for code, expected in {
            "n007": (1, 140, 90, 150, 90),
            "n02M": (1, 140, 90, 150, 90),
            "n02J": (1, 90, 140, 90, 150),
            "hfoo": (0, 90, 90, 90, 90),
        }.items():
            with self.subTest(unit=code):
                self.assertEqual(run(code), expected)

    def test_guide_icons_follow_the_game_perk_ids(self):
        guide = (ROOT / "docs/PERKS.md").read_text("utf-8")
        rows = re.findall(r"media/perks/(perk_\d+)\.png\) \| .*?<br>([^|]+) \|", guide)
        self.assertEqual(dict(rows), {key: name for key, name, *_ in self.original})

    def test_translation_keeps_real_draft_bindings(self):
        names = json.loads((ROOT / "data/ru_perk_names.json").read_text("utf-8"))
        descriptions = json.loads((ROOT / "data/ru_perks.json").read_text("utf-8"))
        original = self.original
        localized = register(translate_lua(self.source, "Test"))
        self.assertEqual(len(original), 76)
        self.assertEqual(len({card[0] for card in original}), 76)
        self.assertEqual({card[1] for card in original}, set(names))
        for (key, name, _, *bindings), card in zip(original, localized, strict=True):
            with self.subTest(perk=key):
                self.assertNotIn(None, bindings)
                self.assertEqual(card, (key, names[name], descriptions[name], *bindings))
