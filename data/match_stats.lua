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

    local function text(name, value, x, y, width, align)
        local frame = BlzCreateFrameByType("TEXT", "CF131Stats" .. name, root, "", 0)
        BlzFrameSetSize(frame, width, 0.019)
        BlzFrameSetPoint(frame, FRAMEPOINT_LEFT, root, FRAMEPOINT_TOPLEFT, x, -y)
        BlzFrameSetTextAlignment(frame, TEXT_JUSTIFY_CENTER, align or TEXT_JUSTIFY_CENTER)
        BlzFrameSetText(frame, value)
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

        local width, height = 0.690, 0.094 + #rows * 0.021
        local ui = BlzGetOriginFrame(ORIGIN_FRAME_GAME_UI, 0)
        root = BlzCreateFrameByType("FRAME", "CF131MatchStats", ui, "", 0)
        BlzFrameSetSize(root, width, height)
        BlzFrameSetAbsPoint(root, FRAMEPOINT_CENTER, 0.400, 0.345)
        local backing = BlzCreateFrameByType("BACKDROP", "CF131StatsBacking", root, "", 0)
        BlzFrameSetPoint(backing, FRAMEPOINT_CENTER, root, FRAMEPOINT_CENTER, 0, 0)
        BlzFrameSetSize(backing, width - 0.006, height - 0.006)
        BlzFrameSetTexture(backing, "ReplaceableTextures\\TeamColor\\TeamColor01.blp", 0, true)
        BlzFrameSetVertexColor(backing, BlzConvertColor(255, 18, 24, 30))
        BlzFrameSetAllPoints(BlzCreateFrame("BoxedTextBackgroundTemplate", root, 0, 132), root)

        text("Title", "|cffffcc00Итоги матча|r", 0.020, 0.022, 0.180, TEXT_JUSTIFY_LEFT)
        text("Score", string.format("|cffff8888Запад|r   %d  :  %d   |cff80ff80Восток|r",
            score[0] or 0, score[1] or 0), 0.350, 0.022, 0.320, TEXT_JUSTIFY_RIGHT)
        local columns = {
            {"Место", 0.050}, {"Игрок", 0.168, TEXT_JUSTIFY_LEFT}, {"Побед", 0.055},
            {"Раундов", 0.065}, {"Убийств", 0.065}, {"Золото", 0.080},
            {"Обучено бойцов", 0.110}, {"Зданий", 0.061},
        }
        local rank
        for i = 0, #rows do
            local row, values = rows[i]
            if row then
                if i == 1 or row.wins ~= rows[i - 1].wins then rank = i end
                local name = row.name
                if Player(row.pid) == GetLocalPlayer() then name = "|cff80ff80" .. name .. "|r" end
                values = {rank, name, row.wins, row.rounds, row.kills, row.gold, row.trained, row.buildings}
            end
            local x = 0.018
            for j, column in ipairs(columns) do
                local value = values and tostring(values[j]) or "|cffffcc00" .. column[1] .. "|r"
                text(i .. "_" .. j, value, x, 0.049 + i * 0.021, column[2], column[3])
                x = x + column[2]
            end
        end
        text("Note", "|cffc0d8ffЗолото за все раунды без стартового запаса и доли вышедших игроков.|r",
            0.020, height - 0.020, width - 0.040, TEXT_JUSTIFY_LEFT)
        BlzFrameSetVisible(root, true)
    end
end
