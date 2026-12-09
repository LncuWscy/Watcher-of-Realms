# -*- coding: utf-8 -*-
import sys, struct
sys.path.insert(0, 'D:/Yx/WOR/WOR_Offline/server')
import muf_encode as E, UnityPy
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
en_of = {}
for idx, ks in enr.items():
    for k in ks: en_of.setdefault(k, enp[idx])
for i in range(45768, 45786):
    ks = cnr.get(i, [])
    en = ''
    for k in ks:
        if en_of.get(k): en = en_of[k]; break
    print('%5d | %-55s | %s' % (i, (cnp[i] or '')[:55].replace('\n',' '), (en or '')[:70].replace('\n',' ')))
