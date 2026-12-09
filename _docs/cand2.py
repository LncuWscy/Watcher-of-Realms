import os
from PIL import Image
SRC = r'D:\Yx\WOR\_docs\allbg'
cands = ['BG_Chapter8','BG_MoChao','BG_BugHole','BG_EvilFarm','BG_VillageStage','BG_TowerClimb',
         'BG_BaiTa','BG_EquipStageBg','Bg_YiJi','BG_EquipSecretRealm','BG_TowerClimb','BG_arcadia_loading_01',
         'BG_arcadia_loading_02','BG_ZhiXuZhenYing_Loading','BG_Guardingtaya_loading_01']
avail = [c for c in cands if os.path.exists(os.path.join(SRC, c + '.png'))]
cols = 3; rows = (len(avail)+cols-1)//cols
W, H = 400, 200
sheet = Image.new('RGB', (W*cols, H*rows), (25,25,25))
for i, f in enumerate(avail):
    im = Image.open(os.path.join(SRC, f + '.png')).convert('RGB')
    im.thumbnail((390, 180))
    sheet.paste(im, ((i%cols)*W+5, (i//cols)*H+5))
sheet.save(r'D:\Yx\WOR\_docs\cand2.png')
print('saved', sheet.size)
for i,f in enumerate(avail): print(i, f)