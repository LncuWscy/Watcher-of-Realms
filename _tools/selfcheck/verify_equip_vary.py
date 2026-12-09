# -*- coding: utf-8 -*-
"""回归：1) 正常异化仍成功 2) 脏数据被纠正 3) 拒绝时回 uid"""
import sys, os, tempfile, json
sys.path.insert(0, r"D:\Yx\WOR\WOR_Offline\server")
tmp = tempfile.mkdtemp(prefix="wor_reg_")
os.environ["WOR_SAVE_PATH"] = os.path.join(tmp, "save.json")
import state, gamedata
state.SAVE_PATH = os.environ["WOR_SAVE_PATH"]
state._data = state._defaults(); state._loaded = True
gamedata._D = None; gamedata.load()
import equip_store as S, equip_workshop as W, equip_handlers as H
import equip_sys as E, equip_cfg as C, hero_cfg
from sdp import w_sbeg, w_pos, w_send, parse_struct, T_SBEG

fails = []
def ck(name, cond, detail=""):
    print("   [%s] %-44s %s" % ("OK" if cond else "!!", name, detail))
    if not cond: fails.append(name)

def cs(*fields):
    b = w_sbeg(0)
    for tag, v in fields: b += w_pos(tag, v)
    return b + w_send(0)

print("① 正常异化（品质 8 可异化套装）")
suits = [r for r in hero_cfg._rows('EquipSuit') if int(r.get('m_BlessEffectID') or 0) > 0]
s0 = suits[0]
item = int((s0.get('m_SuitEquipid') or [])[0])
eq = {"iItemUid": 880001, "iItemId": item, "iStarLvl": 8, "iLevel": 60,
      "iIntensifyExp": 0, "iMasterPoolId": 0, "vMasterAttrList": [], "vViceAttrList": [],
      "iVaryEffectId": 0, "iExclusiveEffectId": 0, "iExtraMasterAttrValue": 0,
      "iReforgeOneAttrId": 0, "uiViceChangeAttrId": 0}
S.refresh(eq, force=True)
doc = gamedata.doc(); doc.setdefault('equips', [])
doc['equips'] = [x for x in doc['equips'] if x.get('iItemUid') != 880001]
doc['equips'].append(eq); gamedata.flush()
for iid in (10010, 10019, 7): gamedata.add_item(iid, 99)
gamedata.add_currency(coin=9999999); gamedata.flush()

ctx = {"cs": cs((0, 880001)), "seq": 1}
body, label = H.HANDLERS[21003](ctx)
ck("21003 预览成功", 'denied' not in label, label)
ck("返回 stTmpEquipData", len(body or b'') > 20, "%dB" % len(body or b''))

ctx2 = {"cs": cs((0, 1)), "seq": 2}
body2, label2 = H.HANDLERS[21043](ctx2)
ck("21043 确认成功", 'denied' not in label2, label2)
saved = [x for x in gamedata.equips() if x.get('iItemUid') == 880001][0]
g = int(saved['iVaryEffectId']) >> 32
ck("落档 group = 套装 BlessEffectID", g == int(s0['m_BlessEffectID']),
   "%d vs %d" % (g, int(s0['m_BlessEffectID'])))
ck("落档后已升星", int(saved['iStarLvl']) == 12, str(saved['iStarLvl']))

print()
print("② 脏数据纠正")
bad = {"iItemUid": 880002, "iItemId": 823021, "iStarLvl": 6, "iLevel": 16,
       "iIntensifyExp": 0, "iMasterPoolId": 304, "vMasterAttrList": [], "vViceAttrList": [],
       "iVaryEffectId": (1004 << 32) | 428, "iExclusiveEffectId": 0,
       "iExtraMasterAttrValue": 0, "iReforgeOneAttrId": 0, "uiViceChangeAttrId": 0}
S.refresh(bad, force=True)
suit = C.suit(E.suit_of(823021)) or {}
ck("group 被纠正到 31004", (int(bad['iVaryEffectId']) >> 32) == int(suit['m_BlessEffectID']),
   str(int(bad['iVaryEffectId']) >> 32))

print()
print("③ 拒绝时回 uid（品质 6 用异化宝石）")
rej = {"iItemUid": 880003, "iItemId": 823021, "iStarLvl": 6, "iLevel": 16,
       "iIntensifyExp": 0, "iMasterPoolId": 0, "vMasterAttrList": [], "vViceAttrList": [],
       "iVaryEffectId": 0, "iExclusiveEffectId": 0, "iExtraMasterAttrValue": 0,
       "iReforgeOneAttrId": 0, "uiViceChangeAttrId": 0}
S.refresh(rej, force=True)
doc['equips'].append(rej); gamedata.flush()
ctx3 = {"cs": cs((0, 880003)), "seq": 3}
b3, l3 = H.HANDLERS[21003](ctx3)
ck("被拒绝", 'denied' in l3, l3)
ck("响应码 = 1", ctx3.get('response_code') == 1, str(ctx3.get('response_code')))
fs, _ = parse_struct(b3)
top = fs[0].value if (len(fs)==1 and fs[0].typ==T_SBEG) else fs
has_uid = any(f.tag == 0 and f.value == 880003 for f in top)
ck("拒绝包带 uiEquipUid", has_uid, b3.hex(' '))

print()
print("ALL PASS" if not fails else "FAILS: %s" % fails)
sys.exit(1 if fails else 0)
