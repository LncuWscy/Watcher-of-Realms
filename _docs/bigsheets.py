import os
from PIL import Image
SRC = r'D:\Yx\WOR\_docs\allbg'
files = sorted(f for f in os.listdir(SRC) if f.endswith('.png'))
batch = 120
for bi in range(0, len(files), batch):
    chunk = files[bi:bi+batch]
    cols = 8
    rows = (len(chunk)+cols-1)//cols
    W, H = 200, 105
    sheet = Image.new('RGB', (W*cols, H*rows), (20,20,20))
    for i, f in enumerate(chunk):
        try:
            im = Image.open(os.path.join(SRC, f)).convert('RGB')
        except Exception:
            continue
        im.thumbnail((195, 100))
        sheet.paste(im, ((i%cols)*W+2, (i//cols)*H+2))
    sheet.save(r'D:\Yx\WOR\_docs\big%02d.png' % (bi//batch))
    print('sheet', bi//batch, len(chunk), sheet.size)