do
    CF131_Crystals = 1
    CF131_Shuffle = 1
    CF131_Buttons = {}
    local minutes = {
        key = "minutes", label = "Раунд, мин", field = "NewPerks_RoundLimitMinutes",
        default = 29, values = {25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35},
    }
    local rows = {
        {key = "gold", label = "Золото", field = "Bcb", default = 250,
            values = {250, 350, 500, 750, 1000, 1500, 2000, 3000, 5000}},
        {key = "lumber", label = "Дерево", field = "Acb", default = 125,
            values = {0, 125, 250, 500, 750, 1000, 1500, 2000, 3000, 5000}},
        {key = "crystals", label = "Кристаллы", field = "CF131_Crystals", default = 1,
            values = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10}},
        {key = "income", label = "Доход раз в", field = "wcb", default = 7, unit = " с",
            values = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 15, 20, 30, 45, 60}},
        {key = "tax", label = "Налоги", field = "mnb", default = 3,
            values = {1, 3, 2}, names = {"Нет", "Выс.", "Сред."}},
        {key = "wins", label = "Нужно побед", field = "NewPerks_BestOfN", default = 3,
            values = {1, 2, 3, 4, 5, 6}},
        minutes,
        {key = "shuffle", label = "Шафл команд", field = "CF131_Shuffle", default = 1,
            values = {1, 2}, names = {"Нет", "Да"}},
    }
    local root, hint
    local mode = "default"

    local function editable(row)
        return row.key ~= "wins" or not NewPerks_BestOfNLocked
    end

    function CF131_RefreshSettings()
        if NewPerks_RoundLimitManual then minutes.default = NewPerks_RoundLimitMinutes end
        if not root or mode == "locked" then return end
        local red = GetLocalPlayer() == Player(0)
        for _, key in ipairs({"default", "custom"}) do
            local label = key == "default" and "Дефолт" or "Кастом"
            BlzFrameSetText(CF131_Buttons[key], mode == key and "|cff80ff80" .. label .. "|r" or label)
            BlzFrameSetEnable(CF131_Buttons[key], red)
        end
        for _, row in ipairs(rows) do
            local value = _G[row.field]
            local show = mode == "custom" and editable(row)
            local label = row.names and row.names[value] or value
            BlzFrameSetText(row.text, "|cffffcc00" .. label .. (row.unit or "") .. "|r")
            BlzFrameSetVisible(row.minus, show)
            BlzFrameSetVisible(row.plus, show)
            BlzFrameSetEnable(row.minus, red and value ~= row.values[1])
            BlzFrameSetEnable(row.plus, red and value ~= row.values[#row.values])
        end
        BlzFrameSetText(hint, NewPerks_BestOfNLocked and "Серия задана через -rr" or "Выбирает красный игрок")
    end

    local function step(row, delta)
        if mode ~= "custom" or not editable(row) then return end
        for i, value in ipairs(row.values) do
            if value == _G[row.field] and row.values[i + delta] then
                _G[row.field] = row.values[i + delta]
                if row == minutes then
                    NewPerks_RoundLimitManual = false
                    NewPerks_ApplyRoundLimit()
                end
                return
            end
        end
    end

    local function createPanel()
        local ui = BlzGetOriginFrame(ORIGIN_FRAME_GAME_UI, 0)
        root = BlzCreateFrameByType("FRAME", "CF131Settings", ui, "", 0)
        BlzFrameSetSize(root, 0.180, 0.315)
        BlzFrameSetAbsPoint(root, FRAMEPOINT_TOPLEFT, 0.008, 0.488)
        local backing = BlzCreateFrameByType("BACKDROP", "CF131Backing", root, "", 0)
        BlzFrameSetPoint(backing, FRAMEPOINT_CENTER, root, FRAMEPOINT_CENTER, 0, 0)
        BlzFrameSetSize(backing, 0.174, 0.309)
        BlzFrameSetTexture(backing, "ReplaceableTextures\\TeamColor\\TeamColor01.blp", 0, true)
        BlzFrameSetVertexColor(backing, BlzConvertColor(255, 18, 24, 30))
        BlzFrameSetAllPoints(BlzCreateFrame("BoxedTextBackgroundTemplate", root, 0, 131), root)
        local function text(name, label, x, y, width, align)
            local frame = BlzCreateFrameByType("TEXT", "CF131" .. name, root, "", 0)
            BlzFrameSetSize(frame, width, 0.019)
            BlzFrameSetPoint(frame, FRAMEPOINT_LEFT, root, FRAMEPOINT_TOPLEFT, x, -y)
            BlzFrameSetTextAlignment(frame, TEXT_JUSTIFY_CENTER, align or TEXT_JUSTIFY_CENTER)
            BlzFrameSetText(frame, label)
            return frame
        end

        local click, actions = CreateTrigger(), {}
        local function button(key, label, x, y, width, action)
            local frame = BlzCreateFrameByType("GLUETEXTBUTTON", "CF131" .. key, root, "ScriptDialogButton", 0)
            BlzFrameSetSize(frame, width, 0.026)
            BlzFrameSetPoint(frame, FRAMEPOINT_LEFT, root, FRAMEPOINT_TOPLEFT, x, -y)
            BlzFrameSetText(frame, label)
            BlzTriggerRegisterFrameEvent(click, frame, FRAMEEVENT_CONTROL_CLICK)
            actions[GetHandleId(frame)] = action
            CF131_Buttons[key] = frame
            return frame
        end

        text("Title", "|cffffcc00Условия матча|r", 0.010, 0.022, 0.160)
        button("default", "Дефолт", 0.009, 0.050, 0.080, function()
            mode = "default"
            for _, row in ipairs(rows) do
                if editable(row) then _G[row.field] = row.default end
            end
            NewPerks_ApplyRoundLimit()
        end)
        button("custom", "Кастом", 0.091, 0.050, 0.080, function() mode = "custom" end)
        for i, row in ipairs(rows) do
            local y = 0.080 + (i - 1) * 0.0265
            text(row.key .. "Label", row.label, 0.012, y, 0.073, TEXT_JUSTIFY_LEFT)
            row.minus = button(row.key .. "-", "-", 0.086, y, 0.024, function() step(row, -1) end)
            row.text = text(row.key .. "Value", "", 0.110, y, 0.037)
            row.plus = button(row.key .. "+", "+", 0.147, y, 0.024, function() step(row, 1) end)
        end
        hint = text("Hint", "", 0.010, 0.292, 0.160)
        TriggerAddAction(click, function()
            if GetTriggerPlayer() ~= Player(0) or mode == "locked" or NewPerks_RoundLimitLocked then return end
            local frame = BlzGetTriggerFrame()
            BlzFrameSetEnable(frame, false)
            actions[GetHandleId(frame)]()
            emb = "" -- Invalidate the upstream -mode summary.
            CF131_RefreshSettings()
        end)
    end

    function CF131_ShowSettings()
        if mode == "locked" or NewPerks_RoundLimitLocked then return end
        if not root then createPanel() end
        CF131_RefreshSettings()
        BlzFrameSetVisible(root, true)
    end

    function CF131_HideSettings()
        mode = "locked"
        if root then BlzFrameSetVisible(root, false) end
        local applyTax = ({wz, yz})[mnb]
        if applyTax then applyTax() end
    end
end
