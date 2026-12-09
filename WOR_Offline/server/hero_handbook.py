# -*- coding: utf-8 -*-
"""10402 英雄图鉴字段（阶段509）—— 修「图鉴英雄都不亮」。

=================================================================
【现象】
  用户原话：「图鉴英雄都不亮」。

【根因 —— 客户端判据是 HasOwnedHeroById，而它读的字段服务端从来没发过】

  `UI/Form_HerosGuide`（英雄图鉴，功能 id 45）proto#16 的渲染循环里：

      L0220  GETTABLE R17 := R13['m_Lock_Image']
      L0223  SELF     R18 := R18:HasOwnedHeroById(R20)
      L0226  NOT      R18 := not R18
      L0227  SETTABLE R17['enabled'] := R18        ← ★ 锁图标「没有这个英雄」就显示

  即 `m_Lock_Image.enabled = not HasOwnedHeroById(baseId)`。
  proto#6 / proto#7（_RefreshHeroCollectNum / 收藏数）用的也是同一个函数。

  而 `GameData/HeroData` proto#73 `HasOwnedHeroById` 的实现只有 12 条指令：

      L0000  GETTABUP R2 := _ENV['table']
      L0001  GETTABLE R2 := R2['keyof']
      L0002  GETTABLE R3 := self['m_OwenHeroBaseId']      ← ★ 唯一数据源
      L0003  MOVE     R4 := baseId
      L0004  CALL     R2 := table.keyof(R3, R4)
      L0005  TEST     if R2 ...
      L0007  RETURN   true / false

  而 `table.keyof`（`common/functions` proto#41）是

      for k, v in pairs(t) do  if v == value then return k end  end
      return nil                ← 无 keyof 时是 **nil**，不是 false

  `m_OwenHeroBaseId` 的**唯一写入点**是 `_InitOwnHeroList`（proto#70）：

      L0000  GETTABLE R2 := R1['vOwnHeroBaseId']
      L0001  SETTABLE self['m_OwenHeroBaseId'] := R2

  也就是说：**10402 的 tag6 `vOwnHeroBaseId` 不发 ⇒ 这个表是 nil ⇒
  table.keyof(nil, x) 里的 pairs(nil) 抛错 ⇒ 被 NetworkManager 的 xpcall 吞掉
  ⇒ 那个格子的 m_Lock_Image 保持 prefab 默认态（锁着）。**

  实机旁证：`grep -n vOwnHeroBaseId WOR_Offline/server/builders.py` 零命中 ——
  `hero_list_sc` 只发了 tag0 vHeroList / tag1 vHeroTeam / tag2 iHeroListLimit
  / tag11 iHeroHistoryMaxNum，tag4~tag10 一个都没发。

=================================================================
【为什么补 10402 而不是发 20119 推送】

  另外三条路都查过，各有硬伤：

  ① `20117 Cmd_Push_AddHeroBaseData` —— 阶段478.1 实证会让客户端**多建一个实例**
     （它走 `_HandlerMessage_Push_DelHeroData` 同族的实例创建路径），
     `hero_handlers` 模块头与 `hero_growth.push_bodies` 都明确禁用它。

  ② `20119 Cmd_Push_GetNewBaseHero` —— 能写 `m_OwenHeroBaseId`
     （proto#71 L0020~L0024：`table.insert(m_OwenHeroBaseId, msg.iBaseId)`），
     但**它同时往 `m_NewHeroes[iBaseId] = 1` 塞一条**（L0012~L0019），
     那是「新英雄」红点/展示队列。给 312 个已拥有英雄全发一遍 ⇒
     进游戏弹 300 个新英雄提示。副作用不可接受。

  ③ 逐条发 10402 —— 没必要，10402 本来就一次全量下发。

  ⇒ 正解就是**把 tag6 发上去**。这是客户端自己设计的「登录时一次给全」通道。

=================================================================
【还补了哪些字段 —— 每个都有独立的读取方，缺了各自静默失效】

  tag4  mBaseIdHero       map:int,int   baseId -> 一个实例 iHeroId
      `_InitCharactorList`（proto#69 L0098~L0143）遍历它，为**没有实例**的
      baseId 造一条"壳数据"（只有 iBaseId/iHeroId，走 setmetatable）。
      缺了不影响已有实例的英雄；但「图鉴里点一个没练过的英雄看详情」会拿不到。

  tag5  mHeroLock         map:int,bool  iHeroId -> 是否锁定
      proto#69 L0144~L0158 写进 `m_CharactorLockDatas`。
      缺了 ⇒ 锁图标全灭（ HeroesGuide 的 m_Lock_Image 与英雄列表的锁标记同源）。

  tag7  vHeroStoryGetReward  vec:int     已领过「英雄故事」奖励的 baseId
      `_InitHeroStoryReward`（proto#54）直接赋值。
      缺了 ⇒ 故事奖励可以无限领（服务端会拒，但界面一直亮红点）。

  tag9  vCampHeroPerfectReward vec:int   阵营完美收集奖励已领
  tag10 vSetShowHeroId    vec:int        英雄「展示」位
  这两项缺了只是界面状态不对，不影响图鉴亮灭；为了不再出现"某处灰着"
  一并按存档真值发出。

=================================================================
【口径：vOwnHeroBaseId 装的是 baseId，不是 iHeroId】

  `HasOwnedHeroById(baseId)` 拿 baseId 去 `table.keyof` 找。
  存档里 312 个英雄有 312 个**不同**的 baseId（实例 id 才是 100011 起），
  两者数值空间完全不同 —— 发错就等于什么都没发。
  自检里专门钉了一条「发的集合 == 存档 baseId 去重集合」。

Lifetime collection fix (2026-11-09): production tag6 and faction claims use
the persisted hero_collection base-id history, not the remaining instances.
Legacy acquisition/sale counters and summon records supply recovery evidence.
Explicit hero-list fixtures retain their pure, current-roster semantics.

自检：python hero_handbook.py
"""
import os
import sys
from functools import lru_cache

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")

import proto2


def _int(v, d=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return d


@lru_cache(maxsize=1)
def faction_collect_rewards():
    """Use the same table as attribute_bonus, including newer factions."""
    import hero_cfg
    groups = {}
    for row in hero_cfg._rows("FactionCollectReward"):
        faction = _int(row.get("FactionId"))
        event = _int(row.get("EventID"))
        need = _int(row.get("m_Collect"))
        if faction > 0 and event > 0 and need > 0:
            groups.setdefault(faction, []).append((event, need))
    return {faction: tuple(sorted(rows)) for faction, rows in groups.items()}


def _claimed_camp_rewards(raw=None):
    """Normalize the persisted event-id list without changing the save."""
    if raw is None:
        try:
            import gamedata
            raw = gamedata.doc().get("camp_perfect_reward") or []
        except Exception:                                   # noqa: BLE001
            raw = []
    out = []
    seen = set()
    for value in raw or []:
        event_id = _int(value)
        if event_id <= 0 or event_id in seen:
            continue
        seen.add(event_id)
        out.append(event_id)
    return sorted(out)


def collection_base_ids():
    """Lifetime collection, recovered once from server-side acquisition facts."""
    import gamedata
    import hero_roster
    with gamedata._lock:
        data = gamedata.doc()
        record = data.get('hero_collection') or {}
        ids = {_int(value) for value in record.get('base_ids', [])}
        ids.update(_int(hero.get('iBaseId')) for hero in data.get('heroes', []))
        if record.get('version') != 1:
            # Permanent counters survive instance deletion. Do not infer
            # ownership from configuration, claimed tiers or unclaimed mail.
            counters = data.get('quests2', {}).get('c', {}).get('p', {})
            for key, value in counters.items():
                if key.startswith(('hero_get_id|base_id=', 'hero_sell|base_id=')) and _int(value) > 0:
                    ids.add(_int(key.split('=', 1)[1]))
            gacha = data.get('gacha') or {}
            for row in gacha.get('records') or []:
                ids.add(_int(row.get('baseId')))
            for row in gacha.get('history') or []:
                ids.update(_int(value) for value in row.get('ids') or [])
        # Use the effective Unit table, including imported DLC heroes.
        ids = sorted(bid for bid in ids if hero_roster.is_roster_hero(bid))
        updated = {'version': 1, 'base_ids': ids}
        if record != updated:
            data['hero_collection'] = updated
            gamedata.state.mark_dirty()
        return ids


def remember_collection(base_id=None):
    """Record acquisitions before an instance can be consumed or dismissed."""
    import gamedata
    import hero_roster
    with gamedata._lock:
        ids = collection_base_ids()
        bid = _int(base_id)
        if bid not in ids and hero_roster.is_roster_hero(bid):
            ids.append(bid)
            gamedata.doc()['hero_collection']['base_ids'] = sorted(ids)
            gamedata.state.mark_dirty()


def faction_owned_count(faction_id, heroes=None):
    """Count unique lifetime collection; explicit heroes stay a pure fixture."""
    import hero_cfg

    faction_id = _int(faction_id)
    owned = collection_base_ids() if heroes is None else own_base_ids(heroes)
    return sum(1 for base_id in owned if faction_id in hero_cfg.hero_factions(base_id))


def claimable_camp_rewards(faction_id, heroes=None, claimed=None):
    """Return eligible, not-yet-claimed event ids for a faction."""
    faction_id = _int(faction_id)
    rewards = faction_collect_rewards().get(faction_id, ())
    if not rewards:
        return []
    have = faction_owned_count(faction_id, heroes)
    claimed_set = set(_claimed_camp_rewards(claimed))
    return [event_id for event_id, need in rewards
            if have >= need and event_id not in claimed_set]


def claimable_requested_camp_rewards(event_ids, heroes=None, claimed=None):
    """Validate client-requested collection events against owned heroes."""
    reward_by_event = {
        event_id: (faction_id, need)
        for faction_id, rows in faction_collect_rewards().items()
        for event_id, need in rows
    }
    claimed_set = set(_claimed_camp_rewards(claimed))
    counts = {}
    result = []
    seen = set()
    for value in event_ids or []:
        event_id = _int(value)
        if event_id in seen or event_id in claimed_set:
            continue
        seen.add(event_id)
        reward = reward_by_event.get(event_id)
        if reward is None:
            continue
        faction_id, need = reward
        if faction_id not in counts:
            counts[faction_id] = faction_owned_count(faction_id, heroes)
        if counts[faction_id] >= need:
            result.append(event_id)
    return result


def claim_camp_reward_events(event_ids):
    """Persist eligible event ids carried by a real 10493 client request."""
    _acknowledged, newly_claimed = claim_camp_reward_events_with_ack(event_ids)
    return newly_claimed


def claim_camp_reward_events_with_ack(event_ids):
    """Return eligible requested ids for the client, including prior claims."""
    import gamedata

    with gamedata._lock:
        data = gamedata.doc()
        claimed = _claimed_camp_rewards(data.get("camp_perfect_reward") or [])
        acknowledged = claimable_requested_camp_rewards(event_ids, claimed=[])
        newly_claimed = [event_id for event_id in acknowledged
                         if event_id not in set(claimed)]
        if newly_claimed:
            data["camp_perfect_reward"] = sorted(
                set(claimed).union(newly_claimed))
            gamedata.flush()
        return acknowledged, newly_claimed


def claim_camp_rewards(faction_id):
    """Persist and return newly claimed faction-collection attribute events."""
    faction_id = _int(faction_id)
    rewards = faction_collect_rewards()
    if faction_id in rewards:
        faction_ids = [faction_id]
    elif faction_id == 0:
        # The 1.6.39 client assigns a scalar lord id to the vector field
        # ``vIds``. Its packer omits that type-mismatched value, so a real UI
        # click arrives as an empty request. Official behavior is therefore
        # represented by returning every currently claimable event.
        faction_ids = sorted(rewards)
    else:
        faction_ids = []
    return claim_camp_reward_events(
        event_id for faction in faction_ids for event_id, _ in rewards[faction])


def own_base_ids(heroes=None):
    """已拥有的 baseId 列表（去重、升序）。

    ★ 数据源是存档 `heroes[]`，不是配置表。
      配置里有 656 个 baseId 可练，只有存档里真有的才算「拥有」。
    """
    if heroes is None:
        import gamedata
        heroes = gamedata.heroes()
    out = []
    seen = set()
    for h in heroes or []:
        b = _int(h.get("iBaseId"))
        if b <= 0 or b in seen:
            continue
        seen.add(b)
        out.append(b)
    out.sort()
    return out


def base_id_first_hero(heroes=None):
    """baseId -> 第一个实例 iHeroId（多实例取 iHeroId 最小的，确定性）。"""
    if heroes is None:
        import gamedata
        heroes = gamedata.heroes()
    best = {}
    for h in heroes or []:
        b = _int(h.get("iBaseId"))
        hid = _int(h.get("iHeroId"))
        if b <= 0 or hid <= 0:
            continue
        if b not in best or hid < best[b]:
            best[b] = hid
    return best


def hero_lock_map(heroes=None):
    """iHeroId -> 是否锁定。存档没有 bLocked 时按未锁（0）算。"""
    if heroes is None:
        import gamedata
        heroes = gamedata.heroes()
    out = {}
    for h in heroes or []:
        hid = _int(h.get("iHeroId"))
        if hid <= 0:
            continue
        out[hid] = 1 if _int(h.get("bLocked")) else 0
    return out


def attribute_bonus(base_id, claimed=None):
    """Permanent attributes from claimed rewards for this hero's factions."""
    import hero_cfg
    if claimed is None:
        import gamedata
        claimed = gamedata.doc().get("camp_perfect_reward") or []
    claimed = {_int(value) for value in claimed}
    factions = set(hero_cfg.hero_factions(base_id))
    rows = hero_cfg._rows("FactionCollectReward")
    out = {}
    for row in rows:
        if (_int(row.get("FactionId")) not in factions
                or _int(row.get("EventID")) not in claimed):
            continue
        parts = str(row.get("m_Attribute") or "").split("/")
        if len(parts) == 2:
            aid, value = _int(parts[0]), _int(parts[1])
            if aid:
                out[aid] = out.get(aid, 0) + value
    return out


def _guidance():
    """存档里的 guides（英雄故事奖励已领集合）。取不到就空。"""
    try:
        import gamedata
        g = gamedata.doc().get("guides") or {}
    except Exception:                                   # noqa: BLE001
        return []
    out = []
    for k in g:
        try:
            out.append(int(k))
        except (TypeError, ValueError):
            continue
    return sorted(out)


def _show_hero_ids():
    """展示位（vSetShowHeroId）。显式空列表表示玩家已清空展示位。"""
    try:
        import gamedata
        d = gamedata.doc()
    except Exception:                                   # noqa: BLE001
        return []
    if "show_hero_ids" in d:
        raw = d.get("show_hero_ids")
    else:
        # 兼容旧存档字段；不能用 ``or``，否则玩家主动保存的空列表
        # 会被误判成“未设置”，并在下次登录时重新填入默认英雄。
        raw = d.get("set_show_hero", [])
    out = []
    for x in raw or []:
        try:
            out.append(int(x))
        except (TypeError, ValueError):
            continue
    return out


def _camp_perfect():
    """阵营完美收集奖励已领。"""
    try:
        import gamedata
        raw = (gamedata.doc().get("camp_perfect_reward") or [])
    except Exception:                                   # noqa: BLE001
        return []
    out = []
    for x in raw or []:
        try:
            out.append(int(x))
        except (TypeError, ValueError):
            continue
    return out


def handbook_fields(heroes=None, include_history=False):
    """10402 里图鉴相关的 7 个字段（tag4/5/6/7/9/10 + 顺手给的 tag3）。

    返回 dict，可直接并进 `builders.hero_list_sc` 的 vals。
    **只含稳定存在的值**：空容器不写（proto2 会整字段省略，
    与客户端 def.pack 的口径一致 —— 见 proto2._enc_fields 的注释）。
    """
    if heroes is None:
        include_history = True
        import gamedata
        heroes = gamedata.heroes()
    vals = {}

    own = collection_base_ids() if include_history else own_base_ids(heroes)
    if own:
        # ★ 这一个字段就是「图鉴亮不亮」的全部
        vals["vOwnHeroBaseId"] = own

    # ★★ [阶段511 实机取证 —— 这两个字段会让客户端**整包解包崩溃**] ★★
    #
    #  实测（客户端自己 sdp.unpack，pid 17604，2026-10-24）：
    #      tag2 only                -> OK lim=500
    #      tag2 + tag6(vec)         -> OK lim=500 own=2
    #      tag2 + tag1hero(含map)   -> OK lim=500 hl=1
    #      tag2 + **tag4(map)**     -> THROW / system error
    #      tag2 + **tag5(map)**     -> THROW / system error
    #      tag2 + 完整 40KB 包      -> THROW / system error
    #
    #  为什么：客户端 `MTTDProto.Cmd_Hero_GetList_SC.Definition` 是**纯名字数组**
    #  （12 项，`mBaseIdHero` 在第 5 位），**元素类型没有导出**。
    #  proto2.json 里这两个字段 `tc=None`，编码时只能靠 `_enc_elem_guessed`
    #  按值猜（int -> Pos），而客户端 sdp 读 map 元素的期望格式与猜的不一致
    #  ⇒ 解包抛错 ⇒ 整个 10402 被丢弃。
    #
    #  **后果远比「图鉴不亮」严重**：10402 是**整包**，它一崩，
    #  `m_CharactorHeroListLimit` 与 `m_CharactorList` 全都拿不到，
    #  于是客户端回落到 `GetDefaultHeroBagNum()`（配置 `InitialHeroBagNum` = 200）
    #  ⇒ UI 显示 `0/200`。这就是「改了容量还是 200」的真正原因。
    #
    #  实测客户端内存（同样一次会话）：
    #      m_CharactorList_n = 0
    #      m_CharactorHeroListLimit = 200      <- 来自配置兜底，不是我们发的值
    #      GetHeroBagNum() = 200 / GetMaxHeroBagNum() = 700
    #
    #  ⇒ **停发 tag4 / tag5**。图鉴亮度由 tag6 `vOwnHeroBaseId` 决定（已实测可解），
    #    与这两张 map 无关（见本模块头 §为什么补 10402 而不是发 20119）。
    #  等级/装备/战力等全部来自 tag0 的 vHeroList，不受影响。
    #
    #  `_guidance()` 等其余容器字段保持下发（都是 vec，实测无风险）。

    g = _guidance()
    if g:
        vals["vHeroStoryGetReward"] = g

    cp = _camp_perfect()
    if cp:
        vals["vCampHeroPerfectReward"] = cp

    sh = _show_hero_ids()
    if sh:
        vals["vSetShowHeroId"] = sh

    return vals


def stats(heroes=None):
    """给日志/自检用的一行统计。"""
    if heroes is None:
        import gamedata
        heroes = gamedata.heroes()
    hs = heroes or []
    own = own_base_ids(hs)
    return {
        "heroes": len(hs),
        "baseIds": len(own),
        "dupInstances": len(hs) - len(own),
        "locked": sum(1 for v in hero_lock_map(hs).values() if v),
    }


# ---------------------------------------------------------------- 自检
def _selftest():
    fails = []

    def chk(cond, msg, extra=""):
        if cond:
            print("   [OK] %s %s" % (msg, extra))
        else:
            print("   [!!] %s %s" % (msg, extra))
            fails.append(msg)

    print("① 判据链：proto 里 vOwnHeroBaseId 的类型")
    sp = proto2.sc_spec(10402)
    fields = {f["name"]: f["tag"] for f in (sp or {}).get("fields") or []}
    chk(fields.get("vOwnHeroBaseId") == 6,
        "vOwnHeroBaseId 在 tag6", fields.get("vOwnHeroBaseId"))
    chk(fields.get("mBaseIdHero") == 4, "mBaseIdHero 在 tag4")
    chk(fields.get("mHeroLock") == 5, "mHeroLock 在 tag5")

    print()
    print("② 空英雄表：不发英雄拥有字段（账号级记录仍可保留）")
    empty_fields = handbook_fields([])
    chk("vOwnHeroBaseId" not in empty_fields,
        "空英雄表不发 vOwnHeroBaseId", empty_fields)

    print()
    print("③ 正常档：baseId 去重、升序、不含 iHeroId")
    hs = [
        {"iHeroId": 100011, "iBaseId": 2004},
        {"iHeroId": 100012, "iBaseId": 2004},     # 同 baseId 的第二个实例
        {"iHeroId": 100013, "iBaseId": 2001, "bLocked": 1},
        {"iHeroId": 100014, "iBaseId": 2007},
    ]
    v = handbook_fields(hs)
    own = v.get("vOwnHeroBaseId") or []
    chk(own == [2001, 2004, 2007], "去重 + 升序", own)
    chk(100011 not in own, "装的是 baseId，不是 iHeroId")
    # ★ [阶段511] tag4/tag5 已停发（实机证明它们让客户端整包解包崩溃）
    chk("mBaseIdHero" not in v, "不再下发 tag4 mBaseIdHero（会让客户端解包崩溃）", list(v))
    chk("mHeroLock" not in v, "不再下发 tag5 mHeroLock（同上）", list(v))

    print()
    print("④ 编码：tag6 真的写进字节（vec 只有非空才写）")
    body = proto2.enc_wrap(10402, dict(v, vHeroList=[], iHeroListLimit=200))
    chk(isinstance(body, (bytes, bytearray)) and len(body) > 8, "有字节", len(body))
    from sdp import T_VEC, T_MAP
    # ★ header 的编码是 (type << 4) | tag —— 由 w_header 实测，不是 (tag<<4)|type。
    #   验证：外层 SBeg(0) 写成 0x70 = (T_SBEG=7)<<4 | 0；tag0 POS 写成 0x02。
    want = ((T_VEC << 4) | 6) & 0xFF          # vec, tag6
    chk(want in bytes(body), "字节里出现 tag6 的 vec header 0x%02x" % want,
        "len=%d" % len(body))
    # 比 header 更硬的判据：三个 baseId 的 varint **按元素格式连排**
    # 每个 vec 元素是 tag0(POS) 头 0x00 + varint，2001/2004/2007 = d1 0f / d4 0f / d7 0f
    seq = bytes([0x00, 0xD1, 0x0F, 0x00, 0xD4, 0x0F, 0x00, 0xD7, 0x0F])
    chk(seq in bytes(body), "三个 baseId 按元素格式连排", seq.hex(" "))
    pos = bytes(body).index(bytes([want]))
    chk(bytes(body)[pos + 1] == 3, "vec 元素个数 = 3", bytes(body)[pos + 1])
    # ★ [阶段511] tag4/tag5 **必须不在**字节里 —— 它们是整包解包崩溃的根因。
    #   反向断言比正向更能防回归：以后谁再补回来，这条立刻红。
    chk(((T_MAP << 4) | 4) & 0xFF not in bytes(body), "tag4 map header 不在字节里")
    chk(((T_MAP << 4) | 5) & 0xFF not in bytes(body), "tag5 map header 不在字节里")
    # 空表时整字段不写（与客户端 def.pack 一致）
    body2 = proto2.enc_wrap(10402, {"vHeroList": [], "iHeroListLimit": 200})
    chk(want not in bytes(body2), "空表时 tag6 一个字节都不写", len(body2))

    print()
    print("⑤ 阵营收集奖励：门槛、去重、回包")
    all_events = [event_id for rows in faction_collect_rewards().values()
                  for event_id, _need in rows]
    chk(len(all_events) == len(set(all_events)) and 110001 in all_events,
        "事件 ID 唯一，包含暮影之刃", len(all_events))
    import hero_cfg
    faction_101 = [base_id for base_id in hero_cfg.hero_ids()
                   if 101 in hero_cfg.hero_factions(base_id)]
    hs4 = [{"iBaseId": base_id} for base_id in faction_101[:4]]
    hs4.append({"iBaseId": faction_101[0]})  # duplicate instance, not a fifth hero
    hs8 = [{"iBaseId": base_id} for base_id in faction_101[:8]]
    chk(faction_owned_count(101, hs4) == 4,
        "重复实例不重复增加收集数", faction_owned_count(101, hs4))
    chk(claimable_camp_rewards(101, hs4, []) == [101001],
        "收集 4 人只解锁第一档", claimable_camp_rewards(101, hs4, []))
    chk(claimable_camp_rewards(101, hs8, [101001]) == [101002],
        "已领第一档后只返回新达到的第二档",
        claimable_camp_rewards(101, hs8, [101001]))
    requested = claimable_requested_camp_rewards(
        [101001, 101002, 101003, 999999, 101002], hs8, [101001])
    chk(requested == [101002],
        "真实请求事件逐项校验：已领/未达标/非法/重复均过滤", requested)
    reward_body = proto2.enc_wrap(10494, {"vIds": [101001, 101002]})
    chk(isinstance(reward_body, (bytes, bytearray)) and
        ((T_VEC << 4) | 0) in bytes(reward_body),
        "10494.vIds 按 vec<int> 编码", len(reward_body))

    print()
    print("⑥ 真实存档（只读）：312 个英雄 -> 312 个 baseId")
    try:
        import json
        import state
        p = state.SAVE_PATH
        if not os.path.exists(p):
            print("   (跳过：%s 不存在)" % p)
        else:
            d = json.load(open(p, encoding="utf-8"))
            pl = d.get("player") or d
            hs2 = pl.get("heroes") or []
            st = stats(hs2)
            print("   %s" % st)
            chk(st["heroes"] == 0 or st["baseIds"] > 0,
                "baseId 集合非空", st["baseIds"])
            if hs2:
                chk(st["baseIds"] <= st["heroes"], "去重后不超过实例数")
                v2 = handbook_fields(hs2)
                chk(len(v2.get("vOwnHeroBaseId") or []) == st["baseIds"],
                    "handbook_fields 与 stats 一致")
                ids = {int(h["iHeroId"]) for h in hs2}
                chk(not (set(v2.get("vOwnHeroBaseId") or []) & ids),
                    "vOwnHeroBaseId 与 iHeroId 空间不重叠")
    except Exception as e:                              # noqa: BLE001
        print("   (跳过：%r)" % (e,))

    print()
    if fails:
        print("自检失败 %d 项：%s" % (len(fails), fails))
        sys.exit(1)
    print("ALL PASS")


if __name__ == "__main__":
    _selftest()
