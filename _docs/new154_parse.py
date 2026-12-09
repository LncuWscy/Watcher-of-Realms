# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
OLD=r'D:\Yx\WOR\_docs\muf'; NEW=r'D:\Yx\WOR\_docs\new154\muf'
def stat(d):
    out={}
    for f in sorted(os.listdir(d)):
        if not f.endswith('.bytes'): continue
        nm=f[:-6]
        try:
            t=delim.parse_table(open(os.path.join(d,f),'rb').read(), name=nm, decode=True)
        except Exception as e:
            out[nm]=('EXC', str(e)[:50]); continue
        if t['rows']:
            out[nm]=('OK', len(t['rows']))
        else:
            out[nm]=('FAIL', (t.get('reason') or '')[:70])
    return out
o=stat(OLD); n=stat(NEW)
bad_new=[(k,v) for k,v in n.items() if v[0]!='OK']
print('NEW parse failures: %d / %d' % (len(bad_new), len(n)))
for k,v in bad_new: print('  ', k, v[0], v[1])
print()
bad_old=[(k,v) for k,v in o.items() if v[0]!='OK']
print('OLD parse failures: %d / %d' % (len(bad_old), len(o)))
for k,v in bad_old: print('  ', k, v[0], v[1])
