# -*- coding: utf-8 -*-
import os, sys, struct, json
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
# 新端 1.6.54 里 2366 从 type2 转 type1，找 2346/2366/2371 三个新上线的名字
# 它们的魂石名在语言表里：'埃瑟里昂魂石' / '梅莉萨拉魂石' 等
for k, v in cn.items():
    if isinstance(v, str) and v.endswith('魂石') and len(v) <= 12:
        print(k, repr(v), '|', repr(en.get(k)))