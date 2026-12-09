"""Official summon-token thresholds, shared counters, wire pushes and exchange."""
import copy
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from unittest.mock import patch

import verify_guild_contract as G
import actserv
import gacha
import shape_currency as C
import shop_sys
from sdp import parse_struct

gd = G.gd


def fields(raw):
    fs, size = parse_struct(raw)
    assert size == len(raw)
    return {f.tag: f for f in fs[0].value}


def call(pid, count, cost):
    ctx = {}
    raw, label = G.handlers.dispatch(10701, cs=G.proto2.enc_wrap(10701, {
        'iPoolId': pid, 'iCount': count,
        'vUsed': [{'iID': cost, 'iNum': count}]}), ctx=ctx)
    result = ctx.get('lottery') or {}
    pushes = G.handlers.post_push(ctx, 10701)
    assert not any(op == 20007 for op, *_ in G.handlers.post_push(ctx, 10701))
    return result, raw, pushes, label


def reset():
    gd.doc()['gacha'] = gacha._blank_state()
    gd.INF_ENABLED = False
    for iid in (8, 22, 37, 251, 252, 29, 31):
        gd.doc().setdefault('items', {})[str(iid)] = 0
    for iid in (8, 22, 37):
        gd.add_item(iid, 1000)


def main():
    reset()
    proof = json.loads((G.ROOT / '_docs/shape-currency-fix-20261112/official-acquisition-texts.json').read_text())
    for key, family, number in [('blue', 13, 100), ('yellow', 101, 10), ('red', 201, 100)]:
        texts = [r['text'] for r in proof if r['key'] == 'LANG_STRID_huiguang_' + key + '_desc']
        assert texts and all(('>%d </color>' % number) in text for text in texts)
        assert all('\u5171\u4eab' in text for text in texts)
        assert C.RULES[family][1] == number
    assert C.family({'id': 29999, 'cost': [21, 1]}) is None
    assert C.family({'id': 49999, 'cost': [999, 1]}) is None
    print('PASS: official activity text confirms 100 / 10 / 100, independent shared families')

    for pid, currency, threshold, reward in [(2, 8, 100, 251), (30, 22, 10, 251), (40001, 37, 100, 252)]:
        reset()
        r = gacha.draw(pid, threshold - 1, strict_pay=True, used_items=[(currency, threshold - 1)])
        assert r['ok'] and not r['shapeCurrencyReward'] and gd.item_count(reward) == 0
        r, raw, pushes, label = call(pid, 1, currency)
        assert r['ok'] and r['shapeCurrencyReward'] == [(reward, 1)], label
        assert gd.item_count(reward) == 1 and gd.item_count(currency) == 1000 - threshold
        packet = fields(raw)
        assert 9 in packet and len(packet[9].value[1]) == 1
        token = {f.tag: f.value for f in packet[9].value[1][0].value}
        assert token[0] == reward and token[1] == 1
        heroes = packet[0].value[1]
        assert all({f.tag: f.value for f in h.value}[0] != reward for h in heroes)
        assert any(op == 20007 for op, *_ in pushes)
        gd.flush()
        G.state.load(G.state.SAVE_PATH)
        gd._D = None
        gd.load()
        assert gd.item_count(reward) == 1
        assert gacha.state()['shapeCurrency']['counts'][str(C.family(gacha.pool(pid)))] == threshold
    print('PASS: actual 10701/10702, exact threshold/payment, tag9 separate from hero cards, absolute inventory push, reload')

    reset()
    gacha.draw(2, 99, used_items=[(8, 99)], strict_pay=True)
    gacha.draw(1, 1, used_items=[(8, 1)], strict_pay=True)
    assert gd.item_count(251) == 1
    gacha.draw(30, 9, used_items=[(22, 9)], strict_pay=True)
    assert gd.item_count(251) == 1
    gacha.draw(39133, 1, used_items=[(22, 1)], strict_pay=True)
    assert gd.item_count(251) == 2
    assert gacha.state()['shapeCurrency']['counts'] == {'13': 100, '101': 10, '201': 0}
    print('PASS: cross-pool progress, blue and sacred independent despite same reward item')

    reset()
    gacha.state()['pools'] = {'2': {'num': 99}, '30': {'num': 60}, '40001': {'num': 200}}
    r, _raw, _pushes, _label = call(2, 1, 8)
    assert r['ok'] and gd.item_count(251) == 7 and gd.item_count(252) == 2
    r, _raw, _pushes, _label = call(2, 1, 8)
    assert r['ok'] and not r['shapeCurrencyReward']
    assert gd.item_count(251) == 7 and gd.item_count(252) == 2
    before_diamond = gd.currency()['diamond']
    bought = shop_sys.buy(3101001)
    assert bought['ok'] and gd.item_count(251) == 1
    assert gd.currency()['diamond'] == before_diamond
    assert sum(n for _i, n in bought['got']) == 1
    print('PASS: legacy compensation only once, earned tokens immediately usable for official exchange')

    reset()
    before = (gd.item_count(251), gd.item_count(252))
    gd.doc()['items']['22'] = 0
    result, _raw, _pushes, _label = call(30, 10, 22)
    assert not result['ok'] and 'shapeCurrency' not in gacha.state()
    assert (gd.item_count(251), gd.item_count(252)) == before
    ledger_before = copy.deepcopy(gacha.state().get('shapeCurrency'))
    result = gacha.draw(999999, 1, strict_pay=True)
    assert not result['ok'] and gacha.state().get('shapeCurrency') == ledger_before
    with patch.object(gacha, 'pool_activity_available', return_value=(False, 'closed')):
        result = gacha.draw(30, 1, strict_pay=True, strict_activity=True)
        assert not result['ok'] and gacha.state().get('shapeCurrency') == ledger_before
    print('PASS: insufficient funds, unknown/closed pools do not advance currency progress')

    reset()
    gacha.draw(30, 9, used_items=[(22, 9)], strict_pay=True)
    snapshot = copy.deepcopy(gd.doc())
    add_item = gd.add_item
    def fail_token(iid, amount):
        if iid == 251 and amount > 0:
            raise RuntimeError('injected token grant failure')
        return add_item(iid, amount)
    with patch.object(gd, 'add_item', side_effect=fail_token):
        try:
            gacha.draw(30, 1, used_items=[(22, 1)], strict_pay=True)
        except RuntimeError:
            pass
        else:
            raise AssertionError('grant failure did not propagate')
    assert gd.doc() == snapshot
    flush = gd.flush
    attempts = []
    def fail_first_flush():
        attempts.append(1)
        if len(attempts) == 1:
            raise OSError('injected save failure')
        return flush()
    with patch.object(gd, 'flush', side_effect=fail_first_flush):
        try:
            gacha.draw(30, 1, used_items=[(22, 1)], strict_pay=True)
        except OSError:
            pass
        else:
            raise AssertionError('save failure did not propagate')
    assert gd.doc() == snapshot
    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(lambda _: gacha.draw(30, 1, strict_pay=True, used_items=[(22, 1)]), range(5)))
    assert all(r['ok'] for r in results)
    assert gd.item_count(251) == 1 and gd.item_count(22) == 986
    assert gacha.state()['shapeCurrency']['counts']['101'] == 14
    print('PASS: whole-summon rollback and concurrent threshold crossing without duplicated reward')

    reset()
    with patch.object(gacha, '_append_extra_legendary', side_effect=lambda p, r, s: r['got'].append(dict(r['got'][0]))):
        r = gacha.draw(30, 9, used_items=[(22, 9)], strict_pay=True)
    assert len(r['got']) == 10 and gd.item_count(251) == 0
    assert gacha.state()['shapeCurrency']['counts']['101'] == 9
    r = gacha.draw(30, 1, free=True)
    assert r['ok'] and gd.item_count(251) == 1
    records = actserv.activity_records([2, 30, 40001])
    assert len(records) == 3
    assert all('\u83b7\u53d6\u89c4\u5219'.encode('utf-8') in r['sClientParamLua'] for r in records)
    print('PASS: bonus heroes not extra summons, valid free summons count, activity rule packets build')
    print('ALL PASS (temporary save only)')


if __name__ == '__main__':
    main()
