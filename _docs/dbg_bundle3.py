# -*- coding: utf-8 -*-
import os, sys, hashlib, json
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = "2019.4.40f1"
OLD = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'

def sig(p):
    """按 (类型, 名字, 内容摘要) 排序后算总指纹，忽略序列化头差异。"""
    env = UnityPy.load(p)
    parts = []
    for o in env.objects:
        nm = ''
        try:
            d = o.read()
            nm = str(getattr(d, 'm_Name', '') or '')
        except Exception:
            pass
        try:
            raw = o.get_raw_data()
        except Exception:
            raw = b''
        parts.append((o.type.name, nm, hashlib.md5(raw).hexdigest()))
    parts.sort()
    return parts

d = json.load(open(r'D:\Yx\WOR\_docs\asset_diff.json', encoding='utf-8'))
sample = [k for k in d['changed'] if k.startswith('UI') or k.startswith('Art')][:10]
for k in sample:
    a = sig(os.path.join(OLD, k)); b = sig(os.path.join(NEW, k))
    same_types = [x[0] for x in a] == [x[0] for x in b]
    same_names = [x[1] for x in a] == [x[1] for x in b]
    same_hash = [x[2] for x in a] == [x[2] for x in b]
    print('%-52s types=%-5s names=%-5s content=%-5s  objs %d->%d' % (
        k.split('\\')[-1], same_types, same_names, same_hash, len(a), len(b)))
