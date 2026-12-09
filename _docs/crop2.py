
from PIL import Image
im = Image.open(r"C:\Users\LncuWscy\Desktop\QQ20261206-043305.png")  # Garroq
print(im.size)
im.crop((700, 230, 1160, 420)).resize((460*4, 190*4), Image.LANCZOS).save(r"D:\Yx\WOR\_docs\crop_garroq_talent.png")
im.crop((700, 480, 1160, 620)).resize((460*4, 140*4), Image.LANCZOS).save(r"D:\Yx\WOR\_docs\crop_garroq_skills.png")
im2 = Image.open(r"C:\Users\LncuWscy\Desktop\QQ20261206-041954.png")
im2.crop((700, 380, 1160, 640)).resize((460*4, 260*4), Image.LANCZOS).save(r"D:\Yx\WOR\_docs\crop_ser_skill.png")
print("ok")
