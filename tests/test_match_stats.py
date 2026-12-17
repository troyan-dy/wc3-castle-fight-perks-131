"""Play complete rounds and read the resulting 1.31 scoreboard."""
from pathlib import Path
import re
import unittest

from lupa.lua53 import LuaRuntime


MODULE = Path(__file__).resolve().parents[1] / "data" / "match_stats.lua"


class MatchStatsTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute("""
            M5, L5 = {[0]=true, [2]=true}, {[7]=true, [11]=true}
            Cdb, Bcb = {}, 750
            names = {[0]="Фёдор", [2]="Max", [7]="Ogre (ИИ)", [11]="Luna"}
            function Player(pid) return pid end
            NewPerks_BuildCancelByPid, NewPerks_BuildCancelByUnit, Aob = {}, {}, {}
            function GetUnitPointValue(u) return u end
            function ClearTextMessages() end
            function GetLocalPlayer() return 0 end
            function GetPlayerName(p) return names[p] end
            function GetPlayerState(p, state) return balance[p] end
            function IsPlayerInForce(p, force) return force[p] end
            function NewPerks_PressureSide(p)
                if M5[p] then return 0 elseif L5[p] then return 1 end
            end
            function begin(id)
                balance, Q6, V6, U6, O6, N6, L6 = {}, {}, {}, {}, {}, {}, {}
                for pid = 0, 11 do
                    balance[pid], Q6[pid], V6[pid], U6[pid] = Bcb, 0, 0, 0
                    O6[pid], N6[pid], L6[pid] = 0, 0, 0
                end
                CF131_StatsBegin(id)
            end
            frames = {}
            function BlzCreateFrameByType(kind, name, parent)
                local frame = {kind=kind, parent=parent, name=name}
                frames[#frames + 1] = frame
                return frame
            end
            BlzCreateFrame = BlzCreateFrameByType
            function BlzFrameSetText(frame, text) frame.text = text end
            function BlzFrameSetVisible(frame, visible) frame.visible = visible end
            function BlzFrameSetScale(frame, scale) frame.scale = scale end
            function BlzFrameSetPoint(frame, point, parent, anchor, x, y)
                frame.x, frame.y = x * (frame.scale or 1), y * (frame.scale or 1)
            end
            for _, name in ipairs({"BlzGetOriginFrame", "BlzFrameSetSize", "BlzFrameSetAbsPoint",
                    "BlzFrameSetAllPoints", "BlzFrameSetTextAlignment",
                    "BlzFrameSetTexture", "BlzFrameSetTextColor", "BlzConvertColor"}) do
                _G[name] = function() end
            end
        """)
        self.lua.execute(MODULE.read_text("utf-8"))

    def scoreboard(self):
        self.lua.execute("CF131_ShowStats()")
        rows = {}
        for frame in self.lua.globals().frames.values():
            if frame.text and frame.parent.visible:
                plain = re.sub(r"\|c[\da-fA-F]{8}|\|r", "", frame.text)
                rows.setdefault(round(frame.y, 6), []).append((frame.x, plain))
        return [[text for _, text in sorted(row)] for _, row in sorted(rows.items(), reverse=True)]

    def test_rounds_follow_players_across_sides_and_count_only_earned_gold(self):
        self.lua.execute("""
            begin(1)
            balance[0], V6[0], U6[0] = 100, 800, 150
            Q6[0], O6[0], N6[0], L6[0] = 15, 21, 3, 1
            M5[0], L5[0], M5[7], L5[7] = nil, true, true, nil
            CF131_StatsBegin(1)
            CF131_StatsEnd(1, 0)
            CF131_StatsEnd(1, 1)
            begin(2)
            balance[0], Q6[0], O6[0], N6[0] = 825, 5, 6, 2
            CF131_StatsEnd(1, 0)
            CF131_StatsEnd(2, 1)
            begin(3)
            Q6[7] = 4
            CF131_StatsEnd(3, nil)
        """)
        stats = self.lua.globals().CF131_Stats
        self.assertEqual(set(stats.keys()), {0, 2, 7, 11})
        self.assertEqual((stats[0].rounds, stats[0].wins, stats[0].kills, stats[0].gold,
                          stats[0].trained, stats[0].buildings), (3, 2, 20, 375, 27, 6))
        self.assertEqual((stats[2].wins, stats[7].wins, stats[11].wins), (1, 0, 1))
        self.assertEqual((stats[7].rounds, stats[7].kills, stats[7].gold), (3, 4, 0))

    def test_exit_preserves_earned_totals_without_giving_allies_extra_farm(self):
        self.lua.execute("""
            begin(1)
            balance[2], Q6[2] = 950, 6
            M5[2] = nil
            CF131_StatsLeave(2, M5, 950)
            balance[0], Q6[2], V6[2], U6[2] = 1800, -1, -1, -1
            CF131_StatsEnd(1, 0)
            begin(2)
            CF131_StatsEnd(2, 0)
        """)
        stats = self.lua.globals().CF131_Stats
        self.assertEqual((stats[2].rounds, stats[2].wins, stats[2].kills, stats[2].gold), (1, 0, 6, 200))
        self.assertEqual((stats[0].rounds, stats[0].wins, stats[0].gold), (2, 2, 100))

    def test_final_table_ranks_tied_winners_and_keeps_bot_name_after_cleanup(self):
        self.lua.execute("""
            begin(1)
            Q6[7], balance[7] = 18, 2110
            CF131_StatsEnd(1, 1)
            names[7] = "Компьютер"
            CF131_ShowStats()
        """)
        table = self.scoreboard()
        self.assertRegex(table[1][0], r"Запад\s+0\s*:\s*1\s+Восток")
        self.assertEqual([row for row in table if row[0].isdigit()], [
            ["1", "Ogre (ИИ)", "1", "1", "18", "1360", "0", "0"],
            ["1", "Luna", "1", "1", "0", "0", "0", "0"],
            ["3", "Фёдор", "0", "1", "0", "0", "0", "0"],
            ["3", "Max", "0", "1", "0", "0", "0", "0"],
        ])

    def test_unfinished_construction_and_forfeit_do_not_erase_earnings_or_the_last_win(self):
        self.lua.execute("""
            begin(1)
            balance[0], Aob[45] = 600, 250
            local job = {unit=45, roundId=1}
            NewPerks_BuildCancelByUnit[45] = job
            NewPerks_BuildCancelByPid[0] = {job, {unit=46, roundId=1}, {roundId=1}}
            CF131_StatsEnd(1, 0)
            CF131_StatsEnd(1, nil)
        """)
        self.assertEqual(self.lua.globals().CF131_Stats[0].gold, 100)
        self.assertRegex(self.scoreboard()[1][0], r"Запад\s+1\s*:\s*0\s+Восток")

    def test_shared_extra_builder_contributes_without_a_duplicate_win_or_row(self):
        self.lua.execute("""
            Cdb[0] = {[2]=true}
            begin(1)
            balance[2], Q6[2], Q6[0] = 870, 5, 6
            CF131_StatsEnd(1, 0)
        """)
        stats = self.lua.globals().CF131_Stats
        self.assertEqual(set(stats.keys()), {0, 7, 11})
        self.assertEqual((stats[0].rounds, stats[0].wins, stats[0].kills, stats[0].gold), (1, 1, 11, 120))

    def test_six_a_side_series_shows_every_player_and_the_series_score(self):
        self.lua.execute("""
            for pid = 0, 11 do
                M5[pid], L5[pid], names[pid] = pid < 6, pid >= 6, "Игрок " .. (pid + 1)
            end
            for id = 1, 5 do
                begin(id)
                CF131_StatsEnd(id, id % 2)
            end
        """)
        table = self.scoreboard()
        self.assertRegex(table[1][0], r"Запад\s+2\s*:\s*3\s+Восток")
        players = [row for row in table if row[0].isdigit()]
        self.assertEqual(len(players), 12)
        self.assertEqual(players[0][:4], ["1", "Игрок 7", "3", "5"])
        self.assertEqual(players[-1][:4], ["7", "Игрок 6", "2", "5"])
