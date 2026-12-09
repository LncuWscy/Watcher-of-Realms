"""Earned key tokens must become native expedition instances exactly once."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import builders
import equip_drop
import expedition_slabs as slabs
import feature_gates
import gamedata
import handlers
import gallery_bossrush as expedition
import proto2
import state
from sdp import parse_struct


class SlabInventoryTests(unittest.TestCase):
    def setUp(self):
        self.player = gamedata._defaults()
        self.real_flush = gamedata.flush
        for item in (patch.object(gamedata, '_D', self.player),
                     patch.object(state, '_data', state._defaults()),
                     patch.object(state, '_loaded', True),
                     patch.object(gamedata, 'flush'),
                     patch('quest_taps.emit')):
            item.start()
            self.addCleanup(item.stop)

    def keys(self):
        return expedition.expedition()['keys']

    def test_drop_push_creates_instances_not_hidden_item_stacks(self):
        gamedata.add_item(56307, 3)
        pushes = builders.reward_pushes([(56307, 3)])
        self.assertEqual(gamedata.item_count(56307), 0)
        self.assertEqual(len(self.keys()), 3)
        body = next(body for op, body, _ in pushes if op == 20246)
        fields, used = parse_struct(body)
        self.assertEqual(used, len(body))
        rows = fields[0].value[0].value[1]
        self.assertEqual(len(rows), 3)
        for row in rows:
            values = {f.tag: f.value for f in row.value}
            self.assertGreater(values[0], 0)
            container = expedition.key_container(values[1])
            self.assertIn(container['level'], (1, 2))
            self.assertEqual(expedition.key_level_base(container['kind'], container['level'])['bag'], 1)

    def test_migration_is_idempotent_after_json_reload(self):
        self.player['items']['56308'] = 5
        first = slabs.reconcile()
        original = copy.deepcopy(self.keys())
        self.assertEqual(len(first['rows']), 5)
        self.player.clear()
        self.player.update(json.loads(json.dumps(dict(items={'56308': 0},
            meta500={'version': 1, 'dungeon': {'expedition': {'keys': original, 'uidSeq': 5}}}))))
        self.assertEqual(slabs.reconcile()['rows'], [])
        self.assertEqual(self.keys(), original)

    def test_repeated_reward_push_does_not_duplicate_keys(self):
        gamedata.add_item(56312, 2)
        builders.reward_pushes([(56312, 2)])
        again = builders.reward_pushes([(56312, 2)])
        self.assertEqual(len(self.keys()), 2)
        self.assertNotIn(20246, [op for op, _, _ in again])

    def test_full_bag_preserves_pending_tokens_and_existing_progress(self):
        keys = self.keys()
        for uid in range(1, 151):
            keys[str(uid)] = {'itemId': 56001, 'used': 7, 'percent': 50}
        self.player['items']['56307'] = 2
        self.assertEqual(slabs.reconcile()['rows'], [])
        self.assertEqual(gamedata.item_count(56307), 2)
        self.assertEqual(keys['1']['used'], 7)
        del keys['150']
        self.assertEqual(len(slabs.reconcile()['rows']), 1)
        self.assertEqual(gamedata.item_count(56307), 1)
        self.assertEqual(len(keys), 150)

    def test_higher_level_bag_is_used_only_within_the_reward_range(self):
        for uid in range(1, 151):
            self.keys()[str(uid)] = {'itemId': 56001}
        self.player['items']['56308'] = 2
        moved = slabs.reconcile()['rows']
        self.assertEqual(len(moved), 2)
        self.assertTrue(all(expedition.key_container(row['uiItemId'])['level'] == 3 for row in moved))

    def test_direct_key_reward_preserves_its_container_id(self):
        self.player['items']['56009'] = 2
        moved = slabs.reconcile()['rows']
        self.assertEqual([row['uiItemId'] for row in moved], [56009, 56009])
        self.assertEqual(len({row['uiUid'] for row in moved}), 2)

    def test_uid_does_not_collide_with_older_inventory(self):
        self.keys()['900'] = {'itemId': 56001, 'used': 10}
        self.player['items']['56312'] = 1
        moved = slabs.reconcile()['rows']
        self.assertEqual(moved[0]['uiUid'], 901)
        self.assertEqual(self.keys()['900']['used'], 10)

    def test_special_key_ranges_do_not_turn_into_other_key_kinds(self):
        for iid, kind in ((56310, 2), (56311, 2), (56316, 4), (56317, 4)):
            with self.subTest(item=iid):
                self.player['items'][str(iid)] = 1
                moved = slabs.reconcile()['rows']
                self.assertEqual(len(moved), 1)
                self.assertEqual(expedition.key_container(moved[0]['uiItemId'])['kind'], kind)

    def test_boxes_and_marlik_materials_are_not_consumed(self):
        self.player['items'].update({'57014': 2, '35493': 7, '3502': 3})
        self.assertEqual(slabs.reconcile()['rows'], [])
        self.assertEqual(self.player['items'], {'57014': 2, '35493': 7, '3502': 3})

    def test_conversion_preserves_existing_slab_entry_unlock(self):
        self.player['items']['56307'] = 1
        self.assertTrue(feature_gates.has_marlik_slab())
        slabs.reconcile()
        self.assertEqual(gamedata.item_count(56307), 0)
        self.assertTrue(feature_gates.has_marlik_slab())

    def test_login_list_migrates_old_tokens_without_bypassing_training(self):
        self.player['items']['56307'] = 4
        with patch.object(feature_gates, 'expedition_entry_open', return_value=False):
            body, _ = expedition.h_expedition_list({'cs': proto2.enc_wrap(30201, {})})
        self.assertEqual(len(self.keys()), 4)
        self.assertEqual(len(parse_struct(body)[0][0].value), 0)

    def test_native_list_contains_migrated_keys_after_unlock(self):
        self.player['items']['56312'] = 2
        with patch.object(feature_gates, 'expedition_open', return_value=True), \
                patch.object(expedition, 'expedition_open_level', return_value=0):
            payload = expedition.expedition_keys_payload()
        self.assertEqual(len(payload), 2)
        self.assertTrue(all(row['uiItemId'] in {r['m_KeyContainerID'] for r in slabs.candidates(56312)}
                            for row in payload))

    def test_training_does_not_hide_earned_inventory_or_create_starter_keys(self):
        self.player['items']['56312'] = 2
        with patch.object(feature_gates, 'expedition_entry_open', return_value=True), \
                patch.object(feature_gates, 'expedition_open', return_value=False), \
                patch.object(expedition, 'expedition_ensure_keys', side_effect=AssertionError('starter keys')):
            ctx = {}
            body, _ = expedition.h_expedition_list(ctx)
        rows = next(f for f in parse_struct(body)[0][0].value if f.tag == 0).value[1]
        self.assertEqual(len(rows), 2)
        self.assertTrue(ctx['t9_expedition_training'])
        self.assertEqual(len(self.keys()), 2)

    def test_instances_survive_real_save_and_reload(self):
        self.player['items']['56307'] = 3
        slabs.reconcile()
        expected = copy.deepcopy(self.keys())
        with tempfile.TemporaryDirectory(prefix='wor_slab_test_') as folder:
            path = str(Path(folder) / 'save.json')
            with patch.object(state, 'SAVE_PATH', path), \
                    patch.object(gamedata, 'flush', self.real_flush):
                gamedata.flush()
                saved = json.loads(Path(path).read_text(encoding='utf-8'))['player']
        self.assertEqual(saved['meta500']['dungeon']['expedition']['keys'], expected)
        self.assertEqual(saved['items']['56307'], 0)

    def test_equipment_slab_roll_uses_one_thirtieth_boundary_without_extra_nerf(self):
        for sid, iid in ((4008019, 56307), (4008020, 56307), (4008021, 56308)):
            for roll, expected in ((3333333, True), (3333334, False)):
                with self.subTest(stage=sid, roll=roll), patch.object(
                        equip_drop._rng, 'randint', side_effect=lambda lo, hi:
                        roll if hi == 100000000 else lo):
                    rewards = equip_drop.material_rewards_for_stage(sid)
                    self.assertEqual((iid, 1) in rewards, expected)
                    self.assertIsNone(equip_drop.material_chance_ratio(sid, iid))

    def finish_equipment(self, roll):
        self.player.update(stages={'4008021': 3, '1007009': 3}, heroes=[],
                           teams={}, tutorial_mode=False, skip_stage1=False)
        ctx = {'cs': proto2.enc_wrap(10605, {'stCS': {
            'iStageId': 4008021, 'iScore': 3}, 'iFightSceneType': 2})}
        with patch.object(equip_drop._rng, 'randint', side_effect=lambda lo, hi:
                          roll if hi == 100000000 else lo):
            body, _ = handlers.h_stage_finish(ctx)
        return ctx, body

    def test_actual_equipment_finish_and_push_materialize_the_won_slab(self):
        ctx, body = self.finish_equipment(3333333)
        self.assertIn((56308, 1), ctx['finish']['reward'])
        self.assertEqual(gamedata.item_count(56308), 1)
        pushes = handlers.post_push(ctx, 10605)
        self.assertEqual(sum(op == 20246 for op, _, _ in pushes), 1)
        self.assertEqual(len(self.keys()), 1)
        self.assertEqual(gamedata.item_count(56308), 0)
        self.assertNotIn(20246, [op for op, _, _ in handlers.post_push(ctx, 10605)])
        self.assertEqual(len(self.keys()), 1)
        self.assertEqual(parse_struct(body)[1], len(body))

    def test_actual_equipment_finish_does_not_turn_a_missed_roll_into_a_slab(self):
        ctx, _ = self.finish_equipment(3333334)
        self.assertNotIn((56308, 1), ctx['finish']['reward'])
        self.assertNotIn(20246, [op for op, _, _ in handlers.post_push(ctx, 10605)])
        self.assertEqual(len(self.keys()), 0)
        self.assertEqual(gamedata.item_count(56308), 0)

    def test_actual_equipment_drop_preserves_token_when_both_eligible_bags_are_full(self):
        import union_cfg
        capacities = {int(r['m_ID']): int(r['m_Capacity']) for r in union_cfg.dicts('KeyBag')}
        bases = {(int(r['m_Kind']), int(r['m_Level'])): int(r['m_Bag'])
                 for r in union_cfg.dicts('KeyLevelBase')}
        uid = 0
        for bag in {bases[(int(r['m_Kind']), int(r['m_Level']))] for r in slabs.candidates(56308)}:
            candidate = next(r for r in slabs.candidates(56308)
                             if bases[(int(r['m_Kind']), int(r['m_Level']))] == bag)
            for _ in range(capacities[bag]):
                uid += 1
                self.keys()[str(uid)] = {'itemId': int(candidate['m_KeyContainerID'])}
        ctx, _ = self.finish_equipment(3333333)
        handlers.post_push(ctx, 10605)
        self.assertEqual(len(self.keys()), uid)
        self.assertEqual(gamedata.item_count(56308), 1)

    def test_all_39_slab_stages_use_one_thirtieth_and_preserve_their_item_types(self):
        checked = 0
        chapters = set()
        for sid, stage in equip_drop._stage_map().items():
            if not equip_drop.is_equip_stage(sid):
                continue
            expected = []
            for gid, weight in equip_drop._number_rows(stage.get('m_DropGroupId'), 2):
                rows = equip_drop._drop_icon_rows(equip_drop._drop_map()[gid].get('m_DropGroupItemIcon'))
                if any(56307 <= iid <= 56317 for iid, _, _ in rows):
                    self.assertTrue(all(56307 <= iid <= 56317 for iid, _, _ in rows))
                    expected.extend((iid, num) for iid, num, _ in rows)
            if not expected:
                continue
            scale = int(stage['m_AllDropWeight'])
            for roll, hit in ((scale // 30, True), (scale // 30 + 1, False)):
                with self.subTest(stage=sid, roll=roll), patch.object(
                        equip_drop._rng, 'randint', side_effect=lambda lo, hi:
                        roll if hi == scale else lo):
                    rewards = equip_drop.material_rewards_for_stage(sid)
                    self.assertEqual([(i, n) for i, n in rewards if 56307 <= i <= 56317],
                                     expected if hit else [])
            checked += 1
            chapters.add(int(stage['m_ChapterId']))
        self.assertEqual(checked, 39)
        self.assertEqual(chapters, {3001, 3002, 3003, 3011, 3012, 3013})

    def test_stages_without_slab_groups_do_not_gain_slab_drops(self):
        with patch.object(equip_drop._rng, 'randint', return_value=1):
            rewards = equip_drop.material_rewards_for_stage(4006001)
        self.assertFalse(any(56307 <= iid <= 56317 for iid, _ in rewards))

    def test_other_material_groups_keep_the_original_probability(self):
        stage = {'m_ChapterId': 3003, 'm_AllDropWeight': 100000000,
                 'm_DropGroupId': '1 1000000 2 1000000'}
        groups = {1: {'m_DropGroupItemIcon': '56308 1'},
                  2: {'m_DropGroupItemIcon': '18002 1'}}
        with patch.object(equip_drop, 'stage_row', return_value=stage), \
                patch.object(equip_drop, '_drop_map', return_value=groups), \
                patch.object(equip_drop._rng, 'randint', return_value=2000000):
            rewards = equip_drop.material_rewards_for_stage(4008021)
        self.assertIn((56308, 1), rewards)
        self.assertNotIn((18002, 1), rewards)

    def test_slab_rate_is_one_third_of_previous_ten_percent(self):
        numerator, denominator = equip_drop.SLAB_DROP_CHANCE
        self.assertEqual(numerator * 30, denominator)
        scale = 100000000
        self.assertLessEqual(abs((scale // 10) - 3 * (scale * numerator // denominator)), 2)


if __name__ == '__main__':
    unittest.main(verbosity=2)
