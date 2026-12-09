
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
    kv={}
    for i in range(lay['ec']):
        k, off = struct.unpack_from("<II", b, C+8+per*i)
        if off+4 <= len(b):
            idx = struct.unpack_from("<I", b, off)[0]
            kv[k] = lay['pool'][idx] if idx < len(lay['pool']) else None
    return kv
cn = load(r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d")
# 找 Skill_m_mSkillName_<id>_1 与 Awakening_mAwakeningDesc_<id>_<n> 是否存在
# 由于键是哈希，无法直接算；改为：统计有多少键的值为空串 vs 有值
import collections
empt = sum(1 for v in cn.values() if v == '')
print("keys", len(cn), "empty values", empt, "ratio", round(empt/len(cn),3))
# 统计 2369 相关文本的键值
print()
for k,v in cn.items():
    if v == '瑟芮妮缇': print("瑟芮妮缇 key", k)
    if v == '迦洛克': print("迦洛克 key", k)
