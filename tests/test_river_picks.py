"""Check map-space draft icons, reveal timing and local tooltips."""
from pathlib import Path
import unittest

from lupa.lua53 import LuaRuntime


MODULE = Path(__file__).resolve().parents[1] / "data" / "river_picks.lua"


class RiverPicksTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(r"""
            M5,L5 = {[0]=true}, {[8]=true}
            viewer, f7, h7, amb = 0,0,2,2
            NewPerks_BanPlayerColors = {{255,3,3},[9]={149,150,151}}
            effects, tags, camera = {}, {}, 0
            function Player(id) return id end
            GetPlayerId, GetPlayerColor, GetHandleId = Player, Player, Player
            function GetPlayerName(p) return 'Player ' .. p end
            function GetPlayerTechMaxAllowed(p, id) return p==0 and id==blocked and 0 or -1 end
            function IsPlayerInForce(p,team) return team[p]==true end
            function GetLocalPlayer() return viewer end
            function GetTriggerPlayer() return sender end
            function NewPerks_BlackLedgerTeamHas(team) return team==concealed end
            function AddSpecialEffect(path,x,y)
                local fx={path=path,x=x,y=y}
                effects[#effects+1]=fx
                return fx
            end
            function BlzSetSpecialEffectScale(fx,scale) fx.scale=scale end
            function BlzSetSpecialEffectAlpha(fx,alpha) fx.alpha=alpha end
            function DestroyEffect(fx) fx.dead=true end
            function CreateTextTag()
                local t={}
                tags[#tags+1]=t
                return t
            end
            function DestroyTextTag(t) t.dead=true end
            function SetTextTagText(t,value) t.name=value end
            function SetTextTagVisibility(t,v) t.visible=v end
            function BlzCreateFrame() tip={}; return tip end
            function BlzCreateFrameByType(kind,name,parent)
                assert(kind=="TEXT" and parent==tip)
                return parent
            end
            function BlzFrameSetVisible(f,v) f.visible=v end
            FRAMEPOINT_BOTTOMRIGHT, FRAMEPOINT_BOTTOMLEFT = 8, 6
            function BlzFrameSetAbsPoint(f,anchor,x,y) f.anchor,f.x,f.y=anchor,x,y end
            function BlzFrameSetText(f,value) f.text=value end
            function BlzFrameGetHeight() return 0.06 end
            function BlzGetTriggerPlayerMouseX() return mx end
            function BlzGetTriggerPlayerMouseY() return my end
            function TriggerAddAction(trigger,fn) moved=fn end
            function hover(fx,player)
                sender,mx,my = player or viewer,fx.x,fx.y
                moved()
                if tip.visible then return tip.text end
            end
            function GetCameraTargetPositionX() return camera end
            for _, name in ipairs({'BlzGetOriginFrame','BlzFrameSetSize','BlzFrameClearAllPoints',
                'BlzFrameSetPoint','BlzFrameSetTextAlignment','CreateTrigger','GetPlayerController',
                'GetPlayerSlotState','TriggerRegisterPlayerEvent','SetTextTagColor','SetTextTagPermanent',
                'SetTextTagPos','GetCameraTargetPositionY','GetCameraField'}) do _G[name]=function() end end
            function add(pid)
                for i=9,0,-1 do
                    CF131_RiverBuilding(pid,{qzb=100+i,fGb={RDb=i},eGb="folder\\building"..i..".blp",
                        mzb="Башня "..i,wFb="Атакует воздушные цели"})
                end
                CF131_RiverPerk(pid,{vGb="folder\\perk.blp",uGb="Щит",wGb="Даёт броню"})
            end
            function tick(minutes,seconds)
                f7,h7=minutes,seconds
                CF131_RiverTick()
            end
        """)
        self.lua.execute(MODULE.read_text("utf-8"))
        self.lua.execute("add(0);add(8);tick(0,2)")

    def test_hover_every_ground_icon_in_draft_order(self):
        g = self.lua.globals()
        for i in range(11):
            fx = g.effects[i + 1]
            self.assertLess(fx.y, -1400)
            self.assertLess(fx.x, 0)
            self.assertEqual(fx.path, f"River\\building{i-1}.mdx" if i else "River\\perk.mdx")
            text = g.hover(fx)
            self.assertIn(f"Башня {i-1}" if i else "Щит", text)
            self.assertIn("Атакует воздушные цели" if i else "Даёт броню", text)
        self.assertIsNone(self.lua.execute("return hover({x=0,y=0})"))

    def test_building_hint_stays_on_the_right_on_both_sides_of_the_camera(self):
        self.lua.execute("tick(1,59)")
        g = self.lua.globals()
        for camera in (-800, 0, 800):
            g.camera = camera
            for slot in (2, 11, 13, 22):
                with self.subTest(camera=camera, slot=slot):
                    self.assertIn("Башня", g.hover(g.effects[slot]))
                    self.assertEqual(g.tip.anchor, g.FRAMEPOINT_BOTTOMRIGHT)
                    self.assertAlmostEqual(g.tip.x, 0.793)
                    self.assertAlmostEqual(g.tip.y, 0.158)

    def test_buildings_match_the_build_menu_and_leave_non_building_slots_empty(self):
        g = self.lua.globals()
        for start in (1, 12):
            perk = g.effects[start]
            grid = {}
            for index in range(1, 11):
                icon = g.effects[start + index]
                self.assertLess(icon.y, perk.y)
                grid.setdefault(icon.y, {})[icon.x] = index
            xs = sorted({x for line in grid.values() for x in line})
            self.assertEqual([[grid[y].get(x) for x in xs] for y in sorted(grid, reverse=True)],
                             [[1, 2, 3, 4], [5, 6, 7, 8], [9, 10, None, None]])

    def test_towerless_leaves_a_hole_without_shifting_the_legendary(self):
        self.lua.execute("""
            local tower,legend = effects[10],effects[11]
            CF131_RiverReset()
            effects,blocked={},108
            add(0);add(8)
            tick(0,2)
            assert(#effects==21 and not hover(tower))
            assert(hover(legend):find("Башня 9",1,true))
        """)

    def test_hidden_enemy_uses_no_tooltip_until_revealed(self):
        self.lua.execute("""
            local enemy=effects[12]
            tick(1,58)
            assert(enemy.alpha==0 and not tags[2].visible and not hover(enemy))
            tick(1,59)
            assert(enemy.alpha==255 and tags[2].visible and hover(enemy))
            concealed=L5
            tick(2,0)
            assert(not tip.visible and enemy.alpha==0 and not hover(enemy))
        """)

    def test_camera_and_remote_mouse_cannot_move_the_icons_or_leave_a_stale_hint(self):
        self.lua.execute("""
            local fx=effects[2]
            local x,y=fx.x,fx.y
            assert(hover(fx))
            hover(effects[12],8)
            assert(tip.visible)
            camera=450
            tick(0,3)
            assert(not tip.visible and fx.x==x and fx.y==y)
        """)

    def test_reset_and_shuffle_use_the_new_side(self):
        self.lua.execute("""
            hover(effects[2])
            CF131_RiverReset()
            assert(not tip.visible)
            for _,fx in ipairs(effects) do assert(fx.dead and fx.alpha==0) end
            for _,tag in ipairs(tags) do assert(tag.dead) end
            M5,L5=L5,M5
            add(0);add(8)
            tick(0,2)
            assert(not tags[3].visible and tags[4].visible and tags[4].name=="Player 0")
            assert(effects[34].x>0 and hover(effects[34]))
        """)

    def test_all_twelve_players_fit_between_the_trees_without_overlapping_icons(self):
        self.lua.execute("""
            CF131_RiverReset()
            effects,tags,M5,L5,amb={},{},{},{},0
            for id=0,11 do
                M5[id],L5[id]=id<6,id>=6
                add(id)
            end
            tick(0,2)
            assert(#effects==132 and #tags==12)
            for i,a in ipairs(effects) do
                assert(math.abs(a.x)+28*a.scale < 900)
                assert(a.y+34*a.scale < -1400 and a.y-34*a.scale > -2100)
                assert(hover(a))
                for j=1,i-1 do
                    local b=effects[j]
                    local sum=a.scale+b.scale
                    assert(math.abs(a.x-b.x)>=28*sum or math.abs(a.y-b.y)>=34*sum)
                end
            end
        """)
