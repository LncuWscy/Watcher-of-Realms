"""Native ActivityType 79 passes, with isolated calendar-month seasons."""
import copy
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import json
from pathlib import Path
import time

import actserv
import gamedata
import proto2

HERE = Path(__file__).parent
CONFIG = json.loads((HERE / 'battle_pass_schedule.json').read_text(encoding='utf-8'))
CATALOG = json.loads((HERE / 'battle_pass_catalog.json').read_text(encoding='utf-8'))
DEFS = json.loads((HERE / 'battle_pass_defs.json').read_text(encoding='utf-8'))
SPECS = {r['id']: r for r in CATALOG['catalog']}
TZ = timezone(timedelta(hours=8))
QUEST_TYPES = {'main': 120, 'equipment': 410, 'comeback': 121}
EXP_ITEMS = {'main': 35, 'equipment': 76, 'comeback': 43}
QUEST_FIELDS = {'vDailyQuests': 'd', 'vSevenDayQuests': 'w', 'vChanllengeQuests': 'm'}


def validate():
    import questcfg
    assert CONFIG['timezone'] == 'Asia/Shanghai' and 0 <= CONFIG['reset_hour'] < 24
    assert set(CONFIG['tracks']) <= {'main', 'equipment'}
    used, quests = set(), set()
    for kind, ids in CONFIG['tracks'].items():
        assert ids and len(ids) == len(set(ids))
        for aid in ids:
            spec = SPECS[aid]
            common = spec['common']
            actual = ('comeback' if common.get('bIsComebackAct') else
                      'equipment' if common.get('bIsEquipmentAct') else 'main')
            assert aid not in used and actual == kind == spec['kind']
            assert spec['region'] == CATALOG['region'] == 'global'
            used.add(aid)
            levels = common['mLevelCfg']
            assert sorted(map(int, levels)) == list(range(1, len(levels) + 1))
            assert all(r['iExp'] > 0 for r in levels.values())
            assert not common.get('vDailyRandomQuests') and not common.get('vSevenRandomQuests'), 'Unimplemented random quest contract'
            for field in QUEST_FIELDS:
                for qid in common.get(field, []):
                    q = questcfg.quest(qid)
                    assert q and q['m_QuestType'] == QUEST_TYPES[kind]
                    assert all(iid == EXP_ITEMS[kind] for iid, _, _ in questcfg.rewards(qid))
                    quests.add(qid)
    assert CONFIG['history_limit'] > 0


validate()


def register():
    proto2.ST().update(DEFS)


def month_window(now=None):
    now = int(time.time() if now is None else now)
    local = datetime.fromtimestamp(now, TZ) - timedelta(hours=CONFIG['reset_hour'])
    index = local.year * 12 + local.month - 1
    begin = datetime(local.year, local.month, 1, CONFIG['reset_hour'], tzinfo=TZ)
    year, month = divmod(index + 1, 12)
    end = datetime(year, month + 1, 1, CONFIG['reset_hour'], tzinfo=TZ)
    return {'key': local.strftime('%Y-%m'), 'index': index,
            'begin': int(begin.timestamp()), 'end': int(end.timestamp())}


def selected(now=None):
    if not CONFIG['enabled']:
        return {}
    window = month_window(now)
    year, month = map(int, CONFIG['anchor_month'].split('-'))
    offset = window['index'] - (year * 12 + month - 1)
    return {kind: SPECS[ids[offset % len(ids)]] for kind, ids in CONFIG['tracks'].items()}


def _period(tag, now=None):
    local = datetime.fromtimestamp(time.time() if now is None else now, TZ) - timedelta(hours=CONFIG['reset_hour'])
    if tag == 'd':
        return local.strftime('%Y-%m-%d')
    if tag == 'w':
        year, week, _ = local.isocalendar()
        return '%04d-W%02d' % (year, week)
    return month_window(now)['key']


def season(kind, now=None):
    spec = selected(now).get(kind)
    if not spec:
        return None
    window = month_window(now)
    store = gamedata.doc().setdefault('battle_pass', {'tracks': {}, 'history': {}})
    old = store['tracks'].get(kind)
    # Never reopen an older season after a wall-clock correction.
    if old and old['month'] > window['key']:
        return None
    if not old or old['month'] != window['key'] or old['activity_id'] != spec['id']:
        if old:
            history = store['history'].setdefault(kind, [])
            history.append(copy.deepcopy(old))
            del history[:-CONFIG['history_limit']]
        old = {'month': window['key'], 'activity_id': spec['id'], 'level': 1, 'exp': 0,
               'premium': 0, 'reward_levels': [0, 0, 0], 'bought_products': [],
               'quests': {}, 'baselines': {}, 'login_days': [], 'initialized_at': int(time.time() if now is None else now)}
        store['tracks'][kind] = old
        gamedata.state.mark_dirty()
    return old


def _quest_info(qid, now=None):
    qid = int(qid)
    for kind, spec in selected(now).items():
        for field, tag in QUEST_FIELDS.items():
            if qid in spec['common'].get(field, []):
                return kind, tag
    return None


def owns_quest(qid):
    import questcfg
    q = questcfg.quest(qid)
    return CONFIG['enabled'] and q and q['m_QuestType'] in (120, 410)


def quest_claimed(qid, now=None):
    info = _quest_info(qid, now)
    if not info:
        return False
    kind, tag = info
    row = season(kind, now)
    return bool(row and row['quests'].get(str(qid)) == _period(tag, now))


def _raw_condition(c, tag, now, row):
    import questengine as Q
    import quest_progress
    import achievement_progress
    cid, params = c['cid'], c['params']
    if cid == 24301:
        return 1, 1, False
    if cid == 25602:
        return len(row['login_days']), int(params[0]), False
    if cid in (1290202, 1290301, 1290302, 1290303):
        return quest_progress.counter_value(12900, params, tag, now), int(params[0]), True
    if cid in (11903001, 11903002, 11903003):
        return Q.counter('stage_clear', [params[0]], tag, now), int(params[1]), True
    if cid == 19003:
        return Q.counter('equip_intensify_lvl', [params[0]], tag, now), 1, True
    if cid in (17401, 17402):
        return quest_progress.counter_value(17400, params, tag, now), int(params[0]), True
    if cid == 23103:
        return quest_progress.counter_value(23100, params, tag, now), int(params[0]), True
    if cid == 24901:
        return achievement_progress._dragon_reward_claims(bool(params[1])), int(params[0]), True
    if cid == 29302:
        return quest_progress.counter_value(29300, params, tag, now), int(params[0]), True
    if cid == 2160201:
        return quest_progress.counter_value(21600, params, tag, now), int(params[1]), True
    if c['kind'] == 'u':
        return 0, max(1, int(c['target'])), False
    if c['kind'] == 's':
        return Q.state_value(c['key'], c['target'], c['filter'], 0, now, params=params), c['target'], False
    if c['key'] == 'achievement_counter':
        value = achievement_progress.counter_value(cid, params, tag, now)
    elif c['key'] == 'road_counter':
        value = quest_progress.counter_value(cid, params, tag, now)
    else:
        value = Q.counter(c['key'], c['filter'], tag, now)
    return value, c['target'], True


def quest_conditions(qid, now=None):
    import questcfg
    info = _quest_info(qid, now)
    if not info:
        return []
    kind, tag = info
    row = season(kind, now)
    if row is None:
        return []
    out = []
    baseline = row['baselines'].setdefault(_period(tag, now), {})
    for index, c in enumerate(questcfg.conds(qid)):
        value, target, cumulative = _raw_condition(c, tag, now, row)
        key = '%d:%d' % (qid, index)
        if cumulative:
            if key not in baseline:
                baseline[key] = int(value)
                gamedata.state.mark_dirty()
            value = max(0, value - baseline[key])
        out.append(dict(c, cur=int(value), target=int(target), ok=value >= target))
    return out


def prepare(now=None):
    for kind, spec in selected(now).items():
        row = season(kind, now)
        if row is None:
            continue
        day = _period('d', now)
        if day not in row['login_days']:
            row['login_days'].append(day)
            gamedata.state.mark_dirty()
        for field in QUEST_FIELDS:
            for qid in spec['common'].get(field, []):
                quest_conditions(qid, now)


def add_exp(kind, amount, now=None):
    row = season(kind, now)
    if row is None or int(amount) <= 0:
        raise ValueError('No current pass season or invalid experience')
    levels = selected(now)[kind]['common']['mLevelCfg']
    row['exp'] += int(amount)
    while True:
        cost = (levels[str(row['level'])]['iExp'] if row['level'] <= len(levels)
                else levels[str(len(levels))]['iExp'] +
                (row['level'] - len(levels)) * selected(now)[kind]['common'].get('iOverLevelAddExp', 0))
        if cost <= 0 or row['exp'] < cost:
            break
        row['exp'] -= cost
        row['level'] += 1
    gamedata.state.mark_dirty()


def claim_quest(qid, now=None):
    import questcfg
    info = _quest_info(qid, now)
    if not info:
        return False, 'inactive_pass_quest', []
    if quest_claimed(qid, now):
        return False, 'already', []
    conditions = quest_conditions(qid, now)
    if not conditions or not all(c['ok'] for c in conditions):
        return False, 'not_done', []
    kind, tag = info
    rewards = questcfg.rewards(qid)
    if any(iid != EXP_ITEMS[kind] for iid, _, _ in rewards):
        raise ValueError('Experience belongs to a different pass track')
    add_exp(kind, sum(num for _, num, _ in rewards), now)
    season(kind, now)['quests'][str(qid)] = _period(tag, now)
    import questengine
    questengine.mark_dirty('pass_claim')
    gamedata.flush()
    return True, 'ok', rewards


def status_record(kind, now=None):
    register()
    spec = selected(now)[kind]
    row = season(kind, now)
    return {'iActivityId': spec['id'], 'iActivityType': 79,
            'sStatusDataSdp': actserv.blob('CmdActPass_Status', {
                'iLevel': row['level'], 'iExp': row['exp'], 'iPlusType': row['premium'],
                'iRewardLevel': row['reward_levels'][0], 'iRewardPlusLevel': row['reward_levels'][1],
                'iRewardSuperPlusLevel': row['reward_levels'][2], 'vBoughtProducts': row['bought_products']})}


def activity_records(now=None):
    register()
    prepare(now)
    window = month_window(now)
    out = []
    for kind, spec in selected(now).items():
        if season(kind, now) is None:
            continue
        record = copy.deepcopy(spec['record'])
        record.update(iBeginTime=window['begin'], iEndTime=window['end'],
                      iShowTimeBegin=window['begin'], iShowTimeEnd=window['end'],
                      iRegDayBegin=0, iRegDayEnd=0, bShowInList=1, bShowTimer=1,
                      iShowActivityControl=1, iMinLevel=1, iMaxLevel=999)
        record['sCommParamSdp'] = actserv.blob('ActCommonCfgPass', spec['common'])
        record['sClientParamSdp'] = actserv.blob('ActClientCfgPass', spec['client'])
        record['sStatusDataSdp'] = status_record(kind, now)['sStatusDataSdp']
        out.append(record)
    return out


def status_records(now=None):
    prepare(now)
    return [status_record(kind, now) for kind in selected(now) if season(kind, now) is not None]


def quest_ids(now=None):
    prepare(now)
    return sorted(qid for spec in selected(now).values() for field in QUEST_FIELDS
                  for qid in spec['common'].get(field, []))


def products(now=None):
    """Expose only the selected regular-pass SKUs, never historical/return SKUs."""
    import shop_official
    definitions = {p['productId']: p for p in shop_official.data()['products']}
    window = month_window(now)
    out = []
    for kind, spec in selected(now).items():
        for tier, pid in enumerate(spec['common']['vProductIds'], 1):
            p = copy.deepcopy(definitions[pid])
            if p['productType'] != 120 or tier not in (1, 2, 3):
                raise ValueError('Invalid pass product definition')
            if not p.get('tokenPrices'):
                raise ValueError('Missing official pass price')
            p.update(passKind=kind, passTier=tier, passActivity=spec['id'],
                     beginTime=window['begin'], endTime=window['end'] - 1)
            out.append(p)
    return out


@lru_cache(maxsize=2)
def _shop_common(blob, begin, end, ids):
    """Rebase selected product dates without changing other shop definitions."""
    import struct
    import sdp
    import shop_official as S
    fields = S._top(blob)
    for type_id, group in S._pairs(fields, 0):
        if type_id.value != 120:
            continue
        for pid, product in S._pairs(S._struct_value(S._field(group.value, 1)), 0):
            if pid.value in ids:
                for tag, value in ((5, begin), (6, end - 1)):
                    field = S._field(product.value, tag)
                    if field is None or field.typ != sdp.T_POS:
                        raise ValueError('Missing native pass product date field')
                    field.value = value

    def encode(field):
        tag, typ, value = field.tag, field.typ, field.value
        header = sdp.w_header(tag, typ)
        if typ in (sdp.T_POS, sdp.T_NEG):
            return header + sdp.w_varint(abs(value))
        if typ in (sdp.T_F32, sdp.T_F64):
            return header + struct.pack('<I' if typ == sdp.T_F32 else '<Q', value)
        if typ == sdp.T_STR:
            return sdp.w_str(tag, value)
        if typ in (sdp.T_VEC, sdp.T_MAP):
            count, items = value
            return header + sdp.w_varint(count) + b''.join(map(encode, items))
        if typ == sdp.T_SBEG:
            return header + b''.join(map(encode, value)) + sdp.w_send()
        raise ValueError('Unsupported shop field type')

    return sdp.w_sbeg(0) + b''.join(map(encode, fields)) + sdp.w_send()


def rebase_shop_record(record, now=None):
    window = month_window(now)
    record = dict(record)
    ids = tuple(p['productId'] for p in products(now))
    record['sCommParamSdp'] = _shop_common(record['sCommParamSdp'], window['begin'], window['end'], ids)
    return record


def product_check(p, num=1, now=None, ignore_money=False):
    import shop_sys
    kind, tier = p['passKind'], p['passTier']
    spec = selected(now).get(kind)
    row = season(kind, now) if spec else None
    code = 'ok'
    if not row or spec['id'] != p['passActivity'] or p['productId'] not in spec['common']['vProductIds']:
        code = 'inactive_pass'
    elif num != 1:
        code = 'bad_num'
    elif p['productId'] in row['bought_products'] or row['premium'] == 2:
        code = 'limit'
    elif (tier == 3 and row['premium'] != 1) or (tier != 3 and row['premium'] != 0):
        code = 'pass_tier_prerequisite'
    costs = [(int(i), int(n)) for i, n, _ in p.get('prices', p['tokenPrices'])]
    if code == 'ok' and not ignore_money and any(shop_sys.balance(i) < n for i, n in costs):
        code = 'no_money'
    return {'ok': code == 'ok', 'code': code, 'msg': code, 'product': p,
            'unit': sum(n for _, n in costs), 'total': sum(n for _, n in costs),
            'costs': costs, 'left': 0 if code == 'limit' else 1}


def purchase(p, num=1, now=None, free=False, strict=True):
    """Shop caller holds the player lock; payment and entitlement are atomic."""
    import shop_sys
    check = product_check(p, num, now, ignore_money=free or not strict)
    if not check['ok']:
        return check
    snapshot = copy.deepcopy(gamedata.doc())
    paid, got, grants = [], [], []
    try:
        for iid, amount in ([] if free else check['costs']):
            if not shop_sys.pay(iid, amount):
                raise ValueError('Pass payment failed')
            paid.append((iid, amount))
        kind = p['passKind']
        row = season(kind, now)
        row['premium'] = 1 if p['passTier'] == 1 else 2
        row['bought_products'].append(p['productId'])
        for iid, amount, _ in p['rewards']:
            if iid == 79:
                continue  # Native pass entitlement, not an inventory item.
            if iid in EXP_ITEMS.values():
                if iid != EXP_ITEMS[kind]:
                    raise ValueError('Product experience belongs to another pass')
                add_exp(kind, amount, now)
                continue
            grant_kind, detail = shop_sys.grant(iid, amount)
            grants.append({'kind': grant_kind, 'itemId': iid, 'num': amount, 'detail': detail})
            got.append((iid, amount))
        gamedata.state.mark_dirty()
        gamedata.flush()
    except Exception as exc:
        gamedata.doc().clear()
        gamedata.doc().update(snapshot)
        gamedata.state.mark_dirty()
        gamedata.flush()
        return {'ok': False, 'code': 'grant_failed', 'msg': str(exc), 'product': p}
    return {'ok': True, 'code': 'ok', 'msg': 'Pass upgraded', 'product': p,
            'num': 1, 'got': got, 'paid': paid, 'grants': grants,
            'bought': 1, 'left': 0, 'free': bool(free), 'cash': False}


def _request(ctx):
    from sdp import T_POS, T_SBEG, parse_struct
    fields, used = parse_struct(ctx.get('cs') or b'\x70\x80')
    if used != len(ctx.get('cs') or b'\x70\x80'):
        raise ValueError('Trailing pass request bytes')
    if len(fields) == 1 and fields[0].typ == T_SBEG:
        fields = fields[0].value
    return {f.tag: int(f.value) for f in fields if f.typ == T_POS}


def _requested_kind(ctx):
    fields = _request(ctx)
    kind = next((k for k, spec in selected().items() if spec['id'] == fields.get(0)), None)
    if not kind or season(kind) is None:
        raise ValueError('Inactive or unrelated pass activity')
    return kind, fields


def h_rewards(ctx):
    import event_activity
    rewards = []
    with gamedata._lock:
        snapshot = copy.deepcopy(gamedata.doc())
        try:
            kind, _ = _requested_kind(ctx)
            row = season(kind)
            common = selected()[kind]['common']
            fields = ('vNormalReward', 'vPlusReward', 'vSuperPlusReward')
            for track, field in enumerate(fields):
                if track and row['premium'] < track:
                    continue
                for level in range(min(row['reward_levels'][track], len(common['mLevelCfg'])) + 1,
                                   min(row['level'], len(common['mLevelCfg'])) + 1):
                    rewards.extend((r['iID'], r['iNum']) for r in common['mLevelCfg'][str(level)].get(field, []))
                if track == 0:
                    extra = max(0, row['level'] - max(len(common['mLevelCfg']), row['reward_levels'][0]))
                    rewards.extend((r['iID'], r['iNum'] * extra) for r in common.get('vOverLevelReward', []) if extra)
                row['reward_levels'][track] = row['level']
            pending = {}
            got = event_activity._grant(pending, rewards) if rewards else []
            gamedata.flush()
            for key in ('event_reward_pushes',):
                ctx.setdefault(key, []).extend(pending.get(key, []))
            if pending.get('equip_push'):
                ctx.setdefault('equip_push', {}).setdefault('update', []).extend(pending['equip_push'].get('update', []))
        except Exception as exc:
            gamedata.doc().clear(); gamedata.doc().update(snapshot)
            gamedata.state.mark_dirty()
            gamedata.flush()
            if not isinstance(exc, ValueError):
                raise
            ctx['response_code'] = 1
            got = []
        return proto2.enc_wrap(53152, {'vReward': got}), 'Pass_GetRewards'


def h_buy_levels(ctx):
    with gamedata._lock:
        snapshot = copy.deepcopy(gamedata.doc())
        try:
            kind, fields = _requested_kind(ctx)
            row = season(kind)
            common = selected()[kind]['common']
            target = fields.get(1, 0)
            count = target - row['level']
            if not row['level'] < target <= len(common['mLevelCfg']):
                raise ValueError('Invalid target level')
            costs = common.get('vLevelCost') or []
            if not costs or any(r['iNum'] <= 0 for r in costs):
                raise ValueError('Missing official level price')
            if any(gamedata.item_count(r['iID']) < r['iNum'] * count for r in costs):
                raise ValueError('Insufficient level currency')
            for cost in costs:
                if not gamedata.spend_item(cost['iID'], cost['iNum'] * count):
                    raise ValueError('Level currency deduction failed')
            row['level'] += count
            import builders
            ctx.setdefault('event_reward_pushes', []).extend(
                builders.reward_pushes([(r['iID'], -r['iNum'] * count) for r in costs]))
            gamedata.flush()
        except Exception as exc:
            gamedata.doc().clear(); gamedata.doc().update(snapshot)
            gamedata.state.mark_dirty()
            gamedata.flush()
            if not isinstance(exc, ValueError):
                raise
            ctx['response_code'] = 1
        return proto2.enc_wrap(53154, {}), 'Pass_BuyLevels'


def pushes(op, ctx):
    out = []
    if op == 10001:
        return out
    # The native lottery/star-up callbacks must finish before optional pass
    # refresh packets are handled.  On the desktop client these two actions
    # already redraw their own state from 10702/10480 plus the hero/material
    # pushes.  Sending the custom pass blob in the same transaction can make
    # the callback abort while parsing the auxiliary payload, leaving its
    # busy spinner active even though the operation succeeded server-side.
    # The next normal activity request refreshes the pass window/status.
    if int(op or 0) in (10701, 10479):
        return out
    # Only the identity/window is needed here, not the full pass configs.
    window = month_window()
    fingerprint = tuple((spec['id'], window['begin'])
                        for kind, spec in selected().items() if season(kind) is not None)
    previous = ctx.get('pass_window')
    changed = previous != fingerprint
    if changed:
        ctx['pass_window'] = fingerprint
        # A partial list must never replace the full activity list (lottery/shop).
        # Initial login already requests 50001. Do not inject another full list
        # while Role_Init is still loading, especially on reconnects.
        if previous is not None and op != 50001:
            import handlers
            body, _ = handlers.h_act_list({})
            out.append((50002, body, 'Pass_CalendarRefresh'))
            import shop_sys
            ids = [p['productId'] for p in products()]
            out.append((20105, proto2.enc_wrap(20105, {
                'vAllFreshProduct': shop_sys.client_rows(product_ids=ids)}), 'Pass_ShopRefresh'))
    statuses = status_records()
    for rec in statuses:
        token = rec['sStatusDataSdp']
        key = 'pass_status_%d' % rec['iActivityId']
        if ctx.get(key) != token or op == 50001:
            ctx[key] = token
            out.append((20019, proto2.enc_wrap(20019, dict(rec, iPushVersion=1)), 'Pass_Status'))
    # Pass aliases can use native task conditions not indexed by the generic
    # engine. Compare the small active set directly, including daily resets.
    import quest_handlers
    import questengine
    import builders
    rows = [questengine.status(qid) for qid in quest_ids()]
    signature = [(r['qid'], questengine._row_signature(r)) for r in rows]
    if ctx.get('pass_quests') != signature:
        ctx['pass_quests'] = signature
        out.append((20140, builders.push_set_quest_list([quest_handlers.quest_row(r) for r in rows]), 'Pass_QuestProgress'))
    return out


HANDLERS = {53151: h_rewards, 53153: h_buy_levels}
