"""Native summon overflow: HeroClip stacks, claim and stored-hero dismissal."""
from collections import Counter
import copy

import cfg469
import gamedata
import hero_bag
import hero_roster
import item_handlers
import proto2
from sdp import parse_struct, T_POS, T_SBEG, T_VEC


def card_base(item_id):
    item_id = int(item_id)
    item = cfg469.item(item_id) or {}
    base = int(cfg469.item_hero_base(item_id) or 0)
    # LotteryHeroBagData.GetTempHeroes uses ItemId - 18000, not item params.
    if (int(item.get('itype') or 0) != 4 or base != item_id - 18000
            or not hero_roster.grantable(base)):
        raise ValueError('invalid stored hero card: %s' % item_id)
    return base


def spare_slots():
    return max(0, hero_bag.get_capacity() - len(gamedata.heroes()))


def grant(item_id, base_id):
    """Caller holds the summon transaction lock and owns rollback/persistence."""
    base = card_base(item_id)
    if base != int(base_id):
        raise ValueError('summon hero/card mismatch')
    if spare_slots():
        hero = gamedata.add_hero(base)
        if hero is None:
            raise ValueError('cannot create summoned hero: %s' % base)
        return hero
    items = gamedata.doc()['items']
    items[str(int(item_id))] = int(items.get(str(int(item_id)), 0)) + 1
    import hero_handbook
    hero_handbook.remember_collection(base)
    return None


def _costs(ctx):
    fields = item_handlers._top(ctx.get('cs') or b'')
    costs = Counter()
    rows = item_handlers._vec_structs(fields, 0)
    if not rows:
        raise ValueError('empty hero selection')
    for row in rows:
        iid = item_handlers._int(row, 0, 0)
        num = item_handlers._int(row, 1, 0)
        param = item_handlers._field(row, 2)
        if num <= 0 or (param is not None and item_handlers._int(row, 2, None) != 0):
            raise ValueError('invalid hero quantity or instance parameter')
        card_base(iid)
        costs[iid] += num
    for iid, num in costs.items():
        if gamedata.item_count(iid) < num:
            raise ValueError('stored hero quantity is insufficient')
    return costs


def h_claim(ctx):
    op = 10315
    with gamedata._lock:
        ctx.pop('item_push', None)
        document = gamedata.doc()
        snapshot = None
        try:
            costs = _costs(ctx)
            if sum(costs.values()) > spare_slots():
                raise ValueError('hero backpack is full')
            snapshot = {key: copy.deepcopy(document[key]) for key in
                        ('heroes', 'next_uid', 'items', 'currency', 'hero_collection')
                        if key in document}
            missing = set(('heroes', 'next_uid', 'items', 'currency', 'hero_collection')) - snapshot.keys()
            heroes, new_base, pairs = [], [], []
            owned = set(gamedata.own_base_ids())
            for iid, num in costs.items():
                base = card_base(iid)
                if not gamedata.spend_item(iid, num):
                    raise ValueError('stored heroes changed during claim')
                pairs.append((iid, -num))
                for _ in range(num):
                    hero = gamedata.add_hero(base)
                    if hero is None:
                        raise ValueError('stored hero creation failed')
                    heroes.append(hero)
                if base not in owned:
                    new_base.append(base)
                    owned.add(base)
            gamedata.flush()
        except Exception as exc:
            ctx['response_code'] = 1
            if snapshot is not None:
                for key in missing:
                    document.pop(key, None)
                document.update(snapshot)
                try:
                    gamedata.flush()
                except Exception as rollback_exc:
                    exc = RuntimeError('%s; rollback save failed: %s' % (exc, rollback_exc))
            return proto2.enc_wrap(op + 1, {}), 'Stored hero action denied: %s' % exc
        ctx['item_push'] = {'heroes': heroes, 'pairs': pairs, 'new_base': new_base}
        return proto2.enc_wrap(op + 1, {}), 'Stored heroes claimed: %d' % sum(costs.values())


def h_dismiss(ctx):
    """10325 consumes stored cards, never ordinary hero instance IDs."""
    import hero_growth
    with gamedata._lock:
        ctx.pop('item_push', None)
        document = gamedata.doc()
        snapshot = None
        try:
            raw = ctx.get('cs') or b''
            packet, end = parse_struct(raw)
            if end != len(raw) or len(packet) != 1 or packet[0].typ != T_SBEG:
                raise ValueError('invalid stored hero dismissal packet')
            fields = packet[0].value
            if len(fields) != 1 or fields[0].tag != 0 or fields[0].typ != T_VEC:
                raise ValueError('invalid stored hero dismissal selection')
            count, rows = fields[0].value
            if count != len(rows) or any(row.typ != T_SBEG or len(row.value) != 2 or
                {f.tag for f in row.value} != {0, 1} or
                any(f.typ != T_POS for f in row.value) for row in rows):
                raise ValueError('invalid stored hero dismissal quantities')
            costs = _costs(ctx)
            rewards = Counter()
            sold = []
            for iid, num in costs.items():
                base = card_base(iid)
                price = hero_growth._layoff_prices(base)
                if not price:
                    raise ValueError('stored hero has no dismissal price: %s' % base)
                for reward, amount in price:
                    rewards[reward] += amount * num
                sold.append((base, num))
            snapshot = copy.deepcopy(document)
            for iid, num in costs.items():
                if not gamedata.spend_item(iid, num):
                    raise ValueError('stored heroes changed during dismissal')
            for iid, num in rewards.items():
                gamedata.add_item(iid, num)
            gamedata.flush()
        except Exception as exc:
            ctx['response_code'] = 1
            if snapshot is not None:
                document.clear()
                document.update(snapshot)
                try:
                    gamedata.flush()
                except Exception as rollback_exc:
                    exc = RuntimeError('%s; rollback save failed: %s' % (exc, rollback_exc))
            return proto2.enc_wrap(10326, {}), 'Stored hero dismissal denied: %s' % exc
        ctx['item_push'] = {'pairs': [(iid, -num) for iid, num in costs.items()] +
                                   list(rewards.items())}
        try:
            import hero_cfg
            import quest_taps
            for base, num in sold:
                quest_taps._t('hero_sell', num, base_id=base, quality=hero_cfg.hero_quality(base))
        except Exception:
            pass
        return proto2.enc_wrap(10326, {}), 'Stored heroes dismissed: %d' % sum(costs.values())


HANDLERS = {10315: h_claim, 10325: h_dismiss}
