"""Automated live runtime test + screenshots of CastleFight_Perks_131 in WC3 1.31.1."""
from __future__ import annotations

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


PROBE_LUA = r"""
-- BEGIN LIVE 1.31.1 DIAGNOSTIC PROBE
do
    local __probe_errors = {}
    local __probe_main_ok = false
    local __probe_main_err = ""
    local __probe_frame_ok = false

    local function __probe_record_err(where, err)
        if #__probe_errors < 20 then
            __probe_errors[#__probe_errors + 1] = where .. ": " .. tostring(err)
        end
    end

    local __orig_TimerStart = TimerStart
    function TimerStart(whichTimer, timeout, periodic, handlerFunc)
        if type(handlerFunc) == "function" then
            local orig = handlerFunc
            handlerFunc = function(...)
                local ok, res = xpcall(orig, function(e)
                    if debug and debug.traceback then return debug.traceback(tostring(e), 2) end
                    return tostring(e)
                end, ...)
                if not ok then __probe_record_err("Timer", res) end
                return res
            end
        end
        return __orig_TimerStart(whichTimer, timeout, periodic, handlerFunc)
    end

    local __orig_TriggerAddAction = TriggerAddAction
    function TriggerAddAction(whichTrigger, actionFunc)
        if type(actionFunc) == "function" then
            local orig = actionFunc
            actionFunc = function(...)
                local ok, res = xpcall(orig, function(e)
                    if debug and debug.traceback then return debug.traceback(tostring(e), 2) end
                    return tostring(e)
                end, ...)
                if not ok then __probe_record_err("TriggerAction", res) end
                return res
            end
        end
        return __orig_TriggerAddAction(whichTrigger, actionFunc)
    end

    local __orig_main = main
    function main()
        local ok, err = xpcall(__orig_main, function(e)
            if debug and debug.traceback then return debug.traceback(tostring(e), 2) end
            return tostring(e)
        end)
        __probe_main_ok = ok
        __probe_main_err = ok and "" or tostring(err)
        if not ok then
            __probe_record_err("main", __probe_main_err)
        end

        local function write_marker(fname)
            PreloadGenClear()
            PreloadGenStart()
            Preload("shot=" .. fname)
            PreloadGenEnd("cfperks_test\\" .. fname)
        end

        local elapsed = 0
        local t = CreateTimer()
        __orig_TimerStart(t, 1.0, true, function()
            elapsed = elapsed + 1
            if elapsed == 1 then
                local ui = BlzGetOriginFrame(ORIGIN_FRAME_GAME_UI, 0)
                if ui ~= nil then
                    local okF, fh = pcall(BlzCreateFrame, "BoxedTextBackgroundTemplate", ui, 0, 999)
                    if okF and fh ~= nil then
                        __probe_frame_ok = true
                        BlzFrameSetVisible(fh, false)
                    end
                end
            elseif elapsed == 2 then
                local sl = GetPlayerStartLocation(Player(0))
                PanCameraToTimedForPlayer(Player(0), GetStartLocationX(sl), GetStartLocationY(sl), 0.0)
                local sg = CreateGroup()
                GroupEnumUnitsOfPlayer(sg, Player(0), nil)
                local firstU = FirstOfGroup(sg)
                if firstU ~= nil then
                    SelectUnitForPlayerSingle(firstU, Player(0))
                end
                DestroyGroup(sg)
                write_marker("shot_early.txt")
            elseif elapsed == 6 then
                write_marker("shot_perks.txt")
            elseif elapsed == 12 then
                write_marker("shot_mid.txt")
            elseif elapsed >= 14 then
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

                local hfoo = FourCC("hfoo")
                local hkni = FourCC("hkni")
                local hcas = FourCC("hcas")
                PreloadGenClear()
                PreloadGenStart()
                Preload("main_ok=" .. tostring(__probe_main_ok))
                Preload("main_err=" .. string.gsub(__probe_main_err, "[\r\n\"]", " "))
                Preload("err_count=" .. tostring(#__probe_errors))
                for i, e in ipairs(__probe_errors) do
                    Preload("err_" .. i .. "=" .. string.gsub(e, "[\r\n\"]", " "))
                end
                Preload("frame_boxed_ok=" .. tostring(__probe_frame_ok))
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
-- END LIVE 1.31.1 DIAGNOSTIC PROBE
"""


def build_probe_map() -> Path:
    built_map = find_built_map("main", paths=_PATHS)
    arch = ma.MPQArchive.open(built_map)
    lua = arch.read("war3map.lua").decode("utf-8", "replace")
    probed_lua = lua + "\n" + PROBE_LUA.strip() + "\n"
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


def run_live() -> tuple[list[str], list[Path], dict[str, list[str]]]:
    CMD_DATA.mkdir(parents=True, exist_ok=True)
    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    for fn, png_name in SHOT_MARKERS:
        (CMD_DATA / fn).unlink(missing_ok=True)
        (SHOT_DIR / png_name).unlink(missing_ok=True)
        if ARTIFACT_DIR is not None:
            (ARTIFACT_DIR / png_name).unlink(missing_ok=True)
    (SHOT_DIR / "cf_loading.png").unlink(missing_ok=True)
    RESULT_FILE.unlink(missing_ok=True)

    log_before = _snapshot_log_sizes()
    proc = subprocess.Popen(
        [str(WC3_EXE), "-windowmode", "windowed", "-nowfpause", "-loadfile", str(TEST_MAP)],
        cwd=str(WC3_DIR),
    )
    print(f"[RUN] Launched WC3 1.31.1 PID={proc.pid}")
    u32 = ctypes.WinDLL("user32", use_last_error=True)
    t0 = time.time()
    last_space = 0.0
    took_loading = False
    taken: set[str] = set()
    saved_shots: list[Path] = []
    try:
        while time.time() - t0 < 120:
            elapsed = time.time() - t0
            if not took_loading and elapsed > 2.5 and u32.FindWindowW(None, "Warcraft III"):
                took_loading = True
                lp = SHOT_DIR / "cf_loading.png"
                how = capture_wc3_window(lp)
                if lp.is_file():
                    saved_shots.append(lp)
                    print(f"[SHOT] cf_loading.png via {how} -> {lp.stat().st_size}B")
            for marker, png_name in SHOT_MARKERS:
                mp = CMD_DATA / marker
                if marker not in taken and mp.is_file() and mp.stat().st_size > 0:
                    taken.add(marker)
                    out_png = SHOT_DIR / png_name
                    how = capture_wc3_window(out_png)
                    if out_png.is_file():
                        if ARTIFACT_DIR is not None:
                            art = ARTIFACT_DIR / png_name
                            shutil.copy2(out_png, art)
                            saved_shots.append(art)
                        else:
                            saved_shots.append(out_png)
                        print(f"[SHOT] {png_name} via {how} -> {out_png.stat().st_size}B")
                    else:
                        print(f"[SHOT] {png_name} FAILED: {how}")
            if RESULT_FILE.is_file() and RESULT_FILE.stat().st_size > 0:
                time.sleep(0.4)
                break
            if proc.poll() is not None:
                raise RuntimeError(f"WC3 exited early with code {proc.returncode}")
            if elapsed > 6 and elapsed - last_space > 3.5 and len(taken) == 0:
                hwnd = u32.FindWindowW(None, "Warcraft III")
                if hwnd:
                    u32.ShowWindow(hwnd, 9)
                    u32.SetForegroundWindow(hwnd)
                    u32.PostMessageW(hwnd, 0x0100, 0x20, 1)
                    u32.PostMessageW(hwnd, 0x0101, 0x20, 1 | 0xC0000000)
                    last_space = elapsed
            time.sleep(0.25)
        else:
            raise TimeoutError("Timed out waiting 120s for cfperks_test\\result.txt")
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
    return lines, saved_shots, new_logs


def verify_lines(lines: list[str], new_logs: dict[str, list[str]]) -> None:
    print("=== LIVE WC3 1.31.1 TELEMETRY ===")
    for l in lines:
        print(" ", l)
    if new_logs:
        print("=== NEW WC3 LOG LINES ===")
        for fname, lns in new_logs.items():
            print(f"[{fname}] ({len(lns)} lines)")
            for l in lns[:30]:
                print(" ", l)

    kv = dict(l.split("=", 1) for l in lines if "=" in l)
    assert kv.get("main_ok") == "true", f"main() failed: {kv.get('main_err')}"
    assert kv.get("err_count") == "0", f"Runtime Lua errors detected: {[l for l in lines if l.startswith('err_')]}"
    assert kv.get("frame_boxed_ok") == "true", "BoxedTextBackgroundTemplate returned nil"
    assert kv.get("subanim_ok") == "true", "SUBANIM_TYPE_ALTERNATE is nil"
    assert kv.get("perks_table_ok") == "true", "NewPerks_UnitTier missing"
    assert kv.get("cost_hfoo") == "0/0/20", f"Unexpected hfoo cost: {kv.get('cost_hfoo')}"
    assert kv.get("cost_hkni") == "245/60/40", f"Unexpected hkni cost: {kv.get('cost_hkni')}"
    assert kv.get("blz_hcas") == "1065", f"Unexpected hcas gold cost: {kv.get('blz_hcas')}"
    print("[PASS] Live WC3 1.31.1 telemetry assertions passed!")


def main() -> int:
    try:
        build_probe_map()
        lines, shots, new_logs = run_live()
        verify_lines(lines, new_logs)
        print("Saved screenshots:", [str(s) for s in shots])
        return 0
    finally:
        TEST_MAP.unlink(missing_ok=True)
        for fn, _ in SHOT_MARKERS:
            (CMD_DATA / fn).unlink(missing_ok=True)
        RESULT_FILE.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
