"""Persistent native stage blessing eligibility, toggle and configured extensions."""
import cfg469
import gamedata
import proto2
from sdp import parse_struct, T_SBEG, T_POS, T_NEG


def extensions(stage):
    row = cfg469.stage(int(stage)) or {}
    return [int(value) for value in row.get('m_AutoAttackExtensionGroupId') or []
            if int(value) > 0]


def saved():
    return gamedata.doc().get('stageDominance') or {}


def qualified(stage):
    sid = str(int(stage))
    if not extensions(stage):
        return False
    history = saved().get('clears') or {}
    if sid in history:
        return bool(history[sid])
    # Old saves did not retain support usage. Preserve existing three-star
    # progress, but never infer eligibility from an auto-battle sentinel UID.
    return 'stages' in gamedata.doc() and int(gamedata.stage_score(int(stage))) >= 3


def enabled(stage):
    return qualified(stage) and int((saved().get('toggles') or {}).get(str(int(stage)), 1)) == 1


def row_fields(stage):
    if not extensions(stage):
        return {}
    return dict(iEverCanAutoChallenge=proto2.force0(1 if qualified(stage) else 0),
                iGodessState=proto2.force0(1 if enabled(stage) else 0))


def used_support(fields):
    row = next((f for f in fields if f.tag == 3 and f.typ == T_SBEG), None)
    def positive(value):
        if isinstance(value, list):
            return any(positive(f) for f in value)
        return ((value.typ == T_POS and int(value.value) > 0)
                or (value.typ == T_SBEG and positive(value.value)))
    return bool(row and positive(row.value))


def record_clear(stage, score, fight, scene=0, previous_score=0):
    if not extensions(stage):
        return
    sid = str(int(stage))
    state = gamedata.doc().setdefault('stageDominance', {})
    clears = state.setdefault('clears', {})
    # An earned historical clear is never revoked by a later assisted attempt.
    prior = bool(clears.get(sid)) if sid in clears else int(previous_score) >= 3
    clears[sid] = prior or (int(score) >= 3 and int(scene) == 0
        and not fight.get('practice') and not fight.get('auto') and not fight.get('used_support'))


def apply_battle(info):
    stage = int(info['iStageId'])
    auto = bool(info.get('bAutoFight')) or int(info.get('iFightSceneType') or 0) in (1, 2)
    if not qualified(stage) or (not auto and not enabled(stage)):
        return
    values = list(info.get('vExtensionGroup') or [])
    for group in extensions(stage):
        if group not in values:
            values.append(group)
    info['vExtensionGroup'] = values


def set_state(ctx):
    fields, _ = parse_struct(ctx.get('cs') or b'')
    if len(fields) == 1 and fields[0].typ == T_SBEG:
        fields = fields[0].value
    values = {f.tag:int(f.value)
              for f in fields if f.typ in (T_POS, T_NEG)}
    stage, toggle = values.get(0, 0), values.get(1, 0)
    if toggle not in (0, 1) or not qualified(stage):
        ctx['response_code'] = 1200
        return proto2.enc_wrap(10620, {}), 'Stage blessing toggle rejected: stage not qualified or invalid state'
    gamedata.doc().setdefault('stageDominance', {}).setdefault('toggles', {})[str(stage)] = toggle
    gamedata.flush()
    return (proto2.enc_wrap(10620, dict(iStageId=stage, iOpen=proto2.force0(toggle))),
            'Stage_SetGodessState_SC(stage=%d enabled=%d)' % (stage, toggle))
