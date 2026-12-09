"""Local barracks, soldier progression and summon transactions.

Native tables define costs and stats, but do not export backend summon odds.
The explicit offline draw policy is documented in the repair report.
"""
import copy
from functools import lru_cache
import random
import time

import gamedata as G
import proto2 as P
import union_cfg as C
from sdp import parse_struct, T_SBEG

KEY = 'soldier_system'
_rng = random.Random()


@lru_cache(None)
def rows(name):
    return C.dicts(name)


@lru_cache(None)
def army():
    return {int(r['m_UnitID']): r for r in rows('GVGArmyItem')}


@lru_cache(None)
def units():
    return {int(r['m_ID']): r for r in rows('Unit')}


@lru_cache(None)
def levels():
    return {(int(r['m_UnitID']), int(r['m_ArmyLevel'])): r
            for r in rows('GVGArmyLevelUp')}


def config(name, table='CommonConfig', default=''):
    return next((str(r.get('m_Paramter') or '') for r in rows(table)
                 if r.get('m_Config') == name), default)


def pairs(value, separator=','):
    result = []
    for part in str(value or '').split(';'):
        if part.strip():
            a, b = part.strip().split(separator)
            result.append((int(a), int(b)))
    return result


def state():
    s = G.doc().setdefault(KEY, {})
    for name, default in (('owned', {}), ('teams', {}), ('heroTeams', {}),
                          ('recordHeroes', []), ('firstReward', False)):
        if name not in s:
            s[name] = copy.deepcopy(default)
    return s


def lottery():
    # Preserve the old counter and claims. Old versions already paid claims
    # marked by lastCumId; resetting it would award them a second time.
    root = G.doc().get('gacha')
    if not isinstance(root, dict):
        root = G.doc()['gacha'] = {}
    s = root.get('soldier')
    if not isinstance(s, dict):
        s = root['soldier'] = {}
    return s


def main_id(sid):
    sid = int(sid)
    return next((i for i in army() if int(units()[i].get('m_AssociatedArmyUnitID') or 0) == sid), sid)


def own(sid):
    return (G.doc().get(KEY) or {}).get('owned', {}).get(str(main_id(sid)))


def _new(sid):
    sid = main_id(sid)
    if sid not in army():
        raise ValueError('unknown soldier')
    return state()['owned'].setdefault(str(sid), {'iId': sid, 'iLevel': 1,
                                                'iHeroSlot': 0, 'bUsedRecordHero': False})


def _changed(ctx, *ids):
    ctx.setdefault('soldier_changed', []).extend(int(i) for i in ids)


def _pay(ctx, costs):
    total = {}
    for iid, n in costs:
        if iid <= 0 or n <= 0:
            raise ValueError('invalid cost configuration')
        total[iid] = total.get(iid, 0) + n
    if any(G.item_count(i) < n for i, n in total.items()):
        raise ValueError('insufficient soldier materials')
    for iid, n in total.items():
        if not G.spend_item(iid, n):
            raise ValueError('soldier payment failed')
        ctx.setdefault('soldier_items', []).append((iid, -n))


def reconcile(ctx):
    """Convert legacy or newly awarded whole cards, never fragments, exactly once."""
    for sid, cfg in army().items():
        iid = int(cfg['m_ArmyItemID'])
        n = int(G.doc().get('items', {}).get(str(iid), 0))
        if n <= 0:
            continue
        _pay(ctx, [(iid, n)])
        duplicate = n
        if not own(sid):
            _new(sid)
            duplicate -= 1
        if duplicate:
            for fragment, count in pairs(army()[main_id(sid)]['m_ArmywholeCard']):
                G.add_item(fragment, count * duplicate)
                ctx.setdefault('soldier_items', []).append((fragment, count * duplicate))
        _changed(ctx, main_id(sid))


def _grant(ctx, rewards):
    for iid, n in rewards:
        G.add_item(iid, n)
        ctx.setdefault('soldier_items', []).append((iid, n))
    reconcile(ctx)


def _run(ctx, op, action):
    with G._lock:
        doc = G.doc()
        before, context = copy.deepcopy(doc), copy.deepcopy(ctx)
        rng_state = _rng.getstate()
        try:
            result = action()
            body = result if isinstance(result, bytes) else P.enc_wrap(op, result or {})
            if doc != before:
                G.flush()
            return body, 'Soldier_SC(%d)' % op
        except Exception as exc:
            doc.clear()
            doc.update(before)
            ctx.clear()
            ctx.update(context)
            _rng.setstate(rng_state)
            ctx['response_code'] = 1
            return P.enc_wrap(op, {}), 'Soldier denied(%d): %s' % (op, exc)


def top(ctx):
    fs, _ = parse_struct(ctx.get('cs') or b'\x70\x80')
    return fs[0].value if len(fs) == 1 and fs[0].typ == T_SBEG else fs


def arg(fs, tag, default=0):
    return next((int(f.value) for f in fs if f.tag == tag), default)


def vector(fs, tag):
    return next((f.value[1] for f in fs if f.tag == tag), [])


def force(values):
    return {k: P.force0(v) if isinstance(v, (int, bool)) and not v else v
            for k, v in values.items()}


def attributes(sid, soldier=None):
    soldier = soldier or own(sid)
    if not soldier:
        raise ValueError('soldier is not owned')
    level = int(soldier['iLevel'])
    row = levels()[(sid, level)]
    attrs = dict(pairs(row['m_ArmyAttr'], '/'))
    hid = int(soldier.get('iHeroSlot') or 0)
    hero = G.hero(hid) if hid else None
    record = next((r for r in state()['recordHeroes'] if r['uiHeroUId'] == hid), None)
    if soldier.get('bUsedRecordHero') and record:
        hero_power = int(record['uiPower'])
    else:
        hero_power = int((hero or {}).get('iPower') or 0)
    if hid and (hero or record):
        # SoldierData.GetBindAttribute: interpolate EnemyGrowing by the
        # stationed hero's power threshold, independently of permanent level.
        effect = max((r for r in rows('GVGArmyLv')
                      if int(r['m_HeroCombatValue']) <= hero_power),
                     key=lambda r: int(r['m_HeroCombatValue']))
        bind_level = int(effect['m_ArmyLv'])
        growth = sorted((r for r in rows('EnemyGrowing') if int(r['m_ID']) == sid),
                        key=lambda r: int(r['m_Level']))
        if growth:
            lo = max((r for r in growth if int(r['m_Level']) <= bind_level),
                     key=lambda r: int(r['m_Level']), default=growth[0])
            hi = min((r for r in growth if int(r['m_Level']) >= bind_level),
                     key=lambda r: int(r['m_Level']), default=growth[-1])
            a, b = dict(lo['m_Attributes']), dict(hi['m_Attributes'])
            span = int(hi['m_Level']) - int(lo['m_Level'])
            ratio = (bind_level - int(lo['m_Level'])) / span if span else 0
            multiplier = _lord_multiplier(hero, record if soldier.get('bUsedRecordHero') else None)
            related = {int(r['m_Related']): attrs.get(int(r['m_ID']), 0) / 10000
                       for r in rows('Attribute') if int(r.get('m_Related') or 0) > 0
                       and int(r.get('m_Display') or 0) == 1}
            for aid, value in a.items():
                attrs[int(aid)] = attrs.get(int(aid), 0) + int((value +
                    (b.get(aid, value) - value) * ratio) * multiplier * (1 + related.get(int(aid), 0)))
    unit = units()[sid]
    attrs.setdefault(8, int(unit.get('m_BaseSpeed') or 1000))
    attrs.setdefault(47, int(unit.get('m_Speed') or 0))
    return {int(k): max(0, int(v)) for k, v in attrs.items()}


def _lord_multiplier(hero, record=None):
    if not hero:
        return 1
    cfg = units().get(int(hero.get('iBaseId') or 0), {})
    if not cfg.get('m_FactionKing'):
        return 1
    quality = int(cfg.get('m_Quality') or 0)
    awake = int(record['uiAwakenLevel']) if record else int(hero.get('iAwakeningFlag') or 0).bit_count()
    for segment in config('vUnionBattleBindHeroLordToAttribute', 'UnionConfig').split(';'):
        values = [int(x) for x in segment.split(',') if x]
        if values and values[0] == quality:
            return 1 + values[min(awake + 1, len(values) - 1)] / 100
    return 1


def skills(sid, level):
    result = {int(i): 1 for i in units()[sid].get('m_HeroSkillNotLevelupList', [])}
    for lv in range(1, level + 1):
        for skill, rank in pairs(levels()[(sid, lv)].get('m_UnlockSkill')):
            result[skill] = max(1, rank)
    return [{'iID': i, 'iNum': n} for i, n in result.items()]


@lru_cache(None)
def skill_coefficients():
    return {int(r['m_ID']): float(r.get('m_PowerCoefficient') or 0)
            for r in rows('Skill') if int(r['m_SkillLevel']) == 1}


def power(attrs, sid, level=1):
    weights = rows('EquipCombat')
    coefficients = next((r.get('m_AttributeCombat') for r in weights if r.get('m_ID') == sid), [])
    if isinstance(coefficients, list) and coefficients and isinstance(coefficients[0], list):
        value = sum(attrs.get(int(a), 0) * float(w) / 10000 for a, w in coefficients)
        unlocked = {skill for lv in range(1, level + 1)
                    for skill, _ in pairs(levels()[(sid, lv)].get('m_UnlockSkill'))}
        if unlocked:
            value *= 1 + sum(skill_coefficients().get(i, 0) for i in unlocked) / 10000
        return max(1, int(value))
    return max(1, attrs.get(7, 0) // 10 + attrs.get(1, 0) * 3 + attrs.get(2, 0))


def soldier_fields(sid):
    s = dict(own(sid), iId=sid)
    s['iPower'] = power(attributes(sid, s), sid, int(s['iLevel']))
    return force(s)


def barracks(ctx):
    reconcile(ctx)
    s = state()
    owned = {int(i): soldier_fields(int(i)) for i in s['owned']}
    # Twin soldiers share ownership/progression, but each has its own combat ID.
    for sid in list(owned):
        twin = int(units()[sid].get('m_AssociatedArmyUnitID') or 0)
        if twin in army():
            owned[twin] = soldier_fields(twin)
    return {'mSoldiers': owned,
            # Native GVGData.HandlerMessage_GVG_GetBarracksInfo iterates this
            # vector without a nil guard. proto2 normally omits empty vectors,
            # so an empty barracks response used to leave m_HasReceiveBarracksInfo
            # unset and the barracks UI kept waiting/retrying indefinitely.
            'vNewSoldierTeams': P.force0([
                {'iTeamId': int(i), 'vSoldiers': v}
                for i, v in s['teams'].items()]),
            'mHeroTeams': {int(stage): {int(i): {'vHeros': v} for i, v in teams.items()}
                           for stage, teams in s['heroTeams'].items()},
            'stSoldierLottery': force({'uiCumulativeLotteryNum': int(lottery().get('num', 0)),
                                      'uiLastCumulativeRewardId': int(lottery().get('lastCumId', 0))}),
            'vRecordHeroData': s['recordHeroes']}


def h_barracks(ctx):
    return _run(ctx, 22502, lambda: barracks(ctx))


def h_upgrade(ctx):
    def action():
        sid = main_id(arg(top(ctx), 0))
        if sid not in army():
            raise ValueError('unknown soldier')
        reconcile(ctx)
        old = own(sid)
        level = int(old['iLevel']) if old else 0
        row = levels().get((sid, level + 1))
        if not row or level >= int(config('iGVGArmyLvLimit', default='20')):
            raise ValueError('maximum soldier level')
        costs = pairs(row['m_ArmyUpgradeNeed'])
        if not costs:
            raise ValueError('missing soldier upgrade cost')
        # Native UI allows an owned soldier to substitute the configured
        # general upgrade stone for missing fragments, one stone per fragment.
        stone = int(army()[sid].get('m_ArmyUpgradeItem') or 0)
        if old and stone and len(costs) == 1:
            iid, n = costs[0]
            available = min(n, G.item_count(iid))
            costs = ([(iid, available)] if available else []) + ([(stone, n - available)] if available < n else [])
        _pay(ctx, costs)
        _new(sid)['iLevel'] = level + 1
        _changed(ctx, sid)
        return {'iId': sid, 'iLevel': level + 1}
    return _run(ctx, 22504, action)


def _bind(ctx, infos, record=False):
    s = state()
    ids, heroes = set(), set()
    for sid, hid in infos:
        if sid in ids or (hid and hid in heroes) or not own(sid):
            raise ValueError('duplicate or unowned soldier/hero')
        ids.add(sid)
        if hid:
            heroes.add(hid)
            exists = any(r['uiHeroUId'] == hid for r in s['recordHeroes']) if record else bool(G.hero(hid))
            if not exists:
                raise ValueError('unknown stationed hero')
            faction = int(units()[sid].get('m_FactionKing') or 0)
            hero = G.hero(hid)
            if faction and (not hero or int(units()[int(hero['iBaseId'])].get('m_FactionKing') or 0) != faction):
                raise ValueError('soldier requires a matching lord')
    for sid, row in s['owned'].items():
        if int(sid) not in ids and int(row.get('iHeroSlot') or 0) in heroes:
            row['iHeroSlot'] = 0
            row['bUsedRecordHero'] = False
            _changed(ctx, int(sid))
    for sid, hid in infos:
        row = own(sid)
        row['iHeroSlot'], row['bUsedRecordHero'] = hid, bool(record and hid)
        _changed(ctx, sid)
    if not record:
        for _, hid in infos:
            hero = G.hero(hid) if hid else None
            if hero:
                s['recordHeroes'] = [r for r in s['recordHeroes'] if r['uiHeroUId'] != hid]
                s['recordHeroes'].append({'uiHeroUId': hid,
                    'uiAwakenLevel': int(hero.get('iAwakeningFlag') or 0).bit_count(),
                    'uiPower': int(hero.get('iPower') or 0),
                    'uiSublimLevel': int(hero.get('iSublimLevel') or 0)})


def h_bind(ctx):
    def action():
        fs = top(ctx)
        sid, hid = main_id(arg(fs, 0)), arg(fs, 1)
        _bind(ctx, [(sid, hid)])
        return force({'iSoldierId': sid, 'iHeroId': hid})
    return _run(ctx, 22506, action)


def h_batch(ctx):
    def action():
        fs = top(ctx)
        infos = [(main_id(arg(f.value, 0)), arg(f.value, 1)) for f in vector(fs, 0)]
        if not infos or len(infos) > len(army()):
            raise ValueError('invalid soldier bind batch')
        record = bool(arg(fs, 1))
        _bind(ctx, infos, record)
        return {'vInfos': [force({'uiSoldierId': i, 'uiHeroUId': h}) for i, h in infos],
                'bUsedRecordHero': P.force0(record)}
    return _run(ctx, 22592, action)


def h_team(ctx):
    def action():
        fs = top(ctx)
        tid, ids = arg(fs, 0), [int(i.value) if hasattr(i, 'value') else int(i) for i in vector(fs, 1)]
        if tid <= 0 or tid > 100000 or len(ids) > int(config('iUnionBattleArmyTeamMaxMember', 'UnionConfig', '8')):
            raise ValueError('invalid soldier team')
        if len({main_id(i) for i in ids}) != len(ids) or any(not own(i) for i in ids):
            raise ValueError('duplicate or unowned soldier')
        state()['teams'][str(tid)] = ids
        return {'iTeamIdx': tid, 'vSoldierTeam': ids}
    return _run(ctx, 22510, action)


def h_hero_team(ctx):
    def action():
        fs = top(ctx)
        tid, stage = arg(fs, 0), arg(fs, 2)
        team = [{f['name']: arg(x.value, f['tag']) for f in P.struct_fields('CmdHeroEmbattleData')}
                for x in vector(fs, 1)]
        ids = [h['iHeroId'] for h in team]
        if not 1 <= tid <= 100000 or len(ids) > 10 or len(set(ids)) != len(ids) or any(not G.hero(i) for i in ids):
            raise ValueError('invalid hero defense team')
        state()['heroTeams'].setdefault(str(stage), {})[str(tid)] = team
        return force({'iTeamIdx': tid, 'vHeroTeam': team, 'iStageId': stage})
    return _run(ctx, 22508, action)


def h_first(ctx):
    def action():
        if state()['firstReward']:
            return {}
        rewards = pairs(config('vUnionBattleFirstGetArmy', 'UnionConfig'))
        if not rewards:
            raise ValueError('missing initial soldier reward')
        _grant(ctx, rewards)
        state()['firstReward'] = True
        return {}
    return _run(ctx, 22530, action)


def _pool(pid):
    return next((r for r in rows('SoldierLottery') if int(r['m_Describe']) == pid), None)


def draw(ctx, pid, count):
    cfg = _pool(pid)
    if not cfg or count not in (1, 10):
        raise ValueError('invalid soldier summon pool/count')
    entries = [r for r in rows('SoldierProbabilityShow') if int(r['m_LotteryID']) == pid]
    weights = {int(r['m_QualityID']): int(r['m_ColumnProbability']) for r in rows('SoldierProbabilityDetail')}
    if not entries:
        raise ValueError('missing soldier summon configuration')
    _pay(ctx, [(int(cfg['m_ItemExpend']), count)])
    st = lottery()
    got = []
    for _ in range(count):
        entry = _rng.choices(entries, [weights[int(r['m_DetailID'])] for r in entries])[0]
        item = _rng.choice(pairs(entry['m_Content']))
        guarantee = []
        for quality, threshold in pairs(config('vSoldierDrawGuaranteeNum')):
            if int(st.get('pity', {}).get(str(quality), 0)) + 1 >= threshold:
                guarantee.append(quality)
        if guarantee:
            quality = max(guarantee)
            candidates = sorted({p for r in entries for p in pairs(r['m_Content'])
                if any(int(a['m_ArmyItemID']) == p[0] and int(units()[sid].get('m_Quality') or 0) >= quality
                       for sid, a in army().items())})
            if not candidates:
                raise ValueError('configured soldier guarantee has no candidates')
            item = _rng.choice(candidates)
        quality = next((int(units()[sid].get('m_Quality') or 0) for sid, a in army().items()
                        if int(a['m_ArmyItemID']) == item[0]), 0)
        for q, _threshold in pairs(config('vSoldierDrawGuaranteeNum')):
            pity = st.setdefault('pity', {})
            pity[str(q)] = 0 if quality >= q else int(pity.get(str(q), 0)) + 1
        _grant(ctx, [item])
        got.append(item)
        st['num'] = int(st.get('num', 0)) + 1
    history = st.setdefault('records', [])
    history.insert(0, {'uiTime': int(time.time()),
                       'vItems': [{'iID': i, 'iNum': n} for i, n in got]})
    del history[int(config('uiSoldierLotteryHistoryNum', default='200')):]
    return {'vReward': [{'iID': i, 'iNum': n} for i, n in got],
            'uiCumulativeLotteryNum': st['num']}


def h_draw(ctx):
    return _run(ctx, 30402, lambda: draw(ctx, arg(top(ctx), 0), arg(top(ctx), 1)))


def h_cumulative(ctx):
    def action():
        st = lottery()
        eligible = sorted((r for r in rows('SoldierComulativeSummon')
             if int(r['m_Summon']) <= int(st.get('num', 0)) and
             int(r['m_Num']) > int(st.get('lastCumId', 0))), key=lambda r: int(r['m_Num']))
        if not eligible:
            raise ValueError('no unclaimed soldier summon milestone')
        for row in eligible:
            _grant(ctx, pairs(row['m_Reward']))
            st['lastCumId'] = int(row['m_Num'])
        return {'uiLastCumulativeRewardId': st['lastCumId']}
    return _run(ctx, 30404, action)


def h_record(ctx):
    cutoff = int(time.time()) - int(config('uiSoldierLotteryHistoryExpirationTime', default='100')) * 86400
    records = [r for r in lottery().get('records', []) if int(r.get('uiTime', 0)) >= cutoff]
    return P.enc_wrap(30406, {'stRecord': {'vRecord': records}}), 'Soldier summon history'


def pushes(op, ctx):
    # Covers cards awarded by quests, mail, boxes and legacy saves, not only
    # summons. Conversion is one transaction and no genuine fragments vanish.
    has_cards = any(int(G.doc().get('items', {}).get(str(r['m_ArmyItemID']), 0)) > 0
                    for r in army().values())
    if not ctx.get('response_code') and has_cards:
        with G._lock:
            doc = G.doc()
            before, context = copy.deepcopy(doc), copy.deepcopy(ctx)
            try:
                reconcile(ctx)
                if doc != before:
                    G.flush()
            except Exception:
                doc.clear()
                doc.update(before)
                ctx.clear()
                ctx.update(context)
                raise
    import builders
    items = ctx.pop('soldier_items', [])
    changed = set(ctx.pop('soldier_changed', []))
    out = builders.reward_pushes(items) if items else []
    if changed:
        payload = []
        for sid in sorted(changed):
            payload.append(soldier_fields(sid))
            twin = int(units()[sid].get('m_AssociatedArmyUnitID') or 0)
            if twin in army():
                payload.append(soldier_fields(twin))
        out.append((20208, P.enc_wrap(20208, {'vSoldiers': payload}), 'Push_SoldierChange'))
    return out


HANDLERS = {22501: h_barracks, 22503: h_upgrade, 22505: h_bind,
            22507: h_hero_team, 22509: h_team, 22529: h_first,
            22591: h_batch, 30401: h_draw, 30403: h_cumulative, 30405: h_record}
