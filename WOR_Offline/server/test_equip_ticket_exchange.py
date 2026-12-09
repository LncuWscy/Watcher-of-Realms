"""Regression tests for the 10641 equipment-secret-key exchange."""
import unittest
from unittest.mock import patch

import equip_drop as E
import proto2


class TicketExchangeTest(unittest.TestCase):
    def setUp(self):
        self.items = {E._PERMA_TICKET_ID: 19, 215: 0, 216: 0, 217: 0}

        def item_count(item_id):
            return self.items.get(int(item_id), 0)

        def spend_item(item_id, amount):
            item_id, amount = int(item_id), int(amount)
            if self.items.get(item_id, 0) < amount:
                return False
            self.items[item_id] -= amount
            return True

        def add_item(item_id, amount):
            item_id, amount = int(item_id), int(amount)
            self.items[item_id] = self.items.get(item_id, 0) + amount

        self.patches = [
            patch.object(E.gamedata, 'item_count', side_effect=item_count),
            patch.object(E.gamedata, 'spend_item', side_effect=spend_item),
            patch.object(E.gamedata, 'add_item', side_effect=add_item),
        ]
        for active in self.patches:
            active.start()
            self.addCleanup(active.stop)

    def test_converts_all_requested_keys_without_daily_diamond_cap(self):
        # Historical ticketBought values are ignored; 19 keys convert 1:1.
        with patch.object(E.us, 'equip_drop', return_value={'ticketBought': 10_000}):
            result = E.exchange_ticket(215, 19)
        self.assertTrue(result['ok'], result)
        self.assertEqual(self.items[E._PERMA_TICKET_ID], 0)
        self.assertEqual(self.items[215], 19)
        self.assertEqual(result['cost'], [(E._PERMA_TICKET_ID, -19), (215, 19)])

    def test_insufficient_keys_and_invalid_targets_are_atomic(self):
        before = dict(self.items)
        with patch.object(E.us, 'equip_drop', return_value={}):
            insufficient = E.exchange_ticket(216, 20)
            invalid = E.exchange_ticket(E._PERMA_TICKET_ID, 1)
            bad_quantity = E.exchange_ticket(216, 0)
        self.assertFalse(insufficient['ok'])
        self.assertFalse(invalid['ok'])
        self.assertFalse(bad_quantity['ok'])
        self.assertEqual(self.items, before)

    def test_handler_reports_denial_and_pushes_both_item_deltas(self):
        with patch.object(E.us, 'equip_drop', return_value={}):
            ctx = {'cs': proto2.enc(E.OP_EXCHANGE_CS,
                                   {'iTargetItemId': 216, 'iNum': 20})}
            body, label = E.h_exchange_ticket(ctx)
            pushes = E.pushes(E.OP_EXCHANGE_CS, ctx)
        self.assertEqual(body, bytes.fromhex('7080'))
        self.assertNotEqual(ctx.get('response_code'), 0)
        self.assertIn('万能钥匙不足', label)
        self.assertNotIn('equip_drop_cost', ctx)
        self.assertEqual(pushes, [])

        with patch.object(E.us, 'equip_drop', return_value={}):
            ctx = {'cs': proto2.enc(E.OP_EXCHANGE_CS,
                                   {'iTargetItemId': 216, 'iNum': 3})}
            body, label = E.h_exchange_ticket(ctx)
            pushes = E.pushes(E.OP_EXCHANGE_CS, ctx)
        self.assertEqual(body, bytes.fromhex('7080'))
        self.assertFalse(ctx.get('response_code'))
        self.assertEqual(self.items[E._PERMA_TICKET_ID], 16)
        self.assertEqual(self.items[216], 3)
        self.assertNotIn('equip_drop_cost', ctx)
        self.assertTrue(pushes)
        self.assertEqual(self.items[E._PERMA_TICKET_ID], 16)
        self.assertEqual(self.items[216], 3)
        self.assertIn('万能钥匙换票', label)


if __name__ == '__main__':
    unittest.main(verbosity=2)
