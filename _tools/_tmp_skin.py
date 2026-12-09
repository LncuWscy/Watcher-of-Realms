# -*- coding: utf-8 -*-
"""2371 的皮肤 2371100 资源是否存在。"""
import sys, os
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import hero_cfg

SA = r"D:\Yx\WOR\Watcher of Realms_Data\StreamingAssets"

# m_HeroAllSkin = [2371100]
for skin in (2371100,):
    print("皮肤 id:", skin)
    hits = []
    for dp, _, fns in os.walk(SA):
        for fn in fns:
            if str(skin) in fn:
                hits.append(os.path.relpath(os.path.join(dp, fn), SA))
    print("  资源:", len(hits))
    for h in hits[:10]:
        print("     ", h)
    print()

# Unit 2371 的全部皮肤字段
u = hero_cfg._unit().get(2371)
print("m_HeroAllSkin:", u.get('m_HeroAllSkin'))
print("m_HeroAdvancedSkin:", u.get('m_HeroAdvancedSkin'))
print()
# 检查 Skin 表
skins = hero_cfg._rows('Skin')
print("Skin 表行数:", len(skins))
mine = [r for r in skins if int(r.get('m_ID') or r.get('ID') or 0) == 2371100]
print("2371100 的 Skin 行:", mine if mine else "无")
