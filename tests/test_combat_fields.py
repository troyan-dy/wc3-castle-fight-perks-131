import sys
import unittest
from pathlib import Path

from lupa.lua53 import LuaRuntime

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from lua_compat import build_unit_cost_table, build_unit_meta_table, rawcode_to_int, render_compat_shim
from project_config import import_wc3mcp_modules, load_paths


class CombatFieldsTests(unittest.TestCase):
    def setUp(self):
        import_wc3mcp_modules()
        from wc3mcp.formats import objmods

        units = objmods.ObjectMods(version=2)
        units.custom.append(objmods.ObjectEntry(b"hgyr", b"h06R", [
            objmods.Mod(b"uaen", 0, 3),
            objmods.Mod(b"ua1r", 0, 700),
        ]))
        raw = objmods.serialize(units)
        paths = load_paths()
        self.lua = LuaRuntime()
        self.lua.execute("""
            UNIT_WEAPON_BF_ATTACKS_ENABLED, UNIT_IF_ATTACKS_ENABLED = 1, 2
            UNIT_WEAPON_IF_ATTACK_ATTACK_TYPE, UNIT_WEAPON_RF_ATTACK_RANGE = 3, 4
            UNIT_WEAPON_IF_ATTACK_DAMAGE_NUMBER_OF_DICE, UNIT_WEAPON_IF_ATTACK_DAMAGE_SIDES_PER_DIE = 5, 6
            UNIT_WEAPON_RF_ATTACK_BASE_COOLDOWN, UNIT_IF_POINT_VALUE = 7, 8
            function GetUnitTypeId(u) return u.id end
            function GetUnitPointValue(u) return 112 end
            function BlzGetUnitIntegerField() return 0 end
            function BlzSetUnitIntegerField() return false end
            function BlzGetUnitWeaponBooleanField() return false end
            function BlzGetUnitWeaponIntegerField() return 0 end
            function BlzSetUnitWeaponIntegerField() return false end
            function BlzGetUnitWeaponRealField() return 0 end
            function BlzGetUnitAttackCooldown(u,w) return 1.75 end
            function BlzGetUnitDiceNumber(u,w) return u[w].dice end
            function BlzGetUnitDiceSides(u,w) return u[w].sides end
            function BlzSetUnitDiceNumber(u,n,w) u[w].dice = n end
            function BlzSetUnitDiceSides(u,n,w) u[w].sides = n end
        """)
        self.lua.execute(render_compat_shim(
            build_unit_cost_table(paths.unit_costs_json, raw),
            build_unit_meta_table(paths.unit_meta_json, raw),
        ))
        self.lua.globals().unitId = rawcode_to_int("h06R")
        self.lua.execute("u = {id=unitId, [0]={dice=1,sides=21}, [1]={dice=2,sides=9}}")

    def test_dual_attack_inherits_second_type_and_range(self):
        self.lua.execute("""
            assert(BlzGetUnitIntegerField(u, UNIT_IF_ATTACKS_ENABLED) == 3)
            assert(BlzGetUnitWeaponBooleanField(u, UNIT_WEAPON_BF_ATTACKS_ENABLED, 0))
            assert(BlzGetUnitWeaponBooleanField(u, UNIT_WEAPON_BF_ATTACKS_ENABLED, 1))
            assert(BlzGetUnitWeaponIntegerField(u, UNIT_WEAPON_IF_ATTACK_ATTACK_TYPE, 1) == 3)
            assert(BlzGetUnitWeaponRealField(u, UNIT_WEAPON_RF_ATTACK_RANGE, 0) == 700)
            assert(BlzGetUnitWeaponRealField(u, UNIT_WEAPON_RF_ATTACK_RANGE, 1) == 100)
            assert(BlzGetUnitWeaponRealField(u, UNIT_WEAPON_RF_ATTACK_BASE_COOLDOWN, 0) == 1.75)
        """)

    def test_masquerade_copies_dice_without_touching_other_attack(self):
        self.lua.execute("""
            local count, sides = UNIT_WEAPON_IF_ATTACK_DAMAGE_NUMBER_OF_DICE, UNIT_WEAPON_IF_ATTACK_DAMAGE_SIDES_PER_DIE
            BlzSetUnitWeaponIntegerField(u, count, 1, BlzGetUnitWeaponIntegerField(u, count, 0))
            BlzSetUnitWeaponIntegerField(u, sides, 1, BlzGetUnitWeaponIntegerField(u, sides, 0))
            assert(BlzGetUnitDiceNumber(u, 1) == 1 and BlzGetUnitDiceSides(u, 1) == 21)
            BlzSetUnitWeaponIntegerField(u, sides, 1, 7)
            assert(BlzGetUnitDiceSides(u, 0) == 21)
        """)

    def test_disabled_attacks_stay_inactive(self):
        self.lua.globals().unitId = rawcode_to_int("hfoo")
        self.lua.execute("""
            u.id = unitId
            assert(not BlzGetUnitWeaponBooleanField(u, UNIT_WEAPON_BF_ATTACKS_ENABLED, 1))
            assert(BlzGetUnitWeaponRealField(u, UNIT_WEAPON_RF_ATTACK_RANGE, 1) == 0)
            assert(not BlzSetUnitWeaponIntegerField(u, UNIT_WEAPON_IF_ATTACK_DAMAGE_SIDES_PER_DIE, 1, 17))
            assert(BlzGetUnitDiceSides(u, 1) == 9)
        """)

    def test_raised_unit_point_value_is_per_instance(self):
        self.lua.execute("""
            local other = {id=unitId}
            assert(BlzSetUnitIntegerField(u, UNIT_IF_POINT_VALUE, 129))
            assert(GetUnitPointValue(u) == 129 and GetUnitPointValue(other) == 112)
        """)
