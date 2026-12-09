# -*- coding: utf-8 -*-
"""验证：池块顺序 == Skill 表 dict 顺序（按行，m_m 字段按 schema 序，空跳过、重复跳过）。"""
import sys, struct
sys.path.insert(0, 'D:/Yx/WOR/WOR_Offline/server')
import muf_encode as E, delim, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
DOC = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document'
env = UnityPy.load(DOC + r'\Document.unity3d')
tabs = {}
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); nm = str(getattr(d, 'm_Name', ''))
    sc = d.m_Script
    tabs[nm] = sc.encode('utf-8','surrogateescape') if isinstance(sc, str) else bytes(sc)
t = delim.parse_table(tabs['Skill'], name='Skill')
env2 = UnityPy.load(DOC + r'\AllLanguageCN.unity3d')
for o in env2.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); sc = d.m_Script
    b = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
    break
pool = E.parse_layout(b)['pool']

def block_for(hid):
    out = []
    seen = set()
    for i, e in enumerate(t['dict']):
        sid = e['key'][0]
        if not (hid*100 <= sid < hid*100+100): continue
        r = t['rows'][i]
        for f in ('m_mSkillName','m_mSkillDesc','m_mSkillSimpleDesc','m_mBuffName'):
            v = r.get(f)
            if v and v not in seen:
                seen.add(v); out.append((sid, e['key'][1], f, v))
    return out

gen = block_for(2369)
print('generated for 2369:', len(gen))
for g in gen[:18]:
    print('   %d.%d %-18s %s' % (g[0], g[1], g[2], g[3][:45].replace('\n',' ')))
