# -*- coding: utf-8 -*-
import os, sys, json, collections
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
NEW=r'D:\Yx\WOR\_docs\new154\muf'; OLD=r'D:\Yx\WOR\_docs\muf'
def load(d,nm):
    return delim.parse_table(open(os.path.join(d,nm+'.bytes'),'rb').read(), name=nm, decode=True)
o={r['m_ID']:r for r in load(OLD,'Unit')['rows']}
n={r['m_ID']:r for r in load(NEW,'Unit')['rows']}
add=[i for i in n if i not in o]
print('added unit ids by type:', dict(sorted(collections.Counter(n[i]['m_Type'] for i in add).items())))
print('added type1/2:', sorted(i for i in add if n[i]['m_Type'] in (1,2)))
print('type2 total new build:', sorted(i for i in n if n[i]['m_Type']==2))
print()
# 2366 voice
print('=== audio 2366 in new ===')
p=r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Audio'
print([f for f in os.listdir(p) if '2366' in f])
print()
print('=== HeroShapeEvolution sample ===')
t=load(NEW,'HeroShapeEvolution')
print(' keys', [e['key'] for e in t['dict']][:12])
for r in t['rows'][:6]:
    print('  ', {k:v for k,v in r.items() if not isinstance(v,list)})
print()
print('=== ShapeEvolutionTemplate sample ===')
t=load(NEW,'ShapeEvolutionTemplate')
print(' keys', [e['key'] for e in t['dict']][:8], 'pool', t['pool'][:6])
