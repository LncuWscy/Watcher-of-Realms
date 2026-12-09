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
    C, per = lay['C'], lay['dbs']//lay['ec']
    kv = {}
    for i in range(lay['ec']):
        k, off = struct.unpack_from('<II', b, C+8+per*i)
        idx = struct.unpack_from('<I', b, off)[0]
        kv[k] = lay['pool'][idx] if idx < len(lay['pool']) else None
    return kv
ex = load(r'D:\\Yx\\WOR\\Watcher of Realms_Data\\StreamingAssets\\Document\\ExLanguageCN_0.unity3d.bak154ex')
main = load(r'D:\\Yx\\WOR\\Watcher of Realms_Data\\StreamingAssets\\Document\\AllLanguageCN.unity3d')
def keys_with_value(m, v):
    return [k for k,x in m.items() if x == v]
tests = ['物理攻击','怒心','疾风斩','凛冬荆棘','踏风贯林','谢幕追偿','龙炎枪','鹰眼狙杀']
for t in tests:
    ek = keys_with_value(ex, t)
    mk = keys_with_value(main, t)
    print('%-8s EX=%-3d MAIN=%-3d inEx=%s' % (t, len(ek), len(mk), bool(ek)))
print()
# 2264 相关：找 2264 的技能描述文本是否在 Ex
cands = [v for v in main.values() if v and '22641' in str(v)][:3]
for c in cands:
    print('2264 text in Ex?', c in ex.values(), repr(c)[:50])