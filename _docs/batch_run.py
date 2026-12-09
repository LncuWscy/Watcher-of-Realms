# -*- coding: utf-8 -*-
import os, sys, json, shutil
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
sys.path.insert(0, r'D:\Yx\WOR\_docs')
import backport154 as B
OLD = r'D:\Yx\WOR\_docs\muf'; NEW = r'D:\Yx\WOR\_docs\new154\muf'
common = sorted({f[:-6] for f in os.listdir(OLD) if f.endswith('.bytes')} &
                {f[:-6] for f in os.listdir(NEW) if f.endswith('.bytes')})
done=[]; errs=[]; verify_bad=[]
for nm in common:
    try:
        r = B.backport(nm, dry=True)
    except Exception as e:
        errs.append((nm, 'DRY ' + str(e)[:60])); continue
    if r[0] != 'DRY' or 'add 0 rows' in r[2]: continue
    try:
        rr = B.backport(nm)
    except Exception as e:
        errs.append((nm, 'RUN ' + str(e)[:60])); continue
    if rr[0] != 'OK':
        errs.append((nm, rr[0] + ' ' + rr[2][:60])); continue
    v = B.verify(nm)
    done.append((nm, rr[2], v[2]))
    if 'old_intact' in v[2]:
        a = v[2].split('old_intact=')[1].split(' ')[0]
        x, y = a.split('/')
        if x != y or 'reason=' in v[2] and v[2].split('reason=')[1].strip():
            verify_bad.append((nm, v[2]))
print('backported', len(done), 'errors', len(errs), 'verify_bad', len(verify_bad))
print()
for nm, msg, v in done:
    print('%-26s %s | %s' % (nm, msg, v))
print()
print('--- errors ---')
for nm,e in errs: print('  ', nm, e)
print()
print('--- verify problems ---')
for nm,v in verify_bad: print('  ', nm, v)
