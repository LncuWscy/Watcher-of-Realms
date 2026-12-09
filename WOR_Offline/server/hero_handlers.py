# -*- coding: utf-8 -*-
"""英雄养成的协议层（阶段489）—— 把客户端真发的 CS 接到 hero_growth。

【为什么单独一个文件，而不是塞进 handlers.py】
  handlers.py 已经 1700+ 行，养成有 12 个 op + 5 类推送 + 一套「改了谁就推谁」
  的记账逻辑。混进去会让「哪个 op 推了什么」无法一眼看全，而这正是阶段487
  「推送累积」事故的成因。这里保持「一个 op 一个函数、推送集中在一个 pushes()」。

【接了哪些 op（op 号与字段全部来自 _docs/proto_all.json）】
    10465 Cmd_Hero_LevelUp_CS            {iHeroId, iToLevel}      -> 10466 {iHeroId}
    10479 Cmd_Hero_StarLevelUp_CS        {iHeroId, vStHeroIDs, iUseItemNum} -> 10480
    10471 Cmd_Hero_SkillLevelUp_CS       {iHeroId, vCostHeroId, vCostItem}  -> 10472
    10481 Cmd_Hero_SublimLevelUp_CS      {iHeroId}                -> 10482
    10405 Cmd_Hero_DirectStarLevelUp_CS  {iHeroId}                -> 10406
    10407 Cmd_Hero_DirectSublimLevelUp_CS{iHeroId}                -> 10408
    10497 Cmd_Hero_OneClickStarLevelUp_CS{vOneClickStarLevelupHero} -> 10498
    21951 Cmd_Awakening_UnLock_CS        {iHeroUid, iSlotId, iCostHeroUid, iCostItemId} -> 21952
    21953 Cmd_Awakening_UnLock_Quick_CS  {uiHeroUid, uiTargetSlotId, vCostHeroUid}     -> 21954
    10409 Cmd_Hero_SetLike_CS            {iHeroId, bLike}         -> 10410
    10485 Cmd_Hero_SetLockStatus_CS      {iHeroId, iStatus, vHero}-> 10486
    10495 Cmd_Hero_GetHeroDetailData_CS  {stData}                 -> 10496

【Direct 与普通版的区别】
  10405 / 10407 是等级 / 进阶 Max 直升书的使用入口，只扣对应的一本书。
  普通升星、进阶仍走 10479 / 10481，不可拿普通材料替代直升书。

【推送纪律】
  ★ 只推 20008（增量）+ 必要时 20004/20005/20007（扣材料的镜像）。
  ★ 绝不推 20117（会让客户端多建一个实例，阶段478.1 实证）。
  ★ ctx 用 pop 不用 get（阶段487：ctx 是整条连接复用的同一个 dict）。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import builders
import gamedata
import hero_cfg
import hero_growth
import proto2
from sdp import (parse_struct, w_header, w_pos, w_varint,
                 T_SBEG, T_VEC, T_POS, T_MAP)

# 养成相关 op -> 应答 op（全部 = 请求 + 1，与项目通则一致）
SC_LEVEL_UP = 10466
SC_STAR_UP = 10480
SC_SKILL_UP = 10472
SC_SUBLIM_UP = 10482
SC_DIRECT_STAR = 10406
SC_DIRECT_SUBLIM = 10408
SC_ONECLICK_STAR = 10498
SC_AWAKEN = 21952
SC_AWAKEN_QUICK = 21954
SC_HERO_LIKE = 10410
SC_HERO_LOCK = 10486
SC_HERO_DETAIL = 10496
LEVEL_MAX_ITEM_ID = 1005
# 遣散（LayOff，人物界面「遣散」按钮）—— 阶段491
CS_HERO_FIRED = 10487        # Cmd_Hero_Fired_CS {vHeroId tag0 vec:8}，客户端 HeroDataEx_CharactorMain 发
SC_HERO_FIRED = 10488        # Cmd_Hero_Fired_SC {}，客户端主模块 main/2 注册 _HandlerMessage_HeroFired
# 删英雄实例的唯一有效推送 = 20115 Cmd_Push_DelHeroData{vStHeroIDType tag0 vec:8}
#（20078 Cmd_Push_DelHero 客户端**没有** handler，推了是黑洞，见阶段490 定案）


# ---------------------------------------------------------------- CS 解析
def _top(cs):
    if not cs:
        return []
    try:
        fs, _ = parse_struct(cs)
    except Exception:  # noqa: BLE001
        return []
    if len(fs) == 1 and fs[0].typ == T_SBEG:
        return fs[0].value
    return fs


def _int(fields, tag, default=0):
    for f in fields:
        if f.tag == tag and f.typ == T_POS:
            return f.value
    return default


def _ints(fields, tag):
    """读一个 Vector<int>。元素既可能是裸 Pos，也可能是 SBeg 包着的单字段。"""
    for f in fields:
        if f.tag != tag or f.typ != T_VEC:
            continue
        _cnt, sub = f.value
        out = []
        for x in sub:
            if x.typ == T_POS:
                out.append(x.value)
            elif x.typ == T_SBEG:
                # CmdIDNum 形态：取 tag0 的 iID
                for sub2 in (x.value or []):
                    if sub2.tag == 0 and sub2.typ == T_POS:
                        out.append(sub2.value)
                        break
        return out
    return []


def _vec_structs(fields, tag):
    """读一个 `Vector<结构>`，返回 [每个元素的字段列表]。

    ★ 与 `_ints` 的区别：`_ints` 只取每个元素里 **tag0 的那个整数**
      （用于 `Vector<CmdIDNum>` 这种「一个 id 一个数」的形状）；
      这里要的是**整个元素**，因为元素是多字段结构。

    典型用途：10497 的 `vOneClickStarLevelupHero`（tc =
    `vec:OneClickStarLevelUpHeroInfo`，4 个字段）。
    """
    for f in (fields or []):
        if f.tag != tag or f.typ != T_VEC:
            continue
        _cnt, sub = f.value
        return [(x.value or []) for x in (sub or []) if x.typ == T_SBEG]
    return []


def _struct(top, tag=0):
    """取出 tag 处那个**嵌套结构**的字段列表。

    【为什么需要这个双分支】
      `proto2.enc(op, {"stData": {...}})` 产出的字节是
          `70 | 70 ... 80 | ... 80`   ← 外层 SBeg(0) 就是 stData 本身
      而 `_top()` 会把「唯一的 SBeg」剥掉一层，于是返回的**已经是 stData 的
      字段**。此时再去找 tag0 的 SBeg 会命中 stData 里的第一个子结构
      （stRole / PlayerIDType），拿到完全不相干的字段 —— 阶段489 的 10496
      就这样把「1 个英雄」读成了「全部 10 个」。
      所以：先看 top 里有没有 tag 处的 SBeg；有就下钻，没有就认为已剥好。
    """
    for f in (top or []):
        if f.tag == tag and f.typ == T_SBEG:
            return f.value or []
    return list(top or [])


def _idnums(fields, tag):
    """读 Vector<CmdIDNum> -> [(id, num)]。"""
    for f in fields:
        if f.tag != tag or f.typ != T_VEC:
            continue
        _cnt, sub = f.value
        out = []
        for x in sub:
            iid = num = 0
            if x.typ == T_SBEG:
                for sub2 in (x.value or []):
                    if sub2.typ != T_POS:
                        continue
                    if sub2.tag == 0:
                        iid = sub2.value
                    elif sub2.tag == 1:
                        num = sub2.value
            if iid:
                out.append((int(iid), int(num or 1)))
        return out
    return []


# ---------------------------------------------------------------- 记账
def _note(ctx, hero_ids, items=None, coin=0, deleted=None):
    """登记「本回合改了谁 / 扣了什么 / 删了谁」，由 pushes() 统一转成推送。"""
    if not isinstance(ctx, dict):
        return
    box = ctx.setdefault("hero_push", {})
    s = box.setdefault("heroIds", [])
    for hid in (hero_ids or []):
        hid = int(hid)
        if hid and hid not in s:
            s.append(hid)
    if items:
        box.setdefault("items", []).extend((int(a), int(b)) for a, b in items)
    if coin:
        box["coin"] = int(box.get("coin") or 0) + int(coin)
    # 被吃掉的英雄必须单独推删除（20115）。
    #   20008 是「整对象替换」：它只会更新列表里**已有的** iHeroId，
    #   已经被吃掉的那个 id 不会因为「没出现在新列表里」而消失
    #   （见契约 Q5 硬约束）。真机上也验证过：不推 20078 就是「吃掉了还留着」，
    #   再点一次升星会拿同一个已被消耗的 uid 去当材料。
    if deleted:
        d = box.setdefault("deleted", [])
        for hid in deleted:
            hid = int(hid)
            if hid and hid not in d:
                d.append(hid)


def _snapshot_cost():
    """扣费前的完整快照（背包 + 货币）。

    ★★ [阶段496 ★] 以前只快照 `gamedata.items()`，而货币（金币/钻石/体力）存在
    `doc()["currency"]` 里 —— 于是「升星扣 10 万金币」在快照对比里**完全看不见**，
    推送链拿不到任何变化记录 ⇒ 客户端顶栏金币一分不动。
    升星(10479)/技能(10471) 都要扣金币，所以这条不只影响经验书那一族。
    """
    cur = dict(gamedata.currency() or {})
    return {"items": dict(gamedata.items()), "currency": cur}


def _pay_note(ctx, before):
    """对比扣材料前后的存档，把**每个 id 的增减量**登记进推送。

    ★ 为什么要对比而不是让每个 handler 自己报：`can_*` 里的消耗表可能是
      多段（require + must），逐个报容易漏一项；而漏一项的表现就是
      「材料扣了但界面数字不变」——正是阶段487 那一类。这里一次性对齐。

    ★★ [阶段496] 三处修正 ★★
      ① 快照要含 currency（见 `_snapshot_cost`），否则金币变化永远发现不了。
      ② 记的是 **delta**（now - old），不是 now。下游 `builders.reward_pushes`
         用符号与是否为零来判断「这个通道到底变没变」，出包时自己取真值。
         记绝对值会让「扣到 0」看起来像「获得了 0」（被 `if num == 0` 丢掉），
         于是最后一件材料永远扣不掉数字 —— 也就是「无限物品」的另一种形态。
      ③ 不区分 id 的通道 —— 5→20135 / 1→20004 / 水晶→20055 / 其余→20007
         的分派统一在 `builders.reward_pushes` 里做（全项目唯一真源）。
    """
    if not isinstance(ctx, dict) or not before:
        return
    deltas = []
    now_items = gamedata.items()
    old_items = before.get("items") or {}
    for k, v in now_items.items():
        d = int(v) - int(old_items.get(k, 0))
        if d:
            deltas.append((int(k), d))
    for k, old in old_items.items():
        if str(k) not in now_items and int(old):
            deltas.append((int(k), -int(old)))
    now_cur = gamedata.currency() or {}
    old_cur = before.get("currency") or {}
    coin_diff = int(now_cur.get("coin", 0)) - int(old_cur.get("coin", 0))
    dia_diff = int(now_cur.get("diamond", 0)) - int(old_cur.get("diamond", 0))
    if deltas or coin_diff or dia_diff:
        box = ctx.setdefault("hero_push", {})
        if deltas:
            box.setdefault("items", []).extend(deltas)
        if coin_diff:
            box["coin"] = int(box.get("coin") or 0) + coin_diff
        if dia_diff:
            box["diamond"] = int(box.get("diamond") or 0) + dia_diff


# ---------------------------------------------------------------- 应答
def _sc_level(hero):
    return proto2.enc_wrap(SC_LEVEL_UP, {"iHeroId": int(hero["iHeroId"])})


def _sc_star(hero):
    return proto2.enc_wrap(SC_STAR_UP, {"iHeroId": int(hero["iHeroId"])})


def _sc_skill(hero):
    return proto2.enc_wrap(SC_SKILL_UP, {"iHeroId": int(hero["iHeroId"])})


def _sc_sublim(hero, direct=False):
    return proto2.enc_wrap(SC_DIRECT_SUBLIM if direct else SC_SUBLIM_UP,
                           {"iHeroId": int(hero["iHeroId"])})


def _sc_direct_star(hero):
    return proto2.enc_wrap(SC_DIRECT_STAR, {"iHeroId": int(hero["iHeroId"])})


def _sc_awaken(hero, slot, quick=False, items=None):
    op = SC_AWAKEN_QUICK if quick else SC_AWAKEN
    vals = {"iHeroUid" if not quick else "uiHeroUid": int(hero["iHeroId"]),
            "iSlotId" if not quick else "uiTargetSlotId": int(slot)}
    if items:
        vals["vReturnItems"] = [builders.item(i, n) for i, n in items]
    return proto2.enc_wrap(op, vals)


# ---------------------------------------------------------------- op 实现
def h_level_up(ctx):
    """10465 升级。`iToLevel` 是**目标等级**，允许跨多级（快速升级按钮）。"""
    top = _top(ctx.get("cs") or b"")
    hid = _int(top, 0)
    to_lv = _int(top, 1)
    snap = _snapshot_cost()
    res = hero_growth.level_up(hid, to_lv or None)
    if not res.get("ok"):
        # 失败也必须回 SC：客户端在等这个应答推进状态机，不回就卡在「升级中」
        return (_sc_level({"iHeroId": hid}),
                "Hero_LevelUp_SC(%d 拒绝: %s)" % (hid, res.get("reason")))
    _note(ctx, [hid])
    _pay_note(ctx, snap)
    h = res["hero"]
    return (_sc_level(h),
            "Hero_LevelUp_SC(%d %d->%d 花药水%d 战力%d)"
            % (hid, res.get("from"), res.get("to"), res.get("cost"),
               h.get("iPower", 0)))


def h_star_up(ctx):
    """10479 升星。`vStHeroIDs` = 被吃掉的英雄实例 id，`iUseItemNum` = 用几个通灵体。"""
    top = _top(ctx.get("cs") or b"")
    hid = _int(top, 0)
    food = _ints(top, 1)
    use_item = _int(top, 2)
    snap = _snapshot_cost()
    res = hero_growth.star_up(hid, food, use_item)
    if not res.get("ok"):
        return (_sc_star({"iHeroId": hid}),
                "Hero_StarLevelUp_SC(%d 拒绝: %s)" % (hid, res.get("reason")))
    _note(ctx, [hid], deleted=res.get("eaten") or [])
    _pay_note(ctx, snap)
    h = res["hero"]
    return (_sc_star(h),
            "Hero_StarLevelUp_SC(%d %d->%d 吃%d 金币%d)"
            % (hid, res.get("from"), res.get("to"),
               len(res.get("eaten") or []), (res.get("cost") or {}).get("coin", 0)))


def h_skill_up(ctx):
    """10471 升技能。

    ★ 客户端**没有**在 CS 里传技能序号，只传了 `vCostHeroId` / `vCostItem`
      （材料清单）。序号来自面板当前选中的技能页签 —— 服务端只能按
      「第一个还能升的技能」推。`iHeroId` 之外若有 `iSkillIndex` 也认
      （proto 里没有这个字段，但客户端某些分支会塞 iParam，见 _int(top, 3) 兜底）。
    """
    top = _top(ctx.get("cs") or b"")
    hid = _int(top, 0)
    # ★ 用 -1 表示「客户端没给」而不是 0：mSkillLevel 的键 0 = 必杀技**是合法值**，
    #   拿 0 当「没给」会让「指定必杀技」变成「服务端自选」，而且这种错没有报错、
    #   只是升错了技能。0 值不能兼任哨兵。
    idx = _int(top, 3, -1)
    h = gamedata.hero(hid)
    if not h:
        return (_sc_skill({"iHeroId": hid}), "Hero_SkillLevelUp_SC(英雄 %d 不存在)" % hid)
    snap = _snapshot_cost()
    if idx >= 0:
        res = hero_growth.skill_up(hid, idx)
    else:
        # 没给序号：按配置顺序找第一个能升的。
        # ★ 收集**真实原因**：第一版这里写死「没有可升级的技能」，
        #   结果金币不够时日志也显示这句话 —— 排查时被误导了一整轮。
        #   现在把所有槽位的拒绝理由都记下来，一条都升不了时回第一条。
        res = None
        reasons = []
        for slot in hero_growth.skill_slots(h.get("iBaseId")):
            ok, why, _c = hero_growth.can_skill_up(h, slot["key"])
            if ok:
                res = hero_growth.skill_up(hid, slot["key"])
                break
            reasons.append("技能%d(%s): %s" % (slot["key"], slot["skill_id"], why))
        if res is None:
            res = {"ok": False,
                   "reason": reasons[0] if reasons else "该英雄没有可升级技能配置"}
    if not res.get("ok"):
        return (_sc_skill(h), "Hero_SkillLevelUp_SC(%d 拒绝: %s)" % (hid, res.get("reason")))
    _note(ctx, [hid])
    _pay_note(ctx, snap)
    # 阶段487b：skill_up 的返回键也是 key（= skillId），index 是兼容别名。
    #   只取 index 会在键名切换期拿到 None ⇒ "%d format" 崩在日志格式化上。
    _k = res.get("index")
    if _k is None:
        _k = res.get("key")
    return (_sc_skill(res["hero"]),
            "Hero_SkillLevelUp_SC(%d 技能%s %s->%s)"
            % (hid, _k, res.get("from"), res.get("to")))


def h_sublim_up(ctx, direct=False):
    """10481 uses Advanced costs; 10407 uses one promotion Max book."""
    top = _top(ctx.get("cs") or b"")
    hid = _int(top, 0)
    h = gamedata.hero(hid)
    if not h:
        return (proto2.enc_wrap(SC_DIRECT_SUBLIM if direct else SC_SUBLIM_UP,
                                {"iHeroId": hid}),
                "Hero_SublimLevelUp_SC(英雄 %d 不存在)" % hid)
    snap = _snapshot_cost()
    if direct:
        res = hero_growth.direct_sublim_up(hid)
    else:
        res = hero_growth.sublim_up(hid)
    if not res.get("ok"):
        return (_sc_sublim(h, direct),
                "Hero_SublimLevelUp_SC(%d 拒绝: %s)" %
                (hid, res.get("reason") or "已满或无配置"))
    _note(ctx, [hid])
    _pay_note(ctx, snap)
    return (_sc_sublim(res["hero"], direct),
            "Hero_SublimLevelUp_SC(%d -> 升华%d%s)"
            % (hid, res.get("to"), " (Max book)" if direct else ""))


def h_direct_sublim(ctx):
    return h_sublim_up(ctx, direct=True)


def _fill_with_items(hero, food, need, item_id):
    """Direct/一键升星时，用「通灵体」把不足的同名英雄补上。

    【依据（客户端 IsHeroCanStarUp #main/84 pc58-71）】
        if 1 < iStarLevel then
            itemNum = GetItemNumById(UpStar[iStarLevel].m_ItemConsume)
            if iStarLevel <= itemNum then return true end   -- 光靠道具就能升
        end
        ... 否则去数同名英雄
      也就是说：**通灵体 1 个顶 1 个同名英雄**，凑够 m_HeroConsume / iStarLevel
      就让按钮可点。这是官方设计里「没抽到重复也能升星」的兜底路径。

    ⇒ Direct 升星（玩家不手选材料）必须自己走这条，否则「通灵体攒了一堆但
      升不了星」——那正是试玩时会碰到的第一堵墙。
    """
    short = int(need or 0) - len(food or [])
    if short <= 0 or not item_id:
        return 0
    have = gamedata.item_count(item_id)
    return max(0, min(short, have))


def h_direct_star(ctx):
    """10405 consumes one level Max material for maximum stars and level."""
    top = _top(ctx.get("cs") or b"")
    hid = _int(top, 0)
    h = gamedata.hero(hid)
    if not h:
        return (_sc_direct_star({"iHeroId": hid}),
                "Hero_DirectStarLevelUp_SC(英雄 %d 不存在)" % hid)

    if gamedata.item_count(LEVEL_MAX_ITEM_ID) > 0:
        valid_stars = [star for star in hero_cfg.valid_stars(h.get("iBaseId"))
                       if star <= hero_cfg.max_star()]
        if not valid_stars:
            return (_sc_direct_star(h),
                    "Hero_DirectStarLevelUp_SC(%d 没有可用的正式星级)" % hid)
        target_star = max(valid_stars)
        target_level = int(hero_cfg.level_cap(target_star))
        old_star = int(h.get("iStarLevel") or valid_stars[0])
        old_level = int(h.get("iLevel") or 1)
        if old_star >= target_star and old_level >= target_level:
            return (_sc_direct_star(h),
                    "Hero_DirectStarLevelUp_SC(%d 已达到%d星%d级)"
                    % (hid, target_star, target_level))

        snap = _snapshot_cost()
        with gamedata._lock:
            if (int(h.get("iStarLevel") or 0) >= target_star
                    and int(h.get("iLevel") or 1) >= target_level):
                return (_sc_direct_star(h),
                        "Hero_DirectStarLevelUp_SC(%d already at maximum)" % hid)
            if not gamedata.spend_item(LEVEL_MAX_ITEM_ID, 1):
                return (_sc_direct_star(h),
                        "Hero_DirectStarLevelUp_SC(%d 直升书不足)" % hid)
            h["iStarLevel"] = target_star
            h["iLevel"] = target_level
            h["iExp"] = 0
            hero_growth._refresh_power(h)
        if old_star < target_star:
            import quest_taps
            quest_taps.emit("hero_star", hero_id=hid,
                            base_id=int(h.get("iBaseId")), star=target_star)
        if old_level < target_level:
            import quest_taps
            quest_taps.emit('hero_exp', hero_id=hid,
                            base_id=int(h.get('iBaseId')), ups=target_level - old_level, gain=0)
        _note(ctx, [hid])
        if isinstance(ctx, dict):
            # 20008 replaces the hero data object.  The open detail panel
            # re-queries it, but hero cards keep their old object references.
            # Rebuild the list once before 10406 redraws the current screen.
            ctx.setdefault("hero_push", {})["fullRefresh"] = True
        _pay_note(ctx, snap)
        return (_sc_direct_star(h),
                "Hero_DirectStarLevelUp_SC(%d 直升书 %d星%d级->%d星%d级)"
                % (hid, old_star, old_level, target_star, target_level))

    return (_sc_direct_star(h),
            "Hero_DirectStarLevelUp_SC(%d 拒绝: 等级Max直升书不足)" % hid)


def _pick_food(hero, need):
    """给 Direct 升星挑材料：同名、不是自己、不在队伍、等级最低的优先。"""
    need = int(need or 0)
    if need <= 0:
        return []
    base = int(hero.get("iBaseId"))
    hid = int(hero.get("iHeroId"))
    _tid, team = gamedata.team()
    in_team = {int(t[0]) for t in (team or [])}
    cands = [h for h in gamedata.heroes()
             if int(h.get("iBaseId")) == base
             and int(h.get("iHeroId")) != hid
             and int(h.get("iHeroId")) not in in_team
             and int(h.get("iStarLevel", 1)) == int(hero.get("iStarLevel", 1))]
    cands.sort(key=lambda x: (int(x.get("iLevel", 1)), int(x.get("iHeroId"))))
    return [int(h["iHeroId"]) for h in cands[:need]]


def h_oneclick_star(ctx):
    """10497 一键升星。`vOneClickStarLevelupHero` 是 **vec**（数组），不是单个结构。

    ★★ [阶段496b ★] 这条以前读错了容器，导致**整个 op 静默失效** ★★

      proto 表（`proto2._doc["struct"]["Cmd_Hero_OneClickStarLevelUp_CS"]`）：
          vOneClickStarLevelupHero  tag 0  tc = `vec:OneClickStarLevelUpHeroInfo`
      而旧实现读的是 `f.tag == 0 and f.typ == T_SBEG`（单个结构），
      于是**永远读不到**，直接回 `iErrorCode=1` 的「无 stData」——
      玩家点「一键升星」永远没反应，而日志里看起来只是「参数不对」。

      正确形状：
          70                                   <- 外层 SBeg(0)
            50 01                              <- tag0 vec，count=1
              70                               <- 元素 SBeg
                00 <hid>  01 <lv>  02 <vec>  03 <num>   80
            80                                 <- 外层 SEnd

      顺带：客户端一次可以送**多个**英雄（`Form_QuickUpStarPro#41` 的列表），
      所以要逐个结算，并且 `vHeroIdList` 只放**成功**的那些（契约 F/E-13）。

    ★ 这是「消耗了不减少」的另一条通道：op 本身就没跑，
      所以点一键升星时材料一个都不扣 —— 玩家看到的同样是「无限物品」。
    """
    top = _top(ctx.get("cs") or b"")
    items = _vec_structs(top, 0)
    if not items:
        # 兼容旧形态（单个 SBeg）—— 万一客户端换版本又按单个结构发
        for f in top:
            if f.tag == 0 and f.typ == T_SBEG:
                items = [f.value or []]
                break
    if not items:
        return (proto2.enc_wrap(SC_ONECLICK_STAR, {"iErrorCode": 1}),
                "Hero_OneClickStarLevelUp_SC(无 vOneClickStarLevelupHero)")
    snap = _snapshot_cost()
    ok_ids, notes = [], []
    seen_targets = set()
    for st in items:
        hid = _int(st, 0)
        to_level = _int(st, 1)
        food = _ints(st, 2)
        use_item = _int(st, 3)
        h = gamedata.hero(hid)
        if not h or hid in seen_targets:
            notes.append("%d 不存在" % hid)
            continue
        seen_targets.add(hid)
        if not food and not use_item:
            cost = hero_growth.star_cost(h) or {}
            food = _pick_food(h, cost.get("hero_consume"))
            # 不足部分用通灵体补（同 h_direct_star 的依据）
            use_item = _fill_with_items(h, food, cost.get("hero_consume"),
                                        cost.get("item_id"))
        res = hero_growth.quick_star_up(hid, to_level, food, use_item)
        if not res.get("ok"):
            notes.append("%d 拒绝(%s)" % (hid, res.get("reason")))
            continue
        _note(ctx, [hid], deleted=res.get("eaten") or [])
        ok_ids.append(int(hid))
        notes.append("%d %s->%s" % (hid, res.get("from"), res.get("to")))
    # ★ 扣费记账必须在**所有**英雄结算完之后：
    #   一个请求里改多个英雄时，只有最终快照差才是这一批的总消耗。
    _pay_note(ctx, snap)
    if not ok_ids:
        return (proto2.enc_wrap(SC_ONECLICK_STAR, {"iErrorCode": 1}),
                "Hero_OneClickStarLevelUp_SC(全部被拒: %s)" % ";".join(notes))
    # iErrorCode 缺省 0 = 成功；vHeroIdList 只放成功的
    return (proto2.enc_wrap(SC_ONECLICK_STAR,
                            {"vHeroIdList": ok_ids, "iErrorCode": 0}),
            "Hero_OneClickStarLevelUp_SC(%d 个成功: %s)"
            % (len(ok_ids), ";".join(notes)))


def h_awaken(ctx, quick=False):
    """21951 / 21953 觉醒解锁；普通与快速请求的材料字段形状不同。"""
    top = _top(ctx.get("cs") or b"")
    hid = _int(top, 0)
    slot = _int(top, 1)
    cost_heroes = _ints(top, 2) if quick else [_int(top, 2)]
    cost_heroes = [x for x in cost_heroes if x]
    cost_item = 0 if quick else _int(top, 3)
    h = gamedata.hero(hid)
    if not h:
        return (proto2.enc_wrap(SC_AWAKEN_QUICK if quick else SC_AWAKEN,
                                {"uiHeroUid" if quick else "iHeroUid": hid,
                                 "uiTargetSlotId" if quick else "iSlotId": slot}),
                "Awakening_UnLock_SC(英雄 %d 不存在)" % hid)
    snap = _snapshot_cost()
    res = hero_growth.awaken(hid, slot or None, cost_item_id=cost_item,
                            cost_hero_ids=cost_heroes, quick=quick)
    if not res.get("ok"):
        return (proto2.enc_wrap(SC_AWAKEN_QUICK if quick else SC_AWAKEN,
                                {"uiHeroUid" if quick else "iHeroUid": hid,
                                 "uiTargetSlotId" if quick else "iSlotId": slot}),
                "Awakening_UnLock_SC(%d 拒绝: %s)" % (hid, res.get("reason")))
    _note(ctx, [hid], deleted=res.get("eaten") or [])
    _pay_note(ctx, snap)
    return (_sc_awaken(res["hero"], slot, quick, items=res.get('returns')),
            "Awakening_UnLock_SC(%d 层%s flag=%d)"
            % (hid, res.get("layers") or [], res.get("flag") or 0))


def h_awaken_quick(ctx):
    return h_awaken(ctx, quick=True)


def _hero_lock_push_body(statuses):
    """20116.mHeroLock = map<heroUid, map<HeroLockType, count>>。

    客户端 `IsHeroActiveLock` 读取 `mHeroLock[uid][HeroLockType_Active]`，
    Active 的枚举值为 1。proto2 对该字段没有导出元素类型，所以必须给权威 raw。
    """
    pairs = [(int(hid), 1 if int(status) else 0)
             for hid, status in (statuses or {}).items() if int(hid) > 0]
    raw = bytearray(w_header(0, T_MAP)) + w_varint(len(pairs))
    for hid, status in pairs:
        raw += w_pos(0, hid)
        raw += w_header(0, T_MAP) + w_varint(1)
        raw += w_pos(0, 1)       # HeroLockType_Active
        raw += w_pos(0, status)
    return proto2.enc_wrap(20116, {"mHeroLock": {"__raw": bytes(raw)}})


def h_hero_lock(ctx):
    """10485 锁定/解锁英雄；支持单个 iHeroId 和批量 vHero。"""
    top = _top(ctx.get("cs") or b"")
    primary = _int(top, 0)
    status = 1 if _int(top, 1) else 0
    requested = ([primary] if primary else []) + _ints(top, 2)
    targets = []
    for hid in requested:
        hid = int(hid)
        if hid > 0 and hid not in targets and gamedata.hero(hid):
            targets.append(hid)
    with gamedata._lock:
        for hid in targets:
            gamedata.hero(hid)["bLocked"] = status
    if targets and isinstance(ctx, dict):
        box = ctx.setdefault("hero_lock_push", {})
        for hid in targets:
            box[int(hid)] = status
    return (proto2.enc_wrap(SC_HERO_LOCK, {}),
            "Hero_SetLockStatus_SC(%s -> %d)"
            % (",".join(str(x) for x in targets) or "无有效英雄", status))


def h_hero_like(ctx):
    """10409 关注/取消关注；bLike 随完整 CmdHeroData 持久化并推回客户端。"""
    top = _top(ctx.get("cs") or b"")
    hid = _int(top, 0)
    liked = 1 if _int(top, 1) else 0
    hero = gamedata.hero(hid)
    if hero:
        with gamedata._lock:
            hero["bLike"] = liked
        _note(ctx, [hid])
    return (proto2.enc_wrap(SC_HERO_LIKE, {}),
            "Hero_SetLike_SC(%d -> %d%s)"
            % (hid, liked, "" if hero else " 英雄不存在"))


def h_hero_detail(ctx):
    """10495 英雄详情。

    `HeroDetailDataRsp.vData` 的元素类型客户端**没导出**（proto2 里 tc=None），
    所以这里按「客户端 handler 读法」构造：vHeroIds 里的每个 id 回一条
    CmdHeroData（客户端 `_HandlerMessage` 里就是用 `HeroData` 的同一套字段读的）。
    回空列表是安全的 —— 客户端查不到会退回本地 m_CharactorDatas。

    ★ CS 的形状是 `70 <stData 的字段> 80` —— `_top()` 已经把外层那层剥掉了，
      返回的**直接就是 stData 的字段**，所以 vHeroIds 就是 top 里的 tag1。
      不要再去 top 里找 tag0 的 SBeg：那个是 `stRole`（PlayerIDType）。
    """
    top = _top(ctx.get("cs") or b"")
    ids = _ints(top, 1)
    if not ids:
        ids = [int(h["iHeroId"]) for h in gamedata.heroes()]
    rows = []
    for hid in ids:
        h = gamedata.hero(hid)
        if h:
            rows.append(hero_growth.hero_row(h))
    vals = {"stData": {"vHeroIds": [int(x) for x in ids]}}
    if rows:
        # vData 的 tc=None：proto2 会用「按元素值推类型」兜底 -> CmdIDNum 形态，
        # 那会把 CmdHeroData 写坏。所以这里用 __raw 直接给权威字节 ——
        # **注意 __raw 要含容器头**（tag + T_VEC + count），因为它是整个字段的编码。
        from sdp import w_header, w_varint, T_VEC as _VEC
        raw = bytearray(w_header(1, _VEC)) + w_varint(len(rows))
        for r in rows:
            raw += proto2._enc_struct_elem("CmdHeroData", r, 1)
        vals["stData"]["vData"] = {"__raw": bytes(raw)}
    return (proto2.enc_wrap(SC_HERO_DETAIL, vals),
            "Hero_GetHeroDetailData_SC(%d 个英雄)" % len(rows))


# ---------------------------------------------------------------- 遣散（阶段491）
def h_hero_fired(ctx):
    """10487 遣散（LayOff）。CS{vHeroId} → 删除实例 + 返还 SellPrice + 推 20115。

    为什么这里不用 gamedata.del_hero：del_hero 是养成「吃同名英雄」的入口，
    语义是**不返还**；遣散要按 Unit.m_SellPrice 折算返还，且删除后必须
    **推 20115**（del_hero 不推包，push 由各调用方自行记账）。
    全部数值/删除/记账逻辑在 hero_growth.layoff。
    """
    top = _top(ctx.get("cs") or b"")
    ids = _ints(top, 0)
    if not ids:
        # vHeroId 可能被客户端打包成单个 SBeg 单字段，兜底读 tag0 的裸 int
        for f in top:
            if f.tag == 0 and f.typ == T_POS:
                ids.append(f.value)
    ids = sorted({int(x) for x in ids if int(x) > 0})
    if not ids:
        return (proto2.enc_wrap(SC_HERO_FIRED, {}),
                "Hero_Fired_SC(空 vHeroId)")
    return hero_growth.layoff(ids, ctx)


def pushes_hero_fired(ctx):
    """遣散的推送：先 20115 摘人，再 20007/20055/20004/20005 补返还。

    ★ 顺序：20115 必须**先**发。客户端 _HandlerMessage_Push_DelHeroData 会把
      被删 id 从 m_CharactorDatas/m_CharactorList/m_CharactorSameNameData 摘掉，
      随后再收到 20008（若编队也变了）时 SetHeroData 才不会把已删实例重新写回。
    ★ 用 pop：ctx 是整条连接复用的同一个 dict，只读不清会在后续每个业务回合
      重推一遍（阶段487 同一条教训）。
    """
    box = (ctx.pop("hero_fired_push", None) if isinstance(ctx, dict) else None) or {}
    out = []
    dead = box.get("deleted") or []
    if dead:
        out.append((20115, proto2.enc_wrap(20115, {"vStHeroIDType": dead}),
                    "Push_DelHeroData(遣散 %d)" % len(dead)))
    items = box.get("items") or []
    if items or box.get("coin") or box.get("diamond"):
        # ★★ [阶段496] 遣散返还是**获得**，同样按通道分派 ★★
        #   旧实现把全部返还塞进一条 20007。返还是按 `Unit.m_SellPrice` 算的，
        #   里面**可能含水系 id**（5★ 的兜底返还就是 `1,50000;4,100` 金币+钻石，
        #   而 1/4 走 20004/20005，不走背包）—— 塞进 20007 的表现是
        #   「遣散了一只五行英雄，顶栏金币没涨」。
        #   走 reward_pushes 后由通道表决定 op，不再靠调用点逐个记得。
        pairs = [(int(i), int(n)) for i, n in items]
        if box.get("coin"):
            pairs.append((1, int(gamedata.currency().get("coin", 0) or 0)))
        if box.get("diamond"):
            pairs.append((4, int(gamedata.currency().get("diamond", 0) or 0)))
        out.extend(builders.reward_pushes(pairs))
    if box.get("heroIds"):
        # 编队变了才推一次 SetHeroData 增量（把还活着的人重画一遍）
        try:
            rows = hero_growth.push_bodies(box["heroIds"])
            out.extend(rows)
        except Exception:  # noqa: BLE001
            pass
    return out


# ---------------------------------------------------------------- 推送
def pushes(op, ctx):
    """把 ctx["hero_push"] 转成 [(op, body, label)]。由 handlers.post_push 调用。

    ★ 用 pop：ctx 是整条连接复用的同一个 dict（dualsrv_spawn.handler_ctx），
      只读不清会让「上次改了谁」在每个业务回合重推一遍 —— 阶段487 的
      20005 发了 89774 条就是这条。消费完必须清账。
    """
    box = (ctx.pop("hero_push", None) if isinstance(ctx, dict) else None) or {}
    out = []
    lock_statuses = ((ctx.pop("hero_lock_push", None)
                      if isinstance(ctx, dict) else None) or {})
    if int(op or 0) == 10401:
        # 10402 的 tag5 元素类型未导出，塞进列表回包会导致整包解码失败；
        # 等 10402 建完英雄实例后，用独立 20116 恢复全部锁状态。
        lock_statuses = {int(h["iHeroId"]): 1 if h.get("bLocked") else 0
                         for h in gamedata.heroes()}
    if lock_statuses:
        out.append((20116, _hero_lock_push_body(lock_statuses),
                    "Push_HeroLockStatus(%d 个)" % len(lock_statuses)))
    # 被吃掉的英雄必须先推 20115。客户端没有注册 20078 的 handler；旧实现
    # 发 20078 后存档虽然已经删除，觉醒/升星材料列表仍会保留旧实例直到重登。
    # 删除包排在 20008 前，避免目标英雄刷新时从旧的同名英雄缓存重建材料列表。
    dead = box.get("deleted") or []
    if dead:
        try:
            out.append((20115, builders.push_del_hero(dead),
                        "Push_DelHeroData(养成吃掉 %d 个)" % len(dead)))
        except Exception:  # noqa: BLE001
            import traceback
            traceback.print_exc()
    ids = box.get("heroIds") or []
    if ids:
        out.extend(hero_growth.push_bodies(ids))
    if box.get("fullRefresh"):
        rows = hero_growth.hero_rows()
        out.append((20060, builders.push_hero_list(rows),
                    "Push_HeroList(直升后重建卡片 %d 个)" % len(rows)))
    items = box.get("items") or []
    if items or box.get("coin") or box.get("diamond"):
        # ★★ [阶段496 ★] 这里以前无条件只发一条 20007，把所有变化的 id 都塞进去。
        #    两个后果（都是本轮用户报的症状）：
        #      ① id=5（英雄经验药水）客户端读的是 `PlayerData.m_ExpItem`，
        #         只有 **20135** 能写。塞进 20007 只改 `m_Items` 那份副本 ——
        #         界面那个数字**恒不变** ⇒ 升级扣了 200 本经验书，数字还是原样
        #         ⇒ 玩家看到「经验书无限」。
        #      ② 货币（金币 1 / 钻石 4）压根没进这条路径 —— 升星扣 10 万金币
        #         在推送计划里查无此事。
        #    ⇒ 统一交给 `builders.reward_pushes`（全项目唯一的「变化 → op」转换处）。
        #      它按 `builders.item_channel` 分派：5→20135、1→20004、4→20005、
        #      水晶族→20055、其余→20007，并且一律推**绝对值**（客户端语义）。
        #    `_pay_note` 给的是 delta（负数 = 消耗），reward_pushes 只看符号与
        #      非零，出包时自己取真值 —— 所以「扣到 0」也能正确推 0。
        pairs = [(int(i), int(n)) for i, n in items]
        if box.get("coin"):
            pairs.append((1, int(box["coin"])))
        if box.get("diamond"):
            pairs.append((4, int(box["diamond"])))
        out.extend(builders.reward_pushes(pairs))
    return out


# ---------------------------------------------------------------- op 表
HANDLERS = {
    10465: h_level_up,
    10479: h_star_up,
    10471: h_skill_up,
    10481: h_sublim_up,
    10405: h_direct_star,
    10407: h_direct_sublim,
    10497: h_oneclick_star,
    21951: h_awaken,
    21953: h_awaken_quick,
    10409: h_hero_like,
    10485: h_hero_lock,
    10495: h_hero_detail,
}


# ---------------------------------------------------------------- 自检
def _selftest():
    import tempfile
    import state

    fails = []

    def chk(cond, msg, extra=""):
        if cond:
            print("   [OK] %s %s" % (msg, extra))
        else:
            print("   [!!] %s %s" % (msg, extra))
            fails.append(msg)

    tmp = tempfile.mkdtemp(prefix="wor_hh_")
    state.SAVE_PATH = os.path.join(tmp, "save.json")
    gamedata._D = None
    gamedata.load()
    gamedata.seed_heroes()

    def cs(op, vals):
        return proto2.enc(op, vals)

    h = gamedata.heroes()[0]
    hid = h["iHeroId"]

    print("① 10465 升级（真 CS 字节）")
    gamedata.doc()["items"]["5"] = 100000
    ctx = {"cs": cs(10465, {"iHeroId": hid, "iToLevel": 3})}
    body, label = h_level_up(ctx)
    print("   ", label)
    chk("->" in label and "拒绝" not in label, "升级成功")
    chk(gamedata.hero(hid)["iLevel"] >= 2, "存档等级上涨",
        gamedata.hero(hid)["iLevel"])
    chk(ctx.get("hero_push", {}).get("heroIds"), "登记了推送")

    print("② 10479 升星（必须先满级）")
    ctx = {"cs": cs(10479, {"iHeroId": hid, "vStHeroIDs": [], "iUseItemNum": 0})}
    body, label = h_star_up(ctx)
    print("   ", label)
    chk("拒绝" in label, "未满级时拒绝")
    # 练满
    cap = hero_growth.level_cap(gamedata.hero(hid))
    gamedata.doc()["items"]["5"] = 10 ** 9
    hero_growth.level_up(hid, cap)
    gamedata.add_currency(coin=10 ** 7)
    cost = hero_growth.star_cost(gamedata.hero(hid))
    food = []
    for _i in range((cost or {}).get("hero_consume", 0)):
        f = gamedata.add_hero(h["iBaseId"], star=gamedata.hero(hid)["iStarLevel"])
        if f:
            food.append(f["iHeroId"])
    ctx = {"cs": cs(10479, {"iHeroId": hid, "vStHeroIDs": food, "iUseItemNum": 0})}
    body, label = h_star_up(ctx)
    print("   ", label)
    chk("->" in label and "拒绝" not in label, "满级后升星成功")

    print("②b 10405 等级Max直升书：只扣书并直升 6 星 60 级")
    direct = gamedata.add_hero(2008, star=1)
    direct["iLevel"] = 1
    direct["iExp"] = 37
    hero_growth._refresh_power(direct)
    direct_hid = direct["iHeroId"]
    gamedata.doc()["items"][str(LEVEL_MAX_ITEM_ID)] = 1
    other_items_before = {
        str(key): int(value) for key, value in gamedata.items().items()
        if int(key) != LEVEL_MAX_ITEM_ID
    }
    currency_before = dict(gamedata.currency())
    hero_ids_before = {int(row["iHeroId"]) for row in gamedata.heroes()}
    ctx = {"cs": cs(10405, {"iHeroId": direct_hid})}
    body, label = h_direct_star(ctx)
    print("   ", label)
    chk("直升书" in label and "拒绝" not in label, "10405 命中直升书分支")
    chk(gamedata.item_count(LEVEL_MAX_ITEM_ID) == 0, "只扣 1 本直升书")
    chk(direct["iStarLevel"] == 6 and direct["iLevel"] == 60
        and direct["iExp"] == 0, "英雄达到 6 星 60 级且经验清零")
    other_items_after = {
        str(key): int(value) for key, value in gamedata.items().items()
        if int(key) != LEVEL_MAX_ITEM_ID
    }
    chk(other_items_after == other_items_before
        and gamedata.currency() == currency_before,
        "不消耗其他道具、金币或货币")
    chk({int(row["iHeroId"]) for row in gamedata.heroes()} == hero_ids_before,
        "不消耗其他英雄")
    ops = {op for op, _payload, _label in pushes(10405, ctx)}
    chk(20008 in ops and 20060 in ops and 20007 in ops,
        "推送含英雄更新、卡片列表重建和直升书扣除", ops)

    print("③ 10471 升技能（CS 不带技能标识，服务端自选）")
    h = gamedata.hero(hid)
    slot = (hero_growth.skill_slots(h["iBaseId"]) or [{}])[0]
    key = slot.get("key")
    gamedata.add_currency(coin=10 ** 7)
    c = hero_growth.skill_cost(h, key) if key is not None else None
    for iid, num in ((c or {}).get("require") or []):
        gamedata.add_item(iid, num)
    ctx = {"cs": cs(10471, {"iHeroId": hid, "vCostHeroId": [], "vCostItem": []})}
    body, label = h_skill_up(ctx)
    print("   ", label)
    chk("->" in label, "技能升级成功")
    chk(str(key) in (gamedata.hero(hid).get("mSkillLevel") or {}),
        "mSkillLevel 用 0-based 下标作键", gamedata.hero(hid).get("mSkillLevel"))

    print("④ 10481 / 10407 升华")
    # Ordinary promotion consumes configured materials; Direct consumes a book.
    h = gamedata.hero(hid)
    for lv in range(int(h.get("iSublimLevel") or 0) + 1,
                    hero_growth.sublim_max(h) + 1):
        c = hero_cfg.advanced_cost(h.get("iBaseId"), lv) or {}
        for iid, num in c.get("items") or []:
            gamedata.add_item(iid, num)
    ctx = {"cs": cs(10481, {"iHeroId": hid})}
    body, label = h_sublim_up(ctx)
    print("   ", label)
    chk("升华" in label and "拒绝" not in label, "普通升华成功")
    gamedata.doc()["items"][str(hero_growth.SUBLIM_MAX_ITEM_ID)] = 1
    ctx = {"cs": cs(10407, {"iHeroId": hid})}
    body, label = h_direct_sublim(ctx)
    print("   ", label)
    chk("升华" in label and "拒绝" not in label, "Direct 连升成功")

    print("⑤ 21951 觉醒")
    h = gamedata.hero(hid)
    rows = hero_growth.awaken_rows(h)
    selected = (rows[0].get("items") or [])[-1] if rows else [0, 0]
    for iid, _num in (rows[0].get("items") or []) if rows else []:
        gamedata.doc()["items"][str(iid)] = 0
    gamedata.add_item(selected[0], selected[1])
    ctx = {"cs": cs(21951, {"iHeroUid": hid, "iSlotId": 1, "iCostHeroUid": 0,
                            "iCostItemId": selected[0]})}
    body, label = h_awaken(ctx)
    print("   ", label)
    chk("flag=" in label and "拒绝" not in label, "觉醒成功")
    chk(hero_growth.awaken_count(gamedata.hero(hid)["iAwakeningFlag"]) == 1,
        "层数=1")

    print("⑤b 21953 快速觉醒：uiTargetSlotId 是目标阶段，不是位掩码")
    quick_target = gamedata.add_hero(h["iBaseId"], star=h["iStarLevel"])
    quick_cost = [gamedata.add_hero(h["iBaseId"], star=h["iStarLevel"])
                  for _ in range(5)]
    ctx = {"cs": cs(21953, {"uiHeroUid": quick_target["iHeroId"],
                             "uiTargetSlotId": 5,
                             "vCostHeroUid": [x["iHeroId"] for x in quick_cost]})}
    body, label = h_awaken_quick(ctx)
    print("   ", label)
    chk("层[1, 2, 3, 4, 5]" in label and "flag=31" in label
        and "拒绝" not in label, "Quick 一次觉醒到 V（flag=31）")
    chk(hero_growth.awaken_count(quick_target["iAwakeningFlag"]) == 5,
        "Quick 实际觉醒层数=5", quick_target["iAwakeningFlag"])
    deleted = ctx.get("hero_push", {}).get("deleted") or []
    chk(set(deleted) == {x["iHeroId"] for x in quick_cost},
        "登记祭品删除推送", deleted)
    quick_pushes = pushes(21953, ctx)
    quick_ops = [op for op, _payload, _label in quick_pushes]
    chk(20115 in quick_ops, "觉醒祭品立即推 20115", quick_ops)
    chk(20078 not in quick_ops, "不再推客户端无 handler 的 20078", quick_ops)
    chk(quick_ops.index(20115) < quick_ops.index(20008),
        "20115 删除祭品早于 20008 刷新目标英雄", quick_ops)

    def lock_values(payload):
        fields, _used = parse_struct(payload)
        top = fields[0].value if fields and fields[0].typ == T_SBEG else fields
        outer = next((f for f in top if f.tag == 0 and f.typ == T_MAP), None)
        result = {}
        if not outer:
            return result
        _count, elements = outer.value
        for index in range(0, len(elements), 2):
            if index + 1 >= len(elements):
                break
            hid_field, lock_map = elements[index], elements[index + 1]
            if hid_field.typ != T_POS or lock_map.typ != T_MAP:
                continue
            _inner_count, inner = lock_map.value
            for inner_index in range(0, len(inner), 2):
                if inner_index + 1 < len(inner) and inner[inner_index].value == 1:
                    result[int(hid_field.value)] = int(inner[inner_index + 1].value)
        return result

    print("⑤c 10485 锁定/解锁 + 20116 嵌套锁类型")
    ctx = {"cs": cs(10485, {"iHeroId": hid, "iStatus": 1, "vHero": [hid]})}
    body, label = h_hero_lock(ctx)
    lock_pushes = pushes(10485, ctx)
    lock_payload = next((payload for op, payload, _lab in lock_pushes if op == 20116), b"")
    chk(gamedata.hero(hid).get("bLocked") == 1, "锁定状态写入英雄存档", label)
    chk(lock_values(lock_payload).get(hid) == 1,
        "20116 写 HeroLockType_Active=1", lock_values(lock_payload))
    chk(not pushes(10485, ctx), "锁推送消费后清账")

    ctx = {"cs": cs(10485, {"iHeroId": hid, "iStatus": 0, "vHero": [hid]})}
    h_hero_lock(ctx)
    unlock_pushes = pushes(10485, ctx)
    unlock_payload = next((payload for op, payload, _lab in unlock_pushes if op == 20116), b"")
    chk(gamedata.hero(hid).get("bLocked") == 0
        and lock_values(unlock_payload).get(hid) == 0,
        "解锁写 0 并立即推送", lock_values(unlock_payload))

    # 留下锁定状态，后面验证落盘与登录恢复。
    ctx = {"cs": cs(10485, {"iHeroId": 0, "iStatus": 1, "vHero": [hid]})}
    h_hero_lock(ctx)
    pushes(10485, ctx)

    print("⑤d 10409 关注/取消关注 + 20008")
    ctx = {"cs": cs(10409, {"iHeroId": hid, "bLike": 1})}
    body, label = h_hero_like(ctx)
    like_pushes = pushes(10409, ctx)
    chk(gamedata.hero(hid).get("bLike") == 1, "关注状态写入英雄存档", label)
    chk(any(op == 20008 for op, _payload, _lab in like_pushes),
        "关注立即推完整英雄数据", [op for op, _payload, _lab in like_pushes])
    ctx = {"cs": cs(10409, {"iHeroId": hid, "bLike": 0})}
    h_hero_like(ctx)
    pushes(10409, ctx)
    chk(gamedata.hero(hid).get("bLike") == 0, "取消关注写入 0")
    ctx = {"cs": cs(10409, {"iHeroId": hid, "bLike": 1})}
    h_hero_like(ctx)
    pushes(10409, ctx)

    print("⑥ 10495 英雄详情")
    ctx = {"cs": cs(10495, {"stData": {"vHeroIds": [hid]}})}
    body, label = h_hero_detail(ctx)
    print("   ", label)
    chk("1 个英雄" in label, "回了一个英雄")
    from sdp import T_SBEG as SB
    fs, used = parse_struct(body)
    chk(used == len(body), "可完整解析", "%d/%d" % (used, len(body)))

    print("⑦ 推送：只发 20008 + 材料镜像，且只发一次")
    ctx = {"cs": cs(10465, {"iHeroId": hid, "iToLevel": 0})}
    h_level_up(ctx)
    pu = pushes(10465, ctx)
    ops = [p[0] for p in pu]
    chk(20008 in ops, "有 20008", ops)
    chk(20117 not in ops, "没有 20117（会多建实例）")
    chk(20060 not in ops, "没有 20060（整表替换）")
    chk(len(pushes(10465, ctx)) == 0, "消费后清账（再调为空）")
    chk("hero_push" not in ctx, "ctx 无残留")

    print("⑧ 材料扣除镜像")
    gamedata.add_item(2001, 5)
    ctx = {"hero_push": {"items": [(2001, gamedata.item_count(2001))]}}
    pu = pushes(0, ctx)
    chk(any(p[0] == 20007 for p in pu), "有 20007", [p[0] for p in pu])

    print("⑨ 遣散（10487）")
    # 再造一个英雄专门遣散，避免动到前面用例养出来的 hid
    food = gamedata.add_hero(h["iBaseId"], star=1)
    fid = food["iHeroId"]
    coin0 = gamedata.currency().get("coin", 0)
    n0 = len(gamedata.heroes())
    ctx = {"cs": cs(10487, {"vHeroId": [fid]})}
    body, label = h_hero_fired(ctx)
    print("   ", label)
    chk("遣散" in label and "拒绝" not in label, "遣散成功", label)
    chk(gamedata.hero(fid) is None, "实例已删")
    chk(len(gamedata.heroes()) == n0 - 1, "英雄数 -1", "%d->%d" % (n0, len(gamedata.heroes())))
    pus = pushes_hero_fired(ctx)
    ops = [p[0] for p in pus]
    chk(20115 in ops, "推 20115（客户端 DelHeroData handler）", ops)
    chk(20078 not in ops, "不推 20078（客户端无 handler）", ops)
    chk(len(pushes_hero_fired(ctx)) == 0, "遣散推送消费后清账")
    # 返还落进存档（金币型走 currency）
    chk(gamedata.currency().get("coin", 0) >= coin0,
        "返还未倒扣金币", "%d->%d" % (coin0, gamedata.currency().get("coin", 0)))

    print("⑩ 锁定/关注落盘与登录恢复")
    gamedata.flush()
    state.load(state.SAVE_PATH)
    gamedata.load(state.SAVE_PATH)
    chk(gamedata.hero(hid).get("bLocked") == 1
        and gamedata.hero(hid).get("bLike") == 1,
        "重载后锁定与关注仍存在")
    login_pushes = pushes(10401, {})
    login_lock = next((payload for op, payload, _lab in login_pushes if op == 20116), b"")
    chk(lock_values(login_lock).get(hid) == 1,
        "10402 后用 20116 恢复锁定状态", lock_values(login_lock).get(hid))

    print()
    if fails:
        print("自检失败 %d 项：%s" % (len(fails), fails))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(_selftest())
