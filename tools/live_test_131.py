"""Automated live runtime test + screenshots of CastleFight_Perks_131 in WC3 1.31.1."""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mpq_archive as ma
from project_config import find_built_map, load_paths

_PATHS = load_paths()
TEST_MAP = _PATHS.build_dir / "_live_cfperks_test.w3x"
JASS_LOGS = _PATHS.wc3_maps_dir.parent.parent / "Logs"
WC3_SHOTS = _PATHS.wc3_maps_dir.parent.parent / "Screenshots"
WC3_EXE = _PATHS.wc3_exe
WC3_DIR = WC3_EXE.parent.parent
CMD_DATA = _PATHS.wc3_custom_data
RESULT_FILE = CMD_DATA / "result.txt"
SHOT_DIR = _PATHS.build_dir / "screenshots"
PHASE_MARKERS = [
    "phase_main_start.txt",
    "phase_main_done.txt",
    "phase_t0.txt",
    "phase_t2.txt",
]
SHOT_MARKERS = [
    ("shot_early.txt", "cf_early.png"),
    ("shot_perks.txt", "cf_perks.png"),
    ("shot_mid.txt", "cf_mid.png"),
]
_ART_ENV = os.environ.get("CFPERKS_ARTIFACT_DIR")
ARTIFACT_DIR: Path | None = Path(_ART_ENV) if _ART_ENV else None


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


class _POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


def _capture_printwindow(hwnd: int, w: int, h: int):
    from PIL import Image

    class _BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD),
            ("biWidth", wintypes.LONG),
            ("biHeight", wintypes.LONG),
            ("biPlanes", wintypes.WORD),
            ("biBitCount", wintypes.WORD),
            ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD),
            ("biXPelsPerMeter", wintypes.LONG),
            ("biYPelsPerMeter", wintypes.LONG),
            ("biClrUsed", wintypes.DWORD),
            ("biClrImportant", wintypes.DWORD),
        ]

    u32 = ctypes.WinDLL("user32", use_last_error=True)
    g32 = ctypes.WinDLL("gdi32", use_last_error=True)
    hdc_win = u32.GetDC(hwnd)
    hdc_mem = g32.CreateCompatibleDC(hdc_win)
    bmi = _BITMAPINFOHEADER()
    bmi.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
    bmi.biWidth = w
    bmi.biHeight = -h
    bmi.biPlanes = 1
    bmi.biBitCount = 32
    bmi.biCompression = 0  # BI_RGB
    bits = ctypes.c_void_p()
    hbmp = g32.CreateDIBSection(hdc_mem, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
    old = g32.SelectObject(hdc_mem, hbmp)
    try:
        # PW_RENDERFULLCONTENT = 2, PW_CLIENTONLY = 1 -> 3
        ok = u32.PrintWindow(hwnd, hdc_mem, 3) or u32.PrintWindow(hwnd, hdc_mem, 2)
        if not ok or not bits.value:
            return None
        buf = ctypes.string_at(bits.value, w * h * 4)
        return Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).convert("RGB")
    finally:
        g32.SelectObject(hdc_mem, old)
        g32.DeleteObject(hbmp)
        g32.DeleteDC(hdc_mem)
        u32.ReleaseDC(hwnd, hdc_win)


def _capture_wc3_prtscn(hwnd: int, out_png: Path) -> str | None:
    from PIL import Image

    u32 = ctypes.WinDLL("user32", use_last_error=True)
    before = set(WC3_SHOTS.glob("WC3ScrnShot_*.*")) if WC3_SHOTS.is_dir() else set()
    u32.PostMessageW(hwnd, 0x0100, 0x2C, 1)
    u32.PostMessageW(hwnd, 0x0101, 0x2C, 1 | 0xC0000000)
    for _ in range(16):
        time.sleep(0.15)
        if not WC3_SHOTS.is_dir():
            continue
        after = set(WC3_SHOTS.glob("WC3ScrnShot_*.*"))
        new_files = sorted(after - before, key=lambda p: p.stat().st_mtime, reverse=True)
        if new_files and new_files[0].stat().st_size > 0:
            src = new_files[0]
            img = Image.open(src).convert("RGB")
            out_png.parent.mkdir(parents=True, exist_ok=True)
            img.save(out_png, "PNG")
            src.unlink(missing_ok=True)
            return f"WC3PrtScn({img.width}x{img.height})"
    return None


def capture_wc3_window(out_png: Path) -> str:
    from PIL import ImageGrab

    u32 = ctypes.WinDLL("user32", use_last_error=True)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    u32.SetProcessDPIAware()

    hwnd = u32.FindWindowW(None, "Warcraft III")
    if not hwnd:
        return "no_hwnd"

    prev_fg = u32.GetForegroundWindow()
    ours = k32.GetCurrentThreadId()
    theirs = u32.GetWindowThreadProcessId(prev_fg, None) if prev_fg else 0
    attached = bool(theirs and theirs != ours and u32.AttachThreadInput(ours, theirs, True))
    try:
        u32.ShowWindow(hwnd, 9)
        u32.BringWindowToTop(hwnd)
        u32.SetForegroundWindow(hwnd)
    finally:
        if attached:
            u32.AttachThreadInput(ours, theirs, False)

    time.sleep(0.4)

    rc = _RECT()
    u32.GetClientRect(hwnd, ctypes.byref(rc))
    w, h = rc.right - rc.left, rc.bottom - rc.top
    if w <= 0 or h <= 0:
        return "zero_client_rect"
    pt = _POINT(0, 0)
    u32.ClientToScreen(hwnd, ctypes.byref(pt))

    img = None
    how = ""
    try:
        img = ImageGrab.grab(bbox=(pt.x, pt.y, pt.x + w, pt.y + h), all_screens=True)
        how = f"ImageGrab({w}x{h})"
    except OSError:
        img = _capture_printwindow(hwnd, w, h)
        if img is not None:
            how = f"PrintWindow({w}x{h})"

    if prev_fg and prev_fg != hwnd and u32.IsWindow(prev_fg):
        u32.SetForegroundWindow(prev_fg)

    if img is not None:
        extrema = img.getextrema()
        if extrema not in (((0, 0),) * 3, ((255, 255),) * 3):
            out_png.parent.mkdir(parents=True, exist_ok=True)
            img.save(out_png, "PNG")
            return how

    prtscn_how = _capture_wc3_prtscn(hwnd, out_png)
    if prtscn_how:
        return prtscn_how
    return "blank_or_grab_failed"


PRE_W3P_PROBE_LUA = r"""
-- BEGIN PRE-W3P LIVE 1.31.1 PROBE HOOKS
do
    local __probe = {
        errors = {},
        toc_results = {},
        tpl_stats = {},
        toc_calls = {},
        getframe_stats = {},
        debug_msgs = {},
        chat_msgs = {},
        sample_frames = {},
        tagged_frames = {},
        cu_count_main = 0,
        cu_post = 0,
        in_main = false,
        main_ok = false,
        main_err = "",
        frame_boxed_ok = false,
    }
    __CF_LIVE_PROBE = __probe

    function __probe.record_err(where, err)
        if #__probe.errors < 30 then
            __probe.errors[#__probe.errors + 1] = where .. ": " .. tostring(err)
        end
    end

    local function __tb(e)
        if debug and debug.traceback then
            return debug.traceback(tostring(e), 2)
        end
        return tostring(e)
    end

    local function __wrap_cb(where, fn)
        if type(fn) ~= "function" then return fn end
        return function(...)
            local ok, res = xpcall(fn, __tb, ...)
            if not ok then __probe.record_err(where, res) end
            return res
        end
    end

    function __probe.marker(fname)
        PreloadGenClear()
        PreloadGenStart()
        Preload("mark=" .. fname)
        PreloadGenEnd("cfperks_test\\" .. fname)
    end

    if TimerStart ~= nil then
        local __orig_TimerStart = TimerStart
        __probe.orig_TimerStart = __orig_TimerStart
        function TimerStart(whichTimer, timeout, periodic, handlerFunc)
            return __orig_TimerStart(whichTimer, timeout, periodic, __wrap_cb("Timer", handlerFunc))
        end
    end

    if TriggerAddAction ~= nil then
        local __orig_TriggerAddAction = TriggerAddAction
        function TriggerAddAction(whichTrigger, actionFunc)
            return __orig_TriggerAddAction(whichTrigger, __wrap_cb("TriggerAction", actionFunc))
        end
    end

    if TriggerAddCondition ~= nil then
        local __orig_TriggerAddCondition = TriggerAddCondition
        function TriggerAddCondition(whichTrigger, condition)
            return __orig_TriggerAddCondition(whichTrigger, condition)
        end
    end

    if Condition ~= nil then
        local __orig_Condition = Condition
        function Condition(func)
            return __orig_Condition(__wrap_cb("Condition", func))
        end
    end

    if Filter ~= nil then
        local __orig_Filter = Filter
        function Filter(func)
            return __orig_Filter(__wrap_cb("Filter", func))
        end
    end

    if ForGroup ~= nil then
        local __orig_ForGroup = ForGroup
        function ForGroup(whichGroup, callback)
            return __orig_ForGroup(whichGroup, __wrap_cb("ForGroup", callback))
        end
    end

    if ForForce ~= nil then
        local __orig_ForForce = ForForce
        function ForForce(whichForce, callback)
            return __orig_ForForce(whichForce, __wrap_cb("ForForce", callback))
        end
    end

    if BlzLoadTOCFile ~= nil then
        local __orig_BlzLoadTOCFile = BlzLoadTOCFile
        function BlzLoadTOCFile(tocFile)
            local ok, res = pcall(__orig_BlzLoadTOCFile, tocFile)
            local val = ok and res or false
            __probe.toc_results[tostring(tocFile)] = val
            __probe.toc_calls[#__probe.toc_calls + 1] = tostring(tocFile) .. "=" .. tostring(val)
            if not ok then __probe.record_err("BlzLoadTOCFile", res) end
            return val
        end
    end

    if BlzCreateFrame ~= nil then
        local __orig_BlzCreateFrame = BlzCreateFrame
        function BlzCreateFrame(name, owner, priority, createContext)
            local fh = __orig_BlzCreateFrame(name, owner, priority, createContext)
            local key = tostring(name)
            local st = __probe.tpl_stats[key]
            if st == nil then
                st = {ok = 0, nil_cnt = 0}
                __probe.tpl_stats[key] = st
            end
            local valid = fh ~= nil and (GetHandleId == nil or GetHandleId(fh) ~= 0)
            if valid then
                st.ok = st.ok + 1
                if #__probe.sample_frames < 150 and (key == "BoxedTextBackgroundTemplate" or key == "HeroPickMenuBackdrop") then
                    __probe.sample_frames[#__probe.sample_frames + 1] = {
                        tpl = key,
                        fh = fh,
                        owner = owner,
                    }
                end
            else
                st.nil_cnt = st.nil_cnt + 1
            end
            return fh
        end
    end

    if BlzFrameSetText ~= nil then
        local __orig_BlzFrameSetText = BlzFrameSetText
        function BlzFrameSetText(frame, text)
            local s = tostring(text or "")
            if s == "I'm ready" and __probe.ready_btn == nil then
                __probe.ready_btn = frame
            elseif s == "Custom Mode" and __probe.custom_btn == nil then
                __probe.custom_btn = frame
            elseif s == "Pick" and __probe.pick_btn == nil then
                __probe.pick_btn = frame
            end
            if s ~= "" and #__probe.tagged_frames < 50 then
                if string.find(s, "Single Player", 1, true)
                    or string.find(s, "Custom Mode", 1, true)
                    or string.find(s, "Play Campaign", 1, true)
                    or string.find(s, "CHOOSE A PERK", 1, true)
                    or string.find(s, "ULTIMATE DRAFT", 1, true)
                    or string.find(s, "I'm ready", 1, true)
                    or string.find(s, "Pack A", 1, true)
                    or s == "Pick"
                    or s == "Reroll"
                then
                    __probe.tagged_frames[#__probe.tagged_frames + 1] = {fh = frame, tag = s}
                end
            end
            return __orig_BlzFrameSetText(frame, text)
        end
    end

    if CreateUnit ~= nil then
        local __orig_CreateUnit = CreateUnit
        function CreateUnit(...)
            local res = __orig_CreateUnit(...)
            if type(res) ~= "table" then
                if __probe.in_main then
                    __probe.cu_count_main = __probe.cu_count_main + 1
                else
                    __probe.cu_post = __probe.cu_post + 1
                end
            end
            return res
        end
    end

    if BlzGetFrameByName ~= nil then
        local __orig_BlzGetFrameByName = BlzGetFrameByName
        function BlzGetFrameByName(name, createContext)
            local fh = __orig_BlzGetFrameByName(name, createContext)
            local key = tostring(name)
            local st = __probe.getframe_stats[key]
            if st == nil then
                st = {ok = 0, nil_cnt = 0}
                __probe.getframe_stats[key] = st
            end
            if fh ~= nil then st.ok = st.ok + 1 else st.nil_cnt = st.nil_cnt + 1 end
            return fh
        end
    end

    if DisplayTimedTextToPlayer ~= nil then
        local __orig_DTTTP = DisplayTimedTextToPlayer
        function DisplayTimedTextToPlayer(p, x, y, dur, msg)
            local s = tostring(msg)
            if s ~= "" and #__probe.chat_msgs < 30 then
                __probe.chat_msgs[#__probe.chat_msgs + 1] = s
            end
            if string.find(string.lower(s), "lua .* error") then
                __probe.record_err("DisplayTimedText", s)
            end
            return __orig_DTTTP(p, x, y, dur, msg)
        end
    end

    if DisplayTextToPlayer ~= nil then
        local __orig_DTTP = DisplayTextToPlayer
        function DisplayTextToPlayer(p, x, y, msg)
            local s = tostring(msg)
            if s ~= "" and #__probe.chat_msgs < 30 then
                __probe.chat_msgs[#__probe.chat_msgs + 1] = s
            end
            return __orig_DTTP(p, x, y, msg)
        end
    end
end
-- END PRE-W3P LIVE 1.31.1 PROBE HOOKS
"""


POST_PROBE_LUA = r"""
-- BEGIN POST-W3P LIVE 1.31.1 DIAGNOSTIC PROBE
do
    local __probe = __CF_LIVE_PROBE
    local __orig_main = main
    function main()
        if BJDebugMsg ~= nil then
            local __orig_BJDebugMsg = BJDebugMsg
            function BJDebugMsg(msg)
                local s = tostring(msg)
                if #__probe.debug_msgs < 30 then
                    __probe.debug_msgs[#__probe.debug_msgs + 1] = s
                end
                local low = string.lower(s)
                if string.find(low, "error") or string.find(low, "lua ") then
                    __probe.record_err("BJDebugMsg", s)
                end
                return __orig_BJDebugMsg(msg)
            end
        end
        __probe.marker("phase_main_start.txt")
        __probe.in_main = true
        local ok, err = xpcall(__orig_main, function(e)
            if debug and debug.traceback then return debug.traceback(tostring(e), 2) end
            return tostring(e)
        end)
        __probe.in_main = false
        __probe.main_ok = ok
        __probe.main_err = ok and "" or tostring(err)
        if not ok then
            __probe.record_err("main", __probe.main_err)
        end
        __probe.marker("phase_main_done.txt")

        local __ts = __probe.orig_TimerStart or TimerStart
        local t0 = CreateTimer()
        __ts(t0, 0.0, false, function()
            DestroyTimer(t0)
            __probe.marker("phase_t0.txt")
        end)

        local elapsed = 0
        local t = CreateTimer()
        __ts(t, 1.0, true, function()
            elapsed = elapsed + 1
            if elapsed == 1 then
                local ui = BlzGetOriginFrame(ORIGIN_FRAME_GAME_UI, 0)
                if ui ~= nil then
                    local okF, fh = pcall(BlzCreateFrame, "BoxedTextBackgroundTemplate", ui, 0, 999)
                    if okF and fh ~= nil then
                        __probe.frame_boxed_ok = true
                        BlzFrameSetVisible(fh, false)
                    end
                end
            elseif elapsed == 2 then
                __probe.marker("phase_t2.txt")
            elseif elapsed == 5 then
                if __probe.ready_btn ~= nil and BlzFrameClick ~= nil then
                    pcall(BlzFrameClick, __probe.ready_btn)
                    __probe.ready_clicked = true
                end
            elseif elapsed >= 10 then
                PauseTimer(t)
                DestroyTimer(t)
                local g = CreateGroup()
                GroupEnumUnitsInRect(g, bj_mapInitialPlayableArea, nil)
                local total_units = 0
                local alive_units = 0
                ForGroup(g, function()
                    total_units = total_units + 1
                    if UnitAlive(GetEnumUnit()) then
                        alive_units = alive_units + 1
                    end
                end)
                DestroyGroup(g)

                local ui = BlzGetOriginFrame(ORIGIN_FRAME_GAME_UI, 0)
                local probe_tpls = {"button", "h1", "BoxedTextBackgroundTemplate", "HeroPickMenuBackdrop", "CampaignRacePopup", "BigBnetTextArea"}
                local tpl_probe_lines = {}
                for idx, tname in ipairs(probe_tpls) do
                    local okT, fh = pcall(BlzCreateFrame, tname, ui, 0, 980 + idx)
                    local hid = (okT and fh ~= nil and GetHandleId) and GetHandleId(fh) or 0
                    if okT and fh ~= nil and hid ~= 0 then
                        local _, tw = pcall(BlzFrameGetWidth, fh)
                        local _, th = pcall(BlzFrameGetHeight, fh)
                        BlzFrameSetVisible(fh, false)
                        tpl_probe_lines[#tpl_probe_lines + 1] = string.format("tpl_%s=ok(hid=%d,w=%.3f,h=%.3f)", tname, hid, tonumber(tw) or 0, tonumber(th) or 0)
                    else
                        tpl_probe_lines[#tpl_probe_lines + 1] = "tpl_" .. tname .. "=nil(hid=" .. tostring(hid) .. ")"
                    end
                end

                local ub_info = "missing"
                if type(NewPerks_UnboundBuffFamilies) == "table" and type(NewPerks_UnboundBuffPending) == "table" then
                    local fparts = {}
                    for i = 1, #NewPerks_UnboundBuffFamilies do
                        local fk = NewPerks_UnboundBuffFamilies[i]
                        fparts[#fparts + 1] = tostring(i) .. ":" .. tostring(fk) .. "=" .. type(NewPerks_UnboundBuffPending[fk])
                    end
                    local pkeys = {}
                    for k, v in pairs(NewPerks_UnboundBuffPending) do
                        pkeys[#pkeys + 1] = tostring(k) .. ":" .. type(v)
                    end
                    ub_info = "fams={" .. table.concat(fparts, ",") .. "} pend={" .. table.concat(pkeys, ",") .. "} BUfa=" .. tostring(FourCC and FourCC("BUfa")) .. " B009=" .. tostring(FourCC and FourCC("B009"))
                else
                    ub_info = "fam=" .. type(NewPerks_UnboundBuffFamilies) .. " pend=" .. type(NewPerks_UnboundBuffPending)
                end

                local tpl_parts = {}
                for k, st in pairs(__probe.tpl_stats) do
                    tpl_parts[#tpl_parts + 1] = k .. ":" .. tostring(st.ok) .. "/" .. tostring(st.nil_cnt)
                end
                table.sort(tpl_parts)

                local gf_parts = {}
                for k, st in pairs(__probe.getframe_stats) do
                    gf_parts[#gf_parts + 1] = k .. ":" .. tostring(st.ok) .. "/" .. tostring(st.nil_cnt)
                end
                table.sort(gf_parts)

                local fourcc_nret = FourCC and select("#", FourCC("B009")) or -1
                local f1, f2 = FourCC and FourCC("B009")

                local hfoo = FourCC("hfoo")
                local hkni = FourCC("hkni")
                local hcas = FourCC("hcas")
                PreloadGenClear()
                PreloadGenStart()
                Preload("main_ok=" .. tostring(__probe.main_ok))
                Preload("main_err=" .. string.gsub(__probe.main_err, "[\r\n\"]", " "))
                Preload("err_count=" .. tostring(#__probe.errors))
                for i, e in ipairs(__probe.errors) do
                    Preload("err_" .. i .. "=" .. string.gsub(e, "[\r\n\"]", " "))
                end
                Preload("fourcc_nret=" .. tostring(fourcc_nret) .. " v1=" .. tostring(f1) .. " v2=" .. tostring(f2))
                Preload("ready_clicked=" .. tostring(__probe.ready_clicked == true))
                Preload("cu_main=" .. tostring(__probe.cu_count_main) .. " cu_post=" .. tostring(__probe.cu_post))
                Preload("toc_calls=" .. table.concat(__probe.toc_calls, ";"))
                Preload("getframe_stats=" .. table.concat(gf_parts, ";"))
                Preload("tpl_stats=" .. table.concat(tpl_parts, ";"))
                for _, tl in ipairs(tpl_probe_lines) do
                    Preload(tl)
                end
                local printed_sf = 0
                for i, sf in ipairs(__probe.sample_frames) do
                    local fh = sf.fh
                    local _, vis = pcall(BlzFrameIsVisible, fh)
                    if vis then
                        local _, w = pcall(BlzFrameGetWidth, fh)
                        local _, h = pcall(BlzFrameGetHeight, fh)
                        local _, par = pcall(BlzFrameGetParent, fh)
                        local pname = "nil"
                        if par ~= nil then
                            local okN, pn = pcall(BlzFrameGetName, par)
                            if okN then pname = tostring(pn) end
                        end
                        local nch = BlzFrameGetChildrenCount and BlzFrameGetChildrenCount(fh) or -1
                        if printed_sf < 25 then
                            printed_sf = printed_sf + 1
                            Preload(string.format("vis_box_%d=%s w=%.4f h=%.4f par=%s ch=%d",
                                i, sf.tpl, tonumber(w) or -1, tonumber(h) or -1, pname, nch))
                        end
                    end
                end
                for i, tf in ipairs(__probe.tagged_frames) do
                    local fh = tf.fh
                    local hid = (fh ~= nil and GetHandleId) and GetHandleId(fh) or 0
                    local _, vis = pcall(BlzFrameIsVisible, fh)
                    local _, w = pcall(BlzFrameGetWidth, fh)
                    local _, h = pcall(BlzFrameGetHeight, fh)
                    local _, par = pcall(BlzFrameGetParent, fh)
                    local pname = "nil"
                    if par ~= nil then
                        local okN, pn = pcall(BlzFrameGetName, par)
                        if okN then pname = tostring(pn) end
                    end
                    Preload(string.format("tag_%d=hid=%d vis=%s w=%.4f h=%.4f par=%s txt=%s",
                        i, hid, tostring(vis), tonumber(w) or -1, tonumber(h) or -1,
                        pname, string.gsub(tf.tag, "[\r\n\"]", " "):sub(1, 35)))
                end
                for i, m in ipairs(__probe.debug_msgs) do
                    Preload("dbg_" .. i .. "=" .. string.gsub(m, "[\r\n\"]", " "):sub(1, 140))
                end
                for i, m in ipairs(__probe.chat_msgs) do
                    Preload("chat_" .. i .. "=" .. string.gsub(m, "[\r\n\"]", " "):sub(1, 140))
                end
                Preload("unbound_info=" .. string.gsub(ub_info, "[\r\n\"]", " "))
                Preload("frame_boxed_ok=" .. tostring(__probe.frame_boxed_ok))
                Preload("subanim_ok=" .. tostring(SUBANIM_TYPE_ALTERNATE ~= nil))
                Preload("cost_hfoo=" .. tostring(GetUnitGoldCost(hfoo)) .. "/" .. tostring(GetUnitWoodCost(hfoo)) .. "/" .. tostring(GetUnitBuildTime(hfoo)))
                Preload("cost_hkni=" .. tostring(GetUnitGoldCost(hkni)) .. "/" .. tostring(GetUnitWoodCost(hkni)) .. "/" .. tostring(GetUnitBuildTime(hkni)))
                Preload("blz_hcas=" .. tostring(BlzGetUnitGoldCost(hcas)))
                Preload("units_total=" .. tostring(total_units) .. " units_alive=" .. tostring(alive_units))
                Preload("perks_table_ok=" .. tostring(type(NewPerks_UnitTier) == "table"))
                PreloadGenEnd("cfperks_test\\result.txt")
            end
        end)
    end
end
-- END POST-W3P LIVE 1.31.1 DIAGNOSTIC PROBE
"""


def build_probe_map() -> Path:
    built_map = find_built_map("main", paths=_PATHS)
    arch = ma.MPQArchive.open(built_map)
    lua = arch.read("war3map.lua").decode("utf-8", "replace")
    anchor = "-- END WC3 1.31.1 COMPAT SHIM"
    idx = lua.find(anchor)
    if idx != -1:
        insert_at = idx + len(anchor)
        probed_lua = lua[:insert_at] + "\n" + PRE_W3P_PROBE_LUA.strip() + lua[insert_at:]
    else:
        w3p_idx = lua.find("--W3P")
        assert w3p_idx != -1, "Missing --W3P anchor"
        probed_lua = lua[:w3p_idx] + PRE_W3P_PROBE_LUA.strip() + "\n" + lua[w3p_idx:]
    probed_lua = probed_lua + "\n" + POST_PROBE_LUA.strip() + "\n"
    rebuilt = ma.rebuild_w3x_preserving_unknowns(
        arch,
        replacements={"war3map.lua": probed_lua.encode("utf-8")},
        prefix=arch.prefix,
        sector_size=65536,
    )
    TEST_MAP.parent.mkdir(parents=True, exist_ok=True)
    TEST_MAP.write_bytes(rebuilt)
    print(f"[PREP] Probe map written: {TEST_MAP} ({TEST_MAP.stat().st_size:,} B)")
    return TEST_MAP


def _snapshot_log_sizes() -> dict[Path, int]:
    out: dict[Path, int] = {}
    for name in ("War3Log.txt", "FramedefErrors.log"):
        lp = JASS_LOGS / name
        out[lp] = lp.stat().st_size if lp.is_file() else 0
    return out


def _read_new_log_lines(before: dict[Path, int]) -> dict[str, list[str]]:
    res: dict[str, list[str]] = {}
    for lp, prev_sz in before.items():
        if not lp.is_file():
            continue
        raw = lp.read_bytes()
        tail = raw[prev_sz:] if len(raw) >= prev_sz else raw
        lines = [l.strip() for l in tail.decode("utf-8", "replace").splitlines() if l.strip()]
        if lines:
            res[lp.name] = lines
    return res


def run_live(*, take_shots: bool = False) -> tuple[list[str], list[Path], dict[str, list[str]], dict[str, float]]:
    CMD_DATA.mkdir(parents=True, exist_ok=True)
    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    for fn in PHASE_MARKERS:
        (CMD_DATA / fn).unlink(missing_ok=True)
    for fn, png_name in SHOT_MARKERS:
        (CMD_DATA / fn).unlink(missing_ok=True)
        (SHOT_DIR / png_name).unlink(missing_ok=True)
        if ARTIFACT_DIR is not None:
            (ARTIFACT_DIR / png_name).unlink(missing_ok=True)
    (SHOT_DIR / "cf_loading.png").unlink(missing_ok=True)
    RESULT_FILE.unlink(missing_ok=True)

    log_before = _snapshot_log_sizes()
    t_launch = time.monotonic()
    proc = subprocess.Popen(
        [str(WC3_EXE), "-windowmode", "windowed", "-nowfpause", "-loadfile", str(TEST_MAP)],
        cwd=str(WC3_DIR),
    )
    print(f"[RUN] Launched WC3 1.31.1 PID={proc.pid}")
    u32 = ctypes.WinDLL("user32", use_last_error=True)
    last_space = 0.0
    took_loading = False
    taken: set[str] = set()
    phase_times: dict[str, float] = {}
    saved_shots: list[Path] = []
    try:
        while time.monotonic() - t_launch < 150:
            now = time.monotonic()
            elapsed = now - t_launch
            if take_shots and not took_loading and elapsed > 2.5 and u32.FindWindowW(None, "Warcraft III"):
                took_loading = True
                lp = SHOT_DIR / "cf_loading.png"
                how = capture_wc3_window(lp)
                if lp.is_file():
                    saved_shots.append(lp)
            for pfn in PHASE_MARKERS:
                if pfn not in phase_times:
                    pmp = CMD_DATA / pfn
                    if pmp.is_file() and pmp.stat().st_size > 0:
                        phase_times[pfn] = now - t_launch
            if take_shots:
                for marker, png_name in SHOT_MARKERS:
                    mp = CMD_DATA / marker
                    if marker not in taken and mp.is_file() and mp.stat().st_size > 0:
                        taken.add(marker)
                        out_png = SHOT_DIR / png_name
                        capture_wc3_window(out_png)
                        if out_png.is_file():
                            if ARTIFACT_DIR is not None:
                                art = ARTIFACT_DIR / png_name
                                shutil.copy2(out_png, art)
                                saved_shots.append(art)
                            else:
                                saved_shots.append(out_png)
            if RESULT_FILE.is_file() and RESULT_FILE.stat().st_size > 0:
                phase_times["result.txt"] = now - t_launch
                time.sleep(0.3)
                break
            if proc.poll() is not None:
                raise RuntimeError(f"WC3 exited early with code {proc.returncode}")
            if elapsed > 4.0 and elapsed - last_space > 2.0 and "phase_t0.txt" not in phase_times:
                hwnd = u32.FindWindowW(None, "Warcraft III")
                if hwnd:
                    u32.ShowWindow(hwnd, 9)
                    u32.SetForegroundWindow(hwnd)
                    u32.PostMessageW(hwnd, 0x0100, 0x20, 1)
                    u32.PostMessageW(hwnd, 0x0101, 0x20, 1 | 0xC0000000)
                    last_space = elapsed
            time.sleep(0.05)
        else:
            raise TimeoutError("Timed out waiting 150s for cfperks_test\\result.txt")
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()

    raw = RESULT_FILE.read_text(encoding="utf-8", errors="replace")
    lines = re.findall(r'call Preload\(\s*"([^"]*)"\s*\)', raw)
    new_logs = _read_new_log_lines(log_before)
    return lines, saved_shots, new_logs, phase_times


def _format_timings(phase_times: dict[str, float]) -> dict[str, float]:
    out: dict[str, float] = {}
    t_ms = phase_times.get("phase_main_start.txt")
    t_md = phase_times.get("phase_main_done.txt")
    t_t0 = phase_times.get("phase_t0.txt")
    t_t2 = phase_times.get("phase_t2.txt")
    if t_ms is not None and t_md is not None:
        out["main_sec"] = round(t_md - t_ms, 2)
    if t_md is not None and t_t0 is not None:
        out["post_main_t0_sec"] = round(t_t0 - t_md, 2)
    if t_md is not None and t_t2 is not None:
        out["post_main_sec"] = round(t_t2 - t_md, 2)
    return out


def verify_lines(
    lines: list[str],
    new_logs: dict[str, list[str]],
    phase_times: dict[str, float],
    *,
    diag_only: bool = False,
) -> None:
    timings = _format_timings(phase_times)
    print("=== LIVE WC3 1.31.1 TIMINGS ===")
    for k, v in sorted(phase_times.items()):
        print(f"  {k}={v:.2f}s")
    for k, v in sorted(timings.items()):
        print(f"  {k}={v:.2f}s")
    print("=== LIVE WC3 1.31.1 TELEMETRY ===")
    for l in lines:
        print(" ", l)
    if new_logs:
        print("=== NEW WC3 LOG LINES ===")
        for fname, lns in new_logs.items():
            print(f"[{fname}] ({len(lns)} lines)")
            for l in lns[:30]:
                print(" ", l)

    if diag_only:
        print("[DIAG] Baseline diagnostic capture complete (assertions skipped).")
        return

    kv = dict(l.split("=", 1) for l in lines if "=" in l)
    assert kv.get("main_ok") == "true", f"main() failed: {kv.get('main_err')}"
    assert kv.get("err_count") == "0", f"Runtime Lua errors detected: {[l for l in lines if l.startswith('err_')]}"
    assert kv.get("fourcc_nret", "").startswith("1 "), f"FourCC returned multiple values: {kv.get('fourcc_nret')}"
    assert "=nil" not in kv.get("unbound_info", "=nil"), f"UnboundBuffPending nil slot: {kv.get('unbound_info')}"
    toc_calls = kv.get("toc_calls", "")
    for toc in ("TableLayout.toc=true", "campaign.toc=true", "chat.toc=true"):
        assert toc in toc_calls, f"Missing TOC load {toc!r} in {toc_calls!r}"
    for tpl in (
        "tpl_button",
        "tpl_h1",
        "tpl_BoxedTextBackgroundTemplate",
        "tpl_HeroPickMenuBackdrop",
        "tpl_CampaignRacePopup",
        "tpl_BigBnetTextArea",
    ):
        assert kv.get(tpl, "").startswith("ok("), f"Template {tpl} failed: {kv.get(tpl)}"
    assert kv.get("ready_clicked") == "true", "Warmup 'I'm ready' button click did not fire"
    assert timings.get("main_sec", 999.0) < 12.0, f"main() too slow: {timings.get('main_sec')}s"
    assert kv.get("frame_boxed_ok") == "true", "BoxedTextBackgroundTemplate returned nil"
    assert kv.get("subanim_ok") == "true", "SUBANIM_TYPE_ALTERNATE is nil"
    assert kv.get("perks_table_ok") == "true", "NewPerks_UnitTier missing"
    assert kv.get("cost_hfoo") == "0/0/20", f"Unexpected hfoo cost: {kv.get('cost_hfoo')}"
    assert kv.get("cost_hkni") == "245/60/40", f"Unexpected hkni cost: {kv.get('cost_hkni')}"
    assert kv.get("blz_hcas") == "1065", f"Unexpected hcas gold cost: {kv.get('blz_hcas')}"
    print("[PASS] Live WC3 1.31.1 telemetry assertions passed!")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Live WC3 1.31.1 runtime test")
    ap.add_argument("--diag", action="store_true", help="Print baseline telemetry without asserting")
    ap.add_argument("--screenshots", action="store_true", help="Attempt window screenshots")
    args = ap.parse_args(argv)
    try:
        build_probe_map()
        lines, shots, new_logs, phase_times = run_live(take_shots=args.screenshots)
        verify_lines(lines, new_logs, phase_times, diag_only=args.diag)
        if shots:
            print("Saved screenshots:", [str(s) for s in shots])
        return 0
    finally:
        TEST_MAP.unlink(missing_ok=True)
        for fn in PHASE_MARKERS:
            (CMD_DATA / fn).unlink(missing_ok=True)
        for fn, _ in SHOT_MARKERS:
            (CMD_DATA / fn).unlink(missing_ok=True)
        RESULT_FILE.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
