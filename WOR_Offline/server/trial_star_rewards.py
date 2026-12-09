"""Persistent faction-trial aggregate star rewards (10621/10622)."""
import copy
from functools import lru_cache

import builders
import cfg469
import gamedata
import proto2
import union_cfg
from sdp import T_SBEG, T_POS, parse_struct

TRIAL_TYPE = 90
SAVE_KEY = 'chapter_type_score_reward'


@lru_cache(maxsize=1)
def rewards():
    return {int(r['m_StarValue']): union_cfg.split_pairs(r['m_StarReward'])
            for r in union_cfg.dicts('ChapterReward')
            if int(r['m_chapterType']) == TRIAL_TYPE}


@lru_cache(maxsize=1)
def stage_ids():
    types = union_cfg.by_key('ChapterType', 'm_ChapterTypeId')
    related = int(types[TRIAL_TYPE]['m_ChapterTypeAssociatedId'])
    chapters = {int(r['m_ChapterId']) for r in union_cfg.dicts('Chapter')
                if int(r['m_ChapterTypeId']) in (TRIAL_TYPE, related)}
    return frozenset(int(r['m_StageId']) for r in union_cfg.dicts('Stage')
                     if int(r['m_ChapterId']) in chapters)


def total_score():
    ids = stage_ids()
    return sum(min(3, max(0, int(value))) for key, value in gamedata.stage_scores().items()
               if str(key).isdigit() and int(key) in ids)


def records():
    values = gamedata.doc().get(SAVE_KEY, {}).get(str(TRIAL_TYPE), [])
    claimed = sorted({int(v) for v in values if str(v).isdigit() and int(v) in rewards()})
    return {TRIAL_TYPE: claimed} if claimed else {}


def h_claim(ctx):
    fs, _ = parse_struct(ctx.get('cs') or b'\x70\x80')
    if len(fs) == 1 and fs[0].typ == T_SBEG:
        fs = fs[0].value
    args = {f.tag: int(f.value) for f in fs if f.typ == T_POS}
    kind, score = args.get(0, 0), args.get(1, 0)
    with gamedata._lock:
        claimed = records().get(TRIAL_TYPE, [])
        response = {'vChapterTypeTotalScoreRewardRecord': claimed}
        if kind != TRIAL_TYPE or score not in rewards() or total_score() < score:
            ctx['response_code'] = 1
            return proto2.enc_wrap(10622, response), 'Trial star reward rejected'
        if score in claimed:
            return proto2.enc_wrap(10622, response), 'Trial star reward already claimed'
        snapshot, context = copy.deepcopy(gamedata.doc()), copy.deepcopy(ctx)
        try:
            pairs = rewards()[score]
            if not pairs:
                raise ValueError('Trial star reward has no configured items')
            for iid, count in pairs:
                gamedata.add_item(iid, count, allow_energy_overcap=(iid == cfg469.ENERGY))
            claimed = sorted(claimed + [score])
            gamedata.doc().setdefault(SAVE_KEY, {})[str(TRIAL_TYPE)] = claimed
            response.update(vReward=[builders.item(iid, count) for iid, count in pairs],
                            vChapterTypeTotalScoreRewardRecord=claimed)
            body = proto2.enc_wrap(10622, response)
            pushes = list(builders.reward_pushes(pairs))
            gamedata.flush()
            ctx.setdefault('trial_star_pushes', []).extend(pushes)
            return body, 'Trial star reward claimed score=%d' % score
        except Exception as exc:
            gamedata.doc().clear()
            gamedata.doc().update(snapshot)
            gamedata.state.mark_dirty()
            ctx.clear()
            ctx.update(context)
            ctx['response_code'] = 1
            return proto2.enc_wrap(10622, {}), 'Trial star reward failed: %s' % exc


def pushes(ctx):
    return ctx.pop('trial_star_pushes', [])
