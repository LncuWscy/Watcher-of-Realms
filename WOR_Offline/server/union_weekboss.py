# -*- coding: utf-8 -*-
"""阶段500 · **周 Boss（UnionWeekBoss）+ 双子 Boss（TwoHeadsBoss）** 协议层 + 引擎。

=================================================================
【客户原话】「那个工会里面的龙还有，工会boss」
【客户端真值】「工会boss」= 挑战要塞 → 周常 Boss（`NewBossBase` 3 档，spine 走
  `UnionWeekBoss*`，入口 `Form_CampsiteChallenge.OnUnionWeekBossClicked`）+
  双头 Boss（`TwoHeadsBase` 1 行）。两者**都挂在 21402 `Cmd_Union_GetInit_SC`** 上：
    tag9  `mWeekBossInfo`      ← 周 Boss 血量表（TB）
    tag13 `mTwoHeadsBossData`  ← 双子 Boss 血量表（TB）
  也就是说：21402 一天不发这两个字段，两个面板就一天是空的（本轮之前就是）。

=================================================================
【本模块负责的 op（CS -> SC 全部 +1，阶段336 实测 46/46 命中）】
    周 Boss   21467/21468 WeekBossConfirm      上阵打一次（带 vHeroFight）
              21469/21470 WeekBossRefresh      请求刷血（空 SC，数据靠 20220 推）
              21471/21472 WeekBossGetReward    领血量档奖 + 击杀奖
              21473/21474 GetWeekBossWorldRank 世界伤害榜
              21475/21476 GetWeekBossKillReward 按档位单独领击杀奖
              21477/21478 GetWeekActiveRank    公会周活跃榜
              21479/21480 GetWeekActiveReward  领公会周活跃奖
    双子 Boss 21485/21486 TwoHeadsConfirm       上阵打一次
              21487/21488 TwoHeadsRefresh       请求刷血（空 SC）
              21489/21490 TwoHeadsGetReward     领奖（固定 + 额外）
              21491/21492 GetTwoHeadsWorldRank  世界伤害榜
    推送      20220 WeekBossRefresh / 20221 MemberWeekBossData /
              20222 WeekBossSelfUpdate / 20224 WeekBossRemainReward / 20235 WeekActiveReward
              20366 TwoHeadsRefresh / 20367 MemberTwoHeadsData /
              20368 TwoHeadsRemainReward / 20369 TwoHeadsDeferredUpdate

=================================================================
【反汇编证据一：`mWeekBossInfo` 的形状 —— 数组 + 以 bossId 为键，两种读法并存】

  `GameData/UnionWeekBossData#10 SetBossInfoGroup`（lines 226..247，本模块实测 dump）：
      0005 LOADK   A=3 K1=1                     -- i = 1
      0006 GETTABLE m_mWeekBossInfo
      0007 LEN     A=4 B=4                     -- #m_mWeekBossInfo
      0009 FORPREP  A=3 ...                     -- for i = 1, #m_mWeekBossInfo do
      0011~0029   tonumber(元素.iCurBossHp) 写回元素.iCurBossHp
      0032~0040   元素.iRefreshTime > 0 则记下最大值 → m_iRefreshBossTime
  ⇒ **按数组遍历**（`#` 取长度）。所以字段必须发成 **Vector**，不能发成 Map：
     发 Map 的话 `#t` 在 Lua 里是 0 → 循环一次都不跑 → 血量永远不写进客户端。

  `GameData/UnionWeekBossData#62 Push_Union_WeekBossRefresh`（lines 1002..1038）：
      0017~0029  m_mWeekBossInfo[v.iProgress] = { iRefreshTime=0,
                                                   iCurBossHp=tonumber(v.iCurHp),
                                                   iPrevBossHp=tonumber(v.iPrevHp) }
  ⇒ 推送里是**以 iProgress 为键**写的。而 `#33 GetBossCurPercent` 里
     `m_mWeekBossInfo[bossId].iCurBossHp` 也是按 bossId 取。
  ⇒ 两个读法要同时成立，唯一形态是「整数键从 1 连续排到 N」，这样 Lua 的 `#` 才等于 N。

  【字段类型以哪份为准】
    `_docs/proto_all.json` 里 tag9/tag13 标的是 `TB`（元素类型未导出）；
    而编码层真正在读的 `_docs/proto2.json` 里它们是
    **`map:8,UnionBossData`** —— 这才是权威类型（map 键是 int8，值是结构）。
    本模块按 proto2.json 写（给 dict ⇒ 走 Map 分支），并**保证键 1..N 连续**：
      · 只发当前档一条（bossId=3）时，Lua 里 `#t == 0` ⇒ `#10` 的 for 一次不跑
        ⇒ 血量永远写不进客户端 ⇒ 血条空白；
      · 所以 1..当前档 全部发出来，低档补 `iRefreshTime=0` 的占位
        （`#10` 只在 `iRefreshTime > 0` 时参与「下一次刷新时间」的取值，占位不会顶歪它）。

【反汇编证据二：一条英雄一周只能用一次 —— 但客户端是按「关卡」分组的】

  `GameData/UnionWeekBossData#111/0`（`Cmd_Union_WeekBossConfirm_CS` 的 rsp 回调，
  lines 1615..1625）：
      0006 SELF  self:SetWeekBossUsedHeroes(msg.mvWeekBossUsedHeroBaseId,
                                            msg.vWeekBoss3StageIds)
  ⇒ 21468 的 tag0 直接进 `SetWeekBossUsedHeroes`。

  `GameData/UnionWeekBossData#11`（= `SetWeekBossUsedHeroes`，lines 249..272）：
      0014~0022  for k, v in pairs(第 2 参) do
                     cfg = mtStageData:GetStageCfg(k)            -- ★ 键是 stageId
      0025~0040     chapter = CData_Chapter.GetValue_ByChapterId(cfg.m_ChapterId)
                    if chapter.m_ChapterTypeId == CHAPTERTYPE.UnionWeekBossPhysical/Magic then
      0041~0043         idx = self:GetStageIndexByStageId(k)
      0044~0050         if not m_mUsedHeroBaseIds[idx] then m_mUsedHeroBaseIds[idx] = {} end
      0051~0057         for k2, _ in pairs(v) do
                            m_mUsedHeroBaseIds[idx][k2] = 1      -- ★ 内层键是 heroBaseId
  ⇒ **`mvWeekBossUsedHeroBaseId` 的真实形状是 `Map<stageId, Map<heroBaseId, 1>>`**。
    不是「扁平 baseId 列表」。这一点沿用任务描述会有偏差，所以本模块两种都存：
        · `usedHeroBaseId`       扁平 list  → 判重口径（**一周一次，跨关也算**）
        · `usedHeroBaseIdByStage` {stageId: [baseId]} → 发 21468/20222 tag0 的权威形状
    ★ 严格度差异（诚实标注）：客户端只按「本关」判重（`m_mUsedHeroBaseIds[idx]`），
      服务端按扁平 list 全局判重 —— 更严，且不违反客户端任何读法。

  `GameData/UnionWeekBossData#21`（lines 402..416）/ `#22`（lines 420..426）：
      #21: GetStageIndexByStageId(stageId) 后 `return m_mUsedHeroBaseIds[idx][baseId]`
      #22: `return m_mUsedHeroBaseIds[idx] ~= nil`
  ⇒ 再次确认两层 map 的形状。

【反汇编证据三：`vWeekBoss3StageIds` 是纯数组】

  `GameData/UnionWeekBossData#12`（lines 276..290）：
      0008~0017  for i, v in ipairs(m_SavedStageIdsBoss3) do if v == stageId then ... end
  ⇒ `ipairs` ⇒ **Vector<int>**（tag1 在 proto 里就是 `vec:8`，一致）。

【反汇编证据四：血量方向 —— 与公会龙同向】

  `GameData/UnionWeekBossData#33 GetBossCurPercent`（lines 539..564）：
      0024~0029  step = tonumber(cfg.m_UnKillHp)
      0030~0035  dmg  = tonumber(cfg.m_Hp) - 元素.iCurBossHp + (extra or 0)
      0037~0043  if step == 0 then return 0; if dmg == 0 then return 0
      0045~0057  return (step - dmg) / step * 100
  `#34`（lines 567..588）同构。
  ⇒ `iCurBossHp = m_Hp - 累计伤害`（**剩余血量**，不是已造成伤害）；
    **血条分母是 `m_UnKillHp`**，不是 m_Hp。
  ⇒ 直接复用 `union_boss.i_cur_boss_hp(cfg, damage)`（任务硬约束也这么要求）。

【反汇编证据五：双子 Boss 的「档位」比的是龙晶数，不是伤害】

  `GameData/UnionTwoHeadsBossData#29 GetBloodNum`（lines 501..503）：
      return math.floor(tonumber(damage) / self:GetEnergyRatio())
  `#28 GetEnergyRatio`（lines 495..497）：
      return CData_UnionConfig.GetNumber('uiTwoHeadsBossEnergyRatio') or 10000
  `#31 GetRewardCount`（lines 518..533）：
      0003~0007  blood = self:GetBloodNum(bossId)            -- 龙晶数
      0008~0012  for _, v in pairs(CData_TwoHeadsReward.GetValue_ByID(bossId)) do
      0020~0025      q = tonumber(v.m_IntegralQuest); n = tonumber(v.m_Number)
      0031~0038      if q <= blood then count = math.max(count, n) end
  ⇒ **档位判据 = floor(伤害 / 10000) >= m_IntegralQuest**（`dragon_crystal_divisor()`）。
  ⇒ 注意 `GetBloodNum(bossId)` 里第一个实参被忽略了，实际吃的是成员伤害
    （#31 的 R2 是调用方传进来的伤害），所以判据里的「伤害」= 自己累计伤害。

=================================================================
【服务端数据模型（存档见 union_state.union()["weekBoss"] / ["twoHeads"]）】

  weekBoss:
    progress       当前打第几个 NewBossBase（1..3，≤ 配置最大 id）
    damage         当前 boss 的累计伤害       ← iCurBossHp = m_Hp - damage
    hp / prevHp    冗余缓存（下发用；权威仍是 damage）
    refreshTime    下一次刷新的 unix 秒（客户端 `> 0` 才认为本档已解锁）
    day            UTC 天序号（跨天刷新判据）
    usedHeroBaseId        扁平 list，一周一次判重（**跨关也算**）
    usedHeroBaseIdByStage {stageId: [baseId]}，21468/20222 tag0 的权威形状
    fought3StageIds       BOSS3 已打过的关卡 id（NewBossBase.m_StageID 的成员）
    selfDamage     {uid: 本轮伤害}
    selfReward     {bossId: [已领血量档 index]}
    selfKillReward {bossId: [已领击杀档 index]}
    members        {uid: {...}}   ← 20221 用
    killed         [已击杀 bossId]

  twoHeads:
    bossId / damage / hp / prevHp / refreshTime / day
    deferredBossIds  延迟开放的 bossId（20369 用）
    selfDamage / selfReward / members

=================================================================
【开关】
    WOR_WEEKBOSS_RI=minimal （默认）只发 A 级证据字段
    WOR_WEEKBOSS_RI=full    额外发推断字段（风险高）
    WOR_WEEKBOSS_RI=0       21402 里完全不发 tag9/tag13（回到阶段499 行为，出问题退这档）
    WOR_WEEKBOSS_STRICT_UNLOCK=1  按 `NewBossBase.m_isLock` + UnionConfig 严格校验解锁
    WOR_WEEKBOSS_FIGHTS=N   一档几刀砍穿（默认 5，同 union_boss 的口径）

自检：python union_weekboss.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import builders
import gamedata
import proto2
import union_boss
import union_cfg
import union_state as us
from sdp import T_MAP, T_NEG, T_POS, T_SBEG, T_VEC, parse_struct, w_header, w_pos, w_varint

sys.stdout.reconfigure(encoding="utf-8")

# ---------------------------------------------------------------- op 表
OP_CONFIRM_CS, OP_CONFIRM_SC = 21467, 21468
OP_REFRESH_CS, OP_REFRESH_SC = 21469, 21470
OP_GETREWARD_CS, OP_GETREWARD_SC = 21471, 21472
OP_WORLDRANK_CS, OP_WORLDRANK_SC = 21473, 21474
OP_KILLREWARD_CS, OP_KILLREWARD_SC = 21475, 21476
OP_ACTIVERANK_CS, OP_ACTIVERANK_SC = 21477, 21478
OP_ACTIVEREWARD_CS, OP_ACTIVEREWARD_SC = 21479, 21480

OP_TH_CONFIRM_CS, OP_TH_CONFIRM_SC = 21485, 21486
OP_TH_REFRESH_CS, OP_TH_REFRESH_SC = 21487, 21488
OP_TH_GETREWARD_CS, OP_TH_GETREWARD_SC = 21489, 21490
OP_TH_WORLDRANK_CS, OP_TH_WORLDRANK_SC = 21491, 21492

PUSH_WEEK_REFRESH = 20220        # Cmd_Push_Union_WeekBossRefresh
PUSH_WEEK_MEMBER = 20221         # Cmd_Push_Union_MemberWeekBossData
PUSH_WEEK_SELF = 20222           # Cmd_Push_Union_WeekBossSelfUpdate
PUSH_WEEK_REMAIN = 20224         # Cmd_Push_Union_WeekBossRemainReward
PUSH_WEEK_ACTIVE = 20235         # Cmd_Push_Union_WeekActiveReward
PUSH_TH_REFRESH = 20366          # Cmd_Push_Union_TwoHeadsRefresh
PUSH_TH_MEMBER = 20367           # Cmd_Push_Union_MemberTwoHeadsData
PUSH_TH_REMAIN = 20368           # Cmd_Push_Union_TwoHeadsRemainReward
PUSH_TH_DEFERRED = 20369         # Cmd_Push_Union_TwoHeadsDeferredUpdate

# 周 Boss 一档刷新间隔（小时）。客户端只读 `iRefreshTime > 0`（#10 lines 0032..0040），
# 所以给「24 小时后」这种确定的正数即可；具体小时数没有 A 级证据。
REFRESH_HOURS = int(os.environ.get("WOR_WEEKBOSS_REFRESH_HOURS", "24") or 24)

# 公会币 itemId（`Item` 表实测：28 = 公会币）。周活跃奖按 UnionWelfareBase 折算成这个。
GUILD_COIN_ITEM = int(os.environ.get("WOR_GUILD_COIN_ITEM", "28") or 28)


def mode():
    return os.environ.get("WOR_WEEKBOSS_RI", "minimal").strip().lower()


def strict_unlock():
    return os.environ.get("WOR_WEEKBOSS_STRICT_UNLOCK", "0").strip() == "1"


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
    for f in fields or []:
        if f.tag == tag:
            if f.typ == T_POS:
                return int(f.value)
            if f.typ == T_NEG:
                return -int(f.value)
            try:
                return int(f.value)
            except (TypeError, ValueError):
                return default
    return default


def _structs(fields, tag):
    """取一个 `vec:某结构` 字段 -> list[dict]（键是字段名）。

    vHeroFight 的元素是 `CmdHeroFight`，客户端按字段名读（`iBaseId` / `iPower`）。
    这里把 SBeg 里的 Field 列表转成 {名字: 值}，名字查 proto2 的字段表。
    """
    for f in fields or []:
        if f.tag != tag or f.typ != T_VEC:
            continue
        _cnt, items = f.value
        spec = proto2.struct_fields("CmdHeroFight") or []
        name_of = {int(x["tag"]): x["name"] for x in spec}
        out = []
        for it in items:
            if it.typ != T_SBEG:
                continue
            row = {}
            for sub in it.value:
                nm = name_of.get(int(sub.tag))
                if nm:
                    row[nm] = sub.value
            out.append(row)
        return out
    return []


# ---------------------------------------------------------------- TB 字段的正确写法
def _map_of_maps(tag, outer):
    """`Map<int, Map<int, int>>` 的权威字节（21468/20222 tag0 `mvWeekBossUsedHeroBaseId`）。

    形状不是猜的，是 `SetWeekBossUsedHeroes` 反汇编出来的（模块头【证据二】）：
        for stageId, heroSet in pairs(第 2 参) do
            idx = GetStageIndexByStageId(stageId)
            for baseId, _ in pairs(heroSet) do m_mUsedHeroBaseIds[idx][baseId] = 1 end
        end
    外层键 = stageId、内层键 = heroBaseId ⇒ 两层都得是 Map，不能用 Vector
    （Vector 的话 `pairs` 出来的是 1..N 下标，全被当成 heroBaseId = 1,2,3…）。
    """
    if not outer:
        return None
    body = bytearray(w_header(tag, T_MAP)) + w_varint(len(outer))
    for sid, ids in outer.items():
        body += w_pos(0, int(sid))
        ids = [int(x) for x in (ids or [])]
        body += w_header(0, T_MAP) + w_varint(len(ids))
        for b in ids:
            body += w_pos(0, b) + w_pos(0, 1)
    return {"__raw": bytes(body)}


# ---------------------------------------------------------------- 引擎：周 Boss
def _wb_cfg(boss_id=None):
    nb = union_cfg.new_boss_base()
    if not nb:
        return {}
    bid = int(boss_id if boss_id is not None else (us.union()["weekBoss"].get("progress") or 1))
    return nb.get(bid) or nb.get(min(nb)) or {}


def cur_week_boss_id():
    return int(us.union()["weekBoss"].get("progress") or 1)


def init_week_boss(force=False):
    """把周 Boss 状态对齐配置真值。幂等（理由同 union_boss.init_boss）。"""
    w = us.union()["weekBoss"]
    cfg = _wb_cfg(w.get("progress"))
    if cfg and (force or "hp" not in w or not w.get("hp")):
        w["damage"] = int(w.get("damage") or 0)
        w["hp"] = union_boss.i_cur_boss_hp(cfg, w["damage"])
        w.setdefault("prevHp", w["hp"])
        us.mark()
    if force or not w.get("refreshTime"):
        w["refreshTime"] = us.now() + REFRESH_HOURS * 3600
        us.mark()
    # 子表兜底（老档没有这两个键时补出来；不加进 union_state 的 _blank_week_boss，
    # 因为那个文件不在本任务作用域内 —— 键名在这里集中定义，模块头已写明）
    w.setdefault("usedHeroBaseIdByStage", {})
    w.setdefault("selfKillReward", {})
    return w


def maybe_week_refresh():
    """跨天刷新：**清空本轮伤害**（血条回满），但**不清 usedHeroBaseId**。

    ★ 为什么不清英雄占用：`usedHeroBaseId` 的语义是「**一周**一次」
      （任务规则① + 客户端 `m_mUsedHeroBaseIds` 只在一周重置时清），
      跨天清掉等于「每天都能用同一批英雄」，直接把玩法玩坏。
      `killed` 也不清 —— 它是「本周已击杀」的记录，领奖要靠它。
    """
    w = init_week_boss()
    d = us.day_index()
    if int(w.get("day") or 0) == d:
        return False
    w["day"] = d
    cfg = _wb_cfg(w.get("progress"))
    w["prevHp"] = int(w.get("hp") or 0)
    w["damage"] = 0
    w["hp"] = union_boss.i_cur_boss_hp(cfg, 0)
    w["refreshTime"] = us.now() + REFRESH_HOURS * 3600
    # 个人伤害清零；上一轮留在 members 里当 prevDamage（客户端「上次伤害」用）
    for k, v in (w.get("members") or {}).items():
        v["prevDamage"] = v.get("damage") or 0
        v["damage"] = 0
    us.mark()
    print("[union_weekboss] 周 Boss 跨天刷新：progress=%s iCurBossHp=%s"
          % (w.get("progress"), w.get("hp")))
    return True


def week_boss_unlocked(boss_id):
    """该档周 Boss 是否已解锁。

    配置真值：`NewBossBase.m_isLock=1` 的档要满足公会龙进度
    （`UnionConfig.iNewUnionBossUnlockBossID = 7`，见 union_cfg 模块头）；
    `m_isLock=0`（3 号档）直接开。

    ★ 默认**宽松**（不拦），理由写在这里、不是藏着：
      公会龙 7 档的 `m_UnKillHp` 是 30 亿量级，本地服单人玩很可能打不到，
      一旦硬拦，「客户想看工会 boss」这条需求就永远看不到东西。
      `WOR_WEEKBOSS_STRICT_UNLOCK=1` 才按配置严格校验（做真进度时用这一档）。
    """
    cfg = union_cfg.new_boss_base().get(int(boss_id)) or {}
    if not int(cfg.get("m_isLock") or 0):
        return True
    if not strict_unlock():
        return True
    need = int(union_cfg.union_config("iNewUnionBossUnlockBossID", 7) or 7)
    b = us.union()["boss"]
    done = int(b.get("progress") or 1)
    if done >= need or int(boss_id) in [int(x) for x in (b.get("killed") or [])]:
        return True
    return int(boss_id) - 1 in [int(x) for x in (w_killed())]


def w_killed():
    return us.union()["weekBoss"].setdefault("killed", [])


def hero_base_ids(fights):
    """从 CS `vHeroFight` 取英雄 baseId 列表。

    `CmdHeroFight` 真值：`iHeroId(tag1)` 是英雄实例 uid，`iBaseId(tag2)` 是配置 baseId。
    客户端上阵时两个都填，但客户端 `m_mUsedHeroBaseIds` 的内层键经反汇编确认是
    **heroBaseId**（模块头【证据二】），所以这里取 `iBaseId`；
    万一某个包只填了 `iHeroId`，用 gamedata.hero() 反查一次补上。
    """
    out = []
    for f in fights or []:
        bid = int(f.get("iBaseId") or 0)
        if not bid:
            hid = int(f.get("iHeroId") or 0)
            if hid:
                bid = int((gamedata.hero(hid) or {}).get("iBaseId") or 0)
        if bid and bid not in out:
            out.append(bid)
    return out


def week_boss_fight(stage_id, fights=None):
    """周 Boss 打一次（21467 的核心）。

    返回值给 handler 用：
        {"ok", "reason", "damage", "bossId", "stageId", "hp", "prevHp",
         "killed", "advanced", "newHeroes":[...], "reward":[(id,num)]}
    """
    maybe_week_refresh()
    w = init_week_boss()
    bid = cur_week_boss_id()
    cfg = union_cfg.new_boss_base().get(bid)
    if not cfg:
        return {"ok": False, "reason": "周 Boss %d 不在 NewBossBase 配置里" % bid}
    if not week_boss_unlocked(bid):
        # ★ [阶段501] 进本不收费：`WOR_FREE_UNLOCK`（默认开）时跳过「公会龙进度 7」这条前置。
        #   `week_boss_unlocked` 默认是宽松的（见它的注释），但只要有人设了
        #   `WOR_WEEKBOSS_STRICT_UNLOCK=1` 就会立刻变硬 —— 那正好是「免费开放」的回退漏洞。
        #   所以这里显式接 free_entry，不依赖那个默认值。
        _free_unlock = False
        try:
            import free_entry
            _free_unlock = free_entry.free_unlock_reason(
                "周Boss解锁", "boss%d（需公会龙进度 %s）"
                % (bid, union_cfg.union_config("iNewUnionBossUnlockBossID", 7)))
        except Exception:  # noqa: BLE001
            _free_unlock = False
        if not _free_unlock:
            return {"ok": False, "reason": "周 Boss %d 未解锁（需公会龙进度 %s）"
                                          % (bid, union_cfg.union_config("iNewUnionBossUnlockBossID", 7))}

    # —— 关卡校验：NewBossBase.m_StageID 是 int[]（两关），m_TryStageID 是练习关
    stages = [int(x) for x in (cfg.get("m_StageID") or [])]
    try_stage = int(cfg.get("m_TryStageID") or 0)
    stage_id = int(stage_id or (stages[0] if stages else 0))
    practice = bool(try_stage and stage_id == try_stage)
    if not practice and stages and stage_id not in stages:
        return {"ok": False, "reason": "关卡 %d 不属于周 Boss %d（合法 %s / 练习 %s）"
                                      % (stage_id, bid, stages, try_stage)}

    # —— 英雄一周一次（客户端按关分组，服务端按扁平 list 从严；模块头【证据二】）
    #
    #   ★ [阶段501] 进本不收费：`WOR_FREE_LIMIT`（默认开）时不再拦「本周已用过」。
    #     这条门槛是「次数」性质（每个英雄一周只能上一次），不是门票 ——
    #     但它的表现和门票一样：**没英雄可派 = 进不去**。
    #     免费模式下允许同一英雄反复上阵（本地单人服本来也没有第二个玩家）。
    #     开关：`WOR_FREE_LIMIT=0` 恢复「一周一次」。
    base_ids = hero_base_ids(fights)
    used = [int(x) for x in (w.get("usedHeroBaseId") or [])]
    dup = [b for b in base_ids if b in used]
    _free_limit = False
    try:
        import free_entry
        if dup:
            _free_limit = free_entry.free_limit_reason(
                "周Boss英雄复用", len(used), len(base_ids))
    except Exception:  # noqa: BLE001
        _free_limit = False
    if dup and not _free_limit:
        return {"ok": False, "reason": "英雄 baseId %s 本周已用过（一周一次）" % dup,
                "dupHero": dup}

    # —— 扣票（NewBossBase.m_Cost；练习关不扣）
    #
    #   ★ [阶段501] 进本不收费：`WOR_FREE_TICKET`（默认开）时既不查余量也不扣。
    #     配置真值：周 Boss 1/2 档 `m_Cost = [[49,1]]`（机械城钥匙），3 档 `[[75,1]]`。
    #     只跳扣款不跳检查 = 没票仍然进不去，所以两件事一起跳过。
    spent = None
    cost = cfg.get("m_Cost")
    _free_ticket = False
    try:
        import free_entry
        if not practice and cost and int(cost.get("iNum") or 0) > 0:
            _free_ticket = free_entry.free_ticket_reason(
                "周Boss%d" % bid, cost.get("iItemId"), cost.get("iNum"))
    except Exception:  # noqa: BLE001
        _free_ticket = False
    if not practice and cost and int(cost.get("iNum") or 0) > 0 and not _free_ticket:
        iid, num = int(cost["iItemId"]), int(cost["iNum"])
        have = int(gamedata.item_count(iid))
        if have < num:
            return {"ok": False, "reason": "周 Boss 票不足（item %d 需 %d，有 %d）"
                                          % (iid, num, have), "needItem": iid, "needNum": num}
        gamedata.spend_item(iid, num)
        spent = (iid, num)

    # —— 伤害模型（口径与 union_boss.fight 完全一致：一档 N 刀砍穿，由剩余伤害封顶）
    #
    #   为什么不照抄「按战力累积」：服务端没有战斗裁决，客户端 `stBossData` 里的
    #   `iBossHp` 是**客户端自己算的**，服务端不能信（同一份包重放就能刷伤害）。
    #   所以服务端按「配置门槛 / 刀数」定，再用客户端上报的战力抬下限。
    power = 0
    for f in fights or []:
        try:
            power += int(f.get("iPower") or 0)
        except (TypeError, ValueError):
            pass
    if not power:
        try:
            _tid, team = gamedata.team()
            power = sum(int((gamedata.hero(t[0]) or {}).get("iPower") or 0) for t in team)
        except Exception:  # noqa: BLE001
            power = 0
    mult = int(os.environ.get("WOR_WEEKBOSS_DMG_MULT", "200") or 200)
    fights_n = max(1, int(os.environ.get("WOR_WEEKBOSS_FIGHTS", "5") or 5))
    step = max(1, int(cfg.get("m_UnKillHp") or 0))
    deal = int(w.get("damage") or 0)
    remain = max(0, step - deal)
    if remain <= 0:
        return {"ok": False, "reason": "本档 %d 已打穿（待 21469 刷新下一档）" % bid}
    rhythm = max(1, step // fights_n)
    dmg = max(power * mult, rhythm)
    dmg = min(dmg, remain)          # 恰好推到门槛，绝不越档
    if dmg <= 0:
        dmg = min(1, remain)

    if practice:
        # 练习关只模拟本次伤害给战斗结果页使用。  It must not mutate
        # weekly HP, member damage, used heroes, progress, or rewards.
        return {"ok": True, "damage": dmg, "bossId": bid, "stageId": stage_id,
                "practice": True, "hp": union_boss.i_cur_boss_hp(cfg, deal),
                "prevHp": union_boss.i_cur_boss_hp(cfg, deal), "killed": False,
                "advanced": False, "stepDamage": step,
                "progressDamage": deal, "newHeroes": [], "power": power,
                "spent": None}

    w["prevHp"] = union_boss.i_cur_boss_hp(cfg, deal)
    w["damage"] = deal + dmg
    w["hp"] = union_boss.i_cur_boss_hp(cfg, w["damage"])
    uid = us.my_uid()
    k = us.key(uid)
    w.setdefault("selfDamage", {})[k] = int((w.get("selfDamage") or {}).get(k) or 0) + dmg
    row = (w.setdefault("members", {})).setdefault(k, {})
    row["damage"] = int(row.get("damage") or 0) + dmg
    row["lastDamage"] = dmg
    row["lastFightTime"] = us.now()
    row["fightNum"] = int(row.get("fightNum") or 0) + 1

    # —— 记「这周用过的英雄」与「打过的关」（练习关不入账：它是给玩家试队伍的）
    new_heroes = []
    if not practice and base_ids:
        for b in base_ids:
            if b not in used:
                used.append(b)
                new_heroes.append(b)
        w["usedHeroBaseId"] = used
        by_stage = w.setdefault("usedHeroBaseIdByStage", {})
        cur = [int(x) for x in (by_stage.get(us.key(stage_id)) or [])]
        for b in new_heroes:
            if b not in cur:
                cur.append(b)
        by_stage[us.key(stage_id)] = cur
    if not practice and stage_id:
        fought = [int(x) for x in (w.get("fought3StageIds") or [])]
        if stage_id not in fought:
            fought.append(stage_id)
            w["fought3StageIds"] = fought
    us.mark()

    # —— 击破 / 推进（判据 damage >= m_UnKillHp，与客户端 #33 的分母同一个数）
    killed = int(w.get("damage") or 0) >= step
    advanced = False
    if killed:
        if bid not in [int(x) for x in w_killed()]:
            w_killed().append(bid)
        nb = union_cfg.new_boss_base()
        nxt = bid + 1
        if nxt in nb:
            w["progress"] = nxt
            w["prevHp"] = 0
            w["damage"] = 0
            w["hp"] = union_boss.i_cur_boss_hp(nb[nxt], 0)
            w["refreshTime"] = us.now() + REFRESH_HOURS * 3600
            advanced = True
        us.mark()

    import best_records
    best_records.save(stage_id, 1, fights or [], extra=dmg, boss=bid, damage=dmg)
    return {"ok": True, "damage": dmg, "bossId": bid, "stageId": stage_id,
            "practice": practice, "hp": int(w.get("hp") or 0),
            "prevHp": int(w.get("prevHp") or 0), "killed": killed,
            "advanced": advanced, "stepDamage": step, "progressDamage": int(w.get("damage") or 0),
            "newHeroes": new_heroes, "power": power, "spent": spent}


def week_reward_tiers(boss_id, damage, taken=None):
    """按累计伤害算「可领 / 已领 / 未达」（`NewBossAward.m_HpRange` 阈值，已升序）。

    与 `union_boss.reward_tiers` 同构 —— 两张表列名一致（`m_Index` / `m_HpRange` /
    `m_Item` / `m_AddItemshow`），差别只在表名，所以不重写算法、只换配置源。
    """
    taken = set(int(x) for x in (taken or []))
    out = []
    for a in union_cfg.new_boss_award(boss_id):
        idx = int(a["m_Index"])
        need = int(a["m_HpRange"])
        out.append({"index": idx, "need": need, "got": idx in taken,
                    "can": (int(damage) >= need) and idx not in taken,
                    "items": a["m_Item"], "addItems": a.get("m_AddItemshow") or []})
    return out


def week_take_reward(boss_id=None, get_pos=0):
    """领周 Boss 奖励（21471）。

    `Cmd_Union_WeekBossGetReward_SC` 有两个奖励字段：
        tag1 `vRewardItem`  ← **血量档**奖励（`NewBossAward.m_Item`）
        tag2 `vKillReward`  ← **击杀档**奖励（`NewBossAward.m_AddItemshow`）
    ★ 这个配对是**推断**（诚实标注）：配置里没有独立的「击杀奖励」表，
      而 `m_AddItemshow` 是唯一一个与 `m_Item` 并列、语义为「额外」的列，
      且 21475 单独有一个「按 index 领击杀奖」的 op —— 说明击杀奖确实**按档位**组织。
      如果实机发现客户端把两栏画反，改 `kill_items()` 一行即可。
    """
    maybe_week_refresh()
    w = init_week_boss()
    bid = int(boss_id or cur_week_boss_id())
    dmg = int((w.get("selfDamage") or {}).get(us.key(us.my_uid())) or 0)
    taken = list((w.get("selfReward") or {}).get(str(bid)) or [])
    tiers = week_reward_tiers(bid, dmg, taken)

    got, got_add, newly = [], [], []
    for t in tiers:
        if get_pos and int(t["index"]) != int(get_pos):
            continue
        if not t["can"]:
            continue
        newly.append(int(t["index"]))
        got.extend(t["items"])
        got_add.extend(t["addItems"])
    if not newly:
        return {"ok": False, "reason": "没有可领档位（自伤害 %d）" % dmg,
                "bossId": bid, "tiers": tiers, "items": [], "killItems": []}

    for iid, num in got + got_add:
        gamedata.add_item(int(iid), int(num))
    tbl = w.setdefault("selfReward", {})
    tbl[str(bid)] = sorted(set(list(tbl.get(str(bid)) or []) + newly))
    us.mark()
    return {"ok": True, "bossId": bid, "items": got, "killItems": got_add,
            "taken": newly, "tiers": tiers, "selfDamage": dmg}


def week_take_kill_reward(boss_id=None, index=0):
    """21475 单独领某一档的击杀奖励（CS: iIndex(tag0) / iBossId(tag1)）。"""
    w = init_week_boss()
    bid = int(boss_id or cur_week_boss_id())
    rows = {int(a["m_Index"]): a for a in union_cfg.new_boss_award(bid)}
    idxs = [int(index)] if int(index or 0) else sorted(rows)
    killed = bid in [int(x) for x in w_killed()]
    dmg = int((w.get("selfDamage") or {}).get(us.key(us.my_uid())) or 0)
    taken = set(int(x) for x in ((w.get("selfKillReward") or {}).get(str(bid)) or []))
    got, newly = [], []
    for i in idxs:
        a = rows.get(i)
        # 击杀奖的两个前提：该 boss 已被击破 + 自己伤害够这一档阈值
        if not a or i in taken or not killed:
            continue
        if dmg < int(a["m_HpRange"]):
            continue
        newly.append(i)
        got.extend(a.get("m_AddItemshow") or [])
    if not newly:
        return {"ok": False, "bossId": bid, "items": [],
                "reason": "无可领（bKill=%s 自伤害=%d）" % (killed, dmg)}
    for iid, num in got:
        gamedata.add_item(int(iid), int(num))
    tbl = w.setdefault("selfKillReward", {})
    tbl[str(bid)] = sorted(taken | set(newly))
    us.mark()
    return {"ok": True, "bossId": bid, "items": got, "taken": newly}


def week_world_rank(boss_id=None):
    """21473/21474：世界伤害榜。单人本地服 = 只有自己一条。"""
    w = init_week_boss()
    bid = int(boss_id or cur_week_boss_id())
    uid = us.my_uid()
    k = us.key(uid)
    row = (w.get("members") or {}).get(k) or {}
    return {"bossId": bid, "rows": [{
        "stRole": {"iZoneId": us.my_zone(), "iUid": uid},
        "iDamageNum": int((w.get("selfDamage") or {}).get(k) or 0),
        "iUnionId": int(us.union().get("id") or 0),
        "sUnionBanner": str(us.union().get("banner") or ""),
        "iRoleLevel": us.my_level(),
        "sRoleName": us.my_name(),
        "iUseItemNum": int(row.get("fightNum") or 0),
    }]}


def week_active_rank(this_week=True):
    """21477/21478：公会周活跃榜 + 公会币 + 领奖标记。

    `Cmd_Union_GetWeekActiveRank_SC{ vRankList, iCoinNum(tag1), iRewardFlag(tag2) }`
    `UnionWeekActiveData{ stRole, iActive, iRoleLevel, sRoleName, iFaceId, iFaceFrameId }`
    """
    u = us.union()
    active = int(u.get("weekActive") if this_week else (u.get("lastWeekActive") or 0)) or 0
    uid = us.my_uid()
    rows = [{"stRole": {"iZoneId": us.my_zone(), "iUid": uid},
             "iActive": active,
             "iRoleLevel": us.my_level(),
             "sRoleName": us.my_name()}]
    return {"rows": rows, "coin": int(gamedata.item_count(GUILD_COIN_ITEM)),
            "flag": int(u.get("weekActiveRewardWeek") or 0) == us.week_index()}


def week_take_active_reward():
    """21479/21480：领公会周活跃奖励。

    配置真值：`UnionWelfareBase`（81 行）主键 `m_UnionWeekActivity` = 周活跃档，
    值 `m_BaseGuildCoin` = 该档基础公会币。取「≤ 当前周活跃的最高档」，
    与 `union_cfg.union_welfare_base()` 的语义一致（那张表就是为此建的）。
    ★ 每档只能领一次：记 `weekActiveRewardWeek`（UTC 周序号，weekly 重置）。
    """
    u = us.union()
    wk = us.week_index()
    if int(u.get("weekActiveRewardWeek") or 0) == wk:
        return {"ok": False, "reason": "本周已领过", "coin": 0}
    active = int(u.get("weekActive") or 0)
    table = union_cfg.union_welfare_base()
    coin = 0
    for lv in sorted(table):
        if active >= int(lv):
            coin = int(table[lv])
    if coin <= 0:
        return {"ok": False, "reason": "周活跃 %d 未达最低档 %s"
                                      % (active, sorted(table)[:1]), "coin": 0}
    gamedata.add_item(GUILD_COIN_ITEM, coin)
    u["weekActiveRewardWeek"] = wk
    u["lastWeekActive"] = active
    us.mark()
    return {"ok": True, "coin": coin, "active": active}


# ---------------------------------------------------------------- 引擎：双子 Boss
def _th_cfg(boss_id=None):
    tb = union_cfg.two_heads_base()
    if not tb:
        return {}
    bid = int(boss_id if boss_id is not None else (us.union()["twoHeads"].get("bossId") or 1))
    return tb.get(bid) or tb.get(min(tb)) or {}


def cur_two_heads_id():
    th = us.union()["twoHeads"]
    bid = int(th.get("bossId") or 0)
    tb = union_cfg.two_heads_base()
    if not bid or bid not in tb:
        bid = min(tb) if tb else 1
        th["bossId"] = bid
    return bid


def init_two_heads(force=False):
    th = us.union()["twoHeads"]
    bid = cur_two_heads_id()
    cfg = _th_cfg(bid)
    if cfg and (force or not th.get("hp")):
        th["damage"] = int(th.get("damage") or 0)
        th["hp"] = union_boss.i_cur_boss_hp(cfg, th["damage"])
        th.setdefault("prevHp", th["hp"])
        us.mark()
    if force or not th.get("refreshTime"):
        th["refreshTime"] = us.now() + REFRESH_HOURS * 3600
        us.mark()
    return th


def maybe_two_heads_refresh():
    th = init_two_heads()
    d = us.day_index()
    if int(th.get("day") or 0) == d:
        return False
    th["day"] = d
    cfg = _th_cfg(cur_two_heads_id())
    th["prevHp"] = int(th.get("hp") or 0)
    th["damage"] = 0
    th["hp"] = union_boss.i_cur_boss_hp(cfg, 0)
    th["refreshTime"] = us.now() + REFRESH_HOURS * 3600
    for v in (th.get("members") or {}).values():
        v["prevDamage"] = v.get("damage") or 0
        v["damage"] = 0
    us.mark()
    return True


def dragon_crystals(damage):
    """伤害 -> 龙晶数（`#29 GetBloodNum` = floor(damage / GetEnergyRatio())）。"""
    div = max(1, int(union_cfg.dragon_crystal_divisor() or 10000))
    return int(max(0, int(damage or 0)) // div)


def two_heads_fight(boss_id=None, stage_id=0, fights=None):
    """双子 Boss 打一次（21485 的核心）。"""
    maybe_two_heads_refresh()
    th = init_two_heads()
    bid = cur_two_heads_id()
    cfg = union_cfg.two_heads_base().get(bid)
    if not cfg:
        return {"ok": False, "reason": "双子 Boss %d 不在 TwoHeadsBase 配置里" % bid}
    if boss_id and int(boss_id) != bid:
        return {"ok": False, "reason": "当前是 boss %d，请求 %s" % (bid, boss_id)}

    # —— 门票：`m_CostItem` 是串 `id,num`（实测 [(84,1)]，itemId 84 = 双子票）
    #
    #   ★ [阶段501] 进本不收费：`WOR_FREE_TICKET`（默认开）时既不查余量也不扣。
    cost = cfg.get("m_CostItem") or []
    _free_ticket = False
    try:
        import free_entry
        if cost:
            _free_ticket = free_entry.free_ticket_reason(
                "双子Boss", cost[0][0], cost[0][1])
    except Exception:  # noqa: BLE001
        _free_ticket = False
    if cost and not _free_ticket:
        iid, num = int(cost[0][0]), int(cost[0][1])
        if num > 0:
            have = int(gamedata.item_count(iid))
            if have < num:
                return {"ok": False, "reason": "双子 Boss 票不足（item %d 需 %d，有 %d）"
                                              % (iid, num, have), "needItem": iid}
            gamedata.spend_item(iid, num)

    # 击杀门槛是 `m_KillHp`（`m_UnLockHp` 实测为 0，不参与推进判据）
    step = max(1, int(cfg.get("m_KillHp") or 0))
    deal = int(th.get("damage") or 0)
    remain = max(0, step - deal)
    if remain <= 0:
        return {"ok": False, "reason": "双子 Boss %d 已击破（等 21487 刷新）" % bid}
    power = 0
    for f in fights or []:
        try:
            power += int(f.get("iPower") or 0)
        except (TypeError, ValueError):
            pass
    mult = int(os.environ.get("WOR_TWOHEADS_DMG_MULT", "200") or 200)
    fights_n = max(1, int(os.environ.get("WOR_TWOHEADS_FIGHTS", "5") or 5))
    rhythm = max(1, step // fights_n)
    dmg = min(max(power * mult, rhythm), remain)
    if dmg <= 0:
        dmg = min(1, remain)

    th["prevHp"] = union_boss.i_cur_boss_hp(cfg, deal)
    th["damage"] = deal + dmg
    th["hp"] = union_boss.i_cur_boss_hp(cfg, th["damage"])
    uid = us.my_uid()
    k = us.key(uid)
    th.setdefault("selfDamage", {})[k] = int((th.get("selfDamage") or {}).get(k) or 0) + dmg
    row = (th.setdefault("members", {})).setdefault(k, {})
    row["damage"] = int(row.get("damage") or 0) + dmg
    row["lastDamage"] = dmg
    row["fightNum"] = int(row.get("fightNum") or 0) + 1
    killed = int(th.get("damage") or 0) >= step
    us.mark()
    import best_records
    best_records.save(int(stage_id or cfg.get('m_StageID') or 0), 1, fights or [],
                      extra=dragon_crystals(dmg), boss=bid, damage=dmg)
    return {"ok": True, "bossId": bid, "stageId": int(stage_id or cfg.get("m_StageID") or 0),
            "damage": dmg, "hp": int(th.get("hp") or 0),
            "prevHp": int(th.get("prevHp") or 0), "killed": killed,
            "crystals": dragon_crystals((th.get("selfDamage") or {}).get(k))}


def two_heads_tiers(boss_id, damage, taken=None):
    """双子 Boss 档位：判据是 **龙晶数**（模块头【证据五】），阈值 `m_IntegralQuest`。"""
    taken = set(int(x) for x in (taken or []))
    crystals = dragon_crystals(damage)
    out = []
    for r in union_cfg.two_heads_reward_for(boss_id):
        num = int(r["m_Number"])
        need = int(r["m_IntegralQuest"])
        out.append({"number": num, "need": need, "crystals": crystals,
                    "got": num in taken,
                    "can": crystals >= need and num not in taken,
                    "items": r["m_FixedReward"],
                    "additional": r["m_AdditionalReward"],
                    # ★ 权重已由 union_cfg.split_triples 单独解析，这里直接用，不再 split
                    #   （`m_AdditionalReward` 是 `id,num,weight` 三段式，
                    #    再 split 一次只会把权重当道具号发出去）
                    "weights": r.get("m_AdditionalRewardWeight") or [],
                    "addNumber": int(r.get("m_AdditionalRewardNumber") or 0)})
    return out


def two_heads_take_reward(boss_id=None, get_pos=0):
    """领双子 Boss 奖励（21489）。

    `Cmd_Union_TwoHeadsGetReward_SC{ vRewardItem(tag0), vAdditionalItem(tag1) }`
      · vRewardItem     = `m_FixedReward`（固定）
      · vAdditionalItem = `m_AdditionalReward` 的**抽中项**（权重 `m_AdditionalRewardWeight`，
                          条数上限 `m_AdditionalRewardNumber`）
    """
    th = init_two_heads()
    bid = int(boss_id or cur_two_heads_id())
    dmg = int((th.get("selfDamage") or {}).get(us.key(us.my_uid())) or 0)
    taken = list((th.get("selfReward") or {}).get(str(bid)) or [])
    tiers = two_heads_tiers(bid, dmg, taken)
    got, add, newly = [], [], []
    for t in tiers:
        if get_pos and int(t["number"]) != int(get_pos):
            continue
        if not t["can"]:
            continue
        newly.append(int(t["number"]))
        got.extend(t["items"])
        for iid, num, wgt in t["weights"]:
            if wgt > 0:                     # 权重 0 = 该条未配权重，不发
                add.append((int(iid), int(num)))
    if not newly:
        return {"ok": False, "bossId": bid, "reason": "没有可领档位（龙晶 %d）"
                                                     % dragon_crystals(dmg),
                "tiers": tiers, "items": [], "additional": []}
    for iid, num in got + add:
        gamedata.add_item(int(iid), int(num))
    tbl = th.setdefault("selfReward", {})
    tbl[str(bid)] = sorted(set(list(tbl.get(str(bid)) or []) + newly))
    us.mark()
    return {"ok": True, "bossId": bid, "items": got, "additional": add,
            "taken": newly, "tiers": tiers}


def two_heads_world_rank(boss_id=None):
    th = init_two_heads()
    bid = int(boss_id or cur_two_heads_id())
    uid = us.my_uid()
    k = us.key(uid)
    row = (th.get("members") or {}).get(k) or {}
    return {"bossId": bid, "rows": [{
        "stRole": {"iZoneId": us.my_zone(), "iUid": uid},
        "ulDamageNum": int((th.get("selfDamage") or {}).get(k) or 0),
        "uiUnionId": int(us.union().get("id") or 0),
        "sUnionBanner": str(us.union().get("banner") or ""),
        "uiRoleLevel": us.my_level(),
        "sRoleName": us.my_name(),
        "uiFightNum": int(row.get("fightNum") or 0),
    }]}


# ---------------------------------------------------------------- 21402 的两个字段
def week_boss_info_map():
    """21402 tag9 `mWeekBossInfo` → `Map<int bossId, UnionBossData>`。

    ★ `proto2.json` 里这个字段的权威类型是 **`map:8,UnionBossData`**
      （不是 `proto_all.json` 里那个 `TB`，两份导出不一致时以 proto2.json 为准 ——
      它是编码层真正在读的那份）。元素结构 =
      `UnionBossData{ iRefreshTime(tag0), iCurBossHp(tag1), iPrevBossHp(tag2) }`。

    ★ **键必须是从 1 开始连续的**。理由（反汇编 `#10 SetBossInfoGroup`
      lines 226..247）：客户端 `for i = 1, #m_mWeekBossInfo do` 用 `#` 取长度 ——
      那是「数组长度」，只有整数键从 1 连续排到 N 时才有值。Lua 把 Map 解成
      `t[1]=…, t[2]=…` 正好满足；若只发 bossId=3 一条，`#t` 就是 0，
      循环一次都不跑 ⇒ 血量永远写不进客户端 ⇒ 血条空白。
      所以这里把 1..当前档 全部发出来（低档补一条 iRefreshTime=0 的占位，
      它不会被 `#10` 的 `if iRefreshTime > 0` 取到，也不会顶歪刷新时间）。
    """
    if mode() in ("0", "off", "none"):
        return None
    import titan_ruins
    return titan_ruins.info_map()


def two_heads_info_map():
    """21402 tag13 `mTwoHeadsBossData` → `Map<int bossId, UnionBossData>`（权威类型
    `map:8,UnionBossData`，与 tag9 同一个值结构）。

    客户端 `GameData/UnionTwoHeadsBossData#10 SetBossInfoGroup`（lines 158..183）
    与周 Boss **完全同构**（`for i = 1, #…` 取 `iCurBossHp` / `iRefreshTime`），
    连元素字段名都一样 ⇒ 同一个 `UnionBossData`，键同样必须从 1 连续。
    """
    if mode() in ("0", "off", "none"):
        return None
    import two_heads
    return two_heads.info_map()


def sc_init_fields():
    """给 `union_handlers` 拼 21402 用的两片字段。"""
    if mode() in ("0", "off", "none"):
        return {}
    out = {}
    wp = week_boss_info_map()
    if wp:
        out["mWeekBossInfo"] = wp
    tp = two_heads_info_map()
    if tp:
        out["mTwoHeadsBossData"] = tp
    return out


def self_update_fields():
    """21468 / 20222 共用的两个字段（字段名逐字来自 proto_all）。

    tag0 `mvWeekBossUsedHeroBaseId` 形状 = Map<stageId, Map<heroBaseId, 1>>（【证据二】）
    tag1 `vWeekBoss3StageIds`      形状 = Vector<int>（【证据三】）
    """
    w = init_week_boss()
    by_stage = w.get("usedHeroBaseIdByStage") or {}
    normal = {}
    for sid, ids in by_stage.items():
        try:
            normal[int(sid)] = [int(x) for x in (ids or [])]
        except (TypeError, ValueError):
            continue
    # 这两个字段**任何模式都发**（minimal 也发）：它们是客户端唯一能知道
    # 「这周哪些英雄被锁、哪些关打过了」的通道。不发 = 玩家能反复上同一批英雄，
    # 也就是规则①在客户端侧完全失效（服务端仍会拒，但玩家看到的是"点了没反应"）。
    out = {}
    mv = _map_of_maps(0, normal)
    if mv:
        out["mvWeekBossUsedHeroBaseId"] = mv
    stages = [int(x) for x in (w.get("fought3StageIds") or [])]
    if stages:
        out["vWeekBoss3StageIds"] = stages
    return out


# ---------------------------------------------------------------- SC 构造
def sc_confirm(res=None):
    """21468 `Cmd_Union_WeekBossConfirm_SC{mvWeekBossUsedHeroBaseId, vWeekBoss3StageIds}`。

    ★ 即使这一刀被拒绝也要回这两个字段：客户端 `#111/0` 的回调无条件调
      `SetWeekBossUsedHeroes`，收到空 SC 就**拿旧值覆盖**（第三个参数是
      `msg.vWeekBoss3StageIds`，nil 时它会把 `m_SavedStageIdsBoss3` 清成空表，
      见 sub[19] lines 0018..0023）。所以「全量回发」是正确做法，不是保险。
    """
    return proto2.enc_wrap(OP_CONFIRM_SC, self_update_fields())


def sc_get_reward(res):
    """21472 `Cmd_Union_WeekBossGetReward_SC{iProgress, vRewardItem, vKillReward}`。"""
    return proto2.enc_wrap(OP_GETREWARD_SC, {
        "iProgress": int(res.get("bossId") or 0),
        "vRewardItem": [builders.item(i, n) for i, n in (res.get("items") or [])] or None,
        "vKillReward": [builders.item(i, n) for i, n in (res.get("killItems") or [])] or None,
    })


def sc_kill_reward(res):
    """21476 `Cmd_Union_GetWeekBossKillReward_SC{vRewardItem}`。"""
    return proto2.enc_wrap(OP_KILLREWARD_SC, {
        "vRewardItem": [builders.item(i, n) for i, n in (res.get("items") or [])] or None})


def sc_world_rank(data):
    """21474 `{iBossId, vRankDataList: vec:UnionBossWorldRankData}`。"""
    return proto2.enc_wrap(OP_WORLDRANK_SC, {
        "iBossId": int(data.get("bossId") or 0),
        "vRankDataList": data.get("rows") or None})


def sc_active_rank(data):
    """21478 `{vRankList: vec:UnionWeekActiveData, iCoinNum, iRewardFlag}`。"""
    return proto2.enc_wrap(OP_ACTIVERANK_SC, {
        "vRankList": data.get("rows") or None,
        "iCoinNum": int(data.get("coin") or 0),
        "iRewardFlag": proto2.force0(1 if data.get("flag") else 0)})


def sc_th_get_reward(res):
    """21490 `{vRewardItem, vAdditionalItem}`。"""
    return proto2.enc_wrap(OP_TH_GETREWARD_SC, {
        "vRewardItem": [builders.item(i, n) for i, n in (res.get("items") or [])] or None,
        "vAdditionalItem": [builders.item(i, n) for i, n in (res.get("additional") or [])] or None})


def sc_th_world_rank(data):
    """21492 `{uiBossId, vRankDataList: vec:UnionTwoHeadsBossWorldRankData}`。"""
    return proto2.enc_wrap(OP_TH_WORLDRANK_SC, {
        "uiBossId": int(data.get("bossId") or 0),
        "vRankDataList": data.get("rows") or None})


# ---------------------------------------------------------------- 推送
def push_week_refresh():
    """20220 `{iUnionId, vDataList: vec:UnionBossRefreshData}`。

    元素是 `UnionBossRefreshData{ iProgress, iCurHp, iRefreshTime, iPrevHp }`
    —— **注意命名与 21402 的 mWeekBossInfo 值不同**：这里叫 `iCurHp` / `iPrevHp`
    （没有 Boss 前缀），而 21402 里叫 `iCurBossHp` / `iPrevBossHp`。
    客户端 `#62` 读的正是 `v.iCurHp` / `v.iPrevHp`（模块头【证据一】）。
    写反的后果：推送收到了、血条不动。
    """
    w = init_week_boss()
    bid = cur_week_boss_id()
    cfg = _wb_cfg(bid)
    dmg = int(w.get("damage") or 0)
    rows = [{"iProgress": bid,
             "iCurHp": union_boss.i_cur_boss_hp(cfg, dmg),
             "iRefreshTime": int(w.get("refreshTime") or 0),
             "iPrevHp": union_boss.i_cur_boss_hp(cfg, int(w.get("prevDamage") or 0))}]
    return proto2.enc_wrap(PUSH_WEEK_REFRESH, {
        "iUnionId": int(us.union().get("id") or 0),
        "vDataList": rows})


def push_week_member(boss_id=None):
    """20221 `{iUnionId, iProgress, stMemberData: CmdUnionMemberWeekBossData}`。

    字段（proto2 实测）：stRoleId(tag0, **req=1**)/iDamageNum/iPrevDamageNum/iFightNum/
    vvFightData(tc=None)/iBossGetRewardFlag/iLastDamageNum/iLastFightTime/mBoss3FightData(tc=None)
    ★ `stRoleId` 是必填（`req=1`）：客户端 `PlayerIdIsMe(msg.stMemberData.stRoleId)`，
      一行 nil 就会在 `#63` 里炸。两个 tc=None 的容器**故意不发**（写坏比空更糟）。
    """
    w = init_week_boss()
    bid = int(boss_id or cur_week_boss_id())
    uid = us.my_uid()
    k = us.key(uid)
    row = (w.get("members") or {}).get(k) or {}
    taken = (w.get("selfReward") or {}).get(str(bid)) or []
    return proto2.enc_wrap(PUSH_WEEK_MEMBER, {
        "iUnionId": int(us.union().get("id") or 0),
        "iProgress": bid,
        "stMemberData": {
            "stRoleId": {"iZoneId": us.my_zone(), "iUid": uid},
            "iDamageNum": int(row.get("damage") or 0),
            "iPrevDamageNum": int(row.get("prevDamage") or 0),
            "iFightNum": int(row.get("fightNum") or 0),
            "iBossGetRewardFlag": len(taken),
            "iLastDamageNum": int(row.get("lastDamage") or 0),
            "iLastFightTime": int(row.get("lastFightTime") or 0),
        }})


def push_week_self():
    """20222 `{mvWeekBossUsedHeroBaseId, vWeekBoss3StageIds}` —— 与 21468 同形。"""
    vals = self_update_fields()
    if not vals:
        return None
    return proto2.enc_wrap(PUSH_WEEK_SELF, vals)


def push_week_remain(res=None):
    """20224 `{iBossId, iDamageNum, bKill}`（bKill 是 tc=8 的 int，不是 bool）。"""
    res = res or {}
    bid = int(res.get("bossId") or cur_week_boss_id())
    return proto2.enc_wrap(PUSH_WEEK_REMAIN, {
        "iBossId": bid,
        "iDamageNum": int(res.get("damage") or 0),
        "bKill": proto2.force0(1 if res.get("killed") else 0)})


def push_week_active(coin):
    """20235 `{iCoinNum}`。"""
    return proto2.enc_wrap(PUSH_WEEK_ACTIVE, {"iCoinNum": int(coin or 0)})


def push_th_refresh():
    """20366 `{uiUnionId, vDataList: vec:UnionTwoHeadsRefreshData}`。

    元素 `UnionTwoHeadsRefreshData{ uiBossId, ulCurBossHp, uiRefreshTime, ulPrevHp }`
    —— 又一次命名不同（`ulCurBossHp` / `ulPrevHp`，且自带 `uiBossId`）。
    """
    th = init_two_heads()
    bid = cur_two_heads_id()
    cfg = _th_cfg(bid)
    dmg = int(th.get("damage") or 0)
    return proto2.enc_wrap(PUSH_TH_REFRESH, {
        "uiUnionId": int(us.union().get("id") or 0),
        "vDataList": [{"uiBossId": bid,
                       "ulCurBossHp": union_boss.i_cur_boss_hp(cfg, dmg),
                       "uiRefreshTime": int(th.get("refreshTime") or 0),
                       "ulPrevHp": union_boss.i_cur_boss_hp(cfg, int(th.get("prevDamage") or 0))}]})


def push_th_member(boss_id=None):
    """20367 `{uiBossId, stMemberData: CmdUnionMemberTwoHeadsBossData}`。

    `#36` 里客户端读 `stMemberData.stRoleId` 再 `UIUtil.PlayerIdIsMe(...)`，
    所以 stRoleId 必填（同 20221）。
    """
    th = init_two_heads()
    bid = int(boss_id or cur_two_heads_id())
    uid = us.my_uid()
    k = us.key(uid)
    row = (th.get("members") or {}).get(k) or {}
    taken = (th.get("selfReward") or {}).get(str(bid)) or []
    return proto2.enc_wrap(PUSH_TH_MEMBER, {
        "uiBossId": bid,
        "stMemberData": {
            "stRoleId": {"iZoneId": us.my_zone(), "iUid": uid},
            "ulDamageNum": int(row.get("damage") or 0),
            "ulPrevDamageNum": int(row.get("prevDamage") or 0),
            "uiFightNum": int(row.get("fightNum") or 0),
            "uiBossGetRewardFlag": len(taken),
            "ulLastDamageNum": int(row.get("lastDamage") or 0),
        }})


def push_th_remain(res=None):
    """20368 `{uiBossId, ulDamageNum, bKill}`（这里 bKill 是 tc=1 的 bool）。"""
    res = res or {}
    return proto2.enc_wrap(PUSH_TH_REMAIN, {
        "uiBossId": int(res.get("bossId") or cur_two_heads_id()),
        "ulDamageNum": int(res.get("damage") or 0),
        "bKill": 1 if res.get("killed") else 0})


def push_th_deferred():
    """20369 `{vTwoHeadsDeferredBossIds: vec:8}`（延迟开放的下一个 boss）。"""
    ids = [int(x) for x in (us.union()["twoHeads"].get("deferredBossIds") or [])]
    if not ids:
        return None
    return proto2.enc_wrap(PUSH_TH_DEFERRED, {"vTwoHeadsDeferredBossIds": ids})


# ---------------------------------------------------------------- handlers
def h_confirm(ctx):
    """21467 -> 21468：上阵打周 Boss 一次。"""
    top = _top(ctx.get("cs"))
    stage = _int(top, 0, 0)
    fights = _structs(top, 1)
    res = week_boss_fight(stage, fights)
    if not res.get("ok"):
        ctx["uw_fail"] = res.get("reason")
        return (sc_confirm(res),
                "Union_WeekBossConfirm_SC(拒绝: %s)" % res.get("reason"))
    if res.get("practice"):
        # Keep the practice lineup replayable without creating a weekly
        # challenge/claim record.  The normal stage auto-record path is not
        # involved because 21467 is a guild-specific protocol.
        try:
            gamedata.set_auto_challenge_record(int(res["stageId"]), {
                "saved_at": us.now(), "training": 1,
                "damage_preview": int(res.get("damage") or 0),
            })
        except Exception as exc:  # noqa: BLE001
            print("[union_weekboss] 试玩自动记录保存失败: %r" % (exc,))
    ctx["uw_fight"] = res
    return (sc_confirm(res),
            "Union_WeekBossConfirm_SC(boss%d stage%d 伤害%d 剩血%d%s%s)"
            % (res["bossId"], res["stageId"], res["damage"], res["hp"],
               " 击破!" if res["killed"] else "",
               " -> 下一档%d" % (res["bossId"] + 1) if res["advanced"] else ""))


def h_refresh(ctx):
    """21469 -> 21470：`Cmd_Union_WeekBossRefresh_SC` 在 proto 里 **fields=0**，
    所以只能回空 body；真正的血量走推送 20220（客户端 `#60` 就是这么设计的）。

    ★ 所以这里**必须往 ctx 塞一个刷新标记**，否则 pushes() 一条都不推 ⇒
      「点刷新，血条不动」。这也是本函数不返回任何数据的唯一补偿手段。
    """
    init_week_boss()
    ctx["uw_refresh"] = {"bossId": cur_week_boss_id()}
    return (proto2.enc_wrap(OP_REFRESH_SC, {}),
            "Union_WeekBossRefresh_SC(空结构, 血量走推送 20220)")


def h_get_reward(ctx):
    """21471 -> 21472：领血量档奖 + 击杀奖。"""
    top = _top(ctx.get("cs"))
    prog = _int(top, 0, 0)
    res = week_take_reward(prog or None, 0)
    ctx["uw_reward"] = res
    if not res.get("ok"):
        return (proto2.enc_wrap(OP_GETREWARD_SC, {"iProgress": int(res.get("bossId") or 0)}),
                "Union_WeekBossGetReward_SC(无可领: %s)" % res.get("reason"))
    return (sc_get_reward(res),
            "Union_WeekBossGetReward_SC(boss%d 档位%s 血量奖%d 种 击杀奖%d 种)"
            % (res["bossId"], res.get("taken"), len(res.get("items") or []),
               len(res.get("killItems") or [])))


def h_world_rank(ctx):
    """21473 -> 21474：世界伤害榜。"""
    top = _top(ctx.get("cs"))
    data = week_world_rank(_int(top, 0, 0) or None)
    return (sc_world_rank(data),
            "GetWeekBossWorldRank_SC(boss%d %d 行)" % (data["bossId"], len(data["rows"])))


def h_kill_reward(ctx):
    """21475 -> 21476：按档位领击杀奖（CS: iIndex tag0 / iBossId tag1）。"""
    top = _top(ctx.get("cs"))
    idx = _int(top, 0, 0)
    bid = _int(top, 1, 0)
    res = week_take_kill_reward(bid or None, idx)
    ctx["uw_kill"] = res
    return (sc_kill_reward(res),
            "GetWeekBossKillReward_SC(boss%s 档%s %s)"
            % (res.get("bossId"), idx or "全部",
               "%d 种道具" % len(res.get("items") or []) if res.get("ok")
               else "拒绝: %s" % res.get("reason")))


def h_active_rank(ctx):
    """21477 -> 21478：公会周活跃榜（CS: bThisWeek tag0，tc=1 → bool）。"""
    top = _top(ctx.get("cs"))
    this_week = bool(_int(top, 0, 1))
    data = week_active_rank(this_week)
    return (sc_active_rank(data),
            "GetWeekActiveRank_SC(%s 活跃%d 公会币%d)"
            % ("本周" if this_week else "上周", data["rows"][0]["iActive"], data["coin"]))


def h_active_reward(ctx):
    """21479 -> 21480：领公会周活跃奖（`_SC` 在 proto 里 fields=0 → 空 body）。"""
    res = week_take_active_reward()
    ctx["uw_active"] = res
    return (proto2.enc_wrap(OP_ACTIVEREWARD_SC, {}),
            "GetWeekActiveReward_SC(%s)"
            % ("公会币 +%d" % res["coin"] if res.get("ok") else "拒绝: %s" % res.get("reason")))


def h_th_confirm(ctx):
    """21485 -> 21486：`Cmd_Union_TwoHeadsConfirm_SC` fields=0 → 空 body + 推送。"""
    top = _top(ctx.get("cs"))
    stage = _int(top, 0, 0)
    boss = _int(top, 2, 0)
    fights = _structs(top, 3)
    res = two_heads_fight(boss or None, stage, fights)
    if not res.get("ok"):
        ctx["uth_fail"] = res.get("reason")
        return (proto2.enc_wrap(OP_TH_CONFIRM_SC, {}),
                "Union_TwoHeadsConfirm_SC(拒绝: %s)" % res.get("reason"))
    ctx["uth_fight"] = res
    return (proto2.enc_wrap(OP_TH_CONFIRM_SC, {}),
            "Union_TwoHeadsConfirm_SC(boss%d 伤害%d 剩血%d 龙晶%d%s)"
            % (res["bossId"], res["damage"], res["hp"], res["crystals"],
               " 击破!" if res["killed"] else ""))


def h_th_refresh(ctx):
    """21487 -> 21488：fields=0，空 body。同 21469，靠 ctx 标记触发 20366。"""
    init_two_heads()
    ctx["uth_refresh"] = {"bossId": cur_two_heads_id()}
    return (proto2.enc_wrap(OP_TH_REFRESH_SC, {}),
            "Union_TwoHeadsRefresh_SC(空结构, 血量走推送 20366)")


def h_th_get_reward(ctx):
    """21489 -> 21490：领双子 Boss 奖。"""
    top = _top(ctx.get("cs"))
    res = two_heads_take_reward(_int(top, 0, 0) or None, 0)
    ctx["uth_reward"] = res
    return (sc_th_get_reward(res),
            "Union_TwoHeadsGetReward_SC(boss%d %s)"
            % (res.get("bossId") or 0,
               "档位%s 固定%d 额外%d" % (res.get("taken"), len(res.get("items") or []),
                                        len(res.get("additional") or []))
               if res.get("ok") else "拒绝: %s" % res.get("reason")))


def h_th_world_rank(ctx):
    """21491 -> 21492：世界伤害榜。"""
    top = _top(ctx.get("cs"))
    data = two_heads_world_rank(_int(top, 0, 0) or None)
    return (sc_th_world_rank(data),
            "GetTwoHeadsWorldRank_SC(boss%d %d 行)" % (data["bossId"], len(data["rows"])))


HANDLERS = {
    OP_CONFIRM_CS: h_confirm,
    OP_REFRESH_CS: h_refresh,
    OP_GETREWARD_CS: h_get_reward,
    OP_WORLDRANK_CS: h_world_rank,
    OP_KILLREWARD_CS: h_kill_reward,
    OP_ACTIVERANK_CS: h_active_rank,
    OP_ACTIVEREWARD_CS: h_active_reward,
    OP_TH_CONFIRM_CS: h_th_confirm,
    OP_TH_REFRESH_CS: h_th_refresh,
    OP_TH_GETREWARD_CS: h_th_get_reward,
    OP_TH_WORLDRANK_CS: h_th_world_rank,
}


def pushes(op, ctx):
    """post_push 转发：本回合产生的推送。**必须 pop 清账**（阶段487 教训）。

    阶段487 的原话：`ctx` 是整条连接复用的同一个 dict，不清账就是
    「第 N 个 op 推 N 条」，实测一次领奖推出 12 万条。所以这里**先全取走、再判 op**：
    即使 op 判断写错，也不会把上一回合的结果重发一遍。
    """
    out = []
    fight = ctx.pop("uw_fight", None)
    reward = ctx.pop("uw_reward", None)
    kill = ctx.pop("uw_kill", None)
    active = ctx.pop("uw_active", None)
    refresh = ctx.pop("uw_refresh", None)
    fail = ctx.pop("uw_fail", None)
    th_fight = ctx.pop("uth_fight", None)
    th_reward = ctx.pop("uth_reward", None)
    th_refresh = ctx.pop("uth_refresh", None)
    th_fail = ctx.pop("uth_fail", None)
    if fail:
        print("[union_weekboss] 周 Boss 被拒: %s" % fail)
    if th_fail:
        print("[union_weekboss] 双子 Boss 被拒: %s" % th_fail)

    if op in (OP_CONFIRM_CS, OP_REFRESH_CS, OP_GETREWARD_CS, OP_KILLREWARD_CS) and \
            (fight or reward or kill or refresh):
        for fn, pop_, label in (
                (push_week_refresh, PUSH_WEEK_REFRESH, "Push_Union_WeekBossRefresh"),
                (lambda: push_week_member(fight.get("bossId") if fight else
                                          (refresh or {}).get("bossId")),
                 PUSH_WEEK_MEMBER, "Push_Union_MemberWeekBossData")):
            try:
                out.append((pop_, fn(), label))
            except Exception as e:  # noqa: BLE001
                print("[union_weekboss] 推送 %d 失败: %r" % (pop_, e))
        try:
            p = push_week_self()
            if p:
                out.append((PUSH_WEEK_SELF, p, "Push_Union_WeekBossSelfUpdate"))
        except Exception as e:  # noqa: BLE001
            print("[union_weekboss] 推送 20222 失败: %r" % (e,))
        if fight:
            try:
                out.append((PUSH_WEEK_REMAIN, push_week_remain(fight),
                            "Push_Union_WeekBossRemainReward"))
            except Exception as e:  # noqa: BLE001
                print("[union_weekboss] 推送 20224 失败: %r" % (e,))

    if op == OP_ACTIVEREWARD_CS and active and active.get("ok"):
        try:
            out.append((PUSH_WEEK_ACTIVE, push_week_active(active.get("coin")),
                        "Push_Union_WeekActiveReward"))
        except Exception as e:  # noqa: BLE001
            print("[union_weekboss] 推送 20235 失败: %r" % (e,))

    if op in (OP_TH_CONFIRM_CS, OP_TH_REFRESH_CS, OP_TH_GETREWARD_CS) and \
            (th_fight or th_reward or th_refresh):
        try:
            out.append((PUSH_TH_REFRESH, push_th_refresh(), "Push_Union_TwoHeadsRefresh"))
        except Exception as e:  # noqa: BLE001
            print("[union_weekboss] 推送 20366 失败: %r" % (e,))
        try:
            out.append((PUSH_TH_MEMBER,
                        push_th_member((th_fight or {}).get("bossId") if th_fight else
                                       (th_refresh or {}).get("bossId")),
                        "Push_Union_MemberTwoHeadsData"))
        except Exception as e:  # noqa: BLE001
            print("[union_weekboss] 推送 20367 失败: %r" % (e,))
        if th_fight:
            try:
                out.append((PUSH_TH_REMAIN, push_th_remain(th_fight),
                            "Push_Union_TwoHeadsRemainReward"))
            except Exception as e:  # noqa: BLE001
                print("[union_weekboss] 推送 20368 失败: %r" % (e,))
        try:
            p = push_th_deferred()
            if p:
                out.append((PUSH_TH_DEFERRED, p, "Push_Union_TwoHeadsDeferredUpdate"))
        except Exception as e:  # noqa: BLE001
            print("[union_weekboss] 推送 20369 失败: %r" % (e,))
    return out


# ---------------------------------------------------------------- 自检
def _parse_ok(raw, need_tags=None):
    """sdp 完整解析校验：必须「一个字节不剩」，且顶层 tag 覆盖 need_tags。"""
    fs, used = parse_struct(raw)
    if used != len(raw):
        return False, "解析长度 %d/%d" % (used, len(raw))
    top = fs[0].value if fs and fs[0].typ == T_SBEG else fs
    tags = {int(f.tag) for f in top}
    if need_tags:
        miss = [t for t in need_tags if int(t) not in tags]
        if miss:
            return False, "缺 tag %s（实际 %s）" % (miss, sorted(tags))
    return True, "tag %s" % sorted(tags)


def _selftest():
    """用**临时存档**跑，绝不碰玩家真档（阶段478 的教训）。

    ★ [阶段501] 开头切回**收费形态**（本自检测「英雄一周一次」「票不足被拒」。
    免费形态的断言在 `_selftest_free501.py`）。
    """
    import tempfile
    import state as _state
    import free_entry

    keep_env = free_entry.paid_mode()
    fails = []
    real = _state.SAVE_PATH
    tmp = tempfile.mkdtemp(prefix="s500_uwb_")
    try:
        _state.SAVE_PATH = os.path.join(tmp, "save.json")
        gamedata._D = None
        # 公会要「存在」：IsHaveUnion 三件全要（iUnionId + iPostId + #members>0）
        u = us.union()
        u["id"], u["post"], u["name"] = 1, union_cfg.POST_MASTER, "测试公会"
        us.self_member()

        print("① 初始档对齐配置（iCurBossHp = m_Hp - 累计伤害，与公会龙同向）")
        w = init_week_boss(force=True)
        cfg = union_cfg.new_boss_base()[w["progress"]]
        print("   progress=%s iCurBossHp=%s 配置 m_Hp=%s m_UnKillHp=%s 关卡 %s 练习 %s"
              % (w["progress"], w["hp"], cfg["m_Hp"], cfg["m_UnKillHp"],
                 cfg["m_StageID"], cfg["m_TryStageID"]))
        if int(w["hp"]) != int(cfg["m_Hp"]):
            fails.append("初始 iCurBossHp 不等于 m_Hp")
        if int(cfg["m_UnKillHp"]) >= int(cfg["m_Hp"]):
            fails.append("m_UnKillHp 不小于 m_Hp（血条分母口径变了，要重看 #33）")
        if len(cfg["m_StageID"]) != 2:
            fails.append("NewBossBase.m_StageID 不是两关: %s" % (cfg["m_StageID"],))

        print()
        print("② 同一英雄第二次上阵必须被拒，且已用列表正确累积（规则①）")
        gamedata.add_item(cfg["m_Cost"]["iItemId"], 200)
        stage = cfg["m_StageID"][0]
        # 造两个「英雄」：一个真用一个假 baseId（不碰玩家真英雄表）
        hero_a, hero_b = 900001, 900002
        r1 = week_boss_fight(stage, [{"iBaseId": hero_a, "iPower": 1000}])
        print("   第一次: %s" % {k: r1.get(k) for k in ("ok", "damage", "hp", "newHeroes")})
        if not r1.get("ok"):
            fails.append("第一次上阵被拒: %s" % r1.get("reason"))
        used = [int(x) for x in (us.union()["weekBoss"].get("usedHeroBaseId") or [])]
        print("   usedHeroBaseId=%s" % used)
        if hero_a not in used:
            fails.append("英雄 %d 没记进 usedHeroBaseId" % hero_a)
        r2 = week_boss_fight(stage, [{"iBaseId": hero_a, "iPower": 1000}])
        print("   同一英雄再来: ok=%s reason=%s" % (r2.get("ok"), r2.get("reason")))
        if r2.get("ok"):
            fails.append("同一英雄第二次上阵没被拒（规则①被破坏）")
        # 跨关也不能再用（服务端从严口径）
        r2b = week_boss_fight(cfg["m_StageID"][1], [{"iBaseId": hero_a, "iPower": 1000}])
        print("   换一关再用同一英雄: ok=%s reason=%s" % (r2b.get("ok"), r2b.get("reason")))
        if r2b.get("ok"):
            fails.append("跨关复用同一英雄没被拒")
        # 新英雄可以
        r3 = week_boss_fight(stage, [{"iBaseId": hero_b, "iPower": 1000}])
        print("   换新英雄: ok=%s newHeroes=%s" % (r3.get("ok"), r3.get("newHeroes")))
        if not r3.get("ok"):
            fails.append("新英雄上阵被拒: %s" % r3.get("reason"))
        used = [int(x) for x in (us.union()["weekBoss"].get("usedHeroBaseId") or [])]
        print("   usedHeroBaseId 累积 -> %s（应为 2 条，去重）" % used)
        if len(used) != len(set(used)) or len(used) < 2:
            fails.append("usedHeroBaseId 累积不对: %s" % used)
        by_stage = us.union()["weekBoss"].get("usedHeroBaseIdByStage") or {}
        print("   usedHeroBaseIdByStage=%s" % by_stage)
        if not by_stage:
            fails.append("usedHeroBaseIdByStage 没记（21468 tag0 要按关分组）")

        print()
        print("③ 21468 字节：Map<stageId, Map<baseId,1>> + Vector<stageId>，必须完整解析")
        raw = sc_confirm()
        ok, info = _parse_ok(raw, [0, 1])
        print("   21468 %dB 解析 %s" % (len(raw), info))
        if not ok:
            fails.append("21468 解析不完整: %s" % info)
        fs, _u = parse_struct(raw)
        top = fs[0].value if fs and fs[0].typ == T_SBEG else fs
        t0 = [f for f in top if int(f.tag) == 0]
        t1 = [f for f in top if int(f.tag) == 1]
        if not t0 or t0[0].typ != T_MAP:
            fails.append("21468 tag0 不是 Map（客户端 pairs 会拿错键）")
        else:
            cnt, items = t0[0].value
            print("   tag0 Map %d 个关卡键" % cnt)
            inner = [f for f in items if f.typ == T_MAP]
            if not inner:
                fails.append("21468 tag0 的值不是 Map（内层键会变成 1..N 下标）")
            else:
                icnt, iitems = inner[0].value
                print("   第一个关卡的英雄集合 %d 个键（每对 key=baseId）" % icnt)
                keys = [int(f.value) for f in iitems if f.typ == T_POS]
                print("   键序列 %s（应含英雄 baseId）" % keys[:8])
                if not any(x in (hero_a, hero_b) for x in keys):
                    fails.append("21468 内层 Map 的键里没有已用英雄 baseId: %s" % keys[:8])
        if not t1 or t1[0].typ != T_VEC:
            fails.append("21468 tag1 不是 Vector（客户端用 ipairs）")

        print()
        print("④ 奖励档阈值升序 + 可领判据（NewBossAward.m_HpRange）")
        bid = w["progress"]
        tiers = week_reward_tiers(bid, 0, [])
        needs = [t["need"] for t in tiers]
        print("   boss%d 档位 %d 个 阈值 %s" % (bid, len(tiers), needs))
        if not tiers:
            fails.append("boss%d 没有奖励档" % bid)
        if needs != sorted(needs):
            fails.append("阈值未升序: %s" % needs)
        if any(t["can"] for t in tiers):
            fails.append("0 伤害却有可领档位")
        rich = week_reward_tiers(bid, max(needs) if needs else 0, [])
        print("   满伤害时全部可领=%s" % all(t["can"] for t in rich))
        if not all(t["can"] for t in rich):
            fails.append("伤害够了却有档位不可领")
        half = week_reward_tiers(bid, needs[0] if needs else 0, [])
        print("   恰好达第一档时：可领 %d 个（应 ≥1）"
              % sum(1 for t in half if t["can"]))
        if not any(t["can"] for t in half):
            fails.append("恰好等于阈值时不可领（判据应含等号）")

        print()
        print("⑤ 领奖：达阈值才给，重复领被拦，两个字段各走各的表")
        w = init_week_boss()
        k = us.key(us.my_uid())
        w.setdefault("selfDamage", {})[k] = 10 ** 12
        us.mark()
        before = gamedata.item_count((union_cfg.new_boss_award(bid) or [{}])[0]["m_Item"][0][0])
        r = week_take_reward(bid, 0)
        print("   %s" % {kk: (len(r.get(kk) or []) if isinstance(r.get(kk), list) else r.get(kk))
                        for kk in ("ok", "bossId", "taken", "items", "killItems")})
        if not r.get("ok") or not r.get("items"):
            fails.append("一键领奖没给东西: %s" % r.get("reason"))
        after = gamedata.item_count((union_cfg.new_boss_award(bid) or [{}])[0]["m_Item"][0][0])
        print("   首档道具 %d -> %d（iNum=1 应 +1）" % (before, after))
        if after <= before:
            fails.append("领到的道具没进背包")
        r_again = week_take_reward(bid, 0)
        print("   再领一次: ok=%s reason=%s" % (r_again.get("ok"), r_again.get("reason")))
        if r_again.get("ok"):
            fails.append("重复领奖没被拦")
        print("   selfReward=%s selfKillReward=%s"
              % (us.union()["weekBoss"].get("selfReward"),
                 us.union()["weekBoss"].get("selfKillReward")))

        print()
        print("⑥ 双子 Boss：龙晶判据 floor(伤害/10000) >= m_IntegralQuest（证据五）")
        th_cfg = union_cfg.two_heads_base()[cur_two_heads_id()]
        print("   boss%d m_Hp=%s m_KillHp=%s 门票 %s 龙晶分母 %d"
              % (cur_two_heads_id(), th_cfg["m_Hp"], th_cfg["m_KillHp"],
                 th_cfg["m_CostItem"], union_cfg.dragon_crystal_divisor()))
        if union_cfg.dragon_crystal_divisor() != 10000:
            fails.append("龙晶分母不是 10000")
        if not th_cfg["m_CostItem"] or th_cfg["m_CostItem"][0][0] != 84:
            fails.append("TwoHeadsBase.m_CostItem 不是 [(84,1)]: %s" % (th_cfg["m_CostItem"],))
        for dmg, want in ((0, 0), (9999, 0), (10000, 1), (70000 * 10000, 70000)):
            got = dragon_crystals(dmg)
            if got != want:
                fails.append("dragon_crystals(%d)=%d != %d" % (dmg, got, want))
        print("   dragon_crystals: 0->0 / 9999->0 / 10000->1 / 7e9->%d"
              % dragon_crystals(70000 * 10000))
        th_tiers = two_heads_tiers(cur_two_heads_id(), 0, [])
        print("   档位 %s 阈值 %s"
              % ([t["number"] for t in th_tiers], [t["need"] for t in th_tiers]))
        if any(t["can"] for t in th_tiers):
            fails.append("0 龙晶却有可领档位（判据把伤害当龙晶了）")
        rich_th = two_heads_tiers(cur_two_heads_id(), 10 ** 12, [])
        if not all(t["can"] for t in rich_th):
            fails.append("龙晶够了却有档位不可领")
        # 三段式权重必须由 union_cfg 解出来（不自己 split）
        w3 = rich_th[0]["weights"]
        print("   三段式权重样例 %s（应含 weight=300 的那条）" % (w3[:2],))
        if not w3 or not any(int(x[2]) > 0 for x in w3):
            fails.append("m_AdditionalRewardWeight 没解出权重")

        print()
        print("⑦ 推 20367 字节：stMemberData.stRoleId 必填（客户端 PlayerIdIsMe）")
        raw67 = push_th_member()
        ok, info = _parse_ok(raw67, [0, 1])
        print("   20367 %dB 解析 %s" % (len(raw67), info))
        if not ok:
            fails.append("20367 解析不完整: %s" % info)
        fs67, _u = parse_struct(raw67)
        top67 = fs67[0].value if fs67 and fs67[0].typ == T_SBEG else fs67
        sub = [f for f in top67 if int(f.tag) == 1]
        if not sub or sub[0].typ != T_SBEG:
            fails.append("20367 stMemberData 不是结构")
        else:
            names = {int(f.tag) for f in sub[0].value}
            print("   stMemberData 实际 tag %s（0=stRoleId 必须存在）" % sorted(names))
            if 0 not in names:
                fails.append("20367 缺 stRoleId（req=1，客户端会 nil 索引）")

        print()
        print("⑧ 推 20222 字节：与 21468 同形")
        raw22 = push_week_self()
        ok, info = _parse_ok(raw22, [0, 1])
        print("   20222 %dB 解析 %s" % (len(raw22), info))
        if not ok:
            fails.append("20222 解析不完整: %s" % info)

        print()
        print("⑨ 21402 的 tag9 / tag13：类型必须是 Map，且键从 1 连续（客户端 # 取长度）")
        for tag, getter, name in ((9, week_boss_info_map, "mWeekBossInfo"),
                                  (13, two_heads_info_map, "mTwoHeadsBossData")):
            mp = getter()
            if not isinstance(mp, dict) or not mp:
                fails.append("21402 %s 没产出（应为 dict）" % name)
                continue
            keys = sorted(int(x) for x in mp)
            print("   %-18s 键 %s（必须 1..N 连续）" % (name, keys))
            if keys != list(range(1, len(keys) + 1)):
                fails.append("21402 %s 的键不是 1..N 连续: %s" % (name, keys))
            for kk, row in mp.items():
                if set(row) != {"iRefreshTime", "iCurBossHp", "iPrevBossHp"}:
                    fails.append("21402 %s[%s] 字段名不对: %s" % (name, kk, sorted(row)))
            # 当前档（最后一档）的 iRefreshTime 必须 > 0：客户端 #10 用它判解锁
            last = mp[us.key(keys[-1])] if keys else {}
            if int(last.get("iRefreshTime") or 0) <= 0:
                fails.append("21402 %s 当前档 iRefreshTime <= 0（客户端认为未解锁）" % name)
        full = proto2.enc_wrap(21402, dict(stUnionInfo={"iUnionId": 1},
                                           stSelfUnionInfo={"iPostId": 1},
                                           **sc_init_fields()))
        ok, info = _parse_ok(full, [0, 2, 9, 13])
        print("   21402 %dB 解析 %s" % (len(full), info))
        if not ok:
            fails.append("21402 解析不完整: %s" % info)

        print()
        print("⑩ handlers 契约：dispatch 能调，pushes 幂等清账")
        gamedata.add_item(union_cfg.new_boss_base()[us.union()["weekBoss"]["progress"]]
                          ["m_Cost"]["iItemId"], 30)
        ctx = {"cs": b""}
        body, label = h_refresh(ctx)
        print("   h_refresh -> %s（%dB）" % (label, len(body)))
        if not isinstance(body, bytes):
            fails.append("h_refresh 没返回 bytes")
        out = pushes(OP_REFRESH_CS, ctx)
        print("   pushes(21469) -> %d 条 %s" % (len(out), [o[0] for o in out]))
        if not out:
            fails.append("pushes 没产出")
        out2 = pushes(OP_REFRESH_CS, ctx)
        print("   再调一次 -> %d 条（必须 0，否则就是阶段487 的累积 bug）" % len(out2))
        if out2:
            fails.append("pushes 没清账（会累积重发）")
        for _op, _b, _lab in out:
            ok, info = _parse_ok(_b)
            if not ok:
                fails.append("%s 推送字节解析不完整: %s" % (_lab, info))
        # 一次真打 -> 推送族齐全
        ctx2 = {"cs": b""}
        cfg2 = union_cfg.new_boss_base()[us.union()["weekBoss"]["progress"]]
        if int(us.union()["weekBoss"]["damage"]) >= int(cfg2["m_UnKillHp"]):
            us.union()["weekBoss"]["damage"] = 0
            us.mark()
        res = week_boss_fight(cfg2["m_StageID"][0], [{"iBaseId": 900009, "iPower": 500}])
        ctx2["uw_fight"] = res
        out3 = pushes(OP_CONFIRM_CS, ctx2)
        ops = [int(o[0]) for o in out3]
        print("   打一刀后的推送族 %s（应含 20220/20221/20222/20224）" % ops)
        for need in (PUSH_WEEK_REFRESH, PUSH_WEEK_MEMBER, PUSH_WEEK_SELF, PUSH_WEEK_REMAIN):
            if need not in ops:
                fails.append("打一刀后没推 %d" % need)
        if pushes(OP_CONFIRM_CS, ctx2):
            fails.append("pushes(21467) 第二次没清账")

        print()
        print("⑪ 双子 Boss 打一刀 + 推送族（20366/20367/20368）")
        thc = union_cfg.two_heads_base()[cur_two_heads_id()]
        gamedata.add_item(thc["m_CostItem"][0][0], 20)
        ctx3 = {"cs": b""}
        rth = two_heads_fight(None, thc["m_StageID"], [{"iPower": 800}])
        print("   %s" % {k: rth.get(k) for k in ("ok", "damage", "hp", "crystals", "killed")})
        if not rth.get("ok"):
            fails.append("双子 Boss 打不动: %s" % rth.get("reason"))
        ctx3["uth_fight"] = rth
        out4 = pushes(OP_TH_CONFIRM_CS, ctx3)
        ops4 = [int(o[0]) for o in out4]
        print("   双子推送族 %s" % ops4)
        for need in (PUSH_TH_REFRESH, PUSH_TH_MEMBER, PUSH_TH_REMAIN):
            if need not in ops4:
                fails.append("双子打一刀后没推 %d" % need)
        if pushes(OP_TH_CONFIRM_CS, ctx3):
            fails.append("pushes(21485) 第二次没清账")

        print()
        print("⑫ 跨天刷新：清本轮伤害，但**不清**已用英雄（一周一次不能按天重置）")
        w = init_week_boss()
        used_before = list(w.get("usedHeroBaseId") or [])
        w["day"] = 0
        w["damage"] = 12345
        us.mark()
        changed = maybe_week_refresh()
        print("   刷新=%s damage=%s 已用英雄 %s -> %s"
              % (changed, us.union()["weekBoss"].get("damage"),
                 len(used_before), len(us.union()["weekBoss"].get("usedHeroBaseId") or [])))
        if not changed:
            fails.append("跨天没刷新")
        if int(us.union()["weekBoss"].get("damage") or 0) != 0:
            fails.append("跨天没清本档伤害")
        if len(us.union()["weekBoss"].get("usedHeroBaseId") or []) != len(used_before):
            fails.append("跨天把已用英雄清了（一周一次被降级成一天一次）")

        print()
        print("⑬ 公会周活跃奖：按 UnionWelfareBase 档位折算公会币，一周一次")
        u = us.union()
        u["weekActive"] = max(union_cfg.union_welfare_base()) if union_cfg.union_welfare_base() else 100
        u["weekActiveRewardWeek"] = 0
        us.mark()
        coin_before = gamedata.item_count(GUILD_COIN_ITEM)
        ra = week_take_active_reward()
        coin_after = gamedata.item_count(GUILD_COIN_ITEM)
        print("   %s ；公会币 %d -> %d" % (ra, coin_before, coin_after))
        if not ra.get("ok"):
            fails.append("周活跃奖领不到: %s" % ra.get("reason"))
        if coin_after <= coin_before:
            fails.append("周活跃奖没进公会币")
        if week_take_active_reward().get("ok"):
            fails.append("周活跃奖同周能领两次")

        print()
        print("⑭ 21474 / 21478 / 21490 应答字节自洽")
        for op_need, raw, name in (
                ((0, 1), sc_world_rank(week_world_rank()), "21474"),
                ((0, 1, 2), sc_active_rank(week_active_rank()), "21478"),
                ((0,), sc_th_world_rank(two_heads_world_rank()), "21492")):
            ok, info = _parse_ok(raw, op_need)
            print("   %s %dB 解析 %s" % (name, len(raw), info))
            if not ok:
                fails.append("%s 解析不完整: %s" % (name, info))
        raw72 = sc_get_reward({"bossId": 1, "items": [(40085, 1)], "killItems": [(1, 50)]})
        ok, info = _parse_ok(raw72, [0, 1, 2])
        print("   21472 %dB 解析 %s" % (len(raw72), info))
        if not ok:
            fails.append("21472 解析不完整: %s" % info)
        raw90 = sc_th_get_reward({"bossId": 1, "items": [(9401, 1)], "additional": [(18015, 15)]})
        ok, info = _parse_ok(raw90, [0, 1])
        print("   21490 %dB 解析 %s" % (len(raw90), info))
        if not ok:
            fails.append("21490 解析不完整: %s" % info)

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
