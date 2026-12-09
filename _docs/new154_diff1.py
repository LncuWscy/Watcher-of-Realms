# -*- coding: utf-8 -*-
import os, sys, json, io, collections
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim

OLD = r'D:\Yx\WOR\_docs\muf'
NEW = r'D:\Yx\WOR\_docs\new154\muf'

def load(d, name):
    p = os.path.join(d, name + '.bytes')
    if not os.path.exists(p): return None
    return delim.parse_table(open(p,'rb').read(), name=name, decode=True)

out = {}
# 1. new tables
oldtabs = {f[:-6] for f in os.listdir(OLD) if f.endswith('.bytes')}
newtabs = {f[:-6] for f in os.listdir(NEW) if f.endswith('.bytes')}
out['new_tables'] = sorted(newtabs - oldtabs)
out['gone_tables'] = sorted(oldtabs - newtabs)

# 2. Unit diff
o = load(OLD,'Unit'); n = load(NEW,'Unit')
oidx = {r['m_ID']: r for r in o['rows']}
nidx = {r['m_ID']: r for r in n['rows']}
added = sorted(set(nidx) - set(oidx))
gone  = sorted(set(oidx) - set(nidx))
print('Unit added', len(added), added)
print('Unit gone', len(gone), gone)

# old runtime names for reference
cfg = json.load(open(r'D:\Yx\WOR\WOR_Offline\server\cfg469.json', encoding='utf-8'))
uh = cfg['tables']['Unit']['hdr']; urows = cfg['tables']['Unit']['rows']
uN = uh.index('m_mName'); uID = uh.index('m_ID'); uT = uh.index('m_Type'); uQ = uh.index('m_Quality'); uP = uh.index('m_Profession')
oldname = {}
for r in urows: oldname[r[uID]] = (r[uT], r[uQ], r[uP], r[uN])
print('old runtime names', len(oldname))

print()
print('--- NEW unit ids with attributes ---')
for i in added:
    r = nidx[i]
    print(i, 'type', r.get('m_Type'), 'q', r.get('m_Quality'), 'prof', r.get('m_Profession'),
          'camp', r.get('m_Camp'), 'skin', r.get('m_SkinId'), 'allskin', r.get('m_HeroAllSkin'),
          'minLv', r.get('m_MinLevel'), 'sell', r.get('m_SellPrice'))
print()
print('--- unit attr changes for existing ids (type/quality/prof/camp) ---')
ch = []
for i in sorted(set(nidx) & set(oidx)):
    a, b = oidx[i], nidx[i]
    if (a.get('m_Type'),a.get('m_Quality'),a.get('m_Profession'),a.get('m_Camp')) != (b.get('m_Type'),b.get('m_Quality'),b.get('m_Profession'),b.get('m_Camp')):
        ch.append((i, (a.get('m_Type'),a.get('m_Quality'),a.get('m_Profession'),a.get('m_Camp')),
                       (b.get('m_Type'),b.get('m_Quality'),b.get('m_Profession'),b.get('m_Camp'))))
print(len(ch))
for c in ch[:40]: print('  ', c, oldname.get(c[0],('?','?','?','?'))[3])
