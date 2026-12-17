"""Read-only verification suite for built Castle Fight: Perks 1.31 maps."""
from __future__ import annotations

import argparse
import io
import json
from pathlib import Path, PureWindowsPath
import re
import sys

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import downgrade_formats as dfmt
import lua_compat as lc
import mpq_archive as ma
from project_config import (
    BASE_MAP_SHA256,
    VARIANTS,
    MapVariant,
    ProjectPaths,
    SemVer,
    file_sha256,
    find_built_map,
    import_wc3mcp_modules,
    load_paths,
    read_version,
)


def _unnamed_entries(
    archive: ma.MPQArchive,
    spans: dict[ma.SpanKey, bytes],
    known: set[tuple[int, int]],
) -> dict[tuple[int, int, int, int], bytes]:
    entries = {}
    for ha, hb, locale, platform, bi in archive.hashes:
        if bi >= len(archive.blocks) or (ha, hb) in known:
            continue
        block = archive.blocks[bi]
        payload = spans.get((block.pos, block.csize, block.fsize, block.flags))
        if payload is not None:
            key = ha, hb, locale, platform
            if entries.setdefault(key, payload) != payload:
                raise ValueError(f"Ambiguous MPQ entry {key}")
    return entries


def verify_map(
    map_path: Path,
    variant: MapVariant,
    ver: SemVer,
    *,
    base_map: Path | None = None,
    verify_base_hash: bool = True,
    paths: ProjectPaths | None = None,
) -> dict[str, object]:
    p = paths or load_paths(base_map=base_map)
    src_map = Path(base_map) if base_map else p.base_map

    if not map_path.is_file():
        raise FileNotFoundError(f"Built map not found: {map_path}")

    if src_map.is_file() and verify_base_hash:
        actual_base_sha = file_sha256(src_map)
        assert actual_base_sha == BASE_MAP_SHA256, (
            f"Base map SHA-256 mismatch: expected {BASE_MAP_SHA256}, got {actual_base_sha}"
        )

    built = ma.MPQArchive.open(map_path)
    assert built.sector_size == 65536, f"Expected sector_size 65536, got {built.sector_size}"

    expected_title = variant.title(ver)
    assert expected_title.encode("utf-8") in built.prefix[:512], "HM3W prefix missing expected title"

    # Cross-check with wc3mcp MPQ reader
    blp, wc3_reader = import_wc3mcp_modules()
    r2 = wc3_reader.open(map_path)
    assert not r2.problems, f"wc3mcp MPQ reader problems: {r2.problems}"
    for nm in r2.listfile_names() + ["(listfile)", "(attributes)"]:
        assert r2.read(nm) is not None, f"wc3mcp failed to read {nm}"

    # Verify all valid spans in built archive decode cleanly & every MDLX is v800
    built_spans = ma.extract_valid_unencrypted_spans(built)
    assert len(built_spans) >= 400, f"Unexpectedly low valid span count: {len(built_spans)}"
    mdx_total = 0
    mdx_non800 = []
    mdx_dds = []
    for sk, payload in built_spans.items():
        v = dfmt.get_mdx_version(payload)
        if v is not None:
            mdx_total += 1
            if v != 800:
                mdx_non800.append((sk[0], v))
            if re.search(rb"(?i)\.dds\x00", payload):
                mdx_dds.append(sk[0])
    assert not mdx_non800, f"Found non-800 MDLX spans in built archive: {mdx_non800}"
    assert not mdx_dds, f"Found .dds texture paths inside MDLX spans: {mdx_dds}"
    if ver >= SemVer(1, 6, 0):
        mdx = dfmt._import_wc3mcp_mdx()
        icons = json.loads((p.data_dir / "river_icons.json").read_text("utf-8"))
        for icon in icons:
            name = "River\\" + PureWindowsPath(icon).stem + ".mdx"
            model = mdx.parse(built.read(name))
            assert mdx.chunk(model, "TEXS")[0]["path"] == icon, f"Wrong river icon in {name}"
            if icon.lower().startswith("war3mapimported"):
                assert built.read(icon), f"Missing imported river icon: {icon}"

    preserved_checked = 0
    if src_map.is_file():
        orig = ma.MPQArchive.open(src_map)
        if len(built.hashes) != len(orig.hashes):
            assert all(row[4] != ma.HASH_EMPTY for row in built.hashes), "Broken compact MPQ probe chain"
        orig_spans = ma.extract_valid_unencrypted_spans(orig)
        known_hashes = {
            (ma.hash_string(n, ma.HASH_A), ma.hash_string(n, ma.HASH_B))
            for n in built.listfile() + ["(listfile)", "(attributes)"]
        }
        transform, _ = dfmt.make_unknown_span_transformer()
        expected = _unnamed_entries(orig, {k: transform(v) for k, v in orig_spans.items()}, known_hashes)
        actual = _unnamed_entries(built, built_spans, known_hashes)
        assert actual.keys() == expected.keys(), f"MPQ entry mismatch: {actual.keys() ^ expected.keys()}"
        for key, payload in expected.items():
            assert actual[key] == payload, f"Preserved MPQ data changed for {key}"
        preserved_checked = len(actual)

    # Binary downgrades check
    from wc3mcp.formats import objmods, w3e as w3e_mod

    w3i_bytes = built.read("war3map.w3i")
    assert w3i_bytes is not None
    w3i_info = dfmt.parse_w3i(w3i_bytes)
    assert w3i_info.version == 28, f"Expected w3i v28, got {w3i_info.version}"
    assert w3i_info.script_language == 1, f"Expected Lua script_language=1, got {w3i_info.script_language}"
    assert w3i_info.flags == (w3i_info.flags & 0xFFFF), f"Reforged w3i flags leaked: 0x{w3i_info.flags:x}"
    assert w3i_info.name == expected_title, f"Expected title {expected_title!r}, got {w3i_info.name!r}"
    assert "76 перков" in w3i_info.description
    assert [force.name for force in w3i_info.forces] == ["Запад", "Восток"]
    assert "Справка".encode() in built.read("war3mapSkin.txt")
    assert "Главный замок".encode() in built.read("war3map.wts")

    w3e_bytes = built.read("war3map.w3e")
    assert w3e_bytes is not None
    w3e_obj = w3e_mod.parse(w3e_bytes)
    assert w3e_obj.version == 11, f"Expected w3e v11, got {w3e_obj.version}"

    doo_bytes = built.read("war3map.doo")
    assert doo_bytes is not None
    doo_ver, doo_sub, _, doo_items = dfmt.parse_doo_50b(doo_bytes)
    assert (doo_ver, doo_sub) == (8, 11) and len(doo_items) == 1780

    for ext in ("w3u", "w3t", "w3b", "w3d", "w3a", "w3h"):
        raw = built.read(f"war3map.{ext}")
        assert raw is not None, f"Missing war3map.{ext}"
        om = objmods.parse(raw, levels=(ext in dfmt.LEVEL_OBJ_EXTS))
        assert om.version == 2, f"Expected war3map.{ext} v2, got {om.version}"
        assert om.trailing == b"", f"Unexpected trailing bytes in war3map.{ext}"
        if ext == "w3u":
            names = {m.value for obj in om.original + om.custom for m in obj.mods if m.id == b"unam"}
            assert {"Главный замок", "Строитель"} <= names, "Missing Russian unit names"
        drop_fields = dfmt.REFORGED_ONLY_MOD_FIELDS.get(ext, frozenset())
        for entry in om.original + om.custom:
            if ext == "w3a":
                assert entry.base_id not in dfmt.REFORGED_W3A_BASE_MAP, (
                    f"Reforged ability base_id {entry.base_id!r} leaked into {ext}"
                )
            for mod in entry.mods:
                assert mod.id not in drop_fields, f"Reforged mod {mod.id!r} leaked into {ext}"
                if mod.var_type == objmods.STRING and isinstance(mod.value, str):
                    if ext == "w3h" and mod.id in (b"ftip", b"fube"):
                        assert "," not in mod.value, (
                            f"WC3 1.31 truncates buff {entry.new_id!r} field {mod.id!r} at a comma"
                        )
                    low_val = mod.value.lower()
                    assert ".dds" not in low_val, f".dds string leaked in {ext}: {mod.value!r}"
                    assert not (low_val.endswith(".tga") and "commandbuttons" in low_val), (
                        f"CommandButtons .tga leaked in {ext}: {mod.value!r}"
                    )

    # Loading screen BLP1 + converted DDS->BLP1 + Compat FDF/TOC check
    fs_blp = built.read("FullScreen.blp")
    assert fs_blp is not None and fs_blp[:4] == b"BLP1", "Missing/invalid FullScreen.blp"
    assert b"FullScreen.blp" in built.read(w3i_info.loading_screen_model)
    assert blp.decode(fs_blp).size == (1024, 1024)
    with Image.open(io.BytesIO(built.read("war3mapPreview.tga"))) as preview:
        assert preview.format == "TGA" and preview.size == (256, 256)
        preview.load()
    if ver >= SemVer(1, 5, 1):
        panels = {"CFSettings": (256, 512), "CFResultsTop": (1024, 128), "CFResultsFoot": (1024, 64)}
        panels.update({f"CFPlace{i}": (1024, 64) for i in range(1, 6)})
        for name, size in panels.items():
            with Image.open(io.BytesIO(built.read(name + ".tga"))) as texture:
                assert texture.format == "TGA" and texture.size == size, f"Bad match UI texture: {name}"
                texture.load()
    if src_map.is_file():
        assert built.read("war3mapMap.blp") == orig.read("war3mapMap.blp"), "Gameplay minimap changed"
    sample_blp = built.read(r"war3mapImported\BTNCrumblingThrones.blp")
    assert sample_blp is not None and sample_blp[:4] == b"BLP1", "Missing converted BTNCrumblingThrones.blp"
    for ui_blp in (
        "originalMinimap.blp",
        "bar-bg.blp",
        "bar-active.blp",
        "bar-low.blp",
        "bar-mid.blp",
        "blu-bar.blp",
        "btn-afk-check.blp",
        "BTNpick-later.blp",
        "first-border.blp",
        "grid-on.blp",
        "grid-off.blp",
        "grid.blp",
        "icon-info.blp",
        "income-bg.blp",
        r"ReplaceableTextures\CommandButtonsDisabled\DISBTNGlassCannon.blp",
        r"ReplaceableTextures\CommandButtonsDisabled\DISBTNCrumblingThrones.blp",
    ):
        ui_data = built.read(ui_blp)
        assert ui_data is not None and ui_data[:4] == b"BLP1", f"Missing/invalid recovered UI BLP1: {ui_blp}"
    converted_blps = [nm for nm in built.listfile() if nm.lower().endswith(".blp")]
    assert len(converted_blps) >= 90, f"Expected >=90 converted .blp entries, got {len(converted_blps)}"
    for nm in converted_blps:
        d = built.read(nm)
        assert d is not None and d[:4] == b"BLP1", f"Invalid BLP1 header in {nm}"
    toc_bytes = built.read(r"war3mapImported\cfperks_compat.toc")
    fdf_bytes = built.read(r"war3mapImported\cfperks_compat.fdf")
    assert toc_bytes == p.compat_toc.read_bytes(), "cfperks_compat.toc mismatch"
    assert fdf_bytes == p.compat_fdf.read_bytes(), "cfperks_compat.fdf mismatch"

    # Lua compat & legal notice check
    lua_bytes = built.read("war3map.lua")
    assert lua_bytes is not None
    lua_txt = lua_bytes.decode("utf-8", "replace")
    assert w3i_info.description in lua_txt and expected_title in lua_txt
    for label in ("Я готов", "Выбрать", "БЕЗ БАНОВ", "Главный замок", "Спасительный удар"):
        assert label in lua_txt, f"Missing Russian label: {label}"
    if ver >= SemVer(1, 3, 0):
        for label in ("Условия матча", "Дефолт", "Кастом", "Кристаллы", "Доход раз в"):
            assert label in lua_txt, f"Missing warmup setting: {label}"
    perk_names = json.loads((p.data_dir / "ru_perk_names.json").read_text("utf-8"))
    for title in perk_names.values():
        assert f'"{title}"' in lua_txt, f"Missing Russian perk: {title}"
    assert lc.SHIM_BEGIN in lua_txt and lc.SHIM_END in lua_txt
    g_decl = "local _g=setmetatable({},{__index=_G})"
    assert lua_txt.index(lc.SHIM_BEGIN) < lua_txt.index(lc.W3P_ANCHOR) < lua_txt.index(g_decl)
    assert not re.search(r"(?i)\.dds(?=['\"])", lua_txt[lua_txt.index(lc.W3P_ANCHOR) :]), (
        "Literal .dds string remained in war3map.lua body"
    )
    for required_fn in (
        "function FourCC",
        "function UnitAlive",
        "function GetUnitGoldCost",
        "function BlzGetUnitGoldCost",
        "function GetUnitWoodCost",
        "function GetUnitBuildTime",
        "function SetPlayerAllianceStateAllyBJ",
        "function SetEnemyStartLocPrioCount",
        "function MathRound",
        "function BlzStartUnitAbilityCooldown",
        "function BlzUnitClearOrders",
        "function BlzQueuePointOrderById",
        "function BlzGetEventIsAttack",
        "function BlzFrameSetLevel",
        "function BlzFrameSetTexture",
        "function BlzFrameGetChildrenCount",
        "function BlzFrameGetChild",
        "__CF131_UMETA",
        "__cf131_getConsoleBackdrop",
        "__cf131_orderQueues",
        "__cf131_orderReentry",
        "__cf131_zSorts",
        "__cf131_level",
        "BlzFrameSetEnable(box, false)",
        "HumanBoardBackdrop",
        "__CF131_FILL_HOOKED",
        "__CF131_REFLOW_HOOKED",
        "__CF131_BANHUD_HOOKED",
        "SUBANIM_TYPE_ALTERNATE_EX",
        "BoxedTextBackgroundTemplate",
    ):
        assert required_fn in lua_txt, f"Missing {required_fn!r} in war3map.lua shim"

    # Assert HumanBoardBackdrop returns nil instead of instantiating EscMenuControlBackdropTemplate
    hb_m = re.search(r'elseif\s+name\s*==\s*"HumanBoardBackdrop"\s+then\s+([^\n]+)', lua_txt)
    assert hb_m is not None and hb_m.group(1).strip() == "return nil", (
        f"Expected HumanBoardBackdrop to return nil, got: {hb_m.group(0) if hb_m else None!r}"
    )

    # Verify decoded literal texture paths passed to texture natives resolve in built MPQ
    built_lower = {nm.lower() for nm in built.listfile()}

    def _decode_c(m: re.Match[str]) -> str:
        s = m.group(2)
        if len(s) & 1:
            return m.group(0)
        k = int(m.group(1))
        val = bytes(
            int(s[i : i + 2], 16) ^ ((k + j * 131) & 0xFF)
            for j, i in enumerate(range(0, len(s), 2), 1)
        ).decode("utf-8", "replace")
        return repr(val)

    decoded_body = re.sub(r'_c\((\d+),"([0-9a-fA-F]+)"\)', _decode_c, lua_txt[lua_txt.index(lc.W3P_ANCHOR) :])
    tex_call_re = re.compile(
        r"(?:BlzFrameSetTexture|BlzChangeMinimapTerrainTex|CreateImage)(?:'\])?\(\s*(?:[^,)]+,\s*)?['\"]([^'\"]+)['\"]"
    )
    missing_tex = []
    for m in tex_call_re.finditer(decoded_body):
        raw_path = m.group(1).replace("\\\\", "\\").replace("/", "\\")
        if not raw_path:
            continue
        norm = raw_path[:-4] + ".blp" if raw_path.lower().endswith(".dds") else raw_path
        leaf = norm.rsplit("\\", 1)[-1]
        if "." not in leaf:
            norm += ".blp"
        low = norm.lower()
        if low.startswith(("ui\\", "replaceabletextures\\", "textures\\")):
            continue
        if low not in built_lower and ("war3mapimported\\" + low) not in built_lower:
            missing_tex.append(raw_path)
    assert not missing_tex, f"Unresolved custom texture literals in war3map.lua: {sorted(set(missing_tex))}"

    for toc_name in ("TableLayout.toc", "campaign.toc", "chat.toc"):
        toc_data = built.read(toc_name)
        assert toc_data is not None and toc_data.endswith(b"\r\n\r\n"), f"{toc_name} missing CRLF trailing blank line"
    tl_fdf = built.read("TableLayout.fdf")
    assert tl_fdf is not None and b"UseActiveContext" not in tl_fdf, "TableLayout.fdf still contains UseActiveContext"

    if src_map.is_file():
        orig_lua = orig.read("war3map.lua").decode("utf-8", "replace").replace("\r\n", "\n")
        orig_notice = "\n".join(orig_lua.splitlines()[:76])
        assert lua_txt.replace("\r\n", "\n").startswith(orig_notice), "Legal notice header altered"

    from wc3mcp.script import luacheck
    if hasattr(luacheck, "check"):
        errs = luacheck.check(lua_txt)
        assert errs == [], f"Lua syntax check failed: {errs}"
    elif hasattr(luacheck, "check_lua"):
        errs = luacheck.check_lua(lua_txt)
        assert errs == [], f"Lua syntax check failed: {errs}"

    # Verify _g bindings exist for the 4 AI natives via shim
    line_after_shim = next((l for l in lua_txt.splitlines() if l.startswith(g_decl)), "")
    assert line_after_shim, "Missing W3P _g binding line"
    for sym in ("UnitAlive", "GetUnitGoldCost", "GetUnitWoodCost", "GetUnitBuildTime"):
        assert re.search(rf"\b{sym}\b", line_after_shim), f"Expected {sym} in _g bindings"

    return {
        "map": str(map_path),
        "size": map_path.stat().st_size,
        "valid_spans": len(built_spans),
        "preserved_unknown_slots": preserved_checked,
        "mdx_total": mdx_total,
        "w3i_version": w3i_info.version,
        "w3e_version": w3e_obj.version,
        "doo_count": len(doo_items),
    }


def verify_all(
    *,
    version: SemVer | str | None = None,
    build_dir: Path | None = None,
    base_map: Path | None = None,
    verify_base_hash: bool = True,
    paths: ProjectPaths | None = None,
) -> dict[str, object]:
    p = paths or load_paths(base_map=base_map)
    ver = SemVer.parse(version) if isinstance(version, str) else (version or read_version(p.version_file))
    effective_paths = (
        ProjectPaths(**{**p.__dict__, "build_dir": Path(build_dir)})
        if build_dir is not None
        else p
    )
    map_path = find_built_map("main", version=ver, paths=effective_paths)
    res = verify_map(
        map_path,
        VARIANTS["main"],
        ver,
        base_map=base_map or p.base_map,
        verify_base_hash=verify_base_hash,
        paths=effective_paths,
    )
    print(
        f"[PASS] verify_map: {map_path.name} ({res['size']:,} B) | "
        f"spans={res['valid_spans']} | unknown_slots={res['preserved_unknown_slots']} | "
        f"mdx_v800={res['mdx_total']} | w3i=v{res['w3i_version']} | w3e=v{res['w3e_version']} | "
        f"doo={res['doo_count']}"
    )
    return res


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Verify built Castle Fight: Perks 1.31 map")
    ap.add_argument("--version", default=None)
    ap.add_argument("--build-dir", type=Path, default=None)
    ap.add_argument("--base-map", type=Path, default=None)
    ap.add_argument("--allow-unverified-base", action="store_true")
    args = ap.parse_args(argv)
    verify_all(
        version=args.version,
        build_dir=args.build_dir,
        base_map=args.base_map,
        verify_base_hash=not args.allow_unverified_base,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
