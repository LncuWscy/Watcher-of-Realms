# -*- coding: utf-8 -*-
import os, sys, json, struct
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
NEW = r'D:\Yx\WOR\_docs\new154\muf'
for nm in ('UILanguage','LanguageEnumMap','AllLanguageTemplete','MultiLanguage'):
    p = os.path.join(NEW, nm + '.bytes')
    if not os.path.exists(p): print(nm,'missing'); continue
    b = open(p,'rb').read()
    d = delim.parse_table(b, name=nm, decode=False)
    print('===', nm, len(b), 'rows', d['row_count'], 'pool', len(d['pool']), 'flags2', d['flags2'], 'reason', d['reason'])
    print('  pool[:6]', d['pool'][:6])
    print('  dict[:3]', d['dict'][:3])
