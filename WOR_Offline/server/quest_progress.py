"""Parameter-aware road conditions backed by owned state and correlated events."""
import json
import math
import time

import gamedata


def matches(value, choices):
    if choices is None:
        return True
    values = choices if isinstance(choices, (list, tuple)) else [choices]
    return not values or 0 in values or value in values


def in_range(value, bounds):
    values = bounds if isinstance(bounds, (list, tuple)) else [bounds]
    return bool(values) and min(values) <= value <= max(values)


def _equipment_attribute_match(actual, requested, vice=False):
    """Quest filters use pool IDs; historical drop facts use attribute IDs."""
    import equip_cfg
    values = requested if isinstance(requested, (list, tuple)) else [requested]
    if not values or 0 in values:
        return True
    getter = equip_cfg.vice_attr_pool if vice else equip_cfg.master_attr_pool
    field = 'm_ViceStateTypeid' if vice else 'm_MainStateTypeid'

    def attribute(value):
        value = int(value)
        row = getter(value) or {}
        return int(row.get(field) or value)

    # Facts from _equip_gain contain stat IDs (1..72), even when a legacy pool
    # happens to share that number. Only explicit modern pool IDs need decoding.
    found = {int(value) if int(value) <= 72 else attribute(value) for value in actual}
    wanted = {attribute(value) for value in values}
    return wanted <= found if vice else bool(wanted & found)


def _hero_matches(hero, qualities=None, professions=None):
    import hero_cfg
    import battle_attr
    bid = int(hero.get('iBaseId') or 0)
    return (matches(battle_attr.hero_quality(bid), qualities)
            and matches(hero_cfg.hero_profession(bid), professions))


def _equipment_matches(equip, stars=None, suits=None, level=0):
    import equip_cfg
    row = equip_cfg.equip_base(equip.get('iItemId')) or {}
    return (matches(int(equip.get('iStarLvl') or 0), stars)
            and matches(int(row.get('m_EquipSuitid') or 0), suits)
            and int(equip.get('iLevel') or 0) >= int(level))


def _art_quality(artifact):
    import cfg469
    return int((cfg469.item(artifact.get('iItemId')) or {}).get('quality') or 0)


def state_value(cid, params):
    p = params
    if cid == 23200:
        import pantheon
        aid = int(p[0])
        if aid == 0:
            return pantheon.level(1)
        for bid in pantheon.cfg.by_key('BeastBase', 'm_Id'):
            if aid in pantheon.attr_ids(bid):
                return int(pantheon.info(bid).get('attrs', {}).get(str(aid), 0))
        return 0
    heroes = gamedata.heroes()
    if cid == 18700:
        return max((int(h.get('iSublimLevel') or 0) for h in heroes
                    if int(h.get('iBaseId') or 0) == p[0]), default=0)
    if cid == 14200:
        return sum(int(h.get('iSublimLevel') or 0) >= p[2]
                   and _hero_matches(h, professions=p[1]) for h in heroes)
    if cid == 14300:
        return sum(max((int(v) for v in (h.get('mSkillLevel') or {}).values()), default=1) >= p[1]
                   for h in heroes)
    if cid == 21300:
        return sum(int(h.get('iLevel') or 1) >= p[2]
                   and _hero_matches(h, qualities=p[1]) for h in heroes)
    if cid == 21400:
        return sum(int(h.get('iStarLevel') or 0) >= p[2]
                   and _hero_matches(h, qualities=p[1]) for h in heroes)
    if cid == 17300:
        import union_service
        return int(union_service.member())
    if cid in (16200, 21700):
        if cid == 16200:
            qualities, professions, count, stars, suits, level = p[1:7]
        else:
            qualities, professions, count, stars, suits, level = [0], p[1], p[2], p[3], p[4], 0
        equips = {}
        for e in gamedata.equips():
            hid = int(e.get('iHeroId') or 0)
            if hid and _equipment_matches(e, stars, suits, level):
                equips.setdefault(hid, set()).add(int(e['iItemUid']))
        return sum(_hero_matches(h, qualities, professions)
                   and len(equips.get(int(h['iHeroId']), ())) >= count for h in heroes)
    if cid == 23900:
        return sum(_art_quality(a) and matches(_art_quality(a), p[1])
                   and int(a.get('iLevel') or 1) >= p[2] for a in gamedata.artifacts())
    if cid == 24000:
        owned = {int(h['iHeroId']) for h in heroes}
        return len({int(a.get('iHeroId') or 0) for a in gamedata.artifacts()
                    if int(a.get('iHeroId') or 0) in owned and matches(_art_quality(a), p[1])})
    if cid in (23700, 23800):
        need_star = p[1] if cid == 23700 else p[2]
        return sum(gamedata.stage_score(sid) >= need_star for sid in set(p[0]))
    if cid == 24300:
        import cfg469
        import stage_alias
        types = {int(r['m_ChapterId']): int(r['m_ChapterTypeId']) for r in cfg469.chapters(False)}
        seen, total = set(), 0
        for sid in gamedata.doc().get('stages', {}):
            sid = int(stage_alias.resolve_progress_id(int(sid)))
            row = cfg469.stage(sid) or {}
            if sid not in seen and types.get(int(row.get('m_ChapterId') or 0)) == p[0]:
                total += int(gamedata.stage_score(sid))
                seen.add(sid)
        return total
    return 0


CAPTURED = {'item_get_chapter', 'shop_buy', 'skill_material', 'equip_drop', 'summon_hero',
            'black_market', 'lottery_batch', 'guild_damage', 'guild_quest',
            'guild_raise', 'tower_reward', 'artifact_craft', 'stage_result', 'black_market_item'}
CAPTURED.update({'item_spent', 'item_type_gain', 'equip_reforge'})


def record(kind, amount=1, **facts):
    if kind not in CAPTURED or int(amount) <= 0:
        return
    if kind == 'guild_damage':
        import skin_sale
        skin_sale.on_track('guild_boss', 1)
    import questengine as qe
    st = qe.tick()
    data = st.setdefault('facts', {})
    valid = {'p'} | set(st['c'])
    for key in list(data):
        if key not in valid:
            del data[key]
    key = json.dumps(facts, sort_keys=True, separators=(',', ':'))
    for tag in ('p', 'd', 'w', 'm'):
        rows = data.setdefault(qe.period_key(tag), {}).setdefault(kind, {})
        rows[key] = int(rows.get(key) or 0) + int(amount)
    qe.mark_dirty('road_counter')


def _sum(kind, tag, predicate, now=None):
    import questengine as qe
    rows = qe.tick(now).get('facts', {}).get(qe.period_key(tag, now), {}).get(kind, {})
    return sum(int(n) for raw, n in rows.items() if predicate(json.loads(raw)))


def _shop_type(shelf_id):
    import shop_official
    import shop469
    sid = int(shelf_id or 0)
    shelf = shop_official.data()['shelves'].get(sid)
    if shelf:
        return int(shelf['shopType'])
    # Native Shop uses this same shelf-to-type encoding in shop469.
    kind = sid // 10
    return kind if kind in shop469._open_shop_types() else sid


def counter_value(cid, p, tag, now=None):
    if cid == 15300:
        return _sum('item_get_chapter', tag,
                    lambda f: matches(f.get('chapter_id'), p[0]) and matches(f.get('item_id'), p[1]), now)
    if cid in (16800, 16802):
        import questengine as qe
        bucket = qe.tick(now)['c'].get(qe.period_key(tag, now), {})
        prefix = 'stage_clear_dungeon|stage_id='
        return sum(int(n) for k, n in bucket.items()
                   if k.startswith(prefix) and in_range(int(k[len(prefix):]), p[0]))
    if cid == 21200:
        return _sum('stage_result', tag,
                    lambda f: bool(f.get('auto')) and in_range(f.get('stage_id', 0), p[0]), now)
    if cid == 16000:
        return _sum('equip_drop', tag,
                    lambda f: f.get('chapter_id') == p[0] and f.get('part') == p[1], now)
    if cid == 21600:
        return _sum('equip_drop', tag, lambda f: (
            in_range(f.get('stage_id', 0), p[0]) and matches(f.get('star'), p[2])
            and matches(f.get('suit'), p[3])
            and _equipment_attribute_match(f.get('master', []), p[4])
            and _equipment_attribute_match(f.get('vice', []), p[5], vice=True)), now)
    if cid in (17400, 22600):
        return _sum('black_market' if cid == 17400 else 'black_market_item', tag, lambda f: (
            (not p[1] or f.get('equipment')) if cid == 17400
            else matches(f.get('item_id'), p[0])), now)
    if cid == 22100:
        total = _sum('shop_buy', tag, lambda f: (
            f.get('shelf_id') == p[0] or _shop_type(f.get('shelf_id')) == p[0]), now)
        if tag == 'p':
            # Purchase receipts recover missed lifetime progress, not daily progress.
            import shop_sys
            receipts = gamedata.doc().get('shop', {}).get('buy', {})
            purchased = 0
            if receipts:
                # by_id rechecks dynamic skin events on every call. Resolve one
                # catalogue snapshot, not one refresh for every saved purchase.
                products = shop_sys.catalog()
                types = {sid: _shop_type(sid) for sid in {row['shelfId'] for row in products}}
                matching = {str(row['productId']) for row in products
                            if types[row['shelfId']] == p[0]}
                purchased = sum(max(0, int(rec.get('n') or 0))
                                for pid, rec in receipts.items()
                                if str(pid) in matching and isinstance(rec, dict))
            total = max(total, purchased)
        return total
    if cid == 22700:
        return _sum('skill_material', tag, lambda f: matches(f.get('item_id'), p[1]), now)
    if cid in (22900, 23000):
        if cid == 22900:
            return _sum('lottery_batch', tag,
                        lambda f: f.get('count') == 10 and (0 in p[1] or f.get('pool_id') not in p[1]), now)
        return _sum('summon_hero', tag, lambda f: matches(f.get('pool_id'), p[0])
                    and matches(f.get('star'), p[2]) and matches(f.get('profession'), p[3]), now)
    if cid == 23100:
        return _sum('tower_reward', tag, lambda f: True, now)
    if cid == 29300:
        return _sum('artifact_craft', tag, lambda f: matches(f.get('fragment_id'), p[1]), now)
    if cid == 24802:
        return _sum('guild_quest', tag, lambda f: f.get('quest_type') == 59, now)
    if cid == 37600:
        return _sum('guild_raise', tag, lambda f: matches(f.get('raise_id'), p[1]), now)
    if cid in (22200, 24400):
        return _sum('guild_damage', tag, lambda f: matches(f.get('stage_id'), p[0]), now) if cid == 22200 else _max_damage(p[0], tag, now)
    if cid in (10900, 16100, 28200, 31500):
        return _sum('stage_result', tag, lambda f: _battle_matches(cid, p, f), now)
    if cid == 22000:
        return _sum('stage_result', tag, lambda f: f.get('stage_id') == p[1]
                    and 0 < int(f.get('seconds') or 0) <= p[0], now)
    if cid in (12900, 1290001, 41700):
        return _sum('item_spent', tag, lambda f: matches(f.get('item_id'), p[1]), now)
    if cid == 28300:
        return _sum('item_type_gain', tag, lambda f: matches(f.get('item_type'), p[0]), now)
    if cid == 37800:
        return _sum('equip_reforge', tag, lambda f: True, now)
    return 0


def _battle_matches(cid, p, fact):
    team = fact.get('team') or []
    sid = fact.get('stage_id', 0)
    if not team:
        return False
    if cid == 10900:
        return (in_range(sid, p[2])
                and sum(h['profession'] == p[0] for h in team) >= p[1])
    if fact.get('auto'):
        return False
    if cid == 16100:
        return (in_range(sid, p[3]) and len(team) <= p[0]
                and all(matches(h['quality'], p[1]) and matches(h['profession'], p[2]) for h in team))
    if cid == 28200:
        return sid == p[0] and any(h['profession'] == p[3]
                                   and h['attrs'].get(str(p[1]), 0) >= p[2] for h in team)
    return sum(matches(h['quality'], p[1]) and matches(h['profession'], p[2])
               and h['attrs'].get(str(p[3]), 0) >= p[4] for h in team) >= p[0]


def _max_damage(stages, tag, now):
    import questengine as qe
    rows = qe.tick(now).get('facts', {}).get(qe.period_key(tag, now), {}).get('guild_damage', {})
    return max((int(json.loads(raw).get('damage') or 0) for raw in rows
                if matches(json.loads(raw).get('stage_id'), stages)), default=0)


def on_handled(op, ctx):
    import questengine as qe
    op = int(op or 0)
    sweep_entry = (op in (10603, 10617)
                   and int((ctx.get('fight') or {}).get('scene') or 0) == 2)
    if sweep_entry or op == 21331:
        # Entering a sweep and selling unbound gear cannot change hero growth,
        # equipped sets, stage stars, skins or collection state. Counter events
        # still run below/through track(); do not scan every owned hero again.
        qe.mark_dirty('achievement_counter')
    elif op in (21853, 21855, 21857, 21859, 21861, 21863, 21865,
              21867, 21869, 21871, 21873, 21875):
        # Artifact operations affect artifact-backed conditions and road counters.
        qe.mark_dirty('road_state', 'artifact_count')
    else:
        qe.mark_dirty('road_state', 'achievement_state', 'achievement_counter')
    if op in (10603, 10617) and not ctx.get('response_code') and not ctx.get('energy_deny'):
        fight = ctx.get('fight') or {}
        uid = int(fight.get('uid') or 0)
        if uid:
            import hero_cfg
            import battle_attr
            active = qe.tick().setdefault('road_active', {})
            if str(uid) not in active:
                team = [{'quality': battle_attr.hero_quality(h['iBaseId']),
                         'profession': hero_cfg.hero_profession(h['iBaseId']),
                         'attrs': {str(k): v for k, v in h.get('mAttr', {}).items()
                                   if int(k) in (1, 24, 25, 29)}}
                        for h in gamedata.hero_fights(fight.get('heroes') or [])]
                active[str(uid)] = {'stage_id': int(fight['stage']),
                                    'auto': bool(fight.get('auto')), 'team': team,
                                    'started': time.time()}
                while len(active) > 128:
                    active.pop(next(iter(active)))
    if op != 10605 or ctx.get('response_code'):
        return
    fin = ctx.get('finish') or {}
    if not fin or fin.get('win') is False or int(fin.get('score') or 0) <= 0:
        return
    import union_handlers as wire
    fs = wire._top(ctx.get('cs') or b'')
    payload = wire._sub(fs, 1)
    uid = wire._int(payload, 8)
    if not uid:
        return
    actions = qe.tick().setdefault('road_fights', [])
    if uid in actions:
        return
    actions.append(uid)
    del actions[:-2048]
    meta = qe.tick().setdefault('road_active', {}).pop(str(uid), {})
    sid = int(fin.get('base') or fin['stage'])
    seconds = max(0, math.ceil(time.time() - meta['started'])) if meta.get('started') else 0
    record('stage_result', stage_id=sid, auto=bool(meta.get('auto')),
           team=meta.get('team', []) if int(meta.get('stage_id') or 0) == int(fin['stage']) else [],
           seconds=seconds if int(meta.get('stage_id') or 0) == int(fin['stage']) else 0)
