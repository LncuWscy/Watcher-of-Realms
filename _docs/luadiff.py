import re
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets\lua\logic.bin'
OLD = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\lua\logic.bin'
def dec(p):
    return open(p,'rb').read().translate(bytes(i ^ 42 for i in range(256)))
pat = re.compile(rb'[A-Za-z][A-Za-z0-9_/]{5,60}')
a = set(m.group(0) for m in pat.finditer(dec(OLD)))
b = set(m.group(0) for m in pat.finditer(dec(NEW)))
new_only = sorted(x.decode() for x in (b - a))
print('new-only identifiers', len(new_only))
for x in new_only:
    if any(k in x for k in ('Loading','Login','Splash','BG_','Bg_','bg_','Scene','scene')):
        print('  ', x)