# -*- coding: utf-8 -*-
"""营地皮肤协议层（阶段534）—— 22043 / 22045 / 22047 + 推送 20226。

=================================================================
【一句话】服务端从来没接过 22043/22045/22047 三个 op
=================================================================
`_tools/dualsrv_spawn.game_reply` 末尾的通用兜底是「未知 op 一律按 id+1
回空 SC」：

    22043 GetCampsiteSkinList_CS -> 22044 `70 80`（空对象）
    22045 PutOnCampsiteSkin_CS   -> 22046 `70 80`
    22047 PutOffCampsiteSkin_CS  -> 22048 `70 80`

而客户端的 22046/22048 handler（`GameData/CampsiteData#main/80` / main/82）
是**把 SC 字节按 CS 结构解包**再本地落地的：

    0002 sdp.unpack(R3, MTTDProto.Cmd_CampBuilding_PutOnCampsiteSkin_CS)
    0010 if msg.iSkinId and iSkinId > 0:
    0016   cfg = CData_CampNpcSkin:GetValue_BySkinID(iSkinId)
    0024   mtPlayerData:SetCampsiteNpcSkin(cfg.m_BelongNpc, iSkinId)
    0030 EventCenter:Broadcast(Campsite_Npc_Skin_Changed)

⇒ 空 SC 时 unpack 出 nil ⇒ 本地不落地、UI 不刷、点了「穿戴」看着没反应。
⇒ **SC 必须回显请求体里的 iSkinId**（且 tag 必须与 CS 定义一致）。

★ 最容易写错的一处：`Cmd_CampBuilding_PutOffCampsiteSkin_CS` 的
  `iSkinId` 是 **tag 1** 不是 tag 0（_docs/proto2.json 与 proto_all.json
  双向核对，客户端 `CampsiteData#main/81` 发包也是 SETTABLE 到 K2=iSkinId
  且 Definition 给的是 tag1）。写 tag0 会让脱皮 SC 解包读到 nil。

=================================================================
【权威字段表（_docs/proto_all.json / proto2.json）】
=================================================================
    22043 Cmd_CampBuilding_GetCampsiteSkinList_CS  {}
    22044 Cmd_CampBuilding_GetCampsiteSkinList_SC  {vSkinList tag0 vec:8,
                                                    mNPCSkin tag1 map:8,8}
    22045 Cmd_CampBuilding_PutOnCampsiteSkin_CS   {iSkinId tag0:8}
    22046 Cmd_CampBuilding_PutOnCampsiteSkin_SC   {}
    22047 Cmd_CampBuilding_PutOffCampsiteSkin_CS  {iSkinId tag1:8}
    22048 Cmd_CampBuilding_PutOffCampsiteSkin_SC  {}
    20226 Cmd_Push_Campsite_Skin_Add              {iSkinId tag0:8}

    10102 Cmd_Role_Init_SC 的 vSkinList(tag101) / mNPCSkin(tag102)
    是**登录首包**真源，见 `campskin_cfg` 模块头与 `role_init_fields()`。

=================================================================
【登录首包（10102）】
=================================================================
`GameData/PlayerData#main/55` instr 0477~0517 把它俩灌进
`m_CampsiteNpcSkinList` / `m_CampsiteNpcSkinMap`。这两个字段客户端
读的是「有没有收到这个 tag」，不是「tag 里有没有元素」：
    · 不发 tag -> 两个容器都是 nil -> HasCampsiteNpcSkin 恒 false
      -> 9 件皮肤全灰「未拥有」（用户截图现状）
    · 发了但为空 -> 空表，客户端不会崩（instr 0478 起有 TEST 兜底）

`role_init_v2.build_payload` 对 bytes 值走 raw 分支原样输出（阶段493
的 mSpecialItem 就靠这个）。本模块 `role_init_fields()` 生成两个 raw
字节段，由 `dualsrv_spawn` 的 10102 构造 `_vals.update(...)` 注入。

=================================================================
【三条真实获取渠道】
=================================================================
用户截图里每件皮肤下面写着「巅峰商店购买获得 / 参与限时活动获得 /
购买限时活动礼包获得」。本模块提供 `on_item_granted(item_id, num)`：
    · 由 `gamedata.add_item` 在道具入包时调用（唯一必经之处）
    · 用 `campskin_cfg.item_to_skin(itemId)` 反查皮肤 id
    · 自动 grant + 推 20226（客户端 `CampsiteData#main/83` 收到后
      AddCampsiteNpcSkin + Broadcast，面板当场点亮）
    · 不消耗道具：道具留在背包里当凭证，皮肤是额外获得的永久外观
这样 GM「发放物品」、商店 11755 购买、活动礼包发奖，三条渠道**全都
自动生效**，不需要在每个发货点重复写一遍。

【开关】
  WOR_CAMPSKIN=0        关掉整个模块（对照实验）
  WOR_CAMPSKIN_AUTO=0   关掉「发道具自动给皮肤」渠道

【自检】 python campskin_handlers.py
"""
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
sys.stdout.reconfigure(encoding="utf-8")

import campskin_cfg  # noqa: E402
import campskin_store  # noqa: E402
import proto2  # noqa: E402
from sdp import (parse_struct, T_POS, T_SBEG, T_VEC, T_MAP,
                 w_header, w_varint, w_pos, w_sbeg, w_send)  # noqa: E402

OP_GET_LIST = 22043
SC_GET_LIST = 22044
OP_PUT_ON = 22045
SC_PUT_ON = 22046
OP_PUT_OFF = 22047
SC_PUT_OFF = 22048
PUSH_SKIN_ADD = 20226

ROLE_INIT_TAG_LIST = 101      # Cmd_Role_Init_SC.vSkinList
ROLE_INIT_TAG_MAP = 102       # Cmd_Role_Init_SC.mNPCSkin

# 跨调用待推队列：`gamedata.add_item`（获取渠道）可能在一个回合里被调多次，
# 它只负责写档 + 排队；实际发送由 `handlers.post_push`（协议回合）与
# `gm_service.do_POST`（GM HTTP 回合）统一排空，避免绕过 prepush 顺序。
_PENDING = []


def enabled():
    return os.environ.get("WOR_CAMPSKIN", "1").strip().lower() not in (
        "0", "off", "false", "no", "")


def auto_grant_enabled():
    return enabled() and os.environ.get("WOR_CAMPSKIN_AUTO", "1").strip().lower() not in (
        "0", "off", "false", "no", "")


def _int(v, d=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return d


def _top(cs):
    """剥到业务负载字段列表（与 handlers._top 同语义）。"""
    if not cs:
        return []
    try:
        fs, _ = parse_struct(cs)
    except Exception:  # noqa: BLE001
        return []
    if len(fs) == 1 and fs[0].typ == T_SBEG:
        return fs[0].value
    return fs


def _int_field(fields, tag, default=0):
    for f in fields:
        if f.tag == tag and f.typ == T_POS:
            return f.value
    return default


# ---------------------------------------------------------------- 容器字节
def vec_bytes(tag, values):
    """vec<int> 的整字段原始字节（含头）。元素 = Pos(tag0)。"""
    out = bytearray(w_header(tag, T_VEC))
    out += w_varint(len(values))
    for v in values:
        out += w_pos(0, int(v))
    return bytes(out)


def map_bytes(tag, pairs):
    """map<int,int> 的整字段原始字节（含头）。key/value 都是 Pos(tag0)。"""
    out = bytearray(w_header(tag, T_MAP))
    out += w_varint(len(pairs))
    for k, v in pairs:
        out += w_pos(0, int(k)) + w_pos(0, int(v))
    return bytes(out)


# ---------------------------------------------------------------- 22044
def list_payload():
    """{vSkinList, mNPCSkin} 两个原始字节段，供 22044 / 10102 共用。"""
    owned = campskin_store.owned_ids(include_defaults=True)
    dressed = campskin_store.dressed_map()
    return (vec_bytes(0, owned),
            map_bytes(1, sorted(dressed.items())))


def role_init_fields():
    """给 `10102 Cmd_Role_Init_SC` 的两个 raw 字段（阶段534）。

    返回 {"vSkinList": bytes, "mNPCSkin": bytes}，
    由 `_tools/dualsrv_spawn.py` 的 10102 构造 `_vals.update(...)` 注入。
    `role_init_v2.build_payload` 见到 bytes 会走 raw 分支原样写出，
    不补容器头、不补 SEnd —— 这两段自带完整头。
    """
    if not enabled():
        return {}
    v, m = list_payload()
    return {"vSkinList": vec_bytes(ROLE_INIT_TAG_LIST, campskin_store.owned_ids(True)),
            "mNPCSkin": map_bytes(ROLE_INIT_TAG_MAP,
                                  sorted(campskin_store.dressed_map().items()))}


def h_get_list(ctx):
    """22043 -> 22044 {vSkinList, mNPCSkin}。

    用 proto2.enc_wrap 会丢掉「空容器必须显式写」以及 vec/map 的元素类型，
    这里直接手写整包：`w_sbeg(0) + vec + map + w_send(0)`。
    """
    v, m = list_payload()
    body = w_sbeg(0) + v + m + w_send(0)
    owned = campskin_store.owned_ids(True)
    return (body, "GetCampsiteSkinList_SC(%d 拥有/%d 穿着)"
            % (len(owned), len(campskin_store.dressed_map())))


# ---------------------------------------------------------------- 22045 / 22047
def _echo_cs(sc_id, tag, skin_id):
    """SC 字节 = 请求 CS 的回显（客户端 handler 按 CS 结构 unpack）。

    ★ 不能走 proto2.enc_wrap(sc_id, ...)：那是按 SC 的空 Definition 编的，
      会把字段丢光。必须手写 `70 <tag> <iSkinId> 80`。
    """
    return w_sbeg(0) + w_pos(tag, int(skin_id)) + w_send(0)


def h_put_on(ctx):
    """22045 穿皮肤 -> 22046 回显 {iSkinId tag0}。

    ★ 这里**不另排 22044 重推**：客户端的 SC 回调
      （`CampsiteData#main/80` instr 0024~0034）已经做了
      `SetCampsiteNpcSkin` + `Broadcast(Campsite_Npc_Skin_Changed)`，
      场景模型会自己刷。多推一条 22044 反而会把同一回合的列表重灌一遍。
      GM 面板改穿着（服务端直接写档、客户端收不到 SC）才需要 22044，
      见 `gm_campskin.act_camp_skin_dress`。
    """
    top = _top(ctx.get("cs") or b"")
    sid = _int_field(top, 0, 0)
    ok, why, npc, old = campskin_store.dress(sid)
    if not ok:
        # 失败也回**带 iSkinId 的 SC**：客户端 handler 会用 CS 结构解包，
        # 拿不到 iSkinId 就什么都不会发生；带上了至少不会卡住状态机。
        # 真正的「没生效」由界面保持原样体现（服务端没写档）。
        return (_echo_cs(SC_PUT_ON, 0, sid),
                "PutOnCampsiteSkin_SC(拒绝 skin=%d: %s)" % (sid, why))
    return (_echo_cs(SC_PUT_ON, 0, sid),
            "PutOnCampsiteSkin_SC(穿 skin=%d npc=%d 顶掉 %d)" % (sid, npc, old))


def h_put_off(ctx):
    """22047 脱皮肤 -> 22048 回显 {iSkinId tag1}。"""
    top = _top(ctx.get("cs") or b"")
    sid = _int_field(top, 1, 0)
    ok, why, npc = campskin_store.undress(sid)
    return (_echo_cs(SC_PUT_OFF, 1, sid),
            "PutOffCampsiteSkin_SC(脱 skin=%d npc=%d: %s)" % (sid, npc, why))


# ---------------------------------------------------------------- 推送
def push_add(skin_ids):
    """20226 Cmd_Push_Campsite_Skin_Add，一件一条。

    客户端 `CampsiteData#main/83` 一次只解一个 iSkinId，多发要分多条。
    """
    return [(PUSH_SKIN_ADD,
             proto2.enc_wrap(PUSH_SKIN_ADD, {"iSkinId": _int(s)}))
            for s in skin_ids if _int(s) > 0]


def drain_pending():
    """取走待推队列（取走即清）。供 post_push / GM HTTP 回合调用。"""
    global _PENDING
    out = list(_PENDING)
    _PENDING = []
    return out


def pushes(ctx):
    """合并「本回合 ctx 里的推送」与「获取渠道待推队列」，取走即清。"""
    box = ctx.pop("campskin_push", None) if isinstance(ctx, dict) else None
    return list(box or []) + drain_pending()


def on_item_granted(item_id, num=1):
    """获取渠道唯一钩子：道具入包 -> 反查皮肤 -> grant + 排队推送。

    写档是幂等的；推送排进 `_PENDING`，由 `drain_pending()` 统一取走。
    没命中皮肤 / 模块关闭 / 已拥有都不产推送。
    返回本次新增的推送列表（供调用方即时使用，队列里也留了一份由
    post_push 排空；GM 回合没有 post_push，需自己 drain_pending）。
    """
    if not auto_grant_enabled() or _int(num) <= 0:
        return []
    sid = campskin_cfg.item_to_skin(item_id)
    if not sid:
        return []
    added, _ = campskin_store.grant([sid])
    out = push_add(added)
    _PENDING.extend(out)
    return out


HANDLERS = {
    OP_GET_LIST: h_get_list,
    OP_PUT_ON: h_put_on,
    OP_PUT_OFF: h_put_off,
}


# ---------------------------------------------------------------- 自检
if __name__ == "__main__":
    import tempfile

    fails = []

    def ck(name, cond, detail=""):
        print(("PASS  " if cond else "FAIL  ") + name
              + ("" if cond else "  %s" % (detail,)))
        if not cond:
            fails.append(name)

    tmp = os.path.join(tempfile.mkdtemp(prefix="wor_campskin_h_"), "s.json")
    os.environ["WOR_SAVE_PATH"] = tmp
    import state
    state.SAVE_PATH = tmp
    state.load(tmp)
    import gamedata
    gamedata.load()
    campskin_cfg._CACHE.clear()
    campskin_store.seed(force=True)

    print("=== 营地皮肤协议自检（隔离档）===")
    print("① 22044 列表字节")
    body, label = h_get_list({})
    fs, _ = parse_struct(body)
    top = fs[0].value if (len(fs) == 1 and fs[0].typ == T_SBEG) else fs
    tags = [(f.tag, f.typ) for f in top]
    print("   %s / tags=%s / %dB" % (label, tags, len(body)))
    ck("22044 有 tag0 vec + tag1 map",
       (0, T_VEC) in tags and (1, T_MAP) in tags, tags)
    ck("空拥有集合仍显式写两个容器", len(body) > 4, body.hex(" "))

    print()
    print("② 10102 首包字段")
    ri = role_init_fields()
    ck("返回两个 raw 字段", set(ri) == {"vSkinList", "mNPCSkin"}, list(ri))
    from sdp import parse_one
    for nm, expected_tag in (("vSkinList", 101), ("mNPCSkin", 102)):
        f, _ = parse_one(ri[nm], 0)
        ck("%s tag=%d" % (nm, expected_tag), f.tag == expected_tag, f.tag)

    print()
    print("③ 22045 穿皮肤（SC 必须回显 tag0）")
    campskin_store.grant([2])
    cs_on = w_sbeg(0) + w_pos(0, 2) + w_send(0)
    body_on, lab_on = h_put_on({"cs": cs_on})
    fs_on, _ = parse_struct(body_on)
    top_on = fs_on[0].value if (len(fs_on) == 1 and fs_on[0].typ == T_SBEG) else fs_on
    got = [(f.tag, f.value) for f in top_on if f.typ == T_POS]
    print("   %s / %s" % (lab_on, got))
    ck("22046 回显 iSkinId tag0=2", (0, 2) in got, got)
    ck("存档写入穿着", campskin_store.dressed_skin(1001010) == 2,
       campskin_store.dressed_map())

    print()
    print("④ 22047 脱皮肤（SC 必须回显 tag1）")
    cs_off = w_sbeg(0) + w_pos(1, 2) + w_send(0)
    body_off, lab_off = h_put_off({"cs": cs_off})
    fs_off, _ = parse_struct(body_off)
    top_off = fs_off[0].value if (len(fs_off) == 1 and fs_off[0].typ == T_SBEG) else fs_off
    got2 = [(f.tag, f.value) for f in top_off if f.typ == T_POS]
    print("   %s / %s" % (lab_off, got2))
    ck("22048 回显 iSkinId tag1=2", (1, 2) in got2, got2)
    ck("存档已脱下", campskin_store.dressed_skin(1001010) == 0)

    print()
    print("⑤ 20226 推送 / 获取渠道")
    p = push_add([3, 4])
    ck("一件一条 20226", len(p) == 2 and all(o == 20226 for o, _ in p),
       [o for o, _ in p])
    campskin_store.revoke([2])         # ③ 已手动发过，先收回才能验「自动发放」
    p2 = on_item_granted(1201, 1)      # 芙蕾雅之树 -> skin 2
    ck("发 1201 自动 grant 皮肤 2 并推 20226",
       len(p2) == 1 and campskin_store.owns(2), len(p2))
    ck("推送进了待推队列", len(drain_pending()) == 1)
    ck("待推队列取走即清", drain_pending() == [])
    ck("重复发同一道具幂等", on_item_granted(1201, 1) == [])
    ck("发无关道具不产推送", on_item_granted(1, 1) == [])
    print()
    print("⑥ pushes 取走即清")
    c = {"campskin_push": [(20226, b"x")]}
    _PENDING.extend([(20226, b"y")])
    ck("第一次合并两处", len(pushes(c)) == 2)
    ck("第二次空", pushes(c) == [] and "campskin_push" not in c)
    print()
    print("FAIL (%d)" % len(fails) if fails else "ALL PASS")
    raise SystemExit(1 if fails else 0)
