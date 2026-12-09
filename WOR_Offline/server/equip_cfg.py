# -*- coding: utf-8 -*-
"""WOR 本地私服 —— 装备系统配置访问层（对标 gacha.py 的范式）。

=================================================================
【为什么要有这个模块】
=================================================================
装备相关的 17 张 muf 表在服务端此前**没有统一入口**：
  · 有的模块直接 `muf_table.load("EquipBase")` 现读（每次启动都重新解二进制，慢）；
  · 有的模块只认得表里的字符串列是 "a,b;c,d;" 但在自己文件里各写一遍解析；
  · 强化/重铸/鉴定要用到的主属性池（EquipMasterAttrPool 63 行）与副属性池
    （EquipViceAttrPool 69 行）从来没人读 —— 于是「装备属性怎么算」只能猜。
后果：装备能进背包、能在 CmdEquipData 里编码，但主/副属性数值没有权威来源。

本模块把这件事收敛成一个**配置访问层**：`build_cfg()` 一次性抽表 → 落
`equip_cfg.json`；之后所有访问器读缓存。和 `gacha.py` 完全同构：
    build_cfg(force=False) / cfg(force=False) / _tables() / _item_index()
    表里的字符串列统一交给 `_pairs` / `_ints` / `_groups` 三个解析器
    （对应 gacha 的 `_triples` / `_intlist` / `_pair`）。

=================================================================
【真值来源】—— 全部离线可复现
=================================================================
`D:\\Yx\\WOR\\_docs\\muf\\<表名>.bytes`（675 张 $muf_table）→ `muf_table.load()`。
本模块只吃这 17 张：

    EquipBase            1913 行 13 列   装备本体（部位/套装/主副属性权重）
    EquipStarQuality        13 行  6 列   星级×品质 → 价格/经验倍率、重铸消耗（**双主键**）
    EquipStarViceWeight    394 行  6 列   星级 → 副属性条数权重（"1,100;2,100;" 形态）
    EquipMasterAttrPool     63 行 17 列   主属性池（13 星 × 每星一条数值曲线，真数组）
    EquipViceAttrPool       69 行 34 列   副属性池（基础/升级两套取值，升级是 4 组）
    EquipIntensifyExpNew    17 行  6 列   强化表（0..16 级，13 档品质），**现行表**
    EquipIntensifyExp       16 行  2 列   强化表（1..16 级，6 档品质），**旧表，保留**
    EquipRecastRule          1 行  8 列   重铸规则
    EquipIdentify            6 行  4 列   鉴定规则（主键列名是 m_RuleId 不是 m_ID）
    EquipEffectGroup       707 行 12 列   套装效果条目（91 组，同 m_id 多行）
    EquipSuit               79 行 22 列   套装（含 m_SuitEffect "3,1500;6,1500;"）
    EquipCombat            374 行  2 列   战斗属性快照（m_AttributeCombat 真数组）
    EquipRecommend         310 行  5 列   每个英雄的推荐套装权重
    EquipThumbSystem         7 行  7 列   蓝图/图鉴槽位（部位 1/2，副属性条数）
    GalleryEquip             6 行 10 列   职业装备图鉴（主键是 m_ProfessionId）
    Attribute               72 行 12 列   属性定义（**没有名字列**，见下）
    ItemQuality             14 行  7 列   品质配色
    Item                  5743 行 38 列   只借 m_ItemId→m_Quality 做品质 join

=================================================================
【踩过的坑 —— 三条，都是实测出来的】
=================================================================
① **Attribute 表没有名字。** m_mDesc / m_mSimpleDesc / m_mScreenDesc 三个是
   `m_m*` 本地化列，muf 表里**整列不落盘**（`muf_table` 的既有行为），解析出来全是
   None。`m_AttrIcon` 是图标资源名（`hero_icon_life`），不是"生命"。
   ⇒ 中文名只存在于两处：`EquipMasterAttrPool.m_MainStateTypeName` 与
     `EquipViceAttrPool.m_ViceStateTypeName`（各 14 个 attrId，合起来覆盖装备用到的
     全部属性）。`attribute_name()` 因此按"属性池中文名 → attr<id>"回落，**不编造**。

② **品质没有独立的装备品质表。** 装备的品质来自 `Item.m_Quality`（装备在 Item 表里
   是 `m_ItemType=7`，1913/1913 命中；`m_BagType` 全 0）。实测只有两档：
   `1`（1839 件）、`6`（74 件）。反而是 `EquipStarQuality.m_EquipQuality` 取到 1..13 ——
   那 13 个值是**星级对应的品质档**（含 12/13 这种 Item 里不存在的档），
   两套体系不能混用；`star_quality()` 用 `(m_EquipStar, m_EquipQuality)` 精确命中。

③ **EquipStarQuality 的两键在 3 行里不相等。** 1..9 星是 `star == quality`，
   但 10 星→quality 6、11 星→quality 8（12/13 星又相等）。所以访问器必须**按双键查**；
   单键查的话 `star_quality(10, 10)` 会落空 —— 这是这套表最容易静默出错的地方。
   另提供 `star_quality_by_star(star)` 做"我知道星、不知道品质"的宽松查询，
   但它**只在该星唯一命中时返回值**，有歧义就返回 None，不替你挑。

④ **EquipMasterAttrPool 的星列里装的是"强化等级曲线"，不是"星级"。**
   13 个 `m_StarXxxStateNum` 列名讲的是**星级**（选哪一列 = 这件装备几星），
   但每列里那 **17 个数**讲的是**强化等级**（0..16 级，或 1..17 视索引基准），
   不是"13 星 + 4 格预留"——我第一版就是这么误解的，被两个证据推翻：

     a) 819 列（63 池 × 13 星）**全部单调非减**（`probe8` 实测 0 违例）。
        如果是"星级"维，同列内的 17 个值应该重复或塌缩，不会严格单调递增。
     b) 17 == `EquipIntensifyExpNew` 的行数（等级 0..16 共 17 条）。
     c) 工程里 `equip_sys.py`（阶段481，从客户端 Lua 字节码取证）明写：
        `arr = row["m_Star<N>StateNum"]  # 17 个值 = 强化等级 1..17`
        `val = arr[clamp(level,1,len(arr)) - 1]`

   ⇒ 取值是 **`row["m_Star<星>StateNum"][强化等级-1]`**：
     先按星级选列，再按强化等级选下标。**两个维度不能搞反**。

⑤ **EquipViceAttrPool 的 levelup 组数不是恒定 4。**
   实测 897 个格（69 池 × 13 星）里：**4 组 611 格、10 组 286 格**。
   组数 = "强化等级分段数"（每 4 级一档，见 `equip_sys.vice_attr` 的 `tier_idx`），
   10 组的那批是后期池（如 918 号「暴击伤害」池 minNum=1、值全 1，是占位池）。
   所以本模块**不假设 4**，`_groups()` 按实际组数返回；`meta.vice_levelup_groups`
   只记池 1 的值（=4）当参考，**不要拿它当全局常量**。

=================================================================
【私服自造 vs 客户端原配置】
=================================================================
本层**只搬运、不发明**：所有数值都逐字来自 muf 表，唯一的"派生"是
  · 字符串列 → Python 结构（`_pairs` / `_ints` / `_groups`）；
  · `Item` 品质 join 到 `EquipBase` 行（新增键 `quality`，标 `_derived`）；
  · 统计量（部位分布/品质分布/两级上限）写进 `meta`。
没有任何一个数值是本模块编的。哪些表是"客户端原配置"见上表出处一节 —— 全部都是。

=================================================================
【用法】
=================================================================
    import equip_cfg
    equip_cfg.build_cfg()                     # 首次：抽表 + 落盘 equip_cfg.json
    equip_cfg.equip_base(100101)              # {'m_Equipid': 100101, 'm_EquipType': 0, …}
    equip_cfg.star_quality(1, 1)["m_StarPriceRatio"]      # 100
    equip_cfg.master_attr_pool(1)["m_MainStateTypeid"]    # 7（生命）
    equip_cfg.vice_attr_pool(1)["m_StarOneLevelupState"]  # [[60,120],[60,120],[60,120],[60,480]]
    equip_cfg.equips_by_type(2)               # 646 件的 itemId 列表
    equip_cfg.attribute_name(24)              # '暴击率'
自检：python equip_cfg.py --selftest
"""
import io
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.stdout.reconfigure(encoding="utf-8")

from muf_table import load as _muf_load   # noqa: E402

CFG_CACHE = os.environ.get("WOR_EQUIP_CFG", os.path.join(HERE, "equip_cfg.json"))
MUF_DIR = os.environ.get(
    "WOR_MUF_DIR",
    os.path.abspath(os.path.join(HERE, "..", "..", "_docs", "muf")),
)

# 这版（1.6.39.829.1）逐表实测行数 —— 只用于自检断言，不作为逻辑分支依据。
# 客户端更新后先跑 build_cfg() 看差，再改这里，别拿它当年限判断。
NROWS = {
    "EquipBase": 1913,
    "EquipStarQuality": 13,
    "EquipStarViceWeight": 394,
    "EquipMasterAttrPool": 63,
    "EquipViceAttrPool": 69,
    "EquipIntensifyExpNew": 17,
    "EquipIntensifyExp": 16,
    "EquipRecastRule": 1,
    "EquipIdentify": 6,
    "EquipEffectGroup": 707,
    "EquipSuit": 79,
    "EquipCombat": 374,
    "EquipRecommend": 310,
    "EquipThumbSystem": 7,
    "GalleryEquip": 6,
    "Attribute": 72,
    "ItemQuality": 14,
}

# 装备在 Item 表里的 m_ItemType（1913/1913 实测）
ITEM_TYPE_EQUIP = 7


_CFG = None


# ================================================================
# 一、字符串列解析器（对标 gacha 的 _triples / _intlist / _pair）
# ================================================================
def _int(v, d=0):
    """容错 int：None / '' / 'abc' 一律给默认值。"""
    try:
        return int(v)
    except (TypeError, ValueError):
        return d


def _pairs(s):
    """"103,100;101,100;" -> [(103,100), (101,100)]

    表的形态不统一，三种都见过（都实测过）：
        "1,100;2,100;"   末尾有分号
        "302,3000;304,3000;306,3000;308,3000"   末尾没分号
        ""               空串（EquipBase.m_FixedViceStateWeighted 大量是空）
    坏段（字段数 < 2、非数字）**丢掉不抛** —— 半张好表比整表炸掉有用。
    真数组（T[][] 已被 muf_table 解成 [[a,b], …]）也走这个函数。
    """
    if isinstance(s, (list, tuple)):
        out = []
        for x in s:
            if isinstance(x, (list, tuple)) and len(x) >= 2:
                out.append((_int(x[0]), _int(x[1])))
        return out
    out = []
    for seg in str(s or "").split(";"):
        seg = seg.strip()
        if not seg:
            continue
        f = seg.split(",")
        if len(f) < 2:
            continue
        try:
            out.append((int(f[0]), int(f[1])))
        except ValueError:
            continue
    return out


def _ints(s):
    """"13;24;25" 或 "13,24,25" 或 [13,24] -> [13, 24]（一维整数列表）"""
    if isinstance(s, (list, tuple)):
        vals = s
    else:
        vals = str(s or "").replace(",", ";").split(";")
    out = []
    for v in vals:
        try:
            out.append(int(str(v).strip()))
        except ValueError:
            pass
    return out


def _groups(s):
    """"60,120;60,120;60,120;60,480;" -> [[60,120],[60,120],[60,120],[60,480]]

    EquipViceAttrPool 的 13 个 `m_StarXxxLevelupState` 全是这个形态：
    `"a,b;a,b;a,b;a,b;"` —— 每组 2 值（长度 = `m_LevelupStateMinNum`），
    **组数按池不同**：实测 4 组 611 格、10 组 286 格（见模块头坑⑤），
    所以这里不假设组数，来几组收几组。
    与 `_pairs` 的区别：这里保留「组」边界。组 = 强化等级分段（每 4 级一档，
    见 `equip_sys.vice_attr` 的 tier_idx）；摊平成一维就把分段语义丢了。
    """
    out = []
    # 已是嵌套数组（build_cfg 的产物 / 缓存回读后就是 list[list]）→ 幂等返回。
    # 踩过：只写字符串分支时，第二次调用（走缓存）拿到 list，被 str() 糊成
    # "[60, 120]" 再按 ';' 拆 → 空列表，_groups 往返测试直接归零。
    if isinstance(s, (list, tuple)):
        for g in s:
            if isinstance(g, (list, tuple)):
                out.append([_int(x) for x in g])
            else:
                out.append([_int(g)])
        return out
    for seg in str(s or "").split(";"):
        seg = seg.strip()
        if not seg:
            continue
        g = []
        for f in seg.split(","):
            try:
                g.append(int(f.strip()))
            except ValueError:
                pass
        if g:
            out.append(g)
    return out


def _strlist(s):
    """"icon_suit_A;icon_suit_B" -> ['icon_suit_A', 'icon_suit_B']"""
    if isinstance(s, (list, tuple)):
        return [str(x) for x in s]
    return [x.strip() for x in str(s or "").split(";") if x.strip()]


# ================================================================
# 二、抽表
# ================================================================
def _tables():
    """表名 → [{列: 值}]（只取本模块需要的 17 张 + Item）。"""
    want = list(NROWS) + ["Item"]
    out = {}
    for n in want:
        try:
            t = _muf_load(n, muf_dir=MUF_DIR)
            out[n] = [dict(zip(t["hdr"], r)) for r in t["rows"]]
        except Exception as e:  # noqa: BLE001
            print("[equip] 表 %s 读取失败: %r" % (n, e), file=sys.stderr)
            out[n] = []
    return out


def _group_count_hist(vice):
    """levelup 组数直方图：{组数: 出现格数}。69 池 × 13 星 = 897 格。"""
    hist = {}
    for row in vice.values():
        for c in ("m_StarOneLevelupState", "m_StarTwoLevelupState",
                  "m_StarThreeLevelupState", "m_StarFourLevelupState",
                  "m_StarFiveLevelupState", "m_StarSixLevelupState",
                  "m_StarSevenLevelupState", "m_StarEightLevelupState",
                  "m_StarNineLevelupState", "m_StarTenLevelupState",
                  "m_StarElevenLevelupState", "m_StarTwelveLevelupState",
                  "m_StarThirteenLevelupState"):
            k = str(len(row.get(c) or []))
            hist[k] = hist.get(k, 0) + 1
    return dict(sorted(hist.items(), key=lambda kv: int(kv[0])))


def _item_index(item_rows):
    """Item → {itemId: quality}，外加 {itemId: itemType} 用来校验"这确实是装备"。

    Item 表的字段名是 **m_ItemId / m_Quality / m_ItemType**（不是 itemId/quality）。
    按 m_ 前缀查；如果哪天实现换了短名，两种都认 —— gacha._item_index 就是
    因为只认一边，静默变过空表（池子英雄数 0），这个坑不再踩第二次。
    """
    qual, itype = {}, {}
    for r in item_rows:
        iid = r.get("m_ItemId", r.get("itemId"))
        if iid is None:
            continue
        iid = _int(iid, -1)
        if iid < 0:
            continue
        qual[iid] = _int(r.get("m_Quality", r.get("quality")), 0)
        itype[iid] = _int(r.get("m_ItemType", r.get("itype")), 0)
    return qual, itype


# ================================================================
# 三、构建
# ================================================================
def build_cfg(force=False):
    """从 muf 表抽装备配置 → 写 equip_cfg.json。

    缓存只存**派生结果**，原始表随时可重建（和 gacha 一样的取舍：宁可多占
    一点 JSON 体积，也不要每次启动解 675 张二进制）。
    """
    global _CFG
    if _CFG is not None and not force:
        return _CFG
    if not force and os.path.exists(CFG_CACHE):
        try:
            _CFG = _load_cached(CFG_CACHE)
            return _CFG
        except Exception as e:  # noqa: BLE001
            print("[equip] 缓存不可用，重建: %r" % (e,), file=sys.stderr)

    t0 = time.time()
    T = _tables()
    qual_of, type_of = _item_index(T.get("Item") or [])

    # ---- EquipBase：装备本体
    base = {}
    for r in T["EquipBase"]:
        iid = _int(r.get("m_Equipid"), -1)
        if iid < 0:
            continue
        base[iid] = {
            "m_Equipid": iid,
            "m_EquipType": _int(r.get("m_EquipType")),
            "m_EquipSuitid": _int(r.get("m_EquipSuitid")),
            "m_MainStateWeighted": _pairs(r.get("m_MainStateWeighted")),
            "m_FixedViceStateWeighted": _pairs(r.get("m_FixedViceStateWeighted")),
            "m_ViceStateWeighted": _pairs(r.get("m_ViceStateWeighted")),
            "m_EffectID": _int(r.get("m_EffectID")),
            "m_ExclusiveEffectID": _int(r.get("m_ExclusiveEffectID")),
            "m_BasePrice": _int(r.get("m_BasePrice")),
            "m_BaseExp": _int(r.get("m_BaseExp")),
            "m_ConvertNewEquipId": _int(r.get("m_ConvertNewEquipId")),
            "m_AdvanceEquipID": _int(r.get("m_AdvanceEquipID")),
            "m_AdvanceCost": _pairs(r.get("m_AdvanceCost")),
            # 派生（跨表 join）：quality 来自 Item.m_Quality，name 恒空见模块头坑①
            "quality": qual_of.get(iid, 0),
            "_derived": ["quality"],
        }

    # ---- EquipStarQuality：双主键 (star, quality)
    sq = {}
    for r in T["EquipStarQuality"]:
        star = _int(r.get("m_EquipStar"))
        q = _int(r.get("m_EquipQuality"))
        sq[(star, q)] = {
            "m_EquipStar": star,
            "m_EquipQuality": q,
            "m_StarPriceRatio": _int(r.get("m_StarPriceRatio")),
            "m_StarExpRatio": _int(r.get("m_StarExpRatio")),
            "m_ReforgeCost": _pairs(r.get("m_ReforgeCost")),
            "m_LimitReforgeRule": _int(r.get("m_LimitReforgeRule")),
        }

    # ---- EquipStarViceWeight：4 个字符串列全是 "id,weight;" 形态
    svw = {}
    for r in T["EquipStarViceWeight"]:
        wid = _int(r.get("m_id"), -1)
        if wid < 0:
            continue
        svw[wid] = {
            "m_id": wid,
            "m_StarWeighted": _pairs(r.get("m_StarWeighted")),
            "m_ViceStateNumWeighted": _pairs(r.get("m_ViceStateNumWeighted")),
            "m_ForceFixedMasterAttr": _int(r.get("m_ForceFixedMasterAttr")),
            "m_ForceFixedViceAttrList": _pairs(r.get("m_ForceFixedViceAttrList")),
            "m_ViceAttrAllocation": _pairs(r.get("m_ViceAttrAllocation")),
        }

    # ---- EquipMasterAttrPool：13 个 m_StarXxxStateNum 已是真数组，直接搬
    star_cols_master = ["m_StarOneStateNum", "m_StarTwoStateNum", "m_StarThreeStateNum",
                        "m_StarFourStateNum", "m_StarFiveStateNum", "m_StarSixStateNum",
                        "m_StarSevenStateNum", "m_StarEightStateNum", "m_StarNineStateNum",
                        "m_StarTenStateNum", "m_StarElevenStateNum", "m_StarTwelveStateNum",
                        "m_StarThirteenStateNum"]
    master = {}
    for r in T["EquipMasterAttrPool"]:
        pid = _int(r.get("m_ID"), -1)
        if pid < 0:
            continue
        row = {
            "m_ID": pid,
            "m_MainStateTypeid": _int(r.get("m_MainStateTypeid")),
            "m_MainStateTypeName": r.get("m_MainStateTypeName") or "",
            "m_EquipScoreRatio": _int(r.get("m_EquipScoreRatio")),
        }
        for c in star_cols_master:
            row[c] = _ints(r.get(c))
        master[pid] = row

    # ---- EquipViceAttrPool：base 已是数组，levelup 是 "a,b;a,b;a,b;a,b;"
    star_cols_vice_base = ["m_StarOneBaseState", "m_StarTwoBaseState",
                           "m_StarThreeBaseState", "m_StarFourBaseState",
                           "m_StarFiveBaseState", "m_StarSixBaseState",
                           "m_StarSevenBaseState", "m_StarEightBaseState",
                           "m_StarNineBaseState", "m_StarTenBaseState",
                           "m_StarElevenBaseState", "m_StarTwelveBaseState",
                           "m_StarThirteenBaseState"]
    star_cols_vice_up = ["m_StarOneLevelupState", "m_StarTwoLevelupState",
                         "m_StarThreeLevelupState", "m_StarFourLevelupState",
                         "m_StarFiveLevelupState", "m_StarSixLevelupState",
                         "m_StarSevenLevelupState", "m_StarEightLevelupState",
                         "m_StarNineLevelupState", "m_StarTenLevelupState",
                         "m_StarElevenLevelupState", "m_StarTwelveLevelupState",
                         "m_StarThirteenLevelupState"]
    vice = {}
    for r in T["EquipViceAttrPool"]:
        pid = _int(r.get("m_ID"), -1)
        if pid < 0:
            continue
        row = {
            "m_ID": pid,
            "m_ViceStateTypeid": _int(r.get("m_ViceStateTypeid")),
            "m_ViceStateTypeName": r.get("m_ViceStateTypeName") or "",
            # 这是与 LevelupState 的 10 个区间一一对应的权重数组，原始形态
            # 是 [100,100,...]，不是 (id, weight) 对。用 _pairs 会静默解析成空表。
            "m_MilepostWeighted": _ints(r.get("m_MilepostWeighted")),
            "m_BaseStateMinNum": _int(r.get("m_BaseStateMinNum")),
            "m_LevelupStateMinNum": _int(r.get("m_LevelupStateMinNum")),
            "m_EquipScoreRatio": _int(r.get("m_EquipScoreRatio")),
            "m_ShowMaxState": _ints(r.get("m_ShowMaxState")),
        }
        for c in star_cols_vice_base:
            row[c] = _ints(r.get(c))
        for c in star_cols_vice_up:
            row[c] = _groups(r.get(c))
        vice[pid] = row

    # ---- 两张强化表（新的 17 行 0..16 级 / 老的 16 行 1..16 级，都保留）
    ien = {}
    for r in T["EquipIntensifyExpNew"]:
        lv = _int(r.get("m_EquipLevel"), -1)
        if lv < 0:
            continue
        ien[lv] = {
            "m_EquipLevel": lv,
            "m_EquipLevelExp": _ints(r.get("m_EquipLevelExp")),
            "m_IntensifySuccessRate": _ints(r.get("m_IntensifySuccessRate")),
            "m_IntensifyGuaranteeNum": _ints(r.get("m_IntensifyGuaranteeNum")),
            "m_EquipSoldMoney": _ints(r.get("m_EquipSoldMoney")),
        }
    ie = {}
    for r in T["EquipIntensifyExp"]:
        lv = _int(r.get("m_EquipLevel"), -1)
        if lv < 0:
            continue
        ie[lv] = {"m_EquipLevel": lv, "m_EquipLevelExp": _ints(r.get("m_EquipLevelExp"))}

    # ---- 重铸 / 鉴定（单键小表）
    recast = {}
    for r in T["EquipRecastRule"]:
        rid = _int(r.get("m_ID"), -1)
        if rid < 0:
            continue
        recast[rid] = {
            "m_ID": rid,
            "m_NumericalPointRule": _int(r.get("m_NumericalPointRule")),
            # 单段 "10005,1"，用 _pairs 也能解，返回长度 1 的列表（保留段语义）
            "m_NeedItem": _pairs(r.get("m_NeedItem")),
            "m_Cost": _pairs(r.get("m_Cost")),
            "m_CountLimit": _int(r.get("m_CountLimit")),
            "m_EquipQuality": _ints(r.get("m_EquipQuality")),
            "m_EquipLevel": _int(r.get("m_EquipLevel")),
            "m_ViceAttrNum": _int(r.get("m_ViceAttrNum")),
        }
    ident = {}
    for r in T["EquipIdentify"]:
        rid = _int(r.get("m_RuleId"), -1)      # 主键列名是 m_RuleId
        if rid < 0:
            continue
        ident[rid] = {
            "m_RuleId": rid,
            "m_Consume": _int(r.get("m_Consume")),
            "m_DropEquipType": _int(r.get("m_DropEquipType")),
            "m_Desc": _int(r.get("m_Desc")),
        }

    # ---- 套装效果（同 m_id 多行，按 m_index 排）
    eff = {}
    for r in T["EquipEffectGroup"]:
        gid = _int(r.get("m_id"), -1)
        if gid < 0:
            continue
        eff.setdefault(gid, []).append({
            "m_id": gid,
            "m_index": _int(r.get("m_index")),
            "m_AttrEffect": _pairs(r.get("m_AttrEffect")),
            "m_SkillEffect": _pairs(r.get("m_SkillEffect")),
            "m_SpecialEffect": _int(r.get("m_SpecialEffect")),
            "m_HeroEffect": _int(r.get("m_HeroEffect")),
            "m_FactionEffect": _int(r.get("m_FactionEffect")),
            "m_EffectIcon": r.get("m_EffectIcon") or "",
            "m_Weights": _int(r.get("m_Weights")),
            "m_Quality": _int(r.get("m_Quality")),
            "m_SuitEffectTitleID": _int(r.get("m_SuitEffectTitleID")),
            "m_SuitEffectDescribeID": _int(r.get("m_SuitEffectDescribeID")),
        })
    for rows in eff.values():
        rows.sort(key=lambda x: x["m_index"])

    # ---- 套装
    suits = {}
    for r in T["EquipSuit"]:
        sid = _int(r.get("m_Suitid"), -1)
        if sid < 0:
            continue
        suits[sid] = {
            "m_Suitid": sid,
            "m_SuitIcon": r.get("m_SuitIcon") or "",
            "m_SecondarySuitIcon": r.get("m_SecondarySuitIcon") or "",
            "m_SuitSort": _int(r.get("m_SuitSort")),
            "m_IncludedPosition": _ints(r.get("m_IncludedPosition")),
            "m_SuitEffectRequirement": _ints(r.get("m_SuitEffectRequirement")),
            "m_SuitEffectType": _ints(r.get("m_SuitEffectType")),
            "m_SuitEffect": _pairs(r.get("m_SuitEffect")),
            "m_SuitEffectPower": _ints(r.get("m_SuitEffectPower")),
            "m_SuitEffectDescribeID": _ints(r.get("m_SuitEffectDescribeID")),
            "m_SuitEquipid": _ints(r.get("m_SuitEquipid")),
            "m_SuitPriceRatio": _int(r.get("m_SuitPriceRatio")),
            "m_SuitExpRatio": _int(r.get("m_SuitExpRatio")),
            "m_EquipScore": _int(r.get("m_EquipScore")),
            "m_ThumbMasterAttr": _ints(r.get("m_ThumbMasterAttr")),
            "m_ThumbViceAttrPool": _ints(r.get("m_ThumbViceAttrPool")),
            "m_ThumbViceNum": _int(r.get("m_ThumbViceNum")),
            "m_CanAdvance": _int(r.get("m_CanAdvance")),
            "m_BlessAdvanceType": _int(r.get("m_BlessAdvanceType")),
            "m_BlessEffectID": _int(r.get("m_BlessEffectID")),
            "m_SuitLevel": _int(r.get("m_SuitLevel")),
        }

    # ---- 战斗属性快照（真数组 → [(attrId, value)]）
    combat = {}
    for r in T["EquipCombat"]:
        cid = _int(r.get("m_ID"), -1)
        if cid < 0:
            continue
        combat[cid] = {"m_ID": cid,
                       "m_AttributeCombat": _pairs(r.get("m_AttributeCombat"))}

    # ---- 英雄推荐套装
    rec = {}
    for r in T["EquipRecommend"]:
        hid = _int(r.get("m_HeroID"), -1)
        if hid < 0:
            continue
        rec[hid] = {
            "m_HeroID": hid,
            "m_LeftSuit": _pairs(r.get("m_LeftSuit")),
            "m_RightSuit": _pairs(r.get("m_RightSuit")),
            "m_ElseSuitParam": _int(r.get("m_ElseSuitParam")),
            "m_ScatteredParam": _int(r.get("m_ScatteredParam")),
        }

    # ---- 蓝图/图鉴槽位
    thumb = {}
    for r in T["EquipThumbSystem"]:
        tid = _int(r.get("m_ID"), -1)
        if tid < 0:
            continue
        thumb[tid] = {
            "m_ID": tid,
            "m_Position": _int(r.get("m_Position")),
            "m_Suit": _ints(r.get("m_Suit")),
            "m_MasterAttr": _ints(r.get("m_MasterAttr")),
            "m_ViceAttr": _ints(r.get("m_ViceAttr")),
            "m_ViceAttrNum": _int(r.get("m_ViceAttrNum")),
        }

    # ---- 职业装备图鉴（主键 m_ProfessionId）
    gallery = {}
    for r in T["GalleryEquip"]:
        pid = _int(r.get("m_ProfessionId"), -1)
        if pid < 0:
            continue
        gallery[pid] = {
            "m_ProfessionId": pid,
            "m_AttrId": _pairs(r.get("m_AttrId")),
            "m_EquipBufffId": _ints(r.get("m_EquipBufffId")),
            "m_EquipImage": _strlist(r.get("m_EquipImage")),
            "m_EquipText": _ints(r.get("m_EquipText")),
            "m_ArtifactBuffId": _int(r.get("m_ArtifactBuffId")),
            "m_ArtifactImage": r.get("m_ArtifactImage") or "",
        }

    # ---- 属性定义（没有名字列，见坑①）
    attr = {}
    for r in T["Attribute"]:
        aid = _int(r.get("m_ID"), -1)
        if aid < 0:
            continue
        attr[aid] = {
            "m_ID": aid,
            "m_AntiRelated": _int(r.get("m_AntiRelated")),
            "m_Related": _int(r.get("m_Related")),
            "m_AttrIcon": r.get("m_AttrIcon") or "",
            "m_CombatCoef": _int(r.get("m_CombatCoef")),
            "m_OccCorrect": _pairs(r.get("m_OccCorrect")),
            "m_display": _int(r.get("m_display")),
            "m_Display": _int(r.get("m_Display")),
            "m_type": _int(r.get("m_type")),
        }

    # ---- 品质配色
    iq = {}
    for r in T["ItemQuality"]:
        q = _int(r.get("m_QualityId"), -1)
        if q < 0:
            continue
        iq[q] = {
            "m_QualityId": q,
            "m_IconEffect": r.get("m_IconEffect") or "",
            "m_QualityFlag": r.get("m_QualityFlag") or "",
            "m_QualityEffect": r.get("m_QualityEffect") or "",
            "m_BattleQualityEffect": r.get("m_BattleQualityEffect") or "",
        }

    # ---- 索引：部位 / 套装
    by_type, by_suit = {}, {}
    for iid, row in base.items():
        by_type.setdefault(row["m_EquipType"], []).append(iid)
        by_suit.setdefault(row["m_EquipSuitid"], []).append(iid)
    for v in by_type.values():
        v.sort()
    for v in by_suit.values():
        v.sort()

    # ---- 属性中文名（只存在于两个属性池，坑①）
    attr_names = {}
    for row in master.values():
        attr_names.setdefault(row["m_MainStateTypeid"], row["m_MainStateTypeName"])
    for row in vice.values():
        attr_names.setdefault(row["m_ViceStateTypeid"], row["m_ViceStateTypeName"])

    max_star = max((s for s, _q in sq), default=0)
    max_lv = max(ien, default=0)

    _CFG = {
        "built_at": int(time.time()),
        "tables": {k: len(v) for k, v in T.items()},
        "meta": {
            "version_hint": "1.6.39.829.1",
            "max_star": max_star,
            "max_quality_of_star": max((q for _s, q in sq), default=0),
            "max_intensify_level": max_lv,
            "equip_type_counts": {str(k): len(v) for k, v in sorted(by_type.items())},
            "quality_counts": {str(q): sum(1 for r in base.values() if r["quality"] == q)
                               for q in sorted({r["quality"] for r in base.values()})},
            "master_attr_ids": {str(k): v["m_MainStateTypeid"] for k, v in master.items()},
            "vice_attr_ids": {str(k): v["m_ViceStateTypeid"] for k, v in vice.items()},
            "attr_names": {str(k): v for k, v in sorted(attr_names.items())},
            "star_master_value_len": len(master[1]["m_StarOneStateNum"]) if master else 0,
            # levelup 组数**不恒定**（见坑⑤）：按 (组数 → 出现格数) 如实记账
            "vice_levelup_group_counts": _group_count_hist(vice),
            "vice_levelup_groups": len(vice[1]["m_StarOneLevelupState"]) if vice else 0,
        },
        "equip_base": base,
        "star_quality": sq,
        "star_vice_weight": svw,
        "master_attr_pool": master,
        "vice_attr_pool": vice,
        "intensify_exp_new": ien,
        "intensify_exp": ie,
        "recast_rule": recast,
        "identify_rule": ident,
        "effect_group": eff,
        "suit": suits,
        "equip_combat": combat,
        "recommend": rec,
        "thumb_system": thumb,
        "gallery_equip": gallery,
        "attribute": attr,
        "item_quality": iq,
        # 索引一律用 **int 键**（内存态），字符串化只在 _dumpable 里做。
        # 踩过：这里直接写 {str(k): v} 时，冷启动（无缓存，走本函数）拿到的是
        # 字符串键，而 equips_by_suit(100100) 用 int 查 → 静默返回 []；
        # 只有走缓存的路径（_load_cached 会把键转回 int）才对，于是"删掉 json 就**
        # 才暴露。内存与磁盘两种形态必须一致。
        "by_type": by_type,
        "by_suit": by_suit,
        "item_quality_all": qual_of,
        "item_type_all": type_of,
    }
    _write_cache(_CFG)
    print("[equip] 配置构建完成 %.2fs：装备 %d / 部位 %d / 套装 %d / 属性池 %d+%d"
          % (time.time() - t0, len(base), len(by_type), len(suits),
             len(master), len(vice)), file=sys.stderr)
    return _CFG


def _write_cache(doc):
    """落盘。tuple 会被 json 变成 list，加载时再还原（见 _PAIR_COLS）。"""
    try:
        io.open(CFG_CACHE, "w", encoding="utf-8").write(
            json.dumps(_dumpable(doc), ensure_ascii=False))
    except Exception as e:  # noqa: BLE001
        print("[equip] 缓存写盘失败（不影响运行）: %r" % (e,), file=sys.stderr)


def _dumpable(doc):
    """转成可 JSON 化的形态（只动不能进 JSON 的两处，别的一律照原样）。

    必须转的：
      · star_quality 的 tuple 键 (star,quality) → "star,quality"
      · by_type / by_suit / item_quality_all / item_type_all 的 int 键
        （json.dumps 其实能把 int 键自动写成字符串，但**回读时是字符串**，
         两者形态不一致会在冷/热路径上产生不同结果 —— 已在 _load_cached 里
         统一按 int 还原，这里显式转是为了让磁盘形态稳定、diff 友好）
    """
    out = dict(doc)
    out["star_quality"] = {"%d,%d" % k: v for k, v in doc["star_quality"].items()}
    for k in ("by_type", "by_suit", "item_quality_all", "item_type_all"):
        out[k] = {str(kk): v for kk, v in (doc.get(k) or {}).items()}
    return out


# ================================================================
# 四、加载（缓存 → Python 结构，tuple 键/值都要还原）
# ================================================================
# 每个表里需要把 [[a,b], …] 还原成 [(a,b), …] 的列。加载时按这里做，别的列原样。
_PAIR_COLS = {
    "equip_base": ("m_MainStateWeighted", "m_FixedViceStateWeighted",
                   "m_ViceStateWeighted", "m_AdvanceCost"),
    "star_quality": ("m_ReforgeCost",),
    "star_vice_weight": ("m_StarWeighted", "m_ViceStateNumWeighted",
                         "m_ForceFixedViceAttrList", "m_ViceAttrAllocation"),
    "effect_group": ("m_AttrEffect", "m_SkillEffect"),
    "suit": ("m_SuitEffect",),
    "equip_combat": ("m_AttributeCombat",),
    "recommend": ("m_LeftSuit", "m_RightSuit"),
    "recast_rule": ("m_NeedItem", "m_Cost"),
    "gallery_equip": ("m_AttrId",),
    "attribute": ("m_OccCorrect",),
}
# 单行 dict 表（键 → int）；effect_group 的值是 list，单独处理
_INT_KEY_TABLES = ("equip_base", "star_vice_weight", "master_attr_pool",
                   "vice_attr_pool", "intensify_exp_new", "intensify_exp",
                   "recast_rule", "identify_rule", "suit", "equip_combat",
                   "recommend", "thumb_system", "gallery_equip", "attribute",
                   "item_quality", "by_type", "by_suit", "item_quality_all",
                   "item_type_all")


def _fix_pairs(rec, cols):
    for c in cols:
        v = rec.get(c)
        if isinstance(v, list):
            rec[c] = [tuple(x) if isinstance(x, list) else x for x in v]
    return rec


def _load_cached(path):
    doc = json.load(io.open(path, encoding="utf-8"))
    # 1) 单行 dict 表的 int 键
    for k in _INT_KEY_TABLES:
        if isinstance(doc.get(k), dict):
            doc[k] = {_int(kk, kk): v for kk, v in doc[k].items()}
    # 1b) effect_group 的键也要还原成 int —— 它的值是 list[行]，
    #     所以不能进 _INT_KEY_TABLES（那里按 bool 判断，值为空 list 时会被跳过）。
    if isinstance(doc.get("effect_group"), dict):
        doc["effect_group"] = {_int(kk, kk): v for kk, v in doc["effect_group"].items()}
    # 2) 双键表：'1,1' -> (1, 1)
    if isinstance(doc.get("star_quality"), dict):
        out = {}
        for k, v in doc["star_quality"].items():
            a, _, b = str(k).partition(",")
            out[(_int(a), _int(b))] = v
        doc["star_quality"] = out
    # 3) pair 列还原成 tuple。单行表的值是 dict；effect_group 的值是 list[dict]。
    for k, cols in _PAIR_COLS.items():
        for v in (doc.get(k) or {}).values():
            if isinstance(v, list):           # effect_group 的同组多行
                for rec in v:
                    _fix_pairs(rec, cols)
            elif isinstance(v, dict):
                _fix_pairs(v, cols)
    return doc


def _load_cached_path(path):
    """仅供自检：把缓存文件读成内存形态，不污染全局 _CFG。"""
    return _load_cached(path)


def cfg(force=False):
    """加载/构建配置。首次调用会抽表（约 1~2s），之后走 equip_cfg.json。"""
    return build_cfg(force)


# ================================================================
# 五、访问器
# ================================================================
def equip_base(item_id):
    """EquipBase 单行（装备本体）；不存在返回 None。

    解析后的列：m_MainStateWeighted / m_FixedViceStateWeighted /
    m_ViceStateWeighted / m_AdvanceCost 都是 [(attrId, 权重)]，
    另带派生键 `quality`（来自 Item.m_Quality，见 _derived）。
    """
    return cfg()["equip_base"].get(_int(item_id, -1))


def equip_base_all():
    """全部装备（list[dict]，按 itemId 升序）。"""
    d = cfg()["equip_base"]
    return [d[k] for k in sorted(d)]


def star_quality(star, quality):
    """EquipStarQuality 单行 —— **双键** (m_EquipStar, m_EquipQuality)。

    坑③：10 星→quality 6、11 星→quality 8，与 1..9 星的 star==quality 不一致；
    精确双键查，查不到返回 None（不猜）。
    """
    return cfg()["star_quality"].get((_int(star, -1), _int(quality, -1)))


def star_quality_by_star(star):
    """只给星级的宽松查。该星**唯一命中**才返回，多命中/零命中返回 None。

    实测 13 个星值每个都只有 1 行，所以这里目前总能命中；留歧义判断是为了
    客户端哪天给同星配多品质档时**不会静默取第一条**。
    """
    s = _int(star, -1)
    hits = [v for (st, _q), v in cfg()["star_quality"].items() if st == s]
    return hits[0] if len(hits) == 1 else None


def star_vice_weight(weight_id):
    """EquipStarViceWeight 单行。

    m_StarWeighted / m_ViceStateNumWeighted / m_ForceFixedViceAttrList /
    m_ViceAttrAllocation 已解成 [(id, weight)]。
    注意 m_ForceFixedMasterAttr 是**单个 attrId**（0=不固定），不是权重对。
    """
    return cfg()["star_vice_weight"].get(_int(weight_id, -1))


def master_attr_pool(pool_id):
    """EquipMasterAttrPool 单行。

    `m_StarOneStateNum` … `m_StarThirteenStateNum` 是 13 列（**列 = 星级**），
    每列是 **17 个数**（**数组下标 = 强化等级**，见模块头坑④）。

        取值 = row["m_Star<星>StateNum"][强化等级 - 1]

    两个维度别搞反：列名选星，下标选等级。819 列全部单调非减，
    这就是"等级曲线"而不是"星级曲线"的直接证据。
    """
    return cfg()["master_attr_pool"].get(_int(pool_id, -1))


def vice_attr_pool(pool_id):
    """EquipViceAttrPool 单行。

    base 侧 `m_StarXxxBaseState` 是 list[int]（长度 = m_BaseStateMinNum，实测恒 2）；
    levelup 侧 `m_StarXxxLevelupState` 是 list[list[int]]，**组数按池不同**
    （4 组 611 格 / 10 组 286 格），每组 = 一个强化等级分段（见模块头坑⑤）。
    """
    return cfg()["vice_attr_pool"].get(_int(pool_id, -1))


def intensify_exp_new(level):
    """EquipIntensifyExpNew（现行强化表，0..16 级，13 档品质的并行数组）。"""
    return cfg()["intensify_exp_new"].get(_int(level, -1))


def intensify_exp(level):
    """EquipIntensifyExp（**老**表，1..16 级，6 档品质）。

    现行逻辑应当用 intensify_exp_new；老表保留是因为有些老存档的强化经验
    是按 6 档算的，回溯校验要它。
    """
    return cfg()["intensify_exp"].get(_int(level, -1))


def recast_rule(rule_id):
    """EquipRecastRule 单行（这版只有 1 条）。"""
    return cfg()["recast_rule"].get(_int(rule_id, -1))


def identify_rule(rule_id):
    """EquipIdentify 单行。主键列名是 `m_RuleId`（不是 m_ID）。"""
    return cfg()["identify_rule"].get(_int(rule_id, -1))


def effect_group(group_id):
    """EquipEffectGroup → 该 group 的**全部行**（按 m_index 升序的 list[dict]）。

    707 行 / 91 组：多数组只 1 行（66 组），大的组有 30~39 行（套装效果随
    强化等级逐档解锁）。所以这个访问器必然返回 list，不能返回单行。
    """
    return cfg()["effect_group"].get(_int(group_id, -1), [])


def suit(suit_id):
    """EquipSuit 单行（m_SuitEffect 已解成 [(attrId, value)]）。"""
    return cfg()["suit"].get(_int(suit_id, -1))


def suit_all():
    """全部套装（含 m_Suitid=0 那条"无套装"占位行）。"""
    d = cfg()["suit"]
    return [d[k] for k in sorted(d)]


def equip_combat(combat_id):
    """EquipCombat 单行；m_AttributeCombat 已是 [(attrId, value)]。"""
    return cfg()["equip_combat"].get(_int(combat_id, -1))


def recommend(hero_id):
    """EquipRecommend 单行；m_LeftSuit / m_RightSuit 是 [(suitId, weight)]。"""
    return cfg()["recommend"].get(_int(hero_id, -1))


def thumb_system(thumb_id):
    """EquipThumbSystem 单行；m_Suit / m_MasterAttr / m_ViceAttr 是 list[int]。"""
    return cfg()["thumb_system"].get(_int(thumb_id, -1))


def gallery_equip(prof_id):
    """GalleryEquip 单行（主键 m_ProfessionId；m_AttrId 是 [(attrId, value)]）。"""
    return cfg()["gallery_equip"].get(_int(prof_id, -1))


def attribute(attr_id):
    """Attribute 单行。

    ⚠ 本表**没有名字列**（m_mDesc 等本地化列不落盘），要中文名用 attribute_name()。
    """
    return cfg()["attribute"].get(_int(attr_id, -1))


def attribute_name(attr_id):
    """属性中文名。来源：两个属性池的 StateTypeName（Attribute 表里没有名字）。"""
    a = _int(attr_id, -1)
    return cfg()["meta"]["attr_names"].get(str(a)) or ("attr%d" % a)


def attribute_all():
    """全部 72 条属性定义（m_ID 升序）。"""
    d = cfg()["attribute"]
    return [d[k] for k in sorted(d)]


def item_quality(quality):
    """ItemQuality 单行（品质配色/底板资源名）。"""
    return cfg()["item_quality"].get(_int(quality, -1))


def equips_by_type(equip_type):
    """按部位筛 EquipBase → itemId 列表（升序）。

    返回 id 而不是整行：1913 行全展开太占内存，调用方要详情再 equip_base(id)。
    """
    return list(cfg()["by_type"].get(_int(equip_type, -1), []))


def equips_by_suit(suit_id):
    """按套装筛 EquipBase → itemId 列表（升序）。"""
    return list(cfg()["by_suit"].get(_int(suit_id, -1), []))


def equip_types():
    """全部部位值（m_EquipType 的 distinct 集合，升序）。"""
    return sorted(cfg()["by_type"])


def quality_of_item(item_id):
    """Item.m_Quality。装备、道具、货币通用；查不到返回 None。"""
    return cfg()["item_quality_all"].get(_int(item_id, -1))


def item_type_of(item_id):
    """Item.m_ItemType（7 = 装备）。查不到返回 None。"""
    return cfg()["item_type_all"].get(_int(item_id, -1))


def is_equip(item_id):
    """这个 itemId 是不是装备（Item.m_ItemType == 7）。"""
    return cfg()["item_type_all"].get(_int(item_id, -1)) == ITEM_TYPE_EQUIP


# ================================================================
# 六、自检
# ================================================================
def _selftest():
    fails = []
    star_cols_master_names = ["m_StarOneStateNum", "m_StarTwoStateNum",
                              "m_StarThreeStateNum", "m_StarFourStateNum",
                              "m_StarFiveStateNum", "m_StarSixStateNum",
                              "m_StarSevenStateNum", "m_StarEightStateNum",
                              "m_StarNineStateNum", "m_StarTenStateNum",
                              "m_StarElevenStateNum", "m_StarTwelveStateNum",
                              "m_StarThirteenStateNum"]

    def ck(name, got, want):
        ok = got == want
        if not ok:
            fails.append("%s: got %r want %r" % (name, got, want))
        print("  %s %-46s %r" % ("✓" if ok else "✗", name, got))

    def ck_true(name, cond, extra=""):
        if not cond:
            fails.append("%s%s" % (name, (" " + extra) if extra else ""))
        print("  %s %-46s %s" % ("✓" if cond else "✗", name,
                                 "ok" if cond else ("FAIL " + extra)))

    print("① 解析器往返（字符串列 → Python 结构）")
    ck('_pairs("1,100;2,100;")', _pairs("1,100;2,100;"), [(1, 100), (2, 100)])
    ck('_pairs 末尾无分号',
       _pairs("302,3000;304,3000;306,3000;308,3000"),
       [(302, 3000), (304, 3000), (306, 3000), (308, 3000)])
    ck('_pairs("")', _pairs(""), [])
    ck('_pairs 坏段丢弃', _pairs("1,100;bad;3,300;"), [(1, 100), (3, 300)])
    ck('_pairs 真数组入参', _pairs([[1, 6500], [2, 7403]]), [(1, 6500), (2, 7403)])
    ck('_ints("13;24;25;29;23;1")', _ints("13;24;25;29;23;1"), [13, 24, 25, 29, 23, 1])
    ck('_ints 真数组入参', _ints([60, 120]), [60, 120])
    ck('_groups("60,120;60,120;60,120;60,480;")',
       _groups("60,120;60,120;60,120;60,480;"),
       [[60, 120], [60, 120], [60, 120], [60, 480]])
    ck('_groups 组数（池1）= 4', len(_groups(vice_attr_pool(1)["m_StarOneLevelupState"])), 4)
    # 坑⑤：组数不恒定 —— 918 号池的 levelup 是 10 组
    ck("_groups 组数（池918）= 10（不假设 4）",
       len(vice_attr_pool(918)["m_StarOneLevelupState"]), 10)
    ck("meta 组数分布",
       cfg()["meta"]["vice_levelup_group_counts"], {"4": 611, "10": 286})

    print()
    print("② 逐表行数")
    C = cfg()
    for name in ("EquipBase", "EquipStarQuality", "EquipStarViceWeight",
                 "EquipMasterAttrPool", "EquipViceAttrPool", "EquipIntensifyExpNew",
                 "EquipIntensifyExp", "EquipRecastRule", "EquipIdentify",
                 "EquipEffectGroup", "EquipSuit", "EquipCombat", "EquipRecommend",
                 "EquipThumbSystem", "GalleryEquip", "Attribute", "ItemQuality"):
        ck("rows " + name, C["tables"].get(name), NROWS[name])
    ck("装备行数 equip_base", len(C["equip_base"]), NROWS["EquipBase"])
    ck("effect_group 组数", len(C["effect_group"]), 91)

    print()
    print("③ 抽样取值")
    ck("master_attr_pool(1).m_MainStateTypeid", master_attr_pool(1)["m_MainStateTypeid"], 7)
    ck("master_attr_pool(1).m_MainStateTypeName", master_attr_pool(1)["m_MainStateTypeName"], "生命")
    ck("master_attr_pool(1).m_StarOneStateNum[0]", master_attr_pool(1)["m_StarOneStateNum"][0], 80)
    ck("master_attr_pool(1) 星列长度（= 强化等级档数 17）",
       len(master_attr_pool(1)["m_StarOneStateNum"]), 17)
    # 坑④：星列内的第二维是**强化等级**，不是星级 —— 819 列全单调非减
    ck_true("master 星列全单调非减（第二维=等级，非星级）",
            all(all(v[i + 1] >= v[i] for i in range(len(v) - 1))
                for p in cfg()["master_attr_pool"].values()
                for c in star_cols_master_names for v in [p[c]]))
    ck("master_attr_pool(1).m_StarFiveStateNum 取 10 级（[9]）",
       master_attr_pool(1)["m_StarFiveStateNum"][9], 1360)
    ck("master_attr_pool(1).m_StarOneStateNum 取 5 级（[4]）",
       master_attr_pool(1)["m_StarOneStateNum"][4], 432)
    ck("master_attr_pool(2).m_MainStateTypeid", master_attr_pool(2)["m_MainStateTypeid"], 19)
    ck("vice_attr_pool(1).m_ViceStateTypeid", vice_attr_pool(1)["m_ViceStateTypeid"], 7)
    ck("vice_attr_pool(1).m_StarOneBaseState", vice_attr_pool(1)["m_StarOneBaseState"], [60, 120])
    ck("vice_attr_pool(1).m_StarOneLevelupState",
       vice_attr_pool(1)["m_StarOneLevelupState"],
       [[60, 120], [60, 120], [60, 120], [60, 480]])
    ck("vice_attr_pool(1).m_StarThirteenLevelupState[3]",
       vice_attr_pool(1)["m_StarThirteenLevelupState"][3], [308, 1536])
    ck("vice_attr_pool(13).m_ViceStateTypeid", vice_attr_pool(13)["m_ViceStateTypeid"], 33)

    ck("star_quality(1,1).m_StarPriceRatio", star_quality(1, 1)["m_StarPriceRatio"], 100)
    ck("star_quality(1,1).m_StarExpRatio", star_quality(1, 1)["m_StarExpRatio"], 100)
    ck("star_quality(6,6).m_StarPriceRatio", star_quality(6, 6)["m_StarPriceRatio"], 1400)
    ck("star_quality(13,13).m_StarPriceRatio", star_quality(13, 13)["m_StarPriceRatio"], 1400)
    ck("star_quality(1,1).m_ReforgeCost",
       star_quality(1, 1)["m_ReforgeCost"], [(10006, 1), (1, 250000)])
    # 坑③：10 星对应 quality 6，不是 10
    ck_true("star_quality(10,10) 落空（双键不等）", star_quality(10, 10) is None)
    ck("star_quality(10,6).m_StarPriceRatio", star_quality(10, 6)["m_StarPriceRatio"], 1400)
    ck("star_quality_by_star(10).m_EquipQuality",
       star_quality_by_star(10)["m_EquipQuality"], 6)

    ck("star_vice_weight(1).m_StarWeighted",
       star_vice_weight(1)["m_StarWeighted"], [(2, 900)])
    ck("star_vice_weight(1).m_ViceStateNumWeighted",
       star_vice_weight(1)["m_ViceStateNumWeighted"], [(2, 805), (3, 80), (4, 15)])
    ck("star_vice_weight(99999).m_ForceFixedViceAttrList",
       star_vice_weight(99999)["m_ForceFixedViceAttrList"],
       [(302, 3000), (304, 3000), (306, 3000), (308, 3000)])
    ck("star_vice_weight(90001).m_ForceFixedMasterAttr",
       star_vice_weight(90001)["m_ForceFixedMasterAttr"], 301)

    eb = equip_base(100101)
    ck("equip_base(100101).m_EquipType", eb["m_EquipType"], 0)
    ck("equip_base(100101).m_EquipSuitid", eb["m_EquipSuitid"], 100100)
    ck("equip_base(100101).m_MainStateWeighted", eb["m_MainStateWeighted"], [(103, 100)])
    ck("equip_base(100101).m_BasePrice", eb["m_BasePrice"], 400)
    ck("equip_base(100101).m_ConvertNewEquipId", eb["m_ConvertNewEquipId"], 710101)
    ck("equip_base(100101).quality（派生自 Item）", eb["quality"], 1)
    ck("equip_base(920001).quality", equip_base(920001)["quality"], 6)

    ck("intensify_exp_new(16).m_EquipLevelExp[2]",
       intensify_exp_new(16)["m_EquipLevelExp"][2], 12500)
    ck("intensify_exp_new(8).m_IntensifySuccessRate[0]",
       intensify_exp_new(8)["m_IntensifySuccessRate"][0], 6000)
    ck("intensify_exp(1).m_EquipLevelExp",
       intensify_exp(1)["m_EquipLevelExp"], [100, 150, 250, 400, 700, 1050])

    ck("recast_rule(1).m_NeedItem", recast_rule(1)["m_NeedItem"], [(10005, 1)])
    ck("recast_rule(1).m_EquipQuality", recast_rule(1)["m_EquipQuality"], [6, 10])
    ck("identify_rule(3701).m_DropEquipType",
       identify_rule(3701)["m_DropEquipType"], 3001316)
    ck("effect_group(1) 行数", len(effect_group(1)), 39)
    ck("effect_group(1)[0].m_SkillEffect",
       effect_group(1)[0]["m_SkillEffect"], [(102000011, 1), (102000012, 1)])
    ck("suit(100100).m_IncludedPosition", suit(100100)["m_IncludedPosition"], [0, 1, 2, 3, 4])
    ck("suit(100100).m_SuitEffect", suit(100100)["m_SuitEffect"], [(24, 1500), (13, 3000)])
    ck("suit(720300).m_SuitLevel", suit(720300)["m_SuitLevel"], 1)
    ck("suit_all() 行数", len(suit_all()), NROWS["EquipSuit"])
    ck("equip_combat(2001).m_AttributeCombat[0]",
       equip_combat(2001)["m_AttributeCombat"][0], (1, 6500))
    ck("recommend(2001).m_RightSuit[0]",
       recommend(2001)["m_RightSuit"][0], (722200, 125))
    ck("thumb_system(1).m_ViceAttr",
       thumb_system(1)["m_ViceAttr"], [13, 24, 25, 29, 23, 1])
    ck("thumb_system(1).m_ViceAttrNum", thumb_system(1)["m_ViceAttrNum"], 3)
    ck("gallery_equip(1).m_AttrId[0]", gallery_equip(1)["m_AttrId"][0], (13, 21700))
    ck("attribute(1).m_CombatCoef", attribute(1)["m_CombatCoef"], 65)
    ck("attribute_name(7)", attribute_name(7), "生命")
    ck("attribute_name(33)", attribute_name(33), "自然回怒")
    ck("attribute_name(999) 回落", attribute_name(999), "attr999")
    ck("attribute_all() 行数", len(attribute_all()), NROWS["Attribute"])
    ck("item_quality(1).m_QualityFlag",
       item_quality(1)["m_QualityFlag"], "common_tips_bg_rank1")
    ck("quality_of_item(100101)", quality_of_item(100101), 1)
    ck("quality_of_item(1)（金币）", quality_of_item(1), 3)
    ck("quality_of_item(99999999) 查不到", quality_of_item(99999999), None)

    print()
    print("④ 索引与统计")
    ck("equip_types()", equip_types(), [0, 1, 2, 3, 4])
    ck("by_type 计数和 = 总装备数",
       sum(len(equips_by_type(t)) for t in equip_types()), NROWS["EquipBase"])
    ck("equips_by_type(2) 件数", len(equips_by_type(2)), 649)
    ck("equips_by_suit(100100)", equips_by_suit(100100),
       [100101, 100102, 100103, 100104, 100105, 100106, 100107, 100108])
    ck("meta.max_star", cfg()["meta"]["max_star"], 13)
    ck("meta.max_intensify_level", cfg()["meta"]["max_intensify_level"], 16)
    ck("meta.quality_counts", cfg()["meta"]["quality_counts"], {"1": 1839, "6": 74})
    ck("所有装备都能在 Item 查到", sum(1 for r in equip_base_all()
                                       if r["quality"] == 0), 0)
    ck("装备的 Item.m_ItemType 全为 7",
       sum(1 for i in equip_types() for iid in equips_by_type(i)
           if item_type_of(iid) != ITEM_TYPE_EQUIP), 0)
    ck("is_equip(100101)", is_equip(100101), True)
    ck("is_equip(1)", is_equip(1), False)

    print()
    print("⑤ 冷/热路径一致（键类型）")
    # 踩过的坑：by_type/by_suit 曾只给磁盘形态写字符串键，内存态也是字符串，
    # 于是删掉 equip_cfg.json 的冷启动里 equips_by_suit(100100) 静默返回 []，
    # 而带缓存的路径（_load_cached 转回 int）是对的 —— 只在冷启动暴露。
    ck("by_type 的键是 int", sorted({type(k).__name__ for k in cfg()["by_type"]}), ["int"])
    ck("by_suit 的键是 int", sorted({type(k).__name__ for k in cfg()["by_suit"]}), ["int"])
    ck("star_quality 的键是 tuple",
       sorted({type(k).__name__ for k in cfg()["star_quality"]}), ["tuple"])
    ck("effect_group 的键是 int",
       sorted({type(k).__name__ for k in cfg()["effect_group"]}), ["int"])
    # 落盘→回读后必须仍是上面的形态
    round_trip = _load_cached_path(CFG_CACHE) if os.path.exists(CFG_CACHE) else None
    if round_trip is None:
        print("  - 跳过回读检查（无缓存文件）")
    else:
        ck("回读后 by_suit 键仍是 int",
           sorted({type(k).__name__ for k in round_trip["by_suit"]}), ["int"])
        ck("回读后 star_quality 键仍是 tuple",
           sorted({type(k).__name__ for k in round_trip["star_quality"]}), ["tuple"])
        ck("回读 equips 索引与内存一致",
           round_trip["by_suit"].get(100100) == cfg()["by_suit"].get(100100), True)

    print()
    if fails:
        print("✗ 失败 %d 项：" % len(fails))
        for f in fails:
            print("   -", f)
        raise SystemExit(1)
    print("ALL PASS")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        _selftest()
    else:
        c = build_cfg(force="--force" in sys.argv)
        print(json.dumps(c["meta"], ensure_ascii=False, indent=1))
