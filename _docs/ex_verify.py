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
C, per = lay['C'], lay['dbs']//lay['ec']
kv = {}
for i in range(lay['ec']):
    k, off = struct.unpack_from('<II', b, C+8+per*i)
    idx = struct.unpack_from('<I', b, off)[0]
    kv[k] = lay['pool'][idx] if idx < len(lay['pool']) else None
print('keys', len(kv))
CHECK = {3538877572:'迦洛克名', 585590550:'谢幕追偿', 1414293188:'普攻', 79796684:'觉醒1',
         2788477063:'觉醒3', 4092438978:'觉醒5', 3298770685:'洛克什名', 213656965:'阿玫莉亚名',
         564458090:'加洛威名', 4375 if False else 585590418:'暗幕合奏', 1880666543:'黑翼围杀'}
for k,l in CHECK.items(): print('%-10s %10d -> %r' % (l, k, (kv.get(k) or '')[:70]))