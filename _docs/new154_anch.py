# -*- coding: utf-8 -*-
import json, os, sys, struct, collections
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
def grab(bundle):
    env = UnityPy.load(bundle)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d=o.read(); sc=getattr(d,'m_Script',None)
        return str(getattr(d,'m_Name','') or ''), (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))
    return None,None
def seq(path):
    nm,b = grab(path)
    pool,q = delim.read_pool(b,17)
    A,B,C = struct.unpack_from('<III', b, q+1)
    dbs,ec = struct.unpack_from('<II', b, C)
    per = dbs//ec
    ents=[struct.unpack_from('<II', b, C+8+per*i) for i in range(ec)]
    ents.sort(key=lambda e: e[1])
    return [(k, pool[struct.unpack_from('<I', b, off)[0]]) for k,off in ents]

old = seq(r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document\AllLanguageCN.unity3d')
cnt = collections.Counter(v for k,v in old)
pos = {k:i for i,(k,v) in enumerate(old)}
cfg = json.load(open(r'D:\Yx\WOR\WOR_Offline\server\cfg469.json', encoding='utf-8'))
uh = cfg['tables']['Unit']['hdr']; urows = cfg['tables']['Unit']['rows']
iN = uh.index('m_mName'); iID = uh.index('m_ID')
names = {}
for r in urows:
    v = r[iN]
    if isinstance(v,str) and v and cnt.get(v)==1:
        names[r[iID]] = v
val2key = {v:k for k,v in old}
anch = sorted((names[u], pos[val2key[names[u]]], u) for u in names)
print('unique anchors', len(anch))
viol = [(anch[i][2], anch[i][1]-anch[i-1][1]) for i in range(1,len(anch)) if anch[i][1] < anch[i-1][1]]
print('violations', len(viol), viol[:10])
# show region around hero ids 2340-2400
sel = [a for a in anch if 2330 <= a[2] <= 2400]
for s in sel: print(s)
