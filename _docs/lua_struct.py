
# -*- coding: utf-8 -*-
import io, re
p = r"D:\Yx\WOR\_tools\global54_localization.lua"
src = io.open(p, encoding="utf-8", errors="replace").read()
print("len", len(src))
print("head:", src[:120].replace(chr(10),"\\n"))
# find table markers
for m in re.finditer(r'\["([A-Za-z0-9_]+)"\]=\{\["getter"\]="([A-Za-z0-9_]+)",\["keys"\]=(\d+)', src):
    print("table", m.group(1), "getter", m.group(2), "keys", m.group(3), "at", m.start())
print("tail:", src[-200:].replace(chr(10),"\\n"))
