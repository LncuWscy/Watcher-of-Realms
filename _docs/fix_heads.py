# -*- coding: utf-8 -*-
"""修头像链：把 Skin 行里指向不存在 sprite 的 m_HeroHead/m_HeroBust 改回存在的那个。

根因（客户端 GetHeroHeadById 的取法）：
  ① m_SkinId -> Skin 行 -> m_HeroHead
  ② m_HeroAllSkin 里逐个 -> Skin 行 -> m_HeroHead
  ③ baseId*1000 -> Skin 行 -> m_HeroHead
2439 的 m_SkinId=0，走 ②，m_HeroAllSkin=[2439100]，该行 m_HeroHead='HeroHead_243911'，
但图集里只有 'HeroHead_2439' —— 于是返回空串，卡片空白。
"""
import os, sys, json
sys.path.insert(0, r'D:\Yx\WOR\WOR_Offline\server')
import delim, muf_encode as E, muf_rowencode as R
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"

SA = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
UI = os.path.join(SA, 'UI')

print('收集 sprite 名 ...')
sprites = set()
for d in ('UI',):
    for f in sorted(os.listdir(os.path.join(SA, d))):
        if not f.endswith('.unity3d'): continue
        try: env = UnityPy.load(os.path.join(SA, d, f))
        except Exception: continue
        for o in env.objects:
            if o.type.name != 'Sprite': continue
            try:
                dd = o.read(); nm = str(getattr(dd, 'm_Name', '') or '')
            except Exception: continue
            if nm: sprites.add(nm)
print('sprites', len(sprites))

env = UnityPy.load(os.path.join(SA, 'Document', 'Document.unity3d'))
raw = None
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read()
    if str(getattr(d, 'm_Name', '')) != 'Skin': continue
    sc = d.m_Script
    raw = sc.encode('utf-8','surrogateescape') if isinstance(sc, str) else bytes(sc)
    break

t = delim.parse_table(raw, name='Skin', decode=True)
osch = delim.build_schema(delim.fields_for('Skin')[0], len(t['dict_key_types']))
onames = [s[2] for s in osch]
lay = E.parse_layout(raw)
pool = list(lay['pool'])
pindex = {}
for i, s in enumerate(pool): pindex.setdefault(s, i)
added = []
def pid(s):
    if s is None or s == '': return pindex.get('', 0xFFFFFFFF)
    if s not in pindex:
        pindex[s] = len(pool); pool.append(s); added.append(s)
    return pindex[s]

fixes = []
rows = []
for i, r in enumerate(t['rows']):
    key = list(t['dict'][i]['key'])
    vals = {fn: r.get(fn) for fn in onames}
    ch = False
    for fld, alt in (('m_HeroHead', 'HeroHead_%d'), ('m_HeroBust', 'HeroBust_%d')):
        v = vals.get(fld)
        if not v or v in sprites: continue
        bid = vals.get('m_ID')
        cand = alt % bid
        if cand in sprites:
            fixes.append((key[0], fld, v, cand))
            vals[fld] = cand
            ch = True
    for (off, ty, fn, kind, sub) in osch:
        vv = vals.get(fn)
        if kind == 'poolstr' and isinstance(vv, str): pid(vv)
        elif kind == 'pstrarr' and isinstance(vv, list):
            for x in vv:
                if isinstance(x, str): pid(x)
        elif kind == 'pstrarr2' and isinstance(vv, list):
            for z in vv:
                for x in (z or []):
                    if isinstance(x, str): pid(x)
    rows.append((key, R.encode_row(osch, vals, pindex)))

print('fixes', len(fixes))
for f in fixes: print('  skin', f[0], f[1], f[2], '->', f[3])

if fixes:
    out = E.build_fresh(raw, lay, rows, added, len(t['dict_key_types']))
    open(r'D:\Yx\WOR\_docs\backport154\Skin.bytes', 'wb').write(out)
    print('wrote Skin.bytes', len(out))