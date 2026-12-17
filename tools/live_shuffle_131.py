"""Check team shuffling, bot construction and standings in a live WC3 1.31.1 series."""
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
    local rounds, teamSize = {{ROUNDS}}, {{TEAM_SIZE}}
    local extended = teamSize == 3
    local westSize = #players - teamSize
    local river = {{RIVER}}
    local shuffle = {{SHUFFLE}}
    local configure = config
    function config()
        configure()
        for i = 2, #players do SetPlayerController(Player(players[i]), MAP_CONTROL_COMPUTER) end
    end
    local wins, report, sides, bots = {}, {}, {}, {}
    local elapsed, completed, started, picked, picks = 0, 0, nil, 0, 0
    local summarized
    for i, pid in ipairs(players) do
        sides[pid] = pid < 6
        if i > 1 then bots[pid] = {} end
    end

    local function onSide(west, x)
        return west and x < 0 or not west and x > 0
    end

    local function botRound(unit)
        if not dcb or hcb <= completed or not unit then return end
        local pid = GetPlayerId(GetOwningPlayer(unit))
        local state = bots[pid]
        if not state then return end
        if state.round ~= hcb then
            state = {round = hcb, builds = {}, started = 0, finished = 0, wrong = {}}
            bots[pid] = state
        end
        return state, pid
    end

    local function checkSide(state, pid, kind, x, y)
        if not onSide(IsPlayerInForce(Player(pid), M5), x) then
            if not state.wrong[kind] then
                report[#report + 1] = string.format("round %d bot %d wrong-side %s at %.0f,%.0f",
                    hcb, pid, kind, x, y)
                state.wrong[kind] = true
            end
            return false
        end
        return true
    end

    local function watchBots()
        local function observe(event, getUnit, finished)
            local trigger = CreateTrigger()
            for i = 2, #players do
                TriggerRegisterPlayerUnitEvent(trigger, Player(players[i]), event, nil)
            end
            TriggerAddAction(trigger, function()
                local unit = getUnit()
                local state, pid = botRound(unit)
                if not state then return end
                local x, y = GetUnitX(unit), GetUnitY(unit)
                if not checkSide(state, pid, "construction", x, y) then return end
                local building = state.builds[unit]
                if finished then
                    if building == "started" then
                        state.builds[unit], state.finished = "finished", state.finished + 1
                        if state.finished == 1 then
                            report[#report + 1] = string.format("round %d bot %d finished %d (handle %d) at %.0f,%.0f t=%ds",
                                hcb, pid, GetUnitTypeId(unit), GetHandleId(unit), x, y, elapsed)
                        end
                    end
                elseif not building then
                    local id, list = GetUnitTypeId(unit), E3[pid]
                    local count = list and _h.LinkedList_LinkedList_size(list) or 0
                    for i = 0, count - 1 do
                        if _h.LinkedList_LinkedList_get(list, i).qzb == id then
                            state.builds[unit], state.started = "started", state.started + 1
                            if state.started == 1 then
                                report[#report + 1] = string.format("round %d bot %d started %d (handle %d) at %.0f,%.0f t=%ds",
                                    hcb, pid, id, GetHandleId(unit), x, y, elapsed)
                            end
                            break
                        end
                    end
                end
            end)
        end
        observe(EVENT_PLAYER_UNIT_CONSTRUCT_START, GetConstructingStructure, false)
        observe(EVENT_PLAYER_UNIT_CONSTRUCT_FINISH, GetConstructedStructure, true)
        local move = _g.SetUnitPosition
        _g.SetUnitPosition = function(unit,x,y)
            local state, pid = botRound(unit)
            if state and (unit == C9[pid] or shb[pid] and unit == shb[pid].lzb) then
                checkSide(state, pid, "teleport", x, y)
            end
            return move(unit,x,y)
        end
        local orderBuild = _g.IssueBuildOrderById
        _g.IssueBuildOrderById = function(unit, id, x, y)
            local state, pid = botRound(unit)
            if state then checkSide(state, pid, "build order", x, y) end
            return orderBuild(unit, id, x, y)
        end
    end

    local function summarizeBots()
        for i = 2, #players do
            local pid = players[i]
            local state = bots[pid]
            local count, finished = 0, 0
            if state.round == hcb then
                count, finished = state.started, state.finished
            end
            local bot, builder = shb[pid], C9[pid]
            local target = bot and bot.Uxb
            report[#report + 1] = string.format(
                "round %d bot %d side=%s AI west=%s builder=%.0f,%.0f target=%.0f,%.0f started=%d finished=%d",
                hcb, pid, tostring(n4[pid]), tostring(bot and bot.yic),
                builder and GetUnitX(builder) or 0, builder and GetUnitY(builder) or 0,
                target and target[1] or 0, target and target[2] or 0, count, finished)
        end
        summarized = hcb
    end

    local function reportWaiting(pid, dt)
        local player, bot = Player(pid), shb[pid]
        local building = bot and bot.Bic and bot.Bic.etb
        report[#report + 1] = string.format(
            "round %d bot %d waiting at +%ds gold=%d lumber=%d type=%s goldCost=%s lumberCost=%s",
            hcb, pid, dt, GetPlayerState(player, PLAYER_STATE_RESOURCE_GOLD),
            GetPlayerState(player, PLAYER_STATE_RESOURCE_LUMBER), tostring(building and building.qzb),
            tostring(building and building.SGb), tostring(building and building.TGb))
    end

    local function botsBuilt(dt)
        local missing, wrong = {}, {}
        for i = 2, #players do
            local pid = players[i]
            local state = bots[pid]
            if state.round ~= hcb or state.started == 0 or extended and state.finished == 0 then
                missing[#missing + 1] = pid
                if extended and (dt == 30 or dt == 60) then reportWaiting(pid, dt) end
            end
            if state.round == hcb and next(state.wrong) then wrong[#wrong + 1] = pid end
        end
        if extended then
            if #wrong == 0 and (dt < 30 or #missing > 0 and dt < 60) then return false end
        elseif #missing > 0 and dt < 35 then
            return false
        end
        summarizeBots()
        assert(#wrong == 0, "wrong-side bot activity by " .. table.concat(wrong, ","))
        local requirement = extended and "no completed draft construction by bots " or "no draft construction by bots "
        assert(#missing == 0, requirement .. table.concat(missing, ","))
        return true
    end

    local function finish(result)
        PreloadGenClear()
        PreloadGenStart()
        for _, line in ipairs(report) do Preload(line) end
        for _, err in ipairs(probe.errors) do Preload("error " .. err:gsub('[\r\n"]', ' '):sub(1, 180)) end
        Preload(tostring(result):gsub('[\r\n"]', ' '):sub(1, 180))
        PreloadGenEnd("cfperks_test\\result.txt")
    end

    local function inspectThreePlayerRoster(grids, rows)
        local expected, draft, board = {}, {}, {}
        local size, get = _h.ArrayList_ArrayList_size, _h.ArrayList_ArrayList_get
        for _, pid in ipairs(players) do
            if sides[pid] == sides[0] then expected[#expected + 1] = tostring(pid) end
        end
        for i = 0, size(grids) - 1 do
            local grid = get(grids, i)
            local player = grid and grid.R6c
            draft[#draft + 1] = tostring(player and GetPlayerId(player))
        end
        for i = 0, size(rows) - 1 do
            local row = get(rows, i)
            local ally = row and row.ltd
            board[#board + 1] = tostring(ally and ally.jAd)
        end
        report[#report + 1] = string.format("round %d roster expected=%s draft=%s board=%s", hcb,
            table.concat(expected, ","), table.concat(draft, ","), table.concat(board, ","))
        table.sort(expected)
        table.sort(draft)
        table.sort(board)
        local roster = table.concat(expected, ",")
        assert(table.concat(draft, ",") == roster, "wrong draft teammate IDs")
        assert(table.concat(board, ",") == roster, "wrong board teammate IDs")
    end

    local function inspectRound()
        local westCount, eastCount = CountPlayersInForceBJ(M5), CountPlayersInForceBJ(L5)
        report[#report + 1] = string.format("round %d size %dv%d at t=%ds", hcb, westCount, eastCount, elapsed)
        assert(westCount == teamSize and eastCount == teamSize, "team sizes with extra builders")
        local changed, solo = 0, nil
        for _, pid in ipairs(players) do
            local player, builder = Player(pid), C9[pid]
            local west = IsPlayerInForce(player, M5)
            assert(west ~= IsPlayerInForce(player, L5), "missing or duplicated player " .. pid)
            assert(builder and GetOwningPlayer(builder) == player and UnitAlive(builder), "builder " .. pid)
            local x = GetUnitX(builder)
            report[#report + 1] = string.format("round %d player %d %s->%s at %.0f,%.0f",
                hcb, pid, sides[pid] and "W" or "E", west and "W" or "E", x, GetUnitY(builder))
            assert(onSide(west, x), "wrong base for player " .. pid)
            if west ~= sides[pid] then changed = changed + 1 end
            sides[pid] = west
            if west then solo = pid end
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
        if shuffle and hcb > 1 then
            assert(changed == 2 or teamSize == 3 and changed == 4, "changed slots " .. changed)
        else
            assert(changed == 0, "changed slots " .. changed)
        end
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
        if teamSize == 3 then
            inspectThreePlayerRoster(grids, board.e1d)
        elseif westSize == 1 and sides[0] then
            local ally = get(board.e1d, 1).ltd
            assert(ally and IsPlayerInForce(Player(ally.jAd), Cdb[0]), "extra builder missing on board")
        else
            local player, ally = get(grids, 1).R6c, get(board.e1d, 1).ltd
            assert(player and player ~= Player(0) and IsPlayerAlly(Player(0), player), "wrong draft teammate")
            assert(ally and ally.jAd == GetPlayerId(player), "wrong board teammate")
        end
        assert(picks > 0, "no draft picks in round " .. hcb)
    end

    local function winWest()
        for _, pid in ipairs(players) do
            Q6[pid] = 10 * hcb + pid
            if sides[pid] then wins[pid] = (wins[pid] or 0) + 1 end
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
            assert(row.wins == (wins[pid] or 0) and row.rounds == rounds, "wrong record " .. pid)
            assert(row.kills == 5 * rounds * (rounds + 1) + rounds * pid, "wrong kills " .. pid)
            expected[#expected + 1] = row
        end
        if westSize == teamSize then
            assert(CF131_Stats[0].gold == 50 * rounds * (rounds + 1), "starting gold or round reset included")
        end
        table.sort(expected, function(a, b)
            if a.wins == b.wins then return a.pid < b.pid end
            return a.wins > b.wins
        end)
        for i, row in ipairs(expected) do
            assert(value(i, 3) == row.wins and value(i, 4) == rounds and value(i, 5) == row.kills
                and value(i, 6) == row.gold, "wrong displayed row " .. i)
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
        assert(elapsed < (extended and 90 * rounds + 10 or 230), "timeout round=" .. hcb .. " phase=" .. tostring(NewPerks_BanPhase)
            .. " pick=" .. tostring(Mgb and Mgb.Nrc) .. " completed=" .. completed)
        if elapsed == 4 then
            BlzFrameClick(CF131_Buttons.custom)
        elseif elapsed == 5 then
            if shuffle then BlzFrameClick(CF131_Buttons["shuffle+"]) end
            local delta = rounds - NewPerks_BestOfN
            for i = 1, math.abs(delta) do BlzFrameClick(CF131_Buttons[delta > 0 and "wins+" or "wins-"]) end
        elseif elapsed == 6 then
            assert(CF131_Shuffle == (shuffle and 2 or 1) and NewPerks_BestOfN == rounds, "warmup settings")
            if extended then assert(Bcb == 250 and Acb == 125, "starting resources") end
            probe.marker("shot_settings.txt")
            Mgb.Trc, Mgb.Urc = extended and 3 or 5, extended and 1 or 2
        elseif elapsed < 8 then
            return
        elseif completed == rounds then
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
            end
            local dt = elapsed - started
            if dt == 3 and hcb == 2 then
                probe.marker("shot_round2.txt")
            end
            if river and dt < 15 then
                inspectRiver(dt)
            elseif (extended or dt >= 5) and botsBuilt(dt) then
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
                if not success and dcb and hcb > completed and summarized ~= hcb then summarizeBots() end
                finish(success and "passed" or done)
            end
        end)
    end
end
"""


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--map", type=Path, help="Built .w3x to check")
    parser.add_argument("--screenshots", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--uneven", action="store_true", help="Move the solo player to a two-player team")
    mode.add_argument("--fixed-teams", action="store_true", help="Keep the initial teams throughout the series")
    parser.add_argument("--rounds", type=int, choices=(2, 3, 4), help="Rounds to play (default: 2 for 2v2, 3 for 3v3)")
    parser.add_argument("--team-size", type=int, choices=(2, 3), default=2, help="Players per team (default: 2)")
    parser.add_argument("--river", action="store_true", help="Pan under the river and hover both icon types")
    args = parser.parse_args(argv)
    if args.rounds is None:
        args.rounds = args.team_size
    if args.team_size == 3 and (args.uneven or args.river):
        parser.error("--team-size 3 cannot be used with --uneven or --river")
    if args.team_size == 3 and args.rounds == 2:
        parser.error("--team-size 3 requires 3 or 4 rounds")
    if args.team_size == 2 and args.rounds != 2:
        parser.error("--team-size 2 requires 2 rounds")
    source = args.map.expanduser().resolve() if args.map else find_built_map()
    if source == live.TEST_MAP:
        parser.error("Choose the built map, the probe path is reserved")
    print(f"[MAP] {source} SHA-256={file_sha256(source)}")
    players = "{0, 1, 2, 6, 7, 8}" if args.team_size == 3 else ("{0, 6, 8}" if args.uneven else "{0, 1, 6, 8}")
    probe = PROBE.replace("{{PLAYERS}}", players).replace("{{RIVER}}", str(args.river).lower())
    probe = probe.replace("{{SHUFFLE}}", str(not args.fixed_teams).lower())
    probe = probe.replace("{{ROUNDS}}", str(args.rounds)).replace("{{TEAM_SIZE}}", str(args.team_size))
    with patch.object(live, "POST_PROBE_LUA", probe), patch.object(live, "SHOT_MARKERS", SHOTS):
        live.build_probe_map(source)
        try:
            lines, shots, logs, _ = live.run_live(
                take_shots=args.screenshots, timeout=max(300, args.rounds * 90 + 60)
            )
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
