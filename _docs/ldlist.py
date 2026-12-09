import os
SRC = r'D:\Yx\WOR\_docs\allbg'
files = sorted(f[:-4] for f in os.listdir(SRC) if f.endswith('.png'))
ld = [f for f in files if f.lower().startswith('loading') or f.lower().startswith('bg_')]
print('count', len(ld))
for f in ld:
    print(f)