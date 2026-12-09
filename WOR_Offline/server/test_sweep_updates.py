"""Sweep updates keep rewards while avoiding unchanged hero/table refreshes."""
import unittest
from unittest.mock import patch

import equip_drop
import gamedata
import handlers
import state
from sdp import parse_struct


class SweepUpdateTests(unittest.TestCase):
    def setUp(self):
        self.player = gamedata._defaults()
        self.player['stages'] = {'4008020': 3}
        self.hero = {'iHeroId': 100001, 'iBaseId': 2001, 'iLevel': 60,
                     'iExp': 0, 'iPower': 123456}
        self.player['heroes'] = [self.hero]
        patches = [patch.object(gamedata, '_D', self.player),
                   patch.object(state, '_data', state._defaults()),
                   patch.object(state, '_loaded', True),
                   patch.object(gamedata, 'flush'),
                   patch.object(gamedata, 'recover_energy', return_value=0),
                   patch('quest_taps.emit')]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)

    def test_experience_without_level_change_preserves_power(self):
        with patch('battle_attr.apply_exp', return_value=(60, 0, 0)), \
                patch('hero_growth._refresh_power') as refresh:
            self.assertEqual(gamedata.add_hero_exp(100001, 1000), (0, 60, 0))
        refresh.assert_not_called()
        self.assertEqual(self.hero['iPower'], 123456)

    def test_level_change_still_refreshes_power(self):
        with patch('battle_attr.apply_exp', return_value=(61, 5, 1)), \
                patch('hero_growth._refresh_power') as refresh:
            self.assertEqual(gamedata.add_hero_exp(100001, 1000), (1, 61, 5))
        refresh.assert_called_once_with(self.hero)

    def test_missing_power_is_repaired_even_without_level_change(self):
        self.hero['iPower'] = 0
        with patch('battle_attr.apply_exp', return_value=(60, 0, 0)), \
                patch('hero_growth._refresh_power') as refresh:
            gamedata.add_hero_exp(100001, 1000)
        refresh.assert_called_once_with(self.hero)

    def finish_pushes(self, scene):
        ctx = {'finish': {'stage': 4008020, 'base': 4008020, 'score': 3,
                         'scene': scene, 'win': True, 'first_clear': False,
                         'exp': [self.hero], 'exp_push': []}}
        return handlers.post_push(ctx, 10605)

    def test_repeat_sweep_pushes_only_changed_stage_and_no_unchanged_hero(self):
        with patch.object(handlers, 'stage_rows', side_effect=AssertionError('full table')):
            pushes = self.finish_pushes(2)
        self.assertNotIn(20008, [op for op, _, _ in pushes])
        body = next(body for op, body, _ in pushes if op == 20275)
        fields = parse_struct(body)[0][0].value
        rows = next(field for field in fields if field.tag == 0).value[1]
        self.assertEqual(len(rows), 1)
        self.assertEqual(next(f.value for f in rows[0].value if f.tag == 0), 4008020)
        self.assertLess(len(body), 100)

    def test_manual_finish_retains_full_stage_refresh(self):
        with patch.object(handlers, 'stage_rows', return_value=[{'iStageId': 4008020}]) as rows:
            self.finish_pushes(0)
        rows.assert_called_once()

    def test_three_equipment_rewards_persist_once_and_all_push_uids(self):
        rolls = [{'item_id': 710801, 'star': 6, 'star_group': 1}] * 3
        made = [{'iItemId': 710801, 'iItemUid': uid, 'iStarLvl': 6} for uid in (101, 102, 103)]
        ctx = {}
        with patch.object(equip_drop, 'roll_equipment', return_value=rolls), \
                patch('equip_store.create', side_effect=made) as create, \
                patch.object(equip_drop.us, 'equip_drop', return_value={}), \
                patch.object(equip_drop.us, 'mark'):
            rewards, _ = equip_drop.on_stage_finish(4008020, 3, ctx)
        self.assertEqual(len(rewards), 3)
        self.assertEqual(ctx['equip_push']['update'], made)
        self.assertTrue(all(call.kwargs['_persist'] is False for call in create.call_args_list))
        gamedata.flush.assert_called_once()


if __name__ == '__main__':
    unittest.main(verbosity=2)
