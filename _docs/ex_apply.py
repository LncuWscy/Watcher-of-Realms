# -*- coding: utf-8 -*-
import sys, struct, os, json
sys.path.insert(0, r'D:\\Yx\\WOR\\WOR_Offline\\server')
import muf_encode as E, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
DOC = r'D:\\Yx\\WOR\\Watcher of Realms_Data\\StreamingAssets\\Document'
EX = os.path.join(DOC, 'ExLanguageCN_0.unity3d')
add = json.load(open(r'D:\\Yx\\WOR\\_docs\\ex_add.json', encoding='utf-8'))
add = {int(k): v for k, v in add.items()}
env = UnityPy.load(EX)
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); sc = d.m_Script
    b = (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))
    break
lay = E.parse_layout(b)
C, dbs, ec = lay['C'], lay['dbs'], lay['ec']
per = dbs // ec
tail = b[C + 8 + dbs:]
ents = []
for i in range(ec):
    k, off = struct.unpack_from('<II', b, C+8+per*i)
    ents.append((k, off))
existing = set(k for k,_ in ents)
pindex = {}
for i, s in enumerate(lay['pool']): pindex.setdefault(s, i)
new_pool = []
rows = []
for k in sorted(add):
    if k in existing: continue
    v = add[k]
    if v not in pindex:
        pindex[v] = len(lay['pool']) + len(new_pool)
        new_pool.append(v)
    rows.append(([k], struct.pack('<I', pindex[v])))
out, delta = E.rebuild(b, lay, rows, new_pool, 1)
out = out + tail
print('size', len(b), '->', len(out), 'delta', delta, 'rows', len(rows), 'tail', len(tail))
# 往返自检：旧行必须逐字节不变
lay2 = E.parse_layout(out)
per2 = lay2['dbs'] // lay2['ec']
ents2 = {}
for i in range(lay2['ec']):
    k, off = struct.unpack_from('<II', out, lay2['C']+8+per2*i)
    ents2[k] = off
bad = 0
for k, off in ents:
    off2 = ents2[k]
    if b[off:off+4] != out[off2:off2+4]: bad += 1
print('roundtrip row mismatches:', bad, 'of', len(ents))
print('pool equal head:', lay['pool'] == lay2['pool'][:len(lay['pool'])])
open(r'D:\\Yx\\WOR\\_docs\\ex_new.bytes','wb').write(out)
print('saved')