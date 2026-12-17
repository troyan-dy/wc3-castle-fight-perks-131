from pathlib import Path
import unittest

from lupa.lua53 import LuaRuntime


MODULE = Path(__file__).resolve().parents[1] / "data" / "round_shuffle.lua"


class RoundShuffleTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute("""
            function Player(id) return id end
            GetPlayerId = Player
            function GetLocalPlayer() return 0 end
            function NewPerks_BanGetScreen(id) return screens[id] end
            function IsPlayerInForce(id, force) return force[id] == true end
            function CountPlayersInForceBJ(force)
                local n = 0
                for id in pairs(force) do n = n + 1 end
                return n
            end
            function ForceAddPlayer(force, id) force[id] = true end
            function ForceRemovePlayer(force, id) force[id] = nil end
            function SetPlayerTeam(id, side) teams[id] = side end
            bj_ALLIANCE_UNALLIED = 0
            function SetPlayerAllianceStateBJ(id, other, state)
                assert(state == bj_ALLIANCE_UNALLIED)
                allies[id][other] = false
            end
            function GetRandomInt(low, high)
                calls = calls + 1
                return math.random(low, high)
            end
            function SetImageRenderAlways(image, visible) image.visible = visible end
            function DisplayTimedTextToPlayer(id, x, y, duration, message) messages[id] = message end
            function GetPlayerName(id) return 'P' .. id end
            NewPerks_AdminColorName = GetPlayerName
            function BlzFrameSetVisible(frame, visible) frame.visible = visible end
            function update()
                for id in pairs(n4) do
                    for other in pairs(n4) do
                        if n4[id] == n4[other] then allies[id][other] = true end
                    end
                end
            end
            function get(t, key) return t[key] end
            _h = {
                __wurst_objectToIndex = Player, HashMap_HashMap_get = get,
                IterableMap_IterableMap_put = function(t, key, value) t[key] = value end,
                LinkedList_LinkedList_size = function(t) return #t end,
                LinkedList_LinkedList_getEntry = function(t, i) return t[i+1] end,
                LinkedList_LinkedList_pop = table.remove,
                LinkedList_LinkedList_push = table.insert,
                TableLayout_TableLayout_applyTo = function(layout)
                    assert(layout.vqb[#layout.vqb] == "summary")
                end,
                ArrayList_ArrayList_size = function(t) return #t end,
                ArrayList_ArrayList_get = function(t, i) return t[i+1] end,
                updateAlliances = update,
                ReactivePlayerMultiboard_ReactivePlayerMultiboard_renderNow = function() end,
            }
            function OE(builder, id)
                table.insert(builder.jFb.e1d, {ltd=qbb[id], ktd={}})
            end
            function setup(west, east)
                CF131_Shuffle, calls = 2, 0
                shb, N4 = {}, {}
                M5, L5, Ecb, n4, teams, allies, messages, Cdb = {}, {}, {}, {}, {}, {}, {}, {}
                Mgb = {Lrc={[M5]={muc={}}, [L5]={muc={}}}}
                screens, m9, qbb, Xkb, Ykb = {}, {}, {}, {}, {}
                for i, ids in ipairs({west, east}) do
                    local force = i == 1 and M5 or L5
                    for j, id in ipairs(ids) do
                        force[id], n4[id], teams[id], allies[id] = true, i-1, i-1, {}
                        Cdb[id] = {}
                        Ecb[id] = (i-1)*6 + j-1
                        Mgb.Lrc[force].muc[j] = {oqb={quc=id}}
                        qbb[id] = {jAd=id}
                    end
                end
                local info = {YCc={}, e4c={vqb={"summary"}}}
                function info.CF131_addGrid(id)
                    table.insert(info.YCc, {R6c=id, CF131_frame={}})
                    table.insert(info.e4c.vqb, "ally")
                end
                screens[0] = {rCc={}, gDc=info}
                m9[0] = {e1d={}}
                for id, side in pairs(n4) do
                    screens[0].rCc[id] = Ecb[id]
                    if side == 0 then
                        table.insert(screens[0].gDc.YCc, {R6c=id})
                        table.insert(m9[0].e1d, {ltd=qbb[id], ktd={}})
                    end
                end
                CF131_PadBoard({jFb=m9[0]}, M5)
                update()
            end
            Ahb = {}
            function addBot(pid)
                local west = n4[pid] == 0
                local bot = {Vxb=pid, yic=west, target=west and -3840 or 3840}
                bot.Wxb = {Gic=bot}
                shb[pid], N4[pid] = bot, true
                return bot
            end
            function _h.FSM_FSM_changeState(fsm, state)
                assert(state == Ahb)
                local ai = fsm.Gic
                ai.target = ai.yic and -3840 or 3840
            end
            function check()
                local used = {}
                for i, force in ipairs({M5,L5}) do
                    for _, node in ipairs(Mgb.Lrc[force].muc) do
                        local id = node.oqb.quc
                        assert(force[id] and n4[id] == i-1 and teams[id] == i-1)
                        assert(Ecb[id] // 6 == i-1 and not used[Ecb[id]])
                        used[Ecb[id]] = true
                        assert(screens[0].rCc[id] == Ecb[id])
                        for other in pairs(n4) do
                            assert((allies[id][other] == true) == (n4[id] == n4[other]))
                        end
                    end
                end
            end
        """)
        self.lua.execute(MODULE.read_text("utf-8"))

    def test_change_teammates_without_repeating_or_mirroring_the_same_matchup(self):
        self.lua.execute("""
            setup({0, 2}, {6, 8})
            for i = 1, 25 do
                local old = {}
                for id in pairs(M5) do old[id] = true end
                CF131_ShuffleTeams()
                check()
                local retained = 0
                for id in pairs(M5) do if old[id] then retained = retained+1 end end
                assert(retained == 1)
                local seen = {}
                for _, grid in ipairs(screens[0].gDc.YCc) do
                    assert(n4[grid.R6c] == n4[0] and not seen[grid.R6c])
                    seen[grid.R6c] = true
                end
                for _, row in ipairs(m9[0].e1d) do assert(seen[row.ltd.jAd]) end
                assert(messages[0])
            end
        """)

    def test_preserve_uneven_sizes_and_unused_slots(self):
        self.lua.execute("""
            setup({0, 2, 4}, {8, 11})
            for i = 1, 10 do
                CF131_ShuffleTeams()
                check()
                assert(not (M5[1] or L5[1] or M5[6] or L5[6]))
            end
        """)

    def test_bot_rebuilds_its_search_area_on_each_side_change(self):
        self.lua.execute("""
            setup({0}, {8})
            local bot = addBot(8)
            CF131_ShuffleTeams()
            assert(M5[8] and bot.target == -3840)
            CF131_ShuffleTeams()
            assert(L5[8] and bot.target == 3840)
        """)

    def test_five_bots_search_their_own_side_after_two_shuffles(self):
        self.lua.execute("""
            setup({0, 1, 2}, {6, 7, 8})
            for _, pid in ipairs({1, 2, 6, 7, 8}) do addBot(pid) end
            local draws = {1, 1, 3, 2, 2, 1, 2, 1}
            function GetRandomInt(low, high)
                calls = calls + 1
                local value = draws[calls]
                assert(value and value >= low and value <= high)
                return value
            end
            local westByShuffle = {
                {[1]=true, [2]=true, [6]=false, [7]=false, [8]=true},
                {[1]=false, [2]=false, [6]=true, [7]=true, [8]=true},
            }
            for shuffle, westByPid in ipairs(westByShuffle) do
                CF131_ShuffleTeams()
                check()
                assert(L5[0] and M5[8])
                for pid, west in pairs(westByPid) do
                    assert(IsPlayerInForce(pid, M5) == west)
                    local bot = shb[pid]
                    assert(bot.yic == west and bot.target == (west and -3840 or 3840),
                        ("bot %d search side after shuffle %d"):format(pid, shuffle))
                end
            end
        """)

    def test_duel_changes_sides_and_disabled_mode_consumes_no_random_numbers(self):
        self.lua.execute("setup({0}, {8}); CF131_Shuffle = 1; CF131_ShuffleTeams(); check()")
        self.assertEqual(self.lua.execute("return calls, n4[0], n4[8]"), (0, 0, 1))
        self.lua.execute("CF131_Shuffle = 2; CF131_ShuffleTeams(); check()")
        self.assertEqual(self.lua.execute("return n4[0], n4[8]"), (1, 0))

    def test_move_from_solo_to_a_larger_team_shows_new_allies_and_keeps_grid_off(self):
        self.lua.execute("""
            setup({0}, {6, 8})
            Ykb[0], Xkb[0], CF131_GridVisible = {}, {}, false
            assert(not m9[0].e1d[2].ktd.visible and not m9[0].e1d[2].ltd)
            CF131_ShuffleTeams()
            check()
            local grid = screens[0].gDc.YCc[2]
            local row = m9[0].e1d[2]
            assert(grid.CF131_frame.visible and grid.R6c ~= 0 and L5[grid.R6c])
            assert(row.ktd.visible and row.ltd.jAd == grid.R6c)
            assert(not Ykb[0].visible and not Xkb[0].visible)
        """)
