# -*- coding: utf-8 -*-
"""功能入口解锁（阶段482）—— 让主城底部的「主线 / 商店 / 英雄 / 召唤 / 公会 / 魔兵…」能点开。

=================================================================
【问题】用户点主城底部的「主线」按钮，只弹一条「功能暂未开启」。
=================================================================

【判断链（客户端 Lua 反汇编，逐条确证）】
    UI/Form_MainCity:IsFunctionUnlock_Quest()
      -> mtFunctionData():IsUnlock(MTTD.Function_Quest)          -- 8
         -> FunctionData:_CheckUnlock(cfg)
            -> mtActivityData():GetFunctionData(funcId)           ← **数据源**
            -> FunctionData:_CheckCondition(vCondition, iConditionRelation)

【`Function_Quest = 8` —— 两条独立证据】
  · `sdplua/ProtoGameFunction` 反汇编 @0014-0021：
        SETTABLE R[3][K6='Function_MainScene']=K7=1 …
        SETTABLE R[3][K20='Function_Quest']=K21=8
  · 运行时探针 `_docs/rqunlock.out`：`Function_Quest=8`（且 1..40 共 40 个常量）

【为什么按钮是灰的】
  `CData_Func`（242 行，离线 muf 导出 `_docs/muf_export/Func.json`）里
  **`m_FuncId=8` 的 `m_LockState=1`** —— 语义是「默认锁定，等业务层把开关送来」。
  `m_LockState=1` 的入口共 **26 个**：8 主线 / 11 商店 / 12 英雄 / 13 召唤 /
  36 公会 / 143 魔兵 / 58 万神殿 / 49 竞技场 / 45 图鉴 …

【数据源到底在哪 —— 这一条是本阶段最关键的一步，走错过一次】
  ✗ 第一次尝试：`10102 Cmd_Role_Init_SC` 的 `vFunctionControl`（tag 100，
    元素 `ActClientFuncEntranceControlmFunctionControl`）。
     编码完全正确（与 proto2 逐字节对拍通过），但**实测无效**：
     它进的是 `PlayerData.m_FunctionControlMap`（A 表），
     而 `FunctionData:_CheckUnlock` 读的是 `mtActivityData:GetFunctionData`（B 表）——
     **两条不同的路**。探针实测 `GetFunctionData(8) = nil`。

  ✓ 真正的数据源：**活动 34（ActivityType_FuncEntranceControl）**
     `GameData/ActivityDataImpl/ActivityData_FuncEntranceControl` 反汇编：
         main/3  __ParseSelfData  : m_ActData34.ClientParamLua = unserialize(sClientParamLua)
                                    m_ActData34.mActivityControl = { ... 按 iFuncId 整理 ... }
         main/7  GetFunctionData  : pairs(m_ActData34.mActivityControl) 找 iFuncId == funcId
     客户端注释里的 `m_ActData34` 就是「活动类型 34」的惯例命名
     （同族：ModuleControl→m_ActData6 / SmallButtonJump→m_ActData25 /
       ShopRecommendList→m_ActData26 / ShopPutOnTime→m_ActData28）。

【`sClientParamLua` 到底是什么格式 —— 已定案】
  `common/functions` 反汇编 main/51：
        load(string.format("do local _ =%s return _ end"), "table.unserialize", "t", _G)
  => **就是一段 Lua 表字面量**，客户端 `load()` 直接求值。
  所以服务端只要发：
        {mFunctionControl={ {iFuncId=8,iOpenState=1,iConditionRelation=1}, … }}
  客户端就得到 `param.mFunctionControl` 数组，逐条整理进 `mActivityControl`。

【iOpenState 语义（反汇编确证）】
  `GameData/FunctionData` main/8：`iOpenState <= 0 → return false`；`> 0 → 继续查条件`。
  => 填 1 = 已开启。

【条件留空是否安全】
  `sCondition` 留空 → `vCondition = {}` → `_CheckCondition({}, 1)`。
  AND 关系下空表应返回 true，但这一条**没有逐指令抠到底**，所以：
    · 由实机探针 `mtFunctionData():IsUnlock(8)` 给结论
    · 若为 false，再把 `sCondition` 填成必然成立的条件即可（本模块留了接口）

【开关】
  WOR_FUNC_UNLOCK=progressive（默认）按本地关卡进度开放入口
  WOR_FUNC_UNLOCK=all      显式解锁 CData_Func 里所有 m_LockState=1 的入口
  WOR_FUNC_UNLOCK=quest    只解锁 8（主线/任务）
  WOR_FUNC_UNLOCK=0        不发活动（= 阶段481 行为，出问题就退这一档）
  WOR_FUNC_IDS=8,12,13     直接指定 id（优先级最高）
  WOR_ACT_FUNCTRL_TYPE=34  活动类型号（万一 34 不对，一行改）

自检：python func_unlock.py
"""
import io
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")

from sdp import w_header, w_varint, w_sbeg, w_send, w_pos, T_VEC

# ---------------------------------------------------------------- 常量
# 10102 的字段 tag（阶段482 已证伪这条路径，保留编码能力仅供对照）
TAG_VFUNC = 100
F_FUNCID = 0
F_RELATION = 1
F_OPENSTATE = 3

# 活动类型：ActivityType_FuncEntranceControl
#   证据：ActivityData_FuncEntranceControl 内部用 `m_ActData34` 命名（同族模块后缀=类型号）
ACT_TYPE_DEFAULT = 34
ACT_ID = 34          # iActivityId 用一个稳定值即可，客户端按 iActivityType 归集

# 条件串：`<条件类型>,<参数>[;…]`
#   类型值来自 `common/defines` 的 `FunctionUnLockCond`（反汇编 @4102-4110，NEWTABLE C=18）：
#       StageId = 0, RoleLevel = 1, QuestId = 2, GuideId = 3, …
#   选 RoleLevel + 参数 1 —— 玩家等级恒 >= 1，恒真。
#   Omitted sCondition becomes tostring(nil) in native string.split, producing
#   an invalid condition. Explicit "" instead yields an empty condition vector;
#   use that only for the unconditional dismissal and summon-storage switches.
COND_ROLE_LEVEL = "1,1"

# 时间开关（mTimeSwitchFunctionControl）—— 补上它才算真正解锁。
#
# 【为什么必须要它】`FunctionData:_CheckUnlock` 的第一步是
#       local t = self:_CheckTimelineWithCondition(funcId)
#       if t == nil then return t end          -- ← 返回 **nil**，不是 true
#   （字节码 main/8 @0011-0016：EQ + JMP +1 + RETURN R3，反汇编确证）
#   `t` 来自 `m_TimelineData[funcId]`，而这张表只有 `InitTimelineData` 会填，
#   数据源就是活动 34 的 `mTimeSwitchFunctionControl`。
#   ⇒ **只发 mFunctionControl 不够**：IsUnlock 会停在 nil（实测 rq482c/rq482d）。
#
# 【iOpenState 必须填 2】
#   `FunctionData:InitTimelineData` 反汇编 main/1 @0040-0045：
#       R10 = data.iOpenState
#       EQ  R10, 2            -- iOpenState == 2 ?
#       m_TimelineData[iFuncId] = (iOpenState == 2)      -- ★ 无条件写这一条
#
#   实测过 0 与 2 两档（`_docs/rq483b.out` / `_docs/rq483c.out`）：
#     填 2 → m_TimelineData[8]=true  → IsUnlock(8)=207（已解锁）+ GetUnlocking(8)=true
#     填 0 → m_TimelineData[8]=false → IsUnlock(8)=**false**（锁着）+ GetUnlocking(8)=false
#   ⇒ 在客户端这两件事是**绑在一起的**：`IsUnlock` 内部不只看 `_CheckUnlock` 的返回值，
#     还要求时间开关为 true。所以**没法只要解锁、不要「正在解锁」标记**。
#   结论：解锁优先，填 2。
#
#   顺带排除掉的两条（都实测过，别再试）：
#     · `GetAllUnlocking(Base)` = 0 ⇒ **不会**弹 Form_FunctionUnlock 解锁窗
#     · 新手引导那套（GameGuide）本来就全结束了：
#       IsRunningGuide=false，IsMissionGuideEnd/IsQuestGuideEnd/IsStoryGuideEnd/
#       IsSingletonGuideEnd 全 true，m_saveData 171 项齐全
#     —— 也就是说用户看到的提示**既不是新手引导、也不是解锁弹窗**，
#        见 `_docs/阶段483_主城引导排查.md` 的结论表。
#
# 【时间必须是字符串】客户端用 `mtTimeData:GetServerTimesByStrYMDHMS` 解析，
#   正则在 `GameData/TimeData` main/13 @0003：
#       '(%d+)-(%d+)-(%d+) (%d+):(%d+):(%d+)'     =>  "YYYY-MM-DD HH:MM:SS"
#   传数字会让它 `log.error('时间格式错误')` 并 return（不崩，但那一条时间开关就丢了）。
TIME_BEGIN = "2020-01-01 00:00:00"
TIME_END = "2035-01-01 00:00:00"
TIMELINE_OPEN_STATE = 2

OPEN_STATE_ON = 1
COND_RELATION_AND = 1

_HERE = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(os.path.dirname(_HERE))
FUNC_JSON = os.environ.get(
    "WOR_FUNC_JSON",
    os.path.join(_PROJECT_ROOT, "_docs", "muf_export", "Func.json"))

QUEST_ONLY = [8]      # Function_Quest

# 官服新号在 N1-3 尚未通关时，主城只开放英雄入口。其它入口是否显示锁图标
# 仍由客户端自己的 Func 配置决定；服务端不能再用“等级 1”把它们全部判为已开放。
# 英雄入口和玩家信息页的“编辑展示阵容”在官服新号阶段都可用。
# 132 只控制展示阵容编辑按钮，不会提前开放其它主城系统。
# Achievement is default-open in CData_Func, but GetUnlocking still requires
# an activity-34 row and timeline entry before showing the player-detail tab.
PROGRESSIVE_EARLY_IDS = [12, 69, 81, 82, 106, 132, 134]  # Includes dismissal and summon overflow.

# 官服 1.6.46.841.1 的活动 34（FuncEntranceControl）原始条件。
# 数据来自官服 activitylocalNew.temp 的 mFunctionControl；不能再用一个 N1-3
# 门槛代替整张表，否则预览文字和实际开放时间都会与官服不一致。
#
# value = (iConditionRelation, sCondition)
# iConditionRelation: 0 = OR，1 = AND。当前表中的条件均为 StageId(0)。
OFFICIAL_UNLOCK_RULES = {
    3: (0, "0,1001009"),       # 仓库
    6: (0, "0,1001008"),       # Activity lobby (official ActivityType 34)
    8: (0, "0,1001009"),       # 任务
    11: (0, "0,1001009"),      # 商店
    13: (0, "0,1001009"),      # 召唤
    16: (0, "0,1002007"),      # 命运之路
    21: (0, "0,1002002"),      # 副本
    32: (0, "0,1004006"),      # 装备强化
    34: (0, "0,1004006"),      # 装备副本
    35: (0, "0,1002002"),      # Online rewards: CampNpc 20113's native N2-2 gate
    36: (0, "0,1003006"),      # 公会
    37: (0, "0,1003006"),      # 公会 Boss（沿用公会入口门槛）
    44: (0, "0,1002009"),      # Oracle Trials (official ActivityType 34)
    45: (0, "0,1002012"),      # 图鉴
    49: (0, "0,1005001"),      # 竞技场
    53: (0, "0,1004001"),      # 魔潮
    56: (0, "0,1005001"),      # Quick star-up: official activity-34 gate, N5-1
    58: (0, "0,1007008"),      # 万神殿
    64: (0, "0,1004001"),      # 技能随机升级
    65: (0, "0,1005008"),      # 觉醒商店
    68: (0, "0,1001003"),      # 对撞 PVP（旧入口）
    69: (0, "0,1003012"),      # 英雄遣散
    70: (0, "0,1007008"),      # 万神殿领奖
    71: (0, "0,1001002"),      # 兑换码
    72: (0, "0,1001001"),      # 账号切换
    73: (0, "0,1001001"),      # 新建账号
    74: (0, "0,1102012"),      # 神器
    75: (0, "0,1003006"),      # 公会任务
    87: (0, "0,1006004"),      # 虚空裂隙
    90: (0, "0,1001009"),      # Native newcomer activity overview
    103: (0, "0,1001009"),     # 英雄皮肤
    119: (0, "0,1102001"),     # 公会募捐
    128: (0, "0,4006018;0,4007018;0,4008018;"),  # 大秘境
    132: (0, "0,1001001"),     # 编辑展示英雄（离线新档保持提前可用）
    135: (0, "0,1008004"),     # Boss Rush
    140: (0, "0,1003006"),     # 周常公会 Boss
    143: (0, "0,1007008"),     # 魔兵
    145: (1, "0,4209016;0,4209116;0,4309001;0,4309101"),  # 虚空终章
    147: (0, "0,1004001"),     # 挑战营地
    # Offline: activate the implemented rule matcher with its backpack editor.
    # Without an activity-34 row, saved rules are ignored by IsRecommendEquip.
    148: (0, "0,1001009"),
    151: (0, "0,1005001"),     # 召唤石皮肤
    165: (0, "0,1001001"),     # 公会分红
    169: (0, "0,1007009"),     # 魔兵远征入口：N7-9 后开放练兵教学
    172: (0, "0,4006019;0,4007019;0,4008019;"),  # 策略爬塔
    185: (0, "0,1001009"),     # 装备背包
    202: (0, "0,1005001"),     # 营地换肤
    205: (1, "0,4006013;0,4007010;0,4008010;"),  # 批量换装
    206: (0, "0,4006018;0,4007018;0,4008018;0,1007008;"),  # 魔兵塔
    208: (0, "0,1008004"),     # 征战回廊
    209: (0, "0,4006019;0,4007019;0,4008019;"),  # DLC 玩法
    222: (0, "0,1008004"),     # 双子 Boss
    217: (0, "0,1008014"),     # 主线试炼（N8-14 后开放）
    10005: (0, "0,1007001"),   # Camp buildings and prosperity, N7-1
}

# 官服同阶段会把这些主城入口显示出来，但以锁图标覆盖。它们需要进入活动 34，
# 使用 iOpenState=0、未满足的真实关卡条件，并且不能进入时间线。这个组合会得到
# IsUnlock=false 和 IsForceClose=false，点击锁图标时客户端才会打开自带图片的
# Form_FunctionNoticeTip；若使用未满足的关卡条件，客户端会把它当作“强制关闭”，
# 只弹“当前功能暂未开启”的通用文字。若给它有效时间线，_CheckUnlock 会直接
# 返回时间线结果，反而把入口提前解锁。
PROGRESSIVE_EARLY_PREVIEW_CONDITIONS = {
    # Function_Quest 才是主城底部的“任务”。官服预览卡明确写着 N1-9；
    # Function_InternshipTask(16) 是另一套实习/命运之路功能，不能代替它。
    8: "0,1001009",
    11: "0,1001009",   # Function_Shop
    13: "0,1001009",   # Function_Lottery
    16: "0,1002007",   # Function_InternshipTask
    21: "0,1002002",   # Function_ResourceStage
    36: "0,1003006",   # Function_Union
    45: "0,1002012",   # Function_HerosGuide
    49: "0,1005001",   # Function_Arena
    53: "0,1004001",   # Function_TowerClimb
    58: "0,1007008",   # Function_DeityBeast
    74: "0,1102012",   # Function_Artifact
    143: "0,1007008",  # Function_Soldier
}

# These buttons are hidden by their own MainCity refresh methods while the
# function is locked. They still have to be sent with an unmet condition:
# IsUnlock() reads a client-side unlock cache, and omitting an id leaves an old
# account's cached unlock entry alive after creating a new save.
PROGRESSIVE_EARLY_HIDDEN_CONDITIONS = {
    fid: rule[1] for fid, rule in OFFICIAL_UNLOCK_RULES.items()
    if fid not in PROGRESSIVE_EARLY_PREVIEW_CONDITIONS
}

# 世界地图对象类入口：官服 activitylocalNew 里 172 为 iOpenState=0，且不在
# mTimeSwitchFunctionControl。未满足条件时若带 timeline + iOpenState=1，
# 客户端会照常渲染幽影尖塔。因此未开放时按官服形态下发：关闭且无时间线；
# 装备本 I/II/III 任一第 19 关通关后才进入 open_ids（带时间线）。
PROGRESSIVE_CLOSED_NO_TIMELINE_IDS = {
    172,  # Function_Strategy 幽影尖塔
}

# 官服 N1-3 前不会显示这些入口。它们仍需带未满足条件进入活动 34，促使
# GetAllUnlocking 清除旧账号留下的本地解锁缓存；对应主城刷新函数会把按钮隐藏。
PROGRESSIVE_EARLY_HIDDEN_IDS = {
    3,    # Function_Store（仓库显示还依赖它）
    32,   # Function_Equip_Intensify
    34,   # Function_Equip_Campaign
    53,   # Function_TowerClimb（挑战要塞的备用开放条件）
    87,   # Function_SRPG（虚空裂隙）
    145,  # Function_FinalSRPG（终章）
    147,  # Function_CampsiteChallenge
    185,  # Function_Backpack
    205,  # Function_EquipGroupStore
}

# ---------------------------------------------------------------- 阶段500 新增子系统
# 【为什么要单独一份清单，而不是只靠 locked_ids()】
#   `locked_ids()` 只收 `CData_Func.m_LockState == 1` 的入口（26 个）。
#   而阶段500 新接的这批玩法在 `Func` 表里**都是 m_LockState=0**（默认开）：
#       UnionBoss=37  TowerClimb=53  UnionWeekBoss=140  UnionTwoHeadsBoss=222
#       Strategy=172  SRPG=87  EquipSecret=128  BossRush=135  SoldierTower=206
#       GalleryOfWar=208  DLC=209  FinalSRPG=145  UnionRaise=119
#   但「默认开」≠「客户端认」。`FunctionData:_CheckUnlock` 的第一步是
#       local t = self:_CheckTimelineWithCondition(funcId)
#       if t == nil then return t end          -- 返回 nil
#   而 `m_TimelineData` 只有 `InitTimelineData(funcId)` 会填，数据源就是活动 34 的
#   `mTimeSwitchFunctionControl`。**没进这张表 = t 是 nil = IsUnlock 判假。**
#   ⇒ 所以这批必须**显式**放进活动 34，否则「功能暂未开启」原样复现。
#
# 证据：id 全部来自 `sdplua/ProtoGameFunction` 的常量表（键=Function_xxx，值=int），
#   反查脚本见 `_docs/阶段500_*`。名字对齐客户端：
#       Function_UnionBoss=37 / Function_UnionWeekBoss=140 / Function_UnionTwoHeadsBoss=222
#       Function_TowerClimb=53 / Function_Strategy=172 / Function_SRPG=87
#       Function_FinalSRPG=145 / Function_SoldierTower=206 / Function_EquipSecret=128
#       Function_BossRush=135 / Function_GalleryOfWar=208 / Function_DLC=209
#       Function_UnionRaise=119 / Function_UnionQuest=75 / Function_UnionBossPractice=127
#       Function_UnionDividends=165 / Function_Soldier=143 / Function_Equip_Campaign=34
#       Function_ResourceStage=21
S500_SUBSYSTEM_IDS = [
    21,    # Function_ResourceStage   资源本（装备本入口之一）
    34,    # Function_Equip_Campaign  装备本
    36,    # Function_Union           公会（已在 locked 里，重复无害）
    37,    # Function_UnionBoss       公会龙 ← 客户第 1 项
    75,    # Function_UnionQuest      公会任务
    87,    # Function_SRPG            SRPG 秘境
    119,   # Function_UnionRaise      公会募集
    127,   # Function_UnionBossPractice 公会 Boss 练习
    128,   # Function_EquipSecret     大秘境 ← 客户第 5 项
    135,   # Function_BossRush        BossRush
    140,   # Function_UnionWeekBoss   周 Boss ← 客户第 2 项
    143,   # Function_Soldier         魔兵（已在 locked 里）
    145,   # Function_FinalSRPG       终局 SRPG
    165,   # Function_UnionDividends  公会分红
    172,   # Function_Strategy        战术塔
    206,   # Function_SoldierTower    魔兵塔
    208,   # Function_GalleryOfWar    战功殿堂
    209,   # Function_DLC             DLC
    222,   # Function_UnionTwoHeadsBoss 双子 Boss
]


# ★★ 阶段513：皮肤类入口（三个，一个都不能少）★★
#
# 【为什么它们必须单列，而不是靠 locked_ids() 自动带上】
#   `locked_ids()` 只收 `CData_Func.m_LockState == 1` 的入口，而这三个的
#   `m_LockState` **都是 0（默认开）**。于是它们从来没进过活动 34
#   ⇒ `m_TimelineData[funcId]` 是 nil ⇒ `FunctionData:_CheckUnlock` 第一句
#   就 `return nil` ⇒ `GetUnlocking(...)` 恒假。
#
# 【客户端怎么用它 —— 这就是"角色界面没有换皮肤按钮"的根因】
#   `GameData/HeroData/HeroDataEx_Skin` proto#17 `_CheckHeroSkinState` 反汇编：
#       0000 NEWTABLE  R4 = {}
#       0001 mtFunctionData()
#       0003 R5 = self:GetUnlocking(MTTD.Function_HeroSkin, FunctionType.Base)
#       0011 TEST R5 / JMP ...
#       0013 TEST A=1 (hasAndShow) / ...
#       0015 mtHeroData()
#       0017 R5 = self:GetHeroCanShowSkin(baseId, sublimLevel, hasAndShow)
#   `Form_CharactorMain` proto#49/#103 拿它的返回值决定 `m_OpenSkin:SetActive(...)`。
#   ⇒ 103 未解锁 ⇒ **换肤按钮不出现**（用户报的第一句）。
#
# 【三个 id 的出处】
#   `dump.cs` 的 `FunctionID` 枚举（与 `sdplua/ProtoGameFunction` 常量表一致）：
#       Function_HeroSkin         = 103
#       Function_CampsiteNpcSkin  = 151
#       Function_CampSkinChange   = 202
#   151/202 是营地里 NPC 换装 / 营地外观切换，同一族，一起开掉免得
#   「营地里那个换装入口也点不动」变成下一轮的问题。
SKIN_FUNC_IDS = [
    103,   # Function_HeroSkin        英雄换肤（本轮主角）
    151,   # Function_CampsiteNpcSkin 营地 NPC 换肤
    202,   # Function_CampSkinChange  营地外观切换
]

# 英雄展示阵容编辑。该入口在 Func 表中默认开启，但仍需要进入活动 34 的
# 时间开关表，否则玩家信息页会隐藏官方的“编辑展示阵容”按钮。
HERO_SHOW_FUNC_IDS = [
    132,   # Function_TeamEditShow
]

KEY_ALTAR_UNLOCK_ITEM = 56307
KEY_ALTAR_FUNC_IDS = {59, 60, 61, 62, 63, 169}


def hero_show_extra_ids():
    """英雄展示编辑入口（WOR_HERO_SHOW_UNLOCK=0 可关闭）。"""
    if os.environ.get("WOR_HERO_SHOW_UNLOCK", "1") == "0":
        return []
    env = os.environ.get("WOR_HERO_SHOW_FUNC_IDS")
    if env:
        return sorted({int(x.strip()) for x in env.split(",")
                       if x.strip().lstrip("-").isdigit()})
    return list(HERO_SHOW_FUNC_IDS)


def skin_extra_ids():
    """阶段513 要额外塞进活动 34 的皮肤类入口（WOR_SKIN_UNLOCK=0 可关）。"""
    if os.environ.get("WOR_SKIN_UNLOCK", "1") == "0":
        return []
    env = os.environ.get("WOR_SKIN_FUNC_IDS")
    if env:
        return sorted({int(x.strip()) for x in env.split(",")
                       if x.strip().lstrip("-").isdigit()})
    return list(SKIN_FUNC_IDS)


def s500_extra_ids():
    """阶段500 要额外塞进活动 34 的入口 id（可用 WOR_S500_FUNC=0 关掉）。"""
    if os.environ.get("WOR_S500_FUNC", "1") == "0":
        return []
    env = os.environ.get("WOR_S500_FUNC_IDS")
    if env:
        return sorted({int(x.strip()) for x in env.split(",")
                       if x.strip().lstrip("-").isdigit()})
    return list(S500_SUBSYSTEM_IDS)


# ---------------------------------------------------------------- 配置
def load_func_table(path=None):
    p = path or FUNC_JSON
    try:
        t = json.load(io.open(p, encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        print("[func_unlock] 读 %s 失败: %s" % (p, e), file=sys.stderr)
        return []
    hdr = t.get("hdr") or []
    out = []
    for r in t.get("rows") or []:
        d = dict(zip(hdr, r))
        try:
            out.append({"m_FuncId": int(d.get("m_FuncId") or 0),
                        "m_LockState": int(d.get("m_LockState") or 0),
                        "m_ResPath": d.get("m_ResPath") or ""})
        except (TypeError, ValueError):
            continue
    return out


def locked_ids():
    return sorted(r["m_FuncId"] for r in load_func_table()
                  if r["m_LockState"] == 1 and r["m_FuncId"] > 0)


def mode():
    return os.environ.get("WOR_FUNC_UNLOCK", "progressive").strip().lower()


def act_type():
    try:
        return int(os.environ.get("WOR_ACT_FUNCTRL_TYPE", ACT_TYPE_DEFAULT))
    except ValueError:
        return ACT_TYPE_DEFAULT


def all_ids():
    """离线服已经实现的完整功能集；仅 all 或达到兼容门槛后使用。"""
    return sorted(set(locked_ids()) | set(s500_extra_ids()) |
                  set(skin_extra_ids()) | set(hero_show_extra_ids()) |
                  {35, 56, 69, 81, 82, 106, 113, 133, 134, 138, 148, 10005})


def _normalized_stage_scores(stage_scores=None):
    if stage_scores is None:
        try:
            import gamedata
            stage_scores = gamedata.stage_scores()
        except Exception as e:  # noqa: BLE001
            print("[func_unlock] 读取关卡进度失败，按新档锁定处理: %s" % e,
                  file=sys.stderr)
            stage_scores = {}
    out = {}
    for key, value in (stage_scores or {}).items():
        try:
            out[int(key)] = int(value or 0)
        except (TypeError, ValueError):
            continue
    return out


def _stage_condition_met(relation, condition, scores):
    """判断官服活动 34 的 StageId 条件是否已满足。"""
    results = []
    for segment in str(condition or "").split(";"):
        fields = [x.strip() for x in segment.split(",") if x.strip()]
        if not fields:
            continue
        if len(fields) != 2 or fields[0] != "0":
            # 本模块只拥有关卡进度，未知条件不能冒险判为已完成。
            results.append(False)
            continue
        try:
            results.append(int(scores.get(int(fields[1]), 0) or 0) > 0)
        except (TypeError, ValueError):
            results.append(False)
    if not results:
        return False
    return all(results) if int(relation) == COND_RELATION_AND else any(results)


def progressive_ids(stage_scores=None):
    """按官服逐功能条件返回当前已开放的入口。"""
    scores = _normalized_stage_scores(stage_scores)
    ids = set(PROGRESSIVE_EARLY_IDS)
    for fid, (relation, condition) in OFFICIAL_UNLOCK_RULES.items():
        if _stage_condition_met(relation, condition, scores):
            ids.add(fid)
    try:
        import feature_gates
        if feature_gates.has_marlik_slab():
            ids.update(KEY_ALTAR_FUNC_IDS)
    except Exception:  # noqa: BLE001
        pass
    return sorted(ids)


def progressive_locked_conditions(stage_scores=None):
    """返回尚未满足的入口及其官服关卡条件。"""
    scores = _normalized_stage_scores(stage_scores)
    open_ids = set(progressive_ids(scores))
    return {fid: rule[1] for fid, rule in OFFICIAL_UNLOCK_RULES.items()
            if fid not in open_ids
            and fid not in PROGRESSIVE_EARLY_PREVIEW_CONDITIONS}


def progressive_preview_conditions(stage_scores=None):
    """返回应显示官方图文解锁预览的入口及其尚未满足的条件。"""
    scores = _normalized_stage_scores(stage_scores)
    open_ids = set(progressive_ids(scores))
    return {fid: condition
            for fid, condition in PROGRESSIVE_EARLY_PREVIEW_CONDITIONS.items()
            if fid not in open_ids}


def target_ids():
    env = os.environ.get("WOR_FUNC_IDS")
    if env:
        out = [int(x.strip()) for x in env.split(",")
               if x.strip().lstrip("-").isdigit()]
        if out:
            return sorted(set(out))
    m = mode()
    if m in ("0", "off", "none", ""):
        # ★ 阶段500：mode=0 是「关掉功能解锁」的退路，**连新子系统也一起关**
        #   —— 退路要退得干净，否则「关不掉某个子系统」本身就是新 bug。
        return []
    if m == "quest":
        # quest 档：不要新子系统（它的语义是「只开主线」）
        return list(QUEST_ONLY)
    if m == "progressive":
        # Default-open workshop and four-star dismissal switches need timelines.
        return sorted(set(progressive_ids()) | {113, 133, 138})
    # all / ri 档：锁定入口、新子系统、皮肤族和英雄展示编辑入口取并集。
    return all_ids()


# ---------------------------------------------------------------- ① 活动数据（真正生效的那条）
def client_param_lua(ids, open_state=OPEN_STATE_ON, relation=COND_RELATION_AND,
                     cond=None, locked_conditions=None,
                     preview_locked_conditions=None):
    """`sClientParamLua` 的内容 —— 一段 Lua 表字面量（客户端 load 求值）。

    客户端解析（`ActivityData_FuncEntranceControl.__ParseSelfData` 反汇编）：
        param = table.unserialize(sClientParamLua)     -- load("do local _ =%s return _ end")
        for _, fc in ipairs(param.mFunctionControl) do
            fc.vCondition = {}
            for _, seg in ipairs(string.split(fc.sCondition, ";")) do   -- 多条条件
                ... string.split(seg, ",") -> tonumber -> 塞进 fc.vCondition
            end
        end
    `sCondition` 必须显式提供；条件可用 `<类型>,<参数>`，无条件开关用空串。
    """
    cond = COND_ROLE_LEVEL if cond is None else cond
    parts = []
    for i in (ids or []):
        s = "{iFuncId=%d,iOpenState=%d,iConditionRelation=%d" % (
            int(i), int(open_state), int(relation))
        if int(i) in (69, 134):
            # The native parser always string.split(sCondition, ';').
            s += ',sCondition=""'
        elif cond:
            s += ',sCondition="%s"' % cond
        s += "}"
        parts.append(s)
    open_ids = {int(i) for i in (ids or [])}
    preview_conditions = {
        int(i): value for i, value in
        (preview_locked_conditions or {}).items() if int(i) not in open_ids
    }
    preview_ids = set(preview_conditions)
    for i, preview_cond in sorted(preview_conditions.items()):
        entry_relation = OFFICIAL_UNLOCK_RULES.get(i, (relation, ""))[0]
        parts.append(
            '{iFuncId=%d,iOpenState=0,iConditionRelation=%d,sCondition="%s"}'
            % (i, int(entry_relation), preview_cond))
    for i, locked_cond in sorted((locked_conditions or {}).items()):
        if int(i) in open_ids or int(i) in preview_ids:
            continue
        entry_relation = OFFICIAL_UNLOCK_RULES.get(int(i), (relation, ""))[0]
        entry_state = (0 if int(i) in PROGRESSIVE_CLOSED_NO_TIMELINE_IDS
                       else int(open_state))
        parts.append(
            '{iFuncId=%d,iOpenState=%d,iConditionRelation=%d,sCondition="%s"}'
            % (int(i), entry_state, int(entry_relation), locked_cond))

    # 时间开关只发给开放入口和强制隐藏入口。图文预览入口必须没有 timeline：
    # 这样 _CheckUnlock 才继续读取 iOpenState=0 并返回 false，同时 IsForceClose
    # 因 timeline=nil 且 iOpenState=0 返回 false。
    tl = []
    timeline_ids = open_ids | {int(i) for i in (locked_conditions or {})
                               if int(i) not in PROGRESSIVE_CLOSED_NO_TIMELINE_IDS}
    for i in sorted(timeline_ids):
        tl.append('{iFuncId=%d,iOpenState=%d,iBeginTime="%s",iEndTime="%s"}'
                  % (int(i), TIMELINE_OPEN_STATE, TIME_BEGIN, TIME_END))
    return "{mFunctionControl={%s},mTimeSwitchFunctionControl={%s}}" % (
        ",".join(parts), ",".join(tl))


def activity_row(ids=None, now=None, act_id=None, a_type=None):
    """一条 CmdActivityData（活动 34），值都能被客户端 __ParseBaseData 吃下。"""
    use_progressive_defaults = ids is None and mode() == "progressive"
    ids = target_ids() if ids is None else ids
    locked_conditions = (progressive_locked_conditions()
                         if use_progressive_defaults else {})
    preview_locked_conditions = (progressive_preview_conditions()
                                 if use_progressive_defaults else {})
    if not ids and not locked_conditions and not preview_locked_conditions:
        return None
    t = int(now or time.time())
    return {
        "iActivityId": int(ACT_ID if act_id is None else act_id),
        "iActivityType": int(act_type() if a_type is None else a_type),
        "sTitle": "功能开放",
        "sBriefDesc": "",
        "sDetailDesc": "",
        "sIcon": "",
        "iBeginTime": t - 86400,
        "iEndTime": t + 86400 * 365,
        "iShowTimeBegin": t - 86400,
        "iShowTimeEnd": t + 86400 * 365,
        "iMinLevel": 0,
        "iMaxLevel": 0,
        "bShowInList": 0,          # 不进活动列表（它只是内部开关，不该出现在活动页）
        "bShowOnLogin": 0,         # 不在登录时弹窗
        "sClientParamLua": client_param_lua(
            ids, locked_conditions=locked_conditions,
            preview_locked_conditions=preview_locked_conditions),
    }


def act_list_sc():
    """50002 Cmd_Act_GetList_SC 的 body（vActivity 里放功能开放那一条）。"""
    row = activity_row()
    if row is None:
        return None
    return {"vActivity": [row]}


def summary():
    ids = set(target_ids())
    rows = {r["m_FuncId"]: r for r in load_func_table()}
    return {"mode": mode(), "type": act_type(), "count": len(ids),
            "ids": [(i, (rows.get(i) or {}).get("m_ResPath") or "")
                    for i in sorted(ids)]}


# ---------------------------------------------------------------- ② 10102 的 vFunctionControl（已证伪）
def build_payload(ids, open_state=OPEN_STATE_ON, relation=COND_RELATION_AND):
    """10102 vFunctionControl 的整段字节。

    ★ 保留这段编码能力，但**默认不下发** —— 实测它进 PlayerData.m_FunctionControlMap，
      而功能解锁判定读的是 mtActivityData，两者不是同一张表（见模块头）。
      `WOR_FUNC_UNLOCK=ri` 时才发，用于对照实验。
    """
    ids = [int(x) for x in (ids or []) if int(x) > 0]
    if not ids:
        return b""
    out = bytearray()
    out += w_header(TAG_VFUNC, T_VEC)
    out += w_varint(len(ids))
    for fid in ids:
        body = bytearray()
        body += w_pos(F_FUNCID, fid)
        if relation:
            body += w_pos(F_RELATION, int(relation))
        body += w_pos(F_OPENSTATE, int(open_state))
        out += w_sbeg(0) + bytes(body) + w_send(0)
    return bytes(out)


def role_init_fields():
    """给 10102 用。默认返回 {}（这条路径已被实测证伪，见模块头）。"""
    if mode() != "ri":
        return {}
    raw = build_payload(target_ids())
    return {"vFunctionControl": raw} if raw else {}


# ---------------------------------------------------------------- 自检
def _selftest():
    fails = []
    print("① CData_Func")
    rows = load_func_table()
    lk = locked_ids()
    print("   共 %d 行，m_LockState=1 的 %d 个" % (len(rows), len(lk)))
    print("   锁定 id：%s" % lk)
    byid = {r["m_FuncId"]: r for r in rows}
    f8 = byid.get(8) or {}
    print("   funcId=8 -> lock=%s res=%s"
          % (f8.get("m_LockState"), f8.get("m_ResPath")))
    if f8.get("m_LockState") != 1 or f8.get("m_ResPath") != "main_icon_task":
        fails.append("funcId=8 的前提变了: %s" % (f8,))
    if 8 not in lk:
        fails.append("8 不在锁定列表")

    print()
    print("② sClientParamLua（给客户端 load 求值的那段）")
    s = client_param_lua([8, 12])
    print("   %r" % s)
    if "mFunctionControl" not in s or "iFuncId=8" not in s:
        fails.append("client_param_lua 格式不对")
    if not (s.startswith("{") and s.endswith("}")):
        fails.append("不是 Lua 表字面量")
    # 形状自检：括号配平 + 不含换行（load 能吃，但保持单行便于排查）
    if s.count("{") != s.count("}") or "\n" in s:
        fails.append("括号不配平或含换行")

    print()
    print("③ 活动行（CmdActivityData）")
    row = activity_row([8])
    print("   %s" % json.dumps(row, ensure_ascii=False)[:220])
    import proto2
    spec = {f["name"] for f in (proto2.struct_fields("CmdActivityData") or [])}
    unknown = [k for k in row if k not in spec]
    print("   字段全部存在于 CmdActivityData: %s（多余 %s）" % (not unknown, unknown))
    if unknown:
        fails.append("有字段名不在 CmdActivityData 里: %s" % unknown)
    if row["iActivityType"] != act_type():
        fails.append("iActivityType 不对")

    print()
    print("④ 50002 载荷可解析")
    body = act_list_sc()
    print("   元素数 %d" % len(body["vActivity"]))
    from sdp import parse_struct, T_SBEG, T_VEC
    # 用 proto2 编成真实字节再解析回来
    raw = proto2.enc_wrap(50002, body)
    fs, used = parse_struct(raw)
    print("   编码 %dB，解析 %d/%d" % (len(raw), used, len(raw)))
    if used != len(raw):
        fails.append("50002 编码解析长度不符")
    print("   字节前 80: %s" % raw.hex(" ")[:80])

    print()
    print("⑤ 开关")
    for m in ("progressive", "all", "quest", "0", "ri"):
        os.environ["WOR_FUNC_UNLOCK"] = m
        ids = target_ids()
        ri = role_init_fields()
        print("   %-6s -> ids=%-3d role_init_fields=%s"
              % (m, len(ids), list(ri.keys()) or "{}"))
        if m == "0" and (ids or ri):
            fails.append("mode=0 仍有输出")
        if m == "quest" and ids != [8]:
            fails.append("mode=quest 不是只有 8")
        if m == "all" and len(ids) < 20:
            fails.append("mode=all 太少: %d" % len(ids))
        if m == "progressive" and ids != sorted(set(progressive_ids()) | {113, 133}):
            fails.append("mode=progressive 没有按关卡进度生成")
        if m == "ri" and "vFunctionControl" not in ri:
            fails.append("mode=ri 没给 vFunctionControl")
    if progressive_ids({}) != [12, 69, 81, 82, 106, 132, 134]:
        fails.append("新档默认开放功能与英雄/玩家信息配置不符")
    if progressive_locked_conditions({}).get(135) != '0,1008004':
        fails.append("首领之书缺少 N8-4 主线解锁限制")
    if 82 not in all_ids():
        fails.append("all 模式遗漏玩家成就入口 82")
    before_n13 = set(progressive_ids(
        {1001001: 3, 1001002: 3, 1001003: 0}))
    visible_before_n13 = before_n13 & set(
        PROGRESSIVE_EARLY_PREVIEW_CONDITIONS)
    if visible_before_n13:
        fails.append("N1-3 未通关时提前开放了主城功能: %s" %
                     sorted(visible_before_n13))
    n13_ids = set(progressive_ids({1001003: 3}))
    if 8 in n13_ids or 11 in n13_ids or 13 in n13_ids or 36 in n13_ids:
        fails.append("N1-3 后提前开放了任务/商店/召唤/公会")
    n19_ids = set(progressive_ids({1001009: 3}))
    for fid in (3, 8, 11, 13, 103, 185):
        if fid not in n19_ids:
            fails.append("funcId=%d 在官服 N1-9 门槛后仍未开放" % fid)
    if 21 in progressive_ids({1002001: 3}):
        fails.append("副本在 N2-2 前被提前开放")
    if 21 not in progressive_ids({1002002: 3}):
        fails.append("副本在 N2-2 后仍未开放")
    if 36 in progressive_ids({1003005: 3}):
        fails.append("公会在 N3-6 前被提前开放")
    if 36 not in progressive_ids({1003006: 3}):
        fails.append("公会在 N3-6 后仍未开放")
    if 143 in progressive_ids({1007007: 3}):
        fails.append("魔兵在 N7-8 前被提前开放")
    if 143 not in progressive_ids({1007008: 3}):
        fails.append("魔兵在 N7-8 后仍未开放")
    if 74 in progressive_ids({1102011: 3}):
        fails.append("神器在 H2-12 前被提前开放")
    if 74 not in progressive_ids({1102012: 3}):
        fails.append("神器在官服 H2-12 门槛后仍未开放")

    early_locked = progressive_locked_conditions({})
    early_preview = progressive_preview_conditions({})
    if early_preview != PROGRESSIVE_EARLY_PREVIEW_CONDITIONS:
        fails.append("新档图文预览入口不完整: %s" % sorted(early_preview))
    preview_lua = client_param_lua(
        progressive_ids({}), locked_conditions=early_locked,
        preview_locked_conditions=early_preview)
    for preview_id in sorted(PROGRESSIVE_EARLY_PREVIEW_CONDITIONS):
        expected = "iFuncId=%d,iOpenState=0" % preview_id
        if expected not in preview_lua:
            fails.append("图文预览入口 %d 没有使用 iOpenState=0" % preview_id)
        expected_cond = 'sCondition="%s"' % early_preview[preview_id]
        row_start = preview_lua.find(expected)
        row_end = preview_lua.find("}", row_start)
        if expected_cond not in preview_lua[row_start:row_end]:
            fails.append("图文预览入口 %d 没有使用真实关卡条件" % preview_id)
        timeline_lua = preview_lua.split("mTimeSwitchFunctionControl=", 1)[-1]
        if ("iFuncId=%d," % preview_id) in timeline_lua:
            fails.append("图文预览入口 %d 被错误加入时间线" % preview_id)
    early_timeline = (set(progressive_ids({})) | set(early_locked) |
                      set(early_preview))
    missing_cache_purge = sorted(PROGRESSIVE_EARLY_HIDDEN_IDS - early_timeline)
    if missing_cache_purge:
        fails.append("新档缺少用于清理旧解锁缓存的锁定入口: %s" %
                     missing_cache_purge)
    prematurely_open = sorted(PROGRESSIVE_EARLY_HIDDEN_IDS &
                              set(progressive_ids({})))
    if prematurely_open:
        fails.append("新档提前开放了应隐藏入口: %s" % prematurely_open)
    if 8 not in early_timeline:
        fails.append("任务没有保留在新档锁定时间线")

    mid_preview = progressive_preview_conditions({1001009: 3})
    for fid in (8, 11, 13):
        if fid in mid_preview:
            fails.append("funcId=%d 在 N1-9 后仍残留图文预览" % fid)
    if mid_preview.get(36) != "0,1003006":
        fails.append("N1-9 后公会预览没有保留官服 N3-6 条件")
    if mid_preview.get(74) != "0,1102012":
        fails.append("神器预览没有保留官服 H2-12 条件")
    if progressive_preview_conditions({1003006: 3}).get(36):
        fails.append("公会在 N3-6 后仍残留图文预览")
    for fid, expected in PROGRESSIVE_EARLY_PREVIEW_CONDITIONS.items():
        actual = OFFICIAL_UNLOCK_RULES.get(fid, (None, None))[1]
        if actual != expected:
            fails.append("funcId=%d 图文预览与官服条件表不一致" % fid)
    relation_lua = client_param_lua(
        [], locked_conditions={145: OFFICIAL_UNLOCK_RULES[145][1]})
    if "iFuncId=145,iOpenState=1,iConditionRelation=1" not in relation_lua:
        fails.append("多关卡 AND 条件没有保留官服 iConditionRelation")
    os.environ.pop("WOR_FUNC_UNLOCK", None)

    print()
    print("⑥ 摘要")
    sm = summary()
    print("   mode=%s type=%d 解锁 %d 个" % (sm["mode"], sm["type"], sm["count"]))
    for fid, res in sm["ids"][:10]:
        print("      %-5d %s" % (fid, res or "(无资源名)"))

    print()
    if fails:
        print("自检失败 %d 项：%s" % (len(fails), fails))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(_selftest())
