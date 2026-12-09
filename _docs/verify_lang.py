# -*- coding: utf-8 -*-
import os, sys, struct
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import muf_encode as E

def read_lang(p):
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); sc = d.m_Script
        return (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))

for tag, p in (('SRC', r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d'),
               ('OUT', r'D:\Yx\WOR\_docs\build154\AllLanguageCN.unity3d')):
    b = read_lang(p)
    lay = E.parse_layout(b)
    per = lay['dbs']//lay['ec']
    vals = {}
    ents = []
    for i in range(lay['ec']):
        k, off = struct.unpack_from('<II', b, lay['C']+8+per*i)
        ents.append((off,k))
    ents.sort()
    for j,(off,k) in enumerate(ents):
        end = ents[j+1][0] if j+1<len(ents) else lay['C']
        if end-off != 4: continue
        idx = struct.unpack_from('<I', b, off)[0]
        vals[k] = lay['pool'][idx] if idx < len(lay['pool']) else None
    print('%s len=%d keys=%d 3843217805=%r' % (tag, len(b), len(vals), vals.get(3843217805)))
