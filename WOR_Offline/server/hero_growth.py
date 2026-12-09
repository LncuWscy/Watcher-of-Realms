# -*- coding: utf-8 -*-
"""英雄养成引擎（阶段489）—— 等级 / 星级 / 技能 / 升华 / 觉醒。

【这一层要解决什么】
  阶段387~403 之后英雄**只有外观**：列表能下发 10 个英雄、点得开详情，
  但「升级」「升星」「升技能」「升华」「觉醒」五个按钮按下去游戏里毫无反应。
  根因不是服务端不会算，是三条链全断了：

    ① **CS 没接**：10465/10479/10471/10481/21951 这些请求落到通用兜底，
       客户端拿到的是空 SC，于是自己的状态机停在原地；
    ② **数值没落地**：10402 只发 iLevel/iStarLevel/iPower，iExp、
       iSublimLevel、iAwakeningFlag、mSkillLevel 一个都没写；
    ③ **推不到**：就算服务端改了存档，客户端也不会重拉 10401 ——
       英雄表是「登录时拉一次」的静态表（阶段478.4 已实证）。
       唯一能让客户端更新的路径是 `20008 Cmd_Push_SetHeroData`。

【客户端语义（全部有指令级证据，见 _docs/hero/客户端契约.md）】
  · `iLevel` 上限由**星级**决定：`CData_UpStar[iStarLevel].m_UpperLimit`
    实测 1★=10 / 2★=20 / 3★=30 / 4★=40 / 5★=50 / 6★=60。
    证据 GameData/HeroData#main/177 GetHeroMaxLevel（读 m_UpperLimit）
  · 升级消耗**英雄经验药水**（itemId = CurrencyType.HeroExp = **5**），
    不是「打怪攒的经验」直接灌进等级：
        IsHeroCanLevelUp #main/81 pc22-30
          R5 = CData_HeroLevel[iLevel+1].m_HeroExperience - iExp
          if R5 <= GetItemNumById(CurrencyType.HeroExp) then 可升
    也就是说 **1 瓶药水 = 1 点经验**，`iExp` 是「本级已投入的药水数」。
  · 升星消耗在 `CData_UpStar[目标星级]`：
        m_HeroConsume = 吃几个同名英雄（1/2/3/4/5）
        m_ItemConsume = 通灵体道具 id（12001/13001/14001/15001，1★→2★ 起才有）
        m_CoinConsume = [[1, 金币数]]
    证据 IsHeroCanStarUp #main/84 pc42-71（读 m_UpperLimit / m_CoinConsume /
    m_ItemConsume，并要求 iLevel < m_UpperLimit —— **必须先练满级才能升星**）
  · `mSkillLevel` 的 **key 是技能序号（1-based 下标），不是 skillId**：
        GetHeroSkillShowList #main/193 pc33  `R15['iSkillIndex'] = R11`
        GetHeroTalentLevel   #main/180 pc19  `mSkillLevel[R6-1]`
    而技能 id 来自 `CData_Unit[baseId].m_HeroSkillLevelupList`（数组）。
    第 1 个是普攻（`GetHeroGeneralSkill` 取 `m_HeroSkillNotLevelupList[0]`，
    它不在可升级列表里），所以**下标从 1 开始对应 levelupList 的元素**。
  · `iSublimLevel` = 升华（Advanced）等级，属性表 `CData_HeroAdvanced[baseId][advLv]`
    的 `m_Attributes`；实测 308 个英雄各有 1..6 级。
  · `iAwakeningFlag` 是**位掩码**：bit0=觉醒1层 … bit7=觉醒8层。
        HeroDataEx_CharactorMain#main/12 GetHeroAwakenedNumByFlag
        pc4..35 逐位 `BAND v, 1/2/4/8/16/32/64/128` 计数
    实测每英雄 5 层（Awakening 表 AwakeningID 1..5）。

【为什么 20008 必须「全字段」】
  `_HandlerMessage_Push_SetHeroData` #main/78 pc145-147 是
      `m_CharactorDatas[iHeroId] = 那条数据`   ← **整对象替换**
  字段缺一个，Lua 侧就是 nil。而 `IsHeroCanStarUp` pc117 做 `0 < iSublimLevel`，
  nil 在 Lua 5.3 里直接抛 `attempt to compare number with nil`。
  ⇒ 所有标量字段一律用 `proto2.force0()` 显式写出（含 0）。

自检：python hero_growth.py
"""
import os
import sys
import copy
import functools
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import battle_attr
import builders
import cfg469
import gamedata
import hero_cfg
import proto2

# ---------------------------------------------------------------- 常量

# CurrencyType.HeroExp 的枚举值 = itemId（common/defines 的 CurrencyType 表：
# Expe=1 Energy=2 Diamond=3 HeroExp=4 Recruitment=5 … 但**客户端比较的是 itemId**，
# 而 Item 表里 5 号就是「英雄经验药水」，cfg469.COMMON_IDS['英雄经验药水']=5）。
# 交叉验证：cfg469.HERO_EXP_POTION == 5，且 hero_cfg.item_name(5)=='英雄经验药水'。
HERO_EXP_ITEM = 5

# 金币 itemId（UpStar.m_CoinConsume 的第一列就是这个）
COIN_ID = 1

# 属性 id（与 battle_attr 的 B_* 对齐；用于把升华/觉醒的 m_Attributes 折算成 mAttr）
B_ATK, B_DEF, B_MGF, B_HP = 1, 2, 5, 7

# 觉醒最多 8 位（GetHeroAwakenedNumByFlag 的位宽）
AWAKEN_BITS = 8

# [阶段509] 装备/神器里「非血攻防」的那批属性（暴击/暴伤/增伤/攻速/治疗…）
# 折算成战力时的单价。取 1.0 点/点：暴击率 +15（=15%）与 15 点战力等值，
# 只是量级估计，目的是**单调**（穿任何一件都不能让战力下降），
# 不追求与客户端 GetHeroPowerByID 逐点一致。
POWER_PER_EXTRA_POINT = 1.0


# ---------------------------------------------------------------- 小工具
def _int(v, d=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return d


def awaken_flag(n):
    """觉醒层数 -> 位掩码。n=0 -> 0，n=3 -> 0b111 = 7。"""
    n = max(0, min(AWAKEN_BITS, _int(n)))
    return (1 << n) - 1


def awaken_count(flag):
    """位掩码 -> 已解锁层数（与客户端 GetHeroAwakenedNumByFlag 同算法）。"""
    f = max(0, _int(flag))
    return bin(f & ((1 << AWAKEN_BITS) - 1)).count("1")


def awaken_flag_for(flag, n):
    """把第 n 层加进位掩码（保留已有位）。"""
    n = max(1, min(AWAKEN_BITS, _int(n)))
    return _int(flag) | (1 << (n - 1))


# ---------------------------------------------------------------- 等级
def level_cap(hero):
    """该英雄当前的等级上限（由星级决定）。查不到返回 0 = 不限制。"""
    st = _int((hero or {}).get("iStarLevel"), 1)
    return _int(hero_cfg.level_cap(st))


def level_up_cost(hero, to_level=None):
    """从当前等级升到 to_level 需要多少经验药水（= 经验点）。

    to_level 缺省 = 当前等级 +1。
    返回 (need_exp, need_item, from_level, to_level)。
    """
    lv = max(1, _int((hero or {}).get("iLevel"), 1))
    exp = max(0, _int((hero or {}).get("iExp"), 0))
    tgt = _int(to_level) if to_level else lv + 1
    cap = level_cap(hero)
    if cap:
        tgt = min(tgt, cap)
    if tgt <= lv:
        return 0, 0, lv, lv
    # 逐级累加：每级需要 level_exp(该级) 点，扣掉本级已投入的 iExp
    need = 0
    cur = lv
    first = True
    while cur < tgt:
        e = _int(hero_cfg.level_exp(cur))
        if e <= 0:                      # 表尾（满级）
            tgt = cur
            break
        need += max(0, e - exp) if first else e
        first = False
        cur += 1
    return need, need, lv, tgt


def can_level_up(hero, to_level=None):
    """能不能升。返回 (ok, reason, cost)。

    reason 直接给玩家看的中文，避免前端再翻译一遍。

    ★ 超上限的 to_level **截断**而不是拒绝：
      客户端「快速升级」会把 `iToLevel` 算到「当前持有药水能到的最高级」，
      那个值经常比星级上限大（药水买多了）。直接拒绝 = 玩家点了没反应，
      正是本轮要修的那类症状。截断到上限后照常升到顶。
    """
    if not hero:
        return False, "英雄不存在", 0
    cap = level_cap(hero)
    lv = _int(hero.get("iLevel"), 1)
    tgt = _int(to_level) if to_level else lv + 1
    if cap and tgt > cap:
        tgt = cap
    if cap and lv >= cap:
        return False, "已达当前星级等级上限 %d（升星可提高上限）" % cap, 0
    need, _ni, _f, real = level_up_cost(hero, tgt)
    if real <= lv:
        return False, "没有可升的等级", 0
    have = gamedata.item_count(HERO_EXP_ITEM)
    if have < need:
        return False, "英雄经验药水不足（需 %d，有 %d）" % (need, have), need
    return True, "", need


def level_up(hero_id, to_level=None, auto_buy=False):
    """执行升级。返回 dict：{ok, reason, hero, cost, levels, from, to}。

    ★ 语义与客户端一致：**消耗经验药水**，不是白给等级。
      `auto_buy` 保留给 GM 面板用（跳过药水检查，直接改档），
      正常游玩路径必须走药水。
    """
    h = gamedata.hero(hero_id)
    if not h:
        return {"ok": False, "reason": "英雄不存在", "hero": None}
    ok, reason, cost = can_level_up(h, to_level)
    if not ok and not auto_buy:
        return {"ok": False, "reason": reason, "hero": h, "cost": cost}
    lv = _int(h.get("iLevel"), 1)
    cap = level_cap(h)
    tgt = _int(to_level) if to_level else lv + 1
    if cap and tgt > cap:
        tgt = cap
    _need, _ni, _f, real = level_up_cost(h, tgt)
    if real <= lv:
        return {"ok": False, "reason": "没有可升的等级", "hero": h}
    pay = 0 if auto_buy else cost
    if pay:
        if not gamedata.spend_item(HERO_EXP_ITEM, pay):
            return {"ok": False, "reason": "英雄经验药水不足", "hero": h, "cost": pay}
    # 新等级内的进度：跨级时剩余经验 = 本级已投入 + 本次投入 - 各级需求
    exp = _int(h.get("iExp"), 0) + pay
    cur = lv
    while cur < real:
        e = _int(hero_cfg.level_exp(cur))
        if e <= 0:
            break
        if exp < e:
            break
        exp -= e
        cur += 1
    with gamedata._lock:
        h["iLevel"] = cur
        h["iExp"] = max(0, exp) if cur < real else 0
        _refresh_power(h)
    if cur > lv and not auto_buy:
        import quest_taps
        quest_taps.emit('hero_exp', hero_id=int(hero_id),
                        base_id=int(h.get('iBaseId')), ups=cur - lv, gain=0)
    return {"ok": True, "reason": "", "hero": h, "cost": pay,
            "from": lv, "to": cur, "ups": cur - lv}


# ---------------------------------------------------------------- 星级
def star_cost(hero):
    """升到**下一星**的消耗。返回 dict 或 None（已满星/无配置）。

    ★ 用目标星级那一行：客户端 `CData_UpStar.GetValue_ByID(iStarLevel)` 读的是
      **当前**星级行的 m_UpperLimit（等级上限），但消耗是「升到下一星」——
      实测 UpStar 的 m_ID 1..6 里，m_ID=1 行的 m_UpperLimit=10 正好是 1★ 的上限，
      而 m_HeroConsume=1 是 1★→2★ 要吃 1 个同名英雄。
      两者在同一行，所以「升到 N 星」的消耗取 `UpStar[N-1]` 行。
    """
    if not hero:
        return None
    cur = max(1, _int(hero.get("iStarLevel"), 1))
    mx = hero_cfg.max_star() or 6
    if cur >= mx:
        return None
    row = hero_cfg.star_cost(cur)
    if not row:
        return None
    return {
        "from": cur,
        "to": cur + 1,
        "hero_consume": _int(row.get("hero_consume")),
        "item_id": _int(row.get("item_id")),
        "coin": _int(row.get("coin")),
        "upper_limit": _int(row.get("upper_limit")),
        "is_open": bool(row.get("is_open")),
    }


def can_star_up(hero, food_ids=None, use_item_num=0):
    """能不能升星。返回 (ok, reason, cost)。

    food_ids：被吃掉的英雄实例 iHeroId 列表（客户端 `vStHeroIDs`）。
    use_item_num：用几个通灵体道具顶替（客户端 `iUseItemNum`）。

    三条硬闸（全部来自客户端 IsHeroCanStarUp）：
      ① 必须**练满当前星级的上限**（iLevel >= m_UpperLimit）
      ② 金币够 m_CoinConsume
      ③ 同名英雄/通灵体数量够 m_HeroConsume
    """
    if not hero:
        return False, "英雄不存在", None
    cost = star_cost(hero)
    if not cost:
        return False, "已满星", None
    cap = _int(cost.get("upper_limit")) or level_cap(hero)
    lv = _int(hero.get("iLevel"), 1)
    if cap and lv < cap:
        return False, "需先练到 %d 级（当前 %d）" % (cap, lv), cost
    if not cost.get("is_open"):
        return False, "该星级未开放", cost
    need_hero = _int(cost.get("hero_consume"))
    # ★ [阶段489 修正] 客户端的份数判据是 **目标星级**（= m_HeroConsume 的同值）：
    #     Panel_CharactorUpStar#main/30 pc=0030..0036
    #       R1 = m_EatItemNum + #m_EatHeroIds
    #       if R1 < m_HeroData.iStarLevel then return      -- 升到 N 星要 N 份
    #   所以取两者最大值，配置里两者相等时行为不变，不等时以客户的判据为准。
    need_hero = max(need_hero, _int(cost.get("from")))
    food_ids = [int(x) for x in (food_ids or []) if int(x) != _int(hero.get("iHeroId"))]
    got = len(food_ids) + _int(use_item_num)
    if got < need_hero:
        return False, "同名英雄/通灵体不足（需 %d，给 %d）" % (need_hero, got), cost
    if _int(cost.get("coin")) > gamedata.currency().get("coin", 0):
        return False, "金币不足（需 %d）" % _int(cost.get("coin")), cost
    item_id = _int(cost.get("item_id"))
    if _int(use_item_num) > 0 and item_id:
        if gamedata.item_count(item_id) < _int(use_item_num):
            return False, "%s 不足（需 %d）" % (hero_cfg.item_name(item_id),
                                              _int(use_item_num)), cost
    # 被吃的英雄必须真实存在且不是自己
    for fid in food_ids:
        if not gamedata.hero(fid):
            return False, "被消耗的英雄 %d 不存在" % fid, cost
    return True, "", cost


def star_up(hero_id, food_ids=None, use_item_num=0, free=False):
    """执行升星。返回 dict。"""
    h = gamedata.hero(hero_id)
    ok, reason, cost = can_star_up(h, food_ids, use_item_num)
    if not ok and not free:
        return {"ok": False, "reason": reason, "hero": h, "cost": cost}
    if not cost:
        return {"ok": False, "reason": "已满星", "hero": h}
    hid = _int(h.get("iHeroId"))
    food = [int(x) for x in (food_ids or []) if int(x) != hid]
    if not free:
        gamedata.spend_currency(coin=_int(cost.get("coin")))
        item_id = _int(cost.get("item_id"))
        if _int(use_item_num) and item_id:
            gamedata.spend_item(item_id, _int(use_item_num))
        for fid in food:
            gamedata.del_hero(fid)
    with gamedata._lock:
        old = _int(h.get("iStarLevel"), 1)
        h["iStarLevel"] = min(hero_cfg.max_star() or 6, old + 1)
        # 星级变了 -> 等级上限跟着变，但等级本身不动（客户端也不动）
        _refresh_power(h)
    try:
        import quest_taps
        quest_taps.emit("hero_star", hero_id=hid,
                        base_id=_int(h.get("iBaseId")), star=h["iStarLevel"])
    except Exception:  # noqa: BLE001
        pass
    # ★ 被吃掉的英雄必须**推删除**（契约 Q5 硬约束）：
    #   20008 只做「整对象替换」，不会把已消失的 iHeroId 从客户端
    #   m_CharactorDatas / m_CharactorList 里摘掉 —— 不推 20078 就会「吃掉了还留着」。
    return {"ok": True, "reason": "", "hero": h, "cost": cost,
            "from": old, "to": h["iStarLevel"], "eaten": food}


def quick_star_up(hero_id, to_level=0, food_ids=None, use_item_num=0):
    """Apply one native batch row: pay for max level and one star together."""
    with gamedata._lock:
        h = gamedata.hero(hero_id)
        cost = star_cost(h)
        if not h or not cost:
            return {'ok': False, 'reason': 'hero missing or already max star', 'hero': h}
        cap = _int(cost.get('upper_limit')) or level_cap(h)
        target = _int(to_level)
        if target not in (0, cap):
            return {'ok': False, 'reason': 'invalid batch level target', 'hero': h}
        foods = [_int(fid) for fid in (food_ids or [])]
        count = _int(use_item_num)
        needed = max(_int(cost.get('hero_consume')), _int(cost.get('from')))
        if (count < 0 or len(set(foods)) != len(foods) or hero_id in foods
                or len(foods) + count != needed
                or (count and not _int(cost.get('item_id')))):
            return {'ok': False, 'reason': 'invalid batch materials', 'hero': h}
        in_team = {int(row[0]) for row in (gamedata.team()[1] or [])}
        for fid in foods:
            food = gamedata.hero(fid)
            if (not food or _int(food.get('bLocked')) or fid in in_team
                    or _int(food.get('iStarLevel')) != _int(h.get('iStarLevel'))):
                return {'ok': False, 'reason': 'batch material unavailable', 'hero': h}
        prospective = dict(h)
        old_level = _int(h.get('iLevel'), 1)
        exp_cost = 0
        if target and old_level < cap:
            exp_cost, _, _, real = level_up_cost(h, cap)
            if real != cap or gamedata.item_count(HERO_EXP_ITEM) < exp_cost:
                return {'ok': False, 'reason': 'hero experience insufficient', 'hero': h}
            prospective['iLevel'] = cap
        ok, reason, _ = can_star_up(prospective, foods, count)
        if not ok:
            return {'ok': False, 'reason': reason, 'hero': h}

        # Validate the entire row before charging either operation. Keep a
        # private rollback snapshot for an unexpected failure during commit.
        import state
        snapshot = state.transaction_snapshot('player', gamedata.doc())
        try:
            if exp_cost and not gamedata.spend_item(HERO_EXP_ITEM, exp_cost):
                raise ValueError('batch experience changed')
            if target and old_level < cap:
                h['iLevel'], h['iExp'] = cap, 0
            result = star_up(hero_id, foods, count)
            if not result.get('ok'):
                raise ValueError(result.get('reason'))
        except Exception as exc:
            gamedata.doc().clear()
            gamedata.doc().update(copy.deepcopy(snapshot))
            return {'ok': False, 'reason': 'batch transaction failed: %s' % exc,
                    'hero': gamedata.hero(hero_id)}
        if target and old_level < cap:
            import quest_taps
            quest_taps.emit('hero_exp', hero_id=int(hero_id),
                            base_id=int(h['iBaseId']), ups=cap-old_level, gain=0)
        result['level_cost'] = exp_cost
        return result


# ---------------------------------------------------------------- 遣散（阶段491）
# 品质 -> 兜底 SellPrice（真值层唯一值，用于 Unit 行无 m_SellPrice 时）
_QUALITY_SELL = {
    1: "1,550",            # 白
    2: "1,800",            # 绿
    3: "1,10000",          # 蓝
    4: "25,100",           # 紫
    5: "1,50000;4,100",    # 金（金币 + 钻石）
}


def _layoff_prices(base_id):
    """按 Unit.m_SellPrice 解析遣散返还：[(itemId, 数量), ...]。

    m_SellPrice 是字符串 "itemId,num;itemId,num;..."（尾部常带一个裸分号）。
    该英雄 id 缺失或值无法解析时，按品质回落 _QUALITY_SELL 兜底
    （真值层只有 14 个 distinct 值，见 _docs/muf Unit）。
    本函数放 hero_growth 而不是 hero_handlers：hero_handlers 顶层 import 了
    hero_growth（反向 import 会循环），而这里只需要 hero_cfg，它已在本模块顶部 import。
    """
    try:
        row = hero_cfg._unit().get(int(base_id)) or {}
    except Exception:  # noqa: BLE001
        row = {}
    raw = row.get("m_SellPrice")
    if not raw:
        try:
            q = int((row or {}).get("m_Quality") or 1)
        except Exception:  # noqa: BLE001
            q = 1
        raw = _QUALITY_SELL.get(q)
        if not raw:
            return []
    out = []
    for tok in str(raw).split(";"):
        tok = tok.strip()
        if not tok or "," not in tok:
            continue
        iid_s, num_s = tok.split(",", 1)
        try:
            iid, num = int(iid_s.strip()), int(num_s.strip())
        except (TypeError, ValueError):
            continue
        if iid > 0 and num > 0:
            out.append((iid, num))
    agg = {}
    for iid, num in out:
        agg[iid] = agg.get(iid, 0) + num
    return sorted(agg.items())


def layoff(hero_ids, ctx=None):
    """遣散（LayOff）—— 删除英雄实例 + 按 Unit.m_SellPrice 返还 + 登记推送。

    与 star_up 里「吃同名英雄」的 gamedata.del_hero 是**两条路**：
    del_hero 不返还也不推包；遣散要返还 SellPrice，且删除后必须推 20115。

    入参：
      hero_ids  已规整的 int 列表（handler 层已去重去空）
      ctx       业务上下文 dict（可 None）。写 hero_fired_push 供 pushes_hero_fired 消费。

    返回：(SC body, label)，与其它 handler 的返回契约一致。
    """
    ctx = ctx if isinstance(ctx, dict) else {}
    ids = sorted({int(x) for x in (hero_ids or []) if int(x) > 0})
    if not ids:
        return (proto2.enc_wrap(10488, {}), "Hero_Fired_SC(空 vHeroId)")

    hs = gamedata.heroes()
    by_id = {int(h["iHeroId"]): h for h in hs}
    targets = [by_id[i] for i in ids if i in by_id]
    if not targets:
        return (proto2.enc_wrap(10488, {}),
                "Hero_Fired_SC(实例不存在: %s)" % ids[:6])

    # ① 逐条算返还（在删除前算，避免删了查不到名字/品质）
    rewards = []           # 累计返还 [(itemId, 数量)]
    sold = []              # [(base_id, quality)] 用于任务打点
    for h in targets:
        bid = _int(h.get("iBaseId"))
        sold.append((bid, hero_cfg.hero_quality(bid)))
        for iid, num in _layoff_prices(bid):
            rewards.append((iid, num))
    agg = {}
    for iid, num in rewards:
        agg[iid] = agg.get(iid, 0) + num

    # ② 删除（含从队伍摘除，复用 gamedata.del_hero 的队伍清理语义）
    for i in ids:
        gamedata.del_hero(i)

    # ③ 返还落地（货币型自动进 currency）
    for iid, num in agg.items():
        gamedata.add_item(iid, num)

    # ④ 记账：推 20115 + 返还镜像
    box = ctx.setdefault("hero_fired_push", {})
    box["deleted"] = ids
    box["items"] = list(agg.items())
    if any(_int(i) == 1 for i in agg):
        box["coin"] = True          # 发金币推送（用当前总数，见 pushes_hero_fired）
    if any(_int(i) == 4 for i in agg):
        box["diamond"] = True
    # 存活英雄若有仍在队伍里的（del_hero 会摘被删者），不额外推 20008 也能正常；
    # 但为保险起见，若队伍成员有变化，交给上层（这里不判断 team，仅留空 heroIds）。
    #   —— 实际 20115 已经让客户端重绘列表，20008 不需要。

    gamedata.flush()

    # ⑤ 任务打点：hero_sell（任务「出售英雄」类条件，见 questengine.FILTER_FIELDS）
    try:
        import quest_taps
        for bid, q in sold:
            quest_taps._t("hero_sell", 1, base_id=bid, quality=q)
    except Exception:  # noqa: BLE001
        pass

    return (proto2.enc_wrap(10488, {}),
            "Hero_Fired_SC(遣散 %d 个，返还 %d 种: %s)"
            % (len(ids), len(agg),
               ",".join("%d×%d" % (i, n) for i, n in sorted(agg.items())[:6])))


# ---------------------------------------------------------------- 技能
# ★★★ [阶段489 ★ 实测判定] `mSkillLevel` 的 key = **0-based 下标**，
#      指向 `Unit[baseId].m_HeroSkillLevelupList`，**0 = 必杀技** ★★★
#
#   这条不是在推理上定的，是在**真客户端上判死的**（`_tools/lua_hero489_keyexp2.lua`）。
#   做法：给客户端塞一个「每个键都不同值」的 mSkillLevel，再调客户端自己的
#   `GetHeroSkillShowList` 读回来，看它把哪一位当哪个技能：
#
#       probe = { [0]=9, [1]=11, [2]=12, [3]=13, [4]=14, [5]=15,
#                 [200417]=101, [200413]=102, [200421]=103, [200420]=104 }
#       levelupList = 200417, 200413, 200421, 200420, 200490
#
#       showList（客户端实际渲染的数据）：
#           id=200420 idx=0 Lv=13   -- 普攻，读到 key 3
#           id=200417 idx=0 Lv=9    -- 必杀，读到 key 0
#           id=200413 idx=1 Lv=11   -- key 1
#           id=200421 idx=2 Lv=12   -- key 2
#           id=200490 idx=4 Lv=14   -- key 4
#
#   ⇒ 200413 在 levelupList 里是第 2 个，读到 key **1**；
#     200490 是第 5 个，读到 key **4**。**key = 0-based 下标**，一次判死。
#   （按 skillId 作键时 200413 该读到 102；按 1-based 下标该读到 12。
#     三种解释的期望值全不同，所以这个输入有判别力。）
#
#   两个「看着矛盾」的旧读法由此统一：
#     · #main/193 `R4[R11]`：R11 是 `GetHeroTalentSkill` 返回数组的下标（1-based），
#       而那个数组是 `levelupList` **table.remove 掉第 1 个**之后的 —— 所以
#       「数组下标 1」正好等于「levelupList 的 0-based 下标 1」。
#     · #main/180 `mSkillLevel[keyof(talent, skillId) - 1]`：keyof 给 1-based 位置，
#       减 1 正好换算成 **levelupList 的 0-based 下标**（对 200413 得 0）。
#       ⇒ 两处都不矛盾，统一约定就是：**键 = levelupList 的 0-based 下标**。
#
#   ★ 探针踩过的坑：第一版 probe 用了**字符串键** `{["0"]=9}`，而客户端是
#     `mSkillLevel[R11]` 用**数字**索引 —— Lua 里 t["1"] 和 t[1] 是两个键，
#     于是全读成 nil、面板全显示 1 级，看起来像「键是 skillId」。
#     **造数据必须与读取侧同类型**，否则实验会给出假结论。
MAIN_SKILL_KEY = 0


def skill_slots(base_id):
    """该英雄的可升级技能列表：[{key, index, skill_id, max_level}]。

    `key`（写进 `mSkillLevel` 的键）= 该技能在 `m_HeroSkillLevelupList` 里的
    **0-based 下标**；`index` 是同一个值的历史别名（老调用方还在用）。
    """
    out = []
    for i, sid in enumerate(hero_cfg.hero_skills(base_id) or []):
        sid = _int(sid)
        mx = _int(hero_cfg.skill_max_level(sid))
        if sid <= 0 or mx <= 0:
            continue
        out.append({"key": i, "index": i, "skill_id": sid, "max_level": mx})
    return out


def skill_level(hero, key):
    """读某技能当前等级（缺省 1）。key = skillId（或 0 = 必杀技）。"""
    m = (hero or {}).get("mSkillLevel") or {}
    for k, v in m.items():
        if _int(k) == _int(key):
            return max(1, _int(v))
    return 1


def skill_up_num(hero):
    """已累计的「技能升级次数」。= 1 + Σ(每技能等级-1)。

    真值：`GetSkillUpNum`（#main/163 pc=0007..0008 `1 + Σ(v-1)`）。
    这个数直接决定下一次升级要多少道具（见 skill_cost）。
    """
    m = (hero or {}).get("mSkillLevel") or {}
    total = 1
    for v in m.values():
        total += max(0, _int(v) - 1)
    return total


def skill_item_cost(hero, up_num=None):
    """按客户端那条链算技能升级消耗：`SkillLevelUpItem[品质][累计次数]`。

    【为什么要换成这张表】
      `SkillLevelUp[skillId][level].m_RequireItem` 也在配置里，但它**和客户端 UI
      显示的消耗不是同一张表**。客户端面板
      （`Panel_CharactorSkillLevelUp#main/14 pc=0010..0013`）读的是
          GetSkillUpItems(品质, GetSkillUpNum(heroId))
      → `CData_SkillLevelUpItem.GetValue_ByQualityAndLevelupNum(品质, 次数)`
      → `m_ItemConsume` 是字符串 "13003,5;13002,1"（分号分段、逗号分 id/数量）。
      如果服务端按另一张表扣，就会出现「UI 显示够、服务端拒绝」或反过来 —— 
      比直接报错更难排查。所以以 UI 那张表为准。
    """
    if not hero:
        return []
    n = _int(up_num) if up_num else skill_up_num(hero)
    q = _int(hero_cfg.hero_quality(hero.get("iBaseId")))
    if q < 3:              # 客户端 `GetSkillUpItems` pc=0054 对 品质<2 直接报错
        return []
    rows = hero_cfg.skill_levelup_item(q, n)
    return [[_int(a), _int(b)] for a, b in (rows or [])]


def skill_cost(hero, key, to_level=None):
    """升某技能到 to_level 的消耗。返回 dict 或 None。

    两段判据（都是真值）：
      · 英雄等级门槛：`SkillLevelUp[skillId][tgt].m_HeroLevel`
      · 消耗：`SkillLevelUpItem[品质][累计升级次数]`（与客户端 UI 同表）
    """
    if not hero:
        return None
    slots = {s["key"]: s for s in skill_slots(hero.get("iBaseId"))}
    slot = slots.get(_int(key))
    if not slot:
        return None
    cur = skill_level(hero, key)
    tgt = _int(to_level) if to_level else cur + 1
    tgt = min(tgt, slot["max_level"])
    if tgt <= cur:
        return None
    row = hero_cfg.skill_levelup(slot["skill_id"], tgt) or {}
    return {
        "key": _int(key),
        "skill_id": slot["skill_id"],
        "from": cur,
        "to": tgt,
        "hero_level": _int(row.get("hero_level")),
        "require": skill_item_cost(hero),
        # 金币也和品质挂钩，且**只有服务端会真的扣**（客户端 UseAndBuyItem 只做本地检查）
        "coin": hero_cfg.skill_coin_cost(hero_cfg.hero_quality(hero.get("iBaseId"))),
        "max_level": slot["max_level"],
    }


def can_skill_up(hero, key, to_level=None):
    if not hero:
        return False, "英雄不存在", None
    c = skill_cost(hero, key, to_level)
    if not c:
        return False, "该技能已满级或不存在", None
    if c["hero_level"] and _int(hero.get("iLevel"), 1) < c["hero_level"]:
        return False, "英雄等级需达到 %d" % c["hero_level"], c
    for iid, num in c["require"]:
        if gamedata.item_count(iid) < num:
            return False, "%s 不足（需 %d）" % (hero_cfg.item_name(iid), num), c
    if c["coin"] and gamedata.currency().get("coin", 0) < c["coin"]:
        return False, "金币不足（需 %d）" % c["coin"], c
    return True, "", c


def skill_up(hero_id, key, to_level=None, free=False):
    """升一个技能。返回 dict。"""
    h = gamedata.hero(hero_id)
    ok, reason, c = can_skill_up(h, key, to_level)
    if not ok and not free:
        return {"ok": False, "reason": reason, "hero": h, "cost": c}
    if not c:
        return {"ok": False, "reason": "该技能已满级", "hero": h}
    if not free:
        for iid, num in c["require"]:
            gamedata.spend_item(iid, num)
        if c["coin"]:
            gamedata.spend_currency(coin=c["coin"])
    with gamedata._lock:
        m = h.setdefault("mSkillLevel", {})
        # 键统一用字符串写盘（JSON 的 object 键只能是字符串），读的时候用 _int 比
        m[str(c["key"])] = int(c["to"])
        _refresh_power(h)
    try:
        import quest_taps
        quest_taps.emit("skill_up", hero_id=_int(h.get("iHeroId")),
                        base_id=_int(h.get("iBaseId")))
        if not free:
            import quest_progress
            for iid, num in c['require']:
                quest_progress.record('skill_material', num, item_id=int(iid))
    except Exception:  # noqa: BLE001
        pass
    return {"ok": True, "reason": "", "hero": h, "cost": c,
            "key": c["key"], "skill_id": c["skill_id"],
            "from": c["from"], "to": c["to"]}


def skill_up_all(hero_id, free=False):
    """一键把所有能升的技能升一级。返回 [{key, from, to}]。"""
    h = gamedata.hero(hero_id)
    if not h:
        return []
    done = []
    for slot in skill_slots(h.get("iBaseId")):
        ok, _r, c = can_skill_up(h, slot["key"])
        if not ok:
            continue
        res = skill_up(hero_id, slot["key"], free=free)
        if res.get("ok"):
            done.append({"key": c["key"], "from": c["from"], "to": c["to"]})
    return done


# ---------------------------------------------------------------- 升华
def sublim_max(hero):
    """该英雄的升华上限（配置真值；无配置返回 0）。"""
    if not hero:
        return 0
    return _int(hero_cfg.adv_max(hero.get("iBaseId")))


def sublim_attrs(hero, level=None):
    """升华到 level 给的属性加成 {attrId: value}。"""
    if not hero:
        return {}
    lv = _int(level) if level is not None else _int(hero.get("iSublimLevel"), 0)
    if lv <= 0:
        return {}
    return dict(hero_cfg.adv_attrs(hero.get("iBaseId"), lv) or {})


def sublim_cost(hero):
    """当前英雄升到下一进阶等级所需的配置材料。"""
    if not hero:
        return None
    return hero_cfg.advanced_cost(
        hero.get("iBaseId"), _int(hero.get("iSublimLevel"), 0) + 1)


def can_sublim_up(hero, free=False):
    if not hero:
        return False, "英雄不存在"
    cur = _int(hero.get("iSublimLevel"), 0)
    mx = sublim_max(hero)
    if mx <= 0:
        return False, "该英雄没有升华配置"
    if cur >= mx:
        return False, "已满升华（%d 级）" % mx
    if not free:
        cost = sublim_cost(hero)
        if not cost:
            return False, "缺少进阶消耗配置"
        for iid, num in cost.get("items") or []:
            have = gamedata.item_count(iid)
            if have < num:
                return False, "%s 不足（需 %d，现有 %d）" % (
                    hero_cfg.item_name(iid), num, have)
    return True, ""


def sublim_up(hero_id, free=False):
    """升华一级；按 Advanced 真表校验并原子扣除全部纹章材料。"""
    h = gamedata.hero(hero_id)
    ok, reason = can_sublim_up(h, free=free)
    if not ok:
        return {"ok": False, "reason": reason, "hero": h}
    cost = sublim_cost(h)
    with gamedata._lock:
        if not free:
            # 锁内再核对一次，确保多材料消耗不会出现扣一半才失败。
            for iid, num in cost.get("items") or []:
                if gamedata.item_count(iid) < num:
                    return {"ok": False, "reason": "材料不足", "hero": h, "cost": cost}
            for iid, num in cost.get("items") or []:
                if not gamedata.spend_item(iid, num):
                    return {"ok": False, "reason": "材料不足", "hero": h, "cost": cost}
        old = _int(h.get("iSublimLevel"), 0)
        h["iSublimLevel"] = old + 1
        _refresh_power(h)
    try:
        import quest_taps
        quest_taps.emit("hero_advance", hero_id=_int(h.get("iHeroId")),
                        base_id=_int(h.get("iBaseId")),
                        profession=hero_cfg.hero_profession(h.get("iBaseId")))
    except Exception:  # noqa: BLE001
        pass
    return {"ok": True, "reason": "", "hero": h,
            "from": old, "to": h["iSublimLevel"],
            "attrs": sublim_attrs(h), "cost": cost}


SUBLIM_MAX_ITEM_ID = 1006


def direct_sublim_up(hero_id):
    """Use one promotion Max material, never ordinary promotion materials."""
    with gamedata._lock:
        h = gamedata.hero(hero_id)
        target = sublim_max(h)
        old = _int((h or {}).get("iSublimLevel"), 0)
        if not h or target <= 0:
            return {"ok": False, "reason": "no promotion configuration", "hero": h}
        if old >= target:
            return {"ok": False, "reason": "already at maximum promotion", "hero": h}
        if not gamedata.spend_item(SUBLIM_MAX_ITEM_ID, 1):
            return {"ok": False, "reason": "promotion Max book required", "hero": h}
        h["iSublimLevel"] = target
        _refresh_power(h)
    import quest_taps
    quest_taps.emit("hero_advance", hero_id=_int(h.get("iHeroId")),
                    base_id=_int(h.get("iBaseId")),
                    profession=hero_cfg.hero_profession(h.get("iBaseId")))
    return {"ok": True, "reason": "", "hero": h, "from": old, "to": target}


# ---------------------------------------------------------------- 觉醒
@functools.lru_cache(maxsize=1)
def awaken_return_config():
    raw = next(r['m_Paramter'] for r in hero_cfg._rows('CommonConfig')
               if r['Config'] == 'vHeroAwakeReturnItem')
    return {int(quality): int(item) for quality, item in
            (part.split(',') for part in raw.split(';') if part)}


def awaken_return_items(heroes):
    config = awaken_return_config()
    totals = {}
    for hero in heroes:
        item = config.get(battle_attr.hero_quality(hero['iBaseId']))
        if item:
            totals[item] = totals.get(item, 0) + 1
    return sorted(totals.items())


def awaken_rows(hero):
    """该英雄的觉醒行（按 AwakeningID 升序）。"""
    if not hero:
        return []
    return hero_cfg.awakening_rows(hero.get("iBaseId")) or []


def awaken_max(hero):
    rows = awaken_rows(hero)
    return max((_int(r.get("awakening_id")) for r in rows), default=0)


def _awaken_layers(hero, slot=None, quick=False):
    """Expand normal bit flags or a quick target level into missing layers."""
    rows = {_int(r.get("awakening_id")): r for r in awaken_rows(hero)}
    if not rows:
        return False, "该英雄没有觉醒配置", [], rows
    flag = _int((hero or {}).get("iAwakeningFlag"), 0)
    raw = _int(slot) if slot not in (None, "") else 0
    max_level = min(AWAKEN_BITS, max(rows))
    if quick:
        # uiTargetSlotId is a plain awakening level (1..5), not iAwakeningFlag.
        # Treating target 5 as a bit mask makes bit_length(5) == 3, which is
        # exactly the "quick awaken shows V but only applies III" regression.
        target = raw if raw > 0 else awaken_count(flag) + 1
        if target < 1 or target > max_level:
            return False, "快速觉醒目标 %d 超出配置（最高 %d）" % (
                target, max_level), [], rows
        requested = [lv for lv in range(1, target + 1)
                     if not (flag & (1 << (lv - 1)))]
    else:
        max_mask = (1 << max_level) - 1
        if raw < 0 or raw & ~max_mask:
            return False, "觉醒位掩码 %d 超出配置" % raw, [], rows
        if raw == 0:
            target = awaken_count(flag) + 1
            requested = [target]
        else:
            requested = [lv for lv in range(1, AWAKEN_BITS + 1)
                         if raw & (1 << (lv - 1))
                         and not (flag & (1 << (lv - 1)))]
    if not requested:
        return False, "请求的觉醒层已解锁", [], rows
    opening = set(requested)
    for lv in requested:
        if lv not in rows:
            return False, "第 %d 层不存在（最高 %d）" % (lv, max(rows)), [], rows
        for lower in range(1, lv):
            if not (flag & (1 << (lower - 1))) and lower not in opening:
                return False, "需先完成觉醒 %d" % lower, [], rows
    return True, "", requested, rows


def _awaken_plan(hero, slot=None, cost_item_id=0, cost_hero_ids=None,
                 free=False, quick=False):
    """完整校验一次觉醒，返回不会产生部分扣费的执行计划。"""
    if not hero:
        return False, "英雄不存在", None
    ok, reason, layers, rows = _awaken_layers(hero, slot, quick)
    if not ok:
        return False, reason, None
    plan = {"layers": layers, "rows": rows, "items": {}, "heroes": []}
    if free:
        return True, "", plan

    item_id = _int(cost_item_id)
    hero_ids = [_int(x) for x in (cost_hero_ids or []) if _int(x) > 0]
    if item_id and hero_ids:
        return False, "觉醒材料路线冲突", None

    if hero_ids:
        if len(set(hero_ids)) != len(hero_ids):
            return False, "献祭英雄不能重复", None
        target_id = _int(hero.get("iHeroId"))
        target_base = _int(hero.get("iBaseId"))
        for hid in hero_ids:
            sacrifice = gamedata.hero(hid)
            if hid == target_id:
                return False, "不能献祭目标英雄", None
            if not sacrifice:
                return False, "被消耗的英雄 %d 不存在" % hid, None
            if _int(sacrifice.get("iBaseId")) != target_base:
                return False, "被消耗的英雄 %d 不是同名英雄" % hid, None
            if _int(sacrifice.get("bLocked")):
                return False, "被消耗的英雄 %d 已锁定" % hid, None
        plan["heroes"] = hero_ids
        return True, "", plan

    if item_id:
        total = 0
        for lv in layers:
            matches = [(_int(iid), max(0, _int(num)))
                       for iid, num in (rows[lv].get("items") or [])
                       if _int(iid) == item_id]
            if not matches:
                return False, "物品 %d 不是第 %d 层的觉醒材料" % (item_id, lv), None
            total += sum(num for _iid, num in matches)
        if gamedata.item_count(item_id) < total:
            return False, "%s 不足（需 %d）" % (hero_cfg.item_name(item_id), total), None
        if total:
            plan["items"][item_id] = total
        return True, "", plan

    # 兼容服务端内部旧调用：每层从配置的替代材料中确定性选择第一个够用的。
    remaining = {}
    for lv in layers:
        picked = None
        for iid, num in (rows[lv].get("items") or []):
            iid, num = _int(iid), max(0, _int(num))
            left = remaining.setdefault(iid, gamedata.item_count(iid))
            if left >= num:
                picked = (iid, num)
                break
        if picked is None and (rows[lv].get("items") or []):
            return False, "第 %d 层觉醒材料不足" % lv, None
        if picked:
            iid, num = picked
            remaining[iid] -= num
            plan["items"][iid] = plan["items"].get(iid, 0) + num
    return True, "", plan


def can_awaken(hero, slot=None, cost_item_id=0, cost_hero_ids=None,
               free=False, quick=False):
    """能不能解锁觉醒；物品列表中的各项是替代路线，不是全部都要。"""
    ok, reason, plan = _awaken_plan(hero, slot, cost_item_id, cost_hero_ids,
                                    free, quick)
    row = None
    if plan and plan.get("layers"):
        row = plan["rows"].get(plan["layers"][-1])
    return ok, reason, row


def awaken(hero_id, slot=None, free=False, cost_item_id=0,
           cost_hero_ids=None, quick=False):
    """解锁觉醒。客户端必须选物品或同名英雄路线；旧内部调用自动选可用物品。"""
    with gamedata._lock:
        h = gamedata.hero(hero_id)
        ok, reason, plan = _awaken_plan(h, slot, cost_item_id, cost_hero_ids,
                                        free, quick)
        if not ok:
            return {"ok": False, "reason": reason, "hero": h}
        foods = [copy.deepcopy(gamedata.hero(hid)) for hid in plan['heroes']]
        returned = awaken_return_items(foods)
        snapshot = copy.deepcopy(gamedata.doc())
        old_flag = int(h.get('iAwakeningFlag') or 0)
        eaten = []
        try:
            for iid, num in plan["items"].items():
                if not gamedata.spend_item(iid, num):
                    raise ValueError('awakening material changed')
            for hid in plan["heroes"]:
                if not gamedata.del_hero(hid):
                    raise ValueError('awakening sacrifice changed')
                eaten.append(hid)
            for lv in plan["layers"]:
                h["iAwakeningFlag"] = awaken_flag_for(
                    _int(h.get("iAwakeningFlag"), 0), lv)
            for iid, num in returned:
                gamedata.add_item(iid, num)
            _refresh_power(h)
            key = '%d:%d:%d' % (hero_id, old_flag, h['iAwakeningFlag'])
            gamedata.doc().setdefault('awakeningReceipts', {})[key] = {
                'version': 1, 'at': int(time.time()), 'target': int(hero_id),
                'from': old_flag, 'to': h['iAwakeningFlag'],
                'foods': [{'uid': f['iHeroId'], 'base': f['iBaseId'],
                           'star': f['iStarLevel']} for f in foods],
                'items': dict(plan['items']), 'returns': returned}
        except Exception as exc:
            gamedata.doc().clear()
            gamedata.doc().update(snapshot)
            return {'ok': False, 'reason': 'awakening transaction failed: %s' % exc,
                    'hero': gamedata.hero(hero_id)}
    last_row = plan["rows"].get(plan["layers"][-1])
    return {"ok": True, "reason": "", "hero": h,
            "slot": _int(slot), "layers": list(plan["layers"]),
            "flag": h["iAwakeningFlag"], "eaten": eaten,
            "returns": returned,
            "attrs": dict((last_row or {}).get("attrs") or {})}


# ---------------------------------------------------------------- 战力
def _refresh_power(h):
    """重算并写回 iPower —— **客户端真公式**（阶段510 换成 `hero_power`）。

    ★★ 为什么整套换掉 ★★
      旧实现是一堆自造的线性加权（HP×0.25 + ATK×2 + DEF + MGF，
      再叠加「升华/觉醒/技能的粗估」）。它与客户端 `GetHeroPowerByID`
      **没有任何关系**，所以列表里的战力与英雄详情面板里的战力永远对不上 ——
      这就是用户反馈的「英雄自身战力也不对」。

      现在一律委托 `hero_power.hero_power()`，它逐指令复刻了
      `HeroDataEx_Power.lua` 的 proto#7/#8（见该模块头部的反汇编摘录）。
      好处是：服务端算的数与客户端面板**同源**，将来调参也只有一处。

    保留 `_power_fingerprint` 那套廉价跳过机制（见 refresh_all_if_changed）。
    """
    if not h:
        return 0
    try:
        import hero_power
        p = hero_power.hero_power(
            _int(h.get("iBaseId")),
            max(1, _int(h.get("iStarLevel"), 1)),
            max(1, _int(h.get("iLevel"), 1)),
            sublim=_int(h.get("iSublimLevel"), 0),
            awaken_flag=_int(h.get("iAwakeningFlag"), 0),
            hero_id=_int(h.get("iHeroId")) or None,
            skill_lvs=h.get("mSkillLevel") or None,
        )
    except Exception as e:                              # noqa: BLE001
        # Preserve a previously valid value if configuration cannot be read.
        print("[hero_growth] 战力计算失败 hero=%s: %r"
              % (h.get("iHeroId"), e))
        return max(1, _int(h.get("iPower")))
    if p <= 0:
        return max(1, _int(h.get("iPower")))
    old = _int(h.get("iPower"))
    h["iPower"] = max(1, int(p or 0))
    if old != h["iPower"]:
        gamedata.state.set("player", gamedata.doc())
        gamedata.state.mark_dirty()
    return h["iPower"]


def refresh_all():
    """把所有英雄的 iPower 重算一遍（改了公式或老档补齐时用）。返回条数。"""
    n = 0
    for h in gamedata.heroes():
        _refresh_power(h)
        n += 1
    return n


def refresh_missing_power():
    """只补算没有有效 iPower 的英雄，绝不覆盖存档里的已有战力。"""
    n = 0
    for h in gamedata.heroes():
        if _int(h.get("iPower"), 0) > 0:
            continue
        _refresh_power(h)
        n += 1
    return n


# 上次重算时的「战力相关输入」指纹。见 refresh_all_if_changed。
_POWER_FP = {"v": None}

# Persisted power values are already produced by this module for the current
# save format.  Without a marker, every server restart treated a large roster
# as stale and recalculated every hero before the first 10401 response.
POWER_SCHEMA_VERSION = 2


def _power_fingerprint(d=None):
    """会影响 iPower 的那些输入的一个指纹（只读）。

    为什么要指纹而不是每次 load 都重算：
      `_refresh_power` 对每个英雄都会调 `hero_gear_attr.gear_delta`，
      而后者要遍历装备表 + 神器表。312 英雄 × 609 装备 ≈ 每次 load 0.7 秒。
      而**绝大多数 load 之间什么都没变** —— 每次重算纯属白烧。
      指纹只读几个标量：英雄数、装备数/神器数、以及每件装备的
      (uid, itemId, star, level, heroId, locked) 与每件神器的
      (uid, itemId, level, stage, heroId)。
      还包括英雄养成、实际词条、精炼、图鉴领奖及皮肤持有状态。

      指纹一致 => 上次算出来的 iPower 依然正确 => 跳过。
      这条与 `equip_store.repair` 的「幂等且廉价」同一个思路。
    """
    d = d if d is not None else gamedata.doc()
    hs = d.get("heroes") or []
    parts = [tuple((h.get("iHeroId"), h.get("iBaseId"), h.get("iLevel"),
                    h.get("iStarLevel"), h.get("iSublimLevel"),
                    h.get("iAwakeningFlag"), h.get("mSkillLevel"),
                    h.get("iPower"))
                   for h in hs),
             d.get("camp_perfect_reward"), d.get("skins"), d.get("stages"), d.get("pantheon"),
             os.environ.get("WOR_FUNC_UNLOCK", "progressive")]
    for e in d.get("equips") or []:
        parts.append((e.get("iItemUid"), e.get("iItemId"), e.get("iStarLvl"),
                      e.get("iLevel"), e.get("iHeroId"), e.get("bLocked"),
                      e.get("iExtraMasterAttrValue"), e.get("vMasterAttrList"),
                      e.get("vViceAttrList"), e.get("iVaryEffectId"),
                      e.get("iExclusiveEffectId")))
    parts.append("|")
    for a in d.get("artifacts") or []:
        parts.append((a.get("iItemUid"), a.get("iItemId"), a.get("iLevel"),
                      a.get("iStageLvl"), a.get("iHeroId"),
                      a.get("vRefineAttrs"), a.get("vDarkAttrs")))
    return hash(repr(parts))


def refresh_all_if_changed(d=None):
    """只在「战力相关输入」变了时才 refresh_all。返回重算条数（跳过时 0）。

    在英雄列表请求阶段调用，而不是配置尚未就绪的存档装载阶段。
    """
    d = d if d is not None else gamedata.doc()
    fp = _power_fingerprint(d)
    if _POWER_FP["v"] == fp:
        return 0

    # Keep the first hero-list request cheap after a restart.  Existing saves
    # carry a valid iPower for every hero; mutation handlers still invalidate
    # the in-process fingerprint and recalculate the affected heroes.  An
    # explicit schema bump (or a missing power) continues to force a full
    # migration when the formula changes.
    heroes = d.get("heroes") or []
    schema = int(d.get("hero_power_schema") or 0)
    if heroes and schema in (0, POWER_SCHEMA_VERSION) \
            and all(_int(h.get("iPower"), 0) > 0 for h in heroes):
        if schema != POWER_SCHEMA_VERSION:
            d["hero_power_schema"] = POWER_SCHEMA_VERSION
            try:
                gamedata.state.mark_dirty()
            except Exception:  # noqa: BLE001
                pass
        _POWER_FP["v"] = fp
        return 0

    n = refresh_all()
    d["hero_power_schema"] = POWER_SCHEMA_VERSION
    try:
        gamedata.state.mark_dirty()
    except Exception:  # noqa: BLE001
        pass
    # Remember the refreshed output too, so an accidental stale-power write
    # cannot hide behind otherwise unchanged development/equipment inputs.
    _POWER_FP["v"] = _power_fingerprint(d)
    return n


# ---------------------------------------------------------------- 材料包
# 【为什么私服必须有一个「补养成材料」的入口】
#   真机上第一次跑验收就撞到这条：
#       21951 觉醒 -> 拒绝：传说英雄魂石 不足（需 1）
#       10471 技能 -> 拒绝：金币 不足（需 4）
#       10405 升星 -> 拒绝：需先练到 50 级（当前 7）
#       10465 练满 -> 拒绝：英雄经验药水 不足（需 269100，有 110）
#   四条全是**正确的游戏经济拒绝**，但玩家的体感就是「养成系统还是没反应」。
#   私服没有日常产出，所以必须能一次性把材料补齐 ——
#   这不是作弊，是把「正式服靠时间攒的东西」直接发到位。
GROWTH_MATERIALS = {
    # itemId: 一次补多少（够把 1~2 个英雄从零养成到满）
    HERO_EXP_ITEM: 2_000_000,     # 5  英雄经验药水（1 瓶 = 1 经验）
    12001: 200,                   # 2星通灵体（1★→2★ 的升星材料）
    13001: 200,                   # 3星通灵体
    14001: 200,                   # 4星通灵体
    15001: 200,                   # 5星通灵体
    16001: 50,                    # 稀有英雄魂石（觉醒）
    16002: 50,                    # 史诗英雄魂石
    16003: 50,                    # 传说英雄魂石
    16007: 50,                    # 传说英雄魂晶
    # ★ [阶段489 修正] 技能升级**不是**花金币，是花「技能粉尘/晶石」——
    #   客户端面板走 `SkillLevelUpItem[品质][累计次数]`（与 `SkillLevelUp` 那张表
    #   不是一回事）。第一次实机验收就是卡在 `传说技能粉尘 不足（需 10）`。
    #   这 6 个 id 是把 SkillLevelUpItem 全表 40 行里出现过的 id 并集（实测）。
    13002: 300,                   # 稀有技能晶石
    13003: 2000,                  # 稀有技能粉尘
    13004: 2000,                  # 史诗技能粉尘
    13005: 2000,                  # 传说技能粉尘
    14002: 300,                   # 史诗技能晶石
    15002: 300,                   # 传说技能晶石
}
# 每个英雄各自专属的觉醒魂石（602034 = 哈苏魂石 这种），按 baseId 现算
AWAKEN_HERO_STONE_BASE = 600000


def hero_stone_id(base_id):
    """该英雄的专属魂石 id（602034 这种）。取不到返回 0。

    取值规律来自 Awakening 表实测：m_AwakeningItem 里的 `600000 + heroBaseId`。
    不是猜的 —— 2034 -> 602034，且 Item 表里 602034 的名字正是「哈苏魂石」
    （哈苏 = baseId 2034），其它英雄同构。
    """
    try:
        rows = hero_cfg.awakening_rows(int(base_id))
    except Exception:  # noqa: BLE001
        rows = []
    for r in rows:
        for iid, _n in (r.get("items") or []):
            if int(iid) >= AWAKEN_HERO_STONE_BASE:
                return int(iid)
    return 0


def growth_materials(base_ids=None, times=1):
    """补齐养成材料。返回 {itemId: 本次补的数量}。

    base_ids: 要顺带补「专属觉醒魂石」的英雄（缺省 = 玩家已拥有的全部）。
    times: 倍率（GM 面板的「补几份」）。
    """
    times = max(1, _int(times, 1))
    gained = {}
    for iid, num in GROWTH_MATERIALS.items():
        n = int(num) * times
        gamedata.add_item(iid, n)
        gained[iid] = n
    # 货币型（1/3/4 走 currency，add_item 已自动路由）
    gamedata.add_currency(coin=5_000_000 * times, diamond=5000 * times,
                          energy=2000 * times)
    gained[1] = 5_000_000 * times
    # 专属觉醒魂石
    ids = base_ids if base_ids is not None else [h["iBaseId"] for h in gamedata.heroes()]
    stones = {}
    for bid in set(int(x) for x in (ids or [])):
        sid = hero_stone_id(bid)
        if sid:
            stones[sid] = 60 * times
    for sid, n in stones.items():
        gamedata.add_item(sid, n)
        gained[sid] = n
    return gained


# ---------------------------------------------------------------- 下发
def hero_row(h):
    """存档里的一条英雄 -> `CmdHeroData` 的完整字段（20008/10402 共用）。

    ★★ 所有标量都用 force0 写出 ★★
      `_HandlerMessage_Push_SetHeroData` 是整对象替换，缺字段 = nil，
      而客户端 `IsHeroCanStarUp` 会做 `0 < iSublimLevel`（nil 直接抛）。
      详见模块头「为什么 20008 必须全字段」。
    """
    if not h:
        return {}
    row = {
        "iHeroId": _int(h.get("iHeroId")),
        "iBaseId": _int(h.get("iBaseId")),
        "iLevel": max(1, _int(h.get("iLevel"), 1)),
        "iExp": proto2.force0(max(0, _int(h.get("iExp"), 0))),
        "iPower": _int(h.get("iPower")),
        "iStarLevel": max(1, _int(h.get("iStarLevel"), 1)),
        "iSublimLevel": proto2.force0(max(0, _int(h.get("iSublimLevel"), 0))),
        "iAwakeningFlag": proto2.force0(max(0, _int(h.get("iAwakeningFlag"), 0))),
        "iLastFightTime": proto2.force0(_int(h.get("iLastFightTime"), 0)),
        "iHeroRewardFlag": proto2.force0(_int(h.get("iHeroRewardFlag"), 0)),
        "iSkinId": proto2.force0(_int(h.get("iSkinId"), 0)),
        "uiHeroShapeId": proto2.force0(_int(h.get("uiHeroShapeId"), 0)),
        "bLike": proto2.force0(1 if h.get("bLike") else 0),
        "bIsHiddenShape": proto2.force0(1 if h.get("bIsHiddenShape") else 0),
    }
    gt = _int(h.get("iGetTime"), 0)
    if gt:
        row["iGetTime"] = gt
    # mSkillLevel：键必须是**字符串数字**（JSON 落档后是字符串），
    #   值 int。空表也写（否则客户端 GetSkillUpNum 遍历 nil 抛错）。
    m = {}
    for k, v in (h.get("mSkillLevel") or {}).items():
        m[str(_int(k))] = max(1, _int(v))
    if m:
        row["mSkillLevel"] = m
    # vEquipSlot：穿在身上的装备 uid 列表
    eq = h.get("vEquipSlot") or []
    if eq:
        row["vEquipSlot"] = [_int(x) for x in eq]
    return row


def hero_rows(heroes=None):
    return [hero_row(h) for h in (heroes if heroes is not None else gamedata.heroes())]


def push_bodies(hero_ids=None):
    """养成改动后要发的推送：[(op, body, label)]。

    ★ 只发 20008。**不要**再发 20117（阶段478.1 已证：它会让客户端多建一个实例）
      也不要发 20060（那是整表替换，会清掉客户端本地未提交的状态）。
    """
    if hero_ids is None:
        hs = gamedata.heroes()
    else:
        want = {_int(x) for x in hero_ids}
        hs = [h for h in gamedata.heroes() if _int(h.get("iHeroId")) in want]
    if not hs:
        return []
    for hero in hs:
        _refresh_power(hero)
    rows = [hero_row(h) for h in hs]
    return [(20008, builders.push_hero_data(rows),
             "Push_SetHeroData(养成 %d 个: %s)"
             % (len(rows), ",".join(str(r["iHeroId"]) for r in rows[:6])))]


# ---------------------------------------------------------------- 自检
def _selftest():
    import tempfile
    import state

    # ★ [阶段494] 本自检断言的是**有限经济语义**（「无药水时拒绝」「扣了 200 瓶」），
    #   而无限资源模式（默认开）会让 item_count(5) 恒为 INF_VAL、扣费直接放行 ——
    #   于是这些断言必然失败。那不是 bug，是**测试与运行模式不匹配**。
    #   这里显式切到有限模式。要看无限模式的行为，用
    #   `_gm/_selftest_client_semantics.py` 的 ④/⑤ 两组断言。
    _inf_saved = gamedata.INF_ENABLED
    gamedata.INF_ENABLED = False

    fails = []

    def chk(cond, msg, extra=""):
        if cond:
            print("   [OK] %s %s" % (msg, extra))
        else:
            print("   [!!] %s %s" % (msg, extra))
            fails.append(msg)

    tmp = tempfile.mkdtemp(prefix="wor_hg_")
    state.SAVE_PATH = os.path.join(tmp, "save.json")
    gamedata._D = None
    gamedata.load()
    gamedata.seed_heroes()

    print("① 配置真值")
    chk(hero_cfg.max_level() == 60, "max_level=60", hero_cfg.max_level())
    chk(hero_cfg.max_star() == 6, "max_star=6", hero_cfg.max_star())
    chk(hero_cfg.level_cap(1) == 10 and hero_cfg.level_cap(6) == 60,
        "level_cap 1★=10 6★=60",
        "%s/%s" % (hero_cfg.level_cap(1), hero_cfg.level_cap(6)))

    print("② 觉醒位掩码")
    chk(awaken_flag(0) == 0 and awaken_flag(1) == 1 and awaken_flag(3) == 7,
        "awaken_flag 0/1/3 -> 0/1/7")
    chk(awaken_count(7) == 3 and awaken_count(0) == 0, "awaken_count 7->3 0->0")
    chk(awaken_flag_for(1, 3) == 5, "flag_for(1,3)=5", awaken_flag_for(1, 3))

    print("③ 升级（消耗经验药水）")
    h = gamedata.heroes()[0]
    hid = h["iHeroId"]
    gamedata.doc()["items"][str(HERO_EXP_ITEM)] = 0
    ok, reason, cost = can_level_up(h, 2)
    chk(not ok and "药水不足" in reason, "无药水时拒绝", reason)
    need = level_up_cost(h, 2)[0]
    chk(need == hero_cfg.level_exp(1), "1->2 需要 %d 点" % need, need)
    gamedata.doc()["items"][str(HERO_EXP_ITEM)] = 100000
    res = level_up(hid, 2)
    chk(res["ok"] and res["to"] == 2, "升级成功 -> 2 级", res.get("reason"))
    chk(gamedata.item_count(HERO_EXP_ITEM) == 100000 - need, "扣了 %d 药水" % need,
        gamedata.item_count(HERO_EXP_ITEM))
    chk(gamedata.hero(hid)["iLevel"] == 2, "存档 iLevel=2")

    print("④ 等级上限由星级决定")
    h = gamedata.hero(hid)
    cap = level_cap(h)
    gamedata.doc()["items"][str(HERO_EXP_ITEM)] = 10 ** 9
    res = level_up(hid, cap + 5)
    chk(res.get("to") == cap, "升级被星级上限截断到 %d" % cap, res.get("to"))
    ok, reason, _c = can_level_up(gamedata.hero(hid), cap + 1)
    chk(not ok and "上限" in reason, "满级后再升被拒", reason)

    print("⑤ 升星（必须满级 + 金币 + 同名英雄）")
    h = gamedata.hero(hid)
    st = _int(h["iStarLevel"])
    c = star_cost(h)
    chk(c is not None and c["to"] == st + 1, "有升星消耗", c)
    if c:
        ok, reason, _cc = can_star_up(h, [], 0)
        chk(not ok, "没给同名英雄时拒绝", reason)
        gamedata.add_currency(coin=10 ** 6)
        # 造几个同名英雄当材料
        food = []
        for _i in range(c["hero_consume"]):
            f = gamedata.add_hero(h["iBaseId"], star=st)
            if f:
                food.append(f["iHeroId"])
        ok2, reason2, _c2 = can_star_up(h, food, 0)
        chk(ok2, "给了材料后可以升星", reason2)
        res = star_up(hid, food, 0)
        chk(res["ok"] and res["to"] == st + 1, "升星成功", res.get("reason"))
        chk(all(gamedata.hero(f) is None for f in food), "材料英雄已被消耗")
        chk(level_cap(gamedata.hero(hid)) > cap, "升星后等级上限提高",
            level_cap(gamedata.hero(hid)))

    print("⑥ 技能（键 = m_HeroSkillLevelupList 的 0-based 下标，0=必杀技）")
    h = gamedata.hero(hid)
    slots = skill_slots(h["iBaseId"])
    chk(len(slots) > 0, "有可升级技能", [s["skill_id"] for s in slots])
    if slots:
        key = slots[0]["key"]
        # 实测判据（lua_hero489_keyexp2.lua）：200413 在列表里第 2 个 -> key=1
        chk(key == 0, "key 是 0-based 下标（第 1 个技能 key=0）", key)
        chk(slots[1]["key"] == 1 if len(slots) > 1 else True, "第 2 个技能 key=1")
        c = skill_cost(h, key)
        chk(c is not None and c["to"] == 2, "技能 1 可升到 2", c)
        # 金币也要够（SkillUpCoinConsume 按品质；客户端不发扣款包，只能服务端扣）
        gamedata.add_currency(coin=10 ** 7)
        for iid, num in (c["require"] if c else []):
            gamedata.add_item(iid, num)
        coin0 = gamedata.currency().get("coin", 0)
        res = skill_up(hid, key)
        chk(res["ok"] and res["to"] == 2, "技能升级成功", res.get("reason"))
        chk(coin0 - gamedata.currency().get("coin", 0) == (c or {}).get("coin", 0),
            "扣了技能金币", "%d" % ((c or {}).get("coin", 0)))
        chk(str(key) in (gamedata.hero(hid).get("mSkillLevel") or {}),
            "mSkillLevel 用 0-based 下标作键", gamedata.hero(hid).get("mSkillLevel"))
        # 累计次数 = 1 + Σ(等级-1)，决定下一次消耗（与客户端 GetSkillUpNum 同算法）
        chk(skill_up_num(gamedata.hero(hid)) == 2, "累计升级次数=2",
            skill_up_num(gamedata.hero(hid)))
        # 消耗表来自 SkillLevelUpItem（品质, 次数），与客户端 UI 同表
        chk(skill_item_cost(gamedata.hero(hid)) == hero_cfg.skill_levelup_item(
            hero_cfg.hero_quality(h["iBaseId"]), 2), "消耗来自 SkillLevelUpItem")

    print("⑦ 升华")
    h = gamedata.hero(hid)
    mx = sublim_max(h)
    chk(mx > 0, "有升华配置", mx)
    c = sublim_cost(h)
    for iid, num in (c or {}).get("items", []):
        gamedata.add_item(iid, num)
    before = {iid: gamedata.item_count(iid) for iid, _num in (c or {}).get("items", [])}
    res = sublim_up(hid)
    chk(res["ok"] and res["to"] == 1, "升华到 1", res.get("reason"))
    chk(all(gamedata.item_count(iid) == before[iid] - num
            for iid, num in (c or {}).get("items", [])), "升华材料已扣除", c)
    chk(bool(sublim_attrs(gamedata.hero(hid))), "升华有属性加成",
        sublim_attrs(gamedata.hero(hid)))

    print("⑧ 觉醒（替代材料 / 连续位掩码 / 英雄献祭 / Quick）")
    h = gamedata.hero(hid)
    rows = awaken_rows(h)
    chk(len(rows) > 0, "有觉醒配置", [r["awakening_id"] for r in rows])
    if rows:
        alternatives = rows[0].get("items") or []
        selected = alternatives[-1]
        for iid, _num in alternatives:
            gamedata.doc()["items"][str(_int(iid))] = 0
        gamedata.add_item(selected[0], selected[1] * 2)
        before_selected = gamedata.item_count(selected[0])
        res = awaken(hid, 1, cost_item_id=selected[0])
        chk(res["ok"] and res["flag"] == 1,
            "只有选中的替代材料也能觉醒 I -> flag=1", res.get("reason"))
        chk(gamedata.item_count(selected[0]) == before_selected - selected[1],
            "只扣选中的替代材料", gamedata.item_count(selected[0]))
        chk(awaken_count(gamedata.hero(hid)["iAwakeningFlag"]) == 1, "层数=1")
        res = awaken(hid, 2, cost_item_id=selected[0])
        chk(res["ok"] and res["flag"] == 3,
            "连续觉醒 II -> flag=3", res.get("reason"))

        flag0 = gamedata.hero(hid)["iAwakeningFlag"]
        items0 = dict(gamedata.items())
        res = awaken(hid, 4, cost_item_id=99999999)
        chk(not res["ok"] and gamedata.hero(hid)["iAwakeningFlag"] == flag0
            and gamedata.items() == items0, "非法物品拒绝且不产生变更", res.get("reason"))

        sacrifice = gamedata.add_hero(h["iBaseId"], star=h["iStarLevel"])
        sacrifice_id = sacrifice["iHeroId"]
        res = awaken(hid, 4, cost_hero_ids=[sacrifice_id])
        chk(res["ok"] and res["flag"] == 7 and gamedata.hero(sacrifice_id) is None,
            "同名英雄献祭解锁 III 并删除祭品", res.get("reason"))
        chk(res.get("eaten") == [sacrifice_id], "返回被删除英雄供协议层推送", res.get("eaten"))

        quick_target = gamedata.add_hero(h["iBaseId"], star=h["iStarLevel"])
        quick_target["iAwakeningFlag"] = awaken_flag(2)
        quick_cost = [gamedata.add_hero(h["iBaseId"], star=h["iStarLevel"])
                      for _ in range(3)]
        res = awaken(quick_target["iHeroId"], 5,
                     cost_hero_ids=[x["iHeroId"] for x in quick_cost], quick=True)
        chk(res["ok"] and res["flag"] == 31
            and res.get("layers") == [3, 4, 5],
            "Quick 已有 II 时目标 V 只补 III/IV/V", res.get("reason"))
        chk(all(gamedata.hero(x["iHeroId"]) is None for x in quick_cost),
            "Quick 提供的祭品全部删除")

        invalid_target = gamedata.add_hero(h["iBaseId"], star=h["iStarLevel"])
        res = awaken(invalid_target["iHeroId"], 1, cost_hero_ids=[99999999])
        chk(not res["ok"] and not invalid_target.get("iAwakeningFlag"),
            "非法祭品 UID 拒绝且不改变目标", res.get("reason"))

    print("⑨ 20008 载荷完整性（force0 生效）")
    row = hero_row(gamedata.hero(hid))
    body = builders.push_hero_data([row])
    from sdp import parse_struct, T_SBEG
    fs, used = parse_struct(body)
    chk(used == len(body), "可完整解析", "%d/%d" % (used, len(body)))
    top = fs[0].value if (len(fs) == 1 and fs[0].typ == T_SBEG) else fs
    tags = set()
    for f in top:
        if f.tag == 0:
            _cnt, els = f.value
            for e in els:
                for sub in (e.value or []):
                    tags.add(sub.tag)
    # CmdHeroData 的 tag：0,1,2,3,5,6,10,11,12,13,16,17,18,19,20,21,22
    must = {0, 1, 2, 3, 5, 6, 10, 12, 13, 17, 18, 19, 21, 22}
    miss = sorted(must - tags)
    chk(not miss, "关键字段全在（含 0 值的 iExp/iSublimLevel/iAwakeningFlag）",
        "缺 %s / 实有 %s" % (miss, sorted(tags)))
    chk(3 in tags, "iExp(tag3) 即使为 0 也写出")
    chk(13 in tags, "iSublimLevel(tag13) 即使为 0 也写出")
    chk(17 in tags, "iAwakeningFlag(tag17) 即使为 0 也写出")

    print("⑩ 推送与落盘")
    pb = push_bodies([hid])
    chk(len(pb) == 1 and pb[0][0] == 20008, "推送是 20008", pb[0][2] if pb else "")
    gamedata.flush()
    before = (gamedata.hero(hid)["iLevel"], gamedata.hero(hid)["iStarLevel"],
              gamedata.hero(hid)["iSublimLevel"],
              gamedata.hero(hid)["iAwakeningFlag"],
              dict(gamedata.hero(hid).get("mSkillLevel") or {}))
    state.load(state.SAVE_PATH)
    gamedata.load(state.SAVE_PATH)
    after = (gamedata.hero(hid)["iLevel"], gamedata.hero(hid)["iStarLevel"],
             gamedata.hero(hid)["iSublimLevel"],
             gamedata.hero(hid)["iAwakeningFlag"],
             dict(gamedata.hero(hid).get("mSkillLevel") or {}))
    chk(before == after, "重启后一致", "%r" % (after,))

    print("⑪ 战力单调")
    h = gamedata.hero(hid)
    p0 = h["iPower"]
    h["iSublimLevel"] = _int(h.get("iSublimLevel")) + 1
    p1 = _refresh_power(h)
    chk(p1 > p0, "升华后战力上升", "%d -> %d" % (p0, p1))

    print()
    gamedata.INF_ENABLED = _inf_saved      # 恢复运行模式，别把副作用留给调用方
    if fails:
        print("自检失败 %d 项：%s" % (len(fails), fails))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(_selftest())
