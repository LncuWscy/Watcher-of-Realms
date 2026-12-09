# -*- coding: utf-8 -*-
"""阶段555 · 魔兵（GVG 兵营 / Soldier / GVGArmy）配置层。

=================================================================
【只做一件事：把 3 张配置表的真值读进来，不自造】
=================================================================
表源：`_docs/muf_export/*.json`（阶段469 运行时导出）

    GVGArmyItem      63 行  m_UnitID=8001..8065（**协议的 soldierId 就是它**）
                              m_ArmyItemID=88001..88065（整卡道具 id，Item.m_ItemType=30）
                              m_ArmywholeCard="808001,10;"（合成所需碎片：碎片 id=808001, 10 个）
                              m_ArmyUpgradeItem=828002 等（专用升级石；0=不用）
                              m_ArmySource / m_StartGetItemTime / m_StartGetItemPeriodID
    GVGArmyLevelUp 1260 行  (m_UnitID, m_ArmyLevel) -> m_ArmyUpgradeNeed="808001,5;"
                              1 级升 2 级吃 5 个碎片，2→3 吃 10，3→4 吃 20 ...
                              m_ArmyAttr / m_UnlockSkill / m_Cost / m_LimitNum
    Item(cfg469)            碎片 id 808xxx「魔兵碎片·xxx」(m_ItemType=31)
                              整卡 id 880xx「魔兵·xxx」(m_ItemType=30)
                              231「魔兵币」/ 35166~「魔兵随机宝箱」
    Unit(cfg469)            m_ID=8001..8065 的 m_mName「魔兵·骷髅卫士」/ m_Quality 品质

★ 三个 id 空间别混（全阶段最容易错的地方）：
    soldierId = 8001..8065   协议 CmdSoldier.iId / CData_GVGArmyItem:GetValue_ByUnitID
                              / GetSoldierConfig(CData_Unit:GetValue_ByID)
    整卡道具 = 88001..88065  引导里的「选中魔兵88016」查的是它
                              GetSoldierIdByItemId(88016) -> 8016
    碎片道具 = 808001..      合成/升级消耗
  证据：GameData/SoldierData#main/9 把 CData_GVGArmyItem:GetAll() 的
        m_UnitID 直接塞进 m_AllSoldier；#main/66 GetSolderChipNum 用
        CData_GVGArmyItem:GetValue_ByUnitID(soldierId) 查；
        Guide/gen/Singleton_GuideOpenGVGBarracks_23 字符串「选中魔兵88016」。

【自检】 python soldier_cfg.py
"""
import io
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
sys.stdout.reconfigure(encoding="utf-8")

_ROOT = os.path.dirname(os.path.dirname(_HERE))          # D:\Yx\WOR
_MUF = os.environ.get("WOR_MUF_DIR", os.path.join(_ROOT, "_docs", "muf_export"))
_CFG = os.environ.get("WOR_CFG_DIR", os.path.join(_ROOT, "_docs", "cfg469"))

# 魔兵币（Item 231「魔兵币」），合成/升级的通用货币兜底
COIN_ITEM = 231

_CACHE = {}


def _load_json(base, name):
    p = os.path.join(base, name + ".json")
    with io.open(p, encoding="utf-8") as f:
        return json.load(f)


def _rows(base, name):
    d = _load_json(base, name)
    hdr = d.get("hdr") or []
    return [dict(zip(hdr, r)) for r in (d.get("rows") or [])]


def _rows_list(base, name):
    d = _load_json(base, name)
    return (d.get("hdr") or []), (d.get("rows") or [])


def _int(v, d=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return d


def parse_pairs(s):
    """`"808001,10;808002,5;"` -> [(808001,10),(808002,5)]。

    GVGArmyItem.m_ArmywholeCard / GVGArmyLevelUp.m_ArmyUpgradeNeed 同形态：
    每段 `itemId,num`，段间 `;`，末段常带尾分号。坏段跳过不抛。
    """
    out = []
    for seg in str(s or "").split(";"):
        seg = seg.strip()
        if not seg:
            continue
        parts = seg.split(",")
        if len(parts) < 2:
            continue
        iid = _int(parts[0], 0)
        num = _int(parts[1], 0)
        if iid > 0 and num > 0:
            out.append((iid, num))
    return out


# ---------------------------------------------------------------- 装载
def army_items():
    """-> {soldierId: row}（63 行 GVGArmyItem）"""
    if "items" not in _CACHE:
        rows = _rows(_MUF, "GVGArmyItem")
        _CACHE["items"] = {_int(r["m_UnitID"]): r for r in rows
                           if _int(r["m_UnitID"]) > 0}
    return _CACHE["items"]


def level_rows():
    """-> {(soldierId, level): row}（1260 行 GVGArmyLevelUp）"""
    if "levels" not in _CACHE:
        rows = _rows(_MUF, "GVGArmyLevelUp")
        out = {}
        for r in rows:
            sid = _int(r["m_UnitID"])
            lv = _int(r["m_ArmyLevel"])
            if sid > 0 and lv > 0:
                out[(sid, lv)] = r
        _CACHE["levels"] = out
    return _CACHE["levels"]


def max_level(soldier_id):
    """该魔兵在 GVGArmyLevelUp 里的最大等级（客户端 GetSoldierMaxLevel 同源）。"""
    if "maxlv" not in _CACHE:
        m = {}
        for (sid, lv) in level_rows():
            m[sid] = max(m.get(sid, 0), lv)
        _CACHE["maxlv"] = m
    return int(_CACHE["maxlv"].get(int(soldier_id), 0))


def unit_names():
    """-> {soldierId: (name, quality, type)}，来源 cfg469/Unit.json。"""
    if "units" not in _CACHE:
        hdr, rows = _rows_list(_CFG, "Unit")
        ix = {n: i for i, n in enumerate(hdr)}
        out = {}
        for r in rows:
            sid = _int(r[0])
            if 8000 <= sid < 9000:
                out[sid] = (
                    r[ix.get("m_mName", 1)] or "",
                    _int(r[ix.get("m_Quality", 4)], 0),
                    _int(r[ix.get("m_Type", 2)], 0),
                )
        _CACHE["units"] = out
    return _CACHE["units"]


def catalog():
    """-> list[dict]：63 个魔兵的可读目录（GM / 自检用）。"""
    out = []
    names = unit_names()
    for sid in sorted(army_items()):
        row = army_items()[sid]
        name, quality, utype = names.get(sid, ("", 0, 0))
        out.append({
            "soldierId": sid,
            "name": name,
            "quality": quality,
            "unitType": utype,
            "wholeCardItem": _int(row.get("m_ArmyItemID")),
            "compose": parse_pairs(row.get("m_ArmywholeCard")),
            "upgradeStone": _int(row.get("m_ArmyUpgradeItem")),
            "maxLevel": max_level(sid),
        })
    return out


def compose_cost(soldier_id):
    """合成（解锁）一个魔兵所需：优先 GVGArmyItem.m_ArmywholeCard。

    ★ 客户端 `SoldierData:CanComposite` 的判据就是「碎片够不够」，
      而截图里「点击合成 9999/20」显示的是 `GetSoldierUpgradeNeed` —— 那是
      **升级**需求，不是合成需求。两者同源但不同列，别混。
    """
    row = army_items().get(int(soldier_id))
    if not row:
        return []
    return parse_pairs(row.get("m_ArmywholeCard"))


def upgrade_cost(soldier_id, cur_level):
    """从 cur_level 升到 cur_level+1 的消耗，来源 GVGArmyLevelUp.m_ArmyUpgradeNeed。

    客户端 SoldierData#main/57：`GetValue_ByUnitIDAndArmyLevel(sid, level+1)`
    -> m_ArmyUpgradeNeed -> 按 ';' / ',' 拆成 [{id,count}]。
    返回 [] 表示已满级或配置缺行（调用方应拒绝升级，不能免费升）。
    """
    r = level_rows().get((int(soldier_id), int(cur_level) + 1))
    if not r:
        return []
    return parse_pairs(r.get("m_ArmyUpgradeNeed"))


def soldier_of_item(item_id):
    """整卡/碎片道具 id -> soldierId（GetSoldierIdByItemId 的等价换算）。

    实测：88016 -> 8016，808016 -> 8016。用于 GM 发放整卡时自动解锁。
    """
    iid = int(item_id)
    if 88000 <= iid < 89000:
        return 8000 + (iid - 88000)
    if 808000 <= iid < 809000:
        return 8000 + (iid - 808000)
    return 0


def is_soldier_item(item_id):
    """是不是魔兵整卡/碎片（供 gamedata.add_item 钩子用）。"""
    return soldier_of_item(item_id) in army_items()


# ---------------------------------------------------------------- 自检
def _selftest():
    def ck(cond, msg, detail=None):
        print(("  OK  " if cond else "  FAIL") + " " + msg +
              ("" if detail is None else "  " + repr(detail)[:160]))
        return bool(cond)

    ok = True
    items = army_items()
    ok &= ck(len(items) == 63, "GVGArmyItem 63 行", len(items))
    ok &= ck(8001 in items and 8065 in items, "主键 8001..8065")
    ok &= ck(_int(items[8001]["m_ArmyItemID"]) == 88001,
             "8001 整卡道具 = 88001", items[8001]["m_ArmyItemID"])
    ok &= ck(compose_cost(8001) == [(808001, 10)],
             "8001 合成消耗 = 10 个 808001 碎片", compose_cost(8001))
    # 客户端 SoldierData#main/57 用 GetValue_ByUnitIDAndArmyLevel(sid, level+1)：
    # 未拥有(level=0) 读 level1 行(5)，1 级读 level2 行(10)，2 级读 level3 行(20)。
    # 截图里的 5 / 10 / 20 三档正好是不同品质魔兵的「当前级→下一级」需求。
    ok &= ck(upgrade_cost(8001, 0) == [(808001, 5)],
             "8001 未拥有→1 级消耗 = 5 个碎片", upgrade_cost(8001, 0))
    ok &= ck(upgrade_cost(8001, 1) == [(808001, 10)],
             "8001 1→2 级消耗 = 10 个碎片", upgrade_cost(8001, 1))
    ok &= ck(upgrade_cost(8020, 0) == [(808020, 20)],
             "品质4 魔将 8020 首级消耗 = 20 个碎片（截图 9999/20）",
             upgrade_cost(8020, 0))
    mx = max_level(8001)
    ok &= ck(mx == 20, "8001 最大等级 20（1260/63）", mx)
    ok &= ck(upgrade_cost(8001, mx) == [], "满级后不再有升级消耗")
    names = unit_names()
    ok &= ck(names.get(8001, ("",))[0] == "魔兵·骷髅卫士",
             "8001 名字来自 cfg469/Unit", names.get(8001))
    ok &= ck(soldier_of_item(88016) == 8016, "整卡 88016 -> soldierId 8016")
    ok &= ck(soldier_of_item(808016) == 8016, "碎片 808016 -> soldierId 8016")
    cat = catalog()
    ok &= ck(len(cat) == 63, "catalog 63 条", len(cat))
    ok &= ck(all(c["quality"] in (1, 2, 3, 4, 5, 6) for c in cat),
             "品质全是有效档", sorted(set(c["quality"] for c in cat)))
    print("ALL PASS" if ok else "HAS FAIL")
    return ok


if __name__ == "__main__":
    sys.exit(0 if _selftest() else 1)
