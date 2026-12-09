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

enp, enr = lang(DOC + r'\AllLanguageEN.unity3d')
cnp, cnr = lang(DOC + r'\AllLanguageCN.unity3d')
cn_of = {}
for idx, ks in cnr.items():
    for k in ks: cn_of.setdefault(k, cnp[idx])
hits = [i for i,s in enumerate(enp) if s == 'Serenity']
print('Serenity EN idx', hits)
if hits:
    base = hits[0]
    for i in range(base-4, base+40):
        ks = enr.get(i, [])
        cn = ''
        for k in ks:
            if cn_of.get(k): cn = cn_of[k]; break
        print('%5d | %-60s | %s' % (i, (enp[i] or '')[:60].replace('\n',' '), (cn or '')[:60].replace('\n',' ')))
