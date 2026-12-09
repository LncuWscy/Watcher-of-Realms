"""Atomic equipment material enhancement, batch enhancement and protected sale."""
import copy

import equip_proto as P
import equip_store as S
import equip_sys as E
import equip_workshop as W
import gamedata as G


def material_exp(item_id):
    row = W._table('Item', 'm_ItemId').get(int(item_id)) or {}
    if int(row.get('m_ItemType') or 0) != 8:
        return 0
    return max(0, int(row.get('m_ItemParam1') or 0))


def fodder_exp(equip):
    base = E.base(equip['iItemId'])
    suit = E._cfg().suit(base['m_EquipSuitid']) or {}
    common = W._table('CommonConfig', 'm_Config')
    coefs = [int(v) for v in common['EquipViceAttrExp']['m_Paramter'].split(';')]
    count = min(len(coefs) - 1, len(equip.get('vViceAttrList') or []))
    coefficient = (int(suit.get('m_SuitExpRatio') or 0) / 100.0
                   + E.star_ratio(equip['iStarLvl'])[1] / 100.0 + coefs[count] / 100.0)
    discount = int(common['EquipExpDiscount']['m_Paramter']) / 100.0
    return int(base['m_BaseExp'] * coefficient + int(equip.get('iIntensifyExp') or 0) * discount)


def _attempt(equip, gems_left):
    setting = W.settings()
    guarantee = E.intensify_guarantee(equip['iLevel'], equip['iStarLvl'])
    failures = (int(equip.get('_intensify_failures') or 0)
                if equip.get('_intensify_fail_level') == equip['iLevel'] else 0)
    already_guaranteed = guarantee > 0 and failures + 1 >= guarantee
    use_gem = (setting['bWork'] and equip['iLevel'] >= setting['iBeginLv']
               and gems_left > 0 and not already_guaranteed
               and E.intensify_rate(equip['iLevel'], equip['iStarLvl']) < 10000)
    if use_gem:
        # A success crystal replaces the random check, not the gold fee.
        class Guaranteed:
            @staticmethod
            def randrange(_total):
                return 0
        return E.attempt_intensify(equip, rng=Guaranteed()), 1
    return E.attempt_intensify(equip, rng=W._handlers()._rng), 0


def h_gold_intensify(ctx, data):
    """The success-crystal path uses the same gold and level rules as normal play."""
    def action():
        equip = W._equip(data['uid'])
        candidate = copy.deepcopy(equip)
        before, star = equip['iLevel'], equip['iStarLvl']
        stop = min(E.max_level_of(star), max(before + 1, data.get('target_level') or 0))
        budget = int(G.currency().get('coin') or 0)
        available = G.item_count(10015)
        attempts, failures, gold, gems = 0, 0, 0, 0
        for _guard in range(512):
            if candidate['iLevel'] >= stop:
                break
            fee = max(0, E.intensify_exp_need(candidate['iLevel'], star)
                      - int(candidate.get('iIntensifyExp') or 0))
            if fee > budget - gold:
                break
            result, used = _attempt(candidate, available - gems)
            gems += used
            gold += fee
            attempts += 1
            failures += int(not result['success'])
            if not data.get('target_level'):
                break
        if not attempts:
            raise ValueError('no affordable enhancement attempt')
        body = P.sc_intensify(attempts, failures, gold, candidate['iLevel'], must_gem=gems)
        W._pay(ctx, ([(1, gold)] if gold else []) + ([(10015, gems)] if gems else []))
        S.refresh(candidate)
        equip.update(candidate)
        W._handlers()._push(ctx, update=[equip])
        W._handlers()._hero_push_for_equips(ctx, [equip])
        W._handlers()._tap_intensify(equip, before)
        return body
    return W._run(ctx, 21324, action)


def material_intensify(ctx, data):
    def action():
        equip = W._equip(data['uid'])
        uids = list(data['equip_material'])
        if len(uids) != len(set(uids)) or equip['iItemUid'] in uids:
            raise ValueError('duplicate or self equipment fodder')
        fodder = []
        for uid in uids:
            e = S.by_uid(uid)
            if not e or e.get('bLocked') or e.get('iHeroId') or W.pending_uid() == uid:
                raise ValueError('missing, protected or equipped fodder')
            fodder.append(e)
        costs = {}
        experience = sum(fodder_exp(e) for e in fodder)
        for iid, count in data['item_material']:
            per = material_exp(iid)
            if count <= 0 or per <= 0:
                raise ValueError('not an equipment enhancement material')
            costs[iid] = costs.get(iid, 0) + count
            experience += per * count
        before = int(equip.get('iLevel') or 0)
        star = equip['iStarLvl']
        stop = min(E.max_level_of(star), max(before + 1, data.get('target_level') or before + 1))
        if stop <= before or experience <= 0:
            raise ValueError('no usable enhancement experience')
        needed = sum(max(1, E.intensify_exp_need(lv, star)) for lv in range(before, stop))
        needed -= int(equip.get('iIntensifyExp') or 0)
        used = min(experience, max(0, needed))
        candidate = copy.deepcopy(equip)
        E.intensify(candidate, used, star=star)
        S.refresh(candidate)
        costs[1] = costs.get(1, 0) + used
        body = P.sc_intensify(candidate['iLevel'] - before, 0, used, candidate['iLevel'])
        W._pay(ctx, [(iid, n) for iid, n in costs.items() if n > 0])
        if fodder:
            gone = set(uids)
            G.doc()['equips'] = [e for e in G.equips() if e['iItemUid'] not in gone]
            W._handlers()._push(ctx, dele=uids)
        W._commit(ctx, equip, candidate)
        W._handlers()._tap_intensify(equip, before)
        return body
    return W._run(ctx, 21324, action)


def h_batch_intensify(ctx):
    data = P.cs_batch_intensify(ctx.get('cs') or b'')
    def action():
        uids = list(dict.fromkeys(data['uids']))
        if not uids or len(uids) > 2100 or not 1 <= data['target_level'] <= E.LEVEL_MAX:
            raise ValueError('invalid batch enhancement selection or level')
        budget = int(G.currency().get('coin') or 0)
        plans, total_gold, attempts, failures, gems = [], 0, 0, 0, 0
        available = G.item_count(10015)
        for uid in uids:
            equip = W._equip(uid)
            if W.pending_uid() == uid:
                raise ValueError('equipment has an unresolved workshop result')
            candidate = copy.deepcopy(equip)
            before = int(equip.get('iLevel') or 0)
            stop = min(data['target_level'], E.max_level_of(equip['iStarLvl']))
            touched = False
            for _guard in range(512):
                if candidate['iLevel'] >= stop:
                    break
                gold = max(0, E.intensify_exp_need(candidate['iLevel'], equip['iStarLvl'])
                           - int(candidate.get('iIntensifyExp') or 0))
                if gold > budget - total_gold:
                    break
                result, used = _attempt(candidate, available - gems)
                gems += used
                total_gold += gold
                attempts += 1
                failures += int(not result['success'])
                touched = True
            if touched:
                S.refresh(candidate)
                plans.append((equip, candidate, before))
        if not attempts:
            raise ValueError('no affordable enhancement attempt or all equipment at target')
        W._pay(ctx, ([(1, total_gold)] if total_gold else []) + ([(10015, gems)] if gems else []))
        for equip, candidate, before in plans:
            equip.update(candidate)
            W._handlers()._push(ctx, update=[equip])
            W._handlers()._hero_push_for_equips(ctx, [equip])
            W._handlers()._tap_intensify(equip, before)
        return P.sc_batch_intensify(failures, len(plans), total_gold, must_gem=gems)
    return W._run(ctx, 21398, action)


def h_decompose(ctx):
    data = P.cs_decompose(ctx.get('cs') or b'')
    def action():
        totals, gone = {}, []
        for uid in dict.fromkeys(data['uids']):
            equip = S.by_uid(uid)
            if (not equip or equip.get('bLocked') or equip.get('iHeroId')
                    or W.pending_uid() == uid):
                continue
            for iid, count in E.decompose_reward(equip):
                totals[iid] = totals.get(iid, 0) + count
            gone.append(uid)
        if not gone:
            raise ValueError('no equipment eligible for sale')
        body = P.sc_reward(21332, sorted(totals.items()))
        removed = set(gone)
        G.doc()['equips'] = [e for e in G.equips() if e['iItemUid'] not in removed]
        for iid, count in totals.items():
            G.add_item(iid, count)
        W._handlers()._note_cost(ctx, sorted(totals.items()))
        W._handlers()._push(ctx, dele=gone)
        import questengine
        questengine.track('equip_sell', len(gone))
        return body
    return W._run(ctx, 21332, action)
