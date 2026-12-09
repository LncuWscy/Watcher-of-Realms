"""Native campsite construction and prosperity, gated by real player progress."""
import copy
import datetime
import functools
import os
import random
import time

import builders
import feature_gates
import gamedata
import proto2
import questcfg
import union_cfg as cfg
from sdp import parse_struct, T_SBEG, T_POS, T_VEC, w_vec, w_pos

FIELDS = {100: 'stFarmLand', 101: 'stLumberyard', 102: 'stRestaurant',
          103: 'stHarbor', 104: 'stExchange', 105: 'stGoldMine'}
NPCS = {105: 20032, 103: 200031, 104: 20130, 102: 21000, 1: 30004}
DLC_NPC = 60321
ULTIMATE_TRIAL_NPC = 20254


class CampError(ValueError):
    def __init__(self, code):
        self.code = code


def require(ok, code=8191):
    if not ok:
        raise CampError(code)


def now():
    return int(time.time())


def state():
    return gamedata.doc().setdefault('camp_building', {
        'level': 1, 'buildings': {}, 'unlocked_npcs': [], 'quest_counts': {},
        'completed_quests': [], 'next_order': 1})


def unlocked():
    return gamedata.stage_score(1007001) > 0


def level(bid):
    return int(state()['buildings'].get(str(bid), {}).get('level') or 0)


def available(bid):
    return unlocked() and (bid in (1, 105) or
                           bid in (102, 103, 104) and state()['level'] >= 4)


def building(bid, built=False):
    require(bid in FIELDS, 8171)
    require(available(bid), 8186)
    row = state()['buildings'].setdefault(str(bid), {'level': 0, 'end': 0})
    require(not built or row['level'] > 0, 8185)
    return row


def pairs(value):
    return cfg.split_pairs(value)


def common(name):
    return next((r['m_Paramter'] for r in cfg.dicts('CommonConfig')
                 if r['m_Config'] == name), '')


def quests():
    row = cfg.by_key('CampsiteLevel', 'm_CampsiteLevel').get(state()['level'], {})
    group = int(row.get('m_QuestGroupID') or 0)
    return sorted((qid for qid, q in questcfg.QUESTS().items()
                   if q['m_QuestType'] == 71 and q['m_QuestGroup'] == group),
                  key=lambda qid: (questcfg.quest(qid)['m_QuestOrder'], qid)) if unlocked() and group else []


def quest_conditions(qid):
    result = []
    for cond in questcfg.conds(qid):
        cid, p = cond['cid'], cond['params']
        if cid == 103:
            cur, target = int(gamedata.stage_score(p[0]) > 0), 1
        elif cid == 41900:
            cur, target = level(p[0]), p[1]
        elif cid in (42000, 42100):
            cur, target = int(state()['quest_counts'].get(str(qid)) or 0), p[0]
        else:
            cur, target = 0, max(1, cond['target'])
        result.append(dict(cond, cur=cur, target=target, ok=cur >= target))
    return result


def credit(bid, rewards=None, quality=None):
    for qid in quests():
        for c in questcfg.conds(qid):
            p = c['params']
            amount = 0
            if c['cid'] == 42000 and p[1] in (0, bid):
                amount = sum(n for iid, n in rewards or [] if 0 in p[2] or iid in p[2])
            elif c['cid'] == 42100 and quality is not None and (0 in p[1] or quality in p[1]):
                amount = 1
            if amount:
                counts = state()['quest_counts']
                counts[str(qid)] = int(counts.get(str(qid)) or 0) + amount


def change_items(ctx, values, spend=False):
    totals = {}
    for iid, n in values:
        require(iid > 0 and n > 0)
        totals[iid] = totals.get(iid, 0) + n
    if spend:
        require(all(gamedata.item_count(i) >= n for i, n in totals.items()), 1200)
    for iid, n in totals.items():
        if spend:
            require(gamedata.spend_item(iid, n), 1200)
        else:
            gamedata.add_item(iid, n)
    if totals:
        ctx.setdefault('camp_pushes', []).extend(builders.reward_pushes(
            [(i, -n if spend else n) for i, n in totals.items()]))


def base(row):
    return {'iLevel': proto2.force0(row.get('level', 0)),
            'iNextLevelUpTime': proto2.force0(row.get('end', 0))}


def numeric(values):
    return dict(values)


def item_rows(values):
    return [{'iID': iid, 'iNum': n, 'iParam': 0} for iid, n in values]


def wire(value):
    """Keep explicit zero defaults on the wire, never in the saved state."""
    if proto2._is_force(value):
        inner = wire(value['value'])
        return inner if proto2._is_force(inner) else proto2.force0(inner)
    if isinstance(value, dict):
        return {k: wire(v) for k, v in value.items()}
    if isinstance(value, list):
        return [wire(v) for v in value] if value else proto2.force0([])
    return proto2.force0(0) if value == 0 else value


def wire_building(bid):
    row = state()['buildings'].get(str(bid), {})
    result = {'stBase': base(row)}
    if bid == 105:
        settle_mine()
        result.update(vResource=proto2.force0(row.get('resources', [])),
            vGeneratedResources=proto2.force0(item_rows([(int(i), n) for i, n in row.get('generated', {}).items()])),
            iLastHarvestAllTime=proto2.force0(row.get('harvest_at', 0)))
    elif bid == 103:
        result.update(numeric({key: row.get(key, 0) for key in (
            'iVoyageIndex', 'iCompleteTime', 'iVoyageTime', 'iTotalVoyageTimes',
            'iVoyageTempLevel', 'iBoughtTimesToday')}))
    elif bid == 104:
        if row.get('level'):
            ensure_exchange(row)
        result.update(vOrder=proto2.force0(row.get('orders', [])),
            vProduct=proto2.force0(row.get('products', [])),
            iMaxOrderNum=proto2.force0(row.get('slots', 1)),
            iNextRefreshShopTime=proto2.force0(row.get('shop_end', 0)),
            iLastRefreshOrderTime=proto2.force0(row.get('order_at', 0)))
    elif bid in (100, 101):
        result.update({('vFarmland' if bid == 100 else 'vLumberyard'): proto2.force0([]),
                       'iOwnGrid': proto2.force0(0)})
    return result


def init_fields():
    result = {'stCampBase': {'iCampsiteLevel': state()['level'],
                            'vAcceptedQuest': proto2.force0(quests())}}
    result.update({field: wire_building(bid) for bid, field in FIELDS.items()})
    return result


def publish(ctx, bid=1):
    values = init_fields()
    values['iBuildingId'] = bid
    ctx.setdefault('camp_pushes', []).append((20219, proto2.enc_wrap(20219, wire(values)), 'Camp building authoritative state'))
    import quest_handlers
    rows = [quest_handlers.quest_row(s) for s in quest_rows()]
    if rows:
        ctx['camp_pushes'].append((20140, builders.push_set_quest_list(rows), 'Camp prosperity quests'))


def quest_rows():
    import questengine
    return [questengine.status(qid) for qid in quests()]


def role_init_fields():
    unlocked_ids=list(state()['unlocked_npcs'])
    # This is the native Ultimate Trial NPC, not the Challenge Fortress
    # expedition entry; the latter is a ChapterType gate on the fortress path.
    if feature_gates.campaign_n7_9_cleared() and ULTIMATE_TRIAL_NPC not in unlocked_ids:
        unlocked_ids.append(ULTIMATE_TRIAL_NPC)
        state()['unlocked_npcs'].append(ULTIMATE_TRIAL_NPC)
        gamedata.flush()
    # The native DLC NPC is gated by an activity condition (kind 9) that is
    # not represented in the offline campsite unlock handler. The DLC runtime
    # has already validated the season/map, so expose its real entry NPC in
    # Role_Init instead of leaving the map reachable but invisible.
    if os.environ.get('WOR_DLC_MAP_RUNTIME','0')=='1' and DLC_NPC not in unlocked_ids:
        unlocked_ids.append(DLC_NPC)
        state()['unlocked_npcs'].append(DLC_NPC)
        gamedata.flush()
    return {'vUnlockedBuildingId': w_vec(85, [w_pos(0, i) for i in unlocked_ids])}


def h_init(ctx):
    require(unlocked(), 8185)
    harbor = state()['buildings'].get('103', {})
    if harbor.get('level'):
        refresh_harbor_day(harbor, ctx)
    return init_fields()


def h_unlock(ctx):
    npc = number(ctx, 0)
    row = cfg.by_key('CampNpc', 'm_Id').get(npc)
    require(row, 8171)
    if npc == ULTIMATE_TRIAL_NPC:
        require(feature_gates.campaign_n7_9_cleared(), 8185)
        if npc not in state()['unlocked_npcs']:
            state()['unlocked_npcs'].append(npc)
            gamedata.flush()
        return {'bStatus': 1}
    if npc == DLC_NPC and os.environ.get('WOR_DLC_MAP_RUNTIME','0')=='1':
        if npc not in state()['unlocked_npcs']:
            state()['unlocked_npcs'].append(npc)
            gamedata.flush()
        return {'bStatus': 1}
    bid = int(row.get('m_BuildingTypeId') or 0)
    if bid:
        require(available(bid), 8186)
    for cond in row.get('m_NpcUnlock') or []:
        kind, target = cond[:2]
        import questengine
        ok = ((kind == 0 and gamedata.stage_score(target) > 0) or
              (kind == 1 and questengine.player_level() >= target) or
              (kind == 99 and state()['level'] >= target) or
              (100 <= kind <= 105 and level(kind) >= target) or
              (kind == 5 and target in state()['unlocked_npcs']))
        require(ok, 8185)
    if npc not in state()['unlocked_npcs']:
        state()['unlocked_npcs'].append(npc)
    return {'bStatus': 1}


def h_begin(ctx):
    bid = number(ctx, 0)
    row = building(bid)
    require(not row['end'], 8172)
    target = row['level'] + 1
    upgrade = next((r for r in cfg.dicts('CampsiteBuildingUpgrade')
                    if r['m_BuildingID'] == bid and r['m_Level'] == target), None)
    require(upgrade, 8174)
    require(state()['level'] >= upgrade['m_NeedCampsiteLevel'], 8186)
    require(all(level(i) >= n for i, n in pairs(upgrade['m_FrontBuildingLevel'])), 8174)
    if bid == 105:
        settle_mine()
    change_items(ctx, pairs(upgrade['m_NeedItem']), spend=True)
    row['end'] = now() + int(upgrade['m_Time'])
    publish(ctx, bid)
    return {'stBase': base(row)}


def h_complete(ctx):
    bid = number(ctx, 0)
    return complete_building(ctx, bid)


def complete_building(ctx, bid):
    row = building(bid)
    require(row['end'] > 0, 8173)
    require(row['end'] <= now(), 8172)
    if bid == 105:
        settle_mine()
        row.update(mine_at=now(), harvest_at=now(), mine_seconds=0)
        row.setdefault('generated', {})
    row.update(level=row['level'] + 1, end=0)
    if bid == 103:
        refresh_harbor_day(row, ctx)
    publish(ctx, bid)
    return {}


def h_prosperity(ctx):
    require(unlocked(), 8185)
    target = state()['level'] + 1
    row = cfg.by_key('CampsiteLevel', 'm_CampsiteLevel').get(target)
    require(row, 8186)
    active = quests()
    require(active and all(quest_conditions(q) and all(c['ok'] for c in quest_conditions(q)) for q in active), 8186)
    change_items(ctx, pairs(row['m_NeedItem']), spend=True)
    state()['completed_quests'] = sorted(set(state()['completed_quests']) | set(active))
    state()['level'] = target
    change_items(ctx, pairs(row['m_Reward']))
    publish(ctx)
    return {}


def acceleration_diamonds(remaining):
    unit, seconds = [int(v) for v in common('vCampsiteDiamondBoost').split(';') if v]
    # Match the installed native popup's division/remainder then final ceil.
    numerator = (remaining + (seconds if remaining % seconds else 0)) * unit
    return (numerator + seconds - 1) // seconds


def h_accelerate(ctx):
    bid = number(ctx, 1)
    kind = number(ctx, 0)
    require(kind in (1, 4), 8171)
    require(number(ctx, 2) == 0, 8171)
    voyage = kind == 4
    require(not voyage or bid == 103, 8171)
    row = building(bid, built=voyage)
    timer = 'iCompleteTime' if voyage else 'end'
    timestamp = now()
    end = int(row.get(timer) or 0)
    remaining = end - timestamp
    require(end > 0 and remaining > 0, 8180 if voyage else 8173)
    require(not voyage or row.get('iVoyageIndex', 0) > 0, 8180)
    container = next((f for f in request_fields(ctx) if f.tag == 3), None)
    costs, reduction = [], 0
    if container is not None:
        require(container.typ == T_VEC)
        count, entries = container.value
        require(count == len(entries) and count <= 100)
        items = cfg.by_key('Item', 'm_ItemId')
        for entry in entries:
            require(entry.typ == T_SBEG)
            fields = {f.tag: int(f.value) for f in entry.value if f.typ == T_POS}
            iid, num = fields.get(0, 0), fields.get(1, 0)
            config = items.get(iid, {})
            require(config.get('m_ItemType') == 50 and 0 < num <= 1000)
            seconds = int(config.get('m_ItemParam1') or 0)
            require(seconds > 0)
            costs.append((iid, num))
            reduction += seconds * num
    if costs:
        change_items(ctx, costs, spend=True)
    else:
        change_items(ctx, [(4, acceleration_diamonds(remaining))], spend=True)
        reduction = remaining
    row[timer] = max(timestamp, end - reduction)
    # A completed voyage remains claimable; it must not upgrade the harbor
    # or clear its area/level snapshot before HarborReward is requested.
    if not voyage and row[timer] <= timestamp:
        return complete_building(ctx, bid)
    publish(ctx, bid)
    return {}


def mine_config():
    return next((r for r in cfg.dicts('CampsiteGoldMine')
                 if r['m_Level'] == level(105)), {})


def settle_mine():
    row = state()['buildings'].get('105', {})
    if not row.get('level'):
        return
    config = mine_config()
    interval = int(config.get('m_RandomOutPut') or 60)
    start = int(row.setdefault('mine_at', now()))
    maximum = int(config['m_MaxTime'])
    used = int(row.get('mine_seconds', 0))
    elapsed = min(max(0, now() - start), max(0, maximum - used))
    count = elapsed // interval
    pool = [tuple(map(int, part.split(','))) for part in config['m_RandomPool'].split(';') if part]
    generated = row.setdefault('generated', {})
    if count:
        for iid, amount, _weight in random.choices(pool, weights=[r[2] for r in pool], k=count):
            generated[str(iid)] = generated.get(str(iid), 0) + amount
        row['mine_at'] = start + count * interval
        row['mine_seconds'] = used + count * interval
    cycle_start = int(row.setdefault('harvest_at', start))
    row['resources'] = [numeric({'iGridIndex': 1, 'iResourceId': 0,
        'iStartTime': cycle_start, 'iEndTime': cycle_start + maximum,
        'iLastHarvestTime': cycle_start, 'iHarvestedTimes': 0,
        'iTotalHarvestTimes': maximum // interval,
        'iPerTimeHarvestNum': 1, 'iHarvestIntervalTime': interval, 'iProductId': 0})]


def h_mine(ctx):
    row = building(105, built=True)
    settle_mine()
    if ctx['op'] == 22023:
        rewards = [(int(i), n) for i, n in row.get('generated', {}).items() if n > 0]
        require(rewards, 8179)
        change_items(ctx, rewards)
        credit(105, rewards)
        row['generated'] = {}
        row.update(mine_at=now(), harvest_at=now(), mine_seconds=0)
    publish(ctx, 105)
    return {}


def refresh_harbor_day(row, ctx):
    day = now() // 86400
    if row.get('day') != day:
        row.update(day=day, iBoughtTimesToday=0)
        config = cfg.by_key('CampsiteHarborLevel', 'm_Level')[row['level']]
        ticket = int(common('iVoyageTicket'))
        count = max(0, int(config['m_DailyCount']) - gamedata.item_count(ticket))
        if count:
            change_items(ctx, [(ticket, count)])


def h_voyage(ctx):
    row = building(103, built=True)
    refresh_harbor_day(row, ctx)
    require(not row.get('iCompleteTime'), 8180)
    area = cfg.by_key('CampsiteHarbor', 'm_AreaID').get(number(ctx, 0))
    require(area and row['level'] >= area['m_BuildingLevel'], 8185)
    config = cfg.by_key('CampsiteHarborLevel', 'm_Level')[row['level']]
    require(number(ctx, 1) in (0, 1))
    change_items(ctx, [(int(common('iVoyageTicket')), 1)], spend=True)
    row.update(iVoyageIndex=area['m_AreaID'], iVoyageTime=config['m_Time'],
        iCompleteTime=now() + config['m_Time'], iVoyageTempLevel=row['level'])
    publish(ctx, 103)
    return {}


def h_harbor_reward(ctx):
    row = building(103, built=True)
    require(row.get('iCompleteTime') and row['iCompleteTime'] <= now(), 8180)
    area = cfg.by_key('CampsiteHarbor', 'm_AreaID')[row['iVoyageIndex']]
    config = cfg.by_key('CampsiteHarborLevel', 'm_Level')[row['iVoyageTempLevel']]
    rewards = [(i, n * config['m_Percent'] // 10000) for i, n in pairs(area['m_Product'])]
    total = row.get('iTotalVoyageTimes', 0) + 1
    streaks = row.setdefault('rare_streaks', {})
    key = str(area['m_AreaID'])
    streak = int(streaks.get(key, 0)) + 1
    if streak >= int(area['m_RareEnsureCount']) or random.randrange(10000) < area['m_RareItemOdds']:
        rewards.append((area['m_RareItem'], 1))
        streak = 0
    streaks[key] = streak
    change_items(ctx, rewards)
    credit(103, rewards)
    row.update(iCompleteTime=0, iVoyageIndex=0, iVoyageTime=0, iTotalVoyageTimes=total)
    publish(ctx, 103)
    # HarborReward_SC is empty; the native client opens its reward form via 20178.
    ctx.setdefault('camp_pushes', []).append((20178, proto2.enc_wrap(20178, {
        'iTipsType': 1,
        'vCmdReward': [{'iID': iid, 'iNum': num} for iid, num in rewards],
    }), 'Camp harbor reward display'))
    return {}


def h_ticket(ctx):
    row = building(103, built=True)
    refresh_harbor_day(row, ctx)
    costs = pairs(common('vVoyageTicketCost'))
    bought = row.get('iBoughtTimesToday', 0)
    require(0 <= bought < len(costs), 8189)
    change_items(ctx, [costs[bought]], spend=True)
    change_items(ctx, [(int(common('iVoyageTicket')), 1)])
    row['iBoughtTimesToday'] = bought + 1
    publish(ctx, 103)
    return {}


def h_cook(ctx):
    building(102, built=True)
    dish, count = number(ctx, 0), number(ctx, 1)
    row = cfg.by_key('CampsiteDishInfo', 'm_DishID').get(dish)
    require(row and 0 < count <= 1000)
    require(all(level(i) >= n for i, n in pairs(row['m_BelongBuilding'])), 8185)
    import cfg469
    rewards = {}
    for iid, amount in pairs(row['m_Output']):
        if cfg469.item(iid):
            rewards[iid] = rewards.get(iid, 0) + amount * count
            continue
        choices = cfg469.drop_group_item_choices(iid)
        require(choices, 8191)
        # Rainbow jelly produces a configured random reward, not a bag item
        # whose ID is the DropGroup itself. Resolve before spending ingredients.
        for _ in range(amount * count):
            item, quantity, _weight = random.choices(choices, weights=[r[2] for r in choices], k=1)[0]
            require(cfg469.item(item) and quantity > 0, 8191)
            rewards[item] = rewards.get(item, 0) + quantity
    change_items(ctx, [(i, n * count) for i, n in pairs(row['m_NeedItem'])], spend=True)
    change_items(ctx, sorted(rewards.items()))
    credit(102, [(dish, count)])
    publish(ctx, 102)
    # The native cook response consumes this reward cache immediately.
    ctx.setdefault('camp_pushes', []).append((20178, proto2.enc_wrap(20178, {
        'iTipsType': 6,
        'vCmdReward': [{'iID': iid, 'iNum': num} for iid, num in sorted(rewards.items())],
    }), 'Camp cooking reward cache'))
    return {}


def weighted(values):
    return random.choices([i for i, _ in values], weights=[w for _, w in values], k=1)[0]


def make_order(row):
    config = next(r for r in cfg.dicts('CampsiteOrderLevel') if r['m_Level'] == row['level'])
    quality = weighted(pairs(config['m_Qulity']))
    q = cfg.by_key('CampsiteOrderQuality', 'm_Quality')[quality]
    count = weighted(pairs(q['m_NeedNum']))
    pool = [r for r in cfg.dicts('CampsiteOrderItem') if r['m_BuildingLevel'] == row['level']]
    picks = random.sample(pool, min(count, len(pool)))
    costs = []
    for r in picks:
        low, high = map(int, r['m_Num'].rstrip(';').split('/'))
        costs.append((r['m_Item'], random.randint(low, high) * (10000 + q['m_ItemNumAdd']) // 10000))
    values = cfg.by_key('CampsiteExchangeValue', 'm_ItemID')
    value = sum(values[i]['m_ExchangeValue'] * n for i, n in costs)
    reward = value * (10000 + q['m_RewardAdd']) // 10000
    return dict(numeric({'iQuality': quality, 'iNeedTime': int(common('iCampsiteOrderTimeRequest')),
        'iCompleteTime': 0, 'iNameIdx': random.randint(1, 5), 'bReward': 0}),
        vCost=item_rows(costs), vReward=item_rows([(1, reward)]))


def ensure_exchange(row):
    slots = sum(1 for r in cfg.dicts('CampsiteProduceLine')
                if r['m_BuildingID'] == 104 and r['m_Order'] < 100
                and not r['m_UnlockCost']
                and all(level(i) >= n for i, n in pairs(r['m_BuildingLevel'])))
    row.setdefault('orders', [])
    if row.get('order_reset', 0) <= now():
        current = datetime.datetime.fromtimestamp(now())
        next_week = (current + datetime.timedelta(days=7-current.weekday())).replace(
            hour=0, minute=0, second=0, microsecond=0)
        row.update(orders=[], order_reset=int(next_week.timestamp()), order_at=now())
    while len(row['orders']) < slots:
        row['orders'].append(make_order(row))
        row['order_at'] = now()
    row['slots'] = len(row['orders'])
    row['shop_end'] = row['order_reset']


def raw_number(value):
    return int(value.get('value') if proto2._is_force(value) else value)


def h_exchange(ctx):
    row = building(104, built=True)
    ensure_exchange(row)
    op = ctx['op']
    if op == 22029:
        publish(ctx, 104)
        return {}
    index = number(ctx, 0)
    require(1 <= index <= len(row['orders']), 8182)
    order = row['orders'][index - 1]
    # Wire-only forced zeros are stripped before state is persisted by _guard.
    done = raw_number(order.get('iCompleteTime', 0))
    if op == 22025:
        require(not done, 8183)
        idx = number(ctx, 1)
        require(0 <= idx <= len(order['vCost']), 8193)
        submitted = order.setdefault('submitted', [])
        indices = list(range(1, len(order['vCost']) + 1)) if idx == 0 else [idx]
        indices = [i for i in indices if i not in submitted] if idx == 0 else indices
        require(indices and all(i not in submitted for i in indices), 8192)
        change_items(ctx, [(order['vCost'][i-1]['iID'], order['vCost'][i-1]['iNum']) for i in indices], spend=True)
        submitted.extend(indices)
        for i in indices:
            order['vCost'][i-1]['iParam'] = 1
        if len(submitted) == len(order['vCost']):
            order['iCompleteTime'] = now() + raw_number(order['iNeedTime'])
            change_items(ctx, [(r['iID'], r['iNum']) for r in order['vReward']])
            credit(104, quality=raw_number(order['iQuality']))
            order['bReward'] = 1
    else:
        require(False, 8183)
    publish(ctx, 104)
    return {}


def h_shop_buy(ctx):
    # The installed native exchange form is orders-only.  Do not acknowledge
    # legacy shop/grid requests or charge an unverified currency for them.
    require(False, 8188)


def request_fields(ctx):
    fs, _ = parse_struct(ctx.get('cs') or b'\x70\x80')
    if len(fs) == 1 and fs[0].typ == T_SBEG:
        fs = fs[0].value
    return fs


def number(ctx, tag):
    return next((int(f.value) for f in request_fields(ctx) if f.tag == tag and f.typ == T_POS), 0)


def clean(value):
    if proto2._is_force(value):
        return clean(value['value'])
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()}
    if isinstance(value, list):
        return [clean(v) for v in value]
    return value


def _guard(fn):
    @functools.wraps(fn)
    def run(ctx):
        with gamedata._lock:
            snapshot, context = copy.deepcopy(gamedata.doc()), copy.deepcopy(ctx)
            try:
                result = fn(ctx)
                response = proto2.enc_wrap(ctx['op'] + 1, wire(result))
                gamedata.doc()['camp_building'] = clean(state())
                gamedata.flush()
                return response, 'Camp building saved'
            except Exception as exc:
                gamedata.doc().clear()
                gamedata.doc().update(snapshot)
                ctx.clear()
                ctx.update(context)
                ctx['response_code'] = exc.code if isinstance(exc, CampError) else 8191
                return proto2.enc_wrap(ctx['op'] + 1, {}), 'Camp building rejected: %s' % exc
    return run


def pushes(op, ctx):
    return ctx.pop('camp_pushes', [])


HANDLERS = {op: _guard(fn) for op, fn in {
    22001: h_unlock, 22003: h_init, 22005: h_prosperity,
    22007: h_begin, 22009: h_complete, 22019: h_cook,
    22021: h_mine, 22023: h_mine, 22025: h_exchange, 22027: h_exchange,
    22029: h_exchange, 22031: h_shop_buy, 22033: h_voyage, 22035: h_harbor_reward,
    22011: h_accelerate, 22037: h_shop_buy, 22039: h_shop_buy, 22041: h_ticket,
}.items()}
