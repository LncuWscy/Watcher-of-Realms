# -*- coding: utf-8 -*-
"""阶段500 · **爬塔 TowerClimb** 协议层 + 引擎（挑战要塞九入口之一）。

=================================================================
【客户原话】「挑战要塞里面的」——九个子入口里的第二个（`Form_CampsiteChallenge`
  的 `OnTowerClimbClicked`）。它不是主线关卡，是**独立进度条**：200 层，
  层与层之间只有 `TowerClimbStage.m_Id` 递增这一条链。

【为什么以前是空包 —— 一段就能说清】
  `21801 Cmd_TowerClimb_GetInit_CS` 落到 `dualsrv_spawn.py` 的通用应答，
  回的是 `70 80`（空对象）。客户端 `_HandlerMessage_TowerClimb_GetInit_SC`
  把 `m_towerClimbLayer = iMaxStageLevel` 一读 —— nil。于是：
    · `GetNowTowerClimbLayer()` 恒 0 ⇒ 列表里一层都画不出来
    · `CanGetDailyReward()` 拿 nil 跟今日刷新时间比 ⇒ 红点恒灭
    · 天赋面板 `m_serTowerCLimbTalentLv` 为空表 ⇒ 整棵树是灰的
  面板打开 → 没有层 → 自己关。这和公会龙是同一类病：**服务端没数据**，
  不是客户端没逻辑。

=================================================================
【客户端怎么读 —— 反汇编得到的确切契约（标注来源，不是猜的）】

  来源 `_docs/lua_dec.bin`（43.5MB Lua 字节码解密体）里 `GameData/TowerClimbData`
  这一段，偏移 **10213674..10254500**（`GetNowTowerClimbLayer` 系列函数名出现在
  10213674；`mStageLevel2Reward` 处理器在 10250804）。

  ① `_HandlerMessage_TowerClimb_GetInit_SC(msg)`（@10248xx）
        self.m_ChallengeCount            = msg.iChallengeNum
        self.m_towerClimbLayer           = msg.iMaxStageLevel      ← ★ 核心
        self.m_LastRewardTime            = msg.iLastRewardTime
        self.m_LastRefreshTime           = msg.iLastRefreshTime
        self.m_TowerClimbFightList       = msg.mTimeMaxStageLevel  ← ★ 是 map
        self.m_LastRewardStageLevel      = msg.iLastRewardStageLevel
        self.m_iTotalGetTowerClimbTalent = msg.iTotalGetTowerClimbTalent
        -- 另有 vTowerClimbPlace / vTowerClimbTalent 两个容器，见 ②
        self.m_MaxStage = CData_TowerClimbStage:GetAll() 取 m_Id 最大（=200）
     ⇒ `iMaxStageLevel` 的语义是「**塔的层号**」，客户端拿它直接当
       `m_towerClimbLayer` 用，再由 `GetNowTowerClimbLayer()` 算出「我现在打第几层」。

  ② `SetTowerClimbTalentData(vTowerClimbTalent)`（@10249xxx）
        for i = 1, #vTowerClimbTalent do
            m_serTowerCLimbTalentLv[ vTowerClimbTalent[i].iTalentId ]
                                  = vTowerClimbTalent[i].iTalentLevel
        end
     ⇒ 元素只有 `{iTalentId, iTalentLevel}`（与 proto2 的
       `CmdTowerClimbTalent` 完全对上）。**它是"已点亮等级"的全量表**，
       不是增量 —— 所以 21802 要把整棵树一次发全，漏一个就当 0 级。

  ③ `SetTowerClimbBaseData`（@10222xxx 附近）
        pairs(m_vTowerMsg.vTowerClimbPlace) -> AddHero(iHeroId, iFaceType, iPosX, iPosY)
     ⇒ 编队元素就是 `CmdBasicEmbattleData` 四字段（proto2 实测：
       iHeroId(tag0,8) / iFaceType(tag1,7) / iPosX(tag2,7) / iPosY(tag3,7)）。

  ④ `IsGetDailyReward(self, layer, m_LastRewardTime, m_LastRefreshTime_)`
     （函数名 @10213783）——**它比较的是"上次领奖时间"与"今日刷新时间"**。
     所以 `iLastRewardTime` 必须是 **unix 秒**，且与 `iLastRefreshTime`
     （今日 0 点）在同一个量纲上。给 UTC 天数（约 2 万）会让它永远判「没领过」
     ⇒ 每日奖励可以无限领。这条是本模块最容易写错的地方，见 `reward_time_out()`。

  ⑤ `_HandlerMessage_TowerClimb_DrawDailyReward(msg)`（@10250100..10250900）
        m_LastRewardTime       = mtTimeData:GetServerTimeS()   -- 客户端把"现在"记下
        m_LastRewardStageLevel = GetNowTowerClimbLayer()
        ShowUI(ID_FORM_TOWERCLIMBSWEEP, msg.mStageLevel2Reward)
     ⇒ 21812 的 `mStageLevel2Reward` 是层号到奖励列表的 map。
       已由运行中 Definition 确认：KeyType=8、ValType=14、
       ValType.InnerType=CmdIDNum；不能按平铺列表编码。

  ⑥ `_HandlerMessage_TowerCLimb_TalentLevelUp_SC(msg)` → `m_serTowerCLimbTalentLv
     [m_upGradeTalentId] = msg.iLevel`，然后弹 `ID_FORM_SKILLLEVELUPSUCCESS`。
     ⇒ 21804 只回**一个 iLevel**（升到的等级），天赋 id 由客户端自己的
       `m_upGradeTalentId` 记住。所以失败时也必须回一个合法 iLevel，
       回 0 会让客户端把那棵树写成 0 级（比不回包更糟）。

  ⑦ `_HandlerMessage_TowerCLimb_TalentReset_SC(msg)`：
        pairs(m_serTowerCLimbTalentLv) 里按 `CData_TowerClimbTalentMenu
        :GetValue_ByTalentID(iTalentId).m_TalentType == msg.iTalentType` 清空，
        然后 `m_talentResetNum` +1。
     ⇒ 21806 的 `vBackItem` 是退还材料，`iTalentType` 回显请求的类型。

  ⑧ 四点 `CommonConfig` 真值（`_docs/muf_export/CommonConfig.json`，718 行）：
        iTowerClimbTanlentItem        = 16        ← ★ 天赋材料 itemId（拼写就是 Tanlent）
        iTowerClimbTanlentMaxNum      = 171030    ← 天赋点上限
        TowerClimbDayChallengeLimit   = 3         ← 每日挑战次数
        TowerClimbDayRefresh          = 0         ← 每日刷新在 0 点（h 段）
        TowerClimbTalentResetConsume  = '1,10000;1,30000;1,50000;4,30;4,50;4,100;'
        TowerClimbTalentReset         = '1,21030;2,150000'
        TowerClimbTalentCount         = 500000000
     ⇒ item 1 = coin / item 4 = diamond（`gamedata.CURRENCY_ITEM`），
       所以「重置天赋」是按次数递增地扣金币、再扣钻石。
       16 号道具在 `Item` 表里是 `m_ItemRes='Item_Monstercrystal'`（魔晶），
       正是塔里刷出来的那种材料，自洽。

=================================================================
【服务端数据模型（存档见 union_state.tower()["climb"]）】
    maxLevel        已通关的最高层（= TowerClimbStage.m_Id；0 = 一层没过）
    challengeNum    今日已用挑战次数
    lastRewardTime  **UTC 天索引**（union_state.day_index()）—— 判重用的服务端口径
    lastRewardLevel 上次领每日奖时覆盖到的层
    talent          {talentId(str): 已点亮等级}
    talentItem      材料数缓存（真值永远从 gamedata.item_count(16) 读，见下）
    place           编队 [{iHeroId,iFaceType,iPosX,iPosY}]
    resetNum        已重置天赋次数（决定重置消耗走 TowerClimbTalentResetConsume 第几段）
    finishTotalTime 累计通关用时（秒）
    completeTime    打穿 200 层的时刻（0 = 未通关）
    timeMaxLevel    {层(str): 该层用时(秒)}  ← 21802 tag9 的 map
    totalTalent     累计获得的爬塔天赋点（= 21802 tag11）
    day             上一次每日重置的 UTC 天索引

  ★ 为什么 `lastRewardTime` 存"天数"而对外发"秒"：
    服务端判重最稳的是天索引（跨时区/夏令时都不用管），
    但客户端比的是秒。两个口径在同一条链上，只能存一个、另一个换算。
    换算规则见 `reward_time_out()`，那里把"当天中午"当哨兵。

=================================================================
【开关】
    WOR_TOWER_RI=minimal （默认）只发 A 级证据字段
    WOR_TOWER_RI=0       21802 退回空包（出问题退这一档，不用改代码）
    WOR_TOWER_LAYER_OFFSET=0   下发 iMaxStageLevel 时的层号偏移。
        ★ 待实机取证：`GetNowTowerClimbLayer()` 的具体反汇编只拿到函数名，
          没拿到 "m_HasLastFight 为假时 +1" 这一支的字节。本实现取
          「iMaxStageLevel = 已通关层」（首层下发 0，客户端算出的当前层是 1）。
          若实机发现列表第一层是灰的/层号整体差一，把它设成 1 或 -1 即可，
          不必改代码。
    WOR_TOWER_DAILY_LIMIT=3    每日挑战次数（覆盖 CommonConfig 的 3）

自检：python tower_climb.py（用临时存档，绝不碰玩家真档）
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import builders
import gamedata
import proto2
import union_cfg
import union_state as us
from sdp import T_NEG, T_POS, T_SBEG, T_VEC, parse_struct

sys.stdout.reconfigure(encoding="utf-8")

# ---------------------------------------------------------------- op 表
# CS -> SC 全部 +1（阶段336 实测 46/46 命中，21801..21812 这批同样成立）
OP_INIT_CS, OP_INIT_SC = 21801, 21802
OP_TALENT_UP_CS, OP_TALENT_UP_SC = 21803, 21804
OP_TALENT_RESET_CS, OP_TALENT_RESET_SC = 21805, 21806
OP_SETPLACE_CS, OP_SETPLACE_SC = 21807, 21808
OP_RANK_CS, OP_RANK_SC = 21809, 21810
OP_DAILY_CS, OP_DAILY_SC = 21811, 21812

# 推送（名字与 proto_all.json 一致）
PUSH_TALENT = 20146        # Cmd_Push_TowerClimb_Talent{iTalentId, iTalentLevel}
PUSH_TALENT_ITEM = 20153   # Cmd_Push_TowerClimbTalentItem{iNum}    ★ tag 是 1，不是 0
PUSH_CHALLENGE = 20156     # Cmd_Push_TowerClimbChallengeNum{iTowerClimbChallengeNum}
PUSH_TALENT_TOTAL = 20176  # Cmd_Push_TowerClimbTalentTotalNum{iTotalGetTowerClimbTalent}

# CmdBasicEmbattleData 的 tag -> 名字（proto2.json 实测四字段）
_EMBATTLE_FIELDS = {0: "iHeroId", 1: "iFaceType", 2: "iPosX", 3: "iPosY"}


def mode():
    return os.environ.get("WOR_TOWER_RI", "minimal").strip().lower()


def layer_offset():
    """下发 iMaxStageLevel 时的偏移（见模块头【开关】里的待取证说明）。"""
    try:
        return int(os.environ.get("WOR_TOWER_LAYER_OFFSET", "0"))
    except (TypeError, ValueError):
        return 0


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
        if f.tag != tag:
            continue
        if f.typ in (T_POS, T_NEG):
            return int(f.value)
        try:
            return int(f.value)
        except (TypeError, ValueError):
            return default
    return default


def _vec_structs(fields, tag, names):
    """取 tag 上的 Vec<SBeg>，按 `names`(tag->列名) 解成 [dict]。"""
    out = []
    for f in fields:
        if f.tag != tag or f.typ != T_VEC:
            continue
        _cnt, subs = f.value
        for s in subs:
            if s.typ != T_SBEG:
                continue
            row = {}
            for sf in s.value:
                name = names.get(sf.tag)
                if name and sf.typ in (T_POS, T_NEG):
                    row[name] = int(sf.value)
            if row:
                out.append(row)
    return out


# ---------------------------------------------------------------- 配置层（只读）
_STAGE = None
_TALENT = None
_MENU = None
_CC = None


def reload():
    """丢缓存（测试用）。"""
    global _STAGE, _TALENT, _MENU, _CC
    _STAGE = _TALENT = _MENU = _CC = None
    union_cfg.reload()


def common_config(key, default=None):
    """`CommonConfig` 的单键取值（表名/列名都是客户端真名）。"""
    global _CC
    if _CC is None:
        _CC = {}
        for d in union_cfg.dicts("CommonConfig"):
            k = d.get("m_Config")
            if isinstance(k, str):
                _CC[k.strip()] = d.get("m_Paramter")
    v = _CC.get(key)
    return default if v is None else v


def _pairs(v):
    """`m_Consume` / `m_DailyReward` 的两种形态都收：`[[16,3]]` 或 `'16,3;'`。"""
    if isinstance(v, (list, tuple)):
        out = []
        for x in v:
            if isinstance(x, (list, tuple)) and len(x) >= 2:
                try:
                    out.append((int(x[0]), int(x[1])))
                except (TypeError, ValueError):
                    continue
        return out
    return union_cfg.split_pairs(v)


def stage_rows():
    """{m_Id: 行}，200 行，`m_Id` 1..200 单调。"""
    global _STAGE
    if _STAGE is None:
        _STAGE = union_cfg.by_key("TowerClimbStage", "m_Id")
    return _STAGE


def stage_of_level(level):
    row = stage_rows().get(int(level))
    return int(row.get("m_StageId") or 0) if row else 0


def level_of_stage(stage_id):
    """关卡 id -> 层号；不在塔里返回 0（这条判据决定了 on_stage_finish 认不认）。

    ★ 必须按 `m_StageId` 反查而不是拿 id 相减：`m_StageId` 是 7001001..7001200，
      与主线 1001001.. 同表不同段（`CommonConfig.TowerClimbChapter=7001`），
      而 `m_Id` 是纯序号。两者**故意**不做算术关联（配置里没有空隙但不要依赖它）。
    """
    sid = int(stage_id or 0)
    if sid <= 0:
        return 0
    for lv, row in stage_rows().items():
        if int(row.get("m_StageId") or 0) == sid:
            return int(lv)
    return 0


def max_level():
    """塔的层数上限（= `m_Id` 最大值，实测 200）。"""
    st = stage_rows()
    return max(st) if st else 0


def daily_reward_of(level):
    """该层的每日奖励（`m_DailyReward` 是 `'16,1;3000927,1;'` 形态）。"""
    row = stage_rows().get(int(level)) or {}
    import cfg469
    import item_guard
    items = {}
    for iid, count in _pairs(row.get("m_DailyReward")):
        # Some configured rewards are DropGroup ids, not inventory Item ids.
        pairs = [(iid, count)] if item_guard.known(iid) else [
            (item, num * count) for item, num in cfg469.drop_group_by_id(iid)]
        kept, _ = item_guard.filter_pairs(pairs, label="Tide daily L%d" % int(level))
        for item, num in kept:
            items[item] = items.get(item, 0) + num
    return sorted(items.items())


def first_reward_of(level):
    """该层首通奖励（`m_FirstReward` 是**一维 id 列表** `[1003003]`，不是 pair 串）。"""
    row = stage_rows().get(int(level)) or {}
    v = row.get("m_FirstReward")
    if isinstance(v, (list, tuple)):
        out = []
        for x in v:
            if isinstance(x, (list, tuple)):
                out.extend(_pairs([x]))
            else:
                try:
                    out.append((int(x), 1))
                except (TypeError, ValueError):
                    continue
        return out
    return union_cfg.split_pairs(v)


def daily_probability_of(level):
    """`m_DailyRewardProbability` 实测**整列为空串**（200/200），按 100% 处理。"""
    row = stage_rows().get(int(level)) or {}
    raw = str(row.get("m_DailyRewardProbability") or "").strip()
    if not raw:
        return 100
    nums = union_cfg.split_ints(raw)
    return int(nums[0]) if nums else 100


def talent_rows():
    """{talentId: {level: 行}}，74 个天赋、756 行（最高 50 级）。"""
    global _TALENT
    if _TALENT is None:
        out = {}
        for d in union_cfg.dicts("TowerClimbTalent"):
            try:
                tid = int(d.get("m_TalentID") or 0)
                lv = int(d.get("m_Level") or 0)
            except (TypeError, ValueError):
                continue
            if tid and lv:
                out.setdefault(tid, {})[lv] = d
        _TALENT = out
    return _TALENT


def talent_menu():
    """{talentId: {m_TalentType, m_Trick, m_TalentPosition}}，55 行。

    实测 m_TalentType 只有 1（43 个）与 2（12 个）两种 —— 21805 的
    `iTalentType` 就是这个值（客户端按它筛 `CData_TowerClimbTalentMenu`）。
    """
    global _MENU
    if _MENU is None:
        out = {}
        for d in union_cfg.dicts("TowerClimbTalentMenu"):
            try:
                tid = int(d.get("m_TalentID") or 0)
            except (TypeError, ValueError):
                continue
            if tid:
                out[tid] = {"type": int(d.get("m_TalentType") or 0),
                            "trick": int(d.get("m_Trick") or 0),
                            "pos": d.get("m_TalentPosition") or []}
        _MENU = out
    return _MENU


def talent_max_level(tid):
    """某天赋的等级上限（= 该 id 在 TowerClimbTalent 里的最大 m_Level）。"""
    lv = talent_rows().get(int(tid)) or {}
    return max(lv) if lv else 0


def talent_type_of(tid):
    """天赋所属的**类型**（`TowerClimbTalentMenu.m_TalentType`），没有则 0。

    ★ 实测两张表不是一一对应（这是本模块踩得最深的一个坑）：
        TowerClimbTalent     74 个 id
        TowerClimbTalentMenu 55 个 id，且**全部**是前者的子集
        ⇒ 有 19 个天赋（10001/10002/10005/…）在等级表里，却**不在菜单表里**。
      客户端「重置」筛的正是菜单表的 `m_TalentType`
      （`_HandlerMessage_TowerCLimb_TalentReset_SC` 里那段
        `CData_TowerClimbTalentMenu:GetValue_ByTalentID(iTalentId).m_TalentType
         == msg.iTalentType`），所以 type 只能从菜单表读，等级表没有这一列。
    """
    m = talent_menu().get(int(tid))
    return int(m.get("type") or 0) if m else 0


def allow_nonmenu_talent():
    """是否允许升「不在菜单表里」的天赋（默认**不允许**，理由见 `level_up_talent`）。"""
    return os.environ.get("WOR_TOWER_ALLOW_NONMENU", "0").strip().lower() in (
        "1", "true", "yes", "on")


def talent_consume(tid, level):
    """升到 `level` 这一级要的消耗 `[(itemId, num)]`（读该行的 `m_Consume`）。"""
    row = (talent_rows().get(int(tid)) or {}).get(int(level)) or {}
    return _pairs(row.get("m_Consume"))


def talent_item_id():
    """天赋材料 itemId（`CommonConfig.iTowerClimbTanlentItem` = 16）。"""
    try:
        return int(common_config("iTowerClimbTanlentItem", 16) or 16)
    except (TypeError, ValueError):
        return 16


def daily_limit():
    """每日挑战次数（`CommonConfig.TowerClimbDayChallengeLimit` = 3）。"""
    try:
        return max(1, int(os.environ.get(
            "WOR_TOWER_DAILY_LIMIT",
            common_config("TowerClimbDayChallengeLimit", 3)) or 3))
    except (TypeError, ValueError):
        return 3


def challenge_remaining(used=None):
    """Wire values are remaining attempts; the save retains its used counter."""
    if used is None:
        used = int(climb().get("challengeNum") or 0)
    import free_entry
    if free_entry.limit_free():
        return daily_limit()
    return max(0, daily_limit() - max(0, int(used)))


def reset_consume(reset_num):
    """第 `reset_num` 次重置天赋的消耗（`TowerClimbTalentResetConsume` 的第 N 段）。

    配置 `'1,10000;1,30000;1,50000;4,30;4,50;4,100;'` -> 6 段：
      第 1 次 10000 金币 / 第 2 次 30000 / 第 3 次 50000
      第 4 次 30 钻 / 第 5 次 50 / 第 6 次 100
    越界（第 7 次以后）按最后一段收 —— 免费重置会让「重置退还」变成刷材料的洞。
    """
    seg = _pairs(common_config("TowerClimbTalentResetConsume", "") or "")
    if not seg:
        return []
    idx = max(0, int(reset_num))
    return [seg[min(idx, len(seg) - 1)]]


# ---------------------------------------------------------------- 状态层
def refresh_time(ts=None):
    """今日刷新时间（UTC 0 点 unix 秒）= 客户端 `m_LastRefreshTime_` 的对标值。

    客户端 `GetTodayRefreshTime()` 读 `CommonConfig.TowerClimbDayRefresh`
    （实测 `'0'` = 0 点），所以这里就是 `day_index * 86400`。
    """
    return us.day_index(ts) * 86400


def climb():
    """取爬塔状态（活引用），并**先把每日重置做掉**。

    ★ 为什么每次取都跑一次重置：客户端一天里可能在任意时刻调 21801，
      而 `iChallengeNum` 是"今日剩余次数"。若只在登录时重置，
      跨零点不断线的玩家会看到次数一直是 0（或一直不恢复）。
    """
    c = us.tower()["climb"]
    daily_reset(c)
    return c


def daily_reset(c=None):
    """跨天：清挑战次数、**不动**层进度与天赋。幂等，返回是否真的重置了。"""
    c = c if isinstance(c, dict) else us.tower()["climb"]
    d = us.day_index()
    if int(c.get("day") or 0) == d:
        return False
    first = int(c.get("day") or 0) == 0
    c["day"] = d
    c["challengeNum"] = 0
    us.mark()
    if not first:
        print("[tower_climb] 跨天重置：UTC 天 %d，挑战次数归零（层进度 %s 不变）"
              % (d, c.get("maxLevel")))
    return True


def talent_level(c, tid):
    return int((c.get("talent") or {}).get(us.key(tid)) or 0)


def _set_talent_level(c, tid, lv):
    d = c.setdefault("talent", {})
    if int(lv) <= 0:
        d.pop(us.key(tid), None)
    else:
        d[us.key(tid)] = int(lv)


def talent_item_num(c=None):
    """材料数真值：**以 gamedata 背包为准**，`talentItem` 只当镜像缓存。

    为什么不直接读 `c["talentItem"]`：材料是普通道具（item 16），会被
    GM 面板、任务奖励、商店同时改。缓存必然漂移，漂了就是「显示有材料但升不了」。
    """
    c = c if isinstance(c, dict) else climb()
    n = int(gamedata.item_count(talent_item_id()) or 0)
    if int(c.get("talentItem") or 0) != n:
        c["talentItem"] = n
        us.mark()
    return n


def reward_time_out(c):
    """`iLastRewardTime` 的**下发口径**（unix 秒），服务端存的是 UTC 天索引。

    三种情形：
      · 从没领过（0）                -> 0（字段省略，客户端当"没领"）
      · 领在更早的一天（d < today）   -> d*86400（那一天 0 点，必然早于今日刷新点）
      · 领在**今天**（d == today）    -> today*86400 + 43200（当天中午）

    ★ 为什么今天要 +43200 而不是直接给 0 点：
      客户端 `IsGetDailyReward` 是拿"上次领奖时间"跟"今日 0 点"比的，
      给 0 点会落在边界上（`>` 判假 / `>=` 判真，取决于比较符，而那一支的
      字节没拿到）。给中午 12 点，离两边都远，任何比较符都判"已领"。
      这一条是「每日奖能不能重复领」的唯一闸门，写错就是无限领。
    """
    d = int(c.get("lastRewardTime") or 0)
    if d <= 0:
        return 0
    today = us.day_index()
    if d >= today:
        return today * 86400 + 43200
    return d * 86400


def level_out(c):
    """`iMaxStageLevel` 的下发值（+ 可选偏移，见模块头【开关】）。

    ★★ [阶段502] 客户第 2 条反馈：「抵御魔潮」不要显示已通关，要能重复游玩 ★★

    【现场】客户截图里按钮写着「已通关」+「已通关不再获得奖励」+ 扫荡倒计时。
    【根因】GM「一键全开」把 `climb.maxLevel` 写成了 **200**，而 `max_level()`
            也是 200（`TowerClimbStage` 表 200 行）⇒ 客户端判定「已到顶层」
            ⇒ 按钮改成「已通关」、不再允许挑战、只留扫荡。

    【为什么不能直接把 maxLevel 改成 199 了事】
      那是**玩家真实进度**。虽然这一档 200 是 GM 写进去的（不是他打的），
      但把进度往回写会让「我明明打到 200 层」的显示倒退 —— 另一个方向的假 bug。
      而且下次谁再按一次「一键全开」又会回到 200。

    【解法：只改**下发值**，不改存档】
      `level_out()` 是唯一对外的出口（`sc_init_fields` 的 iMaxStageLevel 用它）。
      免费/可重复游玩模式（默认）下，把下发值夹到 `max_level() - 1`：
        · 面板显示 199/200 ⇒ 还能挑战第 200 层 ⇒ 按钮回到「挑战」
        · 存档里的 `maxLevel` 一个字节都不动 ⇒ 不倒退、不复位
        · 打通第 200 层后 `on_stage_finish` 会写 200，但下发仍夹在 199
          —— 玩家永远有一层可打，这正是「可以重复游玩」的要求
      `WOR_TOWER_REPLAY=0` 恢复「进度到顶就显示已通关」。

    ★ 为什么不改 `iCompleteTime`：客户档里那本来就是 0（没写），
      说明「已通关」这个显示**不是**由它触发的，是 `maxLevel == max` 推出来的。
      改它没用（改了也不生效），改 `level_out` 才落在真判据上。
    """
    raw = max(0, int(c.get("maxLevel") or 0) + layer_offset())
    if not replay_enabled():
        return raw
    cap = max_level()
    if cap > 0 and raw >= cap:
        return cap - 1
    return raw


def replay_enabled():
    """「顶层仍可重复挑战」开关（阶段502）。默认开。`WOR_TOWER_REPLAY=0` 关闭。"""
    return os.environ.get("WOR_TOWER_REPLAY", "1") != "0"


def talent_list(c):
    """`vTowerClimbTalent`：整棵树的**全量**已点亮等级（客户端整表替换）。"""
    d = c.get("talent") or {}
    out = []
    for k in sorted(d, key=lambda x: int(x)):
        try:
            lv = int(d[k] or 0)
        except (TypeError, ValueError):
            continue
        if lv > 0:
            out.append({"iTalentId": int(k), "iTalentLevel": lv})
    return out


def place_list(c):
    """`vTowerClimbPlace`：编队四字段。给空就是空容器（字段整个省略）。"""
    out = []
    for row in (c.get("place") or []):
        if not isinstance(row, dict):
            continue
        item = {}
        for tag, name in _EMBATTLE_FIELDS.items():
            try:
                v = int(row.get(name) or 0)
            except (TypeError, ValueError):
                v = 0
            if v:
                item[name] = v
        if item.get("iHeroId"):
            out.append(item)
    return out


def time_map(c):
    """`mTimeMaxStageLevel` 是 `map:8,8`（层 -> 用时秒）。

    ★ 存档里键是 str（JSON 往返），下发前必须转回 int：
      proto2 的 `map:8,8` 走 `_enc_elem('8', k)` -> `w_pos(0, k)`，
      给 `'12'` 会抛 int() —— 而这个异常是**在推送里**抛的，
      会被 post_push 的 try 吞掉一整条推送，表现为「通关了但层号不变」。
    """
    d = c.get("timeMaxLevel") or {}
    out = {}
    for k, v in d.items():
        try:
            kk, vv = int(k), int(v)
        except (TypeError, ValueError):
            continue
        if kk > 0 and vv > 0:
            out[kk] = vv
    return out


# ---------------------------------------------------------------- 引擎：关卡推进
def _finish_rewards(level):
    """通关一层：发首通奖励（`m_FirstReward`），返回 [(id,num)]。

    ★ [阶段512] 必须过 `item_guard`：`TowerClimbStage.m_FirstReward` 里
      实测有 `1003004`（第 2 层起），而客户端 Item 表**没有**这个 id
      （`1003003` 有）。照配置原样发 → 客户端 `ItemData._RefreshItem`
      查配置失败 → Flog 刷 `获取CData_Item表格配置失败 主鍵 = 1003004`
      → 背包里那一格**没有名字没有图标**（空白条目）。
    """
    items = first_reward_of(level)
    try:
        import item_guard
        items, dropped = item_guard.filter_pairs(items, label="塔爬首通 L%d" % level)
        if dropped:
            print("[tower_climb] 首通奖励丢掉 %d 个客户端不认的 id（L%d）"
                  % (len(dropped), level))
    except Exception as e:  # noqa: BLE001
        print("[tower_climb] item_guard 不可用，原样发放（%r）" % (e,))
    for iid, num in items:
        gamedata.add_item(int(iid), int(num))
    return items


def on_stage_finish(stage_id, seconds=0, ctx=None):
    """★ 给 `handlers.py` 的 10605 结算回调（Lead 负责接线）。

    返回 True = 这次通关**推进了塔**（调用方可以据此决定要不要推包）。
    返回 False 的四种情形都打印原因，绝不静默：
      ① 这个 stageId 不在 TowerClimbStage 表里（主线/装备本等，跟塔无关）
      ② 不是"下一层"（重复通关、跳层打、倒着打）
      ③ 今日挑战次数用光（`TowerClimbDayChallengeLimit`）
      ④ 已经打通 200 层

    `seconds` 是可选的用时（拿不到就给 0）：>0 时累加 `finishTotalTime`，
    并把该层的用时写进 `timeMaxLevel`（取**最大**值 —— 字段名是
    `mTimeMaxStageLevel`，语义是"该层最长时间"，不是最快纪录）。

    `ctx` 可选：给了就把待推事件塞进 `ctx["tower_climb"]`，由 `pushes()` 消费。
    不给也不会丢 —— 那条连接下一次 `pushes()` 照样能读到服务端的真值。
    """
    sid = int(stage_id or 0)
    lv = level_of_stage(sid)
    if lv <= 0:
        return False                     # ① 不是塔的关，安静放过（这条每关都会被调）

    c = climb()
    cur = int(c.get("maxLevel") or 0)
    if lv != cur + 1:
        # ② 重复通关最常见（扫荡/重打），打日志但不算错
        #   ★ [阶段501] 进本不收费：`WOR_FREE_UNLOCK` 时「层序」也放行 ——
        #     只认「往前推」这个方向（`lv > cur`），不认「回头打」。
        #     理由：层序是「前置」类门槛（必须先打第 1 层才能进第 2 层），
        #     客户要的是「全部关卡免费开放」；但允许回退会把 maxLevel 打回去
        #     （进度显示倒退 = 另一个方向的假 bug）。
        #     开关：`WOR_FREE_UNLOCK=0` 恢复逐层推进。
        _free_layer = False
        try:
            import free_entry
            if lv > cur:
                _free_layer = free_entry.free_unlock_reason(
                    "爬塔层序", "第 %d 层（当前进度 %d）" % (lv, cur))
        except Exception:  # noqa: BLE001
            _free_layer = False
        if not _free_layer:
            print("[tower_climb] 跳过：stage=%d 是第 %d 层，当前进度 %d（只认 %d）"
                  % (sid, lv, cur, cur + 1))
            return False
        print("[tower_climb] 免费进本：第 %d 层跳层通关（当前进度 %d）" % (lv, cur))

    if cur >= max_level():
        print("[tower_climb] 跳过：已打通全部 %d 层" % max_level())
        return False

    used = int(c.get("challengeNum") or 0)
    limit = daily_limit()
    # ★ [阶段501] 进本不收费：`WOR_FREE_LIMIT` 时不再因「每日次数用尽」拦进度。
    #   只跳这条判据、不动 `challengeNum` 的累加 —— 那个数字是玩家自己的
    #   「今天打了多少层」记录，清零会让面板看起来像进度丢了。
    #   表现：面板可能显示 4/3（已用 > 上限），可接受；要回官方口径
    #   `WOR_FREE_LIMIT=0`。
    _free_limit = False
    try:
        import free_entry
        _free_limit = free_entry.free_limit_reason("爬塔", used, limit)
    except Exception:  # noqa: BLE001
        _free_limit = False
    if used >= limit and not _free_limit:
        # ③ 次数用光：**不推进、不扣次数、不发奖**（次数是每日资源，不能变负）
        print("[tower_climb] 今日挑战次数已用尽（%d/%d），第 %d 层不推进"
              % (used, limit, lv))
        return False

    # —— 推进
    c["maxLevel"] = lv
    c["challengeNum"] = used + 1
    sec = max(0, int(seconds or 0))
    if sec:
        c["finishTotalTime"] = int(c.get("finishTotalTime") or 0) + sec
        tm = c.setdefault("timeMaxLevel", {})
        tm[us.key(lv)] = max(int(tm.get(us.key(lv)) or 0), sec)
    # 累计天赋点：每通一层 +1（★ 待实机取证 —— 客户端只用它算"总点数/可退还"，
    # 给 0 也能跑；给大了会让重置退还变多。取"层数"是最保守且单调的口径。）
    c["totalTalent"] = int(c.get("totalTalent") or 0) + 1
    if lv >= max_level():
        c["completeTime"] = us.now()
    us.mark()

    items = _finish_rewards(lv)
    print("[tower_climb] 通关第 %d 层（stage=%d）首通奖励 %s，今日次数 %d/%d"
          % (lv, sid, items, c["challengeNum"], limit))

    if isinstance(ctx, dict):
        _mark_push(ctx, talents=[], item=talent_item_num(c),
                   challenge=c["challengeNum"], total=c["totalTalent"])
    return True


def battle_hint(stage_id):
    """给上层看的小工具：这个 stageId 是不是塔里的，是第几层。"""
    lv = level_of_stage(stage_id)
    return {"inTower": lv > 0, "level": lv, "maxLevel": max_level(),
            "stageId": int(stage_id or 0)}


def battle_skills(level):
    """Global skills use Skill ids; vRoleSkill uses RoleSkill ids, not scripts."""
    stage = stage_rows().get(int(level)) or {}
    global_skills = dict(_pairs(stage.get("m_Talent")))
    role_skills = {}
    role_config = {(int(row.get("m_ID") or 0), int(row.get("m_Level") or 0)): row
                   for row in union_cfg.dicts("RoleSkill")}

    def add_role(group, skill_level):
        cfg = role_config.get((int(group), int(skill_level))) or {}
        skill = int(cfg.get("m_SkillID") or 0)
        if skill > 0 and skill_level > 0:
            role_skills[int(group)] = max(role_skills.get(int(group), 0), skill_level)

    for group, skill_level in _pairs(stage.get("m_RoleSkill")):
        add_role(group, skill_level)
    for talent in talent_list(climb()):
        tid, skill_level = talent["iTalentId"], talent["iTalentLevel"]
        cfg = (talent_rows().get(tid) or {}).get(skill_level)
        if not cfg:
            continue
        for skill in union_cfg.split_ints(cfg.get("m_SkillID")):
            if skill > 0:
                global_skills[skill] = max(global_skills.get(skill, 0), skill_level)
        add_role(cfg.get("m_RoleSkillID") or 0, skill_level)
    return {
        "vGlobalSkill": [builders.item(skill, lv) for skill, lv in sorted(global_skills.items())
                         if skill > 0 and lv > 0],
        "vRoleSkill": [builders.item(skill, lv) for skill, lv in sorted(role_skills.items())],
    }


# ---------------------------------------------------------------- 引擎：天赋
def level_up_talent(tid, target):
    """21803 的核心：把 `tid` 从当前等级升到 `target`。

    返回值 dict：
        {"ok":bool, "reason":str, "talentId":int, "from":int, "to":int,
         "cost":[(id,num)], "itemId":int, "itemNum":int}

    ★ 允许**跳级**（一次给 3 就把 1->2->3 的消耗累加），因为客户端
      `CanUpGradeTalent` 是逐级判的，手快点两下会连发两条 CS；
      两条都按"到某一级"处理才不会出现"点快了丢材料"。
      但**中途任何一级缺料就整体驳回**（先汇总后一次扣），不留半截状态。

    ★ 目标等级必须在表里真的有行：`TowerClimbTalent` 的 m_Level 是不连续的
      （31 个天赋只有 1 级、12 个有 50 级、4 个 2 级、9 个 3 级、18 个 5 级）。
      按"最大 m_Level"封顶即可 —— 中间不留洞，实测每个 id 的等级都是 1..N 连续。

    ★★ 只有「菜单表里有的」天赋才能升（`WOR_TOWER_ALLOW_NONMENU=1` 可放行）。
      判据：客户端的天赋树遍历的是 `CData_TowerClimbTalentMenu`（55 行），
      而等级表 `TowerClimbTalent` 有 74 个 id —— **19 个 id 只在前者缺席**。
      那些 id 客户端根本画不出来、点不到，也就不可能发 21803。
      放行它们只会造出「升了却退不回来」的孤儿等级：
      `_HandlerMessage_TowerCLimb_TalentReset_SC` 用菜单表查 `m_TalentType`，
      查不到就是 nil，任何一次重置都清不掉它（材料永久沉在树里）。
      所以默认在入口就拦住，理由写在这里，而不是等玩家踩。
    """
    tid = int(tid or 0)
    c = climb()
    rows = talent_rows()
    if tid not in rows:
        return {"ok": False, "reason": "天赋 %d 不在 TowerClimbTalent 表里" % tid,
                "talentId": tid, "from": 0, "to": 0, "cost": [], "itemId": talent_item_id()}
    if not talent_type_of(tid) and not allow_nonmenu_talent():
        return {"ok": False,
                "reason": "天赋 %d 不在 TowerClimbTalentMenu 里（客户端点不到，"
                          "且重置时查不到 m_TalentType ⇒ 升了退不回来）" % tid,
                "talentId": tid, "from": talent_level(c, tid), "to": talent_level(c, tid),
                "cost": [], "itemId": talent_item_id()}
    cur = talent_level(c, tid)
    cap = talent_max_level(tid)
    tgt = int(target or 0)
    if tgt <= 0:
        tgt = cur + 1
    if tgt <= cur:
        return {"ok": False, "reason": "目标等级 %d 不高于当前 %d" % (tgt, cur),
                "talentId": tid, "from": cur, "to": cur, "cost": [],
                "itemId": talent_item_id()}
    if tgt > cap:
        return {"ok": False, "reason": "天赋 %d 上限 %d 级（请求 %d）" % (tid, cap, tgt),
                "talentId": tid, "from": cur, "to": cur, "cost": [],
                "itemId": talent_item_id()}

    cost = {}
    for lv in range(cur + 1, tgt + 1):
        for iid, num in talent_consume(tid, lv):
            cost[iid] = cost.get(iid, 0) + num
    cost_list = sorted(cost.items())

    # 先全查（每种材料都够）
    for iid, num in cost_list:
        have = int(gamedata.item_count(iid) or 0)
        if have < num:
            return {"ok": False,
                    "reason": "材料不足：item %d 需 %d，有 %d" % (iid, num, have),
                    "talentId": tid, "from": cur, "to": cur,
                    "cost": cost_list, "itemId": iid, "need": num, "have": have}
    # 再全扣
    for iid, num in cost_list:
        gamedata.spend_item(iid, num)

    _set_talent_level(c, tid, tgt)
    us.mark()
    return {"ok": True, "reason": "", "talentId": tid, "from": cur, "to": tgt,
            "cost": cost_list, "itemId": talent_item_id(),
            "itemNum": talent_item_num(c)}


def _invested(tid, level):
    """某天赋从 1 级投到 `level` 级一共花了什么（重置退还的算法）。"""
    out = {}
    for lv in range(1, int(level) + 1):
        for iid, num in talent_consume(tid, lv):
            out[iid] = out.get(iid, 0) + num
    return out


def reset_talent(talent_type):
    """21805 的核心：按天赋**类型**重置，退还投入的材料。

    返回值：{"ok", "reason", "type", "back":[(id,num)], "cost":[(id,num)],
             "talents":[被清掉的 talentId], "orphan":[顺带清掉的孤儿天赋]}

    ★ 重置本身要花钱（`TowerClimbTalentResetConsume` 按次数递增），
      而且**必须先扣费成功再退材料** —— 反过来的话，钱不够时会变成
      "材料退了、钱没扣"，可无限刷。

    ★★ 除目标类型外，**菜单表里查不到类型的天赋一律顺带清空**。
      为什么：那些 id 客户端自己都不会遍历（见 `talent_type_of` 的说明），
      按类型筛永远筛不到它们，于是"退了别的、留下孤儿"。
      老存档（在 `level_up_talent` 加拦截之前升出来的）只能靠这一条救回来；
      新档进不来这种情况。这条不改变玩家可见语义（孤儿本来就点不到、也退不了）。
    """
    typ = int(talent_type or 0)
    c = climb()

    hits, orphan = [], []
    for k, lv in (c.get("talent") or {}).items():
        try:
            tid, lvv = int(k), int(lv or 0)
        except (TypeError, ValueError):
            continue
        if lvv <= 0:
            continue
        t = talent_type_of(tid)
        if t == typ:
            hits.append(tid)
        elif t == 0:
            orphan.append(tid)
    if not hits and not orphan:
        known = sorted({v["type"] for v in talent_menu().values()})
        return {"ok": False,
                "reason": "类型 %d 没有已点亮的天赋（表里只有类型 %s）" % (typ, known),
                "type": typ, "back": [], "cost": [], "talents": [], "orphan": []}

    cost_list = reset_consume(int(c.get("resetNum") or 0))
    for iid, num in cost_list:
        have = int(gamedata.item_count(iid) or 0)
        if have < num:
            return {"ok": False,
                    "reason": "重置消耗不足：item %d 需 %d，有 %d" % (iid, num, have),
                    "type": typ, "back": [], "cost": cost_list, "talents": [],
                    "orphan": []}
    for iid, num in cost_list:
        gamedata.spend_item(iid, num)

    back = {}
    for tid in sorted(hits + orphan):
        lv = talent_level(c, tid)
        for iid, num in _invested(tid, lv).items():
            back[iid] = back.get(iid, 0) + num
        _set_talent_level(c, tid, 0)
    if isinstance(c.get("talent"), dict):
        for tid in hits + orphan:
            c["talent"].pop(us.key(tid), None)

    c["resetNum"] = int(c.get("resetNum") or 0) + 1
    us.mark()

    back_list = sorted(back.items())
    for iid, num in back_list:
        gamedata.add_item(int(iid), int(num))
    return {"ok": True, "reason": "", "type": typ, "back": back_list,
            "cost": cost_list, "talents": sorted(hits), "orphan": sorted(orphan),
            "resetNum": c["resetNum"]}


# ---------------------------------------------------------------- 引擎：每日奖励
def take_daily_reward():
    """21811 的核心：领每日奖励。

    每个新业务日重新扫荡 `[1 .. maxLevel]`，不沿用前一天已领层数。
    客户端收到的 21812 直接喂给 `Form_TowerClimbSweep`，按层展示奖励。
      `mStageLevel2Reward` = "层->奖励列表"，允许多层。
      只发一层的奖会让玩家发现"我通了三层，只给一层"。

    同一天第二次调用**一律驳回**（判据是服务端天索引，不是客户端时间）。
    """
    c = climb()
    today = us.day_index()
    if int(c.get("lastRewardTime") or 0) == today:
        return {"ok": False, "reason": "今日已领（UTC 第 %d 天）" % today,
                "items": [], "levels": [], "maxLevel": int(c.get("maxLevel") or 0)}

    top = int(c.get("maxLevel") or 0)
    if top <= 0:
        return {"ok": False, "reason": "还没有通关任何层", "items": [], "levels": [],
                "maxLevel": 0}

    levels = list(range(1, top + 1))

    items = {}
    levels_got = []
    by_level = {}
    for lv in levels:
        got = daily_reward_of(lv)
        if not got:
            continue
        levels_got.append(lv)
        by_level[lv] = got
        for iid, num in got:
            items[iid] = items.get(iid, 0) + num
    if not items:
        return {"ok": False,
                "reason": "第 %s 层的 m_DailyReward 为空（或物品客户端都不认）"
                          % (levels[:3],),
                "items": [], "levels": [], "maxLevel": top}

    item_list = sorted(items.items())
    for iid, num in item_list:
        gamedata.add_item(int(iid), int(num))
    c["lastRewardTime"] = today
    c["lastRewardLevel"] = top
    import quest_progress
    quest_progress.record('tower_reward')
    us.mark()
    return {"ok": True, "reason": "", "items": item_list, "levels": levels_got,
            "byLevel": by_level,
            "maxLevel": top}


# ---------------------------------------------------------------- SC 构造
def sc_init_fields():
    """21802 的 12 个字段。`WOR_TOWER_RI=0` 时返回空（退回空包）。"""
    if mode() in ("0", "off", "none"):
        return {}
    c = climb()
    return {
        "vTowerClimbPlace": place_list(c) or None,
        "vTowerClimbTalent": talent_list(c) or None,
        "iLastRewardTime": reward_time_out(c),
        "iMaxStageLevel": level_out(c),
        "iFinishTotalTime": int(c.get("finishTotalTime") or 0),
        "iCompleteTime": int(c.get("completeTime") or 0),
        "iChallengeNum": challenge_remaining(c.get("challengeNum") or 0),
        "iLastRefreshTime": refresh_time(),
        "iResetNum": int(c.get("resetNum") or 0),
        "mTimeMaxStageLevel": time_map(c) or None,
        "iLastRewardStageLevel": int(c.get("lastRewardLevel") or 0),
        "iTotalGetTowerClimbTalent": int(c.get("totalTalent") or 0),
    }


def sc_init():
    return proto2.enc_wrap(OP_INIT_SC, sc_init_fields())


def sc_talent_levelup(level):
    """21804 只有一个 `iLevel`。失败时回**当前等级**，绝不回 0（见模块头 ⑥）。"""
    return proto2.enc_wrap(OP_TALENT_UP_SC, {"iLevel": int(level or 0)})


def sc_talent_reset(res):
    """21806 `{vBackItem(tag0, vec<CmdIDNum>), iTalentType(tag1)}`。"""
    back = [builders.item(i, n) for i, n in (res.get("back") or [])]
    return proto2.enc_wrap(OP_TALENT_RESET_SC, {
        "vBackItem": back or None,
        "iTalentType": int(res.get("type") or 0),
    })


def sc_setplace():
    """21808 是**空结构**（proto2 fields=0），真数据靠下一次 21801 带回去。"""
    return proto2.enc_wrap(OP_SETPLACE_SC, {})


def sc_rank():
    """21810：单人本地服，榜上只有自己一条，名次恒 1。

    元素 `CmdTowerClimbGlobalRankUnit` 的 11 个字段里，客户端
    `_HandlerMessage_TowerCLimb_GetGlobalRank` 只搬 stPlayer/sName/iHeadId/
    iHeadFrameId/sUnionName/sLastFinishInfo/bDeleteRoleFlag/iCountryId
    与 iMaxStageLevel；iFinishTime / iReportTime 用于"最近一次"排序展示。
    """
    c = climb()
    u = us.union()
    row = {
        "stPlayer": {"iZoneId": us.my_zone(), "iUid": us.my_uid()},
        "iMaxStageLevel": level_out(c),
        "iFinishTime": int(c.get("completeTime") or 0),
        "sName": us.my_name() or "玩家",
        "sUnionName": str(u.get("name") or ""),
        "bDeleteRoleFlag": 0,
        "iReportTime": us.now(),
        "iCountryId": int(us.my_zone() and 0 or 0),
    }
    return proto2.enc_wrap(OP_RANK_SC, {
        "vTowerClimbGlobalRank": [row],
        "iMyRank": 1,
    })


def sc_daily_reward(res):
    """21812 tag1 is map<uint, vector<CmdIDNum>>, verified from native Definition."""
    rows = {int(level): [builders.item(i, n) for i, n in pairs]
            for level, pairs in (res.get("byLevel") or {}).items() if pairs}
    return proto2.enc_wrap(OP_DAILY_SC, {"mStageLevel2Reward": rows or None})


# ---------------------------------------------------------------- 推送
def push_talent(tid, level):
    """20146 Cmd_Push_TowerClimb_Talent{iTalentId(tag0), iTalentLevel(tag1)}。"""
    return proto2.enc_wrap(PUSH_TALENT, {"iTalentId": int(tid),
                                         "iTalentLevel": int(level)})


def push_talent_item(num=None):
    """20153 Cmd_Push_TowerClimbTalentItem{**iNum(tag1)**}。

    ★ tag 是 **1**，不是 0（proto_all.json 实测）。这条字段表只有一个字段，
      写成 tag0 客户端 `_HandlerMessage_Push_TowerClimbTalentItem` 读 `iNum`
      就是 nil → 材料数字不变。这类"只有一个字段还跳号"的结构很容易手滑。
    """
    if num is None:
        num = talent_item_num()
    return proto2.enc_wrap(PUSH_TALENT_ITEM, {"iNum": int(num or 0)})


def push_challenge(num=None):
    """20156 converts the stored used counter to the native remaining count."""
    return proto2.enc_wrap(PUSH_CHALLENGE, {
        "iTowerClimbChallengeNum": challenge_remaining(num)})


def push_talent_total(num=None):
    """20176 Cmd_Push_TowerClimbTalentTotalNum{iTotalGetTowerClimbTalent(tag0)}。"""
    if num is None:
        num = int(climb().get("totalTalent") or 0)
    return proto2.enc_wrap(PUSH_TALENT_TOTAL, {"iTotalGetTowerClimbTalent": int(num or 0)})


def _mark_push(ctx, talents=None, item=None, challenge=None, total=None):
    """把"本回合要推什么"塞进 ctx，由 `pushes()` 统一消费。

    只记**事实**（哪些天赋动了、材料/次数/总点数现在是多少），不记"要不要推"：
    一次 10605 可能同时推进关卡与天赋，分开记会漏。
    """
    if not isinstance(ctx, dict):
        return
    slot = ctx.setdefault("tower_climb", {})
    if talents:
        slot.setdefault("talents", []).extend(int(t) for t in talents)
    if item is not None:
        slot["item"] = int(item)
    if challenge is not None:
        slot["challenge"] = int(challenge)
    if total is not None:
        slot["total"] = int(total)


# ---------------------------------------------------------------- handlers
def h_init(ctx):
    """21801 -> 21802：**全塔唯一入口**。12 个字段一次发全。"""
    body = sc_init()
    c = climb()
    _mark_push(ctx, item=talent_item_num(c))
    return (body, "TowerClimb_GetInit_SC(层%d/%d 挑战%d/%d 天赋%d个 材料%d 重置%d次 总天赋%d)"
            % (level_out(c), max_level(), int(c.get("challengeNum") or 0),
               daily_limit(), len(talent_list(c)), talent_item_num(c),
               int(c.get("resetNum") or 0), int(c.get("totalTalent") or 0)))


def h_talent_levelup(ctx):
    """21803 -> 21804：升天赋。失败也回当前等级（不回 0，见模块头 ⑥）。"""
    top = _top(ctx.get("cs"))
    tid = _int(top, 0, 0)
    tgt = _int(top, 1, 0)
    res = level_up_talent(tid, tgt)
    ctx["tower_climb_res"] = res
    _mark_push(ctx, item=talent_item_num())
    if not res.get("ok"):
        cur = talent_level(climb(), tid) if tid else 0
        return (sc_talent_levelup(cur),
                "TowerClimb_TalentLevelUp_SC(驳回: %s)" % res.get("reason"))
    _mark_push(ctx, talents=[tid], item=res.get("itemNum"))
    return (sc_talent_levelup(res["to"]),
            "TowerClimb_TalentLevelUp_SC(天赋%d %d->%d 耗%s 余材料%d)"
            % (tid, res["from"], res["to"], res.get("cost"), res.get("itemNum")))


def h_talent_reset(ctx):
    """21805 -> 21806：按类型重置天赋，退还材料。"""
    top = _top(ctx.get("cs"))
    typ = _int(top, 0, 0)
    res = reset_talent(typ)
    ctx["tower_climb_res"] = res
    if not res.get("ok"):
        return (sc_talent_reset({"type": typ, "back": []}),
                "TowerClimb_TalentReset_SC(驳回: %s)" % res.get("reason"))
    _mark_push(ctx, talents=res.get("talents") or [],
               item=talent_item_num())
    return (sc_talent_reset(res),
            "TowerClimb_TalentReset_SC(类型%d 清%d个天赋 退%s 第%d次重置 耗%s)"
            % (typ, len(res.get("talents") or []), res.get("back"),
               res.get("resetNum"), res.get("cost")))


def h_set_place(ctx):
    """21807 -> 21808：存编队。空 SC，数据靠下一次 21801 回传。

    ★ 元素是 `CmdBasicEmbattleData`（iHeroId/iFaceType/iPosX/iPosY），
      客户端 `SetTowerClimbBaseData` 用 `pairs()` 遍历后再 `AddHero(...)`。
      这里只做"存下来 + 去掉 0 字段"，不做合法性校验（编队合法性是战斗链的事）。
    """
    top = _top(ctx.get("cs"))
    rows = _vec_structs(top, 0, _EMBATTLE_FIELDS)
    c = climb()
    c["place"] = rows
    us.mark()
    _mark_push(ctx)
    return (sc_setplace(),
            "TowerClimb_SetPlace_SC(编队 %d 人: %s)"
            % (len(rows), [r.get("iHeroId") for r in rows]))


def h_rank(ctx):
    """21809 -> 21810：全球榜（单人服 = 自己一条 + 名次 1）。"""
    c = climb()
    return (sc_rank(), "TowerClimb_GetGlobalRank_SC(层%d 名次1)"
            % level_out(c))


def h_daily_reward(ctx):
    """21811 -> 21812：领每日奖励（同一天只发一次）。"""
    res = take_daily_reward()
    ctx["tower_climb_res"] = res
    if not res.get("ok"):
        return (proto2.enc_wrap(OP_DAILY_SC, {}),
                "TowerClimb_DrawDailyReward_SC(驳回: %s)" % res.get("reason"))
    _mark_push(ctx, item=talent_item_num())
    ctx["tower_climb"]["rewards"] = res.get("items") or []
    return (sc_daily_reward(res),
            "TowerClimb_DrawDailyReward_SC(层%s -> %d 种奖励 %s)"
            % (res.get("levels"), len(res.get("items") or []),
               res.get("items")))


def pushes(op, ctx):
    """post_push 转发：本回合产生的推送。**必须 ctx.pop 清账**（阶段487 教训）。

    ★ 为什么先 pop 再看 op：`ctx` 是**整条连接复用**的同一个 dict
      （见 handlers.post_push 的长注释）。若"不是塔的 op 就直接 return"，
      那么 10605 里 `on_stage_finish(ctx)` 塞进去的事件会一直留在 ctx 里，
      等某次 21801 才被冲出去 —— 而且会被后面的每一次 21803 反复重发。
      所以无论 op 是什么，这个键**一律先取走**。
    """
    out = []
    slot = None
    if isinstance(ctx, dict):
        slot = ctx.pop("tower_climb", None)
        ctx.pop("tower_climb_res", None)      # 只用于日志，不进推送
    if not slot:
        return out

    if slot.get("rewards"):
        out.extend(builders.reward_pushes(slot["rewards"]))

    printed = []
    for tid in (slot.get("talents") or []):
        lv = talent_level(climb(), tid)
        try:
            out.append((PUSH_TALENT, push_talent(tid, lv),
                        "Push_TowerClimb_Talent(%d->%d)" % (tid, lv)))
            printed.append((tid, lv))
        except Exception as e:  # noqa: BLE001
            print("[tower_climb] 推送 20146 失败(tid=%s): %r" % (tid, e))
    try:
        out.append((PUSH_TALENT_ITEM, push_talent_item(slot.get("item")),
                    "Push_TowerClimbTalentItem"))
    except Exception as e:  # noqa: BLE001
        print("[tower_climb] 推送 20153 失败: %r" % (e,))
    if slot.get("challenge") is not None:
        try:
            out.append((PUSH_CHALLENGE, push_challenge(slot.get("challenge")),
                        "Push_TowerClimbChallengeNum"))
        except Exception as e:  # noqa: BLE001
            print("[tower_climb] 推送 20156 失败: %r" % (e,))
    if slot.get("total") is not None:
        try:
            out.append((PUSH_TALENT_TOTAL, push_talent_total(slot.get("total")),
                        "Push_TowerClimbTalentTotalNum"))
        except Exception as e:  # noqa: BLE001
            print("[tower_climb] 推送 20176 失败: %r" % (e,))
    if printed:
        print("[tower_climb] 推天赋 %s（op=%s）" % (printed, op))
    return out


HANDLERS = {
    OP_INIT_CS: h_init,
    OP_TALENT_UP_CS: h_talent_levelup,
    OP_TALENT_RESET_CS: h_talent_reset,
    OP_SETPLACE_CS: h_set_place,
    OP_RANK_CS: h_rank,
    OP_DAILY_CS: h_daily_reward,
}


# ---------------------------------------------------------------- 自检
def _proto_fields(sc_id):
    """从 `_docs/proto_all.json` 取字段表（自检用它验证"字段名没自造"）。"""
    path = os.environ.get("WOR_PROTO_ALL", r"D:\Yx\WOR\_docs\proto_all.json")
    import io
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)[str(sc_id)]["fields"]


def _selftest():
    """用**临时存档**跑，绝不碰玩家真档（阶段478 的教训：自检写进真档）。

    四组断言（任务要求）：
      ① 21802 字节能被 sdp.parse_struct 完整解析，12 个字段 tag 与 proto_all 一致
      ② 每日奖励同一天第二次被驳回
      ③ 天赋升级扣材料，材料不足被驳回
      ④ pushes() 连调两次，第二次 0 条
    另加四组回归（都是本轮真实踩过的坑）：
      ⑤ on_stage_finish 只认"下一层"，重复/跳层都不动
      ⑥ 20802 的 map 键必须是 int（给 str 会在编码里抛）
      ⑦ 各 SC / 推送字节自洽
      ⑧ 落盘读回形状不变
    """
    import tempfile
    import state as _state
    import sdp
    import free_entry

    # ★ [阶段501] 切回**收费形态**：⑤「只认下一层」与「次数用光不推进」
    #   测的是收费/受限行为。免费形态的断言在 `_selftest_free501.py`。
    keep_env = free_entry.paid_mode()
    fails = []
    real = _state.SAVE_PATH
    real_inf = getattr(gamedata, "INF_ENABLED", False)
    tmp = tempfile.mkdtemp(prefix="s500_tc_")
    try:
        _state.SAVE_PATH = os.path.join(tmp, "save.json")
        gamedata._D = None
        # 无限资源会把「材料不足」这条断言直接废掉（item_count 恒 999999999），
        # 所以自检期间强制关掉，结束后恢复。
        gamedata.INF_ENABLED = False
        reload()

        # ---------------------------------------------------------- ① 21802
        print("① 21802 的 12 个字段（tag 全部来自 proto_all.json，不自造）")
        pa = _proto_fields(OP_INIT_SC)
        spec = proto2.sc_spec(OP_INIT_SC)["fields"]
        names_pa = [(f["name"], f["tag"]) for f in pa]
        names_p2 = [(f["name"], f["tag"]) for f in spec]
        print("   proto_all: %s" % names_pa)
        if names_pa != names_p2:
            fails.append("proto2.json 与 proto_all.json 的 21802 字段表不一致")
        if len(pa) != 12:
            fails.append("21802 字段数 %d != 12" % len(pa))

        # 造满 12 个字段的存档：领一次每日奖能让 tag2/tag10 非零，
        # 通一层能让 tag9 的 map 非空。
        c = climb()
        c["challengeNum"] = 2
        c["resetNum"] = 1
        c["finishTotalTime"] = 137
        c["completeTime"] = 1700000000
        c["totalTalent"] = 4
        c["lastRewardTime"] = us.day_index()
        c["lastRewardLevel"] = 2
        c["maxLevel"] = 2
        c["timeMaxLevel"] = {us.key(1): 61, us.key(2): 76}
        _set_talent_level(c, 10002, 2)
        c["place"] = [{"iHeroId": 50101, "iFaceType": 1, "iPosX": 3, "iPosY": 4}]
        us.mark()

        fields = sc_init_fields()
        missing = [n for n, _t in names_pa if n not in fields]
        print("   字段表 %d 个，缺 %s" % (len(fields), missing or "无"))
        if missing:
            fails.append("sc_init_fields 缺字段 %s" % missing)
        if len(fields) != 12:
            fails.append("sc_init_fields 只给了 %d 个字段" % len(fields))

        raw = sc_init()
        fs, used = sdp.parse_struct(raw)
        top = fs[0].value if (len(fs) == 1 and fs[0].typ == T_SBEG) else fs
        tags = sorted(f.tag for f in top)
        print("   编码 %dB 解析 %d/%d 实写 tag %s" % (len(raw), used, len(raw), tags))
        if used != len(raw):
            fails.append("21802 解析长度 %d/%d 不符" % (used, len(raw)))
        want_tags = sorted(t for _n, t in names_pa)
        if tags != want_tags:
            fails.append("21802 实写 tag %s != proto_all 的 %s" % (tags, want_tags))
        by_tag = {t: n for n, t in names_pa}
        for f in top:
            if f.tag not in by_tag:
                fails.append("21802 写出了 proto_all 里没有的 tag %d" % f.tag)
        # 抽两个值核对方向（写反了客户端会显示成 0 层）
        layer_node = [f for f in top if f.tag == 3]
        if not layer_node or int(layer_node[0].value) != level_out(c):
            fails.append("iMaxStageLevel 与存档不一致")
        nm = [f for f in top if f.tag == 9]
        if not nm:
            fails.append("mTimeMaxStageLevel 没写出来（map 丢了）")
        else:
            cnt, subs = nm[0].value
            print("   mTimeMaxStageLevel 是 map，cnt=%d 键值对 %d 个"
                  % (cnt, len(subs) // 2))
            if cnt != 2:
                fails.append("mTimeMaxStageLevel 元素数 %d != 2" % cnt)

        # ---------------------------------------------------------- ⑤ 关卡推进
        print()
        print("⑤ on_stage_finish 只认「下一层」")
        c["maxLevel"] = 0
        c["challengeNum"] = 0
        c["day"] = us.day_index()
        c["timeMaxLevel"] = {}
        # ★ 累计用时必须从 0 起算再断言**增量**。
        #   原来这里直接断言 `finishTotalTime == 42`，而 ① 为了凑满 12 个字段
        #   已经把它预置成 137 —— 于是 137+42=179 ≠ 42，红灯是**断言写错了**，
        #   不是实现没累加（`iFinishTotalTime` 的语义就是"累计"，不可能是 42）。
        c["finishTotalTime"] = 0
        us.mark()
        r1 = on_stage_finish(7001001, seconds=42)
        r2 = on_stage_finish(7001001, seconds=42)      # 重复
        r3 = on_stage_finish(7001005, seconds=10)      # 跳层
        r4 = on_stage_finish(1001003, seconds=10)      # 主线关，与塔无关
        print("   首层=%s 重复=%s 跳层=%s 主线=%s -> 进度 %s"
              % (r1, r2, r3, r4, climb().get("maxLevel")))
        if not r1:
            fails.append("首层通关没推进")
        if r2 or r3 or r4:
            fails.append("重复/跳层/非塔关卡被推进了")
        if int(climb().get("maxLevel") or 0) != 1:
            fails.append("推进后 maxLevel != 1")
        if int(climb().get("challengeNum") or 0) != 1:
            fails.append("通关没记挑战次数")
        if int(climb().get("finishTotalTime") or 0) != 42:
            fails.append("finishTotalTime 没累加")
        if time_map(climb()).get(1) != 42:
            fails.append("timeMaxLevel 没记该层用时")
        # 第二层再验一次「累加」而不是「覆盖」——这才是 iFinishTotalTime 的语义
        c["challengeNum"] = 0
        us.mark()
        on_stage_finish(7001002, seconds=30)
        total_now = int(climb().get("finishTotalTime") or 0)
        print("   再通第 2 层(30s) -> finishTotalTime=%d（必须是 42+30=72，不是 30）"
              % total_now)
        if total_now != 72:
            fails.append("finishTotalTime 是覆盖不是累加（%d）" % total_now)
        # 首通奖励真发了（不是只写状态）
        fr = first_reward_of(1)
        print("   首通奖励 %s（该层配置 %s）" % (fr, stage_rows()[1].get("m_FirstReward")))
        if fr and gamedata.item_count(fr[0][0]) <= 0:
            fails.append("首通奖励没进背包")

        print()
        print("⑤b 每日次数用光后不推进")
        c = climb()
        c["challengeNum"] = daily_limit()
        c["maxLevel"] = 2
        us.mark()
        blocked = on_stage_finish(7001003)
        print("   次数 %d/%d 时打第 3 层 -> %s（进度 %s）"
              % (daily_limit(), daily_limit(), blocked, climb().get("maxLevel")))
        if blocked:
            fails.append("次数用光还推进了")
        if int(climb().get("maxLevel") or 0) != 2:
            fails.append("被拦下却改了进度")

        print()
        print("⑤c 跨天重置只清次数，不动层进度")
        c["day"] = 0
        c["challengeNum"] = 2
        us.mark()
        changed = daily_reset()
        print("   重置=%s 次数=%s 进度=%s"
              % (changed, climb().get("challengeNum"), climb().get("maxLevel")))
        if not changed:
            fails.append("跨天没重置")
        if int(climb().get("challengeNum") or 0) != 0:
            fails.append("跨天没清挑战次数")
        if int(climb().get("maxLevel") or 0) != 2:
            fails.append("跨天动了层进度")

        # ---------------------------------------------------------- ② 每日奖励
        print()
        print("② 每日奖励：同一天第二次必须被驳回")
        c = climb()
        c["lastRewardTime"] = 0
        c["lastRewardLevel"] = 0
        us.mark()
        d1 = take_daily_reward()
        d2 = take_daily_reward()
        print("   第一次 ok=%s 层%s 道具 %s" % (d1.get("ok"), d1.get("levels"),
                                              d1.get("items")))
        print("   第二次 ok=%s reason=%s" % (d2.get("ok"), d2.get("reason")))
        if not d1.get("ok"):
            fails.append("第一次每日奖励领不到: %s" % d1.get("reason"))
        if d2.get("ok"):
            fails.append("同一天重复领每日奖励没被拦")
        if not d1.get("items"):
            fails.append("每日奖励给了空列表")
        # 奖励必须真进背包（不是只写 lastRewardTime）
        iid0, num0 = (d1.get("items") or [(0, 0)])[0]
        print("   道具 %d 当前持有 %d（本次发了 %d）" % (iid0, gamedata.item_count(iid0), num0))
        if gamedata.item_count(iid0) <= 0:
            fails.append("每日奖励没进背包")
        # 对外口径必须是秒，且领过今天之后必须大于今日刷新点
        out_t = reward_time_out(climb())
        print("   iLastRewardTime 下发=%d，今日刷新点=%d，存档天数=%d"
              % (out_t, refresh_time(), int(climb().get("lastRewardTime") or 0)))
        if out_t <= refresh_time():
            fails.append("iLastRewardTime 不晚于今日刷新点（客户端会判「没领过」）")
        if out_t < 1_700_000_000:
            fails.append("iLastRewardTime 不是 unix 秒（给成了天数？）")
        # 21812 字节
        sc12 = sc_daily_reward(d1)
        fs12, u12 = sdp.parse_struct(sc12)
        t12 = fs12[0].value if (len(fs12) == 1 and fs12[0].typ == T_SBEG) else fs12
        print("   21812 %dB 解析 %d/%d tag=%s"
              % (len(sc12), u12, len(sc12), sorted(f.tag for f in t12)))
        if u12 != len(sc12):
            fails.append("21812 解析不完整")
        if not [f for f in t12 if f.tag == 1]:
            fails.append("21812 没发 mStageLevel2Reward")

        print()
        print("②b 没通关任何层时领每日奖要被驳回")
        c = climb()
        c["lastRewardTime"] = 0
        c["maxLevel"] = 0
        c["lastRewardLevel"] = 0
        us.mark()
        d3 = take_daily_reward()
        print("   ok=%s reason=%s" % (d3.get("ok"), d3.get("reason")))
        if d3.get("ok"):
            fails.append("0 层还能领每日奖")
        # 把进度还原成 2 层，后面天赋用例要用
        c["maxLevel"] = 2
        c["timeMaxLevel"] = {us.key(1): 61, us.key(2): 76}
        us.mark()

        # ---------------------------------------------------------- ③ 天赋
        print()
        print("③ 天赋升级：扣材料；材料不足被驳回")
        iid = talent_item_id()
        print("   天赋材料 itemId=%d（CommonConfig.iTowerClimbTanlentItem）" % iid)
        if iid != 16:
            fails.append("天赋材料 id 不是配置里的 16")
        # ★ 必须挑「菜单表里有、类型 1、等级 ≥3」的天赋。
        #   原来用的是 10002 —— 它在 TowerClimbTalent 里有 1..3 级，
        #   但**不在 TowerClimbTalentMenu 里**（menu 只有 55 个 id，从 10003 起）。
        #   拿它当升级样本，等于先把一个客户端点不到的天赋升起来，
        #   再指望按类型重置能退货 —— 断言链条从一开始就不成立。
        #   现在：升级样本用 10010（type=1, 3 级, 80/100/120），
        #   并**单独**验一条「非菜单天赋必须被拦」。
        tid = 10010
        cap = talent_max_level(tid)
        ttype = talent_type_of(tid)
        print("   天赋 %d 类型=%d 上限 %d 级，每级消耗 %s"
              % (tid, ttype, cap, [talent_consume(tid, lv) for lv in range(1, cap + 1)]))
        if ttype != 1:
            fails.append("样本天赋 %d 不在菜单表/类型不是 1（表变了？）" % tid)
        if cap < 3:
            fails.append("样本天赋 %d 不足 3 级，跳级用例没意义" % tid)
        c = climb()
        c["talent"] = {}
        us.mark()
        # 清空材料再给足
        have = gamedata.item_count(iid)
        if have:
            gamedata.spend_item(iid, have)
        need_all = sum(num for lv in range(1, cap + 1)
                       for _i, num in talent_consume(tid, lv))
        gamedata.add_item(iid, need_all + 10)
        before = gamedata.item_count(iid)
        up = level_up_talent(tid, 1)
        after = gamedata.item_count(iid)
        print("   升 1 级 ok=%s %d->%d 材料 %d->%d（耗 %s）"
              % (up.get("ok"), up.get("from"), up.get("to"), before, after,
                 up.get("cost")))
        if not up.get("ok"):
            fails.append("天赋升级失败: %s" % up.get("reason"))
        if after >= before:
            fails.append("天赋升级没扣材料")
        if talent_level(climb(), tid) != 1:
            fails.append("天赋等级没写进存档")
        # 跳级：1 -> cap（中间每级的消耗都要累加）
        jump = level_up_talent(tid, cap)
        print("   跳级 1->%d ok=%s 耗 %s 余额 %d"
              % (cap, jump.get("ok"), jump.get("cost"), gamedata.item_count(iid)))
        if not jump.get("ok"):
            fails.append("天赋跳级失败: %s" % jump.get("reason"))
        if talent_level(climb(), tid) != cap:
            fails.append("跳级后等级不是 %d" % cap)
        # 超上限
        over = level_up_talent(tid, cap + 1)
        print("   超上限 ok=%s reason=%s" % (over.get("ok"), over.get("reason")))
        if over.get("ok"):
            fails.append("超过等级上限还被放行")

        print()
        print("③a 非菜单天赋（客户端点不到）必须被拦在入口")
        orphan_tid = 10002       # 在等级表里、不在菜单表里
        print("   天赋 %d 类型=%d（0 = 菜单表里没有）"
              % (orphan_tid, talent_type_of(orphan_tid)))
        if talent_type_of(orphan_tid) != 0:
            fails.append("10002 居然在菜单表里了（表变了，这条回归要重写）")
        gamedata.add_item(iid, 100)
        orph = level_up_talent(orphan_tid, 1)
        print("   升级 ok=%s reason=%s" % (orph.get("ok"), orph.get("reason")))
        if orph.get("ok"):
            fails.append("非菜单天赋被放行了（升了永远退不回来）")

        # 材料不足：清空材料后再升
        left = gamedata.item_count(iid)
        if left:
            gamedata.spend_item(iid, left)
        print("   清空材料后余额 %d" % gamedata.item_count(iid))
        poor = level_up_talent(10011, 1)     # 10011 类型1, 5级, 首级 200
        print("   材料不足 ok=%s reason=%s" % (poor.get("ok"), poor.get("reason")))
        if poor.get("ok"):
            fails.append("材料不足还能升级")
        if talent_level(climb(), 10011) != 0:
            fails.append("被驳回却改了天赋等级")
        # 21804 失败时回当前等级（不是 0）
        ctx_t = {"cs": sdp.w_sbeg(0) + sdp.w_pos(0, tid) +
                 sdp.w_pos(1, cap + 1) + sdp.w_send(0)}
        body04, lab04 = h_talent_levelup(ctx_t)
        print("   21804 驳回应答 -> %s" % lab04)
        fs04, u04 = sdp.parse_struct(body04)
        t04 = fs04[0].value if (len(fs04) == 1 and fs04[0].typ == T_SBEG) else fs04
        lv04 = [int(f.value) for f in t04 if f.tag == 0]
        print("   21804 回 iLevel=%s（必须是当前等级 %d，不能是 0）" % (lv04, cap))
        if u04 != len(body04):
            fails.append("21804 解析不完整")
        if not lv04 or lv04[0] != cap:
            fails.append("21804 失败时没回当前等级")

        print()
        print("③b 天赋重置：按**类型**清空并退还材料")
        # ★ 前置：上面 ③ 已经把 10010（type=1, 已到 cap 级）点亮。
        #   原来这里的写法是先 `level_up_talent(10002, 3)` 再造前置 ——
        #   而 10002 不在菜单表里，`reset_talent(1)` 永远筛不到它，
        #   于是「没有已点亮的天赋」→ 整条断言（退还/清空/vBackItem）全红。
        #   那是**测试前置错**：重置的语义就是"按菜单表的 m_TalentType 筛"，
        #   拿一个没有类型的 id 去撞，跟实现无关。现在前置用真正的 type=1 天赋。
        gamedata.add_item(iid, 500)
        inv_before = gamedata.item_count(iid)
        lv_before = talent_level(climb(), tid)
        invested = sum(num for lv in range(1, lv_before + 1)
                       for _i, num in talent_consume(tid, lv))
        # 重置要花金币（第 1 次 10000），确保够
        gamedata.add_currency(coin=200000, diamond=1000)
        coin_before = int(gamedata.currency().get("coin") or 0)
        reset_before = int(climb().get("resetNum") or 0)
        rr = reset_talent(1)
        inv_after = gamedata.item_count(iid)
        coin_after = int(gamedata.currency().get("coin") or 0)
        print("   重置前：天赋 %d 在 %d 级，投入材料 %d，背包 %d，金币 %d"
              % (tid, lv_before, invested, inv_before, coin_before))
        print("   重置 ok=%s 清 %s 退 %s 耗 %s"
              % (rr.get("ok"), rr.get("talents"), rr.get("back"), rr.get("cost")))
        print("   重置后：背包 %d（应 = %d + 退还），金币 %d（应 - 重置费）"
              % (inv_after, inv_before, coin_after))
        if not rr.get("ok"):
            fails.append("天赋重置失败: %s" % rr.get("reason"))
        if tid not in (rr.get("talents") or []):
            fails.append("重置没清掉 type=1 的 %d（清的是 %s）"
                         % (tid, rr.get("talents")))
        if talent_level(climb(), tid) != 0:
            fails.append("重置后天赋等级还在")
        # 退还量必须与投入量逐字相等（多退 = 刷材料，少退 = 吞材料）
        back_map = dict(rr.get("back") or [])
        print("   退还明细 %s（投入 %d 个 item %d）" % (back_map, invested, iid))
        if int(back_map.get(iid) or 0) != invested:
            fails.append("退还量 %s != 投入量 %d" % (back_map.get(iid), invested))
        if inv_after != inv_before + invested:
            fails.append("背包增量 %d != 退还量 %d" % (inv_after - inv_before, invested))
        if coin_after >= coin_before:
            fails.append("重置没扣费（金币 %d -> %d）" % (coin_before, coin_after))
        if int(climb().get("resetNum") or 0) != reset_before + 1:
            # ★ 断言增量而不是绝对值：① 为了凑满 21802 的 tag8 已经把 resetNum
            #   预置成 1 了，绝对值断言（==1）必然红 —— 那是断言口径写错。
            fails.append("resetNum 没 +1（%d -> %d）"
                         % (reset_before, int(climb().get("resetNum") or 0)))
        # 21806 必须把退还的道具发出去（客户端拿它画结算框）
        sc06 = sc_talent_reset(rr)
        fs06, u06 = sdp.parse_struct(sc06)
        t06 = fs06[0].value if (len(fs06) == 1 and fs06[0].typ == T_SBEG) else fs06
        print("   21806 %dB 解析 %d/%d tag=%s"
              % (len(sc06), u06, len(sc06), sorted(f.tag for f in t06)))
        if u06 != len(sc06):
            fails.append("21806 解析不完整")
        back_node = [f for f in t06 if f.tag == 0]
        if not back_node:
            fails.append("21806 没发 vBackItem")
        else:
            cnt06, subs06 = back_node[0].value
            print("   vBackItem 是 vec，%d 个元素" % cnt06)
            if cnt06 < 1:
                fails.append("21806 的 vBackItem 是空容器")
        # 清空之后同一个类型再重置必须被拒（不是"重置成功但什么也没发生"）
        rr2 = reset_talent(1)
        print("   再重置一次 ok=%s reason=%s" % (rr2.get("ok"), rr2.get("reason")))
        if rr2.get("ok"):
            fails.append("没有已点亮天赋还允许重置（会白扣费）")

        print()
        print("③c 重置费用按次数递增（TowerClimbTalentResetConsume 6 段）")
        costs = [reset_consume(i) for i in range(0, 7)]
        print("   第 1..7 次：%s" % [c[0] if c else None for c in costs])
        if costs[0] != [(1, 10000)] or costs[3] != [(4, 30)]:
            fails.append("重置消耗与配置不符: %s" % costs[:4])
        if costs[6] != costs[5]:
            fails.append("重置消耗越界后应停在最后一段（不能免费）")

        print()
        print("③d 重置费不够时必须拒绝，且**不退材料**")
        # 造一个 type=2 的天赋（40011，50 级，首级 250）
        gamedata.add_item(iid, 300)
        up2 = level_up_talent(40011, 1)
        print("   点 type=2 天赋 40011 -> %s（耗 %s）" % (up2.get("ok"), up2.get("cost")))
        if not up2.get("ok"):
            fails.append("type=2 天赋升级失败: %s" % up2.get("reason"))
        inv_mid = gamedata.item_count(iid)
        # 把两种重置费都清空（第 2 次要 30000 金币）
        cur = gamedata.currency()
        if int(cur.get("coin") or 0):
            gamedata.spend_currency(coin=int(cur.get("coin") or 0))
        poor_reset = reset_talent(2)
        print("   金币 0 时重置 type=2 ok=%s reason=%s 背包 %d->%d"
              % (poor_reset.get("ok"), poor_reset.get("reason"), inv_mid,
                 gamedata.item_count(iid)))
        if poor_reset.get("ok"):
            fails.append("重置费不够还放行")
        if gamedata.item_count(iid) != inv_mid:
            fails.append("重置被拒却动了材料（可无限刷）")
        if talent_level(climb(), 40011) != 1:
            fails.append("重置被拒却把天赋清了")

        # ---------------------------------------------------------- ⑥ map 键
        print()
        print("⑥ mTimeMaxStageLevel 的键必须是 int（给 str 会在编码里抛）")
        try:
            bad = proto2.enc_wrap(OP_INIT_SC, {"mTimeMaxStageLevel": {"12": 5}})
            print("   给 str 键竟然编码成功 %dB（proto2 容忍了，但语义仍按 int 处理）"
                  % len(bad))
        except Exception as e:  # noqa: BLE001
            print("   给 str 键抛了 %r -> 所以 time_map() 里必须 int() 回题" % (e,))
        mp = time_map({"timeMaxLevel": {"1": 61, "2": 76, "bad": 3}})
        print("   time_map 结果 %s（str 键 -> int，坏键丢弃）" % mp)
        if mp != {1: 61, 2: 76}:
            fails.append("time_map 没把 str 键转回 int")

        # ---------------------------------------------------------- ⑦ 各字节
        print()
        print("⑦ 其余 SC / 推送字节自洽")
        c = climb()
        c["place"] = [{"iHeroId": 50101, "iFaceType": 1, "iPosX": 3, "iPosY": 4}]
        c["challengeNum"] = 2
        c["totalTalent"] = 7
        us.mark()
        blobs = [
            ("21802", sc_init()),
            ("21804", sc_talent_levelup(3)),
            ("21806", sc_talent_reset({"type": 1, "back": [(16, 3)]})),
            ("21808", sc_setplace()),
            ("21810", sc_rank()),
            ("21812", sc_daily_reward({"byLevel": {1: [(16, 1), (13003, 1)]}})),
            ("20146", push_talent(10002, 3)),
            ("20153", push_talent_item(9)),
            ("20156", push_challenge(2)),
            ("20176", push_talent_total(7)),
        ]
        for name, blob in blobs:
            fs7, u7 = sdp.parse_struct(blob)
            ok = (u7 == len(blob))
            print("   %-6s %3dB 解析 %d/%d %s" % (name, len(blob), u7, len(blob),
                                                "OK" if ok else "!!"))
            if not ok:
                fails.append("%s 解析不完整" % name)
        # 20153 的字段 tag 必须是 1
        p53 = push_talent_item(9)
        fs53, _ = sdp.parse_struct(p53)
        t53 = fs53[0].value if (len(fs53) == 1 and fs53[0].typ == T_SBEG) else fs53
        t53_tags = sorted(f.tag for f in t53)
        print("   20153 顶层 tag %s（必须是 [1]，写成 0 客户端读 iNum 就是 nil）"
              % t53_tags)
        if t53_tags != [1]:
            fails.append("20153 的 tag 不是 1")

        # ---------------------------------------------------------- ④ pushes 幂等
        print()
        print("④ pushes() 连调两次，第二次必须 0 条（阶段487 的累积 bug）")
        # ★ 这里原来用 10002 + 目标等级 2，而 10002 上一段已经升到 3 级 ——
        #   于是 h_talent_levelup 走的是**驳回**分支，驳回分支不塞推送（正确行为：
        #   没有状态变化就不该推包），`pushes` 自然 0 条 ⇒ 红灯。
        #   那是**用例拿错了对象**：要验"推送能产出且只产出一次"，
        #   必须先让这一步真的成功。改用 type=1 的 10010（③b 重置后已归 0）。
        pushtid = 10010
        lv_now = talent_level(climb(), pushtid)
        need = sum(num for lv in range(lv_now + 1, lv_now + 2)
                   for _i, num in talent_consume(pushtid, lv))
        gamedata.add_item(iid, need + 5)
        print("   推送用例：天赋 %d 当前 %d 级，补 %d 个材料（余 %d）"
              % (pushtid, lv_now, need, gamedata.item_count(iid)))
        ctx = {"cs": sdp.w_sbeg(0) + sdp.w_pos(0, pushtid) +
               sdp.w_pos(1, lv_now + 1) + sdp.w_send(0)}
        body, lab = h_talent_levelup(ctx)
        print("   h_talent_levelup -> %s" % lab)
        if talent_level(climb(), pushtid) <= lv_now:
            fails.append("推送用例的升级没生效（%d 级）" % lv_now)
        out = pushes(OP_TALENT_UP_CS, ctx)
        print("   pushes 第 1 次 -> %d 条 %s" % (len(out), [o[0] for o in out]))
        if not out:
            fails.append("pushes 第一次没产出")
        if PUSH_TALENT not in [o[0] for o in out]:
            fails.append("pushes 没发 20146（天赋变化必须推）")
        out2 = pushes(OP_TALENT_UP_CS, ctx)
        print("   pushes 第 2 次 -> %d 条（必须 0）" % len(out2))
        if out2:
            fails.append("pushes 没清账（会累积重发）")
        # 换一个完全无关的 op 也要 0 条（跨 op 不许漏）
        out3 = pushes(10605, ctx)
        if out3:
            fails.append("无关 op 还吐了 %d 条" % len(out3))
        for _op, _body, _lab in out:
            _fs, _u = sdp.parse_struct(_body)
            if _u != len(_body):
                fails.append("%s 推送解析不完整" % _lab)

        print()
        print("④a 驳回路径只同步真实余额，不改变天赋或发奖")
        gamedata.spend_item(iid, gamedata.item_count(iid))
        rejected_level = talent_level(climb(), pushtid)
        ctx_r = {"cs": sdp.w_sbeg(0) + sdp.w_pos(0, pushtid) +
                 sdp.w_pos(1, talent_max_level(pushtid) + 1) + sdp.w_send(0)}
        _b, lab_r = h_talent_levelup(ctx_r)
        rej = pushes(OP_TALENT_UP_CS, ctx_r)
        print("   %s -> 推送 %d 条（只允许 20153）" % (lab_r, len(rej)))
        if [op for op, _body, _label in rej] != [PUSH_TALENT_ITEM]:
            fails.append("驳回路径没有只同步余额")
        if gamedata.item_count(iid) != 0 or talent_level(climb(), pushtid) != rejected_level:
            fails.append("驳回路径改变了余额或天赋")
        if pushes(OP_TALENT_UP_CS, ctx_r):
            fails.append("驳回路径余额同步没有清账")

        print()
        print("④b on_stage_finish(ctx) 的事件能被 pushes 接走")
        c = climb()
        c["maxLevel"] = 2
        c["challengeNum"] = 0
        c["day"] = us.day_index()
        us.mark()
        ctx2 = {"cs": b""}
        advanced = on_stage_finish(7001003, seconds=30, ctx=ctx2)
        ev = pushes(10605, ctx2)
        print("   推进=%s 推送 %d 条 %s" % (advanced, len(ev), [o[0] for o in ev]))
        if not advanced:
            fails.append("带 ctx 的通关没推进")
        if not ev:
            fails.append("通关事件没转成推送")
        if pushes(10605, ctx2):
            fails.append("通关推送没清账")

        # ---------------------------------------------------------- ⑧ 落盘
        print()
        print("⑧ 落盘 -> 读回：形状与关键值不变")
        us.save()
        fp1 = us.fingerprint()
        gamedata._D = None
        c2 = us.tower()["climb"]
        fp2 = us.fingerprint()
        print("   指纹 %s -> %s" % (fp1, fp2))
        print("   maxLevel=%s challengeNum=%s talent=%s"
              % (c2.get("maxLevel"), c2.get("challengeNum"), c2.get("talent")))
        if fp1 != fp2:
            fails.append("落盘读回指纹变了")
        if int(c2.get("maxLevel") or 0) < 1:
            fails.append("maxLevel 没持久化")
        if not isinstance(c2.get("talent"), dict):
            fails.append("talent 不是 dict")
        # 读回后的 iMaxStageLevel 仍要有值
        raw2 = sc_init()
        fs8, u8 = sdp.parse_struct(raw2)
        if u8 != len(raw2):
            fails.append("读回后 21802 解析不完整")

        print()
        print("⑨ 真档未被触碰")
        print("   真档路径 %s" % real)
        print("   本轮全部读写都在 %s" % tmp)
    finally:
        gamedata.INF_ENABLED = real_inf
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
