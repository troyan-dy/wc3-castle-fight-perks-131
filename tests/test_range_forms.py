"""Check the unit, morph and upgrade records as a single in-game effect."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from downgrade_formats import sanitize_objmods_for_131
from lua_compat import build_unit_meta_table
from mpq_archive import MPQArchive
from project_config import import_wc3mcp_modules, load_paths
from range_forms import add_range_forms


class RangeFormTests(unittest.TestCase):
    def test_combat_forms_have_their_original_stats_and_matching_upgrades(self):
        paths = load_paths()
        if not paths.base_map.exists():
            self.skipTest("Base map not present")
        import_wc3mcp_modules()
        from wc3mcp.formats import objmods

        archive = MPQArchive.open(paths.base_map)
        units = archive.read("war3map.w3u")
        meta = build_unit_meta_table(paths.unit_meta_json, units)
        files = {f"war3map.{ext}": archive.read(f"war3map.{ext}") for ext in ("w3u", "w3a")}
        lua = archive.read("war3map.lua").decode("utf-8", "replace").replace("\r\n", "\n")
        add_range_forms(files, files, lua, meta)

        def records(ext):
            data = objmods.parse(files[f"war3map.{ext}"], levels=ext != "w3u")
            result = {(r.new_id if r.new_id != bytes(4) else r.base_id).decode(): r
                      for r in data.original + data.custom}
            self.assertEqual(len(result), len(data.original) + len(data.custom))
            return result

        def fields(record):
            return {m.id: m.value for m in record.mods}

        types, abilities, upgrades = records("w3u"), records("w3a"), records("w3q")
        steps = {}
        fixed = {}
        for form, unit in types.items():
            if not form.startswith("v"):
                continue
            change = fields(abilities["Q" + form[1:]])
            self.assertEqual(change[b"Eme1"], form)
            code = change[b"Emeu"]
            original = types[code]
            self.assertEqual(unit.base_id, original.base_id)
            stats = fields(unit)
            self.assertEqual(stats[b"ua1r"], stats[b"ua2r"])
            for key, value in fields(original).items():
                if key not in (b"ua1r", b"ua2r", b"upgr"):
                    self.assertEqual(stats[key], value, (code, form, key))
            if not stats.get(b"upgr"):
                fixed.setdefault(code, set()).add(stats[b"ua1r"])
                continue
            back = fields(abilities["K" + form[1:]])
            self.assertEqual((back[b"Eme1"], back[b"Emeu"]), (code, form))
            tech = upgrades[stats[b"upgr"]]
            self.assertEqual(tech.base_id, b"Rhri")
            self.assertEqual(fields(tech)[b"glvl"], 70)
            steps.setdefault(code, set()).add(fields(tech)[b"gba1"])
        self.assertEqual(steps["u005"], {100})
        self.assertEqual(steps["h9M0"], {20})
        for twin in ("n02K", "n02L"):
            self.assertEqual(steps[twin], {20, 100})
        self.assertIn(90, fixed["h7FH"])
        self.assertTrue({550, 1100} <= fixed["u9MW"])

    def test_icons_use_available_131_assets(self):
        import_wc3mcp_modules()
        from wc3mcp.formats import objmods

        abilities = objmods.ObjectMods(version=2, levels=True)
        for code, icon in [(b"A0R3", "BTNScoutTower"), (b"A9MF", "BTNFlameStrike")]:
            art = objmods.Mod(b"aart", objmods.STRING, icon + ".blp")
            abilities.custom.append(objmods.ObjectEntry(b"ANcl", code, [art]))
        result = sanitize_objmods_for_131(objmods.serialize(abilities), "w3a")
        self.assertEqual([u.mods[0].value for u in objmods.parse(result, levels=True).custom],
                         ["BTNHumanWatchTower.blp", "BTNWallOfFire.blp"])
