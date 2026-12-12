"""Unit tests for binary format downgraders (synthetic + base map verification)."""
from __future__ import annotations

import io
import struct
import sys
from types import SimpleNamespace
import unittest
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import downgrade_formats as dfmt
import mpq_archive as ma
from project_config import import_wc3mcp_modules, load_paths


def _make_synthetic_w3i_v31() -> bytes:
    w = dfmt._BinWriter()
    w.pack("iii", 31, 42, 6117)
    w.pack("4i", 2, 0, 4, 23556)
    for s in ("Map Title", "Author", "Desc", "2,4,6"):
        w.cstr(s)
    w.pack("8f", *([0.0] * 8))
    w.pack("4i", 1, 2, 3, 4)
    w.pack("iiIB", 100, 56, 0x2DC68, ord("A"))
    w.pack("i", -1)
    for s in ("LoadingScreen.mdx", "", "", ""):
        w.cstr(s)
    w.pack("i", 0)
    for s in ("", "", "", ""):
        w.cstr(s)
    w.pack("ifff", 0, 3000.0, 5000.0, 0.5)
    w.raw(b"\x00\x00\x00\xff" + b"\x00\x00\x00\x00")
    w.cstr("")
    w.pack("B", 0)
    w.raw(b"\xff\xff\xff\xff")
    w.pack("iii", 1, 1, 1)  # script_language=1, supported_modes=1, game_data_version=1
    w.pack("i", 1)  # 1 player
    w.pack("iiiI", 0, 1, 4, 1)
    w.cstr("Player 1")
    w.pack("ffIIII", 100.0, 200.0, 0, 0, 0, 0)
    w.pack("i", 1)  # 1 force
    w.pack("II", 1, 1)
    w.cstr("Force 1")
    w.raw(b"\x00" * 16)
    return w.getvalue()


def _make_synthetic_w3e_v12() -> bytes:
    w = dfmt._BinWriter()
    w.raw(b"W3E!")
    w.pack("iBi", 12, ord("A"), 1)
    w.pack("i", 1)
    w.raw(b"Zdtr")
    w.pack("i", 1)
    w.raw(b"CAgr")
    w.pack("iiff", 2, 2, -128.0, -128.0)
    # 4 corners: (h, water, tex|(flags<<6), var, cliff)
    for i in range(4):
        tex_word = (i & 0xF) | (0b0101 << 6)
        w.pack("hHHBB", 8192 + i, 0x2000, tex_word, 3, 0x12)
    return w.getvalue()


def _make_synthetic_doo_with_skin() -> bytes:
    w = dfmt._BinWriter()
    w.raw(b"W3do")
    w.pack("iii", 8, 11, 1)
    w.raw(b"ZPsh")
    w.pack("i", 0)
    w.pack("7f", 1.0, 2.0, 3.0, 0.5, 1.0, 1.0, 1.0)
    w.raw(b"ZPsh")  # skin_id
    w.pack("BBii", 2, 100, -1, 0)
    w.pack("i", 77)
    w.pack("ii", 0, 0)
    return w.getvalue()


def _make_synthetic_objmods_v3(levels: bool) -> bytes:
    w = dfmt._BinWriter()
    w.pack("i", 3)
    # original: 1 entry, custom: 0 entries
    w.pack("i", 1)
    w.raw(b"hfoo" + b"\x00\x00\x00\x00")
    w.pack("iii", 1, 0, 1)  # sets=1, set_flag=0, n_mods=1
    w.raw(b"ugol")
    w.pack("i", 0)  # INT
    if levels:
        w.pack("ii", 1, 0)
    w.pack("i", 135)
    w.raw(b"\x00\x00\x00\x00")
    w.pack("i", 0)
    return w.getvalue()


class DowngradeFormatsTests(unittest.TestCase):
    def test_w3i_v31_to_v28(self) -> None:
        out = dfmt.downgrade_w3i_v31_to_v28(_make_synthetic_w3i_v31(), new_title="CF 1.31")
        parsed = dfmt.parse_w3i(out)
        self.assertEqual(parsed.version, 28)
        self.assertEqual(parsed.game_version, [1, 31, 1, 12164])
        self.assertEqual(parsed.script_language, 1)
        self.assertEqual(parsed.flags, 0xDC68)
        self.assertEqual(parsed.name, "CF 1.31")
        self.assertEqual(len(parsed.players), 1)
        self.assertEqual(len(parsed.forces), 1)

    def test_w3e_v12_to_v11(self) -> None:
        import_wc3mcp_modules()
        from wc3mcp.formats import w3e as w3e_mod

        out = dfmt.downgrade_w3e_v12_to_v11(_make_synthetic_w3e_v12())
        t = w3e_mod.parse(out)
        self.assertEqual(t.version, 11)
        self.assertEqual(len(t.heights), 4)
        for i in range(4):
            c = w3e_mod.corner(t, i % 2, i // 2)
            self.assertEqual(c["texture"], i)
            self.assertTrue(c["ramp"])
            self.assertFalse(c["blight"])
            self.assertTrue(c["water"])
            self.assertFalse(c["boundary"])

    def test_doo_strip_skin(self) -> None:
        out = dfmt.downgrade_doo_remove_skin(_make_synthetic_doo_with_skin())
        self.assertEqual(len(out), 16 + 50 + 8)
        ver, subver, n_special, items = dfmt.parse_doo_50b(out)
        self.assertEqual((ver, subver, n_special), (8, 11, 0))
        self.assertEqual(items, [(b"ZPsh", 77)])

    def test_objmods_v3_to_v2(self) -> None:
        import_wc3mcp_modules()
        from wc3mcp.formats import objmods

        for levels in (False, True):
            out = dfmt.downgrade_objmods_v3_to_v2(_make_synthetic_objmods_v3(levels), levels=levels)
            parsed = objmods.parse(out, levels=levels)
            self.assertEqual(parsed.version, 2)
            self.assertEqual(len(parsed.original), 1)
            self.assertEqual(parsed.original[0].mods[0].value, 135)

    def test_real_base_map_downgrades(self) -> None:
        paths = load_paths()
        if not paths.base_map.is_file():
            self.skipTest("Base map not present")
        arch = ma.MPQArchive.open(paths.base_map)
        import_wc3mcp_modules()
        from wc3mcp.formats import mdx as mdx_mod, objmods, w3e as w3e_mod

        w3i_out = dfmt.downgrade_w3i_v31_to_v28(arch.read("war3map.w3i"), "Castle Fight: Perks 1.31 v1.0.0")
        w3i_parsed = dfmt.parse_w3i(w3i_out)
        self.assertEqual(w3i_parsed.version, 28)
        self.assertEqual(w3i_parsed.script_language, 1)

        w3e_out = dfmt.downgrade_w3e_v12_to_v11(arch.read("war3map.w3e"))
        self.assertEqual(w3e_mod.parse(w3e_out).version, 11)

        doo_out = dfmt.downgrade_doo_remove_skin(arch.read("war3map.doo"))
        _, _, _, doo_items = dfmt.parse_doo_50b(doo_out)
        self.assertEqual(len(doo_items), 1780)

        for ext in ("w3u", "w3t", "w3b", "w3d", "w3a", "w3h"):
            om_out = dfmt.downgrade_objmods_v3_to_v2(
                arch.read(f"war3map.{ext}"),
                levels=(ext in dfmt.LEVEL_OBJ_EXTS),
            )
            parsed = objmods.parse(om_out, levels=(ext in dfmt.LEVEL_OBJ_EXTS))
            self.assertEqual(parsed.version, 2)
            self.assertEqual(parsed.trailing, b"")

        for nm in (r"war3mapImported\Storm.mdx", r"war3mapImported\CC_CrystalFreeze.mdx"):
            mdx_out = dfmt.downgrade_mdx_to_800(arch.read(nm))
            self.assertEqual(dfmt.get_mdx_version(mdx_out), 800)
            self.assertEqual(mdx_mod.parse(mdx_out)["version"], 800)

    def test_sanitize_objmods_for_131(self) -> None:
        import_wc3mcp_modules()
        from wc3mcp.formats import objmods

        w = dfmt._BinWriter()
        w.pack("i", 2)
        w.pack("i", 0)
        w.pack("i", 2)  # 2 custom abilities: AIss->AIsr, Aosp->ACev + Eev1=0.0
        # Entry 1: AIss -> AIsr with wurs stripped and .dds -> .blp
        w.raw(b"AIss" + b"A001")
        w.pack("i", 3)
        for mid, vt, val in ((b"wurs", 0, 7), (b"isr2", 2, 0.5), (b"aart", 3, r"war3mapImported\Icon.dds")):
            w.raw(mid)
            w.pack("iii", vt, 1 if mid == b"isr2" else 0, 2 if mid == b"isr2" else 0)
            if vt == 0:
                w.pack("i", val)
            elif vt == 2:
                w.pack("f", val)
            else:
                w.cstr(val)
            w.raw(b"\x00\x00\x00\x00")
        # Entry 2: Aosp -> ACev gets Eev1=0.0 added
        w.raw(b"Aosp" + b"A002")
        w.pack("i", 1)
        w.raw(b"alev")
        w.pack("iiii", 0, 0, 0, 1)
        w.raw(b"\x00\x00\x00\x00")

        sanitized = dfmt.sanitize_objmods_for_131(w.getvalue(), "w3a")
        om = objmods.parse(sanitized, levels=True)
        self.assertEqual(om.custom[0].base_id, b"AIsr")
        mids0 = {m.id: m.value for m in om.custom[0].mods}
        self.assertNotIn(b"wurs", mids0)
        self.assertEqual(mids0[b"aart"], r"war3mapImported\Icon.blp")
        self.assertEqual(om.custom[1].base_id, b"ACev")
        mids1 = {m.id: m.value for m in om.custom[1].mods}
        self.assertEqual(mids1[b"Eev1"], 0.0)

    def test_convert_dds_to_blp1_and_mdx_dds_rewrite(self) -> None:
        buf = io.BytesIO()
        Image.new("RGBA", (300, 180), (10, 20, 30, 255)).save(buf, format="DDS")
        blp_bytes = dfmt.convert_dds_to_blp1(buf.getvalue())
        self.assertEqual(blp_bytes[:4], b"BLP1")
        blp_mod, _ = import_wc3mcp_modules()
        decoded = blp_mod.decode(blp_bytes)
        self.assertEqual(decoded.size, (256, 128))

        transformer, stats = dfmt.make_unknown_span_transformer()
        fake_mdx = b"MDLXVERS\x04\x00\x00\x00 \x03\x00\x00TEXS\x0c\x01\x00\x00\x00\x00\x00\x00foo.dds\x00"
        out_mdx = transformer(fake_mdx)
        self.assertIn(b"foo.blp\x00", out_mdx)
        self.assertNotIn(b".dds\x00", out_mdx)
        self.assertEqual(stats["mdx_dds_rewritten"], 1)

    def test_fix_toc_and_fdf_for_131(self) -> None:
        self.assertEqual(dfmt.fix_toc_for_131(b"campaign.fdf\n"), b"campaign.fdf\r\n\r\n")
        self.assertEqual(dfmt.fix_toc_for_131(b"a.fdf\r\nb.fdf\r\n\r\n"), b"a.fdf\r\nb.fdf\r\n\r\n")

        fdf = b'Frame "TEXT" "h1" {\n    UseActiveContext,\n    FontFlags "FIXEDSIZE",\n}\n'
        fixed = dfmt.fix_fdf_for_131(fdf)
        self.assertNotIn(b"UseActiveContext", fixed)
        self.assertIn(b'FontFlags "FIXEDSIZE",\r\n', fixed)

    def test_sanitize_w3u_light_to_small(self) -> None:
        import_wc3mcp_modules()
        from wc3mcp.formats import objmods

        w = dfmt._BinWriter()
        w.pack("i", 2)
        w.pack("i", 0)
        w.pack("i", 1)
        w.raw(b"hmpr" + b"h7F2")
        w.pack("i", 1)
        w.raw(b"udty")
        w.pack("i", 3)
        w.cstr("light")
        w.raw(b"\x00\x00\x00\x00")

        out = dfmt.sanitize_objmods_for_131(w.getvalue(), "w3u")
        om = objmods.parse(out, levels=False)
        self.assertEqual(om.custom[0].mods[0].value, "small")

    def test_recover_dds_paths_decodes_wurst_c_strings(self) -> None:
        def encode_c(k: int, text: bytes) -> bytes:
            hex_s = "".join(
                f"{b ^ ((k + j * 131) & 0xFF):02x}" for j, b in enumerate(text, 1)
            )
            return f'_c({k},"{hex_s}")'.encode("ascii")

        lua_payload = (
            encode_c(144, b"originalMinimap.dds")
            + b" "
            + encode_c(42, b"ReplaceableTextures\\CommandButtons\\BTNfoo.blp")
        )
        sk_lua = (0, len(lua_payload), len(lua_payload), ma.F_EXISTS)
        sk_mini = (100, 16, 16, ma.F_EXISTS)
        sk_btn = (200, 16, 16, ma.F_EXISTS)
        blocks = [
            ma.Block(*sk_lua),
            ma.Block(*sk_mini),
            ma.Block(*sk_btn),
        ]
        hashes = [
            (ma.hash_string("war3map.lua", ma.HASH_A), ma.hash_string("war3map.lua", ma.HASH_B), 0, 0, 0),
            (ma.hash_string("originalMinimap.dds", ma.HASH_A), ma.hash_string("originalMinimap.dds", ma.HASH_B), 0, 0, 1),
            (
                ma.hash_string("ReplaceableTextures\\CommandButtons\\BTNfoo.dds", ma.HASH_A),
                ma.hash_string("ReplaceableTextures\\CommandButtons\\BTNfoo.dds", ma.HASH_B),
                0,
                0,
                2,
            ),
        ]
        fake_arch = SimpleNamespace(hashes=hashes, blocks=blocks)
        valid_spans = {
            sk_lua: lua_payload,
            sk_mini: b"DDS minimap_stub",
            sk_btn: b"DDS btnfoo_stub!",
        }
        matched = dfmt.recover_dds_paths(fake_arch, valid_spans=valid_spans)
        self.assertEqual(matched.get(sk_mini), ["originalMinimap.dds"])
        self.assertIn("ReplaceableTextures\\CommandButtons\\BTNfoo.dds", matched.get(sk_btn, []))

    def test_recover_dds_paths_extensionless_and_disbtn_synthesis(self) -> None:
        def encode_c(k: int, text: bytes) -> bytes:
            hex_s = "".join(
                f"{b ^ ((k + j * 131) & 0xFF):02x}" for j, b in enumerate(text, 1)
            )
            return f'_c({k},"{hex_s}")'.encode("ascii")

        lua_payload = (
            encode_c(91, b"income-bg")
            + b" "
            + encode_c(77, b"icon-info")
            + b" local x = 'BTNpick-later' local y = 'bar-low'"
        )
        sk_lua = (0, len(lua_payload), len(lua_payload), ma.F_EXISTS)
        stems = ["income-bg.dds", "icon-info.dds", "BTNpick-later.dds", "bar-low.dds"]
        blocks = [ma.Block(*sk_lua)]
        hashes = [
            (ma.hash_string("war3map.lua", ma.HASH_A), ma.hash_string("war3map.lua", ma.HASH_B), 0, 0, 0),
        ]
        valid_spans = {sk_lua: lua_payload}
        sk_by_name = {}
        for idx, stem in enumerate(stems, 1):
            sk = (idx * 100, 16, 16, ma.F_EXISTS)
            blocks.append(ma.Block(*sk))
            hashes.append((ma.hash_string(stem, ma.HASH_A), ma.hash_string(stem, ma.HASH_B), 0, 0, idx))
            valid_spans[sk] = b"DDS stub_payload_" + stem.encode("ascii")
            sk_by_name[stem] = sk
        fake_arch = SimpleNamespace(hashes=hashes, blocks=blocks)
        matched = dfmt.recover_dds_paths(fake_arch, valid_spans=valid_spans)
        for stem, sk in sk_by_name.items():
            self.assertEqual(matched.get(sk), [stem])

        # Verify CommandButtons .tga rewrite preserves PathTextures .tga
        import_wc3mcp_modules()
        from wc3mcp.formats import objmods

        w = dfmt._BinWriter()
        w.pack("i", 2)
        w.pack("i", 0)
        w.pack("i", 1)
        w.raw(b"hfoo" + b"n020")
        w.pack("i", 2)
        for mid, val in (
            (b"uico", r"ReplaceableTextures\CommandButtons\BTNAvengingAssassin.tga"),
            (b"upat", r"PathTextures\4x4SimpleSolid.tga"),
        ):
            w.raw(mid)
            w.pack("i", 3)
            w.cstr(val)
            w.raw(b"\x00\x00\x00\x00")
        sanitized = dfmt.sanitize_objmods_for_131(w.getvalue(), "w3u")
        om = objmods.parse(sanitized, levels=False)
        mods = {m.id: m.value for m in om.custom[0].mods}
        self.assertEqual(mods[b"uico"], r"ReplaceableTextures\CommandButtons\BTNAvengingAssassin.blp")
        self.assertEqual(mods[b"upat"], r"PathTextures\4x4SimpleSolid.tga")

        # Verify DISBTN synthesis darkens RGB and produces valid BLP1
        buf = io.BytesIO()
        Image.new("RGBA", (64, 64), (200, 100, 50, 255)).save(buf, format="DDS")
        btn_blp = dfmt.convert_dds_to_blp1(buf.getvalue())
        dis_blp = dfmt.synthesize_disbtn_blp1(btn_blp)
        self.assertEqual(dis_blp[:4], b"BLP1")
        blp_mod, _ = import_wc3mcp_modules()
        px = blp_mod.decode(dis_blp).getpixel((32, 32))
        self.assertLess(px[0], 110)
        self.assertGreater(px[0], 40)


if __name__ == "__main__":
    unittest.main()
