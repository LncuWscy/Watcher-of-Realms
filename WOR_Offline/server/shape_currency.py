"""Summon tokens: verified ActivityType 54 huiguang acquisition rules.

Regular 100 -> 251x1; sacred 10 -> 251x1; ancient 100 -> 252x1.
Each summon family has an independent shared, lifetime counter.
"""
import copy

RULES = {13: (251, 100), 101: (251, 10), 201: (252, 100)}
CRYSTALS = {8: 13, 29: 13, 22: 101, 31: 101, 37: 201}


def family(pool):
    # Use the real pool cost, never the client-supplied payment or ID fallback.
    cost = (pool or {}).get('cost') or []
    return CRYSTALS.get(int(cost[0])) if cost else None


def prepare(gacha_state, pools):
    current = gacha_state.get('shapeCurrency')
    if current is not None:
        if current.get('version') != 1:
            raise ValueError('Unknown shape currency ledger version')
        return current
    counts = {str(key): 0 for key in RULES}
    for pid, row in gacha_state.get('pools', {}).items():
        key = family(pools.get(int(pid)))
        if key is not None:
            counts[str(key)] += max(0, int(row.get('num') or 0))
    current = {'version': 1, 'counts': counts,
               'awarded': {str(key): 0 for key in RULES}}
    gacha_state['shapeCurrency'] = current
    return current


def settle(ledger, pool, count, add_item):
    key = family(pool)
    if key is None or int(count) <= 0:
        return []
    updated = copy.deepcopy(ledger)
    updated['counts'][str(key)] += int(count)
    rewards = {}
    # A first successful summon also compensates verifiable legacy counts.
    for group, (item_id, threshold) in RULES.items():
        total = int(updated['counts'].get(str(group), 0))
        awarded = int(updated['awarded'].get(str(group), 0))
        earned = total // threshold
        if earned > awarded:
            rewards[item_id] = rewards.get(item_id, 0) + earned - awarded
            updated['awarded'][str(group)] = earned
    for item_id, quantity in sorted(rewards.items()):
        add_item(item_id, quantity)
    ledger.clear()
    ledger.update(updated)
    return sorted(rewards.items())
