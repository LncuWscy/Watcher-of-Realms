
# -*- coding: utf-8 -*-
from PIL import Image
import os
src = r"C:\Users\LncuWscy\Desktop\QQ20261206-041954.png"
im = Image.open(src)
print(im.size)
# 天赋区域 (右侧): x 730..1100, y 300..420
crop = im.crop((700, 290, 1160, 430)).resize((460*3, 140*3), Image.LANCZOS)
crop.save(r"D:\Yx\WOR\_docs\crop_talent.png")
# 觉醒页左侧文字
im2 = Image.open(r"C:\Users\LncuWscy\Desktop\QQ20261206-043314.png")
c2 = im2.crop((0, 120, 460, 320)).resize((460*3, 200*3), Image.LANCZOS)
c2.save(r"D:\Yx\WOR\_docs\crop_awak.png")
print("ok")
