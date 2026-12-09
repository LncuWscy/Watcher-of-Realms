# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
def loadtabs(root):
    env = UnityPy.load(os.path.join(root, 'Document', 'Document.unity3d'))
    out = {}
    for o in env.objects:
        if o.type.name != 'TextAsset':
            continue
        d = o.read()
        nm = str(getattr(d, 'm_Name', ''))
        sc = d.m_Script
        out[nm] = sc.encode('utf-8','surrogateescape') if isinstance(sc, str) else bytes(sc)
    return out
IDS = (2439, 2377, 2380, 2422)
for tag, root in (('OURS', OURS), ('NEW', NEW)):
    tabs = loadtabs(root)
    t = delim.parse_table(tabs['Unit'], name='Unit', decode=True)
    print('===', tag, 'rows', len(t['rows'] or []))
    sch = t['schema'] or []
    mm = [f['name'] for f in sch if f['name'].startswith('m_m')]
    print('  m_m fields', mm)
    idx = {t['dict'][i]['key'][0]: r for i, r in enumerate(t['rows'])}
    for bid in IDS:
        r = idx.get(bid) or {}
        print('  ', bid, {k: r.get(k) for k in mm if r.get(k) not in (None, '', 0)})