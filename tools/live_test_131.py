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
    "phase_send_chat.txt",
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
        pick_btns = {},
        events = {},
        cu_count_main = 0,
        cu_post = 0,
        in_main = false,
        main_ok = false,
        main_err = "",
        frame_boxed_ok = false,
        remove_player_calls = 0,
        victory_dialog_calls = 0,
        defeat_dialog_calls = 0,
        set_ctrl_calls = 0,
        sleep_enter = 0,
        sleep_return = 0,
        leave_events = 0,
        skip_clicked = false,
        picks_clicked = 0,
        chat_fallback_used = false,
        round_started_at = nil,
    }
    __CF_LIVE_PROBE = __probe

    function __probe.log_evt(tag, msg)
        if #__probe.events < 60 then
            __probe.events[#__probe.events + 1] = tag .. ": " .. tostring(msg)
        end
    end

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
            elseif s == "Pick" then
                if __probe.pick_btn == nil then
                    __probe.pick_btn = frame
                end
                local seen = false
                for _, f in ipairs(__probe.pick_btns) do
                    if f == frame then seen = true; break end
                end
                if not seen then
                    __probe.pick_btns[#__probe.pick_btns + 1] = frame
                end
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
            if s ~= "" and #__probe.chat_msgs < 60 then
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
            if s ~= "" and #__probe.chat_msgs < 60 then
                __probe.chat_msgs[#__probe.chat_msgs + 1] = s
            end
            return __orig_DTTP(p, x, y, msg)
        end
    end

    if TriggerSleepAction ~= nil then
        local __orig_TSA = TriggerSleepAction
        function TriggerSleepAction(dur)
            __probe.sleep_enter = __probe.sleep_enter + 1
            local tb = debug and debug.traceback and debug.traceback("TSA(" .. tostring(dur) .. ")", 2) or ""
            local r1, r2 = __orig_TSA(dur)
            __probe.sleep_return = __probe.sleep_return + 1
            __probe.log_evt("TSA_ret", tostring(dur) .. " " .. string.gsub(tb, "[\r\n]", " | "):sub(1, 120))
            return r1, r2
        end
    end

    if SetPlayerController ~= nil then
        local __orig_SPC = SetPlayerController
        function SetPlayerController(p, ctrl)
            __probe.set_ctrl_calls = __probe.set_ctrl_calls + 1
            local pid = (p ~= nil and GetPlayerId) and GetPlayerId(p) or -1
            __probe.log_evt("SetCtrl", "P" .. tostring(pid) .. "=" .. tostring(ctrl))
            return __orig_SPC(p, ctrl)
        end
    end

    if RemovePlayer ~= nil then
        local __orig_RP = RemovePlayer
        function RemovePlayer(p, res)
            __probe.remove_player_calls = __probe.remove_player_calls + 1
            local pid = (p ~= nil and GetPlayerId) and GetPlayerId(p) or -1
            local tb = debug and debug.traceback and debug.traceback("", 2) or ""
            __probe.log_evt("RemovePlayer", "P" .. tostring(pid) .. " res=" .. tostring(res) .. " " .. string.gsub(tb, "[\r\n]", " | "):sub(1, 140))
            return __orig_RP(p, res)
        end
    end

    if EndGame ~= nil then
        local __orig_EG = EndGame
        function EndGame(doScore)
            local tb = debug and debug.traceback and debug.traceback("", 2) or ""
            __probe.log_evt("EndGame", tostring(doScore) .. " " .. string.gsub(tb, "[\r\n]", " | "):sub(1, 140))
            return __orig_EG(doScore)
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
                if #__probe.debug_msgs < 60 then
                    __probe.debug_msgs[#__probe.debug_msgs + 1] = s
                end
                local low = string.lower(s)
                if string.find(low, "error") or string.find(low, "lua ") then
                    __probe.record_err("BJDebugMsg", s)
                end
                return __orig_BJDebugMsg(msg)
            end
        end
        if CustomVictoryDialogBJ ~= nil then
            local __orig_CV = CustomVictoryDialogBJ
            function CustomVictoryDialogBJ(p)
                __probe.victory_dialog_calls = __probe.victory_dialog_calls + 1
                local pid = (p ~= nil and GetPlayerId) and GetPlayerId(p) or -1
                __probe.log_evt("CustomVictory", "P" .. tostring(pid))
                return __orig_CV(p)
            end
        end
        if CustomDefeatDialogBJ ~= nil then
            local __orig_CD = CustomDefeatDialogBJ
            function CustomDefeatDialogBJ(p, msg)
                __probe.defeat_dialog_calls = __probe.defeat_dialog_calls + 1
                local pid = (p ~= nil and GetPlayerId) and GetPlayerId(p) or -1
                __probe.log_evt("CustomDefeat", "P" .. tostring(pid) .. " " .. tostring(msg))
                return __orig_CD(p, msg)
            end
        end
        if DisplayTimedTextFromPlayer ~= nil then
            local __orig_DTTFP = DisplayTimedTextFromPlayer
            function DisplayTimedTextFromPlayer(p, x, y, dur, msg)
                local pid = (p ~= nil and GetPlayerId) and GetPlayerId(p) or -1
                __probe.log_evt("TextFromP" .. tostring(pid), tostring(msg))
                return __orig_DTTFP(p, x, y, dur, msg)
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

        -- Register our own EVENT_PLAYER_LEAVE listener to catch engine-level leaves.
        if CreateTrigger ~= nil and TriggerRegisterPlayerEvent ~= nil and EVENT_PLAYER_LEAVE ~= nil then
            local lt = CreateTrigger()
            for pid = 0, 23 do
                TriggerRegisterPlayerEvent(lt, Player(pid), EVENT_PLAYER_LEAVE)
            end
            TriggerAddAction(lt, function()
                __probe.leave_events = __probe.leave_events + 1
                local lp = GetTriggerPlayer()
                local lpid = (lp ~= nil and GetPlayerId) and GetPlayerId(lp) or -1
                __probe.log_evt("LeaveEvt", "P" .. tostring(lpid))
            end)
        end

        local function snap_forces()
            local w = (M5 ~= nil and CountPlayersInForceBJ) and CountPlayersInForceBJ(M5) or -1
            local e = (L5 ~= nil and CountPlayersInForceBJ) and CountPlayersInForceBJ(L5) or -1
            local q = (Edb ~= nil and CountPlayersInForceBJ) and CountPlayersInForceBJ(Edb) or -1
            return string.format("blb=%s bcb=%s dcb=%s hcb=%s leb=%s W=%d E=%d Q=%d",
                tostring(blb), tostring(bcb), tostring(dcb), tostring(hcb), tostring(leb), w, e, q)
        end

        local __ts = __probe.orig_TimerStart or TimerStart
        local t0 = CreateTimer()
        __ts(t0, 0.0, false, function()
            DestroyTimer(t0)
            __probe.marker("phase_t0.txt")
        end)

        local elapsed = 0
        local last_sig = ""
        local picked_round = -1
        local t = CreateTimer()
        __ts(t, 1.0, true, function()
            elapsed = elapsed + 1
            if ((hcb or 0) >= 1 or dcb) and __probe.round_started_at == nil then
                __probe.round_started_at = elapsed
                __probe.log_evt("round_start", "t=" .. elapsed .. " " .. snap_forces())
            end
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
                __probe.log_evt("t2", snap_forces() .. " sp=" .. tostring(bj_isSinglePlayer))
            elseif elapsed == 3 then
                if __probe.custom_btn ~= nil and BlzFrameClick ~= nil then
                    pcall(BlzFrameClick, __probe.custom_btn)
                    __probe.custom_clicked = true
                    __probe.log_evt("t3", "clicked Custom Mode")
                end
                __probe.log_evt("t3_pre", snap_forces() .. " BestOfN=" .. tostring(NewPerks_BestOfN))
                __probe.marker("phase_send_chat.txt")
            elseif elapsed == 6 then
                if {{WARMUP_TIMEOUT_MODE}} then
                    if Mgb ~= nil then
                        Mgb.Wrc = 2
                        __probe.log_evt("t6_timeout_arm", "set Mgb.Wrc=2 without clicking I'm ready")
                    end
                else
                    local ecnt = (L5 ~= nil and CountPlayersInForceBJ) and CountPlayersInForceBJ(L5) or 0
                    __probe.log_evt("t6_post_chat", string.format("%s BestOfN=%s FillDone=%s Mgb=%s",
                        snap_forces(), tostring(NewPerks_BestOfN), tostring(NewPerks_FillPoolDone), tostring(Mgb ~= nil)))
                    if ecnt == 0 then
                        __probe.chat_fallback_used = true
                        if type(_h) == "table" and type(_h["ModeParser_parseMode"]) == "function" then
                            pcall(_h["ModeParser_parseMode"], "-rr2-fill1")
                        elseif type(uz) == "function" then
                            pcall(uz, Player(0), 1)
                        end
                        if Mgb ~= nil and type(_h) == "table" and type(_h["DraftController_DraftController_addPlayer"]) == "function" then
                            pcall(_h["DraftController_DraftController_addPlayer"], Mgb, Player(6), L5)
                        end
                        __probe.log_evt("t6_fallback", snap_forces())
                    end
                end
            elseif elapsed == 7 then
                if (not {{WARMUP_TIMEOUT_MODE}}) and __probe.ready_btn ~= nil and BlzFrameClick ~= nil then
                    pcall(BlzFrameClick, __probe.ready_btn)
                    __probe.ready_clicked = true
                    __probe.log_evt("t7", "clicked I'm ready | ban=" .. tostring(NewPerks_BanPhase))
                end
            elseif elapsed == 9 then
                if (not {{WARMUP_TIMEOUT_MODE}}) and NewPerks_BanPhase == "VOTE" and type(NewPerks_BanVote) == "table" and NewPerks_BanVote.skip ~= nil then
                    local sk = NewPerks_BanVote.skip
                    local _, vis = pcall(BlzFrameIsVisible, sk)
                    local _, w = pcall(BlzFrameGetWidth, sk)
                    local _, h = pcall(BlzFrameGetHeight, sk)
                    __probe.log_evt("t9_vote_skip", string.format("vis=%s w=%.3f h=%.3f", tostring(vis), tonumber(w) or -1, tonumber(h) or -1))
                    if BlzFrameClick ~= nil then
                        pcall(BlzFrameClick, sk)
                        __probe.skip_clicked = true
                    end
                end
            elseif elapsed == 10 then
                if (not {{WARMUP_TIMEOUT_MODE}}) and NewPerks_BanPhase == "VOTE" then
                    __probe.log_evt("t10_vote_stuck", "BlzFrameClick(skip) did not finalize; invoking NewPerks_BanVoteCast(0, SKIP)")
                    if type(NewPerks_BanVoteCast) == "function" then
                        pcall(NewPerks_BanVoteCast, 0, "SKIP")
                    end
                end
            end

            if (not {{WARMUP_TIMEOUT_MODE}}) and elapsed >= 11 and (hcb or 0) == 0 and Mgb ~= nil then
                local sig = string.format("nrc=%s/%s ban=%s",
                    tostring(Mgb.Nrc), tostring(Mgb.Orc), tostring(NewPerks_BanPhase))
                if sig ~= last_sig then
                    last_sig = sig
                    __probe.log_evt("t" .. elapsed .. "_draft", sig .. " prc=" .. tostring(Mgb.Prc))
                end
                local nrc = tonumber(Mgb.Nrc) or 0
                local orc = tonumber(Mgb.Orc) or 6
                local prc = tonumber(Mgb.Prc) or 20
                if nrc >= 1 and nrc <= orc and prc <= 18 and picked_round ~= nrc then
                    local clicked_any = false
                    for _, pb in ipairs(__probe.pick_btns) do
                        local _, vis = pcall(BlzFrameIsVisible, pb)
                        if vis and BlzFrameClick ~= nil then
                            pcall(BlzFrameClick, pb)
                            __probe.pick_clicked = true
                            __probe.picks_clicked = __probe.picks_clicked + 1
                            picked_round = nrc
                            clicked_any = true
                            __probe.log_evt("t" .. elapsed .. "_pick", "clicked Pick nrc=" .. tostring(nrc) .. " prc=" .. tostring(prc))
                            break
                        end
                    end
                    if not clicked_any and elapsed >= 12 then
                        __probe.log_evt("t" .. elapsed .. "_nopick", "no visible Pick button for nrc=" .. tostring(nrc) .. " cnt=" .. #__probe.pick_btns)
                    end
                end
            end

            local done = ({{WARMUP_TIMEOUT_MODE}} and elapsed >= 14)
                or ((__probe.round_started_at ~= nil) and elapsed >= __probe.round_started_at + 25)
                or elapsed >= 150
            if done then
                PauseTimer(t)
                DestroyTimer(t)
                local g = CreateGroup()
                GroupEnumUnitsInRect(g, bj_mapInitialPlayableArea, nil)
                local total_units = 0
                local alive_units = 0
                local p0_units = 0
                local p6_units = 0
                ForGroup(g, function()
                    local u = GetEnumUnit()
                    total_units = total_units + 1
                    if UnitAlive(u) then
                        alive_units = alive_units + 1
                        local ow = GetOwningPlayer(u)
                        local op = ow and GetPlayerId(ow) or -1
                        if op == 0 then p0_units = p0_units + 1
                        elseif op == 6 then p6_units = p6_units + 1 end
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
                local check_syms = {
                    "BlzBitAnd", "BlzBitOr", "BlzChangeMinimapTerrainTex", "BlzConvertColor",
                    "BlzCreateFrame", "BlzCreateFrameByType", "BlzCreateSimpleFrame",
                    "BlzDisplayChatMessage", "BlzEndUnitAbilityCooldown", "BlzForceHasPlayer",
                    "BlzFrameAddText", "BlzFrameClearAllPoints", "BlzFrameGetChild",
                    "BlzFrameGetChildrenCount", "BlzFrameGetEnable", "BlzFrameGetHeight",
                    "BlzFrameGetText", "BlzFrameGetWidth", "BlzFrameIsVisible",
                    "BlzFrameSetAbsPoint", "BlzFrameSetAllPoints", "BlzFrameSetAlpha",
                    "BlzFrameSetEnable", "BlzFrameSetFocus", "BlzFrameSetLevel",
                    "BlzFrameSetParent", "BlzFrameSetPoint", "BlzFrameSetScale",
                    "BlzFrameSetSize", "BlzFrameSetText", "BlzFrameSetTextAlignment",
                    "BlzFrameSetTextColor", "BlzFrameSetTexture", "BlzFrameSetTooltip",
                    "BlzFrameSetValue", "BlzFrameSetVertexColor", "BlzFrameSetVisible",
                    "BlzGetAbilityExtendedTooltip", "BlzGetAbilityIcon",
                    "BlzGetAbilityRealLevelField", "BlzGetAbilityTooltip",
                    "BlzGetEventAttackType", "BlzGetEventDamageTarget", "BlzGetEventDamageType",
                    "BlzGetEventIsAttack", "BlzGetEventWeaponType", "BlzGetFrameByName",
                    "BlzGetOriginFrame", "BlzGetTriggerFrame", "BlzGetTriggerFrameEvent",
                    "BlzGetTriggerFrameValue", "BlzGetTriggerPlayerIsKeyDown",
                    "BlzGetTriggerPlayerKey", "BlzGetTriggerPlayerMetaKey",
                    "BlzGetTriggerSyncData", "BlzGetTriggerSyncPrefix", "BlzGetUnitAbility",
                    "BlzGetUnitAbilityCooldown", "BlzGetUnitAbilityCooldownRemaining",
                    "BlzGetUnitAbilityManaCost", "BlzGetUnitArmor", "BlzGetUnitAttackCooldown",
                    "BlzGetUnitBaseDamage", "BlzGetUnitCollisionSize", "BlzGetUnitDiceNumber",
                    "BlzGetUnitDiceSides", "BlzGetUnitGoldCost", "BlzGetUnitIntegerField",
                    "BlzGetUnitMaxHP", "BlzGetUnitMaxMana", "BlzGetUnitRealField",
                    "BlzGetUnitWeaponBooleanField", "BlzGetUnitWeaponIntegerField",
                    "BlzGetUnitWeaponRealField", "BlzGetUnitWeaponStringField", "BlzGetUnitZ",
                    "BlzGroupAddGroupFast", "BlzGroupGetSize", "BlzGroupRemoveGroupFast",
                    "BlzGroupUnitAt", "BlzHideOriginFrames", "BlzIsUnitInvulnerable",
                    "BlzLoadTOCFile", "BlzPauseUnitEx", "BlzPlaySpecialEffect",
                    "BlzQueueImmediateOrderById", "BlzQueuePointOrderById",
                    "BlzQueueTargetOrderById", "BlzSendSyncData",
                    "BlzSetAbilityExtendedTooltip", "BlzSetAbilityIcon", "BlzSetAbilityPosX",
                    "BlzSetAbilityPosY", "BlzSetAbilityRealLevelField", "BlzSetAbilityTooltip",
                    "BlzSetEventAttackType", "BlzSetEventDamage", "BlzSetEventDamageType",
                    "BlzSetEventWeaponType", "BlzSetItemExtendedTooltip",
                    "BlzSetSpecialEffectAlpha", "BlzSetSpecialEffectColor",
                    "BlzSetSpecialEffectColorByPlayer", "BlzSetSpecialEffectOrientation",
                    "BlzSetSpecialEffectScale", "BlzSetSpecialEffectX", "BlzSetSpecialEffectY",
                    "BlzSetSpecialEffectYaw", "BlzSetSpecialEffectZ",
                    "BlzSetUnitAbilityCooldown", "BlzSetUnitArmor", "BlzSetUnitAttackCooldown",
                    "BlzSetUnitBaseDamage", "BlzSetUnitDiceNumber", "BlzSetUnitDiceSides",
                    "BlzSetUnitIntegerField", "BlzSetUnitMaxHP", "BlzSetUnitMaxMana",
                    "BlzSetUnitName", "BlzSetUnitRealField", "BlzSetUnitWeaponBooleanField",
                    "BlzSetUnitWeaponIntegerField", "BlzSetUnitWeaponRealField",
                    "BlzSetUnitWeaponStringField", "BlzSpecialEffectAddSubAnimation",
                    "BlzSpecialEffectClearSubAnimations", "BlzStartUnitAbilityCooldown",
                    "BlzTriggerRegisterFrameEvent", "BlzTriggerRegisterPlayerSyncEvent",
                    "BlzUnitClearOrders", "BlzUnitDisableAbility", "BlzUnitHideAbility",
                    "MathRound", "UnitAlive", "SetPlayerAllianceStateAllyBJ",
                }
                local missing_nats = {}
                for _, sn in ipairs(check_syms) do
                    if _G[sn] == nil then
                        missing_nats[#missing_nats + 1] = sn
                    end
                end

                local slot_parts = {}
                for pid = 0, 11 do
                    local pl = Player(pid)
                    local st = GetPlayerSlotState(pl)
                    local ct = GetPlayerController(pl)
                    local st_s = (st == PLAYER_SLOT_STATE_PLAYING and "P") or (st == PLAYER_SLOT_STATE_EMPTY and "E") or (st == PLAYER_SLOT_STATE_LEFT and "L") or "?"
                    local ct_s = (ct == MAP_CONTROL_USER and "U") or (ct == MAP_CONTROL_COMPUTER and "C") or tostring(ct)
                    local in_w = (M5 ~= nil and IsPlayerInForce(pl, M5)) and "W" or ""
                    local in_e = (L5 ~= nil and IsPlayerInForce(pl, L5)) and "E" or ""
                    local in_q = (Edb ~= nil and IsPlayerInForce(pl, Edb)) and "Q" or ""
                    slot_parts[#slot_parts + 1] = string.format("%d:%s/%s/%s%s%s", pid, st_s, ct_s, in_w, in_e, in_q)
                end

                local function fmt_u(u)
                    if u == nil then return "nil" end
                    local tid = GetUnitTypeId(u)
                    local ow = GetOwningPlayer(u)
                    local op = ow and GetPlayerId(ow) or -1
                    return string.format("tid=%d,p=%d,alive=%s,hp=%.0f", tid, op, tostring(UnitAlive(u)), tonumber(GetWidgetLife(u)) or -1)
                end
                local cw = (type(ldb) == "table") and fmt_u(ldb[0]) or "no_ldb"
                local ce = (type(ldb) == "table") and fmt_u(ldb[1]) or "no_ldb"
                local bld_parts = {}
                if type(C9) == "table" then
                    for pid = 0, 11 do
                        if C9[pid] ~= nil then
                            bld_parts[#bld_parts + 1] = "P" .. pid .. "(" .. fmt_u(C9[pid]) .. ")"
                        end
                    end
                end
                local ai_cnt = 0
                local n4_cnt = 0
                for pid = 0, 11 do
                    if type(shb) == "table" and shb[pid] ~= nil then ai_cnt = ai_cnt + 1 end
                    if type(N4) == "table" and N4[pid] then n4_cnt = n4_cnt + 1 end
                end

                for i, m in ipairs(__probe.debug_msgs) do
                    Preload("dbg_" .. i .. "=" .. string.gsub(m, "[\r\n\"]", " "):sub(1, 140))
                end
                for i, m in ipairs(__probe.chat_msgs) do
                    Preload("chat_" .. i .. "=" .. string.gsub(m, "[\r\n\"]", " "):sub(1, 140))
                end
                for i, ev in ipairs(__probe.events) do
                    Preload("evt_" .. i .. "=" .. string.gsub(ev, "[\r\n\"]", " "):sub(1, 160))
                end
                Preload("missing_natives=" .. table.concat(missing_nats, ","))
                Preload("slots=" .. table.concat(slot_parts, " "))
                Preload("round_state=" .. string.format("hcb=%s,bcb=%s,dcb=%s,leb=%s,blb=%s,tnb=%s,Deb=%s,BestOfN=%s,RoundPhase=%s,BanPhase=%s,MgbXrc=%s",
                    tostring(hcb), tostring(bcb), tostring(dcb), tostring(leb), tostring(blb), tostring(tnb), tostring(Deb), tostring(NewPerks_BestOfN), tostring(NewPerks_RoundPhase), tostring(NewPerks_BanPhase), tostring(Mgb ~= nil and Mgb.Xrc ~= nil)))
                Preload("counts=" .. string.format("W=%s,E=%s,Q=%s,ai=%d,n4=%d,p0u=%d,p6u=%d",
                    tostring(M5 and CountPlayersInForceBJ(M5)), tostring(L5 and CountPlayersInForceBJ(L5)), tostring(Edb and CountPlayersInForceBJ(Edb)), ai_cnt, n4_cnt, p0_units, p6_units))
                Preload("chat_ui=" .. string.format("fallback=%s,skip_clicked=%s,picks_clicked=%d",
                    tostring(__probe.chat_fallback_used), tostring(__probe.skip_clicked), __probe.picks_clicked))
                Preload("castle_west=" .. cw)
                Preload("castle_east=" .. ce)
                Preload("builders=" .. table.concat(bld_parts, ";"))
                Preload("guard_calls=" .. string.format("rm=%d,vic=%d,def=%d,ctrl=%d,leave=%d,slpE=%d,slpR=%d",
                    __probe.remove_player_calls, __probe.victory_dialog_calls, __probe.defeat_dialog_calls,
                    __probe.set_ctrl_calls, __probe.leave_events, __probe.sleep_enter, __probe.sleep_return))
                local ai6_diag = "nil"
                if type(shb) == "table" and shb[6] ~= nil then
                    local ex = shb[6]
                    local st = ex.Wxb and ex.Wxb.xAb or nil
                    local fsm = "other"
                    if st == nil then fsm = "nil"
                    elseif st == Ahb then fsm = "FindBuilder"
                    elseif st == kjb then fsm = "PlanNext"
                    elseif st == ijb then fsm = "FindSpot"
                    elseif st == hjb then fsm = "BuildAtTarget"
                    elseif st == Chb then fsm = "QuickBuild"
                    elseif st == jjb then fsm = "jjb"
                    elseif st == gjb then fsm = "gjb" end
                    local bic = (ex.Bic and ex.Bic.etb and ex.Bic.etb.qzb) or 0
                    local p6 = Player(6)
                    local gold = GetPlayerState(p6, PLAYER_STATE_RESOURCE_GOLD) or 0
                    local wood = GetPlayerState(p6, PLAYER_STATE_RESOURCE_LUMBER) or 0
                    local food = GetPlayerState(p6, PLAYER_STATE_RESOURCE_FOOD_CAP) or 0
                    local ord = (type(C9) == "table" and C9[6] ~= nil) and (GetUnitCurrentOrder(C9[6]) or 0) or -1
                    local e3_6 = (type(E3) == "table" and E3[6] ~= nil and _h ~= nil and type(_h["LinkedList_LinkedList_size"]) == "function")
                        and _h["LinkedList_LinkedList_size"](E3[6]) or -1
                    ai6_diag = string.format("lzb=%s,fsm=%s,bic=%d,g=%d,w=%d,f=%d,ord=%d,e3=%d",
                        tostring(ex.lzb ~= nil), fsm, tonumber(bic) or 0, gold, wood, food, ord, tonumber(e3_6) or -1)
                end
                Preload("bn_patched=" .. tostring(__CF131_BN_PATCHED) .. "/" .. tostring(__CF131_LM_PATCHED))
                Preload("ai6_diag=" .. ai6_diag)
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


def build_probe_map(*, warmup_timeout: bool = False) -> Path:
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
    post_lua = POST_PROBE_LUA.strip().replace(
        "{{WARMUP_TIMEOUT_MODE}}", "true" if warmup_timeout else "false"
    )
    probed_lua = probed_lua + "\n" + post_lua + "\n"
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


def _send_wc3_chat(u32, text: str) -> bool:
    hwnd = u32.FindWindowW(None, "Warcraft III")
    if not hwnd:
        return False
    u32.ShowWindow(hwnd, 9)
    u32.SetForegroundWindow(hwnd)
    time.sleep(0.05)
    u32.PostMessageW(hwnd, 0x0100, 0x0D, 0x001C0001)
    u32.PostMessageW(hwnd, 0x0101, 0x0D, 0xC01C0001)
    time.sleep(0.08)
    for ch in text:
        u32.PostMessageW(hwnd, 0x0102, ord(ch), 1)
        time.sleep(0.01)
    time.sleep(0.05)
    u32.PostMessageW(hwnd, 0x0100, 0x0D, 0x001C0001)
    u32.PostMessageW(hwnd, 0x0101, 0x0D, 0xC01C0001)
    return True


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
    sent_chat = False
    taken: set[str] = set()
    phase_times: dict[str, float] = {}
    saved_shots: list[Path] = []
    try:
        while time.monotonic() - t_launch < 240:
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
            if not sent_chat and "phase_send_chat.txt" in phase_times:
                sent_chat = True
                ok_chat = _send_wc3_chat(u32, "-rr2-fill1")
                print(f"[RUN] Sent real chat '-rr2-fill1': ok={ok_chat}")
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
    warmup_timeout: bool = False,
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
    assert kv.get("missing_natives", "x") == "", f"Missing natives: {kv.get('missing_natives')}"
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
    assert timings.get("main_sec", 999.0) < 12.0, f"main() too slow: {timings.get('main_sec')}s"
    assert kv.get("frame_boxed_ok") == "true", "BoxedTextBackgroundTemplate returned nil"
    assert kv.get("subanim_ok") == "true", "SUBANIM_TYPE_ALTERNATE is nil"
    assert kv.get("perks_table_ok") == "true", "NewPerks_UnitTier missing"
    assert kv.get("cost_hfoo") == "0/0/20", f"Unexpected hfoo cost: {kv.get('cost_hfoo')}"
    assert kv.get("cost_hkni") == "245/60/40", f"Unexpected hkni cost: {kv.get('cost_hkni')}"
    assert kv.get("blz_hcas") == "1065", f"Unexpected hcas gold cost: {kv.get('blz_hcas')}"

    guards = dict(part.split("=", 1) for part in kv.get("guard_calls", "").split(",") if "=" in part)
    rstate = dict(part.split("=", 1) for part in kv.get("round_state", "").split(",") if "=" in part)
    counts = dict(part.split("=", 1) for part in kv.get("counts", "").split(",") if "=" in part)
    assert guards.get("rm") == "0", f"RemovePlayer called on warmup/round: {kv.get('guard_calls')}"
    assert guards.get("vic") == "0", f"CustomVictoryDialogBJ called unexpectedly: {kv.get('guard_calls')}"
    assert guards.get("def") == "0", f"CustomDefeatDialogBJ called unexpectedly: {kv.get('guard_calls')}"
    assert guards.get("leave") == "0", f"Player leave event fired: {kv.get('guard_calls')}"
    assert rstate.get("leb") == "false", f"Match ended prematurely (leb=true): {kv.get('round_state')}"

    if warmup_timeout:
        bn_p = int(kv.get("bn_patched", "0/0").split("/")[0])
        assert bn_p > 0, f"WARMUP_SOLO_TAIL_HOOK did not patch Bn vtable: {kv.get('bn_patched')}"
        assert rstate.get("MgbXrc") == "false", f"Warmup did not stop on timeout: {kv.get('round_state')}"
        assert rstate.get("BanPhase") in ("VOTE", "BAN", "NORMAL"), (
            f"Warmup timeout did not advance to Ban/Draft: {kv.get('round_state')}"
        )
        print("[PASS] Live WC3 1.31.1 warmup-timeout solo guard assertions passed!")
        return

    assert kv.get("ready_clicked") == "true", "Warmup 'I'm ready' button click did not fire"
    assert int(rstate.get("hcb", "0")) >= 1, f"Round 1 did not start: {kv.get('round_state')}"
    assert rstate.get("dcb") == "true", f"Round 1 active flag dcb != true: {kv.get('round_state')}"
    assert "alive=true" in kv.get("castle_west", ""), f"West castle missing/dead: {kv.get('castle_west')}"
    assert "alive=true" in kv.get("castle_east", ""), f"East castle missing/dead: {kv.get('castle_east')}"
    builders = kv.get("builders", "")
    assert "P0(" in builders and "P6(" in builders, f"Expected P0 and P6 builders, got: {builders}"
    assert int(counts.get("ai", "0")) >= 1, f"No AI executor active: {kv.get('counts')}"
    slp_e = int(guards.get("slpE", "0"))
    slp_r = int(guards.get("slpR", "0"))
    assert slp_e >= 1 and slp_r >= slp_e, f"TriggerSleepAction did not complete: {kv.get('guard_calls')}"
    chat_ui = dict(part.split("=", 1) for part in kv.get("chat_ui", "").split(",") if "=" in part)
    assert int(chat_ui.get("picks_clicked", "0")) >= 6, f"Expected 6 Pick clicks, got: {kv.get('chat_ui')}"
    print("[PASS] Live WC3 1.31.1 Round 1 & AI telemetry assertions passed!")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Live WC3 1.31.1 runtime test")
    ap.add_argument("--diag", action="store_true", help="Print baseline telemetry without asserting")
    ap.add_argument("--screenshots", action="store_true", help="Attempt window screenshots")
    ap.add_argument(
        "--warmup-timeout",
        action="store_true",
        help="Verify solo warmup timeout auto-advances to draft without kicking 24 players",
    )
    args = ap.parse_args(argv)
    try:
        build_probe_map(warmup_timeout=args.warmup_timeout)
        lines, shots, new_logs, phase_times = run_live(take_shots=args.screenshots)
        verify_lines(
            lines,
            new_logs,
            phase_times,
            diag_only=args.diag,
            warmup_timeout=args.warmup_timeout,
        )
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
