import re
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\lua\logic.bin'
OLD = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\lua\logic.bin'
def dec(p):
    return open(p,'rb').read().translate(bytes(i ^ 42 for i in range(256)))
pat = re.compile(rb'BG_[A-Za-z0-9_]+')
a = set(m.group(0).decode() for m in pat.finditer(dec(OLD)))
b = set(m.group(0).decode() for m in pat.finditer(dec(NEW)))
print('OLD BG_', len(a))
print('NEW BG_', len(b))
print('--- new only ---')
for x in sorted(b - a): print('  ', x)
print('--- old only ---')
for x in sorted(a - b): print('  ', x)