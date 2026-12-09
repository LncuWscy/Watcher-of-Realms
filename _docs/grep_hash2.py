
import re
p = r"D:\Yx\WOR\WOR_Offline\il2cpp\out\dump.cs"
lines = open(p, encoding="utf-8", errors="replace").read().split(chr(10))
for i,l in enumerate(lines):
    if 'StringToHash' in l or 'GetHashKey' in l or 'GetNameHash' in l:
        print(i, l.strip())
