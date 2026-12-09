import os
SRC = r'D:\Yx\WOR\_docs\allbg'
files = sorted(f[:-4] for f in os.listdir(SRC) if f.endswith('.png'))
kw = ('Login','login','Splash','splash','Loading','loading','Start','start','Main','main','Chapter','Dragon','dragon')
for f in files:
    if any(k in f for k in kw):
        print(f)