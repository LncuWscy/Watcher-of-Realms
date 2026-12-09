
from PIL import Image
im = Image.open(r"C:\Users\LncuWscy\Desktop\QQ20261206-041954.png").convert("RGB")
lut = [min(255, int((i/255.0)**0.35*255)) for i in range(256)]
im.point(lut*3).save(r"D:\Yx\WOR\_docs\bright3.png")
im2 = Image.open(r"C:\Users\LncuWscy\Desktop\QQ20261206-043314.png").convert("RGB")
im2.point(lut*3).save(r"D:\Yx\WOR\_docs\bright4.png")
print("ok")
