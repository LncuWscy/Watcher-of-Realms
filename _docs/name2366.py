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
print('total', len(cn))
# 搜 2366 的魂石/英雄条目：key 可能就在 ExLanguageCN_0 里，值不在 AllLanguage
for kw in ('瑟芮妮缇','伊希尔卓菈'):
    hits = [(k, v, en.get(k)) for k, v in cn.items() if isinstance(v, str) and kw in v]
    print(kw, len(hits))
    for h in hits[:8]: print('   ', h)