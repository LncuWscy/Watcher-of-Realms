"""Validated local guild lifecycle and daily activities, without implicit joining."""
import copy
import functools
import random
import threading

import builders
import gamedata
import proto2
import union_cfg as cfg
import union_state as us
from sdp import T_SBEG, T_VEC

LOCK = threading.RLock()
RAISE_UNLOCK_STAGE = 1102001


class GuildError(Exception):
    def __init__(self, code):
        self.code = code


def require(ok, code=3201):
    if not ok:
        raise GuildError(code)


def core():
    import union_handlers
    return union_handlers


def fields(ctx):
    return core()._top(ctx.get('cs') or b'')


def number(fs, tag, default=0):
    return core()._int(fs, tag, default)


def common(name):
    return next((r['m_Paramter'] for r in cfg.dicts('CommonConfig')
                 if r['m_Config'] == name), '')


def personal():
    return us.root().setdefault('unionPersonal', {})


def directory():
    return us.root().setdefault('unionDirectory', {})


def member():
    u = us.union()
    return int(u.get('id') or 0) > 0 and int(u.get('post') or 0) > 0 and us.find_member() is not None


def unlocked():
    return gamedata.stage_score(int(cfg.union_config('iUnionFuncUnlock', 1003006))) > 0


def reset_membership(exit_time=0):
    p = personal()
    p['items'] = copy.deepcopy(us.union().get('items') or p.get('items') or {})
    u = us._blank_union()
    u['items'] = copy.deepcopy(p['items'])
    u['lastExitTime'] = exit_time
    us.root()['union'] = u
    us.mark()
    return u


def migrate():
    """Remove only the untouched guild created by the old login handler."""
    p = personal()
    if not p.get('protocol_uid_v1'):
        import state
        old = int((state.get('meta') or {}).get('uid') or 0)
        new = us.my_uid()
        def remap(value):
            if isinstance(value, list):
                for row in value:
                    remap(row)
            elif isinstance(value, dict):
                for key in ('uid', 'iUid'):
                    if value.get(key) == old:
                        value[key] = new
                for key, child in list(value.items()):
                    if key in ('selfDamage', 'selfDamagePrev', 'selfUseItem', 'members') and isinstance(child, dict):
                        if str(old) in child and str(new) not in child:
                            child[str(new)] = child.pop(str(old))
                    remap(child)
        if old and old != new:
            remap(us.union())
            remap(directory())
        p['protocol_uid_v1'] = 1
        us.mark()
    if p.get('explicit_membership_v1'):
        return
    u = us.union()
    members = u.get('members') or []
    untouched = (
        int(u.get('id') or 0) > 0 and u.get('name', '').endswith('\u7684\u540c\u76df')
        and not (u.get('meta') or {}).get('explicitMembership')
        and len(members) == 1 and core()._member_uid(members[0]) == us.my_uid()
        and int(u.get('post') or 0) == cfg.POST_MASTER
        and int(u.get('level') or 1) == 1
        and not any(u.get(k) for k in ('bulletin', 'innerMessage', 'exp', 'weekActive',
                                       'weekExp', 'maxProgressBoss', 'dissolveTime'))
        and not any(int(v or 0) for v in (u.get('items') or {}).values())
        and not any((u.get('raise') or {}).get('commit', {}).values())
        and not any((u.get('shop') or {}).get('bought', {}).values())
        and not any(m.get('totalActive') for m in members)
        and all(not any((u.get(k) or {}).get(n) for n in
                        ('damage', 'totalDamage', 'members', 'killed', 'selfDamage', 'firstPass', 'selfReward'))
                for k in ('boss', 'weekBoss', 'twoHeads')))
    if untouched:
        us.root()['legacyAutoUnionBackup'] = copy.deepcopy(u)
        reset_membership()
        print('[union_service] archived untouched implicitly created guild')
    p['explicit_membership_v1'] = 1
    us.mark()


def sync_period():
    u = us.union()
    if not member():
        return
    meta = u.setdefault('meta', {})
    day, week = us.day_index(), us.week_index()
    if meta.get('activityWeek', week) != week:
        u['lastWeekActive'] = int(u.get('weekActive') or 0)
        u['lastWeekQuestExp'] = int(u.get('weekQuestExp') or 0)
        meta['lastWeekLevel'] = int(u.get('level') or 1)
        for m in u['members']:
            m['lastWeekActive'] = int(m.get('weekActive') or 0)
            m['weekActive'] = 0
        u.update(weekActive=0, weekExp=0, weekQuestExp=0, welfareFlag=0, mailTimes=0)
    meta['activityWeek'] = week
    if meta.get('activityDay', day) != day:
        u['curDayTotalActive'] = 0
    meta['activityDay'] = day
    for m in u['members']:
        history = m.setdefault('activeDays', {})
        m['activeDays'] = {k: v for k, v in history.items() if day - 6 <= int(k) <= day}
        m['sevenActive'] = [int(m['activeDays'].get(str(d), 0)) for d in range(day - 6, day + 1)]
    u['sevenTotalActive'] = sum(sum(m['sevenActive']) for m in u['members'])
    if int(u.get('dissolveTime') or 0) and us.now() >= int(u['dissolveTime']) + int(cfg.union_config('iDisbandUnionTime', 259200)):
        directory().pop(str(u['id']), None)
        reset_membership()
    us.mark()


def add_activity(amount):
    u = us.union()
    m = us.find_member()
    require(member(), 3227)
    day = str(us.day_index())
    m.setdefault('activeDays', {})[day] = int(m.get('activeDays', {}).get(day, 0)) + amount
    m['totalActive'] = int(m.get('totalActive') or 0) + amount
    m['weekActive'] = int(m.get('weekActive') or 0) + amount
    u['weekActive'] = int(u.get('weekActive') or 0) + amount
    u['curDayTotalActive'] = int(u.get('curDayTotalActive') or 0) + amount
    limit = int(cfg.union_config('iUnionMaxEXPEveryWeek', 15000))
    exp = min(amount, max(0, limit - int(u.get('weekExp') or 0)))
    u['weekExp'] = int(u.get('weekExp') or 0) + exp
    u['exp'] = int(u.get('exp') or 0) + exp
    levels = cfg.union_level()
    while u['level'] + 1 in levels and u['exp'] >= int(levels[u['level']]['m_UnionEXP']):
        u['exp'] -= int(levels[u['level']]['m_UnionEXP'])
        u['level'] += 1
    sync_period()


def raise_unlocked():
    return (member() and unlocked()
            and int(us.union().get('level') or 0) >= int(cfg.union_config('uiUnionRaiseUnionLevel', 1))
            and gamedata.stage_score(RAISE_UNLOCK_STAGE) > 0)


def raise_rows():
    u = us.union()
    if not raise_unlocked():
        return []
    r = u['raise']
    day = us.day_index()
    if int(r.get('day') or 0) != day or not r.get('slots'):
        eligible = [d for d in cfg.dicts('UnionRaise')
                    if int(d['m_RaiseProbability']) > 0
                    and int(d['m_RaiseUnionLevel']) <= int(u['level'])
                    and gamedata.stage_score(int(d['m_RaiseEnableStage'])) > 0]
        rng = random.Random('%d:%d' % (int(u['id']), day))
        selected = []
        for _ in range(min(int(cfg.union_config('iUnionRaiseTaskNum', 3)), len(eligible))):
            row = rng.choices(eligible, weights=[int(d['m_RaiseProbability']) for d in eligible])[0]
            selected.append(int(row['m_ID']))
            eligible.remove(row)
        r.update(day=day, slots=selected, commit={})
        us.mark()
    return [{'iId': rid, 'iCommitNum': proto2.force0(int(r['commit'].get(str(rid), 0)))}
            for rid in r['slots']]


def add_push(ctx, op, values, label):
    ctx.setdefault('union_service_push', []).append((op, proto2.enc_wrap(op, values), label))


def push_wallet(ctx):
    add_push(ctx, 20206, {'vItem': core()._item_rows(us.union())}, 'Union wallet')
    ctx.setdefault('union_service_push', []).extend(
        (op, raw, 'Guild ticket absolute balance')
        for op, raw in builders.push_special([(10, gamedata.item_count(10)),
                                             (28, gamedata.item_count(28))]))


def push_week_claim(ctx):
    week = us.week_index()
    marker = personal().get('taskRewardWeek')
    claimed = marker in (str(week), '%d:%d' % (us.union()['id'], week))
    timestamp = int(personal().get('taskRewardTime') or (week * 7 - 3) * 86400 + 1) if claimed else 0
    add_push(ctx, 20134, {'iVarType': 11, 'iValue': timestamp}, 'Guild weekly reward claim timestamp')


def grant(ctx, pairs):
    import pantheon
    pairs = pantheon.guild_reward_pairs(pairs)
    normal = []
    for iid, amount in pairs:
        if iid == 28:
            gamedata.add_item(28, amount)
        elif iid == 12:
            add_activity(amount)
        else:
            gamedata.add_item(iid, amount)
            normal.append((iid, amount))
    if normal:
        ctx.setdefault('union_service_push', []).extend(builders.reward_pushes(normal))
    push_wallet(ctx)
    core()._queue(ctx, extra=1)
    return pairs


def pay(ctx, pairs):
    totals = {}
    for iid, amount in pairs:
        require(iid > 0 and amount > 0)
        totals[iid] = totals.get(iid, 0) + amount
    require(all(gamedata.item_count(i) >= n for i, n in totals.items()),
            1012 if 4 in totals else 1200)
    for iid, amount in totals.items():
        require(gamedata.spend_item(iid, amount), 1200)
    ctx.setdefault('union_service_push', []).extend(builders.reward_pushes([(i, -n) for i, n in totals.items()]))
    if 10 in totals:
        push_wallet(ctx)


def response(ctx, op, values=None):
    return proto2.enc_wrap(op + 1, values or {}), 'Guild_%d(saved)' % op


def h_init(ctx):
    u = us.union()
    if member():
        import union_battle
        union_battle.daily(ctx)
        union_battle.push_key_count(ctx)
        push_wallet(ctx)
        push_week_claim(ctx)
        core()._sync_self(u)
        result = core().sc_fields(u)
        result['mBossInfo'] = union_battle.info_map()
        import titan_ruins
        titan_ruins.sync(ctx)
        titan_ruins.init_fields(result)
        import two_heads
        two_heads.init_fields(result, ctx)
        core()._mark_extra_pushed(u)
        import union_quests
        union_quests.login(ctx)
    else:
        # Omit the guild brief and member vector without membership. An empty
        # explicitly encoded struct-vector fails the native SDP decoder.
        result = {'stSelfUnionInfo': {'iLastExitTime': int(u.get('lastExitTime') or 0)}}
    return response(ctx, 21401, result)


def validate_attr(attr, creating=False):
    u = us.union()
    if creating or 'sUnionName' in attr:
        name = str(attr.get('sUnionName') or '').strip()
        size = sum(1 if ord(c) < 128 else 2 for c in name)
        require(4 <= size <= 20 and all(ord(c) >= 32 for c in name), 3238)
    for key, limit, err in (('sUnionSecondName', 4, 3239), ('sBulletin', 150, 3240), ('sInnerMessage', 150, 3241)):
        if key in attr:
            val = str(attr[key])
            require(sum(1 if ord(c) < 128 else 2 for c in val) <= limit
                    and all(ord(c) >= 32 for c in val), err)
    if 'iJoinType' in attr:
        require(int(attr['iJoinType']) in (0, 1, 2))
    for key, typ, err in (('iBannerId', 1, 3242), ('iBannerBgId', 0, 3243)):
        if int(attr.get(key) or 0):
            flag = next((r for r in cfg.dicts('UnionFlag') if int(r['m_Id']) == int(attr[key]) and int(r['m_Type']) == typ), None)
            require(flag is not None, err)
            require(not int(flag['m_HeadItemId']) or int(u['items'].get(str(flag['m_HeadItemId']), 0)) > 0, err)


def h_create(ctx):
    require(not member(), 3226)
    require(not us.union().get('lastExitTime') or us.now() >= us.union()['lastExitTime'] + int(cfg.union_config('iUnionDropOut', 3600)), 3216)
    attr = core()._attr_from_cs(fields(ctx))
    validate_attr(attr, True)
    name = attr['sUnionName'].strip()
    require(not any(u['name'] == name for u in directory().values()), 3202)
    pay(ctx, cfg.split_pairs(common('vUnionCreate')))
    old_wallet = copy.deepcopy(us.union().get('items') or {})
    reset_membership()
    u = core().create_union(attr=attr)
    # Preserve valid short Chinese names; legacy _clamp_name used codepoints.
    u['name'] = name
    u['tag'] = attr.get('sUnionSecondName') or name[:2]
    used = {int(k) for k in directory()}
    while u['id'] in used:
        u['id'] += 1
    u['items'] = old_wallet
    u['meta']['explicitMembership'] = True
    import union_battle
    union_battle.daily(ctx)
    directory()[str(u['id'])] = copy.deepcopy(u)
    core()._queue(ctx, base=1, extra=1)
    return response(ctx, 21403, core().sc_fields(u))


def h_update(ctx):
    attr = core()._attr_from_cs(fields(ctx))
    validate_attr(attr)
    fees = []
    for field, key, fee in (('sUnionName', 'name', 'vModifyUnionName'), ('sUnionSecondName', 'tag', 'vModifyUnionAbbreviation')):
        if field in attr and str(attr[field]) != us.union().get(key, ''):
            fees.extend(cfg.split_pairs(common(fee)))
    pay(ctx, fees)
    result = core().h_update_attr(ctx)
    if 'sUnionName' in attr:
        us.union()['name'] = attr['sUnionName'].strip()
    return result


def known_guilds():
    result = dict(directory())
    if member():
        result[str(us.union()['id'])] = us.union()
    return list(result.values())


def h_list(ctx):
    op = ctx['op']
    fs = fields(ctx)
    rows = known_guilds()
    if op == 21425:
        term = core()._str(fs, 0).strip()
        rows = [u for u in rows if term in u['name'] or term == str(u['id'])]
    elif op == 21433:
        ids = core()._vec_ints(fs, 0)
        rows = [u for u in rows if u['id'] in ids]
    elif op == 21427:
        for tag, key in ((0, 'joinType'), (1, 'languageId')):
            value = number(fs, tag)
            if value:
                rows = [u for u in rows if int(u.get(key) or 0) == value]
        tag = number(fs, 2)
        if tag:
            rows = [u for u in rows if int(u.get('meta', {}).get('tagId') or 0) == tag]
        low, high = number(fs, 3), number(fs, 4)
        rows = [u for u in rows if len(u['members']) >= low and (high <= 0 or len(u['members']) <= high)]
        if not number(fs, 5):
            rows = [u for u in rows if len(u['members']) < us.max_members()]
        low, high = number(fs, 6), number(fs, 7)
        rows = [u for u in rows if int(u.get('totalFightPower') or 0) >= low and (high <= 0 or int(u.get('totalFightPower') or 0) <= high)]
    rows.sort(key=lambda u: (-int(u.get('sevenTotalActive') or 0), u['id']))
    values = [core().simple_row(u) for u in rows]
    result = {'vUnionInfo' if op == 21425 else 'vUnionInfos': values}
    if op == 21429:
        result.update(iSelfUnionRank=next((i + 1 for i, u in enumerate(rows) if member() and u['id'] == us.union()['id']), 0), iLanguageId=number(fs, 0))
    return response(ctx, op, result)


def h_detail(ctx):
    want = number(fields(ctx), 0)
    u = next((u for u in known_guilds() if u['id'] == want), None)
    require(u is not None, 3228)
    members = [{'stPlayerIdType': core()._player_dict(core()._member_zone(m), core()._member_uid(m)),
                'iPostId': m['post'], 'iJoinTime': m['joinTime'], 'iTotalHistoryActive': int(m.get('totalActive') or 0)} for m in u['members']]
    return response(ctx, 21431, {'stUnionInfo': core().union_brief(u), 'vMembers': members})


def h_join(ctx):
    require(not member(), 3226)
    want = number(fields(ctx), 1)
    u = directory().get(str(want))
    require(u is not None, 3228)
    require(not u.get('dissolveTime'), 3230)
    require(us.now() >= int(us.union().get('lastExitTime') or 0) + int(cfg.union_config('iUnionDropOut', 3600)), 3216)
    require(core().my_power() >= int(u.get('joinPowerLimit') or 0), 3229)
    require(len(u['members']) < us.max_members(), 3204)
    if int(u.get('joinType') or 0) != 0:
        require(not any(core()._member_uid(m) == us.my_uid() for m in u['applyList']), 3235)
        u['applyList'].append({'uid': us.my_uid(), 'zone': us.my_zone(), 'name': us.my_name(), 'level': us.my_level(), 'power': core().my_power(), 'time': us.now()})
    else:
        wallet = copy.deepcopy(us.union().get('items') or {})
        us.root()['union'] = copy.deepcopy(u)
        us.union().update(post=cfg.POST_MEMBER, items=wallet, lastExitTime=int(us.union().get('lastExitTime') or 0))
        us.self_member()
        us.union()['meta']['explicitMembership'] = True
        core()._queue(ctx, member={'join': 1, 'uids': [us.my_uid()]})
    return response(ctx, 21405, {'iUnionId': want})


def h_quit(ctx):
    u = us.union()
    require(int(u['post']) != cfg.POST_MASTER, 3213)
    old = u['id']
    u['members'] = [m for m in u['members'] if core()._member_uid(m) != us.my_uid()]
    directory()[str(old)] = copy.deepcopy(u)
    reset_membership(us.now())
    add_push(ctx, 20129, {'iJoin': proto2.force0(0), 'iUnionId': old,
                        'vStPlayerIdType': [core()._player_dict(us.my_zone(), us.my_uid())]}, 'Guild quit')
    return response(ctx, 21409)


def h_dissolve(ctx):
    flag = number(fields(ctx), 1)
    require(flag in (0, 1))
    u = us.union()
    u['dissolveTime'] = (int(u.get('dissolveTime') or 0) or us.now()) if flag else 0
    core()._queue(ctx, extra=1)
    return response(ctx, 21415)


def h_transfer(ctx):
    _zone, uid = core()._player(fields(ctx), 0)
    target = us.find_member(uid)
    require(target is not None and uid != us.my_uid(), 3221)
    target['post'] = cfg.POST_MASTER
    us.find_member()['post'] = cfg.POST_MEMBER
    us.union()['post'] = cfg.POST_MEMBER
    core()._queue(ctx, post=[{'stPlayerIdType': m['stPlayerIdType'], 'iPostId': m['post']} for m in (target, us.find_member())])
    return response(ctx, 21423)


def h_invite(ctx):
    u = us.union()
    if ctx['op'] == 21421:
        _zone, uid = core()._player(fields(ctx), 0)
        all_ = number(fields(ctx), 1)
        require(all_ or any(core()._member_uid(a) == uid for a in u['inviteList']), 3223)
        u['inviteList'] = [] if all_ else [a for a in u['inviteList'] if core()._member_uid(a) != uid]
        add_push(ctx, 20123, {'iInvite': 2, 'iAll': all_, 'stPlayerIdType': core()._player_dict(_zone, uid)}, 'Guild cancel invite')
    else:
        # The local server has no remote account directory. Never turn an
        # arbitrary UID into a fake member or claim an invitation was delivered.
        raise GuildError(3221)
    return response(ctx, ctx['op'])


def h_raise_refresh(ctx):
    require(raise_unlocked(), 3252)
    add_push(ctx, 20211, {'vRaiseField': raise_rows()}, 'Guild daily donations')
    return response(ctx, 21465)


def h_raise(ctx):
    require(raise_unlocked(), 3252)
    fs = fields(ctx)
    rid = number(fs, 0)
    require(rid in [r['iId'] for r in raise_rows()], 3253)
    row = next(d for d in cfg.dicts('UnionRaise') if int(d['m_ID']) == rid)
    costs = dict(cfg.split_pairs(row['m_RaiseConsumeItem']))
    requested = core()._field(fs, 1)
    require(requested is not None and requested.typ == T_VEC)
    amounts = {}
    for r in requested.value[1]:
        require(r.typ == T_SBEG)
        iid, amount = number(r.value, 0), number(r.value, 1)
        require(iid in costs and amount > 0 and amount % costs[iid] == 0)
        amounts[iid] = amounts.get(iid, 0) + amount
    count = sum(n // costs[i] for i, n in amounts.items())
    commit = us.union()['raise']['commit']
    require(0 < count <= int(row['m_RaiseEveryDayNum']) - int(commit.get(str(rid), 0)), 3251)
    pay(ctx, list(amounts.items()))
    commit[str(rid)] = int(commit.get(str(rid), 0)) + count
    grant(ctx, [(i, n * count) for i, n in cfg.split_pairs(row['m_RaiseReward'])])
    import union_quests
    union_quests.event('donate', count)
    import quest_progress
    quest_progress.record('guild_raise', count, raise_id=rid)
    add_push(ctx, 20211, {'vRaiseField': raise_rows()}, 'Guild donation progress')
    return response(ctx, 21459)


def h_mail(ctx):
    fs = fields(ctx)
    require(number(fs, 0) == us.union()['id'], 3228)
    title, content = core()._str(fs, 1).strip(), core()._str(fs, 2).strip()
    require(title and content and len(title) <= int(cfg.union_config('iUnionMailName', 20))
            and len(content) <= int(cfg.union_config('iUnionMailContent', 300)), 3245)
    u = us.union()
    require(us.now() >= int(u.get('lastMailTime') or 0) + int(cfg.union_config('iUnionMailSendIntervalTime', 60)), 3246)
    require(int(u.get('mailTimes') or 0) < int(cfg.union_config('iUnionMailSendMaxNum', 10)), 3244)
    u['lastMailTime'] = us.now()
    u['mailTimes'] = int(u.get('mailTimes') or 0) + 1
    u.setdefault('mailLog', []).append({'title': title, 'content': content, 'uid': us.my_uid(), 'time': us.now()})
    u['mailLog'] = u['mailLog'][-100:]
    add_push(ctx, 20170, {'iFromUid': us.my_uid(), 'sName': us.my_name(), 'sTitle': title, 'sContent': content}, 'Guild mail')
    core()._queue(ctx, extra=1)
    return response(ctx, 21455, {'bSuccess': True})


def h_no_reward(ctx):
    # Legacy sign/treasure operations have no active screen in this client.
    # Reject unearned claims instead of acknowledging a no-op success.
    raise GuildError(1074)


def h_week_reward(ctx):
    u = us.union()
    level = int(u['meta'].get('weekStartLevel') or u['level'])
    row = cfg.union_level()[level]
    require(int(u.get('weekQuestExp') or 0) >= int(row['m_UnionTaskRewardTarget']), 3259)
    key = str(us.week_index())
    require(personal().get('taskRewardWeek') not in (key, '%d:%d' % (u['id'], us.week_index())), 1311)
    personal()['taskRewardWeek'] = key
    personal()['taskRewardTime'] = us.now()
    rewards = row['m_UnionTaskReward']
    if isinstance(rewards, str):
        rewards = cfg.split_pairs(rewards)
    rewards = grant(ctx, rewards)
    push_week_claim(ctx)
    return response(ctx, 21451, {'vReward': [{'iID': i, 'iNum': n} for i, n in rewards]})


def h_shop_info(ctx):
    push_wallet(ctx)
    return core().h_shop_info(ctx)


def h_shop_buy(ctx):
    fs = fields(ctx)
    rid, amount = number(fs, 0), number(fs, 1)
    require(amount > 0)
    row = core()._guild_shop_row(rid)
    require(row is not None and int(row['m_PutOnShelf']) > 0, 1204)
    require(int(us.union()['level']) >= int(row['m_GuildLevel']), 3250)
    result = core().h_shop_buy(ctx)
    require('union_shop_purchase_push' in ctx, 1200)
    import union_quests
    union_quests.event('shop')
    return result


def welfare_coin():
    u = us.union()
    active = int(u.get('lastWeekActive') or 0)
    m = us.find_member() or {}
    if int(u.get('level') or 1) < int(cfg.union_config('iUnionWelfareUnionLevelLimit', 4)) or int(m.get('lastWeekActive') or 0) <= int(cfg.union_config('iUnionWelfarePersonalMixLimit', 30)):
        return 0
    base = max((coin for need, coin in cfg.union_welfare_base().items() if active >= need), default=0)
    # Client's legacy weekly activity protocol exposes the base guild coin;
    # advanced dividend coefficients are not invented from an untyped table.
    return base


def h_active_rank(ctx):
    this_week = bool(number(fields(ctx), 0))
    rows = [{'stRole': core()._player_dict(core()._member_zone(m), core()._member_uid(m)),
             'iActive': int(m.get('weekActive' if this_week else 'lastWeekActive') or 0),
             'iRoleLevel': int(m.get('level') or 1), 'sRoleName': m.get('name') or ''}
            for m in us.union()['members']]
    rows.sort(key=lambda r: -r['iActive'])
    return response(ctx, 21477, {'vRankList': rows, 'iCoinNum': welfare_coin(),
                    'iRewardFlag': int(personal().get('welfareWeek', -1) == us.week_index())})


def h_active_reward(ctx):
    coin = welfare_coin()
    require(coin > 0, 3259)
    require(personal().get('welfareWeek', -1) != us.week_index(), 1311)
    personal()['welfareWeek'] = us.week_index()
    coin = grant(ctx, [(28, coin)])[0][1]
    add_push(ctx, 20235, {'iCoinNum': coin}, 'Guild weekly activity reward')
    return response(ctx, 21479)


def role_simple():
    import state
    profile = state.get('player_profile') or {}
    return {'stRoleId': core()._player_dict(us.my_zone(), us.my_uid()),
            'sName': us.my_name(), 'iLevel': us.my_level(), 'iPower': core().my_power(),
            'iFaceId': int(profile.get('face_id') or 2001),
            'iFaceFrameId': int(profile.get('face_frame_id') or 0),
            'iUnionId': int(us.union()['id']) if member() else 0,
            'iSevenActive': sum((us.find_member() or {}).get('sevenActive') or [])}


def h_roles(ctx):
    f = core()._field(fields(ctx), 0)
    want = [] if f is None or f.typ != T_VEC else [core()._player([r], 0) for r in f.value[1]]
    values = [role_simple()] if any(uid == us.my_uid() and zone in (0, us.my_zone()) for zone, uid in want) else []
    return response(ctx, 10131, {'vRoleSimpleInfo': values})


def h_chat(ctx):
    fs = fields(ctx)
    channel = number(fs, 0)
    if channel != 2:
        return response(ctx, ctx['op'], {'iChannel': channel})
    require(member(), 3227)
    log = us.union().setdefault('chat', [])
    if ctx['op'] == 11003:
        message = core()._str(fs, 1).strip()
        require(message and len(message) <= 300 and all(ord(c) >= 32 for c in message))
        require(not log or us.now() >= int(log[-1]['iTime']) + 3)
        role = role_simple()
        entry = {'iUid': us.my_uid(), 'sName': us.my_name(), 'iChannel': 2,
                 'sMessage': message, 'iTime': us.now(), 'iFaceId': role['iFaceId'],
                 'iFaceFrameId': role['iFaceFrameId'], 'iZoneId': us.my_zone(),
                 'iLevel': us.my_level(), 'iUnionId': us.union()['id'],
                 'iChatUid': int(us.union().get('chatSequence') or 0) + 1,
                 'vUnionChatType': [1]}
        us.union()['chatSequence'] = entry['iChatUid']
        log.append(entry)
        del log[:-100]
        add_push(ctx, 20014, {'stChatInfo': entry}, 'Guild chat message')
        add_push(ctx, 20127, {'stChatInfo': {'stRoleBase': {
            'iUid': us.my_uid(), 'iZoneId': us.my_zone(), 'sName': us.my_name(),
            'iLevel': us.my_level(), 'iFaceId': role['iFaceId']},
            'sMessage': message, 'iChatUid': entry['iChatUid'], 'iTime': us.now(),
            'vUnionChatType': [1]}}, 'Guild chat notification')
        return response(ctx, 11003, {'iChannel': 2, 'iTime': us.now()})
    chat_type = number(fs, 7)
    rows = list(log) if chat_type in (0, 1) else []
    return response(ctx, 11009, {'iChannel': 2, 'vChatInfo': rows, 'iChatType': chat_type})


def h_manage(ctx):
    fs = fields(ctx)
    _zone, uid = core()._player(fs, 0)
    op = ctx['op']
    if op in (21413, 21417):
        target = us.find_member(uid)
        require(target is not None and uid != us.my_uid(), 3221)
        require(int(target['post']) > int(us.union()['post']), 3218)
    if op == 21413:
        require(number(fs, 1) in (cfg.POST_VICE, cfg.POST_ELITE, cfg.POST_MEMBER), 3210)
    fn = {21407: core().h_handle_join, 21413: core().h_appoint, 21417: core().h_kick}[op]
    if op == 21407:
        require(number(fs, 1) in (0, 1))
        require(number(fs, 2) or any(core()._member_uid(m) == uid for m in us.union()['applyList']), 3224)
    return fn(ctx)


PUBLIC = {11003, 11009, 21401, 21403, 21405, 21425, 21427, 21429, 21431, 21433, 21435}
MASTER = {21413, 21415, 21423}
MANAGER = {21407, 21411, 21417, 21419, 21421, 21455}


def guarded(op, fn):
    @functools.wraps(fn)
    def handle(ctx):
        with LOCK:
            ctx['op'] = op
            snapshot, context = None, copy.deepcopy(ctx)
            try:
                migrate()
                sync_period()
                snapshot = copy.deepcopy(gamedata.doc())
                require(unlocked() or op in (11003, 11009, 21401), 3249)
                if op not in PUBLIC:
                    require(member(), 3227)
                if op in MASTER:
                    require(us.union()['post'] == cfg.POST_MASTER, 3211)
                if op in MANAGER:
                    require(us.union()['post'] in (cfg.POST_MASTER, cfg.POST_VICE), 3218)
                result = fn(ctx)
                if member():
                    directory()[str(us.union()['id'])] = copy.deepcopy(us.union())
                gamedata.flush()
                return result
            except GuildError as exc:
                code = exc.code
            except Exception as exc:
                print('[union_service] op=%d failed: %r' % (op, exc))
                code = 3201
            if snapshot is not None:
                gamedata.doc().clear()
                gamedata.doc().update(snapshot)
            ctx.clear()
            ctx.update(context)
            ctx['response_code'] = code
            return proto2.enc_wrap(op + 1, {}), 'Guild_%d(rejected %d)' % (op, code)
    return handle


def install(existing):
    replacements = {
        21401: h_init, 21403: h_create, 21405: h_join, 21409: h_quit,
        21407: h_manage, 21411: h_update, 21413: h_manage, 21415: h_dissolve,
        21417: h_manage, 21419: h_invite, 21421: h_invite,
        21423: h_transfer, 21425: h_list, 21427: h_list, 21429: h_list,
        21431: h_detail, 21433: h_list, 21445: h_no_reward, 21447: h_no_reward,
        21449: h_no_reward, 21451: h_week_reward,
        21453: lambda ctx: response(ctx, 21453, {'vRecommendMember': []}),
        21455: h_mail, 21459: h_raise, 21461: h_shop_info,
        21463: h_shop_buy, 21465: h_raise_refresh,
        21477: h_active_rank, 21479: h_active_reward,
    }
    return {op: guarded(op, fn) for op, fn in {**existing, **replacements}.items()}


def pushes(op, ctx):
    import union_quests
    union_quests.publish(ctx)
    ctx.pop('union_quest_claimed', None)
    return ctx.pop('union_service_push', [])
