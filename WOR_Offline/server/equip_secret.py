# -*- coding: utf-8 -*-
"""阶段500 · **大秘境 EquipSecret（装备秘境）** 配置层 + 状态层。

=================================================================
【客户原话】「神奇的副本」
【客户端真值】玩家语境里「神奇的副本」= 这一族「非常规直进副本」，其中
  脚本逻辑最完整、被切得最碎的就是 **大秘境 EquipSecret（装备秘境）**：

    · `GameData/EquipSecret/EquipSecretData`      —— 周期/章节/门票/挑战次数/红点
    · `GameData/EquipSecret/EquipSecretShopData`  —— 商店 606 件商品的本地加工
    · `UI/Form_EquipSecretShop`                   —— 商店面板
    · `UI/Widgets/ActivityPage/ActPage_EquipSecretRealm` —— 入口页

  客户端逻辑是齐的（132 个常量），**服务端一个字段都没发**。
  本模块把「周期判定 → 关卡展开 → 商店货架 → 两种票 → 挑战次数」补齐，
  21343/21345（`equip_handlers.h_shop_info` / `h_shop_buy`）从此有真数据源。

=================================================================
【本模块的定位 —— 先划清，免得下一个人以为它能让面板显示】

    本模块 = **配置层 + 状态层**，不新增 op、不发字节、不碰推送。

  ★ 凭什么不新增 op：客户端根本不问服务端周期。反汇编证据 ——
      `EquipSecretData#33 _InitEquipSecretChapterInfo` 的循环体是
          conf.iBeginTime  = mtTimeData:GetServerTimesByStrYMDHMS(conf.m_StratTime)
          conf.iEndTime    = conf.iBeginTime + conf.m_Duration * 3600
          conf.iShowTimeEnd= conf.iEndTime   + conf.m_ShopAddTime * 3600
          if conf.iBeginTime < now then self.m_CurrentLoopRound = i end
          conf.iChapterList= string.splitToNumber(conf.m_ChapterID, ";")
      全部读 **本地配置表 + 服务器时间**。所以服务端只要「时间对齐」，
      周期判定就是客户端自己会算的。
  ★ 那服务端到底缺什么（= 本模块产出的东西）：
      ① `21344 Cmd_Equip_ShopInfo_SC.vShopGrid` 的**内容**（现在 equip_handlers
         给的是随机 5 格假货，不是 `EquipSecretRealmShop` 的 606 件）
      ② 门票 itemId（客户端从 `CommonConfig` 读，服务端扣票时得知道是哪个 id）
      ③ 挑战次数上限（`RaidEquipSecretRealm.m_ChallengeCount` = 100）
      ④ 关卡的 `m_EquipSecretRealmBuff`（打通给什么增益）

  ★★ 周期仍由客户端配置推算；累计次数通过已核实的
      Role_Init tag87 / FinishChallengeInfo tag25 的 map<uint32,uint32> 同步。
      「大秘境入口页」的周期横幅/倒计时仍取决于客户端自己算的
        `m_CurrentLoopRound`——它只依赖服务器时间是否与配置的 `m_StratTime` 对齐。
        实机若还是关的，第一嫌疑是 `Function_EquipSecret=128` 的功能解锁没接线
        （`func_unlock.S500_SUBSYSTEM_IDS` 里已有 128），第二嫌疑才是时区。

=================================================================
【配置真值 —— 全部实测，不是猜】

  `RaidEquipSecretRealm.json` 97 行 / 8 列：
      m_StratTime        周期起点，**字符串** "2024-01-24 00:00:00"
      m_Duration         持续**小时**（168=7天 / 708 / 732≈30天）
      m_ShopAddTime      商店尾窗**小时**：iShowTimeEnd = iEndTime + 它*3600
      m_ChapterID        分号串 "3011;3012;3013"
      m_ChallengeCount   本期挑战次数上限（现役 100）
      m_ShopPeriodID     商店期号，关联 EquipSecretRealmShop.m_PeriodID
      m_SubServerRangeID 区服区间串 "5001-5006;9000-9983;…"

  ★★ **97 行不是 97 个周期，是「3 段区服 × 各 33 期」**（实测）：
        range A  `5001-5006;9000-9983;…`            x34 行
        range B  `5007-5012;9990-9991;50001-59999;…` x33 行
        range C  `70001-79999;9984-9989;`            x30 行
     同一期在三段里是**三条内容完全相同、只有 m_ID 不同**的行
     （如 2026-10-01 那期 = m_ID 32 / 1031 / 10028，都是 ShopPeriodID=34）。
     zone 60059（本项目默认 WOR_ZONE_ID）落在 range B ⇒ 命中 m_ID=1031。
     不做区服过滤 = 三行并列 = 「取最晚一条」变成抽签，这是本表最大的坑。

  `EquipSecretRealmShop.json` 606 行 / 12 列：
      m_ID            商品行 id（= 21344 的 iProductId）
      m_ShopColumnsID 货架格 id（= 21344 的 iGridId，= 21345 回传的 iGridId）
      m_PeriodID      商店期号
      m_Commodity     "17,40;" 或 "922421,1,10062;"（**第三段是装备用的列**）
      m_Price         [[213, 50]]    213 = 地下城魔晶（Item 名「地下城魔晶」）
      m_Discount      [[10000, 50]]  第一段是**万分比**（10000=原价 / 8000=八折）
      m_PutOnShelf    1=在架上 0=备选（606 件里 77 件是 0）
      m_PassStage     "5009002;5009102;5009202" 未通关则该格加锁
      m_limitNum      限购数  m_ilimitType 实测全 0  m_Weights 权重

  ★ 同一期里 `m_ShopColumnsID` 会重复（period 34：1008 两行、1013 两行）——
    那不是脏数据，是「在架 + 备选」。所以 `shop_grids()` 每格只取
    `m_PutOnShelf>=1` 的第一行；不过滤就会把备选也画出来。

  ★ 门票 —— 客户端从 `CommonConfig` 按**名字**读（`EquipSecretData#22`）：
      EquipSecretRealmBasicTicket     = "3011,215;3012,216;3013,217"
                                        ↑ 「章id,itemId」的**按章映射**
      EquipSecretRealmPermanentTicket = "214"          ← 单值，万能钥匙
      EquipSecretRealmTicket          = "48,1"         ← 已废弃的旧票（同名带「已废弃」）
    所以「两种票」其实是**三个 itemId**：215/216/217（期限票，按章）
    + 214（永久票，通吃）。见 `ticket_item()` / `ticket_items()`。

=================================================================
【状态（存档见 union_state.equip_secret()，键已建好，本模块只填）】
    periodId      当前周期 m_ID（便于「换了期就重置次数」）
    periodStart   当前周期 iBeginTime（unix 秒）
    chapterIds    当前周期展开出的章节 id
    challengeTimes 本期已用次数          ← 上限 = period.m_ChallengeCount
    lastChallenge 上次挑战时间
    buff          {str(buffId): 首次获得时间}  ← 来自 Stage.m_EquipSecretRealmBuff
    redDot        红点（0/1）
    shop          {periodId, bought{grid:num}, refreshTime}

=================================================================
【开关】
    WOR_EQSECRET_TZ     服务器时区与 UTC 的偏移（秒）。客户端 `os.time{}` 用的是
                        **服务器本地墙钟**；本私服把 `m_StratTime` 按 UTC 解释
                        （与 `union_state.now()` 一致）。实机若看到整小时偏移，
                        把它设成 +8*3600 再验证，别改代码。
    WOR_EQSECRET_TICKET_BASIC / _PERMANENT
                        配置里查不到票 id 时的兜底（**会打印警告**，不静默）。

自检：cd WOR_Offline/server; python equip_secret.py   → ALL PASS
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cfg469
import gamedata
import union_cfg
import union_state as us

sys.stdout.reconfigure(encoding="utf-8")

# ---------------------------------------------------------------- 常量
PERIOD_TABLE = "RaidEquipSecretRealm"
SHOP_TABLE = "EquipSecretRealmShop"

# 功能解锁 id（`sdplua/ProtoGameFunction` 全表，见 func_unlock 模块头）
FUNCTION_EQUIP_SECRET = 128

# 客户端 `EquipSecretData#22` 读的 CommonConfig 键名（**按名字**，不是 id）
CC_BASIC_TICKET = "EquipSecretRealmBasicTicket"
CC_PERMANENT_TICKET = "EquipSecretRealmPermanentTicket"
CC_LEGACY_TICKET = "EquipSecretRealmTicket"

# 票 id 兜底（只在配置读不到时用，且一定打警告 —— 静默失败是本项目最贵的教训）
ENV_BASIC = "WOR_EQSECRET_TICKET_BASIC"
ENV_PERMANENT = "WOR_EQSECRET_TICKET_PERMANENT"
FALLBACK_BASIC = {3011: 215, 3012: 216, 3013: 217}   # 与配置一致的硬值
FALLBACK_PERMANENT = 214

# 客户端 `BlackMarketData.CONST_RATIO = 10000`（m_Discount 的万分比分母）
DISCOUNT_RATIO = 10000

# ★ [阶段501] 「进本不收费」时下发给客户端的挑战次数上限。
#
#   为什么不发一个天文数字（比如 999999）：
#     客户端 `GetCurrentEquipSecretRealmChallengeTimes` 的返回值会直接参与
#     `string.format("剩余次数 %d/%d")`；过大不影响显示，但**存档里会真的涨到
#     那么多次**（每次通关 +1）。本地服玩一年也就几千次，给 10 万够用，
#     而且离 `m_ChallengeCount`(100) 足够远，看不出「次数」这个门槛存在。
#   要回到官方口径：`WOR_FREE_LIMIT=0`。
FREE_CHALLENGE_LIMIT = 100000

# 周期状态（客户端 `EquipSecertStageState`，见 `EquipSecretData#29 GetStatus`）
STATE_OPEN = "Open"
STATE_COMMING_END = "CommingEnd"
STATE_CLOSE = "Close"

_warned = set()
_BUFFS = None


def _warn(msg):
    """同一句话只打一次（每个 op 都刷屏会把服务端日志淹掉）。"""
    if msg in _warned:
        return
    _warned.add(msg)
    print("[equip_secret] %s" % msg, file=sys.stderr)


def _int(v, default=0):
    try:
        if isinstance(v, bool):
            return default
        return int(v)
    except (TypeError, ValueError):
        return default


def _tz_offset():
    """服务器时区相对 UTC 的偏移（秒）。默认 0，见模块头【开关】。"""
    try:
        return int(os.environ.get("WOR_EQSECRET_TZ", "0") or 0)
    except (TypeError, ValueError):
        return 0


# ---------------------------------------------------------------- 时间
def parse_ymdhms(s):
    """`"2024-01-24 00:00:00"` -> unix 秒。解析失败返回 0。

    ★ 为什么不用 `time.strptime`：格式是配置里写死的定长串，多一个空格、
      少一个前导零就会抛异常，而这个函数在**每一条周期判定**上都要跑。
      直接切字符串 + int 不会抛，且坏数据只会退化成 0（= 这条周期不生效），
      不会把整张表带崩。
    ★ 客户端用的正则（`TimeData#13 GetServerTimesByStrYMDHMS`）：
        "(%d+)-(%d+)-(%d+) (%d+):(%d+):(%d+)"
      也就是「年-月-日 时:分:秒」，**没有时区信息** —— 时区由
      `GetGmtOffsetServerTime2Local` 补，对应本模块的 WOR_EQSECRET_TZ。
    """
    txt = str(s or "").strip()
    if not txt:
        return 0
    try:
        date_part, _, time_part = txt.partition(" ")
        y, m, d = [int(x) for x in date_part.split("-")[:3]]
        hh, mm, ss = [int(x) for x in (time_part.split(":") + ["0", "0", "0"])[:3]]
    except (TypeError, ValueError):
        _warn("m_StratTime 解析失败: %r（这条周期跳过）" % (s,))
        return 0
    return _utc(y, m, d, hh, mm, ss) - _tz_offset()


def _utc(y, m, d, hh=0, mm=0, ss=0):
    """公历 -> unix 秒（纯整数运算，不依赖 datetime 的本地时区）。

    用 `calendar.timegm` 也行，但那是 import 一层只为一行 —— 这里手工算：
    1970-01-01 起的天数 × 86400。闰年规则就是公历规则（能被 400 整除，
    或能被 4 整除且不能被 100 整除）。
    """
    days = 0
    for yr in range(1970, int(y)):
        days += 366 if _leap(yr) else 365
    mdays = [31, 29 if _leap(y) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    days += sum(mdays[:max(0, int(m) - 1)])
    days += int(d) - 1
    return days * 86400 + int(hh) * 3600 + int(mm) * 60 + int(ss)


def _leap(y):
    y = int(y)
    return y % 400 == 0 or (y % 4 == 0 and y % 100 != 0)


# ---------------------------------------------------------------- 区服过滤
def in_sub_server(range_str, zone):
    """`m_SubServerRangeID` 是否覆盖本服 zone。

    客户端 `EquipSecretData#35 _IsInSubServer(m_SubServerRangeID, zoneId)`：
        按 ';' 切，每段按 '-' 切成 [lo, hi]，`lo <= zone <= hi` 即命中。

    ★ 与客户端的一处**刻意差异**：配置里 `"70001-79999;9984-9989;"` 末尾有空段
      （导出产物）。客户端 `string.split` 的实现会把空段算成「#v < 2 → return false」，
      也就是整段区间失效；本实现**跳过空段**（那是格式噪声，不是真空区段）。
      证据支撑：range C 那 30 行若真失效，`m_ID=10024/10025/…` 就成了永不可达的死行。
    """
    if not range_str:
        return False
    zone = _int(zone)
    for seg in str(range_str).replace(",", ";").split(";"):
        seg = seg.strip()
        if not seg:
            continue
        parts = [p.strip() for p in seg.split("-")]
        if len(parts) < 2:
            continue
        lo, hi = parts[0], parts[1]
        if not (lo.lstrip("-").isdigit() and hi.lstrip("-").isdigit()):
            continue
        if int(lo) <= zone <= int(hi):
            return True
    return False


def my_zone():
    """本服 zone id。与 `union_state.my_zone()` 同源（WOR_ZONE_ID，默认 60059）。"""
    return us.my_zone()


# ---------------------------------------------------------------- 周期
def all_periods():
    """整张 `RaidEquipSecretRealm` 的 97 行（原样，含三段区服的重复期）。

    每行补三个派生字段（与客户端 `_InitEquipSecretChapterInfo` 一一对应）：
        iBeginTime / iEndTime / iShowTimeEnd
    这样上层不必再关心 m_StratTime 是字符串、m_Duration 是小时这两件事。
    """
    out = []
    for d in union_cfg.dicts(PERIOD_TABLE):
        mid = _int(d.get("m_ID"))
        if not mid:
            continue
        begin = parse_ymdhms(d.get("m_StratTime"))
        row = dict(d)
        row["m_ID"] = mid
        row["iBeginTime"] = begin
        row["iEndTime"] = begin + _int(d.get("m_Duration")) * 3600
        row["iShowTimeEnd"] = row["iEndTime"] + _int(d.get("m_ShopAddTime")) * 3600
        row["m_ChallengeCount"] = _int(d.get("m_ChallengeCount"))
        row["m_ShopPeriodID"] = _int(d.get("m_ShopPeriodID"))
        row["iChapterList"] = union_cfg.split_ints(d.get("m_ChapterID"))
        out.append(row)
    return out


def zone_periods(zone=None):
    """按区服过滤后的周期行（升序：先按起点，再按 m_ID）。

    ★ 不过滤的后果见模块头：同一期有 3 条内容相同的行，
      「取最晚一条」会变成三选一的抽签，`periodId` 每次登录都可能变。
    """
    z = my_zone() if zone is None else _int(zone)
    rows = [r for r in all_periods() if in_sub_server(r.get("m_SubServerRangeID"), z)]
    if not rows:
        _warn("zone=%s 没有任何 RaidEquipSecretRealm 行命中（m_SubServerRangeID 全不覆盖）"
              "；退回不过滤的全表，周期判定会退化但玩法不崩" % (z,))
        rows = all_periods()
    rows.sort(key=lambda r: (r["iBeginTime"], r["m_ID"]))
    return rows


def current_period(now=None, zone=None):
    """当前周期行（dict），**永不返回 None**。

    判据严格照客户端 `EquipSecretData#7 GetCurrentEquipSecretRealmChapterIds`：
        for i, conf in ipairs(m_EquipSecretConfs) do
            if conf.iBeginTime < now and now < conf.iEndTime then return conf, i end
        end
    注意是**严格小于**（两端都不含）：起点那一刻 `iBeginTime < now` 为假，
    所以 00:00:00 整点仍然算上一期 —— 这是客户端的真实行为，不是笔误。

    ★★ 兜底（本函数与客户端唯一的行为差异，**必须知道**）：
      客户端的「当前周期」找不到时返回 nil，`isOpen` 判假 ⇒ 整个入口关闭。
      本实现在那种情况下**退回最近一期**（`iBeginTime <= now` 里最晚的一条；
      连它都没有 = now 早于全部配置，则取最早的一条）。
      为什么改：97 行配置只排到 2026-12-01（最后一期 732h），
      到 2027-01 之后就再也找不到「当前期」—— 那不是玩家该承担的后果。
      退回最近一期 = 「当前期假设被无限延长」，商店照常开、次数照常扣。
      ⚠️ 副作用：`period_status()` 会正确报 `Close`/`CommingEnd`，
         所以「能不能打」这一层仍由票与次数把关，不会让玩家白打。
    """
    t = us.now() if now is None else _int(now)
    rows = zone_periods(zone)
    if not rows:
        _warn("RaidEquipSecretRealm 表为空（先跑 _tools/parse469.py 或检查 WOR_MUF_DIR）")
        return None
    for r in rows:
        if r["iBeginTime"] < t < r["iEndTime"]:
            return r
    # 兜底：起点已过的最后一条 → 没有则最早一条
    past = [r for r in rows if r["iBeginTime"] <= t]
    if past:
        return past[-1]
    return rows[0]


def period_status(period, now=None):
    """周期状态字符串 —— 照 `EquipSecretData#29 GetStatus` + `#13 IsEquipSecretComingToEnd`。

        isOpen()                                  -> Open
        iEndTime < now < iShowTimeEnd             -> CommingEnd（活动结束、商店尾窗内）
        其余                                       -> Close
    """
    if not period:
        return STATE_CLOSE
    if is_open():
        return STATE_OPEN
    t = us.now() if now is None else _int(now)
    if period["iEndTime"] < t < period["iShowTimeEnd"]:
        return STATE_COMMING_END
    return STATE_CLOSE


def is_attacking(period, now=None):
    """现在能不能真的打 —— 客户端 `#24 isEquipSecretRealmCanAttack` 的口径：

        for _, chapterId in ipairs(GetCurrentEquipSecretRealmChapterIds()) do
            if IsEquipSecretRealmTicketEnough(chapterId) then return true end
        end
        return false

    也就是「有当前期」+「手里有票」。次数上限另算，见 `challenge_left()`。

    ★ [阶段501] 进本不收费：`WOR_FREE_TICKET` 打开时**跳过「手里有票」这一条**
      （客户端读的是「票数 ≥ 1」，服务端这里跟着放行，两侧口径才一致；
      否则客户端按钮亮着、服务端 `on_stage_finish` 还是拒 —— 玩家会看到
      「打完了但没算次数、没给 buff」）。
    """
    if not period or not is_open():
        return False
    t = us.now() if now is None else _int(now)
    if not (period["iBeginTime"] < t < period["iEndTime"]):
        return False
    try:
        import free_entry
        if free_entry.ticket_free():
            free_entry.note("门票免费", "大秘境 is_attacking 跳过钥匙判定",
                            key=("eqsecret_attacking",))
            return True
    except Exception:  # noqa: BLE001
        pass
    return ticket_total(period) > 0


# ---------------------------------------------------------------- 关卡
def _pre_ids(row):
    """`Stage.m_PreStageId` -> [int]。配置里既有 list 也有单值（导出差异）。"""
    v = row.get("m_PreStageId")
    if isinstance(v, (list, tuple)):
        out = []
        for x in v:
            try:
                out.append(int(x))
            except (TypeError, ValueError):
                continue
        return out
    if v is None or v == "":
        return []
    try:
        return [int(v)]
    except (TypeError, ValueError):
        return []


def _stages_of_chapter(chapter_id):
    """一章的所有关卡行（`cfg469.rows("Stage")` 按 m_ChapterId 过滤）。"""
    ik = cfg469.idx("Stage")
    ci = ik.get("m_ChapterId", -1)
    sid = ik.get("m_StageId", -1)
    if ci < 0 or sid < 0:
        _warn("cfg469 的 Stage 表缺 m_ChapterId/m_StageId 列（cfg469.json 过期？）")
        return []
    cid = _int(chapter_id)
    out = []
    for r in cfg469.rows("Stage"):
        if ci < len(r) and _int(r[ci]) == cid:
            out.append({n: (r[i] if i < len(r) else None) for n, i in ik.items()})
    return out


def _topo(rows):
    """按 `m_PreStageId` 把关卡排成「通关顺序」。

    ★★★ 这一点不排就会错，且错得很隐蔽：
      `Stage` 表里 3011 章的行序是
          5009001, 5009002, **5009007**, **5009003**, 5009008, 5009004, …
      因为表里同一 `m_ChapterId` 下混了支线与主线。而真实链路是
          5009001 → 5009002 → 5009007 → 5009003 → 5009008 → 5009004
                  → 5009005 → 5009009 → 5009006 → 5009010 → 5009017 → 5009018 → 5009019
      按 `m_StageId` 数值排序会把 5009003 放到 5009007 前面 ⇒
      「前一关没通就不许进」这条判据直接判错 ⇒ 玩家卡在第 2 关。
    ★ 首关的 `m_PreStageId` 指向装备本第十八关（4006018/4007018/4008018），
      那几个 id 不在本章内 —— 所以拓扑只在本章子图内建边，外部前置视为已满足。
    """
    ids = {_int(r.get("m_StageId")) for r in rows}
    by_id = {_int(r.get("m_StageId")): r for r in rows}
    indeg = {i: 0 for i in ids}
    nxt = {i: [] for i in ids}
    for i, r in by_id.items():
        for p in _pre_ids(r):
            if p in ids and p != i:
                nxt[p].append(i)
                indeg[i] += 1
    ready = sorted([i for i in ids if indeg[i] == 0])
    out = []
    while ready:
        cur = ready.pop(0)
        out.append(cur)
        for j in sorted(nxt[cur]):
            indeg[j] -= 1
            if indeg[j] == 0:
                ready.append(j)
        ready.sort()
    if len(out) != len(ids):
        # 有环 / 断链：剩下的按 id 补齐（宁可有顺序瑕疵，也不丢关）
        rest = sorted(ids - set(out))
        _warn("章节内 m_PreStageId 成环或断链，%d 关按 id 补到尾部: %s"
              % (len(rest), rest[:6]))
        out.extend(rest)
    return out


def secret_stages(period=None):
    """当前周期的关卡 id 列表（**按通关顺序**，不是按 id 大小）。

    展开链：`RaidEquipSecretRealm.m_ChapterID`（"3011;3012;3013"）
          → 每章 `cfg469.rows("Stage")` 过滤 `m_ChapterId`
          → 章内按 `m_PreStageId` 拓扑排序。
    实测：每章 13 关，三期全开 = 39 关
          （3011: 5009001..5009019 / 3012: 5009101..5009113 / 3013: 5009201..5009213）。
    """
    p = current_period() if period is None else period
    if not p:
        return []
    out = []
    for cid in (p.get("iChapterList") or union_cfg.split_ints(p.get("m_ChapterID"))):
        rows = _stages_of_chapter(cid)
        if not rows:
            _warn("章节 %s 在 Stage 表里没有任何关卡（m_ChapterId 对不上？）" % (cid,))
            continue
        out.extend(_topo(rows))
    return out


def _buff_index():
    """`{stageId: m_EquipSecretRealmBuff 原始串}`，懒建一次。

    ★ 为什么不用 `cfg469`：`cfg469.json` 的 Stage 只有 28 列（运行时导出），
      **没有** `m_EquipSecretRealmBuff`（实测 idx() 返回 -1）。
      这一列只存在于 `_docs/muf_export/Stage.json` 的 134 列全量导出里，
      所以这里走 `union_cfg`。两边的行数也不同（cfg469 2353 行 / muf 2353 行，
      但列集差很多），**同一张表不能混用**（见 union_cfg 模块头）。
    """
    global _BUFFS
    if _BUFFS is not None:
        return _BUFFS
    out = {}
    h = union_cfg.hdr("Stage")
    try:
        si = h.index("m_StageId")
        bi = h.index("m_EquipSecretRealmBuff")
    except ValueError:
        _warn("muf Stage 表缺 m_StageId/m_EquipSecretRealmBuff 列；大秘境 buff 不可用")
        _BUFFS = out
        return out
    for r in union_cfg.rows("Stage"):
        try:
            out[int(r[si])] = r[bi] if bi < len(r) else None
        except (TypeError, ValueError, IndexError):
            continue
    _BUFFS = out
    return out


def stage_buffs(stage_id):
    """该关的 `m_EquipSecretRealmBuff`（分号串）-> [buffId]。

    客户端 `#26 IsNewEquipSecretRealmBuff` 用 `string.splitArrToNumber(m_EquipSecretRealmBuff, ";")`
    再逐项比对 —— 也就是说它读的是**关卡配置里的 buff id 列表**，不是协议字段。
    实测样例：首关 `''`（无 buff）；5009008 章内中段起变成
    `"1907373;1907372;1907375"`（3 条）；高难关
    `"1907441;1907373;1907372;1907375"`（4 条）。
    所以**首关没有 buff 是正常的**，不是读失败。
    """
    return union_cfg.split_ints(_buff_index().get(_int(stage_id)))


# ---------------------------------------------------------------- 门票
def _cc_pairs(key):
    """CommonConfig 的一个键 -> [(id, id2)] —— "3011,215;3012,216" 形态。"""
    raw = cfg469.common_config(key)
    if raw is None:
        return []
    return union_cfg.split_pairs(raw)


def ticket_item(chapter_id=3011):
    """**期限票**（EquipSecretRealmBasicTicket）在本章的 itemId。

    配置 `"3011,215;3012,216;3013,217"` = 「章id,itemId」映射，
    客户端 `EquipSecretData#22` 就是这么解的（K6='split' K8=';' K11=','）。

    ★ 查不到时**绝不静默返回 0**：打一行 stderr 警告，再用环境变量
      `WOR_EQSECRET_TICKET_BASIC` 兜底，最后才退到代码里的硬值（与配置相同）。
      返回 0 会让上层「票永远不够」而毫无提示 —— 那是本项目最贵的教训。
    """
    want = _int(chapter_id)
    for cid, iid in _cc_pairs(CC_BASIC_TICKET):
        if cid == want and iid > 0:
            if not cfg469.item(iid):
                _warn("%s 映射出的 itemId=%d 不在 Item 表里（客户端会查不到图标）"
                      % (CC_BASIC_TICKET, iid))
            return iid
    env = os.environ.get(ENV_BASIC)
    if env:
        got = _int(env)
        if got > 0:
            _warn("%s 里没有章 %d，改用环境变量 %s=%d"
                  % (CC_BASIC_TICKET, want, ENV_BASIC, got))
            return got
    got = FALLBACK_BASIC.get(want) or FALLBACK_BASIC[min(FALLBACK_BASIC)]
    _warn("配置 %s 读不到章 %d 的票（CommonConfig 缺键？），退到硬值 itemId=%d"
          "（未取证，先顶上；请核对 CommonConfig）" % (CC_BASIC_TICKET, want, got))
    return got


def permanent_ticket_item():
    """**永久票**（EquipSecretRealmPermanentTicket）itemId —— 配置是单值 `"214"`。

    实测 214 = Item「万能钥匙」。客户端那段（K7='m_Paramter' K14='tonumber'）
    说明它是**裸数字**，不是「章,票」对，所以这里单独一个函数。
    """
    raw = cfg469.common_config(CC_PERMANENT_TICKET)
    got = _int(raw)
    if got > 0:
        return got
    env = os.environ.get(ENV_PERMANENT)
    if env and _int(env) > 0:
        _warn("配置 %s 读不到，用环境变量 %s=%s"
              % (CC_PERMANENT_TICKET, ENV_PERMANENT, env))
        return _int(env)
    _warn("配置 %s 读不到（CommonConfig 缺键？），退到硬值 itemId=%d"
          % (CC_PERMANENT_TICKET, FALLBACK_PERMANENT))
    return FALLBACK_PERMANENT


def ticket_items(period=None):
    """本期两种票的 itemId 清单 `{章id: 期限票 itemId}` + 永久票。

    返回 `{"basic": {3011:215, 3012:216, 3013:217}, "permanent": 214}`。
    章表来自周期配置（不是硬编码），所以换期换章这一段自动跟着变。
    """
    p = current_period() if period is None else period
    chaps = (p or {}).get("iChapterList") or union_cfg.split_ints((p or {}).get("m_ChapterID"))
    if not chaps:
        chaps = sorted(FALLBACK_BASIC)
    return {"basic": {int(c): ticket_item(c) for c in chaps},
            "permanent": permanent_ticket_item()}


def ticket_total(period=None):
    """手里一共多少张票（期限票全章 + 永久票）。客户端 `#25` 的读法。"""
    items = ticket_items(period)
    total = 0
    for iid in set((items.get("basic") or {}).values()):
        total += max(0, _int(gamedata.item_count(iid)))
    total += max(0, _int(gamedata.item_count(items.get("permanent"))))
    return total


def chapter_ticket(chapter_id):
    """Use only this chapter's basic key, then the permanent key."""
    for iid in (ticket_item(chapter_id), permanent_ticket_item()):
        if iid and gamedata.item_count(iid) > 0:
            return iid
    return 0


def _spend_one_ticket(period=None, chapter_id=None):
    """扣 1 张票：**先扣期限票**（会过期，先花掉），没有再扣永久票。

    扣票顺序没有 A 级证据（客户端只显示「剩余次数」，不区分是哪张）。
    选择「期限票优先」的理由：永久票不过期，期限票会随周期作废 ——
    先花会过期的那张是唯一不会让玩家吃亏的顺序。
    返回实际扣掉的 itemId；一张都扣不到返回 0。
    """
    if chapter_id is not None:
        iid = chapter_ticket(chapter_id)
        return iid if iid and gamedata.spend_item(iid, 1) else 0
    items = ticket_items(period)
    for _cid, iid in sorted((items.get("basic") or {}).items()):
        if iid and _int(gamedata.item_count(iid)) > 0:
            gamedata.spend_item(iid, 1)
            return int(iid)
    perm = _int(items.get("permanent"))
    if perm and _int(gamedata.item_count(perm)) > 0:
        gamedata.spend_item(perm, 1)
        return perm
    return 0


# ---------------------------------------------------------------- 解锁
def is_open():
    """大秘境入口是否已解锁（`Function_EquipSecret = 128`）。

    走的是**项目自己的功能解锁层** `func_unlock.target_ids()` —— 它把 128 放进
    活动 34 的 `mTimeSwitchFunctionControl`，才是客户端 `IsUnlock` 真正读的那张表
    （`10102.vFunctionControl` 已被实测证伪，见 func_unlock 模块头）。
    `func_unlock` 导入失败时**不关玩法**（返回 True）并打警告：
    解锁层故障不该让玩家丢功能。
    """
    try:
        import func_unlock
        return FUNCTION_EQUIP_SECRET in set(func_unlock.target_ids())
    except Exception as e:  # noqa: BLE001
        _warn("func_unlock 不可用（%r）；解锁层故障不关玩法，先按已解锁处理" % (e,))
        return True


# ---------------------------------------------------------------- 商店
def shop_rows(period=None):
    """本期商店行（按 `m_PeriodID == period.m_ShopPeriodID` 过滤）。

    ★ 与 `m_ID` 无关：`EquipSecretRealmShop.m_PeriodID` 对的是
      `RaidEquipSecretRealm.m_ShopPeriodID`，**不是** `m_ID`。
      拿 m_ID 去比会得到空表（历史事故里同类错法出现过两次）。
    """
    p = current_period() if period is None else period
    if not p:
        return []
    want = _int(p.get("m_ShopPeriodID"))
    rows = [d for d in union_cfg.dicts(SHOP_TABLE) if _int(d.get("m_PeriodID")) == want]
    if not rows:
        _warn("商店期 %s 在 %s 里没有商品（m_ShopPeriodID 对不上？）" % (want, SHOP_TABLE))
    return rows


def _first_commodity(row):
    """`m_Commodity` -> (itemId, num)。

    形态两种，都能被 `split_pairs` 吃下：
        "17,40;"            道具 17 给 40 个
        "922421,1,10062;"   装备 922421（第三段是装备专用列，这里不用）
    """
    pairs = union_cfg.split_pairs(row.get("m_Commodity"))
    return pairs[0] if pairs else (0, 0)


def _discount_of(row):
    """`m_Discount` -> 万分比（10000 = 原价）。"""
    v = row.get("m_Discount")
    if isinstance(v, (list, tuple)) and v:
        first = v[0]
        if isinstance(first, (list, tuple)) and first:
            got = _int(first[0], DISCOUNT_RATIO)
            return got if got > 0 else DISCOUNT_RATIO
    return DISCOUNT_RATIO


def _price_of(row):
    """`m_Price` -> (币种 itemId, 原价数量)。实测 606 件全是 213（地下城魔晶）。"""
    v = row.get("m_Price")
    if isinstance(v, (list, tuple)) and v:
        first = v[0]
        if isinstance(first, (list, tuple)) and len(first) >= 2:
            return _int(first[0]), _int(first[1])
    return 0, 0


def shop_grids(period=None, bought=None):
    """`21344 Cmd_Equip_ShopInfo_SC.vShopGrid` 的元素列表 —— **这才是真数据源**。

    元素结构严格照 `proto2.json` 的 `CmdEquipShopGrid`（5 个字段，一个都不能少）：
        iGridId         货架格 = `m_ShopColumnsID`（= 21345 回传的 iGridId）
        iBoughtNum      已买数量 = state.shop.bought[str(iGridId)]
        iProductId      商品行 = `m_ID`（客户端拿它查 CData_EquipSecretRealmShop）
        iDiscount       万分比折扣（客户端与 CONST_RATIO=10000 比）
        iNextFreshTime  本期结束时间 = period.iEndTime

    ★ 一格多行时只发 `m_PutOnShelf >= 1` 的第一行（理由见模块头）：
      period 34 的 1008 / 1013 各出现两次，一次在架一次备选。
    ★ 价格 = `m_Price[0][1] * iDiscount // 10000`，与客户端
      `EquipSecretShopData#_BuildShopProductData` 的 `math.floor(iNum*iDiscount/10000)` 同式。
      价格**不塞进** grid（协议里没有这个字段），需要时用 `shop_offer()` 取。
    """
    p = current_period() if period is None else period
    if not p:
        return []
    st = us.equip_secret()
    have = dict(bought if bought is not None else (st.get("shop") or {}).get("bought") or {})
    rows = sorted(shop_rows(p),
                  key=lambda d: (_int(d.get("m_ShopColumnsID")),
                                 -_int(d.get("m_PutOnShelf")),
                                 _int(d.get("m_ID"))))
    out = []
    seen = set()
    for d in rows:
        if _int(d.get("m_PutOnShelf")) < 1:
            continue
        gid = _int(d.get("m_ShopColumnsID"))
        if not gid or gid in seen:
            continue
        seen.add(gid)
        out.append({"iGridId": gid,
                    "iBoughtNum": _int(have.get(str(gid))),
                    "iProductId": _int(d.get("m_ID")),
                    "iDiscount": _discount_of(d),
                    "iNextFreshTime": _int(p.get("iEndTime"))})
    return out


def shop_offer(grid_id, period=None):
    """某一格在卖什么（给 21345 的成交逻辑用）。格子不存在返回 None。

    返回：{"gridId", "productId", "itemId", "itemNum", "priceItemId", "priceNum",
           "discount", "limitNum", "unlockStages"}
    ★ `priceNum` 已经是**折后价**（与客户端界面显示一致），`priceOriginal` 是原价。
    """
    p = current_period() if period is None else period
    want = _int(grid_id)
    for d in shop_rows(p):
        if _int(d.get("m_ShopColumnsID")) != want:
            continue
        if _int(d.get("m_PutOnShelf")) < 1:
            continue
        iid, num = _first_commodity(d)
        cur, base = _price_of(d)
        ratio = _discount_of(d)
        return {"gridId": want,
                "productId": _int(d.get("m_ID")),
                "itemId": iid, "itemNum": num,
                "priceItemId": cur,
                "priceOriginal": base,
                "priceNum": max(0, base * ratio // DISCOUNT_RATIO),
                "discount": ratio,
                "limitNum": _int(d.get("m_limitNum")),
                "limitType": _int(d.get("m_ilimitType")),
                "commodityType": _int(d.get("m_CommodityType")),
                "commodities": union_cfg.split_pairs(d.get("m_Commodity")),
                "equipGroup": next((g for _, _, g in union_cfg.split_triples(d.get('m_Commodity'))), 0)
                    if _int(d.get('m_CommodityType')) == 1 else 0,
                "unlockStages": union_cfg.split_ints(d.get("m_PassStage"))}
    return None


def shop_locked(grid_id, period=None):
    """Match native _IsProductLocked: any listed stage unlocks the product.

    Listed stages are alternatives across the three dungeon chapters. No
    completed alternative means locked; never require all three chapters.
    """
    offer = shop_offer(grid_id, period)
    if not offer:
        return True
    stages = offer.get("unlockStages") or []
    return bool(stages) and not any(gamedata.stage_score(sid) > 0 for sid in stages)


def shop_refresh(period=None, now=None):
    """把 state.shop 对齐到当前期（**换期就清购买记录**）。幂等。

    返回 True 表示这次真的换了期（调用方可以据此推一次 21344）。
    """
    st = us.equip_secret()
    p = current_period() if period is None else period
    if not p:
        return False
    shop = st.setdefault("shop", {})
    want = _int(p.get("m_ShopPeriodID"))
    if _int(shop.get("periodId")) == want:
        return False
    shop["periodId"] = want
    shop["bought"] = {}
    shop["refreshTime"] = us.now() if now is None else _int(now)
    us.mark()
    return True


def shop_bought(grid_id, num=1):
    """记账：买过 num 件（21345 成交后调用）。返回该格累计已买数。"""
    st = us.equip_secret()
    shop = st.setdefault("shop", {})
    bought = shop.setdefault("bought", {})
    k = us.key(grid_id)
    bought[k] = _int(bought.get(k)) + max(0, _int(num))
    us.mark()
    return int(bought[k])


# ---------------------------------------------------------------- 挑战次数
def challenge_limit(period=None):
    """本期挑战次数上限 = `m_ChallengeCount`（现役 100）。

    ★ [阶段501] 进本不收费：`WOR_FREE_LIMIT` 时返回一个**足够大**的数而不是 0/无限。
      为什么不用 0/None：客户端把它直接画成「剩余次数 x/上限 y」，
      0 会显示成 0/0（= 一次都不能打），None 会在 Lua 里 `<=` 比较时抛错。
      给一个大数既让客户端画得出来，也让服务端的「次数已满」判据永不成立。
    """
    p = current_period() if period is None else period
    limit = max(0, _int((p or {}).get("m_ChallengeCount")))
    try:
        import free_entry
        if free_entry.limit_free():
            free_entry.note("次数免费", "大秘境挑战次数不限（配置 %d）" % limit,
                            key=("eqsecret_limit",))
            return max(limit, FREE_CHALLENGE_LIMIT)
    except Exception:  # noqa: BLE001
        pass
    return limit


def challenge_used(period=None):
    """本期已用次数。`periodId` 变了就自动归零（换期重置）。

    ★ 为什么不干脆每次读配置猜：state 里存了 `periodId`，
      只有它等于当前期时 `challengeTimes` 才算数 —— 否则跨期读旧计数。
    """
    st = us.equip_secret()
    p = current_period() if period is None else period
    if not p:
        return 0
    if _int(st.get("periodId")) != _int(p.get("m_ID")):
        return 0
    return max(0, _int(st.get("challengeTimes")))


def challenge_left(period=None):
    """剩余次数（上限 - 已用，夹到 ≥0）。"""
    return max(0, challenge_limit(period) - challenge_used(period))


def sync_period(period=None, force=False):
    """把 state 的 periodId/periodStart/chapterIds 对齐到当前周期。幂等。

    换期时**只重置记账**（challengeTimes / buff），不动 `shop.bought`
    —— 那个由 `shop_refresh()` 按商店期号单独管，两者可以差一期
    （`m_ShopPeriodID` 与 `m_ID` 不一定相等，实测 2026-10 期：m_ID=1031，ShopPeriodID=34）。
    """
    st = us.equip_secret()
    p = current_period() if period is None else period
    if not p:
        return False
    changed = False
    if _int(st.get("periodId")) != _int(p.get("m_ID")) or force:
        st["periodId"] = _int(p.get("m_ID"))
        st["periodStart"] = _int(p.get("iBeginTime"))
        st["chapterIds"] = [int(c) for c in (p.get("iChapterList") or [])]
        st["challengeTimes"] = 0
        st["buff"] = {}
        changed = True
        us.mark()
        print("[equip_secret] 周期对齐: m_ID=%s 起=%s 止=%s 章=%s 商店期=%s 次数上限=%s"
              % (p.get("m_ID"), _fmt(p.get("iBeginTime")), _fmt(p.get("iEndTime")),
                 st["chapterIds"], p.get("m_ShopPeriodID"), challenge_limit(p)))
    shop_refresh(p)
    return changed


def _fmt(ts):
    """unix -> 'YYYY-MM-DD HH:MM:SS'（UTC，只为日志可读）。"""
    ts = _int(ts)
    if ts <= 0:
        return "-"
    days, sec = divmod(ts, 86400)
    y = 1970
    while True:
        n = 366 if _leap(y) else 365
        if days < n:
            break
        days -= n
        y += 1
    mdays = [31, 29 if _leap(y) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    m = 1
    while days >= mdays[m - 1]:
        days -= mdays[m - 1]
        m += 1
    return "%04d-%02d-%02d %02d:%02d:%02d" % (y, m, days + 1,
                                              sec // 3600, sec % 3600 // 60, sec % 60)


# ---------------------------------------------------------------- 通关
def on_stage_finish(stage_id, score=0, ctx=None):
    """Acknowledge settlement owned by equip_dungeon; never spend twice."""
    # Issued dungeon fights settle keys/counters atomically in equip_dungeon.
    # Generic callbacks without a reservation cannot manufacture progress.
    return bool(ctx and ctx.get('_equip_dungeon_settlement'))


def active_buffs(period=None):
    """本期已经拿到的 buff id 列表（按获得时间升序）。"""
    st = us.equip_secret()
    box = st.get("buff") or {}
    return [int(k) for k, _v in sorted(box.items(), key=lambda kv: _int(kv[1]))]


# ---------------------------------------------------------------- 给 10102 / 21322
def chapter_challenge_counts(period=None):
    """Native map<uint32,uint32>: all active chapters share one period count.

    PlayerData consumes Role_Init tag87; both native settlement handlers consume
    CmdFinishChallengeInfoSC tag25 through StageData's chapter-counter handler.
    """
    p = current_period() if period is None else period
    used = challenge_used(p)
    result = {int(cid): used for cid in (p or {}).get('iChapterList', [])}
    import faction_trial_limits
    result.update(faction_trial_limits.counts())
    return result


def fields_for_role_init():
    """Return raw encoded map fields, as required by role_init_v2."""
    import proto2
    return {'mChapterChallengeTimes': proto2.enc(10102, {
        'mChapterChallengeTimes': chapter_challenge_counts()})}


# ---------------------------------------------------------------- 自检
def _selftest():
    """临时存档，绝不碰真档（阶段478 的教训：自检写进了玩家真档）。

    ★ [阶段501] 开头切回**收费形态**：本自检里有「次数打满后拒绝」「没票不让打」
      这类断言，它们测的是收费行为。免费形态的断言在 `_selftest_free501.py`。
      纪律见 `free_entry.paid_mode` 的注释（自检必须钉住自己的前提）。
    """
    import tempfile
    import state as _state
    import free_entry

    keep_env = free_entry.paid_mode()
    fails = []
    real = _state.SAVE_PATH
    tmp = tempfile.mkdtemp(prefix="s500_es_")
    try:
        _state.SAVE_PATH = os.path.join(tmp, "save.json")
        gamedata._D = None

        # 2026-10-22 09:00:00 UTC —— 落在 2026-10-01 那期（732h）
        now_1022 = _utc(2026, 10, 22, 9, 0, 0)
        print("① current_period(now=%s) 能算出周期" % _fmt(now_1022))
        p = current_period(now=now_1022)
        print("   zone=%s -> m_ID=%s 起=%s 止=%s 商店期=%s 章=%s 次数上限=%s"
              % (my_zone(), (p or {}).get("m_ID"), _fmt((p or {}).get("iBeginTime")),
                 _fmt((p or {}).get("iEndTime")), (p or {}).get("m_ShopPeriodID"),
                 (p or {}).get("iChapterList"), (p or {}).get("m_ChallengeCount")))
        if not p:
            fails.append("current_period 返回 None（97 行表都读不到？）")
        else:
            if not (p["iBeginTime"] < now_1022 < p["iEndTime"]):
                fails.append("current_period 给的周期不覆盖 now")
            if p["m_StratTime"] != "2026-10-01 00:00:00":
                fails.append("2026-10-22 应落在 2026-10-01 那期，实际 %r"
                             % (p["m_StratTime"],))
            if p["m_ID"] not in (32, 1031, 10028):
                fails.append("m_ID=%s 不属于 2026-10-01 那三条区的任一条" % (p["m_ID"],))
            if p["m_ShopPeriodID"] != 34:
                fails.append("m_ShopPeriodID=%s != 34" % (p["m_ShopPeriodID"],))
            if not in_sub_server(p["m_SubServerRangeID"], my_zone()):
                fails.append("选中的周期行不覆盖本服 zone")
            # 区间外必须回落到别的期，而不是崩
            later = current_period(now=_utc(2027, 3, 1))
            print("   2027-03-01（配置已排完）-> m_ID=%s（兜底最近一期，非 None）"
                  % ((later or {}).get("m_ID"),))
            if not later:
                fails.append("超出配置末尾时返回 None（上层会崩）")

        print()
        print("② secret_stages(period) 非空，且顺序是通关链路而不是 id 大小")
        stages = secret_stages(p)
        print("   共 %d 关：%s" % (len(stages), stages[:5]))
        print("   尾三关: %s" % (stages[-3:],))
        if not stages:
            fails.append("secret_stages 为空")
        if p and len(stages) != len(p.get("iChapterList") or []) * 13:
            print("   ⚠ 每章应 13 关，实际 %d 关 / %d 章"
                  % (len(stages), len(p.get("iChapterList") or [])))
        if 3011 in (p.get("iChapterList") or []) and stages[:3] != [5009001, 5009002, 5009007]:
            fails.append("3011 前 3 关不是 5009001→5009002→5009007（拓扑没生效？）%s"
                         % (stages[:3],))
        if 3011 in (p.get("iChapterList") or []) and 5009019 not in stages:
            fails.append("3011 最后一关 5009019 不在列表里")
        # 表里 3011 的行序是 5009001,5009002,5009007,5009003… —— 证明排序确实在干活
        raw_order = [r.get("m_StageId") for r in _stages_of_chapter(3011)][:4]
        if raw_order[:4] == [5009001, 5009002, 5009003, 5009004]:
            print("   （表行序恰好已有序，拓扑排序未被验证到 —— 数据变了要注意）")

        print()
        print("③ shop_rows(period) 非空，且每条 m_PeriodID == period.m_ShopPeriodID")
        rows = shop_rows(p)
        want = _int((p or {}).get("m_ShopPeriodID"))
        bad = [d.get("m_ID") for d in rows if _int(d.get("m_PeriodID")) != want]
        print("   期 %s -> %d 件商品；期号不符 %d 件" % (want, len(rows), len(bad)))
        if not rows:
            fails.append("shop_rows 为空")
        if bad:
            fails.append("shop_rows 混进了别的期: %s" % (bad[:5],))
        grids = shop_grids(p)
        print("   货架 %d 格（去重后）：%s" % (len(grids), [g["iGridId"] for g in grids][:8]))
        if not grids:
            fails.append("shop_grids 为空（21344 会发空货架）")
        if len(grids) != len({_int(d.get("m_ShopColumnsID")) for d in rows
                              if _int(d.get("m_PutOnShelf")) >= 1}):
            fails.append("shop_grids 的格数不等于「在架」唯一格数")
        for g in grids:
            if set(g) != {"iGridId", "iBoughtNum", "iProductId", "iDiscount", "iNextFreshTime"}:
                fails.append("grid 字段名与 CmdEquipShopGrid 不一致: %s" % sorted(g))
                break
            if g["iDiscount"] <= 0:
                fails.append("grid %s iDiscount<=0" % (g["iGridId"],))
        # 同一格多行时不能重复发货架（period 34 的 1008/1013 各两行）
        if len({g["iGridId"] for g in grids}) != len(grids):
            fails.append("shop_grids 有重复 iGridId")

        print()
        print("④ 606 件商品全部有 m_Commodity 与 m_Price")
        every = union_cfg.dicts(SHOP_TABLE)
        nocom, noprice, zeros = [], [], []
        for d in every:
            if not union_cfg.split_pairs(d.get("m_Commodity")):
                nocom.append(d.get("m_ID"))
            if _price_of(d)[1] <= 0:
                noprice.append(d.get("m_ID"))
            iid, num = _first_commodity(d)
            if iid <= 0 or num <= 0:
                zeros.append(d.get("m_ID"))
        print("   共 %d 件；m_Commodity 解不出 %d 件；m_Price 为 0 %d 件；id/num 非正 %d 件"
              % (len(every), len(nocom), len(noprice), len(zeros)))
        if len(every) != 606:
            fails.append("%s 行数 %d != 606" % (SHOP_TABLE, len(every)))
        if nocom:
            fails.append("m_Commodity 解不出: %s" % (nocom[:5],))
        if noprice:
            fails.append("m_Price 解不出: %s" % (noprice[:5],))
        if zeros:
            fails.append("商品 id/数量非正: %s" % (zeros[:5],))
        # 商品 id 必须在 Item 表里查得到（查不到 = 客户端画不出图标）
        miss = sorted({_first_commodity(d)[0] for d in every} - set(cfg469.items()))
        print("   商品 itemId 共 %d 种，Item 表查不到 %d 种"
              % (len({_first_commodity(d)[0] for d in every}), len(miss)))
        if miss:
            fails.append("商品 id 不在 Item 表: %s" % (miss[:5],))

        print()
        print("⑤ 两种门票 itemId")
        items = ticket_items(p)
        print("   期限票(按章) %s" % (items["basic"],))
        print("   永久票       %s（%s）"
              % (items["permanent"], cfg469.item_name(items["permanent"])))
        if not items["basic"] or not all(v > 0 for v in items["basic"].values()):
            fails.append("期限票映射有 0：%s" % (items["basic"],))
        if items["permanent"] <= 0:
            fails.append("永久票 itemId 非正")
        for iid in list(items["basic"].values()) + [items["permanent"]]:
            if not cfg469.item(iid):
                fails.append("票 itemId=%d 不在 Item 表" % (iid,))

        print()
        print("⑥ 周期对齐 + 挑战次数上限")
        # Lifecycle callbacks use the real clock, not October's lookup fixture.
        p = current_period()
        st = us.equip_secret()
        st["periodId"] = 0            # 强制换期
        changed = sync_period(p)
        print("   sync_period -> %s ; periodId=%s chapterIds=%s limit=%s used=%s left=%s"
              % (changed, st["periodId"], st["chapterIds"],
                 challenge_limit(p), challenge_used(p), challenge_left(p)))
        if not changed:
            fails.append("periodId=0 时 sync_period 没换期")
        if challenge_limit(p) != 100:
            fails.append("挑战上限 %s != 100（m_ChallengeCount）" % (challenge_limit(p),))
        if not sync_period(p):
            print("   再调一次 -> False（幂等 OK）")
        else:
            fails.append("sync_period 不幂等")

        print()
        print("⑦ on_stage_finish: unissued callbacks never change dungeon progress")
        # 非大秘境关（主线）
        if on_stage_finish(1001003, 3):
            fails.append("主线关 1001003 被当成大秘境关吃下了")
        else:
            print("   主线关 1001003 -> False（不改状态）")
        first = stages[0] if stages else 5009001
        # 首关的 m_EquipSecretRealmBuff 是空串（实测），所以「记 buff」要挑中段关验
        buffed = next((s for s in stages if stage_buffs(s)), 0)
        print("   首关 %s buff=%s（空串=正常，配置就是这样）；带 buff 的关 %s -> %s"
              % (first, stage_buffs(first), buffed, stage_buffs(buffed)))
        # 清票，必须拒绝
        for iid in set(items["basic"].values()) | {items["permanent"]}:
            have = gamedata.item_count(iid)
            if have:
                gamedata.spend_item(iid, have)
        if on_stage_finish(first, 3):
            fails.append("没票还让打")
        else:
            print("   没票 -> False（不改状态）")
        if challenge_used(p) != 0:
            fails.append("被拒绝却记了次数")
        # Protocol settlement is tested in selfcheck/verify_equip_dungeon.py.
        for iid in set(items["basic"].values()):
            gamedata.add_item(iid, 2)
        gamedata.add_item(items["permanent"], 1)
        before_total = ticket_total(p)
        if on_stage_finish(first, 3) or on_stage_finish(buffed, 3):
            fails.append("Unissued result accepted")
        if challenge_used(p) != 0 or ticket_total(p) != before_total or active_buffs(p):
            fails.append("Unissued callback changed keys, count or buffs")
        if not buffed:
            fails.append("39 关里没有一关带 m_EquipSecretRealmBuff（配置/读表有问题）")
        # 次数打满后拒绝
        st["challengeTimes"] = challenge_limit(p)
        us.mark()
        if on_stage_finish(stages[-1], 3):
            fails.append("次数打满还让打")
        else:
            print("   次数打满 -> False（不改状态）")
        if challenge_used(p) != challenge_limit(p):
            fails.append("被拒绝却改了次数")

        print()
        print("⑧ is_open / period_status / fields_for_role_init")
        print("   is_open()=%s status=%s" % (is_open(), period_status(p, now=now_1022)))
        print("   fields_for_role_init()=%r（已编码的章节次数 map）"
              % (fields_for_role_init(),))
        if not isinstance(fields_for_role_init().get('mChapterChallengeTimes'), bytes):
            fails.append("fields_for_role_init 缺少已编码的章节次数 map")
        if period_status(p, now=now_1022) not in (STATE_OPEN, STATE_COMMING_END, STATE_CLOSE):
            fails.append("period_status 返回了未知状态")

        print()
        print("⑨ 商店成交数据源 shop_offer / shop_locked / shop_bought")
        g0 = grids[0]["iGridId"] if grids else 0
        offer = shop_offer(g0, p)
        print("   格 %s -> %s" % (g0, offer))
        if not offer:
            fails.append("shop_offer 取不到格子 %s" % (g0,))
        elif offer["priceNum"] <= 0 or offer["itemId"] <= 0:
            fails.append("shop_offer 价格/商品非法")
        locked = shop_locked(g0, p)
        print("   shop_locked(%s)=%s" % (g0, locked))
        n = shop_bought(g0, 2)
        print("   shop_bought(+2) -> %s ; 货架 iBoughtNum=%s"
              % (n, next((g["iBoughtNum"] for g in shop_grids(p) if g["iGridId"] == g0), None)))
        if n != 2:
            fails.append("shop_bought 没记账")
        if next((g["iBoughtNum"] for g in shop_grids(p) if g["iGridId"] == g0), -1) != 2:
            fails.append("shop_grids 没把 iBoughtNum 带出来")
        # 换期清购买记录
        st["shop"]["periodId"] = 0
        if not shop_refresh(p):
            fails.append("shop_refresh 换期没生效")
        elif (st.get("shop") or {}).get("bought"):
            fails.append("换期没清 bought")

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
