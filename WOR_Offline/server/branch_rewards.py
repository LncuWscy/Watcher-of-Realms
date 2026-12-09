"""Campaign branch objectives: native completion reports and one-time claims."""
import copy
from functools import lru_cache

import builders
import cfg469
import gamedata
import proto2
import union_cfg
from sdp import T_POS, T_SBEG, T_VEC, parse_struct

SAVE_KEY = 'stage_branch_rewards'
DOING, DONE, CLAIMED = 1, 2, 3


@lru_cache(maxsize=1)
def definitions():
    return union_cfg.by_key('StageBranchHideReward', 'm_ID')


def objectives(stage_id):
    row = cfg469.stage(int(stage_id)) or {}
    return [eid for eid in union_cfg.split_ints(row.get('m_BranchHideReward'))
            if eid in definitions()]


def fields(raw):
    fs, _ = parse_struct(raw or b'\x70\x80')
    if len(fs) == 1 and fs[0].typ == T_SBEG:
        fs = fs[0].value
    return fs


def _vector(fs, tag):
    field = next((f for f in fs if f.tag == tag and f.typ == T_VEC), None)
    return [int(f.value) for f in field.value[1] if f.typ == T_POS] if field else []


def rows(stage_id):
    saved = gamedata.doc().get(SAVE_KEY, {}).get(str(stage_id), {})
    return [{'iEventId': eid, 'iParamNum': int(saved.get(str(eid), {}).get('progress', 0)),
             'iState': int(saved.get(str(eid), {}).get('state', DOING))}
            for eid in objectives(stage_id)]


def _queue_state(ctx, stage_id):
    ctx.setdefault('branch_reward_pushes', []).append((20177,
        proto2.enc_wrap(20177, {'iStageId': stage_id, 'vBranchReward': rows(stage_id)}),
        'Push_StageBranchRewardEvent(stage=%d)' % stage_id))


def record(ctx, stage_id, score, scene):
    # vHiddenEventReward contains the objective IDs evaluated by the native
    # HideRewardController, not item IDs or generic kill totals.
    fight = ctx.get('fight') or {}
    if score <= 0 or scene not in (0, 1) or int(fight.get('stage') or 0) != int(stage_id):
        return []
    fs = fields(ctx.get('cs'))
    st = next((f for f in fs if f.tag == 1 and f.typ == T_SBEG), None)
    if st is None:
        return []
    uid = next((int(f.value) for f in st.value if f.tag == 8 and f.typ == T_POS), 0)
    if uid and uid != int(fight.get('uid') or 0):
        return []
    reached = set(_vector(st.value, 26)).intersection(objectives(stage_id))
    if not reached:
        return []
    with gamedata._lock:
        saved = gamedata.doc().setdefault(SAVE_KEY, {}).setdefault(str(stage_id), {})
        changed = []
        for eid in sorted(reached):
            previous = saved.get(str(eid), {})
            if int(previous.get('state', DOING)) >= DONE:
                continue
            saved[str(eid)] = {'state': DONE,
                'progress': int(definitions()[eid]['m_TargetValue']),
                'fight_uid': int(fight.get('uid') or 0)}
            changed.append(eid)
        if changed:
            gamedata.flush()
            _queue_state(ctx, stage_id)
        return changed


def h_claim(ctx):
    fs = fields(ctx.get('cs'))
    sid = next((int(f.value) for f in fs if f.tag == 0 and f.typ == T_POS), 0)
    requested = sorted(set(_vector(fs, 1)))
    allowed = set(objectives(sid))
    with gamedata._lock:
        saved = gamedata.doc().get(SAVE_KEY, {}).get(str(sid), {})
        if not requested or not set(requested).issubset(allowed) or any(
                int(saved.get(str(eid), {}).get('state', DOING)) < DONE for eid in requested):
            ctx['response_code'] = 1
            return proto2.enc_wrap(10628, {}), 'Branch reward rejected: objective not completed'
        pending = [eid for eid in requested if int(saved[str(eid)]['state']) != CLAIMED]
        if not pending:
            _queue_state(ctx, sid)
            return proto2.enc_wrap(10628, {}), 'Branch reward already claimed'
        snapshot = copy.deepcopy(gamedata.doc())
        try:
            merged = {}
            for eid in pending:
                rewards = union_cfg.split_pairs(definitions()[eid]['m_Reward'])
                if not rewards or any(iid <= 0 or num <= 0 for iid, num in rewards):
                    raise ValueError('Invalid configured branch reward')
                for iid, num in rewards:
                    merged[iid] = merged.get(iid, 0) + num
            pairs = sorted(merged.items())
            for iid, num in pairs:
                gamedata.add_item(iid, num)
            for eid in pending:
                saved[str(eid)]['state'] = CLAIMED
            body = proto2.enc_wrap(10628, {'vReward': [builders.item(i, n) for i, n in pairs]})
            push = list(builders.reward_pushes(pairs))
            gamedata.flush()
        except Exception as exc:
            gamedata.doc().clear()
            gamedata.doc().update(snapshot)
            gamedata.state.mark_dirty()
            ctx['response_code'] = 1
            return proto2.enc_wrap(10628, {}), 'Branch reward rolled back: %s' % exc
        ctx.setdefault('branch_reward_pushes', []).extend(push)
        _queue_state(ctx, sid)
        return body, 'Branch reward claimed(stage=%d events=%s rewards=%s)' % (sid, pending, pairs)


def pushes(ctx):
    return ctx.pop('branch_reward_pushes', [])
