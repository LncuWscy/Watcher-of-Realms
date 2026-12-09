"""Campaign trials (chapter type 13), using native loan heroes and team 4.

The shipped MainLineChallengeTeamId is 4; its members are base IDs, not owned
hero UIDs. Keep this formation and its battles out of the ordinary hero team.
"""
import copy
from functools import lru_cache
import os
import time

import battle_attr
import cfg469
import gamedata as G
import hero_cfg
import hero_power
import proto2 as P
import union_cfg as C
from sdp import parse_struct, T_SBEG

KEY = 'mainline_trial'
TEAM_ID = 4
FUNCTION_ID = 217


@lru_cache(None)
def campaign():
    return {int(r['m_StageID']): r for r in C.dicts('NewMainCampaign')}


@lru_cache(None)
def chapters():
    return {int(r['m_ChapterId']): r for r in C.dicts('Chapter')
            if int(r.get('m_ChapterTypeId') or 0) == 13}


@lru_cache(None)
def stages():
    # 1301014 is an orphan (chapter 0), not a fourteenth 3-star stage.
    return {int(r['m_StageId']): r for r in C.dicts('Stage')
            if int(r['m_StageId']) in campaign()
            and int(r.get('m_ChapterId') or 0) in chapters()
            and int(r.get('m_StageWaveId') or 0) > 0}


@lru_cache(None)
def unlock_stage():
    return next(int(r['m_Paramter']) for r in C.dicts('CommonConfig')
                if r['m_Config'] == 'uiMainStoryExtendUnlockStageId')


def candidates(sid):
    return [int(x) for x in campaign()[sid]['m_HeroID'].split(',') if x.strip()]


def is_trial(sid):
    return int(sid) in campaign()


def state():
    return G.doc().setdefault(KEY, {})


def unlock_timestamp(persist=True):
    if G.stage_score(unlock_stage()) <= 0:
        return 0
    with G._lock:
        s = state()
        if not int(s.get('unlockTs') or 0):
            s['unlockTs'] = int(time.time())
            if persist:
                G.flush()
        return int(s['unlockTs'])


def team():
    return [tuple(int(x) for x in row) for row in
            (G.doc().get(KEY) or {}).get('team', [])]


def _validate_team(members, allowed, limit=10, allow_empty=False):
    if (not members and not allow_empty) or len(members) > limit:
        raise ValueError('select 1..%d trial heroes' % limit)
    seen, squads, lords = set(), {1: 0, 2: 0}, set()
    for base, squad, lord in members:
        if base not in allowed or base in seen or squad not in squads or lord not in (0, 1):
            raise ValueError('invalid or duplicate trial hero / squad')
        seen.add(base)
        squads[squad] += 1
        if squads[squad] > 5:
            raise ValueError('a trial squad supports at most five heroes')
        if lord:
            if squad in lords or not hero_cfg.hero_lord_faction(base):
                raise ValueError('invalid trial lord position')
            lords.add(squad)


def save_team(members):
    if not unlock_timestamp(persist=False):
        raise ValueError('clear N8-14 to unlock campaign trials')
    allowed = {base for sid in stages() for base in candidates(sid)}
    _validate_team(members, allowed, allow_empty=True)
    state()['team'] = [list(row) for row in members]


def wire_teams(ordinary):
    rows = [(tid, members) for tid, members in ordinary if tid != TEAM_ID]
    rows.append((TEAM_ID, team()))
    return [{'iTeamId': tid, 'vHeroId': [
        {'iHeroId': base, 'iSquadId': squad, 'iLordPosition': lord}
        for base, squad, lord in members]} for tid, members in rows]


def _top(ctx):
    fs, _ = parse_struct(ctx.get('cs') or b'\x70\x80')
    return fs[0].value if len(fs) == 1 and fs[0].typ == T_SBEG else fs


def _arg(fs, tag, default=0):
    return next((int(f.value) for f in fs if f.tag == tag), default)


def transaction(ctx, op, action):
    with G._lock:
        doc = G.doc()
        before, context = copy.deepcopy(doc), copy.deepcopy(ctx)
        try:
            result = action()
            if doc != before:
                G.flush()
            return result, 'MainLineTrial_SC(%d)' % op
        except Exception as exc:
            doc.clear()
            doc.update(before)
            ctx.clear()
            ctx.update(context)
            ctx['response_code'] = 1
            return P.enc_wrap(op, {}), 'MainLineTrial denied: %s' % exc


def _entry(sid):
    if sid not in stages():
        raise ValueError('unknown campaign trial')
    ts = unlock_timestamp(persist=False)
    if not ts:
        raise ValueError('clear N8-14 to unlock campaign trials')
    if time.time() < ts + int(campaign()[sid].get('m_UnlockTime') or 0) * 86400:
        raise ValueError('trial is not available yet')
    stage = stages()[sid]
    chapter = chapters()[int(stage['m_ChapterId'])]
    for previous in (stage.get('m_PreStageId'), chapter.get('m_PreStageId')):
        if previous and G.stage_score(int(previous)) <= 0:
            raise ValueError('clear the previous campaign trial first')
    return stage


@lru_cache(None)
def growth():
    return {int(r['m_Id']): r for r in C.dicts('HeroGrowing')}


def hero_fight(base, grow_id):
    grow = growth()[grow_id]
    level = int(grow['m_HeroLevel'])
    star = next((s for s in sorted(hero_cfg.valid_stars(base))
                 if hero_cfg.level_cap(s) >= level), 0)
    sublim = int(grow['m_AdvancedLevel'])
    # 1000 means use the source hero's awakening, not 1000 awakenings. Native
    # loan candidates have m_iHeroID=-1 / m_AwakeningFlag=0, hence zero here.
    awakening = int(grow.get('m_AwakenLevel') or 0)
    flag = 0 if awakening >= 1000 else (1 << max(0, min(5, awakening))) - 1
    attrs = battle_attr.attrs_for(base, star=star, level=level, sublim=sublim)
    if not star or not attrs:
        raise ValueError('missing trial hero growth configuration')
    battle_attr.apply_development_attrs(attrs, hero_cfg.adv_attrs(base, sublim))
    battle_attr.apply_development_attrs(attrs, hero_cfg.awakening_attrs(base, flag))
    attrs.update({int(i): int(n) for i, n in grow.get('m_Attributes', [])})
    levels = {skill: int(grow.get('m_SkillLevel') or 1)
              for skill in hero_cfg.hero_skills(base)}
    skills = hero_cfg.battle_skills(base, sublim, flag)
    return {'iHeroId': base, 'iBaseId': base, 'iLevel': level,
            'iStarLevel': star, 'iSublimLevel': sublim,
            'iAwakeningFlag': flag, 'iSkinId': 0,
            'uiHeroShapeId': 0, 'bIsHiddenShape': 0,
            'mAttr': {int(k): int(v) for k, v in attrs.items()},
            'mSkillLevel': levels,
            'vSkills': [{'iID': i, 'iNum': n} for i, n in skills.items()],
            'iPower': hero_power.hero_power(base, star=star, level=level,
                sublim=sublim, awaken_flag=flag, skill_lvs=levels)}


def start(ctx, sid):
    def action():
        stage = _entry(sid)
        fs = _top(ctx)
        if _arg(fs, 1) != TEAM_ID or any(_arg(fs, t) for t in (4, 6, 8, 9, 11, 12)):
            raise ValueError('trials require their own team and a normal challenge')
        if any(f.tag in (3, 7, 13, 14, 16, 23, 24, 27, 28) for f in fs):
            raise ValueError('trial battle overrides and hired heroes are not allowed')
        members = team()
        # On stages 7..13 the client filters the saved formation to the new
        # candidate pool. Do the same without deleting the saved first-half team.
        allowed = set(candidates(sid))
        members = [m for m in members if m[0] in allowed]
        _validate_team(members, allowed, int(stage['m_HeroSquads']))
        request = next((f for f in fs if f.tag == 2), None)
        if request:
            echoed = [(_arg(f.value, 0), _arg(f.value, 1, 1), _arg(f.value, 2))
                      for f in request.value[1]]
            if echoed != members:
                raise ValueError('save the trial formation before starting')
        prior = ctx.get('_trial_start') or {}
        seq = int(ctx.get('seq') or 0)
        if seq and prior.get('seq') == seq and prior.get('stage') == sid:
            if str(prior['uid']) in state().get('battles', {}):
                return prior['body']
            raise ValueError('this challenge request has already been settled')
        fights = [hero_fight(base, int(stage['m_PerbuiltLv'])) for base, _, _ in members]
        from handlers import _apply_team_battle_context
        uid = int(os.environ.get('WOR_ROLE_UID', '10001'))
        lord, lord_levels = _apply_team_battle_context(fights, members, uid)
        for fight in fights:
            for key, value in list(fight.items()):
                if isinstance(value, (int, bool)) and value == 0:
                    fight[key] = P.force0(value)
        s = state()
        counter = int(s.get('nextFight') or 0) + 1
        fight_uid = 900000000000 + counter
        info = {'iStageId': sid, 'iRoleUid': uid, 'vHeroFight': fights,
                'iFightUid': fight_uid, 'iTeamId': TEAM_ID,
                'iTeamPower': sum(f['iPower'] for f in fights)}
        if lord:
            info.update(mmLordSkill=lord, mmLordSkillLevel=lord_levels)
        body = P.enc_wrap(10604, {'iId': sid, 'stInfo': info, 'iChapterTeamId': TEAM_ID,
                                  'iDeployNum': len(fights)})
        s['nextFight'] = counter
        battles = s.setdefault('battles', {})
        battles[str(fight_uid)] = {'stage': sid, 'created': int(time.time())}
        while len(battles) > 64:
            battles.pop(next(iter(battles)))
        ctx['_trial_start'] = {'seq': seq, 'stage': sid, 'uid': fight_uid, 'body': body}
        ctx['fight'] = {'stage': sid, 'uid': fight_uid, 'heroes': [],
                        'scene': 0, 'mainlineTrial': True}
        return body
    return transaction(ctx, 10604, action)


def finish(ctx, sid):
    def action():
        fs = _top(ctx)
        nested = next((f.value for f in fs if f.tag == 1 and f.typ == T_SBEG), [])
        fight_uid = _arg(nested, 8)
        battle = (G.doc().get(KEY) or {}).get('battles', {}).get(str(fight_uid))
        if (not battle or int(battle['stage']) != sid or sid not in stages()
                or _arg(fs, 2) or _arg(nested, 16)
                or _arg(nested, 11, TEAM_ID) != TEAM_ID):
            raise ValueError('no matching unfinished trial battle')
        score = _arg(nested, 1)
        if score not in (0, 1, 2, 3):
            raise ValueError('invalid trial score')
        old = G.stage_score(sid)
        first, stars = [], []
        if score:
            reward = cfg469.stage_rewards(sid) or {}
            first = list(reward.get('first_drop') or []) if old <= 0 else []
            stars = list(reward.get('first_three_star_drop') or []) if old < 3 and score == 3 else []
        def rewards(values):
            return [{'iID': i, 'iNum': n} for i, n in values]
        # Encode before mutating rewards or consuming the battle token.
        chapter = int(stages()[sid]['m_ChapterId'])
        total = sum(max(G.stage_score(i), score if i == sid else 0)
                    for i, row in stages().items() if int(row['m_ChapterId']) == chapter)
        body = P.enc_wrap(10606, {'stSC': {
            'iStageId': sid, 'iScore': P.force0(score),
            'bFirst3Star': P.force0(old < 3 and score == 3),
            'v3FirstDoneReward': rewards(first), 'v3StarReward': rewards(stars),
            'iChapterTotalScore': total, 'iKillEnemyNum': _arg(nested, 3),
            'uiPassWave': _arg(nested, 41)}, 'iFightSceneType': P.force0(0)})
        for iid, n in first + stars:
            G.add_item(iid, n)
        if score:
            G.set_stage_score(sid, score)
        del state()['battles'][str(fight_uid)]
        ctx.pop('fight', None)
        ctx['finish'] = {'stage': sid, 'base': sid, 'score': score, 'win': score > 0,
                         'first3': old < 3 and score == 3, 'first_clear': old <= 0 and score > 0,
                         'reward': first + stars, 'exp': [], 'coin': 0, 'cmd_exp': 0,
                         'diamond': 0, 'scene': 0}
        return body
    return transaction(ctx, 10606, action)


def install(handlers):
    """Route before the generic DLC wrapper touches its unrelated save bucket."""
    previous_start, previous_finish = handlers[10603], handlers[10605]
    def wrapped_start(ctx):
        sid = _arg(_top(ctx), 0)
        return start(ctx, sid) if is_trial(sid) else previous_start(ctx)
    def wrapped_finish(ctx):
        fs = _top(ctx)
        nested = next((f.value for f in fs if f.tag == 1 and f.typ == T_SBEG), [])
        sid = _arg(nested, 0) or int((ctx.get('fight') or {}).get('stage') or 0)
        if is_trial(sid) or (ctx.get('fight') or {}).get('mainlineTrial'):
            return finish(ctx, sid)
        return previous_finish(ctx)
    handlers[10603], handlers[10605] = wrapped_start, wrapped_finish
