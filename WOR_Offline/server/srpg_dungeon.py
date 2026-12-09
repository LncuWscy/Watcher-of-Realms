# -*- coding: utf-8 -*-
"""阶段500 · **SRPG 秘境（SRPG/Mutual）** 协议层 + 引擎（T8）。

2026-11-10 entry repair: the historical minimal-mode notes below describe
the previous implementation. Init/choose now send one selected copy per type,
its own containers/actors/events, and native varint-encoded float positions.
srpg_world owns the layout graph and persistent per-copy positions/rolls.

=================================================================
【客户原话】「挑战要塞里面的」（Form_CampsiteChallenge 的 OnSRPGClicked /
  OnFinalSRPGClicked 两个入口）
【客户端真值】`SRPGCopy` 8 行，3 种 CopyType：
    1 = Difficult（困难，101/104/102/103 + 新手 1001/1002，每周重置）
    2 = Final    （终局，2001，含 Boss 排行）
    3 = SpecialRole（特殊，3001，悟空活动那类）
  枚举来自客户端常量表 `MTTD.SRPGCopyType`（模块 51，已反汇编确认：
    Difficult=1 / Final=2 / SpecialRole=3）。

=================================================================
【为什么以前什么都看不到 —— 一条链三个断点】
  ① `22401 GetInit_CS` 只回 `70 80`（空对象）
     ⇒ `m_vCopyTypes` 为空 ⇒ `Form_SRPGCopyChoose` 的副本列表是空的
     ⇒ 面板打开即退。
     证据：`_docs/play.log` 里 op=22401 → `Cmd_SRPG_GetInit_SC(22402,2B)`。
  ② 就算列表有，`m_vFinishCopy` / `m_vFirstClearId` 从没发过
     ⇒ `CS_SRPGLuaExchanger.TryGetFinishCopy(id)` 恒 false
     ⇒ `CheckCopyProgressRedPoint` / `CheckCanGetReward` 恒 false
     ⇒ 全绿点不亮、首通按钮永远「未达到」。
  ③ `22409 DrawFirstFinishReward_CS`（领首通）没有 handler ⇒ 空 SC
     ⇒ 领了等于没领。

  本模块把 ①~③ 全接上，并把「选副本 / 首通 / 扫荡 / 坐骑 / 终局排行」做成闭环。

=================================================================
【客户端怎么读 —— 反汇编得到的确切契约（不是猜的）】
  来源模块（_docs/lua_dec.bin，4179 chunk）：
    51   MTTD 常量表             —— SRPGCopyType / FunctionUnLockCond / ESRPGMutualType
    621  GameScripts/SRPG/SRPGMutualManager.lua —— 全部数据读取与发包
    2281 sdplua/ProtoGameStructs —— 22401~22420 的 struct 定义（字段名真值）
    3286 UI/Form_SRPGBattleEntry.lua
    3294 UI/Form_SRPGReward.lua
    3607 GameScripts/UI/SRPG/Form_SRPGSweep.lua —— 扫荡回包读取

  ① `MTTD.SRPGCopyType`（模块 51，pc 4082..4090）
         Difficult=1  Final=2  SpecialRole=3
     ⇒ 22402 的 `vCopyTypes[].iCopyType` 只能是这三个值。

  ② `MTTD.FunctionUnLockCond`（模块 51，pc 4102..）
         StageId=0  RoleLevel=1  QuestId=2  GuideId=3
     ⇒ `SRPGCopy.m_UnlockCondition` 的 `"0,1008005"` 前半段 0 = **StageId 条件**，
       后半段是关卡 id。判定闭包见 `SRPGMutualManager#80`：
           if type(v) ~= "string" then return false end
           for conditionType, conditionContent in pairs(split(v, ";") → map) do
               if conditionType == StageId then
                   if mtStageData:GetScoreByStageId(conditionContent) <= 0 then return false end
               elseif RoleLevel then if playerLevel < content then return false end
               elseif QuestId    then ...
               elseif GuideId    then ...
           end
           return bDefaultValue
     ⇒ **`"0,1008005"` 与 `""` 的语义完全不同**：空串 = 无限制（返回默认 true），
       非空 = 必须满足。这一点极易写反 —— 写反就是「所有副本一进来就全解锁」。

  ③ `MTTD.ESRPGMutualType`（模块 51，pc 3978..）
         Fight=1  Pickup=2  ExtensionSelect=3  TimeLine=4  Teleportation=5
     ⇒ `SRPGEvent.m_MutualType` 是 `[类型id, 互动物id]` 两段式，
       `22403 EventTrigger` 的交互奖励要按这个类型去对应表取：
           2 -> SRPGMutualPickUp.m_Rewards
           4 -> SRPGMutualTimeline.m_FinishReward
       取不到就给空（**绝不瞎发道具**）。

  ④ `SRPGMutualManager#43 _OnSRPGInit`（L497）
         只做四件事：置 m_IsInitialized=true / 清两个奖励缓存 / 广播 SRPG_InitSuccess
     ⇒ **它自己不解析任何字段**。真正的字段落盘在 C# 侧 `CS_SRPGManager.GetDataManager()`，
       所以「字段名写错就静默不刷」的风险全在 proto 层 —— 这正是本模块
       严格按 proto_all.json / proto2.json 取名的原因。

  ⑤ `SRPGMutualManager#61 SendMessage_DrawFirstFinishReward` 传的是 **`m_CopyID`**
     （3294 Form_SRPGReward#6：`tData.m_cfg.m_CopyID`）
     ⇒ `22409 CS` 的 tag1 `iCopyId` 是**副本 id（101/104/102/103）**，
       **不是** `SRPGFirstClear.m_FirstClearID`。
       这是本模块最容易搞错的一处：首通奖励表按 `m_CopyID` 挂 3 条（6/11/16 号关卡），
       所以「一个副本的首通」= 该 copyId 下全部 FirstClear 行的合并奖励。
       交叉验证：SRPGCopy 里 101 的 `m_FirstClearRewards`
       `"35139,1;35140,1;37,1;8,2;18,500;"` 恰好等于 SRPGFirstClear 里
       copyId=101 的 3 行（35139,1;35140,1;37,1;8,1+8,1;18,200+18,300）合并 —— 两处一致，
       说明「按 copyId 合并」是策划的原始口径。

  ⑥ `#99 SendMessage_SRPG_Sweep_CS` → `3607 Form_SRPGSweep#9 _OnSweepSuccess`
         `vShowReward` 逐条过滤后进 `m_Rewards`（**展示**列表）
         `vReward` 整表塞给 `m_ShowRewards`（**真正入包**的展示）
     ⇒ 22420 的两个容器分工明确：`vShowReward` 给 UI 滚动条，`vReward` 给结算弹窗。
       两个都给同一份清单即可（客户端自己会按 `iParam` 过滤掉「隐藏道具」）。

=================================================================
【★★ 三个致命坑（本模块为了绕开它们做的取舍，都有证据）★★】

  坑 A：`CmdSRPGPosition` 的四个分量在 proto2.json 里是 `tc='11'`
        （`iPositionX/Y/Z`、`iRotation`），而 proto2 的 `_enc_fields` 对
        「非 T: / vec: / map:」的 tc **一律走 `_enc_num`（整数 varint）**。
        客户端 C# 侧这四个字段是 **float**。写进去 = 类型码不匹配 ⇒
        整包字段错位 ⇒ 客户端 unpack 抛异常 ⇒ **卡登录**。
        ⇒ 本模块**一处都不写 `stPosition`**（22402 的 `stPlayerInfo`、
          20198 `PositionUpdate` 全部省略）。字段省略在 SDP 里是合法的
          （proto2 的默认规则：空/零值整个不写），客户端读到 nil 只是「没有位置」，
          不会崩。代价：SRPG 局内定位功能本轮不开放。

  坑 B：`SRPGContainer` 表**没有 `m_CopyID` 列**（32 行，列名只有
        m_ContainerID/Sort/SceneName/...）。`SRPGActorDynamic` 与
        `SRPGPointPosition` 也只有 `m_ContainerID`，没有副本归属。
        ⇒ 「某个副本该发哪些容器/角色/事件」**在配置层面没有依据**。
          瞎发 = 客户端 `TryGetCopyByTypeID` 拿到的 tData 里挂着别人的容器，
          进战斗场景时资源对不上（阶段485 同类事故）。
        ⇒ 默认模式（minimal）**容器/角色/事件一律不发**（字段整个省略）。
          面板列表、首通、扫荡、坐骑、排行全部不依赖它们，功能完整。
          `WOR_SRPG_CONTENT=full` 才会把 32 个容器全量发出去（仅用于实机试水）。

  坑 C：`SRPGCopy.m_RewardShow` 形如 `"6056,0;4,0;14002,0;..."` —— 第二段
        **全是 0**。它不是奖励数量，是「展示图标的排序/角标」。
        拿它当奖励发 = 发 0 个道具（客户端显示空奖励）。
        ⇒ 本模块**绝不从 `m_RewardShow` 取奖励**。
          真奖励来源只有两张表：`SRPGCopy.m_FirstClearRewards`（首通）
          与 `SRPGMutualPickUp.m_Rewards` / `SRPGMutualTimeline.m_FinishReward`（局内事件）。
        另注：`Stage.m_DropGroupId` 对 SRPG 关卡（4109xxx/4209xxx/…）**恒为空**
              （实测 `cfg469.stage_rewards(4109006)` 的 drop_group_items = []），
              所以走「关卡掉落表」这条路也是死路 —— 这就是本模块不碰 cfg469 的原因。

=================================================================
【服务端数据模型（存档见 union_state.srpg）】
    copyType                  当前选中的副本类型（1/2/3）
    copyId                    当前选中的副本 id
    mountId                   当前副本类型下选中的坐骑
    finishCopy      [copyId]  已通关的副本（**前置判定与红点全靠它**）
    hasDrawRewardCopy  [copyId]  已领过「副本奖励」的副本
    firstClearId    [copyId]  已达成首通的副本（= SRPGFirstClear 按 copyId 合并后的口径）
    hasDrawRewardFirstClear [copyId]  已领过首通奖励的副本
    unlockMountId   [mountId] 已解锁的坐骑
    containers/actors/events  局内快照（默认空，见坑 B）
    copyItem / copyBuff       局内拾取与 buff

  本模块**额外写两个键**（`_deep_fill` 对 dict 是「以 cur 为基础补缺」，
  所以未知键会被原样保留，见 union_state._deep_fill）：
    weekIndex                 上次做周重置的周序号
    dayIndex                  上次做日重置的天序号

=================================================================
【开关】
    WOR_SRPG_CONTENT=minimal（默认）容器/角色/事件不发，只走面板闭环
    WOR_SRPG_CONTENT=full          把 SRPGContainer 32 行 + SRPGActor 全量发出（实机试水用）
    WOR_SRPG_IGNORE_UNLOCK=1       跳过 m_UnlockCondition 的 StageId 关卡条件
                                   （**不跳过** m_PreposeCopy 前置副本条件 —— 那是业务规则）
    WOR_SRPG_SWEEP_REWARD=firstclear（默认）扫荡产出取该副本的 m_FirstClearRewards
    WOR_SRPG_SWEEP_REWARD=none     扫荡只回空奖励（验证「能不能点」用）

自检：python srpg_dungeon.py
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import builders
import gamedata
import proto2
import union_cfg
import union_state as us
import srpg_world
import srpg_runtime
from sdp import T_POS, T_SBEG, T_F32, parse_struct

sys.stdout.reconfigure(encoding="utf-8")

# ---------------------------------------------------------------- op 表
# CS -> SC 全部 +1（阶段336 实测 46/46 命中；本族 10 对已逐条核对 proto_all）
OP_INIT_CS, OP_INIT_SC = 22401, 22402
OP_EVENT_CS, OP_EVENT_SC = 22403, 22404
OP_POS_CS, OP_POS_SC = 22405, 22406
OP_CHOOSE_CS, OP_CHOOSE_SC = 22407, 22408
OP_FIRSTREWARD_CS, OP_FIRSTREWARD_SC = 22409, 22410
OP_COPYREWARD_CS, OP_COPYREWARD_SC = 22411, 22412
OP_MOUNT_CS, OP_MOUNT_SC = 22413, 22414
OP_TRIGGER_CS, OP_TRIGGER_SC = 22415, 22416
OP_RANK_CS, OP_RANK_SC = 22417, 22418
OP_SWEEP_CS, OP_SWEEP_SC = 22419, 22420

# 推送（20189~20217 一族 + 20307）。名字与 proto_all.json 的 Cmd_Push_SRPG_* 一一对应。
PUSH_EVENT_ADD = 20189          # Cmd_Push_SRPG_EventAdd      {vEvent}
PUSH_EVENT_DEL = 20190          # Cmd_Push_SRPG_EventDel      {vEventUid}
PUSH_ACTOR_ADD = 20191          # Cmd_Push_SRPG_ActorAdd      {vActor}
PUSH_ACTOR_UPDATE = 20192       # Cmd_Push_SRPG_ActorUpdate   {stActor}
PUSH_ACTOR_DEL = 20193          # Cmd_Push_SRPG_ActorDel      {iActorUid}
PUSH_CONTAINER_ADD = 20194      # Cmd_Push_SRPG_ContainerAdd  {vContainer}
PUSH_CONTAINER_UPDATE = 20195   # Cmd_Push_SRPG_ContainerUpdate {stContainer}
PUSH_COPY_RESET = 20196         # Cmd_Push_SRPG_CopyReset     {iCopyType, iResetType}
PUSH_CHOOSE = 20197             # Cmd_Push_SRPG_ChooseCopy    （结构与 22402 同为 11 字段）
PUSH_POSITION = 20198           # Cmd_Push_SRPG_PositionUpdate {stPosition}  ← 坑 A，不发
PUSH_COPY_BUFF = 20199          # Cmd_Push_SRPG_CopyBuffUpdate {iCopyType,iCopyId,mBuff}
PUSH_FINISH = 20201             # Cmd_Push_SRPG_FinishCopyUpdate {vFinishCopy}
PUSH_COPY_ITEM = 20203          # Cmd_Push_SRPG_CopyItemUpdate {iCopyType,iCopyId,vGetItem,vDrawedItem}
PUSH_FIRSTCLEAR = 20216         # Cmd_Push_SRPG_FirstClearIdUpdate {vFirstClearId}
PUSH_UNLOCKMOUNT = 20217        # Cmd_Push_SRPG_UnlockMountIdUpdate {vUnlockMountId}
PUSH_ACTORBASE = 20307          # Cmd_Push_SRPG_UpdateActorBase {uiActorBaseId, stActorBaseData}

# 客户端常量表 MTTD.SRPGCopyType（模块 51 反汇编，见模块头 ①）
TYPE_DIFFICULT = 1
TYPE_FINAL = 2
TYPE_SPECIALROLE = 3

# MTTD.FunctionUnLockCond（模块 51 反汇编，见模块头 ②）
COND_STAGE_ID = 0
COND_ROLE_LEVEL = 1
COND_QUEST_ID = 2
COND_GUIDE_ID = 3

# MTTD.ESRPGMutualType（模块 51 反汇编，见模块头 ③）
MUTUAL_FIGHT = 1
MUTUAL_PICKUP = 2
MUTUAL_EXTENSION = 3
MUTUAL_TIMELINE = 4
MUTUAL_TELEPORT = 5

# 22402 的 11 个字段（与 _docs/proto_all.json 逐条对齐；self-test 会再核一遍）
INIT_FIELDS = (
    ("vCopys", 3, "vec:CmdSRPGCopy"),
    ("vContainers", 4, "vec:CmdSRPGContainer"),
    ("vActors", 5, "vec:CmdSRPGActor"),
    ("vEvents", 6, "vec:CmdSRPGEvent"),
    ("vFinishCopy", 7, "vec:8"),
    ("vHasDrawRewardCopy", 8, "vec:8"),
    ("vCopyTypes", 9, "vec:CmdSRPGCopyType"),
    ("vFirstClearId", 10, "vec:8"),
    ("vHasDrawRewardFirstClearId", 11, "vec:8"),
    ("vUnlockMountId", 12, "vec:8"),
    ("mActorBaseData", 13, "map:8,CmdSRPGActorBaseData"),
)


def content_mode():
    return os.environ.get("WOR_SRPG_CONTENT", "minimal").strip().lower()


def ignore_unlock():
    v = os.environ.get("WOR_SRPG_IGNORE_UNLOCK", "0").strip().lower()
    return v in ("1", "true", "yes", "on")


def sweep_mode():
    return os.environ.get("WOR_SRPG_SWEEP_REWARD", "firstclear").strip().lower()


# ---------------------------------------------------------------- CS 解析
def _top(cs):
    """CS 字节 -> 顶层字段列表。空/坏包返回 []。"""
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
            if f.typ == T_POS:
                return int(f.value)
            try:
                return int(f.value)
            except (TypeError, ValueError):
                return default
    return default


# ---------------------------------------------------------------- 配置层
def copy_rows():
    """`SRPGCopy` 8 行 -> [(m_CopyTypeID, m_CopyID, row)]，按 m_Sort 升序稳定排序。

    ★ 主键是 **两列**（`keycols=2`，见表 meta：`['int','int']`）：
      `(m_CopyTypeID, m_CopyID)`。用 `union_cfg.by_key` 会把这 8 行压成 3 行 ——
      这就是为什么这里手写复合键（与 `union_cfg.two_heads_reward` 同款处理）。
    """
    out = []
    for d in union_cfg.dicts("SRPGCopy"):
        ct = union_cfg._int(d.get("m_CopyTypeID"))
        cid = union_cfg._int(d.get("m_CopyID"))
        if not ct or not cid:
            continue
        out.append((ct, cid, d))
    out.sort(key=lambda x: (union_cfg._int(x[2].get("m_Sort"), 0), x[1]))
    return out


def copy_cfg(copy_id=None, copy_type=None):
    """按 (copyType, copyId) 或仅 copyId 找回配置行。找不到返回 {}。"""
    rows = copy_rows()
    if copy_id not in (None, 0):
        for ct, cid, d in rows:
            if cid == int(copy_id) and (copy_type in (None, 0) or ct == int(copy_type)):
                return d
        return {}
    if copy_type not in (None, 0):
        for ct, cid, d in rows:
            if ct == int(copy_type):
                return d
    return {}


def copies_of_type(copy_type):
    ct = int(copy_type or 0)
    return [d for (t, _cid, d) in copy_rows() if t == ct]


def copy_type_rows():
    """`SRPGCopyType` 3 行 -> {m_CopyTypeID: row}（主键单列）。"""
    out = {}
    for d in union_cfg.dicts("SRPGCopyType"):
        ct = union_cfg._int(d.get("m_CopyTypeID"))
        if ct:
            out[ct] = d
    return out


def type_cfg(copy_type):
    return copy_type_rows().get(int(copy_type or 0)) or {}


def mount_rows():
    """`SRPGMount` 6 行 -> {m_MountID: row}。"""
    return union_cfg.by_key("SRPGMount", "m_MountID")


def can_choose_mounts(copy_type):
    """该副本类型可选的坐骑 id 列表（`SRPGCopyType.m_CanChooseMount`，int[]）。"""
    return union_cfg.split_ints(type_cfg(copy_type).get("m_CanChooseMount"))


def first_clear_rewards(copy_id):
    """某副本的首通奖励 -> [(itemId, num)]。

    两个来源，**先取配置汇总列，再退回明细表合并**：
      ① `SRPGCopy.m_FirstClearRewards` —— 分号串 `"35139,1;35140,1;..."`
      ② `SRPGFirstClear` 里 `m_CopyID == copy_id` 的各行 `m_Reward` 合并
    两者实测一致（见模块头 ⑤ 的交叉验证），任一可用即可。
    """
    d = copy_cfg(copy_id)
    pairs = union_cfg.split_pairs(d.get("m_FirstClearRewards"))
    if pairs:
        return pairs
    agg = {}
    order = []
    for row in union_cfg.dicts("SRPGFirstClear"):
        if union_cfg._int(row.get("m_CopyID")) != int(copy_id):
            continue
        for iid, num in union_cfg.split_pairs(row.get("m_Reward")):
            if iid not in agg:
                agg[iid] = 0
                order.append(iid)
            agg[iid] += int(num)
    return [(i, agg[i]) for i in order if agg[i] > 0]


def event_rewards(event_base_id):
    """局内事件（`22403 EventTrigger`）的奖励 -> [(itemId, num)]。

    `SRPGEvent.m_MutualType` 是 `[类型id, 互动物id]`，按类型分流去对应表取：
        2 Pickup    -> SRPGMutualPickUp.m_Rewards
        4 TimeLine  -> SRPGMutualTimeline.m_FinishReward
    其它类型（Fight / ExtensionSelect / Teleportation）在本轮**没有可发放奖励的列**，
    如实返回空 —— 绝不为了「看起来有奖励」而瞎发。
    """
    row = union_cfg.by_key("SRPGEvent", "m_ID").get(int(event_base_id or 0))
    if not row:
        return []
    mut = union_cfg.split_ints(row.get("m_MutualType"))
    if len(mut) < 2:
        return []
    kind, mid = int(mut[0]), int(mut[1])
    if kind == MUTUAL_PICKUP:
        for d in union_cfg.dicts("SRPGMutualPickUp"):
            if union_cfg._int(d.get("m_ID")) == mid:
                return union_cfg.split_pairs(d.get("m_Rewards"))
        return []
    if kind == MUTUAL_TIMELINE:
        for d in union_cfg.dicts("SRPGMutualTimeline"):
            if union_cfg._int(d.get("m_ID")) == mid:
                return union_cfg.split_pairs(d.get("m_FinishReward"))
        return []
    return []


def sweep_rewards(copy_id):
    """扫荡产出 -> [(itemId, num)]。

    ★ 诚实标注：**配置里没有「SRPG 副本常规通关奖励」这一列**。
      `Stage.m_DropGroupId` 对 4109xxx 等 SRPG 关卡恒空
      （实测 `cfg469.stage_rewards(4109006).drop_group_items == []`），
      `SRPGCopy.m_RewardShow` 的第二段全是 0（那是展示角标，见坑 C）。
      所以本实现用该副本的 `m_FirstClearRewards` 作为「一次完整通关产出」的代理：
      语义上自洽（同一副本的完整一轮产出就是这份清单），
      且**扫荡不写 hasDrawRewardFirstClear**，不占首通名额。
      想要空产出（只验证「能不能点」）就把开关设成 `WOR_SRPG_SWEEP_REWARD=none`。
    """
    if sweep_mode() in ("none", "0", "off"):
        return []
    # Only a verified completed expedition supplies a repeatable reward set.
    # First-clear milestones are separate and must never be farmed by sweeping.
    ledger = us.srpg().get('worlds', {}).get(str(int(copy_id)), {})
    return [(int(i), int(n)) for i, n in ledger.get('fullClearRewards', [])]


def sweep_unlocked(copy_id):
    """该副本是否允许扫荡。

    `SRPGCopy.m_SweepUnlock`：101/104 = 3、102/103 = 5、1001/1002/2001/3001 = 0。
    ★ 诚实标注：这一列的确切语义（是「开关」还是「需要通关次数门槛」）**没有 A 级证据**。
      本实现按「> 0 = 开放扫荡」处理，并额外要求「该副本已通关」——
      两条合起来在两种解释下都不会放行不该放行的副本。

    ★ [阶段501] 进本不收费：`WOR_FREE_UNLOCK`（默认开）时**恒真**。
      为什么这条也算「付费闸」：`m_SweepUnlock=0` 的四个副本
      （1001/1002/2001/3001）在客户端表现为「扫荡按钮灰着」，
      而扫荡是这些副本**唯一**的产出方式（没有常规通关掉落，见 `sweep_rewards`）。
      不放行 = 这四个副本等于不存在。开关：`WOR_FREE_UNLOCK=0`。
    """
    try:
        import free_entry
        if free_entry.free_unlock_reason("SRPG扫荡", "副本 %s" % copy_id):
            return True
    except Exception:  # noqa: BLE001
        pass
    if union_cfg._int(copy_cfg(copy_id).get("m_SweepUnlock"), 0) <= 0:
        return False
    return int(copy_id) in [int(x) for x in (us.srpg().get("finishCopy") or [])]


# ---------------------------------------------------------------- 解锁判定
def stage_passed(stage_id):
    """关卡是否已通关（客户端 `mtStageData:GetScoreByStageId(id) <= 0` 即未通关）。"""
    try:
        return int(gamedata.stage_score(int(stage_id)) or 0) > 0
    except Exception:  # noqa: BLE001
        return False


def unlock_ok(cfg):
    """按 `m_UnlockCondition` 判解锁。返回 (ok, reason)。

    ★ 「空串 = 无限制」必须写对（见模块头 ②）：
      客户端 `CheckSRPGCondition(unlockCondition, bDefaultValue)` 里
      `if bDefaultValue == nil then bDefaultValue = true end`，
      而 `""` 拆出来没有任何条件对 ⇒ 返回默认 true。
      如果服务端把空串当「未满足」，1001/1002/2001/3001 会永久锁死。

    ★ 条件列直接从**传进来的 cfg 行**取（它就是 `SRPGCopy` 的原始 dict）。
      早先这里写成 `copy_cfg(cfg["m_CopyTypeID"], cfg["m_CopyID"])` ——
      而 `copy_cfg(copy_id, copy_type)` 的第一个形参是 **copy_id**，
      参数顺序一反就恒查不到、`m_UnlockCondition` 恒 None ⇒ **解锁判定形同虚设**
      （102/103 在关卡没通时也能进）。自检 ⑨ 的「反证」就是为这条设的。
    """
    raw = str(cfg.get("m_UnlockCondition") or "").strip()
    if not raw:
        return True, ""
    if ignore_unlock():
        return True, "(已用 WOR_SRPG_IGNORE_UNLOCK 跳过)"
    # ★ [阶段501] 进本不收费：`WOR_FREE_UNLOCK`（默认开）时前置解锁一律放行。
    #   客户原话「全部都改成免费」；在 SRPG 里「没通关前置副本」和「要花票」
    #   在玩家眼里是同一件事 —— 都表现为「点不进去 / 按钮灰」。
    #   要回到按进度解锁：`WOR_FREE_UNLOCK=0`。
    try:
        import free_entry
        if free_entry.free_unlock_reason("SRPG解锁", raw):
            return True, "(免费进本：解锁放行)"
    except Exception:  # noqa: BLE001
        pass
    # 串是 `"类型,参数;类型,参数;..."`，与客户端 split(";") -> split(",") 同构
    for seg in raw.split(";"):
        seg = seg.strip()
        if not seg:
            continue
        parts = [p.strip() for p in seg.split(",")]
        if len(parts) < 2 or not parts[0].lstrip("-").isdigit():
            continue
        ctype = int(parts[0])
        param = parts[1]
        if ctype == COND_STAGE_ID:
            if not stage_passed(int(param) if param.lstrip("-").isdigit() else 0):
                return False, "需先通关关卡 %s" % param
        elif ctype == COND_ROLE_LEVEL:
            if us.my_level() < (int(param) if param.lstrip("-").isdigit() else 0):
                return False, "需角色等级 %s" % param
        # QuestId / GuideId 由任务与引导系统另管，这里不拦（拦了会让新号全锁）
    return True, ""


def prepose_ok(cfg):
    """按 `m_PreposeCopy` 判前置副本是否已通关。返回 (ok, reason)。

    ★ [阶段501] 进本不收费：`WOR_FREE_UNLOCK`（默认开）时放行。
      同 `unlock_ok` —— 「前置副本没打」在玩家眼里就是「进不去」，
      而客户要的是「全部免费开放」。开关：`WOR_FREE_UNLOCK=0`。

    ★ [阶段502] 客户第 4 条反馈：「序章2 没有解锁」。
      `序章2` = copyId 1002，`m_PreposeCopy = 1001`。上面那条 free_entry 已经
      会放行，但**客户端**自己也判一次（`Form_SRPGCopyChoose` 的 `OnActive`
      拿 `m_PreposeCopy` 去 `TryGetFinishCopy`）。客户端那侧由补丁 P 段的
      `CheckSRPGCondition` 兜住；服务端这里再补一条：**把前置副本标记为已通关**
      不是好做法（会白送首通奖励），所以只放行判定。
    """
    pre = union_cfg._int(cfg.get("m_PreposeCopy"), 0)
    if pre <= 0:
        return True, ""
    try:
        import free_entry
        if free_entry.free_unlock_reason("SRPG前置", "副本 %d" % pre):
            return True, "(免费进本：前置放行)"
    except Exception:  # noqa: BLE001
        pass
    done = [int(x) for x in (us.srpg().get("finishCopy") or [])]
    if pre in done:
        return True, ""
    return False, "需先通关前置副本 %d" % pre


# ---------------------------------------------------------------- 重置
def _next_refresh(refresh_type, ts=None):
    """按 `SRPGCopyType.m_RefreshType` 算下次刷新时间（unix 秒）。

    1 = 每日（UTC 天界）、2 = 每周（UTC 周界，周一起）、3 = 其它/活动（按天兜底）。
    语义没有反汇编证据，但**只影响客户端倒计时显示**，不参与任何判定。
    """
    import time as _t
    now = int(ts if ts is not None else _t.time())
    if int(refresh_type or 0) == 3:
        return 0
    day = us.day_index(now)
    if int(refresh_type or 0) == 1:
        return (day + 1) * 86400
    week = us.week_index(now)
    return (week + 1) * 7 * 86400 - 3 * 86400


def maybe_reset(force=False):
    """周/日重置。返回 [(copyType, resetType)] 供推送 20196。

    `SRPGCopy.m_IsWeekReset == 1` 的副本（101/104/102/103）每周清一次
    「已通关」标记 —— 这是困难副本的设计（周赛），清了才能重新拿首通。
    ★ 但 `hasDrawRewardFirstClear` **不清**：首通奖励按设计只能领一次（任务硬要求），
      清了就能刷。两者分开处理。
    """
    s = us.srpg()
    out = []
    wk = us.week_index()
    if force or union_cfg._int(s.get("weekIndex"), 0) != wk:
        s["weekIndex"] = wk
        for (ct, cid, d) in copy_rows():
            if union_cfg._int(d.get("m_IsWeekReset"), 0) != 1:
                continue
            done = s.get("finishCopy") or []
            if int(cid) in [int(x) for x in done]:
                s["finishCopy"] = [int(x) for x in done if int(x) != int(cid)]
                out.append((ct, 1))
        us.mark()
        if out:
            print("[srpg] 周重置：清 %d 个副本的已通关标记" % len(out))
    dy = us.day_index()
    if union_cfg._int(s.get("dayIndex"), 0) != dy:
        s["dayIndex"] = dy
        us.mark()
    return out


# ---------------------------------------------------------------- 引擎
def current_copy():
    """当前选中的副本配置行（没有就落回该类型的默认副本）。"""
    s = us.srpg()
    cid = union_cfg._int(s.get("copyId"), 0)
    ct = union_cfg._int(s.get("copyType"), 0) or TYPE_DIFFICULT
    if cid and copy_cfg(cid, ct):
        return copy_cfg(cid, ct)
    rows = copies_of_type(ct)
    if rows:
        return rows[0]
    return {}


def ensure_init():
    """把状态对齐到配置真值。幂等，**不清玩家进度**。"""
    s = us.srpg()
    changed = False
    ct = union_cfg._int(s.get("copyType"), 0)
    if ct not in copy_type_rows():
        s["copyType"] = TYPE_DIFFICULT
        changed = True
    ct = union_cfg._int(s.get("copyType"), TYPE_DIFFICULT)
    cid = union_cfg._int(s.get("copyId"), 0)
    if not cid or not copy_cfg(cid, ct):
        rows = copies_of_type(ct)
        want = union_cfg._int(type_cfg(ct).get("m_DefaultCopy"), 0) or \
            (union_cfg._int(rows[0].get("m_CopyID")) if rows else 0)
        if want and want != cid:
            s["copyId"] = want
            changed = True
    mid = union_cfg._int(s.get("mountId"), 0)
    allow = can_choose_mounts(ct)
    if not mid and allow:
        s["mountId"] = union_cfg._int(type_cfg(ct).get("m_DefaultMount"), allow[0])
        changed = True
    if changed:
        us.mark()
    return s


def choose_copy(copy_type, copy_id, re_choose=0):
    """22407 选副本。返回 dict（ok/reason/...）。

    三道闸，顺序即客户端 CheckSRPGCondition → 前置副本 → 存在性：
      ① m_UnlockCondition（StageId / RoleLevel）
      ② m_PreposeCopy（前置副本已在 vFinishCopy 里）
      ③ 该 (类型, 副本) 组合真在配置里
    """
    ct = int(copy_type or 0)
    cid = int(copy_id or 0)
    s = ensure_init()
    if ct not in copy_type_rows():
        return {"ok": False, "reason": "副本类型 %d 不在 SRPGCopyType 里" % ct}
    if not cid:
        return {"ok": False, "reason": "未指定副本 id"}
    cfg = copy_cfg(cid, ct)
    if not cfg:
        return {"ok": False, "reason": "副本 (%d,%d) 不在 SRPGCopy 里" % (ct, cid)}
    ok, why = unlock_ok(cfg)
    if not ok:
        return {"ok": False, "reason": "未解锁：%s" % why, "cfg": cfg}
    ok, why = prepose_ok(cfg)
    if not ok:
        return {"ok": False, "reason": "前置未通关：%s" % why, "cfg": cfg}

    s["copyType"] = ct
    s["copyId"] = cid
    s.setdefault("selectedCopies", {})[str(ct)] = cid
    allow = can_choose_mounts(ct)
    if allow and union_cfg._int(s.get("mountId"), 0) not in allow:
        s["mountId"] = union_cfg._int(type_cfg(ct).get("m_DefaultMount"), allow[0])
    us.mark()
    return {"ok": True, "copyType": ct, "copyId": cid,
            "reChoose": 1 if re_choose else 0, "cfg": cfg}


def mark_finish(copy_id):
    """把副本记为已通关（供 handlers / 战斗链回调）。返回是否新达成。"""
    s = ensure_init()
    cid = int(copy_id or 0)
    if not cid:
        return False
    done = [int(x) for x in (s.get("finishCopy") or [])]
    new_finish = cid not in done
    if new_finish:
        done.append(cid)
        s["finishCopy"] = sorted(done)
    fc = [int(x) for x in (s.get("firstClearId") or [])]
    new_first = cid not in fc
    if new_first:
        fc.append(cid)
        s["firstClearId"] = sorted(fc)
    us.mark()
    return new_finish or new_first


def on_stage_finish(stage_id):
    """SRPG 关卡通关回调（供 Lead 在 handlers.h_stage_finish 里接线）。

    关卡 id 与副本的对应关系走 `SRPGFirstClear.m_StageID`（int[]，如
    `[4109006, 4109106]`）—— 那是唯一有 `副本 <-> 关卡` 关系的配置列。
    找不到对应就什么都不做（普通主线关不该被这里改状态）。
    """
    sid = int(stage_id or 0)
    if not sid:
        return False
    for row in union_cfg.dicts("SRPGFirstClear"):
        if sid in union_cfg.split_ints(row.get("m_StageID")):
            return mark_finish(union_cfg._int(row.get("m_CopyID")))
    return False


def draw_first_finish_reward(copy_id=None, ctx=None):
    """22409 领首通奖励。返回 dict（ok/reason/items）。

    规则（任务硬要求）：**只能领一次**。
    判定链：
      ① 该副本必须已达成首通（在 `firstClearId` 里）—— 没打就领属于作弊
      ② 不在 `hasDrawRewardFirstClear` 里
      ③ 配置里有奖励可发
    """
    s = ensure_init()
    cid = int(copy_id or s.get("copyId") or 0)
    if not cid:
        return {"ok": False, "reason": "未指定副本"}
    cfg = copy_cfg(cid)
    if not cfg:
        return {"ok": False, "reason": "副本 %d 不在 SRPGCopy 里" % cid, "copyId": cid}
    got = [int(x) for x in (s.get("hasDrawRewardFirstClear") or [])]
    if cid in got:
        return {"ok": False, "reason": "副本 %d 首通奖励已领过" % cid,
                "copyId": cid, "items": []}
    if cid not in [int(x) for x in (s.get("firstClearId") or [])]:
        return {"ok": False, "reason": "副本 %d 尚未达成首通" % cid,
                "copyId": cid, "items": []}
    items = first_clear_rewards(cid)
    if not items:
        return {"ok": False, "reason": "副本 %d 没有首通奖励配置" % cid,
                "copyId": cid, "items": []}
    items = srpg_runtime.grant(ctx if ctx is not None else {}, items)
    got.append(cid)
    s["hasDrawRewardFirstClear"] = sorted(got)
    us.mark()
    return {"ok": True, "copyId": cid, "items": items, 'deferred': True}


def draw_copy_reward(copy_type=None):
    """Transfer unclaimed expedition rewards to the real inventory once."""
    return srpg_runtime.claim({}, int(copy_type or us.srpg().get('copyType') or TYPE_DIFFICULT))


def choose_mount(copy_type=None, mount_id=None):
    """22413 选坐骑。**必须在 `m_CanChooseMount` 列表里**（任务硬要求 ⑤）。"""
    s = ensure_init()
    ct = int(copy_type or s.get("copyType") or TYPE_DIFFICULT)
    mid = int(mount_id or 0)
    allow = can_choose_mounts(ct)
    if not allow:
        return {"ok": False, "reason": "副本类型 %d 不允许选坐骑" % ct,
                "copyType": ct, "mountId": 0, "allow": []}
    if mid not in allow:
        return {"ok": False, "reason": "坐骑 %d 不在 %d 的可选列表 %s 里"
                                      % (mid, ct, allow),
                "copyType": ct, "mountId": mid, "allow": allow}
    if mid not in mount_rows():
        return {"ok": False, "reason": "坐骑 %d 不在 SRPGMount 里" % mid,
                "copyType": ct, "mountId": mid, "allow": allow}
    s["mountId"] = mid
    un = [int(x) for x in (s.get("unlockMountId") or [])]
    if mid not in un:
        un.append(mid)
        s["unlockMountId"] = sorted(un)
    us.mark()
    return {"ok": True, "copyType": ct, "mountId": mid, "allow": allow}


def _event_base_id(event_uid):
    """事件 UID -> 事件配置 id（`SRPGEvent.m_ID`）。

    先查局内快照 `state.events`（uid -> baseId）；查不到就把 uid 本身当 baseId
    试一次 —— minimal 模式不发 vEvents，客户端可能直接把配置 id 当 uid 传上来。
    两条都不中就返回 0，由调用方如实拒绝。
    """
    uid = int(event_uid or 0)
    if not uid:
        return 0
    snap = (us.srpg().get("events") or {}).get(us.key(uid))
    if isinstance(snap, dict) and union_cfg._int(snap.get("baseId"), 0):
        return union_cfg._int(snap.get("baseId"))
    if union_cfg.by_key("SRPGEvent", "m_ID").get(uid):
        return uid
    return 0


def event_trigger(event_uid, ctx=None, option=0):
    """22403 / 22415 交互事件。返回 dict（ok/reason/items/baseId）。"""
    ensure_init()
    return srpg_runtime.interact(ctx if ctx is not None else {}, int(event_uid), option)


def get_rank(actor_base_id=None):
    """22417 终局 Boss 排行。单人本地服：只有自己一条。"""
    s = ensure_init()
    aid = int(actor_base_id or 0)
    draw = 0
    mx = 0
    bd = (s.get("copyBuff") or {}).get(us.key(aid)) if aid else None
    if isinstance(bd, dict):
        draw = union_cfg._int(bd.get("drawn"), 0)
        mx = union_cfg._int(bd.get("max"), 0)
    return {"actorBaseId": aid, "selfRank": 1 if mx else 0, "selfScore": mx,
            "rows": [{
                "stRole": {"iZoneId": us.my_zone(), "iUid": us.my_uid()},
                "uiRank": 1,
                "uiScore": mx,
                "uiRoleLevel": us.my_level(),
                "sRoleName": us.my_name(),
                "uiUnionId": union_cfg._int(us.union().get("id"), 0),
            }] if mx else []}


def sweep(copy_type, copy_id):
    """22419 扫荡：**不真的打**，直接按配置发奖。"""
    ct = int(copy_type or 0)
    cid = int(copy_id or 0)
    ensure_init()
    cfg = copy_cfg(cid, ct) if cid else {}
    if not cfg:
        return {"ok": False, "reason": "副本 (%d,%d) 不在 SRPGCopy 里" % (ct, cid),
                "copyType": ct, "copyId": cid, "items": []}
    if not sweep_unlocked(cid):
        done = [int(x) for x in (us.srpg().get("finishCopy") or [])]
        if cid not in done:
            return {"ok": False, "reason": "副本 %d 未通关，不能扫荡" % cid,
                    "copyType": ct, "copyId": cid, "items": []}
        return {"ok": False, "reason": "副本 %d 未开放扫荡（m_SweepUnlock=0）" % cid,
                "copyType": ct, "copyId": cid, "items": []}
    items = sweep_rewards(cid)
    if not items:
        return {'ok': False, 'copyType': ct, 'copyId': cid, 'items': [],
                'reason': 'No verified full-clear reward record; refusing first-clear substitution'}
    import item_handlers
    items = item_handlers.resolve_material_choice_pairs(items)
    for iid, num in items:
        gamedata.add_item(int(iid), int(num))
    if items:
        mark_finish(cid)
        us.srpg().setdefault('worlds', {}).setdefault(str(cid), {})['swept'] = True
        us.mark()
    return {"ok": True, "copyType": ct, "copyId": cid, "items": items}


# ---------------------------------------------------------------- SC 构造
def _copy_elem(cfg):
    """Selected copy with its actual layout and float player position."""
    ct = union_cfg._int(cfg.get("m_CopyTypeID"))
    cid = union_cfg._int(cfg.get("m_CopyID"))
    s = us.srpg()
    tcfg = type_cfg(ct)
    row = {
        "iCopyType": ct,
        "iCopyId": cid,
        "iLastRefreshTime": _next_refresh(union_cfg._int(tcfg.get("m_RefreshType"), 1)),
        "iMountId": union_cfg._int(s.get("mountId"), 0)
        if ct == union_cfg._int(s.get("copyType"), 0) else
        union_cfg._int(tcfg.get("m_DefaultMount"), 0),
        "iCurPeriodResetFlag": 1 if union_cfg._int(cfg.get("m_IsWeekReset"), 0) else 0,
        "iCurPeriodGetRewardFlag": 1 if cid in [int(x) for x in
                                                (s.get("hasDrawRewardCopy") or [])] else 0,
        "bSweepComplete": int(bool(s.get('worlds', {}).get(str(cid), {}).get('swept'))),
    }
    world = srpg_world.snapshot(cfg)
    row['stPlayerInfo'] = world['position']
    row['vContainers'] = [c['iContainerUid'] for c in world['containers']]
    ledger = srpg_runtime.bag(cfg)
    row['vGetItem'] = proto2.force0([builders.item(i, n) for i, n in ledger['pending']])
    row['vDrawedItem'] = proto2.force0([builders.item(i, n) for i, n in ledger['claimed']])
    item = []
    if item:
        row["vGetItem"] = [builders.item(int(a), int(b)) for a, b in item
                           if int(a) > 0 and int(b) > 0]
    buff = (s.get("copyBuff") or {}).get(us.key(ct))
    if isinstance(buff, dict) and buff:
        row["mBuff"] = {int(k): int(v) for k, v in buff.items()
                        if str(k).lstrip("-").isdigit() and int(v)}
    return row


def _copy_type_elem(ct):
    """一个 `CmdSRPGCopyType` 元素：iCopyType(0) + vTriggerEventBaseId(1, vec:8)。

    `SRPGCopyType.m_SingleEvent`（int[]，如 `[13002]`）就是「进入该类型副本时
    要预置的触发器事件 id 列表」—— 与字段语义对得上，直接喂。
    ★ 这是本模块最关键的「先发类型表」：客户端 `Form_SRPGCopyChoose` 靠
      `vCopyTypes` 才知道有哪几种副本。不发 = 列表空 = 面板打开即退。
    """
    row = {"iCopyType": int(ct)}
    ev = union_cfg.split_ints(type_cfg(ct).get("m_SingleEvent"))
    if ev:
        row["vTriggerEventBaseId"] = [int(x) for x in ev]
    return row


def _container_elems():
    """`vContainers` 元素（`CmdSRPGContainer`）。见模块头坑 B：默认不发。"""
    if content_mode() != "full":
        return []
    out = []
    ct = union_cfg._int(us.srpg().get("copyType"), TYPE_DIFFICULT)
    uid = 0
    for d in union_cfg.dicts("SRPGContainer"):
        base = union_cfg._int(d.get("m_ContainerID"))
        if not base:
            continue
        uid += 1
        out.append({"iCopyType": ct, "iContainerUid": uid,
                    "iContainerBaseId": base, "iCompleteState": 0})
    return out


def init_fields():
    """22402 / 20197 的 11 字段（两个 op 的结构完全一样，共用一份）。"""
    ensure_init()
    s = us.srpg()
    # Native SRPGDataManager stores one copy per type, not a catalogue of all
    # difficulties. Sending eight rows overwrote the selected rookie copy.
    rows = srpg_world.selected_copies()
    v_copys = [_copy_elem(d) for d in rows]
    v_types = [_copy_type_elem(ct) for ct in sorted(copy_type_rows())]

    f = {
        # ① 副本列表（每行一个副本，带 m 状态标记）
        "vCopys": v_copys,
        # ② 类型表 —— **必须非空**，否则客户端副本列表是空的
        "vCopyTypes": v_types,
        # ③ 四张「已达成 / 已领取」清单（vec:8，proto2.json 里是精确类型不是 TB）
        "vFinishCopy": [int(x) for x in (s.get("finishCopy") or [])],
        "vHasDrawRewardCopy": [int(x) for x in (s.get("hasDrawRewardCopy") or [])],
        "vFirstClearId": [int(x) for x in (s.get("firstClearId") or [])],
        "vHasDrawRewardFirstClearId":
            [int(x) for x in (s.get("hasDrawRewardFirstClear") or [])],
        "vUnlockMountId": [int(x) for x in (s.get("unlockMountId") or [])],
    }
    worlds = [srpg_world.snapshot(d) for d in rows]
    for field, key in (('vContainers', 'containers'), ('vActors', 'actors'),
                       ('vEvents', 'events')):
        f[field] = [entry for world in worlds for entry in world[key]]
    return f


def sc_init():
    return proto2.enc_wrap(OP_INIT_SC, init_fields())


def sc_choose(res):
    return proto2.enc_wrap(OP_CHOOSE_SC, {
        "iCopyType": union_cfg._int(res.get("copyType"), 0),
        "iCopyId": union_cfg._int(res.get("copyId"), 0),
        "iReChoose": union_cfg._int(res.get("reChoose"), 0),
    })


def sc_first_finish_reward(res):
    """22410 `Cmd_SRPG_DrawFirstFinishReward_SC{ iCopyId(tag1) }` —— **没有 tag0**。"""
    return proto2.enc_wrap(OP_FIRSTREWARD_SC, {
        "iCopyId": union_cfg._int(res.get("copyId"), 0),
    })


def sc_copy_reward(res):
    """22412 `{ iCopyType(tag1) }` —— 同样没有 tag0，奖励靠 20007 推。"""
    return proto2.enc_wrap(OP_COPYREWARD_SC, {
        "iCopyType": union_cfg._int(res.get("copyType"), 0),
    })


def sc_mount(res):
    return proto2.enc_wrap(OP_MOUNT_SC, {
        "iCopyType": union_cfg._int(res.get("copyType"), 0),
        "iMountId": union_cfg._int(res.get("mountId"), 0),
    })


def sc_event(res):
    return proto2.enc_wrap(OP_EVENT_SC, {
        "iEventUid": union_cfg._int(res.get("eventUid"), 0),
        "iCheckRet": proto2.force0(0 if res.get("ok") else 1200),
        "vGetItem": [builders.item(i, n) for i, n in (res.get("items") or [])] or None,
    })


def sc_trigger(res):
    return proto2.enc_wrap(OP_TRIGGER_SC, {
        "iEventUid": union_cfg._int(res.get("eventUid"), 0),
        "iCheckRet": proto2.force0(0 if res.get("ok") else 1200),
        "vGetItem": [builders.item(i, n) for i, n in (res.get("items") or [])] or None,
    })


def sc_position(ret=1):
    """22406 acknowledges whether the reported position was persisted."""
    return proto2.enc_wrap(OP_POS_SC, {"iSetPositionRet": int(ret)})


def sc_rank(data):
    return proto2.enc_wrap(OP_RANK_SC, {
        "uiActorBaseId": union_cfg._int(data.get("actorBaseId"), 0),
        "vRankList": data.get("rows") or None,
        "uiSelfRank": union_cfg._int(data.get("selfRank"), 0),
        "uiSelfScore": union_cfg._int(data.get("selfScore"), 0),
    })


def sc_sweep(res):
    items = [builders.item(i, n) for i, n in (res.get("items") or [])]
    return proto2.enc_wrap(OP_SWEEP_SC, {
        "uiCopyType": union_cfg._int(res.get("copyType"), 0),
        "uiCopyId": union_cfg._int(res.get("copyId"), 0),
        # vReward = 真正入包（客户端塞给 m_ShowRewards）
        "vReward": items or None,
        # vShowReward = 滚动条展示（客户端逐条过滤后进 m_Rewards）
        "vShowReward": items or None,
    })


# ---------------------------------------------------------------- 推送
def push_choose():
    """20197 `Cmd_Push_SRPG_ChooseCopy` —— 结构与 22402 **完全一致**（同 11 字段）。"""
    return proto2.enc_wrap(PUSH_CHOOSE, init_fields())


def push_finish():
    """20201 `{ vFinishCopy(tag0) }`。"""
    fc = [int(x) for x in (us.srpg().get("finishCopy") or [])]
    if not fc:
        return None
    return proto2.enc_wrap(PUSH_FINISH, {"vFinishCopy": fc})


def push_first_clear():
    """20216 `{ vFirstClearId(tag0) }`。"""
    fc = [int(x) for x in (us.srpg().get("firstClearId") or [])]
    if not fc:
        return None
    return proto2.enc_wrap(PUSH_FIRSTCLEAR, {"vFirstClearId": fc})


def push_unlock_mount():
    """20217 `{ vUnlockMountId(tag0) }`。"""
    um = [int(x) for x in (us.srpg().get("unlockMountId") or [])]
    if not um:
        return None
    return proto2.enc_wrap(PUSH_UNLOCKMOUNT, {"vUnlockMountId": um})


def push_copy_reset(rows):
    """20196 `{ iCopyType(tag0), iResetType(tag1) }` —— 一次一个类型，返回列表。"""
    out = []
    for ct, rtype in (rows or []):
        try:
            out.append(proto2.enc_wrap(PUSH_COPY_RESET,
                                       {"iCopyType": int(ct), "iResetType": int(rtype)}))
        except Exception as e:  # noqa: BLE001
            print("[srpg] 推送 20196 失败: %r" % (e,))
    return out


def push_event_del(event_uid):
    """20190 `{ vEventUid(tag0) }` —— 事件被交互后从场景移除。"""
    uid = int(event_uid or 0)
    if uid <= 0:
        return None
    return proto2.enc_wrap(PUSH_EVENT_DEL, {"vEventUid": [uid]})


def push_copy_item(res):
    """20203 `{ iCopyType, iCopyId, vGetItem, vDrawedItem }` —— 领奖后刷背包栏。"""
    items = [builders.item(i, n) for i, n in (res.get("items") or [])]
    if not items:
        return None
    return proto2.enc_wrap(PUSH_COPY_ITEM, {
        "iCopyType": union_cfg._int(res.get("copyType"), 0),
        "iCopyId": union_cfg._int(res.get("copyId"), 0),
        "vGetItem": items,
        "vDrawedItem": items,
    })


# ---------------------------------------------------------------- handlers
def h_init(ctx):
    """22401 -> 22402 GetInit。**本族的闸门**：先把 vCopyTypes 发出去。"""
    ensure_init()
    body = sc_init()
    ctx["srpg_init"] = True
    n_type = len(copy_type_rows())
    n_copy = len(copy_rows())
    return (body, "SRPG_GetInit_SC(副本%d 类型%d 已通关%d 首通%d 坐骑%d)"
            % (n_copy, n_type,
               len(us.srpg().get("finishCopy") or []),
               len(us.srpg().get("firstClearId") or []),
               len(us.srpg().get("unlockMountId") or [])))


def h_event(ctx):
    """22403 -> 22404 EventTrigger。"""
    top = _top(ctx.get("cs"))
    uid = _int(top, 0, 0)
    res = event_trigger(uid, ctx, _int(top, 1, 0))
    ctx["srpg_event"] = res
    if not res.get("ok"):
        ctx["srpg_fail"] = res.get("reason")
        return (sc_event(res), "SRPG_EventTrigger_SC(拒绝: %s)" % res.get("reason"))
    return (sc_event(res), "SRPG_EventTrigger_SC(事件%d 基础%d 奖励%d 种)"
            % (res["eventUid"], res["baseId"], len(res.get("items") or [])))


def h_position(ctx):
    """Persist a finite position only inside the selected copy's own layout."""
    top = _top(ctx.get("cs"))
    role = _int(top, 0, 0)
    ct = _int(top, 1, 0)
    pos = next((f for f in top if f.tag == 2 and f.typ == T_SBEG), None)
    names = ('iContainerUid', 'iPositionX', 'iPositionY', 'iPositionZ', 'iRotation')
    # sdp.parse_struct preserves IEEE-754 payload bits for F32 fields.
    values = {names[f.tag]: (struct.unpack('<f', struct.pack('<I', f.value))[0]
                            if f.typ == T_F32 else f.value)
              for f in (pos.value if pos else [])
              if 0 <= f.tag < len(names)}
    ok = srpg_world.save_position(ct, values)
    ctx["srpg_pos"] = {"roleId": role, "copyType": ct, "saved": ok}
    return (sc_position(1 if ok else 0),
            "SRPG_RoleSetPosition_SC(role%d type%d saved=%s)" % (role, ct, ok))


def h_choose_copy(ctx):
    """22407 -> 22408 ChooseCopy。三道闸见 choose_copy()。"""
    top = _top(ctx.get("cs"))
    ct = _int(top, 0, 0)
    cid = _int(top, 1, 0)
    re_choose = _int(top, 2, 0)
    res = choose_copy(ct, cid, re_choose)
    ctx["srpg_choose"] = res
    if not res.get("ok"):
        ctx["srpg_fail"] = res.get("reason")
        return (sc_choose({"copyType": ct, "copyId": cid, "reChoose": 0}),
                "SRPG_ChooseCopy_SC(拒绝: %s)" % res.get("reason"))
    return (sc_choose(res), "SRPG_ChooseCopy_SC(类型%d 副本%d%s)"
            % (res["copyType"], res["copyId"], " 重选" if re_choose else ""))


def h_first_reward(ctx):
    """22409 -> 22410 DrawFirstFinishReward（**只能领一次**）。"""
    top = _top(ctx.get("cs"))
    cid = _int(top, 1, 0)          # ★ tag1（该 SC/CS 都没有 tag0）
    res = draw_first_finish_reward(cid, ctx)
    ctx["srpg_firstreward"] = res
    if not res.get("ok"):
        ctx['response_code'] = 1200
        ctx["srpg_fail"] = res.get("reason")
        return (sc_first_finish_reward(res),
                "SRPG_DrawFirstFinishReward_SC(拒绝: %s)" % res.get("reason"))
    return (sc_first_finish_reward(res),
            "SRPG_DrawFirstFinishReward_SC(副本%d 发 %d 种首通奖)"
            % (res["copyId"], len(res.get("items") or [])))


def h_copy_reward(ctx):
    """22411 -> 22412 DrawCopyReward。"""
    top = _top(ctx.get("cs"))
    ct = _int(top, 1, 0)           # ★ tag1
    res = srpg_runtime.claim(ctx, ct)
    ctx["srpg_copyreward"] = res
    if not res.get("ok"):
        ctx['response_code'] = 1200
        ctx["srpg_fail"] = res.get("reason")
        return (sc_copy_reward(res), "SRPG_DrawCopyReward_SC(拒绝: %s)"
                                     % res.get("reason"))
    return (sc_copy_reward(res), "SRPG_DrawCopyReward_SC(类型%d 发 %d 种)"
                                 % (res["copyType"], len(res.get("items") or [])))


def h_mount(ctx):
    """22413 -> 22414 ChooseMount（必须在该类型的 m_CanChooseMount 列表里）。"""
    top = _top(ctx.get("cs"))
    ct = _int(top, 0, 0)
    mid = _int(top, 1, 0)
    res = choose_mount(ct, mid)
    ctx["srpg_mount"] = res
    if not res.get("ok"):
        ctx["srpg_fail"] = res.get("reason")
        return (sc_mount(res), "SRPG_ChooseMount_SC(拒绝: %s)" % res.get("reason"))
    return (sc_mount(res), "SRPG_ChooseMount_SC(类型%d 坐骑%d可选%s)"
            % (res["copyType"], res["mountId"], res["allow"]))


def h_trigger(ctx):
    """22415 -> 22416 TriggerChallenge（主动挑战局内事件）。"""
    top = _top(ctx.get("cs"))
    uid = _int(top, 0, 0)
    res = event_trigger(uid, ctx)
    ctx["srpg_trigger"] = res
    if not res.get("ok"):
        ctx["srpg_fail"] = res.get("reason")
        return (sc_trigger(res), "SRPG_TriggerChallenge_SC(拒绝: %s)"
                                  % res.get("reason"))
    return (sc_trigger(res), "SRPG_TriggerChallenge_SC(事件%d 奖励%d 种)"
                             % (res["eventUid"], len(res.get("items") or [])))


def h_rank(ctx):
    """22417 -> 22418 GetRank（终局 Boss 排行；单人服只给自己一条）。"""
    top = _top(ctx.get("cs"))
    aid = _int(top, 0, 0)
    data = get_rank(aid)
    return (sc_rank(data), "SRPG_GetRank_SC(actor%d 分%d 行%d)"
            % (data["actorBaseId"], data["selfScore"], len(data["rows"])))


def h_sweep(ctx):
    """22419 -> 22420 Sweep：**不真的打**，直接发 vReward。"""
    top = _top(ctx.get("cs"))
    ct = _int(top, 0, 0)
    cid = _int(top, 1, 0)
    res = sweep(ct, cid)
    ctx["srpg_sweep"] = res
    if not res.get("ok"):
        ctx['response_code'] = 1200
        ctx["srpg_fail"] = res.get("reason")
        return (sc_sweep(res), "SRPG_Sweep_SC(拒绝: %s)" % res.get("reason"))
    return (sc_sweep(res), "SRPG_Sweep_SC(类型%d 副本%d 扫荡得 %d 种)"
            % (res["copyType"], res["copyId"], len(res.get("items") or [])))


def pushes(op, ctx):
    """post_push 转发：本回合产生的推送。**必须 pop 清账**（阶段487 教训）。

    ctx 是整条连接复用的同一个 dict，不清账就会 N 次 op 推 N 条累积。
    """
    out = ctx.pop('srpg_runtime_push', [])
    init = ctx.pop("srpg_init", None)
    choose = ctx.pop("srpg_choose", None)
    first = ctx.pop("srpg_firstreward", None)
    creward = ctx.pop("srpg_copyreward", None)
    mount = ctx.pop("srpg_mount", None)
    event = ctx.pop("srpg_event", None)
    trigger = ctx.pop("srpg_trigger", None)
    sweep_res = ctx.pop("srpg_sweep", None)
    ctx.pop("srpg_pos", None)
    fail = ctx.pop("srpg_fail", None)
    if fail:
        print("[srpg] 被拒: %s" % fail)

    known = (OP_INIT_CS, OP_EVENT_CS, OP_POS_CS, OP_CHOOSE_CS, OP_FIRSTREWARD_CS,
             OP_COPYREWARD_CS, OP_MOUNT_CS, OP_TRIGGER_CS, OP_RANK_CS, OP_SWEEP_CS)
    if op not in known:
        return out

    # ① 选副本成功 → 20197（结构与 22402 同）+ 20201/20216/20217 清单
    if choose and choose.get("ok"):
        try:
            out.append((PUSH_CHOOSE, push_choose(), "Push_SRPG_ChooseCopy"))
        except Exception as e:  # noqa: BLE001
            print("[srpg] 推送 20197 失败: %r" % (e,))

    # ② 状态清单：只要状态真的变了就有意义，全量重发最省心（4 个整数数组）
    need_state = bool(init or (first and first.get("ok")) or
                      (sweep_res and sweep_res.get("ok")))
    if need_state:
        for op_id, fn, label in (
                (PUSH_FINISH, push_finish, "Push_SRPG_FinishCopyUpdate"),
                (PUSH_FIRSTCLEAR, push_first_clear, "Push_SRPG_FirstClearIdUpdate"),
                (PUSH_UNLOCKMOUNT, push_unlock_mount, "Push_SRPG_UnlockMountIdUpdate")):
            try:
                b = fn()
                if b:
                    out.append((op_id, b, label))
            except Exception as e:  # noqa: BLE001
                print("[srpg] 推送 %d 失败: %r" % (op_id, e))

    # ③ 领奖 → 20007/20004/20005… 一律交给 builders.reward_pushes（全项目唯一发放通道）
    for res in (first, creward, event, trigger, sweep_res):
        if not res or not res.get("ok") or not res.get("items") or res.get('deferred'):
            continue
        try:
            out.extend(builders.reward_pushes(list(res["items"])))
        except Exception as e:  # noqa: BLE001
            print("[srpg] 奖励推送失败: %r" % (e,))

    # ④ 副本奖励领取 → 20203（客户端自己的背包栏刷新）
    if creward and creward.get("ok") and not creward.get('deferred'):
        try:
            b = push_copy_item(creward)
            if b:
                out.append((PUSH_COPY_ITEM, b, "Push_SRPG_CopyItemUpdate"))
        except Exception as e:  # noqa: BLE001
            print("[srpg] 推送 20203 失败: %r" % (e,))

    # ⑤ 事件被交互 → 20190 从场景移除
    for res in (event, trigger):
        if not res or not res.get("ok") or res.get('keepEvent'):
            continue
        try:
            b = push_event_del(res.get("eventUid"))
            if b:
                out.append((PUSH_EVENT_DEL, b, "Push_SRPG_EventDel"))
        except Exception as e:  # noqa: BLE001
            print("[srpg] 推送 20190 失败: %r" % (e,))
    return out


HANDLERS = {
    OP_INIT_CS: h_init,
    OP_EVENT_CS: h_event,
    OP_POS_CS: h_position,
    OP_CHOOSE_CS: h_choose_copy,
    OP_FIRSTREWARD_CS: h_first_reward,
    OP_COPYREWARD_CS: h_copy_reward,
    OP_MOUNT_CS: h_mount,
    OP_TRIGGER_CS: h_trigger,
    OP_RANK_CS: h_rank,
    OP_SWEEP_CS: h_sweep,
}


# ---------------------------------------------------------------- 自检
def _selftest():
    """★ [阶段501] 开头切回**收费形态**（本自检测「前置未通关被拒」「未开放扫荡被拒」。
    免费形态的断言在 `_selftest_free501.py`）。"""
    import tempfile
    import state as _state
    import sdp
    import free_entry

    keep_env = free_entry.paid_mode()
    fails = []
    real = _state.SAVE_PATH
    tmp = tempfile.mkdtemp(prefix="s500_srpg_")
    try:
        _state.SAVE_PATH = os.path.join(tmp, "save.json")
        gamedata._D = None

        print("① 22402 的 11 个字段与 proto_all.json 逐条对齐")
        import io
        import json as _json
        proto_all = _json.load(io.open(r"D:\Yx\WOR\_docs\proto_all.json",
                                      encoding="utf-8"))
        spec = proto_all.get("22402") or {}
        want = [(f["name"], int(f["tag"])) for f in (spec.get("fields") or [])]
        got = [(n, t) for (n, t, _tc) in INIT_FIELDS]
        print("   proto_all: %s" % want)
        print("   本模块  : %s" % got)
        if want != got:
            fails.append("22402 字段名/tag 与 proto_all 不一致")
        # proto2.json 里的元素类型也要对得上（这决定了「能不能直接给 list[int]」）
        p2 = proto2.sc_spec(OP_INIT_SC) or {}
        p2tc = {f["name"]: f["tc"] for f in (p2.get("fields") or [])}
        print("   proto2 tc: %s" % p2tc)
        if p2tc.get("vCopyTypes") != "vec:CmdSRPGCopyType":
            fails.append("proto2 里 vCopyTypes 不是 vec:CmdSRPGCopyType")
        if p2tc.get("mActorBaseData") != "map:8,CmdSRPGActorBaseData":
            fails.append("proto2 里 mActorBaseData 不是 map:8,CmdSRPGActorBaseData")

        print()
        print("② CmdSRPGPosition uses native float fields")
        pos_fields = proto2.struct_fields("CmdSRPGPosition") or []
        fts = [(f["name"], f["tc"]) for f in pos_fields]
        print("   CmdSRPGPosition 字段: %s" % fts)
        if not all(tc == "11" for _n, tc in fts if _n.startswith("iPosition")):
            fails.append("CmdSRPGPosition 的坐标字段不再是 tc=11（口径变了，要重看）")
        raw_pos = proto2.enc_struct("CmdSRPGPosition", {"iPositionX": 1})
        _pfs, _pu = sdp.parse_struct(raw_pos + b"\x80", 0)
        typ = [f.typ for f in _pfs if f.tag == 1]
        print("   编码 iPositionX=1 -> 解析类型 %s（T_POS=%d；float 应是 F32）"
              % (typ, T_POS))
        if typ != [T_F32]:
            fails.append("Position must use F32, not integer fields")
        fld = init_fields()
        leaked = [c for c in (fld.get("vCopys") or []) if "stPlayerInfo" in c]
        if len(leaked) != 3:
            fails.append("Each selected copy needs a player position")

        print()
        print("③ Each selected copy has its own layout")
        hdr = union_cfg.hdr("SRPGContainer")
        print("   SRPGContainer 列: %s" % hdr)
        if "m_CopyID" in hdr:
            fails.append("SRPGContainer 出现了 m_CopyID（坑 B 的前提变了）")
        if not fld.get("vContainers") or not fld.get("vActors"):
            fails.append("Selected copies must not have empty scene graphs")

        print()
        print("④ 坑 C：m_RewardShow 第二段全 0 → 不能当奖励")
        zero = 0
        for d in union_cfg.dicts("SRPGCopy"):
            for _i, n in union_cfg.split_pairs(d.get("m_RewardShow")):
                if int(n) == 0:
                    zero += 1
        print("   m_RewardShow 里数量为 0 的条目: %d 条（说明它是展示角标）" % zero)
        if zero == 0:
            fails.append("m_RewardShow 不再是全 0（坑 C 的前提变了）")
        print("   副本 101 首通奖 -> %s" % (first_clear_rewards(101),))
        if not first_clear_rewards(101):
            fails.append("副本 101 首通奖读空")

        print()
        print("⑤ 22402 字节完整解析（used == len）")
        ensure_init()
        raw = sc_init()
        fs, used = sdp.parse_struct(raw)
        print("   编码 %dB 解析 %d/%d" % (len(raw), used, len(raw)))
        if used != len(raw):
            fails.append("22402 编码解析长度不符（%d/%d）" % (used, len(raw)))
        top = fs[0].value if (fs and fs[0].typ == T_SBEG) else fs
        tags = {f.tag for f in top}
        print("   顶层 tag %s" % sorted(tags))
        if 9 not in tags:
            fails.append("22402 没发 vCopyTypes（客户端副本列表会是空的）")
        spec_tags = {t for (_n, t) in got}
        extra = tags - spec_tags
        if extra:
            fails.append("22402 出现 spec 之外的 tag: %s" % sorted(extra))

        print()
        print("⑥ vCopyTypes 非空且是 3 个类型")
        types = fld.get("vCopyTypes") or []
        print("   %s" % [(t.get("iCopyType"), t.get("vTriggerEventBaseId")) for t in types])
        if len(types) != 3:
            fails.append("vCopyTypes 不是 3 个（%d）" % len(types))
        if sorted(t["iCopyType"] for t in types) != [TYPE_DIFFICULT, TYPE_FINAL,
                                                     TYPE_SPECIALROLE]:
            fails.append("vCopyTypes 的 iCopyType 不是 1/2/3")

        print()
        print("⑦ 前置未通关时 ChooseCopy 被拒（1002 的 m_PreposeCopy=1001）")
        s = us.srpg()
        s["finishCopy"] = []
        s["copyType"], s["copyId"] = TYPE_DIFFICULT, 1001
        us.mark()
        bad = choose_copy(TYPE_DIFFICULT, 1002)
        print("   选 1002 -> ok=%s reason=%s" % (bad.get("ok"), bad.get("reason")))
        if bad.get("ok"):
            fails.append("前置未通关却放行了 1002")
        if int(s.get("copyId")) == 1002:
            fails.append("被拒却改了 copyId")
        good = choose_copy(TYPE_DIFFICULT, 1001)
        print("   选 1001 -> ok=%s reason=%s" % (good.get("ok"), good.get("reason")))
        # 1001 自己带 m_UnlockCondition='0,1006004'，101/104 也各有 m_PreposeCopy，
        # 所以它们**也**该按闸门拒。真正两条闸都空的是 2001/3001（见 SRPGCopy 表），
        # 用 3001 验证「闸门只拦该拦的」—— 否则一上来就全锁死。
        free = choose_copy(TYPE_SPECIALROLE, 3001)
        print("   选 3001（无解锁条件、无前置）-> ok=%s reason=%s"
              % (free.get("ok"), free.get("reason")))
        if not free.get("ok"):
            fails.append("无解锁条件且无前置的 3001 被拒: %s" % free.get("reason"))

        print()
        print("⑧ 前置通关后 1002 放行（判据是 finishCopy，不是 firstClearId）")
        s["finishCopy"] = [1001]
        us.mark()
        r2 = choose_copy(TYPE_DIFFICULT, 1002)
        print("   finishCopy=[1001] 选 1002 -> ok=%s reason=%s"
              % (r2.get("ok"), r2.get("reason")))
        # 1002 没有 m_UnlockCondition，所以只要前置过就该过
        if not r2.get("ok"):
            fails.append("前置已通关却仍拒绝 1002: %s" % r2.get("reason"))

        print()
        print("⑨ m_UnlockCondition 是 StageId 闸（102 要 1008005 通关）")
        cond = copy_cfg(102).get("m_UnlockCondition")
        # ★ 先把 102 的前置（101）打通，否则会被「前置未通关」先拦下，
        #   那样就测不到解锁条件这一闸了 —— 两道闸的顺序必须分开验证。
        s["finishCopy"] = [101]
        us.mark()
        print("   102 m_UnlockCondition=%r 前置=%s，当前 stage_score(1008005)=%d"
              % (cond, copy_cfg(102).get("m_PreposeCopy"),
                 gamedata.stage_score(1008005)))
        if str(cond).strip() and gamedata.stage_score(1008005) <= 0:
            r3 = choose_copy(TYPE_DIFFICULT, 102)
            print("   前置已过但关卡未通关时选 102 -> ok=%s reason=%s"
                  % (r3.get("ok"), r3.get("reason")))
            if r3.get("ok"):
                fails.append("StageId 条件未满足却放行了 102")
            if "未解锁" not in str(r3.get("reason")):
                fails.append("102 的拒绝原因不是解锁条件: %s" % r3.get("reason"))
            # 反证：打开开关后必须放行（说明拦它的是那一闸，不是别的原因）
            os.environ["WOR_SRPG_IGNORE_UNLOCK"] = "1"
            try:
                r3b = choose_copy(TYPE_DIFFICULT, 102)
            finally:
                os.environ.pop("WOR_SRPG_IGNORE_UNLOCK", None)
            print("   打开 IGNORE_UNLOCK 后 -> ok=%s" % r3b.get("ok"))
            if not r3b.get("ok"):
                fails.append("跳过关卡条件后 102 仍被拒: %s" % r3b.get("reason"))
            # 复位：让后面的用例从 101 过完的状态继续
            s["copyType"], s["copyId"] = TYPE_DIFFICULT, 101
            us.mark()
        else:
            print("   （该关卡已通关或没有条件，跳过这条）")

        print()
        print("⑩ 首通奖励：只能领一次（第二次必须被拒）")
        s["finishCopy"] = [101]
        s["firstClearId"] = [101]
        s["hasDrawRewardFirstClear"] = []
        us.mark()
        before = gamedata.item_count(35139)
        r1 = draw_first_finish_reward(101)
        after = gamedata.item_count(35139)
        print("   第一次 -> ok=%s 发 %d 种；35139 %d -> %d"
              % (r1.get("ok"), len(r1.get("items") or []), before, after))
        if not r1.get("ok"):
            fails.append("首通奖励第一次就领不到: %s" % r1.get("reason"))
        if after <= before:
            fails.append("首通奖励没真的进背包")
        r2 = draw_first_finish_reward(101)
        print("   第二次 -> ok=%s reason=%s" % (r2.get("ok"), r2.get("reason")))
        if r2.get("ok"):
            fails.append("首通奖励重复领取没被拦")
        if gamedata.item_count(35139) != after:
            fails.append("被拒的那次却发了道具")
        # 未达成首通时也不能领
        s["finishCopy"] = []
        s["firstClearId"] = []
        s["hasDrawRewardFirstClear"] = []
        us.mark()
        r3 = draw_first_finish_reward(104)
        print("   未通关直接领 104 -> ok=%s reason=%s" % (r3.get("ok"), r3.get("reason")))
        if r3.get("ok"):
            fails.append("没通关就领到了首通奖励")

        print()
        print("⑪ Sweep 字节可解析，且未通关时被拒")
        s["finishCopy"] = []
        us.mark()
        bad_s = sweep(TYPE_DIFFICULT, 101)
        print("   未通关扫荡 101 -> ok=%s reason=%s"
              % (bad_s.get("ok"), bad_s.get("reason")))
        if bad_s.get("ok"):
            fails.append("未通关却允许扫荡")
        s["finishCopy"] = [101]
        us.mark()
        ok_s = sweep(TYPE_DIFFICULT, 101)
        print("   通关后扫荡 101 -> ok=%s 得 %d 种"
              % (ok_s.get("ok"), len(ok_s.get("items") or [])))
        if not ok_s.get("ok"):
            fails.append("通关后扫荡被拒: %s" % ok_s.get("reason"))
        sr = sc_sweep(ok_s)
        fs4, u4 = sdp.parse_struct(sr)
        print("   22420 %dB 解析 %d/%d" % (len(sr), u4, len(sr)))
        if u4 != len(sr):
            fails.append("22420 解析不完整")
        t4 = fs4[0].value if fs4 and fs4[0].typ == T_SBEG else fs4
        tags4 = {f.tag for f in t4}
        print("   22420 tag %s（应含 0/1/2/3）" % sorted(tags4))
        if not {0, 1, 2, 3} <= tags4:
            fails.append("22420 缺字段: %s" % sorted(tags4))
        # m_SweepUnlock=0 的副本必须拒绝
        bad0 = sweep(TYPE_SPECIALROLE, 3001)
        print("   扫荡 3001（m_SweepUnlock=0）-> ok=%s reason=%s"
              % (bad0.get("ok"), bad0.get("reason")))
        if bad0.get("ok"):
            fails.append("m_SweepUnlock=0 的副本被允许扫荡")

        print()
        print("⑫ 坐骑：必须在 m_CanChooseMount 列表里")
        allow = can_choose_mounts(TYPE_DIFFICULT)
        print("   类型1 可选坐骑 %s" % allow)
        if allow != [1, 2, 3, 4, 5]:
            fails.append("类型1 的 m_CanChooseMount 不是 [1..5]: %s" % allow)
        bad_m = choose_mount(TYPE_DIFFICULT, 101)
        print("   给类型1 选 101 -> ok=%s reason=%s"
              % (bad_m.get("ok"), bad_m.get("reason")))
        if bad_m.get("ok"):
            fails.append("不在可选列表的坐骑被放行")
        ok_m = choose_mount(TYPE_DIFFICULT, 3)
        print("   给类型1 选 3 -> ok=%s" % ok_m.get("ok"))
        if not ok_m.get("ok"):
            fails.append("可选列表内的坐骑被拒")
        if 3 not in [int(x) for x in (us.srpg().get("unlockMountId") or [])]:
            fails.append("选了坐骑没记进 unlockMountId")
        mr = sc_mount(ok_m)
        _f5, u5 = sdp.parse_struct(mr)
        if u5 != len(mr):
            fails.append("22414 解析不完整")

        print()
        print("⑬ 事件奖励按 ESRPGMutualType 分流（Pickup / TimeLine）")
        pick = None
        for d in union_cfg.dicts("SRPGEvent"):
            mut = union_cfg.split_ints(d.get("m_MutualType"))
            if len(mut) >= 2 and int(mut[0]) == MUTUAL_PICKUP:
                pick = int(d.get("m_ID"))
                break
        print("   一个 Pickup 型事件: %s -> 奖励 %s"
              % (pick, event_rewards(pick) if pick else []))
        if pick and not event_rewards(pick):
            fails.append("Pickup 型事件取不到奖励（分流逻辑坏了）")
        print("   不存在的 baseId 999999 -> %s" % (event_rewards(999999),))
        if event_rewards(999999):
            fails.append("不存在的事件返回了奖励")

        print()
        print("⑭ handlers 契约 + pushes 幂等清账")
        ensure_init()
        ctx = {"cs": b""}
        body, label = h_init(ctx)
        print("   h_init -> %s" % label)
        if not isinstance(body, bytes):
            fails.append("h_init 没返回 bytes")
        fsi, ui = sdp.parse_struct(body)
        if ui != len(body):
            fails.append("h_init 的字节解析不完整")
        out1 = pushes(OP_INIT_CS, ctx)
        print("   pushes #1 -> %d 条 %s" % (len(out1), [o[0] for o in out1]))
        out2 = pushes(OP_INIT_CS, ctx)
        print("   pushes #2 -> %d 条（必须 0，否则是阶段487 的累积 bug）" % len(out2))
        if out2:
            fails.append("pushes 没清账（会累积重发）")
        for _op, _body, _lab in out1:
            _f, _u = sdp.parse_struct(_body)
            if _u != len(_body):
                fails.append("%s 解析不完整" % _lab)

        print()
        print("⑮ 选副本的推送族（20197 与 22402 同构）")
        # 1002 的前置是 1001，先把它打通（这一条专门测推送，不重复测闸门）
        s["finishCopy"] = sorted({1001, 1002})
        us.mark()
        ctx2 = {"cs": proto2.enc(OP_CHOOSE_CS, {"iCopyType": TYPE_DIFFICULT,
                                                "iCopyId": 1002})}
        _b2, lab2 = h_choose_copy(ctx2)
        print("   h_choose_copy(1002) -> %s" % lab2)
        out3 = pushes(OP_CHOOSE_CS, ctx2)
        print("   pushes -> %d 条 %s" % (len(out3), [o[0] for o in out3]))
        if not out3:
            fails.append("选副本没产出推送")
        if PUSH_CHOOSE not in [o[0] for o in out3]:
            fails.append("选副本没推 20197")
        out4 = pushes(OP_CHOOSE_CS, ctx2)
        if out4:
            fails.append("选副本的 pushes 没清账")
        p97 = push_choose()
        _f6, u6 = sdp.parse_struct(p97)
        print("   20197 %dB 解析 %d/%d" % (len(p97), u6, len(p97)))
        if u6 != len(p97):
            fails.append("20197 解析不完整")
        _t6 = _f6[0].value if _f6 and _f6[0].typ == T_SBEG else _f6
        if 9 not in {f.tag for f in _t6}:
            fails.append("20197 没带 vCopyTypes")

        print()
        print("⑯ 周重置：只清 m_IsWeekReset=1 的已通关标记，不动已领记录")
        s = us.srpg()
        s["finishCopy"] = [101, 1001, 102]
        s["hasDrawRewardFirstClear"] = [101]
        s["weekIndex"] = 0
        us.mark()
        rows = maybe_reset()
        print("   重置后 finishCopy=%s（应保留 1001，因为它 m_IsWeekReset=0）"
              % (us.srpg().get("finishCopy"),))
        print("   已领首通记录 %s（必须还在）"
              % (us.srpg().get("hasDrawRewardFirstClear"),))
        if 1001 not in [int(x) for x in (us.srpg().get("finishCopy") or [])]:
            fails.append("周重置误清了非周重置副本 1001")
        if 101 in [int(x) for x in (us.srpg().get("finishCopy") or [])]:
            fails.append("周重置没清周重置副本 101")
        if 101 not in [int(x) for x in (us.srpg().get("hasDrawRewardFirstClear") or [])]:
            fails.append("周重置误清了已领首通记录（会变成无限刷）")
        if not rows:
            fails.append("maybe_reset 没报出被重置的副本类型")
        # 幂等：再跑一次不该再动
        again = maybe_reset()
        print("   再跑一次 -> %d 条（必须 0）" % len(again))
        if again:
            fails.append("maybe_reset 不幂等")

        print()
        print("⑰ on_stage_finish 接线（关卡 -> 副本）")
        s["finishCopy"] = []
        s["firstClearId"] = []
        us.mark()
        hit = on_stage_finish(4109006)      # SRPGFirstClear#1，m_CopyID=101
        print("   通关 4109006 -> %s；finishCopy=%s"
              % (hit, us.srpg().get("finishCopy")))
        if not hit:
            fails.append("SRPG 关卡通关没记进 finishCopy")
        nost = on_stage_finish(1001003)     # 普通主线关
        print("   通关 1001003（普通关）-> %s" % nost)
        if nost:
            fails.append("普通主线关被当成了 SRPG 副本")

        print()
        print("⑱ 全部 SC 字节都能完整解析")
        scs = [
            (OP_INIT_SC, sc_init()),
            (OP_CHOOSE_SC, sc_choose({"copyType": 1, "copyId": 101, "reChoose": 0})),
            (OP_FIRSTREWARD_SC, sc_first_finish_reward({"copyId": 101})),
            (OP_COPYREWARD_SC, sc_copy_reward({"copyType": 1})),
            (OP_MOUNT_SC, sc_mount({"copyType": 1, "mountId": 3})),
            (OP_EVENT_SC, sc_event({"eventUid": 5, "ok": True,
                                    "items": [(1, 100)]})),
            (OP_TRIGGER_SC, sc_trigger({"eventUid": 5, "ok": True, "items": []})),
            (OP_POS_SC, sc_position(1)),
            (OP_RANK_SC, sc_rank(get_rank(0))),
            (OP_SWEEP_SC, sc_sweep({"copyType": 1, "copyId": 101,
                                    "items": [(1, 100)]})),
        ]
        for op_id, body in scs:
            fsx, ux = sdp.parse_struct(body)
            tag_ok = (ux == len(body))
            print("   %d %-4s %dB 解析 %d/%d"
                  % (op_id, "OK" if tag_ok else "!!", len(body), ux, len(body)))
            if not tag_ok:
                fails.append("%d 解析不完整" % op_id)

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
