# -*- coding: utf-8 -*-
import sys, struct, json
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
rows = []
for i in range(43660, 43805):
    ks = enr.get(i, [])
    cn = ''
    for k in ks:
        if cn_of.get(k): cn = cn_of[k]; break
    rows.append({'idx': i, 'en': enp[i], 'cn': cn, 'keys': ks})
json.dump(rows, open(r'D:\\Yx\\WOR\\_docs\\blk2.json','w',encoding='utf-8'), ensure_ascii=False, indent=1)
for r in rows:
    print('%d|%s|%s' % (r['idx'], (r['en'] or '')[:90].replace(chr(10),' '), (r['cn'] or '')[:90].replace(chr(10),' ')))