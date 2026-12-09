# -*- coding: utf-8 -*-
"""阶段500 · T10 **装备产出链**（客户第 4 项「获取装备」的唯一通道）。

=================================================================
【客户原话】「获取装备」
【改之前的状态】全项目**一条装备产出通道都没有** —— 装备只能靠 GM 面板发：
  · `Cmd_FinishChallengeInfoSC`（10606）**有 tag18 `vEquipReward`**，
    而 `handlers.h_stage_finish` 从阶段463 到 499 **一次都没填过**它
  · `10641/10642 Cmd_Stage_ExchangeGearDungeonTicket` 没有 handler
  · 唯一写过装备的地方是 `gamedata.DEFAULT_EQUIP_IDS`（开局送 8 件）

=================================================================
【装备 id 到底从哪来 —— 逐条查证的结果，不是猜的】
  `cfg469.drop_group_items(4006001)` 解出 `[(400011, 1)]` —— 这是**宝箱/选择器**，
  不是装备实例。顺着它查下去，真正的链路是**四跳**：

    Stage.m_DropGroupId            "3000739 100000000 "（第二段是权重，不是数量）
      -> DropGroup.m_DropGroupItemIcon   "400011,1,10003;"   （itemId,num[,权重]）
      -> Item.m_ItemType == 9            选择器道具：「随机获得武器、胸甲部位」
         Item.m_EquipSuitShow             "710800;711000;711100;711200;"（套装 id）
         或 DropGroup.m_EquipSuitIcon     "710100,1;710200,1;"（选择器自己不限定部位时用它）
      -> EquipSuit.m_SuitEquipid 中明确列出的普通成员（必须同时存在于 EquipBase）

  【实测的六条真值】
    400011 / 400012  m_ItemType=9  m_EquipSuitShow=''  → 用掉落组的套装列
    400013  m_EquipSuitShow='710800;711000;711100;711200;'          （武器/胸甲）
    400014  m_EquipSuitShow='720300;720600;...;721600;'             （手镯/项链/戒指）
    400015/400016 同上，是更高级的一套
    2026-11-09 更正：不能按 EquipBase 的套装字段反查全部变体。
    710800 的普通成员只有 [710801,710802]；另14个同套装ID包含固定优质词条，
    是特定奖励/脚本变体，不能等概率混进普通掉落。显式指定的特殊装备奖励仍保留。

  ⚠️ `cfg469.drop_group_items()` 有个解析坑（阶段493 留下的）：
     它按**空格**切 `m_DropGroupItemIcon`，而 muf 导出是**逗号/分号**格式
     （`"400013,1,10008;400013,1,10006;"`）。于是 5009001 被切成
     `[(10008, 400013), (1, 10006)]` 这种**倒过来的怪对** ——
     直接拿来发装备会发出 `10008`（暗夜宝石）当装备。
     所以本模块**不走它**，直接读 muf 原表 `union_cfg.split_triples()`。

  ⚠️ 找不到真实装备 id 时**绝不自造 id**（客户端查不到配置 = 背包里一条空条目）。
     宁可本关不掉装备，并在日志里明确打印「掉落组里没有装备 id」。

=================================================================
【各章节的真实产出（诚实清单，没有兜底乱发）】
  3001 装备副本I    4006xxx  → 400011 → 套装 710100/710200   ✅ 掉装备
  3002 装备副本II   4007xxx  → 400012 → 套装 721700/721800   ✅
  3003 装备副本III  4008xxx  → 400012 → 套装 720100/720200   ✅
  3011 装备地下城I  5009xxx  → 400013/400014 → 明确套装池  ✅
  3012 装备地下城II 50091xx  → 同上（周期轮换，同掉落组）   ✅
  3013 装备地下城III 50092xx → 同上                         ✅
  主线 1001~1011（152 关）：`m_DropGroupId` 为空的关卡占多数，
  有掉落组的也只给道具（金币/精魂/材料），**一件装备都没有** —— 见 `drop_equip_for_stage`
  的空返回，那是配置真值，不是缺失。

=================================================================
【本模块提供的四件事】
  ① `h_exchange_ticket`  10641 -> 10642  万能钥匙 214 兑换章节钥匙 215/216/217
  ② `drop_equip_for_stage(stage_id) -> [(itemId, num)]`   纯查询，无副作用
  ③ `finish_reward(stage_id, score) -> list[CmdIDNum]`    给 10606 tag18 用的展示行
  ④ `on_stage_finish(stage_id, score, ctx)` **总入口**（handlers.h_stage_finish 调它）
     返回 `(vEquipReward 列表, 日志)`，并把新建实例塞进 `ctx["equip_push"]`
     —— 20114 由 `equip_handlers.pushes` 统一发，**本模块绝不自己发 20114**。

【票的真值（CommonConfig，718 键里翻出来的）】
    EquipSecretRealmBasicTicket      "3011,215;3012,216;3013,217"  地下城之钥 I/II/III
    EquipSecretRealmPermanentTicket  214                          万能钥匙
    10641 请求带目标钥匙 ID 和数量；兑换按 214 -> 215/216/217 一比一扣发，
    不花钻石，也不受旧版钻石购买次数记录限制。

自检：python equip_drop.py
"""
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import builders
import cfg469
import equip_cfg
import equip_store
import equip_sys
import gamedata
import proto2
import union_cfg
import union_state as us
from sdp import T_POS, T_SBEG, parse_struct

sys.stdout.reconfigure(encoding="utf-8")

# ---------------------------------------------------------------- 常量
OP_EXCHANGE_CS, OP_EXCHANGE_SC = 10641, 10642

# 装备本 = RaidType 2（RaidType.m_RaidTypeID=2 的 m_SubEntry 是 201~206，
# RaidSubEntry.m_RelationChapterID 正好是这 6 个章节）。见模块头。
EQUIP_CHAPTERS = (3001, 3002, 3003, 3011, 3012, 3013)

# Local material policy: per-clear chance caps at the chapter's highest layer.
MATERIAL_CHANCE_DIVISORS = {214: 4, 10004: 5, **dict.fromkeys(range(35170, 35176), 10)}
SLAB_DROP_CHANCE = (1, 30)

# Item.m_ItemType == 9 = 「随机获得某部位装备」的选择器道具
ITEM_TYPE_EQUIP_SELECT = 9

# Generic ItemType=9 selectors that do not carry m_EquipSuitShow.  They are
# still real equipment selectors, not inventory materials.
_SELECTOR_TYPES = {
    400006: (0,), 400007: (1,),
    400008: (2,), 400009: (3,), 400010: (4,),
    400011: (0, 1), 400013: (0, 1), 400015: (0, 1),
    400012: (2, 3, 4), 400014: (2, 3, 4), 400016: (2, 3, 4),
}

# 单次通关最多发几件（配置每关 1~4 个选择器；封顶防手滑写坏配置炸背包）
MAX_PER_CLEAR = int(os.environ.get("WOR_EQUIP_DROP_MAX", "4") or 4)

# 装备本每次通关的装备件数概率（百分比）。
# 1 件与 3 件相同，2 件略高，4 件保留为低概率惊喜；可用环境变量覆盖，
# 例如 WOR_EQUIP_DROP_COUNT_WEIGHTS=1:25,2:40,3:25,4:10。
_COUNT_WEIGHTS_RAW = os.environ.get(
    "WOR_EQUIP_DROP_COUNT_WEIGHTS", "1:30,2:35,3:30,4:5"
)


def _parse_count_weights(raw):
    out = []
    for token in str(raw or "").replace(";", ",").split(","):
        try:
            count, weight = token.split(":", 1)
            count, weight = int(count), int(weight)
        except (TypeError, ValueError):
            continue
        if 1 <= count <= MAX_PER_CLEAR and weight > 0:
            out.append((count, weight))
    return out or [(1, 30), (2, 35), (3, 30), (4, 5)]


DROP_COUNT_WEIGHTS = _parse_count_weights(_COUNT_WEIGHTS_RAW)

# Newly unlocked star tiers are intentionally rare.  The values are relative
# multipliers applied from the current chapter floor: a 4-star unlock is still
# attainable, while a newly introduced legendary/high-star tier is not half of
# the loot as it was when all configured star groups were treated equally.
RARITY_STEP_MULTIPLIER = {
    1: 1.0,
    2: 1.0,
    3: 1.0,
    4: 0.25,
    5: 0.05,
    6: 0.05,
    7: 0.04,
    8: 0.02,
}

# 每枚万能钥匙（214）兑换一枚对应章节钥匙（215/216/217）。

_rng = random.Random(os.environ.get("WOR_EQUIP_DROP_SEED") or None)

_cache = {}


# ---------------------------------------------------------------- 小工具
def _int(v, default=0):
    try:
        if isinstance(v, bool):
            return default
        return int(v)
    except (TypeError, ValueError):
        return default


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


def _arg(fields, tag, default=0):
    for f in fields:
        if f.tag == tag and f.typ == T_POS:
            return int(f.value)
    return default


def _stage_map():
    if "stage" not in _cache:
        _cache["stage"] = union_cfg.by_key("Stage", "m_StageId")
    return _cache["stage"]


def _item_map():
    if "item" not in _cache:
        _cache["item"] = union_cfg.by_key("Item", "m_ItemId")
    return _cache["item"]


def _drop_map():
    if "drop" not in _cache:
        _cache["drop"] = union_cfg.by_key("DropGroup", "m_DropGroupId")
    return _cache["drop"]


def equip_base_ids():
    """EquipBase 里**真实存在**的全部 itemId（集合）。

    ★ 判存在性只能用这张表：`cfg469.equip(710500)` 返回 None（它只认 100101 段），
      而 710500 段有 1913 件装备在 EquipBase 里。
    """
    if "eqbase" not in _cache:
        _cache["eqbase"] = {_int(e.get("m_Equipid")) for e in equip_cfg.equip_base_all()}
    return _cache["eqbase"]


# ---------------------------------------------------------------- 关卡 -> 掉落组
def stage_row(stage_id):
    sid = _int(stage_id)
    if sid <= 0:
        return {}
    row = _stage_map().get(sid)
    if row:
        return row
    return cfg469.stage(sid) or {}


def stage_chapter(stage_id):
    return _int(stage_row(stage_id).get("m_ChapterId"))


def is_equip_stage(stage_id):
    """这一关是不是「装备本」（章节落在 3001/3002/3003/3011/3012/3013）。"""
    return stage_chapter(stage_id) in EQUIP_CHAPTERS


def drop_group_of(stage_id):
    """`Stage.m_DropGroupId` 第一段（掉落组 id）-> DropGroup 行 dict；没有返回 {}。

    第二段是**权重**（1e8 量级），当数量解析会得出「一关掉五千万个」——见 cfg469 注释。

    ⚠️ 分隔符**两张表不一样**：cfg469.json 是空格（"3000739 100000000 "），
       muf 原表是逗号分号（"3000739,100000000;"）。只切空格会在 muf 上得 0。
    """
    raw = stage_row(stage_id).get("m_DropGroupId")
    gid = 0
    if isinstance(raw, (list, tuple)) and raw:
        gid = _int(raw[0])
    elif raw is not None:
        toks = str(raw).replace(";", ",").replace(" ", ",").split(",")
        gid = next((_int(t) for t in toks if _int(t) > 0), 0)
    if gid <= 0:
        return {}
    return _drop_map().get(gid) or {}


def stage_suits(stage_id):
    """掉落组里配的套装池 `DropGroup.m_EquipSuitIcon` -> [suitId]。"""
    g = drop_group_of(stage_id)
    return [s for s, _n in _number_rows(g.get("m_EquipSuitIcon"), 2) if s > 0]


def _number_rows(value, width):
    """Read delimited exports or the native whitespace-flattened format."""
    if isinstance(value, (list, tuple)):
        return [tuple(int(v) for v in row[:width]) for row in value
                if isinstance(row, (list, tuple)) and len(row) >= width]
    text = str(value or "").strip()
    if not text:
        return []
    if "," in text or ";" in text:
        rows = []
        for segment in text.split(";"):
            if not segment.strip():
                continue
            values = segment.replace(",", " ").split()
            if len(values) != width:
                raise ValueError("invalid %d-column equipment config: %r" % (width, segment))
            rows.append(tuple(int(v) for v in values))
        return rows
    values = [int(v) for v in text.split()]
    if len(values) % width:
        raise ValueError("incomplete %d-column equipment config: %r" % (width, value))
    return [tuple(values[i:i + width]) for i in range(0, len(values), width)]


def _drop_icon_rows(value):
    """Native previews use two fields for materials, three for equipment."""
    if isinstance(value, (list, tuple)):
        return [(int(row[0]), int(row[1]), int(row[2]) if len(row) > 2 else 0)
                for row in value if isinstance(row, (list, tuple)) and len(row) >= 2]
    text = str(value or "").strip()
    if not text:
        return []
    if "," in text:
        return union_cfg.split_triples(text)
    if ";" in text:
        return [row for segment in text.split(";") for row in _drop_icon_rows(segment)]
    tokens = [int(v) for v in text.split()]
    rows, index = [], 0
    while index < len(tokens):
        if index + 1 >= len(tokens):
            raise ValueError("incomplete equipment preview: %r" % value)
        iid, num = tokens[index:index + 2]
        index += 2
        group_id = 0
        if iid in equip_base_ids() or is_equipment_selector(iid):
            if index >= len(tokens) or not equip_cfg.star_vice_weight(tokens[index]):
                raise ValueError("missing equipment rarity group for %d" % iid)
            group_id = tokens[index]
            index += 1
        rows.append((iid, num, group_id))
    return rows


def _suit_drop_ids(suit_id):
    # EquipBase also contains scripted fixed-affix/reward variants. Only the
    # suit's explicit member list defines its normal selector/drop candidates.
    suit = equip_cfg.suit(suit_id) or {}
    return [int(iid) for iid in (suit.get("m_SuitEquipid") or [])
            if int(iid) in equip_base_ids()]


def _ordinary_drop_ids():
    if "ordinary_drop_ids" not in _cache:
        _cache["ordinary_drop_ids"] = {
            iid for suit_id in equip_cfg.cfg()["suit"] for iid in _suit_drop_ids(suit_id)}
    return _cache["ordinary_drop_ids"]


def _pool_of(item_id, fallback_suits):
    """一个掉落 id -> 它能开出的**真实装备 id** 列表（可能为空）。

    三种情况：
      · 本身就是 EquipBase 里的装备 -> 就它自己
      · Item.m_ItemType == 9（选择器）-> m_EquipSuitShow 的套装展开；
        选择器自己不限定部位（串为空）-> 用掉落组的套装列
      · 其它（材料/货币/未鉴定武器 3706 这种 ItemType=46）-> 空，不塞进装备奖励
    """
    iid = _int(item_id)
    base = equip_base_ids()
    if iid in base:
        return [iid]
    row = _item_map().get(iid)
    if not row:
        return []
    if _int(row.get("m_ItemType")) != ITEM_TYPE_EQUIP_SELECT:
        return []
    raw_suits = row.get("m_EquipSuitShow")
    suits = ([_int(v) for v in raw_suits] if isinstance(raw_suits, (list, tuple)) else
             [_int(v) for v in str(raw_suits or "").replace(",", " ").replace(";", " ").split()])
    suits = suits or list(fallback_suits)
    if not suits:
        # Standalone selectors are used by quests and item-use messages, where
        # there is no DropGroup to provide the fallback suit list.
        suits = [iid] if _suit_drop_ids(iid) else []
    pool, seen = [], set()
    for s in suits:
        for e in _suit_drop_ids(s):
            e = _int(e)
            if e in base and e not in seen:
                seen.add(e)
                pool.append(e)
    if not pool and not suits:
        types = _SELECTOR_TYPES.get(iid)
        if types:
            for equip_type in types:
                for e in equip_cfg.equips_by_type(equip_type):
                    e = _int(e)
                    if e in _ordinary_drop_ids() and e not in seen:
                        seen.add(e)
                        pool.append(e)
        elif 102100 <= iid <= 102300:
            pool = sorted(_ordinary_drop_ids())
    return pool


def is_equipment_selector(item_id):
    """Whether an Item row is a selector that should never enter the bag."""
    row = _item_map().get(_int(item_id)) or {}
    return _int(row.get("m_ItemType")) == ITEM_TYPE_EQUIP_SELECT


def selector_star(item_id):
    """Map standalone rarity selectors to the equipment star they promise."""
    quality = _int((_item_map().get(_int(item_id)) or {}).get("m_Quality"))
    return quality if 3 <= quality <= equip_sys.STAR_MAX else 3


def roll_selector(item_id, count=1):
    """Resolve a standalone equipment selector into real item/star pairs."""
    iid = _int(item_id)
    if not is_equipment_selector(iid):
        return []
    pool = _pool_of(iid, ())
    if not pool:
        return []
    star = selector_star(iid)
    return [(int(_rng.choice(pool)), int(star)) for _ in range(max(1, _int(count, 1)))]


def _star_candidates(rows):
    """Build the rarity pool for each equipment selector in one drop group.

    ``m_DropGroupItemIcon`` can list the same selector more than once with
    different ``EquipStarViceWeight`` ids.  Those rows are separate reward
    slots, while the group ids describe the possible rarity rolls for that
    selector.  Treating every row as an unconditional rarity is what made
    stages such as 4006008 always produce one 3-star and one 4-star item.
    """
    pools = {}
    for item_id, _num, group_id in rows:
        iid = _int(item_id)
        gid = _int(group_id)
        if iid <= 0 or gid <= 0:
            continue
        group = equip_cfg.star_vice_weight(gid) or {}
        for star, weight in group.get("m_StarWeighted", []):
            star, weight = _int(star), _int(weight)
            if equip_sys.STAR_MIN <= star <= equip_sys.STAR_MAX and weight > 0:
                pools.setdefault(iid, []).append((star, weight, gid))
    return pools


def _stage_layer(stage_id):
    """Return the displayed layer number within an equipment chapter."""
    sid = _int(stage_id)
    layer = sid % 100
    return layer if layer > 0 else sid


def _configured_stage_stars(stage_id):
    """Read the configured equipment stars for one stage without rolling."""
    g = drop_group_of(stage_id)
    if not g:
        return []
    suits = stage_suits(stage_id)
    stars = []
    for iid, _num, group_id in _drop_icon_rows(g.get("m_DropGroupItemIcon")):
        if not _pool_of(iid, suits):
            continue
        group = equip_cfg.star_vice_weight(group_id) or {}
        stars.extend(
            _int(star) for star, weight in group.get("m_StarWeighted", [])
            if equip_sys.STAR_MIN <= _int(star) <= equip_sys.STAR_MAX and _int(weight) > 0
        )
    return stars


def stage_rarity_floor(stage_id):
    """Return the monotonic minimum star allowed at this chapter layer.

    The client tables already move rarity upward by layer, but some later
    groups still contain an older low-star fallback.  The floor is the highest
    configured minimum reached by any earlier layer in the same equipment
    chapter, so a higher layer can never regress to an earlier layer's minimum.
    """
    sid = _int(stage_id)
    if not is_equip_stage(sid):
        return equip_sys.STAR_MIN
    cache = _cache.setdefault("rarity_floor", {})
    if sid in cache:
        return cache[sid]
    chapter = stage_chapter(sid)
    layer = _stage_layer(sid)
    floor = equip_sys.STAR_MIN
    for other in _stage_map():
        if stage_chapter(other) != chapter or _stage_layer(other) > layer:
            continue
        stars = _configured_stage_stars(other)
        if stars:
            floor = max(floor, min(stars))
    cache[sid] = floor
    return floor


def _rarity_multiplier(star, floor):
    """Return the cumulative rarity penalty above the chapter floor."""
    star, floor = _int(star), _int(floor)
    if star <= floor:
        return 1.0
    multiplier = 1.0
    for tier in range(floor + 1, star + 1):
        multiplier *= float(RARITY_STEP_MULTIPLIER.get(tier, 0.02))
    return multiplier


def _choose_drop_count():
    """Roll the number of equipment instances granted by one clear."""
    counts, weights = zip(*DROP_COUNT_WEIGHTS)
    return int(_rng.choices(counts, weights=weights, k=1)[0])


# ---------------------------------------------------------------- 掉落引擎
def roll_equipment(stage_id):
    """Resolve item and rarity together; the icon's third field is a group ID.

    DropGroup preview rows list EquipStarViceWeight IDs, not generic weights:
    10003 -> rare, 10004 -> epic, 10005 -> legendary. Repeated rows for the
    same selector are reward slots; when they expose different rarity groups,
    each slot rolls from the union of those groups using the configured
    ``m_StarWeighted`` values. The number of equipment instances is then
    rolled from ``DROP_COUNT_WEIGHTS`` (1/2/3/4 by default). This removes the
    offline server's old deterministic one-blue/one-purple/two-item result
    while preserving stage limits and equipment pools.
    """
    sid = _int(stage_id)
    if not is_equip_stage(sid):
        return []
    g = drop_group_of(sid)
    if not g:
        return []
    suits = stage_suits(sid)
    icon_rows = _drop_icon_rows(g.get("m_DropGroupItemIcon"))
    rarity_floor = stage_rarity_floor(sid)
    rarity_pools = {
        iid: [
            (star, weight * _rarity_multiplier(star, rarity_floor), group_id)
            for star, weight, group_id in candidates
            if star >= rarity_floor
        ]
        for iid, candidates in _star_candidates(icon_rows).items()
    }
    slot_options = []
    for iid, num, group_id in icon_rows:
        pool = _pool_of(iid, suits)
        if not pool:
            continue
        candidates = rarity_pools.get(_int(iid), [])
        if not candidates:
            # A malformed/out-of-date client table must not create an empty
            # drop. Use the highest configured candidate as a conservative
            # fallback and keep the issue visible in the server log.
            candidates = _star_candidates([(iid, num, group_id)]).get(_int(iid), [])
            if not candidates:
                raise ValueError("stage %d has no valid equipment star group %d" % (sid, group_id))
            print("[equip_drop] 关卡 %d 星级组 %d 低于层级下限 %d，使用最高可用星级"
                  % (sid, _int(group_id), rarity_floor))
        for _ in range(max(1, min(_int(num, 1), MAX_PER_CLEAR))):
            # Selectors and rarity are one weighted option. This prevents a
            # selector containing only a newly unlocked high star from
            # bypassing the rarity penalty at the selector-choice step.
            for star, weight, selected_group in candidates:
                if weight > 0:
                    slot_options.append((int(iid), pool, star, weight, selected_group))
    if not slot_options:
        print("[equip_drop] 关卡 %d（章节 %d）的掉落组 %s 里没有装备 id —— 本关不掉装备"
              % (sid, stage_chapter(sid), g.get("m_DropGroupId")))
        return []

    out = []
    drop_count = _choose_drop_count()
    for _ in range(drop_count):
        iid, pool, star, _weight, selected_group = _rng.choices(
            slot_options, weights=[option[3] for option in slot_options], k=1
        )[0]
        out.append({"item_id": _rng.choice(pool), "star": star,
                    "star_group": int(selected_group), "selector": iid})
    if not out:
        print("[equip_drop] 关卡 %d（章节 %d）的掉落组 %s 里没有装备 id —— 本关不掉装备"
              % (sid, stage_chapter(sid), g.get("m_DropGroupId")))
        return []
    return out


def drop_equip_for_stage(stage_id):
    """Compatibility summary of resolved equipment rolls; does not grant gear."""
    agg = {}
    for row in roll_equipment(stage_id):
        iid = row["item_id"]
        agg[iid] = agg.get(iid, 0) + 1
    return sorted(agg.items())


def material_chance_ratio(stage_id, item_id):
    """Return the extra item gate as (numerator, denominator), or None."""
    divisor = MATERIAL_CHANCE_DIVISORS.get(int(item_id))
    if divisor is None:
        return None
    stage = stage_row(stage_id)
    chapter = _int(stage.get("m_ChapterId"))
    if chapter not in EQUIP_CHAPTERS:
        return None
    # Secret dungeons have nonsequential IDs; their displayed order is explicit.
    layer = max(1, _int(stage.get("m_StageOrder")) or _stage_layer(stage_id))
    maxima = _cache.setdefault("material_max_layer", {})
    if chapter not in maxima:
        maxima[chapter] = max(
            (max(1, _int(row.get("m_StageOrder")) or _stage_layer(sid))
             for sid, row in _stage_map().items()
             if _int(row.get("m_ChapterId")) == chapter), default=layer)
    highest = max(1, maxima[chapter])
    return min(layer, highest), divisor * highest


def material_rewards_for_stage(stage_id):
    """Roll materials from every stage group; gear uses its instance path."""
    if not is_equip_stage(stage_id):
        return None
    stage = stage_row(stage_id)
    configured = _number_rows(stage.get("m_DropGroupId"), 2)
    if not configured:
        return []
    scale = _int(stage.get("m_AllDropWeight"))
    if scale <= 0:
        raise ValueError("Equipment stage has no positive drop weight scale: %d" % stage_id)
    # Dungeon crystals appear both in CommonDrop and in the DropGroup preview;
    # these describe one payout, not two independent currency rewards.
    common_crystals = (stage_chapter(stage_id) in (3011, 3012, 3013) and
                       any(i == 213 for i, _ in cfg469.stage_rewards(stage_id).get('common_drop', [])))
    totals = {}
    for gid, weight in configured:
        if not 0 <= weight <= scale:
            raise ValueError("Invalid equipment material group weight: %d" % gid)
        group = _drop_map().get(gid)
        if group is None:
            raise ValueError("Missing equipment material drop group: %d" % gid)
        if weight <= 0:
            continue
        icon_rows = _drop_icon_rows(group.get("m_DropGroupItemIcon"))
        # Only dedicated slab groups receive the requested rate override.
        # Keep every unrelated group and unconfigured stage unchanged.
        if icon_rows and all(56307 <= iid <= 56317 for iid, _num, _param in icon_rows):
            weight = scale * SLAB_DROP_CHANCE[0] // SLAB_DROP_CHANCE[1]
        # Later groups are independent material payouts, not alternatives
        # to the first (equipment) group used by roll_equipment.
        if weight < scale and _rng.randint(1, scale) > weight:
            continue
        ranges = {iid: (lo, hi) for iid, lo, hi in
                  _number_rows(group.get("m_ItemIconNum"), 3)
                  if lo > 0 and hi >= lo}
        for iid, num, _param in icon_rows:
            if iid == 213 and common_crystals:
                continue
            if iid in equip_base_ids() or is_equipment_selector(iid):
                continue
            if iid in ranges:
                # The export provides endpoints, not the official distribution.
                num = _rng.randint(*ranges[iid])
            if iid > 0 and num > 0:
                totals[iid] = totals.get(iid, 0) + num
    out = []
    for iid, num in sorted(totals.items()):
        ratio = material_chance_ratio(stage_id, iid)
        # Gate once per item per clear, not per copy/group, so duplicate rows
        # cannot exceed the requested chance cap. Preserve quantities on a hit.
        if ratio is not None and _rng.randint(1, ratio[1]) > ratio[0]:
            continue
        out.append((iid, num))
    return out


def finish_reward(stage_id, score):
    """10606 tag18 `vEquipReward` 要用的元素（`builders.item` 形态）。

    **纯展示**：不建实例、不写存档。要真发装备请调 `on_stage_finish`。
    """
    if _int(score) <= 0:
        return []
    return [builders.item(iid, num) for iid, num in drop_equip_for_stage(stage_id)]


def on_stage_finish(stage_id, score, ctx=None):
    """**总入口**：`handlers.h_stage_finish` 通关结算时调它。

    返回 `(vEquipReward 列表, 日志字符串)`：
      · List rows use builders.item(itemId, equipUid), the native battle contract.
      · 实例已经建好并塞进 `ctx["equip_push"]["update"]`，
        20114 由 `equip_handlers.pushes` 转，**本模块不发推送**
    """
    sid = _int(stage_id)
    if _int(score) <= 0:
        return ([], "装备掉落：未通关不动")
    rolls = roll_equipment(sid)
    if not rolls:
        return ([], "装备掉落：本关无装备（章节 %d）" % stage_chapter(sid))

    made, failed = [], []
    for row in rolls:
        iid = row["item_id"]
        try:
            made.append(equip_store.create(iid, star=row["star"], level=0,
                _persist=False, _dropStage=sid, _dropStarGroup=row["star_group"]))
        except Exception as e:  # noqa: BLE001
            failed.append((iid, repr(e)))
    if failed:
        if ctx is not None and ctx.get('_equip_dungeon_settlement'):
            raise RuntimeError('Equipment dungeon drop construction failed: %r' % failed)
        print("[equip_drop] 建实例失败（已跳过，不影响通关）：%s" % failed[:3])
    if not made:
        return ([], "装备掉落：本关装备建实例失败（详见 stderr）")

    if ctx is not None:
        box = ctx.setdefault("equip_push", {})
        box.setdefault("update", []).extend(made)

    st = us.equip_drop()
    st["lastDrop"] = {"stage": sid, "chapter": stage_chapter(sid),
                      "items": [[int(e["iItemId"]), 1] for e in made],
                      "stars": [int(e["iStarLvl"]) for e in made],
                      "uids": [int(e.get("iItemUid") or 0) for e in made],
                      "ts": us.now()}
    us.mark()
    # Persist the whole drop batch once, not the full player save per item.
    gamedata.flush()

    got = {}
    for e in made:
        got[_int(e.get("iItemId"))] = got.get(_int(e.get("iItemId")), 0) + 1
    # Native BattleEnd._SetDropItems and CommonItemNew interpret equipment
    # iNum as its UID, not quantity. One row per instance, even for the same ID.
    rows = [builders.item(int(e["iItemId"]), int(e["iItemUid"])) for e in made]
    return (rows, "装备掉落：章节%d 关卡%d 出 %d 件 %s"
                  % (stage_chapter(sid), sid, len(made), sorted(got.items())))


# ---------------------------------------------------------------- 票兑换（10641）
def ticket_offers():
    """可兑换的装备本票 -> {itemId: {chapter, kind, name}}。

    真值来自 CommonConfig（不是编的）：
        EquipSecretRealmBasicTicket     "3011,215;3012,216;3013,217"
        EquipSecretRealmPermanentTicket 214
    """
    if "offers" in _cache:
        return _cache["offers"]
    out = {}
    basic = cfg469.common_config("EquipSecretRealmBasicTicket") or ""
    for chapter, iid in union_cfg.split_pairs(basic):
        if iid > 0:
            out[int(iid)] = {"chapter": int(chapter), "kind": "basic",
                             "name": cfg469.item_name(iid) or ("票%d" % iid)}
    perm = _int(cfg469.common_config("EquipSecretRealmPermanentTicket"))
    if perm > 0:
        out[perm] = {"chapter": 0, "kind": "permanent",
                     "name": cfg469.item_name(perm) or ("票%d" % perm)}
    _cache["offers"] = out
    return out


# 永久票（万能钥匙）itemId：CommonConfig.EquipSecretRealmPermanentTicket。
#   ★ 与 `equip_secret.permanent_ticket_item()` 必须同源 —— 两处都读这条配置，
#     不各自写死常量。读不到给 0（不猜）。
_PERMA_TICKET_ID = _int(cfg469.common_config("EquipSecretRealmPermanentTicket"))


def _ticket_for_chapter(chapter_id):
    """某章节对应的期限票 itemId（3011->215 / 3012->216 / 3013->217）。"""
    for iid, info in ticket_offers().items():
        if int(info.get("chapter") or 0) == int(chapter_id or 0):
            return int(iid)
    return 0


def exchange_ticket(target_item_id, num=1):
    """10641: exchange permanent keys for keys of a selected chapter."""
    offers = ticket_offers()
    target = _int(target_item_id)
    num = _int(num, 0)
    if target not in offers or offers[target].get("kind") != "basic":
        return {"ok": False, "reason": "itemId %d 不是装备本票（可换 %s）"
                                       % (target, sorted(ticket_offers())), "cost": []}
    if not 1 <= num <= 50:
        return {"ok": False, "reason": "兑换数量必须为 1 到 50", "cost": []}
    source = _PERMA_TICKET_ID
    if not source or _int(gamedata.item_count(source)) < num:
        return {"ok": False, "reason": "万能钥匙不足（需要 %d）" % num, "cost": []}
    if not gamedata.spend_item(source, num):
        return {"ok": False, "reason": "万能钥匙扣除失败", "cost": []}
    gamedata.add_item(target, num)
    cost = [(source, -num), (target, num)]
    return {"ok": True, "itemId": target, "num": num,
            "chapter": offers[target].get("chapter"), "cost": cost,
            "left": max(0, _int(gamedata.item_count(source)))}


def has_ticket(chapter_id=None):
    """客户端口径的「够不够进本」：任一钥匙 ≥1 即可。

    照 `EquipSecretData#23 IsEquipSecretRealmTicketEnough` 反汇编：
        (专属钥匙可用) or (万能钥匙 214 可用)
    永远返回 True 的兜底**不要加** —— 那等于「钥匙系统不存在」，
    而钥匙正是这条玩法的产出目标之一。

    ★ [阶段501] 唯一例外：`WOR_FREE_TICKET`（默认开）= 客户诉求「进本不收费」。
      此时返回 `(True, 0)` —— 0 表示「没有扣哪张具体票」，调用方据此不去扣。
      ★ 为什么允许这里破例而别处不允许：进本已经确认免费是**产品决策**，
        不是兜底；而且这个函数**只做判定、不扣款**，没有「扣 0 张票」的副作用。
        要回到官方口径：`WOR_FREE_TICKET=0`。
    """
    try:
        import free_entry
        if free_entry.ticket_free():
            free_entry.note("门票免费", "装备本 has_ticket 恒真（不查钥匙）",
                            key=("equip_drop_has_ticket",))
            return True, 0
    except Exception:  # noqa: BLE001
        pass
    perma = _PERMA_TICKET_ID
    try:
        if perma and int(gamedata.item_count(perma)) >= 1:
            return True, perma
    except Exception:  # noqa: BLE001
        pass
    if chapter_id:
        tid = _ticket_for_chapter(chapter_id)
        if tid:
            try:
                if int(gamedata.item_count(tid)) >= 1:
                    return True, tid
            except Exception:  # noqa: BLE001
                pass
    # 任意一张专属钥匙
    for ch, info in ticket_offers().items():
        try:
            if int(gamedata.item_count(ch)) >= 1:
                return True, ch
        except Exception:  # noqa: BLE001
            continue
    return False, 0


def h_exchange_ticket(ctx):
    """10641 -> 10642：换装备本票。

    10642 `Cmd_Stage_ExchangeGearDungeonTicket_SC` **没有字段**（proto_all 实测 fields=[]），
    所以应答体永远是 `70 80`；钥匙扣除和到账靠背包推送 —— 见 `pushes`。
    """
    top = _top(ctx.get("cs") or b"")
    target = _arg(top, 0, 0)
    num = _arg(top, 1, 1) or 1
    res = exchange_ticket(target, num)
    ctx["equip_drop_cost"] = res.get("cost") or []
    body = proto2.enc_wrap(OP_EXCHANGE_SC, {})
    if not res.get("ok"):
        ctx["response_code"] = 1200
        return (body, "ExchangeGearDungeonTicket_SC(拒绝: %s)" % res.get("reason"))
    return (body, "ExchangeGearDungeonTicket_SC(万能钥匙换票 %s ×%d 剩余万能钥匙 %d)"
            % (res["itemId"], res["num"], res["left"]))


# ---------------------------------------------------------------- 推送
def pushes(op, ctx):
    """本回合的货币/道具变动 -> [(op, body, label)]。**必须 pop 清账**（阶段487 教训）。"""
    out = []
    cost = (ctx.pop("equip_drop_cost", None) if isinstance(ctx, dict) else None) or []
    if not cost or _int(op) not in (OP_EXCHANGE_CS,):
        return out
    try:
        out.extend(builders.reward_pushes(cost))
    except Exception as e:  # noqa: BLE001
        print("[equip_drop] 换票推送失败（存档已改，只影响显示）: %r" % (e,))
    return out


HANDLERS = {
    OP_EXCHANGE_CS: h_exchange_ticket,
}


# ---------------------------------------------------------------- 自检
def _selftest():
    """★ [阶段501] 开头切回**收费形态**（本自检测「扣钻」「每日上限」「超限被拒」。
    免费形态的断言在 `_selftest_free501.py`）。"""
    import tempfile
    import state as _state
    import sdp
    import free_entry

    keep_env = free_entry.paid_mode()
    fails = []

    def ck(cond, msg):
        if not cond:
            fails.append(msg)
            print("   FAIL %s" % msg)
        else:
            print("   ok   %s" % msg)

    real = _state.SAVE_PATH
    tmp = tempfile.mkdtemp(prefix="s500_ed_")
    try:
        _state.SAVE_PATH = os.path.join(tmp, "save.json")
        gamedata._D = None
        gamedata.load()
        base = equip_base_ids()
        print("① EquipBase 真实装备 id %d 个（判存在性只能用它）" % len(base))

        print()
        print("② 装备本 4006001（章节3001）掉落")
        p1 = drop_equip_for_stage(4006001)
        print("   drop_equip_for_stage(4006001) =", p1)
        ck(len(p1) >= 1, "4006001 至少掉 1 件")
        ck(all(iid in base for iid, _n in p1), "4006001 掉的 id 全在 EquipBase 里")
        for iid, _n in p1:
            print("      %d %s itemType=%s" %
                  (iid, cfg469.item_name(iid), equip_cfg.item_type_of(iid)))

        print()
        print("③ 大秘境章节 5009001（章节3011）掉落")
        p2 = drop_equip_for_stage(5009001)
        print("   drop_equip_for_stage(5009001) =", p2)
        ck(len(p2) >= 1, "5009001 至少掉 1 件")
        ck(all(iid in base for iid, _n in p2), "5009001 掉的 id 全在 EquipBase 里")
        # cfg469 那条旧解析在这里会切出 (10008, 400013) 这种怪对 —— 必须与它不同
        legacy = cfg469.drop_group_items(5009001)
        ck(not any(iid in base for iid, _n in legacy),
           "cfg469.drop_group_items 的怪对里确实没有装备（说明判别法必要）")

        print()
        print("④ 主线关 1001003 不产装备")
        p3 = drop_equip_for_stage(1001003)
        print("   drop_equip_for_stage(1001003) =", p3)
        ck(p3 == [], "主线关返回空")
        ck(is_equip_stage(4006001) and not is_equip_stage(1001003), "装备本判定正确")
        # 全表复查：装备本 111 关**没有一个是空洞**，主线/其它章节一件都不掉
        holes, others = [], []
        for _sid, _row in _stage_map().items():
            _ch = _int(_row.get("m_ChapterId"))
            _has = bool(drop_equip_for_stage(_sid))
            if _ch in EQUIP_CHAPTERS:
                if not _has:
                    holes.append(_sid)
            elif _has and 1001 <= _ch <= 1011:
                others.append(_sid)
        ck(not holes, "装备本 6 章全部关卡都有装备可掉（空洞 %s）" % (holes[:5] or "无"))
        ck(not others, "主线 152 关一件装备都不掉（越界 %s）" % (others[:5] or "无"))

        print()
        print("⑤ on_stage_finish 真建实例 + 塞 ctx['equip_push']")
        n0 = len(gamedata.equips())
        ctx = {}
        rows, label = on_stage_finish(4006001, 3, ctx)
        n1 = len(gamedata.equips())
        print("   %s" % label)
        print("   行: %s ；实例 %d -> %d" % (rows, n0, n1))
        ck(isinstance(rows, list) and rows, "返回非空列表")
        ck(all(set(r) >= {"iID", "iNum"} for r in rows), "元素是 CmdIDNum 形态")
        ck(n1 > n0, "equip_store 里确实多了实例")
        ck(any(int(e.get("iItemId")) == int(rows[0]["iID"])
               for e in gamedata.equips()), "新实例的 iItemId 就是奖励 id")
        ck(bool((ctx.get("equip_push") or {}).get("update")), "塞进了 ctx['equip_push']")
        # finish_reward 只做展示：不建实例、不改存档（随机 id 所以不跟 rows 硬等）
        n_before = len(gamedata.equips())
        frows = finish_reward(4006001, 3)
        ck(len(gamedata.equips()) == n_before, "finish_reward 是纯查询（不建实例）")
        ck(bool(frows) and all(int(r["iID"]) in base for r in frows),
           "finish_reward 的 id 全在 EquipBase 里")
        ck(finish_reward(1001003, 3) == [], "主线关 finish_reward 为空")
        ck(finish_reward(4006001, 0) == [], "失败（score=0）不发装备")

        print()
        print("⑥ 10642 字节可完整解析 + 消耗万能钥匙兑换")
        gamedata.add_item(_PERMA_TICKET_ID, 100)
        offers = ticket_offers()
        print("   可换票: %s" % {k: v["name"] for k, v in offers.items()})
        ck(bool(offers), "CommonConfig 里解出了装备本票")
        target = _ticket_for_chapter(3011)
        universal0 = gamedata.item_count(_PERMA_TICKET_ID)
        i0 = gamedata.item_count(target)
        c1 = {"cs": proto2.enc(OP_EXCHANGE_CS, {"iTargetItemId": target, "iNum": 1})}
        body, lab = h_exchange_ticket(c1)
        print("   %s -> %dB %s" % (len(body), len(body), lab))
        fs, used = sdp.parse_struct(body)
        ck(used == len(body), "10642 编码解析长度完整（%d/%d）" % (used, len(body)))
        ck(body == bytes.fromhex("7080"), "10642 无字段 -> 70 80")
        ck(gamedata.item_count(_PERMA_TICKET_ID) == universal0 - 1, "扣除 1 枚万能钥匙")
        ck(gamedata.item_count(target) == i0 + 1, "票到账")

        pl = pushes(OP_EXCHANGE_CS, c1)
        print("   推送 op: %s" % [p[0] for p in pl])
        ck(bool(pl), "换票有钥匙库存推送")
        ck("equip_drop_cost" not in c1, "pushes 清账")
        ck(pushes(OP_EXCHANGE_CS, c1) == [], "再调一次 0 条（不会累积重发）")
        for _op, b, _lb in pl:
            _fs, u = sdp.parse_struct(b)
            ck(u == len(b), "%s 解析完整" % _lb)

        # 即使旧存档记录购买次数到上限，万能钥匙兑换也不受旧钻石购买计数影响。
        st = us.equip_drop()
        st["ticketBought"] = 999
        us.mark()
        ck(exchange_ticket(target, 5).get("ok"), "旧购买次数不限制钥匙兑换")
        before = gamedata.item_count(_PERMA_TICKET_ID)
        insufficient = exchange_ticket(target, before + 1)
        ck(not insufficient.get("ok"), "万能钥匙不足时拒绝")
        ck(gamedata.item_count(_PERMA_TICKET_ID) == before, "拒绝时不扣万能钥匙")
        bad = exchange_ticket(_PERMA_TICKET_ID, 1)
        ck(not bad.get("ok"), "万能钥匙不能兑换成自身")

        print()
        print("⑦ handlers 契约")
        ck(OP_EXCHANGE_CS in HANDLERS, "10641 已登记")
        ck(isinstance(HANDLERS[OP_EXCHANGE_CS]({"cs": b""})[0], bytes), "空 CS 也返回 bytes")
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


def drop_policy():
    """当前生效的掉率策略（读存档；老档缺键补默认并标脏）。"""
    d = gamedata.doc()
    raw = d.get("equip_drop_policy")
    if not isinstance(raw, dict):
        raw = dict(POLICY_DEFAULT)
        d["equip_drop_policy"] = raw
        us.mark()
    out = _norm_policy(raw)
    if _guaranteed_env():
        out["enabled"] = False          # 急停：等价阶段500 必掉
    return out


def set_drop_policy(fields):
    """GM 面板写策略 -> (policy, preset名)。preset 优先，逐字段再覆盖。"""
    cur = drop_policy()
    preset = ""
    if isinstance(fields, dict) and fields.get("preset"):
        p = str(fields["preset"]).strip().lower()
        if p in PRESETS:
            cur = _norm_policy(PRESETS[p])
            preset = p
    if isinstance(fields, dict):
        for k in ("enabled", "rate", "rateStep", "pity", "maxPerClear"):
            if fields.get(k) not in (None, ""):
                cur[k] = fields[k]
    cur = _norm_policy(cur)
    gamedata.doc()["equip_drop_policy"] = cur
    us.mark()
    gamedata.flush()
    return cur, preset


def _env_int(name, default, lo, hi):
    """env 只改「新档默认值」，玩家在 GM 面板改的值落进存档、优先于 env。"""
    try:
        return max(lo, min(hi, int(os.environ.get(name, default) or default)))
    except (TypeError, ValueError):
        return default



# ---------------------------------------------------------------- 掉率策略
def _env_int(name, default, lo, hi):
    """env 只改「新档默认值」，玩家在 GM 面板改的值落进存档、优先于 env。"""
    try:
        return max(lo, min(hi, int(os.environ.get(name, default) or default)))
    except (TypeError, ValueError):
        return default


# 出厂默认：25% 基础 + 每连黑一把 +10% + 第 6 把必出；单次最多 2 件。
POLICY_DEFAULT = {
    "enabled": True,
    "rate": _env_int("WOR_EQUIP_DROP_RATE", 25, 0, 100),
    "rateStep": _env_int("WOR_EQUIP_DROP_STEP", 10, 0, 100),
    "pity": _env_int("WOR_EQUIP_DROP_PITY", 6, 0, 999),
    "maxPerClear": _env_int("WOR_EQUIP_DROP_MAX_PER_CLEAR", 2, 1, 8),
}

# 四档预设：GM 面板一键切换，避免客户手填一堆百分数。
PRESETS = {
    "normal": dict(POLICY_DEFAULT),
    "casual": {"enabled": True, "rate": 50, "rateStep": 15, "pity": 4, "maxPerClear": 3},
    "hardcore": {"enabled": True, "rate": 12, "rateStep": 5, "pity": 10, "maxPerClear": 1},
    "guaranteed": {"enabled": False, "rate": 100, "rateStep": 0, "pity": 0,
                   "maxPerClear": 4},
}


def _norm_policy(raw):
    """任意形状 -> 完整策略（坏值夹回合法区间，不让脏档炸结算）。"""
    out = dict(POLICY_DEFAULT)
    if isinstance(raw, dict):
        out.update({k: v for k, v in raw.items() if k in POLICY_DEFAULT})
    out["enabled"] = bool(out["enabled"])
    out["rate"] = max(0, min(100, _int(out["rate"], POLICY_DEFAULT["rate"])))
    out["rateStep"] = max(0, min(100, _int(out["rateStep"], POLICY_DEFAULT["rateStep"])))
    out["pity"] = max(0, min(999, _int(out["pity"], POLICY_DEFAULT["pity"])))
    out["maxPerClear"] = max(1, min(8, _int(out["maxPerClear"],
                                            POLICY_DEFAULT["maxPerClear"])))
    return out

def _guaranteed_env():
    """排障总闸：完全回到阶段500「每把必掉」，且不写任何统计。"""
    return str(os.environ.get("WOR_EQUIP_DROP_GUARANTEED", "0")).strip().lower() \
        not in ("0", "off", "false", "no", "")


def drop_stats():
    """连黑 / 累计统计，挂在 meta500.equipDrop 桶（老档由 _migrate 自动补键）。"""
    st = us.equip_drop()
    changed = False
    for k, dv in (("dryStreak", 0), ("totalRuns", 0), ("totalHits", 0)):
        if not isinstance(st.get(k), int) or isinstance(st.get(k), bool):
            st[k] = dv
            changed = True
    if changed:
        us.mark()
    return st


def reset_drop_stats():
    """只清连黑/累计，不动已保存策略（GM 面板「重置统计」）。"""
    st = us.equip_drop()
    for k in ("dryStreak", "totalRuns", "totalHits"):
        st[k] = 0
    us.mark()
    return drop_stats()

