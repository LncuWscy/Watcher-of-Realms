"""Materialize earned random key tokens in the native expedition inventory."""
from collections import Counter
from functools import lru_cache
import random

import cfg469
import gamedata
import union_cfg


@lru_cache(None)
def containers():
    return union_cfg.by_key('KeyContainer', 'm_KeyContainerID')


@lru_cache(None)
def difficulties():
    return union_cfg.by_key('Difficulty', 'm_Id')


@lru_cache(None)
def affix_pools():
    pools = {}
    for row in union_cfg.dicts('AffixesContainer'):
        if int(row['m_Weight']) > 0 and int(row['m_AffixesParam']) in difficulties():
            pools.setdefault(int(row['m_AffixesContainerID']), []).append(row)
    return pools


@lru_cache(None)
def stage_waves():
    stages = {int(r['m_StageId']): int(r['m_StageWaveId']) for r in union_cfg.dicts('Stage')}
    waves = {}
    for row in union_cfg.dicts('StageWave'):
        if int(row['m_MonsterNum']) > 0 and not row['m_PlaceHolder']:
            waves.setdefault(int(row['m_WaveId']), set()).add(int(row['m_WaveCount']))
    return {sid: sorted(waves.get(wave_id, ())) for sid, wave_id in stages.items()}


@lru_cache(None)
def wave_config():
    stage_ids = {int(r['m_StageID']) for r in containers().values()}
    stages = {int(r['m_StageId']): int(r['m_StageWaveId']) for r in union_cfg.dicts('Stage')
              if int(r['m_StageId']) in stage_ids}
    base, replacements = {}, {}
    for r in union_cfg.dicts('StageWave'):
        if int(r['m_WaveId']) in stages.values():
            base.setdefault(int(r['m_WaveId']), {})[int(r['m_WaveIndex'])] = r
    for r in union_cfg.dicts('StageWaveContainer'):
        replacements.setdefault(int(r['m_ID']), []).append(r)
    return stages, base, replacements


@lru_cache(None)
def extension_config():
    return (union_cfg.by_key('ExtensionGroup', 'm_ExtensionGroupId'),
            union_cfg.by_key('Extension', 'm_ExtensionId'))


def monster_counts(row):
    """Same Difficulty -> Extension(type 2) -> WaveContainer chain as native."""
    cfg = containers()[int(row['itemId'])]
    stages, base, replacements = wave_config()
    wave_id = stages[int(cfg['m_StageID'])]
    waves = dict(base.get(wave_id, {}))
    groups, extensions = extension_config()
    for did in row.get('difficultyIds', []):
        for gid in difficulties().get(did, {}).get('m_ExtensionId', []):
            for eid in groups.get(gid, {}).get('m_ExtensionGroupContent', []):
                ext = extensions.get(eid, {})
                if int(ext.get('m_ExtensionType') or 0) == 2:
                    for r in replacements.get(int(ext.get('m_Param1') or 0), []):
                        if int(r['m_WaveId']) == wave_id:
                            waves[int(r['m_WaveIndex'])] = r
    return Counter({iid: sum(int(r['m_MonsterNum']) for r in waves.values()
                             if int(r['m_MonsterId']) == iid)
                    for iid in {int(r['m_MonsterId']) for r in waves.values()} if iid > 0})


def repair(row):
    """Fill missing native instance fields once, preserving existing rolls."""
    cfg = containers().get(int(row.get('itemId') or 0))
    if not cfg:
        return False
    changed = False
    if not row.get('difficultyIds'):
        selected, excluded = [], set()
        # IncludeDifficulty contains affix-container IDs, not Difficulty IDs.
        # Each pool supplies one entry; ShowType=0 pools are hidden modifiers.
        for pool_id in union_cfg.split_ints(cfg['m_IncludeDifficulty']):
            pool = [r for r in affix_pools().get(pool_id, [])
                    if not excluded.intersection(r['m_ExclusiveID'])]
            if not pool:
                raise ValueError('No compatible expedition affix pool %s' % pool_id)
            picked = random.choices(pool, weights=[r['m_Weight'] for r in pool], k=1)[0]
            selected.append(int(picked['m_AffixesParam']))
            excluded.update(picked['m_ExclusiveID'])
        row['difficultyIds'] = selected
        changed = True
    if 'waveReward' not in row:
        # Only chest-count ranges are shipped, not the official server's roll
        # weights. Keep local rolls inside those ranges and persist the plan;
        # never award the entire preview or reroll rewards on retry/login.
        waves = stage_waves().get(int(cfg['m_StageID']), [])
        ranges = [(i, lo, hi) for i, lo, hi in union_cfg.split_triples(cfg['m_DropShow'])
                  if lo > 0 or hi > 1]
        counts = {i: lo for i, lo, hi in ranges}
        for _ in range(max(0, len(waves) - sum(counts.values()))):
            available = [i for i, lo, hi in ranges if counts[i] < hi]
            if not available:
                break
            counts[random.choice(available)] += 1
        chests = [i for i, n in counts.items() for _ in range(n)]
        random.shuffle(chests)
        row['waveReward'] = {}
        for index, iid in enumerate(chests):
            if not waves:
                break
            wave = str(waves[index % len(waves)])
            row['waveReward'].setdefault(wave, []).append({'iID': iid, 'iNum': 1})
        changed = True
    if 'monsterSpecialReward' not in row:
        common = {r['m_Config']: r['m_Paramter'] for r in union_cfg.dicts('CommonConfig')}
        goblins = union_cfg.split_ints(common.get('vExpeditionGoblinID'))
        boxes = set(union_cfg.split_ints(common.get('uiExpeditionGoblinBoxID')))
        chests = [iid for iid, low, high in union_cfg.split_triples(cfg['m_DropShow'])
                  if iid in boxes and high > 0]
        available = monster_counts(row)
        row['monsterSpecialReward'] = {str(mid): [{'iID': iid, 'iNum': 1} for iid in chests]
                                       for mid in goblins if available.get(mid) and chests}
        changed = True
    if changed:
        import union_state
        union_state.mark()
    return changed


def is_key_reward(item_id):
    iid = int(item_id)
    return 56307 <= iid <= 56317 or 56000 <= iid < 56300


@lru_cache(maxsize=128)
def candidates(item_id):
    iid = int(item_id)
    if not is_key_reward(iid):
        return ()
    rows = union_cfg.dicts('KeyContainer')
    direct = [row for row in rows if int(row['m_KeyContainerID']) == iid]
    if direct:
        return tuple(direct)
    item = cfg469.item(iid) or {}
    if int(item.get('itype') or 0) != 59:
        return ()
    levels = union_cfg.split_ints(item.get('param2'))
    if len(levels) != 2 or min(levels) < 1:
        return ()
    kinds = (2,) if iid in (56310, 56311) else (4,) if iid in (56316, 56317) else (1, 2)
    return tuple(row for row in rows
                 if int(row.get('m_Kind') or 0) in kinds
                 and min(levels) <= int(row.get('m_Level') or 0) <= max(levels)
                 and not int(row.get('m_HideUI') or 0))


def reconcile():
    """Move only successfully materialized tokens; full bags retain overflow."""
    import gallery_bossrush as expedition
    import union_state
    with gamedata._lock:
        items = gamedata.doc().setdefault('items', {})
        pending = [(int(iid), int(num)) for iid, num in items.items()
                   if is_key_reward(iid) and int(num) > 0]
        if not pending:
            return {'rows': [], 'consumed': []}
        state = expedition.expedition()
        keys = state.setdefault('keys', {})
        containers = {int(row['m_KeyContainerID']): row
                      for row in union_cfg.dicts('KeyContainer')}
        bags = {(int(row['m_Kind']), int(row['m_Level'])): int(row['m_Bag'])
                for row in union_cfg.dicts('KeyLevelBase')}
        capacity = {int(row['m_ID']): int(row['m_Capacity'])
                    for row in union_cfg.dicts('KeyBag')}

        def bag_of(row):
            return bags.get((int(row['m_Kind']), int(row['m_Level'])), int(row['m_Bag']))

        counts = Counter(bag_of(containers[int(row['itemId'])])
                         for row in keys.values() if int(row.get('itemId') or 0) in containers)
        uid = max([int(state.get('uidSeq') or 0), *(int(key) for key in keys)])
        created, consumed = [], []
        for iid, amount in sorted(pending):
            pool = candidates(iid)
            moved = 0
            for _ in range(amount):
                available = [row for row in pool
                             if counts[bag_of(row)] < capacity.get(bag_of(row), 0)]
                if not available:
                    break
                # Server rarity weights are not exported; choose uniformly
                # among the configured, non-event containers in the range.
                selected = random.choice(available)
                uid += 1
                row = {'itemId': int(selected['m_KeyContainerID']), 'used': 0,
                       'percent': 0, 'born': union_state.now(), 'sourceItemId': iid}
                keys[str(uid)] = row
                created.append(expedition.expedition_key_row(uid, row))
                counts[bag_of(selected)] += 1
                moved += 1
            if moved:
                items[str(iid)] = amount - moved
                consumed.append((iid, moved))
        if created:
            state['uidSeq'] = uid
            union_state.mark()
        return {'rows': created, 'consumed': consumed}
