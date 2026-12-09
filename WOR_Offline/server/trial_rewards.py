"""Trial rune rewards: configured ranges, actual rune IDs and narrow repairs."""
import copy
import random

import builders
import cfg469
import gamedata
import trial_conditions
import union_cfg as cfg


def groups(sid):
    import equip_drop
    raw = (cfg469.stage(sid) or {}).get('m_DropGroupId')
    for gid, weight in equip_drop._number_rows(raw, 2):
        if weight > 0:
            group = cfg.by_key('DropGroup', 'm_DropGroupId').get(gid, {})
            ranges = {iid: (lo, hi) for iid, lo, hi in equip_drop._number_rows(
                group.get('m_ItemIconNum'), 3) if 0 < lo <= hi}
            icons = equip_drop._number_rows(group.get('m_DropGroupItemIcon'), 2)
            yield icons, ranges


def resolve(pairs):
    """Native descriptions: random runes give one type; all-runes give all four."""
    result = {}
    for iid, count in pairs:
        if 11041 <= iid <= 11046:
            grade = (iid-11041) % 3 + 1
            candidates = [base+grade for base in (11000, 11010, 11020, 11030)]
            if iid >= 11044:
                for item in candidates:
                    result[item] = result.get(item, 0) + count
            else:
                for _ in range(count):
                    item = random.choice(candidates)
                    result[item] = result.get(item, 0) + 1
        else:
            result[iid] = result.get(iid, 0) + count
    return sorted(result.items())


def roll(sid):
    if not trial_conditions.is_trial(sid):
        return None
    common = {iid for iid, _ in cfg469.stage_rewards(sid).get('common_drop', [])}
    result = []
    for icons, ranges in groups(sid):
        for iid, count in icons:
            if iid in ranges:
                # Only min/max are exported; uniform within that range is the
                # explicit offline policy, not a claimed official distribution.
                count = random.randint(*ranges[iid])
            elif iid in common:
                continue
            if iid > 0 and count > 0:
                result.append((iid, count))
    return resolve(result)


def repair(ctx):
    previous = gamedata.doc().get('trial_material_repair_v1') or {}
    if previous.get('version', 0) >= 2:
        return
    with gamedata._lock:
        snapshot, context = copy.deepcopy(gamedata.doc()), copy.deepcopy(ctx)
        try:
            topups, converted, pending = [], [], []
            prior = {(r['stage'], r['item']): r['num']
                     for r in previous.get('stageMinimumTopUps', [])}
            for key, score in list(gamedata.stage_scores().items()):
                sid = int(key)
                if int(score) <= 0 or not trial_conditions.is_trial(sid):
                    continue
                for icons, ranges in groups(sid):
                    for iid, old_amount in icons:
                        if iid in ranges and 11001 <= iid <= 11046:
                            missing = max(0, ranges[iid][0] - old_amount - prior.get((sid, iid), 0))
                            if missing:
                                topups.append({'stage': sid, 'item': iid, 'num': missing})
                                pending.append((iid, missing))
            for iid in range(11041, 11047):
                count = gamedata.item_count(iid)
                if count > 0:
                    if not gamedata.spend_item(iid, count):
                        raise ValueError('Rune conversion source changed')
                    converted.append((iid, count))
                    pending.append((iid, count))
            credited = resolve(pending)
            for iid, count in credited:
                gamedata.add_item(iid, count)
            gamedata.doc()['trial_material_repair_v1'] = {
                'version': 2,
                'stageMinimumTopUps': previous.get('stageMinimumTopUps', []) + topups,
                'convertedItems': previous.get('convertedItems', []) + converted,
                'credited': previous.get('credited', []) + credited,
                'policy': 'one-proven-clear-minimum-only'}
            ctx.setdefault('trial_reward_pushes', []).extend(builders.reward_pushes(
                [(iid, -n) for iid, n in converted] + credited))
            gamedata.flush()
        except Exception:
            gamedata.doc().clear()
            gamedata.doc().update(snapshot)
            ctx.clear()
            ctx.update(context)
            raise


def pushes(op, ctx):
    if int(op) == 10101:
        repair(ctx)
    return ctx.pop('trial_reward_pushes', [])
