-- Local compatibility for the bundled, now-expired soldier summon schedule.
-- Costs, pool candidates and progression still come from the shipped tables.
do
    local ok, data = pcall(require, 'GameData/SoldierData')
    if ok and type(data) == 'table'
        and type(data.SendMessage_UpgradeSoldier) == 'function'
        and type(data.HandlerMessage_GVG_UpgradeSoldier) == 'function'
        and not data.__worUpgradeResponseOrder then
        local send = data.SendMessage_UpgradeSoldier
        local handle = data.HandlerMessage_GVG_UpgradeSoldier
        data.SendMessage_UpgradeSoldier = function(self, id, ...)
            self.m_SoldierPowerChange = self.m_SoldierPowerChange or {}
            -- Capture before sending so fast local replies have a valid baseline.
            self.m_SoldierPowerChange[id] = self:GetSoldierPower(id) or 0
            return send(self, id, ...)
        end
        data.HandlerMessage_GVG_UpgradeSoldier = function(self, msg, ...)
            self.m_SoldierPowerChange = self.m_SoldierPowerChange or {}
            local id = msg and msg.iId
            if id and self.m_SoldierPowerChange[id] == nil then
                self.m_SoldierPowerChange[id] = self:GetSoldierPower(id) or 0
            end
            return handle(self, msg, ...)
        end
        data.__worUpgradeResponseOrder = true
    end
end
do
    local ok, data = pcall(require, 'GameData/SoldierLotteryData')
    if ok and data and not data.__worSoldierRepair then
        data.__worSoldierRepair = true
        local original = data.GetSoldierLotteryCfg
        data.GetSoldierLotteryCfg = function(self)
            local value = original(self)
            if value then return value end
            local zone = mtPlayerData():GetZoneId()
            local selected
            for _, row in pairs(CData_SoldierLottery:GetAll() or {}) do
                if self:_IsInSubServer(row.m_SubServerRangeID, zone) then
                    if not selected or row.m_ID < selected.m_ID then selected = row end
                end
            end
            return selected
        end
    end
end

-- The stock barracks can be opened by both GVGMain and the barracks form.
-- They may issue the same request before the first response arrives, causing
-- the response events (and the expensive card refresh) to run twice.  Keep a
-- small in-flight guard; a later request is still allowed after the handler
-- has completed so edits and upgrades can refresh normally.
do
    local ok, gvgClass = pcall(require, 'GameData/GVGData')
    if not ok or type(gvgClass) ~= 'table' then
        local instanceOk, instance = pcall(mtGVGData)
        if instanceOk and instance then
            local meta = getmetatable(instance)
            gvgClass = meta and meta.__index or nil
        end
    end
    if type(gvgClass) == 'table'
        and type(gvgClass.SendMessage_GetBarracksInfo) == 'function'
        and type(gvgClass.HandlerMessage_GVG_GetBarracksInfo) == 'function'
        and not gvgClass.__worBarracksRequestGuard then
        local send = gvgClass.SendMessage_GetBarracksInfo
        local handle = gvgClass.HandlerMessage_GVG_GetBarracksInfo
        gvgClass.SendMessage_GetBarracksInfo = function(self, ...)
            if self.__worBarracksRequestPending then
                return
            end
            self.__worBarracksRequestPending = true
            local result = table.pack(pcall(send, self, ...))
            if not result[1] then
                self.__worBarracksRequestPending = false
                error(result[2])
            end
            return table.unpack(result, 2, result.n)
        end
        if type(handle) == 'function' then
            gvgClass.HandlerMessage_GVG_GetBarracksInfo = function(self, ...)
                local result = table.pack(pcall(handle, self, ...))
                self.__worBarracksRequestPending = false
                if not result[1] then
                    error(result[2])
                end
                return table.unpack(result, 2, result.n)
            end
        end
        gvgClass.__worBarracksRequestGuard = true
    end
end

-- InfinityGrid can bind the same visible card more than once during the
-- initial response and sort refresh.  Re-running SetSoldierInfo plus three
-- synchronous material loads produces visible frame hitches.  Skip an
-- unchanged refresh, but invalidate it when ownership/level changes.
do
    local ok, panel = pcall(require, 'UI/Widgets/Union/GVG/Panel_GVGSoldierBarracks')
    if ok and type(panel) == 'table' and not panel.__worSoldierCardPerfGuard then
        local originalRefresh = panel.RefreshFilter
        if type(originalRefresh) == 'function' then
            local function refreshSignature(self)
                local dataOk, data = pcall(mtSoldierData)
                if not dataOk or not data then
                    return nil
                end
                local allOk, all = pcall(data.GetAllSoldierData, data)
                if not allOk or type(all) ~= 'table' then
                    return nil
                end
                local parts = {}
                local sort = self.m_SortData
                if type(sort) == 'table' then
                    for _, group in ipairs(sort) do
                        if type(group) == 'table' then
                            parts[#parts + 1] = tostring(group.sortType)
                                .. ':' .. tostring(group.sortIndex)
                                .. ':' .. tostring(group.isUp)
                                .. ':' .. tostring(group.isSelect)
                        end
                    end
                end
                for index, soldierId in ipairs(all) do
                    local own = false
                    local level = 0
                    pcall(function() own = data:IsOwnSoldier(soldierId) and true or false end)
                    pcall(function() level = tonumber(data:GetSoldierLevel(soldierId)) or 0 end)
                    parts[#parts + 1] = tostring(index) .. '=' .. tostring(soldierId)
                        .. ':' .. tostring(own) .. ':' .. tostring(level)
                end
                return table.concat(parts, '|')
            end
            panel.RefreshFilter = function(self, ...)
                local signature = refreshSignature(self)
                if signature ~= nil and self.__worLastSoldierRefresh == signature then
                    return
                end
                local result = table.pack(originalRefresh(self, ...))
                if signature ~= nil then
                    self.__worLastSoldierRefresh = signature
                end
                return table.unpack(result, 1, result.n)
            end
        end

        local originalBind = panel._OnBindCardGridItem
        if type(originalBind) == 'function' then
            panel._OnBindCardGridItem = function(self, cache, go, idx, ...)
                local soldierId
                if type(idx) == 'number' and type(self.m_AllSoldierData) == 'table' then
                    soldierId = self.m_AllSoldierData[idx + 1]
                end
                local instanceId
                if go and type(go.GetInstanceID) == 'function' then
                    local idOk, id = pcall(go.GetInstanceID, go)
                    if idOk then instanceId = id end
                end
                if soldierId ~= nil and instanceId ~= nil then
                    local own = false
                    local level = 0
                    local dataOk, data = pcall(mtSoldierData)
                    if dataOk and data then
                        pcall(function() own = data:IsOwnSoldier(soldierId) and true or false end)
                        pcall(function() level = tonumber(data:GetSoldierLevel(soldierId)) or 0 end)
                    end
                    local stamp = tostring(soldierId) .. ':' .. tostring(own) .. ':' .. tostring(level)
                    local previous = self.__worSoldierCardBindState
                    if previous and previous[instanceId] == stamp then
                        return
                    end
                    local result = table.pack(originalBind(self, cache, go, idx, ...))
                    self.__worSoldierCardBindState = previous or {}
                    self.__worSoldierCardBindState[instanceId] = stamp
                    return table.unpack(result, 1, result.n)
                end
                return originalBind(self, cache, go, idx, ...)
            end
        end
        panel.__worSoldierCardPerfGuard = true
    end
end

-- The shipped CommonConfig only lists the current summon box id.  Older
-- usable boxes (and the duplicated hot-update id) then fail ItemData's
-- IsMagicBox check, so the inventory action stays unavailable.  Preserve the
-- native predicate for every other item and accept all valid local box ids.
do
    local ok, data = pcall(require, 'GameData/ItemData')
    if ok and type(data) == 'table'
        and type(data.IsMagicBox) == 'function'
        and not data.__worMagicBoxRepair then
        local original = data.IsMagicBox
        data.IsMagicBox = function(self, itemId, ...)
            local id = tonumber(itemId)
            if id == 228 or id == 230 or id == 35472 then
                return true
            end
            return original(self, itemId, ...)
        end
        data.__worMagicBoxRepair = true
    end
end
