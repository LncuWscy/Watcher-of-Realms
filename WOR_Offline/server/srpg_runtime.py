"""SRPG interactions, victory operations and the expedition reward ledger."""
import copy as copy_module

import builders
import gamedata
import proto2
import srpg_world as W
import union_cfg as C
import union_state as U


def aggregate(pairs):
    totals = {}
    for iid, amount in pairs:
        if int(iid) > 0 and int(amount) > 0:
            totals[int(iid)] = totals.get(int(iid), 0) + int(amount)
    return sorted(totals.items())


def world(copy):
    W.snapshot(copy)
    return U.srpg()['worlds'][str(copy['m_CopyID'])]


def bag(copy):
    value = world(copy)
    if 'pending' not in value:
        ct = str(copy['m_CopyTypeID'])
        value['pending'] = U.srpg().get('copyItem', {}).pop(ct, [])
        value['claimed'] = []
        U.mark()
    return value


def queue(ctx, op, values, label):
    ctx.setdefault('srpg_runtime_push', []).append((op, proto2.enc_wrap(op, values), label))


def queue_bag(ctx, copy):
    ledger = bag(copy)
    queue(ctx, 20203, {'iCopyType': int(copy['m_CopyTypeID']), 'iCopyId': int(copy['m_CopyID']),
                      'vGetItem': proto2.force0([builders.item(i, n) for i, n in ledger['pending']]),
                      'vDrawedItem': proto2.force0([builders.item(i, n) for i, n in ledger['claimed']])},
          'SRPG expedition bag (pending / already claimed)')


def reward_config(event_base):
    mutual = W.mutual(event_base)
    if len(mutual) != 2:
        return 0, {}
    kind, mid = mutual
    table = {1: 'SRPGMutualFight', 2: 'SRPGMutualPickUp', 3: 'SRPGMutualExtensionSelect',
             4: 'SRPGMutualTimeline', 5: 'SRPGMutualTeleportation', 6: 'SRPGMutualPerformance'}.get(kind)
    return kind, C.by_key(table, 'm_ID').get(mid, {}) if table else {}


def queue_delta(ctx, copy, before):
    after = W.snapshot(copy)
    old_actors = {a['iActorUid']: a for a in before['actors']}
    old_events = {e['iEventUid']: e for e in before['events']}
    new_events = {e['iEventUid']: e for e in after['events']}
    for a in after['actors']:
        old = old_actors.get(a['iActorUid'])
        if old and not old.get('iCompleteState') and a.get('iCompleteState'):
            queue(ctx, 20193, {'iActorUid': a['iActorUid']}, 'SRPG completed actor')
    added = [a for a in after['actors'] if a['iActorUid'] not in old_actors]
    if added:
        queue(ctx, 20191, {'vActor': added}, 'SRPG configured follow-up actors')
    added_events = [e for uid, e in new_events.items() if uid not in old_events]
    if added_events:
        queue(ctx, 20189, {'vEvent': added_events}, 'SRPG configured follow-up events')
    removed = [uid for uid in old_events if uid not in new_events]
    if removed:
        queue(ctx, 20190, {'vEventUid': removed}, 'SRPG completed events')


def interact(ctx, uid, option=0, victory=False):
    context = W.event_context(uid)
    if context is None:
        return {'ok': False, 'eventUid': uid, 'items': [], 'reason': 'Event missing, completed or belongs to another selected copy'}
    copy, actor, event, snap = context
    kind, config = reward_config(event['iEventBaseId'])
    if not config:
        return {'ok': False, 'eventUid': uid, 'items': [], 'reason': 'Missing official mutual config'}
    if kind == 1 and not victory:
        # Authorizing a battle must never consume the enemy or grant rewards.
        snap['authorized'] = True
        U.mark()
        return {'ok': True, 'eventUid': uid, 'baseId': event['iEventBaseId'],
                'items': [], 'deferred': True, 'keepEvent': True}
    before = W.snapshot(copy)
    if kind == 5:
        destination = int(config['m_ContainerID'])
        pos = W.position(destination, config['m_DstPosition'])
        if not W.save_position(copy['m_CopyTypeID'], pos):
            return {'ok': False, 'eventUid': uid, 'items': [], 'reason': 'Teleport destination outside current copy'}
        queue(ctx, 20198, {'stPosition': pos}, 'SRPG configured teleport position')
        return {'ok': True, 'eventUid': uid, 'items': [], 'deferred': True, 'keepEvent': True}
    if kind == 3:
        if int(option) not in (snap.get('buffOptions') or []):
            return {'ok': False, 'eventUid': uid, 'items': [], 'reason': 'Buff was not offered'}
        U.srpg().setdefault('copyBuff', {}).setdefault(str(copy['m_CopyTypeID']), {})[str(option)] = 0
    items = C.split_pairs(config.get('m_Rewards') if kind == 2 else config.get('m_FinishReward'))
    ledger = bag(copy)
    ledger['pending'] = aggregate(ledger['pending'] + items)
    if 'fullClearRewards' in ledger:
        ledger['fullClearRewards'] = aggregate(ledger['pending'] + ledger['claimed'])
    snap['done'] = 1
    if victory:
        snap['won'] = True
    W.operations(copy, actor, uid, config.get('m_SuccessOperate'))
    U.mark()
    queue_delta(ctx, copy, before)
    queue_bag(ctx, copy)
    return {'ok': True, 'eventUid': uid, 'baseId': event['iEventBaseId'],
            'copyType': int(copy['m_CopyTypeID']), 'copyId': int(copy['m_CopyID']),
            'items': items, 'deferred': True, 'keepEvent': True}


def start(stage_id, event_uid):
    context = W.event_context(event_uid)
    if context is None:
        return False
    _copy, _actor, event, snap = context
    kind, config = reward_config(event['iEventBaseId'])
    return kind == 1 and int(config.get('m_StageID') or 0) == int(stage_id) and bool(snap.get('authorized'))


def finish(ctx, stage_id, score):
    fight = ctx.get('fight') or {}
    uid = int(fight.get('srpgEvent') or 0)
    if fight.get('srpgSettled') or int(fight.get('stage') or 0) != int(stage_id) or not start(stage_id, uid):
        return proto2.enc_wrap(10606, {'stSC': {'iStageId': stage_id}}), 'SRPG battle result rejected (missing or replayed authorization)'
    fight['srpgSettled'] = True
    if score <= 0:
        return proto2.enc_wrap(10606, {'stSC': {'iStageId': stage_id}}), 'SRPG defeat: no completion or reward'
    result = interact(ctx, uid, victory=True)
    if not result.get('ok'):
        raise ValueError(result['reason'])
    gamedata.set_stage_score(stage_id, min(3, int(score)))
    selected = next(c for c in W.selected_copies() if int(c['m_CopyID']) == result['copyId'])
    milestones = [r for r in C.dicts('SRPGFirstClear') if int(r['m_CopyID']) == result['copyId']]
    if milestones and all(any(gamedata.stage_score(sid) > 0 for sid in C.split_ints(r['m_StageID'])) for r in milestones):
        first = U.srpg().setdefault('firstClearId', [])
        if result['copyId'] not in first:
            first.append(result['copyId'])
            queue(ctx, 20216, {'vFirstClearId': first}, 'SRPG first-clear milestones reached')
    remaining = [e for e in W.snapshot(selected)['events'] if reward_config(e['iEventBaseId'])[0] == 1]
    if not remaining:
        completed = U.srpg().setdefault('finishCopy', [])
        if result['copyId'] not in completed:
            completed.append(result['copyId'])
        ledger = bag(selected)
        ledger['fullClearRewards'] = aggregate(ledger['pending'] + ledger['claimed'])
        queue(ctx, 20201, {'vFinishCopy': completed}, 'SRPG full-clear progress')
    U.mark()
    ctx['finish'] = {'stage': stage_id, 'score': score, 'win': True, 'exp': [], 'reward': [],
                     'coin': 0, 'diamond': 0, 'cmd_exp': 0, 'first3': False, 'first_clear': False}
    gamedata.flush()
    return proto2.enc_wrap(10606, {'stSC': {'iStageId': stage_id, 'iScore': score}}), 'SRPG victory: configured operations and expedition bag saved'


def grant(ctx, pairs):
    import item_handlers
    import shop_sys
    resolved = item_handlers.resolve_material_choice_pairs(pairs)
    before = copy_module.deepcopy(gamedata.doc())
    local = {}
    normal = []
    try:
        for iid, amount in resolved:
            kind = shop_sys._kind_of(iid)
            if kind == 'artifact':
                import artifact_store
                import artifact_handlers
                made = [artifact_store.create(iid) for _ in range(amount)]
                artifact_handlers._push(local, update=made)
            elif kind == 'equip':
                import equip_store
                import equip_handlers
                made = [equip_store.create(iid, _persist=False) for _ in range(amount)]
                equip_handlers._push(local, update=made)
            else:
                shop_sys.grant(iid, amount)
                normal.append((iid, amount))
    except Exception:
        data = gamedata.doc()
        data.clear()
        data.update(before)
        U.mark()
        raise
    for key, value in local.items():
        ctx.setdefault(key, {}).setdefault('update', []).extend(value.get('update') or [])
    ctx.setdefault('srpg_runtime_push', []).extend(builders.reward_pushes(normal))
    return resolved


def claim(ctx, copy_type):
    copy = next((c for c in W.selected_copies() if int(c['m_CopyTypeID']) == int(copy_type)), None)
    if copy is None:
        return {'ok': False, 'reason': 'Unknown copy type', 'items': []}
    ledger = bag(copy)
    pairs = aggregate(ledger['pending'])
    if not pairs:
        return {'ok': False, 'reason': 'No pending expedition reward', 'items': [], 'copyType': copy_type}
    resolved = grant(ctx, pairs)
    ledger['claimed'] = aggregate(ledger['claimed'] + pairs)
    ledger['pending'] = []
    U.mark()
    queue_bag(ctx, copy)
    gamedata.flush()
    return {'ok': True, 'items': resolved, 'copyType': copy_type,
            'copyId': int(copy['m_CopyID']), 'deferred': True}
