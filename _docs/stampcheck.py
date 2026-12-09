# -*- coding: utf-8 -*-
import json, os, hashlib
p = r'D:\Yx\WOR\dlc-delivery.json'
d = json.load(open(p, encoding='utf-8'))
print('keys', list(d.keys()))
s = json.dumps(d, ensure_ascii=False)
for kw in ('BG_OneYearLoginLoading', 'fx_ui_login_fire', 'shots', 'loading'):
    print(kw, 'in stamp?', kw in s)
# 打印文件类字段结构
for k, v in d.items():
    if isinstance(v, dict):
        print(k, 'dict', len(v), 'sample', list(v.items())[:1])
    elif isinstance(v, list):
        print(k, 'list', len(v), 'sample', v[:1])
    else:
        print(k, type(v).__name__, str(v)[:60])