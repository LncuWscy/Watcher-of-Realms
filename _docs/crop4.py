
from PIL import Image
im = Image.open(r"C:\Users\LncuWscy\Desktop\QQ20261206-043305.png").convert("RGB")
print(im.size)
c = im.crop((700, 320, 1170, 460))
lut = [min(255, int((i/255.0)**0.30*255)) for i in range(256)]
c = c.point(lut*3).resize((470*4, 140*4), Image.LANCZOS)
c.save(r"D:\Yx\WOR\_docs\g_talent_txt.png")
im2 = Image.open(r"C:\Users\LncuWscy\Desktop\QQ20261206-043314.png").convert("RGB")
c2 = im2.crop((0, 180, 700, 460)).point(lut*3).resize((700*3, 280*3), Image.LANCZOS)
c2.save(r"D:\Yx\WOR\_docs\g_awak_txt.png")
print("ok")
