"""Official level funds: native activity 52, permanent purchase and claim state."""
import copy
import json
from pathlib import Path

import builders
import gamedata
import proto2
from sdp import T_POS

CONFIG = json.loads(Path(__file__).with_name('growth_fund_config.json').read_text(encoding='ascii'))
FUNDS = {f['record']['iActivityId']: f for f in CONFIG['funds']}
PRODUCTS = {f['product']: f for f in FUNDS.values()}


def register():
    # Definition from the shipped, stripped ProtoActGrowthFund Lua chunk.
    proto2.ST().setdefault('CmdActGrowthFund_Status', [
        {'name': 'bUnlock', 'tag': 0, 'tc': '1'},
        {'name': 'vPayReward', 'tag': 1, 'tc': 'vec:8'},
        {'name': 'vFreeReward', 'tag': 2, 'tc': 'vec:8'},
        {'name': 'iLastLoginTime', 'tag': 3, 'tc': '8'},
        {'name': 'iTotalLoginTimes', 'tag': 4, 'tc': '8'},
    ])


def paid(fund):
    # Status serialization must not initialize/migrate the general shop store.
    shop = gamedata.doc().get('shop') or {}
    purchase = (shop.get('buy') or {}).get(str(fund['product'])) or {}
    return purchase.get('key') == 'e' and int(purchase.get('n') or 0) > 0


def status(fund):
    register()
    row = gamedata.doc().get('growth_funds', {}).get(str(fund['record']['iActivityId']), {})
    return b'\x70' + proto2.enc_struct('CmdActGrowthFund_Status', {
        'bUnlock': int(paid(fund)), 'vPayReward': sorted(row.get('paid', [])),
        'vFreeReward': sorted(row.get('free', []))}) + b'\x80'


def activity_records():
    return [dict(f['record'], sStatusDataSdp=status(f)) for f in FUNDS.values()]


def status_records():
    return [{'iActivityId': aid, 'iActivityType': 52, 'sStatusDataSdp': status(f)}
            for aid, f in FUNDS.items()]


def purchase_level(product_id):
    f = PRODUCTS.get(int(product_id))
    return int(f['record'].get('iMinLevel', 1)) if f else 1


def _claim(aid, track=None, target=None):
    import shop_sys
    import union_state
    fund = FUNDS.get(aid)
    if not fund:
        return {'ok': False, 'reason': 'unknown fund'}
    level = union_state.my_level()
    if level < fund['record'].get('iMinLevel', 1):
        return {'ok': False, 'reason': 'level locked'}
    unlocked = paid(fund)
    existing = gamedata.doc().get('growth_funds', {}).get(str(aid), {})
    selections = []
    for kind, key in (('free', 'mFreeReward'), ('paid', 'mLevelReward')):
        if track and kind != track:
            continue
        if kind == 'paid' and not unlocked:
            continue
        claimed = set(existing.get(kind, []))
        for milestone, rewards in fund['common'][key].items():
            milestone = int(milestone)
            if milestone <= level and milestone not in claimed and (target is None or milestone == target):
                selections.append((kind, milestone, rewards['item']))
    if not selections:
        return {'ok': False, 'reason': 'no eligible unclaimed reward'}
    snapshot = copy.deepcopy(gamedata.doc())
    rewards = []
    try:
        row = gamedata.doc().setdefault('growth_funds', {}).setdefault(str(aid), {'free': [], 'paid': []})
        for kind, milestone, items in selections:
            for iid, count, _param in items:
                shop_sys.grant(iid, count)
                rewards.append((iid, count))
            row[kind].append(milestone)
        gamedata.flush()
    except Exception as exc:
        current = gamedata.doc()
        current.clear()
        current.update(snapshot)
        gamedata.state.mark_dirty()
        try:
            gamedata.flush()
        except Exception:
            pass
        return {'ok': False, 'reason': 'claim rolled back: ' + str(exc)}
    return {'ok': True, 'rewards': rewards, 'activity': aid}


def handle(ctx):
    import shop_official as O
    fields = O._top(ctx.get('cs') or b'\x70\x80')
    values = {f.tag: int(f.value) for f in fields if f.typ == T_POS}
    aid = values.get(0, 0)
    op = int(ctx['op'])
    track = {51651: 'paid', 51653: 'free'}.get(op)
    target = values.get(1, 0) if track else None
    with gamedata._lock:
        result = _claim(aid, track, target)
    if not result['ok']:
        ctx['response_code'] = 1
        return proto2.enc_wrap(op+1, {}), 'GrowthFund(rejected: %s)' % result['reason']
    ctx['growth_fund_push'] = result
    return proto2.enc_wrap(op+1, {'vReward': [builders.item(i, n) for i, n in result['rewards']]}), 'GrowthFund(claimed)'


def pushes(op, ctx):
    out = []
    claim = ctx.pop('growth_fund_push', None)
    fund = FUNDS.get(claim['activity']) if claim else None
    # The purchase record is the entitlement, so reconnects need no migration.
    box = ctx.get('shop_push') or {}
    if int(op) == 11755 and not box.get('skip'):
        fund = PRODUCTS.get(int(box.get('productId') or 0)) or fund
    if claim:
        out.extend(builders.reward_pushes(claim['rewards']))
    if fund:
        out.append((20019, proto2.enc_wrap(20019, {
            'iActivityId': fund['record']['iActivityId'], 'sStatusDataSdp': status(fund)}),
            'Push_Activity_Status(GrowthFund)'))
    return out


HANDLERS = {51651: handle, 51653: handle, 51655: handle}
