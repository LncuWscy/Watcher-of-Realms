
# -*- coding: utf-8 -*-
import re
p = r"D:\Yx\WOR\WOR_Offline\il2cpp\out\dump.cs"
txt = open(p, encoding="utf-8", errors="replace").read()
# 找所有含 Hash 的方法声明
pat = re.compile(r'^\s*(?:public|private|internal|protected|static)[^\n]*\b([A-Za-z_][A-Za-z0-9_]*Hash[A-Za-z0-9_]*)\s*\([^\n]*', re.M)
names = {}
for m in pat.finditer(txt):
    names.setdefault(m.group(1), 0)
    names[m.group(1)] += 1
print("hash-ish methods:", len(names))
for n in sorted(names): print("  ", n, names[n])
