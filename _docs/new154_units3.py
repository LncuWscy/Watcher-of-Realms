# -*- coding: utf-8 -*-
import os, sys, json, collections
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
OLD = r'D:\Yx\WOR\_docs\muf'; NEW = r'D:\Yx\WOR\_docs\new154\muf'
def rows(d,nm):
    p=os.path.join(d,nm+'.bytes')
    if not os.path.exists(p): return []
    return delim.parse_table(open(p,'rb').read(), name=nm, decode=True)['rows'] or []
o={r['m_ID']:r for r in rows(OLD,'Unit')}
n={r['m_ID']:r for r in rows(NEW,'Unit')}
cfg=json.load(open(r'D:\Yx\WOR\WOR_Offline\server\cfg469.json',encoding='utf-8'))
uh=cfg['tables']['Unit']['hdr']; ur=cfg['tables']['Unit']['rows']
iN=uh.index('m_mName'); iID=uh.index('m_ID')
nm={r[iID]:r[iN] for r in ur}

print('=== removed units 2336..2341 (old) ===')
for i in (2336,2337,2338,2339,2340,2341,23371,23372):
    r=o.get(i)
    print(i, 'type',r.get('m_Type') if r else None, 'name', nm.get(i), 'skin', r.get('m_SkinId') if r else None)

print()
print('=== type semantics: count by type in new + name samples ===')
byt=collections.defaultdict(list)
for i,r in n.items(): byt[r.get('m_Type')].append(i)
for t in sorted(byt):
    ids=sorted(byt[t])
    print('type %-3d n=%-5d sample ids %s names %s' % (t, len(ids), ids[:5], [nm.get(x) for x in ids[:4]]))

print()
print('=== new units detail (skills/grow) ===')
for i in (2346,2366,2371,2376,2383,2390,2432,2434,2435,2437,2440,2446,2447,2449,2461,26501,26502,26503,26504,26505,26506):
    r=n.get(i)
    if not r: continue
    print(i,'type',r.get('m_Type'),'q',r.get('m_Quality'),'prof',r.get('m_Profession'),'camp',r.get('m_Camp'),
          'grow',r.get('m_Grow'),'speed',r.get('m_Speed'),'skills',r.get('m_HeroSkillLevelupList'),
          'notlv',r.get('m_HeroSkillNotLevelupList'),'talent',r.get('m_HeroTalent'),'adv',r.get('m_AdvancedUnlock'),
          'skin',r.get('m_SkinId'),'allskin',r.get('m_HeroAllSkin'),'name',nm.get(i))
