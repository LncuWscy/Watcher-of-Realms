# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
OLD=r'D:\Yx\WOR\_docs\muf'; NEW=r'D:\Yx\WOR\_docs\new154\muf'
def rows(d,nm):
    p=os.path.join(d,nm+'.bytes')
    if not os.path.exists(p): return []
    return delim.parse_table(open(p,'rb').read(), name=nm, decode=True)['rows'] or []

print('=== Lottery 49082/49083 and removed ===')
t=rows(NEW,'Lottery')
for r in t:
    if r.get('m_ID') in (49082,49083):
        print('  ', {k:v for k,v in r.items() if isinstance(v,(int,str)) and not k.startswith('m_m')})
print()
print('=== Item rows mentioning soul/溯魂 ===')
it=rows(NEW,'Item')
for r in it:
    res=str(r.get('m_ItemRes') or '')
    if 'soul' in res.lower() or 'hui' in res.lower():
        print('  ', r.get('m_ItemId'), res, r.get('m_ItemType'), r.get('m_Quality'))
print()
print('=== Awakening new rows (hero ids) ===')
oa={r.get('m_ID') for r in rows(OLD,'Awakening')}
na=[r for r in rows(NEW,'Awakening') if r.get('m_ID') not in oa]
print(' new awakenings', len(na))
for r in na[:15]:
    print('  ', {k:v for k,v in r.items() if isinstance(v,(int,str)) and not k.startswith('m_m')})
print()
print('=== HeroAdvanced new rows ===')
oh={r.get('m_ID') for r in rows(OLD,'HeroAdvanced')}
nh=[r for r in rows(NEW,'HeroAdvanced') if r.get('m_ID') not in oh]
print(' new', len(nh), [r.get('m_ID') for r in nh][:20])
print()
print('=== HeroStory / HeroRelationship / HeroInfo new ===')
for nm in ('HeroStory','HeroRelationship','HeroInfo','HeroGrowing','HeroFactionKingSkill','SkinStory','HeroTag'):
    a={r.get('m_ID') for r in rows(OLD,nm)}; b=[r.get('m_ID') for r in rows(NEW,nm)]
    add=[x for x in b if x not in a]
    print('  %-22s +%d %s' % (nm, len(add), add[:15]))
