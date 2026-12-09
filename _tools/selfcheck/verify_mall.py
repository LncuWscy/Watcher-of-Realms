"""Mall lifecycle and purchases against private saves and official definitions."""
import copy
import time
import unittest
from unittest.mock import patch

import verify_guild_contract as G
import shop_official as O
import shop_activity
import shop_sys as S
import shop_handlers as H


class MallTest(unittest.TestCase):
    def setUp(self):
        p=patch.object(G.gd,'_D',G.gd._defaults());p.start();self.addCleanup(p.stop)
        self.now=int(time.mktime((2026,11,11,12,0,0,0,0,-1)))
        p=patch.object(S,'_now',return_value=self.now);p.start();self.addCleanup(p.stop)
        p=patch.object(G.us,'my_level',return_value=50);p.start();self.addCleanup(p.stop)
        G.gd.INF_ENABLED=False
        G.gd.add_item(31011,1000000)
        S.catalog(force=True)
        S._store()

    def call(self,pid,num=1,error=0,activity_id=0):
        ctx={'cs':G.proto2.enc_wrap(11755,{'iProductId':pid,'iNum':num,
                                           'iActivityId':activity_id})}
        raw,label=H.h_buy(ctx)
        self.assertEqual(ctx.get('response_code',0),error,label)
        from sdp import parse_struct
        _,used=parse_struct(raw);self.assertEqual(used,len(raw))
        return H.pushes(11755,ctx)

    def test_official_metadata_includes_level_and_predecessor(self):
        p=O.by_id(957002,active_only=False)
        self.assertEqual(p['preProduct'],957001)
        self.assertEqual((p['buyMinLevel'],p['buyMaxLevel']),(1,100))
        self.assertEqual((p['showMinLevel'],p['showMaxLevel']),(1,100))

    def test_templates_recover_only_authored_unambiguous_edges(self):
        for child,parent in ((1599004,1599003),(1599005,1599004),(1599008,1599007),
                             (1599009,1599008),(1599010,1599009),(1599011,1599010)):
            self.assertEqual(S.by_id(child)['preProduct'],parent)
        self.assertEqual(S.by_id(1599006)['preProduct'],0)

    def test_ambiguous_template_edges_are_not_invented(self):
        rows=copy.deepcopy(O.data()['products'])
        template=next(p for p in rows if p['productId']==1599004)
        template['preProduct']=0
        duplicate=dict(template,productId=8888888)
        rows.append(duplicate)
        O._restore_template_predecessors(rows)
        self.assertEqual(template['preProduct'],0)

    def test_historical_native_event_chains_are_published(self):
        ids={p['productId'] for p in S.catalog()}
        self.assertTrue({957001,957002,957003}.issubset(ids))
        self.assertTrue({957001,957002,957003}.issubset({r['iProductId'] for r in S.client_rows()}))

    def test_owned_activity_skin_bundle_is_reported_sold_out(self):
        import skin_store
        skin_store.grant([2174100])  # 310019 / Dragon Emperor, product 1599056
        row = next((r for r in S.client_rows(product_ids=[1599056])
                    if r['iProductId'] == 1599056), None)
        self.assertIsNotNone(row)
        self.assertEqual(row['iHasBuyNum'], S.by_id(1599056)['limitNum'])

    def test_skin_store_purchase_is_not_routed_to_skin_discount(self):
        import skin_sale
        import skin_store
        pid=1701032
        product=S.by_id(pid)
        self.assertEqual(product['shelfId'],1701)
        self.assertEqual(product['desc'],'普雷特斯·残阳之御')
        self.assertEqual(product['prices'],[(31011,3999,0)])
        self.assertIn(pid,skin_sale.SKIN_PRODUCTS)
        before=S.balance(31011)
        # Even if the client carries an unrelated skin-discount activity ID,
        # native SkinStore products must stay on the regular shop purchase path.
        stale_skin_sale_activity=skin_sale.CONFIG['activity_base']+1
        self.assertTrue(skin_sale.is_activity(stale_skin_sale_activity))
        pushes=self.call(pid,activity_id=stale_skin_sale_activity)
        self.assertEqual(S.balance(31011),before-3999)
        self.assertTrue(skin_store.owns(2282100))
        self.assertTrue(any(op==20207 for op,_body,_label in pushes))
        self.assertEqual(S.bought(pid),1)

    def test_skin_store_activity_is_not_client_expired(self):
        record=shop_activity.activity_record(now=self.now)
        self.assertEqual(record['iActivityId'],O.ACTIVITY_ID)
        self.assertEqual(record['iActivityType'],44)
        self.assertEqual((record['iBeginTime'],record['iEndTime']),
                         (shop_activity.SHOP_BEGIN,shop_activity.SHOP_END))
        self.assertEqual((record['iShowTimeBegin'],record['iShowTimeEnd']),
                         (shop_activity.SHOP_BEGIN,shop_activity.SHOP_END))
        self.assertEqual(record['iShowActivityControl'],1)
        product=S.by_id(1701032)
        self.assertLess(self.now,product['endTime'])

    def test_unimplemented_descriptor_gifts_stay_unbuyable(self):
        self.assertIsNone(S.by_id(199062))
        self.assertIsNone(S.by_id(199186))
        self.assertIsNone(S.by_id(9401009))

    def test_disabled_definitions_are_not_auto_published(self):
        row=copy.deepcopy(O.by_id(199003,active_only=False))
        row['putOnShelf']=0
        self.assertFalse(S.is_safe_gift_product(row))

    def test_template_chain_cannot_skip_first_or_second_step(self):
        before=copy.deepcopy(G.gd.doc())
        self.call(1599004,error=1);self.call(1599005,error=1)
        self.assertEqual(before,G.gd.doc())
        self.call(1599003)
        self.call(1599005,error=1)
        self.call(1599004);self.call(1599005)
        self.assertEqual([S.bought(p) for p in (1599003,1599004,1599005)],[1,1,1])

    def test_historical_chain_uses_its_native_predecessors(self):
        self.call(957002,error=1)
        self.call(957001);self.call(957002);self.call(957003)
        self.assertEqual(S.bought(957003),1)

    def test_next_day_resets_daily_chain_as_a_unit(self):
        self.call(1599003);self.call(1599004)
        with patch.object(S,'_now',return_value=self.now+86400):
            self.assertEqual(S.can_buy(1599004)['code'],'chain_locked')
            self.assertTrue(S.can_buy(1599003)['ok'])

    def test_sold_out_template_rejects_without_spending(self):
        self.call(1599003)
        before=copy.deepcopy(G.gd.doc())
        self.call(1599003,error=1)
        self.assertEqual(before,G.gd.doc())

    def test_level_gate_blocks_forged_purchase(self):
        p=S.by_id(199004)
        with patch.dict(p,{'buyMinLevel':10}), patch.object(G.us,'my_level',return_value=9):
            before=copy.deepcopy(G.gd.doc())
            self.assertEqual(S.can_buy(p['productId'])['code'],'level')
            self.call(p['productId'],error=1)
            self.assertEqual(before,G.gd.doc())

    def test_free_gifts_never_charge_tokens_and_respect_limit(self):
        for pid in (199001,199002):
            balance=S.balance(31011)
            self.call(pid)
            self.assertEqual(S.balance(31011),balance)
            self.assertEqual(S.bought(pid),1)
            self.call(pid,error=1)

    def test_partial_delivery_failure_rolls_back_price_items_and_count(self):
        before=copy.deepcopy(G.gd.doc());grant=S.grant;calls=[]
        def fail(*args):
            calls.append(args)
            if len(calls)==2:raise RuntimeError('injected partial delivery failure')
            return grant(*args)
        with patch.object(S,'grant',side_effect=fail):self.call(1599003,error=1)
        self.assertEqual(before,G.gd.doc())
        self.assertFalse(S.can_buy(1599004)['ok'])
        self.call(1599003)

    def test_month_limit_has_real_month_key_and_next_reset(self):
        self.assertEqual(S._period_key('month',self.now),'m:202611')
        end=S._period_end('month',self.now)
        self.assertEqual(time.strftime('%Y-%m-%d %H:%M:%S',time.localtime(end)),'2026-12-01 00:00:00')
        december=int(time.mktime((2026,12,15,0,0,0,0,0,-1)))
        self.assertEqual(time.strftime('%Y-%m-%d',time.localtime(S._period_end('month',december))),'2027-01-01')

    def test_old_monthly_purchase_is_preserved_until_next_month(self):
        p=next(p for p in S.catalog() if p['limitType']==3 and p['limitNum']>0 and not p.get('passKind'))
        pid=p['productId'];S._store()['buy'][str(pid)]={'key':'e','n':1}
        self.assertEqual(S.bought(pid,self.now),1)
        self.assertEqual(S._store()['buy'][str(pid)]['key'],'m:202611')
        self.assertEqual(S.bought(pid,S._period_end('month',self.now)+1),0)

    def test_chain_counters_survive_real_reload(self):
        self.call(1599003)
        G.gd.flush();G.state.load(G.state.SAVE_PATH);G.gd._D=None;G.gd.load()
        self.assertEqual(S.bought(1599003),1)
        self.assertTrue(S.can_buy(1599004)['ok'])

    def test_black_friday_accumulated_and_return_are_on_the_wire_with_real_counts(self):
        for sid,total in ((1899,16),(2499,24),(9401,9)):
            products=S.shelves()[sid]
            self.assertEqual(len(products),total)
            for p in products:
                S._record(p['productId'],p['limitNum'],self.now)
            rows=S.client_rows(shelf_id=sid)
            self.assertEqual(len(rows),total)
            for row in rows:
                pid=row['iProductId']
                self.assertEqual(row['iHasBuyNum'],S.by_id(pid)['limitNum'])
                self.assertEqual(S.can_buy(pid)['code'],'limit')

    def test_requested_categories_charge_and_deliver_their_exact_official_rewards(self):
        for pid in (1899001,2499001,9401002):
            p=S.by_id(pid)
            tokens=S.balance(31011)
            before={iid:S.balance(iid) for iid,_,_ in p['rewards']}
            self.call(pid)
            for iid,num,_ in p['rewards']:
                self.assertEqual(S.balance(iid)-before[iid],num)
            expected=sum(n for iid,n,_ in p['prices'] if iid==31011)
            self.assertEqual(tokens-S.balance(31011),expected)

    def test_daily_and_weekly_sold_out_reset_on_their_own_boundary(self):
        for pid in (304001,304002):
            self.call(pid)
            self.assertFalse(S.can_buy(pid)['ok'])
        tomorrow=self.now+86400
        self.assertEqual(S.bought(304001,tomorrow),0)
        self.assertEqual(S.bought(304002,tomorrow),1)


if __name__=='__main__':unittest.main(verbosity=2)
