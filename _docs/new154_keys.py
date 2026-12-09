# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
OLD = r'D:\Yx\WOR\_docs\muf'; NEW = r'D:\Yx\WOR\_docs\new154\muf'

def keys_of(d, name):
    p = os.path.join(d, name + '.bytes')
    if not os.path.exists(p): return None
    t = delim.parse_table(open(p,'rb').read(), name=name, decode=False)
    return [e['key'][0] for e in t['dict']], t

for nm in ('Chapter','Stage','Lottery','Skin','Item','DLCConfig','Func','Shop'):
    o = keys_of(OLD, nm); n = keys_of(NEW, nm)
    if not o or not n: print(nm, 'missing'); continue
    ok, tk = o; nk, tn = n
    so, sn = set(ok), set(nk)
    add = sorted(sn - so); rem = sorted(so - sn)
    print('===', nm, 'old', len(ok), 'new', len(nk), '+%d -%d' % (len(add), len(rem)))
    print('   added', add[:60])
    if rem: print('   removed', rem[:40])
