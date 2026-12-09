# -*- coding: utf-8 -*-
import sys, struct
sys.path.insert(0, r'D:\\Yx\\WOR\\WOR_Offline\\server')
import muf_encode as E, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
p = r'D:\\Yx\\WOR\\Watcher of Realms_Data\\StreamingAssets\\Document\\ExLanguageCN_0.unity3d'
env = UnityPy.load(p)
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); sc = d.m_Script
    b = (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))
    break
lay = E.parse_layout(b)
C, dbs, ec = lay['C'], lay['dbs'], lay['ec']
tail = b[C+8+dbs:]
print('C', C, 'dbs', dbs, 'ec', ec, 'len', len(b), 'tail_len', len(tail))
print('tail hex', tail.hex())
print('tail as u32', [struct.unpack_from('<I', tail, i)[0] for i in range(0, len(tail)-3, 4)])