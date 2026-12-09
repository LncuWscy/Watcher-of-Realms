# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim, muf_encode as E, muf_rowencode as R
OLD = r'D:\Yx\WOR\_docs\muf'
for nm in ('Unit','Item','Chapter','Lottery','Shop','Func','Stage','Skin','Skill','StageWave'):
    b = open(os.path.join(OLD, nm+'.bytes'),'rb').read()
    t = delim.parse_table(b, name=nm, decode=True)
    if not t['rows']: print(nm,'decode fail', t['reason'][:40]); continue
    sch = delim.build_schema(delim.fields_for(nm)[0], len(t['dict_key_types']))
    lay = E.parse_layout(b)
    pool_index = {}
    for i,s in enumerate(lay['pool']):
        pool_index.setdefault(s, i)
    ents = {tuple(e['key']): e for e in t['dict']}
    ok = bad = 0
    first_bad = None
    for row in t['rows']:
        key = tuple(row[k] for k in (t['dict_key_types'] and [f['name'] for f in [] ] or []))
        # 用 dict 反查 key：delim 把主键名放进 row
        keynames = [k for k in row if k not in {s[2] for s in sch}]
        kt = tuple(row[k] for k in keynames)
        e = ents.get(kt)
        if e is None: bad += 1; continue
        raw = b[e['off']:e['end']]
        try:
            enc = R.encode_row(sch, row, pool_index)
        except Exception as ex:
            if first_bad is None: first_bad = (kt, 'ENC '+str(ex)[:60])
            bad += 1; continue
        if enc == raw: ok += 1
        else:
            if first_bad is None:
                first_bad = (kt, 'len %d vs %d' % (len(enc), len(raw)), enc[:40].hex(), raw[:40].hex())
            bad += 1
    print('%-12s rows=%-6d reencode ok=%-6d bad=%-5d %s' % (nm, len(t['rows']), ok, bad, first_bad if first_bad else ''))
