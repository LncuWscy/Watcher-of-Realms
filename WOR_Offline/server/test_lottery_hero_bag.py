"""Summon overflow, native claim, persistence and new-account dismissal."""
import copy
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import func_unlock
import gacha
import gamedata as G
import handlers
import hero_bag
import hero_growth
import hero_handlers
import item_handlers
import lottery_hero_bag as bag
import proto2
import state
from sdp import parse_struct


def top(body):
    return {f.tag: f for f in parse_struct(body)[0][0].value}


class LotteryHeroBagTests(unittest.TestCase):
    def setUp(self):
        self.player = G._defaults()
        self.capacity = 3
        self.real_flush = G.flush
        for p in (patch.object(G, '_D', self.player), patch.object(G, 'flush'),
                  patch.object(state, '_data', state._defaults()),
                  patch.object(state, '_loaded', True), patch.object(state, '_dirty', False),
                  patch.object(hero_bag, 'get_capacity', side_effect=lambda: self.capacity),
                  patch('quest_taps.emit'), patch('quest_taps._t')):
            p.start()
            self.addCleanup(p.stop)

    def draw(self, count):
        return gacha.draw(2, count, free=True)

    def claim(self, rows):
        ctx = {'cs': proto2.enc_wrap(10315, {'vCost': rows})}
        body, label = bag.h_claim(ctx)
        return ctx, body, label

    def cards(self):
        return {int(i): int(n) for i, n in self.player['items'].items()
                if int(n) > 0 and 20000 < int(i) < 30000}

    def test_free_slots_fill_then_rest_of_ten_goes_to_storage(self):
        G.add_hero(2001)
        res = self.draw(10)
        self.assertTrue(res['ok'])
        self.assertEqual(len(G.heroes()), 3)
        self.assertEqual(len(res['heroes']), 2)
        self.assertEqual(sum(self.cards().values()), 8)
        self.assertEqual(sum(1 for _, _, uid in res['rewards'] if uid), 2)
        self.assertEqual(len(res['got']), 10)

    def test_full_and_already_over_capacity_store_every_draw(self):
        for capacity in (0, 1):
            self.capacity = capacity
            before = sum(self.cards().values())
            if not G.heroes():
                G.add_hero(2001)
            res = self.draw(10)
            self.assertEqual(len(G.heroes()), 1)
            self.assertFalse(res['heroes'])
            self.assertEqual(sum(self.cards().values()) - before, 10)
            wire = top(gacha.sc_random(res))
            for reward in wire[0].value[1]:
                self.assertEqual({f.tag: f.value for f in reward.value}[2], 0)

    def test_extra_legendary_uses_same_overflow_rule(self):
        self.capacity = 1
        def bonus(pool, result, st):
            result['got'].append(dict(result['got'][0]))
        with patch.object(gacha, '_append_extra_legendary', side_effect=bonus):
            res = self.draw(1)
        self.assertEqual(len(G.heroes()), 1)
        self.assertEqual(sum(self.cards().values()), 1)
        self.assertEqual(len(res['rewards']), 2)

    def test_summon_payment_and_pity_advance_when_full(self):
        self.capacity = 0
        G.add_item(8, 10)
        res = gacha.draw(2, 10, strict_pay=True, used_items=[(8, 10)])
        self.assertTrue(res['ok'])
        self.assertEqual(G.item_count(8), 0)
        self.assertEqual(res['total'], 10)
        self.assertEqual(sum(self.cards().values()), 10)

    def test_summon_inventory_push_has_stacks_and_no_phantom_heroes(self):
        self.capacity = 0
        res = self.draw(2)
        ctx = {'lottery': res}
        pushes = handlers.post_push(ctx, 10701)
        self.assertNotIn(20008, [op for op, _, _ in pushes])
        inventory = next(body for op, body, _ in pushes if op == 20007)
        counts = {dict((f.tag, f.value) for f in row.value)[0]:
                  dict((f.tag, f.value) for f in row.value)[1]
                  for row in top(inventory)[0].value[1]}
        for iid, amount in self.cards().items():
            self.assertEqual(counts[iid], amount)

    def test_claim_creates_independent_uids_and_consumes_exact_cards(self):
        self.player['items']['20001'] = 3
        ctx, _, _ = self.claim([{'iID': 20001, 'iNum': 2, 'iParam': 0}])
        self.assertNotIn('response_code', ctx)
        self.assertEqual(G.item_count(20001), 1)
        self.assertEqual(len({h['iHeroId'] for h in G.heroes()}), 2)
        pushes = item_handlers.pushes(10315, ctx)
        self.assertIn(20008, [op for op, _, _ in pushes])
        self.assertIn(20007, [op for op, _, _ in pushes])
        self.assertFalse(item_handlers.pushes(10315, ctx))

    def test_claim_last_card_pushes_explicit_zero(self):
        self.player['items']['20001'] = 1
        ctx, _, _ = self.claim([{'iID': 20001, 'iNum': 1}])
        packet = next(body for op, body, _ in item_handlers.pushes(10315, ctx) if op == 20007)
        self.assertEqual({f.tag: f.value for f in top(packet)[0].value[1][0].value}[1], 0)

    def test_full_backpack_denies_claim_without_consuming_cards(self):
        self.capacity = 0
        self.player['items']['20001'] = 2
        before = copy.deepcopy(self.player)
        ctx, _, _ = self.claim([{'iID': 20001, 'iNum': 1}])
        self.assertEqual(ctx['response_code'], 1)
        self.assertEqual(self.player, before)
        self.assertFalse(item_handlers.pushes(10315, ctx))

    def test_aggregate_duplicate_rows_cannot_overdraw(self):
        self.player['items']['20001'] = 2
        ctx, _, _ = self.claim([{'iID': 20001, 'iNum': 2}, {'iID': 20001, 'iNum': 1}])
        self.assertEqual(ctx['response_code'], 1)
        self.assertEqual(G.item_count(20001), 2)
        self.assertFalse(G.heroes())

    def test_invalid_or_negative_rows_reject_entire_request(self):
        self.player['items'].update({'20001': 2, '1001': 5})
        for row in ({'iID': 1001, 'iNum': 1}, {'iID': 20001, 'iNum': -1},
                    {'iID': 20001, 'iNum': 0}, {'iID': 20001, 'iNum': 1, 'iParam': 123},
                    {'iID': 20001, 'iNum': 1, 'iParam': -1}):
            before = copy.deepcopy(self.player)
            ctx, _, _ = self.claim([{'iID': 20001, 'iNum': 1}, row])
            self.assertEqual(ctx['response_code'], 1)
            self.assertEqual(self.player, before)

    def test_creation_failure_rolls_back_cards_heroes_uids_and_collection(self):
        self.player['items']['20001'] = 2
        before = copy.deepcopy(self.player)
        original = G.add_hero
        calls = []
        def fail_second(base):
            calls.append(base)
            return original(base) if len(calls) == 1 else None
        with patch.object(G, 'add_hero', side_effect=fail_second):
            ctx, _, _ = self.claim([{'iID': 20001, 'iNum': 2}])
        self.assertEqual(ctx['response_code'], 1)
        self.assertEqual(self.player, before)

    def test_failed_summon_grant_restores_payment_pity_and_storage(self):
        self.capacity = 0
        G.add_item(8, 10)
        gacha.state()
        before = copy.deepcopy(self.player)
        original = bag.grant
        calls = []
        def grant(iid, base):
            calls.append(iid)
            if len(calls) == 2:
                raise ValueError('test grant failure')
            return original(iid, base)
        with patch.object(bag, 'grant', side_effect=grant), self.assertRaises(ValueError):
            gacha.draw(2, 10, strict_pay=True, used_items=[(8, 10)])
        self.assertEqual(self.player, before)

    def test_failed_save_restores_claim_without_success_pushes(self):
        self.player['items']['20001'] = 2
        before = copy.deepcopy(self.player)
        with patch.object(G, 'flush', side_effect=[OSError('test disk failure'), None]):
            ctx, _, _ = self.claim([{'iID': 20001, 'iNum': 2}])
        self.assertEqual(ctx['response_code'], 1)
        self.assertEqual(self.player, before)
        self.assertFalse(item_handlers.pushes(10315, ctx))

    def test_concurrent_claims_cannot_duplicate_last_card_or_overfill(self):
        self.capacity = 1
        self.player['items']['20001'] = 1
        barrier = threading.Barrier(2)
        def claim(_):
            barrier.wait(timeout=5)
            return self.claim([{'iID': 20001, 'iNum': 1}])[0]
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(claim, range(2)))
        self.assertEqual(sum(not ctx.get('response_code') for ctx in results), 1)
        self.assertEqual(len(G.heroes()), 1)
        self.assertEqual(G.item_count(20001), 0)

    def test_persistent_disk_error_still_returns_denial_and_restores_memory(self):
        self.player['items']['20001'] = 1
        before = copy.deepcopy(self.player)
        with patch.object(G, 'flush', side_effect=OSError('disk unavailable')):
            ctx, _, label = self.claim([{'iID': 20001, 'iNum': 1}])
        self.assertEqual(ctx['response_code'], 1)
        self.assertEqual(self.player, before)
        self.assertIn('rollback save failed', label)
        self.assertFalse(item_handlers.pushes(10315, ctx))

    def test_real_save_reload_retains_overflow_then_allows_claim(self):
        self.capacity = 0
        self.draw(2)
        cards = dict(self.cards())
        with tempfile.TemporaryDirectory(prefix='wor_lottery_bag_') as folder:
            path = Path(folder) / 'save.json'
            with patch.object(state, 'SAVE_PATH', str(path)), patch.object(G, 'flush', self.real_flush):
                G.flush()
                reloaded = json.loads(path.read_text(encoding='utf-8'))['player']
        self.player.clear()
        self.player.update(reloaded)
        self.capacity = 2
        ctx, _, _ = self.claim([{'iID': iid, 'iNum': amount} for iid, amount in cards.items()])
        self.assertNotIn('response_code', ctx)
        self.assertEqual(len(G.heroes()), 2)
        self.assertFalse(self.cards())

    def test_dispatch_registers_claim_and_stored_dismissal_separately(self):
        self.assertIs(handlers.HANDLERS[10315], bag.h_claim)
        self.assertIs(handlers.HANDLERS[10325], bag.h_dismiss)

    def dismiss(self, rows):
        ctx = {'cs': proto2.enc_wrap(10325, {'vCost': rows})}
        body, label = bag.h_dismiss(ctx)
        return ctx, body, label

    def test_stored_dismissal_real_dispatch_has_no_empty_fallback(self):
        self.player['items']['20001'] = 1
        ctx = {}
        body, label = handlers.dispatch(10325, cs=proto2.enc_wrap(10325,
            {'vCost': [{'iID': 20001, 'iNum': 1}]}), ctx=ctx)
        self.assertEqual(label, 'Stored heroes dismissed: 1')
        self.assertEqual(G.item_count(20001), 0)
        self.assertTrue(ctx.get('item_push'))

    def test_stored_dismissal_transport_updates_inventory_before_success_once(self):
        from test_sweep_performance import SweepTransportTests
        self.assertEqual(SweepTransportTests().run_request(10325), [b'20275:push', b'reply'])

    def test_stored_dismissal_consumes_exact_cards_and_returns_configured_price(self):
        hero = G.add_hero(2001)
        heroes = copy.deepcopy(G.heroes())
        self.player['items']['20001'] = 3
        expected = dict(hero_growth._layoff_prices(2001))
        before = {iid: G.item_count(iid) for iid in expected}
        ctx, body, label = self.dismiss([{'iID': 20001, 'iNum': 2}])
        self.assertFalse(ctx.get('response_code'), label)
        self.assertEqual(body, proto2.enc_wrap(10326, {}))
        self.assertEqual(G.item_count(20001), 1)
        self.assertEqual(G.heroes(), heroes)
        for iid, amount in expected.items():
            self.assertEqual(G.item_count(iid), before[iid] + 2 * amount)
        self.assertTrue(G.hero(hero['iHeroId']))

    def test_stored_dismissal_refreshes_last_card_zero_and_currency_channels_once(self):
        self.player['items']['20001'] = 1
        ctx, _, _ = self.dismiss([{'iID': 20001, 'iNum': 1}])
        pushes = handlers.post_push(ctx, 10325)
        self.assertNotIn(20115, [op for op, _, _ in pushes])
        self.assertNotIn(20008, [op for op, _, _ in pushes])
        packet = next(body for op, body, _ in pushes if op == 20007)
        counts = [{f.tag: f.value for f in row.value} for row in top(packet)[0].value[1]]
        self.assertIn({0: 20001, 1: 0}, counts)
        self.assertFalse(item_handlers.pushes(10325, ctx))

    def test_stored_dismissal_aggregates_duplicate_rows_and_denies_overspend(self):
        self.player['items']['20001'] = 2
        before = copy.deepcopy(self.player)
        ctx, _, _ = self.dismiss([{'iID': 20001, 'iNum': 2}, {'iID': 20001, 'iNum': 1}])
        self.assertEqual(ctx['response_code'], 1)
        self.assertEqual(self.player, before)
        ctx, _, _ = self.dismiss([{'iID': 20001, 'iNum': 1}, {'iID': 20001, 'iNum': 1}])
        self.assertFalse(ctx.get('response_code'))
        self.assertEqual(G.item_count(20001), 0)

    def test_stored_dismissal_rejects_bad_or_empty_selection_atomically(self):
        self.player['items']['20001'] = 2
        for rows in ([], [{'iID': 20001, 'iNum': 0}], [{'iID': 20001, 'iNum': -1}],
                     [{'iID': 1001, 'iNum': 1}], [{'iID': 20001, 'iNum': 9}]):
            before = copy.deepcopy(self.player)
            ctx, _, _ = self.dismiss(rows)
            self.assertEqual(ctx['response_code'], 1)
            self.assertEqual(self.player, before)
            self.assertFalse(item_handlers.pushes(10325, ctx))

    def test_stored_dismissal_rolls_back_on_reward_or_disk_failure(self):
        self.player['items']['20001'] = 2
        for operation in (patch.object(G, 'add_item', side_effect=RuntimeError('reward failure')),
                          patch.object(G, 'flush', side_effect=[OSError('disk failure'), None])):
            before = copy.deepcopy(self.player)
            with operation:
                ctx, _, _ = self.dismiss([{'iID': 20001, 'iNum': 2}])
            self.assertEqual(ctx['response_code'], 1)
            self.assertEqual(self.player, before)
            self.assertFalse(item_handlers.pushes(10325, ctx))

    def test_concurrent_stored_dismissals_cannot_pay_twice_for_last_card(self):
        self.player['items']['20001'] = 1
        expected = dict(hero_growth._layoff_prices(2001))
        before = {iid: G.item_count(iid) for iid in expected}
        barrier = threading.Barrier(2)
        def dismiss(_):
            barrier.wait(timeout=5)
            return self.dismiss([{'iID': 20001, 'iNum': 1}])[0]
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(dismiss, range(2)))
        self.assertEqual(sum(not ctx.get('response_code') for ctx in results), 1)
        for iid, amount in expected.items():
            self.assertEqual(G.item_count(iid), before[iid] + amount)

    def test_stored_dismissal_reloads_without_restoring_cards_or_duplicating_rewards(self):
        self.player['items']['20001'] = 2
        with tempfile.TemporaryDirectory(prefix='wor-dismiss-save-') as folder:
            path = Path(folder) / 'save.json'
            with patch.object(state, 'SAVE_PATH', str(path)), patch.object(G, 'flush', self.real_flush):
                ctx, _, _ = self.dismiss([{'iID': 20001, 'iNum': 2}])
                self.assertFalse(ctx.get('response_code'))
                reloaded = json.loads(path.read_text(encoding='utf-8'))['player']
        self.assertEqual(reloaded['items']['20001'], 0)
        self.assertEqual(reloaded['currency'], self.player['currency'])

    def test_stored_dismissal_rejects_trailing_or_non_struct_rows(self):
        from sdp import w_sbeg, w_send, w_header, T_VEC, T_POS, w_pos, w_varint
        self.player['items']['20001'] = 2
        good = proto2.enc_wrap(10325, {'vCost': [{'iID': 20001, 'iNum': 1}]})
        malformed = w_sbeg(0) + w_header(0, T_VEC) + w_varint(2) + \
            good[4:-1] + w_pos(0, 20001) + w_send(0)
        for raw in (good + b'garbage', malformed):
            before = copy.deepcopy(self.player)
            ctx = {'cs': raw}
            bag.h_dismiss(ctx)
            self.assertEqual(ctx['response_code'], 1)
            self.assertEqual(self.player, before)
            self.assertFalse(item_handlers.pushes(10325, ctx))

    def test_all_configured_summon_cards_match_native_storage_contract(self):
        cards = {(h[0], h[1]) for pool in gacha.build_cfg(force=False)['pools'].values()
                 for h in pool['heroes']}
        self.assertTrue(cards)
        for iid, base in cards:
            self.assertEqual(bag.card_base(iid), base)

    def test_regular_backpack_dismissal_works_before_any_campaign_clear(self):
        hero = G.add_hero(2001)
        ctx = {'cs': proto2.enc_wrap(10487, {'vHeroId': [hero['iHeroId']]})}
        price = hero_growth._layoff_prices(2001)
        hero_handlers.h_hero_fired(ctx)
        self.assertFalse(G.heroes())
        self.assertTrue(ctx['hero_fired_push']['deleted'])
        for iid, amount in price:
            self.assertEqual(G.item_count(iid), amount)

    def test_fresh_account_switches_are_open_without_other_unlocks(self):
        opened = func_unlock.progressive_ids({})
        self.assertIn(69, opened)
        self.assertIn(134, opened)
        self.assertNotIn(36, opened)
        locked = func_unlock.progressive_locked_conditions({})
        self.assertNotIn(69, locked)
        text = func_unlock.client_param_lua(opened, locked_conditions=locked)
        for fid in (69, 134):
            row = text.split('iFuncId=%d,' % fid, 1)[1].split('}', 1)[0]
            self.assertIn('sCondition=""', row)


if __name__ == '__main__':
    unittest.main()
