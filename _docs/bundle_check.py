# -*- coding: utf-8 -*-
import os, sys
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
OUT = r'D:\Yx\WOR\_docs\bundle_test\Document.unity3d'
env = UnityPy.load(OUT)
tabs = {}
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read()
    nm = str(getattr(d,'m_Name',''))
    sc = d.m_Script
    tabs[nm] = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
print('tables in bundle', len(tabs))
fail=[]
for nm in ('Unit','Item','Skin','Stage','StageWave','Skill','Chapter','Lottery','Shop','Func','HeroShape','ShapeBase'):
    t = delim.parse_table(tabs[nm], name=nm, decode=True)
    print('%-12s rows=%-6d %s' % (nm, len(t['rows'] or []), (t['reason'] or '')[:40]))
    if not t['rows']: fail.append(nm)
print('fail', fail)
