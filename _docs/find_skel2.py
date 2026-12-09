# -*- coding: utf-8 -*-
import os, sys, struct
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import muf_encode as E
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
def grab(p):
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); sc = d.m_Script
        return (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))
def lang_map(p):
    b = grab(p)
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
en = lang_map(os.path.join(BASE, 'AllLanguageEN.unity3d'))
cn = lang_map(os.path.join(BASE, 'AllLanguageCN.unity3d'))
# 找 'Skeleton' 相关的英雄名（2901/2902/2903 是 type1 骷髅）
for k, v in sorted(en.items(), key=lambda x: str(x[1])):
    if not isinstance(v, str): continue
    if 2 <= len(v) <= 24 and ('Skeleton' in v or 'Bone' in v) and cn.get(k) and any(c in str(cn[k]) for c in '骷髅骨'):
        print(k, repr(v), '->', repr(cn[k]))