"""Fund purchase, native status, persistence and reward tests on private saves."""
import copy
import unittest
from unittest.mock import patch

import verify_guild_contract as G
import growth_fund as F
import shop_sys as S
import shop_handlers as H
import shop_official as O


class GrowthFundTest(unittest.TestCase):
    def setUp(self):
        p = patch.object(G.gd, '_D', G.gd._defaults()); p.start(); self.addCleanup(p.stop)
        self.level = 55
        p = patch.object(G.us, 'my_level', side_effect=lambda: self.level); p.start(); self.addCleanup(p.stop)
        G.gd.INF_ENABLED = False
        G.gd.add_item(31011, 100000)
        S.catalog(force=True)

    def claim(self, aid, op=51655, milestone=None, error=0):
        values = {'iActivityId': aid}
        if milestone is not None:
            values['iLevel'] = milestone
        ctx = {'op': op, 'cs': G.proto2.enc_wrap(op, values)}
        body, label = F.handle(ctx)
        self.assertEqual(ctx.get('response_code', 0), error, label)
        return body, ctx

    def test_official_activity_records_restore_all_three_native_fund_shelves(self):
        records = F.activity_records()
        self.assertEqual({r['iActivityId'] for r in records}, {2023120121, 240626001, 240626002})
        self.assertTrue(all(r['iActivityType'] == 52 and r['sStatusDataSdp'] for r in records))
        self.assertEqual([f['shelf'] for f in F.CONFIG['funds']], [820, 821, 822])
        self.assertEqual(F.PRODUCTS[821001]['record']['iMinLevel'], 20)
        self.assertEqual(F.PRODUCTS[822001]['record']['iMinLevel'], 35)

    def test_serializing_fund_status_never_initializes_or_migrates_other_shop_state(self):
        G.gd.doc()['shop'] = {'first_got': 1, 'buy': {'1101002': {'key': 'e', 'n': 1}}}
        before = copy.deepcopy(G.gd.doc())
        F.activity_records()
        F.status_records()
        self.assertEqual(G.gd.doc(), before)

    def test_list_and_status_handlers_publish_the_exact_fund_records(self):
        G.call(50001)
        body, _ = G.call(50003, {'vActivityId': list(F.FUNDS)})
        self.assertIn(b'\x70', body)
        raw, _ = G.handlers.h_act_list({})
        records = O._container(O._top(raw), 0, 5)
        self.assertTrue({O._num(e.value, 0) for e in records if O._num(e.value, 1) == 52} == set(F.FUNDS))

    def test_free_rewards_do_not_require_purchase_and_paid_rewards_do(self):
        self.level = 20
        before = S.balance(4)
        _, ctx = self.claim(2023120121)
        self.assertEqual(S.balance(4)-before, 90)
        row = G.gd.doc()['growth_funds']['2023120121']
        self.assertEqual(sorted(row['free']), [8, 12, 20])
        self.assertEqual(row['paid'], [])
        self.assertFalse(F.paid(F.PRODUCTS[820005]))
        self.assertTrue(F.pushes(51655, ctx))
        self.assertEqual(F.pushes(51655, ctx), [])

    def test_each_purchase_charges_once_unlocks_its_track_and_rejects_repurchase(self):
        for pid, fund in F.PRODUCTS.items():
            before = S.balance(31011)
            cost = S.by_id(pid)['priceNum']
            ctx = {'cs': G.proto2.enc_wrap(11755, {'iProductId': pid, 'iNum': 1})}
            H.h_buy(ctx)
            self.assertNotIn('response_code', ctx)
            self.assertEqual(S.balance(31011), before-cost)
            self.assertTrue(F.paid(fund))
            self.assertEqual([p[0] for p in F.pushes(11755, ctx)], [20019])
            self.assertEqual(F.pushes(11755, {'shop_push': {'skip': True}}), [])
            self.assertFalse(S.buy(pid)['ok'])

    def test_intermediate_and_advanced_purchase_level_gates_are_authoritative(self):
        for pid, below, minimum in ((821001, 19, 20), (822001, 34, 35)):
            self.level = below
            before = copy.deepcopy(G.gd.doc())
            self.assertEqual(S.buy(pid)['code'], 'level')
            self.assertEqual(G.gd.doc(), before)
            self.level = minimum
            self.assertTrue(S.buy(pid)['ok'])

    def test_paid_rewards_match_official_milestones_not_inventory_placeholders(self):
        for pid, fund in F.PRODUCTS.items():
            self.assertTrue(S.buy(pid)['ok'])
            aid = fund['record']['iActivityId']
            expected = {}
            for key in ('mFreeReward', 'mLevelReward'):
                for milestone, rewards in fund['common'][key].items():
                    if int(milestone) <= self.level:
                        for iid, n, _ in rewards['item']:
                            expected[iid] = expected.get(iid, 0)+n
            before = {iid: S.balance(iid) for iid in expected}
            self.claim(aid)
            for iid, n in expected.items():
                self.assertEqual(S.balance(iid)-before[iid], n, (pid, iid))

    def test_duplicate_unknown_locked_and_forged_claims_grant_nothing(self):
        self.claim(240626001)
        before = copy.deepcopy(G.gd.doc())
        self.claim(240626001, error=1)
        self.claim(123, error=1)
        self.claim(240626001, 51651, 20, error=1)
        self.claim(240626001, 51653, 999, error=1)
        self.assertEqual(G.gd.doc(), before)

    def test_single_milestone_paid_and_free_operations_share_one_click_claim_state(self):
        S.buy(821001)
        self.claim(240626001, 51651, 20)
        self.claim(240626001, 51653, 22)
        before = S.balance(8)
        self.claim(240626001)
        self.assertEqual(S.balance(8)-before, 4)
        self.assertEqual(sorted(G.gd.doc()['growth_funds']['240626001']['paid']), [20,22,25,27,30,32,35])

    def test_claim_state_survives_save_reload(self):
        S.buy(822001)
        self.claim(240626002)
        before = copy.deepcopy(G.gd.doc())
        G.gd.flush()
        G.state.load(G.state.SAVE_PATH)
        G.gd._D = None
        G.gd.load()
        self.assertEqual(G.gd.doc()['growth_funds'], before['growth_funds'])
        self.assertTrue(F.paid(F.PRODUCTS[822001]))
        self.claim(240626002, error=1)

    def test_partial_grant_failure_restores_items_and_claim_markers(self):
        S.buy(820005)
        before = copy.deepcopy(G.gd.doc())
        native = S.grant
        count = []
        def fail(i, n):
            count.append(i)
            if len(count) == 2:
                raise RuntimeError('injected failure')
            return native(i, n)
        with patch.object(S, 'grant', side_effect=fail):
            self.claim(2023120121, error=1)
        self.assertEqual(G.gd.doc(), before)


if __name__ == '__main__':
    unittest.main(verbosity=2)
