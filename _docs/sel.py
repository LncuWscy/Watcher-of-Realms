import os
SRC = r'D:\Yx\WOR\_docs\allbg'
files = sorted(f[:-4] for f in os.listdir(SRC) if f.endswith('.png'))
kw = ('kv','title','main','login','Login','splash','Splash','bg_','BG_')
sel = [f for f in files if any(k in f for k in kw)]
print('sel', len(sel))
for f in sel: print(f)