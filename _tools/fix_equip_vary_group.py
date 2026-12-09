# -*- coding: utf-8 -*-
"""修正存档里 group 与套装不一致的异化词条。"""
import sys, json, shutil, time
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
import equip_sys as E, equip_cfg as C

SAVE = r"D:\Yx\WOR\saves\save.json"
bak = SAVE + ".bak-varyfix-" + time.strftime("%Y%m%d_%H%M%S")
shutil.copy2(SAVE, bak)

d = json.load(open(SAVE, encoding='utf-8'))
peqs = (d.get('player') or {}).get('equips') or []
fixed = 0
for e in peqs:
    raw = int(e.get('iVaryEffectId') or 0)
    if not raw:
        continue
    g = raw >> 32
    suit = C.suit(E.suit_of(int(e.get('iItemId') or 0))) or {}
    want = int(suit.get('m_BlessEffectID') or 0)
    if want > 0 and g != want:
        print("修正 uid=%s: group %d -> %d (idx 保持 %d)" % (
            e.get('iItemUid'), g, want, raw & 0xFFFFFFFF))
        e['iVaryEffectId'] = (want << 32) | (raw & 0xFFFFFFFF)
        fixed += 1

if fixed:
    json.dump(d, open(SAVE, 'w', encoding='utf-8'), ensure_ascii=False,
              separators=(',', ':'))
    print("已修正 %d 件，备份: %s" % (fixed, bak.split('\\')[-1]))
else:
    print("无需修正")
