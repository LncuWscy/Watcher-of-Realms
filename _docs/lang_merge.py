# -*- coding: utf-8 -*-
"""合并语言表：以新端为基，补回旧端独有的键（避免丢文本）。"""
import os, sys, struct
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim, muf_encode as E
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"

def grab(bundle):
    env = UnityPy.load(bundle)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read()
        sc = d.m_Script
        return str(getattr(d,'m_Name','') or ''), (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))
    return None, None

OLD = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d'

def read_all(path):
    nm, b = grab(path)
    t = delim.parse_table(b, name='AllLanguage', decode=False)
    pool = t['pool']
    lay = E.parse_layout(b)
    per = lay['dbs'] // lay['ec']
    rows = {}
    ents = []
    for i in range(lay['ec']):
        k, off = struct.unpack_from('<II', b, lay['C'] + 8 + per*i)
        ents.append((off, k))
    ents.sort()
    for j, (off, k) in enumerate(ents):
        end = ents[j+1][0] if j+1 < len(ents) else lay['C']
        idx = struct.unpack_from('<I', b, off)[0]
        rows[k] = pool[idx] if idx < len(pool) else None
    return rows, b, lay, t

o_rows, ob, olay, ot = read_all(OLD)
n_rows, nb, nlay, nt = read_all(NEW)
print('old', len(o_rows), 'new', len(n_rows))
only_old = {k: v for k, v in o_rows.items() if k not in n_rows}
print('old-only keys', len(only_old))
changed = sum(1 for k in o_rows if k in n_rows and o_rows[k] != n_rows[k])
print('same-key changed values', changed)

# 以新端为基础，把旧端独有键追加进去
pool = list(nlay['pool'])
pindex = {}
for i, s in enumerate(pool): pindex.setdefault(s, i)
added_pool = []
def pid(s):
    if s is None: return 0xFFFFFFFF
    if s not in pindex:
        pindex[s] = len(pool); pool.append(s); added_pool.append(s)
    return pindex[s]

new_rows = []
for k, v in sorted(only_old.items()):
    body = struct.pack('<I', pid(v) & 0xFFFFFFFF)
    new_rows.append(([k], body))

print('to add', len(new_rows), 'pool +', len(added_pool))
out, delta = E.rebuild(nb, nlay, new_rows, added_pool, 1)
open(r'D:\Yx\WOR\_docs\backport154\AllLanguageCN.bytes','wb').write(out)
print('merged size', len(out))

# 回读验证
t2 = delim.parse_table(out, name='AllLanguage', decode=False)
print('merged dict entries', len(t2['dict']), 'expected', len(n_rows) + len(new_rows))
