# -*- coding: utf-8 -*-
"""回灌成果总账：列出每张表的增量与最终状态。"""
import os, sys, json
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim

SA = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
env = UnityPy.load(os.path.join(SA, 'Document', 'Document.unity3d'))
tabs = {}
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); nm = str(getattr(d, 'm_Name', ''))
    sc = d.m_Script
    tabs[nm] = sc.encode('utf-8','surrogateescape') if isinstance(sc, str) else bytes(sc)

OLD = r'D:\Yx\WOR\_docs\muf'
rows = []
for nm in sorted(tabs):
    p = os.path.join(OLD, nm + '.bytes')
    if not os.path.exists(p):
        rows.append((nm, 0, None, 'NEW TABLE')); continue
    t = delim.parse_table(tabs[nm], name=nm, decode=False)
    o = delim.parse_table(open(p,'rb').read(), name=nm, decode=False)
    rows.append((nm, o['row_count'], t['row_count'], ''))

added = [(n, a, b) for n, a, b, _ in rows if a is not None and b is not None and b != a]
newtab = [n for n, a, b, tag in rows if tag == 'NEW TABLE']
print('表总数 %d，行数变化 %d 张，新增表 %d 张' % (len(rows), len(added), len(newtab)))
print()
print('--- 行数变化（前 40）---')
for n, a, b in sorted(added, key=lambda x: -(x[2]-x[1]))[:40]:
    print('  %-26s %6d -> %6d  (%+d)' % (n, a, b, b-a))
print()
print('--- 新表（本端未回灌，需新 dll）---')
print(' ', ', '.join(newtab))
json.dump({'changed': added, 'new_tables': newtab},
          open(r'D:\Yx\WOR\_docs\build154\_summary.json','w',encoding='utf-8'),
          ensure_ascii=False, indent=1)
