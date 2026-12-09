# -*- coding: utf-8 -*-
"""合并语言表：新端为基 + 补回旧端独有键；同时保留文件尾的第二个字典段。"""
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

def read_dict_section(b, start, ec, dbs):
    """读一段 [dbs][ec] + varlen(string key + u32 off) 字典。"""
    q = start + 8
    end = start + 8 + dbs
    ents = []
    for _ in range(ec):
        L, q2 = E._rdvar(b, q)
        key = E._xor(b[q2:q2+L]).decode('utf-8','surrogateescape')
        q = q2 + L
        off = struct.unpack_from('<I', b, q)[0]; q += 4
        ents.append({'key': key, 'off': off})
    return ents, q

def load_lang(path):
    b = grab(path)
    lay = E.parse_layout(b)
    main, q = read_dict_section(b, lay['C'], lay['ec'], lay['dbs'])
    tail = None
    tail_start = lay['C'] + 8 + lay['dbs']
    if tail_start + 8 <= len(b):
        tdbs, tec = struct.unpack_from('<II', b, tail_start)
        if tail_start + 8 + tdbs == len(b):
            tail, _ = read_dict_section(b, tail_start, tec, tdbs)
    main.sort(key=lambda e: e['off'])
    return b, lay, main, tail

def values_of(b, lay, ents):
    out = {}
    for i, e in enumerate(ents):
        end = ents[i+1]['off'] if i+1 < len(ents) else lay['C']
        if end - e['off'] != 4: continue
        idx = struct.unpack_from('<I', b, e['off'])[0]
        out[e['key']] = lay['pool'][idx] if idx < len(lay['pool']) else None
    return out

OLD = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d'
ob, olay, oents, otail = load_lang(OLD)
nb, nlay, nents, ntail = load_lang(NEW)
ov = values_of(ob, olay, oents); nv = values_of(nb, nlay, nents)
print('old keys %d, new keys %d' % (len(ov), len(nv)))
print('old tail %d, new tail %d' % (len(otail or []), len(ntail or [])))
only_old = {k: v for k, v in ov.items() if k not in nv}
print('old-only keys', len(only_old), 'changed', sum(1 for k in ov if k in nv and ov[k] != nv[k]))
json.dump({'old_only': only_old, 'old_tail': [e['key'] for e in (otail or [])]},
          open(r'D:\Yx\WOR\_docs\lang_oldonly.json','w',encoding='utf-8'), ensure_ascii=False, indent=1)
