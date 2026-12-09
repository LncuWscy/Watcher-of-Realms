# -*- coding: utf-8 -*-
import sys
sys.path.insert(0, 'D:/Yx/WOR/_tools')
import lua_probe

LUA = r"""
local out = {}
local function p(s) out[#out+1] = tostring(s) end
-- 1) 现状
local r0 = CData_Skill:GetValue_ByIDAndSkillLevel(243901, 1)
p('BEFORE name='..tostring(r0.m_mSkillName))
-- 2) 打补丁
local orig = CData_Skill.GetValue_ByIDAndSkillLevel
CData_Skill.GetValue_ByIDAndSkillLevel = function(self, id, lv, ...)
  local cfg = orig(self, id, lv, ...)
  if tonumber(id) == 243901 and tonumber(lv) == 1 then
    if cfg and not cfg:GetError() then cfg.m_mSkillName = '测试技能名A'; cfg.m_mSkillDesc = '测试描述B' end
  end
  return cfg
end
-- 3) 回读
local r1 = CData_Skill:GetValue_ByIDAndSkillLevel(243901, 1)
p('AFTER  name='..tostring(r1.m_mSkillName)..' desc='..tostring(r1.m_mSkillDesc))
-- 4) 看 CData_Skill 是否是同一对象
p('same obj = '..tostring(CData_Skill.GetValue_ByIDAndSkillLevel == orig))
return table.concat(out, '\n')
"""
out, err = lua_probe.run(LUA, timeout=40)
print('ERR:', err) if err else print(out)
