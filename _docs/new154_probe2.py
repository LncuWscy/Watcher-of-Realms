# -*- coding: utf-8 -*-
import os, sys, json, io
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
NEW = r'D:\Yx\WOR\_docs\new154\muf'
n=delim.parse_table(open(os.path.join(NEW,'Unit.bytes'),'rb').read(), name='Unit', decode=True)
print('dict type', type(n['dict']), 'len', len(n['dict']))
print(list(n['dict'].items())[:3] if isinstance(n['dict'],dict) else n['dict'][:3])
print('dict_key_types', n['dict_key_types'])
print('row_count', n['row_count'], 'rows', len(n['rows']))
