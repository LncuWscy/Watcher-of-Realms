# -*- coding: utf-8 -*-
"""语言表结构实证：主字典 = 定长 8B（u32 hashKey + u32 rowOff），文件尾另有第二段字典。"""
import os, sys, struct
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import muf_encode as E
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"

def grab(p):
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); sc = d.m_Script
        return (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))

def load_lang(path):
    b = grab(path)
    lay = E.parse_layout(b)
    C, dbs, ec = lay['C'], lay['dbs'], lay['ec']
    per = dbs // ec
    ents = []
    for i in range(ec):
        k, off = struct.unpack_from('<II', b, C + 8 + per*i)
        ents.append({'key': k, 'off': off})
    ents.sort(key=lambda e: e['off'])
    tail_start = C + 8 + dbs
    tail = None
    if tail_start + 8 <= len(b):
        tdbs, tec = struct.unpack_from('<II', b, tail_start)
        if tail_start + 8 + tdbs == len(b):
            tail = {'dbs': tdbs, 'ec': tec, 'raw': b[tail_start:]}
    return b, lay, ents, tail, per

def values_of(b, lay, ents):
    out = {}
    for i, e in enumerate(ents):
        end = ents[i+1]['off'] if i+1 < len(ents) else lay['C']
        if end - e['off'] != 4: continue
        idx = struct.unpack_from('<I', b, e['off'])[0]
        out[e['key']] = lay['pool'][idx] if idx < len(lay['pool']) else None
    return out

for tag, p in (('OLD', r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d'),
               ('NEW', r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d')):
    b, lay, ents, tail, per = load_lang(p)
    v = values_of(b, lay, ents)
    print('%s len=%d pool=%d per=%d ec=%d vals=%d tail=%s' % (
        tag, len(b), len(lay['pool']), per, lay['ec'], len(v),
        (tail['dbs'], tail['ec']) if tail else None))
    print('   sample', list(v.items())[:3])
