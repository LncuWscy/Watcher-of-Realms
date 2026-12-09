# -*- coding: utf-8 -*-
import os
from PIL import Image
SRC = r'D:\Yx\WOR\_docs\texout4'
files = sorted(f for f in os.listdir(SRC) if f.endswith('.png'))
print(len(files))
thumbs = []
for f in files:
    im = Image.open(os.path.join(SRC, f)).convert('RGB')
    im.thumbnail((480, 220))
    thumbs.append((f, im))
cols = 2
rows = (len(thumbs) + cols - 1) // cols
W, H = 490, 250
sheet = Image.new('RGB', (W * cols, H * rows), (30, 30, 30))
for i, (f, im) in enumerate(thumbs):
    x = (i % cols) * W + 5
    y = (i // cols) * H + 5
    sheet.paste(im, (x, y))
sheet.save(r'D:\Yx\WOR\_docs\guide_sheet.png')
print('saved', sheet.size)
for i, (f, _) in enumerate(thumbs):
    print(i, f)