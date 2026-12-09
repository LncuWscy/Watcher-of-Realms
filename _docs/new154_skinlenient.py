# -*- coding: utf-8 -*-
import os, sys, json, struct
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
NEW=r'D:\Yx\WOR\_docs\new154\muf'; OLD=r'D:\Yx\WOR\_docs\muf'
def raw(nm,d=NEW):
    return open(os.path.join(d,nm+'.bytes'),'rb').read()
t=delim.parse_table(raw('Skin'), name='Skin', decode=False)
print('Skin keytypes', t['dict_key_types'], 'rows', t['row_count'])
# lenient: decode row body manually using schema
sch=delim.build_schema(delim.fields_for('Skin')[0], len(t['dict_key_types']))
print('schema', [(x[2],x[3]) for x in sch][:8])
b=raw('Skin')
res={}
for e in t['dict']:
    p=e['off']; end=e['end']; rec={}
    ok=True
    for (off,ty,nm2,kind,sub) in sch:
        if p==end: rec[nm2]=delim._default(kind,sub); continue
        v,p2=delim._read_value(b,p,end,kind,sub,t['pool'])
        if p2 is None: ok=False; break
        rec[nm2]=v; p=p2
    if ok and p==end:
        res[e['key'][1]] = rec
print('lenient rows', len(res))
for sid in (24341000,24351000,24321000,2376000,2383000,2390000,26495000,26496000,237111000):
    r=res.get(sid)
    if r: print(sid, 'type', r.get('m_SkinType'), 'q', r.get('m_SkinQuality'), 'attr', str(r.get('m_Attributes'))[:30], 'item', r.get('m_ItemId'))
