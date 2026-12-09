# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
def load_tabs(root):
    env = UnityPy.load(os.path.join(root, 'Document', 'Document.unity3d'))
    out = {}
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); nm = str(getattr(d, 'm_Name', ''))
        sc = d.m_Script
        out[nm] = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
    return out
OURS = load_tabs(r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets')
NEW = load_tabs(r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets')
for nm in ('LoadingSet','LoadingGroup'):
    for tag, tabs in (('OURS', OURS), ('NEW', NEW)):
        t = delim.parse_table(tabs[nm], name=nm, decode=True)
        print('===', nm, tag, 'rows', len(t['rows'] or []), 'pool', len(t['pool']))
        for r in (t['rows'] or [])[:8]:
            print('   ', {k: v for k, v in r.items() if not isinstance(v, list)})