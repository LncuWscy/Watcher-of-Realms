# -*- coding: utf-8 -*-
import sys, struct, io
sys.path.insert(0, 'D:/Yx/WOR/WOR_Offline/server')
import muf_encode as E, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
DOC = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document'
env = UnityPy.load(DOC + r'\AllLanguageCN.unity3d')
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); sc = d.m_Script
    b = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
    break
lay = E.parse_layout(b)
pool = lay['pool']
# 2369 已知真值（从游戏里 dump 出来的）
txt = io.open(r'D:\Yx\WOR\_docs\skill2369.txt', encoding='utf-8').read()
rows = [l.split('|') for l in txt.splitlines() if l.count('|') >= 5]
seen = {}
for r in rows:
    sid, lv, name, desc, sd, bn = r[0], r[1], r[2], r[3], r[4], r[5]
    if lv != '1': continue
    for label, val in (('name', name), ('desc', desc), ('sd', sd)):
        if not val or val in seen: continue
        idxs = [i for i, s in enumerate(pool) if s == val]
        seen[val] = idxs
        print('%s %s.%s -> pool %s' % (sid, label, sid, idxs[:3]))
