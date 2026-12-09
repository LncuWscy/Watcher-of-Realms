# -*- coding: utf-8 -*-
"""安装后从真实客户端目录复核：表能解、权游在、新英雄在、语言表能读。"""
import os, sys, json
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim, muf_encode as E

SA = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'

def tables_from(p):
    env = UnityPy.load(p)
    out = {}
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); nm = str(getattr(d,'m_Name',''))
        sc = d.m_Script
        out[nm] = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
    return out

tabs = tables_from(os.path.join(SA, 'Document', 'Document.unity3d'))
print('tables', len(tabs))
for nm in ('Unit','Item','Skin','Stage','StageWave','Skill','Chapter','Lottery','Shop','Func'):
    t = delim.parse_table(tabs[nm], name=nm, decode=True)
    print('  %-11s rows=%-6d %s' % (nm, len(t['rows'] or []), (t['reason'] or '')[:30]))

t = delim.parse_table(tabs['Unit'], name='Unit', decode=True)
u = {r['m_ID']: r for r in t['rows']}
print()
print('权游 6:', [i for i in (2336,2337,2338,2339,2340,2341) if i in u])
print('新英雄 12:', [i for i in (2376,2383,2390,2432,2434,2435,2437,2440,2446,2447,2449,2461) if i in u])
print('总数', len(u))
