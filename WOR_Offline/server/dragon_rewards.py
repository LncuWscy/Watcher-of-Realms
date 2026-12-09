"""Legacy dragon chest contents from the matching client's reward preview.

The client omits the official server's random DropGroup rows. Until such
rows are available, the offline policy samples distinct preview entries
uniformly per chest; this is not an assertion of official drop rates.
"""
import random
import re

import item_guard
import union_cfg as cfg


def award_row(boss_id, damage):
    rows = [r for r in cfg.dicts('BossAward')
            if int(r['m_ID']) == int(boss_id)
            and int(r['m_HpRange']) <= int(damage)]
    return max(rows, key=lambda r: int(r['m_Index'])) if rows else None


def candidates(row):
    result = []
    for segment in str(row.get('m_Itemshow') or '').split(';'):
        match = re.fullmatch(r'\s*(\d+)\s*,\s*(\d+)(?:-(\d+))?\s*', segment)
        if not match:
            continue
        iid, low = int(match[1]), int(match[2])
        high = int(match[3] or low)
        if item_guard.known(iid) and 0 < low <= high:
            result.append((iid, low, high))
    return result


def roll(row, killed=False, rng=None):
    rng = rng or random.SystemRandom()
    pool = candidates(row)
    count = int(row.get('m_BoxRewardNum') or 2)
    if not pool or count <= 0 or count > len(pool):
        raise ValueError('dragon chest has no usable configured reward candidates')
    boxes = []
    for _ in range(2 if killed else 1):
        boxes.append([(iid, rng.randint(low, high))
                      for iid, low, high in rng.sample(pool, count)])
    # Keep alternating entries: the native chest animation splits odd/even
    # rows into the two kill-bonus chests, before merging the final popup.
    items = [box[i] for i in range(count) for box in boxes]
    return items, boxes
