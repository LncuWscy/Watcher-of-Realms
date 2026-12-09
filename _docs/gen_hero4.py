# -*- coding: utf-8 -*-
"""生成 _tools/hero4_display_patch.lua：给 2377/2380/2422/2439 补官方中文文案。
文案取自 AllLanguageCN 字符串池里**已存在但无键引用**的官方原文块。"""
import sys, io, os
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import muf_encode as E, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
DOC = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document'
env = UnityPy.load(os.path.join(DOC, 'AllLanguageCN.unity3d'))
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); sc = d.m_Script
    b = sc.encode('utf-8', 'surrogateescape') if isinstance(sc, str) else bytes(sc)
    break
POOL = E.parse_layout(b)['pool']

def esc(s):
    out = []
    for ch in s:
        bs = ch.encode('utf-8')
        if len(bs) == 1 and 32 <= bs[0] < 127 and ch not in ('"', '\\'):
            out.append(ch)
        else:
            out.append(''.join('\\%03d' % x for x in bs))
    return ''.join(out)

UNIT = {
  2439: {'m_mName': 44457, 'm_mHeroDesignation': '绞架之翼'},
  2380: {'m_mName': 44510, 'm_mHeroDesignation': 44511},
  2377: {'m_mName': 44532, 'm_mHeroDesignation': 44533},
  2422: {'m_mName': 44571, 'm_mHeroDesignation': '午夜复仇者'},
}
ITEM = {
  20439: {'m_mItemName': 44459, 'm_mItemDesc': 44458},
  20380: {'m_mItemName': 44575, 'm_mItemDesc': 44570},
  20377: {'m_mItemName': 44532, 'm_mItemDesc': 44570},
  20422: {'m_mItemName': 44577, 'm_mItemDesc': 44572},
}
SKILL = {
  # Garroq 2439
  243901: {'m_mSkillDesc': 44461},
  243903: {'m_mSkillName': 44476, 'm_mSkillDesc': 44477},
  243905: {'m_mSkillName': 44478, 'm_mSkillDesc': 44479},
  243907: {'m_mSkillName': 44480, 'm_mSkillDesc': 44481},
  243908: {'m_mSkillDesc': 44482},
  243930: {'m_mSkillName': 44462, 'm_mSkillDesc': 44463, 'm_mSkillSimpleDesc': 44464},
  243940: {'m_mSkillName': 44465, 'm_mSkillDesc': 44466, 'm_mSkillSimpleDesc': 44467},
  243950: {'m_mSkillName': 44468, 'm_mSkillDesc': 44469, 'm_mSkillSimpleDesc': 44470},
  243960: {'m_mSkillDesc': 44483},
  243970: {'m_mSkillDesc': 44484},
  243980: {'m_mSkillDesc': 44485},
  # Amelia 2380
  238001: {'m_mSkillDesc': 44486},
  238003: {'m_mSkillName': 44487, 'm_mSkillDesc': 44488},
  238007: {'m_mSkillName': 44489, 'm_mSkillDesc': 44490},
  238008: {'m_mSkillName': 44496, 'm_mSkillDesc': 44497},
  238030: {'m_mSkillName': 44498, 'm_mSkillSimpleDesc': 44499, 'm_mSkillDesc': 44500},
  238050: {'m_mSkillDesc': 44505},
  238060: {'m_mSkillDesc': 44507},
  238075: {'m_mSkillDesc': 44508},
  238080: {'m_mSkillDesc': 44506},
  238033: {'m_mSkillDesc': 44493},
  238034: {'m_mSkillDesc': 44495},
  # Rokesh 2377
  237701: {'m_mSkillName': 44546, 'm_mSkillDesc': 44547},
  237703: {'m_mSkillName': 44548, 'm_mSkillDesc': 44549},
  237730: {'m_mSkillDesc': 44550},
  # Galloway 2422
  242201: {'m_mSkillDesc': 44579},
  242203: {'m_mSkillName': 44580, 'm_mSkillDesc': 44581},
  242205: {'m_mSkillName': 44582, 'm_mSkillDesc': 44583},
  242209: {'m_mSkillName': 44589, 'm_mSkillDesc': 44590},
  242212: {'m_mSkillName': 44591, 'm_mSkillDesc': 44592},
  242230: {'m_mSkillDesc': 44584},
  242250: {'m_mSkillDesc': 44585},
  242260: {'m_mSkillDesc': 44587},
  242270: {'m_mSkillDesc': 44594},
  242280: {'m_mSkillDesc': 44595},
  242299: {'m_mSkillDesc': 44596},
  242265: {'m_mSkillDesc': 44586},
}
AWAK = {
  2439: {1: 44483, 3: 44484, 5: 44485},
}

def parts(d):
    out = []
    for f, v in d.items():
        if isinstance(v, int):
            out.append('["%s"]="%s"' % (f, esc(POOL[v] or '')))
        elif v:
            out.append('["%s"]="%s"' % (f, esc(v)))
    return out

L = []
L.append('do')
L.append('  if not rawget(_G,"__WOR_HERO4_DISPLAY") then')
L.append('    local state={version=1,installed=false}')
L.append('    _G.__WOR_HERO4_DISPLAY=state')
L.append('    local ok,why=pcall(function()')
L.append('      local function unresolved(v)')
L.append('        if v==nil then return true end')
L.append('        local s=tostring(v)')
L.append('        return s=="" or s=="******" or s:match("^%*+$")~=nil')
L.append('      end')
L.append('      local function fill(cfg,row)')
L.append('        if not cfg or (cfg.GetError and cfg:GetError()) then return cfg end')
L.append('        for f,v in pairs(row) do if unresolved(cfg[f]) then cfg[f]=v end end')
L.append('        return cfg')
L.append('      end')
L.append('      local unitRows={')
for hid, d in UNIT.items():
    L.append('        [%d]={%s},' % (hid, ','.join(parts(d))))
L.append('      }')
L.append('      local ug=CData_Unit.GetValue_ByID')
L.append('      CData_Unit.GetValue_ByID=function(self,id,...)')
L.append('        local cfg=ug(self,id,...)')
L.append('        local r=unitRows[tonumber(id)]')
L.append('        if r then fill(cfg,r) end')
L.append('        return cfg')
L.append('      end')
L.append('      local itemRows={')
for iid, d in ITEM.items():
    L.append('        [%d]={%s},' % (iid, ','.join(parts(d))))
L.append('      }')
L.append('      local ig=CData_Item.GetValue_ByItemId')
L.append('      CData_Item.GetValue_ByItemId=function(self,id,...)')
L.append('        local cfg=ig(self,id,...)')
L.append('        local r=itemRows[tonumber(id)]')
L.append('        if r then fill(cfg,r) end')
L.append('        return cfg')
L.append('      end')
L.append('      local skillRows={')
for sid, d in SKILL.items():
    L.append('        [%d]={%s},' % (sid, ','.join(parts(d))))
L.append('      }')
L.append('      local sg=CData_Skill.GetValue_ByIDAndSkillLevel')
L.append('      CData_Skill.GetValue_ByIDAndSkillLevel=function(self,id,level,...)')
L.append('        local cfg=sg(self,id,level,...)')
L.append('        local r=skillRows[tonumber(id)]')
L.append('        if r then fill(cfg,r) end')
L.append('        return cfg')
L.append('      end')
L.append('      local awakRows={}')
for hid, lv in AWAK.items():
    for k, idx in lv.items():
        L.append('      awakRows["%d:%d"]={["m_mAwakeningDesc"]="%s"}' % (hid, k, esc(POOL[idx] or '')))
L.append('      local ag=CData_Awakening.GetValue_ByHeroIDAndAwakeningID')
L.append('      CData_Awakening.GetValue_ByHeroIDAndAwakeningID=function(self,hero,lv,...)')
L.append('        local cfg=ag(self,hero,lv,...)')
L.append('        local r=awakRows[tostring(tonumber(hero))..":"..tostring(tonumber(lv))]')
L.append('        if r then fill(cfg,r) end')
L.append('        return cfg')
L.append('      end')
L.append('      state.installed=true')
L.append('    end)')
L.append('    if not ok then state.error=tostring(why) end')
L.append('  end')
L.append('end')
src = '\n'.join(L) + '\n'
out = r'D:\Yx\WOR\_tools\hero4_display_patch.lua'
io.open(out, 'w', encoding='utf-8').write(src)
print('wrote', out, len(src))
