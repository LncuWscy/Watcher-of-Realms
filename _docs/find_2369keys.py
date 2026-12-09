# -*- coding: utf-8 -*-
import sys, struct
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
C, per = lay['C'], lay['dbs']//lay['ec']
kv = {}
for i in range(lay['ec']):
    k, off = struct.unpack_from('<II', b, C+8+per*i)
    idx = struct.unpack_from('<I', b, off)[0]
    kv[k] = lay['pool'][idx] if idx < len(lay['pool']) else None
# 2369 的技能名/描述都在 kv 里，但键未知；用 CData 已知真值反查：
# 先看技能名"物理攻击"共几个键 -> 太多。改用独特文本："踏风贯林"
for v in ('踏风贯林','森林之息','落英之蚀','白银之歌游骑','瑟芮妮缇'):
    ks = [k for k,val in kv.items() if val == v]
    print(v, ks[:6])
