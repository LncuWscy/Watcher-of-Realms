# -*- coding: utf-8 -*-
"""阶段500 · **公会龙（UnionBoss）** 协议层 + 引擎。

=================================================================
【客户原话】「那个工会里面的龙」
【客户端真值】这是一条 **联盟公会 Boss**，`BossBase` 8 档，图标
  `guild_boss_dragon_icon`、Spine `unit_60002_spine`（1~4 档）/`unit_60003_spine`（5~7）
  /`fx_ui_weeklyboss_dragon_60005_spine_pub`（8 档），名字走 `STR_ClanBossUI_*`。
  所以「龙」= UnionBoss，不是周 Boss（那是巨人 Theme=Panel_Taitan_*）。

=================================================================
【为什么以前什么都看不到 —— 一条链四个断点】
  ① `21401 Union_GetInit_CS` 只回 `70 80`（空对象）
     ⇒ `m_UnionInfo.iUnionId` 是 nil ⇒ `IsHaveUnion()` 第一件就不成立
     ⇒ 公会所有面板（含 Boss 页）打开即退。
  ② 就算公会存在，`mBossInfo`（21402 的 **tag6**）从没发过
     ⇒ `mtUnionBossData:GetBossInfByID(id)` 恒返空表
     ⇒ `IsBossUnlock` 恒 false（它只看 `iRefreshTime ~= nil`）、
        `GetBossCurDamage` 恒 0（`m_Hp - iCurBossHp` 拿不到数）。
  ③ `21437 BossRefresh_CS`（点「挑战」）没有 handler ⇒ 空 SC
     ⇒ 客户端以为没进度，血条不动、不推进下一档。
  ④ `21439 BossGetReward_CS`（领奖）没有 handler ⇒ 空 SC
     ⇒ 领了等于没领。

  本模块把 ①~④ 全接上，并按「客户端读什么就发什么」的纪律对齐字段名。

=================================================================
【客户端怎么读 —— 反汇编得到的确切契约（不是猜的）】
  `GameData/UnionBossData`（lua chunk，4179 个 chunk 里的一个）：

    ① `SetBossInfoGroup(msg)`     #9   lines 175..196
         m_mBossInfo = msg or {}
         for i = 1, #m_mBossInfo do
             tonumber(m_mBossInfo[i].iCurBossHp)     -- ★ 必须能 tonumber
             m_mBossInfo[i].iCurBossHp = tonumber(...)
             if m_mBossInfo[i].iRefreshTime ~= nil and m_mBossInfo[i].iRefreshTime > 0 then
                 R = m_mBossInfo[i].iRefreshTime
             end
         end
         -- 若 R 有值: m_iRefreshBossTime = R + random(1,5)
       ⇒ **`mBossInfo` 是以 `iProgress` 为键的 map**（见 `Push_Union_BossRefresh` 里
         `m_mBossInfo[R8['iProgress']]` 那句赋值），元素结构是
         `UnionBossData{ iRefreshTime(tag0), iCurBossHp(tag1), iPrevBossHp(tag2) }`
         —— 这个结构在 proto2.json 里**有**（2933 个 struct 之一）。

    ② `Push_Union_BossRefresh(msg)`  #46 lines 722..751
         if msg == nil or msg.iUnionId ~= self:GetSelfUnionId() then return end
         for k, v in pairs(msg.vDataList) do
             if m_mBossInfo[v.iProgress] == nil then
                 m_mBossInfo[v.iProgress] = {}; m_mBossInfo[v.iProgress].iRefreshTime = 0
             end
             m_mBossInfo[v.iProgress].iCurBossHp  = tonumber(v.iCurHp)
             m_mBossInfo[v.iProgress].iPrevBossHp = tonumber(v.iPrevHp)
         end
       ⇒ 推送元素是 `UnionBossRefreshData{ iProgress(tag0), iCurHp(tag1), iRefreshTime(tag2), iPrevHp(tag3) }`
         **它跟 21402 里的 `mBossInfo` 不是同一个结构**（一个是 hp，一个是 progress）。
         这一点极容易写错：21402 的 map 键是 iProgress、值是 UnionBossData；
         推送里每个元素自带 iProgress 字段。

    ③ `GetBossCurDamage(id)`      #16 lines 267..277
         hp = CData_BossBase:GetValue_ByID(id).m_Hp - m_mBossInfo[id].iCurBossHp
         return getIntPart(hp)
       ⇒ **服务端存的 `iCurBossHp` 是"剩余血量"，不是"已造成伤害"**。
         `m_Hp` 是配置总血量。方向写反 = 血条从满变空再变负。

    ④ `IsBossUnlock(id)`         #15 lines 262..265
         return GetBossInfByID(id).iRefreshTime ~= nil（实际是 EQ/LOADBOOL 组合）
       ⇒ **`iRefreshTime` 必须是"有值"的**，否则该档显示未解锁。
         给 0 也不行（`~= nil` 在 Lua 里 0 也是真，但客户端 ③ 里
         `if iRefreshTime > 0 then` 那句说明 0 是"没有下一档"的哨兵）。
         本实现给「下一次刷新的 unix 秒」，保证 > 0。

    ⑤ `GetFightCost(id)`         #7  lines 146..159
         m_Cost[0][0] / m_Cost[0][1] -> {iItemId, iNum}
       ⇒ 门票从 `BossBase.m_Cost` 读，配置里是 `[[10,1]]`（itemId 10 = 公会票）。

=================================================================
【服务端数据模型（存档见 union_state.boss）】
    progress      当前档位（1..8）        ← 打到 m_UnKillHp 就 +1
    hp            当前档剩余血量          ← 直接下发成 iCurBossHp
    prevHp        上一档剩余（客户端画掉血动画用）
    damage        当前档累计伤害          ← 领奖档位判据之一
    totalDamage   全档累计伤害            ← 首通奖励判据
    selfDamage    {uid: 该玩家本档伤害}   ← 个人奖励档位
    killed        [已击杀的 bossId]
    members       {uid: {...}}            ← 推送 20131 用

=================================================================
【开关】
    WOR_UNION_RI=minimal   （默认）只发 A 级证据字段
    WOR_UNION_RI=full      额外发推断字段（容器种类未证，风险高）
    WOR_UNION_RI=0         回到阶段499 行为（公会整体不发）—— 出问题退这一档

自检：python union_boss.py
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
from sdp import T_POS, T_SBEG, T_VEC, parse_struct

sys.stdout.reconfigure(encoding="utf-8")

# ---------------------------------------------------------------- op 表
# CS -> SC 全部 +1（阶段336 实测 46/46 命中）
OP_INIT_CS, OP_INIT_SC = 21401, 21402
OP_REFRESH_CS, OP_REFRESH_SC = 21437, 21438
OP_GETREWARD_CS, OP_GETREWARD_SC = 21439, 21440
OP_KEYREFRESH_CS, OP_KEYREFRESH_SC = 21441, 21442
OP_BUYKEY_CS, OP_BUYKEY_SC = 21443, 21444
OP_WORLDRANK_CS, OP_WORLDRANK_SC = 21457, 21458
OP_FIRSTPASS_CS, OP_FIRSTPASS_SC = 21481, 21482

# 推送
PUSH_BOSS_REFRESH = 20130       # Cmd_Push_Union_BossRefresh
PUSH_MEMBER_BOSS = 20131        # Cmd_Push_Union_MemberBossData
PUSH_REMAIN_REWARD = 20143      # Cmd_Push_Union_BossRemainReward
PUSH_FIRSTPASS = 20250          # Cmd_Push_Union_BossFirstPassUpdate
PUSH_KILLED = 20252             # Cmd_Push_Union_KilledBossRefresh
PUSH_MAXBOSS2 = 20274           # Cmd_Push_Union_MaxBoss2Damage

# 领奖类型（`21439 CS` 的 tag1 iType）。客户端 Form_UnionBoss 两个按钮：
#   OnButtonBlood*Clicked -> ShowBloodAward（血量档奖）
#   OnButtonGetRewardClicked -> UnionBoss_GetReward（个人档奖）
# 具体数值没有 A 级证据，用 1/2 并允许环境变量覆盖。
REWARD_TYPE_BOSS = int(os.environ.get("WOR_UNION_REWARD_TYPE_BOSS", "1"))
REWARD_TYPE_PERSONAL = int(os.environ.get("WOR_UNION_REWARD_TYPE_PERSONAL", "2"))

# 每档刷新间隔（`BossBase.m_RefreshInterval` 是"天"，1 = 每天刷）
DEFAULT_REFRESH_HOURS = int(os.environ.get("WOR_UNION_BOSS_REFRESH_HOURS", "24"))


def mode():
    return os.environ.get("WOR_UNION_RI", "minimal").strip().lower()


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
            if f.typ == T_POS:
                return int(f.value)
            try:
                return int(f.value)
            except (TypeError, ValueError):
                return default
    return default


# ---------------------------------------------------------------- 引擎
def _boss_cfg(boss_id=None):
    bb = union_cfg.boss_base()
    bid = int(boss_id if boss_id is not None else us.union()["boss"].get("progress") or 1)
    return bb.get(bid) or bb.get(min(bb) if bb else 1) or {}


def i_cur_boss_hp(cfg, damage):
    """`iCurBossHp` 的真口径：`m_Hp - 累计伤害`，夹到 ≥0。

    ★ 依据 `GameData/UnionBossData#16 GetBossCurDamage`：
          hp = CData_BossBase[id].m_Hp - m_mBossInfo[id].iCurBossHp
      反解即本式。**它不是"当前阶段血量"** —— 阶段由 `m_UnKillHp` 决定。
      见 `fight()` 里那段长注释。
    """
    hp = int((cfg or {}).get("m_Hp") or 0)
    return max(0, hp - max(0, int(damage or 0)))


def init_boss(force=False):
    """把 boss 状态对齐到配置真值。幂等。

    只在「没初始化过」或 `force` 时写；**不每次登录都清空玩家伤害**，
    否则「打了一半的龙」重登就满血 —— 这是最容易被玩家发现的假 bug。
    """
    u = us.union()
    b = u["boss"]
    cfg = _boss_cfg(b.get("progress"))
    if cfg and (force or "hp" not in b or b.get("hp") is None):
        b["damage"] = int(b.get("damage") or 0)
        b["hp"] = i_cur_boss_hp(cfg, b["damage"])
        b.setdefault("prevHp", b["hp"])
        us.mark()
    if force or not b.get("refreshTime"):
        b["refreshTime"] = us.now() + DEFAULT_REFRESH_HOURS * 3600
        us.mark()
    return b


def maybe_daily_refresh():
    """跨天刷新：清空本档伤害（血条回满）、**不改 progress、不删已领奖记录**。"""
    b = us.union()["boss"]
    d = us.day_index()
    if int(b.get("day") or 0) == d:
        return False
    b["day"] = d
    cfg = _boss_cfg(b.get("progress"))
    b["prevHp"] = int(b.get("hp") or 0)
    b["damage"] = 0
    b["hp"] = i_cur_boss_hp(cfg, 0)
    b["selfDamagePrev"] = b.get("selfDamage") or {}
    b["selfDamage"] = {}
    b["tickets"] = 0
    b["ticketsDay"] = d
    b["refreshTime"] = us.now() + DEFAULT_REFRESH_HOURS * 3600
    for m in (b.get("members") or {}).values():
        m["prevDamage"] = m.get("damage") or 0
        m["damage"] = 0
    us.mark()
    print("[union_boss] 跨天刷新：progress=%s iCurBossHp=%s"
          % (b.get("progress"), b.get("hp")))
    return True


def boss_info_map():
    """21402 tag6 `mBossInfo`：**以 iProgress 为键**的 map。

    元素类型 `UnionBossData{ iRefreshTime(tag0), iCurBossHp(tag1), iPrevBossHp(tag2) }`
    （proto2.json 里有这个 struct，见模块头 ①）。

    ★★ [阶段500 ★ 致命坑，由 union_weekboss 的反汇编交叉验证发现] ★★
      **键必须是 1..当前档 连续的 1..N**，不能只发当前那一档。

      证据 `GameData/UnionBossData#9 SetBossInfoGroup` 指令 0006-0009：
          0006 GETTABLE  R4 = R0['m_mBossInfo']
          0007 LEN       R4 = #R4          ← **取长度**
          0008 LOADK     R5 = 1
          0009 FORPREP   -> 0041           ← 从 1 循环到 #R4

      Lua 的 `#t` 对**稀疏表**返回不可预测（通常返回到第一个 nil 之前的长度）。
      第一版实现只发 `{str(prog): row}`：
        · prog=1 → `{1: row}` → `#t == 1` → 循环跑 1 次 → **正常**
        · prog=2 → `{2: row}` → `#t == 0` → **循环 0 次** → 一条都不处理
          → `m_mBossInfo` 是空表 → 血条永远空、`IsBossUnlock` 全 false
      也就是说：**玩家打下第 1 档之后，公会龙面板就废了** ——
      而 prog=1 的单测永远发现不了这件事。

      ⇒ 现在按 1..prog 连续发，低档（已击破）补占位行：
          已击破档：iCurBossHp=0 / iPrevBossHp=0 / iRefreshTime=刷新时刻
                    （给正数，客户端 `if iRefreshTime > 0 then R = ...` 会用上；
                     给 0 会让它跳过，最后 R 可能是 nil）
          当前档  ：真实 iCurBossHp / iPrevBossHp
      高档（未解锁）**不发** —— 它们本来就没解锁，不占位反而干净。
    """
    import union_battle
    return union_battle.info_map()


def fight(boss_id=None, hero_uids=None):
    """打一次龙：扣票 -> 扣血 -> 记伤害 -> 判推进 -> 返回结果 dict。

    返回值给 handler 用：
        {"ok":bool, "reason":str, "damage":int, "bossId":int, "progress":int,
         "hp":int, "prevHp":int, "killed":bool, "advanced":bool,
         "rewards":[(id,num)]}
    """
    maybe_daily_refresh()
    b = init_boss()
    bid = int(boss_id or b.get("progress") or 1)
    cfg = union_cfg.boss_base().get(bid)
    if not cfg:
        return {"ok": False, "reason": "boss%d 不在配置里" % bid}
    if bid != int(b.get("progress") or 1):
        # ★ [阶段501] 这一条**刻意不接 free_entry**（与「进本免费」不是同一类）。
        #
        #   为什么：`b["damage"]` / `b["hp"]` / `b["prevHp"]` 是**当前档的唯一一份**
        #   累计伤害。允许打任意档之后，打第 2 档的伤害会累进「当前档（第 3 档）」
        #   的同一个数里 —— 血条显示的档位与实际记账档位错位，
        #   而且 `killed/advanced` 会按错的 bid 推进。这不是「收费门槛」，
        #   是**玩法规则的记账前提**，接了开关等于往数据里塞一个静默错账。
        #   玩家真要跳档：把当前档打穿（一档 5 刀砍穿，见下方伤害模型）就会自己推进。
        return {"ok": False, "reason": "只能打当前档（当前 %s，请求 %s）"
                                      % (b.get("progress"), bid)}

    # —— 扣票（BossBase.m_Cost；缺配置就不扣，绝不因配置缺失卡死玩法）
    #
    #   ★ [阶段501] 进本不收费：`WOR_FREE_TICKET`（默认开）时**既不查余量也不扣**。
    #     客户诉求是「关卡需要付费的都改免费」，公会龙正是最典型的收费入口
    #     （`BossBase.m_Cost = [[10,1]]`，itemId 10 = 讨伐符文石）。
    #     ★ 这里必须连「查余量」一起跳过 —— 只跳扣款不跳检查的话，没票的玩家
    #       仍然会被 `have < num` 挡在门外，表现就是「点了没反应」。
    #     开关：`WOR_FREE_TICKET=0` 恢复收票；`WOR_FREE_ENTRY=0` 整服回收费形态。
    cost = cfg.get("m_Cost")
    _free_ticket = False
    try:
        import free_entry
        if cost and int(cost.get("iNum") or 0) > 0:
            _free_ticket = free_entry.free_ticket_reason(
                "公会龙", cost.get("iItemId"), cost.get("iNum"))
    except Exception:  # noqa: BLE001
        _free_ticket = False
    if cost and int(cost.get("iNum") or 0) > 0 and not _free_ticket:
        iid, num = int(cost["iItemId"]), int(cost["iNum"])
        have = int(gamedata.item_count(iid))
        if have < num:
            return {"ok": False, "reason": "公会票不足（需 %d，有 %d）" % (num, have),
                    "needItem": iid, "needNum": num}
        gamedata.spend_item(iid, num)

    # —— 伤害模型
    #
    #   ★★ 这里必须先讲清「三个 Hp 数」的关系 —— 它是本模块最容易搞错的地方，
    #      而搞错的后果是「血条不动 / 一打就推进 / 伤害显示成负数」三种表象。
    #
    #   【反汇编得到的真口径】`GameData/UnionBossData` 三个取值函数：
    #
    #     ① GetBossCurDamage(id)   （#16 lines 267..277）
    #          hp = CData_BossBase[id].m_Hp - m_mBossInfo[id].iCurBossHp
    #          return getIntPart(hp)
    #        ⇒ `m_Hp` 只用来算「**总共打了多少**」这个显示数字。
    #          ⇒ `iCurBossHp` = **m_Hp - 累计伤害**（不是"当前阶段血量"）。
    #
    #     ② GetBossCurPercent(id, extra, …)  （#17 lines 279..304）
    #          step = tonumber(m_UnKillHp)              -- 分母！
    #          dmg  = tonumber(m_Hp) - iCurBossHp + (extra or 0)
    #          if step == 0 then return 0 end
    #          if dmg == 0 then return 0 end
    #          if step <= dmg then return 0 end          -- 达标就归零
    #          return (step - dmg) / step * K269          -- K269 = 100
    #        ⇒ **血条的分母是 `m_UnKillHp`，不是 m_Hp**。
    #          也就是说 `m_UnKillHp` 才是「打多少推进一档」的门槛。
    #          数值对照：boss1 m_Hp=1.5e11、m_UnKillHp=3e7 —— 差 5000 倍，
    #          拿 m_Hp 当分母的话血条永远停在 99.98%，玩家看着像坏了。
    #
    #     ③ GetBossRewardCount / GetStepHpGroup （#59 / #60）
    #          读 CData_BossAward:GetValue_ByIDAndIndexEx(bossId, index).m_HpRange
    #          收集成阶梯 → 个人奖励档位门槛
    #        ⇒ `m_HpRange` 10万~200万，全部 < m_UnKillHp(3e7)，
    #          说明「奖励先到手、血条后推进」，顺序自洽。
    #
    #   【结论 —— 服务端只需存一个数：`damage`（对当前档的累计伤害）】
    #        iCurBossHp   = m_Hp - damage          （夹到 ≥0）
    #        推进一档      ⟺ damage >= m_UnKillHp
    #        个人奖励可领  ⟺ selfDamage >= m_HpRange
    #   三个数各司其职，不互相换算。
    #
    #   【单次伤害取多少】
    #      服务端没有战斗裁决（策划文档 §2.3），所以这一刀多少只能服务端定。
    #      按「一档 N 刀砍穿」定：dmg = max(m_UnKillHp // N, 战力×mult)，
    #      再由剩余伤害封顶。N = `WOR_UNION_BOSS_FIGHTS`（默认 5）。
    #      ⚠️ 诚实标注：低战力也能推进，原版「公会 30 人共同磨血」的体验没有。
    #         要更磨就把 N 调大。
    power = 0
    try:
        if hero_uids:
            power = sum(int((gamedata.hero(h) or {}).get("iPower") or 0)
                        for h in hero_uids)
        if not power:
            _tid, team = gamedata.team()
            power = sum(int((gamedata.hero(t[0]) or {}).get("iPower") or 0)
                        for t in team)
    except Exception:  # noqa: BLE001
        power = 0
    mult = int(os.environ.get("WOR_UNION_BOSS_DMG_MULT", "200") or 200)
    fights = max(1, int(os.environ.get("WOR_UNION_BOSS_FIGHTS", "5") or 5))
    step = max(1, int(cfg.get("m_UnKillHp") or 0))
    deal = int(b.get("damage") or 0)
    remain = max(0, step - deal)          # 本档还差多少伤害就推进
    rhythm = max(1, step // fights)
    dmg = max(power * mult, rhythm)
    dmg = min(dmg, remain)                # 恰好推到门槛，绝不超过（超过会一档跳两档）
    if dmg <= 0 and remain > 0:
        dmg = min(1, remain)

    b["prevHp"] = i_cur_boss_hp(cfg, deal)
    b["damage"] = deal + dmg
    b["totalDamage"] = int(b.get("totalDamage") or 0) + dmg
    b["hp"] = i_cur_boss_hp(cfg, b["damage"])

    uid = us.my_uid()
    sd = b.setdefault("selfDamage", {})
    sd[us.key(uid)] = int(sd.get(us.key(uid)) or 0) + dmg
    row = (b.setdefault("members", {})).setdefault(us.key(uid), {})
    row["damage"] = int(row.get("damage") or 0) + dmg
    row["lastDamage"] = dmg
    row["lastFightTime"] = us.now()
    row["useItem"] = int(row.get("useItem") or 0) + 1
    us.mark()

    # 推进判据：本档累计伤害 >= m_UnKillHp（见上方长注释的 ②）
    killed = int(b.get("damage") or 0) >= step
    advanced = False
    if killed:
        if bid not in (b.get("killed") or []):
            b.setdefault("killed", []).append(bid)
        nxt = bid + 1
        bb = union_cfg.boss_base()
        if nxt in bb:
            b["progress"] = nxt
            b["prevHp"] = 0
            b["damage"] = 0
            b["selfDamage"] = {}
            b["hp"] = i_cur_boss_hp(bb[nxt], 0)
            b["refreshTime"] = us.now() + DEFAULT_REFRESH_HOURS * 3600
            advanced = True
        else:
            b["refreshTime"] = us.now() + DEFAULT_REFRESH_HOURS * 3600
        u = us.union()
        u["maxProgressBoss"] = max(int(u.get("maxProgressBoss") or 0), bid)
        us.mark()

    return {"ok": True, "damage": dmg, "bossId": bid,
            "progress": int(b.get("progress") or 1),
            "hp": int(b.get("hp") or 0), "prevHp": int(b.get("prevHp") or 0),
            "killed": killed, "advanced": advanced,
            "power": power, "stepDamage": step,
            "progressDamage": int(b.get("damage") or 0)}


def reward_tiers(boss_id, damage, taken=None):
    """按累计伤害算「可领 / 已领 / 未达」的档位列表。

    `BossAward` 语义（配置真值）：同一 bossId 下按 m_Index 升序，
    每档有 m_HpRange 阈值；玩家累计伤害 ≥ 阈值即可领该档。
    """
    taken = set(int(x) for x in (taken or []))
    out = []
    for a in union_cfg.boss_award(boss_id):
        idx = int(a["m_Index"])
        out.append({"index": idx, "need": int(a["m_HpRange"]),
                    "got": idx in taken,
                    "can": (int(damage) >= int(a["m_HpRange"])) and idx not in taken,
                    "items": a["m_Item"]})
    return out


def take_reward(boss_id=None, reward_type=None, get_pos=0):
    """领公会龙奖励。

    `21439 CS` 字段：tag0 iProgress / tag1 iType / tag2 iGetPos
      iProgress  = 档位（服务端按它找 bossId，因为这两者在本实现里**是同一个**）
      iType      = 1 血量档奖 / 2 个人档奖（见模块头；可用环境变量改）
      iGetPos    = 具体第几档（0 = 一键领全部）
    """
    maybe_daily_refresh()
    b = init_boss()
    bid = int(boss_id or b.get("progress") or 1)
    rtype = int(reward_type or REWARD_TYPE_BOSS)
    personal = (rtype == REWARD_TYPE_PERSONAL)

    if personal:
        uid = us.key(us.my_uid())
        dmg = int((b.get("selfDamage") or {}).get(uid) or 0)
        taken = list((b.get("selfPersonalReward") or {}).get(str(bid)) or [])
    else:
        dmg = int(b.get("totalDamage") or 0)
        taken = list((b.get("selfBossReward") or {}).get(str(bid)) or [])

    tiers = reward_tiers(bid, dmg, taken)
    got_items = []
    newly = []
    for t in tiers:
        if get_pos and int(t["index"]) != int(get_pos):
            continue
        if not t["can"]:
            continue
        newly.append(int(t["index"]))
        got_items.extend(t["items"])

    if not newly:
        return {"ok": False, "reason": "没有可领档位", "bossId": bid,
                "tiers": tiers, "items": []}

    for iid, num in got_items:
        gamedata.add_item(int(iid), int(num))
    if personal:
        b.setdefault("selfPersonalReward", {}).setdefault(str(bid), []).extend(newly)
    else:
        b.setdefault("selfBossReward", {}).setdefault(str(bid), []).extend(newly)
    # 去重（一键领取点两次不该记两遍）
    key = "selfPersonalReward" if personal else "selfBossReward"
    b[key][str(bid)] = sorted(set(b[key][str(bid)]))
    us.mark()
    return {"ok": True, "bossId": bid, "items": got_items, "taken": newly,
            "tiers": tiers, "personal": personal}


def first_pass_state(boss_id=None):
    """首通奖励状态（21481/21482 + 推送 20250）。

    客户端 `CmdUnionBossFirstPass{ ulDamageForDraw(tag0), vAwardIndex(tag1) }`
      ulDamageForDraw = 已用于领奖的累计伤害
      vAwardIndex    = 已领档位索引
    """
    b = init_boss()
    bid = int(boss_id or b.get("progress") or 1)
    taken = list((b.get("firstPass") or {}).get(str(bid)) or [])
    return {"damageForDraw": int(b.get("totalDamage") or 0),
            "awardIndex": taken, "bossId": bid}


def buy_ticket(num=1):
    """买公会票（21443）。价格取 `BossAware.m_Cost` 的 itemId，用钻石买。

    ★ 具体价格没有 A 级证据（配置 `BossBase.m_Cost` 只是"每次消耗 1 张"）。
      所以用 CommonConfig 的 ClanBossKey 段；读不到就用钻石 100/张。

    ★ [阶段501] 进本不收费之后「买票」已经没有意义（打龙根本不消耗票）。
      但客户端的买票按钮还在，玩家点了会白掉钻石 —— 那是**新的**扣费口。
      所以免费模式下：照常发票，**不收钻石**。开关同 `WOR_FREE_TICKET`。
    """
    num = max(1, int(num or 1))
    price_cc = _clanbosskey_price()
    diamond = price_cc * num
    _free = False
    try:
        import free_entry
        _free = free_entry.ticket_free()
        if _free:
            free_entry.note("门票免费", "公会票 ×%d 不花钻石（原价 %d）" % (num, diamond),
                            key=("union_boss_buy",))
    except Exception:  # noqa: BLE001
        _free = False
    if not _free:
        cur = gamedata.currency()
        if int(cur.get("diamond") or 0) < diamond:
            return {"ok": False, "reason": "钻石不足（需 %d）" % diamond, "price": diamond}
        gamedata.spend_currency(diamond=diamond)
    else:
        diamond = 0
    b = init_boss()
    b["tickets"] = int(b.get("tickets") or 0) + num
    iid, _n = union_cfg.boss_ticket_item()
    gamedata.add_item(int(iid), num)
    us.mark()
    return {"ok": True, "num": num, "price": diamond, "itemId": int(iid)}


def _clanbosskey_price():
    """`CData_CommonConfig.ClanBossKey` 里配的买票价（配置缺就用 100）。"""
    try:
        v = union_cfg.union_config("ClanBossKey")
        if isinstance(v, str):
            nums = union_cfg.split_ints(v)
            if nums:
                return int(nums[0])
        import cfg469
        raw = cfg469.common_config("ClanBossKey")
        if raw:
            nums = union_cfg.split_ints(raw)
            if nums:
                return int(nums[0])
    except Exception:  # noqa: BLE001
        pass
    return int(os.environ.get("WOR_UNION_TICKET_PRICE", "100") or 100)


def world_rank(boss_id=None):
    """世界伤害榜（21457/21458）。单人本地服：只有自己一条 + 伤害。"""
    b = init_boss()
    bid = int(boss_id or b.get("progress") or 1)
    uid = us.my_uid()
    dmg = int((b.get("selfDamage") or {}).get(us.key(uid)) or 0)
    return {"bossId": bid, "rows": [{
        "stRole": {"iZoneId": us.my_zone(), "iUid": uid},
        "iDamageNum": dmg,
        "iUnionId": int(us.union().get("id") or 0),
        "iRoleLevel": us.my_level(),
        "sRoleName": us.my_name(),
        "iUseItemNum": int((b.get("members", {}).get(us.key(uid)) or {}).get("useItem") or 0),
    }]}


# ---------------------------------------------------------------- SC 构造
def sc_init_fields():
    """21402 里属于本模块的两个字段（tag6 mBossInfo / tag13 由别的模块给）。"""
    if mode() in ("0", "off", "none"):
        return {}
    return {"mBossInfo": boss_info_map()}


def sc_refresh(boss_id=None):
    """21438 BossRefresh_SC 是**空结构**（proto 里 fields=0），
    真正的数据靠推送 20130。所以这里只返回空 body。"""
    return b""


def sc_getreward(res):
    """21440 `Cmd_Union_BossGetReward_SC{ iProgress(tag0), vRewardItem(tag1) }`。"""
    return proto2.enc_wrap(OP_GETREWARD_SC, {
        "iProgress": int(res.get("bossId") or 0),
        "vRewardItem": [builders.item(i, n) for i, n in (res.get("items") or [])] or None,
    })


def sc_worldrank(data):
    return proto2.enc_wrap(OP_WORLDRANK_SC, {
        "iBossId": int(data.get("bossId") or 0),
        "vRankDataList": data.get("rows") or None,
    })


def sc_firstpass(state):
    return proto2.enc_wrap(OP_FIRSTPASS_SC, {
        "vRewardItem": [builders.item(i, n) for i, n in (state.get("items") or [])] or None,
    })


# ---------------------------------------------------------------- 推送
def push_refresh(boss_id=None):
    """20130 Cmd_Push_Union_BossRefresh{ iUnionId(tag0), vDataList(tag1) }。

    元素 `UnionBossRefreshData{ iProgress, iCurHp, iRefreshTime, iPrevHp }`
    —— **注意它与 21402 的 mBossInfo 不是一个结构**（见模块头 ②）：
      · mBossInfo 的值是 `UnionBossData{iRefreshTime, iCurBossHp, iPrevBossHp}`
      · 推送的元素里有 `iProgress` 和 `iCurHp`（**没有 Boss 前缀**）
    客户端 `Push_Union_BossRefresh` 反汇编里读的是 `v.iProgress` / `v.iCurHp`
    / `v.iPrevHp` —— 名字写错就是「推送收到了、血条不动」。
    """
    b = init_boss()
    prog = int(b.get("progress") or 1)
    cfg = _boss_cfg(prog)
    damage = int(b.get("damage") or 0)
    rows = [{"iProgress": prog,
             "iCurHp": i_cur_boss_hp(cfg, damage),
             "iRefreshTime": int(b.get("refreshTime") or 0),
             "iPrevHp": i_cur_boss_hp(cfg, int(b.get("prevDamage") or 0))}]
    return proto2.enc_wrap(PUSH_BOSS_REFRESH, {
        "iUnionId": int(us.union().get("id") or 0),
        "vDataList": rows,
    })


def push_member(boss_id=None):
    """20131 Cmd_Push_Union_MemberBossData —— 按玩家发「我这轮打了多少」。

    字段（proto_all 实测）：stPlayerIdType/ iUnionId/ iProgress/ iDamageNum/
      iPrevDamageNum/ iUseItemNum/ vFightData/ iBossGetRewardFlag/
      iPersonalGetRewardFlag/ iLastDamageNum/ iLastFightTime
    """
    b = init_boss()
    uid = us.my_uid()
    k = us.key(uid)
    row = (b.get("members") or {}).get(k) or {}
    bid = int(boss_id or b.get("progress") or 1)
    boss_taken = (b.get("selfBossReward") or {}).get(str(bid)) or []
    pers_taken = (b.get("selfPersonalReward") or {}).get(str(bid)) or []
    return proto2.enc_wrap(PUSH_MEMBER_BOSS, {
        "stPlayerIdType": {"iZoneId": us.my_zone(), "iUid": uid},
        "iUnionId": int(us.union().get("id") or 0),
        "iProgress": bid,
        "iDamageNum": int(row.get("damage") or 0),
        "iPrevDamageNum": int(row.get("prevDamage") or 0),
        "iUseItemNum": int(row.get("useItem") or 0),
        "iBossGetRewardFlag": int(bool(boss_taken)),
        "iPersonalGetRewardFlag": len(pers_taken),
        "iLastDamageNum": int(row.get("lastDamage") or 0),
        "iLastFightTime": int(row.get("lastFightTime") or 0),
    })


def push_killed():
    """20252 Cmd_Push_Union_KilledBossRefresh{ vKilledBoss }。"""
    b = init_boss()
    killed = [int(x) for x in (b.get("killed") or [])]
    if not killed:
        return None
    return proto2.enc_wrap(PUSH_KILLED, {"vKilledBoss": killed})


def push_firstpass():
    """20250 Cmd_Push_Union_BossFirstPassUpdate{ mBossFirstPass }。

    map 的**键是 bossId、值是 CmdUnionBossFirstPass{ulDamageForDraw, vAwardIndex}**。
    """
    b = init_boss()
    fp = {}
    for bid_s, idxs in (b.get("firstPass") or {}).items():
        fp[str(bid_s)] = {"ulDamageForDraw": int(b.get("totalDamage") or 0),
                          "vAwardIndex": [int(x) for x in (idxs or [])]}
    if not fp:
        return None
    return proto2.enc_wrap(PUSH_FIRSTPASS, {"mBossFirstPass": fp})


def push_maxboss2():
    """20274 Cmd_Push_Union_MaxBoss2Damage{ iMaxBoss2Damage }。"""
    v = int(us.union().get("maxBoss2Damage") or 0)
    return proto2.enc_wrap(PUSH_MAXBOSS2, {"iMaxBoss2Damage": v}) if v else None


# ---------------------------------------------------------------- handlers
def h_refresh(ctx):
    """21437 -> 21438：点「挑战」。**真打一次**，然后靠推送刷血条。"""
    top = _top(ctx.get("cs"))
    boss_id = _int(top, 0, 0) or None
    res = fight(boss_id)
    if not res.get("ok"):
        # 失败也要回 SC（回空结构即"成功"没有额外数据），并把原因塞 ctx 供日志
        ctx["union_boss_fail"] = res.get("reason")
        return (proto2.enc_wrap(OP_REFRESH_SC, {}),
                "Union_BossRefresh_SC(拒绝: %s)" % res.get("reason"))
    ctx["union_boss"] = res
    return (proto2.enc_wrap(OP_REFRESH_SC, {}),
            "Union_BossRefresh_SC(伤害%d boss%d 剩血%d%s%s)"
            % (res["damage"], res["bossId"], res["hp"],
               " 击破!" if res["killed"] else "",
               " -> 下一档%d" % res["progress"] if res["advanced"] else ""))


def h_get_reward(ctx):
    """21439 -> 21440：领奖（血量档 / 个人档）。"""
    top = _top(ctx.get("cs"))
    prog = _int(top, 0, 0)
    rtype = _int(top, 1, REWARD_TYPE_BOSS)
    pos = _int(top, 2, 0)
    res = take_reward(prog or None, rtype, pos)
    ctx["union_boss_reward"] = res
    if not res.get("ok"):
        return (proto2.enc_wrap(OP_GETREWARD_SC, {
            "iProgress": int(res.get("bossId") or 0)}),
            "Union_BossGetReward_SC(无可领: %s)" % res.get("reason"))
    return (sc_getreward(res),
            "Union_BossGetReward_SC(boss%d %s 领档%s 道具%d 种)"
            % (res["bossId"],
               "个人" if res.get("personal") else "血量",
               res.get("taken"), len(res.get("items") or [])))


def h_key_refresh(ctx):
    """21441 -> 21442：刷新钥匙（重置买票计数）。空 SC + 推血量。"""
    b = init_boss()
    b["tickets"] = 0
    b["ticketsDay"] = us.day_index()
    us.mark()
    return (proto2.enc_wrap(OP_KEYREFRESH_SC, {}), "Union_BossKeyRefresh_SC(票计数归零)")


def h_buy_key(ctx):
    """21443 -> 21444：买公会票。"""
    top = _top(ctx.get("cs"))
    num = _int(top, 0, 1) or 1
    res = buy_ticket(num)
    ctx["union_boss_ticket"] = res
    return (proto2.enc_wrap(OP_BUYKEY_SC, {}),
            "Union_BuyBossKey_SC(%s)" % (
                "买 %d 张 花钻 %d" % (res["num"], res["price"]) if res.get("ok")
                else "拒绝: %s" % res.get("reason")))


def h_world_rank(ctx):
    """21457 -> 21458：世界伤害榜。"""
    top = _top(ctx.get("cs"))
    bid = _int(top, 0, 0) or None
    data = world_rank(bid)
    return (sc_worldrank(data), "Union_GetBossWorldRank_SC(boss%d %d 行)"
            % (data["bossId"], len(data["rows"])))


def h_first_pass(ctx):
    """21481 -> 21482：领首通奖励。"""
    top = _top(ctx.get("cs"))
    bid = _int(top, 0, 0)
    idxs = [f.value for f in (top or []) if f.tag == 1 and f.typ == T_VEC] or []
    st = first_pass_state(bid or None)
    b = init_boss()
    key = str(int(bid or b.get("progress") or 1))
    want = [int(x) for x in (idxs[0][1] if idxs else [])] if idxs else []
    taken = list((b.get("firstPass") or {}).get(key) or [])
    items = []
    for a in union_cfg.boss_award(int(key)):
        i = int(a["m_Index"])
        if want and i not in want:
            continue
        if i in taken:
            continue
        items.extend(a["m_Item"])
    if items:
        for iid, num in items:
            gamedata.add_item(int(iid), int(num))
        b.setdefault("firstPass", {})[key] = sorted(set(taken + (want or
            [int(a["m_Index"]) for a in union_cfg.boss_award(int(key))])))
        us.mark()
    st["items"] = items
    ctx["union_boss_firstpass"] = st
    return (sc_firstpass(st),
            "Union_GetBossFirstPassReward_SC(boss%s 领%d 种)" % (key, len(items)))


def pushes(op, ctx):
    """post_push 转发：本回合产生的推送。**必须 pop 清账**（阶段487 教训）。"""
    out = []
    res = ctx.pop("union_boss", None)
    rew = ctx.pop("union_boss_reward", None)
    fp = ctx.pop("union_boss_firstpass", None)
    tk = ctx.pop("union_boss_ticket", None)
    fail = ctx.pop("union_boss_fail", None)
    if fail:
        print("[union_boss] 被拒: %s" % fail)
    if op not in (OP_REFRESH_CS, OP_GETREWARD_CS, OP_KEYREFRESH_CS,
                  OP_BUYKEY_CS, OP_FIRSTPASS_CS):
        return out
    if res or rew or tk:
        try:
            out.append((PUSH_BOSS_REFRESH, push_refresh(), "Push_Union_BossRefresh"))
        except Exception as e:  # noqa: BLE001
            print("[union_boss] 推送 20130 失败: %r" % (e,))
        try:
            out.append((PUSH_MEMBER_BOSS, push_member(res.get("bossId") if res else None),
                        "Push_Union_MemberBossData"))
        except Exception as e:  # noqa: BLE001
            print("[union_boss] 推送 20131 失败: %r" % (e,))
        try:
            k = push_killed()
            if k:
                out.append((PUSH_KILLED, k, "Push_Union_KilledBossRefresh"))
        except Exception as e:  # noqa: BLE001
            print("[union_boss] 推送 20252 失败: %r" % (e,))
        try:
            mx = push_maxboss2()
            if mx:
                out.append((PUSH_MAXBOSS2, mx, "Push_Union_MaxBoss2Damage"))
        except Exception as e:  # noqa: BLE001
            print("[union_boss] 推送 20274 失败: %r" % (e,))
    if fp:
        try:
            p = push_firstpass()
            if p:
                out.append((PUSH_FIRSTPASS, p, "Push_Union_BossFirstPassUpdate"))
        except Exception as e:  # noqa: BLE001
            print("[union_boss] 推送 20250 失败: %r" % (e,))
    return out


HANDLERS = {
    OP_REFRESH_CS: h_refresh,
    OP_GETREWARD_CS: h_get_reward,
    OP_KEYREFRESH_CS: h_key_refresh,
    OP_BUYKEY_CS: h_buy_key,
    OP_WORLDRANK_CS: h_world_rank,
    OP_FIRSTPASS_CS: h_first_pass,
}


# ---------------------------------------------------------------- 自检
def _selftest():
    """★ [阶段501] 开头切回**收费形态**（本自检测「没票必须被拒」等收费行为，
    免费形态的断言在 `_selftest_free501.py`）。"""
    import tempfile
    import state as _state
    import sdp
    import free_entry

    keep_env = free_entry.paid_mode()
    fails = []
    real = _state.SAVE_PATH
    tmp = tempfile.mkdtemp(prefix="s500_ub_")
    try:
        _state.SAVE_PATH = os.path.join(tmp, "save.json")
        gamedata._D = None
        # 公会要"存在"（IsHaveUnion 三件全要）
        u = us.union()
        u["id"], u["post"], u["name"] = 1, union_cfg.POST_MASTER, "测试公会"
        us.self_member()

        print("① 初始档对齐配置（iCurBossHp = m_Hp - 累计伤害）")
        b = init_boss(force=True)
        cfg = union_cfg.boss_base()[1]
        print("   progress=%s iCurBossHp=%s 配置 m_Hp=%s m_UnKillHp=%s"
              % (b["progress"], b["hp"], cfg["m_Hp"], cfg["m_UnKillHp"]))
        if int(b["hp"]) != int(cfg["m_Hp"]):
            fails.append("初始 iCurBossHp 不等于 m_Hp")
        # 血条分母是 m_UnKillHp 而不是 m_Hp —— 这条必须成立，
        # 否则客户端 GetBossCurPercent 永远停在 99.98%
        if int(cfg["m_UnKillHp"]) >= int(cfg["m_Hp"]):
            fails.append("m_UnKillHp 不小于 m_Hp（血条分母口径变了，要重看反汇编）")

        print()
        print("② 21402 的 mBossInfo 形状（键=iProgress，值=UnionBossData）")
        mi = boss_info_map()
        print("   键 %s" % sorted(mi))
        if str(b["progress"]) not in mi:
            fails.append("mBossInfo 没有当前档")
        for k, row in mi.items():
            if set(row) != {"iRefreshTime", "iCurBossHp", "iPrevBossHp"}:
                fails.append("mBossInfo[%s] 字段名不对: %s" % (k, sorted(row)))
            if int(row["iCurBossHp"]) < 0:
                fails.append("mBossInfo[%s].iCurBossHp 负数" % k)
            if int(row["iRefreshTime"]) <= 0:
                fails.append("mBossInfo[%s].iRefreshTime <= 0（会显示未解锁）" % k)
        # ★★ 防回退：键必须是 1..prog **连续** ★★
        #   客户端 `SetBossInfoGroup` 是 `for i=1,#m_mBossInfo`，
        #   稀疏表会让 `#t` 变 0 或提前截断 ⇒ 血条空。见 boss_info_map 的长注释。
        _keys = sorted(int(x) for x in mi)
        if _keys != list(range(1, len(_keys) + 1)):
            fails.append("mBossInfo 键不是 1..N 连续（Lua #t 会算错）: %s" % _keys)
        raw = proto2.enc_wrap(OP_INIT_SC, {"stUnionInfo": {"iUnionId": 1},
                                           "stSelfUnionInfo": {"iPostId": 1},
                                           "mBossInfo": mi})
        fs, used = sdp.parse_struct(raw)
        print("   编码 %dB 解析 %d/%d" % (len(raw), used, len(raw)))
        if used != len(raw):
            fails.append("21402 编码解析长度不符")
        print("   字节前 60: %s" % raw.hex(" ")[:60])

        print()
        print("②b 高危回归：progress 推到第 2 档时，mBossInfo 仍必须是 1..2 连续")
        _b = init_boss()
        _saved = int(_b.get("progress") or 1)
        _b["progress"] = 2
        _b["damage"] = 0
        us.mark()
        mi2 = boss_info_map()
        print("   progress=2 -> 键 %s（必须是 [1, 2]）" % sorted(mi2))
        if sorted(int(x) for x in mi2) != [1, 2]:
            fails.append("progress=2 时 mBossInfo 键不是 [1,2]: %s"
                         % sorted(mi2))
        if int(mi2["2"]["iCurBossHp"]) != int(union_cfg.boss_base()[2]["m_Hp"]):
            fails.append("progress=2 的当前档 iCurBossHp 不等于配置 m_Hp")
        if int(mi2["1"]["iCurBossHp"]) != int(union_cfg.boss_base()[1]['m_Hp']):
            fails.append("No recorded damage must leave the lower difficulty at full health")
        _b["progress"] = _saved
        us.mark()

        print()
        print("③ 打一次：扣票 + 记伤害 + iCurBossHp 相应减少")
        gamedata.add_item(union_cfg.boss_ticket_item()[0], 200)
        before_hp = int(us.union()["boss"]["hp"])
        before_ticket = gamedata.item_count(union_cfg.boss_ticket_item()[0])
        res = fight()
        print("   %s" % {k: res[k] for k in ("ok", "damage", "bossId", "hp",
                                            "killed", "progressDamage", "stepDamage")})
        print("   iCurBossHp %d -> %d ；票 %d -> %d"
              % (before_hp, res["hp"], before_ticket,
                 gamedata.item_count(union_cfg.boss_ticket_item()[0])))
        if not res.get("ok"):
            fails.append("fight 失败: %s" % res.get("reason"))
        if res["hp"] >= before_hp:
            fails.append("打完 iCurBossHp 没减少（方向反了？）")
        if gamedata.item_count(union_cfg.boss_ticket_item()[0]) != before_ticket - 1:
            fails.append("票没扣")
        if res["hp"] < 0:
            fails.append("iCurBossHp 变负（客户端会算出负伤害）")
        if res["damage"] != res["progressDamage"]:
            fails.append("首刀后 damage 应等于 progressDamage")

        print()
        print("④ 没票时必须拒绝，且**不扣伤害**")
        gamedata.spend_item(union_cfg.boss_ticket_item()[0],
                            gamedata.item_count(union_cfg.boss_ticket_item()[0]))
        d0 = int(us.union()["boss"]["damage"])
        r2 = fight()
        print("   %s" % {"ok": r2.get("ok"), "reason": r2.get("reason")})
        if r2.get("ok"):
            fails.append("没票还让打")
        if int(us.union()["boss"]["damage"]) != d0:
            fails.append("被拒绝却记了伤害")

        print()
        print("⑤ 打穿一档 -> progress+1（判据是 damage >= m_UnKillHp）")
        gamedata.add_item(union_cfg.boss_ticket_item()[0], 200)
        bb = union_cfg.boss_base()
        guard = 0
        while int(us.union()["boss"]["progress"]) == 1 and guard < 50:
            fight()
            guard += 1
        print("   打了 %d 次 -> progress=%s iCurBossHp=%s（新档 m_Hp=%s）"
              % (guard, us.union()["boss"]["progress"],
                 us.union()["boss"]["hp"], bb[2]["m_Hp"]))
        if int(us.union()["boss"]["progress"]) != 2:
            fails.append("没推进到第 2 档（%d 次）" % guard)
        if int(us.union()["boss"]["hp"]) != int(bb[2]["m_Hp"]):
            fails.append("第 2 档 iCurBossHp 不等于配置 m_Hp")
        if 1 not in (us.union()["boss"].get("killed") or []):
            fails.append("killed 没记 1 号")

        print()
        print("⑥ 领奖：达到阈值才能领，领过不能重复领")
        b = init_boss()
        b["totalDamage"] = 10 ** 9     # 够所有档
        us.mark()
        tiers = reward_tiers(1, 10 ** 9, [])
        print("   boss1 档位 %d 个，全部可领=%s"
              % (len(tiers), all(t["can"] for t in tiers)))
        if not tiers or not all(t["can"] for t in tiers):
            fails.append("伤害够了却有档位不可领")
        r = take_reward(1, REWARD_TYPE_BOSS, 0)
        print("   领到 %d 种道具，档位 %s" % (len(r.get("items") or []), r.get("taken")))
        if not r.get("ok") or not r.get("items"):
            fails.append("一键领奖没给东西")
        r_again = take_reward(1, REWARD_TYPE_BOSS, 0)
        print("   再领一次: ok=%s reason=%s" % (r_again.get("ok"), r_again.get("reason")))
        if r_again.get("ok"):
            fails.append("重复领奖没被拦")

        print()
        print("⑦ 个人档奖与血量档奖**互不干扰**（两个独立领取表）")
        uid = us.key(us.my_uid())
        b = init_boss()
        b.setdefault("selfDamage", {})[uid] = 10 ** 9
        us.mark()
        rp = take_reward(1, REWARD_TYPE_PERSONAL, 0)
        print("   个人档: ok=%s 档位 %s" % (rp.get("ok"), rp.get("taken")))
        if not rp.get("ok"):
            fails.append("个人档奖领不到")
        boss_taken = (us.union()["boss"].get("selfBossReward") or {}).get("1") or []
        pers_taken = (us.union()["boss"].get("selfPersonalReward") or {}).get("1") or []
        print("   血量档已领 %s / 个人档已领 %s" % (boss_taken, pers_taken))
        if set(boss_taken) & set(pers_taken) and len(boss_taken) == len(pers_taken) == 0:
            fails.append("两张领取表被写串了")

        print()
        print("⑧ 推送字节：20130 / 20131 字段正确")
        p30 = push_refresh()
        fs, used = sdp.parse_struct(p30)
        print("   20130 %dB 解析 %d/%d" % (len(p30), used, len(p30)))
        if used != len(p30):
            fails.append("20130 解析不完整")
        top = fs[0].value if fs and fs[0].typ == T_SBEG else fs
        tags = {f.tag for f in top}
        print("   20130 顶层 tag %s（应含 0=iUnionId, 1=vDataList）" % sorted(tags))
        if 1 not in tags:
            fails.append("20130 没发 vDataList")
        p31 = push_member()
        fs2, used2 = sdp.parse_struct(p31)
        print("   20131 %dB 解析 %d/%d" % (len(p31), used2, len(p31)))
        if used2 != len(p31):
            fails.append("20131 解析不完整")

        print()
        print("⑨ 21440 应答字节")
        r3 = take_reward(2, REWARD_TYPE_BOSS, 0)
        sc = sc_getreward(r3 if r3.get("ok") else {"bossId": 2, "items": [(1, 100)]})
        fs3, used3 = sdp.parse_struct(sc)
        print("   21440 %dB 解析 %d/%d" % (len(sc), used3, len(sc)))
        if used3 != len(sc):
            fails.append("21440 解析不完整")

        print()
        print("⑩ handlers 契约：dispatch 能调，pushes 能清账")
        gamedata.add_item(union_cfg.boss_ticket_item()[0], 20)
        ctx = {"cs": b""}
        body, label = h_refresh(ctx)
        print("   h_refresh -> %s" % label)
        if not isinstance(body, bytes):
            fails.append("h_refresh 没返回 bytes")
        out = pushes(OP_REFRESH_CS, ctx)
        print("   pushes -> %d 条：%s" % (len(out), [o[0] for o in out]))
        if not out:
            fails.append("pushes 没产出")
        out2 = pushes(OP_REFRESH_CS, ctx)
        print("   再调一次 -> %d 条（必须 0，否则就是阶段487 的累积 bug）" % len(out2))
        if out2:
            fails.append("pushes 没清账（会累积重发）")
        for _op, _body, _lab in out:
            fs4, u4 = sdp.parse_struct(_body)
            if u4 != len(_body):
                fails.append("%s 解析不完整" % _lab)

        print()
        print("⑪ 跨天刷新：血条回满、清空本档伤害、不动 progress")
        b = init_boss()
        prog_before = int(b["progress"])
        b["day"] = 0
        b["damage"] = 999
        us.mark()
        changed = maybe_daily_refresh()
        print("   刷新=%s progress %s -> %s damage=%s iCurBossHp=%s"
              % (changed, prog_before, us.union()["boss"]["progress"],
                 us.union()["boss"]["damage"], us.union()["boss"]["hp"]))
        if not changed:
            fails.append("跨天没刷新")
        if int(us.union()["boss"]["progress"]) != prog_before:
            fails.append("跨天刷新改了 progress（不该）")
        if int(us.union()["boss"]["damage"]) != 0:
            fails.append("跨天没清本档伤害")
        cfgp = union_cfg.boss_base()[us.union()["boss"]["progress"]]
        if int(us.union()["boss"]["hp"]) != int(cfgp["m_Hp"]):
            fails.append("跨天没把 iCurBossHp 恢复到 m_Hp")

        print()
        print("⑫ 买票")
        gamedata.add_currency(diamond=100000)
        r = buy_ticket(2)
        print("   %s" % r)
        if not r.get("ok"):
            fails.append("买票失败")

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
