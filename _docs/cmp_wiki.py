# -*- coding: utf-8 -*-
import io, json, os, sys
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
wiki = json.load(io.open(r'D:\Yx\WOR\_docs\wiki_heroes.json', encoding='utf-8'))
wid = {}
for h in wiki:
    e = h.get('extracted_hero_id')
    if isinstance(e, int): wid[e] = h
print('wiki with hero_id', len(wid))
SA = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
env = UnityPy.load(os.path.join(SA, 'Document', 'Document.unity3d'))
tabs = {}
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); nm = str(getattr(d, 'm_Name', ''))
    sc = d.m_Script
    tabs[nm] = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
ut = delim.parse_table(tabs['Unit'], name='Unit', decode=True)
u = {ut['dict'][i]['key'][0]: r for i, r in enumerate(ut['rows'])}
ours = sorted(b for b, r in u.items() if r.get('m_Type') == 1)
print('ours type1', len(ours))
missing = [b for b in wid if b not in u]
print('wiki 有但我们表里没有的:', len(missing), missing[:20])
extra = [b for b in ours if b not in wid]
print('我们有但 wiki 没有的:', len(extra), extra[:20])