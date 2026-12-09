# -*- coding: utf-8 -*-
"""装备系统数值引擎（阶段481）。

=================================================================
【这是什么】
  装备的**数值真源**。所有「这件装备该有多少属性、强化一级要多少、升星怎么变、
  分解返什么」的公式都只在这一个文件里，handler 层只负责收发协议。

【为什么必须独立成层】
  阶段475 的做法是 `gamedata._equip_master_attr()` 现算 + `VICE_POOL` 硬编码，
  在「发几件装备」时够用，但一碰到下面四件事就崩：
    · 强化：iLevel 变了属性必须跟着变，旧实现把属性**冻结在存档里**（建号时算一次）
    · 升星：iStarLvl 变了，主属性池/副属性条数/数值档位全要重算
    · 重铸：副属性要能被单条替换，冻结式存档无法表达
    · 一致性：GM 改等级后属性与等级脱钩 → 客户端 Tip 面板与战斗数值不一致
  核心约定：
      **存档只存「身份 + 成长进度」（itemId/star/level/exp/viceIds/viceValues），
        属性永远由 (itemId, star, level, viceValues) 现算。**
  唯一例外是 `_frozen` 标记（GM 手填的自定义属性）。

=================================================================
【数值模型 —— 全部由客户端 Lua 字节码 + 配置表实证，不是猜的】

  证据来源（模块 198 = GameData/EquipData.lua）：
    · 主属性：常量序 `CData_EquipMasterAttrPool | GetValue_ByID | iAttrId | iId
               | m_MainStateTypeid | iValue` @+0x7D1F
      ⇒ vMasterAttrList 的 iAttrId = 池行.m_MainStateTypeid，值是池行数组里按等级取
    · 主属性**选哪个池**：常量序 `CData_EquipBase | GetAll | ... | m_EquipType
               | string | split | m_MainStateWeighted | ipairs
               | CData_EquipMasterAttrPool | GetValue_ByID` @+0x12656
      ⇒ **装备行 m_MainStateWeighted 的 key 就是 EquipMasterAttrPool 的 m_ID**
        （不是 Attribute id —— 早先按 Attribute id 理解会全错）
    · 副属性：常量序 `GetMaxLevelByStarLvl | ipairs | CData_EquipViceAttrPool
               | m_ViceStateTypeid` / `vViceAttrMilepostCnt` @+0x7D96
      ⇒ 副属性池 id 来自 m_ViceStateWeighted 的 key（同样是池 m_ID）
    · 副属性条数：`CData_EquipStarViceWeight | GetValue_Byid | m_StarWeighted
               | splitToNumber | m_ViceStateNumWeighted` @+0x707B
      ⇒ 条数由星级行的 m_ViceStateNumWeighted 加权抽
    · 品质：`GetQualityByStarLvl` ⇒ 品质是**星级派生**的，不是 Item 表独立字段
    · 等级上限：`GetMaxLevelByStarLvl` ⇒ 上限随星级变（不是恒定 16）

  所以：
    EquipBase[itemId].m_MainStateWeighted : [(poolId, weight)]   → 主属性池候选
    EquipBase[itemId].m_ViceStateWeighted : [(poolId, weight)]   → 副属性池候选
    EquipBase[itemId].m_FixedViceStateWeighted : [(poolId, w)]   → 固定副属性（优先）
    EquipStarViceWeight[star].m_ViceStateNumWeighted : [(count, weight)] → 条数
    EquipMasterAttrPool[poolId].m_Star<N>StateNum[level-1]       → 主属性值
    EquipViceAttrPool[poolId].m_Star<N>BaseState : [min,max]     → 副属性基础值区间
    EquipViceAttrPool[poolId].m_Star<N>LevelupState : [[min,max]×4] → 强化增量（每 4 级一档）

【属性 id】
  EquipMasterAttrPool / EquipViceAttrPool 的 m_MainStateTypeid / m_ViceStateTypeid
  就是 CData_Attribute 的 m_ID（1..72）。实测池 1..13 依次是：
    7=生命 19=生命% 1=攻击 13=攻击% 2=物理防御 14=物理防御% 5=魔法防御 17=魔法防御%
    24=暴击率 25=暴击伤害 29=攻击速度 23=怒气恢复效率 33=自然回怒

自检：python equip_sys.py
"""
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    import equip_cfg
except Exception:                                       # noqa: BLE001
    equip_cfg = None

try:
    import equip_rank
except Exception:                                       # noqa: BLE001
    equip_rank = None

# ---------------------------------------------------------------- 常量
STAR_MAX = 13           # EquipStarQuality 只有 13 行（star 1..13）
STAR_MIN = 1
# 强化等级：**0 基**，0..16（17 档）。
#   证据：proto #51 GetMasterAttrValue 里 `GETTABLE R4 := R6[R3]`（R3=_intensifyLvl 直作下标）
#         配 `LT if (R3 < R6.Length)`；#108 同样是 `arr[star-1]` 的 0 基取法。
LEVEL_MIN = 0
LEVEL_MAX = 16
# 里程碑：第 k 条副属性要 `k * 4 <= iLevel` 才生效（proto #110 `MUL R9 := R7 * 4`）。
# 4 对应 CommonConfig.EquipMilepost。
MILEPOST = 4
VICE_MAX = 4            # EquipRecastRule.m_ViceAttrNum = 4
VICE_MIN = 2
# 部位名（EquipType 实测 0..4）
TYPE_NAME = {0: "武器", 1: "护甲", 2: "头盔", 3: "鞋子", 4: "饰品"}
# 属性 id -> 中文名。
# ⚠️ 这份表**不是猜的**：`Attribute` 表只有 id 没有名字列（m_m* 本地化列不落盘），
#    真名来自 EquipMasterAttrPool.m_MainStateTypeName / EquipViceAttrPool.m_ViceStateTypeName
#    （attr_name() 优先取那里）。这里只是配置不可用时的兜底，
#    并且已按实测更正了几个容易搞错的：
#      攻速=29（不是 8）、暴击率=24（不是 9）、暴击伤害=25（不是 10）
#    8=攻击间隔(Millisecond)、9=气血、10/11=费用、12=范围 —— 这些不是装备词条。
ATTR_NAME = {
    1: "攻击", 2: "物理防御", 3: "物理减伤", 4: "穿透", 5: "魔法防御", 6: "魔法穿透",
    7: "生命", 8: "攻击间隔", 9: "气血", 10: "费用", 11: "费用", 12: "范围",
    13: "攻击%", 14: "物理防御%", 15: "魔法防御%", 16: "攻速%", 17: "魔法防御%",
    18: "暴伤%", 19: "生命%", 20: "穿透%", 21: "魔法穿透%", 22: "吸血",
    23: "怒气恢复效率", 24: "暴击率", 25: "暴击伤害", 26: "格挡", 27: "闪避",
    28: "反弹", 29: "攻击速度", 30: "受疗加成", 31: "能量回复", 32: "初始能量",
    33: "自然回怒",
}
# 装备词条实际只会用到这 13 个属性 —— 来自
# CommonConfig.EquipUIAllAttrShow = 7;19;1;13;2;14;17;24;25;29;27;23;33
EQUIP_ATTRS = [7, 19, 1, 13, 2, 14, 17, 24, 25, 29, 27, 23, 33]

_rng = random.Random()


# ---------------------------------------------------------------- 配置访问
def _cfg():
    return equip_cfg


def base(item_id):
    c = _cfg()
    if c is None:
        return None
    try:
        return c.equip_base(int(item_id))
    except Exception:                                   # noqa: BLE001
        return None


def equip_type_of(item_id):
    b = base(item_id)
    if not b:
        return None
    return int(b.get("m_EquipType") or 0)


def type_name(item_id):
    return TYPE_NAME.get(equip_type_of(item_id) or 0, "部位?")


def suit_of(item_id):
    b = base(item_id)
    if not b:
        return 0
    return int(b.get("m_EquipSuitid") or 0)


def quality_of(item_id):
    """装备品质。

    实测分布（阶段481，EquipBase 1913 行 × Item.m_Quality）：
        quality=1 → 1839 件（绝大多数）
        quality=6 →   74 件（id 段 920xxx..9206xx，高阶装备）
      **只有这两档**，不是 2/3/4/5 那套常见的六档。
    这直接影响强化/出售/分解的取值口径（EquipIntensifyExpNew 的 13 个值是按
    「品质档」索引的，装备实际只会落在第 1 档和第 6 档上）。
    """
    c = _cfg()
    if c is not None:
        try:
            q = c.quality_of_item(int(item_id))
            if q:
                return int(q)
        except Exception:                               # noqa: BLE001
            pass
    return 1


def attr_name(attr_id):
    """属性中文名。

    ⚠️ 唯一的真名来源是 EquipMasterAttrPool.m_MainStateTypeName /
       EquipViceAttrPool.m_ViceStateTypeName —— Attribute 表的 m_mDesc 是
       本地化列（m_m 前缀），muf 里整列不落盘，读出来一定是 None。
       所以顺序是：池表名 → 内置兜底表 → "属性N"。
    """
    c = _cfg()
    if c is not None:
        try:
            n = c.attribute_name(int(attr_id))
            if n:
                return n
        except Exception:                               # noqa: BLE001
            pass
    return ATTR_NAME.get(int(attr_id), "属性%d" % int(attr_id))


def is_percent(attr_id):
    """百分比属性。Attribute.m_type == 2 的是「千分比/百分比类」。"""
    c = _cfg()
    if c is not None:
        try:
            row = c.attribute(int(attr_id))
            if row and int(row.get("m_type") or 0) == 2:
                return True
            if row:
                return False
        except Exception:                               # noqa: BLE001
            pass
    return int(attr_id) in (13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 24, 28, 29, 30, 33)


def is_anti_attr(attr_id):
    """是不是「减法属性」（该 attr 的 m_AntiRelated > 0）。

    【proto #38 _ParseAttr 直证】
        L2164  GETTABLE R5 := R4["m_Related"]
        L2164  LE  if (R5 <= 0)
        L2164  GETTABLE R5 := R4["m_AntiRelated"]
        L2164  LE  if (R5 <= 0)
        ...（负面属性走 SubAttrs，正面走 AddAttrs）
    即某个属性 id 在 Attribute 表里 `m_AntiRelated > 0` 时，它的**实际值要取负**
    并归到对应的 m_AntiRelated 属性上。典型例子：某些"降低敌方防御"的词条。
    """
    c = _cfg()
    if c is not None:
        try:
            row = c.attribute(int(attr_id))
            if row:
                return int(row.get("m_AntiRelated") or 0) > 0
        except Exception:                               # noqa: BLE001
            pass
    return False


def anti_related_of(attr_id):
    """减法属性对应的目标属性 id（无则返回 0）。"""
    c = _cfg()
    if c is not None:
        try:
            row = c.attribute(int(attr_id))
            if row:
                return int(row.get("m_AntiRelated") or 0)
        except Exception:                               # noqa: BLE001
            pass
    return 0


def normalize_attrs(pairs):
    """把一组 (attrId, value) 按 _ParseAttr 的规则归一。

    · 正面属性（m_Related>0 或两项都 0）→ 原样累加
    · 减法属性（m_AntiRelated>0）→ **换成 m_AntiRelated 且取负**
    返回 [(attrId, value)]，同 id 已合并。
    """
    out = {}
    for aid, val in (pairs or []):
        aid, val = int(aid), int(val)
        tgt = anti_related_of(aid)
        if tgt:
            out[tgt] = out.get(tgt, 0) - val
        else:
            out[aid] = out.get(aid, 0) + val
    return sorted(out.items())


# ---------------------------------------------------------------- 权重解析
def _weights(pairs):
    """[(id,weight)] 归一成 [(id,weight)]，过滤 weight<=0。"""
    out = []
    for a, b in (pairs or []):
        try:
            k, w = int(a), int(b)
        except (TypeError, ValueError):
            continue
        if w > 0:
            out.append((k, w))
    return out


def _pick(pairs, rng=None):
    """[(key,weight)] 加权抽 key。"""
    if not pairs:
        return None
    r = rng or _rng
    total = sum(w for _k, w in pairs)
    if total <= 0:
        return pairs[0][0]
    x = r.randrange(total)
    acc = 0
    for k, w in pairs:
        acc += w
        if x < acc:
            return k
    return pairs[-1][0]


# ---------------------------------------------------------------- 主属性
def master_pool_choices(item_id):
    """这件装备可选的主属性池 [(poolId, weight)]。"""
    b = base(item_id)
    if not b:
        return []
    return _weights(b.get("m_MainStateWeighted"))


def master_pool_of(item_id, rng=None, forced=None):
    """决定主属性池 id。

    forced 给了就用（升星/重铸要保池不变时传原池）。
    否则从 EquipBase.m_MainStateWeighted 加权抽 —— 与原版一致（同一 id 的
    两件装备主属性可能不同，所以存档必须记住 poolId）。
    """
    if forced:
        return int(forced)
    ch = master_pool_choices(item_id)
    if not ch:
        return None
    return _pick(ch, rng)


def master_attr(item_id, star, level, pool_id=None, rng=None):
    """主属性 (attrId, poolId, value)。

    【【【 等级是 0 基 —— 这条由反汇编直证，别再改回 1 基 】】】
    证据 `_docs/equip/dis_198.txt` proto #51 = GetMasterAttrValue：
        L2802  LT     if (R3 < R6.Length)      ← R3 就是入参 _intensifyLvl
        L2803  GETTABLE R4 := R6[R3]           ← **直接拿等级当下标，没有 -1**
    客户端配置数组是 C# 数组（0 基 + 大写 .Length），所以：
        level=0 → arr[0]，level=16 → arr[16]（17 元素刚好用完）
    早期实现写 `arr[level-1]`（Lua table 1 基的直觉）会整体错位一档：
        6★ 满级应为 arr[16]=540，按 1 基算出来是 arr[15]=510。

    星级列名由 proto #51 的 if 链直证：star==13 → m_StarThirteenStateNum，
    star==1 → m_StarOneStateNum，中间逐级一一对应（无跳号）。
    """
    c = _cfg()
    pid = pool_id or master_pool_of(item_id, rng)
    if c is None or pid is None:
        return (1, pid or 0, 0)
    try:
        row = c.master_attr_pool(int(pid))
        if row:
            aid = int(row.get("m_MainStateTypeid") or 0)
            arr = row.get("m_Star%sStateNum" % _star_key(star))
            if isinstance(arr, list) and arr:
                # 0 基直取；越界时夹到边界，不抛
                idx = max(0, min(len(arr) - 1, int(level)))
                return (aid, int(pid), max(0, int(arr[idx])))
    except Exception:                                   # noqa: BLE001
        pass
    return (1, int(pid), 0)


def master_value(item_id, star, level, pool_id):
    a, _p, v = master_attr(item_id, star, level, pool_id)
    return v


_STAR_WORDS = ["One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight",
               "Nine", "Ten", "Eleven", "Twelve", "Thirteen"]


def _star_key(star):
    s = max(1, min(len(_STAR_WORDS), int(star)))
    return _STAR_WORDS[s - 1]


# ---------------------------------------------------------------- 副属性
def vice_pool_choices(item_id):
    """副属性池候选 [(poolId, weight)] —— **固定项在前，其余接在后面**。

    [阶段505] 旧实现是「有固定项就只返回固定项」（if fixed: return fixed），
    于是 102305 这类只固定 309/304 两个池的装备，无论几星都只能出 2 条词条
    （8★ 该有 4 条）。固定项的真实语义是**优先必出**，不是"穷尽"。
    现在把两组拼起来：固定项排前面，roll_vice 先取固定项占位，不够再从
    可变池补齐（去重仍由 roll_vice 负责）。
    """
    b = base(item_id)
    if not b:
        return []
    fixed = _weights(b.get("m_FixedViceStateWeighted"))
    var = _weights(b.get("m_ViceStateWeighted"))
    if not fixed:
        return var
    seen, out = set(), []
    for pid, w in fixed + var:
        if pid in seen:
            continue
        seen.add(pid)
        out.append((pid, w))
    return out


def vice_count(item_id, star, rng=None):
    """副属性**条数** —— 该星级应该有几条。

    ★ [阶段505] 这里原来是**完全错的**，也是用户报「词条都是统一两条」的根因：

      旧实现：
        sid = max(1, min(STAR_MAX, star))
        row = c.star_vice_weight(sid)          # ← 把 star 当 EquipStarViceWeight 的主键
        pairs = row["m_ViceStateNumWeighted"]  # ← "2,805;3,80;4,15"
        return _pick(pairs)                    # ← 在 2/3/4 之间加权抽

      两处都错：
        ① `EquipStarViceWeight` 的主键 `m_id` **不是星级**。它的 0..15 那批是
           "星级权重组"（m_StarWeighted 才是"这组能出几星"），
           1001..100007 那批是另一套用途完全不同的组。
           而 `_CreateEquip`（dis_198 proto #26）里读的是
           `EquipStarViceWeight:GetValue_Byid(starId)`，starId 来自
           **`m_StarWeighted` 加权抽出来的结果**，不是 iStarLvl 本身。
        ② 即便取对了行，条数是**按该星级能解锁的格数**直接定的，不是抽的：
           `_CreateEquip` 用 `floor(GetMaxLevelByStarLvl(star)/EquipMilepost)` 截断，
           也就是"强化上限 ÷ 4"那一档。

    ⇒ 真正的口径（dís_198 proto #19 L1564/176-186 + proto #110 里程碑）：
        条数 = min(该星级总条数, 1 + 强化等级 // 4)
       该星级总条数由官方图给定（见 equip_rank.vice_count_of_star）：
        3★ 1 条 / 4★ 2 条 / 5★ 3 条 / 6★ 4 条 / 7★ 3 条 / 8★ 4 条

    这里返回的是**总条数**（存档里该存几条），不是当前生效条数；
    「生效几条」由里程碑另算（vice_unlocked_count）。
    """
    if equip_rank is not None:
        try:
            return int(equip_rank.vice_count_of_star(star))
        except Exception:                               # noqa: BLE001
            pass
    s = max(1, min(STAR_MAX, int(star)))
    if s < 3:
        return 0
    return min(VICE_MAX, 1 + max(0, int(s) - 3)) if s <= 6 else VICE_MAX


def vice_attr_of(pool_id):
    """副属性池 -> (attrId, poolRow)。"""
    c = _cfg()
    if c is None:
        return (int(pool_id), None)
    try:
        row = c.vice_attr_pool(int(pool_id))
        if row:
            return (int(row.get("m_ViceStateTypeid") or pool_id), row)
    except Exception:                                   # noqa: BLE001
        pass
    return (int(pool_id), None)


def _range_of(v):
    """[min,max] / 'a,b' / 标量 -> (lo,hi)。"""
    if isinstance(v, (list, tuple)):
        if len(v) >= 2:
            return (int(v[0]), int(v[1]))
        if len(v) == 1:
            return (int(v[0]), int(v[0]))
    if isinstance(v, str):
        toks = v.replace(";", " ").replace(",", " ").split()
        nums = []
        for t in toks:
            try:
                nums.append(int(float(t)))
            except ValueError:
                continue
        if len(nums) >= 2:
            return (nums[0], nums[1])
        if len(nums) == 1:
            return (nums[0], nums[0])
    return (0, 0)


def vice_value(item_id, star, level, pool_id, rng=None, deterministic=True):
    """滚出单条副属性的固定值。

    客户端 ``_CalcEquipViceAttr`` 直接使用服务端下发的 ``iValue``，强化等级
    只决定第几条词条生效，不会再计算或累加词条数值。配置中的
    ``m_MilepostWeighted`` 与 ``m_Star<N>LevelupState`` 区间一一对应：先按
    权重选一个区间，再在该区间内随机一次。结果由存档持久化，之后强化和重登
    都不能重算。

    新版池301..314的区间是增量，另加该星级BaseState，并按MinNum步长取值。
    档位权重不变；旧版池及占位池保持原实现，不声称已验证官服服务端概率。
    ``level`` 保留在签名中以兼容现有调用方，但不参与取值。
    """
    sid = max(1, min(STAR_MAX, int(star)))
    _aid, row = vice_attr_of(pool_id)
    if row is None:
        return 1
    tiers = row.get("m_Star%sLevelupState" % _star_key(sid)) or []
    if deterministic:
        r = random.Random((int(item_id) * 2654435761
                           + int(pool_id) * 40503 + sid * 97) & 0xFFFFFFFF)
    else:
        r = rng or _rng
    if tiers:
        weights = [max(0, int(x or 0)) for x in (row.get("m_MilepostWeighted") or [])]
        if len(weights) < len(tiers):
            weights.extend([1] * (len(tiers) - len(weights)))
        weights = weights[:len(tiers)]
        total = sum(weights)
        if total > 0:
            needle = r.randrange(total)
            idx = 0
            for i, weight in enumerate(weights):
                needle -= weight
                if needle < 0:
                    idx = i
                    break
        else:
            idx = r.randrange(len(tiers))
        lo, hi = _range_of(tiers[idx])
    else:
        lo, hi = _range_of(row.get("m_Star%sBaseState" % _star_key(sid)))
    if hi < lo:
        lo, hi = hi, lo
    if 301 <= int(pool_id) <= 314 and sid >= 3:
        # Modern pools store a base plus one weighted increment, not a total.
        base_lo, base_hi = _range_of(row.get("m_Star%sBaseState" % _star_key(sid)))
        base_lo, base_hi = sorted((base_lo, base_hi))
        base_step = max(1, int(row.get("m_BaseStateMinNum") or 1))
        step = max(1, int(row.get("m_LevelupStateMinNum") or 1))
        base_value = base_lo + base_step * r.randrange((base_hi - base_lo) // base_step + 1) if base_hi > base_lo else base_lo
        increment = lo + step * r.randrange((hi - lo) // step + 1) if hi > lo else lo
        return max(1, base_value + increment)
    return max(1, int(r.randint(lo, hi) if hi > lo else lo))


def vice_show_max(pool_id, star):
    """客户端属性条上限；用于识别旧版累加公式产生的坏值。"""
    sid = max(1, min(STAR_MAX, int(star)))
    _aid, row = vice_attr_of(pool_id)
    if row is None:
        return 0
    values = row.get("m_ShowMaxState") or []
    if sid <= len(values):
        return max(0, int(values[sid - 1] or 0))
    return 0


def vice_unlocked_count(equip_or_level, total=None, star=None):
    """当前强化等级下**真正生效**的副属性条数。

    【里程碑机制 —— proto #110 _CalcEquipViceAttr 直证】
        L5215  ipairs(R1)             ← R7 是 **ipairs 下标，1 基**
        L5216  MUL R9 := R7 * 4
        L5216  LE  if (R9 <= R3)      ← R3 = intensifyLvl
    即第 k 条（k 从 **1** 起）要 `level >= 4k`：
        第 1 条要 4 级、第 2 条要 8 级、第 3 条要 12 级、第 4 条要 16 级
    ⇒ **0 级时一条都不生效**。

    ★ [阶段505] 旧实现写的是 `if i * 4 <= lv`（i 从 **0** 起），
    等于「第 1 条 0 级就生效」—— 每条都比原版**早 4 级**白送。
    这是"词条看起来对不上"的第二个来源（第一个是条数恒 2）。

    再被该星级的**固有词条数**封顶（3★ 只有 1 条，拉到 4 级也只有 1 条）。
    星级优先从 equip 里读；拿不到（只给了 level）就按 total 封顶。
    """
    if isinstance(equip_or_level, dict):
        lv = int(equip_or_level.get("iLevel") or 0)
        lst = equip_or_level.get("vViceAttrList") or []
        tot = len(lst) or (total or VICE_MAX)
        st = star if star is not None else int(equip_or_level.get("iStarLvl") or 0)
    else:
        lv = int(equip_or_level or 0)
        tot = int(total or VICE_MAX)
        st = star

    if equip_rank is not None:
        try:
            if st:
                # 有星级就同时受「该星固有数」约束
                return min(tot, equip_rank.vice_cap_by_level(st, lv))
            return min(tot, lv // max(1, MILEPOST))
        except Exception:                               # noqa: BLE001
            pass
    return min(tot, lv // max(1, MILEPOST))


def vice_active(equip):
    """返回当前等级下**生效**的那些副属性（前 N 条）。

    客户端只把前 N 条算进属性（见 vice_unlocked_count 的里程碑规则），
    所以服务端下发/计算总属性时也必须截断，否则 Tip 与战斗数值对不上。
    """
    lst = equip.get("vViceAttrList") or []
    n = vice_unlocked_count(equip, len(lst))
    return lst[:n]


def roll_vice(item_id, star, level, count=None, rng=None, deterministic=False,
              salt=0):
    """滚一整套副属性，返回 [(poolId, attrId, value)]。

    去重：同一 attrId 不重复（客户端 Tip 里不会出现两条同名属性）。

    ⚠️ deterministic=True 时**不消耗 rng**（内部用固定种子），否则同一件装备
       连调两次会因为 rng 状态推进而得到不同结果 —— 客户端 Tip 会闪。
    `salt` 只影响确定性种子：调用方要"再抽一次不同的"时传不同的 salt
      （升星补词条用，见 advance 的注释），不改 salt 就永远得到同一结果。
    """
    if deterministic and rng is None:
        # 用 (itemId,star,level,salt) 做种子的私有 rng，绝不污染外部 rng
        r = random.Random(int(item_id) * 7919 + int(star) * 131
                          + int(level) * 17 + int(salt or 0) * 104729)
        pick_rng = r
        val_rng = None
    else:
        r = rng
        pick_rng = r
        val_rng = r
    n = vice_count(item_id, star, pick_rng) if count is None else int(count)
    # [阶段505] 下限不再是 VICE_MIN(2)：3★ 稀有只有 **1** 条，
    #   1/2★ 材料档是 0 条。旧代码 `max(VICE_MIN, n)` 把所有档位抬到至少 2 条，
    #   这正是"不管什么装备都是统一两条词条"的直接原因。
    if n <= 0:
        return []
    n = min(VICE_MAX, n)
    ch = vice_pool_choices(item_id)
    if not ch:
        return []
    # ⚠️ 再用**可用属性池数量**封顶：900003/900004 这类装备 m_ViceStateWeighted 是空的，
    #    只有 2 个固定池 ⇒ 物理上只能出 2 条。硬凑 4 条只会造出重复属性的错数据。
    n = min(n, len(ch))

    picked, used = [], set()
    guard = 0
    # 固定副属性（m_FixedViceStateWeighted）= **优先出这几条**，不是"只有这几条"。
    #   [阶段505] 旧实现 `if len(picked) >= n: return` 写在固定循环里，
    #   于是 102305 这种只固定 2 个池的装备永远只有 2 条词条 ——
    #   哪怕它是 8★ 上古神话（该有 4 条）。固定项应当先占位，剩下的再从
    #   m_ViceStateWeighted 补齐。
    b = base(item_id) or {}
    fixed = _weights(b.get("m_FixedViceStateWeighted"))
    for pid, _w in fixed:
        if len(picked) >= n:
            break
        aid, _row = vice_attr_of(pid)
        if aid in used:
            continue
        used.add(aid)
        picked.append((int(pid), aid,
                       vice_value(item_id, star, level, pid, val_rng,
                                  deterministic=deterministic)))
    while len(picked) < n and guard < 200:
        guard += 1
        pid = _pick(ch, pick_rng)
        if pid is None:
            break
        aid, _row = vice_attr_of(pid)
        if aid in used:
            # 池子用尽就提前收工（不让客户端看到重复属性）
            if len(used) >= len(ch):
                break
            continue
        used.add(aid)
        picked.append((int(pid), aid,
                       vice_value(item_id, star, level, pid, val_rng,
                                  deterministic=deterministic)))
    return picked


def vice_count_real(item_id, star):
    """该装备**实际**能出几条词条 = min(星级固有数, 可用属性池数量)。

    `vice_count` 给的是"这个星级应该几条"（官方图口径）；
    但个别装备的候选池不够（900003/900004 只有 2 个固定池、可变池为空），
    这时物理上出不了更多。**存档条数与下发条数都应该用这个**。
    """
    return min(int(vice_count(item_id, star)),
               len(vice_pool_choices(item_id)) or 0)


# ---------------------------------------------------------------- 汇总
def attrs_of(item_id, star, level, vice=None, master_pool=None, extra_master=0,
             apply_milepost=True):
    """一件装备的完整属性视图。

    vice 给 None 时按确定性 roll。
    apply_milepost=True（默认）时按里程碑规则**只计入已解锁的副属性**
      （第 k 条要强化到 4k 级才生效，见 vice_unlocked_count）。

    返回 {"master": [(attrId,value)], "vice": [(attrId,value)],
          "all": [...], "masterPool": pid, "viceActive": n, "viceTotal": m}
    """
    aid, pid, val = master_attr(item_id, star, level, master_pool)
    master = [(aid, val + int(extra_master or 0))]
    if vice is None:
        vices = [(a, v) for _p, a, v in roll_vice(item_id, star, level,
                                                 deterministic=True)]
    else:
        vices = [(int(a), int(v)) for a, v in vice]
    total_v = len(vices)
    if apply_milepost:
        # [阶段505] 必须把 star 传进去：生效条数同时受「该星固有词条数」封顶，
        #   只按 level 算会让 3★ 装备在 16 级时生效 4 条，而它一共只有 1 条。
        n = vice_unlocked_count(int(level), total_v, star=int(star or 0))
        active = vices[:n]
    else:
        active = vices
    allp = list(master)
    for a, v in active:
        for i, (ea, ev) in enumerate(allp):
            if ea == a:
                allp[i] = (ea, ev + v)
                break
        else:
            allp.append((a, v))
    # 减法属性归一（proto #38 _ParseAttr）：m_AntiRelated>0 的换成目标 id 并取负
    allp = normalize_attrs(allp)
    return {"master": master, "vice": active, "all": allp, "masterPool": pid,
            "viceActive": len(active), "viceTotal": total_v}


# ---------------------------------------------------------------- 线上格式（关键）
# 【为什么必须有这两个函数】
#   客户端 proto#27（CreateLocalEquipData 的反向，即 _CreateEquip 的读取侧）常量序是：
#       CData_EquipMasterAttrPool | GetValue_ByID | iAttrId | iId | m_MainStateTypeid | iValue
#       CData_EquipViceAttrPool   | GetValue_ByID | iAttrId | iId | m_ViceStateTypeid | iValue
#   ⇒ 线上的 `iAttrId` 是**池 id**（EquipMasterAttrPool.m_ID / EquipViceAttrPool.m_ID），
#     客户端拿它 GetValue_ByID 查池，再从池行取 m_MainStateTypeid 得到真正的属性 id。
#
#   早期实现把 Attribute id（1..72）当 iAttrId 发出去：
#     · 主属性：池 103 的 m_MainStateTypeid=1（攻击）→ 发 1 → 客户端查池 1（生命池）
#       → 显示成「生命 15」而不是「攻击 15」，且池 1 的 17 元素数组恰好也能取到值，
#       **不报错、不崩溃、只是数值与名字全错** —— 这类 bug 最难发现。
#     · 副属性：发 9 → 客户端查副属性池 9（暴击率）→ 把物理防御的词条显示成暴击率。
#   所以「线上用池 id、内部用 Attribute id」这条界线必须显式分开，不能混用。

def wire_master(equip):
    """主属性 -> [(poolId, value)]，用于 CmdEquipData.vMasterAttrList。"""
    pid = int(equip.get("iMasterPoolId") or 0)
    ma = equip.get("vMasterAttrList") or []
    if not pid:
        # 没有池 id（老档）时按 itemId 现抽一个，保证线上一定有合法池
        pid = int(master_pool_of(equip.get("iItemId", 0)) or 0)
    out = []
    for a in ma:
        val = int(a.get("iValue") or 0)
        # refresh() caches the total; native _CalcEquipMasterAttr adds the gem
        # bonus separately, so only the base value belongs on the wire.
        if not equip.get('_frozen'):
            val -= int(equip.get('iExtraMasterAttrValue') or 0)
        if pid:
            out.append((pid, val))
        else:
            out.append((int(a.get("iAttrId") or 0), val))
    return out


def wire_vice(equip):
    """副属性 -> [(poolId, value)]，用于 CmdEquipData.vViceAttrList。

    存档里每条都带 iPoolId（建档/重铸时写入）。没有 iPoolId 的老档：
    用 attrId 反查一个对应的池（同属性优先），查不到就退回 attrId 本身。
    """
    lst = equip.get("vViceAttrList") or []
    out = []
    for v in lst:
        pid = int(v.get("iPoolId") or 0)
        aid = int(v.get("iAttrId") or 0)
        val = int(v.get("iValue") or 0)
        if not pid:
            pid = pool_id_for_attr(aid)
        out.append((pid or aid, val))
    return out


_ATTR2POOL = None


def pool_id_for_attr(attr_id):
    """给一个 Attribute id 找对应的副属性池 id（同属性优先）。"""
    global _ATTR2POOL
    if _ATTR2POOL is None:
        m = {}
        c = _cfg()
        if c is not None:
            for pid in range(1, 300):
                try:
                    row = c.vice_attr_pool(pid)
                except Exception:                       # noqa: BLE001
                    row = None
                if not row:
                    continue
                aid = int(row.get("m_ViceStateTypeid") or 0)
                if aid and aid not in m:
                    m[aid] = pid
        _ATTR2POOL = m
    return int(_ATTR2POOL.get(int(attr_id), 0))


def vice_attr_from_pool(pool_id):
    """池 id -> Attribute id（客户端做的同一步反查）。"""
    return vice_attr_of(pool_id)[0]


def score_of_pairs(pairs):
    """[(attrId, value)] -> 评分 = Σ value × Attribute.m_CombatCoef / 100。

    与 score_of 共用同一张系数表，只是数据源换成调用方给的那组属性
    （存档里的缓存值，含 GM 手填）。GM 面板的属性分解也走这里。
    """
    c = _cfg()
    total = 0.0
    for aid, val in normalize_attrs([(int(a), int(v)) for a, v in pairs]):
        coef = 100
        if c is not None:
            try:
                row = c.attribute(aid)
                if row:
                    coef = int(row.get("m_CombatCoef") or 100) or 100
            except Exception:                           # noqa: BLE001
                coef = 100
        total += val * coef / 100.0
    return int(round(total))


def score_of(item_id, star, level, vice=None, master_pool=None):
    """装备评分 = Σ value × Attribute.m_CombatCoef / 100。"""
    return score_of_pairs(
        attrs_of(item_id, star, level, vice, master_pool=master_pool)["all"])


# ---------------------------------------------------------------- 强化
def intensify_exp_need(level, star=1):
    """从 level 升到 level+1 需要的经验。

    【行 = level，列 = star-1 —— proto #108 直证】
        L5140 GetValue_ByEquipLevel(i)      i 从 1..GetCount() → 行是 level
        L5137 SUB R3 := R1 - 1              R1 = _starLvl
        L5142 LT if (R3 < arr.Length)
        L5143 GETTABLE R10 := arr[R3]       ← **列下标 = star - 1**
    所以：exp_need(level=1, star=3) = IntensifyExpNew[1].m_EquipLevelExp[2] = 125。

    ⚠️ 早期实现把第二个参数当「品质」来索引，语义是错的 ——
       装备只有品质 1/6 两档时恰好都能跑通，看起来「没坏」，
       但 star=10..13 时会取到 arr[9..12]，与原版的 arr[star-1] 完全不是一回事。
    """
    lv = max(0, min(LEVEL_MAX, int(level)))
    c = _cfg()
    if c is not None:
        try:
            row = c.intensify_exp_new(lv)
            if row:
                arr = row.get("m_EquipLevelExp")
                if isinstance(arr, list) and arr:
                    ci = max(0, min(len(arr) - 1, int(star) - 1))
                    return int(arr[ci])
        except Exception:                               # noqa: BLE001
            pass
    return int(120 * (1.45 ** max(0, lv - 1))) + 40


def intensify_cost_gold(level, star=1, exp_delta=None):
    """强化金币。

    【客户端口径：1 经验 = 1 金币 —— proto 里 GetGoldCostPerExp 硬编码 return 1】
    所以金币 = 本次实际消耗的经验量（exp_delta）。没给 exp_delta 时按
    「一级所需经验」估算，仅用于 GM 面板的参考值显示。
    `CommonConfig.EquipExpCostGold = 8` 那条路径客户端根本没走。
    """
    if exp_delta is not None:
        return max(0, int(exp_delta))
    return max(0, int(intensify_exp_need(level, star)))


def intensify_rate(level, star=1):
    """强化成功率（万分比，10000 = 100%）。

    成功率由服务端判定；客户端根据应答前后的等级是否变化播放成功/失败表现。
    配置行使用当前等级（从 level 升到 level+1），列使用 star-1。
    """
    lv = max(0, min(LEVEL_MAX, int(level)))
    c = _cfg()
    if c is not None:
        try:
            row = c.intensify_exp_new(lv)
            if row:
                arr = row.get("m_IntensifySuccessRate")
                if isinstance(arr, list) and arr:
                    ci = max(0, min(len(arr) - 1, int(star) - 1))
                    v = int(arr[ci])
                    if v > 0:
                        return v
        except Exception:                               # noqa: BLE001
            pass
    return 10000


def intensify_guarantee(level, star=1):
    """保底尝试次数（0 = 无保底；N 表示第 N 次尝试必定成功）。"""
    lv = max(0, min(LEVEL_MAX, int(level)))
    c = _cfg()
    if c is not None:
        try:
            row = c.intensify_exp_new(lv)
            if row:
                arr = row.get("m_IntensifyGuaranteeNum")
                if isinstance(arr, list) and arr:
                    ci = max(0, min(len(arr) - 1, int(star) - 1))
                    return int(arr[ci])
        except Exception:                               # noqa: BLE001
            pass
    return 0


def attempt_intensify(equip, rng=None):
    """按官方成功率尝试把装备提升一级，并在装备上持久化本级失败次数。

    返回 ``{"success", "level", "rate", "guarantee", "failures"}``。
    金币扣除由 handler 在调用前完成；失败不改等级，也不吞已有强化经验。
    """
    lv = int(equip.get("iLevel") or 0)
    star = int(equip.get("iStarLvl") or 1)
    cap = max_level_of(star)
    if lv >= cap:
        return {"success": False, "level": lv, "rate": 0,
                "guarantee": 0, "failures": 0, "maxed": True}

    fail_level = int(equip.get("_intensify_fail_level", -1))
    failures = int(equip.get("_intensify_failures", 0) or 0)
    if fail_level != lv:
        failures = 0

    rate = max(0, min(10000, int(intensify_rate(lv, star))))
    guarantee = max(0, int(intensify_guarantee(lv, star)))
    forced = guarantee > 0 and failures + 1 >= guarantee
    roller = rng or _rng
    success = forced or rate >= 10000 or (rate > 0 and roller.randrange(10000) < rate)

    if success:
        equip["iLevel"] = lv + 1
        equip["iIntensifyExp"] = 0
        equip.pop("_intensify_fail_level", None)
        equip.pop("_intensify_failures", None)
        return {"success": True, "level": lv + 1, "rate": rate,
                "guarantee": guarantee, "failures": 0, "maxed": lv + 1 >= cap}

    failures += 1
    equip["_intensify_fail_level"] = lv
    equip["_intensify_failures"] = failures
    return {"success": False, "level": lv, "rate": rate,
            "guarantee": guarantee, "failures": failures, "maxed": False}


def intensify(equip, exp_add, star=None, allow_levelup=True):
    """喂经验。就地改 equip，返回 {"levelup","level","exp","maxed"}。

    等级是 **0 基**（0..16），与客户端 C# 数组下标一致。
    `star` 缺省取 equip 自己的 iStarLvl（经验表的列 = star-1）。

    [阶段504] 上界从 LEVEL_MAX(16) 改成 `max_level_of(star)`：
    客户端 GetMaxLevelByStarLvl 把强化卡在星级上限上（3★ 只能到 4 级）。
    旧实现让 3★ 装备也能吃到 16 级，客户端 Tip 会显示「超过上限的等级」，
    而且 `vEquipQualityLevelLimit` 这条配置整个被无视。
    """
    lv = int(equip.get("iLevel") or 0)
    exp = int(equip.get("iIntensifyExp") or 0) + max(0, int(exp_add))
    st = star if star is not None else int(equip.get("iStarLvl") or 1)
    cap = max_level_of(st)
    up = 0
    while allow_levelup and lv < cap:
        need = intensify_exp_need(lv, st)
        if need <= 0:
            need = 1
        if exp < need:
            break
        exp -= need
        lv += 1
        up += 1
    if lv >= cap:
        lv = cap
        exp = 0
    equip["iLevel"] = lv
    equip["iIntensifyExp"] = exp
    return {"levelup": up, "level": lv, "exp": exp, "maxed": lv >= cap,
            "cap": cap}


# ---------------------------------------------------------------- 升星
def star_quality_row(star, quality=None):
    """EquipStarQuality 行：13 行，主键 (m_EquipStar, m_EquipQuality)。"""
    c = _cfg()
    if c is None:
        return None
    try:
        if quality is not None:
            r = c.star_quality(int(star), int(quality))
            if r:
                return r
        return c.star_quality_by_star(int(star))
    except Exception:                                   # noqa: BLE001
        return None


def star_ratio(star, quality=None):
    """(priceRatio, expRatio)。"""
    row = star_quality_row(star, quality)
    if row:
        return (int(row.get("m_StarPriceRatio") or 100),
                int(row.get("m_StarExpRatio") or 100))
    return (100, 100)


def reforge_cost(star, quality=None):
    """重铸消耗 [(itemId,num)]，来自 EquipStarQuality.m_ReforgeCost。"""
    row = star_quality_row(star, quality)
    if row:
        v = row.get("m_ReforgeCost")
        if isinstance(v, list) and v:
            out = []
            for p in v:
                if isinstance(p, (list, tuple)) and len(p) >= 2:
                    out.append((int(p[0]), int(p[1])))
            if out:
                return out
        elif isinstance(v, str) and v.strip():
            out = []
            for tok in v.replace(";", " ").split():
                if "," in tok:
                    a, b = tok.split(",", 1)
                    try:
                        out.append((int(a), int(b)))
                    except ValueError:
                        pass
            if out:
                return out
    return [(1, 250000)]


def can_advance(equip):
    return int(equip.get("iStarLvl") or 1) < STAR_MAX


def advance_cost(equip):
    """升星消耗 [(itemId,num)]。

    来源：EquipBase.m_AdvanceCost（实测多为空）+ EquipStarQuality.m_StarPriceRatio。
    m_AdvanceCost 非空时直接用；否则按 base_price × priceRatio/100 折金币。
    """
    item_id = int(equip.get("iItemId") or 0)
    star = int(equip.get("iStarLvl") or 1)
    if star >= STAR_MAX:
        return []
    b = base(item_id) or {}
    adv = b.get("m_AdvanceCost")
    out = []
    if isinstance(adv, list) and adv:
        for p in adv:
            if isinstance(p, (list, tuple)) and len(p) >= 2:
                out.append((int(p[0]), int(p[1])))
    elif isinstance(adv, str) and adv.strip():
        for tok in adv.replace(";", " ").split():
            if "," in tok:
                a, bb = tok.split(",", 1)
                try:
                    out.append((int(a), int(bb)))
                except ValueError:
                    pass
    if out:
        return out
    price = int(b.get("m_BasePrice") or 1000)
    pr, _er = star_ratio(star, quality_of(item_id))
    return [(1, max(1, int(price * pr / 100.0)))]


def advance(equip, rng=None):
    """升星（就地改）。

    副属性处理两件事（[阶段505] 补上第二件）：
      ① 已有条目的**数值**按新星级重算
      ② 星级提高后**固有条数变多**（3★1 条 → 4★2 条 → 5★3 条 → 6★4 条），
         缺的条目要补出来 —— 旧实现只做 ①，于是升星后装备"该有 3 条却只有 1 条"，
         面板上词条数与官方图对不上。
    补出来的条目落在末尾，先解锁的仍是原有那几条（玩家已投入的不动）。
    """
    if not can_advance(equip):
        return {"ok": False, "reason": "max_star",
                "star": int(equip.get("iStarLvl") or 1)}
    old = int(equip.get("iStarLvl") or 1)
    equip["iStarLvl"] = old + 1
    level = int(equip.get("iLevel") or 0)
    vices = equip.get("vViceAttrList") or []
    new_vice = []
    for v in vices:
        aid = int(v.get("iAttrId") or 0)
        pid = int(v.get("iPoolId") or 0) or aid
        new_vice.append({"iAttrId": aid,
                         "iPoolId": pid,
                         "iValue": vice_value(equip.get("iItemId", 0),
                                              equip["iStarLvl"],
                                              level, pid,
                                              rng, deterministic=(rng is None))})
    # ② 校正到该新星级的固有条数（补足 or 裁掉）
    item_id = int(equip.get("iItemId") or 0)
    want = vice_count_real(item_id, equip["iStarLvl"])
    if len(new_vice) > want:
        # 7★ 的上限回落到 12（官方图「上古传说 3 条」），比 6★ 的 4 条少一条。
        #   裁掉**末尾**那条：先解锁的前几条保留，玩家的投入不浪费。
        new_vice = new_vice[:want]
    if len(new_vice) < want:
        have = {int(v.get("iAttrId") or 0) for v in new_vice}
        # ⚠️ 两个坑都要绕开：
        #   ① 必须**循环补**：roll_vice 只保证自己那一批内不重复，不知道已有条目，
        #      抽到重复 attrId 会被去重掉 ⇒ 条数依然不够。
        #   ② deterministic=True 时种子只由 (itemId,star,level) 决定，重试拿到的是
        #      **同一个结果** ⇒ 死循环。所以重试时用 star+guard 派生种子，
        #      既能补满，又保持「同一件装备每次算出来一样」。
        guard = 0
        while len(new_vice) < want and guard < 40:
            guard += 1
            got = roll_vice(item_id, equip["iStarLvl"], level,
                            count=1, rng=rng,
                            deterministic=(rng is None), salt=guard)
            if not got:
                break
            pid, aid, val = got[0]
            if aid in have:
                continue
            have.add(aid)
            new_vice.append({"iAttrId": aid, "iValue": val, "iPoolId": pid})
    if new_vice:
        equip["vViceAttrList"] = new_vice
    # 词条已被这一轮按新星级重算过 ⇒ 手填值不再存在，解冻交还公式，
    # 否则 _frozen 会让后续 refresh 保留一组既非手填、也非曲线的值。
    if equip.get("_frozen"):
        equip["_frozen"] = False
        for v in equip.get("vViceAttrList") or []:
            v.pop("pinned", None)
        for a in equip.get("vMasterAttrList") or []:
            a.pop("pinned", None)
    # 升星可能解锁更高等级上限（GetMaxLevelByStarLvl），但等级本身不动
    return {"ok": True, "star": equip["iStarLvl"], "from": old,
            "vice": len(equip.get("vViceAttrList") or [])}


def max_level_of(star):
    """该星级允许的最高强化等级 —— **配置真值，不要按线性直觉写**。

    [阶段504] 旧实现写的是「1..3 星 4 级 / 4..7 星 8 级 / 8..11 星 12 级 /
    12..13 星 16 级」，全是推测。真实来源是
    `CommonConfig.vEquipQualityLevelLimit = "0;0;4;8;12;16;12;16;16;16;16;16;16"`，
    按**星级**索引（proto #89 GetMaxLevelByStarLvl，调用点 L1565 / L4226
    传的都是 iStarLvl）。所以：

        1★=0  2★=0  3★=4  4★=8  5★=12  6★=16  7★=12(回落!)
        8★=16 9★=16 10★=16 11★=16 12★=16 13★=16

    1/2 星上限为 0 是原版设计（那两档只能当材料）；7★ 回落 12 与 10★→品质6
    同源，是神化体系留下的非单调点。表在 `equip_rank.level_cap()`。
    """
    if equip_rank is not None:
        return equip_rank.level_cap(star)
    s = max(1, min(STAR_MAX, int(star)))
    if s <= 2:
        return 0
    if s == 3:
        return 4
    if s == 4:
        return 8
    return LEVEL_MAX


# ---------------------------------------------------------------- 分解 / 出售
def decompose_reward(equip):
    """The native sale preview awards gold, not fabricated recast hammers."""
    return [(1, sell_price(equip))]


def sell_price(equip):
    """出售单价（EquipIntensifyExpNew.m_EquipSoldMoney 口径）。"""
    item_id = int(equip.get("iItemId") or 0)
    star = int(equip.get("iStarLvl") or 1)
    level = int(equip.get("iLevel") or 0)
    c = _cfg()
    if c is not None:
        try:
            row = c.intensify_exp_new(int(level))
            if row:
                arr = row.get("m_EquipSoldMoney")
                if isinstance(arr, list) and arr:
                    qi = max(0, min(len(arr) - 1, equip_rank.quality_of_star(star) - 1))
                    v = int(arr[qi])
                    if v > 0:
                        return v
        except Exception:                               # noqa: BLE001
            pass
    b = base(item_id) or {}
    return int(int(b.get("m_BasePrice") or 500) * 0.5 * (1 + 0.2 * (star - 1)))


# ---------------------------------------------------------------- 重铸
def recast_rule():
    c = _cfg()
    if c is None:
        return {}
    try:
        r = c.recast_rule(1)
        if r:
            return r
    except Exception:                                   # noqa: BLE001
        pass
    return {}


def _pairs_any(v):
    """'10005,1' / [[10005,1]] / '10005,1;1,250000' -> [(id,num)]"""
    out = []
    if isinstance(v, list):
        for p in v:
            if isinstance(p, (list, tuple)) and len(p) >= 2:
                try:
                    out.append((int(p[0]), int(p[1])))
                except (TypeError, ValueError):
                    continue
            elif isinstance(p, str) and "," in p:
                out.extend(_pairs_any(p))
    elif isinstance(v, str) and v.strip():
        for tok in v.replace(";", " ").split():
            if "," in tok:
                a, b = tok.split(",", 1)
                try:
                    out.append((int(a), int(b)))
                except ValueError:
                    continue
    return out


def recast_cost(equip=None):
    """重铸消耗。优先 EquipStarQuality.m_ReforgeCost（按星级），退回 EquipRecastRule。"""
    if equip:
        c = reforge_cost(int(equip.get("iStarLvl") or 1),
                         quality_of(equip.get("iItemId", 0)))
        if c:
            return c
    r = recast_rule()
    need = _pairs_any(r.get("m_NeedItem"))
    cost = _pairs_any(r.get("m_Cost"))
    out = list(need) + list(cost)
    return out or [(10005, 1), (1, 250000)]


def recast_vice_count():
    r = recast_rule()
    try:
        n = int(r.get("m_ViceAttrNum") or VICE_MAX)
    except (TypeError, ValueError):
        n = VICE_MAX
    return max(VICE_MIN, min(VICE_MAX, n))


def recast_value(item_id, star, level, pool_id, rng=None, advanced=False):
    """单条重铸新值：同池、区间内重新 roll（必须能变，故走随机）。"""
    roller = rng or _rng
    value = vice_value(item_id, star, level, pool_id, rng=roller,
                       deterministic=False)
    if advanced:
        sid = max(1, min(STAR_MAX, int(star)))
        _aid, row = vice_attr_of(pool_id)
        cap = vice_show_max(pool_id, sid)
        tiers = (row or {}).get('m_Star%sLevelupState' % _star_key(sid)) or []
        weights = (row or {}).get('m_MilepostWeighted') or []
        # Only boost a real, reachable maximum; placeholders never become red.
        for index, tier in enumerate(tiers):
            if index < len(weights) and int(weights[index] or 0) <= 0:
                continue
            low, high = sorted(_range_of(tier))
            if 301 <= int(pool_id) <= 314 and sid >= 3:
                base_low, base_high = sorted(_range_of(
                    row.get('m_Star%sBaseState' % _star_key(sid))))
                base_step = max(1, int(row.get('m_BaseStateMinNum') or 1))
                step = max(1, int(row.get('m_LevelupStateMinNum') or 1))
                high = (base_low + (base_high - base_low) // base_step * base_step
                        + low + (high - low) // step * step)
            if cap > 1 and high == cap:
                # Local advanced-hammer policy: an additional 1-in-80 max roll.
                if roller.randrange(80) == 0:
                    value = cap
                break
    return value


# ---------------------------------------------------------------- 套装
def suit_info(item_id):
    """套装信息。

    ⚠️ 套装**名字**（m_mSuitName）是本地化列，muf 表里整列不落盘
       （阶段480 的格式结论：`m_m` 前缀的 string 列不进文件）。
       所以这里的 name 一律为空，占位名用「套装<id>」或按属性推断。
       客户端显示名字走它自己的语言表，服务端不需要也不该伪造。
    """
    sid = suit_of(item_id)
    if not sid:
        return {}
    c = _cfg()
    if c is None:
        return {"suitId": sid}
    try:
        row = c.suit(sid)
        if row:
            return {
                "suitId": sid,
                "name": row.get("m_mSuitName") or "",
                "icon": row.get("m_SuitIcon") or "",
                "sort": int(row.get("m_SuitSort") or 0),
                "positions": row.get("m_IncludedPosition") or [],
                # 阈值（2 件 / 4 件）—— 这才是权威字段
                "requirement": row.get("m_SuitEffectRequirement") or [],
                "effectType": row.get("m_SuitEffectType") or [],
                # 真实属性加成 [(attrId, value)]，每档一组
                "effect": _pairs_any(row.get("m_SuitEffect")),
                "effectPower": row.get("m_SuitEffectPower") or [],
                "describes": row.get("m_SuitEffectDescribeID") or [],
                "equipIds": row.get("m_SuitEquipid") or [],
                "canAdvance": int(row.get("m_CanAdvance") or 0),
            }
    except Exception:                                   # noqa: BLE001
        pass
    return {"suitId": sid}


def suit_tier_count(requirement, effect):
    """套装的档数 = min(len(requirement), len(effect))，至少 1。"""
    n = min(len(requirement or []), len(effect or []))
    return max(1, n)


def suit_bonus(equips):
    """已穿戴装备的套装加成合计。

    返回 ([(attrId, value, suitId, threshold)], [已激活的档描述])
    —— 每档按 m_SuitEffectRequirement[i] 判定，加成取 m_SuitEffect[i]。
    """
    counts = suit_counts(equips)
    flat = []
    active = []
    c = _cfg()
    for sid, n in counts.items():
        info = {}
        if c is not None:
            try:
                info = c.suit(sid) or {}
            except Exception:                       # noqa: BLE001
                info = {}
        req = info.get("m_SuitEffectRequirement") or []
        eff = _pairs_any(info.get("m_SuitEffect"))
        effect_types = info.get("m_SuitEffectType") or []
        if not req or not eff:
            continue
        # eff 按档顺序打包：每档一组 (attrId,value)，组数 = len(req)
        groups = _pack_groups(info.get("m_SuitEffect"), max(1, min(len(req), 4)))
        for i, th in enumerate(req):
            th = int(th or 0)
            if th <= 0 or n < th:
                continue
            grp = groups[i] if i < len(groups) else []
            # Client GetEquipListAttr: type 1 is an attribute; other types are
            # supplemental skills and belong in CmdHeroFight.vSkills.
            effect_type = int(effect_types[i] or 0) if i < len(effect_types) else 1
            if effect_type != 1:
                continue
            # Suit effects use the same Attribute table semantics as regular
            # equipment.  In particular attr 37 is AntiRelated -> cost (10),
            # so it must become a negative cost delta instead of being sent as
            # the dead battle key 37.
            for aid, val in normalize_attrs(grp):
                flat.append((int(aid), int(val), int(sid), th))
            active.append({"suitId": int(sid), "threshold": th,
                           "effect": [{"attrId": a, "value": v} for a, v in grp]})
    return flat, active


def suit_skill_bonus(equips):
    """Active non-attribute suit effects as {skillId: level}."""
    counts = suit_counts(equips)
    skills = {}
    c = _cfg()
    for sid, count in counts.items():
        try:
            info = c.suit(sid) or {} if c is not None else {}
        except Exception:                                   # noqa: BLE001
            info = {}
        req = info.get("m_SuitEffectRequirement") or []
        types = info.get("m_SuitEffectType") or []
        groups = _pack_groups(info.get("m_SuitEffect"), max(1, min(len(req), 4)))
        for i, threshold in enumerate(req):
            if int(threshold or 0) <= 0 or count < int(threshold or 0):
                continue
            effect_type = int(types[i] or 0) if i < len(types) else 1
            if effect_type == 1:
                continue
            for skill_id, level in (groups[i] if i < len(groups) else []):
                skill_id, level = int(skill_id), int(level)
                if skill_id > 0 and level > 0:
                    skills[skill_id] = max(skills.get(skill_id, 0), level)
    return skills


# ------------------------------------------------------ variable/exclusive effects
_U32_MASK = (1 << 32) - 1


def pack_effect_id(group_id, index):
    """Pack EquipEffectGroup (id, index) into CmdEquipData's uint64 field."""
    group_id, index = int(group_id or 0), int(index or 0)
    if group_id <= 0 or index <= 0:
        return 0
    return (group_id << 32) | (index & _U32_MASK)


def unpack_effect_id(value):
    """Return (groupId, index), accepting old saves that stored only groupId."""
    value = int(value or 0)
    if value <= 0:
        return 0, 0
    group_id, index = value >> 32, value & _U32_MASK
    if group_id > 0:
        return int(group_id), int(index)
    return value, 0


def _effect_rows(group_id):
    c = _cfg()
    if c is None or int(group_id or 0) <= 0:
        return []
    try:
        return list(c.effect_group(int(group_id)) or [])
    except Exception:                                      # noqa: BLE001
        return []


def effect_id(group_id, seed=0):
    """Choose one configured effect row deterministically and pack its id.

    Official data stores the effect group and selected row index in one uint64.
    Deterministic weighted selection keeps an item's effect stable across
    logins while respecting EquipEffectGroup.m_Weights.
    """
    rows = _effect_rows(group_id)
    if not rows:
        return 0
    weighted = [(row, max(0, int(row.get("m_Weights") or 0))) for row in rows]
    weighted = [(row, weight) for row, weight in weighted if weight > 0]
    if not weighted:
        weighted = [(row, 1) for row in rows]
    total = sum(weight for _row, weight in weighted)
    ticket = ((int(seed or 0) * 1103515245 + int(group_id) * 12345)
              & 0x7fffffff) % total
    chosen = weighted[-1][0]
    for row, weight in weighted:
        if ticket < weight:
            chosen = row
            break
        ticket -= weight
    return pack_effect_id(group_id, int(chosen.get("m_index") or 0))


def normalize_effect_id(value, fallback_group=0, seed=0):
    """Upgrade a legacy group-only value to the official packed uint64 form.

    fallback_group 只在「存档里没有有效 group」时兜底。**不要**在这里
    纠正「group 与套装不一致」的存量数据：

      normalizer 同时被「新建装备」调用（equip_store.create），而新装备
      的 iVaryEffectId 本来就是 0。若在这里按套装 m_BlessEffectID 强填，
      每件新装备一创建就带上词条 → h_reforge 的「已异化不再重铸」判定
      会直接拒绝它，与游戏内实际不符（test_equip_workshop 抓到了这条回归）。

    存量脏数据（base.m_EffectID 与套装 BlessEffectID 不同号）的纠正放在
    equip_store.refresh 里单独做，只处理「已经有词条」的装备。
    """
    group_id, index = unpack_effect_id(value)
    if group_id <= 0:
        group_id = int(fallback_group or 0)
    rows = _effect_rows(group_id)
    if index > 0 and any(int(row.get("m_index") or 0) == index for row in rows):
        return pack_effect_id(group_id, index)
    return effect_id(group_id, seed=seed)


def effect_row(value, fallback_group=0, seed=0):
    """Resolve a packed or legacy effect id to one EquipEffectGroup row."""
    packed = normalize_effect_id(value, fallback_group=fallback_group, seed=seed)
    group_id, index = unpack_effect_id(packed)
    for row in _effect_rows(group_id):
        if int(row.get("m_index") or 0) == index:
            return row
    return None


def equipment_effect_bonus(base_id, equips):
    """Return (attrs, skills, extraSkills, detail) for equipped special effects.

    This mirrors GetEquipListAttr: variable effects are unconditional and go
    into skills; exclusive effects first check hero/faction suitability and go
    into extraSkills.  Battle packaging ultimately merges both skill maps.
    """
    import hero_cfg

    attrs, skills, extra_skills, detail = [], {}, {}, []
    factions = set(hero_cfg.hero_factions(base_id))
    for equip in equips or []:
        item_id = int(equip.get("iItemId") or 0)
        uid = int(equip.get("iItemUid") or 0)
        base_row = base(item_id) or {}
        entries = (
            ("vary", "iVaryEffectId", "m_EffectID", skills),
            ("exclusive", "iExclusiveEffectId", "m_ExclusiveEffectID", extra_skills),
        )
        for kind, value_key, group_key, target_skills in entries:
            row = effect_row(equip.get(value_key), base_row.get(group_key), seed=uid)
            if not row:
                continue
            if kind == "exclusive":
                hero_req = int(row.get("m_HeroEffect") or 0)
                faction_req = int(row.get("m_FactionEffect") or 0)
                if hero_req > 0 and hero_req != int(base_id):
                    continue
                if faction_req > 0 and faction_req not in factions and 999 not in factions:
                    continue
            row_attrs = normalize_attrs(row.get("m_AttrEffect") or [])
            attrs.extend(row_attrs)
            row_skills = []
            for skill_id, level in row.get("m_SkillEffect") or []:
                skill_id, level = int(skill_id), int(level)
                if skill_id <= 0 or level <= 0:
                    continue
                target_skills[skill_id] = max(target_skills.get(skill_id, 0), level)
                row_skills.append((skill_id, level))
            detail.append({"uid": uid, "kind": kind,
                           "group": int(row.get("m_id") or 0),
                           "index": int(row.get("m_index") or 0),
                           "attrs": row_attrs, "skills": row_skills})
    return attrs, skills, extra_skills, detail


def _pack_groups(v, ngroups):
    """One effect pair per requirement, matching native GetEquipListAttr.

    Extra pairs without a matching requirement are not active effects. In
    particular suit 720200 has two pairs but only one requirement.
    """
    flat = _pairs_any(v)
    return [[flat[i]] if i < len(flat) else [] for i in range(ngroups)]


def suit_counts(equips):
    out = {}
    for e in equips:
        sid = suit_of(e.get("iItemId", 0))
        if sid:
            out[sid] = out.get(sid, 0) + 1
    return out


def suit_active(equips):
    """已激活套装效果 [(suitId, threshold, effectPower, describes)]。

    Thresholds come from m_SuitEffectRequirement, not the effect type.
    """
    rows = []
    counts = suit_counts(equips)
    for sid, n in counts.items():
        info = {}
        c = _cfg()
        if c is not None:
            try:
                info = c.suit(sid) or {}
            except Exception:                       # noqa: BLE001
                info = {}
        for th in info.get("m_SuitEffectRequirement") or []:
            th = int(th or 0)
            if th > 0 and n >= th:
                rows.append((sid, th, info.get("m_SuitEffectPower") or [],
                             info.get("m_SuitEffectDescribeID") or []))
    return rows


# ---------------------------------------------------------------- 自检
def _selftest():
    fails = []

    def chk(cond, msg, extra=None):
        if not cond:
            fails.append(msg)
            print("   FAIL %s%s" % (msg, ("  " + str(extra)) if extra is not None else ""))
        else:
            print("   ok   %s" % msg)

    print("① 配置可用性")
    chk(_cfg() is not None, "equip_cfg 可导入")
    if _cfg() is None:
        print("\nSKIP")
        return fails

    sample = 100101
    print("② 基础查询 item=%d" % sample)
    b = base(sample)
    chk(b is not None, "EquipBase 有这行")
    chk(equip_type_of(sample) == 0, "m_EquipType = 0（武器）")
    chk(suit_of(sample) == 100100, "套装 = 100100")
    chk(quality_of(sample) >= 1, "品质 >= 1")

    print("③ 主属性池来自 m_MainStateWeighted")
    ch = master_pool_choices(sample)
    print("   候选池:", ch)
    chk(len(ch) >= 1, "有主属性池候选")
    chk(all(p == 103 for p, _w in ch), "100101 的主属性池 = 103（配置直给）")
    aid, pid, v = master_attr(sample, 1, 1, 103)
    print("   池103 -> attrId=%d(%s) value=%d" % (aid, attr_name(aid), v))
    chk(aid == 1, "池 103 的 attrId = 1（攻击）")

    print("④ 主属性单调（等级 / 星级）")
    lv_vals = [master_value(sample, 1, lv, 103) for lv in (1, 5, 10, 16)]
    print("   level 1/5/10/16 ->", lv_vals)
    chk(all(lv_vals[i] <= lv_vals[i + 1] for i in range(3)), "随等级单调不减")
    st_vals = [master_value(sample, s, 1, 103) for s in (1, 5, 10, 13)]
    print("   star 1/5/10/13 ->", st_vals)
    chk(all(st_vals[i] <= st_vals[i + 1] for i in range(3)), "随星级单调不减")

    print("⑤ 副属性")
    vch = vice_pool_choices(sample)
    print("   副属性池候选 %d 个" % len(vch))
    chk(len(vch) >= 1, "有副属性池")
    n1 = vice_count(sample, 1)
    n13 = vice_count(sample, 13)
    print("   1 星条数 %d，13 星条数 %d" % (n1, n13))
    # [阶段505] 1/2 星是材料档：强化上限 0 ⇒ 固有词条数 0（官方图上没有这两档）。
    #   旧断言 `VICE_MIN <= n1` 是把"恒 2 条"的旧口径写死了。
    chk(n1 == 0, "1 星 0 条（材料档，官方图无此档）")
    chk(VICE_MIN <= n13 <= VICE_MAX or n13 == 4, "13 星条数合法（%d）" % n13)
    chk(vice_count(sample, 3) == 1 and vice_count(sample, 6) == 4,
        "3★ 1 条 / 6★ 4 条（官方图口径）")
    v = roll_vice(sample, 5, 3, deterministic=True)
    print("   ", v)
    chk(VICE_MIN <= len(v) <= VICE_MAX, "条数合法")
    chk(len({a for _p, a, _x in v}) == len(v), "attrId 不重复")
    chk(all(x >= 1 for _p, _a, x in v), "数值 >= 1")
    chk(v == roll_vice(sample, 5, 3, deterministic=True), "确定性 roll 可复现")

    print("⑤b 副属性值生成后固定（强化只解锁词条，不抬高数值）")
    bad = []
    scanned = 0
    for pid, _w in vice_pool_choices(sample)[:6]:
        vals = [vice_value(sample, 3, lv, pid, deterministic=True)
                for lv in range(LEVEL_MIN, LEVEL_MAX + 1)]
        scanned += 1
        if len(set(vals)) != 1:
            bad.append((pid, vals))
        print("     池%-4d Lv0=%d Lv8=%d Lv16=%d"
              % (pid, vals[0], vals[8], vals[-1]))
    chk(scanned >= 1, "扫了 %d 个副属性池" % scanned)
    chk(not bad, "所有池 Lv0→16 数值保持不变", bad[:2])

    print("⑤c 里程碑：第 k 条副属性要 4k 级才生效（proto #110，ipairs 1 基）")
    cnt = [vice_unlocked_count(lv, 4) for lv in (0, 1, 3, 4, 7, 8, 11, 12, 16)]
    print("   Lv0/1/3/4/7/8/11/12/16 -> 生效条数", cnt)
    # [阶段505] 第 k 条（k 从 1 起）要 level >= 4k ⇒ 0..3 级 0 条、4..7 级 1 条…
    chk(cnt == [0, 0, 0, 1, 1, 2, 2, 3, 4], "0/4/8/12 级依次解锁 0/1/2/3/4 条")

    print("⑤d 主属性是 0 基直取（proto #51 GETTABLE R6[R3]）")
    # 6★ 池103（攻击）：arr[0]=60 arr[16]=540
    chk(master_value(sample, 6, 0, 103) == 60, "6★ Lv0 = arr[0] = 60")
    chk(master_value(sample, 6, 16, 103) == 540, "6★ Lv16 = arr[16] = 540")
    chk(master_value(sample, 1, 0, 103) == 10, "1★ Lv0 = 10")
    chk(master_value(sample, 1, 16, 103) == 90, "1★ Lv16 = 90")

    print("⑥ 强化（经验表列 = star-1，金币 = 经验）")
    # ⚠️ IntensifyExpNew[0] 整行是 0 —— 客户端把「0 级」当初始态，
    #    0→1 级不需要经验（等价于"每件装备天生 1 级可用"）。
    #    真正耗经验的区间是 level>=1。
    need0 = intensify_exp_need(0, 3)
    print("   3★ 0->1 级需要经验", need0)
    chk(need0 == 0, "0 级升 1 级免费（表里第一行全 0）")
    need = intensify_exp_need(1, 3)
    print("   3★ 1->2 级需要经验", need)
    chk(need == 125, "exp_need(level=1, star=3) = 125（= arr[3-1]）")
    chk(intensify_exp_need(1, 1) == 0, "1★ 1->2 级 = arr[0] = 0")
    chk(intensify_exp_need(2, 3) == 300, "3★ 2->3 级 = arr[2] = 300")
    e = {"iItemId": sample, "iStarLvl": 3, "iLevel": 1, "iIntensifyExp": 0}
    r = intensify(e, 125, star=3)
    chk(r["levelup"] >= 1 and e["iLevel"] >= 2, "喂 125 经验升到 2 级")
    e2 = {"iItemId": sample, "iLevel": LEVEL_MAX, "iIntensifyExp": 0}
    chk(intensify(e2, 999999)["maxed"], "满级不再升")
    chk(0 < intensify_rate(1) <= 10000, "成功率在万分比范围")
    chk(intensify_cost_gold(0, 3, exp_delta=777) == 777, "金币 = 经验（1:1）")

    class _AlwaysHigh(object):
        def randrange(self, _stop):
            return 9999

    e_rate = {"iItemId": sample, "iStarLvl": 6, "iLevel": 4, "iIntensifyExp": 0}
    miss = attempt_intensify(e_rate, rng=_AlwaysHigh())
    chk(not miss["success"] and e_rate["iLevel"] == 4,
        "4级按90%概率可失败，失败时等级不变")
    chk(e_rate.get("_intensify_failures") == 1,
        "失败次数写入装备存档")
    guaranteed = attempt_intensify(e_rate, rng=_AlwaysHigh())
    chk(guaranteed["success"] and e_rate["iLevel"] == 5,
        "4级第2次触发保底成功")
    chk("_intensify_failures" not in e_rate and "_intensify_fail_level" not in e_rate,
        "成功后清空本级失败计数")
    e_early = {"iItemId": sample, "iStarLvl": 6, "iLevel": 3, "iIntensifyExp": 0}
    chk(attempt_intensify(e_early, rng=_AlwaysHigh())["success"]
        and e_early["iLevel"] == 4, "0到3级仍为100%成功")

    print("⑦ 升星")
    e3 = {"iItemId": sample, "iStarLvl": 1, "iLevel": 1}
    chk(can_advance(e3), "1 星可升")
    r3 = advance(e3)
    print("   ", r3)
    chk(r3["ok"] and e3["iStarLvl"] == 2, "升星到 2")
    e4 = {"iItemId": sample, "iStarLvl": STAR_MAX}
    chk(not advance(e4)["ok"], "满星不能再升")
    ac = advance_cost({"iItemId": sample, "iStarLvl": 1})
    print("   升星消耗", ac)
    chk(len(ac) > 0 and all(n > 0 for _i, n in ac), "升星有消耗")
    # [阶段504] 旧断言 `max_level_of(1) == 4` 是按推测写的。配置真值
    # （CommonConfig.vEquipQualityLevelLimit，按星级索引）里 1/2 星上限是 0。
    caps = [max_level_of(s) for s in range(1, STAR_MAX + 1)]
    print("   星级上限表", caps)
    chk(caps == [0, 0, 4, 8, 12, 16, 12, 16, 16, 16, 16, 16, 16],
        "等级上限 = vEquipQualityLevelLimit（含 1/2 星 0 级、7 星回落 12）")
    chk(max_level_of(13) == LEVEL_MAX, "13 星 = 最高档")

    print("⑧ 分解 / 出售")
    d = decompose_reward({"iItemId": sample, "iStarLvl": 3, "iLevel": 5})
    print("   分解", d)
    chk(len(d) >= 1 and all(n > 0 for _i, n in d), "分解返还 > 0")
    chk(sell_price({"iItemId": sample, "iStarLvl": 3, "iLevel": 5}) > 0, "出售价 > 0")

    print("⑨ 重铸")
    rc = recast_cost({"iItemId": sample, "iStarLvl": 3})
    print("   重铸消耗", rc)
    chk(len(rc) >= 1, "重铸有消耗")
    chk(VICE_MIN <= recast_vice_count() <= VICE_MAX, "重铸条数合法")
    a = recast_value(sample, 5, 3, 103, rng=random.Random(1))
    chk(a >= 1, "重铸值 >= 1")

    print("⑩ 套装")
    si = suit_info(sample)
    print("   suitId=%s icon=%s requirement=%s effect=%s" %
          (si.get("suitId"), si.get("icon"), si.get("requirement"), si.get("effect")))
    chk(bool(si.get("suitId")), "有套装 id")
    chk(bool(si.get("icon")), "套装图标非空（%s）" % si.get("icon"))
    chk(si.get("requirement") == [2, 4], "阈值 = 2/4 件")
    chk(len(si.get("effect") or []) >= 1, "有真实属性加成 %s" % (si.get("effect"),))
    # 名字是本地化列，muf 不落盘 —— 断言它「允许为空」而不是要求有值
    chk(si.get("name") == "", "套装名为空（本地化列不落盘，符合预期）")
    act = suit_active([{"iItemId": sample}] * 4)
    print("   4 件同套激活:", [(x[0], x[1]) for x in act])
    chk(len(act) >= 1, "4 件激活至少 1 档")
    flat, active = suit_bonus([{"iItemId": sample}] * 4)
    print("   套装加成合计:", flat)
    chk(len(flat) >= 1, "套装属性加成非空")
    chk(len(active) == 2, "4 件同时激活 2 档（2 件 + 4 件）")
    flat2, _ = suit_bonus([{"iItemId": sample}] * 2)
    chk(len(flat2) < len(flat), "2 件时加成少于 4 件")

    print("⑪ 属性视图 / 评分（含里程碑截断）")
    # [阶段505] 5★ 固有 3 条词条；里程碑是 level >= 4k ⇒
    #   lv0/3 级 0 条生效、lv12 级 3 条全生效
    av3 = attrs_of(sample, 5, 3, master_pool=103)
    print("   Lv3  master", av3["master"], "vice", av3["vice"],
          "(%d/%d 生效)" % (av3["viceActive"], av3["viceTotal"]))
    chk(len(av3["master"]) == 1, "主属性 1 条")
    chk(av3["viceActive"] == 0, "Lv3 一条副属性都不生效（第 1 条要 4 级）")
    chk(av3["viceTotal"] == 3, "5★ 固有 3 条词条")
    av12 = attrs_of(sample, 5, 12, master_pool=103)
    print("   Lv12 vice", len(av12["vice"]), "(%d/%d 生效)"
          % (av12["viceActive"], av12["viceTotal"]))
    chk(av12["viceActive"] == av12["viceTotal"], "Lv12 副属性全生效")
    chk(av12["viceActive"] == 3, "Lv12 生效 3 条（5★ 满级）")
    chk(score_of(sample, 5, 12, master_pool=103) > 0, "评分 > 0")
    chk(score_of(sample, 5, 12, master_pool=103) >= score_of(sample, 5, 0, master_pool=103),
        "高等级评分不低于低等级")

    print("⑪b 减法属性归一（proto #38 _ParseAttr）")
    anti = [i for i in range(1, 73) if is_anti_attr(i)]
    print("   Attribute 表里 m_AntiRelated>0 的属性:", anti[:10],
          "（共 %d 个）" % len(anti))
    # 构造一对：正面 + 减法，归一后应合并成目标 id
    if anti:
        a0 = anti[0]
        tgt = anti_related_of(a0)
        norm = normalize_attrs([(a0, 50), (tgt, 100)])
        print("   归一(attr %d=50 + attr %d=100) ->" % (a0, tgt), norm)
        chk(all(x[0] == tgt for x in norm), "减法属性被换成目标 id %d" % tgt)
        chk(norm[0][1] == 100 - 50, "减法属性取负（100-50=50）")
    else:
        # 配置里没有减法属性时，至少验证普通属性原样累加
        norm = normalize_attrs([(1, 10), (1, 20), (7, 5)])
        print("   普通属性归并 ->", norm)
        chk(norm == [(1, 30), (7, 5)], "同 id 累加、不同 id 分离")

    print("⑫ 主属性池候选覆盖面（验证 m_MainStateWeighted 真在用）")
    pools_seen, with_choice = {}, 0
    total = 0
    c = _cfg()
    for b2 in (c.equip_base_all() if c else []):
        iid = int(b2.get("m_Equipid") or 0)
        if not iid:
            continue
        total += 1
        ch2 = master_pool_choices(iid)
        if len(ch2) > 1:
            with_choice += 1
        for p, _w in ch2:
            pools_seen[p] = pools_seen.get(p, 0) + 1
    print("   %d 件装备；多候选（同部位可随机主属性）%d 件" % (total, with_choice))
    print("   主属性池分布（前 12）:", sorted(pools_seen.items(), key=lambda kv: -kv[1])[:12])
    chk(len(pools_seen) >= 5, "主属性池至少用到 5 种（实际 %d）" % len(pools_seen))
    chk(with_choice >= 1, "存在多候选装备（主属性需要随机 + 存档记 poolId）")
    # 同一件装备抽两次可以不同（这是原版行为），但传 forced 必须稳定
    p_a = master_pool_of(sample)
    p_b = master_pool_of(sample)
    print("   100101 单候选 -> 两次都 %s / %s" % (p_a, p_b))
    chk(p_a == p_b, "单候选装备主属性池稳定")
    chk(master_pool_of(sample, forced=103) == 103, "forced 参数生效")

    print("\n%s（%d 处失败）" % ("ALL PASS" if not fails else "FAILED", len(fails)))
    return fails


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    _selftest()


def master_attr_choices():
    """可自定义的主属性 [(attrId, name, percent, [poolId...])]，按 id 升序。"""
    m = _master_pool_index()
    return [(a, attr_name(a), is_percent(a), sorted(m[a])) for a in sorted(m)]


_MASTER_POOLS = None
_VICE_POOLS = None


def _master_pool_index():
    """{attrId: [poolId, ...]}，来自 EquipMasterAttrPool 全表。"""
    global _MASTER_POOLS
    if _MASTER_POOLS is None:
        m = {}
        c = _cfg()
        if c is not None:
            for pid in range(1, 400):
                try:
                    row = c.master_attr_pool(pid)
                except Exception:                       # noqa: BLE001
                    row = None
                if not row:
                    continue
                aid = int(row.get("m_MainStateTypeid") or 0)
                if aid:
                    m.setdefault(aid, []).append(pid)
        _MASTER_POOLS = m
    return _MASTER_POOLS



def _vice_pool_index():
    """{attrId: [poolId, ...]}，来自 EquipViceAttrPool 全表。"""
    global _VICE_POOLS
    if _VICE_POOLS is None:
        m = {}
        c = _cfg()
        if c is not None:
            for pid in range(1, 400):
                try:
                    row = c.vice_attr_pool(pid)
                except Exception:                       # noqa: BLE001
                    row = None
                if not row:
                    continue
                aid = int(row.get("m_ViceStateTypeid") or 0)
                if aid:
                    m.setdefault(aid, []).append(pid)
        _VICE_POOLS = m
    return _VICE_POOLS



def vice_attr_choices():
    """可自定义的副属性（同上）。"""
    m = _vice_pool_index()
    return [(a, attr_name(a), is_percent(a), sorted(m[a])) for a in sorted(m)]


def _vice_max_of(pool_id, star):
    """该池在该星级能取到的上限：优先客户端 ShowMax，没有就退到区间高位。"""
    v = vice_show_max(pool_id, star)
    if v > 0:
        return v
    _aid, row = vice_attr_of(pool_id)
    if row is None:
        return 0
    sid = max(1, min(STAR_MAX, int(star)))
    lo, hi = _range_of(row.get("m_Star%sBaseState" % _star_key(sid)))
    return max(0, max(lo, hi))


def player_custom_spec(item_id, star, level):
    """这件装备**自己**的合法词条真值表（玩家词条工坊 / GM 详情共用）。

    只列该装备的候选池（EquipBase 的 m_MainStateWeighted / 副属性池），
    不是全属性表 —— 池表里没有的行客户端查不到，填了也是死数据。

    返回 {"master":[{attrId,name,percent,poolId,max}],
          "vice":  [{attrId,name,percent,poolId,max}],
          "viceMax": 该星可编辑条数, "viceCount": 该星固有条数,
          "maxLevel": 该星强化上限, "star": n, "level": n}
    """
    sid = max(1, min(STAR_MAX, int(star or 1)))
    lv = max(0, min(LEVEL_MAX, int(level or 0)))
    cap = max_level_of(sid)
    master = []
    for pid, _w in master_pool_choices(item_id):
        aid, _p, val = master_attr(item_id, sid, cap, pool_id=pid)
        if not aid or any(x["poolId"] == pid for x in master):
            continue
        master.append({"attrId": int(aid), "name": attr_name(aid),
                       "percent": is_percent(aid), "poolId": int(pid),
                       "max": int(val)})
    vice, seen = [], set()
    for pid, _w in vice_pool_choices(item_id):
        aid = vice_attr_from_pool(pid)
        if not aid or aid in seen:
            continue
        seen.add(aid)
        vice.append({"attrId": int(aid), "name": attr_name(aid),
                     "percent": is_percent(aid), "poolId": int(pid),
                     "max": int(_vice_max_of(pid, sid))})
    return {"master": master, "vice": vice,
            "viceMax": min(int(vice_count(item_id, sid)), len(vice)),
            "viceCount": int(vice_count(item_id, sid)),
            "maxLevel": int(cap), "star": sid, "level": lv}


# ---------------------------------------------------------------- 玩家自定义词条（阶段549）
# 玩家侧与 GM 侧的差别在于「上限」：GM 可以手填任意整数做验证，
# 玩家侧必须夹在**该装备自己的真实池、当前星级/等级**能取到的合法值内，
# 否则客户端能显示、战斗/评分也照算，但那不是这游戏真能产出的词条。

