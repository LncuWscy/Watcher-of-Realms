"""Guild dragon challenges, settlement, blood conversion, and daily rewards."""
import copy
import functools
import json
import os

import gamedata
import proto2
import union_cfg as cfg
import union_service as S
import union_state as us


FREE_CHALLENGES_PER_DAY = 2
DRAGON_BLOOD_DIVISOR = 10000


@functools.lru_cache(maxsize=1)
def stages():
    return {row['m_StageID']: bid for bid, row in cfg.boss_base().items()}


@functools.lru_cache(maxsize=1)
def trial_stages():
    """Optional training stages exported by newer BossBase revisions.

    The current export has no ``m_TryStageID`` column, but keeping this lookup
    makes the server compatible with official data that adds one later.
    """
    out = {}
    for row in cfg.dicts('BossBase'):
        try:
            trial = int(row.get('m_TryStageID') or 0)
            bid = int(row.get('m_ID') or 0)
        except (TypeError, ValueError):
            continue
        if trial and bid:
            out[trial] = bid
    return out


def dragon_blood(damage):
    """Convert damage to dragon blood using the official 10,000:1 ratio."""
    return max(0, int(damage or 0) // DRAGON_BLOOD_DIVISOR)


def team_power():
    """Current squad power — the only damage proxy the offline server owns."""
    try:
        _tid, team = gamedata.team()
        return sum(int((gamedata.hero(t[0]) or {}).get('iPower') or 0)
                   for t in team)
    except Exception:  # noqa: BLE001
        return 0


def attempt_damage(payload, rec, row, record):
    """This attempt's damage against the boss pool.

    ★★ [阶段592 ★ 修复「打完不扣血 / 不解锁下一难度」] ★★

      【客户端事实】公会龙的 10605 **不带任何伤害字段**。
        客户端只在开战时带 stBossData（StageData:GetBaseStartChallengeInfo
        的 CHAPTERTYPE.UnionBoss 分支：iBossHp = iCurBossHp / iProgress / iBossId）。
        结算走的是通用 StageData 流程；在全量 lua chunk 的常量表里搜 stBossData
        只命中 StageData(开战)、UnionWeekBossData、UnionTwoHeadsBossData、BossRush ——
        Form_UnionBossBattleEnd / BattleEndBase / UnionBossBattleEnd_Show* 里一次都没有。
        周 Boss / 双子 Boss 各有自己的 Confirm op（21467 / 21485）才带 stBossData，
        公会龙**没有**这个 op。
      【为什么原生不需要】官方服务器自己跑战斗、自己算伤害。
      【所以】客户端静默时不能记 0（旧实现在这里恒得 0 ⇒ 血条永远 100%、
        progress 永不推进，客户看到的就是「打完不扣血 / 不解锁下一难度」）。
        静默包按客户端**自己的判定**裁定：
          · iScore > 0 = 这局赢了 = 龙被打死 ⇒ 本档血池直接打空（progress+1、
            下一难度解锁），这就是「打完一遍简单就该解锁普通」。
          · iScore = 0 = 超时/团灭 ⇒ 只吃一部分：WOR_UNION_BOSS_FIGHTS（默认 5）
            刀打穿一档，与阶段500 union_boss.fight 同一个数
            （战力 × WOR_UNION_BOSS_DMG_MULT，默认 200）。
      若将来的客户端真的上报了 HP（stBossData / iBossHp），仍以它为准。

    伤害一律夹到本档**剩余门槛**（m_UnKillHp - 已打伤害）：
    血池只会被打空，溢出不进下一档，也防住「客户端把当前血量当伤害回传」。
    """
    step = max(1, int(row.get('m_UnKillHp') or 0))
    left = max(0, step - int(record.get('damage') or 0))
    submitted = S.core()._sub(payload, 15)
    total = S.number(submitted, 3)
    remain_field = S.core()._field(submitted, 4)
    if total > 0 or remain_field is not None:
        # Modern packets carry the boss pool's total/remaining HP.
        remain = S.number(submitted, 4)
        S.require(total in (0, row['m_Hp']) and 0 <= remain <= rec['hp'])
        return min(max(0, rec['hp'] - remain), left)
    legacy = S.number(submitted, 0)
    if 0 < legacy <= rec['hp']:
        # Legacy iBossHp is this attempt's damage, not the boss HP.
        return min(legacy, left)
    if not left:
        return 0
    if S.number(payload, 1) > 0:
        # 客户端只在该局真正打赢时给正分 —— 龙死了，本档血池清零。
        return left
    fights = max(1, int(os.environ.get('WOR_UNION_BOSS_FIGHTS', '5') or 5))
    mult = int(os.environ.get('WOR_UNION_BOSS_DMG_MULT', '200') or 200)
    return min(max(team_power() * mult, max(1, step // fights)), left)


def _challenge_state():
    """Daily purchase tier and a versioned migration to the native ticket wallet."""
    p = S.personal()
    day = us.day_index()
    state = p.setdefault('dragonChallenge', {})
    if not state.get('ticketWalletVersion'):
        # The old handler charged diamonds but never delivered item 10.
        # Restore only paid attempts that its own ledger says are still unused.
        used = max(0, int(state.get('used') or 0))
        paid = min(max(0, int(state.get('extra') or 0)),
                   max(0, int(state.get('purchased') or 0)))
        unpaid_delivery = max(0, paid
                              - max(0, used - FREE_CHALLENGES_PER_DAY))
        free_left = (max(0, FREE_CHALLENGES_PER_DAY - used)
                     if int(state.get('day') or 0) == day else FREE_CHALLENGES_PER_DAY)
        top_up = max(0, free_left - int(gamedata.item_count(10)))
        if unpaid_delivery + top_up:
            gamedata.add_item(10, unpaid_delivery + top_up)
        state['ticketWalletVersion'] = 1
        state['legacyPaidTicketsRestored'] = unpaid_delivery
        us.mark()
    if int(state.get('day') or 0) != day:
        state.update(day=day, used=0, extra=0, purchased=0)
        # Refill up to the native daily free allowance; never erase banked keys.
        top_up = max(0, FREE_CHALLENGES_PER_DAY - int(gamedata.item_count(10)))
        if top_up:
            gamedata.add_item(10, top_up)
        us.mark()
    state.setdefault('used', 0)
    state.setdefault('extra', 0)
    state.setdefault('purchased', 0)
    return state


def _pending_formal(uid=None, day=None):
    uid = str(us.my_uid() if uid is None else uid)
    day = us.day_index() if day is None else int(day)
    return sum(1 for rec in us.union().get('pendingBattles', {}).values()
               if not rec.get('settled') and not rec.get('trial')
               and str(rec.get('uid')) == uid and int(rec.get('day') or 0) == day)


def challenge_remaining():
    _challenge_state()
    return max(0, int(gamedata.item_count(10)))


def _is_trial(stage_id, ctx=None):
    if int(stage_id) in trial_stages():
        return True
    # Test harnesses and protocol adapters may mark a training battle without
    # changing the official stage id.  This flag never comes from client data
    # in production, so it cannot turn a paid challenge into a free one.
    return bool((ctx or {}).get('dragon_trial'))


def credit_challenge(stage_id):
    history = S.personal().setdefault('dragonChallenges', {})
    history[str(stage_id)] = int(history.get(str(stage_id)) or 0) + 1
    import questengine
    questengine.mark_dirty('stage_pass')


def repair_legacy_settlement():
    """Repair only an unambiguous single-fight legacy HP/damage inversion."""
    u = us.union()
    b = u['boss']
    settled = [(key, rec) for key, rec in u.get('pendingBattles', {}).items()
               if rec.get('settled')]
    if len(settled) != 1:
        return
    key, rec = settled[0]
    if rec.get('settlementVersion') or rec.get('guildId') != u['id']:
        return
    bid = rec.get('bossId')
    row = cfg.boss_base().get(bid)
    record = b.get('dailyRecords', {}).get(str(bid), {})
    uid = str(us.my_uid())
    member = record.get('members', {}).get(uid, {})
    bad = int(record.get('damage') or 0)
    if not row or rec.get('hp') != row['m_Hp'] or rec.get('day') != b.get('day'):
        return
    actual = rec['hp'] - bad
    if not (bad > row['m_Hp'] // 2 and 0 < actual < row['m_UnKillHp']
            and record.get('selfDamage') == {uid: bad}
            and set(record.get('members', {})) == {uid}
            and member.get('damage') == member.get('lastDamage') == bad
            and member.get('useItem') == 1 and not member.get('prevDamage')
            and b.get('totalDamage') == bad
            and set(b.get('dailyRecords', {})) == {str(bid)}
            and b.get('progress') == bid + 1
            and b.get('killed') == [bid]
            and u.get('maxProgressBoss') == bid
            and not any(b.get(k) for k in ('selfBossReward', 'selfPersonalReward', 'firstPass'))):
        return
    rec.update(settlementVersion=2, damage=actual, format='legacy-repaired',
               repair={'oldDamage': bad, 'oldProgress': b['progress']})
    record['damage'] = actual
    record['selfDamage'][uid] = actual
    member.update(damage=actual, lastDamage=actual)
    b.update(damage=actual, totalDamage=actual, hp=row['m_Hp'] - actual,
             selfDamage=record['selfDamage'], members=record['members'],
             progress=bid, killed=[])
    if b.get('bestSelfDamage', {}).get(str(bid)) == bad:
        b['bestSelfDamage'][str(bid)] = actual
    u['maxProgressBoss'] = bid - 1
    import questengine
    old_key = json.dumps({'damage': bad, 'stage_id': rec['stage']}, sort_keys=True, separators=(',', ':'))
    new_key = json.dumps({'damage': actual, 'stage_id': rec['stage']}, sort_keys=True, separators=(',', ':'))
    for period in questengine.tick().get('facts', {}).values():
        facts = period.get('guild_damage', {})
        if facts.get(old_key) == bad:
            del facts[old_key]
            facts[new_key] = int(facts.get(new_key) or 0) + actual
    questengine.mark_dirty('road_counter')
    credit_challenge(rec['stage'])


def daily(ctx=None):
    repair_legacy_settlement()
    b = us.union()['boss']
    day = us.day_index()
    if b.get('day') != day:
        if 0 < int(b.get('day') or 0) < day:
            # Native iPrevDamageNum/iPrevBossHp describe the completed round,
            # not the previous attempt. Freeze it before clearing today's fights.
            b['rewardRound'] = {'day': int(b['day']),
                                'records': copy.deepcopy(b.get('dailyRecords', {})),
                                'legacyClaims': copy.deepcopy(b.get('selfBossReward', {}))}
        b.update(day=day, damage=0, prevDamage=0, selfDamage={}, members={},
                 dailyRecords={}, selfBossReward={}, selfPersonalReward={},
                 tickets=0, ticketsDay=day, refreshTime=(day + 1) * 86400)
        row = cfg.boss_base().get(int(b.get('progress') or 1), {})
        b['hp'] = int(row.get('m_Hp') or 0)
        us.mark()
    _challenge_state()
    return b


def info_map():
    b = daily()
    previous = reward_round(b).get('records', {})
    return {str(bid): {'iRefreshTime': b['refreshTime'],
                     'iCurBossHp': cfg.boss_base()[bid]['m_Hp'] - int(b.get('dailyRecords', {}).get(str(bid), {}).get('damage') or 0),
                     'iPrevBossHp': cfg.boss_base()[bid]['m_Hp'] - int(previous.get(str(bid), {}).get('damage') or 0)}
            for bid in range(1, int(b.get('progress') or 1) + 1) if bid in cfg.boss_base()}


def push_info(ctx):
    rows = [{'iProgress': int(bid), 'iCurHp': info['iCurBossHp'],
             'iPrevHp': info['iPrevBossHp'],
             'iRefreshTime': info['iRefreshTime']}
            for bid, info in info_map().items()]
    S.add_push(ctx, 20130, {'iUnionId': us.union()['id'], 'vDataList': rows},
               'Guild boss health and unlocked difficulties')


def member_raw(member):
    b = daily()
    uid = str(S.core()._member_uid(member))
    rows = []
    bids = set(b.get('dailyRecords', {})) | set(reward_round(b).get('records', {}))
    for bid in sorted(bids, key=int):
        values = member_values(int(bid), uid, b)
        rows.append((int(bid), S.core().raw_struct('UnionMemberBossData', values)))
    return S.core().raw_map(S.core().MEMBER_TAG['mBossData'], rows)


def reward_round(boss=None):
    boss = boss if boss is not None else us.union()['boss']
    result = boss.get('rewardRound') or {}
    day = int(result.get('day') or 0)
    return result if 0 < day < int(boss.get('day') or 0) else {}


def reward_claimed(bid, boss=None):
    boss = boss if boss is not None else us.union()['boss']
    completed = reward_round(boss)
    day = str(completed.get('day'))
    claims = S.personal().get('dragonChestClaims', {}).get(day, {})
    receipt = boss.get('rewardReceipts', {}).get(day, {}).get(str(bid)) or {}
    return bool(completed.get('legacyClaims', {}).get(str(bid))) or str(bid) in claims or bool(receipt.get('items') and
        int(receipt.get('uid') or 0) == us.my_uid())


def member_values(bid, uid, boss):
    current = boss.get('dailyRecords', {}).get(str(bid), {})
    previous = reward_round(boss).get('records', {}).get(str(bid), {})
    member = current.get('members', {}).get(uid, {})
    last = member or previous.get('members', {}).get(uid, {})
    return {
        'iDamageNum': int(current.get('selfDamage', {}).get(uid) or 0),
        'iPrevDamageNum': int(previous.get('selfDamage', {}).get(uid) or 0),
        'iUseItemNum': int(member.get('useItem') or 0),
        'iLastDamageNum': int(last.get('lastDamage') or 0),
        'iLastFightTime': int(last.get('lastFightTime') or 0),
        'iBossGetRewardFlag': int(reward_claimed(bid, boss)) if uid == str(us.my_uid()) else 0,
        'iPersonalGetRewardFlag': 0,
    }


def push_member(ctx, bid, record, label='Guild boss personal damage and reward state'):
    uid = str(us.my_uid())
    values = member_values(bid, uid, us.union()['boss'])
    S.add_push(ctx, 20131, {
        'stPlayerIdType': S.core()._player_dict(us.my_zone(), us.my_uid()),
        'iUnionId': us.union()['id'], 'iProgress': int(bid),
        **{name: proto2.force0(value) for name, value in values.items()},
    }, label)


def start(ctx, stage_id, fight_uid):
    if stage_id not in stages() and stage_id not in trial_stages():
        return None
    S.require(S.member(), 3227)
    b = daily(ctx)
    trial = _is_trial(stage_id, ctx)
    bid = (stages() if stage_id in stages() else trial_stages())[stage_id]
    S.require(bid <= int(b['progress']), 3256)
    row = cfg.boss_base()[bid]
    records = b.setdefault('dailyRecords', {})
    record = records.setdefault(str(bid), {'damage': 0, 'selfDamage': {}, 'members': {}})
    pending = us.union().setdefault('pendingBattles', {})
    key = str(fight_uid)
    if key not in pending:
        if not trial:
            cost = row.get('m_Cost') or {'iItemId': 10, 'iNum': 1}
            S.require(gamedata.item_count(cost['iItemId']) >= cost['iNum'], 1200)
        pending[key] = {'stage': stage_id, 'bossId': bid, 'guildId': us.union()['id'],
                        'uid': str(us.my_uid()), 'trial': trial,
                        'day': us.day_index(), 'hp': max(0, row['m_Hp'] - record['damage']),
                        'created': us.now()}
        for old in list(pending):
            if int(pending[old].get('day') or 0) < us.day_index() - 1:
                del pending[old]
    rec = pending[key]
    S.require(not rec.get('settled'), 1358)
    S.require(rec['stage'] == stage_id)
    return {'iBossHp': rec['hp'], 'iProgress': bid,
            'iBossTotalHp': row['m_Hp'], 'iBossRemainHp': rec['hp']}


def h_refresh(ctx):
    b = daily(ctx)
    bid = S.number(S.fields(ctx), 0) or int(b['progress'])
    S.require(bid in cfg.boss_base() and bid <= int(b['progress']), 3256)
    push_info(ctx)
    record = b.get('dailyRecords', {}).get(str(bid))
    push_member(ctx, bid, record or {})
    return S.response(ctx, 21437)


def h_key_refresh(ctx):
    daily(ctx)
    S.push_wallet(ctx)
    push_key_count(ctx)
    return S.response(ctx, 21441)


def push_key_count(ctx):
    state = _challenge_state()
    S.add_push(ctx, 20134, {'iVarType': 1,
               'iValue': proto2.force0(int(state['purchased']))},
               'Guild dragon daily purchase tier')


def key_price(used, count):
    costs = cfg.split_ints(S.common('ClanBossKey'))
    S.require(costs and all(cost > 0 for cost in costs))
    S.require(used >= 0 and count > 0)
    # Native GetTicketPrice clamps to the last tier; the tiers are not a cap.
    tier_count = min(count, max(0, len(costs) - used))
    return sum(costs[used:used + tier_count]) + (count - tier_count) * costs[-1]


def h_buy_key(ctx):
    b = daily(ctx)
    count = S.number(S.fields(ctx), 0)
    S.require(count > 0, 1200)
    state = _challenge_state()
    used = int(state.get('purchased') or 0)
    S.pay(ctx, [(4, key_price(used, count))])
    S.grant(ctx, [(10, count)])
    state['extra'] = int(state.get('extra') or 0) + count
    state['purchased'] = used + count
    b['tickets'] = int(b.get('tickets') or 0) + count  # legacy UI/stat field
    push_key_count(ctx)
    S.push_wallet(ctx)
    return S.response(ctx, 21443)


def _save_auto_record(ctx, stage_id, fight_uid):
    """Reuse the normal stage auto-record parser for dragon training runs."""
    try:
        import handlers
        scene = handlers._finish_scene(ctx.get('cs') or b'')
        data = handlers._parse_finish_auto_data(ctx.get('cs') or b'')
        if data.get('save_auto'):
            handlers._save_finish_auto_challenge(ctx, stage_id, scene, data)
        # A training run should remain replayable even when the client omits
        # the optional save flag; retain the fight uid and timestamp as a
        # minimal record for the auto-battle selector.
        elif stage_id in trial_stages():
            gamedata.set_auto_challenge_record(stage_id, {
                'fight_uid': int(fight_uid), 'scene': int(scene),
                'saved_at': us.now(), 'training': 1})
    except Exception as exc:  # noqa: BLE001
        print('[union_battle] 自动战斗记录保存失败: %r' % (exc,))


def abandon(fight_uid):
    """Drop an unstarted/abandoned formal battle without spending an attempt."""
    pending = us.union().get('pendingBattles', {})
    rec = pending.get(str(fight_uid))
    if rec and not rec.get('settled'):
        pending.pop(str(fight_uid), None)
        us.mark()


def finish(ctx):
    fs = S.fields(ctx)
    payload = S.core()._sub(fs, 1)
    sid = S.number(payload, 0)
    fight_uid = S.number(payload, 8)
    S.require(sid in stages() or sid in trial_stages())
    rec = us.union().get('pendingBattles', {}).get(str(fight_uid))
    S.require(rec is not None and rec['stage'] == sid
              and rec['guildId'] == us.union()['id']
              and str(rec.get('uid')) == str(us.my_uid()), 3201)
    S.require(not rec.get('settled'), 1358)
    S.require(rec['day'] == us.day_index(), 3201)
    S.require(not S.number(payload, 16), 3201)
    finish_type = S.number(payload, 17)
    S.require(finish_type in (0, 1, 2), 3201)
    if finish_type == 1:
        # Native in-battle restart sends 10605 before 10617. Discard this
        # attempt; charging it here can exhaust the key needed for its restart.
        rec.update(settled=True, settlementVersion=2, damage=0,
                   format='restart-discarded', finishType=finish_type)
        return S.response(ctx, 10605, {
            'stSC': {'iStageId': sid},
            'iFightSceneType': S.number(fs, 2)})
    if rec.get('trial'):
        _save_auto_record(ctx, sid, fight_uid)
        rec.update(settled=True, settlementVersion=2, damage=0,
                   format='training', score=S.number(payload, 1))
        return S.response(ctx, 10605, {
            'stSC': {'iStageId': sid, 'iScore': S.number(payload, 1)},
            'iFightSceneType': S.number(fs, 2)})
    b = daily()
    bid = rec['bossId']
    row = cfg.boss_base()[bid]
    record = b.setdefault('dailyRecords', {}).setdefault(
        str(bid), {'damage': 0, 'selfDamage': {}, 'members': {}})
    damage = attempt_damage(payload, rec, row, record)
    # Consume the same wallet balance the native client displays. Starting or
    # abandoning a battle does not consume a key; replayed results are rejected above.
    state = _challenge_state()
    cost = row.get('m_Cost') or {'iItemId': 10, 'iNum': 1}
    S.pay(ctx, [(cost['iItemId'], cost['iNum'])])
    state['used'] = int(state.get('used') or 0) + 1
    _save_auto_record(ctx, sid, fight_uid)
    uid = str(us.my_uid())
    record['damage'] += damage
    record['selfDamage'][uid] = int(record['selfDamage'].get(uid) or 0) + damage
    m = record['members'].setdefault(uid, {'damage': 0, 'useItem': 0})
    previous_damage = int(reward_round(b).get('records', {}).get(str(bid), {}).get('selfDamage', {}).get(uid) or 0)
    m.update(prevDamage=previous_damage, damage=m['damage'] + damage,
             useItem=m['useItem'] + 1, lastDamage=damage, lastFightTime=us.now())
    b.update(damage=record['damage'], selfDamage=record['selfDamage'], members=record['members'],
             hp=row['m_Hp'] - record['damage'], prevDamage=record['damage'] - damage)
    b['totalDamage'] = int(b.get('totalDamage') or 0) + damage
    b.setdefault('bestSelfDamage', {})[str(bid)] = max(int(b.get('bestSelfDamage', {}).get(str(bid), 0)), record['selfDamage'][uid])
    blood = dragon_blood(record['damage'])
    injured = record['damage'] >= row['m_UnKillHp']
    record.update(dragonBlood=blood, injured=injured)
    killed = injured
    if injured:
        if bid not in b['killed']:
            b['killed'].append(bid)
        us.union()['maxProgressBoss'] = max(int(us.union().get('maxProgressBoss') or 0), bid)
        if bid + 1 in cfg.boss_base():
            b['progress'] = max(int(b['progress']), bid + 1)
    # ★★ [阶段591 ★ 修复「打到时间结束直接退回选龙页、没有伤害结算」] ★★
    #   超时 / 团灭时客户端报 iScore=0（它按"这局赢没赢"给分），但伤害是真的。
    #   原生结算界面用 iScore>0 判断「这一刀算不算数」：回 0 就跳过伤害结算、
    #   直接退回选龙页 —— 玩家看到的就是「没有伤害结算」，而票已经扣了、
    #   服务端的 damage 也记了，只是没人告诉他。
    #   公会龙衡量的是**伤害**不是通关，所以只要有伤害就必须回 iScore>=1。
    #   与 titan_ruins.finish 的同一条契约（周 Boss 已按这个口径修过）。
    score = S.number(payload, 1)
    if damage > 0:
        score = max(1, score)
    rec.update(settled=True, settlementVersion=2, damage=damage,
               format='assessed',
               score=score)
    if damage > 0:
        import best_records
        best_records.save(sid, max(1, S.number(payload, 1)),
                          (ctx.get('fight') or {}).get('honor_team') or [],
                          finish_time=S.number(payload, 10), extra=dragon_blood(damage),
                          boss=bid, damage=damage)
    import newbie_official
    newbie_official.record_action('guild_boss', fight_uid)
    import quest_progress
    quest_progress.record('guild_damage', damage, stage_id=sid, damage=damage)
    import union_quests
    if damage > 0:
        credit_challenge(sid)
        union_quests.event('dragon', action='dragon:%d' % fight_uid)
    push_info(ctx)
    push_member(ctx, bid, record)
    S.core()._queue(ctx, extra=1)
    return S.response(ctx, 10605, {'stSC': {'iStageId': sid, 'iScore': score},
                       'iFightSceneType': S.number(fs, 2)})


def h_reward(ctx):
    import dragon_rewards
    b = daily()
    bid = S.number(S.fields(ctx), 0) or int(b['progress'])
    completed = reward_round(b)
    record = completed.get('records', {}).get(str(bid), {})
    damage = int(record.get('selfDamage', {}).get(str(us.my_uid()), 0))
    # Claims are keyed by the battle round, not the date of the claim request.
    # A reward paid prematurely by an older server must not be paid again.
    personal = S.personal()
    if not completed or not dragon_rewards.award_row(bid, damage):
        ctx['response_code'] = 1074
        push_info(ctx)
        push_member(ctx, bid, {}, 'Dragon round not settled; synchronize state')
        return proto2.enc_wrap(21440, {}), 'Dragon reward not available'
    round_day = str(completed['day'])
    claims = personal.setdefault('dragonChestClaims', {}).setdefault(round_day, {})
    if reward_claimed(bid, b):
        # Reject duplicate delivery, but repair stale native caches as well.
        ctx['response_code'] = 1074
        push_member(ctx, bid, record, 'Dragon reward already claimed; synchronize flag')
        return proto2.enc_wrap(21440, {}), 'Dragon reward already claimed'
    row = dragon_rewards.award_row(bid, damage)
    # One daily chest tier, not every threshold below the player's damage.
    S.require(row and str(bid) not in claims, 1074)
    base = cfg.boss_base()[bid]
    injured = bool(record.get('injured')) or int(record.get('damage') or 0) >= int(base['m_UnKillHp'])
    rewards, boxes = dragon_rewards.roll(row, injured)
    rewards = S.grant(ctx, rewards)
    claims[str(bid)] = int(row['m_Index'])
    b.setdefault('rewardReceipts', {}).setdefault(round_day, {})[str(bid)] = {
        'version': 1, 'policy': 'offline-client-preview-uniform',
        'tier': int(row['m_Index']), 'damage': damage,
        'dragonBlood': dragon_blood(damage),
        'multiplier': 2 if injured else 1,
        'boxes': boxes, 'items': rewards, 'time': us.now(), 'uid': us.my_uid(),
        'claimDay': b['day']}
    import questengine
    questengine.mark_dirty('achievement_state')
    # The native reward callback only shows the popup. It does not mutate
    # the member's flag; this push both replaces it and fires the UI refresh.
    push_member(ctx, bid, record, 'Dragon daily reward claimed; hide claim button')
    return S.response(ctx, 21439, {'iProgress': bid, 'vRewardItem': [{'iID': i, 'iNum': n} for i, n in rewards]})


def h_firstpass(ctx):
    bid = S.number(S.fields(ctx), 0)
    damage = int(us.union()['boss'].get('bestSelfDamage', {}).get(str(bid), 0))
    S.require(damage > 0, 3257)
    requested = S.core()._vec_ints(S.fields(ctx), 1)
    taken = us.union()['boss'].setdefault('firstPass', {}).setdefault(str(bid), [])
    eligible = [r for r in cfg.dicts('BossAward') if int(r['m_ID']) == bid
                and int(r['m_Index']) in requested and int(r['m_Index']) not in taken
                and int(r['m_HpRange']) <= damage and r.get('m_FirstItem')]
    S.require(eligible, 3258)
    rewards = [pair for r in eligible for pair in cfg.split_pairs(r['m_FirstItem'])]
    rewards = S.grant(ctx, rewards)
    taken.extend(int(r['m_Index']) for r in eligible)
    return S.response(ctx, 21481, {'vRewardItem': [{'iID': i, 'iNum': n} for i, n in rewards]})


def wrap_start(fn):
    protected = S.guarded(10603, fn)
    def handle(ctx):
        stage_id = S.number(S.fields(ctx), 0)
        return protected(ctx) if stage_id in stages() or stage_id in trial_stages() else fn(ctx)
    return handle


def wrap_finish(fn):
    protected = S.guarded(10605, finish)
    def handle(ctx):
        sid = S.number(S.core()._sub(S.fields(ctx), 1), 0)
        return protected(ctx) if sid in stages() or sid in trial_stages() else fn(ctx)
    return handle


def wrap_restart(fn):
    def restart(ctx):
        previous = ctx.get('fight') or {}
        sid = S.number(S.fields(ctx), 0) or int(previous.get('stage') or 0)
        rec = us.union().get('pendingBattles', {}).get(str(previous.get('uid')))
        S.require(rec is not None and rec['stage'] == sid
                  and rec['guildId'] == us.union()['id']
                  and str(rec.get('uid')) == str(us.my_uid()), 3201)
        S.require(rec['day'] == us.day_index(), 3201)
        result = fn(ctx)
        if ctx.get('energy_deny'):
            return result
        # The native restart response only carries the new fight ID. Register
        # its server reservation before the client can submit the next result.
        trial_ctx = dict(ctx, dragon_trial=bool(rec.get('trial')))
        start(trial_ctx, sid, ctx['fight']['uid'])
        return result
    protected = S.guarded(10617, restart)
    def handle(ctx):
        previous = ctx.get('fight') or {}
        sid = S.number(S.fields(ctx), 0) or int(previous.get('stage') or 0)
        return protected(ctx) if sid in stages() or sid in trial_stages() else fn(ctx)
    return handle
