"""Complete official skin-discount templates on finite daily reruns."""
import copy
import json
import random
from pathlib import Path

import actserv
import gamedata
import proto2
import shop_official
import skin_cfg
import skin_store
import camp_skin
import cfg469
from sdp import parse_struct, T_POS, T_SBEG

HERE = Path(__file__).parent
CONFIG = json.loads((HERE / 'skin_sale_official_config.json').read_text(encoding='ascii'))
POLICY = json.loads((HERE / 'skin_sale_policy.json').read_text(encoding='ascii'))
DEFS = json.loads((HERE / 'skin_sale_defs.json').read_text(encoding='utf-8'))
RERUNS = json.loads((HERE / 'skin_sale_rerun_config.json').read_text(encoding='ascii'))
_overrides = {e['source_id']:e for e in RERUNS['events']}
ENTRIES = [_overrides.get(e['source_id'],e) for e in CONFIG['events']] + [
    e for e in RERUNS['events'] if e['source_id'] not in {v['source_id']for v in CONFIG['events']}]
BY_EVENT = {e['source_id']: e for e in ENTRIES}
RAW_PRODUCTS = {p['productId']: p for p in shop_official.catalog(active_only=False)}
SKIN_PRODUCTS = {pid for pid, p in RAW_PRODUCTS.items()
                 if any(skin_cfg.skin_id_for_item(r[0]) or r[0] in camp_skin.BY_ITEM for r in p['rewards'])}
EVENT_PRODUCTS = {int(pid) for event in ENTRIES for pid in event['common']['mProducts']}
FALLBACK = 2601001
COMPANION_PRODUCTS = EVENT_PRODUCTS - {2601001, 2601003}
QUESTS = {int(qid) for event in ENTRIES for qid in event['common']['vQuests']}
BY_SKIN = {skin_cfg.skin_id_for_item(item['iID']): event
           for event in ENTRIES for p in event['common']['mProducts'].values()
           for item in p['vProductItemList'] if skin_cfg.skin_id_for_item(item['iID'])}
_stores = json.loads((HERE.parents[1] / '_docs/muf_export/Store.json').read_text(encoding='utf-8'))
STORES = {r['m_sProductId']: r for r in (dict(zip(_stores['hdr'], v)) for v in _stores['rows'])}


def _now():
    import event_activity
    return event_activity._now()


def day(now=None):
    return (int(_now() if now is None else now) + (8 - CONFIG['reset_hour_china']) * 3600) // 86400


def _root():
    root = gamedata.doc().setdefault('skin_sale', {})
    if root.get('official_version') != CONFIG['version']:
        # Keep the old custom rotation and its order history intact.
        root['official_version'] = CONFIG['version']
        root.pop('official_day', None)
        root.pop('official_source', None)
        gamedata.flush()
    root.setdefault('official_events', {})
    return root


def _progress(event):
    row = _root()['official_events'].setdefault(str(event['source_id']), {
        'purchased': [], 'selected': {}, 'discounts': {}, 'tokens': 0,
        'claimed': [], 'sign_days': [], 'counters': {}})
    for pid, version in event.get('product_versions', {}).items():
        versions = row.setdefault('product_versions', {})
        old = versions.get(pid, 1)
        if old < version:
            row.setdefault('retired_slots', []).append({'product_id':int(pid),'version':old,
                'purchased':int(pid)in row['purchased'],'selected':row['selected'].get(pid),
                'discount':row['discounts'].get(pid,0)})
            row['purchased'] = [p for p in row['purchased'] if p!=int(pid)]
            row['selected'].pop(pid,None)
            row['discounts'].pop(pid,None)
            versions[pid] = version
            gamedata.flush()
    return row


def _ledger_key(event,pid):
    key = 'official:%d:%d' % (event['source_id'],pid)
    version = event.get('product_versions',{}).get(str(pid),1)
    return key+(':v%d'%version if version>1 else '')


def _owned(iid):
    sid = skin_cfg.skin_id_for_item(iid)
    return skin_store.owns(sid) if sid else bool(
        camp_skin.BY_ITEM.get(iid) and camp_skin.owns(camp_skin.BY_ITEM[iid]))


def _slots(event):
    progress = _progress(event)
    out = []
    for raw_pid, product in event['common']['mProducts'].items():
        pid = int(raw_pid)
        choices = product['vProductItemList']
        selected = int(progress['selected'].get(str(pid), 0))
        purchase = gamedata.doc().get('shop', {}).get('buy', {}).get(str(pid), {})
        ledger_key = 'skin_return:' + _ledger_key(event,pid)
        purchased = pid in progress['purchased'] or (
            purchase.get('key') == ledger_key and int(purchase.get('n', 0)) > 0)
        choice = next((c for c in choices if c['iID'] == selected), None)
        if not choice or (not purchased and _owned(choice['iID'])):
            choice = next((c for c in choices if not _owned(c['iID'])), choices[0])
        extras = product.get('vDefaultItemList') or []
        out.append({'productId': pid, 'itemId': choice['iID'], 'choice': choice,
                    'choices': choices,
                    'bought': purchased or all(_owned(c['iID']) for c in choices),
                    'rewards': [(r['iID'], r['iNum'], r.get('iParam', 0)) for r in [choice] + extras],
                    'art': event['client'].get('mItemCDNList', {}).get(str(choice['iID']), RAW_PRODUCTS[pid]['art'])})
    return out


def _eligible(event):
    return (gamedata.stage_score(event['common']['uiPassStage']) > 0
            and (event['source_id'] in POLICY['early_source_ids']
                 or int(event['record'].get('iBeginTime', 0)) <= int(_now())))


def _sold_out(event):
    return all(slot['bought'] for slot in _slots(event))


def preview_mode():
    return bool(POLICY.get('preview_all'))


def _instance(event, preview=False):
    today = day()
    begin = today * 86400 - (8 - CONFIG['reset_hour_china']) * 3600
    aid = (CONFIG['activity_base'] + 100000 + ENTRIES.index(event) if preview else
           CONFIG['activity_base'] + POLICY['instance_offset'] + today)
    return dict(event, activityId=aid, begin=begin, end=2145916799 if preview else begin + 86400)


def visible_entries():
    if preview_mode():
        return [_instance(e, True) for e in ENTRIES if _eligible(e)]
    entry = current()
    return [entry] if entry else []


def current():
    import event_activity
    with event_activity._lock:
        if preview_mode():
            root = _root()
            event = BY_EVENT.get(root.get('preview_source')) or BY_EVENT.get(root.get('official_source'))
            if not event or not _eligible(event):
                event = next((e for e in ENTRIES if _eligible(e)), None)
            return _instance(event, True) if event else None
        if not any(_eligible(e) for e in ENTRIES):
            return None
        root, today = _root(), day()
        if today < root.get('official_day', today):
            return None
        if root.get('official_policy_version') != POLICY['version']:
            requested = BY_EVENT.get(POLICY['activation_source_id'])
            if requested and _eligible(requested) and not _sold_out(requested):
                root.update(official_day=today, official_source=requested['source_id'])
            root['official_policy_version'] = POLICY['version']
            gamedata.flush()
        if root.get('official_day') != today:
            last = root.get('official_source')
            start = next((i + 1 for i, e in enumerate(ENTRIES) if e['source_id'] == last), 0)
            chosen = next((ENTRIES[(start + i) % len(ENTRIES)] for i in range(len(ENTRIES))
                           if _eligible(ENTRIES[(start + i) % len(ENTRIES)])
                           and not _sold_out(ENTRIES[(start + i) % len(ENTRIES)])), None)
            root.update(official_day=today, official_source=chosen['source_id'] if chosen else 0)
            gamedata.flush()
        event = BY_EVENT.get(root.get('official_source'))
        if not event or not _eligible(event) or _sold_out(event):
            return None
        begin = today * 86400 - (8 - CONFIG['reset_hour_china']) * 3600
        return dict(event, activityId=CONFIG['activity_base'] + POLICY['instance_offset'] + today,
                    begin=begin, end=begin + 86400)


def campaign():
    entry = current()
    return _progress(entry) if entry else {'tokens': 0, 'claimed': [], 'sign_days': [], 'counters': {}}


def on_track(key, amount, **facts):
    if key == 'arena_result':
        if int(facts.get('result') or 0) != 1:
            return
        key = 'arena_win'
    if key not in ('kill', 'coin_spend', 'lottery', 'guild_boss', 'arena_win', 'signin_days'):
        return
    if key == 'lottery' and facts.get('pool_id', 0) != 0:
        return
    if not current():
        return
    row = campaign()
    if key == 'signin_days':
        if day() not in row['sign_days']:
            row['sign_days'].append(day())
    else:
        row['counters'][key] = row['counters'].get(key, 0) + int(amount)
    import questengine
    questengine.mark_dirty('skin_discount')


def quest_conditions(qid):
    import questcfg
    row = campaign()
    result = []
    keys = {25604: 'signin_days', 18201: 'guild_boss', 19600: 'arena_win',
            10204: 'kill', 13104: 'coin_spend', 21800: 'lottery'}
    for cond in questcfg.conds(qid):
        key = keys[cond['cid']]
        target = int(cond['params'][-1])
        value = len(row['sign_days']) if key == 'signin_days' else row['counters'].get(key, 0)
        result.append(dict(cond, cur=value, target=target, ok=value >= target, key=key, kind='c'))
    return result


def claim_quest(qid):
    import event_activity
    import questcfg
    import questengine
    with event_activity._lock:
        if not current():
            return False, 'inactive_skin_discount', []
        row = campaign()
        if qid in row['claimed']:
            return False, 'already', []
        if not all(c['ok'] for c in quest_conditions(qid)):
            return False, 'not_done', []
        rewards = questcfg.rewards(qid)
        questengine.grant([r for r in rewards if r[0] != 62])
        row['tokens'] += sum(n for iid, n, _ in rewards if iid == 62)
        row['claimed'].append(qid)
        gamedata.flush()
        return True, 'ok', rewards


def is_activity(aid):
    return CONFIG['activity_base'] <= int(aid or 0) < CONFIG['activity_base'] + 200000


def slots(entry=None):
    entry = current() if entry is None else entry
    return _slots(entry) if entry else []


def products():
    entry = current()
    out = []
    for slot in slots(entry):
        row = copy.deepcopy(RAW_PRODUCTS[slot['productId']])
        discount = _progress(entry)['discounts'].get(str(slot['productId']), 0)
        sku = row['discountPrices'][discount]['sku'] if discount else row['storeProductId']
        prices = [(iid, amount, 0) for iid, amount in
                  cfg469.parse_reward_list(STORES[sku.split('&', 1)[0]]['m_voucherprice'])]
        if not prices:
            raise ValueError('Official discount SKU has no supported voucher price: %s' % sku)
        row.update(rewards=copy.deepcopy(slot['rewards']), beginTime=entry['begin'],
                   endTime=entry['end'], art=slot['art'], limitNum=1,
                   storeProductId=sku, prices=prices,
                   skinSaleKey=_ledger_key(entry,slot['productId']))
        out.append(row)
    return out


def product():
    rows = products()
    return rows[0] if rows else None


def catalog_token():
    entry = current()
    return (day(), entry['source_id'] if entry else 0,
            tuple((s['productId'], s['itemId'], s['bought']) for s in slots(entry)),
            tuple(sorted(_progress(entry)['discounts'].items())) if entry else ())


def _item(iid, num=1):
    return {'iID': int(iid), 'iNum': int(num), 'iParam': 0}


def activity_record(entry=None):
    proto2.ST().update(DEFS)
    entry = current() if entry is None else entry
    if not entry:
        return None
    common = copy.deepcopy(entry['common'])
    record = copy.deepcopy(entry['record'])
    record.update({
        'iActivityId': entry['activityId'], 'iActivityType': 159,
        'bShowInList': True, 'iShowActivityControl': 1,
        'iBeginTime': entry['begin'], 'iEndTime': entry['end'],
        'iShowTimeBegin': entry['begin'], 'iShowTimeEnd': entry['end'],
        'sCommParamSdp': actserv.blob('ActCommonCfgSkinDiscount', common),
        'sClientParamSdp': actserv.blob('ActClientCfgSkinDiscount', entry['client']),
        'sStatusDataSdp': status_record(entry)['sStatusDataSdp'],
    })
    return record


def activity_records():
    return [activity_record(e) for e in visible_entries()]


def status_records():
    return [status_record(e) for e in visible_entries()]


def status_record(entry=None):
    proto2.ST().update(DEFS)
    entry = current() if entry is None else entry
    if not entry:
        return None
    return {'iActivityId': entry['activityId'], 'iActivityType': 159,
            'sStatusDataSdp': actserv.blob('CmdActSkinDiscount_Status', {'uiTokenNum': _progress(entry)['tokens'],
             'vProduct': [{'uiProductId': s['productId'],
                'uiDiscountNum': _progress(entry)['discounts'].get(str(s['productId']), 0),
                'uiBoughtNum': int(s['bought']), 'stSelectItem': copy.deepcopy(s['choice'])
                } for s in slots(entry)]})}


def purchase(pid, num, activity_id):
    import event_activity
    import shop_sys
    with event_activity._lock:
        entry = current()
        managed = pid in EVENT_PRODUCTS or pid == FALLBACK or pid in COMPANION_PRODUCTS or is_activity(activity_id)
        slot = next((s for s in slots(entry) if s['productId'] == pid), None)
        if managed and (not entry or not slot or slot['bought'] or num != 1 or activity_id != entry['activityId']):
            return {'ok': False, 'code': 'expired_skin_offer', 'msg': 'Skin offer changed or already owned', 'product': None}
        result = shop_sys.buy(pid, num)
        if result.get('ok') and entry and slot:
            _progress(entry)['selected'][str(pid)] = slot['itemId']
            _progress(entry)['purchased'].append(pid)
            gamedata.flush()
        return result


def h_select(ctx):
    proto2.ST().update(DEFS)
    import event_activity
    with event_activity._lock:
        fields, _ = parse_struct(ctx.get('cs') or b'\x70\x80')
        if len(fields) == 1 and fields[0].typ == T_SBEG:
            fields = fields[0].value
        numbers = {f.tag: int(f.value) for f in fields if f.typ == T_POS}
        if preview_mode() and numbers.get(1, 0) == 0:
            target = next((e for e in visible_entries() if e['activityId'] == numbers.get(0)), None)
            if not target:
                ctx['response_code'] = 1
                return proto2.enc_wrap(56604, {}), 'SkinPreview_Invalid'
            _root()['preview_source'] = target['source_id']
            ctx['skin_preview_refresh'] = True
            import questengine
            questengine.mark_dirty('skin_discount')
            gamedata.flush()
            return proto2.enc_wrap(56604, {'iActivityId': target['activityId'], 'uiProductId': 0}), 'SkinPreview_Activate'
        entry = current()
        slot = next((s for s in slots(entry) if s['productId'] == numbers.get(1)), None)
        values = {}
        selected = next((f.value for f in fields if f.tag == 2 and f.typ == T_SBEG), [])
        requested = {f.tag: int(f.value) for f in selected if f.typ == T_POS}
        choice = next((c for c in (slot['choices'] if slot else [])
                       if c['iID'] == requested.get(0) and c['iNum'] == requested.get(1, 1)), None)
        if (entry and slot and not slot['bought'] and choice and not _owned(choice['iID'])
                and numbers.get(0) == entry['activityId']):
            _progress(entry)['selected'][str(slot['productId'])] = choice['iID']
            gamedata.flush()
            values = {'iActivityId': entry['activityId'], 'uiProductId': slot['productId'],
                      'stSelectItem': copy.deepcopy(choice)}
        else:
            ctx['response_code'] = 1
        return proto2.enc_wrap(56604, values), 'SkinReturn_Select'


def h_discount(ctx):
    proto2.ST().update(DEFS)
    import event_activity
    with event_activity._lock:
        entry = current()
        fields, _ = parse_struct(ctx.get('cs') or b'\x70\x80')
        if len(fields) == 1 and fields[0].typ == T_SBEG:
            fields = fields[0].value
        aid = next((f.value for f in fields if f.tag == 0 and f.typ == T_POS), 0)
        sequence = int(ctx.get('seq') or 0)
        requests = ctx.setdefault('skin_discount_draws', {})
        token = (aid, sequence)
        if entry and aid == entry['activityId'] and sequence and token in requests:
            return requests[token], 'SkinDiscount_Replayed'
        discounts = _progress(entry)['discounts'] if entry else {}
        candidates = [s for s in slots(entry) if not s['bought'] and
                      discounts.get(str(s['productId']), 0) < len(RAW_PRODUCTS[s['productId']]['discountPrices'])]
        if not entry or aid != entry['activityId'] or campaign()['tokens'] < 1 or not candidates:
            ctx['response_code'] = 1
            return proto2.enc_wrap(56602, {}), 'SkinDiscount_Rejected'
        slot = random.SystemRandom().choice(candidates)
        pid = slot['productId']
        discounts[str(pid)] = discounts.get(str(pid), 0) + 1
        campaign()['tokens'] -= 1
        gamedata.flush()
        body = proto2.enc_wrap(56602, {'iActivityId': aid, 'uiProductId': pid,
                              'uiDiscountNum': discounts[str(pid)]})
        if sequence:
            if len(requests) >= 128:
                requests.pop(next(iter(requests)))
            requests[token] = body
        return body, 'SkinDiscount_Draw'


def pushes(op, ctx):
    if preview_mode():
        entries = visible_entries()
        signature = (current()['source_id'] if current() else 0, tuple(
            (e['source_id'], tuple((s['productId'], s['itemId'], s['bought']) for s in slots(e)),
             tuple(sorted(_progress(e)['discounts'].items())), _progress(e)['tokens']) for e in entries))
        force = ctx.pop('skin_preview_refresh', False)
        old = ctx.get('skin_preview_signature')
        ctx['skin_preview_signature'] = signature
        if old == signature and not force or old is None and not force:
            return []
        import shop_sys
        return [(20019, proto2.enc_wrap(20019, {'iActivityId': e['activityId'],
                  'sStatusDataSdp': status_record(e)['sStatusDataSdp'], 'iPushVersion': 1}), 'SkinPreview_Status') for e in entries] + [
                (20105, proto2.enc_wrap(20105, {'vAllFreshProduct': shop_sys.client_rows()}), 'SkinPreview_ShopRefresh')]
    entry = current()
    signature = (entry['activityId'], entry['source_id'],
                 tuple((s['productId'], s['itemId'], s['bought']) for s in slots(entry)),
                 tuple(sorted(_progress(entry)['discounts'].items())),
                 campaign()['tokens']) if entry else None
    old = ctx.get('skin_sale_signature')
    initialized = 'skin_sale_signature' in ctx
    if initialized and old == signature:
        return []
    out = []
    if initialized:
        if old and signature and old[0] == signature[0]:
            status = status_record(entry)
            ctx['skin_sale_signature'] = signature
            import shop_sys
            return [(20019, proto2.enc_wrap(20019, {'iActivityId': entry['activityId'],
                     'sStatusDataSdp': status['sStatusDataSdp'], 'iPushVersion': 1}), 'SkinDiscount_Status'),
                    (20105, proto2.enc_wrap(20105, {'vAllFreshProduct': shop_sys.client_rows()}), 'SkinDiscount_ShopRefresh')]
        if old:
            previous = BY_EVENT.get(old[1])
            if not signature and previous and _sold_out(previous):
                # Send the final bought state before removing the empty event.
                status = status_record(dict(previous, activityId=old[0]))
                out.append((20019, proto2.enc_wrap(20019, {'iActivityId': old[0],
                            'sStatusDataSdp': status['sStatusDataSdp'], 'iPushVersion': 1}), 'SkinDiscount_SoldOut'))
            out.append((20020, proto2.enc_wrap(20020, {'iActivityId': old[0], 'iPushVersion': 1}), 'SkinReturn_Remove'))
        record = activity_record() if entry else None
        if record:
            out.append((20021, proto2.enc_wrap(20021, {'iActivityId': record['iActivityId'],
                         'stActivityData': record, 'iPushVersion': 1}), 'SkinReturn_Change'))
        import shop_sys
        out.append((20105, proto2.enc_wrap(20105, {'vAllFreshProduct': shop_sys.client_rows()}), 'SkinReturn_ShopRefresh'))
    ctx['skin_sale_signature'] = signature
    return out


HANDLERS = {56601: h_discount, 56603: h_select}
