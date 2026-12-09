# -*- coding: utf-8 -*-
import sys, struct
sys.path.insert(0, 'D:/Yx/WOR/WOR_Offline/server')
import muf_encode as E, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
DOC = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document'
for nm in ('AddLanguageCN', 'ExLanguageEN_0'):
    p = DOC + '\\' + nm + '.unity3d'
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); sc = d.m_Script
        b = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
        print('===', nm, 'TextAsset', d.m_Name, 'len', len(b))
        print('hex head', b[:64].hex())
        lay = E.parse_layout(b)
        print('  C=%s dbs=%s ec=%s poolCount=%s' % (lay.get('C'), lay.get('dbs'), lay.get('ec'), len(lay.get('pool') or [])))
        print('  pool', (lay.get('pool') or [])[:12])
        break
