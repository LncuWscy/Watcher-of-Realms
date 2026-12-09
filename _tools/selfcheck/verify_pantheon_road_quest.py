"""Native Beast attribute and total-level quest state from real saved progress."""
import copy
import json
import unittest
from unittest.mock import patch

import gamedata as G
import pantheon as B
import proto2
import questcfg as C
import questengine as Q
import quest_progress as P


class PantheonRoadQuestTests(unittest.TestCase):
    def setUp(self):
        self.player = copy.deepcopy(G._defaults())
        active = patch.object(G, '_D', self.player)
        active.start()
        self.addCleanup(active.stop)

    def saved(self, attrs):
        self.player['pantheon'] = {'beasts': {'1': {
            'attrs': dict(attrs), 'claimed': [1001], 'gift_day': '2026-11-20'}}}

    def test_real_quest_and_condition_configuration(self):
        self.assertEqual(C.COMPLETE()[23200]['m_QuestDescribe'],
                         '\u5c06\u4e07\u795e\u6bbf\u795e\u517d\u7684x\u5c5e\u6027\u5347\u7ea7\u5230Y\u7ea7\uff080\u603b\u7b49\u7ea7\uff09')
        for qid in (61565, 57033):
            self.assertEqual(C.quest(qid)['m_QuestComplete'], '23200/101/10')
            condition = C.conds(qid)[0]
            self.assertEqual((condition['kind'], condition['key'], condition['target']),
                             ('s', 'road_state', 10))

    def test_existing_level_21_qualifies_without_another_upgrade(self):
        self.saved({'101': 21, '104': 3})
        before = copy.deepcopy(self.player['pantheon'])
        for qid in (61565, 57033):
            result = Q.eval_conds(qid)[0]
            self.assertEqual((result['cur'], result['target'], result['ok']), (21, 10, True))
        self.assertEqual(self.player['pantheon'], before)

    def test_threshold_requires_the_selected_attribute(self):
        for lv in (0, 9, 10, 21):
            with self.subTest(level=lv):
                self.saved({'101': lv, '102': 40, '103': 40, '104': 40})
                result = Q.eval_conds(61565)[0]
                self.assertEqual(result['cur'], lv)
                self.assertEqual(result['ok'], lv >= 10)

    def test_missing_beast_or_attribute_stays_zero_without_creation(self):
        before = copy.deepcopy(self.player)
        self.assertEqual(P.state_value(23200, [101, 10]), 0)
        self.assertEqual(P.state_value(23200, [0, 100]), 0)
        self.assertEqual(self.player, before)
        self.saved({'104': 40})
        self.assertFalse(Q.eval_conds(61565)[0]['ok'])

    def test_zero_selector_is_total_level_not_dragon_protection(self):
        self.saved({'101': 21, '104': 3})
        self.assertEqual(P.state_value(23200, [0, 100]), 24)
        for qid, target in ((600051, 100), (600052, 300), (90532, 220)):
            result = Q.eval_conds(qid)[0]
            self.assertEqual((result['cur'], result['target'], result['ok']), (24, target, False))
        self.saved({'101': 40, '102': 40, '103': 40, '104': 40, '105': 40, '106': 40})
        self.assertEqual(Q.eval_conds(90532)[0]['cur'], B.level(1))
        self.assertTrue(Q.eval_conds(90532)[0]['ok'])
        self.assertFalse(Q.eval_conds(600052)[0]['ok'])

    def test_unknown_attributes_and_other_beasts_do_not_complete(self):
        self.saved({'999': 40, '104': 3})
        self.player['pantheon']['beasts']['2'] = {'attrs': {'101': 40}}
        self.assertEqual(P.state_value(23200, [101, 10]), 0)
        self.assertEqual(P.state_value(23200, [999, 10]), 0)
        self.assertEqual(P.state_value(23200, [-1, 10]), 0)
        self.assertFalse(Q.eval_conds(61565)[0]['ok'])

    def test_real_upgrade_protocol_progresses_and_retry_does_not_charge_twice(self):
        self.saved({'101': 9})
        self.player['stages'] = {'1007008': 3, '9001001': 3}
        row = next(r for r in B.cfg.dicts('BeastAttrLevelUp')
                   if r['m_BeastAttributeId'] == 101 and r['m_AttributeLevel'] == 10)
        costs = B.cfg.split_pairs(row['m_Consume'])
        for iid, count in costs:
            G.add_item(iid, count * 3)
        self.assertFalse(Q.eval_conds(61565)[0]['ok'])
        ctx = {'op': 22051, 'cs': proto2.enc_wrap(22051,
                {'iBeastId': 1, 'iAttrId': 101, 'iAttrLevel': 10})}
        with patch.object(G, 'flush'):
            _, label = B.HANDLERS[22051](ctx)
            self.assertEqual(label, 'Pantheon saved')
            self.assertFalse(ctx.get('response_code'))
            after = {iid: G.item_count(iid) for iid, _ in costs}
            self.assertTrue(Q.eval_conds(61565)[0]['ok'])
            B.HANDLERS[22051](ctx)
            self.assertEqual(after, {iid: G.item_count(iid) for iid, _ in costs})
        for iid, count in costs:
            self.assertEqual(after[iid], count * 2)

    def test_json_reload_and_repeat_reads_preserve_inventory_and_claims(self):
        self.saved({'101': 21, '104': 3})
        self.player['quests2'] = {'st': {'61565': {'claimed': True}}}
        restored = json.loads(json.dumps(self.player))
        with patch.object(G, '_D', restored):
            before = copy.deepcopy(restored)
            for _ in range(3):
                self.assertEqual(P.state_value(23200, [101, 10]), 21)
                self.assertEqual(P.state_value(23200, [0, 100]), 24)
            self.assertEqual(restored, before)


if __name__ == '__main__':
    unittest.main()
