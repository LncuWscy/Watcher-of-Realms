"""Four one-purchase summon offers: native login, push, filtering and economics."""
import copy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from _portroot import ROOT as _ROOT
import gamedata as G
import shop_sys as S
import shop_handlers as H
import proto2
import state
from sdp import parse_struct
import verify_mall_native_flow as native

ROOT = Path(_ROOT)
IDS = (199087, 199088, 199089, 199090)


class SummonGiftClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        native.NativeMallTest.setUpClass()

    def setUp(self):
        self.fixture = native.NativeMallTest()
        self.fixture.setUp()
        self.lua = self.fixture.lua
        self.lua.execute(b'''
          EventDefine.Form_Shop_Refresh='refresh'
          events=0; EventCenter.Broadcast=function(_,kind) if kind=='refresh' then events=events+1 end end
        ''')

    def refresh(self):
        self.fixture.refresh()

    def shown(self):
        return [int(v.ProductList[1].Id) for v in self.lua.globals().shop.m_ShopDataMap[10].ShopShelfList.values()]

    def wire_rows(self, counts):
        return self.fixture.table([{'iProductId':pid,'iHasBuyNum':n,'iNextFreshTime':0,'iExpireTime':0}
                                   for pid, n in counts.items()])

    def test_native_getlist_loads_existing_purchases_and_hides_all_four(self):
        self.lua.execute(b'shop.GenerateDynamicShopShelfByShopTypeId=noop; shop.RefreshFirstCharge=noop')
        self.lua.execute(b'mtActivityData=function()return{CheckFirstChargeData=noop,GetShopData=function()return configs end,GetCurrentActWCoinRecharge=function()return nil end}end')
        self.lua.globals().rows = self.wire_rows(dict.fromkeys(IDS, 1))
        self.lua.execute(b'shop:HandlerMessage_Shop_GetList({vAllProduct=rows},0)')
        self.refresh()
        for pid in IDS:
            self.assertNotIn(pid, self.shown())
            product = self.lua.globals().shop.GetShopProductData(self.lua.globals().shop, pid)
            self.assertEqual(product.BuyNum, 1)
            self.assertEqual(product.LimitType, 4)
            self.assertEqual(product.SoldOutStatus, 2)

    def test_unbought_offers_remain_visible_and_metadata_has_original_limits_prices(self):
        self.refresh()
        for pid in IDS:
            self.assertIn(pid, self.shown())
            p = self.lua.globals().shop.GetShopProductData(self.lua.globals().shop, pid)
            self.assertEqual(p.LimitNum, 1)
            self.assertEqual(p.BuyNum, 0)
            self.assertTrue(self.lua.globals()[b'__WOR_MALL_REPAIR'].canBuy(p))

    def test_real_incremental_push_removes_each_offer_before_refresh_event(self):
        self.refresh()
        before = set(self.shown())
        for pid in IDS:
            self.lua.globals().rows = self.wire_rows({pid: 1})
            self.lua.execute(b'shop:HandlerMessage_Push_ShopItem({vAllFreshProduct=rows},0)')
            self.assertNotIn(pid, self.shown())
            before.remove(pid)
            self.assertEqual(set(self.shown()), before)
        self.assertEqual(self.lua.eval(b'events'), 4)

    def test_duplicate_push_reopen_and_all_bought_do_not_restore_cached_views(self):
        self.refresh()
        self.lua.globals().rows = self.wire_rows(dict.fromkeys(IDS, 1))
        for _ in range(3):
            self.lua.execute(b'shop:HandlerMessage_Push_ShopItem({vAllFreshProduct=rows},0)')
            self.refresh()
            self.assertFalse(set(IDS) & set(self.shown()))

    def test_scope_keeps_other_unlimited_metadata_and_soldout_history(self):
        self.refresh()
        self.lua.execute(b'''
          local other=shop:GetShopProductData(199001)
          other.BuyNum=1
          for _,tid in ipairs({180,240,940}) do
            for _,sh in pairs(shop.m_ShopDataMap[tid].ShopShelfMapWithIdType[1]) do
              for _,p in pairs(sh.ProductMap) do p.BuyNum=p.LimitNum end
            end
          end
        ''')
        self.refresh()
        other = self.lua.globals().shop.GetShopProductData(self.lua.globals().shop, 199001)
        self.assertEqual(other.LimitType, 1)
        for tid, count in ((180,16),(240,24),(940,9)):
            self.assertEqual(len(self.lua.globals().shop.m_ShopDataMap[tid].ShopShelfList[1].ProductList), count)

    def test_missing_rows_do_not_invent_purchases_and_counts_can_reconcile_to_zero(self):
        self.refresh()
        self.lua.globals().rows = self.wire_rows({199087: 1})
        self.lua.execute(b'shop:HandlerMessage_Push_ShopItem({vAllFreshProduct=rows},0)')
        self.assertNotIn(199087, self.shown())
        self.assertIn(199088, self.shown())
        self.lua.globals().rows = self.wire_rows({199087: 0})
        self.lua.execute(b'shop:HandlerMessage_Push_ShopItem({vAllFreshProduct=rows},0)')
        self.assertIn(199087, self.shown())


class SummonGiftServerTests(unittest.TestCase):
    def setUp(self):
        self.player = G._defaults()
        for fixture in (patch.object(G,'_D',self.player), patch.object(G,'flush'),
                        patch.object(G,'INF_ENABLED',False), patch('union_state.my_level',return_value=50),
                        patch.object(state,'_data',state._defaults()), patch.object(state,'_loaded',True),
                        patch.object(state,'_dirty',False)):
            fixture.start()
            self.addCleanup(fixture.stop)
        G.add_item(31011, 10000)

    def test_actual_four_prices_rewards_limit_and_repeated_purchase_rejected(self):
        for pid, price, blue, diamonds, coin in (
                (199087,999,5,300,20000), (199088,1499,8,300,50000),
                (199089,1499,15,300,80000), (199090,499,5,200,50000)):
            p=S.by_id(pid)
            self.assertEqual(p['rewards'],[(8,blue,0),(4,diamonds,0),(1,coin,0)])
            self.assertEqual(p['prices'],[(31011,price,0)])
            self.assertEqual(p['limitNum'],1)
            before=G.item_count(31011)
            ctx={'cs':proto2.enc_wrap(11755,{'iProductId':pid,'iNum':1,'iCostItemId':31011})}
            _,label=H.h_buy(ctx)
            self.assertFalse(ctx.get('response_code'),label)
            self.assertEqual(G.item_count(31011),before-price)
            self.assertTrue(any(op==20105 for op,_,_ in H.pushes(11755,ctx)))
            old=copy.deepcopy(self.player)
            self.assertEqual(S.buy(pid)['code'],'limit')
            self.assertEqual(self.player,old)

    def test_existing_receipts_survive_reload_and_report_authoritative_counts(self):
        self.player.setdefault('shop',{})['buy']={str(pid):{'key':'n','n':1} for pid in IDS}
        restored=json.loads(json.dumps(self.player))
        with patch.object(G,'_D',restored):
            rows=S.client_rows(product_ids=IDS)
            self.assertEqual({r['iProductId']:r['iHasBuyNum'] for r in rows},dict.fromkeys(IDS,1))
            for pid in IDS:
                self.assertEqual(S.left(pid),0)


if __name__=='__main__':
    unittest.main()
