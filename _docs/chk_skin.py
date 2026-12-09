# -*- coding: utf-8 -*-
import os, sys
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
BASE = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document'
env = UnityPy.load(os.path.join(BASE, 'Document.unity3d'))
tabs = {}
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); nm = str(getattr(d,'m_Name',''))
    sc = d.m_Script
    tabs[nm] = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
sk = delim.parse_table(tabs['Skin'], name='Skin', decode=True)
print('Skin rows', len(sk['rows']), 'reason', sk['reason'][:40])
keys = [sk['dict'][i]['key'] for i in range(len(sk['rows']))]
idx = {k[0]: r for k, r in zip(keys, sk['rows'])}
hdr = [f['name'] for f in sk['schema']]
print('hdr', hdr[:10])
for sid in (2439100, 2380100, 2377100, 2336100):
    r = idx.get(sid)
    if not r: print(sid, 'MISSING'); continue
    print(sid, {k: r.get(k) for k in ('m_SkinType','m_ID','m_SkinQuality','m_ItemId','m_Lmodel','m_HeroHead','m_HeroBust') if k in r})