# -*- coding: utf-8 -*-
import os, sys, struct
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import muf_encode as E
ob = open(r'D:\Yx\WOR\_docs\muf\Unit.bytes','rb').read()
lay = E.parse_layout(ob)
print('lay', {k:(v if not isinstance(v,list) else len(v)) for k,v in lay.items()})
print('C', lay['C'], 'data_start', lay['data_start'], 'len', len(ob))
print('C - data_start =', lay['C']-lay['data_start'], 'dbs', lay['dbs'], 'ec', lay['ec'])
print('C+8+dbs =', lay['C']+8+lay['dbs'], 'len', len(ob))
out = open(r'D:\Yx\WOR\_docs\backport154\Unit.bytes','rb').read()
lay2 = E.parse_layout(out)
print()
print('NEW len', len(out), 'C', lay2['C'], 'dbs', lay2['dbs'], 'ec', lay2['ec'], 'flags2', lay2['flags2'])
print('NEW C+8+dbs =', lay2['C']+8+lay2['dbs'])
print('delta', len(out) - (lay2['C']+8+lay2['dbs']))
