"""Official shelf 3101, monthly rotation and immediate shape-box rewards."""
import datetime

import union_cfg

SHELF_ID = 3101
BOX_IDS = frozenset((253, 254))


def product_ids(now=None):
    rotations = sorted((row for row in union_cfg.dicts('HeroShapeShopRefresh')
                        if int(row.get('m_ShelfId') or 0) == SHELF_ID),
                       key=lambda row: int(row['m_ID']))
    if not rotations:
        return set()
    date = datetime.datetime.fromtimestamp(now) if now is not None else datetime.datetime.now()
    start = next((row.get('m_Paramter') for row in union_cfg.dicts('CommonConfig')
                  if row.get('m_Config') == 'iHeroShapeShopStartTime'), None)
    if not start:
        return set()
    start_date = datetime.datetime.fromisoformat(str(start))
    if date < start_date:
        return set()
    index = ((date.year - start_date.year) * 12 + date.month - start_date.month) % len(rotations)
    return {int(pid) for pid in str(rotations[index]['m_ItemIDList']).split(';') if pid}


def box_rewards(item_id, number):
    """Resolve hidden immediate-use boxes instead of leaving an unusable bag item."""
    if int(item_id) not in BOX_IDS or int(number) <= 0:
        raise ValueError('Not a shape box')
    import item_handlers
    plan = item_handlers.plan_use(int(item_id), int(number), choose=[])
    if not plan.get('ok') or not plan.get('drops') or plan.get('heroes'):
        raise ValueError('Official shape box reward pool unavailable')
    rewards = plan['drops']
    if any(not 70000 <= int(iid) <= 70045 or int(amount) <= 0 for iid, amount in rewards):
        raise ValueError('Invalid shape box reward')
    if sum(int(amount) for _iid, amount in rewards) != int(number):
        raise ValueError('Shape box reward count mismatch')
    return rewards
