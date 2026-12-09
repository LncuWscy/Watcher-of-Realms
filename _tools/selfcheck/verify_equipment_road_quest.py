"""Real road quest pool-to-attribute matching and persisted drop regressions."""
import copy
import json
import unittest
from unittest.mock import patch

import gamedata as G
import questcfg
import questengine as Q
import quest_progress as P
import quest_taps as T
import equip_cfg


class EquipmentRoadQuestTests(unittest.TestCase):
    def setUp(self):
        self.player = copy.deepcopy(G._defaults())
        self.fixture = patch.object(G, '_D', self.player)
        self.fixture.start()
        self.addCleanup(self.fixture.stop)
        self.params = [[4008001, 4008024], 1, [0], [0], [304], [0]]

    def record(self, stage=4008013, master=None, vice=None, star=5, suit=720100):
        P.record('equip_drop', stage_id=stage, chapter_id=3003, part=3, star=star,
                 suit=suit, master=[13] if master is None else master,
                 vice=[] if vice is None else vice)

    def value(self, params=None, tag='p'):
        return P.counter_value(21600, params or self.params, tag)

    def test_actual_chapter_eight_and_ten_quest_configuration(self):
        for qid in (61578, 61349):
            row = questcfg.quest(qid)
            self.assertEqual(row['m_QuestComplete'], '21600/[4008001,4008024]/1/[0]/[0]/[304]/[0]')
        self.assertEqual(equip_cfg.master_attr_pool(304)['m_MainStateTypeid'], 13)
        self.record()
        self.assertEqual(self.value(), 1)
        for qid in (61578, 61349):
            conditions = Q.eval_conds(qid)
            self.assertTrue(conditions[0]['ok'])
            self.assertEqual(conditions[0]['cur'], 1)

    def test_existing_historical_facts_work_without_rewrite_or_inventory(self):
        self.record()
        before = copy.deepcopy(Q.tick()['facts'])
        self.assertEqual(self.player['equips'], [])
        for _ in range(3):
            self.assertEqual(self.value(), 1)
        self.assertEqual(Q.tick()['facts'], before)

    def test_pool_id_and_attribute_id_facts_are_both_supported(self):
        self.record(master=[304])
        self.record(master=[13])
        self.assertEqual(self.value(), 2)

    def test_flat_attack_defence_wrong_dungeon_and_out_of_range_do_not_count(self):
        for master in ([2], [7], [305], [301]):
            self.record(master=master)
        for stage in (4007001, 4009001, 4008000, 4008025):
            self.record(stage=stage)
        self.assertEqual(self.value(), 0)

    def test_star_suit_and_wildcard_filters_remain_independent(self):
        self.record(star=3)
        self.record(star=5, suit=720200)
        self.record(star=5, suit=720100)
        params = copy.deepcopy(self.params)
        params[2], params[3] = [5, 6], [720100]
        self.assertEqual(self.value(params), 1)
        params[4] = [0]
        self.assertEqual(self.value(params), 1)
        params[2], params[3] = [0], [0]
        self.assertEqual(self.value(params), 3)

    def test_vice_pool_filters_require_every_requested_attribute(self):
        self.record(vice=[13, 14])
        params = copy.deepcopy(self.params)
        params[5] = [304, 306]
        self.assertEqual(equip_cfg.vice_attr_pool(306)['m_ViceStateTypeid'], 14)
        self.assertEqual(self.value(params), 1)
        self.record(vice=[13])
        self.assertEqual(self.value(params), 1)
        self.record(vice=[304, 306])
        self.assertEqual(self.value(params), 2)

    def test_real_equipment_gain_hook_records_once_and_progresses(self):
        with patch.dict(T._CTX, chapter=3003, chapter_type=40, stage=4008009, clear=True):
            T._equip_gain(721003, star=5, equip={'vMasterAttrList':[{'iAttrId':13,'iValue':1125}],
                                              'vViceAttrList':[]})
        self.assertEqual(self.value(), 1)

    def test_period_counters_preserve_separation(self):
        self.record()
        self.assertEqual(self.value(tag='d'), 1)
        self.assertEqual(self.value(tag='w'), 1)
        self.assertEqual(self.value(tag='p'), 1)


if __name__ == '__main__':
    unittest.main()
