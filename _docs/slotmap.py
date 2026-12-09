# -*- coding: utf-8 -*-
"""把 CN 池块按「技能 id 升序 × (name, desc, simple)」顺序切成 (id, field, text)。"""
import sys, struct, json, io
sys.path.insert(0, 'D:/Yx/WOR/WOR_Offline/server')
import muf_encode as E, delim, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
DOC = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document'

def lang(p):
    env = UnityPy.load(p)
    for o in env.objects:
        if o.type.name != 'TextAsset': continue
        d = o.read(); sc = d.m_Script
        b = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
        break
    lay = E.parse_layout(b)
    return lay['pool']

cnp = lang(DOC + r'\AllLanguageCN.unity3d')
env = UnityPy.load(DOC + r'\Document.unity3d')
tabs = {}
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); nm = str(getattr(d, 'm_Name', ''))
    sc = d.m_Script
    tabs[nm] = sc.encode('utf-8','surrogateescape') if isinstance(sc, str) else bytes(sc)
t = delim.parse_table(tabs['Skill'], name='Skill')
info = {}
for i, e in enumerate(t['dict']):
    sid, lv = e['key']
    r = t['rows'][i]
    info.setdefault(sid, {})[lv] = r

BLOCKS = {'2439': (44461, 44509), '2380': (44486, 44509), '2377': (44546, 44551),
          '2422': (44579, 44604)}
# 每个英雄：真实技能 id（icon 不是通用 skill_20810 或类型不是 5/6 噪音）
def real_ids(hid):
    out = []
    for sid in sorted(info):
        if not (hid*100 <= sid < hid*100+100): continue
        r = info[sid].get(1) or {}
        icon = str(r.get('m_SkillIcon') or '')
        typ = r.get('m_Type')
        if icon and icon != 'skill_20810' or typ in (1,2,3,4,9,11,14):
            out.append(sid)
    return out

for hid in ('2439','2377','2380','2422'):
    lo, hi = BLOCKS[hid]
    n = hi - lo + 1
    print('=== %s block %d..%d (%d entries) real ids=%d' % (hid, lo, hi, n, len(real_ids(int(hid)))))
    print('   ids', real_ids(int(hid)))
