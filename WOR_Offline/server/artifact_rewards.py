"""Artifact material raids: independent configured groups and item ranges."""
from functools import lru_cache
import random

import equip_drop
import union_cfg

CHAPTER_ID = 3004
_rng = random.Random()


@lru_cache(maxsize=1)
def _tables():
    return (union_cfg.by_key('Stage', 'm_StageId'),
            union_cfg.by_key('DropGroup', 'm_DropGroupId'))


def groups(stage_id):
    stages, drops = _tables()
    stage = stages.get(int(stage_id), {})
    if int(stage.get('m_ChapterId') or 0) != CHAPTER_ID:
        return None
    scale = int(stage.get('m_AllDropWeight') or 0)
    if scale <= 0:
        raise ValueError('Artifact raid has no positive drop weight scale')
    result = []
    for gid, weight in equip_drop._number_rows(stage.get('m_DropGroupId'), 2):
        if not 0 <= weight <= scale:
            raise ValueError('Invalid artifact raid drop group weight: %d' % gid)
        group = drops.get(gid)
        if group is None:
            raise ValueError('Missing artifact raid drop group: %d' % gid)
        icons = equip_drop._number_rows(group.get('m_DropGroupItemIcon'), 2)
        ranges = {iid: (lo, hi) for iid, lo, hi in equip_drop._number_rows(
            group.get('m_ItemIconNum'), 3)}
        if any(iid <= 0 or lo <= 0 or hi < lo for iid, (lo, hi) in ranges.items()):
            raise ValueError('Invalid artifact raid material quantity: %d' % gid)
        result.append((gid, weight, scale, icons, ranges))
    return result


def roll(stage_id, rng=None):
    configured = groups(stage_id)
    if configured is None:
        return None
    roller = rng or _rng
    totals = {}
    for _gid, weight, scale, icons, ranges in configured:
        if not icons or weight <= 0:
            continue
        # Separate 100%-weight groups are separate payouts, not alternatives.
        if weight < scale and roller.randint(1, scale) > weight:
            continue
        for iid, preview_count in icons:
            # Only endpoints are exported. Uniform selection within those
            # bounds is the local policy, not a verified official distribution.
            count = roller.randint(*ranges[iid]) if iid in ranges else preview_count
            if iid > 0 and count > 0:
                totals[iid] = totals.get(iid, 0) + count
    return sorted(totals.items())
