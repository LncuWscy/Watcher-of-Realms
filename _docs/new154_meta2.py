# -*- coding: utf-8 -*-
import re
p = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\il2cpp_data\Metadata\global-metadata.dat'
d = open(p,'rb').read()
for pat in [b'Unit_m_mName', 'Unit_m_mName'.encode('utf-16-le'), b'm_mName_', b'_m_mName_', b'GetHIDByLanId', b'HID', b'lanId', b'LanId']:
    idx=[m.start() for m in re.finditer(re.escape(pat), d)][:5]
    print(pat, len(idx), idx)
    for i in idx[:2]:
        print('    ', d[max(0,i-80):i+100])
