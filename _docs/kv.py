import os
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'
for d in ('Art','UI'):
    p = os.path.join(NEW, d)
    for f in sorted(os.listdir(p)):
        fl = f.lower()
        if any(k in fl for k in ('keyart','kv','splash','title','logo','main_visual','newyear','anniv')):
            print(d, f, os.path.getsize(os.path.join(p, f)))