"""Soldier-only training, GVE and tower battles; normal hero stages are untouched."""
from functools import lru_cache
import re
import time

import cfg469
import gamedata as G
import proto2 as P
import soldier as S
import soldier_tower as T
import union_state as U


@lru_cache(None)
def stages():
    return {int(r['m_StageId']): r for r in S.rows('Stage')
            if int(r['m_ChapterId']) in (6301, 6601, 6701, 6801, 7501)}


@lru_cache(None)
def growing():
    return {int(r['m_Id']): r for r in S.rows('HeroGrowing')}


def _numbers(value):
    return [int(x) for x in re.findall(r'-?\d+', str(value or ''))]


def fixed_roster(stage):
    if int(stage.get('m_RestrictHeros') or 0) != 1:
        return {}
    values = _numbers(stage.get('m_StageHero'))
    if len(values) % 2:
        raise ValueError('invalid configured soldier roster')
    return dict(zip(values[::2], values[1::2]))


def _entry(stage):
    sid = int(stage['m_StageId'])
    import feature_gates
    gate_error = feature_gates.stage_entry_denial(sid)
    if gate_error:
        raise ValueError(gate_error)
    if int(stage['m_ChapterId']) == 7501:
        row = T._by_stage().get(sid)
        if not row or row['layer'] > T.max_pass_layer() + 1:
            raise ValueError('clear the previous soldier tower layer first')
    previous = int(stage.get('m_PreStageId') or 0)
    if previous and G.stage_score(previous) <= 0:
        raise ValueError('clear the previous soldier stage first')
    if int(stage['m_ChapterId']) == 6701 and G.stage_score(6601010) <= 0:
        raise ValueError('clear the GVE campaign before repeat battles')
    chapter = int(stage['m_ChapterId'])
    limit = next((int(r.get('m_DailyCount') or 0) for r in S.rows('Chapter')
                  if int(r['m_ChapterId']) == chapter), 0)
    if limit and daily_counts().get(str(chapter), 0) >= limit:
        raise ValueError('daily soldier chapter limit reached')


def daily_counts():
    today = time.strftime('%Y-%m-%d')
    daily = S.state().setdefault('daily', {'day': today, 'counts': {}})
    if daily['day'] != today:
        daily.update(day=today, counts={})
    return daily['counts']


def _fixed_fight(sid, grow_id):
    cfg = growing().get(grow_id)
    if sid not in S.army() or not cfg:
        raise ValueError('missing configured soldier or growth row')
    level = int(cfg.get('m_HeroLevel') or 1)
    attrs = dict(S.pairs(S.levels()[(sid, level)]['m_ArmyAttr'], '/'))
    attrs.update({int(i): int(n) for i, n in cfg['m_Attributes']})
    attrs.setdefault(8, int(S.units()[sid].get('m_BaseSpeed') or 1000))
    attrs.setdefault(47, int(S.units()[sid].get('m_Speed') or 0))
    return {'iId': sid, 'iLevel': level, 'mAttr': attrs,
            'vSkills': S.skills(sid, level), 'iPower': S.power(attrs, sid, level)}


def _owned_fight(sid):
    s = S.own(sid)
    if not s:
        raise ValueError('soldier is not owned')
    attrs = S.attributes(sid, s)
    return {'iId': sid, 'iLevel': int(s['iLevel']), 'mAttr': attrs,
            'vSkills': S.skills(sid, int(s['iLevel'])), 'iPower': S.power(attrs, sid, int(s['iLevel']))}


def _opponent(stage):
    import battle_attr
    cfg = next((r for r in S.rows('GVGHeroRobotTeam')
                if int(r['m_Id']) == int(stage.get('m_GVGHeroRobot') or 0)), None)
    if not cfg:
        raise ValueError('missing configured soldier battle defenders')
    fights, placements = [], []
    for slot in range(1, 11):
        values = _numbers(cfg.get('m_Hero%d' % slot))
        if not values:
            continue
        base, grow_id, x, y, face, squad = values
        grow = growing()[grow_id]
        level = int(grow.get('m_HeroLevel') or 1)
        star = max(int(S.units()[base].get('m_Quality') or 1), int(grow.get('m_AdvancedLevel') or 0))
        attrs = battle_attr.attrs_for(base, star=star, level=level,
                                     sublim=int(grow.get('m_AdvancedLevel') or 0))
        # GVGHeroRobotTeam references HeroGrowing's explicit combat overrides.
        attrs.update({int(i): int(n) for i, n in grow.get('m_Attributes', [])})
        hid = 800000000 + slot
        skills = list(S.units()[base].get('m_HeroSkillNotLevelupList') or [])
        skills += list(S.units()[base].get('m_HeroSkillLevelupList') or [])
        fights.append({'iHeroId': hid, 'iBaseId': base, 'iLevel': level,
            'iStarLevel': star, 'iSublimLevel': int(grow.get('m_AdvancedLevel') or 0),
            'iAwakeningFlag': (1 << int(grow.get('m_AwakenLevel') or 0)) - 1,
            'mAttr': attrs, 'iSquadId': squad,
            'mSkillLevel': {int(i): max(1, int(grow.get('m_SkillLevel') or 1)) for i in skills},
            'iPower': battle_attr.power_for(base, star=star, level=level)})
        placements.append({'iHeroId': hid, 'iPosX': x, 'iPosY': y, 'iFaceType': face})
    if not fights:
        raise ValueError('empty configured soldier battle defenders')
    return fights, placements


def start(ctx, sid):
    def action():
        stage = stages()[sid]
        _entry(stage)
        fs = S.top(ctx)
        if S.arg(fs, 11) or S.arg(fs, 6):
            raise ValueError('soldier stages require a normal challenge')
        tid = S.arg(fs, 1, 1)
        fixed = fixed_roster(stage)
        selected = [int(x.value) if hasattr(x, 'value') else int(x) for x in S.vector(fs, 13)]
        if fixed:
            selected = selected or list(fixed)[:8]
            if any(i not in fixed for i in selected):
                raise ValueError('soldier not available in this configured challenge')
            fights = [_fixed_fight(i, fixed[i]) for i in selected]
        else:
            saved = S.state()['teams'].get(str(tid), [])
            selected = saved or selected
            fights = [_owned_fight(i) for i in selected]
        if not fights or len({S.main_id(i) for i in selected}) != len(selected):
            raise ValueError('empty or duplicate soldier battle team')
        if len(fights) > 8:
            raise ValueError('too many soldiers')
        opponents, placement = _opponent(stage)
        counter = int(S.state().get('nextFight', 0)) + 1
        S.state()['nextFight'] = counter
        fight_uid = 700000000000 + counter
        uid, enemy = U.my_uid(), 800000000
        info = {'iStageId': sid, 'iRoleUid': uid, 'iFightUid': fight_uid,
                'iTeamId': tid, 'mEmbattleSoldierData': {uid: fights},
                'mOpponentHeroFight': {enemy: opponents}, 'mEmbattleData': {enemy: placement},
                'iTeamPower': sum(x['iPower'] for x in fights)}
        body = P.enc_wrap(10604, {'iId': sid, 'stInfo': info,
                                  'iChapterTeamId': tid, 'iDeployNum': len(fights)})
        energy = G.spend_stage_energy(sid, fight_uid=fight_uid)
        if not energy.get('ok'):
            raise ValueError('insufficient stage entry resources')
        pending = S.state().setdefault('battles', {})
        key = '%s:%s:%s' % (ctx.get('seq', 0), sid, tid)
        previous = ctx.get('_soldier_start') or {}
        if previous.get('key') == key and str(previous.get('uid')) in pending:
            # A duplicate request must not mint a second payable battle.
            raise ValueError('soldier challenge already started')
        brief = [{'uiSoldierId': f['iId'], 'uiLevel': f['iLevel']} for f in fights]
        pending[str(fight_uid)] = {'stage': sid, 'soldiers': brief, 'created': int(time.time())}
        while len(pending) > 64:
            pending.pop(next(iter(pending)))
        ctx['_soldier_start'] = {'key': key, 'uid': fight_uid}
        ctx['fight'] = {'stage': sid, 'uid': fight_uid, 'heroes': [],
                        'soldiers': brief, 'scene': 0, 'soldierBattle': True}
        ctx['energy'] = energy
        return body
    return S._run(ctx, 10604, action)


def finish(ctx, sid):
    def action():
        fs = S.top(ctx)
        nested = next((f.value for f in fs if f.tag == 1 and f.typ == 7), [])
        if not nested or S.arg(fs, 2):
            raise ValueError('invalid soldier settlement')
        fight_uid = S.arg(nested, 8) or int((ctx.get('fight') or {}).get('uid') or 0)
        pending = S.state().setdefault('battles', {})
        battle = pending.get(str(fight_uid))
        if not battle or int(battle['stage']) != sid:
            raise ValueError('no matching unfinished soldier challenge')
        score = max(0, min(3, S.arg(nested, 1)))
        first, star, normal, extra = [], [], [], []
        old = G.stage_score(sid)
        if score > 0:
            _entry(stages()[sid])
            reward = cfg469.stage_rewards(sid) or {}
            normal = list(reward.get('common_drop') or [])
            first = list(reward.get('first_drop') or []) if old <= 0 else []
            star = list(reward.get('first_three_star_drop') or []) if old < 3 and score >= 3 else []
            extra = list(reward.get('drop_group_items') or [])
            if not any(i == 1 for i, _ in normal) and reward.get('coin'):
                normal.append((1, int(reward['coin'])))
            if reward.get('cmd_exp'):
                normal.append((2, int(reward['cmd_exp'])))
            S._grant(ctx, normal + first + star + extra)
            G.set_stage_score(sid, score)
            chapter = str(stages()[sid]['m_ChapterId'])
            counts = daily_counts()
            counts[chapter] = int(counts.get(chapter, 0)) + 1
            if sid in T._by_stage():
                result = T.on_stage_finish(sid)
                if result and result['advanced']:
                    T.st()['myMaxLayerUsedSoldier'] = battle['soldiers']
                    T.st()['firstPassTime'] = int(time.time())
        del pending[str(fight_uid)]
        ctx.pop('fight', None)
        ctx['finish'] = {'stage': sid, 'score': score, 'win': score > 0, 'reward': [],
                         'exp': [], 'coin': 0, 'cmd_exp': 0}
        def rewards(values):
            return [{'iID': i, 'iNum': n} for i, n in values]
        return P.enc_wrap(10606, {'stSC': S.force({'iStageId': sid, 'iScore': score,
            'bFirst3Star': old < 3 and score >= 3, 'vReward': rewards(normal),
            'v3FirstDoneReward': rewards(first), 'v3StarReward': rewards(star),
            'v3DropReward': rewards(extra), 'iKillEnemyNum': S.arg(nested, 3),
            'uiPassWave': S.arg(nested, 41),
            'mChapterChallengeTimes': {int(i): n for i, n in daily_counts().items()}}),
            'iFightSceneType': P.force0(0)})
    return S._run(ctx, 10606, action)


def install(handlers):
    original_start, original_finish = handlers[10603], handlers[10605]
    def wrapped_start(ctx):
        sid = S.arg(S.top(ctx), 0)
        return start(ctx, sid) if sid in stages() else original_start(ctx)
    def wrapped_finish(ctx):
        fs = S.top(ctx)
        nested = next((f.value for f in fs if f.tag == 1 and f.typ == 7), [])
        sid = S.arg(nested, 0) or int((ctx.get('fight') or {}).get('stage') or 0)
        return finish(ctx, sid) if sid in stages() else original_finish(ctx)
    handlers[10603], handlers[10605] = wrapped_start, wrapped_finish
