import os
from PIL import Image
SRC = r'D:\Yx\WOR\_docs\allbg'
rows = []
for f in os.listdir(SRC):
    if not f.endswith('.png'):
        continue
    try:
        im = Image.open(os.path.join(SRC, f)).convert('RGB')
    except Exception:
        continue
    if im.width < 1400:
        continue
    im2 = im.resize((24, 12))
    px = list(im2.getdata())
    r = sum(p[0] for p in px)/len(px)
    g = sum(p[1] for p in px)/len(px)
    b = sum(p[2] for p in px)/len(px)
    if g > r and g > b and g > 60:
        rows.append((round(g,1), round(r,1), round(b,1), f))
rows.sort(reverse=True)
print('green wide', len(rows))
for x in rows[:25]:
    print(x)