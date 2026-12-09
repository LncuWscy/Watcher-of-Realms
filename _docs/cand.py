# -*- coding: utf-8 -*-
import os
from PIL import Image
SRC = r'D:\Yx\WOR\_docs\allbg'
OUT = r'D:\Yx\WOR\_docs\cand.png'
cands = ['Loading_titan_01','Loading_titan_02','Loading_titan_03','Loading_titan_04',
         'activity_guilddragon_bg_01','activity_guilddragon_bg_02','gvg_loading_bg',
         'fx_ui_new_Faction_loading_BG_01','dlc_game_loading_bg_00','Loading_arcadia_spring_01',
         'Loading_LittleSkeleton_01','Loading_Twoheadsboss','Loading_MultiPlayerBoss_01','Loading_SRPGEndGame_01',
         'Loading_Qinming_01','Loading_Qinming_02']
avail = [c for c in cands if os.path.exists(os.path.join(SRC, c + '.png'))]
print('avail', len(avail))
cols = 4
rows = (len(avail) + cols - 1) // cols
W, H = 300, 155
sheet = Image.new('RGB', (W*cols, H*rows), (25,25,25))
for i, f in enumerate(avail):
    im = Image.open(os.path.join(SRC, f + '.png')).convert('RGB')
    im.thumbnail((290, 135))
    sheet.paste(im, ((i % cols)*W+5, (i//cols)*H+5))
sheet.save(OUT)
print('saved', sheet.size)
for i, f in enumerate(avail):
    print(i, f)