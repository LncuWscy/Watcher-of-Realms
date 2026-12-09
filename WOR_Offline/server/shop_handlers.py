# -*- coding: utf-8 -*-
"""shop_handlers —— 商店系统的**协议层**（阶段485）。

只做三件事：解析 CS → 调 shop_sys → 造 SC 字节 + 把「本回合发生了什么」写进 ctx。
所有业务判断（在售/限购/价格/扣费/发货）都在 shop_sys，本文件不许自己算钱。

--------------------------------------------------------------- 协议（权威来源 proto2.json）
  11751 Cmd_Shop_GetList_CS  {}
  11752 Cmd_Shop_GetList_SC  {vAllProduct: vec<CmdShopItem>, iFirstCharge, iGetFirstReward}
  11753 Cmd_Shop_Refresh_CS  {}
  11754 Cmd_Shop_Refresh_SC  {}
  11755 Cmd_Shop_Buy_CS      {iProductId, iNum, iCostItemId, iActivityId}
  11756 Cmd_Shop_Buy_SC      {vBuyItem: vec<CmdIDNum>}
  11757 Cmd_Shop_RefreshValidTime_CS {vProductId: vec<int>}
  11758 Cmd_Shop_RefreshValidTime_SC {}

★ CmdShopItem 的字段（阶段484 实机修正过，别再改回去）：
      iProductId(tag0) / iNextFreshTime(tag1) / iHasBuyNum(tag2) / iExpireTime(tag3)
  **不是** CmdIDNum。旧实现把 (itemId, num, price) 塞进 CmdIDNum 的键名，
  编码器静默丢字段 → 每个元素都是空 SBeg → 客户端按 productId=0 查货架 → 空商店。
  构造一律走 builders.shop_item()，它只写这三个键。

★ 商品内容（给什么、多少钱）**不在协议里**：客户端用自己的 CData_Shop 按
  productId 查图标/价格/限购。所以服务端只报「哪些 productId 在售」+
  「你买过几次」，任何试图在 11752 里塞价格的做法都是错的（客户端不读）。

--------------------------------------------------------------- 推送（post_push 转发）
  20007 Push_SetItem            普通道具入包（增量）
  20004/20005/20006 Push_SetCoin / SetDiamond / SetEnergy   角色货币变动（绝对值）
  20105 Push_ShopItem           货架变了（买了限购商品 / 刷新后），让客户端重画剩余次数
  20152 Push_UpdateArtifactData 买到的神器（元素是 CmdArtifactData）
  20114 Push_UpdateEquipData    （借 equip_handlers 的通道，见 pack()）
  20178 Push_RewardTips         「获得物品」弹窗（默认关，见 _tips_enabled）

实现说明（诚实标注）：
  · 20006 的 iEnergyRecoverTime 是「下一点体力的恢复时间」，表里没有真值，
    按游戏惯例给 now+300（5 分钟/点）。若实机显示倒计时异常，调 ENERGY_RECOVER_S。
  · 20178 的 iTipsType 是枚举，取值没有配置可对；默认不发（WOR_SHOP_TIPS=1 开），
    避免用未知枚举值让客户端弹窗逻辑走到未测分支。
  · 11753（刷新）不扣费：CData_ShopItemRefresh 表在这份导出里**不存在**
    （cfg469 只有 23 张表），无价可收。私服口径 = 刷新免费，只重置限购。

自检：python shop_handlers.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import builders
import cfg469
import gamedata
import proto2
import shop_sys
import subscription
from sdp import parse_struct, T_SBEG, T_POS, T_VEC

# 体力每点恢复秒数（20006 用；见文件头「实现说明」）
ENERGY_RECOVER_S = int(os.environ.get("WOR_ENERGY_RECOVER_S", "300"))


# ---------------------------------------------------------------- CS 解析
def _top(cs):
    """把请求体剥到业务负载字段列表（与 handlers._top 同一约定，但不能 import 它：
    handlers 要 import 本模块，反向 import 会成环）。"""
    if not cs:
        return []
    try:
        fs, _ = parse_struct(cs)
    except Exception:  # noqa: BLE001
        return []
    if len(fs) == 1 and fs[0].typ == T_SBEG:
        return fs[0].value
    return fs


def _field(fields, tag):
    for f in fields or []:
        if f.tag == tag:
            return f
    return None


def _int(fields, tag, default=0):
    f = _field(fields, tag)
    if f is None or f.typ != T_POS:
        return default
    return f.value


def _ints(fields, tag):
    f = _field(fields, tag)
    if f is None or f.typ != T_VEC:
        return []
    _, sub = f.value
    return [x.value for x in sub if x.typ == T_POS]


# ---------------------------------------------------------------- 11751 货架列表
def h_get_list(ctx):
    """11751 → 11752：下发全部在售 productId（含已购次数与下次刷新时间）。"""
    compensation = shop_sys.compensate_first_charge()
    exp_compensation = shop_sys.compensate_hero_exp_boost()
    daily_free_compensation = shop_sys.compensate_daily_free_gift()
    monthly_compensation = shop_sys.compensate_monthly_cards()
    monthly_daily = shop_sys.claim_all_active_monthly_cards()
    delay_compensation = shop_sys.compensate_delay_gifts()
    delay_energy_compensation = shop_sys.compensate_delay_gift_energy()
    limit = int(os.environ.get("WOR_SHOP_LIMIT", "0") or 0)
    rows = shop_sys.client_rows(limit=(limit or 0))
    st = shop_sys._store()
    body = builders.shop_list_sc(rows,
                                 first_charge=int(st.get("first_charge") or 0),
                                 got_first=int(st.get("first_got") or 0))
    all_grants = ((compensation.get("grants") or [])
                  + (daily_free_compensation.get("grants") or [])
                  + (monthly_compensation.get("grants") or [])
                  + (monthly_daily.get("grants") or []))
    all_got = ((compensation.get("got") or [])
               + (daily_free_compensation.get("got") or [])
               + (monthly_compensation.get("got") or [])
               + (monthly_daily.get("got") or []))
    delay_removed = delay_compensation.get("removed") or []
    box = _grant_box(all_grants, fresh=True)
    if delay_energy_compensation.get("moved"):
        box["currency"]["energy"] = int(gamedata.currency().get("energy") or 0)
    exp_removed = int(exp_compensation.get("removed") or 0)
    box["cost"] = ((compensation.get("removed") or [])
                   + (daily_free_compensation.get("removed") or [])
                   + delay_removed
                   + ([(shop_sys.HERO_EXP_BOOST_ITEM_ID, -exp_removed)]
                      if exp_removed else []))
    if exp_compensation.get("applied"):
        box["heroExpBuff"] = True
    if compensation.get("applied"):
        box["firstChargeStatus"] = 1
    if _tips_enabled():
        box["tips"] = [builders.item(i, n) for i, n in all_got]
    ctx["shop_push"] = box
    parts = []
    if compensation.get("applied"):
        parts.append("补发首充%d项" % len(compensation.get("got") or []))
    if daily_free_compensation.get("applied"):
        parts.append("修复每日免费礼包%d项" % len(
            daily_free_compensation.get("got") or []))
    if monthly_compensation.get("applied"):
        parts.append("补发月卡购买奖励%d项" % len(
            monthly_compensation.get("got") or []))
    if monthly_daily.get("kinds"):
        parts.append("领取月卡每日奖励%d张" % len(monthly_daily["kinds"]))
    if exp_compensation.get("applied"):
        parts.append("激活经验加成%d天" % int(
            exp_compensation.get("count") or 0))
    if delay_compensation.get("applied"):
        parts.append("迁移延时礼包%d个" % len(
            delay_compensation.get("products") or []))
    if delay_energy_compensation.get("moved"):
        parts.append("恢复礼包体力%d" % int(delay_energy_compensation["moved"]))
    suffix = ("，" + "，".join(parts)) if parts else ""
    for pid in delay_compensation.get("products") or []:
        _plan_delay_gift_quests(ctx, pid)
    return (body, "Shop_GetList_SC(下发%d 件%s)" % (len(rows), suffix))


# ---------------------------------------------------------------- 11753 刷新
def h_refresh(ctx):
    """11753 → 11754：更新时间，并推 20105 让客户端重画货架。

    客户端会在午夜自动发送此请求，不能在这里清空全部购买记录。
    日/周限购是否到期已由 shop_sys.bought() 的周期键处理。
    """
    st = shop_sys._store()
    st["refresh"] = int(time.time())
    try:
        gamedata.flush()
    except Exception:  # noqa: BLE001
        pass
    ctx["shop_push"] = {"fresh": True}
    return (proto2.enc_wrap(11754, {}),
            "Shop_Refresh_SC(保留限购记录)")


# ---------------------------------------------------------------- 11755 购买
def h_buy(ctx):
    """11755 → 11756：买一件（可多件）。

    CS: {iProductId, iNum, iCostItemId, iActivityId}
      · iNum 缺省 1；<=0 直接拒（不猜成 1，避免静默买错）
      · iCostItemId 是客户端选定的支付货币。服务端**按表价收**，
        不一致时只记一行日志 —— 客户端说用哪种货币不改变商品价格，
        信它等于给「花 1 金币买钻石」开门。
      · 皮肤返场商品的 iActivityId 必须匹配当天活动，其他商品保留原路径。
    """
    top = _top(ctx.get("cs"))
    pid = _int(top, 0, 0)
    num = _int(top, 1, 1)
    cost_item = _int(top, 2, 0)
    act_id = _int(top, 3, 0)

    if num < 1:
        res = {"ok": False, "code": "bad_num",
               "msg": "iNum=%d 非法" % num, "product": None}
    elif pid in shop_sys.DIAMOND_SKU_PRODUCTS:
        res = shop_sys.purchase_diamond_sku(pid, num)
    else:
        import skin_sale
        # A stale skin-discount ActivityId can accompany a normal shop product
        # from the SkinStore panel. Route known shop products by product ID so
        # that activity metadata cannot turn them into expired event offers.
        product = shop_sys.by_id(pid)
        is_skin_sale_product = (pid in skin_sale.EVENT_PRODUCTS
                                or pid == skin_sale.FALLBACK
                                or pid in skin_sale.COMPANION_PRODUCTS)
        if is_skin_sale_product or (product is None and skin_sale.is_activity(act_id)):
            res = skin_sale.purchase(pid, num, act_id)
            if not res.get('ok'):
                ctx['response_code'] = 1
        else:
            if product and product.get('passKind') and act_id and act_id != product['passActivity']:
                res = {'ok': False, 'code': 'wrong_pass_activity',
                       'msg': 'Product belongs to another pass activity', 'product': product}
            else:
                res = shop_sys.buy(pid, num)

    p = res.get("product") or {}
    official_cost_ids = {int(x[0]) for x in (p.get("prices") or [])}
    if cost_item and p and official_cost_ids and cost_item not in official_cost_ids:
        print("[shop] 客户端指定支付货币 %s 与表价 %s 不符（按表价收）"
              % (cost_item, p.get("priceItemId")), file=sys.stderr)
    if act_id:
        print("[shop] purchase activity id=%s" % act_id, file=sys.stderr)

    if res.get("ok"):
        subscription_row = None
        monthly_card_row = None
        monthly_daily_row = None
        if pid in subscription.PRODUCTS:
            try:
                subscription_row = subscription.purchase(pid, num)
            except Exception as e:  # noqa: BLE001
                print("[shop] 特权卡订阅写入失败 pid=%s: %s" % (pid, e),
                      file=sys.stderr)
        if pid in shop_sys.MONTHLY_CARD_PRODUCTS:
            try:
                monthly_card_row = shop_sys.purchase_monthly_card(pid, num)
                # A newly activated card includes today's daily reward.  Settle
                # it in the purchase response so the player does not need to
                # reopen the shop.  last_claim_day keeps same-day renewals
                # idempotent.
                monthly_daily_row = shop_sys.claim_monthly_cards([pid])
            except Exception as e:  # noqa: BLE001
                print("[shop] 月卡写入失败 pid=%s: %s" % (pid, e),
                      file=sys.stderr)
        # Old client build 1.6.39 reads these flags from 11752 to switch the
        # first-charge shelf after a successful local cash purchase.
        if res.get("cash"):
            st = shop_sys._store()
            st["first_charge"] = 1
            if pid in (1101001, 1101002):
                st["first_got"] = 1
            try:
                gamedata.flush()
            except Exception:  # noqa: BLE001
                pass
        got = list(res.get("got") or [])
        grants = list(res.get("grants") or [])
        if monthly_card_row:
            got.extend(monthly_card_row.get("got") or [])
            grants.extend(monthly_card_row.get("grants") or [])
        if monthly_daily_row:
            got.extend(monthly_daily_row.get("got") or [])
            grants.extend(monthly_daily_row.get("grants") or [])
        body = proto2.enc_wrap(11756, {
            "vBuyItem": [builders.item(i, n) for i, n in got],
        })
        box = _grant_box(grants, fresh=True, product_id=pid)
        if subscription_row:
            box["subscription"] = True
        if monthly_card_row:
            box["monthlyCard"] = True
        if pid in shop_sys.FIRST_CHARGE_PRODUCT_IDS:
            box["firstChargeStatus"] = 1
        if res.get("delayGift"):
            box["delayGift"] = True
            _plan_delay_gift_quests(ctx, pid)
        # ★★ [阶段496] 支付的**消耗**也要推 ★★
        #   以前的 box 只有「获得了什么」。而 CData_Shop 里大量商品用
        #   **非货币**支付（实测 626 件里 25 号「史诗觉醒币」最典型），
        #   扣掉之后背包里那个数字一动不动 —— 与「经验书用不完」同一个病。
        #   这里记支付项的 delta（负数），由 pushes() 交给 reward_pushes 分通道出包。
        box["cost"] = [(int(i), -int(n)) for i, n in (res.get("paid") or [])]
        if _tips_enabled():
            box["tips"] = [builders.item(i, n) for i, n in got]
        ctx["shop_push"] = box
        pay_text = ",".join("%s×%s" % x for x in (res.get("paid") or []))
        mode = "现金直购" if res.get("cash") else (pay_text or "免费")
        return (body, "Shop_Buy_SC(pid=%s %s×%d %s 奖励%d项 已购%d)"
                % (pid, p.get("name"), res.get("num") or 0, mode,
                   len(got), res.get("bought") or 0))

    # An empty successful reply still triggers the client's success callback.
    ctx["response_code"] = {"no_money": 1012, "limit": 1}.get(res.get("code"), 1)
    ctx["shop_push"] = {"skip": True}
    return (proto2.enc_wrap(11756, {}),
            "Shop_Buy_SC(失败 %s: %s)" % (res.get("code"), res.get("msg")))


def _tips_enabled():
    return os.environ.get("WOR_SHOP_TIPS", "0") == "1"


def _grant_box(grants, fresh=False, product_id=0):
    """Translate shop_sys grant records into the shared push accumulator."""
    box = {"items": [], "currency": {}, "equip": [], "artifact": [],
           "heroes": [], "new_base": [], "skins": [], "cost": [],
           "fresh": bool(fresh), "productId": int(product_id or 0),
           "heroExpBuff": False}
    for grant_row in grants or []:
        iid = int(grant_row.get("itemId") or 0)
        n = int(grant_row.get("num") or 0)
        kind = grant_row.get("kind")
        detail = grant_row.get("detail") or {}
        if kind == "currency":
            field = shop_sys.MONEY[iid]
            box["currency"][field] = int(
                (gamedata.currency() or {}).get(field) or 0)
        elif kind == "equip":
            box["equip"].extend([e for e in gamedata.equips()
                                 if int(e.get("iItemUid") or 0)
                                 in (detail.get("uids") or [])])
        elif kind == "artifact":
            box["artifact"].extend([a for a in gamedata.artifacts()
                                    if int(a.get("iItemUid") or 0)
                                    in (detail.get("uids") or [])])
        elif kind == "hero":
            box["heroes"].extend(detail.get("heroes") or [])
            box["new_base"].extend(detail.get("new_base") or [])
        elif kind == "skin":
            box["skins"].extend(detail.get("skinIds") or [])
        elif kind == 'camp_skin':
            box.setdefault('campSkins', []).extend(detail.get('campSkinIds') or [])
        elif kind == "boost":
            # vBuyItem still shows the purchased entitlement, but there is no
            # inventory stack to push: the server stored an expiry timestamp.
            if iid == shop_sys.HERO_EXP_BOOST_ITEM_ID:
                box["heroExpBuff"] = True
            elif iid == 4021:
                box["goldBuff"] = True
            continue
        else:
            box["items"].append((iid, n))
    return box


def _plan_delay_gift_quests(ctx, product_id):
    """Make the newly activated seven-day rows available without a relog."""
    cfg = shop_sys.DELAY_GIFT_CONFIG.get(int(product_id or 0))
    if not cfg:
        return
    try:
        import quest_handlers
        import questengine
        rows = [quest_handlers.quest_row(questengine.status(qid))
                for qid in cfg["tasks"]]
        ctx.setdefault("quest_pushes", []).append((
            20140, builders.push_set_quest_list(rows),
            "Push_SetQuestListData(延时礼包%d条)" % len(rows)))
    except Exception as e:  # noqa: BLE001
        print("[shop] 延时礼包任务推送失败 pid=%s: %s" %
              (product_id, e), file=sys.stderr)


# ---------------------------------------------------------------- 11757 刷新有效时间
def h_refresh_valid_time(ctx):
    """11757 → 11758：客户端问「这些商品的刷新倒计时」。回空对象即可。

    倒计时其实已经在 11752 的 iNextFreshTime 里给了；客户端单独问一次是补拉。
    真返回结构（SC 无字段）说明服务端不需要回内容 —— 只需让客户端拿到应答，
    否则它会一直等这个 seq。
    """
    ids = _ints(_top(ctx.get("cs")), 0)
    ctx["shop_push"] = {"skip": True}
    return (proto2.enc_wrap(11758, {}),
            "Shop_RefreshValidTime_SC(询问 %d 件)" % len(ids))


def h_restore_subscription(ctx):
    """10935 → 10936，并重推服务端存档中的有效订阅。"""
    ctx["shop_push"] = {"subscription": True}
    return (proto2.enc_wrap(10936, {}), "Store_IAP_RestoreSubscription_SC")


def h_monthly_card_get_reward(ctx):
    """51501 → 51502：领取有效月卡当天的正式每日奖励。"""
    activity_ids = _ints(_top(ctx.get("cs")), 0)
    res = shop_sys.claim_monthly_cards(activity_ids)
    ctx["shop_push"] = _grant_box(res.get("grants"), fresh=False)
    if not res.get("grants"):
        ctx["shop_push"]["skip"] = True
    return (proto2.enc_wrap(51502, {
        "vReward": [builders.item(i, n) for i, n in res.get("got") or []],
        "vActivityId": res.get("activity_ids") or [],
    }), "Act_DiamondCard_GetReward_SC(请求%d张，领取%d张，奖励%d项)"
        % (len(activity_ids), len(res.get("kinds") or []),
           len(res.get("got") or [])))


# ---------------------------------------------------------------- 推送打包
def hero_exp_buff_push(now_ms=None):
    """Return the active hero EXP buff push, or ``None`` when expired.

    Role_Init.vBuffs is not consistently applied by this client build.  Keep
    the purchase-time and login-time payload identical by constructing the
    authoritative Push_UpdateRoleBuff in one place.
    """
    return timed_role_buff_push(1, now_ms)


def timed_role_buff_push(buff_id, now_ms=None):
    expiry = {1: shop_sys.hero_exp_boost_until,
              2: shop_sys.gold_boost_until}[int(buff_id)]
    current_ms = int(time.time() * 1000) if now_ms is None else int(now_ms)
    expires_ms = expiry() * 1000
    remaining_seconds = max(0, (expires_ms - current_ms + 999) // 1000)
    if remaining_seconds <= 0:
        return None
    # CheckBuffState compares the sum with server time in milliseconds, while
    # the buff detail popup formats iCalculateParam as seconds.
    trigger_value = expires_ms - remaining_seconds
    return (20154, proto2.enc_wrap(20154, {
        "mBuffs": {int(buff_id): {
            "iBuffId": int(buff_id),
            "iLastTriggerTime": trigger_value,
            "iCalculateParam": remaining_seconds,
        }},
        # Client 1.6.39 defines Modify=1 and Del=2. Zero is not an add/update
        # operation and can leave m_PlayerBuffs empty after a repeat purchase.
        "iOpt": 1,
    }), "Push_UpdateRoleBuff(%s +100%%)" % ("EXP" if buff_id == 1 else "Gold"))


def active_role_buff_pushes(now_ms=None):
    return [push for buff_id in (1, 2)
            for push in [timed_role_buff_push(buff_id, now_ms)] if push]


def pushes(op, ctx):
    """由 handlers.post_push 调用：把 ctx["shop_push"] 转成 [(op, body, label)]。"""
    # ★ pop 不是 get：ctx 整条连接复用，只读不清会让历史购买记录每个回合
    #   都重推一遍（与 quest_handlers.pushes / equip_handlers.pushes 同一契约）。
    box = (ctx.pop("shop_push", None) if isinstance(ctx, dict) else None) or {}
    if not box or box.get("skip"):
        return []
    out = []

    if box.get("firstChargeStatus") is not None:
        out.append((20159, proto2.enc_wrap(20159, {
            "iStatus": int(box.get("firstChargeStatus") or 0)}),
            "Push_FirstChargeStatus"))

    if box.get("subscription"):
        out.append((20061, subscription.push_body(),
                    "Push_Store_Subscription(%d)" % len(subscription.rows())))

    if box.get("heroExpBuff"):
        buff_push = hero_exp_buff_push()
        if buff_push:
            out.append(buff_push)

    if box.get("goldBuff"):
        buff_push = timed_role_buff_push(2)
        if buff_push:
            out.append(buff_push)

    # ★★ [阶段496] 先处理「支付消耗」★★
    #   支付的可能是货币（1/4）也可能是背包道具（实测 626 件里最典型的是
    #   25 号「史诗觉醒币」）。以前这一路**完全没推** ⇒ 买完东西，
    #   背包里付出去的那种币数字一动不动（= 用户报的「无限物品」同族）。
    #   `box["cost"]` 里存的是 delta（负数），出包交给 reward_pushes 分通道。
    cost = box.get("cost") or []
    if cost:
        out.extend(builders.reward_pushes([(int(i), int(n)) for i, n in cost]))

    items = box.get("items") or []
    if items:
        # Push_SetItem.iNum is an absolute inventory value. Route through the
        # shared reward planner so every item channel reads final server truth.
        out.extend(builders.reward_pushes([(int(i), int(n)) for i, n in items]))

    cur = box.get("currency") or {}
    if "coin" in cur:
        out.append((20004, builders.push_coin(cur["coin"]), "Push_SetCoin"))
    if "diamond" in cur:
        out.append((20005, builders.push_diamond(cur["diamond"]), "Push_SetDiamond"))
    if "energy" in cur:
        out.append((20006, proto2.enc_wrap(20006, {
            "iEnergy": int(cur["energy"]),
            "iEnergyRecoverTime": int(time.time()) + ENERGY_RECOVER_S,
        }), "Push_SetEnergy"))

    equips = box.get("equip") or []
    if equips:
        # 借 equip_handlers 的推送通道（它无条件读 ctx["equip_push"]），
        # 好处是「装备变更」只有一处实现，商店不用自己拼 20114。
        ep = ctx.setdefault("equip_push", {})
        ep.setdefault("update", []).extend(equips)

    heroes = box.get("heroes") or []
    if heroes:
        import hero_growth
        out.append((20008, builders.push_hero_data(
            [hero_growth.hero_row(hero) for hero in heroes]),
            "Push_SetHeroData(%d)" % len(heroes)))
    # 20008 creates the instance. 20117 creates a second, incomplete instance
    # in this client build; 20119 is sufficient to update the owned-base set.
    for base_id, _hero_id in (box.get("new_base") or []):
        out.append((20119, builders.push_get_new_base_hero(base_id),
                    "Push_GetNewBaseHero(%d)" % base_id))

    arts = box.get("artifact") or []
    if arts:
        out.append((20152, proto2.enc_wrap(20152, {"vArtifacts": arts}),
                    "Push_UpdateArtifactData(%d 件)" % len(arts)))

    for skin_id in box.get("skins") or []:
        out.append((20207, proto2.enc_wrap(20207, {"iSkinId": int(skin_id)}),
                    "Push_Skin_Add(%d)" % int(skin_id)))
    for skin_id in box.get('campSkins') or []:
        out.append((20226, proto2.enc_wrap(20226, {'iSkinId': int(skin_id)}),
                    'Push_Campsite_Skin_Add'))

    if box.get("fresh"):
        pid = int(box.get("productId") or 0)
        # 20105 is an incremental update. A purchase does not change every
        # shelf; resending the entire catalogue rebuilt hundreds of cards.
        rows = shop_sys.client_rows(product_ids=[pid] if pid else None)
        out.append((20105, proto2.enc_wrap(20105, {"vAllFreshProduct": rows}),
                    "Push_ShopItem(重画 %d 件)" % len(rows)))

    tips = box.get("tips") or []
    if tips:
        out.append((20178, proto2.enc_wrap(20178, {
            "iTipsType": 1, "vCmdReward": tips, "uiParam": 0}),
            "Push_RewardTips"))
    return out


# ---------------------------------------------------------------- 分发表
HANDLERS = {
    10935: h_restore_subscription,
    11751: h_get_list,
    11753: h_refresh,
    11755: h_buy,
    11757: h_refresh_valid_time,
    51501: h_monthly_card_get_reward,
}


# ---------------------------------------------------------------- 自检
def _selftest():
    """离线自检：所有 SC 都要能「编出来 + 自己解回来」，ctx 推送形状要齐。"""
    import json
    import tempfile

    import state

    fails = []

    def chk(cond, msg, extra=""):
        if cond:
            print("   ok   %s" % msg)
        else:
            fails.append(msg)
            print("   FAIL %s %s" % (msg, extra))

    def roundtrip(body, want_tags, label):
        """SC 必须首字节 0x70、末字节 0x80，且能被 sdp 完整读回。"""
        ok_head = body[:1] == b"\x70"
        ok_tail = body[-1:] == b"\x80"
        try:
            fs, used = parse_struct(body)
        except Exception as e:  # noqa: BLE001
            chk(False, "%s 解析异常" % label, e)
            return None
        chk(ok_head and ok_tail, "%s 外层 0x70/0x80" % label, body[:4].hex(" "))
        chk(used == len(body), "%s 长度自洽" % label, "%d/%d" % (used, len(body)))
        top = fs[0].value if (len(fs) == 1 and fs[0].typ == T_SBEG) else fs
        got = {f.tag for f in top}
        chk(set(want_tags).issubset(got), "%s 含 tag %s" % (label, want_tags),
            sorted(got))
        return top

    tmp = tempfile.mkdtemp(prefix="wor_shoph_")
    state.SAVE_PATH = os.path.join(tmp, "save.json")
    gamedata._D = None
    gamedata.load()

    print("=" * 74)
    print("shop_handlers 自检   存档沙箱 = %s" % state.SAVE_PATH)
    print("=" * 74)

    print("\n① 11752 GetList")
    ctx = {}
    body, label = h_get_list(ctx)
    top = roundtrip(body, [0], "11752")
    n = 0
    if top:
        for f in top:
            if f.tag == 0 and f.typ == T_VEC:
                n = f.value[0]
                elems = f.value[1]
                chk(all(e.typ == T_SBEG for e in elems), "vAllProduct 元素都是结构体")
                if elems:
                    inner = {g.tag for g in elems[0].value}
                    chk(0 in inner, "元素含 tag0 (iProductId)", sorted(inner))
                break
    chk(n == len(shop_sys.catalog()) and n > 0,
        "下发件数与统一购买目录完全一致", n)
    chk(ctx.get("shop_push", {}).get("fresh") is True,
        "GetList 要求 20105 重画首次货架")
    get_list_ops = [op for op, _body, _label in pushes(11751, ctx)]
    chk(20105 in get_list_ops, "GetList 后续推送包含 20105", get_list_ops)
    print("      %s" % label)

    print("\n①b GetList：三种月卡每日奖励自动结算且当天幂等")
    for monthly_pid in (501001, 502001, 503001):
        shop_sys.purchase_monthly_card(monthly_pid)
    before_daily = {iid: shop_sys.balance(iid) for iid in (3, 4, 8, 17)}
    ctx = {}
    h_get_list(ctx)
    chk(shop_sys.balance(8) == before_daily[8] + 1, "稀有召唤月卡每日 +1")
    chk(shop_sys.balance(4) == before_daily[4] + 80, "钻石月卡每日 +80")
    chk(shop_sys.balance(3) == before_daily[3] + 300, "体力月卡每日 +300")
    chk(shop_sys.balance(17) == before_daily[17] + 20, "体力月卡自动战斗每日 +20")
    chk(all((shop_sys._store()["monthly_cards"][kind].get("last_claim_day")
             for kind in shop_sys.MONTHLY_CARD_CONFIG)), "三张月卡都记录领取日")
    once = {iid: shop_sys.balance(iid) for iid in (3, 4, 8, 17)}
    ctx = {}
    h_get_list(ctx)
    chk({iid: shop_sys.balance(iid) for iid in once} == once,
        "同一天重复打开商店不重复发月卡奖励")
    repeat_ops = [op for op, _body, _label in pushes(11751, ctx)]
    chk(20105 in repeat_ops, "重复打开仍推 20105 重画货架", repeat_ops)

    print("\n② 11754 Refresh：保留限购 + 请求推送货架")
    pid = shop_sys.catalog()[0]["productId"]
    p = shop_sys.by_id(pid)
    price_item = p["priceItemId"]
    if price_item in shop_sys.MONEY:
        gamedata.add_currency(**{shop_sys.MONEY[price_item]: 10 ** 7})
    else:
        gamedata.add_item(price_item, 10 ** 7)
    shop_sys.buy(pid, 1)
    chk(shop_sys.bought(pid) == 1, "买过一次（记账 1）", shop_sys.bought(pid))
    ctx = {}
    body, label = h_refresh(ctx)
    roundtrip(body, [], "11754")
    chk(shop_sys.bought(pid) == 1, "刷新后仍保留记账", shop_sys.bought(pid))
    chk(ctx["shop_push"]["fresh"] is True, "ctx 要求推 20105")
    print("      %s" % label)
    shop_sys.reset(pid)  # 隔离下一段购买自测，不模拟线上刷新行为。

    print("\n③ 11756 Buy：成功路径")
    ctx = {"cs": _pack_cs(11755, pid, 1)}
    body, label = h_buy(ctx)
    roundtrip(body, [0], "11756")
    box = ctx.get("shop_push") or {}
    chk(box.get("fresh") is True, "买成功要求重画货架")
    chk(bool(box.get("items") or box.get("currency") or box.get("equip")
             or box.get("artifact") or box.get("skins")),
        "ctx 里有真实发放", list(box))
    print("      %s" % label)

    print("\n③b 11756 Offline diamond SKU")
    sku_pid = min(shop_sys.DIAMOND_SKU_PRODUCTS)
    diamond_before = shop_sys.balance(4)
    ctx = {"cs": _pack_cs(11755, sku_pid, 1)}
    body, label = h_buy(ctx)
    roundtrip(body, [0], "11756(diamond SKU)")
    box = ctx.get("shop_push") or {}
    sku = shop_sys.DIAMOND_SKU_PRODUCTS[sku_pid]
    first_amount = sku["base"] + sku["extra"] + sku["first"]
    chk(shop_sys.balance(4) == diamond_before + first_amount,
        "首购钻石按基础+额外+首购奖励到账", shop_sys.balance(4))
    chk(box.get("currency", {}).get("diamond") == shop_sys.balance(4),
        "ctx 保存钻石最终绝对值", box)
    ps = pushes(11755, ctx)
    chk(20005 in [op for op, _body, _label in ps],
        "充值购买产生 20005 Push_SetDiamond", [op for op, _body, _label in ps])
    ctx = {"cs": _pack_cs(11755, sku_pid, 1)}
    h_buy(ctx)
    chk(shop_sys.balance(4) == diamond_before + first_amount +
        sku["base"] + sku["extra"], "同 SKU 第二次不重复首购奖励")
    chk(shop_sys._store()["diamond_sku_buy"].get(sku["sku"]) == 2,
        "SKU 购买次数持久化")

    print("\n③c 11756 月卡：购买当天结算且同日续费不重复每日奖励")
    monthly_pid = 501001
    shop_sys.reset(monthly_pid)
    shop_sys._store()["monthly_cards"] = {}
    gamedata.add_item(31011, 2 * shop_sys.by_id(monthly_pid)["priceNum"])
    summon_before = shop_sys.balance(8)
    ctx = {"cs": _pack_cs(11755, monthly_pid, 1)}
    body, label = h_buy(ctx)
    roundtrip(body, [0], "11756(monthly card)")
    chk(shop_sys.balance(8) == summon_before + 11,
        "首次购买同时到账购买奖励 10 和当日奖励 1",
        shop_sys.balance(8) - summon_before)
    chk(shop_sys._store()["monthly_cards"]["501"].get("last_claim_day")
        == shop_sys._period_key("day"), "首次购买记录当日领取日")
    shop_sys.reset(monthly_pid)
    renew_before = shop_sys.balance(8)
    ctx = {"cs": _pack_cs(11755, monthly_pid, 1)}
    h_buy(ctx)
    chk(shop_sys.balance(8) == renew_before + 10,
        "同一天续费只发购买奖励，不重复每日奖励",
        shop_sys.balance(8) - renew_before)
    tomorrow = int(time.time()) + 86400
    next_daily = shop_sys.claim_monthly_cards([monthly_pid], tomorrow)
    chk(next_daily.get("got") == [(8, 1)]
        and shop_sys.balance(8) == renew_before + 11,
        "次日可再次结算每日奖励", next_daily)

    print("\n③d 11756 皮肤礼包：所有权实时写入并推送")
    import skin_store
    import skin_sale
    gamedata.set_stage_score(skin_sale.CONFIG['unlock_stage'], 3)
    offer = skin_sale.current()
    skin_product = shop_sys.by_id(offer['productId'])
    skin_item = next(iid for iid, _num, _param in skin_product["rewards"]
                     if shop_sys._kind_of(iid) == "skin")
    skin_id = shop_sys.skin_cfg.skin_id_for_item(skin_item)
    for iid, amount, _param in skin_product['prices']:
        gamedata.add_item(iid, amount)
    shop_sys.reset(skin_product["productId"])
    ctx = {"cs": _pack_cs(11755, skin_product["productId"], 1, 0, offer['activityId'])}
    body, label = h_buy(ctx)
    roundtrip(body, [0], "11756(skin gift)")
    chk(skin_store.owns(skin_id), "皮肤所有权已写入", skin_id)
    chk(skin_id in (ctx.get("shop_push", {}).get("skins") or []),
        "ctx 记录新增皮肤", ctx.get("shop_push"))
    skin_ops = [op for op, _body, _label in pushes(11755, ctx)]
    chk(20207 in skin_ops, "皮肤购买产生 20207 Push_Skin_Add", skin_ops)

    print("\n④ 11756 Buy：失败路径（不存在商品 / 数量 0）")
    for cs_pid, cs_num, why in ((0, 1, "productId=0"), (pid, 0, "iNum=0")):
        ctx = {"cs": _pack_cs(11755, cs_pid, cs_num)}
        body, label = h_buy(ctx)
        roundtrip(body, [], "11756(%s)" % why)
        chk(ctx["shop_push"].get("skip") is True, "%s 不回推货架" % why)
        print("      %s" % label)

    print("\n⑤ 11758 RefreshValidTime")
    ctx = {"cs": _pack_cs(11757, [pid, shop_sys.catalog()[1]["productId"]])}
    body, label = h_refresh_valid_time(ctx)
    roundtrip(body, [], "11758")
    chk(ctx["shop_push"].get("skip") is True, "查询类不求推送")
    print("      %s" % label)

    print("\n⑥ 推送包形状")
    gamedata.add_item(999001, 7)
    ctx = {"shop_push": {
        "items": [(999001, 2)],
        "currency": {"coin": 1234, "diamond": 4321, "energy": 88},
        "artifact": [builders.artifact(1, 204301)],
        "skins": [2004100],
        "fresh": True,
        "tips": [builders.item(999001, 2)],
    }}
    ps = pushes(11755, ctx)
    ops = [x[0] for x in ps]
    for want in (20007, 20004, 20005, 20006, 20152, 20207, 20105, 20178):
        chk(want in ops, "推送里含 op %d" % want, ops)
    for op, b, lab in ps:
        chk(b[:1] == b"\x70" and b[-1:] == b"\x80", "op %d 外层完整" % op,
            b[:4].hex(" "))
        try:
            fs, used = parse_struct(b)
            chk(used == len(b), "op %d 可解回" % op, "%d/%d" % (used, len(b)))
        except Exception as e:  # noqa: BLE001
            chk(False, "op %d 解析失败" % op, e)
    item_packet = next(b for op, b, _ in ps if op == 20007)
    item_fields, _ = parse_struct(item_packet)
    item_top = (item_fields[0].value
                if len(item_fields) == 1 and item_fields[0].typ == T_SBEG
                else item_fields)
    item_vec = next(f for f in item_top if f.tag == 0 and f.typ == T_VEC)
    item_row = next(f.value for f in item_vec.value[1] if f.typ == T_SBEG)
    item_num = next(f.value for f in item_row if f.tag == 1 and f.typ == T_POS)
    chk(item_num == 7, "Push_SetItem 下发最终库存而非购买增量", item_num)

    print("\n⑦ 装备购买走 equip 通道（不自己拼 20114）")
    eq_p = next((x for x in shop_sys.catalog() if x["kind"] == "equip"), None)
    if eq_p is None:
        print("      （表里没有装备类商品，跳过）")
    else:
        ctx2 = {"shop_push": {"equip": [{"iItemUid": 1}], "fresh": False}}
        pushes(11755, ctx2)
        chk(bool(ctx2.get("equip_push", {}).get("update")),
            "ctx2.equip_push.update 被填", ctx2.get("equip_push"))

    print("\n⑧ 分发注册齐全")
    chk(set(HANDLERS) == {10935, 11751, 11753, 11755, 11757, 51501},
        "HANDLERS 注册 6 个 op", sorted(HANDLERS))

    print("\n" + "=" * 74)
    if fails:
        print("自检失败 %d 项：%s" % (len(fails), fails))
        return 1
    print("ALL PASS")
    return 0


def _pack_cs(op, *vals):
    """手工造一个 CS 负载，仅自检用（真机请求由客户端发）。

    sdp 的编码器在 sdp.py 里（w_sbeg/w_pos/w_vec/w_send），这里直接借 proto 层：
    CS 与 SC 共用同一套 tag 编码，字段名用 proto2 的权威表反查。
    """
    from sdp import w_sbeg, w_send, w_pos, w_vec
    sp = proto2.sc_spec(op)
    fields = (sp or {}).get("fields") or []
    body = w_sbeg(0)
    for f, v in zip(fields, vals):
        if isinstance(v, (list, tuple)):
            body += w_vec(f["tag"], [w_pos(0, int(x)) for x in v])
        else:
            body += w_pos(f["tag"], int(v))
    body += w_send(0)
    return body


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    sys.exit(_selftest())
