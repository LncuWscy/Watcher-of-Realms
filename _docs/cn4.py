# -*- coding: utf-8 -*-
import sys, struct, io
sys.path.insert(0, 'D:/Yx/WOR/WOR_Offline/server')
import muf_encode as E, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
DOC = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document'
env = UnityPy.load(DOC + r'\AllLanguageCN.unity3d')
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); sc = d.m_Script
    b = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
    break
lay = E.parse_layout(b)
pool = lay['pool']
out = []
for i in range(44455, 44605):
    out.append('%d\t%s' % (i, pool[i] or ''))
io.open(r'D:\Yx\WOR\_docs\cn4_full.txt','w',encoding='utf-8').write('\n'.join(out))
print('rows', len(out))
