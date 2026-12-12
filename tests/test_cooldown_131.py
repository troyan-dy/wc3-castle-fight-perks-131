import sys
import unittest
from pathlib import Path

from lupa.lua53 import LuaRuntime

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from lua_compat import patch_war3map_lua


NATIVES = """
now, timers = 0, {}
local nextID = 0
function CreateTimer()
    nextID = nextID + 1
    return {id = nextID}
end
function GetHandleId(t) return t.id end
function TimerStart(t, duration, _, callback)
    timers[t] = callback
    t.deadline = now + duration
end
function TimerGetRemaining(t) return t.deadline - now end
function DestroyTimer(t) timers[t] = nil end
function advance(seconds)
    now = now + seconds
    for t, callback in pairs(timers) do
        if t.deadline <= now then callback() end
    end
end
function GetUnitTypeId(u) return u.typeId end
function BlzGetUnitAbility(u, id) return u[id] end
function BlzUnitDisableAbility(u, id, flag)
    local a = u[id]
    a.locks = a.locks + (flag and 1 or -1)
    assert(a.locks >= 0)
end
function BlzGetUnitAbilityCooldownRemaining(u, id) return math.max(0, u[id].ready - now) end
function BlzEndUnitAbilityCooldown(u, id) u[id].ready = 0 end
function UnitResetCooldown(u) u.spell.ready = 0 end
function canCast(u) return u.spell.locks == 0 and u.spell.ready <= now end
function caster() return {typeId = 1, spell = {ready = 0, locks = 0}} end
u, other = caster(), caster()
"""

MAP = """--[==[
]==]
--W3P
function NewPerks_OnRoundStart(roundId)
    if NewPerks_RoundResetId == roundId then return false end
    NewPerks_RoundResetId = roundId
end
"""


class CooldownTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime()
        self.lua.execute(NATIVES)
        self.lua.execute(patch_war3map_lua(MAP, {}))

    def test_shared_cooldown_can_be_extended_and_refunded(self):
        self.lua.execute("""
            BlzStartUnitAbilityCooldown(u, "spell", 2.5)
            assert(not canCast(u) and canCast(other))
            advance(1)
            assert(BlzGetUnitAbilityCooldownRemaining(u, "spell") == 1.5)
            BlzStartUnitAbilityCooldown(u, "spell", 5)
            advance(2)
            assert(not canCast(u) and BlzGetUnitAbilityCooldownRemaining(u, "spell") == 3)
            BlzEndUnitAbilityCooldown(u, "spell")
            assert(canCast(u) and BlzGetUnitAbilityCooldownRemaining(u, "spell") == 0)
            advance(4)
            assert(canCast(u))
        """)

    def test_native_cooldown_and_silence_survive_timer_expiry(self):
        self.lua.execute("""
            u.spell.ready = 4
            BlzStartUnitAbilityCooldown(u, "spell", 2)
            assert(BlzGetUnitAbilityCooldownRemaining(u, "spell") == 4)
            advance(3)
            assert(not canCast(u))
            advance(1)
            assert(canCast(u))
            BlzStartUnitAbilityCooldown(u, "spell", 10)
            BlzUnitDisableAbility(u, "spell", true, false)
            advance(11)
            assert(not canCast(u))
            BlzUnitDisableAbility(u, "spell", false, false)
            assert(canCast(u))
        """)

    def test_new_ability_instance_is_independent_of_old_timer(self):
        self.lua.execute("""
            BlzStartUnitAbilityCooldown(u, "spell", 5)
            u.spell = caster().spell
            assert(BlzGetUnitAbilityCooldownRemaining(u, "spell") == 0)
            BlzStartUnitAbilityCooldown(u, "spell", 8)
            advance(5)
            assert(not canCast(u))
            advance(3)
            assert(canCast(u))
        """)

    def test_reset_clears_only_the_requested_cooldowns(self):
        self.lua.execute("""
            NewPerks_OnRoundStart(1)
            BlzStartUnitAbilityCooldown(u, "spell", 5)
            BlzStartUnitAbilityCooldown(other, "spell", 7)
            UnitResetCooldown(u)
            NewPerks_OnRoundStart(1)
            assert(canCast(u) and not canCast(other))
            BlzStartUnitAbilityCooldown(u, "spell", 3)
            NewPerks_OnRoundStart(2)
            assert(canCast(u) and canCast(other))
            advance(8)
        """)

    def test_silence_ends_before_rescue_cooldown(self):
        self.lua.execute("""
            BlzUnitDisableAbility(u, "spell", true, false)
            BlzStartUnitAbilityCooldown(u, "spell", 180)
            advance(12)
            BlzUnitDisableAbility(u, "spell", false, false)
            BlzStartUnitAbilityCooldown(u, "spell", 168)
            assert(not canCast(u) and BlzGetUnitAbilityCooldownRemaining(u, "spell") == 168)
            advance(168)
            assert(canCast(u))
        """)
