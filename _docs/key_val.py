# -*- coding: utf-8 -*-
import sys, struct
sys.path.insert(0, r'D:\\Yx\\WOR\\WOR_Offline\\server')
import muf_encode as E, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
def load(p):
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); sc = d.m_Script
        b = (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))
        break
    lay = E.parse_layout(b)
    C,per = lay['C'], lay['dbs']//lay['ec']
    kv = {}
    for i in range(lay['ec']):
        k, off = struct.unpack_from('<II', b, C+8+per*i)
        if off+4 <= len(b):
            idx = struct.unpack_from('<I', b, off)[0]
            kv[k] = lay['pool'][idx] if idx < len(lay['pool']) else None
    return kv
main = load(r'D:\\Yx\\WOR\\Watcher of Realms_Data\\StreamingAssets\\Document\\AllLanguageCN.unity3d')
KEYS = {3538877572:'Garroq名', 973172074:'Garroq名2', 1984368070:'英雄：Garroq', 1096278050:'魂石',
        585590550:'谢幕追偿', 1414293188:'普攻描述', 3298770685:'Rokesh名', 213656965:'Amelia名',
        564458090:'Galloway名', 3680040068:'瑟芮妮缇名', 191641828:'伊希尔卓菈名'}
for k,label in KEYS.items():
    v = main.get(k)
    print('%-14s %10d -> %r' % (label, k, (v or '')[:60]))