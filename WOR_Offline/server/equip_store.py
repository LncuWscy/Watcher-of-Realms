# -*- coding: utf-8 -*-
"""装备仓库存储层（阶段481）。

=================================================================
【职责边界】
  · equip_sys.py  = 纯数值（给定参数算什么值）    ← 无状态
  · equip_store.py（本文件） = 状态（玩家有什么、穿了谁、锁没锁）+ 不变量校验
  · handlers 层   = 协议（解 CS / 拼 SC / 推送）
  三层单向依赖：handler → store → sys → cfg。反过来一律不允许（避免循环 import）。

【存档形状】
  gamedata.doc()["equips"] 里每一项（沿用阶段475 已有键名，保证老档可读）:
    {
      "iItemUid":        int,       # 唯一，来自 next_uid.equip
      "iItemId":         int,       # EquipBase.m_Equipid
      "iLevel":          int,       # 强化等级 1..16
      "iIntensifyExp":   int,       # 当前等级内经验进度
      "iStarLvl":        int,       # 星级 1..13
      "iHeroId":         int,       # 穿在哪个英雄身上，0=未穿
      "bLocked":         int,       # 1=锁定（分解/批量出售时跳过）
      "vMasterAttrList": [{"iAttrId","iValue"}],   # 派生缓存，写档时现算
      "vViceAttrList":   [{"iAttrId","iValue","iPoolId"}],
      "iVaryEffectId":   int,       # m_EffectID
      "iExclusiveEffectId": int,    # m_ExclusiveEffectID
      "iReforgeOneAttrId": int,     # 单条重铸锁定的属性
      "iExtraMasterAttrValue": int, # 主属性额外加成（GM 可加）
      "uiViceChangeAttrId": int,
      "vViceAttrMilepostCnt": [...],
      "_frozen":         bool,      # True = 属性由 GM 手填，不按公式重算
    }

【三条不变量】（任何写入路径都必须维持，`repair()` 负责把老档拉回合法）
  I1  同一 uid 只出现一次；next_uid.equip 必须大于所有已存在 uid
  I2  iHeroId 指向的英雄必须存在于 gamedata.heroes()；否则清零
  I3  每个英雄最多穿 VICE_MAX... 不，是**每部位一件**：
      同一 hero 下同一「部位(itemId 的 m_EquipType)」只允许一件。
      违者保留 uid 最小的那件，其余下阵（与客户端穿戴面板的槽位一致）。

【为什么属性是派生而不是权威】
  见 equip_sys 模块头：等级/星级一变属性就得跟着变，冻结会脱钩。
  所以每次读装备都调 `refresh(equip)` 重算 vMasterAttrList / vViceAttrList。
  `_frozen` 是唯一豁免（GM 手动注入自定义数值时用）。

自检：python equip_store.py
"""
import os
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import equip_sys
import gamedata

_lock = threading.RLock()
_rng = __import__("random").Random()


# ---------------------------------------------------------------- 原始访问
def all_equips():
    return gamedata.equips()


def by_uid(uid):
    u = int(uid)
    for e in gamedata.equips():
        if int(e.get("iItemUid") or 0) == u:
            return e
    return None


def by_uids(uids):
    want = {int(u) for u in (uids or [])}
    return [e for e in gamedata.equips() if int(e.get("iItemUid") or 0) in want]


def by_hero(hero_id):
    h = int(hero_id or 0)
    if not h:
        return []
    return [e for e in gamedata.equips() if int(e.get("iHeroId") or 0) == h]


def equipped_map():
    """{heroId: [equip, ...]}，只含已穿戴的。"""
    out = {}
    for e in gamedata.equips():
        h = int(e.get("iHeroId") or 0)
        if h:
            out.setdefault(h, []).append(e)
    return out


# ---------------------------------------------------------------- 派生属性刷新
def refresh(equip, force=False):
    """按当前 (itemId, star, level, 主属性池, 副属性池) 重算并写回属性缓存。

    `_frozen` 的装备整件跳过（GM/玩家手填的数值优先），force 也不例外 ——
    要回到公式值必须先解冻（见 set_vice_attrs 的调用方）。
    返回 equip 本身（便于链式调用）。

    【为什么存档要记 iMasterPoolId】
      EquipBase.m_MainStateWeighted 是**加权候选池**（实测 262 件装备有多个候选），
      客户端 Tip 上同一 id 的两件装备主属性可以不同。所以：
        · 建档时随机抽一次 → 写进 iMasterPoolId
        · 之后所有重算都用它（不重抽），否则每次登录主属性都变
      副属性同理，记 iPoolId 在每一条上。
    """
    if not equip:
        return equip
    # CmdEquipData stores special effects as uint64(groupId,index).  Historical
    # saves stored only EquipBase.m_EffectID/m_ExclusiveEffectID, which made the
    # client query index 0 and silently lose the effect.
    item_id = int(equip.get("iItemId") or 0)
    item_uid = int(equip.get("iItemUid") or 0)
    base_row = equip_sys.base(item_id) or {}
    # ★ 异化词条的「组」必须取自**套装**的 m_BlessEffectID，不是基础件的
    #   m_EffectID。两者在新版数据里不是同一个数（如 823021：base=1004，
    #   套装 723000 的 m_BlessEffectID=31004）。用 base 当兜底会把词条写成
    #   旧组的编号，客户端拿这个编号去查套装效果对不上 —— 界面卡住。
    #   套装的 BlessEffectID 为 0（该套装不可异化）时不写词条。
    # 已有词条但 group 指向旧编号 = 存量脏数据，纠正到套装的真值。
    #   只处理「本来就有词条」的装备：新建装备 iVaryEffectId=0，
    #   不能因为套装可异化就自动填一个（那会让它一出生就被判为
    #   「已异化」，重铸/异化都进不去）。
    raw_effect = int(equip.get("iVaryEffectId") or 0)
    effect_fallback = base_row.get("m_EffectID")
    if raw_effect > 0:
        try:
            import equip_cfg as _C
            suit_row = _C.suit(equip_sys.suit_of(item_id)) or {}
            want = int(suit_row.get("m_BlessEffectID") or 0)
        except Exception:                                # noqa: BLE001
            want = 0
        if want > 0 and (raw_effect >> 32) != want:
            # 丢掉旧组；兜底也换成套装的真值，否则 normalize 会按 base
            #   的旧编号再抽一次，等于没修。
            equip["iVaryEffectId"] = 0
            effect_fallback = want
        elif want > 0:
            effect_fallback = want
    equip["iVaryEffectId"] = equip_sys.normalize_effect_id(
        equip.get("iVaryEffectId"), effect_fallback, seed=item_uid)
    equip["iExclusiveEffectId"] = equip_sys.normalize_effect_id(
        equip.get("iExclusiveEffectId"), base_row.get("m_ExclusiveEffectID"),
        seed=item_uid)
    # _frozen = 属性由 GM 手填（或玩家词条工坊写入），**整件交还给存档**。
    # force 也不重算：要回到公式值必须先解冻（清 pinned + 置 _frozen=False）。
    if equip.get("_frozen"):
        return equip
    star = int(equip.get("iStarLvl") or 1)
    level = int(equip.get("iLevel") or 0)
    extra = int(equip.get("iExtraMasterAttrValue") or 0)
    # 主属性池：没有就抽一次并落档（之后固定）
    pool_id = int(equip.get("iMasterPoolId") or 0)
    if not pool_id:
        pool_id = equip_sys.master_pool_of(item_id) or 0
        if pool_id:
            equip["iMasterPoolId"] = pool_id
    # 副属性：已有条目沿用 poolId/attrId/value；只在建档时随机生成一次。
    # ⚠️ 存档里必须**同时**记 iAttrId（Attribute id，内部算属性用）与 iPoolId（线上用）。
    #    早期实现用 `pid = v.get("iPoolId") or aid` 回退，会把 Attribute id 当池 id
    #    写进 iPoolId —— 9(气血) 与 9(暴击率) 撞号，之后线上就发错，格子/详情全乱。
    cur = equip.get("vViceAttrList") or []
    if cur:
        vice = []
        for v in cur:
            aid = int(v.get("iAttrId") or 0)
            pid = int(v.get("iPoolId") or 0)
            if not pid:
                # 老档没有 poolId：按 Attribute id 反查一个同属性的池
                pid = equip_sys.pool_id_for_attr(aid)
            if pid:
                # 池是权威：attrId 以池行为准，避免历史错位继续传染
                aid = equip_sys.vice_attr_from_pool(pid) or aid
            val = int(v.get("iValue") or 0)
            limit = equip_sys.vice_show_max(pid, star)
            # 旧版错误地把所有前置区间累加，能产生 10050、2017 这类远超
            # 客户端显示上限的坏值。只修这种明确损坏的数据，正常随机值永久保留。
            if not v.get("pinned") and (val <= 0 or (limit > 0 and val > limit)):
                val = equip_sys.vice_value(item_id, star, level, pid,
                                           deterministic=False)
            vice.append({"iAttrId": aid, "iValue": val, "iPoolId": pid})
    else:
        # 有 iSeed 就按件确定性 roll：同一件重登/重算都得到同一组词条，
        # 不同件之间仍然不同。没有 seed 的老档保持原随机行为。
        seed = int(equip.get("iSeed") or 0)
        vice = [{"iAttrId": aid, "iValue": val, "iPoolId": pid}
                for pid, aid, val in equip_sys.roll_vice(
                    item_id, star, level,
                    deterministic=bool(seed), salt=seed or 0)]
    view = equip_sys.attrs_of(item_id, star, level,
                              [(v["iAttrId"], v["iValue"]) for v in vice],
                              master_pool=pool_id, extra_master=extra,
                              apply_milepost=False)
    # ⚠️ vMasterAttrList 是「主属性」缓存；副属性的**全部**条目留在 vViceAttrList 里，
    #   不在这里截断 —— 截断是「生效」概念，只影响 attrs_of/score_of/战斗，
    #   存档必须保住所有词条，否则玩家升上去的词条会丢。
    #   客户端也只认 vViceAttrList 全量 + 自己按 iIntensifyLvl 判断生效到第几条。
    equip["vMasterAttrList"] = [{"iAttrId": a, "iValue": v} for a, v in view["master"]]
    equip["vViceAttrList"] = vice
    return equip


def refresh_all():
    changed = False
    with _lock:
        for e in gamedata.equips():
            before_effects = (int(e.get("iVaryEffectId") or 0),
                              int(e.get("iExclusiveEffectId") or 0))
            before = [(int(v.get("iAttrId") or 0), int(v.get("iPoolId") or 0),
                       int(v.get("iValue") or 0))
                      for v in (e.get("vViceAttrList") or [])]
            refresh(e)
            after_effects = (int(e.get("iVaryEffectId") or 0),
                             int(e.get("iExclusiveEffectId") or 0))
            after = [(int(v.get("iAttrId") or 0), int(v.get("iPoolId") or 0),
                      int(v.get("iValue") or 0))
                     for v in (e.get("vViceAttrList") or [])]
            changed = changed or before != after or before_effects != after_effects
    if changed:
        _touch()
    return len(gamedata.equips())


# ---------------------------------------------------------------- 创建
def create(item_id, star=None, level=None, hero_id=0, locked=False, _persist=True, **kw):
    """造一件装备并入档。返回装备 dict。

    Stage rewards must pass their configured star explicitly. The default
    below is a legacy GM/seed fallback, not the official stage rarity model.

    [阶段504] **星级缺省不再恒为 1**。原因：客户端的品质、边框、强化上限
    全部由 `iStarLvl` 派生（EquipData `_CreateEquip` pc132-135 →
    `GetQualityByStarLvl(iStarLvl)` → `c_Frame = "common_Image_Depot_110"..品质`），
    而 `CmdEquipData` 里根本没有 iQuality 字段可以下发。
    旧实现把所有新装备都造成 1 星 ⇒ 背包 609 件全是白框（用户报的就是这个）。

    现在缺省走 `equip_rank.star_for(itemId, uid)`：按装备自身阶位
    （套装 m_SuitLevel / m_EquipScore / Item.m_Quality==6）在区间内确定性取星，
    见 equip_rank.GRADES。显式传 star= 仍然优先（GM 面板要用）。

    强化等级缺省 0（0 基）；创建时按该星上限夹一次 —— 1/2 星上限是 0，
    不夹会让客户端 Tip 显示"不能强化却已经强过"。
    """
    item_id = int(item_id)
    base = equip_sys.base(item_id)
    if not base:
        raise ValueError("itemId %d 不在 EquipBase 里" % item_id)
    uid = gamedata._next("equip")
    if star is None:
        st = _default_star(item_id, uid)
    else:
        st = max(equip_sys.STAR_MIN, min(equip_sys.STAR_MAX, int(star)))
    cap = equip_sys.max_level_of(st)
    want_lv = int(level if level is not None else 0)
    lv = max(equip_sys.LEVEL_MIN, min(cap if cap > 0 else 0, want_lv))
    e = {
        "iItemUid": uid,
        "iItemId": item_id,
        "iLevel": lv,
        "iIntensifyExp": 0,
        "iStarLvl": st,
        "iHeroId": int(hero_id or 0),
        "bLocked": 1 if locked else 0,
        "iVaryEffectId": int(base.get("m_EffectID") or 0),
        "iExclusiveEffectId": int(base.get("m_ExclusiveEffectID") or 0),
        # 本件的随机种子：同款多件的词条差异来自这里（roll_vice 的 salt）
        "iSeed": _rng.randrange(1, 2 ** 31),
    }
    e.update(kw)
    refresh(e, force=True)
    with _lock:
        gamedata.equips().append(e)
    # Atomic batch callers commit the whole purchase after every item exists.
    if _persist:
        _touch()
    try:
        import quest_taps
        quest_taps.emit("equip_gain", item_id=item_id, level=lv, star=st, equip=e)
    except Exception:                                   # noqa: BLE001
        pass
    return e


def _default_star(item_id, uid):
    """按阶位给默认星级（equip_rank 不可用时退回最低**可强化**档 3 星）。"""
    try:
        import equip_rank
        s = int(equip_rank.star_for(item_id, uid))
        if equip_sys.max_level_of(s) > 0:
            return max(equip_sys.STAR_MIN, min(equip_sys.STAR_MAX, s))
    except Exception:                                   # noqa: BLE001
        pass
    return 3


def create_many(item_ids):
    return [create(i) for i in item_ids]


# ---------------------------------------------------------------- 删除
def remove(uids):
    """删除指定 uid 的装备，返回实际删除的 uid 列表。

    不变量 I2：删除时不动 hero，英雄身上的装备没了客户端会自动空槽。
    """
    want = {int(u) for u in (uids or [])}
    if not want:
        return []
    d = gamedata.doc()
    kept, gone = [], []
    with _lock:
        for e in d["equips"]:
            if int(e.get("iItemUid") or 0) in want:
                gone.append(int(e["iItemUid"]))
            else:
                kept.append(e)
        d["equips"] = kept
    if gone:
        _touch()
    return gone


def remove_one(uid):
    g = remove([uid])
    return bool(g)


# ---------------------------------------------------------------- 穿脱
def put_on(uids, hero_id):
    """把若干件装备穿到 hero_id 身上。

    返回 (穿上成功的 uid 列表, [(uid, 原因), ...])。
    校验：
      · 装备存在
      · hero 存在（I2）
      · 同部位冲突：先把该英雄该部位已穿的卸下（客户端「替换」行为）
      · 锁定不影响穿戴
    """
    h = int(hero_id or 0)
    if h and not _hero_exists(h):
        return [], [(int(u), "hero_not_found") for u in (uids or [])]
    ok, bad = [], []
    with _lock:
        for uid in (uids or []):
            e = by_uid(uid)
            if not e:
                bad.append((int(uid), "not_found"))
                continue
            et = equip_sys.equip_type_of(e.get("iItemId", 0))
            # 同部位替换
            if et is not None:
                for other in gamedata.equips():
                    if other is e:
                        continue
                    if int(other.get("iHeroId") or 0) != h:
                        continue
                    if equip_sys.equip_type_of(other.get("iItemId", 0)) == et:
                        other["iHeroId"] = 0
            e["iHeroId"] = h
            ok.append(int(uid))
    if ok:
        _touch()
    return ok, bad


def put_off(uids, hero_id=0):
    """卸下。hero_id 给了就只卸该英雄身上的（校验归属），否则按 uid 直接卸。"""
    h = int(hero_id or 0)
    ok, bad = [], []
    with _lock:
        for uid in (uids or []):
            e = by_uid(uid)
            if not e:
                bad.append((int(uid), "not_found"))
                continue
            if h and int(e.get("iHeroId") or 0) not in (0, h):
                bad.append((int(uid), "not_on_hero"))
                continue
            e["iHeroId"] = 0
            ok.append(int(uid))
    if ok:
        _touch()
    return ok, bad


def batch_off_hero(hero_id):
    """把一个英雄身上所有装备卸下（BatchHeroPutOff）。"""
    h = int(hero_id or 0)
    n = 0
    with _lock:
        for e in gamedata.equips():
            if int(e.get("iHeroId") or 0) == h:
                e["iHeroId"] = 0
                n += 1
    if n:
        _touch()
    return n


# ---------------------------------------------------------------- 锁定
def lock(uid, locked):
    e = by_uid(uid)
    if not e:
        return False
    e["bLocked"] = 1 if locked else 0
    _touch()
    return True


def batch_lock(uids, locked):
    n = 0
    for uid in (uids or []):
        if lock(uid, locked):
            n += 1
    return n


# ---------------------------------------------------------------- 成长
def intensify(uid, exp_add, material_used=None):
    """强化。材料扣除由 handler 层做（它管物品），这里只管等级。"""
    e = by_uid(uid)
    if not e:
        return None
    r = equip_sys.intensify(e, exp_add, star=int(e.get("iStarLvl") or 1))
    refresh(e)
    _touch()
    r["uid"] = int(uid)
    return r


def advance(uid):
    e = by_uid(uid)
    if not e:
        return None
    r = equip_sys.advance(e)
    if r.get("ok"):
        refresh(e, force=True)      # 升星后按新星级重算（advance 已解冻，手填值不再保留）
        _touch()
    r["uid"] = int(uid)
    return r


# ---------------------------------------------------------------- 重铸
def recast_all(uid, rng=None):
    """整体重铸：副属性全部重 roll（条数按 EquipRecastRule）。"""
    e = by_uid(uid)
    if not e:
        return None
    item_id = e.get("iItemId", 0)
    star = int(e.get("iStarLvl") or 1)
    level = int(e.get("iLevel") or 1)
    n = equip_sys.recast_vice_count()
    rolled = equip_sys.roll_vice(item_id, star, level, count=n,
                                 rng=rng or _rng, deterministic=False)
    e["vViceAttrList"] = [{"iAttrId": aid, "iValue": val, "iPoolId": pid}
                          for pid, aid, val in rolled]
    # 重铸后的数值是「这一次 roll 出来的真值」，必须钉住不被重算覆盖
    for v in e["vViceAttrList"]:
        v["pinned"] = True
    refresh(e, force=True)
    _touch()
    return e


def recast_one(uid, attr_id, rng=None):
    """单条重铸：只换指定 attrId 那一条的数值。返回 (equip, newValue) 或 (None, None)。"""
    e = by_uid(uid)
    if not e:
        return None, None
    aid = int(attr_id)
    vices = e.get("vViceAttrList") or []
    for v in vices:
        if int(v.get("iAttrId") or 0) == aid:
            pid = int(v.get("iPoolId") or aid)
            nv = equip_sys.recast_value(e.get("iItemId", 0),
                                        int(e.get("iStarLvl") or 1),
                                        int(e.get("iLevel") or 1), pid,
                                        rng=rng or _rng)
            v["iValue"] = nv
            v["pinned"] = True
            e["iReforgeOneAttrId"] = aid
            refresh(e, force=True)
            _touch()
            return e, nv
    return None, None


# ---------------------------------------------------------------- 查询视图
def equipped_of_all():
    """{heroId: [equip...]}，带 refresh。"""
    return equipped_map()


def stats_summary(hero_id):
    """某英雄身上装备的合计属性 + 套装激活。GM 面板与战斗属性管线都可用。"""
    lst = by_hero(hero_id)
    total = {}
    for e in lst:
        refresh(e)
        for a in (e.get("vMasterAttrList") or []):
            total[int(a["iAttrId"])] = total.get(int(a["iAttrId"]), 0) + int(a["iValue"])
        for a in (e.get("vViceAttrList") or []):
            total[int(a["iAttrId"])] = total.get(int(a["iAttrId"]), 0) + int(a["iValue"])
    return {
        "heroId": int(hero_id),
        "count": len(lst),
        "attrs": sorted(total.items()),
        "suits": equip_sys.suit_active(lst),
    }


# ---------------------------------------------------------------- 自定义词条（阶段539）
def master_pairs_of(equip):
    """主属性 [(attrId, value)] —— 存档缓存值，GM 手填的也在这一份里。"""
    return [(int(a.get("iAttrId") or 0), int(a.get("iValue") or 0))
            for a in (equip.get("vMasterAttrList") or [])]


def score_of_equip(equip):
    """按**存档缓存值**算评分（含 GM 手填），与详情/列表同一口径。

    不走 equip_sys.score_of(itemId, star, level)：那是按配置公式重算，
    自定义过的装备在面板上就会和游戏里显示的分数对不上。
    只计入当前等级下生效的副属性 —— 与客户端 _CalcEquipViceAttr 的里程碑一致。
    """
    if not equip:
        return 0
    lst = equip.get("vViceAttrList") or []
    n = equip_sys.vice_unlocked_count(equip, len(lst))
    pairs = master_pairs_of(equip) + [
        (int(v.get("iAttrId") or 0), int(v.get("iValue") or 0)) for v in lst[:n]]
    return equip_sys.score_of_pairs(pairs)


def _pools_by_attr(kind):
    """{attrId: [poolId...]} —— 来自两张池表，不硬编码。"""
    rows = (equip_sys.master_attr_choices() if kind == "master"
            else equip_sys.vice_attr_choices())
    return {int(a): list(ps) for (a, _n, _pc, ps) in rows}


def _clean_rows(rows, pools, kind, notes):
    """[{attrId,value,poolId?}] -> 干净的 [(attrId, value, poolId)]，坏行记进 notes。"""
    out, seen = [], set()
    for x in rows or []:
        if not isinstance(x, dict):
            continue
        aid = int(x.get("attrId") or x.get("iAttrId") or 0)
        if not aid:
            continue
        cand = pools.get(aid, [])
        pid = int(x.get("poolId") or x.get("iPoolId") or 0)
        if pid not in cand:
            pid = (cand or [0])[0]
        if not pid:
            notes.append("%s属性 %d 没有对应池，已跳过" % ("主" if kind == "master" else "副", aid))
            continue
        if aid in seen:
            notes.append("%s属性 %d 重复，已去重" % ("主" if kind == "master" else "副", aid))
            continue
        seen.add(aid)
        val = int(x.get("value", x.get("iValue", 0)) or 0)
        out.append((aid, max(0, val), pid))
    if kind == "master" and len(out) > 1:
        notes.append("主属性只保留 1 条（客户端只有一格）")
        out = out[:1]
    if kind == "vice" and len(out) > equip_sys.VICE_MAX:
        notes.append("副属性超过 %d 条，已截断" % equip_sys.VICE_MAX)
        out = out[:equip_sys.VICE_MAX]
    return out


def set_vice_attrs(uid, vice, master=None):
    """整组替换主/副属性（GM 自定义、模型工作台、玩家词条工坊共用的唯一写入口）。

    ★ 写入的每一条都打 pinned=True，并把整件置 _frozen：
      refresh() 每次读都会按公式重算，不打标的值下一次刷新就没了。
      _frozen 同时让「主属性池」那一层也放过它（主属性没有 pinned 可言）。
    解冻由调用方负责（清 pinned + pop vViceAttrList + refresh(force=True)），
    这里不替它决定。

    返回 (equip, changed, notes)；uid 不存在时 (None, [], [...]).
    """
    e = by_uid(uid)
    if e is None:
        return None, [], ["uid %d 不存在" % int(uid or 0)]
    changed, notes = [], []
    with _lock:
        if isinstance(master, list):
            rows = _clean_rows(master, _pools_by_attr("master"), "master", notes)
            if rows:
                e["vMasterAttrList"] = [{"iAttrId": a, "iValue": v, "pinned": True}
                                        for a, v, _p in rows]
                e["iMasterPoolId"] = rows[0][2]
                changed.append("主属性 %d 条" % len(rows))
        if isinstance(vice, list):
            rows = _clean_rows(vice, _pools_by_attr("vice"), "vice", notes)
            # 空数组 = 清空；None = 不动（玩家入口只改主属性时走这条）
            e["vViceAttrList"] = [{"iAttrId": a, "iValue": v, "iPoolId": p,
                                   "pinned": True} for a, v, p in rows]
            changed.append("副属性 %d 条" % len(rows))
        if changed:
            e["_frozen"] = True
            changed.append("frozen=True")
    return e, changed, notes


def refund_coin_silent(amount):
    """退回金币，不触发任务打点（写入异常回滚专用，不算玩家进账）。"""
    n = max(0, int(amount or 0))
    if not n:
        return 0
    with _lock:
        c = gamedata.doc().setdefault("currency", {})
        c["coin"] = int(c.get("coin") or 0) + n
    return n


def _selftest_custom():
    """阶段539 自定义词条层的自检：不打标的值活不过一次 refresh。"""
    import tempfile
    import state

    fails = []

    def chk(cond, msg):
        if not cond:
            fails.append(msg)
            print("   FAIL %s" % msg)
        else:
            print("   ok   %s" % msg)

    tmp = tempfile.mkdtemp(prefix="wor_eqc_")
    state.SAVE_PATH = os.path.join(tmp, "save.json")
    gamedata._D = None
    gamedata.load()
    e = create(100101, star=6, level=16)
    uid = int(e["iItemUid"])
    base_score = score_of_equip(e)
    spec = equip_sys.player_custom_spec(100101, 6, 16)
    chk(spec["master"] and spec["vice"], "真值表来自该装备自己的池")
    chk(all(x["max"] > 0 for x in spec["vice"]), "每条副属性有上限")

    m = spec["master"][0]
    v0, v1 = spec["vice"][0], spec["vice"][1]
    e2, ch2, notes = set_vice_attrs(uid, [{"attrId": v0["attrId"], "value": v0["max"]},
                                          {"attrId": v1["attrId"], "value": 7}],
                                    master=[{"attrId": m["attrId"], "value": 888}])
    chk(e2 is not None and e2.get("_frozen"), "写入后自动冻结")
    chk([x["iValue"] for x in e2["vViceAttrList"]] == [v0["max"], 7], "副属性按填写落档")
    chk([x["iValue"] for x in e2["vMasterAttrList"]] == [888], "主属性落档")
    chk(all(x.get("pinned") for x in e2["vViceAttrList"]), "每条副属性都打 pinned")
    for _ in range(3):
        refresh(e2, force=True)
    chk([x["iValue"] for x in e2["vViceAttrList"]] == [v0["max"], 7],
        "3 次 force refresh 后手填值不变")
    chk(score_of_equip(e2) != base_score, "自定义后评分按新值算")

    # 无效属性 / 池不匹配 / 超条数
    _e3, _c3, _n3 = set_vice_attrs(uid, [{"attrId": 999999, "value": 1}])
    chk(any("999999" in x for x in _n3), "无效属性 id 被跳过并说明")
    chk(_e3["vViceAttrList"] == [], "全无效时副属性为空（不写死数据）")
    _e4, _c4, _n4 = set_vice_attrs(uid, [{"attrId": a, "value": 1}
                                         for a in (1, 2, 5, 7, 24, 29)])
    chk(len(_e4["vViceAttrList"]) <= equip_sys.VICE_MAX,
        "超过 %d 条被截断" % equip_sys.VICE_MAX)
    chk(refund_coin_silent(0) == 0, "退 0 金币是空操作")

    print("\n%s（%d 处失败）" % ("ALL PASS" if not fails else "FAILED", len(fails)))
    return fails


# ---------------------------------------------------------------- 不变量修复
def _align_vice_pools(equip):
    """把副属性的 iPoolId / iAttrId 对齐到配置（修历史错位）。

    返回修了几条。幂等。
    判据：`池行的 m_ViceStateTypeid` 必须等于这条的 `iAttrId`。
    不相等说明历史上把 Attribute id 当池 id 写进去了（9=气血 vs 池9=暴击率），
    此时以「能被池行解释的那个」为准重新对齐：
      · 若 iAttrId 本身是个合法 Attribute id → 反查同属性的池
      · 若 iPoolId 是个合法池 id 且其 attr 与 iAttrId 不同 → 以池为准改 attrId
    """
    lst = equip.get("vViceAttrList") or []
    n = 0
    for v in lst:
        aid = int(v.get("iAttrId") or 0)
        pid = int(v.get("iPoolId") or 0)
        if pid:
            real = equip_sys.vice_attr_from_pool(pid)
            if real and real != aid:
                v["iAttrId"] = real
                n += 1
            continue
        # 没有 poolId：按 attrId 反查
        np_ = equip_sys.pool_id_for_attr(aid)
        if np_:
            v["iPoolId"] = np_
            real = equip_sys.vice_attr_from_pool(np_)
            if real != aid:
                v["iAttrId"] = real
            n += 1
    return n


def _hero_exists(hero_id):
    h = int(hero_id or 0)
    return any(int(x.get("iHeroId") or 0) == h for x in gamedata.heroes())


def repair():
    """把存档拉回三条不变量。幂等，可每次 load 都调。

    返回 {"dup","orphan","slot","uid","attr","vice","star","cap"}
    [阶段504] 新增 star（1/2 星 → 阶位星级）与 cap（强化等级夹到配置上限）。
    """
    stat = {"dup": 0, "orphan": 0, "slot": 0, "uid": 0, "attr": 0, "vice": 0,
            "star": 0, "vice2": 0, "cap": 0, "value": 0}
    with _lock:
        d = gamedata.doc()
        # I1：uid 去重 + next_uid 抬到 max+1
        seen, kept = set(), []
        for e in d.get("equips") or []:
            u = int(e.get("iItemUid") or 0)
            if u <= 0 or u in seen:
                stat["dup"] += 1
                continue
            seen.add(u)
            kept.append(e)
        d["equips"] = kept
        mx = max(seen) if seen else 0
        nu = d.setdefault("next_uid", {})
        if int(nu.get("equip") or 1) <= mx:
            nu["equip"] = mx + 1
            stat["uid"] += 1
        # I2：孤儿 iHeroId 清零
        for e in d["equips"]:
            h = int(e.get("iHeroId") or 0)
            if h and not _hero_exists(h):
                e["iHeroId"] = 0
                stat["orphan"] += 1
        # I3：同英雄同部位只留 uid 最小的
        buckets = {}
        for e in d["equips"]:
            h = int(e.get("iHeroId") or 0)
            if not h:
                continue
            et = equip_sys.equip_type_of(e.get("iItemId", 0))
            if et is None:
                continue
            buckets.setdefault((h, et), []).append(e)
        for (_h, _et), lst in buckets.items():
            if len(lst) <= 1:
                continue
            lst.sort(key=lambda x: int(x.get("iItemUid") or 0))
            for e in lst[1:]:
                e["iHeroId"] = 0
                stat["slot"] += 1
        # 属性缓存 + 主属性池补齐 + 副属性池对齐。
        # ⚠️ 判据不能只看「vMasterAttrList 为空」：阶段475 的老档**有属性**
        #    （当时是硬编码公式算的），但没有 iMasterPoolId。
        #    只看主属性会让这 14 件老装备永远拿不到 poolId -> 每次重算都重新抽池
        #    -> 主属性在客户端 Tip 上会漂移。所以两个条件都要查。
        for e in d["equips"]:
            if e.get("_frozen"):
                continue
            fixed = _align_vice_pools(e)
            if fixed:
                stat["vice"] += fixed
            if not e.get("iMasterPoolId") or not e.get("vMasterAttrList"):
                refresh(e, force=True)
                stat["attr"] += 1
        # ★ [阶段504] 星级迁移 + 强化等级夹取。
        #   老档（阶段481 起）**所有装备都是 1 星**（实测 609/609），
        #   而客户端 iQuality = GetQualityByStarLvl(iStarLvl)：
        #   1 星 ⇒ 品质 1 ⇒ 边框 common_Image_Depot_1101 = 白框。
        #   用户看到的"全是白边"就是这一条，不是缺字段、不是少图集。
        #   同时 1 星在配置里强化上限是 0 级（vEquipQualityLevelLimit[1]=0），
        #   所以 1 星装备连强化按钮都该是灰的 —— 迁到阶位星级后才有玩法。
        stat["star"] = _migrate_stars(d["equips"])
        # ★ [红装变金装修复] quality=6 的神话红装过去被 grade_of 判到 star5/7/8，
        #   老存档里这些装备仍是错星（金装3条）。这里把它们的星级归位到 6，
        #   让客户端重画红框 + 4 条词条。跳过 GM 手填(_frozen)与任务奖励锁定星。
        stat["red"] = _migrate_red_gear(d["equips"])
        stat["vice2"] = _migrate_vice_counts(d["equips"])
        stat["cap"] = _clamp_levels(d["equips"])
        # 星级/词条数迁移完成后再刷新一次。正常词条值保持不变；仅修复旧累加
        # 公式造成的越界值，并让修复在本次 load 中立刻持久化。
        for e in d["equips"]:
            before = [int(v.get("iValue") or 0) for v in (e.get("vViceAttrList") or [])]
            refresh(e)
            after = [int(v.get("iValue") or 0) for v in (e.get("vViceAttrList") or [])]
            stat["value"] += sum(1 for a, b in zip(before, after) if a != b)
    if any(stat.values()):
        _touch()
    return stat


def _migrate_stars(equips):
    """Repair only invalid/missing stars; a set ID does not dictate rarity.

    Stage rewards select iStarLvl from EquipStarViceWeight. The same modern
    set can legitimately be rare, epic or legendary, and must stay that way
    through login repair. Never reroll a valid item's affixes here.
    """
    n = 0
    for e in equips:
        if e.get("_frozen") or e.get("_questRewardStar"):
            continue
        iid = int(e.get("iItemId") or 0)
        cur = int(e.get("iStarLvl") or 0)
        if equip_sys.STAR_MIN <= cur <= equip_sys.STAR_MAX:
            continue
        want = _default_star(iid, int(e.get("iItemUid") or 0))
        if want == cur:
            continue
        e["iStarLvl"] = want
        # 星级变了 ⇒ 主属性列 / 词条条数 / 数值档位全要重算
        e.pop("vViceAttrList", None)     # 让 refresh 按新星级的条数重新 roll
        refresh(e, force=True)
        n += 1
    return n


def _migrate_red_gear(equips):
    """把 quality=6 神话红装的错星归位到 star6（红框 + 4 条词条）。

    客户报「T2 红装/古灵套变金装、只有 3 条词条」：这批 74 件 920xxx 装备
    Item.m_Quality=6，本该 star6(quality6 红框/4词条)。旧 grade_of 按套装
    判到 star5(金/3条)/star7(3条)/star8，老存档里错误星级被固化。
    grade_of 已修，这里负责把已有存档迁移。幂等：已是 star6 的不动。
    保护：GM 手填(_frozen)、任务奖励锁定星(_questRewardStar) 不动；
    玩家若已把红装升到 star>6（真升星）保留，不倒退。
    """
    n = 0
    try:
        import equip_cfg
        suits = equip_cfg.cfg()["suit"]
    except Exception:  # noqa: BLE001
        suits = {}
    for e in equips:
        if e.get("_frozen") or e.get("_questRewardStar"):
            continue
        iid = int(e.get("iItemId") or 0)
        b = equip_sys.base(iid) or {}
        # 与 equip_rank.grade_of 同一判据：quality6(920xxx) 或 icon_suit_G_*(TR三套)。
        is_red = int(b.get("quality") or 0) == 6
        if not is_red:
            suitid = int(b.get("m_EquipSuitid") or 0)
            su = suits.get(str(suitid)) or suits.get(suitid) or {}
            is_red = str(su.get("m_SuitIcon") or "").startswith("icon_suit_G_")
        if not is_red:
            continue
        cur = int(e.get("iStarLvl") or 0)
        # 已是红框档或玩家升得更高：保留，不倒退。
        if cur >= 6:
            continue
        # 只修 bug 档（star<6 的金装错星）。
        e["iStarLvl"] = 6
        e.pop("vViceAttrList", None)   # 让 refresh 按 4 词条重 roll
        # ★ [2026-12-07] 等级也要补：客户端每条词条按 EquipMilepost=4 级解锁，
        #   iLevel=0 时详情面板显示「+4解锁 / +8解锁」而不是词条数值
        #   （客户截图那件正是这样）。红装固有 4 条 ⇒ 至少要 4*4=16 级才全部可见。
        _cap = equip_sys.max_level_of(6)
        _want_vice = equip_sys.vice_count(iid, 6) or 4
        _want_lv = min(_cap, 4 * max(1, _want_vice)) if _cap > 0 else 0
        if int(e.get("iLevel") or 0) < _want_lv:
            e["iLevel"] = _want_lv
        refresh(e, force=True)
        n += 1
    return n

def _migrate_vice_counts(equips):
    """把词条数校正到该星级应有条数（补足或裁掉）。返回改了几件。

    只在「存档条数 != 该星固有数」时动手：
      · 多出来的**从尾部裁掉**（保留先解锁的前几条，玩家投入不浪费）
      · 少了的**从装备自己的候选池补**，新条目打在末尾
    与 `_migrate_stars` 分开是为了幂等性：星级对了但条数没对的档也能被修正。
    """
    n = 0
    for e in equips:
        if e.get("_frozen"):
            continue
        iid = int(e.get("iItemId") or 0)
        st = int(e.get("iStarLvl") or 1)
        # 期望条数 = min(该星固有数, 该装备可用属性池数量)
        #   ⚠️ 900003/900004 这类装备 m_ViceStateWeighted 是空的、只有 2 个固定池，
        #   物理上只能出 2 条。硬补成 3 条只会造出重复属性的错数据，
        #   所以这里按池子数量封顶，而不是硬凑。
        want = min(equip_sys.vice_count(iid, st),
                   len(equip_sys.vice_pool_choices(iid)) or 0)
        cur = list(e.get("vViceAttrList") or [])
        if len(cur) == want:
            continue
        if len(cur) > want:
            e["vViceAttrList"] = cur[:want]
        else:
            have = {int(v.get("iAttrId") or 0) for v in cur}
            level = int(e.get("iLevel") or 0)
            extra = equip_sys.roll_vice(iid, st, level,
                                        count=want - len(cur), deterministic=True)
            for pid, aid, val in extra:
                if aid in have:
                    continue
                have.add(aid)
                cur.append({"iAttrId": aid, "iValue": val, "iPoolId": pid})
            e["vViceAttrList"] = cur
        refresh(e, force=True)
        n += 1
    return n


def _clamp_levels(equips):
    """把强化等级夹进该星级的配置上限。返回夹了几件。

    配置真值（vEquipQualityLevelLimit，按星级索引）里 1/2 星是 0 级、
    7 星是 12 级。老档如果有"超过上限"的等级（旧 max_level_of 是错的，
    允许 3 星练到 16 级），客户端 Tip 会显示一个配置里不存在的等级。
    """
    n = 0
    for e in equips:
        if e.get("_frozen"):
            continue
        st = int(e.get("iStarLvl") or 1)
        cap = equip_sys.max_level_of(st)
        lv = int(e.get("iLevel") or 0)
        if lv > cap:
            e["iLevel"] = cap
            e["iIntensifyExp"] = 0
            refresh(e, force=True)
            n += 1
    return n


# ---------------------------------------------------------------- 内部
def _touch():
    try:
        gamedata.flush()
    except Exception:                                   # noqa: BLE001
        pass


# ---------------------------------------------------------------- 自检
def _selftest():
    import tempfile
    import state

    fails = []

    def chk(cond, msg):
        if not cond:
            fails.append(msg)
            print("   FAIL %s" % msg)
        else:
            print("   ok   %s" % msg)

    tmp = tempfile.mkdtemp(prefix="wor_eq_")
    state.SAVE_PATH = os.path.join(tmp, "save.json")
    gamedata._D = None
    gamedata.load()

    print("① 建档（无英雄时）")
    gamedata.seed_heroes()
    chk(len(gamedata.heroes()) == 10, "有 10 个英雄")

    print("② 创建装备")
    e1 = create(100101)
    e2 = create(100102)
    print("   ", e1["iItemUid"], e1["iItemId"], "star", e1["iStarLvl"], "lv", e1["iLevel"])
    chk(e1["iItemUid"] != e2["iItemUid"], "uid 唯一")
    chk(bool(e1.get("vMasterAttrList")), "主属性已生成")
    # [阶段505] 条数按星级（官方图）：3★ 稀有只有 1 条，6★ 神话 4 条。
    #   旧断言写 `>= 2` 是按"恒 2 条"的错误口径写的，现在跟着真值走。
    _want = equip_sys.vice_count(100101, int(e1["iStarLvl"]))
    chk(len(e1.get("vViceAttrList") or []) == _want,
        "副属性条数 = 该星级固有数（%d 条）" % _want)
    chk(by_uid(e1["iItemUid"]) is not None, "能按 uid 取回")

    print("③ 穿戴（含同部位替换）")
    hid = gamedata.heroes()[0]["iHeroId"]
    ok, bad = put_on([e1["iItemUid"]], hid)
    chk(ok == [e1["iItemUid"]] and not bad, "穿上成功")
    chk(int(by_uid(e1["iItemUid"])["iHeroId"]) == hid, "iHeroId 落到存档")
    # 同部位第二件 100103（type 同 100101 应视配置而定，这里挑同 type 的）
    same = _find_same_type(e1["iItemId"])
    if same:
        e3 = create(same)
        put_on([e3["iItemUid"]], hid)
        chk(int(by_uid(e1["iItemUid"])["iHeroId"]) == 0,
            "同部位自动替换（旧件下阵）")
        chk(int(by_uid(e3["iItemUid"])["iHeroId"]) == hid, "新件上身")

    print("④ 重复穿戴同部位只留一件（invariant I3）")
    st = repair()
    print("   repair:", st)
    lst = by_hero(hid)
    types = [equip_sys.equip_type_of(x["iItemId"]) for x in lst]
    chk(len(types) == len(set(types)), "同英雄无重复部位")

    print("⑤ 卸下")
    ok, bad = put_off([e1["iItemUid"]])
    chk(ok and int(by_uid(e1["iItemUid"])["iHeroId"]) == 0, "卸下成功")

    print("⑥ 锁定")
    lock(e1["iItemUid"], True)
    chk(int(by_uid(e1["iItemUid"])["bLocked"]) == 1, "锁定生效")
    lock(e1["iItemUid"], False)
    chk(int(by_uid(e1["iItemUid"])["bLocked"]) == 0, "解锁生效")

    print("⑦ 强化 → 属性跟着变（含里程碑解锁）")
    before = [dict(a) for a in by_uid(e1["iItemUid"])["vMasterAttrList"]]
    e_now = by_uid(e1["iItemUid"])
    star_now = int(e_now.get("iStarLvl") or 1)
    lv0 = int(e_now.get("iLevel") or 0)
    # 喂够「升 4 级」的经验 —— 4 级是里程碑，会解锁第 2 条副属性。
    # 注意：1★ 那一列经验全是 0（低星装备零成本强化，原版就这样），
    # 所以这里断言的是「等级能推进 + 属性不倒退」，不是「必须花经验」。
    need = sum(equip_sys.intensify_exp_need(L, star_now)
               for L in range(lv0, lv0 + 4))
    r = intensify(e1["iItemUid"], max(need, 1))
    after = by_uid(e1["iItemUid"])["vMasterAttrList"]
    print("   强化:", r, "（1★ 需经验合计 %d）" % need)
    chk(int(r["level"]) >= lv0, "等级不倒退")
    chk(int(r["level"]) > lv0 or need == 0, "有经验需求时确实升级")
    chk(after[0]["iValue"] >= before[0]["iValue"], "主属性随等级不减")
    e_after = by_uid(e1["iItemUid"])
    # [阶段505] 里程碑是 `level >= 4k`（k 从 1 起）⇒ 0 级一条都不生效。
    #   这里按「当前等级算出应有的生效条数」断言，而不是写死 >= 1。
    _exp_n = equip_sys.vice_unlocked_count(e_after)
    chk(_exp_n == min(len(e_after.get("vViceAttrList") or []),
                      int(e_after.get("iLevel") or 0) // 4),
        "生效条数 = floor(lv/4)（lv=%d → %d 条）"
        % (int(e_after.get("iLevel") or 0), _exp_n))

    print("⑧ 升星 → 星级与属性都变")
    old_star = by_uid(e1["iItemUid"])["iStarLvl"]
    r = advance(e1["iItemUid"])
    print("   ", r)
    chk(r["ok"] and by_uid(e1["iItemUid"])["iStarLvl"] == old_star + 1, "星级 +1")

    print("⑨ 重铸")
    import random as _r
    rr = _r.Random(7)
    e = recast_all(e1["iItemUid"], rng=rr)
    chk(e is not None and len(e["vViceAttrList"]) >= 2, "整体重铸后有副属性")
    aid = e["vViceAttrList"][0]["iAttrId"]
    e2_, nv = recast_one(e1["iItemUid"], aid, rng=rr)
    chk(e2_ is not None and nv >= 1, "单条重铸返回新值")

    print("⑩ 删除")
    n = len(gamedata.equips())
    gone = remove([e1["iItemUid"]])
    chk(gone == [e1["iItemUid"]], "删除成功")
    chk(len(gamedata.equips()) == n - 1, "总数 -1")
    chk(by_uid(e1["iItemUid"]) is None, "删后取不到")

    print("⑪ 统计汇总")
    s = stats_summary(hid)
    print("   ", s["count"], "件", len(s["attrs"]), "种属性", "套装", [(x[0], x[1]) for x in s["suits"]])
    chk("attrs" in s and "suits" in s, "汇总结构完整")

    print("⑫ 不变量修复（人为造坏档）")
    bad1 = create(100101)
    d = gamedata.doc()
    d["equips"].append(dict(d["equips"][0]))     # 重复 uid
    hid2 = gamedata.heroes()[1]["iHeroId"]
    d["equips"].append({"iItemUid": 999999, "iItemId": 100101, "iHeroId": 888888,
                        "iLevel": 1, "iStarLvl": 1})   # 孤儿 hero
    st = repair()
    print("   repair:", st)
    uids = [int(x["iItemUid"]) for x in d["equips"]]
    chk(len(uids) == len(set(uids)), "无重复 uid")
    chk(all(int(x.get("iHeroId") or 0) in ([0] + [h["iHeroId"] for h in gamedata.heroes()])
            for x in d["equips"]), "无孤儿 hero 引用")

    print("\n%s（%d 处失败）" % ("ALL PASS" if not fails else "FAILED", len(fails)))
    return fails


def _find_same_type(item_id):
    """找一个与 item_id 同部位、不同 id 的装备（自检用）。"""
    et = equip_sys.equip_type_of(item_id)
    c = equip_sys._cfg()
    if c is None:
        return None
    try:
        for iid in c.equips_by_type(et):
            if int(iid) != int(item_id):
                return int(iid)
    except Exception:                                   # noqa: BLE001
        pass
    return None


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(1 if (_selftest() or _selftest_custom()) else 0)
