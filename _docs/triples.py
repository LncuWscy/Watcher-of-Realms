# -*- coding: utf-8 -*-
"""把 CN 池块解析成 (name, desc, simple) 三元组序列，并按行序挂到技能 id 上。"""
import sys, struct, json, io, re
sys.path.insert(0, 'D:/Yx/WOR/WOR_Offline/server')
import muf_encode as E, delim, UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
DOC = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\Document'

env = UnityPy.load(DOC + r'\AllLanguageCN.unity3d')
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); sc = d.m_Script
    b = sc.encode('utf-8','surrogateescape') if isinstance(sc,str) else bytes(sc)
    break
pool = E.parse_layout(b)['pool']

env = UnityPy.load(DOC + r'\Document.unity3d')
tabs = {}
for o in env.objects:
    if o.type.name != 'TextAsset': continue
    d = o.read(); nm = str(getattr(d, 'm_Name', ''))
    sc = d.m_Script
    tabs[nm] = sc.encode('utf-8','surrogateescape') if isinstance(sc, str) else bytes(sc)
t = delim.parse_table(tabs['Skill'], name='Skill')
roworder = []
seen = {}
for i, e in enumerate(t['dict']):
    sid, lv = e['key']
    if lv != 1: continue
    roworder.append((i, sid, t['rows'][i]))

def is_desc(s):
    return s and (s.startswith('<color') or s.startswith('每') or s.startswith('开启') or
                  s.startswith('普通') or s.startswith('场') or s.startswith('附近') or
                  s.startswith('受到') or s.startswith('在场') or s.startswith('对') or
                  s.startswith('使用') or s.startswith('释放') or s.startswith('天赋') or
                  s.startswith('终结') or s.startswith('进入') or s.startswith('若') or
                  s.startswith('当') or s.startswith('目标') or s.startswith('追') or
                  s.startswith('阵') or s.startswith('可') or s.startswith('强') or
                  s.startswith('怒') or s.startswith('附') or s.startswith('结束') or
                  len(s) > 22)

BLOCKS = {2439: (44461, 44509), 2377: (44546, 44551), 2380: (44486, 44509), 2422: (44579, 44604)}
out = {}
for hid, (lo, hi) in BLOCKS.items():
    seq = []
    for i in range(lo, hi+1):
        s = pool[i] or ''
        seq.append((i, s))
    # 解析：名字(短、无标点开头) 紧跟 desc
    triples = []
    k = 0
    while k < len(seq):
        idx, s = seq[k]
        nxt = seq[k+1][1] if k+1 < len(seq) else ''
        if not is_desc(s) and s and not s.startswith('伤害') and not s.startswith('减少') and not s.startswith('技能') and not s.startswith('怒气'):
            triples.append({'name': s, 'name_idx': idx, 'desc': '', 'desc_idx': None})
            if nxt and is_desc(nxt):
                triples[-1]['desc'] = nxt
                triples[-1]['desc_idx'] = seq[k+1][0]
                k += 1
        else:
            if triples:
                triples[-1].setdefault('extra', []).append({'idx': idx, 'text': s})
            else:
                triples.append({'name': '', 'name_idx': None, 'desc': s, 'desc_idx': idx})
        k += 1
    out[hid] = triples
    print('=== %d triples=%d' % (hid, len(triples)))
    for tr in triples:
        print('   %-12s | %s' % (tr['name'][:12], (tr['desc'] or '')[:50].replace('\n',' ')))
json.dump({str(k): v for k, v in out.items()}, io.open(r'D:\Yx\WOR\_docs\triples.json','w',encoding='utf-8'), ensure_ascii=False, indent=1)
