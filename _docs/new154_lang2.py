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
        d=o.read(); nm=str(getattr(d,'m_Name','') or '')
        sc=getattr(d,'m_Script',None)
        raw = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
        return nm, raw
    return None, None

for tag, path in (('OLD', r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d'),
                  ('NEW', r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d')):
    nm, raw = grab(path)
    print(tag, nm, len(raw))
    t = delim.parse_table(raw, name='AllLanguage', decode=True)
    print(' rows', len(t['rows']), 'reason', t['reason'], 'keytypes', t['dict_key_types'], 'schema', [(f['name'],f['kind']) for f in (t['schema'] or [])])
    for r in t['rows'][:3]:
        print('  ', json.dumps(r, ensure_ascii=False)[:300])
