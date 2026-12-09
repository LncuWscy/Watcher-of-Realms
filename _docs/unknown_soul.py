# -*- coding: utf-8 -*-
import os, sys, struct
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import muf_encode as E
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
def lang_map(p):
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); sc = d.m_Script
        b = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
        break
    lay = E.parse_layout(b)
    per = lay['dbs'] // lay['ec']
    ents = []
    for i in range(lay['ec']):
        k, off = struct.unpack_from('<II', b, lay['C'] + 8 + per*i)
        ents.append((off, k))
    ents.sort()
    out = {}
    for j, (off, k) in enumerate(ents):
        end = ents[j+1][0] if j+1 < len(ents) else lay['C']
        if end - off != 4: continue
        idx = struct.unpack_from('<I', b, off)[0]
        out[k] = lay['pool'][idx] if idx < len(lay['pool']) else None
    return out
BASE = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document'
cn = lang_map(os.path.join(BASE, 'AllLanguageCN.unity3d'))
en = lang_map(os.path.join(BASE, 'AllLanguageEN.unity3d'))
# 2366 的魂石名：'xxx魂石' 里尚未出现在我们已知英雄列表的
known = set()
import json, io
cfg = json.load(io.open(r'D:\Yx\WOR\WOR_Offline\server\cfg469.json', encoding='utf-8'))
u = cfg['tables']['Unit']; h = u['hdr']
iN = h.index('m_mName')
for r in u['rows']:
    v = r[iN]
    if isinstance(v, str) and v and set(v.strip()) != {'*'}:
        known.add(v.strip())
print('known hero names', len(known))
# 找魂石名对应的英雄名
cand = []
for k, v in cn.items():
    if not isinstance(v, str): continue
    if v.endswith('魂石') and len(v) <= 12:
        hero = v[:-2]
        if hero not in known:
            cand.append((hero, en.get(k)))
for c in sorted(set(cand)):
    print('  ', c[0], '|', c[1])