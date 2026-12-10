"""Lua 1.31.1 compatibility shim generator and unit cost table builder."""
from __future__ import annotations

import json
from pathlib import Path
import re
import struct

from project_config import import_wc3mcp_modules

SHIM_BEGIN = "-- BEGIN WC3 1.31.1 COMPAT SHIM"
SHIM_END = "-- END WC3 1.31.1 COMPAT SHIM"
W3P_ANCHOR = "--W3P"


def rawcode_to_int(code: bytes | str) -> int:
    raw = code.encode("latin1") if isinstance(code, str) else code
    if len(raw) != 4:
        raise ValueError(f"Expected 4-byte rawcode, got {code!r}")
    return struct.unpack(">I", raw)[0]


def build_unit_cost_table(base_costs_json: Path, w3u_bytes: bytes) -> dict[int, tuple[int, int, int, int]]:
    """Merge WC3 1.31.1 base unit costs and weapon masks with war3map.w3u overrides."""
    import_wc3mcp_modules()
    from wc3mcp.formats import objmods

    raw_base: dict[str, list[int]] = json.loads(base_costs_json.read_text(encoding="utf-8"))
    costs: dict[int, tuple[int, int, int, int]] = {
        rawcode_to_int(uid): (
            int(vals[0]),
            int(vals[1]),
            int(vals[2]),
            int(vals[3]) if len(vals) > 3 else 0,
        )
        for uid, vals in raw_base.items()
    }

    om = objmods.parse(w3u_bytes, levels=False)

    def apply_mods(initial: tuple[int, int, int, int], mods: list) -> tuple[int, int, int, int]:
        gold, wood, bldt, uaen = initial
        for mod in mods:
            if mod.id == b"ugol":
                gold = int(mod.value)
            elif mod.id == b"ulum":
                wood = int(mod.value)
            elif mod.id == b"ubld":
                bldt = int(mod.value)
            elif mod.id == b"uaen":
                uaen = int(mod.value)
        return gold, wood, bldt, uaen

    for entry in om.original:
        uid = rawcode_to_int(entry.base_id)
        costs[uid] = apply_mods(costs.get(uid, (0, 0, 0, 0)), entry.mods)

    for entry in om.custom:
        base_uid = rawcode_to_int(entry.base_id)
        new_uid = rawcode_to_int(entry.new_id)
        costs[new_uid] = apply_mods(costs.get(base_uid, (0, 0, 0, 0)), entry.mods)

    return costs


def _format_lua_int_map(name: str, items: list[tuple[int, int]]) -> str:
    if not items:
        return f"local {name} = {{}}"
    chunks: list[str] = []
    for i in range(0, len(items), 12):
        part = ",".join(f"[{k}]={v}" for k, v in items[i : i + 12])
        chunks.append(part)
    return f"local {name} = {{\n" + ",\n".join(chunks) + "\n}"


def render_compat_shim(unit_costs: dict[int, tuple[int, int, int, int]]) -> str:
    gold_items = [(k, v[0]) for k, v in sorted(unit_costs.items()) if v[0] != 0]
    wood_items = [(k, v[1]) for k, v in sorted(unit_costs.items()) if v[1] != 0]
    bldt_items = [(k, v[2]) for k, v in sorted(unit_costs.items()) if v[2] != 0]
    uaen_items = [(k, v[3]) for k, v in sorted(unit_costs.items()) if len(v) > 3 and v[3] != 0]

    parts = [
        SHIM_BEGIN,
        _format_lua_int_map("__CF131_GOLD", gold_items),
        _format_lua_int_map("__CF131_WOOD", wood_items),
        _format_lua_int_map("__CF131_BLDT", bldt_items),
        _format_lua_int_map("__CF131_UAEN", uaen_items),
        """if UnitAlive == nil then
    function UnitAlive(u)
        return u ~= nil and GetUnitTypeId(u) ~= 0 and not IsUnitType(u, UNIT_TYPE_DEAD)
    end
end
if GetUnitGoldCost == nil then
    function GetUnitGoldCost(uid)
        return __CF131_GOLD[uid] or 0
    end
end
if BlzGetUnitGoldCost == nil then
    function BlzGetUnitGoldCost(uid)
        return __CF131_GOLD[uid] or 0
    end
end
if GetUnitWoodCost == nil then
    function GetUnitWoodCost(uid)
        return __CF131_WOOD[uid] or 0
    end
end
if GetUnitBuildTime == nil then
    function GetUnitBuildTime(uid)
        return __CF131_BLDT[uid] or 0
    end
end
if SUBANIM_TYPE_ALTERNATE == nil and SUBANIM_TYPE_ALTERNATE_EX ~= nil then
    SUBANIM_TYPE_ALTERNATE = SUBANIM_TYPE_ALTERNATE_EX
end
if SetPlayerAllianceStateAllyBJ == nil then
    function SetPlayerAllianceStateAllyBJ(sourcePlayer, otherPlayer, flag)
        SetPlayerAlliance(sourcePlayer, otherPlayer, ALLIANCE_PASSIVE, flag)
        SetPlayerAlliance(sourcePlayer, otherPlayer, ALLIANCE_HELP_REQUEST, flag)
        SetPlayerAlliance(sourcePlayer, otherPlayer, ALLIANCE_HELP_RESPONSE, flag)
        SetPlayerAlliance(sourcePlayer, otherPlayer, ALLIANCE_SHARED_XP, flag)
        SetPlayerAlliance(sourcePlayer, otherPlayer, ALLIANCE_SHARED_SPELLS, flag)
    end
end
if SetEnemyStartLocPrioCount == nil then
    function SetEnemyStartLocPrioCount() end
end
if SetEnemyStartLocPrio == nil then
    function SetEnemyStartLocPrio() end
end
if MathRound == nil then
    function MathRound(x)
        if type(x) ~= "number" then return 0 end
        if x >= 0 then return math.floor(x + 0.5) end
        return math.ceil(x - 0.5)
    end
end
if BlzStartUnitAbilityCooldown == nil then
    function BlzStartUnitAbilityCooldown() end
end
-- WC3 1.31.1 crashes with ACCESS_VIOLATION in BlzFrameSetLevel on dynamically created frames.
function BlzFrameSetLevel() end
if BlzUnitClearOrders == nil then
    function BlzUnitClearOrders(u)
        if u ~= nil and IssueImmediateOrderById ~= nil then
            IssueImmediateOrderById(u, 851972)
        end
    end
end
if BlzGetEventIsAttack == nil then
    function BlzGetEventIsAttack()
        if BlzGetEventDamageType == nil or BlzGetEventAttackType == nil then
            return false
        end
        return BlzGetEventDamageType() == DAMAGE_TYPE_NORMAL
            and BlzGetEventAttackType() ~= ATTACK_TYPE_NORMAL
    end
end
if not __CF131_WEAPON_HOOKED then
    __CF131_WEAPON_HOOKED = true
    local function __cf131_hasWeapon(u, index)
        if u == nil or type(index) ~= "number" or index < 0 or index > 1 then
            return false
        end
        local uid = GetUnitTypeId(u)
        if uid == 0 then return false end
        local mask = __CF131_UAEN[uid] or 0
        return (mask & (1 << index)) ~= 0
    end
    local function __cf131_wrapWeaponGetter(orig, fallback)
        if orig == nil then return nil end
        return function(u, field, index)
            if not __cf131_hasWeapon(u, index) then return fallback end
            return orig(u, field, index)
        end
    end
    local function __cf131_wrapWeaponSetter(orig)
        if orig == nil then return nil end
        return function(u, field, index, value)
            if not __cf131_hasWeapon(u, index) then return false end
            return orig(u, field, index, value)
        end
    end
    BlzGetUnitWeaponBooleanField = __cf131_wrapWeaponGetter(BlzGetUnitWeaponBooleanField, false)
    BlzGetUnitWeaponIntegerField = __cf131_wrapWeaponGetter(BlzGetUnitWeaponIntegerField, 0)
    BlzGetUnitWeaponRealField = __cf131_wrapWeaponGetter(BlzGetUnitWeaponRealField, 0.0)
    BlzGetUnitWeaponStringField = __cf131_wrapWeaponGetter(BlzGetUnitWeaponStringField, "")
    BlzSetUnitWeaponBooleanField = __cf131_wrapWeaponSetter(BlzSetUnitWeaponBooleanField)
    BlzSetUnitWeaponIntegerField = __cf131_wrapWeaponSetter(BlzSetUnitWeaponIntegerField)
    BlzSetUnitWeaponRealField = __cf131_wrapWeaponSetter(BlzSetUnitWeaponRealField)
    BlzSetUnitWeaponStringField = __cf131_wrapWeaponSetter(BlzSetUnitWeaponStringField)
end
if BlzFrameSetTexture ~= nil and not __CF131_TEX_HOOKED then
    __CF131_TEX_HOOKED = true
    local __cf131_origSetTexture = BlzFrameSetTexture
    function BlzFrameSetTexture(frame, texFile, flag, blend)
        if type(texFile) == "string" and string.lower(string.sub(texFile, -4)) == ".dds" then
            texFile = string.sub(texFile, 1, -5) .. ".blp"
        end
        return __cf131_origSetTexture(frame, texFile, flag, blend)
    end
end
if BlzCreateFrame ~= nil and not __CF131_FRAME_HOOKED then
    __CF131_FRAME_HOOKED = true
    local __cf131_origCreateFrame = BlzCreateFrame
    local __cf131_tocLoaded = false
    function BlzCreateFrame(name, owner, priority, createContext)
        if name == "BoxedTextBackgroundTemplate" and not __cf131_tocLoaded then
            __cf131_tocLoaded = true
            if BlzLoadTOCFile ~= nil then
                pcall(BlzLoadTOCFile, "war3mapImported\\\\cfperks_compat.toc")
            end
        end
        local fh = __cf131_origCreateFrame(name, owner, priority, createContext)
        if fh == nil and name == "BoxedTextBackgroundTemplate" and BlzCreateFrameByType ~= nil then
            fh = BlzCreateFrameByType(
                "BACKDROP",
                "BoxedTextBackgroundTemplate",
                owner,
                "EscMenuControlBackdropTemplate",
                createContext or 0
            )
        end
        return fh
    end
end""",
        SHIM_END,
    ]
    return "\n".join(parts) + "\n"


def patch_war3map_lua(lua_text: str, unit_costs: dict[int, tuple[int, int, int, int]]) -> str:
    """Inject the 1.31.1 compat shim after the legal notice and before --W3P / _g bindings."""
    normalized = lua_text.replace("\r\n", "\n")
    if SHIM_BEGIN in normalized:
        raise ValueError("war3map.lua already contains WC3 1.31.1 compat shim")
    anchor_idx = normalized.find(W3P_ANCHOR)
    if anchor_idx == -1:
        raise ValueError(f"Could not find {W3P_ANCHOR!r} anchor in war3map.lua")
    notice_end = normalized.find("]==]")
    if notice_end == -1 or notice_end > anchor_idx:
        raise ValueError("Expected legal notice block ']==]' before --W3P")

    shim = render_compat_shim(unit_costs)
    body = re.sub(r"(?i)\.dds(?=['\"])", ".blp", normalized[anchor_idx:])
    patched = normalized[:anchor_idx] + shim + body
    # WC3 1.31.1 loads Blizzard.j after top-level war3map.lua runs, so _g[...]
    # must fall back to _G dynamically once Blizzard.j globals are populated.
    old_g = "local _g={}"
    new_g = "local _g=setmetatable({},{__index=_G})"
    if old_g in patched:
        patched = patched.replace(old_g, new_g, 1)
    return patched
