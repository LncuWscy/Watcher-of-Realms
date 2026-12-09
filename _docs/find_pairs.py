# -*- coding: utf-8 -*-
import sys, struct, zlib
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
PAIRS = []
for s, string in (('极心','Unit_mName_2264'), ('不死武士','Unit_mHeroDesignation_2264'),
                  ('伊米莱特','Unit_mName_2174'), ('冰封古龙','Unit_mHeroDesignation_2174'),
                  ('伊恩','Unit_mName_2101'), ('虚空侍女','Unit_mHeroDesignation_2101'),
                  ('雷克斯','Unit_mName_2001'), ('将军','Unit_mHeroDesignation_2001'),
                  ('一刃双雕','HeroStory_mTitle_2439')):
    ks = [k for k,v in kv.items() if v == s]
    print(string, '->', s, ks[:4])
    for k in ks[:1]: PAIRS.append((string, k))
import json
json.dump(PAIRS, open(r'D:\Yx\WOR\_docs\pairs.json','w'), ensure_ascii=False, indent=1)
