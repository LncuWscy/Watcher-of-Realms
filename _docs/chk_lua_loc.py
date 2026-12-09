# -*- coding: utf-8 -*-
import io, re
p = r'D:\Yx\WOR\_tools\global54_localization.lua'
src = io.open(p, encoding='utf-8', errors='ignore').read()
print('size', len(src))
for k in ('2347','2369','2366','2439','2377','2380','2422'):
    hits = [m.start() for m in re.finditer(k, src)][:3]
    print(k, len(hits), [src[max(0,i-60):i+60].replace(chr(10),' ')[:110] for i in hits[:1]])