# -*- coding: utf-8 -*-
"""任务系统的协议层（阶段479）—— 把 questengine 的状态喂给客户端、把客户端的动作落到引擎。

=================================================================
【为什么另开一个文件，而不是塞回 handlers.py】
=================================================================
handlers.py 已经 1300 行。任务系统的协议面有 **12 个 op**（10501~10526 里的一大半），
塞进去会把那张文件推到更难维护。更重要的是：任务这一块正在多代理并行开发
（`quest_taps.py` 打点层要动 handlers.dispatch，`_gm/` 要动面板），
把新逻辑集中在**一个新文件**里，handlers.py 只需要改三处极小的地方：

    HANDLERS 里挂 12 个 op、post_push 里加一句 dispatch、selftest 换成新引擎。

=================================================================
【12 个 op 的接线依据】
=================================================================
字段 tag 全部来自 `_docs/proto2.json`（客户端导出的权威表），不是猜的：

  10501 Quest_GetList_CS      -> 10502 vQuest / vAchievementList / vPeriodQuestInfo
  10503 Quest_TakeReward_CS   -> 10504 iQuestId / vReward / iActivityId
  10505 CompleteSpecialQuest  -> 10506 iQuestId
  10507 Quest_ClientReport    -> 10508（空）
  10509 RookieWeekFresh       -> 10510（空）
  10513 TakeAllReward         -> 10514 vQuestIdList / vReward
  10515 Achievement_GlobalFinish -> 10516（空对象，私服没有全服统计）
  10517 HeroBranchReward      -> 10518 vReward
  10519 DispatchHero          -> 10520（空）
  10521 SubmitItem            -> 10522（空）
  10523 TakeFortuneReward     -> 10524
  10525 TakePeriodQuestReward -> 10526 iQuestType / iCanDrawRewardSublimLevel

【周期任务「升华等级」的诚实说明】
  `CmdPeriodQuestInfo{iQuestType, iSublimLevel, iCurSublimCompleteNum,
                      iRewardStatus, iCanDrawRewardSublimLevel}` 的**配置侧真值没导出**
  （QuestTab 里没有催化/升华表）。本模块用的是**从数据本身推出来的可验证模型**：

    「完成 N 个每日任务」这一档，在配置里就是**一条真实任务**（条件 cid=100），
    例：Quest 10029 = `19002/...` 之外的 `100/8;` + 奖励 `4,30`（钻石 30）。
    QuestTab.m_TopQuest 列出来的 10029/10027/10028/10035… 正好就是这批档位任务。

  所以：
    ｜档位（iSublimLevel）= 把该页签的档位任务按 target 升序排出的序号（1 起）
    ｜iCurSublimCompleteNum = 本周期内已完成（可领/已领）的该页签任务数
    ｜iCanDrawRewardSublimLevel = 当前**已达标且未领**的最低档位序号（0 = 没有）
  而 10525「领取档位奖励」**走的是同一条领奖路径**（QE.claim），
  所以从 10503 领和从 10525 领**不会双发**——先到的那个把状态写成 claimed。
  这是刻意的：宁可两条路都不给重复奖励，也不要给重复奖励。

自检：python quest_handlers.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import builders
import cfg469          # [阶段495] itemId 常量（GOLD/CMD_EXP/ENERGY/DIAMOND）
import gamedata
import proto2
import questcfg
import questengine as QE
from sdp import parse_struct, T_SBEG, T_VEC, T_POS

# ---------------------------------------------------------------- CS 解析
_q_top = None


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
        if f.tag == tag:
            return f.value if f.typ == T_POS else default
    return default


def _ints(fields, tag):
    for f in fields:
        if f.tag == tag and f.typ == T_VEC:
            _, sub = f.value
            return [x.value for x in sub if x.typ == T_POS]
    return []


# ---------------------------------------------------------------- 状态映射
# 【定案 —— 字节级铁证，不是推断了】
#   来源：客户端 Lua `common/defines`（chunk 里 QuestState 的定义指令 + 常量表）：
#
#       0319 NEWTABLE A=1 B=4 C=0                 ← 恰好 4 个成员，maxstack=8
#       0320 LOADK    A=2 K328='QuestState_Lock'
#       0321 SETTABLE A=1 B=45  C=5               ← B = value 的常量索引
#       0322 LOADK    A=2 K329='QuestState_Doing'
#       0323 SETTABLE A=1 B=29  C=5
#       0324 LOADK    A=2 K330='QuestState_Finish'
#       0325 SETTABLE A=1 B=31  C=5
#       0326 LOADK    A=2 K331='QuestState_Over'
#       0327 SETTABLE A=1 B=33  C=5
#
#       K[45] = -1   ← Lock
#       K[29] =  1   ← Doing
#       K[31] =  2   ← Finish
#       K[33] =  3   ← Over
#
#   映射规则本身用同文件 `ItemQuality`（13 成员，同结构）反验：
#       B 序列 29,31,33,186,188,… 读出来是 1,2,3,4,5,… 连续 1..10 零缺口 ——
#       Lua 常量表按值去重，映射错一位这串就不连续了。
#   另一条反证：0 这个常量已被 `QuestSubType.None` 用掉（K[39]=0），
#   若 Lock 也等于 0 必然复用 K[39]，但实测 Lock 走的是 **K[45]=-1**。
#
#   ⇒ 合法取值集合 = {-1(Lock), 1(Doing), 2(Finish), 3(Over)}。
#     **注意与 QuestTyupe 起点不同**（那个是 1-based 且没有负值），两套编号别混用。
#
#   默认只发 1/2/3 三档（Lock 是客户端的占位值）；要用 -1 就设
#   WOR_QUEST_LOCK_STATE=-1（当前默认），设成 0 可回到「Lock=0」的旧行为。
def lock_state():
    try:
        return int(os.environ.get("WOR_QUEST_LOCK_STATE", "-1"))
    except ValueError:
        return -1


# 引擎状态 -> 协议 iState（Doing/Finish/Over 三档已定案）
_PROTO_STATE = {1: 1, 2: 2, 3: 3}


def _state_of(st):
    """引擎状态（0=LOCKED 1=DOING 2=DONE 3=CLAIMED）-> 协议里的 iState。"""
    s = int(st["state"])
    if s == 0:
        return lock_state()
    return _PROTO_STATE.get(s, 1)


def vecstep_enabled():
    """要不要下发 `vecCurrStep`（任务进度条）。

    默认**开**。理由：`iCurrStep` 客户端根本不读，进度条完全靠 `vecCurrStep`
    （`GameData/QuestData` 的 `GetCurrStep(..., vecCurrStep)`，反汇编确证）；
    不发就是「任务面板没有进度显示」。
    元素编码沿用同类 int 向量已验证的约定（见 builders.quest 的注释）。
    万一实机发现面板异常，`WOR_QUEST_VECSTEP=0` 一行关掉。
    """
    return os.environ.get("WOR_QUEST_VECSTEP", "1") != "0"


def quest_row(st, full=False):
    """一条 CmdQuestInfo。"""
    steps = st.get("steps") if vecstep_enabled() else None
    return builders.quest(int(st["qid"]), _state_of(st),
                          int(st.get("cur") or 0),
                          vec_step=steps or None)


# ---------------------------------------------------------------- 下发哪些任务
# 页签（每日/每周/每月/挑战）+ 主线（type 6/9）。
# 其余 type（50/120+/200+ 那些）是**活动/赛季任务**，归属各自的玩法面板，
# 私服没有那套活动框架 —— 发出去只会让客户端拿到查不到 tab 的任务。
TAB_TYPES = lambda: [t["type"] for t in questcfg.tabs()]
MAIN_TYPES = questcfg.MAIN_TYPES
# 多日任务（DAY 1..7 × 2 页）的 QuestType —— 实测 `CData_MultiDayQuest` 引用的 27 条
# 全部是 **type=4**（「通关任意关卡40次」「累计击杀怪物2000只」…）。
# 这张表就是「有独立 UI」的证据，所以它引用的 type 必须一起下发。
MULTIDAY_TYPES = (4,)
# Player-detail achievement overview/list read these quest families directly.
ACHIEVEMENT_TYPES = (60, 62)
# 英雄之路里的“支线”页签。它不是 type 9（进阶之路），而是
# CData_DestinyBranch 引用的 type 57 任务组。
DESTINY_BRANCH_TYPES = (57,)
# CData_DestinyBranch is available in the client and in the runtime export,
# but was not included in questcfg.json.  Keep its official group/order/gate
# mapping here so type-57 rows can be served without inventing progression.
DESTINY_BRANCH_GATES = (
    (5701, 1, 61014), (5705, 2, 61021), (5702, 3, 61030),
    (5703, 4, 61030), (5704, 5, 61039), (5707, 6, 61039),
    (5711, 7, 61057), (5706, 8, 61109), (5710, 9, 61068),
    (5709, 10, 61068), (5708, 11, 61123), (5712, 12, 61039),
    (5713, 13, 61212),
)


def servable_types():
    """要下发的 QuestType 集合。

    【判据不是「猜哪些像任务」，而是「哪张 UI 配置引用了它」】
      · `QuestTab`      -> 任务面板的 4 个页签（每日/每周/每月/挑战）
      · `MultiDayQuest` -> 多日任务（新手 7 日）面板，实测是 type 4
      · 主线 type 6/9    -> 战役/剧情任务（QuestTab 里没有它，但它是配置里唯一
                            以「通关战役关卡X-Y」为标题的任务族）
    其余的 type（50/120+/200+…）属于**活动/赛季**面板，私服没有那套活动框架，
    文档里明确列为「不下发」。
    """
    env = os.environ.get("WOR_QUEST_TYPES")
    if env:
        out = []
        for x in env.split(","):
            x = x.strip()
            if x.lstrip("-").isdigit():
                out.append(int(x))
        if out:
            return out
    out = (list(TAB_TYPES()) + list(MULTIDAY_TYPES) +
           list(DESTINY_BRANCH_TYPES) + list(MAIN_TYPES) +
           list(ACHIEVEMENT_TYPES) + [71, 240])
    seen, uniq = set(), []
    for t in out:
        if t not in seen:
            seen.add(t)
            uniq.append(t)
    return uniq


def _visible_progress_ids(qtype):
    """Return completed groups plus the current group for sequential roads.

    The client derives the current chapter from the highest group present in
    ``vQuest``.  Sending future groups as locked therefore jumps the UI to the
    final chapter.  Future groups must be absent until their predecessor is
    claimed; ``_dependents`` pushes the next group immediately when that
    happens.
    """
    qtype = int(qtype)
    groups = questcfg.quest_group_order(qtype)
    if not groups:
        return None

    visible = set()
    for group in groups:
        ids = questcfg.quests_in_group(qtype, group)
        visible.update(ids)
        if qtype == 6:
            milestone = questcfg.destiny_milestone(group)
            complete = bool(milestone and QE.is_claimed(milestone))
        else:
            complete = bool(ids and all(QE.is_claimed(qid) for qid in ids))
        if not complete:
            break
    return visible


def _visible_destiny_branch_ids():
    """Type-57 branch quests whose configured main-road gate was claimed."""
    visible = set()
    all_branch_ids = questcfg.all_of_type(57)
    for group, order, unlock_qid in DESTINY_BRANCH_GATES:
        # Without the first group the client does not create the branch tab at
        # all.  Later groups keep the official main-road claim gate.
        if order != 1 and not QE.is_claimed(unlock_qid):
            continue
        visible.update(
            qid for qid in all_branch_ids
            if int((questcfg.quest(qid) or {}).get("m_QuestGroup") or 0) == group)
    return visible


def _destiny_branches_unlocked_by(qid):
    """Branch quest ids that become visible when a main-road quest is claimed."""
    out = []
    all_branch_ids = questcfg.all_of_type(57)
    for group, _order, unlock_qid in DESTINY_BRANCH_GATES:
        if unlock_qid != int(qid):
            continue
        out.extend(
            branch_qid for branch_qid in all_branch_ids
            if int((questcfg.quest(branch_qid) or {}).get("m_QuestGroup") or 0)
            == group)
    return out


def build_rows(which="all", now=None):
    """要下发的行（去重、稳定排序）。

    ★ 硬契约（客户端侧已反汇编确证，`GameData/QuestData` main/62 第 0004-0007 行）：
          local cfg = self:GetQuestConfig(v.iId)      -- = CData_Quest.GetValue_ByID(iId)
          if cfg.m_QuestType ~= ... then              -- cfg 为 nil 时**直接 Lua 报错**
      也就是说：**vQuest 里每一条的 iId 都必须在 `CData_Quest` 里有配置行**，
      否则不是「这一条被忽略」，而是**整个列表的处理中断**。
      本函数的 id 全部来自 Quest 表本身，所以天然满足；这里再显式过滤一次，
      是为了让「有人手工往 ctx 塞 id / 环境变量指定了怪 type」这类情况也不会把链路打崩。
    """
    seen, out = set(), []
    types = servable_types() if which == "all" else [which]
    for t in types:
        if t == "main":
            ids = questcfg.main_quests()
            period_ids, active_top = set(), set()
        else:
            qtype = int(t)
            ids = questcfg.all_of_type(qtype)
            if qtype == 71:
                import camp_building
                ids = camp_building.quests()
            progress_ids = (_visible_progress_ids(qtype)
                            if qtype in MAIN_TYPES else None)
            if progress_ids is not None:
                ids = [qid for qid in ids if qid in progress_ids]
            if qtype in DESTINY_BRANCH_TYPES:
                branch_ids = _visible_destiny_branch_ids()
                ids = [qid for qid in ids if qid in branch_ids]
            period_ids = questcfg.period_quest_ids(qtype)
            active_top = set(active_top_quests(qtype, now))
        for qid in ids:
            if qid in seen or not questcfg.quest(qid):
                continue                 # 配置里没有的行一律不发（见上面的硬契约）
            if qid in period_ids and qid not in active_top:
                continue                 # 历史/其他升华等级的顶部奖励不能变成普通任务行
            if not QE.visible(qid, now):
                continue
            seen.add(qid)
            out.append(QE.status(qid, now))
    if which == "all":
        # Delay-gift quests use type 54, which also contains unrelated live
        # activities.  Add only the 14 purchased entitlement quests instead
        # of exposing the entire unsupported activity quest family.
        for qid in QE.delay_gift_quest_ids(active_only=True):
            if qid in seen or not questcfg.quest(qid) or not QE.visible(qid, now):
                continue
            seen.add(qid)
            out.append(QE.status(qid, now))
    if which == 'all':
        import newbie_official
        for qid in newbie_official.visible_quest_ids():
            if qid not in seen:
                seen.add(qid)
                out.append(QE.status(qid, now))
        import union_quests
        out.extend(union_quests.rows())
    import battle_pass
    for qid in battle_pass.quest_ids(now):
        q = questcfg.quest(qid)
        if qid not in seen and q and (which == 'all' or str(which) == str(q['m_QuestType'])):
            seen.add(qid)
            out.append(QE.status(qid, now))
    if which == 'all' or str(which) == '200':
        import pirate_activity
        ids = set(pirate_activity.QUESTS)
        out = [r for r in out if int(r.get('qid') or 0) not in ids]
        out.extend(pirate_activity.quest_states())
    return out


# ---------------------------------------------------------------- 周期任务档位
def tier_quests(qtype):
    """某页签的「进度奖励」档位任务（条件全是「完成N个该页签任务」）。

    判据来自配置本身：这类任务的条件 condId ∈ {100 每日, 10505 每周, 17101 每月}，
    且**所有**条件都是这一类（避免把「既要求通关又要求完成N个每日」的普通任务误判成档位）。
    """
    return sorted(questcfg.period_quest_ids(int(qtype)))


def active_top_quests(qtype, now=None):
    """Return the one top progress-reward quest active for this account.

    Promotion level chooses the reward amount; stage gates choose the
    early/mid/late-game target.  Rows whose enable stage is ``99999999`` are
    retired client-data variants and must never be emitted as live tasks.
    """
    qtype = int(qtype)
    max_level = questcfg.max_period_level(qtype)
    if max_level <= 0:
        return []
    level = min(QE.promote_drawn(qtype, now) + 1, max_level)
    candidates = questcfg.period_top_candidates(qtype, level)
    current = []
    for qid in candidates:
        q = questcfg.quest(qid) or {}
        if int(q.get("m_EnableStage") or 0) == 99999999:
            continue
        if QE.visible(qid, now) and not QE.locked(qid, now):
            current.append(int(qid))
    if current:
        return current[:1]

    # Defensive fallback for incomplete stage data: keep one configured row,
    # never the entire historical set.
    fallback = [int(qid) for qid in candidates
                if int((questcfg.quest(qid) or {}).get("m_EnableStage") or 0)
                != 99999999 and QE.visible(qid, now)]
    return fallback[:1]


def _promote_complete_num(qtype, now=None):
    """Permanent ordinary-task claims used by DayWeekMonthCount promotion."""
    qtype = int(qtype)
    total = QE.counter("quest_claim", qtype, "p", now)
    top_claims = sum(QE.counter("quest_claim", qid, "p", now)
                     for qid in questcfg.period_quest_ids(qtype))
    retired_claims = sum(QE.counter('quest_claim', qid, 'p', now)
                        for qid in questcfg.all_of_type(qtype)
                        if questcfg.retired(qid) and qid not in questcfg.period_quest_ids(qtype))
    return max(0, int(total) - int(top_claims) - int(retired_claims))


def period_info(now=None):
    """vPeriodQuestInfo —— 每个有升华档位的页签一条。

    【真值】档位来自 `CData_DayWeekMonthCount`（见 questcfg.period_tiers）：
        每日: 完成 30 / 90 / 180 个每日任务 -> 各给钻石 100
        每周: 完成  8 / 24      个每周任务 -> 各给钻石 100
        每月: 完成  6 /  6      个每月任务 -> 各给钻石 100
    「完成数」取的就是**本周期内该页签已完成（可领+已领）的任务数** ——
    这正是档位任务自己的描述语义（「完成N个每日任务」）。

    `iRewardStatus` 用「已领到第几档」表示（配置里没有位掩码字段，
    客户端读的是它自己的状态；这里给一个单调递增的档位号，语义一致且可解释）。
    """
    out = []
    for tab in questcfg.tabs():
        t = int(tab["type"])
        tiers = questcfg.period_tiers(t)
        if not tiers:
            continue
        drawn = QE.promote_drawn(t, now)
        cur = _promote_complete_num(t, now)
        max_level = questcfg.max_period_level(t)
        current_level = min(drawn + 1, max_level)
        next_tier = next((x for x in tiers
                          if int(x["level"]) == drawn + 1), None)
        can = (int(next_tier["level"])
               if next_tier and cur >= int(next_tier["need"] or 0) else 0)
        # `iRewardStatus` 的取值来自客户端枚举 `PeriodQuestSublimRewardState_*`
        # （已由字节级证据定案）：**Limit=0 / CanDraw=1 / HadDraw=2**。
        # 首版这里填的是「已领到第几档」，那是错的（那是把档位号塞进了状态位）。
        if can:
            status = 1                 # CanDraw：有档位可领
        elif next_tier is None:
            status = 2                 # HadDraw：已经处于最终档
        else:
            status = 0                 # Limit：下一档尚未达到
        out.append({
            "iQuestType": t,
            "iSublimLevel": int(current_level),
            "iCurSublimCompleteNum": int(cur),
            "iRewardStatus": int(status),
            "iCanDrawRewardSublimLevel": int(can),
        })
    return out


def _completed_num(qtype, rows):
    """本周期内该页签「已完成（可领+已领）」的任务数。

    档位任务的描述是「完成N个每日任务」，N 的语义就是它。
    """
    period_ids = questcfg.period_quest_ids(int(qtype))
    return sum(1 for qid, r in rows.items()
               if int(qid) not in period_ids
               and r["state"] in (QE.ST_DONE, QE.ST_CLAIMED))


# ---------------------------------------------------------------- 10501 列表
def h_list(ctx):
    hero_reward_repair = QE.repair_hero_group_reward_claim()
    event_repair = QE.repair_false_task_events()
    QE.recover_signin_history()
    repair = QE.repair_strict_claims()
    repaired_equips = QE.repair_trial_equipment_rewards()
    if repaired_equips:
        ctx.setdefault("equip_push", {}).setdefault("update", []).extend(repaired_equips)
    QE.on_login_once()
    now = None
    rows = build_rows("all", now)
    achv = achievement_list(now)
    period = period_info(now) if os.environ.get("WOR_QUEST_PERIOD", "1") != "0" else []
    body = builders.quest_list_sc([quest_row(r) for r in rows],
                                  achievements=achv, period=period)
    retired_ids = [qid for qid in questcfg.QUESTS() if questcfg.retired(qid)]
    if retired_ids:
        ctx.setdefault('quest_pushes', []).append((20172,
            proto2.enc_wrap(20172, {'vQuestIds': retired_ids}), 'Remove retired quest variants'))
    # 记基线：下发之后才知道「哪些变了」，避免打点触发时把全表推一遍
    import union_quests
    import pirate_activity
    QE.note_states([r for r in rows if not union_quests.is_guild(r['qid'])
                    and r['qid'] not in pirate_activity.QUESTS])
    n_done = sum(1 for r in rows if r["state"] == QE.ST_DONE)
    suffix = ""
    if hero_reward_repair.get("applied"):
        suffix += " 修复英雄奖励空领%d条" % hero_reward_repair["removed"]
    if event_repair.get("applied"):
        suffix += " 修复误计数%d项" % event_repair["counters"]
    if repair.get("applied"):
        suffix += " 修复领取%d条" % repair["removed"]
    if repaired_equips:
        suffix += " 修复装备奖励%d件" % len(repaired_equips)
    return (body, "Quest_GetList_SC(%d条 可领%d 成就%d 周期%d Lock=%d%s)"
            % (len(rows), n_done, len(achv or []), len(period), lock_state(), suffix))


# ---------------------------------------------------------------- 成就
# QuestData:_GetAchievementQuestFormConfig reads QuestTyupe.Achievement (60)
# and HideAchievement (62). RookieWeek (4) is not an achievement type.
def achievement_list(now=None):
    env = os.environ.get("WOR_QUEST_ACHV_TYPES",
                         ",".join(str(t) for t in ACHIEVEMENT_TYPES))
    types = [int(x) for x in env.split(",") if x.strip().lstrip("-").isdigit()]
    if not types:
        return None
    out = []
    for t in types:
        for qid in questcfg.all_of_type(t):
            if not QE.is_claimed(qid):
                continue
            rec = QE.record(qid) or {}
            out.append((qid, int(rec.get("ts") or int(time.time()))))
    return out


# ---------------------------------------------------------------- 领取
def _reward_cmds(rewards):
    """配置奖励 (iid, num, param3) → 下发的 CmdIDNum 列表。

    ★ 阶段484 两个修正（都有实跑证据，见 阶段484_奖励id空间审计.md）：

    ① **滤掉客户端认不出的 id**。任务引擎会先把 3000105 掉落组
       解析成英雄卡 20012；其余无法解析的悬空 id 仍过滤。客户端
       `_GetRewardList`（GameData/GameData main/41）查 CData_Item 失败就
       **整批 return nil** ⇒ 领奖弹窗一个奖励都不显示。
       判据复用 handlers._reward_ok（阶段477 为关卡掉落做的同一件事）。

    ② **配置 param 不能直传 iParam**。客户端用 `iParam` 查询英雄或装备实例，
       不是「英雄/道具」标记。
       配置第 3 列不是 uid：实测 4170 条里带 `1` 的 23 条 id **全是装备**。
       领取引擎先把装备配置星级替换为新装备 UID；英雄同样带新实例 UID。
       实例数据通过 20114 / 20008 下发，普通物品用 0。
    """
    out = []
    # 惰性导入：handlers 在模块级 import 本模块（循环导入），顶层 import 会炸。
    import handlers as H
    for iid, num, p3 in rewards or []:
        iid = int(iid)
        if not H._reward_ok(iid):
            continue                      # ① 认不出的不发（否则整批被客户端丢弃）
        # Instance rewards bind to newly-created objects; ordinary items use zero.
        try:
            import cfg469
            import equip_cfg
            import equip_store
            equip = equip_store.by_uid(p3) if equip_cfg.equip_base(iid) and p3 else None
            hero_param = (int(p3) if cfg469.item_hero_base(iid) or (
                equip and int(equip.get("iItemId") or 0) == iid) else 0)
        except Exception:  # noqa: BLE001
            hero_param = 0
        out.append(builders.item(iid, int(num), hero_param))
    return out


def _plan_rewards(ctx, rewards):
    """把奖励的**变化**记成推送计划（物品 / 金币 / 指挥官经验 / 钻石 / 体力）。

    ★★ [阶段495 ★ 修复「任务领体力不到账」] itemId 语义必须用 cfg469 的常量 ★★

      旧实现写的是：
          if   iid == 1: coin += num
          elif iid == 4: diamond += num
          elif iid == 2: energy += num        <- **错**
          else:          items.append(...)

      而 `cfg469` 里的真值是：
          1 = 金币   2 = **指挥官经验**   3 = **体力**   4 = 钻石

      于是 `id=3`（体力）落进了 else，被当成**背包道具**走 20007；
      客户端 `GetItemNumById(3)` 命中 `CurrencyType.Energy` -> 读 `GetEnergy()`，
      **根本不看背包** => 领了体力奖励，顶栏那个闪电数字一点不动。
      而 `id=2` 在全部 3325 条任务里**一次都没出现过**（实测分布：
      1x348、3x167、4x550、36x176、8x122...，2x0），
      所以 `elif iid == 2: energy` 是个**从来不会执行的死分支**。

      用户截图（挑战任务）：「使用召唤60次 -> 25 体力」「英雄进阶22次 -> 10 体力」
      领了都不加，金币/钻石那几条正常 —— 正是这个 bug 的症状。

      => 现在按常量分派，并把指挥官经验（2）也接上 20002。

    ★★ [阶段496] 进一步：把这里手抄的四路 if/elif **删掉**，直接交给
      `builders.reward_pushes`。理由与阶段495 引入它时一样 ——
      同一个「奖励 → 推送」的映射只要有两份实现就一定会漂移：
        · 这里没有水晶族分支 ⇒ 8/22/26 掉进 else 被当背包道具走 20007，
          而客户端读的是 `m_mNegSpecialItem` ⇒「任务给了水晶，召唤界面不涨」
        · 这里没有 `hero_exp`（id=5）分支 ⇒ 5 走 m_ExpItem（20135）
      通道判定集中在 `builders.item_channel`（= 字节码导出的分派链），
      出包集中在 `builders.reward_pushes`；本函数只负责「返回哪些是背包道具」。
    """
    items = []
    hero_items = []
    equip_items = []
    import equip_cfg
    import equip_store
    for iid, num, param in rewards:
        iid, num = int(iid), int(num)
        if equip_cfg.equip_base(iid):
            equip = equip_store.by_uid(param)
            if equip and int(equip.get("iItemId") or 0) == iid:
                equip_items.append(equip)
            continue
        try:
            import cfg469
            base_id = int(cfg469.item_hero_base(iid) or 0)
        except Exception:  # noqa: BLE001
            base_id = 0
        if base_id > 0 and int(param or 0) > 0:
            hero_items.append((iid, base_id, int(param)))
            continue
        if builders.item_channel(iid) != "bag":
            continue            # 货币 / 水晶 / 经验书都走自己的通道，不塞背包
        items.append((iid, num))
    # 真正造包直接交给 builders.reward_pushes（与关卡结算/邮件/养成共用同一处）
    ctx.setdefault("quest_pushes", [])
    normal = [(int(i), int(n)) for i, n, p in rewards
              if not equip_cfg.equip_base(i)
              if not any(int(i) == hi and int(p or 0) == uid
                         for hi, _base, uid in hero_items)]
    ctx["quest_pushes"].extend(builders.reward_pushes(normal))
    if equip_items:
        ctx.setdefault("equip_push", {}).setdefault("update", []).extend(equip_items)

    if hero_items:
        import hero_growth
        rows = []
        by_base = {}
        for _iid, base_id, uid in hero_items:
            hero = gamedata.hero(uid)
            if hero:
                rows.append(hero_growth.hero_row(hero))
                by_base[base_id] = by_base.get(base_id, 0) + 1
        if rows:
            ctx["quest_pushes"].append(
                (20008, builders.push_hero_data(rows),
                 "Push_SetHeroData(任务奖励 %d 个英雄)" % len(rows)))
        for base_id, made in by_base.items():
            owned = sum(1 for h in gamedata.doc().get("heroes", [])
                        if int(h.get("iBaseId") or 0) == int(base_id))
            if owned == made:
                ctx["quest_pushes"].append(
                    (20119, builders.push_get_new_base_hero(base_id),
                     "Push_GetNewBaseHero(任务首次得到 %d)" % base_id))
    return items


def _dependents(qid):
    """领了 qid 之后**状态会变**的任务：以它为 `m_PreQuest` 的那些。

    为什么要推它们：挑战任务是一条 449 条的 `m_PreQuest` 链（300004 -> 300005 -> …），
    领了前一条，后一条才从「未解锁」变「进行中」。**不推的话，客户端要重登才看得到**
    —— 面板上表现为「领完一条，后面的还是灰的」。
    """
    idx = _DEP.get("idx")
    if idx is None:
        idx = {}
        for qid2, q in questcfg.QUESTS().items():
            pre = int(q.get("m_PreQuest") or 0)
            if pre:
                idx.setdefault(pre, []).append(int(qid2))
        _DEP["idx"] = idx
    out = list(idx.get(int(qid), []))
    q = questcfg.quest(qid) or {}
    qtype = int(q.get("m_QuestType") or 0)
    group = int(q.get("m_QuestGroup") or 0)
    order = questcfg.quest_group_order(qtype)
    if group in order:
        if qtype == 6:
            milestone = questcfg.destiny_milestone(group)
            if milestone and milestone != int(qid):
                out.append(milestone)       # 本章已领取任务数变化，章节进度要立即刷新
        group_ids = questcfg.quests_in_group(qtype, group)
        group_complete = (int(qid) == questcfg.destiny_milestone(group)
                          if qtype == 6 else all(QE.is_claimed(x) for x in group_ids))
        pos = order.index(group)
        if group_complete and pos + 1 < len(order):
            out.extend(questcfg.quests_in_group(qtype, order[pos + 1]))
    out.extend(_destiny_branches_unlocked_by(qid))
    return out


_DEP = {}


def _plan_quest_rows(ctx, ids):
    """把变动的任务行推给客户端（单条用 20009，多条用 20140）。"""
    ctx.setdefault("quest_pushes", [])
    pushed = ctx.setdefault("quest_pushed_ids", set())
    full = []
    for qid in ids:
        full.append(int(qid))
        full.extend(_dependents(qid))
    seen, states, rows = set(), [], []
    for qid in full:
        if qid in seen or not questcfg.quest(qid) or questcfg.retired(qid):
            continue
        seen.add(qid)
        st = QE.status(qid)
        states.append(st)
        rows.append(quest_row(st))
    if not rows:
        return
    # 这些行已经显式下发给客户端，也必须成为后续差异检测的基线。
    # 否则新解锁任务第一次变化时会被 changed_rows() 当作「从未见过」而跳过。
    QE.note_states(states)
    pushed.update(seen)
    if len(rows) == 1:
        ctx["quest_pushes"].append(
            (20009, builders.push_set_quest(rows[0]),
             "Push_SetQuestData(%d)" % full[0]))
    else:
        ctx["quest_pushes"].append(
            (20140, builders.push_set_quest_list(rows),
             "Push_SetQuestListData(%d条)" % len(rows)))


def h_take(ctx):
    cs = _top(ctx.get("cs"))
    qid = _int(cs, 0, 0)
    act = _int(cs, 1, 0)
    import union_quests
    if union_quests.is_guild(qid):
        return union_quests.take(ctx)
    if not questcfg.quest(qid):
        return (builders.quest_take_sc(qid, [], act),
                "Quest_TakeReward_SC(未知任务 %d)" % qid)
    ok, why, rw = QE.claim(qid)
    if not ok:
        return (builders.quest_take_sc(qid, [], act),
                "Quest_TakeReward_SC(q%d 拒绝:%s)" % (qid, why))
    _plan_rewards(ctx, rw)
    _plan_quest_rows(ctx, [qid])
    if os.environ.get("WOR_QUEST_PERIOD", "1") != "0":
        _plan_period(ctx, qid)
    return (builders.quest_take_sc(qid, _reward_cmds(rw), act),
            "Quest_TakeReward_SC(q%d +%d项)" % (qid, len(rw)))


def h_take_all(ctx, _guild_guarded=False):
    cs = _top(ctx.get("cs"))
    want = _ints(cs, 0)
    act = _int(cs, 1, 0)
    import union_quests
    if not want:
        want = [r["qid"] for r in build_rows("all")
                if r["state"] == QE.ST_DONE and not union_quests.is_guild(r['qid'])]
    if not _guild_guarded and any(union_quests.is_guild(qid) for qid in want):
        import union_service
        return union_service.guarded(10513, lambda c: h_take_all(c, True))(ctx)
    ids, rw, guild_rw = [], [], []
    for qid in want:
        if union_quests.is_guild(qid):
            if qid in union_quests.active_ids() and union_quests.status(qid)['state'] == 2:
                guild_rw.extend(union_quests.claim(ctx, qid))
                ids.append(int(qid))
            continue
        ok, _why, r = QE.claim(qid)
        if ok:
            ids.append(int(qid))
            rw.extend(r)
    _plan_rewards(ctx, rw)
    normal_ids = [qid for qid in ids if not union_quests.is_guild(qid)]
    _plan_quest_rows(ctx, normal_ids)
    if normal_ids and os.environ.get("WOR_QUEST_PERIOD", "1") != "0":
        _plan_period(ctx, normal_ids[0])
    rw.extend(guild_rw)
    return (proto2.enc_wrap(10514, {
        "vQuestIdList": [int(x) for x in ids],
        "vReward": _reward_cmds(rw)}),
        "Quest_TakeAllReward_SC(%d条 +%d项)" % (len(ids), len(rw)))


def h_period_take(ctx):
    """10525 TakePeriodQuestReward —— 领**升华档位**奖励。

    ★ 走的是 `CData_DayWeekMonthCount.m_QuestReward`，**不是**任务奖励
      （见 questcfg.period_tiers 的注释：两条独立的奖励流）。
    ★ 已经在 `questengine.promote_drawn` 里记「领到第几档」，重复点不会双发。
    """
    cs = _top(ctx.get("cs"))
    qtype = _int(cs, 0, 0)
    lv = _int(cs, 1, 0)
    tiers = questcfg.period_tiers(qtype)
    cur = _promote_complete_num(qtype)
    drawn = QE.promote_drawn(qtype)

    # 档位必须顺序领取，不能一次跳过中间等级。
    pick = next((t for t in tiers
                 if int(t["level"]) == drawn + 1
                 and t["need"] and cur >= t["need"]), None)
    if pick is None:
        return (proto2.enc_wrap(10526, {"iQuestType": qtype,
                                        "iCanDrawRewardSublimLevel": lv}),
                "TakePeriodQuestReward_SC(type=%d 无可领档（完成%d/已领%d）)"
                % (qtype, cur, drawn))
    QE.grant(pick["reward"])
    QE.set_promote_drawn(qtype, pick["level"])
    _plan_rewards(ctx, pick["reward"])
    _plan_period(ctx, _first_of_type(qtype))
    return (proto2.enc_wrap(10526, {"iQuestType": qtype,
                                    "iCanDrawRewardSublimLevel": pick["level"]}),
            "TakePeriodQuestReward_SC(type=%d 升到%d档 +%d项)"
            % (qtype, pick["level"], len(pick["reward"])))


def _first_of_type(qtype):
    ids = questcfg.all_of_type(qtype)
    return ids[0] if ids else 0


def _plan_period(ctx, qid):
    """周期进度条变了就推 20225（单条结构）。"""
    q = questcfg.quest(qid)
    if not q:
        return
    qtype = int(q["m_QuestType"])
    if int(qid) not in questcfg.period_quest_ids(qtype):
        # A top quest's progress changes on every ordinary task claim, even
        # while its state remains Doing.  changed_rows() only detects state
        # transitions, so push the active row explicitly.
        _plan_quest_rows(ctx, active_top_quests(qtype))
    for info in period_info():
        if int(info["iQuestType"]) == qtype:
            ctx.setdefault("quest_pushes", []).append(
                (20225, proto2.enc_wrap(20225, {"stPeriodQuestInfo": info}),
                 "Push_PeriodQuestInfo(type=%d)" % info["iQuestType"]))
            return


# ---------------------------------------------------------------- 其余 8 个 op
def h_client_report(ctx):
    """10507 Quest_ClientReport_CS —— 客户端把自己的进度报上来。

    【为什么要接】字段是 `iCondType / iCondId / iStep / vParamEx`，
    这正是一套「客户端自己数出来的条件进度」。私服的计数条件在**服务端**数
    （见 questengine 的周期桶），所以这里不拿客户端的值覆盖服务端统计 ——
    那等于让客户端随便改进度。只做两件安全的事：
      · 忽略（默认）
      · `WOR_QUEST_TRUST_CLIENT=1` 时，才把 iStep 当成一次打点累加（用于客户端确有
        权威计数、而服务端看不到的玩法）
    """
    if os.environ.get("WOR_QUEST_TRUST_CLIENT") == "1":
        cs = _top(ctx.get("cs"))
        cond_type = _int(cs, 0, 0)
        step = _int(cs, 2, 0)
        if cond_type:
            QE.track("manual", max(1, step))
    return (proto2.enc_wrap(10508, {}), "Quest_ClientReport_SC")


def h_special(ctx):
    """10505 CompleteSpecialQuest —— 特殊任务（无条件的「点一下就完成」类）。"""
    cs = _top(ctx.get("cs"))
    qid = _int(cs, 0, 0)
    q = questcfg.quest(qid)
    if not q:
        return (proto2.enc_wrap(10506, {"iQuestId": qid}),
                "CompleteSpecialQuest_SC(未知 %d)" % qid)
    # 没有条件的任务 = 特殊任务，直接把进度条件视为达标的靠 QE 判定
    ok, why, rw = QE.claim(qid)
    if ok:
        _plan_rewards(ctx, rw)
        _plan_quest_rows(ctx, [qid])
    return (proto2.enc_wrap(10506, {"iQuestId": qid}),
            "CompleteSpecialQuest_SC(q%d %s)" % (qid, "ok" if ok else why))


def h_rookie_week(ctx):
    """Refresh newcomer task rows without modifying unrelated claims."""
    import newbie_activity
    return newbie_activity.h_refresh(ctx)


def h_achv_global(ctx):
    """10515 Achievement_GlobalFinish —— 全服成就完成度统计，私服没有全服数据。"""
    return (proto2.enc_wrap(10516, {}), "Achievement_GlobalFinish_SC(空)")


def h_hero_branch(ctx):
    """10517 Quest_HeroBranchReward —— 英雄分支任务奖励（CData_HeroBranchRreward 6 行）。

    配置在 `questcfg.json` 的 HeroBranchRreward（m_Id/m_QuestGroup/m_TaskDay/m_Reward）。
    服务端没有「英雄分支任务进度」这条链，所以如实回空奖励，不伪造。
    """
    cs = _top(ctx.get("cs"))
    idx = _int(cs, 0, 0)
    return (proto2.enc_wrap(10518, {}),
            "Quest_HeroBranchReward_SC(idx=%d 私服无分支任务链 %s)"
            % (idx, ",".join(str(t["m_TaskDay"]) for t in _hb_rows())))


def _hb_rows():
    t = (questcfg._doc["tables"].get("HeroBranchRreward") or {})
    return [dict(zip(t.get("hdr") or [], r)) for r in (t.get("rows") or [])]


def h_dispatch_hero(ctx):
    """10519 Quest_DispatchHero —— 派遣任务（公会/营地派遣）。私服无派遣系统。"""
    return (proto2.enc_wrap(10520, {}), "Quest_DispatchHero_SC(私服无派遣)")


def h_submit_item(ctx):
    """10521 Quest_SubmitItem —— 交物品完成任务。

    这类任务的条件（`12900/数量/[道具id]` 等）是「使用 N 次道具」，
    引擎按 `use_item` 事件计数。这里把提交的物品当成一次「使用」打点，
    然后按普通任务领奖路径走 —— 奖励只发一次（QE.claim 把关）。
    """
    cs = _top(ctx.get("cs"))
    qid = _int(cs, 0, 0)
    pairs = _ints(cs, 1)
    for i in range(0, len(pairs) - 1, 2):
        QE.track("use_item", pairs[i + 1], item_id=pairs[i])
    if questcfg.quest(qid):
        ok, why, rw = QE.claim(qid)
        if ok:
            _plan_rewards(ctx, rw)
            _plan_quest_rows(ctx, [qid])
        return (proto2.enc_wrap(10522, {}),
                "Quest_SubmitItem_SC(q%d %s)" % (qid, "ok" if ok else why))
    return (proto2.enc_wrap(10522, {}), "Quest_SubmitItem_SC(无任务 %d)" % qid)


def h_fortune(ctx):
    """10523 Quest_TakeFortuneReward —— 财宝/命运抽奖奖励（vFortuneGroupList 那一套）。

    10502 的 `vFortuneGroupList(tag1)` / `iCurFortuneRewardedIndex(tag5)` /
    `vAdvanceDestinyRewardedIds(tag6)` 是同一套数据的三个投影。**配置侧真值没导出**
    （CData 里没有对应的财宝组表），所以服务端**不下发也不发放** ——
    如实回空，而不是编一组假档位。
    """
    return (proto2.enc_wrap(10524, {}),
            "Quest_TakeFortuneReward_SC(无财宝组配置，如实回空)")


# ---------------------------------------------------------------- 推送
def pushes(op, ctx):
    """op 处理完之后要主动推的 [(op, body, label)]，由 handlers.post_push 调。

    ★ 这里是「服务端算出来了 → 客户端看得到」的唯一出口。
      实机验收抓到过一个真缺口：打通 3 关后服务端桶里 `stage_clear|*=3`（打点发生了），
      但客户端任务状态**一条都没变** —— 因为只有领奖路径会塞推送，
      「打点把任务推到达标」这件事没人推。
      现在 [阶段479 补] 会在**每个业务回合结束时**问引擎「哪些任务状态真的变了」，
      只推那些（候选集靠反向索引，通常几十条）。
    """
    # ★ 必须 pop 而不是 get：ctx 是**整条连接复用**的同一个 dict
    #   （`dualsrv_spawn.handler_ctx()` 只在为 None 时新建一次）。
    #   用 get 的话，历史推送会一直挂在这个键上，`post_push` 每个业务回合
    #   都把**全部历史**重发一遍 —— 实测一次点「领取周期奖励」后累积到
    #   12 万条 20225 / 8.9 万条 20005，客户端顶栏数字疯狂跳动、连接被撑爆。
    #   推送是「本回合发生了什么」，消费完必须清账。
    out = list(ctx.pop("quest_pushes", None) or [])
    # ctx 复用于整条连接，但“本回合已经显式推过哪些任务”只能活一个回合。
    # 旧代码用 get() 永不清账：某任务只要在领取前置任务时被推过一次，之后
    # 通关/升级触发的所有更新都会被永久过滤。61470（通关 2-10）正是此路径。
    already = set(ctx.pop("quest_pushed_ids", None) or ())
    try:
        changed = QE.changed_rows()
    except Exception:  # noqa: BLE001
        changed = []
    if changed:
        import union_quests
        import pirate_activity
        fresh = [r for r in changed if int(r["qid"]) not in already
                 and not union_quests.is_guild(r['qid']) and not questcfg.retired(r['qid'])
                 and r['qid'] not in pirate_activity.QUESTS]
        if fresh:
            for offset in range(0, len(fresh), 120):
                part = fresh[offset:offset + 120]
                rows = [quest_row(r) for r in part]
                if len(rows) == 1:
                    out.append((20009, builders.push_set_quest(rows[0]),
                                "Push_SetQuestData(%d 打点触发)" % part[0]["qid"]))
                else:
                    out.append((20140, builders.push_set_quest_list(rows),
                                "Push_SetQuestListData(%d条 打点触发)" % len(rows)))
    if out and os.environ.get("WOR_QUEST_PERIOD", "1") != "0":
        # 周期进度条只在**完成数真的变了**时推 —— 否则每个业务回合都推两条，
        # 纯噪音（实机日志里能明显看到刷屏）。
        try:
            for info in period_info():
                t = int(info["iQuestType"])
                sig = (int(info["iSublimLevel"]),
                       int(info["iCurSublimCompleteNum"]),
                       int(info["iRewardStatus"]),
                       int(info["iCanDrawRewardSublimLevel"]))
                if _PERIOD_SENT.get(t) == sig:
                    continue
                _PERIOD_SENT[t] = sig
                out.append((20225,
                            proto2.enc_wrap(20225,
                                            {"stPeriodQuestInfo": info}),
                            "Push_PeriodQuestInfo(type=%d 档=%d 进度=%d 状态=%d 可领=%d)"
                            % (t, sig[0], sig[1], sig[2], sig[3])))
        except Exception:  # noqa: BLE001
            pass
    return out


_PERIOD_SENT = {}


# ---------------------------------------------------------------- 自检
def _selftest():
    import tempfile
    import state as _state
    tmp = tempfile.mkdtemp(prefix="wor_qh_")
    _state.SAVE_PATH = os.path.join(tmp, "save.json")
    gamedata._D = None
    gamedata.load()
    gamedata.seed_heroes()
    gamedata.seed_gear()
    QE.on_login()
    fails = []

    def parse_ok(op, body, label):
        fs, used = parse_struct(body)
        if used != len(body):
            fails.append("%s 长度不符" % label)
        return fs

    print("① 10501 任务列表")
    body, tag = h_list({})
    parse_ok(10501, body, "10502")
    rows = build_rows("all")
    served_ids = {r["qid"] for r in rows}
    for qtype in ACHIEVEMENT_TYPES:
        expected = {qid for qid in questcfg.all_of_type(qtype)
                    if QE.visible(qid)}
        if not expected.issubset(served_ids):
            fails.append("成就 type=%d 未完整下发" % qtype)
    print("   %s  字节=%d" % (tag, len(body)))
    if len(rows) < 500:
        fails.append("任务行数异常 %d" % len(rows))
    if len(body) < 1000:
        fails.append("10502 载荷过小 %d" % len(body))
    # ★ 硬契约：每条上报的 iId 必须在 CData_Quest 里有配置行 ——
    #   客户端 `GetQuestConfig(v.iId)` 拿到 nil 后会**中断整个列表处理**（不是跳过一条）。
    miss = [r["qid"] for r in rows if not questcfg.quest(r["qid"])]
    print("   iId 全部存在于 Quest 表：%s（缺失 %d 条）" % (not miss, len(miss)))
    if miss:
        fails.append("下发了配置里不存在的任务 id %s" % miss[:5])
    # 顺带核对：编出来的 iState 只能是 {-1,1,2,3}（客户端枚举已定案）
    bad_st = sorted({_state_of(r) for r in rows} - {-1, 1, 2, 3})
    print("   iState 取值集合：%s" % sorted({_state_of(r) for r in rows}))
    if bad_st:
        fails.append("iState 出现未定案取值 %s" % bad_st)
    if questcfg.destiny_milestone(1001) not in _dependents(61098):
        fails.append("领取英雄之路普通任务后没有安排章节进度推送")
    next_group = set(questcfg.quests_in_group(6, 1002))
    if not next_group.issubset(set(_dependents(questcfg.destiny_milestone(1001)))):
        fails.append("领取英雄之路里程碑后没有安排下一章解锁推送")

    # ctx 会跨整条连接复用；显式推送的去重集合必须在本回合被消费。
    # 否则同一任务以后由通关/升级打点触发时会被永久过滤。
    round_ctx = {}
    _plan_quest_rows(round_ctx, [61470])
    pushes(10503, round_ctx)
    if "quest_pushed_ids" in round_ctx:
        fails.append("quest_pushed_ids 跨回合残留，会永久过滤后续任务更新")

    print()
    print("② 周期升华档位（CData_DayWeekMonthCount 真表）")
    pi = period_info()
    for x in pi:
        tiers = questcfg.period_tiers(x["iQuestType"])
        print("   type=%d 档位=%s 已达=%d 可领档=%d 完成数=%d 已领=%d"
              % (x["iQuestType"],
                 [(t["level"], t["need"], t["reward_text"]) for t in tiers],
                 x["iSublimLevel"], x["iCanDrawRewardSublimLevel"],
                 x["iCurSublimCompleteNum"], x["iRewardStatus"]))
    if not pi:
        fails.append("周期信息为空")
    if not all(questcfg.period_tiers(x["iQuestType"]) for x in pi):
        fails.append("有页签拿不到升华档位")
    # 交叉验证：档位表 `m_QuestWhichCount` 列出来的任务 id，必须是**该页签下真实存在**的任务。
    # 这条断言把两张独立导出的表钉在一起（DayWeekMonthCount 是离线 muf 解出来的，
    # Quest 是运行时 Lua 导出的）—— 对不上就说明有一边读错了。
    bad = []
    for x in pi:
        t = x["iQuestType"]
        ids = set(questcfg.all_of_type(t))
        for tier in questcfg.period_tiers(t):
            for qid in tier["which"]:
                if qid not in ids:
                    bad.append((t, tier["level"], qid))
    print("   档位表 which 与 Quest 表交叉核对：不一致 %d 处 %s" % (len(bad), bad[:5]))
    if bad:
        fails.append("档位表 which 引用了不属于该页签的任务 %s" % (bad[:5],))

    print()
    print("③ 10503 领奖（找一条真能领的）")
    pick = None
    for r in build_rows("all"):
        if r["state"] == QE.ST_DONE:
            pick = r["qid"]
            break
    if pick is None:
        # 没有可领的：先把一条每日任务推到达标
        for qid in questcfg.all_of_type(1):
            cs = questcfg.conds(qid)
            if cs and cs[0]["kind"] == "c":
                for _ in range(int(cs[0]["target"])):
                    QE.track(cs[0]["key"], 1)
                if QE.status(qid)["state"] == QE.ST_DONE:
                    pick = qid
                    break
    print("   选中 q%s" % pick)
    ctx = {"cs": proto2.enc_wrap(10503, {"iQuestId": pick})}
    body, tag = h_take(ctx)
    parse_ok(10504, body, "10504")
    pushes_list = pushes(10503, ctx)
    print("   %s" % tag)
    for o, b, lab in pushes_list:
        print("       推送 %-34s %4dB" % (lab, len(b)))
    if not any(o == 20009 for o, _b, _l in pushes_list):
        fails.append("领奖没有推 20009")
    if not pushes_list:
        fails.append("领奖没有推送")

    print()
    print("④ 10503 重复领（必须拒绝）")
    ctx2 = {"cs": proto2.enc_wrap(10503, {"iQuestId": pick})}
    body, tag = h_take(ctx2)
    print("   %s" % tag)
    if "拒绝" not in tag:
        fails.append("重复领奖未被拒绝")

    print()
    print("⑤ 10513 一键领取")
    for qid in questcfg.all_of_type(1):
        cs = questcfg.conds(qid)
        if cs and cs[0]["kind"] == "c" and cs[0]["target"] <= 300:
            for _ in range(int(cs[0]["target"])):
                QE.track(cs[0]["key"], 1)
    ctx3 = {"cs": proto2.enc_wrap(10513, {})}
    body, tag = h_take_all(ctx3)
    parse_ok(10514, body, "10514")
    print("   %s" % tag)
    if tag.split("(")[1].startswith("0条"):
        fails.append("一键领取一条都没领到")

    print()
    print("⑥ 10525 周期档位领取")
    ctx4 = {}
    body, tag = h_period_take({"cs": proto2.enc_wrap(
        10525, {"iQuestType": 1, "iCanDrawRewardSublimLevel": 1})})
    parse_ok(10526, body, "10526")
    print("   %s" % tag)

    print()
    print("⑦ 其余 6 个 op 都能构造合法 SC")
    for fn, cs, op in ((h_special, {"iQuestId": pick}, 10506),
                       (h_rookie_week, {}, 10510),
                       (h_achv_global, {}, 10516),
                       (h_hero_branch, {"iId": 1}, 10518),
                       (h_dispatch_hero, {}, 10520),
                       (h_submit_item, {"iQuestId": pick}, 10522),
                       (h_fortune, {}, 10524),
                       (h_client_report, {"iCondType": 1, "iCondId": 1,
                                          "iStep": 1}, 10508)):
        body, tag = fn({"cs": proto2.enc_wrap(0, cs)} if cs else {})
        parse_ok(op, body, str(op))
        print("   [OK] %-52s %3dB" % (tag, len(body)))

    print()
    if fails:
        print("自检失败 %d 项：%s" % (len(fails), fails))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(_selftest())
