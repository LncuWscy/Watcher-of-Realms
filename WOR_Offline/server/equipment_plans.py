"""Native multi-hero GroupStore presets, separate from legacy equip schemes."""
import copy
import time

import artifact_handlers
import artifact_store
import artifact_sys
import equip_handlers
import equip_proto as P
import equip_store
import equip_sys
import gamedata
import proto2


def store():
    return gamedata.doc().get('equipment_plans') or {'next_id': 1, 'groups': {}}


def _group(gid):
    row = store()['groups'].get(str(gid))
    if not row:
        raise ValueError('equipment plan does not exist')
    return row


def _heroes(ids):
    if not ids or len(ids) > 10 or len(set(ids)) != len(ids):
        raise ValueError('select 1 to 10 distinct owned heroes')
    if any(not gamedata.hero(hid) for hid in ids):
        raise ValueError('equipment plan references missing hero')
    return ids


def _snapshot(hid):
    artifact = artifact_store.by_hero(hid)
    return {'uiHeroUid': hid,
            'vEquips': sorted(int(e['iItemUid']) for e in equip_store.by_hero(hid)),
            'ulArtifact': int(artifact['iItemUid']) if artifact else 0}


def _commit(block, ctx, row=None):
    gamedata.doc()['equipment_plans'] = block
    if row is not None:
        ctx.setdefault('equipment_plan_push', []).append(copy.deepcopy(row))
    gamedata.flush()


def wire(row):
    result = copy.deepcopy(row)
    result['uiPinTime'] = proto2.force0(result.get('uiPinTime', 0))
    result['vHeroInfos'] = proto2.force0([
        dict(h, ulArtifact=proto2.force0(h.get('ulArtifact', 0)),
             vEquips=proto2.force0(h.get('vEquips', [])))
        for h in row.get('vHeroInfos', [])])
    return result


def h_list(ctx):
    top = P._top(ctx.get('cs') or b'')
    wanted = set(P._vec_ints(top, 0))
    rows = list(store()['groups'].values())
    rows.sort(key=lambda r: (-int(r.get('uiPinTime', 0)), r['uiGroupId']))
    simple = [dict(uiGroupId=r['uiGroupId'], uiMemberNum=proto2.force0(len(r['vHeroInfos'])),
                   sGroupInfoName=r['sGroupInfoName'], uiPinTime=proto2.force0(r.get('uiPinTime', 0)))
              for r in rows if not wanted or r['uiGroupId'] in wanted]
    values = {'vGroupStoreInfos': proto2.force0(simple)}
    detail = P._int(top, 1)
    if detail:
        values['stGroupStoreInfo'] = wire(_group(detail))
    return proto2.enc_wrap(31002, values), 'GroupStore list (%d)' % len(simple)


def h_detail(ctx):
    gid = P._int(P._top(ctx.get('cs') or b''), 0)
    return proto2.enc_wrap(31018, {'stGroupStoreInfo': wire(_group(gid))}), 'GroupStore detail'


def h_edit(ctx):
    top = P._top(ctx.get('cs') or b'')
    field = P._field(top, 0)
    name = field.value.decode('utf-8') if field and field.typ == P.T_STR else ''
    ids = P._vec_ints(top, 1)
    gid = P._int(top, 2)
    if not name.strip() or len(name) > 64 or any(ord(c) < 32 for c in name):
        raise ValueError('invalid plan name')
    block = copy.deepcopy(store())
    if gid:
        row = copy.deepcopy(_group(gid))
        # A rename request may omit the hero vector; never erase its loadouts.
        if ids:
            row['vHeroInfos'] = [_snapshot(h) for h in _heroes(ids)]
    else:
        _heroes(ids)
        if len(block['groups']) >= 25:
            raise ValueError('equipment plan limit reached')
        gid = max(block['next_id'], max(map(int, block['groups']), default=0) + 1)
        block['next_id'] = gid + 1
        row = dict(uiGroupId=gid, uiPinTime=0, vHeroInfos=[_snapshot(h) for h in ids])
    row['sGroupInfoName'] = name
    block['groups'][str(gid)] = row
    _commit(block, ctx, row)
    return proto2.enc_wrap(31010, {}), 'GroupStore saved (%d)' % gid


def h_edit_heroes(ctx):
    top = P._top(ctx.get('cs') or b'')
    gid, ids = P._int(top, 0), _heroes(P._vec_ints(top, 1))
    row = copy.deepcopy(_group(gid))
    updated = {h: _snapshot(h) for h in ids}
    combined = [updated.pop(h['uiHeroUid'], h) for h in row['vHeroInfos']]
    combined.extend(updated.values())
    if len(combined) > 10:
        raise ValueError('equipment plan hero limit reached')
    row['vHeroInfos'] = combined
    block = copy.deepcopy(store())
    block['groups'][str(gid)] = row
    _commit(block, ctx, row)
    return proto2.enc_wrap(31004, {}), 'GroupStore hero snapshots updated'


def h_remove_heroes(ctx):
    top = P._top(ctx.get('cs') or b'')
    gid, ids = P._int(top, 0), set(P._vec_ints(top, 1))
    row = copy.deepcopy(_group(gid))
    row['vHeroInfos'] = [h for h in row['vHeroInfos'] if h['uiHeroUid'] not in ids]
    block = copy.deepcopy(store())
    block['groups'][str(gid)] = row
    _commit(block, ctx, row)
    return proto2.enc_wrap(31006, {}), 'GroupStore heroes removed'


def h_remove(ctx):
    gid = P._int(P._top(ctx.get('cs') or b''), 0)
    if gid <= 0:
        raise ValueError('invalid plan id')
    block = copy.deepcopy(store())
    block['groups'].pop(str(gid), None)
    _commit(block, ctx)
    return proto2.enc_wrap(31008, {'uiGroupId': gid}), 'GroupStore deleted'


def h_pin(ctx):
    gid = P._int(P._top(ctx.get('cs') or b''), 0)
    row = copy.deepcopy(_group(gid))
    row['uiPinTime'] = 0 if row.get('uiPinTime') else int(time.time())
    block = copy.deepcopy(store())
    block['groups'][str(gid)] = row
    _commit(block, ctx, row)
    return proto2.enc_wrap(31016, {'uiGroupId': gid}), 'GroupStore pin toggled'


def h_apply(ctx):
    top = P._top(ctx.get('cs') or b'')
    row = _group(P._int(top, 0))
    members = row['vHeroInfos']
    if ctx['op'] == 31011:
        tid = P._int(top, 1)
        teams = dict(gamedata.teams())
        if tid not in teams:
            raise ValueError('battle team does not exist')
        target = {int(h[0]) for h in teams[tid]}
        members = [h for h in members if h['uiHeroUid'] in target]
    if not members:
        raise ValueError('no applicable heroes')
    gear, artifacts, used_gear, used_artifacts = [], [], set(), set()
    targets = {h['uiHeroUid'] for h in members}
    owners = set(targets)
    # Validate the entire plan before moving anything. Sold items stay in the
    # saved snapshot but prevent a partial apply; refreshing the plan resolves it.
    for h in members:
        hid = h['uiHeroUid']
        _heroes([hid])
        slots = set()
        for uid in h['vEquips']:
            e = equip_store.by_uid(uid)
            if not e or uid in used_gear:
                raise ValueError('missing or conflicting saved equipment')
            slot = equip_sys.equip_type_of(e['iItemId'])
            if slot is None or slot in slots:
                raise ValueError('invalid saved equipment slots')
            used_gear.add(uid)
            slots.add(slot)
            gear.append((e, hid))
        uid = int(h.get('ulArtifact') or 0)
        if uid:
            a = artifact_store.by_uid(uid)
            if not a or uid in used_artifacts or not artifact_sys.suit_for(a['iItemId'], hid):
                raise ValueError('missing, conflicting or incompatible saved artifact')
            used_artifacts.add(uid)
            artifacts.append((a, hid))
    touched_e, touched_a = [], []
    for collection, assignment, touched in ((gamedata.equips(), gear, touched_e),
                                             (gamedata.artifacts(), artifacts, touched_a)):
        mapping = {int(item['iItemUid']): hid for item, hid in assignment}
        for item in collection:
            old = int(item.get('iHeroId') or 0)
            new = mapping.get(int(item['iItemUid']), 0 if old in targets else old)
            if old != new:
                owners.add(old)
                item['iHeroId'] = new
                touched.append(item)
    equip_handlers._push(ctx, update=touched_e)
    artifact_handlers._push(ctx, update=touched_a)
    # Use one owner-refresh queue after both inventory caches have been pushed.
    artifact_handlers._hero_refresh(ctx, owners)
    gamedata.flush()
    return proto2.enc_wrap(ctx['op'] + 1, {}), 'GroupStore applied atomically'


def pushes(op, ctx):
    rows = ctx.pop('equipment_plan_push', [])
    return [(20306, proto2.enc_wrap(20306, {'vGroupStoreInfos': [wire(r) for r in rows]}),
             'GroupStore authoritative snapshots')] if rows else []


def _guard(fn):
    def run(ctx):
        with gamedata._lock:
            try:
                return fn(ctx)
            except (ValueError, KeyError, UnicodeError) as exc:
                ctx['response_code'] = 1
                return proto2.enc_wrap(ctx['op'] + 1, {}), 'GroupStore denied: %s' % exc
    return run


HANDLERS = {op: _guard(fn) for op, fn in {
    31001: h_list, 31003: h_edit_heroes, 31005: h_remove_heroes,
    31007: h_remove, 31009: h_edit, 31011: h_apply, 31013: h_apply,
    31015: h_pin, 31017: h_detail}.items()}
