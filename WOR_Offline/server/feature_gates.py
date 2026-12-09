"""Progression gates shared by the expedition UI and battle handlers."""
from functools import lru_cache


SHADOW_TOWER_UNLOCK_STAGES = (4006018, 4007018, 4008018)
EXPEDITION_UNLOCK_STAGE = 1007009
EXPEDITION_TRAINING_STAGES = tuple(range(4809001, 4809007))
EXPEDITION_TRAINING_STAGE_IDS = frozenset(EXPEDITION_TRAINING_STAGES)
MARLIK_SLAB_IDS = tuple(range(56307, 56318))
MARLIK_TRIAL_STAGE_RANGES = (
    (5009001, 5009019),
    (5009101, 5009113),
    (5009201, 5009213),
)

CAMPAIGN_N7_9_STAGE_ID = 1007009
EXPEDITION_STAGE_CHAPTER_ID = 8301


def _scores(stage_scores=None):
    if stage_scores is None:
        try:
            import gamedata
            stage_scores = gamedata.stage_scores()
        except Exception:  # noqa: BLE001
            stage_scores = {}
    result = {}
    for key, value in (stage_scores or {}).items():
        try:
            result[int(key)] = int(value or 0)
        except (TypeError, ValueError):
            continue
    return result


def _stage_cleared(scores, stage_id):
    try:
        return int(scores.get(int(stage_id), 0) or 0) > 0
    except (AttributeError, TypeError, ValueError):
        return False


def stage_passed(stage_id, stage_scores=None):
    """Return whether a stage has a positive saved score."""
    try:
        sid = int(stage_id)
    except (TypeError, ValueError):
        return False
    return _stage_cleared(_scores(stage_scores), sid)


def all_stages_passed(stage_ids, stage_scores=None):
    """Return whether every stage in an unlock requirement has been cleared."""
    scores = _scores(stage_scores)
    return all(_stage_cleared(scores, sid) for sid in stage_ids)


def shadow_tower_open(stage_scores=None):
    """The Shadow Tower opens only after all three required stages are cleared."""
    return all_stages_passed(SHADOW_TOWER_UNLOCK_STAGES, stage_scores)


def campaign_n7_9_cleared(stage_scores=None):
    """Return whether campaign N7-9 has been cleared."""
    scores = _scores(stage_scores)
    return _stage_cleared(scores, EXPEDITION_UNLOCK_STAGE)


def expedition_entry_open(stage_scores=None):
    """N7-9 opens the Challenge Fortress expedition training chapter."""
    return campaign_n7_9_cleared(stage_scores)


def expedition_stage_locked(stage_id, stage_scores=None):
    """Return whether a training or formal expedition stage is still locked."""
    try:
        sid = int(stage_id)
    except (TypeError, ValueError):
        return False
    if sid not in expedition_stage_ids():
        return False
    scores = _scores(stage_scores)
    if sid in EXPEDITION_TRAINING_STAGE_IDS:
        return not expedition_entry_open(scores)
    return not expedition_open(scores)


def expedition_training_complete(stage_scores=None):
    """All six tutorial stages must have a passing score."""
    scores = _scores(stage_scores)
    return (expedition_entry_open(scores)
            and all(_stage_cleared(scores, sid)
                    for sid in EXPEDITION_TRAINING_STAGE_IDS))


def expedition_open(stage_scores=None):
    """Formal expedition content stays closed until campaign and training pass."""
    return expedition_training_complete(stage_scores)


@lru_cache(None)
def expedition_stage_ids():
    """Read expedition stage ids from the local Stage table, with known-build fallback."""
    try:
        import soldier
        ids = {int(row.get("m_StageId") or 0)
               for row in soldier.rows("Stage")
               if int(row.get("m_ChapterId") or 0) == EXPEDITION_STAGE_CHAPTER_ID}
        if ids:
            return frozenset(ids)
    except Exception:  # noqa: BLE001
        pass
    return frozenset(range(4809001, 4809026))


def stage_entry_denial(stage_id, stage_scores=None):
    """Return a denial reason for a locked special stage, else None."""
    try:
        sid = int(stage_id)
    except (TypeError, ValueError):
        return None
    if marlik_stage_locked(sid):
        return "obtain a Marlik slab before entering the trial"
    if expedition_stage_locked(sid, stage_scores):
        if sid in EXPEDITION_TRAINING_STAGE_IDS:
            return "clear campaign N7-9 before expedition training"
        return "complete all six expedition training stages first"
    return None


def has_marlik_slab():
    """Return whether the player owns at least one Marlik slab, not a box."""
    try:
        import gamedata
        if any(gamedata.item_count(item_id) > 0 for item_id in MARLIK_SLAB_IDS):
            return True
        keys = gamedata.doc().get('meta500', {}).get('dungeon', {}).get('expedition', {}).get('keys', {})
        return any(int(row.get('sourceItemId') or 0) in MARLIK_SLAB_IDS
                   for row in keys.values())
    except Exception:  # noqa: BLE001
        return False


def marlik_trial_open():
    return has_marlik_slab()


def is_marlik_trial_stage(stage_id):
    try:
        sid = int(stage_id)
    except (TypeError, ValueError):
        return False
    if not any(start <= sid <= end for start, end in MARLIK_TRIAL_STAGE_RANGES):
        return False
    import cfg469
    stage = cfg469.stage(sid) or {}
    # These legacy ID ranges overlap the three equipment-secret chapters.
    return int(stage.get('m_ChapterId') or 0) not in (3011, 3012, 3013)


def marlik_stage_locked(stage_id):
    return is_marlik_trial_stage(stage_id) and not marlik_trial_open()
