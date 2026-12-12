"""Give each wave its own attack range on Warcraft III 1.31.1."""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path
import re
import string

from lua_compat import rawcode_to_int
from project_config import import_wc3mcp_modules


# A full set of 70 forms per shooter exhausts memory in the 32-bit client.
CONCURRENT_RANGES = 16


def _suffix(index: int) -> str:
    chars = string.digits + string.ascii_uppercase
    return chars[index // 1296] + chars[index // 36 % 36] + chars[index % 36]


def _patch_setters(lua: str) -> str:
    for name, result in (
        ("NewPerks_SniperApplyRange", "return __cf131_setRange(u,newRange,true)"),
        ("NewPerks_DuelRange56Apply", "return __cf131_setRange(u,90)"),
    ):
        start = lua.index("function " + name + "(")
        end = lua.index("\nend", start)
        begin = lua.index("    local r0, r1 = 0, 0", start, end)
        lua = lua[:begin] + "    " + result + lua[end:]
    setter = "BlzSetUnitWeaponRealField(u,UNIT_WEAPON_RF_ATTACK_RANGE,0,rec.siegeRange)"
    if lua.count(setter) != 1:
        raise ValueError("Missing Masquerade siege range")
    lua = lua.replace(setter, "__cf131_setRange(u,rec.siegeRange)")
    start = lua.index("function NewPerks_ApplySniperBurden(")
    begin = lua.index("    if BlzGetUnitAttackCooldown ~= nil", start)
    end = lua.index("    NewPerks_Defer(0.0, NewPerks_SniperFinishGrant", begin)
    penalty = lua[begin:end].replace("0.05 * stack * strength", "receipt.penalty")
    lua = lua[:begin] + lua[end:]
    grant = "    NewPerks_SniperApplyRange(u, receipt.range, receipt.mask, true)"
    receipt = "{range = math.min(baseRange + 100.0 * stack * strength, 100000.0), mask = mask,"
    if lua.count(grant) != 1 or lua.count(receipt) != 1:
        raise ValueError("Missing Sniper's Burden grant")
    lua = lua.replace(receipt, receipt + " penalty = 0.05 * stack * strength, marker = marker,")
    return lua.replace(grant, """    local mask = receipt.mask
    if not NewPerks_SniperApplyRange(u, receipt.range, mask, true) then
        UnitRemoveAbility(u, receipt.marker)
        return
    end
    SetUnitAcquireRange(u, receipt.range + 50)
""" + penalty)


def add_range_forms(files: dict[str, bytes], additions: dict[str, bytes], lua: str, meta: dict[int, int]) -> str:
    import_wc3mcp_modules()
    from wc3mcp.formats import objmods as om

    units = om.parse(files["war3map.w3u"], levels=False)
    abilities = om.parse(files["war3map.w3a"], levels=True)
    upgrades = om.ObjectMods(version=2, levels=True)
    if "war3map.w3q" in files:
        raise ValueError("The source already defines custom upgrades")
    ranged = lua.split("NewPerks_CritRangedTypes={", 1)[1].split("}", 1)[0]
    shooters = set(re.findall(r"FourCC\('(.{4})'\)", ranged))
    tier = lua.split("function NewPerks_BuildBattleRushSets()", 1)[1].split("}", 1)[0]
    low = set(re.findall(r"'(.{4})'", tier))
    by_id = {
        (u.new_id if u.new_id != bytes(4) else u.base_id).decode("ascii"): u
        for u in units.original + units.custom
    }
    steps = defaultdict(set)
    for code, unit in by_id.items():
        for field in unit.mods:
            if field.id == b"utra":
                for child in field.value.split(","):
                    steps[child].add(100 if code in low else 20)

    # Serenity trains e00E. Its train-finish handler creates the two actual shooters.
    for twin in ("n02K", "n02L"):
        steps[twin].update(steps["e00E"])

    known = lua.split("NewPerks_CritKnownTypes={", 1)[1].split("}", 1)[0]
    known_types = set(re.findall(r"FourCC\('(.{4})'\)", known))
    shooters.update(code for code in steps.keys() - known_types if code in by_id and not meta[rawcode_to_int(code)] & 128)
    fixed = defaultdict(set)
    for code in sorted(shooters & by_id.keys()):
        packed = meta[rawcode_to_int(code)]
        first = (packed >> 12) & 0x1ffff
        fixed[code].add(90)
        if packed & 64:
            steps.pop(code, None)
        elif code in steps and (packed >> 3) & 7 == 3 and first > 200:
            fixed["u9MW"].add(first)

    used = {u.new_id for u in units.custom + abilities.custom}

    def morph(ability: bytes, source: str, target: str) -> None:
        abilities.custom.append(om.ObjectEntry(b"Abrf", ability, [
            om.Mod(b"areq", om.STRING, ""), om.Mod(b"achd", om.INT, 0),
            om.Mod(b"Eme1", om.STRING, target, level=1, pointer=1),
            om.Mod(b"Emeu", om.STRING, source, level=1),
            om.Mod(b"Eme2", om.INT, 1, level=1, pointer=2),
        ]))

    first_form = len(units.custom)

    def add_form(code: str, distance: int, step: int = 0) -> int:
        original = by_id[code]
        suffix = _suffix(len(units.custom) - first_form)
        form, ability, tech = ("v" + suffix).encode(), ("Q" + suffix).encode(), "J" + suffix
        back = ("K" + suffix).encode()
        if used.intersection((form, ability, tech.encode(), back)):
            raise ValueError(f"Range form ID collision: {suffix}")
        mods = [m for m in original.mods if m.id not in (b"ua1r", b"ua2r")]
        mods.extend([om.Mod(b"ua1r", om.INT, distance), om.Mod(b"ua2r", om.INT, distance)])
        if step:
            mods = [m for m in mods if m.id != b"upgr"] + [om.Mod(b"upgr", om.STRING, tech)]
            upgrades.custom.append(om.ObjectEntry(b"Rhri", tech.encode(), [
                om.Mod(b"ginh", om.INT, 0), om.Mod(b"glvl", om.INT, 70),
                om.Mod(b"gba1", om.UNREAL, float(step)), om.Mod(b"gmo1", om.UNREAL, float(step)),
            ]))
        units.custom.append(om.ObjectEntry(original.base_id, form, mods))
        morph(ability, code, form.decode())
        if step:
            morph(back, form.decode(), code)
        return rawcode_to_int(form)

    catalog = []
    for code, distances in sorted(fixed.items()):
        uid = rawcode_to_int(code)
        packed = meta[uid]
        base = max((packed >> 12) & 0x1ffff, packed >> 29 if (packed >> 9) & 7 else 0)
        choices = [f"[{d}]={add_form(code, d)}" for d in sorted(distances)]
        for step in sorted(steps[code]):
            ids = [str(add_form(code, base, step)) for _ in range(CONCURRENT_RANGES)]
            choices.append(f"step{step}={{" + ",".join(ids) + "}")
        catalog.append(f"[{uid}]={{" + ",".join(choices) + "}")

    additions["war3map.w3q"] = om.serialize(upgrades)
    files["war3map.w3u"] = om.serialize(units)
    files["war3map.w3a"] = om.serialize(abilities)
    runtime = (Path(__file__).resolve().parents[1] / "data/range_forms.lua").read_text("utf-8")
    runtime = runtime.replace("-- RANGE_FORMS", ",\n".join(catalog))
    return _patch_setters(lua).replace("--W3P", runtime + "\n--W3P", 1)
