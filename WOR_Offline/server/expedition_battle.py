"""Native tablet battle instances, energy and deferred wave settlements."""
import copy
from functools import lru_cache

import builders
import expedition_slabs as slabs
import gamedata
import proto2
import union_state as us


def legacy():
    import gallery_bossrush
    return gallery_bossrush


def state():
    e = legacy().expedition()
    e.setdefault('fights', {})
    return e


EXPEDITION_PERIOD_SECONDS = 4 * 24 * 60 * 60
EXPEDITION_PERIOD_LIMIT = 200


def _period_start(now):
    """Return the UTC midnight beginning the active four-day trial window."""
    return int(now) // EXPEDITION_PERIOD_SECONDS * EXPEDITION_PERIOD_SECONDS


def reset_period(now=None):
    """Align the tablet counter to the active four-day, 200-run period.

    ``limitPeriodStart`` deliberately distinguishes the new calendar from the
    former calendar-month counter.  A save created before this change has no
    marker, so it is migrated once and receives a fresh four-day allowance
    rather than remaining blocked by an old month-level count.
    """
    e = state()
    now = us.now() if now is None else int(now)
    start = _period_start(now)
    if int(e.get('limitPeriodStart') or -1) != start:
        e['challengeTimes'] = 0
        e['limitPeriodStart'] = start
        e['nextReset'] = start + EXPEDITION_PERIOD_SECONDS
        us.mark()
    elif int(e.get('nextReset') or 0) != start + EXPEDITION_PERIOD_SECONDS:
        # Repair older or manually edited state without spending a reset.
        e['nextReset'] = start + EXPEDITION_PERIOD_SECONDS
        us.mark()
    return e


def reset_month():
    """Compatibility alias for older callers; the trial now resets every 4 days."""
    return reset_period()


@lru_cache(None)
def stage_ids():
    return frozenset(int(r['m_StageID']) for r in slabs.containers().values())


def denial(stage, uid, scene=0):
    import feature_gates
    row = state()['keys'].get(str(uid))
    if not row:
        return 'tablet not owned'
    cfg = slabs.containers().get(int(row.get('itemId') or 0))
    if not cfg or int(cfg['m_StageID']) != stage:
        return 'tablet stage mismatch'
    if int(cfg.get('m_Kind') or 0) == 3:
        return 'seasonal tablet requires its event settlement'
    # The native altar owns these keys. Six different tablet stages are not
    # a tutorial prerequisite for an already earned key.
    if not feature_gates.expedition_entry_open():
        return 'campaign N7-9 required'
    if scene not in (0, 1) or (scene and not legacy().key_level_base(cfg['m_Kind'], cfg['m_Level'])['autoFight']):
        return 'tablet does not support this battle mode'
    if int(reset_period()['challengeTimes']) >= EXPEDITION_PERIOD_LIMIT:
        return 'four-day tablet limit reached'
    if int(row.get('used') or 0) >= legacy().key_durability(row['itemId']):
        return 'tablet energy exhausted'
    if row.get('pending') and row['pending'].get('waves'):
        return 'settle or abandon the previous rewards first'
    return None


def wire_map(mapping):
    return {int(k): copy.deepcopy(v) for k, v in (mapping or {}).items()}


def update(ctx, uid):
    row = state()['keys'].get(str(uid))
    if row:
        ctx.setdefault('union_service_push', []).append((20246, proto2.enc_wrap(20246, {
            'vExpeditionKeyList': [legacy().expedition_key_row(uid, row)]}), 'Tablet instance update'))


def start(ctx, info, uid):
    row = state()['keys'][str(uid)]
    slabs.repair(row)
    fights = state()['fights']
    fid = str(info['iFightUid'])
    if fid in fights:
        previous = fights[fid]
        if previous['key'] != uid or previous['stage'] != info['iStageId']:
            raise ValueError('tablet fight UID collision')
    else:
        reason = denial(info['iStageId'], uid, info.get('iFightSceneType', 0))
        if reason:
            return reason
        # A completed attempt with no earned chest has nothing to settle.
        # Preserve used energy; only clear the empty receipt on valid re-entry.
        if row.get('pending') and not row['pending'].get('waves'):
            row.pop('pending', None)
            row['lastTimeReward'] = []
            row['percent'] = 0
        row['used'] = int(row.get('used') or 0) + 1
        row['activeFight'] = int(fid)
        fights[fid] = {'key': uid, 'stage': info['iStageId'], 'scene': info.get('iFightSceneType', 0),
                       'waveReward': copy.deepcopy(row['waveReward']),
                       'monsterSpecialReward': copy.deepcopy(row.get('monsterSpecialReward') or {}),
                       'monsterCaps': {str(k): v for k, v in slabs.monster_counts(row).items()}}
        # Retain live reservations and recent results for duplicate packets.
        for old in list(fights)[:-128]:
            if fights[old].get('result'):
                del fights[old]
        us.mark()
    info.update(uiExpeditionKeyId=uid, uiExpeditionKeyItemId=int(row['itemId']),
                vDifficultyEntryId=list(row['difficultyIds']),
                mWaveReward=wire_map(row['waveReward']),
                mMonsterSpecialReward=wire_map(row.get('monsterSpecialReward')))
    # GameSimulation applies Difficulty entries itself. Sending their extension
    # groups a second time would apply some modifiers twice.
    update(ctx, uid)
    return None


def merge(pairs):
    totals = {}
    for iid, num in pairs:
        if int(iid) > 0 and int(num) > 0:
            totals[int(iid)] = totals.get(int(iid), 0) + int(num)
    return [{'iID': i, 'iNum': n} for i, n in sorted(totals.items())]


def open_chest(iid, count):
    import item_handlers
    plan = item_handlers.plan_use(iid, count)
    rewards = list(plan.get('drops') or []) + list(plan.get('effects') or [])
    if not plan.get('ok') or plan.get('instance_rewards') or plan.get('heroes') or not rewards:
        # A valid unopened box is preferable to inventing its contents.
        rewards = [(iid, count)]
    return merge(rewards)


def finish(ctx):
    with gamedata._lock:
        return _finish(ctx)


def _finish(ctx):
    import handlers
    top = handlers._top(ctx.get('cs'))
    payload = handlers._field(top, 1)
    from sdp import T_SBEG
    fields = payload.value if payload is not None and payload.typ == T_SBEG else []
    stage, uid = handlers._int(fields, 0), handlers._int(fields, 8)
    fight = state()['fights'].get(str(uid))
    if not fight or fight['stage'] != stage:
        ctx['response_code'] = 1200
        return proto2.enc_wrap(10606, {}), 'Tablet finish rejected: unknown fight'
    score = handlers._int(fields, 1)
    wave = handlers._int(fields, 37)
    percent = handlers._int(fields, 39)
    scene = handlers._int(top, 2)
    max_wave = max(slabs.stage_waves().get(stage, ()), default=0) + 1
    killed_field = handlers._field(fields, 18)
    from sdp import T_VEC
    killed = {}
    if killed_field is not None and killed_field.typ == T_VEC:
        for r in killed_field.value[1]:
            if r.typ == T_SBEG:
                mid, count = handlers._int(r.value, 0), handlers._int(r.value, 1)
                killed[mid] = killed.get(mid, 0) + count
    signature = [score, wave, percent, sorted([int(k), int(v)] for k, v in killed.items())]
    if not (0 <= score <= 3 and 0 <= wave <= max_wave and 0 <= percent <= 10000
            and scene == fight['scene']):
        ctx['response_code'] = 1200
        return proto2.enc_wrap(10606, {}), 'Tablet finish rejected: invalid progress'
    if 'result' in fight:
        if fight['result'] != signature:
            ctx['response_code'] = 1200
            return proto2.enc_wrap(10606, {}), 'Tablet finish rejected: changed duplicate'
        return proto2.enc_wrap(10606, fight['response']), 'Tablet finish duplicate'
    row = state()['keys'].get(str(fight['key']))
    if not row or row.get('activeFight') != uid:
        ctx['response_code'] = 1200
        return proto2.enc_wrap(10606, {}), 'Tablet finish rejected: superseded fight'
    source_pairs = [(r['iID'], r['iNum']) for w, rows in fight['waveReward'].items()
                    if int(w) <= wave for r in rows]
    for mid, rows in fight.get('monsterSpecialReward', {}).items():
        count = min(killed.get(int(mid), 0), int(fight.get('monsterCaps', {}).get(int(mid),
                                               fight.get('monsterCaps', {}).get(str(mid), 0))))
        source_pairs.extend((r['iID'], r['iNum'] * count) for r in rows if count > 0)
    sources = merge(source_pairs)
    opened = [{'stSource': r, 'vReward': open_chest(r['iID'], r['iNum'])} for r in sources]
    row['percent'] = percent
    row['lastTimeReward'] = sources
    row['pending'] = {'fight': uid, 'waves': opened}
    row.pop('activeFight', None)
    fight['result'] = signature
    response = {'stSC': {'iStageId': stage, 'iScore': score, 'vWaveReward': opened,
                         'uiPassWave': wave, 'vDifficultyEntryId': row['difficultyIds']},
                'iFightSceneType': scene}
    fight['response'] = copy.deepcopy(response)
    ctx['finish'] = {'stage': stage, 'score': score, 'win': score > 0,
                     'first3': False, 'first_clear': False, 'exp': [], 'reward': [],
                     'coin': 0, 'cmd_exp': 0, 'scene': scene}
    if score > 0:
        gamedata.set_stage_score(stage, score)
        handlers._save_finish_auto_challenge(ctx, stage, scene,
                                            handlers._parse_finish_auto_data(ctx.get('cs') or b''))
    update(ctx, fight['key'])
    us.mark()
    gamedata.flush()
    return proto2.enc_wrap(10606, response), 'Tablet finish(key=%d wave=%d progress=%d)' % (
        fight['key'], wave, percent)


def draw(uid, give_up=False, ctx=None):
    with gamedata._lock:
        return _draw(uid, give_up, ctx)


def _draw(uid, give_up=False, ctx=None):
    e = reset_period()
    row = e['keys'].get(str(uid))
    if not row or not row.get('pending'):
        return {'ok': False, 'reason': 'no pending tablet battle', 'rewards': []}
    keep = give_up and int(row.get('used') or 0) < legacy().key_durability(row['itemId'])
    if not keep and int(e['challengeTimes']) >= EXPEDITION_PERIOD_LIMIT:
        return {'ok': False, 'reason': 'four-day tablet limit reached', 'rewards': []}
    waves = copy.deepcopy(row['pending']['waves']) if not give_up else []
    rewards = merge((r['iID'], r['iNum']) for w in waves for r in w['vReward'])
    for r in rewards:
        gamedata.add_item(r['iID'], r['iNum'])
    removed = []
    if keep:
        row.pop('pending', None)
        row['lastTimeReward'] = []
        row['percent'] = 0
    else:
        e['keys'].pop(str(uid))
        e['challengeTimes'] = int(e['challengeTimes']) + 1
        removed = [int(uid)]
    if ctx is not None:
        ctx.setdefault('union_service_push', []).extend(builders.reward_pushes(
            [(r['iID'], r['iNum']) for r in rewards]))
    us.mark()
    return {'ok': True, 'rewards': [(r['iID'], r['iNum']) for r in rewards],
            'waveRewards': waves, 'removed': removed, 'giveUp': bool(give_up), 'keyUid': uid}
