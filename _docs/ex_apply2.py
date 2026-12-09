# -*- coding: utf-8 -*-
"""重建 ExLanguageCN_0：旧 243 键保留原值（空值用主表补），再追加 4 个打码英雄的键。"""
import sys, struct, os, json, shutil
sys.path.insert(0, r'D:\\Yx\\WOR\\WOR_Offline\\server')
import muf_encode as E, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
DOC = r'D:\\Yx\\WOR\\Watcher of Realms_Data\\StreamingAssets\\Document'
EXBAK = os.path.join(DOC, 'ExLanguageCN_0.unity3d.bak154ex')
MAIN = os.path.join(DOC, 'AllLanguageCN.unity3d')
OUTB = r'D:\\Yx\\WOR\\_docs\\ex_new.bytes'
def raw_of(p):
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); sc = d.m_Script
        return (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))
def load(b):
    lay = E.parse_layout(b)
    C, per = lay['C'], lay['dbs']//lay['ec']
    ents = []
    for i in range(lay['ec']):
        k, off = struct.unpack_from('<II', b, C+8+per*i)
        idx = struct.unpack_from('<I', b, off)[0]
        ents.append((k, lay['pool'][idx] if idx < len(lay['pool']) else ''))
    return lay, ents
xb = raw_of(EXBAK)
xlay, xents = load(xb)
mb = raw_of(MAIN)
mlay, ments = load(mb)
mkv = dict(ments)
add = {int(k): v for k, v in json.load(open(r'D:\\Yx\\WOR\\_docs\\ex_add.json', encoding='utf-8')).items()}
final = {}
filled = 0
for k, v in xents:
    if (not v) and mkv.get(k):
        v = mkv[k]; filled += 1
    final[k] = v
newk = 0
for k, v in add.items():
    if k not in final:
        final[k] = v; newk += 1
print('old keys', len(xents), 'filled-from-main', filled, 'new keys', newk, 'total', len(final))
pool = list(xlay['pool'])
pindex = {}
for i, s in enumerate(pool): pindex.setdefault(s, i)
new_pool = []
rows = []
for k in sorted(final):
    v = final[k] or ''
    if v not in pindex:
        pindex[v] = len(pool) + len(new_pool)
        new_pool.append(v)
    rows.append(([k], struct.pack('<I', pindex[v])))
out = E.build_fresh(xb, xlay, rows, new_pool, 1)
out = out + xb[xlay['C'] + 8 + xlay['dbs']:]
print('size', len(xb), '->', len(out))
lay2, ents2 = load(out)
print('readback keys', len(ents2))
chk = {3538877572:'迦洛克', 564458090:'加洛威名', 585590550:'谢幕追偿', 79796684:'觉醒1'}
d2 = dict(ents2)
for k,l in chk.items(): print('  %-8s %10d -> %r' % (l, k, (d2.get(k) or '')[:50]))
open(OUTB,'wb').write(out)
print('saved')