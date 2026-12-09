"""Weekly Titan battles using native tickets, battle IDs and measured damage."""
import copy
import functools
import random

import builders
import gamedata
import proto2
import union_cfg as cfg
import union_service as S
import union_state as us
from sdp import T_MAP, T_VEC, w_header, w_pos, w_sbeg, w_send, w_varint


@functools.lru_cache(maxsize=1)
def stages():
    return {sid: (bid, False) for bid, row in cfg.new_boss_base().items()
            for sid in row['m_StageID']} | {
                row['m_TryStageID']: (bid, True)
                for bid, row in cfg.new_boss_base().items() if row['m_TryStageID']}


def week():
    return us.week_index(us.now())


def end_time():
    return ((week() + 1) * 7 - 3) * 86400


def record(bid):
    w = us.union()['weekBoss']
    return w.setdefault('records', {}).setdefault(str(bid), {
        'damage': 0, 'selfDamage': {}, 'members': {}, 'claimed': {}, 'killClaimed': {}})


def sync(ctx=None):
    w = us.union()['weekBoss']
    if not w.get('titanVersion'):
        w['legacyBeforeTitanRepair'] = copy.deepcopy(w)
        bid = int(w.get('progress') or 1)
        rec = record(bid)
        for name in ('damage', 'selfDamage', 'members'):
            rec[name] = copy.deepcopy(w.get(name) or rec[name])
        for boss in cfg.new_boss_base():
            for old, new in (('selfReward', 'claimed'), ('selfKillReward', 'killClaimed')):
                taken = (w.get(old) or {}).get(str(boss)) or []
                if taken:
                    record(boss)[new][str(us.my_uid())] = list(taken)
        w.update(titanVersion=1, week=week())
    if w['week'] != week():
        w['previousWeek'] = {k: copy.deepcopy(w.get(k)) for k in ('week', 'records', 'killed')}
        w.update(week=week(), records={}, killed=[], damage=0, selfDamage={}, members={},
                 selfReward={}, selfKillReward={}, usedHeroBaseId=[], usedHeroBaseIdByStage={},
                 fought3StageIds=[])
    w['refreshTime'] = end_time()
    w.setdefault('usedHeroBaseIdByStage', {})
    current = record(int(w.get('progress') or 1))
    row = cfg.new_boss_base()[int(w.get('progress') or 1)]
    w['hp'] = max(0, row['m_Hp'] - int(current['damage']))
    wallet = S.personal().setdefault('titanTickets', {})
    for suffix in ('', '3'):
        if suffix and max_boss2_blood() < int(cfg.union_config('iNewUnionBossUnlockPlayerDamage', 30000)):
            continue
        iid = int(S.common('NewUnionBoss%sKeyItemID' % suffix) or (75 if suffix else 49))
        limit = int(S.common('NewUnionBoss%sKeyMax' % suffix) or 2)
        marker = str(iid)
        if wallet.get(marker) != week():
            # Preserve banked tickets; replenish the native weekly allowance once.
            used = sum(int(m.get('fightNum') or 0) for bid, rec in w['records'].items()
                       if cfg.new_boss_base()[int(bid)]['m_Cost']['iItemId'] == iid
                       for uid, m in rec['members'].items() if uid == str(us.my_uid()))
            delta = max(0, limit - used - gamedata.item_count(iid))
            if delta:
                gamedata.add_item(iid, delta)
            wallet[marker] = week()
    if ctx is not None:
        push_wallet(ctx)
    us.mark()
    return w


def max_boss2_blood():
    return int(S.personal().get('titanMaxBoss2Blood') or 0)


def push_wallet(ctx):
    ctx.setdefault('union_service_push', []).extend(
        (op, raw, 'Titan absolute ticket balance') for op, raw in
        builders.push_special([(49, gamedata.item_count(49)), (75, gamedata.item_count(75))]))


def available(bid):
    w = us.union()['weekBoss']
    if bid == 3:
        return max_boss2_blood() >= int(cfg.union_config('iNewUnionBossUnlockPlayerDamage', 30000))
    return bid <= int(w.get('progress') or 1) or bid - 1 in w.get('killed', [])


def info_map():
    sync()
    result = {}
    for bid, row in cfg.new_boss_base().items():
        if not available(bid):
            break
        rec = record(bid)
        result[str(bid)] = {'iRefreshTime': end_time(),
                            'iCurBossHp': row['m_Hp'] - rec['damage'],
                            'iPrevBossHp': row['m_Hp'] - int((previous_record(bid) or {}).get('damage') or 0)}
    return result


def used_field(tag):
    used = us.union()['weekBoss'].get('usedHeroBaseIdByStage') or {}
    raw = bytearray(w_header(tag, T_MAP) + w_varint(len(used)))
    for sid, ids in used.items():
        raw += w_pos(0, int(sid)) + w_header(0, T_VEC) + w_varint(len(ids))
        for base_id in ids:
            raw += w_pos(0, int(base_id))
    return {'__raw': bytes(raw)}


def member_field(uid):
    rows = cfg.new_boss_base()
    raw = bytearray(w_header(7, T_MAP) + w_varint(len(rows)))
    for bid in rows:
        raw += (w_pos(0, bid) + w_sbeg(0)
                + proto2.enc_struct('CmdUnionMemberWeekBossData', member_data(bid, uid)) + w_send(0))
    return {'__raw': bytes(raw)}


def member_data(bid, uid=None, role=False):
    uid = str(us.my_uid() if uid is None else uid)
    rec = record(bid)
    m = rec['members'].get(uid) or {}
    previous = previous_record(bid)
    claims = (previous if previous and not rec['selfDamage'].get(uid) else rec)
    flags = int(bool(claims['claimed'].get(uid)))
    result = {'iDamageNum': proto2.force0(int(rec['selfDamage'].get(uid) or 0)),
              'iPrevDamageNum': proto2.force0(int((previous or {}).get('selfDamage', {}).get(uid) or 0)),
              'iFightNum': proto2.force0(int(m.get('fightNum') or 0)),
              'iBossGetRewardFlag': proto2.force0(flags),
              'iLastDamageNum': proto2.force0(int(m.get('lastDamage') or 0)),
              'iLastFightTime': proto2.force0(int(m.get('lastFightTime') or 0))}
    if role:
        result['stRoleId'] = {'iZoneId': us.my_zone(), 'iUid': int(uid)}
    return result


def previous_record(bid):
    previous = us.union()['weekBoss'].get('previousWeek') or {}
    if previous.get('week') == week() - 1:
        return (previous.get('records') or {}).get(str(bid))
    return None


def self_fields():
    return {'mvWeekBossUsedHeroBaseId': used_field(0),
            'vWeekBoss3StageIds': us.union()['weekBoss'].get('fought3StageIds') or []}


def init_fields(result):
    sync()
    result['mWeekBossInfo'] = info_map()
    result.setdefault('stSelfUnionInfo', {}).update(
        mvWeekBossUsedHeroBaseId=used_field(2),
        vWeekBoss3StageIds=us.union()['weekBoss'].get('fought3StageIds') or [])
    for member in result.get('vMembers') or []:
        pid = member.get('stPlayerIdType') or {}
        uid = pid.get('iUid', us.my_uid())
        member['mWeekBossData'] = member_field(uid)
    return result


def publish(ctx, bid=None):
    w = sync()
    data = [{'iProgress': int(k), 'iRefreshTime': end_time(),
             'iCurHp': v['iCurBossHp'], 'iPrevHp': v['iPrevBossHp']} for k, v in info_map().items()]
    S.add_push(ctx, 20220, {'iUnionId': us.union()['id'], 'vDataList': data}, 'Titan weekly HP and deadline')
    ids = [bid] if bid else [int(k) for k in info_map()]
    for boss in ids:
        S.add_push(ctx, 20221, {'iUnionId': us.union()['id'], 'iProgress': boss,
                              'stMemberData': member_data(boss, role=True)}, 'Titan personal result')
    S.add_push(ctx, 20222, self_fields(), 'Titan saved heroes')
    S.add_push(ctx, 20274, {'iMaxBoss2Damage': proto2.force0(max_boss2_blood())},
               'Titan II measured unlock milestone')
    # Wallet quantities are absolute pushes, including zero on the last use.
    push_wallet(ctx)


def start(ctx, sid, fight_uid):
    if sid not in stages():
        return None
    S.require(S.member(), 3227)
    w = sync(ctx)
    bid, training = stages()[sid]
    S.require(available(bid), 3256)
    row = cfg.new_boss_base()[bid]
    if not training:
        cost = row['m_Cost']
        S.require(gamedata.item_count(cost['iItemId']) >= cost['iNum'], 1200)
    hp = row['m_Hp'] - record(bid)['damage']
    pending = w.setdefault('pending', {})
    pending = {key: value for key, value in pending.items() if value['week'] == week()}
    w['pending'] = pending
    rec = pending.setdefault(str(fight_uid), {'stage': sid, 'boss': bid, 'training': training,
        'week': week(), 'guild': us.union()['id'], 'uid': str(us.my_uid()), 'hp': hp})
    S.require(not rec.get('settled') and rec['stage'] == sid, 1358)
    return {'iBossHp': rec['hp'], 'iProgress': bid,
            'iBossTotalHp': row['m_Hp'], 'iBossRemainHp': rec['hp']}


def settle(ctx, sid, fight_uid, boss_data, fights=None, abandoned=False):
    w = sync()
    pending = w.get('pending', {}).get(str(fight_uid))
    S.require(pending and pending['stage'] == sid and pending['week'] == week()
              and pending['guild'] == us.union()['id'] and pending['uid'] == str(us.my_uid()), 3201)
    S.require(not pending.get('settled'), 1358)
    S.require(not abandoned, 3201)
    bid = pending['boss']
    row = cfg.new_boss_base()[bid]
    total = S.number(boss_data, 3)
    remain_field = S.core()._field(boss_data, 4)
    remain = (S.number(boss_data, 4) if total > 0 or remain_field is not None
              else pending['hp'] - S.number(boss_data, 0))
    S.require(boss_data and total in (0, row['m_Hp']) and 0 <= remain <= pending['hp'])
    damage = pending['hp'] - remain
    if 'previewDamage' in pending:
        S.require(damage == pending['previewDamage'], 3201)
    if pending['training']:
        pending.update(settled=True, damage=0)
        return bid, 0
    hero_ids = pending.get('heroes') or []
    bases = [int((gamedata.hero(hid) or {}).get('iBaseId') or 0) for hid in hero_ids]
    S.require(bases and all(bases), 1200)
    if bid == 3:
        used = w.setdefault('usedHeroBaseIdByStage', {})
        already = used.get(str(sid), [])
        S.require(not set(bases).intersection(already), 3256)
        used[str(sid)] = list(dict.fromkeys(already + bases))
    S.pay(ctx, [(row['m_Cost']['iItemId'], row['m_Cost']['iNum'])])
    rec = record(bid)
    uid = str(us.my_uid())
    rec['prevDamage'] = rec['damage']
    rec['damage'] = min(row['m_Hp'], rec['damage'] + damage)
    rec['selfDamage'][uid] = int(rec['selfDamage'].get(uid) or 0) + damage
    m = rec['members'].setdefault(uid, {})
    m.update(fightNum=int(m.get('fightNum') or 0) + 1, lastDamage=damage, lastFightTime=us.now())
    if bid == 2:
        S.personal()['titanMaxBoss2Blood'] = max(max_boss2_blood(), rec['selfDamage'][uid] // 10000)
    if rec['damage'] >= row['m_UnLockHp'] and bid < 2:
        w['progress'] = max(int(w.get('progress') or 1), bid + 1)
    if rec['damage'] >= row['m_UnKillHp'] and bid not in w['killed']:
        w['killed'].append(bid)
    w.update(damage=rec['damage'], selfDamage=rec['selfDamage'], members=rec['members'])
    pending.update(settled=True, damage=damage)
    import union_quests
    union_quests.event('titan', action='titan:%d' % fight_uid)
    if bid == 3 and sid not in w['fought3StageIds']:
        w['fought3StageIds'].append(sid)
    import best_records
    best_records.save(sid, 1, fights or [], extra=damage, boss=bid, damage=damage)
    publish(ctx, bid)
    us.mark()
    return bid, damage


def h_confirm(ctx):
    fs = S.fields(ctx)
    sid, fight_uid = S.number(fs, 0), S.number(fs, 3)
    import union_weekboss
    settle(ctx, sid, fight_uid, S.core()._sub(fs, 2), union_weekboss._structs(fs, 1))
    return S.response(ctx, 21467, self_fields())


def finish(ctx):
    fs = S.fields(ctx)
    payload = S.core()._sub(fs, 1)
    sid = S.number(payload, 0)
    # The native weekly result screen confirms the result separately (21467).
    # 10605 is only the result preview; retrying or leaving it must not spend a key.
    w = sync()
    pending = w.get('pending', {}).get(str(S.number(payload, 8)))
    S.require(pending and pending['stage'] == sid and pending['week'] == week()
              and pending['guild'] == us.union()['id'] and pending['uid'] == str(us.my_uid()), 3201)
    S.require(not pending.get('settled'), 1358)
    S.require(not S.number(payload, 16), 3201)
    finish_type = S.number(payload, 17)
    S.require(finish_type in (0, 1, 2), 3201)
    if finish_type == 1:
        pending.update(settled=True, damage=0, discarded=True)
        return S.response(ctx, 10605, {'stSC': {'iStageId': sid},
                                      'iFightSceneType': S.number(fs, 2)})
    submitted = S.core()._sub(payload, 15)
    row = cfg.new_boss_base()[pending['boss']]
    total = S.number(submitted, 3)
    modern = total > 0 or S.core()._field(submitted, 4) is not None
    remain = S.number(submitted, 4) if modern else pending['hp'] - S.number(submitted, 0)
    S.require(submitted and total in (0, row['m_Hp']) and 0 <= remain <= pending['hp'])
    pending['previewDamage'] = pending['hp'] - remain
    # Weekly bosses measure damage, not campaign victory. A timed-out or wiped
    # team can report score 0 despite a valid completed attempt; native UI then
    # suppresses its confirmation step, losing the ticket, damage and replay.
    score = S.number(payload, 1)
    if pending['previewDamage'] > 0 and not pending['training']:
        score = max(1, score)
    import union_battle
    union_battle._save_auto_record(ctx, sid, S.number(payload, 8))
    return S.response(ctx, 10605, {'stSC': {'iStageId': sid, 'iScore': score},
                                  'iFightSceneType': S.number(fs, 2)})


def h_refresh(ctx):
    sync(ctx)
    publish(ctx)
    return S.response(ctx, 21469)


def h_reward(ctx):
    sync()
    bid = S.number(S.fields(ctx), 0)
    S.require(bid in cfg.new_boss_base())
    rec = record(bid)
    uid = str(us.my_uid())
    taken = rec['claimed'].setdefault(uid, [])
    damage = int(rec['selfDamage'].get(uid) or 0)
    eligible = ([r for r in cfg.new_boss_award(bid) if damage >= r['m_HpRange']]
                if not taken else [])
    if not eligible:
        previous = previous_record(bid)
        if previous:
            prior_taken = previous['claimed'].setdefault(uid, [])
            prior_damage = int(previous['selfDamage'].get(uid) or 0)
            eligible = ([r for r in cfg.new_boss_award(bid) if prior_damage >= r['m_HpRange']]
                        if not prior_taken else [])
            if eligible:
                taken = prior_taken
                rec = previous
    S.require(eligible, 1200)
    tier = max(eligible, key=lambda r: r['m_Index'])
    native = next(r for r in cfg.dicts('NewBossAward')
                  if int(r['m_ID']) == bid and int(r['m_Index']) == tier['m_Index'])
    # Hidden reward boxes have empty server-side DropGroups in the client.
    # Reuse the existing documented offline chest policy, not all preview items.
    import dragon_rewards
    counts = native.get('m_BoxRewardNum') or [1]
    pool = dragon_rewards.candidates(native)
    S.require(pool and int(counts[0]) > 0, 1200)
    rng = random.SystemRandom()
    rewards = []
    for _ in range(int(counts[0])):
        iid, low, high = rng.choice(pool)
        rewards.append((iid, rng.randint(low, high)))
    boxes = [list(rewards)]
    rewards = S.grant(ctx, rewards)
    taken.extend(r['m_Index'] for r in eligible)
    killed = (bid in us.union()['weekBoss']['killed'] if rec is record(bid)
              else bid in (us.union()['weekBoss'].get('previousWeek') or {}).get('killed', []))
    choices = cfg.split_pairs(native.get('m_AddItemshow')) if killed else []
    rec.setdefault('receipts', {})[uid] = {'tier': tier['m_Index'], 'items': rewards,
        'boxes': boxes, 'choices': choices, 'policy': 'offline-client-preview-uniform', 'time': us.now()}
    publish(ctx, bid)
    return S.response(ctx, 21471, {'iProgress': bid,
        'vRewardItem': [builders.item(i, n) for i, n in rewards],
        'vKillReward': [builders.item(i, n) for i, n in choices]})


def h_kill_reward(ctx):
    sync()
    fs = S.fields(ctx)
    bid, index = S.number(fs, 1), S.number(fs, 0)
    S.require(bid in cfg.new_boss_base())
    rec = record(bid)
    uid = str(us.my_uid())
    receipt = rec.get('receipts', {}).get(uid) or {}
    if not receipt.get('choices') or receipt.get('choiceClaimed'):
        previous = previous_record(bid) or {}
        receipt = previous.get('receipts', {}).get(uid) or receipt
    choices = receipt.get('choices') or []
    S.require(not receipt.get('choiceClaimed') and 0 <= index < len(choices), 1200)
    rewards = S.grant(ctx, [choices[index]])
    receipt.update(choiceClaimed=True, selectedIndex=index, selectedItems=rewards)
    publish(ctx, bid)
    return S.response(ctx, 21475, {'vRewardItem': [builders.item(i, n) for i, n in rewards]})


def h_rank(ctx):
    sync()
    bid = S.number(S.fields(ctx), 0) or int(us.union()['weekBoss']['progress'])
    S.require(bid in cfg.new_boss_base())
    rec = record(bid)
    uid = str(us.my_uid())
    return S.response(ctx, 21473, {'iBossId': bid, 'vRankDataList': [{
        'stRole': {'iZoneId': us.my_zone(), 'iUid': us.my_uid()},
        'iDamageNum': int(rec['selfDamage'].get(uid) or 0),
        'iUnionId': us.union()['id'], 'sUnionBanner': us.union().get('banner') or '',
        'iRoleLevel': us.my_level(), 'sRoleName': us.my_name(),
        'iUseItemNum': int(rec['members'].get(uid, {}).get('fightNum') or 0)}]})


def install(handlers):
    handlers.update({op: S.guarded(op, fn) for op, fn in {
        21467: h_confirm, 21469: h_refresh, 21471: h_reward,
        21473: h_rank, 21475: h_kill_reward}.items()})
    original_start, original_finish, original_restart = (
        handlers[10603], handlers[10605], handlers[10617])
    def remember_team(ctx):
        fight = ctx.get('fight') or {}
        pending = us.union()['weekBoss'].get('pending', {}).get(str(fight.get('uid')))
        if pending:
            pending['heroes'] = list(fight.get('heroes') or [])
            if pending['boss'] == 3 and not pending['training']:
                bases = {int((gamedata.hero(h) or {}).get('iBaseId') or 0) for h in pending['heroes']}
                used = us.union()['weekBoss'].get('usedHeroBaseIdByStage', {})
                S.require(not bases.intersection(used.get(str(pending['stage']), [])), 3256)
    def begin(ctx):
        result = original_start(ctx)
        remember_team(ctx)
        return result
    def restart(ctx):
        import handlers as stage_handlers
        stage_handlers._select_stage_request_fight(ctx, 10617)
        previous = ctx.get('fight') or {}
        sid = S.number(S.fields(ctx), 0) or int(previous.get('stage') or 0)
        w = sync()
        pending = w.get('pending', {}).get(str(previous.get('uid')))
        S.require(pending and pending['stage'] == sid and pending['week'] == week()
                  and pending['guild'] == us.union()['id']
                  and pending['uid'] == str(us.my_uid()), 3201)
        result = original_restart(ctx)
        if ctx.get('energy_deny') or ctx.get('response_code'):
            return result
        # A restart issues a new UID. Reserve it and its team in the same
        # transaction, and invalidate any unconfirmed result from the old UID.
        start(ctx, sid, ctx['fight']['uid'])
        remember_team(ctx)
        if ctx['fight']['uid'] != previous.get('uid') and not pending.get('settled'):
            pending.update(settled=True, damage=0, discarded=True)
        return result
    protected_start = S.guarded(10603, begin)
    protected_finish = S.guarded(10605, finish)
    protected_restart = S.guarded(10617, restart)
    handlers[10603] = lambda ctx: (protected_start(ctx)
        if S.number(S.fields(ctx), 0) in stages() else original_start(ctx))
    handlers[10605] = lambda ctx: (protected_finish(ctx)
        if S.number(S.core()._sub(S.fields(ctx), 1), 0) in stages() else original_finish(ctx))
    handlers[10617] = lambda ctx: (protected_restart(ctx)
        if (S.number(S.fields(ctx), 0) or int((ctx.get('fight') or {}).get('stage') or 0))
        in stages() else original_restart(ctx))
