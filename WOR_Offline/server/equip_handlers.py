# -*- coding: utf-8 -*-
"""装备系统 handler 层（阶段481）—— 全部装备 op 的服务端实现。

=================================================================
【分工】
    equip_proto.py  解 CS / 拼 SC（纯字节）
    equip_store.py  改存档 / 校验不变量
    equip_sys.py    算数值
    本文件           串起来 + 扣消耗 + 产出推送载荷

【设计原则：失败必须可解释】
  所有 handler 都返回 `(body, label)`，且**失败也回合法 SC**（回显当前真值），
  而不是回空包或抛异常：
    · 回空包 -> 客户端以为成功，界面显示"强化成功但等级没变"，玩家困惑
    · 抛异常 -> handlers.dispatch 兜底返回 None -> 走原逻辑 -> 客户端收不到任何包
  新的工坊流程由 equip_workshop 执行事务；业务失败设置非零 response_code，
  不再用空的成功回包伪装成功。已有普通强化的成功率与保底公式保持不变。

【消耗口径】
  金币 = itemId 1（cfg469.GOLD）。强化结晶读取 ItemType=8 的经验，
  重置锤 10005 与重铸锤 10006/10007 不再混作强化材料。
  不足则整笔失败（不做"有多少扣多少"的部分扣，避免玩家资源被零散吃掉）。

【推送口径】
  每个改动落档的 handler 都往 ctx["equip_push"] 里塞：
      {"update": [equip...], "del": [uid...]}
  handlers.post_push 统一转成 20114 / 20113。这样做而不是各 handler 自己发，
  是为了让「一个动作改了多件装备」（批量强化、超强替换）只发一个包。

自检：python equip_handlers.py
"""
import copy
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import equip_proto as P
import equip_store as S
import equip_sys
import equip_scheme
import equip_recommend
import equip_gem
import equip_workshop
import equip_inventory
import gamedata
import builders

GOLD = 1                    # cfg469.GOLD
_rng = random.Random()


# ---------------------------------------------------------------- 内部工具
def _push(ctx, update=None, dele=None):
    """登记待推送的装备。update=列表(装备 dict)，dele=uid 列表。"""
    if ctx is None:
        return
    box = ctx.setdefault("equip_push", {})
    if update:
        box.setdefault("update", []).extend(update)
    if dele:
        box.setdefault("del", []).extend(dele)


def _pay_coin(n, ctx=None):
    n = int(n)
    if n <= 0:
        return True
    ok = bool(gamedata.spend_currency(coin=n))
    if ok and ctx is not None:
        _note_cost(ctx, [(GOLD, -n)])
    return ok


def _note_cost(ctx, pairs):
    """把「本回合扣掉了什么」记进 ctx，由 pushes() 转成推送。

    ★★ [阶段496 ★] 为什么需要它 ★★
      装备强化 / 升星 / 重铸 / 锻造 / 分解 / 鉴定 全都要扣材料（强化石 10005、
      金币 1、鉴定道具……），但**一条推送都没有** —— 服务端扣了、存档少了，
      客户端背包里那些数字一动不动。表现出来和用户报的「经验书用不完」
      是同一个病：**消耗路径不推**。
      这三类（装备强化石 / 养成材料 / 货币）现在统一走
      `builders.reward_pushes`（全项目唯一的「变化 → op」转换处），
      它按 `builders.item_channel` 分派并推**绝对值**。

    记 delta 而不是绝对值：下游只看「这个 id 变没变」再自己取真值，
    这样「刚好扣到 0」也能正确推出一个显式的 0。
    """
    if ctx is None:
        return
    box = ctx.setdefault("equip_cost", [])
    for iid, n in (pairs or []):
        iid, n = int(iid), int(n)
        if iid > 0 and n:
            box.append((iid, n))


def _tap_intensify(equip, before):
    """装备等级真正提高后，通知任务计数层。"""
    after = int(equip.get("iLevel") or 0)
    if after <= int(before):
        return
    try:
        import union_quests
        union_quests.event('enhance', after - int(before))
    except Exception as exc:
        print('[guild quests] equipment progress failed: %r' % exc)
    try:
        import quest_taps
        quest_taps.emit(
            "equip_intensify",
            item_id=int(equip.get("iItemId") or 0),
            before=int(before),
            after=after,
        )
    except Exception:                                   # noqa: BLE001
        pass


def _pay_items(cost, ctx=None):
    """按 [(itemId, num)] 扣背包物品（含金币特判）。返回 (ok, 已扣列表)。

    先整体校验再整体扣 —— 不允许部分扣。
    `ctx` 给了就把扣减记进推送（见 `_note_cost`）。
    """
    aggregate = {}
    for i, n in cost or []:
        i, n = int(i), int(n)
        if i <= 0 or n <= 0:
            raise ValueError('invalid equipment material cost')
        aggregate[i] = aggregate.get(i, 0) + n
    cost = sorted(aggregate.items())
    if not cost:
        return True, []
    # 校验
    need_coin = sum(n for i, n in cost if i == GOLD)
    if need_coin and int(gamedata.currency().get("coin", 0)) < need_coin:
        return False, []
    for i, n in cost:
        if i == GOLD:
            continue
        if gamedata.item_count(i) < n:
            return False, []
    # 扣
    if need_coin:
        if not _pay_coin(need_coin, ctx):
            return False, []
    for i, n in cost:
        if i == GOLD:
            continue
        gamedata.add_item(i, -n)
    if ctx is not None:
        _note_cost(ctx, [(i, -n) for i, n in cost if i != GOLD])
    return True, cost


def _quality_of(equip):
    """**显示用**品质 = 客户端算出来的那一个（iQuality = GetQualityByStarLvl(iStarLvl)）。

    [阶段504] 旧实现返回 `equip_sys.quality_of(itemId)` —— 那是 `Item.m_Quality`
    （全 1913 件只有 1 和 6 两档），是"物品栏里的品质"，**不是装备框上的品质**。
    两者混用会让 GM 面板显示"品质 1"而客户端画的是品质 9 的框。
    框上的品质只有星级能决定，见 equip_rank.quality_of_star。
    """
    try:
        import equip_rank
        return equip_rank.quality_of_star(int(equip.get("iStarLvl") or 1))
    except Exception:                                   # noqa: BLE001
        return int(equip.get("iStarLvl") or 1)


# ---------------------------------------------------------------- 查询
def h_get_list(ctx):
    """21321 -> 21322 装备列表。

    这里**必须**先 refresh_all：老档的属性是阶段475 冻结值，
    等级/星级与属性可能已经不一致；每次都按公式重算才能保证 Tip 与战斗数值一致。
    """
    S.refresh_all()
    eqs = list(gamedata.equips())
    schemes, groups = equip_scheme.list_data()
    return (P.sc_list(eqs, schemes=schemes, group_names=groups,
                      workshop_fields=equip_workshop.list_fields()),
            "Equip_GetList_SC(%d 件, %d schemes)" % (len(eqs), len(schemes)))


def h_save_scheme(ctx):
    try:
        args = P.cs_scheme(ctx.get('cs') or b'')
        scheme_id = equip_scheme.save(*args)
        values = {'iSchemeId': scheme_id, 'uiGroupId': P.proto2.force0(args[4])}
        return P.sc_scalar(21350, **values), 'Equip_SaveEquipScheme(%d)' % scheme_id
    except (ValueError, UnicodeError) as exc:
        ctx['response_code'] = 1
        return P.sc_empty(21350), 'Equip_SaveEquipScheme denied: %s' % exc


def h_delete_scheme(ctx):
    scheme_id = P._int(P._top(ctx.get('cs') or b''), 0)
    try:
        equip_scheme.delete(scheme_id)
        return P.sc_scalar(21382, iSchemeId=scheme_id), 'Equip_DelEquipScheme(%d)' % scheme_id
    except ValueError as exc:
        ctx['response_code'] = 1
        return P.sc_empty(21382), 'Equip_DelEquipScheme denied: %s' % exc


def h_rename_scheme_group(ctx):
    try:
        group_id, name = P.cs_scheme_group(ctx.get('cs') or b'')
        equip_scheme.rename_group(group_id, name)
        return (P.sc_scalar(21034, uiGroupId=P.proto2.force0(group_id), sGroupName=name),
                'Equip_EditSchemeGroupName(%d)' % group_id)
    except (ValueError, UnicodeError) as exc:
        ctx['response_code'] = 1
        return P.sc_empty(21034), 'Equip_EditSchemeGroupName denied: %s' % exc


# ---------------------------------------------------------------- 穿脱
def _hero_push(ctx, hero_ids):
    """登记「这些英雄的养成数据要重推」（20008 Push_SetHeroData）。

    ★ [阶段509] 为什么穿/卸装备必须推这个：
      客户端英雄列表的战力 `iPower` 来自 10402/20008，而装备/神器的加成
      现在**会并进 iPower**（见 `hero_growth._refresh_power`）——
      所以穿上装备后若不重算又重推，列表里的战力一动不动，
      玩家看到的就是「穿了装备战力没变 = 词条没生效」。
      与阶段505「强化后属性不刷新」同一族：改了东西不通知。
    """
    if ctx is None:
        return
    # Keep this queue separate from artifact updates.  handlers.post_push()
    # invokes equipment pushes first; a shared queue would consume an artifact
    # refresh before its 20152 data packet and make the client use stale data.
    box = ctx.setdefault("equip_hero_refresh", [])
    for hid in hero_ids or []:
        hid = int(hid or 0)
        if hid and hid not in box:
            box.append(hid)


def _hero_push_for_equips(ctx, equips):
    """Refresh owners of equipped items whose effective attributes changed."""
    _hero_push(ctx, [int(e.get("iHeroId") or 0)
                     for e in (equips or []) if e])


def h_put_on(ctx):
    """21325 -> 21326。SC 是空结构（客户端靠 20114 刷数据）。"""
    uids, hero_id, _shortcut = P.cs_uids_hero(ctx.get("cs") or b"")
    previous_owners = {int(e['iItemUid']): int(e.get('iHeroId') or 0)
                       for e in gamedata.equips()}
    # 同部位替换会把旧的那件从原英雄身上摘下来 -> 原英雄战力也要重算
    touched = set()
    for u in (uids or []):
        e = S.by_uid(u)
        if e and int(e.get("iHeroId") or 0):
            touched.add(int(e["iHeroId"]))
    ok, bad = S.put_on(uids, hero_id)
    ctx['quest_equip_put_on'] = len(ok)
    if ok:
        changed = [e for e in gamedata.equips()
                   if e['iItemUid'] in ok or previous_owners[e['iItemUid']] != int(e.get('iHeroId') or 0)]
        _push(ctx, update=changed)
    if ok or touched:
        touched.add(int(hero_id or 0))
        _hero_push(ctx, sorted(touched))
    return (P.sc_empty(21326),
            "Equip_PutOn_SC(穿 %d/%d -> hero=%d%s)" %
            (len(ok), len(uids), hero_id,
             "" if not bad else " 失败:%s" % bad))


def h_put_off(ctx):
    """21327 -> 21328。"""
    uids, hero_id, _sc = P.cs_uids_hero(ctx.get("cs") or b"")
    touched = {int(hero_id or 0)}
    for u in (uids or []):
        e = S.by_uid(u)
        if e and int(e.get("iHeroId") or 0):
            touched.add(int(e["iHeroId"]))
    ok, bad = S.put_off(uids, hero_id)
    if ok:
        _push(ctx, update=S.by_uids(ok))
        _hero_push(ctx, sorted(x for x in touched if x))
    return (P.sc_empty(21328),
            "Equip_PutOff_SC(卸 %d/%d%s)" %
            (len(ok), len(uids), "" if not bad else " 失败:%s" % bad))


def h_batch_hero_put_off(ctx):
    """21039 carries vHeroUid, not PutOn's equipment vector and hero scalar."""
    def action():
        heroes = list(dict.fromkeys(P._vec_ints(P._top(ctx.get('cs') or b''), 0)))
        if not heroes or any(not gamedata.hero(hid) for hid in heroes):
            raise ValueError('select owned heroes to unequip')
        changed = [e for e in gamedata.equips() if int(e.get('iHeroId') or 0) in heroes]
        for equip in changed:
            equip['iHeroId'] = 0
        _push(ctx, update=changed)
        _hero_push(ctx, heroes)
        return P.sc_empty(21040)
    return equip_workshop._run(ctx, 21040, action)


# ---------------------------------------------------------------- 强化
def h_master_attr_grow(ctx):
    """21005: reroll a bonus, retaining the previous best instead of stacking."""
    fields = P._top(ctx.get('cs') or b'')
    uid, kind = P._int(fields, 0), P._int(fields, 1)
    def action():
        with S._lock:
            equip = S.by_uid(uid)
            if not equip:
                raise ValueError('equipment does not exist')
            if equip_workshop.pending_uid() == uid:
                raise ValueError('accept or discard the pending workshop result first')
            plan = equip_gem.plan(equip, kind)
            value = equip_gem.roll(plan, _rng)
            previous = int(equip.get('iExtraMasterAttrValue') or 0)
            kept = max(previous, value)
            candidate = copy.deepcopy(equip)
            if kept > previous:
                candidate['iExtraMasterAttrValue'] = kept
                S.refresh(candidate)
            paid, _ = _pay_items(plan['cost'], ctx)
            if not paid:
                raise ValueError('insufficient gems or gold')
            if kept > previous:
                equip.update(candidate)
                _push(ctx, update=[equip])
                _hero_push_for_equips(ctx, [equip])
        return P.sc_scalar(21006, uiEquipUid=uid, uiAttrVal=value,
                           uiType=P.proto2.force0(kind))
    return equip_workshop._run(ctx, 21006, action)

def h_intensify(ctx):
    """21323 -> 21324 单次强化 **一步一级**（与客户端完全一致）。

    ★★★ [阶段505] 旧实现把「单次强化」当成「批量冲到目标级」，
        这是用户报的「装备强化失效」的根因。证据在客户端 UI 里：

        UI/Widgets/Equips/PanelEquipEnhanced proto#25（点击强化按钮，L911-929）：
            cp26  _GetEquipNextCost(equip)          → 只算**下一级**的金币
            cp31  mtGameData():UseAndBuyItem(CurrencyType.Gold, cost)
                                                    → 客户端只做本地余额检查
            cp44  SendMessage_Equip_Intensify(uid, **{}, {}**)
                                                    → 材料表与装备表**都是空的**，
                                                      而且**不带 iTargetLevel**

        也就是说：客户端点一次 = 检查升一级的金币 + 发一个「只有 uid」的请求，
        「升到第几级」是服务端该决定的 —— **就是当前等级 +1**。

        旧实现的两个后果：
          · `item_material` 为空 ⇒ flat_exp = 0 ⇒ 循环里 `exp < need` 立即 break
            ⇒ 等级一动没动，但客户端那边的金币已经扣掉了 ⇒ 玩家看到"点了没反应"
          · `target_level` 缺省时用 cap（满级）⇒ 万一真带了材料，会一次冲到满级，
            与客户端"一次一级"的动画/扣费完全不匹配

        现在：无材料 ⇒ 服务端按「下一级所需经验」扣金币并进行一次成功率判定。
        成功升 **1 级**，失败保持原级；带材料/带 target_level 的老调用方仍然照旧。
    """
    d = P.cs_intensify(ctx.get("cs") or b"")
    e = S.by_uid(d["uid"])
    if not e:
        ctx['response_code'] = 1
        return (P.sc_intensify(0, 0, 0, 0), "Equip_Intensify_SC(uid=%s 不存在)" % d["uid"])
    if equip_workshop.pending_uid() == d['uid']:
        ctx['response_code'] = 1
        return P.sc_empty(21324), 'Equip_Intensify denied: unresolved workshop result'
    before = int(e.get("iLevel") or 0)
    star = int(e.get("iStarLvl") or 1)

    # 星级决定强化上限（客户端 GetMaxLevelByStarLvl）。到顶先回绝，不扣任何东西。
    cap = equip_sys.max_level_of(star)
    if before >= cap:
        return (P.sc_intensify(0, 0, 0, before),
                "Equip_Intensify_SC(uid=%s 已达 %d 星上限 %d 级)" % (d["uid"], star, cap))

    cost = list(d["item_material"])
    if cost or d['equip_material']:
        return equip_inventory.material_intensify(ctx, d)
    if equip_workshop.settings()['bWork']:
        return equip_inventory.h_gold_intensify(ctx, d)
    # 目标等级：客户端不给（常态）⇒ 下一级；显式给了就照它，但不超过星级上限。
    target = int(d.get("target_level") or 0)
    if target <= before:
        target = before + 1
    target = min(cap, target)

    # ---- 常态路径：客户端只发 uid（可能带 iTargetLevel） ----
    #
    # ★ [阶段505] 两种点法的区别（都在客户端字节码里，不是猜的）：
    #   ① 普通单次强化  PanelEquipEnhanced proto#25 cp44：
    #        SendMessage_Equip_Intensify(uid, {}, {})          ← 4 个参数，无目标等级
    #   ② 自动强化(快速) proto#30 cp43-50：
    #        SendMessage_Equip_Intensify(uid, {}, {}, m_MaxLevel)  ← 带目标等级
    #      自动强化慢速 cp53-58 不传目标等级，靠协程反复调 ①。
    #
    #   SendMessage_Equip_Intensify 的签名（EquipData proto#3，5 参）：
    #        cp05 iItemUid := R1   cp06 vItemMaterial := R2
    #        cp07 vEquipMaterial := R3   cp08 **iTargetLevel := R4**
    #   ⇒ 第 4 个参数就是 iTargetLevel，自动强化会把它设成 m_MaxLevel。
    #
    #   旧实现只看「有没有材料」来分支，完全无视 target_level：
    #   自动强化点一次只 +1，玩家要等 16 次协程（或干脆看起来"没反应"）。
    multi = target > before + 1          # 显式要求连升（自动强化快速模式）

    if multi:
        # 快速自动强化也必须逐次抽取：失败消耗本次金币，达到保底后再推进一级。
        attempts = 0
        failed = 0
        gold = 0
        guard = 0
        changed = False
        while int(e.get("iLevel") or 0) < target and guard < 512:
            guard += 1
            cur = int(e.get("iLevel") or 0)
            n = equip_sys.intensify_exp_need(cur, star)
            left = int(e.get("iIntensifyExp") or 0)
            attempt_gold = max(0, n - left)
            if not _pay_coin(attempt_gold, ctx):
                break
            result = equip_sys.attempt_intensify(e, rng=_rng)
            attempts += 1
            gold += attempt_gold
            if result["success"]:
                changed = True
                S.refresh(e)
            else:
                failed += 1

        if attempts:
            S._touch()
        if changed:
            _push(ctx, update=[e])
            _hero_push_for_equips(ctx, [e])
            _tap_intensify(e, before)
        if not attempts:
            return (P.sc_intensify(0, 0, 0, before),
                    "Equip_Intensify_SC(uid=%s 自动强化金币不足，停在%d级)"
                    % (d["uid"], before))
        return (P.sc_intensify(attempts, failed, gold, int(e["iLevel"])),
                "Equip_Intensify_SC(uid=%s 自动 %d->%d 尝试%d次 失败%d次 金币%d)"
                % (d["uid"], before, int(e["iLevel"]), attempts, failed, gold))

    # 单级：与客户端「一次点一下」完全对应
    need = equip_sys.intensify_exp_need(before, star)
    left = int(e.get("iIntensifyExp") or 0)
    if left >= need > 0:
        # 上一级的溢出经验够，直接升，不再收钱
        gold = 0
    else:
        gold = max(0, need - left)
    # UseAndBuyItem 只做客户端余额校验；真实金币必须由服务端逐次扣除。
    if not _pay_coin(gold, ctx):
        return (P.sc_intensify(0, 0, 0, before),
                "Equip_Intensify_SC(uid=%s 金币不足 需要%d 停在%d级)"
                % (d["uid"], gold, before))

    result = equip_sys.attempt_intensify(e, rng=_rng)
    if not result["success"]:
        S._touch()                    # 失败次数要落档，供本等级保底使用
        return (P.sc_intensify(1, 1, gold, before),
                "Equip_Intensify_SC(uid=%s %d级失败 第%d次 金币%d)"
                % (d["uid"], before, result["failures"], gold))

    S.refresh(e)
    S._touch()
    _push(ctx, update=[e])
    _hero_push_for_equips(ctx, [e])
    _tap_intensify(e, before)
    # iCostGoldNum 回给客户端的是「这一级花了多少」，与 _GetEquipNextCost 一致
    return (P.sc_intensify(1, 0, gold, int(e["iLevel"])),
            "Equip_Intensify_SC(uid=%s %d->%d 升1级 金币%d)"
            % (d["uid"], before, int(e["iLevel"]), gold))


def h_batch_intensify(ctx):
    return equip_inventory.h_batch_intensify(ctx)


def h_advance(ctx):
    return equip_workshop.h_advance(ctx)


def h_reforge(ctx):
    return equip_workshop.h_reforge(ctx)


def h_reforge_choose(ctx):
    return equip_workshop.h_reforge_choose(ctx)


def h_reforge_one(ctx):
    return equip_workshop.h_reforge_one(ctx)


def h_lock(ctx):
    """21329 -> 21330。"""
    d = P.cs_lock(ctx.get("cs") or b"")
    ok = S.lock(d["uid"], d["locked"])
    if ok:
        _push(ctx, update=S.by_uids([d["uid"]]))
    return (P.sc_empty(21330),
            "Equip_Lock_SC(uid=%s -> %s)" % (d["uid"], "锁" if d["locked"] else "解锁"))


def h_batch_lock(ctx):
    """21035 -> 21036。"""
    d = P.cs_batch_lock(ctx.get("cs") or b"")
    n = S.batch_lock(d["uids"], True)
    if n:
        _push(ctx, update=S.by_uids(d["uids"]))
    return (P.sc_empty(21036), "Equip_BatchLock_SC(%d/%d 件)" % (n, len(d["uids"])))


def h_batch_unlock(ctx):
    """21037 -> 21038。"""
    d = P.cs_batch_lock(ctx.get("cs") or b"")
    n = S.batch_lock(d["uids"], False)
    if n:
        _push(ctx, update=S.by_uids(d["uids"]))
    return (P.sc_empty(21038), "Equip_BatchUnLock_SC(%d/%d 件)" % (n, len(d["uids"])))


# ---------------------------------------------------------------- 分解 / 鉴定 / 锻造
def h_decompose(ctx):
    return equip_inventory.h_decompose(ctx)


def h_identify(ctx):
    return equip_workshop.h_identify(ctx)


def h_forge(ctx):
    return equip_workshop.h_forge(ctx)


def _open_shop_box(ctx, item_id, count, product_id=0, recovery=False):
    import item_handlers
    plan = item_handlers.plan_use(item_id, count)
    if not plan.get('ok') or not plan.get('equipment'):
        raise ValueError('Dungeon box reward could not be resolved')
    plan['defer_equip_flush'] = True
    result, error = item_handlers.apply_use(plan)
    if result is None:
        raise ValueError(error)
    made = plan['created_equips']
    for equip in made:
        equip['_dungeonShopProduct'] = product_id
        equip['_dungeonShopBox'] = item_id
        if recovery:
            equip['_dungeonShopRecoveryBox'] = item_id
    _push(ctx, update=made)
    _note_cost(ctx, result[0])
    return made


def _recover_shop_boxes(ctx):
    """Consume only remaining hidden boxes, atomically; repeating cannot regrant."""
    import union_state as us
    with gamedata._lock:
        pending = [(iid, gamedata.item_count(iid)) for iid in (35231, 35232)
                   if gamedata.item_count(iid) > 0]
        if not pending:
            return []
        snapshot, context = copy.deepcopy(gamedata.doc()), copy.deepcopy(ctx)
        made = []
        try:
            for iid, count in pending:
                made.extend(_open_shop_box(ctx, iid, count, recovery=True))
            us.equip_secret().setdefault('shopBoxRecoveries', []).append({
                'boxes': dict(pending), 'equipmentUids': [e['iItemUid'] for e in made]})
            gamedata.flush()
            return made
        except Exception:
            gamedata.doc().clear()
            gamedata.doc().update(snapshot)
            ctx.clear()
            ctx.update(context)
            raise


def h_shop_info(ctx):
    """21343 -> 21344: configured dungeon shop, persisted purchase counts."""
    import equip_secret as secret
    import union_state as us
    with gamedata._lock:
        _recover_shop_boxes(ctx)
        period = secret.current_period()
        secret.shop_refresh(period)
        grids = secret.shop_grids(period)
        grids = [dict(g, iBoughtNum=P.proto2.force0(g['iBoughtNum'])) for g in grids]
        refreshed = (us.equip_secret().get('shop') or {}).get('refreshTime', 0)
        return (P.sc_scalar(21344, vShopGrid=P.proto2.force0(grids),
                            iLastRefreshTime=P.proto2.force0(refreshed)),
                'Equip_ShopInfo_SC(%d configured grids)' % len(grids))


def _shop_grids():
    import equip_secret as secret
    secret.shop_refresh()
    return secret.shop_grids()


def h_shop_buy(ctx):
    """Buy the configured commodity, never the display product ID as gear."""
    import equip_secret as secret
    import union_cfg as cfg
    import union_state as us
    d = P.cs_shop_buy(ctx.get("cs") or b"")
    with gamedata._lock:
        snapshot, context = copy.deepcopy(gamedata.doc()), copy.deepcopy(ctx)
        code = 8191
        try:
            period = secret.current_period()
            if not period:
                raise ValueError('No dungeon shop period')
            secret.shop_refresh(period)
            offer = secret.shop_offer(d['grid_id'], period)
            num = d['num']
            if not offer or not 0 < num <= 1000:
                raise ValueError('Invalid grid or quantity')
            code = 3249
            if secret.shop_locked(d['grid_id'], period):
                raise ValueError('Product stage requirement is not met')
            code = 8189
            bought = us.equip_secret()['shop']['bought'].get(str(d['grid_id']), 0)
            if offer['limitNum'] > 0 and bought + num > offer['limitNum']:
                raise ValueError('Product purchase limit exceeded')
            code = 8191
            costs = offer['priceNum'] * num
            goods = [(i, n * num) for i, n in offer['commodities']]
            if offer['priceItemId'] != 213 or costs <= 0 or not goods or any(i <= 0 or n <= 0 for i, n in goods):
                raise ValueError('Invalid configured price or commodity')
            stars = []
            if offer['commodityType'] == 1:
                group = cfg.by_key('EquipStarViceWeight', 'm_id').get(offer['equipGroup'], {})
                stars = [(s, w) for s, w in cfg.split_pairs(str(group.get('m_StarWeighted') or '').replace('\uff1b', ';'))
                         if equip_sys.STAR_MIN <= s <= equip_sys.STAR_MAX and w > 0]
                if not stars or any(not equip_sys.base(i) for i, _ in goods):
                    raise ValueError('Invalid equipment commodity')
            elif offer['commodityType'] != 0:
                raise ValueError('Unsupported commodity type')
            code = 1200
            if not gamedata.spend_item(213, costs):
                raise ValueError('Insufficient dungeon crystals')
            code = 8191
            _note_cost(ctx, [(213, -costs)])
            made = []
            if stars:
                for iid, count in goods:
                    for _ in range(count):
                        star = _rng.choices([s for s, _ in stars], weights=[w for _, w in stars], k=1)[0]
                        made.append(S.create(iid, star=star, level=0, _persist=False,
                                              _dungeonShopProduct=offer['productId']))
                _push(ctx, update=made)
            else:
                for iid, count in goods:
                    gamedata.add_item(iid, count)
                    if iid in (35231, 35232):
                        made.extend(_open_shop_box(ctx, iid, count, offer['productId']))
                _note_cost(ctx, goods)
            secret.shop_bought(d['grid_id'], num)
            body = P.sc_scalar(21346, iGridId=d['grid_id'], iNum=num)
            gamedata.flush()
            return body, 'Equip_ShopBuy_SC(grid=%d count=%d crystals=%d)' % (d['grid_id'], num, costs)
        except Exception as exc:
            gamedata.doc().clear()
            gamedata.doc().update(snapshot)
            ctx.clear()
            ctx.update(context)
            ctx['response_code'] = code
            return (P.sc_scalar(21346, iGridId=d['grid_id'], iNum=P.proto2.force0(0)),
                    'Equip_ShopBuy_SC rejected: %s' % exc)


# ---------------------------------------------------------------- 推送汇总
def pushes(op, ctx):
    """把 ctx["equip_push"] / ctx["equip_cost"] 转成 [(op, body, label)]。

    ★★ [阶段496] 新增 `equip_cost`：装备强化石 / 升星材料 / 重铸材料 /
       锻造材料 / 鉴定道具 / 金币 的扣减以前**一条推送都没有**。
       服务端扣了、存档少了、客户端背包数字不动 —— 与用户报的
       「经验书用不完」同一个病（消耗路径不推）。
       现在统一交给 `builders.reward_pushes`（按 item_channel 分派 + 推绝对值）。
    """
    out = []
    # ★ pop 不是 get：ctx 是**整条连接复用**的同一个 dict，只读不清会让
    #   「上一次改了哪些装备」在每个业务回合都被重推一遍（与
    #   quest_handlers.pushes 同一条契约）。消费完必须清账。
    box = (ctx.pop("equip_push", None) if isinstance(ctx, dict) else None) or {}
    cost = (ctx.pop("equip_cost", None) if isinstance(ctx, dict) else None) or []
    upd = box.get("update") or []
    dele = box.get("del") or []
    if upd:
        seen, lst = set(), []
        for e in upd:
            u = int(e.get("iItemUid") or 0)
            if u and u not in seen:
                seen.add(u)
                lst.append(e)
        if lst:
            out.append((20114, P.push_update_equip(lst),
                        "Push_UpdateEquipData(%d 件)" % len(lst)))
    if dele:
        out.append((20113, P.push_del_equip(dele),
                    "Push_DelEquip(%d 件)" % len(dele)))
    if cost:
        # 同一 id 多次扣要合并（一次批量强化会逐件扣石头）
        agg = {}
        for iid, n in cost:
            agg[int(iid)] = agg.get(int(iid), 0) + int(n)
        out.extend(builders.reward_pushes(sorted(agg.items())))
    # ★ [阶段509] 穿脱/强化/升星改了装备 => 相关英雄的战力要重算并重推 20008。
    #   顺序放在最后：20114 先到客户端（装备数据先更新），
    #   20008 后到（战力用新装备算）。反过来会让面板先闪一下旧战力。
    #   hero_growth._refresh_power 里已经把装备/神器增量折进 iPower。
    heroes = (ctx.pop("equip_hero_refresh", None)
              if isinstance(ctx, dict) else None) or []
    if heroes:
        try:
            import hero_growth
            for hid in heroes:
                h = gamedata.hero(hid)
                if h:
                    hero_growth._refresh_power(h)
            out.extend(hero_growth.push_bodies(heroes))
        except Exception as e:                          # noqa: BLE001
            print("[equip] 英雄战力重推失败（已隔离）: %r" % (e,))
    return out


# ---------------------------------------------------------------- op 表
HANDLERS = {
    **equip_workshop.HANDLERS,
    21005: h_master_attr_grow,
    **equip_recommend.HANDLERS,
    21349: h_save_scheme,
    21381: h_delete_scheme,
    21033: h_rename_scheme_group,
    21321: h_get_list,
    21323: h_intensify,
    21397: h_batch_intensify,
    21333: h_advance,
    21335: h_reforge,
    21337: h_reforge_choose,
    21347: h_reforge_one,
    21325: h_put_on,
    21327: h_put_off,
    21039: h_batch_hero_put_off,
    21329: h_lock,
    21035: h_batch_lock,
    21037: h_batch_unlock,
    21331: h_decompose,
    21341: h_identify,
    21339: h_forge,
    21343: h_shop_info,
    21345: h_shop_buy,
}


# ---------------------------------------------------------------- 自检
def _selftest():
    import unittest
    suite = unittest.defaultTestLoader.loadTestsFromNames(
        ['test_equip_workshop', 'test_equip_gem', 'test_equip_recommend'])
    return 0 if unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful() else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(_selftest())
