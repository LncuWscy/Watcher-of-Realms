"""Exercise native tablet details and the real 10603/10605/30203 lifecycle."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import expedition_battle as battle
import expedition_slabs as slabs
import gamedata
import gallery_bossrush as old
import handlers
import proto2
import state
from sdp import parse_struct


def value(body, *tags):
    fields = parse_struct(body)[0][0].value
    for index, tag in enumerate(tags):
        field = next((f for f in fields if f.tag == tag), None)
        if field is None:
            return None
        if index == len(tags) - 1:
            return field.value
        fields = field.value


class TabletBattleTests(unittest.TestCase):
    def setUp(self):
        self.player = gamedata._defaults()
        self.player['stages'] = {'1007009': 3}
        self.ctx = {'seq': 100}
        for p in (patch.object(gamedata, '_D', self.player),
                  patch.object(state, '_data', state._defaults()),
                  patch.object(state, '_loaded', True), patch.object(gamedata, 'flush'),
                  patch('quest_taps.emit'),
                  patch.object(gamedata, 'team', return_value=(1, [[100001, 1, 0]])),
                  patch.object(gamedata, 'hero_fights', return_value=[{
                      'iHeroId': 100001, 'iBaseId': 2001, 'iPower': 1000, 'mAttr': {}}]),
                  patch.object(gamedata, 'spend_stage_energy', return_value={'ok': True}),
                  patch.object(handlers, '_apply_team_battle_context', return_value=({}, {})),
                  patch('union_battle.start', return_value=None),
                  patch('titan_ruins.start', return_value=None),
                  patch('two_heads.start', return_value=None), patch('gallery_war.start'),
                  patch('bossbook.start'), patch('best_records.team_snapshot', return_value=[])):
            p.start()
            self.addCleanup(p.stop)
        self.key = {'itemId': 56009, 'used': 0, 'percent': 0, 'sourceItemId': 56307}
        battle.state()['keys']['41'] = self.key

    def start(self, kid=41, stage=4809009, scene=0, fresh=True):
        if fresh:
            self.ctx['seq'] += 1
        self.ctx.pop('response_code', None)
        self.ctx['cs'] = proto2.enc_wrap(10603, {'iStageId': stage,
            'uiExpeditionKeyId': kid, 'iFightSceneType': scene})
        return handlers.h_stage_start(self.ctx)[0]

    def finish(self, wave=4, percent=4500, score=0, uid=None, stage=4809009, killed=None):
        self.ctx.pop('response_code', None)
        self.ctx['cs'] = proto2.enc_wrap(10605, {'stCS': {
            'iStageId': stage, 'iFightUid': uid or self.ctx['fight']['uid'],
            'iScore': score, 'uiExpeditionPassWave': wave,
            'uiExpeditionFinishPercentage': percent, 'vMonsterDropKilled': killed or []}})
        return handlers.h_stage_finish(self.ctx)[0]

    def test_old_instances_get_persistent_real_affixes_and_typed_containers(self):
        row = old.expedition_key_row(41, self.key)
        original = copy.deepcopy(self.key)
        self.assertTrue(row['vDifficultyId'])
        self.assertTrue(all(i in slabs.difficulties() for i in row['vDifficultyId']))
        self.assertTrue(row['mWaveReward'])
        wire = proto2.enc_wrap(20246, {'vExpeditionKeyList': [row]})
        self.assertEqual(parse_struct(wire)[1], len(wire))
        self.assertEqual(old.expedition_key_row(41, self.key), row)
        self.assertEqual(self.key, original)
        self.assertEqual(self.key['used'], 0)

    def test_all_configured_tablets_have_real_affixes_and_reward_waves(self):
        for iid, cfg in slabs.containers().items():
            row = {'itemId': iid}
            slabs.repair(row)
            with self.subTest(item=iid):
                self.assertTrue(row['difficultyIds'])
                if not cfg['m_HideUI']:
                    self.assertTrue(row['waveReward'])
                self.assertTrue(all(i in slabs.difficulties() for i in row['difficultyIds']))

    def test_owned_tablet_enters_without_six_unrelated_stage_clears(self):
        body = self.start()
        self.assertIsNone(self.ctx.get('response_code'))
        self.assertEqual(value(body, 1, 32), 41)
        self.assertEqual(value(body, 1, 43), 56009)
        self.assertEqual([f.value for f in value(body, 1, 28)[1]], self.key['difficultyIds'])
        self.assertTrue(value(body, 1, 31))
        self.assertEqual(self.key['used'], 1)
        self.assertEqual(battle.state()['challengeTimes'], 0)

    def test_unknown_key_wrong_stage_and_campaign_gate_spend_nothing(self):
        for kid, stage in ((999, 4809009), (41, 4008019)):
            self.start(kid, stage)
            self.assertEqual(self.ctx.get('response_code'), 1200)
            self.assertEqual(self.key['used'], 0)
        self.player['stages'].clear()
        self.start()
        self.assertEqual(self.key['used'], 0)
        self.assertEqual(self.ctx['response_code'], 1200)

    def test_duplicate_start_charges_only_once_even_last_energy(self):
        self.key['used'] = old.key_durability(56009) - 1
        first = self.start()
        second = self.start(fresh=False)
        self.assertEqual(first, second)
        self.assertEqual(self.key['used'], 20)
        self.assertIsNone(self.ctx.get('response_code'))

    def test_no_restart_or_sweep_and_no_daily_one_limit(self):
        self.start(scene=2)
        self.assertEqual(self.ctx['response_code'], 1200)
        self.assertEqual(self.key['used'], 0)
        self.start()
        self.ctx['cs'] = proto2.enc_wrap(10617, {'iStageId': 4809009})
        handlers.h_stage_restart(self.ctx)
        self.assertEqual(self.ctx['response_code'], 1200)
        self.assertEqual(self.key['used'], 1)

    def test_loss_and_quit_preserve_actual_waves_without_credit_until_claim(self):
        self.start()
        before = copy.deepcopy(self.player.get('items'))
        body = self.finish(wave=4, percent=4200)
        self.assertIsNone(self.ctx.get('response_code'))
        self.assertTrue(value(body, 1, 39))
        expected = battle.merge((r['iID'], r['iNum']) for w, rows in self.key['waveReward'].items()
                               if int(w) <= 4 for r in rows)
        self.assertEqual(self.key['lastTimeReward'], expected)
        self.assertEqual(self.key['percent'], 4200)
        self.assertEqual(self.player.get('items'), before)
        self.assertEqual(self.key['used'], 1)
        self.assertEqual(battle.state()['challengeTimes'], 0)

    def test_abandon_keeps_energy_balance_and_allows_another_attempt(self):
        self.start()
        self.finish()
        self.assertTrue(battle.draw(41, True, self.ctx)['ok'])
        self.assertEqual(self.key['used'], 1)
        self.assertEqual(battle.state()['challengeTimes'], 0)
        self.start()
        self.assertIsNone(self.ctx.get('response_code'))
        self.assertEqual(self.key['used'], 2)

    def test_claim_consumes_one_tablet_and_never_double_grants(self):
        self.start()
        self.finish()
        result = battle.draw(41, False, self.ctx)
        self.assertTrue(result['ok'])
        self.assertTrue(result['waveRewards'])
        self.assertNotIn('41', battle.state()['keys'])
        self.assertEqual(battle.state()['challengeTimes'], 1)
        before = copy.deepcopy(self.player.get('items'))
        self.assertFalse(battle.draw(41, False, self.ctx)['ok'])
        self.assertEqual(self.player.get('items'), before)

    def test_giveup_with_no_energy_consumes_but_never_grants_rewards(self):
        self.key['used'] = 19
        self.start()
        self.finish()
        result = battle.draw(41, True, self.ctx)
        self.assertEqual(result['rewards'], [])
        self.assertEqual(result['removed'], [41])
        self.assertEqual(battle.state()['challengeTimes'], 1)

    def test_finish_retries_are_idempotent_and_changed_or_unknown_rejected(self):
        self.start()
        body = self.finish()
        self.assertEqual(self.finish(), body)
        pending = copy.deepcopy(self.key['pending'])
        self.finish(wave=6)
        self.assertEqual(self.ctx['response_code'], 1200)
        self.assertEqual(self.key['pending'], pending)
        self.finish(uid=999)
        self.assertEqual(self.ctx['response_code'], 1200)

    def test_unplayed_claim_rejected_and_pending_rewards_block_new_attempt(self):
        self.assertFalse(battle.draw(41)['ok'])
        self.start()
        self.finish()
        self.start()
        self.assertEqual(self.ctx['response_code'], 1200)
        self.assertEqual(self.key['used'], 1)

    def test_month_200_limit_and_reset_preserve_key_energy(self):
        e = battle.reset_month()
        e['challengeTimes'] = 200
        self.start()
        self.assertEqual(self.ctx['response_code'], 1200)
        e['nextReset'] = 1
        self.start()
        self.assertIsNone(self.ctx.get('response_code'))
        self.assertEqual(e['challengeTimes'], 0)
        self.assertEqual(self.key['used'], 1)

    def test_destroy_has_no_rewards_or_monthly_consumption(self):
        self.ctx['cs'] = proto2.enc_wrap(30207, {'vKeyUidList': [41]})
        old.h_expedition_decompose(self.ctx)
        self.assertNotIn('41', battle.state()['keys'])
        self.assertEqual(battle.state()['challengeTimes'], 0)
        self.assertFalse(self.player.get('items'))

    def test_molten_rock_level_two_is_destroyable(self):
        self.key['itemId'] = 56106
        self.assertTrue(old.key_can_destroy(56106))
        self.ctx['cs'] = proto2.enc_wrap(30207, {'vKeyUidList': [41]})
        old.h_expedition_decompose(self.ctx)
        self.assertNotIn('41', battle.state()['keys'])
        self.assertEqual(self.ctx['t9_expedition']['delete'], [41])

    def test_pending_rewards_and_modifiers_survive_json_reload(self):
        self.start()
        self.finish()
        original = copy.deepcopy(battle.state())
        restored = json.loads(json.dumps(self.player))
        self.player.clear()
        self.player.update(restored)
        self.assertEqual(battle.state(), original)
        self.assertTrue(battle.draw(41)['ok'])

    def test_special_chest_requires_reported_kill_and_actual_monster(self):
        self.key.update(itemId=56001, difficultyIds=[6001, 7001, 99101])
        self.start(stage=4809001)
        self.assertIn('34066', self.key['monsterSpecialReward'])
        self.finish(wave=0, percent=1000, stage=4809001,
                    killed=[{'iID': 34066, 'iNum': 1}])
        sources = self.key['lastTimeReward']
        self.assertEqual(sources, [{'iID': 58021, 'iNum': 1}])
        self.assertEqual(self.key['pending']['waves'][0]['stSource']['iID'], 58021)

    def test_battle_without_goblin_does_not_award_special_preview_chest(self):
        self.key.update(itemId=56001, difficultyIds=[6001, 7001, 99107])
        self.start(stage=4809001)
        self.assertEqual(self.key['monsterSpecialReward'], {})
        self.finish(wave=0, percent=1000, stage=4809001,
                    killed=[{'iID': 34066, 'iNum': 999}])
        self.assertEqual(self.key['lastTimeReward'], [])

    def test_batch_has_typed_rewards_and_updates_giveup_beside_claim(self):
        self.start()
        self.finish()
        battle.state()['keys']['42'] = copy.deepcopy(self.key)
        self.ctx['cs'] = proto2.enc_wrap(30209, {'vDrawList': [41, 41], 'vGiveUpList': [42]})
        body, _ = old.h_expedition_batch(self.ctx)
        self.assertTrue(value(body, 0))
        pushes = old.pushes(30209, self.ctx)
        self.assertIn(20247, [op for op, body, label in pushes])
        self.assertIn(20246, [op for op, body, label in pushes])
        self.assertEqual(battle.state()['challengeTimes'], 1)
        self.assertNotIn('41', battle.state()['keys'])
        self.assertNotIn('pending', battle.state()['keys']['42'])

    def test_199th_counter_allows_only_one_more_consumption(self):
        battle.reset_month()['challengeTimes'] = 199
        self.start()
        self.finish()
        self.assertTrue(battle.draw(41)['ok'])
        self.assertEqual(battle.state()['challengeTimes'], 200)
        battle.state()['keys']['42'] = {'itemId': 56009, 'used': 0}
        self.start(kid=42)
        self.assertEqual(self.ctx['response_code'], 1200)
        self.assertEqual(battle.state()['keys']['42']['used'], 0)

    def test_old_valid_modifiers_are_not_rerolled_during_repair(self):
        self.key['difficultyIds'] = [6001, 7001]
        slabs.repair(self.key)
        self.assertEqual(self.key['difficultyIds'], [6001, 7001])


if __name__ == '__main__':
    unittest.main(verbosity=2)
