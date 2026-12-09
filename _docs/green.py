import os
from PIL import Image
SRC = r'D:\Yx\WOR\_docs\allbg'
files = sorted(f for f in os.listdir(SRC) if f.endswith('.png'))
cand = []
for f in files:
    try:
        im = Image.open(os.path.join(SRC, f)).convert('RGB')
    except Exception:
        continue
    im2 = im.resize((32, 16))
    px = list(im2.getdata())
    r = sum(p[0] for p in px) / len(px)
    g = sum(p[1] for p in px) / len(px)
    b = sum(p[2] for p in px) / len(px)
    # 绿为主、且不太暗（森林白天）
    if g > r * 1.12 and g > b * 1.15 and g > 80:
        cand.append((round(g, 1), f))
cand.sort(reverse=True)
print('green-ish', len(cand))
for s, f in cand[:30]:
    print(s, f)