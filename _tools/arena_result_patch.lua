-- The offline login account and in-game role have different IDs.  Battle
-- reports use the role ID, as do PVPData and all other player comparisons.
do
  local class = require('UI/Form_PvpBattleEnd')
  if not class.__offlineReportRoleV1 then
    local original = class._Push_BasicPvp_ReportData
    class._Push_BasicPvp_ReportData = function(self, report)
      if self.m_stReportData or not report then return end
      local player = mtPlayerData()
      for _, row in pairs(report.vPlayerData or {}) do
        local role = row.stRole
        if role and row.bAttack and
           tonumber(role.iZoneId) == tonumber(player:GetZoneId()) and
           tonumber(role.iUid) == tonumber(player:GetUid()) then
          self.m_stReportData = row
          return self:SetPlaySettlement()
        end
      end
      return original(self, report)
    end
    class.__offlineReportRoleV1 = true
  end
end

do
  local class = getmetatable(mtPVPData()).__index
  local function ordinaryCoins(self)
    local points = tonumber(self.m_iScore) or 900
    return math.min(160, 80 + 2 * math.max(0, math.floor((points - 900) / 30)))
  end
  class.GetPvpBattleReward = function(self)
    return CurrencyType.PVPCoin, ordinaryCoins(self)
  end
  class.GetPvpPassiveBattleReward = function(self)
    return CurrencyType.PVPCoin, ordinaryCoins(self)
  end
end
