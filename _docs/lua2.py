import re
p = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets\lua\logic.bin'
raw = open(p, 'rb').read()
dec = raw.translate(bytes(i ^ 42 for i in range(256)))
for pat in (b'TeachingSceneBackdrop', b'FullScreenSplash', b'LoginLoadingBG', b'Loading_Guide', b'OneYearLogin'):
    idx = [m.start() for m in re.finditer(re.escape(pat), dec)][:3]
    print('===', pat, len(idx))
    for i in idx[:2]:
        print('   ', dec[max(0,i-120):i+120])