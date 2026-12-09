import re
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\lua\logic.bin'
d = open(NEW,'rb').read().translate(bytes(i ^ 42 for i in range(256)))
pat = re.compile(rb'[A-Za-z][A-Za-z0-9_]{4,50}')
seen = set()
for m in pat.finditer(d):
    s = m.group(0)
    if b'login' in s.lower() and s not in seen:
        seen.add(s)
for s in sorted(seen):
    print(s.decode())