"""Unit tests for Lua 1.31.1 compat shim injection and unit cost inheritance."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import downgrade_formats as dfmt
import lua_compat as lc
import mpq_archive as ma
from project_config import import_wc3mcp_modules, load_paths


def _make_w3u_v2_custom_inheritance() -> bytes:
    w = dfmt._BinWriter()
    w.pack("i", 2)
    # 1 original override on hfoo: gold=150 (wood=0, bldt=20 inherited from json)
    w.pack("i", 1)
    w.raw(b"hfoo" + b"\x00\x00\x00\x00")
    w.pack("i", 1)
    w.raw(b"ugol")
    w.pack("ii", 0, 150)
    w.raw(b"\x00\x00\x00\x00")
    # 1 custom unit h001 from hkni: overrides wood=99, inherits gold=245, bldt=40
    w.pack("i", 1)
    w.raw(b"hkni" + b"h001")
    w.pack("i", 1)
    w.raw(b"ulum")
    w.pack("ii", 0, 99)
    w.raw(b"\x00\x00\x00\x00")
    return w.getvalue()


class LuaCompatTests(unittest.TestCase):
    def test_unit_cost_inheritance(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            jpath = Path(tmp) / "costs.json"
            jpath.write_text(
                json.dumps({"hfoo": [135, 0, 20, 1], "hkni": [245, 60, 40, 1]}),
                encoding="utf-8",
            )
            costs = lc.build_unit_cost_table(jpath, _make_w3u_v2_custom_inheritance())
            self.assertEqual(costs[lc.rawcode_to_int("hfoo")], (150, 0, 20, 1))
            self.assertEqual(costs[lc.rawcode_to_int("hkni")], (245, 60, 40, 1))
            self.assertEqual(costs[lc.rawcode_to_int("h001")], (245, 99, 40, 1))

    def test_patch_preserves_notice_and_injects_before_w3p(self) -> None:
        sample = (
            "--[==[\nLEGAL NOTICE foo.dds\n]==]\n"
            "--W3P\n"
            "local _g={}_g[_c(1,'aa')]=UnitAlive\n"
            "local p = 'war3mapImported\\\\BTNCrumblingThrones.dds'\n"
        )
        costs = {lc.rawcode_to_int("hfoo"): (135, 10, 20, 1)}
        patched = lc.patch_war3map_lua(sample, costs)

        self.assertTrue(patched.startswith("--[==[\nLEGAL NOTICE foo.dds\n]==]\n"))
        shim_pos = patched.index(lc.SHIM_BEGIN)
        w3p_pos = patched.index(lc.W3P_ANCHOR)
        g_pos = patched.index("local _g=setmetatable({},{__index=_G})")
        self.assertLess(shim_pos, w3p_pos)
        self.assertLess(w3p_pos, g_pos)
        for fn in (
            "function FourCC",
            "function UnitAlive",
            "function GetUnitGoldCost",
            "function BlzGetUnitGoldCost",
            "function GetUnitWoodCost",
            "function GetUnitBuildTime",
            "function SetPlayerAllianceStateAllyBJ",
            "function SetEnemyStartLocPrioCount",
            "function MathRound",
            "function BlzStartUnitAbilityCooldown",
            "function BlzUnitClearOrders",
            "function BlzQueuePointOrderById",
            "function BlzQueueTargetOrderById",
            "function BlzQueueImmediateOrderById",
            "function BlzGetEventIsAttack",
            "function BlzFrameSetLevel",
            "function BlzFrameSetTexture",
            "function BlzFrameGetChildrenCount",
            "function BlzFrameGetChild",
            "__CF131_UAEN",
            "__CF131_UMETA",
            "SUBANIM_TYPE_ALTERNATE_EX",
            "BoxedTextBackgroundTemplate",
        ):
            self.assertIn(fn, patched)
        self.assertIn("war3mapImported\\\\BTNCrumblingThrones.blp", patched)
        self.assertNotIn("BTNCrumblingThrones.dds", patched)

        with self.assertRaises(ValueError):
            lc.patch_war3map_lua(patched, costs)

    def test_unit_meta_table_and_cfsetup_hook(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mpath = Path(tmp) / "meta.json"
            mpath.write_text(
                json.dumps({"hkni": ["large", "normal", "normal", 1, "horse", ""]}),
                encoding="utf-8",
            )
            w = dfmt._BinWriter()
            w.pack("i", 2)
            w.pack("i", 0)
            w.pack("i", 1)
            w.raw(b"hkni" + b"h009")
            w.pack("i", 2)
            w.raw(b"umvt")
            w.pack("i", 3)
            w.cstr("fly")
            w.raw(b"\x00\x00\x00\x00")
            w.raw(b"utyp")
            w.pack("i", 3)
            w.cstr("mechanical,ward")
            w.raw(b"\x00\x00\x00\x00")

            meta = lc.build_unit_meta_table(mpath, w.getvalue())
            packed_base = meta[lc.rawcode_to_int("hkni")]
            self.assertEqual(packed_base & 7, 2)  # large -> 2
            self.assertEqual((packed_base >> 3) & 7, 1)  # normal -> ATTACK_TYPE_MELEE=1
            self.assertNotEqual(packed_base & 128, 0)  # melee
            self.assertEqual(packed_base & 64, 0)  # not flying

            packed_custom = meta[lc.rawcode_to_int("h009")]
            self.assertNotEqual(packed_custom & 64, 0)  # fly
            self.assertNotEqual(packed_custom & 256, 0)  # mechanical

            sample = "--[==[\nNOTICE\n]==]\n--W3P\nlocal _g={}\n"
            patched = lc.patch_war3map_lua(sample, {lc.rawcode_to_int("hkni"): (245, 60, 40, 1)}, unit_meta=meta)
            self.assertIn("CFBuilding_CFBuilding_setup", patched)
            self.assertIn("__CF131_IN_CFSETUP", patched)

    def test_warmup_solo_tail_hook_injection_and_recursion_guard(self) -> None:
        sample = "--[==[\nNOTICE\n]==]\n--W3P\nlocal _g={}\nfunction main() end\n"
        costs = {lc.rawcode_to_int("hkni"): (245, 60, 40, 1)}
        patched_no_meta = lc.patch_war3map_lua(sample, costs)
        patched_with_meta = lc.patch_war3map_lua(sample, costs, unit_meta={lc.rawcode_to_int("hkni"): 1})

        for patched in (patched_no_meta, patched_with_meta):
            self.assertIn("-- BEGIN WC3 1.31.1 SOLO & LOBBY-BOT WARMUP GUARD HOOK", patched)
            self.assertIn("__CF131_MAIN_WARMUP_WRAPPED", patched)
            self.assertIn("__cf131_installWarmupHooks()", patched)
            self.assertIn("DraftController_DraftController_areAllPlayingReady", patched)
            self.assertIn("DraftController_DraftController_autoPickAiAndAway", patched)
            # Runs post-main() so Wurst Bn/Lm vtables are already populated
            self.assertLess(patched.index("function main()"), patched.index("__CF131_MAIN_WARMUP_WRAPPED"))
            # Excludes NewPerks_WarmupTimeoutWrapper when resolving rawCn and delegates to rawCn
            self.assertIn("NewPerks_WarmupTimeoutOrig ~= NewPerks_WarmupTimeoutWrapper", patched)
            self.assertIn("Cn ~= NewPerks_WarmupTimeoutWrapper", patched)
            self.assertIn("Bn.FDf ~= NewPerks_WarmupTimeoutWrapper", patched)
            self.assertIn("return rawCn(self, cb)", patched)
            self.assertNotIn("return origCn(self, cb)", patched)
            # Updates NewPerks_WarmupTimeoutOrig instead of overwriting _h[cnKey] when NewPerks wrapper is active
            self.assertIn(
                'if type(NewPerks_WarmupTimeoutWrapper) == "function" and _h[cnKey] == NewPerks_WarmupTimeoutWrapper then\n'
                '            NewPerks_WarmupTimeoutOrig = wrappedCn\n'
                '        else\n'
                '            _h[cnKey] = wrappedCn\n'
                '        end',
                patched,
            )
            # Patches both Bn and Lm vtables
            self.assertIn("__CF131_BN_PATCHED = bnCount", patched)
            self.assertIn("__CF131_LM_PATCHED = lmCount", patched)

    def test_real_base_map_lua_and_costs(self) -> None:
        paths = load_paths()
        if not paths.base_map.is_file():
            self.skipTest("Base map not present")
        arch = ma.MPQArchive.open(paths.base_map)
        costs = lc.build_unit_cost_table(paths.unit_costs_json, arch.read("war3map.w3u"))
        meta = lc.build_unit_meta_table(paths.unit_meta_json, arch.read("war3map.w3u"))
        self.assertGreater(len(costs), 1000)
        self.assertGreater(len(meta), 1000)

        orig_lua = arch.read("war3map.lua").decode("utf-8", "replace")
        patched = lc.patch_war3map_lua(orig_lua, costs, unit_meta=meta)
        notice = "\n".join(orig_lua.replace("\r\n", "\n").splitlines()[:76])
        self.assertTrue(patched.startswith(notice))
        self.assertLess(patched.index(lc.SHIM_BEGIN), patched.index("local _g=setmetatable({},{__index=_G})"))

        # Check syntax via wc3mcp luacheck if available
        import_wc3mcp_modules()
        from wc3mcp.script import luacheck
        if hasattr(luacheck, "check_lua"):
            errs = luacheck.check_lua(patched)
            self.assertEqual(errs, [])


if __name__ == "__main__":
    unittest.main()
