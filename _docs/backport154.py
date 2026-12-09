# -*- coding: utf-8 -*-
"""把新端（1.6.54）的表行回灌进旧端（1.6.39）的表。

原则：旧行一个字节都不动；新行追加在数据区尾部；新字符串追加在池尾部。
新端多出来的字段（m_bError / m_SummonSkin 等）在旧 schema 里不存在，直接丢弃。
"""
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim, muf_encode as E, muf_encode_varlen as V, muf_rowencode as R, muf_coerce as C

OLD_DIR = r'D:\Yx\WOR\_docs\muf'
NEW_DIR = r'D:\Yx\WOR\_docs\new154\muf'
OUT_DIR = r'D:\Yx\WOR\_docs\backport154'
FJ_OLD = r'D:\Yx\WOR\_docs\cdat_fields.json'
FJ_NEW = r'D:\Yx\WOR\_docs\cdat_fields154.json'


def _decode(d, nm, fj):
    delim.FIELDS_JSON = fj
    b = open(os.path.join(d, nm + '.bytes'), 'rb').read()
    return b, delim.parse_table(b, name=nm, decode=True)


def backport(nm, only_ids=None, dry=False, verbose=True):
    ob, ot = _decode(OLD_DIR, nm, FJ_OLD)
    nb, nt = _decode(NEW_DIR, nm, FJ_NEW)
    if not ot['rows']:
        return ('SKIP', nm, 'old decode fail: ' + (ot.get('reason') or '')[:60])
    if not nt['rows']:
        return ('SKIP', nm, 'new decode fail: ' + (nt.get('reason') or '')[:60])

    delim.FIELDS_JSON = FJ_OLD
    osch = delim.build_schema(delim.fields_for(nm)[0], len(ot['dict_key_types']))
    onames = {s[2] for s in osch}
    nkeys = len(ot['dict_key_types'])

    lay = E.parse_layout(ob)
    pool = list(lay['pool'])
    pool_index = {}
    for i, s in enumerate(pool):
        pool_index.setdefault(s, i)
    added_pool = []

    def pid(s):
        if s is None or s == '':
            return pool_index.get('', 0xFFFFFFFF)
        if s not in pool_index:
            pool_index[s] = len(pool)
            pool.append(s)
            added_pool.append(s)
        return pool_index[s]

    old_keys = {tuple(e['key']) for e in ot['dict']}
    new_rows = []
    skipped = 0
    for i, nrow in enumerate(nt['rows']):
        k = tuple(nt['dict'][i]['key'])
        if k in old_keys:
            skipped += 1
            continue
        if only_ids is not None and k[0] not in only_ids:
            continue
        vals = {fn: C.coerce(kind, sub, nrow.get(fn)) for (off, ty, fn, kind, sub) in osch}
        for (off, ty, fn, kind, sub) in osch:
            v = vals.get(fn)
            if kind == 'poolstr' and isinstance(v, str):
                pid(v)
            elif kind == 'pstrarr' and isinstance(v, list):
                for x in v:
                    if isinstance(x, str): pid(x)
            elif kind == 'pstrarr2' and isinstance(v, list):
                for z in v:
                    for x in (z or []):
                        if isinstance(x, str): pid(x)
        new_rows.append((list(k), R.encode_row(osch, vals, pool_index)))

    if dry:
        return ('DRY', nm, 'add %d rows, %d strings (skip %d existing)' % (
            len(new_rows), len(added_pool), skipped))
    if not new_rows:
        return ('NOOP', nm, 'nothing to add (skip %d existing)' % skipped)

    if ot.get('dict_mode') == 'varlen':
        out, delta = V.rebuild_varlen(ob, lay, new_rows, added_pool, ot['dict_key_types'])
    else:
        out, delta = E.rebuild(ob, lay, new_rows, added_pool, nkeys)
    os.makedirs(OUT_DIR, exist_ok=True)
    open(os.path.join(OUT_DIR, nm + '.bytes'), 'wb').write(out)
    msg = 'rows %d->%d (+%d) pool %d->%d (+%d) bytes %d->%d' % (
        len(ot['dict']), len(ot['dict']) + len(new_rows), len(new_rows),
        len(lay['pool']), len(lay['pool']) + len(added_pool), len(added_pool),
        len(ob), len(out))
    return ('OK', nm, msg)


def verify(nm):
    """回读：旧行必须逐字节一致，新行必须能解出来。"""
    ob, ot = _decode(OLD_DIR, nm, FJ_OLD)
    op = os.path.join(OUT_DIR, nm + '.bytes')
    if not os.path.exists(op):
        return ('MISSING', nm, '')
    outb = open(op, 'rb').read()
    delim.FIELDS_JSON = FJ_OLD
    t2 = delim.parse_table(outb, name=nm, decode=True)
    old_map = {tuple(e['key']): (e['off'], e['end']) for e in ot['dict']}
    ok_old = sum(1 for e in t2['dict']
                 if tuple(e['key']) in old_map and
                 outb[e['off']:e['end']] == ob[old_map[tuple(e['key'])][0]:old_map[tuple(e['key'])][1]])
    new_cnt = len(t2['dict']) - len(ot['dict'])
    return ('VERIFY', nm, 'decoded=%d rows old_intact=%d/%d new=%d reason=%s' % (
        len(t2['rows']), ok_old, len(ot['dict']), new_cnt, (t2.get('reason') or '')[:40]))


if __name__ == '__main__':
    mode = sys.argv[1] if len(sys.argv) > 1 else 'dry'
    tables = sys.argv[2:] or ['Unit']
    for nm in tables:
        if mode == 'dry':
            print(backport(nm, dry=True))
        elif mode == 'run':
            print(backport(nm))
        elif mode == 'verify':
            print(verify(nm))
