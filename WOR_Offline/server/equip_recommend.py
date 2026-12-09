"""Persistent backpack recommendation rules, using the native Thumb RPCs."""
import base64
import binascii
import copy
import json
import time

import equip_cfg
import equip_proto as P
import gamedata
import hero_cfg
import state
from sdp import T_SBEG, T_STR


KEY = 'equip_recommend_rules'
SHARE_PREFIX = 'WOR-EQ1:'
VECTORS = {1: 'vSuits', 2: 'vMasterAttrs', 3: 'vViceAttrs', 7: 'vMustHaveAttrs'}


def defaults():
    return {int(row['ID']): {'iConfId': int(row['ID'])}
            for row in hero_cfg._rows('EquipThumbSystem')}


def max_rules():
    for row in hero_cfg._rows('CommonConfig'):
        if row.get('Config') == 'iEquipThumbRuleMaxNum':
            return int(row['m_Paramter'])
    raise ValueError('missing equipment recommendation rule limit')


def list_data():
    with gamedata._lock:
        stored = gamedata.doc().get(KEY)
        # An explicitly empty saved list means the player deleted all rules.
        return (defaults() if stored is None else
                {int(k): copy.deepcopy(v) for k, v in stored.items()})


def _commit(rows):
    gamedata.doc()[KEY] = {str(k): copy.deepcopy(v) for k, v in rows.items()}
    gamedata.flush()


def _validate(data):
    conf = int(data.get('iConfId') or 0)
    if conf:
        if not equip_cfg.thumb_system(conf):
            raise ValueError('unknown system recommendation')
        return {'iConfId': conf}
    result = {'iConfId': 0}
    for name in VECTORS.values():
        values = data.get(name) or []
        if not isinstance(values, list) or len(values) > 256:
            raise ValueError('invalid recommendation ID list')
        values = sorted(set(int(v) for v in values))
        lookup = equip_cfg.suit if name == 'vSuits' else equip_cfg.attribute
        if any(v <= 0 or not lookup(v) for v in values):
            raise ValueError('unknown recommendation suit or attribute')
        result[name] = values
    if not result['vSuits']:
        raise ValueError('recommendation needs at least one suit')
    sides = {len(equip_cfg.suit(v)['m_IncludedPosition']) == 2
             for v in result['vSuits']}
    if len(sides) != 1:
        raise ValueError('cannot mix left and right equipment suits')
    name = data.get('sRuleName') or ''
    if not isinstance(name, str) or len(name) > 64 or any(ord(c) < 32 for c in name):
        raise ValueError('invalid recommendation name')
    count = int(data.get('iViceAttrCnt') or 0)
    if not 0 <= count <= 4:
        raise ValueError('invalid required secondary attribute count')
    result.update(sRuleName=name, iViceAttrCnt=count, iLastUpdateTime=int(time.time()))
    return result


def save(rule_id, data):
    if rule_id <= 0 or rule_id > 0x7fffffff:
        raise ValueError('invalid recommendation ID')
    result = _validate(data)
    with gamedata._lock:
        rows = list_data()
        if rule_id not in rows and len(rows) >= max_rules():
            raise ValueError('recommendation limit reached')
        rows[rule_id] = result
        _commit(rows)
    return copy.deepcopy(result)


def _text(fields, tag):
    f = P._field(fields, tag)
    if f is None:
        return ''
    if f.typ != T_STR:
        raise ValueError('expected text')
    return f.value.decode('utf-8') if isinstance(f.value, bytes) else f.value


def _guard(ctx, op, action):
    try:
        values = action()
        return P.sc_scalar(op, **values), 'Equip_Recommend_%d OK' % op
    except (ValueError, TypeError, KeyError, UnicodeError) as exc:
        ctx['response_code'] = 1
        return P.sc_empty(op), 'Equip_Recommend_%d denied: %s' % (op, exc)


def h_list(ctx):
    return _guard(ctx, 21384, lambda: {'mEquipThumbDatas': list_data()})


def h_save(ctx):
    def action():
        fields = P._top(ctx.get('cs') or b'')
        rule_id = P._int(fields, 0)
        detail = P._field(fields, 1)
        if detail is None or detail.typ != T_SBEG:
            raise ValueError('missing recommendation details')
        fs = detail.value
        data = {name: P._vec_ints(fs, tag) for tag, name in VECTORS.items()}
        data.update(iConfId=P._int(fs, 0), iViceAttrCnt=P._int(fs, 4),
                    sRuleName=_text(fs, 5))
        return {'iEquipThumbId': rule_id, 'stDetailInfo': save(rule_id, data)}
    return _guard(ctx, 21386, action)


def h_delete(ctx):
    def action():
        ids = P._vec_ints(P._top(ctx.get('cs') or b''), 0)
        if len(ids) > max_rules() or any(i <= 0 for i in ids):
            raise ValueError('invalid recommendation IDs')
        with gamedata._lock:
            rows = list_data()
            for rule_id in ids:
                rows.pop(rule_id, None)
            _commit(rows)
        return {'vEquipThumbIds': ids}
    return _guard(ctx, 21388, action)


def h_reset(ctx):
    def action():
        rows = defaults()
        with gamedata._lock:
            _commit(rows)
        return {'mEquipThumbDatas': rows}
    return _guard(ctx, 21396, action)


def h_export(ctx):
    def action():
        payload = {'name': str(state.get().get('name') or ''), 'rules': list_data()}
        raw = json.dumps(payload, ensure_ascii=True, separators=(',', ':')).encode('ascii')
        return {'sCode': SHARE_PREFIX + base64.b64encode(raw).decode('ascii')}
    return _guard(ctx, 21392, action)


def h_import(ctx):
    def action():
        fs = P._top(ctx.get('cs') or b'')
        code = _text(fs, 0)
        query = bool(P._int(fs, 1))
        if len(code) > 65536 or not code.startswith(SHARE_PREFIX):
            raise ValueError('unsupported or oversized recommendation share code')
        try:
            payload = json.loads(base64.b64decode(code[len(SHARE_PREFIX):], validate=True))
        except (binascii.Error, UnicodeError) as exc:
            raise ValueError('invalid recommendation share code') from exc
        if not isinstance(payload, dict) or not isinstance(payload.get('rules'), dict):
            raise ValueError('invalid recommendation share data')
        if len(payload['rules']) > max_rules():
            raise ValueError('recommendation limit reached')
        rows = {}
        for key, value in payload['rules'].items():
            rule_id = int(key)
            if not 0 < rule_id <= 0x7fffffff or not isinstance(value, dict):
                raise ValueError('invalid shared recommendation')
            rows[rule_id] = _validate(value)
        if not query:
            with gamedata._lock:
                _commit(rows)
        return {'mEquipThumbDatas': rows, 'sShareRoleName': str(payload.get('name') or '')[:64],
                'bQuery': P.proto2.force0(int(query))}
    return _guard(ctx, 21394, action)


HANDLERS = {21383: h_list, 21385: h_save, 21387: h_delete,
            21391: h_export, 21393: h_import, 21395: h_reset}
