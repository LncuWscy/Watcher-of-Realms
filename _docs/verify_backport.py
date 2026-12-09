# -*- coding: utf-8 -*-
import os, sys
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
B = r'D:\Yx\WOR\_docs\backport154'
ok = bad = 0
fails = []
for f in sorted(os.listdir(B)):
    if not f.endswith('.bytes'): continue
    nm = f[:-6]
    try:
        t = delim.parse_table(open(os.path.join(B, f),'rb').read(), name=nm, decode=True)
    except Exception as e:
        bad += 1; fails.append((nm, 'EXC ' + str(e)[:40])); continue
    if t['rows']: ok += 1
    else: bad += 1; fails.append((nm, (t['reason'] or '')[:50]))
print('decoded ok=%d fail=%d' % (ok, bad))
for nm, r in fails[:25]: print('  ', nm, r)