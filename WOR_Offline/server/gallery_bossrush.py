# -*- coding: utf-8 -*-
"""阶段500 · **T9 挑战要塞三入口**：战功殿堂 GalleryOfWar + BossRush + 远征 Expedition。

=================================================================
【这一块在客户需求里的位置】
  客户第 3 句「挑战要塞里面的」，反汇编 `UI/CampsiteChallenge/Form_CampsiteChallenge`
  拿到的九个按钮里，本模块负责三个（另外六个由 T5/T6/T7/T8/union_* 各自实现）：
    · 战功殿堂  `Form_BattlefieldCorridorMain`（`GalleryOfWarData.TryToOpenEntry`
                最后一句 `ShowUI(UIDefines.ID_FORM_BATTLEFIELDCORRIDORMAIN)`）
    · BossRush  `Form_BossRushMain` / `Form_BossRushHardMain`
    · 远征      `Form_ExpeditionMain`

=================================================================
【为什么以前打开是空的 —— 三个子系统同一个病】
  `_docs/play.log` 里 31302 / 22601 / 30201 三条全部只回 2 字节（`70 80` 空对象）。
  客户端拿到空 SC **不会报错**，它只是把状态设成 nil / 空表：
    战功殿堂  `_UpdateStatus(nil)` → `m_Status = nil` →
              `GetIssueId()` 恒 0 → `TryToOpenEntry` 直接弹 STR_FuncNotOpen 并 return
     BossRush  `_HandlerMessage_BossRush_GetInit(nil)` 里的 `msg.vBossRushUnit` 是 nil
              → `m_vBossRushUnit = {}` → `_CheckBossRushValid()` 恒 false → 面板自关
     远征      `_HandlerMessage_Expedition_GetList(nil)` → `m_vExpeditionKeys = UpdateKeyList(nil)`
              → 空表 → 主面板「没有钥匙」，`IsOpen()` 下面的红点判断一路 nil

  所以本模块的第一要务不是「长得像」，而是**把客户端读的每一个字段按名字发出去**。

=================================================================
【客户端怎么读 —— 反汇编结论（每条标来源，不是猜的）】

  ── 战功殿堂 `GameData/GalleryOfWarData`（lua chunk，73817B）──
    ① `_HandlerMessage_GalleryOfWar_GetInit(msg)` #main/25
           `_UpdateStatus(msg.stStatus)`            ⇒ SC 只有一个字段 stStatus（proto 实测）
    ② `_UpdateStatus(status)` #main/26
           `m_Status = status`；`m_PendingSettlement = nil`；
           `if issueId ~= 0 then m_SelectedBuffId = 0 end`
           ⇒ **issueId == 0 就是「本期没开」**，面板入口被 `TryToOpenEntry` 拦掉
             （#main/23 那句 `if GetIssueId() <= 0 then ShowCommonTips(STR_FuncNotOpen) return`）
    ③ `GetCurrentBossProgressId()` #main/33 = `m_Status.uiCurrentBossProgressId`
       `GetCurrentBossHp()`         #main/34 = `m_Status.ulCurrentBossHp`
       `GetRecords()`               #main/41 = `m_Status.vRecord`
       `GetDrawnRewardLines()`      #main/31 = `m_Status.vDrawnRewardId`
       `GetBestSnapshot()`          #main/66 = `m_Status.stBestSnapshot`
       ⇒ 字段名与 `CmdGalleryOfWarStatus`（proto_all 实测 7 个字段）**逐个对得上**
    ④ `GetBossKillScore()` #main/86
           `CData_CommonConfig:GetValue_ByConfig('vGalleryPointCalculate').m_Paramter`
           ⇒ **每个 Boss 的总血量 = CommonConfig.vGalleryPointCalculate**
             （实测 `cfg469.common_config('vGalleryPointCalculate')` = 10000，
              配错就血条算不出来，客户端 `_RefreshBossProgressPercent` 里除零）
    ⑤ `_RefreshBossProgressPercent(data)` #main/53
           `percent = min(100, floor(currentHp * 100 / totalHp))`
           ⇒ `ulCurrentBossHp` 是**剩余血量**，方向与公会龙一致（剩余，不是已造成）
    ⑥ `_GetRecordBossData(...)` #main/55
           `totalHp = GetBossKillScore()`、`currentHp = 0`、`killed = 1`(击杀时)
           ⇒ 一条战斗记录里 `vBossProgress` 的元素是
             `{uiBossId, ulBeginHp, ulEndHp, bKilled}`（proto 里 `GalleryOfWarBossProgress`
             **没有导出 struct**，见「诚实清单」）
    ⑦ `GetRecordScore(record)` #main/44 = `tonumber(record.uiScore)`
       `GetRecordHeroCount(record)` #main/46 = `#record.vHero`
       `GetRecordTeamIndex(record)` #main/43 = `tonumber(record.uiTeamIdx)`
       ⇒ 记录元素就是 `GalleryOfWarFightRecord`（proto2 有定义，8 个字段）
    ⑧ `GetRewardList()` #main/80
           `CData_GalleryReward:GetValue_ByRewardGroup(cfg.m_RewardGroup)` 逐条
           `state = IsRewardLineDrawn(id) and Got or (bestScore >= m_RewardCondition and Can or Not)`
           ⇒ **领奖判据是 `m_RewardCondition`（分数阈值），不是等级**
    ⑨ `SendMessage_GalleryOfWar_DrawReward(line)` #main/129
           `if line == nil or line <= 0 then skip`；`CS.uiRewardId = line`
    ⑩ `SendMessage_GalleryOfWar_GetUnionRank` #main/131
           `if not mtUnionData:GetSelfUnionId() > 0 then 直接置空表并 return`（不发包）
           ⇒ **没有公会时客户端根本不会问 31314**，服务端不必特殊处理
    ⑪ 排行榜行 `CmdGalleryOfWarRankUnit{ stProfile, sUnionBanner, stContent }`，
       `GetRankScore(rank)` #main/51 = 权重(`rank.stContent.vBestRecord`)

  ── BossRush `GameData/BossRushData`（57862B）──
    ① `_HandlerMessage_BossRush_GetInit(msg)` #main/8
           `m_AllBossRushUnit = msg.vBossRushUnit`
           `m_vBossRushUnit = 其中 iIssueId == GetBossRushIssue() 的那条`
           `for _, bossId in pairs(GetBossRushValidBossIds()) do
                if unit.mBossDetail[bossId] == nil then unit.mBossDetail[bossId] = BossDetail() end
            end`
           ⇒ **`vBossRushUnit` 里必须有一条 iIssueId 与服务端一致**，否则
             `_CheckBossRushValid()` 恒 false、整个面板自关（#main/11）
    ② `GetBossRushBossDetailMaxScore(bossId)` #main/60
           `if 0 < detail.iMaxScore then ...`（`detail` 是 `mBossDetail[bossId]`）
           ⇒ 客户端会自己 new 空 BossDetail，但那时 `iMaxScore` 是 **nil**，
             `0 < nil` 在 Lua 5.3 直接抛，被 xpcall 吞掉 ⇒ 面板静默不刷。
             **所以 mBossDetail 不能省，且 iMaxScore 必须是数字 0 而不是 nil。**
    ③ `GetShopData()` #main/78
           `CData_BossRushActivityShop:GetValue_ByShopID(m_CurConfig.m_ShopID)`
           逐件：`Id=m_ProductID`、`ItemId/ItemNum=m_Item`、`PriceIdAndNum=m_Price`
                 `LimitType=m_LimitType`、`LimitNum=m_LimitNumber`
                 `BuyNum = m_ShopDataLimit.mShopLimit[Id] or 0`
           ⇒ 限购记账按 **productId**，不是按货架行
    ④ `_HandlerMessage_BossRush_GetInit` 末尾还会 `SendMessage_BossRush_GetShopListAsync()`
       ⇒ 22601 回完之后客户端**立刻**发 22613，所以 22614 必须真的回货架
    ⑤ `_InitBossRushSchedule()` #main/86
           `m_BossType == BossRushScheduleBossType.Normal(1)` 的排期才算「本期」
           `start <= now <= end` 命中就 `m_iIssueId = m_ScheduleID`
           ⇒ **issueId = BossRushActivitySchedule.m_ScheduleID**（不是 m_BossID）
    ⑥ `GetBossRushValidBossIds()` #main/39 = `m_OpenBossIds`
       `_GetBossRushBossIds(issueId)` 读 `CData_BossRushActivityBossTime`（按 ScheduleID+BossID）
       ⇒ 本期开哪几个 boss 由 BossTime 表给，不是 BossRushBase 全发
    ⑦ `_HandlerPush_BossRushFightReportUpdate` 读 `msg.iBossId` + `stCmdFightReportUnit`
       （字段名里带 Cmd 前缀，是客户端 dump 原名，不是笔误）

  ── 远征 `GameData/ExpeditionData`（51449B）──
    ① `_HandlerMessage_Expedition_GetList(msg)` #main/24
           `m_uiChallengeTimes = msg.uiChallengeTimes`
           `m_uiNextResetTime = msg.uiNextResetTime`
           `m_vExpeditionKeys = UpdateKeyList(msg.vKeyList)`
    ② `UpdateKeyList(list)` #main/29
           元素读 **`uiUid` / `uiItemId` / `uiChallengeTimes`**，
           然后 `iMaxDurability = CData_KeyLevelBase[m_Kind][m_Level].m_Durability`
                `iDurability    = m_Durability - uiChallengeTimes`
           ⇒ **耐久是「配表值 - 已用次数」算出来的，服务端只需给已用次数**。
             给错（比如直接给剩余耐久）会让 `iDurability` 变负/变双倍。
    ③ `MonthRemainTime()` #main/28 = `m_uiNextResetTime - GetServerTimeS()`
       `RegisterMonthCrossZero()` 用 `GetServerTimeNextMonthFirstDay0Clock`
       ⇒ `uiNextResetTime` = **下个月 1 号 0 点的时间戳**（月重置，不是日重置）
    ④ `GetExpeditionMonthlyLimit()` #main/26 = `CommonConfig.uiExpeditionMonthlyLimit`（实测 200）
       `CheckChallengeMonthlyLimit()` 拿 `m_uiChallengeTimes` 与它比
       ⇒ `uiChallengeTimes` 是**本月已用挑战次数**（全局，不是每把钥匙）
    ⑤ `_HandlerMessage_Expedition_DrawReward` #main/58 只 Broadcast `msg.vWaveReward`
       ⇒ 30204 的唯一内容是 vWaveReward
    ⑥ `_HandlerMessage_Push_ExpeditionKeyDelete` #main/23
           `m_uiChallengeTimes = msg.uiChallengeTimes`
           `m_uiNextResetTime  = msg.uiNextResetTime`
           `for _, uid in ipairs(msg.vUid) do m_vExpeditionKeys[uid] = nil end`
           ⇒ 20247 同时刷新两个计数，不能只发 vUid
    ⑦ `_HandlerMessage_Expedition_DrawRewardBatch` #main/84 只 Broadcast(msg)，
       `mWaveReward`（proto 里 tc=None）客户端**没有明确读法** ⇒ 本实现省略该字段

=================================================================
【⚠️ 容器元素类型是 TB（proto2 里 tc=None）的字段 —— 本模块的处理纪律】
  proto2 对 tc=None 只有三条路：
      {"__raw": bytes}   → 原样写（**唯一可控的方式**）
      list[...]          → `_enc_guessed_vec` 猜成 **CmdIDNum**（iID/iNum/iParam）
      dict 非空          → 走 `w_header(tag,T_MAP)+count+_enc_map_body(None,None,...)`
                          而 `_enc_elem(None, …)` 返回 b"" ⇒ **写出 map 头却没有键值对，
                          客户端 sdp.unpack 直接抛 ⇒ 卡登录**
  ★ 另一条同样致命的反向错误：**`{"__raw": ...}` 只能给 tc=None 的字段**
    `proto2._enc_fields` 只在 `if tc is None:` 分支里认 raw。对 `vec:8` / `vec:结构`，
    它会把 raw 当成「一个元素」再编码一遍（`int(dict)` 抛，或写出「声明 1 个元素、
    元素里 0 个字段」的空壳）。本模块曾把空的 `vDrawnRewardId` 写成 raw，
    就是踩这个 —— 现在改成「空就给空 list，让 proto2 按客户端规则省略」。
    自检 ③b 用「容器声明 N 个元素、实际读到 0 个」这一特征把这类坏字节钉住。

  本模块的处理表：
      · `GalleryOfWarStatus.vRecord`           tc 明确（vec:GalleryOfWarFightRecord）→ list[dict] ✅
      · `GalleryOfWarStatus.vDrawnRewardId`    tc 明确（vec:8）→ list[int]，空就省略 ✅
      · `GalleryOfWarRankContent.vBestRecord`  tc=None → **手工 raw**（元素结构由
        `GetRecordScore`/`GetRecordHeroCount` 反解为 GalleryOfWarFightRecord）
      · `BossRushEveryIssue.mBossDetail`       tc=None → **手工 raw map<int,BossDetail>**
      · 其余全部 TB（`BossRushRecord.vHero` / `BossRushHeroData.mSkillLevel` /
        `.vEquipData` / `BossFightReportUnit.vHeroProfileData` /
        `CmdExpeditionKey` 的 5 个 / `BossRushRankUnit.vHeroData` /
        `Cmd_BossRush_GetRankList_SC.vBestRecord` / `Cmd_Expedition_DrawRewardBatch_SC.mWaveReward`）
                                               → **一律省略**（省略 = 客户端读到 nil，
                                                 客户端那几处读法都带 `or {}` 兜底，见各函数注释）
  自检里对两条 raw 都做了「解析回来逐个字段对 tag」的断言（④），
  对「容器声明了元素却读不出来」做了全局扫描（③b）。

=================================================================
【单人本地服口径 —— 排行榜只给自己】
  `gallery_rank_unit()` / `bossrush_rank_unit()` 一律只产出**我自己的 1 条**，
  分数取服务端存的真值。**不编造假玩家名** —— 那是「看起来能用其实是空的」的典型：
  点开排行榜看到 20 个假的「勇者01」，比看到 1 个真的自己更假。

=================================================================
【状态】全部挂在 `union_state.dungeon()`，键由 T1 建好（本模块只补不删）：
    gallery    : {issueId, bossProgressId, bossDamage, killNum, totalKill, bestScore,
                  bestTime, record[], drawnReward[], pending}
    bossRush   : {issueId, bossBest{}, rewardTaken{}, book{}, hardOpen, shopBought{},
                  report{}, damage{}}
    expedition : {keys{}, challengeTimes, nextReset, limitPeriodStart, uidSeq, waveReward[], usedRank[]}

【对外接线（Lead 在 handlers.py 用）】
    HANDLERS      : 22 个 CS op
    pushes(op, ctx): 推送转发（20209/20305/20246/20247），内部 ctx.pop 清账
    on_stage_finish(stage_id, score=None, ctx=None) -> bool
        handlers.h_stage_finish 的通用回调链会调它。形参名**不能改**
        （那边按 `inspect.signature` 的名字绑定 score / ctx）。

【开关】`WOR_T9=0` 退回「不发任何字段」（出问题退这一档）。
         `WOR_GALLERY_RANK_RAW=0` 把排行榜行的 vBestRecord 降级为「省略」。

=================================================================
【诚实清单 —— 本轮没做到 / 只能兜底的地方（不该藏着）】
  1. **英雄等级/战力依赖存档里真有英雄**：`ViewHeroRankDetail`(22612) 与 `UsedRank`(30206)
     都走 `gamedata.hero()/heroes()`。空档里英雄表是 0 条（只有 `seed_heroes()` 之后才有），
     那时 22612 是 4B 空 `stHeroData`。自检会用 `seed_heroes()` 种 10 个英雄再验，
     断言 `iHeroId` 拿到的是 **baseId(2004)** 而不是实例 uid(100001) —— 这两个 id 写反
     客户端就查不到配置（`ExpeditionData` 里全是 `...ByBaseId`）。
  2. **殿堂的 `vHero` / `vBossProgress` 从不发**：`GalleryOfWarHeroProfile` 与
     `GalleryOfWarBossProgress` 在 `proto2.json` 里**没有 struct 定义**
     （`proto_all.json` 里也搜不到这两个名字）。发不了就不发：
     客户端 `GetRecordHeroCount` 对 nil 返回 0、`_BuildRecordBossProgressList`
     对空 `vBossProgress` 走 `table.emptyTable` 分支。
     ⇒ 战报详情页里的「英雄列表 / 每个 boss 的血条」会是空的（分数与击杀数是对的）。
  3. **远征奖励用的是 `KeyContainer.m_DropShow`**（三段式 `id,num,weight` 的展示串），
     不是真掉落链。真链是 `KeyContainer.m_StageID → Stage.m_StageWaveId → StageWave`
     （`ExpStage`/`StageWaveContainer` 里有 6932 行波次），本轮没做战斗裁决，
     所以先把展示串当奖励发。**这一条会多发/少发**，等 T10 的掉落引擎接上再改。
  4. **BossRush 的分数只能从 `on_stage_finish` 的 score 来**。原版分数是战斗结算给的
     （`BossRushData#main/19 SetBossRushDetailMaxScore` + `BossRushBattleEnd_UploadFight`），
     本地服 battle 链在 handlers 里，本模块只负责记账。
  5. **远征 `UsedRank`（30206）发的是自己队伍的英雄**，`uiHotParam` 恒 1。
     真实「使用率」需要全服打点，单人服没有意义；这里给的是**真英雄 baseId**，
     不是编的。
  6. **困难模式开放条件没有 A 级证据**：`BossRushHardData` 只读 `msg.bOpenHardMode`，
     配置里只有 `BossRushBase.m_Type=3` 那三行（101/102/103）。本实现以此为准
     （有 Type=3 就开），并在 `bossrush_sync_hard()` 里注明。
  7. **活动/排期表只排到 2026~2027**：`GalleryActivityBase` 最晚一条 2026-09-10 结束、
     `BossRushActivitySchedule` 最晚 2027-04-06。窗口外走「取最近一条已开的」兜底，
     `gallery_activity()["_fallback"]` / `bossrush_schedule()["_fallback"]` 会标出来。
     2026-10-22 实测：殿堂兜底到 5002、BossRush 兜底到 1037。
  8. **殿堂的 `uiIssueId` 取的是 `GalleryActivityBase.m_Id`**（5001/5002/1/2/3），
     不是 `m_ScheduleID`（那张表没有这一列）。客户端 `GetIssueId` 只拿它判「非 0」
     与「换期清 buff」，所以口径一致即可。
  9. **远征钥匙的 5 个 TB 字段（vDifficultyId / mWaveReward / mMonsterSpecialReward /
     vLastTimeReward）都没发**：`CmdExpeditionKey` 的 proto 里它们元素类型未知，
     写错就卡登录。后果是「钥匙详情页上的难度标签 / 波次奖励预览」是空的，
     耐久、品阶、进度都正常（那三个走 KeyContainer + KeyLevelBase 客户端自己查表）。
 10. **`DrawRewardBatch`(30210) 不发 `mWaveReward`**：客户端那个 handler 只做
     EventCenter.Broadcast，没有任何读 msg 的字段（见模块头 ⑦）。所以只回 uiLogTime。

自检：python gallery_bossrush.py
"""
import calendar
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import gamedata
import proto2
import union_cfg
import union_state as us
from sdp import T_MAP, T_POS, T_SBEG, T_VEC, parse_struct, w_header, w_pos
from sdp import w_sbeg, w_send, w_varint

sys.stdout.reconfigure(encoding="utf-8")

# ---------------------------------------------------------------- op 表
# CS -> SC 全部 +1（阶段336 实测 46/46 命中，本族同规约）
# 战功殿堂
OP_G_INIT_CS, OP_G_INIT_SC = 31302, 31303
OP_G_SAVEPENDING_CS, OP_G_SAVEPENDING_SC = 31304, 31305
OP_G_RETRY_CS, OP_G_RETRY_SC = 31306, 31307
OP_G_RESET_CS, OP_G_RESET_SC = 31308, 31309
OP_G_DRAW_CS, OP_G_DRAW_SC = 31310, 31311
OP_G_WORLDRANK_CS, OP_G_WORLDRANK_SC = 31312, 31313
OP_G_UNIONRANK_CS, OP_G_UNIONRANK_SC = 31314, 31315

# BossRush
OP_B_INIT_CS, OP_B_INIT_SC = 22601, 22602
OP_B_RANK_CS, OP_B_RANK_SC = 22603, 22604
OP_B_DRAW_CS, OP_B_DRAW_SC = 22605, 22606
OP_B_FIRST_CS, OP_B_FIRST_SC = 22607, 22608
OP_B_REPORT_CS, OP_B_REPORT_SC = 22609, 22610
OP_B_HERORANK_CS, OP_B_HERORANK_SC = 22611, 22612
OP_B_SHOP_CS, OP_B_SHOP_SC = 22613, 22614
OP_B_BUY_CS, OP_B_BUY_SC = 22615, 22616
OP_B_BOOK_CS, OP_B_BOOK_SC = 22617, 22618
OP_B_HARDDRAW_CS, OP_B_HARDDRAW_SC = 22619, 22620

# 远征
OP_E_LIST_CS, OP_E_LIST_SC = 30201, 30202
OP_E_DRAW_CS, OP_E_DRAW_SC = 30203, 30204
OP_E_USEDRANK_CS, OP_E_USEDRANK_SC = 30205, 30206
OP_E_DECOMPOSE_CS, OP_E_DECOMPOSE_SC = 30207, 30208
OP_E_BATCH_CS, OP_E_BATCH_SC = 30209, 30210

# 推送
PUSH_B_FIGHTREPORT = 20209     # Cmd_Push_BossRushFightReportUpdate
PUSH_B_HARDOPEN = 20305        # Cmd_Push_BossRushHardModeOpen
PUSH_E_KEYUPDATE = 20246       # Cmd_Push_ExpeditionKeyUpdate
PUSH_E_KEYDELETE = 20247       # Cmd_Push_ExpeditionKeyDelete

# `BossRushData._InitBossRushSchedule` 里的 `BossRushScheduleBossType.Normal`
BOSS_TYPE_NORMAL = 1

# 远征每月挑战上限的兜底（真值读 CommonConfig.uiExpeditionMonthlyLimit，实测 200）
_DEFAULT_MONTHLY_LIMIT = 200


def enabled():
    return os.environ.get("WOR_T9", "1").strip().lower() not in ("0", "off", "none")


def rank_raw_enabled():
    return os.environ.get("WOR_GALLERY_RANK_RAW", "1").strip().lower() not in ("0", "off")


# ---------------------------------------------------------------- CS 解析
def _top(cs):
    """CS 字节 -> 顶层字段列表（剥掉外层 SBeg）。空 CS 返回 []。"""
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
    for f in fields or []:
        if f.tag == tag:
            if f.typ == T_POS:
                return int(f.value)
            try:
                return int(f.value)
            except (TypeError, ValueError):
                return int(default)
    return int(default)


def _ints(fields, tag):
    """取一个 vec 字段里的整数列表（`vec:8`）。"""
    for f in fields or []:
        if f.tag == tag and f.typ == T_VEC:
            out = []
            for x in (f.value[1] or []):
                if x.typ == T_POS:
                    out.append(int(x.value))
            return out
    return []


# ---------------------------------------------------------------- TB 字段的 raw 编码
# 【为什么需要这两个函数 —— 见模块头「容器元素类型是 TB」
def _vec_struct_raw(tag, items, struct_name):
    """元素结构已知、但 proto2 里 tc=None 的 vector：手工写客户端同构字节。

    字节结构与 `proto2._enc_struct_elem` 完全一致：
        SBeg(0) + 结构字段 + SEnd(0)，外层 Vec 头 + count。
    证据：`proto2.GOLDEN` 里 10602 `vStageList` 的逐字节真值就是这个形状。
    """
    items = [x for x in (items or []) if isinstance(x, dict)]
    if not items:
        return None
    out = bytearray(w_header(tag, T_VEC))
    out += w_varint(len(items))
    for it in items:
        out += w_sbeg(0) + proto2.enc_struct(struct_name, it) + w_send(0)
    return {"__raw": bytes(out)}


def _empty_vec_raw(tag):
    """**空的容器也要写出来** —— `vec` 头 + count=0。

    只能用在 **tc=None**（proto2 里元素类型未知）的字段上！

    为什么要多这一步（proto2 的默认规则是「空容器整个省略」）：
      省略之后客户端读到的是 **nil**，而 nil 与 {} 在 Lua 里行为完全不同：
        `ipairs(nil)` 直接抛；`ipairs({})` 安全返回 0 次
        `for k in pairs(nil)` 直接抛；`pairs({})` 安全
      本模块有几个 tc=None 字段客户端是**无条件**遍历的（见 `gallery_rank_unit`
      与 `sc_bossrush_book`），给 nil 会让整个面板初始化被 xpcall 吞掉 =
      面板静默不刷（阶段485 图标事故同款）。

    ⚠️ **`tc` 已知的字段绝对不能走 raw**：`proto2._enc_fields` 只在
      `if tc is None:` 分支里认 `{"__raw": ...}`；对 `vec:8` / `vec:结构`，
      它会把 raw 当成「一个元素」再编码一遍（`int(dict)` 抛，或写出一个
      「声明 1 个元素、元素里一个字段都没有」的空壳）。自检 ③ 就是钉这条的。
    """
    return {"__raw": bytes(w_header(tag, T_VEC) + w_varint(0))}


def _empty_map_raw(tag):
    """空的 map（同上：**只给 tc=None 的字段用**）。count=0 的 map 在 Lua 侧就是 `{}`。"""
    return {"__raw": bytes(w_header(tag, T_MAP) + w_varint(0))}


def _map_int_struct_raw(tag, mapping, struct_name):
    """键 int、值结构的 map，tc=None 时手工写。

    客户端读法（`BossRushData#main/8`）：`unit.mBossDetail[bossId].iMaxScore`
    ⇒ 键是 bossId(8)、值是 BossDetail 结构。
    """
    if not isinstance(mapping, dict) or not mapping:
        return None
    out = bytearray(w_header(tag, T_MAP))
    out += w_varint(len(mapping))
    for k in sorted(mapping, key=lambda x: int(x)):
        v = mapping[k] if isinstance(mapping[k], dict) else {}
        out += w_pos(0, int(k))
        out += w_sbeg(0) + proto2.enc_struct(struct_name, v) + w_send(0)
    return {"__raw": bytes(out)}


# ---------------------------------------------------------------- 配置读取
def _ints_of(v):
    return union_cfg.split_ints(v)


def _pairs_of(v):
    return union_cfg.split_pairs(v)


def _parse_ts(s):
    """`'2026-08-15 00:00:00'` -> unix 秒（**按 UTC 解**，与客户端 GetServerTimesByStrYMDHMS 同口径）。"""
    if not s:
        return 0
    try:
        return calendar.timegm(time.strptime(str(s).strip(), "%Y-%m-%d %H:%M:%S"))
    except (TypeError, ValueError):
        return 0


def gallery_point_per_boss():
    """每个 Boss 的总血量（`CommonConfig.vGalleryPointCalculate`，实测 10000）。

    反汇编依据：`GalleryOfWarData#main/86 GetBossKillScore`。
    """
    try:
        import cfg469
        v = cfg469.common_config("vGalleryPointCalculate")
        if v:
            return max(1, int(v))
    except Exception:  # noqa: BLE001
        pass
    return 10000


def gallery_rotation_settings():
    path = Path(__file__).resolve().parents[2] / '_tools' / 'gallery_rotation.json'
    settings = json.loads(path.read_text(encoding='utf-8'))
    if settings.get('revision') != 1 or type(settings.get('enabled')) is not bool:
        raise ValueError('Invalid Gallery rotation configuration')
    for key in ('anchor', 'periodSeconds', 'issueBase'):
        if type(settings.get(key)) is not int or settings[key] <= 0:
            raise ValueError('Invalid Gallery rotation field: '+key)
    templates = settings.get('templates')
    if not isinstance(templates, list) or not templates or any(type(v) is not int or v <= 0 for v in templates):
        raise ValueError('Invalid Gallery rotation templates')
    return settings


def gallery_activity(now=None):
    """当前生效的战功殿堂活动行（`GalleryActivityBase`，5 行）。

    `_GetActivityBaseCfgByTime` 的判据（#main/12）：
        m_StartTime <= now <= m_EndTime  且  服务器区服在 m_ServerRangeID 里
    The explicit offline five-day rotation takes precedence when enabled.
    Otherwise only native matching time windows and server ranges are eligible.
    """
    now = int(now if now is not None else time.time())
    rows = union_cfg.dicts("GalleryActivityBase")
    rotation = gallery_rotation_settings()
    if rotation['enabled']:
        cycle = (now-rotation['anchor']) // rotation['periodSeconds']
        template = rotation['templates'][cycle % len(rotation['templates'])]
        source = next((d for d in rows if int(d['m_Id']) == template), None)
        if source is None:
            raise ValueError('Gallery rotation template is missing native configuration')
        issue = rotation['issueBase'] + cycle
        if not 0 < issue <= 0x7fffffff:
            raise ValueError('Gallery rotation issue is outside protocol bounds')
        start = rotation['anchor'] + cycle*rotation['periodSeconds']
        return {'id': issue, 'templateId': template, 'stageId': _safe_int(source['m_StageId']),
                'rewardGroup': _safe_int(source['m_RewardGroup']),
                'buffIndex': _ints_of(source['m_BuffIndex']),
                'pointRequire': _safe_int(source['m_PointRequire']), 'beforehand': 0,
                'start': start, 'end': start+rotation['periodSeconds'],
                '_fallback': False, 'rotating': True}
    best_in = None
    from dlc_config import in_server_range
    for d in rows:
        if not in_server_range(str(d.get('m_ServerRangeID') or ''), us.my_zone()):
            continue
        st, et = _parse_ts(d.get("m_StartTime")), _parse_ts(d.get("m_EndTime"))
        if not st or not et:
            continue
        row = {"id": _safe_int(d.get("m_Id")),
               "stageId": _safe_int(d.get("m_StageId")),
               "rewardGroup": _safe_int(d.get("m_RewardGroup")),
               "buffIndex": _ints_of(d.get("m_BuffIndex")) or [],
               "pointRequire": _safe_int(d.get("m_PointRequire")),
               "beforehand": _safe_int(d.get("m_Beforehand")),
               "start": st, "end": et, "_fallback": False}
        if st <= now <= et:
            if best_in is None or st > best_in["start"]:
                best_in = row
    if best_in:
        return best_in
    return None


def _safe_int(v, default=0):
    try:
        if isinstance(v, bool):
            return default
        return int(v)
    except (TypeError, ValueError):
        return default


def gallery_boss_rows():
    """`GalleryBossBase` -> {m_Id: row}（60 行；同 m_BossGroup 下 m_Id 1..60，m_Stage 1..15）。"""
    out = {}
    for d in union_cfg.dicts("GalleryBossBase"):
        i = _safe_int(d.get("m_Id"))
        if i:
            out[i] = d
    return out


def gallery_max_progress(group=None):
    """`GetMaxBossProgressId()`（#main/73）：该组所有行的 max(m_Id)。"""
    rows = gallery_boss_rows()
    if not rows:
        return 1
    if group:
        sel = [k for k, d in rows.items() if _safe_int(d.get("m_BossGroup")) == int(group)]
        if sel:
            return max(sel)
    return max(rows)


def gallery_reward_rows(group):
    """`GalleryReward` 按 m_RewardGroup 过滤，按 m_RewardCondition 升序。"""
    out = []
    for d in union_cfg.dicts("GalleryReward"):
        if _safe_int(d.get("m_RewardGroup")) != int(group or 0):
            continue
        out.append({"id": _safe_int(d.get("m_Id")),
                    "condition": _safe_int(d.get("m_RewardCondition")),
                    "items": _pairs_of(d.get("m_RewardItem"))})
    return sorted(out, key=lambda x: (x["condition"], x["id"]))


# ---------------------------------------------------------------- 状态：战功殿堂
def gallery():
    """活引用 + 惰性初始化（幂等；只补缺失键，不覆盖玩家进度）。"""
    g = us.dungeon()["gallery"]
    act = gallery_activity()
    issue = int(g.get("issueId") or 0)
    if not issue and act:
        g["issueId"] = act["id"]
    g.setdefault("bossProgressId", 1)
    g.setdefault("bossDamage", 0)          # 当前 boss 已造成伤害（剩余 = 总血量 - 它）
    g.setdefault("killNum", 0)
    g.setdefault("bestScore", 0)
    g.setdefault("bestTime", 0)
    g.setdefault("record", [])
    g.setdefault("drawnReward", [])
    g.setdefault("pending", None)
    g.setdefault("totalKill", 0)
    return g


def gallery_init(force=False):
    """本期换新时重置状态（**不动历史最好成绩**，那是`stBestSnapshot`的语义）。"""
    g = gallery()
    act = gallery_activity()
    if not act:
        return g
    if force or int(g.get("issueId") or 0) != int(act["id"]):
        g["issueId"] = int(act["id"])
        g["bossProgressId"] = 1
        g["bossDamage"] = 0
        g["record"] = []
        g["drawnReward"] = []
        g["pending"] = None
        g["killNum"] = 0
        us.mark()
    return g


def gallery_boss_hp():
    """当前 boss 的**剩余**血量（客户端 `ulCurrentBossHp`，见模块头 ⑤）。"""
    g = gallery()
    total = gallery_point_per_boss()
    return max(0, total - max(0, int(g.get("bossDamage") or 0)))


def gallery_record_row(score, team_idx=1, buff_id=0, kill=0, when=None):
    """一条 `GalleryOfWarFightRecord`（只填 proto2 有定义的标量字段）。

    ⚠️ **不给 `vHero` / `vBossProgress` / `mHeroDamageEx`**：
      · `vHero` 元素类型 `GalleryOfWarHeroProfile` 在 proto2.json 里**没有 struct**
      · `vBossProgress` 的 `GalleryOfWarBossProgress` 同样没有
      `_enc_elem` 遇到不认识的元素名会返回 b""，于是写出「容器声明 N 个元素、
      实际一个字节都没有」的坏结构 —— 客户端 unpack 直接失败。
      客户端两个取数函数（`GetRecordHeroCount` / `_BuildRecordBossProgressList`）
      对 nil 都有兜底分支，省略是安全的。
    """
    return {"uiTeamIdx": int(team_idx),
            "uiScore": int(score),
            "uiChallengeTime": int(when if when is not None else us.now()),
            "uiBuffId": int(buff_id),
            "uiKillBossNum": int(kill)}


def gallery_status_fields():
    """`CmdGalleryOfWarStatus`（proto_all 实测 7 个字段，tag 0..6）。

    ★ 空容器的处理**分两种**（这一条很容易写错，见 `_empty_vec_raw` 的注释）：
      · `vDrawnRewardId`(vec:8) / `vRecord`(vec:GalleryOfWarFightRecord) —— **tc 明确**
        ⇒ 空就给空 list，让 proto2 按客户端自己的 `def.pack()` 规则整个省略。
          这不是偷懒，是**照抄客户端行为**：客户端自己 pack 空容器时也不写这个字段
          （`proto2` 模块头引的 `lua_probe_veclen465.lua` 实测字节）。
          省略后客户端读到 nil 也安全 —— 两个取值函数都带 `or {}` 兜底：
            `GetRecords()`          #main/35  `local r = m_Status and m_Status.vRecord; return r or {}`
            `GetDrawnRewardLines()` #main/31  同上
          ⚠️ 反过来说：**这两个字段不能用 raw 写空 vec** —— proto2 的 `tc is None`
            分支才认 raw，`vec:8` 会把 raw dict 当成一个元素再编码（写出坏字节）。
      · `stBestSnapshot.vRecord` 也是已知的
        `vec:GalleryOfWarFightRecord`，有记录时直接传结构列表；没有记录时省略
        字段，避免把 raw 容器再次套进已知 vec。
    """
    g = gallery()
    act = gallery_activity()
    recs = [r for r in (g.get("record") or []) if isinstance(r, dict)]
    drawn = [int(x) for x in (g.get("drawnReward") or [])]
    best = {"uiBestScoreTime": int(g.get("bestTime") or 0)}
    # GalleryOfWarBestSnapshot.vRecord 在 proto2 中是已知的
    # ``vec:GalleryOfWarFightRecord``。不能使用 ``_empty_vec_raw``：
    # raw 只适用于 tc=None 字段，放到已知 vec 字段会被当成一个 bytes
    # 元素再次编码，客户端解包后会把整个 31303 响应判成非法。
    if recs:
        best["vRecord"] = recs[:1]
    out = {
        "uiIssueId": int(g.get("issueId") or 0),
        "uiCurrentBossProgressId": int(g.get("bossProgressId") or 1),
        "ulCurrentBossHp": int(gallery_boss_hp()),
        "uiTotalKillBossNum": int(g.get("totalKill") if g.get("totalKill") else g.get("killNum") or 0),
        "vDrawnRewardId": drawn,                       # vec:8      （空 -> proto2 省略）
        "vRecord": recs,                               # vec:结构    （空 -> proto2 省略）
        "stBestSnapshot": best,
    }
    if act is None and not out["uiIssueId"]:
        # 连兜底活动都没有（表缺失）—— 仍然给出结构，客户端 `_UpdateStatus` 走
        # `issueId ~= 0` 的 false 分支，面板入口自己拦，不会崩。
        return out
    return out


def gallery_rank_unit():
    """排行榜唯一的一行（**只有我自己**，见模块头「单人本地服口径」）。"""
    g = gallery()
    recs = [r for r in (g.get("record") or []) if isinstance(r, dict)]
    content = {"uiBestScoreTime": int(g.get("bestTime") or 0)}
    if rank_raw_enabled():
        content["vBestRecord"] = recs[:1]
    unit = {
        "stProfile": {
            "stRole": {"iZoneId": us.my_zone(), "iUid": us.my_uid()},
            "sName": us.my_name(),
            "iLevel": us.my_level(),
        },
        "stContent": content,
    }
    banner = str(us.union().get("banner") or "")
    if banner and banner != "0":
        unit["sUnionBanner"] = banner
    return unit


# ---------------------------------------------------------------- 状态：BossRush
def bossrush():
    br = us.dungeon()["bossRush"]
    br.setdefault("issueId", 0)
    br.setdefault("bossBest", {})        # {bossId: 最高分}
    br.setdefault("rewardTaken", {})     # {bossId: [已领 m_ScoreDan]}
    br.setdefault("book", {})            # {bossId: 记录}
    br.setdefault("hardOpen", 0)
    br.setdefault("shopBought", {})      # {issueId: {productId: 已购}}
    br.setdefault("report", {})          # {bossId: [BossFightReportUnit]}
    br.setdefault("damage", {})          # {bossId: CmdFightDamageDataEx}
    return br


def bossrush_schedule(now=None, boss_type=BOSS_TYPE_NORMAL):
    """当前生效的排期行（`BossRushActivitySchedule`，156 行）。

    判据来自 `_InitBossRushSchedule`（#main/86）：
        m_BossType == Normal(1) 且 start <= now <= end  ⇒ m_iIssueId = m_ScheduleID
    窗口外不开放；历史排期不能代替当前排期。
    """
    now = int(now if now is not None else time.time())
    best_in = None
    for d in union_cfg.dicts("BossRushActivitySchedule"):
        if _safe_int(d.get("m_BossType")) != boss_type:
            continue
        st, et = _parse_ts(d.get("m_StartTime")), _parse_ts(d.get("m_EndTime"))
        if not st or not et:
            continue
        row = {"id": _safe_int(d.get("m_ScheduleID")),
               "shopId": _safe_int(d.get("m_ShopID"), 1),
               "scoreSign": _safe_int(d.get("m_BossScoreSign"), 1),
               "rankSign": _safe_int(d.get("m_BossRankSign"), 1),
               "start": st, "end": et, "_fallback": False}
        if st <= now <= et:
            if best_in is None or st > best_in["start"]:
                best_in = row
    if best_in:
        return best_in
    return None


def bossrush_issue():
    """当前期号（= `BossRushActivitySchedule.m_ScheduleID`），并把它写进状态。"""
    br = bossrush()
    sch = bossrush_schedule()
    if not sch:
        return 0
    if sch and int(br.get("issueId") or 0) != int(sch["id"]):
        # 换期：**保留 bossBest**（历史最好分是跨期累计的，客户端 `GetBossRushBossDetailMaxScore`
        # 拿 max(iMaxScore, iMaxScoreToday) 的语义与之相符）
        br["issueId"] = int(sch["id"])
        us.mark()
    return int(br.get("issueId") or (sch or {}).get("id") or 0)


def bossrush_sync_hard():
    """困难模式是否开放 → 返回「本次是否刚刚开放」（给 20305 推送判据）。

    诚实的口径：**没有 A 级证据说明原版按什么条件开放困难模式**
      （`BossRushHardData` 只读 `msg.bOpenHardMode`，`BossRushData` 里没有解锁判据，
        配置里只有 `BossRushBase.m_Type=3` 那三行（101/102/103）是困难 Boss）。
    所以这里用「配置里存在 Type=3 的 Boss」当开放条件 —— 表给了就开，
    表没给就关。这至少是**配置真值**，不是随手写死 true。
    """
    br = bossrush()
    base = bossrush_base()
    has_hard = any(int(d.get("m_Type") or 1) == 3 for d in base.values())
    want = 1 if has_hard else 0
    old = int(br.get("hardOpen") or 0)
    if old != want:
        br["hardOpen"] = want
        us.mark()
        return want == 1
    return False


def bossrush_boss_ids(issue=None):
    """本期开放的 bossId 列表（`BossRushActivityBossTime`，按 m_Order）。

    没有排期行时返回空列表，不能用历史首领补齐。
    """
    issue = int(issue if issue is not None else bossrush_issue())
    rows = []
    for d in union_cfg.dicts("BossRushActivityBossTime"):
        if _safe_int(d.get("m_ScheduleID")) != issue:
            continue
        bid = _safe_int(d.get("m_BossID"))
        if bid:
            rows.append((_safe_int(d.get("m_Order"), 99), bid,
                         _parse_ts(d.get("m_StartTime")), _parse_ts(d.get("m_EndTime"))))
    if rows:
        return [b for _o, b, _s, _e in sorted(rows)]
    return []


def bossrush_boss_open(bid, now=None):
    timestamp = int(time.time() if now is None else now)
    boss_type = int(bossrush_base().get(int(bid), {}).get('m_Type', 1))
    schedule = bossrush_schedule(timestamp, boss_type)
    if not schedule or gamedata.stage_score(1008004) <= 0:
        return False
    return any(int(r['m_ScheduleID']) == schedule['id'] and int(r['m_BossID']) == int(bid)
               and _parse_ts(r['m_StartTime']) <= timestamp <= _parse_ts(r['m_EndTime'])
               for r in union_cfg.dicts('BossRushActivityBossTime'))


def wrap_bossrush_rpc(op, fn):
    def handle(ctx):
        if gamedata.stage_score(1008004) <= 0:
            ctx['response_code'] = 3249
            return proto2.enc_wrap(op + 1, {}), 'Boss book requires N8-4'
        if op != OP_B_BOOK_CS and not bossrush_schedule():
            ctx['response_code'] = 1
            return proto2.enc_wrap(op + 1, {}), 'Boss book schedule is closed'
        return fn(ctx)
    return handle


def wrap_bossrush_start(fn):
    def handle(ctx):
        sid = _int(_top(ctx.get('cs')), 0)
        bid = bossrush_stage_boss(sid)
        if bid and not bossrush_boss_open(bid):
            ctx['response_code'] = 3249 if gamedata.stage_score(1008004) <= 0 else 1
            return proto2.enc_wrap(10604, {}), 'Boss book stage is locked or outside its schedule'
        return fn(ctx)
    return handle


def bossrush_stage_boss(sid):
    rows = bossrush_base()
    # Only the configured fifth stage is the BossRush score stage.  The first
    # four stages in the same chapter are ordinary training nodes and must go
    # through the generic 10603/10605 path so their stars can unlock the next
    # node.  Mapping by ``sid // 1000`` incorrectly routed 5101001-5101004
    # into the BossRush handler and left the training chain locked.
    return next((bid for bid, row in rows.items()
                 if int(row.get('m_BossStage') or 0) == int(sid)), 0)


def bossrush_base():
    """`BossRushBase` 15 行 -> {m_BOSSID: {...}}（主键是 m_BOSSID，不是 m_ChapterID）。"""
    out = {}
    for d in union_cfg.dicts("BossRushBase"):
        i = _safe_int(d.get("m_BOSSID"))
        if not i:
            continue
        out[i] = {"m_BOSSID": i,
                  "m_Type": _safe_int(d.get("m_Type"), 1),
                  "m_ChapterID": _safe_int(d.get("m_ChapterID")),
                  "m_BossStage": _safe_int(d.get("m_BossStage")),
                  "m_StageType": _safe_int(d.get("m_StageType"), 1),
                  "m_UnitID": _ints_of(d.get("m_UnitID")),
                  "m_RageCount": _safe_int(d.get("m_RageCount"))}
    return out


def bossrush_shop(shop_id=1):
    """`BossRushActivityShop` 按 m_ShopID 过滤（15 行：13 行 shop1 + 3 行 shop999）。

    每行：m_ProductID / m_Gride / m_Item("id,num;") / m_Price("id,num;")
          / m_LimitType / m_LimitNumber
    """
    out = []
    for d in union_cfg.dicts("BossRushActivityShop"):
        if _safe_int(d.get("m_ShopID")) != int(shop_id or 1):
            continue
        out.append({"productId": _safe_int(d.get("m_ProductID")),
                    "grid": _safe_int(d.get("m_Gride")),
                    "item": _pairs_of(d.get("m_Item")),
                    "price": _pairs_of(d.get("m_Price")),
                    "limitType": _safe_int(d.get("m_LimitType")),
                    "limitNum": _safe_int(d.get("m_LimitNumber"))})
    return sorted(out, key=lambda x: x["grid"] or x["productId"])


def bossrush_score_award(sign, boss_id):
    """`BossScoreReward`（312 行）：{(scoreSign, bossId): [{dan, score, items}]，按 score 升序}。"""
    out = []
    for d in union_cfg.dicts("BossScoreReward"):
        if _safe_int(d.get("m_ScoreSign")) != int(sign or 1):
            continue
        if _safe_int(d.get("m_BOSSID")) != int(boss_id or 0):
            continue
        out.append({"dan": _safe_int(d.get("m_ScoreDan")),
                    "score": _safe_int(d.get("m_Score")),
                    "items": _pairs_of(d.get("m_Reward"))})
    return sorted(out, key=lambda x: x["score"])


def bossrush_hard_award(boss_id):
    """`BossRushDifficultyAward`：m_ID 就是 hard bossId（101/102/103），按 m_HpRange 升序。"""
    out = []
    for d in union_cfg.dicts("BossRushDifficultyAward"):
        if _safe_int(d.get("m_ID")) != int(boss_id or 0):
            continue
        out.append({"dan": _safe_int(d.get("m_RewardDan")),
                    "hpRange": _safe_int(d.get("m_HpRange")),
                    "items": _pairs_of(d.get("m_RewardItem"))})
    return sorted(out, key=lambda x: x["hpRange"])


def bossrush_shop_limit(issue=None):
    """22614 的 `vShopLimit` 元素（`BossRushShopBuyLimit{iProductId, iBoughtNum}`）。

    ★★ 为什么**即使一件都没买，也要把整架商品发全** ★★
      客户端 `SendMessage_BossRush_GetShopListAsync` 的应答回调（反汇编 #main/80 inner[0]）：
          local d = msg                       -- m_ShopDataLimit
          d.mShopLimit = {}
          for _, v in ipairs(d.vShopLimit) do
              d.mShopLimit[v.iProductId] = v.iBoughtNum
          end
      `ipairs(nil)` 在 Lua 5.3 直接抛（不是返回空迭代器）。所以「vShopLimit 省略」
      会让这个回调抛错 ⇒ `BossRush_ShopList_Update` 不广播 ⇒ 商店限购数字永远是 0
      （而且那次异步请求的完成回调没跑完，客户端可能一直等这个 seq）。
      发全架（没买的给 iBoughtNum=0）既避开 nil，又正好是这张 map 该有的内容。
    """
    br = bossrush()
    issue = int(issue if issue is not None else bossrush_issue())
    sch = bossrush_schedule() or {}
    bought = ((br.get("shopBought") or {}).get(us.key(issue)) or {})
    out = []
    for it in bossrush_shop(sch.get("shopId", 1)):
        pid = int(it["productId"])
        out.append({"iProductId": pid,
                    "iBoughtNum": proto2.force0(int(bought.get(us.key(pid)) or 0))})
    return out


def bossrush_shop_buy(product_id, num=1):
    """买 BossRush 商店货（22615）。价格取 `m_Price`（实测全是 `107,<n>`）。"""
    br = bossrush()
    issue = bossrush_issue()
    sch = bossrush_schedule() or {}
    shop = bossrush_shop(sch.get("shopId", 1))
    row = None
    for it in shop:
        if int(it["productId"]) == int(product_id):
            row = it
            break
    if row is None:
        return {"ok": False, "reason": "productId %s 不在本期货架里" % product_id}
    num = max(1, int(num or 1))
    booked = (br.setdefault("shopBought", {})).setdefault(us.key(issue), {})
    old = int(booked.get(us.key(product_id)) or 0)
    limit = int(row["limitNum"] or 0)
    if limit and old + num > limit:
        return {"ok": False, "reason": "超出限购（已买 %d / 上限 %d）" % (old, limit)}

    paid = []
    for iid, need in row["price"]:
        iid, need = int(iid), int(need) * num
        have = int(gamedata.item_count(iid))
        if have < need:
            return {"ok": False, "reason": "货币不足（item %d 需 %d 有 %d）"
                                          % (iid, need, have)}
    for iid, need in row["price"]:
        iid, need = int(iid), int(need) * num
        gamedata.spend_item(iid, need)
        paid.append((iid, -need))
    got = []
    for iid, n in row["item"]:
        gamedata.add_item(int(iid), int(n) * num)
        got.append((int(iid), int(n) * num))
    booked[us.key(product_id)] = old + num
    us.mark()
    return {"ok": True, "productId": int(product_id), "num": num,
            "paid": paid, "got": got, "bought": old + num}


# ---------------------------------------------------------------- 状态：远征
def expedition():
    e = us.dungeon()["expedition"]
    e.setdefault("keys", {})
    e.setdefault("challengeTimes", 0)
    e.setdefault("nextReset", 0)
    e.setdefault("uidSeq", 0)
    e.setdefault("waveReward", [])
    e.setdefault("usedRank", [])
    e.setdefault("dailyDay", 0)
    e.setdefault("dailyCount", 0)
    return e


def expedition_daily_reset(e=None):
    """Reset the official one-challenge-per-day counter at UTC midnight."""
    e = e if isinstance(e, dict) else expedition()
    today = us.day_index()
    if int(e.get("dailyDay") or 0) == today:
        return False
    e["dailyDay"] = today
    e["dailyCount"] = 0
    us.mark()
    return True


def next_month_first(ts=None):
    """下个月 1 号 0 点（UTC）—— 客户端 `MonthRemainTime = m_uiNextResetTime - now`。"""
    t = time.gmtime(int(ts if ts is not None else time.time()))
    y, m = (t.tm_year + 1, 1) if t.tm_mon == 12 else (t.tm_year, t.tm_mon + 1)
    return calendar.timegm((y, m, 1, 0, 0, 0, 0, 0, 0))


def expedition_monthly_limit():
    """Compatibility name retained for old callers; trial limit is now 200 per 4 days."""
    return 200


def expedition_period_limit():
    """The local-server trial allowance for one four-day period."""
    return 200


def _legacy_expedition_monthly_limit():
    try:
        import cfg469
        v = cfg469.common_config("uiExpeditionMonthlyLimit")
        if v:
            return max(1, int(v))
    except Exception:  # noqa: BLE001
        pass
    return _DEFAULT_MONTHLY_LIMIT


def key_container(kid):
    """`KeyContainer` 一行 -> 归一化 dict（主键 m_KeyContainerID，65 行）。"""
    for d in union_cfg.dicts("KeyContainer"):
        if _safe_int(d.get("m_KeyContainerID")) == int(kid or 0):
            return {"id": int(kid),
                    "bag": _safe_int(d.get("m_Bag")),
                    "kind": _safe_int(d.get("m_Kind")),
                    "level": _safe_int(d.get("m_Level")),
                    "quality": _safe_int(d.get("m_Quality")),
                    "stageId": _safe_int(d.get("m_StageID")),
                    "durability": max(1, _safe_int(d.get("m_Durability"), 10)),
                    "canDestroy": _safe_int(d.get("m_CanDestroy"), 1),
                    "dropShow": union_cfg.split_triples(d.get("m_DropShow"))}
    return None


def key_level_base(kind, level):
    """`KeyLevelBase`（复合主键 (m_Kind, m_Level)，14 行）。"""
    for d in union_cfg.dicts("KeyLevelBase"):
        if _safe_int(d.get("m_Kind")) == int(kind) and _safe_int(d.get("m_Level")) == int(level):
            return {"bag": _safe_int(d.get("m_Bag")),
                    "durability": max(1, _safe_int(d.get("m_Durability"), 20)),
                    "autoFight": _safe_int(d.get("m_AutoFight"), 1),
                    "canDestroy": _safe_int(d.get("m_CanDestroy"), 1)}
    return None


def key_durability(container_id):
    """钥匙的耐久上限 —— **真值在 KeyLevelBase，不是 KeyContainer**。

    依据 `ExpeditionData#main/29 UpdateKeyList`：
        c = CData_KeyContainer[uiItemId]              -- 拿到 m_Kind / m_Level
        l = CData_KeyLevelBase[c.m_Kind][c.m_Level]   -- 拿到 m_Durability
        iMaxDurability = l.m_Durability
        iDurability    = l.m_Durability - uiChallengeTimes
    两张表**都有** m_Durability 列（KeyContainer=10、KeyLevelBase=20）。
    用错那张 ⇒ 客户端 `iDurability = 20 - used` 而我们按 10 算满 ⇒
    钥匙在客户端显示还有 10 次耐久，但服务端已经判「耗尽」并删掉。
    """
    c = key_container(container_id)
    if not c:
        return 1
    l = key_level_base(c["kind"], c["level"])
    if l:
        return int(l["durability"])
    return max(1, int(c.get("durability") or 1))


def key_can_destroy(container_id):
    """钥匙能否分解 —— 依据 `ExpeditionData#main/62 CheckCanDestroy`：
    读的同样是 `CData_KeyLevelBase.m_CanDestroy`（不是 KeyContainer 那个）。"""
    c = key_container(container_id)
    if not c:
        return False
    l = key_level_base(c["kind"], c["level"])
    if l is None:
        return False
    return int(l.get("canDestroy") or 0) == 1


def key_bag_capacity(bag):
    """`KeyBag.m_Capacity`（bag1=150 / bag2=50 / bag3=100）。"""
    for d in union_cfg.dicts("KeyBag"):
        if _safe_int(d.get("m_ID")) == int(bag):
            return _safe_int(d.get("m_Capacity"), 0)
    return 0


def key_default_container(kind=1, level=1):
    """按 (kind, level) 找一把最低档的钥匙容器（背包 1 里，品阶最低）。"""
    cands = []
    for d in union_cfg.dicts("KeyContainer"):
        if _safe_int(d.get("m_Kind")) != int(kind):
            continue
        if _safe_int(d.get("m_Level")) != int(level):
            continue
        cands.append(_safe_int(d.get("m_KeyContainerID")))
    return min(cands) if cands else 0


def expedition_open_level():
    """Return the highest expedition key level available to this account.

    The client ships all ``KeyContainer`` rows, so seeing a level-2 key in an
    item tooltip does not mean the account has unlocked that expedition tier.
    The official entry is gated by campaign N7-9 and six training stages;
    mirror that gate here when populating the server-side key list.
    ``WOR_EXPEDITION_OPEN_LEVEL`` selects the configured key levels, but it
    never bypasses the campaign or tutorial requirements.
    """
    try:
        configured = int(os.environ.get("WOR_EXPEDITION_OPEN_LEVEL", "2"))
    except (TypeError, ValueError):
        configured = 2
    configured = max(1, min(4, configured))
    try:
        import feature_gates
        if not feature_gates.expedition_open():
            return 0
    except Exception:  # noqa: BLE001
        return 0
    return configured


def expedition_key_row(uid, k):
    """Native key details, including persistent affixes and chest containers."""
    import expedition_slabs
    from expedition_battle import wire_map
    expedition_slabs.repair(k)
    row = {"uiUid": int(uid),
           "uiItemId": int(k.get("itemId") or 0),
           "uiChallengeTimes": int(k.get("used") or 0),
           "uiFinishPercentage": int(k.get("percent") or 0)}
    row.update(vDifficultyId=list(k.get('difficultyIds') or []),
               mWaveReward=wire_map(k.get('waveReward')),
               mMonsterSpecialReward=wire_map(k.get('monsterSpecialReward')),
               vLastTimeReward=list(k.get('lastTimeReward') or []))
    return row


def expedition_ensure_keys():
    """保证已开放层级各有一把最低品质钥匙。

    旧实现只在空列表时补 ``56001``，因此现有账号永远拿不到截图中的
    ``56006``（二级远征）。补钥匙按层级幂等执行，保留玩家已有钥匙，不会
    重复发放；容量按 ``KeyBag.m_Capacity`` 拦截。
    """
    e = expedition()
    keys = e.setdefault("keys", {})
    wanted_levels = range(1, expedition_open_level() + 1)
    changed = False
    for level in wanted_levels:
        kid = key_default_container(1, level)
        if not kid:
            continue
        # A higher-quality key at the same level already unlocks that tier;
        # do not add a duplicate just because its item id differs.
        have_level = False
        bag = 1
        cfg = key_container(kid) or {}
        bag = int(cfg.get("bag") or 1)
        for row in keys.values():
            row_cfg = key_container(row.get("itemId")) or {}
            if (int(row_cfg.get("kind") or 0) == 1
                    and int(row_cfg.get("level") or 0) == int(level)):
                have_level = True
                break
        if have_level:
            continue
        cap = key_bag_capacity(bag) or 150
        bag_count = sum(
            1 for row in keys.values()
            if int((key_container(row.get("itemId")) or {}).get("bag") or 0)
            == bag)
        if bag_count >= cap:
            continue
        e["uidSeq"] = int(e.get("uidSeq") or 0) + 1
        uid = e["uidSeq"]
        keys[us.key(uid)] = {
            "itemId": kid, "used": 0, "percent": 0, "born": us.now()}
        changed = True
    if changed:
        us.mark()
    return e


def expedition_keys_payload():
    """`vKeyList`（vec:CmdExpeditionKey），按 uid 升序保证字节稳定。"""
    import feature_gates
    import expedition_slabs
    expedition_slabs.reconcile()
    # Training gates battle entry, not ownership of already earned keys.
    # Synthetic starter keys are still limited to fully unlocked accounts.
    e = expedition_ensure_keys() if feature_gates.expedition_open() else expedition()
    out = []
    for k in sorted((e.get("keys") or {}), key=lambda x: int(x)):
        row = e["keys"][k]
        out.append(expedition_key_row(int(k), row))
    return out


def expedition_next_reset():
    import expedition_battle
    return int(expedition_battle.reset_period()['nextReset'])


def expedition_draw(key_uid, give_up=False):
    """Compatibility entry point for deferred tablet settlement."""
    import expedition_battle
    return expedition_battle.draw(key_uid, give_up=give_up)


# ---------------------------------------------------------------- SC 构造
def sc_gallery_status(op):
    """31303/31305/31307/31309/31311 共用：只有一个 `stStatus`。"""
    return proto2.enc_wrap(op, {"stStatus": gallery_status_fields()} if enabled() else {})


def sc_gallery_rank(op):
    """31313/31315：`vRankList`(vec:CmdGalleryOfWarRankUnit) + `uiMyRank`。"""
    if not enabled():
        return proto2.enc_wrap(op, {})
    return proto2.enc_wrap(op, {"vRankList": [gallery_rank_unit()], "uiMyRank": 1})


def sc_bossrush_init():
    """22602：`vBossRushUnit`(vec:BossRushEveryIssue) + `bOpenHardMode`。"""
    if not enabled():
        return proto2.enc_wrap(OP_B_INIT_SC, {})
    br = bossrush()
    issue = bossrush_issue()
    ids = bossrush_boss_ids(issue)
    detail = {}
    for bid in ids:
        best = int((br.get("bossBest") or {}).get(us.key(bid)) or 0)
        detail[bid] = {"iMaxScore": best,
                       "bRankReward": 1 if (br.get("rewardTaken") or {}).get(us.key(bid)) else 0,
                       "iMaxScoreToday": best,
                       # 客户端 `IsBossUnlock` 类判断看 iRefreshTime（与公会龙同规约），给当期结束时间
                       "iRefreshTime": int((bossrush_schedule() or {}).get("end") or 0),
                       "uiManualRewardScore": 0}
    unit = {"iIssueId": int(issue), "bRewardBatch": 0}
    # ★ mBossDetail 即使是空的也必须写出来（空 map，不是省略）：
    #   客户端在 `_HandlerMessage_BossRush_GetInit` 里对**本期开放的每个 boss**
    #   补一条 `BossDetail()`，然后 `GetBossRushBossDetailMaxScore` 里做 `0 < detail.iMaxScore`
    #   —— 补出来的那条 iMaxScore 是 nil ⇒ `0 < nil` 在 Lua 5.3 抛 ⇒ 面板静默不刷。
    unit["mBossDetail"] = detail
    return proto2.enc_wrap(OP_B_INIT_SC, {
        "vBossRushUnit": [unit],
        "bOpenHardMode": 1 if int(br.get("hardOpen") or 0) else 0,
    })


def bossrush_rank_unit(boss_id):
    """22604/22608 共用的一行 `CmdBossRushRankUnit`。

    `vHeroData`(tag2) 是 TB → **省略**（见模块头）。
    """
    br = bossrush()
    best = int((br.get("bossBest") or {}).get(us.key(boss_id)) or 0)
    unit = {
        "stRole": {"iZoneId": us.my_zone(), "iUid": us.my_uid()},
        "iScore": best,
        "iUnionId": int(us.union().get("id") or 0),
        "iRoleLevel": us.my_level(),
        "sRoleName": us.my_name(),
    }
    banner = str(us.union().get("banner") or "")
    if banner and banner != "0":
        unit["sUnionBanner"] = banner
    return unit


def sc_bossrush_rank(boss_id):
    """22604：`vRankList` / `iSelfRank` / `iBestScore` / `mDamageEx` / `iSelfPercent`。"""
    if not enabled():
        return proto2.enc_wrap(OP_B_RANK_SC, {})
    br = bossrush()
    best = int((br.get("bossBest") or {}).get(us.key(boss_id)) or 0)
    fields = {"vRankList": [bossrush_rank_unit(boss_id)],
              "iSelfRank": 1,
              "iBestScore": best,
              "iSelfPercent": 100}
    dmg = (br.get("damage") or {}).get(us.key(boss_id))
    if isinstance(dmg, dict):
        fields["mDamageEx"] = {int(boss_id): dmg}     # map:8,CmdFightDamageDataEx（tc 明确）
    return proto2.enc_wrap(OP_B_RANK_SC, fields)


def sc_bossrush_first(issue, boss_ids):
    """22608：`iIssueId` + `vTopRank`(map:8,CmdBossRushRankUnit) + `mSelfRank` + `mSelfPercent`。"""
    if not enabled():
        return proto2.enc_wrap(OP_B_FIRST_SC, {})
    ids = [b for b in (boss_ids or []) if int(b) > 0] or bossrush_boss_ids(issue)
    fields = {"iIssueId": int(issue)}
    top = {int(b): bossrush_rank_unit(int(b)) for b in ids}
    if top:
        fields["vTopRank"] = top
    fields["mSelfRank"] = {int(b): 1 for b in ids}
    fields["mSelfPercent"] = {int(b): 100 for b in ids}
    return proto2.enc_wrap(OP_B_FIRST_SC, fields)


def sc_bossrush_report(boss_id):
    """22610：`vFightReport`(vec:BossFightReportUnit)，省略 TB 的 vHeroProfileData。"""
    if not enabled():
        return proto2.enc_wrap(OP_B_REPORT_SC, {})
    br = bossrush()
    rows = [r for r in ((br.get("report") or {}).get(us.key(boss_id)) or [])
            if isinstance(r, dict)]
    if not rows:
        # 没有战斗记录时给一条「本期最好分」的占位，避免面板空 —— 但分数取真值
        best = int((br.get("bossBest") or {}).get(us.key(boss_id)) or 0)
        if best:
            rows = [{"iChallengeTime": us.now(), "iUsedTime": 60, "iScore": best}]
    return proto2.enc_wrap(OP_B_REPORT_SC, {"vFightReport": rows} if rows else {})


def sc_bossrush_hero(hero_id):
    """22612：`stHeroData`(T:BossRushHeroData)，省略 mSkillLevel / vEquipData 两个 TB 字段。

    ★ `BossRushHeroData.iHeroId` 是 **base id**（客户端拿它查 `CData_Hero`），
      实例 uid 走 `iHeroUId`。两个 id 在 `gamedata.hero()` 里分别是
      `iBaseId`（2004/2005）与 `iHeroId`（100001/100002）—— 写反了客户端查不到配置。
    """
    if not enabled():
        return proto2.enc_wrap(OP_B_HERORANK_SC, {})
    h = {}
    try:
        h = gamedata.hero(int(hero_id)) or {}
    except Exception:  # noqa: BLE001
        h = {}
    if not isinstance(h, dict):
        h = {}
    # hero() 按**实例 uid** 索引；如果调用方传的本来就是 base id，hero() 会返回空
    if not h:
        try:
            for cand in (gamedata.heroes() or []):
                if int(cand.get("iBaseId") or 0) == int(hero_id or 0):
                    h = cand
                    break
        except Exception:  # noqa: BLE001
            h = {}
    data = {"iHeroId": int(h.get("iBaseId") or hero_id or 0),
            "iLevel": int(h.get("iLevel") or 0),
            "iStarLevel": int(h.get("iStarLevel") or 0),
            "iSublimLevel": int(h.get("iSublimLevel") or 0),
            "iHeroUId": int(h.get("iHeroId") or 0),
            "iPower": int(h.get("iPower") or 0),
            "iDamageNum": 0, "iSufferNum": 0, "iTreatNum": 0,
            "ulOverflowDamageNum": 0, "ulOverflowTreatNum": 0}
    return proto2.enc_wrap(OP_B_HERORANK_SC, {"stHeroData": data})


def sc_bossrush_shop(issue):
    """22614：`iIssueId` + `vShopLimit`(vec:BossRushShopBuyLimit)。

    `vShopLimit` **永远发全架**（理由见 `bossrush_shop_limit` 的长注释）。
    """
    if not enabled():
        return proto2.enc_wrap(OP_B_SHOP_SC, {})
    lim = bossrush_shop_limit(issue)
    return proto2.enc_wrap(OP_B_SHOP_SC,
                           {"iIssueId": int(issue), "vShopLimit": lim} if lim
                           else {"iIssueId": int(issue)})


def sc_bossrush_book():
    """22618：`mBossRushBook`(map:8,BossRushRecord)，省略 TB 的 vHero。"""
    if not enabled():
        return proto2.enc_wrap(OP_B_BOOK_SC, {})
    br = bossrush()
    book = {}
    for k, v in (br.get("book") or {}).items():
        if not isinstance(v, dict):
            continue
        book[int(k)] = v
    return proto2.enc_wrap(OP_B_BOOK_SC, {"mBossRushBook": book} if book else {})


def sc_expedition_list():
    """30202：`vKeyList` / `uiChallengeTimes` / `uiNextResetTime`。"""
    if not enabled():
        return proto2.enc_wrap(OP_E_LIST_SC, {})
    import expedition_battle
    e = expedition_battle.reset_period()
    return proto2.enc_wrap(OP_E_LIST_SC, {
        "vKeyList": expedition_keys_payload(),
        "uiChallengeTimes": int(e.get("challengeTimes") or 0),
        "uiNextResetTime": expedition_next_reset(),
    })


def sc_expedition_draw(res):
    """30204：`vWaveReward`(vec:CmdWaveReward)。

    元素 `CmdWaveReward{ stSource(T:CmdIDNum), vReward(vec:CmdIDNum) }` —— 两个 tc 都明确，
    直接给 dict 即可（不需要 raw）。
    """
    if not enabled():
        return proto2.enc_wrap(OP_E_DRAW_SC, {})
    rows = res.get('waveRewards') or []
    return proto2.enc_wrap(OP_E_DRAW_SC, {"vWaveReward": rows} if rows else {})


def expedition_used_rank():
    """30206 的 `vUsedRank` 元素：**我自己队伍里的英雄**，不是编造的玩家数据。

    ★ 英雄的两个 id 必须分清（`gamedata.heroes()` 实测）：
        `iHeroId` = **实例 uid**（100001、100002…，每张卡一个）
        `iBaseId` = **配置 base id**（2004、2005…，客户端用它查 `CData_Hero`）
      `CmdExpeditionHeroUsedRankUnit.uiBaseId` 要的是**后者**。
      用错的那个（给 100001）客户端查不到英雄配置 ⇒ 榜上空条目/占位图。
      证据：`ExpeditionData` 里所有英雄相关调用都是 `...ByBaseId(baseId)`
      （`GetHeroPowerByBaseId` / `GetHeroNameByBaseId` / `GetHeroHeadIconByBaseId`）。

    `uiHotParam` 的真实语义（`GetExpeditionKeyPower` /
    `CheckExpeditionHasSpecifyMonster` 那条链）没有 A 级证据，这里给 1 = 「在用一次」。
    诚实标注：真实使用率统计需要战斗打点，本轮没做（见「诚实清单」第 5 条）。
    """
    out = []
    try:
        _tid, team = gamedata.team()
        for t in (team or []):
            try:
                hid = int(t[0] if isinstance(t, (list, tuple)) else t)
            except (TypeError, ValueError):
                continue
            h = gamedata.hero(hid) or {}
            base = int(h.get("iBaseId") or 0)
            if base:
                out.append({"uiBaseId": base, "uiHotParam": 1})
    except Exception:  # noqa: BLE001
        out = []
    return out


# ---------------------------------------------------------------- handlers
def h_gallery_init(ctx):
    """31302 -> 31303：殿堂初始化（唯一闸门）。"""
    gallery_init()
    g = gallery()
    n_rec = len([r for r in (g.get("record") or []) if isinstance(r, dict)])
    return (sc_gallery_status(OP_G_INIT_SC),
            "GalleryOfWar_GetInit_SC(issue=%s boss=%s hp=%s 记录%d 已领%d)"
            % (g.get("issueId"), g.get("bossProgressId"), gallery_boss_hp(),
               n_rec, len(g.get("drawnReward") or [])))


def h_gallery_save_pending(ctx):
    """31304 -> 31305：把待结算记录落定（CS 无字段，见模块头 ⑨）。"""
    g = gallery()
    pend = g.get("pending")
    if isinstance(pend, dict) and pend:
        recs = [r for r in (g.get("record") or []) if isinstance(r, dict)]
        recs.append(pend)
        g["record"] = recs[-20:]           # 只留最近 20 条（配置没有上限，客户端也只画前几条）
        score = int(pend.get("uiScore") or 0)
        if score > int(g.get("bestScore") or 0):
            g["bestScore"] = score
            g["bestTime"] = int(pend.get("uiChallengeTime") or us.now())
        g["pending"] = None
        us.mark()
    return (sc_gallery_status(OP_G_SAVEPENDING_SC),
            "GalleryOfWar_SavePending_SC(%s)"
            % ("落定 1 条" if isinstance(pend, dict) and pend else "无待结算"))


def h_gallery_retry(ctx):
    """31306 -> 31307：重试上一条记录 = 丢掉待结算（不写进 vRecord）。"""
    g = gallery()
    had = isinstance(g.get("pending"), dict) and bool(g["pending"])
    g["pending"] = None
    us.mark()
    return (sc_gallery_status(OP_G_RETRY_SC),
            "GalleryOfWar_RetryLastRecord_SC(%s)" % ("丢弃待结算" if had else "无待结算"))


def h_gallery_reset(ctx):
    """31308 -> 31309：清空全部记录（**不动已领奖**，配表里没有回收语义）。"""
    g = gallery()
    n = len(g.get("record") or [])
    g["record"] = []
    g["pending"] = None
    g["bossProgressId"] = 1
    g["bossDamage"] = 0
    us.mark()
    return (sc_gallery_status(OP_G_RESET_SC),
            "GalleryOfWar_ResetAllRecord_SC(清 %d 条记录)" % n)


def h_gallery_draw(ctx):
    """31310 -> 31311：按 `GalleryReward.m_RewardCondition` 分数阈值领奖。"""
    top = _top(ctx.get("cs"))
    rid = _int(top, 0, 0)
    g = gallery()
    act = gallery_activity() or {}
    taken = set(int(x) for x in (g.get("drawnReward") or []))
    best = int(g.get("bestScore") or 0)

    picked, items = None, []
    for row in gallery_reward_rows(act.get("rewardGroup")):
        if int(row["id"]) != int(rid):
            continue
        if rid in taken:
            picked = {"ok": False, "reason": "第 %s 档已领过" % rid}
            break
        if best < int(row["condition"]):
            picked = {"ok": False,
                      "reason": "分数不足（需 %d 有 %d）" % (row["condition"], best)}
            break
        picked, items = {"ok": True}, row["items"]
        break
    if picked is None:
        picked = {"ok": False, "reason": "rewardId %s 不在本次活动奖励表里" % rid}

    if picked.get("ok"):
        for iid, num in items:
            gamedata.add_item(int(iid), int(num))
        g.setdefault("drawnReward", []).append(int(rid))
        g["drawnReward"] = sorted(set(int(x) for x in g["drawnReward"]))
        us.mark()
        ctx["t9_gallery"] = {"draw": {"ok": True, "rewardId": int(rid),
                                      "items": items}}
        return (sc_gallery_status(OP_G_DRAW_SC),
                "GalleryOfWar_DrawReward_SC(领第%d档 %d 种)" % (rid, len(items)))
    ctx["t9_gallery"] = {"draw": {"ok": False, "rewardId": int(rid),
                                  "reason": picked.get("reason")}}
    return (sc_gallery_status(OP_G_DRAW_SC),
            "GalleryOfWar_DrawReward_SC(拒绝: %s)" % picked.get("reason"))


def h_gallery_worldrank(ctx):
    """31312 -> 31313：世界榜（单人服 = 自己 1 条）。"""
    return (sc_gallery_rank(OP_G_WORLDRANK_SC), "GalleryOfWar_GetWorldRank_SC(1 行)")


def h_gallery_unionrank(ctx):
    """31314 -> 31315：公会榜。客户端在没有公会时根本不发这个 op（模块头 ⑩）。"""
    return (sc_gallery_rank(OP_G_UNIONRANK_SC), "GalleryOfWar_GetUnionRank_SC(1 行)")


def h_bossrush_init(ctx):
    """22601 -> 22602：BossRush 初始化。"""
    issue = bossrush_issue()
    ids = bossrush_boss_ids(issue)
    sch = bossrush_schedule() or {}
    just_opened = bossrush_sync_hard()
    if just_opened:
        ctx["t9_bossrush"] = {"hardJustOpened": True}
    return (sc_bossrush_init(),
            "BossRush_GetInit_SC(issue=%s%s boss%d 个 shop=%s 困难%s)"
            % (issue, "(兜底期)" if sch.get("_fallback") else "", len(ids),
               sch.get("shopId"), "开" if bossrush().get("hardOpen") else "关"))


def h_bossrush_rank(ctx):
    """22603 -> 22604：单 boss 排行（CS: iIssueId / iBossId / iTime）。"""
    top = _top(ctx.get("cs"))
    issue = _int(top, 0, 0) or bossrush_issue()
    bid = _int(top, 1, 0)
    br = bossrush()
    best = int((br.get("bossBest") or {}).get(us.key(bid)) or 0)
    return (sc_bossrush_rank(bid),
            "BossRush_GetRankList_SC(issue=%s boss=%s 最好分%d 1 行)"
            % (issue, bid, best))


def h_bossrush_draw(ctx):
    """22605 -> 22606：按 `BossScoreReward` 领分档奖（CS: vBossId 列表）。"""
    top = _top(ctx.get("cs"))
    issue = _int(top, 0, 0) or bossrush_issue()
    ids = _ints(top, 2) or bossrush_boss_ids(issue)
    br = bossrush()
    sch = bossrush_schedule() or {}
    sign = _safe_int(sch.get("scoreSign"), 1)
    got_total, newly_all = 0, {}
    for bid in ids:
        best = int((br.get("bossBest") or {}).get(us.key(bid)) or 0)
        taken = set(int(x) for x in ((br.get("rewardTaken") or {}).get(us.key(bid)) or []))
        newly, items = [], []
        for row in bossrush_score_award(sign, bid):
            dan = int(row["dan"])
            if dan in taken or best < int(row["score"]):
                continue
            newly.append(dan)
            items.extend(row["items"])
        if not newly:
            continue
        for iid, num in items:
            gamedata.add_item(int(iid), int(num))
        br.setdefault("rewardTaken", {})[us.key(bid)] = sorted(taken | set(newly))
        newly_all[bid] = newly
        got_total += len(items)
    if newly_all:
        us.mark()
    return (proto2.enc_wrap(OP_B_DRAW_SC, {}),
            "BossRush_DrawReward_SC(%s)" % (
                "领 %s 共 %d 种" % (newly_all, got_total) if newly_all else "没有可领档位"))


def h_bossrush_first(ctx):
    """22607 -> 22608：首杀榜。"""
    top = _top(ctx.get("cs"))
    issue = _int(top, 0, 0) or bossrush_issue()
    ids = _ints(top, 1) or bossrush_boss_ids(issue)
    return (sc_bossrush_first(issue, ids),
            "BossRush_GetFirstRank_SC(issue=%s boss%d 个)" % (issue, len(ids)))


def h_bossrush_report(ctx):
    """22609 -> 22610：自己的战斗报告（CS: iBossId / uiIssueId）。"""
    top = _top(ctx.get("cs"))
    bid = _int(top, 0, 0)
    return (sc_bossrush_report(bid),
            "BossRush_GetSelfFightReport_SC(boss=%s)" % bid)


def h_bossrush_hero(ctx):
    """22611 -> 22612：点开某个英雄的战报详情。

    CS 字段（proto_all 实测）：t0 iZoneId / t1 iRoleId / t2 iHeroId / t3 iIssueId
                              / t4 iBossId / t5 iTime
    """
    top = _top(ctx.get("cs"))
    hid = _int(top, 2, 0)
    bid = _int(top, 4, 0)
    if hid <= 0:
        hid = bid                      # 客户端偶尔只给 bossId（点的是「本场最佳英雄」）
    return (sc_bossrush_hero(hid), "BossRush_ViewHeroRankDetail_SC(hero=%s)" % hid)


def h_bossrush_shop(ctx):
    """22613 -> 22614：货架（客户端在 22602 之后立刻发这条，必须真回）。"""
    issue = bossrush_issue()
    sch = bossrush_schedule() or {}
    rows = bossrush_shop(sch.get("shopId", 1))
    return (sc_bossrush_shop(issue),
            "BossRush_GetShopList_SC(issue=%s %d 件)" % (issue, len(rows)))


def h_bossrush_buy(ctx):
    """22615 -> 22616：买一件（扣 `m_Price`，记限购）。"""
    top = _top(ctx.get("cs"))
    pid = _int(top, 0, 0)
    num = _int(top, 1, 1) or 1
    res = bossrush_shop_buy(pid, num)
    if not res.get("ok"):
        return (proto2.enc_wrap(OP_B_BUY_SC, {}),
                "BossRush_ShopBuy_SC(拒绝: %s)" % res.get("reason"))
    return (proto2.enc_wrap(OP_B_BUY_SC, {}),
            "BossRush_ShopBuy_SC(pid=%s ×%d 花 %s 得 %s 已购%d)"
            % (pid, num, res["paid"], res["got"], res["bought"]))


def h_bossrush_book(ctx):
    """22617 -> 22618：图鉴记录。"""
    return (sc_bossrush_book(), "BossRush_BookRecord_SC(%d 个 boss)"
            % len(bossrush().get("book") or {}))


def h_bossrush_harddraw(ctx):
    """22619 -> 22620：困难模式奖励（`BossRushDifficultyAward`，m_ID 101/102/103）。"""
    top = _top(ctx.get("cs"))
    bid = _int(top, 1, 0) or _int(top, 0, 0)
    br = bossrush()
    best = int((br.get("bossBest") or {}).get(us.key(bid)) or 0)
    taken = set(int(x) for x in ((br.get("rewardTaken") or {}).get("hard_%s" % bid) or []))
    newly, items = [], []
    for row in bossrush_hard_award(bid):
        dan = int(row["dan"])
        if dan in taken or best < int(row["hpRange"]):
            continue
        newly.append(dan)
        items.extend(row["items"])
    if not newly:
        return (proto2.enc_wrap(OP_B_HARDDRAW_SC, {}),
                "BossRush_DrawHardModeReward_SC(boss=%s 无可领)" % bid)
    for iid, num in items:
        gamedata.add_item(int(iid), int(num))
    br.setdefault("rewardTaken", {})["hard_%s" % bid] = sorted(taken | set(newly))
    us.mark()
    return (proto2.enc_wrap(OP_B_HARDDRAW_SC, {}),
            "BossRush_DrawHardModeReward_SC(boss=%s 领档%s %d 种)"
            % (bid, newly, len(items)))


def h_expedition_list(ctx):
    """30201 -> 30202：钥匙列表。"""
    import expedition_slabs
    expedition_slabs.reconcile()
    import feature_gates
    if not feature_gates.expedition_entry_open():
        ctx["t9_expedition_locked"] = True
        return (proto2.enc_wrap(OP_E_LIST_SC, {}),
                "Expedition_GetList_SC(未开放：需通关 N7-9)")
    if not feature_gates.expedition_open():
        # Earned tablets use their own validated key-aware battle entry.
        # This branch only suppresses synthetic starter keys.
        ctx["t9_expedition_training"] = True
        body = sc_expedition_list()
        gamedata.flush()
        return body, 'Expedition_GetList_SC(earned tablet instances synchronized)'
    e = expedition()
    keys = expedition_keys_payload()
    body = sc_expedition_list()
    gamedata.flush()
    return (body,
            "Expedition_GetList_SC(%d 把钥匙 本周期已用%d/%d，4天重置)"
            % (len(keys), int(e.get("challengeTimes") or 0), expedition_period_limit()))


def h_expedition_draw(ctx):
    """30203 -> 30204：领一把钥匙的奖励（CS: uiKeyUid / bGiveUp）。"""
    top = _top(ctx.get("cs"))
    uid = _int(top, 0, 0)
    give_up = bool(_int(top, 1, 0))
    import expedition_battle
    res = expedition_battle.draw(uid, give_up=give_up, ctx=ctx)
    res["keyUid"] = uid
    ctx["t9_expedition"] = {"draw": res}
    if not res.get("ok"):
        ctx['response_code'] = 1200
        return (proto2.enc_wrap(OP_E_DRAW_SC, {}),
                "Expedition_DrawReward_SC(拒绝: %s)" % res.get("reason"))
    gamedata.flush()
    return (sc_expedition_draw(res),
            "Expedition_DrawReward_SC(key=%s%s %d 种%s)"
            % (uid, " 放弃" if give_up else "", len(res["rewards"]),
               " 耐久耗尽已销毁" if res.get("removed") else ""))


def h_expedition_usedrank(ctx):
    """30205 -> 30206：英雄使用率榜（本地服 = 自己队伍）。"""
    import feature_gates
    if not feature_gates.expedition_open():
        return (proto2.enc_wrap(OP_E_USEDRANK_SC, {}),
                "Expedition_UsedRank_SC(练兵未完成)")
    rows = expedition_used_rank()
    return (proto2.enc_wrap(OP_E_USEDRANK_SC, {"vUsedRank": rows} if rows else {})
            if enabled() else proto2.enc_wrap(OP_E_USEDRANK_SC, {}),
            "Expedition_UsedRank_SC(%d 个英雄)" % len(rows))


def h_expedition_decompose(ctx):
    """30207 -> 30208：分解钥匙（CS: vKeyUidList）。"""
    import feature_gates
    if not feature_gates.expedition_entry_open():
        return (proto2.enc_wrap(OP_E_DECOMPOSE_SC, {}),
                "Expedition_DecomposeKey_SC(拒绝：练兵未完成)")
    top = _top(ctx.get("cs"))
    uids = _ints(top, 0)
    e = expedition()
    removed = []
    for uid in uids:
        kk = us.key(uid)
        row = (e.get("keys") or {}).get(kk)
        if not row:
            continue
        if not key_can_destroy(row.get("itemId")):
            continue
        if row.get('activeFight'):
            continue
        (e.get("keys") or {}).pop(kk, None)
        removed.append(int(uid))
    if removed:
        us.mark()
        gamedata.flush()
    ctx["t9_expedition"] = {"delete": removed}
    return (proto2.enc_wrap(OP_E_DECOMPOSE_SC, {}),
            "Expedition_DecomposeKey_SC(分解 %d 把 %s)" % (len(removed), removed))


def h_expedition_batch(ctx):
    """30209 -> 30210：批量领奖/放弃（CS: vGiveUpList / vDrawList）。"""
    import feature_gates
    if not feature_gates.expedition_entry_open():
        return (proto2.enc_wrap(OP_E_BATCH_SC, {}),
                "Expedition_DrawRewardBatch_SC(练兵未完成)")
    top = _top(ctx.get("cs"))
    giveups = _ints(top, 0)
    draws = _ints(top, 1)
    import expedition_battle
    removed, ok_n, item_n = [], 0, 0
    wave_rewards = {}
    for uid in dict.fromkeys(giveups):
        r = expedition_battle.draw(uid, give_up=True, ctx=ctx)
        if r.get("ok"):
            removed.extend(r.get("removed") or [])
    for uid in dict.fromkeys(draws):
        if uid in giveups:
            continue
        r = expedition_battle.draw(uid, give_up=False, ctx=ctx)
        if r.get("ok"):
            ok_n += 1
            item_n += len(r.get("rewards") or [])
            removed.extend(r.get("removed") or [])
            wave_rewards[int(uid)] = r.get('waveRewards') or []
    ctx["t9_expedition"] = {"batch": {"draw": ok_n, "delete": removed, 'update': giveups}}
    gamedata.flush()
    return (proto2.enc_wrap(OP_E_BATCH_SC, {"uiLogTime": us.now(), 'mWaveReward': wave_rewards} if enabled() else {}),
            "Expedition_DrawRewardBatch_SC(领%d把 %d 种 丢%d把)"
            % (ok_n, item_n, len(giveups)))


def on_stage_finish(stage_id, score=None, ctx=None):
    """通关回调（`handlers.h_stage_finish` 里那个通用链会调它）。

    契约见 `handlers.py` 第 986~1021 行的注释：
        on_stage_finish(stage_id, score=None, **kw) -> bool | (bool, extra)
      真调方式是 `_fn(base_id, score=new, ctx=ctx)`（按名字绑定），所以这里的形参名
      **必须**是 `stage_id` / `score` / `ctx`，改名就绑不上。

    两条判据都来自配置真值，不猜：
      · 殿堂关 = `GalleryActivityBase.m_StageId`（实测 5401001）
        —— 与 `GalleryOfWarData#main/85 GetCurrentStageId` 里
           `RaidSubEntry.m_RaidID == RaidType.GalleryOfWar` 指向的 `m_RelationStageID[0]` 一致
           （`RaidSubEntry` 1101 行：m_RaidID=11、m_RelationStageID=[5401001]、m_RelationChapterID=5401）
      · BossRush 关 = `BossRushBase.m_BossStage`（12 个普通 + 3 个困难，实测 5101005…5151001）

    幂等：同一 stage 连续通关只会推进一次进度（判据是分数/首次击杀），不会重复发奖。
    """
    try:
        sid = int(stage_id or 0)
    except (TypeError, ValueError):
        return False
    if not sid:
        return False
    sc = int(score or 0)
    hit = False

    # Dedicated handlers validate the native context and commit only SavePending.
    import gallery_war
    if gallery_war.is_stage(sid):
        return True

    # —— BossRush
    bid = bossrush_stage_boss(sid)
    if bid:
        # Boss book owns the issued fight and mCommonScore integral contract.
        return True
    return hit


HANDLERS = {
    OP_G_INIT_CS: h_gallery_init,
    OP_G_SAVEPENDING_CS: h_gallery_save_pending,
    OP_G_RETRY_CS: h_gallery_retry,
    OP_G_RESET_CS: h_gallery_reset,
    OP_G_DRAW_CS: h_gallery_draw,
    OP_G_WORLDRANK_CS: h_gallery_worldrank,
    OP_G_UNIONRANK_CS: h_gallery_unionrank,
    OP_B_INIT_CS: h_bossrush_init,
    OP_B_RANK_CS: h_bossrush_rank,
    OP_B_DRAW_CS: h_bossrush_draw,
    OP_B_FIRST_CS: h_bossrush_first,
    OP_B_REPORT_CS: h_bossrush_report,
    OP_B_HERORANK_CS: h_bossrush_hero,
    OP_B_SHOP_CS: h_bossrush_shop,
    OP_B_BUY_CS: h_bossrush_buy,
    OP_B_BOOK_CS: h_bossrush_book,
    OP_B_HARDDRAW_CS: h_bossrush_harddraw,
    OP_E_LIST_CS: h_expedition_list,
    OP_E_DRAW_CS: h_expedition_draw,
    OP_E_USEDRANK_CS: h_expedition_usedrank,
    OP_E_DECOMPOSE_CS: h_expedition_decompose,
    OP_E_BATCH_CS: h_expedition_batch,
}


# ---------------------------------------------------------------- 推送
def push_bossrush_report(boss_id):
    """20209 `Cmd_Push_BossRushFightReportUpdate{ iBossId, stCmdFightReportUnit }`。

    ★ 字段名就是 `stCmdFightReportUnit`（客户端 dump 原名，`BossRushData` 里
      `_HandlerPush_BossRushFightReportUpdate` 读 `msg.stCmdFightReportUnit`）。
    """
    br = bossrush()
    best = int((br.get("bossBest") or {}).get(us.key(boss_id)) or 0)
    unit = {"iChallengeTime": us.now(), "iUsedTime": 60, "iScore": best}
    return proto2.enc_wrap(PUSH_B_FIGHTREPORT,
                           {"iBossId": int(boss_id), "stCmdFightReportUnit": unit})


def push_bossrush_hardopen():
    """20305 `Cmd_Push_BossRushHardModeOpen` —— SC 无字段（`70 80`）。"""
    return proto2.enc_wrap(PUSH_B_HARDOPEN, {})


def push_expedition_update():
    """20246 `Cmd_Push_ExpeditionKeyUpdate{ vExpeditionKeyList }`。"""
    return proto2.enc_wrap(PUSH_E_KEYUPDATE,
                           {"vExpeditionKeyList": expedition_keys_payload()})


def push_expedition_delete(uids):
    """20247 `Cmd_Push_ExpeditionKeyDelete{ vUid, uiChallengeTimes, uiNextResetTime }`。

    ★ 三个字段都要给：客户端会**同时刷新两个计数**（模块头 ⑥），只发 vUid 会让
      「本月已用次数」停在旧值。
    """
    e = expedition()
    uids = [int(x) for x in (uids or []) if int(x) > 0]
    if not uids:
        return None
    return proto2.enc_wrap(PUSH_E_KEYDELETE, {
        "vUid": uids,
        "uiChallengeTimes": int(e.get("challengeTimes") or 0),
        "uiNextResetTime": expedition_next_reset(),
    })


def pushes(op, ctx):
    """post_push 转发。**必须在最前面 pop 清账**（阶段487：一次领奖推 12 万条）。"""
    gal = ctx.pop("t9_gallery", None)
    brs = ctx.pop("t9_bossrush", None)
    exp = ctx.pop("t9_expedition", None)
    out = []
    if gal:
        pass          # 殿堂的 5 个 SC 自带 stStatus，客户端不靠推送刷新
    if brs:
        try:
            bid = int(brs.get("bossId") or 0)
            if bid:
                out.append((PUSH_B_FIGHTREPORT, push_bossrush_report(bid),
                            "Push_BossRushFightReportUpdate(boss%d)" % bid))
        except Exception as e:  # noqa: BLE001
            print("[gallery_bossrush] 推送 20209 失败: %r" % (e,))
        if brs.get("hardJustOpened"):
            try:
                out.append((PUSH_B_HARDOPEN, push_bossrush_hardopen(),
                            "Push_BossRushHardModeOpen"))
            except Exception as e:  # noqa: BLE001
                print("[gallery_bossrush] 推送 20305 失败: %r" % (e,))
    if exp:
        delete = list(exp.get("delete") or [])
        batch = exp.get("batch") or {}
        delete.extend(batch.get("delete") or [])
        draw = exp.get("draw") or {}
        delete.extend(draw.get("removed") or [])
        try:
            if delete:
                body = push_expedition_delete(delete)
                if body:
                    out.append((PUSH_E_KEYDELETE, body,
                                "Push_ExpeditionKeyDelete(%d)" % len(delete)))
            if (exp.get("draw") and not delete) or batch.get('update'):
                out.append((PUSH_E_KEYUPDATE, push_expedition_update(),
                            "Push_ExpeditionKeyUpdate"))
        except Exception as e:  # noqa: BLE001
            print("[gallery_bossrush] 推送 20246/20247 失败: %r" % (e,))
    return out


# ---------------------------------------------------------------- 自检
def _selftest():
    """四层自检。**用临时存档**（`state.SAVE_PATH`），绝不碰玩家真档。

    ★ [阶段501] 开头切回**收费形态**（本自检测「耐久耗尽后钥匙被删」「月次数上限」。
    免费形态的断言在 `_selftest_free501.py`）。
    """
    import tempfile
    import json
    import io
    import sdp
    import state as _state
    import free_entry

    keep_env = free_entry.paid_mode()
    fails = []
    real = _state.SAVE_PATH
    tmp = tempfile.mkdtemp(prefix="s500_t9_")
    # Keep the self-test usable outside the original author's checkout.  The
    # exported protocol is colocated with this project in normal installs, and
    # WOR_PROTO_ALL remains an explicit override for alternate exports.
    proto_path = os.environ.get(
        "WOR_PROTO_ALL",
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                     "_docs", "proto_all.json"))
    proto_all = json.load(io.open(proto_path, encoding="utf-8"))

    def tags_of(body):
        """一份 SC 字节的**顶层** tag 集合（用于与 proto_all 对表）。"""
        fs, used = sdp.parse_struct(body)
        top = fs[0].value if (len(fs) == 1 and fs[0].typ == T_SBEG) else fs
        return {f.tag for f in top}, used

    def expect_tags(sc_id):
        return {f["tag"] for f in proto_all[str(sc_id)]["fields"]}

    try:
        _state.SAVE_PATH = os.path.join(tmp, "save.json")
        gamedata._D = None
        gamedata.doc()["stages"].update(
            {"1007009": 3,
             **{str(sid): 3 for sid in range(4809001, 4809007)}})
        us.dungeon()          # 建桶
        u = us.union()
        u["id"], u["post"], u["name"] = 1, 1, "测试公会"
        us.self_member()

        print("① 配置真值（三个子系统的表读没读到）")
        act = gallery_activity()
        print("   殿堂活动 %s  stage=%s rewardGroup=%s%s"
              % ((act or {}).get("id"), (act or {}).get("stageId"),
                 (act or {}).get("rewardGroup"),
                 "  [兜底期]" if (act or {}).get("_fallback") else ""))
        if not act:
            fails.append("GalleryActivityBase 读不到任何活动")
        per = gallery_point_per_boss()
        print("   每 boss 总血量 vGalleryPointCalculate = %d" % per)
        if per <= 0:
            fails.append("vGalleryPointCalculate 非正")
        rows = gallery_boss_rows()
        print("   GalleryBossBase %d 行，maxProgress=%d" % (len(rows), gallery_max_progress()))
        if not rows:
            fails.append("GalleryBossBase 空")
        rw = gallery_reward_rows((act or {}).get("rewardGroup"))
        print("   GalleryReward 本期 %d 档，阈值 %s"
              % (len(rw), [r["condition"] for r in rw]))
        if not rw:
            fails.append("GalleryReward 本期为空")

        sch = bossrush_schedule()
        ids = bossrush_boss_ids()
        print("   BossRush 排期 %s (shop=%s sign=%s)%s  boss=%s"
              % ((sch or {}).get("id"), (sch or {}).get("shopId"),
                 (sch or {}).get("scoreSign"),
                 "  [兜底期]" if (sch or {}).get("_fallback") else "", ids))
        if not sch:
            fails.append("BossRushActivitySchedule 读不到 Normal 排期")
        if not ids:
            fails.append("BossRush 本期没有 boss")
        shop = bossrush_shop((sch or {}).get("shopId", 1))
        print("   BossRush 货架 %d 件，首件 %s" % (len(shop), shop[0] if shop else None))
        if not shop:
            fails.append("BossRushActivityShop 读不到货架")

        e = expedition_ensure_keys()
        keys = expedition_keys_payload()
        print("   远征钥匙 %d 把，本月已用 %d / 上限 %d，下次重置 %s"
              % (len(keys), e.get("challengeTimes") or 0, expedition_monthly_limit(),
                 time.strftime("%Y-%m-%d", time.gmtime(expedition_next_reset()))))
        if not keys:
            fails.append("远征钥匙为空")
        if expedition_next_reset() <= us.now():
            fails.append("uiNextResetTime 不是未来时间")

        print()
        print("② 三个 GetInit SC 字节能被 sdp.parse_struct 完整解析")
        cases = [
            ("殿堂 31303", OP_G_INIT_SC, sc_gallery_status(OP_G_INIT_SC)),
            ("BossRush 22602", OP_B_INIT_SC, sc_bossrush_init()),
            ("远征 30202", OP_E_LIST_SC, sc_expedition_list()),
        ]
        for name, sc, body in cases:
            fs, used = sdp.parse_struct(body)
            print("   %-16s %4dB 解析 %d/%d  %s"
                  % (name, len(body), used, len(body), body.hex(" ")[:48]))
            if used != len(body):
                fails.append("%s 解析长度不符 %d/%d" % (name, used, len(body)))
            if not body or body == b"\x70\x80":
                fails.append("%s 是空对象（未实现）" % name)

        print()
        print("③ 顶层 tag 与 proto_all.json 一致")
        for name, sc, body in cases:
            got, _u = tags_of(body)
            want = expect_tags(sc)
            print("   %-16s tag=%s  允许=%s" % (name, sorted(got), sorted(want)))
            if not got <= want:
                fails.append("%s 出现了非法 tag %s" % (name, sorted(got - want)))

        print()
        print("③b raw 只许用在 tc=None 的字段上（写错会造坏字节）")
        cases2 = [
            ("31303", sc_gallery_status(OP_G_INIT_SC)),
            ("31313", sc_gallery_rank(OP_G_WORLDRANK_SC)),
            ("22602", sc_bossrush_init()),
            ("30202", sc_expedition_list()),
            ("22618", sc_bossrush_book()),
        ]
        bad = []
        for label, body in cases2:
            fs, _u = sdp.parse_struct(body)
            stack = fs if not (len(fs) == 1 and fs[0].typ == T_SBEG) else list(fs[0].value)
            guard = 0
            while stack and guard < 4000:
                guard += 1
                f = stack.pop(0)
                if f.typ in (T_VEC, T_MAP):
                    cnt, sub = f.value
                    # raw 写坏的典型特征：容器声明了元素，但一个元素都没读出来
                    if cnt and not sub:
                        bad.append("%s tag=%d 声明 %d 个元素实际 0 个"
                                   % (label, f.tag, cnt))
                    for x in sub:
                        if x.typ == T_SBEG:
                            stack.extend(x.value)
        print("   可疑容器: %s" % (bad or "无"))
        if bad:
            fails.append("容器结构可疑: %s" % bad)

        print()
        print("④ TB 字段的 raw 字节：解析回来逐字段对 tag")
        # vBestRecord（CmdGalleryOfWarRankContent tag1, tc=None）
        g = gallery()
        g["record"] = [gallery_record_row(12345)]
        g["bestScore"] = 12345
        g["bestTime"] = us.now()
        us.mark()
        rank = sc_gallery_rank(OP_G_WORLDRANK_SC)
        fs, used = sdp.parse_struct(rank)
        print("   31313 %dB 解析 %d/%d" % (len(rank), used, len(rank)))
        if used != len(rank):
            fails.append("31313 解析不完整")
        top = fs[0].value if (len(fs) == 1 and fs[0].typ == T_SBEG) else fs
        has_vec = any(f.tag == 0 and f.typ == T_VEC for f in top)
        print("   31313 含 vRankList: %s" % has_vec)
        if not has_vec:
            fails.append("31313 没发 vRankList")
        unit = None
        for f in top:
            if f.tag == 0 and f.typ == T_VEC:
                els = [x for x in f.value[1] if x.typ == T_SBEG]
                unit = els[0] if els else None
        if unit is None:
            fails.append("31313 排行元素为空")
        else:
            utags = {x.tag for x in unit.value}
            print("   排行行 tag=%s（0=stProfile 2=stContent）" % sorted(utags))
            if 0 not in utags:
                fails.append("排行行缺 stProfile（req=1）")
            content = None
            for x in unit.value:
                if x.tag == 2 and x.typ == T_SBEG:
                    content = x.value
            if content is None:
                fails.append("排行行缺 stContent")
            else:
                rec_tags = {y.tag for y in content}
                print("   stContent tag=%s（0=uiBestScoreTime 1=vBestRecord）"
                      % sorted(rec_tags))
                if 1 not in rec_tags:
                    fails.append("stContent 没发 vBestRecord（排行榜分数会是 0）")
                else:
                    for y in content:
                        if y.tag == 1 and y.typ == T_VEC:
                            els = [z for z in y.value[1] if z.typ == T_SBEG]
                            print("   vBestRecord %d 条；元素 1 的 tag=%s"
                                  % (len(els), sorted({z.tag for z in els[0].value})
                                     if els else []))
                            if not els:
                                fails.append("vBestRecord 元素为空（raw 写坏）")
                            else:
                                et = {z.tag for z in els[0].value}
                                # GalleryOfWarFightRecord: 1=uiScore 7=uiKillBossNum
                                if 1 not in et:
                                    fails.append("vBestRecord 元素缺 uiScore")
        # mBossDetail（BossRushEveryIssue tag1, tc=None）
        br = bossrush()
        br["bossBest"] = {us.key(ids[0]): 7777}
        us.mark()
        init = sc_bossrush_init()
        fs, used = sdp.parse_struct(init)
        print("   22602 %dB 解析 %d/%d" % (len(init), used, len(init)))
        if used != len(init):
            fails.append("22602 解析不完整")
        top = fs[0].value if (len(fs) == 1 and fs[0].typ == T_SBEG) else fs
        unit = None
        for f in top:
            if f.tag == 0 and f.typ == T_VEC:
                els = [x for x in f.value[1] if x.typ == T_SBEG]
                unit = els[0] if els else None
        if unit is None:
            fails.append("22602 vBossRushUnit 为空")
        else:
            utags = {x.tag for x in unit.value}
            print("   vBossRushUnit[0] tag=%s（0=iIssueId 1=mBossDetail）" % sorted(utags))
            if 0 not in utags:
                fails.append("vBossRushUnit 缺 iIssueId（客户端 _CheckBossRushValid 恒 false）")
            if 1 not in utags:
                fails.append("vBossRushUnit 缺 mBossDetail（面板会静默不刷）")
            for x in unit.value:
                if x.tag == 1 and x.typ == T_MAP:
                    cnt, pairs = x.value
                    print("   mBossDetail map count=%d" % cnt)
                    if cnt <= 0:
                        fails.append("mBossDetail 是空 map")
            for x in unit.value:
                if x.tag == 0 and x.typ == T_POS:
                    if int(x.value) != int(bossrush_issue()):
                        fails.append("vBossRushUnit.iIssueId != 当前期号")

        print()
        print("⑤ BossRush 商店：货架非空 + 购买真扣货币 + 限购")
        cur_item = None
        for it in shop:
            if it["price"]:
                cur_item = int(it["price"][0][0])
                break
        if cur_item is None:
            fails.append("货架上没有带价格的商品")
        else:
            gamedata.add_item(cur_item, 10 ** 6)
            before = int(gamedata.item_count(cur_item))
            target = shop[0]
            r = bossrush_shop_buy(target["productId"], 1)
            after = int(gamedata.item_count(cur_item))
            print("   买 pid=%s ×1: ok=%s  %s -> %s（%+d）"
                  % (target["productId"], r.get("ok"), before, after, after - before))
            if not r.get("ok"):
                fails.append("商店购买失败: %s" % r.get("reason"))
            need = int(target["price"][0][1]) if target["price"] else 0
            if after != before - need:
                fails.append("购买没扣对货币（%+d，应为 -%d）" % (after - before, need))
            lim = bossrush_shop_limit(bossrush_issue())
            print("   22614 vShopLimit 发全架 %d 件，已购 %s"
                  % (len(lim),
                     {r["iProductId"]: (r["iBoughtNum"].get("value")
                                        if isinstance(r["iBoughtNum"], dict)
                                        else r["iBoughtNum"]) for r in lim
                      if (r["iBoughtNum"].get("value")
                          if isinstance(r["iBoughtNum"], dict) else r["iBoughtNum"])}))
            if not lim:
                fails.append("vShopLimit 为空（GetShopList 不非空）")
            if len(lim) != len(shop):
                fails.append("vShopLimit 没发全架（%d != %d）" % (len(lim), len(shop)))
            body = sc_bossrush_shop(bossrush_issue())
            fs, used = sdp.parse_struct(body)
            if used != len(body):
                fails.append("22614 解析不完整")
            # 超限购必须被拒
            if int(target["limitNum"] or 0) > 0:
                r2 = bossrush_shop_buy(target["productId"], int(target["limitNum"]) + 5)
                print("   超限购: ok=%s reason=%s" % (r2.get("ok"), r2.get("reason")))
                if r2.get("ok"):
                    fails.append("超限购没被拦")

        print()
        print("⑥ pushes() 连调两次：第二次必须 0 条")
        ctx = {"cs": b""}
        h_bossrush_draw(ctx)
        ctx["t9_bossrush"] = {"bossId": ids[0]}          # 模拟 handler 塞的账
        out1 = pushes(OP_B_DRAW_CS, ctx)
        out2 = pushes(OP_B_DRAW_CS, ctx)
        print("   第一次 %d 条 %s；第二次 %d 条"
              % (len(out1), [o[0] for o in out1], len(out2)))
        if not out1:
            fails.append("pushes 第一次没产出（20209 应发出）")
        if out2:
            fails.append("pushes 没清账（第二次 %d 条）" % len(out2))
        for _op, _body, _lab in out1:
            fs, used = sdp.parse_struct(_body)
            print("   %s %dB 解析 %d/%d" % (_lab, len(_body), used, len(_body)))
            if used != len(_body):
                fails.append("%s 解析不完整" % _lab)
        # 远征那一支也要清账（三个 ctx 键是三套账，任一漏 pop 都会累积重发）
        e2 = expedition_ensure_keys()
        k2 = int(list(e2["keys"])[0])
        cs_draw = (w_sbeg(0) + w_pos(0, k2) + w_send(0))
        ctx2 = {"cs": cs_draw}
        h_expedition_draw(ctx2)
        pe1 = pushes(OP_E_DRAW_CS, ctx2)
        pe2 = pushes(OP_E_DRAW_CS, ctx2)
        print("   远征第一次 %d 条 %s；第二次 %d 条"
              % (len(pe1), [o[0] for o in pe1], len(pe2)))
        if not pe1:
            fails.append("远征 pushes 第一次没产出（20246 应发出）")
        if pe2:
            fails.append("远征 pushes 没清账（第二次 %d 条）" % len(pe2))
        for _op, _body, _lab in pe1:
            fs, used = sdp.parse_struct(_body)
            if used != len(_body):
                fails.append("%s 解析不完整" % _lab)

        print()
        print("⑦ 远征：领奖扣耐久 + 耗尽删钥匙 + 20247 带两个计数")
        e = expedition()
        kid = list(e["keys"])[0]
        row0 = e["keys"][kid]
        hard_max = key_durability(row0["itemId"])
        ctr_max = int((key_container(row0["itemId"]) or {}).get("durability") or 0)
        print("   钥匙 %s itemId=%s 耐久上限 KeyLevelBase=%s / KeyContainer=%s（真值取前者）"
              % (kid, row0["itemId"], hard_max, ctr_max))
        if hard_max != ctr_max:
            print("   ★ 两张表的 m_Durability 不同 —— 客户端按 KeyLevelBase 算 iDurability，"
                  "所以服务端必须用 %d" % hard_max)
        uid = int(kid)
        # Section ⑥ intentionally consumed today's expedition attempt while
        # checking push idempotency.  Move the test clock to the next day so
        # the loop below can exercise key durability independently of the
        # official daily-attempt gate.
        e["dailyDay"] = us.day_index() - 1
        expedition_daily_reset(e)
        # 这一把钥匙可能已经被 ⑥ 用过 1 次（同一份存档），所以循环按「钥匙还在」判，
        # 用 耐久上限+2 做护栏，而不是硬跑 durability 次。
        drawn = 0
        while us.key(uid) in (e.get("keys") or {}) and drawn < hard_max + 2:
            res = expedition_draw(uid)
            if not res.get("ok"):
                fails.append("第 %d 次领奖被拒: %s" % (drawn + 1, res.get("reason")))
                break
            drawn += 1
            # The production rule is once per day; reset only the self-test's
            # synthetic clock between durability probes.
            if us.key(uid) in (e.get("keys") or {}):
                e["dailyDay"] = us.day_index() - 1
                expedition_daily_reset(e)
        print("   连续领 %d 次后钥匙表剩余 %d 把（耐久上限 %d）"
              % (drawn, len(e["keys"]), hard_max))
        if us.key(uid) in (e.get("keys") or {}):
            fails.append("耐久耗尽后钥匙没被删")
        if drawn > hard_max:
            fails.append("领了 %d 次 > 耐久上限 %d（耐久没生效）" % (drawn, hard_max))
        body = push_expedition_delete([uid])
        fs, used = sdp.parse_struct(body)
        top = fs[0].value if (len(fs) == 1 and fs[0].typ == T_SBEG) else fs
        tg = {f.tag for f in top}
        print("   20247 %dB 解析 %d/%d tag=%s（0=vUid 1=uiChallengeTimes 2=uiNextResetTime）"
              % (len(body), used, len(body), sorted(tg)))
        if used != len(body):
            fails.append("20247 解析不完整")
        if not {0, 1, 2} <= tg:
            fails.append("20247 缺计数（客户端会停在旧值）")

        print()
        print("⑧ 殿堂领奖：分数不够被拒、够了一次、重复领取被拒")
        g = gallery()
        act = gallery_activity() or {}
        rows2 = gallery_reward_rows(act.get("rewardGroup"))
        if rows2:
            target = rows2[0]
            g["bestScore"] = max(0, int(target["condition"]) - 1)
            g["drawnReward"] = []
            us.mark()
            b1 = sc_gallery_status(OP_G_DRAW_SC)
            r_no = _gallery_draw_once(ctx, target["id"])
            print("   分数不足(%d < %d) -> ok=%s" % (g["bestScore"], target["condition"],
                                                    r_no.get("ok")))
            if r_no.get("ok"):
                fails.append("分数不足却领到了")
            g["bestScore"] = int(target["condition"])
            us.mark()
            r_ok = _gallery_draw_once(ctx, target["id"])
            r_again = _gallery_draw_once(ctx, target["id"])
            print("   够分 -> ok=%s；再领 -> ok=%s reason=%s"
                  % (r_ok.get("ok"), r_again.get("ok"), r_again.get("reason")))
            if not r_ok.get("ok"):
                fails.append("够分却领不到")
            if r_again.get("ok"):
                fails.append("重复领取没被拦")
            if not b1:
                fails.append("31311 字节为空")

        print()
        print("⑧b on_stage_finish：真关卡 id 能被殿堂/BossRush 认领（配置真值，不是猜）")
        act2 = gallery_activity() or {}
        g_stage = int(act2.get("stageId") or 0)
        br_stage, br_boss = 0, 0
        for k, d in bossrush_base().items():
            if int(d.get("m_BossStage") or 0):
                br_stage, br_boss = int(d["m_BossStage"]), int(k)
                break
        print("   殿堂关=%s   BossRush 关=%s(→boss%d)" % (g_stage, br_stage, br_boss))
        if not g_stage:
            fails.append("GalleryActivityBase.m_StageId 为空")
        if not br_stage:
            fails.append("BossRushBase.m_BossStage 全为空")
        c2 = {}
        ok_g = on_stage_finish(g_stage, score=20000, ctx=c2)
        ok_b = on_stage_finish(br_stage, score=54321, ctx=c2)
        print("   on_stage_finish(%s) -> %s ；(%s) -> %s"
              % (g_stage, ok_g, br_stage, ok_b))
        if not ok_g:
            fails.append("殿堂关没被认领")
        if not ok_b:
            fails.append("BossRush 关没被认领")
        # `on_stage_finish` is the generic acknowledgement hook.  The actual
        # score/record commit belongs to GalleryWar/BossBook's dedicated
        # settlement handlers, so this hook must not mutate either bucket.
        print("   通用结算钩子仅确认归属；分数由专用结算处理器落库")
        if not on_stage_finish(g_stage, score=20000, ctx={}):
            fails.append("殿堂通用结算钩子未确认关卡")
        if not on_stage_finish(br_stage, score=54321, ctx={}):
            fails.append("BossRush 通用结算钩子未确认关卡")
        # 非本子系统的关卡不该被认领
        if on_stage_finish(1001003, score=3, ctx={}):
            fails.append("主线关 1001003 被误认领")
        else:
            print("   主线关 1001003 -> False（正确）")

        print()
        print("⑧c handler 的 CS 解析：按 proto_all 的 tag 组包，handler 要读得到")
        cs_rank = (w_sbeg(0) + w_pos(0, bossrush_issue())
                   + w_pos(1, ids[0]) + w_pos(2, 0) + w_send(0))
        body, label = h_bossrush_rank({"cs": cs_rank})
        fs, used = sdp.parse_struct(body)
        print("   22603 CS(iIssueId=%s,iBossId=%s) -> %s  %dB"
              % (bossrush_issue(), ids[0], label, len(body)))
        if used != len(body):
            fails.append("22604 解析不完整")
        cs_draw = (w_sbeg(0) + w_pos(0, gallery_reward_rows(
            (gallery_activity() or {}).get("rewardGroup"))[0]["id"]) + w_send(0))
        g2 = gallery()
        g2["bestScore"] = 999999
        g2["drawnReward"] = []
        us.mark()
        body, label = h_gallery_draw({"cs": cs_draw})
        print("   31310 CS(uiRewardId) -> %s" % label)
        if "(领第" not in label:
            fails.append("31310 读不到 uiRewardId: %s" % label)
        cs_del = (w_sbeg(0) + sdp.w_vec(0, [w_pos(0, 999)]) + w_send(0))
        body, label = h_expedition_decompose({"cs": cs_del, "t9_expedition": None})
        print("   30207 CS(vKeyUidList=[999]) -> %s" % label)
        if "0 把" not in label:
            fails.append("30207 没把不存在的钥匙当 0 把: %s" % label)

        print()
        print("⑨ 其余 SC 全部可解析（一次扫完）")
        # 先把默认英雄种上：22612 / 30206 这两条是**唯一会读英雄表**的，
        # 空档里它们必然是 4B/2B（空对象），那样「能解析」就等于什么都没验。
        try:
            gamedata.seed_heroes()
        except Exception as e:  # noqa: BLE001
            print("   seed_heroes 失败（跳过英雄相关断言）: %r" % (e,))
        _tid, team = gamedata.team()
        team_hid = int(team[0][0]) if team else 0
        hero_row = gamedata.hero(team_hid) if team_hid else {}
        print("   英雄 %d 个；队伍首位 uid=%s baseId=%s"
              % (len(gamedata.heroes()), team_hid, (hero_row or {}).get("iBaseId")))
        used = expedition_used_rank()
        print("   30206 使用率榜 %d 条（应是真 baseId，不是实例 uid）: %s"
              % (len(used), used))
        for u in used:
            if int(u["uiBaseId"]) >= 100000:
                fails.append("uiBaseId=%s 像实例 uid 而不是 baseId" % u["uiBaseId"])
        hero_sc = sc_bossrush_hero(team_hid) if team_hid else sc_bossrush_hero(0)
        fs_h, used_h = sdp.parse_struct(hero_sc)
        top_h = fs_h[0].value if (len(fs_h) == 1 and fs_h[0].typ == T_SBEG) else fs_h
        hero_base = 0
        for f in top_h:
            if f.tag == 0 and f.typ == T_SBEG:
                hero_base = _int(f.value, 0, 0)
        print("   22612 stHeroData.iHeroId=%s（应为 baseId） %dB"
              % (hero_base, len(hero_sc)))
        if team_hid and hero_base < 100000 and hero_base > 0:
            pass
        elif team_hid:
            fails.append("22612 的 iHeroId 没换成 baseId（= %s）" % hero_base)
        extra = [
            (OP_G_SAVEPENDING_SC, sc_gallery_status(OP_G_SAVEPENDING_SC)),
            (OP_G_RETRY_SC, sc_gallery_status(OP_G_RETRY_SC)),
            (OP_G_RESET_SC, sc_gallery_status(OP_G_RESET_SC)),
            (OP_G_UNIONRANK_SC, sc_gallery_rank(OP_G_UNIONRANK_SC)),
            (OP_B_RANK_SC, sc_bossrush_rank(ids[0])),
            (OP_B_FIRST_SC, sc_bossrush_first(bossrush_issue(), ids)),
            (OP_B_REPORT_SC, sc_bossrush_report(ids[0])),
            (OP_B_HERORANK_SC, hero_sc),
            (OP_B_SHOP_SC, sc_bossrush_shop(bossrush_issue())),
            (OP_B_BOOK_SC, sc_bossrush_book()),
            (OP_B_DRAW_SC, proto2.enc_wrap(OP_B_DRAW_SC, {})),
            (OP_B_BUY_SC, proto2.enc_wrap(OP_B_BUY_SC, {})),
            (OP_B_HARDDRAW_SC, proto2.enc_wrap(OP_B_HARDDRAW_SC, {})),
            (OP_E_DRAW_SC, sc_expedition_draw({"ok": True, "keyUid": 1,
                                              "rewards": [(58001, 2)]})),
            (OP_E_USEDRANK_SC, proto2.enc_wrap(OP_E_USEDRANK_SC,
                                              {"vUsedRank": used} if used else {})),
            (OP_E_DECOMPOSE_SC, proto2.enc_wrap(OP_E_DECOMPOSE_SC, {})),
            (OP_E_BATCH_SC, proto2.enc_wrap(OP_E_BATCH_SC, {"uiLogTime": us.now()})),
            (PUSH_B_FIGHTREPORT, push_bossrush_report(ids[0])),
            (PUSH_B_HARDOPEN, push_bossrush_hardopen()),
            (PUSH_E_KEYUPDATE, push_expedition_update()),
        ]
        for sc, body in extra:
            fs, used = sdp.parse_struct(body)
            ok = (used == len(body))
            got, _u = tags_of(body)
            want = expect_tags(sc)
            ok2 = got <= want
            print("   %-6s %4dB %s%s" % (sc, len(body),
                                         "OK" if ok else "!! 解析 %d/%d" % (used, len(body)),
                                         "" if ok2 else " !! 非法 tag %s" % sorted(got - want)))
            if not ok:
                fails.append("%s 解析不完整" % sc)
            if not ok2:
                fails.append("%s 非法 tag" % sc)

        print()
        print("⑩ 落盘 -> 读回：三个桶的形状不丢")
        us.save()
        d1 = {k: sorted(us.dungeon()[k]) for k in ("gallery", "bossRush", "expedition")}
        gamedata._D = None
        d2 = {k: sorted(us.dungeon()[k]) for k in ("gallery", "bossRush", "expedition")}
        print("   读回一致: %s" % (d1 == d2))
        if d1 != d2:
            fails.append("落盘读回桶结构变了")
        print("   gallery 键 %s" % d2["gallery"])
        print("   bossRush 键 %s" % d2["bossRush"])
        print("   expedition 键 %s" % d2["expedition"])

        print()
        print("⑪ 真档未被触碰")
        print("   真档路径 %s" % real)
        print("   本轮全部操作都在 %s" % tmp)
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


def _gallery_draw_once(ctx, reward_id):
    """自检用：直接跑 31310 的业务（不经过 HANDLERS 字典）。

    「这次调用成不成功」看 handler 自己写进 ctx 的账（`t9_gallery.draw.ok`），
    **不看中文标签**（改文案不该把自检弄坏），也**不看 31311 的 vDrawnRewardId**
    （它记录的是「累计已领」，第二次调用当然还含这一档 —— 曾用它判过，误报）。
    """
    import sdp as _sdp
    cs = _sdp.w_sbeg(0) + _sdp.w_pos(0, int(reward_id)) + _sdp.w_send(0)
    c = dict(ctx)
    c["cs"] = cs
    body, label = h_gallery_draw(c)
    conv = (c.get("t9_gallery") or {}).get("draw") or {}
    ok = bool(conv.get("ok"))
    ctx.clear()            # 让调用方的 ctx 干净（避免串到下一次断言）
    ctx.update({k: v for k, v in c.items() if k != "cs"})
    return {"ok": ok, "label": label, "reason": label, "converted": conv}


if __name__ == "__main__":
    sys.exit(_selftest())
