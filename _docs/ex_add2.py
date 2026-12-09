# -*- coding: utf-8 -*-
import sys, struct, json, os
sys.path.insert(0, r'D:\\Yx\\WOR\\WOR_Offline\\server')
import muf_encode as E, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
DOC = r'D:\\Yx\\WOR\\Watcher of Realms_Data\\StreamingAssets\\Document'
def raw_of(p):
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); sc = d.m_Script
        return d.m_Name, (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))
def load(p):
    name, b = raw_of(p)
    lay = E.parse_layout(b)
    C, per = lay['C'], lay['dbs']//lay['ec']
    ents = []
    for i in range(lay['ec']):
        k, off = struct.unpack_from('<II', b, C+8+per*i)
        ents.append((k, off))
    refs = {}
    for k, off in ents:
        if off+4 <= len(b):
            idx = struct.unpack_from('<I', b, off)[0]
            refs.setdefault(idx, []).append(k)
    return b, lay, ents, refs
mb, mlay, ments, mrefs = load(os.path.join(DOC,'AllLanguageCN.unity3d'))
eb, elay, eents, erefs = load(os.path.join(DOC,'ExLanguageCN_0.unity3d'))
mpool = mlay['pool']
mkv = {}
for k, off in ments:
    idx = struct.unpack_from('<I', mb, off)[0]
    mkv[k] = mpool[idx] if idx < len(mpool) else None
env = UnityPy.load(os.path.join(DOC,'AllLanguageEN.unity3d'))
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); sc = d.m_Script
    enb = (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))
    break
enlay = E.parse_layout(enb)
C2, per2 = enlay['C'], enlay['dbs']//enlay['ec']
enrefs = {}
for i in range(enlay['ec']):
    k, off = struct.unpack_from('<II', enb, C2+8+per2*i)
    if off+4 <= len(enb):
        idx = struct.unpack_from('<I', enb, off)[0]
        enrefs.setdefault(idx, []).append(k)
existing = set(k for k,_ in eents)
add = {}
for i in range(43660, 43811):
    for k in enrefs.get(i, []):
        v = mkv.get(k)
        if v and k not in existing and k not in add:
            add[k] = v
print('candidate keys', len(add))
json.dump({str(k): v for k,v in sorted(add.items())}, open(r'D:\\Yx\\WOR\\_docs\\ex_add.json','w',encoding='utf-8'), ensure_ascii=False, indent=1)
# 预览
for k in list(sorted(add))[:6]: print(k, repr(add[k])[:60])