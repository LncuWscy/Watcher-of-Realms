# -*- coding: utf-8 -*-
"""往返闸：只重建「用旧行重建后能与原文件逐字节相同」的表。

ShowMessage 这类 flag=3 表 delim 解不干净（行里是池下标但池为空），
重建会写出越界下标，客户端 ParseElement 直接崩。往返比对能一次筛掉。
"""
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim, muf_encode as E, muf_encode_varlen as V, muf_rowencode as R

OLD = r'D:\Yx\WOR\_docs\muf.bak-pre154'
FJ = r'D:\Yx\WOR\_docs\cdat_fields.json'

def roundtrip_ok(nm):
    delim.FIELDS_JSON = FJ
    p = os.path.join(OLD, nm + '.bytes')
    b = open(p, 'rb').read()
    t = delim.parse_table(b, name=nm, decode=True)
    if not t['rows']:
        return False, 'decode fail: ' + (t['reason'] or '')[:40]
    osch = delim.build_schema(delim.fields_for(nm)[0], len(t['dict_key_types']))
    onames = [s[2] for s in osch]
    lay = E.parse_layout(b)
    pool = list(lay['pool'])
    pindex = {}
    for i, s in enumerate(pool): pindex.setdefault(s, i)
    added = []
    def pid(s):
        if s is None or s == '': return pindex.get('', 0xFFFFFFFF)
        if s not in pindex:
            pindex[s] = len(pool); pool.append(s); added.append(s)
        return pindex[s]
    rows = []
    for i, r in enumerate(t['rows']):
        key = list(t['dict'][i]['key'])
        vals = {fn: r.get(fn) for fn in onames}
        for (off, ty, fn, kind, sub) in osch:
            v = vals.get(fn)
            if kind == 'poolstr' and isinstance(v, str): pid(v)
            elif kind == 'pstrarr' and isinstance(v, list):
                for x in v:
                    if isinstance(x, str): pid(x)
            elif kind == 'pstrarr2' and isinstance(v, list):
                for z in v:
                    for x in (z or []):
                        if isinstance(x, str): pid(x)
        rows.append((key, R.encode_row(osch, vals, pindex)))
    if t.get('dict_mode') == 'varlen':
        out = V.build_fresh_varlen(b, lay, rows, added, t['dict_key_types'])
    else:
        out = E.build_fresh(b, lay, rows, added, len(t['dict_key_types']))
    if out == b:
        return True, ''
    return False, 'roundtrip differ len %d vs %d' % (len(out), len(b))

if __name__ == '__main__':
    names = sorted(f[:-6] for f in os.listdir(OLD) if f.endswith('.bytes'))
    ok, bad = [], []
    for nm in names:
        try:
            r = roundtrip_ok(nm)
        except Exception as e:
            bad.append((nm, type(e).__name__ + ': ' + str(e)[:50])); continue
        (ok if r[0] else bad).append((nm, r[1]))
    print('roundtrip OK %d, FAIL %d' % (len(ok), len(bad)))
    for nm, why in bad[:30]: print('  FAIL', nm, why)
    json.dump({'ok': [n for n, _ in ok], 'bad': bad},
              open(r'D:\Yx\WOR\_docs\roundtrip_gate.json', 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)