# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
OLD=r'D:\Yx\WOR\_docs\muf'; NEW=r'D:\Yx\WOR\_docs\new154\muf'
def load(d,nm):
    return delim.parse_table(open(os.path.join(d,nm+'.bytes'),'rb').read(), name=nm, decode=True)

t=load(NEW,'Func')
print('Func schema', [(f['name'],f['kind']) for f in (t['schema'] or [])][:6])
print('Func rows', len(t['rows'] or []))
if t['rows']:
    print(' sample row keys', list(t['rows'][0].keys())[:8])
    for r in t['rows'][-6:]: print('   ', r)
print()
t=load(NEW,'Skill')
print('Skill schema', [(f['name'],f['kind']) for f in (t['schema'] or [])][:6])
sk={r.get('m_ID'):r for r in t['rows']}
o={r.get('m_ID'):r for r in load(OLD,'Skill')['rows']}
newsk=[k for k in sk if k not in o]
print('new skills', len(newsk))
import collections
byh=collections.Counter(str(k)[:4] for k in newsk)
print('by hero prefix', dict(sorted(byh.items())[:40]))
for k in sorted(newsk)[:8]:
    r=sk[k]
    print('  ', k, 'classify', r.get('m_Classify'), 'type', r.get('m_Type'), 'script', r.get('m_script'))
