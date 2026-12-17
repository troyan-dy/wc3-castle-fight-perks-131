do
    CF131_Stats = {}
    local roundId, roster, root
    local score = {[0] = 0, [1] = 0}

    local function controller(pid)
        if not Cdb[pid] then
            for id = 0, 11 do
                if Cdb[id] and IsPlayerInForce(Player(pid), Cdb[id]) then return id end
            end
        end
        return pid
    end

    function CF131_StatsBegin(id)
        if roundId and id <= roundId then return end
        roundId, roster = id, {}
        for pid = 0, 11 do
            local player = Player(pid)
            local side = NewPerks_PressureSide(player)
            if side ~= nil and Q6[pid] >= 0 then
                local owner = controller(pid)
                roster[pid] = {side = side, excluded = Bcb, owner = owner}
                CF131_Stats[owner] = CF131_Stats[owner] or {
                    pid = owner, name = GetPlayerName(Player(owner)), wins = 0, rounds = 0,
                    kills = 0, gold = 0, trained = 0, buildings = 0,
                }
            end
        end
    end

    local function record(pid, winner)
        local entry = roster[pid]
        local row = CF131_Stats[entry.owner]
        if entry.owner == pid then
            row.rounds = row.rounds + 1
            if entry.side == winner then row.wins = row.wins + 1 end
        end
        row.kills = row.kills + Q6[pid]
        row.trained = row.trained + O6[pid]
        row.buildings = row.buildings + N6[pid] + L6[pid]
        local spent = V6[pid] + U6[pid]
        for _, job in ipairs(NewPerks_BuildCancelByPid[pid] or {}) do
            if job.unit and job.roundId == roundId and NewPerks_BuildCancelByUnit[job.unit] == job then
                spent = spent + Aob[GetUnitPointValue(job.unit)]
            end
        end
        local balance = GetPlayerState(Player(pid), PLAYER_STATE_RESOURCE_GOLD)
        row.gold = row.gold + math.max(0, balance + spent - entry.excluded)
        roster[pid] = nil
    end

    function CF131_StatsLeave(pid, recipients, share)
        if not roster or not roster[pid] then return end
        record(pid, nil)
        for id, entry in pairs(roster) do
            if IsPlayerInForce(Player(id), recipients) then
                entry.excluded = entry.excluded + share
            end
        end
    end

    function CF131_StatsEnd(id, winner)
        if not roster or roundId ~= id then return end
        if winner ~= nil then score[winner] = score[winner] + 1 end
        for pid = 0, 11 do
            if roster[pid] then record(pid, winner) end
        end
        roster = nil
    end

    local width = 0.682
    local columns = {
        {"Место", 0.036, 0.052}, {"Игрок", 0.068, 0.146, TEXT_JUSTIFY_LEFT},
        {"Победы", 0.242, 0.056}, {"Раунды", 0.311, 0.066}, {"Убийства", 0.385, 0.078},
        {"Золото", 0.468, 0.082}, {"Бойцы", 0.553, 0.082}, {"Здания", 0.630, 0.065},
    }

    local function strip(name, texture, top, height)
        local panel = BlzCreateFrameByType("BACKDROP", "CF131Stats" .. name, root, "", 0)
        BlzFrameSetSize(panel, width, height)
        BlzFrameSetPoint(panel, FRAMEPOINT_TOPLEFT, root, FRAMEPOINT_TOPLEFT, 0, -top)
        BlzFrameSetTexture(panel, texture, 0, true)
    end

    local function text(name, value, x, y, w, align, scale)
        local frame = BlzCreateFrameByType("TEXT", "CF131Stats" .. name, root, "", 0)
        scale = scale or 1
        BlzFrameSetScale(frame, scale)
        BlzFrameSetSize(frame, w / scale, 0.017)
        local anchor = align == TEXT_JUSTIFY_LEFT and FRAMEPOINT_LEFT or FRAMEPOINT_CENTER
        BlzFrameSetPoint(frame, anchor, root, FRAMEPOINT_TOPLEFT, x / scale, -y / scale)
        BlzFrameSetTextAlignment(frame, TEXT_JUSTIFY_CENTER, align or TEXT_JUSTIFY_CENTER)
        BlzFrameSetText(frame, value)
        return frame
    end

    local function header()
        strip("Header", "CFResultsTop.tga", 0, 0.090)
        text("Title", "|cffffdf91Итоги матча|r", 0.075, 0.026, 0.195, TEXT_JUSTIFY_LEFT, 1.68)
        local mode = CF131_Shuffle == 2 and "Шафл команд" or "Постоянные команды"
        text("Mode", "|cffd6c6a4" .. mode .. "|r", 0.075, 0.050, 0.185, TEXT_JUSTIFY_LEFT, 0.94)
        text("Score", string.format("|cffff9781Запад|r   |cffffe5a5%d  :  %d|r   |cff97e0a7Восток|r",
            score[0], score[1]), 0.515, 0.033, 0.195, nil, 1.32)
        for j, col in ipairs(columns) do
            text("0_" .. j, "|cffe2c792" .. col[1] .. "|r", col[2], 0.077, col[3], col[4], 0.95)
        end
    end

    local function playerRow(row, i, rank, top, height)
        local style = rank <= 3 and rank or 4 + i % 2
        strip("Row" .. i, "CFPlace" .. style .. ".tga", top, height)
        local mine = Player(row.pid) == GetLocalPlayer()
        local name = (mine and "|cff80f3ac" or "|cfffff6df") .. row.name .. "|r"
        local values = {rank, name, row.wins, row.rounds, row.kills, row.gold, row.trained, row.buildings}
        for j, col in ipairs(columns) do
            local frame = text(i .. "_" .. j, tostring(values[j]), col[2], top + height / 2,
                col[3], col[4], j <= 3 and 1.12 or 1.04)
            if j == 6 or j == 3 then
                BlzFrameSetTextColor(frame, BlzConvertColor(255, 255, 213, 112))
            elseif j == 4 or j >= 7 then
                BlzFrameSetTextColor(frame, BlzConvertColor(255, 211, 207, 194))
            end
        end
    end

    function CF131_ShowStats()
        if root then return end
        local rows = {}
        for _, row in pairs(CF131_Stats) do rows[#rows + 1] = row end
        if #rows == 0 then return end
        ClearTextMessages()
        table.sort(rows, function(a, b)
            if a.wins == b.wins then return a.pid < b.pid end
            return a.wins > b.wins
        end)

        local board = m9 and _h.HashMap_HashMap_get(m9, GetPlayerId(GetLocalPlayer()))
        if board then
            MultiboardDisplay(board.Y0b, false)
            BlzFrameSetVisible(board.f1d, false)
        end
        local rowHeight = math.min(0.030, 0.282 / #rows)
        local height = 0.090 + #rows * rowHeight + 0.034
        local ui = BlzGetOriginFrame(ORIGIN_FRAME_GAME_UI, 0)
        root = BlzCreateFrameByType("FRAME", "CF131MatchStats", ui, "", 0)
        BlzFrameSetSize(root, width, height)
        BlzFrameSetAbsPoint(root, FRAMEPOINT_CENTER, 0.400, 0.351)
        header()
        local rank
        for i, row in ipairs(rows) do
            if i == 1 or row.wins ~= rows[i - 1].wins then rank = i end
            playerRow(row, i, rank, 0.090 + (i - 1) * rowHeight, rowHeight)
        end
        strip("Footer", "CFResultsFoot.tga", height - 0.034, 0.034)
        text("Note", "|cffc9b991Золото без стартового запаса и доли вышедших игроков|r",
            width / 2, height - 0.019, 0.385, nil, 0.90)
        BlzFrameSetVisible(root, true)
    end
end
