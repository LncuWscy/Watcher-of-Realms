"""Honor records backed by successful settlements, never by the current team."""
import copy
import functools
import os

import cfg469
import gamedata
import hero_cfg
import stage_alias


def store():
    return gamedata.doc().setdefault('profile', {}).setdefault('bestRecords', {})


def team_snapshot(members):
    result = []
    for member in members or []:
        if isinstance(member, dict):
            row = dict(member)
        else:
            row = dict(zip(('iHeroId', 'iSquadId', 'iLordPosition'), member))
        hid = int(row.get('iHeroId') or 0)
        hero = gamedata.hero(hid) or {}
        base = int(row.get('iHeroBaseId') or row.get('iBaseId') or hero.get('iBaseId') or 0)
        if not hid or not base:
            continue
        result.append({
            'iHeroId': hid, 'iHeroBaseId': base,
            'iSquadId': int(row.get('iSquadId') or 1),
            'iLordPosition': int(row.get('iLordPosition') or 0),
            **{key: row.get(key, hero.get(key, 0)) for key in (
                'iSublimLevel', 'iSkinId', 'uiHeroShapeId', 'bIsHiddenShape')},
        })
    return result


def save(stage_id, score, members=(), finish_time=0, extra=0, boss=0,
         damage=0, source='settlement', fight_uid=0):
    sid = int(stage_id)
    if int(score) <= 0 or not cfg469.stage(sid):
        return False
    row = {'iStageId': sid, 'iScore': int(score),
           'iFinishTotalTime': max(0, int(finish_time)),
           'iExtraValue': max(0, int(extra)), 'iBossProgress': int(boss),
           'vFightHero': team_snapshot(members), '_damage': int(damage), '_source': source,
           '_fight_uid': int(fight_uid)}
    old = store().get(str(sid))
    def quality(value):
        primary = int(value.get('_damage') or 0) if boss else int(value.get('iScore') or 0)
        return (primary, int(value.get('_damage') or 0),
                int(value.get('iExtraValue') or 0),
                -int(value.get('iFinishTotalTime') or 2**31))
    if old and quality(old) > quality(row):
        return False
    if old and quality(old) == quality(row):
        # A later replay with the same result must not replace a saved best team.
        if old.get('vFightHero') or not row['vFightHero']:
            return False
    store()[str(sid)] = row
    return True


def record_clear(ctx, stage_id, score):
    if int(score) <= 0:
        return
    from sdp import T_SBEG, T_POS, parse_struct
    fields, _ = parse_struct(ctx.get('cs') or b'')
    if len(fields) == 1 and fields[0].typ == T_SBEG:
        fields = fields[0].value
    payload = next((f.value for f in fields if f.tag == 1 and f.typ == T_SBEG), [])
    finish_time = next((int(f.value) for f in payload if f.tag == 10 and f.typ == T_POS), 0)
    fight = ctx.get('fight') or {}
    members = fight.get('honor_team')
    if members is None and fight.get('auto'):
        members = gamedata.auto_challenge_record(stage_id).get('fight_heroes') or []
    if members is None and int(fight.get('stage') or 0) == int(stage_id):
        ids = {int(h) for h in fight.get('heroes') or []}
        members = [m for m in gamedata.team()[1] if m and int(m[0]) in ids]
    previous_score = int(gamedata.doc().get('stages', {}).get(str(stage_id)) or 0)
    if str(stage_id) not in store() and previous_score > int(score):
        save(stage_id, previous_score, source='saved-clear')
    import tower_climb
    fight_uid = next((int(f.value) for f in payload if f.tag == 8 and f.typ == T_POS), 0)
    save(stage_id, score, members or [], finish_time,
         extra=tower_climb.level_of_stage(stage_id), fight_uid=fight_uid or int(fight.get('uid') or 0))


def arena_original_stages(autos, reports):
    """Separate a real battle from tier/defence copies of its auto replay."""
    import basic_pvp
    groups = {}
    for sid, replay in autos.items():
        if basic_pvp.is_stage(sid) and replay.get('fight_uid'):
            groups.setdefault(int(replay['fight_uid']), []).append(int(sid))
    by_fight = {int(row['fight_uid']): row for row in reports if row.get('fight_uid')}
    result = {}
    for fight_uid, stages in groups.items():
        report = by_fight.get(fight_uid) or {}
        sources = {int(autos[str(sid)].get('stage_id') or 0) for sid in stages} - {0}
        if report.get('stage_id'):
            sources.add(int(report['stage_id']))
        if len(sources) == 1:
            original = next(iter(sources))
            if original in stages:
                result[fight_uid] = original
        elif len(stages) == 1:
            result[fight_uid] = stages[0]
        elif not sources and report:
            # Legacy local battles used the entering score's fixed tier stage.
            before = report.get('score_before')
            if before is None:
                uid = int(os.environ.get('WOR_ROLE_UID', '10001'))
                player = next((p for p in report.get('vPlayerData') or []
                    if int((p.get('stRole') or {}).get('iUid') or 0) == uid
                    and p.get('bAttack') and int(p.get('iRank') or 0) == 1), {})
                if player.get('iScore'):
                    before = int(player['iScore']) - 10
            if before is not None:
                prefix = basic_pvp._tier_stage_prefix(basic_pvp.rank_id_for_score(before))
                candidates = [sid for sid in stages if prefix + 1 <= sid <= prefix + 3]
                if len(candidates) == 1:
                    result[fight_uid] = candidates[0]
    return result


def recover():
    """Recover only data with persisted clear/win/settlement evidence."""
    data = gamedata.doc()
    changed = False
    autos = data.get('auto_challenge') or {}
    for sid, score in data.get('stages', {}).items():
        old = store().get(str(sid))
        if int(score) <= 0 or not cfg469.stage(int(sid)):
            continue
        if old and int(old.get('iScore') or 0) >= int(score):
            continue
        replay = autos.get(str(sid)) or {}
        if not replay:
            for candidate in stage_alias.read_candidates(int(sid)):
                replay = autos.get(str(candidate)) or {}
                if replay:
                    break
        changed |= save(sid, score, [] if old else replay.get('fight_heroes') or [], source='saved-clear')

    # Tower records use a dedicated layer field, not stage stars or the id.
    import tower_climb
    for sid, row in store().items():
        level = tower_climb.level_of_stage(int(sid))
        if level and int(row.get('iExtraValue') or 0) != level:
            row['iExtraValue'] = level
            changed = True

    arena = data.get('basicPvp') or {}
    originals = arena_original_stages(autos, arena.get('reports') or [])
    for sid, row in list(store().items()):
        replay = autos.get(sid) or {}
        original = originals.get(int(replay.get('fight_uid') or 0))
        if row.get('_source') == 'saved-arena-win' and original and int(sid) != original:
            # Repair only honor entries previously inferred from replay copies.
            # Inventory, stage progress and the replay copies themselves stay intact.
            del store()[sid]
            changed = True
    uid = int(os.environ.get('WOR_ROLE_UID', '10001'))
    wins = set()
    legacy_wins = []
    max_rank = 0
    import basic_pvp
    for report in arena.get('reports') or []:
        for player in report.get('vPlayerData') or []:
            if int((player.get('stRole') or {}).get('iUid') or 0) != uid:
                continue
            max_rank = max(max_rank, int(player.get('iRankId') or 0))
            if player.get('bAttack') and int(player.get('iRank') or 0) == 1:
                wins.add(int(report.get('fight_uid') or 0))
                if not report.get('fight_uid'):
                    legacy_wins.append((int(report.get('iTime') or 0),
                        {int(h.get('iHeroId') or 0) for h in player.get('vHeroData') or []}))
    for sid, replay in autos.items():
        if not basic_pvp.is_stage(sid):
            continue
        fight_uid = int(replay.get('fight_uid') or 0)
        if originals.get(fight_uid) != int(sid):
            continue
        matched = int(replay.get('fight_uid') or -1) in wins
        # Older reports omitted the fight uid. Require one nearby winning
        # report with exactly the same heroes; timestamps alone are not proof.
        heroes = {int(h) for h in replay.get('hero_ids') or []}
        candidates = [t for t, ids in legacy_wins if heroes and heroes == ids
                      and t and abs(int(replay.get('updated_at') or 0) - t) <= 30]
        if matched or len(candidates) == 1:
            changed |= save(sid, 1, replay.get('fight_heroes') or [],
                            source='saved-arena-win', fight_uid=fight_uid)
    if arena:
        max_rank = max(max_rank, basic_pvp.rank_id_for_score(arena.get('score', 900)))
    profile = data.setdefault('profile', {})
    if max_rank > int(profile.get('arenaMaxRankId') or 0):
        profile['arenaMaxRankId'] = max_rank
        changed = True

    union = (data.get('meta500') or {}).get('union') or {}
    import union_battle
    for fight_uid, battle in (union.get('pendingBattles') or {}).items():
        if (not battle.get('settled') or battle.get('trial')
                or int(battle.get('uid') or uid) != uid
                or int(battle.get('guildId') or 0) != int(union.get('id') or 0)
                or int(battle.get('damage') or 0) <= 0):
            continue
        sid = int(battle.get('stage') or 0)
        if sid not in union_battle.stages():
            continue
        replay = autos.get(str(sid)) or {}
        members = replay.get('fight_heroes') if int(replay.get('fight_uid') or 0) == int(fight_uid) else []
        damage = int(battle['damage'])
        changed |= save(sid, max(1, int(battle.get('score') or 0)), members,
                        extra=union_battle.dragon_blood(damage),
                        boss=battle['bossId'], damage=damage, source='saved-dragon-settlement')
    if changed:
        gamedata.flush()


@functools.lru_cache(maxsize=1)
def _chapter_types():
    return {int(row['m_ChapterId']): int(row['m_ChapterTypeId'])
            for row in hero_cfg._rows('Chapter')}


@functools.lru_cache(maxsize=1)
def _experience_stages():
    import union_cfg
    return {int(sid) for row in union_cfg.dicts('RaidSubEntry')
            if int(row['m_RaidSubID']) in (301, 302)
            for sid in row.get('m_RelationStageID') or []}


@functools.lru_cache(maxsize=None)
def _secret_order(chapter):
    import equip_secret
    return {sid: index for index, sid in enumerate(
        equip_secret._topo(equip_secret._stages_of_chapter(chapter)))}


def display_order(row):
    sid = int(row['iStageId'])
    chapter = int((cfg469.stage(sid) or {}).get('m_ChapterId') or 0)
    kind = _chapter_types().get(chapter)
    # Native resource/equipment/EXP panels overwrite each slot while walking
    # the list. Campaign/tower panels instead take the first record.
    if kind in (20, 30) or sid in _experience_stages():
        order = _secret_order(chapter).get(sid, sid) if chapter in (3011, 3012, 3013) else sid
        return (0, chapter, order)
    return (1, 0, -sid)


def response():
    recover()
    rows = [copy.deepcopy(row) for row in sorted(store().values(), key=display_order)]
    data = gamedata.doc()
    return {'vRecord': rows,
            'iBasicPVPScore': int((data.get('basicPvp') or {}).get('score') or 0),
            'iBasicPVPMaxRankId': int(data['profile'].get('arenaMaxRankId') or 0)}
