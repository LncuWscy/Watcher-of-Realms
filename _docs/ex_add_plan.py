
# -*- coding: utf-8 -*-
"""统计：把 4 个打码英雄的文本键从 AllLanguageCN 复制进 ExLanguageCN_0 的规模。"""
import sys, struct
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import muf_encode as E, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"

def raw_of(p):
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); sc = d.m_Script
        return d.m_Name, (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))

def load(p):
    name, b = raw_of(p)
    lay = E.parse_layout(b)
    C, per = lay['C'], lay['dbs']//lay['ec']
    ents = []
    for i in range(lay['ec']):
        k, off = struct.unpack_from("<II", b, C+8+per*i)
        ents.append((k, off))
    refs = {}
    for k, off in ents:
        if off+4 <= len(b):
            idx = struct.unpack_from("<I", b, off)[0]
            refs.setdefault(idx, []).append(k)
    return b, lay, ents, refs

mb, mlay, ments, mrefs = load(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")
xb, xlay, xents, xrefs = load(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\ExLanguageCN_0.unity3d")
print("main keys", len(ments), "ex keys", len(xents))
print("ex size", len(xb), "ex C", xlay['C'], "dbs", xlay['dbs'], "ec", xlay['ec'], "tail", len(xb)-(xlay['C']+8+xlay['dbs']))

RANGES = [(44457,44516), (44532,44551), (44568,44598)]
exkeys = set(k for k,_ in xents)
sel = []
for lo, hi in RANGES:
    for i in range(lo, hi+1):
        for k in mrefs.get(i, []):
            if k not in exkeys and k not in sel:
                sel.append(k)
print("candidate keys to add:", len(sel))
# 预览部分值
mp = mlay['pool']
for k in sel[:8]:
    for i in range(44457, 44599):
        if k in mrefs.get(i, []):
            print("  key", k, "->", (mp[i] or '')[:50])
            break
