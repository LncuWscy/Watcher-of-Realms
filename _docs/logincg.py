import os, sys
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
for tag, root in (('OURS', r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'),
                  ('NEW', r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets')):
    env = UnityPy.load(os.path.join(root, 'Document', 'Document.unity3d'))
    tabs = {}
    for o in env.objects:
        if o.type.name != 'TextAsset':
            continue
        d = o.read()
        nm = str(getattr(d, 'm_Name', ''))
        sc = d.m_Script
        tabs[nm] = sc.encode('utf-8','surrogateescape') if isinstance(sc, str) else bytes(sc)
    print('===', tag, 'LoginCG' in tabs)
    for nm in ('LoginCG', 'LoginCg'):
        if nm not in tabs:
            continue
        t = delim.parse_table(tabs[nm], name=nm, decode=True)
        print('  rows', len(t['rows'] or []), 'pool', t['pool'][:10])
        for i, r in enumerate((t['rows'] or [])[:6]):
            print('   ', t['dict'][i]['key'], r)