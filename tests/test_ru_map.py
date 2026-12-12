import json
from pathlib import Path
import re
import sys
import unittest

from lupa.lua53 import LuaRuntime
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from ru_map import bot_names, translate_lua
from project_config import import_wc3mcp_modules


def wurst(text: str) -> str:
    data = bytes(b ^ ((99 + j * 131) & 255) for j, b in enumerate(text.encode(), 1))
    return f'_c(99,"{data.hex()}")'


class RussianMapTests(unittest.TestCase):
    def test_bot_commands_keep_english_search_terms(self):
        import_wc3mcp_modules()
        from wc3mcp.formats import objmods

        unit = objmods.ObjectEntry(b"ebal", b"e005", mods=[
            objmods.Mod(b"unam", objmods.STRING, "Ballista"),
        ])
        aliases = bot_names(objmods.serialize(objmods.ObjectMods(version=2, custom=[unit])))
        source = '''
local _h = {}
function hb(esb,fsb,gsb) return fsb end
local qpc = {HGb = 0x65303035, mzb = "Башня", fHb = "Баллиста"}
return hb(opc,qpc.mzb,qpc), hb(opc,qpc.fHb,qpc), qpc.fHb'''
        result = LuaRuntime().execute(translate_lua(source, "Test", aliases=aliases))
        self.assertEqual(result, ("Башня", "Ballista", "Баллиста"))

    def test_bot_help_examples_use_english_build_commands(self):
        source = '''
local _h = {}
function hb(esb,fsb,gsb) return fsb end
local wig = {[250] = {qzb=1, HGb=2, mzb="Пруд рептилий", fHb="Драконья черепаха"}}
wig[267]=wig[250].mzb
wig[272]=wig[250].mzb
wig[275]=wig[250].fHb
return "bandit build "..wig[267].." -f", wig[272], wig[275], wig[250].mzb'''
        aliases = {1: "Reptile Pool", 2: "Dragon Turtle"}
        commands = LuaRuntime().execute(translate_lua(source, "Test", aliases=aliases))
        self.assertEqual(commands, ("bandit build Reptile Pool -f", "Reptile Pool", "Dragon Turtle", "Пруд рептилий"))

    def test_first_is_a_bot_keyword_and_a_translated_race_placement(self):
        first = wurst("first")
        source = f'local lYe={first}\nlocal keywords={{"rescue",{first}}}\nreturn keywords[2],lYe'
        lua = LuaRuntime()
        lua.execute('function _c() return "first" end')
        self.assertEqual(lua.execute(translate_lua(source, "Test")), ("first", "первое"))

    def test_player_labels_and_internal_strings(self):
        order = wurst("air")
        command = wurst("-fill1")
        ready = wurst("I'm ready")
        source = f'local DFb={order}\nreturn DFb,{order},{command},{ready},"Main Castle","perk_01"'
        translated = translate_lua(source, "Test")
        self.assertIn(order, translated)
        self.assertIn(command, translated)
        lua = LuaRuntime()
        lua.execute("function _c(_, s) return s end")
        result = lua.execute(translated)
        self.assertEqual(result[0], "воздух")
        self.assertEqual(result[3:], ("Я готов", "Главный замок", "perk_01"))

    def test_winner_letters_are_valid_utf8(self):
        source = '''local letters = "WEST" .. " WINS"
local chars = {}
for i = 1, #letters do
                local ch = letters:sub(i, i)
    table.insert(chars, ch)
end
return table.concat(chars, "|")'''
        self.assertEqual(LuaRuntime().execute(translate_lua(source, "Test")), "|".join("ЗАПАД ПОБЕЖДАЕТ"))

    def test_perk_guide_matches_the_cards(self):
        names = json.loads((ROOT / "data/ru_perk_names.json").read_text("utf-8"))
        guide = (ROOT / "docs/PERKS.md").read_text("utf-8")
        rows = re.findall(r"!\[\]\((media/perks/perk_\d+\.png)\) \| \*\*(.+?)\*\*<br>([^|]+) \|", guide)
        self.assertEqual(len(rows), len(names))
        self.assertEqual({en: ru for _, ru, en in rows}, names)
        icons = set()
        for path, _, name in rows:
            with self.subTest(perk=name), Image.open(ROOT / "docs" / path) as image:
                self.assertEqual((image.format, image.size), ("PNG", (64, 64)))
                icons.add(image.convert("RGB").tobytes())
        self.assertEqual(len(icons), len(names))

    def test_messages_keep_format_arguments(self):
        messages = json.loads((ROOT / "data/ru_messages.json").read_text("utf-8"))
        args = re.compile(r"%[.0-9]*[dfs]")
        for source, translation in messages.items():
            self.assertEqual(args.findall(source), args.findall(translation), source)
