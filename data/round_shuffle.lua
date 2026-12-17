do
    local function roster(force)
        local slots = {}
        local team = _h.HashMap_HashMap_get(Mgb.Lrc, _h.__wurst_objectToIndex(force))
        if not team then return slots end
        for i = 0, _h.LinkedList_LinkedList_size(team.muc) - 1 do
            local node = _h.LinkedList_LinkedList_getEntry(team.muc, i)
            local player = node.oqb.quc
            if IsPlayerInForce(player, force) then
                slots[#slots + 1] = {node = node, player = player, pid = GetPlayerId(player)}
            end
        end
        return slots
    end

    local function move(slot, from, to, side)
        ForceRemovePlayer(from, slot.player)
        ForceAddPlayer(to, slot.player)
        n4[slot.pid] = side
        SetPlayerTeam(slot.player, side)
    end

    local function swap(west, east)
        move(west, M5, L5, 1)
        move(east, L5, M5, 0)
        local a, b = west.pid, east.pid
        Ecb[a], Ecb[b] = Ecb[b], Ecb[a]
        Cdb[a], Cdb[b] = Cdb[b], Cdb[a]
        west.node.oqb, east.node.oqb = east.node.oqb, west.node.oqb
        for pid = 0, 11 do
            local screen = NewPerks_BanGetScreen(pid)
            if screen then
                local labels = screen.rCc
                local left = _h.HashMap_HashMap_get(labels, a)
                local right = _h.HashMap_HashMap_get(labels, b)
                if left and right then
                    _h.IterableMap_IterableMap_put(labels, a, right)
                    _h.IterableMap_IterableMap_put(labels, b, left)
                end
            end
        end
    end

    function CF131_BoardRows(count)
        if CF131_Shuffle ~= 2 then return count end
        return math.max(CountPlayersInForceBJ(M5), CountPlayersInForceBJ(L5))
    end

    function CF131_PadBoard(builder, force)
        if CF131_Shuffle ~= 2 then return end
        local rows = builder.jFb.e1d
        local size = _h.ArrayList_ArrayList_size
        local target = CF131_BoardRows(size(rows))
        for id = 0, 11 do
            if size(rows) >= target then break end
            if IsPlayerInForce(Player(id), force == M5 and L5 or M5) then
                OE(builder, Player(id))
                local row = _h.ArrayList_ArrayList_get(rows, size(rows) - 1)
                row.ltd = nil
                BlzFrameSetVisible(row.ktd, false)
            end
        end
    end

    local function updateDraft(info, players)
        local grids = info.YCc
        local count = _h.ArrayList_ArrayList_size(grids)
        if count < #players then
            local layout = info.e4c
            local summary = _h.LinkedList_LinkedList_pop(layout.vqb)
            for i = count + 1, #players do
                info.CF131_addGrid(Player(players[i]))
            end
            _h.LinkedList_LinkedList_push(layout.vqb, summary)
            _h.TableLayout_TableLayout_applyTo(layout, info.d4c)
        end
        for i = 0, _h.ArrayList_ArrayList_size(grids) - 1 do
            local grid = _h.ArrayList_ArrayList_get(grids, i)
            grid.R6c = players[i + 1] and Player(players[i + 1])
            if grid.CF131_frame then BlzFrameSetVisible(grid.CF131_frame, grid.R6c ~= nil) end
        end
    end

    local function refreshTeam(pid, side)
        local players, names, builders = {pid}, {}, {}
        for id = 0, 11 do
            if id ~= pid and IsPlayerInForce(Player(id), side == 0 and M5 or L5) then
                if Cdb[id] then
                    players[#players + 1] = id
                    names[#names + 1] = NewPerks_AdminColorName(Player(id))
                else
                    builders[#builders + 1] = id
                    if IsPlayerInForce(Player(id), Cdb[pid]) then
                        SetPlayerName(Player(id), GetPlayerName(Player(pid)))
                        K6[id] = NewPerks_AdminColorName(Player(id))
                        local state = _h.HashMap_HashMap_get(qbb, id)
                        if state then _h.Signal_Signal_set(state.ytd, K6[id]) end
                    end
                end
            end
        end
        local screen = NewPerks_BanGetScreen(pid)
        if screen then updateDraft(screen.gDc, players) end
        if GetLocalPlayer() ~= Player(pid) then return end
        for _, id in ipairs(builders) do players[#players + 1] = id end
        local board = m9 and _h.HashMap_HashMap_get(m9, pid)
        if board and board.e1d then
            for i = 0, _h.ArrayList_ArrayList_size(board.e1d) - 1 do
                local row = _h.ArrayList_ArrayList_get(board.e1d, i)
                local id = players[i + 1]
                row.ltd = id and _h.HashMap_HashMap_get(qbb, id)
                BlzFrameSetVisible(row.ktd, id ~= nil)
            end
            _h.ReactivePlayerMultiboard_ReactivePlayerMultiboard_renderNow(board)
        end
        for i = 0, 48 do
            if Ykb[i] then SetImageRenderAlways(Ykb[i], side == 0 and CF131_GridVisible ~= false) end
            if Xkb[i] then SetImageRenderAlways(Xkb[i], side == 1 and CF131_GridVisible ~= false) end
        end
        local team = side == 0 and "Запад" or "Восток"
        local allies = #names > 0 and ("  •  " .. table.concat(names, ", ")) or ""
        DisplayTimedTextToPlayer(Player(pid), 0, 0, 10, "|cffffcc00Шафл. Вы за " .. team .. ".|r" .. allies)
    end

    function CF131_ShuffleTeams()
        if CF131_Shuffle ~= 2 then return end
        local west, east = roster(M5), roster(L5)
        local limit = math.min(#west, #east)
        if limit == 0 then return end
        if #west == #east and limit > 1 then limit = limit - 1 end
        for i = 1, GetRandomInt(1, limit) do
            local a = table.remove(west, GetRandomInt(1, #west))
            local b = table.remove(east, GetRandomInt(1, #east))
            swap(a, b)
        end
        for a = 0, 11 do
            if IsPlayerInForce(Player(a), M5) then
                for b = 0, 11 do
                    if IsPlayerInForce(Player(b), L5) then
                        SetPlayerAllianceStateBJ(Player(a), Player(b), bj_ALLIANCE_UNALLIED)
                        SetPlayerAllianceStateBJ(Player(b), Player(a), bj_ALLIANCE_UNALLIED)
                    end
                end
            end
        end
        _h.updateAlliances()
        for pid = 0, 11 do
            if Cdb[pid] and (IsPlayerInForce(Player(pid), M5) or IsPlayerInForce(Player(pid), L5)) then
                local bot = shb[pid]
                local west = n4[pid] == 0
                if bot and N4[pid] and bot.yic ~= west then
                    bot.yic = west
                    -- Entering FindBuilder rebuilds all six placement searches for the new base.
                    _h.FSM_FSM_changeState(bot.Wxb, Ahb)
                end
                refreshTeam(pid, n4[pid])
            end
        end
    end
end
