"""Gallery of War: six-team runs, native score contexts and pending commits."""
import copy
import functools

import gamedata
import gallery_bossrush as legacy
import item_guard
import proto2
import union_cfg as cfg
import union_service as shared
import union_state as us
from sdp import T_MAP, T_POS, T_SBEG

TEAM_ID = 5401
TEAM_LIMIT = 6


def stages():
    return {int(r['m_StageId']) for r in cfg.dicts('GalleryActivityBase')}


def is_stage(sid):
    return int(sid) in stages()


def activity():
    return legacy.gallery_activity(us.now())


def point():
    return legacy.gallery_point_per_boss()


def score(records):
    return sum(int(r.get('uiScore') or 0) for r in records)


def state():
    g = us.dungeon()['gallery']
    if not g.get('version'):
        g['legacyBeforeRepair'] = copy.deepcopy(g)
        g.update(version=1, fights={}, revision=0, bestRecord=copy.deepcopy(g.get('record') or []))
        # The legacy pending row was also appended to record. Do not append it twice.
        g['pending'] = None
    for key, value in dict(issueId=0, bossProgressId=1, bossDamage=0, killNum=0, totalKill=0,
                           record=[], pending=None, bestRecord=[], bestScore=0, bestTime=0,
                           drawnReward=[], receipts={}, fights={}, revision=0, lastBossMaxHp=0).items():
        g.setdefault(key, value)
    act = activity()
    if act and int(g.get('issueId') or 0) != act['id']:
        if g.get('issueId'):
            g.setdefault('history', {})[str(g['issueId'])] = copy.deepcopy({
                k: v for k, v in g.items() if k not in ('history', 'legacyBeforeRepair', 'fights')})
        g.update(issueId=act['id'], bossProgressId=1, bossDamage=0, killNum=0, totalKill=0,
                 record=[], pending=None, bestRecord=[], bestScore=0, bestTime=0,
                 drawnReward=[], receipts={}, fights={}, lastBossMaxHp=0,
                 revision=g.get('revision', 0)+1)
    us.mark()
    return g


def gate(heroes=False):
    shared.require(legacy.enabled() and gamedata.stage_score(1008004) > 0, 3249)
    act = activity()
    shared.require(act is not None, 1)
    if heroes:
        limits = cfg.split_ints(shared.common('vHeroConditionRestriction'))
        shared.require(len(limits) == 3)
        count, level, sublim = limits
        shared.require(sum(int(h.get('iLevel') or 0) >= level
                           and int(h.get('iSublimLevel') or 0) >= sublim
                           for h in gamedata.heroes()) >= count, 3249)
    return act


def hp(g):
    return max(0, point() - int(g.get('bossDamage') or 0))


def status():
    g = state()
    active = activity() is not None and legacy.enabled() and gamedata.stage_score(1008004) > 0
    if not active:
        return {'uiIssueId': proto2.force0(0)}
    return {'uiIssueId': g['issueId'], 'uiCurrentBossProgressId': g['bossProgressId'],
            'ulCurrentBossHp': proto2.force0(hp(g)),
            'uiTotalKillBossNum': proto2.force0(g.get('totalKill', 0)),
            'vDrawnRewardId': g.get('drawnReward') or [], 'vRecord': g.get('record') or [],
            'stBestSnapshot': {'uiBestScoreTime': proto2.force0(g.get('bestTime', 0)),
                               'vRecord': g.get('bestRecord') or []}}


def response(op):
    return proto2.enc_wrap(op+1, {'stStatus': status()}), 'Gallery native status'


def guarded(op, fn):
    @functools.wraps(fn)
    def call(ctx):
        with shared.LOCK:
            key = (op, int(ctx.get('seq') or 0), ctx.get('cs'), (activity() or {}).get('id', 0))
            replies = ctx.setdefault('_gallery_rpc_replies', {})
            replayable = op in (31304, 31306, 31308, 31310) and key[1] > 0
            if replayable and key in replies:
                return replies[key]
            saved, original = copy.deepcopy(gamedata.doc()), copy.deepcopy(ctx)
            try:
                result = fn(ctx)
                gamedata.flush()
                if replayable:
                    replies[key] = result
                    while len(replies) > 64:
                        replies.pop(next(iter(replies)))
                return result
            except shared.GuildError as exc:
                code = exc.code
            except Exception as exc:
                print('[gallery_war] op=%s failed: %r' % (op, exc))
                code = 3201
            gamedata.doc().clear()
            gamedata.doc().update(saved)
            ctx.clear()
            ctx.update(original)
            ctx['response_code'] = code
            return proto2.enc_wrap(op+1, {}), 'Gallery rejected %s' % code
    return call


def profiles(fights):
    return [{'uiHeroId': h['iHeroId'], 'uiBaseId': h['iBaseId'],
             'uiLevel': h.get('iLevel', 0), 'uiStarLevel': h.get('iStarLevel', 0),
             'uiSublimLevel': h.get('iSublimLevel', 0),
             'uiAwakeningFlag': h.get('iAwakeningFlag', 0), 'uiSkinId': h.get('iSkinId', 0),
             'mSkillLevel': h.get('mSkillLevel') or {}, 'uiHeroShapeId': h.get('uiHeroShapeId', 0),
             'bIsHiddenShape': bool(h.get('bIsHiddenShape'))} for h in fights]


def start(ctx, info, fights):
    if not is_stage(info['iStageId']):
        return
    act = gate(heroes=True)
    g = state()
    shared.require(info['iStageId'] == act['stageId'])
    shared.require(len(g['record']) < TEAM_LIMIT and g['bossProgressId'] <= legacy.gallery_max_progress(act['stageId']), 3256)
    shared.require(info['iTeamId'] == TEAM_ID and fights, 1200)
    shared.require(not shared.number(shared.fields(ctx), 4)
                   and not shared.number(shared.fields(ctx), 6)
                   and not shared.number(shared.fields(ctx), 11), 3256)
    request = shared.core()._sub(shared.fields(ctx), 24)
    buff = shared.number(request, 2)
    shared.require(shared.number(request, 0) == act['id']
                   and shared.number(request, 1) == g['bossProgressId']
                   and shared.number(request, 3) == hp(g))
    shared.require(buff in act['buffIndex'] and any(int(r['m_Id']) == buff for r in cfg.dicts('GalleryBuff')))
    team = profiles(fights)
    ids, bases = [h['uiHeroId'] for h in team], [h['uiBaseId'] for h in team]
    shared.require(len(ids) == len(set(ids)) and len(bases) == len(set(bases)) and len(team) <= 6, 3256)
    used = [h for r in g['record'] for h in r.get('vHero') or []]
    shared.require(not any(h['uiHeroId'] in ids or h['uiBaseId'] in bases for h in used), 3256)
    # A fresh start discards the uncommitted preview, not a saved team.
    g['pending'] = None
    g['fights'] = {str(info['iFightUid']): {
        'issue': act['id'], 'uid': us.my_uid(), 'stage': info['iStageId'], 'revision': g['revision'],
        'before': {'progress': g['bossProgressId'], 'hp': hp(g), 'kills': g.get('totalKill', 0),
                   'lastMax': g.get('lastBossMaxHp', 0)},
        'team': team, 'buff': buff, 'index': len(g['record'])+1}}
    info['stGalleryOfWarStartContext'] = {
        'uiIssueId': act['id'], 'uiBossProgressId': g['bossProgressId'], 'uiBuffId': buff,
        'ulCurrentBossHp': hp(g), 'ulLastFightLastBossMaxHp': g.get('lastBossMaxHp', 0)}


def finish(ctx):
    act = gate()
    g = state()
    payload = shared.core()._sub(shared.fields(ctx), 1)
    sid, uid = shared.number(payload, 0), shared.number(payload, 8)
    fight = g['fights'].get(str(uid))
    shared.require(fight and fight['uid'] == us.my_uid() and fight['stage'] == sid
                   and fight['issue'] == act['id'] and fight['revision'] == g['revision'])
    shared.require(not shared.number(payload, 16))
    field = shared.core()._field(payload, 42)
    shared.require(field is not None and field.typ == T_SBEG)
    data = shared.core()._sub(payload, 42)
    kills, remain, maximum, points = (shared.number(data, tag) for tag in range(4))
    submitted = [kills, remain, maximum, points]
    if fight.get('result') is not None:
        shared.require(fight['result'] == submitted and g.get('pending') is not None, 1358)
        return finish_response(sid, g['pending'])
    before, per = fight['before'], point()
    cap = legacy.gallery_max_progress(act['stageId'])
    available = cap - before['progress'] + 1
    # Native GetGalleryOfWarSettlement returns GetCurrentBossRemainScore(),
    # not raw HP, and leaves currentBossMaxHp at zero (1.6.39 RVA 0x8948C0).
    shared.require(0 <= kills <= available and 0 <= remain <= per and maximum == 0)
    if remain > 0:
        expected = kills*per + before['hp'] - remain
    elif kills > 0:
        expected = (kills-1)*per + before['hp']
    else:
        expected = 0
    shared.require(expected >= 0 and points == expected)
    shared.require(points <= (available-1)*per + before['hp'])
    if kills == available:
        shared.require(remain == 0)
        after_hp = 0
    else:
        after_hp = remain if remain else (per if kills else before['hp'])
    boss_rows = []
    for index in range(kills):
        boss_rows.append({'uiBossId': before['progress']+index,
            'ulBeginHp': before['hp'] if index == 0 else per,
            'ulEndHp': 0, 'bKilled': True, 'ulBossMaxHp': maximum})
    if kills < available:
        boss_rows.append({'uiBossId': before['progress']+kills,
            'ulBeginHp': before['hp'] if kills == 0 else per,
            'ulEndHp': after_hp, 'bKilled': False, 'ulBossMaxHp': maximum})
    record = {'uiTeamIdx': fight['index'], 'uiScore': points,
              'uiChallengeTime': us.now(), 'uiBuffId': fight['buff'], 'vHero': fight['team'],
              'vBossProgress': boss_rows, 'uiKillBossNum': kills}
    record['_before'] = before
    record['mHeroDamageEx'] = hero_damage(payload, fight['team'])
    g['pending'] = {'stRecord': record, 'uiTotalKillBossNum': before['kills']+kills,
                    'uiAfterBossProgressId': before['progress']+kills,
                    'ulAfterBossHp': after_hp, '_lastMax': maximum, '_fight': str(uid)}
    fight['result'] = submitted
    return finish_response(sid, g['pending'])


def hero_damage(payload, team):
    outer = shared.core()._field(payload, 28)
    if outer is None:
        return {}
    shared.require(outer.typ == T_MAP)
    pairs = outer.value[1]
    owned = {h['uiHeroId'] for h in team}
    result = {}
    for offset in range(0, len(pairs), 2):
        role, values = pairs[offset:offset+2]
        shared.require(role.typ == T_POS and values.typ == T_MAP)
        if role.value != us.my_uid():
            continue
        rows = values.value[1]
        for index in range(0, len(rows), 2):
            hid, value = rows[index:index+2]
            shared.require(hid.typ == T_POS and hid.value in owned and value.typ == T_SBEG)
            damage = {f['name']: shared.number(value.value, f['tag'])
                      for f in proto2.struct_fields('CmdFightDamageDataEx')}
            shared.require(all(v >= 0 for v in damage.values()))
            result[str(hid.value)] = damage
    return result


def finish_response(sid, pending):
    return proto2.enc_wrap(10606, {'stSC': {'iStageId': sid,
        'stGalleryOfWarPendingSettlement': pending}}), 'Gallery pending settlement'


def h_save(ctx):
    gate()
    g = state()
    pending = g.get('pending')
    if pending:
        shared.require(len(g['record']) < TEAM_LIMIT)
        g['record'].append(copy.deepcopy(pending['stRecord']))
        g.update(bossProgressId=pending['uiAfterBossProgressId'],
                 bossDamage=point()-pending['ulAfterBossHp'], totalKill=pending['uiTotalKillBossNum'],
                 killNum=pending['uiTotalKillBossNum'], lastBossMaxHp=pending['_lastMax'])
        total = score(g['record'])
        if total > score(g.get('bestRecord') or []):
            g.update(bestRecord=copy.deepcopy(g['record']), bestScore=total, bestTime=us.now())
        g['pending'] = None
        g['revision'] += 1
        g['fights'] = {}
    return response(31304)


def h_retry(ctx):
    gate()
    g = state()
    if g.get('pending'):
        g['pending'] = None
    elif g['record']:
        last = g['record'][-1]
        shared.require(last.get('_before') is not None)
        before = last['_before']
        g['record'].pop()
        g.update(bossProgressId=before['progress'], bossDamage=point()-before['hp'],
                 totalKill=before['kills'], killNum=before['kills'], lastBossMaxHp=before['lastMax'])
    g['fights'] = {}
    g['revision'] += 1
    return response(31306)


def h_reset(ctx):
    gate()
    g = state()
    g.update(record=[], pending=None, bossProgressId=1, bossDamage=0, totalKill=0, killNum=0,
             lastBossMaxHp=0, fights={}, revision=g['revision']+1)
    return response(31308)


def h_reward(ctx):
    act = gate()
    g = state()
    rid = shared.number(shared.fields(ctx), 0)
    row = next((r for r in legacy.gallery_reward_rows(act['rewardGroup']) if r['id'] == rid), None)
    shared.require(row and rid not in g['drawnReward'] and score(g['bestRecord']) >= row['condition'], 1200)
    import shop_sys
    import shop_handlers
    grants = []
    for iid, count in row['items']:
        shared.require(item_guard.known(iid) and count > 0)
        kind, detail = shop_sys.grant(iid, count)
        grants.append({'itemId': iid, 'num': count, 'kind': kind, 'detail': detail})
    temp = {'shop_push': shop_handlers._grant_box(grants)}
    ctx.setdefault('union_service_push', []).extend(shop_handlers.pushes(0, temp))
    if temp.get('equip_push'):
        import equip_handlers
        ctx['union_service_push'].extend(equip_handlers.pushes(0, temp))
    g['drawnReward'].append(rid)
    g['receipts'][str(rid)] = {'items': row['items'], 'time': us.now()}
    return response(31310)


def h_rank(ctx, op):
    gate()
    shared.require(op != 31314 or shared.member(), 3227)
    g = state()
    records = g.get('bestRecord') or []
    unit = {'stProfile': {'stRole': shared.core()._player_dict(us.my_zone(), us.my_uid()),
                          'sName': us.my_name(), 'iLevel': us.my_level()},
            'stContent': {'uiBestScoreTime': g.get('bestTime', 0), 'vBestRecord': records}}
    return proto2.enc_wrap(op+1, {'vRankList': [unit] if records else [],
                                  'uiMyRank': proto2.force0(1 if records else 0)}), 'Gallery local rank'


def install(handlers):
    handlers.update({op: guarded(op, fn) for op, fn in {
        31302: lambda ctx: response(31302), 31304: h_save, 31306: h_retry,
        31308: h_reset, 31310: h_reward,
        31312: lambda ctx: h_rank(ctx, 31312), 31314: lambda ctx: h_rank(ctx, 31314)}.items()})
    old_start, old_finish = handlers[10603], handlers[10605]
    def begin(ctx):
        gate(heroes=True)
        shared.require(gamedata.team(TEAM_ID)[1], 1200)
        result = old_start(ctx)
        shared.require(not ctx.get('response_code') and not ctx.get('energy_deny'))
        return result
    begin = guarded(10603, begin)
    end = guarded(10605, finish)
    handlers[10603] = lambda ctx: (begin(ctx) if is_stage(shared.number(shared.fields(ctx), 0)) else old_start(ctx))
    handlers[10605] = lambda ctx: (end(ctx) if is_stage(shared.number(shared.core()._sub(shared.fields(ctx), 1), 0)) else old_finish(ctx))
    old_restart = handlers[10617]
    def restart(ctx):
        sid = shared.number(shared.fields(ctx), 0) or int((ctx.get('fight') or {}).get('stage') or 0)
        if is_stage(sid):
            ctx['response_code'] = 3256
            return proto2.enc_wrap(10618, {}), 'Gallery requires a new native start context'
        return old_restart(ctx)
    handlers[10617] = restart
