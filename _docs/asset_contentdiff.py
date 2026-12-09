# -*- coding: utf-8 -*-
import os, sys, hashlib, json
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
OLD = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
d = json.load(open(r'D:\Yx\WOR\_docs\asset_diff.json', encoding='utf-8'))
ch = d['changed']
# 抽样 20 个，比较解包后对象内容
sample = [k for k in ch if k.startswith('UI') or k.startswith('Art')][:20]
def digest(p):
    try:
        env = UnityPy.load(p)
        h = hashlib.sha256()
        for o in env.objects:
            try:
                raw = o.get_raw_data()
                h.update(raw)
            except Exception:
                h.update(b'?')
        return h.hexdigest()
    except Exception as e:
        return 'ERR ' + str(e)[:30]

same = diff = err = 0
for k in sample:
    a = os.path.join(OLD, k); b = os.path.join(NEW, k)
    ha, hb = digest(a), digest(b)
    if ha.startswith('ERR') or hb.startswith('ERR'):
        err += 1; print('  ERR', k, ha[:40], hb[:40]); continue
    if ha == hb: same += 1
    else:
        diff += 1; print('  DIFF', k, os.path.getsize(a), os.path.getsize(b))
print('sample=%d same=%d diff=%d err=%d' % (len(sample), same, diff, err))
