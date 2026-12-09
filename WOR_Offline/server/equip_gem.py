"""Native darknight gem costs and weighted master-attribute enhancement."""
import equip_rank
import equip_sys
import hero_cfg


def gem_quality(equip, func):
    value = equip_rank.quality_of_star(equip['iStarLvl'])
    # Exclusive gear retains its star, effect and rolls; only gem pricing/growth
    # uses the existing ancient-mythic tier. Transforming its identity is excluded.
    if value == 9 and func in (1, 4, 6, 8, 10, 11):
        return 8
    return value


def _segments(value):
    return [[int(x) for x in segment.split(',')]
            for segment in str(value or '').split(';') if segment.strip()]


def plan(equip, kind):
    if kind not in (0, 1):
        raise ValueError('invalid master enhancement type')
    star = int(equip.get('iStarLvl') or 1)
    quality = gem_quality(equip, 11 if kind else 1)
    cap = equip_sys.max_level_of(star)
    if cap <= 0 or int(equip.get('iLevel') or 0) < cap:
        raise ValueError('equipment must be fully enhanced')
    if equip.get('_frozen'):
        raise ValueError('GM-frozen equipment cannot be rerolled')
    func_id = 11 if kind else 1
    base = next((r for r in hero_cfg._rows('GemBlessBase')
                 if int(r['FuncID']) == func_id), None)
    if not base or not int(base.get('m_IsOpen') or 0):
        raise ValueError('gem enhancement is unavailable')
    qualities = [int(x) for x in base['m_EquipQuality'].split(',') if x]
    if quality not in qualities:
        raise ValueError('unsupported equipment quality')
    item_id = int(equip.get('iItemId') or 0)
    equip_base = equip_sys.base(item_id)
    if not equip_base:
        raise ValueError('unknown equipment')
    positions = [int(x) for x in base['m_EquipPosition'].split(',') if x]
    if positions and int(equip_base['m_EquipType']) not in positions:
        raise ValueError('unsupported equipment position')
    aid, _pool, _value = equip_sys.master_attr(
        item_id, star, int(equip['iLevel']), equip.get('iMasterPoolId'))
    config = next((r for r in hero_cfg._rows('GemBlessMasterAttrGrow')
                   if int(r['Quality']) == quality and int(r['AdvanceID']) == aid), None)
    if not config:
        raise ValueError('missing gem growth configuration')
    cost = next((row for row in _segments(base['m_Cost']) if row[0] == quality), None)
    if not cost or len(cost) != 5 or min(cost[1:]) <= 0:
        raise ValueError('invalid gem cost configuration')
    if kind:
        ranges = _segments(config['m_PerfectRange'])
        if len(ranges) != 1 or len(ranges[0]) != 2:
            raise ValueError('invalid perfect gem range')
        low, high = ranges[0]
        ranges = [(low, high, 1, 1)]
    else:
        ranges = _segments(config['m_AddRange'])
    if not ranges or any(len(r) != 4 or r[0] <= 0 or r[1] < r[0]
                         or r[2] <= 0 or r[3] <= 0 for r in ranges):
        raise ValueError('invalid gem growth range')
    return {'cost': [(cost[1], cost[2]), (cost[3], cost[4])], 'ranges': ranges}


def roll(plan, rng):
    ranges = plan['ranges']
    pick = rng.randrange(sum(r[3] for r in ranges))
    for low, high, step, weight in ranges:
        if pick < weight:
            return low + step * rng.randrange((high - low) // step + 1)
        pick -= weight
    raise ValueError('invalid gem roll')
