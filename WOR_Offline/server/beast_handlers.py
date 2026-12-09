# -*- coding: utf-8 -*-
"""万神殿（DeityBeast）协议层 —— 22051/22052/22053/22054/22055/22056 + 首包 tag86。

=================================================================
【一句话】升级整族服务端从来没接过，全落到「未知 op 按 id+1 回空 SC」兜底
=================================================================
`_tools/dualsrv_spawn.game_reply` 末尾的通用兜底：

    22051 Beast_AttrLevelUp_CS     -> 22052 `70 80`（空对象）
    22053 Beast_TakeEventReward_CS -> 22054 `70 80`
    22055 Beast_EventOnceReward_CS -> 22056 `70 80`

客户端 `GameData/PlayerData` 的 22052 handler（`main/39` 反汇编）：

    0000 R2 = self.m_AllBeastInfo
    0001 TEST R2            ← nil 则走「新建」分支
    ...
    0016..0032 构造 { bTakeEventReward=1, vAttrList=[{iAttrId,iLevel}], ... }
    0032 R5 = self.m_AllBeastInfo
    0033 R6 = R1[K1='iBeastId']          ← ★ 从 SC 里取。空 SC 时这里是 nil
    0034 R5[R6] = R2                     ← ★ `t[nil] = x` 在 Lua 5.3 直接抛
                                             "table index is nil"

⇒ 空 SC 那一条**在 write 那行就抛了**，被上层 pcall 吞掉 ⇒ 本地不落地、
  UI 不刷新 ⇒ 玩家看到的就是「点升级没反应」。

**第二层坑（这才是"重登也没用"的原因）**：10102 里根本没发 tag86
`mAllBeastInfo`（`role_init_v2.build_payload` 对未给值的容器走 continue），
于是 `self.m_AllBeastInfo = nil` ⇒ `GetBeastAttrLevel`（main/243）有 nil 保护、
恒定返回 0 ⇒ 面板永远显示「等级.0」，且 22052 那条都会走"新建"分支。

**第三层坑（本次新发现）**：客户端 `main/246 RefreshBeastStatusAtZero` 决定
`bTakeEventReward` 的规则是「总等级 >= m_Level[1]（20） 则 = 0」——
即 **0 = 还没领、可以领**，1 = 已领/不可领。`main/254 IsDeityBeastGetReward`
就是读这个字段，缺数据时**默认返回 true**。所以首包里必须**显式写 0**，
否则「大奖」红点永远不亮。

=================================================================
【权威字段表（`_docs/proto_all.json` 与 `_docs/proto2.json` 双向核对）】
=================================================================
    22051 Cmd_Beast_AttrLevelUp_CS      {iBeastId t0:8, iAttrId t1:8, iAttrLevel t2:8}
    22052 Cmd_Beast_AttrLevelUp_SC      {iBeastId t0:8, iAttrId t1:8, iAttrLvl t2:8}
                                        ★ CS 叫 iAttrLevel、SC 叫 iAttrLvl ——
                                          少一个字母就是「回包解出 nil」
    22053 Cmd_Beast_TakeEventReward_CS  {iBeastId t0:8}
    22054 Cmd_Beast_TakeEventReward_SC  {iBeastId t0:8,
                                         stResult t1:T:BeastEventEffectResult}
    22055 Cmd_Beast_EventOnceReward_CS  {iBeastId t0:8, iEventId t1:8}
    22056 Cmd_Beast_EventOnceReward_SC  {iBeastId t0:8, vReward t1:vec:CmdIDNum,
                                         iEventId t2:8}

    BeastEventEffectResult  {iEventId t0:8, vReward t1:vec:CmdIDNum}
    CmdBeastAttr            {iAttrId t0:8, iLevel t1:8}
    CmdBeastInfo            {vAttrList t0:vec:CmdBeastAttr,
                             bTakeEventReward t1:1,
                             vAcquiredOnceEventReward t2:vec:8}
    CmdAllBeastInfo         {mBeastInfo t0:map:8,CmdBeastInfo}
    10102 Cmd_Role_Init_SC  tag86 = mAllBeastInfo (T:CmdAllBeastInfo)

=================================================================
【升级语义】
=================================================================
客户端 `Panel_DeityBeastAttribute#main/37`（升级按钮）：
    0010 R2 = self.m_AttributeLevel
    0011 ADD R2 = R2 + 1                 ← iAttrLevel 是**目标等级**，不是增量
    0012 iAttrLevel = R2
⇒ 服务端按「升到 iAttrLevel」处理；`iAttrLevel <= 当前` 视为已达成（幂等，不扣）。

`Form_DeityBeastUpGradNew#main/12`（RefreshTransformBtn）决定能不能点：
    0000 CData_BeastAttrLevelUp:GetValue_ByBeastAttributeId(attrId) → 数组
    0005 table.getn(数组)  → 上限
    0009 if not (上限 <= 当前) then 继续，否则置灰
    → 拿 `[当前+1].m_Consume` 逐项比 `GetItemNumById`，缺任何一项则 m_canLevelUp=0
⇒ 「升不动」的两种情况客户端**自己就拦掉了**（等级满 / 材料不足），
  所以服务端只要把等级和消耗对齐配置，两个按钮就会正确亮/灰。

=================================================================
【三个 op 的语义（从客户端消费点反推，已逐条对齐）】
=================================================================
  · 22053（每日合并领取，canGetEventReward）：
      `PlayerData#main/259 CanGetEventReward(beastId)` =
          `GetBeastLevel(beastId) >= m_Level[1](20)` 且 `not IsDeityBeastGetReward(beastId)`
      ⇒ 是「总等级到第一档（20）之后**每天**可以领一次」的合并奖励。
      ★ 为什么是"每天"而不是"一次性"：`bTakeEventReward` 的唯一自动写点是
        `main/246 RefreshBeastStatusAtZero`，唯一调用点是 `main/201`
        （ServerCrossZero）instr 0082 ⇒ 每次跨天都刷回"可领"。
      ⇒ 本实现**不动** `taken`（逐条领奖记录），只记「今天的日期」。

  · 22055（逐条领取）：
      `PlayerData#main/257 CanGetEventOnceReward` 遍历 `m_EventID`，
      `eventId 对应档位 <= GetBeastLevel` 且 `IsGetEventOnceReward` 为假才允许。
      `Form_DeityBeastEvent#main/11` 点击前会再校一次等级，不够就弹
      `STR_BeastShowNow_13`（"等级不足"）——**不发包**。
      ⇒ 逐条奖励是**永久一次**（`vAcquiredOnceEventReward` 不参与跨天重置）。

=================================================================
【推送】
  · 剥材料：delta 登记进 `ctx["beast_push"]`，由 `pushes()` 转成
    `builders.reward_pushes`（20007/20004/20005/… 全族唯一真源）
  · 等级变化：回包本身就是数据源（客户端 main/39 收到即落地并广播
    `DeityBeast_UpGrade`），**不需要**额外推送 op ——
    没有 `Cmd_Push_Beast*` 这种消息（全库 grep 零命中）。

【开关】
  WOR_BEAST=0            整族回落旧兜底（对照实验、排障用）

【自检】 python beast_handlers.py
"""
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
sys.stdout.reconfigure(encoding="utf-8")

import beast_cfg  # noqa: E402
import beast_store  # noqa: E402
import gamedata  # noqa: E402
import proto2  # noqa: E402
from sdp import (T_MAP, T_POS, T_SBEG, T_SEND, T_VEC,  # noqa: E402
                 parse_struct, w_header, w_pos, w_sbeg, w_send, w_varint)

OP_LEVEL_UP = 22051
SC_LEVEL_UP = 22052
OP_TAKE_EVENT = 22053
SC_TAKE_EVENT = 22054
OP_ONCE_REWARD = 22055
SC_ONCE_REWARD = 22056

ROLE_INIT_TAG = 86          # Cmd_Role_Init_SC.mAllBeastInfo

# 货币型 itemId（与 gamedata.CURRENCY_ITEM 同源：1=金币 3=体力 4=钻石）。
#   `_note_cost` 把货币单独分键，出包时再折回 itemId 交给 reward_pushes。
CUR_ITEM_COIN = 1
CUR_ITEM_DIAMOND = 4


def enabled():
    return beast_cfg.enabled()


# ---------------------------------------------------------------- 解析
def _int(v, d=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return d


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


def _field(fields, tag, default=0):
    for f in fields:
        if f.tag == tag and f.typ in (T_POS,):
            return int(f.value)
    return default


# ---------------------------------------------------------------- 首包 tag86
def beast_info_bytes(beast_id=None, state=None):
    """`mAllBeastInfo` 的**整字段字节**（含 map 头），给 10102 用。

    手写而不是走 proto2：`map:8,CmdBeastInfo` 的元素类型在 proto2.json 里
    tc=None，`_enc_fields` 会把 dict 当 map 编码、元素按值猜类型 ——
    对「struct 元素」猜不出来（会退化成空 SBeg/SEnd）。这里直接按
    客户端 `sdplua/ProtoGameStructs#main` instr 11137~11192 的形态写死：

        mBeastInfo = SdpMap(8, CmdBeastInfo)
        map  = MAP头 + count + [ Pos(0,beastId) + SBeg(0) + 字段 + SEnd(0) ]*
        CmdBeastInfo:
            tag0 vAttrList  = VEC头 + count + [ SBeg(0)+{Pos(0,iAttrId),Pos(1,iLevel)}+SEnd(0) ]*
            tag1 bTakeEventReward = Pos 0/1        ★ 0 也必须写（见模块头第三层坑）
            tag2 vAcquiredOnceEventReward = VEC头 + count + [ Pos(0,eventId) ]*
    """
    if state is None:
        state = beast_store.snapshot(beast_id)
    bid = _int(state.get("beastId")) or beast_cfg.default_beast_id()
    lv = state.get("levels") or {}
    taken = state.get("taken") or []
    big = bool(state.get("big"))

    attrs = bytearray(w_header(0, T_VEC))
    rows = [(aid, _int(lv.get(aid))) for aid in beast_cfg.attr_ids(bid)]
    attrs += w_varint(len(rows))
    for aid, level in rows:
        attrs += w_sbeg(0) + w_pos(0, aid) + w_pos(1, level) + w_send(0)

    taken_vec = bytearray(w_header(2, T_VEC))
    taken_vec += w_varint(len(taken))
    for e in taken:
        taken_vec += w_pos(0, _int(e))

    # bTakeEventReward 的 0/1 语义 —— 客户端两条规则**必须同时满足**：
    #
    #   ① `PlayerData#main/246 RefreshBeastStatusAtZero`：
    #         total >= m_Level[1]  ->  bTakeEventReward = 0
    #         total <  m_Level[1]  ->  bTakeEventReward = 1
    #      （LE 判 (20 <= total) 为真则 pc++ 跳过 JMP、落到 "= 0" 那一行）
    #   ② `main/259 CanGetEventReward`：
    #         (total >= m_Level[1]) and not IsDeityBeastGetReward()
    #      而 `main/254 IsDeityBeastGetReward` 直接返回 bTakeEventReward，
    #      **缺字段时默认 true** ⇒ 不发这个字段 = 永远领不了。
    #   ③ `main/41`（22054 handler）领完后把 bTakeEventReward 置 1。
    #
    #   ⇒ 0 = 可领（达标且未领）；1 = 不可领（未达标 或 已领）。
    #     所以「未达标」也要发 1，与客户端 RefreshBeastStatusAtZero 的自刷结果
    #     一致 —— 否则服务端发 0、客户端刷 1，重登一次又变回 0，红点闪。
    levels_cfg = beast_cfg.event_levels(bid)
    need_lv = levels_cfg[0] if levels_cfg else 0
    total_now = sum(_int(v) for v in lv.values()) if isinstance(lv, dict) else 0
    unclaimable = bool(big) or total_now < need_lv
    body = bytes(attrs) + w_pos(1, 1 if unclaimable else 0) + bytes(taken_vec)

    # ★★ [阶段535 修复：登录卡 64%] 外层必须是 **SBeg 结构**，不是 Map 头 ★★
    #   `Cmd_Role_Init_SC.mAllBeastInfo(tag86)` 的客户端定义是
    #       `T:CmdAllBeastInfo`  ->  SBeg(0) 包一个 struct
    #       CmdAllBeastInfo = { tag0 mBeastInfo : SdpMap(8, CmdBeastInfo) }
    #   而这里原来直接把整字段编成 MAP 头（`6f 56`）下发。
    #   客户端 `sdp.unpack` 期望结构却读到 Map ⇒ 解包返回 nil ⇒
    #       PlayerData.lua:337: attempt to index a nil value (local 'msg')
    #   ⇒ 整个 Role_Init 中断，停在「正在为您构建泰亚魔幻大陆 64%」只发心跳。
    #   实测（2026-11-07 客户端 Flog）：14:17 之前能进；并行任务注入
    #   beast 首包之后 14:28 起每次都报这条错。
    #
    #   正确形态：
    #       tag86 = SBeg 头 + [ tag0 = MAP头 + count + (key + SBeg(elem) + SEnd) ] + SEnd
    #   注意 `role_init_v2.build_payload` 对 bytes 值走 **raw** 分支原样写出，
    #   所以这里必须自带完整的三层边界（字段头 / 内层 map / map 元素）。
    inner = bytearray(w_header(0, T_MAP))     # CmdAllBeastInfo.mBeastInfo = tag0
    inner += w_varint(1)
    inner += w_pos(0, bid) + w_sbeg(0) + body + w_send(0)
    out = bytearray(w_header(ROLE_INIT_TAG, T_SBEG))
    out += bytes(inner)
    out += w_send(0)
    return bytes(out)


def role_init_fields():
    """给 `_tools/dualsrv_spawn.py` 的 10102 构造用（raw 字节段）。"""
    if not enabled():
        return {}
    try:
        if not beast_cfg.base(beast_cfg.default_beast_id()):
            return {}
        beast_store.seed_levels()
        return {"mAllBeastInfo": beast_info_bytes()}
    except Exception as e:  # noqa: BLE001
        print("[beast] 首包注入失败（已隔离，字段留空）: %r" % (e,))
        return {}


# ---------------------------------------------------------------- 回包
def _sc_level(beast_id, attr_id, level, rspcode=0):
    return proto2.enc_wrap(SC_LEVEL_UP, {
        "iBeastId": int(beast_id),
        "iAttrId": int(attr_id),
        "iAttrLvl": int(level),
    })


def _sc_take_event(beast_id, event_id, rewards):
    return proto2.enc_wrap(SC_TAKE_EVENT, {
        "iBeastId": int(beast_id),
        "stResult": {
            "iEventId": int(event_id),
            "vReward": [{"iID": int(i), "iNum": int(n)} for i, n in (rewards or [])],
        },
    })


def _sc_once_reward(beast_id, event_id, rewards):
    return proto2.enc_wrap(SC_ONCE_REWARD, {
        "iBeastId": int(beast_id),
        "vReward": [{"iID": int(i), "iNum": int(n)} for i, n in (rewards or [])],
        "iEventId": int(event_id),
    })


# ---------------------------------------------------------------- 结算辅助
def _snapshot():
    return (dict(gamedata.items() or {}), dict(gamedata.currency() or {}))


def _note_cost(ctx, before):
    """材料/货币 delta 登记进 ctx["beast_push"]（消费方 beast_handlers.pushes）。"""
    if not isinstance(ctx, dict) or not before:
        return
    old_items, old_cur = before
    deltas = []
    now_items = gamedata.items() or {}
    for k, v in now_items.items():
        d = _int(v) - _int(old_items.get(k, 0))
        if d:
            deltas.append((_int(k), d))
    for k, old in old_items.items():
        if str(k) not in now_items and _int(old):
            deltas.append((_int(k), -_int(old)))
    now_cur = gamedata.currency() or {}
    coin = _int(now_cur.get("coin")) - _int(old_cur.get("coin"))
    dia = _int(now_cur.get("diamond")) - _int(old_cur.get("diamond"))
    if deltas or coin or dia:
        box = ctx.setdefault("beast_push", {})
        if deltas:
            box.setdefault("items", []).extend(deltas)
        if coin:
            box["coin"] = _int(box.get("coin")) + coin
        if dia:
            box["diamond"] = _int(box.get("diamond")) + dia


def _grant(rewards):
    """发奖励（正数）。返回实际发放的 [(itemId, num)]。"""
    out = []
    for iid, num in (rewards or []):
        iid, num = _int(iid), _int(num)
        if iid <= 0 or num <= 0:
            continue
        gamedata.add_item(iid, num)
        out.append((iid, num))
    return out


def _charge(cost):
    """扣材料。全够才扣（先查后扣），返回 (ok, 缺什么)。"""
    cost = [(int(i), int(n)) for i, n in (cost or []) if int(i) > 0 and int(n) > 0]
    if not cost:
        return True, []
    lack = []
    for iid, num in cost:
        if gamedata.item_count(iid) < num:
            lack.append((iid, num, gamedata.item_count(iid)))
    if lack:
        return False, lack
    for iid, num in cost:
        gamedata.spend_item(iid, num)
    return True, []


# ---------------------------------------------------------------- 22051
def h_level_up(ctx):
    """22051 -> 22052。`iAttrLevel` 是**目标等级**。"""
    top = _top(ctx.get("cs") or b"")
    bid = _int(_field(top, 0, 0)) or beast_cfg.default_beast_id()
    aid = _int(_field(top, 1, 0))
    target = _int(_field(top, 2, 0))

    if not enabled():
        return (_sc_level(bid, aid, beast_store.level_of(aid, bid)),
                "Beast_AttrLevelUp_SC(模块已关)")

    base = beast_cfg.base(bid)
    if not base:
        return (_sc_level(bid, aid, 0), "Beast_AttrLevelUp_SC(beast %d 不存在)" % bid)
    if aid not in base["attrIds"]:
        return (_sc_level(bid, aid, 0),
                "Beast_AttrLevelUp_SC(attr %d 不属于 beast %d)" % (aid, bid))

    cur = beast_store.level_of(aid, bid)
    mx = beast_cfg.max_level(aid)
    # 目标等级钳位：客户端发的是 m_AttributeLevel+1，正常就是 cur+1；
    #   跨级只在 GM/自检里出现，这里一并支持（逐级扣费）。
    want = max(cur, min(target, mx))
    if want <= cur:
        return (_sc_level(bid, aid, cur),
                "Beast_AttrLevelUp_SC(%d.%d 已是 %d，无需升级)" % (bid, aid, cur))

    before = _snapshot()
    done = 0
    for lv in range(cur + 1, want + 1):
        cost = beast_cfg.consume_for(aid, lv)
        if cost is None:                    # 表里没有这一级 = 到顶
            break
        ok, lack = _charge(cost)
        if not ok:
            # 材料不足：**已升上去的级别保留**（原子到"这一级"为止），
            #   回包里给真实等级，客户端显示的就是"升到哪算哪"。
            _note_cost(ctx, before)
            now = beast_store.level_of(aid, bid)
            miss = ",".join("%d×%d(有%d)" % (i, n, h) for i, n, h in lack)
            return (_sc_level(bid, aid, now),
                    "Beast_AttrLevelUp_SC(%d.%d %d->%d 材料不足：%s)"
                    % (bid, aid, cur, now, miss))
        beast_store.set_level(aid, lv, bid)
        done += 1

    _note_cost(ctx, before)
    now = beast_store.level_of(aid, bid)
    return (_sc_level(bid, aid, now),
            "Beast_AttrLevelUp_SC(%d.%d %d->%d 升%d级 总%d/%d)"
            % (bid, aid, cur, now, done,
               beast_store.total_level(bid), beast_cfg.max_total_level(bid)))


# ---------------------------------------------------------------- 22053
def h_take_event_reward(ctx):
    """22053 -> 22054。**每日**领取「已解锁事件的合并奖励」。

    ★ 语义定案（反汇编两条线交叉确证）：
      · `main/259 CanGetEventReward` = `总等级 >= m_Level[1](20)` 且
        `not IsDeityBeastGetReward()`；后者直接读 `bTakeEventReward`。
      · `bTakeEventReward` 的唯一自动写点是 `main/246 RefreshBeastStatusAtZero`，
        唯一调用点是 `main/201`（ServerCrossZero）instr 0082
        ⇒ **每天跨天都会刷回"可领"** ⇒ 这是**每日一次**，不是一次性。
      · 与之相对，`vAcquiredOnceEventReward`（main/258）是**数组、不参与跨天重置**
        ⇒ 22055 的逐条奖励才是永久的。

    ⇒ 两条领奖路径**互不吞并**：
       22053 = 每天把"当前已解锁档位"的奖励合并发一次（不动 taken）
       22055 = 每个档位永久领一次（写 taken）
      这样两个状态字段各自有意义，也不会出现「领了大奖就把 16 档全吃掉」。
    """
    top = _top(ctx.get("cs") or b"")
    bid = _int(_field(top, 0, 0)) or beast_cfg.default_beast_id()
    if not enabled():
        return (_sc_take_event(bid, 0, []), "Beast_TakeEventReward_SC(模块已关)")

    if not beast_cfg.base(bid):
        return (_sc_take_event(bid, 0, []),
                "Beast_TakeEventReward_SC(beast %d 不存在)" % bid)

    total = beast_store.total_level(bid)
    levels = beast_cfg.event_levels(bid)
    need = levels[0] if levels else 0
    if total < need:
        return (_sc_take_event(bid, 0, []),
                "Beast_TakeEventReward_SC(总等级 %d 未达 %d，不可领)" % (total, need))
    if beast_store.big_taken(bid):
        return (_sc_take_event(bid, 0, []),
                "Beast_TakeEventReward_SC(今天已领过，明日重置)")

    unlocked = beast_cfg.unlocked_event_ids(bid, total)
    merged = []
    for e in unlocked:
        merged.extend(beast_cfg.event_reward(e))

    before = _snapshot()
    granted = _grant(merged)
    _note_cost(ctx, before)
    beast_store.mark_big_taken(bid)

    # 回包里的 iEventId 填「最后一档已解锁事件」——客户端只用它做展示标题，
    #   vReward 才是实际发放内容。
    head = unlocked[-1] if unlocked else 0
    return (_sc_take_event(bid, head, granted),
            "Beast_TakeEventReward_SC(总%d级 合并%d档 奖励%d项 今日已领)"
            % (total, len(unlocked), len(granted)))


# ---------------------------------------------------------------- 22055
def h_event_once_reward(ctx):
    """22055 -> 22056。逐条领取某个已达到等级的事件奖励。"""
    top = _top(ctx.get("cs") or b"")
    bid = _int(_field(top, 0, 0)) or beast_cfg.default_beast_id()
    eid = _int(_field(top, 1, 0))
    if not enabled():
        return (_sc_once_reward(bid, eid, []), "Beast_EventOnceReward_SC(模块已关)")

    if not beast_cfg.base(bid):
        return (_sc_once_reward(bid, eid, []),
                "Beast_EventOnceReward_SC(beast %d 不存在)" % bid)
    if eid <= 0:
        return (_sc_once_reward(bid, eid, []),
                "Beast_EventOnceReward_SC(缺 iEventId)")

    total = beast_store.total_level(bid)
    unlocked = beast_cfg.unlocked_event_ids(bid, total)
    if eid not in unlocked:
        return (_sc_once_reward(bid, eid, []),
                "Beast_EventOnceReward_SC(%d 未解锁：总等级 %d)" % (eid, total))
    if eid in set(beast_store.taken_events(bid)):
        return (_sc_once_reward(bid, eid, []),
                "Beast_EventOnceReward_SC(%d 已领过)" % eid)

    rewards = beast_cfg.event_reward(eid)
    before = _snapshot()
    granted = _grant(rewards)
    _note_cost(ctx, before)
    beast_store.mark_taken([eid], bid)
    return (_sc_once_reward(bid, eid, granted),
            "Beast_EventOnceReward_SC(%d 领 %d 项)" % (eid, len(granted)))


# ---------------------------------------------------------------- 推送
def pushes(op=None, ctx=None):
    """把 ctx["beast_push"] 转成推送载荷。由 handlers.post_push 调用。

    ★ 必须 ctx.pop 清账（ctx 是整条连接复用的同一个 dict，阶段487 的硬纪律）。

    ★★ coin / diamond 必须折算回 itemId 再交给 reward_pushes ★★
      `_note_cost` 把货币增量分成 `coin` / `diamond` 两个键（因为
      `gamedata.currency()` 与 `items()` 是两本账），而
      `builders.reward_pushes` 的入参是 **(itemId, 增量)** 对，
      通道由 `item_channel(itemId)` 决定：1→coin(20004) / 4→diamond(20005)。
      ⇒ 不折算就会「奖励入账了、界面数字不动」—— 阶段496 踩过的同一类。
      `_CUR_ITEM` 与 `gamedata.CURRENCY_ITEM` 同源（1/3/4），这里只用到
      coin 与 diamond 两个（本模块的奖励里不含体力）。
    """
    box = (ctx.pop("beast_push", None) if isinstance(ctx, dict) else None) or {}
    pairs = list(box.get("items") or [])
    if box.get("coin"):
        pairs.append((CUR_ITEM_COIN, _int(box["coin"])))
    if box.get("diamond"):
        pairs.append((CUR_ITEM_DIAMOND, _int(box["diamond"])))
    out = []
    if pairs:
        try:
            import builders
            out.extend(builders.reward_pushes(pairs))
        except Exception as e:  # noqa: BLE001
            print("[beast] 材料/货币推送构造失败（已隔离）: %r" % (e,))
    return out


HANDLERS = {
    OP_LEVEL_UP: h_level_up,
    OP_TAKE_EVENT: h_take_event_reward,
    OP_ONCE_REWARD: h_event_once_reward,
}


# ---------------------------------------------------------------- 自检
def _selfcheck():
    import tempfile

    fails = []

    def ck(name, cond, detail=""):
        print(("PASS  " if cond else "FAIL  ") + name
              + ("" if cond else "  %s" % (detail,)))
        if not cond:
            fails.append(name)

    tmp = os.path.join(tempfile.mkdtemp(prefix="wor_beast_h_"), "s.json")
    os.environ["WOR_SAVE_PATH"] = tmp
    import state
    state.SAVE_PATH = tmp
    state.load(tmp)
    gamedata.load()
    os.environ.pop("WOR_SAVE_PATH", None)
    beast_store.reset()

    def cs(op, values):
        return proto2.enc(op, values)

    def tags(body):
        fs, _ = parse_struct(body)
        top = fs[0].value if (len(fs) == 1 and fs[0].typ == T_SBEG) else fs
        return [(f.tag, f.typ) for f in top]

    print("=== beast_handlers 自检（隔离档 %s）===" % tmp)
    print("① 首包 tag86 形状")
    beast_store.seed_levels()
    raw = beast_info_bytes()
    print("   %dB  %s" % (len(raw), raw[:20].hex(" ")))
    # ★ [修复登录卡 64%] 外层是 SBeg(0x7F)，不是旧的 MAP(0x6F)。
    #   客户端 Cmd_Role_Init_SC.mAllBeastInfo 定义是 T:CmdAllBeastInfo（结构），
    #   里面 tag0 mBeastInfo 才是 Map。旧的 0x6F 形态会让 sdp.unpack 返回 nil。
    ck("首字节 = SBEG|tag>14 (0x7F)", raw[0] == 0x7F, hex(raw[0]))
    ck("tag86 varint = 0x56", raw[1] == 0x56, hex(raw[1]))
    from sdp import parse_one
    f, _i = parse_one(raw, 0)
    ck("可被本机解析器解出 tag86/SBEG", f.tag == 86 and f.typ == T_SBEG,
       (f.tag, f.typ))
    ck("结构里只有 tag0（mBeastInfo）",
       len(f.value) == 1 and f.value[0].tag == 0 and f.value[0].typ == T_MAP,
       [(x.tag, x.typ) for x in (f.value or [])])
    cnt, items = f.value[0].value     # tag0 的 MAP 值 = (count, [k,v,...])
    ck("map 1 项（beastId=1）", cnt == 1 and items[0].value == 1, (cnt, items[0].value))
    inner = items[1].value            # CmdBeastInfo 的字段列表
    itags = {x.tag: x for x in inner}
    print("   CmdBeastInfo tags=%s" % (sorted(itags),))
    ck("三个字段 0/1/2 都在", set(itags) == {0, 1, 2}, sorted(itags))
    ck("vAttrList 4 条", itags[0].value[0] == 4, itags[0].value[0])
    # 播种后总等级 = 4 < 20 ⇒ 客户端 RefreshBeastStatusAtZero 的规则是
    #   "未达标 -> bTakeEventReward = 1（不可领）"，所以这里必须是 1 而不是 0。
    ck("bTakeEventReward 显式写出且未达标=1",
       itags[1].typ == T_POS and itags[1].value == 1,
       (itags[1].typ, itags[1].value))

    print("② 22051 升一级")
    gamedata.add_item(11001, 10)
    ctx = {"cs": cs(22051, {"iBeastId": 1, "iAttrId": 101, "iAttrLevel": 2})}
    body, label = h_level_up(ctx)
    print("   ", label)
    ck("等级 = 2", beast_store.level_of(101) == 2, beast_store.level_of(101))
    ck("回了 beast_push（扣材料）", ctx.get("beast_push") is not None,
       ctx.get("beast_push"))
    fs, _ = parse_struct(body)
    top = fs[0].value
    got = {f.tag: f.value for f in top}
    print("   SC tags=%s" % (got,))
    ck("SC iAttrLvl = 2", got.get(2) == 2, got)
    ck("SC iBeastId = 1 / iAttrId = 101",
       got.get(0) == 1 and got.get(1) == 101, got)

    print("③ 幂等：再发同一个目标等级不重复扣")
    n_before = gamedata.item_count(11001)
    ctx = {"cs": cs(22051, {"iBeastId": 1, "iAttrId": 101, "iAttrLevel": 2})}
    body, label = h_level_up(ctx)
    print("   ", label)
    ck("等级仍 2", beast_store.level_of(101) == 2)
    ck("材料未扣", gamedata.item_count(11001) == n_before,
       (n_before, gamedata.item_count(11001)))
    ck("没有 beast_push", ctx.get("beast_push") is None, ctx.get("beast_push"))

    print("④ 材料不足：不升级、不扣款、回真实等级")
    beast_store.reset()
    beast_store.seed_levels()
    # 11001 已在上面的档里有；清空它
    gamedata.spend_item(11001, gamedata.item_count(11001))
    ctx = {"cs": cs(22051, {"iBeastId": 1, "iAttrId": 101, "iAttrLevel": 2})}
    body, label = h_level_up(ctx)
    print("   ", label)
    ck("拒绝且等级仍 1", beast_store.level_of(101) == 1, beast_store.level_of(101))
    ck("label 含「材料不足」", "材料不足" in label, label)

    print("⑤ 跨级升级（目标 25）")
    for iid in (11001, 11002):
        gamedata.add_item(iid, 5000)
    ctx = {"cs": cs(22051, {"iBeastId": 1, "iAttrId": 101, "iAttrLevel": 25})}
    body, label = h_level_up(ctx)
    print("   ", label)
    ck("等级 = 25", beast_store.level_of(101) == 25, beast_store.level_of(101))

    print("⑥ 上限钳位（目标 999 -> 80）")
    for iid in (11001, 11002, 11003):
        gamedata.add_item(iid, 200000)
    ctx = {"cs": cs(22051, {"iBeastId": 1, "iAttrId": 101, "iAttrLevel": 999})}
    body, label = h_level_up(ctx)
    print("   ", label)
    ck("等级 = 80（钳位）", beast_store.level_of(101) == 80, beast_store.level_of(101))
    ctx = {"cs": cs(22051, {"iBeastId": 1, "iAttrId": 101, "iAttrLevel": 999})}
    body, label = h_level_up(ctx)
    ck("已满级再升被拒", "已是 80" in label, label)

    print("⑦ 未达档位时不能领大奖（22053）")
    beast_store.reset()
    beast_store.seed_levels()          # 总 4 级
    ctx = {"cs": cs(22053, {"iBeastId": 1})}
    body, label = h_take_event_reward(ctx)
    print("   ", label)
    ck("未达 20 拒绝", "不可领" in label, label)
    ck("big 仍 false", beast_store.big_taken() is False)

    print("⑧ 达标后领每日大奖")
    beast_store.set_levels({101: 5, 102: 5, 103: 5, 104: 5})     # 总 20
    ctx = {"cs": cs(22053, {"iBeastId": 1})}
    body, label = h_take_event_reward(ctx)
    print("   ", label)
    ck("领到 1 档合并奖励", "合并1档" in label, label)
    ck("big = true（今天已领）", beast_store.big_taken() is True)
    ck("★ 大奖**不**写 taken（逐条奖励仍可领）",
       beast_store.taken_events() == [], beast_store.taken_events())
    ctx = {"cs": cs(22053, {"iBeastId": 1})}
    body, label = h_take_event_reward(ctx)
    print("   ", label)
    ck("当天重复领被拒", "今天已领过" in label, label)
    # 跨天重置：把日期串改成昨天
    with beast_store._lock:
        beast_store._block()["big_day"] = "2000-01-01"
    ck("跨天后恢复可领", beast_store.big_taken() is False)
    ctx = {"cs": cs(22053, {"iBeastId": 1})}
    body, label = h_take_event_reward(ctx)
    print("   ", label)
    ck("跨天后能再领", "今日已领" in label, label)

    print("⑨ 逐条领取（22055）")
    beast_store.set_levels({101: 15, 102: 15, 103: 15, 104: 15})  # 总 60 → 3 档
    unlocked = beast_store.snapshot()["unlockedEvents"]
    print("   unlocked=%s taken=%s" % (unlocked, beast_store.taken_events()))
    pend = [e for e in unlocked if e not in beast_store.taken_events()]
    ck("还有未领事件", bool(pend), (unlocked, beast_store.taken_events()))
    eid = pend[0]
    ctx = {"cs": cs(22055, {"iBeastId": 1, "iEventId": eid})}
    body, label = h_event_once_reward(ctx)
    print("   ", label)
    ck("领取成功", eid in beast_store.taken_events(), beast_store.taken_events())
    fs, _ = parse_struct(body)
    got = {f.tag: f for f in fs[0].value}
    ck("SC 带 iEventId(tag2)", got.get(2) is not None and got[2].value == eid, got)
    ck("SC 带 vReward(tag1)", got.get(1) is not None and got[1].typ == T_VEC, got)
    ctx = {"cs": cs(22055, {"iBeastId": 1, "iEventId": eid})}
    body, label = h_event_once_reward(ctx)
    print("   ", label)
    ck("重复领被拒", "已领过" in label, label)

    print("⑩ 未解锁事件不许领")
    ctx = {"cs": cs(22055, {"iBeastId": 1, "iEventId": 1013})}
    body, label = h_event_once_reward(ctx)
    print("   ", label)
    ck("拒绝", "未解锁" in label, label)

    print("⑪ pushes 取走即清")
    ctx = {"beast_push": {"items": [(11001, -2)]}}
    out = pushes(OP_LEVEL_UP, ctx)
    print("   %s" % ([o[0] for o in out],))
    ck("有推送载荷", len(out) > 0, out)
    ck("ctx 已清", "beast_push" not in ctx, ctx)
    ck("再取为空", pushes(OP_LEVEL_UP, ctx) == [])

    print("⑫ 未知 attr 拒绝")
    ctx = {"cs": cs(22051, {"iBeastId": 1, "iAttrId": 999, "iAttrLevel": 2})}
    body, label = h_level_up(ctx)
    print("   ", label)
    ck("拒绝", "不属于" in label, label)

    print("\n%s（%d 项失败）" % ("ALL PASS" if not fails else "FAIL %s" % fails, len(fails)))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(_selfcheck())
