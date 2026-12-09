# -*- coding: utf-8 -*-
"""英雄战力 —— 客户端真公式（阶段510）。

=================================================================
【为什么要有这个模块】

用户反馈原话：「而且英雄自身战力也不对」。

旧实现 `battle_attr.power_for()` 是一句自造的线性加权：

    p = HP*0.25 + ATK*2 + DEF + MGF

它与客户端**没有任何关系**。而客户端自己的战力来自
`GameData/HeroData/HeroDataEx_Power.lua` 的 `GetHeroPowerByID`（模块 196，
proto#7，L153~L210）。两套公式并存 ⇒ 列表里的战力与英雄详情面板里的战力
永远对不上，玩家一眼就能看出「战力不对」。

=================================================================
【客户端公式（逐指令反汇编，见 `_docs/equip/dis_196.txt`）】

`GetHeroPowerByID(baseId, level, starLevel, sublimLevel, awakeningLv,
                  skillLvs, skinId, extraAttrs, equipList, artifactUid)`：

    L315  R12 = GetHeroBaseAttrs(baseId, 1)                     ← 1 级基准，**未进求和**
    L316  R13 = GetHeroSkills(baseId, star, skillLvs)
    L317  R14 = HerodevelopPower(baseId, R12, level, star, sublim, awaken)
    L319  R15 = GetSkinAttr(skinId)
    L320  R16,R17,R18 = GetEquipListAttr(baseId, equipList)
    L321  R19,R20     = GetArtifactAttrById(artifactUid)
    L323~L345  R8 = {} ; R8 += R15 ; R8 += R16 ; R8 += R19       ← 皮肤+装备+神器 同 map 相加
    L350  R21 = 0
    L351  if R8 非空:
    L352      R22 = GetHeroAwakenedFlagByNum(awaken)
    L353      R23 = GetHeroBaseAttrs(baseId, level, star, sublim, R22)
    L354      R24 = GetHeroAttrPower(baseId, R23, R8)
    L354      R21 = R21 + R24
    L359  R22,R23 = GetHeroAllSkills(baseId, sublim, awaken, true, equipList, artifactUid)
    L360  R24,R25 = GetSkillPower(baseId, R22, R13, R23)
    L362  return getIntPart( (R14 + R21 + R24) * (1 + R25/10000) )

⇒ 战力 = ( 养成战力 + 属性战力 + 技能战力 ) × (1 + 技能系数/10000)

## `GetHeroAttrPower`（proto#8，L219~L312）

    R9  = m_Profession ; R10 = m_Quality
    R11 = CommonConfig["vBasicBlast"] → {attrId: 基线值}        （参数串 "a,b;c,d;"）
    L460~L475  对每个 (attrId, attrValue) in attrs:
                   R2[attrId] = attrValue - (R11[attrId] or 0)      ← **先减基线**
    L468~L481  对每个 attrId（第二遍，用减完的值）:
                   cfg  = CData_Attribute[attrId]
                   occ  = cfg.m_OccCorrect[Profession2Index[profession]]
                   R8  += attrValue * cfg.m_CombatCoef / 100 * occ[1] / 100
    L487~L491  R13 = CData_HeroCombat[level].m_AttributeCombat 里 [i][0]==quality 的 [i][1] / 10000
    L498~L503  R15 = CData_Advanced[(profession*10000 + quality*100 + sublim)].m_Combat / 10000
    L508~L516  R17 = CData_UpStarCombat[quality].m_StarCombat 里 [i][0]==starLevel 的 [i][1] / 10000
    L522~L526  R19 = CData_Awakening[baseId, awaken].m_Combat / 10000
    L530       return R8 * (1 + R13 + R15 + R17 + R19)

注意 `m_Combat` / `m_AttributeCombat` 是**万分比**（÷10000），而属性项的
`m_CombatCoef` 是**百分比**（÷100）。

=================================================================
【本模块的边界】

· 只算「战力这一个数」，不参与战斗属性下发（那是 `battle_attr` / `hero_gear_attr`）。
· 装备/神器属性走 `hero_gear_attr.collect_equip_pairs/collect_artifact_pairs`
  —— 与战斗 mAttr 用**同一份**数据源，避免「面板一个数、战斗另一个数」。
· 配置缺表时该项按 0 计入并**记入 `missing`**，绝不造假数值。
· 与客户端仍有已知差异（已在 `LIMITS` 里写明），不假装一致。

自检：python hero_power.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")

import battle_attr
import hero_cfg

PCT = 100              # m_CombatCoef 的分母
COMBAT_FULL = 10000    # m_Combat / m_AttributeCombat 的分母

# 客户端 `Profession2Index`：`Unit.m_Profession` → `m_OccCorrect` 的**0 基下标**。
# 【证据】chunk51 L1216-1230 全局表实测 {1:0, 2:1, 4:2, 8:3, 16:4, 32:5, 64:6, 128:7, 256:8}。
#   注意职业值是**2 的幂**（1/2/4/8/16/32），不是 1..6 —— 这点很容易踩。
PROF2IDX = {1: 0, 2: 1, 4: 2, 8: 3, 16: 4, 32: 5, 64: 6, 128: 7, 256: 8}

# `GetAttrUpperLimit`（chunk191 proto#301，upvalue 闭包）：
#     if attrId == AttackCritID then return AttackCritMax end
# 实测 AttackCritID=24（暴击率）、AttackCritMax=10000。
# 其余属性返回 nil ⇒ 服务端用 0 表示「不夹上限」，语义等价。
UPPER_LIMIT = {24: 10000}


def profession_index(prof):
    """兼容旧签名：把职业值映射成 0 基下标。"""
    p = int(prof or 1)
    if p in PROF2IDX:
        return PROF2IDX[p]
    idx = 0
    while p > 1:
        p >>= 1
        idx += 1
    return idx


_BASIC_BLAST = {"v": None}


def basic_blast():
    """CommonConfig["vBasicBlast"] → {attrId: 基线值}。

    客户端 `GetHeroAttrPower` 的第一件事就是「每个属性先减去这个基线」。
    基线是「1 级白板」的量，减掉之后战力只反映**成长**。

    读不到时返回 {} —— 那会让战力系统性偏高（多算了基线那部分），
    所以调用方必须把这一项记进 `missing`。
    """
    if _BASIC_BLAST["v"] is not None:
        return _BASIC_BLAST["v"]
    m = {}
    try:
        import delim
        t = delim.load_table("CommonConfig")
        for r in t["rows"]:
            # ★ 键名是 `Config`（不是 m_Config）。实测 718 行里唯一命中：
            #   {'m_Paramter': '25,15000;', 'Config': 'vBasicBlast'}
            if str(r.get("Config") or r.get("m_Config") or "") == "vBasicBlast":
                m = _parse_pairs(r.get("m_Paramter"))
                break
    except Exception:                                   # noqa: BLE001
        m = {}
    _BASIC_BLAST["v"] = m
    return m


def _parse_pairs(s):
    """"a,b;c,d;" → {a: b, c: d}（与客户端 splitArrToNumber 同口径）。"""
    out = {}
    if not s:
        return out
    for seg in str(s).split(";"):
        seg = seg.strip()
        if not seg:
            continue
        parts = seg.replace(",", " ").split()
        if len(parts) < 2:
            continue
        try:
            out[int(parts[0])] = int(float(parts[1]))
        except (TypeError, ValueError):
            continue
    return out


_ATTR = {"v": None}


def attr_row(attr_id):
    """CData_Attribute 的一行（含 m_CombatCoef / m_OccCorrect）。"""
    if _ATTR["v"] is None:
        m = {}
        try:
            for r in hero_cfg._rows("Attribute"):
                m[int(r.get("m_ID"))] = r
        except Exception:                               # noqa: BLE001
            m = {}
        if not m:
            try:
                import equip_cfg
                for k, v in (equip_cfg.attribute() or {}).items():
                    m[int(k)] = v
            except Exception:                           # noqa: BLE001
                m = {}
        _ATTR["v"] = m
    return _ATTR["v"].get(int(attr_id)) or {}


def _occ_correct(row, prof):
    """取 `m_OccCorrect` 里该职业那一档的值。

    ★★ [阶段510 修正] `m_OccCorrect` 是 **0 基下标**，不是「按键查」★★

    客户端 `Profession2Index` 是一张 `{职业: 下标}` 表，而下标值是 **0..8**：
        {1:0, 2:1, 4:2, 8:3, 16:4, 32:5, 64:6, 128:7, 256:8}
    （`Unit.m_Profession` 用的是 2 的幂：1/2/4/8/16/32，不是 1..6！）

    而 `Attribute.m_OccCorrect` 在表里是 9 个 `[2^k, 值]` pair，按 2 的幂升序排。

    ⇒ 正确取法 = **按 2 的幂升序排序后取第 pidx 个**（0 基），
      不是「找 pair[0] == pidx」。

    我第一版按「键 == pidx」查，后果是 `Wizard(prof=8 → pidx=3)` 去找
    `pair[0]==3` —— 表里根本没有键 3（键是 1/2/4/8/…），于是整项 skip，
    该职业英雄的战力直接崩成 0。取证子代理实测 2130 从 0 修正到 21111。
    """
    oc = row.get("m_OccCorrect") or []
    pidx = PROF2IDX.get(int(prof or 1))
    if pidx is None:
        # 兜底：按 2 的幂推下标（Unit 的职业值是 2 的幂）
        p = int(prof or 1)
        pidx = 0
        while p > 1:
            p >>= 1
            pidx += 1
    try:
        ordered = sorted((int(x[0]), int(x[1])) for x in oc)
    except (TypeError, ValueError, IndexError):
        return 0
    if 0 <= pidx < len(ordered):
        return ordered[pidx][1]
    return 0


_HERO_COMBAT = {"v": None}


def hero_combat_coef(level, quality):
    """CData_HeroCombat[level].m_AttributeCombat 里 [i][0]==quality 的 [i][1] / 10000。"""
    if _HERO_COMBAT["v"] is None:
        m = {}
        try:
            for r in hero_cfg._rows("HeroCombat"):
                m[int(r.get("Level") or 0)] = r.get("m_AttributeCombat") or []
        except Exception:                               # noqa: BLE001
            m = {}
        _HERO_COMBAT["v"] = m
    rows = _HERO_COMBAT["v"].get(int(level or 1)) or []
    for pair in rows:
        try:
            if int(pair[0]) == int(quality):
                return int(pair[1]) / float(COMBAT_FULL)
        except (TypeError, ValueError, IndexError):
            continue
    return 0.0


_ADV = {"v": None}


def advanced_coef(base_id, quality, sublim):
    """CData_Advanced[profession*10000 + quality*100 + sublim].m_Combat / 10000。

    客户端：`R16 = R9*10000 + R10*100 + R5`（profession, quality, sublimLevel），
    再 `CData_Advanced.GetValue_ByID(R16).m_Combat / 10000`。
    """
    if _ADV["v"] is None:
        m = {}
        try:
            for r in hero_cfg._rows("Advanced"):
                m[int(r.get("ID") or 0)] = int(r.get("m_Combat") or 0)
        except Exception:                               # noqa: BLE001
            m = {}
        _ADV["v"] = m
    u = battle_attr_unit(base_id)
    prof = int(u.get("profession") or 1)
    key = prof * 10000 + int(quality or 1) * 100 + int(sublim or 0)
    v = _ADV["v"].get(key)
    if v is None:
        return 0.0, False
    return int(v) / float(COMBAT_FULL), True


def battle_attr_unit(base_id):
    """Unit 表行（cfgdata.json 的 unit，含 profession / quality / base_speed）。"""
    return (battle_attr._doc.get("unit", {}).get(str(int(base_id))) or {})


_UPSTAR_COMBAT = {"v": None}


def upstar_coef(quality, star):
    """CData_UpStarCombat[quality].m_StarCombat 里 [i][0]==star 的 [i][1] / 10000。"""
    if _UPSTAR_COMBAT["v"] is None:
        m = {}
        try:
            for r in hero_cfg._rows("UpStarCombat"):
                m[int(r.get("Quality") or 0)] = r.get("m_StarCombat") or []
        except Exception:                               # noqa: BLE001
            m = {}
        _UPSTAR_COMBAT["v"] = m
    rows = _UPSTAR_COMBAT["v"].get(int(quality or 1)) or []
    for pair in rows:
        try:
            if int(pair[0]) == int(star):
                return int(pair[1]) / float(COMBAT_FULL)
        except (TypeError, ValueError, IndexError):
            continue
    return 0.0


_AWAKE_COMBAT = {"v": None}


def awakening_coef(base_id, awaken):
    """CData_Awakening[baseId, awakeningId].m_Combat / 10000。"""
    if _AWAKE_COMBAT["v"] is None:
        m = {}
        try:
            for r in hero_cfg._rows("Awakening"):
                b, a = r.get("HeroID"), r.get("AwakeningID")
                if b is None or a is None:
                    continue
                m[(int(b), int(a))] = int(r.get("m_Combat") or 0)
        except Exception:                               # noqa: BLE001
            m = {}
        _AWAKE_COMBAT["v"] = m
    v = _AWAKE_COMBAT["v"].get((int(base_id), int(awaken or 0)))
    return int(v) / float(COMBAT_FULL) if v is not None else 0.0


def attr_power(base_id, hero_attrs, extra_attrs):
    """`GetHeroAttrPower`（模块 196 proto#9，L317~L348）—— **额外属性**折算的战力。

    ★★ 这个函数与 `develop_power` 用的是**两套完全不同的系数表** ★★
      这是第一版写错的地方（我一开始以为两者都用 `Attribute.m_CombatCoef`）。

      · `develop_power`（养成战力）用 `CData_Attribute.m_CombatCoef` + `m_OccCorrect`
      · `attr_power`  （额外战力）用 **`CData_EquipCombat[baseId].m_AttributeCombat`**

    逐指令（`python _lua.py dis 196 9`）：

        L636  R5 = CData_EquipCombat.GetValue_ByID(baseId)      ← ★ 按 baseId 取整行
        L637  if not attrs or not heroAttrs or not R5 then return 0
        L638  for attrId, attrValue in pairs(extraAttrs):
        L640      cfg = CData_Attribute.GetValue_ByID(attrId)
        L642      for i = 1, #R5.m_AttributeCombat:
        L643          id = m_AttributeCombat[i][0]              ← 注意：**1 基**（Lua table）
        L644          if id == attrId or id == cfg.m_Related then
        L645              upper = GetAttrUpperLimit(id)
        L646              maxValue = upper
        L648              if upper then maxValue = min(maxValue, upper - heroAttrs[id])
        L650              if cfg.m_Related > 0 then
        L651                  val = heroAttrs[m_Related] * maxValue / 10000
        L655              else  val = maxValue
        L657              val = val * m_AttributeCombat[i][1] / 10000
        L661      R4 = R4 + val
        L664  return R4

    ⇒ 线性累加（**不乘任何 1+xxxx**），所以它与 `develop_power` 的量纲不同，
      必须按客户端那样「先各自算好、最后相加、再统一乘技能系数」。

    参数：
      hero_attrs  = 英雄**自身**最终属性 map（Attribute id → 值），用于夹上限与百分比基数
      extra_attrs = 装备+皮肤+神器 的属性 map（Attribute id → 值）
    """
    u = battle_attr_unit(base_id)
    if not u:
        return 0.0
    combat = equip_combat_row(base_id)
    if not combat or not hero_attrs or not extra_attrs:
        return 0.0
    total = 0.0
    for aid, aval in (extra_attrs or {}).items():
        aid = int(aid)
        cfg = attr_row(aid)
        if not cfg:
            continue
        related = int(cfg.get("m_Related") or 0)
        for pair in combat:
            try:
                tid = int(pair[0])
                weight = int(pair[1])
            except (TypeError, ValueError, IndexError):
                continue
            if tid != aid and tid != related:
                continue
            upper = attr_upper_limit(tid)
            maxv = int(aval)
            if upper:
                maxv = min(maxv, upper - int(hero_attrs.get(tid, 0) or 0))
            if maxv <= 0:
                continue
            if related > 0:
                # ★ [阶段510 修正] 客户端 L651-654 是
                #     `if base[rel] then add = base[rel]*v/10000 else add = 0`
                #   —— 基数为 0/缺失时 add 是 **0**，不是回落成 v。
                #   我第一版写成回落，会让「没有该基数的属性」凭空生出战力。
                base_val = int(hero_attrs.get(related, 0) or 0)
                val = base_val * maxv / float(COMBAT_FULL) if base_val else 0.0
            else:
                val = float(maxv)
            total += val * weight / float(COMBAT_FULL)
    return total


_EQUIP_COMBAT = {"v": None}


def equip_combat_row(base_id):
    """`CData_EquipCombat[baseId].m_AttributeCombat` —— 按**英雄 baseId** 取，不是按装备。

    实测 374 行，主键就是 baseId（2001/2002/…）。这是「额外属性战力」的权重表，
    与养成战力用的 `Attribute.m_CombatCoef` 是两套。
    """
    if _EQUIP_COMBAT["v"] is None:
        m = {}
        try:
            for r in hero_cfg._rows("EquipCombat"):
                m[int(r.get("ID") or 0)] = r.get("m_AttributeCombat") or []
        except Exception:                               # noqa: BLE001
            m = {}
        _EQUIP_COMBAT["v"] = m
    return _EQUIP_COMBAT["v"].get(int(base_id)) or []


_UPPER = {"v": None}


def attr_upper_limit(attr_id):
    """`GetAttrUpperLimit(attrId)` —— 该属性的硬上限（0 = 不夹）。

    ★★ [阶段510 修正] 它有确切实现，不是「读不到配置」★★

    `HeroData.lua` chunk191 **proto#301**（一个 upvalue 闭包，所以不在方法名表里）：

        if attrId == AttackCritID then return AttackCritMax end
        -- 其余隐式返回 nil

    实测 upvalue：`AttackCritID = 24`（暴击率）、`AttackCritMax = 10000`。

    ⇒ **只有 24 有上限 10000，其余全是 nil**。
      服务端用 0 表示「不夹」与 nil 语义等价，安全。

    ⚠️ 绝不能写成「所有属性都返回 10000」：那把 71 个属性全夹住，
      会让战力**大面积虚低**（取证子代理专门标注过这条）。
    """
    return int(UPPER_LIMIT.get(int(attr_id), 0))


def develop_power(base_id, level=1, star=1, sublim=0, awaken_flag=0):
    """`HerodevelopPower`（模块 196 proto#8，L219~L312）—— **养成战力**。

    ★★ 这是战力数字的**主项**，也是第一版写错最严重的地方 ★★

    逐指令（`python _lua.py dis 196 8`）：

        L446-449  参数默认值：level=1 / quality=m_Quality / sublim=0 / awaken=0
        L451-456  R11 = vBasicBlast（{attrId: 基线}）
        L460-475  ★ **对本函数自己算出来的属性** 逐项减去 vBasicBlast
        L468-481  再逐项：R8 += val * m_CombatCoef / 100 * m_OccCorrect[profIdx][1] / 100
        L487      R13 = HeroCombat[level].m_AttributeCombat 里 [i][0]==quality 的 [i][1] / 10000
        L498      R16 = profession*10000 + quality*100 + sublim
        L500-503  若 CData_Advanced 有 R16 行：R15 = 它的 m_Combat / 10000
        L508-516  R17 = UpStarCombat[quality].m_StarCombat 里 [i][0]==star 的 [i][1] / 10000
        L522-526  若 CData_Awakening[baseId][awaken] 存在：R19 = m_Combat / 10000
        L530      return R8 * (1 + R13 + R15 + R17 + R19)

    ⚠️ **入参属性是 `GetHeroBaseAttrs(baseId, 1)`（1 级白板），不是满级属性**：
       `GetHeroPowerByID` L315 传的是 `GetHeroBaseAttrs(baseId, 1)` ——
       第二个参数是 **level=1**，而 proto#219 的缺省规则是
       「star 为假 ⇒ 用 `heroCfg.m_Quality`」（L7644-7646）。
       所以这里必须传 `star=quality`，**不能传 star=1**：
       2004 的 `Growing[2004][1]` 是哨兵行（`m_Attributes=[[1,99999],...]`），
       用它算会得到离谱数字。但 L353 又用「满级 + 觉醒」的属性去算
       `GetHeroAttrPower` —— 两者是**不同的属性快照**，本模块分开取。

    `awaken_flag` 传的是**位掩码**（存档 iAwakeningFlag），内部转成 awakeningId。
    """
    u = battle_attr_unit(base_id)
    if not u:
        return 0.0
    quality = int(u.get("quality") or 1)
    prof = int(u.get("profession") or 1)
    sub = int(sublim or 0)
    aw = _awaken_id(awaken_flag)
    # ★ 1 级白板属性（客户端 GetHeroBaseAttrs(baseId, 1)，star 缺省 = quality）
    #   用 `attrs_for_float`：客户端全程 double，只在最后 getIntPart。
    attrs = battle_attr.attrs_for_float(base_id, quality, 1) or {}
    if not attrs:
        return 0.0
    blast = basic_blast()
    total = 0.0
    for aid, val in attrs.items():
        aid = int(aid)
        row = attr_row(aid)
        if not row:
            continue
        coef = int(row.get("m_CombatCoef") or 0)
        if not coef:
            continue
        occ = _occ_correct(row, prof)
        if not occ:
            continue
        # ★ 全程 float：客户端是 double，只在最后 getIntPart。
        #   这里写成 int(val) 会每项截掉小数，累加后战力系统性偏低
        #   （实测 2004 六星满级 24514 vs 24558.6）。
        net = float(val) - float(blast.get(aid, 0) or 0)
        total += net * coef / float(PCT) * occ / float(PCT)
    c_lv = hero_combat_coef(level, quality)
    c_adv, _ok = advanced_coef(base_id, quality, sub)
    c_star = upstar_coef(quality, star)
    c_aw = awakening_coef(base_id, aw)
    return total * (1.0 + c_lv + c_adv + c_star + c_aw)


def hero_own_attrs(base_id, star=1, level=1, sublim=0, awaken_flag=0):
    """英雄**自身**最终属性（成长 + 升华 + 觉醒），Attribute id 口径。

    与客户端 `GetHeroBaseAttrs(baseId, level, star, sublim, awakenFlag)` 同构。
    注意它与 `battle_attr.attrs_for()` 的差别：后者是**战斗 mAttr**（EBattleAttributeType
    口径、含 sattr 基线），这里要的是**面板口径**（Attribute id、不含装备）。

    ⚠️ 目前两者在 1/2/5/7 上数值相同（因为 `attrs_for` 用的就是
    `_GetHeroAttributesByLevel` 的插值结果），但**不要因此合并**：
    战斗 mAttr 还要叠 sattr 的 9/10/11/12 等，而面板属性不需要。
    """
    attrs = dict(battle_attr.attrs_for(base_id, star, level) or {})
    if not attrs:
        return {}
    sub = int(sublim or 0)
    if sub > 0:
        battle_attr.apply_development_attrs(attrs, hero_cfg.adv_attrs(base_id, sub))
    if int(awaken_flag or 0) > 0:
        battle_attr.apply_development_attrs(
            attrs, hero_cfg.awakening_attrs(base_id, awaken_flag))
    return attrs


def extra_attrs(hero_id):
    """装备 + 神器 的属性 map（Attribute id → 值），与战斗 mAttr 同一数据源。

    ★ 只取「设备/神器自身产出的词条」，**不做百分比折算**——
      客户端 `GetHeroAttrPower` 会自己按 `m_Related` 与 `heroAttrs[related]` 折算。
      这一点与 `hero_gear_attr.merge()`（战斗 mAttr 用的那条）**不一样**：
      战斗侧要折成绝对值，面板/战力侧要保持原始词条口径。
    """
    if not hero_id:
        return {}
    out = {}
    import hero_gear_attr
    for fn in (hero_gear_attr.collect_equip_pairs,
               hero_gear_attr.collect_artifact_pairs):
        pairs = fn(int(hero_id))[0]
        for aid, val in pairs:
            out[int(aid)] = out.get(int(aid), 0) + int(val)
    for aid, value in account_attrs(hero_id).items():
        out[aid] = out.get(aid, 0) + value
    return out


def account_attrs(hero_id):
    """The same owned-skin and claimed-handbook bonuses used by combat."""
    import gamedata
    import hero_handbook
    import skin_cfg
    hero = gamedata.hero(hero_id) or {}
    base_id = int(hero.get("iBaseId") or 0)
    out = hero_handbook.attribute_bonus(base_id)
    for aid, value in skin_cfg.owned_attribute_bonus(base_id).items():
        out[aid] = out.get(aid, 0) + value
    import pantheon
    for aid, value in pantheon.attribute_bonus().items():
        out[aid] = out.get(aid, 0) + value
    return out


_SKILL = {"v": None}


def skill_coef(skill_id, level=1):
    """`CData_Skill.GetValue_ByIDAndSkillLevel(id, lv).m_PowerBase / m_PowerCoefficient`。

    客户端 `GetSkillPower`（模块 196 proto#11，L387~L465）逐指令：

        L782-788  把 HeroCfg 的 m_HeroSkillLevelupList / m_HeroSkillNotLevelupList
                  各拷一份成数组
        L791-797  for id, lv in pairs(skills)：
                      lv = heroSkillLvs[id] or lv
                      if indexof(可升级列表, id) then        ← 只算「可升级」技能
                          cfg = CData_Skill.GetValue_ByIDAndSkillLevel(id, lv)
                          R5 += cfg.m_PowerBase
                          R6 += cfg.m_PowerCoefficient
        L802-808  可升级列表[1]（主技能）同样累加（若 pairs 里没算过）
        L812-...  不可升级列表同样累加
        return R5, R6

    ⇒ 返回 `(power_base_sum, coefficient_sum)`；后者就是 `GetHeroPowerByID` 里
      最后那个 `(1 + R25/10000)` 的 R25。实测 `Skill` 表 44234 行里
      `m_PowerCoefficient` 有 376 行非零、`m_PowerBase` 全 0。

    读不到返回 (0, 0)。
    """
    if _SKILL["v"] is None:
        m = {}
        try:
            import delim
            t = delim.load_table("Skill")
            # ★ 主键是 `ID` + `SkillLevel` 复合（44234 行 = 技能 × 等级展开）。
            #   不是 `Id`（那是 0 / 不存在），也不是单纯 ID。
            for r in t["rows"]:
                sid = r.get("ID")
                if sid is None:
                    continue
                m[(int(sid), int(r.get("SkillLevel") or 1))] = (
                    int(r.get("m_PowerBase") or 0),
                    int(r.get("m_PowerCoefficient") or 0))
        except Exception:                               # noqa: BLE001
            m = {}
        _SKILL["v"] = m
    return _SKILL["v"].get((int(skill_id or 0), int(level or 1)), (0, 0))


def skill_power(base_id, skill_lvs, sublim=0, awaken_flag=0, hero_id=None):
    """`GetSkillPower` 的服务端复刻。返回 (power_base, coefficient)。

    `skill_lvs` 是存档里的 `mSkillLevel`（{槽位: 等级}）。
    Match unlocked upgrade skills, the main/normal skills, artifact skills,
    and exclusive equipment skills. Never guess a skill id from a set.
    """
    up_ids = hero_cfg.hero_skills(base_id)
    fixed_ids = hero_cfg.hero_skills_fixed(base_id)
    if not up_ids:
        return 0, 0
    levels = {int(k): int(v) for k, v in (skill_lvs or {}).items()}
    normal = fixed_ids[0] if fixed_ids else 0
    hero_levels = {sid: 1 for sid in up_ids}
    # Slot 0 is the ultimate; later slots follow the configured talent list.
    for slot, sid in enumerate(up_ids):
        hero_levels[sid] = min(max(1, levels.get(slot, 1)),
                               hero_cfg.skill_max_level(sid) or 1)
    if normal:
        hero_levels.setdefault(normal, 1)
    owned = None
    if hero_id:
        import gamedata
        owned = {int(h["iBaseId"]) for h in gamedata.heroes()}
    skills = hero_cfg.battle_skills(base_id, sublim, awaken_flag, owned)
    extra_skills = {}
    if hero_id:
        import equip_store
        import equip_sys
        import hero_gear_attr
        for sid, lv in hero_gear_attr.gear_skills(hero_id).items():
            skills[sid] = max(skills.get(sid, 0), lv)
        _attrs, _skills, extra_skills, _detail = equip_sys.equipment_effect_bonus(
            base_id, equip_store.by_hero(hero_id))
    selected = [(sid, hero_levels.get(sid, lv))
                for sid, lv in skills.items() if sid in up_ids]
    selected.append((up_ids[0], hero_levels[up_ids[0]]))
    if normal:
        selected.append((normal, hero_levels.get(normal, 1)))
    # Artifact skills are counted independently of the hero's upgrade list.
    artifact_range = []
    for row in hero_cfg._rows("CommonConfig"):
        if row.get("Config") == "vArtifactSkillIdRange":
            artifact_range = [int(v) for v in
                              str(row.get("m_Paramter") or "").split(";") if v]
            break
    if len(artifact_range) >= 2:
        selected.extend((sid, lv) for sid, lv in skills.items()
                        if artifact_range[0] <= sid <= artifact_range[1])
    selected.extend((sid, hero_levels.get(sid, lv))
                    for sid, lv in extra_skills.items())
    values = [skill_coef(sid, lv) for sid, lv in selected]
    return sum(v[0] for v in values), sum(v[1] for v in values)


def _awaken_id(flag):
    """觉醒位掩码 → 最高已解锁的 awakeningId（客户端 GetHeroAwakenedFlagByNum 同义）。"""
    f = int(flag or 0)
    n = 0
    while f:
        n += 1 if (f & 1) else 0
        f >>= 1
    return n


def hero_power(base_id, star=1, level=1, sublim=0, awaken_flag=0, hero_id=None,
               skill_lvs=None):
    """英雄战力（客户端 `GetHeroPowerByID` 的服务端复刻）。

        power = getIntPart( (养成战力 + 属性战力 + 技能战力) × (1 + 技能系数/10000) )

    · sublim      : 升华等级（存档 iSublimLevel）
    · awaken_flag : 觉醒位掩码（存档 iAwakeningFlag）
    · hero_id     : 传了就把装备/神器算进来
    · skill_lvs   : 存档 mSkillLevel；省略时使用配置中的初始技能等级
    """
    u = battle_attr_unit(base_id)
    if not u:
        return 0
    dev = develop_power(base_id, level, star, sublim, awaken_flag)
    own = hero_own_attrs(base_id, star, level, sublim, awaken_flag)
    if not own:
        return 0
    extra = extra_attrs(hero_id) if hero_id else {}
    add = attr_power(base_id, own, extra) if extra else 0.0
    sp, sc = skill_power(base_id, skill_lvs, sublim, awaken_flag, hero_id)
    return int((dev + add + sp) * (1.0 + sc / float(COMBAT_FULL)))


def detail(base_id, star=1, level=1, sublim=0, awaken_flag=0, hero_id=None,
           skill_lvs=None):
    """同 hero_power，但返回拆解明细（GM / 自检 / 排障用）。"""
    u = battle_attr_unit(base_id)
    out = {"baseId": int(base_id), "quality": int(u.get("quality") or 0),
           "profession": int(u.get("profession") or 0),
           "star": int(star), "level": int(level), "sublim": int(sublim or 0),
           "awaken": _awaken_id(awaken_flag), "missing": []}
    if not u:
        out["missing"].append("Unit")
        return out
    own = hero_own_attrs(base_id, star, level, sublim, awaken_flag)
    if not own:
        out["missing"].append("Growing")
        return out
    out["attrs"] = dict(own)
    out["power_develop"] = round(develop_power(base_id, level, star,
                                               sublim, awaken_flag), 2)
    extra = extra_attrs(hero_id) if hero_id else {}
    out["extra"] = dict(extra)
    out["power_attr"] = round(attr_power(base_id, own, extra), 2) if extra else 0.0
    out["coef"] = {"level": round(hero_combat_coef(level, out["quality"]), 6),
                   "star": round(upstar_coef(out["quality"], star), 6),
                   "awaken": round(awakening_coef(base_id, out["awaken"]), 6)}
    c_adv, ok = advanced_coef(base_id, out["quality"], sublim)
    out["coef"]["advanced"] = round(c_adv, 6)
    if not ok:
        out["missing"].append("Advanced")
    if not basic_blast():
        out["missing"].append("CommonConfig.vBasicBlast")
    if not equip_combat_row(base_id):
        out["missing"].append("EquipCombat")
    sp, sc = skill_power(base_id, skill_lvs, sublim, awaken_flag, hero_id)
    out["power_skill"] = sp
    out["skill_coef"] = sc
    out["power"] = hero_power(base_id, star, level, sublim, awaken_flag,
                              hero_id, skill_lvs)
    return out


# 与客户端**仍然存在**的已知差异（诚实清单，不许悄悄忽略）
LIMITS = [
    "活动临时改变阵营归属时的图鉴属性转换尚未接入；使用配置中的展示阵营。",
]


if __name__ == "__main__":
    fails = []
    print("① 拆解样例（真实配置）")
    for b, st, lv, sub, aw in ((2001, 3, 20, 0, 0), (2004, 6, 60, 6, 31),
                               (2045, 6, 60, 6, 31), (2005, 3, 30, 0, 0)):
        d = detail(b, st, lv, sub, aw)
        print("   %-5d s%d L%-2d sub%d aw%d -> power=%-7s attrPower=%-9s coef=%s%s"
              % (b, st, lv, sub, aw, d.get("power"), d.get("power_attr"),
                 d.get("coef"), (" missing=%s" % d["missing"]) if d.get("missing") else ""))
        if not d.get("power"):
            fails.append("%d 战力为 0" % b)

    print()
    print("② 单调性（同英雄升星/升级必须涨）")
    for b in (2001, 2004, 2045):
        stars = battle_attr.valid_stars(b)
        if len(stars) < 2:
            continue
        lo, hi = stars[0], stars[-1]
        p_lo = hero_power(b, lo, battle_attr.upstar_limit(lo) or 1)
        p_hi = hero_power(b, hi, battle_attr.upstar_limit(hi) or 1)
        p_lv1 = hero_power(b, hi, max(1, battle_attr.upstar_limit(hi - 1)))
        ok = p_hi > p_lo and p_hi > p_lv1
        print("   [%s] %-5d s%d满级=%-7d  s%d满级=%-7d  s%d最低级=%d"
              % ("OK" if ok else "!!", b, lo, p_lo, hi, p_hi, hi, p_lv1))
        if not ok:
            fails.append("%d 战力非单调" % b)

    print()
    print("③ 等级夹取（非法状态不能算出负数）")
    a = battle_attr.attrs_for(2004, 6, 1)
    print("   [%s] 2004 s6 但 level=1 -> ATK=%s（夹到 50 级区间下界）"
          % ("OK" if a.get(battle_attr.B_ATK, 0) > 0 else "!!",
             a.get(battle_attr.B_ATK)))
    if a.get(battle_attr.B_ATK, 0) <= 0:
        fails.append("等级夹取失效（算出非正攻击）")

    print()
    print("④ 配置项齐全")
    print("   vBasicBlast 项数 =", len(basic_blast()))
    print("   Attribute 行数   =", len(_ATTR["v"] or {}))
    print("   HeroCombat 行数  =", len(_HERO_COMBAT["v"] or {}))
    print("   Advanced 行数    =", len(_ADV["v"] or {}))
    print("   UpStarCombat 行数=", len(_UPSTAR_COMBAT["v"] or {}))
    print("   Awakening 行数   =", len(_AWAKE_COMBAT["v"] or {}))
    if not basic_blast():
        fails.append("vBasicBlast 读不到（战力会系统性偏高）")

    print()
    print("⑤ 诚实清单（与客户端仍有差异的项）")
    for s in LIMITS:
        print("   -", s)

    print()
    if fails:
        print("自检失败 %d 项：%s" % (len(fails), fails))
        sys.exit(1)
    print("ALL PASS")
