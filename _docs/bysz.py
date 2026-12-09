import os
SRC = r'D:\Yx\WOR\_docs\allbg'
fs = [(f, os.path.getsize(os.path.join(SRC, f))) for f in os.listdir(SRC) if f.endswith('.png')]
fs.sort(key=lambda x: -x[1])
print('total', len(fs))
for f, s in fs[:40]:
    print('%8.2f MB  %s' % (s/1048576, f))