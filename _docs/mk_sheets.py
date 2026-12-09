# -*- coding: utf-8 -*-
import os
from PIL import Image
SRC = r'D:\Yx\WOR\_docs\allbg'
OUT = r'D:\Yx\WOR\_docs\sheets'
os.makedirs(OUT, exist_ok=True)
files = sorted(f for f in os.listdir(SRC) if f.endswith('.png'))
print('total', len(files))
B = 16
for bi in range(0, len(files), B):
    batch = files[bi:bi+B]
    sheet = Image.new('RGB', (4*260, 4*140), (25,25,25))
    for i, f in enumerate(batch):
        im = Image.open(os.path.join(SRC, f)).convert('RGB')
        im.thumbnail((250, 125))
        x = (i % 4) * 260 + 5
        y = (i // 4) * 140 + 5
        sheet.paste(im, (x, y))
    sheet.save(os.path.join(OUT, 'b%02d.png' % (bi // B)))
print('sheets', (len(files)+B-1)//B)