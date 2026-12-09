# -*- coding: utf-8 -*-
"""item_handlers —— 背包「使用/组合道具」的协议层。

================================================================= 【这一层在修什么】
用户报障：**恢复体力面板里点「使用」，体力不涨、药水也不减。**
根因不在 UI，也不在推送 —— 是服务端**根本没有这两个 op 的 handler**：

    10303 Cmd_Item_Use_CS      -> 落到「请求 id+1」的通用空应答（10304 空对象）
    10323 Cmd_Item_BatchUse_CS -> 同上（10324 空对象）

而客户端侧 `ItemData.HandlerMessage_Item_Use`（main/15，30 指令）只做两件事：

    0003-0007  mtGameData:ShowItemRewrad(msg.vItem)              -- 弹「获得」窗
    0008-0013  EventCenter:Broadcast(Item_UseItemSuccess, ...)   -- 通知面板刷新

**它自己一个数字都不改。** 扣道具、加体力、加经验、开箱、给英雄，
全部是服务端算完再推送。所以没有 handler 时，玩家点「使用」的表现是：
连弹窗都没有、药水不减、体力不动 —— 正是用户截图里那五格的样子。

================================================================= 【协议】
    10303 Cmd_Item_Use_CS       {iItemBaseId(tag0), iNum(tag1),
                                 iItemUid(tag2), vChooseItemId(tag3: vec<int>)}
    10304 Cmd_Item_Use_SC       {vItem(tag0: vec<CmdIDNum{iID,iNum,iParam}>)}
    10323 Cmd_Item_BatchUse_CS  {vItem(tag0: vec<CmdBatchItemUseData>
                                        {iItemBaseId, iNum, iItemUid, vChooseItemId})}
    10324 Cmd_Item_BatchUse_SC  {vItem(tag0: vec<CmdIDNum>)}
    10313 Cmd_Item_CompositeItem_CS {iCostItem(tag0), iComposeTimes(tag1)}
    10314 Cmd_Item_CompositeItem_SC {vGetItem(tag0: vec<CmdIDNum>)}
    10329 Cmd_Item_CompositeItemBatch_CS {vCost(tag0: vec<CmdIDNum>)}
    10330 Cmd_Item_CompositeItemBatch_SC {vRewards(tag0: vec<CmdIDNum>)}

`vItem` 的语义 = 「这次获得了什么」，客户端拿它弹窗（`ShowItemRewrad`）。
**不含**「扣掉了什么」—— 扣除靠推送（20006/20135/20007…）改界面数字。

================================================================= 【结算规则（全部来自配置，不猜）】
Item 表的 6 列（muf 权威导出 39 列；cfg469 只导了 10 列，见 cfg469 的新增函数）：

    m_ItemUse            [[effectItemId, num], ...]  固定效果，按使用个数相乘
    m_ItemUseToDropGroup [dropGroupId]               开箱：取 DropGroup 的固定掉落
    m_HeroID             >0                          直接给英雄实例
    m_ChooseNum          >0                          多选一（必须给 vChooseItemId）
    m_BatchOpen          >0                          允许批量开
    m_OneTimeUseMaxNum   单次使用上限（0 = 不限）

实测（5743 行）：197 种有 m_ItemUse / 885 种有掉落组 / 431 种英雄卡 / 783 种多选一。
最典型的一行就是体力药水：1001 -> m_ItemUse=[[3, 60]]（3 = CurrencyType.Energy）。

**结算顺序（优先级从高到低）**，命中一条即返回：

    ① m_HeroID > 0        给英雄（add_hero），vItem 里回 (itemId, 数量)
    ② m_ItemUse 非空      按 (效果 id, 数量 × 使用个数) 入账
    ③ m_ItemUseToDropGroup 非空   取 DropGroup 的固定掉落（空组 = 没东西，正常配置）
    ④ 都没有              合法但无效果（有些道具是任务提交物，只能「提交」不能「使用」）

================================================================= 【为什么「扣」不能只看 items 表】
`gamedata.spend_item()` 已经把货币型 id（1/3/4）转到 `spend_currency`，
但**体力药水（1001/2001/3001）不是货币**，它们在 `items` 表里 —— 所以
扣 1001 走 items、加 3 走 currency，两条账必须分开记、分开推。

================================================================= 【推送纪律】
一律走 `builders.reward_pushes(pairs)`（阶段495 起的唯一通道真源），
pairs 里**同时**含「-使用个数（道具）」与「+效果量（体力/经验/…）」：

    reward_pushes([(1001, -1), (3, +60)])
      -> 20007 Push_SetItem(1001 -> 真值)
      -> 20006 Push_SetEnergy(真值)

不要手写 `if iid == 3: 20006` —— 阶段495/496 的六个 bug 全是那么来的。

================================================================= 【开关】
    WOR_ITEM_USE=0        整体关掉（排障对照用）
    WOR_ITEM_USE_MAX=999  单次使用个数上限（防 uiNum=999999 刷爆背包）
    WOR_ITEM_USE_LOG=1    打每个请求的结算明细

自检：python item_handlers.py
"""
import os
import copy
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import builders
import cfg469
import gamedata
import hero_cfg
import hero_roster
import proto2
from sdp import parse_struct, T_SBEG, T_POS, T_VEC

# 单次使用个数上限（客户端滑块最大 99；这里留余量防手改包）
MAX_USE = int(os.environ.get("WOR_ITEM_USE_MAX", "999"))

# The official server owns DropGroup's random rows, so they are absent from
# the client export.  These filters reconstruct the contract's advertised
# category from authoritative Unit fields while keeping the candidate set
# limited to heroes this exact client can render and grow.
HERO_CONTRACT_FACTIONS = {
    "守望": 101,
    "北境": 102,
    "噩梦": 103,
    "诅咒": 104,
    "炼狱": 105,
    "贯星": 106,
    "秘法": 107,
    "征服者": 108,
    "仲裁者": 109,
}
HERO_CONTRACT_PROFESSIONS = {"战士": 1, "射手": 4}
HERO_BOOST_MATERIAL_IDS = frozenset((1005, 1006))

# Contents/counts match the native item descriptions. Server-only drop weights
# are unavailable: these are explicit offline rules, not official probabilities.
RANDOM_EMBLEMS = {
    30801: (13011, 13012, 13016, 13019),
    30802: (14011, 14012, 14016, 14019),
    30913: (15011, 15012, 15016, 15019),
}
ORDINARY_CONTRACTS = frozenset((32001, 32002))
ORDINARY_HERO_QUALITY_WEIGHTS = {1: 45, 2: 50, 3: 5}

# These reward groups are intentionally empty in the client export.  The
# official service resolves them server-side, so the offline server must do
# the same instead of treating an empty preview as an unusable item.
EQUIPMENT_GIFT_SPECS = {
    # item id: (star, pieces, optional suit-icon filter)
    30803: (3, 1, None),   # 稀有装备随机礼包
    30804: (4, 1, None),   # 史诗装备随机礼包
    30993: (4, 1, None),   # 另一条史诗装备随机礼包
    30805: (5, 1, None),   # 传说装备随机礼包
    35163: (5, 2, ("Defense", "MagicDefense")),
    35164: (5, 3, ("Defense", "MagicDefense", "slowdown")),
    31081: (3, 2, ("attack", "xianfeng", "Crit")),
    31091: (4, 2, ("attack", "xianfeng", "Crit")),
}

# The client Item export includes these chest IDs but not the server-side
# contents of DropGroups 3001284-3001286. The advertised candidate pairs are
# recovered from each native chest detail: two weapon/chest pieces, then three
# accessories. Always create these as 11-star (Ancient Mythic) equipment.
ANCIENT_MYTHIC_EQUIPMENT_BOXES = {
    35227: (710801, 710802, 721403, 721404, 721405),
    35228: (711601, 711602, 721603, 721604, 721605),
    35229: (711801, 711802, 721503, 721504, 721505),
}

# Artifact boxes have the same empty client-side DropGroup shape.  Values are
# (quality, exclusive-only), where ``None`` means both exclusive and ordinary
# artifacts.  Placeholders used for UI previews are filtered out below.
ARTIFACT_GIFT_SPECS = {
    30821: (4, False), 30823: (6, None),
    35140: (5, False), 35141: (6, False), 35142: (6, True),
    35341: (6, True), 35701: (6, True),
}

# The client export omits the server-side contents of the slab chests
# (57001-57053), leaving their m_ItemUseToDropGroup empty or unresolved.
# These are the actual inventory items shown by the chest families.
SLAB_BOX_IDS = frozenset(range(57001, 57055))
SLAB_TRIAL_BY_RANGE = {(1, 2): 56300, (1, 3): 56301, (1, 4): 56303,
                       (2, 3): 56302, (2, 4): 56304, (2, 5): 56305}
SLAB_KEY_BY_RANGE = {(1, 1): 56312, (1, 2): 56307, (1, 3): 56308,
                     (1, 4): 56309, (2, 3): 56313, (2, 4): 56314,
                     (2, 5): 56311, (3, 3): 56314, (3, 4): 56314,
                     (4, 4): 56315, (5, 5): 56317}


def _slab_box_reward(item_id, count):
    """Resolve an omitted server-side slab chest into real slab item ids."""
    iid, count = int(item_id), int(count)
    if iid not in SLAB_BOX_IDS or count <= 0:
        return None
    cfg = cfg469.item(iid) or {}
    raw = str(cfg.get('param2') or '').replace(';', ',').strip(', ')
    try:
        lo, hi = (int(x) for x in raw.split(',', 1))
    except (TypeError, ValueError):
        return None
    key = '试炼石板' in str(cfg.get('name') or '') and '密钥' not in str(cfg.get('name') or '')
    if key:
        slab = SLAB_TRIAL_BY_RANGE.get((lo, hi))
    elif iid == 57054 or '琉晶' in str(cfg.get('name') or ''):
        # The crystal-slab export has no server-side drop rows.  Its valid
        # Marlik slab family is 35493-35497; choose the entry matching the
        # advertised upper level instead of consuming the chest for nothing.
        slab = 35497 if hi >= 5 else 35493
    elif '巨龙遗迹' in str(cfg.get('name') or ''):
        slab = {(2, 4): 56310, (2, 5): 56311}.get((lo, hi))
    elif '泰坦废墟' in str(cfg.get('name') or ''):
        slab = {(2, 4): 56316, (2, 5): 56317}.get((lo, hi))
    else:
        slab = SLAB_KEY_BY_RANGE.get((lo, hi))
    if not slab or not cfg469.item(slab):
        return None
    return [(int(slab), count)]

# The featured chest shown in the report has a deliberately curated mythic
# list (five ordinary artifacts plus eleven exclusive artifacts).  Keep this
# as item IDs so localization changes cannot silently change the reward pool.
FEATURED_MYTHIC_ARTIFACTS = frozenset({
    204201, 204401, 205001, 213901, 214001,
    206601, 206701, 208301, 208501, 209701, 209901,
    210701, 211101, 212301, 214201,
})


def is_material_choice_box(item_id):
    """True for a multi-choice item whose candidates are ordinary materials."""
    iid = int(item_id or 0)
    if cfg469.item_choose_num(iid) <= 0:
        return False
    effects = cfg469.item_use_effects(iid)
    if not effects:
        return False
    import equip_cfg
    for effect_id, _num in effects:
        if cfg469.item_hero_base(effect_id) > 0 or equip_cfg.equip_base(effect_id):
            return False
    return True


def resolve_material_choice(item_id, num=1):
    """Pick one configured material candidate for an unopened choice box."""
    iid, count = int(item_id or 0), int(num or 0)
    if not is_material_choice_box(iid) or count <= 0:
        return None
    effects = cfg469.item_use_effects(iid)
    chosen_id, per_num = random.choice(effects)
    return int(chosen_id), int(per_num) * count


def resolve_material_choice_pairs(pairs):
    """Replace material choice boxes in a reward list with direct materials."""
    out = []
    for item_id, num in (pairs or []):
        resolved = resolve_material_choice(item_id, num)
        out.append(resolved if resolved else (int(item_id), int(num)))
    return out


def _random_gift(plan):
    """Resolve only known empty server-side groups, before spending the box."""
    iid, num = plan['item_id'], plan['num']
    slab = _slab_box_reward(iid, num)
    if slab:
        plan['drops'] = slab
        plan.update(ok=True, code='ok', transactional=True,
                    msg='%s x%d -> slab reward' %
                        ((cfg469.item(iid) or {}).get('name', iid), num))
        return True
    if iid in ANCIENT_MYTHIC_EQUIPMENT_BOXES:
        import equip_cfg
        import equip_rank
        pool = list(ANCIENT_MYTHIC_EQUIPMENT_BOXES[iid])
        bases = [equip_cfg.equip_base(item_id) for item_id in pool]
        if (len(pool) != 5 or len(set(pool)) != 5
                or any(not cfg469.item(item_id) or not base
                       for item_id, base in zip(pool, bases))
                or sorted(int(base.get('m_EquipType', -1))
                          for base in bases if base) != [0, 1, 2, 3, 4]
                or equip_rank.quality_of_star(11) != 8):
            return False
        plan['equipment'] = [(random.choice(pool), 11) for _ in range(num)]
        plan['instance_rewards'] = True
    elif iid in RANDOM_EMBLEMS:
        pool = RANDOM_EMBLEMS[iid]
        if not all(cfg469.item(value) for value in pool):
            return False
        drops = {}
        for _ in range(num):
            value = random.choice(pool)
            drops[value] = drops.get(value, 0) + 2
        plan['drops'] = sorted(drops.items())
    elif iid in (35231, 35232):
        import equip_cfg
        import equip_drop
        # These hidden auto-open boxes have no exported server drop weights.
        # Offline rule: one normal-set item per box, fixed advertised rarity;
        # use explicit suit members, converting legacy bases to modern gear.
        pool = set()
        for member in equip_drop._ordinary_drop_ids():
            base = equip_cfg.equip_base(member) or {}
            item = int(base.get('m_ConvertNewEquipId') or member)
            base = equip_cfg.equip_base(item) or {}
            suit = equip_cfg.suit(base.get('m_EquipSuitid', 0)) or {}
            if (700000 <= item < 900000 and suit.get('m_SuitLevel') == 0
                    and not any(marker in (cfg469.item_name(item) or '').lower()
                                for marker in ('gm', '\u6d4b\u8bd5', 'test'))):
                pool.add(item)
        if not pool:
            return False
        pool = sorted(pool)
        plan['equipment'] = [(random.choice(pool), 6 if iid == 35231 else 8)
                             for _ in range(num)]
        plan['instance_rewards'] = True
    elif iid == 30803:
        import equip_cfg
        pool = [int(row['m_Equipid']) for row in equip_cfg.equip_base_all()
                if int(row['m_Equipid']) >= 700000
                and equip_cfg.is_equip(row['m_Equipid'])
                and equip_cfg.quality_of_item(row['m_Equipid']) != 6
                and (equip_cfg.suit(row['m_EquipSuitid']) or {}).get('m_SuitLevel') == 0
                and not any(marker in (cfg469.item_name(row['m_Equipid']) or '').lower()
                            for marker in ('gm', '测试', 'test'))]
        if not pool:
            return False
        plan['equipment'] = [(random.choice(pool), 3) for _ in range(num)]
        plan['instance_rewards'] = True
    elif iid in ORDINARY_CONTRACTS:
        pools = {quality: [base for base in hero_roster.roster_base_ids()
                           if hero_roster.grantable(base)
                           and hero_cfg.hero_quality(base) == quality]
                 for quality in ORDINARY_HERO_QUALITY_WEIGHTS}
        if not all(pools.values()):
            return False
        heroes = []
        for _ in range(num):
            for _ in range(random.choice((1, 2))):
                quality = random.choices(list(ORDINARY_HERO_QUALITY_WEIGHTS),
                    weights=list(ORDINARY_HERO_QUALITY_WEIGHTS.values()), k=1)[0]
                heroes.append((random.choice(pools[quality]), 1))
        plan['heroes'] = heroes
        plan['instance_rewards'] = True
    elif iid in EQUIPMENT_GIFT_SPECS:
        import equip_cfg
        import equip_drop
        star, pieces, suit_filters = EQUIPMENT_GIFT_SPECS[iid]
        pool = []
        for member in equip_drop._ordinary_drop_ids():
            item = int(member)
            if not (700000 <= item < 900000):
                continue
            base = equip_cfg.equip_base(item) or {}
            suit = equip_cfg.suit(base.get('m_EquipSuitid', 0)) or {}
            if int(suit.get('m_SuitLevel') or 0) != 0:
                continue
            if suit_filters:
                icon = str(suit.get('m_SuitIcon') or '')
                if not any(token.lower() in icon.lower() for token in suit_filters):
                    continue
            pool.append(item)
        if not pool:
            return False
        plan['equipment'] = [(random.choice(pool), star) for _ in range(num * pieces)]
        plan['instance_rewards'] = True
    elif iid in ARTIFACT_GIFT_SPECS:
        import artifact_cfg
        quality, exclusive_only = ARTIFACT_GIFT_SPECS[iid]
        pool = []
        for row in artifact_cfg.all_artifacts():
            aid = int(row.get('m_Id') or 0)
            # 200088..200100 are random/test placeholder artifacts, not real
            # inventory entries and cannot be equipped or upgraded normally.
            if 200088 <= aid <= 200100:
                continue
            if int(row.get('quality') or 0) != quality:
                continue
            if exclusive_only is not None:
                exclusive = int(row.get('m_HeroExclusive') or 0) > 0
                if exclusive != bool(exclusive_only):
                    continue
            pool.append(aid)
        if not pool:
            return False
        plan['artifacts'] = [random.choice(pool) for _ in range(num)]
        plan['instance_rewards'] = True
    elif iid == 35333:
        import artifact_cfg
        pool = [int(row.get('m_Id') or 0) for row in artifact_cfg.all_artifacts()
                if int(row.get('m_Id') or 0) in FEATURED_MYTHIC_ARTIFACTS
                and int(row.get('quality') or 0) == 6]
        if not pool:
            return False
        plan['artifacts'] = [random.choice(pool) for _ in range(num)]
        plan['instance_rewards'] = True
    else:
        return False
    plan.update(ok=True, code='ok', transactional=True,
                msg='%s x%d -> resolved random rewards' %
                    ((cfg469.item(iid) or {}).get('name', iid), num))
    return True


# ---------------------------------------------------------------- CS 解析
def _top(cs):
    """剥掉外层 SBeg，拿到业务字段列表（与 handlers._top 同一约定）。"""
    if not cs:
        return []
    try:
        fs, _ = parse_struct(cs)
    except Exception:  # noqa: BLE001
        return []
    if len(fs) == 1 and fs[0].typ == T_SBEG:
        return fs[0].value
    return fs


def _field(fields, tag):
    for f in (fields or []):
        if f.tag == tag:
            return f
    return None


def _int(fields, tag, default=0):
    f = _field(fields, tag)
    if f is None or f.typ != T_POS:
        return default
    try:
        return int(f.value)
    except (TypeError, ValueError):
        return default


def _ints(fields, tag):
    f = _field(fields, tag)
    if f is None or f.typ != T_VEC:
        return []
    _cnt, sub = f.value
    out = []
    for x in (sub or []):
        if x.typ == T_POS:
            try:
                out.append(int(x.value))
            except (TypeError, ValueError):
                continue
    return out


def _vec_structs(fields, tag):
    """读 `Vector<结构>`，返回 [每个元素的字段列表]。

    ★ 与 `_ints` 的区别：`_ints` 只取每个元素里 tag0 的那个整数
      （`Vector<CmdIDNum>` 那种「一个 id 一个数」的形状）；
      这里要的是**整个元素**，因为 `CmdBatchItemUseData` 是多字段结构。
      照抄 `hero_handlers._vec_structs`（阶段496 为 10497 写的同一个坑：
      把 vec<结构> 当单个 SBeg 读，永远读不到，整个 op 静默失效）。
    """
    for f in (fields or []):
        if f.tag != tag or f.typ != T_VEC:
            continue
        _cnt, sub = f.value
        return [(x.value or []) for x in (sub or []) if x.typ == T_SBEG]
    return []


def _flag(name, default="1"):
    return os.environ.get(name, default) != "0"


def _hero_contract_candidates(item_id):
    """Return grantable legendary base ids matching a contract's label."""
    cfg = cfg469.item(item_id) or {}
    name = str(cfg.get("name") or "")
    candidates = [base for base in hero_roster.roster_base_ids()
                  if hero_roster.grantable(base)
                  and hero_cfg.hero_quality(base) == 5]

    faction = next((fid for label, fid in HERO_CONTRACT_FACTIONS.items()
                    if label in name), 0)
    if faction:
        candidates = [base for base in candidates
                      if faction in hero_cfg.hero_factions(base)]

    profession = next((pid for label, pid in HERO_CONTRACT_PROFESSIONS.items()
                       if label in name), 0)
    if profession:
        candidates = [base for base in candidates
                      if hero_cfg.hero_profession(base) == profession]

    if "领主" in name:
        candidates = [base for base in candidates
                      if hero_cfg.hero_lord_faction(base) > 0]
    if "马尔里克" in name:
        candidates = [base for base in candidates if base == 2305]
    return sorted(set(candidates))


def _is_random_hero_contract(item_id):
    cfg = cfg469.item(item_id) or {}
    name = str(cfg.get("name") or "")
    return "契约" in name and ("英雄" in name or "精选" in name)


def _chosen_hero_base(choose):
    """Resolve a selected hero-card item id (or explicit base id)."""
    for value in (choose or []):
        candidate = int(value)
        base = int(cfg469.item_hero_base(candidate) or 0)
        if base > 0 and hero_roster.grantable(base):
            return base
        if hero_roster.grantable(candidate):
            return candidate
    return 0


def _split_hero_effects(effects):
    """Turn fixed hero-card rewards into hero instances, not bag items."""
    normal = []
    heroes = []
    for item_id, count in (effects or []):
        base = int(cfg469.item_hero_base(item_id) or 0)
        if base > 0:
            heroes.append((base, int(count)))
        else:
            normal.append((int(item_id), int(count)))
    return normal, heroes


# ---------------------------------------------------------------- 结算核心
def plan_use(item_id, num, choose=None, target_uid=0):
    """一次「使用 num 个 item_id」的结算计划。

    返回 dict:
        ok        bool
        code      ok / no_cfg / no_effect / no_choose / bad_choose /
                  no_hero / need_batch
        msg       人话（进日志与 label）
        got       [(itemId, num)]  本次**产出**（进 vItem，客户端弹窗）
        heroes    [(baseId, num)]  产出的英雄实例（已写档，值为新 heroId）
        effects   [(itemId, num)]  产出中走「效果通道」的部分（体力/经验/…）
        drops     [(itemId, num)]  产出中来自掉落组的部分
        max_once  配置的单次上限（0 = 不限）

    ★ 这里**不写档**：只算「应该得到什么」。写档在 `apply_use()` 里做，
      这样批量使用时可以先把整批算完再统一扣/发，避免半途失败留下脏账。
    """
    iid = int(item_id)
    n = int(num)
    out = {"ok": False, "code": "", "msg": "", "got": [], "heroes": [],
           "effects": [], "drops": [],
           "max_once": 0, "item_id": iid, "num": n}
    if n <= 0:
        out.update(code="bad_num", msg="iNum=%d 非法" % n)
        return out
    if n > MAX_USE:
        out.update(code="bad_num", msg="单次最多 %d 个（收到 %d）" % (MAX_USE, n))
        return out

    cfg = cfg469.item(iid)
    if cfg is None:
        out.update(code="no_cfg",
                   msg="itemId=%d 在 Item 表里查不到（客户端也画不出来）" % iid)
        return out

    max_once = cfg469.item_use_max_once(iid)
    out["max_once"] = max_once
    if max_once > 0 and n > max_once:
        out.update(code="bad_num",
                   msg="%s 单次最多用 %d 个（收到 %d）"
                       % (cfg.get("name") or iid, max_once, n))
        return out

    if iid in HERO_BOOST_MATERIAL_IDS:
        out.update(code="hero_growth_material",
                   msg="Use this material from the hero growth screen")
        return out

    if iid in (4011, 4012, 4013, 4021, 4022, 4023):
        # 4012/4013 and 4022/4023 are the usable cards. Their ItemUse
        # targets 4011/4021 are hidden effects, not inventory rewards.
        effect_id, units = iid, n
        if iid in (4012, 4013, 4022, 4023):
            effects = cfg469.item_use_effects(iid)
            if len(effects) != 1:
                out.update(code="bad_buff_config", msg="Invalid buff card effects")
                return out
            effect_id, per_item = effects[0]
            units *= int(per_item)
        buff_id, seconds = cfg469.item_role_buff(effect_id)
        expected = 1 if iid in (4011, 4012, 4013) else 2
        if buff_id != expected or units <= 0 or not 0 < seconds < 4294967295:
            out.update(code="bad_buff_config", msg="Invalid timed role buff configuration")
            return out
        out.update(ok=True, code="ok", role_buff=buff_id, buff_units=units,
                   transactional=True,
                   msg="%s x%d -> buff %d +%ds" %
                       (cfg.get("name") or iid, n, buff_id, seconds * units))
        return out

    # Equipment selectors are not usable inventory materials. If one arrives
    # through a quest/mail/legacy reward, resolve it into real gear immediately
    # so the client receives an equipment UID instead of a dead selector item.
    import equip_drop
    if equip_drop.is_equipment_selector(iid):
        equipment = [(int(base), int(star)) for base, star in equip_drop.roll_selector(iid, n)]
        if not equipment:
            out.update(code="unresolved_equipment_selector",
                       msg="%s 没有可解析的装备候选，未扣道具" % (cfg.get("name") or iid))
            return out
        out.update(ok=True, code="ok", equipment=equipment, instance_rewards=True,
                   msg="%s ×%d -> 直接装备 %d 件" % (cfg.get("name") or iid, n, len(equipment)))
        return out

    # ① 英雄卡
    base = cfg469.item_hero_base(iid)
    if base > 0:
        out.update(ok=True, code="ok", heroes=[(base, n)],
                   msg="%s ×%d -> 英雄 %d ×%d"
                       % (cfg.get("name") or iid, n, base, n))
        return out

    # ② 固定效果（按使用个数相乘）
    eff = cfg469.item_use_effects(iid)
    if eff:
        effects = []
        for eid, per in eff:
            effects.append((int(eid), int(per) * n))
        # 多选一：m_ChooseNum>0 时客户端必须指定选哪个
        choose_num = cfg469.item_choose_num(iid)
        if choose_num > 0:
            picked = _pick_choose(eff, choose)
            if picked is None and is_material_choice_box(iid):
                picked = random.choice(eff)
            if picked is None:
                out.update(code="no_choose",
                           msg="%s 是多选一道具，必须给 vChooseItemId（收到 %r）"
                               % (cfg.get("name") or iid, choose))
                return out
            # 只保留玩家选中的那一条（× 使用个数）
            effects = [(int(picked[0]), int(picked[1]) * n)]
        effects, heroes = _split_hero_effects(effects)
        out.update(ok=True, code="ok", effects=effects, heroes=heroes,
                   msg="%s ×%d -> %s"
                       % (cfg.get("name") or iid, n,
                          ",".join(["%d×%d" % e for e in effects] +
                                   ["英雄%d×%d" % h for h in heroes])))
        return out

    # ③ 开箱（掉落组）
    groups = cfg469.item_drop_groups(iid)
    if groups:
        drops = []
        candidates = []
        for gid in groups:
            for did, dnum in cfg469.drop_group_by_id(gid):
                drops.append((int(did), int(dnum) * n))
            # Magic soldier boxes use the candidate/weight column and have no
            # fixed icon list. Resolve one configured candidate per box.
            candidates.extend(cfg469.drop_group_item_choices(gid))
        if not drops and candidates:
            picked = []
            for _ in range(n):
                choice = _pick_drop_choice(candidates, choose)
                if choice is None:
                    break
                picked.append(choice)
            if len(picked) == n:
                counts = {}
                for did, dnum in picked:
                    counts[did] = counts.get(did, 0) + dnum
                drops = sorted((did, count) for did, count in counts.items())
        if not drops:
            if _random_gift(out):
                return out
            if _is_random_hero_contract(iid):
                choose_num = cfg469.item_choose_num(iid)
                candidates = _hero_contract_candidates(iid)
                # ItemType 2 contracts are opened by the native ordinary-use
                # panel without vChooseItemId. m_ChooseNum alone is not a
                # selector: the actual self-select box type is 6.
                if choose_num > 0 and int(cfg.get('itype') or 0) == 6:
                    base = _chosen_hero_base(choose)
                    if base <= 0 or base not in candidates:
                        out.update(code="no_choose",
                                   msg="%s 必须指定可用英雄" %
                                       (cfg.get("name") or iid))
                        return out
                    heroes = [(base, n)]
                else:
                    if not candidates:
                        out.update(code="empty_hero_pool",
                                   msg="%s 没有可发放英雄候选，未扣道具" %
                                       (cfg.get("name") or iid))
                        return out
                    heroes = [(random.choice(candidates), 1) for _ in range(n)]
                out.update(ok=True, code="ok", heroes=heroes, transactional=True,
                           msg="%s ×%d -> %s" %
                               (cfg.get("name") or iid, n,
                                ",".join("英雄%d" % base for base, _ in heroes)))
                return out
            # Empty client previews do not mean an opened box has no reward.
            # Unknown server-side groups must never consume the player's box.
            out.update(code="unresolved_drop", msg="%s ×%d -> 掉落组 %s 无可解析奖励，未扣道具"
                                              % (cfg.get("name") or iid, n,
                                                 ",".join(str(g) for g in groups)))
            return out
        out.update(ok=True, code="ok", drops=drops,
                   msg="%s ×%d -> %s"
                       % (cfg.get("name") or iid, n,
                          ",".join("%d×%d" % d for d in drops)))
        return out

    # ④ 合法但无效果
    out.update(code="no_effect",
               msg="%s 没有配置使用效果（m_ItemUse/掉落组/英雄都为空）"
                   % (cfg.get("name") or iid))
    return out


def _pick_choose(effects, choose):
    """从多选一的候选里挑玩家选的那个。

    `vChooseItemId` 是 vec<int>（客户端把玩家点的那个 itemId 塞进来）。
    取第一个能命中候选的值；一个都命中不了就返回 None（拒绝，不猜）。
    """
    cand = [int(e) for e in (choose or [])]
    if not cand:
        return None
    allowed = {int(eid) for eid, _n in effects}
    for cid in cand:
        if cid in allowed:
            for eid, num in effects:
                if int(eid) == cid:
                    return (eid, num)
    return None


def _pick_drop_choice(candidates, choose):
    """Select a candidate by the client's choice, or use configured weights."""
    selected = {int(value) for value in (choose or [])}
    if selected:
        for item_id, quantity, _weight in candidates:
            if int(item_id) in selected:
                return int(item_id), int(quantity)
    values = [(int(item_id), int(quantity)) for item_id, quantity, weight in candidates
              if int(weight) > 0]
    weights = [int(weight) for _item_id, _quantity, weight in candidates
               if int(weight) > 0]
    if not values or not any(weights):
        return None
    return random.choices(values, weights=weights, k=1)[0]


def apply_use(plan):
    if not plan.get('transactional'):
        return _apply_use(plan)
    with gamedata._lock:
        doc = gamedata.doc()
        snapshot = copy.deepcopy(doc)
        try:
            result, error = _apply_use(plan)
            if result is not None:
                return result, error
        except Exception as exc:
            result, error = None, 'Reward creation failed: %s' % exc
        doc.clear()
        doc.update(snapshot)
        plan.pop('reward_rows', None)
        plan.pop('created_equips', None)
        plan.pop('created_artifacts', None)
        return result, error


def _apply_use(plan):
    """把 plan 写进存档，返回实际发生的 (pairs, heroes, got, new_base)。

    pairs: [(itemId, delta)] —— 同时含「扣掉的」与「得到的」，交给 reward_pushes
    """
    iid, n = plan["item_id"], plan["num"]
    pairs = []
    got = []
    heroes = []
    created_hero_ids = []
    new_base = []
    reward_rows = []
    owned_before = set(gamedata.own_base_ids())

    # 扣道具本体（货币型 id 会自动转到 currency，见 gamedata.spend_item）
    if not gamedata.spend_item(iid, n):
        return None, "道具不足：需要 %s×%d，现有 %d" % (
            (cfg469.item(iid) or {}).get("name") or iid, n, gamedata.item_count(iid))
    pairs.append((iid, -n))

    if plan.get("role_buff"):
        import shop_sys
        activate = (shop_sys.activate_hero_exp_boost if plan["role_buff"] == 1
                    else shop_sys.activate_gold_boost)
        activate(plan.get("buff_units", n))

    for base, cnt in (plan.get("heroes") or []):
        made = 0
        for _ in range(int(cnt)):
            h = gamedata.add_hero(int(base))
            if h:
                heroes.append(h)
                created_hero_ids.append(int(h.get("iHeroId") or 0))
                got.append((iid, 1))
                reward_rows.append(builders.hero_reward(base, 1, h['iHeroId']))
                made += 1
                if int(base) not in owned_before and int(base) not in new_base:
                    new_base.append(int(base))
        if made != int(cnt):
            for hero_id in created_hero_ids:
                if hero_id:
                    gamedata.del_hero(hero_id)
            gamedata.add_item(iid, n)
            return None, "英雄 baseId=%d 无法完整创建，已回滚并退回道具" % base

    created_equips = []
    for item_id, star in plan.get('equipment') or []:
        import equip_store
        equip = equip_store.create(item_id, star=star, level=0,
                                   _persist=not plan.get('defer_equip_flush', False))
        created_equips.append(equip)
        got.append((item_id, 1))
        reward_rows.append(builders.item(item_id, 1, equip['iItemUid']))
    created_artifacts = []
    for artifact_id in plan.get('artifacts') or []:
        import artifact_store
        artifact = artifact_store.create(int(artifact_id), level=1, stage_lvl=0)
        created_artifacts.append(artifact)
        got.append((int(artifact_id), 1))
        reward_rows.append(builders.item(int(artifact_id), 1,
                                         int(artifact['iItemUid']) >> 32))
    if plan.get('instance_rewards'):
        plan['reward_rows'] = reward_rows
        plan['created_equips'] = created_equips
        plan['created_artifacts'] = created_artifacts

    for eid, num in (plan.get("effects") or []):
        # 体力药水的固定效果必须能超过自然恢复上限。否则满体力时药水
        # 会被扣掉，但新增体力只进入 energy_pending，界面看起来完全没涨。
        gamedata.add_item(int(eid), int(num),
                          allow_energy_overcap=(int(eid) == 3))
        pairs.append((int(eid), int(num)))
        got.append((int(eid), int(num)))

    for did, num in (plan.get("drops") or []):
        gamedata.add_item(int(did), int(num))
        pairs.append((int(did), int(num)))
        got.append((int(did), int(num)))

    return (pairs, heroes, got, new_base), ""


# ---------------------------------------------------------------- 10303 单个使用
def h_use(ctx):
    """10303 -> 10304。CS: {iItemBaseId, iNum, iItemUid, vChooseItemId}"""
    if not _flag("WOR_ITEM_USE"):
        ctx["item_push"] = {"skip": True}
        return (proto2.enc_wrap(10304, {}), "Item_Use_SC(已关闭)")

    top = _top(ctx.get("cs"))
    iid = _int(top, 0, 0)
    num = _int(top, 1, 0)
    uid = _int(top, 2, 0)
    choose = _ints(top, 3)

    if iid <= 0:
        ctx["item_push"] = {"skip": True}
        return (proto2.enc_wrap(10304, {}), "Item_Use_SC(缺少 iItemBaseId)")

    plan = plan_use(iid, num, choose, uid)
    if not plan["ok"]:
        # 失败也回 10304（空 vItem）：客户端据此停止等待、不弹获得框。
        # 不回包会让它一直等这个 seq，后续 op 全部排队。
        ctx["item_push"] = {"skip": True}
        return (proto2.enc_wrap(10304, {}),
                "Item_Use_SC(拒绝 %s: %s)" % (plan["code"], plan["msg"]))

    res, err = apply_use(plan)
    if res is None:
        ctx["item_push"] = {"skip": True}
        return (proto2.enc_wrap(10304, {}), "Item_Use_SC(失败: %s)" % err)

    pairs, heroes, got, new_base = res
    if plan.get('created_equips'):
        ctx.setdefault('equip_push', {}).setdefault('update', []).extend(plan['created_equips'])
    if plan.get('created_artifacts'):
        ctx.setdefault('artifact_push', {}).setdefault('update', []).extend(plan['created_artifacts'])
    box = {"pairs": pairs, "heroes": heroes, "got": got,
           "new_base": new_base, "role_buffs": [plan["role_buff"]] if plan.get("role_buff") else []}
    ctx["item_push"] = box
    # vItem 用 CmdIDNum（iID/iNum/iParam）。iParam 对道具恒 0；
    # 英雄卡把新 heroId 塞进 iParam（与 builders.hero_reward 同一约定）。
    rows = [builders.item(g, n) for g, n in got]
    if plan.get('instance_rewards'):
        rows = plan['reward_rows']
    elif heroes and got:
        rows = [builders.item(iid, len(heroes), heroes[0].get("iHeroId") or 0)]
    return (proto2.enc_wrap(10304, {"vItem": rows}),
            "Item_Use_SC(%s uid=%s)" % (plan["msg"], uid or "-"))


# ---------------------------------------------------------------- 10323 批量使用
def h_batch_use(ctx):
    """10323 -> 10324。CS: {vItem: vec<CmdBatchItemUseData>}

    ★ 批量用是**逐个独立结算**的：某一条失败不影响其它条
      （客户端「一键使用」会一次送多个种类的药水，其中一种不够时
        不应该让其它几种也用不了）。成功的那些进 vItem，失败的静默跳过。
    """
    if not _flag("WOR_ITEM_USE"):
        ctx["item_push"] = {"skip": True}
        return (proto2.enc_wrap(10324, {}), "Item_BatchUse_SC(已关闭)")

    top = _top(ctx.get("cs"))
    elems = _vec_structs(top, 0)
    if not elems:
        # 兼容「客户端把单条当 tag0 直接发」的形状（与 10497 的坑同源）
        one = _int(top, 0, 0)
        if one > 0:
            elems = [top]
        else:
            ctx["item_push"] = {"skip": True}
            return (proto2.enc_wrap(10324, {}), "Item_BatchUse_SC(无 vItem)")

    all_pairs, all_heroes, all_got, all_new_base = [], [], [], []
    done, skipped, reward_rows = [], [], []
    role_buffs = set()
    for ef in elems:
        iid = _int(ef, 0, 0)
        num = _int(ef, 1, 0)
        uid = _int(ef, 2, 0)
        choose = _ints(ef, 3)
        if iid <= 0:
            skipped.append("id0")
            continue
        plan = plan_use(iid, num, choose, uid)
        if not plan["ok"]:
            skipped.append("%d:%s" % (iid, plan["code"]))
            continue
        res, err = apply_use(plan)
        if res is None:
            skipped.append("%d:%s" % (iid, err))
            continue
        pairs, heroes, got, new_base = res
        if plan.get("role_buff"):
            role_buffs.add(plan["role_buff"])
        if plan.get('created_equips'):
            ctx.setdefault('equip_push', {}).setdefault('update', []).extend(plan['created_equips'])
        if plan.get('created_artifacts'):
            ctx.setdefault('artifact_push', {}).setdefault('update', []).extend(plan['created_artifacts'])
        reward_rows.extend(plan['reward_rows'] if plan.get('instance_rewards')
                           else [builders.item(g, n) for g, n in got])
        all_pairs.extend(pairs)
        all_heroes.extend(heroes)
        all_got.extend(got)
        all_new_base.extend(new_base)
        done.append(plan["msg"])

    if not done:
        ctx["item_push"] = {"skip": True}
        return (proto2.enc_wrap(10324, {}),
                "Item_BatchUse_SC(全部跳过: %s)" % ",".join(skipped[:6]))

    ctx["item_push"] = {"pairs": all_pairs, "heroes": all_heroes,
                        "got": all_got, "new_base": all_new_base,
                        "role_buffs": sorted(role_buffs)}
    rows = reward_rows
    return (proto2.enc_wrap(10324, {"vItem": rows}),
            "Item_BatchUse_SC(%d 条成功%s)"
            % (len(done), "" if not skipped else " / 跳过 %s" % ",".join(skipped[:4])))


# ---------------------------------------------------------------- 10311 rune synthesis / decomposition
class TransformError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def _transform_plan(iid, times, operation):
    import union_cfg

    if operation not in (1, 2):
        raise TransformError(1201, 'Invalid transform operation')
    if not 1 <= times <= MAX_USE:
        raise TransformError(1202, 'Invalid transform count')
    config = union_cfg.by_key('ItemSynthesis', 'm_ItemID').get(iid)
    if not config:
        raise TransformError(1201, 'No transform recipe')
    prefix = 'm_Synthesis' if operation == 1 else 'm_Decompose'
    materials = union_cfg.split_pairs(config.get(prefix + ('Need' if operation == 1 else 'Result')))
    fees = union_cfg.split_pairs(config.get(prefix + 'Cost'))
    if not materials or not fees or any(i <= 0 or n <= 0 or not cfg469.item(i)
                                       for i, n in materials + fees):
        raise TransformError(1201, 'Incomplete transform recipe')
    # Function 83 is open by default in Func. Each recipe then accepts ANY
    # configured trial clearance, not all faction alternatives at once.
    conditions = union_cfg.split_pairs(config.get(prefix + 'Unlock'))
    scores = gamedata.stage_scores()
    if config.get(prefix + 'Unlock') and not any(
            kind == 0 and int(scores.get(str(sid), scores.get(sid, 0)) or 0) > 0
            for kind, sid in conditions):
        raise TransformError(1201, 'Transform recipe is locked')
    source, output = (materials, [(iid, 1)]) if operation == 1 else ([(iid, 1)], materials)
    costs, rewards = {}, {}
    for item_id, count in source + fees:
        costs[item_id] = costs.get(item_id, 0) + count * times
    for item_id, count in output:
        rewards[item_id] = rewards.get(item_id, 0) + count * times
    return costs, rewards


def h_transform(ctx):
    """10311 uses the HIGHER-tier recipe ID in both native UI modes."""
    import state

    with gamedata._lock:
        snapshot, context = None, copy.deepcopy(ctx)
        try:
            top = _top(ctx.get('cs'))
            iid, times, operation = (_int(top, tag, 0) for tag in range(3))
            costs, rewards = _transform_plan(iid, times, operation)
            for item_id, count in costs.items():
                if gamedata.item_count(item_id) < count:
                    raise TransformError(1011 if item_id == 1 else 1202,
                                         'Insufficient item %d' % item_id)
            snapshot = copy.deepcopy(gamedata.doc())
            for item_id, count in costs.items():
                if not gamedata.spend_item(item_id, count):
                    raise TransformError(1011 if item_id == 1 else 1202,
                                         'Cannot spend item %d' % item_id)
            for item_id, count in rewards.items():
                gamedata.add_item(item_id, count)
            response = proto2.enc_wrap(10312, {
                'iItemId': iid,
                'vGetItem': [builders.item(i, n) for i, n in sorted(rewards.items())],
            })
            pairs = [(i, -n) for i, n in sorted(costs.items())]
            pairs.extend(sorted(rewards.items()))
            ctx['item_push'] = {'pairs': pairs, 'got': sorted(rewards.items())}
            gamedata.flush()
            return response, 'Item_Transform_SC(item=%d, count=%d, op=%d)' % (iid, times, operation)
        except Exception as exc:
            if snapshot is not None:
                gamedata.doc().clear()
                gamedata.doc().update(snapshot)
                # Also restore the pending persistence snapshot if flushing
                # failed; a later autosave must not commit the rejected spend.
                state.set('player', snapshot)
            ctx.clear()
            ctx.update(context)
            ctx['item_push'] = {'skip': True}
            ctx['response_code'] = exc.code if isinstance(exc, TransformError) else 8191
            return proto2.enc_wrap(10312, {}), 'Item_Transform_SC(rejected: %s)' % exc


# ---------------------------------------------------------------- 10313 / 10329 道具组合
def plan_composite(item_id, times):
    """按 Item.m_ComboNum/m_ComboItem 生成组合计划，不写存档。"""
    iid = int(item_id or 0)
    cnt = int(times or 0)
    out = {"ok": False, "item_id": iid, "times": cnt, "need": 0,
           "items": [], "code": "", "msg": ""}
    if iid <= 0:
        out.update(code="bad_item", msg="缺少 iCostItem")
        return out
    if cnt <= 0 or cnt > MAX_USE:
        out.update(code="bad_num", msg="合成次数必须在 1..%d" % MAX_USE)
        return out
    recipe = cfg469.item_composite(iid)
    if not recipe:
        out.update(code="no_recipe", msg="道具 %d 没有组合配方" % iid)
        return out
    need = int(recipe["need"]) * cnt
    have = int(gamedata.item_count(iid) or 0)
    if have < need:
        out.update(code="not_enough", need=need,
                   msg="道具 %d 不足（需 %d，现有 %d）" % (iid, need, have))
        return out
    rewards = [(int(g), int(n) * cnt) for g, n in recipe["items"]]
    out.update(ok=True, need=need, items=rewards, code="ok",
               msg="%d×%d -> %s" %
                   (iid, need, ",".join("%d×%d" % x for x in rewards)))
    return out


def apply_composites(plans):
    """原子扣除整批材料并发放产物；失败时不产生部分修改。"""
    costs, rewards = {}, {}
    for plan in (plans or []):
        iid = int(plan["item_id"])
        costs[iid] = costs.get(iid, 0) + int(plan["need"])
        for rid, num in plan["items"]:
            rewards[int(rid)] = rewards.get(int(rid), 0) + int(num)
    with gamedata._lock:
        for iid, num in costs.items():
            if gamedata.item_count(iid) < num:
                return None, "道具 %d 不足（需 %d，现有 %d）" % (
                    iid, num, gamedata.item_count(iid))
        for iid, num in costs.items():
            if not gamedata.spend_item(iid, num):
                return None, "扣除道具 %d×%d 失败" % (iid, num)
        for iid, num in rewards.items():
            gamedata.add_item(iid, num)
    pairs = [(iid, -num) for iid, num in sorted(costs.items())]
    pairs.extend((iid, num) for iid, num in sorted(rewards.items()))
    return (pairs, sorted(rewards.items())), ""


def h_composite(ctx):
    """10313 -> 10314：iComposeTimes 是配方执行次数。"""
    top = _top(ctx.get("cs"))
    plan = plan_composite(_int(top, 0, 0), _int(top, 1, 0))
    if not plan["ok"]:
        ctx["item_push"] = {"skip": True}
        return (proto2.enc_wrap(10314, {}),
                "Item_CompositeItem_SC(拒绝 %s: %s)" % (plan["code"], plan["msg"]))
    result, err = apply_composites([plan])
    if result is None:
        ctx["item_push"] = {"skip": True}
        return (proto2.enc_wrap(10314, {}), "Item_CompositeItem_SC(失败: %s)" % err)
    pairs, rewards = result
    ctx["item_push"] = {"pairs": pairs, "got": rewards}
    return (proto2.enc_wrap(10314,
                            {"vGetItem": [builders.item(i, n) for i, n in rewards]}),
            "Item_CompositeItem_SC(%s)" % plan["msg"])


def h_composite_batch(ctx):
    """10329 -> 10330：vCost 的 iID=材料 id，iNum=合成次数。"""
    elems = _vec_structs(_top(ctx.get("cs")), 0)
    plans = [plan_composite(_int(ef, 0, 0), _int(ef, 1, 0)) for ef in elems]
    bad = next((p for p in plans if not p["ok"]), None)
    if not plans or bad:
        ctx["item_push"] = {"skip": True}
        reason = bad["msg"] if bad else "无 vCost"
        return (proto2.enc_wrap(10330, {}), "Item_CompositeItemBatch_SC(拒绝: %s)" % reason)
    result, err = apply_composites(plans)
    if result is None:
        ctx["item_push"] = {"skip": True}
        return (proto2.enc_wrap(10330, {}), "Item_CompositeItemBatch_SC(失败: %s)" % err)
    pairs, rewards = result
    ctx["item_push"] = {"pairs": pairs, "got": rewards}
    return (proto2.enc_wrap(10330,
                            {"vRewards": [builders.item(i, n) for i, n in rewards]}),
            "Item_CompositeItemBatch_SC(%d 种配方 -> %s)" %
            (len(plans), rewards))


# ---------------------------------------------------------------- 推送打包
def pushes(op, ctx):
    """由 handlers.post_push 调用：ctx["item_push"] -> [(op, body, label)]。

    ★ pop 不是 get：ctx 是整条连接复用的同一个 dict（dualsrv_spawn.handler_ctx），
      只读不清会让「上次用了什么」在每个业务回合重推一遍 —— 阶段487 的
      20005 发了 89774 条就是这么来的。
    """
    box = (ctx.pop("item_push", None) if isinstance(ctx, dict) else None) or {}
    if not box or box.get("skip"):
        return []
    out = []

    # 英雄卡：先推英雄实例，再推道具扣除（顺序与 hero_handlers.pushes 一致）
    heroes = box.get("heroes") or []
    if heroes:
        try:
            import hero_growth
            rows = [hero_growth.hero_row(h) for h in heroes]
            out.append((20008, builders.push_hero_data(rows),
                        "Push_SetHeroData(用卡得到 %d 个英雄)" % len(rows)))
        except Exception as e:  # noqa: BLE001
            print("[item] 英雄推送失败: %r" % (e,))

    for base_id in (box.get("new_base") or []):
        out.append((20119, builders.push_get_new_base_hero(base_id),
                    "Push_GetNewBaseHero(用契约首次得到 %d)" % base_id))

    pairs = box.get("pairs") or []
    if pairs:
        # 同时含「-道具」与「+效果」，交给通道真源分派：
        #   1001 扣 1  -> 20007（背包真值）
        #   3  加 60   -> 20006（体力绝对值）
        #   5  加 1000 -> 20135（经验书绝对值）
        reward_pushes = builders.reward_pushes([(int(i), int(n)) for i, n in pairs])
        if op == 10311:
            # A transform can spend the last coin; the native callback needs
            # an explicit zero, not an empty SetCoin packet.
            reward_pushes = [(code, builders.push_coin_abs(gamedata.item_count(1))
                              if code == 20004 else body, label)
                             for code, body, label in reward_pushes]
        out.extend(reward_pushes)
        # Type-59 trial slabs have no ordinary bag tab.  Refresh the native
        # item list after a box opens so a live client creates the entry even
        # when its count was zero at login.
        if any(56300 <= int(i) <= 56317 or 35493 <= int(i) <= 35497
               for i, _n in pairs):
            out.append((10302, builders.push_item_list(),
                        "Item_GetList_SC(石板刷新)"))
    if box.get("role_buffs"):
        import shop_handlers
        for buff_id in box["role_buffs"]:
            push = shop_handlers.timed_role_buff_push(buff_id)
            if push:
                out.append(push)
    return out


# ---------------------------------------------------------------- 分发表
HANDLERS = {
    10303: h_use,
    10311: h_transform,
    10313: h_composite,
    10323: h_batch_use,
    10329: h_composite_batch,
}


# ---------------------------------------------------------------- 自检
def _selftest():
    """离线自检：结算规则 + 扣发闭环 + 推送通道 + 失败不写档。"""
    import tempfile

    import state

    fails = []

    def chk(cond, msg, extra=""):
        if cond:
            print("   ok   %s" % msg)
        else:
            fails.append(msg)
            print("   FAIL %s %s" % (msg, extra))

    tmp = tempfile.mkdtemp(prefix="wor_item_")
    state.SAVE_PATH = os.path.join(tmp, "save.json")
    gamedata._D = None
    gamedata.load()
    gamedata.seed_heroes()

    def pack(op, iid, num=1, uid=0, choose=None):
        vals = {"iItemBaseId": int(iid), "iNum": int(num)}
        if uid:
            vals["iItemUid"] = int(uid)
        if choose:
            vals["vChooseItemId"] = [int(x) for x in choose]
        return proto2.enc(op, vals)

    def run(op, cs):
        ctx = {"cs": cs}
        body, label = h_use(ctx) if op == 10303 else h_batch_use(ctx)
        return body, label, ctx

    print("① 体力药水：扣道具 + 加体力（用户报障的那一格）")
    gamedata.add_item(1001, 5)
    gamedata.set_currency(energy=10)
    body, label, ctx = run(10303, pack(10303, 1001, 1))
    chk(gamedata.item_count(1001) == 4, "1001 5 -> 4", gamedata.item_count(1001))
    chk(int(gamedata.currency()["energy"]) == 70, "体力 10 -> 70（+60）",
        gamedata.currency()["energy"])
    ps = pushes(10303, ctx)
    ops = {o for o, _b, _l in ps}
    chk(20006 in ops, "推送含 20006（体力）", ops)
    chk(20007 in ops, "推送含 20007（药水减少）", ops)
    print("      %s" % label)

    print("② 大型体力药水 +200（允许超过自然恢复上限）")
    gamedata.add_item(2001, 3)
    gamedata.set_currency(energy=0)
    body, label, ctx = run(10303, pack(10303, 2001, 1))
    chk(int(gamedata.currency()["energy"]) == 200, "0 -> 200（药水可超上限）",
        gamedata.currency()["energy"])
    chk(int(gamedata.doc().get("energy_pending") or 0) == 0,
        "药水不写入 energy_pending", gamedata.doc().get("energy_pending"))
    chk(gamedata.item_count(2001) == 2, "2001 3 -> 2")
    before_overcap = int(gamedata.currency()["energy"])
    chk(gamedata.recover_energy() == 0, "超上限时不自然恢复")
    chk(int(gamedata.currency()["energy"]) == before_overcap,
        "自然恢复不会压低超上限体力", gamedata.currency()["energy"])

    print("③ 经验书：走 20135（不是 20007）")
    gamedata.add_item(12000, 2)
    gamedata.add_item(5, 0)
    body, label, ctx = run(10303, pack(10303, 12000, 1))
    chk(gamedata.item_count(5) == 1000, "经验书 0 -> 1000", gamedata.item_count(5))
    chk(gamedata.item_count(12000) == 1, "12000 2 -> 1")
    ops = {o for o, _b, _l in pushes(10303, ctx)}
    chk(20135 in ops, "推送含 20135", ops)
    chk(20007 in ops, "推送含 20007（道具本体）", ops)

    print("④ 开箱：掉落组固定掉落")
    gamedata.add_item(30001, 2)
    coin_before = int(gamedata.currency()["coin"])
    body, label, ctx = run(10303, pack(10303, 30001, 1))
    # 30001 -> DropGroup 1010008 = [(6,3), (12000,2), (1,1000)]
    chk(gamedata.item_count(6) == 3, "钢锭 6 -> 3", gamedata.item_count(6))
    chk(gamedata.item_count(12000) == 1 + 2, "12000 1 -> 3", gamedata.item_count(12000))
    chk(int(gamedata.currency()["coin"]) == coin_before + 1000, "金币 +1000",
        gamedata.currency()["coin"])
    chk(gamedata.item_count(30001) == 1, "30001 2 -> 1")
    print("      %s" % label)

    print("④b 上古神话装备宝箱：从详情标注的五件装备中随机开出一件")
    import equip_cfg
    import equip_rank
    for box_id, candidates in ANCIENT_MYTHIC_EQUIPMENT_BOXES.items():
        plan = plan_use(box_id, 1)
        chk(plan["ok"] and plan.get("equipment") and len(plan["equipment"]) == 1,
            "%d 计划产出一件装备" % box_id, plan)
        if not plan.get("equipment"):
            continue
        item_id, star = plan["equipment"][0]
        chk(item_id in candidates, "%d 产物在其五件候选内" % box_id, item_id)
        chk(star == 11 and equip_rank.quality_of_star(star) == 8,
            "%d 产物为上古神话品质" % box_id, star)
        before_uids = {int(e["iItemUid"]) for e in gamedata.equips()}
        gamedata.add_item(box_id, 1)
        body, label, ctx = run(10303, pack(10303, box_id, 1))
        new_equip = [e for e in gamedata.equips()
                     if int(e["iItemUid"]) not in before_uids]
        chk(gamedata.item_count(box_id) == 0, "%d 成功后扣一个箱子" % box_id,
            gamedata.item_count(box_id))
        chk(len(new_equip) == 1 and int(new_equip[0]["iItemId"]) in candidates
            and int(new_equip[0]["iStarLvl"]) == 11,
            "%d 创建真实 11 星装备实例" % box_id, new_equip)
        import equip_handlers
        equip_push_ops = {op for op, _body, _label
                          in equip_handlers.pushes(10303, ctx)}
        chk(20114 in equip_push_ops,
            "%d 经正式装备推送通道下发实例" % box_id, equip_push_ops)
        print("      %s" % label)

    print("⑤ 英雄卡：给实例 + 20008")
    before = len(gamedata.heroes())
    was_owned = 2010 in set(gamedata.own_base_ids())
    gamedata.add_item(20010, 1)
    body, label, ctx = run(10303, pack(10303, 20010, 1))
    chk(len(gamedata.heroes()) == before + 1, "英雄数 +1",
        "%d -> %d" % (before, len(gamedata.heroes())))
    ops = {o for o, _b, _l in pushes(10303, ctx)}
    chk(20008 in ops, "推送含 20008", ops)
    chk((20119 in ops) == (not was_owned),
        "首次获得时同步 20119", ops)
    print("      %s" % label)

    print("⑤b 英雄契约：空客户端掉落组改发真实英雄")
    pool = _hero_contract_candidates(31018)
    chk(bool(pool), "传说英雄契约候选池非空")
    chk(all(hero_roster.grantable(base) and hero_cfg.hero_quality(base) == 5
            for base in pool), "候选均为本客户端可发放的传说英雄")
    before_owned = set(gamedata.own_base_ids())
    before_heroes = len(gamedata.heroes())
    gamedata.add_item(31018, 1)
    body, label, ctx = run(10303, pack(10303, 31018, 1))
    chk(gamedata.item_count(31018) == 0, "契约成功后扣 1")
    chk(len(gamedata.heroes()) == before_heroes + 1, "契约产生英雄实例")
    awarded = gamedata.heroes()[-1]
    chk(awarded.get("iBaseId") in pool, "产出属于契约候选池", awarded)
    ops = {o for o, _b, _l in pushes(10303, ctx)}
    chk(20008 in ops and 20007 in ops, "推送含英雄和契约扣除", ops)
    chk((20119 in ops) == (awarded.get("iBaseId") not in before_owned),
        "新图鉴英雄同步 20119", ops)

    print("⑤c 阵营/职业/领主契约按 Unit 真字段过滤")
    north = _hero_contract_candidates(35202)
    warrior = _hero_contract_candidates(35255)
    lords = _hero_contract_candidates(35209)
    chk(bool(north) and all(102 in hero_cfg.hero_factions(base) for base in north),
        "北境契约只含 faction 102", north)
    chk(bool(warrior) and all(hero_cfg.hero_profession(base) == 1 for base in warrior),
        "战士契约只含 profession 1", warrior)
    chk(bool(lords) and all(hero_cfg.hero_lord_faction(base) > 0 for base in lords),
        "领主契约只含领主", lords)

    print("⑥ 材料自选箱：不再要求选择，直接发材料")
    gamedata.add_item(30722, 1)
    plan = plan_use(30722, 1, None)
    chk(plan["ok"] and plan["effects"], "不带 vChooseItemId 也直接结算", plan)
    chk(plan["effects"][0][0] in (15011, 15012, 15016),
        "直接产出职业纹章材料", plan["effects"])
    plan = plan_use(30722, 1, [15011])
    chk(plan["ok"], "给 15011 后成功", plan["code"])
    chk(plan["effects"] == [(15011, 60)], "效果 = 15011×60", plan["effects"])

    print("⑥b 英雄自选契约：英雄卡奖励直接创建英雄")
    plan = plan_use(35289, 1, [20047])
    chk(plan["ok"], "选择英雄卡 20047 后成功", plan["code"])
    chk(plan["heroes"] == [(2047, 1)], "20047 映射英雄 baseId 2047",
        plan["heroes"])
    chk(plan["effects"] == [], "英雄卡不会作为普通道具进背包", plan["effects"])

    print("⑦ 失败不写档")
    gamedata.set_currency(energy=5)
    gamedata.spend_item(1001, gamedata.item_count(1001))   # 清空药水
    body, label, ctx = run(10303, pack(10303, 1001, 1))
    chk(gamedata.item_count(1001) == 0, "药水仍 0")
    chk(int(gamedata.currency()["energy"]) == 5, "体力未变")
    chk(body is not None and len(body) >= 2, "仍然回了 10304（客户端不会卡 seq）")
    print("      %s" % label)

    print("⑧ 批量使用：多种药水一次用")
    gamedata.add_item(1001, 2)
    gamedata.add_item(3001, 2)
    gamedata.set_currency(energy=0)
    cs = proto2.enc(10323, {"vItem": [
        {"iItemBaseId": 1001, "iNum": 1},
        {"iItemBaseId": 3001, "iNum": 1},
    ]})
    ctx = {"cs": cs}
    body, label = h_batch_use(ctx)
    chk(gamedata.item_count(1001) == 1, "1001 2 -> 1", gamedata.item_count(1001))
    chk(gamedata.item_count(3001) == 1, "3001 2 -> 1", gamedata.item_count(3001))
    chk(int(gamedata.currency()["energy"]) == 70, "体力 0 -> 70（60+10，封顶）",
        gamedata.currency()["energy"])
    print("      %s" % label)

    print("⑨ 无效果道具：合法但拒绝，不白扣")
    gamedata.add_item(16001, 3)          # 稀有英雄魂石：use/drop/hero 全空
    before = gamedata.item_count(16001)
    body, label, ctx = run(10303, pack(10303, 16001, 1))
    chk(gamedata.item_count(16001) == before, "魂石数量未变")
    print("      %s" % label)

    print("⑩ 单次上限")
    plan = plan_use(1001, 10 ** 6, None)
    chk(not plan["ok"] and plan["code"] == "bad_num", "超大数量被拒", plan["code"])

    print("11. Hero boost books are materials, not inventory consumables")
    for iid in sorted(HERO_BOOST_MATERIAL_IDS):
        gamedata.add_item(iid, 1)
        before = gamedata.item_count(iid)
        body, label, ctx = run(10303, pack(10303, iid, 1))
        chk(gamedata.item_count(iid) == before, "inventory use leaves material intact")
        plan = plan_use(iid, 1, None, gamedata.heroes()[0]["iHeroId"])
        chk(not plan["ok"] and plan["code"] == "hero_growth_material",
            "even a target uid cannot use a growth material from inventory")

    print("⑫ 10313 碎片组合：18002 每 30 个产出 37×1")
    gamedata.add_item(18002, 33)
    before_reward = gamedata.item_count(37)
    ctx = {"cs": proto2.enc(10313, {"iCostItem": 18002, "iComposeTimes": 1})}
    body, label = h_composite(ctx)
    chk(gamedata.item_count(18002) == 3, "碎片 33 -> 3", gamedata.item_count(18002))
    chk(gamedata.item_count(37) == before_reward + 1, "产物 37 +1",
        gamedata.item_count(37))
    ops = {o for o, _b, _l in pushes(10313, ctx)}
    chk(20007 in ops and 20055 in ops, "同步碎片背包和特殊物品产物", ops)
    print("      %s" % label)

    print("⑬ 合成材料不足：不扣碎片、不发产物")
    frag_before = gamedata.item_count(18002)
    reward_before = gamedata.item_count(37)
    ctx = {"cs": proto2.enc(10313, {"iCostItem": 18002, "iComposeTimes": 1})}
    body, label = h_composite(ctx)
    chk(gamedata.item_count(18002) == frag_before, "材料不足时碎片不变")
    chk(gamedata.item_count(37) == reward_before, "材料不足时产物不变")
    chk(not pushes(10313, ctx), "失败不发变更推送")
    print("      %s" % label)

    print("⑭ 10329 批量组合：整批原子扣发")
    gamedata.add_item(18001, 60)
    got22_before = gamedata.item_count(22)
    cs = proto2.enc(10329, {"vCost": [{"iID": 18001, "iNum": 2}]})
    ctx = {"cs": cs}
    body, label = h_composite_batch(ctx)
    chk(gamedata.item_count(18001) == 0, "批量扣 18001×60")
    chk(gamedata.item_count(22) == got22_before + 2, "批量产出 22×2")
    chk(bool(pushes(10329, ctx)), "批量合成产生推送")
    print("      %s" % label)

    print()
    if fails:
        print("FAILED %d 项：" % len(fails))
        for f in fails:
            print("   -", f)
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(_selftest())
