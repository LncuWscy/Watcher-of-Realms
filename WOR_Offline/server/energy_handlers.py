# -*- coding: utf-8 -*-
"""energy_handlers —— 体力获取的三条非道具路径（阶段497）。

================================================================= 【修的是什么】
用户报障：**恢复体力面板里「钻石」那一格点了没反应、钻石不减、体力不涨。**
（同族：友情点那一格。）

根因与服务端其它缺 op 完全同构 —— 这三个 op **一个 handler 都没有**：

    10183 Cmd_Role_BuyEnergy_CS           {iCostItemId, iCostNum, uiBuyNum}
    11329 Cmd_Friend_FriendPointToEnergy_CS {iTimes}
    11601 Cmd_Vip_BuyEnergy_CS            {iBuyMultiNum}

它们全部落到 `dualsrv_spawn` 末尾的「请求 id+1 通用空应答」：
日志里只有一行 `-> Cmd_Role_BuyEnergy_SC(10184,2B)`，载荷是空对象。
客户端拿到空 SC 后 `HandlerMessage_Role_BuyEnergy` 照常广播
`Role_BuyEnergySuccess`，于是**面板刷新了、数字一个没动**。

================================================================= 【钻石买体力的真值（字节码实据）】
价格**不是**固定 60，是按「今天第几次买」查 `CData_DiamondStrength`：

    PlayerData#11 _RefreshDiamondLimit（60 指令）
        0000-0003  R1 = mtPlayerData:GetEnergyBuyTimes()          -- nres=2
        0004-0011  R3 = CData_DiamondStrength:GetValue_ByCount(math.min(R2, R1+1))
        0012-0021  R7 = (R3 and R3.m_Cost) or 60                  -- 缺省 60
        0022-0029  若 已买次数 - 剩余次数 <= 0 → 显示红色 0
        0030-0043  m_GemBuyLimit_Text = 格式化(剩余, 总)

    PlayerData#125 GetEnergyBuyTimes（14 指令）
        0000-0003  t = mtTimeData:GetServerTimeS()
        0004-0005  if t <= m_uiEnergyBuyResetTime then m_uiEnergyBuyTimes = 0 end
        0008-0012  return m_uiEnergyBuyTimes, CData_DiamondStrength:GetCount()

    ⇒ **`uiEnergyBuyResetTime` 是「重置时刻」**（服务器时间超过它就归零），
      不是「购买时刻」。回包必须给「下一次重置的零点」，否则客户端
      下次登录会把次数清成 0（`t <= reset` 恒真）。

`DiamondStrength.json`（muf 权威导出 30 行）：1..19 = 60，20/21 = 80，
22/23 = 120，24/25 = 180，26/27 = 260，28/29 = 380，30 = 540。
**实测客户端发出的 10183 载荷是 `70 01 3c 02 01 80` = tag1(60), tag2(1)，
与表第 1 行完全一致** —— 这就是「价格走 DiamondStrength」的硬证据。

================================================================= 【每次买到多少体力】
配置里**没有**「买一次给多少体力」这一列，但客户端卡面给出了明确数量：

  线索 A（卡面显示）：`Form_UseEnergy#10 _RefreshDiamond`
      0022-0025  R4 = tonumber(m_BuyEnergyData2[2])        -- vBuyStamina 第二段 [2] = 200
      0035-0040  m_EnergItem4_CommonItem:SetData({ItemId=CurrencyType.Energy, ItemNum=R4})
      ⇒ 卡面写「体力 ×200」。

    ⇒ 卡面写「体力 ×200」，实机也要求 60 钻固定获得 200 点。

    WOR_BUY_ENERGY_PER=<n>   可覆盖一次购买量
    未设（默认）             固定获得 200 点

购买所得体力允许超过自然恢复上限；否则满体力购买会显示获得 0，超出部分还会
进入 `energy_pending`，造成刷图扣到上限后被暂存体力反复补回。

================================================================= 【友情点兑换体力（字节码实据）】
    FriendsData#76 SendMessage_Friend_FriendPointToEnergy(iTimes)
        只做两件事：`CS.iTimes = iTimes`、把当前体力存进一个 upvalue、发包。

    FriendsData#77 _HandlerMessage_Friend_FriendPointToEnergy（25 指令）
        0000-0001  if R2 == 0 then return end            -- 第三个参数（rspCode）
        0002-0004  R3 = msg.iEnergyNum - U0
        0005-0010  mtPlayerData:SetFriendHeartNum(msg.iFriendPointNum, R3)
        0011-0023  ShowUI(ID_FORM_ITEMREWARD, {[1]={iID=CurrencyType.Energy,
                                                    iNum=R3}})

    PlayerData#130 SetFriendHeartNum(newNum, extra)（35 指令）
        0000-0003  if not newNum or newNum < 0 then return false end
        0005-0008  changed = (m_FriendHeartNum ~= newNum)
        0009-0011  m_FriendHeartNum = newNum              -- ★ 绝对值写入
        0014-0018  R4 = (旧 - 新) * mtFriendsData:GetFriendHertRate()
        0019-0029  Broadcast(FriendHeartNum_Changed, R4); Broadcast(ResourceBar_Update)
        ⇒ **`extra` 这个第二参数从头到尾没被读过**（死参数）。
          `m_FriendHeartNum` 是「设成」，所以 SC 的 `iFriendPointNum` 必须是
          **兑换后的友情点余额（绝对值）**，不是本次消耗。

    FriendsData#75 GetFriendHertRate（41 指令）—— **这一段是定案的**：
        0016-0023  R2 = string.split(GetValue_ByConfig('vFriendPointToEnergyNum'), ';')
        0021-0024  m_FriendHertRate1 = tonumber(R2[1])          -- 150
        0025-0028  m_FriendHertRate2 = tonumber(R2[2])          -- 30
        0029-0032  m_FriendHertRate  = m_FriendHertRate2 / m_FriendHertRate1   -- 0.2
        0037-0039  return m_FriendHertRate, m_FriendHertRate2, m_FriendHertRate1
                          ^0.2(比例)         ^30(获得)        ^150(消耗)

    Form_UseEnergy#12 _RefreshFriendHeart（ins 16-46）消费这三个返回值：
        0016-0019  R4,R5,R6 = mtFriendsData:GetFriendHertRate()      -- nres=3
        0035-0040  卡面 SetData({ItemId=CurrencyType.Energy, ItemNum=R5})   -- R5 = 30
        0043-0046  按钮 SetText(ResourceNumFormat(R6))                     -- R6 = 150
    ⇒ 卡面写「花 150 友情点，得 30 体力」。**硬证据，不是推断。**

    比例 0.2 的用途在 `PlayerData#130`：
        Broadcast(FriendHeartNum_Changed, (旧-新) * m_FriendHertRate)
    —— 那是给 UI 换算「这次消耗折合多少体力」，与兑换本身无关。

    `iTimes` = 兑换几次。两个数都可被 `WOR_FRIEND_COST` / `WOR_FRIEND_ENERGY` 覆盖。

    ⚠️ 友情点余额本身走 **20055{iID=39}**（见 builders.push_friend_heart 的注释），
      客户端登录时**不会**从 GetInit 拿到它（FriendsData#24 里没有写
      m_FriendHeartNum 的指令），所以必须在登录/背包列表时补推一次。

================================================================= 【开关】
    WOR_BUY_ENERGY=0          关掉钻石买体力
    WOR_BUY_ENERGY_PER=<n>    一次买固定 n 点体力（默认 200）
    WOR_FRIEND_EXCHANGE=0     关掉友情点兑换
    WOR_FRIEND_COST=<n>       覆盖「每次消耗友情点」（默认读配置 150）
    WOR_FRIEND_ENERGY=<n>     覆盖「每次获得体力」（默认读配置 30）
    WOR_FRIEND_START=<n>      新档初始友情点（默认 0；仅供显式调试覆盖）

自检：python energy_handlers.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import builders
import cfg469
import gamedata
import proto2
from sdp import parse_struct, T_SBEG, T_POS

DIAMOND = cfg469.DIAMOND
ENERGY = cfg469.ENERGY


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
    for f in (fields or []):
        if f.tag == tag and f.typ == T_POS:
            try:
                return int(f.value)
            except (TypeError, ValueError):
                return default
    return default


def _flag(name, default="1"):
    return os.environ.get(name, default) != "0"


# ---------------------------------------------------------------- 公共：买多少体力
def buy_energy_amount():
    """一次买体力给多少点。`WOR_BUY_ENERGY_PER` 优先，默认固定 200。"""
    per = os.environ.get("WOR_BUY_ENERGY_PER", "").strip()
    if per:
        try:
            return max(1, int(per))
        except ValueError:
            pass
    return 200


# ---------------------------------------------------------------- 10183 钻石买体力
def h_buy_energy(ctx):
    """10183 -> 10184。CS: {iCostItemId, iCostNum, uiBuyNum}

    ★ 服务端**按表价收**，不信客户端给的 iCostNum（与 shop_sys.buy 同一纪律：
      信客户端等于给「花 1 钻买满体力」开门）。客户端报的单价只用来打日志。

    ★ 次数记账：`uiEnergyBuyTimes` 是「今天已买次数」，`uiEnergyBuyResetTime`
      是「下次重置时刻」（见模块头 PlayerData#125）。跨天由 gamedata 自动归零。
    """
    if not _flag("WOR_BUY_ENERGY"):
        ctx["energy_buy_push"] = {"skip": True}
        return (proto2.enc_wrap(10184, {}), "Role_BuyEnergy_SC(已关闭)")

    top = _top(ctx.get("cs"))
    cost_item = _int(top, 0, 0)
    cost_num = _int(top, 1, 0)
    buy_num = _int(top, 2, 1)
    if buy_num < 1:
        buy_num = 1

    times, reset = gamedata.energy_buy_state()
    limit = cfg469.energy_daily_buy_limit()
    if limit > 0 and times >= limit:
        ctx["energy_buy_push"] = {"skip": True}
        return (proto2.enc_wrap(10184, {
            "uiEnergyBuyTimes": times,
            "uiEnergyBuyResetTime": reset,
        }), "Role_BuyEnergy_SC(已达每日上限 %d 次)" % limit)

    # 买几次就按次数逐档累加钻石（第 1 次 60、第 20 次 80…）
    total_cost = 0
    for i in range(buy_num):
        total_cost += cfg469.diamond_cost_for_buy(times + i)
    if limit > 0:
        buy_num = min(buy_num, max(0, limit - times))
        total_cost = 0
        for i in range(buy_num):
            total_cost += cfg469.diamond_cost_for_buy(times + i)
    if buy_num <= 0:
        ctx["energy_buy_push"] = {"skip": True}
        return (proto2.enc_wrap(10184, {"uiEnergyBuyTimes": times,
                                        "uiEnergyBuyResetTime": reset}),
                "Role_BuyEnergy_SC(次数不足)")

    have = int(gamedata.currency().get("diamond", 0))
    if have < total_cost:
        # 余额不足：回包把真实次数/重置时间带回去，客户端据此重画按钮，
        # 不扣钱、不加体力。
        ctx["energy_buy_push"] = {"skip": True}
        return (proto2.enc_wrap(10184, {
            "uiEnergyBuyTimes": times,
            "uiEnergyBuyResetTime": reset,
        }), "Role_BuyEnergy_SC(钻石不足 需%d 有%d)" % (total_cost, have))

    if not gamedata.spend_currency(diamond=total_cost):
        ctx["energy_buy_push"] = {"skip": True}
        return (proto2.enc_wrap(10184, {}), "Role_BuyEnergy_SC(扣钻石失败)")

    gain = 0
    for _ in range(buy_num):
        gain += buy_energy_amount()
    gamedata.add_currency(allow_energy_overcap=True, energy=gain)
    new_times, new_reset = gamedata.add_energy_buy_times(buy_num)

    if cost_num and cost_num != total_cost:
        print("[energy] 客户端报单价 %d，服务端按表价收 %d（按表价为准）"
              % (cost_num, total_cost), file=sys.stderr)
    if cost_item and int(cost_item) != DIAMOND:
        print("[energy] 客户端指定支付 id=%s（表价固定钻石 %d，忽略）"
              % (cost_item, DIAMOND), file=sys.stderr)

    ctx["energy_buy_push"] = {
        "energy_gain": gain, "diamond_cost": total_cost,
        "times": new_times, "reset": new_reset,
    }
    return (proto2.enc_wrap(10184, {
        "iEnergyNum": int(gain),
        "uiEnergyBuyTimes": int(new_times),
        "uiEnergyBuyResetTime": int(new_reset),
    }), "Role_BuyEnergy_SC(买%d次 花%d钻 得%d体力 今日第%d次)"
        % (buy_num, total_cost, gain, new_times))


# ---------------------------------------------------------------- 11329 友情点兑换
def h_friend_to_energy(ctx):
    """11329 -> 11330。CS: {iTimes}

    SC: {iFriendPointNum(兑换后余额，绝对值), iEnergyNum(兑换后体力总量)}

    ★ `iFriendPointNum` 必须是**绝对值**：客户端
      `SetFriendHeartNum(msg.iFriendPointNum, ...)` 是「设成」（PlayerData#130）。
      回本次消耗量会让余额被写成 150，玩家的 600 点瞬间蒸发。

    ★ `iEnergyNum` 填**兑换后的体力总量**（绝对值，与 20006 同风格）。
      客户端用它减「兑换前体力」算弹窗数字（FriendsData#77 ins 2-4），
      填增量会让弹窗显示负数。
    """
    if not _flag("WOR_FRIEND_EXCHANGE"):
        ctx["energy_buy_push"] = {"skip": True}
        return (proto2.enc_wrap(11330, {}), "Friend_FriendPointToEnergy_SC(已关闭)")

    top = _top(ctx.get("cs"))
    times = _int(top, 0, 1)
    if times < 1:
        times = 1
    if times > 999:
        times = 999

    cost_per, gain_per = cfg469.friend_point_to_energy()
    need = cost_per * times
    have = gamedata.friend_heart()
    if have < need:
        # 余额不足：回绝对值（不变），客户端重画即可。
        ctx["energy_buy_push"] = {"skip": True}
        return (proto2.enc_wrap(11330, {
            "iFriendPointNum": int(have),
            "iEnergyNum": int(gamedata.currency().get("energy", 0)),
        }), "Friend_FriendPointToEnergy_SC(友情点不足 需%d 有%d)"
            % (need, have))

    if not gamedata.add_friend_heart(-need):
        ctx["energy_buy_push"] = {"skip": True}
        return (proto2.enc_wrap(11330, {}), "Friend_FriendPointToEnergy_SC(扣点失败)")

    gain = gain_per * times
    gamedata.add_currency(allow_energy_overcap=True, energy=gain)
    left = gamedata.friend_heart()
    now_energy = int(gamedata.currency().get("energy", 0))
    import quest_progress
    quest_progress.record('item_spent', need, item_id=39)

    ctx["energy_buy_push"] = {
        "energy_gain": gain, "friend_cost": need, "friend_left": left,
    }
    return (proto2.enc_wrap(11330, {
        "iFriendPointNum": int(left),
        "iEnergyNum": int(now_energy),
    }), "Friend_FriendPointToEnergy_SC(%d次 花%d友情点 得%d体力 余%d)"
        % (times, need, gain, left))


# ---------------------------------------------------------------- 11601 VIP 买体力
def h_vip_buy_energy(ctx):
    """11601 -> 11602。CS: {iBuyMultiNum}；SC: {iUserdNum}

    ★ 私服口径：与 10183 走**同一套**次数与价格（否则两条入口各记一份账，
      玩家可以两边各买 60 次）。`iUserdNum` 回「本次用掉的钻石」。

    ★ 为什么还要实现它：`_lua_grep_all.py "Cmd_Vip_BuyEnergy_CS"` 显示
      客户端确实注册了这个 op（VIP 面板/特权入口）。不回包会让那条路径卡 seq。
    """
    if not _flag("WOR_BUY_ENERGY"):
        ctx["energy_buy_push"] = {"skip": True}
        return (proto2.enc_wrap(11602, {}), "Vip_BuyEnergy_SC(已关闭)")

    top = _top(ctx.get("cs"))
    buy_num = _int(top, 0, 1)
    if buy_num < 1:
        buy_num = 1

    times, reset = gamedata.energy_buy_state()
    limit = cfg469.energy_daily_buy_limit()
    if limit > 0:
        buy_num = min(buy_num, max(0, limit - times))
    if buy_num <= 0:
        ctx["energy_buy_push"] = {"skip": True}
        return (proto2.enc_wrap(11602, {"iUserdNum": 0}),
                "Vip_BuyEnergy_SC(已达每日上限)")

    total_cost = 0
    for i in range(buy_num):
        total_cost += cfg469.diamond_cost_for_buy(times + i)
    have = int(gamedata.currency().get("diamond", 0))
    if have < total_cost:
        ctx["energy_buy_push"] = {"skip": True}
        return (proto2.enc_wrap(11602, {"iUserdNum": 0}),
                "Vip_BuyEnergy_SC(钻石不足 需%d 有%d)" % (total_cost, have))

    if not gamedata.spend_currency(diamond=total_cost):
        ctx["energy_buy_push"] = {"skip": True}
        return (proto2.enc_wrap(11602, {"iUserdNum": 0}), "Vip_BuyEnergy_SC(扣钻石失败)")

    gain = 0
    for _ in range(buy_num):
        gain += buy_energy_amount()
    gamedata.add_currency(allow_energy_overcap=True, energy=gain)
    new_times, new_reset = gamedata.add_energy_buy_times(buy_num)

    ctx["energy_buy_push"] = {
        "energy_gain": gain, "diamond_cost": total_cost,
        "times": new_times, "reset": new_reset,
    }
    return (proto2.enc_wrap(11602, {"iUserdNum": int(total_cost)}),
            "Vip_BuyEnergy_SC(买%d次 花%d钻 得%d体力)" % (buy_num, total_cost, gain))


# ---------------------------------------------------------------- 推送打包
def pushes(op, ctx):
    """由 handlers.post_push 调用：ctx["energy_buy_push"] -> [(op, body, label)]。

    ★ 只推**变化了的东西**，且一律绝对值：
        20006 Push_SetEnergy  体力（客户端读 GetEnergy）
        20005 Push_SetDiamond 钻石（客户端读 GetDiamond）
        20055 iID=39          友情点（客户端读 GetFriendHeartNum）
      10184/11330 的 SC 里虽然带了数字，但客户端**不会**用它改体力/钻石
      （PlayerData#205 只调 UpdateEnergyBuyInfo + ShowItemRewrad），
      所以 20006/20005 必须单独推 —— 这与「入了账没到账」是同一类教训。
    """
    box = (ctx.pop("energy_buy_push", None) if isinstance(ctx, dict) else None) or {}
    if not box or box.get("skip"):
        return []
    out = []
    if int(box.get("energy_gain") or 0):
        out.append((20006, proto2.enc_wrap(20006, {
            "iEnergy": int(gamedata.currency().get("energy", 0)),
            "iEnergyRecoverTime": gamedata.energy_recover_time(),
        }), "Push_SetEnergy(买体力 +%d -> %d)"
            % (int(box["energy_gain"]),
               int(gamedata.currency().get("energy", 0)))))
    if int(box.get("diamond_cost") or 0):
        out.append((20005, builders.push_diamond_abs(
            int(gamedata.currency().get("diamond", 0))),
            "Push_SetDiamond(买体力 -%d -> %d)"
            % (int(box["diamond_cost"]),
               int(gamedata.currency().get("diamond", 0)))))
    if "friend_left" in box:
        out.append((builders.SPECIAL_ITEM_OP,
                    builders.push_friend_heart(int(box["friend_left"])),
                    "Push_SetSpecialItem(友情点 -%d -> %d)"
                    % (int(box.get("friend_cost") or 0), int(box["friend_left"]))))
    return out


# ---------------------------------------------------------------- 分发表
HANDLERS = {
    10183: h_buy_energy,
    11329: h_friend_to_energy,
    11601: h_vip_buy_energy,
}


# ---------------------------------------------------------------- 自检
def _selftest():
    import tempfile

    import state

    fails = []

    def chk(cond, msg, extra=""):
        if cond:
            print("   ok   %s" % msg)
        else:
            fails.append(msg)
            print("   FAIL %s %s" % (msg, extra))

    tmp = tempfile.mkdtemp(prefix="wor_energy_")
    state.SAVE_PATH = os.path.join(tmp, "save.json")
    gamedata._D = None
    gamedata.load()

    def pack(op, **vals):
        return proto2.enc(op, vals)

    def run(op, cs):
        ctx = {"cs": cs}
        return HANDLERS[op](ctx) + (ctx,)

    print("① 配置真值")
    chk(cfg469.diamond_strength_table()[0] == (1, 60), "DiamondStrength 第1档 = 60",
        cfg469.diamond_strength_table()[:2])
    chk(cfg469.diamond_cost_for_buy(0) == 60, "已买0次 -> 下次60")
    chk(cfg469.diamond_cost_for_buy(19) == 80, "已买19次 -> 下次80")
    chk(cfg469.energy_daily_buy_limit() == 60, "每日上限 60")
    chk(cfg469.friend_point_to_energy() == (150, 30), "友情点 150 -> 30 体力")

    print("② 钻石买体力（用户报障的那一格）")
    gamedata.set_currency(diamond=3000, energy=10)
    gamedata.doc()["energy_buy"] = {"times": 0, "reset": 0}
    cap = gamedata.energy_cap()
    body, label, ctx = run(10183, pack(10183, iCostNum=60, uiBuyNum=1))
    chk(int(gamedata.currency()["diamond"]) == 3000 - 60, "钻石 3000 -> 2940",
        gamedata.currency()["diamond"])
    chk(int(gamedata.currency()["energy"]) == 210, "体力 10 -> 210（固定 +200）",
        gamedata.currency()["energy"])
    ps = pushes(10183, ctx)
    ops = {o for o, _b, _l in ps}
    chk(20006 in ops, "推送含 20006", ops)
    chk(20005 in ops, "推送含 20005", ops)
    print("      %s" % label)

    print("②-2 满体力购买仍固定增加 200")
    gamedata.doc()["energy_buy"] = {"times": 0, "reset": 0}
    gamedata.set_currency(diamond=3000, energy=cap)
    body, label, ctx = run(10183, pack(10183, iCostNum=60, uiBuyNum=1))
    chk(int(gamedata.currency()["energy"]) == cap + 200,
        "满体力 %d -> %d" % (cap, cap + 200), gamedata.currency()["energy"])
    chk(int(gamedata.doc().get("energy_pending") or 0) == 0,
        "购买体力不进入暂存池", gamedata.doc().get("energy_pending"))

    print("③ 第 20 次起价格 80")
    gamedata.doc()["energy_buy"] = {"times": 19, "reset": 0}
    gamedata.set_currency(diamond=1000, energy=0)
    body, label, ctx = run(10183, pack(10183, iCostNum=60, uiBuyNum=1))
    chk(int(gamedata.currency()["diamond"]) == 1000 - 80, "扣 80（不是客户端报的 60）",
        gamedata.currency()["diamond"])
    print("      %s" % label)

    print("④ 钻石不足：不扣不加")
    gamedata.doc()["energy_buy"] = {"times": 0, "reset": 0}
    gamedata.set_currency(diamond=10, energy=5)
    body, label, ctx = run(10183, pack(10183, iCostNum=60, uiBuyNum=1))
    chk(int(gamedata.currency()["diamond"]) == 10, "钻石仍 10")
    chk(int(gamedata.currency()["energy"]) == 5, "体力仍 5")
    chk(pushes(10183, ctx) == [], "无推送")
    print("      %s" % label)

    print("⑤ 每日上限：买满后拒绝")
    gamedata.doc()["energy_buy"] = {"times": 60, "reset": 0}
    gamedata.set_currency(diamond=99999, energy=0)
    body, label, ctx = run(10183, pack(10183, iCostNum=60, uiBuyNum=1))
    chk(int(gamedata.currency()["diamond"]) == 99999, "钻石未扣")
    print("      %s" % label)

    print("⑥ 跨天自动归零")
    gamedata.doc()["energy_buy"] = {"times": 5, "reset": 1}   # 重置时刻已过
    times, reset = gamedata.energy_buy_state()
    chk(times == 0, "次数归零", times)
    chk(reset > 0, "重置时刻被刷新", reset)

    print("⑦ 友情点兑换")
    gamedata.set_friend_heart(300)
    gamedata.set_currency(energy=0)
    body, label, ctx = run(11329, pack(11329, iTimes=1))
    chk(gamedata.friend_heart() == 150, "友情点 300 -> 150", gamedata.friend_heart())
    chk(int(gamedata.currency()["energy"]) == 30, "体力 0 -> 30",
        gamedata.currency()["energy"])
    ps = pushes(11329, ctx)
    ops = {o for o, _b, _l in ps}
    chk(20006 in ops, "推送含 20006", ops)
    chk(builders.SPECIAL_ITEM_OP in ops, "推送含 20055（友情点）", ops)
    print("      %s" % label)

    print("⑦-2 满体力兑换友情点显示并实得 30")
    gamedata.set_friend_heart(300)
    gamedata.set_currency(energy=cap)
    body, label, ctx = run(11329, pack(11329, iTimes=1))
    chk(int(gamedata.currency()["energy"]) == cap + 30,
        "满体力 %d -> %d" % (cap, cap + 30), gamedata.currency()["energy"])
    from sdp import parse_struct as _ps
    fs, _ = _ps(body)
    top = fs[0].value if len(fs) == 1 else fs
    got = {f.tag: f.value for f in top if f.typ == T_POS}
    chk(got.get(1) == cap + 30, "SC.iEnergyNum 返回兑换后的真实体力", got)

    print("⑧ 友情点不足：不扣不加")
    gamedata.set_friend_heart(100)
    gamedata.set_currency(energy=0)
    body, label, ctx = run(11329, pack(11329, iTimes=1))
    chk(gamedata.friend_heart() == 100, "友情点仍 100")
    chk(int(gamedata.currency()["energy"]) == 0, "体力仍 0")
    print("      %s" % label)

    print("⑨ 友情点回包是绝对值（不是本次消耗）")
    gamedata.set_friend_heart(600)
    body, label, ctx = run(11329, pack(11329, iTimes=2))
    chk(gamedata.friend_heart() == 300, "600 -> 300（2×150）", gamedata.friend_heart())
    fs, _ = _ps(body)
    top = fs[0].value if len(fs) == 1 else fs
    got = {f.tag: f.value for f in top if f.typ == T_POS}
    chk(got.get(0) == 300, "SC.iFriendPointNum = 300（余额）", got)
    chk(got.get(1) == int(gamedata.currency()["energy"]),
        "SC.iEnergyNum = 兑换后体力总量", (got.get(1), gamedata.currency()["energy"]))

    print("⑩ 11601 与 10183 共用次数")
    gamedata.doc()["energy_buy"] = {"times": 0, "reset": 0}
    gamedata.set_currency(diamond=1000, energy=0)
    body, label, ctx = run(11601, pack(11601, iBuyMultiNum=1))
    chk(int(gamedata.currency()["diamond"]) == 940, "扣 60", gamedata.currency()["diamond"])
    t2, _r = gamedata.energy_buy_state()
    chk(t2 == 1, "次数 +1（与 10183 同账）", t2)
    print("      %s" % label)

    print("⑩-2 超上限体力连续扣减，不在上限处停住")
    gamedata.doc()["energy_pending"] = 0
    gamedata.set_currency(energy=cap + 200)
    chk(gamedata.spend_currency(energy=50), "第一次扣 50")
    chk(gamedata.spend_currency(energy=50), "第二次扣 50")
    chk(gamedata.spend_currency(energy=50), "第三次扣 50")
    chk(int(gamedata.currency()["energy"]) == cap + 50,
        "连续扣减后为 %d" % (cap + 50), gamedata.currency()["energy"])

    print("⑪ 买体力上限不再恒 70（energy_cap 的 NameError 已修）")
    try:
        state.set("meta", {"uid": 1, "name": "T", "level": 20, "exp": 0})
        gamedata._D = None
        gamedata.load()
        chk(gamedata.energy_cap() > 70, "20 级上限 > 70（%d）" % gamedata.energy_cap())
    except Exception as e:  # noqa: BLE001
        chk(False, "energy_cap 升级测试异常", repr(e))

    print()
    if fails:
        print("FAILED %d 项：" % len(fails))
        for f in fails:
            print("   -", f)
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(_selftest())
