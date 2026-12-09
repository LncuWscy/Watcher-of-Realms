# -*- coding: utf-8 -*-
import os, sys, json, hashlib
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
# LoadingSet 全表对比，找哪几条指向不同资源
def tabs(root):
    env = UnityPy.load(os.path.join(root, 'Document', 'Document.unity3d'))
    out = {}
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); nm = str(getattr(d, 'm_Name', ''))
        sc = d.m_Script
        out[nm] = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
    return out
o = tabs(OURS); n = tabs(NEW)
to = delim.parse_table(o['LoadingSet'], name='LoadingSet', decode=True)
tn = delim.parse_table(n['LoadingSet'], name='LoadingSet', decode=True)
io = {e['key'][0]: r for e, r in zip(to['dict'], to['rows'])}
inn = {e['key'][0]: r for e, r in zip(tn['dict'], tn['rows'])}
diff = []
for k in sorted(set(io) | set(inn)):
    a = io.get(k) or {}
    b = inn.get(k) or {}
    if a.get('m_LoadingContent') != b.get('m_LoadingContent') or a.get('m_ShowLogo') != b.get('m_ShowLogo'):
        diff.append((k, a.get('m_LoadingContent'), b.get('m_LoadingContent'), a.get('m_ShowLogo'), b.get('m_ShowLogo')))
print('LoadingSet 差异', len(diff))
for d in diff: print('  ', d)