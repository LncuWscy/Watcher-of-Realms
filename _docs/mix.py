import os
from PIL import Image
SRC = r'D:\Yx\WOR\_docs\allbg'
rows = []
for f in os.listdir(SRC):
    if not f.endswith('.png'):
        continue
    try:
        im = Image.open(os.path.join(SRC, f)).convert('RGB').resize((64, 32))
    except Exception:
        continue
    px = list(im.getdata())
    n = len(px)
    green = sum(1 for r,g,b in px if g > r+10 and g > b+10 and g > 60)
    warm  = sum(1 for r,g,b in px if r > 120 and r > b+40 and g > b)
    if green/n > 0.22 and warm/n > 0.12:
        rows.append((round(green/n,2), round(warm/n,2), f))
rows.sort(key=lambda x: -(x[0]+x[1]))
print('hits', len(rows))
for x in rows[:25]: print(x)