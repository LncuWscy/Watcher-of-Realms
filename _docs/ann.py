# -*- coding: utf-8 -*-
import os
from PIL import Image
SRC = r'D:\Yx\WOR\_docs\allbg'
OUT = r'D:\Yx\WOR\_docs\ann.png'
files = sorted(f[:-4] for f in os.listdir(SRC) if f.endswith('.png'))
cands = [f for f in files if 'anniversary' in f.lower() or 'PicStory' in f]
print('cands', len(cands))
cols = 4
rows = (len(cands) + cols - 1) // cols
W, H = 300, 155
sheet = Image.new('RGB', (W*cols, H*rows), (25,25,25))
for i, f in enumerate(cands):
    im = Image.open(os.path.join(SRC, f + '.png')).convert('RGB')
    im.thumbnail((290, 135))
    sheet.paste(im, ((i % cols)*W+5, (i//cols)*H+5))
sheet.save(OUT)
print('saved', sheet.size)
for i, f in enumerate(cands):
    print(i, f)