# -*- coding: utf-8 -*-
"""英雄形态协议层（阶段535）—— 31401 / 31403 / 31405 / 31407 / 31409 + 推送 20352。

=================================================================
【一句话】服务端从来没接过形态这整族，客户端点「激活」「穿戴」全落空
=================================================================
`_tools/dualsrv_spawn.game_reply` 末尾的通用兜底是「未知 op 按 id+1 回空 SC」：

    31401 GetList_CS      -> 31402 `70 80`（空 vec）
    31403 Dress_CS        -> 31404 `70 80`
    31405 Undress_CS      -> 31406 `70 80`
    31407 HiddenShape_CS  -> 31408 `70 80`
    31409 UnlockShape_CS  -> 31410 `70 80`

客户端 `HeroShapeData` 的每个 SC handler 都**把 SC 字节按结构解包**：

    main/20 `_HandlerMessage_HeroShape_GetList_SC`
        0010 msg.vAllShapeData -> ipairs -> _ApplyShapeInfo 逐条落地
        0041 m_HeroShapeState.unlocked = 收集到的集合
        0043 m_bShapeListReady = true
        0046 EventCenter:Broadcast(Charactor_DataChange)

⇒ 空 vec 时 `m_AllShapeData = {}` / `unlocked = {}`
  ⇒ `IsHeroShapeUnlocked(任何形态)` 恒 false
  ⇒ `IsHeroShapeCanActivate` 恒 false ⇒ 激活按钮点不动
  ⇒ `GetHeroShapeList` 的条目全判未解锁 ⇒ 穿戴也是灰的

**用户这次报的「能改变形态的角色不能改变」，根因就在这。**

=================================================================
【权威字段表（`_docs/proto_all.json` 与 `_docs/proto2.json` 双向核对）】
=================================================================
    31401 Cmd_HeroShape_GetList_CS       {}                        （空）
    31402 Cmd_HeroShape_GetList_SC       {vAllShapeData tag0 vec:8}  ★
    31403 Cmd_HeroShape_Dress_CS         {uiHeroUid tag0:8, uiHeroShapeId tag1:8}
    31404 Cmd_HeroShape_Dress_SC         {uiHeroUid tag0:8, uiHeroShapeId tag1:8}
    31405 Cmd_HeroShape_Undress_CS       {uiHeroUid tag0:8}
    31406 Cmd_HeroShape_Undress_SC       {uiHeroUid tag0:8}
    31407 Cmd_HeroShape_HiddenShape_CS   {uiHeroUid tag0:8, bHiddenFlag tag1:1}
    31408 Cmd_HeroShape_HiddenShape_SC   {uiHeroUid tag0:8, bHiddenFlag tag1:1}
    31409 Cmd_HeroShape_UnlockShape_CS   {uiHeroShapeId tag0:8}
    31410 Cmd_HeroShape_UnlockShape_SC   {uiHeroShapeId tag0:8}
    20352 Cmd_Push_RoleHeroShape_Update  {vShapeInfos tag0 vec:8, vDelShapeIds tag1 vec:8}

`vAllShapeData` 是 **vec:8（SdpType_UInt32）**，不是结构体 vec —— 这是
`sdplua/ProtoGameHeroShape` 逐条反汇编确证的（instr 0070~0079：
`SdpVector(8)` + SETLIST 4 值 = `{tag=0, brief=0, type=SdpVector, elem=8}`）。
所以 31402 的元素就是裸 shapeId，**不要**按 `CmdHeroShapeInfo` 那类结构去编。

同理 20352 的 `vShapeInfos` / `vDelShapeIds` 也是 `vec:8`。

=================================================================
【每个 SC 都要回显请求的关键字段 —— 与营地皮肤同一个坑】
=================================================================
`main/21 _HandlerMessage_HeroShape_Dress_SC`：
    0002 R3 = R1.uiHeroUid          （R1 = 解出来的 SC 或 nil）
    0003 TEST  R3 == nil -> 用 m_PendingDressHeroUid   ★ 回退
    0006 EQ    R2 == 0  -> 弹 STR_HeroShape_07 失败提示
    0018..     _DelayBroadcastHeroShapeHeroUpdate
    0023 m_PendingDressHeroUid / m_PendingDressShapeId 清空

⇒ **`rspCode` 非 0 ⇒ `R2 == 0` 成立 ⇒ 客户端弹「失败」提示**。
  所以成功时必须 `rspCode = 0`，失败时才用非 0（客户端据此弹提示）。
  这一点与营地皮肤不同（那边只看 iSkinId 有没有回显）。

`main/22 _HandlerMessage_HeroShape_Undress_SC` 同构，失败文案 STR_HeroShape_09。

`main/23 _HandlerMessage_HeroShape_HiddenShape_SC`：
    0000 R3 = R1.uiHeroUid
    0001 EQ   R2 == 0 -> 0003      ★ 失败直接跳过本地落地
    0003 TEST R3 == nil -> 跳过
    0005 _SetLocalPureMode(uid, R1.bHiddenFlag)
    0009 _DelayBroadcastHeroShapeHeroUpdate(uid)

`main/24 _HandlerMessage_HeroShape_UnlockShape_SC`：
    0002 R3 = R1.uiHeroShapeId
    0006 EQ   R2 == 0 -> 0008      ★ 失败跳过
    0012 _ApplyShapeInfo(shapeId) / _SetShapeUnlockedState(shapeId, true)
    0026 ShowShapeRewardFlow(GetShapeCfg(shapeId))   ← 弹「获得形态」界面
  ⇒ 解锁成功的 SC 必须带 **uiHeroShapeId**，否则 `GetShapeCfg(nil)` 取不到配置，
    获得界面会是空的。

=================================================================
【登录时谁触发 31401】
=================================================================
**客户端自己不发。** `HeroShapeData#main/10 EnsureHeroShapeListRequested` 是
「首次调用某查询函数时才懒发一次」，而它的唯一外部调用者是：
    · main/26 GetHeroShapeData(shapeId)      ← 面板打开时才调
    · main/58 IsHeroShapeItemCanActivate     ← 点道具时才调
    · main/35 GetHeroShapeList(baseId)       ← 角色主界面刷形态页签时调
全 chunk 扫描：**没有任何一个 chunk 除 HeroShapeData 自己之外引用
`EnsureHeroShapeListRequested`** ⇒ 进入角色界面时才会发 31401。

所以服务端不需要在 10102 里塞形态数据 —— 只要把 31401/31402 接好，
第一次点进角色→形态页签时就会拉到列表。**但 31401 只发一次**
（`m_bRequestedShapeList` 置 true 后不再发），所以 31402 必须一次给全，
不能分批；后续变化只能靠 20352 推送。

=================================================================
【10352 / 20352 推送时机】
=================================================================
  · 31409 解锁成功 -> 客户端自己已经落地（见 main/24），**不需要再推 20352**
  · GM 面板 / 活动发奖在服务端直接改档 -> **必须推 20352**，否则客户端
    内存里的 unlocked 集合还是旧的，要重登才看得到
  · 穿戴/脱/纯形态 -> 客户端 SC 回调已落地，**改档后推 20008** 就够了
    （20008 会把 uiHeroShapeId / bIsHiddenShape 一起带过去，
      养成界面、图鉴、队伍列表的 3D 模型读的就是这两个字段）

【开关】
  WOR_HEROSHAPE=0           关掉整个模块（对照实验）
  WOR_HEROSHAPE_STRICT=1    按官方开服/开时间闸过滤（默认放开，见 heroshape_cfg）

【自检】 python heroshape_handlers.py
"""
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
sys.stdout.reconfigure(encoding="utf-8")

import gamedata                       # noqa: E402
import heroshape_cfg as cfg           # noqa: E402
import heroshape_store as store       # noqa: E402
import proto2                         # noqa: E402
from sdp import (parse_struct, T_POS, T_SBEG, T_VEC,
                 w_header, w_pos, w_sbeg, w_send, w_varint)  # noqa: E402

OP_GET_LIST = 31401
SC_GET_LIST = 31402
OP_DRESS = 31403
SC_DRESS = 31404
OP_UNDRESS = 31405
SC_UNDRESS = 31406
OP_HIDDEN = 31407
SC_HIDDEN = 31408
OP_UNLOCK = 31409
SC_UNLOCK = 31410
PUSH_SHAPE_UPDATE = 20352

# 客户端 main/21 instr 0006 判 `rspCode == 0`：非 0 就弹 STR_HeroShape_07 失败提示
RSP_OK = 0


def _int(v, d=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return d


# ---------------------------------------------------------------- 解析工具
def _top(cs):
    """剥到业务负载字段列表（与 campskin_handlers._top 同语义）。"""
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
        if f.tag == tag and f.typ == T_POS:
            return f.value
    return default


# ---------------------------------------------------------------- 容器字节
def vec_bytes(tag, values):
    """vec<uint32> 的整字段原始字节（含头）。元素 = Pos(tag0)。

    与 `ProtoGameHeroShape` instr 0070~0079 的 `SdpVector(8)` 对齐：
    元素类型 8 = SdpType_UInt32，元素体是 `tag0 + varint`。
    """
    out = bytearray(w_header(tag, T_VEC))
    out += w_varint(len(values))
    for v in values:
        out += w_pos(0, int(v))
    return bytes(out)


def list_body(shape_ids):
    """31402 = `w_sbeg(0) + vAllShapeData + w_send(0)`。

    ★ 空表也要发：客户端 main/20 instr 0008~0012 是
      `TEST vAllShapeData ~= nil` —— 字段**整个缺失**时 R1.vAllShapeData
      是 nil，会跳过遍历直接走 0041（把 unlocked 设成空表）。
      两种都能跑，但显式发空 vec 更接近官方语义，且能让
      `m_bShapeListReady` 的判定路径与真机一致。
    """
    return w_sbeg(0) + vec_bytes(0, shape_ids or []) + w_send(0)


def echo_body(tag, value, is_bool=False):
    """SC = 请求字段回显：`70 <tag> <value> 80`（手写，不走 proto2.enc_wrap）。

    `proto2.enc_wrap` 按 SC 的 Definition 编，但这些 SC 的 Definition 与 CS
    同构（见模块头表），用 w_pos 更直接、也不会被 force0 之类的语义干扰。
    """
    if is_bool:
        return w_sbeg(0) + w_pos(tag, 1 if value else 0) + w_send(0)
    return w_sbeg(0) + w_pos(tag, _int(value)) + w_send(0)


# ---------------------------------------------------------------- 31401 列表
def h_get_list(ctx):
    """31401 -> 31402 `{vAllShapeData: vec<uint32>}`。

    给全量可列出的形态 id（**一次给全** —— 客户端只会问一次，见模块头）。
    按「已解锁」和「未解锁」分组没有意义：客户端用同一个数组，
    未解锁的靠 `m_HeroShapeState.unlocked` 区分，而那个集合是
    `_HandlerMessage_HeroShape_GetList_SC` 自己从 `vAllShapeData` 里
    对照 `m_AllShapeData` 收出来的（main/20 instr 0023~0038）。

    ★ 但这里必须同时把「服务端认为已解锁」的形态一起发出去 ——
      否则 `_ApplyShapeInfo` 建不出条目，`IsHeroShapeUnlocked` 无从判断。
      所以列表 = 全部可列出形态 ∩ (配置有效) ，解锁状态由 20352 之外的
      另一条路保证：`_HandlerMessage_HeroShape_GetList_SC` 会把**所有**
      `vAllShapeData` 里的条目都当作「已解锁」收进 `unlocked` 集合
      （instr 0033~0038 `_SetShapeUnlockedState(R8, true)` 是无条件调的）。
      ⇒ **服务端只能下发「玩家已解锁」的形态 id**，不能把没解锁的一起发，
        否则客户端会把它们全标成已解锁、激活按钮再也不出现。
    """
    ids = store.unlocked_ids()
    return (list_body(ids),
            "HeroShape_GetList_SC(%d 已解锁 / 全部 %d)"
            % (len(ids), len(cfg.catalog())))


# ---------------------------------------------------------------- 31403 穿
def h_dress(ctx):
    """31403 -> 31404 `{uiHeroUid, uiHeroShapeId}` 回显 + 推 20008。"""
    top = _top(ctx.get("cs") or b"")
    uid = _int(_field(top, 0, 0))
    sid = _int(_field(top, 1, 0))
    ok, why, old = store.dress(uid, sid)
    if not ok:
        # 失败：回**带 uiHeroUid 的 SC，rspCode 用非 0**
        # 客户端 main/21 instr 0006 `EQ R2 == 0` 为假 -> 弹 STR_HeroShape_07。
        ctx["__rspcode__"] = 1
        return (echo_body(0, uid), "HeroShape_Dress_SC(拒绝 uid=%d sid=%d: %s)"
                % (uid, sid, why))
    _push_hero_data(ctx, uid)
    return (echo_body(0, uid) if not sid else
            w_sbeg(0) + w_pos(0, uid) + w_pos(1, sid) + w_send(0),
            "HeroShape_Dress_SC(uid=%d 穿 %d, 顶掉 %d)" % (uid, sid, old))


# ---------------------------------------------------------------- 31405 脱
def h_undress(ctx):
    """31405 -> 31406 `{uiHeroUid}` 回显 + 推 20008。"""
    top = _top(ctx.get("cs") or b"")
    uid = _int(_field(top, 0, 0))
    ok, why, old = store.undress(uid)
    if not ok:
        ctx["__rspcode__"] = 1
        return (echo_body(0, uid),
                "HeroShape_Undress_SC(拒绝 uid=%d: %s)" % (uid, why))
    _push_hero_data(ctx, uid)
    return (echo_body(0, uid), "HeroShape_Undress_SC(uid=%d 脱 %d)" % (uid, old))


# ---------------------------------------------------------------- 31407 纯形态
def h_hidden(ctx):
    """31407 -> 31408 `{uiHeroUid, bHiddenFlag}` 回显 + 推 20008。"""
    top = _top(ctx.get("cs") or b"")
    uid = _int(_field(top, 0, 0))
    flag = bool(_int(_field(top, 1, 0)))
    ok, why = store.set_pure_mode(uid, flag)
    if not ok:
        ctx["__rspcode__"] = 1
        return (w_sbeg(0) + w_pos(0, uid) + w_pos(1, 0) + w_send(0),
                "HeroShape_HiddenShape_SC(拒绝 uid=%d: %s)" % (uid, why))
    _push_hero_data(ctx, uid)
    return (w_sbeg(0) + w_pos(0, uid) + w_pos(1, 1 if flag else 0) + w_send(0),
            "HeroShape_HiddenShape_SC(uid=%d pure=%s)" % (uid, flag))


# ---------------------------------------------------------------- 31409 解锁
def h_unlock(ctx):
    """31409 -> 31410 `{uiHeroShapeId}` 回显。

    校验顺序照客户端 `Panel_HeroShape#main/34 OnBtnActiveShapeClicked`：
      ① 形态已解锁 -> 直接 return（客户端就不会发包，这里兜一层）
      ② 形态配置存在
      ③ 消耗 m_UnlockItem 一件（Item 表 70000~70023，类型 69）
    """
    top = _top(ctx.get("cs") or b"")
    sid = _int(_field(top, 0, 0))
    row = cfg.shape_row(sid)
    if not row:
        ctx["__rspcode__"] = 1
        return (echo_body(0, sid),
                "HeroShape_UnlockShape_SC(拒绝 shape=%d: 配置不存在)" % sid)
    if store.is_unlocked(sid):
        return (echo_body(0, sid),
                "HeroShape_UnlockShape_SC(shape=%d 已解锁)" % sid)
    item = cfg.unlock_item(sid)
    if item > 0:
        have = gamedata.item_count(item)
        # ★ [阶段535] 私服口径：**道具不够时由服务端补一件**（而不是拒绝）。
        #   理由与 `func_unlock` 把 26 个默认锁的功能全开、`unlock_all` 把英雄
        #   全给同源 —— 本私服的定位是「全内容可玩」。这 24 个形态激活道具
        #   （70000~70023）在官方口径里来自活动/礼包/商店，私服没有那些活动，
        #   玩家永远凑不齐 ⇒ 激活按钮永远灰 ⇒ 与用户报的「不能改变」无法区分。
        #   补发而不是「无条件放行」的好处：**仍然走完整的消耗链路**
        #   （先 add_item(+1) 再 add_item(-1)），背包里不会凭空多出道具，
        #   而 `quest_taps` 之类的打点也能看到真实的入包/出包。
        #   要复现官方「必须自己有道具」的口径就设 WOR_HEROSHAPE_STRICT=1。
        if have < 1:
            if cfg.strict():
                ctx["__rspcode__"] = 1
                return (echo_body(0, sid),
                        "HeroShape_UnlockShape_SC(拒绝 shape=%d: 缺道具 %d 有 %d)"
                        % (sid, item, have))
            gamedata.add_item(item, 1)
            ctx.setdefault("shape_item_granted", []).append(item)
        gamedata.add_item(item, -1)
        ctx.setdefault("shape_item_spent", []).append(item)
    added, _ = store.grant([sid])
    if added:
        # ★ 不推 20352：客户端 main/24 的 SC 回调已经 `_ApplyShapeInfo` +
        #   `_SetShapeUnlockedState(sid, true)` + `ShowShapeRewardFlow` 了。
        #   多推一条会让 `_MarkShapeAsNew` 再走一遍，红点重复。
        ctx.setdefault("shape_unlocked", []).extend(added)
    return (echo_body(0, sid),
            "HeroShape_UnlockShape_SC(shape=%d 消耗 %d)" % (sid, item))


HANDLERS = {
    OP_GET_LIST: h_get_list,
    OP_DRESS: h_dress,
    OP_UNDRESS: h_undress,
    OP_HIDDEN: h_hidden,
    OP_UNLOCK: h_unlock,
}


# ---------------------------------------------------------------- 推送
def _push_hero_data(ctx, hero_uid):
    """把该英雄的 20008 排进 ctx（由 handlers.post_push 统一发）。

    `CmdHeroData.uiHeroShapeId`(tag21) / `bIsHiddenShape`(tag22) 是
    养成界面 / 图鉴 / 队伍列表的模型数据源（阶段514 已确证：
    战斗内另读 `CmdHeroFight` 的 tag18/tag19）。
    """
    # ★★ [阶段535 修复] 必须走项目已有的 `hero_handlers.pushes` 约定 ★★
    #   它读的是 `ctx["hero_push"]` 这个 **dict**（`box.get("heroIds")`），
    #   由 `hero_growth.push_bodies(ids)` 生成带全字段的 20008。
    #   之前这里塞成 list（把 row 直接 append）⇒ `hero_handlers.pushes`
    #   抛 `'list' object has no attribute 'get'` ⇒ **整个 post_push 中断**，
    #   20008 一条都发不出去，客户端永远看到旧形态。
    #   这个 bug 之前所有自检都没抓到，因为它们直接调 heroshape_handlers
    #   自己，没走 `handlers.post_push` 这条真实链路。
    if not store.hero_entry(hero_uid):
        return
    box = ctx.setdefault("hero_push", {})
    if not isinstance(box, dict):
        box = {}
        ctx["hero_push"] = box
    ids = box.setdefault("heroIds", [])
    if _int(hero_uid) not in ids:
        ids.append(_int(hero_uid))


def push_shape_update(shape_ids=None, del_ids=None):
    """20352 `Cmd_Push_RoleHeroShape_Update` 载荷（服务端直接改档时用）。

    ★ 返回 **三元组** `(op, body, label)` —— 与 `handlers.post_push` 的契约一致。
      `_tools/dualsrv_spawn.py` 里那两处循环是
          `for _pop, _pbody, _plab in _HANDLERS.post_push(...)`
      给二元组会抛 `not enough values to unpack (expected 3, got 2)`，
      被外层 try 吞掉后**整批推送静默丢失**（日志只留一行「推送失败」）。
      这个坑本项目已经踩过一次（阶段535 首次真机联调实测），
      而 `gm_service.Channel.push_all` 吃的是二元组 —— 两处契约不同，别混。
    """
    infos = [s for s in (shape_ids or []) if _int(s) > 0]
    dels = [s for s in (del_ids or []) if _int(s) > 0]
    if not infos and not dels:
        return None
    body = w_sbeg(0) + vec_bytes(0, infos) + vec_bytes(1, dels) + w_send(0)
    return (PUSH_SHAPE_UPDATE, body,
            "Push_RoleHeroShape_Update(+%d/-%d)" % (len(infos), len(dels)))


def pushes(ctx):
    """post_push 钩子：把 store 队列里的 20352 转成载荷。取走即清。

    ★ 返回三元组列表，见 `push_shape_update` 的注释。
    """
    out = []
    for infos, dels in store.drain_pending():
        p = push_shape_update(infos, dels)
        if p:
            out.append(p)
    box = ctx.pop("shape_push", None) if isinstance(ctx, dict) else None
    out.extend(box or [])
    return out


def role_init_fields():
    """形态在 10102 首包里**没有**专属字段（客户端懒加载），返回空。"""
    return {}


# ---------------------------------------------------------------- 自检
if __name__ == "__main__":
    import tempfile

    fails = []

    def ck(name, cond, detail=""):
        print(("PASS  " if cond else "FAIL  ") + name
              + ("" if cond else "  %s" % (detail,)))
        if not cond:
            fails.append(name)

    tmp = os.path.join(tempfile.mkdtemp(prefix="wor_hsh_"), "s.json")
    os.environ["WOR_SAVE_PATH"] = tmp
    import state
    state.SAVE_PATH = tmp
    state.load(tmp)
    gamedata.load()
    cfg._CACHE.clear()

    print("=== 形态协议层自检（隔离档 %s）===" % tmp)

    # 造一个 2085 英雄实例
    heroes = [h for h in gamedata.heroes() if _int(h.get("iBaseId")) == 2085]
    if not heroes:
        gamedata.add_hero(2085, 1)
        heroes = [h for h in gamedata.heroes() if _int(h.get("iBaseId")) == 2085]
    uid = _int(heroes[0].get("iHeroId")) if heroes else 0
    print("   heroUid=%d" % uid)
    ck("有 2085 英雄实例", uid > 0, uid)

    print()
    print("① 31401 列表（未解锁时应为空 vec）")
    body, label = h_get_list({})
    print("   %s  bytes=%s" % (label, body.hex(" ")))
    ck("是完整 SC（70..80）",
       body.startswith(bytes([0x70, 0x80 - 0x00])[:1]) or body[:1] == b"\x70",
       body[:4].hex(" "))
    ck("空表时 vec 计数为 0",
       body == w_sbeg(0) + vec_bytes(0, []) + w_send(0), body.hex(" "))

    print()
    print("② 31409 解锁（严格口径：缺道具应拒绝）")
    os.environ["WOR_HEROSHAPE_STRICT"] = "1"
    cfg._CACHE.clear()
    c = {"cs": w_sbeg(0) + w_pos(0, 20851) + w_send(0)}
    b2, l2 = h_unlock(c)
    print("   %s rspcode=%s" % (l2, c.get("__rspcode__", 0)))
    ck("严格口径下缺道具被拒",
       c.get("__rspcode__") not in (0, None), c.get("__rspcode__"))
    ck("SC 仍回显 shapeId",
       b2 == w_sbeg(0) + w_pos(0, 20851) + w_send(0), b2.hex(" "))
    os.environ.pop("WOR_HEROSHAPE_STRICT", None)
    cfg._CACHE.clear()

    print()
    print("③ 31409 解锁（默认口径：缺道具时服务端补一件，仍走完整消耗链）")
    # 先把道具清零，验证「不严格时也能激活、且背包不凭空多出道具」
    cur = gamedata.item_count(70000)
    if cur:
        gamedata.add_item(70000, -cur)
    ck("道具已清零", gamedata.item_count(70000) == 0, gamedata.item_count(70000))
    c0 = {"cs": w_sbeg(0) + w_pos(0, 20851) + w_send(0)}
    b0, l0 = h_unlock(c0)
    print("   %s  rspcode=%s" % (l0, c0.get("__rspcode__", 0)))
    ck("默认口径下缺道具也能激活", not c0.get("__rspcode__"),
       c0.get("__rspcode__"))
    ck("背包没凭空多出道具（+1 再 -1）", gamedata.item_count(70000) == 0,
       gamedata.item_count(70000))
    ck("存档已解锁", store.is_unlocked(20851), store.unlocked_ids())
    # 复位，供后面「有道具」的用例
    store.revoke([20851])
    gamedata.add_item(70000, 5)
    before = gamedata.item_count(70000)
    c = {"cs": w_sbeg(0) + w_pos(0, 20851) + w_send(0)}
    b3, l3 = h_unlock(c)
    after = gamedata.item_count(70000)
    print("   %s  道具 %d -> %d" % (l3, before, after))
    ck("解锁成功（rspCode=0）", not c.get("__rspcode__"), c.get("__rspcode__"))
    ck("道具扣 1", before - after == 1, (before, after))
    ck("存档已解锁", store.is_unlocked(20851), store.unlocked_ids())
    ck("SC 回显 uiHeroShapeId",
       b3 == w_sbeg(0) + w_pos(0, 20851) + w_send(0), b3.hex(" "))

    print()
    print("④ 重复解锁不重复扣")
    before = gamedata.item_count(70000)
    c = {"cs": w_sbeg(0) + w_pos(0, 20851) + w_send(0)}
    h_unlock(c)
    ck("已解锁时不再扣道具",
       gamedata.item_count(70000) == before,
       (before, gamedata.item_count(70000)))

    print()
    print("⑤ 31401 现在应带 20851")
    body, label = h_get_list({})
    print("   %s  %s" % (label, body.hex(" ")))
    ck("列表含 20851",
       body == w_sbeg(0) + vec_bytes(0, [20851]) + w_send(0), body.hex(" "))

    print()
    print("⑥ 31403 穿戴")
    store.grant([20852])
    c = {"cs": w_sbeg(0) + w_pos(0, uid) + w_pos(1, 20852) + w_send(0)}
    b6, l6 = h_dress(c)
    print("   %s" % l6)
    ck("穿戴成功", not c.get("__rspcode__"), c.get("__rspcode__"))
    ck("SC 回显 uid+shapeId",
       b6 == w_sbeg(0) + w_pos(0, uid) + w_pos(1, 20852) + w_send(0),
       b6.hex(" "))
    ck("存档 dress 生效", store.dressed_shape(uid) == 20852,
       store.dressed_shape(uid))

    print()
    print("⑦ 31403 跨英雄被拒（rspCode 非 0）")
    c = {"cs": w_sbeg(0) + w_pos(0, uid) + w_pos(1, 21801) + w_send(0)}
    b7, l7 = h_dress(c)
    print("   %s rspcode=%s" % (l7, c.get("__rspcode__")))
    ck("跨英雄被拒", c.get("__rspcode__") not in (0, None), c.get("__rspcode__"))

    print()
    print("⑧ 31407 纯形态")
    c = {"cs": w_sbeg(0) + w_pos(0, uid) + w_pos(1, 1) + w_send(0)}
    b8, l8 = h_hidden(c)
    print("   %s" % l8)
    ck("纯形态开启成功", not c.get("__rspcode__"), c.get("__rspcode__"))
    ck("SC 回显 uid+flag=1",
       b8 == w_sbeg(0) + w_pos(0, uid) + w_pos(1, 1) + w_send(0), b8.hex(" "))
    ck("store.pure_mode 为真", store.pure_mode(uid) is True, store.pure_mode(uid))

    print()
    print("⑨ 31405 脱")
    c = {"cs": w_sbeg(0) + w_pos(0, uid) + w_send(0)}
    b9, l9 = h_undress(c)
    print("   %s" % l9)
    ck("脱成功", not c.get("__rspcode__"), c.get("__rspcode__"))
    ck("SC 回显 uid", b9 == w_sbeg(0) + w_pos(0, uid) + w_send(0), b9.hex(" "))
    ck("存档已脱", store.dressed_shape(uid) == 0, store.dressed_shape(uid))

    print()
    print("⑩ 20352 推送")
    p = push_shape_update([20851, 20852], [])
    print("   20352 = %s" % p[1].hex(" "))
    ck("推送 op 正确", p[0] == 20352, p[0])
    ck("vShapeInfos 两元素",
       p[1] == w_sbeg(0) + vec_bytes(0, [20851, 20852]) + vec_bytes(1, []) + w_send(0),
       p[1].hex(" "))
    store.queue_push([20851])
    q = pushes({})
    ck("pushes 取走队列", len(q) == 1 and q[0][0] == 20352, q)

    print()
    print("⑪ 20008 联动")
    store.grant([20852])
    store.dress(uid, 20852)
    ctx2 = {}
    _push_hero_data(ctx2, uid)
    # ★ 走真实 post_push：这是之前漏掉的一环（模块自检直接调自己，
    #   没验 hero_handlers.pushes 的 dict 契约，导致线上 20008 一条没发）
    import handlers as _hdl
    pushes = _hdl.post_push(ctx2, OP_DRESS)
    got8 = [p for p in pushes if p[0] == 20008]
    ck("真实 post_push 产出 20008", bool(got8), [p[0] for p in pushes])
    if got8:
        from sdp import parse_struct, T_SBEG, T_VEC
        fs, _ = parse_struct(got8[0][1])
        top = fs[0].value if len(fs) == 1 and fs[0].typ == T_SBEG else fs
        tags = {}
        for f in top:
            if f.typ == T_VEC:
                v = f.value
                items = v[1] if isinstance(v, tuple) else v
                for it in items or []:
                    if getattr(it, "typ", None) == T_SBEG:
                        for g in (it.value or []):
                            if hasattr(g, "tag"):
                                v2 = g.value
                                if isinstance(v2, dict):
                                    v2 = v2.get("value")
                                tags[g.tag] = v2
        ck("20008 行带 tag21 uiHeroShapeId", 21 in tags, sorted(tags))
        ck("tag21 值 == 20852", _int(tags.get(21)) == 20852, tags.get(21))
        print("   20008 长度 %d" % len(got8[0][1]))

    print()
    if fails:
        print("!! %d 项失败: %s" % (len(fails), fails))
        sys.exit(1)
    print("ALL PASS")
