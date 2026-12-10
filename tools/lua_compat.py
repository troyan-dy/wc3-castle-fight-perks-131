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


def _pack_unit_meta(raw: tuple[str, str, str, int, str, str]) -> int:
    def_s, atk_s, weap_tp, uaen, movetp, utyp = raw
    def_v = _DEF_TYPE_MAP.get(def_s.strip().lower(), 7) & 0x7
    atk_v = (_ATK_TYPE_MAP.get(atk_s.strip().lower(), 0) if (uaen & 1) else 0) & 0x7
    fly = 1 if movetp.strip().lower() == "fly" else 0
    melee = 2 if ((uaen & 1) and weap_tp.strip().lower() == "normal") else 0
    mech = 4 if "mechanical" in [p.strip().lower() for p in utyp.split(",")] else 0
    return def_v | (atk_v << 3) | ((fly | melee | mech) << 6)


def build_unit_meta_table(base_meta_json: Path, w3u_bytes: bytes) -> dict[int, int]:
    """Build packed defense/attack/flag metadata per unit rawcode for fast CFBuilding setup."""
    import_wc3mcp_modules()
    from wc3mcp.formats import objmods

    raw_base: dict[str, list] = json.loads(base_meta_json.read_text(encoding="utf-8"))
    state: dict[int, tuple[str, str, str, int, str, str]] = {
        rawcode_to_int(uid): (
            str(vals[0]),
            str(vals[1]),
            str(vals[2]),
            int(vals[3]),
            str(vals[4]),
            str(vals[5]),
        )
        for uid, vals in raw_base.items()
    }
    default_row: tuple[str, str, str, int, str, str] = ("none", "", "", 0, "", "")

    def apply_mods(cur: tuple[str, str, str, int, str, str], mods: list) -> tuple[str, str, str, int, str, str]:
        d, a, wt, ua, mv, tp = cur
        for mod in mods:
            if mod.id == b"udty":
                d = str(mod.value)
            elif mod.id == b"ua1t":
                a = str(mod.value)
            elif mod.id == b"ua1w":
                wt = str(mod.value)
            elif mod.id == b"uaen":
                ua = int(mod.value)
            elif mod.id == b"umvt":
                mv = str(mod.value)
            elif mod.id == b"utyp":
                tp = str(mod.value)
        return d, a, wt, ua, mv, tp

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
    umeta_items = sorted(unit_meta.items()) if unit_meta else []

    parts = [
        SHIM_BEGIN,
        _format_lua_int_map("__CF131_GOLD", gold_items),
        _format_lua_int_map("__CF131_WOOD", wood_items),
        _format_lua_int_map("__CF131_BLDT", bldt_items),
        _format_lua_int_map("__CF131_UAEN", uaen_items),
        _format_lua_int_map("__CF131_UMETA", umeta_items),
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
if BlzQueuePointOrderById == nil then
    function BlzQueuePointOrderById(u, orderId, x, y)
        if u ~= nil and IssuePointOrderById ~= nil then
            return IssuePointOrderById(u, orderId, x, y)
        end
        return false
    end
end
if BlzQueueTargetOrderById == nil then
    function BlzQueueTargetOrderById(u, orderId, target)
        if u ~= nil and target ~= nil and IssueTargetOrderById ~= nil then
            return IssueTargetOrderById(u, orderId, target)
        end
        return false
    end
end
if BlzQueueImmediateOrderById == nil then
    function BlzQueueImmediateOrderById(u, orderId)
        if u ~= nil and IssueImmediateOrderById ~= nil then
            return IssueImmediateOrderById(u, orderId)
        end
        return false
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
    local __cf131_origCreateFrameByType = BlzCreateFrameByType
    local __cf131_origCreateSimpleFrame = BlzCreateSimpleFrame
    local __cf131_origSetParent = BlzFrameSetParent
    local __cf131_children = setmetatable({}, {__mode = "k"})
    local __cf131_parent = setmetatable({}, {__mode = "k"})
    local __cf131_tocLoaded = false
    local __cf131_seq = 0
    local __cf131_txtScales = {h1=1.5, h2=1.3, h3=1.15, h4=1.0, h5=0.9, p=0.8, p2=0.65, p3=0.5}

    local function __cf131_validFrame(fh)
        if fh == nil then return false end
        if GetHandleId ~= nil then return GetHandleId(fh) ~= 0 end
        return true
    end

    local function __cf131_attachChild(fh, owner)
        if not __cf131_validFrame(fh) or owner == nil then return fh end
        local prev = __cf131_parent[fh]
        if prev == owner then return fh end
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
        return fh
    end

    function BlzCreateFrame(name, owner, priority, createContext)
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
        return __cf131_attachChild(fh, owner)
    end

    if __cf131_origCreateFrameByType ~= nil then
        function BlzCreateFrameByType(typeName, name, owner, inherits, createContext)
            return __cf131_attachChild(__cf131_origCreateFrameByType(typeName, name, owner, inherits, createContext), owner)
        end
    end
    if __cf131_origCreateSimpleFrame ~= nil then
        function BlzCreateSimpleFrame(name, owner, createContext)
            return __cf131_attachChild(__cf131_origCreateSimpleFrame(name, owner, createContext), owner)
        end
    end
    if __cf131_origSetParent ~= nil then
        function BlzFrameSetParent(frame, parent)
            __cf131_origSetParent(frame, parent)
            __cf131_attachChild(frame, parent)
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
    return patched
