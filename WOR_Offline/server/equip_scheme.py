"""Persistent equipment presets; saving a preset never changes worn equipment."""
import copy
import time

import equip_store
import equip_sys
import gamedata


def _block():
    return gamedata.doc().get('equip_schemes') or {
        'next_id': 1, 'schemes': {}, 'group_names': {}}


def _group(group_id):
    if not 0 <= group_id < 10:
        raise ValueError('invalid equipment preset group')


def _name(name):
    if not isinstance(name, str) or not name.strip() or len(name) > 64:
        raise ValueError('invalid equipment preset name')
    if any(ord(c) < 32 for c in name):
        raise ValueError('control character in equipment preset name')
    return name


def list_data():
    with equip_store._lock:
        block = _block()
        rows = sorted(block['schemes'].values(), key=lambda r: r['iSchemeId'])
        return copy.deepcopy(rows), {
            int(k): v for k, v in block['group_names'].items()}


def save(scheme_id, new_scheme, equip_ids, name, group_id):
    _group(group_id)
    _name(name)
    if scheme_id < 0 or new_scheme not in (0, 1):
        raise ValueError('invalid equipment preset id or creation flag')
    if not 1 <= len(equip_ids) <= 5 or len(set(equip_ids)) != len(equip_ids):
        raise ValueError('equipment preset needs distinct equipment')
    with equip_store._lock:
        slots = set()
        for uid in equip_ids:
            equip = equip_store.by_uid(uid) if uid > 0 else None
            if equip is None:
                raise ValueError('equipment preset references missing equipment')
            slot = equip_sys.equip_type_of(equip['iItemId'])
            if slot is None or slot in slots:
                raise ValueError('equipment preset has invalid or duplicate slots')
            slots.add(slot)
        block = copy.deepcopy(_block())
        rows = block['schemes']
        if new_scheme or scheme_id == 0:
            scheme_id = max(int(block['next_id']),
                            max((int(k) for k in rows), default=0) + 1)
            block['next_id'] = scheme_id + 1
        elif str(scheme_id) not in rows:
            raise ValueError('equipment preset does not exist')
        rows[str(scheme_id)] = {
            'iSchemeId': scheme_id, 'sSchemeName': name,
            'vEquipIds': sorted(equip_ids),
            'iLastChangeTime': int(time.time()), 'uiGroupId': group_id}
        gamedata.doc()['equip_schemes'] = block
        gamedata.flush()
        return scheme_id


def delete(scheme_id):
    if scheme_id <= 0:
        raise ValueError('invalid equipment preset id')
    with equip_store._lock:
        block = copy.deepcopy(_block())
        if block['schemes'].pop(str(scheme_id), None) is not None:
            gamedata.doc()['equip_schemes'] = block
            gamedata.flush()


def rename_group(group_id, name):
    _group(group_id)
    _name(name)
    with equip_store._lock:
        block = copy.deepcopy(_block())
        block['group_names'][str(group_id)] = name
        gamedata.doc()['equip_schemes'] = block
        gamedata.flush()
