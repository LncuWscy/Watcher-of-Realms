# -*- coding: utf-8 -*-
import sys
sys.path.insert(0, 'D:/Yx/WOR/_tools')
import lua_probe

LUA = r"""
local out = {}
local function p(s) out[#out+1] = tostring(s) end
local G = CS.LanguageMgr.GetLanguageValue
local function try(k)
  local ok, v = pcall(function() return G(0, k) end)
  if not ok then return nil end
  local s = tostring(v)
  if s == '******' or s == '' then return nil end
  return s
end
-- 已知正常的对照组
p('CTRL 236901 = '..tostring(try('Skill_mSkillName_236901_1')))
-- 枚举 2439 相关候选
local tables = {'Skill','Unit','Awakening','HeroStory','HeroInfo','Item','Skin'}
local fields = {'mSkillName','mSkillDesc','mSkillSimpleDesc','mBuffName','mName','mHeroDesignation',
                'mFeature','mGetDesc','mDescribe','mShare','mAwakeningDesc','mProphecyDesc',
                'mTitle','mStory','mItemName','mItemDesc','mSkinName','mSourceDesc','mSkinStoryContent',
                'mIdentity','mRace','mCulture','mRegion'}
local ids = {'2439','243901','243903','243905','243907','243930','243940','243950','243960','243970','243980',
             '24391','24390','2439_1','2439100','20439'}
for _, t in ipairs(tables) do
  for _, f in ipairs(fields) do
    for _, id in ipairs(ids) do
      local k = t..'_'..f..'_'..id
      local v = try(k)
      if v then p('HIT '..k..' => '..string.sub(v,1,50)) end
      local k2 = t..'_'..f..'_'..id..'_1'
      local v2 = try(k2)
      if v2 then p('HIT '..k2..' => '..string.sub(v2,1,50)) end
    end
  end
end
return table.concat(out, '\n')
"""
out, err = lua_probe.run(LUA, timeout=60)
print('ERR:', err) if err else print(out)
