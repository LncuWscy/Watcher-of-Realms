# -*- coding: utf-8 -*-
import re
p = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\il2cpp_data\Metadata\global-metadata.dat'
data = open(p,'rb').read()
print('size', len(data), data[:8].hex())
for pat in [b'm_mName', b'Unit_m_mName', b'GetLanguageValue', b'AllLanguage', b'm_mItemName', b'LanguageMgr', b'm_m']:
    idx = [m.start() for m in re.finditer(re.escape(pat), data)][:6]
    print(pat, len(idx), idx[:6])
    for i in idx[:2]:
        print('   ', data[max(0,i-60):i+80])
