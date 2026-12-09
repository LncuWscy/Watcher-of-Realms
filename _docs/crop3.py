
from PIL import Image
im = Image.open(r"C:\Users\LncuWscy\Desktop\QQ20261206-041954.png")
print(im.size)
# talent text area below 天赋
im.crop((620, 300, 1160, 400)).resize((540*4, 100*4), Image.LANCZOS).save(r"D:\Yx\WOR\_docs\z1.png")
# skill icons
im.crop((620, 400, 1160, 500)).resize((540*4, 100*4), Image.LANCZOS).save(r"D:\Yx\WOR\_docs\z2.png")
im2 = Image.open(r"C:\Users\LncuWscy\Desktop\QQ20261206-043314.png")
im2.crop((0, 150, 700, 400)).resize((700*3, 250*3), Image.LANCZOS).save(r"D:\Yx\WOR\_docs\z3.png")
print("ok")
