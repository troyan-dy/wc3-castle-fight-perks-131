"""Play two 2v2 rounds with lobby bots in WC3 1.31.1 and check the final standings."""
from __future__ import annotations

import argparse
from pathlib import Path
from unittest.mock import patch

import live_test_131 as live
from project_config import file_sha256, find_built_map


SHOTS = [
    ("shot_settings.txt", "cf_shuffle_settings.png"),
    ("shot_round2.txt", "cf_shuffle_round2.png"),
    ("shot_stats.txt", "cf_shuffle_stats.png"),
    ("shot_river_building.txt", "cf_river_building.png"),
    ("shot_river_perk.txt", "cf_river_perk.png"),
    ("shot_river_all.txt", "cf_river_all.png"),
]

PROBE = r"""
do
    local probe, init = __CF_LIVE_PROBE, main
    local players = {{PLAYERS}}
    local westSize = #players - 2
    local river = {{RIVER}}
    local shuffle = {{SHUFFLE}}
    local configure = config
    function config()
        configure()
        for i = 2, #players do SetPlayerController(Player(players[i]), MAP_CONTROL_COMPUTER) end
    end
    local wins, report = {}, {}
    local elapsed, completed, started, picked, picks = 0, 0, nil, 0, 0
    local builds, wrongSide = {}, nil

    local function watchBots()
        local construction = CreateTrigger()
        for i = 2, #players do
            TriggerRegisterPlayerUnitEvent(construction, Player(players[i]), EVENT_PLAYER_UNIT_CONSTRUCT_START, nil)
        end
        TriggerAddAction(construction, function()
            local unit = GetConstructingStructure()
            if not dcb or hcb <= completed or not unit then return end
            local p, x = GetOwningPlayer(unit), GetUnitX(unit)
            local pid = GetPlayerId(p)
            if (x < 0) ~= IsPlayerInForce(p, M5) then wrongSide = "construction " .. pid end
            local list = E3[pid]
            for i = 0, _h.LinkedList_LinkedList_size(list)-1 do
                local b = _h.LinkedList_LinkedList_get(list,i)
                if b.qzb == GetUnitTypeId(unit) and builds[pid] ~= hcb then
                    builds[pid] = hcb
                    report[#report + 1] = string.format("round %d bot %d built %d at %.0f",hcb,pid,b.qzb,x)
                end
            end
        end)
        local move = _g.SetUnitPosition
        _g.SetUnitPosition = function(unit,x,y)
            if dcb and hcb > completed and not wrongSide then
                local p = GetOwningPlayer(unit)
                local pid = GetPlayerId(p)
                if unit == C9[pid] and N4[pid] and (x < 0) ~= IsPlayerInForce(p, M5) then
                    wrongSide = string.format("round %d bot %d teleported to %.0f",hcb,pid,x)
                end
            end
            return move(unit,x,y)
        end
    end

    local function botsBuilt(dt)
        local missing = {}
        for i = 2, #players do
            local pid = players[i]
            if builds[pid] ~= hcb then missing[#missing+1] = pid end
        end
        if dt >= 35 or wrongSide then
            for _, pid in ipairs(missing) do
                local bot = shb[pid]
                report[#report+1] = string.format("bot %d side=%d AI west=%s target=%.0f",pid,n4[pid],
                    tostring(bot and bot.yic), bot and bot.Uxb[1] or 0)
            end
            assert(not wrongSide, wrongSide)
            assert(#missing == 0, "no construction by bots " .. table.concat(missing,","))
        end
        return #missing == 0
    end

    local function finish(result)
        PreloadGenClear()
        PreloadGenStart()
        for _, line in ipairs(report) do Preload(line) end
        for _, err in ipairs(probe.errors) do Preload("error " .. err:gsub('[\r\n"]', ' '):sub(1, 180)) end
        Preload(tostring(result):gsub('[\r\n"]', ' '):sub(1, 180))
        PreloadGenEnd("cfperks_test\\result.txt")
    end

    local function inspectRound()
        local westCount, eastCount = CountPlayersInForceBJ(M5), CountPlayersInForceBJ(L5)
        report[#report + 1] = string.format("round %d size %dv%d", hcb, westCount, eastCount)
        assert(westCount == 2 and eastCount == 2, "team sizes with extra builders")
        local changed, solo = 0, nil
        for _, pid in ipairs(players) do
            local player, builder = Player(pid), C9[pid]
            local west = IsPlayerInForce(player, M5)
            assert(west ~= IsPlayerInForce(player, L5), "missing or duplicated player " .. pid)
            assert(builder and GetOwningPlayer(builder) == player and UnitAlive(builder), "builder " .. pid)
            local x = GetUnitX(builder)
            report[#report + 1] = string.format("round %d player %d %s x=%.0f", hcb, pid, west and "W" or "E", x)
            assert(west and x < 0 or not west and x > 0, "wrong base for player " .. pid)
            if west ~= (pid < 6) then changed = changed + 1 end
            if west then wins[pid] = (wins[pid] or 0) + 1; solo = pid end
            for _, id in ipairs(players) do
                if id ~= pid then
                    local other = Player(id)
                    local allied = west == IsPlayerInForce(other, M5)
                    local pair = pid .. "/" .. id
                    assert(IsPlayerAlly(player, other) == allied, "alliance " .. pair)
                    assert(GetPlayerAlliance(player, other, ALLIANCE_SHARED_VISION) == allied, "vision " .. pair)
                    assert(allied or not GetPlayerAlliance(player, other, ALLIANCE_SHARED_CONTROL), "control " .. pair)
                end
            end
        end
        assert(changed == (shuffle and hcb == 2 and 2 or 0), "changed slots " .. changed)
        if westSize == 1 then
            local extra = ForcePickRandomPlayer(Cdb[solo])
            assert(extra and IsPlayerInForce(extra, M5), "missing extra builder")
            assert(GetPlayerAlliance(extra, Player(solo), ALLIANCE_SHARED_CONTROL), "builder control")
            assert(not CF131_Stats[GetPlayerId(extra)], "duplicate standings row")
            Q6[GetPlayerId(extra)] = 0
        end
        local board = _h.HashMap_HashMap_get(m9, 0)
        local grids = NewPerks_BanGetScreen(0).gDc.YCc
        local get = _h.ArrayList_ArrayList_get
        local ally = get(board.e1d, 1).ltd
        if westSize == 1 and hcb == 1 then
            assert(ally and IsPlayerInForce(Player(ally.jAd), Cdb[0]), "extra builder missing on board")
        else
            local player = get(grids, 1).R6c
            assert(player ~= Player(0) and IsPlayerAlly(Player(0), player), "wrong draft teammate")
            assert(ally.jAd == GetPlayerId(player), "wrong board teammate")
        end
        assert(picks > 0, "no draft picks in round " .. hcb)
    end

    local function winWest()
        for _, pid in ipairs(players) do
            Q6[pid] = 10 * hcb + pid
        end
        SetPlayerState(Player(0), PLAYER_STATE_RESOURCE_GOLD, Bcb + 100 * hcb)
        completed, started, picked, picks = hcb, nil, 0, 0
        _h.handleTeamVictory(0)
    end

    local function inspectResults()
        local panel = BlzGetFrameByName("CF131MatchStats", 0)
        assert(panel and BlzFrameIsVisible(panel), "standings hidden")
        local function value(row, col)
            return tonumber(BlzFrameGetText(BlzGetFrameByName("CF131Stats" .. row .. "_" .. col, 0)))
        end
        local expected = {}
        for _, pid in ipairs(players) do
            local row = CF131_Stats[pid]
            report[#report + 1] = string.format("player %d wins=%d rounds=%d kills=%d gold=%d",
                pid, row.wins, row.rounds, row.kills, row.gold)
            assert(row.wins == (wins[pid] or 0) and row.rounds == 2, "wrong record " .. pid)
            assert(row.kills == 30 + 2 * pid, "wrong kills " .. pid)
            expected[row.kills] = row
        end
        if westSize == 2 then assert(CF131_Stats[0].gold == 300, "starting gold or round reset included") end
        local standings = westSize == 1 and {1, 1, 0} or (shuffle and {2, 1, 1, 0} or {2, 2, 0, 0})
        for i, count in ipairs(standings) do
            local kills = value(i, 5)
            local row = expected[kills]
            assert(row and row.wins == count and value(i, 3) == count and value(i, 4) == 2
                and value(i, 6) == row.gold, "wrong displayed row " .. i)
            expected[kills] = nil
        end
    end

    local function inspectRiver(dt)
        local west = IsPlayerInForce(Player(0), M5)
        local westX = westSize == 1 and -450 or -675
        local x, enemyX = west and westX or 225, west and 225 or westX
        local function hover(px, py)
            CF131_RiverHover(px, py)
            local text = BlzGetFrameByName("CF131RiverHint", 0)
            if text and BlzFrameIsVisible(BlzFrameGetParent(text)) then return BlzFrameGetText(text) end
        end
        if dt == 4 then
            SetCameraPosition(0, -1780)
        elseif dt == 6 then
            assert(not hover(enemyX+40,-1730), "hidden enemy tooltip")
            local size, get = _h.LinkedList_LinkedList_size, _h.LinkedList_LinkedList_get
            local chosen = {}
            for i = 0, size(E3[0])-1 do
                local b = get(E3[0],i)
                if b.fGb then chosen[b.fGb.gGb] = b end
            end
            for line, keys in ipairs({"QWER","ASDF","YX"}) do
                for col = 1, #keys do
                    local key = keys:sub(col,col)
                    local building = assert(chosen[key], "building " .. key)
                    local desc = hover(x-120+(col-1)*80,-1730-(line-1)*100)
                    if key == "Y" and NewPerks_HasPerk(0, "perk_04") then
                        assert(not desc, "Towerless must leave Y empty")
                    else
                        assert(desc and desc:find(building.mzb,1,true) and desc:find(building.wFb,1,true),
                            "description " .. key)
                    end
                end
            end
            assert(not hover(x+40,-1930) and not hover(x+120,-1930), "occupied empty slot")
            hover(x+40,-1730)
            probe.marker("shot_river_building.txt")
        elseif dt == 8 then
            local perk = _h.LinkedList_LinkedList_getLast(A3[0])
            local desc = assert(hover(x-120,-1610), "perk hover")
            assert(desc:find(perk.uGb,1,true) and desc:find(perk.wGb,1,true), "perk description")
            probe.marker("shot_river_perk.txt")
        elseif dt == 10 then
            f7,h7 = amb-1,59
        elseif dt == 12 then
            local concealed = NewPerks_BlackLedgerTeamHas(west and L5 or M5)
            assert((hover(enemyX+40,-1730) == nil) == concealed, "enemy reveal")
            assert(not hover(0,0), "stale tooltip")
            ClearTextMessages()
            SetCameraPosition(0,-1780)
        elseif dt == 13 then
            probe.marker("shot_river_all.txt")
            report[#report + 1] = "round " .. hcb .. " terrain hover and reveal passed"
        end
    end

    local function tick()
        elapsed = elapsed + 1
        assert(elapsed < 230, "timeout round=" .. hcb .. " phase=" .. tostring(NewPerks_BanPhase)
            .. " pick=" .. tostring(Mgb and Mgb.Nrc) .. " completed=" .. completed)
        if elapsed == 4 then
            BlzFrameClick(CF131_Buttons.custom)
        elseif elapsed == 5 then
            if shuffle then BlzFrameClick(CF131_Buttons["shuffle+"]) end
            BlzFrameClick(CF131_Buttons["wins-"])
        elseif elapsed == 6 then
            assert(CF131_Shuffle == (shuffle and 2 or 1) and NewPerks_BestOfN == 2, "warmup settings")
            probe.marker("shot_settings.txt")
            Mgb.Trc, Mgb.Urc = 5, 2
        elseif elapsed < 8 then
            return
        elseif completed == 2 then
            started = started or elapsed
            if elapsed == started + 5 then probe.marker("shot_stats.txt") end
            if elapsed >= started + 7 then
                assert(NewPerks_MatchEnded and leb, "match still running")
                inspectResults()
                return true
            end
        elseif dcb and hcb > completed then
            if not started then
                started = elapsed
                inspectRound()
            elseif elapsed == started + 3 and hcb == 2 then
                probe.marker("shot_round2.txt")
            elseif river and elapsed < started + 15 then
                inspectRiver(elapsed - started)
            elseif elapsed >= started + 5 and botsBuilt(elapsed - started) then
                winWest()
            end
        elseif Mgb.Xrc ~= nil then
            BlzFrameClick(probe.ready_btn)
        elseif NewPerks_BanPhase == "VOTE" then
            BlzFrameClick(NewPerks_BanVote.skip)
        elseif NewPerks_BanPhase == "NORMAL" and Mgb.Nrc > 0 and Mgb.Nrc ~= picked then
            for _, button in ipairs(probe.pick_btns) do
                if BlzFrameIsVisible(button) then
                    picked, picks = Mgb.Nrc, picks + 1
                    BlzFrameClick(button)
                    break
                end
            end
        end
    end

    function main()
        probe.marker("phase_main_start.txt")
        local ok, err = pcall(init)
        if not ok then finish(err) return end
        watchBots()
        probe.marker("phase_main_done.txt")
        local timer = CreateTimer()
        probe.orig_TimerStart(timer, 1., true, function()
            if elapsed == 0 then probe.marker("phase_t0.txt") end
            local success, done = pcall(tick)
            if not success or done then
                DestroyTimer(timer)
                finish(success and "passed" or done)
            end
        end)
    end
end
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--map", type=Path, help="Built .w3x to check")
    parser.add_argument("--screenshots", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--uneven", action="store_true", help="Move the solo player to a two-player team")
    mode.add_argument("--fixed-teams", action="store_true", help="Keep the initial teams for both rounds")
    parser.add_argument("--river", action="store_true", help="Pan under the river and hover both icon types")
    args = parser.parse_args()
    source = args.map.expanduser().resolve() if args.map else find_built_map()
    if source == live.TEST_MAP:
        parser.error("Choose the built map, the probe path is reserved")
    print(f"[MAP] {source} SHA-256={file_sha256(source)}")
    players = "{0, 6, 8}" if args.uneven else "{0, 1, 6, 8}"
    probe = PROBE.replace("{{PLAYERS}}", players).replace("{{RIVER}}", str(args.river).lower())
    probe = probe.replace("{{SHUFFLE}}", str(not args.fixed_teams).lower())
    with patch.object(live, "POST_PROBE_LUA", probe), patch.object(live, "SHOT_MARKERS", SHOTS):
        live.build_probe_map(source)
        try:
            lines, shots, logs, _ = live.run_live(take_shots=args.screenshots)
            print("\n".join(lines))
            if logs:
                print(logs)
            for path in shots:
                print(f"[SHOT] {path}")
            if not lines or lines[-1] != "passed" or any(line.startswith("error ") for line in lines):
                raise AssertionError("Shuffle or final standings check failed")
        finally:
            live.TEST_MAP.unlink(missing_ok=True)
            live.RESULT_FILE.unlink(missing_ok=True)
            for marker in live.PHASE_MARKERS + [name for name, _ in SHOTS]:
                (live.CMD_DATA / marker).unlink(missing_ok=True)


if __name__ == "__main__":
    main()
