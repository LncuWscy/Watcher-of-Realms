# -*- coding: utf-8 -*-
"""最终流水线：只重建「往返自检通过 + schema 兼容」的表，其余保持原样。

两道闸：
  ① roundtrip_gate —— 用旧行重编码必须与原文件逐字节相同（证明编码器理解这张表）；
  ② safety_gate    —— 新端字段顺序/类型/主键必须与旧端一致。
两道都过才重建，否则原文件一个字节都不动。
"""
import os, sys, json, shutil
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
sys.path.insert(0, r'D:\Yx\WOR\_docs')
import delim, muf_encode as E, muf_encode_varlen as V, muf_rowencode as R, muf_coerce as C
import roundtrip_gate as G
import safety_gate as S

ORIG = r'D:\Yx\WOR\_docs\muf.bak-pre154'
NEW  = r'D:\Yx\WOR\_docs\new154\muf'
OUT  = r'D:\Yx\WOR\_docs\backport154'
FJ_OLD = r'D:\Yx\WOR\_docs\cdat_fields.json'
FJ_NEW = r'D:\Yx\WOR\_docs\cdat_fields154.json'


def rebuild(nm):
    delim.FIELDS_JSON = FJ_OLD
    ob = open(os.path.join(ORIG, nm + '.bytes'), 'rb').read()
    ot = delim.parse_table(ob, name=nm, decode=True)
    delim.FIELDS_JSON = FJ_NEW
    nb = open(os.path.join(NEW, nm + '.bytes'), 'rb').read()
    nt = delim.parse_table(nb, name=nm, decode=True)
    if not nt['rows']:
        return None, 'new decode fail'

    delim.FIELDS_JSON = FJ_OLD
    osch = delim.build_schema(delim.fields_for(nm)[0], len(ot['dict_key_types']))
    onames = [s[2] for s in osch]
    nkeys = len(ot['dict_key_types'])

    lay = E.parse_layout(ob)
    pool = list(lay['pool'])
    pindex = {}
    for i, s in enumerate(pool): pindex.setdefault(s, i)
    added = []
    def pid(s):
        if s is None or s == '': return pindex.get('', 0xFFFFFFFF)
        if s not in pindex:
            pindex[s] = len(pool); pool.append(s); added.append(s)
        return pindex[s]

    old_rows = {tuple(ot['dict'][i]['key']): r for i, r in enumerate(ot['rows'])}
    new_map = {tuple(nt['dict'][i]['key']): r for i, r in enumerate(nt['rows'])}

    out_rows = []
    replaced = appended = kept = 0
    for key, nr in new_map.items():
        vals = {fn: C.coerce(kind, sub, nr.get(fn)) for (off, ty, fn, kind, sub) in osch}
        base = old_rows.get(key)
        if base is not None:
            for fn in onames:
                if vals.get(fn) is None and fn.startswith('m_m'):
                    vals[fn] = base.get(fn)
            replaced += 1
        else:
            appended += 1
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
        out_rows.append((list(key), R.encode_row(osch, vals, pindex)))

    for key, r in old_rows.items():
        if key in new_map: continue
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
        out_rows.append((list(key), R.encode_row(osch, vals, pindex)))
        kept += 1

    if ot.get('dict_mode') == 'varlen':
        out = V.build_fresh_varlen(ob, lay, out_rows, added, ot['dict_key_types'])
    else:
        out = E.build_fresh(ob, lay, out_rows, added, nkeys)
    return out, 'replaced %d appended %d kept %d' % (replaced, appended, kept)


def main():
    if os.path.isdir(OUT): shutil.rmtree(OUT)
    os.makedirs(OUT)
    safe, unsafe = S.run()
    unsafe_names = {t for t, _ in unsafe}
    names = sorted(f[:-6] for f in os.listdir(ORIG) if f.endswith('.bytes'))
    done, skipped = [], []
    for nm in names:
        if nm not in os.listdir(NEW).__str__() and not os.path.exists(os.path.join(NEW, nm + '.bytes')):
            skipped.append((nm, 'new missing')); continue
        if nm in unsafe_names:
            skipped.append((nm, 'schema unsafe')); continue
        try:
            ok, why = G.roundtrip_ok(nm)
        except Exception as e:
            skipped.append((nm, 'roundtrip exc ' + str(e)[:40])); continue
        if not ok:
            skipped.append((nm, 'roundtrip fail')); continue
        try:
            out, msg = rebuild(nm)
        except Exception as e:
            skipped.append((nm, 'rebuild exc ' + type(e).__name__ + ': ' + str(e)[:40])); continue
        if out is None:
            skipped.append((nm, msg)); continue
        open(os.path.join(OUT, nm + '.bytes'), 'wb').write(out)
        done.append((nm, msg))
    print('rebuilt %d, skipped %d' % (len(done), len(skipped)))
    from collections import Counter
    print('skip reasons:', dict(Counter(w.split(' ')[0] for _, w in skipped)))
    for nm, msg in done:
        if 'appended 0' not in msg:
            print('  %-24s %s' % (nm, msg))


if __name__ == '__main__':
    main()