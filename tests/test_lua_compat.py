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


ORDER_NATIVES = """
local pending = {}
function CreateTimer() return {} end
function TimerStart(_, _, periodic, callback)
    if periodic then advance = callback else pending[#pending + 1] = callback end
end
function runScheduled()
    local batch = pending
    pending = {}
    for _, callback in ipairs(batch) do callback() end
end
function IssuePointOrderById(unit, order, x)
    unit.order, unit.x = order, x
    if unit.onOrder then unit.onOrder(order) end
    return true
end
function GetUnitTypeId(unit) return 1 end
function IsUnitType(unit, kind) return false end
function GetUnitCurrentOrder(unit) return unit.order or 0 end
function GetUnitX(unit) return unit.x end
function GetUnitY(unit) return 0 end
"""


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
    def test_preload_finishes_before_the_first_playable_tick(self) -> None:
        try:
            from lupa.lua53 import LuaRuntime
        except ImportError:
            self.skipTest("Install lupa to run the compatibility shim in Lua 5.3")
        source = """--[==[
NOTICE
]==]
--W3P
events = {}
function main() table.insert(events, "main") end
function init_perks()
    if CreateUnit ~= nil and Player ~= nil then
        TimerStart(CreateTimer(), 0.0, false, function()
            local et = GetExpiredTimer(); if et ~= nil then pcall(DestroyTimer, et) end
            local dummy = CreateUnit(
                Player(PLAYER_NEUTRAL_PASSIVE),
                FourCC('hpea'), -12000.0, -12000.0, 0.0)
            if dummy == nil then return end
            for _, id in ipairs({"A510", "A105"}) do
                pcall(UnitAddAbility, dummy, FourCC(id))
                pcall(UnitRemoveAbility, dummy, FourCC(id))
            end
            pcall(RemoveUnit, dummy)
        end)
    end
    table.insert(events, "perks")
end
"""
        lua = LuaRuntime()
        lua.execute("""
            function FourCC(id) return id end
            function Player(id) return id end
            function CreateUnit() return {} end
            function UnitAddAbility(u, id) table.insert(events, "+" .. id) end
            function UnitRemoveAbility(u, id) table.insert(events, "-" .. id) end
            function RemoveUnit() table.insert(events, "removed") end
        """)
        lua.execute(lc.patch_war3map_lua(source, {}))
        lua.execute("main()")
        self.assertEqual(lua.eval('table.concat(events, ",")'), "main,+A510,-A510,+A105,-A105,removed")
        lua.execute("init_perks()")
        self.assertEqual(lua.eval('table.concat(events, ",")'), "main,+A510,-A510,+A105,-A105,removed,perks")

    def run_lua_shim(self, natives: str, scenario: str) -> None:
        try:
            from lupa.lua53 import LuaRuntime
        except ImportError:
            self.skipTest("Install lupa to run the compatibility shim in Lua 5.3")

        lua = LuaRuntime()
        lua.execute(natives)
        lua.execute(lc.render_compat_shim({}))
        lua.execute(scenario)

    def test_deferred_frame_sort_drains_every_parent(self) -> None:
        self.run_lua_shim(
            """
            timers, sorted = {}, {}
            function CreateTimer() return {} end
            function TimerStart(_, _, _, callback) timers[#timers + 1] = callback end
            function BlzCreateFrame(name) return {name = name} end
            function BlzFrameSetParent(child, parent)
                sorted[parent.name] = (sorted[parent.name] or "") .. child.name
            end
            """,
            """
            local root = BlzCreateFrame("root")
            for _, name in ipairs({"first", "second"}) do
                local parent = BlzCreateFrame(name, root)
                local high = BlzCreateFrame("H", parent)
                BlzCreateFrame("L", parent)
                BlzFrameSetLevel(high, 1)
            end
            assert(#timers == 1)
            timers[1]()
            assert(sorted.first == "HL" and sorted.second == "HL",
                "every dirty parent must be sorted by the deferred callback")
            """,
        )

    def test_order_timer_keeps_units_enqueued_by_native_order_events(self) -> None:
        self.run_lua_shim(
            ORDER_NATIVES,
            """
            local first, second = {}, {}
            first.onOrder = function(order)
                if order ~= 2 then return end
                BlzQueuePointOrderById(second, 4, 200, 0)
                BlzQueuePointOrderById(second, 3, 100, 0)
            end
            BlzQueuePointOrderById(first, 2, 200, 0)
            BlzQueuePointOrderById(first, 1, 100, 0)
            runScheduled()
            assert(first.order == 1)
            advance()
            runScheduled()
            assert(second.order == 3)
            advance()
            assert(second.order == 4, "units enqueued by an order event must stay in the timer")
            """,
        )

    def test_cleared_and_requeued_unit_advances_one_waypoint_per_tick(self) -> None:
        self.run_lua_shim(
            ORDER_NATIVES,
            """
            local unit = {}
            BlzQueuePointOrderById(unit, 100, 100, 0)
            BlzUnitClearOrders(unit, true)
            BlzQueuePointOrderById(unit, 3, 300, 0)
            BlzQueuePointOrderById(unit, 2, 200, 0)
            BlzQueuePointOrderById(unit, 1, 100, 0)
            runScheduled()
            assert(unit.order == 1)
            advance()
            assert(unit.order == 2, "one unit must be advanced only once per timer tick")
            advance()
            assert(unit.order == 3)
            """,
        )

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
        if hasattr(luacheck, "check"):
            errs = luacheck.check(patched)
            self.assertEqual(errs, [])
        elif hasattr(luacheck, "check_lua"):
            errs = luacheck.check_lua(patched)
            self.assertEqual(errs, [])

    def test_minimap_image_and_console_backdrop_hooks(self) -> None:
        shim = lc.render_compat_shim({lc.rawcode_to_int("hfoo"): (135, 0, 20, 1)})
        self.assertIn("local function __cf131_ddsToBlp(path)", shim)
        self.assertIn('if not string.find(leaf, ".", 1, true) then', shim)
        self.assertIn('return path .. ".blp"', shim)
        self.assertIn("__CF131_MINIMAP_HOOKED", shim)
        self.assertIn("function BlzChangeMinimapTerrainTex(texFile)", shim)
        self.assertIn("__cf131_origChangeMinimap(__cf131_ddsToBlp(texFile))", shim)
        self.assertIn("__CF131_IMAGE_HOOKED", shim)
        self.assertIn("function CreateImage(file, ...)", shim)
        self.assertIn("__cf131_origCreateImage(__cf131_ddsToBlp(file), ...)", shim)
        self.assertIn("local function __cf131_getConsoleBackdrop()", shim)
        self.assertIn('"__cf131_ConsoleUIBackdrop"', shim)
        self.assertIn("BlzFrameSetVisible(box, false)", shim)
        self.assertIn("TimerStart(tm, 0.0, false,", shim)
        self.assertIn('if not __cf131_validFrame(fh) and name == "ConsoleUIBackdrop" then', shim)
        self.assertIn("BlzGetOriginFrame(ORIGIN_FRAME_GAME_UI, 0)", shim)
        self.assertIn('__cf131_origGetFrameByName("ConsoleUI", 0)', shim)
        self.assertIn('elseif name == "HumanBoardBackdrop" then\n                return nil', shim)
        self.assertNotIn('"BACKDROP", "HumanBoardBackdrop"', shim)
        self.assertIn("BlzFrameClearAllPoints(box)", shim)
        self.assertIn("BlzFrameSetAbsPoint(box, FRAMEPOINT_TOPLEFT, 0.0, 0.6)", shim)
        self.assertIn("BlzFrameSetSize(box, 0.0, 0.0)", shim)
        self.assertIn("BlzFrameSetEnable(box, false)", shim)
        self.assertIn("owner = __cf131_resolveOwner(owner)", shim)
        self.assertIn("parent = __cf131_resolveOwner(parent)", shim)

    def test_order_queue_and_zorder_manager_shim(self) -> None:
        shim = lc.render_compat_shim({lc.rawcode_to_int("hfoo"): (135, 0, 20, 1)})
        # BlzUnitClearOrders(u, onlyQueued) guards against onlyQueued and reentry before issuing 851972
        self.assertIn("__cf131_orderQueues", shim)
        self.assertIn("__cf131_orderReentry", shim)
        self.assertIn("function BlzUnitClearOrders(u, onlyQueued)", shim)
        self.assertIn("if onlyQueued or __cf131_orderReentry > 0 then", shim)
        self.assertIn("pcall(__cf131_origIssueImm, u, 851972)", shim)
        # BlzQueue*OrderById prepends waypoints (matching Reforged orderAttack) and clears on direct orders except autocast toggles
        self.assertIn("table.insert(q, 1, entry)", shim)
        self.assertIn("TimerStart(__cf131_orderQueueTimer, 0.20, true,", shim)
        self.assertIn("(dx * dx + dy * dy) <= 96 * 96", shim)
        self.assertIn("orderId ~= 852198 and orderId ~= 852199", shim)
        # Safe Z-order manager: descending (level, seq) sort via __cf131_origSetParent, never calling native BlzFrameSetLevel
        self.assertIn("__cf131_level", shim)
        self.assertIn("__cf131_seqMap", shim)
        self.assertIn("__cf131_dirty", shim)
        self.assertIn("__cf131_noSort", shim)
        self.assertIn("__cf131_zSorts", shim)
        self.assertIn("if la ~= lb then return la > lb end", shim)
        self.assertIn("return (__cf131_seqMap[a] or 0) > (__cf131_seqMap[b] or 0)", shim)
        self.assertIn("__cf131_origSetParent(c, p)", shim)
        self.assertNotIn("__cf131_origSetLevel", shim)
        self.assertIn('"MultiboardListContainer"', shim)

    def test_fill_hook_in_warmup_tail(self) -> None:
        sample = "--[==[\nNOTICE\n]==]\n--W3P\nlocal _g={}\nfunction main() end\n"
        patched = lc.patch_war3map_lua(sample, {lc.rawcode_to_int("hfoo"): (135, 0, 20, 1)})
        self.assertIn("__CF131_FILL_HOOKED", patched)
        self.assertIn("pcall(SetPlayerController, p, MAP_CONTROL_COMPUTER)", patched)
        self.assertIn('DraftController_DraftController_addPlayer', patched)

    def test_lobby_bots_do_not_block_warmup_or_reenter_the_fill_pool(self) -> None:
        from lupa.lua53 import LuaRuntime

        path = load_paths().base_map
        if not path.is_file():
            self.skipTest("Base map not present")
        source = ma.MPQArchive.open(path).read("war3map.lua").decode("utf-8", "replace")
        patched = lc.patch_war3map_lua(source, {})
        lua = LuaRuntime()
        lua.execute("""
            MAP_CONTROL_USER, MAP_CONTROL_COMPUTER = 0, 1
            PLAYER_SLOT_STATE_PLAYING, PLAYER_SLOT_STATE_EMPTY = 1, 0
            M5, L5, Edb = {[0]=true, [1]=true}, {[6]=true}, {[7]=true}
            function Player(id) return id end
            function GetPlayerController(p) return (p == 1 or p == 6) and 1 or 0 end
            function GetPlayerSlotState(p) return (p == 0 or p == 6) and 1 or 0 end
            function IsPlayerInForce(p, force) return force[p] == true end
            function ForceAddPlayer(force, p) force[p] = true end
            NewPerks_SchedulerTickCount = 0
            function NewPerks_SchedulerCall(fn) if fn then fn() end end
        """)
        start = patched.index("function NewPerks_InstallCloudchaser()")
        lua.execute(patched[start:patched.index("function NewPerks_InstallTotemTestCmd()", start)])
        start = patched.index("function NewPerks_SchedulerTick()")
        lua.execute(patched[start:patched.index("function NewPerks_InstallScheduler()", start)])
        lua.execute("NewPerks_SchedulerTick(); NewPerks_SchedulerTick()")
        self.assertEqual(set(lua.globals().Edb.keys()), {7})

        start = patched.index("function NewPerks_BanBuildActive(controller)")
        lua.execute(patched[start:patched.index("function NewPerks_BanShuffleDeck", start)])
        lua.execute("_h = {DraftController_DraftController_getStateFor = function() return {} end}")
        self.assertEqual(list(lua.eval("NewPerks_BanBuildActive({})").values()), [0])

        decoder = patched[patched.index("--W3P"):patched.index("local _g=setmetatable")]
        start = patched.index("function bh(VXb)")
        callback = patched[start:patched.index(" function ch:sYb()", start)]
        lua.execute(decoder + "local _h, _g = {}, _G\n" + callback + """
            _h.CallbackSingle_doAfter_CheckForCpuSlots_call_doAfter_CheckForCpuSlots()
        """)

    def test_ui_layout_tail_hook_injection(self) -> None:
        sample = (
            "--[==[\nNOTICE\n]==]\n--W3P\nlocal _g={}\n"
            "function NewPerks_DraftReflow(screen, threeMode) end\n"
            "function NewPerks_BanHudCreate() return true end\n"
        )
        costs = {lc.rawcode_to_int("hfoo"): (135, 0, 20, 1)}
        patched = lc.patch_war3map_lua(sample, costs)
        self.assertIn("-- BEGIN WC3 1.31.1 UI LAYOUT 4:3 CLAMP HOOK", patched)
        self.assertIn("__CF131_REFLOW_HOOKED", patched)
        self.assertIn("BlzFrameSetAbsPoint(base, FRAMEPOINT_TOP, 0.400, 0.440)", patched)
        self.assertIn("BlzFrameSetSize(chatBox, 0.185, 0.135)", patched)
        self.assertIn("__CF131_BANHUD_HOOKED", patched)
        self.assertIn("BlzFrameSetAbsPoint(hud.label, FRAMEPOINT_RIGHT, 0.281, 0.548)", patched)
        self.assertIn("local startX = 0.286", patched)


if __name__ == "__main__":
    unittest.main()
