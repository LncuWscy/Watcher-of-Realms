"""Native activity hall and offline Oracle Trials, with persistent claims."""
import copy
import json
import os
import threading
import time

import actserv
import builders
import gamedata
import proto2
import event_rotation
from sdp import T_POS, T_SBEG, T_VEC, parse_struct

HERE = os.path.dirname(os.path.abspath(__file__))
SHRINE = 2610101009
HONOR = 2610101012
JOURNEY = 2610101004
ROOKIE = 2024030109
ONLINE = 2024030103
INTEGRAL_TYPES = {SHRINE: 1, HONOR: 3, JOURNEY: 4, ROOKIE: 6}
CHAMP_IDS = (1, 301, 302, 303, 304, 305, 306)
POPUP_ID = 2023120109
_lock = threading.RLock()
_last_online = None
_dirty_activities = set()
_dirty_champs = set()
with open(os.path.join(HERE, 'event_activity_config.json'), encoding='utf-8') as f:
    CONFIG = json.load(f)
with open(os.path.join(HERE, 'event_activity_defs.json'), encoding='utf-8') as f:
    DEFS = json.load(f)
PLANS = {r['m_ChampionshipId']: r for r in CONFIG['championship']['ChampionshipPlan']}


def register():
    proto2.ST().update(DEFS)
    for f in proto2.struct_fields('CmdChampionshipInfoUnit'):
        if f['name'] in ('vDrawRewardId', 'vRegionCountQuestIds', 'vDrawRegionCountQuestIds'):
            f['tc'] = 'vec:8'


def _popup_client(raw):
    import shop_official as official
    name = 'ActClientCfgPopupAct'
    proto2.ST()['ActClientPopupActmIconPriority'] = [
        {'name': 'iOrder', 'tag': 0, 'tc': '8'},
        {'name': 'bSuperHot', 'tag': 1, 'tc': '8'}]
    fields = [
        ('mIconPriority', 0, 'map:8,T:ActClientPopupActmIconPriority'),
        ('sCDNPic', 1, '13'), ('iCDNBeginTime', 2, '8'), ('iCDNEndTime', 3, '8'),
        ('sIconPic', 4, '13'), ('iIconBeginTime', 5, '8'), ('iIconEndTime', 6, '8'),
        ('sBGMusic', 7, '13'), ('iBGMusicBeginTime', 8, '8'), ('iBGMusicEndTime', 9, '8')]
    proto2.ST()[name] = [{'name': key, 'tag': tag, 'tc': tc} for key, tag, tc in fields]
    cached = official._top(raw)
    priorities = {int(key.value): {'iOrder': official._num(value.value, 0),
                                  'bSuperHot': official._num(value.value, 1)}
                  for key, value in official._pairs(cached, 0)}
    # Native MainCity icon index 7 is the newcomer overview container.
    priorities[7] = {'iOrder': 94, 'bSuperHot': 0}
    values = {'mIconPriority': priorities}
    for key, tag, tc in fields[1:]:
        values[key] = official._bytes(cached, tag) if tc == '13' else official._num(cached, tag)
    return actserv.blob(name, values)


def _now():
    return int(time.time())


def _day():
    return (_now() + 3 * 3600) // 86400  # Asia/Shanghai, 05:00 daily reset.


def _store():
    doc = gamedata.doc()
    if 'native_events' not in doc:
        doc['native_events'] = {'anchor': _now(), 'championship': {}, 'shrine': {}}
        gamedata.flush()
    return doc['native_events']


def _shrine():
    return _integral(SHRINE)


def _integral_cfg(aid):
    return CONFIG['activities'][str(aid)]['common']['vIntegralConfig'][str(INTEGRAL_TYPES[aid])]


def _integral(aid):
    if aid == ROOKIE:
        import newbie_activity
        return newbie_activity.rookie_row()
    data = _store()
    window, changed = _integral_window(aid)
    # Retain the original shrine save and claims unchanged.
    row = (data.setdefault('shrine', {}) if aid == SHRINE else
           data.setdefault('integral', {}).setdefault(str(aid), {}))
    changed = event_rotation.advance(data, 'integral', aid, row, window, _now()) or changed
    if changed:
        gamedata.flush()
    return row, window['begin']


def _integral_window(aid):
    data = _store()
    days = 7 if aid == SHRINE else int(_integral_cfg(aid)['iTime'])
    length = days * 86400
    legacy = event_rotation.legacy_window(data['anchor'], 0, length, 0, _now())
    return event_rotation.resolve(data, 'integral', aid, _now(), legacy)


def _integral_scoring(aid, row=None):
    if aid == ROOKIE:
        import newbie_activity
        return newbie_activity.active(ROOKIE)
    window = (row if row is not None else _integral(aid)[0])['window']
    return window['start'] <= _now() < window['end']


def _online():
    global _last_online
    data = _store()
    row = data.setdefault('online', {})
    now = time.monotonic()
    if row.get('day') != _day():
        row.clear()
        row.update(day=_day(), seconds=0, claimed=[])
        _last_online = None
    # No offline time or time across server restarts is credited.
    if _last_online is not None:
        row['seconds'] += max(0, min(60, now - _last_online))
    _last_online = now
    return row


def _champ(cid):
    plan = PLANS.get(cid)
    if not plan:
        return None
    data = _store()
    window, changed = _champ_window(cid)
    row = data['championship'].setdefault(str(cid), {})
    changed = event_rotation.advance(data, 'championship', cid, row, window, _now()) or changed
    if changed:
        gamedata.flush()
    return row, window['begin'], window['start'], window['end'], window['finish']


def _champ_window(cid):
    plan = PLANS[cid]
    data = _store()
    registration = (plan['m_RegistrationPeriod'] + plan['m_GroupPeriod']) * 3600
    duration = plan['m_ActPeriod'] * 3600
    rewards = plan['m_RewardPeriod'] * 3600
    anchor = data['anchor'] - registration - 1
    legacy = event_rotation.legacy_window(anchor, registration, duration, rewards, _now())
    return event_rotation.resolve(data, 'championship', cid, _now(), legacy)


def _stage_pass(sid):
    return int(gamedata.stage_score(sid) or 0) > 0


def _champ_unlocked(cid):
    plan = PLANS.get(cid)
    return bool(plan and _stage_pass(1002009) and
                (cid in (1, 306) or _stage_pass(plan['m_StageId'])))


def _shrine_unlocked():
    return _integral_unlocked(SHRINE)


def _integral_unlocked(aid):
    if aid == ROOKIE:
        import newbie_activity
        return newbie_activity.active(ROOKIE)
    return aid in INTEGRAL_TYPES and _stage_pass(_integral_cfg(aid)['iUnLockStage'])


def activity_records():
    register()
    with _lock:
        # MainCity rebuilds every icon container from ActivityType 22's
        # mIconPriority. Without it even an enabled Championship stays hidden.
        import shop_official as official
        with open(official.CACHE_PATH, 'rb') as f:
            cached = official._top(f.read())
        popup = next(official._struct_value(v) for v in official._container(cached, 0, T_VEC)
                     if official._num(official._struct_value(v), 1) == 22)
        records = [{'iActivityId': POPUP_ID, 'iActivityType': 22,
                    'iBeginTime': 1577836800, 'iEndTime': 2145916799,
                    'iShowTimeBegin': 1577836800, 'iShowTimeEnd': 2145916799,
                    'sCommParamLua': '{mPics={}}', 'sCommParamSdp': b'\x70\x80',
                    'sClientParamSdp': _popup_client(official._bytes(popup, 52)),
                    'sStatusDataSdp': b'\x70\x80'}]
        for aid in (ONLINE, *INTEGRAL_TYPES):
            spec = CONFIG['activities'][str(aid)]
            record = copy.deepcopy(spec['record'])
            # Native hall filtering uses this switch, not bShowInList alone.
            # Online rewards still parse normally for the campsite NPC.
            record.update(iRegDayBegin=0, iRegDayEnd=0,
                          iShowActivityControl=0 if aid == ONLINE else 1)
            common = copy.deepcopy(spec['common'])
            client = spec['client']
            if aid in INTEGRAL_TYPES:
                row, begin = _integral(aid)
                cfg = common['vIntegralConfig'][str(INTEGRAL_TYPES[aid])]
                days = 7 if aid == SHRINE else cfg['iTime']
                cfg.update(iBeginTime=begin, iCountdown=0, iTime=days,
                           iRegisterBeginTime=0, iRegisterEndTime=0)
                common_name, client_name = 'ActCommonCfgIntegralReward', 'ActClientCfgIntegralReward'
                record.update(iBeginTime=begin, iEndTime=begin + days * 86400,
                              iShowTimeBegin=begin, iShowTimeEnd=begin + days * 86400)
            else:
                common_name, client_name = 'ActCommonCfgOnlineReward', 'ActClientCfgOnlineReward'
                record.update(iBeginTime=1577836800, iEndTime=2145916799,
                              iShowTimeBegin=1577836800, iShowTimeEnd=2145916799)
            record['sCommParamSdp'] = actserv.blob(common_name, common)
            record['sClientParamSdp'] = actserv.blob(client_name, client)
            record['sStatusDataSdp'] = _activity_status(aid)['sStatusDataSdp']
            records.append(record)
        import newbie_activity
        import skin_sale
        return records + newbie_activity.activity_records() + skin_sale.activity_records()


def _activity_status(aid):
    register()
    if aid in INTEGRAL_TYPES:
        row, _ = _integral(aid)
        name = 'CmdActIntegralReward_Status'
        value = {'vProgressData': [{'iActivityType': INTEGRAL_TYPES[aid], 'vProgressId': row['claimed'],
                                  'iIntegralNum': row['score']}]}
        kind = 62
    else:
        row = _online()
        name = 'CmdActOnlineReward_Status'
        # Native time = server_now - iBeginTime + iOnlineTotalTime.  This is
        # a snapshot anchor, not the day's reset time; otherwise offline hours
        # are added again and the panel immediately shows every tier ready.
        value = {'vRewardIndex': row['claimed'], 'iOnlineTotalTime': int(row['seconds']),
                 'iBeginTime': _now(), 'iGroupId': 1}
        kind = 56
    return {'iActivityId': aid, 'iActivityType': kind,
            'sStatusDataSdp': actserv.blob(name, value)}


def status_records():
    with _lock:
        import newbie_activity
        import skin_sale
        return [{'iActivityId': POPUP_ID, 'iActivityType': 22,
                 'sStatusDataSdp': b'\x70\x80'}] + [_activity_status(a) for a in (ONLINE, *INTEGRAL_TYPES)] + newbie_activity.status_records() + skin_sale.status_records()


def championship_units():
    register()
    with _lock:
        rows = []
        for cid in CHAMP_IDS:
            if not _champ_unlocked(cid):
                continue
            row, begin, _, _, _ = _champ(cid)
            rows.append({'iChampionshipId': cid, 'iBeginTime': begin,
                         'iScore': row['score'], 'iRankRewardFlag': row['rank_claimed'],
                         'vDrawRewardId': row['claimed'], 'iChampionshipGroupId': 1,
                         'iChampionshipGroupLevel': 1})
        return rows


def _cs(ctx):
    fields, _ = parse_struct(ctx.get('cs') or b'\x70\x80')
    if len(fields) == 1 and fields[0].typ == T_SBEG:
        fields = fields[0].value
    return {f.tag: int(f.value) for f in fields if f.typ == T_POS}


def _response(op, values, label):
    return proto2.enc_wrap(op, values), label


def _grant(ctx, rewards):
    import shop_handlers
    import shop_sys
    merged = {}
    for iid, num in rewards:
        if int(iid) > 0 and int(num) > 0:
            merged[int(iid)] = merged.get(int(iid), 0) + int(num)
    grants = []
    for iid, num in merged.items():
        kind, detail = shop_sys.grant(iid, num)
        grants.append({'itemId': iid, 'num': num, 'kind': kind, 'detail': detail})
    # Reuse all existing reward channels, including hero cards and crystals.
    push_ctx = {'shop_push': shop_handlers._grant_box(grants)}
    ctx.setdefault('event_reward_pushes', []).extend(shop_handlers.pushes(0, push_ctx))
    if push_ctx.get('equip_push'):
        ctx.setdefault('equip_push', {}).setdefault('update', []).extend(
            push_ctx['equip_push'].get('update') or [])
    gamedata.flush()
    return [builders.item(iid, num) for iid, num in merged.items()]


def h_online(ctx):
    cs = _cs(ctx)
    rewards = []
    with _lock:
        row = _online()
        index = cs.get(2, 0)
        # The native campsite client omits iGroupId. Use the same group that
        # _activity_status advertises, while rejecting a different explicit group.
        group = cs.get(1, 0) or 1
        cfg = CONFIG['activities'][str(ONLINE)]['common']['mGroupConfig']['1']['stRewardConfig']['mGroupRewardConfig'].get(str(index))
        if (cs.get(0) == ONLINE and group == 1 and cfg
                and index not in row['claimed'] and row['seconds'] >= cfg['iTime']):
            row['claimed'].append(index)
            rewards = _grant(ctx, [(r['iID'], r['iNum']) for r in cfg['iReward']])
        # The reward response only opens the loot popup. The native panel and
        # NPC refresh claimed states through the separate activity status push.
        _dirty_activities.add(ONLINE)
        return _response(52002, {'vReward': rewards, 'iGoupId': 1,
                                'iRewardIndex': index, 'vRewardIndex': row['claimed']}, 'OnlineReward')


def h_integral(ctx):
    cs = _cs(ctx)
    reward, claimed = [], []
    with _lock:
        aid = cs.get(0)
        if (aid in INTEGRAL_TYPES and cs.get(1) == INTEGRAL_TYPES[aid]
                and _integral_unlocked(aid)):
            row, _ = _integral(aid)
            cfg = (_integral_cfg(aid)['vIntegralRewardConfig']['vRewardConfig']
                   if _integral_scoring(aid, row) else {})
            for pid, tier in cfg.items():
                pid = int(pid)
                if (pid not in row['claimed'] and row['score'] >= tier['iProgressNum']
                        and (ctx['op'] == 52303 or cs.get(2) == pid)):
                    claimed.append(pid)
                    reward.extend((r['iID'], r['iNum']) for r in tier['iProgressReward'])
            row['claimed'].extend(claimed)
        got = _grant(ctx, reward) if reward else []
        values = {'vReward': got, 'iActivityId': cs.get(0, 0), 'iActivityType': cs.get(1, 0)}
        if ctx['op'] == 52303:
            values['vProgressIdList'] = claimed
        else:
            values['iProgressId'] = claimed[0] if claimed else 0
        return _response(ctx['op'] + 1, values, 'IntegralReward')


def h_champ_init(ctx):
    return _response(21552, {'vChampionshipUnit': championship_units()}, 'Championship_BaseInfoInit')


def h_champ_rank(ctx):
    cs = _cs(ctx)
    cid = cs.get(0, 0)
    values = {'iChampionshipId': cid, 'iRank': 0, 'vRanks': []}
    with _lock:
        if cid in PLANS and _champ_unlocked(cid):
            row = _champ(cid)[0]
            rank = 1 if row['score'] > 0 else 0
            values['iRank'] = rank
            if rank:
                import state
                profile = state.get('player_profile') or {}
                progress = gamedata.role_progress()
                uid = int(os.environ.get('WOR_ROLE_UID', '10001'))
                values['vRanks'] = [{'iRole': uid, 'stRole': {'iZoneId': 1, 'iUid': uid},
                                    'sName': profile.get('name') or 'Player',
                                    'iScore': row['score'], 'iRank': rank,
                                    'iLevel': progress.get('level', 1),
                                    'iHeadId': profile.get('face_id') or 1,
                                    'iHeadFrameId': profile.get('face_frame_id') or 0}]
    return _response(ctx['op'] + 1, values, 'Championship_Rank')


def h_champ_claim(ctx):
    cs = _cs(ctx)
    cid = cs.get(0, 0)
    rewards = []
    values = {'iChampionshipId': cid}
    with _lock:
        if cid in PLANS and _champ_unlocked(cid):
            row, _, start, end, finish = _champ(cid)
            tiers = [r for r in CONFIG['championship']['ChampionshipReward']
                     if r['m_ChampionshipId'] == cid and r['m_GroupRuleLevel'] == 1]
            if start <= _now() < finish:
                if cs.get(1) == 2 and end <= _now() and row['score'] > 0 and not row['rank_claimed']:
                    rewards = next((r['m_RankReward'] for r in tiers
                                    if r['m_RankScope'][0] <= 1 <= r['m_RankScope'][1]), [])
                    row['rank_claimed'] = 1
                elif cs.get(1) == 1:
                    for tier in tiers:
                        threshold = tier['m_ScoreLevelValue']
                        if (threshold > 0 and threshold <= row['score']
                                and threshold not in row['claimed']
                                and (cs.get(3) == 1 or cs.get(2) == threshold)):
                            row['claimed'].append(threshold)
                            rewards.extend(tier['m_ScoreGuaranteedReward'])
            values.update(iRankRewardFlag=row['rank_claimed'], vDrawRewardId=row['claimed'])
        values['vReward'] = _grant(ctx, rewards) if rewards else []
        return _response(21558, values, 'Championship_DrawReward')


def h_champ_apply(ctx):
    return _response(21560, {}, 'Championship_Apply(auto enrolled locally)')


def h_champ_refresh(ctx):
    return _response(21562, {'iChampionshipId': _cs(ctx).get(0, 0)}, 'Championship_Refresh')


def _summon_points(lottery):
    import hero_cfg
    points = 0
    for got in lottery.get('got') or []:
        quality = int(got.get('quality') or 0)
        lord = bool(hero_cfg.hero_lord_faction(int(got.get('baseId') or 0)))
        points += {1: 1, 2: 1, 3: 20 if lord else 10,
                   4: 450 if lord else 150, 5: 1200 if lord else 500}.get(quality, 0)
    for iid, count in lottery.get('cost') or []:
        unit, value = {4: (88, 20), 8: (1, 20), 37: (1, 60),
                       22: (1, 180), 31: (1, 180)}.get(int(iid), (1, 0))
        points += int(count) // unit * value
    return points


def _award(champs=None, activities=None):
    changed = False
    for cid, points in (champs or {}).items():
        if points <= 0 or not _champ_unlocked(cid):
            continue
        row, _, start, end, _ = _champ(cid)
        if start <= _now() < end:
            row['score'] += int(points)
            _dirty_champs.add(cid)
            changed = True
    for aid, points in (activities or {}).items():
        if points > 0 and _integral_unlocked(aid):
            row, _ = _integral(aid)
            if _integral_scoring(aid, row):
                row['score'] += int(points)
                _dirty_activities.add(aid)
                changed = True
    if changed:
        gamedata.flush()


def _score_rules(cid, channel):
    return [r for r in CONFIG['championship']['ChampionshipScore']
            if r['m_ChampionshipId'] == cid and r['m_ScoreChannel'] == channel]


def record_event(kind, **kw):
    """Only successful growth mutations emit these events; inventory reads do not."""
    if kind not in ('hero_exp', 'hero_star', 'hero_advance', 'skill_up'):
        return
    import hero_cfg
    hero = gamedata.hero(int(kw.get('hero_id') or 0))
    if not hero:
        return
    points = 0
    if kind == 'hero_exp':
        level = int(hero.get('iLevel') or 1)
        ups = max(0, int(kw.get('ups') or 0))
        for rule in _score_rules(303, 3):
            for low, high, value in rule['m_ScoreType2']:
                points += sum(value for lv in range(max(2, level - ups + 1), level + 1)
                              if low <= lv <= high)
    elif kind == 'hero_star':
        star = int(kw.get('star') or 0)
        points = sum(value for r in _score_rules(303, 4)
                     for target, value in r['m_ScoreType2'] if target == star)
    elif kind == 'hero_advance':
        quality = hero_cfg.hero_quality(hero['iBaseId'])
        advance = int(hero.get('iSublimLevel') or 0)
        points = sum(value for r in _score_rules(303, 5)
                     for q, target, value in r['m_ScoreType2'] if (q, target) == (quality, advance))
    else:
        import hero_growth
        quality = hero_cfg.hero_quality(hero['iBaseId'])
        index = hero_growth.skill_up_num(hero) - 1
        form = CONFIG['activities'][str(HONOR)]['client']['vConfig']['3']['vGetFormConfig']['vFormContentConfig']['4']
        cells = form.split('|', 1)[1].strip(';').split(';')
        # Native table: row label, Rare, Epic, Legendary; completed upgrade index.
        if quality in (3, 4, 5) and 1 <= index <= len(cells) // 4:
            value = cells[(index - 1) * 4 + quality - 2]
            points = int(value) if value.isdigit() else 0
    with _lock:
        activities = {HONOR: points}
        if kind != 'skill_up':
            activities[ROOKIE] = points
        _award({303: points} if kind != 'skill_up' else {}, activities)


def _finish_points(fin, ctx):
    if not fin.get('win', True) or int(fin.get('score') or 0) <= 0:
        return
    import equip_cfg
    import equip_drop
    sid = int(fin.get('base') or fin.get('stage') or 0)
    chapter = equip_drop.stage_chapter(sid)
    champs, activities = {}, {}
    if fin.get('first_clear'):
        champs[1] = sum(r['m_ScoreType1'] for r in _score_rules(1, 1)
                        if chapter in r['m_ScoreRestrict1'])
        for cid, plan in PLANS.items():
            if sid == plan['m_StageId'] and _champ_unlocked(cid):
                _dirty_champs.add(cid)
    # Use the actual newly-created instances, including their runtime star quality.
    # Never count generic equip_gain (GM grants, shops, or event rewards).
    equips = (ctx.get('equip_push') or {}).get('update') or []
    for equip in equips:
        rank = equip_cfg.star_quality_by_star(int(equip.get('iStarLvl') or 0)) or {}
        quality = int(rank.get('m_EquipQuality') or 0)
        for cid in (302, 304, 305):
            for rule in _score_rules(cid, 2):
                if chapter in rule['m_ScoreRestrict1']:
                    champs[cid] = champs.get(cid, 0) + dict(rule['m_ScoreType2']).get(quality, 0)
        if chapter in equip_drop.EQUIP_CHAPTERS:
            activities[JOURNEY] = activities.get(JOURNEY, 0) + {3: 3, 4: 7, 5: 15, 6: 20,
                                                               7: 20, 8: 20, 9: 20, 10: 20,
                                                               11: 20, 12: 20, 13: 20}.get(quality, 0)
    if chapter == 3004:
        for iid, num in (fin.get('normal') or []) + (fin.get('drop_extra') or []):
            quality = equip_cfg.quality_of_item(iid)
            for rule in _score_rules(301, 10):
                champs[301] = champs.get(301, 0) + dict(rule['m_ScoreType2']).get(quality, 0) * max(0, int(num))
            activities[JOURNEY] = activities.get(JOURNEY, 0) + {4: 2, 5: 4, 6: 6}.get(quality, 0) * max(0, int(num))
    _award(champs, activities)


def _schedule_pushes(ctx):
    current = {}
    for aid in (SHRINE, HONOR, JOURNEY):
        row, _ = _integral(aid)
        window = row['window']
        current[('integral', aid)] = (window['period'], window['begin'],
                                    event_rotation.phase(window, _now()))
    for cid in CHAMP_IDS:
        row = _champ(cid)[0]
        window = row['window']
        current[('championship', cid)] = (window['period'], window['begin'],
                                        event_rotation.phase(window, _now()), _champ_unlocked(cid))
    previous = ctx.get('native_event_schedule')
    if previous is None:
        ctx['native_event_schedule'] = current
        return []
    changed = {key for key, value in current.items() if previous.get(key) != value}
    activities = {key[1] for key in changed if key[0] == 'integral'}
    out = []
    if activities:
        for record in activity_records():
            aid = record['iActivityId']
            if aid in activities:
                out.append((20021, proto2.enc_wrap(20021, {
                    'iActivityId': aid, 'stActivityData': record, 'iPushVersion': 1}),
                    'Activity_Rotation'))
    if any(key[0] == 'championship' for key in changed):
        out.append((20136, proto2.enc_wrap(20136, {
            'vChampionshipInfo': championship_units()}), 'Championship_Rotation'))
    ctx['native_event_schedule'] = current
    return out


def schedule_preview(days=60):
    """Read-only preview of scheduled rounds; initialize via activity_records first."""
    out = []
    now = _now()
    until = now + int(days) * 86400
    with _lock:
        rotation = _store().get('rotation', {})
        for kind in ('integral', 'championship'):
            for key, entry in rotation.get(kind, {}).items():
                for window in event_rotation.preview(entry, now, until):
                    out.append(dict(window, kind=kind, id=int(key)))
    return sorted(out, key=lambda row: (row['begin'], row['kind'], row['id']))


def pushes(op, ctx):
    with _lock:
        out = ctx.pop('event_reward_pushes', [])
        out.extend(_schedule_pushes(ctx))
        _online()
        action = ctx.pop('native_event_action', None)
        if action:
            action_op, action_seq, action_data = action
            seen = ctx.setdefault('native_event_seen', [])
            token = (action_op, action_seq)
            if token not in seen:
                seen.append(token)
                del seen[:-128]
                if action_op == 10605:
                    _finish_points(action_data, ctx)
                elif action_op == 10701 and action_data.get('ok') and not action_data.get('unpaid'):
                    points = _summon_points(action_data)
                    # Rookie training scores hero quality, not paid crystal cost.
                    rookie_points = _summon_points({'got': action_data.get('got')})
                    _award({306: points}, {SHRINE: points, ROOKIE: rookie_points})
        for aid in sorted(_dirty_activities):
            status = _activity_status(aid)
            out.append((20019, proto2.enc_wrap(20019, {
                'iActivityId': aid, 'sStatusDataSdp': status['sStatusDataSdp'],
                'iPushVersion': 1}), 'IntegralReward_Status'))
        if _dirty_champs:
            out.append((20136, proto2.enc_wrap(20136, {'vChampionshipInfo': championship_units()}), 'Championship_InfoUpdate'))
        _dirty_activities.clear()
        _dirty_champs.clear()
        import newbie_activity
        out.extend(newbie_activity.pushes(op, ctx))
        import skin_sale
        out.extend(skin_sale.pushes(op, ctx))
        return out


HANDLERS = {21551: h_champ_init, 21553: h_champ_rank, 21555: h_champ_rank,
            21557: h_champ_claim, 21559: h_champ_apply, 21561: h_champ_refresh,
            52001: h_online, 52301: h_integral, 52303: h_integral}
import newbie_activity
HANDLERS.update(newbie_activity.HANDLERS)
import skin_sale
HANDLERS.update(skin_sale.HANDLERS)
import camp_skin
HANDLERS.update(camp_skin.HANDLERS)
