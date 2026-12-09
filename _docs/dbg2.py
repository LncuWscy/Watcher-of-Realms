# -*- coding: utf-8 -*-
import os, sys, struct
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import muf_encode as E
for nm in ('Unit','Item','Chapter','Func'):
    b = open(os.path.join(r'D:\Yx\WOR\_docs\muf', nm+'.bytes'),'rb').read()
    lay = E.parse_layout(b)
    nk = (lay['dbs']//lay['ec']//4)-1 if lay['ec'] else 0
    out, delta = E.rebuild(b, lay, [], [], nk)
    print(nm, 'delta', delta, 'same', out==b, 'len', len(b), len(out))
    if out!=b:
        for i in range(min(len(b),len(out))):
            if b[i]!=out[i]:
                print('  first diff', i, 'old', b[i-8:i+8].hex(), 'new', out[i-8:i+8].hex())
                break
        # check dict area
        print('  old C', lay['C'], 'dict head', b[lay['C']:lay['C']+16].hex())
        C2 = len(out) - (lay['dbs']+8)
        print('  new C', C2, 'dict head', out[C2:C2+16].hex())
