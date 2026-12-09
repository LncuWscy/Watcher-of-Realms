# -*- coding: utf-8 -*-
"""新业务 op 的服务端处理表（阶段467）。

【为什么单独一个文件】
  dualsrv_spawn.py 有 8000+ 行，`game_reply` 是一个巨型 if 链。
  往里塞十几个分支会让那份文件更难维护，而且每次都要重读全文。
  这里做成「op -> handler」的字典，game_reply 只在**最后**加一句
  `handled, body, label = dispatch(op, cs_body)`，找不到就走原逻辑。

【handler 契约】
    def handler(ctx) -> (bytes_body, label)  |  None
  ctx 是 dict：
    op, seq, cs (请求体原始 SDP 字节), uid, role_name

【已接的 op（全部有实机/字节依据）】
    10401 -> 10402  Hero_GetList        英雄列表（真实属性 + 存档）
    10403 -> 10404  Hero_EditTeam       保存队伍
    10489 -> 10490  Hero_EnlargeBag     扩仓
    10501 -> 10502  Quest_GetList       任务链
    10503 -> 10504  Quest_TakeReward    领任务奖
    10601 -> 10602  Stage_GetList       关卡列表（含存档星级）
    10603 -> 10604  Stage_StartChallenge 进战斗（真实 mAttr）
    10605 -> 10606  Stage_FinishChallenge 结算（写星级 + 发经验 + 发奖）
    10701 -> 10702  Lottery_Random      抽卡（写档 + 推新英雄）
    10801 -> 10802  Mail_GetMail        邮件列表
    10803 -> 10804  Mail_ReadMail       标记已读
    10805 -> 10806  Mail_DelMail        删信
    10809 -> 10810  Mail_RcvMailAttach  领单封附件
    10811 -> 10812  Mail_HasNewMail     红点
    10817 -> 10818  Mail_RcvAllMailAttach 一键领取
    10301 -> 10302  Item_GetList        背包
    21321 -> 21322  Equip_GetList       装备列表
    21851 -> 21852  Artifact_GetList    神器列表
    11751 -> 11752  Shop_GetList        商店

【推送（需要主动下发，不是应答）】
  抽卡后：20008/20060 英雄、20011 新邮件、20117 新 baseId
  结算后：20002 经验、20004/20005 货币、20275 关卡数据
  本模块只提供「推送载荷」，发送由 dualsrv 的 _send_body 完成。

自检：python handlers.py
"""
import os
import copy
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import actserv
import artifact_handlers
import black_market_handlers
import artifact_store
import battle_attr
import builders
import branch_rewards
import cfg469
import daily_sign_handlers
import energy_handlers
import equip_handlers
import gacha
import gamedata
import hero_cfg
import hero_handlers
import item_handlers
import local_chat
import proto2
import quest_handlers
import questcfg
import shop469
import shop_handlers
import shop_sys
import skin_handlers
import stage_alias
import stage_dominance
from sdp import (parse_struct, T_SBEG, T_VEC, T_MAP, T_POS, T_NEG)

# ---------------------------------------------------------------- 阶段500 子系统
# 【为什么用 try/except 而不是直接 import】
#   阶段500 同时接 13 个新子系统，每个都在独立模块里。如果其中一个模块有语法错/缺表，
#   直接 import 会让**整个 handlers.py 加载失败** —— 那意味着 10401/10603/10701 这些
#   早已跑通的 op 一起死掉，玩家连主城都进不去。
#   「一个子系统坏了不能拖垮全部」是本项目反复踩出来的纪律：
#     阶段486 的 h_act_list 被重复定义 ⇒ 卡池整条消失，而 13 个模块自检全绿。
#   所以这里逐个 import，缺哪个就登记到 _S500_MISSING，并在启动日志里吼一声。
_S500_MODULES = {}
_S500_MISSING = {}
for _mod, _name in (
        ("union_boss", "公会龙"),
        ("union_handlers", "公会核心"),
        ("union_weekboss", "周/双子Boss"),
        ("tower_climb", "爬塔"),
        ("strategy_tower", "战术塔"),
        ("soldier_tower", "魔兵塔"),
        ("srpg_dungeon", "SRPG秘境"),
        ("gallery_bossrush", "殿堂/BossRush/远征"),
        ("equip_drop", "装备产出"),
        ("equip_secret", "大秘境"),
        ("dlc_min", "DLC终局")):
    try:
        _S500_MODULES[_mod] = __import__(_mod)
    except Exception as _e:  # noqa: BLE001
        _S500_MISSING[_mod] = "%s（%s）" % (_e.__class__.__name__, _e)
        print("[handlers] 阶段500 模块 %s 载入失败：%r —— %s 相关 op 将走通用空应答"
              % (_mod, _e, _name))

# ---------------------------------------------------------------- 关卡表
# ★ 阶段469：关卡范围不再硬编码。
#
# 旧实现（阶段465）用 CHAPTER_STAGE_COUNT 硬编码 11 章的每章关数：
#     [(1001,9),(1002,12),(1003,12),(1004,15),(1005,15),(1006,16),
#      (1007,15),(1008,14),(1009,17),(1010,12),(1011,15)]
#   数字本身是对的（与客户端实测吻合），但 stage_ids() 默认只取前 3 章，
#   于是只开放了 33 关 —— 这就是 A1「关卡链只到 N1-9 就断了」的直接原因。
#
# 现在直接读客户端配置表（cfg469）：
#   · 「哪些是主线」的判据 = Chapter.m_ChapterTypeId == 10（11 章实测全中）；
#   · 每章有几关来自 Stage.m_ChapterId 反查，不是算出来的；
#   · 默认给全 11 章 152 关。
#
# 环境变量（语义与旧版兼容）：
#   WOR_STAGE_CHAPTERS=N  只开放前 N 章（默认 0 = 全开）
#   WOR_STAGE_IDS=1,2,3   直接指定关卡 id 列表（优先级最高）
LEGACY_CHAPTER_STAGE_COUNT = [
    (1001, 9), (1002, 12), (1003, 12), (1004, 15), (1005, 15), (1006, 16),
    (1007, 15), (1008, 14), (1009, 17), (1010, 12), (1011, 15),
]

# [阶段509] 扫荡「可自动战斗」哨兵值 —— 见 _stage_row 里补丁②的长注释。
# 客户端需要 `0 < m_AutoFightUid` 才显示入口，并会继续通过 10611 读取
# 自动战斗队伍/录像。没有已保存录像时仍用固定正数作为初始 uid；保存过后
# 关卡列表和 10611 必须同时返回该关真实的 fight uid，否则原生缓存失配。
# WOR_SWEEP_UID=0 可关掉（回到阶段508 行为，用于对照排障）。
SWEEP_AUTOFIGHT_UID = int(os.environ.get("WOR_SWEEP_UID", "1") or 1)


def stage_ids(max_chapter=0):
    """主线全部关卡 id（默认 152 关），**按客户端真实幕序**排。

    表读不到时回落到旧的硬编码表 —— 私服不能因为表缺失就一关都开不出来。

    ★ 阶段477：顺序改由 `stage_alias.ordered_stage_ids()` 给（按 m_PreStageId 链）。
      原来用 cfg469.stage_ids() 的 id 升序，在第 9 章会错位：
          1009007 (N9-7) -> 1009017 (N9-8) -> 1009008 (N9-9)
      1009017 的 id 比 1009008 大，但幕序在前面（stage477.json 实证）。
      客户端自己就是按 preStage 排的（SortStagesByPreStageId），服务端跟上。
    """
    env = os.environ.get("WOR_STAGE_IDS")
    if env:
        out = [int(x) for x in env.split(",") if x.strip().isdigit()]
        if out:
            return out
    limit = int(os.environ.get("WOR_STAGE_CHAPTERS", "0") or 0)
    base = []
    try:
        base = cfg469.stage_ids(chapters_limit=(limit or None))
    except Exception as e:  # noqa: BLE001
        print("[stage_ids] cfg469 读取失败，回落硬编码表: %r" % (e,))
    if base:
        try:
            ids = stage_alias.ordered_stage_ids(fallback=base)
        except Exception as e:  # noqa: BLE001
            print("[stage_ids] 幕序排序失败，用 id 序: %r" % (e,))
            ids = base
        if limit and len(ids) > len(base):
            ids = ids[:len(base)]
        if ids:
            return ids
    out = []
    for i, (ch, cnt) in enumerate(LEGACY_CHAPTER_STAGE_COUNT):
        if limit and i >= limit:
            break
        for k in range(1, cnt + 1):
            out.append(ch * 1000 + k)
    return out


def _top(cs):
    """把请求体剥到业务负载字段列表。"""
    if not cs:
        return []
    try:
        fs, _ = parse_struct(cs)
    except Exception:
        return []
    if len(fs) == 1 and fs[0].typ == T_SBEG:
        return fs[0].value
    return fs


def _field(fields, tag):
    for f in fields:
        if f.tag == tag:
            return f
    return None


def _ints(fields, tag):
    f = _field(fields, tag)
    if f is None or f.typ != T_VEC:
        return []
    _, sub = f.value
    return [x.value for x in sub if x.typ == T_POS]


def _int(fields, tag, default=0):
    f = _field(fields, tag)
    if f is None:
        return default
    if f.typ == T_POS:
        return f.value
    return default


# ---------------------------------------------------------------- 英雄
def h_hero_list(ctx):
    """10401 英雄列表。

    ★ [阶段489 ★] 改用 hero_growth.hero_row —— 它把所有养成字段都发出去
      （iExp / iSublimLevel / iAwakeningFlag / mSkillLevel / vEquipSlot…），
      并且用 proto2.force0 保证「值为 0 也写」。

      为什么这一条是「养成没反应」的一半根因：客户端 10402 的 handler 是
      `m_CharactorDatas[iHeroId] = 那条数据`（整对象），旧版这里只发
      iLevel/iStarLevel/iPower，于是 `iSublimLevel` 是 nil，
      而 `IsHeroCanStarUp` 做 `0 < iSublimLevel` -> Lua 5.3 直接抛
      `attempt to compare number with nil`（被 xpcall 吞掉）→
      整个升星面板初始化跳过 → 按钮点了没反应。

    ★★ [阶段509 ★ 修复「图鉴英雄都不亮」] ★★
      再加 7 个字段（tag4/5/6/7/9/10），其中 tag6 `vOwnHeroBaseId` 是根因：
      客户端 `HasOwnedHeroById` = `table.keyof(m_OwenHeroBaseId, baseId)`，
      而 `m_OwenHeroBaseId` 的**唯一写入点**就是 `_InitOwnHeroList(retMsg.vOwnHeroBaseId)`。
      不发 ⇒ 那个表是 nil ⇒ `pairs(nil)` 抛错被 xpcall 吞掉 ⇒
      图鉴每格的 `m_Lock_Image.enabled` 保持默认（锁着）。
      取证与「为什么不走 20119 推送」见 `hero_handbook` 模块头。
    """
    import hero_growth
    import hero_handbook
    import hero_bag
    hs = gamedata.heroes()
    d = gamedata.doc()
    # Configuration is fully available at the list request, unlike during
    # save loading. Refresh legacy power once, then invalidate on real input
    # changes so a login never reuses stale persisted values.
    hero_growth.refresh_all_if_changed(d)
    if int(d.get("hero_show_schema") or 0) < 2:
        # 旧版曾在首次登录时按战力自动塞满六个展示位，导致客户端只显示
        # 查看态，玩家无法进入选择界面。v2 只清理一次这批旧数据；之后
        # 展示位只能由 10411 的玩家操作写入，重登不会再次清空。
        d.pop("show_hero_ids", None)
        d.pop("set_show_hero", None)
        d["show_hero_initialized"] = False
        d["hero_show_schema"] = 2
        gamedata.flush()
    tid, team = gamedata.team()
    heroes = hero_growth.hero_rows(hs)
    saved_teams = gamedata.teams()
    teams = [(saved_tid, [t[0] for t in saved_members])
             for saved_tid, saved_members in saved_teams] if saved_teams else None
    extra = hero_handbook.handbook_fields(hs, include_history=True)
    import mainline_trial
    extra['vHeroTeam'] = mainline_trial.wire_teams(saved_teams or [])
    # ★★ [阶段511 ★] 容量必须读 hero_bag（= state.hero_bag.capacity），
    #   不能读 `gamedata.doc()["currency"]["hero_bag"]`。
    #   后者是阶段402 顺手塞进去的一个键，`gamedata` 的 currency 白名单
    #   （_defaults 只认 coin/diamond/energy/cmd_exp）根本不管它，
    #   于是「扩充」写进去的值和 hero_bag 自己那份**永远是两本账**：
    #     扩充 → currency["hero_bag"]=210，hero_bag._capacity 还是 200
    #     重启 → gamedata.load() 重建 currency（无 hero_bag 键）→ 又变 200
    #   现在只有一份：state 的 hero_bag.capacity。
    body = builders.hero_list_sc(
        heroes, teams,
        list_limit=hero_bag.get_capacity(),
        extra=extra)
    return (body,
            "Hero_GetList_SC(%d, 图鉴 baseId=%d, 仓 %d)"
            % (len(heroes), len(extra.get("vOwnHeroBaseId") or []),
               hero_bag.get_capacity()))


def h_hero_set_show(ctx):
    """10411 保存英雄展示位，最多六名，并持久化玩家主动清空的状态。"""
    requested = _ints(_top(ctx.get("cs") or b""), 0)
    owned = {int(h.get("iHeroId") or 0) for h in gamedata.heroes()}
    selected = []
    seen = set()
    for hero_id in requested:
        hero_id = int(hero_id)
        if hero_id <= 0 or hero_id not in owned or hero_id in seen:
            continue
        seen.add(hero_id)
        selected.append(hero_id)
        if len(selected) >= 6:
            break

    d = gamedata.doc()
    d["show_hero_ids"] = selected
    d["show_hero_initialized"] = True
    d["hero_show_schema"] = 2
    # 清掉旧兼容字段，避免以后有两份展示数据相互覆盖。
    d.pop("set_show_hero", None)
    gamedata.flush()
    return (proto2.enc_wrap(10412, {}),
            "Hero_SetShow_SC(%s)" % ",".join(str(x) for x in selected))


def h_hero_edit_team(ctx):
    import team_store
    all_teams = team_store.parse_edit_teams(ctx.get("cs") or b"")
    import mainline_trial
    if mainline_trial.TEAM_ID in all_teams:
        ordinary = {tid: members for tid, members in all_teams.items()
                    if tid != mainline_trial.TEAM_ID}
        def save_trial_and_other_teams():
            mainline_trial.save_team(all_teams[mainline_trial.TEAM_ID])
            if ordinary:
                merged = {tid: members for tid, members in gamedata.teams()
                          if tid != mainline_trial.TEAM_ID}
                merged.update(ordinary)
                gamedata.set_teams(merged, max(ordinary))
            return proto2.enc_wrap(10404, {})
        result = mainline_trial.transaction(ctx, 10404, save_trial_and_other_teams)
        if not ctx.get('response_code') and ordinary:
            team_store.set_teams(dict(gamedata.teams()), gamedata.team()[0])
        return result
    if all_teams:
        current_tid = max(all_teams)
        # Some client versions send only the edited slot instead of the full
        # map. Merge it with the persisted slots so saving team 1 cannot erase
        # team 2 (or vice versa).
        merged = {tid: members for tid, members in gamedata.teams()}
        merged.update(all_teams)
        gamedata.set_teams(merged, current_tid)
        team_store.set_teams(merged, current_tid)
        # 10403 can be handled by a different service worker than 10603.
        # Keeping the update only in this worker's memory makes the next
        # battle load the previous team from save.json, so the player must
        # rebuild the formation every time they enter a stage.
        gamedata.flush()
    return (proto2.enc_wrap(10404, {}), "Hero_EditTeam_SC(%d slots)" % len(all_teams or {}))


def h_hero_enlarge(ctx):
    """10489 扩充仓库。

    ★★ [阶段511 ★] 这条以前**从来没成功过** ★★
      `import hero_bag` 在 hero_bag.py 第 33 行就 NameError（阶段506 的
      批量路径修复把 `sys.path.insert(0, _SRV506)` 插到了 `_SRV506` 定义之前），
      dispatch 捕获异常返回 None，客户端拿不到 10490 ⇒ 点扩充毫无反应。
      hero_bag 已重写（不再有那个 shim），这里补上三件事：

        ① 写存档（hero_bag.enlarge 内部走 state.set_hero_bag_capacity）
        ② 回 10490 带**新容量**（客户端 handler 直接赋值 m_CharactorHeroListLimit）
        ③ 额外推 20174 —— 客户端 20174 的 handler 与 10490 **同一份实现**
           （HeroData proto#298 / HeroDataEx_CharactorMain proto#24 都是
            「赋值 + Broadcast(Charactor_BuyHeroBagSuccess)」），
           推它只是让别处（兽栏面板）也刷新，不是必需。
           实测不发也不影响英雄仓库 UI，所以默认**不推**，省一条流量。
    """
    import hero_bag
    n = _int(_top(ctx.get("cs")), 0, 0) or 10
    new, old = hero_bag.enlarge(n)
    return (proto2.enc_wrap(10490, {"iHeroBagCapacity": int(new)}),
            "Hero_EnlargeBag_SC(%d->%d, 上限%d)" % (old, new, hero_bag.MAX_CAPACITY))


def h_hero_get_camp_reward(ctx):
    """10493: claim reached illustrated-book attribute reward events.

    The real 1.6.39 client sends ``vIds`` as a vector of event ids, such as
    ``[102001, 102002, 102003]`` for the first three Nightmare Council tiers.
    The 10494 response echoes only newly accepted ids; HeroData appends them to
    ``m_CampHeroPerfectReward`` and immediately recalculates hero power.
    """
    import hero_handbook

    top = _top(ctx.get("cs"))
    requested_ids = _ints(top, 0)
    if requested_ids:
        event_ids, newly_claimed_ids = (
            hero_handbook.claim_camp_reward_events_with_ack(requested_ids))
    else:
        # Compatibility with older captures that carried a scalar faction id
        # or omitted the mismatched field entirely.
        faction_id = _int(top, 0, 0)
        event_ids = hero_handbook.claim_camp_rewards(faction_id)
        newly_claimed_ids = event_ids

    if newly_claimed_ids and isinstance(ctx, dict):
        # The client handles 10494 by calling RefreshInitHeroPower() for every
        # hero.  That local calculation does not include all server-side
        # equipment/artifact increments and can temporarily replace iPower
        # with a much smaller value.  Queue every authoritative hero row so
        # post_push sends 20008 after 10494 and immediately restores the
        # complete power values.  Do not pre-push this operation: the 10494
        # handler would simply overwrite the rows again.
        box = ctx.setdefault("hero_push", {})
        hero_ids = box.setdefault("heroIds", [])
        # A live test account can contain thousands of heroes. Rebuilding and
        # pushing every CmdHeroData row after one faction reward blocks the
        # request long enough for the client reward callback to remain in its
        # spinner. Restrict the refresh to heroes belonging to the factions
        # represented by the newly accepted event ids; unrelated heroes cannot
        # gain this collection bonus.
        import hero_cfg
        event_factions = {
            int(faction_id)
            for faction_id, rows in hero_handbook.faction_collect_rewards().items()
            if any(int(event_id) == int(accepted)
                   for accepted, _need in rows
                   for event_id in newly_claimed_ids)
        }
        known_ids = set(hero_ids)
        for hero in gamedata.heroes():
            hero_id = int((hero or {}).get("iHeroId") or 0)
            base_id = int((hero or {}).get("iBaseId") or 0)
            factions = set(hero_cfg.hero_factions(base_id))
            if (hero_id > 0 and hero_id not in known_ids
                    and (not event_factions or factions.intersection(event_factions))):
                hero_ids.append(hero_id)
                known_ids.add(hero_id)
    return (proto2.enc_wrap(10494, {"vIds": event_ids}),
            "Hero_GetCampReward_SC(requested=%s events=%s)"
            % (requested_ids, event_ids))


# ---------------------------------------------------------------- 任务
# ★ 阶段469：任务链改用**客户端真实配置**里的任务，不再自造 id。
#
# 【为什么必须换】
#   旧版自造 questId = 1..5。客户端拿 id 去查 `CData_Quest` 查不到，
#   于是每一条都刷一行错误日志（实机 Flog 实测）：
#       [Error]-获取CData_Quest表格配置失败，请找策划：孙景轩，主鍵 = 1
#       …主鍵 = 2 / 3 / 4 / 5 / 6
#   而且面板上的标题也拿不到（客户端是按 id 查自己的表渲染标题的）。
#
# 【真值长什么样】
#   `CData_Quest` 里有一批 `m_QuestType=6`（第 9 章之后是 9）的任务，
#   标题形如「通关战役关卡X-Y」，正好与 `Stage.m_mStageIdDesc`（"N{X}-{Y}"）
#   一一对应 —— 这就是官方的"通关某关"任务链。实测能精确配上 30 条，例如：
#       61098 「通关战役关卡2-7」  -> 关卡 1002007 (N2-7)
#       61309 「通关战役关卡4-1」  -> 关卡 1004001 (N4-1)
#       90480 「通关战役关卡10-15」-> 关卡 1011015 (N10-15)
#
# 【仍然是我们自定的部分（诚实标注）】
#   奖励**数量**。任务的奖励挂在客户端的另一张表（不在本次导出的 23 张里），
#   所以金额按章节线性给（第 N 章金币 100N+(50×关序)、钻石 1+N）。
#   id / 标题 / 目标关卡三者都是配置真值。
def _build_main_quests(limit=12):
    import re as _re
    try:
        qi = cfg469.idx("Quest")
        si = cfg469.idx("Stage")
    except Exception:  # noqa: BLE001
        return []
    # 关卡名("N1-2") -> stageId
    desc2sid = {}
    for r in cfg469.rows("Stage"):
        j = si.get("m_mStageIdDesc", -1)
        k = si.get("m_StageId", -1)
        if j < 0 or k < 0 or j >= len(r) or k >= len(r):
            continue
        d = r[j]
        if isinstance(d, str) and d.startswith("N"):
            try:
                desc2sid[d] = int(r[k])
            except (TypeError, ValueError):
                pass
    main_ids = set(cfg469.stage_ids())
    pat = _re.compile(r"^通关战役关卡(\d+)-(\d+)$")
    cand = []
    for r in cfg469.rows("Quest"):
        jt = qi.get("m_mQuestTitle", -1)
        ji = qi.get("m_ID", -1)
        if jt < 0 or ji < 0 or jt >= len(r) or ji >= len(r):
            continue
        title = r[jt]
        if not isinstance(title, str):
            continue
        m = pat.match(title.strip())
        if not m:
            continue
        sid = desc2sid.get("N%s-%s" % (m.group(1), m.group(2)))
        if sid is None or sid not in main_ids:
            continue
        try:
            qid = int(r[ji])
        except (TypeError, ValueError):
            continue
        cand.append((sid, qid, title.strip(), int(m.group(1)), int(m.group(2))))
    cand.sort()
    out, seen = [], set()
    for sid, qid, title, chap, k in cand:
        if sid in seen:
            continue
        seen.add(sid)
        out.append((qid, title, sid,
                    [(cfg469.GOLD, 100 * chap + 50 * k),
                     (cfg469.DIAMOND, 1 + chap)]))
        if len(out) >= int(limit):
            break
    return out


# 表读不到时回落到旧的自造链（仍用真实物品 id）。
_FALLBACK_QUESTS = [
    (1, "通关 N1-2", 1001002, [(cfg469.GOLD, 100), (cfg469.DIAMOND, 1)]),
    (2, "通关 N1-3", 1001003, [(cfg469.GOLD, 150), (cfg469.DIAMOND, 1)]),
    (3, "通关 N1-4", 1001004, [(cfg469.GOLD, 200), (cfg469.DIAMOND, 2)]),
    (4, "通关 N1-5", 1001005, [(cfg469.GOLD, 250), (cfg469.ENERGY, 2)]),
    (5, "通关 N1-6", 1001006, [(cfg469.GOLD, 300), (cfg469.HERO_EXP_POTION, 3)]),
]

MAIN_QUESTS = _build_main_quests(9999) or _FALLBACK_QUESTS


def quest_states():
    """按当前关卡进度算出每个任务应处的状态。

    ★ 一个英雄任务链的关键点：状态是**算出来的**，不是存下来的。
      存档只记 claimed（是否已领奖），其余全靠关卡星级现场推导 ——
      这样即使玩家用别的途径改了关卡进度，任务状态也自动跟上。
    """
    scores = gamedata.stage_scores()
    qs = gamedata.quests()
    out = []
    for idx, (qid, desc, sid, reward) in enumerate(MAIN_QUESTS):
        rec = qs.get(str(qid)) or {}
        if rec.get("claimed"):
            st = builders.QUEST_CLAIMED
        elif int(scores.get(str(sid), 0)) > 0:
            st = builders.QUEST_DONE
        else:
            # 前一关通了才能做这一条（引导链）
            prev = MAIN_QUESTS[idx - 1] if idx > 0 else None
            unlocked = (prev is None) or (int(scores.get(str(prev[2]), 0)) > 0)
            st = builders.QUEST_DOING if unlocked else builders.QUEST_LOCKED
        gamedata.set_quest(qid, st)      # 同步存档，供 10503 判定
        out.append((qid, st, 0))
    return out


def score_of(state_val):
    return int(state_val or 0)


def h_quest_list(ctx):
    rows = quest_states()
    qs = [builders.quest(qid, st, step) for qid, st, step in rows]
    return (builders.quest_list_sc(qs), "Quest_GetList_SC(%d)" % len(qs))


def h_quest_take(ctx):
    qid = _int(_top(ctx.get("cs")), 0, 0)
    rows = dict((q, (st, sp)) for q, st, sp in quest_states())
    st = rows.get(qid, (builders.QUEST_LOCKED, 0))[0]
    if st != builders.QUEST_DONE:
        return (builders.quest_take_sc(qid, []),
                "Quest_TakeReward_SC(q%d 不可领 st=%d)" % (qid, st))
    gamedata.claim_quest(qid)
    reward = []
    # ⚠️ 这里不能用 `for _, _, sid, rw in MAIN_QUESTS` 再比 `_ == qid`：
    #    元组解包后 `_` 是**元组**不是 questId，比较永远为假，
    #    结果「claimed 记了但奖励 0 项」（阶段468 实机日志抓到的）。
    for item in MAIN_QUESTS:
        if item[0] == qid:
            reward = item[3]
            reward = item_handlers.resolve_material_choice_pairs(reward)
            for iid, num in reward:
                gamedata.add_item(iid, num)
            break
    return (builders.quest_take_sc(qid, [builders.item(i, n) for i, n in reward]),
            "Quest_TakeReward_SC(q%d +%d 项)" % (qid, len(reward)))


# ---------------------------------------------------------------- 关卡
def _stage_row(sid, with_scores=True):
    """构造 10602/20275 的一行 `CmdStageData`。

    ★ 阶段503：把「怎么算一行」抽成一处。
      抽出来的直接原因：**困难/专家档的关卡从来没有 vFinishedCondition**。
      旧代码只有主线那一段算了条件，副本段还写着「StageStarConditions 里没有它们」
      —— 那句话只对副本关成立。实测（`_gm/_probe_raid_cond.py`）困难 135 关、
      专家 126 关的 `m_StarCondition` **全都在表里**（0 处缺失），
      所以它们跟普通主线一样需要点亮，否则进关卡详情那三行星级条件是永远灰的。

    ★ 为什么 `vFinishedCondition` 不是「星数」：
      客户端算法（lua @0x11d0ab5 三处同构）是
          for cid in m_StarCondition: star += StageStarConditions[cid].m_StarCount
      也就是说 **星数是客户端自己按条件表算的**，服务端只负责说「哪几条达成了」。
      所以困难档（条件 21+2+5）写 3 星必须给 `[21,2,5]`，
      只给 `[21]` 的话客户端算出来是 1 星 —— 存档写 3 星、界面显示 1 星。
    """
    sc = int(gamedata.stage_score(sid)) if with_scores else 0
    record = gamedata.auto_challenge_record(sid)
    # Native replay cache lookup uses both stage ID and fight UID. Never reset
    # an earned recording to the legacy no-record sentinel on a stage refresh.
    fight_uid = int(record.get("fight_uid") or SWEEP_AUTOFIGHT_UID)
    d = {"iStageId": int(sid), "bCanAutoChallenge": 1, "bSweepValid": 1,
         "iAutoChallengeFightUid": fight_uid}
    # ★★ [阶段509 ★ 修复「副本自动扫荡不行」的补丁③-前段] ★★
    #   `CmdStageData.tag13 iKillMonsterNum` 以前**从来没下发过**
    #   （全项目只在 10606 的应答里出现）。而客户端
    #   `StageData.CheckResourceStageCanSweep`（proto#242）对 Exp/Gold 资源本的
    #   第一条判据就是 `if stageData.m_iKillMonsterNum < Σ StageWave.m_MonsterNum
    #   then return false end` —— nil 参与 `<` 在 Lua 5.3 直接抛错（被 xpcall 吞掉）。
    #   注：这一条只影响按钮**灰不灰**，不影响「点下去有没有反应」（那是补丁②）。
    #   两个都得修，少一个用户看到的仍然是"不行"。
    try:
        import sweep_fields
        d.update(sweep_fields.row_fields(sid))
    except Exception as e:                              # noqa: BLE001
        print("[stage] 扫荡字段并入失败 stage=%d: %r" % (sid, e))
    import basic_pvp
    if basic_pvp.is_replay_stage(sid):
        record = basic_pvp.replay_record(sid)
        d["iAutoChallengeFightUid"] = proto2.force0(int(record.get("fight_uid") or 0))
        d["bCanAutoChallenge"] = proto2.force0(1 if record else 0)
        d["bSweepValid"] = proto2.force0(0)
    import mainline_trial
    if mainline_trial.is_trial(sid):
        d['iAutoChallengeFightUid'] = proto2.force0(0)
        d['bCanAutoChallenge'] = proto2.force0(0)
        d['bSweepValid'] = proto2.force0(0)
    if sc:
        d["iScore"] = sc
    try:
        cond = cfg469.achieved_conditions(stage_alias.resolve_progress_id(sid), sc)
    except Exception:  # noqa: BLE001
        cond = []
    if cond:
        d["vFinishedCondition"] = cond
    branch = branch_rewards.rows(sid)
    if branch:
        d["vBranchReward"] = branch
    d.update(stage_dominance.row_fields(sid))
    import expedition_replay
    if expedition_replay.family_stages(expedition_replay.slot(sid)):
        recorded = bool(record.get('frame_infos'))
        d['bCanAutoChallenge'] = proto2.force0(1 if recorded else 0)
        d['bSweepValid'] = proto2.force0(0)
        d['iAutoChallengeFightUid'] = proto2.force0(int(record.get('fight_uid') or 0) if recorded else 0)
    return d


def stage_rows(with_scores=True):
    """统一下发的地关列表行。

    ★ 第一关必须常驻是「3 星已通关」——它在**每次构造**时强制补齐，
      不依赖存档里有没有这一条。原因见 gamedata 的「第一关常驻跳过」注释：
      1001001 是引导关，服务端复现不了引导英雄，不跳过就一进战役卡死。
      10602（应答）与 20275（推送）都走这个函数，保证两条链路一致。

    ★ A2（星级条件）：每行带 `vFinishedCondition`。
      客户端 UI 的用法（lua_dec.bin @29895862 / @33212790 反编译）：
          stageCfg  = GetStageCfg(stageId)
          reach     = GetFinishedCondition(stageId)      -- 就是本字段
          for i = 1, math.min(#stageCfg.m_StarCondition, #reach) do
              cid  = stageCfg.m_StarCondition[i]          -- 配置说展示哪几条
              text = StageStarConditionsDesMatchReplace(cid)  -- 拿描述
              亮/灰 = table.indexof(reach, cid)
          end
      → 「展示哪几条」由**客户端配置**（CData_Stage.m_StarCondition）决定，
        「哪几条已达成」由**服务端本字段**决定。
        所以这里下发的是 achieved_conditions()（按存档星级算出的达成集），
        空存档就是空列表，三星通关后自然变满，面板逐条点亮。
    """
    if gamedata.skip_stage1_enabled():
        gamedata.ensure_stage1()
    ids = stage_ids()
    import pirate_activity
    if pirate_activity.active():
        ids = list(dict.fromkeys([*ids, *pirate_activity.STAGES]))
    rows = []
    for sid in ids:
        # ★ 阶段477：主线可兼容读取剧情进度；剧情关只读自身。
        #   客户端点 N1-6 时发上来的是**剧情关** 1001061 的 id，
        #   若这里只查 1001006 的原始 key，就永远是 0 →
        #   界面一直显示「N1-6 未通关」→ N1-7 锁死（这就是「只能打到 N1-6」的真因）。
        rows.append(_stage_row(sid, with_scores))

    # ★★ [阶段500 ★ 客户第 4/5 项的第二层根因] ★★
    #   `stage_ids()` 只给**主线**（Chapter.m_ChapterTypeId == 10，152 关）。
    #   而装备本（章节 3001/3002/3003 普通、3011/3012/3013 大秘境轮换，
    #   共 24+24+24+13+13+13 = 111 关）**一个都不在里面**。
    #
    #   ⇒ 后果链条（这是「获取装备」做不成的真正原因，比缺一张掉落表严重）：
    #        10602 不带这些关
    #          -> 客户端 `m_StageDatas` 里没有它们
    #          -> `IsStagePass(4006001)` 永远 false
    #          -> 下一关的 `m_PreStageId` 判定过不去
    #          -> **整个装备本链是锁死的，连点都点不进去**
    #
    #   所以这里必须把「副本关」也下发。判据不用硬编码章节号：
    #     读 `RaidType`（13 行）→ `m_SubEntry` → `RaidSubEntry.m_RelationChapterID`，
    #     那就是客户端「副本入口」实际指向的章节集合。
    #     （实测其中包含 2001/2003/2002/2004 资源本、3001~3003 装备本、
    #       3011~3013 大秘境、9001/9101~9108 阵营试炼、4001 等）
    #
    #   ★ 只加「关卡行」，不加「星级/解锁」语义：`iScore` 仍读存档，
    #     没打过的就是没打过 —— 这不会白送进度，只是让这些关**出现在列表里**，
    #     客户端才能按 m_PreStageId 正常判解锁。
    #   `WOR_RAID_STAGES=0` 可关掉（回到阶段499 行为）。
    if os.environ.get("WOR_RAID_STAGES", "1") != "0":
        have = {int(r["iStageId"]) for r in rows}
        for sid in raid_stage_ids():
            if sid in have:
                continue
            # ★ 阶段503：副本关也走 _stage_row —— 前提是它的条件真在表里。
            #   旧注释说「StageStarConditions 里没有副本关的条件」，实测**说反了**：
            #   584 个副本关的 m_StarCondition 全部能在表里查到（0 处缺失）。
            #   真正常年空着的是「没人给它们算」，不是「查不到」。
            #   achieved_conditions 对查不到的 id 会自然跳过（只点亮表里有的），
            #   所以这里不需要额外分支 —— 有配置就点亮，没有就是空列表。
            rows.append(_stage_row(sid, with_scores))

    # ★★ [阶段502] 补齐「困难/精英/虚空裂隙/堕天孪骸」等章节的关卡 ★★
    #
    # 【为什么它们必须先下发，才谈得上"能不能玩"】
    #   客户实机报了四件事，三个是同一个根因：**这些关在 10602 里根本不存在**。
    #
    #     ① 公会战灰着 +「通关H5-14开启」
    #        → `UnionConfig.iUnionBattlePlayerStageLimit = 1105014`
    #          1105014 属困难章节 1105（ChapterTypeId=11），135 关一关没下发
    #          ⇒ 客户端 `IsStagePass(1105014)` 永远 false ⇒ 入口永远锁
    #     ③ 英雄「堕天孪骸」进战斗几秒就自动胜利
    #        → 4601001（章节 4601, type=46）4 关没下发，客户端拿不到 stage 配置，
    #          10603 与 10605 之间只隔 6.3 秒（日志实证），等于没打就结算三星
    #     ④ 虚空裂隙序章1 点不进 / 序章2 锁
    #        → 章节 5001~5007（type=500）164 关没下发
    #
    # 【为什么不把剩下 1188 关全发】
    #   全表 2353 关，已发 736。全发 = 10602 从 9KB 涨到约 29KB。
    #   阶段500 有过实证：10602 从 3KB 涨到 15KB 时客户端明显变慢。
    #   剩下的多是「测试文本」「好友切磋」「竞猜玩法」「国服跨服PVP占位」——
    #   本服没有对应玩法，发下去只会在列表里画空壳入口。
    #   所以按**章节类型白名单**补 629 关（约 +7.7KB），清单与理由在 stage_extra.py。
    #
    #   ★ 同样只加「关卡行」：`iScore` 仍读存档，不白送进度。
    #   `WOR_STAGE_EXTRA=0` 关闭；`WOR_STAGE_EXTRA_TYPES=11,500` 只补其中几类。
    if os.environ.get("WOR_STAGE_EXTRA", "1") != "0":
        try:
            import stage_extra
            have2 = {int(r["iStageId"]) for r in rows}
            for sid in stage_extra.extra_stage_ids():
                if sid in have2:
                    continue
                # ★ 阶段503：困难(1101~1110)/专家(1201~1210) 的关卡必须带 vFinishedCondition。
                #   实测它们的 m_StarCondition 全在表里（困难 135/135、专家 126/126），
                #   而困难档的条件结构与普通不同（21+2+5 vs 1+2+20）——
                #   客户端按条件查 m_StarCount 求和得星数，缺一条就少一颗星。
                rows.append(_stage_row(sid, with_scores))
        except Exception as e:  # noqa: BLE001
            print("[stage_rows] 阶段502 补关失败（只发主线+副本）: %r" % (e,))

    # BossRush 的首领关（5101005 等）由 bossbook 专用结算接管，但每个首领
    # 前面的 1-4 关仍是普通 Stage 链。以前只注册了专用首领关，训练链没有
    # 进入 10602/20275，客户端因此无法用上一关星级解锁下一个节点。
    # 只从 BossRushBase 的真实章节反查 Stage，不把其它 type=600 测试章节发给客户端。
    if os.environ.get("WOR_BOSSBOOK_STAGES", "1") != "0":
        try:
            import gallery_bossrush
            have_boss = {int(row["iStageId"]) for row in rows}
            chapters = {
                int(entry.get("m_ChapterID") or 0)
                for entry in gallery_bossrush.bossrush_base().values()
                if int(entry.get("m_ChapterID") or 0) > 0
            }
            boss_ids = []
            for chapter_id in sorted(chapters):
                for sid in cfg469.stages_of_chapter(chapter_id):
                    if sid not in have_boss:
                        rows.append(_stage_row(sid, with_scores))
                        have_boss.add(sid)
                        boss_ids.append(sid)
            if boss_ids:
                print("[stage_rows] BossRush 训练链补下发 %d 关（章节 %s）"
                      % (len(boss_ids), sorted(chapters)))
        except Exception as e:  # noqa: BLE001
            print("[stage_rows] BossRush 训练链补关失败（忽略）: %r" % (e,))

    # Expedition chapter 8301 is neither a campaign chapter nor a RaidType
    # entry. Expose its six tutorial stages after N7-9, then the remaining
    # stages only after all six tutorials are complete.
    try:
        import feature_gates
        if feature_gates.expedition_entry_open():
            expedition_ids = feature_gates.expedition_stage_ids()
            visible_ids = (expedition_ids if feature_gates.expedition_open()
                           else expedition_ids &
                           feature_gates.EXPEDITION_TRAINING_STAGE_IDS)
            have = {int(row["iStageId"]) for row in rows}
            for sid in sorted(visible_ids - have):
                rows.append(_stage_row(sid, with_scores))
    except Exception as e:  # noqa: BLE001
        print("[stage_rows] 远征关卡状态读取失败: %r" % (e,))

    # ★★ [阶段503] 「有进度就必须下发」兜底 ★★
    #
    # 【为什么需要】
    #   上面三段（主线 / 副本 / stage_extra 白名单）都是**按配置静态**决定下发谁。
    #   而 GM 面板可以往存档里写任意关卡星级 —— 一旦写了某关、那关又不在上面三段里，
    #   存档里就有进度、客户端却连这关都不认识：玩家看不到、点不进，GM 还以为改成功了。
    #
    #   `stage_extra` 的 `WOR_STAGE_EXTRA_TYPES=11,500` 之类开关更容易造成这种「半开」：
    #   关掉白名单会让已写的进度变成孤儿。所以这里按**存档反查**补齐：
    #   只要存档里这关星级 > 0，就一定出现在 10602 里。
    #
    #   ★ 判据用存档原 key，不用 `gamedata.stage_score()`：
    #     stage_score 会把剧情关别名组展开成主线关，用它反查等于「打了一关就下发同组全部」，
    #     语义过宽。这里要的是「确实有人写过这一关」。
    #   ★ 剧情关也要下发：方向性写入修复后，存档里出现剧情 id 就表示它确实完成。
    #     battleend 引导里的 NodeQuery 会按剧情 id 查询（N1-6 是 1001061），
    #     若登录/结算列表缺这一行，引导会停在查询节点。
    #   ★ 上限：只补存档里真有进度的（正常档几十条），不会把 10602 撑大。
    if with_scores and os.environ.get("WOR_STAGE_GM_PROGRESS", "1") != "0":
        try:
            have3 = {int(r["iStageId"]) for r in rows}
            extra = 0
            skipped_story = 0
            for k, v in (gamedata.doc().get("stages") or {}).items():
                try:
                    sid = int(k)
                    sc = int(v or 0)
                except (TypeError, ValueError):
                    continue
                if sc <= 0 or sid in have3:
                    continue
                if cfg469.stage(sid) is None:
                    continue          # 配置里没有这一关，发了客户端也查不到
                rows.append(_stage_row(sid, with_scores))
                try:
                    if stage_alias.affiliate_of(sid):
                        skipped_story += 1
                except Exception:  # noqa: BLE001
                    pass
                extra += 1
            if extra or skipped_story:
                print("[stage_rows] 按存档补下发 %d 关（有进度但不在静态清单里）"
                      "%s" % (extra, "，其中剧情关 %d 个" % skipped_story
                              if skipped_story else ""))
        except Exception as e:  # noqa: BLE001
            print("[stage_rows] 按存档补下发失败（忽略）: %r" % (e,))
    # Arena replay metadata is not a stage-clear score.  It must be included
    # even when the stage has no ordinary campaign progress to discover.
    import basic_pvp
    have = {int(row["iStageId"]) for row in rows}
    rows.extend(_stage_row(sid, with_scores) for sid in basic_pvp.stage_ids() if sid not in have)
    return rows


# ---------------------------------------------------------------- 副本关卡
_RAID_IDS = {"v": None}


def raid_stage_ids():
    """副本类关卡 id（装备本 / 资源本 / 大秘境 / 阵营试炼…），按章节+关卡排序。

    来源全部是配置真值，不硬编码：
        RaidSubEntry.m_RelationChapterID  ->  对应章节的全部关卡
        RaidSubEntry.m_RelationStageID    ->  个别直接点名的关卡
        （例如 301/302 把资源本挂在一串主线关后面：[1002006, 1003007, …]）

    ★★ 只收 `m_RelationChapterID`，**不收 `m_RelationStageID` 里那些主线关** ★★
      实测：`m_RelationStageID` 里是 `1002006 / 1104004` 这种**主线关 id**，
      它们是「资源本解锁挂在哪个主线关之后」的引用，**不是副本关本身**。
      第一版把 593 个 id 全下发，等于把 `10602` 从 152 行撑到 745 行、
      报文从 ~3KB 涨到 ~15KB —— 而其中 400 多个是重复下发的主线关。
      正确口径：只发「这些副本章节自己的关卡」= 111 个（装备本 3×24 + 大秘境 3×13 +
      资源本 4×17/24 + 阵营试炼 9×18 + 其余零星）。

    ★ 缓存：三张表在进程生命周期内不变，而 10602 每次登录 + 20275 每次结算
      都会调本函数 —— 不缓存等于每次重扫 2353 行 Stage。
    """
    if _RAID_IDS["v"] is not None:
        return _RAID_IDS["v"]
    out = set()
    chapters = set()
    try:
        import union_cfg
        for d in union_cfg.dicts("RaidSubEntry"):
            ch = d.get("m_RelationChapterID")
            try:
                ch = int(ch or 0)
            except (TypeError, ValueError):
                ch = 0
            if ch > 0:
                chapters.add(ch)
        if chapters:
            hdr = cfg469.hdr("Stage")
            i_ch = hdr.index("m_ChapterId")
            for r in cfg469.rows("Stage"):
                if r[i_ch] in chapters:
                    out.add(int(r[0]))
    except Exception as e:  # noqa: BLE001
        print("[raid_stage_ids] 副本关解析失败（只发主线）: %r" % (e,))
    # 去掉主线关（已在 stage_ids() 里），避免重复下发
    try:
        main = set(int(x) for x in stage_ids())
        out -= main
    except Exception:  # noqa: BLE001
        pass
    out = sorted(out)
    _RAID_IDS["v"] = out
    if out:
        print("[raid_stage_ids] 副本关 %d 个（章节 %s）"
              % (len(out), sorted(chapters)))
    return out


_CHAPTER_SCORE_REWARD_CFG = {}


def _chapter_score_reward_cfg(chapter_id):
    """Return {required_score: [(item_id, count)]} from official tables."""
    chapter_id = int(chapter_id or 0)
    if chapter_id in _CHAPTER_SCORE_REWARD_CFG:
        return _CHAPTER_SCORE_REWARD_CFG[chapter_id]

    out = {}
    for drop_group_id, required_score in cfg469.chapter_star_chests(chapter_id):
        out[required_score] = list(cfg469.drop_group_by_id(drop_group_id))

    _CHAPTER_SCORE_REWARD_CFG[chapter_id] = out
    return out


def _chapter_score_reward_records():
    """Return the persisted chapter -> claimed score-threshold mapping.

    The old save format stored ``{chapter: 1}`` after granting all four
    rewards for that chapter at once. Treat those entries as all thresholds
    claimed so an upgraded save cannot receive the same rewards again.
    """
    data = gamedata.doc()
    saved = data.setdefault("chapter_score_reward", {})
    if not isinstance(saved, dict):
        saved = {}
        data["chapter_score_reward"] = saved

    changed = False
    normalized = {}
    for key, value in list(saved.items()):
        try:
            chapter_id = int(key)
        except (TypeError, ValueError):
            changed = True
            continue

        allowed = sorted(_chapter_score_reward_cfg(chapter_id))
        if isinstance(value, list):
            candidates = value
        elif isinstance(value, dict):
            candidates = [k for k, claimed in value.items() if claimed]
            changed = True
        elif value:
            candidates = allowed
            changed = True
        else:
            candidates = []
            changed = True

        claimed = []
        for candidate in candidates:
            try:
                score = int(candidate)
            except (TypeError, ValueError):
                changed = True
                continue
            if score in allowed and score not in claimed:
                claimed.append(score)
            else:
                changed = True
        claimed.sort()
        normalized[str(chapter_id)] = claimed
        if value != claimed:
            changed = True

    if changed:
        data["chapter_score_reward"] = normalized
        gamedata.flush()
    return {int(chapter_id): list(scores)
            for chapter_id, scores in normalized.items() if scores}


def _chapter_total_score(chapter_id):
    total = 0
    for stage_id in cfg469.stages_of_chapter(int(chapter_id or 0)):
        total += min(3, max(0, int(gamedata.stage_score(stage_id) or 0)))
    return total


def h_stage_list(ctx):
    rows = stage_rows()
    records = _chapter_score_reward_records()
    import trial_star_rewards
    import mainline_trial
    body = proto2.enc_wrap(10602, {
        "vStageList": rows,
        "mChapterTotalScoreRewardRecord": records,
        "mChapterTypeTotalScoreRewardRecord": trial_star_rewards.records(),
        "uiMainStoryExtendUnlockTs": proto2.force0(mainline_trial.unlock_timestamp()),
    })
    n_pass = sum(1 for r in rows if r.get("iScore"))
    return (body, "Stage_GetList_SC(%d 关 已通%d)" % (len(rows), n_pass))


def _apply_team_battle_context(fights, team, role_uid):
    """Apply saved squad/lord positions and build the dedicated lord maps.

    CmdHeroFight only identifies which formation slot is the lord.  The actual
    faction skill is carried separately by CmdStartChallengeInfo.mmLordSkill;
    putting it in vSkills would apply it as a per-hero passive and can stack it
    twice.  The inner map is squad id -> skill id/level, while the outer map is
    keyed by the role uid (matching the protocol's map:10,map:8,8 shape).
    Skill ids here are HeroFactionKingSkill groups, not expanded Skill ids.
    """
    by_hero = {}
    for member in team or []:
        if not member:
            continue
        try:
            if isinstance(member, dict):
                hero_id = int(member.get("iHeroId") or 0)
                squad_id = max(1, int(member.get("iSquadId") or 1))
                lord_position = max(0, int(member.get("iLordPosition") or 0))
            else:
                hero_id = int(member[0])
                squad_id = max(1, int(member[1])) if len(member) > 1 else 1
                lord_position = max(0, int(member[2])) if len(member) > 2 else 0
        except (IndexError, KeyError, TypeError, ValueError):
            continue
        if hero_id <= 0:
            continue
        by_hero[hero_id] = (squad_id, lord_position)

    lord_skills = {}
    lord_levels = {}
    for fight in fights or []:
        hero_id = int(fight.get("iHeroId") or 0)
        squad_id, lord_position = by_hero.get(hero_id, (1, 0))
        base_id = int(fight.get("iBaseId") or 0)
        skill_id = 0
        skill_level = 0
        if lord_position > 0 and hero_cfg.hero_lord_faction(base_id) > 0:
            skill_level = hero_cfg.hero_lord_skill_level(
                base_id, fight.get("iAwakeningFlag", 0))
            skill_id = hero_cfg.hero_lord_skill(base_id, level=skill_level)
        if skill_id > 0 and squad_id not in lord_skills:
            fight["iLordPosition"] = lord_position
            lord_skills[squad_id] = skill_id
            lord_levels[squad_id] = skill_level
        else:
            # Invalid/non-lord markers must not activate a phantom formation.
            fight["iLordPosition"] = 0
        fight["iSquadId"] = squad_id

    uid = int(role_uid or 0)
    # 客户报「领主技能只有一个、永远是闪电锤」时，看这一行就够：
    #   有 lord_skills = 客户端收到的是这几组技能；
    #   空 = 队伍里没有标记领主（iLordPosition=0），客户端退回默认技能。
    try:
        import os as _os
        if _os.environ.get("WOR_LOG_LORD", "1") == "1":
            _mark = [(f.get("iHeroId"), f.get("iBaseId"),
                      f.get("iSquadId"), f.get("iLordPosition")) for f in (fights or [])]
            print("[lord] 队伍 %s => 技能 %s%s"
                  % (_mark or "空", lord_skills or "无（客户端会用默认技能）",
                     (" 等级 %s" % lord_levels) if lord_levels else ""),
                  flush=True)
    except Exception:                                    # noqa: BLE001
        pass
    if uid > 0 and lord_skills:
        return {uid: lord_skills}, {uid: lord_levels}
    return {}, {}


def _auto_replay_team(stage_id):
    """Resolve the replay formation, independent of the current team slot."""
    record = gamedata.auto_challenge_record(stage_id)
    import basic_pvp
    if basic_pvp.is_replay_stage(stage_id):
        record = basic_pvp.replay_record(stage_id)
    if not record.get('frame_infos'):
        return 0, []
    members = []
    for row in record.get('fight_heroes') or []:
        if isinstance(row, dict):
            member = [int(row.get('iHeroId') or 0),
                      int(row.get('iSquadId') or 1),
                      int(row.get('iLordPosition') or 0)]
        elif isinstance(row, (list, tuple)) and row:
            member = [int(row[0]), int(row[1]) if len(row) > 1 else 1,
                      int(row[2]) if len(row) > 2 else 0]
        else:
            continue
        if member[0] > 0 and all(member[0] != old[0] for old in members):
            members.append(member)
    if not members:
        members = [[int(hid), 1, 0] for hid in record.get('hero_ids') or []
                   if int(hid) > 0]
    return int(record.get('team_id') or 1), members


def _auto_replay_missing(stage_id):
    """Whether the requested stage has no saved deployment frames."""
    record = gamedata.auto_challenge_record(stage_id)
    import basic_pvp
    if basic_pvp.is_replay_stage(stage_id):
        record = basic_pvp.replay_record(stage_id)
    return not bool(record.get('frame_infos'))


def _capture_replay_battle(info):
    """Persist issued combat data, never equipment ownership or client stats."""
    role = int(info.get('iRoleUid') or 0)
    return copy.deepcopy({
        'version': 1,
        'heroes': info.get('vHeroFight') or [],
        'lord_skills': (info.get('mmLordSkill') or {}).get(role, {}),
        'lord_levels': (info.get('mmLordSkillLevel') or {}).get(role, {}),
    })


def _replay_battle_snapshot(stage_id, hero_ids, record=None):
    import basic_pvp
    if basic_pvp.is_replay_stage(stage_id):
        return None
    record = gamedata.auto_challenge_record(stage_id) if record is None else record
    saved = record.get('battle_snapshot')
    if not record.get('frame_infos') or not isinstance(saved, dict) or saved.get('version') != 1:
        return None
    try:
        snapshot = copy.deepcopy(saved)
        rows = snapshot['heroes']
        ids = [int(row['iHeroId']) for row in rows]
        if not ids or len(ids) > 40 or len(set(ids)) != len(ids) or ids != list(hero_ids):
            return None
        for row in rows:
            owned = gamedata.hero(row['iHeroId'])
            if not owned or int(owned['iBaseId']) != int(row['iBaseId']) or not row.get('mAttr'):
                return None
            # JSON object keys are strings after reload; wire attribute/skill
            # maps and formation maps require integer keys in memory.
            for key in ('mAttr', 'mSkillLevel'):
                row[key] = {int(k): int(v) for k, v in (row.get(key) or {}).items()}
        for key in ('lord_skills', 'lord_levels'):
            snapshot[key] = {int(k): int(v) for k, v in (snapshot.get(key) or {}).items()}
        return snapshot
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


def _record_replay_battle(record, fight, stage_id, fight_uid=0):
    import basic_pvp
    import expedition_replay
    if basic_pvp.is_replay_stage(stage_id):
        return
    source = int(fight.get('stage') or 0)
    same_stage = source == int(stage_id) or (
        bool(fight.get('expedition_key')) and expedition_replay.slot(source) == int(stage_id))
    if same_stage and (not fight_uid or int(fight.get('uid') or 0) == int(fight_uid)):
        saved = fight.get('battle_snapshot')
        if saved:
            record['battle_snapshot'] = copy.deepcopy(saved)
            record['team_power'] = sum(int(row.get('iPower') or 0) for row in saved['heroes'])
            return
    # A delayed standalone upload can follow an already settled recording.
    # Preserve its issued snapshot only when the exact original UID matches.
    previous = gamedata.auto_challenge_record(stage_id)
    if fight_uid and int(previous.get('fight_uid') or 0) == int(fight_uid) and previous.get('battle_snapshot'):
        record['battle_snapshot'] = copy.deepcopy(previous['battle_snapshot'])
        record['team_power'] = int(previous.get('team_power') or 0)
        for name in ('hero_ids', 'fight_heroes', 'team_id'):
            if name in previous:
                record[name] = copy.deepcopy(previous[name])


def _remember_stage_fight(ctx):
    """Keep issued foreground/background formations separate within a session."""
    fight = ctx.get('fight') or {}
    uid, sid = int(fight.get('uid') or 0), int(fight.get('stage') or 0)
    if uid <= 0 or sid <= 0:
        return
    history = ctx.setdefault('_stage_fight_history', {})
    slots = ctx.setdefault('_stage_fight_slots', {})
    key = '%d:%d' % (sid, int(fight.get('scene') or 0))
    slots.pop(key, None)
    slots[key] = uid
    history[uid] = copy.deepcopy(fight)
    while len(slots) > 64:
        slots.pop(next(iter(slots)))
    # Preserve the latest fight in every stage/lane even after hundreds of
    # background repeats. Retain a bounded tail for delayed finish/save packets.
    pinned = set(slots.values())
    for old in list(history):
        if len(history) <= 128:
            break
        if old not in pinned:
            del history[old]


def _select_stage_fight(ctx, stage_id=0, fight_uid=0, scene=None):
    history = ctx.get('_stage_fight_history') or {}
    sid, uid = int(stage_id or 0), int(fight_uid or 0)
    if uid:
        fight = history.get(uid)
    else:
        slots = ctx.get('_stage_fight_slots') or {}
        fight = history.get(slots.get('%d:%d' % (sid, int(scene or 0))))
    if not fight or (sid and int(fight.get('stage') or 0) != sid):
        return False
    if scene is not None and int(fight.get('scene') or 0) != int(scene):
        return False
    ctx['fight'] = copy.deepcopy(fight)
    return True


def _select_stage_request_fight(ctx, op):
    fields = _top(ctx.get('cs') or b'')
    if op == 10617:
        current = ctx.get('fight') or {}
        sid = _int(fields, 0) or int(current.get('stage') or 0)
        scene = _int(fields, 3, 0 if _int(fields, 0) else int(current.get('scene') or 0))
        _select_stage_fight(ctx, sid, scene=scene)
    elif op == 10605:
        st = _field(fields, 1)
        core = st.value if st is not None and st.typ == T_SBEG else fields
        _select_stage_fight(ctx, _int(core, 0), _int(core, 8), _int(fields, 2))
    elif op == 10613:
        # Tablet uploads may use their shared replay slot rather than the
        # issued stage ID. The UID still identifies the original formation.
        _select_stage_fight(ctx, fight_uid=_int(fields, 1))


def h_stage_start(ctx):
    top = _top(ctx.get("cs"))
    stage_id = _int(top, 0, 0) or 1001001
    import mainline_trial
    if mainline_trial.is_trial(stage_id):
        return mainline_trial.start(ctx, stage_id)
    import feature_gates
    import expedition_battle
    expedition_uid = _int(top, 17, 0)
    scene = _int(top, 11, 0)
    entry_key = "10603:%d:%d:%d" % (int(ctx.get('seq') or 0), stage_id, scene)
    prior_uid = ctx.get('_stage_entry_uids', {}).get(entry_key)
    prior_key_fight = expedition_battle.state()['fights'].get(str(prior_uid)) if expedition_uid else None
    same_key_request = (prior_key_fight and prior_key_fight['key'] == expedition_uid
                        and prior_key_fight['stage'] == stage_id and not prior_key_fight.get('result'))
    gate_error = (None if same_key_request else expedition_battle.denial(stage_id, expedition_uid, scene)
                  if expedition_uid else feature_gates.stage_entry_denial(stage_id))
    if gate_error:
        ctx['response_code'] = 1200
        return (proto2.enc_wrap(10604, {}),
                'StartChallenge_SC(远征关卡锁定: %s)' % gate_error)
    team_id = _int(top, 1, 1) or 1
    hero_ids = _ints(top, 2)
    # 客户端选择的自动战斗次数。此前完全忽略 tag6，且回包固定
    # bAutoFight=0，导致客户端即使选了次数也会被服务端降级成普通战斗。
    auto_fight_num = max(0, _int(top, 6, 0))
    is_auto_fight = auto_fight_num > 0
    # ★ [阶段509] 本场战斗类型（0=Normal / 1=BackGround / 2=Sweep）。
    #   缺失时 `_int` 返回 default=0，与旧行为完全相同。
    scene = _int(top, 11, 0)
    srpg_event = _int(top, 9, 0)
    import srpg_runtime
    if srpg_event and not srpg_runtime.start(stage_id, srpg_event):
        ctx['response_code'] = 1200
        return proto2.enc_wrap(10604, {}), 'SRPG battle entry rejected: invalid event or stage'
    arena_mod = None
    arena_team = None
    try:
        import basic_pvp
        if basic_pvp.is_stage(stage_id):
            # The client sends the selected row in vChooseOpponent.  Keep the
            # server-side UID in sync, then use today's official rank-tier
            # stage (the three modes rotate once per day).
            basic_pvp.select_opponent(top)
            arena_mod = basic_pvp.mode_name()
            stage_id = basic_pvp.stage_for_today()
            saved_stage = basic_pvp.replay_stages(stage_id)[0]
            if is_auto_fight and gamedata.team(saved_stage)[1]:
                team_id = saved_stage
            if not is_auto_fight and _field(top, 2) is not None:
                # Native PVP skips 10403 and sends the edited formation here.
                arena_team = []
                seen = set()
                vector = _field(top, 2)
                for member in vector.value[1] if vector.typ == T_VEC else []:
                    if member.typ != T_SBEG:
                        continue
                    hid = _int(member.value, 0, 0)
                    if not gamedata.hero(hid) or hid in seen:
                        ctx['response_code'] = 1200
                        return proto2.enc_wrap(10604, {}), 'Arena formation contains an unavailable or duplicate hero'
                    seen.add(hid)
                    arena_team.append([hid, max(1, _int(member.value, 1, 1)),
                                       max(0, _int(member.value, 2, 0))])
                if not arena_team:
                    ctx['response_code'] = 1200
                    return proto2.enc_wrap(10604, {}), 'Arena formation is empty'
                team_id = saved_stage
    except Exception as exc:  # noqa: BLE001
        print('[stage] 竞技场每日模式选择失败: %r' % (exc,))
    tutorial_stage1 = (
        stage_id == gamedata.STAGE1
        and bool(gamedata.doc().get("tutorial_mode"))
        and not bool(gamedata.doc().get("skip_stage1"))
    )
    import tower_climb
    tower_level = tower_climb.level_of_stage(stage_id)
    tower_place = []
    battle_team = []
    replay_team_id, replay_team = _auto_replay_team(stage_id) if is_auto_fight else (0, [])
    replay_snapshot = None
    auto_replay_missing = is_auto_fight and _auto_replay_missing(stage_id)
    if expedition_uid and auto_replay_missing:
        ctx['response_code'] = 1200
        return proto2.enc_wrap(10604, {}), 'Tablet auto replay missing; save a manual deployment recording first'
    if tower_level:
        # Tide sends only the stage after 21807 saves its independent placement.
        # Both the hero roster and mEmbattleData must describe that placement.
        seen = set()
        for row in tower_climb.place_list(tower_climb.climb()):
            hid = row["iHeroId"]
            if hid not in seen and gamedata.hero(hid):
                seen.add(hid)
                tower_place.append(row)
        hero_ids = [row["iHeroId"] for row in tower_place]
        battle_team = [[row["iHeroId"], row.get("iSquadId", 1),
                        row.get("iLordPosition", 0)] for row in tower_place]
        fights = gamedata.hero_fights(hero_ids)
    elif tutorial_stage1:
        # Stage.json 的第一关只预置 2015。它使用独立临时 UID，仅存在于本场
        # 战斗回包中，不写英雄仓库或队伍；通关后仍由首通奖励发放正式 2001。
        tutorial_hero_uid = 900001
        hero_ids = [tutorial_hero_uid]
        fights = [{
            "iHeroId": tutorial_hero_uid,
            "iBaseId": 2015,
            "iLevel": 1,
            "iStarLevel": 1,
            "mAttr": battle_attr.attrs_for(2015, 1, 1),
            "iSquadId": 1,
            "iLordPosition": 0,
            "iPower": battle_attr.power_for(2015, 1, 1),
            "iSublimLevel": 0,
            "iAwakeningFlag": 0,
            "mSkillLevel": {},
            "iSkinId": 0,
            "uiHeroShapeId": 0,
            "bIsHiddenShape": 0,
        }]
    elif arena_team is not None:
        battle_team = arena_team
        hero_ids = [member[0] for member in battle_team]
        fights = gamedata.hero_fights(hero_ids)
        # Save only this mode's slots; never replace the ordinary dungeon team.
        changed = False
        for sid in basic_pvp.replay_stages(stage_id):
            slots = gamedata.doc().setdefault('teams', {})
            if slots.get(str(sid)) != battle_team:
                slots[str(sid)] = copy.deepcopy(battle_team)
                changed = True
        if changed:
            gamedata.flush()
    elif replay_team:
        # Lua sends team ID 0 for replay battles. Defaulting that to slot 1
        # replaces the recorded heroes, so later deployment commands fail.
        team_id = replay_team_id
        battle_team = replay_team
        hero_ids = [member[0] for member in battle_team]
        replay_snapshot = _replay_battle_snapshot(stage_id, hero_ids)
        fights = replay_snapshot['heroes'] if replay_snapshot else gamedata.hero_fights(hero_ids)
        if {int(row['iHeroId']) for row in fights} != set(hero_ids):
            ctx['response_code'] = 1200
            return proto2.enc_wrap(10604, {}), 'Auto replay hero unavailable; record a new manual clear'
    else:
        # Team id selects one of the persisted mTeam slots.  Older clients
        # sometimes omit vHeroId on 10603, while newer ones may echo a stale
        # local list; the server-side slot is authoritative in both cases.
        saved_tid, saved_team = gamedata.team(team_id)
        if saved_team:
            battle_team = [list(member) for member in saved_team]
            hero_ids = [t[0] for t in saved_team]
        if not hero_ids:
            team_id, team = gamedata.team()
            battle_team = [list(member) for member in team]
            hero_ids = [t[0] for t in team]
        fights = gamedata.hero_fights(hero_ids)
    if not tutorial_stage1 and not tower_level and not fights:
        # 没队伍就退回前两个英雄，保证战斗有角色（阶段460 的兜底）
        hero_ids = [h["iHeroId"] for h in gamedata.heroes()[:2]]
        battle_team = [[hero_id, 1, 0] for hero_id in hero_ids]
        fights = gamedata.hero_fights(hero_ids)
    if not tutorial_stage1 and not fights:
        return (proto2.enc_wrap(10604, {}), "StartChallenge_SC(无可用英雄)")

    uid = int(os.environ.get("WOR_ROLE_UID", "10001"))
    import two_heads
    import gallery_war
    import bossbook
    if not replay_team and (stage_id in two_heads.stages() or gallery_war.is_stage(stage_id) or bossbook.stage_boss(stage_id)) and gamedata.team(team_id)[1]:
        _saved_team_id, selected_team = gamedata.team(team_id)
        battle_team = [list(member) for member in selected_team]
    if not tutorial_stage1 and not battle_team:
        battle_team = [[int(fight["iHeroId"]),
                        max(1, int(fight.get("iSquadId") or 1)),
                        max(0, int(fight.get("iLordPosition") or 0))]
                       for fight in fights if int(fight.get("iHeroId") or 0) > 0]
    if replay_snapshot:
        lord_skills = {uid: replay_snapshot['lord_skills']} if replay_snapshot['lord_skills'] else {}
        lord_skill_levels = {uid: replay_snapshot['lord_levels']} if replay_snapshot['lord_levels'] else {}
    elif tutorial_stage1:
        lord_skills, lord_skill_levels = {}, {}
    else:
        lord_skills, lord_skill_levels = _apply_team_battle_context(
            fights, battle_team, uid)

    # ★★ [阶段493 ★ 修复「进关卡不消耗体力」] ★★
    #
    # 【客户端侧事实】（lua_dec.bin 反编译，两处独立实现互相印证）
    #   Form_*StageDetail 的 _RefreshAgainEnough（@18734467 / @27624703）：
    #       stageCfg  = mtStageData:GetStageCfg(m_StageId)
    #       rate      = mtActivityData:GetSuperStrikeEnergyCostWeight(m_ChapterId)
    #       oldConsumeSp = stageCfg.m_ConsumeSp
    #       newConsumeSp = math.ceil(oldConsumeSp * rate)
    #       mtPlayerData:IsEnergyEnough(newConsumeSp)   -- 只判够不够，**不扣**
    #   PayRewars / 顶栏 UpdateBySecond（@1742261 附近的 PlayerData）：
    #       GetEnergy / _SetEnergy / AddEnergy / GetMaxEnergy
    #       —— `_SetEnergy` 是**下划线开头**，也就是只由网络消息写入，
    #          对应 op 就是 20006 Cmd_Push_SetEnergy。
    #
    #   ⇒ 「界面显示这关要 8 点」是客户端从配置算的；
    #      「身上少 8 点」必须服务端扣完再把新值推回去。
    #      旧实现两件都没做，所以体力条全程不动。
    #
    # 【扣在哪一步】
    #   放在 10603（进战斗）而不是 10605（结算），理由：
    #     · 与客户端 UI 一致（`_RefreshAgainEnough` 在进战斗前判）
    #     · 玩家中途退出/战败也花了体力 —— 这是官方行为（CommonConfig
    #       DefeatDeductEnergy=0 只说明「失败不额外扣」，不是「失败退款」）
    #     · 10605 可能因为客户端崩溃而不来，扣在 10603 才不会漏
    #   WOR_STAGE_ENERGY=0 可关；WOR_INF_ENERGY=1 时体力恒满（见 gamedata）。
    entry_uids = ctx.setdefault("_stage_entry_uids", {})
    entry_key = "10603:%d:%d:%d" % (
        int(ctx.get("seq") or 0), stage_id, scene)
    fight_uid = entry_uids.get(entry_key)
    if fight_uid is None:
        fight_uid = int(time.time() * 1000) % 900000000 + 100000000
        while (fight_uid in ctx.get('_stage_fight_history', {})
               or (expedition_uid and str(fight_uid) in expedition_battle.state()['fights'])):
            fight_uid = 100000000 + ((fight_uid - 100000000 + 1) % 900000000)
        entry_uids[entry_key] = fight_uid
        while len(entry_uids) > 64:
            entry_uids.pop(next(iter(entry_uids)))
    import union_battle
    guild_boss_data = union_battle.start(ctx, stage_id, fight_uid)
    if guild_boss_data is None:
        import titan_ruins
        guild_boss_data = titan_ruins.start(ctx, stage_id, fight_uid)
    if guild_boss_data is None:
        import two_heads
        guild_boss_data = two_heads.start(ctx, stage_id, fight_uid)
    energy = {"ok": True, "cost": 0, "before": 0, "after": 0, "skipped": "?"}
    try:
        if tutorial_stage1:
            current_energy = int(gamedata.currency().get("energy") or 0)
            energy = {"ok": True, "cost": 0, "before": current_energy,
                      "after": current_energy, "skipped": "tutorial"}
        else:
            energy = gamedata.spend_stage_energy(
                stage_id, fight_uid=fight_uid, sweep=(scene == 2))
        if not energy.get("ok"):
            # 体力或扫荡券不足时不签发战斗实例，原子支付保证两边都不扣。
            print("[stage] 进入失败 stage=%d reason=%s 需要体力=%d 当前=%d"
                  % (stage_id, energy.get("reason", ""),
                     energy.get("cost", 0), energy.get("before", 0)))
            ctx["energy"] = energy
            ctx["energy_deny"] = True
            # 10603 created the guild-dragon pending row before the shared
            # stage-energy gate.  A rejected entry is not an abandoned fight
            # and must not reserve one of the two daily dragon attempts.
            try:
                union_battle.abandon(fight_uid)
            except Exception as exc:  # noqa: BLE001
                print("[stage] 清理公会龙待战斗失败: %r" % (exc,))
            ctx.pop("fight", None)
            return (proto2.enc_wrap(10604, {}),
                    "StartChallenge_SC(资源不足 reason=%s need=%d have=%d)"
                    % (energy.get("reason", ""), energy.get("cost", 0),
                       energy.get("before", 0)))
    except Exception as e:  # noqa: BLE001
        # 扣体力本身失败不该阻断战斗（否则一改配置就玩不了）
        print("[stage] 扣体力异常（放行）: %r" % (e,))

    st = {
        "iStageId": stage_id,
        "iRoleUid": uid,
        "vHeroFight": fights,
        "iFightUid": fight_uid,
        "iTeamId": team_id,
        "iAutoFightUseNum": auto_fight_num,
        "bAutoFight": 1 if is_auto_fight else 0,
        "iFightSceneType": scene,
        "iTeamPower": sum(int(f.get("iPower") or 0) for f in fights),
    }
    if srpg_event:
        st['iSRPGEventId'] = srpg_event
    if tower_level:
        import newbie_official
        newbie_official.record_action('tower_attempt', fight_uid)
        st["mEmbattleData"] = {uid: tower_place}
        st["iStageLevel"] = tower_level
        st.update(tower_climb.battle_skills(tower_level))
    if guild_boss_data is not None:
        st['stBossData'] = guild_boss_data
    # Basic PVP is a local arena in the offline server.  Its opponent heroes
    # are supplied through the dedicated mOpponentHeroFight map so the normal
    # battle scene can run without a remote matchmaking service.
    try:
        import basic_pvp
        if basic_pvp.is_stage(stage_id):
            st['mOpponentHeroFight'] = basic_pvp.opponent_map()
    except Exception as exc:  # noqa: BLE001
        print('[stage] 竞技场对手注入失败: %r' % (exc,))
    if lord_skills:
        st["mmLordSkill"] = lord_skills
        st["mmLordSkillLevel"] = lord_skill_levels
    # ★ [阶段493] iEnergyCost（tag23）**默认不写**。
    #   阶段427 有过代价很大的实证：stInfo 里多写 tag23 会让客户端卡死
    #   （见 battle_build.start_challenge_info 的注释），当时的结论是
    #   「值为 0 的可选字段一律省略」。现在虽然知道它的语义是「本场体力消耗」，
    #   但「非 0 值是否安全」尚未实机验证过 —— 而这条链**不需要它**：
    #   体力数字靠 20006 推、拒绝靠 rspCode，两条都不依赖本字段。
    #   要试的话设 WOR_SET_ENERGYCOST=1（单独一轮，别和别的改动混在一起）。
    if (energy.get("cost")
            and os.environ.get("WOR_SET_ENERGYCOST", "0") == "1"):
        st["iEnergyCost"] = int(energy["cost"])
    if expedition_uid:
        with gamedata._lock:
            key_error = expedition_battle.start(ctx, st, expedition_uid)
        if key_error:
            ctx['response_code'] = 1200
            return proto2.enc_wrap(10604, {}), 'Tablet entry rejected: ' + key_error
    gallery_war.start(ctx, st, fights)
    bossbook.start(ctx, st, fights)
    stage_dominance.apply_battle(st)
    body = proto2.enc_wrap(10604, {
        "iId": stage_id,
        "stInfo": st,
        "iChapterTeamId": team_id,
        # ★★ [阶段509 ★ 修复「副本自动扫荡不行」的补丁①] ★★
        #   `Cmd_Stage_StartChallenge_CS.tag11 iFightSceneType` 以前**从来不读**，
        #   回包 `10604.tag3` 也从来不写 —— 扫荡（tag11 = 2）被静默降级成普通战斗。
        #   客户端侧事实（实测 dump.cs:661388 `Cmd_Stage_StartChallenge_SC`）：
        #       uint iId; uint ... ; uint iChapterTeamId @0x270;
        #       uint iFightSceneType @0x274      ← 属于本结构
        #   而 Fight 槽与 Sweep 槽是**同一个基类** `BackBattleData` 的两个实例
        #   （`BackBattleManager.m_FightSlot` / `m_SweepSlot`，共用 `_StartSlot`），
        #   两个槽各自发 10603、各自收 10604 —— 回包里能区分归属的只有这个字段。
        #   枚举实测（dump.cs:661338 StartChallengeFightSceneType）：
        #       Normal = 0 / BackGround = 1 / Sweep = 2
        #   普通进战斗时 tag11 被客户端省略 ⇒ 读到 0 ⇒ 回包与现在**逐字节一致**，
        #   零回归（自检 ⑩ 钉住这一条）。
        "iFightSceneType": scene,
        "iDeployNum": 3 if tutorial_stage1 else len(fights),
    })
    ctx["fight"] = {"stage": stage_id, "heroes": [f["iHeroId"] for f in fights],
                    "uid": fight_uid, "scene": scene, "auto": is_auto_fight,
                    "auto_replay_missing": auto_replay_missing,
                    "team_id": team_id,
                    "team_members": [list(member) for member in battle_team]}
    ctx['fight']['battle_snapshot'] = _capture_replay_battle(st)
    ctx['fight']['used_support'] = stage_dominance.used_support(top)
    ctx['fight']['practice'] = bool(_int(top, 4, 0))
    if expedition_uid:
        ctx['fight']['expedition_key'] = expedition_uid
        gamedata.flush()
    if srpg_event:
        ctx['fight']['srpgEvent'] = srpg_event
    import best_records
    ctx['fight']['honor_team'] = best_records.team_snapshot(fights)
    ctx["energy"] = energy
    # ★ [阶段496] 把下发的复活冷却打进日志。
    #   「死亡没冷却」这种问题的现场判据只有两个：10604 的 mAttr[12]、
    #   以及客户端 CardComponent.iMaxRebornTime。前者不打印就只能靠抓包，
    #   所以这里显式记一行（一行 40 字，代价可忽略）。
    rbs = sorted({f["mAttr"].get(12) for f in fights if f.get("mAttr")})
    _remember_stage_fight(ctx)
    return (body, "StartChallenge_SC(stage=%d heroes=%d fight=%d 体力-%d=%d "
                  "复活CD=%s scene=%d auto=%d tutorial=%d team=%d replay=%d)"
            % (stage_id, len(fights), fight_uid,
               energy.get("cost", 0), energy.get("after", 0),
               "/".join(str(x) for x in rbs) if rbs else "?", scene,
               auto_fight_num, 1 if tutorial_stage1 else 0,
               team_id, 1 if replay_team else 0))


def h_stage_restart(ctx):
    """10617：连续扫荡完成一轮后，为下一轮签发新的战斗实例。"""
    _select_stage_request_fight(ctx, 10617)
    top = _top(ctx.get("cs"))
    previous = ctx.get("fight") or {}
    stage_id = _int(top, 0, 0) or int(previous.get("stage") or 1001001)
    import expedition_battle
    if previous.get('expedition_key') or stage_id in expedition_battle.stage_ids():
        ctx['response_code'] = 1200
        return proto2.enc_wrap(10618, {}), 'Tablet battles cannot restart; settle then enter again'
    import mainline_trial
    if mainline_trial.is_trial(stage_id) or previous.get('mainlineTrial'):
        ctx['response_code'] = 1
        return proto2.enc_wrap(10618, {}), 'Campaign trials do not support sweep/restart'
    auto_fight_num = max(0, _int(top, 2, 0))
    scene = _int(top, 3, 0 if _int(top, 0) else int(previous.get("scene") or 0))
    auto_replay_missing = auto_fight_num > 0 and _auto_replay_missing(stage_id)
    hero_ids = list(previous.get("heroes") or [])
    if not hero_ids:
        _team_id, team = gamedata.team()
        hero_ids = [int(member[0]) for member in team if member]

    old_uid = int(previous.get("uid") or 0)
    entry_uids = ctx.setdefault("_stage_entry_uids", {})
    entry_key = "10617:%d:%d:%d" % (
        int(ctx.get("seq") or 0), stage_id, scene)
    fight_uid = entry_uids.get(entry_key)
    if fight_uid is None:
        fight_uid = int(time.time() * 1000) % 900000000 + 100000000
        while fight_uid == old_uid or fight_uid in ctx.get('_stage_fight_history', {}):
            fight_uid = 100000000 + ((fight_uid - 100000000 + 1) % 900000000)
        entry_uids[entry_key] = fight_uid
        while len(entry_uids) > 64:
            entry_uids.pop(next(iter(entry_uids)))

    energy = {"ok": True, "cost": 0, "before": 0, "after": 0, "skipped": "?"}
    try:
        energy = gamedata.spend_stage_energy(
            stage_id, fight_uid=fight_uid, sweep=(scene == 2))
    except Exception as e:  # noqa: BLE001
        print("[stage] 连续扫荡扣费异常（放行）: %r" % (e,))
    if not energy.get("ok"):
        ctx["energy"] = energy
        ctx["energy_deny"] = True
        return (proto2.enc_wrap(10618, {}),
                "ReStartChallenge_SC(资源不足 reason=%s need=%d have=%d)"
                % (energy.get("reason", ""), energy.get("cost", 0),
                   energy.get("before", 0)))

    ctx["fight"] = {
        "stage": stage_id,
        "heroes": hero_ids,
        "uid": fight_uid,
        "scene": scene,
        "auto": auto_fight_num > 0,
        "auto_replay_missing": auto_replay_missing,
        "honor_team": previous.get('honor_team') or [],
        "team_id": int(previous.get('team_id') or 1),
        "team_members": [list(member) for member in previous.get('team_members') or []],
        "used_support": bool(previous.get('used_support')),
        "practice": bool(previous.get('practice')),
    }
    if previous.get('battle_snapshot'):
        ctx['fight']['battle_snapshot'] = copy.deepcopy(previous['battle_snapshot'])
    ctx["energy"] = energy
    import bossbook
    if bossbook.stage_boss(stage_id):
        fights = gamedata.hero_fights(hero_ids)
        reservation = bossbook.state()['fights'].get(str(old_uid)) or {}
        bossbook.start(ctx, {"iStageId": stage_id, "iFightUid": fight_uid,
                            "iFightSceneType": scene, "_practice": reservation.get('practice',False)},
                       [h for h in fights if h])
    body = proto2.enc_wrap(10618, {
        "iStageId": stage_id,
        "iFightUid": fight_uid,
        "iFightSceneType": scene,
    })
    _remember_stage_fight(ctx)
    return (body, "ReStartChallenge_SC(stage=%d fight=%d scene=%d auto=%d)"
            % (stage_id, fight_uid, scene, auto_fight_num))


def _frame_infos(fields, tag):
    """读取 vec:CmdFrameIdxData，仅保留协议定义明确的字段。"""
    field = _field(fields, tag)
    if field is None or field.typ != T_VEC:
        return []
    out = []
    for elem in field.value[1]:
        if elem.typ != T_SBEG:
            continue
        sub = elem.value
        out.append({
            "iIdx": _int(sub, 0, 0),
            "iCmd": _int(sub, 1, 0),
            "vParams": _ints(sub, 2),
            "iUid": _int(sub, 3, 0),
        })
    return out


def _frame_state_infos(fields, tag):
    """读取 CmdFrameStateInfoList(tag -> struct -> tag0 vector)。"""
    field = _field(fields, tag)
    if field is None or field.typ != T_SBEG:
        return []
    vec = _field(field.value, 0)
    if vec is None or vec.typ != T_VEC:
        return []
    out = []
    for elem in vec.value[1]:
        if elem.typ != T_SBEG:
            continue
        out.append({
            "iState": _int(elem.value, 0, 0),
            "iStateFrameIdx": _int(elem.value, 1, 0),
        })
    return out


def h_stage_get_auto_challenge(ctx):
    """10611：返回自动战斗所需的当前队伍、英雄属性及已保存帧记录。"""
    top = _top(ctx.get("cs"))
    stage_id = _int(top, 0, 0)
    requested_deploy = max(0, _int(top, 1, 0))
    record = gamedata.auto_challenge_record(stage_id)
    import basic_pvp
    if basic_pvp.is_replay_stage(stage_id):
        record = basic_pvp.replay_record(stage_id)

    _team_id, team = gamedata.team()
    current_hero_ids = [int(member[0]) for member in team if member]
    saved_hero_ids = record.get("hero_ids") or []
    hero_ids = []
    for hero_id in saved_hero_ids:
        try:
            hero_id = int(hero_id)
        except (TypeError, ValueError):
            continue
        if hero_id > 0 and hero_id not in hero_ids:
            hero_ids.append(hero_id)
    if not hero_ids:
        hero_ids = current_hero_ids
    snapshot = _replay_battle_snapshot(stage_id, hero_ids, record)
    fights = snapshot['heroes'] if snapshot else gamedata.hero_fights(hero_ids)
    if not fights and hero_ids != current_hero_ids:
        hero_ids = current_hero_ids
        fights = gamedata.hero_fights(hero_ids)

    saved_rows = record.get("fight_heroes") or []
    fight_heroes = []
    for row in saved_rows:
        if isinstance(row, dict):
            hero_id = int(row.get("iHeroId") or 0)
            squad_id = int(row.get("iSquadId") or 1)
            lord_position = int(row.get("iLordPosition") or 0)
        elif isinstance(row, (list, tuple)) and row:
            hero_id = int(row[0] or 0)
            squad_id = int(row[1]) if len(row) > 1 else 1
            lord_position = int(row[2]) if len(row) > 2 else 0
        else:
            continue
        if hero_id in hero_ids:
            fight_heroes.append({
                "iHeroId": hero_id,
                "iSquadId": squad_id,
                "iLordPosition": lord_position,
            })
    if not fight_heroes:
        team_by_hero = {int(member[0]): member for member in team if member}
        fight_heroes = []
        for hero_id in hero_ids:
            member = team_by_hero.get(hero_id) or [hero_id, 1, 0]
            fight_heroes.append({
                "iHeroId": hero_id,
                "iSquadId": int(member[1]) if len(member) > 1 else 1,
                "iLordPosition": int(member[2]) if len(member) > 2 else 0,
            })
    # Cmd_Stage_GetAutoChallenge_SC has no dedicated mmLordSkill fields.  Its
    # formation context therefore has to be present on both vFightHeros and
    # each CmdHeroFight entry, otherwise replayed lords can become ordinary
    # members even though the formation list still marks them as lords.
    role_uid = int(os.environ.get("WOR_ROLE_UID", "10001"))
    if not snapshot:
        _apply_team_battle_context(fights, fight_heroes, role_uid)
    team_power = sum(int(f.get("iPower") or 0) for f in fights)
    fight_uid = int(record.get("fight_uid") or SWEEP_AUTOFIGHT_UID or 1)

    values = {
        "iStageId": stage_id,
        "iFightUid": fight_uid,
        "vFightHeros": fight_heroes,
        "iDeployNum": requested_deploy or len(fight_heroes),
        "vHeroFight": fights,
        "uiTeamPower": int(record.get("team_power") or team_power),
    }
    frame_infos = record.get("frame_infos") or []
    frame_states = record.get("frame_state_infos") or []
    if frame_infos:
        values["vFrameInfos"] = frame_infos
    if frame_states:
        values["stFrameStateInfo"] = {"vFrameStateInfos": frame_states}
    body = proto2.enc_wrap(10612, values)
    return (body, "Stage_GetAutoChallenge_SC(stage=%d heroes=%d frames=%d uid=%d)"
            % (stage_id, len(fights), len(frame_infos), fight_uid))


def h_stage_save_auto_challenge(ctx):
    """10613：保存客户端生成的自动战斗帧记录。"""
    _select_stage_request_fight(ctx, 10613)
    top = _top(ctx.get("cs"))
    stage_id = _int(top, 0, 0)
    fight_uid = _int(top, 1, 0)
    issued = (ctx.get('_stage_fight_history') or {}).get(fight_uid) or ctx.get('fight') or {}
    source = int(issued.get('stage') or 0)
    import basic_pvp
    import expedition_replay
    same_family = (basic_pvp.is_replay_stage(source) and basic_pvp.is_replay_stage(stage_id)
                   and source in basic_pvp.replay_stages(stage_id))
    same_tablet = bool(issued.get('expedition_key')) and expedition_replay.slot(source) == stage_id
    if (fight_uid and int(issued.get('uid') or 0) == fight_uid
            and source and source != stage_id and not same_family and not same_tablet):
        ctx['response_code'] = 1200
        return proto2.enc_wrap(10614, {'iErrorCode': 1}), 'Stage_SaveAutoChallenge rejected: stage/fight mismatch'
    frame_infos = _frame_infos(top, 2)
    frame_states = _frame_state_infos(top, 3)
    team_power = _int(top, 5, 0)
    fight = ctx.get("fight") or {}
    import expedition_replay
    source_stage = int(fight.get('stage') or 0)
    same_tablet_slot = (bool(fight.get('expedition_key'))
                        and expedition_replay.slot(source_stage) == stage_id)
    if (source_stage == stage_id or same_tablet_slot) and fight.get("team_members"):
        team = [list(member) for member in fight["team_members"]]
        team_id = int(fight.get("team_id") or 1)
    else:
        team_id = int(fight.get("team_id") or 0)
        _team_id, team = gamedata.team(team_id or None)
        team = [list(member) for member in team]
    record = {
        "stage_id": stage_id,
        "fight_uid": int(fight_uid or SWEEP_AUTOFIGHT_UID or 1),
        "frame_infos": frame_infos,
        "frame_state_infos": frame_states,
        "hero_ids": [int(member[0]) for member in team if member],
        "fight_heroes": [list(member) for member in team if member],
        "team_id": team_id,
        "team_power": int(team_power),
        "updated_at": int(time.time()),
    }
    _record_replay_battle(record, fight, stage_id, fight_uid)
    import basic_pvp
    if basic_pvp.is_replay_stage(stage_id):
        ok = basic_pvp.save_replay(stage_id, record, _int(top, 4, 0))
        ctx["arena_auto"] = ok
        ctx["fight"] = dict(ctx.get("fight") or {}, stage=stage_id)
    else:
        ok = gamedata.set_auto_challenge_record(stage_id, record)
    if ok:
        gamedata.flush()
    body = proto2.enc_wrap(10614, {"iErrorCode": 0 if ok else 1})
    return (body, "Stage_SaveAutoChallenge_SC(stage=%d frames=%d ok=%d)"
            % (stage_id, len(frame_infos), 1 if ok else 0))


def _parse_finish_auto_data(cs):
    """读取 10605.stCS 中随结算上传的自动战斗录像。"""
    top = _top(cs)
    st = _field(top, 1)
    fields = st.value if st is not None and st.typ == T_SBEG else top
    return {
        "fight_uid": _int(fields, 8, 0),
        "save_auto": bool(_int(fields, 13, 0)),
        "arena_save_flags": _int(fields, 32, 0),
        "frame_infos": _frame_infos(fields, 14),
        "frame_state_infos": _frame_state_infos(fields, 30),
    }


def _save_finish_auto_challenge(ctx, stage_id, scene, auto_data):
    """把成功手动战斗的真实部署帧保存为该关自动战斗记录。"""
    selected = _select_stage_fight(ctx, stage_id, auto_data.get('fight_uid'), scene)
    if ctx.get('_stage_fight_history') and not selected:
        return False
    fight = ctx.get("fight") or {}
    frames = auto_data.get("frame_infos") or []
    if int(scene or 0) != 0 or fight.get("auto") or not frames:
        return False

    hero_ids = []
    for hero_id in fight.get("heroes") or []:
        try:
            hero_id = int(hero_id)
        except (TypeError, ValueError):
            continue
        if hero_id > 0 and hero_id not in hero_ids:
            hero_ids.append(hero_id)
    if int(fight.get("stage") or 0) == int(stage_id) and fight.get("team_members"):
        team = [list(member) for member in fight["team_members"]]
        team_id = int(fight.get("team_id") or 1)
    else:
        team_id = int(fight.get("team_id") or 0)
        _team_id, team = gamedata.team(team_id or None)
        team = [list(member) for member in team]
    if not hero_ids:
        hero_ids = [int(member[0]) for member in team if member]
    if not hero_ids:
        return False

    team_by_hero = {int(member[0]): member for member in team if member}
    fight_heroes = []
    for hero_id in hero_ids:
        member = team_by_hero.get(hero_id) or [hero_id, 1, 0]
        fight_heroes.append({
            "iHeroId": hero_id,
            "iSquadId": int(member[1]) if len(member) > 1 else 1,
            "iLordPosition": int(member[2]) if len(member) > 2 else 0,
        })

    fights = (fight.get('battle_snapshot') or {}).get('heroes') or gamedata.hero_fights(hero_ids)
    record = {
        "fight_uid": int(auto_data.get("fight_uid") or fight.get("uid")
                         or SWEEP_AUTOFIGHT_UID or 1),
        "frame_infos": frames,
        "frame_state_infos": auto_data.get("frame_state_infos") or [],
        "hero_ids": hero_ids,
        "fight_heroes": fight_heroes,
        "team_id": team_id,
        "team_power": sum(int(row.get("iPower") or 0) for row in fights),
        "updated_at": int(time.time()),
    }
    _record_replay_battle(record, fight, stage_id, auto_data.get('fight_uid'))
    import basic_pvp
    if basic_pvp.is_replay_stage(stage_id):
        saved = basic_pvp.save_replay(stage_id, record, auto_data.get("arena_save_flags") or 0)
        ctx["arena_auto"] = saved
    else:
        saved = gamedata.set_auto_challenge_record(stage_id, record)
    if not saved:
        return False
    gamedata.flush()
    return True


def _parse_finish_cs(cs):
    """解析 10605 Cmd_Stage_FinishChallenge_CS，返回 (stageId, score, kills, wave)。

    ★ 结构是查 proto2 定下来的，不是猜的：
        Cmd_Stage_FinishChallenge_CS
            tag0 sCSharpMd5   (string)
            tag1 stCS         (struct CmdFinishChallengeInfoCS)
            tag2 iFightSceneType
      而 CmdFinishChallengeInfoCS 里
            iStageId=tag0  iScore=tag1  iKillEnemyNum=tag3  uiPassWave=tag41
      （旧代码去找 tag0=stageId，正好撞上 sCSharpMd5 这个字符串，
        所以 stage 永远是 0 —— 这就是「结算写不进星级」的原因。）

    ★ [阶段477] `iScore = 0` 是**失败**，不是「没给值」。
      客户端把本局星级放在 tag1：通关 ≥1；失败 / 中途退出 = 0。
      而 0 值字段会被客户端**省略**，所以「tag1 缺失」与「tag1 = 0」是同一件事 ——
      调用方必须把两者都当失败，不能再拿 `or 3` 兜底。

    另外兼容 tag0/tag1 直挂的简化形态（测试脚本用）。
    """
    top = _top(cs)
    sid = sco = kills = wave = 0
    st = _field(top, 1)
    if st is not None and st.typ == T_SBEG:
        sid = _int(st.value, 0, 0)
        sco = _int(st.value, 1, 0)
        kills = _int(st.value, 3, 0)
        wave = _int(st.value, 41, 0)
    if not sid:
        # 兼容：业务负载直接在顶层
        f0 = _field(top, 0)
        if f0 is not None and f0.typ == T_POS:
            sid = f0.value
            sco = _int(top, 1, 0)
    return sid, sco, kills, wave


def _finish_scene(cs):
    """10605 的 `tag2 iFightSceneType`（0=Normal / 1=BackGround / 2=Sweep）。

    ★ [阶段509] 扫荡走的是 10605（不是 10617），且客户端在扫荡时会把
      tag2 填 2。以前这个字段**从来不读**，于是扫荡结算与普通结算完全同路。
      缺失时返回 0 —— 与旧行为逐字节一致。
    """
    return _int(_top(cs), 2, 0)


def _background_auto_fallback_score(ctx, stage_id, scene, score):
    """Reuse earned stars only for cleared artifact stages with missing replay data."""
    fight = ctx.get('fight') or {}
    if (score > 0 or scene != 1 or not fight.get('auto')
            or not fight.get('auto_replay_missing')):
        return score
    stage = cfg469.stage(stage_id) or {}
    if int(stage.get('m_ChapterId') or 0) != 3004:
        return score
    prior_score = min(3, max(0, int(gamedata.stage_score(stage_id) or 0)))
    if prior_score <= 0:
        return score
    print("[stage] 后台自动战斗缺少部署录像；复用已通关星级 %d (stage=%d)"
          % (prior_score, stage_id))
    return prior_score


def _reward_ok(item_id):
    """这个奖励 id 客户端认识吗？（阶段477）

    【为什么需要】
      `CData_Stage.m_FirstDrop` 里有两个悬空 id：
          1004002 -> 3001114      1005015 -> 3000943
      实机在客户端上验过：CData_Item 查出来的名字是 nil，
      CData_EquipBase 的 m_bError=true，Artifact/Unit 也都没有。
      我们自己的 Item 表（5743 行）同样查不到。
      直接下发的话，玩家首通这两关会看到**一条没名字没图标的空奖励**。
      客户端认不出的东西发了也没意义，所以下发前滤掉。

    ⚠️ 判别法的坑（实测踩出来的）：
      客户端 `GetValue_ByXxx()` 查不到时返回的是 **nullObj 占位对象**，不是 nil；
      而且 nullObj 的 `m_bError` 实测也不为 true。
      **唯一可靠的判据是「名字是不是空」**：
          金币(1)      -> m_mItemName = '金币'
          999999999    -> m_mItemName = nil
          3001114      -> m_mItemName = nil
    """
    try:
        iid = int(item_id)
    except (TypeError, ValueError):
        return False
    try:
        it = cfg469.item(iid)
        if it and it.get("name"):
            return True
    except Exception:  # noqa: BLE001
        pass
    for fn in ("equip", "artifact"):
        try:
            if getattr(cfg469, fn)(iid):
                return True
        except Exception:  # noqa: BLE001
            pass
    return False


def _clean_rewards(pairs, where=""):
    """过滤掉客户端认不出的奖励 id，留一条日志便于事后核对。"""
    out, dropped = [], []
    for iid, num in (pairs or []):
        if _reward_ok(iid):
            out.append((int(iid), int(num)))
        else:
            dropped.append((int(iid), int(num)))
    if dropped:
        print("[rewards] %s 滤掉客户端查不到的 id: %s" % (where or "-", dropped))
    return out


def h_stage_finish(ctx):
    _select_stage_request_fight(ctx, 10605)
    stage_id, score, kills, wave = _parse_finish_cs(ctx.get("cs") or b"")
    finish_auto = _parse_finish_auto_data(ctx.get("cs") or b"")
    if not stage_id:
        stage_id = (ctx.get("fight") or {}).get("stage") or 1001001
    import expedition_battle
    key_finish_struct = _field(_top(ctx.get('cs')), 1)
    key_finish_fields = (key_finish_struct.value if key_finish_struct is not None
                         and key_finish_struct.typ == T_SBEG else [])
    key_finish_uid = _int(key_finish_fields, 8)
    if (((ctx.get('fight') or {}).get('expedition_key')
         and int((ctx.get('fight') or {}).get('stage') or 0) == stage_id)
            or (stage_id in expedition_battle.stage_ids()
                and str(key_finish_uid) in expedition_battle.state()['fights'])):
        return expedition_battle.finish(ctx)
    import mainline_trial
    if mainline_trial.is_trial(stage_id) or (ctx.get('fight') or {}).get('mainlineTrial'):
        return mainline_trial.finish(ctx, stage_id)
    # ★★ [阶段509 ★ 补丁③] 读本场战斗类型 ★★
    #   扫荡（scene == 2）在客户端是**后台跑完再回包**，C# 把 10606 的原始字节
    #   通过 `sdpstr` 搬回 Lua，Lua 用 `StageData.GetBattleReward(stSC)` 构造奖励。
    #   而 `GetBattleReward` 的第一道判据是 `0 < stSC.iScore` —— **iScore == 0 时
    #   整个奖励构造被跳过**（函数直接 return）。
    #   ⇒ 扫荡若被判成 0 星，玩家看到的是「有扫荡动画、奖励列表全空」。
    #   所以扫荡必须保证 score >= 1：后台战斗打到时间到为止，本来就不该算失败。
    scene = _finish_scene(ctx.get("cs") or b"")
    if (ctx.get('fight') or {}).get('srpgEvent'):
        import srpg_runtime
        return srpg_runtime.finish(ctx, stage_id, score)
    score = _background_auto_fallback_score(ctx, stage_id, scene, score)
    try:
        import basic_pvp
        if basic_pvp.is_stage(stage_id):
            score = max(1, min(3, score)) if score > 0 else 0
            if score > 0:
                _save_finish_auto_challenge(ctx, stage_id, scene, finish_auto)
            ctx["arena_report"] = basic_pvp.finish(
                stage_id, score, finish_auto.get("fight_uid") or
                (ctx.get("fight") or {}).get("uid") or 0)
            import best_records
            best_records.record_clear(ctx, stage_id, score)
            best_records.recover()
            gamedata.flush()
            ctx["arena_attack_result"] = True
            ctx["finish"] = {"stage": stage_id, "score": score,
                              "win": score > 0, "first3": False,
                              "first_clear": False, "exp": [], "reward": [],
                              "coin": 0, "cmd_exp": 0, "diamond": 0,
                              "scene": scene}
            body = proto2.enc_wrap(10606, {
                "stSC": {"iStageId": stage_id, "iScore": score},
                "iFightSceneType": scene})
            ctx["arena_reward"] = ctx["arena_report"].get("rewards") or []
            ctx["arena_player"] = True
            return (body, "BasicPvp_Finish(stage=%d score=%d)" % (stage_id, score))
    except Exception as exc:  # noqa: BLE001
        print('[stage] 竞技场结算失败: %r' % (exc,))
    if scene == 2 and score <= 0:
        # 只对扫荡兜底，普通关卡失败仍按失败处理（阶段477 的定案不能动）。
        print("[stage] 扫荡结算 score=0 -> 按 1 星落库（stage=%d）" % stage_id)
        score = 1

    # ★ [阶段477 ★ 修复「战斗失败也会算作胜利」]
    #   客户端把本局星级放在 stCS.iScore：通关 ≥1，失败 = 0（0 会被省略 → 解析成 0）。
    #   旧代码 `score = max(1, min(3, score or 3))` 里那个 **`or 3`** 把 0 当成
    #   「客户端没给分」，于是**失败按三星通关落库**：写星级 → 解锁下一关、
    #   发英雄经验、发首通三星奖；客户端再拿回 iScore=3 播胜利音效、弹奖励框。
    #
    #   客户端怎么用这个字段（lua_dec.bin @0x11d0698，StageData 的 10606 处理器）：
    #       stSC → m_Score = stSC.iScore → m_bWin = (m_Score > 0)
    #            → _SetBattleReward / Play_defeat | Play_victory
    #   也就是说 **胜负由服务端回的 iScore 决定**，客户端并不同时看自己的本地结论。
    #   所以失败必须回 iScore=0，并且一个字节都不许写存档。
    if score <= 0:
        body = proto2.enc_wrap(10606, {
            "stSC": {
                "iStageId": stage_id,
                "iScore": 0,          # 0 值字段被省略 → 客户端读成 0 → 判负
                "bFirst3Star": 0,
                # 这两个是**回显客户端自己报的**（失败时也可能打了怪/过了波），
                # 不是我们编的常量；给 0 就省略。
                "iKillEnemyNum": kills,
                "uiPassWave": wave,
            },
            # [阶段509] 回显真值（普通战斗时 scene=0，与旧行为逐字节一致）
            "iFightSceneType": scene,
        })
        ctx["finish"] = {"stage": stage_id, "score": 0, "win": False,
                         # ★ [阶段493] first3 必须显式给 False，不能靠 .get 的
                         #   默认值：_selftest_finish477 与 post_push 都读这个键，
                         #   缺键时 .get("first3") 返回 None（假值但语义含糊）。
                         "first3": False, "first_clear": False,
                         "exp": [], "reward": [], "coin": 0, "cmd_exp": 0,
                         "scene": scene}
        return (body, "FinishChallenge_SC(stage=%d 失败 star=0 不落库 杀敌=%d 波=%d scene=%d)"
                % (stage_id, kills, wave, scene))

    score = max(1, min(3, score))

    branch_rewards.record(ctx, stage_id, score, scene)
    auto_saved = _save_finish_auto_challenge(ctx, stage_id, scene, finish_auto)
    print("[stage] 结算自动录像 stage=%d save_flag=%d frames=%d states=%d saved=%d"
          % (stage_id, 1 if finish_auto.get("save_auto") else 0,
             len(finish_auto.get("frame_infos") or []),
             len(finish_auto.get("frame_state_infos") or []),
             1 if auto_saved else 0))

    # ★ 阶段477：剧情关 -> 主线关归一。
    #   客户端在战役界面点 N1-6 时，10605 里的 iStageId 是**剧情关** 1001061
    #   （CData_Stage: 1001061.m_StoryAffiliateStageId = 1001006）。
    #   旧版把星级只记在 1001061 上，而客户端解锁 N1-7 读的是 1001006
    #   的 IsStagePass -> 永远卡在 N1-6。所以：
    #     · 写星级走 set_stage_score（剧情关只单向同步所属主线，见 gamedata）；
    #     · 取奖励/经验/星级条件走 resolve_progress_id（用主线关的配置）；
    #     · 应答里 iStageId 仍回客户端发来的那个（客户端靠它对账）。
    base_id = stage_alias.resolve_progress_id(stage_id)
    old = gamedata.stage_score(stage_id)
    import trial_conditions
    score = trial_conditions.record(base_id, score, ctx.get('cs') or b'')
    new = gamedata.set_stage_score(stage_id, score)
    stage_dominance.record_clear(stage_id, score, ctx.get('fight') or {}, scene, old)

    # Strategy Tower uses the regular 10605 battle settlement, but its stage
    # progress and clear rewards live in strategy_tower.py rather than cfg469.
    # Run that module before the generic reward crediting below so its
    # m_PassStageReward entries become part of the native 10606 vectors.
    strategy_finish = None
    _strategy = _S500_MODULES.get("strategy_tower")
    if _strategy is not None:
        try:
            strategy_finish = _strategy.on_stage_finish(base_id)
            if strategy_finish:
                ctx["strategy_tower_finish"] = strategy_finish
        except Exception as _e:  # noqa: BLE001
            print("[finish] strategy_tower 结算失败（已隔离）: %r" % (_e,))
    import best_records
    best_records.record_clear(ctx, stage_id, score)

    # ★ 经验真值：CData_Stage.m_HeroExpUp（dump.cs 偏移 0x198）。
    #   阶段463~467 一直是 battle_attr.battle_win_exp() 的**近似**
    #   （exp_to_level(lv)//4，因为当时以为 CData_Stage 是空表）。
    #   现在表有了，直接用真值 —— 顺带把 C3 那一栏技术债还掉。
    rw = {}
    try:
        rw = cfg469.stage_rewards(base_id) or {}
    except Exception as e:  # noqa: BLE001
        print("[finish] cfg469 取奖励失败: %r" % (e,))
    exp_up = int(rw.get("hero_exp") or 0)

    hero_ids = (ctx.get("fight") or {}).get("heroes") or \
               [t[0] for t in gamedata.team()[1]]
    exp_rows, level_rows, exp_push_rows = [], [], []
    for hid in hero_ids:
        h = gamedata.hero(hid)
        if not h:
            continue
        old_hero_state = (h.get('iLevel'), h.get('iExp'), h.get('iPower'))
        # 有真值用真值；缺表才回落近似（并明确标注）
        gain = exp_up if exp_up > 0 else \
            battle_attr.battle_win_exp(base_id, h.get("iLevel", 1))
        gain = shop_sys.apply_hero_exp_boost(gain)
        ups, lv, ex = gamedata.add_hero_exp(hid, gain)
        h2 = gamedata.hero(hid)
        exp_rows.append({
            "iHeroId": hid,
            "iBaseId": h2["iBaseId"],
            "iLevel": lv,
            "iExp": ex,
            "iStarLevel": h2["iStarLevel"],
            "iPower": h2["iPower"],
            "iGetTime": h2.get("iGetTime", 0),
        })
        if old_hero_state != (h2.get('iLevel'), h2.get('iExp'), h2.get('iPower')):
            exp_push_rows.append(exp_rows[-1])

    # ★★ [阶段493 ★ 修复「胜利之后奖励也不会获得」] ★★
    #
    # 【根因（两条，都实锤）】
    #  ① `parse_reward_list` 按**空格**切，而配置是**逗号分条**：
    #         m_FirstDrop = "20001,1;4,10;"
    #     空格切得到 ["20001,1;4,10;"] 一个 token，int() 抛错 -> break -> []
    #     ⇒ 首通奖励 / 首通三星奖励**永远是空**，一个道具都没发出去。
    #     （已在 cfg469.parse_reward_list 修掉，见那里的注释。）
    #
    #  ② 就算奖励算出来了，10606 的 `vReward` 只填了「首通三星」这一路，
    #     而客户端 `PushRewars` 是**把 6 个 vec 合并**成奖励弹窗的：
    #
    #         lua_dec.bin @2631713 / @15533213（mtPlayerData:PushRewars）
    #             for _, v in ipairs({ vSubscriptionReward, vQuestDropReward,
    #                                  v3FirstDoneReward,   v3StarReward,
    #                                  vReward,             v3DropReward,
    #                                  vEquipReward }) do
    #                 ... 累积到 FirstRewardList / FirstThreeRewardList /
    #                     NormalRewardList ... -> Form_ItemReward
    #
    #     而且它对 `CurrencyType.HeroExp` / `Gold` 有**单独分支**
    #     （字符串池里 `CurrencyType | HeroExp | Gold | #PartitionPrivilegeRewardFormReward`
    #      紧挨着出现，正是那个 if 的比较常量）。
    #     ⇒ 金币/经验这份要给对 vec，否则要么重复计数、要么根本不显示。
    #
    # 【本轮的填法（按客户端语义对号入座）】
    #     vReward        <- 常规通关掉落（m_CommonDrop，主线是「金币 250」这类必掉）
    #     v3FirstDoneReward <- 首通奖励（m_FirstDrop）        「首次通关」
    #     v3StarReward   <- 首通三星奖励（m_FirstThreeStarDrop）
    #     v3DropReward   <- 掉落组额外掉落（m_DropGroupId -> DropGroup）
    #     金币 + 指挥官经验走 20004 / 20002 推送，**不塞 vec**
    #     （客户端对 Gold 有单独分支，塞进 vec 会被它当「掉落」再算一遍）
    # GM 的“通关至此”旧实现只写了星级，没走结算。修复后，历史上已经被
    # 那个旧实现写成 3 星的关卡需要补发一次首通奖励。这个内部标志只改变
    # “是否首次”的判定，不降低/重写已有星级，实际奖励仍完整走本函数。
    gm_force_first = bool(ctx.get("_gm_force_first_clear"))
    first3 = (new >= 3 and (old < 3 or gm_force_first))
    first_clear = (old <= 0 or gm_force_first)  # 本组首次通关（含剧情关归一组）
    tutorial_first_clear = (
        base_id == gamedata.STAGE1
        and first_clear
        and bool(gamedata.doc().get("tutorial_mode"))
    )

    # ① 常规掉落：每次通关都给（可重复刷）
    normal = list(rw.get("common_drop") or [])
    if strategy_finish:
        normal.extend((int(iid), int(num))
                      for iid, num in (strategy_finish.get("passRewards") or []))
    # ② 首通奖励：只有第一次
    first_done = list(rw.get("first_drop") or []) if first_clear else []
    # ③ 首通三星：只有「从 <3 涨到 3」那一次
    first_three = list(rw.get("first_three_star_drop") or []) if first3 else []
    # ④ 掉落组额外掉落：**每次通关**都给（与常规掉落并列，可重复刷）
    #
    # ★ [阶段493 补漏] 之前这一路压根没实现，`v3DropReward` 恒空 ——
    #   而客户端 `_SetBattleReward`（lua_dec.bin @27638390）会把它和 `vReward`
    #   一起塞进 `m_NormalRewardList`，也就是说**漏掉它 = 结算面板少一排掉落**。
    #   配置来源是 `Stage.m_DropGroupId`（"组id 权重"）→ `DropGroup.m_DropGroupItemIcon`
    #   （"itemId num …"），详见 cfg469.drop_group_items 的长注释。
    #   ⚠️ 主线 152 关里只有 5 个不同的掉落组，其中 3 个 Icon 列表是**空**的 ——
    #      空表示「本关没有额外掉落」，是正常配置，不是缺失，所以这里不会兜底乱发。
    drop_extra = list(rw.get("drop_group_items") or [])
    equipment_drop = _S500_MODULES.get("equip_drop")
    equipment_materials_handled = False
    if equipment_drop is not None:
        materials = equipment_drop.material_rewards_for_stage(base_id)
        if materials is not None:
            drop_extra = materials
            equipment_materials_handled = True
    import artifact_rewards
    artifact_materials = artifact_rewards.roll(base_id)
    if artifact_materials is not None:
        drop_extra = artifact_materials
    import trial_rewards
    trial_drop = trial_rewards.roll(base_id)
    if trial_drop is not None:
        drop_extra = trial_drop
        normal = trial_rewards.resolve(normal)
        first_done = trial_rewards.resolve(first_done)
        first_three = trial_rewards.resolve(first_three)
    # Some equipment dungeons place the slab reward in a later drop group;
    # merge it after chapter-specific overrides so it cannot be discarded.
    # Equipment and artifact rolls already include slabs at their configured
    # probability. A preview-based topup would turn every missed roll into a hit.
    if not equipment_materials_handled and artifact_materials is None:
        for iid, num in cfg469.slab_drop_items(base_id):
            if not any(int(existing) == int(iid) for existing, _ in drop_extra):
                drop_extra.append((iid, num))

    # 金币 / 指挥官经验：独立于 vec，走货币推送。
    #
    #   ★ [阶段493 ★ 防双计] `m_CommonDrop` 里**本来就有金币**：
    #       1001003: m_GetCoin=250，m_CommonDrop="1,250,250,0"
    #     两者是同一笔（1 = CurrencyType.Gold）。旧逻辑两处都发 → 一次通关 +500。
    #     实测口径：`m_CommonDrop` 是「结算面板要展示的掉落」，`m_GetCoin` 是
    #     「服务端结算要给的金币」，**同源同值**。所以：
    #       · 掉落 vec 用 m_CommonDrop（客户端要显示它）
    #       · 货币入账只走一次：m_CommonDrop 里有 id=1 就用它，否则补 m_GetCoin
    gold_in_drop = sum(n for i, n in normal if int(i) == cfg469.GOLD)
    coin_gain = gold_in_drop or int(rw.get("coin") or 0)
    exp_gain = int(rw.get("cmd_exp") or 0)
    privilege_gold_percent = 0
    # 特权卡只加成关卡常规金币/指挥官经验，不放大首通和章节礼包。
    try:
        import subscription
        if subscription.active():
            privilege_gold_percent = 25
            exp_gain = exp_gain * 125 // 100
    except Exception:  # noqa: BLE001
        pass
    coin_gain = shop_sys.apply_gold_boost(coin_gain,
                                         privilege_percent=privilege_gold_percent)
    # Native GetBattleReward partitions privilege gold out of this total; it
    # does not add the consumable bonus itself. Send exactly what is credited.
    normal = [(iid, num) for iid, num in normal if int(iid) != cfg469.GOLD]
    if coin_gain > 0:
        normal.append((cfg469.GOLD, coin_gain))
    # 道具类奖励入库（滤掉客户端认不出的 id）
    normal = _clean_rewards(normal, "常规掉落 item=%d" % base_id)
    first_done = _clean_rewards(first_done, "首通 item=%d" % base_id)
    first_three = _clean_rewards(first_three, "首通三星 item=%d" % base_id)
    drop_extra = _clean_rewards(drop_extra, "掉落组 item=%d" % base_id)

    # Item 4011 is a hero-EXP battle entitlement. It doubles both hero EXP and
    # hero EXP potions earned from battle; it must not affect commander EXP.
    if shop_sys.hero_exp_boost_active() or pantheon.permanent_percent(1):
        def _double_hero_exp_items(pairs):
            return [(iid, shop_sys.apply_hero_exp_boost(num) if int(iid) == cfg469.HERO_EXP_POTION else num)
                    for iid, num in pairs]
        normal = _double_hero_exp_items(normal)
        first_done = _double_hero_exp_items(first_done)
        first_three = _double_hero_exp_items(first_three)
        drop_extra = _double_hero_exp_items(drop_extra)

    # ★ 四路奖励「展示」与「入账」分开处理 —— 这是本轮最容易做错的一处：
    #   客户端把这几个 vec 当作**结算面板要画的清单**（PushRewars 合并后
    #   逐条 CommonItemPool:SetData），所以货币型（金币1/体力3/钻石4）
    #   也必须留在 vec 里，否则「首通三星：10 钻石」这一行直接不显示。
    #
    #   但**入账只能一次**：gamedata.add_item 内部会把 1/3/4 路由到
    #   add_currency（见 CURRENCY_ITEM 的长注释），若再额外 add_currency
    #   就是双份。所以：
    #     · vec  : 原样保留（含货币）→ 只负责显示
    #     · 入账 : 全部交给 add_item（它自己会分派），**不再额外调 add_currency**
    #     · 金币额外走一遍会因为上面已经算进 coin_gain 而重复 → 排除掉
    voucher = {"coin": 0, "diamond": 0, "energy": 0}

    # 首通掉落中的英雄卡是“获得英雄”的展示载体，不是要留在
    # 背包等玩家手动使用的普通道具。N1-3 的 20010 -> 2010 正是这种情况。
    # 先创建英雄，后面 _credit 只跳过已成功转换的数量；创建失败的
    # 部分仍正常入背包，避免奖励凭空丢失。N1-1 继续使用下方的双英雄特殊逻辑。
    reward_heroes = []
    converted_hero_cards = {}
    if first_clear and not tutorial_first_clear:
        for iid, num in first_done:
            iid, num = int(iid), int(num)
            hero_base = int(cfg469.item_hero_base(iid) or 0)
            if hero_base <= 0 or num <= 0:
                continue
            for _ in range(num):
                created = gamedata.add_hero(hero_base)
                if created is None:
                    break
                reward_heroes.append(created)
                converted_hero_cards[iid] = converted_hero_cards.get(iid, 0) + 1

    def _credit(pairs, skip_gold=False, converted=None):
        """把一路奖励入库，并统计货币增量（只用于推送与日志）。"""
        for iid, num in pairs:
            iid, num = int(iid), int(num)
            if skip_gold and iid == cfg469.GOLD:
                continue
            # 第一关的 20001 是“获得英雄 2001”的展示道具，不属于普通背包。
            if tutorial_first_clear and iid == 20001:
                continue
            if converted:
                used = min(num, int(converted.get(iid, 0) or 0))
                if used > 0:
                    converted[iid] -= used
                    num -= used
                if num <= 0:
                    continue
            gamedata.add_item(iid, num)      # 内部会把 1/3/4 路由到 currency
            fld = {cfg469.GOLD: "coin", cfg469.ENERGY: "energy",
                   cfg469.DIAMOND: "diamond"}.get(iid)
            if fld:
                voucher[fld] += num

    # 常规掉落里的金币已经在 coin_gain 里算过，跳过避免双计
    _credit(normal, skip_gold=True)
    _credit(first_done, converted=converted_hero_cards)
    _credit(first_three)
    _credit(drop_extra)

    starters = []
    team_sync = None
    if tutorial_first_clear:
        # N1-1 里的伏塔斯使用临时 UID 参战；首通后必须和雷克斯一起正式
        # 写入英雄仓，并保存为 N1-2 的官方初始队伍。只发雷克斯会导致
        # N1-2 编队页永久少一人。
        voltus = gamedata.add_hero(gamedata.OFFICIAL_STAGE1_VOLTUS)
        rex = (gamedata.add_hero(gamedata.OFFICIAL_STAGE1_REX)
               if voltus is not None else None)
        if voltus is None or rex is None:
            # 两名必须同时成功，避免存档停在无法继续教程的半成品状态。
            for created in (voltus, rex):
                if created is not None:
                    gamedata.del_hero(created["iHeroId"])
            print("[finish] 第一关首通双英雄创建失败，已回滚本次发放")
        else:
            starters = [voltus, rex]
            starter_team = [
                [voltus["iHeroId"], 1, 0],
                [rex["iHeroId"], 1, 0],
            ]
            gamedata.set_team(1, starter_team)
            # 10603 读取的是进程内队伍缓存；与存档同时更新，避免玩家不经过
            # 手动编辑队伍就直接点“开始”时仍拿到结算前的空队伍。
            import team_store
            team_store.set_team(1, starter_team)
            # 结算后客户端不会主动重拉 10402，保存一份精确快照供 post_push
            # 下发 20243，否则它只知道“获得了两名英雄”，不知道两人已入队。
            team_sync = [1, [list(x) for x in starter_team]]
            gamedata.doc()["tutorial_mode"] = False
            gamedata.doc()["official_starter_v1"] = 1
            gamedata.doc()["official_starter_v4"] = 1
            gamedata.flush()
            print("[finish] 第一关原生教程完成，正式获得伏塔斯 2015 + 雷克斯 2001")

    # 金币：取 common_drop 的那一份（已含首通/三星/掉落组里的金币增量）
    coin_gain += voucher["coin"]
    if coin_gain > 0:
        gamedata.add_currency(coin=coin_gain)
    if exp_gain > 0:
        # 指挥官经验进 currency["cmd_exp"]，推送走 20002（见 post_push）
        gamedata.add_currency(cmd_exp=exp_gain)
    # ★★ [阶段495 ★ 修复「奖励还是拿不到」] 钻石 / 体力也要推 ★★
    #
    #   用户实测：体力扣了、金币动了，但**钻石没到**。
    #   实机日志（play.log seq=99）：
    #       -> Push_SetCoin(通关 +250)      ← 有
    #       -> Push_SetExp(通关 +5)         ← 有
    #       -> Push_SetItem(...)            ← 没有（本关奖励全是货币，正确）
    #       -> Push_SetDiamond(...)         ← **没有**（错！三星奖就是 10 钻石）
    #
    #   根因：`_credit()` 只把货币增量记进 `voucher`，而 `voucher["diamond"]`
    #   与 `voucher["energy"]` **从来没有被用于推送** —— 只有 `voucher["coin"]`
    #   经 `coin_gain` 走到了 20004。于是：
    #       · 钻石入账了（add_item→add_currency 生效，存档里有）
    #       · 客户端顶栏的钻石数字**一个都不动**
    #   1002007/1002008 的三星奖励恰好全是钻石 ⇒ 玩家看到的就是「什么都没给」。
    #
    #   ⇒ 现在把 diamond / energy 也各推一次（绝对值语义，与 20004 一致）。
    diamond_gain = voucher["diamond"]
    energy_gain = voucher["energy"]

    # 合并成一条「本次到账」清单，供 post_push 推 20007。
    #   只放**非货币**道具：1/3/4 走 20004/20005/20006，塞进 20007 会被
    #   客户端当成背包物品去查 CData_Item（能查到，但数量读的是 currency，
    #   两边不一致 → 背包里多出一条永远不改数字的假条目）。
    merged = {}
    for _lst in (normal, first_done, first_three, drop_extra):
        for iid, num in _lst:
            if int(iid) in (cfg469.GOLD, cfg469.ENERGY, cfg469.DIAMOND):
                continue
            merged[int(iid)] = merged.get(int(iid), 0) + int(num)
    reward = sorted(merged.items())

    def _vec(pairs):
        """-> 10606 的 vec:CmdIDNum（空列表给 None，让字段被省略）。"""
        rows = [builders.item(i, n) for i, n in pairs]
        return rows or None

    # ★★ [阶段500 ★ 客户需求「获取装备」的唯一产出口] ★★
    #
    # 【为什么必须在这里】
    #   `Cmd_FinishChallengeInfoSC` **有 tag18 `vEquipReward`**，而从阶段463 到
    #   阶段499 从来没人填过它 —— 也就是说装备奖励那一栏永远是空的，
    #   全项目**没有一条装备产出通道**（装备只能靠 GM 面板发）。
    #   而客户端 `PushRewars` 会把 `vEquipReward` 跟 vReward/v3StarReward 等
    #   一起合并进结算面板（反汇编见本函数顶部第 700 行附近那段），
    #   所以这里是「玩家打完装备本，能不能看见装备进包」的**唯一落点**。
    #
    # 【为什么交给 equip_drop 算，而不是这里自己写】
    #   · 「这一关掉不掉装备」要读 Stage.m_DropGroupId → DropGroup → EquipBase
    #     还要判断哪个 id 在 EquipBase 里真实存在（不在的发了就是空条目）
    #   · 新建实例要走 equip_store.create（属性模型/战力重算都在那边）
    #   · 主线关不掉装备、装备本才掉 —— 这个判定要跟大秘境周期联动
    #   这些都放 equip_drop.py，本函数只负责「拿到列表 → 填字段 → 记住推送」。
    equip_rows = None
    equip_label = ""
    if "equip_drop" in _S500_MODULES:
        try:
            equip_rows, equip_label = _S500_MODULES["equip_drop"].on_stage_finish(
                base_id, new, ctx)
        except Exception as e:  # noqa: BLE001
            if ctx.get('_equip_dungeon_settlement'):
                raise
            print("[finish] equip_drop 产出装备失败（已隔离）: %r" % (e,))
            equip_rows = None

    # ★★ [阶段500] 通关结算的**通用回调** —— 一次结算要通知所有关心它的子系统 ★★
    #
    #   为什么做成「循环调 on_stage_finish」而不是每个子系统写一段 if：
    #     关心「通关了哪一关」的玩法有 5 个（爬塔推进层数、大秘境扣次数+给 buff、
    #     SRPG 副本标记通关、战功殿堂记进度、BossRush 记成绩），
    #     而且以后还会加。每加一个就在 h_stage_finish 里插一段 if，
    #     迟早会出现「插在 return 之后」或「和别的分支互斥」这类错。
    #
    #   契约（每个模块自己实现，自己判「这关归不归我」）：
    #       on_stage_finish(stage_id, score=None, **kw) -> bool | (bool, extra)
    #   但**不强制**所有模块都收这些参数 —— 用 inspect 按形参个数适配：
    #       srpg_dungeon.on_stage_finish(stage_id)                 只收 1 个
    #       tower_climb.on_stage_finish(stage_id, seconds=0, ctx=None)
    #       equip_secret.on_stage_finish(stage_id, score)
    #   硬调 3 个参数会让只收 1 个的模块每次都抛 TypeError（实测过）。
    #     ★ 必须是**幂等**的：同一次结算重复调用不能重复发奖。
    #     ★ 必须自己 try 兜住 —— 但这里仍然包一层，一个子系统炸了不能影响
    #       「金币/经验到账」这种主奖励（阶段487 的教训：一个推送写错吞掉整批）。
    import inspect as _inspect
    for _mod in ("tower_climb", "srpg_dungeon", "equip_secret",
                 "gallery_bossrush", "union_weekboss"):
        _m = _S500_MODULES.get(_mod)
        _fn = getattr(_m, "on_stage_finish", None) if _m else None
        if not callable(_fn):
            continue
        try:
            _sig = _inspect.signature(_fn)
            _pos = [p for p in _sig.parameters.values()
                    if p.kind in (p.POSITIONAL_OR_KEYWORD, p.POSITIONAL_ONLY)]
            # ★ 只把 stage_id 作为位置参数传，其余**一律按名字绑定**。
            #   踩过：tower_climb 的签名是 (stage_id, seconds=0, ctx=None)，
            #   第 2 个位置参数是 **seconds** 而不是 score —— 按位置塞 new
            #   会得到 "got multiple values for argument 'seconds'"。
            #   按名字绑定就与顺序无关了。
            _kw = {}
            if len(_pos) >= 2:
                _p1 = _pos[1].name
                _kw[_p1] = int(wave or 0) if _p1 == "seconds" else new
            if "ctx" in _sig.parameters:
                _kw["ctx"] = ctx
            if "seconds" in _sig.parameters and "seconds" not in _kw:
                _kw["seconds"] = int(wave or 0)
            if "score" in _sig.parameters and "score" not in _kw:
                _kw["score"] = new
            _r = _fn(base_id, **_kw)
            if isinstance(_r, tuple):
                _r = _r[0] if _r else False
            if _r:
                print("[finish] %s 接住了 stage=%d" % (_mod, base_id))
        except Exception as e:  # noqa: BLE001
            print("[finish] %s 回调失败（已隔离）: %r" % (_mod, e))

    chapter_counts = None
    if ctx.get('_equip_dungeon_settlement'):
        import equip_secret
        chapter_counts = equip_secret.chapter_challenge_counts()
    import faction_trial_limits
    if faction_trial_limits.chapter(stage_id):
        chapter_counts = faction_trial_limits.counts()
    body = proto2.enc_wrap(10606, {
        "stSC": {
            "iStageId": stage_id,
            "iScore": new,
            "bFirst3Star": 1 if first3 else 0,
            "iChapterTotalScore": sum(int(v) for v in gamedata.stage_scores().values()),
            "iKillEnemyNum": max(1, int(kills or 0)),
            "uiPassWave": max(1, int(wave or 0)),
            "bSweepValid": 1,
            "iEverCanAutoChallenge": proto2.force0(1 if not stage_dominance.extensions(stage_id)
                or stage_dominance.qualified(stage_id) else 0),
            # ★ 四路奖励各归各位（客户端 PushRewars 合并这 6 个 vec）
            #   v3DropReward 是「掉落组额外掉落」，与 vReward 并列落在
            #   m_NormalRewardList（见本函数顶部注释）。空列表时省略字段，
            #   客户端读到 nil 会当「没有这一路」——这是对的，不是缺失。
            "vReward": _vec(normal),
            "v3FirstDoneReward": _vec(first_done),
            "v3StarReward": _vec(first_three),
            "v3DropReward": _vec(drop_extra),
            # ★ [阶段500] 装备奖励（tag18）。空列表 → 字段省略 → 客户端不画那一栏。
            "vEquipReward": equip_rows or None,
            "mChapterChallengeTimes": chapter_counts,
        },
        # [阶段509] 回显真值（普通战斗 scene=0，与旧行为逐字节一致）
        "iFightSceneType": scene,
    })
    new_heroes = starters + reward_heroes
    ctx["finish"] = {"stage": stage_id, "base": base_id, "score": new,
                     "first3": first3, "first_clear": first_clear,
                     "exp": exp_rows, "reward": reward,
                     "exp_push": exp_push_rows if scene == 2 else exp_rows,
                     "new_heroes": new_heroes,
                     "new_base": [int(h["iBaseId"]) for h in new_heroes],
                     "team_sync": team_sync,
                     "coin": coin_gain, "cmd_exp": exp_gain,
                     "diamond": diamond_gain, "energy": energy_gain,
                     "normal": normal, "first_done": first_done,
                     "first_three": first_three,
                     "drop_extra": drop_extra,
                     "scene": scene,
                     "equip": [int(x.get("iID") or 0) for x in (equip_rows or [])
                               if isinstance(x, dict)]}
    return (body, "FinishChallenge_SC(stage=%d%s star=%d 首3星=%s 首通=%s "
                  "掉落%d 首通%d 三星%d 掉落组%d 装备%d 金币%d 钻石%d 经验%d 经验行=%d)"
            % (stage_id,
               "" if base_id == stage_id else "(剧情关->主线%d)" % base_id,
               new, first3, first_clear,
               len(normal), len(first_done), len(first_three),
               len(drop_extra), len(equip_rows or []),
               coin_gain, diamond_gain, exp_gain, len(exp_rows)))


# ---------------------------------------------------------------- 活动（召唤卡池的载体）
# ★ 阶段479b：用户实测「点召唤，面板闪一下就退回主城」。
#   客户端 Flog 给出判据：`[Error]-没有卡池 @ Form_Lottery.lua:191`，
#   反汇编确认面板用 `mtActivityData():GetLotteryPoolById(poolId)` 取池 ——
#   **卡池是活动 54，靠 50001/50002 下发**，此前我们回空对象 → 面板自关。
def h_act_list(ctx):
    """50001 → 50002：活动列表 —— **四种活动一次发全**。

    ★ 这个 op 曾经被定义了两次（阶段479b 的「卡池+商店」与阶段482 的「功能开放」），
      后定义的覆盖前者 ⇒ 50001 只发功能开放(type=34)、卡池(type=54)整个消失
      ⇒ 玩家点召唤「UI 浮动一下退回主城」+ Flog「没有卡池 @ Form_Lottery.lua:191」。
      现在合并成一个，顺序：功能开放(34) → 商店(44) → 首充(47) → 卡池(54)。

    三条活动各自的必要性：
      · **type=54 卡池**（阶段479b）：`mtActivityData():GetLotteryPoolById(poolId)`
        取不到池 ⇒ `Form_Lottery` 自己 `Hide()`。
      · **type=44 商店**（阶段485b）：`GetShopData()` 只从活动 44 建 m_ShopDataMap，
        没有它 ⇒ 11752 的 626 件商品全被丢弃 ⇒ 点商店同样「浮动一下回主城」。
      · **type=47 首充**：首充页调用 `GetFirstChargeRewards()` 时会读取
        `m_ActData47`；缺少记录会直接索引 nil 并触发全局错误框。
      · **type=34 功能开放**（阶段482）：主城底部入口在 `CData_Func.m_LockState=1`，
        靠活动 34 的 `sClientParamLua` 拿开关（`mtActivityData():GetFunctionData(8)`）
        ⇒ 否则所有入口停在「功能暂未开启」。
    """
    # ① 功能开放（type=34）—— 放最前
    extra = []
    extra_status = []
    try:
        import func_unlock
        if func_unlock.mode() != "off":
            extra.extend(func_unlock.act_list_sc().get("vActivity") or [])
    except Exception as e:  # noqa: BLE001
        print("[act] func_unlock 构造失败（其余活动照常）: %r" % (e,))
    # ② 商店活动（type=44）
    try:
        import shop_activity
        rec = shop_activity.activity_record(
            limit=int(os.environ.get("WOR_SHOP_ACT_LIMIT", "0") or 0))
        if rec:
            extra.append(rec)
            st = shop_activity.activity_status()
            if st:
                extra_status.append(st)
    except Exception as e:  # noqa: BLE001
        print("[shop] 商店活动构造失败（其余活动照常）: %r" % (e,))
    # ③ 首充活动（type=47）—— 使用与当前 1101002 商品同批的官服记录
    try:
        import first_charge_activity
        rec = first_charge_activity.activity_record()
        if rec:
            extra.append(rec)
            st = first_charge_activity.activity_status()
            if st:
                extra_status.append(st)
    except Exception as e:  # noqa: BLE001
        print("[shop] 首充活动构造失败（其余活动照常）: %r" % (e,))
    import event_activity
    extra.extend(event_activity.activity_records())
    extra_status.extend(event_activity.status_records())
    import battle_pass
    extra.extend(battle_pass.activity_records())
    extra_status.extend(battle_pass.status_records())
    # ActivityType 77 is the Treasure Coast / Pirate Invasion event.
    try:
        import pirate_activity
        if pirate_activity.active():
            extra.append(pirate_activity.activity_record())
            extra_status.append(pirate_activity.activity_status())
    except Exception as e:  # noqa: BLE001
        print("[act] 海盗入侵活动构造失败（其余活动照常）: %r" % (e,))
    # ④ 卡池（type=54）—— 由 sc_get_list 内部按 _pool_ids() 生成
    body = actserv.sc_get_list(extra=extra, extra_status=extra_status)
    recs = actserv.activity_records()
    return (body, "Act_GetList_SC(卡池%d个 type=54 %s + 功能开放/商店/首充 %d 条)"
            % (len(recs), [r["iActivityId"] for r in recs], len(extra)))


def h_act_status(ctx):
    """50003 → 50004：按活动 id 取状态（卡池那个百分比在这里）。"""
    want = _cs_all_ints(_top(ctx.get("cs")))
    import event_activity
    statuses = actserv.status_records() + event_activity.status_records()
    import battle_pass
    statuses.extend(battle_pass.status_records())
    import pirate_activity
    if pirate_activity.active():
        statuses.append(pirate_activity.activity_status())
    import first_charge_activity
    first_charge_status = first_charge_activity.activity_status()
    if first_charge_status:
        statuses.append(first_charge_status)
    if want:
        statuses = [r for r in statuses if int(r['iActivityId']) in want]
    return (proto2.enc_wrap(50004, {'vStatus': statuses}),
            "Act_GetStatusById_SC(%s)" % (want or "全部"))


# ---------------------------------------------------------------- 召唤（抽卡）
# ★ 阶段479：整条召唤链路由 gacha.py 实现（卡池/概率/保底/记录/累计/觉醒/魔兵）。
#   旧实现（阶段467 的 gamedata.lottery_roll）是「从全部英雄里随机」的占位，
#   与卡池配置无关，已被替换。这里只做「请求解析 → gacha → SC 字节 → ctx 交接」。
def h_lottery(ctx):
    top = _top(ctx.get("cs"))
    pool = _int(top, 0, 1) or 1
    count = _int(top, 1, 1) or 1
    # ★ 阶段496：10701 tag3 = bUseNewRoleFree。客户端点「免费」时置 1，
    #   服务端据此走「新手每日免费」分支（不扣费 + 记今天已用 + 回推 20134）。
    #   注意 tag3 在 proto 里是 `tc=1`（负整型位），解析出来可能是 T_POS 也可能是
    #   T_NEG —— `_int` 只认 T_POS，所以这里单独读一次两种都收。
    _f = _field(top, 3)
    _use_free = bool(_f and _f.typ in (T_POS, T_NEG) and int(_f.value or 0))
    # ★★ 阶段497：10701 tag2 = vUsed —— **客户端自己声明的本次消耗** ★★
    #   实机请求体（十连）：`52 01 | 70 00 08 01 0a 80` = 1 条 {iID:8, iNum:10}
    #   即「花 10 个召唤水晶」。召唤界面按钮文案也是按这个算的（水晶×10）。
    #   旧实现完全不读它，改按配置 `m_ItemExpend2=[4,88]` 扣**钻石** ——
    #   于是玩家看到「按钮写水晶×10，抽完水晶没少」，就是「抽数不消耗、能无限抽」。
    #   元素是 CmdIDNum{iID(tag0), iNum(tag1)}，和 _ints() 的「纯整数 vec」不是一回事。
    _used = []
    _fu = _field(top, 2)
    if _fu is not None and _fu.typ == T_VEC:
        for _el in (_fu.value[1] or []):
            if not hasattr(_el, "value"):
                continue
            _d = {k.tag: k.value for k in _el.value}
            _used.append((_d.get(0), _d.get(1)))
    res = gacha.draw(pool, count, use_new_role_free=_use_free, used_items=_used,
                     strict_pay=True, strict_activity=True)
    ctx["lottery"] = res
    # ★ 阶段5xx-fix：**失败也必须带上本池进度**。
    #   以前失败直接 `enc_wrap(10702, {})`（2 字节空包），客户端那一帧什么都读不到，
    #   保底面板保持旧值 0；而 `post_push` 又因为拿不到 pity 不推 20157。
    #   实测活档日志里两条抽卡（20.918 / 35.254）返回的都是 `明文54B` 的**空 SC 前缀**，
    #   也就是说用户在游戏里连点都没抽成 —— 面板当然一直是 0。
    if not res.get("pity"):
        try:
            res["pity"] = gacha.pity_snapshot(pool)
        except Exception:  # noqa: BLE001
            pass
    if not res.get("ok"):
        # 失败也要把本池进度回给客户端（vReward 恒发空表），不要让面板停在 0。
        return (gacha.sc_random(res), "Lottery_Random_SC(%s)" % res.get("msg"))
    return (gacha.sc_random(res), "Lottery_Random_SC(%s)" % res["msg"])


def h_lottery_cum(ctx):
    """10703 claims all reached milestones, never re-grants the last tier."""
    result = gacha.claim_cumulative()
    cid, reward = result["id"], result["reward"]
    ctx["lottery_cum"] = result
    return (gacha.sc_get_cumulative(reward, cid),
            "Lottery_GetCumulativeReward_SC(id=%d %d 项)" % (cid, len(reward)))


def _cs_all_ints(fields):
    """把 CS 顶层字段里的整数**递归**收集出来（用于「按池过滤」这类参数）。

    ★ 三个坑，都踩过：
      1) 客户端传单个 poolId 时可能是 **Pos 标量**，对 int 迭代会抛 TypeError，
         被上层 except 吞掉后「按池过滤」静默退化全量（阶段479 验收实测）。
      2) sdp 解析出来的 **vec/map 字段值是 `(count, [Field…])` 二元组**，不是元素表 ——
         直接把元组当列表迭代会把 **count 当成第一个值**（实测把 `[20048]` 读成 `[1]`）。
      3) 名字不能叫 `_ints` —— 本文件已有一个 `_ints(fields, tag)`，重名会把
         10603 等既有调用点打崩（`_ints() takes 1 positional argument but 2 were given`）。
    """
    out = []

    def collect(v, depth=0):
        if depth > 4 or v is None:
            return
        if hasattr(v, "tag") and hasattr(v, "value"):          # Field
            collect(v.value, depth + 1)
            return
        if (isinstance(v, tuple) and len(v) == 2 and isinstance(v[0], int)
                and isinstance(v[1], (list, tuple))):          # vec/map: (count, elems)
            collect(v[1], depth + 1)
            return
        if isinstance(v, (list, tuple)):
            for x in v:
                collect(x, depth + 1)
            return
        try:
            out.append(int(v))
        except Exception:  # noqa: BLE001
            pass

    for f in fields or []:
        collect(getattr(f, "value", None))
    return out


def h_lottery_fixdl(ctx):
    """10705 固定英雄下载完成（客户端报下载完毕），无内容可回。"""
    ids = _cs_all_ints(_top(ctx.get("cs")))
    return (gacha.enc_wrap(10706, {}), "Lottery_FixedHeroIdDownloadFinish_SC(%d 池)"
            % len(ids))


def h_lottery_fixget(ctx):
    """10707 取固定英雄列表（客户端按池 id 问）。"""
    want = _cs_all_ints(_top(ctx.get("cs")))
    m = gacha.fixed_lists(want) if want else gacha.fixed_lists()
    return (gacha.sc_fixed_list(m), "Lottery_GetFixedHeroIdList_SC(%s%d 池)"
            % ("过滤%s -> " % (want,) if want else "", len(m)))


def h_lottery_must(ctx):
    """10709 取必得五星计数（客户端按池 id 问）。

    ★★ 阶段5xx-fix ★★：以前只要客户端问了某个池，就用 `must_five_map().get(池)`
      兜底，查不到就**返回 {iID:0, iNum:0}** —— 也就是「保底进度 = 0」。
      而 `must_five_map()` 只覆盖 `_init_pool_ids()`（限量 64 个）里的池，
      玩家抽的活动池大多不在里面，于是界面上永远是 0（用户实测的那个 bug）。
      现在：问哪个池就**当场按那个池的存档算**；没问（空 CS）才发全量。
    """
    pool = _int(_top(ctx.get("cs")), 0, 0)
    if pool:
        m = {int(pool): gacha._must_five_one(int(pool))}
    else:
        m = gacha.must_five_map()
    return (gacha.sc_must_five(m), "Lottery_GetMustFiveNum_SC(%d 池%s)"
                                     % (len(m), " 池%d" % pool if pool else ""))


def h_lottery_choose_up(ctx):
    """10711 选 UP 英雄：兼容客户端提交 itemId，并让选择真正影响抽取。"""
    top = _top(ctx.get("cs"))
    pool = _int(top, 0, 0)
    raw = _int(top, 1, 0)
    ok, echo_id, bid = gacha.set_chosen_up(pool, raw) if pool else (False, raw, 0)
    if ok:
        gamedata.flush()
    else:
        ctx["response_code"] = 1
    # 客户端提交并按 CData_Item 回显英雄物品 ID（例如 20233），
    # 服务端内部仍使用标准化后的 baseId 计算抽取权重。
    return (gacha.sc_choose_up(pool, gacha.chosen_up_item_id(gacha.pool(pool))),
            "Lottery_ChooseUpHero_SC(pool=%d raw=%d base=%d %s)"
            % (pool, raw, bid, "ok" if ok else "rejected"))


def h_lottery_awake(ctx):
    """10713 觉醒保底兑换：分数要够 m_AwakeExchangeNum（配置全为 2）。"""
    top = _top(ctx.get("cs"))
    pool = _int(top, 0, 0)
    item = _int(top, 1, 0)
    grp = gacha.awake_group_of(pool) if pool else 0
    st = gacha.state()
    need = 0
    for a in gacha.cfg()["awake"]:
        if a["id"] == grp:
            need = int(a["exchange_num"] or 0)
    score = int(st["awake"].get(str(grp), 0))
    if grp and need and score >= need:
        st["awake"][str(grp)] = score - need
        if item:
            gamedata.add_item(item, 1)
        gamedata.flush()
        return (gacha.sc_awake_exchange(),
                "Lottery_AwakePityExchagne_SC(组%d 花%d 分 余%d)" % (grp, need, score - need))
    return (gacha.sc_awake_exchange(),
            "Lottery_AwakePityExchagne_SC(组%d 分不足 %d/%d)" % (grp, score, need))


# ---------------------------------------------------------------- 魔兵召唤
def h_soldier_lottery(ctx):
    import soldier
    return soldier.h_draw(ctx)


def h_soldier_cum(ctx):
    import soldier
    return soldier.h_cumulative(ctx)


def h_soldier_record(ctx):
    import soldier
    return soldier.h_record(ctx)


# ---------------------------------------------------------------- 邮件
def _mail_to_cmd(m):
    items = [(a, b) for a, b in (m.get("items") or [])]
    return builders.mail(
        m["iMailId"], m.get("sTitle", ""), m.get("sContent", ""),
        items=items if not m.get("claimed") else None,
        from_name=m.get("sFrom", "系统"),
        mtype=m.get("iType", 1),
        send_time=m.get("iTime"),
        has_attach=(bool(items) and not m.get("claimed")),
    )


def h_mail_list(ctx):
    import daily_resource_mail
    daily_resource_mail.ensure_due()
    box = gamedata.mail_box()
    mails = [_mail_to_cmd(m) for m in box]
    new_num = {1: sum(1 for m in box if not m.get("read"))}
    attach = sum(1 for m in box if m.get("items") and not m.get("claimed"))
    body = builders.mail_list_sc(mails, page=1, total=len(box),
                                 new_num=new_num, display=1,
                                 attach_num=attach)
    return (body, "Mail_GetMail_SC(%d 封 未读=%d 附件=%d)"
            % (len(box), new_num[1], attach))


def h_mail_read(ctx):
    mid = _int(_top(ctx.get("cs")), 0, 0)
    m = gamedata.get_mail(mid)
    if m:
        m["read"] = True
        gamedata.flush()
    return (proto2.enc_wrap(10804, {}), "Mail_ReadMail_SC(%d)" % mid)


def h_mail_del(ctx):
    fields = _top(ctx.get("cs"))
    # vMailId 是列表类型，取出所有要删除的邮件 ID
    mail_ids = _ints(fields, 0)
    print(f"[DEBUG] h_mail_del, mail_ids={mail_ids}")
    deleted = 0
    for mid in mail_ids:
        if gamedata.del_mail(mid):
            deleted += 1
    if deleted > 0:
        gamedata.flush()
    # 响应也要返回 vMailId 列表
    return (proto2.enc_wrap(10806, {"vMailId": mail_ids}), "Mail_DelMail_SC(删除%d封)" % deleted)


def h_mail_attach(ctx):
    mid = _int(_top(ctx.get("cs")), 0, 0)
    got = gamedata.claim_mail(mid)
    if got is None:
        return (builders.mail_rcv_attach_sc(mid, []),
                "Mail_RcvMailAttach_SC(%d 无可领)" % mid)
    # ★ [阶段495] 邮件附件也要推。以前只回 SC（SC 里带奖励列表），
    #   但**没有任何推送** ⇒ 邮件里的体力/金币到不了顶栏（第三种「发了收不到」）。
    #   统一走 builders.reward_pushes（与关卡结算/任务领奖同一处实现）。
    try:
        ctx["mail_pushes"] = list(builders.reward_pushes(
            [(int(i), int(n)) for i, n in got]))
    except Exception as e:  # noqa: BLE001
        print("[mail] 构造附件推送失败: %r" % (e,))
    return (builders.mail_rcv_attach_sc(
        mid, [builders.item(i, n) for i, n in got]),
        "Mail_RcvMailAttach_SC(%d +%d 项)" % (mid, len(got)))


def h_mail_hasnew(ctx):
    box = gamedata.mail_box()
    new_num = {1: sum(1 for m in box if not m.get("read"))}
    return (proto2.enc_wrap(10812, {"mNewMailNum": new_num}),
            "Mail_HasNewMail_SC(%d)" % new_num[1])


def h_mail_attach_all(ctx):
    ids, reward = gamedata.claim_all_mail()
    # 同上：一键领取也要推（用户最常用的就是这个按钮）。
    try:
        ctx["mail_pushes"] = list(builders.reward_pushes(
            [(int(i), int(n)) for i, n in reward]))
    except Exception as e:  # noqa: BLE001
        print("[mail] 构造一键领取推送失败: %r" % (e,))
    return (builders.mail_rcv_all_sc(ids, [builders.item(i, n) for i, n in reward]),
            "Mail_RcvAllMailAttach_SC(%d 封 +%d 项)" % (len(ids), len(reward)))


# ---------------------------------------------------------------- 章节星级奖励
def h_draw_chapter_score_reward(ctx):
    """10615 领取章节星级奖励（主线进度条奖励）。"""
    cs = _top(ctx.get("cs"))
    chapter_id = _int(cs, 0, 0)
    required_score = _int(cs, 1, 0)
    reward_cfg = _chapter_score_reward_cfg(chapter_id)
    records = _chapter_score_reward_records()
    claimed = records.setdefault(chapter_id, [])
    rewards = []
    total_score = _chapter_total_score(chapter_id)

    # The current client omits tag 1 (iScore) and sends only the chapter id.
    # In that wire shape, claim every reached tier that is still outstanding.
    # Keep accepting an explicit score for tools and older client builds.
    if required_score:
        claim_scores = ([required_score]
                        if required_score in reward_cfg and
                        required_score <= total_score and
                        required_score not in claimed else [])
    else:
        claim_scores = [score for score in sorted(reward_cfg)
                        if score <= total_score and score not in claimed]

    if claim_scores:
        for score in claim_scores:
            for item_id, count in reward_cfg[score]:
                # Chapter progress stamina is an immediate reward, like a
                # stamina potion or purchase.  It must remain visible above
                # the natural recovery cap; deferring the overflow to
                # ``energy_pending`` makes a claimed reward appear lost.
                gamedata.add_item(
                    item_id,
                    count,
                    allow_energy_overcap=(int(item_id) == cfg469.ENERGY),
                )
                rewards.append((item_id, count))
        claimed.extend(claim_scores)
        claimed[:] = sorted(set(claimed))
        gamedata.doc().setdefault("chapter_score_reward", {})[
            str(chapter_id)] = list(claimed)
        gamedata.flush()
        ctx["chapter_reward_items"] = list(rewards)

    v_reward = [builders.item(i, n) for i, n in rewards]
    resp = proto2.enc_wrap(10616, {
        "vReward": v_reward,
        "iChapter": chapter_id,
        "vChapterTotalScoreRewardRecord": list(claimed),
    })

    try:
        with open(r"D:\BaiduNetdiskDownload\cxswz\chapter_reward_debug.log", "a", encoding="utf-8") as f:
            f.write("  response: hex=%s, len=%d, chapter=%d, score=%d, "
                    "claim_scores=%s, claimed=%s, rewards=%s\n" % (
                        resp.hex(), len(resp), chapter_id, required_score,
                        claim_scores, claimed, rewards))
    except Exception:
        pass

    return (resp, "Stage_DrawChapterScoreReward_SC(chapter=%d score=%d +%d项)" %
            (chapter_id, required_score, len(rewards)))


def h_draw_chapter_type_score_reward(ctx):
    import trial_star_rewards
    return trial_star_rewards.h_claim(ctx)


# ---------------------------------------------------------------- 背包
def h_item_list(ctx):
    # [阶段475 ★] 装备/神器的 Item 记录也必须下发。
    #   现象：背包里装备格空白、右侧详情没图标没数值、无法穿戴，
    #         客户端 Flog 刷「【CData_Item】主键不能为nil」。
    #   根因：mtItemData 的配置缓存靠 10302 的 vItemList 填充。
    #         旧版只发 gamedata.items() 里那 3 种（金币/钻石/体力药水），
    #         9 件装备的 itemId 不在其中 -> EquipUIHelper 里
    #         GetItemCfgById(iItemId) 查不到 -> 主键 nil -> 格子画不出来。
    #   这里把装备与神器对应的 itemId 一并塞进去（数量 1），
    #   让客户端先有配置，再谈渲染属性。
    it = dict((int(k), int(v)) for k, v in gamedata.items().items() if int(v) > 0)
    for e in gamedata.equips():
        it.setdefault(int(e["iItemId"]), 1)
    for a in gamedata.artifacts():
        it.setdefault(int(a["iItemId"]), 1)
    rows = [{"iItemId": k, "iNum": v} for k, v in sorted(it.items())]
    # ★ [阶段493] 体力懒恢复的挂载点之一。
    #   为什么挂 10301：客户端登录后必发背包列表（`Role_Init` 之后第一件事），
    #   是本项目里**最稳定的「玩家刚上线」信号**。挂在这里等价于「登录时补体力」，
    #   但不需要在双服务端里再加一条登录分支（那层改动面太大）。
    #   恢复量由 post_push 通过 20006 推回（见 energy_recover 分支）。
    try:
        gained = gamedata.recover_energy()
        if gained:
            ctx["energy_recover"] = gained
    except Exception as e:  # noqa: BLE001
        print("[stage] 体力恢复失败: %r" % (e,))
    return (proto2.enc_wrap(10302, {
        "vItemList": rows,
        "iBagLimit": int(os.environ.get("WOR_BAG_LIMIT", "500")),
    }), "Item_GetList_SC(%d 种)" % len(rows))


# ---------------------------------------------------------------- 装备/神器
def h_equip_list(ctx):
    # [阶段475 ★] 属性必须带出去。
    #   旧版只传 uid/itemId/level/star/heroId，vMasterAttrList / vViceAttrList 全丢，
    #   客户端拿到的是「没有属性的装备」：背包里没图标、没数值、不能穿戴。
    rows = []
    for e in gamedata.equips():
        ma = [(a["iAttrId"], a["iValue"]) for a in (e.get("vMasterAttrList") or [])]
        va = [(a["iAttrId"], a["iValue"]) for a in (e.get("vViceAttrList") or [])]
        rows.append(builders.equip(
            e["iItemUid"], e["iItemId"],
            level=e.get("iLevel", 1), star=e.get("iStarLvl", 1),
            hero_id=e.get("iHeroId", 0), locked=bool(e.get("bLocked")),
            master_attr=ma, vice_attr=va,
            intensify_exp=e.get("iIntensifyExp", 0),
            vary_effect=e.get("iVaryEffectId", 0),
        ))
    return (builders.equip_list_sc(rows), "Equip_GetList_SC(%d 件)" % len(rows))


def h_artifact_list(ctx):
    rows = [builders.artifact(a["iItemUid"], a["iItemId"],
                              level=a.get("iLevel", 1),
                              stage_lvl=a.get("iStageLvl", 1),
                              hero_id=a.get("iHeroId", 0))
            for a in gamedata.artifacts()]
    return (builders.artifact_list_sc(rows),
            "Artifact_GetList_SC(%d 件)" % len(rows))


# ---------------------------------------------------------------- 穿脱装备
# [阶段475] Cmd_Equip_PutOn_CS(21325) / PutOff_CS(21327)
#   结构（proto_all 实测）：{ vItemUids(tag0, vector<int>), stHeroId(tag1), bShortcut(tag2) }
#   之前没处理 -> 客户端点「穿戴」后服务端回空 SC，装备不会挂到英雄身上，
#   表现为「无法装备上人物」。这里把 iHeroId 落到存档，并在 SC 里回同样的空结构。
def _parse_put_cs(cs):
    """解 PutOn/PutOff 请求，返回 (uids, hero_id)。"""
    top = _top(cs)
    uids = []
    hero_id = 0
    f0 = _field(top, 0)
    if f0 is not None and f0.typ == T_VEC:
        cnt, items = f0.value
        for it in items:
            if it.typ == T_POS:
                uids.append(int(it.value))
    hid = _int(top, 1, 0)
    if hid:
        hero_id = int(hid)
    return uids, hero_id


def h_equip_put_on(ctx):
    uids, hero_id = _parse_put_cs(ctx.get("cs") or b"")
    n = 0
    for e in gamedata.equips():
        if int(e["iItemUid"]) in uids:
            e["iHeroId"] = hero_id
            n += 1
    gamedata.flush()
    return (proto2.enc_wrap(21326, {}),
            "Equip_PutOn_SC(穿上 %d 件 -> hero=%s)" % (n, hero_id))


def h_equip_put_off(ctx):
    uids, hero_id = _parse_put_cs(ctx.get("cs") or b"")
    n = 0
    for e in gamedata.equips():
        if int(e["iItemUid"]) in uids:
            e["iHeroId"] = 0
            n += 1
    gamedata.flush()
    return (proto2.enc_wrap(21328, {}),
            "Equip_PutOff_SC(卸下 %d 件)" % n)


# ---------------------------------------------------------------- 商店
# ★ 阶段469：商品改用客户端真实配置表（CData_Shop，628 行 / 498 件在售），
#   不再自造 2 件。shop469.shop_products() 会解析 m_PriceIdAndNum
#   （形如 '25 50' = 货币 itemId 25 / 数量 50），并带上 item 表里的名称与图标资源名。
#
# ⚠️ 阶段484 修正：`vAllProduct` 元素是 `CmdShopItem{iProductId,iNextFreshTime,
#   iHasBuyNum,iExpireTime}` —— 元素里只认 **productId**（不是 itemId，也不装价格）。
#   旧实现把 (itemId, 数量, 价格) 塞进 CmdIDNum 形态，字段名全部不匹配 → 元素被编成
#   空 SBeg，实测 `70 50 01 70 80 80`，客户端按 iProductId=0 查货架 ⇒ 商店空货架。
#   商品内容（给什么/多少钱）由客户端自己的货架配置查，服务端只需报「哪些 productId 在售」。
def _fallback_shop_items():
    """表读不到时的保底商品（仍用真实 item id，避免空白商店）。"""
    return [(cfg469.GOLD, 500, 100), (cfg469.DIAMOND, 10, 50)]


# [阶段482 ★] 活动列表 —— 只为下发「功能开放」那一条（活动类型 34）。
#
# 【为什么一个「活动」接口要放在功能解锁这里】
#   主城底部那些入口（主线 8 / 商店 11 / 英雄 12 / 召唤 13 / 公会 36 / 魔兵 143…）
#   在 `CData_Func` 里是 `m_LockState=1` —— 意思是「默认锁定，等业务层送开关」。
#   客户端判断链（反汇编确证）：
#       IsFunctionUnlock_Quest -> mtFunctionData():IsUnlock(8)
#         -> FunctionData:_CheckUnlock(cfg)
#            -> mtActivityData():GetFunctionData(8)        ← 读的是**活动数据**
#            -> _CheckCondition(cfg.vCondition, cfg.iConditionRelation)
#   而 `mtActivityData` 里那份配置只来自 **活动 34（ActivityType_FuncEntranceControl）** 的
#   `sClientParamLua`（客户端用 `load("do local _ ="..s.." return _ end")` 求值，
#    见 common/functions main/51），内容形如
#       {mFunctionControl={{iFuncId=8,iOpenState=1,iConditionRelation=1}, …}}
#   本服从第一版起没处理过 50001，活动列表一直是空兜底 ⇒ 开关永远送不到。
#
#   ★ 走过的弯路：先试了 10102 的 vFunctionControl(tag100)。编码完全正确
#     （与 proto2 逐字节对拍通过），但实测无效 —— 它进的是
#     PlayerData.m_FunctionControlMap，和判定要读的 mtActivityData 不是同一张表。
#     证据：探针 `_docs/rq482.out` 里 `GetFunctionData(8)=nil`。那条路保留成
#     `WOR_FUNC_UNLOCK=ri` 的对照实验，默认不发。
#
#   ★ 阶段486：这个函数曾经**又定义了一遍 h_act_list**（就在下面），把上面那个
#     真正发卡池的版本覆盖掉 ⇒ 50001 只剩 type=34、卡池整个消失 ⇒
#     「点召唤 UI 浮动一下退回主城」+ Flog「没有卡池」。
#     现在没有重复定义了：功能开放那段逻辑已并入上方的 h_act_list（一次发 34/44/54）。
#     改这里之前请先 grep `def h_act_list` 确认只有一处。


def h_shop_list(ctx):
    prods = []
    try:
        limit = int(os.environ.get("WOR_SHOP_LIMIT", "0") or 0)
        for p in shop469.shop_products(limit=(limit or None)):
            # 元素只要 productId；数量/价格由客户端货架配置决定
            prods.append(builders.shop_item(p["productId"]))
    except Exception as e:  # noqa: BLE001
        print("[shop] shop469 读取失败，回落保底商品: %r" % (e,))
    if not prods:
        # 保底商品没有真实 productId，用 item id 当 productId 是**错的**；
        #   宁可下发空货架也不发错 id（客户端会查不到 → 刷配置错误日志）。
        prods = []
    n_all = 0
    try:
        n_all = shop469.product_num()
    except Exception:  # noqa: BLE001
        pass
    return (builders.shop_list_sc(prods),
            "Shop_GetList_SC(下发%d/在售%d)" % (len(prods), n_all))


# ---------------------------------------------------------------- 改名
def h_set_name(ctx):
    """10105 Cmd_Role_SetName_CS - 玩家改名"""
    import time
    from sdp import T_STR

    top = _top(ctx.get("cs"))
    name = ""
    f = _field(top, 0)  # sName 在 tag 0

    if f and f.typ == T_STR:
        val = f.value or ""
        # bytes 类型需要解码成字符串
        if isinstance(val, bytes):
            name = val.decode("utf-8", errors="replace")
        else:
            name = str(val)
    name = name[:32]

    # 更新 player_profile.name
    import state
    pp = state.get("player_profile") or {}
    pp["name"] = name
    state.set("player_profile", pp)
    state.save()

    # 同时更新 meta.name
    meta = state.get("meta") or {}
    meta["name"] = name
    state.set("meta", meta)
    state.save()

    # 消耗一张改名卷轴（道具 ID 5001）
    import gamedata
    gamedata.add_item(5001, -1)
    gamedata.flush()

    # 返回响应 10106
    body = proto2.enc_wrap(10106, {"sName": name})
    return (body, "Role_SetName_SC(%s, -1改名卷轴)" % name)


def h_set_birthday(ctx):
    """10171 Cmd_Role_SetBirthDay_CS - 设置生日（首次设置送50钻石）"""
    top = _top(ctx.get("cs"))
    month = _int(top, 0, 1)
    day = _int(top, 1, 1)

    # 限制范围
    month = max(1, min(12, month))
    day = max(1, min(31, day))

    # 首次设置看「原来的生日是不是 0」——和客户端 HasSetBirthday() 同一判据。
    #   旧写法只看 birthday_set 标志位，而该标志位在存档里从来没人写过，
    #   于是每次改生日都被当成首次、每次都发 50 钻石。
    import state
    import gm_profile
    is_first_set = not gm_profile.is_birthday_set()
    mods = int(gm_profile.profile().get("birth_modify_count") or 0)

    # 写 player_profile（gm_profile 是唯一真源，10102 登录时从这里回放）
    pp, _ = gm_profile.set_birthday(month, day)
    if not is_first_set:
        pp["birth_modify_count"] = mods + 1
        state.set(gm_profile.KEY, pp)

    # meta 里同步一份，只给「按 meta 读数」的老路径查
    meta = state.get("meta") or {}
    meta["birth_month"] = month
    meta["birth_day"] = day
    state.set("meta", meta)

    state.save()

    # 首次设置生日，送50钻石
    if is_first_set:
        import gamedata
        import cfg469
        gamedata.add_item(cfg469.DIAMOND, 50)
        gamedata.flush()
        # 写标记，供 post_push 推送钻石更新
        ctx["birthday_diamond"] = 50

    # 返回响应 10172
    body = proto2.enc_wrap(10172, {})
    return (body, "Role_SetBirthDay_SC(%d-%d, %s)" % (month, day, "首次+50钻石" if is_first_set else "修改"))


def h_birthday_reward(ctx):
    """59901 Cmd_Act_Birthday_GetReward_CS - 领取生日奖励"""
    import gamedata
    import cfg469

    # 给玩家加50钻石
    gamedata.add_item(cfg469.DIAMOND, 50)
    gamedata.flush()

    # 返回响应 59902
    body = proto2.enc_wrap(59902, {})
    return (body, "Act_Birthday_GetReward_SC(+50钻石)")


def h_get_notice(ctx):
    """10139 Cmd_Role_GetNotice_CS - 获取公告列表"""
    # 返回空的公告列表
    body = proto2.enc_wrap(10140, {"vNoticeData": []})
    return (body, "Role_GetNotice_SC(无公告)")


def h_set_common_flag(ctx):
    """10229 保存客户端的通用已查看标记，供下次登录原样恢复。"""
    value = int(_int(_top(ctx.get("cs") or b""), 0, 0))
    # 协议字段是 uint64。保留客户端提交的完整位图，不能把未知位强制置 1，
    # 否则会连带清除设置入口以外的红点。
    value = max(0, min(value, (1 << 64) - 1))
    gamedata.doc()["common_flag"] = value
    gamedata.flush()
    return (proto2.enc_wrap(10230, {}),
            "Role_SetCommonFlag_SC(%d)" % value)


def h_login_cg_view(ctx):
    """10233：保存已观看登录剧情，并回放完整去重列表。"""
    show_id = _int(_top(ctx.get("cs") or b""), 0, 0)
    records = gamedata.doc().setdefault("login_cg_records", [])
    if not isinstance(records, list):
        records = []
        gamedata.doc()["login_cg_records"] = records
    if show_id > 0 and show_id not in records:
        records.append(show_id)
        gamedata.flush()
    return (proto2.enc_wrap(10234, {"vLoginCGRecords": records}),
            "Role_LoginCG_View_SC(%s)" % records)


def h_set_face(ctx):
    """10107 Cmd_Role_SetFaceId_CS - 设置头像"""
    top = _top(ctx.get("cs"))
    face_id = _int(top, 0, 1)

    # 保存到 player_profile
    import state
    pp = state.get("player_profile") or {}
    pp["face_id"] = face_id
    state.set("player_profile", pp)
    state.save()

    # 返回响应 10108
    body = proto2.enc_wrap(10108, {"iFaceId": face_id})
    return (body, "Role_SetFace_SC(%d)" % face_id)


def h_set_face_frame(ctx):
    """10181 Cmd_Role_SetFaceFrameId_CS - 设置头像框"""
    top = _top(ctx.get("cs"))
    frame_id = _int(top, 0, 0)

    # 保存到 player_profile
    import state
    pp = state.get("player_profile") or {}
    old_frame_id = int(pp.get('face_frame_id') or 0)
    pp["face_frame_id"] = frame_id
    if frame_id != old_frame_id:
        try:
            import hero_cfg
            frame = next((r for r in hero_cfg._rows('RoleHeadFrame') if int(r['ID']) == frame_id), None)
            item_id = int((frame or {}).get('m_HeadItemId') or 0)
            if frame_id == 0 or (frame and (item_id == 0 or gamedata.item_count(item_id) > 0)):
                import questengine
                questengine.track('frame_change')
        except Exception:  # noqa: BLE001
            pass
    state.set("player_profile", pp)
    state.save()

    # 返回响应 10182
    body = proto2.enc_wrap(10182, {"iFaceFrameId": frame_id})
    return (body, "Role_SetFaceFrame_SC(%d)" % frame_id)


# ---------------------------------------------------------------- 分发表
import player_profile

HANDLERS = {
    **player_profile.HANDLERS,
    10105: h_set_name,
    10107: h_set_face,
    10139: h_get_notice,
    10171: h_set_birthday,
    10181: h_set_face_frame,
    10233: h_login_cg_view,
    10229: h_set_common_flag,
    10615: h_draw_chapter_score_reward,
    10621: h_draw_chapter_type_score_reward,
    59901: h_birthday_reward,
    50001: h_act_list,
    50003: h_act_status,
    11001: local_chat.init,
    10401: h_hero_list,
    10403: h_hero_edit_team,
    10411: h_hero_set_show,
    10489: h_hero_enlarge,
    10493: h_hero_get_camp_reward,
    10409: hero_handlers.h_hero_like,
    10485: hero_handlers.h_hero_lock,
    # [阶段489 ★] 英雄养成的 10 个 op 全部转给 hero_handlers。
    #   为什么必须接：这 10 个 op 以前落到通用兜底（回 `70 80` 空对象），
    #   客户端点了「升级/升星/升技能/升华/觉醒」拿到空 SC，
    #   自己的状态机停在原地 -> 玩家看到的就是「按钮点了没反应」。
    #   分层：hero_cfg（配置真值）→ hero_growth（引擎）→ hero_handlers（协议）。
    10465: hero_handlers.h_level_up,
    10479: hero_handlers.h_star_up,
    10471: hero_handlers.h_skill_up,
    10481: hero_handlers.h_sublim_up,
    10405: hero_handlers.h_direct_star,
    10407: hero_handlers.h_direct_sublim,
    10497: hero_handlers.h_oneclick_star,
    21951: hero_handlers.h_awaken,
    21953: hero_handlers.h_awaken_quick,
    10495: hero_handlers.h_hero_detail,
    # [阶段491 ★] 遣散（LayOff，人物界面「遣散」按钮）。CS=10487{vHeroId}。
    #   客户端 HeroDataEx_CharactorMain#main/24 发 Cmd_Hero_Fired_CS{vHeroId tag0}，
    #   主模块 HeroData#main/2 注册 Cmd_Hero_Fired_SC(10488) → _HandlerMessage_HeroFired。
    #   以前落到通用兜底回空 SC → 客户端状态机停在原地 → 「点了遣散人物不消失」。
    10487: hero_handlers.h_hero_fired,
    # [阶段479 ★] 任务系统的 12 个 op 全部转给 quest_handlers。
    #   旧的 h_quest_list / h_quest_take 只认 12 条硬编码任务，已由
    #   questcfg（配置层）+ questengine（引擎层）取代；旧函数保留仅供
    #   _selftest 里的历史断言参考，不再挂在分发表上。
    10501: quest_handlers.h_list,
    10503: quest_handlers.h_take,
    10505: quest_handlers.h_special,
    10507: quest_handlers.h_client_report,
    10509: quest_handlers.h_rookie_week,
    10513: quest_handlers.h_take_all,
    10515: quest_handlers.h_achv_global,
    10517: quest_handlers.h_hero_branch,
    10519: quest_handlers.h_dispatch_hero,
    10521: quest_handlers.h_submit_item,
    10523: quest_handlers.h_fortune,
    10525: quest_handlers.h_period_take,
    51551: daily_sign_handlers.h_get_reward,
    10601: h_stage_list,
    10603: h_stage_start,
    10605: h_stage_finish,
    10611: h_stage_get_auto_challenge,
    10613: h_stage_save_auto_challenge,
    10617: h_stage_restart,
    10619: stage_dominance.set_state,
    10627: branch_rewards.h_claim,
    10701: h_lottery,
    10703: h_lottery_cum,
    10705: h_lottery_fixdl,
    10707: h_lottery_fixget,
    10709: h_lottery_must,
    10711: h_lottery_choose_up,
    10713: h_lottery_awake,
    30401: h_soldier_lottery,
    30403: h_soldier_cum,
    30405: h_soldier_record,
    10801: h_mail_list,
    10803: h_mail_read,
    10805: h_mail_del,
    10809: h_mail_attach,
    10811: h_mail_hasnew,
    10817: h_mail_attach_all,
    10301: h_item_list,
    # 背包道具：使用、批量使用、组合、批量组合。
    #   它们以前**一个 handler 都没有**，全部落到 dualsrv 末尾的
    #   「请求 id+1 通用空应答」：
    #     10303/10323 -> 10304/10324 空对象  ⇒ 药水不减、体力不涨
    #     10183/11329/11601 -> 10184/11330/11602 空对象 ⇒ 钻石/友情点不减、体力不涨
    #   客户端拿到空 SC 照常广播成功事件（面板刷新、数字不动）——
    #   这正是用户截图里「恢复体力」那五格全部无效的原因。
    10303: item_handlers.h_use,
    10311: item_handlers.h_transform,
    10313: item_handlers.h_composite,
    10323: item_handlers.h_batch_use,
    10329: item_handlers.h_composite_batch,
    10183: energy_handlers.h_buy_energy,
    11329: energy_handlers.h_friend_to_energy,
    11601: energy_handlers.h_vip_buy_energy,
    # [阶段481 ★] 装备系统的 18 个 op 全部转给 equip_handlers。
    #   旧的 h_equip_list / h_equip_put_on / h_equip_put_off 保留供 _selftest 参考，
    #   但**不再挂在分发表上** —— 它们只动 iHeroId、不重算属性、不推包，
    #   正是「强化后数值不涨」「穿脱后界面不刷」的根因。
    #   新实现的分层：equip_proto(字节) → equip_store(存档) → equip_sys(数值)。
    21321: equip_handlers.h_get_list,
    21323: equip_handlers.h_intensify,
    21005: equip_handlers.h_master_attr_grow,
    21397: equip_handlers.h_batch_intensify,
    21333: equip_handlers.h_advance,
    21335: equip_handlers.h_reforge,
    21337: equip_handlers.h_reforge_choose,
    21347: equip_handlers.h_reforge_one,
    21325: equip_handlers.h_put_on,
    21327: equip_handlers.h_put_off,
    21039: equip_handlers.h_batch_hero_put_off,
    21329: equip_handlers.h_lock,
    21035: equip_handlers.h_batch_lock,
    21037: equip_handlers.h_batch_unlock,
    21331: equip_handlers.h_decompose,
    21341: equip_handlers.h_identify,
    21339: equip_handlers.h_forge,
    21343: equip_handlers.h_shop_info,
    21345: equip_handlers.h_shop_buy,
    21349: equip_handlers.h_save_scheme,
    21381: equip_handlers.h_delete_scheme,
    21033: equip_handlers.h_rename_scheme_group,
    **equip_handlers.equip_recommend.HANDLERS,
    **equip_handlers.equip_workshop.HANDLERS,
    # [阶段507 ★] 神器整族（14 个 op）交给 artifact_handlers。
    #   旧实现只有 `21851: h_artifact_list` 一个 —— 其它 13 个神器 op
    #   （21853/21855/21857/21859/21861/21863/21865/21867/21869/21871/21873/21875）
    #   全部落到 dualsrv_spawn 的「未知 op 按 id+1 回空 SC」兜底。
    #   后果就是用户报的「神器无法装备到角色身上」：
    #   客户端发 21855{Cmd_Artifact_PutOn_CS iItemUid=10, iHeroId=100194}（日志实证），
    #   服务端回了 `70 80` 空对象，存档里 33 件神器**一个 iHeroId 都没有**。
    #   旧的 h_artifact_list 保留（_selftest 里还引用），但不再挂表：
    #   它不带 vLockedArtifactIds（客户端会把所有神器当未锁定）、
    #   也不带 uiCapacity。
    # __OLD_21851__: 21851: h_artifact_list,
    # [阶段485 ★] 商店系统整族交给 shop_handlers（11751 列表 / 11753 刷新 /
    #   11755 购买 / 11757 刷新倒计时）。旧的 h_shop_list 保留但**不再挂表**：
    #   它只下发 productId 列表，没有限购、没有扣费、没有发货 —— 也就是说
    #   客户端点「购买」时服务端毫无反应（11755/11756 从未实现）。详见 shop_sys 模块头。
    11751: shop_handlers.h_get_list,
    11753: shop_handlers.h_refresh,
    11755: shop_handlers.h_buy,
    11757: shop_handlers.h_refresh_valid_time,
    10935: shop_handlers.h_restore_subscription,
    51501: shop_handlers.h_monthly_card_get_reward,
    # [矮人商会] 独立协议族；普通商店的商品结构不能用于 215xx。
    21501: black_market_handlers.h_open,
    21503: black_market_handlers.h_refresh,
    21505: black_market_handlers.h_refresh_time,
    21507: black_market_handlers.h_unlock,
    21510: black_market_handlers.h_buy,
    21511: black_market_handlers.h_preset_list,
    21513: black_market_handlers.h_preset_update,
    21515: black_market_handlers.h_preset_buy,
    # [阶段513 ★] 皮肤整族（3 个 op）交给 skin_handlers。
    #   这三个 op **从来没有人接过**，一直落到 dualsrv 的「未知 op 按 id+1
    #   回空 SC」兜底：
    #     22301 / 22303 / 22305  ->  22302 / 22304 / 22306 空对象
    #   客户端收下空包不报错，于是坏得很安静：
    #     · 22302 空 map ⇒ m_CharactorSkinData = {} ⇒ 一个皮肤都不算拥有
    #       ⇒ 换肤面板里除默认/进阶外全是灰的（用户说的「换不了皮肤」）
    #     · 22303 空 SC ⇒ 服务端什么都没记 ⇒ 重登后 iSkinId 归零
    #     · 22305 空 SC ⇒ 故事奖励永远领不了（红点不灭）
    #   字段表 / 为什么必须推 20008 / 按钮不出现的根因（Function_HeroSkin=103
    #   没进活动 34）全部写在 skin_handlers 模块头。
    22301: skin_handlers.h_get_list,
    22303: skin_handlers.h_operate,
    22305: skin_handlers.h_claim_story,
    # 50001 已在上面（约 1104 行）登记过 —— 这里不再重复。
    #   ★ 重复登记本身不会造成 bug（同一个值），但**重复定义 h_act_list 会**：
    #     后定义的覆盖前者、把卡池(type=54)整条丢掉。这正是阶段486 修的回归。
}


# ---------------------------------------------------------------- 阶段500 分发表合并
# 【为什么不直接写进上面那个字面量】
#   上面 HANDLERS 是阶段467~498 的成品，一行都不该动（回归风险）。
#   阶段500 的 13 个子系统各自带 HANDLERS 字典，这里**合并**进来：
#     · 冲突检测：同一个 op 被两个模块登记 = 阶段486 的同款 bug，直接报错别偷偷覆盖
#     · 缺模块跳过：没写完/载入失败的模块不影响别的
_S500_OP_OWNER = {}
for _mod, _m in _S500_MODULES.items():
    _h = getattr(_m, "HANDLERS", None)
    if not isinstance(_h, dict):
        continue
    for _op, _fn in _h.items():
        _op = int(_op)
        if _op in HANDLERS or _op in _S500_OP_OWNER:
            print("[handlers] ★ 冲突：op %d 被 %s 与 %s 同时登记，保留先登记的那个"
                  % (_op, _S500_OP_OWNER.get(_op, "阶段467~498"), _mod))
            continue
        _S500_OP_OWNER[_op] = _mod
        HANDLERS[_op] = _fn

# 每个模块的 pushes 转发器（顺序 = 上面 _S500_MODULES 的定义顺序）
_S500_PUSHERS = [(_mod, getattr(_m, "pushes", None))
                 for _mod, _m in _S500_MODULES.items()
                 if callable(getattr(_m, "pushes", None))]


# ---------------------------------------------------------------- 阶段507 神器
# 【为什么单独合并不塞进 _S500_MODULES】
#   _S500_MODULES 是一份「阶段500 的 13 个子系统」名单，各模块还带自己的
#   `pushes` 转发器。神器不属于那一批（它是阶段507 新增的四层结构：
#   artifact_cfg / artifact_sys / artifact_store / artifact_handlers），
#   塞进去会让"阶段500 模块载入失败"的告警指向错的批次。
#   但合并规则可以完全复用：同一个 op 被两家登记就报冲突、别偷偷覆盖。
_ARTIFACT_OP_OWNER = {}
for _op, _fn in artifact_handlers.HANDLERS.items():
    _op = int(_op)
    if _op in HANDLERS or _op in _ARTIFACT_OP_OWNER:
        print("[handlers] ★ 冲突：神器 op %d 已被 %s 登记，保留先登记的那个"
              % (_op, _ARTIFACT_OP_OWNER.get(_op, "阶段467~506")))
        continue
    _ARTIFACT_OP_OWNER[_op] = "artifact_handlers"
    HANDLERS[_op] = _fn


import event_activity
for _op, _fn in event_activity.HANDLERS.items():
    if _op in HANDLERS:
        raise RuntimeError('native activity handler conflict: %d' % _op)
    HANDLERS[_op] = _fn

import battle_pass
for _op, _fn in battle_pass.HANDLERS.items():
    if _op in HANDLERS:
        raise RuntimeError('battle pass handler conflict: %d' % _op)
    HANDLERS[_op] = _fn


import soldier
for _op, _fn in soldier.HANDLERS.items():
    if _op in HANDLERS and _op not in (30401, 30403, 30405):
        raise RuntimeError('soldier handler conflict: %d' % _op)
    HANDLERS[_op] = _fn


import equipment_plans
import lottery_hero_bag
import heroshape_handlers as hero_shape
import camp_building
import pantheon
for _module in (equipment_plans, hero_shape, camp_building, pantheon, lottery_hero_bag):
    for _op, _fn in _module.HANDLERS.items():
        if _op in HANDLERS:
            raise RuntimeError('equipment/shape handler conflict: %d' % _op)
        HANDLERS[_op] = _fn


import union_service
import soldier_battle
soldier_battle.install(HANDLERS)
_guild_handlers = {op: fn for op, fn in HANDLERS.items() if 21401 <= op <= 21491}
HANDLERS.update(union_service.install(_guild_handlers))
import union_battle
HANDLERS.update({op: union_service.guarded(op, fn) for op, fn in {
    21437: union_battle.h_refresh, 21439: union_battle.h_reward,
    21441: union_battle.h_key_refresh, 21443: union_battle.h_buy_key,
    21481: union_battle.h_firstpass}.items()})
HANDLERS[10603] = union_battle.wrap_start(HANDLERS[10603])
HANDLERS[10605] = union_battle.wrap_finish(HANDLERS[10605])
HANDLERS[10617] = union_battle.wrap_restart(HANDLERS[10617])
import titan_ruins
titan_ruins.install(HANDLERS)
import two_heads
two_heads.install(HANDLERS)
import gallery_bossrush
import bossbook
bossbook.install(HANDLERS)
import gallery_war
gallery_war.install(HANDLERS)
import equip_dungeon
equip_dungeon.install(HANDLERS)
HANDLERS[10131] = union_service.h_roles
HANDLERS[11003] = union_service.guarded(11003, union_service.h_chat)
HANDLERS[11009] = union_service.guarded(11009, union_service.h_chat)

# Keep channel 2 on the existing guild implementation. Channel 1 is the
# local offline world chat and never reaches a network service.
_guild_chat_send = HANDLERS[11003]
_guild_chat_read = HANDLERS[11009]
def _chat_send_local_or_guild(ctx):
    if local_chat.channel(ctx) == local_chat.CHANNEL:
        return local_chat.send(ctx)
    result = _guild_chat_send(ctx)
    if local_chat.channel(ctx) == 2 and not ctx.get('response_code'):
        try:
            local_chat.guild_reply(ctx)
        except Exception as exc:  # noqa: BLE001
            print('[local_chat] 公会频道机器人回复失败（已隔离）: %r' % (exc,))
    return result
def _chat_read_local_or_guild(ctx):
    return local_chat.read(ctx) if local_chat.channel(ctx) == local_chat.CHANNEL else _guild_chat_read(ctx)
HANDLERS[11003] = _chat_send_local_or_guild
HANDLERS[11009] = _chat_read_local_or_guild
import union_quests
HANDLERS[21445] = union_service.guarded(21445, union_quests.h_sign)
import basic_pvp
for _op, _fn in basic_pvp.HANDLERS.items():
    if _op in HANDLERS:
        raise RuntimeError('basic pvp handler conflict: %d' % _op)
    HANDLERS[_op] = _fn


import dlc_battle
HANDLERS[10603] = dlc_battle.wrap_start(HANDLERS[10603])
HANDLERS[10605] = dlc_battle.wrap_finish(HANDLERS[10605])
dlc_battle.install_replays(HANDLERS)
import mainline_trial
mainline_trial.install(HANDLERS)
import pirate_activity
pirate_activity.install(HANDLERS)
import faction_trial_limits
faction_trial_limits.install(HANDLERS)


def dispatch(op, seq=0, cs=b"", ctx=None):
    """返回 (body 或 None, label)。

    body 为 None 表示本模块不处理该 op，调用方回落原逻辑。

    ★ ctx 是**调用方的同一个 dict**（不是副本）：handler 需要把「本回合发生了
      什么」（抽到了谁、结算拿了什么）写回去，供 post_push 决定推什么。
      早期用 dict(ctx or {}) 复制，结果 post_push 永远看到空 ctx。
    """
    fn = HANDLERS.get(int(op or 0))
    if fn is None:
        return None, ""
    c = ctx if ctx is not None else {}
    c["op"] = op
    c["seq"] = seq
    c["cs"] = cs
    try:
        # Settle lazy stamina recovery on every handled interaction.  This
        # keeps the bar in sync during normal play instead of requiring a
        # relog or an explicit backpack refresh (10301).
        recovered = 0
        try:
            recovered = int(gamedata.recover_energy() or 0)
        except Exception:  # noqa: BLE001
            recovered = 0
        try:
            import quest_taps
            quest_taps.begin(op, c)
        except Exception as exc:
            print('[quest source] %r' % exc)
        battle_pass.prepare()
        if int(op) in (10605, 10613, 10617):
            _select_stage_request_fight(c, int(op))
        body, label = fn(c)
        if int(op) in (10603, 10617) and not c.get('energy_deny') and not c.get('response_code'):
            _remember_stage_fight(c)
        try:
            import quest_progress
            quest_progress.on_handled(op, c)
        except Exception as exc:
            print('[road quests] %r' % exc)
        try:
            union_quests.on_handled(op, c)
        except Exception as exc:
            print('[guild quests] stage progress failed: %r' % exc)
        if int(op) in (10605, 10701):
            c['native_event_action'] = (int(op), int(seq), dict(
                c.get('finish' if int(op) == 10605 else 'lottery') or {}))
        if recovered > 0:
            # A successful stage start already pushes the final energy value
            # after its deduction.  For a denied/free stage, retain the
            # recovery push so the client still receives the recovered value.
            eng = c.get("energy") or {}
            stage_pushes_final = (
                int(op or 0) in (10603, 10617)
                and not c.get("energy_deny")
                and not eng.get("skipped")
                and int(eng.get("cost") or 0) > 0
            )
            if not stage_pushes_final:
                c["energy_recover"] = int(c.get("energy_recover") or 0) + recovered
        # [阶段479 任务打点] 业务成功返回后统一交给打点层（责任层分工见 quest_taps 模块头）。
        #   打点内部本来就全员 try/except，这里再兜一层：任务统计绝不能带崩主流程。
        try:
            import quest_taps
            quest_taps.tap(op, c)
        except Exception:  # noqa: BLE001
            pass
        return body, label
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        return None, "handlers异常(%s): %s" % (op, e)


def post_push(ctx, op):
    """op 处理完之后要主动推给客户端的载荷列表，返回 [(op, body, label)]。

    ★★ 本函数对接的 `ctx` 是**整条连接复用**的同一个 dict ★★
      （`dualsrv_spawn.handler_ctx()`：thread-local 里只在为 None 时新建一次，
       之后整条连接的每个业务 op 都拿同一个 dict）。
      因此「本回合发生了什么」这类键**必须在消费时清账**，否则：
        第 1 个 op 塞 1 条 → 推 1 条
        第 2 个 op 塞 1 条 → 推 2 条（连同上次那条）
        …
        第 N 个 op → 推 N 条
      实测（2026-10-21 00:54–01:09 的 Flog）：一次「领取周期任务奖励」之后，
      整条会话累积出 **20225 ×119685 / 20005 ×89774 / 20004 ×29908 /
      20007 ×29912** 条重复推送 —— 客户端顶栏数字疯狂跳动，连接被撑到 33MB 日志。
      各 `pushes()` 已全部改为 `ctx.pop(...)`；这里补上另外三个只读键。
    """
    ctx = ctx if isinstance(ctx, dict) else {}
    out = union_service.pushes(op, ctx)
    out.extend(local_chat.pushes(ctx))
    out.extend(branch_rewards.pushes(ctx))
    try:
        import basic_pvp
        out.extend(basic_pvp.pushes(op, ctx))
    except Exception:
        import traceback
        traceback.print_exc()
    # dispatch() covers all implemented operations.  This fallback also
    # settles recovery for legacy/fallback operations that still pass through
    # post_push, so normal network activity keeps stamina synchronized.
    try:
        recovered = int(gamedata.recover_energy() or 0)
        if recovered > 0:
            ctx["energy_recover"] = int(ctx.get("energy_recover") or 0) + recovered
    except Exception:  # noqa: BLE001
        pass
    # [阶段479 ★] 任务系统的推送排在最前。
    #   为什么**不看 op**：任务条件会被**任何**业务动作推进 ——
    #   最典型的是 10605 通关结算（「曾经通关过X关卡」「通关任意关卡X次」都会变），
    #   那之后任务从 DOING 变 DONE，面板上的红点/可领状态必须立刻刷新。
    #   quest_handlers 只在真发生变化时往 ctx 里塞载荷，所以这里无条件转发即可。
    out.extend(event_activity.pushes(op, ctx))
    out.extend(pirate_activity.pushes(op, ctx))
    out.extend(pantheon.pushes(op, ctx))
    import trial_rewards
    out.extend(trial_rewards.pushes(op, ctx))
    import trial_star_rewards
    out.extend(trial_star_rewards.pushes(ctx))
    out.extend(quest_handlers.pushes(op, ctx))
    out.extend(battle_pass.pushes(op, ctx))
    out.extend(player_profile.pushes(op, ctx))
    # [阶段485 ★] 商店推送：道具入包、货币变动、神器、货架重画。
    #   ★ 顺序：**商店先跑**。shop_handlers 自己不发 20114，它把新装备塞进
    #     ctx["equip_push"]，指望下面那行统一发 —— 所以 shop 必须排在 equip
    #     **之前**，否则本回合买的装备要等下一个 op 才推得到（= 买了看不见）。
    #     （旧注释写的「排在之后否则发两次」与代码实际行为不符：shop 从不自己
    #      产 20114，只往里塞。以代码为准。）
    try:
        out.extend(shop_handlers.pushes(op, ctx))
    except Exception:  # noqa: BLE001
        import traceback
        traceback.print_exc()
    # ★ [阶段497] 「使用道具」的推送：扣掉的药水走 20007、加到的体力走 20006、
    #   经验书走 20135、英雄卡走 20008，随机礼包生成的实例装备再由
    #   equip_handlers 发 20114。排在 shop 之后、equip 之前，保证装备实例
    #   先写入 ctx，再由统一装备通道编码。
    try:
        out.extend(item_handlers.pushes(op, ctx))
    except Exception:  # noqa: BLE001
        import traceback
        traceback.print_exc()
    # ★ [阶段497] 买体力 / 友情点兑换的推送（20006 体力 + 20005 钻石 + 20055 友情点）。
    try:
        out.extend(energy_handlers.pushes(op, ctx))
    except Exception:  # noqa: BLE001
        import traceback
        traceback.print_exc()
    # [阶段481 ★] 装备改动推送。排在这里是因为：
    #   · 装备变化会影响英雄属性/战力（战斗前必须已经到客户端）
    #   · 任务打点可能因为「装备产出」推进条件，但装备包先到更符合玩家预期
    #   equip_handlers.pushes 内部 pop 掉 equip_push，所以只发一次。
    try:
        out.extend(equip_handlers.pushes(op, ctx))
    except Exception:  # noqa: BLE001
        import traceback
        traceback.print_exc()
    # ★ [阶段507] 神器改动推送（20152 / 20151 + 消耗的 20004/20007…）。
    #   为什么紧跟在装备之后、英雄养成之前：
    #     · 神器会影响英雄战力（`HeroDataEx_Power` proto#3 的
    #       `mtArtifactData:GetAfInfByHeroUid(iHeroId)` → `iItemUid`，
    #       再 `GetArtifactAttr` 折算），必须在 20008 之前到客户端；
    #     · 它与装备用**不同的 ctx 键**（artifact_push vs equip_push），
    #       两边各自 pop，不会互相污染 —— 共用键会让装备被按
    #       CmdArtifactData 编码，客户端 unpack 直接失败。
    try:
        out.extend(artifact_handlers.pushes(op, ctx))
    except Exception:  # noqa: BLE001
        import traceback
        traceback.print_exc()
    out.extend(equipment_plans.pushes(op, ctx))
    # heroshape_handlers.pushes 只收 ctx（内部读 store.drain_pending），不收 op。
    out.extend(hero_shape.pushes(ctx))
    out.extend(camp_building.pushes(op, ctx))
    # [阶段489 ★] 英雄养成的推送。放在装备之后、抽卡之前，理由：
    #   · 装备先到 —— 养成的 iPower 里含装备折算，客户端算战力时要用最新装备
    #   · 抽卡后到 —— 抽卡自己会推 20008（新英雄），两条不冲突但要各发各的
    #   hero_handlers.pushes 内部 pop 掉 hero_push，所以只发一次。
    try:
        out.extend(hero_handlers.pushes(op, ctx))
    except Exception:  # noqa: BLE001
        import traceback
        traceback.print_exc()
    # [阶段491 ★] 遣散（LayOff）推送。放在 hero_handlers.pushes 之后：
    #   hero_handlers.pushes 消费 hero_push（养成），遣散消费 hero_fired_push，
    #   两者 key 不同互不干扰。20115 必须排在任何 20008 之前（见 pushes_hero_fired 注释）。
    try:
        out.extend(hero_handlers.pushes_hero_fired(ctx))
    except Exception:  # noqa: BLE001
        import traceback
        traceback.print_exc()
    # ★ [阶段513] 换肤 / 领皮肤故事奖励的推送。
    #   排在英雄养成之后：换肤本身也会产出 20008（新的 iSkinId），
    #   如果同一个回合里既换了皮肤又升了级，两条 20008 会各发各的 ——
    #   客户端 `_HandlerMessage_Push_SetHeroData` 是**整对象替换**，
    #   后到的那条赢，所以顺序不影响最终显示，只是多一点流量。
    #   skin_handlers.pushes 内部 pop 掉 skin_push，所以只发一次。
    try:
        out.extend(skin_handlers.pushes(ctx))
    except Exception:  # noqa: BLE001
        import traceback
        traceback.print_exc()
    # 下面三个虽然都带 op 判断（不会跨 op 误触发），仍一律取走：
    #   万一某次 op 判断写错，也不会把上一回合的抽卡/结算结果重发一遍。
    lot = ctx.pop("lottery", None)
    if lot and op == 10701:
        hs = lot.get("heroes") or []
        if hs:
            # [阶段489] 抽到的英雄也用 hero_growth.hero_row（全字段），
            #   否则新英雄的 iSublimLevel/iAwakeningFlag 是 nil，
            #   玩家一开详情页就抛 `0 < nil`（与 10402 同一个坑）。
            import hero_growth
            out.append((20008, builders.push_hero_data(
                [hero_growth.hero_row(h) for h in hs]),
                "Push_SetHeroData(%d)" % len(hs)))
        # ★ 键名是 newBase（gacha.draw 写的）。阶段479 验收实测：写成 new_base 时
        #   「抽到新 base 但 20119 从不触发」——推送链路静默少一个包。
        for bid in (lot.get("newBase") or lot.get("new_base") or []):
            out.append((20119, builders.push_get_new_base_hero(bid),
                        "Push_GetNewBaseHero(%d)" % bid))
        # [阶段479/484] 累计召唤里程碑发到的道具（抽卡本身只发英雄）。
        #   ★ 阶段484：原来靠「iParam==0」反推谁是道具；现在 gacha.draw 直接给
        #   res["items"]，两边不再共用 iParam 这一个字段表达两件事
        #   （iParam 的契约是 heroUid，道具恒 0，拿它当类型标记会随契约变化而静默错）。
        items = [(int(a), int(b)) for a, b in (lot.get("items") or [])]
        if items:
            # [阶段496] 走通道分派：里程碑道具里可能含水系水晶/经验书
            out.extend(builders.reward_pushes(items))
        # [阶段487 ★] 抽卡**消耗**也要推。gacha.draw 在服务端把物资扣掉了
        #   （res["cost"]），但这里原先只推「获得」，不推「扣减」——
        #   客户端背包/顶栏还显示扣之前的值，玩家看到的就变成
        #   「抽了，物资没少」（另一个方向的「物资不给」）。
        #
        # ★★ [阶段496 ★] 通道分派必须走 `builders.reward_pushes` ★★
        #   旧实现把除 1/3/4 以外的消耗 id **一律塞进 20007**。而卡池消耗是
        #   8/21/22/29/30/31/37（水晶族），它们的读取通道是 20055：
        #       `GetItemNumById(8)` -> `GetPaySpecialItem` -> `m_mNegSpecialItem`
        #       `GetItemNumById(21)` -> `GetSpecialItem`    -> `m_SpecialItem`
        #   于是一个诡异后果：抽 10 连扣了 10 个水晶，服务端存档是对的，
        #   但客户端只收到 20007（写 `m_Items` 那份**谁也不读**的副本），
        #   召唤界面右上角的水晶数**一个都不减** ⇒ 「水晶无限、白嫖抽卡」。
        #   现在统一交给 `builders.reward_pushes`：它按 item_channel 分派，
        #   水晶走 20055 推绝对值（= 扣完之后的真值）。
        _cost = lot.get("cost") or []
        if lot.get("spent") and _cost:
            out.extend(builders.reward_pushes(
                [(int(_iid), -int(_n)) for _iid, _n in _cost if int(_iid) > 0]))
            if int(lot.get("costCoin") or 0):
                out.append((20004, builders.push_coin(
                    gamedata.currency().get("coin", 0)), "Push_SetCoin(抽卡消耗)"))
        # [阶段479] 必得五星计数 + 觉醒保底分数：抽完必须刷，
        #   否则召唤界面上的「距离保底还差 N 抽」不会动。
        # ★ [阶段496] 用了新手每日免费 ⇒ 立刻推 20134 把 StatusVar[10] 写成"现在"，
        #   客户端 `CanNew7dayFreeLotty` 立刻变 false、免费按钮变灰。
        #   不推的话客户端要等下次登录重拉 10102 才知道，本次会话内按钮仍亮着 ——
        #   玩家会以为"还能免"，再点一次就走正常扣费（或干脆又免一次，取决于客户端）。
        if lot.get("usedFree"):
            try:
                out.append((gacha.PUSH_SET_STATUS_VAR,
                            gacha.push_free_summon(lot.get("pool")),
                            "Push_SetStatusVar(免费已用 StatusVar%d)" % gacha.FREE_SUMMON_STATUS_VAR))
            except Exception:  # noqa: BLE001
                pass
        # ★★ 阶段5xx-fix：只推**本次抽的那个池**（以前推全量 map，见
        #   gacha.must_five_pushes 的说明），字段口径为当前累计/剩余抽数。
        # 守卫：付不起 / 池不存在时 draw() 返回的 res 里没有 `pity`，此时**不要**
        #   退回全量 map（577B × 每池一条 = 客户端把别的池的进度一起覆盖掉，
        #   正是「抽完还是 0」的放大器）。没有本次进度就什么都不推。
        try:
            _pity = (lot.get("pity") or {}) if isinstance(lot, dict) else {}
            if _pity.get("entry") and int(_pity.get("pool") or 0):
                out.extend(gacha.must_five_pushes(lot))
        except Exception:  # noqa: BLE001
            pass
        # 10102 的 mSoftMustFiveNum 与 20234 都按 softId 发送剩余抽数；
        # 抽卡结算后立即同步当前族，避免保底页面继续显示旧值 0。
        if lot.get("ok"):
            try:
                _pool_id = int(lot.get("pool") or 0)
                _soft_id = gacha._soft_id_for(_pool_id)
                _remain = gacha.soft_must_five_remaining(_soft_id)
                out.append((gacha.PUSH_SOFT_FIVE,
                            gacha.push_soft_five(_soft_id, _remain),
                            "Push_LotterySoftMustFiveData(%d=%d)" % (_soft_id, _remain)))
            except Exception:  # noqa: BLE001
                pass
        grp = int(lot.get("awakeGroup") or 0)
        if grp:
            try:
                out.append((gacha.PUSH_AWAKE,
                            gacha.push_awake(grp, int(lot.get("awakeScore") or 0)),
                            "Push_LotteryAwakePity(组%d=%d)" % (grp, lot.get("awakeScore") or 0)))
            except Exception:  # noqa: BLE001
                pass
    # [阶段487 ★] 领累计召唤奖励（10703）原来**发奖但不推**：
    #   h_lottery_cum 只写了 ctx["lottery_cum"]，而 post_push 里没有任何分支
    #   读它 —— 结果物资进了存档、客户端背包/顶栏一个数字都不动，
    #   玩家看到的就是「领了，没给」。这正是「抽卡物资调了也不给」的一条。
    #   奖励拆成 货币 / 道具 两路，各走它自己的推送 op。
    cum = ctx.pop("lottery_cum", None)
    if cum and op == 10703:
        # ★★ [阶段496] 手抄的 4 路 if/elif 换成 reward_pushes ★★
        #   旧实现里 `else: _items.append(...)` 把**水晶族**（8/22/26/…）也归进背包。
        #   实测累计召唤奖励的 id 分布是 4/8/26/18016/15018/6057/15002/15017 ——
        #   其中 8 是 SummonCrystal、26 是 LegendAwakening，两个都**不读背包**：
        #   只发 20007 的话「领了累计奖励，水晶没涨」。走 reward_pushes 后
        #   8 走 20055（Neg 表）、26 是背包型（Item 表里没有对应 CurrencyType，
        #   实测落在 GetItemNormalNumById 兜底）—— 分派由通道表决定，不再手写。
        _pairs = []
        for _iid, _num, _p in (cum.get("reward") or []):
            _iid, _num = int(_iid), int(_num)
            if _num <= 0 or not _reward_ok(_iid):
                continue          # 客户端查不到的 id 只会让整批奖励弹窗 return nil
            _pairs.append((_iid, _num))
        if _pairs:
            out.extend(builders.reward_pushes(_pairs))
    sol = ctx.pop("soldier", None)
    if sol and op == 30401 and sol.get("ok"):
        # [阶段496] 走 reward_pushes：魔兵掉落里若含水晶/经验书也按通道推。
        items = [(int(a), int(b)) for a, b in (sol.get("got") or [])]
        if items:
            out.extend(builders.reward_pushes(items))
    # ★ [阶段495] 邮件附件领取（10809 / 10817）的推送。
    #   载荷已经由 h_mail_attach / h_mail_attach_all 用
    #   builders.reward_pushes 造好（与关卡结算/任务领奖共用同一处），
    #   这里只负责取走并转交。以前这两个 op **一条推送都没有** ⇒
    #   邮件里的体力/金币永远到不了顶栏。
    mail_p = ctx.pop("mail_pushes", None)
    if mail_p and int(op or 0) in (10809, 10817):
        out.extend(mail_p)
    # ★★ [阶段493] 进战斗的体力推送 ★★
    #   客户端 `PlayerData:UpdateBySecond` 只是按 iEnergyRecoverTime 本地倒计时，
    #   真正改值必须等 20006。所以「扣了多少」必须在这里推回去，否则：
    #     服务端扣了 → 存档少了 → 客户端顶栏还是老数字 → 玩家以为没扣
    #   （这正是用户报的「点进去之后，小体力并不会消耗」的**显示**那一半；
    #     另一半是服务端压根没扣，见 h_stage_start。）
    #
    #   ★ 只在「真的扣了」时推（cost>0 且没有 skipped）：
    #     无限体力 / WOR_STAGE_ENERGY=0 / 免费关 这三种情况下值没变，
    #     推一个绝对值不变的 20006 只是白流量（某些客户端还会闪一下数字）。
    eng = ctx.pop("energy", None)
    if (eng and op in (10603, 10617) and not ctx.pop("energy_deny", None)
            and not eng.get("skipped") and int(eng.get("cost") or 0) > 0):
        try:
            out.append((20006, proto2.enc_wrap(20006, {
                "iEnergy": int(eng.get("after") or gamedata.currency().get("energy", 0)),
                # 秒。与 10102 的 iEnergyRecoverTime 同一单位（项目内已统一为秒）
                "iEnergyRecoverTime": gamedata.energy_recover_time(),
            }), "Push_SetEnergy(进战斗 -%d -> %d)"
                % (int(eng.get("cost") or 0), int(eng.get("after") or 0))))
        except Exception as e:  # noqa: BLE001
            print("[push] 体力推送失败: %r" % (e,))
    if eng and op in (10603, 10617) and eng.get("free_sweep_changed"):
        used = int(eng.get("free_sweep_used") or 0)
        out.append((20134, proto2.enc_wrap(20134, {
            "iVarType": 32,
            "iValue": used,
        }), "Push_SetStatusVar(免费扫荡已用=%d)" % used))
    if eng and op in (10603, 10617) and int(eng.get("ticket_cost") or 0) > 0:
        out.extend(builders.reward_pushes([
            (47, -int(eng.get("ticket_cost") or 0)),
        ]))

    # ★ [阶段493] 懒恢复的推送（由 h_item_list 的 10301 触发，见那里的注释）。
    #   恢复量 > 0 时必须推 20006 —— 否则客户端只在本地倒计时，
    #   实际值永远不动（「体力条卡在 0」）。
    rec = ctx.pop("energy_recover", None)
    if rec:
        try:
            out.append((20006, proto2.enc_wrap(20006, {
                "iEnergy": int(gamedata.currency().get("energy", 0)),
                "iEnergyRecoverTime": gamedata.energy_recover_time(),
            }), "Push_SetEnergy(恢复 +%d -> %d)"
                % (int(rec), int(gamedata.currency().get("energy", 0)))))
        except Exception as e:  # noqa: BLE001
            print("[push] 体力恢复推送失败: %r" % (e,))
    fin = ctx.pop("finish", None)
    if fin and op == 10605:
        if not fin.get("win", True):
            # [阶段477] 失败不推任何包：没有经验行、没有奖励、星级也没变，
            # 再推 20275 只会让客户端白刷一次关卡列表。
            return out
        exp_push = fin.get("exp_push", fin.get("exp")) or []
        if exp_push or fin.get("new_heroes"):
            # 经验英雄与首通新英雄必须合并为一次完整 20008。第一关参战的是
            # 临时 uid=900001，它不在英雄仓，exp 为空；若只写存档而不推 20008，
            # 客户端结算页能画奖励，却没有正式 2001 实例，点击“完成”无法收尾。
            import hero_growth
            rows = []
            seen = set()
            for r in exp_push:
                hh = gamedata.hero(r.get("iHeroId"))
                row = hero_growth.hero_row(hh) if hh else r
                hid = int(row.get("iHeroId") or 0)
                if hid > 0 and hid not in seen:
                    seen.add(hid)
                    rows.append(row)
            for hh in (fin.get("new_heroes") or []):
                row = hero_growth.hero_row(hh)
                hid = int(row.get("iHeroId") or 0)
                if hid > 0 and hid not in seen:
                    seen.add(hid)
                    rows.append(row)
            if rows:
                out.append((20008, builders.push_hero_data(rows),
                            "Push_SetHeroData(结算 %d 行)" % len(rows)))
        for bid in (fin.get("new_base") or []):
            out.append((20119, builders.push_get_new_base_hero(bid),
                        "Push_GetNewBaseHero(%d)" % int(bid)))
        team_sync = fin.get("team_sync")
        if team_sync:
            team_id, members = team_sync
            out.append((20243, builders.push_hero_team_change([
                (team_id, members),
            ]), "Push_HeroTeamChange(教程队伍 %d 人)" % len(members)))
        # ★ 货币四路：金币 / 指挥官经验 / **钻石** / **体力**。
        #   [阶段495] 钻石与体力以前**完全没推** —— 只入账不推送，
        #   客户端顶栏数字不动。1002007/1002008 的三星奖就是 10 钻石，
        #   所以玩家看到的是「打完了什么都没给」。见 h_stage_finish 里的长注释。
        if int(fin.get("coin") or 0):
            out.append((20004, builders.push_coin(
                gamedata.currency().get("coin", 0)),
                "Push_SetCoin(通关 +%d)" % int(fin.get("coin") or 0)))
        if int(fin.get("cmd_exp") or 0):
            out.append((20002, builders.push_exp(
                gamedata.currency().get("cmd_exp", 0)),
                "Push_SetExp(通关 +%d)" % int(fin.get("cmd_exp") or 0)))
        if int(fin.get("diamond") or 0):
            out.append((20005, builders.push_diamond(
                gamedata.currency().get("diamond", 0)),
                "Push_SetDiamond(通关 +%d)" % int(fin.get("diamond") or 0)))
        if int(fin.get("energy") or 0):
            out.append((20006, proto2.enc_wrap(20006, {
                "iEnergy": int(gamedata.currency().get("energy", 0)),
                "iEnergyRecoverTime": gamedata.energy_recover_time(),
            }), "Push_SetEnergy(通关 +%d)" % int(fin.get("energy") or 0)))
        if fin.get("reward"):
            # ★★ [阶段496 ★] 结算掉落也改走通道分派 ★★
            #
            #   旧实现是「一条 20007 装下全部」+「若含 id=5 再补一条 20135」。
            #   两个问题：
            #     ① 水晶族（8/21/22/29/30/31/37）被塞进 20007，客户端不读背包
            #        ⇒ 关卡掉落的水晶永远进不了召唤界面。
            #     ② 那条补发的 20135 是**手写**的，20275/其它路径各写一份，
            #        漏一处就「这条路径的经验书永远到不了账」。
            #   ⇒ 统一 `builders.reward_pushes`：5→20135、水晶→20055、其余→20007，
            #     并且 20007 现在推的是**服务端真值**（`iNum` 是「设成」不是「加」）。
            out.extend(builders.reward_pushes(
                [(int(i), int(n)) for i, n in fin["reward"]]))
            if any(56300 <= int(i) <= 56317 or 35493 <= int(i) <= 35497
                   for i, _n in fin["reward"]):
                out.append((10302, builders.push_item_list(),
                            "Item_GetList_SC(通关石板刷新)"))
        # 主线 N8-14 首通后立即刷新试炼入口和解锁时间，不要求重登。
        try:
            import mainline_trial
            if int(fin.get('base') or fin.get('stage') or 0) == mainline_trial.unlock_stage():
                if mainline_trial.unlock_timestamp():
                    act_body, act_label = h_act_list({})
                    out.append((50002, act_body, 'Push_%s(trial unlock)' % act_label))
                    out.append((20353, proto2.enc_wrap(20353, {
                        'uiMainStoryExtendUnlockTs': mainline_trial.unlock_timestamp()}),
                        'Push_MainStoryExtend_Unlock'))
        except Exception as _e:  # noqa: BLE001
            print('[push] 主线试炼解锁推送失败（已隔离）：%r' % (_e,))
        # Sweep progress updates merge by stage ID on the client; unchanged
        # stages do not need a full login-sized refresh after every round.
        if fin.get('scene') == 2 and not fin.get('first_clear'):
            changed_ids = dict.fromkeys((int(fin['stage']), int(fin.get('base') or fin['stage'])))
            changed_stages = [_stage_row(sid) for sid in changed_ids]
        else:
            changed_stages = stage_rows()
        out.append((20275, proto2.enc_wrap(20275, {"vStageList": changed_stages}),
                    "Push_StageData(星级)"))
        # 新手双池已在建档后的首次登录初始化中创建并下发。N1-9 首通这里
        # 再推一次完整活动表，只为保证进入召唤教程前客户端活动状态是最新的；
        # 29135 保留原生 PoolType=299，因此强制教程只会锁定新手推荐召唤池。
        if (int(fin.get("base") or 0) == gacha.BEGINNER_UNLOCK_STAGE
                and fin.get("first_clear")):
            try:
                # 50002 在客户端按整表覆盖，不能只推两个新手池，否则会隐藏
                # 其他活动池。状态创建是幂等的，不会重置 48 小时时间窗或首抽。
                gacha.beginner_pool_state()
                act_body, act_label = h_act_list({})
                out.append((50002, act_body,
                            "Push_%s(N1-9新手召唤教程同步)" % act_label))
            except Exception as e:  # noqa: BLE001
                print("[push] N1-9 新手召唤池活动推送失败: %r" % (e,))
    # ---------------------------------------------------------------- 生日奖励推送
    bday_diamond = ctx.pop("birthday_diamond", 0)
    if bday_diamond:
        out.append((20005, builders.push_diamond(
            gamedata.currency().get("diamond", 0)),
            "Push_SetDiamond(生日首次 +%d)" % bday_diamond))
    # ---------------------------------------------------------------- 章节奖励推送
    chapter_reward_items = ctx.pop("chapter_reward_items", None)
    if chapter_reward_items:
        out.extend(builders.reward_pushes(
            [(int(i), int(n)) for i, n in chapter_reward_items]))
    out.extend(soldier.pushes(op, ctx))
    # ---------------------------------------------------------------- 阶段500 推送
    # 【为什么放在 `_mirror_special` 之前、且包成 try】
    #   · 放这里：`_mirror_special` 是「20007→20055 双写镜像 + 去重」，它要看到
    #     **完整**的 out 才能正确判重；阶段500 的包（公会/塔/Boss）里没有
    #     20007/20055，掺进去也不会被它改，但放它之后再追加就等于绕过了去重闸。
    #   · 包 try：一个子系统的推送写错了，不能把「金币到账」这种核心包一起吞掉。
    #   · 每个 pushes 内部**必须自己 ctx.pop 清账** —— 这是阶段487 的硬纪律：
    #     一次领奖推出 12 万条重复包，根因就是 pushes 只读不清。
    for _mod, _fn in _S500_PUSHERS:
        try:
            out.extend(_fn(op, ctx) or [])
        except Exception as _e:  # noqa: BLE001
            import traceback
            print("[handlers] 阶段500 推送 %s 异常（已隔离）：%r" % (_mod, _e))
            traceback.print_exc()
    # ★ [阶段507] 神器登录落地。
    #   为什么必须在这里做（而不是等客户端发 21851）：
    #     · 客户端**只在打开神器面板时**才发 21851（ArtifactData proto#12
    #       `SendMessage_Artifact_GetList_CS` 的调用方是面板的 OnInit）；
    #     · 但英雄面板与战力计算（`HeroDataEx_Power` proto#3、
    #       `HeroData.lua` proto#309）都要读 `mtArtifactData:m_vArtifacts`；
    #     · 不落地 = 进游戏后英雄身上的神器不显示、战力不含神器加成，
    #       要等玩家手动点开一次神器面板才"突然对了"——那就是典型的
    #       「配置说它不该显示」类假象。
    # post_push receives the request opcode (10101), not its reply (10102).
    # This runs immediately after the Role_Init response is sent.
    if int(op or 0) == 10101:
        try:
            _lp = artifact_handlers.login_payload()
            if _lp:
                out.append(_lp)
        except Exception as _e:  # noqa: BLE001
            import traceback
            print("[handlers] 神器登录落地失败（已隔离）：%r" % (_e,))
            traceback.print_exc()
        # Role_Init.vBuffs is ignored by this client build after a restart.
        # Replay the same 20154 payload used immediately after purchasing the
        # boost so PlayerData restores m_PlayerBuffs before drawing the HUD.
        try:
            _gold_repair = shop_sys.compensate_gold_boost()
            if _gold_repair["removed"]:
                out.extend(builders.reward_pushes([(4021, -_gold_repair["removed"])]))
            out.extend(shop_handlers.active_role_buff_pushes())
        except Exception as _e:  # noqa: BLE001
            import traceback
            print("[handlers] 加成登录落地失败（已隔离）：%r" % (_e,))
            traceback.print_exc()
    # 指挥官经验的所有入口（关卡、任务、GM）最终都走 gamedata.add_role_exp。
    # 经验跨级时必须同时推 20003 与 20006：前者更新等级，后者把按
    # RoleLevel.m_MaxPower 上限增量补入的体力立即刷新到顶栏。
    try:
        _role_level = gamedata.take_role_level_change()
        if _role_level is not None:
            out.append((20003, builders.push_level(_role_level),
                        "Push_SetLevel(指挥官升级 -> %d)" % int(_role_level)))
            out.append((20006, proto2.enc_wrap(20006, {
                "iEnergy": int(gamedata.currency().get("energy", 0)),
                "iEnergyRecoverTime": gamedata.energy_recover_time(),
            }), "Push_SetEnergy(指挥官升级 -> %d)" % int(_role_level)))
    except Exception as _e:  # noqa: BLE001
        print("[push] 指挥官等级/体力推送失败: %r" % (_e,), file=sys.stderr)
    return _mirror_special(out, op)


def _mirror_special(out, op=0):
    """给本回合所有 20007 物品包补一条等价的 **20055 特殊物品**包。

    ★ 为什么必须补（阶段488）：客户端 `ItemData.GetItemNumById(itemId)`
      是一条 if-elseif 分派链，按 itemId 与 `CurrencyType` 枚举比较；
      `CurrencyType` 的值**就是 itemId**。这些 id 不读背包
      （`GetSpecialItem` 读 `m_SpecialItem`，`GetPaySpecialItem` 读
      `m_mNegSpecialItem`），只推 20007 时界面上那个数字永远 0。

    ★ 双写安全：`GetItemNumById` 只返回**其中一个容器**的值，不会相加。

    ★ [阶段492] 无限模式：不管本回合有没有 20007，都把 INF_SPECIAL /
      INF_NEG_SPECIAL（水晶族 7 个 id）按当前值补推一遍。理由：
        · 召唤界面读的是特殊表，而服务端从未写过它 → 各池全显示 0；
        · 20007 镜像只在「本回合恰好发过该物品」时触发，登录时没有 20007，
          所以以前一次都不会补 —— 这就是「进游戏就是 0」的直接原因。

    ★ [阶段494] 镜像收窄：只镜像真正需要 20055 的 id
      （`builders.mirror_special_from_item_push` 内部已按 item_channels 过滤），
      不再对所有 20007 元素都发 20055。

    ★★ [阶段496 ★] 去掉 `inf_on()` 闸 ★★
      下面两段「补推水晶族 / 补推英雄经验药水」以前都写在
      `if gamedata.inf_on() and ...` 里。而阶段495 起**无限模式默认关闭**
      （`WOR_INF_CURRENCY=0`），于是这两段在正常游玩时**一次都不执行**：
        · 召唤界面右上角的水晶数 → 只有 10101 登录那一次推得到
        · 英雄经验药水 → 10465 扣完没有任何刷新（= 用户报的「经验书无限」）
      这个闸的本意是「无限模式下才需要兜底补」，但真实需求是
      **任何模式下登录都要有一次初始值**（客户端启动时那些容器是空的）。
      ⇒ 改为无条件：登录/背包列表/抽卡后都补一遍当前真值（绝对值 ⇒ 幂等）。
      限制仍是「只在少数几个 op 上补」，不是每次业务交互都补 —— 见下面的注释。
    """
    try:
        has07 = any(int(op) == 20007 for op, _b, _l in out)
    except Exception:  # noqa: BLE001
        has07 = False
    mirror = []
    if has07:
        for op, body, _lab in out:
            if int(op) != 20007:
                continue
            for mop, mbody in builders.mirror_special_from_item_push(body):
                mirror.append((mop, mbody, "Push_SetSpecialItem(镜像)"))
    # 把「特殊物品表」按当前值推一遍（幂等，绝对值语义）。
    #   ★ 只在「客户端会重画货币/水晶」的 op 上补，不是每个 op 都补 ——
    #     每次业务交互都塞 7 个 20055 会让包体翻倍（点击/战斗频率很高）。
    #     选这两个点：
    #       10301 背包列表（登录后客户端必发，且是召唤界面数字的来源）
    #       10701 抽卡请求（抽完必须刷新，否则「抽了数字不变」）
    try:
        _op = int(op or 0)
    except Exception:  # noqa: BLE001
        _op = 0
    if _op in (10301, 10701):
        try:
            rows = [(int(i), int(gamedata.item_count(int(i)) or 0))
                    for i in builders.SPECIAL_ITEM_IDS]
            rows = [(i, n) for i, n in rows if i > 0 and n > 0]
            if rows:
                for mop, mbody in builders.push_special(rows):
                    mirror.append((mop, mbody, "Push_SetSpecialItem(水晶刷新)"))
        except Exception:  # noqa: BLE001
            pass
    # ★ [阶段497] 友情点（39）必须在这里补推。
    #   客户端 `FriendsData#24 _HandlerMessage_Friend_GetInit`（92 指令）里
    #   **没有**写 `m_FriendHeartNum` 的指令 —— 登录时客户端不会自己拿到余额。
    #   唯一入口是 20055 的 `PlayerData#13`（iID==CurrencyType.FriendHeart
    #   -> SetFriendHeartNum(iNum)）。不补推的话「恢复体力」面板第 5 格
    #   永远显示 0，兑换按钮永远灰着（用户报障的另一半）。
    #   挂 10301：登录后客户端必发背包列表，是最稳定的「刚上线」信号。
    if _op == 10301:
        try:
            _fh = int(gamedata.friend_heart() or 0)
            mirror.append((builders.SPECIAL_ITEM_OP,
                           builders.push_friend_heart(_fh),
                           "Push_SetSpecialItem(友情点 -> %d)" % _fh))
        except Exception:  # noqa: BLE001
            pass
    # [阶段494/496] 英雄经验药水同理：`GetItemNumById(5)` 读 `m_ExpItem`，
    #   只有 20135 能写它。以下整族 op 都可能改它：
    #     10301 背包列表 / 10303 用道具 / 10323 批量用 / 10309 合成 / 10313 组合
    #     10465 升级（扣）/ 10479 升星 / 10471 技能 / 10497 一键升星
    #     10605 通关结算（掉落里可能含 id=5）/ 10701 抽卡（里程碑奖励）
    if _op in (10301, 10303, 10323, 10309, 10313, 10329,
               10465, 10479, 10471, 10481, 10497, 10605, 10701):
        try:
            _hev = int(gamedata.item_count(5) or 0)
            mirror.append((20135, builders.push_hero_exp(_hev),
                           "Push_SetHeroExp(英雄经验药水 -> %d)" % _hev))
        except Exception:  # noqa: BLE001
            pass
    # ★ 去重：
    #   · 标量型（20002/20004/20005/20006/20135）是「整值覆盖」，
    #     业务路径已经发过就不再补（再发一遍只是白流量）。
    #   · 20055 是「一个 id 一个包」，按 **id** 去重 ——
    #     抽卡扣掉 8 号之后，业务路径已经发过 (20055, id=8)，
    #     这里的「水晶刷新」就不该再发一遍同一个 id。
    scalar_ops = (20002, 20004, 20005, 20006, 20135)
    already = {int(o) for o, _b, _l in out}
    sent_special = set()
    for o, b, _l in out:
        if int(o) != 20055:
            continue
        try:
            iid, _inum, _lneg = builders.parse_special(b)
            if iid:
                sent_special.add(int(iid))
        except Exception:  # noqa: BLE001
            pass
    final = []
    for item in mirror:
        o = int(item[0])
        if o in scalar_ops:
            if o in already:
                continue
            already.add(o)
        elif o == 20055:
            try:
                iid, _inum, _lneg = builders.parse_special(item[1])
            except Exception:  # noqa: BLE001
                iid = None
            if iid and int(iid) in sent_special:
                continue
            if iid:
                sent_special.add(int(iid))
        final.append(item)
    out.extend(final)
    return out


# ---------------------------------------------------------------- 自检
def _selftest():
    import tempfile
    import state
    selftest_root = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                 ".selftest-temp")
    os.makedirs(selftest_root, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="wor_h_", dir=selftest_root)
    state.SAVE_PATH = os.path.join(tmp, "save.json")
    gamedata._D = None
    gamedata.load()
    gamedata.seed_heroes()
    # 限时召唤按官服规则要求通关 N1-9；自检临时档先满足门槛，
    # 否则后面的池1抽卡测到的只是“未解锁拒绝”，无法覆盖发奖链路。
    gamedata.set_stage_score(1001009, 3)
    fails = []

    def run(op, cs=b"", label=""):
        ctx = {}
        body, tag = dispatch(op, 1, cs, ctx)
        if body is None:
            print("   [!!] %-28s 未处理 %s" % (label or op, tag))
            fails.append("op %d" % op)
            return None, ctx
        from sdp import parse_struct as ps
        try:
            fs, used = ps(body)
        except Exception as e:
            print("   [!!] %-28s 解析异常 %s" % (label or op, e))
            fails.append("op %d 异常" % op)
            return None, ctx
        if used != len(body):
            print("   [!!] %-28s 长度不符" % (label or op))
            fails.append("op %d 长度" % op)
        print("   [OK] %-28s %3dB  %s" % (label or op, len(body), tag))
        return body, ctx

    def show_ids_from_hero_list(body):
        """Read 10402.vSetShowHeroId (tag 10) from a self-test response."""
        from sdp import parse_struct as ps, T_SBEG as SB, T_VEC as V
        fields, _ = ps(body)
        top = fields[0].value if (len(fields) == 1 and fields[0].typ == SB) else fields
        for field in top:
            if field.tag == 10 and field.typ == V:
                return [int(item.value) for item in field.value[1]]
        return []

    print("①a 英雄展示：初始为空、保存过滤、清空与重登持久化")
    hero_body, _ = run(10401, b"", "首次英雄列表")
    owned_ids = [int(h["iHeroId"]) for h in gamedata.heroes()]
    if gamedata.doc().get("show_hero_ids"):
        fails.append("首次英雄列表错误地自动选择了展示英雄")
    if hero_body and show_ids_from_hero_list(hero_body):
        fails.append("10402 初始错误地下发了展示英雄")

    requested = (owned_ids[1:8] + owned_ids[:1] +
                 [owned_ids[1], 0, 999999999])
    expected = []
    for hero_id in requested:
        if hero_id in owned_ids and hero_id not in expected:
            expected.append(hero_id)
        if len(expected) == 6:
            break
    run(10411, proto2.enc_wrap(10411, {"vHeroIdList": requested}),
        "保存英雄展示")
    if gamedata.doc().get("show_hero_ids") != expected:
        fails.append("10411 未去重/过滤/限制六名")
    saved_body, _ = run(10401, b"", "展示位回读")
    if saved_body and show_ids_from_hero_list(saved_body) != expected:
        fails.append("10411 保存后 10402 tag10 未更新")

    gamedata.flush()
    state.load(state.SAVE_PATH)
    gamedata._D = None
    gamedata.load(state.SAVE_PATH)
    if gamedata.doc().get("show_hero_ids") != expected:
        fails.append("英雄展示位重登丢失")

    run(10411, proto2.enc_wrap(10411, {"vHeroIdList": []}),
        "清空英雄展示")
    cleared_body, _ = run(10401, b"", "清空后回读")
    if gamedata.doc().get("show_hero_ids") != []:
        fails.append("10411 主动清空未保存")
    if cleared_body and show_ids_from_hero_list(cleared_body):
        fails.append("清空后 10401 又自动填回展示英雄")
    gamedata.flush()
    state.load(state.SAVE_PATH)
    gamedata._D = None
    gamedata.load(state.SAVE_PATH)
    if (gamedata.doc().get("show_hero_ids") != [] or
            not gamedata.doc().get("show_hero_initialized")):
        fails.append("清空的英雄展示位重登后未保持")

    print("①a2 设置红点：通用已查看标记保存与重登持久化")
    common_flag = 0x123456789ABCDEF0
    common_body, _ = run(
        10229,
        proto2.enc_wrap(10229, {"ulCommonFlag": common_flag}),
        "保存设置已查看标记")
    if gamedata.doc().get("common_flag") != common_flag:
        fails.append("10229 未保存 ulCommonFlag")
    if common_body is None:
        fails.append("10229 未返回 10230")
    gamedata.flush()
    state.load(state.SAVE_PATH)
    gamedata._D = None
    gamedata.load(state.SAVE_PATH)
    if gamedata.doc().get("common_flag") != common_flag:
        fails.append("ulCommonFlag 重登后丢失")

    print("① 只读列表类")
    run(10401, b"", "英雄列表")
    run(10601, b"", "关卡列表")
    run(10501, b"", "任务列表")
    run(10801, b"", "邮件列表")
    run(10301, b"", "背包")
    run(21321, b"", "装备列表")
    run(21851, b"", "神器列表")
    run(11751, b"", "商店列表")

    # ★ 阶段486：50001 必须**一次发全三种活动**。
    #   这条断言就是为「h_act_list 被重复定义、卡池被覆盖掉」那个回归写的：
    #   当时 50002 里只剩 type=34，玩家点召唤「UI 浮动一下退回主城」。
    print()
    print("①b 活动列表 50001（卡池54 + 商店44 + 功能开放34 必须都在）")
    body_act, _ = run(50001, b"", "活动列表")
    if body_act:
        from sdp import parse_struct as _ps, T_VEC as _TV
        _fs, _ = _ps(body_act)
        _top = _fs[0].value if len(_fs) == 1 else _fs
        _types = {}
        for _f in _top:
            if _f.tag == 0 and _f.typ == _TV:
                for _e in _f.value[1]:
                    _d = {g.tag: g.value for g in (_e.value if hasattr(_e, "value") else _e)}
                    _types.setdefault(int(_d.get(1) or 0), []).append(int(_d.get(0) or 0))
        _pool_ids = _types.get(54) or []
        print("       分布: %s" % {k: v for k, v in sorted(_types.items())})
        if not _pool_ids:
            fails.append("50002 里没有卡池活动 type=54（召唤面板会自关）")
            print("   [!!] 50002 缺卡池活动 type=54 —— 召唤面板必然「没有卡池」自关")
            print("        常见原因：`def h_act_list` 被定义了两次，后者覆盖前者")
        else:
            print("   [OK] 卡池活动 type=54 共 %d 条: %s" % (len(_pool_ids), _pool_ids))
        if 34 not in _types:
            fails.append("50002 里没有功能开放活动 type=34（主城入口会停在未开启）")
        else:
            print("   [OK] 功能开放 type=34 在")
        if 44 not in _types:
            fails.append("50002 里没有商店活动 type=44（商店会浮动一下回主城）")
        else:
            print("   [OK] 商店活动 type=44 在")

    print()
    print("② 抽卡（3 抽）+ 推送计划")
    _, ctx = run(10701, proto2.enc_wrap(10701, {"iPoolId": 1, "iCount": 3}), "抽卡3次")
    pushes = post_push(ctx, 10701)
    for op, body, lab in pushes:
        print("       推送 %-28s %3dB" % (lab, len(body)))
    if not pushes:
        fails.append("抽卡无推送")
    n_before = len(gamedata.heroes())
    print("       抽后英雄总数 = %d" % n_before)
    if n_before <= 10:
        fails.append("抽卡未加英雄")

    print()
    print("③ 进战斗（真实 mAttr）")
    body, ctx2 = run(10603, proto2.enc_wrap(10603, {
        "iStageId": 1001003, "iTeamId": 1}), "StartChallenge")
    if body:
        from sdp import parse_struct as ps, T_SBEG as SB
        fs, _ = ps(body)
        top = fs[0].value if (len(fs) == 1 and fs[0].typ == SB) else fs
        info = None
        for f in top:
            if f.tag == 1 and f.typ == SB:
                info = f.value
                break
        heroes = None
        if info:
            for g in info:
                if g.tag == 3:
                    cnt, sub = g.value
                    heroes = (cnt, sub)
        print("       stInfo 字段=%s  vHeroFight cnt=%s"
              % (len(info) if info else 0, heroes[0] if heroes else None))
        if not heroes or heroes[0] <= 0:
            fails.append("vHeroFight 为空")

    print()
    print("④ 结算（写星级 + 发经验 + 推送）")
    # 真实 CS 形态：tag1 = stCS(struct)，iStageId 在里面
    camille_before = sum(
        1 for h in gamedata.heroes() if int(h.get("iBaseId") or 0) == 2010
    )
    cs_finish = proto2.enc_wrap(10605, {"stCS": {"iStageId": 1001003, "iScore": 3}})
    body, ctx3 = run(10605, cs_finish, "FinishChallenge")
    fin = ctx3.get("finish") or {}
    print("       星级=%s 首3星=%s 经验行=%d"
          % (fin.get("score"), fin.get("first3"), len(fin.get("exp") or [])))
    if int(gamedata.stage_scores().get("1001003", 0)) != 3:
        fails.append("结算未写星级")
    if not fin.get("exp"):
        fails.append("结算未发经验")
    pushes = post_push(ctx3, 10605)
    for op, body, lab in pushes:
        print("       推送 %-28s %3dB" % (lab, len(body)))
    if not pushes:
        fails.append("结算无推送")
    camille_after = sum(
        1 for h in gamedata.heroes() if int(h.get("iBaseId") or 0) == 2010
    )
    if camille_after != camille_before + 1:
        fails.append("N1-3 首通未且仅未新增一名卡米尔")
    if gamedata.item_count(20010) != 0:
        fails.append("N1-3 首通英雄卡 20010 错误滞留在背包")
    if 2010 not in (fin.get("new_base") or []):
        fails.append("N1-3 结算未标记卡米尔 new_base")
    push_ops = [int(push_op) for push_op, _push_body, _push_lab in pushes]
    if 20008 not in push_ops or 20119 not in push_ops:
        fails.append("N1-3 结算未同时推送卡米尔英雄实例和新英雄图鉴")

    _body_again, ctx_again = run(10605, cs_finish, "FinishChallenge(重复)")
    if ctx_again.get("finish", {}).get("new_heroes"):
        fails.append("N1-3 重复结算错误再次发放卡米尔")
    if sum(1 for h in gamedata.heroes()
           if int(h.get("iBaseId") or 0) == 2010) != camille_after:
        fails.append("N1-3 重复结算后卡米尔数量发生变化")

    print()
    print("⑤ 任务系统（阶段479：真实配置驱动，不再是 12 条硬编码）")
    # ★ 判据换成**引擎自己算出来的状态**，不再读 gamedata.quests() 里那份旧结构。
    #   选一条「条件已达标但还没领」的真任务来验领奖链路——
    #   不硬编码 questId（真实任务 id 形如 10022/61098），也不假定刚才那关正好是它的目标关。
    import questengine as _QE
    _QE.on_login()
    probe = None
    for _r in quest_handlers.build_rows("all"):
        if _r["state"] == _QE.ST_DONE:
            probe = _r
            break
    if probe is None:
        for _qid in questcfg.all_of_type(1):
            _cs = questcfg.conds(_qid)
            if _cs and _cs[0]["kind"] == "c":
                for _ in range(int(_cs[0]["target"])):
                    _QE.track(_cs[0]["key"], 1)
                if _QE.status(_qid)["state"] == _QE.ST_DONE:
                    probe = _QE.status(_qid)
                    break
    if probe is None:
        fails.append("任务系统里找不到一条可领的任务")
    else:
        qid_probe = probe["qid"]
        print("       被测任务 id=%s 标题=%s 条件=%s"
              % (qid_probe, (questcfg.quest(qid_probe) or {}).get("m_mQuestTitle"),
                 [(c["cid"], c["cur"], c["target"]) for c in probe["conds"]]))
        want = questcfg.rewards(qid_probe)
        run(10501, b"", "任务列表")
        body, tag = run(10503, proto2.enc_wrap(10503, {"iQuestId": qid_probe}),
                        "领任务奖励")
        if not _QE.is_claimed(qid_probe):
            fails.append("任务 %s 领奖未记" % qid_probe)
        # ★ 防回归：奖励必须真的进袋（阶段468 抓到过「claimed 记了但 +0 项」）。
        got_items = gamedata.items()
        missing = [(iid, num) for iid, num, _p in (want or [])
                   if iid not in (1, 2, 4)
                   and int(got_items.get(str(iid), 0)) < num]
        print("       配置奖励 %s -> 缺 %s" % (want, missing or "无"))
        if missing:
            fails.append("任务奖励未入袋 %s" % (missing,))
        # 重复领必须被拒
        ok2, why2, _rw = _QE.claim(qid_probe)
        print("       重复领 -> %s/%s（应为 False/already）" % (ok2, why2))
        if ok2:
            fails.append("任务可重复领奖")

    print()
    print("⑤b 一键领取 + 周期档位")
    run(10513, proto2.enc_wrap(10513, {}), "一键领取")
    run(10525, proto2.enc_wrap(10525, {"iQuestType": 1,
                                       "iCanDrawRewardSublimLevel": 1}),
        "周期档位领取")

    print()
    print("⑥ 邮件：发→读→领→再领")
    gamedata.add_mail(title="欢迎", content="这是你的新手礼包",
                      items=[(cfg469.GOLD, 1000), (cfg469.DIAMOND, 10)])
    run(10801, b"", "邮件列表")
    run(10811, b"", "新邮件红点")
    run(10803, proto2.enc_wrap(10803, {"iMailId": 1}), "读信")
    run(10809, proto2.enc_wrap(10809, {"iMailId": 1}), "领附件")
    c_gold = gamedata.item_count(cfg469.GOLD)
    run(10809, proto2.enc_wrap(10809, {"iMailId": 1}), "重复领附件")
    if gamedata.item_count(cfg469.GOLD) != c_gold:
        fails.append("邮件附件可重复领")
    gamedata.add_mail(title="第二封", content="x", items=[(cfg469.DIAMOND, 5)])
    run(10817, b"", "一键领取")
    run(10301, b"", "背包(领完后)")

    print()
    print("⑦ 英雄养成（10 个 op 全链路：CS -> 存档 -> 推送）")
    # [阶段489] 这一段的判据不是「handler 没报错」，而是
    #   「客户端真发的 CS 形状 -> 存档真的变了 -> 推出去的包字段齐全」。
    import hero_growth
    hid = gamedata.heroes()[0]["iHeroId"]
    gamedata.doc()["items"][str(hero_growth.HERO_EXP_ITEM)] = 10 ** 7
    gamedata.add_currency(coin=10 ** 7)
    # 10465 升级
    _, ctx = run(10465, proto2.enc_wrap(10465, {"iHeroId": hid, "iToLevel": 2}),
                 "10465 升级")
    if gamedata.hero(hid)["iLevel"] < 2:
        fails.append("10465 没升级")
    pl = post_push(ctx, 10465)
    if not any(int(o) == 20008 for o, _b, _l in pl):
        fails.append("10465 没推 20008")
    # 练满 + 升星（10479）
    cap = hero_growth.level_cap(gamedata.hero(hid))
    hero_growth.level_up(hid, cap)
    cost = hero_growth.star_cost(gamedata.hero(hid)) or {}
    food = []
    for _i in range(int(cost.get("hero_consume") or 0)):
        f = gamedata.add_hero(gamedata.hero(hid)["iBaseId"],
                              star=gamedata.hero(hid)["iStarLevel"])
        if f:
            food.append(f["iHeroId"])
    st0 = gamedata.hero(hid)["iStarLevel"]
    _, ctx = run(10479, proto2.enc_wrap(10479, {"iHeroId": hid,
                                                "vStHeroIDs": food,
                                                "iUseItemNum": 0}),
                 "10479 升星")
    if gamedata.hero(hid)["iStarLevel"] <= st0:
        fails.append("10479 没升星")
    if not any(int(o) == 20008 for o, _b, _l in post_push(ctx, 10479)):
        fails.append("10479 没推 20008")
    # 10471 升技能
    slot = (hero_growth.skill_slots(gamedata.hero(hid)["iBaseId"]) or [{}])[0]
    # 阶段487b：hero_growth.skill_slots 的键从 index 改成了 key（= skillId），
    #   这里两种都取，免得跟着接口改动来回红。
    _skey = slot.get("index") if slot.get("index") is not None else slot.get("key")
    if slot and _skey is not None:
        c = hero_growth.skill_cost(gamedata.hero(hid), _skey) or {}
        for iid, num in (c.get("require") or []) + (c.get("must") or []):
            gamedata.add_item(iid, num)
        run(10471, proto2.enc_wrap(10471, {"iHeroId": hid, "vCostHeroId": [],
                                          "vCostItem": []}), "10471 升技能")
        if str(slot["index"]) not in (gamedata.hero(hid).get("mSkillLevel") or {}):
            fails.append("10471 没写 mSkillLevel")
    # 10481 / 10407 升华
    run(10481, proto2.enc_wrap(10481, {"iHeroId": hid}), "10481 升华")
    if int(gamedata.hero(hid).get("iSublimLevel") or 0) < 1:
        fails.append("10481 没升华")
    run(10407, proto2.enc_wrap(10407, {"iHeroId": hid}), "10407 Direct升华")
    # 21951 觉醒
    rows = hero_growth.awaken_rows(gamedata.hero(hid))
    for iid, num in ((rows[0].get("items") or []) if rows else []):
        gamedata.add_item(iid, num)
    run(21951, proto2.enc_wrap(21951, {"iHeroUid": hid, "iSlotId": 1}),
        "21951 觉醒")
    if hero_growth.awaken_count(gamedata.hero(hid).get("iAwakeningFlag")) < 1:
        fails.append("21951 没觉醒")
    # 10495 详情
    run(10495, proto2.enc_wrap(10495, {"stData": {"vHeroIds": [hid]}}), "10495 详情")
    # ★ 核心断言：10402 下发的那条 CmdHeroData 必须带全养成字段
    body, _ = run(10401, b"", "10402 英雄列表(养成后)")
    if body:
        from sdp import parse_struct as ps2, T_SBEG as SB3, T_VEC as V3
        fs2, _u = ps2(body)
        top2 = fs2[0].value if (len(fs2) == 1 and fs2[0].typ == SB3) else fs2
        tags = set()
        for f2 in top2:
            if f2.tag == 0 and f2.typ == V3:
                for e2 in f2.value[1]:
                    for s2 in (e2.value or []):
                        tags.add(s2.tag)
        for need, nm in ((3, "iExp"), (12, "iStarLevel"), (13, "iSublimLevel"),
                         (17, "iAwakeningFlag")):
            if need not in tags:
                print("       [!!] 10402 缺 %s(tag%d)" % (nm, need))
                fails.append("10402 缺 %s" % nm)
        print("       10402 元素字段 tags=%s" % sorted(tags))

    print()
    print("⑧ 落盘 → 重载（模拟重启）")
    gamedata.flush()
    n0 = (len(gamedata.heroes()), gamedata.item_count(cfg469.GOLD),
          dict(gamedata.stage_scores()), gamedata.lottery()["total"])
    state.load(state.SAVE_PATH)
    gamedata._D = None
    gamedata.load(state.SAVE_PATH)
    n1 = (len(gamedata.heroes()), gamedata.item_count(cfg469.GOLD),
          dict(gamedata.stage_scores()), gamedata.lottery()["total"])
    print("       重启前 %r" % (n0,))
    print("       重启后 %r" % (n1,))
    if n0 != n1:
        fails.append("重启丢档")

    print()
    print("⑨ 第一关常驻跳过（10602 应答 / 20275 推送 / 存档三处一致）")
    # 把存档第一关清掉，然后走每条真实下发路径
    gamedata.doc()["stages"].pop("1001001", None)
    body = proto2.enc_wrap(10602, {"vStageList": stage_rows()})
    from sdp import parse_struct as ps, T_VEC, T_SBEG as SB2
    fs, _ = ps(body)
    top = fs[0].value if (len(fs) == 1 and fs[0].typ == SB2) else fs
    first = None
    for f in top:
        if f.typ == T_VEC:
            cnt, sub = f.value
            for el in sub:
                if el.typ == SB2:
                    d = {}
                    for g in el.value:
                        d[g.tag] = g.value
                    if d.get(0) == gamedata.STAGE1:
                        first = d
                        break
            break
    print("       10602 第一关 = %r" % (first,))
    if not first or first.get(1) != gamedata.STAGE1_SCORE:
        fails.append("10602 未标记第一关")
    # 20275
    pd = proto2.enc_wrap(20275, {"vStageList": stage_rows()})
    fs2, _ = ps(pd)
    top2 = fs2[0].value if (len(fs2) == 1 and fs2[0].typ == SB2) else fs2
    ok_push = False
    for f in top2:
        if f.typ == T_VEC:
            cnt, sub = f.value
            for el in sub:
                if el.typ == SB2:
                    d = {}
                    for g in el.value:
                        d[g.tag] = g.value
                    if d.get(0) == gamedata.STAGE1 and d.get(1) == gamedata.STAGE1_SCORE:
                        ok_push = True
            break
    print("       20275 第一关已标记 = %s" % ok_push)
    if not ok_push:
        fails.append("20275 未标记第一关")
    # 存档
    stage_rows()      # 再调一次，确保有副作用时也补齐
    if int(gamedata.doc()["stages"].get(str(gamedata.STAGE1), 0)) != gamedata.STAGE1_SCORE:
        fails.append("存档未补齐第一关")
    print("       存档 1001001 = %d" % int(
        gamedata.doc()["stages"].get(str(gamedata.STAGE1), 0)))

    print()
    print("⑨ A 级项回归断言（阶段469 新增）")

    # A1：关卡链必须是配置表里的全部主线关卡，不是硬编码的前 N 章
    ids = stage_ids()
    want_ids = cfg469.stage_ids()
    print("       关卡数=%d（配置表 %d）首=%s 末=%s"
          % (len(ids), len(want_ids), ids[0] if ids else None, ids[-1] if ids else None))
    if len(ids) < 100:
        fails.append("关卡数只有 %d，A1 未打通" % len(ids))
    # ★ 阶段477：比**集合**，不比序列 —— 现在顺序按客户端幕序（preStage 链），
    #   而 cfg469.stage_ids() 是 id 升序；第 9 章两者刻意不同
    #   （1009007 -> 1009017(N9-8) -> 1009008(N9-9)，见 stage_alias.py）。
    if set(ids) != set(want_ids):
        fails.append("stage_ids 与配置表关卡集合不一致（多 %s 少 %s）"
                     % (sorted(set(ids) - set(want_ids))[:5],
                        sorted(set(want_ids) - set(ids))[:5]))
    # 幕序必须让每关的前置都排在它前面
    _pre = {}
    for s in ids:
        d = ((stage_alias._doc or {}).get("main", {}).get(str(s), {}))
        _pre[s] = [int(x) for x in (d.get("m_PreStageId") or [])]
    _seen, _bad = set(), []
    for s in ids:
        for p in _pre[s]:
            if p not in _seen:
                _bad.append((s, p))
        _seen.add(s)
    print("       幕序下前置未先出现的关卡: %d %s" % (len(_bad), _bad[:3]))
    if _bad:
        fails.append("幕序不正确（%d 处前置未先出现）" % len(_bad))
    # 每一关都必须在 Stage 表里有真值行（否则客户端拿不到波次）
    no_cfg = [s for s in ids if not cfg469.stage(s)]
    if no_cfg:
        fails.append("%d 关在 Stage 表里查不到" % len(no_cfg))
    print("       Stage 表里查不到的关卡: %d" % len(no_cfg))
    # 每关都要有波次数据（A1 的战斗前提）
    no_wave = [s for s in ids
               if cfg469.stage_wave_ids(s) and not cfg469.waves(cfg469.stage_wave_ids(s)[0])]
    print("       有 waveId 但查不到波次行的关卡: %d" % len(no_wave))
    if len(no_wave) > len(ids) * 0.2:
        fails.append("波次缺失过多（%d/%d）" % (len(no_wave), len(ids)))

    # A2：星级条件必须进 vFinishedCondition，且随星级增长
    probe = [s for s in ids if s != gamedata.STAGE1][:3]
    sc_ok = True
    for sid in probe:
        gamedata.doc()["stages"].pop(str(sid), None)
        row0 = [r for r in stage_rows() if r["iStageId"] == sid][0]
        gamedata.set_stage_score(sid, 3)
        row3 = [r for r in stage_rows() if r["iStageId"] == sid][0]
        c0 = row0.get("vFinishedCondition") or []
        c3 = row3.get("vFinishedCondition") or []
        cfg_cond = cfg469.stage_star_conditions(sid)
        print("       %-8s 配置条件=%s  0星下发=%s  3星下发=%s"
              % (sid, cfg_cond, c0, c3))
        if c0:
            fails.append("%s 0 星不该有达成条件" % sid)
        if not c3:
            fails.append("%s 3 星应有达成条件" % sid)
        if not set(c3) <= set(cfg_cond):
            fails.append("%s 下发条件不在配置列表里" % sid)
        # 描述必须能查到（客户端就是拿 id 去查描述）
        for cid in c3:
            d = cfg469.star_conditions().get(cid)
            if not d or not (d.get("m_mConditionText") or d.get("m_Desc")):
                fails.append("%s 条件 %s 查不到描述" % (sid, cid))
                sc_ok = False
        gamedata.doc()["stages"].pop(str(sid), None)
    print("       条件描述可查: %s" % sc_ok)

    # A3/A4：物品必须是真实 id（能在 Item 表里查到名字与图标资源）
    gamedata.doc()["items"] = {}
    for iid, num in ((cfg469.GOLD, 123), (cfg469.DIAMOND, 45),
                     (cfg469.ENERGY, 6), (cfg469.HERO_EXP_POTION, 7)):
        gamedata.add_item(iid, num)
    it = gamedata.items()
    print("       背包: %s" % it)
    for iid in (cfg469.GOLD, cfg469.DIAMOND, cfg469.ENERGY, cfg469.HERO_EXP_POTION):
        info = cfg469.item(iid)
        if not info or not info.get("name"):
            fails.append("物品 %s 无名称" % iid)
            continue
        if not info.get("res"):
            fails.append("物品 %s 无图标资源名" % iid)
        print("       [OK] %-4s %-10s icon=%-12s"
              % (iid, info["name"], info["res"]))
    body = proto2.enc_wrap(10302, {"vItemList": [
        {"iItemId": int(k), "iNum": int(v)} for k, v in it.items()]})
    fs3, used3 = ps(body)
    print("       10302 背包下发 %dB，解析 %d/%d" % (len(body), used3, len(body)))
    if used3 != len(body):
        fails.append("背包下发字节不自洽")
    # 邮件附件也要用真实 id
    gamedata.add_mail(title="阶段469", content="真实物品 id",
                      items=[(cfg469.GOLD, 5000), (cfg469.DIAMOND, 50)])
    gotmail = [m for m in gamedata.mail_box() if m.get("sTitle") == "阶段469"][-1]
    got = gamedata.claim_mail(gotmail["iMailId"])
    print("       邮件附件领取 -> %s" % (got,))
    if not got or got[0][0] != cfg469.GOLD:
        fails.append("邮件附件不是真实物品 id")

    # B 级：商店必须有真实商品，且引用的 itemId 能在 Item 表里查到
    prod = shop469.shop_products(limit=20)
    print("       商店在售=%d，抽样 %d 件" % (shop469.product_num(), len(prod)))
    if not prod:
        fails.append("商店无真实商品")
    for p in prod[:3]:
        info = cfg469.item(p["itemId"])
        print("       [%s] pid=%-8s item=%-7s 价 %sx%s  %s"
              % ("OK" if info else "??", p["productId"], p["itemId"],
                 p["priceItemId"], p["priceNum"], (info or {}).get("name")))
        if not info:
            fails.append("商品 %s 引用的 item %s 查不到" % (p["productId"], p["itemId"]))
    body = handlers_shop_probe()
    print("       11752 商店下发 %dB" % len(body))

    print()
    if fails:
        print("自检失败 %d 项：%s" % (len(fails), fails))
        return 1
    print("ALL PASS")
    return 0


def handlers_shop_probe():
    """只为自检用：跑一次 11751 并返回字节。"""
    body, _ = h_shop_list({})
    return body


if __name__ == "__main__":
    sys.exit(_selftest())
