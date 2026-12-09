# -*- coding: utf-8 -*-
import os, sys, json, io
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"

def grab(bundle):
    env = UnityPy.load(bundle)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d=o.read()
        sc=getattr(d,'m_Script',None)
        raw = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
        return str(getattr(d,'m_Name','') or ''), raw
    return None, None

for tag, path in (('OLD', r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d'),
                  ('NEW', r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d')):
    nm, raw = grab(path)
    t = delim.parse_table(raw, name='AllLanguage', decode=True)
    print(tag, nm, len(raw), 'keys', sorted(t.keys()))
    print('  rows', len(t.get('rows') or []), 'reason', t.get('reason'), 'row_count', t.get('row_count'), 'pool', len(t.get('pool') or []))
    d0 = (t.get('dict') or [])[:2]
    print('  dict0', json.dumps(d0, ensure_ascii=False)[:300])
