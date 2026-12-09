# -*- coding: utf-8 -*-
"""万神殿（DeityBeast / 巨龙）配置层 —— 「升级要花什么、上限多少、加多少属性」。

=================================================================
【这层只做一件事：把 5 张 Beast* 表的真值读进来，不猜】
=================================================================
表源：`_docs/muf_export/Beast*.json`（阶段469 的运行时导出，主键已标在 meta 里）

    BeastBase         1 行    m_Id=1 / m_AttributeID="101,102,103,104"
                              m_AttributeIcon / m_SourceIcon / m_Unlock="0,9001001"
    BeastAttrLevelUp  400 行  (m_BeastAttributeId, m_AttributeLevel) -> m_Consume
                              m_Consume 形态 `"11001,2;"` 多段（`;` 分隔）
    BeastAttrEffect   320 行  (m_BeastAttributeId, m_Level)
                              -> m_Attributes=[[attrId, val], ...] / m_PropertyType
    BeastEvent        1 行    m_Id=1 / m_Level="20,40,...,320"（逗号）
                              / m_EventID="1001;1002;..."（分号）
    BeastEventEffect  16 行   (m_Id=eventId) -> m_OnceItemReward / m_Type
                              / m_Parameter / m_ShowItem

=================================================================
【等级口径 —— 两个 level 别混】
=================================================================
  · **属性等级** `iLevel`：每个属性各自 1..80（`BeastAttrLevelUp` 的行数）
  · **巨龙等级** `level`：客户端 `GetBeastLevel(beastId)` = **四条属性等级之和**
    证据：`GameData/PlayerData#main/244`
        0023 RETURN R2      ← R2 从 0 开始，遍历 vAttrList 逐个 `ADD iLevel`
        （main/240 是 GetBeastInfo，main/243 是 GetBeastAttrLevel，244 就是它）
    事件解锁档（`BeastEvent.m_Level` = 20,40,...,320）比的**是这个和**。
    四条属性各 80 级 ⇒ 全满 = 320 ⇒ 正好对齐 m_Level 的最后一档。
    ⇒ 这就是"为什么是 4 条属性 × 80 级"的原因，不是巧合。

=================================================================
【最大等级从哪来 —— 客户端是"表里有没有这一行"决定的】
=================================================================
`UI/Form_DeityBeastUpGradNew#main/9`（RefreshLevelRoot）：
    0000 CData_BeastAttrEffect:GetValue_ByBeastAttributeId(m_attributeId)  → 数组
    0008 table.getn(...) → m_maxLevel
    ↓ 与 m_AttributeLevel 比，相等就置灰按钮 + 文案改 STR_Skill_Title_MaxLevel
⇒ **最大等级 = BeastAttrEffect 里该属性有多少行**（不是 BeastAttrLevelUp）。
   两张表都到 80，所以两者同值；但**判据是 AttrEffect** —— 升级逻辑按
   `BeastAttrLevelUp` 有没有下一级的 consume 行来卡，保证"能升到 80 且只到 80"。

=================================================================
【属性加成怎么算】
=================================================================
`GameData/PlayerData#main/251` / `main/247`（GetAllBeastAttributeValueByType）：
    对每条属性取 `CData_BeastAttrEffect:GetValue_ByBeastAttributeIdAndLevel(
        attrId, GetBeastAttrLevel(beastId, attrId))`
    → `m_Attributes` 是 [[属性id, 值], ...]，按 `m_PropertyType` 分组累加到 map。
`BeastPropertyAddType = { Hero = 1, Soldier = 2 }`（`common/defines` @4201-4206）。
⇒ 101..104 是 `m_PropertyType=1`（英雄属性），105/106 是魔兵属性
   （BeastAttrEffect **没有** 105/106 的行，BeastBase 也不列它们 ⇒ 本条线不管）。

【开关】
  WOR_BEAST=0            关掉整个模块（22051/22053/22055 回落旧兜底，改档不写）

【自检】 python beast_cfg.py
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

_CACHE = {}

# BeastPropertyAddType（common/defines 反汇编 @4201-4206）
PROP_HERO = 1
PROP_SOLDIER = 2

# 单属性等级上限的硬顶（BeastAttrEffect 320 行 / 4 属性 = 80）。
#   只是兜底：真值一律从表里数，这个数只用于「表读不到」时报错前拦一下。
HARD_MAX_LEVEL = 80


def enabled():
    return os.environ.get("WOR_BEAST", "1").strip().lower() not in (
        "0", "off", "false", "no", "")


def _load_json(name):
    p = os.path.join(_MUF, name + ".json")
    with io.open(p, encoding="utf-8") as f:
        return json.load(f)


def _rows(name):
    d = _load_json(name)
    hdr = d.get("hdr") or []
    return [dict(zip(hdr, r)) for r in (d.get("rows") or [])]


def _int(v, d=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return d


def parse_consume(s):
    """`"11001,2;11002,3;"` -> [(11001,2),(11002,3)]。

    表里形态：每段 `itemId,num`，段间 `;`，**末段常带一个尾 `;`**（实测
    BeastAttrLevelUp 全表如此）。空段/坏段跳过，不抛 —— 升级链不能因为
    配置里多一个分号就整条崩掉。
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
def _tables():
    if _CACHE:
        return _CACHE
    base_rows = _rows("BeastBase")
    bases = {}
    for r in base_rows:
        bid = _int(r.get("m_Id"))
        if bid <= 0:
            continue
        attrs = [x for x in str(r.get("m_AttributeID") or "").replace(" ", ",").split(",")
                 if x.strip().isdigit()]
        bases[bid] = {
            "beastId": bid,
            "attrIds": [int(x) for x in attrs],
            "icons": [x for x in str(r.get("m_AttributeIcon") or "").split(",")],
            "sourceIcons": [x for x in str(r.get("m_SourceIcon") or "").split(";")],
            "headIcon": r.get("m_HeadIcon") or "",
            "lockPic": r.get("m_LockPic") or "",
            "unlockPic": r.get("m_UnlockPic") or "",
            "tabIcon": r.get("m_Tab") or "",
        }

    # 升级消耗：consume[(attrId, level)] = [(itemId, num)]
    #           maxlevel_by_cost[attrId] = 表里最大的可升目标等级
    consume = {}
    cost_max = {}
    for r in _rows("BeastAttrLevelUp"):
        aid = _int(r.get("m_BeastAttributeId"))
        lv = _int(r.get("m_AttributeLevel"))
        if aid <= 0 or lv <= 0:
            continue
        consume[(aid, lv)] = parse_consume(r.get("m_Consume"))
        if lv > cost_max.get(aid, 0):
            cost_max[aid] = lv

    # 属性效果：effect[(attrId, level)] = {"attrs": [[id,val]...], "prop": 1|2}
    effect = {}
    eff_max = {}
    for r in _rows("BeastAttrEffect"):
        aid = _int(r.get("m_BeastAttributeId"))
        lv = _int(r.get("m_Level"))
        if aid <= 0 or lv <= 0:
            continue
        raw = r.get("m_Attributes") or []
        attrs = []
        for pair in raw:
            if isinstance(pair, (list, tuple)) and len(pair) >= 2:
                attrs.append((_int(pair[0]), _int(pair[1])))
        effect[(aid, lv)] = {"attrs": attrs,
                             "prop": _int(r.get("m_PropertyType"), PROP_HERO)}
        if lv > eff_max.get(aid, 0):
            eff_max[aid] = lv

    # 事件：m_Level 逗号 / m_EventID 分号，两个列表**按下标对齐**
    events = {}
    for r in _rows("BeastEvent"):
        bid = _int(r.get("m_Id"))
        if bid <= 0:
            continue
        levels = [_int(x) for x in str(r.get("m_Level") or "").split(",") if x.strip()]
        ids = [_int(x) for x in str(r.get("m_EventID") or "").split(";") if x.strip()]
        events[bid] = {"levels": levels, "eventIds": ids}

    event_effect = {}
    for r in _rows("BeastEventEffect"):
        eid = _int(r.get("m_Id"))
        if eid <= 0:
            continue
        event_effect[eid] = {
            "onceReward": parse_consume(r.get("m_OnceItemReward")),
            "type": _int(r.get("m_Type")),
            "param": r.get("m_Parameter") or "",
            "showItem": r.get("m_ShowItem") or "",
        }

    _CACHE.update(base=bases, consume=consume, cost_max=cost_max,
                  effect=effect, eff_max=eff_max,
                  events=events, event_effect=event_effect)
    return _CACHE


# ---------------------------------------------------------------- 查询
def base(beast_id):
    return _tables()["base"].get(_int(beast_id))


def all_bases():
    return _tables()["base"]


def default_beast_id():
    """BeastBase 只有一行（m_Id=1 = 海伯利安）时返回它；多行取最小的。"""
    b = _tables()["base"]
    return min(b) if b else 0


def attr_ids(beast_id=None):
    b = base(beast_id if beast_id is not None else default_beast_id())
    return list(b["attrIds"]) if b else []


def max_level(attr_id):
    """单属性上限 —— 用 BeastAttrEffect 的行数（= 客户端 m_maxLevel）。"""
    t = _tables()
    return t["eff_max"].get(_int(attr_id), 0) or t["cost_max"].get(_int(attr_id), 0)


def max_total_level(beast_id=None):
    return sum(max_level(a) for a in attr_ids(beast_id))


def consume_for(attr_id, level):
    """升到 level 需要的材料；表里没这一行返回 None（= 不能升）。"""
    return _tables()["consume"].get((_int(attr_id), _int(level)))


def effect_for(attr_id, level):
    return _tables()["effect"].get((_int(attr_id), _int(level)))


def attributes_at(attr_id, level):
    """某属性在某等级加成哪些属性 -> [(attrId, val)]。level<=0 返回空。"""
    lv = _int(level)
    if lv <= 0:
        return []
    row = effect_for(attr_id, lv)
    return list(row["attrs"]) if row else []


def event_table(beast_id=None):
    bid = beast_id if beast_id is not None else default_beast_id()
    return _tables()["events"].get(_int(bid)) or {"levels": [], "eventIds": []}


def event_levels(beast_id=None):
    return list(event_table(beast_id)["levels"])


def event_ids(beast_id=None):
    return list(event_table(beast_id)["eventIds"])


def event_id_at_level(beast_id, total_level):
    """总等级 total_level 对应的事件 id（按下标对齐）；没到第一档返回 0。"""
    t = event_table(beast_id)
    hit = 0
    for i, lv in enumerate(t["levels"]):
        if _int(total_level) >= lv and i < len(t["eventIds"]):
            hit = t["eventIds"][i]
    return hit


def unlocked_event_ids(beast_id, total_level):
    """总等级已解锁的全部事件 id（保持配置顺序）。"""
    t = event_table(beast_id)
    out = []
    for i, lv in enumerate(t["levels"]):
        if _int(total_level) >= lv and i < len(t["eventIds"]):
            out.append(t["eventIds"][i])
    return out


def event_reward(event_id):
    return list((_tables()["event_effect"].get(_int(event_id)) or {}).get("onceReward") or [])


def event_effect_row(event_id):
    return _tables()["event_effect"].get(_int(event_id))


def catalog():
    """给 GM 面板用的完整目录（一个野兽一条，带每属性当前/上限/下一级消耗）。"""
    out = []
    for bid, b in sorted(_tables()["base"].items()):
        attrs = []
        for aid in b["attrIds"]:
            mx = max_level(aid)
            attrs.append({
                "attrId": aid,
                "maxLevel": mx,
                "lv1Cost": consume_for(aid, 1) or [],
                "maxCost": consume_for(aid, mx) or [],
            })
        out.append({
            "beastId": bid,
            "attrIds": b["attrIds"],
            "attrs": attrs,
            "maxTotalLevel": max_total_level(bid),
            "eventLevels": event_levels(bid),
            "eventIds": event_ids(bid),
            "headIcon": b["headIcon"],
            "name": "海伯利安" if bid == 1 else ("巨龙 %d" % bid),
        })
    return out


# ---------------------------------------------------------------- 自检
def _selfcheck():
    fails = []

    def ck(name, cond, detail=""):
        print(("PASS  " if cond else "FAIL  ") + name
              + ("" if cond else "  %s" % (detail,)))
        if not cond:
            fails.append(name)

    print("=== beast_cfg 自检（只读 _docs/muf_export）===")
    bids = sorted(all_bases())
    print("① BeastBase：%s" % bids)
    ck("只有一条龙（m_Id=1）", bids == [1], bids)
    b = base(1)
    ck("四条属性 101..104", b["attrIds"] == [101, 102, 103, 104], b["attrIds"])

    print("② 等级上限（BeastAttrEffect 行数）")
    for aid in b["attrIds"]:
        print("   attr %d: max=%d  lv1=%s  max=%s"
              % (aid, max_level(aid), consume_for(aid, 1), consume_for(aid, max_level(aid))))
    ck("四条都是 80 级", [max_level(a) for a in b["attrIds"]] == [80, 80, 80, 80],
       [max_level(a) for a in b["attrIds"]])
    ck("总等级上限 320", max_total_level(1) == 320, max_total_level(1))

    print("③ 消耗递增（11001→11002→11003 分段）")
    c1 = consume_for(101, 1)
    c20 = consume_for(101, 20)
    c21 = consume_for(101, 21)
    c80 = consume_for(101, 80)
    print("   lv1=%s lv20=%s lv21=%s lv80=%s" % (c1, c20, c21, c80))
    ck("lv1 = 11001×2", c1 == [(11001, 2)], c1)
    ck("lv20 = 11001×8", c20 == [(11001, 8)], c20)
    ck("lv21 换成 11002×10", c21 == [(11002, 10)], c21)
    ck("lv80 = 11003×86", c80 == [(11003, 86)], c80)
    ck("lv81 不存在（不能超过 80）", consume_for(101, 81) is None)

    print("④ 属性效果")
    e1 = effect_for(101, 1)
    e80 = effect_for(101, 80)
    print("   lv1=%s lv80=%s" % (e1, e80))
    ck("lv1 = [[19,50]] prop=1", e1 == {"attrs": [(19, 50)], "prop": 1}, e1)
    ck("lv80 = [[19,2000],[23,4000]]", e80["attrs"] == [(19, 2000), (23, 4000)], e80)

    print("⑤ 事件档位")
    lv = event_levels(1)
    ids = event_ids(1)
    print("   levels=%s" % (lv,))
    print("   ids=%s" % (ids,))
    ck("16 档事件", len(lv) == 16 and len(ids) == 16, (len(lv), len(ids)))
    ck("第一档 20 / 最后一档 320", lv[0] == 20 and lv[-1] == 320, (lv[0], lv[-1]))
    ck("总等级 20 → 解锁 1001", unlocked_event_ids(1, 20) == [1001],
       unlocked_event_ids(1, 20))
    ck("总等级 19 → 零解锁", unlocked_event_ids(1, 19) == [], unlocked_event_ids(1, 19))
    ck("总等级 320 → 全部 16 个", len(unlocked_event_ids(1, 320)) == 16)

    print("⑥ 事件一次性奖励")
    r = event_reward(1001)
    print("   1001 -> %s" % (r,))
    ck("1001 = 4011×1 + 4×50", r == [(4011, 1), (4, 50)], r)

    print("⑦ 目录")
    cat = catalog()
    ck("catalog 1 条", len(cat) == 1, len(cat))
    print("   %s" % ({k: v for k, v in cat[0].items() if k != "attrs"},))

    print("\n%s（%d 项）" % ("ALL PASS" if not fails else "FAIL %s" % fails, len(fails)))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(_selfcheck())
