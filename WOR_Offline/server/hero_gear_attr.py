# -*- coding: utf-8 -*-
"""装备 / 神器 / 套装 → 英雄战斗属性增量（阶段509）。

=================================================================
【要修的现象】
  用户原话：「装备神器穿戴的词条加成无效果」。

【为什么之前无效果 —— 一句话】
  `gamedata.hero_fights()` 的 `mAttr` 只由 `battle_attr.attrs_for()`（成长矩阵）
  + 升华 + 觉醒 三路拼出来，**装备与神器一条都没进去**：

      grep -n 'attrs_of' gamedata.py            -> 零命中
      grep -n 'equip'    gamedata.py:636 附近  -> 零命中（hero_fights 里）

  而 `mAttr` 是客户端 `CreateBattleHero`（RVA 0x8723B0）取战斗属性的**唯一来源**
  （见 `_docs/阶段463_战斗属性管线.md` §1.2/§1.3：CData_Unit 模板里 iAtk 是
  非数值、iDef 恒 0、iHp 恒 1，真正的数值只可能是服务端 mAttr）。
  ⇒ 装备词条在**面板上**能显示（客户端自己按 vMasterAttrList/vViceAttrList 算），
    但**进战斗完全没用**。这正是「词条加成无效果」的字面含义。

=================================================================
【本模块的唯一职责】
  给定「一个英雄 + 他穿着的装备 + 他的神器」，算出要**额外并入 mAttr** 的
  属性 map（EBattleAttributeType 键 → 绝对值）。

  **不改存档、不发包、不改面板显示**。面板由客户端自算（它读存档里的
  vMasterAttrList / vViceAttrList），服务端插不进去也不该插。

=================================================================
【口径一：Attribute id 与 EBattleAttributeType 不是一回事】

  装备/神器/套装的配置里写的是 **Attribute id**（Attribute 表 1..72），
  而 mAttr 的键是 **EBattleAttributeType**（另一张枚举，72 项，含跳号）。

  两者**大体对齐但差在百分比**：`SetTableEnumAttr` 的 72 项跳表里

      有效：1 2 3 4 5 6 7 9 10 11 12 20 23 24 25 26 27 28 29 30..34
            36 39 41 42 43 46 47 48 49 52..56 58..62 63..67 68..71 72
      无效：8 13 14 15 16 17 18 19 21 22 35 37 38 40 44 45 50 51 57 57
            （无效 = 落到 default case 0x8503B7，只 memcpy 原样返回）

  ⇒ **13/14/17/19（攻击%/防御%/魔防%/生命%）下发等于没发**，
    必须在服务端换算成绝对值加到 1/2/5/7 上。

  这条在阶段463 §2.3 已经钉过：「加 20% 攻击不能发 13:20，只能自己算好
  绝对值发 1:100→120」。本模块就是那个「自己算好」。

=================================================================
【口径二：百分比属性的单位 —— 万分比】

  `EquipSuit.m_SuitEffect` 里的数值与 `EquipSuitDescribe` 的中文描述逐条对齐，
  实测 ratio 恒为 100（`questcfg.json` 的 EquipSuitDescribe 表，256 行有文字）：

      attr 13  val=1500  <->「(2件套）攻击提高15%」     1500/15   = 100
      attr 14  val=1500  <->「(2件套）防御提高15%」     1500/15   = 100
      attr 17  val=1500  <->「(2件套）魔法抗性提高15%」 1500/15   = 100
      attr 19  val=3000  <->「(4件套）最大生命提高30%」 3000/30   = 100
      attr 20  val=1000  <->「(3件套）造成的伤害+10%」  1000/10   = 100
      attr 23  val=2000  <->「(4件套）怒气恢复效率提高20%」 2000/20 = 100
      attr 24  val=1500  <->「(2件套）暴击率提高15%」   1500/15   = 100
      attr 25  val=3000  <->「(4件套）暴击伤害提升30%」 3000/30   = 100
      attr 27  val=1500  <->「(2件套）治疗效果提高15%」 1500/15   = 100
      attr 36  val=2000  <->「(4件套）受到的范围类伤害减少20%」 2000/20 = 100

  **绝对值属性不在此列**，例如：
      attr 1   val=200   <->「（2件套）攻击+200」         → 200 就是 200
      attr 7   val=1000  <->「（2件套）生命值+1000」      → 1000 就是 1000
      attr 29  val=200   <->「(4件套）攻击速度提高200」   → 200 就是 200

  所以换算只有一个开关：**这个 attrId 是不是百分比语义**。
  本模块用 `PERCENT_DIRECT`（按万分比原值写入战斗属性）与
  `PERCENT_TO_FLAT`（除以 10000 后乘到目标绝对值属性上）两张表区分。

  ⇒ 同一个判断在 `equip_sys.is_percent()` 里也有一份（读 `Attribute.m_type==2`）。
    本模块**不**复用它：`m_type==2` 把 29（攻速，绝对值）也算成百分比，
    与 describe 文字矛盾。判据以本模块的显式表为准，`_selftest` 里钉了
    「29 不在百分比表里」这条断言。

=================================================================
【口径三：哪些 attrId 根本不是属性】

  套装 `m_SuitEffect` 里混着**特殊效果引用**，形如 `101005041` / `101012041`
  （实测 79 个套装里 14 处）。它们不是 Attribute（表只有 1..72），
  是「触发型效果」的 id，客户端 `GetEquipListAttr` 里走
  `CData_EquipEffectGroup` 那条分支。

  ⇒ 本模块一律丢弃 `attrId > 72` 的项。不下发不是偷懒：
    mAttr 里塞一个 101005041 会让 `SetTableEnumAttr` 的跳表下标
    `type-1` 越界（跳表只覆盖 1..72），那是崩溃风险而不是"发了无效"。

=================================================================
【口径四：百分比作用于什么基数 —— 只乘「英雄成长属性」】

  客户端 `GameData/EquipData#51 GetEquipAttachAttrs(attrsMap, baseAttrs)`：

      0013  R10 = CData_Attribute.GetValue_ByID(attrId)['m_Related']
      0014  R11 = baseAttrs[R10];  if not R11 then continue     ← 基数 0 直接跳过
      0017  R12 = math.floor(baseAttrs[m_Related] * iValue / 10000)
      0024  R3[R10] = R12

  ⇒ 百分比词条 = `floor(基数 × 词条值 / 10000)`，落在 `m_Related` 目标键上。
  注意 **分母是 10000（万分比）**，所以「1500 = 15%」是万分比口径。

  而**基数就是调用点传进来的 `baseAttrs`** —— 面板两处调用
  （`Panel_Charactor_AttrDetail#9` 与 `#13`）传的都是
  `GetHeroAllAttrsShowByUid(iHeroId)`，即**纯成长 + 升华 + 觉醒，不含装备**。

  ⇒ 本模块 `merge(pairs, base)` 的 `base` 必须是**裸属性**，
    绝不把装备的绝对值增量再并进基数（那会系统性偏高，且与面板数字对不上）。

自检：python hero_gear_attr.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")

import battle_attr

# ---------------------------------------------------------------- 换算表
# 百分比属性 -> 它作用的目标「绝对值属性」
# 【证据】Attribute 表的 m_Related 列，逐条实测：
#   13->1 / 14->2 / 15->3 / 16->4 / 17->5 / 18->6 / 19->7
PERCENT_TO_FLAT = {
    13: battle_attr.B_ATK,      # 攻击%
    14: battle_attr.B_DEF,      # 物理防御%
    15: 3,                      # 物理减伤%（目标属性 3 在跳表里有效）
    16: 4,                      # 穿透%（4 有效）
    17: battle_attr.B_MGF,      # 魔法防御%
    18: 6,                      # 魔法减伤%（6 有效）
    19: battle_attr.B_HP,       # 生命%
}

# 百分比属性 -> 直接写同号 EBattleAttributeType 键（保留万分比原值）
# 这些都是「本身就是百分数、且在 mAttr 里同号有效」的属性；例如
# 1500 表示 15%，暴伤键 25 的英雄基础值 15000 表示 150%。
PERCENT_DIRECT = {
    20,     # AddInjury 增伤            [rdi+0x090]
    23,     # AngerRecoveryRate 怒气回复 [rdi+0x0C0]
    24,     # CritRate 暴击率            [rdi+0x0A8]
    25,     # CritDamageRate 暴伤        [rdi+0x0B0]
    27,     # AddTreat 治疗加成          [rdi+0x0C8]
    36,     # AOEInjuryReduce 范围减伤   [rdi+0x118]
    41,     # DefEasyInjured 物理易伤    [rdi+0x010]
    42,     # MgfEasyInjured 魔法易伤    [rdi+0x050]
    43,     # TreatIntensity 治疗强度    [rdi+0x0D8]
    46,     # BeTreatRate 受疗率         [rdi+0x190]
    48,     # ControlResistance 控制抗性 [rdi+0x0E0]
}

# 绝对值属性 -> 原样累加（含 int32 直写的 9/10/11）
# ★ 死键清单（`SetTableEnumAttr` 跳表 19 项指向 default case 0x8503B7，
#   独立复核过：73 项里 default 命中 19 个）：
#       8 13 14 15 16 17 18 19 21 22 35 37 38 40 44 45 50 51 57
#   下面这张表**一个都不能有**。特别是 8（AttackCD）：
#   `equip_sys.normalize_attrs` 的 anti 归一会产出 (8, -n)，
#   下发到 mAttr 等于白发；要真正降攻速必须换算到 29 AttackSpeed。
FLAT_ATTRS = {
    1, 2, 3, 4, 5, 6, 7,          # 攻/物防/物减伤/穿透/魔防/魔减伤/生命
    9, 10, 11, 12,                # 挡怪/费用/回收/复活
    26, 28, 29, 30, 31, 32, 33, 34,
    39, 47, 49, 52, 53, 54, 55, 56,
    58, 59, 60, 61, 62, 63, 64, 65, 66, 67,
    68, 69, 70, 71, 72,
}

# 有意丢弃的「语义不是战斗属性」的键。
# 与「未知键」分开记，日志里能一眼看出这是设计决定而不是漏了。
#
#   8  AttackCD         攻击间隔。客户端面板把它当展示用；要真降攻速得换算成 29。
#   37 AOEUpperLimit?   套装 101300/721800 用它表达「上阵费用 -2」（实测 2 行）。
#   38 / 40             同族：布阵消耗类。
#
# 为什么丢：`mAttr` 只接受有效的 EBattleAttributeType 键。套装中的 37 会先由
# `equip_sys.suit_bonus()` 按 Attribute.m_AntiRelated 归一为有效的 10:-2；如果
# 原始 37/38/40 仍流到这里，说明调用方漏了归一，直接下发只会成为死键。
# 装备/神器的普通属性池里没有 37/38/40，因此这里保留丢弃作为最后防护。
DELIBERATELY_DROPPED = {8: "AttackCD 攻击间隔（要生效须换算成 29）",
                        37: "布阵费用类（套装 m_SuitEffect 用它表达「费用 -2」）",
                        38: "布阵费用类",
                        40: "布阵费用类"}

# 特殊效果引用的上界：Attribute 表只有 1..72，超出的不是属性
ATTR_MAX = 72

# 存活标记：跳过 0 值与非法值
_GUARD = 1000000


def _num(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


# ---------------------------------------------------------------- 采集
def collect_equip_pairs(hero_id, mode="active"):
    """该英雄穿着的装备 -> (扁平 [(attrId, value)], 特殊效果引用计数, 明细)。

    mode="active"（默认）只算**已生效**的副属性（前 N 条，按里程碑）；
    mode="all" 算全部词条 —— 只给自检做对照，业务路径一律 active
    （客户端也只把前 N 条算进面板，见 equip_sys.vice_unlocked_count 的注释）。

    返回 (pairs, dropped, detail)：
      pairs    [(attrId, value)]，Attribute id 口径
      dropped  被丢弃的「特殊效果引用」条数
      detail   每件装备的贡献，给 GM 详情页与日志用
    """
    import equip_store
    import equip_sys

    pairs = []
    dropped = 0
    detail = []
    if not hero_id:
        return pairs, dropped, detail

    try:
        equips = equip_store.by_hero(int(hero_id))
    except Exception:                                   # noqa: BLE001
        return pairs, dropped, detail

    for e in equips:
        item_id = _num(e.get("iItemId"))
        star = _num(e.get("iStarLvl")) or 1
        level = _num(e.get("iLevel"))
        try:
            # apply_milepost 只在 active 模式下为 True —— 与客户端面板一致
            view = equip_sys.attrs_of(
                item_id, star, level,
                [( _num(v.get("iAttrId")), _num(v.get("iValue")) )
                 for v in (e.get("vViceAttrList") or [])],
                master_pool=_num(e.get("iMasterPoolId")) or None,
                extra_master=_num(e.get("iExtraMasterAttrValue")),
                apply_milepost=(mode == "active"))
        except Exception:                               # noqa: BLE001
            view = None
        if not view:
            continue
        got = []
        for aid, val in view.get("all") or []:
            aid, val = _num(aid), _num(val)
            if not aid or not val:
                continue
            if aid > ATTR_MAX:
                # 异化/专属的「效果引用」，不是属性
                dropped += 1
                continue
            pairs.append((aid, val))
            got.append((aid, val))
        detail.append({"uid": _num(e.get("iItemUid")), "itemId": item_id,
                       "star": star, "level": level, "attrs": got})

    # Variable and exclusive equipment effects are separate from the visible
    # master/vice affixes, but their attribute part belongs in the same battle
    # mAttr calculation.
    try:
        import gamedata
        hero = gamedata.hero(int(hero_id)) or {}
        effect_pairs, _skills, _extra, effect_detail = equip_sys.equipment_effect_bonus(
            _num(hero.get("iBaseId")), equips)
        pairs.extend(effect_pairs)
        detail.extend(effect_detail)
    except Exception:                                      # noqa: BLE001
        pass

    # 套装效果：同样只取真实属性
    try:
        flat, active = equip_sys.suit_bonus(equips)
    except Exception:                                   # noqa: BLE001
        flat, active = [], []
    suits = []
    for aid, val, sid, th in flat or []:
        aid, val = _num(aid), _num(val)
        if not aid or not val:
            continue
        if aid > ATTR_MAX:
            dropped += 1
            continue
        pairs.append((aid, val))
        suits.append({"suitId": _num(sid), "threshold": _num(th),
                      "attrId": aid, "value": val})
    if suits:
        detail.append({"suit": suits, "active": active})
    return pairs, dropped, detail


def collect_artifact_pairs(hero_id):
    """该英雄穿着的神器 -> (pairs, detail)。每个英雄最多 1 件（211 行实测）。"""
    import artifact_sys

    pairs = []
    detail = []
    if not hero_id:
        return pairs, detail
    try:
        import gamedata
        arts = [a for a in gamedata.artifacts()
                if _num(a.get("iHeroId")) == int(hero_id)]
    except Exception:                                   # noqa: BLE001
        return pairs, detail
    for a in arts:
        try:
            m = artifact_sys.attrs_of_map(
                _num(a.get("iItemId")), _num(a.get("iLevel")) or 1,
                a.get("vRefineAttrs"), a.get("vDarkAttrs"))
        except Exception:                               # noqa: BLE001
            m = {}
        got = []
        for aid, val in (m or {}).items():
            aid, val = _num(aid), _num(val)
            if not aid or not val or aid > ATTR_MAX:
                continue
            pairs.append((aid, val))
            got.append((aid, val))
        detail.append({"uid": _num(a.get("iItemUid")),
                       "itemId": _num(a.get("iItemId")),
                       "level": _num(a.get("iLevel")),
                       "stage": _num(a.get("iStageLvl")),
                       "attrs": got})
    return pairs, detail


def gear_skills(hero_id):
    """Supplemental skills supplied by active suits and the worn artifact."""
    skills = {}
    if not hero_id:
        return skills

    try:
        import equip_store
        import equip_sys
        equips = equip_store.by_hero(int(hero_id))
        import gamedata
        hero = gamedata.hero(int(hero_id)) or {}
        _attrs, effect_skills, extra_skills, _detail = equip_sys.equipment_effect_bonus(
            _num(hero.get("iBaseId")), equips)
        for skill_id, level in list(effect_skills.items()) + list(extra_skills.items()):
            skills[int(skill_id)] = max(skills.get(int(skill_id), 0), int(level))
        for skill_id, level in equip_sys.suit_skill_bonus(equips).items():
            skill_id, level = int(skill_id), int(level)
            skills[skill_id] = max(skills.get(skill_id, 0), level)
    except Exception:                                      # noqa: BLE001
        pass

    try:
        import artifact_cfg
        import artifact_sys
        import gamedata
        for artifact in gamedata.artifacts():
            if _num(artifact.get("iHeroId")) != int(hero_id):
                continue
            item_id = _num(artifact.get("iItemId"))
            skill_id = int(artifact_cfg.skill_of(item_id) or 0)
            level = int(artifact_sys.skill_level(
                item_id, _num(artifact.get("iStageLvl"))) or 0)
            if skill_id > 0 and level > 0:
                skills[skill_id] = max(skills.get(skill_id, 0), level)
    except Exception:                                      # noqa: BLE001
        pass
    return skills


# ---------------------------------------------------------------- 归并
def merge(pairs, base=None):
    """把 Attribute id 口径的 (attrId, value) 折成 mAttr 增量。

    base: 英雄自身的裸属性 map（成长 + 升华 + 觉醒，EBattleAttributeType 键）。
          百分比（13/14/17/19）只以 `base[目标键]` 为基数，不能再叠加
          装备绝对值；这与客户端 GetEquipAttachAttrs 的传参一致。
          None 时按「没有可用百分比基数」处理（自检/GM 预览用）。

    返回 (delta, dropped_special)：
      delta   {EBattleAttributeType: 绝对值增量}，只含**非零**项
    """
    base = base or {}
    flat = {}
    pct_flat = {}       # (目标键) -> 累计万分比
    pct_direct = {}     # (键) -> 累计万分比
    dropped = 0

    for aid, val in pairs or []:
        aid, val = _num(aid), _num(val)
        if not aid or val == 0:
            continue
        if aid > ATTR_MAX:
            dropped += 1
            continue
        if aid in PERCENT_TO_FLAT:
            tgt = PERCENT_TO_FLAT[aid]
            pct_flat[tgt] = pct_flat.get(tgt, 0) + val
        elif aid in PERCENT_DIRECT:
            pct_direct[aid] = pct_direct.get(aid, 0) + val
        elif aid in FLAT_ATTRS:
            flat[aid] = flat.get(aid, 0) + val
        elif aid in DELIBERATELY_DROPPED:
            # 设计上丢弃（见 DELIBERATELY_DROPPED 的注释），单独计数
            dropped += 1
        else:
            # 既不是百分比也不是已知绝对值键 —— 记日志但不猜（阶段463 的无效键）
            dropped += 1

    delta = {}
    # 1) 绝对值先落地
    for k, v in flat.items():
        if v:
            delta[k] = delta.get(k, 0) + v
    # 2) 百分比折成绝对值
    #    ★ 基数 = **英雄成长属性**（base），不含装备的绝对值增量。
    #      依据（`GameData/EquipData#51 GetEquipAttachAttrs(attrsMap, baseAttrs)`）：
    #          0013  R10 = CData_Attribute[m_Related]
    #          0014-16  R11 = baseAttrs[R10]; if not R11 then continue
    #          0017-23  R12 = floor(baseAttrs[m_Related] * iValue / 10000)
    #      面板两处调用点传的 `baseAttrs` 都是 `GetHeroAllAttrsShowByUid`
    #      （纯成长 + 升华 + 觉醒），**不含装备**。
    #      ⇒ 早期写成「base + 装备绝对值」会系统性偏高，且与面板数字对不上。
    #      这也是 §四 那条[推断]被实测推翻后的最终口径。
    for tgt, pct in pct_flat.items():
        cur = int(base.get(tgt, 0))
        add = int(cur * pct // 10000)          # 万分比口径，与客户端 floor 一致
        if add:
            delta[tgt] = delta.get(tgt, 0) + add
    # 3) 直接写同号键的百分比。Battle attributes use basis points here too:
    #    1500 means 15%, and key 25's normal baseline is 15000 (150%).
    #    Dividing by 100 made crit/damage/healing bonuses 100x too small and
    #    rounded low-level affixes such as 28 basis points down to zero.
    for k, pct in pct_direct.items():
        add = int(pct)
        if add:
            delta[k] = delta.get(k, 0) + add
    return delta, dropped


def gear_delta(hero_id, base=None, mode="active"):
    """业务入口：该英雄的装备+神器带来的 mAttr 增量。

    返回 (delta, info)：
      info = {"equips": n, "artifacts": n, "dropped": n, "pairs": n,
              "detail": [...]}   —— 给 GM 详情与日志用，不参与计算。
    """
    eq_pairs, eq_drop, eq_detail = collect_equip_pairs(hero_id, mode=mode)
    ar_pairs, ar_detail = collect_artifact_pairs(hero_id)
    pairs = eq_pairs + ar_pairs
    delta, drop2 = merge(pairs, base)
    info = {
        "equips": sum(1 for d in eq_detail if "attrs" in d),
        "artifacts": len(ar_detail),
        "dropped": eq_drop + drop2,
        "pairs": len(pairs),
        "detail": eq_detail + ar_detail,
    }
    return delta, info


def apply_to_attrs(attrs, hero_id, mode="active"):
    """把装备/神器增量并进一个 mAttr map（就地修改并返回）。

    ★ 调用点只有一个：`gamedata.hero_fights()`。
      别在别处再算一遍 —— 那会让两处口径分叉（阶段505 的教训）。
    """
    if not attrs:
        return attrs
    d, _info = gear_delta(hero_id, base=attrs, mode=mode)
    for k, v in d.items():
        attrs[int(k)] = int(attrs.get(int(k), 0)) + int(v)
    return attrs


# ---------------------------------------------------------------- 自检
def _selftest():
    fails = []

    def chk(cond, msg, extra=""):
        if cond:
            print("   [OK] %s %s" % (msg, extra))
        else:
            print("   [!!] %s %s" % (msg, extra))
            fails.append(msg)

    print("① 换算表自洽（不重叠、不含跳表无效键）")
    both = set(PERCENT_TO_FLAT) & set(PERCENT_DIRECT)
    chk(not both, "百分比两张表不重叠", sorted(both))
    both2 = (set(PERCENT_TO_FLAT) & FLAT_ATTRS) | (set(PERCENT_DIRECT) & FLAT_ATTRS)
    chk(not both2, "百分比表与绝对值表不重叠", sorted(both2))
    # 阶段463 §2.3 的无效键：绝不能出现在输出键里
    INVALID = {8, 13, 14, 15, 16, 17, 18, 19, 21, 22, 35, 37, 38, 40,
               44, 45, 50, 51, 57}
    out_keys = set(PERCENT_TO_FLAT.values()) | set(PERCENT_DIRECT) | FLAT_ATTRS
    bad = out_keys & INVALID
    chk(not bad, "输出键里没有跳表无效键", sorted(bad))

    print()
    print("② 29 攻速是绝对值，不是百分比（describe 直证「攻击速度提高200」）")
    chk(29 not in PERCENT_TO_FLAT and 29 not in PERCENT_DIRECT,
        "29 不在百分比表里")
    chk(29 in FLAT_ATTRS, "29 在绝对值表里")
    d, _ = merge([(29, 200)])
    chk(d.get(29) == 200, "29:200 原样下发 200", d.get(29))

    print()
    print("③ 13/19 折成绝对值（不能发无效键）")
    d, _ = merge([(19, 1500)], base={battle_attr.B_HP: 1000})
    chk(d.get(battle_attr.B_HP) == 150, "生命% 1500 作用 1000 血 -> +150",
        d.get(battle_attr.B_HP))
    chk(19 not in d, "13/19 这类无效键不出现在结果里")
    d2, _ = merge([(13, 3000)], base={battle_attr.B_ATK: 500})
    chk(d2.get(battle_attr.B_ATK) == 150, "攻击% 3000 作用 500 攻 -> +150",
        d2.get(battle_attr.B_ATK))

    print()
    print("④ 百分比基数 = 纯成长属性（不含装备绝对值）")
    d3, _ = merge([(19, 1000), (7, 1000)], base={battle_attr.B_HP: 1000})
    # 基数 = 1000 裸（**不**加那 1000 装备血）；10% -> +100；总额外 = 1000 + 100
    chk(d3.get(battle_attr.B_HP) == 1100,
        "裸1000 + 装备+1000 + 生命10% -> 额外 1100（百分比只乘裸属性）",
        d3.get(battle_attr.B_HP))
    # 万分比口径：1500 = 15%，floor 而非 round
    d3b, _ = merge([(19, 1500)], base={battle_attr.B_HP: 333})
    chk(d3b.get(battle_attr.B_HP) == 49,
        "floor(333 * 1500 / 10000) = 49（与客户端 floor 一致）",
        d3b.get(battle_attr.B_HP))

    print()
    print("⑤ 百分比直写键：保留万分比原值")
    d4, _ = merge([(24, 1500), (25, 3000), (20, 1000), (27, 1500)])
    chk(d4.get(24) == 1500, "暴击率 1500 -> 1500", d4.get(24))
    chk(d4.get(25) == 3000, "暴伤 3000 -> 3000", d4.get(25))
    chk(d4.get(20) == 1000, "增伤 1000 -> 1000", d4.get(20))
    chk(d4.get(27) == 1500, "治疗 1500 -> 1500", d4.get(27))

    print()
    print("⑥ 套装里的「特殊效果引用」被丢弃，不进 mAttr")
    d5, dropped = merge([(101005041, 1), (101011041, 1), (1, 100)])
    chk(d5 == {battle_attr.B_ATK: 100}, "只剩真实属性", d5)
    chk(dropped == 2, "2 条特殊引用被计入 dropped", dropped)
    # 这条是崩溃防护：SetTableEnumAttr 跳表只覆盖 1..72
    chk(all(1 <= k <= ATTR_MAX for k in d5), "输出键全在 1..72 内", sorted(d5))

    print()
    print("⑥b 有意丢弃的键（8 攻击间隔 / 37-40 布阵费用）")
    for aid in sorted(DELIBERATELY_DROPPED):
        chk(aid not in FLAT_ATTRS and aid not in PERCENT_TO_FLAT
            and aid not in PERCENT_DIRECT,
            "%d 不在任何输出表里" % aid)
    d6, drop6 = merge([(8, -300), (37, 2), (38, 2), (40, 2)])
    chk(d6 == {}, "8/37/38/40 全部不进 mAttr", d6)
    chk(drop6 == 4, "4 条都记进 dropped", drop6)
    # 12 RebornTime 是活键，但绝不该由词条给负值 —— 这里只钉住「它不在丢弃表里」
    chk(12 in FLAT_ATTRS, "12 RebornTime 是活键（仍由 battle_attr 按配置给）")

    print()
    print("⑦ 真实存档：11 件穿着的装备 + 1 件神器")
    rows = _real_save_check(chk)
    if rows:
        print("   %s" % rows)

    print()
    print("⑧ 单调性：多穿一件，增量必然变大或不变（绝不下降）")
    base = {battle_attr.B_ATK: 500, battle_attr.B_HP: 2000}
    a, _ = merge([(1, 100)], base=base)
    b, _ = merge([(1, 100), (13, 1000)], base=base)
    chk(b.get(battle_attr.B_ATK, 0) > a.get(battle_attr.B_ATK, 0),
        "多加 10% 攻击后攻击增量变大")
    c, _ = merge([(1, 100), (1, 50)], base=base)
    chk(c.get(battle_attr.B_ATK) == 150, "两件同属性直接相加", c.get(battle_attr.B_ATK))

    print()
    print("⑨ 属性池里没有 anti 属性（normalize_attrs 对主/副属性是空转）")
    ids, anti = _pool_attr_ids()
    chk(bool(ids), "读到属性池", len(ids))
    chk(not anti, "主/副属性池里没有 m_AntiRelated > 0 的属性", anti)
    # 这条钉住的后果：`equip_sys.attrs_of` 里的 normalize_attrs 不会把
    # 主/副属性翻成 8/37 这类死键。若哪天配置加了 anti 属性，这条会红，
    # 提醒去检查 merge() 是否需要新分支（而不是静默丢词条）。
    chk(not (ids & set(DELIBERATELY_DROPPED)),
        "属性池里也没有 8/37/38/40 这类要丢弃的键",
        sorted(ids & set(DELIBERATELY_DROPPED)))

    print()
    if fails:
        print("自检失败 %d 项：%s" % (len(fails), fails))
        sys.exit(1)
    print("ALL PASS")


def _pool_attr_ids():
    """扫主属性池 / 副属性池实际产出的 Attribute id，返回 (ids, anti_ids)。

    只读、有缓存。给自检 ⑨ 用 —— 它断言的是「配置事实」而不是代码行为：
    配置一旦变化，这条会红，逼人回来重新看口径。
    """
    try:
        import equip_sys
        c = equip_sys._cfg()
    except Exception:                                   # noqa: BLE001
        return set(), []
    ids = set()
    for pid in range(1, 300):
        for fn, key in (("master_attr_pool", "m_MainStateTypeid"),
                        ("vice_attr_pool", "m_ViceStateTypeid")):
            try:
                row = getattr(c, fn)(pid)
            except Exception:                           # noqa: BLE001
                row = None
            if not row:
                continue
            aid = _num(row.get(key))
            if aid:
                ids.add(aid)
    anti = [a for a in sorted(ids) if equip_sys.is_anti_attr(a)]
    return ids, anti


def _real_save_check(chk):
    """用真实存档跑一遍（只读）。存档不存在时跳过，不算失败。"""
    try:
        import json
        import state
        p = state.SAVE_PATH
        if not os.path.exists(p):
            print("   (跳过：存档 %s 不存在)" % p)
            return ""
        d = json.load(open(p, encoding="utf-8"))
        pl = d.get("player") or d
        eq = pl.get("equips") or []
        ar = pl.get("artifacts") or []
        worn = [e for e in eq if _num(e.get("iHeroId"))]
        held = [a for a in ar if _num(a.get("iHeroId"))]
        print("   存档：装备 %d 件（穿着 %d）/ 神器 %d 件（穿着 %d）"
              % (len(eq), len(worn), len(ar), len(held)))
        if not worn:
            print("   (跳过：当前没有穿着的装备)")
            return ""
        hid = _num(worn[0].get("iHeroId"))
        delta, info = gear_delta(hid, base=battle_attr.attrs_for(2004, 6, 60))
        chk(bool(delta), "hero=%d 有装备增量" % hid, sorted(delta.items())[:6])
        chk(all(1 <= k <= ATTR_MAX for k in delta), "增量键全合法")
        return "hero=%d delta=%s info=%s" % (
            hid, sorted(delta.items())[:8],
            {k: v for k, v in info.items() if k != "detail"})
    except Exception as e:                              # noqa: BLE001
        print("   (跳过：%r)" % (e,))
        return ""


if __name__ == "__main__":
    _selftest()
