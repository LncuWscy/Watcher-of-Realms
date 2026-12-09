# -*- coding: utf-8 -*-
"""给 global54_localization.lua 补 2347 / 2366 / 2369 的中文名与称号。

格式：return {["Unit"]={"getter"="GetValue_ByID","keys"=1,"rows"={"<id>"={"m_mName"=..., ...}}}
值是 Lua 长字符串转义（\ddd 十进制字节）。
"""
import io, re, json

P = r'D:\Yx\WOR\_tools\global54_localization.lua'
src = io.open(P, encoding='utf-8', errors='ignore').read()

def esc(s):
    out = []
    for ch in s:
        b = ch.encode('utf-8')
        if len(b) == 1 and 32 <= b[0] < 127 and ch not in ('"', '\\'):
            out.append(ch)
        else:
            out.append('\\%03d' % b[0] if len(b) == 1 else ''.join('\\%03d' % x for x in b))
    return ''.join(out)

add = {
    '2347': {'m_mName': '伊希尔卓菈', 'm_mHeroDesignation': '春之挽歌'},
    '2366': {'m_mName': '瑟芮妮缇', 'm_mHeroDesignation': '白银之歌游骑'},
    '2369': {'m_mName': '瑟芮妮缇', 'm_mHeroDesignation': '白银之歌游骑'},
}

for hid, fields in add.items():
    if ('["%s"]' % hid) in src:
        print(hid, 'already present, skip')
        continue
    parts = []
    for k, v in fields.items():
        parts.append('["%s"]="%s"' % (k, esc(v)))
    block = '["%s"]={%s}' % (hid, ','.join(parts))
    # 插到 Unit.rows 的开头
    marker = '["Unit"]={["getter"]="GetValue_ByID",["keys"]=1,["rows"]={'
    if marker not in src:
        print('marker missing')
        break
    src = src.replace(marker, marker + block + ',', 1)
    print(hid, 'inserted')

io.open(P, 'w', encoding='utf-8').write(src)
print('written', len(src))