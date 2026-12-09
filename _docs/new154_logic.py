# -*- coding: utf-8 -*-
import re, io
p = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\lua\logic.bin'
raw = open(p,'rb').read()
dec = raw.translate(bytes(i ^ 42 for i in range(256)))
print('size', len(raw), 'head', dec[:60])
for pat in [b'Unit_m_mName', b'm_mName', b'GetLanguageValue', b'AllLanguage', b'GetHIDByLanId', b'LanguageMgr']:
    idx=[m.start() for m in re.finditer(re.escape(pat), dec)][:5]
    print(pat, len(idx), idx[:5])
    for i in idx[:2]:
        print('   ', dec[max(0,i-90):i+110])
