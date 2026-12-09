"""Persistent native Beast upgrades, milestones and one gift per server day."""
import copy
import datetime
import functools
import random
import time

import builders
import cfg469
import gamedata
import proto2
import union_cfg as cfg
from sdp import parse_struct, T_SBEG, T_POS, w_sbeg, w_send

# Exported gift groups lack server weights/counts. Explicit offline amounts
# for native m_ShowItem previews, not official odds.
DAILY_AMOUNTS = {1: 20000, 3: 50, 5: 5000, 17: 10, 13003: 1, 4: 20, 8: 1}
SOLDIER_BRANCHES = {105: (101, 19), 106: (102, 13)}


def attr_ids(bid):
    base = cfg.by_key('BeastBase', 'm_Id').get(int(bid), {})
    ids = cfg.split_ints(base.get('m_AttributeID'))
    if int(bid) == 1:
        ids.extend(aid for aid in SOLDIER_BRANCHES if aid not in ids)
    return ids


def attr_effect(aid, lv):
    effect = next((r for r in cfg.dicts('BeastAttrEffect')
                   if r['m_BeastAttributeId'] == aid and r['m_Level'] == lv), None)
    if effect or aid not in SOLDIER_BRANCHES or not 1 <= lv <= 40:
        return effect or {}
    # Both shipped clients omit these effects despite providing their costs
    # and UI. Offline compatibility reuses the matching existing HP/ATK curve,
    # excluding hero-only secondary stats and never applying it to heroes.
    source, stat = SOLDIER_BRANCHES[aid]
    original = attr_effect(source, lv)
    return {'m_BeastAttributeId': aid, 'm_Level': lv, 'm_PropertyType': 2,
            'm_Attributes': [pair for pair in original.get('m_Attributes', []) if pair[0] == stat]}


class BeastError(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(str(code))


def require(ok, code=8191):
    if not ok:
        raise BeastError(code)


def day():
    return datetime.datetime.fromtimestamp(time.time(), datetime.timezone(
        datetime.timedelta(hours=8))).date().isoformat()


def unlocked(bid):
    base = cfg.by_key('BeastBase', 'm_Id').get(int(bid))
    if not base:
        return False
    # 私服：客户端能进万神殿界面就允许加点，服务端不再用关卡进度拦截。
    # 原逻辑要求 1007008 通关且 m_Unlock(9001001) 通关，客户端进场条件与其
    # 不一致，导致「界面进得去、加不了点」。这里直接开放。
    return True


def info(bid):
    return gamedata.doc().get('pantheon', {}).get('beasts', {}).get(str(bid)) or {}


def row(bid):
    require(unlocked(bid), 7404)
    saved = gamedata.doc().setdefault('pantheon', {}).setdefault('beasts', {}).setdefault(
        str(bid), {'attrs': {}, 'claimed': [], 'gift_day': ''})
    # 万神殿属性从 1 级起步（BeastAttrEffect lv1 就是真实起点，客户端面板也
    # 按 1 级起步发升级请求）。旧版这里 attrs 初始化成 {}，导致服务端 current=0，
    # 客户端点升级发 target=2 被 require(target==current+1) 拒绝 —— 加不了点。
    # 只给缺失的属性补 1 级，已有进度（含 0 级的老档）不覆盖。
    for aid in attr_ids(bid):
        if str(aid) not in saved['attrs']:
            saved['attrs'][str(aid)] = 1
    return saved


def level(bid):
    return sum(int(v) for v in info(bid).get('attrs', {}).values())


def events(bid):
    config = cfg.by_key('BeastEvent', 'm_Id').get(int(bid), {})
    return list(zip(cfg.split_ints(config.get('m_EventID')),
                    cfg.split_ints(config.get('m_Level'))))


def active_events():
    for bid in cfg.by_key('BeastBase', 'm_Id'):
        if unlocked(bid):
            for eid, threshold in events(bid):
                if level(bid) >= threshold:
                    yield cfg.by_key('BeastEventEffect', 'm_Id')[eid]


def attribute_bonus(property_type=1):
    result = {}
    for bid in cfg.by_key('BeastBase', 'm_Id'):
        if not unlocked(bid):
            continue
        for aid, lv in info(bid).get('attrs', {}).items():
            effect = attr_effect(int(aid), int(lv))
            if effect.get('m_PropertyType') == property_type:
                for key, value in effect.get('m_Attributes') or []:
                    result[key] = result.get(key, 0) + int(value)
    return result


def bag_bonus():
    return sum(int(e['m_Parameter']) for e in active_events() if e['m_Type'] == 3)


def permanent_percent(effect_type):
    result = 0
    for event in active_events():
        if event['m_Type'] != 2:
            continue
        item = cfg.by_key('Item', 'm_ItemId').get(int(event['m_Parameter']), {})
        buff = cfg.by_key('RoleBuff', 'm_RoleBuffId').get(item.get('m_RoleBuffId'), {})
        if buff.get('m_RoleBuffEffect') == effect_type:
            result += int(buff.get('m_Percentage') or 0)
    return result


def guild_reward_pairs(pairs):
    percent = permanent_percent(3)
    return [(iid, amount * (100 + percent) // 100 if iid == 28 and amount > 0 else amount)
            for iid, amount in pairs]


def wire_info():
    result = {}
    for bid, base in cfg.by_key('BeastBase', 'm_Id').items():
        if not unlocked(bid):
            continue
        saved = info(bid)
        result[bid] = {
            'vAttrList': [dict(iAttrId=aid, iLevel=proto2.force0(
                int(saved.get('attrs', {}).get(str(aid), 0))))
                for aid in attr_ids(bid)],
            'bTakeEventReward': proto2.force0(saved.get('gift_day') == day()),
            'vAcquiredOnceEventReward': proto2.force0(list(saved.get('claimed', [])))}
    return {'mBeastInfo': proto2.force0(result)}


def role_init_fields():
    return {'mAllBeastInfo': w_sbeg(86) + proto2.enc_struct(
        'CmdAllBeastInfo', wire_info()) + w_send(0)}


def numbers(ctx):
    fields, _ = parse_struct(ctx.get('cs') or b'\x70\x80')
    if len(fields) == 1 and fields[0].typ == T_SBEG:
        fields = fields[0].value
    return {f.tag: int(f.value) for f in fields if f.typ == T_POS}


def grant(ctx, rewards):
    import shop_sys
    import shop_handlers
    grants = []
    rows = []
    for iid, count in rewards:
        require(count > 0 and cfg469.item(iid))
        kind, detail = shop_sys.grant(iid, count)
        grants.append(dict(itemId=iid, num=count, kind=kind, detail=detail))
        if kind == 'hero':
            rows.extend(builders.item(iid, 1, h['iHeroId']) for h in detail['heroes'])
        else:
            rows.append(builders.item(iid, count))
    push_ctx = {'shop_push': shop_handlers._grant_box(grants)}
    ctx.setdefault('pantheon_pushes', []).extend(shop_handlers.pushes(0, push_ctx))
    require(not push_ctx.get('equip_push'), 7403)
    return rows


def h_upgrade(ctx):
    values = numbers(ctx)
    bid, aid, target = (values.get(i, 0) for i in range(3))
    saved = row(bid)
    base = cfg.by_key('BeastBase', 'm_Id')[bid]
    require(aid in attr_ids(bid), 8815)
    current = int(saved['attrs'].get(str(aid), 0))
    # An already committed upgrade may be retried after a lost response.
    # Reconcile it without charging again or downgrading the native cache.
    if current > 0 and target == current:
        return {'iBeastId': bid, 'iAttrId': aid, 'iAttrLvl': current}
    require(target == current + 1)
    config = next((r for r in cfg.dicts('BeastAttrLevelUp')
                   if r['m_BeastAttributeId'] == aid and r['m_AttributeLevel'] == target), None)
    require(config)
    costs = cfg.split_pairs(config['m_Consume'])
    require(costs and all(n > 0 and gamedata.item_count(i) >= n for i, n in costs), 1200)
    for iid, count in costs:
        require(gamedata.spend_item(iid, count), 1200)
    before = level(bid)
    old_bag = bag_bonus()
    saved['attrs'][str(aid)] = target
    ctx.setdefault('pantheon_pushes', []).extend(builders.reward_pushes(
        [(iid, -count) for iid, count in costs]))
    # Space entitlements activate at the milestone, independently of claiming
    # its separate one-time diamond/EXP reward.
    for eid, threshold in events(bid):
        effect = cfg.by_key('BeastEventEffect', 'm_Id')[eid]
        if before < threshold <= level(bid) and effect['m_Type'] == 4 and effect['m_Parameter']:
            grant(ctx, cfg.split_pairs(effect['m_Parameter']))
    if bag_bonus() != old_bag:
        import hero_bag
        ctx['pantheon_pushes'].append((20174, hero_bag.build_push_capacity(
            hero_bag.get_capacity()), 'Pantheon hero capacity'))
    # Native DeityBeast_UpGrade refreshes displayed bonuses. Battle creation
    # recomputes the requested heroes from these saved inputs. Rebuilding the
    # entire roster here can exceed the network timeout on large accounts.
    return {'iBeastId': bid, 'iAttrId': aid, 'iAttrLvl': target}


def h_once(ctx):
    values = numbers(ctx)
    bid, eid = values.get(0, 0), values.get(1, 0)
    saved = row(bid)
    threshold = dict(events(bid)).get(eid)
    require(threshold is not None and level(bid) >= threshold, 7402)
    require(eid not in saved['claimed'], 7401)
    rewards = cfg.split_pairs(cfg.by_key('BeastEventEffect', 'm_Id')[eid]['m_OnceItemReward'])
    require(rewards, 7403)
    rows = grant(ctx, rewards)
    saved['claimed'].append(eid)
    return {'iBeastId': bid, 'iEventId': eid, 'vReward': rows}


def h_gift(ctx):
    bid = numbers(ctx).get(0, 0)
    saved = row(bid)
    require(saved['gift_day'] != day(), 7401)
    gifts = [cfg.by_key('BeastEventEffect', 'm_Id')[eid] for eid, threshold in events(bid)
             if level(bid) >= threshold
             and cfg.by_key('BeastEventEffect', 'm_Id')[eid]['m_Type'] == 1]
    require(gifts, 7402)
    gift = gifts[-1]
    candidates = cfg.split_ints(gift['m_ShowItem'])
    require(candidates and all(i in DAILY_AMOUNTS for i in candidates), 7403)
    iid = random.choice(candidates)
    rows = grant(ctx, [(iid, DAILY_AMOUNTS[iid])])
    saved['gift_day'] = day()
    saved['last_gift'] = {'event': gift['m_Id'], 'item': iid, 'num': DAILY_AMOUNTS[iid]}
    return {'iBeastId': bid, 'stResult': {'iEventId': gift['m_Id'], 'vReward': rows}}


def guarded(fn):
    @functools.wraps(fn)
    def run(ctx):
        with gamedata._lock:
            snapshot, context = copy.deepcopy(gamedata.doc()), copy.deepcopy(ctx)
            try:
                result = fn(ctx)
                response = proto2.enc_wrap(ctx['op'] + 1, result)
                gamedata.flush()
                return response, 'Pantheon saved'
            except Exception as exc:
                gamedata.doc().clear()
                gamedata.doc().update(snapshot)
                ctx.clear()
                ctx.update(context)
                ctx['response_code'] = exc.code if isinstance(exc, BeastError) else 8191
                return proto2.enc_wrap(ctx['op'] + 1, {}), 'Pantheon rejected: %s' % exc
    return run


def pushes(op, ctx):
    return ctx.pop('pantheon_pushes', [])


HANDLERS = {op: guarded(fn) for op, fn in {
    22051: h_upgrade, 22053: h_gift, 22055: h_once}.items()}
