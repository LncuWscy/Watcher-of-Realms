# -*- coding: utf-8 -*-
"""阶段500 · **战术塔（StrategyTower）** 协议层 + 引擎。

=================================================================
【客户原话】「挑战要塞里面的」—— 九个入口之一 `OnStrategyTowerClicked`。
【客户端真值】`UI/CampsiteChallenge/Form_CampsiteChallenge` 里有这个按钮；
  数据层是 `GameData/StageData/StageDataEx_Strategy.lua`（模块 202，
  `_dump2.py 202` 可复现），协议定义在模块 2284（`sdplua/ProtoGameStrategyTower`）。

=================================================================
【为什么以前打开是空的 —— 三个断点】
  ① `30301 Cmd_StrategyTower_GetInit_CS` 没有 handler ⇒ 客户端只收到
     `70 80`（空对象）。`HandlerMessage_StrategyTower_GetInit` 拿到的 msg
     没有 `uiSeason`，直接走「赛季不一致」分支（见下面 ②），
     一条层数据都不填 ⇒ 面板整块空白。
  ② `uiSeason` 必须等于客户端的 **`m_CurScheduleID`**，否则整包被忽略：
        proto#11 L243： if R1 and R1.uiSeason == self.m_CurScheduleID then
                          ... 填 mStageInfo / vFullStarStageIdx ...
                       elseif R1 and R1.uiSeason ~= self.m_CurScheduleID then
                          log.error("serverStrategySeason:.. clientStrategySeason:..")
                       end
     `m_CurScheduleID` 来自 proto#13 `GetNextStrategy()`：遍历
     `StrategyTowerSchedule` 全表，取 **m_SubServerRangeID 覆盖本服 zoneId**、
     且 `m_StartTime <= 服务器时间 < m_EndTime` 的那一行的 **m_ScheduleID**。
     ⇒ 所以服务端下发的 `uiSeason` 是 **m_ScheduleID**（不是行号、不是月份）。
       实测（zone 60059 / 2026-10-22）：命中 m_ScheduleID=**2020**（group 6）。
  ③ `30305 DrawReward` / `30307 FastPass` 没有 handler ⇒ 空 SC，
     领了等于没领；推送 `20248` 从没发过 ⇒ 打完一层界面不刷新。

=================================================================
【客户端怎么读 —— 反汇编得到的确切契约（不是猜的）】
  `30302 Cmd_StrategyTower_GetInit_SC`（proto_all 实测 4 字段）：
      uiSeason(tag0)              -> m_CurScheduleID 比对，见 ②
      mStageInfo(tag1, SdpMap<8, CmdStrategyTowerStageInfo>)
      uiLastSeasonMaxLayer(tag2)  -> m_uiLastSeasonMaxLayer
      vFullStarStageIdx(tag3, SdpVector<8>)

  `CmdStrategyTowerStageInfo`（proto2.struct_fields 实测）：
      bFirstPass(tag0) / uiStarLevel(tag1) / uiStarRewardDrawnIdx(tag2)
      ★ 客户端 proto#12 `_RefreshStrategyStageData` 是**直赋**：
            R3.m_bPass          = stStageInfo.bFirstPass
            R3.m_iStar          = stStageInfo.uiStarLevel
            R3.m_iStarRewardIdx = stStageInfo.uiStarRewardDrawnIdx
        所以这三个字段**缺一个就变 nil**，而 proto#27 `CheckStrategyStageHasRewardByData`
        里 `if m_iStarRewardIdx < StarId` 在 Lua 5.3 会因 nil 抛错（`0<nil`）。
        这就是阶段489 的同款坑 ⇒ 本模块对三个字段**一律 `proto2.force0(0)`**。

  `mStageInfo` 的**键是 m_Index**：客户端 `InitStrategyStage`（proto#15）把
  `CData_StrategyTowerStage:GetValue_ByStageGroupID(groupId)` 的每一行
  `table.insert` 成数组并 `table.sort(by m_Index)`，`GetStrategyStageDataByIndex`
  再用 `m_CurStrategyStageDatas[tonumber(idx)]` 取值。
  ⇒ 数组下标 == m_Index，而配置里每个 group 的 m_Index 恰好是 1..N 连续
    （已逐个核验：30/36/36/42/42/48/48/48，无跳号）。
    **这条是配置表能当协议用的前提**，跳号就会错层。

  "满星 / 可战"两套判据（proto#42 `CheckStrategyStageShown`）：
      m_StageType == Boss(3) 或 Branch(4)  -> 查 **m_vFullStarStageIdx 里有没有本 idx**
      m_StageType <= Hard(2)               -> **m_RealLayerNum <= m_uiLastSeasonMaxLayer**
  ⇒ `uiLastSeasonMaxLayer` 是「本季已通过的最高**层号**」（用 m_RealLayerNum 表达），
    不是"上赛季"的遗留值 —— `InitStrategy`（proto#4）在赛季切换时把它清 0。

  `StrategyStageType` 常量（模块 51 的真值表）：
      Normal=1 / Hard=2 / Boss=3 / Branch=4
  `StrategyStaticParams`：STAR_REWARD_COUNT=3 / DIFFICULTY_MAX_NUM=4 / MAX_STAR_COUNT=4
  ⇒ `m_StarReward` 是 `"itemId,num,starId"` **三段式**、最多 3 档；
    一段的 `starId <= 当前星级` 且 `已领到的 starId < 该 starId` 时可领（proto#27）。

  星级上限不走配置常量，而是**从 Difficulty 表累加**：
      proto#21 `GetStrategyStageMaxStar`：
          for each id in split(m_DifficultyID, ';') do
              cfg = CData_Difficulty[id]; if not cfg:GetError() then sum = sum + cfg.m_Score
      ⇒ maxStar = Σ Difficulty[id].m_Score（m_DifficultyID 是分号串）。

=================================================================
【服务端数据模型（存档见 union_state.tower()["strategy"]）】
    season            当前赛季 = m_ScheduleID（下发成 uiSeason）
    stageInfo         {"<m_Index>": {"bFirstPass":1, "uiStarLevel":n,
                                     "uiStarRewardDrawnIdx":n}}
    lastSeasonMaxLayer 本季已通过的最高层号（m_RealLayerNum 口径）
    fullStarIdx       [已满星的 m_Index]
    rewardTaken       {"<m_Index>": [已领 starId]}（与 uiStarRewardDrawnIdx 双写，
                      后者才是下发给客户端的真值；表只为兼容旧档）
    fastPass          {"<stageId>": 扫荡时间戳}
  ★ 键一律 `str(id)`（union_state 模块头「JSON 键类型」）。

=================================================================
【诚实标注 —— 以下三项是推断，不是 A 级证据】
  1. `30307 FastPass` 的业务口径。客户端只有 `SendStrategyFastPass(stageID)`
     （proto#43，CS 里 `uiStageId = stageID`）和 `GetStrategyCanFastPass`，
     **没有**服务端实现可对照。本模块取「扫荡到该关为止所有已通关层的
     m_PassStageReward」，理由：`m_PassStageReward` 在配置里非空的行恰好是
     type 1（Normal）那 220 行，而 type 3/4（Boss/Branch）只有 `m_StarReward`，
     两套奖励互斥，说明「通关奖」和「星级奖」是两条独立链路。
  2. `30304 GetRank_SC.uiMaxStarNum` 的语义。客户端只是把它存进模块级
     `m_MaxStarNum`（proto#36），没有参与任何判据。本实现发给"自己所有层
     星级之和"，同服单人时与排行榜自洽。
  3. `mStageInfo` 是否必须非空。客户端 `pairs(msg.mStageInfo)`（proto#11）
     对 nil 会抛错，所以本模块**永远至少发 1 条**（当前 group 全量层）。
     但 `vFullStarStageIdx` 为空时字段整段省略（proto#42 显式判 nil，安全）——
     `proto2._enc_fields` 对空 vec 没有强制写入口，要发"空数组"只能自己拼字节，
     不值得为此绕开 enc_wrap。

=================================================================
【开关】无需开关：全部字段都是 proto_all 里的 A 级真值，无推断字段上线。

自检：python strategy_tower.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import builders
import gamedata
import proto2
import union_cfg
import union_state as us
from sdp import T_MAP, T_POS, T_SBEG, T_VEC, parse_struct

sys.stdout.reconfigure(encoding="utf-8")

# ---------------------------------------------------------------- op 表
# CS -> SC 全部 +1（与模块 2284 的 CmdId_* 常量逐条核对过）
OP_INIT_CS, OP_INIT_SC = 30301, 30302
OP_RANK_CS, OP_RANK_SC = 30303, 30304
OP_DRAW_CS, OP_DRAW_SC = 30305, 30306
OP_FAST_CS, OP_FAST_SC = 30307, 30308
PUSH_UPDATE = 20248              # Cmd_Push_StrategyTowerUpdate

# 客户端常量（模块 51 `StrategyStageType` / `StrategyStaticParams`）
ST_NORMAL, ST_HARD, ST_BOSS, ST_BRANCH = 1, 2, 3, 4
STAR_REWARD_COUNT = 3            # m_StarReward 最多 3 档
MAX_STAR_COUNT = 4               # 单层星级上限的兜底值（真值走 Difficulty 累加）

# m_StarReward 串缺 starId 时的哨兵（proto#27：`m_StarReward[i].StarId or -1`）
STAR_ID_MISSING = -1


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
        if f.tag == tag:
            try:
                return int(f.value)
            except (TypeError, ValueError, AttributeError):
                return default
    return default


# ---------------------------------------------------------------- 配置层
def stage_rows():
    """`StrategyTowerStage` 330 行 -> 按 (m_StageGroupID, m_Index) 排序的 list。

    列名是真名（muf_export 的 hdr 来自 `CData_StrategyTowerStage_Element` 字段声明）：
        m_StageGroupID / m_Index / m_ProIndex / m_RealLayerNum / m_StageID /
        m_StageType / m_DifficultyID / m_PassStageReward / m_StarReward / m_ISBigReward
    `m_mStageName` 整列不落盘（m_m 开头 = 本地化文本），客户端自己查语言表。
    """
    out = []
    for d in union_cfg.dicts("StrategyTowerStage"):
        try:
            out.append({
                "gid": int(d.get("m_StageGroupID") or 0),
                "idx": int(d.get("m_Index") or 0),
                "proIdx": int(d.get("m_ProIndex") or 0),
                "layer": int(d.get("m_RealLayerNum") or 0),
                "stageId": int(d.get("m_StageID") or 0),
                "type": int(d.get("m_StageType") or 0),
                "diffIds": union_cfg.split_ints(d.get("m_DifficultyID")),
                "pass": union_cfg.split_pairs(d.get("m_PassStageReward")),
                "star": union_cfg.split_triples(d.get("m_StarReward")),
                "big": int(d.get("m_ISBigReward") or 0),
            })
        except (TypeError, ValueError):
            continue
    out.sort(key=lambda r: (r["gid"], r["idx"]))
    return out


_CACHE = {}


def _by_group():
    if "groups" not in _CACHE:
        g = {}
        for r in stage_rows():
            g.setdefault(r["gid"], []).append(r)
        _CACHE["groups"] = g
    return _CACHE["groups"]


def _by_stage():
    """`{stageId: {gid: row}}`。

    ★ **48 个 stageId 在 8 个 group 里重复出现**（同一批关卡被 8 季轮换表复用，
      实测 3201001 同时是 group 1..8 的第 1 层）。所以「stageId -> 行」不能是
      一对一映射；必须再按当前赛季 group 过滤，否则会把旧赛季的进度写进新档。
    """
    if "stages" not in _CACHE:
        m = {}
        for r in stage_rows():
            if r["stageId"]:
                m.setdefault(r["stageId"], {})[r["gid"]] = r
        _CACHE["stages"] = m
    return _CACHE["stages"]


def reload_cfg():
    """测试用：丢掉本模块的表缓存（union_cfg 的缓存要另外 `union_cfg.reload()`）。"""
    _CACHE.clear()
    union_cfg.reload()


def max_star_of(row):
    """单层星级上限 = Σ `Difficulty[m_DifficultyID 各项].m_Score`。

    依据 proto#21 `GetStrategyStageMaxStar`（见模块头）。配置里没有
    `m_DifficultyID` 的层（type 1 Normal 那 220 行）返回 0 —— 它们本来
    也没有 `m_StarReward`，不造成"永远满不了星"。
    """
    diff_ids = (row or {}).get("diffIds") or []
    if not diff_ids:
        return 0
    table = union_cfg.by_key("Difficulty", "m_Id")
    total = 0
    for i in diff_ids:
        total += int((table.get(int(i)) or {}).get("m_Score") or 0)
    return total


def _cover_zone(ranges, zone):
    """`m_SubServerRangeID` = `"5001-5012;5027-5035;1-10;30001-38999;…"`。

    客户端 proto#13 用 `string.splitArrToNumber(m_SubServerRangeID, ';', '-', true)`
    再逐段判 `lo <= zoneId <= hi` ⇒ 本函数等价实现。
    """
    for seg in str(ranges or "").split(";"):
        seg = seg.strip()
        if not seg:
            continue
        if "-" in seg:
            lo, _, hi = seg.partition("-")
            lo, hi = lo.strip(), hi.strip()
            if lo.lstrip("-").isdigit() and hi.lstrip("-").isdigit():
                if int(lo) <= int(zone) <= int(hi):
                    return True
        elif seg.lstrip("-").isdigit():
            if int(seg) == int(zone):
                return True
    return False


def _str_time(s):
    """`"2026-10-05 00:00:00"` -> unix 秒（按 UTC，与客户端 GetServerTimesByStrYMDHMS 同源）。"""
    try:
        return int(time.mktime(time.strptime(str(s).strip(), "%Y-%m-%d %H:%M:%S"))
                   - time.timezone)
    except (TypeError, ValueError):
        return 0


def current_schedule(now=None, zone=None):
    """当前赛季行：zone 命中 + `m_StartTime <= now < m_EndTime`。

    返回 `{"id": m_ScheduleID, "gid": m_StageGroupID, "start":…, "end":…,
          "restrict": m_FormationRestrictions}`；没有命中的行返回 None。
    `StrategyTowerSchedule` 69 行，只有 23 行覆盖 zone 60059。
    """
    now = us.now() if now is None else int(now)
    zone = us.my_zone() if zone is None else int(zone)
    best = None
    for d in union_cfg.dicts("StrategyTowerSchedule"):
        if not _cover_zone(d.get("m_SubServerRangeID"), zone):
            continue
        st, et = _str_time(d.get("m_StartTime")), _str_time(d.get("m_EndTime"))
        if not st or not et or not (st <= now < et):
            continue
        sid = int(d.get("m_ScheduleID") or 0)
        if not sid:
            continue
        # 取最晚开始的那一条（同服同刻理论上只有一条；配表若重叠以最新为准）
        if best is None or st >= best["start"]:
            best = {"id": sid, "gid": int(d.get("m_StageGroupID") or 0),
                    "start": st, "end": et,
                    "restrict": int(d.get("m_FormationRestrictions") or 0)}
    return best


# ---------------------------------------------------------------- 状态引擎
def st():
    """`union_state.tower()["strategy"]` 的活引用（键已由 union_state 建好）。"""
    return us.tower()["strategy"]


def _row(rec, k, default=0):
    try:
        return int((rec or {}).get(k, default) or 0)
    except (TypeError, ValueError):
        return default


def ensure_season(sched=None, now=None):
    """把存档的 `season` 对齐到当前赛季；换季时保留"上季最高层"并清进度。

    幂等：同一赛季反复调用不写任何东西（`us.mark()` 也不调）。

    ★ 为什么不每次登录都清进度：`m_uiLastSeasonMaxLayer` 是**本赛季**进度
      （见模块头），清了就等于玩家每一关都要从头打 —— 这是最容易
      被玩家发现的假 bug。只在 `m_ScheduleID` 变了才清。
    """
    s = st()
    cur = sched if sched is not None else current_schedule(now)
    if not cur:
        # 没有命中的赛季：**不动存档**（活动空窗期玩家进度必须留着）
        return s
    old = _row(s, "season")
    if old == cur["id"]:
        return s
    if old:
        # 换季：把上一季已通过的层号留一份（客户端 no 字段读取，纯人看/调试用）
        s["prevMaxLayer"] = _row(s, "lastSeasonMaxLayer")
        print("[strategy_tower] 换季 %s -> %s（上季最高层 %s）"
              % (old, cur["id"], s.get("prevMaxLayer")))
    s["season"] = cur["id"]
    s["stageGroupID"] = cur["gid"]
    s["stageInfo"] = {}
    s["fullStarIdx"] = []
    s["rewardTaken"] = {}
    s["lastSeasonMaxLayer"] = 0
    us.mark()
    return s


def season_info(sched=None, now=None):
    """`(seasonId, gid, rows)` —— 下发给客户端时用的一套真值。"""
    s = ensure_season(sched, now)
    cur = sched if sched is not None else current_schedule(now)
    gid = (cur or {}).get("gid") or _row(s, "stageGroupID") or 0
    if not gid:
        # 赛季表读不到（配表缺失/空窗）：退到第一个有层的 group，别让面板彻底空
        groups = _by_group()
        gid = sorted(groups)[0] if groups else 0
    rows = _by_group().get(int(gid)) or []
    return _row(s, "season"), int(gid), rows


def stage_info(idx, create=False):
    """取一层的进度记录（`{"bFirstPass","uiStarLevel","uiStarRewardDrawnIdx"}`）。"""
    s = st()
    info = s.setdefault("stageInfo", {}) if create else (s.get("stageInfo") or {})
    k = us.key(idx)
    if create:
        return info.setdefault(k, {"bFirstPass": 0, "uiStarLevel": 0,
                                   "uiStarRewardDrawnIdx": 0})
    return info.get(k)


def max_layer():
    """本季已通过的最高层号（下发成 `uiLastSeasonMaxLayer`）。"""
    return _row(st(), "lastSeasonMaxLayer")


def full_star_list():
    """已满星的 m_Index 列表（下发成 `vFullStarStageIdx`），升序去重。"""
    return sorted({int(x) for x in (st().get("fullStarIdx") or [])})


def total_star():
    """自己所有层的星级之和（`30304.uiMaxStarNum`）。"""
    return sum(_row(v, "uiStarLevel") for v in (st().get("stageInfo") or {}).values())


def _mark_full_star(idx, on=True):
    s = st()
    lst = [int(x) for x in (s.get("fullStarIdx") or [])]
    if on and int(idx) not in lst:
        lst.append(int(idx))
    elif not on:
        lst = [x for x in lst if x != int(idx)]
    s["fullStarIdx"] = sorted(lst)


def on_stage_finish(stage_id, star=None, ctx=None):
    """战术塔关卡通关的**唯一入口**（给 `handlers.h_stage_finish` 回调）。

    返回被推进的那一层的 dict（含 idx/star/maxStar/full），
    `stage_id` 不在本季配置里返回 None（**不报错** —— 主线关卡也会走到这里）。

    `star` 不给就按满星记：本地服没有战斗裁决（策划文档 §2.3），
    按"已通关即满星"处理，玩家才能拿到 `m_StarReward` 那三档。

    ★ 48 个 stageId 在 8 个 group 里重复（见 `_by_stage`），所以这里**必须**
      先取当前赛季的 gid 再查行 —— 拿 group1 的行去写 group6 的档就是错层。
    """
    if not stage_id:
        return None
    season, gid, _rows = season_info()
    row = (_by_stage().get(int(stage_id)) or {}).get(int(gid))
    if not row:
        return None
    max_star = max_star_of(row)
    got = max_star if star is None else max(0, min(int(star), max_star or MAX_STAR_COUNT))
    info = stage_info(row["idx"], create=True)
    was_passed = _passed(row, info)
    info["bFirstPass"] = 1
    info["uiStarLevel"] = max(_row(info, "uiStarLevel"), got)
    s = st()
    # Normal/Hard 层推进"已通过的最高层号"（Boss/Branch 的 m_RealLayerNum 是小层号，不参与）
    if row["type"] in (ST_NORMAL, ST_HARD) and row["layer"] > _row(s, "lastSeasonMaxLayer"):
        s["lastSeasonMaxLayer"] = row["layer"]
    full = bool(max_star) and _row(info, "uiStarLevel") >= max_star
    _mark_full_star(row["idx"], full)
    # Normal/Hard layers carry their one-time clear reward in
    # m_PassStageReward.  Return it to the common stage settlement so it is
    # credited and included in the native 10606 reward vectors.  Replays must
    # still update the best star result, but may not pay the clear reward again.
    pass_rewards = list(row["pass"] or []) if not was_passed else []
    result = {"idx": row["idx"], "stageId": row["stageId"], "star": _row(info, "uiStarLevel"),
              "maxStar": max_star, "full": full, "layer": row["layer"],
              "season": season, "passRewards": pass_rewards,
              "firstPass": not was_passed}
    us.mark()
    return result


def draw_reward(idx):
    """领一层的**星级奖**（`30305`）。

    `m_StarReward` 语义（proto#27 + 模块头）：三段式 `itemId,num,starId`，
    最多 `STAR_REWARD_COUNT`(=3) 档；某档可领 ⟺
        `starId <= 当前星级(uiStarLevel)` 且 `已领到的档位(uiStarRewardDrawnIdx) < starId`
    领完把 `uiStarRewardDrawnIdx` 推进到**本次领到的最大 starId**，
    客户端据此把已领档位置灰。
    """
    s = st()
    _season, gid, rows = season_info()
    row = next((r for r in rows if r["idx"] == int(idx or 0)), None)
    if row is None:
        return {"ok": False, "reason": "第 %s 层不在本赛季配置里" % idx, "idx": int(idx or 0)}
    info = stage_info(row["idx"], create=True)
    star = _row(info, "uiStarLevel")
    drawn = _row(info, "uiStarRewardDrawnIdx")
    tiers = (row["star"] or [])[:STAR_REWARD_COUNT]
    if not tiers:
        return {"ok": False, "reason": "第 %d 层没有星级奖励配置" % row["idx"],
                "idx": row["idx"], "items": []}
    items, newly, top = [], [], drawn
    for iid, num, star_id in tiers:
        need = star_id if star_id else STAR_ID_MISSING
        if need < 0:
            continue
        if need <= star:
            if drawn < need:
                newly.append(need)
                items.append((int(iid), int(num)))
            top = max(top, need)
    if not items:
        return {"ok": False, "reason": "没有可领档位（星级 %d / 已领到 %d）" % (star, drawn),
                "idx": row["idx"], "items": []}
    for iid, num in items:
        gamedata.add_item(iid, num)
    info["uiStarRewardDrawnIdx"] = top
    s.setdefault("rewardTaken", {})[us.key(row["idx"])] = newly
    us.mark()
    return {"ok": True, "idx": row["idx"], "stageId": row["stageId"],
            "star": star, "drawn": top, "tiers": newly,
            "items": items}


def _passed(row, info):
    """这一层算不算"已通关"：type 3/4 看 bFirstPass，type 1/2 看层号。"""
    if _row(info, "bFirstPass"):
        return True
    if row["type"] in (ST_NORMAL, ST_HARD):
        return row["layer"] <= max_layer()
    return False


def fast_pass(stage_id=None):
    """一键扫荡（`30307`）—— 把**已通关层**的 `m_PassStageReward` 一次发掉。

    `stage_id` 给了就只扫"到这一层为止"的层（客户端 CS 只带 `uiStageId`），
    没给就扫本赛季全部已通关层。同一层只扫一次（记进 `fastPass`），否则
    玩家点两下就是无限刷道具 —— 这是本模块唯一的经济风险点，必须记。

    返回 `{"ok","reason","layers":[被扫的层],"items":[(id,num)]}`。
    """
    s = st()
    _season, gid, rows = season_info()
    if not rows:
        return {"ok": False, "reason": "本赛季没有层配置", "layers": [], "items": []}
    upto = None
    if stage_id:
        hit = next((r for r in rows if r["stageId"] == int(stage_id)), None)
        if hit is None:
            return {"ok": False, "reason": "stageId %s 不在本赛季" % stage_id,
                    "layers": [], "items": []}
        upto = hit["idx"]
    done = s.setdefault("fastPass", {})
    layers, items, skipped = [], [], 0
    for r in rows:
        if upto is not None and r["idx"] > upto:
            continue
        if not _passed(r, stage_info(r["idx"])):
            continue
        if us.key(r["stageId"]) in done:
            skipped += 1
            continue
        if not r["pass"]:
            # 已通关但这一层本来就没有通关奖（Boss/Branch）：记下但不发，避免重复扫
            done[us.key(r["stageId"])] = us.now()
            continue
        for iid, num in r["pass"]:
            items.append((int(iid), int(num)))
        done[us.key(r["stageId"])] = us.now()
        layers.append(r["idx"])
    if not layers:
        return {"ok": False,
                "reason": "没有可扫荡的已通关层（已扫 %d 层）" % skipped,
                "layers": [], "items": []}
    for iid, num in items:
        gamedata.add_item(iid, num)
    us.mark()
    return {"ok": True, "layers": layers, "items": items, "skipped": skipped}


# ---------------------------------------------------------------- SC 构造
def _stage_info_payload(rows):
    """`mStageInfo` 的 map 体：键 = m_Index，值 = 三字段（**全部 force0**）。

    ★ 空 map 会让 `_enc_fields` 整段省略，而客户端 `pairs(msg.mStageInfo)`
      （proto#11）对 nil 直接抛错 ⇒ 至少要有一条。调用方保证 `rows` 非空。
    """
    out = {}
    for r in rows:
        info = stage_info(r["idx"]) or {}
        out[int(r["idx"])] = {
            "bFirstPass": proto2.force0(_row(info, "bFirstPass")),
            "uiStarLevel": proto2.force0(_row(info, "uiStarLevel")),
            "uiStarRewardDrawnIdx": proto2.force0(_row(info, "uiStarRewardDrawnIdx")),
        }
    if not out:
        # 兜底：配表全空时也要有一条，否则客户端 pairs(nil) 崩
        out[1] = {"bFirstPass": proto2.force0(0),
                  "uiStarLevel": proto2.force0(0),
                  "uiStarRewardDrawnIdx": proto2.force0(0)}
    return out


def init_fields():
    """`30302` 的四个字段（给 handler 直接塞 enc_wrap）。"""
    season, _gid, rows = season_info()
    return {
        "uiSeason": int(season),
        "mStageInfo": _stage_info_payload(rows),
        "uiLastSeasonMaxLayer": proto2.force0(max_layer()),
        "vFullStarStageIdx": full_star_list(),
    }


def rank_row():
    """`CmdStrategyTowerRankUnit` 的一行（自己）。字段名 = proto2.struct_fields 真值：
        stRole(0) / uiStarNum(1) / uiFaceId(2) / uiFaceFrameId(3) / uiLevel(4) /
        uiCountry(5) / sName(6) / sUnionBanner(7)
    标量一律 force0：客户端 `SetRankItem` 直接 `tonumber(unit.uiStarNum)` 之类，
    缺字段会变 nil（阶段489 同款坑）。
    """
    return {
        "stRole": {"iZoneId": us.my_zone(), "iUid": us.my_uid()},
        "uiStarNum": proto2.force0(total_star()),
        "uiFaceId": proto2.force0(0),
        "uiFaceFrameId": proto2.force0(0),
        "uiLevel": proto2.force0(us.my_level()),
        "uiCountry": proto2.force0(0),
        "sName": us.my_name(),
    }


def sc_init():
    return proto2.enc_wrap(OP_INIT_SC, init_fields())


def sc_rank():
    return proto2.enc_wrap(OP_RANK_SC, {
        "vRankList": [rank_row()],
        "uiMaxStarNum": proto2.force0(total_star()),
    })


def sc_draw():
    """`30306` 在 proto 里 **fields=0**（空结构），数据全靠推送 20248。"""
    return proto2.enc_wrap(OP_DRAW_SC, {})


def sc_fast():
    """`30308` 同样 **fields=0**。"""
    return proto2.enc_wrap(OP_FAST_SC, {})


def push_update(idx):
    """`20248 Cmd_Push_StrategyTowerUpdate{ uiStrategyIdx(tag0), stStageInfo(tag1) }`。

    客户端 proto#10 收到后走 `_RefreshStrategyStageData(idx, stStageInfo)`，
    也就是**单层**刷新 —— 所以扫荡 N 层要发 N 条。
    """
    info = stage_info(idx) or {}
    return proto2.enc_wrap(PUSH_UPDATE, {
        "uiStrategyIdx": proto2.force0(int(idx)),
        "stStageInfo": {
            "bFirstPass": proto2.force0(_row(info, "bFirstPass")),
            "uiStarLevel": proto2.force0(_row(info, "uiStarLevel")),
            "uiStarRewardDrawnIdx": proto2.force0(_row(info, "uiStarRewardDrawnIdx")),
        },
    })


# ---------------------------------------------------------------- handlers
def h_init(ctx):
    """30301 -> 30302：全量。没有这个包，战术塔面板打开就是空白（见模块头）。"""
    season, gid, rows = season_info()
    body = sc_init()
    ctx["strategy_tower"] = []          # 全量包不需要补推，但键要清（幂等）
    return (body, "StrategyTower_GetInit_SC(赛季%s group%s %d层 最高层%d 满星%d)"
            % (season, gid, len(rows), max_layer(), len(full_star_list())))


def h_rank(ctx):
    """30303 -> 30304：排行榜。单人本地服只给自己一条（`bUnionRank` 无所谓）。"""
    top = _top(ctx.get("cs"))
    union_rank = _int(top, 0, 0)
    return (sc_rank(), "StrategyTower_GetRank_SC(%s 1行 总星%d)"
            % ("公会" if union_rank else "世界", total_star()))


def h_draw_reward(ctx):
    """30305 -> 30306：领星级奖，回空 SC + 推 20248 刷该层。"""
    top = _top(ctx.get("cs"))
    idx = _int(top, 0, 0)
    res = draw_reward(idx)
    if not res.get("ok"):
        ctx["strategy_tower"] = []
        ctx["strategy_tower_fail"] = res.get("reason")
        return (sc_draw(), "StrategyTower_DrawReward_SC(拒绝: %s)" % res.get("reason"))
    ctx["strategy_tower"] = [res["idx"]]
    return (sc_draw(), "StrategyTower_DrawReward_SC(第%d层 星%d 领到档位%s 道具%d种)"
            % (res["idx"], res["star"], res.get("tiers"), len(res.get("items") or [])))


def h_fast_pass(ctx):
    """30307 -> 30308：一键扫荡已通关层，回空 SC + 逐层推 20248。"""
    top = _top(ctx.get("cs"))
    sid = _int(top, 0, 0)
    res = fast_pass(sid or None)
    if not res.get("ok"):
        ctx["strategy_tower"] = []
        ctx["strategy_tower_fail"] = res.get("reason")
        return (sc_fast(), "StrategyTower_FastPass_SC(拒绝: %s)" % res.get("reason"))
    ctx["strategy_tower"] = list(res["layers"])
    return (sc_fast(), "StrategyTower_FastPass_SC(扫荡%d层 道具%d种)"
            % (len(res["layers"]), len(res.get("items") or [])))


def pushes(op, ctx):
    """post_push 转发。**必须先 pop 清账**（阶段487：不清就是指数级重发）。"""
    out = []
    pend = ctx.pop("strategy_tower", None)
    finish = ctx.pop("strategy_tower_finish", None)
    fail = ctx.pop("strategy_tower_fail", None)
    if fail:
        print("[strategy_tower] 被拒: %s" % fail)
    if op == 10605 and finish and finish.get("idx"):
        pend = list(pend or []) + [int(finish["idx"])]
    if op not in (OP_INIT_CS, OP_DRAW_CS, OP_FAST_CS, 10605):
        return out
    for idx in (pend or []):
        try:
            out.append((PUSH_UPDATE, push_update(idx), "Push_StrategyTowerUpdate"))
        except Exception as e:  # noqa: BLE001
            print("[strategy_tower] 推送 20248 失败 idx=%s: %r" % (idx, e))
    return out


HANDLERS = {
    OP_INIT_CS: h_init,
    OP_RANK_CS: h_rank,
    OP_DRAW_CS: h_draw_reward,
    OP_FAST_CS: h_fast_pass,
}


# ---------------------------------------------------------------- 自检
def _proto_all(op):
    """从 `_docs/proto_all.json` 取某 op 的 (name, [(tag, name), ...])。

    这是**协议真值**（客户端自己 `def.pack()` 导出的），自检拿它跟 proto2.json
    的 tc 表对账，确保"字段名来自 proto_all 而不是我编的"。
    """
    import io
    import json
    p = os.environ.get("WOR_PROTO_ALL", r"D:\Yx\WOR\_docs\proto_all.json")
    try:
        d = json.load(io.open(p, encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        print("[strategy_tower] 读 proto_all 失败: %r" % (e,))
        return None, []
    e = d.get(str(op)) or {}
    return e.get("name"), [(f["tag"], f["name"]) for f in (e.get("fields") or [])]


def _selftest():
    import tempfile
    import state as _state
    import sdp

    fails = []
    real = _state.SAVE_PATH
    tmp = tempfile.mkdtemp(prefix="s500_st_")
    try:
        _state.SAVE_PATH = os.path.join(tmp, "save.json")
        gamedata._D = None
        reload_cfg()

        print("① 配置真值：330 行 / 8 个 group / 每 group 的 m_Index 连续")
        rows = stage_rows()
        groups = _by_group()
        print("   行数 %d，group %s" % (len(rows), sorted(groups)))
        if len(rows) != 330:
            fails.append("StrategyTowerStage 行数 %d != 330" % len(rows))
        for gid in sorted(groups):
            idxs = [r["idx"] for r in groups[gid]]
            if idxs != list(range(1, len(idxs) + 1)):
                fails.append("group%d 的 m_Index 不连续: %s" % (gid, idxs))
        print("   每 group 层数 %s（m_Index 均为 1..N 连续 ⇒ 可以当数组下标用）"
              % {g: len(v) for g, v in sorted(groups.items())})

        print()
        print("② 赛季匹配（uiSeason 必须等于客户端 m_CurScheduleID）")
        sched = current_schedule(now=1792674416, zone=60059)   # 2026-10-22
        print("   zone60059 @2026-10-22 -> %s" % (sched or "未命中"))
        if not sched:
            fails.append("当前时间没有命中的 StrategyTowerSchedule 行")
        else:
            sch = union_cfg.dicts("StrategyTowerSchedule")
            hit = [d for d in sch if int(d["m_ScheduleID"]) == sched["id"]][0]
            print("   %s  %s ~ %s  group=%s  formationRestrictions=%s"
                  % (hit["m_ScheduleID"], hit["m_StartTime"], hit["m_EndTime"],
                     hit["m_StageGroupID"], hit["m_FormationRestrictions"]))
            if int(hit["m_StageGroupID"]) != sched["gid"]:
                fails.append("gid 与配表不一致")
        s = ensure_season(sched)
        print("   落档 season=%s group=%s lastSeasonMaxLayer=%s"
              % (s["season"], s.get("stageGroupID"), s["lastSeasonMaxLayer"]))
        if _row(s, "season") != sched["id"]:
            fails.append("ensure_season 没写 season")

        print()
        print("③ 星级上限 = Σ Difficulty.m_Score（proto#21）")
        n_star_rows = [r for r in rows if r["star"]]
        bad = [r for r in n_star_rows if max_star_of(r) <= 0]
        print("   有 m_StarReward 的层 %d 个，星级上限为 0 的 %d 个"
              % (len(n_star_rows), len(bad)))
        if bad:
            fails.append("有星级奖却没有星级上限: %s"
                         % [(r["gid"], r["idx"], r["diffIds"]) for r in bad[:3]])
        sample = n_star_rows[0]
        print("   样本 group%d idx%d type%d diffIds%s maxStar=%d star=%s"
              % (sample["gid"], sample["idx"], sample["type"], sample["diffIds"],
                 max_star_of(sample), sample["star"]))
        if len(sample["star"]) > STAR_REWARD_COUNT:
            fails.append("m_StarReward 档数超过 STAR_REWARD_COUNT=%d" % STAR_REWARD_COUNT)

        print()
        print("④ 30302 字段 tag 与 proto_all.json 一致")
        name, want = _proto_all(30302)
        print("   proto_all: %s -> %s" % (name, want))
        expect = [(0, "uiSeason"), (1, "mStageInfo"),
                  (2, "uiLastSeasonMaxLayer"), (3, "vFullStarStageIdx")]
        if want != expect:
            fails.append("30302 字段与 proto_all 不一致: %s" % (want,))
        sp = proto2.sc_spec(OP_INIT_SC) or {}
        got = [(f["tag"], f["name"]) for f in (sp.get("fields") or [])]
        if got != expect:
            fails.append("30302 proto2 侧字段不一致: %s" % (got,))
        for st_name, want2 in (
                ("CmdStrategyTowerStageInfo",
                 [(0, "bFirstPass"), (1, "uiStarLevel"), (2, "uiStarRewardDrawnIdx")]),
                ("CmdStrategyTowerRankUnit",
                 [(0, "stRole"), (1, "uiStarNum"), (2, "uiFaceId"), (3, "uiFaceFrameId"),
                  (4, "uiLevel"), (5, "uiCountry"), (6, "sName"), (7, "sUnionBanner")])):
            g2 = [(f["tag"], f["name"]) for f in (proto2.struct_fields(st_name) or [])]
            print("   %-28s %s" % (st_name, g2))
            if g2 != want2:
                fails.append("%s 字段不一致: %s" % (st_name, g2))

        print()
        print("⑤ 推进两层（on_stage_finish）-> 层号/星级/满星")
        _season, gid, cur_rows = season_info()
        normal = [r for r in cur_rows if r["type"] == ST_NORMAL][:2]
        boss = [r for r in cur_rows if r["type"] == ST_BOSS][:1]
        for r in normal:
            res = on_stage_finish(r["stageId"])
            if not res:
                fails.append("on_stage_finish 没认 stageId %s" % r["stageId"])
                print("   stage%-8s idx%-3d -> None（配表异常）" % (r["stageId"], r["idx"]))
                continue
            print("   stage%-8s idx%-3d -> %s"
                  % (r["stageId"], r["idx"], {k: res[k] for k in ("star", "full", "layer")}))
            if r["pass"] and res.get("passRewards") != r["pass"]:
                fails.append("首通层 %s 没返回 m_PassStageReward" % r["stageId"])
            repeat = on_stage_finish(r["stageId"])
            if repeat and repeat.get("passRewards"):
                fails.append("首通层 %s 重复结算又发通关奖" % r["stageId"])
        if normal:
            want_layer = max(r["layer"] for r in normal)
            if max_layer() != want_layer:
                fails.append("lastSeasonMaxLayer %d != %d" % (max_layer(), want_layer))
        for r in boss:
            res = on_stage_finish(r["stageId"])
            if not res:
                fails.append("on_stage_finish 没认 Boss 层 %s" % r["stageId"])
                continue
            print("   stage%-8s idx%-3d -> %s"
                  % (r["stageId"], r["idx"], {k: res[k] for k in ("star", "full", "layer")}))
            if r["idx"] not in full_star_list():
                fails.append("Boss 层满星没进 vFullStarStageIdx")
        # 不在配置里的 stageId 必须安全返回 None（主线关卡天天走到这里）
        if on_stage_finish(1001003) is not None:
            fails.append("主线 stageId 1001003 被战术塔认了")
        # ★ 48 个 stageId 在 8 个 group 里重复出现，_by_stage 必须是 1:N
        dup = [s for s, m in _by_stage().items() if len(m) > 1]
        print("   重复出现在多个 group 的 stageId %d 个（样本 %s）"
              % (len(dup), sorted(dup)[:2]))
        if not dup:
            fails.append("_by_stage 没体现 stageId 的多 group 复用（配表变了？）")
        _n, _g2, _r2 = season_info()
        if on_stage_finish(3201001) is None:
            fails.append("当前赛季的首层 3201001 认不出来")

        print()
        print("⑥ 30302 字节能被 sdp.parse_struct 完整解析（used == len）")
        body = sc_init()
        fs, used = sdp.parse_struct(body)
        print("   %dB 解析 %d/%d" % (len(body), used, len(body)))
        print("   字节前 72: %s" % body.hex(" ")[:72])
        if used != len(body):
            fails.append("30302 解析长度不符 %d/%d" % (used, len(body)))
        top = fs[0].value if fs and fs[0].typ == T_SBEG else fs
        tags = {f.tag for f in top}
        print("   顶层 tag %s" % sorted(tags))
        if 0 not in tags:
            fails.append("30302 没发 uiSeason（客户端会直接忽略整包）")
        if 1 not in tags:
            fails.append("30302 没发 mStageInfo（客户端 pairs(nil) 会崩）")
        # 抽一个 map 元素验证三字段都在（force0 生效的证据）
        # sdp 对 map 的返回是 `(元素数, [k0,v0,k1,v1,...])` 的 tuple
        mp = next((f for f in top if f.tag == 1 and f.typ == T_MAP), None)
        if mp is None:
            fails.append("mStageInfo 不是 map")
        else:
            cnt, flat = mp.value if isinstance(mp.value, tuple) else (0, [])
            vals = [x for i, x in enumerate(flat) if i % 2 == 1]
            inner = vals[0].value if vals and getattr(vals[0], "typ", None) == T_SBEG else []
            itags = sorted({f.tag for f in inner})
            print("   mStageInfo 元素数 %d，首元素内层 tag %s（应为 [0,1,2]）"
                  % (cnt, itags))
            if cnt != len(cur_rows):
                fails.append("mStageInfo 元素数 %d != 本赛季层数 %d" % (cnt, len(cur_rows)))
            if itags != [0, 1, 2]:
                fails.append("CmdStrategyTowerStageInfo 缺字段（nil 会让客户端 <nil 抛错）: %s"
                             % itags)

        print()
        print("⑦ 30304 字节 + 排行榜行字段")
        rb = sc_rank()
        fs2, used2 = sdp.parse_struct(rb)
        print("   %dB 解析 %d/%d" % (len(rb), used2, len(rb)))
        if used2 != len(rb):
            fails.append("30304 解析不完整")
        row = rank_row()
        if set(row) - {"stRole", "uiStarNum", "uiFaceId", "uiFaceFrameId",
                       "uiLevel", "uiCountry", "sName"}:
            fails.append("rank_row 有多余字段: %s" % sorted(row))

        print()
        print("⑧ 领星级奖：够星才能领，领过不能重复领")
        if boss:
            idx = boss[0]["idx"]
            r1 = draw_reward(idx)
            print("   第%d层首次领: ok=%s tiers=%s items=%s"
                  % (idx, r1.get("ok"), r1.get("tiers"), r1.get("items")))
            if not r1.get("ok"):
                fails.append("满星层领不到星级奖: %s" % r1.get("reason"))
            r2 = draw_reward(idx)
            print("   再领一次: ok=%s reason=%s" % (r2.get("ok"), r2.get("reason")))
            if r2.get("ok"):
                fails.append("星级奖重复领没被拦")
            # 没打过的层必须领不到
            fresh = [r for r in cur_rows if r["star"] and not stage_info(r["idx"])]
            if fresh:
                r3 = draw_reward(fresh[0]["idx"])
                print("   未通关层领奖: ok=%s reason=%s" % (r3.get("ok"), r3.get("reason")))
                if r3.get("ok"):
                    fails.append("未通关的层也能领星级奖")

        print()
        print("⑨ 一键扫荡：只扫已通关的 type1 层，且只扫一次")
        fp1 = fast_pass()
        print("   第一次: ok=%s 层%s 道具%d种"
              % (fp1.get("ok"), fp1.get("layers"), len(fp1.get("items") or [])))
        if not fp1.get("ok"):
            fails.append("扫荡失败: %s" % fp1.get("reason"))
        fp2 = fast_pass()
        print("   第二次: ok=%s reason=%s" % (fp2.get("ok"), fp2.get("reason")))
        if fp2.get("ok"):
            fails.append("扫荡可以重复刷（经济漏洞）")
        # 带 stageId 的扫荡：新打一层后应能只扫这一层
        more = [r for r in cur_rows if r["type"] == ST_NORMAL and not _row(
            stage_info(r["idx"]), "bFirstPass")][:1]
        if more:
            on_stage_finish(more[0]["stageId"])
            fp3 = fast_pass(more[0]["stageId"])
            print("   打通后再扫 stage%s: ok=%s 层%s"
                  % (more[0]["stageId"], fp3.get("ok"), fp3.get("layers")))
            if not fp3.get("ok"):
                fails.append("新通关的层扫不到: %s" % fp3.get("reason"))

        print()
        print("⑩ handlers 契约 + pushes 幂等（第二次必须 0 条）")
        ctx = {"cs": b""}
        b, label = h_init(ctx)
        print("   h_init -> %s（%dB）" % (label, len(b)))
        if not isinstance(b, bytes):
            fails.append("h_init 没返回 bytes")
        if pushes(OP_INIT_CS, ctx):
            fails.append("h_init 不该产生推送")

        bidx = boss[0]["idx"] if boss else 1
        # 再造一次可领状态（⑧ 已把星级奖领光，这里把已领档位退回 0）
        stage_info(bidx, create=True)["uiStarLevel"] = 9
        stage_info(bidx)["uiStarRewardDrawnIdx"] = 0
        us.mark()
        # CS 用 enc_wrap 造，别手拼字节（手拼差一位就是 index=0，测出来的是假通过）
        # enc_wrap 外层是 `70 … 80`（各 1 字节），剥掉就是 body
        cs = proto2.enc_wrap(OP_DRAW_CS, {"uiStrategyIdx": bidx})
        ctx2 = {"cs": cs[1:-1]}
        b2, label2 = h_draw_reward(ctx2)
        print("   h_draw_reward(CS %dB=%s) -> %s" % (len(cs), cs.hex(" "), label2))
        if "拒绝" in label2:
            fails.append("领星级奖被误拒: %s" % label2)
        out = pushes(OP_DRAW_CS, ctx2)
        print("   pushes -> %d 条 %s" % (len(out), [o[0] for o in out]))
        if not out:
            fails.append("领奖后没推 20248（客户端不刷新）")
        out2 = pushes(OP_DRAW_CS, ctx2)
        print("   再调一次 -> %d 条（必须 0，否则就是阶段487 的累积 bug）" % len(out2))
        if out2:
            fails.append("pushes 没清账")
        for _op, _b, _lab in out:
            _fs, _u = sdp.parse_struct(_b)
            if _u != len(_b):
                fails.append("%s 解析不完整" % _lab)

        print()
        print("⑪ 赛季切换：清进度但保留上季最高层")
        before = max_layer()
        nxt = {"id": 9999, "gid": gid, "start": 0, "end": 0, "restrict": 0}
        ensure_season(nxt)
        s2 = st()
        print("   season=%s prevMaxLayer=%s lastSeasonMaxLayer=%s stageInfo=%d"
              % (s2["season"], s2.get("prevMaxLayer"), s2["lastSeasonMaxLayer"],
                 len(s2.get("stageInfo") or {})))
        if _row(s2, "season") != 9999:
            fails.append("换季没写 season")
        if _row(s2, "lastSeasonMaxLayer") != 0:
            fails.append("换季没清本季最高层")
        if _row(s2, "prevMaxLayer") != before:
            fails.append("换季没留住上季最高层")
        if s2.get("stageInfo"):
            fails.append("换季没清 stageInfo")

    finally:
        reload_cfg()
        gamedata._D = None
        _state.SAVE_PATH = real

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
