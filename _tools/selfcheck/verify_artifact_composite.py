"""Artifact draw, legacy-save, and reward UID regression on a temporary save."""
import copy
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'WOR_Offline/server'))
TEMP = tempfile.TemporaryDirectory(prefix='wor_artifact_composite_')
os.environ['WOR_SAVE_PATH'] = str(Path(TEMP.name) / 'save.json')

import artifact_handlers as H
import artifact_proto as P
import artifact_store as S
import artifact_sys as SY
import gamedata as G
import proto2
import quest_progress
import state
from sdp import parse_struct


def reward_rows(body):
    parsed, used = parse_struct(body)
    assert used == len(body)
    rows = next(f for f in parsed[0].value if f.tag == 0).value[1]
    return [{('iID', 'iNum', 'iParam')[f.tag]: int(f.value)
             for f in row.value} for row in rows]


def main():
    G.load()
    legacy = {'iItemUid': 1, 'iItemId': 200101, 'iStageLvl': 0,
              'iLevel': 1, 'iHeroId': 0, 'bLocked': 0}
    G.artifacts()[:] = [copy.deepcopy(legacy)]
    G.doc().setdefault('next_uid', {})['artifact'] = 2
    for frag in (6054, 6057):
        G.add_item(frag, 10000 - G.item_count(frag))
    records = []
    original_record = quest_progress.record
    quest_progress.record = lambda event, count, **kw: records.append((event, count, kw))
    fixtures = []
    try:
        # The second batch forces duplicate item IDs to test per-instance binding.
        # 6054 uses 20 fragments per item and the live client sends 100 for a
        # valid five-item request; do not infer a global batch size from 6057.
        for frag, cost, count, same_item in ((6054, 20, 1, False),
                                             (6054, 100, 5, False),
                                             (6057, 400, 10, True),
                                             (6057, 40, 1, False),
                                             (6057, 400, 10, False),
                                             (6057, 2000, 50, True),
                                             (6057, 2000, 50, False)):
            balance, before = G.item_count(frag), len(G.artifacts())
            original_pick = SY.composite_pick
            if same_item:
                SY.composite_pick = lambda _: 200101
            try:
                ctx = {'cs': proto2.enc_wrap(21863, {'iFragmentItem': frag, 'iCostNum': cost})}
                body, label = H.h_composite(ctx)
            finally:
                SY.composite_pick = original_pick
            made = G.artifacts()[before:]
            rows = reward_rows(body)
            assert G.item_count(frag) == balance - cost, label
            assert len(made) == len(rows) == count, label
            assert len({a['iItemUid'] for a in made}) == count
            for row, artifact in zip(rows, made):
                assert row['iNum'] == 1
                assert row['iParam'] * (1 << 32) + row['iID'] == artifact['iItemUid']
                assert S.by_uid(artifact['iItemUid']) is artifact
            assert records[-1] == ('artifact_craft', count, {'fragment_id': frag})
            pushes = H.pushes(21863, ctx)
            assert [p[0] for p in pushes] == [20152, 20007]
            assert not H.pushes(21863, ctx)
            assert G.artifacts()[0] == legacy
            fixtures.append({'artifacts': copy.deepcopy(made), 'rewards': rows})
            print('PASS: fragment=%d cost=%d count=%d same_item=%s' %
                  (frag, cost, count, same_item))

        snapshot = copy.deepcopy(G.artifacts())
        balance = G.item_count(6057)
        for cost in (-40, 0, 1, 39, 41, 2040, 400000):
            ctx = {'cs': proto2.enc_wrap(21863, {'iFragmentItem': 6057, 'iCostNum': cost})}
            body, label = H.h_composite(ctx)
            assert G.artifacts() == snapshot and G.item_count(6057) == balance, label
            assert not H.pushes(21863, ctx)
        assert [row[1] for row in records if row[0] == 'artifact_craft'] == [1, 5, 10, 1, 10, 50, 50]
        print('PASS: invalid requests do not change artifacts, balance, or quest progress')

        S.repair()
        assert G.artifacts()[0] == legacy
        next_before = G.doc()['next_uid']['artifact']
        persisted = copy.deepcopy(G.artifacts())
        G.flush()
        state._data = None
        state._loaded = False
        G._D = None
        G.load()
        assert G.artifacts() == persisted and G.artifacts()[0] == legacy
        assert G.doc()['next_uid']['artifact'] == next_before
        new_artifact = S.create(200101)
        assert new_artifact['iItemUid'] >= next_before
        assert new_artifact['iItemUid'] not in {a['iItemUid'] for a in persisted}
        print('PASS: save/reload preserves the existing UID=1 artifact and new packed UIDs')
    finally:
        quest_progress.record = original_record

    if len(sys.argv) > 1:
        target = Path(sys.argv[1])
        target.write_text('return ' + lua(fixtures), encoding='ascii')
        print('FIXTURE: %s' % target)
    print('ALL PASS (temporary save only)')


def lua(value):
    if isinstance(value, list):
        return '{' + ','.join(lua(v) for v in value) + '}'
    if isinstance(value, dict):
        return '{' + ','.join('[%s]=%s' % (json.dumps(k), lua(v))
                              for k, v in value.items()) + '}'
    return json.dumps(value)


if __name__ == '__main__':
    main()
