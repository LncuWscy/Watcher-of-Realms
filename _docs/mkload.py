# -*- coding: utf-8 -*-
import os
from PIL import Image
KV = r'D:\Yx\WOR\_docs\alpha'
BG = r'D:\Yx\WOR\_docs\kvout'
OUT = r'D:\Yx\WOR\_docs\loading_new.png'
W, H = 2048, 920
# 底：纯森林

bg = Image.open(os.path.join(BG, 'fx_ui_2026_DLC_KV_loading_bg.png')).convert('RGBA')
bg = bg.resize((W, H), Image.LANCZOS)
# 龙层：kv_02 atlas（RGBA，透明处透出森林底）
dragon = Image.open(os.path.join(KV, 'fx_ui_2026_DLC_KV_loading_02.png')).convert('RGBA')
dragon = dragon.resize((W, H), Image.LANCZOS)
canvas = Image.alpha_composite(bg, dragon)
canvas.convert('RGB').save(OUT)
print('saved', OUT, canvas.size)