"""Equipment workshop RPCs, native costs and durable accept/discard previews.

Client tables omit backend loot probabilities. Forge/identify use an explicit
local policy; see _docs/equipment-repair-20261111/README.md, not official odds.
"""
import copy
from contextlib import contextmanager
from functools import lru_cache
import random

import equip_cfg as C
import equip_proto as P
import equip_rank
import equip_store as S
import equip_sys as E
import gamedata as G
import union_cfg

_rng = random.Random()
KEY = 'equip_workshop'
CHANGE_FIELDS = ('iItemId', 'iStarLvl', 'iLevel', 'iIntensifyExp',
                 'iMasterPoolId', 'vMasterAttrList', 'vViceAttrList',
                 'iVaryEffectId', 'iExclusiveEffectId', 'iExtraMasterAttrValue',
                 'iReforgeOneAttrId', 'uiViceChangeAttrId')


def _handlers():
    import equip_handlers
    return equip_handlers


@contextmanager
def transaction(ctx):
    # No store mutator that flushes is called before the complete operation exists.
    import union_service
    # Match daily mail and guild transactions: guild lock before player lock.
    # Enhancement quest updates re-enter the guild lock while holding this one.
    with union_service.LOCK, G._lock:
        document = G.doc()
        snapshot = G.state.transaction_snapshot('player', document)
        context = copy.deepcopy(ctx)
        try:
            yield
            G.flush()
        except Exception:
            if document != snapshot:
                document.clear()
                document.update(copy.deepcopy(snapshot))
            ctx.clear()
            ctx.update(context)
            raise


def _run(ctx, op, action):
    try:
        with transaction(ctx):
            body = action()
        return body, 'Equip_Workshop_SC(%d)' % op
    except Exception as exc:
        ctx['response_code'] = 1
        # ★ 拒绝时不能回空包。
        #   宝石预览/异化的 SC（21002/21004/21006/21012…）第一个字段是
        #   uiEquipUid —— 客户端拿它跟当前打开的界面配对。回 70 80 的话
        #   uid 缺失，弹窗关不掉、界面一直转圈（客户报的「用异化宝石卡死」）。
        #   这里把请求里带的 uid 原样回显，配 rspcode=1 让客户端走失败分支。
        try:
            uid = _arg(ctx, 0)
        except Exception:                                   # noqa: BLE001
            uid = 0
        if uid:
            return (_scalar(op, uiEquipUid=uid),
                    'Equip_Workshop denied(%d): %s' % (op, exc))
        return P.sc_empty(op), 'Equip_Workshop denied(%d): %s' % (op, exc)


def _args(ctx):
    return P._top(ctx.get('cs') or b'')


def _arg(ctx, tag=0, default=0):
    return P._int(_args(ctx), tag, default)


def _scalar(op, **values):
    return P.sc_scalar(op, **{k: P.proto2.force0(v) if v == 0 else v
                              for k, v in values.items()})


def _pay(ctx, costs):
    if not _handlers()._pay_items(costs, ctx)[0]:
        raise ValueError('insufficient materials or gold')


def pending():
    return (G.doc().get(KEY) or {}).get('pending') or {}


def pending_uid():
    return int(pending().get('uid') or 0)


def _available():
    if pending():
        raise ValueError('accept or discard the previous workshop result first')


def _equip(uid):
    equip = S.by_uid(uid) if uid > 0 else None
    if not equip or not E.base(equip.get('iItemId', 0)):
        raise ValueError('unknown equipment UID')
    if equip.get('_frozen'):
        raise ValueError('GM-frozen equipment cannot be rerolled')
    return equip


def _signature(equip):
    return {k: copy.deepcopy(equip.get(k)) for k in CHANGE_FIELDS}


def _commit(ctx, equip, candidate):
    for key in CHANGE_FIELDS:
        if key in candidate:
            equip[key] = copy.deepcopy(candidate[key])
    _handlers()._push(ctx, update=[equip])
    _handlers()._hero_push_for_equips(ctx, [equip])


def _preview(kind, equip, candidate, **extra):
    G.doc().setdefault(KEY, {})['pending'] = {
        'kind': kind, 'uid': equip['iItemUid'], 'before': _signature(equip),
        'equip': copy.deepcopy(candidate), **extra}


def list_fields():
    result = {'stIntensifySetting': settings()}
    p = pending()
    if p.get('kind') == 'recast':
        result['stReforgeEquip'] = P.equip_data(p['equip'])
    elif p.get('kind') in ('advance', 'effect'):
        result['stCommonTmpBuildEquip'] = P.equip_data(p['equip'])
        result['uiTmpBuildEquipSource'] = 2 if p['kind'] == 'advance' else 3
    elif p.get('kind') == 'vice':
        vice = p['equip']['vViceAttrList'][p['index']]
        result['stLastGemChangeViceAttr'] = {
            'iEquipUid': p['uid'], 'iViceAttrIndex': P.proto2.force0(p['index']),
            'iViceAttrId': vice['iPoolId'], 'iViceAttrValue': vice['iValue']}
    return result


def _choose(ctx, kind, op):
    def action():
        p = pending()
        if p.get('kind') != kind:
            raise ValueError('no matching workshop preview')
        uid = p['uid']
        accept = bool(_arg(ctx))
        if accept:
            equip = _equip(uid)
            if _signature(equip) != p['before']:
                raise ValueError('equipment changed after preview; discard this result')
            _commit(ctx, equip, p['equip'])
        G.doc()[KEY].pop('pending', None)
        return (_scalar(op, uiEquipUid=uid, bTheNewOne=int(accept))
                if op != 21338 else P.sc_empty(op))
    return _run(ctx, op, action)


def segments(value):
    if isinstance(value, (list, tuple)):
        return [list(map(int, row)) for row in value]
    return [[int(x) for x in row.split(',') if x.strip()]
            for row in str(value or '').split(';') if row.strip()]


@lru_cache(None)
def _table(name, key):
    # by_key coerces keys to positive ints, dropping position 0 and text keys.
    return {row[key]: row for row in union_cfg.dicts(name) if key in row}


def _quality(equip):
    return equip_rank.quality_of_star(equip['iStarLvl'])


def _suit(equip):
    return C.suit(E.suit_of(equip['iItemId'])) or {}


def gem_plan(equip, func):
    row = _table('GemBlessBase', 'm_FuncID').get(func)
    if not row or not row.get('m_IsOpen'):
        raise ValueError('unknown gem function')
    import equip_gem
    quality = equip_gem.gem_quality(equip, func)
    if quality not in [int(x) for x in row['m_EquipQuality'].split(',')]:
        raise ValueError('gem does not support this quality')
    positions = [int(x) for x in row['m_EquipPosition'].split(',') if x]
    if positions and E.equip_type_of(equip['iItemId']) not in positions:
        raise ValueError('gem does not support this position')
    if func in (1, 2, 4, 5, 6, 11) and equip.get('iLevel', 0) < E.max_level_of(equip['iStarLvl']):
        raise ValueError('fully enhance the equipment first')
    if func in (4, 5, 6, 7, 8, 9, 10) and len(equip.get('vViceAttrList') or []) != 4:
        raise ValueError('equipment needs four secondary attributes')
    if func == 2 and not _suit(equip).get('m_BlessAdvanceType'):
        raise ValueError('suit cannot be transmuted')
    if func == 3 and not _suit(equip).get('m_BlessEffectID'):
        raise ValueError('suit has no mutation effects')
    cost = next((r for r in segments(row['m_Cost']) if r[0] == quality), None)
    if not cost or len(cost) != 5 or min(cost[1:]) <= 0:
        raise ValueError('invalid gem cost configuration')
    return row, [(cost[1], cost[2]), (cost[3], cost[4])]


def _pity(ctx, row):
    values = row.get('m_PityCount') or []
    if values:
        iid, _first, cap = values
        if G.item_count(iid) < cap:
            G.add_item(iid, 1)
            _handlers()._note_cost(ctx, [(iid, 1)])


def sublime_plan(equip):
    common = _table('CommonConfig', 'm_Config')
    min_level = int(common['iEquipAdvanceLevel']['m_Paramter'])
    stars = dict(segments(common['vEquipAdvanceQuality']['m_Paramter']))
    base = E.base(equip['iItemId'])
    target = int(base.get('m_AdvanceEquipID') or 0)
    star = stars.get(_quality(equip))
    cost = segments(base.get('m_AdvanceCost'))
    if (int(equip.get('iLevel') or 0) < min_level or not star or
            not target or target == equip['iItemId'] or not E.base(target) or not cost):
        raise ValueError('equipment does not meet configured sublimation requirements')
    candidate = copy.deepcopy(equip)
    candidate.update(iItemId=target, iStarLvl=star)
    S.refresh(candidate, force=True)
    return candidate, cost


def h_advance(ctx):
    def action():
        _available()
        equip = _equip(_arg(ctx))
        candidate, cost = sublime_plan(equip)
        _pay(ctx, cost)
        _commit(ctx, equip, candidate)
        return P.sc_empty(21334)
    return _run(ctx, 21334, action)


def advance_options(equip):
    group = _suit(equip).get('m_BlessAdvanceType')
    pos = E.equip_type_of(equip['iItemId'])
    row = next((r for r in union_cfg.dicts('GemBlessAdvance')
                if r['m_AdvanceID'] == group and r['m_Position'] == pos), {})
    options = segments(row.get('m_%dAdvanceEquip' % _quality(equip)))
    return [(r[0], r[2]) for r in options if len(r) == 3 and r[2] > 0 and E.base(r[0])]


def _advance_candidate(equip, target):
    changes = dict(segments(_table('GemBlessBase', 'm_FuncID')[2]['m_QualityChange']))
    candidate = copy.deepcopy(equip)
    candidate.update(iItemId=target, iStarLvl=changes[_quality(equip)])
    # The gem explicitly retains secondary attributes and enhancement investment.
    S.refresh(candidate, force=True)
    return candidate


def effect_options(equip):
    return [(int(r['m_index']), int(r['m_Weights']))
            for r in C.effect_group(_suit(equip).get('m_BlessEffectID', 0))
            if int(r.get('m_Weights') or 0) > 0]


def _effect_candidate(equip, index):
    group = int(_suit(equip)['m_BlessEffectID'])
    candidate = copy.deepcopy(equip)
    candidate['iVaryEffectId'] = (group << 32) | index
    candidate['iStarLvl'] = dict(segments(
        _table('GemBlessBase', 'm_FuncID')[3]['m_QualityChange']))[_quality(equip)]
    S.refresh(candidate, force=True)
    return candidate


def _bless(ctx, func, kind, op):
    def action():
        _available()
        equip = _equip(_arg(ctx))
        row, cost = gem_plan(equip, func)
        choices = advance_options(equip) if func == 2 else effect_options(equip)
        if not choices:
            raise ValueError('no configured gem outcomes')
        chosen = E._pick(choices, _rng)
        candidate = (_advance_candidate(equip, chosen) if func == 2 else
                     _effect_candidate(equip, chosen))
        body = _scalar(op, uiEquipUid=equip['iItemUid'], stTmpEquipData=P.equip_data(candidate))
        _pay(ctx, cost)
        _pity(ctx, row)
        _preview(kind, equip, candidate)
        return body
    return _run(ctx, op, action)


def h_bless_advance(ctx):
    return _bless(ctx, 2, 'advance', 21002)


def h_bless_effect(ctx):
    return _bless(ctx, 3, 'effect', 21004)


def _vice_index(equip, pool):
    for i, vice in enumerate(equip.get('vViceAttrList') or []):
        if int(vice.get('iPoolId') or 0) == pool:
            return i
    raise ValueError('secondary attribute pool is not on this equipment')


def vice_options(equip, source):
    index = _vice_index(equip, source)
    fixed = int(equip.get('uiViceChangeAttrId') or 0)
    if fixed and fixed != source:
        raise ValueError('only the previously changed attribute can be changed again')
    blocked = {int(v['iAttrId']) for v in equip['vViceAttrList']}
    blocked.add(E.master_attr(equip['iItemId'], equip['iStarLvl'], equip['iLevel'],
                             equip.get('iMasterPoolId'))[0])
    pos = E.equip_type_of(equip['iItemId'])
    row = _table('GemBlessViceAttrPosition', 'm_PositionID').get(pos)
    if row is None:
        raise ValueError('missing secondary attribute position configuration')
    return index, [(pid, w) for pid, w in segments(row['m_AttrPool'])
                   if w > 0 and E.vice_attr_from_pool(pid) not in blocked]


def converted_vice(equip, source, target):
    # Preserve the source roll's relative strength in the target pool's interval.
    index, choices = vice_options(equip, source)
    if target not in dict(choices):
        # The native guaranteed-choice panel sends Attribute.m_Id; the normal
        # reroll response sends a pool ID. Resolve both without guessing a pool.
        matches = [pid for pid, _weight in choices if E.vice_attr_from_pool(pid) == target]
        if len(matches) == 1:
            target = matches[0]
    if target not in dict(choices):
        raise ValueError('ineligible or duplicate target secondary attribute')
    old = equip['vViceAttrList'][index]
    star = equip['iStarLvl']
    def interval(pid):
        row = C.vice_attr_pool(pid) or {}
        tiers = row.get('m_Star%sLevelupState' % E._star_key(star)) or []
        if not tiers:
            tiers = [row.get('m_Star%sBaseState' % E._star_key(star)) or []]
        low = min(E._range_of(v)[0] for v in tiers)
        high = E.vice_show_max(pid, star)
        return int(low), high
    lo, hi = interval(source)
    new_lo, new_hi = interval(target)
    numerator = max(0, min(hi - lo, old['iValue'] - lo))
    value = new_lo + (numerator * (new_hi - new_lo) // max(1, hi - lo))
    return index, {'iAttrId': E.vice_attr_from_pool(target),
                   'iPoolId': target, 'iValue': max(1, value)}


def h_change_vice(ctx):
    def action():
        _available()
        equip = _equip(_arg(ctx))
        row, cost = gem_plan(equip, 4)
        source = _arg(ctx, 1)
        index, choices = vice_options(equip, source)
        if not choices:
            raise ValueError('no alternative secondary attributes')
        target = E._pick(choices, _rng)
        index, vice = converted_vice(equip, source, target)
        candidate = copy.deepcopy(equip)
        candidate['vViceAttrList'][index] = vice
        candidate['uiViceChangeAttrId'] = target
        body = _scalar(21008, uiNewAttrId=target, uiNewValue=vice['iValue'],
                       uiViceIdx=index, uiEquipUid=equip['iItemUid'])
        _pay(ctx, cost)
        _pity(ctx, row)
        _preview('vice', equip, candidate, index=index)
        return body
    return _run(ctx, 21008, action)


def h_change_preview(ctx):
    def action():
        equip = _equip(_arg(ctx))
        gem_plan(equip, 4)
        source, target = _arg(ctx, 1), _arg(ctx, 2)
        _index, vice = converted_vice(equip, source, target)
        return _scalar(21014, uiEquipUid=equip['iItemUid'],
                       uiChangeSourceViceAttId=source, uiChangTargetViceAttId=target,
                       uiChangTargetViceAttVal=vice['iValue'])
    return _run(ctx, 21014, action)


def h_reforge_one(ctx):
    def action():
        _available()
        equip = _equip(_arg(ctx))
        func = 5 if _quality(equip) == 6 else 6
        _row, cost = gem_plan(equip, func)
        pool = _arg(ctx, 1)
        index = _vice_index(equip, pool)
        fixed = int(equip.get('iReforgeOneAttrId') or 0)
        if fixed and fixed != pool:
            raise ValueError('only the previously reforged attribute can be reforged again')
        candidate = copy.deepcopy(equip)
        vice = candidate['vViceAttrList'][index]
        vice['iValue'] = E.recast_value(equip['iItemId'], equip['iStarLvl'],
                                      equip['iLevel'], pool, _rng, advanced=(func == 6))
        candidate['iReforgeOneAttrId'] = pool
        body = P.sc_reforge_one(vice['iValue'])
        _pay(ctx, cost)
        _commit(ctx, equip, candidate)
        return body
    return _run(ctx, 21348, action)


def h_reforge(ctx):
    def action():
        _available()
        equip = _equip(_arg(ctx))
        func = _arg(ctx, 1, 1)
        if func in (0, 1):
            # Legacy workshop sends rule 1; the gem screen sends FuncID 7..10.
            func = 7
            rule = C.recast_rule(1)
            if equip.get('iLevel', 0) < rule['m_EquipLevel'] or equip.get('iVaryEffectId'):
                raise ValueError('equipment does not meet recast rule')
        if func not in (7, 8, 9, 10):
            raise ValueError('invalid recast type')
        _row, cost = gem_plan(equip, func)
        candidate = copy.deepcopy(equip)
        # Recast changes values only; preserve each existing pool, type and order.
        for vice in candidate['vViceAttrList']:
            pool = int(vice.get('iPoolId') or 0)
            if not C.vice_attr_pool(pool) or E.vice_attr_from_pool(pool) != vice['iAttrId']:
                raise ValueError('invalid existing secondary attribute pool')
            vice['iValue'] = E.recast_value(equip['iItemId'], equip['iStarLvl'],
                                             equip['iLevel'], pool, _rng)
            vice.pop('pinned', None)
        if len(candidate['vViceAttrList']) != 4:
            raise ValueError('incomplete secondary attribute configuration')
        candidate.update(iReforgeOneAttrId=0, uiViceChangeAttrId=0)
        body = P.sc_reforge_equip(candidate)
        _pay(ctx, cost)
        _preview('recast', equip, candidate)
        import quest_progress
        quest_progress.record('equip_reforge')
        return body
    return _run(ctx, 21336, action)


def h_wish(ctx):
    def action():
        _available()
        func, uid = _arg(ctx), _arg(ctx, 1)
        if func not in (2, 3, 4):
            raise ValueError('invalid guaranteed gem operation')
        equip = _equip(uid)
        row, cost = gem_plan(equip, func)
        iid, first, _cap = row['m_PityCount']
        if G.item_count(iid) < first:
            raise ValueError('not enough guaranteed gem progress')
        if func == 2:
            target = _arg(ctx, 2)
            if target not in dict(advance_options(equip)):
                raise ValueError('invalid guaranteed transmutation target')
            candidate = _advance_candidate(equip, target)
        elif func == 3:
            group, index = _arg(ctx, 5), _arg(ctx, 6)
            if group != _suit(equip)['m_BlessEffectID'] or index not in dict(effect_options(equip)):
                raise ValueError('invalid guaranteed mutation target')
            candidate = _effect_candidate(equip, index)
        else:
            source, target = _arg(ctx, 3), _arg(ctx, 4)
            index, vice = converted_vice(equip, source, target)
            candidate = copy.deepcopy(equip)
            candidate['vViceAttrList'][index] = vice
            candidate['uiViceChangeAttrId'] = vice['iPoolId']
        body = _scalar(21012, uiBlessOp=func, stEquipData=P.equip_data(candidate))
        _pay(ctx, cost + [(iid, first)])
        _commit(ctx, equip, candidate)
        return body
    return _run(ctx, 21012, action)


def settings():
    row = (G.doc().get(KEY) or {}).get('intensify_setting')
    return copy.deepcopy(row) if row else {'iBeginLv': 15, 'bWork': 0}


def h_settings(ctx):
    def action():
        level, work = _arg(ctx), _arg(ctx, 1)
        if not 4 <= level < E.LEVEL_MAX or work not in (0, 1):
            raise ValueError('invalid automatic enhancement setting')
        row = {'iBeginLv': P.proto2.force0(level), 'bWork': P.proto2.force0(work)}
        G.doc().setdefault(KEY, {})['intensify_setting'] = {'iBeginLv': level, 'bWork': work}
        return P.sc_scalar(21032, **row)
    return _run(ctx, 21032, action)


def _capacity(count):
    # The native UI checks capacity too. Keep the backend authoritative.
    common = _table('CommonConfig', 'm_Config')
    raw = common.get('EquipBagMaxNum', {}).get('m_Paramter')
    if raw and len(G.equips()) + count > int(raw):
        raise ValueError('equipment inventory is full')


def forge_pool(rule):
    result = []
    for suit_id in str(rule['m_DropEquipType']).split(','):
        for iid in (C.suit(int(suit_id)) or {}).get('m_SuitEquipid', []):
            if E.base(iid):
                result.append(iid)
    if not result:
        raise ValueError('forge has no configured equipment pool')
    return sorted(set(result))


def forge_roll(rule):
    # Explicit local odds: ordinary mythic 90%, ancient 8%, exclusive 2%.
    # Only ordinary suit members or explicitly listed exclusive IDs are eligible.
    pool = forge_pool(rule)
    pick = _rng.randrange(100)
    exclusive = [r[0] for r in segments(rule.get('m_ExclusiveEquip')) if r and E.base(r[0])]
    if pick >= 98 and exclusive:
        return _rng.choice(exclusive), 9
    return _rng.choice(pool), (8 if pick >= 90 else 6)


def h_forge(ctx):
    def action():
        fid, count = _arg(ctx), _arg(ctx, 1)
        rule = _table('Forge', 'm_RuleId').get(fid)
        if not rule or count not in (1, 10, 30, 50):
            raise ValueError('invalid forge recipe or batch size')
        _capacity(count)
        products = [forge_roll(rule) for _ in range(count)]
        _pay(ctx, [(iid, n * count) for iid, n in segments(rule['m_Consume'])])
        made = [S.create(iid, star=star, _persist=False) for iid, star in products]
        _handlers()._push(ctx, update=made)
        return P.sc_forge([(e['iItemId'], e['iItemUid']) for e in made])
    return _run(ctx, 21340, action)


def identify_pool(item_id):
    # Backend DropGroup has no loot entries. Local policy uses the actual part
    # indicated by each token, ordinary mythic suit members (no scripted variants).
    slots = {3701: 0, 3703: 2, 3706: 0, 3708: 2, 3711: 2, 3712: 2}
    if item_id not in slots:
        raise ValueError('unsupported identification token')
    return sorted({iid for suit in C.suit_all() if suit.get('m_SuitLevel', 0) >= 1
                   for iid in suit.get('m_SuitEquipid', [])
                   if E.base(iid) and E.equip_type_of(iid) == slots[item_id]})


def h_identify(ctx):
    def action():
        item_id = _arg(ctx)
        rule = _table('EquipIdentify', 'm_RuleId').get(item_id)
        if not rule or int(rule.get('m_Consume') or 0) <= 0:
            raise ValueError('unknown identification recipe')
        pool = identify_pool(item_id)
        if not pool:
            raise ValueError('identification equipment pool is empty')
        _capacity(1)
        product = _rng.choice(pool)
        _pay(ctx, [(item_id, int(rule['m_Consume']))])
        star = 8 if item_id in (3701, 3703, 3711) else 6
        equip = S.create(product, star=star, _persist=False)
        _handlers()._push(ctx, update=[equip])
        return P.sc_reward(21342, [(equip['iItemId'], equip['iItemUid'])])
    return _run(ctx, 21342, action)


def h_reforge_choose(ctx):
    return _choose(ctx, 'recast', 21338)


def h_bless_advance_choose(ctx):
    return _choose(ctx, 'advance', 21042)


def h_bless_effect_choose(ctx):
    return _choose(ctx, 'effect', 21044)


def h_change_choose(ctx):
    return _choose(ctx, 'vice', 21010)


HANDLERS = {21001: h_bless_advance, 21003: h_bless_effect,
            21007: h_change_vice, 21009: h_change_choose, 21011: h_wish,
            21013: h_change_preview, 21031: h_settings,
            21041: h_bless_advance_choose, 21043: h_bless_effect_choose}


from equipment_confirm_recovery import install as _install_confirmation_recovery
_install_confirmation_recovery(__import__(__name__))
