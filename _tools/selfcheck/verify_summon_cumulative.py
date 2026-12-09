"""Cumulative summons: native empty request, all eligible tiers, no double grants."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import copy
import os
from pathlib import Path
from unittest.mock import patch

import verify_guild_contract as G
import gacha
from sdp import parse_struct


def values(raw):
    fields, used = parse_struct(raw)
    assert used == len(raw)
    return {f.tag: f.value for f in fields[0].value}


def expected(total, last):
    rows = [r for r in gacha.cfg()['cumulative'] if r['summon'] <= total and r['num'] > last]
    result = Counter()
    for row in rows:
        for iid, num in row['reward']:
            result[iid] += num
    return rows, result


def claim(total=None, last=None):
    st = gacha.state()
    if total is not None:
        st['total'] = total
    if last is not None:
        st['cum'] = {'lastId': last}
    rows, rewards = expected(st['total'], st['cum']['lastId'])
    balances = {iid: G.gd.item_count(iid) for iid in rewards}
    raw, pushes = G.call(10703)
    fields = values(raw)
    received = Counter()
    for item in fields.get(0, (0, []))[1]:
        data = {f.tag: f.value for f in item.value}
        received[data[0]] += data[1]
    assert received == rewards, (received, rewards)
    assert fields.get(1, 0) == gacha.state()['cum']['lastId']
    for iid, num in rewards.items():
        assert G.gd.item_count(iid) == balances[iid] + num, (iid, num)
    if rewards:
        assert any(op in (20005, 20007, 20055) for op, _, _ in pushes)
    return raw, rows, received


def main():
    wire = []
    st = gacha.state()
    st['total'] = 0
    st['cum'] = {'lastId': 0}
    G.gd.add_item(37, 200)
    diamond, crystal = G.gd.item_count(4), G.gd.item_count(8)
    result = gacha.draw(40001, 100, strict_pay=True)
    assert result['ok'] and result['total'] == 100
    assert st['cum']['lastId'] == 0 and not result['cumulative']
    assert result['items'] == result['shapeCurrencyReward'] == [(252, 1)]
    assert len(result['rewards']) == len(result['got']) == 100
    assert G.gd.item_count(4) == diamond and G.gd.item_count(8) == crystal
    wire.append(('Cmd_Lottery_Random_SC', gacha.sc_random(result)))
    print('PASS 1: 100 summons do not auto-claim milestones; shape token stays outside hero rewards')

    raw, rows, rewards = claim()
    assert len(rows) == 10 and len(rewards) > 1
    wire.append(('Cmd_Lottery_GetCumulativeReward_SC', raw))
    before = copy.deepcopy(G.gd.doc())
    raw, rows, rewards = claim()
    assert not rows and not rewards and G.gd.doc()['items'] == before['items']
    assert G.gd.doc()['currency'] == before['currency']
    wire.append(('Cmd_Lottery_GetCumulativeReward_SC', raw))
    print('PASS 2: one native empty 10703 claims all ten tiers, merges reward types; repeated claim pays nothing')

    previous = st['cum']['lastId']
    result = gacha.draw(40001, 100, strict_pay=True)
    assert result['ok'] and st['cum']['lastId'] == previous
    raw, rows, rewards = claim()
    assert rows and all(r['num'] > previous for r in rows)
    wire.append(('Cmd_Lottery_GetCumulativeReward_SC', raw))
    print('PASS 3: later draws preserve unclaimed milestones until the next claim, without reissuing old tiers')

    raw, rows, rewards = claim(6083, 236)
    assert not rewards and values(raw)[1] == 236
    raw, rows, rewards = claim(6183, 236)
    assert [r['num'] for r in rows] == [237, 238, 239]
    assert rewards == {8: 9, 4: 30}
    wire.append(('Cmd_Lottery_GetCumulativeReward_SC', raw))
    print('PASS 4: legacy 6083/236 save does not double-grant; reaching 6183 claims three new tiers, crystal 9 and diamond 30')

    _, rows, rewards = claim(6083, 0)
    assert len(rows) == 236 and len(rewards) > 1
    _, rows, rewards = claim(999999, 0)
    assert len(rows) == 855 and gacha.state()['cum']['lastId'] == 855
    _, rows, rewards = claim()
    assert not rows and not rewards
    print('PASS 5: fresh high-count saves claim every earned tier; all 855 configured tiers grant once and stop at the last tier')

    gacha.state().update(total=100, cum={'lastId': 0})
    before = copy.deepcopy(G.gd.doc())
    original = G.gd.add_item
    calls = [0]
    def fail_second(iid, num):
        calls[0] += 1
        if calls[0] == 2:
            raise RuntimeError('injected reward failure')
        return original(iid, num)
    with patch.object(G.gd, 'add_item', side_effect=fail_second):
        try:
            gacha.claim_cumulative()
            raise AssertionError('failure was swallowed')
        except RuntimeError:
            pass
    assert G.gd.doc() == before
    _, rows, _ = claim()
    assert len(rows) == 10
    print('PASS 6: partial reward failure rolls back inventory and claim cursor; retry grants exactly once')

    last = gacha.state()['cum']['lastId']
    snapshot = copy.deepcopy(gacha.state()['cum'])
    G.gd.flush()
    G.state.load(G.state.SAVE_PATH)
    G.gd._D = None
    G.gd.load()
    assert gacha.state()['cum'] == snapshot
    _, rows, rewards = claim()
    assert not rows and not rewards and gacha.state()['cum']['lastId'] == last
    print('PASS 7: claim audit/cursor survive reload; native login uses the same last-claimed cursor')

    gacha.state().update(total=100, cum={'lastId': 0})
    _, expected_rewards = expected(100, 0)
    balances = {iid: G.gd.item_count(iid) for iid in expected_rewards}
    with ThreadPoolExecutor(max_workers=3) as executor:
        results = list(executor.map(lambda _: gacha.claim_cumulative(), range(3)))
    assert sum(bool(result['reward']) for result in results) == 1
    assert all(G.gd.item_count(iid) == balances[iid] + num for iid, num in expected_rewards.items())
    print('PASS 8: three simultaneous claim requests grant the accumulated rewards exactly once')
    path = os.environ.get('WOR_SUMMON_CUM_WIRE_OUT')
    if path:
        Path(path).write_text('\n'.join(name + ' ' + raw.hex() for name, raw in wire), encoding='ascii')
    print('ALL PASS (temporary save only)')


if __name__ == '__main__':
    main()
