# -*- coding: utf-8 -*-
import json, io
d = json.load(io.open(r'D:\Yx\WOR\_docs\hero_blocks.json', encoding='utf-8'))
for hid in ('2439','2380','2377','2422'):
    print('#'*10, hid)
    for r in d[hid]:
        en = (r['en'] or '').replace('\n', ' ')
        cn = (r['cn'] or '').replace('\n', ' ')
        print('%d\n  EN: %s\n  CN: %s' % (r['idx'], en[:150], cn[:150]))
