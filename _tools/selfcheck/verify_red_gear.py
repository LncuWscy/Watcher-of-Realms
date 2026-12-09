# -*- coding: utf-8 -*-
"""回归：quality=6 神话红装不得显示成金装 3 词条。
客户 bug：T2 红装/古灵套(920xxx)变金装、只有三条词条。
根因：grade_of 按 (SuitLevel,EquipScore) 判档，忽略 Item.m_Quality=6，
      把红装判到 star5(金/3条)/star7(3条)。
修法：grade_of 对 quality==6 强制 star6(红框/4词条)；repair 迁移老存档。"""
import os, sys, tempfile, collections
SERVER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "WOR_Offline", "server")
sys.path.insert(0, SERVER)
import equip_cfg, equip_rank, equip_sys

fails = []
eqb = equip_cfg.cfg()["equip_base"]
q6 = [k for k, b in eqb.items() if int(b.get("quality") or 0) == 6]
print("quality6 gear count:", len(q6))
if not q6:
    fails.append("no quality6 gear found")

# 1. 所有 quality6 装备的新默认星必须是 6 / quality 6 / 4 词条
for iid in q6:
    st = equip_rank.star_for(iid)
    q = equip_rank.quality_of_star(st)
    v = equip_rank.vice_count_of_star(st)
    if (st, q, v) != (6, 6, 4):
        fails.append("gear %d -> star%d q%d vice%d (want 6/6/4)" % (iid, st, q, v))
        break
print("1. all quality6 -> star6/red/4:", "OK" if not any("gear" in f for f in fails) else "FAIL")

# 2. 普通装备不受影响
for iid, want_star in ((100101, 3), (710801, 6), (722113, 8)):
    got = equip_rank.star_for(iid)
    if got != want_star:
        fails.append("normal gear %d star %d != %d" % (iid, got, want_star))
print("2. normal gear unaffected:", "OK" if not any("normal" in f for f in fails) else "FAIL")

# 2b. TR 红装三套 (icon_suit_G_*) 也要 star6/q6/4
tr_ids = [711901, 712001, 723003, 811921, 812021, 823021]
for iid in tr_ids:
    st = equip_rank.star_for(iid)
    q = equip_rank.quality_of_star(st)
    v = equip_rank.vice_count_of_star(st)
    if (st, q, v) != (6, 6, 4):
        fails.append("TR gear %d -> star%d q%d vice%d (want 6/6/4)" % (iid, st, q, v))
print("2b. TR G_ suits -> star6/red/4:", "OK" if not any("TR gear" in f for f in fails) else "FAIL")

# 3. 老存档迁移
os.environ["WOR_SAVE_PATH"] = os.path.join(tempfile.mkdtemp(prefix="rg_"), "s.json")
import state, gamedata
state.SAVE_PATH = os.environ["WOR_SAVE_PATH"]; state.load(); gamedata.load()
import equip_store as es
e = es.create(920013, star=5, _persist=False)
before = (e["iStarLvl"], len(e.get("vViceAttrList") or []))
stat = es.repair()
e2 = [x for x in gamedata.equips() if x.get("iItemUid") == e["iItemUid"]][0]
after = (e2["iStarLvl"], len(e2.get("vViceAttrList") or []))
print("3. migrate star5/3 ->", before, "=>", after, "red:", stat.get("red"))
if after != (6, 4):
    fails.append("migration gave %r want (6,4)" % (after,))
# ★ [2026-12-07] 等级也必须补到位，否则详情面板显示「+4解锁/+8解锁」而不是词条数值
_cap = equip_sys.max_level_of(6)
_lv = int(e2.get("iLevel") or 0)
_visible = max(_lv // 4, _cap // 4)
print("3b. level after migration:", _lv, "cap:", _cap, "visible:", _visible)
if _lv < 4 * 4 or _visible < 4:
    fails.append("migration left level=%d (visible %d/4), affixes show as locked" % (_lv, _visible))
stat2 = es.repair()
if stat2.get("red", 0) != 0:
    fails.append("migration not idempotent")

# 4. TR 三套老存档迁移 star5/3 -> star6/4
e2g = es.create(723003, star=5, _persist=False)
es.repair()
e2g2 = [x for x in gamedata.equips() if x.get("iItemUid") == e2g["iItemUid"]][0]
if (e2g2["iStarLvl"], len(e2g2.get("vViceAttrList") or [])) != (6, 4):
    fails.append("TR migration gave star%d/vice%d" % (e2g2["iStarLvl"], len(e2g2.get("vViceAttrList") or [])))
print("4. TR suit migration:", "OK" if not any("TR migration" in f for f in fails) else "FAIL")

if fails:
    print("FAIL:", "; ".join(fails))
    sys.exit(1)
print("ALL PASS")