# -*- coding: utf-8 -*-
"""英雄皮肤的协议层（阶段513）。

=================================================================
【一句话】服务端从来没接过 22301/22303/22305 三个 op —— 这是「皮肤功能重大 bug」的全因
=================================================================
`dualsrv_spawn.game_reply` 末尾有通用兜底：「未知 op 一律按 id+1 回空 SC」。
于是皮肤那三个 op 一直是这个待遇：

    22301 Cmd_Skin_GetList_CS           → 22302 `70 80`（空 map）
    22303 Cmd_Skin_Operate_CS           → 22304 `70 80`
    22305 Cmd_Skin_ClaimeStoryReward_CS → 22306 `70 80`

客户端收下空包，行为完全正常（不报错、不崩），所以这条链**坏得很安静**：

  · 22302 空 map ⇒ `m_CharactorSkinData = {}` ⇒ 一个皮肤都不算拥有
    ⇒ `GetSkinCanShow` 的「已拥有」分支永远不成立 ⇒ 面板里全是灰的
  · 22303 空 SC ⇒ 客户端仍然发得出去（它不等应答），但服务端什么都没记
    ⇒ 重登后 `iSkinId` 回到 0 ⇒「换了皮肤，下次进来又变回去了」
  · 22305 空 SC ⇒ 故事奖励永远领不了（红点不灭）

=================================================================
【四个 op 的权威字段表（`sdplua/ProtoGameSkin` 反汇编，不是猜的）】
=================================================================
  22301 Cmd_Skin_GetList_CS            {}                                    空结构
  22302 Cmd_Skin_GetList_SC            { mAllSkinData: map<int, CmdSkinData> }
  22303 Cmd_Skin_Operate_CS            { iOperateType, iHeroId, iSkinId }
  22304 Cmd_Skin_Operate_SC            {}                                    空结构
  22305 Cmd_Skin_ClaimeStoryReward_CS  { uiSkinId }
  22306 Cmd_Skin_ClaimeStoryReward_SC  { uiSkinId }

  `CmdSkinData { vHeroIdList(tc=None), bStoryRewardClaimed(bool) }`
  —— `vHeroIdList` 在客户端**没有任何读取点**（全库 grep 只在
  `sdplua/ProtoGameStructs` 的结构表里出现，`_HandlerMessage_Skin_GetList`
  与 `GetHeroSkinData` 都不碰它）。所以这一列**不写也对**；为了不写坏客户端
  解包（tc=None 时编码器会按值推类型），本模块**只写 `bStoryRewardClaimed`**。

  `iOperateType`：`SkinOperateType_None=0 / _Dress=1 / _UnDress=2`
  （`sdplua/ProtoGameSkin` 常量表 K18~K23：`{None=0, Dress=1, UnDress=2}`）

=================================================================
【为什么 22303 之后必须推 20008】
=================================================================
`Panel_HeroSkin:DressSkinClick`（proto#18）成功后调
`mtHeroData:SetHeroSkin(false, iHeroId, m_DressSkinId)`，而
`HeroDataEx_Skin:SetHeroSkin`（proto#11）只干一件事——发 22303 包：

    0000 GETTABUP MTTDProto.Cmd_Skin_Operate_CS ; 构造
    0011 SETTABLE iOperateType = Dress|UnDress
    0012 SETTABLE iHeroId
    0013 SETTABLE iSkinId
    0014~0018 mtNetworkManager:SendMessage(msg)
    0019 RETURN

**它不改任何本地字段，也不注册应答回调**（`_HandlerMessage_Skin_Operate`
这个函数在全库不存在 —— 客户端压根没接 22304）。`DressSkinSuccess`
（proto#17）虽有实现（写 `m_DressSkinId` + `RefreshPanel`），但**没有调用点**。

⇒ 客户端换肤后的唯一刷新来源就是 **20008 `Cmd_Push_SetHeroData` 的 tag18
  `iSkinId`**：`_HandlerMessage_Push_SetHeroData` 是整对象替换
  `m_CharactorDatas[iHeroId]` 并 `Broadcast(Charactor_DataChange)`
  （`GameData/HeroData` proto#78 instr 0042/0165/0172），主界面 3D 模型与
  皮肤面板都监听它。
⇒ 不推 20008 的表现就是**点了穿衣，看着一点变化都没有**。

=================================================================
【为什么按钮不出现 —— 根因不在本模块，但必须一起修】
=================================================================
`Form_CharactorMain`（proto#49 / #103）显示 `m_OpenSkin` 按钮的条件是
`mtHeroData:_CheckHeroSkinState(baseId, sublimLevel, true)`，它第一句是
`mtFunctionData:GetUnlocking(MTTD.Function_HeroSkin=103, FunctionType.Base)`
（`HeroDataEx_Skin` proto#17 反汇编 instr 0001~0012）。

而 `FunctionData:_CheckUnlock` 的第一步是
`_CheckTimelineWithCondition(funcId)`，它读 `m_TimelineData[funcId]`，
**只有进了活动 34（ActivityType_FuncEntranceControl）的
`mTimeSwitchFunctionControl` 才有值**，否则返回 nil ⇒ 判未解锁 ⇒ 按钮不出现。

`func_unlock.S500_SUBSYSTEM_IDS` 里**从来没有 103**（连 `locked_ids()` 也不含它，
因为 `CData_Func.m_FuncId=103` 的 `m_LockState=0`）。
⇒ 修法是把 103 / 151 / 202 三个「皮肤类」入口也塞进活动 34。
   代码在 `func_unlock.SKIN_FUNC_IDS`，本模块不碰它。

=================================================================
【一个开关】
=================================================================
  WOR_SKIN_UNLOCK=1（默认）  把 103/151/202 加进功能解锁集合
  WOR_SKIN_UNLOCK=0          不加（用于对照实验）
  WOR_SKIN_STORY_REWARD=0    关掉「领故事奖励」的 op（默认开）

自检：python skin_handlers.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import builders
import gamedata
import proto2
import skin_cfg
import skin_store

from sdp import T_POS, T_VEC, parse_struct  # noqa: E402

# ---------------------------------------------------------------- op 常量
OP_GET_LIST = 22301
SC_GET_LIST = 22302
OP_OPERATE = 22303
SC_OPERATE = 22304
OP_CLAIM = 22305
SC_CLAIM = 22306

PUSH_SKIN_ADD = 20207         # Cmd_Push_Skin_Add   { iSkinId }
PUSH_SKIN_DELETE = 20188      # Cmd_Push_Skin_Delete{ iSkinId }
PUSH_HERO_DATA = 20008        # Cmd_Push_SetHeroData{ vCmdHeroData }

# SkinOperateType_*（sdplua/ProtoGameSkin 常量表 K19/K21/K23）
OPT_NONE, OPT_DRESS, OPT_UNDRESS = 0, 1, 2


def _int(v, d=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return d


def _top(cs):
    """把请求体剥到业务负载字段列表（与 handlers._top 同语义）。"""
    if not cs:
        return []
    try:
        fs, _ = parse_struct(cs)
    except Exception:  # noqa: BLE001
        return []
    if len(fs) == 1 and fs[0].typ == 0x07:      # T_SBEG
        return fs[0].value
    return fs


def _int_field(fields, tag, default=0):
    for f in fields:
        if f.tag == tag and f.typ == T_POS:
            return f.value
    return default


def _skin_data():
    """`mAllSkinData` 的 map 内容：{skinId: CmdSkinData}。

    ★ 只写 `bStoryRewardClaimed`（0/1），**不写 vHeroIdList**：
      vHeroIdList 的 tc 是 None（客户端没导出元素类型），写它等于让编码器
      猜；而客户端也从不读它（全库无读取点）。见模块头。
    """
    story = skin_store.story_claimed()
    out = {}
    for sid in skin_store.owned_ids():
        if not skin_cfg.is_grantable(sid):
            continue
        # 值 0 也**显式写出来**：虽然客户端这里只做真值判断（nil 与 0 等价，
        # `_RefreshSkinItemData` instr 0064~0066 是 TEST+NOT），但项目里
        # 「SC 里缺字段 = nil」已经坑过一次（阶段489 的 iSublimLevel），
        # 与其逐个确认读法，不如一律用 force0 写实。
        out[sid] = {"bStoryRewardClaimed": proto2.force0(1 if sid in story else 0)}
    return out


# ---------------------------------------------------------------- 22301
def h_get_list(ctx):
    """22301 皮肤列表。→ 22302 { mAllSkinData }

    ★ 「拥有」= map 里有这个 key（客户端 `GetHeroSkinData` = `map[skinId]`）。
      所以这里必须把**全部 owned** 发出去，一条都不能漏。
    """
    data = _skin_data()
    return (proto2.enc_wrap(SC_GET_LIST, {"mAllSkinData": data}),
            "Skin_GetList_SC(%d 个已拥有)" % len(data))


# ---------------------------------------------------------------- 22303
def _push_hero(hid):
    """20008 单英雄全字段（`hero_growth.hero_row` 保证 tag18 iSkinId 有值）。"""
    import hero_growth
    h = gamedata.hero(hid)
    if not h:
        return []
    row = hero_growth.hero_row(h)
    return [(PUSH_HERO_DATA, builders.push_hero_data([row]),
             "Push_SetHeroData(换肤 hero=%d skin=%s)"
             % (hid, row.get("iSkinId")))]


def h_operate(ctx):
    """22303 穿 / 脱皮肤。→ 22304 空结构 + 20008

    `iOperateType`: 1=Dress, 2=UnDress, 0=None（客户端传 0 的可能是探测）。
    `iHeroId` 是**英雄实例 id**（不是 baseId）—— 客户端传的是
    `m_CurHeroId`（`m_SelectHeroData.iHeroId`），见 `_OpenSkinPanel` instr 0017。
    """
    top = _top(ctx.get("cs") or b"")
    opt = _int_field(top, 0, OPT_NONE)
    hid = _int_field(top, 1, 0)
    sid = _int_field(top, 2, 0)

    if opt == OPT_UNDRESS:
        ok, why, cur = skin_store.undress(hid)
        label = "Skin_Operate_SC(脱 skin=%d)" % cur
    elif opt == OPT_DRESS:
        ok, why = skin_store.dress(hid, sid)
        label = "Skin_Operate_SC(穿 hero=%d skin=%d)" % (hid, sid)
    else:
        # 0 = None：客户端只在构造默认结构时出现，不做事但仍要应答
        ok, why = True, "iOperateType=None"
        label = "Skin_Operate_SC(None, 忽略)"

    if not ok:
        # ★ 失败也回**成功**的 SC，只在 label 里留证据。
        #   理由：客户端**没有**接 22304（`_HandlerMessage_Skin_Operate` 不存在），
        #   回非 0 rspcode 只会让 NetworkManager 打一条错误日志、界面毫无变化，
        #   玩家的观感仍然是「点了没反应」。而真正让玩家看出「这次没成」的，
        #   是**不推 20008** —— 皮肤面板保持原样。
        return (proto2.enc_wrap(SC_OPERATE, {}),
                "Skin_Operate_SC(拒绝: %s)" % why)

    ctx.setdefault("skin_push", []).extend(_push_hero(hid))
    return (proto2.enc_wrap(SC_OPERATE, {}), label)


# ---------------------------------------------------------------- 22305
def h_claim_story(ctx):
    """22305 领皮肤故事奖励。→ 22306 { uiSkinId }

    奖励本身：`CData_CommonConfig.iCheckSkinStoryReward` 配的是
    `道具id,数量` 的串（客户端 `_RefreshSkinStory` 读它显示）。本实现按配置
    真值发道具（走 `builders.reward_pushes` 的通道分派），领完不重复发。
    """
    top = _top(ctx.get("cs") or b"")
    sid = _int_field(top, 0, 0)
    ok, why = skin_store.claim_story(sid)
    if not ok:
        return (proto2.enc_wrap(SC_CLAIM, {"uiSkinId": sid}),
                "Skin_ClaimeStoryReward_SC(拒绝: %s)" % why)
    pairs = _story_reward(sid)
    if pairs:
        ctx.setdefault("skin_push", []).extend(
            builders.reward_pushes(pairs))
    return (proto2.enc_wrap(SC_CLAIM, {"uiSkinId": sid}),
            "Skin_ClaimeStoryReward_SC(skin=%d 奖 %d 项)" % (sid, len(pairs)))


def _story_reward(skin_id):
    """皮肤故事的奖励道具：[(itemId, num)]。读配置，读不到给空。

    `CData_CommonConfig` 的 `iCheckSkinStoryReward` 形如 `"1,100"`（金币100）。
    取值走 cfg469；拿不到就返回 []（宁可少发也不乱发）。
    """
    out = []
    try:
        import cfg469
        cfg = getattr(cfg469, "common_config", None)
        raw = ""
        if callable(cfg):
            raw = str(cfg("iCheckSkinStoryReward") or "")
        if not raw:
            return []
        for seg in raw.replace(";", "|").split("|"):
            seg = seg.strip()
            if not seg:
                continue
            parts = [p.strip() for p in seg.split(",") if p.strip()]
            iid = _int(parts[0], 0) if parts else 0
            num = _int(parts[1], 1) if len(parts) > 1 else 1
            if iid > 0 and num > 0:
                out.append((iid, num))
    except Exception:  # noqa: BLE001
        return []
    return out


# ---------------------------------------------------------------- 分发
OPS = {
    OP_GET_LIST: h_get_list,
    OP_OPERATE: h_operate,
    OP_CLAIM: h_claim_story,
}


def dispatch(op, seq=0, cs=b"", ctx=None):
    """handlers.HANDLERS 的统一入口形状：(body 或 None, label)。

    **绝不外抛**：任何异常都吞成 (None, label)，让调用方回落通用应答 ——
    否则一条坏包会把整条连接打断（dualsrv 的 dispatch 外层有 try，但
    handler 内部抛错会丢掉「已经改了一半」的状态，宁可早退）。
    """
    fn = OPS.get(int(op or 0))
    if fn is None:
        return None, ""
    c = ctx if isinstance(ctx, dict) else {}
    c["op"] = int(op)
    c["seq"] = int(seq or 0)
    c["cs"] = cs or b""
    try:
        return fn(c)
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        return None, "skin_handlers异常(%s): %s" % (op, e)


def pushes(ctx):
    """把 ctx["skin_push"] 取走，供 handlers.post_push 转发。

    ★ 必须 pop（阶段487 教训：ctx 是整条连接复用的同一个 dict，
      只读不清会让这次换的肤在每个后续业务 op 后重推一遍）。
    """
    box = ctx.pop("skin_push", None) if isinstance(ctx, dict) else None
    return list(box or [])


# ---------------------------------------------------------------- 自检
def _selftest():
    import tempfile
    import state

    fails = []
    keep = state.SAVE_PATH
    state.SAVE_PATH = os.path.join(tempfile.mkdtemp(prefix="wor_skinh_"), "s.json")
    try:
        gamedata.load()
        gamedata.seed_heroes()
        skin_store.seed(force=True)

        print("① 22301 -> 22302 编码")
        body, label = h_get_list({})
        print("   %s  %s" % (label, body.hex(" ")[:80]))
        if body[0] != 0x70 or body[-1] != 0x80:
            fails.append("22302 外层不是 SBeg(0)/SEnd(0)")
        if len(body) < 8:
            fails.append("22302 太短，map 可能是空的（客户端会认为一个皮肤都没有）")
        # 解回来核数
        from sdp import parse_struct as _ps, T_MAP as _TMAP
        fs, used = _ps(body)
        inner = fs[0].value if fs and fs[0].typ == 0x07 else fs
        got = None
        for f in inner:
            if f.tag == 0 and f.typ == _TMAP:
                got = f.value[0]
        print("   解回 map 条目数 = %s（owned=%d）" % (got, len(skin_store.owned_ids())))
        if got is None:
            fails.append("22302 里没有 tag0 的 map")
        elif got != len([s for s in skin_store.owned_ids() if skin_cfg.is_grantable(s)]):
            fails.append("map 条目数 %s != owned 数" % got)

        print()
        print("② 22303 穿皮肤")
        h4 = [x for x in gamedata.heroes() if _int(x.get("iBaseId")) == 2004]
        if not h4:
            fails.append("没有 base 2004 的英雄")
            raise SystemExit(1)
        hid = _int(h4[0].get("iHeroId"))
        skin_store.grant([2004100])
        # 构造 CS: SBeg(0) tag0=1 tag1=hid tag2=2004100 SEnd(0)
        from sdp import w_pos, w_sbeg, w_send
        cs = w_sbeg(0) + w_pos(0, OPT_DRESS) + w_pos(1, hid) + w_pos(2, 2004100) + w_send(0)
        cctx = {}
        b2, l2 = dispatch(OP_OPERATE, 1, cs, cctx)
        print("   %s  %s" % (l2, (b2 or b"").hex(" ")))
        if b2 is None:
            fails.append("22303 没返回 body")
        if _int((gamedata.hero(hid) or {}).get("iSkinId")) != 2004100:
            fails.append("22303 没把 iSkinId 写进存档")
        pl = pushes(cctx)
        print("   推送 %d 条: %s" % (len(pl), [p[0] for p in pl]))
        if not pl or pl[0][0] != PUSH_HERO_DATA:
            fails.append("22303 之后没推 20008（客户端界面不会刷新）")
        else:
            raw = pl[0][1]
            # iSkinId=2004100 -> varint 84 a9 7a，tag18
            print("   20008 含 tag18? ", b"\x18" in raw, " 含 2004100 变体? ",
                  bytes([0x84, 0xA9, 0x7A]) in raw)
            if bytes([0x84, 0xA9, 0x7A]) not in raw:
                fails.append("20008 里找不到 iSkinId 的编码")
        if pushes(cctx):
            fails.append("pushes 没有清账（会重复推送）")

        print()
        print("③ 22303 脱皮肤")
        cs2 = w_sbeg(0) + w_pos(0, OPT_UNDRESS) + w_pos(1, hid) + w_send(0)
        c2 = {}
        b3, l3 = dispatch(OP_OPERATE, 2, cs2, c2)
        print("   %s" % l3)
        cur = _int((gamedata.hero(hid) or {}).get("iSkinId"))
        print("   脱后 iSkinId = %d（应 2004000）" % cur)
        if cur != 2004000:
            fails.append("脱皮肤后不是默认 2004000")
        if not pushes(c2):
            fails.append("脱皮肤后没推 20008")

        print()
        print("④ 22303 拒绝路径")
        c3 = {}
        cs3 = w_sbeg(0) + w_pos(0, OPT_DRESS) + w_pos(1, hid) + w_pos(2, 2006100) + w_send(0)
        b4, l4 = dispatch(OP_OPERATE, 3, cs3, c3)
        print("   %s" % l4)
        if pushes(c3):
            fails.append("拒绝时不该推 20008")
        if b4 is None:
            fails.append("拒绝时仍要回 22304 空 SC")

        print()
        print("⑤ 22305 故事奖励")
        c4 = {}
        cs4 = w_sbeg(0) + w_pos(0, 2004100) + w_send(0)
        b5, l5 = dispatch(OP_CLAIM, 4, cs4, c4)
        print("   %s  %s" % (l5, (b5 or b"").hex(" ")))
        if b5 is None or bytes([0x84, 0xA9, 0x7A]) not in b5:
            fails.append("22306 应回带 uiSkinId=2004100")
        c5 = {}
        b6, l6 = dispatch(OP_CLAIM, 5, cs4, c5)
        print("   再领: %s" % l6)
        if "拒绝" not in l6:
            fails.append("重复领取应被拒")

        print()
        print("⑥ 未知 op")
        b7, l7 = dispatch(19999, 6, b"", {})
        print("   dispatch(19999) -> %r %r（应为 None, ''）" % (b7, l7))
        if b7 is not None:
            fails.append("未知 op 应返回 None")

        print()
        print("⑦ 坏包不外抛")
        b8, l8 = dispatch(OP_OPERATE, 7, b"\xff\xff\xff", {})
        print("   dispatch(22303, 乱字节) -> body=%r label=%r" % (b8, l8))
    finally:
        state.SAVE_PATH = keep
        state.load()

    print()
    if fails:
        print("FAIL")
        for f in fails:
            print("  -", f)
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(_selftest())
