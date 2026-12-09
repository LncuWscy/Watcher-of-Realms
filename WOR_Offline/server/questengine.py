# -*- coding: utf-8 -*-
"""任务系统引擎（阶段479）—— 条件求值 / 事件累积 / 周期轮转 / 领奖。

=================================================================
【它解决的核心问题】
=================================================================
旧实现（handlers._build_main_quests）只有 12 条硬编码任务，判据是
「这一关的星级 > 0」。配置里其实有 **3325 条任务 / 630 条条件定义 / 4 个页签**，
问题不在「没有任务」，而在「没有东西去推进它们」。

本模块把推进拆成两件互相独立的事：

  ① **状态条件**（questcfg 里 kind='s'）
     直接读玩家当前状态就能判：等级、拥有多少英雄、某关是否已通、总共多少星。
     —— 不需要事件，每次问就重算。好处：玩家用 GM 改了进度，任务状态**立刻**跟上，
        不会出现「存档里说没做完、但明明做完了」。

  ② **计数条件**（kind='c'）
     需要在**统计周期内**累积事件：消耗体力、强化装备、通关次数…
     —— 事件由服务器各处调用 `track()` 打进桶里。

【桶（bucket）的设计 —— 这是本模块唯一值得解释的取舍】
  同一个事件（比如「通关一次」）要同时喂给：
      · 每日任务（今天通关 3 次）
      · 每周任务（本周通关 20 次）
      · 永久统计（累计通关 500 次）
  所以 `track()` 一次写四个桶：`p`（永久）、`d:YYYY-MM-DD`、`w:YYYY-Www`、`m:YYYY-MM`。
  条件按自己所属页签的 refresh 取对应桶。这样「每日/每周/每月」三种周期
  用同一份事件流，不需要每个事件知道自己在给谁计数。

  桶内键 = `<事件名>|<过滤值>`，同时维护 `<事件名>|*` 的全量。
  「第 3 章类型的所有关卡通关 5 次」这种（12000/[300]/1）就只需读
  `stage_clear_chaptertype|300`，不用遍历事件。

【周期的重置时刻】
  默认 5:00（手游通用），`WOR_QUEST_RESET_HOUR` 可改。
  周以 **周一** 为界（`datetime.isoweekday()`）。

【未映射条件怎么处理（诚实标注 + 可切换）】
  630 条条件里本模块映射了 125 条。剩下的属于私服没有的玩法（公会战/爬塔/竞技场排名/
  神器/宝石/钓鱼…）。默认一律严格：没有真实事件或状态来源，就保持 0、不能领取。
  过去周期页签默认宽松，会把未接线任务直接显示成完成，这是玩家未做任务却可领奖的根因。
  `WOR_QUEST_LENIENT=1` 只保留给显式调试；`WOR_QUEST_STRICT=1` 可强制严格。

存储：gamedata.doc()["quests2"]（不动旧 `quests` 键，可随时回退）。
自检：python questengine.py
"""
import os
import sys
import time
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import gamedata
import questcfg

KEY = "quests2"
MISS = object()
STRICT_CLAIM_REPAIR_KEY = "strict_claim_repair_v2"
EVENT_REPAIR_KEY = "quest_event_repair_v1"
HERO_GROUP_REWARD_REPAIR_KEY = "hero_group_reward_repair_v1"

# 统计周期：0=永久 1=日 2=周 3=月
PERM, DAILY, WEEKLY, MONTHLY = 0, 1, 2, 3
_PERIOD_TAG = {PERM: "p", DAILY: "d", WEEKLY: "w", MONTHLY: "m"}

DEFAULT_RESET_HOUR = 5

# 事件 -> 事件对象里可能带的过滤字段（track(**kw) 用）
FILTER_FIELDS = {
    "arena_result": ("result",),
    'achievement_counter': (), 'frame_change': (), 'energy_empty': (),
    'balance_low': ('item_id',),
    'road_counter': (),
    "stage_clear": ("stage_id", "chapter_id", "chapter_type", "dungeon_id",
                    "star"),
    "stage_clear_id": ("stage_id", "star"),
    "stage_clear_chaptertype": ("chapter_type", "stage_id"),
    "stage_clear_dungeon": ("dungeon_id", "stage_id"),
    "stage_star": ("stage_id", "star", "chapter_type"),
    "stage_star_all": ("stage_id", "star", "chapter_type"),
    "stage_star_chaptertype": ("chapter_type", "star"),
    "kill": ("stage_id",),
    "energy_spend": ("stage_id",),
    "coin_spend": (), "coin_gain": (), "diamond_spend": (), "exp_gain": (),
    "hero_levelup": ("hero_id", "base_id"),
    "hero_star": ("hero_id", "base_id", "star"),
    "hero_advance": ("hero_id", "base_id", "profession"),
    "hero_get_id": ("base_id", "hero_id"),
    "hero_get_quality": ("base_id", "quality"),
    "hero_sell": ("base_id", "quality"),
    "skill_up": ("hero_id", "base_id"),
    "equip_intensify": ("item_id", "level"),
    "equip_intensify_to": ("item_id", "level"),
    "equip_intensify_lvl": ("item_id", "level"),
    "equip_get_dungeon": ("item_id", "dungeon_id", "star"),
    "equip_sell": ("item_id",),
    "equip_auto_equip": (),
    "lottery": ("pool_id", "base_id"),
    "shop_buy": ("shelf_id", "item_id", "count"),
    "use_item": ("item_id",),
    "use_exp_book": ("item_id",),
    "item_get": ("item_id",),
    "item_get_chapter": ("chapter_id", "item_id"),
    "quest_claim": ("quest_id", "quest_type"),
    "signin_days": (),
    "manual": (),
}


def reset_hour():
    try:
        return int(os.environ.get("WOR_QUEST_RESET_HOUR", DEFAULT_RESET_HOUR))
    except ValueError:
        return DEFAULT_RESET_HOUR


def strict_mode(quest_type):
    """该 QuestType 下，未映射条件是否算「必须真做完」。"""
    if os.environ.get("WOR_QUEST_LENIENT") == "1":
        return False
    if os.environ.get("WOR_QUEST_STRICT") == "1":
        return True
    return True


# ---------------------------------------------------------------- 时间 / 周期键
def _shifted(now=None):
    """把自然时间按重置小时回退，得到「业务日」。"""
    t = datetime.fromtimestamp(now if now is not None else time.time())
    return t - timedelta(hours=reset_hour())


def period_key(tag, now=None):
    t = _shifted(now)
    if tag == "p":
        return "p"
    if tag == "d":
        return "d:%s" % t.strftime("%Y-%m-%d")
    if tag == "w":
        iso = t.isocalendar()
        return "w:%04d-W%02d" % (iso[0], iso[1])
    if tag == "m":
        return "m:%s" % t.strftime("%Y-%m")
    return tag


def business_day(now=None):
    return _shifted(now).strftime("%Y-%m-%d")


# ---------------------------------------------------------------- 存储
def _store():
    d = gamedata.doc()
    st = d.setdefault(KEY, {})
    if not isinstance(st, dict):
        st = {}
        d[KEY] = st
    for k in ("st", "man", "days"):
        if not isinstance(st.get(k), dict if k != "days" else list):
            st[k] = {} if k != "days" else []
    for k in ("c", "last"):
        if not isinstance(st.get(k), dict):
            st[k] = {}
    return st


def _buckets(st):
    """全部计数桶（含 p）。"""
    out = {}
    for k, v in st["c"].items():
        if isinstance(v, dict):
            out[k] = v
    return out


def _bucket(st, tag):
    k = period_key(tag)
    return st["c"].setdefault(k, {})


def _prune(st, keep=3):
    """同 tag 只留最近 keep 个桶，防存档无限膨胀。"""
    groups = {}
    for k in list(st["c"].keys()):
        if k == "p" or ":" not in k:
            continue
        tag = k.split(":", 1)[0]
        groups.setdefault(tag, []).append(k)
    for tag, ks in groups.items():
        ks.sort()
        for old in ks[:-keep]:
            st["c"].pop(old, None)


_TICK = {"at": 0.0, "p": None}


def tick(now=None):
    """周期轮转：登录/每次查询前调一次（幂等）。

    【为什么要一个 1 秒的快速通道】10502 一次要问 1022 条任务，而 `status()` 里
    每条条件都会调 `counter()` → `tick()`。不拦的话一天要跑上千次「轮转 + 剪枝」，
    实测这就是面板打开慢的主因之一。周期键没变、且 1 秒内已轮转过就直通返回。
    """
    st = _store()
    if now is None:
        t = time.time()
        pk = (period_key("d"), period_key("w"), period_key("m"))
        if pk == _TICK["p"] and t - _TICK["at"] < 1.0:
            return st
        _TICK["at"], _TICK["p"] = t, pk
    last = st["last"]
    for tag in ("d", "w", "m"):
        k = period_key(tag, now)
        if last.get(tag) != k:
            last[tag] = k
    # 把四个桶先建出来：GM/诊断要能直接看到「本周期已统计了什么」，
    # 而不是「没打点过就一片空白」。
    for tag in ("p", "d", "w", "m"):
        st["c"].setdefault(period_key(tag, now), {})
    # 登录天数（累计，永久）
    bd = business_day(now)
    days = st["days"]
    if bd not in days:
        days.append(bd)
        if len(days) > 800:
            del days[:-800]
    _prune(st)
    return st


# ---------------------------------------------------------------- 事件累积
def track(key, amount=1, **kw):
    """把一次事件打进所有桶。返回是否真的记了。

    kw 里的过滤字段见 FILTER_FIELDS；同时写 `<key>|*`（全量）与
    每个有值的过滤维度的 `<key>|<维度>=<值>`。
    """
    if key not in FILTER_FIELDS:
        return False
    try:
        amount = int(amount)
    except (TypeError, ValueError):
        amount = 1
    if amount <= 0:
        return False
    import skin_sale
    skin_sale.on_track(key, amount, **kw)
    st = tick()
    dims = [(f, kw[f]) for f in FILTER_FIELDS[key]
            if f in kw and kw[f] is not None]
    for tag in ("p", "d", "w", "m"):
        b = _bucket(st, tag)
        b["%s|*" % key] = int(b.get("%s|*" % key, 0)) + amount
        for f, v in dims:
            kk = "%s|%s=%s" % (key, f, v)
            b[kk] = int(b.get(kk, 0)) + amount
    # 记脏：这个事件键本身，外加它**顺带改变的状态类条件**
    mark_dirty(key)
    if key == "stage_clear":
        # 通关会让 `103「曾经通关过X关卡」`(state/stage_pass) 与总星数变
        mark_dirty("stage_pass", "total_stars")
    elif key in ("hero_get_id", "hero_get_quality"):
        mark_dirty("hero_distinct", "hero_at_level_id",
                   "hero_at_level_quality", "hero_at_level_prof")
    elif key == "hero_levelup":
        mark_dirty("hero_at_level_quality", "hero_at_level_prof",
                   "hero_at_level_id", "level")
    elif key == "item_get":
        mark_dirty("artifact_count")
    elif key == "equip_get_dungeon":
        mark_dirty("artifact_count")
    elif key == 'arena_result':
        mark_dirty('rank_tier')
    if key in ('item_get_chapter', 'shop_buy'):
        import quest_progress
        quest_progress.record(key, amount, **kw)
    return True


def counter(key, filt, tag, now=None):
    st = tick(now)
    b = st["c"].get(period_key(tag, now))
    if not b:
        return 0
    if filt is None or filt == []:
        return int(b.get("%s|*" % key, 0))
    vals = filt if isinstance(filt, list) else [filt]
    total = 0
    hit = False
    for f in FILTER_FIELDS.get(key, ()):
        for v in vals:
            kk = "%s|%s=%s" % (key, f, v)
            if kk in b:
                total += int(b[kk])
                hit = True
        if hit:
            break
    return total


def manual(key, times=1):
    """手感类条件（关注账号/绑定/改名…）：由 handler 或 GM 显式打点。"""
    st = tick()
    days = st["man"]
    days[key] = int(days.get(key, 0)) + int(times)
    return days[key]


# ---------------------------------------------------------------- 状态变化检测
# 【为什么需要这一层 —— 这是实机验收抓出来的最后一个真缺口】
#   现象：打通 3 关之后，服务端永久桶里 `stage_clear|* = 3`（打点确实发生了），
#         但客户端读出来的任务状态**一条都没变**（直方图前后完全相同）。
#   根因：原来只有**领奖路径**（10503/10513/10525）会往 ctx 里塞任务推送；
#         「打点把某条任务推到达标」这件事**没有任何人推**。
#         客户端只在收到 20009/20140 时才更新那一条，于是面板一直停在旧状态。
#   做法：打点/领奖时把「可能受影响的 key」记成脏；一次业务回合结束时，
#         用**反向索引**（key -> 用它的任务）只重算这些候选任务，
#         与上一次已知状态比对，**只推真正变了的那些**。
#         候选集通常几十条，比全量 1022 条便宜一个量级。
_DIRTY = set()
_BY_KEY = {}
_LAST = {}


def mark_dirty(*keys):
    for k in keys:
        if k:
            _DIRTY.add(str(k))


def dirty_keys():
    return set(_DIRTY)


def _by_key():
    if not _BY_KEY:
        for qid in questcfg.QUESTS():
            for c in questcfg.conds(qid):
                _BY_KEY.setdefault(c["key"], []).append(int(qid))
    return _BY_KEY


def _row_signature(row):
    """客户端可见的任务状态签名。

    只比较 ``state`` 会漏掉仍处于 Doing、但 ``vecCurrStep`` 已变化的任务。
    把进度一并纳入基线后，计数型任务每次推进都能及时下发。
    """
    return (int(row.get("state") or 0),
            int(row.get("cur") or 0),
            int(row.get("target") or 0),
            tuple(int(x) for x in (row.get("steps") or ())))


def note_states(rows):
    """把一批客户端可见任务行记成「已知基线」（10502/显式推送后调）。"""
    for r in rows:
        _LAST[int(r["qid"])] = _row_signature(r)


def changed_rows(now=None, limit=400):
    """重算脏 key 的候选任务，返回状态或可见进度变化的行，并清脏。"""
    if not _DIRTY:
        return []
    idx = _by_key()
    cands = set()
    if 'skin_discount' in _DIRTY:
        import skin_sale
        cands.update(skin_sale.QUESTS)
    for k in _DIRTY:
        cands.update(idx.get(k, ()))
    pending_keys = set(_DIRTY)
    _DIRTY.clear()
    out = []
    for qid in sorted(cands):
        if len(out) >= int(limit):
            _DIRTY.update(pending_keys)
            break
        st = status(qid, now)
        prev = _LAST.get(qid)
        sig = _row_signature(st)
        if prev == sig:
            continue
        _LAST[qid] = sig
        if prev is not None:          # 第一次见（没基线）不推 —— 避免开局推几百条
            out.append(st)
    return out


# ---------------------------------------------------------------- 升华档位（10525）
# 档位真值在 questcfg.period_tiers（CData_DayWeekMonthCount）。引擎这边只负责
# **记住已经领取的升档奖励**；顶部任务奖励仍由当前等级对应的真实 Quest 行发放。
def _promote_key(qtype, now=None):
    """当前页签当前周期的进阶奖励领取键。永久页签仍使用永久桶。"""
    refresh = questcfg.refresh_of_type(int(qtype))
    tag = _PERIOD_TAG.get(refresh, "p")
    return "promote:%d:%s" % (int(qtype), period_key(tag, now))


def promote_drawn(qtype, now=None):
    st = tick(now)
    return int(st["man"].get(_promote_key(qtype, now), 0))


def set_promote_drawn(qtype, level, now=None):
    st = tick(now)
    st["man"][_promote_key(qtype, now)] = int(level)
    return int(level)


def grant(rewards):
    """发一组 (itemId, num, param) 奖励（与任务领奖同一条发放路径）。"""
    for iid, num, param in (rewards or []):
        _grant(iid, num, param)
    return list(rewards or [])


# ---------------------------------------------------------------- 玩家状态
def player_level():
    """玩家等级：优先角色档案（`_gm/gm_profile.py`），其次环境变量。

    【阶段479 修正】首版写的是 `gm_profile.load()` —— 那个模块里没有 `load`，
    只有 `profile()`。异常被吞掉后**永远**退化成环境变量（默认 1 级），
    于是「玩家等级达到X级」这类任务在面板上永远不达标，而且不报错。
    现在两个函数名都试（历史上都用过），并保留 `WOR_ROLE_LEVEL` 兜底。
    """
    lv = int(profile_cached().get("level") or 0)
    if lv > 0:
        return lv
    try:
        return int(os.environ.get("WOR_ROLE_LEVEL", "1"))
    except ValueError:
        return 1


def total_stars():
    """主线全部关卡的星级之和（按 stage_alias 进度组去重，避免剧情关重复计）。"""
    return _agg()["stars"]


def _total_stars_uncached():
    try:
        import handlers
        ids = handlers.stage_ids()
    except Exception:  # noqa: BLE001
        ids = []
    s = 0
    for sid in ids:
        s += int(gamedata.stage_score(sid))
    return s


def own_base_ids_cached():
    return _agg()["bases"]


def _hero_quality(base_id):
    try:
        import battle_attr
        return int(battle_attr.hero_quality(base_id))
    except Exception:  # noqa: BLE001
        return 0


def _hero_profession(base_id):
    try:
        import cfgdata
        u = (cfgdata._doc.get("unit") or {}).get(str(int(base_id)))
        if u:
            return int(u.get("profession") or 0)
    except Exception:  # noqa: BLE001
        pass
    return 0


def _load_hero_field(base_id, name):
    """英雄名里的 profession 兜底：从 cfg469 的 Unit 表拿 m_Profession。"""
    try:
        import cfg469
        v = cfg469.unit(int(base_id))
        if v:
            return int(v.get(name) or 0)
    except Exception:  # noqa: BLE001
        pass
    return 0


def hero_profession(base_id):
    p = _hero_profession(base_id)
    if p:
        return p
    return _load_hero_field(base_id, "m_Profession")


def state_value(key, target, filt, qtype=None, now=None, params=None, qid=None):
    """状态条件求值，返回当前值（与 target 同量纲）。

    params 是条件参数原样（`cond["params"]`）—— 有 4 个状态条件的**目标值和门槛
    都不止一个参数**，只有拿到整条 params 才能算对（下面逐条注释）。
    """
    st = tick(now)
    P = params or []
    if key == "level":
        return player_level()
    if key == "hero_distinct":
        return len(own_base_ids_cached())
    if key == "stage_pass":
        sid = filt if isinstance(filt, int) else target
        import union_battle
        if sid in union_battle.stages():
            union_battle.repair_legacy_settlement()
            return int(int(union_battle.S.personal().get('dragonChallenges', {}).get(str(sid), 0)) > 0)
        return 1 if int(gamedata.stage_score(sid)) > 0 else 0
    if key == "total_stars":
        return total_stars()
    if key == "login_days":
        return len(st["days"])
    if key in ("platform_win",):
        return 1
    if key == "rank_tier":
        import basic_pvp
        arena = gamedata.doc().get('basicPvp') or {}
        return basic_pvp.rank_id_for_score(arena['score']) if 'score' in arena else 0
    if key == "destiny_progress":
        q = questcfg.quest(qid) if qid else None
        group = int((q or {}).get("m_QuestGroup") or 0)
        if int(qtype or 0) == 6 and group:
            milestone = questcfg.destiny_milestone(group)
            return sum(1 for x in questcfg.quests_in_group(6, group)
                       if x != milestone and is_claimed(x))
        return int(st["man"].get("destiny_progress", 0))
    if key.startswith("quest_done:"):
        t = int(key.split(":", 1)[1])
        return _claimed_count(t)
    if key == "hero_at_level_quality":
        # 参数 = [X个, [Y1,Y2,Y3]品质（0全选）, Z级]   ← 目标值是 params[0]，不是 params[2]
        return _heroes_at_level(_p(P, 2, 0), qualities=_p(P, 1))
    if key == "hero_at_level_prof":
        # 参数 = [X名, [Y职业], Z级]
        return _heroes_at_level(_p(P, 2, 0), professions=_p(P, 1))
    if key == "hero_at_level_id":
        bid = filt if isinstance(filt, int) else _p(P, 0, 0)
        # This condition's progress unit is hero level, not a boolean owned
        # count.  Returning 1 for a qualifying hero produced the contradictory
        # wire state "1/1 + Go" while eval_conds still compared 1 >= 15.
        return _hero_level(bid)
    if key == "artifact_count":
        # 参数 = [X件, [Y品质], Z级及以上, [A职业]]；描述明确「只能统计到强化过的神器」
        return _artifacts_matching(_p(P, 1), _p(P, 2, 0), _p(P, 3))
    return 0


def _p(params, i, default=None):
    if params and i < len(params):
        return params[i]
    return default


def _hero_level(base_id):
    """Highest level among owned instances of one hero base id."""
    return max((int(h.get("iLevel") or 0) for h in gamedata.heroes()
                if int(h["iBaseId"]) == int(base_id)), default=0)


def _hero_at_least(base_id, level):
    return _hero_level(base_id) >= int(level)


def _artifacts_matching(qualities, need_level, professions):
    """神器数量：品质命中 + iLevel/iStageLvl >= need_level + 职业命中。

    【诚实标注】「强化过的神器」这个附加语义（描述里写的）服务端**没有**记录
    （gamedata 只存 iLevel/iStageLvl，没有「是否强化过」的位）。这里用
    `iLevel > 1 或 iStageLvl > 1` 当代理判据 —— 会在文档里标出来。
    """
    ql = [int(x) for x in qualities if int(x)] if isinstance(qualities, list) else None
    pl = [int(x) for x in professions if int(x)] if isinstance(professions, list) else None
    n = 0
    for a in gamedata.artifacts():
        lv = max(int(a.get("iLevel") or 1), int(a.get("iStageLvl") or 1))
        if need_level and lv < int(need_level):
            continue
        if ql:
            try:
                import cfg469
                it = cfg469.item(int(a.get("iItemId") or 0)) or {}
                if int(it.get("quality") or 0) not in ql:
                    continue
            except Exception:  # noqa: BLE001
                continue
        if pl:
            import artifact_cfg
            row = artifact_cfg.artifact(a.get('iItemId')) or {}
            if int(row.get('m_profession') or 0) not in pl:
                continue
        n += 1
    return n


def _heroes_at_level(need_lv, qualities=None, professions=None):
    """拥有几个「等级 >= need_lv 且（品质/职业命中）」的英雄（按 base 去重）。"""
    ql = None
    if isinstance(qualities, list) and qualities and any(qualities):
        ql = [int(x) for x in qualities if int(x)]
    pl = None
    if isinstance(professions, list) and professions and any(professions):
        pl = [int(x) for x in professions if int(x)]
    bare = gamedata.own_base_ids()
    # 取每个 base 的最高等级实例
    best = {}
    for h in gamedata.heroes():
        bid = int(h["iBaseId"])
        lv = int(h.get("iLevel") or 0)
        if lv > best.get(bid, 0):
            best[bid] = lv
    n = 0
    for bid in bare:
        if best.get(bid, 0) < need_lv:
            continue
        if ql is not None and _hero_quality(bid) not in ql:
            continue
        if pl is not None and hero_profession(bid) not in pl:
            continue
        n += 1
    return n


def _claimed_count(qtype):
    """本周期内已领取的某页签任务数（用来判「完成N个每日任务」）。"""
    st = tick()
    tag = _PERIOD_TAG.get(questcfg.refresh_of_type(qtype), "p")
    period = period_key(tag)
    n = 0
    period_ids = questcfg.period_quest_ids(qtype)
    for qid in questcfg.all_of_type(qtype):
        if int(qid) in period_ids or questcfg.retired(qid):
            continue
        rec = st["st"].get(str(qid))
        if rec and rec.get("cl") and rec.get("period") == period:
            n += 1
    return n


def _reset_current_quest_claim_counters(st, now=None):
    """Clear derived quest-claim counters for the active day/week/month."""
    for tag in ("d", "w", "m"):
        bucket = st["c"].setdefault(period_key(tag, now), {})
        for key in list(bucket):
            if key.startswith("quest_claim|"):
                bucket.pop(key, None)


def _replay_quest_claim_counters(st, qid, qtype, ts, now=None):
    """Replay one valid claim into active derived counters, excluding permanent history."""
    try:
        claimed_at = float(ts)
    except (TypeError, ValueError):
        claimed_at = now if now is not None else time.time()
    for tag in ("d", "w", "m"):
        active = period_key(tag, now)
        if period_key(tag, claimed_at) != active:
            continue
        bucket = st["c"].setdefault(active, {})
        for key in ("quest_claim|*", "quest_claim|quest_id=%d" % int(qid),
                    "quest_claim|quest_type=%d" % int(qtype)):
            bucket[key] = int(bucket.get(key, 0)) + 1


def repair_strict_claims(now=None, force=False):
    """Repair current period claims produced by the former lenient evaluator.

    Claims are replayed chronologically against the strict evaluator.  This
    preserves claims whose conditions are really satisfied, removes false
    claims, then rebuilds the derived ``quest_claim`` counters.  Progress
    reward quests remain normal quests: they are shown and claimable, but are
    excluded from the count used by their own "complete N quests" condition.
    Previously granted inventory is intentionally not clawed back because it
    may already have been consumed.
    """
    st = tick(now)
    if st["man"].get(STRICT_CLAIM_REPAIR_KEY) and not force:
        return {"applied": False, "removed": 0, "kept": 0}

    period_types = (1, 5, 7)

    candidates = []
    for key, rec in list(st["st"].items()):
        if not isinstance(rec, dict) or not rec.get("cl"):
            continue
        try:
            qid = int(key)
        except (TypeError, ValueError):
            continue
        q = questcfg.quest(qid)
        if not q:
            continue
        qtype = int(q["m_QuestType"])
        if qtype not in period_types:
            continue
        tag = _tag_of(qid, qtype)
        if rec.get("period") != period_key(tag, now):
            continue
        st["st"].pop(key, None)
        candidates.append((int(rec.get("ts") or 0), qid, qtype, rec))

    _reset_current_quest_claim_counters(st, now)
    kept = 0
    removed = 0
    for _ts, qid, qtype, rec in sorted(candidates):
        if locked(qid, now) or not is_done(qid, now):
            removed += 1
            continue
        st["st"][str(qid)] = rec
        _replay_quest_claim_counters(st, qid, qtype, rec.get("ts"), now)
        kept += 1

    for qtype in period_types:
        completed = _claimed_count(qtype)
        reached = 0
        for tier in questcfg.period_tiers(qtype):
            if tier["need"] and completed >= tier["need"]:
                reached = max(reached, int(tier["level"]))
        key = _promote_key(qtype, now)
        drawn = int(st["man"].get(key, 0))
        if drawn > reached:
            if reached:
                st["man"][key] = reached
            else:
                st["man"].pop(key, None)

    st["man"][STRICT_CLAIM_REPAIR_KEY] = {
        "at": int(time.time()), "removed": removed, "kept": kept,
    }
    mark_dirty("quest_claim", "quest_done:1", "quest_done:5", "quest_done:7")
    gamedata.flush()
    return {"applied": True, "removed": removed, "kept": kept}


def repair_false_task_events(now=None, force=False):
    """Remove counters written by the former login/sign-in proxy and bad seed.

    This is deliberately narrow: only ``signin_days`` and ``hero_levelup``
    counters are removed.  Unrelated progress and claims are preserved.  A
    claim is removed only when its configured conditions depend on one of
    those two polluted event sources.  Granted inventory is not clawed back.
    """
    st = tick(now)
    if st["man"].get(EVENT_REPAIR_KEY) and not force:
        return {"applied": False, "counters": 0, "claims": 0}

    bad_prefixes = ("signin_days|", "hero_levelup|")
    counters = 0
    for bucket in _buckets(st).values():
        for key in list(bucket):
            if key.startswith(bad_prefixes):
                bucket.pop(key, None)
                counters += 1

    verified = st['man'].get('signin_claim_days') or {}
    verified = {day: row for day, row in verified.items() if isinstance(row, dict)
                and int(row.get('activity') or 0) > 0
                and (int(row.get('ts') or 0) > 0 or row.get('source') == 'activity_calendar_receipt')}
    if verified:
        st['man']['signin_claim_days'] = verified
        _restore_signin_counts(st)

    claims = 0
    for key, rec in list(st["st"].items()):
        if not isinstance(rec, dict) or not rec.get("cl"):
            continue
        try:
            qid = int(key)
        except (TypeError, ValueError):
            continue
        cond_keys = {str(c.get("key") or "") for c in questcfg.conds(qid)}
        if cond_keys & {"signin_days", "hero_levelup"}:
            if verified and 'hero_levelup' not in cond_keys and is_done(qid, now):
                continue
            st["st"].pop(key, None)
            claims += 1

    # Claim-derived counters must describe the records that survived above.
    _reset_current_quest_claim_counters(st, now)
    for key, rec in st["st"].items():
        if not isinstance(rec, dict) or not rec.get("cl"):
            continue
        try:
            qid = int(key)
        except (TypeError, ValueError):
            continue
        q = questcfg.quest(qid)
        if q:
            _replay_quest_claim_counters(
                st, qid, int(q["m_QuestType"]), rec.get("ts"), now)

    if not verified:
        st["man"].pop("signin_claim_days", None)
    st["man"][EVENT_REPAIR_KEY] = {
        "at": int(time.time()), "counters": counters, "claims": claims,
    }
    mark_dirty("signin_days", "hero_levelup", "quest_claim")
    gamedata.flush()
    return {"applied": True, "counters": counters, "claims": claims}


def record_signin(activity_id=0, day=None, source='daily_sign'):
    """Count a verified signed calendar day once across sign-in protocols."""
    st = tick()
    claims = st["man"].get("signin_claim_days")
    if not isinstance(claims, dict):
        claims = {}
        st["man"]["signin_claim_days"] = claims
    day = business_day() if day is None else str(day)
    anchor = datetime.strptime(day, '%Y-%m-%d').replace(hour=12).timestamp()
    old = claims.get(day)
    if isinstance(old, dict):
        return False, len(claims), int(old.get("ts") or 0)

    ts = int(time.time())
    claims[day] = {"activity": int(activity_id or 0), "ts": ts, 'source': source}
    if len(claims) > 800:
        for old_day in sorted(claims)[:-800]:
            claims.pop(old_day, None)
    for tag in ('p', 'd', 'w', 'm'):
        bucket = st['c'].setdefault(period_key(tag, anchor), {})
        bucket['signin_days|*'] = int(bucket.get('signin_days|*') or 0) + 1
    mark_dirty('signin_days')
    gamedata.flush()
    return True, len(claims), ts


def _restore_signin_counts(st):
    floors = {}
    for day in st['man'].get('signin_claim_days') or {}:
        try:
            anchor = datetime.strptime(day, '%Y-%m-%d').replace(hour=12).timestamp()
        except (TypeError, ValueError):
            continue
        for tag in ('p', 'd', 'w', 'm'):
            key = period_key(tag, anchor)
            floors[key] = floors.get(key, 0) + 1
    changed = False
    for key, count in floors.items():
        bucket = st['c'].setdefault(key, {})
        if int(bucket.get('signin_days|*') or 0) < count:
            bucket['signin_days|*'] = count
            changed = True
    return changed


def recover_signin_history():
    """Recover signed calendar days from actual activity claim receipts only."""
    st = tick()
    if st['man'].get('signin_source_repair_v1'):
        if _restore_signin_counts(st):
            _prune(st)
            mark_dirty('signin_days')
            gamedata.flush()
        return 0
    claims = st['man'].get('signin_claim_days')
    if not isinstance(claims, dict):
        claims = {}
        st['man']['signin_claim_days'] = claims
    data = gamedata.doc()
    official = data.get('official_newbie_activities') or {}
    legacy = data.get('newbie_activities') or {}
    sources = []
    for index in official.get('sign_claimed') or []:
        index = int(index)
        logins = official.get('sign_logins') or []
        if 1 <= index <= min(7, len(logins)) and int(logins[index - 1]) > 0:
            sources.append((2512221006, int(logins[index - 1]), index))
    for index in legacy.get('sign_claimed') or []:
        index = int(index)
        if 1 <= index <= 7 and int(legacy.get('start') or 0) > 0:
            sources.append((2026110701, int(legacy['start']) + (index - 1) * 86400, index))
    recovered = 0
    for activity, calendar_start, index in sources:
        day = datetime.fromtimestamp(calendar_start + 12 * 3600).strftime('%Y-%m-%d')
        if day not in claims:
            # The receipt identifies a signed calendar day, not its claim time.
            claims[day] = {'activity': activity, 'ts': 0, 'source': 'activity_calendar_receipt',
                           'index': index, 'calendar_start': calendar_start}
            recovered += 1
    _restore_signin_counts(st)
    st['man']['signin_source_repair_v1'] = {'at': int(time.time()), 'recovered': recovered}
    _prune(st)
    mark_dirty('signin_days')
    gamedata.flush()
    return recovered


# ---------------------------------------------------------------- 条件求值
def _tag_of(qid, qtype):
    return _PERIOD_TAG.get(questcfg.refresh_of_type(qtype), "p")


def eval_conds(qid, now=None):
    """返回该任务每条条件的当前进度：{cid, cur, target, ok, kind, desc}"""
    if int((questcfg.quest(qid) or {}).get('m_QuestType') or 0) == 71:
        import camp_building
        return camp_building.quest_conditions(qid)
    import battle_pass
    if battle_pass.owns_quest(qid):
        return battle_pass.quest_conditions(qid, now)
    import newbie_official
    official = newbie_official.quest_conditions(qid, now)
    if official is not None:
        return official
    import skin_sale
    if int(qid) in skin_sale.QUESTS:
        return skin_sale.quest_conditions(int(qid))
    q = questcfg.quest(qid)
    if not q:
        return []
    qtype = int(q["m_QuestType"])
    tag = _tag_of(qid, qtype)
    lenient = not strict_mode(qtype)
    wired = wired_keys()
    out = []
    for c in questcfg.conds(qid):
        cur, target, ok = 0, max(1, int(c["target"])), False
        if int(qid) == 300451 and int(c["cid"]) == 26300:
            # Offline binding reward is deliberately claimable without an SDK
            # account. Keep the normal permanent claim receipt and grant path.
            out.append({"cid": c["cid"], "cur": target, "target": target,
                        "ok": True, "kind": c["kind"], "desc": c["desc"],
                        "key": c["key"]})
            continue
        if c["kind"] == "u":
            # 私服没有这个玩法：宽松模式下直接算过
            if lenient:
                cur, ok = 1, True
            else:
                ok = False
            out.append({"cid": c["cid"], "cur": 1 if ok else 0, "target": 1,
                        "ok": ok, "kind": "u", "desc": c["desc"],
                        "key": c["key"]})
            continue
        if c["kind"] == "c" and unwired_mode() == "auto" \
                and wired is not None and c["key"] not in wired:
            # 【配置映射了、但服务端没有对应入口】
            #   典型：装备强化 / 英雄进阶升星 / 技能升级 / 商店购买 / 出售 ——
            #   这些 key 在 questcfg 里是 'c'，可任务面板上永远做不完。
            #   判据不看「我猜它接没接」，而是**问打点层**（quest_taps.covered()）：
            #   接了就是 'c'，没接就当 'u' 处理。将来补上入口，这里**自动**恢复计数。
            if lenient:
                cur, ok = 1, True
            out.append({"cid": c["cid"], "cur": 1 if ok else 0, "target": 1,
                        "ok": ok, "kind": "u", "desc": c["desc"],
                        "key": c["key"], "unwired": True})
            continue
        if c["kind"] == "s":
            if c['key'] == 'achievement_state':
                import achievement_progress
                cur = achievement_progress.state_value(c['cid'], c['params'])
            elif c['key'] == 'road_state':
                import quest_progress
                cur = quest_progress.state_value(c['cid'], c['params'])
            else:
                cur = state_value(c["key"], c["target"], c["filter"], qtype, now,
                                  params=c["params"], qid=qid)
            ok = cur >= target
        else:
            if c['key'] == 'achievement_counter':
                import achievement_progress
                cur = achievement_progress.counter_value(c['cid'], c['params'], tag, now)
            elif c['key'] == 'road_counter':
                import quest_progress
                cur = quest_progress.counter_value(c['cid'], c['params'], tag, now)
            else:
                cur = counter(c["key"], c["filter"], tag, now)
            ok = cur >= target
        out.append({"cid": c["cid"], "cur": int(cur), "target": int(target),
                    "ok": bool(ok), "kind": c["kind"], "desc": c["desc"],
                    "key": c["key"]})
    return out


def unwired_mode():
    """配置里映射了、但打点层没接上的计数条件，该怎么算。

    `stay`（默认）—— 照常读取计数；没有真实入口时保持 0，绝不伪造完成。
    `auto`        —— 兼容旧调试行为：按未映射条件处理。只有显式设置环境变量才启用。
    """
    return os.environ.get("WOR_QUEST_UNWIRED", "stay").lower()


def wired_keys():
    """打点层（`quest_taps`）真正接上事件源的 key 集合。
    拿不到就返回 None —— 此时**不启用**「未接的计数条件视为未映射」这条判定，
    行为与以前一致（宁可显示做不完，也不要因为模块缺失把条件全判成达标）。
    这条软依赖是刻意单向的：questengine 不 import quest_taps 的顶层，
    避免循环导入，也让 questengine 能在没有打点层时独立自检。
    """
    try:
        import quest_taps
    except Exception:  # noqa: BLE001
        return None
    f = getattr(quest_taps, "covered", None)
    if not callable(f):
        return None
    try:
        s = f()
    except Exception:  # noqa: BLE001
        return None
    if isinstance(s, dict):
        return set(s.keys())
    if isinstance(s, (list, tuple, set, frozenset)):
        return set(s)
    return None


def is_done(qid, now=None):
    delay = _delay_gift_state(qid, now)
    if delay is not None:
        return bool(delay["active"] and delay["unlocked"])
    cs = eval_conds(qid, now)
    if not cs:
        return False
    return all(c["ok"] for c in cs)


def record(qid):
    return _store()["st"].get(str(int(qid)))


def is_claimed(qid):
    """已领取 —— 只对当前周期有效（周期翻篇后自动失效）。"""
    import battle_pass
    if battle_pass.owns_quest(qid):
        return battle_pass.quest_claimed(qid)
    import skin_sale
    if int(qid) in skin_sale.QUESTS:
        return int(qid) in skin_sale.campaign()['claimed']
    q = questcfg.quest(qid)
    if not q:
        return False
    tag = _tag_of(qid, int(q["m_QuestType"]))
    st = tick()
    rec = st["st"].get(str(int(qid)))
    if not rec or not rec.get("cl"):
        return False
    return rec.get("period") == period_key(tag)


# 「等级门槛」的哨兵阈值。
# 【为什么需要】3325 条任务里 `m_EnableLevel` 的取值分布是
#     1 → 3095 条、0 → 182、50 → 22、10 → 12、**200 → 7**、30 → 4、15 → 2、5 → 1
#   200 是次高值（50）的 4 倍，而它正好压在**整条 449 条的「挑战任务」链的链头**
#   （300004）上 —— 若按字面当门槛，玩家升到 200 级之前，挑战页签 449 条全是灰色，
#   看着像「内容没做」。所以把「超过阈值」当成「无要求」处理。
#   这是一条**推断**（不是配置真值），有开关、可回退：
#     WOR_QUEST_LEVEL_SENTINEL=0   -> 关掉这个推断，按字面比大小
#     WOR_QUEST_LEVEL_SENTINEL=50  -> 改阈值
LEVEL_SENTINEL_DEFAULT = 100


def level_sentinel():
    try:
        return int(os.environ.get("WOR_QUEST_LEVEL_SENTINEL",
                                  LEVEL_SENTINEL_DEFAULT))
    except ValueError:
        return LEVEL_SENTINEL_DEFAULT


def _delay_gift_state(qid, now=None):
    """Lazy import keeps the generic quest engine independent at startup."""
    try:
        import shop_sys
        return shop_sys.delay_gift_quest_state(qid, now)
    except Exception:  # noqa: BLE001
        return None


def delay_gift_quest_ids(active_only=True):
    try:
        import shop_sys
        return shop_sys.delay_gift_quest_ids(active_only=active_only)
    except Exception:  # noqa: BLE001
        return []


def locked(qid, now=None):
    """解锁闸门：等级 / 前置关 / 前置任务 / 关闭关。"""
    if int((questcfg.quest(qid) or {}).get('m_QuestType') or 0) == 71:
        import camp_building
        return int(qid) not in camp_building.quests() and int(qid) not in camp_building.state()['completed_quests']
    import battle_pass
    if battle_pass.owns_quest(qid):
        info = battle_pass._quest_info(qid, now)
        return not info or battle_pass.season(info[0], now) is None
    if questcfg.retired(qid):
        return True
    import skin_sale
    if int(qid) in skin_sale.QUESTS:
        return not skin_sale.current()
    import newbie_activity
    if newbie_activity.quest_locked(qid, now):
        return True
    delay = _delay_gift_state(qid, now)
    if delay is not None:
        return not (delay["active"] and delay["unlocked"])
    q = questcfg.quest(qid)
    if not q:
        return True
    qtype = int(q.get("m_QuestType") or 0)
    group = int(q.get("m_QuestGroup") or 0)
    order = questcfg.quest_group_order(qtype)
    if group in order:
        pos = order.index(group)
        if pos > 0:
            prev_group = order[pos - 1]
            if qtype == 6:
                milestone = questcfg.destiny_milestone(prev_group)
                if not milestone or not is_claimed(milestone):
                    return True
            elif qtype == 9:
                previous = questcfg.quests_in_group(qtype, prev_group)
                if not previous or not all(is_claimed(x) for x in previous):
                    return True
    gate = int(q.get("m_EnableLevel") or 0)
    sn = level_sentinel()
    if gate and not (sn and gate > sn) and gate > player_level():
        return True
    es = int(q.get("m_EnableStage") or 0)
    if es and es != 99999999 and int(gamedata.stage_score(es)) <= 0:
        return True
    pre = int(q.get("m_PreQuest") or 0)
    if pre and not is_claimed(pre):
        return True
    cs = int(q.get("m_CloseStage") or 0)
    if cs and int(gamedata.stage_score(cs)) > 0:
        return True          # 已经过了关闭关 -> 本条不再出现
    return False


def gate_mode():
    """闸门怎么表达：'state'（默认）= 发出去但标 LOCKED；'hide' = 干脆不发。

    【为什么默认 'state'】
      配置里 449 条「挑战任务」串成一条 `m_PreQuest` 链，链头 `m_EnableLevel=200`；
      每日任务里有 13 条带 `m_EnableStage=1004006` 这类「过到那一关才出现」的门槛。
      如果按 'hide' 直接不发，玩家看到的是「每日只有 37 条、挑战只有 8 条」——
      看起来像内容缺失。按 'state' 发出去、标成未解锁，既保留真实进度语义，
      又与客户端的「未解锁」展示一致。
    """
    return os.environ.get("WOR_QUEST_GATE", "state").lower()


def visible(qid, now=None):
    """是否要出现在下发的列表里。"""
    if questcfg.retired(qid):
        return False
    import newbie_official
    official = newbie_official.quest_visible(qid)
    if official is not None:
        return official
    import newbie_activity
    if int(qid) in newbie_activity.TASK_DAYS:
        return False
    delay = _delay_gift_state(qid, now)
    if delay is not None:
        return bool(delay["active"])
    q = questcfg.quest(qid)
    if not q:
        return False
    cs = int(q.get("m_CloseStage") or 0)
    if cs and int(gamedata.stage_score(cs)) > 0:
        return False          # 已经过了关闭关 -> 本条不再出现
    if gate_mode() == "hide":
        return not locked(qid, now)
    return True


# 任务状态（服务端内部枚举；映射到协议值由 handlers 做，避免两处各写一套）
ST_LOCKED, ST_DOING, ST_DONE, ST_CLAIMED = 0, 1, 2, 3


def status(qid, now=None):
    """一条任务对外状态：{qid, state, conds, cur, target}"""
    if is_claimed(qid):
        return {"qid": int(qid), "state": ST_CLAIMED, "conds": [],
                "cur": 0, "target": 0}
    delay = _delay_gift_state(qid, now)
    if delay is not None:
        state = ST_DONE if delay["active"] and delay["unlocked"] else ST_LOCKED
        return {"qid": int(qid), "state": state, "conds": [],
                "cur": 1 if state == ST_DONE else 0, "target": 1,
                "steps": [1 if state == ST_DONE else 0]}
    if locked(qid, now):
        return {"qid": int(qid), "state": ST_LOCKED, "conds": [],
                "cur": 0, "target": 0}
    cs = eval_conds(qid, now)
    if not cs:
        return {"qid": int(qid), "state": ST_DOING, "conds": [],
                "cur": 0, "target": 0}
    done = all(c["ok"] for c in cs)
    # iCurrStep 用「第一条未完成条件的进度」表示（多条条件时取最好看的一条）
    cur = target = 0
    for c in cs:
        if not c["ok"]:
            cur, target = c["cur"], c["target"]
            break
    else:
        cur = target = cs[0]["target"]
    # ★ 进度条要的是 `vecCurrStep`：每个元素 = 一条子条件的当前进度（夹到 target 以内）。
    #   客户端自己用 GetCurrStep(m_State, m_TotleStep, m_TotleStepList, vecCurrStep) 算显示值，
    #   所以服务端只需要给「子步骤进度」这一串数。
    steps = [min(int(c["cur"]), int(c["target"])) for c in cs]
    return {"qid": int(qid), "state": ST_DONE if done else ST_DOING,
            "conds": cs, "cur": int(cur), "target": int(target),
            "steps": steps}


def rows(which, now=None, limit=None):
    """which: 页签 QuestType（int）/ 'main' / 'all'。"""
    if which == "main":
        ids = questcfg.main_quests()
    elif which == "all":
        ids = sorted(questcfg.QUESTS().keys())
    else:
        ids = questcfg.all_of_type(int(which))
    out = []
    for qid in ids:
        if not visible(qid, now):
            continue
        out.append(status(qid, now))
        if limit and len(out) >= int(limit):
            break
    return out


# ---------------------------------------------------------------- 领奖
# 奖励里 id 空间的真值：`m_QuestRewards` 的第一段就是 **CData_Item 的 id**
# （全表 4170 段里 4142 段能在 Item 表查到，含 1=金币 17=自动战斗次数 3001=体力药水样剂
#   8=稀有召唤水晶 39=友情点 57013=随机密钥石板…）。
# 剩下 28 段落在 3 个非 Item id 上。它们实际都是 DropGroup：
# 1000001 / 1000002 固定内容为金币 1，3000105 为英雄卡 20012 ×1。
# 处理：先按 DropGroup 展开，仍无法解析的才跳过。理由——直接把组 id
# 发出去，客户端会拿它去查 CData_Item 刷
#   `获取CData_Item表格配置失败…主鍵 = 1000001`（实机实测 104 条），
#   而且它本来就指向一个不存在的东西。`SKIPPED_REWARDS` 记着跳过了什么，便于查。
SKIPPED_REWARDS = {}


def repair_hero_group_reward_claim():
    """Once-only repair for the empty 61098 claim made by the old server.

    The old path marked the quest claimed, then discarded DropGroup 3000105,
    so no hero was granted.  Clear only that claim once; the next click uses
    the fixed path and grants the real 20012/2012 hero reward.
    """
    st = tick()
    if st.get(HERO_GROUP_REWARD_REPAIR_KEY):
        return {"applied": False, "removed": 0}
    rec = st.get("st", {}).get("61098") or {}
    removed = 1 if rec.get("cl") else 0
    if removed:
        st["st"].pop("61098", None)
        mark_dirty("quest_claim_repair:61098")
    st[HERO_GROUP_REWARD_REPAIR_KEY] = int(time.time())
    return {"applied": bool(removed), "removed": removed}


def _grantable(iid):
    """这个奖励 id 是不是真的能发（Item 表里有 / 或者是 4 种货币之一）。"""
    iid = int(iid)
    if iid in (1, 2, 3, 4):
        return True
    try:
        import cfg469
        return cfg469.item(iid) is not None
    except Exception:  # noqa: BLE001
        return True          # 表读不到时不拦（宁可多发，也不要因为环境问题吞奖励）


def _resolve_rewards(raw):
    """Resolve quest rewards into real item ids.

    Most quest rows contain an Item id directly.  A small number use a
    DropGroup id instead; 61098 is the live example (3000105 -> 20012 x1).
    The client resolves that group for display, so treating the group id as a
    missing item makes the button claim an empty reward and leaves the panel
    waiting forever.
    """
    out, dropped = [], []
    import equip_drop
    import item_handlers
    for iid, num, param in raw or []:
        iid, num, param = int(iid), int(num), int(param)
        if equip_drop.is_equipment_selector(iid):
            resolved = equip_drop.roll_selector(iid, num)
            if resolved:
                out.extend((int(actual_id), 1, int(star))
                           for actual_id, star in resolved)
            else:
                dropped.append(iid)
                SKIPPED_REWARDS[iid] = SKIPPED_REWARDS.get(iid, 0) + 1
            continue
        material = item_handlers.resolve_material_choice(iid, num)
        if material:
            out.append((int(material[0]), int(material[1]), 0))
            continue
        if _grantable(iid):
            out.append((iid, num, param))
            continue
        try:
            import cfg469
            group = cfg469.drop_group_by_id(iid)
        except Exception:  # noqa: BLE001
            group = []
        resolved = [(int(item_id), int(item_num) * num, 0)
                    for item_id, item_num in group
                    if _grantable(item_id)]
        if resolved:
            out.extend(resolved)
        else:
            dropped.append(iid)
            SKIPPED_REWARDS[iid] = SKIPPED_REWARDS.get(iid, 0) + 1
    return out, dropped


def claim(qid, now=None):
    with gamedata._lock:
        return _claim(qid, now)


def _current_reward_equip_id(item_id):
    """Use the configured replacement of legacy gear for new quest rewards."""
    import equip_cfg
    item_id = int(item_id)
    base = equip_cfg.equip_base(item_id) or {}
    target = int(base.get("m_ConvertNewEquipId") or 0)
    if not target:
        return item_id
    replacement = equip_cfg.equip_base(target)
    if not replacement or replacement.get("m_EquipType") != base.get("m_EquipType"):
        raise ValueError("invalid equipment replacement %d -> %d" % (item_id, target))
    return target


def _claim(qid, now=None):
    """领一条任务的奖。返回 (ok, reason, [(itemId,num,param)])

    返回的奖励列表已是**实际发放**的那一份：悬空 id 会被剔掉（见 _grantable 的注释），
    这样 10504 的 `vReward` 与推送都只包含客户端查得到的 id。
    """
    import battle_pass
    if battle_pass.owns_quest(qid):
        return battle_pass.claim_quest(qid, now)
    import skin_sale
    if int(qid) in skin_sale.QUESTS:
        return skin_sale.claim_quest(int(qid))
    q = questcfg.quest(qid)
    if not q:
        return False, "no_such_quest", []
    if locked(qid, now):
        return False, "locked", []
    if is_claimed(qid):
        return False, "already", []
    if not is_done(qid, now):
        return False, "not_done", []
    rw, dropped = _resolve_rewards(questcfg.rewards(qid))

    # Instance rewards must exist before the claim is committed. Equipment
    # configuration carries a star level, while the response carries its new UID.
    import equip_cfg
    import equip_store
    import copy
    snapshot = (copy.deepcopy(gamedata.doc())
                if any(equip_cfg.equip_base(iid) for iid, _n, _p in rw) else None)
    granted, created, created_equips = [], [], []
    try:
        import cfg469
        for iid, num, param in rw:
            if equip_cfg.equip_base(iid):
                actual_id = _current_reward_equip_id(iid)
                for _ in range(int(num)):
                    star = int(param or 1)
                    equip = equip_store.create(actual_id, star=star, level=0,
                                               _questRewardStar=star)
                    created_equips.append(equip)
                    granted.append((actual_id, 1, int(equip["iItemUid"])))
                continue
            base_id = int(cfg469.item_hero_base(iid) or 0)
            if base_id <= 0:
                granted.append((iid, num, param))
                continue
            for _ in range(int(num)):
                hero = gamedata.add_hero(base_id)
                if not hero:
                    raise ValueError("cannot create hero baseId=%d" % base_id)
                created.append(hero)
                granted.append((iid, 1, int(hero["iHeroId"])))
    except Exception as exc:  # noqa: BLE001
        if snapshot is not None:
            doc = gamedata.doc()
            doc.clear()
            doc.update(snapshot)
            gamedata.state.mark_dirty()
            return False, "instance_grant_failed:%s" % exc, []
        for hero in created:
            gamedata.del_hero(int(hero["iHeroId"]))
        return False, "hero_grant_failed:%s" % exc, []

    st = tick(now)
    tag = _tag_of(qid, int(q["m_QuestType"]))
    st["st"][str(int(qid))] = {"cl": 1, "period": period_key(tag),
                               "ts": int(time.time())}
    if created_equips:
        st["st"][str(int(qid))]["equipmentRewards"] = [
            int(equip["iItemUid"]) for equip in created_equips]
    # Delay-gift quests are paid login entitlements.  Their stamina must be
    # visible immediately even when the player is already above the natural
    # recovery cap; deferring it to energy_pending makes the UI look as if the
    # claimed reward vanished.
    allow_energy_overcap = _delay_gift_state(qid, now) is not None
    for iid, num, param in granted:
        if equip_cfg.equip_base(iid):
            continue
        # A non-zero param is the uid of the hero instance created above.
        if param and int(cfg469.item_hero_base(iid) or 0) > 0:
            continue
        _grant(iid, num, param, allow_energy_overcap=allow_energy_overcap)
    track("quest_claim", 1, quest_id=int(qid),
          quest_type=int(q["m_QuestType"]))
    # 领奖还会改变：本页签的「完成N个该页签任务」计数、以及依赖它的档位任务
    for t in (1, 5, 7):
        mark_dirty("quest_done:%d" % t)
    return True, ("ok" if not dropped else "ok(跳过悬空奖励%s)" % dropped), granted


def repair_trial_equipment_rewards():
    """Convert only claimed trial gear still stranded in the ordinary item bag."""
    import copy
    import equip_cfg
    import equip_store
    import equip_sys
    import newbie_activity
    with gamedata._lock:
        doc = gamedata.doc()
        snapshot = copy.deepcopy(doc)
        made = []
        try:
            for qid in sorted(newbie_activity.TASK_DAYS):
                rec = _store()["st"].get(str(qid)) or {}
                if not rec.get("cl"):
                    continue
                gear = [(iid, num, param) for iid, num, param in questcfg.rewards(qid)
                        if equip_cfg.equip_base(iid)]
                if rec.get("equipmentRewards"):
                    expected = [(iid, int(param or 1)) for iid, num, param in gear for _ in range(num)]
                    for uid, (iid, star) in zip(rec["equipmentRewards"], expected):
                        equip = equip_store.by_uid(uid)
                        # Only untouched, receipt-backed trial rewards may be
                        # converted. Never remap worn, upgraded or custom gear.
                        if (equip and int(equip.get("iItemId") or 0) == iid
                                and _current_reward_equip_id(iid) != iid
                                and not equip.get("_frozen")
                                and not equip.get("iHeroId") and not equip.get("iLevel")
                                and not equip.get("iIntensifyExp")
                                and (not equip.get("vViceAttrList")
                                     or (equip_sys.vice_count(iid, star) == 0
                                         and not any(v.get("pinned") for v in equip["vViceAttrList"])))
                                and int(equip.get("iStarLvl") or 0) == star):
                            equip["_questOriginalEquipId"] = iid
                            equip["iItemId"] = _current_reward_equip_id(iid)
                            equip["_questRewardStar"] = star
                            equip.pop("iMasterPoolId", None)
                            equip["vViceAttrList"] = []
                            equip_store.refresh(equip, force=True)
                            made.append(equip)
                            continue
                        if (equip and not equip.get("_questRewardStar")
                                and int(equip.get("iItemId") or 0) in (iid, _current_reward_equip_id(iid))
                                and not equip.get("iHeroId") and not equip.get("iLevel")):
                            equip["_questRewardStar"] = star
                            equip["iStarLvl"] = star
                            equip["vViceAttrList"] = []
                            equip_store.refresh(equip, force=True)
                            made.append(equip)
                    continue
                if not gear or any(gamedata.item_count(iid) < num for iid, num, _p in gear):
                    continue
                uids = []
                for iid, num, param in gear:
                    for _ in range(num):
                        star = int(param or 1)
                        equip = equip_store.create(_current_reward_equip_id(iid), star=star, level=0,
                                                   _questRewardStar=star)
                        made.append(equip)
                        uids.append(int(equip["iItemUid"]))
                    gamedata.spend_item(iid, num)
                rec["equipmentRewards"] = uids
                rec["equipmentRewardRepair"] = 1
            if made:
                gamedata.state.mark_dirty()
                gamedata.flush()
            return made
        except Exception:
            doc.clear()
            doc.update(snapshot)
            gamedata.state.mark_dirty()
            raise


def claim_all(types, now=None):
    """一键领取（对应 10513）。types 为 QuestType 列表。返回 (ids, rewards)"""
    ids, got = [], []
    for t in types:
        for r in rows(t, now):
            if r["state"] == ST_DONE:
                ok, _r, rw = claim(r["qid"], now)
                if ok:
                    ids.append(r["qid"])
                    got.extend(rw)
    return ids, got


def _grant(iid, num, param, allow_energy_overcap=False):
    """发奖：把物品 id 映射到「真源」的对应字段。

    ★ 这些 id 是**配置真值**，不是猜的（`cfg469` 的 item() 查得到名字）：
          1 = 金币      2 = 指挥官经验   3 = 体力      4 = 钻石
          5 = 英雄经验药水   17 = 自动战斗次数   3001 = 体力药水样剂
      【阶段479 修正】首版把「体力」写成 id=2 —— 那是**指挥官经验**。
      这个错不会崩，只会「发体力发成经验」，属于最难发现的一类。
      GM 面板自检独立指出过这一处（`2=体力 与 cfg469 的 3=体力 不一致`），已改。
    """
    iid = int(iid)
    if iid == 1:                                  # 金币
        gamedata.add_currency(coin=num)
    elif iid == 4:                                # 钻石
        gamedata.add_currency(diamond=num)
    elif iid == 3:                                # 体力
        gamedata.add_currency(energy=num,
                              allow_energy_overcap=allow_energy_overcap)
    elif iid == 2:                                # 指挥官经验 -> 角色档案
        if not _add_role_exp(num):
            gamedata.add_item(iid, num)           # 没有档案模块就退化成普通物品
    else:
        gamedata.add_item(iid, num)


def _gm_profile():
    """拿角色档案模块（在 `_gm` 目录下）。拿不到返回 None（不影响其它功能）。"""
    try:
        return __import__("gm_profile")
    except Exception:  # noqa: BLE001
        pass
    d = os.environ.get("WOR_GM_DIR", r"D:\Yx\WOR\_gm")
    if d not in sys.path:
        sys.path.append(d)
    try:
        return __import__("gm_profile")
    except Exception:  # noqa: BLE001
        return None


def _profile_dict():
    m = _gm_profile()
    if m is None:
        import state
        return dict(state.get('player_profile') or {})
    for fn in ("profile", "load"):            # 历史上两个函数名都用过
        f = getattr(m, fn, None)
        if callable(f):
            try:
                d = f()
                if isinstance(d, dict):
                    return d
            except Exception:  # noqa: BLE001
                pass
    return {}


# 角色档案带 1 秒 TTL 记忆：10502 一次要问 1022 条任务，`locked()` 每条都要等级，
# 每次都去 load 一次 JSON 文件是没必要的（而且那是个磁盘读）。
_PROF_CACHE = {"t": 0.0, "d": {}}

# 星星/英雄集合同理：一次 10502 里会问几百遍，而它们在一次应答周期内不会变。
_AGG_CACHE = {"t": 0.0, "stars": 0, "bases": None}
_AGG_TTL = 0.5


def profile_cached():
    now = time.time()
    if now - _PROF_CACHE["t"] > 1.0:
        _PROF_CACHE["t"] = now
        _PROF_CACHE["d"] = _profile_dict()
    return _PROF_CACHE["d"]


def _agg():
    now = time.time()
    if now - _AGG_CACHE["t"] > _AGG_TTL or _AGG_CACHE["bases"] is None:
        _AGG_CACHE["t"] = now
        _AGG_CACHE["stars"] = _total_stars_uncached()
        _AGG_CACHE["bases"] = sorted({h["iBaseId"] for h in gamedata.doc()["heroes"]})
    return _AGG_CACHE


def _add_role_exp(num):
    try:
        gamedata.add_role_exp(int(num))
        # 等级/经验缓存必须立即失效，否则同一次领奖后依赖玩家等级的任务
        # 还会在最多 1 秒内读到旧等级。
        _PROF_CACHE["t"] = 0.0
        _PROF_CACHE["d"] = {}
        return True
    except Exception:  # noqa: BLE001
        return False


# ---------------------------------------------------------------- 便捷入口
def on_login(now=None):
    """登录时调：轮转周期 + 记登录天数 + 把「完成成就」类的状态刷新一遍。"""
    st = tick(now)
    manual("login")
    try:
        import shop_sys
        shop_sys.note_delay_gift_login(now)
    except Exception:  # noqa: BLE001
        pass
    return {"days": len(st["days"]), "level": player_level()}


_ONCE = {"login": None}


def on_login_once(now=None):
    """每「业务日」只记一次登录（10501 可能被调很多遍，不能每次都加登录数）。

    判据用业务日字符串 —— 跨天（越过重置点）后自动再记一次，
    同一天内重复调用是 no-op。
    """
    bd = business_day(now)
    if _ONCE.get("login") == bd:
        return {"days": len(tick(now)["days"]), "level": player_level(),
                "once": False}
    _ONCE["login"] = bd
    r = on_login(now)
    r["once"] = True
    return r


def snapshot(now=None):
    """给 GM / 诊断用的一份快照。"""
    st = tick(now)
    tabs = []
    for t in questcfg.tabs():
        rs = rows(t["type"], now)
        done = sum(1 for r in rs if r["state"] == ST_DONE)
        claimed = sum(1 for r in rs if r["state"] == ST_CLAIMED)
        tabs.append({"type": t["type"], "name": t["name"],
                     "refresh": t["refresh"], "count": len(rs),
                     "done": done, "claimed": claimed,
                     "one_button": t["one_button"]})
    return {"tabs": tabs, "days": len(st["days"]), "level": player_level(),
            "buckets": sorted(st["c"].keys()),
            "counters": {k: len(v) for k, v in sorted(st["c"].items())}}


def reset(types=None, now=None):
    """强制重置周期（GM 用）。types 为 QuestType 列表；None = 全部。"""
    st = tick(now)
    if types is None:
        for k in list(st["c"].keys()):
            st["c"].pop(k, None)
        st["last"].clear()
        for k in list(st["st"].keys()):
            st["st"][k].pop("cl", None)
        tick(now)
        return True
    for t in types:
        tag = _PERIOD_TAG.get(questcfg.refresh_of_type(int(t)), "p")
        if tag == "p":
            continue
        st["c"].pop(period_key(tag, now), None)
        st["last"].pop(tag, None)
        for qid in questcfg.all_of_type(int(t)):
            rec = st["st"].get(str(qid))
            if rec:
                rec.pop("cl", None)
    tick(now)
    return True


# ---------------------------------------------------------------- 自检
def _selftest():
    import tempfile
    import state as _state
    tmp = tempfile.mkdtemp(prefix="wor_qe_")
    _state.SAVE_PATH = os.path.join(tmp, "save.json")
    gamedata._D = None
    gamedata.load()
    gamedata.seed_heroes()
    gamedata.seed_gear()
    fails = []

    print("① 登录 / 周期桶")
    info = on_login()
    print("   登录天数=%d 等级=%d" % (info["days"], info["level"]))
    snap = snapshot()
    print("   桶：%s" % snap["buckets"])
    if len(snap["buckets"]) < 4:
        fails.append("周期桶没建全: %s" % snap["buckets"])

    print()
    print("② 状态条件：关卡星级 -> 「曾经通关过X关卡」")
    cand = [q for q in questcfg.all_of_type(3)
            if any(c["cid"] == 103 for c in questcfg.conds(q))]
    print("   引用 103（曾经通关过X关卡）的挑战任务 %d 条" % len(cand))
    q0 = None
    for q in cand:
        if locked(q):
            continue
        c0 = [c for c in questcfg.conds(q) if c["cid"] == 103][0]
        if c0["params"] and isinstance(c0["params"][0], int):
            q0 = q
            break
    if q0:
        c0 = [c for c in questcfg.conds(q0) if c["cid"] == 103][0]
        sid = int(c0["params"][0])
        before = status(q0)
        gamedata.set_stage_score(sid, 3)
        after = status(q0)
        print("   任务 %d 依赖关卡 %d：改星级前 state=%d，改后 state=%d"
              % (q0, sid, before["state"], after["state"]))
        if after["state"] < ST_DONE:
            fails.append("状态条件没跟上关卡进度（%d）" % q0)
    else:
        # 全部候选都被闸门挡着：退一步直接验条件求值（不看闸门）
        q0 = cand[0]
        c0 = [c for c in questcfg.conds(q0) if c["cid"] == 103][0]
        sid = int(c0["params"][0])
        gamedata.set_stage_score(sid, 3)
        ev = [c for c in eval_conds(q0) if c["cid"] == 103][0]
        print("   （候选全被闸门挡住）任务 %d 的 103/关卡%d 求值 -> ok=%s"
              % (q0, sid, ev["ok"]))
        if not ev["ok"]:
            fails.append("状态条件没跟上关卡进度（%d 条件求值）" % q0)

    print()
    print("③ 计数条件：消耗体力 3 次 -> 每日任务「消耗体力X点」")
    dq = None
    for q in questcfg.all_of_type(1):
        cs = questcfg.conds(q)
        if len(cs) == 1 and cs[0]["cid"] == 10301 and cs[0]["target"] <= 200:
            dq = q
            break
    print("   选中每日任务 %s（条件 %s）"
          % (dq, [(c["cid"], c["target"]) for c in questcfg.conds(dq)] if dq else None))
    if dq:
        st0 = status(dq)
        for _ in range(int(questcfg.conds(dq)[0]["target"]) + 1):
            track("energy_spend", 1)
        st1 = status(dq)
        print("   打点前 state=%d（%d/%d），打点后 state=%d"
              % (st0["state"], st0["cur"], st0["target"], st1["state"]))
        if st1["state"] != ST_DONE:
            fails.append("计数条件没推进")

    print()
    print("④ 领奖（含货币与物品入袋）")
    if dq:
        coin0 = int(gamedata.currency().get("coin", 0))
        ok, why, rw = claim(dq)
        print("   claim(%d) -> %s %s，奖励 %s" % (dq, ok, why, rw))
        print("   金币 %d -> %d" % (coin0, int(gamedata.currency().get("coin", 0))))
        if not ok:
            fails.append("领奖失败 %s" % why)
        ok2, why2, _ = claim(dq)
        print("   重复领 -> %s %s（应为 already）" % (ok2, why2))
        if ok2:
            fails.append("可重复领奖")
        if rw and not any(w[0] in (1, 4, 2) for w in rw):
            n0 = gamedata.item_count(rw[0][0])
            print("   物品 %d 入袋后数量=%d" % (rw[0][0], n0))
            if n0 <= 0:
                fails.append("物品奖励没入袋")

    print()
    print("⑤ 一键领取（10513 的引擎侧）")
    ids, got = claim_all([1])
    print("   每日一键领取 %d 条，奖励 %d 项" % (len(ids), len(got)))
    ids2, _got2 = claim_all([1])
    print("   再来一次 -> %d 条（同一批不应重复给：%s）"
          % (len(ids2), not (set(ids2) & set(ids))))
    # ★ 第二次**不是**必须为 0：领完一批每日任务后，那些「完成N个每日任务」的
    #   档位任务（条件 cid=100）会**刚好达标**，于是第二轮才有得领 —— 这是正确行为。
    #   真正要防的回归是「同一条被领两次」，所以断言交集为空。
    if set(ids2) & set(ids):
        fails.append("一键领取重复给同一条 %s" % sorted(set(ids2) & set(ids)))

    print()
    print("⑥ 周期重置（日）")
    st = _store()
    key_d = period_key("d")
    before_n = len(st["c"].get(key_d, {}))
    reset([1])
    mid = dict(st["c"].get(key_d, {}))
    print("   重置前 `%s` 有 %d 个计数项，重置后 %d 个" % (key_d, before_n, len(mid)))
    if dq and is_claimed(dq):
        fails.append("重置后仍显示已领取")

    print()
    print("⑦ 主线可见性 / 闸门")
    mq = questcfg.main_quests()
    vis = [q for q in mq if visible(q)]
    print("   主线 %d 条，当前可见 %d 条" % (len(mq), len(vis)))
    if len(mq) < 300:
        fails.append("主线数量异常")

    main_groups = questcfg.quest_group_order(6)
    first_main = questcfg.quests_in_group(6, main_groups[0])
    second_main = questcfg.quests_in_group(6, main_groups[1])
    milestone = questcfg.destiny_milestone(main_groups[0])
    print("   初始：英雄之路I首任务 lock=%s，英雄之路II首任务 lock=%s"
          % (locked(first_main[0]), locked(second_main[0])))
    if locked(first_main[0]) or not locked(second_main[0]):
        fails.append("英雄之路没有从第一组顺序解锁")

    store = _store()
    for qid in first_main:
        if qid == milestone:
            continue
        store["st"][str(qid)] = {"cl": 1, "period": "p", "ts": int(time.time())}
    progress = status(milestone)
    print("   领完本章普通任务：里程碑 %d/%d state=%d"
          % (progress["cur"], progress["target"], progress["state"]))
    if progress["state"] != ST_DONE or progress["cur"] != progress["target"]:
        fails.append("英雄之路章节进度没有按本组领取数计算")
    store["st"][str(milestone)] = {"cl": 1, "period": "p", "ts": int(time.time())}
    if locked(second_main[0]):
        fails.append("领取英雄之路I里程碑后没有解锁英雄之路II")

    side_groups = questcfg.quest_group_order(9)
    first_side = questcfg.quests_in_group(9, side_groups[0])
    second_side = questcfg.quests_in_group(9, side_groups[1])
    if not locked(second_side[0]):
        fails.append("支线任务初始越级解锁")
    for qid in first_side:
        store["st"][str(qid)] = {"cl": 1, "period": "p", "ts": int(time.time())}
    if locked(second_side[0]):
        fails.append("领取首组支线任务后没有解锁下一组")

    print()
    print("⑧ 落盘 + 重载")
    gamedata.flush()
    st_before = dict(_store()["c"]).keys()
    gamedata._D = None
    gamedata.load()
    st_after = dict(_store()["c"]).keys()
    print("   重载前后桶一致：%s" % (set(st_before) == set(st_after)))
    if set(st_before) != set(st_after):
        fails.append("重载不一致")

    print()
    print("⑨ 覆盖度复查")
    for t in questcfg.tabs():
        print("   %-8s 可见 %-4d 可领 %-3d"
              % (t["name"], len(rows(t["type"])),
                 sum(1 for r in rows(t["type"]) if r["state"] == ST_DONE)))

    print()
    if fails:
        print("自检失败 %d 项：%s" % (len(fails), fails))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(_selftest())
