# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
def stat(d):
    ok=fail=0; fails=[]
    for f in sorted(os.listdir(d)):
        if not f.endswith('.bytes'): continue
        nm=f[:-6]
        try:
            t=delim.parse_table(open(os.path.join(d,f),'rb').read(), name=nm, decode=True)
        except Exception as e:
            fail+=1; fails.append((nm,'EXC')); continue
        if t['rows']: ok+=1
        else: fail+=1; fails.append((nm, (t.get('reason') or '')[:40]))
    return ok, fail, fails
o=stat(r'D:\Yx\WOR\_docs\muf'); n=stat(r'D:\Yx\WOR\_docs\new154\muf')
print('OLD ok=%d fail=%d  NEW ok=%d fail=%d' % (o[0],o[1],n[0],n[1]))
layout_bad=[f for f in n[2] if '行布局' in f[1] or '字典区' in f[1]]
print('NEW layout-level failures:', len(layout_bad))
for f in layout_bad[:40]: print('   ', f[0], f[1])
print()
print('OLD layout-level failures:', len([f for f in o[2] if '行布局' in f[1] or '字典区' in f[1]]))
