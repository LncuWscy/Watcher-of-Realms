"""Guild daily/weekly quests backed by real actions since guild membership."""
import functools

import builders
import cfg469
import gamedata
import proto2
import questcfg
import union_service as S
import union_state as us

TYPES = (58, 59)


@functools.lru_cache(maxsize=1)
def chapters():
    return {int(row['m_ChapterId']): int(row['m_ChapterTypeId']) for row in cfg469.chapters(False)}


def is_guild(qid):
    return int((questcfg.quest(qid) or {}).get('m_QuestType') or 0) in TYPES


def condition(qid):
    parsed = questcfg.parse_cond_text(questcfg.quest(qid).get('m_QuestComplete'))
    if len(parsed) != 1:
        return 'unsupported', None, 1
    cid, params = parsed[0]
    if cid in (12004, 12005):
        return 'chapter', tuple(params[0]), int(params[1])
    if cid == 16800:
        return 'stage_range', tuple(params[0]), int(params[1])
    if cid in (18100, 18200, 19003, 10105, 43301, 37600, 37601):
        event = {18100: 'sign', 18200: 'dragon', 19003: 'enhance',
                 10105: 'clear', 43301: 'titan', 37600: 'donate', 37601: 'donate'}[cid]
        return event, None, int(params[0])
    if cid == 22101 and int(params[0]) == 210:
        return 'shop', None, int(params[1])
    if cid in (19600, 30301):
        return 'arena' if cid == 19600 else 'gvg', None, int(params[1])
    return 'unsupported', cid, 1


@functools.lru_cache(maxsize=1)
def active_ids():
    # The client ships retired versions of the same guild objective. Retain
    # its latest definition per period/event/filter, not duplicate old rewards.
    groups = {}
    for qtype in TYPES:
        for qid in questcfg.all_of_type(qtype):
            if questcfg.retired(qid):
                continue
            event, filt, _target = condition(qid)
            if event == 'unsupported':
                continue
            key = qtype, event, filt
            groups[key] = max(qid, groups.get(key, 0))
    return tuple(sorted(groups.values()))


def state():
    q = us.union().setdefault('quest', {})
    if q.get('day') != us.day_index():
        q['day'] = us.day_index()
        q['daily'] = {}
        q['dirty'] = True
    if q.get('week') != us.week_index():
        q['week'] = us.week_index()
        q['weekly'] = {}
        q['dirty'] = True
        us.union()['meta']['weekStartLevel'] = int(us.union().get('level') or 1)
    return q


def period(qid):
    daily = int(questcfg.quest(qid)['m_QuestType']) == 59
    return ('daily', 'd:%d' % us.day_index()) if daily else ('weekly', 'w:%d' % us.week_index())


def claimed(qid):
    return S.personal().get('guildQuestClaims', {}).get(str(qid)) == period(qid)[1]


def status(qid):
    bucket, _marker = period(qid)
    event, filt, target = condition(qid)
    counts = state()[bucket]
    locked = (event in ('arena', 'gvg', 'unsupported') or not S.member()
              or (event == 'donate' and not S.raise_unlocked()))
    # Unsupported multiplayer combat must not become completable by a client
    # report or by merely opening its page.
    if event == 'chapter':
        cur = sum(int(counts.get('chapters', {}).get(str(i), 0)) for i in filt)
    elif event == 'stage_range':
        low, high = min(filt), max(filt)
        cur = sum(int(n) for sid, n in counts.get('stages', {}).items() if low <= int(sid) <= high)
    else:
        cur = int(counts.get(event) or 0)
    current = min(cur, target)
    value = 3 if claimed(qid) else 0 if locked else 2 if cur >= target else 1
    return {'qid': qid, 'state': value, 'cur': current, 'target': target,
            'steps': [current], 'conds': []}


def rows():
    if not S.member():
        return []
    return [status(qid) for qid in active_ids()
            if (condition(qid)[0] != 'donate' or S.raise_unlocked())
            and not (int(questcfg.quest(qid)['m_QuestType']) == 59 and claimed(qid))]


def publish(ctx, full=False):
    if not S.member():
        return
    q = state()
    if not full and not q.get('dirty'):
        return
    import quest_handlers
    current = rows()
    visible = {r['qid'] for r in current}
    hidden = [qid for qid in active_ids() if qid not in visible]
    # Preserve the native completion marker before removing daily rows.
    # The local UI patch also invalidates the native sorted daily list.
    removed_claims = [status(qid) for qid in hidden
                      if int(questcfg.quest(qid)['m_QuestType']) == 59 and claimed(qid)]
    values = [quest_handlers.quest_row(r) for r in current + removed_claims]
    S.add_push(ctx, 20140, {'vCmdQuestInfoList': values}, 'Guild quest progress')
    if hidden:
        S.add_push(ctx, 20172, {'vQuestIds': hidden}, 'Remove gated or claimed daily guild quests')
    q['dirty'] = False
    us.mark()


def login(ctx):
    q = state()
    if not q['daily'].get('sign'):
        event('sign')
    publish(ctx, full=True)


def event(name, amount=1, stage_id=0, action=None):
    if not S.member() or amount <= 0:
        return False
    with S.LOCK:
        q = state()
        if action:
            actions = q.setdefault('actions', [])
            if action in actions:
                return False
            actions.append(action)
            del actions[:-512]
        for bucket in ('daily', 'weekly'):
            counts = q[bucket]
            counts[name] = int(counts.get(name) or 0) + int(amount)
            if stage_id:
                stage = cfg469.stage(stage_id) or {}
                stage_counts = counts.setdefault('stages', {})
                stage_counts[str(stage_id)] = int(stage_counts.get(str(stage_id), 0)) + int(amount)
                chapter_counts = counts.setdefault('chapters', {})
                key = str(chapters().get(int(stage.get('m_ChapterId') or 0), 0))
                chapter_counts[key] = int(chapter_counts.get(key, 0)) + int(amount)
        q['dirty'] = True
        us.mark()
        return True


def on_handled(op, ctx):
    if int(op) != 10605 or ctx.get('response_code') or not S.member():
        return
    finish = ctx.get('finish') or {}
    # Successful ordinary settlements omit win; defeats explicitly set False.
    if not finish or finish.get('win') is False or int(finish.get('score') or 0) <= 0:
        return
    payload = S.core()._sub(S.fields(ctx), 1)
    uid = S.number(payload, 8) or int((ctx.get('fight') or {}).get('uid') or 0)
    sid = int(finish.get('base') or finish.get('stage') or 0)
    if uid and sid:
        event('clear', stage_id=sid, action='clear:%d' % uid)
        if sid == S.RAISE_UNLOCK_STAGE and finish.get('first_clear') and S.raise_unlocked():
            import handlers
            body, _label = handlers.h_act_list({})
            ctx.setdefault('union_service_push', []).append(
                (50002, body, 'Guild donation unlock activity refresh'))
            S.add_push(ctx, 20211, {'vRaiseField': S.raise_rows()}, 'Guild donation unlock offers')


def claim(ctx, qid):
    S.require(qid in active_ids(), 3201)
    row = status(qid)
    S.require(row['state'] != 3, 1311)
    S.require(row['state'] == 2, 1074)
    reward = questcfg.rewards(qid)
    S.require(reward, 1074)
    S.personal().setdefault('guildQuestClaims', {})[str(qid)] = period(qid)[1]
    granted = S.grant(ctx, [(i, n) for i, n, _ in reward])
    reward = [(i, n, param) for (i, n), (_, _, param) in zip(granted, reward)]
    import quest_progress
    quest_progress.record('guild_quest', quest_type=int(questcfg.quest(qid)['m_QuestType']))
    us.union()['weekQuestExp'] = int(us.union().get('weekQuestExp') or 0) + sum(n for i, n, _ in reward if i == 12)
    state()['dirty'] = True
    publish(ctx)
    ctx['union_quest_claimed'] = True
    return reward


def h_take(ctx):
    qid = S.number(S.fields(ctx), 0)
    reward = claim(ctx, qid)
    return builders.quest_take_sc(qid, [builders.item(i, n, p) for i, n, p in reward],
                                  S.number(S.fields(ctx), 1)), 'Guild quest claimed %d' % qid


def take(ctx):
    return S.guarded(10503, h_take)(ctx)


def h_sign(ctx):
    S.require(not state()['daily'].get('sign'), 1311)
    event('sign')
    publish(ctx)
    return S.response(ctx, 21445)
