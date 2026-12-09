import os
from PIL import Image
SRC = r'D:\Yx\WOR\_docs\allbg'
rows = []
for f in os.listdir(SRC):
    if not f.startswith('card_bg_') or not f.endswith('.png'):
        continue
    try:
        im = Image.open(os.path.join(SRC, f)).convert('RGB')
    except Exception:
        continue
    im2 = im.resize((64, 32))
    px = list(im2.getdata())
    n = len(px)
    green = sum(1 for r,g,b in px if g > r+8 and g > b+8)
    warm  = sum(1 for r,g,b in px if r > 110 and r > b+30)
    if green/n > 0.25 and warm/n > 0.10:
        rows.append((round(green/n,2), round(warm/n,2), f))
rows.sort(key=lambda x: -(x[0]+x[1]))
print('hits', len(rows))
for x in rows[:20]: print(x)