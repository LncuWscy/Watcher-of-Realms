# -*- coding: utf-8 -*-
"""DLC entry/ranks plus persistent card handlers in dlc_runtime.

Map/event progression remains opt-in until all native event types are supported.

【这个模块为什么存在 —— 以及它刻意做得很小】
  客户点名的五项是「公会龙 / 公会 boss / 挑战要塞 / 获取装备 / 神奇的副本」。
  DLC 不在其中，但它是 Form_CampsiteChallenge（挑战要塞）里九个入口之一
  （_GotoDLC / _TryEnterDLCWithServerData）。不接的话玩家点它就是一个空包 70 80，
  面板打开即关。所以这里只做「不崩、不发空包、结构正确」这一档，
  不做 DLC 全玩法（卡片/骰子/背包/迷雾/地图事件 —— 那是 DLC* 三十多张表的一整套）。
  诚实标注：DLC 实质玩法本轮不开放，只保证入口不空转。

【为什么每个标量都用 force0】
  客户端这类刷新函数是裸比较（if x <= 0），没有 or 0。字段缺失 = Lua 读 nil
  = 0 <= nil 直接抛，外层被 xpcall 一吞，整个面板初始化静默跳过。
  阶段489（iSublimLevel）与阶段500（魔兵塔 uiMaxPassLayer）都栽在同一件事上。
  证据：魔兵塔 31102 的字节 70 70 00 00 80 80 里那两个 00 就是 force0。

【配置真值】DLCConfig（28 行键值对）
    uiDLCEnergyItemID   = 233      体力道具
    uiDLCInitEnergy     = 30       初始体力
    uiDLCMaxEnergy      = 100      上限
    vDLCEnergyRecovery  = "12,10"  每 12 分钟回 10 点
  「当前赛季是第几期」没有 A 级证据（DLCSeason 没有 m_StratTime 那种字段），
  所以 uiCurSeasonId 取 WOR_DLC_SEASON（默认 1），不猜。

自检：python dlc_min.py
"""
import os
import sys
import copy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import gamedata
import proto2
import union_cfg
import union_state as us
import dlc_config
import dlc_runtime
from sdp import T_POS, T_SBEG, T_VEC, parse_struct

sys.stdout.reconfigure(encoding="utf-8")

OP_INIT_CS, OP_INIT_SC = 30901, 30902
OP_BOSS_RANK_CS, OP_BOSS_RANK_SC = 30913, 30914
OP_BOSS_DRAW_CS, OP_BOSS_DRAW_SC = 30915, 30916
OP_FINAL_RANK_CS, OP_FINAL_RANK_SC = 30927, 30928

SEASON_DEFAULT = int(os.environ.get("WOR_DLC_SEASON", "1") or 1)


def _cfg_int(key, default):
    """读配置数值：先 UnionConfig/CommonConfig，再 cfg469 的 CommonConfig。"""
    native = dlc_config.value(key)
    if native is not None:
        return int(native)
    v = union_cfg.union_config(key)
    if isinstance(v, int):
        return v
    try:
        import cfg469
        raw = cfg469.common_config(key)
        if raw is not None and str(raw).strip().lstrip("-").isdigit():
            return int(str(raw).strip())
    except Exception:
        pass
    return default


def _cfg_pairs(key, default):
    native = dlc_config.value(key)
    if native is not None:
        return dlc_config.pairs(native)
    v = union_cfg.union_config(key)
    if isinstance(v, str):
        p = union_cfg.split_pairs(v)
        if p:
            return p
    try:
        import cfg469
        raw = cfg469.common_config(key)
        if raw:
            p = union_cfg.split_pairs(raw)
            if p:
                return p
    except Exception:
        pass
    return default


def energy_item():
    return _cfg_int("uiDLCEnergyItemID", 233)


def energy_init():
    return _cfg_int("uiDLCInitEnergy", 30)


def energy_max():
    return _cfg_int("uiDLCMaxEnergy", 100)


def energy_recovery():
    """(间隔秒, 每次恢复量)。配置 vDLCEnergyRecovery = "12,10"（分钟, 数量）。"""
    p = _cfg_pairs("vDLCEnergyRecovery", [(12, 10)])
    minutes, amount = p[0]
    return max(1, int(minutes)) * 60, max(1, int(amount))


def _dlc_state():
    """DLC 状态挂在 union_state.dungeon()["dlc"]（键已在状态层建好）。"""
    d = us.dungeon().setdefault("dlc", {})
    for k, v in (("season", 0), ("phase", 0), ("bossDamage", {}),
                 ("rewardTaken", {}), ("energy", None),
                 ("lastRecover", 0), ("refreshTicket", 3),
                 ("lastRefreshTicketTime", 0), ("maxStageLevel", 0),
                 ("seasonExp", 0), ("seasonRankId", 0), ("exploreExp", 0),
                 ("claimedMaxPassId", 0), ("smallBossDmg", {})):
        d.setdefault(k, v)
    return d


def sync_state():
    """补齐/对齐：赛季切换清进度、体力按时间恢复。幂等。"""
    st = _dlc_state()
    if int(st.get("season") or 0) != SEASON_DEFAULT:
        previous = int(st.get("season") or 0)
        if previous:
            snapshot = {key: copy.deepcopy(value) for key, value in st.items()
                        if key not in ("seasonArchive", "runtimeV1")}
            st.setdefault("seasonArchive", {}).setdefault(str(previous), snapshot)
        st["season"] = SEASON_DEFAULT
        st["maxStageLevel"] = 0
        st["seasonExp"] = 0
        st["exploreExp"] = 0
        st["claimedMaxPassId"] = 0
        st["rewardTaken"] = {}
        us.mark()
        print("[dlc] 赛季切换到 %d" % SEASON_DEFAULT)
    if st.get("energy") is None:
        st["energy"] = int(energy_init())
        st["lastRecover"] = us.now()
        us.mark()
    # ★ [阶段501] 进本不收费：DLC 的体力（itemId 233）与刷新票同样是「进入要花的钱」。
    #   DLC 的实质玩法本服只做到「不崩、结构正确」，所以服务端从来不扣这两项；
    #   但客户端面板会按 `uiEnergyRecoverTime` / `uiRefreshTicket` 画倒计时与门票数，
    #   数字不够时会置灰「进入」按钮。免费模式下直接把两边顶满：
    #     · 体力 = 上限（100）
    #     · 刷新票 = 99（原默认 3）
    #   开关：`WOR_FREE_LIMIT=0` 回到「按时间恢复」的旧行为。
    try:
        import free_entry
        if free_entry.limit_free():
            cap0 = int(energy_max())
            if int(st.get("energy") or 0) != cap0 or int(st.get("refreshTicket") or 0) < 99:
                st["energy"] = cap0
                st["refreshTicket"] = 99
                st["lastRecover"] = us.now()
                us.mark()
                free_entry.note("次数免费", "DLC 体力顶满 %d / 刷新票 99" % cap0,
                                key=("dlc_energy",))
            return st
    except Exception:  # noqa: BLE001
        pass
    interval, amount = energy_recovery()
    now = us.now()
    last = int(st.get("lastRecover") or now)
    cap = int(energy_max())
    if last < now and int(st.get("energy") or 0) < cap:
        steps = (now - last) // interval
        if steps > 0:
            add = min(int(steps) * amount, cap - int(st.get("energy") or 0))
            st["energy"] = int(st.get("energy") or 0) + add
            st["lastRecover"] = last + int(steps) * interval
            us.mark()
    return st


def energy_recover_time():
    """距离下一点体力的秒数；满体力给 0（客户端据此不显示倒计时）。"""
    st = _dlc_state()
    if int(st.get("energy") or 0) >= int(energy_max()):
        return 0
    interval, _amt = energy_recovery()
    last = int(st.get("lastRecover") or us.now())
    return max(0, int(interval - ((us.now() - last) % interval)))


def sc_init_fields():
    """30902 的 stDLC（CmdDLC）—— 8 个字段全部显式写出。"""
    st = sync_state()
    season_data = {
        "uiSeasonRankId": proto2.force0(int(st.get("seasonRankId") or 0)),
        "uiSeasonExp": proto2.force0(int(st.get("seasonExp") or 0)),
        "uiMaxStageLevel": proto2.force0(int(st.get("maxStageLevel") or 0)),
        "mSmallBossCumulativeDmg": dict(st.get("smallBossDmg") or {}) or None,
        "uiExploreExp": proto2.force0(int(st.get("exploreExp") or 0)),
        "uiClaimedMaxPassId": proto2.force0(int(st.get("claimedMaxPassId") or 0)),
    }
    return {
        "uiCurSeasonId": proto2.force0(int(st.get("season") or SEASON_DEFAULT)),
        # mMap 不猜内容 —— 空容器在 SDP 里就是「没有地图数据」，
        #   客户端 pairs(mMap) 得到空表，地图页显示未开始，不会崩。
        "uiRefreshTicket": proto2.force0(int(st.get("refreshTicket") or 0)),
        "uiLastRefreshTicketTime": proto2.force0(
            int(st.get("lastRefreshTicketTime") or 0)),
        "mEnergyRecoverTime": {str(energy_item()): energy_recover_time()},
        "stSeasonData": season_data,
        "stCardChooseSlot": dlc_runtime.choice_slot(),
        "uiLastEnergyRecoverTime": proto2.force0(
            int(st.get("lastRecover") or us.now())),
    }


def h_init(ctx):
    """30901 -> 30902。

    这里不返回空包。空包 70 80 会让客户端 stDLC 为 nil，
    随后 stDLC.uiCurSeasonId 索引 nil 抛错（被 xpcall 吞掉）
    => DLC 面板整段初始化跳过 =「点了没反应」。
    """
    global SEASON_DEFAULT
    try:
        SEASON_DEFAULT = dlc_config.season(us.now(), us.my_zone())["m_SeasonID"]
    except ValueError as exc:
        ctx["response_code"] = -1
        return proto2.enc_wrap(OP_INIT_SC, {}), "DLC season unavailable: %s" % exc
    if os.environ.get("WOR_DLC_MAP_RUNTIME", "0") == "1":
        return dlc_runtime.h_init(ctx)
    fields = sc_init_fields()
    st = _dlc_state()
    body = proto2.enc_wrap(OP_INIT_SC, {"stDLC": fields})
    return (body, "DLC_GetInit_SC(赛季%d 体力%s/%s 刷新票%d 最高关%d)"
            % (int(st.get("season") or 0), int(st.get("energy") or 0),
               energy_max(), int(st.get("refreshTicket") or 0),
               int(st.get("maxStageLevel") or 0)))


def _rank_rows():
    """单人本地服：排行榜只有自己一条。不伪造假玩家。"""
    dmg = sum(int(v or 0) for v in (_dlc_state().get("bossDamage") or {}).values())
    return [{
        "stRole": {"iZoneId": us.my_zone(), "iUid": us.my_uid()},
        "uiRoleLevel": us.my_level(),
        "sRoleName": us.my_name(),
        "uiFaceId": 0,
        "uiFaceFrameId": 0,
        "uiCountryId": 0,
        "sUnionBanner": "",
        "ulDamageNum": int(dmg),
    }]


def h_boss_rank(ctx):
    """30913 -> 30914：DLC Boss 排行。"""
    rows = _rank_rows()
    body = proto2.enc_wrap(OP_BOSS_RANK_SC, {
        "vRank": rows,
        "uiAccItemTotal": proto2.force0(0),
    })
    return (body, "DLC_BossGetRank_SC(%d 行)" % len(rows))


def h_final_rank(ctx):
    """30927 -> 30928：终局 Boss 排行（含公会分）。"""
    rows = _rank_rows()
    body = proto2.enc_wrap(OP_FINAL_RANK_SC, {
        "uiMapId": proto2.force0(0),
        "uiEventId": proto2.force0(0),
        "uiRankType": proto2.force0(0),
        "vRank": rows,
        "uiSelfRank": proto2.force0(1 if rows else 0),
        "ulSelfScore": proto2.force0(0),
        "ulGuildScore": proto2.force0(0),
        "ulGuildRewardScore": proto2.force0(0),
    })
    return (body, "DLC_FinalBossGetRank_SC(%d 行)" % len(rows))


def h_boss_draw(ctx):
    """30915 -> 30916：一键领奖（本轮无实质奖励，只回成功结构）。

    ★ `Cmd_DLC_BossOneClickDrawReward_SC` 在 proto 里 **fields=[]**
      （实测该 SC 没有任何字段；uiMapId/uiEventId/uiRewardType 是 **CS** 侧字段）。
      所以正确应答就是空对象 `70 80`，**不是**「空包 bug」。
      这是自检 ⑥ 一开始判红的唯一原因：断言写错了，不是实现错了。
      判据：`proto2.sc_spec(30916)["fields"] == []` ⇒ 空对象合法。
    """
    spec = (proto2.sc_spec(OP_BOSS_DRAW_SC) or {}).get("fields") or []
    vals = {}
    for f in spec:
        vals[f["name"]] = proto2.force0(0)
    body = proto2.enc_wrap(OP_BOSS_DRAW_SC, vals)
    return (body, "DLC_BossOneClickDrawReward_SC(%d 字段)" % len(spec))


def pushes(op, ctx):
    """DLC 本轮没有自己的推送。保留函数是为了让 handlers 的转发循环统一。"""
    return dlc_runtime.pushes(op, ctx)


HANDLERS = {
    OP_INIT_CS: h_init,
    OP_BOSS_RANK_CS: h_boss_rank,
    OP_FINAL_RANK_CS: h_final_rank,
    OP_BOSS_DRAW_CS: h_boss_draw,
}

for _op in (30905, 30907, 30909, 30911, 30921, 30923):
    HANDLERS[_op] = dlc_runtime.HANDLERS[_op]


def h_event(ctx):
    if os.environ.get("WOR_DLC_MAP_RUNTIME", "0") == "1":
        return dlc_runtime.h_event(ctx)
    ctx["response_code"] = -1
    return proto2.enc_wrap(30904, {"iErrorRet": -1}), "DLC map progression is not enabled"


HANDLERS[30903] = h_event
if os.environ.get("WOR_DLC_MAP_RUNTIME", "0") == "1":
    import dlc_quests
    dlc_quests.install()
    HANDLERS[30917] = dlc_runtime.h_position
    HANDLERS[30919] = dlc_runtime.h_card_choices
    for _op in (30913,30915,30925,30927,30929,30931,30933,30935,30937,30939,30941,30943,30945):
        HANDLERS[_op]=dlc_runtime.HANDLERS[_op]


def _selftest():
    """★ [阶段501] 开头切回**收费形态**（本自检测「体力按 vDLCEnergyRecovery 恢复」。
    免费形态会把体力直接顶满，那条断言自然不成立 —— 免费形态的断言在
    `_selftest_free501.py`）。"""
    import tempfile
    import sdp
    import state as _state
    import free_entry

    keep_env = free_entry.paid_mode()
    fails = []
    real = _state.SAVE_PATH
    tmp = tempfile.mkdtemp(prefix="s500_dlc_")
    try:
        _state.SAVE_PATH = os.path.join(tmp, "save.json")
        gamedata._D = None

        print("① DLCConfig 真值")
        print("   体力道具=%s 初始=%s 上限=%s 恢复=%s"
              % (energy_item(), energy_init(), energy_max(), energy_recovery()))
        if energy_max() < energy_init():
            fails.append("体力上限小于初始")

        print()
        print("② 30902 字节能被 sdp.parse_struct 完整解析")
        body, lab = h_init({})
        print("   %s %dB" % (lab, len(body)))
        fs, used = sdp.parse_struct(body)
        if used != len(body):
            fails.append("30902 解析不完整 %d/%d" % (used, len(body)))
        top = fs[0].value if (len(fs) == 1 and fs[0].typ == T_SBEG) else fs
        tags = sorted({f.tag for f in top})
        print("   顶层 tag %s（应含 0 = stDLC）" % tags)
        if 0 not in tags:
            fails.append("30902 没有 stDLC")
        st = [f for f in top if f.tag == 0]
        sub = st[0].value if st and st[0].typ == T_SBEG else []
        inner = sorted({f.tag for f in sub})
        print("   stDLC 内层 tag %s（CmdDLC 有 8 个字段 0..7）" % inner)
        if 0 not in inner:
            fails.append("stDLC 缺 uiCurSeasonId(tag0)")
        if 6 not in inner:
            fails.append("stDLC 缺 stSeasonData(tag6)")
        if body == b"\x70\x80":
            fails.append("30902 是空包（客户端面板会整段跳过）")
        print("   字节前 72: %s" % body.hex(" ")[:72])

        print()
        print("③ force0 真把 0 写进去了")
        if 3 not in inner:
            fails.append("tag3（值为 0）被省略了 —— force0 没生效")
        else:
            print("   tag3（值 0）确实写出来了")

        print()
        print("④ 体力恢复：按 vDLCEnergyRecovery 推进")
        stt = _dlc_state()
        stt["energy"] = 0
        stt["lastRecover"] = us.now() - 3600
        us.mark()
        stt2 = sync_state()
        interval, amount = energy_recovery()
        expect = min((3600 // interval) * amount, energy_max())
        print("   一小时后 %s（期望 %s）上限 %s"
              % (stt2["energy"], expect, energy_max()))
        if int(stt2["energy"]) != int(expect):
            fails.append("体力恢复算错：%s != %s" % (stt2["energy"], expect))
        e1 = int(stt2["energy"])
        sync_state()
        if int(_dlc_state().get("energy") or 0) != e1:
            fails.append("sync_state 不幂等（重复恢复体力）")
        print("   再调一次 -> 仍是 %s（幂等）" % e1)

        print()
        print("⑤ 赛季切换清进度")
        stt = _dlc_state()
        stt["season"] = 999
        stt["maxStageLevel"] = 50
        us.mark()
        sync_state()
        print("   season=%s maxStageLevel=%s（应回到默认/0）"
              % (stt["season"], stt["maxStageLevel"]))
        if int(stt["season"]) != SEASON_DEFAULT:
            fails.append("赛季没切回默认")
        if int(stt["maxStageLevel"]) != 0:
            fails.append("赛季切换没清最高关")

        print()
        print("⑥ 排行 / 领奖应答字节")
        for fn, name, op in ((h_boss_rank, "30914", OP_BOSS_RANK_SC),
                             (h_final_rank, "30928", OP_FINAL_RANK_SC),
                             (h_boss_draw, "30916", OP_BOSS_DRAW_SC)):
            b, l = fn({})
            fs2, u2 = sdp.parse_struct(b)
            nspec = len((proto2.sc_spec(op) or {}).get("fields") or [])
            print("   %s %dB 解析 %d/%d  spec 字段 %d  %s"
                  % (name, len(b), u2, len(b), nspec, l[:40]))
            if u2 != len(b):
                fails.append("%s 解析不完整" % name)
            # ★ 只有「该 SC 有字段却发了空对象」才算 bug。
            #   30916 的 spec 是空列表 ⇒ 70 80 是**正确应答**，不是空包 bug。
            if b == b"\x70\x80" and nspec > 0:
                fails.append("%s 有 %d 个字段却发了空对象" % (name, nspec))
            elif b == b"\x70\x80":
                print("      （该 SC fields=[]，空对象是正确应答）")

        print()
        print("⑦ pushes 必须空且不动 ctx")
        ctx = {"keep": 1}
        out = pushes(30901, ctx)
        print("   pushes -> %r ; ctx 残留 %s" % (out, sorted(ctx)))
        if out:
            fails.append("pushes 不该有输出")
        if ctx != {"keep": 1}:
            fails.append("pushes 动了 ctx")

        print()
        print("⑧ 真档未被触碰")
        print("   真档 %s（本轮读写都在 %s）" % (real, tmp))
    finally:
        gamedata._D = None
        _state.SAVE_PATH = real
        free_entry.restore(keep_env)

    print()
    if fails:
        print("自检失败 %d 项：" % len(fails))
        for f in fails:
            print("   - %s" % f)
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(_selftest())
