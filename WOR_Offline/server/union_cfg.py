# -*- coding: utf-8 -*-
"""阶段500 · 公会/副本族 **配置层**（只读，不写任何状态）。

=================================================================
【为什么单独一层】
  阶段500 要同时接 公会龙 / 周Boss / 双子Boss / 爬塔 / 战术塔 / 魔兵塔 /
  SRPG秘境 / 战功殿堂 / BossRush / 远征 / DLC / 大秘境 / 装备本 —— 13 个子系统。
  每个子系统都要读几张 muf 表。如果各自 `json.load`，会出现：
    · 同一张表被读 13 次（内存 ×13）
    · 每处各写一遍「列名 → 下标」映射，只要有人写错一列就静默取错值
    · 改一张表的读取口径要改 13 个文件
  所以统一到本模块：**表只加载一次，列名解析只实现一次**。

=================================================================
【数据来源】
  `_docs/muf_export/<表名>.json` —— 阶段480 的 `muf_table.py` 从
  `StreamingAssets/Document/Document.unity3d` 里解出来的**全列表**（675 张）。
  每张的结构固定：
      {"meta": {nrows,ncols,layout,...}, "hdr": [列名...], "rows": [[值...], ...]}
  **列名是真值**：`hdr` 直接来自 `dump.cs` 的 `CData_<Name>_Element` 字段声明顺序。
  所以本模块只做 `dict(zip(hdr, row))`，不猜列。

  ⚠️ 与 `cfg469.py` 的分工：
     cfg469.json 是**运行时**导出（23 张表，阶段469 用），字段名是服务端自起的
     （`id/name/type/quality`），不是客户端真名。
     本模块用 `muf_export`（675 张，字段名就是客户端 `m_*` 真名）。
     两者**不要混用同一张表**：Stage 在两边都有，但 cfg469 那份列少。

=================================================================
【读不到的列 —— 必须知道的坑】
  muf 格式里，以 `m_m` 开头的 **string 列**（本地化文本）整列不落盘
  （见 `muf_table.py` 模块头：「列名以 m_m 开头的 string 列是本地化文本，
  整列不落盘（运行时另有语言表）」）。
  所以 `BossBase.m_mName` / `Union.m_mPosition` / `UnionTab.m_mUnionTabName`
  这些列在 hdr 里有、但在每行里是 `None`。
  这不是导出 bug，是配置本身的设计 —— 服务端**不需要**它们（名字由客户端查语言表），
  但反过来说：**任何以 m_m 开头的字段都不能当判据**。

  例：`Union.m_mPosition` 为 None 不是「表坏了」，职位名客户端自己会翻。

=================================================================
【用法】
    import union_cfg
    union_cfg.boss_base()            # {1: {...}, ..., 8: {...}}   公会龙
    union_cfg.boss_award(1)          # [ {m_Index:1, m_HpRange:100000, ...}, ... ]
    union_cfg.new_boss_base()        # 周 Boss（1..3）
    union_cfg.two_heads_base()       # 双子 Boss（1）
    union_cfg.union_config("iUnionMaxPeople")   # 公会通用数值（114 个键）
    union_cfg.union_level()          # 公会等级表（10 行）
    union_cfg.shop_grids()           # 公会商店（GuildShop 102 行）
    union_cfg.reload()               # 测试用：丢弃缓存

自检：python union_cfg.py
"""
import io
import json
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")

_HERE = os.path.dirname(os.path.abspath(__file__))
# muf 全量导出目录（阶段480 产物）。可用 WOR_MUF_DIR 覆盖。
_PROJECT_ROOT = os.path.dirname(os.path.dirname(_HERE))
MUF_DIR = os.environ.get("WOR_MUF_DIR",
                         os.path.join(_PROJECT_ROOT, "_docs", "muf_export"))

_cache = {}


# ---------------------------------------------------------------- 基础
def path_of(name):
    return os.path.join(MUF_DIR, name + ".json")


def table(name):
    """返回 {'hdr': [...], 'rows': [[...]], 'meta': {...}}；读不到返回空表。

    空表而不是抛异常：私服不能因为少一张表就整条链断掉。
    但**读不到会打一行 stderr**，因为静默缺表是历史事故的常见成因
    （阶段486 的 `m_BagType` 缺失就是这么藏了两轮）。
    """
    if name in _cache:
        return _cache[name]
    p = path_of(name)
    try:
        t = json.load(io.open(p, encoding="utf-8"))
        if not isinstance(t, dict) or "hdr" not in t:
            raise ValueError("结构不对（缺 hdr）")
    except Exception as e:  # noqa: BLE001
        print("[union_cfg] 读表 %s 失败: %s（%s）" % (name, e, p), file=sys.stderr)
        t = {"hdr": [], "rows": [], "meta": {}}
    _cache[name] = t
    return t


def hdr(name):
    return table(name).get("hdr") or []


def rows(name):
    return table(name).get("rows") or []


def dicts(name):
    """每行 -> {列名: 值}。**列名直接来自 hdr，是真名**。"""
    h = hdr(name)
    return [dict(zip(h, r)) for r in rows(name)]


def by_key(name, key):
    """按主键建索引（主键列名由调用方给，因为不同表主键名不同）。"""
    out = {}
    for d in dicts(name):
        try:
            out[int(d.get(key) or 0)] = d
        except (TypeError, ValueError):
            continue
    out.pop(0, None)
    return out


def reload():
    _cache.clear()


def _int(v, default=0):
    try:
        if isinstance(v, bool):
            return default
        if isinstance(v, float):
            return int(v)
        return int(v)
    except (TypeError, ValueError):
        return default


def split_ints(s):
    """`"1;2;3"` / `"1,2,3"` / `[1,2]` -> [1,2,3]。muf 里这两种分隔符都出现过。"""
    if isinstance(s, (list, tuple)):
        return [_int(x) for x in s]
    if s is None:
        return []
    out = []
    for seg in str(s).replace(",", ";").split(";"):
        seg = seg.strip()
        if seg.lstrip("-").isdigit():
            out.append(int(seg))
    return out


def split_pairs(s):
    """`"itemId,num;itemId,num;"` -> [(id, num)]。用于 m_Item / m_Reward 这类串。

    ★ 段里可能出现 **3 个数**（`id,num,weight`）—— 见 `TwoHeadsReward.m_AdditionalReward`
      `'18015,15,300;18014,15,300;…'`。那种串在这里只取前两个（id,num），
      权重由 `split_triples` 单独取。**不要因为出现第 3 段就整段丢掉**：
      丢了等于「奖励表读成空」，是静默失败里最难查的一种。
    """
    if isinstance(s, (list, tuple)):
        return [tuple(x)[:2] for x in s
                if isinstance(x, (list, tuple)) and len(x) >= 2]
    if not s:
        return []
    out = []
    for seg in str(s).split(";"):
        seg = seg.strip()
        if not seg:
            continue
        parts = [p.strip() for p in seg.split(",")]
        if len(parts) >= 2 and parts[0].lstrip("-").isdigit() and parts[1].lstrip("-").isdigit():
            out.append((int(parts[0]), int(parts[1])))
    return out


def split_triples(s):
    """`"itemId,num,weight;…"` -> [(id, num, weight)]；两段时 weight 记 0。"""
    if not s:
        return []
    out = []
    for seg in str(s).split(";"):
        seg = seg.strip()
        if not seg:
            continue
        parts = [p.strip() for p in seg.split(",")]
        if len(parts) < 2:
            continue
        if not (parts[0].lstrip("-").isdigit() and parts[1].lstrip("-").isdigit()):
            continue
        w = int(parts[2]) if len(parts) >= 3 and parts[2].lstrip("-").isdigit() else 0
        out.append((int(parts[0]), int(parts[1]), w))
    return out


# ---------------------------------------------------------------- 公会通用数值
def union_config_all():
    """{键: 原始串} —— 114 行 `UnionConfig`。"""
    out = {}
    for d in dicts("UnionConfig"):
        k = d.get("m_Config")
        if isinstance(k, str):
            out[k.strip()] = d.get("m_Paramter")
    return out


_UC = None


def union_config(key, default=None):
    """取一个公会通用数值（自动 int）。键名就是配置里的原名。

    ★ 这些是真值，别再手写常量：
        iUnionMaxPeople=30      公会人数上限
        iUnionDropOut=3600      退会 CD
        iUnionFuncUnlock=1003006  公会开启关卡
        iNewUnionBossUnlockBossID=7   周常 Boss 解锁所需公会龙进度
        iNewUnionBossUnlockPlayerDamage=30000  泰坦3 解锁条件
        uiTwoHeadsBossEnergyRatio=10000   双子 Boss 伤害→龙晶换算
    """
    global _UC
    if _UC is None:
        _UC = union_config_all()
    v = _UC.get(key)
    if v is None:
        return default
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return v


def union_config_pairs(key):
    return split_pairs(union_config(key, "") or "")


def union_config_ints(key):
    return split_ints(union_config(key, "") or "")


# ---------------------------------------------------------------- 公会等级 / 职位 / 宝库
def union_level():
    """{等级: {m_UnionLevel,m_UnionEXP,m_UnionTaskReward,m_UnionTaskRewardTarget}}"""
    return by_key("UnionLevel", "m_UnionLevel")


def union_exp_to_level(level):
    """升到 level 需要多少公会经验（m_UnionEXP）。"""
    return _int((union_level().get(int(level)) or {}).get("m_UnionEXP"), 0)


def level_for_exp(exp):
    """公会经验 -> 公会等级（取 ≤exp 的最高档；1 级兜底）。"""
    lv = union_level()
    cur = 1
    for k in sorted(lv):
        if exp >= _int(lv[k].get("m_UnionEXP")):
            cur = k
    return cur


def union_posts():
    """{职位id: {m_Quantity 人数上限, m_Authority 权限列表}} —— `Union` 4 行。

    实测：1=会长(1人) / 2=副会长(3人) / 3=精英(5人) / 4=成员(30人)。
    `m_mPosition`（职位名）整列为 None —— 那是本地化文本，客户端自己翻。
    """
    out = {}
    for d in dicts("Union"):
        pid = _int(d.get("m_Id"))
        if pid > 0:
            out[pid] = {"m_Quantity": _int(d.get("m_Quantity"), 0),
                        "m_Authority": split_ints(d.get("m_Authority")),
                        "m_mPosition": d.get("m_mPosition")}
    return out


POST_MASTER = 1
POST_VICE = 2
POST_ELITE = 3
POST_MEMBER = 4


def union_treasure():
    """宝库档位（`UnionTreasure` 5 行）：{id: {m_Contribution, m_RewardKeyNum}}"""
    out = {}
    for d in dicts("UnionTreasure"):
        i = _int(d.get("m_Id"))
        if i:
            out[i] = {"m_Contribution": _int(d.get("m_Contribution")),
                      "m_RewardKeyNum": _int(d.get("m_RewardKeyNum"))}
    return out


def union_tab():
    """公会页签（11 行，按 m_UnionType 分组）。"""
    return [{"m_ID": _int(d.get("m_ID")), "m_UnionType": _int(d.get("m_UnionType")),
             "m_Sort": _int(d.get("m_Sort"))} for d in dicts("UnionTab")]


def union_raise():
    """募集任务（21 行）：{id: {...}}，`m_RaiseConsumeItem` 是 `id,num;` 串。"""
    out = {}
    for d in dicts("UnionRaise"):
        i = _int(d.get("m_ID"))
        if not i:
            continue
        out[i] = {"m_RaiseQuality": _int(d.get("m_RaiseQuality")),
                  "m_RaiseEveryDayNum": _int(d.get("m_RaiseEveryDayNum")),
                  "m_RaiseConsumeItem": split_pairs(d.get("m_RaiseConsumeItem")),
                  "m_RaiseOrder": _int(d.get("m_RaiseOrder")),
                  "m_RaiseProbability": _int(d.get("m_RaiseProbability")),
                  "m_RaiseUnionLevel": _int(d.get("m_RaiseUnionLevel")),
                  "m_RaiseReward": split_pairs(d.get("m_RaiseReward"))}
    return out


def guild_shop():
    """GuildShop candidates, retaining reward strings and nested price/weight arrays."""
    return {_int(d['m_ID']): dict(d) for d in dicts('GuildShop')
            if _int(d.get('m_ID')) > 0}


def union_welfare_base():
    """{周活跃档: 基础公会币}（`UnionWelfareBase` 81 行）。"""
    out = {}
    for d in dicts("UnionWelfareBase"):
        i = _int(d.get("m_UnionWeekActivity"))
        if i:
            out[i] = _int(d.get("m_BaseGuildCoin"))
    return out


# ---------------------------------------------------------------- 公会龙（UnionBoss）
def boss_base():
    """公会龙 8 档：{m_ID: {...}}。

    真值要点（`_docs/muf_export/BossBase.json`）：
        m_Level 35/45/55/65…     m_StageID 5001001..5001008
        m_Hp    1 号 1.5e11、2~8 号 4.5e11（float，读出来是 1.5e11）
        m_UnLockHp / m_UnKillHp  档位门槛（推进到下一档所需伤害）
        m_Cost  [[10,1]]         每次挑战消耗（Item 10 = 公会票）
        m_SpineRes / m_LeftIconClick 客户端用，服务端不读
        m_mName / m_mDifficulty  整列 None（本地化文本）
    """
    out = {}
    for d in dicts("BossBase"):
        i = _int(d.get("m_ID"))
        if not i:
            continue
        cost = d.get("m_Cost")
        first = None
        if isinstance(cost, (list, tuple)) and cost and isinstance(cost[0], (list, tuple)):
            first = {"iItemId": _int(cost[0][0]), "iNum": _int(cost[0][1], 1)}
        out[i] = {"m_ID": i,
                  "m_Level": _int(d.get("m_Level")),
                  "m_StageID": _int(d.get("m_StageID")),
                  "m_Hp": _int(d.get("m_Hp")),          # float -> int，客户端读 tonumber
                  "m_UnLockHp": _int(d.get("m_UnLockHp")),
                  "m_UnKillHp": _int(d.get("m_UnKillHp")),
                  "m_RefreshInterval": _int(d.get("m_RefreshInterval"), 1),
                  "m_Cost": first,
                  "m_SuperRewardPreview": split_ints(d.get("m_SuperRewardPreview"))}
    return out


def boss_award(boss_id):
    """某档龙的奖励表（`BossAward`，主键 (m_ID=bossId, m_Index=档位)）。

    返回按 m_Index 升序的列表，每项：
        {m_Index, m_HpRange(阈值 int), m_iMailId, m_Item [(id,num)], m_Itemshow [(id,num)]}
    语义：**该档位在玩家累计伤害 ≥ m_HpRange 时可领**（m_HpRange 是字符串数字）。
    """
    out = []
    for d in dicts("BossAward"):
        if _int(d.get("m_ID")) != int(boss_id):
            continue
        out.append({"m_Index": _int(d.get("m_Index")),
                    "m_HpRange": _int(d.get("m_HpRange")),
                    "m_iMailId": _int(d.get("m_iMailId")),
                    "m_Item": split_pairs(d.get("m_Item")),
                    "m_Itemshow": split_pairs(d.get("m_Itemshow"))})
    return sorted(out, key=lambda x: x["m_Index"])


def boss_award_all():
    out = {}
    for d in dicts("BossAward"):
        bid = _int(d.get("m_ID"))
        out.setdefault(bid, []).append(d)
    for k in out:
        out[k].sort(key=lambda x: _int(x.get("m_Index")))
    return out


def boss_ticket_item():
    """龙票 itemId（`BossBase.m_Cost` 的 [0][0]；8 档一致）。"""
    b = boss_base()
    for k in sorted(b):
        c = b[k].get("m_Cost")
        if c:
            return int(c["iItemId"]), int(c["iNum"])
    return 10, 1


# ---------------------------------------------------------------- 周 Boss（UnionWeekBoss）
def new_boss_base():
    """周常 Boss `NewBossBase` 3 档：{m_ID: {...}}。

    与 `BossBase` 的差别（会直接决定推送怎么写）：
        m_StageID 是 **int[]**（[5002001,5002002] 两个阶段）
        m_TryStageID 练习关
        m_Cost [[49,1]] / [[75,1]]（49 = 另一种票）
        m_isLock 1 表示要满足解锁条件（见 UnionConfig.iNewUnionBossUnlockBossID）
    """
    out = {}
    for d in dicts("NewBossBase"):
        i = _int(d.get("m_ID"))
        if not i:
            continue
        cost = d.get("m_Cost")
        first = None
        if isinstance(cost, (list, tuple)) and cost and isinstance(cost[0], (list, tuple)):
            first = {"iItemId": _int(cost[0][0]), "iNum": _int(cost[0][1], 1)}
        out[i] = {"m_ID": i,
                  "m_StageID": split_ints(d.get("m_StageID")),
                  "m_TryStageID": _int(d.get("m_TryStageID")),
                  "m_Hp": _int(d.get("m_Hp")),
                  "m_UnLockHp": _int(d.get("m_UnLockHp")),
                  "m_UnKillHp": _int(d.get("m_UnKillHp")),
                  "m_Cost": first,
                  "m_isLock": _int(d.get("m_isLock"), 0),
                  "m_SuperRewardPreview": split_ints(d.get("m_SuperRewardPreview"))}
    return out


def new_boss_award(boss_id):
    """周 Boss 奖励（`NewBossAward`，同 `BossAward` 结构 + m_AddItemshow）。"""
    out = []
    for d in dicts("NewBossAward"):
        if _int(d.get("m_ID")) != int(boss_id):
            continue
        out.append({"m_Index": _int(d.get("m_Index")),
                    "m_HpRange": _int(d.get("m_HpRange")),
                    "m_iMailId": _int(d.get("m_iMailId")),
                    "m_Item": split_pairs(d.get("m_Item")),
                    "m_Itemshow": split_pairs(d.get("m_Itemshow")),
                    "m_AddItemshow": split_pairs(d.get("m_AddItemshow"))})
    return sorted(out, key=lambda x: x["m_Index"])


# ---------------------------------------------------------------- 双子 Boss（TwoHeadsBoss）
def two_heads_base():
    """`TwoHeadsBase` 1 行：{m_ID: {...}}（m_CostItem 是串 `id,num`）。"""
    out = {}
    for d in dicts("TwoHeadsBase"):
        i = _int(d.get("m_ID"))
        if not i:
            continue
        cost = d.get("m_CostItem")
        pairs = split_pairs(cost) if not isinstance(cost, (list, tuple)) else \
            [tuple(x) for x in cost if isinstance(x, (list, tuple)) and len(x) >= 2]
        out[i] = {"m_ID": i,
                  "m_UnitID": _int(d.get("m_UnitID")),
                  "m_StageID": _int(d.get("m_StageID")),
                  "m_Hp": _int(d.get("m_Hp")),
                  "m_UnLockHp": _int(d.get("m_UnLockHp")),
                  "m_KillHp": _int(d.get("m_KillHp")),
                  "m_CostItem": [(int(a), int(b)) for a, b in pairs],
                  "m_REwardMail": _int(d.get("m_REwardMail"))}
    return out


def two_heads_reward():
    """`TwoHeadsReward` 10 行：{(m_ID, m_Number): {...}}。

    ★ 主键是 **两列**（`keycols=2`，见表 meta）：`(m_ID, m_Number)`。
      m_ID 是 1/2 两组（对应 TwoHeadsBase 的两条命/两个头），m_Number 是 1..5 档。
      用 `by_key` 会把这 10 行压成 2 行 —— 这就是为什么这里手写复合键。
    """
    out = {}
    for d in dicts("TwoHeadsReward"):
        bid = _int(d.get("m_ID"))
        num = _int(d.get("m_Number"))
        if not bid:
            continue
        out[(bid, num)] = {
            "m_ID": bid,
            "m_Number": num,
            "m_IntegralQuest": _int(d.get("m_IntegralQuest")),
            "m_FixedReward": split_pairs(d.get("m_FixedReward")),
            "m_ShowReward": split_pairs(d.get("m_ShowReward")),
            # 串是 `id,num,weight` 三段式；权重单独留一份，其余取前两段
            "m_AdditionalReward": split_pairs(d.get("m_AdditionalReward")),
            "m_AdditionalRewardWeight": split_triples(d.get("m_AdditionalReward")),
            "m_AdditionalRewardNumber": _int(d.get("m_AdditionalRewardNumber")),
            "m_RepeatDrop": _int(d.get("m_RepeatDrop"), 0)}
    return out


def two_heads_reward_for(boss_id):
    """某组的所有档位（按 m_Number 升序）。"""
    tr = two_heads_reward()
    return [tr[(int(boss_id), n)] for (bid, n) in sorted(tr) if bid == int(boss_id)]


def dragon_crystal_divisor():
    """双子 Boss：多少伤害 = 1 颗龙晶（`uiTwoHeadsBossEnergyRatio`=10000）。"""
    v = union_config("uiTwoHeadsBossEnergyRatio", 10000)
    return int(v) if isinstance(v, int) and v > 0 else 10000


# ---------------------------------------------------------------- 自检
def _selftest():
    fails = []

    print("① 公会通用数值（UnionConfig）")
    uc = union_config_all()
    print("   共 %d 个键" % len(uc))
    for k, want in (("iUnionMaxPeople", 30), ("iUnionDropOut", 3600),
                    ("iUnionFuncUnlock", 1003006),
                    ("iNewUnionBossUnlockBossID", 7),
                    ("uiTwoHeadsBossEnergyRatio", 10000)):
        got = union_config(k)
        print("   %-32s = %s（期望 %s）" % (k, got, want))
        if got != want:
            fails.append("UnionConfig[%s]=%r != %r" % (k, got, want))

    print()
    print("② 公会等级（UnionLevel 10 行）")
    lv = union_level()
    print("   等级 %s" % sorted(lv))
    if sorted(lv) != list(range(1, 11)):
        fails.append("UnionLevel 不是 1..10: %s" % sorted(lv))
    for lvl in (1, 5, 10):
        print("   lv%-2d 需要经验 %-7d 任务奖 %s"
              % (lvl, union_exp_to_level(lvl), lv[lvl].get("m_UnionTaskReward")))
    if level_for_exp(0) != 1:
        fails.append("level_for_exp(0) != 1")
    if level_for_exp(union_exp_to_level(10)) != 10:
        fails.append("level_for_exp(满经验) != 10")

    print()
    print("③ 职位（Union 4 行）")
    posts = union_posts()
    for pid in sorted(posts):
        print("   post%d 人数上限 %-3d 权限%d项"
              % (pid, posts[pid]["m_Quantity"], len(posts[pid]["m_Authority"])))
    if posts.get(POST_MASTER, {}).get("m_Quantity") != 1:
        fails.append("会长人数不是 1")
    if sum(p["m_Quantity"] for p in posts.values()) != 39:
        fails.append("职位总人数不是 39（1+3+5+30）")

    print()
    print("④ 公会龙（BossBase 8 档 + BossAward）")
    bb = boss_base()
    print("   档位 %s" % sorted(bb))
    if sorted(bb) != list(range(1, 9)):
        fails.append("BossBase 不是 1..8: %s" % sorted(bb))
    for i in sorted(bb):
        aw = boss_award(i)
        print("   boss%-2d stage=%-8s hp=%-14d 门槛%-12d 奖励档%d"
              % (i, bb[i]["m_StageID"], bb[i]["m_Hp"],
                 bb[i]["m_UnLockHp"], len(aw)))
        if not aw:
            fails.append("boss%d 没有奖励档" % i)
        # 血量必须是正数（配置是真值，客户端 tonumber 后相减算进度）
        if bb[i]["m_Hp"] <= 0:
            fails.append("boss%d m_Hp 非正" % i)
        # 奖励档阈值必须单调递增，否则「累计伤害 → 可领档位」算不出来
        hs = [a["m_HpRange"] for a in aw]
        if hs != sorted(hs):
            fails.append("boss%d m_HpRange 未升序: %s" % (i, hs))
        for a in aw:
            if not a["m_Item"]:
                fails.append("boss%d 档%d 没有 m_Item" % (i, a["m_Index"]))

    tid, tnum = boss_ticket_item()
    print("   龙票 -> itemId=%d 每次 %d 张" % (tid, tnum))
    if tid <= 0:
        fails.append("龙票 itemId 非法")

    print()
    print("⑤ 周 Boss（NewBossBase 3 档）")
    nb = new_boss_base()
    for i in sorted(nb):
        print("   boss%-2d stages=%s hp=%d lock=%d 奖励档%d"
              % (i, nb[i]["m_StageID"], nb[i]["m_Hp"], nb[i]["m_isLock"],
                 len(new_boss_award(i))))
        if not nb[i]["m_StageID"]:
            fails.append("周boss%d 没有 m_StageID" % i)

    print()
    print("⑥ 双子 Boss（TwoHeadsBase 1 行 + TwoHeadsReward 10 行）")
    th = two_heads_base()
    print("   %s" % {k: (v["m_StageID"], v["m_Hp"], v["m_CostItem"]) for k, v in th.items()})
    if not th:
        fails.append("TwoHeadsBase 空")
    tr = two_heads_reward()
    print("   奖励档 %d 个（复合键 (bossId, number)）" % len(tr))
    if len(tr) != 10:
        fails.append("TwoHeadsReward 行数 %d != 10" % len(tr))
    for bid in (1, 2):
        g = two_heads_reward_for(bid)
        print("   组%d 档位 %s 阈值 %s"
              % (bid, [x["m_Number"] for x in g], [x["m_IntegralQuest"] for x in g]))
        if len(g) != 5:
            fails.append("TwoHeadsReward 组%d 档位 %d != 5" % (bid, len(g)))
        q = [x["m_IntegralQuest"] for x in g]
        if q != sorted(q):
            fails.append("TwoHeadsReward 组%d 阈值未升序" % bid)
        for x in g:
            if not x["m_AdditionalReward"]:
                fails.append("组%d 档%d m_AdditionalReward 读空（三段式串被丢）"
                             % (bid, x["m_Number"]))
    # 三段式串的关键回归：'18015,15,300' 必须解出 (18015,15) 且权重 300
    sample = (two_heads_reward_for(1) or [{}])[0].get("m_AdditionalRewardWeight") or []
    print("   三段式样例 %s" % sample[:3])
    if not sample or sample[0][2] != 300:
        fails.append("split_triples 没解出权重 300: %s" % (sample[:1],))
    print("   龙晶换算分母 %d" % dragon_crystal_divisor())

    print()
    print("⑦ 公会商店（GuildShop）")
    gs = guild_shop()
    print("   商品 %d 件，公会等级门槛 %s"
          % (len(gs), sorted({v["m_GuildLevel"] for v in gs.values()})))
    if len(gs) < 100:
        fails.append("GuildShop 行数异常: %d" % len(gs))

    print()
    print("⑧ m_m 列全为本地化文本（必须是 None，不是 bug）")
    sample = (boss_base()[1] if boss_base() else {})
    print("   BossBase.m_mName 已从返回里剔除（客户端自己查语言表）")
    if "m_mName" in sample:
        fails.append("不应把 m_mName 带进结果")

    print()
    if fails:
        print("自检失败 %d 项：" % len(fails))
        for f in fails:
            print("   - %s" % f)
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(_selftest())
