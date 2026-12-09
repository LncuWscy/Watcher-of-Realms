# -*- coding: utf-8 -*-
import os, sys, struct
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import muf_encode as E
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
def lang(root, fn='AllLanguageCN.unity3d'):
    env = UnityPy.load(os.path.join(root, 'Document', fn))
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
for tag, root in (('OURS', r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'),
                  ('NEW', r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets')):
    cn = lang(root)
    for kw in ('泰亚','构建','正在为您'):
        hits = [(k, v) for k, v in cn.items() if isinstance(v, str) and kw in v and len(v) < 40]
        print(tag, kw, len(hits), hits[:5])