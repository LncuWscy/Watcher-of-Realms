"""Daily faction trials: midnight rotation, bounded clears and replay-safe rewards."""
import copy
import functools
import time

import cfg469
import gamedata as G
import proto2
import union_cfg as C
import union_service as S

DAY = 86400
OFFSET = 28800
SAVE_KEY = 'faction_trial_daily'


@functools.lru_cache(maxsize=1)
def chapters():
    return {int(r['m_ChapterId']): r for r in C.dicts('Chapter')
            if int(r['m_ChapterTypeId']) in (90, 300)}


def chapter(sid):
    cid = int((cfg469.stage(int(sid or 0)) or {}).get('m_ChapterId') or 0)
    return cid if cid in chapters() else 0


def day_index(now=None):
    return (int(time.time() if now is None else now) + OFFSET) // DAY


@functools.lru_cache(maxsize=1)
def cycle():
    value = next(r['m_Paramter'] for r in C.dicts('CommonConfig')
                 if r['m_Config'] == 'vFactionTrialTimeCycle')
    anchor, length = map(int, value.split(';'))
    if length <= 0:
        raise ValueError('Invalid faction trial cycle')
    return day_index(anchor), length


def open_today(cid, now=None):
    days = [int(v) for v in chapters()[int(cid)].get('m_OpenTime', [])]
    if days == [0]:
        return True
    anchor, length = cycle()
    return (day_index(now) - anchor) % length + 1 in days


def daily():
    today = day_index()
    box = G.doc().setdefault(SAVE_KEY, {'day': today, 'counts': {}, 'fights': {}})
    if int(box.get('day', -1)) < today:
        box.update(day=today, counts={}, fights={})
    return box


def counts():
    with G._lock:
        used = daily()['counts']
        return {cid: max(0, int(used.get(str(cid), 0))) for cid in chapters()}


def gate(cid, sid):
    if not open_today(cid):
        raise ValueError('This faction trial is not open today')
    limit = int(chapters()[cid].get('m_DailyCount') or 0)
    # The native trial form exempts never-cleared floors from the replay cap.
    if limit and G.stage_score(sid) > 0 and counts()[cid] >= limit:
        raise ValueError('Daily faction trial challenge limit reached')


def guarded(op, action):
    @functools.wraps(action)
    def call(ctx):
        with S.LOCK, G._lock:
            before, context = copy.deepcopy(G.doc()), copy.deepcopy(ctx)
            try:
                result = action(ctx)
                if ctx.get('response_code') or ctx.get('energy_deny'):
                    raise ValueError('Shared battle handler rejected trial request')
                G.flush()
                return result
            except Exception as exc:
                G.doc().clear()
                G.doc().update(before)
                G.state.set_if_changed('player', before)
                ctx.clear()
                ctx.update(context)
                ctx.pop('finish', None)
                ctx['response_code'] = 1200
                try:
                    G.flush()
                except OSError:
                    pass
                return proto2.enc_wrap(op + 1, {}), 'Faction trial rejected: %s' % exc
    return call


def begin(ctx, original, restart=False):
    fields = S.fields(ctx)
    previous = ctx.get('fight') or {}
    sid = S.number(fields, 0) or (int(previous.get('stage') or 0) if restart else 0)
    cid = chapter(sid)
    gate(cid, sid)
    practice = bool(S.number(fields, 4)) if not restart else bool(previous.get('trial_practice'))
    result = original(ctx)
    fight = ctx.get('fight') or {}
    if fight.get('stage') != sid or not fight.get('uid') or ctx.get('response_code'):
        raise ValueError('Trial fight was not issued')
    fight['trial_practice'] = practice
    box = daily()
    key = str(fight['uid'])
    record = dict(stage=sid, chapter=cid, day=box['day'], scene=int(fight.get('scene') or 0),
                  practice=practice)
    if key in box['fights'] and box['fights'][key] != record:
        raise ValueError('Trial fight UID conflict')
    box['fights'][key] = record
    # Keep the normal connection's existing history limits; prune only settled records.
    while len(box['fights']) > 256:
        settled = next((k for k,v in box['fights'].items() if 'reply' in v), None)
        if settled is None:
            raise ValueError('Too many unfinished trial fights')
        del box['fights'][settled]
    return result


def finish(ctx, original):
    fields = S.fields(ctx)
    core = S.core()._sub(fields, 1)
    sid, uid = S.number(core, 0), S.number(core, 8)
    current = ctx.get('fight') or {}
    if not uid and int(current.get('stage') or 0) == sid:
        uid = int(current.get('uid') or 0)
    box = daily()
    record = box['fights'].get(str(uid))
    scene, score = S.number(fields, 2), S.number(core, 1)
    if not record or record['stage'] != sid or record['scene'] != scene or not 0 <= score <= 3:
        raise ValueError('No matching issued faction trial fight')
    signature = [score, scene, S.number(core, 16)]
    if 'reply' in record:
        if record['result'] != signature:
            raise ValueError('Conflicting duplicate faction trial result')
        ctx.pop('finish', None)
        return bytes.fromhex(record['reply']), 'Faction trial duplicate settlement; no extra rewards'
    if record['day'] != day_index():
        raise ValueError('Faction trial fight expired at daily reset')
    if record['practice'] or signature[2] or score == 0:
        body = proto2.enc_wrap(10606, {'stSC': {'iStageId': sid, 'iScore': proto2.force0(score)},
                                     'iFightSceneType': scene})
        result = body, 'Faction trial practice or failure; no rewards or daily charge'
    else:
        cid = record['chapter']
        gate(cid, sid)
        if G.stage_score(sid) > 0:
            box['counts'][str(cid)] = counts()[cid] + 1
        # Persist an at-most-once marker in any flush performed by the shared reward path.
        record.update(result=signature, reply=proto2.enc_wrap(10606, {
            'stSC': {'iStageId':sid, 'iScore':proto2.force0(score),
                     'mChapterChallengeTimes':counts()}, 'iFightSceneType':scene}).hex())
        result = original(ctx)
        if not ctx.get('finish', {}).get('score'):
            raise ValueError('Trial settlement did not complete')
    record.update(result=signature, reply=result[0].hex())
    return result


def install(handlers):
    old_start, old_restart, old_finish = (handlers[op] for op in (10603,10617,10605))
    first = guarded(10603, functools.partial(begin, original=old_start))
    again = guarded(10617, functools.partial(begin, original=old_restart, restart=True))
    end = guarded(10605, functools.partial(finish, original=old_finish))
    handlers[10603] = lambda ctx: first(ctx) if chapter(S.number(S.fields(ctx),0)) else old_start(ctx)
    handlers[10617] = lambda ctx: again(ctx) if chapter(S.number(S.fields(ctx),0) or
        (ctx.get('fight') or {}).get('stage',0)) else old_restart(ctx)
    handlers[10605] = lambda ctx: end(ctx) if chapter(S.number(S.core()._sub(S.fields(ctx),1),0)) else old_finish(ctx)
