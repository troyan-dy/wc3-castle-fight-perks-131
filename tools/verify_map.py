"""Read-only verification suite for built Castle Fight: Perks 1.31 maps."""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys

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
    _, wc3_reader = import_wc3mcp_modules()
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

    # Verify untouched preserved unknown spans match source MPQ if source map is present
    preserved_checked = 0
    if src_map.is_file():
        orig = ma.MPQArchive.open(src_map)
        assert len(built.hashes) == len(orig.hashes), "Hash table size changed"
        orig_spans = ma.extract_valid_unencrypted_spans(orig)
        known_hashes = {
            (ma.hash_string(n, ma.HASH_A), ma.hash_string(n, ma.HASH_B))
            for n in built.listfile() + ["(listfile)", "(attributes)"]
        }
        for h_idx, (ha, hb, _, _, b_bi) in enumerate(built.hashes):
            if b_bi in (ma.HASH_EMPTY, ma.HASH_DELETED) or (ha, hb) in known_hashes:
                continue
            o_bi = orig.hashes[h_idx][4]
            assert o_bi < len(orig.blocks), f"Orphan slot {h_idx}"
            ob = orig.blocks[o_bi]
            bb = built.blocks[b_bi]
            o_data = orig_spans[(ob.pos, ob.csize, ob.fsize, ob.flags)]
            b_data = built_spans[(bb.pos, bb.csize, bb.fsize, bb.flags)]
            if dfmt.get_mdx_version(o_data) is None:
                assert ma.sha256(b_data) == ma.sha256(o_data), f"Preserved unknown slot {h_idx} mutated"
            preserved_checked += 1

    # Binary downgrades check
    from wc3mcp.formats import objmods, w3e as w3e_mod

    w3i_bytes = built.read("war3map.w3i")
    assert w3i_bytes is not None
    w3i_info = dfmt.parse_w3i(w3i_bytes)
    assert w3i_info.version == 28, f"Expected w3i v28, got {w3i_info.version}"
    assert w3i_info.script_language == 1, f"Expected Lua script_language=1, got {w3i_info.script_language}"
    assert w3i_info.flags == (w3i_info.flags & 0xFFFF), f"Reforged w3i flags leaked: 0x{w3i_info.flags:x}"
    assert w3i_info.name == expected_title, f"Expected title {expected_title!r}, got {w3i_info.name!r}"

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
        drop_fields = dfmt.REFORGED_ONLY_MOD_FIELDS.get(ext, frozenset())
        for entry in om.original + om.custom:
            if ext == "w3a":
                assert entry.base_id not in dfmt.REFORGED_W3A_BASE_MAP, (
                    f"Reforged ability base_id {entry.base_id!r} leaked into {ext}"
                )
            for mod in entry.mods:
                assert mod.id not in drop_fields, f"Reforged mod {mod.id!r} leaked into {ext}"
                if mod.var_type == objmods.STRING and isinstance(mod.value, str):
                    assert ".dds" not in mod.value.lower(), f".dds string leaked in {ext}: {mod.value!r}"

    # Loading screen BLP1 + converted DDS->BLP1 + Compat FDF/TOC check
    fs_blp = built.read("FullScreen.blp")
    assert fs_blp is not None and fs_blp[:4] == b"BLP1", "Missing/invalid FullScreen.blp"
    sample_blp = built.read(r"war3mapImported\BTNCrumblingThrones.blp")
    assert sample_blp is not None and sample_blp[:4] == b"BLP1", "Missing converted BTNCrumblingThrones.blp"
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
        "SUBANIM_TYPE_ALTERNATE_EX",
        "BoxedTextBackgroundTemplate",
    ):
        assert required_fn in lua_txt, f"Missing {required_fn!r} in war3map.lua shim"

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
    if hasattr(luacheck, "check_lua"):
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
