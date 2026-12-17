"""Build Castle Fight: Perks 1.31 (.w3x) from the Reforged v10.23 archive."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import sys

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import downgrade_formats as dfmt
import lua_compat as lc
import mpq_archive as ma
import ru_map
from range_forms import add_range_forms
from river_icons import river_models
from ru_objects import translate_skin, translate_wts
from project_config import (
    BASE_MAP_FILENAME,
    BASE_MAP_SHA256,
    VARIANTS,
    ProjectPaths,
    SemVer,
    atomic_write_bytes,
    atomic_write_text,
    file_sha256,
    git_info,
    import_wc3mcp_modules,
    load_paths,
    read_version,
)


LAST_UNSTAMPED_VERSION = SemVer(1, 6, 1)


def _draw_version(image: Image.Image, version: SemVer, *, thumbnail: bool) -> None:
    if version <= LAST_UNSTAMPED_VERSION:
        return
    draw = ImageDraw.Draw(image)
    label = version.tag
    size = image.width // (11 if thumbnail else 32)
    max_width = image.width * (0.58 if thumbnail else 0.36)
    while True:
        font = ImageFont.load_default(size=size)
        weight = max(1, size // 32)
        left, top, right, bottom = draw.textbbox((0, 0), label, font=font, stroke_width=weight)
        w, h = right - left + size, bottom - top + size // 2
        if w <= max_width:
            break
        if size <= 12:
            raise ValueError(f"Version label too long for the map artwork: {label}")
        size -= 1

    x = (image.width - w) // 2 if thumbnail else image.width - w - image.width // 30
    y = image.height - h - image.height // 24
    corner = h // 5
    for inset, color in enumerate(("#100e0d", "#d9b677", "#6f502e", "#191818")):
        x0, y0 = x + inset * weight, y + inset * weight
        x1, y1 = x + w - inset * weight, y + h - inset * weight
        draw.polygon([(x0 + corner, y0), (x1 - corner, y0), (x1, y0 + corner),
                      (x1, y1 - corner), (x1 - corner, y1), (x0 + corner, y1),
                      (x0, y1 - corner), (x0, y0 + corner)], fill=color)
    draw.text((x + size // 2 - left, y + size // 4 - top), label, font=font,
              fill="#ffe1a0", stroke_width=weight)


def map_art(data_dir: Path, version: SemVer) -> dict[str, bytes]:
    blp, _ = import_wc3mcp_modules()
    with Image.open(data_dir / "loading.webp") as source:
        _draw_version(source, version, thumbnail=False)
        # LoadingScreen.mdx stretches the square texture onto a 4:3 canvas.
        loading = blp.encode(source.resize((1024, 1024), Image.Resampling.LANCZOS))
    with Image.open(data_dir / "afk.webp") as source:
        afk = blp.encode(source)
    preview = io.BytesIO()
    with Image.open(data_dir / "preview.webp") as source:
        _draw_version(source, version, thumbnail=True)
        source.convert("RGB").resize((256, 256), Image.Resampling.LANCZOS).save(preview, format="TGA")
    art = {"FullScreen.blp": loading, "war3mapPreview.tga": preview.getvalue(), "btn-afk-check.blp": afk}
    for path in sorted((data_dir / "match_ui").glob("*.png")):
        texture = io.BytesIO()
        with Image.open(path) as source:
            source.convert("RGBA").save(texture, format="TGA")
        art[path.stem + ".tga"] = texture.getvalue()
    return art


def build_map(
    variant_key: str = "main",
    *,
    version: SemVer | str | None = None,
    out_dir: Path | None = None,
    base_map: Path | None = None,
    verify_base_hash: bool = True,
    paths: ProjectPaths | None = None,
) -> tuple[Path, dict]:
    p = paths or load_paths(base_map=base_map)
    ver = SemVer.parse(version) if isinstance(version, str) else (version or read_version(p.version_file))
    variant = VARIANTS[variant_key]
    src_map = Path(base_map) if base_map else p.base_map
    dest_dir = Path(out_dir) if out_dir else p.build_dir

    if not src_map.is_file():
        raise FileNotFoundError(f"Base map not found: {src_map}")
    base_sha = file_sha256(src_map)
    if verify_base_hash and base_sha != BASE_MAP_SHA256:
        raise ValueError(
            f"Base map SHA-256 mismatch for {src_map}: expected {BASE_MAP_SHA256}, got {base_sha}"
        )

    arch = ma.MPQArchive.open(src_map)
    title = variant.title(ver)

    w3i_raw = arch.read("war3map.w3i")
    w3e_raw = arch.read("war3map.w3e")
    doo_raw = arch.read("war3map.doo")
    w3u_raw = arch.read("war3map.w3u")
    wts_raw = arch.read("war3map.wts")
    skin_raw = arch.read("war3mapSkin.txt")
    lua_raw = arch.read("war3map.lua")
    for req_name, req_data in (
        ("war3map.w3i", w3i_raw),
        ("war3map.w3e", w3e_raw),
        ("war3map.doo", doo_raw),
        ("war3map.w3u", w3u_raw),
        ("war3map.wts", wts_raw),
        ("war3mapSkin.txt", skin_raw),
        ("war3map.lua", lua_raw),
    ):
        if req_data is None:
            raise FileNotFoundError(f"Missing {req_name} in {src_map}")

    info = dfmt.parse_w3i(w3i_raw)
    ru_map.translate_lobby(info)
    replacements: dict[str, bytes] = {
        "war3map.w3i": dfmt.write_w3i_v28(info, title),
        "war3map.wts": translate_wts(wts_raw),
        "war3mapSkin.txt": translate_skin(skin_raw),
        "war3map.w3e": dfmt.downgrade_w3e_v12_to_v11(w3e_raw),
        "war3map.doo": dfmt.downgrade_doo_remove_skin(doo_raw),
    }

    for ext in dfmt.ALL_OBJ_EXTS:
        fname = f"war3map.{ext}"
        obj_raw = arch.read(fname)
        if obj_raw is not None:
            v2_raw = dfmt.downgrade_objmods_v3_to_v2(
                obj_raw,
                levels=(ext in dfmt.LEVEL_OBJ_EXTS),
            )
            replacements[fname] = dfmt.sanitize_objmods_for_131(v2_raw, ext, russian=True)

    for toc_name in ("TableLayout.toc", "campaign.toc", "chat.toc"):
        toc_raw = arch.read(toc_name)
        if toc_raw is not None:
            replacements[toc_name] = dfmt.fix_toc_for_131(toc_raw)

    for fdf_name in ("TableLayout.fdf", "campaign.fdf", "chat.fdf"):
        fdf_raw = arch.read(fdf_name)
        if fdf_raw is not None:
            replacements[fdf_name] = dfmt.fix_fdf_for_131(fdf_raw)

    unit_costs = lc.build_unit_cost_table(p.unit_costs_json, w3u_raw)
    unit_meta = lc.build_unit_meta_table(p.unit_meta_json, w3u_raw) if p.unit_meta_json.is_file() else None
    patched_lua = lc.patch_war3map_lua(lua_raw.decode("utf-8", "replace"), unit_costs, unit_meta=unit_meta)
    patched_lua = ru_map.translate_lua(patched_lua, title, aliases=ru_map.bot_names(w3u_raw))
    additions: dict[str, bytes] = {
        **map_art(p.data_dir, ver),
        **river_models(p.data_dir),
        r"war3mapImported\cfperks_compat.toc": p.compat_toc.read_bytes(),
        r"war3mapImported\cfperks_compat.fdf": p.compat_fdf.read_bytes(),
    }
    if unit_meta:
        patched_lua = add_range_forms(replacements, additions, patched_lua, unit_meta)
    replacements["war3map.lua"] = patched_lua.encode("utf-8")

    valid_spans = ma.extract_valid_unencrypted_spans(arch)
    dds_paths = dfmt.recover_dds_paths(arch, valid_spans)
    dds_converted = 0
    for sk, names in sorted(dds_paths.items()):
        dds_raw = valid_spans[sk]
        if all(name[:-4] + ".blp" in additions for name in names):
            continue
        blp_data = dfmt.convert_dds_to_blp1(dds_raw)
        for dds_name in names:
            blp_name = dds_name[:-4] + ".blp"
            if arch.find_block_index(blp_name) is None and blp_name not in additions:
                additions[blp_name] = blp_data
                dds_converted += 1

    # Synthesize darkened DISBTN*.blp counterparts for custom CommandButton / imported BTN icons
    # that lack a disabled icon in the source archive.
    existing_lower = {k.lower() for k in additions}
    for name, blp_data in list(additions.items()):
        low = name.lower()
        if not low.endswith(".blp"):
            continue
        if not (
            low.startswith("replaceabletextures\\commandbuttons\\btn")
            or low.startswith("war3mapimported\\btn")
        ):
            continue
        leaf = name.rsplit("\\", 1)[-1]
        dis_name = f"ReplaceableTextures\\CommandButtonsDisabled\\DIS{leaf}"
        if arch.find_block_index(dis_name) is None and dis_name.lower() not in existing_lower:
            additions[dis_name] = dfmt.synthesize_disbtn_blp1(blp_data)
            existing_lower.add(dis_name.lower())

    span_transform, span_stats = dfmt.make_unknown_span_transformer()
    new_prefix = ma.update_hm3w_title(arch.prefix, title)
    rebuilt_bytes = ma.rebuild_w3x_preserving_unknowns(
        arch,
        replacements=replacements,
        additions=additions,
        prefix=new_prefix,
        sector_size=65536,
        transform_unknown_span=span_transform,
    )

    dest_dir.mkdir(parents=True, exist_ok=True)
    out_map = dest_dir / variant.filename(ver)
    atomic_write_bytes(out_map, rebuilt_bytes)
    atomic_write_text(dest_dir / variant.script_dump, patched_lua)

    meta = {
        "variant": variant_key,
        "filename": out_map.name,
        "title": title,
        "size": out_map.stat().st_size,
        "sha256": file_sha256(out_map),
        "base_sha256": base_sha,
        "unit_cost_entries": len(unit_costs),
        "unit_meta_entries": len(unit_meta) if unit_meta else 0,
        "mdx_downgraded": span_stats["mdx_downgraded"],
        "mdx_dds_rewritten": span_stats["mdx_dds_rewritten"],
        "dds_converted_to_blp": dds_converted,
        "replaced_files": sorted(replacements.keys()),
        "added_files": sorted(additions.keys()),
    }
    return out_map, meta


def write_build_manifest(
    out_dir: Path,
    version: SemVer,
    artifacts_meta: dict[str, dict],
    base_map: Path,
    root: Path,
) -> Path:
    manifest = {
        "version": str(version),
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git": git_info(root),
        "base_map": {
            "filename": BASE_MAP_FILENAME,
            "path": str(base_map),
            "sha256": file_sha256(base_map) if base_map.is_file() else BASE_MAP_SHA256,
        },
        "artifacts": artifacts_meta,
    }
    dest = out_dir / "build-manifest.json"
    atomic_write_text(dest, json.dumps(manifest, indent=2) + "\n")
    return dest


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build Castle Fight: Perks 1.31 .w3x")
    ap.add_argument("--version", default=None, help="Override SemVer (default: VERSION)")
    ap.add_argument("--out-dir", type=Path, default=None)
    ap.add_argument("--base-map", type=Path, default=None)
    ap.add_argument("--allow-unverified-base", action="store_true")
    args = ap.parse_args(argv)

    p = load_paths(base_map=args.base_map)
    ver = SemVer.parse(args.version) if args.version else read_version(p.version_file)
    out_dir = args.out_dir or p.build_dir
    out_map, meta = build_map(
        "main",
        version=ver,
        out_dir=out_dir,
        base_map=args.base_map,
        verify_base_hash=not args.allow_unverified_base,
        paths=p,
    )
    manifest_path = write_build_manifest(out_dir, ver, {"main": meta}, args.base_map or p.base_map, p.root)
    print(f"[BUILD] {out_map} ({meta['size']:,} B, sha256={meta['sha256'][:12]}..., mdx_downgraded={meta['mdx_downgraded']})")
    print(f"[BUILD] manifest={manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
