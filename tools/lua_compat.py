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


_DEF_TYPE_MAP: dict[str, int] = {
    "light": 0,
    "small": 0,
    "medium": 1,
    "large": 2,
    "fort": 3,
    "normal": 4,
    "hero": 5,
    "divine": 6,
    "none": 7,
    "_": 7,
    "": 7,
}

_ATK_TYPE_MAP: dict[str, int] = {
    "spells": 0,
    "normal": 1,
    "pierce": 2,
    "siege": 3,
    "magic": 4,
    "chaos": 5,
    "hero": 6,
    "unknown": 0,
    "_": 0,
    "": 0,
}


_UnitMeta = tuple[str, str, str, int, str, str, str, int, int]


def _pack_unit_meta(raw: _UnitMeta) -> int:
    def_s, atk_s, weap_tp, uaen, movetp, utyp, atk2_s, range1, range2 = raw
    def_v = _DEF_TYPE_MAP.get(def_s.strip().lower(), 7) & 0x7
    atk_v = (_ATK_TYPE_MAP.get(atk_s.strip().lower(), 0) if (uaen & 1) else 0) & 0x7
    atk2_v = (_ATK_TYPE_MAP.get(atk2_s.strip().lower(), 0) if (uaen & 2) else 0) & 0x7
    fly = 1 if movetp.strip().lower() == "fly" else 0
    melee = 2 if ((uaen & 1) and weap_tp.strip().lower() == "normal") else 0
    mech = 4 if "mechanical" in [p.strip().lower() for p in utyp.split(",")] else 0
    if not uaen:
        range1 = range2 = 0
    if not (0 <= range1 < 2**17 and 0 <= range2 < 2**17):
        raise ValueError(f"Attack range outside 17-bit field: {range1}, {range2}")
    flags = def_v | (atk_v << 3) | ((fly | melee | mech) << 6) | (atk2_v << 9)
    return flags | (range1 << 12) | (range2 << 29)


def build_unit_meta_table(base_meta_json: Path, w3u_bytes: bytes) -> dict[int, int]:
    """Build packed defense/attack/flag metadata per unit rawcode for fast CFBuilding setup."""
    import_wc3mcp_modules()
    from wc3mcp.formats import objmods

    raw_base: dict[str, list] = json.loads(base_meta_json.read_text(encoding="utf-8"))
    state: dict[int, _UnitMeta] = {
        rawcode_to_int(uid): (
            str(vals[0]),
            str(vals[1]),
            str(vals[2]),
            int(vals[3]),
            str(vals[4]),
            str(vals[5]),
            str(vals[6]) if len(vals) > 6 else "",
            int(vals[7]) if len(vals) > 7 else 0,
            int(vals[8]) if len(vals) > 8 else 0,
        )
        for uid, vals in raw_base.items()
    }
    default_row: _UnitMeta = ("none", "", "", 0, "", "", "", 0, 0)

    def apply_mods(cur: _UnitMeta, mods: list) -> _UnitMeta:
        d, a, wt, ua, mv, tp, a2, r1, r2 = cur
        for mod in mods:
            if mod.id == b"udty":
                d = str(mod.value)
            elif mod.id == b"ua1t":
                a = str(mod.value)
            elif mod.id == b"ua2t":
                a2 = str(mod.value)
            elif mod.id == b"ua1r":
                r1 = int(mod.value)
            elif mod.id == b"ua2r":
                r2 = int(mod.value)
            elif mod.id == b"ua1w":
                wt = str(mod.value)
            elif mod.id == b"uaen":
                ua = int(mod.value)
            elif mod.id == b"umvt":
                mv = str(mod.value)
            elif mod.id == b"utyp":
                tp = str(mod.value)
        return d, a, wt, ua, mv, tp, a2, r1, r2

    om = objmods.parse(w3u_bytes, levels=False)
    for entry in om.original:
        uid = rawcode_to_int(entry.base_id)
        state[uid] = apply_mods(state.get(uid, default_row), entry.mods)
    for entry in om.custom:
        base_uid = rawcode_to_int(entry.base_id)
        new_uid = rawcode_to_int(entry.new_id)
        state[new_uid] = apply_mods(state.get(base_uid, default_row), entry.mods)

    return {uid: _pack_unit_meta(row) for uid, row in state.items()}


def _format_lua_int_map(name: str, items: list[tuple[int, int]]) -> str:
    if not items:
        return f"local {name} = {{}}"
    chunks: list[str] = []
    for i in range(0, len(items), 12):
        part = ",".join(f"[{k}]={v}" for k, v in items[i : i + 12])
        chunks.append(part)
    return f"local {name} = {{\n" + ",\n".join(chunks) + "\n}"


def render_compat_shim(
    unit_costs: dict[int, tuple[int, int, int, int]],
    unit_meta: dict[int, int] | None = None,
) -> str:
    gold_items = [(k, v[0]) for k, v in sorted(unit_costs.items()) if v[0] != 0]
    wood_items = [(k, v[1]) for k, v in sorted(unit_costs.items()) if v[1] != 0]
    bldt_items = [(k, v[2]) for k, v in sorted(unit_costs.items()) if v[2] != 0]
    uaen_items = [(k, v[3]) for k, v in sorted(unit_costs.items()) if len(v) > 3 and v[3] != 0]
    # The 32-bit client cannot shift a Lua number outside the signed integer range.
    metadata = sorted((unit_meta or {}).items())
    umeta_items = [(uid, value & ((1 << 29) - 1)) for uid, value in metadata]
    secondary_ranges = [(uid, value >> 29) for uid, value in metadata if value >> 29]

    parts = [
        SHIM_BEGIN,
        _format_lua_int_map("__CF131_GOLD", gold_items),
        _format_lua_int_map("__CF131_WOOD", wood_items),
        _format_lua_int_map("__CF131_BLDT", bldt_items),
        _format_lua_int_map("__CF131_UAEN", uaen_items),
        _format_lua_int_map("__CF131_UMETA", umeta_items),
        _format_lua_int_map("__CF131_RANGE2", secondary_ranges),
        """__CF131_IN_CFSETUP = 0
-- WC3 1.31.1 FourCC returns 2 values on the Lua stack; truncate to 1 so table constructors {..., FourCC(...)} do not expand an extra bogus element.
if FourCC ~= nil and not __CF131_FOURCC_HOOKED then
    __CF131_FOURCC_HOOKED = true
    local __cf131_origFourCC = FourCC
    function FourCC(s)
        local v = __cf131_origFourCC(s)
        return v
    end
end
if UnitAlive == nil then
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
    local getRemaining = BlzGetUnitAbilityCooldownRemaining
    local endCooldown = BlzEndUnitAbilityCooldown
    local resetUnit = UnitResetCooldown
    local locks = {}
    local function release(lock)
        if locks[lock.ability] ~= lock then return end
        locks[lock.ability] = nil
        DestroyTimer(lock.timer)
        if GetUnitTypeId(lock.unit) ~= 0 and BlzGetUnitAbility(lock.unit, lock.id) == lock.ability then
            BlzUnitDisableAbility(lock.unit, lock.id, false, false)
        end
    end
    function BlzStartUnitAbilityCooldown(u, id, seconds)
        if not u or GetUnitTypeId(u) == 0 then return end
        local ability = BlzGetUnitAbility(u, id)
        if not ability then return end
        if seconds <= 0 then return BlzEndUnitAbilityCooldown(u, id) end
        local lock = locks[ability]
        if not lock then
            if getRemaining(u, id) >= seconds then return end
            lock = {unit = u, id = id, ability = ability, timer = CreateTimer()}
            locks[ability] = lock
            BlzUnitDisableAbility(u, id, true, false)
        end
        TimerStart(lock.timer, seconds, false, function() release(lock) end)
    end
    function BlzGetUnitAbilityCooldownRemaining(u, id)
        local remaining = getRemaining(u, id)
        local lock = locks[BlzGetUnitAbility(u, id)]
        if lock then return math.max(remaining, TimerGetRemaining(lock.timer)) end
        return remaining
    end
    function BlzEndUnitAbilityCooldown(u, id)
        local lock = locks[BlzGetUnitAbility(u, id)]
        if lock then release(lock) end
        endCooldown(u, id)
    end
    function __cf131_resetCooldowns(u)
        local pending = {}
        for _, lock in pairs(locks) do
            if not u or lock.unit == u then pending[#pending + 1] = lock end
        end
        table.sort(pending, function(a, b) return GetHandleId(a.timer) < GetHandleId(b.timer) end)
        for _, lock in ipairs(pending) do release(lock) end
    end
    function UnitResetCooldown(u)
        __cf131_resetCooldowns(u)
        resetUnit(u)
    end
end
-- WC3 1.31.1 crashes with ACCESS_VIOLATION in BlzFrameSetLevel on dynamically created frames.
-- Overridden with a safe Z-order manager inside __CF131_FRAME_HOOKED below.
function BlzFrameSetLevel() end
if not __CF131_ORDER_HOOKED then
    __CF131_ORDER_HOOKED = true
    local __cf131_orderQueues = setmetatable({}, {__mode = "k"})
    local __cf131_orderQueueList = {}
    local __cf131_trackedOrders = {}
    local __cf131_orderQueueTimer = nil
    local __cf131_orderReentry = 0
    local __cf131_origIssueImm = IssueImmediateOrderById
    local __cf131_origIssuePt = IssuePointOrderById
    local __cf131_origIssueTgt = IssueTargetOrderById

    local function __cf131_dispatchQueued(u, item)
        if item == nil then return false end
        item.started = true
        if item.kind == "point" and __cf131_origIssuePt ~= nil then
            return __cf131_origIssuePt(u, item.id, item.x, item.y)
        elseif item.kind == "target" and __cf131_origIssueTgt ~= nil then
            return __cf131_origIssueTgt(u, item.id, item.target)
        elseif item.kind == "imm" and __cf131_origIssueImm ~= nil then
            return __cf131_origIssueImm(u, item.id)
        end
        return false
    end

    local function __cf131_flushOrderUnit(u)
        local q = __cf131_orderQueues[u]
        if q == nil or #q == 0 then
            __cf131_orderQueues[u] = nil
            return false
        end
        if (GetUnitTypeId ~= nil and GetUnitTypeId(u) == 0) or (UnitAlive ~= nil and not UnitAlive(u)) then
            __cf131_orderQueues[u] = nil
            return false
        end
        local cur = GetUnitCurrentOrder ~= nil and GetUnitCurrentOrder(u) or 0
        if cur ~= 0 then
            local front = q[1]
            if front ~= nil and front.kind == "point" and front.started and GetUnitX ~= nil and GetUnitY ~= nil then
                local dx = GetUnitX(u) - front.x
                local dy = GetUnitY(u) - front.y
                if (dx * dx + dy * dy) <= 96 * 96 then
                    table.remove(q, 1)
                else
                    return true
                end
            else
                return true
            end
        else
            if q[1] ~= nil and q[1].started then
                table.remove(q, 1)
            end
        end
        local nxt = q[1]
        if nxt == nil then
            __cf131_orderQueues[u] = nil
            return false
        end
        __cf131_dispatchQueued(u, nxt)
        return true
    end

    local function __cf131_ensureOrderTimer()
        if __cf131_orderQueueTimer ~= nil or CreateTimer == nil or TimerStart == nil then
            return
        end
        __cf131_orderQueueTimer = CreateTimer()
        TimerStart(__cf131_orderQueueTimer, 0.20, true, function()
            local list = __cf131_orderQueueList
            local initialCount = #list
            local kept = 0
            for i = 1, initialCount do
                local u = list[i]
                if __cf131_flushOrderUnit(u) then
                    kept = kept + 1
                    list[kept] = u
                else
                    __cf131_trackedOrders[u] = nil
                end
            end
            -- Native order events can append new units during the scan.
            local count = #list
            table.move(list, initialCount + 1, count, kept + 1)
            for i = kept + count - initialCount + 1, count do
                list[i] = nil
            end
        end)
    end

    local function __cf131_enqueueOrder(u, entry)
        local q = __cf131_orderQueues[u]
        if q == nil then
            q = {}
            __cf131_orderQueues[u] = q
        end
        if not __cf131_trackedOrders[u] then
            __cf131_trackedOrders[u] = true
            __cf131_orderQueueList[#__cf131_orderQueueList + 1] = u
            __cf131_ensureOrderTimer()
        end
        table.insert(q, 1, entry)
        if not q._armed then
            if CreateTimer ~= nil and TimerStart ~= nil then
                q._armed = true
                local tm = CreateTimer()
                TimerStart(tm, 0.0, false, function()
                    if DestroyTimer ~= nil then DestroyTimer(tm) end
                    q._armed = nil
                    if __cf131_orderQueues[u] == q and #q > 0 and not q[1].started then
                        __cf131_dispatchQueued(u, q[1])
                    end
                end)
            else
                __cf131_dispatchQueued(u, q[1])
            end
        end
        return true
    end

    function BlzUnitClearOrders(u, onlyQueued)
        if u == nil then return false end
        __cf131_orderQueues[u] = nil
        if onlyQueued or __cf131_orderReentry > 0 then
            return true
        end
        if __cf131_origIssueImm ~= nil then
            __cf131_orderReentry = __cf131_orderReentry + 1
            pcall(__cf131_origIssueImm, u, 851972)
            __cf131_orderReentry = __cf131_orderReentry - 1
        end
        return true
    end

    function BlzQueuePointOrderById(u, orderId, x, y)
        if u == nil or __cf131_origIssuePt == nil then return false end
        return __cf131_enqueueOrder(u, {kind = "point", id = orderId, x = x, y = y, started = false})
    end

    function BlzQueueTargetOrderById(u, orderId, target)
        if u == nil or target == nil or __cf131_origIssueTgt == nil then return false end
        return __cf131_enqueueOrder(u, {kind = "target", id = orderId, target = target, started = false})
    end

    function BlzQueueImmediateOrderById(u, orderId)
        if u == nil or __cf131_origIssueImm == nil then return false end
        return __cf131_enqueueOrder(u, {kind = "imm", id = orderId, started = false})
    end

    if __cf131_origIssuePt ~= nil then
        function IssuePointOrderById(u, orderId, x, y)
            if u ~= nil then __cf131_orderQueues[u] = nil end
            return __cf131_origIssuePt(u, orderId, x, y)
        end
    end
    if __cf131_origIssueTgt ~= nil then
        function IssueTargetOrderById(u, orderId, target)
            if u ~= nil then __cf131_orderQueues[u] = nil end
            return __cf131_origIssueTgt(u, orderId, target)
        end
    end
    if __cf131_origIssueImm ~= nil then
        function IssueImmediateOrderById(u, orderId)
            if u ~= nil and orderId ~= 852198 and orderId ~= 852199 then
                __cf131_orderQueues[u] = nil
            end
            return __cf131_origIssueImm(u, orderId)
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
    local getInt, setInt, pointValue = BlzGetUnitIntegerField, BlzSetUnitIntegerField, GetUnitPointValue
    local points = setmetatable({}, {__mode = "k"})
    function GetUnitPointValue(u)
        return points[u] or pointValue(u)
    end
    function BlzGetUnitIntegerField(u, field)
        if field == UNIT_IF_ATTACKS_ENABLED then return __CF131_UAEN[GetUnitTypeId(u)] or 0 end
        if field == UNIT_IF_POINT_VALUE then return GetUnitPointValue(u) end
        return getInt(u, field)
    end
    function BlzSetUnitIntegerField(u, field, value)
        if field == UNIT_IF_POINT_VALUE then
            if u == nil or GetUnitTypeId(u) == 0 then return false end
            points[u] = value
            return true
        end
        return setInt(u, field, value)
    end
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
            if field == UNIT_WEAPON_BF_ATTACKS_ENABLED then return true end
            if field == UNIT_WEAPON_IF_ATTACK_DAMAGE_NUMBER_OF_DICE then return BlzGetUnitDiceNumber(u, index) end
            if field == UNIT_WEAPON_IF_ATTACK_DAMAGE_SIDES_PER_DIE then return BlzGetUnitDiceSides(u, index) end
            if field == UNIT_WEAPON_RF_ATTACK_BASE_COOLDOWN then return BlzGetUnitAttackCooldown(u, index) end
            if field == UNIT_WEAPON_IF_ATTACK_ATTACK_TYPE or field == UNIT_WEAPON_RF_ATTACK_RANGE then
                local meta = __CF131_UMETA[GetUnitTypeId(u)]
                if meta then
                    if field == UNIT_WEAPON_IF_ATTACK_ATTACK_TYPE then return (meta >> (3 + 6 * index)) & 7 end
                    if index == 1 then return __CF131_RANGE2[GetUnitTypeId(u)] or 0 end
                    return meta >> 12
                end
            end
            return orig(u, field, index)
        end
    end
    local function __cf131_wrapWeaponSetter(orig)
        if orig == nil then return nil end
        return function(u, field, index, value)
            if not __cf131_hasWeapon(u, index) then return false end
            if field == UNIT_WEAPON_IF_ATTACK_DAMAGE_NUMBER_OF_DICE then
                BlzSetUnitDiceNumber(u, value, index)
                return BlzGetUnitDiceNumber(u, index) == value
            end
            if field == UNIT_WEAPON_IF_ATTACK_DAMAGE_SIDES_PER_DIE then
                BlzSetUnitDiceSides(u, value, index)
                return BlzGetUnitDiceSides(u, index) == value
            end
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
local function __cf131_ddsToBlp(path)
    if type(path) ~= "string" or path == "" then
        return path
    end
    if string.lower(string.sub(path, -4)) == ".dds" then
        return string.sub(path, 1, -5) .. ".blp"
    end
    local leaf = string.match(path, "([^/\\\\]+)$") or path
    if not string.find(leaf, ".", 1, true) then
        return path .. ".blp"
    end
    return path
end
if BlzFrameSetTexture ~= nil and not __CF131_TEX_HOOKED then
    __CF131_TEX_HOOKED = true
    local __cf131_origSetTexture = BlzFrameSetTexture
    function BlzFrameSetTexture(frame, texFile, flag, blend)
        return __cf131_origSetTexture(frame, __cf131_ddsToBlp(texFile), flag, blend)
    end
end
if BlzChangeMinimapTerrainTex ~= nil and not __CF131_MINIMAP_HOOKED then
    __CF131_MINIMAP_HOOKED = true
    local __cf131_origChangeMinimap = BlzChangeMinimapTerrainTex
    function BlzChangeMinimapTerrainTex(texFile)
        return __cf131_origChangeMinimap(__cf131_ddsToBlp(texFile))
    end
end
if CreateImage ~= nil and not __CF131_IMAGE_HOOKED then
    __CF131_IMAGE_HOOKED = true
    local __cf131_origCreateImage = CreateImage
    function CreateImage(file, ...)
        return __cf131_origCreateImage(__cf131_ddsToBlp(file), ...)
    end
end
if BlzCreateFrame ~= nil and not __CF131_FRAME_HOOKED then
    __CF131_FRAME_HOOKED = true
    local __cf131_origCreateFrame = BlzCreateFrame
    local __cf131_origCreateFrameByType = BlzCreateFrameByType
    local __cf131_origCreateSimpleFrame = BlzCreateSimpleFrame
    local __cf131_origSetParent = BlzFrameSetParent
    local __cf131_origSetVisible = BlzFrameSetVisible
    local __cf131_origGetFrameByName = BlzGetFrameByName
    local __cf131_children = setmetatable({}, {__mode = "k"})
    local __cf131_parent = setmetatable({}, {__mode = "k"})
    local __cf131_created = setmetatable({}, {__mode = "k"})
    local __cf131_level = setmetatable({}, {__mode = "k"})
    local __cf131_seqMap = setmetatable({}, {__mode = "k"})
    local __cf131_dirty = setmetatable({}, {__mode = "k"})
    local __cf131_dirtyList = {}
    local __cf131_noSort = setmetatable({}, {__mode = "k"})
    local __cf131_tocLoaded = false
    local __cf131_seq = 0
    local __cf131_zSeq = 0
    local __cf131_zReady = (TimerStart == nil)
    local __cf131_zFlushArmed = false
    local __cf131_zInitArmed = false
    __cf131_zSorts = 0
    local __cf131_txtScales = {h1=1.5, h2=1.3, h3=1.15, h4=1.0, h5=0.9, p=0.8, p2=0.65, p3=0.5}

    local function __cf131_validFrame(fh)
        if fh == nil then return false end
        if GetHandleId ~= nil then return GetHandleId(fh) ~= 0 end
        return true
    end

    local function __cf131_defaultGameUI()
        if BlzGetOriginFrame ~= nil and ORIGIN_FRAME_GAME_UI ~= nil then
            local ui = BlzGetOriginFrame(ORIGIN_FRAME_GAME_UI, 0)
            if __cf131_validFrame(ui) then
                return ui
            end
        end
        return nil
    end

    local __cf131_consoleBackdrop = nil

    local function __cf131_markSpecialNoSort()
        local gui = __cf131_defaultGameUI()
        if gui ~= nil then __cf131_noSort[gui] = true end
        if __cf131_origGetFrameByName ~= nil then
            local cui = __cf131_origGetFrameByName("ConsoleUI", 0)
            if __cf131_validFrame(cui) then __cf131_noSort[cui] = true end
            local mlc = __cf131_origGetFrameByName("MultiboardListContainer", 0)
            if __cf131_validFrame(mlc) then __cf131_noSort[mlc] = true end
        end
        if __cf131_validFrame(__cf131_consoleBackdrop) then
            __cf131_noSort[__cf131_consoleBackdrop] = true
        end
    end

    local function __cf131_sortParent(p)
        if not __cf131_validFrame(p) or not __cf131_created[p] or __cf131_noSort[p] or not __cf131_dirty[p] then
            return
        end
        __cf131_dirty[p] = nil
        local list = __cf131_children[p]
        if list == nil or #list < 2 or __cf131_origSetParent == nil then
            return
        end
        local sorted = {}
        for i = 1, #list do
            sorted[i] = list[i]
        end
        table.sort(sorted, function(a, b)
            local la = __cf131_level[a] or 0
            local lb = __cf131_level[b] or 0
            if la ~= lb then return la > lb end
            return (__cf131_seqMap[a] or 0) > (__cf131_seqMap[b] or 0)
        end)
        for i = 1, #sorted do
            local c = sorted[i]
            if __cf131_validFrame(c) then
                __cf131_origSetParent(c, p)
            end
        end
        __cf131_zSorts = __cf131_zSorts + 1
    end

    local function __cf131_flushDirty()
        if not __cf131_zReady then return end
        __cf131_markSpecialNoSort()
        local batch = __cf131_dirtyList
        __cf131_dirtyList = {}
        for i = 1, #batch do
            __cf131_sortParent(batch[i])
        end
    end

    local function __cf131_scheduleZFlush()
        if not __cf131_zReady or __cf131_zFlushArmed then return end
        if CreateTimer ~= nil and TimerStart ~= nil then
            __cf131_zFlushArmed = true
            local tm = CreateTimer()
            TimerStart(tm, 0.0, false, function()
                if DestroyTimer ~= nil then DestroyTimer(tm) end
                __cf131_zFlushArmed = false
                __cf131_flushDirty()
            end)
        else
            __cf131_flushDirty()
        end
    end

    local function __cf131_markDirty(p)
        if not __cf131_validFrame(p) or not __cf131_created[p] or __cf131_noSort[p] then
            return
        end
        if not __cf131_dirty[p] then
            __cf131_dirty[p] = true
            __cf131_dirtyList[#__cf131_dirtyList + 1] = p
        end
        if __cf131_zReady then
            __cf131_scheduleZFlush()
        elseif not __cf131_zInitArmed and CreateTimer ~= nil and TimerStart ~= nil then
            __cf131_zInitArmed = true
            local tm = CreateTimer()
            TimerStart(tm, 0.0, false, function()
                if DestroyTimer ~= nil then DestroyTimer(tm) end
                __cf131_zReady = true
                __cf131_flushDirty()
            end)
        end
    end

    local function __cf131_sortSubtree(fh)
        if not __cf131_validFrame(fh) then return end
        local p = __cf131_parent[fh]
        if p ~= nil then __cf131_sortParent(p) end
        __cf131_sortParent(fh)
        local list = __cf131_children[fh]
        if list ~= nil then
            for i = 1, #list do
                __cf131_sortSubtree(list[i])
            end
        end
    end

    local function __cf131_getConsoleBackdrop()
        if __cf131_validFrame(__cf131_consoleBackdrop) then
            return __cf131_consoleBackdrop
        end
        local parent = __cf131_defaultGameUI()
        if parent == nil and __cf131_origGetFrameByName ~= nil then
            local cui = __cf131_origGetFrameByName("ConsoleUI", 0)
            if __cf131_validFrame(cui) then
                parent = cui
            end
        end
        if parent ~= nil and __cf131_origCreateFrameByType ~= nil then
            local box = __cf131_origCreateFrameByType("FRAME", "__cf131_ConsoleUIBackdrop", parent, "", 0)
            if __cf131_validFrame(box) then
                __cf131_consoleBackdrop = box
                __cf131_noSort[box] = true
                if BlzFrameClearAllPoints ~= nil then BlzFrameClearAllPoints(box) end
                if BlzFrameSetAbsPoint ~= nil and FRAMEPOINT_TOPLEFT ~= nil then
                    BlzFrameSetAbsPoint(box, FRAMEPOINT_TOPLEFT, 0.0, 0.6)
                end
                -- A full-sized FRAME swallows world clicks in 1.31.1 even when disabled.
                if BlzFrameSetSize ~= nil then BlzFrameSetSize(box, 0.0, 0.0) end
                if BlzFrameSetEnable ~= nil then BlzFrameSetEnable(box, false) end
                if BlzFrameSetVisible ~= nil then
                    BlzFrameSetVisible(box, false)
                end
                if CreateTimer ~= nil and TimerStart ~= nil then
                    local tm = CreateTimer()
                    TimerStart(tm, 0.0, false, function()
                        if DestroyTimer ~= nil then DestroyTimer(tm) end
                        __cf131_zReady = true
                        __cf131_flushDirty()
                        if BlzFrameSetVisible ~= nil and __cf131_validFrame(box) then
                            BlzFrameSetVisible(box, true)
                        end
                    end)
                else
                    __cf131_zReady = true
                    __cf131_flushDirty()
                    if BlzFrameSetVisible ~= nil then
                        BlzFrameSetVisible(box, true)
                    end
                end
                return box
            end
        end
        return parent
    end

    local function __cf131_resolveOwner(owner)
        if owner ~= nil and not __cf131_validFrame(owner) then
            local box = __cf131_getConsoleBackdrop()
            if box ~= nil then
                return box
            end
        end
        return owner
    end

    local function __cf131_attachChild(fh, owner)
        if not __cf131_validFrame(fh) then return fh end
        if __cf131_seqMap[fh] == nil then
            __cf131_zSeq = __cf131_zSeq + 1
            __cf131_seqMap[fh] = __cf131_zSeq
        end
        if owner == nil then return fh end
        local prev = __cf131_parent[fh]
        if prev ~= owner then
            if prev ~= nil then
                local plist = __cf131_children[prev]
                if plist ~= nil then
                    for i = 1, #plist do
                        if plist[i] == fh then
                            table.remove(plist, i)
                            break
                        end
                    end
                end
            end
            local list = __cf131_children[owner]
            if list == nil then
                list = {}
                __cf131_children[owner] = list
            end
            list[#list + 1] = fh
            __cf131_parent[fh] = owner
        end
        __cf131_markDirty(owner)
        return fh
    end

    if __cf131_origGetFrameByName ~= nil then
        function BlzGetFrameByName(name, createContext)
            local fh = __cf131_origGetFrameByName(name, createContext)
            if not __cf131_validFrame(fh) and name == "ConsoleUIBackdrop" then
                local box = __cf131_getConsoleBackdrop()
                if box ~= nil then
                    fh = box
                end
            end
            return fh
        end
    end

    function BlzCreateFrame(name, owner, priority, createContext)
        owner = __cf131_resolveOwner(owner)
        local fh = __cf131_origCreateFrame(name, owner, priority, createContext)
        if not __cf131_validFrame(fh) and __cf131_origCreateFrameByType ~= nil then
            if name == "BoxedTextBackgroundTemplate" then
                if not __cf131_tocLoaded then
                    __cf131_tocLoaded = true
                    if BlzLoadTOCFile ~= nil then
                        pcall(BlzLoadTOCFile, "war3mapImported\\\\cfperks_compat.toc")
                    end
                    fh = __cf131_origCreateFrame(name, owner, priority, createContext)
                end
                if not __cf131_validFrame(fh) then
                    fh = __cf131_origCreateFrameByType(
                        "BACKDROP", "BoxedTextBackgroundTemplate", owner,
                        "EscMenuControlBackdropTemplate", createContext or 0
                    )
                end
            elseif name == "HumanBoardBackdrop" then
                return nil
            elseif name == "button" or name == "GeneralButton" then
                __cf131_seq = __cf131_seq + 1
                fh = __cf131_origCreateFrameByType(
                    "GLUETEXTBUTTON", "__cf131_btn_" .. __cf131_seq, owner,
                    "ScriptDialogButton", createContext or 0
                )
                if __cf131_validFrame(fh) and BlzFrameSetSize ~= nil then
                    BlzFrameSetSize(fh, 0.18, 0.032)
                end
            elseif __cf131_txtScales[name] ~= nil then
                __cf131_seq = __cf131_seq + 1
                fh = __cf131_origCreateFrameByType(
                    "TEXT", "__cf131_txt_" .. __cf131_seq, owner, "", createContext or 0
                )
                if __cf131_validFrame(fh) and BlzFrameSetScale ~= nil then
                    BlzFrameSetScale(fh, __cf131_txtScales[name])
                end
            end
        end
        if __cf131_validFrame(fh) then
            __cf131_created[fh] = true
        end
        return __cf131_attachChild(fh, owner)
    end

    if __cf131_origCreateFrameByType ~= nil then
        function BlzCreateFrameByType(typeName, name, owner, inherits, createContext)
            owner = __cf131_resolveOwner(owner)
            local fh = __cf131_origCreateFrameByType(typeName, name, owner, inherits, createContext)
            if __cf131_validFrame(fh) then
                __cf131_created[fh] = true
            end
            return __cf131_attachChild(fh, owner)
        end
    end
    if __cf131_origCreateSimpleFrame ~= nil then
        function BlzCreateSimpleFrame(name, owner, createContext)
            owner = __cf131_resolveOwner(owner)
            local fh = __cf131_origCreateSimpleFrame(name, owner, createContext)
            if __cf131_validFrame(fh) then
                __cf131_noSort[fh] = true
            end
            return __cf131_attachChild(fh, owner)
        end
    end
    if __cf131_origSetParent ~= nil then
        function BlzFrameSetParent(frame, parent)
            parent = __cf131_resolveOwner(parent)
            __cf131_origSetParent(frame, parent)
            __cf131_attachChild(frame, parent)
        end
    end
    function BlzFrameSetLevel(fh, level)
        if not __cf131_validFrame(fh) then return end
        __cf131_level[fh] = level
        local p = __cf131_parent[fh]
        if p ~= nil then
            __cf131_markDirty(p)
        end
    end
    if __cf131_origSetVisible ~= nil then
        function BlzFrameSetVisible(fh, flag)
            if flag and __cf131_zReady and __cf131_validFrame(fh) then
                __cf131_sortSubtree(fh)
            end
            return __cf131_origSetVisible(fh, flag)
        end
    end
    if BlzFrameGetChildrenCount == nil then
        function BlzFrameGetChildrenCount(frame)
            if frame == nil then return 0 end
            local list = __cf131_children[frame]
            return list ~= nil and #list or 0
        end
    end
    if BlzFrameGetChild == nil then
        function BlzFrameGetChild(frame, index)
            if frame == nil or type(index) ~= "number" then return nil end
            local list = __cf131_children[frame]
            return list ~= nil and list[index + 1] or nil
        end
    end
end
if not __CF131_META_HOOKED and CreateUnit ~= nil then
    __CF131_META_HOOKED = true
    local __cf131_origCreateUnit = CreateUnit
    local __cf131_origRemoveUnit = RemoveUnit
    local __cf131_origGetUnitName = GetUnitName
    local __cf131_origGetUnitTypeId = GetUnitTypeId
    local __cf131_origGetUnitInt = BlzGetUnitIntegerField
    local __cf131_origGetWepInt = BlzGetUnitWeaponIntegerField
    local __cf131_origIsUnitType = IsUnitType
    local __cf131_origGetObjName = GetObjectName

    function CreateUnit(p, uid, x, y, face)
        if __CF131_IN_CFSETUP > 0 then
            local meta = __CF131_UMETA[uid]
            if meta ~= nil then
                return {__cf_uid = uid, __cf_meta = meta}
            end
        end
        return __cf131_origCreateUnit(p, uid, x, y, face)
    end
    if __cf131_origRemoveUnit ~= nil then
        function RemoveUnit(u)
            if type(u) == "table" and u.__cf_uid ~= nil then return end
            return __cf131_origRemoveUnit(u)
        end
    end
    if __cf131_origGetUnitName ~= nil then
        function GetUnitName(u)
            if type(u) == "table" and u.__cf_uid ~= nil then
                return __cf131_origGetObjName ~= nil and __cf131_origGetObjName(u.__cf_uid) or ""
            end
            return __cf131_origGetUnitName(u)
        end
    end
    if __cf131_origGetUnitTypeId ~= nil then
        function GetUnitTypeId(u)
            if type(u) == "table" and u.__cf_uid ~= nil then return u.__cf_uid end
            return __cf131_origGetUnitTypeId(u)
        end
    end
    if __cf131_origGetUnitInt ~= nil then
        function BlzGetUnitIntegerField(u, field)
            if type(u) == "table" and u.__cf_uid ~= nil then
                if field == UNIT_IF_DEFENSE_TYPE then return u.__cf_meta & 7 end
                return 0
            end
            return __cf131_origGetUnitInt(u, field)
        end
    end
    if __cf131_origGetWepInt ~= nil then
        function BlzGetUnitWeaponIntegerField(u, field, index)
            if type(u) == "table" and u.__cf_uid ~= nil then
                if field == UNIT_WEAPON_IF_ATTACK_ATTACK_TYPE and index == 0 then
                    return (u.__cf_meta >> 3) & 7
                end
                return 0
            end
            return __cf131_origGetWepInt(u, field, index)
        end
    end
    if __cf131_origIsUnitType ~= nil then
        function IsUnitType(u, whichUnitType)
            if type(u) == "table" and u.__cf_uid ~= nil then
                if whichUnitType == UNIT_TYPE_FLYING then return (u.__cf_meta & 64) ~= 0 end
                if whichUnitType == UNIT_TYPE_MELEE_ATTACKER then return (u.__cf_meta & 128) ~= 0 end
                if whichUnitType == UNIT_TYPE_MECHANICAL then return (u.__cf_meta & 256) ~= 0 end
                return false
            end
            return __cf131_origIsUnitType(u, whichUnitType)
        end
    end
end""",
        SHIM_END,
    ]
    return "\n".join(parts) + "\n"


CFSETUP_TAIL_HOOK = """
-- BEGIN WC3 1.31.1 CFBUILDING FAST SETUP HOOK
if type(_h) == "table" and type(_h["CFBuilding_CFBuilding_setup"]) == "function" and not __CF131_CFSETUP_HOOKED then
    __CF131_CFSETUP_HOOKED = true
    local __cf131_orig_cfsetup = _h["CFBuilding_CFBuilding_setup"]
    _h["CFBuilding_CFBuilding_setup"] = function(self, bId, uId)
        __CF131_IN_CFSETUP = (__CF131_IN_CFSETUP or 0) + 1
        local ok, a, b, c = pcall(__cf131_orig_cfsetup, self, bId, uId)
        __CF131_IN_CFSETUP = __CF131_IN_CFSETUP - 1
        if not ok then error(a) end
        return a, b, c
    end
end
-- END WC3 1.31.1 CFBUILDING FAST SETUP HOOK
"""

WARMUP_SOLO_TAIL_HOOK = """
-- BEGIN WC3 1.31.1 SOLO & LOBBY-BOT WARMUP GUARD HOOK
__CF131_BN_PATCHED = __CF131_BN_PATCHED or 0
__CF131_LM_PATCHED = __CF131_LM_PATCHED or 0
local function __cf131_installWarmupHooks()
    if type(_h) ~= "table" or __CF131_WARMUP_HOOKED then return end
    __CF131_WARMUP_HOOKED = true
    local bnCount = 0
    local lmCount = 0
    local function __cf131_isHumanPlaying(p)
        return p ~= nil
            and GetPlayerSlotState(p) == PLAYER_SLOT_STATE_PLAYING
            and GetPlayerController(p) == MAP_CONTROL_USER
    end

    local readyKey = "DraftController_DraftController_areAllPlayingReady"
    local origReady = _h[readyKey]
    if type(origReady) == "function" then
        local function wrappedReady(ctrl)
            if ctrl == nil or ctrl.Yrc == nil or Player == nil then
                return origReady(ctrl)
            end
            for pid = 0, 11 do
                local p = Player(pid)
                if __cf131_isHumanPlaying(p) then
                    local inTeam = (M5 ~= nil and IsPlayerInForce(p, M5))
                        or (L5 ~= nil and IsPlayerInForce(p, L5))
                    if inTeam then
                        local ready = _h["booleanFromIndex"](_h["intEnsure"](
                            _h["HashMap_HashMap_get"](ctrl.Yrc, pid)))
                        local isAi = type(N4) == "table" and _h["boolEnsure"](N4[pid])
                        if (not ready) and (not isAi) then
                            return false
                        end
                    end
                end
            end
            return true
        end
        _h[readyKey] = wrappedReady
        if type(Lm) == "table" then
            for k, v in pairs(Lm) do
                if v == origReady then
                    Lm[k] = wrappedReady
                    lmCount = lmCount + 1
                end
            end
        end
    end

    local cnKey = "CallbackPeriodic_doPeriodically_DraftController_DraftData_call_doPeriodically_DraftController_DraftData"
    local origCn = _h[cnKey]
    local rawCn = nil
    if type(NewPerks_WarmupTimeoutOrig) == "function" and NewPerks_WarmupTimeoutOrig ~= NewPerks_WarmupTimeoutWrapper then
        rawCn = NewPerks_WarmupTimeoutOrig
    elseif type(Cn) == "function" and Cn ~= NewPerks_WarmupTimeoutWrapper then
        rawCn = Cn
    elseif type(Bn) == "table" and type(Bn.FDf) == "function" and Bn.FDf ~= NewPerks_WarmupTimeoutWrapper then
        rawCn = Bn.FDf
    elseif type(origCn) == "function" and origCn ~= NewPerks_WarmupTimeoutWrapper then
        rawCn = origCn
    end
    if type(rawCn) == "function" then
        local function wrappedCn(self, cb)
            if self ~= nil and self.jFb ~= nil and (self.jFb.Wrc or 0) <= 1 then
                local humanCount = 0
                local soloHuman = nil
                if Player ~= nil then
                    for pid = 0, 11 do
                        local p = Player(pid)
                        if __cf131_isHumanPlaying(p) then
                            humanCount = humanCount + 1
                            soloHuman = p
                        end
                    end
                end
                if humanCount <= 1 then
                    local ctrl = self.jFb
                    local wnKey = "OnWarmupReady_onWarmupReady_DraftController_DraftData_call_onWarmupReady_DraftController_DraftData"
                    if soloHuman ~= nil and type(_h[wnKey]) == "function" then
                        pcall(_h[wnKey], {jFb = ctrl}, soloHuman)
                    end
                    if ctrl.Xrc ~= nil then
                        if type(_h["DraftController_DraftController_stopWarmup"]) == "function" then
                            pcall(_h["DraftController_DraftController_stopWarmup"], ctrl)
                        end
                        if type(_h["DraftController_DraftController_beginRound"]) == "function" then
                            pcall(_h["DraftController_DraftController_beginRound"], ctrl)
                        end
                    end
                    return
                end
            end
            return rawCn(self, cb)
        end
        if type(Bn) == "table" then
            for k, v in pairs(Bn) do
                if v == rawCn or (origCn ~= nil and v == origCn) then
                    Bn[k] = wrappedCn
                    bnCount = bnCount + 1
                end
            end
        end
        if type(NewPerks_WarmupTimeoutWrapper) == "function" and _h[cnKey] == NewPerks_WarmupTimeoutWrapper then
            NewPerks_WarmupTimeoutOrig = wrappedCn
        else
            _h[cnKey] = wrappedCn
        end
    end

    local apKey = "DraftController_DraftController_autoPickAiAndAway"
    local origAutoPick = _h[apKey]
    if type(origAutoPick) == "function" then
        local function wrappedAutoPick(ctrl)
            local r = origAutoPick(ctrl)
            if ctrl ~= nil and ctrl.Lrc ~= nil
               and type(_h["DraftController_DraftController_getStateFor"]) == "function"
               and type(_h["DraftController_DraftController_requestPick"]) == "function"
               and Player ~= nil and GetRandomInt ~= nil then
                local getSt = _h["DraftController_DraftController_getStateFor"]
                local reqPick = _h["DraftController_DraftController_requestPick"]
                for pid = 0, 11 do
                    local p = Player(pid)
                    if p ~= nil and not __cf131_isHumanPlaying(p) then
                        local st = getSt(ctrl, p)
                        if st ~= nil and not st.puc then
                            reqPick(ctrl, p, GetRandomInt(1, 2))
                        end
                    end
                end
            end
            return r
        end
        _h[apKey] = wrappedAutoPick
        if type(Lm) == "table" then
            for k, v in pairs(Lm) do
                if v == origAutoPick then
                    Lm[k] = wrappedAutoPick
                    lmCount = lmCount + 1
                end
            end
        end
    end
    if type(uz) == "function" and not __CF131_FILL_HOOKED then
        __CF131_FILL_HOOKED = true
        local origUz = uz
        function uz(cp, n)
            local beforeTeam = {}
            if Player ~= nil and IsPlayerInForce ~= nil then
                for pid = 0, 11 do
                    local p = Player(pid)
                    if p ~= nil then
                        beforeTeam[pid] = (M5 ~= nil and IsPlayerInForce(p, M5))
                            or (L5 ~= nil and IsPlayerInForce(p, L5))
                    end
                end
            end
            local r = origUz(cp, n)
            if Player ~= nil and IsPlayerInForce ~= nil then
                local addPlayer = _h["DraftController_DraftController_addPlayer"]
                local getState = _h["DraftController_DraftController_getStateFor"]
                for pid = 0, 11 do
                    local p = Player(pid)
                    if p ~= nil and not beforeTeam[pid] then
                        local team = nil
                        if M5 ~= nil and IsPlayerInForce(p, M5) then
                            team = M5
                        elseif L5 ~= nil and IsPlayerInForce(p, L5) then
                            team = L5
                        end
                        if team ~= nil then
                            if SetPlayerController ~= nil and MAP_CONTROL_COMPUTER ~= nil
                               and not __cf131_isHumanPlaying(p) then
                                pcall(SetPlayerController, p, MAP_CONTROL_COMPUTER)
                            end
                            if Mgb ~= nil and type(addPlayer) == "function" then
                                local hasState = false
                                if type(getState) == "function" then
                                    local okS, st = pcall(getState, Mgb, p)
                                    hasState = okS and st ~= nil
                                end
                                local hasE3 = type(E3) == "table" and E3[pid] ~= nil
                                if not hasState and not hasE3 then
                                    pcall(addPlayer, Mgb, p, team)
                                end
                            end
                        end
                    end
                end
            end
            return r
        end
    end
    __CF131_BN_PATCHED = bnCount
    __CF131_LM_PATCHED = lmCount
end
if type(main) == "function" and not __CF131_MAIN_WARMUP_WRAPPED then
    __CF131_MAIN_WARMUP_WRAPPED = true
    local __cf131_orig_main_w = main
    function main()
        __cf131_orig_main_w()
        __cf131_installWarmupHooks()
    end
else
    __cf131_installWarmupHooks()
end
-- END WC3 1.31.1 SOLO & LOBBY-BOT WARMUP GUARD HOOK
"""

UI_LAYOUT_TAIL_HOOK = """
-- BEGIN WC3 1.31.1 UI LAYOUT 4:3 CLAMP HOOK
if type(NewPerks_DraftReflow) == "function" and not __CF131_REFLOW_HOOKED then
    __CF131_REFLOW_HOOKED = true
    local __cf131_origReflow = NewPerks_DraftReflow
    function NewPerks_DraftReflow(screen, threeMode)
        local r = __cf131_origReflow(screen, threeMode)
        if screen ~= nil and screen.ECc ~= nil and BlzFrameClearAllPoints ~= nil and BlzFrameSetAbsPoint ~= nil then
            local base = screen.ECc
            local bg = (BlzFrameGetChildrenCount ~= nil and BlzFrameGetChildrenCount(base) > 0)
                and BlzFrameGetChild(base, 0) or nil
            local chatBox = (screen.kDc ~= nil and BlzFrameGetChildrenCount ~= nil and BlzFrameGetChildrenCount(screen.kDc) > 0)
                and BlzFrameGetChild(screen.kDc, 0) or nil
            if threeMode then
                BlzFrameClearAllPoints(base)
                BlzFrameSetAbsPoint(base, FRAMEPOINT_TOP, 0.400, 0.440)
                if bg ~= nil and BlzFrameSetAllPoints ~= nil then
                    BlzFrameClearAllPoints(bg)
                    BlzFrameSetAllPoints(bg, base)
                end
                if chatBox ~= nil and BlzFrameSetSize ~= nil and BlzFrameSetPoint ~= nil then
                    BlzFrameClearAllPoints(chatBox)
                    BlzFrameSetSize(chatBox, 0.185, 0.135)
                    BlzFrameSetPoint(chatBox, FRAMEPOINT_BOTTOMLEFT, base, FRAMEPOINT_TOPLEFT, 0.0, 0.006)
                end
            else
                BlzFrameClearAllPoints(base)
                BlzFrameSetAbsPoint(base, FRAMEPOINT_TOP, 0.500, 0.475)
                if bg ~= nil and BlzFrameSetAllPoints ~= nil then
                    BlzFrameClearAllPoints(bg)
                    BlzFrameSetAllPoints(bg, base)
                end
                if chatBox ~= nil and BlzFrameSetSize ~= nil and BlzFrameSetPoint ~= nil then
                    BlzFrameClearAllPoints(chatBox)
                    BlzFrameSetSize(chatBox, 0.19, 0.22)
                    BlzFrameSetPoint(chatBox, FRAMEPOINT_TOPRIGHT, base, FRAMEPOINT_TOPLEFT, -0.008, 0.0)
                end
            end
        end
        return r
    end
end
if type(NewPerks_BanHudCreate) == "function" and not __CF131_BANHUD_HOOKED then
    __CF131_BANHUD_HOOKED = true
    local __cf131_origBanHudCreate = NewPerks_BanHudCreate
    function NewPerks_BanHudCreate()
        local ok = __cf131_origBanHudCreate()
        if ok and type(NewPerks_BanHud) == "table" and BlzFrameClearAllPoints ~= nil and BlzFrameSetAbsPoint ~= nil then
            local hud = NewPerks_BanHud
            if hud.label ~= nil then
                BlzFrameClearAllPoints(hud.label)
                BlzFrameSetAbsPoint(hud.label, FRAMEPOINT_RIGHT, 0.281, 0.548)
            end
            if type(hud.slots) == "table" then
                local startX = 0.286
                for i = 1, 6 do
                    local slot = hud.slots[i]
                    if slot ~= nil and slot.border ~= nil then
                        local x = startX + (i - 1) * 0.028
                        BlzFrameClearAllPoints(slot.border)
                        BlzFrameSetAbsPoint(slot.border, FRAMEPOINT_TOPLEFT, x, 0.558)
                    end
                end
            end
        end
        return ok
    end
end
-- END WC3 1.31.1 UI LAYOUT 4:3 CLAMP HOOK
"""


def _move_ability_preload_to_main(body: str) -> str:
    marker = (
        "            local dummy = CreateUnit(\n"
        "                Player(PLAYER_NEUTRAL_PASSIVE),\n"
        "                FourCC('hpea'), -12000.0, -12000.0, 0.0)"
    )
    if marker not in body:
        return body
    timer = (
        "    if CreateUnit ~= nil and Player ~= nil then\n"
        "        TimerStart(CreateTimer(), 0.0, false, function()\n"
        "            local et = GetExpiredTimer(); if et ~= nil then pcall(DestroyTimer, et) end\n"
    )
    cleanup = "            pcall(RemoveUnit, dummy)\n"
    before, opening, rest = body.partition(timer + marker)
    loop, closing, after = rest.partition(cleanup + "        end)\n    end\n")
    if not opening or not closing or "TimerStart(" in loop or "pcall(UnitRemoveAbility, dummy," not in loop:
        raise ValueError("Could not isolate the neutral ability preload timer")
    preload = marker + loop + cleanup
    return before + after + f"""
do
    local init = main
    function main()
        init()
        if CreateUnit ~= nil and Player ~= nil then
{preload}        end
    end
end
"""


def _use_wellspring_spell_costs(body: str) -> str:
    discount = "    if GetUnitAbilityLevel(u,NewPerks_RC.A7ME)>0 then cost=math.ceil(cost*.85) end\n"
    if body.count(discount) != 2:
        raise ValueError("Expected both Wellspring Keeper mana checks")
    return body.replace(discount, "")


def _allow_lobby_bots(body: str) -> str:
    # The West and East lists and their refresh run before the first round creates AI executors.
    binding = r'_h\[_c\(\d+,"[0-9a-f]+"\)\]'
    body, count = re.subn(rf"aic\.yic=\({binding}\(bic\)<6\)", "aic.yic=IsPlayerInForce(bic,M5) ", body)
    if count != 1:
        raise ValueError("Could not identify the initial AI builder side")
    for player in ("vIc", "YIc", "iAg"):
        label = rf'if ({binding}\(N4\[{binding}\({player}\)\]\))then'
        body, count = re.subn(label, rf"if GetPlayerController({player})==MAP_CONTROL_COMPUTER or \1 then", body)
        if count != 1:
            raise ValueError(f"Could not identify warmup AI label for {player}")

    voters = "and (ctrl == MAP_CONTROL_USER or ctrl == MAP_CONTROL_COMPUTER) then"
    start = body.index("function NewPerks_BanBuildActive(controller)")
    end = body.index("function NewPerks_BanShuffleDeck", start)
    if body.count(voters, start, end) != 1:
        raise ValueError("Could not identify NewPerks_BanBuildActive participants")
    body = body[:start] + body[start:end].replace(voters, "and ctrl == MAP_CONTROL_USER then") + body[end:]

    # vQ reserves only empty slots. Re-adding computers would let -fill reuse active players.
    tick = '        NewPerks_SchedulerCall(NewPerks_PopulateFillPool,"NewPerks_PopulateFillPool")\n'
    if body.count(tick) != 1:
        raise ValueError("Expected one scheduled fill pool update")
    body = body.replace(tick, "")
    body, removed = re.subn(
        r"NewPerks_FillPoolDone = false\nNewPerks_FillPoolAttempts = 0\n"
        r"function NewPerks_PopulateFillPool\(\).*?\nend\n", "", body, flags=re.DOTALL,
    )
    if removed != 1:
        raise ValueError("Could not isolate NewPerks_PopulateFillPool")

    warning = re.search(
        r'function bh\(VXb\).*?end (?=_h\[_c\(\d+,"[0-9a-f]+"\)\]=bh function ch:sYb\(\))', body,
    )
    if not warning or body.count("function bh(") != 1 or " function " in warning[0]:
        raise ValueError("Could not isolate CheckForCpuSlots")
    return body[:warning.start()] + "function bh(VXb) end " + body[warning.end():]


def _add_match_settings(body: str) -> str:
    # 1.31 drops click callbacks registered inside beginWarmup. Defer until it returns.
    hooks = {
        "function NewPerks_RoundLimitBeginWarmupWrapper(...)": "    NewPerks_Defer(0, CF131_ShowSettings)",
        "    NewPerks_RoundLimitLocked = true": "    CF131_HideSettings()",
        "        NewPerks_RoundLimitManual = true": "        CF131_RefreshSettings()",
        "        NewPerks_BestOfNLocked = true": "        CF131_RefreshSettings()",
    }
    for anchor, call in hooks.items():
        if body.count(anchor) != 1:
            raise ValueError(f"Expected one warmup hook at {anchor!r}")
        body = body.replace(anchor, f"{anchor}\n{call}")

    crystals = "ETg=PLAYER_STATE_RESOURCE_FOOD_CAP if zcb then TTg=1 else TTg=0 end"
    if body.count(crystals) != 1:
        raise ValueError("Expected one starting crystal grant")
    body = body.replace(crystals, crystals.replace("TTg=1", "TTg=CF131_Crystals"))
    data = Path(__file__).resolve().parents[1] / "data"
    scripts = ["match_settings.lua", "round_shuffle.lua", "match_stats.lua"]
    return "\n".join([body.rstrip("\n"), *((data / name).read_text("utf-8") for name in scripts)])


def _reuse_teammate_grid(body: str) -> str:
    # gu builds one widget per original ally before -fill and the shuffle setting are available.
    loop = body.index("while true do I5c=N5c")
    start = body.index("if(not(I5c==r4c.dDc))then", loop)
    end = body.index("end end O5c=N5c P5c=O5c", start)
    grid, count = re.subn(
        r'_h\[_c\(\d+,"[0-9a-f]+"\)\]\(r4c\.e4c,_h\[_c\(\d+,"[0-9a-f]+"\)\]\(t4c,r4c\.d4c\)\)$',
        " I4c.CF131_frame=_h.TableLayout_TableLayout_createContainer(t4c,r4c.d4c) "
        "_h.TableLayout_TableLayout_add(r4c.e4c,I4c.CF131_frame) ",
        body[start:end],
    )
    if count != 1:
        raise ValueError("Could not isolate the ally grid in InfoWindow.create")
    return (body[:loop] + "function r4c.CF131_addGrid(I5c) " + grid + "end end "
            + body[loop:start] + "r4c.CF131_addGrid(I5c) " + body[end + len("end "):])


def _add_round_results(body: str) -> str:
    hooks = {
        "WTg=xcb UTg=wcb": "CF131_StatsBegin(NewPerks_RoundId) WTg=xcb UTg=wcb",
        "lnf=knf d7[lnf]=0": "CF131_StatsLeave(knf,zeb,mnf) lnf=knf d7[lnf]=0",
        "LGe=0 dcb=false NGe=Q3": "CF131_StatsEnd(NewPerks_RoundId,nil) LGe=0 dcb=false NGe=Q3",
        "function fU()if NewPerks_DraftBeginFresh": "function fU()CF131_ShuffleTeams() if NewPerks_DraftBeginFresh",
        "        if (NewPerks_BestOfN or 1) <= 1 then": (
            "        CF131_StatsEnd(NewPerks_RoundId, winnerIdx)\n"
            "        if (NewPerks_BestOfN or 1) <= 1 then\n"
            "            Deb = 1"
        ),
        "function NewPerks_FinalMatchEnd()": (
            "function NewPerks_FinalMatchEnd()\n"
            "    xeb = math.max(xeb, 45)\n"
            "    if not NewPerks_MatchEnded then\n"
            "        CF131_StatsEnd(NewPerks_RoundId, yeb - 1)\n"
            "        NewPerks_Defer(3, CF131_ShowStats)\n"
            "    end"
        ),
        "                _showRainbow(_finalTeam, _finalScoreW, _finalScoreE)": "                CF131_ShowStats()",
        "if teamKey >= 0 and teamKey < 6 then return 0 end": "if teamKey >= 0 and n4[teamKey] == 0 then return 0 end",
        "local west=GetPlayerId(owner)<6": "local west=IsPlayerInForce(owner,M5)",
        "return GetPlayerId(player) < 6 and 1 or 2": "return IsPlayerInForce(player,M5) and 1 or 2",
        "y_c.U6c==z_c": "y_c.jFb.R6c==z_c",
        "==R_c.U6c": "==R_c.jFb.R6c",
        "bad=R_c.U6c": "bad=R_c.jFb.R6c",
        "if(not(k8c.S6c==nil))then": "if k8c.R6c and k8c.S6c then",
        "(K1d,M1d)end": "(K1d,M1d) CF131_PadBoard(M1d,K1d) end",
        "H3c=F3c I3c=": "H3c=F3c if G3c==M3 then CF131_GridVisible=F3c end I3c=",
    }
    for count in ("vXg", "b2d", "D1d"):
        hooks[f"0.014*{count}"] = f"0.014*CF131_BoardRows({count})"
    for anchor, replacement in hooks.items():
        if body.count(anchor) != 1:
            raise ValueError(f"Expected one round hook at {anchor!r}")
        body = body.replace(anchor, replacement)
    return _reuse_teammate_grid(body)


def _add_river_picks(body: str) -> str:
    # MR dispatches the builder roll before drawing the six hard-coded player names.
    start = body.index("if(Rlf==0)then", body.index("function MR()"))
    end = body.index(" _h[", body.index("](Qlf,true)end end end end end", start))
    body = body[:start] + "end end" + body[end:]

    start = body.index("function o0()")
    end = body.index(" function p0(pHh", start)
    roll = body[start:end]
    # Capture the base choices before the upstream script appends their upgrades to E3.
    for pattern, call, expected in (
        (r"bHh=lHh (?:aHh|NGh)=\(mHh\.fGb\.RDb\+1\)", "CF131_RiverBuilding(lHh,mHh)", 3),
        (r"if\(dHh==nil\)then", "CF131_RiverPerk(lHh,dHh)", 2),
    ):
        roll, count = re.subn(pattern + r".*?\]\(bHh,true\)end", call + " ", roll)
        if count != expected:
            raise ValueError(f"Expected {expected} river labels for {call}, found {count}")
    body = body[:start] + roll + body[end:]
    for anchor, replacement in (
        ("function tN()", "function tN()CF131_RiverTick() "),
        ("LGe=0 dcb=false NGe=Q3", "CF131_RiverReset() LGe=0 dcb=false NGe=Q3"),
        ("function NewPerks_FinalMatchEnd()", "function NewPerks_FinalMatchEnd()\n    CF131_RiverReset()"),
    ):
        if body.count(anchor) != 1:
            raise ValueError(f"Expected one river hook at {anchor!r}")
        body = body.replace(anchor, replacement)
    return body + "\n" + (Path(__file__).resolve().parents[1] / "data" / "river_picks.lua").read_text("utf-8")


def patch_war3map_lua(
    lua_text: str,
    unit_costs: dict[int, tuple[int, int, int, int]],
    unit_meta: dict[int, int] | None = None,
) -> str:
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

    shim = render_compat_shim(unit_costs, unit_meta=unit_meta)
    body = re.sub(r"(?i)\.dds(?=['\"])", ".blp", normalized[anchor_idx:])
    body = _move_ability_preload_to_main(body)
    reset = "    NewPerks_RoundResetId = roundId\n"
    body = body.replace(reset, reset + "    if __cf131_resetCooldowns then __cf131_resetCooldowns() end\n", 1)
    if "function NewPerks_WellReady(rec)" in body:
        body = _use_wellspring_spell_costs(body)
    if "NewPerks_PopulateFillPool" in body:
        body = _allow_lobby_bots(body)
    if "function NewPerks_RoundLimitBeginWarmupWrapper(...)" in body:
        body = _add_match_settings(body)
        body = _add_round_results(body)
        body = _add_river_picks(body)
    if "function NewPerks_BanGridShowPlayer(pid)" in body:
        # On 1.31.1 the draft frame sits above the vote and ban buttons.
        local_draft = "if screen.ECc ~= nil and (screen.DCc == nil or GetLocalPlayer() == screen.DCc) then"
        show_draft = "    " + local_draft + "\n        BlzFrameSetVisible(screen.ECc, true)\n    end"
        restore_screen = (
            "        local screen = NewPerks_BanGetScreen(NewPerks_BanActivePids[i])\n"
            "        if screen ~= nil then\n"
            "            if resetWindow ~= nil then"
        )
        if body.count(show_draft) != 1 or body.count(restore_screen) != 1:
            raise ValueError("Could not identify the draft frame visibility during perk bans")
        body = body.replace(show_draft, show_draft.replace(", true)", ", false)"), 1)
        body = body.replace(
            restore_screen,
            restore_screen.replace(
                "            if resetWindow",
                "            " + local_draft + "\n"
                "                BlzFrameSetVisible(screen.ECc, true)\n"
                "            end\n"
                "            if resetWindow",
            ),
            1,
        )
    patched = normalized[:anchor_idx] + shim + body
    # WC3 1.31.1 loads Blizzard.j after top-level war3map.lua runs, so _g[...]
    # must fall back to _G dynamically once Blizzard.j globals are populated.
    old_g = "local _g={}"
    new_g = "local _g=setmetatable({},{__index=_G})"
    if old_g in patched:
        patched = patched.replace(old_g, new_g, 1)
    if unit_meta:
        patched = patched.rstrip("\n") + "\n" + CFSETUP_TAIL_HOOK.lstrip("\n")
    patched = patched.rstrip("\n") + "\n" + WARMUP_SOLO_TAIL_HOOK.lstrip("\n")
    patched = patched.rstrip("\n") + "\n" + UI_LAYOUT_TAIL_HOOK.lstrip("\n")
    return patched
