# -*- coding: utf-8 -*-
import os, sys
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
def load(path, fj):
    delim.FIELDS_JSON = fj
    t = delim.parse_table(open(path,'rb').read(), name='Unit', decode=True)
    keys = [t['dict'][i]['key'][0] for i in range(len(t['rows']))]
    out = {}
    for k, r in zip(keys, t['rows']):
        out[k] = r
    return out
new = load(r'D:\Yx\WOR\_docs\new154\muf\Unit.bytes', r'D:\Yx\WOR\_docs\cdat_fields154.json')
reb = load(r'D:\Yx\WOR\_docs\backport154\Unit.bytes', r'D:\Yx\WOR\_docs\cdat_fields.json')
for b in (2336, 2346, 2366, 2371, 2376, 2383):
    print(b, 'new type', new.get(b,{}).get('m_Type'), '| rebuilt type', reb.get(b,{}).get('m_Type'))