
# -*- coding: utf-8 -*-
import sys, struct
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import muf_encode as E
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
def grab(p):
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); sc = d.m_Script
        return d.m_Name, (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))

def tail_dump(p, tag):
    name,b = grab(p); lay = E.parse_layout(b)
    C,dbs,ec = lay['C'],lay['dbs'],lay['ec']
    ts = C + 8 + dbs
    print("=====", tag, "size", len(b), "tail_start", ts, "tail_len", len(b)-ts)
    if ts+8 > len(b): return
    tdbs, tec = struct.unpack_from("<II", b, ts)
    print("   tdbs", tdbs, "tec", tec, "expect end", ts+8+tdbs, "actual", len(b))
    q = ts+8; end = ts+8+tdbs
    ents=[]
    while q < end and len(ents) < tec:
        # varlen key: length prefix? try u32 length then bytes
        n = struct.unpack_from("<I", b, q)[0]
        if n > 200:
            n = b[q]  # try 1-byte
            q += 1
        else:
            q += 4
        key = b[q:q+n]; q += n
        off = struct.unpack_from("<I", b, q)[0]; q += 4
        ents.append((key.decode("utf-8","replace"), off))
    for k,off in ents:
        raw = b[off:off+40] if off < len(b) else b""
        idx = struct.unpack_from("<I", b, off)[0] if off+4<=len(b) else None
        val = lay['pool'][idx] if idx is not None and idx < len(lay['pool']) else None
        print("   %-40s off=%-9d %s" % (k, off, repr(val)[:70] if val is not None else raw[:20].hex()))
tail_dump(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d","OURS")
tail_dump(r"F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d","NEWEND")
tail_dump(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d.bak154","BAK154")
