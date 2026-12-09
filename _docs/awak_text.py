# -*- coding: utf-8 -*-
import sys, struct
sys.path.insert(0, r'D:\\Yx\\WOR\\WOR_Offline\\server')
import muf_encode as E, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
def lang(p):
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); sc = d.m_Script
        b = (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))
        break
    lay = E.parse_layout(b)
    C,per = lay['C'], lay['dbs']//lay['ec']
    refs = {}
    for i in range(lay['ec']):
        k, off = struct.unpack_from('<II', b, C+8+per*i)
        if off+4 <= len(b):
            idx = struct.unpack_from('<I', b, off)[0]
            refs.setdefault(idx, []).append(k)
    return lay['pool'], refs
enp, enr = lang(r'D:\\Yx\\WOR\\Watcher of Realms_Data\\StreamingAssets\\Document\\AllLanguageEN.unity3d')
cnp, cnr = lang(r'D:\\Yx\\WOR\\Watcher of Realms_Data\\StreamingAssets\\Document\\AllLanguageCN.unity3d')
cn_of = {}
for idx, ks in cnr.items():
    for k in ks: cn_of.setdefault(k, cnp[idx])
targets = [
 ('awak1-2439', 'Raises the stack cap'),
 ('awak3-2439', 'After <color="#4A9DF2">Cold Calculation'),
 ('awak5-2439', 'Within <color="#4A9DF2">{skm1}</color> sec after casting'),
 ('awak1-2380', 'Expands <color="#4A9DF2">Will of the Forgotten'),
 ('awak3-2380', 'When triggering <color="#4A9DF2">Big Bonk'),
]
for name, needle in targets:
    hits = [i for i in range(len(enp)) if enp[i] and enp[i].startswith(needle)]
    for i in hits[:2]:
        ks = enr.get(i, [])
        cn = ''
        for k in ks:
            if cn_of.get(k): cn = cn_of[k]; break
        print('%-12s ENidx=%d keys=%s' % (name, i, ks))
        print('      CN:', (cn or '(none)')[:100])