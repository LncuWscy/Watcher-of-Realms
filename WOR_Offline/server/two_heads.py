"""Weekly Two Heads battles with issued fight IDs, measured HP and receipts."""
import copy
import functools
import random
import re

import builders
import gamedata
import item_guard
import proto2
import union_cfg as cfg
import union_service as S
import union_state as us
from sdp import T_MAP, T_SBEG, w_header, w_pos, w_sbeg, w_send, w_varint


@functools.lru_cache(maxsize=1)
def bases():
    return {int(r['m_ID']): r for r in cfg.dicts('TwoHeadsBase')}


@functools.lru_cache(maxsize=1)
def stages():
    return {int(r['m_StageID']): bid for bid, r in bases().items()}


@functools.lru_cache(maxsize=1)
def display_stages():
    return {int(sid) for r in bases().values() for sid in r.get('m_StageMapID') or []}


def week():
    return us.week_index(us.now())


def end_time():
    return ((week() + 1) * 7 - 3) * 86400


def unlocked():
    previous = int(S.common('uiUnlockTwoHeadsBossId') or 7)
    return (S.member() and gamedata.stage_score(1008004) > 0
            and int(us.union()['boss'].get('progress') or 1) > previous)


def record(bid):
    S.require(bid in bases())
    return us.union()['twoHeads'].setdefault('records', {}).setdefault(str(bid), {
        'damage': 0, 'prevDamage': 0, 'selfDamage': {}, 'members': {}, 'claimed': {}, 'receipts': {}})


def costs(bid):
    return cfg.split_pairs(bases()[bid]['m_CostItem'])


def sync(ctx=None):
    root = us.union()['twoHeads']
    if not root.get('version'):
        root['legacyBeforeRepair'] = copy.deepcopy(root)
        bid = int(root.get('bossId') or min(bases()))
        if bid in bases():
            row = record(bid)
            for field in ('damage', 'selfDamage', 'members'):
                row[field] = copy.deepcopy(root.get(field) or row[field])
            # Preserve old claims conservatively; never pay legacy tiers again.
            if (root.get('selfReward') or {}).get(str(bid)):
                row['claimed'][str(us.my_uid())] = True
        root.update(version=1, week=week(), pending={})
    if root['week'] != week():
        root.setdefault('history', {})[str(root['week'])] = copy.deepcopy(root.get('records') or {})
        root.update(week=week(), records={}, pending={}, damage=0, selfDamage={}, members={}, selfReward={})
    root['refreshTime'] = end_time()
    root['bossId'] = min(bases())
    root.setdefault('pending', {})
    if unlocked():
        wallet = S.personal().setdefault('twoHeadsTickets', {})
        for bid in bases():
            for iid, amount in costs(bid):
                key = str(iid)
                if wallet.get(key) == week():
                    continue
                used = sum(int(r['members'].get(str(us.my_uid()), {}).get('fightNum') or 0) * amount
                           for b, r in root.get('records', {}).items() if (iid, amount) in costs(int(b)))
                deficit = max(0, amount - used - gamedata.item_count(iid))
                if deficit:
                    gamedata.add_item(iid, deficit)
                wallet[key] = week()
    if ctx is not None:
        push_wallet(ctx)
    us.mark()
    return root


def push_wallet(ctx):
    ids = sorted({iid for bid in bases() for iid, _ in costs(bid)})
    ctx.setdefault('union_service_push', []).extend(
        (op, raw, 'Two Heads absolute ticket balance') for op, raw in
        builders.push_special([(iid, gamedata.item_count(iid)) for iid in ids]))


def info_map():
    sync()
    if not unlocked():
        return {}
    return {str(bid): {'iRefreshTime': end_time(),
                      'iCurBossHp': max(0, int(row['m_Hp']) - record(bid)['damage']),
                      'iPrevBossHp': max(0, int(row['m_Hp']) - record(bid)['prevDamage'])}
            for bid, row in bases().items()}


def previous_record(bid):
    return us.union()['twoHeads'].get('history', {}).get(str(week()-1), {}).get(str(bid))


def member_data(bid, uid=None):
    uid = str(us.my_uid() if uid is None else uid)
    row, previous = record(bid), previous_record(bid) or {}
    member = row['members'].get(uid) or {}
    pending = reward_record(bid) if uid == str(us.my_uid()) else None
    claimed = bool(row['claimed'].get(uid) or previous.get('claimed', {}).get(uid))
    pending_damage = (pending['selfDamage'].get(uid, 0) if pending is not None and pending is not row else 0)
    return {'stRoleId': S.core()._player_dict(us.my_zone(), int(uid)),
            'ulDamageNum': proto2.force0(int(row['selfDamage'].get(uid) or 0)),
            'ulPrevDamageNum': proto2.force0(int(pending_damage)),
            'uiFightNum': proto2.force0(int(member.get('fightNum') or 0)),
            'uiBossGetRewardFlag': proto2.force0(int(claimed and pending is None)),
            'ulLastDamageNum': proto2.force0(int(member.get('lastDamage') or 0))}


def member_field(uid):
    raw = bytearray(w_header(8, T_MAP) + w_varint(len(bases())))
    for bid in bases():
        raw += (w_pos(0, bid) + w_sbeg(0)
                + proto2.enc_struct('CmdUnionMemberTwoHeadsBossData', member_data(bid, uid)) + w_send(0))
    return {'__raw': bytes(raw)}


def init_fields(result, ctx):
    sync(ctx)
    result['mTwoHeadsBossData'] = info_map()
    for member in result.get('vMembers') or []:
        uid = (member.get('stPlayerIdType') or {}).get('iUid', us.my_uid())
        member['mTwoHeadsBossData'] = member_field(uid)
    publish(ctx)


def eligible(bid, damage):
    blood = int(damage) // cfg.dragon_crystal_divisor()
    return [r for r in cfg.two_heads_reward_for(bid) if blood >= r['m_IntegralQuest']]


def reward_record(bid):
    uid = str(us.my_uid())
    row = record(bid)
    if eligible(bid, row['selfDamage'].get(uid, 0)) and not row['claimed'].get(uid):
        return row
    history = us.union()['twoHeads'].get('history', {})
    for key in sorted(history, key=int, reverse=True):
        prior = history[key].get(str(bid))
        if prior and eligible(bid, prior['selfDamage'].get(uid, 0)) and not prior['claimed'].get(uid):
            return prior
    return None


def publish(ctx, bid=None):
    sync()
    S.add_push(ctx, 20366, {'uiUnionId': us.union()['id'], 'vDataList': [
        {'uiBossId': int(key), 'ulCurBossHp': row['iCurBossHp'],
         'ulPrevHp': row['iPrevBossHp'], 'uiRefreshTime': end_time()} for key, row in info_map().items()]},
        'Two Heads weekly HP and deadline')
    for boss in ([bid] if bid else bases()):
        S.add_push(ctx, 20367, {'uiBossId': boss, 'stMemberData': member_data(boss)},
                   'Two Heads personal damage and claim flag')
        reward = reward_record(boss)
        damage = int((reward or {}).get('selfDamage', {}).get(str(us.my_uid()), 0))
        S.add_push(ctx, 20368, {'uiBossId': boss, 'ulDamageNum': proto2.force0(damage),
                              'bKill': bool(reward and reward['damage'] >= int(bases()[boss]['m_KillHp']))},
                   'Two Heads earned pending reward')
    push_wallet(ctx)


def start(ctx, sid, fight_uid):
    if sid not in stages():
        return None
    S.require(unlocked(), 3249)
    root = sync(ctx)
    bid = stages()[sid]
    S.require(info_map()[str(bid)]['iCurBossHp'] > 0, 3256)
    S.require(all(gamedata.item_count(i) >= n for i, n in costs(bid)), 1200)
    key = str(fight_uid)
    root['pending'].setdefault(key, {'stage': sid, 'boss': bid, 'guild': us.union()['id'],
        'uid': str(us.my_uid()), 'week': week(), 'hp': info_map()[str(bid)]['iCurBossHp']})
    pending = root['pending'][key]
    S.require(not pending.get('settled') and pending['stage'] == sid, 1358)
    return {'iBossHp': pending['hp'], 'iBossTotalHp': int(bases()[bid]['m_Hp']),
            'iBossRemainHp': pending['hp'], 'iProgress': bid}


def reservation(sid, uid):
    S.require(unlocked(), 3249)
    root = sync()
    pending = root['pending'].get(str(uid))
    S.require(pending and pending['stage'] == sid and pending['week'] == week()
              and pending['guild'] == us.union()['id'] and pending['uid'] == str(us.my_uid()), 3201)
    S.require(not pending.get('settled'), 1358)
    return pending


def measured_damage(pending, submitted):
    total = S.number(submitted, 3)
    hp = int(bases()[pending['boss']]['m_Hp'])
    modern = total > 0 or S.core()._field(submitted, 4) is not None
    remain = S.number(submitted, 4) if modern else pending['hp'] - S.number(submitted, 0)
    S.require(total in (0, hp) and 0 <= remain <= pending['hp'])
    return pending['hp'] - remain


def finish(ctx):
    fs = S.fields(ctx)
    payload = S.core()._sub(fs, 1)
    sid, uid = S.number(payload, 0), S.number(payload, 8)
    pending = reservation(sid, uid)
    S.require(not S.number(payload, 16))
    submitted = S.core()._field(payload, 15)
    S.require(submitted is not None and submitted.typ == T_SBEG)
    damage = measured_damage(pending, S.core()._sub(payload, 15))
    S.require('previewDamage' not in pending or pending['previewDamage'] == damage)
    pending['previewDamage'] = damage
    # ★★ [阶段591 ★ 与公会龙同一条修复] ★★
    #   超时/团灭时客户端报 iScore=0，原生结算界面据此跳过伤害结算、
    #   直接退回选 Boss 页。双子 Boss 衡量的是伤害不是通关，所以只要有伤害
    #   就必须回 iScore>=1，否则票扣了、伤害记了，玩家却看不到。
    score = S.number(payload, 1)
    if damage > 0:
        score = max(1, score)
    return S.response(ctx, 10605, {'stSC': {'iStageId': sid, 'iScore': score},
                                  'iFightSceneType': S.number(fs, 2)})


def h_confirm(ctx):
    fs = S.fields(ctx)
    sid, bid, uid = S.number(fs, 0), S.number(fs, 2), S.number(fs, 5)
    pending = reservation(sid, uid)
    S.require(bid == pending['boss'])
    submitted = S.core()._field(fs, 1)
    S.require(submitted is not None and submitted.typ == T_SBEG)
    damage = measured_damage(pending, S.core()._sub(fs, 1))
    S.require('previewDamage' not in pending or pending['previewDamage'] == damage)
    heroes = pending.get('heroes') or []
    S.require(heroes and all(gamedata.hero(h) for h in heroes), 1200)
    row = record(bid)
    hp = int(bases()[bid]['m_Hp'])
    S.require(pending['hp'] == hp - row['damage'])
    S.pay(ctx, costs(bid))
    row['prevDamage'] = row['damage']
    row['damage'] += damage
    me = str(us.my_uid())
    row['selfDamage'][me] = int(row['selfDamage'].get(me) or 0) + damage
    member = row['members'].setdefault(me, {})
    member.update(damage=row['selfDamage'][me], fightNum=int(member.get('fightNum') or 0) + 1,
                  lastDamage=damage, lastFightTime=us.now())
    pending.update(settled=True, damage=damage)
    root = us.union()['twoHeads']
    root.update(damage=row['damage'], hp=hp-row['damage'], prevHp=hp-row['prevDamage'],
                selfDamage=row['selfDamage'], members=row['members'])
    import best_records
    best_records.save(sid, 1, pending.get('honor_team') or gamedata.hero_fights(heroes),
                      extra=damage // cfg.dragon_crystal_divisor(), boss=bid, damage=damage, fight_uid=uid)
    publish(ctx, bid)
    return S.response(ctx, 21485)


@functools.lru_cache(maxsize=1)
def item_tables():
    return ({int(r['m_ItemId']): r for r in cfg.dicts('Item')},
            {int(r['m_DropGroupId']): r for r in cfg.dicts('DropGroup')})


def fixed_rewards(tier, rng):
    items, groups = item_tables()
    native = next(r for r in cfg.dicts('TwoHeadsReward')
                  if r['m_ID'] == tier['m_ID'] and r['m_Number'] == tier['m_Number'])
    shown = dict(cfg.split_pairs(native['m_ShowReward']))
    result = []
    for iid, amount in tier['m_FixedReward']:
        item = items.get(iid)
        S.require(item is not None)
        if int(item['m_ItemType']) != 82:
            result.append((iid, amount))
            continue
        # Hidden server weights are unavailable. Reuse the documented offline
        # preview policy, retaining configured draw counts and quantity ranges.
        candidates = {}
        for group in item['m_ItemUseToDropGroup']:
            parts = re.split(r'[\s,;]+', str(groups.get(group, {}).get('m_ItemIconNum') or '').strip(' ;,'))
            S.require(parts and len(parts) % 3 == 0)
            for pos in range(0, len(parts), 3):
                candidate, low, high = map(int, parts[pos:pos+3])
                S.require(item_guard.known(candidate) and 0 < low <= high)
                candidates[candidate] = (candidate, low, high)
        count = int(shown.get(iid) or amount)
        S.require(0 < count <= len(candidates) and 0 < amount <= 10)
        for _ in range(amount):
            result.extend((candidate, rng.randint(low, high))
                          for candidate, low, high in rng.sample(list(candidates.values()), count))
    return result


def additional_rewards(tier, rng):
    pool = [(i, n, w) for i, n, w in tier['m_AdditionalRewardWeight'] if w > 0]
    count = int(tier['m_AdditionalRewardNumber'])
    S.require(0 <= count <= 100 and pool)
    S.require(tier['m_RepeatDrop'] or count <= len(pool))
    result = []
    for _ in range(count):
        selected = rng.choices(pool, weights=[p[2] for p in pool], k=1)[0]
        S.require(item_guard.known(selected[0]) and selected[1] > 0)
        result.append(selected[:2])
        if not tier['m_RepeatDrop']:
            pool.remove(selected)
    return result


def h_reward(ctx):
    S.require(unlocked(), 3249)
    sync()
    bid = S.number(S.fields(ctx), 0)
    S.require(bid in bases())
    row = reward_record(bid)
    S.require(row is not None, 1200)
    me = str(us.my_uid())
    tier = max(eligible(bid, row['selfDamage'][me]), key=lambda r: r['m_Number'])
    rng = random.SystemRandom()
    fixed, additional = fixed_rewards(tier, rng), additional_rewards(tier, rng)
    fixed = S.grant(ctx, fixed)
    additional = S.grant(ctx, additional)
    row['claimed'][me] = True
    row['receipts'][me] = {'tier': tier['m_Number'], 'items': [list(pair) for pair in fixed],
                           'additional': [list(pair) for pair in additional],
                           'policy': 'offline-preview-uniform-distinct+configured-weighted-additional',
                           'time': us.now()}
    publish(ctx, bid)
    return S.response(ctx, 21489, {'vRewardItem': [builders.item(i,n) for i,n in fixed],
                                  'vAdditionalItem': [builders.item(i,n) for i,n in additional]})


def h_refresh(ctx):
    S.require(unlocked(), 3249)
    bid = S.number(S.fields(ctx), 0)
    S.require(bid == 0 or bid in bases())
    publish(ctx)
    return S.response(ctx, 21487)


def h_rank(ctx):
    S.require(unlocked(), 3249)
    sync()
    bid = S.number(S.fields(ctx), 0)
    S.require(bid in bases())
    row = record(bid)
    damage = int(row['selfDamage'].get(str(us.my_uid())) or 0)
    return S.response(ctx, 21491, {'uiBossId': bid, 'vRankDataList': [{
        'stRole': S.core()._player_dict(us.my_zone(), us.my_uid()),
        'ulDamageNum': damage, 'uiUnionId': us.union()['id'],
        'sUnionBanner': str(us.union().get('banner') or ''), 'uiRoleLevel': us.my_level(),
        'sRoleName': us.my_name(), 'uiFightNum': int(row['members'].get(str(us.my_uid()), {}).get('fightNum') or 0)}]})


def install(handlers):
    handlers.update({op: S.guarded(op, fn) for op, fn in {
        21485: h_confirm, 21487: h_refresh, 21489: h_reward, 21491: h_rank}.items()})
    old_start, old_finish = handlers[10603], handlers[10605]
    def begin(ctx):
        sid = S.number(S.fields(ctx), 0)
        S.require(sid in stages(), 3256)
        result = old_start(ctx)
        fight = ctx.get('fight') or {}
        pending = us.union()['twoHeads'].get('pending', {}).get(str(fight.get('uid')))
        S.require(pending and fight.get('heroes'), 1200)
        pending['heroes'] = list(fight['heroes'])
        pending['honor_team'] = copy.deepcopy(fight.get('honor_team') or [])
        hero_bases = [int((gamedata.hero(uid) or {}).get('iBaseId') or 0) for uid in pending['heroes']]
        S.require(all(hero_bases) and len(set(hero_bases)) == len(hero_bases), 3256)
        return result
    protected_start = S.guarded(10603, begin)
    protected_finish = S.guarded(10605, finish)
    handlers[10603] = lambda ctx: (protected_start(ctx)
        if S.number(S.fields(ctx), 0) in stages() or S.number(S.fields(ctx), 0) in display_stages() else old_start(ctx))
    handlers[10605] = lambda ctx: (protected_finish(ctx)
        if S.number(S.core()._sub(S.fields(ctx), 1), 0) in stages()
        or S.number(S.core()._sub(S.fields(ctx), 1), 0) in display_stages() else old_finish(ctx))
