# -*- coding: utf-8 -*-
import os, sys, json, hashlib
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
OLD = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
k = r'Art\FogOfWarBigMapPlane.unity3d'

def tree_sig(p):
    env = UnityPy.load(p)
    parts = []
    for o in env.objects:
        try:
            d = o.read_typetree()
        except Exception:
            d = None
        parts.append((o.type.name, json.dumps(d, sort_keys=True, default=str)[:4000] if d else ''))
    parts.sort()
    return hashlib.md5(json.dumps(parts, sort_keys=True).encode()).hexdigest()

for k in (r'Art\FogOfWarBigMapPlane.unity3d', r'Art\RushTime.unity3d', r'Art\MoviePlayer.unity3d'):
    a = tree_sig(os.path.join(OLD,k)); b = tree_sig(os.path.join(NEW,k))
    print('%-40s typetree_same=%s' % (k.split('\\')[-1], a==b))
