"""Workshop dispatch, wire packets and actual reload, using a private fresh save."""
import copy
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
TEMP = tempfile.TemporaryDirectory(prefix='wor_workshop_regression_')
os.environ['WOR_SAVE_PATH'] = str(Path(TEMP.name) / 'save.json')
os.environ['WOR_INF'] = '0'
sys.path.insert(0, str(ROOT / 'WOR_Offline/server'))

import equip_store as S
import equip_workshop as W
import gamedata as G
import handlers as H
import proto2
from sdp import parse_struct
import state


def call(op, values=None, code=0):
    context = {}
    body, label = H.dispatch(op, cs=proto2.enc_wrap(op, values or {}), ctx=context)
    assert context.get('response_code', 0) == code, (op, label, context)
    assert parse_struct(body)[1] == len(body)
    pushes = H.post_push(context, op)
    for _op, payload, _label in pushes:
        assert parse_struct(payload)[1] == len(payload)
    return body, pushes


def reload():
    G.flush()
    state.load(state.SAVE_PATH)
    G._D = None
    G.load()


def main():
    G.load()
    G.seed_heroes()
    G.doc()['equips'] = []
    G.set_currency(coin=10000000)
    for iid in (3502, 3508, 10005, 10006, 10007, 10009, 10010, 10011, 10016, 3706):
        G.add_item(iid, 100)
    for op, values in ((21339, {'iForgeId': 102, 'iNum': 1}), (21341, {'iItemId': 3706})):
        _body, pushes = call(op, values)
        assert any(code == 20114 for code, _raw, _label in pushes)
    uids = [e['iItemUid'] for e in G.equips()]
    reload()
    assert [e['iItemUid'] for e in G.equips()] == uids
    assert G.item_count(3502) == 80 and G.item_count(3706) == 99
    print('PASS forge/identify dispatch: distinct persisted equipment UIDs, authoritative equipment/material pushes')

    for item, star, op, values, choose, kind in (
            (711001, 6, 21335, {'iReforgeType': 7}, 21337, 'recast'),
            (711001, 6, 21001, {}, 21041, 'advance'),
            (711021, 8, 21003, {}, 21043, 'effect'),
            (711021, 8, 21007, {}, 21009, 'vice')):
        equip = S.create(item, star=star, level=16)
        uid = equip['iItemUid']
        args = dict(values, **({'iEquipUid': uid} if op == 21335 else {'uiEquipUid': uid}))
        if kind == 'vice':
            args['uiAttrId'] = equip['vViceAttrList'][0]['iPoolId']
        call(op, args)
        expected = copy.deepcopy(W.pending())
        assert expected['kind'] == kind
        reload()
        assert W.pending() == expected
        body, _pushes = call(21321)
        assert parse_struct(body)[1] == len(body)
        _body, pushes = call(choose, {'bTheNewOne': 1})
        assert not W.pending()
        assert any(code == 20114 for code, _raw, _label in pushes)
        accepted = copy.deepcopy(S.by_uid(uid))
        reload()
        assert S.by_uid(uid) == accepted
        before = copy.deepcopy(G.doc())
        call(choose, {'bTheNewOne': 1}, code=1)
        # post_push also advances the independent stamina/event clocks.
        changed = {k for k in set(before) | set(G.doc()) if before.get(k) != G.doc().get(k)}
        assert not changed - {'energy_at', 'native_events'}, changed
    print('PASS all four preview families: real disk reload, GetList recovery, fresh-connection accept and replay rejection')

    equip = S.create(711001, star=6, level=16)
    call(21001, {'uiEquipUid': equip['iItemUid']})
    gold, gems = G.currency()['coin'], G.item_count(10009)
    original = copy.deepcopy(equip)
    reload()
    call(21041, {'bTheNewOne': 0})
    assert S.by_uid(equip['iItemUid']) == original
    assert G.currency()['coin'] == gold and G.item_count(10009) == gems
    call(21031, {'iBeginLv': 12, 'bWork': 1})
    reload()
    assert W.settings() == {'iBeginLv': 12, 'bWork': 1}
    print('PASS discard and enhancement settings persist without refunding paid attempts or altering old equipment')
    print('ALL PASS (fresh temporary save, no running server/client)')


if __name__ == '__main__':
    main()
