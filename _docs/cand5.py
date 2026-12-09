import os
from PIL import Image
SRC = r'D:\Yx\WOR\_docs\allbg'
cands = ['Loading_BG_Xiuxian_01','Loading_BG_Xiuxian_02','Loading_BG_Xiuxian_03','Loading_BG_Xiuxian_04',
         'Loading_ActivityWarrior_01','Loading_ActivityWarrior_02','Loading_ActivityWarrior_03','Loading_ActivityWarrior_04',
         'Loading_BG_EXPStage','Loading_BG_GoldStage','Loading_Qinming_01','Loading_Qinming_02','Loading_Qinming_03',
         'Loading_BG_BossRush_Boss_5101','Loading_BG_BossRush_Boss_5110','Loading_LittleSkeleton_01']
avail = [c for c in cands if os.path.exists(os.path.join(SRC, c + '.png'))]
cols = 3; rows = (len(avail)+cols-1)//cols
W, H = 400, 200
sheet = Image.new('RGB', (W*cols, H*max(rows,1)), (25,25,25))
for i, f in enumerate(avail):
    im = Image.open(os.path.join(SRC, f + '.png')).convert('RGB')
    im.thumbnail((390, 180))
    sheet.paste(im, ((i%cols)*W+5, (i//cols)*H+5))
sheet.save(r'D:\Yx\WOR\_docs\cand5.png')
for i,f in enumerate(avail): print(i, f)