# -*- coding: utf-8 -*-
"""装备品质 / 星级 / 强化上限的**单一事实来源**（阶段504）。

=================================================================
【为什么要有这个模块 —— 一句话】
=================================================================
用户报「装备全是白边、没有品质显示」。查到底：**品质根本不是网络字段，
是客户端从星级算出来的**，而存档里 609 件装备**全是 1 星**。

    客户端 GameData/EquipData `_CreateEquip`（di_198 proto #27, L1540 pc132-135）：
        L1540  SELF   R4 := R0 ; R3 := R0["GetQualityByStarLvl"]
        L1540  GETTABLE R5 := R2["iStarLvl"]
        L1540  CALL   R3(R4..R5) nargs=2 nret=1
        L1540  SETTABLE R2["iQuality"] := R3        ← 品质 = f(星级)

    `GetQualityByStarLvl`（proto #74）：
        starLvl2QualityMap[star] 命中就返回
        否则 CData_EquipStarQuality:GetValue_ByEquipStar(star).m_EquipQuality 并缓存

    `CmdEquipData`（proto2.json）15 个字段里**没有 iQuality** —— 服务端发不出去，
    也没有"品质开关"可以打开。唯一能改的是 `iStarLvl`。

    边框图集（UI/Common/EquipUIHelper proto #1, pc114-115）：
        c_Frame = "common_Image_Depot_110" .. ItemQuality     （CONCAT，nil 会抛）
    ⇒ 1 星 → common_Image_Depot_1101（最素的白框），13 星 → …11013。

    **已确认 1101..11013 全部 13 张 sprite 在 Atlas_Common.unity3d 里真实存在**
    （_tools/_probe_s504_sprites.py 用 UnityPy 枚举，不是猜的文件名）。
    特效 fx_ui_farme_y / _r / _S 三个 bundle 也在（StreamingAssets/Art/）。
    所以 1..13 星**每一档都能正常渲染**，没有"发高星会显示空框"的坑。

=================================================================
【vEquipQualityLevelLimit 是按「星级」索引的 —— 这条最容易搞错】
=================================================================
    CommonConfig.vEquipQualityLevelLimit = "0;0;4;8;12;16;12;16;16;16;16;16;16"

    proto #89 `GetMaxLevelByStarLvl(starLvl)`（dis_198 L4243-4247）：
        m_mMaxLevel = _ParseNumberArrayFormCommonConfig("vEquipQualityLevelLimit")   ← 1 基 Lua 表
        return m_mMaxLevel[starLvl] or 0

    两处调用点（全库只有这两处，都是 starLvl 进来）：
        · L1565 _CreateEquip：GetMaxLevelByStarLvl(iStarLvl) / 4  → 副属性里程碑档位
        · L4226 GetMaxLevel(equipData)：GetMaxLevelByStarLvl(equipData.iStarLvl)

    ⇒ **star 1 和 star 2 的强化上限是 0 级（完全不能强化）**，
      6★=16 级，**7★ 反而掉回 12 级**（与 10★→品质6 那条非单调同源）。

    旧 `equip_sys.max_level_of()` 写的是「1..3 星 4 级 / 4..7 星 8 级 / …」——
    全是猜的。本模块按配置真值给表，旧函数改为委托这里。

=================================================================
【阶位 → 星级：配置里没有"掉落星级"，这里给一条可解释的映射】
=================================================================
    已核实的配置事实：
      · EquipBase 1913 行**没有任何星级列**（只有部位/套装/属性权重/价格/经验）
      · Stage 的 `m_StageDropQuality` 是 **UI 图标名**（'instance_content_btn01_n'），
        不是数值品质 —— 拿它当品质会全错
      · EquipIdentify / DropGroup 也没有星级字段
      · `EquipStarViceWeight.m_StarWeighted` 是"副属性权重组 → 星级"的权重，
        **不是**"装备 → 星级"（它的 394 个 m_id 里只有 1..15 是"星级抽法"）

    ⇒ 原版的掉落星级只能由服务端策略决定。本私服的口径（**显式声明，不是配置值**）：

        阶位 = EquipSuit.m_SuitLevel（0..3）+ EquipSuit.m_EquipScore（5万/6万/7万）
                + Item.m_Quality==6（神化，+1 级）
        星级 = 该阶位的区间 [lo, hi]，按 itemId 哈希在区间内**确定性**取一档

    选这六档的理由：每一档的强化上限都 > 0（3★=4 级起跳），
    并且品质序列**严格单调**（跳过 10★→6、11★→8 这两个回落点），
    档位表见 GRADES 的注释。

自检：python equip_rank.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")

import cfg469            # noqa: E402  CommonConfig
import equip_cfg         # noqa: E402  17 张表

# ---------------------------------------------------------------- 常量
STAR_MIN = 1
STAR_MAX = 13            # EquipStarQuality 13 行；客户端 GetMaxStars() = 该表行数

# 副属性槽位硬上限：EquipRecastRule.m_ViceAttrNum = 4（实测唯一一行）
VICE_MAX_SLOTS = 4

# CommonConfig 键名（客户端同名读取）
CFG_LEVEL_LIMIT = "vEquipQualityLevelLimit"
CFG_ADVANCE_QUALITY = "vEquipAdvanceQuality"
CFG_ADVANCE_LEVEL = "iEquipAdvanceLevel"
CFG_MILEPOST = "EquipMilepost"

# star → 强化等级上限（配置缺失时的**保守兜底**；正常一律走配置）
_LEVEL_CAP_FALLBACK = [0, 0, 4, 8, 12, 16, 12, 16, 16, 16, 16, 16, 16]

# 品质中文名 —— **官方图 × 客户端枚举 双重定稿**（阶段505）
#
# 【证据一：官方图】用户提供的游戏内「品质分级」说明图写明六档。
# 【证据二：客户端枚举】`common/defines` 里 `ItemQuality` 枚举 13 档的**英文键名**
#   （反汇编原文见 _docs/equip/_s504_defines_quality.txt L0329-0356）：
#       White=1 Green=2 Blue=3 Purple=4 Orange=5 Red=6
#       AncientLegend=7 AncientMythology=8 Exclusive=9
#       MythologyYellow=10 MythologyRed=11 MutationsT2Red=12 MutationsT3Red=13
#
#   两份证据在 3..8 档上**逐档一字对应**，颜色也一致 —— 这是本模块最硬的一条链：
#
#   品质  客户端枚举          官方图     星级  上限  词条   配置证据
#    3    Blue               稀有(蓝)   3★   +4    1     vEquipQualityLevelLimit[3]=4
#    4    Purple             史诗(紫)   4★   +8    2     [4]=8
#    5    Orange             传说(金)   5★   +12   3     [5]=12
#    6    Red                神话(红)   6★   +16   4     [6]=16
#    7    AncientLegend      上古传说   7★   +12   3     [7]=12（回落）
#    8    AncientMythology   上古神话   8★   +16   4     [8]=16
#
#   由此还独立证明了 `vEquipQualityLevelLimit` **按星级索引**：
#   除了字节码 `GETTABLE m_mMaxLevel[starLvl]`（1 基无 -1），
#   「枚举名↔图上颜色档一一对应」是第二条独立证据。
#
#   1★/2★（White/Green）是"不能强化"的材料档（上限 0），图上不存在这两档。
#   9..13（Exclusive / Mythology / Mutations）是神化·变异段，图里没画。
_QUALITY_NAME = {
    3: "稀有", 4: "史诗", 5: "传说", 6: "神话", 7: "上古传说", 8: "上古神话",
}
# 客户端 ItemQuality 枚举的英文键名（只作排查/日志用，不参与显示）
_QUALITY_ENUM = {
    1: "White", 2: "Green", 3: "Blue", 4: "Purple", 5: "Orange", 6: "Red",
    7: "AncientLegend", 8: "AncientMythology", 9: "Exclusive",
    10: "MythologyYellow", 11: "MythologyRed",
    12: "MutationsT2Red", 13: "MutationsT3Red",
}
_QUALITY_FLAG = {
    1: "common_tips_bg_rank1", 2: "common_tips_bg_rank2", 3: "common_tips_bg_rank3",
    4: "common_tips_bg_rank4", 5: "common_tips_bg_rank5", 6: "common_tips_bg_rank6",
    7: "common_tips_bg_rank5", 8: "common_tips_bg_rank6", 9: "common_tips_bg_rank6",
    10: "common_tips_bg_rank6", 11: "common_tips_bg_rank6", 12: "common_tips_bg_rank6",
    13: "common_tips_bg_rank6",
}
# GM 面板用的颜色档（与 m_QualityFlag / m_QualityEffect 对齐，只用于显示）
_QUALITY_COLOR = {
    1: "#8c8c8c", 2: "#4fae5a", 3: "#4a90d9", 4: "#a259d9", 5: "#e0a33c",
    6: "#e05a3c", 7: "#e0a33c", 8: "#e05a3c", 9: "#e05a3c",
    10: "#d94a4a", 11: "#d94a4a", 12: "#ffdc4a", 13: "#ffdc4a",
}
_QUALITY_EFFECT = {
    1: "", 2: "", 3: "", 4: "", 5: "", 6: "",
    7: "fx_ui_farme_y", 8: "fx_ui_farme_r", 9: "fx_ui_farme_r",
    10: "fx_ui_farme_r", 11: "fx_ui_farme_r",
    12: "fx_ui_farme_S", 13: "fx_ui_farme_S",
}

# 阶位 → (名称, 星级)
#
# ★ [阶段505] 全部改成**单值**，原来的区间 (lo,hi) 是错的来源之一。
#   官方图给的是"品级 ↔ 星级 ↔ 强化上限 ↔ 词条数"一一对应，
#   同一个品级内部没有高低之分；而我上一轮用区间在内部随机取星，
#   于是同品级的装备出现了"3 星和 4 星混着"（也就是用户看到的词条数不一致）。
#
#   现在的映射直接抄图上的六档：
#     稀有 3★ / 史诗 4★ / 传说 5★ / 神话 6★ / 上古传说 7★ / 上古神话 8★
#   品质（客户端框颜色）就是星级本身，3..8 连续，与图上颜色顺序一致。
GRADES = [
    {"grade": 0, "name": "稀有", "star": 3},
    {"grade": 1, "name": "史诗", "star": 4},
    {"grade": 2, "name": "传说", "star": 5},
    {"grade": 3, "name": "神话", "star": 6},
    {"grade": 4, "name": "上古传说", "star": 7},
    {"grade": 5, "name": "上古神话", "star": 8},
]
GRADE_MAX = len(GRADES) - 1

# 客户端图集名模板：UI/Common/EquipUIHelper proto#1 pc114-115
FRAME_ATLAS_PREFIX = "common_Image_Depot_110"


# ---------------------------------------------------------------- 缓存
_LEVEL_CAP = None
_STAR2Q = None


class _CfgMissing(RuntimeError):
    pass


def _parse_ints(s):
    """'0;0;4;8' / '0,0,4,8' → [0,0,4,8]（兼容两种分隔符）。"""
    out = []
    for tok in str(s or "").replace(";", ",").split(","):
        tok = tok.strip()
        if not tok:
            continue
        try:
            out.append(int(float(tok)))
        except ValueError:
            out.append(0)
    return out


def _level_cap_table():
    """[上限 for star 1..13]，来自 CommonConfig.vEquipQualityLevelLimit。

    配置缺失/长度不足时按 _LEVEL_CAP_FALLBACK 补齐，并在 stderr 说明 ——
    不静默当成 0（那会让所有装备不能强化）。
    """
    global _LEVEL_CAP
    if _LEVEL_CAP is not None:
        return _LEVEL_CAP
    arr = []
    try:
        raw = cfg469.common_config(CFG_LEVEL_LIMIT)
        arr = _parse_ints(raw) if raw is not None else []
    except Exception:                                   # noqa: BLE001
        arr = []
    if len(arr) < STAR_MAX:
        print("[equip_rank] 警告：CommonConfig.%s 读到 %d 项（应 %d），缺的用兜底表"
              % (CFG_LEVEL_LIMIT, len(arr), STAR_MAX), file=sys.stderr)
        arr = (arr + _LEVEL_CAP_FALLBACK)[:STAR_MAX]
    _LEVEL_CAP = [max(0, int(x)) for x in arr[:STAR_MAX]]
    return _LEVEL_CAP


def level_cap(star):
    """该星级的强化等级上限（0 = 完全不能强化）。star 1..13。"""
    s = max(STAR_MIN, min(STAR_MAX, int(star or STAR_MIN)))
    return _level_cap_table()[s - 1]


def _star2quality():
    """star → quality，来自 EquipStarQuality 的双键表（客户端 GetQualityByStarLvl 同源）。"""
    global _STAR2Q
    if _STAR2Q is not None:
        return _STAR2Q
    m = {}
    try:
        tbl = equip_cfg.cfg()["star_quality"]
        for (st, q) in tbl.keys():
            st, q = int(st), int(q)
            if st == q:
                m[st] = q
        # 非单调的三行（10→6 / 11→8）：双键里 m_EquipStar != m_EquipQuality，
        # 上面的 st==q 循环收不到，必须按 star 归并一次。
        for (st, q) in tbl.keys():
            st = int(st)
            if st not in m:
                m[st] = int(q)
    except Exception:                                   # noqa: BLE001
        m = {i: i for i in range(1, STAR_MAX + 1)}
    _STAR2Q = m
    return _STAR2Q


def quality_of_star(star):
    """星级 → 品质（1..13）。**非单调**：10★→6、11★→8，别写 star/2。"""
    s = max(STAR_MIN, min(STAR_MAX, int(star or STAR_MIN)))
    return int(_star2quality().get(s, s))


def quality_enum(quality):
    """客户端 `ItemQuality` 枚举里的英文键名（White/Blue/…）。排查与日志用。"""
    return _QUALITY_ENUM.get(int(quality or 0), "Q%d" % int(quality or 0))


def quality_name(quality):
    """品质的中文名。

    3..8 档用官方图给的中文（与客户端枚举 Blue/Purple/Orange/Red/
    AncientLegend/AncientMythology 一一对应）；其余档**不编造**，
    给「品质 N」+ 枚举名，便于对着游戏截图核对。
    """
    q = int(quality or 0)
    if q in _QUALITY_NAME:
        return _QUALITY_NAME[q]
    return "品质 %d（%s）" % (q, quality_enum(q))


def quality_color(quality):
    return _QUALITY_COLOR.get(int(quality or 1), "#8c8c8c")


def quality_flag(quality):
    return _QUALITY_FLAG.get(int(quality or 1), "common_tips_bg_rank1")


def quality_effect(quality):
    return _QUALITY_EFFECT.get(int(quality or 1), "")


def frame_atlas(quality):
    """客户端实际去 Atlas_Common 取的 sprite 名（1101..11013 全部实测存在）。"""
    return FRAME_ATLAS_PREFIX + str(int(quality or 1))


# ---------------------------------------------------------------- 阶位
def _suit_of(item_id):
    b = equip_cfg.equip_base(item_id)
    if not b:
        return None, None
    sid = int(b.get("m_EquipSuitid") or 0)
    suits = equip_cfg.cfg()["suit"]
    s = suits.get(str(sid)) or suits.get(sid) or {}
    return b, s


def grade_of(item_id):
    """装备品级 0..5 = 官方图上的六档。

    [阶段505] 判据换成 **(EquipSuit.m_SuitLevel, EquipSuit.m_EquipScore)** 二级键。
    上一轮用 `Item.m_Quality==6` 做 +1 档是错的：那个字段只有 1/6 两档，
    会把 74 件神化装备从各自品级里顶出去，凑不出图上那六档。

    实测（1913 件逐件统计）(SuitLevel, EquipScore) 恰好只有 7 个组合，
    把最低那两个 40000/50000 合成一档后正好是**图上六档**，且件数单调：

        star 3  稀有       (SL 0, score 40000) + (SL 0, score 50000)   62 件
        star 4  史诗       (SL 0, score 60000)                          15 件
        star 5  传说       (SL 0, score 70000)                         244 件
        star 6  神话       (SL 1, score 70000)                         794 件
        star 7  上古传说   (SL 2, score 70000)                         266 件
        star 8  上古神话   (SL 3, score 70000)                         532 件
                                                              合计 1913 件 ✓

    为什么 40000 与 50000 要并档：官方图只有六档，而配置里有七个组合；
    40000（15 件）和 50000（47 件）都是最低阶套装（新手装），
    图上「稀有 = 新手过渡装」正好覆盖这两批。合并后 s3 有 62 件、
    s4 只有 15 件 —— 这个"起步档大、史诗档小"的分布也与"过渡装 → 主力装"的描述一致。
    """
    b, s = _suit_of(item_id)
    if not b:
        return 0
    # ★ [红装变金装修复] 神话红装(Mythic Gear)客户端红框 quality 6 = star 6（4 条词条）。
    #   两类装备客户报「变金装、只有三条词条」：
    #   ① Item.m_Quality==6：74 件 920xxx（古灵绝秘/炼狱GM装等）；
    #   ② icon_suit_G_* 三套 TR 红装：血炎龙裔/咆哮雄狮/独狼绝境
    #      (711900/712000/723000)，Item.m_Quality 虽是 1，但客户确认为红装。
    #   过去它们都被 (SuitLevel,EquipScore) 判到 star5(金装3条)。
    #   G_ 前缀精确匹配：icon_suit_Grace 不是 icon_suit_G_，不会误伤。
    if int(b.get("quality") or 0) == 6 or str(s.get("m_SuitIcon") or "").startswith("icon_suit_G_"):
        return 3        # 神话 6★ -> quality 6 红框、4 词条
    sl = int(s.get("m_SuitLevel") or 0)
    score = int(s.get("m_EquipScore") or 0)
    if sl >= 3:
        return 5        # 上古神话 8★
    if sl == 2:
        return 4        # 上古传说 7★
    if sl == 1:
        return 3        # 神话     6★
    # suitLevel == 0：按 EquipScore 细分（这一层独有 4/5/6/7 万四档）
    if score >= 70000:
        return 2        # 传说     5★
    if score >= 60000:
        return 1        # 史诗     4★
    return 0            # 稀有     3★（40000 与 50000 并档）


def grade_name(grade):
    g = max(0, min(GRADE_MAX, int(grade or 0)))
    return GRADES[g]["name"]


def star_band(grade):
    """该阶位对应的星级。阶段505 起是**单值**，返回 (star, star) 保持旧调用方可用。

    为什么不再有区间：官方图里每个品级就是一个固定星级，
    「同品级内部随机取星」会直接导致同品级的装备词条数不一样（用户报的问题）。
    """
    g = max(0, min(GRADE_MAX, int(grade or 0)))
    s = int(GRADES[g]["star"])
    return (s, s)


def star_for(item_id, uid=0):
    """这件装备该是几星 —— **阶位决定的唯一值**，与 uid 无关。

    [阶段505] 去掉了 uid 参与。上一轮用它做「同 id 多件有高低差」，
    结果同品级的装备星级错开，客户端按星级算出来的**词条条数**跟着错开
    （3★=1 条、4★=2 条），面板上看起来就是"同类装备词条不一致"。
    官方图里品级决定词条数，同一件装备不管第几件都是同一个星级。

    `uid` 参数保留只为兼容既有调用方，不参与计算。
    """
    g = grade_of(item_id)
    return int(GRADES[g]["star"])


# ---------------------------------------------------------------- 词条数（客户端字节码口径）
def vice_count_of_star(star):
    """该星级**应该有几条**副属性 —— 官方图的「拥有 N 条随机副属性」。

    这不是照图抄的，是从客户端 `_CreateEquip`（GameData/EquipData proto #27）
    的**显示截断式**直接推出来的（dis_198 L1564-1570）：

        L1564  floor(iIntensifyLvl / 4)                    → R3
        L1565  floor(GetMaxLevelByStarLvl(iStarLvl) / 4)   → R4
        L1566  if (R3 < R4) then R3 = R4                   ← 取两者较大
        L1569  ipairs(vViceAttrList)                       ← index 从 1 起
        L1570  LE if (R8 <= R3)                            ← 只保留前 R3 条

    即 **显示条数 = max(floor(强化等级/4), floor(该星强化上限/4))**。
    等级只会让它变大，不会变小 —— 所以一个星级的**固有词条数**
    就是 `floor(level_cap(star) / EquipMilepost)`：

        3★ 上限 4  → 4/4  = 1 条   （官方图：稀有   1 条 ✓）
        4★ 上限 8  → 8/4  = 2 条   （官方图：史诗   2 条 ✓）
        5★ 上限 12 → 12/4 = 3 条   （官方图：传说   3 条 ✓）
        6★ 上限 16 → 16/4 = 4 条   （官方图：神话   4 条 ✓）
        7★ 上限 12 → 12/4 = 3 条   （官方图：上古传说 3 条 ✓）
        8★ 上限 16 → 16/4 = 4 条   （官方图：上古神话 4 条 ✓）

    六档全中，且**推导过程完全独立于那张图** —— 图只是事后交叉验证。
    这条同时解释了为什么用户会看到「都是统一两条」：
    旧实现把 1★ 当所有装备的星级，而 1★/2★ 的上限是 0，
    `floor(0/4)=0` 本该 0 条，却被 `max(VICE_MIN=2, …)` 兜成 2 条。

    9..13 星（神化后段，图里没画）上限都是 16 ⇒ 同样 4 条，
    靠属性数值而非条数区分强弱（见 master/vice 池的星级曲线）。
    """
    s = max(STAR_MIN, min(STAR_MAX, int(star or STAR_MIN)))
    return max(0, min(VICE_MAX_SLOTS, level_cap(s) // max(1, milepost())))


def vice_cap_by_level(star, level):
    """当前强化等级下**真正生效**的条数。

    ⚠️ 与 `vice_count_of_star`（显示几条）**不是同一个数**。
       显式区分这两件事是本轮最关键的修正之一：

       显示条数（_CreateEquip #27 L1564-1570）：
           max(floor(lvl/4), floor(cap/4))     ← 等级只增不减，最低=该星固有数
       生效条数（_CalcEquipViceAttr #110 L5216）：
           floor(lvl/4) 放在 `index*4 <= lvl` 里判，index 是 **ipairs 1 基**
           ⇒ 第 1 条要 lvl>=4、第 2 条要 lvl>=8、第 3 条要 12、第 4 条要 16
           ⇒ **0 级时一条都不生效**

    旧 `equip_sys.vice_unlocked_count` 写的是 `i*4 <= lv`（i 从 0 起），
    等于「第 1 条 0 级就生效」——比原版**早 4 级**白送一整条词条。
    """
    total = vice_count_of_star(star)
    if total <= 0:
        return 0
    step = max(1, milepost())
    n = int(level or 0) // step
    return max(0, min(total, n))


# ---------------------------------------------------------------- 强化上限（含夹钳）
def clamp_level(level, star):
    """把强化等级夹进 [0, level_cap(star)]。"""
    cap = level_cap(star)
    lv = int(level or 0)
    if lv < 0:
        return 0
    return min(lv, cap)


def level_is_full(level, star):
    return int(level or 0) >= level_cap(star)


# ---------------------------------------------------------------- 升华（Advance / Subliming）
def _advance_quality_map():
    """vEquipAdvanceQuality '6,10;8,11;12,13;11,11;' → {6:10, 8:11, 12:13, 11:11}"""
    out = {}
    try:
        raw = cfg469.common_config(CFG_ADVANCE_QUALITY) or ""
    except Exception:                                   # noqa: BLE001
        return out
    for seg in str(raw).replace(";", " ").split():
        if "," not in seg:
            continue
        a, b = seg.split(",", 1)
        try:
            out[int(a)] = int(b)
        except ValueError:
            pass
    return out


def advance_quality(quality):
    """升华后的品质档（客户端 IsEquipCanSubliming 用它查 m_vEquipAdvanceQuality）。"""
    return _advance_quality_map().get(int(quality or 0))


def advance_level_need():
    """升华所需的强化等级（CommonConfig.iEquipAdvanceLevel，实测 16）。"""
    try:
        return int(float(str(cfg469.common_config(CFG_ADVANCE_LEVEL) or "16").strip() or 16))
    except Exception:                                   # noqa: BLE001
        return 16


def can_subliming(item_id, star, level):
    """客户端 IsEquipCanSubliming 的等价判定（dis_198 proto #189 / L9505-9528）。

        m_vEquipAdvanceQuality[iQuality] 存在
        且 iIntensifyLvl >= iEquipAdvanceLevel
        且 vConfig.m_AdvanceEquipID > 0
    ⇒ 返回 (nextItemId, nextQuality, cost 原文) 或 None
    """
    b = equip_cfg.equip_base(item_id)
    if not b:
        return None
    nxt = int(b.get("m_AdvanceEquipID") or 0)
    if nxt <= 0:
        return None
    q = quality_of_star(star)
    nq = advance_quality(q)
    if nq is None:
        return None
    if int(level or 0) < advance_level_need():
        return None
    return (nxt, nq, b.get("m_AdvanceCost"))


def milepost():
    """副属性里程碑步长（CommonConfig.EquipMilepost，实测 4）。"""
    try:
        raw = cfg469.common_config(CFG_MILEPOST) or "4"
        arr = _parse_ints(raw)
        return arr[0] if arr else 4
    except Exception:                                   # noqa: BLE001
        return 4


# ---------------------------------------------------------------- 视图（GM / 日志用）
def describe(item_id, star, level=0):
    """一件装备在"品质显示"这条链上的完整视图。"""
    q = quality_of_star(star)
    cap = level_cap(star)
    g = grade_of(item_id)
    return {
        "itemId": int(item_id),
        "star": int(star),
        "level": int(level or 0),
        "quality": q,
        "qualityName": quality_name(q),
        "grade": g,
        "gradeName": grade_name(g),
        "starShould": star_for(item_id),      # 该件装备**应该**是几星（阶位决定）
        "viceCount": vice_count_of_star(star),          # 固有词条数
        "viceActive": vice_cap_by_level(star, level),   # 当前等级生效几条
        "levelCap": cap,
        "levelFull": int(level or 0) >= cap,
        "frame": frame_atlas(q),
        "flag": quality_flag(q),
        "effect": quality_effect(q),
        "color": quality_color(q),
    }


# ---------------------------------------------------------------- 自检
def _selftest():
    fails = []

    def ck(cond, msg):
        if not cond:
            fails.append(msg)
            print("   FAIL %s" % msg)
        else:
            print("   ok   %s" % msg)

    print("① 强化上限按星级（配置真值）")
    cap = _level_cap_table()
    print("   cap =", cap)
    ck(len(cap) == 13, "13 档")
    ck(cap[0] == 0 and cap[1] == 0, "1/2 星上限 0（配置原样，不能强化）")
    ck(cap[2] == 4, "3 星上限 4")
    ck(cap[5] == 16, "6 星上限 16")
    ck(cap[6] == 12, "7 星回落 12（非单调，与配置一致）")
    ck(all(cap[i] >= 4 for i in range(2, 13)), "3 星起每档都能强化")

    print("② 星级 → 品质（非单调）")
    exp = {1: 1, 5: 5, 6: 6, 9: 9, 10: 6, 11: 8, 12: 12, 13: 13}
    for s, q in exp.items():
        got = quality_of_star(s)
        ck(got == q, "star %d -> quality %d（实得 %d）" % (s, q, got))

    print("③ 边框图集名：1..13 全部对应真实 sprite")
    names = [frame_atlas(quality_of_star(s)) for s in range(1, 14)]
    print("   ", names[:4], "...", names[-2:])
    # 13 星 → 品质 {1..9,6,8,12,13} = 11 个不同值（10★→6、11★→8 与前档复用）
    ck(len(set(names)) == 11, "13 星映射到 11 个不同图集（10→6、11→8 复用）")
    ck(all(n in {frame_atlas(q) for q in range(1, 14)} for n in names),
       "每个框名都在品质 1..13 的取值域内")
    ck(frame_atlas(6) == "common_Image_Depot_1106", "6 星框名")
    ck(frame_atlas(13) == "common_Image_Depot_11013", "13 星框名")

    print("④ 阶位与星级区间")
    seen = {}
    for iid in (100101, 100401, 100801, 710801, 211321, 102305, 920001):
        g = grade_of(iid)
        lo, hi = star_band(g)
        seen[iid] = (g, lo, hi)
        ck(level_cap(lo) > 0, "%d 落在阶位 %d（%s），星级 %d..%d 上限>0"
           % (iid, g, grade_name(g), lo, hi))
    ck(len({v[0] for v in seen.values()}) >= 3, "抽样覆盖 ≥3 个阶位")
    # 阶位越高，品质必须越高（跳过 10/11 星那两条回落点的意义就在这里）
    prev = -1
    ok_mono = True
    for g in range(GRADE_MAX + 1):
        lo, hi = star_band(g)
        for s in sorted({lo, hi}):          # lo==hi 时只测一次
            q = quality_of_star(s)
            if q <= prev:
                ok_mono = False
            prev = q
    ck(ok_mono, "阶位↑ ⇒ 品质↑（严格单调，不落进 10★→6 / 11★→8）")
    ck(all(star_band(g)[0] not in (1, 2, 10, 11) for g in range(GRADE_MAX + 1)),
       "任何阶位都不派 1/2 星（上限0）与 10/11 星（品质回落）")

    print("⑤ star_for 确定性")
    a = star_for(710801, 7)
    b = star_for(710801, 7)
    c = star_for(710801, 8)
    ck(a == b, "同 (itemId,uid) 结果稳定")
    lo, hi = star_band(grade_of(710801))
    ck(lo <= c <= hi, "不同 uid 仍在区间内")
    # 每件装备用**它自己的**阶位区间校验（上面 lo/hi 是 710801 的，不能套给别人）
    off = [(i, R_band) for i in range(700000, 700400, 37)
           for R_band in [star_band(grade_of(i))]
           if not (R_band[0] <= star_for(i, 0) <= R_band[1])]
    ck(not off, "批量取值各自不出区间（越界 %d 条）" % len(off))

    print("⑥ 等级夹钳")
    ck(clamp_level(16, 3) == 4, "3 星 16 级 -> 4")
    ck(clamp_level(16, 7) == 12, "7 星 16 级 -> 12")
    ck(clamp_level(16, 13) == 16, "13 星 16 级不动")
    ck(clamp_level(-3, 6) == 0, "负数 -> 0")

    print("⑥c 客户端枚举名 ↔ 官方图六档（两条独立证据对账）")
    # 枚举原文：_docs/equip/_s504_defines_quality.txt L0329-0356
    EXPECT = {3: ("Blue", "稀有"), 4: ("Purple", "史诗"),
              5: ("Orange", "传说"), 6: ("Red", "神话"),
              7: ("AncientLegend", "上古传说"), 8: ("AncientMythology", "上古神话")}
    for q, (enum, cn) in EXPECT.items():
        ck(quality_enum(q) == enum, "品质 %d 枚举名 = %s" % (q, enum))
        ck(quality_name(q) == cn, "品质 %d 中文 = %s" % (q, cn))
    # 六档的星级必须是连续 3..8，且每档上限/词条与图一致
    stars = [star_band(g)[0] for g in range(GRADE_MAX + 1)]
    ck(stars == [3, 4, 5, 6, 7, 8], "六档星级连续 3..8（实得 %s）" % stars)
    ck([level_cap(s) for s in stars] == [4, 8, 12, 16, 12, 16],
       "六档上限 = +4/+8/+12/+16/+12/+16")
    ck([vice_count_of_star(s) for s in stars] == [1, 2, 3, 4, 3, 4],
       "六档词条 = 1/2/3/4/3/4")
    # 1/2 星（White/Green）是材料档：上限 0、0 条词条
    ck(quality_enum(1) == "White" and quality_enum(2) == "Green",
       "1/2 星 = White/Green（材料档）")
    ck(level_cap(1) == 0 and level_cap(2) == 0, "1/2 星上限 0")
    ck(vice_count_of_star(1) == 0 and vice_count_of_star(2) == 0,
       "1/2 星 0 条词条")

    print("⑦ 升华判定")
    aq = _advance_quality_map()
    print("   advance map =", aq)
    ck(aq.get(6) == 10 and aq.get(8) == 11 and aq.get(12) == 13,
       "vEquipAdvanceQuality 解析正确")
    ck(advance_level_need() == 16, "升华门槛 16 级")

    print("⑧ 里程碑")
    ck(milepost() == 4, "EquipMilepost = 4")

    print("⑨ describe 视图")
    d = describe(710801, 9, 12)
    print("   ", d)
    ck(d["quality"] == 9 and d["frame"].endswith("1109"), "品质/框名一致")
    ck(d["levelCap"] == 16, "9 星上限 16")

    print()
    if fails:
        print("FAILED %d 项" % len(fails))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(_selftest())
