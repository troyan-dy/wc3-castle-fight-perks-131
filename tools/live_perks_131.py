"""Check selected perk effects in an isolated WC3 1.31.1 scenario without a draft."""
from __future__ import annotations

import argparse
from math import isclose
from pathlib import Path

import live_test_131 as live
from mpq_archive import MPQArchive, rebuild_w3x_preserving_unknowns
from project_config import file_sha256, find_built_map


PROBE = r"""
do
    local lines = {}
    local function record(...)
        local fields = {...}
        for i = 1, select('#', ...) do fields[i] = tostring(fields[i]) end
        lines[#lines+1] = table.concat(fields, " ")
    end

    local function finish(result)
        PreloadGenClear()
        PreloadGenStart()
        for _, line in ipairs(lines) do Preload(line) end
        Preload(result)
        PreloadGenEnd("cfperks_test\\result.txt")
    end

    local function later(delay, fn)
        TimerStart(CreateTimer(), delay, false, function()
            DestroyTimer(GetExpiredTimer())
            local ok, err = pcall(fn)
            if not ok then finish("error "..tostring(err)) end
        end)
    end

    local function checkRanges()
        local player = Player(0)
        local previous = CreateGroup()
        for _, owner in ipairs({player, Player(1), Player(6)}) do
            GroupEnumUnitsOfPlayer(previous, owner, nil)
            ForGroup(previous, function() RemoveUnit(GetEnumUnit()) end)
            GroupClear(previous)
        end
        DestroyGroup(previous)
        local orders = {}
        local trigger = CreateTrigger()
        TriggerRegisterPlayerUnitEvent(trigger, Player(6), EVENT_PLAYER_UNIT_ATTACKED, nil)
        TriggerAddAction(trigger, function()
            local u, v = GetAttacker(), GetTriggerUnit()
            local order = orders[u]
            if not order or order.target ~= v then return end
            local x, y = GetUnitX(u) - GetUnitX(v), GetUnitY(u) - GetUnitY(v)
            record("shot", order.name, math.floor(math.sqrt(x*x+y*y)))
            orders[u] = nil
            PauseUnit(u, true)
        end)
        local building = FourCC("h01K")
        for i, count in ipairs({1, 4, 2, 0, 72, 8}) do
            local y = -1700 + 485*i
            local u = CreateUnit(player, FourCC("u005"), -3400, y, 0)
            local target = CreateUnit(Player(6), FourCC("hfoo"), -2550, y, 180)
            PauseUnit(target, true)
            SetUnitPathing(u, false)
            SetUnitPathing(target, false)
            SetUnitX(u, -3400)
            SetUnitY(u, y)
            SetUnitX(target, -2550)
            SetUnitY(target, y)
            if count == 0 then
                NewPerks_ApplyDuelist56(u)
            elseif count > 1 then
                NewPerks_SniperSpawnerCount[0] = {[building] = count}
                NewPerks_ApplySniperBurden(u, 0, building)
            end
            orders[u] = {target=target, name=count}
        end
        for u, order in pairs(orders) do
            record("range", order.name, NewPerks_GetEffectiveAttackRange(u), BlzGetUnitAttackCooldown(u,0))
            assert(IssueTargetOrder(u, "attack", order.target), "attack order failed")
        end
        later(6, function() finish("done ok") end)
    end

    local function scenario()
        NewPerks_RoundPhase = "LIVE"
        NewPerks_GuerrillaSide = {}
        NewPerks_Defer = function(delay, fn, ...) fn(...) end
        NewPerks_PressureSide = function() return nil end
        FogEnable(false)
        FogMaskEnable(false)
        local p = Player(0)
        local function spawn(id)
            local u = CreateUnit(p, FourCC(id), -3000, 0, 0)
            NewPerks_BuildingSpawned[GetHandleId(u)] = true
            return u
        end

        NewPerks_SetPerk(0, "perk_05")
        NewPerks_GlassCannonNativeIndex = function() end
        local glass = spawn("n007")
        NewPerks_GlassCannonIndex({}, glass)
        record("05", BlzGetUnitBaseDamage(glass, 0))

        NewPerks_SetPerk(0, "perk_18")
        local scout = spawn("n007")
        NewPerks_GuerrillaRosterAdd(scout)
        NewPerks_TickGuerrillaRoster()
        local home = BlzGetUnitAttackCooldown(scout, 0)
        SetUnitX(scout, 2000)
        NewPerks_TickGuerrillaRoster()
        record("18", home, BlzGetUnitAttackCooldown(scout, 0))

        for _, code in ipairs({"89", "90"}) do
            NewPerks_SetPerk(0, "perk_"..code)
            local u = spawn("n007")
            NewPerks_DarknessBirth(u, code == "89")
            record(code, BlzGetUnitBaseDamage(u, 0), BlzGetUnitAttackCooldown(u, 0), GetUnitMoveSpeed(u))
        end

        NewPerks_SetPerk(0, "perk_84")
        for _, kind in ipairs({"n007", "n00E", "n02M", "hfoo"}) do
            local u = spawn(kind)
            NewPerks_MasqCapture(u)
            local base = NewPerks_MasqCaptured[u]
            local form = string.pack(">I4", base.target)
            local child = spawn(form)
            NewPerks_MasqSetBase(child, base)
            record("84", kind, form, BlzGetUnitBaseDamage(child, 0), base.dice, base.sides,
                   base.siegeRange, BlzGetUnitDiceNumber(child, 0), BlzGetUnitDiceSides(child, 0))
        end

        NewPerks_SetPerk(0, "perk_10")
        local gyro = spawn("h06R")
        local initial = BlzGetUnitBaseDamage(gyro, 1)
        local applied = NewPerks_BreachingApply(gyro)
        record("10 h06R", initial, applied, BlzGetUnitBaseDamage(gyro, 1))

        NewPerks_SetPerk(0, "perk_51")
        local sniper, building = spawn("u005"), FourCC("h01K")
        NewPerks_SniperSpawnerCount[0] = {[building] = 3}
        local granted = NewPerks_ApplySniperBurden(sniper, 0, building)
        record("51", granted, BlzGetUnitAttackCooldown(sniper, 0))

        local ally = Player(1)
        NewPerks_SetPerk(1, "perk_51")
        NewPerks_SniperSpawnerCount[1] = {[building] = 2}
        local allyUnit = CreateUnit(ally, FourCC("u005"), -3150, 0, 0)
        NewPerks_ApplySniperBurden(allyUnit, 1, building)
        SetUnitOwner(sniper, ally, false)
        record("transfer", NewPerks_GetEffectiveAttackRange(sniper), NewPerks_GetEffectiveAttackRange(allyUnit),
               BlzGetUnitAttackCooldown(sniper, 0))

        local serenity = FourCC("h06O")
        NewPerks_SniperSpawnerCount[0] = {[serenity] = 3}
        for _, name in ipairs({"n02K", "n02L"}) do
            local twin = spawn(name)
            NewPerks_ApplySniperBurden(twin, 0, serenity)
            record(name, NewPerks_GetEffectiveAttackRange(twin))
        end
        local arcanist, tower = spawn("h9M0"), FourCC("h9M2")
        NewPerks_SniperSpawnerCount[0] = {[tower] = 8}
        NewPerks_ApplySniperBurden(arcanist, 0, tower)
        record("arcanist", NewPerks_GetEffectiveAttackRange(arcanist))
        local arbalist = spawn("h7FH")
        NewPerks_ApplyDuelist56(arbalist)
        record("arbalist", NewPerks_GetEffectiveAttackRange(arbalist))

        NewPerks_SetPerk(0, "perk_59")
        local hunter, mark = spawn("hfoo"), FourCC("A0W1")
        UnitAddAbility(hunter, mark)
        NewPerks_SwornMarkAb1 = mark
        local marks = {}
        for use = 1, 3 do
            NewPerks_SwornQueueEscalatingCooldown(hunter, mark, marks)
            record("59", use, BlzGetUnitAbilityCooldownRemaining(hunter, mark))
        end
        BlzEndUnitAbilityCooldown(hunter, mark)
        record("59 refund", BlzGetUnitAbilityCooldownRemaining(hunter, mark))

        SetPlayerAlliance(p, Player(6), ALLIANCE_PASSIVE, false)
        local keepers = {}
        for i, code in ipairs({"A7H1", "A85S"}) do
            local id = FourCC(code)
            local u = CreateUnit(p, FourCC("h7FB"), -3500+1000*i, 100, 0)
            local v = CreateUnit(i == 1 and p or Player(6), FourCC(i == 1 and "hfoo" or "h016"), -3350+1000*i, 100, 0)
            keepers[i] = u
            SetWidgetLife(v, 140)
            BlzSetUnitRealField(u, UNIT_RF_MANA_REGENERATION, 0)
            SetUnitState(u, UNIT_STATE_MANA, 100)
            local cost = BlzGetUnitAbilityManaCost(u, id, 0)
            local readyAt = NewPerks_WellManaCost(u, id, 1)
            record(code, cost, readyAt, IssueTargetOrder(u, i == 1 and "heal" or "shadowstrike", v))
        end
        later(2, function()
            for i, u in ipairs(keepers) do record("mana", i, GetUnitState(u, UNIT_STATE_MANA)) end
        end)

        local caster = CreateUnit(p, FourCC("h7FB"), -3500, 100, 0)
        local target = CreateUnit(p, FourCC("hfoo"), -3320, 100, 0)
        SetWidgetLife(target, 130)
        local id = FourCC("A7H1")
        local trigger = CreateTrigger()
        TriggerRegisterPlayerUnitEvent(trigger, p, EVENT_PLAYER_UNIT_SPELL_EFFECT, nil)
        TriggerAddAction(trigger, function()
            if GetTriggerUnit() == caster then
                record("cast", GetSpellAbilityId(), BlzGetUnitAbilityCooldownRemaining(caster, id))
            end
        end)
        local function tryHeal(phase)
            local remaining = BlzGetUnitAbilityCooldownRemaining(caster, id)
            record(phase, remaining, IssueTargetOrder(caster, "heal", target))
        end
        BlzStartUnitAbilityCooldown(caster, id, 2.5)
        tryHeal("locked")
        later(3, function()
            tryHeal("after")
            later(2, checkRanges)
        end)
    end

    function main()
        later(1, scenario)
    end
end
"""


def build_probe_map(source: Path) -> None:
    if source.resolve() == live.TEST_MAP.resolve():
        raise ValueError(f"Reserved probe path: {source}")
    archive = MPQArchive.open(source)
    lua = archive.read("war3map.lua") + PROBE.encode()
    probe = rebuild_w3x_preserving_unknowns(archive, {"war3map.lua": lua}, prefix=archive.prefix)
    live.TEST_MAP.parent.mkdir(parents=True, exist_ok=True)
    live.TEST_MAP.write_bytes(probe)


def verify_lines(lines: list[str]) -> None:
    expected = {
        "05": (179,),
        "18": (0.875, 1.75),
        "89": (103, 1.75 / 1.2, 324),
        "90": (103, 1.75 / 1.2, 324),
        "84 n007": ("u9MW", 84, 1, 21, 550, 1, 21),
        "84 n00E": ("n00E", 124, 3, 26, "nil", 3, 26),
        "84 n02M": ("u9MW", 74, 1, 12, 1100, 1, 12),
        "84 hfoo": ("h01U", 24, 1, 2, "nil", 1, 2),
        "10 h06R": (69, "true", 114),
        "51": ("true", 1.9),
        "transfer": (580, 480, 1.9),
        "n02K": (290,),
        "n02L": (700,),
        "arcanist": (770,),
        "arbalist": (90,),
        "59 1": (120,),
        "59 2": (180,),
        "59 3": (240,),
        "59 refund": (0,),
        "A7H1": (34, 34, "true"),
        "A85S": (26, 26, "true"),
        "mana 1": (66,),
        "mana 2": (74,),
        "locked": (2.5, "false"),
        "after": (0, "true"),
        "cast": (int.from_bytes(b"A7H1", "big"), 0),
        "range 1": (380, 1.8),
        "range 4": (680, 1.95),
        "range 2": (480, 1.85),
        "range 0": (90, 1.8),
        "range 72": (7380, 5.3),
        "range 8": (1080, 2.15),
        "done": ("ok",),
    }
    for line in lines:
        if line.startswith("error "):
            raise AssertionError(line)
    for count, reach in [(1, 380), (4, 680), (2, 480), (0, 90), (72, 850), (8, 850)]:
        shots = [int(line.split()[2]) for line in lines if line.startswith(f"shot {count} ")]
        if len(shots) != 1 or abs(shots[0] - reach) > 60:
            raise AssertionError(f"Expected first attack near {reach} for {count} buildings, got {shots}")
    for name, values in expected.items():
        rows = [line.removeprefix(name + " ").split() for line in lines if line.startswith(name + " ")]
        if len(rows) != 1 or len(rows[0]) != len(values):
            raise AssertionError(f"{name} expected one row {values}, got {rows}")
        for value, actual in zip(values, rows[0], strict=True):
            if isinstance(value, str):
                ok = actual == value
            else:
                ok = isclose(float(actual), value, abs_tol=0.0001)
            if not ok:
                raise AssertionError(f"{name} expected {values}, got {rows[0]}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--map", type=Path, help="Built .w3x to check")
    args = parser.parse_args(argv)
    source = args.map.expanduser().resolve() if args.map else find_built_map()
    print(f"[MAP] {source} SHA-256={file_sha256(source)}")
    build_probe_map(source)
    try:
        lines, *_ = live.run_live()
        print("\n".join(lines))
        verify_lines(lines)
        print("[PASS] Perks 05, 10, 18, 51, 56, 59, 84, 89, 90, mana costs and cooldown enforcement")
    finally:
        live.TEST_MAP.unlink(missing_ok=True)
        live.RESULT_FILE.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
