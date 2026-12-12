local __cf131_setRange
do
    local forms = {
        -- RANGE_FORMS
    }
    local original, reach, slots = {}, {}, {}
    for kind, choices in pairs(forms) do
        for key, value in pairs(choices) do
            if type(value) == "table" then
                for _, form in ipairs(value) do original[form] = kind end
            else
                original[value], reach[value] = kind, key
            end
        end
    end

    local getType, getReal = GetUnitTypeId, BlzGetUnitWeaponRealField
    function GetUnitTypeId(u)
        local id = getType(u)
        return original[id] or id
    end
    function BlzGetUnitWeaponRealField(u, field, slot)
        if field == UNIT_WEAPON_RF_ATTACK_RANGE and u and (slot == 0 or slot == 1) then
            local id = getType(u)
            if original[id] then
                local mask = __CF131_UAEN[original[id]] or 0
                if mask & (1 << slot) == 0 then return 0 end
                local used = slots[GetOwningPlayer(u)]
                local active = used and used[id]
                if reach[id] then return reach[id] end
                if active then return active.distance end
            end
        end
        return getReal(u, field, slot)
    end

    local function sniperForm(u, choices, distance)
        local owner = GetOwningPlayer(u)
        local used = slots[owner]
        if not used then used = {}; slots[owner] = used end
        local bonus = distance - math.max(getReal(u,UNIT_WEAPON_RF_ATTACK_RANGE,0),
            getReal(u,UNIT_WEAPON_RF_ATTACK_RANGE,1))
        local step = GetUnitAbilityLevel(u, FourCC('A510')) > 0 and 100 or 20
        local pool = choices["step" .. step]
        if not pool or bonus <= 0 or bonus % step ~= 0 or bonus > 70 * step then return nil end
        local free
        for _, form in ipairs(pool) do
            local rec = used[form]
            if rec then
                for unit in pairs(rec.units) do
                    if getType(unit) ~= form or GetOwningPlayer(unit) ~= owner or not UnitAlive(unit) then rec.units[unit] = nil end
                end
                if rec.distance == distance then rec.units[u] = true; return form end
            end
            if not free and (not rec or not next(rec.units)) then free = form end
        end
        if not free then return nil end
        local upgrade = free - FourCC('v000') + FourCC('J000')
        local levels = bonus // step
        local old = GetPlayerTechCount(owner,upgrade,true)
        if old > levels then BlzDecPlayerTechResearched(owner,upgrade,old-levels)
        elseif old < levels then SetPlayerTechResearched(owner,upgrade,levels) end
        if GetPlayerTechCount(owner,upgrade,true) ~= levels then return nil end
        used[free] = {distance=distance,units={[u]=true}}
        return free
    end

    function __cf131_setRange(u, distance, sniper)
        local kind = GetUnitTypeId(u)
        local choices = forms[kind]
        if not choices then return false end
        distance = math.floor(distance + 0.5)
        local form = sniper and sniperForm(u,choices,distance) or choices[distance]
        if not form then return false end
        if getType(u) == form then return true end
        local ability = form - FourCC('v000') + FourCC('Q000')
        local mask = __CF131_UAEN[kind] or 0
        local attacks = {}
        for w = 0,1 do
            if mask & (1 << w) ~= 0 then
                attacks[w] = {BlzGetUnitBaseDamage(u,w), BlzGetUnitDiceNumber(u,w),
                    BlzGetUnitDiceSides(u,w), BlzGetUnitAttackCooldown(u,w)}
            end
        end
        local maxHP, life = BlzGetUnitMaxHP(u), GetWidgetLife(u)
        local maxMana, mana = BlzGetUnitMaxMana(u), GetUnitState(u,UNIT_STATE_MANA)
        local current = getType(u)
        if current ~= kind then
            local back = current - FourCC('v000') + FourCC('K000')
            if not UnitAddAbility(u,back) then return false end
            UnitRemoveAbility(u,back)
        end
        if not UnitAddAbility(u,ability) then return false end
        UnitRemoveAbility(u,ability)
        if getType(u) ~= form then return false end
        for w = 0,1 do
            local attack = attacks[w]
            if attack then
                BlzSetUnitBaseDamage(u,attack[1],w)
                BlzSetUnitDiceNumber(u,attack[2],w)
                BlzSetUnitDiceSides(u,attack[3],w)
                BlzSetUnitAttackCooldown(u,attack[4],w)
            end
        end
        if BlzGetUnitMaxHP(u) ~= maxHP then BlzSetUnitMaxHP(u,maxHP) end
        if GetWidgetLife(u) ~= life then SetWidgetLife(u,life) end
        if BlzGetUnitMaxMana(u) ~= maxMana then BlzSetUnitMaxMana(u,maxMana) end
        if maxMana > 0 then SetUnitState(u,UNIT_STATE_MANA,mana) end
        return true
    end

    local transfer = SetUnitOwner
    function SetUnitOwner(u, player, changeColor)
        local owner = GetOwningPlayer(u)
        local rec = slots[owner] and slots[owner][getType(u)]
        transfer(u, player, changeColor)
        if rec and owner ~= GetOwningPlayer(u) then
            rec.units[u] = nil
            __cf131_setRange(u, rec.distance, true)
        end
    end
end
