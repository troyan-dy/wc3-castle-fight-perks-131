"""Verify live test artifact selection and Warcraft log collection without launching the game."""
from __future__ import annotations

from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import live_test_131 as live


class LiveTestTests(unittest.TestCase):
    def test_window_lookup_skips_another_warcraft_process(self) -> None:
        u32 = Mock()
        u32.FindWindowExW.side_effect = [100, 200]

        def find_owner(hwnd, owner):
            owner._obj.value = {100: 42, 200: 84}[hwnd]
            return 7

        u32.GetWindowThreadProcessId.side_effect = find_owner

        self.assertEqual(live._find_wc3_window(u32, 84), 200)
        u32.FindWindowExW.assert_called_with(None, 100, None, "Warcraft III")

    def test_smoke_selects_the_exact_map_and_prints_its_sha256(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "Castle Fight.w3x"
            path.write_bytes(b"abc")
            output = StringIO()
            with patch.object(live, "run_unprobed_smoke") as launch, redirect_stdout(output):
                result = live.main(["--map", str(path), "--unprobed-smoke", "--screenshots"])

        self.assertEqual(result, 0)
        launch.assert_called_once_with(path.resolve(), mute_sound=True, take_shot=True)
        self.assertIn("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad", output.getvalue())

    def test_collects_same_size_replacement_and_appended_log_entries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log_dir = Path(tmp)
            frame_log = log_dir / "FramedefErrors.log"
            game_log = log_dir / "War3Log.txt"
            frame_log.write_bytes(b"old frame error\n")
            game_log.write_bytes(b"old session\n")
            with patch.object(live, "JASS_LOGS", log_dir):
                before = live._snapshot_logs()
                frame_log.write_bytes(b"new frame error\n")
                game_log.write_bytes(b"old session\nnew session\n")
                lines = live._read_new_log_lines(before)

        self.assertEqual(lines, {
            "FramedefErrors.log": ["new frame error"],
            "War3Log.txt": ["new session"],
        })
