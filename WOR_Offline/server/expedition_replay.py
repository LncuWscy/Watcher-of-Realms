"""Use the native AutoExpeditionStage chapter cache without losing real recordings."""
from functools import lru_cache

import cfg469


@lru_cache(None)
def chapter_slots():
    raw = str(cfg469.common_config('AutoExpeditionStage') or '')
    result = {}
    for part in raw.split(';'):
        fields = part.split(',')
        if len(fields) == 2 and all(value.strip().isdigit() for value in fields):
            chapter, stage = (int(value) for value in fields)
            row = cfg469.stage(stage) or {}
            if chapter > 0 and stage > 0 and int(row.get('m_ChapterId') or 0) == chapter:
                result[chapter] = stage
    return result


def slot(stage_id):
    sid = int(stage_id or 0)
    row = cfg469.stage(sid) or {}
    return chapter_slots().get(int(row.get('m_ChapterId') or 0), sid)


@lru_cache(None)
def family_stages(target):
    for chapter, stage in chapter_slots().items():
        if stage == target:
            return tuple(cfg469.stages_of_chapter(chapter))
    return ()


def record(rows, stage_id):
    """Read old per-stage recordings as well as the native shared chapter slot."""
    sid = int(stage_id or 0)
    target = slot(sid)
    if target == sid and sid not in chapter_slots().values():
        value = rows.get(str(sid))
        return value if isinstance(value, dict) else {}
    candidates = []
    for key in family_stages(target):
        value = rows.get(str(key))
        if isinstance(value, dict) and value.get('frame_infos'):
            candidates.append((int(value.get('updated_at') or 0),
                               int(int(key) == target), int(key), value))
    if candidates:
        return max(candidates, key=lambda item: item[:3])[3]
    value = rows.get(str(sid))
    return value if isinstance(value, dict) else {}
