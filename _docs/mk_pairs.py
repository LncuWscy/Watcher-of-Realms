# -*- coding: utf-8 -*-
"""把 552 条「字符串键 -> 中文值」与语言表哈希键对上，得到 key->hash32 样本。"""
import sys, struct, io, json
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
val2hash = {}
for k, v in kv.items():
    if v: val2hash.setdefault(v, []).append(k)
pairs = []
amb = 0
for line in io.open(r'D:\Yx\WOR\_docs\unit_keys.txt', encoding='utf-8'):
    line = line.rstrip('\n')
    if '\t' not in line: continue
    key, val = line.split('\t', 1)
    hs = val2hash.get(val, [])
    if len(hs) == 1:
        pairs.append((key, hs[0]))
    else:
        amb += 1
print('unique pairs', len(pairs), 'ambiguous', amb)
json.dump(pairs, io.open(r'D:\Yx\WOR\_docs\key_hash_pairs.json','w',encoding='utf-8'), ensure_ascii=False, indent=0)
for p in pairs[:8]: print(p)
