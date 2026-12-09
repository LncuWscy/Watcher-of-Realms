
# -*- coding: utf-8 -*-
import sys, struct
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import muf_encode as E, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
def load(p):
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); sc = d.m_Script
        b = (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))
        break
    lay = E.parse_layout(b)
    C,per = lay['C'], lay['dbs']//lay['ec']
    ents=[]
    for i in range(lay['ec']):
        k, off = struct.unpack_from("<II", b, C+8+per*i)
        ents.append((k,off))
    return lay, ents
layc, entc = load(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")
layx, entx = load(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\ExLanguageCN_0.unity3d")
pool = layc['pool']
off2idx = {off: idx for idx, off in enumerate([])}
# 主表：offset -> key；再 offset -> pool idx
idx_of = {}
for k, off in entc:
    idx_of[off] = (k, struct.unpack_from("<I", open(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d","rb").read(), 0)[0] if False else None)
# 直接从 bundle 重取 raw 不现实；改用 lay 的 C 与 pool 边界：offset 处就是池索引
# 由于 parse_layout 不返回 raw，这里改走：主表 key 顺序 == offset 顺序
sortedc = sorted(entc, key=lambda e: e[1])
# 取 offset 处 4 字节需要 raw；重读 bundle
import io
env = UnityPy.load(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); sc = d.m_Script
    raw = (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))
    break
pos2key = {i: k for i,(k,off) in enumerate(sortedc)}
expos = []
for k, off in entx:
    for i,(kk,oo) in enumerate(sortedc):
        if kk == k:
            expos.append(i); break
print("ex key positions count", len(expos))
print("first 20 positions", expos[:20])
# 相邻位置差值
diffs = [expos[i+1]-expos[i] for i in range(len(expos)-1)]
print("diffs", diffs[:40])
