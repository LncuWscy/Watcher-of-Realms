import os
from PIL import Image
SRC = r'D:\Yx\WOR\_docs\allbg'
cands = ['Loading_anniversary3rd_01','Loading_anniversary3rd_02','Loading_anniversary3rd_03','Loading_anniversary3rd_04',
         'Loading_easter_01','Loading_easter_02','Loading_cooperation_matching_01','Loading_arcadia_spring_01',
         'Loading_CulturalTravel_01','Loading_CulturalTravel_02','Loading_CulturalTravel_03','Loading_Dracula_01']
avail = [c for c in cands if os.path.exists(os.path.join(SRC, c + '.png'))]
cols = 3; rows = (len(avail)+cols-1)//cols
W, H = 400, 200
sheet = Image.new('RGB', (W*cols, H*rows), (25,25,25))
for i, f in enumerate(avail):
    im = Image.open(os.path.join(SRC, f + '.png')).convert('RGB')
    im.thumbnail((390, 180))
    sheet.paste(im, ((i%cols)*W+5, (i//cols)*H+5))
sheet.save(r'D:\Yx\WOR\_docs\cand3.png')
for i,f in enumerate(avail): print(i, f)