"""Native pirate invasion (chapter type 216), isolated from other event calendars."""
import copy
from functools import lru_cache
import json
from pathlib import Path
import time

import actserv
import cfg469
import gamedata as G
import proto2 as P
import questcfg
import shop_official as cache
from sdp import T_MAP, T_POS, T_SBEG, T_STR, T_VEC

HERE = Path(__file__).resolve().parent
CONFIG = json.loads((HERE / 'pirate_activity_config.json').read_text())
DEFS = json.loads((HERE / 'pirate_activity_defs.json').read_text())
AID = 2610261019
TYPE = 77
SHELF = 3019
KEY = 'pirate_invasion'
QUESTS = tuple(CONFIG['common']['vQuestIds'])
STAGES = tuple(range(9051001, 9051007)) + tuple(range(9052001, 9052004))


def register():
    P.ST().update({k: v for k, v in DEFS.items()
                   if k.startswith(('ActCommonCfgStage', 'ActClient', 'CmdActStage',
                                    'Cmd_Act_Stage', 'CmdDecryption'))})
    for name, fields in DEFS.items():
        if name.startswith('Cmd_Act_Stage_'):
            for spec in P._doc['sc'].values():
                if spec.get('name') == name:
                    spec['fields'] = fields
    for field in P.struct_fields('CmdQuestInfo'):
        if field['name'] in ('vecCurrStep', 'vecMiscData'):
            field['tc'] = 'vec:8'


def active(now=None):
    now = int(time.time() if now is None else now)
    return bool(CONFIG['enabled'] and CONFIG['begin'] <= now < CONFIG['end'])


def token(now=None):
    return (CONFIG['begin'], CONFIG['end'], active(now))


def state():
    return G.doc().setdefault(KEY, {'selected': {}, 'scores': {}, 'claimed_scores': {},
        'claimed_quests': [], 'wins': 0, 'purchases': 0, 'summons': 0,
        'data': {}, 'reminders': [], 'battles': {}})


def _sync_summons_from_history(s=None):
    if not active():
        return False
    s = state() if s is None else s
    try:
        import gacha
        history = gacha.state().get('history') or []
    except Exception:  # noqa: BLE001
        return False
    total = 0
    for row in history:
        try:
            timestamp = int(row.get('t') or 0)
            count = max(0, int(row.get('count') or 0))
        except (AttributeError, TypeError, ValueError):
            continue
        if CONFIG['begin'] <= timestamp < CONFIG['end']:
            total += count
    previous = max(0, int(s.get('summons') or 0))
    if total <= previous:
        return False
    s['summons'] = total
    G.flush()
    return True


def top(ctx):
    return cache._top(ctx.get('cs') or b'\x70\x80')


def number(fields, tag, default=0):
    return cache._num(fields, tag, default)


def vector(fields, tag):
    return [int(f.value) for f in cache._container(fields, tag, T_VEC) if f.typ == T_POS]


def _decode_value(f, tc):
    if tc and tc.startswith('T:'):
        return decode(f.value, P.struct_fields(tc[2:]))
    if tc and tc in P.ST():
        return decode(f.value, P.struct_fields(tc))
    if tc and tc.startswith('vec:'):
        return [_decode_value(v, tc[4:]) for v in f.value[1]]
    if tc and tc.startswith('map:'):
        kt, vt = tc[4:].split(',', 1)
        items = f.value[1]
        return {_decode_value(k, kt): _decode_value(v, vt)
                for k, v in zip(items[::2], items[1::2])}
    return bytes(f.value) if f.typ == T_STR else f.value


def decode(fields, specs):
    specs = {f['tag']: f for f in specs}
    result = {}
    for f in fields:
        spec = specs.get(f.tag)
        if spec:
            result[spec['name']] = _decode_value(f, spec['tc'])
        else:
            raise ValueError('Unknown native wire tag %s' % f.tag)
    return result


def activity_record():
    register()
    record = copy.deepcopy(CONFIG['record'])
    common = copy.deepcopy(CONFIG['common'])
    common['iRecycleEndTime'] = CONFIG['end'] + 86400
    record.update(iBeginTime=CONFIG['begin'], iEndTime=CONFIG['end'],
        iShowTimeBegin=CONFIG['begin'], iShowTimeEnd=CONFIG['end'],
        iRegDayBegin=0, iRegDayEnd=0, iMinLevel=1, iMaxLevel=999,
        iShowActivityControl=1, bShowInList=1, bShowTimer=1, bIsTop=1,
        iActivityPriority=130,
        sCommParamSdp=actserv.blob('ActCommonCfgStage', common),
        sClientParamSdp=actserv.blob('ActClientCfgStage', CONFIG['client']),
        sStatusDataSdp=activity_status()['sStatusDataSdp'])
    return record


def activity_status():
    register()
    s = state()
    _sync_summons_from_history(s)
    status = {'vStageMaxDamage': [{'iStageId': sid,
        'iMaxDamage': s['scores'].get(str(sid), 0),
        'iHistoryMaxDamage': s['scores'].get(str(sid), 0),
        'iDamageReward': s['claimed_scores'].get(str(sid), 0)} for sid in STAGES[-3:]],
        'vStageSelectDifficulty': [{'uiStageId': int(sid), 'vDifficultyId': ids}
                                 for sid, ids in s['selected'].items()],
        'mData': s['data'], 'vShopRemind': s['reminders']}
    return dict(iActivityId=AID, iActivityType=TYPE,
                sStatusDataSdp=actserv.blob('CmdActStage_Status', status))


@lru_cache(None)
def difficulty():
    import union_cfg
    return {int(r['m_Id']): r for r in union_cfg.dicts('Difficulty')}


def validate_selection(sid, ids):
    cfg = CONFIG['common']['mStageChooseBuff'].get(str(sid))
    if not cfg or len(ids) > cfg['uiMaxDifficultyNum'] or len(ids) != len(set(ids)):
        raise ValueError('Invalid difficulty count or stage')
    allowed = {x['iID'] for x in cfg['vDifficultyIdPool']}
    groups = []
    for entry in ids:
        if entry not in allowed or entry not in difficulty():
            raise ValueError('Difficulty entry is not in this stage pool')
        group = int(difficulty()[entry].get('m_TeamID') or 0)
        if group and group in groups:
            raise ValueError('Difficulty entries in one group are mutually exclusive')
        groups.append(group)


def challenge_score(sid, ids):
    validate_selection(sid, ids)
    cfg = CONFIG['common']['mStageChooseBuff'][str(sid)]
    rates = {x['iID']: x['iNum'] for x in cfg['vDifficultyIdPool']}
    base = cfg['uiBaseMaxScore']
    return base + base * sum(rates[x] for x in ids) // 100


def story_heroes(stage):
    import battle_attr
    import hero_cfg
    import hero_power
    values = [int(x) for x in stage['m_StageHero'].split()]
    if len(values) % 3:
        raise ValueError('Invalid native story loan roster')
    fights = []
    for base, level, star in zip(values[::3], values[1::3], values[2::3]):
        # Native story rules use fully promoted heroes without owned equipment,
        # artifacts or awakening. These base-ID loans never enter the inventory.
        sublim = 6
        attrs = battle_attr.attrs_for(base, star=star, level=level, sublim=sublim)
        battle_attr.apply_development_attrs(attrs, hero_cfg.adv_attrs(base, sublim))
        levels = {skill: hero_cfg.skill_max_level(skill) for skill in hero_cfg.hero_skills(base)}
        skills = hero_cfg.battle_skills(base, sublim, 0)
        fights.append(dict(iHeroId=base, iBaseId=base, iLevel=level,
            iStarLevel=star, iSublimLevel=sublim, mAttr=attrs, mSkillLevel=levels,
            vSkills=[{'iID': i, 'iNum': n} for i, n in skills.items()],
            iPower=hero_power.hero_power(base, star=star, level=level,
                sublim=sublim, awaken_flag=0, skill_lvs=levels)))
    formation = [tuple(int(x) for x in part.split(','))
                 for part in stage['m_StageHeroPosition'].strip(';').split(';')]
    return fights, formation


def _reject(ctx, op, reason):
    ctx['response_code'] = 1
    return P.enc_wrap(op, {}), 'Pirate_Rejected: ' + reason


def _require(ctx):
    if number(top(ctx), 0) != AID or not active():
        raise ValueError('Wrong or expired pirate activity')


def _changed(ctx):
    ctx['pirate_changed'] = True


def h_select(ctx):
    with G._lock:
        try:
            _require(ctx)
            fields = cache._struct_value(cache._field(top(ctx), 1))
            sid, ids = number(fields, 0), vector(fields, 1)
            validate_selection(sid, ids)
        except ValueError as exc:
            return _reject(ctx, 53083, str(exc))
        values = {'uiActivityId': AID,
                  'stStageSelectDifficulty': {'uiStageId': sid, 'vDifficultyId': ids}}
        result = P.enc_wrap(53083, values)
        state()['selected'][str(sid)] = ids
        G.flush()
        _changed(ctx)
        return result, 'Pirate_SelectDifficulty'


def h_client_data(ctx):
    with G._lock:
        try:
            _require(ctx)
            data = decode(top(ctx), DEFS['Cmd_Act_Stage_SaveClientData_CS']).get('mData', {})
            if len(data) > 64 or any(len(k) > 128 or len(v) > 4096 for k, v in data.items()):
                raise ValueError('Oversized activity client data')
            # JSON persistence is textual; protocol decode keeps bytes elsewhere.
            decoded = {k.decode('utf-8'): v.decode('utf-8') for k, v in data.items()}
        except (ValueError, UnicodeDecodeError) as exc:
            return _reject(ctx, 53076, str(exc))
        state()['data'].update(decoded)
        G.flush()
        _changed(ctx)
        return P.enc_wrap(53076, {}), 'Pirate_SaveClientData'


def h_remind(ctx):
    with G._lock:
        try:
            _require(ctx)
            ids = vector(top(ctx), 1)
            if len(ids) > 32 or any(x not in product_ids() for x in ids):
                raise ValueError('Invalid shop reminder')
        except ValueError as exc:
            return _reject(ctx, 53056, str(exc))
        state()['reminders'] = ids
        G.flush()
        _changed(ctx)
        return P.enc_wrap(53056, {}), 'Pirate_ShopReminders'


def h_score_reward(ctx):
    with G._lock:
        try:
            _require(ctx)
            sid = number(top(ctx), 1)
            cfg = CONFIG['common']['mStageDamageRewardConfig'].get(str(sid))
            if not cfg:
                raise ValueError('Invalid challenge stage')
            s = state()
            score = s['scores'].get(str(sid), 0)
            old = s['claimed_scores'].get(str(sid), 0)
            tiers = cfg['stRewardConfig']['mGroupRewardConfig']
            eligible = sorted(int(t) for t in tiers if old < int(t) <= score)
            if not eligible:
                raise ValueError('No unclaimed score reward')
        except ValueError as exc:
            return _reject(ctx, 53060, str(exc))
        rewards = [r for tier in eligible for r in tiers[str(tier)]['vReward']]
        # Commit the watermark before the reward helper flushes the same document.
        s['claimed_scores'][str(sid)] = eligible[-1]
        import event_activity
        event_activity._grant(ctx, [(r['iID'], r['iNum']) for r in rewards])
        _changed(ctx)
        return P.enc_wrap(53060, {}), 'Pirate_ScoreReward'


def quest_rows():
    if not active():
        return []
    s = state()
    _sync_summons_from_history(s)
    rows = []
    for qid in QUESTS:
        cond, params = questcfg.parse_cond_text(questcfg.quest(qid)['m_QuestComplete'])[0]
        target = int(params[-1]) if len(params) > 1 else 1
        if cond == 103:
            progress = int(G.stage_score(params[0]) > 0)
        elif cond == 16800:
            progress = s['wins']
        elif cond == 35200:
            progress = max(s['scores'].values(), default=0)
        elif cond == 21800:
            progress = s['summons']
        elif cond == 22100:
            progress = s['purchases']
        elif cond == 31100:
            progress = len(s['claimed_quests'])
        else:
            raise ValueError('Unsupported pirate quest condition %s' % cond)
        rows.append({'iId': qid, 'iState': 3 if qid in s['claimed_quests'] else
                     (2 if progress >= target else 1), 'iCurrStep': min(target, progress),
                     'vecCurrStep': [min(target, progress)]})
    return rows


def quest_states():
    return [{'qid': r['iId'], 'state': r['iState'], 'cur': r['iCurrStep'],
             'steps': r['vecCurrStep']} for r in quest_rows()]


def claim_quest(ctx, qid):
    with G._lock:
        fields = top(ctx)
        row = next((r for r in quest_rows() if r['iId'] == qid), None)
        if number(fields, 1) != AID or not row or row['iState'] != 2:
            return _reject(ctx, 10504, 'Quest is inactive, incomplete, claimed or wrong activity')
        rewards = questcfg.parse_reward_text(questcfg.quest(qid)['m_QuestRewards'])
        state()['claimed_quests'].append(qid)
        import event_activity
        got = event_activity._grant(ctx, [(r[0], r[1]) for r in rewards])
        _changed(ctx)
        return P.enc_wrap(10504, {'iQuestId': qid, 'iActivityId': AID, 'vReward': got}), 'Pirate_QuestReward'


@lru_cache(None)
def _products():
    import union_cfg
    rows = []
    for r in union_cfg.dicts('Shop'):
        if r['m_ShelfId'] != SHELF or not r['m_PutOnShelf']:
            continue
        cost = str(r['m_PriceIdAndNum']).split()
        if len(cost) != 2 or int(cost[0]) not in (3162, 3163) or int(cost[1]) <= 0:
            raise ValueError('Invalid pirate commodity price')
        rows.append(dict(productId=r['m_ProductId'], shelfId=SHELF,
            index=r['m_ProductIndex'], itemId=r['m_ItemId'], num=r['m_ItemNum'],
            itemNum=r['m_ItemNum'], priceItemId=int(cost[0]), priceNum=int(cost[1]),
            prices=[(int(cost[0]), int(cost[1]), 0)],
            rewards=[(r['m_ItemId'], r['m_ItemNum'], 0)],
            limitType=r['m_limitType'], limitNum=r['m_limitNum'],
            preProduct=r.get('m_PreProduct', 0), payment='asset',
            period='event', pirateEvent=True,
            name=cfg469.item_name(r['m_ItemId']),
            icon=cfg469.item_res(r['m_ItemId']),
            soldOutStatus=r.get('m_SoldOutStatus', 2),
            buyMinLevel=r.get('m_BuyMinLevel', 1),
            buyMaxLevel=r.get('m_BuyMaxLevel', 100),
            showMinLevel=r.get('m_ShowMinLevel', 1),
            showMaxLevel=r.get('m_ShowMaxLevel', 100)))
    return rows


def products(now=None):
    return copy.deepcopy(_products()) if active(now) else []


def product_ids():
    return {r['productId'] for r in _products()}


def pushes(op, ctx):
    with G._lock:
        summon = ctx.get('lottery') or {}
        if op == 10701 and active() and summon.get('ok') and not summon.get('unpaid'):
            seen = ctx.setdefault('pirate_summon_seen', [])
            key = int(ctx.get('seq') or 0)
            if key not in seen:
                seen.append(key)
                del seen[:-64]
                state()['summons'] += max(0, int(summon.get('count') or 0))
                G.flush()
                _changed(ctx)
        if not ctx.pop('pirate_changed', False):
            return []
        status = activity_status()
        import builders
        return [(20019, P.enc_wrap(20019, {'iActivityId': AID,
                    'sStatusDataSdp': status['sStatusDataSdp'], 'iPushVersion': 1}), 'Pirate_Status'),
                (20140, builders.push_set_quest_list(quest_rows()), 'Pirate_Quests')]


def install(handlers):
    register()
    handlers.update({53055: h_remind, 53059: h_score_reward,
                     53075: h_client_data, 53082: h_select})
    for op, key in ((53053, 'vRankList'), (53061, 'vRankList'),
                    (53067, 'mFightReport'), (53080, 'vRankList')):
        def rank(ctx, op=op, key=key):
            try:
                _require(ctx)
            except ValueError as exc:
                return _reject(ctx, op+1, str(exc))
            return P.enc_wrap(op+1, {key: {} if key == 'mFightReport' else []}), 'Pirate_Rank'
        handlers[op] = rank
    original_start, original_finish = handlers[10603], handlers[10605]
    original_take, original_buy = handlers[10503], handlers[11755]

    def start(ctx):
        fields = top(ctx)
        sid = number(fields, 0)
        if sid not in STAGES:
            return original_start(ctx)
        with G._lock:
            stage = cfg469.stage(sid)
            previous = int(stage.get('m_PreStageId') or (1004001 if sid < 9052000 else 9051006))
            if not active() or G.stage_score(previous) <= 0 or number(fields, 11) or number(fields, 6) or number(fields, 4):
                return _reject(ctx, 10604, 'Activity locked or unsupported battle mode')
            entries = state()['selected'].get(str(sid), []) if sid >= 9052000 else []
            if sid >= 9052000:
                validate_selection(sid, entries)
            result = original_start(ctx)
            if ctx.get('response_code') or not ctx.get('fight') or ctx['fight'].get('stage') != sid:
                return result
            values = decode(cache._top(result[0]), P.sc_spec(10604)['fields'])
            info = values['stInfo']
            info.update(iActivityId=AID, vDifficultyEntryId=entries)
            if sid < 9052000 and int(stage.get('m_RestrictHeros') or 0) == 1:
                import handlers
                import union_state
                import best_records
                fights, formation = story_heroes(stage)
                lord, levels = handlers._apply_team_battle_context(fights, formation, union_state.my_uid())
                team = int(stage['m_ChapterId'])
                info.update(vHeroFight=fights, iTeamId=team,
                    mmLordSkill=lord, mmLordSkillLevel=levels,
                    iTeamPower=sum(f['iPower'] for f in fights))
                values.update(iChapterTeamId=team, iDeployNum=len(fights))
                ctx['fight']['heroes'] = [f['iHeroId'] for f in fights]
                ctx['fight']['team_id'] = team
                ctx['fight']['team_members'] = [list(member) for member in formation]
                ctx['fight']['honor_team'] = best_records.team_snapshot(fights)
            import handlers
            ctx['fight']['battle_snapshot'] = handlers._capture_replay_battle(info)
            body = P.enc_wrap(10604, values)
            uid = int(info['iFightUid'])
            battles = state()['battles']
            battles[str(uid)] = dict(stage=sid, entries=list(entries), settled=False)
            while len(battles) > 32:
                battles.pop(next(iter(battles)))
            G.flush()
            return body, 'Pirate_Start'

    def finish(ctx):
        fields = top(ctx)
        nested = cache._struct_value(cache._field(fields, 1))
        sid = number(nested, 0)
        if sid not in STAGES:
            return original_finish(ctx)
        with G._lock:
            uid = number(nested, 8)
            battle = state()['battles'].get(str(uid))
            score = number(nested, 1)
            if not battle or battle['stage'] != sid or score not in (0,1,2,3) or number(fields, 2) or number(nested, 16):
                return _reject(ctx, 10606, 'No matching pirate battle reservation')
            if battle['settled']:
                return bytes.fromhex(battle['response']), 'Pirate_FinishReplay'
            result = original_finish(ctx)
            if ctx.get('response_code'):
                return result
            battle['settled'] = True
            battle['response'] = result[0].hex()
            if score and sid >= 9052000:
                s = state()
                s['wins'] += 1
                points = challenge_score(sid, battle['entries'])
                s['scores'][str(sid)] = max(points, s['scores'].get(str(sid), 0))
            G.flush()
            _changed(ctx)
            return result

    def take(ctx):
        qid = number(top(ctx), 0)
        return claim_quest(ctx, qid) if qid in QUESTS else original_take(ctx)

    def buy(ctx):
        fields = top(ctx)
        pid = number(fields, 0)
        if pid not in product_ids():
            return original_buy(ctx)
        with G._lock:
            if not active() or number(fields, 3) != AID:
                return _reject(ctx, 11756, 'Wrong or expired pirate shop')
            receipts = ctx.setdefault('pirate_shop_receipts', {})
            receipt = (int(ctx.get('seq') or 0), ctx['cs'])
            if receipt[0] and receipt in receipts:
                return receipts[receipt]
            import shop_sys
            before = shop_sys.bought(pid)
            result = original_buy(ctx)
            delta = shop_sys.bought(pid) - before
            if delta > 0:
                state()['purchases'] += delta
                G.flush()
                _changed(ctx)
                if receipt[0]:
                    receipts[receipt] = result
                    while len(receipts) > 64:
                        receipts.pop(next(iter(receipts)))
            return result

    handlers.update({10603: start, 10605: finish, 10503: take, 11755: buy})


register()
