# -*- coding: utf-8 -*-
"""神器（Artifact）数值层（阶段507）。

=================================================================
【职责】纯数值：给定参数算什么值。**无状态**，不读存档、不写存档。
  上层 artifact_store 管状态，artifact_handlers 管协议。

=================================================================
【全部数值口径 —— 逐条对着客户端字节码抄的，不是猜的】
  证据文件：`_docs/equip/dis_608.txt`（GameData/ArtifactData.lua 的完整反汇编，
  96 个 proto）。下面每条都标了 proto#，可 `python _docs/equip/_dump.py 608` 复核。

  ① 基础属性（proto#21 `GetArtifactBaseAttr`）
       CData_Artifact.GetValue_ById(iItemId).m_LvlUpGroup
       → CData_ArtifactLevelUp.GetValue_ByIdAndArtifactLevel(group, iLevel)
       → .m_Attributes（int[][]，**0 基 C# 数组**，每项 [attrId, value]）
     注意：只按**等级**算，不含精炼/暗精炼。

  ② 全部属性（proto#23 `GetArtifactAllAttrByArtifactInfo`）
       先按 ① 拿 m_Attributes，**按 attrId 聚合成字典（同 id 相加）**；
       再叠加 vRefineAttrs（uiAttrId/uiValue，同 id 相加）；
       再叠加 vDarkAttrs（同上）。
       ★ vTmpDarkAttrs **不参与** —— 那是暗精炼的候选态，只在 UI 里对比显示。

  ③ 单属性查询（proto#41 `GetAttValueByItemIdAndLevel`）
       同表查 m_Attributes，**只收 `#row == 2` 的行**，返回 `{[attrId]=value}`。
       与 ② 的差别是：② 是"全量聚合"、③ 是"单属性字典"。
       两个都实现（`attrs_map` / `attrs_map_rows`），别合并 —— 合并会丢掉
       "m_Attributes 里可能有长度≠2 的行"这个事实（实际 125 行里全是 2，但口径要守）。

  ④ 等级上限（proto#17 `GetMaxLevel`）
       CData_Artifactbreak.GetValue_ByIdAndbreakthrough(m_BreakGroup, iStageLvl)
       → .m_MaxLevel；**查不到兜底 60**。
       ⇒ 上限由**突破档**决定，不是常量。实测 5 组 × 6 档 = 10/13/16/19/22/25。

  ⑤ 突破消耗（proto#26 `GetBreakConsumeNum` / proto#27 `GetBreakExtraCost`）
       m_Consume（int，要消耗的**神器件数**，即拿别的神器当材料）
       m_ExtraCost（int[][]，背包道具，proto#27 映射成 [{iID, iNum}]，0 基）
       两笔是**并列**的，不是"或"。

  ⑥ 分解产出（proto#24 `GetDecomposeNumByUid` / proto#25 `GetDecomposeNumByItemId`）
       m_BreakDown（int[][]），要求 `#m_BreakDown >= 1`，
       `return m_BreakDown[0][1], m_BreakDown[0][0]`
       ⇒ **返回 (数量, itemId)，下标是反的**。照抄，别"修正"。

  ⑦ 技能等级（proto#38 `GetAfSkillByHeroId`）
       技能的 `m_MaxSkillLevel` 来自 Artifactbreak(breakGroup, iStageLvl)，
       而客户端读技能时用的是 **iStageLvl + 1**：
           table.insert(vSkill, afCfg.m_Skill)
           table.insert(vSkillLv, afInf.iStageLvl + 1)
       ⇒ 服务端算"当前技能等级"时也要 +1，否则第一档神器技能显示 0 级。

  ⑧ 穿戴适配（proto#35 `IsArtifactSuitForHero`）—— 返回**两个值** (bSuit, iReason)

     控制流按 Lua 5.3 的 EQ 语义复原（`EQ k=1` = 比较为真则跳到 JMP 目标，
     `EQ k=0` = 比较为假则跳过 JMP；见 lvm.c 的 docondjump）：
       pc0009~0020  任一配置查不到（cfg/heroCfg 为 nil 或 GetError）→ pc43 `return false, 0`
       pc0021~0022  m_HeroExclusive == 0 → 跳到 pc32（职业分支）
       pc0024~0030  m_HeroExclusive != 0 → `return (heroBaseId == m_HeroExclusive), 1`
       pc0032~0033  m_profession == 0 → 跳到 pc40（`return true, 0`）
       pc0035~0038  m_profession != 0 → 相等则 pc40，不等则 pc39 `false`
       pc0040~0042  `return true, 0`

     结论（三条）：
       · 专属（m_HeroExclusive != 0）：只有本人 baseId 能穿，**iReason 恒 1**
         （客户端 InfoTip 用 iReason 选提示文案：1 → STR_Artifact_39，
           0 → STR_PvPoptimize86_17）
       · 职业（m_profession != 0）：`m_profession == heroCfg.m_Profession` 才可穿，
         **iReason 恒 0**
       · **裸装（两个都 0）：`return true, 0` —— 谁都能穿。**

     ★ 这里曾经写错过一次，记下来免得再犯：只看 pc0043 那个
       `LOADBOOL false; LOADK 0; RETURN` 会以为"裸装不可穿"，
       但 pc0033/pc0037 是两个 `EQ k=1` + `JMP -> pc40`，
       裸装走的正是 pc40 的 `true`。判据不能只看尾部那条 RETURN，
       要看每条 EQ 的 k 位与 JMP 目标 —— 这跟 proto2 模块头
       「tag 有跳号，不能按下标当 tag」是同一类坑：**字节码要读控制流，不能读结论**。

  ⑨ 分解/狗粮的"可用件数"（proto#28 `IsArtifactCanBreak`）
       数 `v.iHeroId == 0 且 v.iItemId != 自身` 的件数，再 + CurrencyType.ArtifactElite。
       ⇒ 服务端扣材料时必须用**同一判据**，否则出现
         「客户端算 3 件够、服务端吃了 4 件」这种不对称。

实测口径见 artifact_cfg 的 meta（行数/分布/上限表），本模块只消费它。

自检：python artifact_sys.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import artifact_cfg as C

# 客户端 CurrencyType.ArtifactElite —— proto#28 pc0124 用的就是它。
# 真值来自客户端枚举，服务端只需要知道"它是个 itemId"。
# 实测 Item 表 19 = '神器精英' 类货币（m_ItemType=1 道具、上限 9999），
# 与 Artifactbreak.m_ExtraCost 里的 18 是同族（18=突破石、19=精英）。
ARTIFACT_ELITE = 19
BREAK_STONE = 18

_rand = __import__("random").Random()


def rng(seed=None):
    """换随机源（自检要可复现）。"""
    global _rand
    _rand = __import__("random").Random(seed)
    return _rand


# ================================================================
# 一、本体
# ================================================================
def base(item_id):
    return C.artifact(item_id)


def exists(item_id):
    return base(item_id) is not None


def lenient_suit():
    """兼容开关：**默认关闭**，打开后裸装也走宽松放行。

    保留它的唯一理由是「万一某个版本的客户端把裸装判成不可穿」时能一行回退；
    默认值与客户端真实语义（裸装可穿）一致，见模块头 ⑧。
    """
    return os.environ.get("WOR_ARTIFACT_LENIENT_SUIT", "0") == "1"


def hero_profession(hero_base_id):
    return C.hero_profession(hero_base_id)


def hero_base_of(hero_id):
    """英雄实例 id -> baseId。

    ★ 必须走 gamedata：客户端 `mtHeroData:GetCharactorByUid(uid)` 也是这么做的。
      传 baseId 进 suit_for 会拿到 profession=0 ⇒ 所有职业神器都判"不适合"。
    """
    try:
        import gamedata
        for h in gamedata.heroes():
            if int(h.get("iHeroId") or 0) == int(hero_id or 0):
                return int(h.get("iBaseId") or 0)
    except Exception:                                   # noqa: BLE001
        pass
    return 0


def suit_for(item_id, hero_id):
    """神器能否穿给这个英雄实例。**与客户端 proto#35 同口径**（见模块头 ⑧）。

    返回 bool。hero_id 可以是实例 id（100194）或 baseId（2004）——
    实例 id 优先，查不到再当 baseId 用（自检/GM 方便）。
    """
    a = base(item_id)
    if not a:
        return False
    ex = int(a["m_HeroExclusive"])
    prof = int(a["m_profession"])
    hid = int(hero_id or 0)
    base_id = hero_base_of(hid)
    if not base_id:
        base_id = hid            # 调用方直接给了 baseId
    if not base_id:
        return False
    if ex:
        return base_id == ex
    if prof:
        hp = hero_profession(base_id)
        return bool(hp) and (int(prof) & int(hp)) != 0
    # 裸装：客户端 pc40 `return true, 0` —— 谁都能穿
    return True


def suit_for_lenient(item_id, hero_id):
    """历史兼容别名。裸装本来就是可穿的（proto#35 pc40），
    这个函数与 `suit_for` 现在**行为相同**，留着只为不让旧调用点报 AttributeError。"""
    return suit_for(item_id, hero_id)


def suit_reason(item_id, hero_id):
    """对应 proto#35 的第二个返回值 iReason，外加可读原因。

    返回 (bSuit, iReason, why)：
        iReason == 1 → 专属神器判断（InfoTip 用 STR_Artifact_39）
        iReason == 0 → 职业判断 / 裸装 / 配置缺失（InfoTip 用 STR_PvPoptimize86_17）
    """
    a = base(item_id)
    if not a:
        return False, 0, "no_cfg"
    ex = int(a["m_HeroExclusive"])
    prof = int(a["m_profession"])
    b = hero_base_of(hero_id) or int(hero_id or 0)
    if not b:
        return False, 0, "no_hero"
    if ex:
        ok = (b == ex)
        return ok, 1, ("exclusive_ok" if ok else "exclusive_other")
    if prof:
        hp = hero_profession(b)
        ok = bool(hp) and (int(prof) & int(hp)) != 0
        return ok, 0, ("profession_ok" if ok else "profession_mismatch")
    return True, 0, "bare_ok"


# ================================================================
# 二、成长
# ================================================================
def max_level(item_id, stage=0):
    return C.max_level(item_id, stage)


def max_skill_level(item_id, stage=0):
    return C.max_skill_level(item_id, stage)


def max_breakthrough(item_id):
    return C.max_breakthrough(item_id)


def is_full_level(item_id, level, stage=0):
    """proto#18 `CheckIsFullLevel`：`iLevel >= GetMaxLevel()`。"""
    return int(level or 1) >= max_level(item_id, stage)


def skill_level(item_id, stage):
    """当前技能等级 = iStageLvl + 1（模块头 ⑦）。"""
    return int(stage or 0) + 1


def next_stage_cost(item_id, stage):
    """突破到下一档需要什么 -> {'stage': next, 'consume': 件数, 'extra': [(itemId,num)]}。

    到顶返回 None（客户端 `IsArtifactCanBreak` 第一句就是 `IsMaxStageLv` 判顶）。
    注意：**消耗取的是「当前档」那一行**（`GetBreakConsumeNum` 用 `afInf.iStageLvl`
    去查 Artifactbreak），不是「下一档」—— 因为突破动作发生在当前档的规则下。
    """
    st = int(stage or 0)
    if st >= max_breakthrough(item_id):
        return None
    return {
        "stage": st + 1,
        "consume": C.break_consume(item_id, st),
        "extra": C.break_extra_cost(item_id, st),
    }


def levelup_cost(item_id, level):
    """"从 level-1 升到 level" 的消耗（m_Consume）。

    客户端 `SendMessage_Artifact_UpLevel_CS`(proto#47) 的 `vUpStageItem`
    装的是**要吃的其它神器 uid**（`tostring(v)` 进 vec:10），
    也就是说"升级材料"是真神器，不是道具。
    `m_Consume` 则是配置里写明的**件数要求**。
    两者关系：客户端自己按 m_Consume 算"还差几件"，服务端按它校验。

    返回 {'need': 件数, 'attrs': [(aid,val)] 升到该级后的属性}。
    """
    lg_row = C.levelup(_groups(item_id)[0], level)
    if not lg_row:
        return None
    return {
        "need": sum(n for _, n in (lg_row.get("m_Consume") or [])) or len(lg_row.get("m_Consume") or []),
        "consume": list(lg_row.get("m_Consume") or []),
        "attrs": list(lg_row.get("m_Attributes") or []),
        "score": int(lg_row.get("m_Score") or 0),
    }


def _groups(item_id):
    a = base(item_id) or {}
    return int(a.get("m_LvlUpGroup") or 0), int(a.get("m_BreakGroup") or 0)


# ================================================================
# 三、属性
# ================================================================
def attrs_of(item_id, level, refine=None, dark=None):
    """完整属性 [(attrId, value)]，照 proto#23 的三段叠加。

    返回**普通过列表**（不是 dict），因为客户端最后是用 `pairs(map)` 遍历的，
    顺序无关；但列表更好在日志/自检里对比。要 map 用 `attrs_of_map`。
    """
    acc = {}
    for aid, val in C.attributes(item_id, level):
        acc[int(aid)] = acc.get(int(aid), 0) + int(val)
    for src in (refine, dark):
        for e in (src or []):
            if isinstance(e, dict):
                aid, val = e.get("uiAttrId"), e.get("uiValue")
            else:
                aid, val = e[0], e[1]
            aid, val = int(aid or 0), int(val or 0)
            if aid:
                acc[aid] = acc.get(aid, 0) + val
    return sorted(acc.items())


def attrs_of_map(item_id, level, refine=None, dark=None):
    return dict(attrs_of(item_id, level, refine, dark))


def attrs_of_artifact(a):
    """直接吃存档 dict（省得调用方自己扒字段）。"""
    return attrs_of_map(int(a.get("iItemId") or 0),
                        int(a.get("iLevel") or 1),
                        a.get("vRefineAttrs"),
                        a.get("vDarkAttrs"))


def base_attrs(item_id, level):
    """proto#21 口径：**未聚合**的列表。"""
    return list(C.attributes(item_id, level))


def single_attr_map(item_id, level):
    """proto#41 口径：只收 len==2 的行。"""
    return C.attrs_map_rows(item_id, level)


def attr_name(attr_id):
    return C.attribute_name(attr_id)


def decompose_yield(item_id, level=1):
    """分解产出 (num, itemId) —— 顺序照客户端（模块头 ⑥）。"""
    return C.break_down(item_id, level)


# ================================================================
# 四、精炼（洗练）
# ================================================================
def refine_cost(item_id, ui_type=1):
    """神器的洗练消耗 [(itemId, num)]（按品质查，模块头坑④）。"""
    return C.refine_cost_of(item_id, ui_type)


def _weighted_pick(pairs):
    """[(value, weight)] -> value。权重全 0 返回 None。"""
    tot = sum(max(0, int(w)) for _, w in pairs)
    if tot <= 0:
        return None
    x = _rand.randrange(tot)
    for v, w in pairs:
        w = max(0, int(w))
        if x < w:
            return v
        x -= w
    return pairs[-1][0]


def _range_value(row):
    """把 `m_NumRange`（"50;600" 或 `m_IntervalWeight` 的分段）解成一个数。

    `ArtifactRefineRandom` 的真实语义（proto#31 的显示侧给了铁证）：
        m_NumRange   = "min;max"                可洗出的数值区间
        m_IntervalWeight = "低,高,权重;低,高,权重;…"  分段权重（**三元组**）
    也就是说洗练数值**不是均匀**的，按分段加权。
    `m_AddWeight` / `m_WeightLimit` 是"洗练次数越多越容易出高值"的成长权重
    （两列长度都等于分段数），proto#31 只用来显示区间，实际抽取在服务端。
    本函数实现：按 m_IntervalWeight 分段加权抽一个 (low, high) 段，再段内均匀取整。
    """
    segs = row.get("m_IntervalWeight") or []
    if segs:
        cand = []
        for seg in segs:
            if len(seg) >= 3:
                cand.append(((int(seg[0]), int(seg[1])), int(seg[2])))
        pick = _weighted_pick(cand)
        if pick:
            lo, hi = pick
            if hi < lo:
                lo, hi = hi, lo
            return _rand.randint(lo, hi) if hi > lo else lo
    nr = C._ints(row.get("m_NumRange"))
    if len(nr) >= 2:
        lo, hi = min(nr[0], nr[1]), max(nr[0], nr[1])
        return _rand.randint(lo, hi) if hi > lo else lo
    return 0


def _step_value(row, base_val):
    """按 m_StepLength 取整（数值都是 5/10/50 的倍数，客户端显示要整齐）。"""
    step = int(row.get("m_StepLength") or 0)
    if step <= 1:
        return int(base_val)
    return int(round(base_val / float(step)) * step)


def refine_pool(item_id, ui_type=1):
    """可洗出来的属性行列表（按 (Type, 品质) → Group → RefineRandom 全表）。"""
    g = C.refine_group(item_id, ui_type)
    if not g:
        return []
    return C.refine_pool(g)


def refine_roll(item_id, ui_type=1, prev=None, cnt=0):
    """洗一次，返回 [(attrId, value)]。

    规则（综合 proto#23 的属性叠加 + RefineRandom 表结构）：
      · 一次洗练产出**该分组下所有属性各一条**（RefineRandom 每个 (group, attrId)
        就一行，proto#31 遍历的正是"当前神器 vAttr 里每条 → 查 pool"）。
        实测：组 1/2 各 4 个属性 ⇒ 一件神器洗一次得到 4 条词条。
      · 每条数值 = 分段加权抽数 + 按 StepLength 取整。
      · `cnt`（uiCnt，客户端"连洗 N 次"）= 只影响消耗，不改变单次结果形态。
    """
    out = []
    for row in refine_pool(item_id, ui_type):
        val = _step_value(row, _range_value(row))
        aid = int(row["m_AttrId"])
        out.append((aid, max(0, val)))
    out.sort()
    return out


def dark_pool(item_id):
    """暗精炼池（按神器的 m_DarkRefine 档选 Type）。"""
    return C.dark_refine(C.dark_refine_of(item_id))


def dark_refine_cost(item_id):
    """暗精炼消耗（RefineCost.m_DarkCost，按品质）。"""
    return C.refine_cost_of(item_id, 3)


def dark_roll(item_id):
    """暗精炼抽一条，返回 [(attrId, value)]（客户端是按"一次一条"设计的：

    proto#23 里 vDarkAttrs 与 vRefineAttrs 是并列的两组词条，
    而 `Cmd_Artifact_DarkRefineChoose_CS{uiItemUid, bTheNewOne}` 的
    `bTheNewOne` 是「采纳新的 / 保留旧的」二选一 ⇒ 每次只产生**一条候选**，
    存在 `vTmpDarkAttrs` 里等玩家选。
    """
    pool = dark_pool(item_id)
    if not pool:
        return []
    cand = [(row, max(0, int(row.get("m_Weight") or 0))) for row in pool]
    row = _weighted_pick(cand)
    if not row:
        return []
    aid_list = row.get("m_AttrId") or []
    aid = int(aid_list[0]) if aid_list else 0
    nr = row.get("m_NumRange") or []
    if len(nr) >= 2:
        lo, hi = min(int(nr[0]), int(nr[1])), max(int(nr[0]), int(nr[1]))
        val = _rand.randint(lo, hi) if hi > lo else lo
    else:
        segs = row.get("m_IntervalWeight") or []
        val = 0
        if segs and len(segs[0]) >= 4:
            # 四元组 (lo, hi, attrId?, weight) —— m_AttrId 已在行上，这里只取区间与权重
            cand2 = [((int(s[0]), int(s[1])), int(s[3])) for s in segs if len(s) >= 4]
            pick = _weighted_pick(cand2)
            if pick:
                lo, hi = pick
                val = _rand.randint(lo, hi) if hi > lo else lo
    return [(aid, val)] if aid else []


# ================================================================
# 五、碎片合成
# ================================================================
def fragment_need(frag_id):
    """需要几个碎片（ArtifactFragment.m_Num）。"""
    f = C.fragment(frag_id)
    return int(f.get("m_Num") or 0) if f else 0


def fragment_result(frag_id):
    """合成产出的掉组 id（m_Reslut，原文拼写如此）。"""
    f = C.fragment(frag_id)
    return (f.get("m_Reslut") or "") if f else ""


def fragment_assign(frag_id):
    """指定产出的神器 id（m_AssignArtifactID，非 0 时不需要随机）。"""
    f = C.fragment(frag_id)
    return int(f.get("m_AssignArtifactID") or 0) if f else 0


def fragment_probability(frag_id):
    """品质概率 [(quality, weight)]。"""
    f = C.fragment(frag_id)
    return list(f.get("m_ShowQualityProbability") or []) if f else []


def composite_pick(frag_id, pool=None):
    """合成产出一个神器 itemId。

    两条路（客户端 `GetBuildArtifactFragmentDropItems`(proto#81) 走掉组解析：
    `mtItemData:AnalysisDropGroupItems(m_Reslut)` → m_Reslut 的每个 ItemId →
    `CData_Artifact`）；本函数严格使用相同的 DropGroup 候选：
      1) m_AssignArtifactID 非 0 → 直接给
      2) 否则按 m_ShowQualityProbability 抽展示档，再按 DropGroup 组内权重抽一件

    展示档 9 是专属神器；当概率表含 9 时，档 6 只包含非专属神话神器。
    这是 6057 的官方 20/60/20（传说/神话/专属）口径。查不到掉落组或
    某档没有候选时返回 0，不回退到全神器表，避免把测试占位神器发给玩家。
    """
    fid = int(frag_id or 0)
    assigned = fragment_assign(fid)
    if assigned and exists(assigned):
        return assigned

    try:
        group_id = int(fragment_result(fid) or 0)
    except (TypeError, ValueError):
        group_id = 0
    group = C.drop_group(group_id)
    weighted = []
    allowed = {int(x) for x in pool} if pool is not None else None
    for entry in (group or {}).get("m_DropGroupItemIcon") or []:
        if not isinstance(entry, (list, tuple)) or len(entry) < 2:
            continue
        item_id, weight = int(entry[0]), max(0, int(entry[1]))
        if weight <= 0 or not exists(item_id):
            continue
        if allowed is not None and item_id not in allowed:
            continue
        weighted.append((item_id, weight))
    if not weighted:
        return 0

    prob = fragment_probability(fid)
    if prob:
        category = _weighted_pick([(int(a), int(w)) for a, w in prob])
        if not category:
            return 0
        has_exclusive_category = any(int(a) == 9 for a, _ in prob)

        def in_category(item_id):
            row = C.artifact(item_id) or {}
            exclusive = bool(int(row.get("m_HeroExclusive") or 0))
            if int(category) == 9:
                return exclusive
            if int(C.quality_of(item_id)) != int(category):
                return False
            return not exclusive if has_exclusive_category else True

        weighted = [(item_id, weight) for item_id, weight in weighted
                    if in_category(item_id)]
        if not weighted:
            return 0
    return _weighted_pick(weighted) or 0


# ================================================================
# 六、可用件数（proto#28 口径）
# ================================================================
def feedable_count(artifacts, exclude_uid=None, exclude_item_id=None, elite=0):
    """能当狗粮/分解材料的神器件数 —— 与客户端 `IsArtifactCanBreak` 同判据。

      · `v.iHeroId == 0`（未穿戴）
      · `v.iItemId != 自身 iItemId`（同款不能吃，客户端 pc0111~0112 的判据）
      · 不含自己（按 uid）
      · 加 `elite`（CurrencyType.ArtifactElite 的数量）
    """
    n = 0
    for a in (artifacts or []):
        if int(a.get("iItemUid") or 0) == int(exclude_uid or 0):
            continue
        if int(a.get("iHeroId") or 0) != 0:
            continue
        if exclude_item_id and int(a.get("iItemId") or 0) == int(exclude_item_id):
            continue
        n += 1
    return n + int(elite or 0)


# ================================================================
# 七、自检
# ================================================================
def _selftest():
    fails = []

    def chk(cond, msg):
        print("   [%s] %s" % ("OK" if cond else "!!", msg))
        if not cond:
            fails.append(msg)

    print("① 本体与上限")
    chk(exists(200090), "200090 存在")
    chk(not exists(999999), "999999 不存在")
    chk(max_level(200090, 0) == 10, "0 档上限 10")
    chk(max_level(200090, 3) == 19, "3 档上限 19")
    chk(max_level(200090, 5) == 25, "5 档上限 25")
    chk(max_breakthrough(200090) == 5, "可突破到 5")
    chk(is_full_level(200090, 10, 0), "10 级在 0 档是满级")
    chk(not is_full_level(200090, 9, 0), "9 级在 0 档不是满级")
    chk(is_full_level(200090, 13, 1), "13 级在 1 档是满级（上限随突破变）")

    print("② 突破消耗（两笔并列）")
    nc = next_stage_cost(200090, 0)
    chk(nc and nc["stage"] == 1, "0 档 -> 下一档 1")
    chk(nc and nc["consume"] == 1, "要 1 件神器当材料")
    chk(nc and [list(x) for x in nc["extra"]] == [[18, 10]], "额外 [[18,10]] 突破石")
    chk(next_stage_cost(200090, 5) is None, "5 档到顶返回 None")

    print("③ 属性三段叠加（proto#23）")
    a1 = attrs_of_map(200090, 1)
    chk(a1 and all(isinstance(k, int) for k in a1), "纯等级属性：%s" % a1)
    a2 = attrs_of_map(200090, 1, refine=[(24, 100)], dark=[(25, 50)])
    chk(a2.get(24) == 100 and a2.get(25) == 50, "精炼/暗精炼叠加进去了")
    # 同 attrId 相加（不是覆盖）
    a3 = attrs_of_map(200090, 1, refine=[(7, 1000)])
    chk(a3.get(7, 0) == a1.get(7, 0) + 1000, "★ 同 attrId 相加（基础 %s + 1000 = %s）"
        % (a1.get(7), a3.get(7)))
    chk(sorted(a3) == sorted(set(a3)), "结果无重复键")
    lv10 = attrs_of_map(200090, 10)
    chk(lv10.get(7, 0) > a1.get(7, 0), "10 级生命 > 1 级生命（%s > %s）"
        % (lv10.get(7), a1.get(7)))
    chk(attrs_of_artifact({"iItemId": 200090, "iLevel": 1}) == a1, "attrs_of_artifact 与 attrs_of_map 一致")

    print("④ 两套属性口径必须都实现")
    chk(isinstance(base_attrs(200090, 1), list), "base_attrs 返回列表")
    chk(isinstance(single_attr_map(200090, 1), dict), "single_attr_map 返回 dict")
    chk(len(base_attrs(200090, 1)) >= 2, "200090 1 级有 %d 条基础属性" % len(base_attrs(200090, 1)))
    chk(attr_name(7) == "生命", "attr_name(7) = 生命")

    print("⑤ 分解顺序")
    num, iid = decompose_yield(200090, 1)
    chk(iid > 0 and num > 0, "decompose_yield -> (num=%d, itemId=%d)" % (num, iid))

    print("⑥ 穿戴适配（proto#35 双返回值）")
    # 200090 裸装：pc40 `return true, 0` —— 谁都能穿
    ok, reason, why = suit_reason(200090, 2004)
    chk(ok is True and reason == 0 and why == "bare_ok",
        "★ 裸装可穿（why=%s, iReason=0）" % why)
    chk(suit_for(200090, 2004) is True, "suit_for 对裸装返回 True")
    chk(suit_for_lenient(200090, 2004) is True, "suit_for_lenient 与之一致")
    # 职业神器：200093 守护者(2)
    prof2 = [a for a in C.all_artifacts() if int(a["m_profession"]) == 2]
    chk(len(prof2) > 0, "存在职业=2(守护者) 的神器 %d 件" % len(prof2))
    if prof2:
        aid = int(prof2[0]["m_Id"])
        # 找个守护者英雄
        guard = None
        for bid in (2001, 2002, 2004, 2112, 2130):
            if hero_profession(bid) == 2:
                guard = bid
                break
        if guard:
            ok, reason, why = suit_reason(aid, guard)
            chk(ok and reason == 0, "%d 能穿给守护者 base=%d" % (aid, guard))
            other = next((b for b in (2004, 2112, 2130) if hero_profession(b) != 2), None)
            if other:
                ok2, r2, w2 = suit_reason(aid, other)
                chk(not ok2 and w2 == "profession_mismatch",
                    "穿不上非守护者 base=%d（why=%s）" % (other, w2))
    # 专属神器：reason 必须是 1
    ex = C.exclusive_artifact()
    if ex:
        aid, baseid = ex
        ok, reason, why = suit_reason(aid, baseid)
        chk(ok and reason == 1 and why == "exclusive_ok",
            "专属 %d 穿给 base=%d，iReason=1" % (aid, baseid))
        ok, reason, why = suit_reason(aid, 2004 if baseid != 2004 else 2112)
        chk(not ok and reason == 1 and why == "exclusive_other",
            "专属神器穿给别人 iReason 仍是 1（客户端靠它选提示文案）")

    print("⑦ 技能等级 +1")
    chk(skill_level(200090, 0) == 1, "0 档技能 1 级")
    chk(skill_level(200090, 4) == 5, "4 档技能 5 级")
    chk(max_skill_level(200090, 0) == 1, "0 档 MaxSkillLevel=1")
    chk(max_skill_level(200090, 4) == 5, "4 档 MaxSkillLevel=5")

    print("⑧ 精炼（确定性种子，可复现）")
    rng(20261024)
    pool1 = refine_pool(200090, 1)
    chk(len(pool1) == 4, "组 1 有 4 个可洗属性")
    rolled = refine_roll(200090, 1)
    chk(len(rolled) == 4, "洗一次出 4 条词条")
    chk(all(v >= 0 for _, v in rolled), "数值非负")
    row24 = C.refine_random(1, 24)
    step = int(row24["m_StepLength"])
    v24 = dict(rolled).get(24)
    chk(v24 is None or v24 % step == 0, "24(暴击率) 的值是 %d 的倍数：%s" % (step, v24))
    chk(refine_cost(200090, 1) == [[1, 25000], [10012, 1]], "普通洗练消耗按品质查到")
    chk(refine_cost(200090, 2) == [[1, 50000], [10013, 1]], "高级洗练消耗")
    # 两次同种子必须同结果
    rng(20261024)
    r2 = refine_roll(200090, 1)
    chk(r2 == rolled, "★ 同种子结果可复现")
    # 范围检查：落在 m_NumRange 内
    nr = C._ints(row24["m_NumRange"])
    rng(1)
    for _ in range(50):
        got = dict(refine_roll(200090, 1)).get(24, 0)
        if not (min(nr) <= got <= max(nr)):
            chk(False, "洗出的 24 值 %d 越界 %s" % (got, nr))
            break
    else:
        chk(True, "50 次洗练的 24 值全部落在 %s 内" % nr)

    print("⑨ 暗精炼")
    rng(7)
    dp = dark_pool(200090)
    chk(len(dp) > 0, "暗精炼池 %d 行" % len(dp))
    d = dark_roll(200090)
    chk(len(d) == 1, "★ 一次只出一条（客户端 bTheNewOne 二选一）")
    aid, val = d[0]
    chk(aid > 0 and val >= 0, "抽到 attr=%d value=%d" % (aid, val))
    chk(dark_refine_cost(200090) == [[1, 100000], [10014, 1]], "暗精炼消耗")

    print("⑩ 碎片合成")
    chk(fragment_need(6057) == 40, "6057 需要 40 碎片")
    chk(fragment_assign(6057) == 0, "6057 没有指定产出（走随机）")
    chk(len(fragment_probability(6057)) == 3, "6057 品质概率 3 档")
    group_ids = {int(x[0]) for x in C.drop_group(3001288)["m_DropGroupItemIcon"]}
    rng(20261024)
    got = [composite_pick(6057) for _ in range(1000)]
    chk(len(set(got)) > 1 and all(x in group_ids for x in got),
        "随机合成只产出 3001288 官方掉落组中的真实神器")
    chk(not ({200092, 200097, 200098} & set(got)),
        "随机成品不再包含 200092/200097/200098 测试占位神器")
    cats = {5: 0, 6: 0, 9: 0}
    for item_id in got:
        a = C.artifact(item_id) or {}
        cat = 9 if int(a.get("m_HeroExclusive") or 0) else int(C.quality_of(item_id))
        cats[cat] = cats.get(cat, 0) + 1
    chk(150 <= cats[5] <= 250 and 500 <= cats[6] <= 700 and 150 <= cats[9] <= 250,
        "6057 固定种子 1000 抽接近官方 20/60/20：%s" % cats)

    print("⑪ 狗粮计数（proto#28）")
    arts = [
        {"iItemUid": 1, "iItemId": 200090, "iHeroId": 0},
        {"iItemUid": 2, "iItemId": 200091, "iHeroId": 0},
        {"iItemUid": 3, "iItemId": 200092, "iHeroId": 100194},   # 穿着，不算
        {"iItemUid": 4, "iItemId": 200090, "iHeroId": 0},        # 同款，不算
    ]
    chk(feedable_count(arts, exclude_uid=1, exclude_item_id=200090) == 1,
        "可吃 1 件（排除自己 + 同款 + 穿着）")
    chk(feedable_count(arts, exclude_uid=1, exclude_item_id=200090, elite=2) == 3,
        "再加 2 个精英货币 = 3")
    chk(feedable_count(arts) == 3, "不排除任何东西时 3 件未穿戴")

    print()
    if fails:
        print("自检失败 %d 项：%s" % (len(fails), fails))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(_selftest())
