"""Official shape-shop prices, monthly limits, packets and immediate box rewards."""
import copy
import datetime
import json
import os
from pathlib import Path
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'WOR_Offline/server'))
TEMP = tempfile.TemporaryDirectory(prefix='wor_official_shape_shop_')
os.environ['WOR_SAVE_PATH'] = str(Path(TEMP.name) / 'save.json')
os.environ['WOR_INF_CURRENCY'] = '0'
import cfg469
import gamedata as gd
import proto2
import shape_shop
import shop_handlers as H
import shop_sys as S


def buy(pid, number=1, cost=4):
    ctx = {'cs': proto2.enc_wrap(11755, {
        'iProductId': pid, 'iNum': proto2.force0(number), 'iCostItemId': cost})}
    _body, label = H.h_buy(ctx)
    pushes = H.pushes(11755, ctx)
    assert not H.pushes(11755, ctx)
    return ctx.get('response_code', 0), pushes, label


def main():
    gd.load()
    gd.INF_ENABLED = False
    expected = {3101001: (253, 251, 6, 2), 3101002: (253, 251, 8, 3),
                3101003: (253, 251, 10, 99), 3101004: (254, 252, 6, 1),
                3101005: (254, 252, 10, 99)}
    assert shape_shop.product_ids() == set(expected)
    assert not shape_shop.product_ids(datetime.datetime(2026, 10, 18).timestamp())
    for pid, (item, currency, price, limit) in expected.items():
        p = S.by_id(pid)
        assert p and p['shelfId'] == 3101 and p['itemId'] == item
        assert p['prices'] == [(currency, price, 0)] and p['num'] == 1
        assert (p['limitType'], p['limitNum'], p['period']) == (3, limit, 'month')
        assert S.next_fresh_time(pid) == S._period_end('month')
    assert {p['productId'] for p in S.catalog() if p['shelfId'] == 3101} == set(expected)
    for pid in range(9970000, 9970046):
        assert S.by_id(pid) is None
    print('PASS: five official products, exact currencies/prices, monthly rotation and limits')

    gd.currency()['diamond'] = 500
    gd.add_item(251, 1000)
    gd.add_item(252, 1000)
    blue = {i for i, _n, _w in cfg469.drop_group_item_choices(3002300)}
    red = {i for i, _n, _w in cfg469.drop_group_item_choices(3002301)}
    before = {i: gd.item_count(i) for i in blue | red}
    code, pushes, label = buy(3101003, 4, cost=4)
    assert code == 0, label
    assert gd.item_count(251) == 960 and gd.item_count(252) == 1000
    assert gd.currency()['diamond'] == 500
    assert sum(gd.item_count(i) - before[i] for i in blue) == 4
    assert gd.item_count(253) == gd.item_count(254) == 0
    assert S.bought(3101003) == 4
    assert {op for op, *_ in pushes}.issuperset({20007, 20105})
    assert S.client_rows(product_ids=[3101003])[0]['iHasBuyNum'] == 4
    before = {i: gd.item_count(i) for i in blue | red}
    code, _pushes, label = buy(3101004, cost=252)
    assert code == 0, label
    assert gd.item_count(252) == 994 and gd.currency()['diamond'] == 500
    assert sum(gd.item_count(i) - before[i] for i in red) == 1
    print('PASS: real 11755, four boxes give four tokens, red/blue official pools, no diamond charge')

    snapshot = copy.deepcopy(gd.doc())
    for pid, n in [(3101004, 1), (3101001, 0), (3101001, 3),
                   (9970020, 1), (3101006, 1)]:
        code, pushes, label = buy(pid, n)
        assert code != 0 and not pushes, (pid, n, label)
        assert gd.doc() == snapshot
    gd.add_item(251, -gd.item_count(251))
    snapshot = copy.deepcopy(gd.doc())
    code, pushes, label = buy(3101001)
    assert code == 1012 and not pushes, label
    assert gd.doc() == snapshot
    gd.add_item(251, 1000)
    snapshot = copy.deepcopy(gd.doc())
    with patch.object(S, 'grant', side_effect=RuntimeError('injected failure')):
        code, pushes, label = buy(3101001)
    assert code != 0 and not pushes and gd.doc() == snapshot
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: buy(3101001, cost=251), range(8)))
    assert sum(code == 0 for code, _pushes, _label in results) == 2
    assert gd.item_count(251) == 988 and S.bought(3101001) == 2
    future = S._period_end('month') + 1
    assert S.bought(3101003, future) == 0
    assert S.left(3101003, future) == 99
    print('PASS: limits, unknown/obsolete products, insufficient funds, rollback, concurrency, next month')

    import black_market_handlers as B
    goods = B._make_goods()
    goods[0]['buy_num'] = 1
    untouched = copy.deepcopy(goods[0])
    goods[-1].update(good_id=990020, item_id=70020, number=1)
    gd.flush()
    restored = B._make_goods()
    assert len(restored) == 12 and all(g['good_id'] < 990000 for g in restored)
    assert restored[0] == untouched
    gd.flush()
    saved = json.loads(Path(os.environ['WOR_SAVE_PATH']).read_text(encoding='utf-8'))['player']
    assert saved['shop']['buy']['3101001']['n'] == 2
    assert saved['items']['251'] == gd.item_count(251)
    print('PASS: obsolete BlackMarket offer migration and persisted official purchases')

    lua = (ROOT / '_tools/dwarf_shape_shop_patch.lua').read_text()
    stage = (ROOT / '_tools/stage366.py').read_text(encoding='utf-8')
    assert 'dwarf_shape_shop_patch.lua' in stage and '3101001,3101005' in lua
    assert 'shape_catalog_patch.lua' in stage
    assert 'mall_native_offer_patch()' in stage
    assert 'WOR_SAVE_PATH' in stage
    assert 'RefreshVisiable(251,252)' in lua
    assert '9970000' not in lua and 'iNum=100' not in lua
    assert 'ResourceLocationHelper' not in lua and 'Shader' not in lua
    assert "sprites[i].name=='tavern_shop_btn_tob_10'" in lua
    assert 'image.rectTransform.sizeDelta=U.Vector2(52,47)' in lua
    assert 'labels[i].gameObject:SetActive(false)' in lua
    assert 'shape_material_access_patch.lua' not in stage
    assert 'black_market_shape_patch.lua' not in stage
    print('PASS: native shop controls, official item sources, no shared rendering-resource changes')


if __name__ == '__main__':
    main()
