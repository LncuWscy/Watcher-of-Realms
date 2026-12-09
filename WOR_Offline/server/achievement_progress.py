"""Achievement conditions evaluated from owned state and verified server history."""
from collections import Counter, defaultdict
import json

import battle_attr
import gamedata
import hero_cfg
import hero_growth
import quest_progress as P


def _heroes(qualities=None, level=0, professions=None):
    return [h for h in gamedata.heroes()
            if P.matches(battle_attr.hero_quality(h['iBaseId']), qualities)
            and int(h.get('iLevel') or 1) >= level
            and P.matches(hero_cfg.hero_profession(h['iBaseId']), professions)]


def _observed(key, value):
    import questengine as Q
    evidence = Q.tick().setdefault('achievementEvidence', {})
    old = int(evidence.get(key) or 0)
    if int(value) > old:
        evidence[key] = int(value)
        import state
        state.mark_dirty()
    return max(old, int(value))


def state_value(cid, p):
    if cid == 24500:
        heroes = _heroes(p[1], p[2], p[3])
        return len({h['iBaseId'] for h in heroes}) if p[4] else len(heroes)
    if cid == 24600:
        return sum(hero_growth.awaken_count(h.get('iAwakeningFlag') or 0) >= p[1]
                   for h in _heroes(p[2], p[3], p[4]))
    if cid == 27300:
        count = 0
        for hero in _heroes(p[1]):
            slots = [s for s in hero_growth.skill_slots(hero['iBaseId']) if s['max_level'] > 1]
            if slots and all(hero_growth.skill_level(hero, s['key']) >= s['max_level'] for s in slots):
                count += 1
        return count
    if cid == 29800:
        factions = defaultdict(set)
        for hero in _heroes(p[3]):
            bid = hero['iBaseId']
            lord = hero_cfg.hero_lord_faction(bid)
            if p[4] and not lord:
                continue
            for faction in ([lord] if p[4] else hero_cfg.hero_factions(bid)):
                if P.matches(faction, p[1]):
                    factions[faction].add(bid if p[5] else hero['iHeroId'])
        return sum(len(heroes) >= p[2] for heroes in factions.values()) * p[2]
    if cid == 30100:
        import skin_cfg
        return len({int(s) for s in gamedata.doc().get('skins', {}).get('owned', [])
                    if skin_cfg.is_grantable(int(s))})
    if cid == 26100:
        import union_state
        return int(union_state.tower()['climb'].get('maxLevel') or 0)
    if cid == 24900:
        return _dragon_reward_claims(bool(p[1]))
    if cid == 40601:
        return sum(P.state_value(24300, [chapter, 0]) for chapter in set(p[0]))
    if cid == 27400:
        frames = {int(row['ID']) for row in hero_cfg._rows('RoleHeadFrame')
                  if int(row.get('m_HeadItemId') or 0) > 0
                  and gamedata.item_count(int(row['m_HeadItemId'])) > 0}
        return _observed('owned_frames', len(frames))
    if cid in (25200, 29900, 33900, 33500):
        return _lottery_history(cid, p)
    return 0


def _dragon_reward_claims(double_only):
    """Count actual chest receipts once per guild/day/difficulty, not per box."""
    import questengine as Q
    import union_state as us
    import state
    ledger = Q.tick().setdefault('dragonRewardClaims', {})
    union = us.union()
    guild_id = int(union.get('id') or 0)
    receipts = union.get('boss', {}).get('rewardReceipts', {})
    if guild_id > 0:
        for day, rows in receipts.items():
            for bid, receipt in rows.items():
                multiplier = int(receipt.get('multiplier') or 0)
                if (int(receipt.get('uid') or 0) != us.my_uid()
                        or multiplier not in (1, 2) or not receipt.get('items')
                        or int(receipt.get('version') or 0) < 1):
                    continue
                key = '%d:%s:%s' % (guild_id, day, bid)
                if key not in ledger:
                    ledger[key] = multiplier
                    state.mark_dirty()
    # This permanent ledger survives daily resets and guild changes. Reading
    # historical receipts repairs missing progress without granting rewards again.
    return sum(value == 2 if double_only else 1 for value in ledger.values())


def _lottery_history(cid, p):
    batches = gamedata.doc().get('gacha', {}).get('history', [])
    matched, run, best = 0, 0, 0
    # History is newest-first; never combine heroes from separate batches for
    # a ten-pull condition, or split an eleven-hero bonus pull into fake tens.
    for batch in reversed(batches):
        ids = batch.get('ids') or []
        qualities = [battle_attr.hero_quality(int(bid)) for bid in ids]
        if cid == 33500:
            for quality in qualities:
                run = run + 1 if quality == p[1] else 0
                best = max(best, run)
            continue
        if int(batch.get('count') or 0) != 10 or len(ids) < 10:
            continue
        if cid == 25200:
            ok = sum(P.matches(q, p[1]) for q in qualities) >= p[0]
        elif cid == 29900:
            same = Counter(bid for bid, q in zip(ids, qualities) if P.matches(q, p[1]))
            ok = max(same.values(), default=0) >= p[0]
        else:
            ok = sum(P.matches(q, p[2]) and (not p[3] or hero_cfg.hero_lord_faction(bid) > 0)
                     for bid, q in zip(ids, qualities)) >= p[1]
        matched += int(ok)
    key = json.dumps([cid, p], separators=(',', ':'))
    return _observed(key, best if cid == 33500 else matched)


def counter_value(cid, p, tag, now=None):
    import questengine as Q
    if cid in (12800, 12801, 12802, 12804, 12805):
        exclusions = p[1] if len(p) > 1 else [0]
        exclusions = exclusions if isinstance(exclusions, list) else [exclusions]
        # pool_id=0 is the existing once-per-draw aggregate. '*' is doubled
        # by legacy per-pool emission, so it must not be used as the total.
        total = Q.counter('lottery', [0], tag, now)
        excluded = 0 if not exclusions or 0 in exclusions else Q.counter('lottery', list(set(exclusions)), tag, now)
        return max(0, total - excluded)
    if cid == 24800:
        return P.counter_value(24802, p, tag, now)
    if cid == 34300:
        return Q.counter('quest_claim', [1], tag, now)
    if cid == 33600:
        return Q.counter('balance_low', [p[0]], tag, now)
    return 0
