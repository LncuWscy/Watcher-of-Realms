import os, json
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
OURS = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
p = os.path.join(OURS, 'UI', 'Form_Login.unity3d')
env = UnityPy.load(p)
print('objs', sum(1 for _ in env.objects))
for o in env.objects:
    print(o.type.name, o.path_id)