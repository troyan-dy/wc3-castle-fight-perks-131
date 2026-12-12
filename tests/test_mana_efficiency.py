"""Wellspring Keeper pays its discounted spell costs once on 1.31.1."""
import sys
import unittest
from pathlib import Path

from lupa.lua53 import LuaRuntime

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from downgrade_formats import sanitize_objmods_for_131
from lua_compat import patch_war3map_lua
from mpq_archive import MPQArchive
from project_config import import_wc3mcp_modules, load_paths


class ManaEfficiencyTests(unittest.TestCase):
    def test_only_wellspring_spells_get_the_discount(self):
        import_wc3mcp_modules()
        from wc3mcp.formats import objmods

        abilities = objmods.ObjectMods(version=2, levels=True)
        for base, code, cost in [(b"ANcl", b"A7H0", 40), (b"ANcl", b"A7H1", 40), (b"AEsh", b"A85S", 30)]:
            mana = objmods.Mod(b"amcs", 0, cost, level=1)
            abilities.custom.append(objmods.ObjectEntry(base, code, [mana]))
        discount = objmods.Mod(b"Ime1", objmods.UNREAL, 0.15, level=1, pointer=1)
        abilities.custom.append(objmods.ObjectEntry(b"AIme", b"A7ME", [discount]))

        result = sanitize_objmods_for_131(objmods.serialize(abilities), "w3a")
        costs = {
            spell.new_id: mod.value
            for spell in objmods.parse(result, levels=True).custom
            for mod in spell.mods if mod.id == b"amcs"
        }
        self.assertEqual(costs, {b"A7H0": 40, b"A7H1": 34, b"A85S": 26})

    def test_autocast_uses_the_cost_charged_by_the_engine(self):
        path = load_paths().base_map
        if not path.is_file():
            self.skipTest("Base map not present")
        source = MPQArchive.open(path).read("war3map.lua").decode("utf-8", "replace")
        patched = patch_war3map_lua(source, {})
        lua = LuaRuntime()
        lua.execute("""
            NewPerks_RC = {h7FB=1, A7ME=2, A7H1=3, A85S=4}
            function NewPerks_CovenantHealValid() return true end
            function GetUnitAbilityLevel() return 1 end
            function BlzGetUnitAbilityCooldownRemaining() return 0 end
            function BlzGetUnitAbilityManaCost(u,id) return id == NewPerks_RC.A7H1 and 34 or 26 end
            function GetUnitState(u) return u.mana end
            keeper = {typeId=NewPerks_RC.h7FB, unit={mana=25}}
        """)
        for name in ("NewPerks_WellReady", "NewPerks_WellManaCost"):
            start = patched.index("function " + name + "(")
            lua.execute(patched[start:patched.index("\nend", start) + 4])
        self.assertEqual(lua.eval("NewPerks_WellManaCost(keeper.unit,NewPerks_RC.A7H1,1)"), 34)
        self.assertFalse(lua.eval("NewPerks_WellReady(keeper)"))
        lua.execute("keeper.unit.mana=26")
        self.assertTrue(lua.eval("NewPerks_WellReady(keeper)"))
