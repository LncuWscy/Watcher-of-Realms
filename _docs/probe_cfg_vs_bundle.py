# -*- coding: utf-8 -*-
import json, io, os, sys
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"

SA = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
env = UnityPy.load(os.path.join(SA, 'Document', 'Document.unity3d'))
tabs = {}
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); nm = str(getattr(d,'m_Name',''))
    sc = d.m_Script
    tabs[nm] = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)

cfg = json.load(io.open(r'D:\Yx\WOR\WOR_Offline\server\cfg469.json', encoding='utf-8'))
print('cfg469 tables', len(cfg['tables']))
for nm in sorted(cfg['tables']):
    tb = cfg['tables'][nm]
    if nm not in tabs:
        print('%-22s cfg=%-6d bundle=MISSING' % (nm, len(tb['rows']))); continue
    t = delim.parse_table(tabs[nm], name=nm, decode=True)
    print('%-22s cfg=%-6d bundle=%-6d %s' % (nm, len(tb['rows']), len(t['rows'] or []), (t['reason'] or '')[:30]))
