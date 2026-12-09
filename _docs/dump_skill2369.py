# -*- coding: utf-8 -*-
import sys, json
sys.path.insert(0, 'D:/Yx/WOR/_tools')
import lua_probe

LUA = r"""
local out = {}
local function p(s) out[#out+1] = tostring(s) end
local function val(v)
  local s = tostring(v)
  if s == '******' or s == '' or s == 'nil' then return '' end
  return s
end
for id = 236901, 236999 do
  for lv = 1, 5 do
    local ok, r = pcall(function() return CData_Skill:GetValue_ByIDAndSkillLevel(id, lv) end)
    if ok and r and r.GetError and not r:GetError() then
      local n, d, sd, bn = val(r.m_mSkillName), val(r.m_mSkillDesc), val(r.m_mSkillSimpleDesc), val(r.m_mBuffName)
      if n ~= '' or d ~= '' or sd ~= '' or bn ~= '' then
        p(id..'|'..lv..'|'..n..'|'..string.gsub(d,'\n','\\n')..'|'..string.gsub(sd,'\n','\\n')..'|'..bn)
      end
    end
  end
end
return table.concat(out, '\n')
"""
out, err = lua_probe.run(LUA, timeout=60)
if err: print('ERR:', err)
else:
    open('D:/Yx/WOR/_docs/skill2369.txt','w',encoding='utf-8').write(out)
    print(out[:3000])
    print('...lines', len(out.splitlines()))
