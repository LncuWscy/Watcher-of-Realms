# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
sys.path.insert(0, r'D:\Yx\WOR\_docs')
import backport154 as B
OLD = r'D:\Yx\WOR\_docs\muf'; NEW = r'D:\Yx\WOR\_docs\new154\muf'
common = sorted({f[:-6] for f in os.listdir(OLD) if f.endswith('.bytes')} &
                {f[:-6] for f in os.listdir(NEW) if f.endswith('.bytes')})
rows=[]; errs=[]
for nm in common:
    try:
        r = B.backport(nm, dry=True)
    except Exception as e:
        errs.append((nm, type(e).__name__ + ': ' + str(e)[:70])); continue
    if r[0] == 'DRY' and 'add 0 rows' not in r[2]:
        rows.append((nm, r[2]))
print('tables with new rows:', len(rows), ' errors:', len(errs))
for nm,msg in rows: print('  %-28s %s' % (nm, msg))
print()
print('--- errors ---')
for nm,e in errs[:20]: print('  ', nm, e)
