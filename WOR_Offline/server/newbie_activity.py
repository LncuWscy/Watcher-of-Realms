"""One-off offline newcomer activities using the native client contracts."""
import copy
from datetime import datetime
import json
import os

import actserv
import gamedata
import proto2

HERE = os.path.dirname(os.path.abspath(__file__))
SIGN, TRIAL, OVERVIEW = 2026110701, 2026110702, 2026110703
CALENDAR, ROOKIE = 2023120122, 2024030109
with open(os.path.join(HERE, 'newbie_activity_config.json'), encoding='utf-8') as f:
    CONFIG = json.load(f)
with open(os.path.join(HERE, 'newbie_activity_defs.json'), encoding='utf-8') as f:
    DEFS = json.load(f)
TASK_DAYS = {int(k): int(v) for k, v in CONFIG['task_days'].items()}


def register():
    proto2.ST().update(DEFS)


def _now():
    import event_activity
    return event_activity._now()


def _midnight(now):
    return (int(now) + 8 * 3600) // 86400 * 86400 - 8 * 3600


def store():
    row = gamedata.doc().setdefault('newbie_activities', {})
    if not row.get('start') and gamedata.stage_score(1001009) > 0:
        # Restore a full participation window once, without changing registration.
        row['start'] = _midnight(_now())
        gamedata.flush()
    return row


def start():
    return int(store().get('start') or 0)


def day(now=None):
    begin = start()
    now = _now() if now is None else int(now)
    return max(0, (now - begin) // 86400 + 1) if begin and now >= begin else 0


def active(aid, now=None):
    days = {SIGN: 7, TRIAL: 14, ROOKIE: 5}.get(aid)
    if not days:
        return False
    now = _now() if now is None else int(now)
    begin = start()
    return bool(begin and begin <= now < begin + days * 86400)


def rookie_row():
    row = store().setdefault('rookie', {'score': 0, 'claimed': [], 'period': 0})
    return row, start() or _now()


def quest_locked(qid, now=None):
    import newbie_official
    if int(qid) in newbie_official.TASK_DAYS:
        return newbie_official.quest_locked(qid, now)
    required_day = TASK_DAYS.get(int(qid))
    return bool(required_day)


def _trial_status():
    import questengine as qe
    cfg = CONFIG['activities'][str(TRIAL)]['common']['mDayConfig']
    score = sum(int(spec['iScore']) for row in cfg.values()
                for qid, spec in row['mQuest']['mQuestConfig'].items()
                if qe.is_claimed(int(qid)))
    row = store()
    return {'iStartTime': start() or _now(),
            'mWeekData': {'1': {'iScore': score, 'iDrawnScore': row.get('trial_drawn', 0)}},
            'iFinishTime': row.get('trial_finish', 0)}


def _status(aid):
    register()
    kind = CONFIG['activities'][str(aid)]['record']['iActivityType']
    if aid == SIGN:
        name, value = 'CmdActWeekSign_Status', {'vAcquiredList': store().get('sign_claimed', [])}
    elif aid == TRIAL:
        name, value = 'CmdActNoviceQuest_Status', _trial_status()
    else:
        name = 'CmdActActivityCalendar_Status' if aid == CALENDAR else 'CmdActNewPlayerActShow_Status'
        value = {}
    return {'iActivityId': aid, 'iActivityType': kind, 'sStatusDataSdp': actserv.blob(name, value)}


def status_records():
    import newbie_official
    return [_status(aid) for aid in (CALENDAR, OVERVIEW)] + newbie_official.status_records()


def activity_records():
    register()
    out = []
    begin = start() or _now()
    for aid, suffix in ((CALENDAR, 'ActivityCalendar'), (OVERVIEW, 'NewPlayerActShow')):
        spec = CONFIG['activities'][str(aid)]
        record = copy.deepcopy(spec['record'])
        client = copy.deepcopy(spec['client'])
        if aid == OVERVIEW:
            import newbie_official
            for sub in client['mSubActCfg'].values():
                old = int(sub['sAdditionContent'])
                sub['sAdditionContent'] = str(newbie_official.SIGN if old == SIGN else newbie_official.TRIAL)
        end = begin + (7 if aid == SIGN else 14) * 86400
        if aid == CALENDAR:
            record.update(iBeginTime=1577836800, iEndTime=2145916799,
                          iShowTimeBegin=1577836800, iShowTimeEnd=2145916799)
        else:
            record.update(iBeginTime=begin, iEndTime=end,
                          iShowTimeBegin=begin, iShowTimeEnd=end)
        if aid == SIGN:
            client.update(iBeginTime=begin, iEndTime=end)
        record['sCommParamSdp'] = actserv.blob('ActCommonCfg' + suffix, spec['common'])
        record['sClientParamSdp'] = actserv.blob('ActClientCfg' + suffix, client)
        record['sStatusDataSdp'] = _status(aid)['sStatusDataSdp']
        out.append(record)
    import newbie_official
    return out + newbie_official.activity_records()


def h_sign(ctx):
    import event_activity as events
    with events._lock:
        cs = events._cs(ctx)
        today = day()
        row = store()
        claimed = row.setdefault('sign_claimed', [])
        rewards = []
        if (cs.get(0) == SIGN and active(SIGN) and cs.get(1) == today
                and today not in claimed):
            cfg = CONFIG['activities'][str(SIGN)]['common']['mWeekSignRewardConfig'][str(today)]
            rewards = events._grant(ctx, [(r['iID'], r['iNum']) for r in cfg['vReward']])
            claimed.append(today)
            import questengine
            calendar_day = datetime.fromtimestamp(
                start() + (today - 1) * 86400 + 12 * 3600).strftime('%Y-%m-%d')
            questengine.record_signin(SIGN, day=calendar_day, source='week_sign')
            gamedata.flush()
        return proto2.enc_wrap(52602, {'vReward': rewards}), 'Newcomer_WeekSign'


def h_trial_reward(ctx):
    import event_activity as events
    with events._lock:
        cs = events._cs(ctx)
        rewards = []
        if cs.get(0) == TRIAL and cs.get(1) == 1 and active(TRIAL):
            row = store()
            progress = _trial_status()['mWeekData']['1']
            tiers = CONFIG['activities'][str(TRIAL)]['common']['mWeekConfig']['1']['mReward']['mRewardConfig']
            earned = [int(k) for k in tiers if progress['iDrawnScore'] < int(k) <= progress['iScore']]
            if earned:
                rewards = events._grant(ctx, [(r['iID'], r['iNum']) for k in sorted(earned)
                                              for r in tiers[str(k)]['vReward']])
                row['trial_drawn'] = max(earned)
                gamedata.flush()
        return proto2.enc_wrap(59002, {'vReward': rewards}), 'Newcomer_TrialScoreReward'


def h_trial_finish(ctx):
    import event_activity as events
    import questengine as qe
    with events._lock:
        cs = events._cs(ctx)
        tiers = CONFIG['activities'][str(TRIAL)]['common']['mWeekConfig']['1']['mReward']['mRewardConfig']
        if (cs.get(0) == TRIAL and active(TRIAL) and all(qe.is_claimed(qid) for qid in TASK_DAYS)
                and store().get('trial_drawn', 0) >= max(map(int, tiers))):
            store().setdefault('trial_finish', _now())
            gamedata.flush()
        return proto2.enc_wrap(59004, {}), 'Newcomer_TrialFinish'


def h_refresh(ctx):
    # This is a refresh, never a request to reset daily or weekly task claims.
    import newbie_official
    return newbie_official.h_refresh(ctx)


def pushes(op, ctx):
    import newbie_official
    return newbie_official.pushes(op, ctx)


import newbie_official
HANDLERS = dict(newbie_official.HANDLERS)
