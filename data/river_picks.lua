do
    local picks, groups = {}, {}
    local tip, text, hovered, listeners
    local cameraX, cameraY, zoom

    function CF131_RiverBuilding(player, building)
        local pid = GetPlayerId(player)
        picks[pid] = picks[pid] or {}
        picks[pid][building.fGb.RDb + 1] = {
            typeId = building.qzb, icon = building.eGb, name = building.mzb, detail = building.wFb,
        }
    end

    function CF131_RiverPerk(player, perk)
        local pid = GetPlayerId(player)
        if perk and picks[pid] then
            picks[pid][0] = {icon = perk.vGb, name = perk.uGb, detail = perk.wGb}
        end
    end

    local function layIcon(item, x, y, scale)
        local basename = item.icon:match("([^\\/]+)%.[^%.]+$")
        item.x, item.y, item.w, item.h = x, y, 28 * scale, 34 * scale
        item.effect = AddSpecialEffect("River\\" .. basename .. ".mdx", x, y)
        BlzSetSpecialEffectScale(item.effect, scale)
        BlzSetSpecialEffectAlpha(item.effect, 0)
    end

    local function place(group, pid, n, columns, rows)
        local scale = rows == 2 and 0.82 or (columns == 3 and 1 or 1.25)
        local x = (n % columns + 0.5) * 900 / columns - (group.force == M5 and 900 or 0)
        local y = -1780 + 40 * scale + (rows == 1 and 0 or 150 - (n // columns) * 300)
        local tag = CreateTextTag()
        local color = NewPerks_BanPlayerColors[GetHandleId(GetPlayerColor(Player(pid))) + 1] or {255,255,255}
        local function tint(v) return 100 + math.floor(v * 155 / 255) end
        SetTextTagVisibility(tag, false)
        SetTextTagPermanent(tag, true)
        SetTextTagText(tag, GetPlayerName(Player(pid)), 0.017)
        SetTextTagColor(tag, tint(color[1]), tint(color[2]), tint(color[3]), 255)
        SetTextTagPos(tag, x - 44 * scale, y + 77 * scale, 16)
        group.tags[#group.tags+1] = tag
        for i = 0, 10 do
            local item = picks[pid][i]
            if item and (i == 0 or GetPlayerTechMaxAllowed(Player(pid), item.typeId) ~= 0) then
                if i == 0 then
                    layIcon(item, x - 96 * scale, y + 96 * scale, 1.25 * scale)
                else
                    local column, line = (i - 1) % 4, (i - 1) // 4
                    layIcon(item, x + (column - 1.5) * 64 * scale, y - line * 80 * scale, scale)
                end
                group.items[#group.items+1] = item
            end
        end
    end

    local function atPoint(x, y)
        if math.abs(x) > 1050 or y > -1400 or y < -2130 then return end
        for _, group in ipairs(groups) do
            if group.shown then
                for _, item in ipairs(group.items) do
                    if math.abs(x-item.x) <= item.w and math.abs(y-item.y) <= item.h then
                        return item
                    end
                end
            end
        end
    end

    local function show(item)
        if item == hovered then return end
        hovered = item
        if not item then
            BlzFrameSetVisible(tip, false)
            return
        end
        cameraX, cameraY = GetCameraTargetPositionX(), GetCameraTargetPositionY()
        zoom = GetCameraField(CAMERA_FIELD_TARGET_DISTANCE)
        local right = item.typeId ~= nil or item.x <= cameraX
        BlzFrameClearAllPoints(tip)
        BlzFrameSetAbsPoint(tip, right and FRAMEPOINT_BOTTOMRIGHT or FRAMEPOINT_BOTTOMLEFT,
            right and 0.793 or 0.007, 0.158)
        BlzFrameSetText(text, "|cffffcc00" .. item.name .. "|r|n|n" .. item.detail)
        BlzFrameSetSize(tip, 0.253, BlzFrameGetHeight(text) + 0.024)
        BlzFrameSetVisible(tip, true)
    end

    function CF131_RiverHover(x, y)
        show(atPoint(x, y))
    end

    local function install()
        local ui = BlzGetOriginFrame(ORIGIN_FRAME_GAME_UI, 0)
        tip = BlzCreateFrame("BoxedTextBackgroundTemplate", ui, 0, 133)
        text = BlzCreateFrameByType("TEXT", "CF131RiverHint", tip, "", 0)
        BlzFrameSetSize(text, 0.229, 0)
        BlzFrameSetPoint(text, FRAMEPOINT_TOPLEFT, tip, FRAMEPOINT_TOPLEFT, 0.012, -0.011)
        BlzFrameSetTextAlignment(text, TEXT_JUSTIFY_TOP, TEXT_JUSTIFY_LEFT)
        BlzFrameSetVisible(tip, false)
        listeners = CreateTrigger()
        for pid = 0, 11 do
            local p = Player(pid)
            if GetPlayerController(p) == MAP_CONTROL_USER and GetPlayerSlotState(p) == PLAYER_SLOT_STATE_PLAYING then
                TriggerRegisterPlayerEvent(listeners, p, EVENT_PLAYER_MOUSE_MOVE)
            end
        end
        TriggerAddAction(listeners, function()
            if GetTriggerPlayer() == GetLocalPlayer() then
                CF131_RiverHover(BlzGetTriggerPlayerMouseX(), BlzGetTriggerPlayerMouseY())
            end
        end)
    end

    local function createGroup(force)
        local ids = {}
        for pid = 0, 11 do
            if picks[pid] and IsPlayerInForce(Player(pid), force) then ids[#ids+1] = pid end
        end
        local group = {force = force, items = {}, tags = {}, shown = false}
        local rows = #ids > 3 and 2 or 1
        local columns = math.ceil(#ids / rows)
        for i, pid in ipairs(ids) do place(group, pid, i-1, columns, rows) end
        return group
    end

    function CF131_RiverTick()
        if f7 == 0 and h7 == 2 then
            if not listeners then install() end
            groups = {createGroup(M5), createGroup(L5)}
        end
        for _, group in ipairs(groups) do
            local visible = IsPlayerInForce(GetLocalPlayer(), group.force)
                or ((f7 * 60 + h7 + 1 >= amb * 60) and not NewPerks_BlackLedgerTeamHas(group.force))
            if visible ~= group.shown then
                group.shown = visible
                for _, tag in ipairs(group.tags) do SetTextTagVisibility(tag, visible) end
                for _, item in ipairs(group.items) do
                    BlzSetSpecialEffectAlpha(item.effect, visible and 255 or 0)
                    if not visible and item == hovered then show(nil) end
                end
            end
        end
        if hovered and (cameraX ~= GetCameraTargetPositionX() or cameraY ~= GetCameraTargetPositionY()
            or zoom ~= GetCameraField(CAMERA_FIELD_TARGET_DISTANCE)) then show(nil) end
    end

    function CF131_RiverReset()
        show(nil)
        for _, group in ipairs(groups) do
            for _, tag in ipairs(group.tags) do DestroyTextTag(tag) end
            for _, item in ipairs(group.items) do
                BlzSetSpecialEffectAlpha(item.effect, 0)
                DestroyEffect(item.effect)
            end
        end
        picks, groups = {}, {}
    end
end
