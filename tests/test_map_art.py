import io
from pathlib import Path
import sys
import unittest

from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from build_map import map_art
from project_config import SemVer, import_wc3mcp_modules


def decode_preview(raw):
    with Image.open(io.BytesIO(raw)) as image:
        return image.convert("RGB")


class MapArtTests(unittest.TestCase):
    def test_only_future_versions_change_the_preview_and_loading_screen(self):
        data = ROOT / "data"
        original = map_art(data, SemVer(1, 6, 1))
        self.assertEqual(original, map_art(data, SemVer(1, 6, 0)))
        first = map_art(data, SemVer(1, 6, 2))
        second = map_art(data, SemVer(1, 6, 3))
        self.assertEqual(first, map_art(data, SemVer(1, 6, 2)))
        blp, _ = import_wc3mcp_modules()
        screens = {
            "war3mapPreview.tga": (decode_preview, (0, 205, 256, 256)),
            "FullScreen.blp": (blp.decode, (768, 864, 1024, 1024)),
        }
        self.assertEqual({key for key in original if original[key] != first[key]}, set(screens))
        for key, (decode, bounds) in screens.items():
            with self.subTest(key=key):
                stamped = decode(first[key]).convert("RGB")
                for other in (original, second):
                    diff = ImageChops.difference(stamped, decode(other[key]).convert("RGB"))
                    self.assertIsNotNone(diff.getbbox())
                    diff.paste((0, 0, 0), bounds)
                    self.assertIsNone(diff.getbbox())
