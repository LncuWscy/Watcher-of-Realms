# -*- coding: utf-8 -*-
import os, sys, struct, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import muf_encode as E, delim
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
def grab(p):
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); sc = d.m_Script
        return (sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc))
def lang_map(p):
    b = grab(p)
    lay = E.parse_layout(b)
    per = lay['dbs'] // lay['ec']
    ents = []
    for i in range(lay['ec']):
        k, off = struct.unpack_from('<II', b, lay['C'] + 8 + per*i)
        ents.append((off, k))
    ents.sort()
    out = {}
    for j, (off, k) in enumerate(ents):
        end = ents[j+1][0] if j+1 < len(ents) else lay['C']
        if end - off != 4: continue
        idx = struct.unpack_from('<I', b, off)[0]
        out[k] = lay['pool'][idx] if idx < len(lay['pool']) else None
    return out
BASE = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document'
en = lang_map(os.path.join(BASE, 'AllLanguageEN.unity3d'))
cn = lang_map(os.path.join(BASE, 'AllLanguageCN.unity3d'))
# 找 'Hero: Garroq' / 'Hero: Rorkesh' 这类带前缀的，看是否有 Unit_xxx 命名
for k, v in en.items():
    if isinstance(v, str) and v in ('Hero: Garroq','Hero: Rorkesh','Hero: Clavicus'):
        print(k, repr(v), '| CN', repr(cn.get(k)))
print()
# 单位表里 2901..2906 与 2377/2380/2422/2439
b = grab(os.path.join(BASE, 'Document.unity3d'))
tabs = {}
env = UnityPy.load(os.path.join(BASE, 'Document.unity3d'))
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); nm = str(getattr(d,'m_Name',''))
    sc = d.m_Script
    tabs[nm] = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
t = delim.parse_table(tabs['Unit'], name='Unit', decode=True)
u = {t['dict'][i]['key'][0]: r for i, r in enumerate(t['rows'])}
for i in (2901,2902,2903,2904,2905,2906,2377,2380,2422,2439,2336):
    r = u.get(i)
    if not r: print(i, 'MISSING'); continue
    print(i, 'type', r.get('m_Type'), 'q', r.get('m_Quality'), 'prof', r.get('m_Profession'),
          'skin', r.get('m_SkinId'), 'allskin', r.get('m_HeroAllSkin'), 'name', repr(r.get('m_mName')))