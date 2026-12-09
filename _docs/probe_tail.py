# -*- coding: utf-8 -*-
import sys
sys.path.insert(0, 'D:/Yx/WOR/_tools')
import lua_probe

LUA = r"""
local out = {}
local function p(s) out[#out+1] = tostring(s) end
local keys = {
  'Skill_mSkillName_3991894_1',
  'Story_mHeroName_903600101_2',
  'Skin_mSourceDesc_19030000',
  'Skill_mBuffName_234899_3',
}
for _, k in ipairs(keys) do
  local ok, v = pcall(function() return CS.LanguageMgr.GetLanguageValue(0, k) end)
  p(k .. ' => ' .. (ok and tostring(v) or ('ERR '..tostring(v))))
end
-- 试不同语言索引
for lang = 0, 3 do
  local ok, v = pcall(function() return CS.LanguageMgr.GetLanguageValue(lang, 'Skill_mSkillName_3991894_1') end)
  p('lang'..lang..' => '..(ok and tostring(v) or 'ERR'))
end
-- 试 CData_Skill 里 236901 的真实字段
local r = CData_Skill:GetValue_ByIDAndSkillLevel(236901, 1)
p('236901 name='..tostring(r.m_mSkillName))
p('236901 desc head='..string.sub(tostring(r.m_mSkillDesc),1,30))
return table.concat(out, '\n')
"""
out, err = lua_probe.run(LUA)
print('ERR:', err) if err else print(out)
