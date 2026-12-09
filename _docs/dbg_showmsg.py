# -*- coding: utf-8 -*-
import os, sys, struct
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim, muf_encode as E
P = r'D:\Yx\WOR\_docs\backport154\ShowMessage.bytes'
print('exists', os.path.exists(P))
if os.path.exists(P):
    b = open(P,'rb').read()
    lay = E.parse_layout(b)
    print('len', len(b), 'pool', len(lay['pool']), 'ec', lay['ec'], 'dbs', lay['dbs'], 'flags2', lay['flags2'])
    t = delim.parse_table(b, name='ShowMessage', decode=False)
    print('rows', t['row_count'], 'reason', t['reason'][:60])
    print('keytypes', t.get('dict_key_types'))
    if t['dict']:
        e = t['dict'][0]
        print('first', e, b[e['off']:e['end']].hex())