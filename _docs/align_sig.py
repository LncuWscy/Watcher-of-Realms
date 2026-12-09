# -*- coding: utf-8 -*-
"""用 [xxx] 占位符签名把 CN 池块文本与 EN 池块文本对齐，再挂到技能 id 上。"""
import sys, struct, re, json, io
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
    C, per = lay['C'], lay['dbs']//lay['ec']
    refs = {}
    for i in range(lay['ec']):
        k, off = struct.unpack_from('<II', b, C+8+per*i)
        idx = struct.unpack_from('<I', b, off)[0]
        refs.setdefault(idx, []).append(k)
    return lay['pool'], refs

cnp, cnr = lang(DOC + r'\AllLanguageCN.unity3d')
enp, enr = lang(DOC + r'\AllLanguageEN.unity3d')
cn_of = {}
for idx, ks in cnr.items():
    for k in ks: cn_of.setdefault(k, cnp[idx])

def sig(s):
    return tuple(sorted(re.findall(r'\[[0-9A-Za-z_,]+\]', s or '')))

RANGES = {'2439': [(43662,43714)], '2380': [(43715,43721),(43774,43774),(43779,43780)],
          '2377': [(43736,43753)], '2422': [(43775,43782),(43783,43801)]}
out = {}
for hid, rgs in RANGES.items():
    rows = []
    for lo, hi in rgs:
        for i in range(lo, hi+1):
            en = enp[i] if i < len(enp) else ''
            cn = ''
            for k in enr.get(i, []):
                if cn_of.get(k): cn = cn_of[k]; break
            rows.append({'idx': i, 'en': en, 'cn': cn, 'sig': sig(en)})
    out[hid] = rows
json.dump(out, io.open(r'D:\Yx\WOR\_docs\aligned_blocks.json','w',encoding='utf-8'), ensure_ascii=False, indent=1)
for hid, rows in out.items():
    print('===', hid, len(rows))
    for r in rows:
        print('%d [%s] %s' % (r['idx'], ','.join(r['sig'])[:40], (r['cn'] or '')[:40].replace('\n',' ')))
