"""Binary downgraders converting WC3 Reforged map files to WC3 1.31.1 formats."""
from __future__ import annotations

from dataclasses import dataclass, field
import io
import math
import re
import struct
from typing import Callable

from PIL import Image

import mpq_archive as ma
from ru_objects import translate_objects
from project_config import import_wc3mcp_modules

LEVEL_OBJ_EXTS = frozenset({"w3d", "w3a", "w3q"})
ALL_OBJ_EXTS = ("w3u", "w3t", "w3b", "w3d", "w3a", "w3q", "w3h")


class _BinReader:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def take(self, n: int) -> bytes:
        if self.pos + n > len(self.data):
            raise ValueError(f"Unexpected EOF at {self.pos}, need {n} bytes")
        out = self.data[self.pos : self.pos + n]
        self.pos += n
        return out

    def unpack(self, fmt: str):
        sz = struct.calcsize("<" + fmt)
        return struct.unpack("<" + fmt, self.take(sz))

    def i32(self) -> int:
        return self.unpack("i")[0]

    def u32(self) -> int:
        return self.unpack("I")[0]

    def f32(self) -> float:
        return self.unpack("f")[0]

    def u8(self) -> int:
        return self.unpack("B")[0]

    def cstr(self) -> str:
        end = self.data.index(0, self.pos)
        raw = self.data[self.pos : end]
        self.pos = end + 1
        return raw.decode("utf-8", "surrogateescape")

    def rest(self) -> bytes:
        out = self.data[self.pos :]
        self.pos = len(self.data)
        return out


class _BinWriter:
    def __init__(self):
        self.parts: list[bytes] = []

    def raw(self, b: bytes) -> None:
        self.parts.append(b)

    def pack(self, fmt: str, *vals) -> None:
        self.parts.append(struct.pack("<" + fmt, *vals))

    def cstr(self, text: str) -> None:
        self.parts.append(text.encode("utf-8", "surrogateescape") + b"\x00")

    def getvalue(self) -> bytes:
        return b"".join(self.parts)


@dataclass
class W3iPlayer:
    id: int
    controller: int
    race: int
    flags: int
    name: str
    start_x: float
    start_y: float
    ally_low: int
    ally_high: int
    enemy_low: int = 0
    enemy_high: int = 0


@dataclass
class W3iForce:
    flags: int
    players: int
    name: str


@dataclass
class W3iInfo:
    version: int
    map_version: int
    editor_version: int
    game_version: list[int]
    name: str
    author: str
    description: str
    players_recommended: str
    camera_bounds: list[float]
    camera_complements: list[int]
    playable_width: int
    playable_height: int
    flags: int
    tileset: int
    loading_screen_background: int
    loading_screen_model: str
    loading_screen_text: str
    loading_screen_title: str
    loading_screen_subtitle: str
    game_data_set: int
    prologue_path: str
    prologue_text: str
    prologue_title: str
    prologue_subtitle: str
    fog_style: int
    fog_start_z: float
    fog_end_z: float
    fog_density: float
    fog_color: bytes
    global_weather: bytes
    sound_environment: str
    light_environment: int
    water_tint: bytes
    script_language: int
    supported_modes: int = 1
    game_data_version: int = 1
    players: list[W3iPlayer] = field(default_factory=list)
    forces: list[W3iForce] = field(default_factory=list)
    trailing: bytes = b""


def parse_w3i(data: bytes) -> W3iInfo:
    """Parse war3map.w3i versions 28-31."""
    r = _BinReader(data)
    ver = r.i32()
    if ver not in (28, 31):
        raise ValueError(f"Unsupported w3i version {ver}; expected 28 or 31")
    map_ver, ed_ver = r.i32(), r.i32()
    game_ver = [r.i32() for _ in range(4)]
    name, author, desc, rec = r.cstr(), r.cstr(), r.cstr(), r.cstr()
    cam_bounds = [r.f32() for _ in range(8)]
    cam_comp = [r.i32() for _ in range(4)]
    pw, ph, flags, tileset = r.i32(), r.i32(), r.u32(), r.u8()
    ls_bg = r.i32()
    ls_model, ls_text, ls_title, ls_sub = r.cstr(), r.cstr(), r.cstr(), r.cstr()
    gd_set = r.i32()
    pr_path, pr_text, pr_title, pr_sub = r.cstr(), r.cstr(), r.cstr(), r.cstr()
    fog_style, fog_z0, fog_z1, fog_dens = r.i32(), r.f32(), r.f32(), r.f32()
    fog_col, weather = r.take(4), r.take(4)
    sound_env, light_env, water_tint = r.cstr(), r.u8(), r.take(4)
    script_lang = r.i32()
    supported_modes, gd_ver = (r.i32(), r.i32()) if ver >= 31 else (1, 1)

    n_players = r.i32()
    players: list[W3iPlayer] = []
    for _ in range(n_players):
        pid, ctrl, race, pflags = r.i32(), r.i32(), r.i32(), r.u32()
        pname, sx, sy, al, ah = r.cstr(), r.f32(), r.f32(), r.u32(), r.u32()
        el, eh = (r.u32(), r.u32()) if ver >= 31 else (0, 0)
        players.append(W3iPlayer(pid, ctrl, race, pflags, pname, sx, sy, al, ah, el, eh))

    n_forces = r.i32()
    forces = [W3iForce(r.u32(), r.u32(), r.cstr()) for _ in range(n_forces)]
    trailing = r.rest()
    return W3iInfo(
        version=ver,
        map_version=map_ver,
        editor_version=ed_ver,
        game_version=game_ver,
        name=name,
        author=author,
        description=desc,
        players_recommended=rec,
        camera_bounds=cam_bounds,
        camera_complements=cam_comp,
        playable_width=pw,
        playable_height=ph,
        flags=flags,
        tileset=tileset,
        loading_screen_background=ls_bg,
        loading_screen_model=ls_model,
        loading_screen_text=ls_text,
        loading_screen_title=ls_title,
        loading_screen_subtitle=ls_sub,
        game_data_set=gd_set,
        prologue_path=pr_path,
        prologue_text=pr_text,
        prologue_title=pr_title,
        prologue_subtitle=pr_sub,
        fog_style=fog_style,
        fog_start_z=fog_z0,
        fog_end_z=fog_z1,
        fog_density=fog_dens,
        fog_color=fog_col,
        global_weather=weather,
        sound_environment=sound_env,
        light_environment=light_env,
        water_tint=water_tint,
        script_language=script_lang,
        supported_modes=supported_modes,
        game_data_version=gd_ver,
        players=players,
        forces=forces,
        trailing=trailing,
    )


def downgrade_w3i_v31_to_v28(data: bytes, new_title: str | None = None) -> bytes:
    """Downgrade war3map.w3i from v31 (Reforged) to v28 (WC3 1.31.1 Lua)."""
    return write_w3i_v28(parse_w3i(data), new_title)


def write_w3i_v28(info: W3iInfo, new_title: str | None = None) -> bytes:
    if info.trailing and info.trailing not in (b"\x00" * 16, b"\x00" * len(info.trailing)):
        # Allow empty upgrades/tech/random tables: 4 uint32 zero counts = 16 zero bytes
        if len(info.trailing) != 16 or info.trailing != b"\x00" * 16:
            raise ValueError(f"Unexpected non-zero w3i trailing tables ({len(info.trailing)} bytes)")

    w = _BinWriter()
    w.pack("iii", 28, info.map_version, 6072)
    w.pack("4i", 1, 31, 1, 12164)
    w.cstr(new_title if new_title is not None else info.name)
    w.cstr(info.author)
    w.cstr(info.description)
    w.cstr(info.players_recommended)
    w.pack("8f", *info.camera_bounds)
    w.pack("4i", *info.camera_complements)
    w.pack("iiIB", info.playable_width, info.playable_height, info.flags & 0xFFFF, info.tileset)
    w.pack("i", info.loading_screen_background)
    w.cstr(info.loading_screen_model)
    w.cstr(info.loading_screen_text)
    w.cstr(info.loading_screen_title)
    w.cstr(info.loading_screen_subtitle)
    w.pack("i", info.game_data_set)
    w.cstr(info.prologue_path)
    w.cstr(info.prologue_text)
    w.cstr(info.prologue_title)
    w.cstr(info.prologue_subtitle)
    w.pack("ifff", info.fog_style, info.fog_start_z, info.fog_end_z, info.fog_density)
    w.raw(info.fog_color)
    w.raw(info.global_weather)
    w.cstr(info.sound_environment)
    w.pack("B", info.light_environment)
    w.raw(info.water_tint)
    w.pack("i", info.script_language)
    w.pack("i", len(info.players))
    for p in info.players:
        w.pack("iiiI", p.id, p.controller, p.race, p.flags)
        w.cstr(p.name)
        w.pack("ffII", p.start_x, p.start_y, p.ally_low, p.ally_high)
    w.pack("i", len(info.forces))
    for f in info.forces:
        w.pack("II", f.flags, f.players)
        w.cstr(f.name)
    w.raw(info.trailing if info.trailing else b"\x00" * 16)
    return w.getvalue()


_W3E_V11 = struct.Struct("<hHBBB")
_W3E_V12 = struct.Struct("<hHHBB")


def downgrade_w3e_v12_to_v11(data: bytes) -> bytes:
    """Losslessly downgrade war3map.w3e from v12 (6-bit texture) to v11 (4-bit texture)."""
    r = _BinReader(data)
    if r.take(4) != b"W3E!":
        raise ValueError("Invalid w3e magic")
    ver = r.i32()
    if ver == 11:
        return data
    if ver != 12:
        raise ValueError(f"Unsupported w3e version {ver}")
    tileset = r.u8()
    custom = r.i32()
    n_tiles = r.i32()
    tiles = [r.take(4) for _ in range(n_tiles)]
    n_cliffs = r.i32()
    cliffs = [r.take(4) for _ in range(n_cliffs)]
    width, height, ox, oy = r.unpack("iiff")
    n = width * height
    corners_raw = r.take(_W3E_V12.size * n)
    if r.rest():
        raise ValueError("Unexpected trailing data in war3map.w3e")

    w = _BinWriter()
    w.raw(b"W3E!")
    w.pack("iBi", 11, tileset, custom)
    w.pack("i", n_tiles)
    for t in tiles:
        w.raw(t)
    w.pack("i", n_cliffs)
    for c in cliffs:
        w.raw(c)
    w.pack("iiff", width, height, ox, oy)
    out = bytearray(n * _W3E_V11.size)
    for idx, (h, water, tex_word, var, cliff) in enumerate(_W3E_V12.iter_unpack(corners_raw)):
        tex_idx = tex_word & 0x3F
        if tex_idx > 15:
            raise ValueError(f"Tile index {tex_idx} at corner {idx} exceeds 4-bit v11 limit")
        if tex_word >> 10:
            raise ValueError(f"Unexpected high bits 0x{tex_word:04x} in v12 texture word")
        flags = (tex_word >> 6) & 0xF
        _W3E_V11.pack_into(out, idx * _W3E_V11.size, h, water, tex_idx | (flags << 4), var, cliff)
    w.raw(bytes(out))
    return w.getvalue()


def parse_doo_50b(data: bytes) -> tuple[int, int, int, list[tuple[bytes, int]]]:
    """Parse classic 50-byte-per-doodad war3map.doo (WC3 <=1.31.1), returning (ver, subver, specials, [(id, editor_id)])."""
    r = _BinReader(data)
    if r.take(4) != b"W3do":
        raise ValueError("Invalid war3map.doo magic")
    ver, subver, count = r.unpack("iii")
    if (ver, subver) != (8, 11):
        raise ValueError(f"Unsupported war3map.doo version {ver}/{subver}")
    items: list[tuple[bytes, int]] = []
    for _ in range(count):
        did = r.take(4)
        _var = r.i32()
        _xyz_ang_scale = r.take(7 * 4)
        _flags, _life = r.u8(), r.u8()
        _item_table = r.i32()
        n_sets = r.i32()
        for _ in range(n_sets):
            n_items = r.i32()
            r.take(n_items * 8)
        editor_id = r.i32()
        items.append((did, editor_id))
    _special_ver = r.i32()
    n_special = r.i32()
    r.take(n_special * 16)
    if r.rest():
        raise ValueError("Unexpected trailing data in 50-byte war3map.doo")
    return ver, subver, n_special, items


def downgrade_doo_remove_skin(data: bytes) -> bytes:
    """Strip Reforged 4-byte skin_id from v8/11 war3map.doo doodad records (54B -> 50B)."""
    r = _BinReader(data)
    if r.take(4) != b"W3do":
        raise ValueError("Invalid war3map.doo magic")
    ver, subver, count = r.unpack("iii")
    if (ver, subver) != (8, 11):
        raise ValueError(f"Unsupported war3map.doo version {ver}/{subver}")

    w = _BinWriter()
    w.raw(b"W3do")
    w.pack("iii", ver, subver, count)
    for idx in range(count):
        did = r.take(4)
        var = r.i32()
        xyz_ang_scale = r.take(7 * 4)
        skin = r.take(4)
        if skin != did:
            raise ValueError(f"Doodad {idx} has skin {skin!r} != id {did!r}")
        flags, life = r.u8(), r.u8()
        item_table = r.i32()
        n_sets = r.i32()
        w.raw(did)
        w.pack("i", var)
        w.raw(xyz_ang_scale)
        w.pack("BBii", flags, life, item_table, n_sets)
        for _ in range(n_sets):
            n_items = r.i32()
            w.pack("i", n_items)
            w.raw(r.take(n_items * 8))
        editor_id = r.i32()
        w.pack("i", editor_id)

    special_ver = r.i32()
    n_special = r.i32()
    w.pack("ii", special_ver, n_special)
    w.raw(r.take(n_special * 16))
    if r.rest():
        raise ValueError("Unexpected trailing data in war3map.doo")
    return w.getvalue()


def downgrade_objmods_v3_to_v2(data: bytes, *, levels: bool) -> bytes:
    """Downgrade war3map.w3u/.w3t/.w3b/.w3d/.w3a/.w3q/.w3h from v3 to v2."""
    r = _BinReader(data)
    ver = r.i32()
    if ver == 2:
        return data
    if ver != 3:
        raise ValueError(f"Unsupported object data version {ver}")

    w = _BinWriter()
    w.pack("i", 2)
    for _table in range(2):
        count = r.i32()
        w.pack("i", count)
        for _entry in range(count):
            base_id = r.take(4)
            new_id = r.take(4)
            sets = r.i32()
            if sets != 1:
                raise ValueError(f"Object {base_id!r} has {sets} modification sets; expected 1")
            _set_flag = r.i32()
            n_mods = r.i32()
            w.raw(base_id)
            w.raw(new_id)
            w.pack("i", n_mods)
            for _mod in range(n_mods):
                mod_id = r.take(4)
                var_type = r.i32()
                w.raw(mod_id)
                w.pack("i", var_type)
                if levels:
                    lvl, ptr = r.unpack("ii")
                    w.pack("ii", lvl, ptr)
                if var_type == 0:
                    w.pack("i", r.i32())
                elif var_type in (1, 2):
                    w.pack("f", r.f32())
                elif var_type == 3:
                    w.cstr(r.cstr())
                else:
                    raise ValueError(f"Unknown mod var_type {var_type}")
                w.raw(r.take(4))
    if r.rest():
        raise ValueError("Unexpected trailing data in object modification file")
    return w.getvalue()


def _import_wc3mcp_mdx():
    import_wc3mcp_modules()
    from wc3mcp.formats import mdx as mdx_mod
    return mdx_mod


def get_mdx_version(data: bytes) -> int | None:
    """Return MDX VERS uint32 if data is an MDLX binary, else None."""
    if len(data) < 16 or data[:4] != b"MDLX" or data[4:8] != b"VERS":
        return None
    sz = struct.unpack_from("<I", data, 8)[0]
    if sz != 4:
        return None
    return struct.unpack_from("<I", data, 12)[0]


def downgrade_mdx_to_800(data: bytes) -> bytes:
    """Downgrade an MDX >800 binary (e.g. v900/v1100/v1800) to WC3 1.31.1 v800."""
    ver = get_mdx_version(data)
    if ver is None or ver <= 800:
        return data
    mdx_mod = _import_wc3mcp_mdx()
    parsed = mdx_mod.parse(data)
    cleaned_chunks = []
    for tag, value in parsed["chunks"]:
        if tag in ("CORN", "FAFX", "BPOS"):
            continue
        if tag == "GEOS":
            for g in value:
                g.pop("tangents", None)
                g.pop("skin", None)
                g.pop("lod", None)
                g.pop("lod_name", None)
        cleaned_chunks.append([tag, value])
    out = mdx_mod.serialize({"version": 800, "chunks": cleaned_chunks})
    # Verify round-trip parse at v800
    mdx_mod.parse(out)
    return out


_MDX_DDS_RE = re.compile(rb"(?i)\.dds\x00")


def make_unknown_span_transformer() -> tuple[Callable[[bytes], bytes], dict[str, int]]:
    """Return a span transformer for unnamed MPQ blocks plus live conversion stats."""
    stats = {"mdx_downgraded": 0, "mdx_dds_rewritten": 0}

    def transform(data: bytes) -> bytes:
        ver = get_mdx_version(data)
        if ver is None:
            return data
        out = data
        if ver > 800:
            stats["mdx_downgraded"] += 1
            out = downgrade_mdx_to_800(out)
        if _MDX_DDS_RE.search(out):
            out, count = _MDX_DDS_RE.subn(b".blp\x00", out)
            if count:
                stats["mdx_dds_rewritten"] += 1
        return out

    return transform, stats


REFORGED_ONLY_MOD_FIELDS: dict[str, frozenset[bytes]] = {
    "w3u": frozenset({b"upor", b"uabs", b"wurs"}),
    "w3t": frozenset({b"ista", b"wurs"}),
    "w3a": frozenset({b"wurs", b"Sta5", b"arng", b"Ime1", b"Ime2"}),
}

REFORGED_W3A_BASE_MAP: dict[bytes, bytes] = {
    b"AIss": b"AIsr",
    b"Aosp": b"ACev",
    b"AIme": b"ACev",
}

_DDS_EXT_RE = re.compile(r"\.dds\b", re.IGNORECASE)
_CMDBTN_TGA_RE = re.compile(r"(CommandButtons[^\"']*?)\.tga\b", re.IGNORECASE)


def sanitize_objmods_for_131(v2_data: bytes, ext: str, *, russian: bool = False) -> bytes:
    """Strip Reforged-only object fields, remap Reforged ability bases, and rewrite .dds -> .blp."""
    import_wc3mcp_modules()
    from wc3mcp.formats import objmods

    levels = ext in LEVEL_OBJ_EXTS
    om = objmods.parse(v2_data, levels=levels)
    drop_fields = REFORGED_ONLY_MOD_FIELDS.get(ext, frozenset())

    well_discount = 0.0
    if ext == "w3a":
        keeper_passive = next((a for a in om.custom if a.new_id == b"A7ME" and a.base_id == b"AIme"), None)
        if keeper_passive:
            well_discount = next(float(m.value) for m in keeper_passive.mods if m.id == b"Ime1")

    for entry in om.original + om.custom:
        orig_base = entry.base_id
        if ext == "w3a" and orig_base in REFORGED_W3A_BASE_MAP:
            entry.base_id = REFORGED_W3A_BASE_MAP[orig_base]
        kept_mods = []
        for m in entry.mods:
            if m.id in drop_fields:
                continue
            if well_discount and entry.new_id in (b"A7H1", b"A85S") and m.id == b"amcs":
                m.value = math.ceil(int(m.value) * (1 - well_discount))
            if ext == "w3u" and m.id == b"udty" and isinstance(m.value, str) and m.value.lower() == "light":
                m.value = "small"
            if m.var_type == objmods.STRING and isinstance(m.value, str):
                if ext == "w3a" and m.id == b"aart":
                    m.value = m.value.replace("BTNScoutTower.blp", "BTNHumanWatchTower.blp")
                    m.value = m.value.replace("BTNFlameStrike.blp", "BTNWallOfFire.blp")
                if ".dds" in m.value.lower():
                    m.value = _DDS_EXT_RE.sub(".blp", m.value)
                if ".tga" in m.value.lower() and "commandbuttons" in m.value.lower():
                    m.value = _CMDBTN_TGA_RE.sub(r"\1.blp", m.value)
            kept_mods.append(m)
        entry.mods = kept_mods
        if ext == "w3a" and entry.base_id == b"ACev" and orig_base in (b"Aosp", b"AIme"):
            if not any(m.id == b"Eev1" for m in entry.mods):
                max_lvl = max((int(m.value) for m in entry.mods if m.id == b"alev"), default=1)
                for lvl in range(1, max(1, max_lvl) + 1):
                    entry.mods.append(
                        objmods.Mod(id=b"Eev1", var_type=objmods.UNREAL, value=0.0, level=lvl, pointer=1)
                    )

    if russian:
        translate_objects(om, ext)
    return objmods.serialize(om)


def _snap_pot_dim(n: int) -> int:
    clamped = max(4, min(512, n))
    if (clamped & (clamped - 1)) == 0:
        return clamped
    low = 1 << (clamped.bit_length() - 1)
    high = min(512, low << 1)
    return high if (high - clamped) < (clamped - low) else low


def convert_dds_to_blp1(dds_bytes: bytes, *, resize: tuple[int, int] | None = None) -> bytes:
    """Decode a DDS texture and encode it as WC3 1.31.1 BLP1 (snapping non-POT or >512 sizes)."""
    blp_mod, _ = import_wc3mcp_modules()
    img = Image.open(io.BytesIO(dds_bytes)).convert("RGBA")
    target_size = resize if resize is not None else (_snap_pot_dim(img.width), _snap_pot_dim(img.height))
    if img.size != target_size:
        img = img.resize(target_size, Image.Resampling.LANCZOS)
    return blp_mod.encode(img)


def synthesize_disbtn_blp1(blp_bytes: bytes) -> bytes:
    """Create a darkened WC3 1.31.1 DISBTN BLP1 icon from a custom BTN BLP1 icon."""
    blp_mod, _ = import_wc3mcp_modules()
    img = blp_mod.decode(blp_bytes).convert("RGBA")
    r, g, b, a = img.split()
    darken = lambda c: int(c * 0.38)
    dark = Image.merge("RGBA", (r.point(darken), g.point(darken), b.point(darken), a))
    return blp_mod.encode(dark)


_ASSET_SCAN_RE = re.compile(
    rb"[A-Za-z0-9_.\-/\\: ()\[\]'\+]+\.(?:mdx|mdl|blp|dds|tga)",
    re.IGNORECASE,
)

_QUOTED_STEM_RE = re.compile(rb"['\"]([A-Za-z0-9_.\-/\\]{2,140})['\"]")
_PLAIN_STEM_RE = re.compile(rb"^[A-Za-z0-9_.\-/\\]{2,140}$")
WURST_C_STR_RE = re.compile(rb'_c\((\d+),"([0-9a-fA-F]+)"\)')


def _add_extensionless_dds_candidates(raw_stem: str, cands: set[str]) -> None:
    stem = raw_stem.strip().replace("/", "\\").replace("\\\\", "\\")
    if not stem or len(stem) > 140:
        return
    leaf = stem.rsplit("\\", 1)[-1]
    if "." in leaf:
        return
    probes = [
        stem,
        "war3mapImported\\" + stem,
        leaf,
        "war3mapImported\\" + leaf,
        "Textures\\" + leaf,
    ]
    if leaf.lower().startswith("btn"):
        probes.append("ReplaceableTextures\\CommandButtons\\" + leaf)
        probes.append("ReplaceableTextures\\CommandButtonsDisabled\\DIS" + leaf)
    for base in probes:
        cands.add(base + ".dds")


def decode_wurst_string(match: re.Match[bytes]) -> bytes:
    key = int(match[1])
    return bytes(b ^ ((key + j * 131) & 0xFF) for j, b in enumerate(bytes.fromhex(match[2].decode()), 1))


def _iter_decoded_wurst_strings(data: bytes):
    """Yield decoded Wurst `_c(k, hex)` string literals from raw bytes."""
    for m in WURST_C_STR_RE.finditer(data):
        s = m.group(2)
        if len(s) & 1:
            continue
        yield decode_wurst_string(m)


def _add_asset_candidates(chunk: bytes, cands: set[str], *, allow_extensionless: bool = False) -> None:
    for m in _ASSET_SCAN_RE.finditer(chunk):
        raw = (
            m.group()
            .decode("utf-8", "ignore")
            .strip()
            .replace("/", "\\")
            .lstrip(" :\"'(,")
            .replace("\\\\", "\\")
        )
        if not raw or len(raw) > 200:
            continue
        leaf = raw.rsplit("\\", 1)[-1]
        for base in (
            raw,
            "war3mapImported\\" + raw,
            leaf,
            "war3mapImported\\" + leaf,
            "Textures\\" + leaf,
        ):
            cands.add(base)
            low = base.lower()
            if low.endswith((".blp", ".tga")):
                cands.add(base[:-4] + ".dds")
            for marker, prefix in (
                ("commandbuttons\\btn", "CommandButtonsDisabled\\DISBTN"),
                ("passivebuttons\\pasbtn", "CommandButtonsDisabled\\DISPASBTN"),
                ("commandbuttons\\pasbtn", "CommandButtonsDisabled\\DISPASBTN"),
                ("commandbuttons\\atc", "CommandButtonsDisabled\\DISATC"),
            ):
                if marker in low:
                    idx = low.index(marker)
                    dis = base[:idx] + prefix + base[idx + len(marker) :]
                    cands.add(dis)
                    if dis.lower().endswith((".blp", ".tga")):
                        cands.add(dis[:-4] + ".dds")
    if allow_extensionless and _PLAIN_STEM_RE.match(chunk):
        _add_extensionless_dds_candidates(chunk.decode("utf-8", "ignore"), cands)
    for m in _QUOTED_STEM_RE.finditer(chunk):
        _add_extensionless_dds_candidates(m.group(1).decode("utf-8", "ignore"), cands)


def recover_dds_paths(
    arch: ma.MPQArchive,
    valid_spans: dict[ma.SpanKey, bytes] | None = None,
) -> dict[ma.SpanKey, list[str]]:
    """Recover all MPQ filenames corresponding to valid DDS spans."""
    spans = valid_spans if valid_spans is not None else ma.extract_valid_unencrypted_spans(arch)
    dds_hash_to_sk: dict[tuple[int, int], ma.SpanKey] = {}
    for ha, hb, _, _, bi in arch.hashes:
        if bi >= len(arch.blocks):
            continue
        blk = arch.blocks[bi]
        sk: ma.SpanKey = (blk.pos, blk.csize, blk.fsize, blk.flags)
        if sk in spans and spans[sk][:4] == b"DDS ":
            dds_hash_to_sk[(ha, hb)] = sk

    cands: set[str] = {"FullScreen.dds", "war3mapMap.dds", "war3mapPreview.dds"}
    for sk, data in spans.items():
        if data[:4] in (b"BLP1", b"DDS "):
            continue
        _add_asset_candidates(data, cands)
        if b"_c(" in data:
            for decoded in _iter_decoded_wurst_strings(data):
                _add_asset_candidates(decoded, cands, allow_extensionless=True)

    matched: dict[ma.SpanKey, list[str]] = {}
    seen_lower: dict[ma.SpanKey, set[str]] = {}
    for cand in sorted(cands):
        key = (ma.hash_string(cand, ma.HASH_A), ma.hash_string(cand, ma.HASH_B))
        sk = dds_hash_to_sk.get(key)
        if sk is not None and cand.lower().endswith(".dds"):
            low = cand.lower()
            if sk not in seen_lower:
                seen_lower[sk] = set()
                matched[sk] = []
            if low not in seen_lower[sk]:
                seen_lower[sk].add(low)
                matched[sk].append(cand)
    return matched


def fix_toc_for_131(raw: bytes) -> bytes:
    """Normalize TOC line endings to CRLF and ensure a trailing blank line for WC3 1.31.1."""
    text = raw.decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n")
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    if not lines:
        return b"\r\n\r\n"
    return ("\r\n".join(lines) + "\r\n\r\n").encode("utf-8")


_FDF_USE_ACTIVE_RE = re.compile(r"(?im)^[ \t]*UseActiveContext\s*,?[ \t]*(?://.*)?\n")


def fix_fdf_for_131(raw: bytes) -> bytes:
    """Normalize FDF line endings to CRLF and strip Reforged-breaking UseActiveContext for WC3 1.31.1."""
    text = raw.decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n")
    if not text.endswith("\n"):
        text += "\n"
    text = _FDF_USE_ACTIVE_RE.sub("", text)
    return text.replace("\n", "\r\n").encode("utf-8")
