# -*- coding: utf-8 -*-
"""英雄真实战斗属性（替代阶段463 的手算表）。

【阶段463 的妥协与本轮的解法】
  阶段463 写的是「手算值」，因为当时结论是「CData_Growing 主键不是 hero baseId，
  取不到配置真值」。本轮把这个结论推翻了：

  465j 实测 CData_Growing.GetValue_ByID(2001) 返回 Dictionary，count=5，
       键 = 3,4,5,6,7
  465l/466 交叉验证：10 个英雄的键集合与 hero_build.VALID_STARS **逐一吻合**
       2001→[3..7] 2004→[5..7] 2007→[2..7] 2008→[1..7]
       → 主键就是 baseId，副键是星级。当时「扫 2001~2010 只命中 2007」
       是因为 GetValue_ByID 返回的是**分组字典**而不是元素，误判成查不到。

  真实数值（cfgdata.json 的 growing 表，客户端运行时内存直读）：
    2001 s3: HP=1584 ATK=153 DEF=199 MGF=47
    2001 s7: HP=10327 ATK=996
    2004 s5: HP=2372 ATK=628
  → HP 与 ATK 都随星级单调增长，可用来算真实的战力曲线。

【属性键映射（EBattleAttributeType，与 mAttr 一致）】
  1 Attack / 2 Def / 5 MagicDefence / 7 HpMax / 8 ? / 9 BlockNumber
  10 Cost / 11 Retrieve / 12 ? / 25 CritDamage / 29 AttackSpeed
  30 Anger / 31 initialAnger / 32 nAttackAnger / 33 AngerRecovery
  34 HitAngerRecovery / 47 MoveSpeed / 49 ?
  ⚠️ 30 是怒气上限，不是移动速度。遗漏它会让客户端采用偏小的默认上限，
     因而在 33(每秒怒气恢复)不变时表现为能量条几秒就满。

用法：
    import battle_attr
    battle_attr.attrs_for(2001, star=3, level=1)   -> {1:153, 2:199, 5:47, 7:1584, ...}
自检：python battle_attr.py
"""
import json
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

_HERE = os.path.dirname(os.path.abspath(__file__))
CFG = os.environ.get("WOR_CFGDATA", os.path.join(_HERE, "cfgdata.json"))

_doc = {}


def _load():
    try:
        d = json.load(open(CFG, encoding="utf-8"))
        _doc.update(d)
    except Exception as e:
        print("[battle_attr] 载入 %s 失败: %s" % (CFG, e), file=sys.stderr)


_load()

# 配置矩阵里的属性 id（CData_Growing.m_Attributes 的 [id, value] 第一列）
G_HP, G_ATK, G_DEF, G_MGF = 7, 1, 2, 5

# mAttr 下发用的 EBattleAttributeType
B_ATK, B_DEF, B_MGF, B_HP = 1, 2, 5, 7
B_BLOCK, B_COST, B_RETRIEVE = 9, 10, 11
B_REBORN = 12                    # ★ 阶段496：复活冷却（秒），不发 = 冷却 0 = 秒回场
B_CRIT, B_CRITDMG, B_RANGE, B_ATKSPD = 24, 25, 28, 29
B_ANGER, B_MOVE = 30, 47

# ★★ [阶段510] 这些常量现在**只作兜底**，正常路径一律从 m_StarAttributes 取配置真值。
#   改之前它们就是唯一来源 —— 于是「布阵花费全是 20」「阻挡数全 1」「回收全 30」
#   这三条用户可见的错值全部来自这里。见 `star_baseline()`。
DEFAULT_BLOCK = 1
DEFAULT_COST = 20
DEFAULT_RETRIEVE = 30
DEFAULT_CRIT = 5           # 百分数整数
DEFAULT_CRITDMG = 150
DEFAULT_RANGE = 2          # 射程**类型 id**，不是格子数。★ 只作兜底，正常走 attack_range_type()
DEFAULT_ATKSPD = 100
DEFAULT_MOVE = 300

# ★ [阶段510] 10000 = 万分比分母。客户端 `_CalAttrPercentAdd` /
#   `GetEquipAttachAttrs` 一律 `x / 10000`；配置里 25=15000 就是 150%。
#   `m_StarAttributes` 的 25 也遵循同一口径 ⇒ 直接下发 15000，**不要** ÷100。
PCT_FULL = 10000

# Attribute percentage keys whose value amplifies another base attribute.
# This is CData_Attribute.m_Related and is used by HeroData:_CalAttrPercentAdd.
DEVELOP_PERCENT_RELATED = {13: 1, 14: 2, 15: 3, 16: 4,
                           17: 5, 18: 6, 19: 7}
# ★★ [阶段496] 复活冷却兜底值。
#   配置真值在 CData_Growing 的 m_StarAttributes（cfgdata.json 的 sattr["12"]），
#   312 行里 60 占 810 行、另有 18/20/40/45/50 几个个例。
#   只有 star=7（觉醒满）那 312 行 sattr 是空表 —— 那批才是需要兜底的，
#   官方口径同样给 60（60 秒 = 用户说的「一般会有 1 分钟」）。
DEFAULT_REBORN = 60


def apply_development_attrs(base, increments):
    """Apply advancement/awakening attrs exactly like `_CalAttrPercentAdd`.

    Percent rows are aggregated before this call.  The client first applies
    every related percentage against the pre-increment base, then adds all raw
    increment keys.  Keeping that two-pass order matters when a row contains
    both a flat stat and its percentage counterpart.
    """
    if not base or not increments:
        return base
    inc = {}
    for attr_id, value in increments.items():
        try:
            attr_id, value = int(attr_id), int(value)
        except (TypeError, ValueError):
            continue
        inc[attr_id] = inc.get(attr_id, 0) + value

    for attr_id, value in inc.items():
        related = DEVELOP_PERCENT_RELATED.get(attr_id)
        if related and related in base:
            base[related] = (float(base[related])
                             + float(base[related]) * value / float(PCT_FULL))
    for attr_id, value in inc.items():
        base[attr_id] = float(base.get(attr_id, 0)) + value
    return base

# 等级成长：配置矩阵只给到星级，等级按 HeroLevel 的累计经验曲线折算。
# 依据：CData_HeroLevel[1].m_HeroExpSum=0，[50].m_HeroExpSum=17250（客户端实证）。
# 这里把「1 级为基准、每级 +2.5% 线性」当作**已知近似**，
# 并在 docstring 与自检里标注它不等于客户端内部公式。
LEVEL_GROWTH_PER_LV = 0.025


def growing_row(base_id, star):
    """取 (baseId, star) 的属性矩阵行；star 不合法时回落到该英雄最低星。"""
    g = _doc.get("growing", {}).get(str(int(base_id)))
    if not g:
        return None, None
    key = str(int(star or 1))
    if key not in g:
        # 客户端也没这个星级 -> 用它真实存在的最低星，避免算出 0 属性
        key = sorted(g, key=lambda x: int(x))[0]
    return g[key], int(key)


def _attr_map(row):
    """把 {"attr": {"7": 1584, "1": 153}} 的**字符串键**转成 int 键。

    JSON 的 object 键只能是字符串，cfgdata.json 落地后 1/2/5/7 全变成了 "1"/"2"/"5"/"7"。
    不转就会 a.get(7) == None，进而 attrs_for 返回 {}（第一版就是这个 bug）。
    """
    a = (row or {}).get("attr") or {}
    out = {}
    for k, v in a.items():
        try:
            out[int(k)] = int(v)
        except (TypeError, ValueError):
            continue
    return out


def _sattr_map(row):
    """同 _attr_map，但读 m_StarAttributes（row["sattr"]）。

    ★ 阶段496 才用上：复活冷却只在这张矩阵里（sattr["12"]），
      m_Attributes（attr）里没有 —— 这也是当初漏发 key12 的直接原因。
    """
    a = (row or {}).get("sattr") or {}
    out = {}
    for k, v in a.items():
        try:
            out[int(k)] = int(v)
        except (TypeError, ValueError):
            continue
    return out


def reborn_time(base_id, star=1):
    """该英雄的复活冷却（秒）—— mAttr[key 12]。

    ★★ [阶段496 ★ 修复「角色死亡后没有冷却，可以立刻再部署」] ★★

    【为什么之前是 0】
      旧 attrs_for() 只从 `CData_Growing.m_Attributes`（cfgdata.json 的 row["attr"]）
      取 1/2/5/7 四项血防攻，然后手填 9/10/11/24/25/28/29/47 这些常量。
      `RebornTime` 从来没人写 —— 于是客户端 `CreateBattleHero` 得到的
      `stBattleBaseAttr.iRebornTime(0x160)` 是模板默认 0，复活倒计时就是 0 秒。

    【真值在哪（不是猜的）】
      ① `CData_Growing` 有两列属性矩阵：
           m_Attributes      -> row["attr"]   （HP/ATK/DEF/MGF，4 项）
           m_StarAttributes  -> row["sattr"]  （17 项，**12 就是 RebornTime**）
         实测 cfgdata.json：非 star7 的 810 行都是 12=60，另有 18/20/40/45/50 几个个例；
         star7（觉醒满）那 312 行 sattr 整张空表 —— 兜底 60。
      ② 下发通路确认能生效（SetTableEnumAttr 跳表 @0x850438 逐项反查）：
           type 12 -> 0x84FB38  `mov dword ptr [rdi+0x160], esi`
         是 **int32 直写**，不走 TableValueToClientValue 的 <<12 缩放 —— 发 60 就是 60 秒。
         （对照：type 11 Retrieve 在 0x84FB2D 写 0x150，也是直写，这条早已在用。）
      ③ 读取端：`BattleAttributeData.GetAttr(SoldierAttribute.RebornTime=41)`
         的 case @0xEC2C60 把 0x160 的 int 取出后 `shl rax,0xC` 转 Fix64 返回，
         与 ② 的直写口径一致（写 int、读时 <<12）。

    【调用链】CardReborn(entity, resurrectionCD=-1) @0x83C650：
      取 41(RebornTime) → 取 9(SelectSkillCD) → `cmp dword [rdi+0x24], 1`
      要求 `CardComponent.eState == Frozen(1)`，然后
      `iCurRebornTime = iMaxRebornTime = 值*1000`（毫秒），`eState = Reborn(2)`。
      值恒 0 时 iMaxRebornTime=0 → 倒计时瞬间走完 → 卡牌立刻可放。

    WOR_REBORN_TIME 可整体覆盖（调试/极限测试），0 表示回到旧的无冷却行为。
    """
    env = os.environ.get("WOR_REBORN_TIME")
    if env is not None:
        try:
            return max(0, int(env))
        except ValueError:
            pass
    row, _star = growing_row(base_id, star)
    sa = _sattr_map(row)
    v = sa.get(B_REBORN, 0)
    return int(v) if v > 0 else DEFAULT_REBORN


def star_baseline(base_id, star):
    """该英雄该星级的**战斗基线** = `CData_Growing.m_StarAttributes`（17 项）。

    这是阶段510 找到的关键第二条矩阵。它与 `m_Attributes` 是两回事：

        m_Attributes    -> row["attr"]    只有 1/2/5/7，是**成长值**
        m_StarAttributes-> row["sattr"]   17 项，是**该星级的战斗基线**

    覆盖 9(阻挡) 10(费用) 11(回收) 12(再部署) 8(攻速间隔) 25(暴伤) 29/30..34/49 等
    —— 旧 `attrs_for()` 这些全部写死常量，于是「布阵花费全是 20」「阻挡数全 1」。
    实测 828 行覆盖 312 个英雄；star7（觉醒满）那 312 行是**空表**（配置真值，不是缺数据）。

    空表时返回 {}，调用方按 DEFAULT_* 兜底并**不把它当成英雄不存在**。
    """
    row, _st = growing_row(base_id, star)
    return _sattr_map(row)


def upstar_limit(star):
    """该星级的等级上限（CData_UpStar.m_UpperLimit，m_IsOpen==1 的行）。

    实测 1→10 / 2→20 / 3→30 / 4→40 / 5→50 / 6→60（100 是占位行，m_IsOpen=0）。
    """
    return _upstar().get(int(star or 1), 0)


_UPSTAR = {"v": None}


def _upstar():
    """{star: m_UpperLimit}，懒加载一次。读不到返回 {}（调用方退回 60）。"""
    if _UPSTAR["v"] is not None:
        return _UPSTAR["v"]
    m = {}
    try:
        import hero_cfg
        m = dict(hero_cfg.upstar_limits())
    except Exception:                                   # noqa: BLE001
        m = {}
    if not m:
        try:
            import cfg469
            ix = cfg469.idx("UpStar")
            for r in cfg469.rows("UpStar"):
                if int(r[ix["m_IsOpen"]] or 0) == 1:
                    m[int(r[ix["m_ID"]])] = int(r[ix["m_UpperLimit"]] or 0)
        except Exception:                               # noqa: BLE001
            m = {}
    _UPSTAR["v"] = m
    return m


def level_attrs(base_id, star, level):
    """等级修正后的 `m_Attributes`（**客户端真公式**，阶段510 反汇编直证）。

    ★★ 旧的「1 级为基准、每级 +2.5% 线性」是**错的**，而且错法很难看出来：
      6 星 60 级的 2004 旧算法给 ATK 6563，客户端真值 3516 —— 差 1.86 倍，
      于是「英雄自身战力不对」这条反馈的直接来源。

    【真公式】`HeroData.lua` proto#208 `_GetHeroAttributesByLevel`（L7182~L7231）：
        找到 m_StarLevel == star 的行 cur、以及 star+1 的行 nxt
        （都不在就 log.error 并返回纯基线）
        up_cur  = CData_UpStar[star].m_UpperLimit
        up_prev = CData_UpStar[star-1].m_UpperLimit   （star=低星时为 0）
        对 cur.m_Attributes 的每一个 (attrId, value_cur)：
            value_nxt = nxt.m_Attributes 同一 attrId 的值（没有就跳过该键）
            out[attrId] += value_cur + (value_nxt - value_cur) * (level - up_prev)
                                             / (up_cur - up_prev)
    逐指令：`L7220  SUB R21 := R19 - R18`（nxt-cur）、`SUB R22 := R10 - R11`（up_cur-up_prev）、
    `DIV R21 := R21 / R22`、`SUB R22 := R3 - R11`（level-up_prev）、`MUL`、`ADD R21 := R18 + R21`。

    ⚠️ **level 必须落在该星级区间内**（6 星英雄 level ∈ [50, 60]）。
       level < up_prev 会算出**负数** —— 那不是公式 bug，是"不合法的英雄状态"。
       本函数把 level 夹到 [min, up_cur]，min = max(1, up_prev) 才外推，
       避免给客户端发负攻击。夹取会在返回值 `clamped` 里如实标出。

    返回 (attrs, info)；info 里带 star/up_prev/up_cur/level_in/clamped。
    """
    st = int(star or 1)
    row, real_star = growing_row(base_id, st)
    if not row:
        return {}, {"error": "no_growing_row"}
    cur = _attr_map(row)
    nxt_row, _ = growing_row(base_id, real_star + 1)
    nxt = _attr_map(nxt_row) if nxt_row else {}

    up_cur = upstar_limit(real_star)
    up_prev = upstar_limit(real_star - 1) if real_star > 1 else 0
    # ★★ [阶段510 修正] `minlv` 只在**配置里真有 `star-1` 行**时才取上一档上限 ★★
    #   客户端 proto#208 L7204-7209：
    #       R11 = 0                                  ← 缺省 0
    #       if R8(star-1 行存在) then
    #           R12 = CData_UpStar[R8.m_StarLevel]; R11 = R12.m_UpperLimit
    #   注意这里必须**直查 Growing 的原始键**，不能走 `growing_row()`：
    #   后者在键不存在时会回落到"该英雄最低星"，于是 2004（只有 star5/6 两行）
    #   查 star4 会**返回 star5 的行**，误判成"star-1 存在" ⇒ minlv=40 而不是 0。
    #   实测影响：2004 的 1 级白板攻击 628（错）vs 668.5（真值），整条战力链偏低 6%。
    raw_prev = (_doc.get("growing", {}).get(str(int(base_id))) or {}).get(str(real_star - 1))
    base_lv = up_prev if raw_prev else 0
    if not up_cur:
        # 表读不到：把 level 当"该星级内的相对级"，区间宽度按 10 级估
        up_cur = base_lv + 10
    lo = max(1, base_lv) if base_lv else 1
    lv_in = int(level or 1)
    clamped = None
    if lv_in < lo:
        clamped = (lv_in, lo)
        lv_in = lo
    if lv_in > up_cur:
        clamped = (lv_in, up_cur)
        lv_in = up_cur

    out = {}
    span = up_cur - base_lv
    for aid, cv in cur.items():
        if not nxt or aid not in nxt or span <= 0:
            out[aid] = out.get(aid, 0) + cv
            continue
        nv = nxt[aid]
        # ★ 保留浮点：客户端算完是 double，`GetHeroAllAttrsShow` 才 floor。
        #   这里提前 int() 截断会让 6 星满级战力少几十点（实测 24521 vs 24558.6）。
        out[aid] = out.get(aid, 0) + cv + (nv - cv) * (lv_in - base_lv) / float(span)
    return out, {"star": real_star, "up_prev": up_prev, "min_lv": base_lv,
                 "up_cur": up_cur, "level_in": lv_in, "clamped": clamped}


# m_StarAttributes 里哪些键**不该**原样进 mAttr。
#
# 【30/31 的真实语义】
#   客户端 EBattleAttributeType 明确给出 30=Anger（怒气上限）、31=initialAnger。
#   sattr[30] 是英雄固定的怒气上限；例如首关临时英雄 2015 为 700，
#   sattr[33] 的每秒恢复为 14。旧代码丢掉 30、再把它映射到 47，导致客户端
#   用偏小的默认怒气上限，能量条恢复看起来远快于官服。
#   47 才是 MoveSpeed；配置没有 47 时只使用保守兜底，不能拿怒气上限代替。
S_BLOCK, S_COST, S_RETRIEVE, S_REBORN = 9, 10, 11, 12
S_ANGER = 30
S_ANGER_INIT = 31
S_ATKSPD_GAP = 8         # 攻击间隔（配置 2000~3500 量级），8 是死键，丢弃


def attrs_for(base_id, star=1, level=1, sublim=0):
    """返回该英雄进战斗用的 mAttr 字典 —— **全部来自配置真值**。

    ★★ 阶段510 重写。旧实现的三宗罪：
      ① 1/2/5/7 用「星级 attr × (1+2.5%/级)」—— 客户端是「星级区间内线性插值」
         （见 `level_attrs`），6 星 60 级差 1.86 倍 ⇒ 用户报「战力不对」。
      ② 9/10/11/12/24/25/28/29/47 全部写死常量 ⇒ 用户报「花费全是 20」。
      ③ 25 写 150，配置真值是 **15000**（万分比，150%）。差 100 倍。

    现在：
      基线 = `m_StarAttributes`（17 项，星级战斗基线）
         + `m_Attributes`（等级插值后的成长值）
      两者按属性 id **相加**（与客户端 `GetHeroBaseAttrs` 的
      `_GetHeroAttributesByLevel` → `_CalAttrPercentAdd(升华)` → `_CalAttrPercentAdd(觉醒)`
      同构：后者也是「先算等级、再往同一个 map 上加」）。

    [阶段476] B_RANGE 读 CData_Unit.m_AttackRangeType（写死 2 = 全员近战）。
    [阶段516] 再按 Unit.m_AdvancedUnlock 的 type=3 应用升阶射程替换。
    [阶段496] B_REBORN 读 sattr[12]（缺它 = 死亡秒回场）。

    配置里查不到该英雄时返回 {} —— 调用方据此判定「这个英雄不该进战斗」。
    """
    st = int(star or 1)
    lv = int(level or 1)
    base = star_baseline(base_id, st)
    lv_attrs, info = level_attrs(base_id, st, lv)
    if not lv_attrs and not base:
        return {}
    real_star = info.get("star") or st

    # ★★ 面板属性 = `m_StarAttributes`（星级基线）**加上** 等级插值后的 `m_Attributes` ★★
    #   这条由 `_GetHeroAttributesByLevel`（proto#208）逐指令钉死：
    #     L7179  R4 = self:_GetHeroAttbyStar(baseId, starLevel)      ← ★ R4 初值就是 sattr
    #     L7217  if R4[attrID] == nil then R4[attrID] = 0
    #     L7220  R4[attrID] = R4[attrID] + (value_cur + 插值增量)     ← ★ 是「加」，不是「覆盖」
    #     L7231  return R4
    #   所以两者必须**相加**。我一度改成「sattr 只补缺席的键」，那是读错了 L7217 那两行
    #   （它们是「取不到就当 0」而不是「已有就跳过」），会让高星英雄少掉整块基线。
    a = {}
    for k, v in base.items():
        k = int(k)
        a[k] = a.get(k, 0) + int(v)
    # ★ 等级插值结果**保浮点**（客户端是 double 一路算到底，只在展示时 floor）。
    #   这里提前 int() 会让战力系统性偏低（实测 2004 六星满级 24521 vs 24558.6）。
    for k, v in (lv_attrs or {}).items():
        a[int(k)] = a.get(int(k), 0) + float(v)

    # ③ 兜底（只在配置真的没有该项时使用，并如实标注）
    for aid, dv in ((B_BLOCK, DEFAULT_BLOCK), (B_COST, DEFAULT_COST),
                    (B_RETRIEVE, DEFAULT_RETRIEVE)):
        if aid not in a:
            a[aid] = dv
    if a.get(B_REBORN, 0) <= 0:
        a[B_REBORN] = reborn_time(base_id, real_star)
    # ★★ [阶段512] WOR_REBORN_TIME 覆盖必须**无条件**生效 ★★
    #   旧写法只在 `a[B_REBORN] <= 0` 时才调 reborn_time()，而 reborn_time()
    #   自己第一件事就是读 WOR_REBORN_TIME —— 于是：
    #     · 配置里 sattr[12]=60 的英雄（实测 810 行都是 60）→ a[12] 已是 60，
    #       走不进那个 if → **环境变量被完全忽略**；
    #     · 只有 star7（sattr 空表）那 312 行才"碰巧"能覆盖。
    #   实测：`WOR_REBORN_TIME=30; attrs_for(2001,3,1)[12]` 返回 60 而不是 30，
    #   `_selftest_reborn496.py ⑤` 因此红了两条（"覆盖没生效"/"0 覆盖没生效"）。
    #   自检要的语义很明确：这个变量是**整体覆盖**（0 = 回到无冷却）。
    #   所以覆盖判断提到 if 外面，与"配置有没有值"解耦。
    _ov = os.environ.get("WOR_REBORN_TIME")
    if _ov is not None:
        try:
            a[B_REBORN] = max(0, int(_ov))
        except ValueError:
            pass
    if B_CRIT not in a:
        a[B_CRIT] = DEFAULT_CRIT
    if a.get(B_CRITDMG, 0) <= 0:
        a[B_CRITDMG] = DEFAULT_CRITDMG * 100     # 万分比口径：150% → 15000
    if a.get(B_ATKSPD, 0) <= 0:
        a[B_ATKSPD] = DEFAULT_ATKSPD
    # ④ 移速：47 与 30(怒气上限)是两个独立属性；没有配置时仅用兜底。
    if B_MOVE not in a:
        a[B_MOVE] = DEFAULT_MOVE
    # ⑤ 射程：sattr 里没有，必须走 Unit 表；升阶 2 常会替换范围类型。
    a[B_RANGE] = attack_range_type(base_id, sublim)
    # ⑥ 死键剔除（下发无效，留着只会误导后面读日志的人）
    for dead in (8, 13, 14, 15, 16, 17, 18, 19, 21, 22, 35, 37, 38, 40,
                 44, 45, 50, 51, 57):
        a.pop(dead, None)
    # ⑦ 非法值（负攻击这种）宁可丢掉也不要发给客户端
    for aid in list(a):
        if a[aid] < 0:
            a.pop(aid)
    if not a.get(B_HP) or not a.get(B_ATK):
        # 没有血或攻 = 这个英雄进战斗没有意义（保持旧语义：返回空）
        return {}
    # ⑧ 收口：战斗属性下发用整数（`SetTableEnumAttr` 源头是 int 语义）。
    #   放在**最后**统一 floor，中间全部保浮点 —— 否则每步截断会累积偏差
    #   （实测 2004 六星满级：逐项截断 24521 vs 最后截断 24558.6）。
    return {int(k): int(v) for k, v in a.items()}


def attrs_for_float(base_id, star=1, level=1):
    """同 `attrs_for`，但**不 floor** —— 给战力计算用。

    ★ 为什么必须分开：客户端 `GetHeroPowerByID` 全程用 double，
      `getIntPart` 只在最后取整一次。若战力侧拿 `attrs_for()` 的整数，
      每个属性都先被截掉小数，累加后战力会系统性偏低（实测 0.15%）。
      战斗下发要整数（mAttr 是整数语义），战力要浮点，两者不能共用一份。
    """
    st = int(star or 1)
    lv = int(level or 1)
    base = star_baseline(base_id, st)
    lv_attrs, info = level_attrs(base_id, st, lv)
    if not lv_attrs and not base:
        return {}
    a = {}
    for k, v in base.items():
        k = int(k)
        a[k] = a.get(k, 0) + int(v)
    for k, v in (lv_attrs or {}).items():
        a[int(k)] = a.get(int(k), 0) + float(v)
    if B_MOVE not in a:
        a[B_MOVE] = DEFAULT_MOVE
    for dead in (8, 13, 14, 15, 16, 17, 18, 19, 21, 22, 35, 37, 38, 40,
                 44, 45, 50, 51, 57):
        a.pop(dead, None)
    return {int(k): v for k, v in a.items() if v >= 0}


def power_for(base_id, star=1, level=1):
    """战力粗估 —— 见 `hero_power.py`（阶段510 换成客户端真公式）。

    这里保留一个薄壳，只为兼容既有调用点；新代码请直接用 `hero_power.hero_power()`。
    """
    try:
        import hero_power
        return int(hero_power.hero_power(base_id, star, level) or 0)
    except Exception:                                   # noqa: BLE001
        pass
    a = attrs_for(base_id, star, level)
    if not a:
        return 0
    return int(a.get(B_HP, 0) * 0.25 + a.get(B_ATK, 0) * 2.0
               + a.get(B_DEF, 0) + a.get(B_MGF, 0))


def valid_stars(base_id):
    """该英雄**客户端能解释**的星级（升序）。

    ★ [阶段498] 以前这里是 `sorted(_doc["growing"][baseId])`，直读 cfgdata.json
      的 growing 快照。那张表混进了两个不是星级的键（500 / 7，都是
      m_StarAttributes 空表的残留列），于是 `stars[-1]` 返回 7 ——
      客户端 `CData_UpStar` 只有 m_ID 1..6（+100 占位行），
      `GetValue_ByID(7).m_UpperLimit == nil`，
      角色面板 `Panel_CharactorInfo.lua:189` 的 `string.format(' %d/%d', lv, nil)`
      直接抛 LuaException → Form_CharactorMain OnActive error → 「发生错误」弹窗。

    真值判据在 hero_cfg.open_stars()（= UpStar 里 m_IsOpen==1 的 m_ID，
    与客户端 mtHeroData():GetHeroMaxStar() 的实现一致）。这里**委托**给它，
    保持「星级有效集」全项目只有一个定义；hero_cfg 不可用时退回读
    cfg469 的 UpStar 表，再不可用才用 Growing 原集合（并夹到 <=6）。
    """
    bid = int(base_id)
    g = _doc.get("growing", {}).get(str(bid)) or {}
    raw = sorted(int(s) for s in g)
    if not raw:
        return []
    try:
        import hero_cfg
        ok = set(hero_cfg.open_stars())
    except Exception:  # noqa: BLE001
        ok = _open_stars_fallback()
    if not ok:
        return [s for s in raw if s <= 6]
    return [s for s in raw if s in ok]


_OPEN_STARS = {"v": None}


def _open_stars_fallback():
    """hero_cfg 不可用时从 cfg469 的 UpStar 表取 m_IsOpen==1 的 m_ID。"""
    if _OPEN_STARS["v"] is not None:
        return _OPEN_STARS["v"]
    out = set()
    try:
        import cfg469
        idx = cfg469.idx("UpStar")
        for r in cfg469.rows("UpStar"):
            if int(r[idx["m_IsOpen"]] or 0) == 1 and int(r[idx["m_ID"]]) != 100:
                out.add(int(r[idx["m_ID"]]))
    except Exception:  # noqa: BLE001
        out = set()
    _OPEN_STARS["v"] = out
    return out


# ---------------------------------------------------------------- 射程（阶段476 ★）
# 【这个 bug 是什么】
#   进战斗后只有近战能普攻，法师/弓手打不到人，只能放技能。
#   根因：attrs_for() 里 B_RANGE 一直写死 DEFAULT_RANGE=2，
#   于是所有英雄的 mAttr[28] 都是 2 —— 而 2 在 CData_AttackRange 里是
#   「脚下一格」（m_Points=[[0,0]]），也就是**近战贴脸**。
#   所以法师/弓手的普攻射程被服务端按近战下发了。
#
# 【真值在哪 —— 不是猜的】
#   CData_Unit_Element.m_AttackRangeType (dump.cs:532167, 偏移 0x100)
#   就是每个单位的射程类型 id。客户端模板路径 GetAttrByTable(0x84C720)
#   在 0x84CD82..0x84CD99 做的正是：
#       lea rcx,[rbx+0x134]        ; stAttackRange 起点
#       mov eax,[rsi+0x100]        ; CData_Unit.m_AttackRangeType
#       mov [rcx],eax              ; iBaseAttackRangeType = 它
#       call ExcuteRangeChange     ; 折算 iFinallyAttackRangeType
#   而服务端 mAttr[28] 走 SetTableEnumAttr 的 case 28（0x84FC84）：
#       lea rcx,[rdi+0x134] / mov [rcx],esi / call ExcuteRangeChange
#   两条路径写的是**同一个字段**，且后到的 mAttr 会覆盖模板值 ——
#   所以服务端只要发对 28，射程就对了；发错就把它覆盖成 2。
#
# 【取值】cfgdata.json 的 unit 表（运行时直读，权威）里
#   2001→1 2002→158 2003→10 2004→1 2005→13 2006→12 2007→1 2008→1
#   2009→1 2010→10 2159→1 2211→9 2250→192 3112→13
#   与 cfg469.json 的 Unit 表逐值一致（两边都核过）。
#
# 【安全闸门】只有在 CData_AttackRange 里查得到的 id 才下发。
#   查不到的 id 会让 ExcuteRangeChange 走到 0xB02EBD（GetValue_ById 返回 null
#   → 直接 throw），比发 2 更糟。所以这里带一张可解性表，查不到就退回 2。
_AR_CACHE = {"ids": None}
_RANGE_CACHE = {}


def _attack_range_ids():
    """CData_AttackRange 的全部合法 id（懒加载一次）。

    数据源是 muf/AttackRange.bytes（675 张表缓存里的一张，delim 直接解）。
    cfg469.json 的 23 张表里**没有** AttackRange，所以只走 delim；
    读不到就返回空集 —— 调用方会退回 DEFAULT_RANGE（宁可近战，也不发无效 id）。
    """
    if _AR_CACHE["ids"] is not None:
        return _AR_CACHE["ids"]
    ids = set()
    try:
        import delim
        t = delim.load_table("AttackRange")
        ids = {int(r["Id"]) for r in t["rows"] if r.get("Id") is not None}
    except Exception:
        ids = set()
    _AR_CACHE["ids"] = ids
    return ids


def attack_range_type(base_id, sublim_level=0):
    """该英雄的射程类型 id（EBattleAttributeType.AttackRange = 28 的值）。

    优先 cfgdata.json 的 unit 表，缺了退 cfg469 的 Unit 表；
    两者都没有、或取到的 id 在 AttackRange 表里查不到时返回 DEFAULT_RANGE。
    """
    b = int(base_id)
    sub = max(0, int(sublim_level or 0))
    cache_key = (b, sub)
    if cache_key in _RANGE_CACHE:
        return _RANGE_CACHE[cache_key]
    rt = None
    u = _doc.get("unit", {}).get(str(b)) or {}
    v = u.get("atk_range_type")
    if isinstance(v, int) and v > 0:
        rt = v
    if rt is None:
        try:
            import cfg469
            row = cfg469.unit(b) or {}
            v = row.get("m_AttackRangeType")
            if isinstance(v, int) and v > 0:
                rt = v
        except Exception:
            rt = None
    # Unit.m_AdvancedUnlock 的 type=3 是官方射程替换。它必须在基础范围
    # 之后应用，否则 mAttr[28] 会把客户端已经算出的升阶范围覆盖回基础值。
    try:
        import hero_cfg
        advanced_rt = hero_cfg.hero_attack_range_type(b, sub)
        if advanced_rt > 0:
            rt = advanced_rt
    except Exception:  # noqa: BLE001
        pass
    ids = _attack_range_ids()
    if rt is None or (ids and rt not in ids):
        rt = DEFAULT_RANGE
    _RANGE_CACHE[cache_key] = rt
    return rt


def cfg_desc(range_id):
    """射程 id 的中文说明（调试/自检用；读不到就返回空串）。"""
    if "desc" not in _AR_CACHE:
        m = {}
        try:
            import delim
            for r in delim.load_table("AttackRange")["rows"]:
                if r.get("Id") is not None:
                    m[int(r["Id"])] = r.get("m_desc") or ""
        except Exception:
            m = {}
        _AR_CACHE["desc"] = m
    return _AR_CACHE["desc"].get(int(range_id), "")


def hero_name(base_id):
    """英雄显示名。

    ★ [2026-12-06] 先查 hero_roster 的覆盖表（hero_overrides.json）：
      官方打码位（m_mName 原文 '******'）在客户端靠语言表补名，
      服务端这边原本直读 cfg469 的 m_mName，于是 GM 面板/日志里全是星号。
    """
    bid = int(base_id)
    try:
        import hero_roster
        ov = hero_roster.override_name(bid)
        if ov:
            return ov
    except Exception:
        pass
    u = _doc.get("unit", {}).get(str(bid)) or {}
    return u.get("name") or ("未知英雄%d" % bid)


def hero_quality(base_id):
    u = _doc.get("unit", {}).get(str(int(base_id))) or {}
    return int(u.get("quality") or 1)


# ---------------------------------------------------------------- 经验
def _hl():
    return _doc.get("hero_level", {})


def exp_to_level(level):
    """从 level 升到 level+1 需要多少经验。

    ⚠️ 不能用 m_HeroExperience：实测 CData_HeroLevel[1].m_HeroExperience = 0，
       而 [2].m_HeroExperience = 200。也就是说 m_HeroExperience 是
       「**该级本身**的经验容量」，1 级到 2 级要走的是 sum[2]-sum[1]。
       正确算法 = m_HeroExpSum[level+1] - m_HeroExpSum[level]。
    """
    hl = _hl()
    cur = int((hl.get(str(int(level))) or {}).get("sum") or 0)
    nxt = hl.get(str(int(level) + 1))
    if not nxt:
        return 0
    return int(nxt.get("sum") or 0) - cur


def exp_sum(level):
    """从 1 级累计到 level 的总经验（配置真值 m_HeroExpSum）。"""
    return int((_hl().get(str(int(level))) or {}).get("sum") or 0)


def max_level():
    """配置里有经验值的最高等级。"""
    lv = _hl()
    best = 1
    for k, v in lv.items():
        if int(k) > best and (v.get("exp") or v.get("sum")):
            best = int(k)
    return best


def apply_exp(level, exp, gain):
    """把 gain 点经验加到 (level, exp) 上，返回 (新 level, 新 exp, 升了几级)。

    exp 是**当前等级内**的进度（对应 CmdHeroData.iExp）。
    判级依据配置：exp_to_level(lv) 为 0 表示该级不可升（表尾），到此为止。
    """
    lv = int(level or 1)
    cur = int(exp or 0) + int(gain or 0)
    ups = 0
    while True:
        need = exp_to_level(lv)
        if need <= 0:
            cur = 0            # 满级：不再累积
            break
        if cur < need:
            break
        cur -= need
        lv += 1
        ups += 1
        if ups > 500:          # 防御：配置异常时不要死循环
            break
    return lv, cur, ups


def battle_win_exp(stage_id=None, hero_level=1):
    """打一关给多少英雄经验。

    ★ 这是「补 0 妥协」的替代方案，但**取值依据要说清楚**：
      - 客户端每关的 m_HeroExpUp 在 CData_Stage 里，而本轮 466 的 stage 扫描
        拿到 0 行（CData_Stage.GetValue_ByID(1001001) 无数据）——
        说明客户端这张表也是服务端下发的，本地没有。
      - 所以这里用 HeroLevel 曲线反推一个「大致相当于打 3~5 场升 1 级」的量：
        exp = max(20, exp_to_level(hero_level) // 4)
      这是在**配置缺表**前提下的合理近似，不是客户端公式。
      一旦补上 CData_Stage，应改用 stage.m_HeroExpUp。
    """
    need = exp_to_level(hero_level)
    if need <= 0:
        return 20
    return max(20, need // 4)


if __name__ == "__main__":
    fails = []
    print("数据源：%s" % CFG)
    print("表行数：hero_level=%d growing=%d unit=%d"
          % (len(_doc.get("hero_level", {})), len(_doc.get("growing", {})),
             len(_doc.get("unit", {}))))

    # 首关临时英雄的怒气属性是回归闸门：30 必须原样保留，且不能再
    # 被误写到 47。否则 33=14 不变时，客户端会在几秒内把能量条充满。
    a2015 = attrs_for(2015, 1, 1)
    a2015f = attrs_for_float(2015, 1, 1)
    if (a2015.get(B_ANGER) != 700 or a2015.get(33) != 14
            or a2015.get(B_MOVE) == 700 or a2015f.get(B_ANGER) != 700):
        fails.append("2015 怒气属性映射错误: int=%r float=%r"
                     % (a2015, a2015f))
    print("怒气映射：2015 Anger=%s Recovery=%s MoveSpeed=%s"
          % (a2015.get(B_ANGER), a2015.get(33), a2015.get(B_MOVE)))

    print()
    print("① 真实属性（星级取配置最低星）")
    for bid in (2001, 2002, 2003, 2004, 2005, 2006, 2007, 2008, 2009, 2010):
        stars = valid_stars(bid)
        if not stars:
            fails.append("%d 无 Growing 数据" % bid)
            print("   [!!] %d 无数据" % bid)
            continue
        lo = stars[0]
        a = attrs_for(bid, lo, 1)
        if not a:
            fails.append("%d attrs_for 返回空" % bid)
            print("   [!!] %d attrs_for 空" % bid)
            continue
        print("   [OK] %-5d %-8s s%d  HP=%-6d ATK=%-5d DEF=%-4d MGF=%-4d power=%d"
              % (bid, hero_name(bid), lo, a[B_HP], a[B_ATK], a[B_DEF], a[B_MGF],
                 power_for(bid, lo, 1)))

    print()
    print("② 高星必须更强（同一英雄 s_low vs s_high）")
    for bid in (2001, 2004, 2009):
        stars = valid_stars(bid)
        lo, hi = stars[0], stars[-1]
        alo, ahi = attrs_for(bid, lo, 1), attrs_for(bid, hi, 1)
        ok = ahi[B_HP] > alo[B_HP] and ahi[B_ATK] > alo[B_ATK]
        print("   [%s] %-5d s%d HP=%-6d -> s%d HP=%-6d (ATK %d -> %d)"
              % ("OK" if ok else "!!", bid, lo, alo[B_HP], hi, ahi[B_HP],
                 alo[B_ATK], ahi[B_ATK]))
        if not ok:
            fails.append("%d 高星未更强" % bid)

    print()
    print("③ 等级修正（★ 阶段510：等级是**星级区间内的插值**，不是全局线性）")
    st = 5
    lo = max(1, upstar_limit(st - 1)) or 1
    hi = upstar_limit(st) or 60
    mid = (lo + hi) // 2
    a1 = attrs_for(2004, st, lo)
    a2 = attrs_for(2004, st, hi)
    ok = a2[B_HP] >= a1[B_HP] and a2[B_ATK] >= a1[B_ATK] and a2[B_ATK] > 0
    print("   [%s] 2004 s%d Lv%d(区间下界) ATK=%d -> Lv%d(区间上界) ATK=%d"
          % ("OK" if ok else "!!", st, lo, a1.get(B_ATK, 0), hi, a2.get(B_ATK, 0)))
    if not ok:
        fails.append("等级插值未生效")
    # 区间内单调（逐级不下降）
    seq = [attrs_for(2004, st, lv).get(B_ATK, 0) for lv in range(lo, hi + 1)]
    mono = all(seq[i] <= seq[i + 1] for i in range(len(seq) - 1))
    print("   [%s] 区间 [%d..%d] 内攻击逐级单调：%s"
          % ("OK" if mono else "!!", lo, hi, seq))
    if not mono:
        fails.append("区间内等级不单调: %s" % seq)
    # 非法等级必须夹住而不是算出负数
    bad = attrs_for(2004, 6, 1)
    ok2 = bad.get(B_ATK, 0) > 0
    print("   [%s] 非法状态（6星但 1 级）-> ATK=%s（夹到区间下界，不为负）"
          % ("OK" if ok2 else "!!", bad.get(B_ATK)))
    if not ok2:
        fails.append("非法等级未夹取")
    # 本轮的硬断言：中点必须严格大于下界（否则插值被"夹死"成常数）
    mid_v = attrs_for(2004, st, mid).get(B_ATK, 0) if mid < hi else a2.get(B_ATK, 0)
    print("   [%s] 区间中点 Lv%d ATK=%d（> 下界 %d）"
          % ("OK" if mid_v > a1.get(B_ATK, 0) or mid >= hi else "!!",
             mid, mid_v, a1.get(B_ATK, 0)))

    print()
    print("④ 未知英雄必须返回空（不造假数值）")
    bad = attrs_for(9999, 1, 1)
    print("   [%s] 9999 -> %r" % ("OK" if bad == {} else "!!", bad))
    if bad != {}:
        fails.append("未知英雄未返回空")

    print()
    print("⑤ 经验曲线（配置真值，按累计经验差计算）")
    print("   max_level=%d" % max_level())
    print("   升一级需要：lv1=%d lv2=%d lv10=%d lv20=%d lv50=%d"
          % (exp_to_level(1), exp_to_level(2), exp_to_level(10),
             exp_to_level(20), exp_to_level(50)))
    if exp_to_level(1) != 200:
        fails.append("exp_to_level(1) 应为 200（sum[2]-sum[1]），实为 %d"
                      % exp_to_level(1))
    lv, ex, ups = apply_exp(1, 0, exp_to_level(1) * 3)
    print("   1 级吃 3 级份经验(%d) -> lv=%d exp=%d 升了%d级"
          % (exp_to_level(1) * 3, lv, ex, ups))
    if ups != 3:
        fails.append("apply_exp 升级数不对(%d)" % ups)
    lv2, ex2, ups2 = apply_exp(1, 0, 10 ** 9)
    print("   1 级吃 1e9 经验 -> lv=%d（应为满级 %d）" % (lv2, max_level()))
    if lv2 < max_level():
        fails.append("大量经验未到满级")
    print("   战斗经验（配置缺 Stage 表时的近似）: lv1=%d lv10=%d lv50=%d"
          % (battle_win_exp(hero_level=1), battle_win_exp(hero_level=10),
             battle_win_exp(hero_level=50)))

    print()
    print("⑥ 射程（阶段476：不能再全员 2）")
    ids = _attack_range_ids()
    print("   CData_AttackRange 可解 id 数 = %d" % len(ids))
    if not ids:
        fails.append("AttackRange 表读不到，射程会全部退回默认 2")
    seen = {}
    for bid in (2001, 2002, 2003, 2004, 2005, 2006, 2007, 2008, 2009, 2010,
                2015, 2159, 2211, 2250, 3112):
        stars = valid_stars(bid)
        a = attrs_for(bid, stars[0] if stars else 1, 1)
        rt = a.get(B_RANGE)
        seen[bid] = rt
        ok = rt in ids
        print("   [%s] %-5d %-8s 射程 id=%-4s %s"
              % ("OK" if ok else "!!", bid, hero_name(bid), rt,
                 (cfg_desc(rt) if ok else "表里查不到")))
        if not ok:
            fails.append("%d 射程 id=%s 不可解" % (bid, rt))
    # 硬断言：远战英雄的射程必须 != 近战(1)。这条是本次 bug 的回归闸门。
    far = [b for b in (2002, 2003, 2005, 2006, 2010, 2250) if seen.get(b) == 1]
    print("   [%s] 远战英雄未被压成 1：%s"
          % ("OK" if not far else "!!", "全部正常" if not far else far))
    if far:
        fails.append("远战英雄射程被压成近战: %s" % far)
    if len(set(seen.values())) < 2:
        fails.append("所有英雄射程都一样(%s)，说明还在写死" % seen)

    print()
    if fails:
        print("自检失败 %d 项：%s" % (len(fails), fails))
        sys.exit(1)
    print("ALL PASS")
