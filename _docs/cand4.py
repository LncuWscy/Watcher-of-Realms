import os
from PIL import Image
SRC = r'D:\Yx\WOR\_docs\allbg'
files = sorted(f[:-4] for f in os.listdir(SRC) if f.endswith('.png'))
pick = [f for f in files if 'dice' in f.lower() or 'guilddragon' in f.lower() or 'WeekBoss' in f]
print('pick', len(pick))
cols = 3; rows = (len(pick)+cols-1)//cols
W, H = 400, 200
sheet = Image.new('RGB', (W*cols, H*max(rows,1)), (25,25,25))
for i, f in enumerate(pick):
    im = Image.open(os.path.join(SRC, f + '.png')).convert('RGB')
    im.thumbnail((390, 180))
    sheet.paste(im, ((i%cols)*W+5, (i//cols)*H+5))
sheet.save(r'D:\Yx\WOR\_docs\cand4.png')
for i,f in enumerate(pick): print(i, f)