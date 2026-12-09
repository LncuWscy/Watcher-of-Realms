import os
from PIL import Image
SRC = r'D:\Yx\WOR\_docs\allbg'
cands = ['Alink01','Alink02','Alink03','Alink04','Alink05','9030_pic_1','9030_pic_2','9030_pic_3','9030_pic_4','9030_pic_5']
avail = [c for c in cands if os.path.exists(os.path.join(SRC, c + '.png'))]
cols = 2; rows = (len(avail)+cols-1)//cols
W, H = 620, 290
sheet = Image.new('RGB', (W*cols, H*max(rows,1)), (25,25,25))
for i, f in enumerate(avail):
    im = Image.open(os.path.join(SRC, f + '.png')).convert('RGB')
    im.thumbnail((610, 275))
    sheet.paste(im, ((i%cols)*W+5, (i//cols)*H+5))
sheet.save(r'D:\Yx\WOR\_docs\alink.png')
for i,f in enumerate(avail): print(i, f)