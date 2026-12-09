do
  if not rawget(_G, '__WOR_DRAGON_RESTART_RECOVERY') then
    local stage = mtStageData()
    local class = stage.class or getmetatable(stage).__index
    local original = assert(class.HandlerMessage_ReStartChallenge_SC)
    local state = {version = 1, recovered = 0}
    class.HandlerMessage_ReStartChallenge_SC = function(self, msg, code, ...)
      if not tonumber(code) or tonumber(code) == 0 then
        return original(self, msg, code, ...)
      end
      local data = self:GetBattleData()
      local sid = tonumber(msg and msg.iStageId) or 0
      if sid == 0 then sid = tonumber(data and data.m_StageId) or 0 end
      local cfg = sid > 0 and self:GetStageCfg(sid)
      local chapter = cfg and not cfg:GetError()
        and CData_Chapter:GetValue_ByChapterId(cfg.m_ChapterId)
      if chapter and not chapter:GetError()
        and chapter.m_ChapterTypeId == CHAPTERTYPE.UnionBoss
        and (CS.DataExchanger.Instance:IsInBattle()
          or CS.BattleView.ViewUtilityFunction.GetCurrentFinishType()
            == MTTDProto.StageFinishType_Restart) then
        -- The native error branch returns without leaving the restart wait state.
        self:ClearInBattleData()
        mtFoldingScreenMask():SetInBattle(false)
        EventCenter:Broadcast(EventDefine.CloseEnergySavingMode)
        BackToMainCity()
        local text = tonumber(code) == 1200 and DocDefines.Error_ItemNotEnough
          or DocDefines.STR_BattleException
        CS.LuaCallCS.ShowCommonTips(GetCommonText(text), g_var.CommonTipsShowTime)
        state.recovered = state.recovered + 1
        return
      end
      return original(self, msg, code, ...)
    end
    _G.__WOR_DRAGON_RESTART_RECOVERY = state
  end
end

do
  if not rawget(_G, '__WOR_TITAN_DAMAGE_REPLAY') then
    local form = require('UI/WeekBoss/Form_UnionWeekBossBattleEnd')
    local original = assert(form._InitAutoUploadFightVariable)
    form._InitAutoUploadFightVariable = function(self, ...)
      original(self, ...)
      -- Weekly damage attempts can end with campaign score zero. Preserve the
      -- native assistance/prohibition/best-damage restrictions, not that score.
      if not self.m_bPractice and not self.m_UseAssistanceHero and not self.m_Prohibit
         and (self.m_iFinishType == MTTDProto.StageFinishType_Normal
           or self.m_iFinishType == MTTDProto.StageFinishType_Quit)
         and (tonumber(self.m_BossDamageNum) or 0) > 0 then
        local old = mtStageData():GetStageData(self.m_StageId)
        local best = tonumber(old and old.m_AutoFightData) or 0
        local improved = not old or best == 0 or (tonumber(self.m_BossDamageBlood) or 0) > best
        self.m_CanSaveBattleInfo = true
        self.m_AutoSaveBattneInfo = improved
        self.m_bIsNew = improved
      end
    end
    _G.__WOR_TITAN_DAMAGE_REPLAY = {version=2}
  end
end
