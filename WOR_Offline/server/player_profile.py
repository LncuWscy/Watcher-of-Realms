"""Persistent signature, honor-room medals, display slots and best-stage records."""
import functools
import os
import time

import cfg469
import gamedata
import hero_cfg
import proto2
from sdp import T_POS, T_SBEG, T_STR, parse_struct, w_map, w_pos, w_sbeg, w_send, w_vec


@functools.lru_cache(maxsize=1)
def medal_config():
    return {(int(r['ID']), int(r['Lvl'])): r for r in hero_cfg._rows('Medal')}


@functools.lru_cache(maxsize=1)
def medal_items():
    return {int(r['m_ItemRelate']): key for key, r in medal_config().items()}


@functools.lru_cache(maxsize=1)
def slot_stages():
    rows = {r['Config']: r['m_Paramter'] for r in hero_cfg._rows('CommonConfig')}
    stages = [int(v) for v in rows['vSlotMedalUnlockStage'].split(';') if v]
    return tuple(stages[:int(rows['iMedalMaxSlot'])])


def slot_count():
    count = 0
    for sid in slot_stages():
        if gamedata.stage_score(sid) <= 0:
            break
        count += 1
    return count


def _medal_times(value):
    """勋章获得时间数组，容错老档的三种形状。

    阶段593：客户存档是旧版本时，`profile.medals` 里可能是
      {勋章id: 次数}（int）或别的乱值 —— 旧实现直接 `for t in times` 迭代，
    int 不是可迭代对象 ⇒ TypeError ⇒ 10102 整条没了 ⇒ 客户端卡在 64%。
    这里一律折成「int 时间戳数组」；只有次数没有时间的，用当前时间占位。
    """
    if isinstance(value, bool) or value is None:
        return []
    if isinstance(value, int):
        return [int(time.time())] * max(0, min(value, 99))
    if isinstance(value, (list, tuple, set)):
        out = []
        for item in value:
            try:
                out.append(int(item))
            except (TypeError, ValueError):
                continue
        return out
    return []


def block():
    """档案块（活引用）。**任何形状错的老档都要能用**，不许抛异常。"""
    doc = gamedata.doc()
    cur = doc.get('profile')
    if not isinstance(cur, dict):
        cur = {'signature': '', 'medals': {}, 'slots': []}
        doc['profile'] = cur
    if not isinstance(cur.get('signature'), str):
        cur['signature'] = str(cur.get('signature') or '')
    medals = cur.get('medals')
    cur['medals'] = dict((str(k), _medal_times(v))
                         for k, v in (medals or {}).items()
                         if isinstance(k, (str, int))) if isinstance(medals, dict) else {}
    if not isinstance(cur.get('slots'), list):
        cur['slots'] = []
    return cur


def sync_medals():
    """Recover only inventory-backed or actually claimed reward medals."""
    data = gamedata.doc()
    sources = []
    now = int(time.time())
    for iid, key in medal_items().items():
        if int(data.get('items', {}).get(str(iid), 0)) > 0:
            sources.append((key, now))
    claims = (data.get('quests2') or {}).get('st') or {}
    if claims:
        import questcfg
        for qid, rec in claims.items():
            if not rec.get('cl'):
                continue
            for iid, num, _param in questcfg.rewards(int(qid)):
                if num > 0 and iid in medal_items():
                    sources.append((medal_items()[iid], int(rec.get('ts') or now)))
    medals = block().setdefault('medals', {})
    changed = []
    for (mid, level), ts in sorted(sources):
        values = medals.setdefault(str(mid), [])
        if len(values) >= level:
            continue
        values.extend([ts] * (level - len(values)))
        changed.append({'iMedalId': mid, 'iLevel': level, 'iGetTime': ts})
    if changed:
        gamedata.flush()
    return changed


def slots():
    medals = block().setdefault('medals', {})
    out = []
    seen = set()
    for mid in block().setdefault('slots', [])[:slot_count()]:
        try:
            mid = int(mid)
        except (TypeError, ValueError):
            continue
        times = _medal_times(medals.get(str(mid), []))
        if not times or mid in seen or (mid, len(times)) not in medal_config():
            continue
        seen.add(mid)
        out.append({'iMedalId': mid, 'iLevel': len(times), 'vGetMedalTimes': list(times)})
    return out


def slot_bytes(tag=0):
    encoded = []
    for row in slots():
        encoded.append(w_sbeg(0) + w_pos(0, row['iMedalId']) + w_pos(1, row['iLevel'])
                       + w_vec(2, [w_pos(0, t) for t in row['vGetMedalTimes']]) + w_send(0))
    return w_vec(tag, encoded)


def _medal_id(key, default=None):
    try:
        return int(key)
    except (TypeError, ValueError):
        return default


def role_init_fields():
    sync_medals()
    block()['last_slot_count'] = slot_count()
    owned = []
    for mid_key, times in block()['medals'].items():
        mid = _medal_id(mid_key)
        times = _medal_times(times)
        if mid is None or not times:
            continue
        owned.append((mid, times))
    owned.sort(key=lambda pair: pair[0])
    owned = [(w_pos(0, mid), w_vec(0, [w_pos(0, int(t)) for t in times]))
             for mid, times in owned]
    import role_init_v2
    tag = next(f['lua_tag'] for f in role_init_v2.load_spec()
               if f['name'] == 'stAllMedalInfo')
    raw = (w_sbeg(tag) + w_map(0, owned) + w_pos(1, slot_count())
           + slot_bytes(2) + w_send(0))
    return {'sSignatureInfo': str(block().get('signature') or ''), 'stAllMedalInfo': raw}


def top(ctx):
    fields, _end = parse_struct(ctx.get('cs') or b'')
    if len(fields) == 1 and fields[0].typ == T_SBEG:
        fields = fields[0].value
    return {field.tag: field for field in fields}


def integer(fields, tag):
    field = fields.get(tag)
    return int(field.value) if field and field.typ == T_POS else 0


def signature(ctx):
    field = top(ctx).get(0)
    old = str(block().get('signature') or '')
    if field and field.typ != T_STR:
        return proto2.enc_wrap(10196, {'sSignatureInfo': old}), 'Signature(invalid type)'
    try:
        value = field.value.decode('utf-8') if field else ''
    except UnicodeDecodeError:
        return proto2.enc_wrap(10196, {'sSignatureInfo': old}), 'Signature(invalid UTF-8)'
    if sum(1 if ord(c) < 128 else 2 for c in value) > 50 or any(ord(c) < 32 for c in value):
        return proto2.enc_wrap(10196, {'sSignatureInfo': old}), 'Signature(rejected length/control)'
    if value != old:
        block()['signature'] = value
        import questengine
        questengine.manual('signature')
        gamedata.flush()
    return proto2.enc_wrap(10196, {'sSignatureInfo': value}), 'Role_SetSignatureInfo_SC(saved)'


def reject(ctx, op, code):
    ctx['profile_rspcode'] = code
    return proto2.enc_wrap(op, {}), 'Medal(rejected %d)' % code


def append(ctx):
    sync_medals()
    fields = top(ctx)
    mid, level = integer(fields, 0), integer(fields, 1)
    times = block()['medals'].get(str(mid), [])
    if not times:
        return reject(ctx, 22202, 7652)
    if level != len(times) or (mid, level) not in medal_config():
        return reject(ctx, 22202, 7653)
    current = [row['iMedalId'] for row in slots()]
    if mid in current:
        return reject(ctx, 22202, 7656)
    if len(current) >= slot_count():
        return reject(ctx, 22202, 7654)
    block()['slots'] = current + [mid]
    gamedata.flush()
    return proto2.enc_wrap(22202, {'iMedalId': mid, 'iLevel': level}), 'Medal_AppendSlotMedal_SC'


def remove(ctx):
    sync_medals()
    index = integer(top(ctx), 0)
    current = slots()
    if not 1 <= index <= len(current):
        return reject(ctx, 22204, 7657)
    removed = current.pop(index - 1)
    block()['slots'] = [row['iMedalId'] for row in current]
    gamedata.flush()
    return proto2.enc_wrap(22204, {'iSlotId': index, 'iMedalId': removed['iMedalId'],
                                 'iLevel': removed['iLevel']}), 'Medal_PopSlotMedal_SC'


def insert(ctx):
    sync_medals()
    fields = top(ctx)
    index, mid = integer(fields, 0), integer(fields, 1)
    current = [row['iMedalId'] for row in slots()]
    if not 1 <= index <= min(slot_count(), len(current) + 1):
        return reject(ctx, 22206, 7654)
    if not block()['medals'].get(str(mid)):
        return reject(ctx, 22206, 7652)
    if index <= len(current) and current[index - 1] == mid:
        return reject(ctx, 22206, 7656)
    if mid in current:
        other = current.index(mid)
        if index <= len(current):
            current[other], current[index - 1] = current[index - 1], mid
        else:
            current.remove(mid)
            current.append(mid)
    elif index <= len(current):
        current[index - 1] = mid
    else:
        current.append(mid)
    block()['slots'] = current
    gamedata.flush()
    return w_sbeg(0) + slot_bytes(0) + w_send(0), 'Medal_InsertSlotMedal_SC'


def honor_records(ctx):
    fields = top(ctx)
    role = fields.get(0)
    if role and role.typ == T_SBEG:
        uid = integer({f.tag: f for f in role.value}, 1)
        if uid not in (0, int(os.environ.get('WOR_ROLE_UID', '10001'))):
            ctx['profile_rspcode'] = 1
            return proto2.enc_wrap(11332, {}), 'BestStageRecord(other role unavailable)'
    import best_records
    values = best_records.response()
    return proto2.enc_wrap(11332, values), 'Friend_ViewBestStageRecord_SC(%d)' % len(values['vRecord'])


def pushes(op, ctx):
    rows = sync_medals()
    result = [(20182, proto2.enc_wrap(20182, row), 'Push_GetNewMedal') for row in rows]
    # Stage completion may unlock slots in the same session as a medal claim.
    count = slot_count()
    if count != int(block().get('last_slot_count', count)):
        result.append((20183, proto2.enc_wrap(20183, {'iSlotUnlockProgress': count}),
                       'Push_MedalSlotUnlock'))
    block()['last_slot_count'] = count
    return result


HANDLERS = {10195: signature, 22201: append, 22203: remove, 22205: insert, 11331: honor_records}
