# -*- coding: utf-8 -*-
import os, sys, struct, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import muf_encode as E, delim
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
cn = lang_map(os.path.join(BASE, 'AllLanguageCN.unity3d'))
en = lang_map(os.path.join(BASE, 'AllLanguageEN.unity3d'))
# 短名字，含 骷/骨
for kw in ('骷','骨','骸'):
    hits = sorted({(v, cn.get(k)) for k, v in en.items() if isinstance(v,str) and 1 < len(v) < 20 and kw in str(cn.get(k))})
    print('##', kw, len(hits))
    for e_, c_ in hits[:25]: print('   ', repr(e_), '->', repr(c_))