# -*- coding: utf-8 -*-
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"

# 1) 新端原表 vs 我们回灌后的 Skin 行（2439 / 2901-2903）
def skin_rows(path, fj):
    delim.FIELDS_JSON = fj
    env = UnityPy.load(path)
    raw = None
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read()
        if str(getattr(d,'m_Name','')) != 'Skin': continue
        sc = d.m_Script
        raw = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
        break
    t = delim.parse_table(raw, name='Skin', decode=True)
    return {t['dict'][i]['key'][0]: r for i, r in enumerate(t['rows'])}

NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\Document.unity3d'
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\Document.unity3d'
n = skin_rows(NEW, r'D:\Yx\WOR\_docs\cdat_fields154.json')
o = skin_rows(OURS, r'D:\Yx\WOR\_docs\cdat_fields.json')
for sid in (2439100, 2380100, 2377100, 2901000, 2902000, 2903000):
    a = n.get(sid) or {}
    b = o.get(sid) or {}
    print(sid, 'NEW head', repr(a.get('m_HeroHead')), '| OURS head', repr(b.get('m_HeroHead')))