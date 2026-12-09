# -*- coding: utf-8 -*-
"""用 2369（已知真值）验证「CN 池块按技能顺序三元组对齐」的可行性。"""
import sys, struct, io, json
sys.path.insert(0, 'D:/Yx/WOR/WOR_Offline/server')
import muf_encode as E, delim, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
DOC = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document'

def lang(p):
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); sc = d.m_Script
        b = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
        break
    lay = E.parse_layout(b)
    C, per = lay['C'], lay['dbs']//lay['ec']
    refs = {}
    for i in range(lay['ec']):
        k, off = struct.unpack_from('<II', b, C+8+per*i)
        idx = struct.unpack_from('<I', b, off)[0]
        refs.setdefault(idx, []).append(k)
    return lay['pool'], refs

cnp, cnr = lang(DOC + r'\AllLanguageCN.unity3d')
enp, enr = lang(DOC + r'\AllLanguageEN.unity3d')
# 找 2369 的块起点
idx = [i for i,s in enumerate(cnp) if s == '瑟芮妮缇']
print('瑟芮妮缇 at', idx)
for base in idx:
    for i in range(base-2, base+40):
        print('%5d | %s' % (i, (cnp[i] or '')[:70].replace('\n',' ')))
    print('---')
    break
