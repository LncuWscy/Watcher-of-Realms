"""Issued equipment dungeon fights, chapter keys and atomic settlement."""
import copy
import functools

import cfg469
import equip_secret as E
import free_entry
import gamedata
import proto2
import union_service as S
import union_state as us

CHAPTERS = (3011, 3012, 3013)


def require_entry(ok, code, reason):
    if not ok:
        error = S.GuildError(code)
        error.reason = reason
        raise error


def chapter(sid):
    row = cfg469.stage(int(sid))
    cid = int((row or {}).get('m_ChapterId') or 0)
    return cid if cid in CHAPTERS else 0


def entry_ticket(chapter_id):
    """Return the ticket to charge, or 0 when this account has no usable key.

    Secret-realm stages remain playable in local installs that have no chapter
    or permanent keys; when a key exists, successful clears still consume it.
    """
    if free_entry.ticket_free():
        return 0
    return E.chapter_ticket(chapter_id)


def fights():
    root = us.equip_secret()
    saved = root.setdefault('fights', {})
    cutoff = us.now() - 2 * 86400
    for key in list(saved):
        if saved[key].get('started', 0) < cutoff:
            del saved[key]
    return saved


def gate(sid, scene=0):
    require_entry(E.is_open(), 3249, 'feature locked')
    period = E.current_period()
    now = us.now()
    require_entry(period and period['iBeginTime'] < now < period['iEndTime'] and
                  chapter(sid) in period['iChapterList'], 3256, 'chapter not in active period')
    row = cfg469.stage(sid)
    previous = E._pre_ids(row)
    passed = [gamedata.stage_score(p) > 0 for p in previous if p]
    either = len(passed) > 1 and int(row.get('m_PreStageOrConditions') or 0) == 1
    require_entry(not passed or (any(passed) if either else all(passed)), 3249,
                  'prerequisite stages not cleared: %s' % previous)
    require_entry(scene in (0, 1, 2), 3201, 'unsupported battle mode')
    require_entry(scene != 2 or gamedata.stage_score(sid) > 0, 3249, 'sweep requires prior clear')
    require_entry(E.challenge_left(period) > 0, 1200,
                  'period challenge limit reached: %d/%d' %
                  (E.challenge_used(period), E.challenge_limit(period)))
    require_entry(free_entry.ticket_free() or entry_ticket(chapter(sid)), 1200,
                  'chapter and permanent keys unavailable')
    return period


def guarded(op, fn):
    @functools.wraps(fn)
    def call(ctx):
        with S.LOCK:
            saved, original = copy.deepcopy(gamedata.doc()), copy.deepcopy(ctx)
            try:
                result = fn(ctx)
                if ctx.get('energy_deny'):
                    raise S.GuildError(1200)
                gamedata.flush()
                return result
            except S.GuildError as exc:
                code = exc.code
                reason = getattr(exc, 'reason', 'settlement or resource validation failed')
            except Exception as exc:
                print('[equip_dungeon] op=%d failed: %r' % (op, exc))
                code = 3201
                reason = 'internal error: %s' % type(exc).__name__
            gamedata.doc().clear()
            gamedata.doc().update(saved)
            gamedata.flush()
            ctx.clear()
            ctx.update(original)
            ctx['response_code'] = code
            return proto2.enc_wrap(op + 1, {}), 'Equipment dungeon rejected %d: %s' % (code, reason)
    return call


def start(ctx, original, restart=False):
    fields = S.fields(ctx)
    prior = ctx.get('fight') or {}
    sid = S.number(fields, 0) or int(prior.get('stage') or 0)
    scene = S.number(fields, 3 if restart else 11, int(prior.get('scene') or 0) if restart else 0)
    period = gate(sid, scene)
    practice = bool(S.number(fields, 4)) if not restart else bool(
        fights().get(str(prior.get('uid')), {}).get('practice'))
    if not restart:
        ctx.pop('fight', None)
    result = original(ctx)
    issued = ctx.get('fight') or {}
    require_entry(issued.get('stage') == sid and issued.get('uid') and issued.get('heroes') and
                  issued.get('scene', 0) == scene, int(ctx.get('response_code') or 1200),
                  'shared stage entry did not issue fight: %s' % result[1])
    key = str(issued['uid'])
    existing = fights().get(key)
    if existing:
        S.require(existing['stage'] == sid and existing['uid'] == us.my_uid() and
                  existing['zone'] == us.my_zone() and existing['period'] == period['m_ID'] and
                  existing['scene'] == scene and existing['practice'] == practice and
                  'result' not in existing, 1358)
    else:
        fights()[key] = dict(stage=sid, uid=us.my_uid(), zone=us.my_zone(),
                             period=period['m_ID'], scene=scene, practice=practice,
                             ticket=entry_ticket(chapter(sid)), started=us.now())
    return result


def finish(ctx, original):
    fields = S.fields(ctx)
    payload = S.core()._sub(fields, 1)
    sid, uid = S.number(payload, 0), S.number(payload, 8)
    record = fights().get(str(uid))
    S.require(record and record['stage'] == sid and record['uid'] == us.my_uid() and
              record['zone'] == us.my_zone())
    score, scene = S.number(payload, 1), S.number(fields, 2)
    S.require(0 <= score <= 3 and scene == record['scene'])
    signature = [score, scene, S.number(payload, 16)]
    if 'result' in record:
        S.require(record['result'] == signature, 1358)
        return bytes.fromhex(record['reply']), 'Equipment dungeon duplicate settlement'
    period = E.current_period()
    S.require(period and record['period'] == period['m_ID'] and
              period['iBeginTime'] < us.now() < period['iEndTime'], 3256)
    if record['practice'] or signature[2] or score == 0:
        body = proto2.enc_wrap(10606, {'stSC': {'iStageId': sid, 'iScore': proto2.force0(score)},
                                     'iFightSceneType': scene})
        record.update(result=signature, reply=body.hex())
        return body, 'Equipment dungeon practice or failed fight, no rewards'
    gate(sid, scene)
    E.sync_period(period)
    paid = 0
    ticket = int(record.get('ticket') or 0)
    if ticket:
        paid = ticket if gamedata.spend_item(ticket, 1) else 0
        S.require(paid, 1200)
    ctx['_equip_dungeon_settlement'] = True
    # The shared handler serializes the reply before returning. Advance inside
    # this transaction so its authoritative counters include this last clear.
    state = us.equip_secret()
    state['challengeTimes'] = E.challenge_used(period) + 1
    # The existing stage pipeline owns all configured drops, first-clear
    # rewards, hero experience and equipment instance construction.
    equipment_before = len(gamedata.equips())
    result = original(ctx)
    settled = ctx.get('finish') or {}
    S.require(settled.get('stage') == sid and int(settled.get('score') or 0) > 0)
    S.require(len(gamedata.equips()) > equipment_before, 3201)
    state['lastChallenge'] = us.now()
    for buff in E.stage_buffs(sid):
        state.setdefault('buff', {}).setdefault(str(buff), us.now())
    if paid:
        import builders
        ctx.setdefault('union_service_push', []).extend(builders.reward_pushes([(paid, -1)]))
    record.update(result=signature, reply=result[0].hex(), ticket=paid)
    ctx.pop('_equip_dungeon_settlement', None)
    return result


def install(handlers):
    old_start, old_restart, old_finish = (handlers[op] for op in (10603, 10617, 10605))
    begin = guarded(10603, functools.partial(start, original=old_start))
    again = guarded(10617, functools.partial(start, original=old_restart, restart=True))
    end = guarded(10605, functools.partial(finish, original=old_finish))
    handlers[10603] = lambda ctx: begin(ctx) if chapter(S.number(S.fields(ctx), 0)) else old_start(ctx)
    handlers[10617] = lambda ctx: again(ctx) if chapter(S.number(S.fields(ctx), 0) or
        (ctx.get('fight') or {}).get('stage', 0)) else old_restart(ctx)
    handlers[10605] = lambda ctx: end(ctx) if chapter(S.number(
        S.core()._sub(S.fields(ctx), 1), 0)) else old_finish(ctx)
