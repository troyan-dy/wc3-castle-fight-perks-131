import json
from pathlib import Path
import sys
import unittest

from lupa.lua53 import LuaRuntime

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from ru_perks import translate_perks


class RussianPerksTests(unittest.TestCase):
    def test_all_cards_keep_their_icon_effect_and_reminder(self):
        names = json.loads((ROOT / "data/ru_perk_names.json").read_text("utf-8"))
        self.assertEqual(len(names), 76)
        self.assertEqual(len(set(names.values())), len(names))
        lua = LuaRuntime()
        for name, title in names.items():
            with self.subTest(name=name):
                source = f'''local function addWithIcon(...) return ... end
return addWithIcon("perk_17", "{name}",
    D("Positive", "Negative"),
    "icon.blp", 8, 999)'''
                key, actual, desc, icon, effect, ability = lua.execute(translate_perks(source))
                self.assertEqual((key, actual, icon, effect, ability), ("perk_17", title, "icon.blp", 8, 999))
                self.assertRegex(desc, "[а-я]")
                self.assertEqual(desc.count("|c"), desc.count("|r"))

    def test_vanilla_override_and_test_mode(self):
        source = '''local D = {}
D["perk_01"] = {
    name = "Arcane Overcharge",
    desc = "First "
        .. "second",
}
local function addWithIcon(id, name, desc, icon) return desc end
return D.perk_01, addWithIcon("perk_21", "Mercenary Draft",
    "Original",
    "icon.blp")'''
        card, desc = LuaRuntime().execute(translate_perks(source))
        self.assertEqual(card.name, "Избыток магии")
        self.assertIn("50%", card.desc)
        self.assertIn("Спасительный удар", desc)

    def test_menu_does_not_change_phase_names_or_sound_labels(self):
        source = '''if NewPerks_BanPhase == "BAN" then
    BlzFrameSetText(grid.confirm, "BAN")
    BlzFrameSetText(vote.skip, "SKIP BANS")
end
local sound=CreateSoundFromLabel("Silence",false,true,true,10,10)'''
        localized = translate_perks(source)
        self.assertIn('NewPerks_BanPhase == "BAN"', localized)
        self.assertIn('BlzFrameSetText(grid.confirm, "БАН")', localized)
        self.assertIn('BlzFrameSetText(vote.skip, "БЕЗ БАНОВ")', localized)
        self.assertIn('CreateSoundFromLabel("Silence"', localized)

    def test_dynamic_messages_keep_parameters_and_side_keys(self):
        source = '''local side = "enemy"
local rejection = string.format("God's Touch: not enough charges (need %d, have %d).", 7, 2)
return side, rejection'''
        localized = translate_perks(source)
        side, message = LuaRuntime().execute(localized)
        self.assertEqual(side, "enemy")
        self.assertEqual(message, "Длань бога. Нужно зарядов 7, в наличии 2.")
        self.assertEqual(translate_perks(localized), localized)
