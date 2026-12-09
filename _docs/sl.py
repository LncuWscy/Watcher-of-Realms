# -*- coding: utf-8 -*-
import os, sys
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
def tabs(root):
    env = UnityPy.load(os.path.join(root, 'Document', 'Document.unity3d'))
    out = {}
    for o in env.objects:
        if o.type.name != 'TextAsset':
            continue
        d = o.read()
        nm = str(getattr(d, 'm_Name', ''))
        sc = d.m_Script
        out[nm] = sc.encode('utf-8', 'surrogateescape') if isinstance(sc, str) else bytes(sc)
    return out
for tag, root in (('OURS', OURS), ('NEW', NEW)):
    t = tabs(root)
    ls = delim.parse_table(t['LoadingSet'], name='LoadingSet', decode=True)
    sl = delim.parse_table(t['SpecialLoading'], name='SpecialLoading', decode=True)
    print('===', tag, 'LoadingSet', len(ls['rows']), 'SpecialLoading', len(sl['rows']))
    idx = {ls['dict'][i]['key'][0]: r for i, r in enumerate(ls['rows'])}
    print('  id=100 ->', idx.get(100, {}).get('m_LoadingContent'))
    # SpecialLoading 里有没有指向登录的
    for i, r in enumerate(sl['rows'][:5]):
        print('  SL', sl['dict'][i]['key'], r)