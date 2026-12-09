# -*- coding: utf-8 -*-
import UnityPy, os
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
DOC = r'D:\\Yx\\WOR\\Watcher of Realms_Data\\StreamingAssets\\Document'
for tag, p in (('BAK', os.path.join(DOC,'ExLanguageCN_0.unity3d.bak154ex')),
               ('NOW', os.path.join(DOC,'ExLanguageCN_0.unity3d'))):
    env = UnityPy.load(p)
    objs = []
    for o in env.objects:
        d = None
        try:
            d = o.read()
        except Exception:
            pass
        objs.append((o.type.name, str(getattr(d,'m_Name','') if d else ''), o.path_id))
    print(tag, 'objects', len(objs), 'size', os.path.getsize(p))
    for t,n,pid in objs:
        print('   ', t, repr(n), pid)