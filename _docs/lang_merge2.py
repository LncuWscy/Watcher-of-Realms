# -*- coding: utf-8 -*-
"""合并语言表：新端为基 + 补回旧端独有键，并保留文件尾第二段字典。"""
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
    tail = b[tail_start:] if tail_start + 8 <= len(b) else b''
    vals = {}
    for i, e in enumerate(ents):
        end = ents[i+1]['off'] if i+1 < len(ents) else C
        if end - e['off'] != 4: continue
        idx = struct.unpack_from('<I', b, e['off'])[0]
        vals[e['key']] = lay['pool'][idx] if idx < len(lay['pool']) else None
    return b, lay, ents, vals, tail

def merge(old_path, new_path, out_bytes_path):
    ob, olay, oents, ov, otail = load_lang(old_path)
    nb, nlay, nents, nv, ntail = load_lang(new_path)
    only_old = {k: v for k, v in ov.items() if k not in nv}

    pool = list(nlay['pool'])
    pindex = {}
    for i, s in enumerate(pool): pindex.setdefault(s, i)
    added = []
    def pid(s):
        if s is None: return 0xFFFFFFFF
        if s not in pindex:
            pindex[s] = len(pool); pool.append(s); added.append(s)
        return pindex[s]

    # 新行（旧端独有键）
    new_rows = []
    for k, v in sorted(only_old.items()):
        new_rows.append(([k], struct.pack('<I', pid(v) & 0xFFFFFFFF)))

    out, delta = E.rebuild(nb, nlay, new_rows, added, 1)

    # 追加文件尾第二段字典（原样，偏移无需改——它指向的是独立小表）
    out = out + ntail

    open(out_bytes_path, 'wb').write(out)
    return dict(old_keys=len(ov), new_keys=len(nv), added=len(new_rows),
                pool_added=len(added), tail=len(ntail), size=len(out))

if __name__ == '__main__':
    for lang in ('CN',):
        r = merge(
            r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguage%s.unity3d' % lang,
            r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguage%s.unity3d' % lang,
            r'D:\Yx\WOR\_docs\backport154\AllLanguage%s.bytes' % lang)
        print(lang, r)
