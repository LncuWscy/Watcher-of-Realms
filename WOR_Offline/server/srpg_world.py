"""Build the SRPG scene graph from the shipped container/point/actor tables."""
import math
import random

import union_cfg as cfg
import union_state as us

# The six difficulty layouts use the corresponding 41/42/43/44/45/46 stage
# families. Final and special-role layouts have their own explicit containers.
LAYOUTS = {101: (10101, 10102, 10103), 104: (40101, 40102, 40103),
           102: (20101, 20102, 20103), 103: (30101, 30102, 30103),
           1001: (50101, 50102, 50103), 1002: (60101, 60102, 60103),
           2001: (2001001,), 3001: (3001001,)}


def position(container, raw):
    if isinstance(raw, str):
        raw = raw.replace(',', ';').split(';')
    values = [float(x) for x in (raw or [])]
    values = (values + [0.0] * 4)[:4]
    if not all(math.isfinite(x) for x in values):
        raise ValueError('Non-finite SRPG position')
    return dict(zip(('iContainerUid', 'iPositionX', 'iPositionY',
                     'iPositionZ', 'iRotation'), [int(container)] + values))


def selected_copies():
    s = us.srpg()
    selected = s.get('selectedCopies') or {}
    current = {int(s.get('copyType') or 1): int(s.get('copyId') or 1001)}
    result = []
    for t in cfg.dicts('SRPGCopyType'):
        ct = int(t['m_CopyTypeID'])
        cid = current.get(ct) or int(selected.get(str(ct)) or
                                     t.get('m_DefaultCopy') or 1001)
        result.append(next(d for d in cfg.dicts('SRPGCopy')
                           if int(d['m_CopyID']) == cid and int(d['m_CopyTypeID']) == ct))
    return result


def snapshot(copy):
    ct, cid = int(copy['m_CopyTypeID']), int(copy['m_CopyID'])
    bases = LAYOUTS[cid]
    state = us.srpg()
    worlds = state.setdefault('worlds', {})
    world = worlds.setdefault(str(cid), {})
    if world.get('runtimeVersion', 0) < 2:
        # Earlier handlers consumed a Fight event merely by clicking it.
        for snap in state.get('events', {}).values():
            if int(snap.get('copyId') or 0) != cid or not snap.get('done'):
                continue
            event = cfg.by_key('SRPGEvent', 'm_ID').get(int(snap.get('baseId') or 0), {})
            event_type = cfg.split_ints(event.get('m_MutualType'))
            if event_type and event_type[0] == 1 and not snap.get('won'):
                snap['legacyConsumedBeforeBattle'] = True
                snap['done'] = 0
        world['runtimeVersion'] = 2
        us.mark()
    rolls = world.setdefault('rolls', {})
    containers, actors, events = [], [], []
    container_cfg = cfg.by_key('SRPGContainer', 'm_ContainerID')
    groups = cfg.by_key('SRPGActorGroup', 'm_ActorGroupID')
    actor_cfg = cfg.by_key('SRPGActor', 'm_ID')
    def put_actor(actor_base, uid, base, raw, point_id, key_actor):
        acfg = actor_cfg.get(actor_base)
        if not acfg or not raw:
            return None
        complete = bool(world.get('finishedActors', {}).get(str(uid)))
        event_ids = []
        event_bases = cfg.split_ints(acfg.get('m_Event')) + world.get('addedEvents', {}).get(str(uid), [])
        # The earlier event-only handler left claimed chests looking unopened.
        # Reconstruct only an explicit DelActor(self) operation, never rewards.
        if not complete and event_bases:
            saved_events = [state.get('events', {}).get(str(uid * 10 + n), {})
                            for n in range(1, len(event_bases) + 1)]
            if all(e.get('done') for e in saved_events):
                tables = {1: 'SRPGMutualFight', 2: 'SRPGMutualPickUp',
                          3: 'SRPGMutualExtensionSelect', 4: 'SRPGMutualTimeline'}
                for event_base in event_bases:
                    kind = mutual(event_base)
                    if len(kind) != 2 or kind[0] not in tables:
                        continue
                    config = cfg.by_key(tables[kind[0]], 'm_ID').get(kind[1], {})
                    if [1, 0] in (config.get('m_SuccessOperate') or []):
                        world.setdefault('finishedActors', {})[str(uid)] = True
                        complete = True
                        us.mark()
                        break
        for n, event_base in enumerate(event_bases, 1):
            eid = uid * 10 + n
            snap = state.setdefault('events', {}).get(str(eid))
            if snap is None:
                snap = {'baseId': event_base, 'copyId': cid, 'done': 0}
                state['events'][str(eid)] = snap
                us.mark()
            if complete or snap.get('done'):
                continue
            event_kind = mutual(event_base)
            if event_kind and event_kind[0] == 3 and 'buffOptions' not in snap:
                selection = cfg.by_key('SRPGMutualExtensionSelect', 'm_ID').get(event_kind[1], {})
                pool = cfg.split_pairs(selection.get('m_Weight'))
                options = []
                for _ in range(min(int(selection.get('m_RandomNum') or 0), len(pool))):
                    chosen = random.choices([i for i, n in pool], weights=[n for i, n in pool])[0]
                    options.append(chosen)
                    pool = [(i, n) for i, n in pool if i != chosen]
                snap['buffOptions'] = options
                us.mark()
            event_ids.append(eid)
            row = {'iEventUid': eid, 'iEventBaseId': event_base, 'iEventActorUid': uid}
            if snap.get('buffOptions'):
                row['vBuff'] = snap['buffOptions']
            events.append(row)
        row = {'iActorUid': uid, 'iActorBaseId': actor_base,
               'iBelongPoint': point_id, 'iContainerUid': base,
               'iKeyActor': int(key_actor), 'vEvents': event_ids,
               'iCompleteState': int(complete), 'stPosition': position(base, raw)}
        actors.append(row)
        return uid
    for floor, base in enumerate(bases, 1):
        points = {int(p['m_PointID']): p for p in cfg.dicts('SRPGPointPosition')
                  if int(p['m_ContainerID']) == base}
        low, high = cfg.split_ints(container_cfg[base]['m_PointRandomID'])
        random_points = [p for p in cfg.dicts('SRPGRandomPoint')
                         if low <= int(p['m_RandomID']) <= high]
        actor_ids = []
        for p in random_points:
            key = str(p['m_RandomID'])
            if key not in rolls:
                pool = cfg.split_ints(p.get('m_PointGroup'))
                choices = cfg.split_ints(p.get('m_RandomActorGroup'))
                rolls[key] = [random.choice(pool) if pool else 0,
                              random.choice(choices) if choices else 0]
                us.mark()
            point_id, group_id = rolls[key]
            point, group = points.get(point_id), groups.get(group_id)
            if not point or not group:
                continue
            others = str(point.get('m_OtherActorPosition') or '').split(';')
            bases_actor = [int(group.get('m_KeyActorID') or 0)] + cfg.split_ints(group.get('m_OtherActorID'))
            for index, actor_base in enumerate(bases_actor):
                acfg = actor_cfg.get(actor_base)
                if not acfg:
                    continue
                raw = point.get('m_KeyActorPosition') if index == 0 else (
                    others[index - 1] if index <= len(others) else '')
                if not raw:
                    continue
                uid = cid * 10000 + floor * 1000 + int(point_id) * 10 + index
                put_actor(actor_base, uid, base, raw, point_id, index == 0)
                actor_ids.append(uid)
        resources = cfg.by_key('SRPGRandomResources', 'm_ContainerID').get(base, {})
        resource_key = 'resources:' + str(base)
        if resource_key not in rolls:
            available = [pid for p in random_points if not cfg.split_ints(p.get('m_RandomActorGroup'))
                         for pid in cfg.split_ints(p.get('m_PointGroup')) if pid in points]
            available = list(dict.fromkeys(available))
            random.shuffle(available)
            picked = []
            for library in (1, 2):
                pool = cfg.split_pairs(resources.get('m_Library%d' % library))
                count = min(int(resources.get('m_RandomNum%d' % library) or 0), len(available))
                for _ in range(count if pool else 0):
                    actor_base = random.choices([i for i, n in pool], weights=[n for i, n in pool])[0]
                    picked.append([available.pop(), actor_base])
            rolls[resource_key] = picked
            us.mark()
        for point_id, actor_base in rolls[resource_key]:
            uid = cid * 10000 + floor * 1000 + int(point_id) * 10 + 5
            if put_actor(actor_base, uid, base, points[point_id]['m_KeyActorPosition'], point_id, True):
                actor_ids.append(uid)
        containers.append({'iCopyType': ct, 'iContainerUid': base,
                           'iContainerBaseId': base, 'vActors': actor_ids})
    for actor in world.get('extraActors', {}).values():
        uid = put_actor(actor['baseId'], actor['uid'], actor['container'], actor['position'], 0, True)
        if uid:
            next(c for c in containers if c['iContainerUid'] == actor['container'])['vActors'].append(uid)
    saved = world.get('position')
    if not saved or int(saved.get('iContainerUid') or 0) not in bases:
        saved = position(bases[0], copy.get('m_BornPosition'))
    return {'containers': containers, 'actors': actors, 'events': events,
            'position': saved}


def event_context(uid):
    uid = int(uid or 0)
    snap = us.srpg().get('events', {}).get(str(uid))
    if not snap or snap.get('done'):
        return None
    copy = next((c for c in selected_copies() if int(c['m_CopyID']) == int(snap.get('copyId') or 0)), None)
    if copy is None:
        return None
    graph = snapshot(copy)
    event = next((e for e in graph['events'] if e['iEventUid'] == uid), None)
    if event is None:
        return None
    actor = next(a for a in graph['actors'] if a['iActorUid'] == event['iEventActorUid'])
    return copy, actor, event, snap


def mutual(event_base):
    event = cfg.by_key('SRPGEvent', 'm_ID').get(int(event_base), {})
    return cfg.split_ints(event.get('m_MutualType'))


def operations(copy, actor, event_uid, operations):
    """EOperateType: DelActor=1, AddActor=2, DelEvent=3, AddEvent=4."""
    world = us.srpg()['worlds'][str(copy['m_CopyID'])]
    for operation in operations or []:
        kind, target = int(operation[0]), int(operation[1])
        if kind == 1:
            world.setdefault('finishedActors', {})[str(target or actor['iActorUid'])] = True
        elif kind == 2:
            dynamic = cfg.by_key('SRPGActorDynamic', 'm_ID').get(target)
            if not dynamic or int(dynamic['m_ContainerID']) not in LAYOUTS[int(copy['m_CopyID'])]:
                continue
            extras = world.setdefault('extraActors', {})
            if str(target) not in extras:
                uid = int(copy['m_CopyID']) * 10000 + 9000 + len(extras)
                extras[str(target)] = {'uid': uid, 'baseId': target,
                                       'container': int(dynamic['m_ContainerID']),
                                       'position': dynamic['m_ExtensionGroupID']}
        elif kind == 3:
            snap = us.srpg()['events'].get(str(target or event_uid))
            if snap:
                snap['done'] = 1
        elif kind == 4:
            added = world.setdefault('addedEvents', {}).setdefault(str(actor['iActorUid']), [])
            if target not in added:
                added.append(target)
    us.mark()


def save_position(copy_type, value):
    if not isinstance(value, dict):
        return False
    copy = next((c for c in selected_copies()
                 if int(c['m_CopyTypeID']) == int(copy_type)), None)
    if not copy:
        return False
    cid = int(copy['m_CopyID'])
    base = int(value.get('iContainerUid') or 0)
    if base not in LAYOUTS[cid]:
        return False
    coords = [float(value.get(k) or 0) for k in
              ('iPositionX', 'iPositionY', 'iPositionZ', 'iRotation')]
    if not all(math.isfinite(x) and abs(x) < 100000 for x in coords):
        return False
    us.srpg().setdefault('worlds', {}).setdefault(str(cid), {})['position'] = position(base, coords)
    us.mark()
    return True
