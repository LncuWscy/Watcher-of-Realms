# -*- coding: utf-8 -*-
import os, shutil
import UnityPy
UnityPy.config.FALLBACK_UNITY_VERSION = '2019.4.40f1'
SA  = r'D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets'
NEW = r'F:\Yx\111\Watcher of Realms\WOR\Watcher of Realms_Data\StreamingAssets'

# ---------- 1) 背景图：森林底图 ----------
forest_bundle = os.path.join(NEW, 'UI', 'fx_ui_2026_DLC_KV_loading_bg.unity3d')
envf = UnityPy.load(forest_bundle)
forest_img = None
for o in envf.objects:
    if o.type.name == 'Texture2D':
        d = o.read()
        forest_img = d.image.convert('RGBA')
        print('forest', forest_img.size)
        break
assert forest_img is not None
bgpath = os.path.join(SA, 'UI', 'BG_OneYearLoginLoading.unity3d')
env = UnityPy.load(bgpath)
n = 0
for o in env.objects:
    if o.type.name == 'Texture2D':
        d = o.read()
        d.image = forest_img.resize((d.image.width, d.image.height), Image.LANCZOS) if False else forest_img
        o.save_typetree(d)
        n += 1
print('bg textures replaced', n)
open(bgpath, 'wb').write(env.file.save(packer='lz4'))
print('bg wrote', os.path.getsize(bgpath))

# ---------- 2) 特效：金龙 spine prefab，保持 lua 里的名字 ----------
spine_src = os.path.join(NEW, 'Art', 'fx_ui_stylize_dlc_loading_spine_pub.unity3d')
envs = UnityPy.load(spine_src)
abpath = None
for o in envs.objects:
    if o.type.name != 'AssetBundle':
        continue
    d = o.read()
    d.m_Name = 'art/fx_ui_login_fire.unity3d'
    cont = getattr(d, 'm_Container', []) or []
    newcont = []
    for key, val in cont:
        newkey = key
        if newkey.endswith('.prefab') and 'fx_ui_stylize_dlc_loading_spine_pub' in newkey:
            newkey = 'assets/art/prefabs/effect/ui/fx_ui_login_fire.prefab'
        newcont.append((newkey, val))
    d.m_Container = newcont
    o.save_typetree(d)
    abpath = newcont
    print('AB renamed; containers', [k for k, _ in newcont])
    # deps 加回旧端需要的（森林底图已在 spine 自带 deps 里）
    break
# 根节点改名（lua 不关心节点名，但保持一致）
for o in envs.objects:
    if o.type.name == 'GameObject':
        try:
            d = o.read()
        except Exception:
            continue
        if str(getattr(d, 'm_Name', '')) == 'fx_ui_stylize_dlc_loading_spine_pub':
            d.m_Name = 'fx_ui_login_fire'
            o.save_typetree(d)
            print('root GO renamed')
out = os.path.join(SA, 'Art', 'fx_ui_login_fire.unity3d')
open(out, 'wb').write(envs.file.save(packer='lz4'))
print('fire wrote', os.path.getsize(out))