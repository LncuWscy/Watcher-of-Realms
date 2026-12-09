"""Preserve reported trial star-condition IDs instead of guessing by position."""
import cfg469
import gamedata
from sdp import parse_struct, T_SBEG, T_VEC, T_POS


def is_trial(sid):
    return int((cfg469.stage(sid) or {}).get('m_ChapterId') or 0) in (
        9001, 9101, 9102, 9103, 9104, 9105, 9106, 9107, 9108)


def saved_conditions(sid):
    if not is_trial(sid):
        return None
    return gamedata.doc().get('trial_conditions', {}).get(str(sid))


def record(sid, score, raw):
    if score <= 0 or not is_trial(sid):
        return score
    fs, _ = parse_struct(raw or b'\x70\x80')
    if len(fs) == 1 and fs[0].typ == T_SBEG:
        fs = fs[0].value
    st = next((f for f in fs if f.tag == 1 and f.typ == T_SBEG), None)
    reported = next((f for f in (st.value if st else [])
                     if f.tag == 21 and f.typ == T_VEC), None)
    if reported is None:
        return score
    allowed = cfg469.stage_star_conditions(sid)
    reached = {int(f.value) for f in reported.value[1] if f.typ == T_POS
               and int(f.value) in allowed}
    must = {cid for cid in allowed if cfg469.star_conditions()[cid]['m_IsMust']}
    if not must.issubset(reached):
        return 1
    # Persistent objectives may be completed on separate successful runs.
    # Never infer missing legacy objectives from an ambiguous two-star score.
    reached.update(saved_conditions(sid) or [])
    max_stars = sum(int(cfg469.star_conditions()[cid]['m_StarCount']) for cid in allowed)
    if gamedata.stage_score(sid) >= max_stars:
        reached.update(allowed)
    ordered = [cid for cid in allowed if cid in reached]
    gamedata.doc().setdefault('trial_conditions', {})[str(sid)] = ordered
    total = sum(int(cfg469.star_conditions()[cid]['m_StarCount']) for cid in ordered)
    return max(1, min(3, total))
