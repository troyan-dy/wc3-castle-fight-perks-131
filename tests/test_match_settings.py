"""Exercise warmup through the frame events used by the 1.31 client."""
from pathlib import Path
import unittest


PANEL = Path(__file__).resolve().parents[1] / "data" / "match_settings.lua"


class MatchSettingsTests(unittest.TestCase):
    def setUp(self):
        from lupa.lua53 import LuaRuntime

        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute("""
            Bcb, Acb, wcb, mnb = 250, 125, 7, 3
            NewPerks_BestOfN, NewPerks_RoundLimitMinutes = 3, 29
            function NewPerks_ApplyRoundLimit() knb = NewPerks_RoundLimitMinutes end
            function Player(id) return id end
            function GetLocalPlayer() return viewer or 0 end
            function GetTriggerPlayer() return sender end
            function BlzGetTriggerFrame() return clicked end
            function GetHandleId(frame) return frame end
            function CreateTrigger() return {} end
            function TriggerAddAction(trigger, action) trigger.action = action end
            function BlzTriggerRegisterFrameEvent(trigger, frame) frame.trigger = trigger end
            function BlzCreateFrameByType(_, name, parent) return {parent=parent} end
            BlzCreateFrame = BlzCreateFrameByType
            function BlzFrameSetVisible(frame, value) frame.visible = value end
            function BlzFrameSetEnable(frame, value) frame.enabled = value end
            for _, name in ipairs({"BlzGetOriginFrame", "BlzFrameSetSize", "BlzFrameSetAbsPoint",
                    "BlzFrameSetPoint", "BlzFrameSetAllPoints", "BlzFrameSetTextAlignment",
                    "BlzFrameSetText", "BlzFrameSetTexture", "BlzFrameSetVertexColor", "BlzConvertColor"}) do
                _G[name] = function() end
            end
            function click(key, player)
                sender, clicked = player or 0, CF131_Buttons[key]
                clicked.trigger.action()
            end
        """)
        self.lua.execute(PANEL.read_text("utf-8"))
        self.lua.execute("CF131_ShowSettings()")

    def test_only_red_can_change_settings_before_the_vote(self):
        self.lua.execute("click('custom', 6); click('gold+')")
        self.assertEqual(self.lua.globals().Bcb, 250)
        self.lua.execute("click('custom'); click('gold+', 6); click('crystals-'); click('crystals-')")
        self.assertEqual(self.lua.execute("return Bcb, CF131_Crystals"), (250, 0))
        self.lua.execute("click('gold+'); CF131_HideSettings(); click('default'); CF131_ShowSettings()")
        self.assertEqual(self.lua.execute("return Bcb, CF131_Crystals, CF131_Buttons.custom.parent.visible"),
                         (350, 0, False))

    def test_only_red_sees_the_panel_but_everyone_receives_the_rules(self):
        for viewer in range(12):
            with self.subTest(viewer=viewer):
                self.lua.globals().viewer = viewer
                self.lua.execute("CF131_ShowSettings(); click('default'); click('custom'); click('gold+')")
                self.assertEqual(self.lua.execute("return CF131_Buttons.custom.parent.visible, Bcb"),
                                 (viewer == 0, 350))

    def test_default_restores_resources_and_preserves_chat_rules(self):
        self.lua.execute("""
            NewPerks_BestOfN, NewPerks_BestOfNLocked = 1, true
            NewPerks_RoundLimitMinutes, NewPerks_RoundLimitManual = 25, true
            CF131_RefreshSettings()
            click("custom")
            for _, key in ipairs({"gold+", "lumber-", "crystals+", "income+", "tax+", "wins+", "minutes+"}) do
                click(key)
            end
        """)
        state = "return Bcb, Acb, CF131_Crystals, wcb, mnb, NewPerks_BestOfN, knb"
        self.assertEqual(self.lua.execute(state), (350, 0, 2, 8, 2, 1, 26))
        self.lua.execute("click('default')")
        self.assertEqual(self.lua.execute(state), (250, 125, 1, 7, 3, 1, 25))

    def test_income_and_crystals_stop_at_the_last_preset(self):
        self.lua.execute("""
            click("custom")
            for i = 1, 20 do click("income+"); click("crystals+") end
        """)
        self.assertEqual(self.lua.execute("return wcb, CF131_Crystals"), (60, 10))
        self.lua.execute('for i = 1, 20 do click("income-"); click("crystals-") end')
        self.assertEqual(self.lua.execute("return wcb, CF131_Crystals"), (1, 0))

    def test_shuffle_is_opt_in_and_locks_at_ready(self):
        shuffle = "return CF131_Shuffle"
        self.assertEqual(self.lua.execute(shuffle), 1)
        self.lua.execute("click('shuffle+'); click('custom'); click('shuffle+', 6)")
        self.assertEqual(self.lua.execute(shuffle), 1)
        self.lua.execute("click('shuffle+')")
        self.assertEqual(self.lua.execute(shuffle), 2)
        self.lua.execute("click('default')")
        self.assertEqual(self.lua.execute(shuffle), 1)
        self.lua.execute("click('custom'); click('shuffle+'); CF131_HideSettings(); click('shuffle-')")
        self.assertEqual(self.lua.execute(shuffle), 2)
