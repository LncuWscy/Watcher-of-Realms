# -*- coding: utf-8 -*-
import os, sys, json, io
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim

OLD = r'D:\Yx\WOR\_docs\muf'
NEW = r'D:\Yx\WOR\_docs\new154\muf'

def stats(d):
    out = {}
    for f in os.listdir(d):
        if not f.endswith('.bytes'): continue
        b = open(os.path.join(d,f),'rb').read()
        try:
            h = delim.parse_table(b, decode=False)
            out[f[:-6]] = dict(rows=h.get('row_count') or 0, size=len(b),
                               keys=h.get('keytypes'), ncols=h.get('ncols'))
        except Exception as e:
            out[f[:-6]] = dict(rows=-1, size=len(b), err=str(e)[:80])
    return out

o = stats(OLD); n = stats(NEW)
json.dump({'old':o,'new':n}, io.open(r'D:\Yx\WOR\_docs\new154\tablestats.json','w',encoding='utf-8'), ensure_ascii=False)
print('old tables', len(o), 'new tables', len(n))
diffs=[]
for k in sorted(set(o)|set(n)):
    ro = o.get(k,{}).get('rows'); rn = n.get(k,{}).get('rows')
    if ro != rn:
        diffs.append((k, ro, rn, o.get(k,{}).get('size'), n.get(k,{}).get('size')))
print('row-count differs:', len(diffs))
for d in diffs[:200]:
    print('%-38s old=%-6s new=%-6s size %s -> %s' % d)
