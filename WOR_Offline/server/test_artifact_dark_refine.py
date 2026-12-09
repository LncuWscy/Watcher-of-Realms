"""First dark-refine contract, paid-result recovery, choices and persistence."""
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import artifact_handlers as H
import artifact_proto as P
import artifact_store as S
import gamedata as G
import proto2
import state
from sdp import parse_struct


def decode_update_artifact(body):
    fields, used = parse_struct(body)
    assert used == len(body)
    rows = next(f for f in fields[0].value if f.tag == 0).value[1]
    names = ('iItemUid', 'iItemId', 'iStageLvl', 'iLevel', 'iHeroId',
             'vRefineAttrs', 'vDarkAttrs', 'vTmpDarkAttrs')
    out = {}
    for field in rows[0].value:
        if field.tag < 5:
            out[names[field.tag]] = int(field.value)
        else:
            out[names[field.tag]] = [
                {('uiAttrId', 'uiValue')[f.tag]: int(f.value) for f in row.value}
                for row in field.value[1]]
    return out


class ArtifactDarkRefineTests(unittest.TestCase):
    def setUp(self):
        self.player = G._defaults()
        self.player.update(heroes=[], artifacts=[], tutorial_mode=False, skip_stage1=False)
        self.player['currency']['coin'] = 1000000
        self.player['items']['10014'] = 100
        self.real_flush = G.flush
        for item in (patch.object(G, '_D', self.player),
                     patch.object(state, '_data', state._defaults()),
                     patch.object(state, '_loaded', True), patch.object(G, 'flush'),
                     patch('quest_taps.emit'), patch.dict(os.environ, {'WOR_FREE_ARTIFACT': '0'})):
            item.start()
            self.addCleanup(item.stop)
        self.artifact = S.create(213101, level=25, stage_lvl=5)

    def roll(self, result=None):
        ctx = {'cs': proto2.enc_wrap(21867, {'uiItemUid': self.artifact['iItemUid']})}
        with patch.object(H.SY, 'dark_roll', return_value=result or [(24, 951)]):
            body, label = H.h_dark_refine(ctx)
        return ctx, body, label

    def choose(self, take_new):
        ctx = {'cs': proto2.enc_wrap(21869, {'uiItemUid': self.artifact['iItemUid'],
                                          'bTheNewOne': take_new})}
        H.h_dark_refine_choose(ctx)
        return ctx

    def test_first_roll_applies_and_charges_once(self):
        ctx, _, label = self.roll()
        self.assertEqual(self.artifact['vDarkAttrs'], [{'uiAttrId': 24, 'uiValue': 951}])
        self.assertFalse(self.artifact['vTmpDarkAttrs'])
        self.assertEqual(G.currency()['coin'], 900000)
        self.assertEqual(G.item_count(10014), 99)
        self.assertIn('first applied', label)
        body = next(body for op, body, _ in H.pushes(21867, ctx) if op == 20152)
        wire = decode_update_artifact(body)
        self.assertEqual(wire['vDarkAttrs'], self.artifact['vDarkAttrs'])
        self.assertNotIn('vTmpDarkAttrs', wire)

    def test_first_roll_refreshes_the_worn_hero(self):
        self.artifact['iHeroId'] = 115104
        ctx, _, _ = self.roll()
        self.assertEqual(ctx['artifact_hero_refresh'], [115104])

    def test_later_roll_preserves_old_and_waits_for_choice(self):
        self.roll()
        old = copy.deepcopy(self.artifact['vDarkAttrs'])
        ctx, _, _ = self.roll([(13, 595)])
        self.assertEqual(self.artifact['vDarkAttrs'], old)
        self.assertEqual(self.artifact['vTmpDarkAttrs'], [{'uiAttrId': 13, 'uiValue': 595}])
        self.assertNotIn('artifact_hero_refresh', ctx)
        self.assertEqual(G.currency()['coin'], 800000)

    def test_pending_result_retry_does_not_charge_or_reroll(self):
        self.roll()
        self.roll([(13, 595)])
        expected = copy.deepcopy(self.artifact)
        G.currency()['coin'] = 0
        with patch.object(H.SY, 'dark_roll', side_effect=AssertionError('rerolled pending result')):
            ctx = {'cs': proto2.enc_wrap(21867, {'uiItemUid': self.artifact['iItemUid']})}
            H.h_dark_refine(ctx)
        self.assertEqual(self.artifact, expected)
        self.assertNotIn('response_code', ctx)
        self.assertNotIn('artifact_cost', ctx)
        self.assertEqual(G.currency()['coin'], 0)
        self.assertEqual(G.item_count(10014), 98)

    def test_accept_and_repeated_confirmation_do_not_charge_again(self):
        self.roll()
        self.roll([(13, 595)])
        self.choose(True)
        self.assertEqual(self.artifact['vDarkAttrs'], [{'uiAttrId': 13, 'uiValue': 595}])
        self.assertFalse(self.artifact['vTmpDarkAttrs'])
        expected = copy.deepcopy(self.artifact)
        self.choose(True)
        self.assertEqual(self.artifact, expected)
        self.assertEqual(G.currency()['coin'], 800000)

    def test_reject_preserves_old_and_clears_pending_in_real_wire_update(self):
        self.roll()
        old = copy.deepcopy(self.artifact['vDarkAttrs'])
        self.roll([(13, 595)])
        ctx = self.choose(False)
        body = next(body for op, body, _ in H.pushes(21869, ctx) if op == 20152)
        self.assertEqual(decode_update_artifact(body)['vDarkAttrs'], old)
        self.assertNotIn('vTmpDarkAttrs', decode_update_artifact(body))
        self.assertFalse(self.artifact['vTmpDarkAttrs'])

    def test_old_first_candidate_is_recovered_without_changing_other_fields(self):
        self.artifact['vTmpDarkAttrs'] = [{'uiAttrId': 24, 'uiValue': 951}]
        before = copy.deepcopy(self.artifact)
        before.pop('vTmpDarkAttrs')
        self.assertTrue(S.repair_first_dark_refine(self.artifact))
        after = copy.deepcopy(self.artifact)
        self.assertEqual(after.pop('vDarkAttrs'), [{'uiAttrId': 24, 'uiValue': 951}])
        self.assertEqual(after.pop('vTmpDarkAttrs'), [])
        self.assertEqual(after, before)
        self.assertFalse(S.repair_first_dark_refine(self.artifact))

    def test_old_first_candidate_retry_recovers_original_roll_without_payment(self):
        self.artifact['vTmpDarkAttrs'] = [{'uiAttrId': 13, 'uiValue': 595}]
        ctx, _, _ = self.roll([(24, 1490)])
        self.assertEqual(self.artifact['vDarkAttrs'], [{'uiAttrId': 13, 'uiValue': 595}])
        self.assertNotIn('artifact_cost', ctx)
        self.assertEqual(G.currency()['coin'], 1000000)

    def test_old_first_candidate_survives_a_legacy_keep_old_confirmation(self):
        self.artifact['vTmpDarkAttrs'] = [{'uiAttrId': 13, 'uiValue': 595}]
        self.choose(False)
        self.assertEqual(self.artifact['vDarkAttrs'], [{'uiAttrId': 13, 'uiValue': 595}])
        self.assertFalse(self.artifact['vTmpDarkAttrs'])

    def test_existing_replacement_is_not_auto_accepted_by_save_repair(self):
        self.artifact['vDarkAttrs'] = [{'uiAttrId': 24, 'uiValue': 951}]
        self.artifact['vTmpDarkAttrs'] = [{'uiAttrId': 13, 'uiValue': 595}]
        expected = copy.deepcopy(self.artifact)
        self.assertFalse(S.repair_first_dark_refine(self.artifact))
        self.assertEqual(S.repair()['first_dark_refine'], 0)
        self.assertEqual(self.artifact, expected)

    def test_invalid_or_ambiguous_candidates_are_preserved(self):
        for value in ([{'uiAttrId': 999999, 'uiValue': 951}],
                      [{'uiAttrId': 24, 'uiValue': 999999}], [{'bad': 1}],
                      [{'uiAttrId': 24, 'uiValue': 951}] * 2):
            with self.subTest(candidate=value):
                self.artifact['vTmpDarkAttrs'] = copy.deepcopy(value)
                before = copy.deepcopy(self.artifact)
                self.assertFalse(S.repair_first_dark_refine(self.artifact))
                self.assertEqual(self.artifact, before)

    def test_failed_payment_and_empty_roll_do_not_change_inventory(self):
        G.currency()['coin'] = 0
        before = copy.deepcopy(self.player)
        ctx, _, _ = self.roll()
        self.assertEqual(ctx['response_code'], 1)
        self.assertEqual(self.player, before)
        G.currency()['coin'] = 1000000
        before = copy.deepcopy(self.player)
        ctx = {'cs': proto2.enc_wrap(21867, {'uiItemUid': self.artifact['iItemUid']})}
        with patch.object(H.SY, 'dark_roll', return_value=[]):
            H.h_dark_refine(ctx)
        self.assertEqual(ctx['response_code'], 1)
        self.assertEqual(self.player, before)

    def test_load_path_repairs_first_candidate_refreshes_owner_and_is_idempotent(self):
        self.player['heroes'] = [{'iHeroId': 115104, 'iBaseId': 2001, 'iPower': 1}]
        self.artifact.update(iHeroId=115104, vTmpDarkAttrs=[{'uiAttrId': 24, 'uiValue': 951}])
        with patch('hero_growth._refresh_power') as refresh:
            G._repair_artifacts_safe(self.player)
            G._repair_artifacts_safe(self.player)
        refresh.assert_called_once_with(self.player['heroes'][0])
        self.assertFalse(self.artifact['vTmpDarkAttrs'])
        payload = H.login_payload()[1]
        self.assertEqual(decode_update_artifact(payload)['vDarkAttrs'], self.artifact['vDarkAttrs'])
        self.assertEqual(G.currency()['coin'], 1000000)

    def test_choices_and_recovered_first_roll_survive_actual_save_reload(self):
        for initial in (True, False):
            with self.subTest(first=initial):
                self.artifact.pop('vDarkAttrs', None)
                self.artifact['vTmpDarkAttrs'] = [{'uiAttrId': 24, 'uiValue': 951}]
                if initial:
                    G._repair_artifacts_safe(self.player)
                else:
                    self.artifact['vDarkAttrs'] = [{'uiAttrId': 13, 'uiValue': 595}]
                    self.choose(True)
                with tempfile.TemporaryDirectory(prefix='artifact-dark-') as temp:
                    path = str(Path(temp) / 'save.json')
                    with patch.object(state, 'SAVE_PATH', path), patch.object(G, 'flush', self.real_flush):
                        state.mark_dirty()
                        G.flush()
                    saved = json.loads(Path(path).read_text(encoding='utf-8'))['player']
                row = saved['artifacts'][0]
                self.assertEqual(row['vDarkAttrs'], [{'uiAttrId': 24, 'uiValue': 951}])
                self.assertFalse(row['vTmpDarkAttrs'])
                self.assertEqual(saved['currency']['coin'], 1000000)

    def test_real_player_load_migrates_paid_first_result_and_does_not_reopen_it(self):
        self.artifact['vTmpDarkAttrs'] = [{'uiAttrId': 24, 'uiValue': 951}]
        with tempfile.TemporaryDirectory(prefix='artifact-dark-load-') as temp:
            path = Path(temp) / 'save.json'
            saved = state._defaults()
            saved['player'] = copy.deepcopy(self.player)
            path.write_text(json.dumps(saved), encoding='utf-8')
            with patch.object(state, 'SAVE_PATH', str(path)), patch.object(G, 'flush', self.real_flush):
                for _ in range(2):
                    G._D = None
                    state.load(str(path))
                    G.load()
                    row = S.by_uid(self.artifact['iItemUid'])
                    self.assertEqual(row['vDarkAttrs'], [{'uiAttrId': 24, 'uiValue': 951}])
                    self.assertFalse(row['vTmpDarkAttrs'])
                    self.assertEqual(G.currency()['coin'], 1000000)
                    G.flush()


if __name__ == '__main__':
    unittest.main(verbosity=2)
