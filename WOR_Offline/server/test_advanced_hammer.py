"""Advanced single-attribute hammer odds, scope and transaction regressions."""
import copy
import random
import unittest
from unittest.mock import patch

import equip_sys as E
import equip_workshop as W
import gamedata as G
import test_equip_workshop as fixtures


class TicketRandom:
    def __init__(self, ticket):
        self.ticket = ticket
        self.calls = []

    def randrange(self, total):
        self.calls.append(total)
        return self.ticket


class AdvancedHammerTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.EquipmentTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)

    def test_exact_bonus_probability_all_modern_pools(self):
        for pool in range(301, 315):
            for star in (6, 8, 10, 11, 12, 13):
                cap = E.vice_show_max(pool, star)
                values = []
                for ticket in range(80):
                    roller = TicketRandom(ticket)
                    with patch.object(E, 'vice_value', return_value=10):
                        values.append(E.recast_value(711021, star, 16, pool,
                                                     roller, advanced=True))
                    self.assertEqual(roller.calls, [80], (pool, star))
                self.assertEqual(values.count(cap), 1, (pool, star))
                self.assertEqual(values.count(10), 79, (pool, star))

    def test_normal_rolls_remain_byte_for_byte_deterministic(self):
        for pool in (103, 301, 306, 308, 314):
            for seed in range(50):
                a, b = random.Random(seed), random.Random(seed)
                self.assertEqual(E.recast_value(711021, 8, 16, pool, a),
                                 E.vice_value(711021, 8, 16, pool, b, False))
                self.assertEqual(a.getstate(), b.getstate())

    def test_bonus_miss_keeps_original_result_and_natural_red(self):
        for value in (300, E.vice_show_max(306, 8)):
            with patch.object(E, 'vice_value', return_value=value):
                self.assertEqual(E.recast_value(711021, 8, 16, 306,
                                               TicketRandom(1), True), value)

    def test_placeholders_and_unreachable_caps_are_not_boosted(self):
        row = copy.deepcopy(E.vice_attr_of(306)[1])
        row['m_ShowMaxState'][7] += 1
        with patch.object(E, 'vice_attr_of', return_value=(17, row)):
            roller = TicketRandom(0)
            with patch.object(E, 'vice_value', return_value=300):
                self.assertEqual(E.recast_value(711021, 8, 16, 306, roller, True), 300)
            self.assertEqual(roller.calls, [])
        with patch.object(E, 'vice_value', return_value=1):
            roller = TicketRandom(0)
            self.assertEqual(E.recast_value(711021, 1, 0, 306, roller, True), 1)
            self.assertEqual(roller.calls, [])

    def test_real_distribution_and_caps(self):
        rng = random.Random(20261127)
        count = 50000
        cap = E.vice_show_max(306, 8)
        values = [E.recast_value(711021, 8, 16, 306, rng, True) for _ in range(count)]
        reds = values.count(cap)
        self.assertTrue(550 <= reds <= 850, reds)
        self.assertTrue(all(300 <= value <= cap and (value - 300) % 50 == 0
                            for value in values))
        print('ADVANCED_HAMMER_SAMPLE', count, reds, reds / count)

    def test_rpc_boosts_only_advanced_single_hammer(self):
        for star, advanced, material in ((6, False, 10006), (8, True, 10007)):
            equip = self.fixture.equip(star=star)
            before = copy.deepcopy(equip)
            pool = equip['vViceAttrList'][0]['iPoolId']
            with patch.object(E, 'recast_value', return_value=123) as roll:
                _body, ctx = self.fixture.call(21347,
                    {'iEquipUid': equip['iItemUid'], 'iAttrId': pool})
            self.assertEqual(roll.call_args.kwargs, {'advanced': advanced})
            self.assertEqual(equip['vViceAttrList'][0]['iValue'], 123)
            self.assertEqual(equip['vViceAttrList'][1:], before['vViceAttrList'][1:])
            self.assertEqual(equip['vViceAttrList'][0]['iPoolId'], pool)
            self.assertIn((material, -1), ctx['equip_cost'])

    def test_whole_recasts_do_not_use_bonus(self):
        for func, star in ((7, 6), (8, 8), (9, 6), (10, 8)):
            equip = self.fixture.equip(star=star)
            with patch.object(E, 'recast_value', return_value=123) as roll:
                self.fixture.call(21335, {'iEquipUid': equip['iItemUid'],
                                         'iReforgeType': func})
            self.assertEqual(roll.call_count, 4)
            self.assertTrue(all(not c.kwargs.get('advanced') for c in roll.call_args_list))
            self.fixture.call(21337, {'bTheNewOne': 0})

    def test_write_failure_restores_cost_and_equipment(self):
        equip = self.fixture.equip(star=8)
        pool = equip['vViceAttrList'][0]['iPoolId']
        before = copy.deepcopy(self.fixture.player)
        with patch.object(G, 'flush', side_effect=OSError('injected failure')):
            self.fixture.call(21347, {'iEquipUid': equip['iItemUid'],
                                     'iAttrId': pool}, success=False)
        self.assertEqual(self.fixture.player, before)


if __name__ == '__main__':
    unittest.main(verbosity=2)
