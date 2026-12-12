"""Russian object text must preserve game data and Warcraft formatting."""
from __future__ import annotations

from pathlib import Path
import re
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ru_objects
from project_config import import_wc3mcp_modules


class RussianObjectTests(unittest.TestCase):
    def test_wts_ids_hotkeys_and_colors(self) -> None:
        source = (
            "STRING 12\r\n{\r\nMain Castle\r\n}\r\n\r\n"
            "STRING 13\r\n{\r\nQ\r\n}\r\n"
            "STRING 14\r\n{\r\n|cffFFFF80Cooldown: |r2.25|nYour Builder (|Cfffed312F8|R)\r\n}\r\n"
        )
        expected = (
            source.replace("Main Castle", "Главный замок")
            .replace("Cooldown:", "Перезарядка:")
            .replace("Your Builder", "Ваш строитель")
        )
        self.assertEqual(ru_objects.translate_wts(source.encode()), expected.encode())

    def test_numbers_come_from_each_tooltip(self) -> None:
        raw = b"STRING 7\n{\n15% chance to evade an attack|n2.5% chance to evade an attack\n}\n"
        self.assertEqual(
            ru_objects.translate_wts(raw).decode(),
            "STRING 7\n{\nШанс уклонения 15%|nШанс уклонения 2.5%\n}\n",
        )

    def test_skin_leaves_font_paths_and_keys_in_place(self) -> None:
        raw = b"[CustomSkin]\r\nMasterFont=Gold\r\n[Errors]\r\nGold=|c00ffdc00Gold|r\r\n"
        self.assertEqual(
            ru_objects.translate_skin(raw).decode(),
            "[CustomSkin]\r\nMasterFont=Gold\r\n[Errors]\r\nGold=|c00ffdc00Золото|r\r\n",
        )

    def test_perk_tooltips_follow_the_effects_in_v1023(self) -> None:
        import_wc3mcp_modules()
        from wc3mcp.formats import objmods

        cases = [
            (b"A580", b"aub1", ". 20% Shadow Deal chance doubles the gold received.", "15%"),
            (b"A581", b"aub1", ". 20% Shadow Deal chance doubles the lumber received.", "15%"),
            (b"B78S", b"fube", "Cannot cast ordinary active spells for 10 seconds.", "12 сек."),
            (b"Bxxx", b"fube", "Cannot cast ordinary active spells for 10 seconds.", "10 сек."),
            (b"B608", b"fube", "Insufficient lumber cancels only that spawn", "без бонуса"),
            (b"B40k", b"fube", "No legendaries on the field yet", "легендарных зданий"),
            (b"B70a", b"fube", "for each same-type structure you own.", "после первого"),
        ]
        for code, field, source, expected in cases:
            with self.subTest(object_id=code):
                ability = field == b"aub1"
                mod = objmods.Mod(field, objmods.STRING, source)
                entry = objmods.ObjectEntry(b"ANcl" if ability else b"Bblo", code, mods=[mod])
                om = objmods.ObjectMods(version=2, custom=[entry])
                ru_objects.translate_objects(om, "w3a" if ability else "w3h")
                self.assertIn(expected, mod.value)

    def test_only_localize_display_fields(self) -> None:
        import_wc3mcp_modules()
        from wc3mcp.formats import objmods

        entry = objmods.ObjectEntry(b"hfoo", mods=[
            objmods.Mod(b"utip", objmods.STRING, "Trains Footman"),
            objmods.Mod(b"uhot", objmods.STRING, "Q"),
            objmods.Mod(b"umdl", objmods.STRING, "Footman"),
            objmods.Mod(b"ua1t", objmods.STRING, "normal"),
            objmods.Mod(b"ugol", objmods.INT, 125),
        ])
        om = objmods.ObjectMods(version=2, original=[entry])
        ru_objects.translate_objects(om, "w3u")
        first = objmods.serialize(om)
        ru_objects.translate_objects(om, "w3u")
        self.assertEqual(objmods.serialize(om), first)
        parsed = objmods.parse(first, levels=False)
        self.assertEqual({m.id: m.value for m in parsed.original[0].mods}, {
            b"utip": "Обучение: пехотинец",
            b"unam": "Пехотинец",
            b"uhot": "Q",
            b"umdl": "Footman",
            b"ua1t": "normal",
            b"ugol": 125,
        })

    def test_grand_alliance_buff_shows_rank_and_all_five_bonuses(self) -> None:
        import_wc3mcp_modules()
        from wc3mcp.formats import objmods

        bonuses = (
            "(1) +5% damage; +10% attack speed.|n(2) +20% maximum health.|n"
            "(3) Income +5 at 5m; +10 at 15m.|n(4) Extra Alliance unit each minute.|n"
            "(5) Wilderness on each spawn."
        )
        buff = objmods.ObjectEntry(b"Bblo", b"B72E", mods=[
            objmods.Mod(b"ftip", objmods.STRING, "Grand Alliance - Rank 5"),
            objmods.Mod(b"fube", objmods.STRING, bonuses),
        ])
        om = objmods.ObjectMods(version=2, custom=[buff])
        ru_objects.translate_objects(om, "w3h")
        parsed = objmods.parse(objmods.serialize(om), levels=False)
        visible = {m.id: m.value.partition(",")[0] for m in parsed.custom[0].mods}
        self.assertEqual(visible[b"ftip"], "Великий Альянс · ранг 5")
        self.assertEqual(len(visible[b"fube"].split("|n")), 5)
        self.assertEqual(re.findall(r"\d+", visible[b"fube"]), re.findall(r"\d+", bonuses))
        self.assertIn("Сила природы", visible[b"fube"])

    def test_translations_preserve_placeholders_and_object_references(self) -> None:
        tokens = re.compile(r"<[^>]+>|#|%")
        for source, translation in ru_objects._CATALOG.items():
            self.assertEqual(tokens.findall(source), tokens.findall(translation), source)
