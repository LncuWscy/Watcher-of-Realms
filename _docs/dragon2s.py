import os
from PIL import Image
SRC = r'D:\Yx\WOR\_docs\dragon2'
files = sorted(f for f in os.listdir(SRC) if f.endswith('.png'))
cols = 2; rows = (len(files)+cols-1)//cols
W, H = 620, 290
sheet = Image.new('RGB', (W*cols, H*max(rows,1)), (25,25,25))
for i, f in enumerate(files):
    im = Image.open(os.path.join(SRC, f)).convert('RGB')
    im.thumbnail((610, 275))
    sheet.paste(im, ((i%cols)*W+5, (i//cols)*H+5))
sheet.save(r'D:\Yx\WOR\_docs\dragon2.png')
for i,f in enumerate(files): print(i, f)