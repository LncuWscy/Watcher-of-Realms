# -*- coding: utf-8 -*-
import os, sys, struct
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import muf_encode as E
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
def grab(p):
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); sc = d.m_Script
        return (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))
def lang_map(p):
    b = grab(p)
    lay = E.parse_layout(b)
    per = lay['dbs'] // lay['ec']
    ents = []
    for i in range(lay['ec']):
        k, off = struct.unpack_from('<II', b, lay['C'] + 8 + per*i)
        ents.append((off, k))
    ents.sort()
    out = {}
    for j, (off, k) in enumerate(ents):
        end = ents[j+1][0] if j+1 < len(ents) else lay['C']
        if end - off != 4: continue
        idx = struct.unpack_from('<I', b, off)[0]
        out[k] = lay['pool'][idx] if idx < len(lay['pool']) else None
    return out
BASE = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document'
cn = lang_map(os.path.join(BASE, 'AllLanguageCN.unity3d'))
en = lang_map(os.path.join(BASE, 'AllLanguageEN.unity3d'))
# 2901/2902/2903 是 3/4/5 星骷髅战士，找对应名字
for kw in ('骷髅','Skeleton'):
    pass
names = sorted({(str(cn.get(k)), str(v)) for k, v in en.items() if isinstance(v, str) and isinstance(cn.get(k), str) and 2 <= len(v) <= 24})
for c, e in names:
    if c in ('骷洛维兹',) or '迦洛克' in c or '洛克什' in c: continue
    if any(x in c for x in ('骷髅','骸骨')) and any(y in e for y in ('Skeleton','Bone','Undead')):
        print(repr(c), '<-', repr(e))