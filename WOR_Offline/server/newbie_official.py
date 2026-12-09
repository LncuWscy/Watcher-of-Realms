"""Captured official LoginTrailing and PhaseQuest activities, with local receipts."""
import copy
from datetime import datetime
import json
from pathlib import Path

import actserv
import gamedata
import proto2

HERE = Path(__file__).resolve().parent
CONFIG = json.loads((HERE / 'newbie_official_config.json').read_text(encoding='utf-8'))
DEFS = json.loads((HERE / 'newbie_official_defs.json').read_text(encoding='utf-8'))
SIGN, TRIAL = 2512221006, 2603021001
PHASES = CONFIG['activities'][str(TRIAL)]['common']['mDayConfig']
TASK_DAYS = {int(qid): int(day) for day, row in PHASES.items() for qid in row['vQuestIds']}


def register():
    proto2.ST().update(DEFS)
    for op, name in ((52051, 'Cmd_Act_LoginTrailing_DrawReward_CS'),
                     (52052, 'Cmd_Act_LoginTrailing_DrawReward_SC'),
                     (59301, 'Cmd_Act_PhaseQuest_Draw_CS'),
                     (59302, 'Cmd_Act_PhaseQuest_Draw_SC')):
        proto2.SC()[str(op)] = {'name': name, 'fields': DEFS[name]}


def now():
    import event_activity
    return event_activity._now()


def midnight(value):
    return (int(value) + 8 * 3600) // 86400 * 86400 - 8 * 3600


def store():
    row = gamedata.doc().setdefault('official_newbie_activities', {})
    if not row.get('start') and gamedata.stage_score(1001009) > 0:
        # These are different official activity IDs, not receipts for the old approximation.
        row.update(start=midnight(now()), sign_logins=[], sign_claimed=[],
                   phase_open={}, phase_claimed=[], big_claimed=False, source_version=1)
        gamedata.flush()
    return row


def active(aid, timestamp=None):
    timestamp = now() if timestamp is None else int(timestamp)
    begin = int(store().get('start') or 0)
    duration = {SIGN: 30, TRIAL: 14}.get(int(aid), 0)
    if not (begin and duration and begin <= timestamp < begin + duration * 86400):
        return False
    if int(aid) == TRIAL:
        return gamedata.stage_score(CONFIG['activities'][str(TRIAL)]['common']['iPassStage']) > 0
    return True


def _login():
    row = store()
    today = midnight(now())
    if active(SIGN) and today not in row['sign_logins']:
        row['sign_logins'].append(today)
        gamedata.flush()
    return row


def phases():
    import questcfg
    import questengine as qe
    row = store()
    opened = row.setdefault('phase_open', {})
    if not active(TRIAL):
        return opened
    for day in sorted(map(int, PHASES)):
        key = str(day)
        if key in opened:
            continue
        if day > 1:
            previous = PHASES[str(day - 1)]['vQuestIds']
            receipts = [qe.record(qid) or {} for qid in previous]
            if not all(rec.get('cl') for rec in receipts):
                break
            last_claim = max(int(rec.get('ts') or now()) for rec in receipts)
            if midnight(now()) <= midnight(last_claim):
                break
        baseline = {}
        for qid in PHASES[key]['vQuestIds']:
            for cond in questcfg.conds(qid):
                if cond['kind'] == 'c' and cond['key'] != 'energy_spend':
                    baseline[str(cond['cid'])] = qe.counter(cond['key'], cond['filter'], 'p', now())
        opened[key] = {'time': now(), 'baseline': baseline, 'actions': {}, 'seen': []}
        gamedata.flush()
        break
    return opened


def visible_quest_ids():
    if not active(TRIAL):
        return []
    opened = phases()
    return sorted(qid for qid, day in TASK_DAYS.items() if str(day) in opened)


def quest_visible(qid):
    if int(qid) not in TASK_DAYS:
        return None
    return int(qid) in visible_quest_ids()


def quest_locked(qid, timestamp=None):
    return int(qid) in TASK_DAYS and (not active(TRIAL, timestamp)
                                    or str(TASK_DAYS[int(qid)]) not in phases())


def quest_conditions(qid, timestamp=None):
    if int(qid) not in TASK_DAYS:
        return None
    import questcfg
    import questengine as qe
    timestamp = now() if timestamp is None else int(timestamp)
    phase = phases().get(str(TASK_DAYS[int(qid)]))
    out = []
    for cond in questcfg.conds(int(qid)):
        current, target = 0, max(1, int(cond['target']))
        if phase and active(TRIAL, timestamp):
            if cond['cid'] in (18201, 20704):
                key = 'guild_boss' if cond['cid'] == 18201 else 'tower_attempt'
                current = int(phase['actions'].get(key, 0))
            elif cond['key'] == 'login_days':
                current = 1
            elif cond['key'] == 'rank_tier':
                import basic_pvp
                current = basic_pvp.rank_id_for_score((gamedata.doc().get('basicPvp') or {}).get('score'))
            elif cond['key'] == 'energy_spend':
                # "Today's stamina" uses the quest reset day. A phase opened
                # before 05:00 must not subtract the previous day's baseline.
                current = qe.counter(cond['key'], cond['filter'], 'd', timestamp)
            elif cond['kind'] == 's':
                current = qe.state_value(cond['key'], target, cond['filter'], 132, timestamp,
                                         params=cond['params'], qid=qid)
            elif cond['kind'] == 'c':
                baseline = int(phase['baseline'].get(str(cond['cid']), 0))
                current = max(0, qe.counter(cond['key'], cond['filter'], 'p', timestamp) - baseline)
        out.append({'cid': cond['cid'], 'cur': int(current), 'target': target,
                    'ok': current >= target, 'kind': cond['kind'],
                    'desc': cond['desc'], 'key': cond['key']})
    return out


def record_action(key, action):
    import questengine as qe
    if not active(TRIAL):
        return
    for day, phase in phases().items():
        if all(qe.is_claimed(qid) for qid in PHASES[day]['vQuestIds']):
            continue
        receipt = '%s:%s' % (key, action)
        if receipt not in phase['seen']:
            phase['seen'].append(receipt)
            phase['actions'][key] = int(phase['actions'].get(key, 0)) + 1
            qe.mark_dirty(key)
            gamedata.flush()


def _status(aid):
    register()
    settle_expired()
    row = _login()
    if aid == SIGN:
        value = {'vDrawReward': row.get('sign_claimed', []),
                 'vLoginTime': row.get('sign_logins', []), 'iSupRewardFlag': 0}
        name = 'CmdActLoginTrailing_Status'
    else:
        opened = phases()
        value = {'iActivityId': TRIAL,
                 'mvDayQuest': {day: PHASES[day]['vQuestIds'] for day in opened},
                 'mDrawPhaseReward': {str(day): True for day in row.get('phase_claimed', [])},
                 'bDrawBigReward': bool(row.get('big_claimed'))}
        name = 'CmdActPhaseQuest_Status'
    return {'iActivityId': aid, 'iActivityType': 57 if aid == SIGN else 186,
            'sStatusDataSdp': actserv.blob(name, value)}


def status_records():
    return [_status(aid) for aid in (SIGN, TRIAL)]


def activity_records():
    register()
    settle_expired()
    row = _login()
    phases()
    begin = int(row.get('start') or midnight(now()))
    records = []
    for aid, suffix, days in ((SIGN, 'LoginTrailing', 30), (TRIAL, 'PhaseQuest', 14)):
        spec = CONFIG['activities'][str(aid)]
        record = copy.deepcopy(spec['record'])
        record.update(iBeginTime=begin, iShowTimeBegin=begin,
                      iEndTime=begin + days * 86400, iShowTimeEnd=begin + days * 86400,
                      iRegDayBegin=0, iRegDayEnd=0, iRegTimeBegin=0, iRegTimeEnd=0)
        record['sCommParamSdp'] = actserv.blob('ActCommonCfg' + suffix, spec['common'])
        record['sClientParamSdp'] = actserv.blob('ActClientCfg' + suffix, spec['client'])
        record['sStatusDataSdp'] = _status(aid)['sStatusDataSdp']
        records.append(record)
    return records


def h_sign(ctx):
    import event_activity as events
    rewards = []
    with events._lock:
        cs, row = events._cs(ctx), _login()
        index = int(cs.get(1) or 0)
        cfg = CONFIG['activities'][str(SIGN)]['common']['mSignConfig'].get(str(index))
        if (cs.get(0) == SIGN and active(SIGN) and cfg
                and index <= min(7, len(row['sign_logins'])) and index not in row['sign_claimed']):
            rewards = events._grant(ctx, [(r['iID'], r['iNum']) for r in cfg['iRewardId']])
            row['sign_claimed'].append(index)
            import questengine
            calendar_day = datetime.fromtimestamp(
                int(row['sign_logins'][index - 1]) + 12 * 3600).strftime('%Y-%m-%d')
            questengine.record_signin(SIGN, day=calendar_day, source='login_trailing')
            gamedata.flush()
        return proto2.enc_wrap(52052, {'vHasDrawRewardIds': row.get('sign_claimed', []),
                                      'vReward': rewards}), 'OfficialNewbie_LoginTrailing'


def h_phase_reward(ctx):
    import event_activity as events
    import questengine as qe
    rewards = []
    with events._lock:
        cs, row = events._cs(ctx), store()
        kind, day = int(cs.get(1) or 0), int(cs.get(2) or 0)
        if cs.get(0) == TRIAL and active(TRIAL):
            if kind == 1 and str(day) in phases() and day not in row['phase_claimed']:
                cfg = PHASES[str(day)]
                if sum(qe.is_claimed(qid) for qid in cfg['vQuestIds']) >= cfg['uiNeedQuestNum']:
                    rewards = events._grant(ctx, [(r['iID'], r['iNum']) for r in cfg['vPhaseReward']])
                    row['phase_claimed'].append(day)
                    gamedata.flush()
            elif (kind == 2 and not row['big_claimed']
                  and all(qe.is_claimed(qid) for qid in TASK_DAYS)):
                cfg = CONFIG['activities'][str(TRIAL)]['common']['vBigReward']
                rewards = events._grant(ctx, [(r['iID'], r['iNum']) for r in cfg])
                row['big_claimed'] = True
                gamedata.flush()
        return proto2.enc_wrap(59302, {'iActivityId': cs.get(0, 0), 'uiDrawType': kind,
                                      'uiPhaseDay': day, 'vReward': rewards}), 'OfficialNewbie_PhaseReward'


def settle_expired():
    """Mail only earned, unclaimed phase/final rewards once, as the captured rules require."""
    import questengine as qe
    with gamedata._lock:
        row = store()
        begin = int(row.get('start') or 0)
        if not begin or now() < begin + 14 * 86400 or row.get('expiry_settled'):
            return
        rewards, phases_to_mail = {}, []
        def collect(items):
            for item in items:
                iid = int(item['iID'])
                rewards[iid] = rewards.get(iid, 0) + int(item['iNum'])
        for day, cfg in PHASES.items():
            if (int(day) not in row['phase_claimed']
                    and all((qe.record(qid) or {}).get('cl') for qid in cfg['vQuestIds'])):
                collect(cfg['vPhaseReward'])
                phases_to_mail.append(int(day))
        final = (not row['big_claimed']
                 and all((qe.record(qid) or {}).get('cl') for qid in TASK_DAYS))
        if final:
            collect(CONFIG['activities'][str(TRIAL)]['common']['vBigReward'])
        if rewards:
            mail = gamedata.add_mail(
                title='\u542f\u7a0b\u8bd5\u70bc\u5956\u52b1\u8865\u53d1',
                content='\u6d3b\u52a8\u5df2\u7ed3\u675f\uff0c\u8865\u53d1\u5df2\u8fbe\u6210\u4f46\u672a\u9886\u53d6\u7684\u9636\u6bb5\u548c\u6700\u7ec8\u5956\u52b1\u3002',
                items=sorted(rewards.items()))
            row['expiry_mail_id'] = mail['iMailId']
            row['phase_claimed'].extend(phases_to_mail)
            if final:
                row['big_claimed'] = True
        row['expiry_settled'] = True
        gamedata.flush()


def h_refresh(ctx):
    import quest_handlers
    quest_handlers._plan_quest_rows(ctx, visible_quest_ids())
    return proto2.enc_wrap(10510, {}), 'OfficialNewbie_Refresh(no reset)'


def pushes(op, ctx):
    if int(op) not in (10101, 10501, 10503, 10509, 10513, 10603, 10605, 52051, 59301):
        return []
    import quest_handlers
    quest_handlers._plan_quest_rows(ctx, visible_quest_ids())
    aids = (SIGN,) if int(op) == 52051 else (TRIAL,)
    return [(20019, proto2.enc_wrap(20019, {'iActivityId': aid,
             'sStatusDataSdp': _status(aid)['sStatusDataSdp'], 'iPushVersion': 1}),
             'OfficialNewbie_Status') for aid in aids]


HANDLERS = {52051: h_sign, 59301: h_phase_reward}
register()
