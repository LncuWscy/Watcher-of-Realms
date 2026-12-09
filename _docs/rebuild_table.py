# -*- coding: utf-8 -*-
"""整表重建：用新端行覆盖同名主键，保留旧端独有行，可强制改字段。

与 backport154 的区别：那个只追加新行，这个会替换已有行的内容。
"""
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim, muf_encode as E, muf_encode_varlen as V, muf_rowencode as R, muf_coerce as C

OLD_DIR = r'D:\Yx\WOR\_docs\muf.bak-pre154'
NEW_DIR = r'D:\Yx\WOR\_docs\new154\muf'
OUT_DIR = r'D:\Yx\WOR\_docs\backport154'
FJ_OLD = r'D:\Yx\WOR\_docs\cdat_fields.json'
FJ_NEW = r'D:\Yx\WOR\_docs\cdat_fields154.json'


def rebuild_table(nm, overrides=None, drop_keys=None):
    """overrides = {key_tuple: {field: value}}"""
    delim.FIELDS_JSON = FJ_OLD
    ob = open(os.path.join(OLD_DIR, nm + '.bytes'), 'rb').read()
    ot = delim.parse_table(ob, name=nm, decode=True)
    delim.FIELDS_JSON = FJ_NEW
    nb = open(os.path.join(NEW_DIR, nm + '.bytes'), 'rb').read()
    nt = delim.parse_table(nb, name=nm, decode=True)
    if not ot['rows'] or not nt['rows']:
        return None, 'decode fail old=%s new=%s' % (bool(ot['rows']), bool(nt['rows']))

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

    # 旧行：{key: rowdict}
    old_rows = {}
    for i, r in enumerate(ot['rows']):
        old_rows[tuple(ot['dict'][i]['key'])] = r
    # 新行
    new_rows_map = {}
    for i, r in enumerate(nt['rows']):
        new_rows_map[tuple(nt['dict'][i]['key'])] = r

    out_rows = []
    replaced = appended = kept = 0
    for key, nr in new_rows_map.items():
        if drop_keys and key in drop_keys:
            continue
        vals = {fn: C.coerce(kind, sub, nr.get(fn)) for (off, ty, fn, kind, sub) in osch}
        base = old_rows.get(key)
        if base is not None:
            for fn in onames:
                if vals.get(fn) is None and fn.startswith('m_m'):
                    vals[fn] = base.get(fn)
            replaced += 1
        else:
            appended += 1
        if overrides and key in overrides:
            vals.update(overrides[key])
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

    # 旧端独有行：原样保留
    for key, r in old_rows.items():
        if key in new_rows_map: continue
        if drop_keys and key in drop_keys: continue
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
    os.makedirs(OUT_DIR, exist_ok=True)
    open(os.path.join(OUT_DIR, nm + '.bytes'), 'wb').write(out)
    return len(out), 'replaced %d appended %d kept %d pool+%d bytes %d->%d' % (
        replaced, appended, kept, len(added), len(ob), len(out))


if __name__ == '__main__':
    import argparse
    print(rebuild_table('Unit'))