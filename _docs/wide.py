import os
from PIL import Image
SRC = r'D:\Yx\WOR\_docs\allbg'
sel = []
for f in sorted(os.listdir(SRC)):
    if not f.endswith('.png'):
        continue
    try:
        im = Image.open(os.path.join(SRC, f))
    except Exception:
        continue
    if im.width >= 1900 and 880 <= im.height <= 960:
        sel.append(f)
print('count', len(sel))
json = open(r'D:\Yx\WOR\_docs\wide.txt', 'w', encoding='utf-8')
for f in sel: json.write(f + chr(10))
json.close()
for f in sel: print(f)