# -*- coding: utf-8 -*-
"""用回灌后的 Document.unity3d 重建 cfg469.json（GM 面板与服务端的表基座）。

  · 主键值取 delim 的 dict[i]['key']；
  · 非主键字段取行字典；m_m* 不落盘 → 用旧 cfg469 按主键回填；
  · 旧 hdr 一个字段都不丢，新端多出来的字段追加在尾部。
"""
import json, io, os, sys
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"

SA = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
CFG = r'D:\Yx\WOR\WOR_Offline\server\cfg469.json'
OUT = r'D:\Yx\WOR\WOR_Offline\server\cfg469_154.json'

env = UnityPy.load(os.path.join(SA, 'Document', 'Document.unity3d'))
tabs = {}
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); nm = str(getattr(d, 'm_Name', ''))
    sc = d.m_Script
    tabs[nm] = sc.encode('utf-8', 'surrogateescape') if isinstance(sc, str) else bytes(sc)

doc = json.load(io.open(CFG, encoding='utf-8'))
out_tables = {}
report = []

for nm in sorted(doc['tables']):
    old = doc['tables'][nm]
    ohdr, orows = old['hdr'], old['rows']
    if nm not in tabs:
        out_tables[nm] = old
        report.append((nm, len(orows), len(orows), 'bundle missing'))
        continue
    t = delim.parse_table(tabs[nm], name=nm, decode=True)
    if not t['rows']:
        out_tables[nm] = old
        report.append((nm, len(orows), len(orows), 'decode fail ' + (t['reason'] or '')[:36]))
        continue

    nkeys = len(t['dict_key_types'])
    keynames = ohdr[:nkeys]
    fields = [f['name'] for f in t['schema']]
    fset = set(fields)
    old_col = {name: i for i, name in enumerate(ohdr)}
    old_idx = {}
    for r in orows:
        old_idx[tuple(r[:nkeys])] = r

    hdr = list(ohdr) + [f for f in fields if f not in old_col]
    rows = []
    for i, r in enumerate(t['rows']):
        key = tuple(t['dict'][i]['key'])
        base = old_idx.get(key)
        rec = []
        for j, name in enumerate(hdr):
            if j < nkeys:
                rec.append(key[j] if j < len(key) else None)
                continue
            if name in fset:
                v = r.get(name)
                if v is None and name.startswith('m_m') and base is not None and name in old_col:
                    v = base[old_col[name]]
            else:
                v = base[old_col[name]] if (base is not None and name in old_col) else None
            rec.append(v)
        rows.append(rec)
    out_tables[nm] = {'hdr': hdr, 'rows': rows}
    report.append((nm, len(orows), len(rows), '%d keys, hdr %d' % (nkeys, len(hdr))))

new_doc = {'meta': dict(doc.get('meta', {})), 'tables': out_tables}
new_doc['meta']['rebuilt_from'] = 'Document.unity3d @ 1.6.54 backport'
new_doc['meta']['rebuilt_at'] = '2026-12-06'
json.dump(new_doc, io.open(OUT, 'w', encoding='utf-8'), ensure_ascii=False)
print('wrote', OUT, os.path.getsize(OUT))
for nm, a, b, note in report:
    print('%-22s %-7d -> %-7d %s' % (nm, a, b, note))