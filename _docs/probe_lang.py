
# -*- coding: utf-8 -*-
import sys, struct, os
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import muf_encode as E
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"

def grab(p):
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); sc = d.m_Script
        return (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))

def dump(tag, p):
    b = grab(p)
    lay = E.parse_layout(b)
    C, dbs, ec = lay['C'], lay['dbs'], lay['ec']
    per = dbs//ec
    tail_start = C + 8 + dbs
    print("=== %s size=%d pool=%d flags2=%d C=%d dbs=%d ec=%d per=%d data_start=%d extra=%d tail_start=%d tail_len=%d" % (
        tag, len(b), len(lay['pool']), lay['flags2'], C, dbs, ec, per, lay['data_start'], lay['extra'], tail_start, len(b)-tail_start))
    if tail_start + 8 <= len(b):
        tdbs, tec = struct.unpack_from("<II", b, tail_start)
        print("   tail hdr dbs=%d ec=%d  fits=%s" % (tdbs, tec, tail_start+8+tdbs==len(b)))
        # sample first few tail entries
        for i in range(min(3, tec)):
            k, off = struct.unpack_from("<II", b, tail_start+8+per*i)
            print("   tail[%d] key=%d off=%d (rel=%d) bytes=%s" % (i,k,off,off-tail_start, b[off:off+8].hex()))
    return b, lay

old = dump("INSTALLED", r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")
new = dump("NEWEND", r"F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")
bak = dump("BAK154", r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d.bak154")
