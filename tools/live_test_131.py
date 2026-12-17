"""Automated live runtime test + screenshots of CastleFight_Perks_131 in WC3 1.31.1."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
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
from project_config import file_sha256, find_built_map, load_paths

_PATHS = load_paths()
TEST_MAP = _PATHS.build_dir / "_live_cfperks_test.w3x"
JASS_LOGS = _PATHS.wc3_maps_dir.parent.parent / "Logs"
WC3_SHOTS = _PATHS.wc3_maps_dir.parent.parent / "Screenshots"
WC3_PREFS = _PATHS.wc3_maps_dir.parent.parent / "War3Preferences.txt"
WC3_PREFS_BAK = WC3_PREFS.with_name("War3Preferences.txt.cf131.bak")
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
    ("shot_warmup.txt", "cf_warmup.png"),
    ("shot_settings.txt", "cf_settings.png"),
    ("shot_ban_vote.txt", "cf_ban_vote.png"),
    ("shot_ban_grid.txt", "cf_ban_grid.png"),
    ("shot_draft_buildings.txt", "cf_draft_buildings.png"),
    ("shot_draft_perks.txt", "cf_draft_perks.png"),
    ("shot_round1.txt", "cf_round1.png"),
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


_SOUND_MUTE_KEYS = (
    "sfx",
    "sfxvolume",
    "music",
    "musicvolume",
    "ambient",
    "unit",
    "movement",
    "environmental",
)


def _mute_war3_preferences_text(raw_text: str) -> str:
    out_lines: list[str] = []
    in_sound = False
    seen: set[str] = set()
    for line in raw_text.splitlines(keepends=True):
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            if in_sound:
                for k in _SOUND_MUTE_KEYS:
                    if k not in seen:
                        out_lines.append(f"{k}=0\r\n")
            in_sound = stripped.lower() == "[sound]"
            out_lines.append(line)
            continue
        if in_sound and "=" in stripped:
            k, _, _ = line.partition("=")
            kl = k.strip().lower()
            if kl in _SOUND_MUTE_KEYS:
                seen.add(kl)
                eol = "\r\n" if line.endswith("\r\n") else ("\n" if line.endswith("\n") else "")
                out_lines.append(f"{k.strip()}=0{eol}")
                continue
        out_lines.append(line)
    if in_sound:
        for k in _SOUND_MUTE_KEYS:
            if k not in seen:
                out_lines.append(f"{k}=0\r\n")
    return "".join(out_lines)


@contextmanager
def _muted_wc3_preferences(enabled: bool = True):
    """Temporarily mute WC3 sound preferences during automated runs with crash-safe restore."""
    if not enabled or not WC3_PREFS.is_file():
        yield
        return
    if WC3_PREFS_BAK.is_file():
        orig_bytes = WC3_PREFS_BAK.read_bytes()
    else:
        orig_bytes = WC3_PREFS.read_bytes()
        WC3_PREFS_BAK.write_bytes(orig_bytes)
    muted_text = _mute_war3_preferences_text(orig_bytes.decode("utf-8", errors="replace"))
    WC3_PREFS.write_bytes(muted_text.encode("utf-8"))
    try:
        yield
    finally:
        WC3_PREFS.write_bytes(orig_bytes)
        WC3_PREFS_BAK.unlink(missing_ok=True)


def _find_wc3_window(u32, pid: int) -> int:
    u32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
    u32.FindWindowExW.restype = wintypes.HWND
    u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    u32.GetWindowThreadProcessId.restype = wintypes.DWORD
    owner = wintypes.DWORD()
    hwnd = u32.FindWindowExW(None, None, None, "Warcraft III")
    while hwnd:
        if u32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner)) and owner.value == pid:
            return hwnd
        hwnd = u32.FindWindowExW(None, hwnd, None, "Warcraft III")
    return 0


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


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT), ("hi", _HARDWAREINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUT_UNION)]


def _current_desktop_name() -> str:
    u32 = ctypes.WinDLL("user32", use_last_error=True)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    u32.GetThreadDesktop.argtypes = [wintypes.DWORD]
    u32.GetThreadDesktop.restype = wintypes.HANDLE
    hdesk = u32.GetThreadDesktop(k32.GetCurrentThreadId())
    if not hdesk:
        return ""
    buf = ctypes.create_unicode_buffer(256)
    needed = wintypes.DWORD()
    # UOI_NAME = 2
    if u32.GetUserObjectInformationW(hdesk, 2, buf, ctypes.sizeof(buf), ctypes.byref(needed)):
        return buf.value
    return ""


def _capture_wc3_prtscn(hwnd: int, out_png: Path) -> str | None:
    from PIL import Image

    u32 = ctypes.WinDLL("user32", use_last_error=True)
    u32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]
    u32.SendInput.restype = wintypes.UINT
    before = set(WC3_SHOTS.glob("WC3ScrnShot_*.*")) if WC3_SHOTS.is_dir() else set()
    # INPUT_KEYBOARD=1, VK_SNAPSHOT=0x2C, wScan=0x37, KEYEVENTF_EXTENDEDKEY=1, KEYEVENTF_KEYUP=2
    inp_down = _INPUT(type=1, u=_INPUT_UNION(ki=_KEYBDINPUT(wVk=0x2C, wScan=0x37, dwFlags=1)))
    inp_up = _INPUT(type=1, u=_INPUT_UNION(ki=_KEYBDINPUT(wVk=0x2C, wScan=0x37, dwFlags=3)))
    u32.SendInput(1, ctypes.byref(inp_down), ctypes.sizeof(_INPUT))
    time.sleep(0.05)
    u32.SendInput(1, ctypes.byref(inp_up), ctypes.sizeof(_INPUT))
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


def _is_nonblank_image(img) -> bool:
    return img is not None and img.getextrema() not in (((0, 0),) * 3, ((255, 255),) * 3)


def capture_wc3_window(out_png: Path, pid: int) -> str:
    from PIL import ImageGrab

    u32 = ctypes.WinDLL("user32", use_last_error=True)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    u32.SetProcessDPIAware()

    hwnd = _find_wc3_window(u32, pid)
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

    try:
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
            cand = ImageGrab.grab(bbox=(pt.x, pt.y, pt.x + w, pt.y + h), all_screens=True)
            if _is_nonblank_image(cand):
                img = cand
                how = f"ImageGrab({w}x{h})"
        except OSError:
            pass

        if img is None:
            cand = _capture_printwindow(hwnd, w, h)
            if _is_nonblank_image(cand):
                img = cand
                how = f"PrintWindow({w}x{h})"

        if img is not None:
            out_png.parent.mkdir(parents=True, exist_ok=True)
            img.save(out_png, "PNG")
            return how

        prtscn_how = _capture_wc3_prtscn(hwnd, out_png)
        if prtscn_how:
            return prtscn_how

        desk = _current_desktop_name()
        if desk and desk.lower() != "default":
            return f"non_interactive_desktop({desk})"
        return "blank_or_grab_failed"
    finally:
        if prev_fg and prev_fg != hwnd and u32.IsWindow(prev_fg):
            u32.SetForegroundWindow(prev_fg)


PRE_W3P_PROBE_LUA = r"""
-- BEGIN PRE-W3P LIVE 1.31.1 PROBE HOOKS
do
    local __probe = {
        errors = {},
        toc_results = {},
        tpl_stats = {},
        toc_calls = {},
        getframe_stats = {},
        minimap_calls = {},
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
        building_picks_clicked = 0,
        perk_picks_clicked = 0,
        chat_fallback_used = false,
        ai_labels = {},
        round_started_at = nil,
        f5_main = "unset",
        cb_main = "unset",
        f5_t05 = "unset",
        cb_t05 = "unset",
        warmup_ui = "",
        ban_ui = "",
        ban_draft_panels = {},
        draft_2p_ui = "",
        draft_3p_ui = "",
        p0_build_issued = false,
        p0_build_id = 0,
        p0_build_x = 0,
        p0_build_y = 0,
        order_depth = 0,
        max_order_depth = 0,
        h01k_built = false,
        necro_cast = 0,
        necro_eff = 0,
        u005_max_x = -99999,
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
            if whichTimer == xcb and periodic and __probe.start_settings == nil then
                local function resources(pid)
                    local p = Player(pid)
                    return string.format("%d/%d/%d", GetPlayerState(p, PLAYER_STATE_RESOURCE_GOLD),
                        GetPlayerState(p, PLAYER_STATE_RESOURCE_LUMBER), GetPlayerState(p, PLAYER_STATE_RESOURCE_FOOD_CAP))
                end
                __probe.start_settings = string.format("%s,%s,%g,%d,%d,%g", resources(0), resources(6),
                    timeout, NewPerks_BestOfN, knb, Z6)
            end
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
            if frame ~= nil then
                __probe.ai_labels[frame] = s:find("(ИИ)", 1, true) and true or nil
            end
            if (s == "Я готов" or s == "I'm ready") and __probe.ready_btn == nil then
                __probe.ready_btn = frame
            elseif (s == "Своя игра" or s == "Custom Mode") and __probe.custom_btn == nil then
                __probe.custom_btn = frame
            elseif s == "Выбрать" or s == "Pick" then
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
                    or s == "Одиночная игра" or s == "Своя игра" or s == "Кампания"
                    or string.find(s, "ВЫБЕРИТЕ ПЕРК", 1, true)
                    or string.find(s, "ДРАФТ ЗДАНИЙ", 1, true)
                    or s == "Я готов" or s == "Набор A" or s == "Выбрать" or s == "Заменить"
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
            local valid = fh ~= nil and (GetHandleId == nil or GetHandleId(fh) ~= 0)
            if valid then st.ok = st.ok + 1 else st.nil_cnt = st.nil_cnt + 1 end
            return fh
        end
    end

    if BlzChangeMinimapTerrainTex ~= nil then
        local __orig_BlzChangeMinimapTerrainTex = BlzChangeMinimapTerrainTex
        function BlzChangeMinimapTerrainTex(texFile)
            local res = __orig_BlzChangeMinimapTerrainTex(texFile)
            __probe.minimap_calls[#__probe.minimap_calls + 1] = tostring(texFile) .. "=" .. tostring(res)
            return res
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

    local function __wrap_order_depth(orig)
        if type(orig) ~= "function" then return orig end
        return function(...)
            __probe.order_depth = __probe.order_depth + 1
            if __probe.order_depth > __probe.max_order_depth then
                __probe.max_order_depth = __probe.order_depth
            end
            local ok, r1, r2, r3 = pcall(orig, ...)
            __probe.order_depth = __probe.order_depth - 1
            if not ok then error(r1, 0) end
            return r1, r2, r3
        end
    end
    BlzUnitClearOrders = __wrap_order_depth(BlzUnitClearOrders)
    BlzQueuePointOrderById = __wrap_order_depth(BlzQueuePointOrderById)
    IssueImmediateOrderById = __wrap_order_depth(IssueImmediateOrderById)
    IssuePointOrderById = __wrap_order_depth(IssuePointOrderById)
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

        local function __fmt_frame(fh)
            if fh == nil then return "nil" end
            local hid = GetHandleId and GetHandleId(fh) or -1
            local _, vis = pcall(BlzFrameIsVisible, fh)
            local _, w = pcall(BlzFrameGetWidth, fh)
            local _, h = pcall(BlzFrameGetHeight, fh)
            return string.format("hid=%d,vis=%s,w=%.4f,h=%.4f", tonumber(hid) or 0, tostring(vis), tonumber(w) or -1, tonumber(h) or -1)
        end

        __probe.f5_main = __fmt_frame(f5)
        if BlzGetFrameByName ~= nil then
            local okCB, cb = pcall(BlzGetFrameByName, "ConsoleUIBackdrop", 0)
            __probe.cb_main = okCB and __fmt_frame(cb) or "err"
        end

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

        -- Track Necromancer (u005 / u009 / u00D) A01Y spell casts & effects
        if CreateTrigger ~= nil and TriggerRegisterPlayerUnitEvent ~= nil then
            local sc = CreateTrigger()
            local se = CreateTrigger()
            for pid = 0, 11 do
                if EVENT_PLAYER_UNIT_SPELL_CAST ~= nil then
                    TriggerRegisterPlayerUnitEvent(sc, Player(pid), EVENT_PLAYER_UNIT_SPELL_CAST, nil)
                end
                if EVENT_PLAYER_UNIT_SPELL_EFFECT ~= nil then
                    TriggerRegisterPlayerUnitEvent(se, Player(pid), EVENT_PLAYER_UNIT_SPELL_EFFECT, nil)
                end
            end
            local u005_id = FourCC("u005")
            local u009_id = FourCC("u009")
            local u00d_id = FourCC("u00D")
            local a01y_id = FourCC("A01Y")
            TriggerAddAction(sc, function()
                local u = GetTriggerUnit()
                local tid = u ~= nil and GetUnitTypeId(u) or 0
                local aid = GetSpellAbilityId and GetSpellAbilityId() or 0
                if (tid == u005_id or tid == u009_id or tid == u00d_id) and aid == a01y_id then
                    __probe.necro_cast = __probe.necro_cast + 1
                    __probe.log_evt("necro_cast", "tid=" .. tostring(tid) .. " aid=" .. tostring(aid))
                end
            end)
            TriggerAddAction(se, function()
                local u = GetTriggerUnit()
                local tid = u ~= nil and GetUnitTypeId(u) or 0
                local aid = GetSpellAbilityId and GetSpellAbilityId() or 0
                if (tid == u005_id or tid == u009_id or tid == u00d_id) and aid == a01y_id then
                    __probe.necro_eff = __probe.necro_eff + 1
                    __probe.log_evt("necro_eff", "tid=" .. tostring(tid) .. " aid=" .. tostring(aid))
                end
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
        local t05 = CreateTimer()
        __ts(t05, 0.05, false, function()
            DestroyTimer(t05)
            __probe.f5_t05 = __fmt_frame(f5)
            if BlzGetFrameByName ~= nil then
                local okCB, cb = pcall(BlzGetFrameByName, "ConsoleUIBackdrop", 0)
                __probe.cb_t05 = okCB and __fmt_frame(cb) or "err"
            end
        end)

        local elapsed = 0
        local last_sig = ""
        local picked_round = -1
        local took_round1_shot = false
        local took_draft_bld_shot = false
        local took_draft_perk_shot = false
        local ban_slot = 0
        local ban_confirm_tick = nil
        local ban_confirmed = false
        local p6_footmen_wave1 = false
        local p6_footmen_wave2 = false
        local injected_footmen = 0
        local p6_drafted_types = {}
        local p6_visible_buildings = 0
        local p6_building_example = 0
        local t = CreateTimer()
        __ts(t, 1.0, true, function()
            elapsed = elapsed + 1
            local ban_phase = NewPerks_BanPhase
            if ban_phase == "VOTE" or ban_phase == "BAN" then
                local screen = NewPerks_BanGetScreen(GetPlayerId(GetLocalPlayer()))
                local panel = screen and screen.ECc or nil
                if panel ~= nil then
                    local state = __fmt_frame(panel)
                    if __probe.ban_draft_panels[ban_phase] == nil or BlzFrameIsVisible(panel) then
                        __probe.ban_draft_panels[ban_phase] = state
                    end
                end
            end
            if ((hcb or 0) >= 1 or dcb) and __probe.round_started_at == nil then
                __probe.round_started_at = elapsed
                __probe.log_evt("round_start", "t=" .. elapsed .. " " .. snap_forces())
            end
            if {{TAKE_SHOTS}} and (not took_round1_shot) and __probe.round_started_at ~= nil and elapsed >= __probe.round_started_at + 3 then
                took_round1_shot = true
                __probe.marker("shot_round1.txt")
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
                if {{TAKE_SHOTS}} then
                    __probe.marker("shot_warmup.txt")
                end
                __probe.log_evt("t2", snap_forces() .. " sp=" .. tostring(bj_isSinglePlayer))
            elseif elapsed == 3 then
                __probe.warmup_ai = 0
                for frame in pairs(__probe.ai_labels) do
                    if BlzFrameIsVisible(frame) then __probe.warmup_ai = __probe.warmup_ai + 1 end
                end
                __probe.warmup_ui = string.format("ready(%s)|custom(%s)",
                    __fmt_frame(__probe.ready_btn), __fmt_frame(__probe.custom_btn))
                if __probe.custom_btn ~= nil and BlzFrameClick ~= nil then
                    pcall(BlzFrameClick, __probe.custom_btn)
                    __probe.custom_clicked = true
                    __probe.log_evt("t3", "clicked Custom Mode")
                end
                __probe.log_evt("t3_pre", snap_forces() .. " BestOfN=" .. tostring(NewPerks_BestOfN))
                if not {{LOBBY_BOTS}} then __probe.marker("phase_send_chat.txt") end
            elseif elapsed == 4 and {{CUSTOM_SETTINGS}} then
                BlzFrameClick(CF131_Buttons.custom)
            elseif elapsed == 5 and {{CUSTOM_SETTINGS}} then
                for _, key in ipairs({"gold+", "gold+", "lumber+", "crystals+", "income-", "tax-", "wins-", "minutes+"}) do
                    BlzFrameClick(CF131_Buttons[key])
                end
            elseif elapsed == 6 and {{CUSTOM_SETTINGS}} and {{TAKE_SHOTS}} then
                __probe.marker("shot_settings.txt")
            elseif elapsed == 7 then
                if {{WARMUP_TIMEOUT_MODE}} then
                    if Mgb ~= nil then
                        Mgb.Wrc = 2
                        __probe.log_evt("t7_timeout_arm", "set Mgb.Wrc=2 without clicking I'm ready")
                    end
                else
                    local ecnt = (L5 ~= nil and CountPlayersInForceBJ) and CountPlayersInForceBJ(L5) or 0
                    __probe.log_evt("t7_post_chat", string.format("%s BestOfN=%s Mgb=%s",
                        snap_forces(), tostring(NewPerks_BestOfN), tostring(Mgb ~= nil)))
                    if ecnt == 0 and not {{LOBBY_BOTS}} then
                        __probe.chat_fallback_used = true
                        if type(uz) == "function" then
                            pcall(uz, Player(0), 1)
                        end
                        if Mgb ~= nil and type(_h) == "table" and type(_h["DraftController_DraftController_addPlayer"]) == "function" then
                            pcall(_h["DraftController_DraftController_addPlayer"], Mgb, Player(6), L5)
                        end
                        __probe.log_evt("t7_fallback", snap_forces())
                    end
                end
            elseif elapsed == 8 then
                if (not {{WARMUP_TIMEOUT_MODE}}) and __probe.ready_btn ~= nil and BlzFrameClick ~= nil then
                    pcall(BlzFrameClick, __probe.ready_btn)
                    __probe.ready_clicked = true
                    __probe.log_evt("t8", "clicked I'm ready | ban=" .. tostring(NewPerks_BanPhase))
                end
            elseif elapsed == 9 then
                if {{TAKE_SHOTS}} then
                    __probe.marker("shot_ban_vote.txt")
                end
            elseif elapsed == 10 then
                if (not {{WARMUP_TIMEOUT_MODE}}) and NewPerks_BanPhase == "VOTE" and type(NewPerks_BanVote) == "table" then
                    local sk = NewPerks_BanVote.skip
                    local en = NewPerks_BanVote.enable
                    local hud_lbl = (type(NewPerks_BanHud) == "table") and NewPerks_BanHud.label or nil
                    local hud_s6 = (type(NewPerks_BanHud) == "table" and type(NewPerks_BanHud.slots) == "table" and NewPerks_BanHud.slots[6]) and NewPerks_BanHud.slots[6].border or nil
                    __probe.ban_ui = string.format("vote(%s)|skip(%s)|enable(%s)|hudlbl(%s)|huds6(%s)",
                        __fmt_frame(NewPerks_BanVote.root), __fmt_frame(sk), __fmt_frame(en), __fmt_frame(hud_lbl), __fmt_frame(hud_s6))
                    if en ~= nil and BlzFrameClick ~= nil then
                        pcall(BlzFrameClick, en)
                        __probe.skip_clicked = true
                        __probe.log_evt("t10_vote_enable", "clicked enable")
                    end
                end
            elseif elapsed == 11 then
                if (not {{WARMUP_TIMEOUT_MODE}}) and NewPerks_BanPhase == "VOTE" then
                    __probe.log_evt("t11_vote_fallback", "invoking NewPerks_BanVoteCast(0, ENABLE)")
                    if type(NewPerks_BanVoteCast) == "function" then
                        pcall(NewPerks_BanVoteCast, 0, "ENABLE")
                    end
                end
            end

            if ban_confirm_tick ~= nil and elapsed <= ban_confirm_tick + 2 then
                local expected = NewPerks_BanCatalog[ban_slot]
                ban_confirmed = ban_confirmed or (
                    expected ~= nil and NewPerks_BanGridConfirmedByPid[0] == true
                    and NewPerks_BannedByPid[0] == expected)
            end

            if (not {{WARMUP_TIMEOUT_MODE}}) and NewPerks_BanPhase == "BAN"
               and NewPerks_BanRemaining > 3 and BlzFrameClick ~= nil then
                local grid = NewPerks_BanGrid
                if ban_slot == 0 then
                    if {{TAKE_SHOTS}} then __probe.marker("shot_ban_grid.txt") end
                    for index = 1, #NewPerks_BanCatalog do
                        local button = grid.slots[index].button
                        if NewPerks_BanGridReservedByIndex[index] == nil and BlzFrameIsVisible(button) then
                            ban_slot = index
                            BlzFrameClick(button)
                            __probe.log_evt("ban_grid_select", "scripted slot=" .. tostring(index))
                            break
                        end
                    end
                elseif ban_confirm_tick == nil and NewPerks_BanGridSelectedByPid[0] == ban_slot then
                    ban_confirm_tick = elapsed
                    BlzFrameClick(grid.confirm)
                    __probe.log_evt("ban_grid_confirm", "scripted click")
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
                if NewPerks_BanPhase == "NORMAL" and nrc >= 1 and nrc <= orc and prc <= 18 and picked_round ~= nrc then
                    local getScr = type(_h) == "table" and (_h["IterableMap_IterableMap_get"] or _h["HashMap_HashMap_get"]) or nil
                    local scr = (getScr ~= nil and ogb ~= nil) and getScr(ogb, 0) or nil
                    local vis_picks = 0
                    for _, pb in ipairs(__probe.pick_btns) do
                        local _, pv = pcall(BlzFrameIsVisible, pb)
                        if pv then vis_picks = vis_picks + 1 end
                    end
                    if scr ~= nil then
                        local chatBox = (scr.kDc ~= nil and BlzFrameGetChildrenCount ~= nil and BlzFrameGetChildrenCount(scr.kDc) > 0)
                            and BlzFrameGetChild(scr.kDc, 0) or nil
                        local snap = string.format("ecc(%s)|pA(%s)|pB(%s)|pC(%s)|info(%s)|chat(%s)|picks=%d",
                            __fmt_frame(scr.ECc),
                            __fmt_frame(scr.VCc and scr.VCc.yMc or nil),
                            __fmt_frame(scr.WCc and scr.WCc.yMc or nil),
                            __fmt_frame(scr.NP3f),
                            __fmt_frame(scr.gDc and scr.gDc.d4c or nil),
                            __fmt_frame(chatBox),
                            vis_picks)
                        if scr.NP3live == true and __probe.draft_3p_ui == "" then
                            __probe.draft_3p_ui = snap
                        elseif scr.NP3live ~= true and __probe.draft_2p_ui == "" then
                            __probe.draft_2p_ui = snap
                        end
                    end
                    local getSt = type(_h) == "table" and _h["DraftController_DraftController_getStateFor"] or nil
                    local isPerkFn = type(_h) == "table" and _h["DraftPack_DraftPack_isPerkPack"] or nil
                    local st0 = (getSt ~= nil) and getSt(Mgb, Player(0)) or nil
                    local is_perk_round = (scr ~= nil and scr.NP3live == true)
                        or (st0 ~= nil and st0.gtc ~= nil and isPerkFn ~= nil and isPerkFn(st0.gtc) == true)
                    if {{TAKE_SHOTS}} then
                        if is_perk_round and not took_draft_perk_shot then
                            took_draft_perk_shot = true
                            __probe.marker("shot_draft_perks.txt")
                            return
                        elseif (not is_perk_round) and not took_draft_bld_shot then
                            took_draft_bld_shot = true
                            __probe.marker("shot_draft_buildings.txt")
                            return
                        end
                    end
                    local clicked_any = false
                    for _, pb in ipairs(__probe.pick_btns) do
                        local _, vis = pcall(BlzFrameIsVisible, pb)
                        if vis and BlzFrameClick ~= nil then
                            pcall(BlzFrameClick, pb)
                            __probe.pick_clicked = true
                            __probe.picks_clicked = __probe.picks_clicked + 1
                            if is_perk_round then
                                __probe.perk_picks_clicked = __probe.perk_picks_clicked + 1
                            else
                                __probe.building_picks_clicked = __probe.building_picks_clicked + 1
                            end
                            picked_round = nrc
                            clicked_any = true
                            __probe.log_evt("t" .. elapsed .. "_pick", "clicked Pick nrc=" .. tostring(nrc) .. " perk=" .. tostring(is_perk_round) .. " prc=" .. tostring(prc))
                            break
                        end
                    end
                    if not clicked_any and elapsed >= 12 then
                        __probe.log_evt("t" .. elapsed .. "_nopick", "no visible Pick button for nrc=" .. tostring(nrc) .. " cnt=" .. #__probe.pick_btns)
                    end
                end
            end

            if (not {{WARMUP_TIMEOUT_MODE}}) and (not __probe.p0_build_issued)
               and __probe.round_started_at ~= nil and elapsed >= __probe.round_started_at + 2
               and type(C9) == "table" and C9[0] ~= nil and UnitAlive(C9[0])
               and type(E3) == "table" and E3[0] ~= nil and type(_h) == "table" then
                local llsize = _h["LinkedList_LinkedList_size"]
                local llget = _h["LinkedList_LinkedList_get"]
                if llsize ~= nil and llget ~= nil then
                    local p0 = Player(0)
                    local g = GetPlayerState(p0, PLAYER_STATE_RESOURCE_GOLD) or 0
                    local w = GetPlayerState(p0, PLAYER_STATE_RESOURCE_LUMBER) or 0
                    if g < 500 then
                        g = 500
                        SetPlayerState(p0, PLAYER_STATE_RESOURCE_GOLD, g)
                    end
                    if w < 100 then
                        w = 100
                        SetPlayerState(p0, PLAYER_STATE_RESOURCE_LUMBER, w)
                    end
                    local cnt = llsize(E3[0]) or 0
                    local cands = {}
                    for idx = 0, cnt - 1 do
                        local bobj = llget(E3[0], idx)
                        local bid = bobj and bobj.qzb or 0
                        if bid ~= 0 then
                            local gc = GetUnitGoldCost(bid)
                            local wc = GetUnitWoodCost(bid)
                            if gc > 0 and gc <= g and wc <= w then
                                cands[#cands + 1] = {id = bid, cost = gc + wc}
                            end
                        end
                    end
                    table.sort(cands, function(a, b) return a.cost < b.cost end)
                    local bx = GetUnitX(C9[0])
                    local by = GetUnitY(C9[0])
                    for _, c in ipairs(cands) do
                        for dx = -512, 512, 64 do
                            for dy = -512, 512, 64 do
                                local tx, ty = bx + dx, by + dy
                                if IssueBuildOrderById(C9[0], c.id, tx, ty) then
                                    __probe.p0_build_issued = true
                                    __probe.p0_build_id = c.id
                                    __probe.p0_build_x = tx
                                    __probe.p0_build_y = ty
                                    __probe.log_evt("p0_build", string.format("id=%d cost=%d at (%.0f,%.0f)", c.id, c.cost, tx, ty))
                                    break
                                end
                            end
                            if __probe.p0_build_issued then break end
                        end
                        if __probe.p0_build_issued then break end
                    end
                end
            end

            if (not {{WARMUP_TIMEOUT_MODE}}) and (not __probe.h01k_built)
               and __probe.round_started_at ~= nil and elapsed >= __probe.round_started_at + 6
               and type(C9) == "table" and C9[0] ~= nil and UnitAlive(C9[0])
               and (not __probe.p0_build_issued or GetUnitCurrentOrder(C9[0]) == 0 or elapsed >= __probe.round_started_at + 14) then
                local p0 = Player(0)
                local h01k_id = FourCC("h01K")
                SetPlayerTechMaxAllowed(p0, h01k_id, 10)
                SetPlayerState(p0, PLAYER_STATE_RESOURCE_GOLD, (GetPlayerState(p0, PLAYER_STATE_RESOURCE_GOLD) or 0) + 600)
                local bx, by = GetUnitX(C9[0]), GetUnitY(C9[0])
                for dx = -512, 512, 64 do
                    for dy = -512, 512, 64 do
                        if IssueBuildOrderById(C9[0], h01k_id, bx + dx, by + dy) then
                            __probe.h01k_built = true
                            __probe.log_evt("p0_build_h01k", string.format("at (%.0f,%.0f)", bx + dx, by + dy))
                            break
                        end
                    end
                    if __probe.h01k_built then break end
                end
            end

            if (not {{WARMUP_TIMEOUT_MODE}}) and __probe.round_started_at ~= nil then
                local rt = elapsed - __probe.round_started_at
                if (not p6_footmen_wave1 and rt >= 40) or (not p6_footmen_wave2 and rt >= 56 and __probe.necro_eff == 0) then
                    if not p6_footmen_wave1 then p6_footmen_wave1 = true else p6_footmen_wave2 = true end
                    for i = 1, 3 do
                        local eu = CreateUnit(Player(6), FourCC("hfoo"), 600 + i * 64, -100, 180)
                        if eu ~= nil then
                            injected_footmen = injected_footmen + 1
                            BlzSetUnitMaxHP(eu, 90)
                            SetWidgetLife(eu, 90)
                            if type(_h) == "table" and type(_h["orderAttack"]) == "function" then
                                pcall(_h["orderAttack"], eu)
                            end
                        end
                    end
                    __probe.log_evt("p6_footmen", "rt=" .. tostring(rt))
                end
                if rt >= 10 and (rt % 2 == 0) then
                    if next(p6_drafted_types) == nil and type(E3) == "table" and E3[6] ~= nil then
                        local size = _h["LinkedList_LinkedList_size"]
                        local get = _h["LinkedList_LinkedList_get"]
                        for idx = 0, size(E3[6]) - 1 do
                            local building = get(E3[6], idx)
                            if building ~= nil and building.qzb ~= nil then
                                p6_drafted_types[building.qzb] = true
                            end
                        end
                    end
                    local gu = CreateGroup()
                    local u005_id = FourCC("u005")
                    local east_castle = (type(ldb) == "table") and ldb[1] or nil
                    local p6_visible_now = 0
                    GroupEnumUnitsInRect(gu, bj_mapInitialPlayableArea, nil)
                    ForGroup(gu, function()
                        local u = GetEnumUnit()
                        if not UnitAlive(u) then return end
                        local type_id = GetUnitTypeId(u)
                        local owner_id = GetPlayerId(GetOwningPlayer(u))
                        if type_id == u005_id and owner_id == 0 then
                            local ux = GetUnitX(u)
                            if ux > __probe.u005_max_x then
                                __probe.u005_max_x = ux
                            end
                        elseif owner_id == 6 and p6_drafted_types[type_id] and u ~= east_castle
                            and IsUnitType(u, UNIT_TYPE_STRUCTURE) and not IsUnitHidden(u) then
                            p6_visible_now = p6_visible_now + 1
                            p6_building_example = type_id
                        end
                    end)
                    p6_visible_buildings = math.max(p6_visible_buildings, p6_visible_now)
                    DestroyGroup(gu)
                end
            end

            local done = ({{WARMUP_TIMEOUT_MODE}} and elapsed >= 15)
                or ((__probe.round_started_at ~= nil) and (
                    elapsed >= __probe.round_started_at + 78
                    or (elapsed >= __probe.round_started_at + 45 and p6_visible_buildings >= 1
                        and __probe.necro_eff >= 1 and __probe.u005_max_x > -1900)
                ))
                or elapsed >= 250
            if done then
                PauseTimer(t)
                DestroyTimer(t)
                local g = CreateGroup()
                GroupEnumUnitsInRect(g, bj_mapInitialPlayableArea, nil)
                local total_units = 0
                local alive_units = 0
                local p0_units = 0
                local p6_units = 0
                local p0_structs = 0
                local p0_built_match = 0
                local west_castle = (type(ldb) == "table") and ldb[0] or nil
                ForGroup(g, function()
                    local u = GetEnumUnit()
                    total_units = total_units + 1
                    if UnitAlive(u) then
                        alive_units = alive_units + 1
                        local ow = GetOwningPlayer(u)
                        local op = ow and GetPlayerId(ow) or -1
                        if op == 0 then
                            p0_units = p0_units + 1
                            if IsUnitType(u, UNIT_TYPE_STRUCTURE) and u ~= west_castle then
                                p0_structs = p0_structs + 1
                                if __probe.p0_build_id ~= 0 and GetUnitTypeId(u) == __probe.p0_build_id then
                                    p0_built_match = p0_built_match + 1
                                end
                            end
                        elseif op == 6 then
                            p6_units = p6_units + 1
                        end
                    end
                end)
                DestroyGroup(g)

                local ui = BlzGetOriginFrame(ORIGIN_FRAME_GAME_UI, 0)
                local probe_tpls = {"button", "h1", "BoxedTextBackgroundTemplate", "HeroPickMenuBackdrop", "CampaignRacePopup", "BigBnetTextArea", "HumanBoardBackdrop"}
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

                local cb_info = "missing"
                if BlzGetFrameByName ~= nil then
                    local okCB, cb = pcall(BlzGetFrameByName, "ConsoleUIBackdrop", 0)
                    if okCB and cb ~= nil then
                        local cbhid = GetHandleId and GetHandleId(cb) or -1
                        local _, cbvis = pcall(BlzFrameIsVisible, cb)
                        local _, cbw = pcall(BlzFrameGetWidth, cb)
                        local _, cbh = pcall(BlzFrameGetHeight, cb)
                        local _, cben = pcall(BlzFrameGetEnable, cb)
                        cb_info = string.format("hid=%d,vis=%s,w=%.4f,h=%.4f,enable=%s",
                            tonumber(cbhid) or 0, tostring(cbvis), tonumber(cbw) or -1, tonumber(cbh) or -1, tostring(cben))
                    else
                        cb_info = "hid=0,vis=false,w=-1.0000,h=-1.0000,enable=true"
                    end
                end
                local f5_info = "nil"
                if f5 ~= nil then
                    local f5hid = GetHandleId and GetHandleId(f5) or -1
                    local _, f5vis = pcall(BlzFrameIsVisible, f5)
                    f5_info = string.format("hid=%d,vis=%s", tonumber(f5hid) or 0, tostring(f5vis))
                end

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
                Preload("minimap_calls=" .. table.concat(__probe.minimap_calls, ";"))
                Preload("console_backdrop=" .. cb_info)
                Preload("f5_info=" .. f5_info)
                Preload("f5_main=" .. tostring(__probe.f5_main))
                Preload("cb_main=" .. tostring(__probe.cb_main))
                Preload("f5_t05=" .. tostring(__probe.f5_t05))
                Preload("cb_t05=" .. tostring(__probe.cb_t05))
                Preload("warmup_ui=" .. tostring(__probe.warmup_ui))
                Preload("warmup_ai=" .. tostring(__probe.warmup_ai))
                Preload("start_settings=" .. tostring(__probe.start_settings))
                Preload("ban_ui=" .. tostring(__probe.ban_ui))
                Preload("vote_draft_panel=" .. tostring(__probe.ban_draft_panels.VOTE))
                Preload("ban_draft_panel=" .. tostring(__probe.ban_draft_panels.BAN))
                for seg in string.gmatch(tostring(__probe.draft_2p_ui), "[^|]+") do
                    local k, v = string.match(seg, "^([^=(]+)[=(](.-)%)?$")
                    if k ~= nil then Preload("d2_" .. k .. "=" .. v) end
                end
                for seg in string.gmatch(tostring(__probe.draft_3p_ui), "[^|]+") do
                    local k, v = string.match(seg, "^([^=(]+)[=(](.-)%)?$")
                    if k ~= nil then Preload("d3_" .. k .. "=" .. v) end
                end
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
                Preload("chat_ui=" .. string.format("fallback=%s,skip_clicked=%s,picks_clicked=%d,bld_picks=%d,perk_picks=%d",
                    tostring(__probe.chat_fallback_used), tostring(__probe.skip_clicked), __probe.picks_clicked,
                    __probe.building_picks_clicked, __probe.perk_picks_clicked))
                local e3_0 = (type(E3) == "table" and E3[0] ~= nil and type(_h) == "table" and type(_h["LinkedList_LinkedList_size"]) == "function")
                    and (_h["LinkedList_LinkedList_size"](E3[0]) or 0) or -1
                local a3_0 = (type(A3) == "table" and A3[0] ~= nil and type(_h) == "table" and type(_h["LinkedList_LinkedList_size"]) == "function")
                    and (_h["LinkedList_LinkedList_size"](A3[0]) or 0) or -1
                local p0_perk_ids = {}
                if a3_0 > 0 and type(_h["LinkedList_LinkedList_get"]) == "function" then
                    for idx = 0, a3_0 - 1 do
                        local pk = _h["LinkedList_LinkedList_get"](A3[0], idx)
                        if pk ~= nil and pk.L_b ~= nil then
                            p0_perk_ids[#p0_perk_ids + 1] = tostring(pk.L_b)
                        end
                    end
                end
                local p0_tech_ok = false
                if e3_0 > 0 and type(_h["LinkedList_LinkedList_get"]) == "function" then
                    local b0 = _h["LinkedList_LinkedList_get"](E3[0], 0)
                    if b0 ~= nil and b0.qzb ~= nil and GetPlayerTechMaxAllowed ~= nil then
                        p0_tech_ok = GetPlayerTechMaxAllowed(Player(0), b0.qzb) ~= 0
                    end
                end
                Preload("p0_drafted=" .. string.format("bld=%d,perk=%d,tech_ok=%s,perks=%s",
                    tonumber(e3_0) or -1, tonumber(a3_0) or -1, tostring(p0_tech_ok), table.concat(p0_perk_ids, "|")))
                Preload("p0_built=" .. string.format("issued=%s,bld_id=%d,struct_cnt=%d,match_cnt=%d,x=%.0f,y=%.0f",
                    tostring(__probe.p0_build_issued), tonumber(__probe.p0_build_id) or 0,
                    p0_structs, p0_built_match, __probe.p0_build_x, __probe.p0_build_y))
                Preload("p6_built=" .. string.format("peak_visible_drafted=%d,example_bld_id=%d",
                    p6_visible_buildings, p6_building_example))
                Preload("probe_fixtures=" .. string.format("human_build_order=%s,necro_build_order=%s,injected_footmen=%d",
                    tostring(__probe.p0_build_issued), tostring(__probe.h01k_built), injected_footmen))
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
                Preload("z_sorts=" .. tostring(__cf131_zSorts or 0))
                Preload("max_order_depth=" .. tostring(__probe.max_order_depth))
                Preload("scripted_ban=" .. string.format("slot=%d,confirm_click=%s,confirmed=%s",
                    ban_slot, tostring(ban_confirm_tick ~= nil), tostring(ban_confirmed)))
                Preload("u005_max_x=" .. string.format("%.0f", __probe.u005_max_x))
                Preload("necro_cast=" .. tostring(__probe.necro_cast))
                Preload("necro_eff=" .. tostring(__probe.necro_eff))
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


def build_probe_map(
    built_map: Path, *, warmup_timeout: bool = False, take_shots: bool = False, custom_settings: bool = False,
    lobby_bots: bool = False,
) -> Path:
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
    post_lua = (
        POST_PROBE_LUA.strip()
        .replace("{{LOBBY_BOTS}}", "true" if lobby_bots else "false")
        .replace("{{CUSTOM_SETTINGS}}", "true" if custom_settings else "false")
        .replace("{{WARMUP_TIMEOUT_MODE}}", "true" if warmup_timeout else "false")
        .replace("{{TAKE_SHOTS}}", "true" if take_shots else "false")
    )
    probed_lua = probed_lua + "\n" + post_lua + "\n"
    if lobby_bots:
        probed_lua += """
do
    local init = config
    function config()
        init()
        for _, pid in ipairs({1, 6, 8}) do
            SetPlayerController(Player(pid), MAP_CONTROL_COMPUTER)
        end
    end
end
"""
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


def _snapshot_logs() -> dict[Path, bytes]:
    paths = (JASS_LOGS / name for name in ("War3Log.txt", "FramedefErrors.log"))
    return {path: path.read_bytes() if path.is_file() else b"" for path in paths}


def _read_new_log_lines(before: dict[Path, bytes]) -> dict[str, list[str]]:
    res: dict[str, list[str]] = {}
    for lp, previous in before.items():
        if not lp.is_file():
            continue
        raw = lp.read_bytes()
        tail = raw[len(previous):] if raw.startswith(previous) else raw
        lines = [l.strip() for l in tail.decode("utf-8", "replace").splitlines() if l.strip()]
        if lines:
            res[lp.name] = lines
    return res


def _send_wc3_chat(u32, hwnd: int, text: str) -> bool:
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


def run_live(
    *,
    take_shots: bool = False,
    mute_sound: bool = True,
    timeout: int = 300,
) -> tuple[list[str], list[Path], dict[str, list[str]], dict[str, float]]:
    CMD_DATA.mkdir(parents=True, exist_ok=True)
    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    if ARTIFACT_DIR is not None:
        ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    for fn in PHASE_MARKERS:
        (CMD_DATA / fn).unlink(missing_ok=True)
    for fn, png_name in SHOT_MARKERS:
        (CMD_DATA / fn).unlink(missing_ok=True)
        (SHOT_DIR / png_name).unlink(missing_ok=True)
        if ARTIFACT_DIR is not None:
            (ARTIFACT_DIR / png_name).unlink(missing_ok=True)
    (SHOT_DIR / "cf_loading.png").unlink(missing_ok=True)
    RESULT_FILE.unlink(missing_ok=True)

    log_before = _snapshot_logs()
    t_launch = time.monotonic()
    with _muted_wc3_preferences(mute_sound):
        proc = subprocess.Popen(
            [str(WC3_EXE), "-windowmode", "windowed", "-nowfpause", "-loadfile", str(TEST_MAP)],
            cwd=str(WC3_DIR),
        )
        print(f"[RUN] Launched WC3 1.31.1 PID={proc.pid} (muted={mute_sound})")
        u32 = ctypes.WinDLL("user32", use_last_error=True)
        u32.SetProcessDPIAware()
        last_space = 0.0
        took_loading = False
        sent_chat = False
        taken: set[str] = set()
        phase_times: dict[str, float] = {}
        saved_shots: list[Path] = []
        try:
            while time.monotonic() - t_launch < timeout:
                now = time.monotonic()
                elapsed = now - t_launch
                if take_shots and not took_loading and "phase_main_start.txt" in phase_times:
                    took_loading = True
                    lp = SHOT_DIR / "cf_loading.png"
                    how = capture_wc3_window(lp, proc.pid)
                    print(f"[SHOT] cf_loading.png: {how}")
                    if lp.is_file():
                        saved_shots.append(lp)
                for pfn in PHASE_MARKERS:
                    if pfn not in phase_times:
                        pmp = CMD_DATA / pfn
                        if pmp.is_file() and pmp.stat().st_size > 0:
                            phase_times[pfn] = now - t_launch
                if not sent_chat and "phase_send_chat.txt" in phase_times:
                    sent_chat = True
                    ok_chat = _send_wc3_chat(u32, _find_wc3_window(u32, proc.pid), "-fill1")
                    print(f"[RUN] Sent real chat '-fill1': ok={ok_chat}")
                if take_shots:
                    for marker, png_name in SHOT_MARKERS:
                        mp = CMD_DATA / marker
                        if marker not in taken and mp.is_file() and mp.stat().st_size > 0:
                            taken.add(marker)
                            out_png = SHOT_DIR / png_name
                            how = capture_wc3_window(out_png, proc.pid)
                            print(f"[SHOT] {png_name}: {how}")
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
                    hwnd = _find_wc3_window(u32, proc.pid)
                    if hwnd:
                        u32.ShowWindow(hwnd, 9)
                        u32.SetForegroundWindow(hwnd)
                        u32.PostMessageW(hwnd, 0x0100, 0x20, 1)
                        u32.PostMessageW(hwnd, 0x0101, 0x20, 1 | 0xC0000000)
                        last_space = elapsed
                time.sleep(0.05)
            else:
                raise TimeoutError(f"Timed out waiting {timeout}s for cfperks_test\\result.txt")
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
    custom_settings: bool = False,
    lobby_bots: bool = False,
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
    gf_map = dict(
        item.split(":", 1)
        for item in kv.get("getframe_stats", "").split(";")
        if ":" in item
    )
    cb_stats = gf_map.get("ConsoleUIBackdrop", "")
    assert cb_stats, f"ConsoleUIBackdrop missing from getframe_stats: {kv.get('getframe_stats')}"
    cb_ok, cb_nil = (int(x) for x in cb_stats.split("/", 1))
    assert cb_ok > 0 and cb_nil == 0, f"ConsoleUIBackdrop lookup had nil handles: {cb_stats}"
    cb_kv = dict(part.split("=", 1) for part in kv.get("console_backdrop", "").split(",") if "=" in part)
    assert (
        cb_kv.get("hid", "0") != "0"
        and cb_kv.get("vis") == "true"
        and cb_kv.get("w") == "0.0000"
        and cb_kv.get("h") == "0.0000"
    ), f"Unexpected console_backdrop: {kv.get('console_backdrop')}"
    assert int(kv.get("z_sorts", "0")) > 0, f"Expected z_sorts > 0, got: {kv.get('z_sorts')}"
    assert int(kv.get("max_order_depth", "999")) <= 4, (
        f"Order recursion depth exceeded safe limit: {kv.get('max_order_depth')}"
    )
    f5_kv = dict(part.split("=", 1) for part in kv.get("f5_info", "").split(",") if "=" in part)
    assert f5_kv.get("hid", "0") != "0" and f5_kv.get("vis") == "true", (
        f"Unexpected f5_info: {kv.get('f5_info')}"
    )
    f5_main_kv = dict(part.split("=", 1) for part in kv.get("f5_main", "").split(",") if "=" in part)
    assert f5_main_kv.get("hid", "0") != "0" and f5_main_kv.get("vis") == "false", (
        f"Expected f5 hidden at end of main(), got: {kv.get('f5_main')}"
    )
    f5_t05_kv = dict(part.split("=", 1) for part in kv.get("f5_t05", "").split(",") if "=" in part)
    assert f5_t05_kv.get("hid", "0") != "0" and f5_t05_kv.get("vis") == "true", (
        f"Expected f5 revealed at t=0.05s, got: {kv.get('f5_t05')}"
    )
    minimap_calls = kv.get("minimap_calls", "")
    assert "originalMinimap." in minimap_calls and "=true" in minimap_calls, (
        f"Expected originalMinimap.*=true in minimap_calls, got: {minimap_calls!r}"
    )
    for tpl in (
        "tpl_button",
        "tpl_h1",
        "tpl_BoxedTextBackgroundTemplate",
        "tpl_HeroPickMenuBackdrop",
        "tpl_CampaignRacePopup",
        "tpl_BigBnetTextArea",
    ):
        assert kv.get(tpl, "").startswith("ok("), f"Template {tpl} failed: {kv.get(tpl)}"
    assert kv.get("tpl_HumanBoardBackdrop") == "nil(hid=0)", (
        f"Expected HumanBoardBackdrop to return nil(hid=0), got: {kv.get('tpl_HumanBoardBackdrop')}"
    )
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

    def _parse_kv_fields(raw: str) -> dict[str, str]:
        return dict(p.split("=", 1) for p in raw.split(",") if "=" in p)

    for phase in ("VOTE", "BAN"):
        panel = kv.get(f"{phase.lower()}_draft_panel", "nil")
        if warmup_timeout and panel == "nil" and rstate.get("BanPhase") != phase:
            continue
        fields = _parse_kv_fields(panel)
        assert fields.get("hid", "0") != "0" and fields.get("vis") == "false", (
            f"Expected local draft panel to be hidden during {phase}, got: {panel}"
        )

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
    expected = "500/250/2,500/250/2,6,2,30,1000" if custom_settings else "250/125/1,250/125/1,7,3,29,18.75"
    assert kv.get("start_settings") == expected, f"Unexpected round settings: {kv.get('start_settings')}"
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
    assert int(chat_ui.get("bld_picks", "0")) >= 5, f"Expected >=5 building picks, got: {kv.get('chat_ui')}"
    assert int(chat_ui.get("perk_picks", "0")) >= 1, f"Expected >=1 perk pick, got: {kv.get('chat_ui')}"

    def _parse_ui_snap(raw: str) -> dict[str, dict[str, str]]:
        out: dict[str, dict[str, str]] = {}
        for seg in raw.split("|"):
            if "(" in seg and seg.endswith(")"):
                name, inner = seg[:-1].split("(", 1)
                out[name] = dict(p.split("=", 1) for p in inner.split(",") if "=" in p)
            elif "=" in seg:
                k, v = seg.split("=", 1)
                out[k] = {"val": v}
        return out

    w_ui = _parse_ui_snap(kv.get("warmup_ui", ""))
    assert w_ui.get("ready", {}).get("hid", "0") != "0" and float(w_ui.get("ready", {}).get("w", "0")) > 0, (
        f"Warmup UI ready invalid: {kv.get('warmup_ui')}"
    )

    b_ui = _parse_ui_snap(kv.get("ban_ui", ""))
    for k in ("vote", "skip"):
        assert b_ui.get(k, {}).get("hid", "0") != "0" and b_ui.get(k, {}).get("vis") == "true", (
            f"Ban UI {k} not visible/valid: {kv.get('ban_ui')}"
        )

    for k in ("ecc", "pA", "pB", "info", "chat"):
        m = _parse_kv_fields(kv.get(f"d2_{k}", ""))
        assert m.get("hid", "0") != "0" and m.get("vis") == "true" and float(m.get("w", "0")) > 0 and float(m.get("h", "0")) > 0, (
            f"2-pack Draft UI d2_{k} invalid: {kv.get(f'd2_{k}')}"
        )
    assert int(kv.get("d2_picks", "0")) >= 2, f"Expected >=2 visible Pick buttons in 2-pack draft: {kv.get('d2_picks')}"

    for k in ("ecc", "pA", "pB", "pC", "info", "chat"):
        m = _parse_kv_fields(kv.get(f"d3_{k}", ""))
        assert m.get("hid", "0") != "0" and m.get("vis") == "true" and float(m.get("w", "0")) > 0 and float(m.get("h", "0")) > 0, (
            f"3-pack Draft UI d3_{k} invalid: {kv.get(f'd3_{k}')}"
        )
    d3_ecc = _parse_kv_fields(kv.get("d3_ecc", ""))
    d3_chat = _parse_kv_fields(kv.get("d3_chat", ""))
    assert float(d3_ecc["w"]) <= 0.785, f"3-pack ECc exceeds 4:3 width budget: {d3_ecc}"
    assert float(d3_chat["w"]) <= 0.195, f"3-pack ChatBox too wide: {d3_chat}"
    assert int(kv.get("d3_picks", "0")) >= 3, f"Expected >=3 visible Pick buttons in 3-pack draft: {kv.get('d3_picks')}"

    p0_drafted = dict(part.split("=", 1) for part in kv.get("p0_drafted", "").split(",") if "=" in part)
    assert int(p0_drafted.get("bld", "0")) >= 8, f"Expected P0 drafted buildings >= 8: {kv.get('p0_drafted')}"
    assert int(p0_drafted.get("perk", "0")) >= 1, f"Expected P0 drafted perks >= 1: {kv.get('p0_drafted')}"
    assert p0_drafted.get("tech_ok") == "true", f"P0 drafted building tech not unlocked: {kv.get('p0_drafted')}"

    p0_built = dict(part.split("=", 1) for part in kv.get("p0_built", "").split(",") if "=" in part)
    assert p0_built.get("issued") == "true", f"P0 builder build order failed: {kv.get('p0_built')}"
    assert int(p0_built.get("struct_cnt", "0")) >= 1 and int(p0_built.get("match_cnt", "0")) >= 1, (
        f"P0 did not construct drafted building in Round 1: {kv.get('p0_built')}"
    )
    slots = kv.get("slots", "").split()
    if lobby_bots:
        assert "phase_send_chat.txt" not in phase_times and chat_ui["fallback"] == "false"
        assert kv.get("warmup_ai") == "3", f"Expected three visible AI labels: {kv.get('warmup_ai')}"
        assert {"0:P/U/W", "1:P/C/W", "6:P/C/E", "8:P/C/E"} <= set(slots), slots
        assert counts["W"] == counts["E"] == "2" and counts["ai"] == "3", counts
    else:
        assert "6:E/C/E" in slots, f"Expected East bot P6 outside the reserve: {slots}"
    assert "lzb=true" in kv.get("ai6_diag", ""), f"Expected P6 East AI lzb=true, got: {kv.get('ai6_diag')}"
    p6_built = _parse_kv_fields(kv.get("p6_built", ""))
    assert int(p6_built.get("peak_visible_drafted", "0")) >= 1, (
        f"East bot did not place a visible drafted structure in Round 1: {kv.get('p6_built')}"
    )
    scripted_ban = _parse_kv_fields(kv.get("scripted_ban", ""))
    assert scripted_ban.get("confirmed") == "true", f"Scripted frame clicks did not select and confirm a ban: {kv.get('scripted_ban')}"
    assert int(kv.get("u005_max_x", "-99999")) > -1900, (
        f"Necromancer u005 did not exit West gate (expected > -1900): {kv.get('u005_max_x')}"
    )
    assert int(kv.get("necro_cast", "0")) >= 1 and int(kv.get("necro_eff", "0")) >= 1, (
        f"Necromancer u005 did not cast A01Y: cast={kv.get('necro_cast')} eff={kv.get('necro_eff')}"
    )
    print("[PASS] WC3 1.31.1 Round 1 and East bot construction.")
    print("[PASS] Scripted ban confirmation, human construction, and staged Necromancer gate exit and A01Y cast.")


def run_unprobed_smoke(built_map: Path, *, mute_sound: bool = True, take_shot: bool = False) -> None:
    errors_dir = _PATHS.wc3_maps_dir.parent.parent / "Errors"
    errors_before = set(errors_dir.iterdir()) if errors_dir.is_dir() else set()
    log_before = _snapshot_logs()

    t_launch = time.monotonic()
    with _muted_wc3_preferences(mute_sound):
        proc = subprocess.Popen(
            [str(WC3_EXE), "-windowmode", "windowed", "-nowfpause", "-loadfile", str(built_map)],
            cwd=str(WC3_DIR),
        )
        print(f"[SMOKE] Launched unmodified {built_map.name} PID={proc.pid} (muted={mute_sound})")
        u32 = ctypes.WinDLL("user32", use_last_error=True)
        last_space = 0.0
        try:
            while time.monotonic() - t_launch < 35.0:
                elapsed = time.monotonic() - t_launch
                if proc.poll() is not None:
                    raise RuntimeError(f"Unmodified map WC3 exited early with code {proc.returncode}")
                if elapsed >= 15.0 and elapsed - last_space >= 2.0:
                    hwnd = _find_wc3_window(u32, proc.pid)
                    if hwnd:
                        u32.ShowWindow(hwnd, 9)
                        u32.SetForegroundWindow(hwnd)
                        u32.PostMessageW(hwnd, 0x0100, 0x20, 1)
                        u32.PostMessageW(hwnd, 0x0101, 0x20, 1 | 0xC0000000)
                        last_space = elapsed
                time.sleep(0.1)
            if take_shot:
                shot = (ARTIFACT_DIR or SHOT_DIR) / "cf_unprobed_smoke.png"
                shot.unlink(missing_ok=True)
                print(f"[SHOT] {shot}: {capture_wc3_window(shot, proc.pid)}")
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()

    errors_after = set(errors_dir.iterdir()) if errors_dir.is_dir() else set()
    new_crashes = sorted(p.name for p in (errors_after - errors_before))
    assert not new_crashes, f"New WC3 crash dumps detected: {new_crashes}"
    new_logs = _read_new_log_lines(log_before)
    if new_logs:
        print("=== UNPROBED SMOKE LOGS ===")
        for fname, lns in new_logs.items():
            print(f"[{fname}] ({len(lns)} lines)")
            for l in lns[:15]:
                print(" ", l)
    print(f"[SMOKE] {built_map.name}: process remained running for 35s with zero crash dumps.")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Live WC3 1.31.1 runtime test")
    ap.add_argument("--map", type=Path, help="Test this .w3x instead of the current build")
    ap.add_argument("--diag", action="store_true", help="Print baseline telemetry without asserting")
    ap.add_argument("--screenshots", action="store_true", help="Attempt window screenshots")
    ap.add_argument("--custom-settings", action="store_true", help="Choose custom resources and round rules on warmup")
    ap.add_argument("--lobby-bots", action="store_true", help="Start 2v2 with three computer slots and no -fill")
    ap.add_argument(
        "--warmup-timeout",
        action="store_true",
        help="Verify solo warmup timeout auto-advances to draft without kicking 24 players",
    )
    ap.add_argument(
        "--unprobed-smoke",
        action="store_true",
        help="Launch the unmodified .w3x for 35 seconds and check for process exit or crash dumps",
    )
    ap.add_argument(
        "--with-sound",
        action="store_true",
        help="Do not mute War3Preferences.txt sound settings during the WC3 launch",
    )
    args = ap.parse_args(argv)
    if args.custom_settings and (args.warmup_timeout or args.unprobed_smoke):
        ap.error("--custom-settings requires the full round probe")
    if args.lobby_bots and (args.warmup_timeout or args.unprobed_smoke):
        ap.error("--lobby-bots requires the full round probe")
    mute_sound = not args.with_sound
    built_map = args.map.expanduser().resolve() if args.map else find_built_map("main", paths=_PATHS)
    if not built_map.is_file():
        ap.error(f"map file not found: {built_map}")
    if not args.unprobed_smoke and built_map == TEST_MAP:
        ap.error(f"map path is reserved for the generated probe: {TEST_MAP}")
    print(f"[MAP] {built_map} SHA-256={file_sha256(built_map)}")
    if args.unprobed_smoke:
        run_unprobed_smoke(built_map, mute_sound=mute_sound, take_shot=args.screenshots)
        return 0
    try:
        build_probe_map(
            built_map, warmup_timeout=args.warmup_timeout, take_shots=args.screenshots,
            custom_settings=args.custom_settings,
            lobby_bots=args.lobby_bots,
        )
        lines, shots, new_logs, phase_times = run_live(
            take_shots=args.screenshots,
            mute_sound=mute_sound,
        )
        verify_lines(
            lines,
            new_logs,
            phase_times,
            diag_only=args.diag,
            warmup_timeout=args.warmup_timeout,
            custom_settings=args.custom_settings,
            lobby_bots=args.lobby_bots,
        )
        if shots:
            print("Saved screenshots:", [str(s) for s in shots])
        elif args.screenshots:
            desk = _current_desktop_name()
            detail = f" on desktop {desk!r}" if desk else ""
            print(
                f"[NOTE] No screenshots captured{detail}; run `python tools/live_test_131.py --screenshots` "
                "from a normal interactive Windows terminal to capture real PNGs to build/screenshots/."
            )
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
