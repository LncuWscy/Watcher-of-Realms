# -*- coding: utf-8 -*-
import os, sys, json, collections
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
OLD=r'D:\Yx\WOR\_docs\muf'; NEW=r'D:\Yx\WOR\_docs\new154\muf'
def rows(d,nm):
    p=os.path.join(d,nm+'.bytes')
    if not os.path.exists(p): return []
    return delim.parse_table(open(p,'rb').read(), name=nm, decode=True)['rows'] or []
def keys(d,nm):
    p=os.path.join(d,nm+'.bytes')
    if not os.path.exists(p): return []
    t=delim.parse_table(open(p,'rb').read(), name=nm, decode=False)
    return [e['key'][0] for e in t['dict']]

# Unit type counts
for tag,d in (('OLD',OLD),('NEW',NEW)):
    u=rows(d,'Unit')
    c=collections.Counter(r.get('m_Type') for r in u)
    print(tag,'Unit types', dict(sorted(c.items())))

print()
print('=== Artifact new rows ===')
o={r.get('m_ID'):r for r in rows(OLD,'Artifact')}
for r in rows(NEW,'Artifact'):
    if r.get('m_ID') not in o:
        print('  ', {k:v for k,v in r.items() if not isinstance(v,list) and not k.startswith('m_m')})
print()
print('=== EquipBase new rows (count by quality) ===')
oe={r.get('m_ID') for r in rows(OLD,'EquipBase')}
ne=[r for r in rows(NEW,'EquipBase') if r.get('m_ID') not in oe]
print('new equips', len(ne), collections.Counter(r.get('m_Quality') for r in ne))
print()
print('=== EquipSecretRealmShop / RankMatch / DLCQuest / Quest diffs ===')
for nm in ('EquipSecretRealmShop','RankMatch','RankMatchType','DLCQuest','Quest','ChapterType','GalleryBossBase','GalleryEquip','GalleryReward','GalleryActivityBase','DLC201StoryGroup','EquipEffectGroup','EquipSuitDescribe','RoleHead','RoleHeadFrame','ChatFrame','Emoji','UISfxes','SkinIdSwitch','SubTitles','Subtitles','SpecailEffectList','TwoHeadsBase','MonsterInfo','HeroTag','UnionFlag','StrategyTowerSchedule'):
    a=set(keys(OLD,nm)); b=set(keys(NEW,nm))
    if not a and not b: continue
    print('  %-24s old=%-5d new=%-5d +%d -%d' % (nm, len(a), len(b), len(b-a), len(a-b)))
