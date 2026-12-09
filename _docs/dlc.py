import os
from PIL import Image
SRC = r'D:\Yx\WOR\_docs\allbg'
cands = ['dlc_game_loading_bg_%02d' % i for i in range(7)]
avail = [c for c in cands if os.path.exists(os.path.join(SRC, c + '.png'))]
print('avail', avail)
cols = 3; rows = (len(avail)+cols-1)//cols
W, H = 400, 200
sheet = Image.new('RGB', (W*cols, H*max(rows,1)), (25,25,25))
for i, f in enumerate(avail):
    im = Image.open(os.path.join(SRC, f + '.png')).convert('RGB')
    im.thumbnail((390, 180))
    sheet.paste(im, ((i%cols)*W+5, (i//cols)*H+5))
sheet.save(r'D:\Yx\WOR\_docs\dlc.png')
print('ok')