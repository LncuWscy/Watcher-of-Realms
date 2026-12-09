# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
OLD = r'D:\Yx\WOR\_docs\muf'; NEW = r'D:\Yx\WOR\_docs\new154\muf'
def rows(d,nm):
    p=os.path.join(d,nm+'.bytes')
    if not os.path.exists(p): return []
    t=delim.parse_table(open(p,'rb').read(), name=nm, decode=True)
    return t['rows'] or []
o = {r['m_ID']:r for r in rows(OLD,'Unit')}
n = {r['m_ID']:r for r in rows(NEW,'Unit')}
cfg = json.load(open(r'D:\Yx\WOR\WOR_Offline\server\cfg469.json', encoding='utf-8'))
uh=cfg['tables']['Unit']['hdr']; ur=cfg['tables']['Unit']['rows']
iN=uh.index('m_mName'); iID=uh.index('m_ID')
nm={r[iID]:r[iN] for r in ur}
print('hero-range units 2330..2500 (new build):')
for i in sorted(k for k in n if 2330 <= k <= 2500):
    r=n[i]; mark = 'NEW' if i not in o else '   '
    print(' %s %-6d type=%-3d q=%-2d prof=%-3d camp=%-2d skin=%-9s allskin=%-14s  oldname=%s' % (
        mark, i, r.get('m_Type'), r.get('m_Quality'), r.get('m_Profession'), r.get('m_Camp'),
        r.get('m_SkinId'), str(r.get('m_HeroAllSkin'))[:12], nm.get(i)))
print()
print('type distribution of new ids:')
import collections
c=collections.Counter(n[i].get('m_Type') for i in n)
print(sorted(c.items()))
