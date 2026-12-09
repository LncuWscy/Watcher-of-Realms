# -*- coding: utf-8 -*-
import os, json, hashlib, struct
p = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\lua\logic.bin'
raw = open(p, 'rb').read()
dec = raw.translate(bytes(i ^ 42 for i in range(256)))
print('logic.bin', len(raw), 'sha', hashlib.md5(raw).hexdigest()[:12])
for kw in (b'fx_ui_login_fire', b'BG_OneYearLoginLoading'):
    i = dec.find(kw)
    print(kw, 'len', len(kw), 'at', i, 'prefix byte', dec[i-1] if i>0 else None, hex(dec[i-1]) if i>0 else '')
# dlc-delivery 是否盖章 logic.bin
d = json.load(open(r'D:\Yx\WOR\dlc-delivery.json', encoding='utf-8'))
s = json.dumps(d)
print('logic.bin stamped?', 'lua/logic.bin' in s or 'logic.bin' in s)
# 找全部出现次数
print('login_fire count', dec.count(b'fx_ui_login_fire'))
print('OneYear count', dec.count(b'BG_OneYearLoginLoading'))