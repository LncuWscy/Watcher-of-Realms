# -*- coding: utf-8 -*-
"""Offline Basic PVP (arena) service with deterministic local opponents."""
import copy
import os
import time
from datetime import datetime, timedelta, timezone

import gamedata
import cfg469
import hero_cfg
import proto2
from sdp import (parse_struct, T_SBEG, T_VEC, T_MAP, w_header, w_varint,
                 w_pos, w_sbeg, w_send)


OPS = {
    21701: "commit", 21703: "rank", 21705: "refresh", 21707: "reports",
    21709: "opponents", 21711: "init", 21713: "signup", 21715: "passive",
    21717: "buy_ticket", 21719: "season", 21721: "refresh_stage",
    21723: "hero_rank", 21725: "opponent_score", 21727: "defence",
}
ARENA_CHAPTER = 6001
ROBOT_UID_BASE = 900000000
ROBOT_HERO_ID_BASE = 800000000
INITIAL_SCORE = 900
INITIAL_RANK_ID = 1
ARENA_TICKET = 14
SHANGHAI = timezone(timedelta(hours=8))
MODE_NAMES = ("空中", "单体", "群体")
ROBOT_NAMES = (
    "赤焰守望者", "霜星猎手", "深渊铁卫", "暮光裁决", "苍穹先知",
)
ROBOT_SCORE_OFFSETS = (-40, -15, 0, 15, 40)


def season_key(now=None):
    """Calendar-month season key.  Basic PVP seasons reset once per month."""
    t = datetime.fromtimestamp(time.time() if now is None else now, SHANGHAI)
    return t.year * 100 + t.month


def mode_index(now=None):
    """Daily battle-mode rotation: air -> single -> group."""
    t = datetime.fromtimestamp(time.time() if now is None else now, SHANGHAI)
    return (t.date().toordinal() - datetime(2026, 1, 1).date().toordinal()) % 3


def rank_id_for_score(score):
    """Return the official rank id from the exported Rank.json ranges."""
    n = int(score or INITIAL_SCORE)
    ranges = ((1, 900, 909), (2, 910, 929), (3, 930, 959),
              (4, 960, 999), (5, 1000, 1049), (6, 1050, 1109),
              (7, 1110, 1189), (8, 1190, 1289), (9, 1290, 1409),
              (10, 1410, 1559), (11, 1560, 1739), (12, 1740, 1949),
              (13, 1950, 2099), (14, 2100, 9999))
    for rid, lo, hi in ranges:
        if lo <= n <= hi:
            return rid
    return 14 if n >= 2100 else 1


def _tier_stage_prefix(rank_id):
    # Rank.json groups Bronze/Silver/Gold/Platinum into stage families.
    rid = int(rank_id or INITIAL_RANK_ID)
    if rid <= 3:
        return 6001130
    if rid <= 6:
        return 6001230
    if rid <= 9:
        return 6001330
    if rid <= 12:
        return 6001430
    return 6001530


def stage_for_today(now=None):
    """Official arena stage for today's mode and the player's rank tier."""
    d = gamedata.doc().get("basicPvp") or {}
    rid = rank_id_for_score(d.get("score", INITIAL_SCORE))
    return _tier_stage_prefix(rid) + mode_index(now) + 1


def mode_name(now=None):
    return MODE_NAMES[mode_index(now)]


def is_stage(stage_id):
    try:
        return int(stage_id) // 1000 == ARENA_CHAPTER
    except (TypeError, ValueError):
        return False


def battle_rewards(score=None, win=True, defence=False):
    """Ordinary coins scale by trophies; peak coins use the entering tier."""
    points = int(state()["score"] if score is None else score)
    ordinary = min(160, 80 + 2 * max(0, (points - INITIAL_SCORE) // 30))
    rewards = [(15, ordinary if win else ordinary // 4)]
    if win and not defence:
        rank = rank_id_for_score(points)
        peak = 40 if rank >= 14 else 12 if rank == 13 else 5 if rank == 12 else 0
        if peak:
            rewards.append((52, peak))
    return rewards


def is_replay_stage(stage_id):
    return int(stage_id or 0) // 1000 in (6001, 6002)


def replay_stages(stage_id):
    sid = int(stage_id or 0)
    for row in hero_cfg._rows("SameSquads"):
        for key in ("m_StageUseSameSquads", "m_DefenceStageUseSameSquads"):
            stages = [int(x) for x in row.get(key) or []]
            if sid in stages:
                return stages
    return [sid]


def stage_ids():
    return sorted({int(sid) for row in hero_cfg._rows("SameSquads")
                   for key in ("m_StageUseSameSquads", "m_DefenceStageUseSameSquads")
                   for sid in row.get(key) or []})


def replay_record(stage_id):
    records = [gamedata.auto_challenge_record(sid) for sid in replay_stages(stage_id)]
    valid = [r for r in records if r.get("frame_infos") and r.get("hero_ids")]
    return max(valid, key=lambda r: int(r.get("updated_at") or 0), default={})


def save_replay(stage_id, record, save_flags=0):
    if not record.get("frame_infos") or not record.get("hero_ids"):
        return False
    record = dict(record, stage_id=int(stage_id))
    members = []
    for row in record.get("fight_heroes") or []:
        if isinstance(row, dict):
            members.append([int(row["iHeroId"]), int(row.get("iSquadId") or 1),
                            int(row.get("iLordPosition") or 0)])
        else:
            members.append(list(row))
    stages = replay_stages(stage_id)
    # PVPSaveAutoFight enum values are bit positions: Attack=1, Defence=2.
    if int(save_flags) & (1 << 2):
        for row in hero_cfg._rows("SameSquads"):
            if int(stage_id) in (row.get("m_StageUseSameSquads") or []):
                stages += [int(sid) for sid in row.get("m_DefenceStageUseSameSquads") or []]
                break
    for sid in stages:
        gamedata.set_auto_challenge_record(sid, copy.deepcopy(record))
        if members:
            gamedata.doc().setdefault("teams", {})[str(sid)] = copy.deepcopy(members)
    return True


def repair_legacy_progress():
    """One-time repair using recorded wins and the old +10/no-loss score rule."""
    s = state()
    if s.get("battleRewardsV2"):
        return []
    import questengine as qe
    reports = s.get("reports") or []
    results = []
    for report in reports:
        for player in report.get("vPlayerData") or []:
            if player.get("bAttack"):
                results.append((int(player.get("iRank") or 0), int(report.get("iTime") or 0)))
                break
    wins = sum(result == 1 for result, _ in results)
    if s.get("bronzeStartV2"):
        wins = max(wins, min(int(s.get("completedFights") or 0),
                            max(0, (int(s["score"]) - INITIAL_SCORE) // 10)))
    owed = {}
    for index in range(wins):
        for iid, num in battle_rewards(INITIAL_SCORE + index * 10):
            owed[iid] = owed.get(iid, 0) + num
    for report in reports:
        for player in report.get("vPlayerData") or []:
            if player.get("bAttack") and int(player.get("iRank") or 0) == 2:
                for iid, num in battle_rewards(int(player.get("iScore") or INITIAL_SCORE), False):
                    owed[iid] = owed.get(iid, 0) + num
    if s.get("battleRewardsV1"):
        owed[15] = max(0, owed.get(15, 0) - wins * 3)
    rewards = [(iid, num) for iid, num in sorted(owed.items()) if num > 0]
    for iid, num in rewards:
        gamedata.add_item(iid, num)
    counters = qe.tick()["c"]
    # Unknown historical timestamps can establish lifetime progress only.
    totals = {"p": {1: wins, 2: sum(result == 2 for result, _ in results)}}
    for result, timestamp in results:
        if result not in (1, 2, 3) or not timestamp:
            continue
        for tag in ("d", "w", "m"):
            counts = totals.setdefault(qe.period_key(tag, timestamp), {})
            counts[result] = counts.get(result, 0) + 1
    for key, counts in totals.items():
        bucket = counters.setdefault(key, {})
        for result, count in counts.items():
            event = "arena_result|result=%d" % result
            bucket[event] = max(int(bucket.get(event) or 0), count)
        bucket["arena_result|*"] = max(int(bucket.get("arena_result|*") or 0), sum(counts.values()))
    qe.mark_dirty("arena_result")
    campaign = (gamedata.doc().get("skin_sale") or {}).get("native_campaign")
    if campaign:
        import skin_sale
        known_wins = sum(result == 1 and campaign["begin_day"] <= skin_sale.day(timestamp)
                         < campaign["end_day"] for result, timestamp in results if timestamp)
        counters = campaign.setdefault("counters", {})
        counters["arena_win"] = max(int(counters.get("arena_win") or 0), known_wins)
        qe.mark_dirty("skin_discount")
    s["battleRewardsV1"] = True
    s["battleRewardsV2"] = True
    if s.get("legacyRewardRepair"):
        s["legacyRewardRepairV1"] = copy.deepcopy(s["legacyRewardRepair"])
    s["legacyRewardRepair"] = {"wins": wins, "rewards": rewards}
    return rewards


def state():
    d = gamedata.doc().setdefault("basicPvp", {})
    d.setdefault("score", INITIAL_SCORE)
    d.setdefault("rank", INITIAL_RANK_ID)
    d.setdefault("challengeNum", 5)
    d.setdefault("refreshNum", 0)
    d.setdefault("signed", True)
    d.setdefault("seasonReward", False)
    d.setdefault("selectedOpponent", ROBOT_UID_BASE)
    d.setdefault("opponentSeed", 0)
    d.setdefault("defenceStage", _tier_stage_prefix(
        rank_id_for_score(d.get("score"))) + mode_index() + 1)
    d.setdefault("seasonKey", season_key())
    d.setdefault("dailyMode", mode_index())
    # Only migrate the erroneous unplayed starter score, never earned points.
    if not d.get("bronzeStartV2"):
        if int(d.get("score") or 0) == 1000 and not d.get("completedFights"):
            d["score"] = INITIAL_SCORE
        d["bronzeStartV2"] = True
    d.setdefault("ticketRecoverTime", int(time.time()))
    if int(d["challengeNum"]) < 5:
        elapsed = max(0, int(time.time()) - int(d["ticketRecoverTime"]))
        recovered = min(5 - int(d["challengeNum"]), elapsed // 7200)
        if recovered:
            d["challengeNum"] = int(d["challengeNum"]) + recovered
            d["ticketRecoverTime"] += recovered * 7200
    else:
        d["ticketRecoverTime"] = int(time.time())
    # Seasons are calendar months.  Reset only when the stored key is from a
    # previous month; this is idempotent across workers and restarts.
    current = season_key()
    if int(d.get("seasonKey") or 0) != current:
        d.update({"seasonKey": current, "score": INITIAL_SCORE,
                  "rank": INITIAL_RANK_ID, "challengeNum": 5,
                  "refreshNum": 0, "seasonReward": False})
    d["dailyMode"] = mode_index()
    d["defenceStage"] = stage_for_today()
    return d


def _top(ctx):
    fs, _ = parse_struct(ctx.get("cs") or b"")
    return fs[0].value if len(fs) == 1 and fs[0].typ == T_SBEG else fs


def _number(fields, tag, default=0):
    for f in fields or []:
        if f.tag == tag:
            try:
                return int(f.value)
            except (TypeError, ValueError):
                return default
    return default


def _player_uids(fields, tag=0):
    out = []
    for f in fields or []:
        if f.tag != tag or f.typ != T_VEC:
            continue
        for row in (f.value[1] if isinstance(f.value, tuple) else []):
            if row.typ != T_SBEG:
                continue
            for sub in row.value:
                if sub.tag == 1:
                    try:
                        uid = int(sub.value)
                    except (TypeError, ValueError):
                        uid = 0
                    if uid:
                        out.append(uid)
    return out


def _hero_rows():
    rows = []
    owned = sorted(gamedata.heroes(), key=lambda h: (
        int(h.get("iPower") or 0), int(h.get("iStarLevel") or 0),
        int(h.get("iLevel") or 0)), reverse=True)
    for h in owned:
        hid = int(h.get("iHeroId") or 0)
        bid = int(h.get("iBaseId") or 0)
        if not hid or not bid:
            continue
        rows.append({
            "iHeroId": hid, "iBaseId": bid,
            "iLevel": int(h.get("iLevel") or 1),
            "iStarLevel": int(h.get("iStarLevel") or 1),
            "iPower": int(h.get("iPower") or 0),
            "iSquadId": 1, "iLordPosition": 0,
            "iAwakeningFlag": int(h.get("iAwakeningFlag") or 0),
            "iSkinId": int(h.get("iSkinId") or 0),
            "uiHeroShapeId": int(h.get("uiHeroShapeId") or 0),
            "bIsHiddenShape": 1 if h.get("bIsHiddenShape") else 0,
        })
    return rows[:5]


def _robot_profile(index=0):
    """Build a rank-scaled robot consistently for the lobby and battle scene."""
    import battle_attr
    import hero_power

    s = state()
    offset = ROBOT_SCORE_OFFSETS[int(index) % len(ROBOT_SCORE_OFFSETS)]
    score = max(INITIAL_SCORE, min(9999, int(s.get("score") or INITIAL_SCORE) + offset))
    rank = rank_id_for_score(score)
    hero_count = min(5, 2 + (rank - 1) // 3)
    level = 20 + (40 * (rank - 1) + 6) // 13
    desired_star = min(6, 3 + (rank - 1) // 3)
    desired_sublim = min(6, max(0, rank - 8))
    desired_awakenings = min(5, max(0, rank - 9))

    source = _hero_rows()
    if source:
        shift = int(index) % len(source)
        source = (source[shift:] + source[:shift])[:hero_count]
    owned_base_ids = {int(row["iBaseId"]) for row in source}
    visible, fights = [], []
    total_power = 0
    for slot, template in enumerate(source):
        base_id = int(template["iBaseId"])
        stars = battle_attr.valid_stars(base_id)
        if not stars:
            continue
        star = min(max(stars), max(min(stars), desired_star))
        sublim_levels = hero_cfg.adv_levels(base_id)
        sublim = min(desired_sublim, max(sublim_levels, default=0))
        awakening_count = min(desired_awakenings, hero_cfg.awakening_max(base_id))
        awakening = (1 << awakening_count) - 1
        skills = {}
        skill_ratio = 0.35 + 0.65 * (rank - 1) / 13.0
        for skill_id in hero_cfg.hero_skills(base_id):
            maximum = hero_cfg.skill_max_level(skill_id)
            if maximum:
                skills[int(skill_id)] = max(1, min(maximum, round(maximum * skill_ratio)))

        attrs = battle_attr.attrs_for(base_id, star, level, sublim=sublim)
        if not attrs:
            continue
        if sublim:
            battle_attr.apply_development_attrs(attrs, hero_cfg.adv_attrs(base_id, sublim))
        if awakening:
            battle_attr.apply_development_attrs(attrs, hero_cfg.awakening_attrs(base_id, awakening))
        for dead in (8, 13, 14, 15, 16, 17, 18, 19, 21, 22, 35, 37, 38, 40,
                     44, 45, 50, 51, 57):
            attrs.pop(dead, None)
        attrs = {int(key): int(value) for key, value in attrs.items()}
        bonus_skills = hero_cfg.battle_skills(
            base_id, sublim, awakening, owned_base_ids)
        power = hero_power.hero_power(
            base_id, star=star, level=level, sublim=sublim,
            awaken_flag=awakening, skill_lvs=skills)
        hero_id = ROBOT_HERO_ID_BASE + (int(index) % 5) * 10 + slot
        row = {
            "iHeroId": hero_id, "iBaseId": base_id,
            "iLevel": level, "iStarLevel": star,
            "iSublimLevel": sublim, "iAwakeningFlag": awakening,
            "iPower": int(power),
        }
        visible.append(row)
        fights.append({
            "iHeroId": hero_id, "iBaseId": base_id,
            "iLevel": level, "iStarLevel": star,
            "iSublimLevel": sublim, "iAwakeningFlag": awakening,
            "iSquadId": 1, "iLordPosition": 0, "iPower": int(power),
            "mAttr": attrs, "mSkillLevel": skills,
            "vSkills": [{"iID": skill_id, "iNum": skill_level}
                        for skill_id, skill_level in sorted(bonus_skills.items())],
            "iSkinId": 0, "uiHeroShapeId": 0, "bIsHiddenShape": 0,
        })
        total_power += int(power)

    return {
        "score": score, "rank": rank, "level": level,
        "heroes": visible, "fights": fights, "power": total_power,
    }


def _robot(uid, index=0):
    profile = _robot_profile(index)
    return {
        "stRole": {"iZoneId": 60059, "iUid": int(uid)},
        "sName": ROBOT_NAMES[int(index) % len(ROBOT_NAMES)],
        "iLevel": profile["level"], "iScore": profile["score"],
        "iFaceId": int(index) + 1, "iFaceFrameId": 0,
        "bRobot": 1, "vHeroData": profile["heroes"],
        "iPower": profile["power"],
        # This field is PVPRankResult, not a leaderboard position.
        "iRank": proto2.force0(0), "iRankId": profile["rank"],
        "iChallengedTimes": 0, "bPityRobot": 1,
    }


def opponents():
    s = state()
    seed = int(s.get("opponentSeed") or 0)
    return [_robot(ROBOT_UID_BASE + seed * 10 + i, i) for i in range(5)]


def opponent_map():
    """Map consumed by CmdStartChallengeInfo.mOpponentHeroFight."""
    s = state()
    uid = int(s.get("selectedOpponent") or ROBOT_UID_BASE)
    # 10604 expects CmdHeroFight, not BasicPvpHeroData.  The two structures
    # share several fields but use different tags for the skill/attribute
    # payload; sending the lobby rows here leaves the battle client with
    # incomplete opponent data and causes a generic client error on start.
    index = max(0, (uid - ROBOT_UID_BASE) % 10)
    profile = _robot_profile(index)
    return {uid: profile["fights"]}


def select_opponent(fields):
    """Persist the UID sent in 10603.vChooseOpponent."""
    for f in fields or []:
        if f.tag != 7 or f.typ != T_VEC:
            continue
        for row in (f.value[1] if isinstance(f.value, tuple) else []):
            if row.typ != T_SBEG:
                continue
            for sub in row.value:
                if sub.tag == 1:
                    try:
                        uid = int(sub.value)
                    except (TypeError, ValueError):
                        uid = 0
                    if uid >= ROBOT_UID_BASE:
                        state()["selectedOpponent"] = uid
                        return uid
    return int(state().get("selectedOpponent") or ROBOT_UID_BASE)


def push_opponents():
    return proto2.enc_wrap(20144, {"vOpponentData": opponents()})


def push_player(attack_cause=False):
    s = state()
    return proto2.enc_wrap(20147, {
        "iScore": int(s["score"]), "iRank": int(s["rank"]),
        "iLastSeasonResetTime": int(datetime.now(SHANGHAI).replace(
            day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()), "bIsSign": 1,
        "bSeasonReward": int(bool(s.get("seasonReward"))),
        "bNullPlayer": 0, "iChallengeNum": int(s["challengeNum"]),
        "iMaxRankId": rank_id_for_score(s["score"]), "iMaxSpecialId": 0,
        "bAttackCause": int(bool(attack_cause)),
        "bSafeRank": 1, "iListRankNum": 5, "iPrevSeasonRankNum": 0,
        "iWinContinueNum": 0, "iContinueWinScore": 0,
    })


def pushes(op, ctx):
    out = []
    if ctx.pop("arena_opponents", False):
        out.append((20144, push_opponents(), "BasicPvp opponent robots"))
    if ctx.pop("arena_player", False):
        out.append((20147, push_player(ctx.pop("arena_attack_result", False)),
                    "BasicPvp player data"))
        out.append((20148, proto2.enc_wrap(20148, {
            "iItemId": ARENA_TICKET,
            "iValue": proto2.force0(int(state()["challengeNum"])),
            "iRecoverTime": int(state()["ticketRecoverTime"]),
        }), "BasicPvp actual ticket balance"))
    if ctx.pop("arena_wallet", False):
        for iid in (15, 52):
            out.append((20055, proto2.enc_wrap(20055, {
                "iID": iid, "iNum": proto2.force0(gamedata.item_count(iid)),
            }), "BasicPvp currency balance"))
    if ctx.pop("arena_diamond", False):
        import builders
        out.append((20005, builders.push_diamond(
            gamedata.currency().get("diamond", 0)),
            "Push_SetDiamond(竞技场购票)"))
    if ctx.pop("arena_refresh", False):
        s = state()
        out.append((20150, proto2.enc_wrap(20150, {
            "iRefreshNum": int(s.get("refreshNum") or 0),
            "iLastFreeRefreshTime": int(time.time()),
        }), "BasicPvp refresh info"))
    if ctx.pop("arena_stage_update", False):
        out.append((20155, proto2.enc_wrap(20155, {
            "iStageId": int(state().get("defenceStage") or stage_for_today()),
            "iLastRefreshStageTime": int(time.time()),
            "iWeekIndex": mode_index(),
        }), "BasicPvp daily mode"))
    rewards = ctx.pop("arena_reward", None)
    if rewards:
        import builders
        out.extend(builders.reward_pushes(rewards))
        out.append((20218, proto2.enc_wrap(20218, {
            "vRewardItem": [{"iID": iid, "iNum": num} for iid, num in rewards],
            "uiScore": int(state()["score"]), "uiRank": int(state()["rank"]),
            "bUseBasicPvpDoubleFight": 0}), "BasicPvp battle reward"))
    if ctx.pop("arena_auto", False):
        import handlers
        sid = int((ctx.get("fight") or {}).get("stage") or stage_for_today())
        out.append((20275, proto2.enc_wrap(20275, {
            "vStageList": [handlers._stage_row(x) for x in replay_stages(sid)]}),
            "BasicPvp saved replay identifiers"))
    # The report releases the client's result playback gate.  All balances
    # and reward notifications must already be present when it is delivered.
    report = ctx.pop("arena_report", None)
    if report is not None:
        out.append((20145, proto2.enc_wrap(20145, {"stReportData": report}),
                    "BasicPvp completed battle report"))
    return out


def h_init(ctx):
    repair = repair_legacy_progress()
    if repair:
        ctx["arena_reward"] = repair
    gamedata.flush()
    ctx["arena_player"] = True
    ctx["arena_wallet"] = True
    ctx["arena_opponents"] = True
    return proto2.enc_wrap(21712, {"uiRankTopPlayerNum": 100}), "BasicPvp_Init_SC"


def h_signup(ctx):
    state()["signed"] = True
    gamedata.flush()
    ctx["arena_player"] = True
    ctx["arena_opponents"] = True
    return proto2.enc_wrap(21714, {}), "BasicPvp_SignUp_SC"


def h_opponents(ctx):
    ctx["arena_opponents"] = True
    return proto2.enc_wrap(21710, {}), "BasicPvp opponent data push"


def h_refresh(ctx):
    s = state()
    s["refreshNum"] = int(s.get("refreshNum") or 0) + 1
    s["opponentSeed"] = int(s.get("opponentSeed") or 0) + 1
    s["selectedOpponent"] = ROBOT_UID_BASE + int(s["opponentSeed"]) * 10
    gamedata.flush()
    ctx["arena_opponents"] = True
    ctx["arena_refresh"] = True
    return proto2.enc_wrap(21706, {}), "BasicPvp_RefreshOpponent_SC"


def h_commit(ctx):
    fields = _top(ctx)
    stage = _number(fields, 1, 6001001)
    state()["defenceStage"] = stage or stage_for_today()
    gamedata.flush()
    return proto2.enc_wrap(21702, {"iStageId": stage}), "BasicPvp_CommitEmbattle_SC"


def h_rank(ctx):
    s = state()
    row = {"iScore": int(s["score"]), "sName": "玩家", "iLevel": 1,
           "stRole": {"iZoneId": 60059, "iUid": 10001},
           "iScoreEx": int(s["score"]), "iRank": int(s["rank"])}
    return proto2.enc_wrap(21704, {"iStartIndex": 0, "iCount": 1,
                                   "vRankList": [row], "bReqLastSeason": 0}), "BasicPvp_RankList_SC"


def h_reports(ctx):
    return proto2.enc_wrap(21708, {
        "vReportData": state().get("reports") or []}), "BasicPvp_FightReport_SC"


def h_passive(ctx):
    s = state()
    uid = int(os.environ.get("WOR_ROLE_UID", "10001"))
    claimed = s.setdefault("claimedDefenceReports", [])
    coins = 0
    for report in s.get("reports") or []:
        identity = str(report.get("fight_uid") or report.get("sFileKey") or
                       (str(report.get("iTime")) + ":" + str([
                           p.get("stRole") for p in report.get("vPlayerData") or []])))
        if identity in claimed:
            continue
        for player in report.get("vPlayerData") or []:
            if (int((player.get("stRole") or {}).get("iUid") or 0) == uid
                    and not player.get("bAttack") and int(player.get("iRank") or 0) == 1):
                coins += battle_rewards(int(player.get("iScore") or INITIAL_SCORE),
                                        True, defence=True)[0][1]
                claimed.append(identity)
                break
    if coins:
        gamedata.add_item(15, coins)
        gamedata.flush()
        ctx["arena_wallet"] = True
    return proto2.enc_wrap(21716, {
        "vReward": [{"iID": 15, "iNum": coins}] if coins else []}), "BasicPvp passive reward"


def h_buy_ticket(ctx):
    n = max(1, min(99, _number(_top(ctx), 0, 1)))
    cost = n * 10
    if not gamedata.spend_item(4, cost):
        return proto2.enc_wrap(21718, {"vReward": []}), "BasicPvp ticket rejected (diamond shortage)"
    s = state(); s["challengeNum"] = int(s.get("challengeNum") or 0) + n
    gamedata.flush(); ctx["arena_player"] = True; ctx["arena_diamond"] = True
    return proto2.enc_wrap(21718, {"vReward": [{"iID": ARENA_TICKET, "iNum": n}]}), "BasicPvp ticket bought"


def h_season(ctx):
    return proto2.enc_wrap(21720, {"vReward": []}), "BasicPvp season reward"


def h_refresh_stage(ctx):
    s = state()
    s["dailyMode"] = mode_index()
    s["defenceStage"] = stage_for_today()
    gamedata.flush()
    ctx["arena_stage_update"] = True
    return proto2.enc_wrap(21722, {}), "BasicPvp_RefreshStageId_SC(%d %s)" % (
        s["defenceStage"], mode_name())


def h_hero_rank(ctx):
    return proto2.enc_wrap(21724, {"mChallengeTimes": {}}), "BasicPvp hero rank"


def h_opponent_score(ctx):
    uids = _player_uids(_top(ctx), 0)
    scores = {uid: int(_robot(uid, i % 5)["iScore"])
              for i, uid in enumerate(uids)}
    return proto2.enc_wrap(21726, {"mScore": scores}), "BasicPvp opponent score"


def h_defence(ctx):
    # Verified against the running client's Definition and converter:
    # map<defence stage id, vec<BasicPvpHeroData>> (NOT team id/positions).
    raw = bytearray(w_header(0, T_MAP) + w_varint(3))
    count = 0
    for rule in (1, 2, 3):
        stage = 6002130 + rule
        record = replay_record(stage)
        members = (gamedata.doc().get("teams") or {}).get(str(stage)) or []
        hero_ids = record.get("hero_ids") or [int(x[0]) for x in members if x]
        rows = gamedata.hero_fights(hero_ids)
        formation = {int(x[0]): x for x in members if x}
        for row in rows:
            member = formation.get(int(row["iHeroId"])) or [row["iHeroId"], 1, 0]
            row["iSquadId"], row["iLordPosition"] = int(member[1]), int(member[2])
        count += len(rows)
        raw += w_pos(0, stage) + w_header(0, T_VEC) + w_varint(len(rows))
        for row in rows:
            raw += w_sbeg(0) + proto2.enc_struct("BasicPvpHeroData", row) + w_send(0)
    body = proto2.enc_wrap(21728, {
        "mTeams": {"__raw": bytes(raw)},
        "mPracticeRuleStageId": {rule: 6002130 + rule for rule in (1, 2, 3)},
    })
    return body, "BasicPvp defence team(%d heroes)" % count


def finish(stage_id, score, fight_uid=0):
    s = state()
    repair_legacy_progress()
    receipt = str(int(fight_uid or 0))
    settled = s.setdefault("settledBattles", {})
    if fight_uid and receipt in settled:
        return settled[receipt]
    win = int(score or 0) > 0
    score_before = int(s["score"])
    rewards = battle_rewards(score_before, win)
    if int(s.get("challengeNum") or 0) > 0:
        s["challengeNum"] = int(s["challengeNum"]) - 1
    if win:
        s["score"] = int(s.get("score") or INITIAL_SCORE) + 10
    for iid, num in rewards:
        gamedata.add_item(iid, num)
    import questengine
    questengine.track("arena_result", 1, result=1 if win else 2)
    s["completedFights"] = int(s.get("completedFights") or 0) + 1
    report = battle_report(win, 10 if win else 0)
    report["rewards"] = rewards
    report["score_before"] = score_before
    report["fight_uid"] = int(fight_uid or 0)
    report["stage_id"] = int(stage_id)
    s["reports"] = [report] + (s.get("reports") or [])[:49]
    if fight_uid:
        settled[receipt] = report
        while len(settled) > 100:
            settled.pop(next(iter(settled)))
    gamedata.flush()
    return report


def battle_report(win, added_score):
    """Both participants, using post-battle scores and PVPRankResult values."""
    import state as save_state
    s = state()
    meta = save_state.get("meta") or {}
    uid = int(s.get("selectedOpponent") or ROBOT_UID_BASE)
    enemy = _robot(uid, max(0, (uid - ROBOT_UID_BASE) % 10))
    _, members = gamedata.team()
    hero_ids = {int(row[0]) for row in members if row}
    own_heroes = [h for h in gamedata.heroes() if int(h.get("iHeroId") or 0) in hero_ids]
    player = {
        "stRole": {"iZoneId": int(os.environ.get("WOR_ZONE_ID", "60059")),
                   "iUid": int(os.environ.get("WOR_ROLE_UID", "10001"))},
        "sName": meta.get("name") or "Player", "iLevel": int(meta.get("level") or 1),
        "iScore": int(s["score"]), "iAddScore": proto2.force0(added_score),
        "bAttack": 1, "iRank": 1 if win else 2,
        "iRankId": rank_id_for_score(s["score"]), "iFaceId": 1,
        "vHeroData": own_heroes,
    }
    opponent = {k: enemy[k] for k in (
        "stRole", "sName", "iLevel", "iScore", "iRankId", "iFaceId", "vHeroData")}
    opponent.update({"iRank": 2 if win else 1, "iAddScore": proto2.force0(0)})
    return {"vPlayerData": [player, opponent], "iTime": int(time.time())}


HANDLERS = {21701: h_commit, 21703: h_rank, 21705: h_refresh,
            21707: h_reports, 21709: h_opponents, 21711: h_init,
            21713: h_signup, 21715: h_passive, 21717: h_buy_ticket,
            21719: h_season, 21721: h_refresh_stage, 21723: h_hero_rank,
            21725: h_opponent_score, 21727: h_defence}


def is_arena_context(stage_id):
    return is_stage(stage_id)


if __name__ == "__main__":
    print("BasicPvp robots:", len(opponents()), "stage", is_stage(6001001))
