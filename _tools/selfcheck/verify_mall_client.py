"""Native client price and layout regressions; no running client required."""
from pathlib import Path
import os
import re
import tempfile
import unittest
from unittest.mock import patch

from lupa.lua53 import LuaRuntime
from verify_equip_dungeon_client import standard_chunk, ROOT


class MallClientTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw=(ROOT/'Watcher of Realms_Data/StreamingAssets/lua/logic.bin').read_bytes()
        raw=raw.translate(bytes(i^42 for i in range(256)))
        offsets=[m.start() for m in re.finditer(rb'\x1bLua\x53',raw)]+[len(raw)]
        for start,end in zip(offsets,offsets[1:]):
            if b'/Service_Shop_Product.lua' in raw[start+30:start+400]:
                cls.native=standard_chunk(raw[start:end]);break
        else:raise AssertionError('Native shop price service missing')

    def setUp(self):
        self.lua=LuaRuntime(encoding=None)
        self.lua.execute(b'''
          function noop() end
          function typeof(value) return value end
          function Vector(x,y,z) return {x=x,y=y,z=z} end
          function IsWindowsStandAlone() return true end
          function GetCommonText(id) return id end
          DocDefines={STR_Shop_Free='free'}
          CurrencyType={WCurrency=31011}
          ShopProductType={Cash=4}
          ResourceNumFormat=tostring; SetGraphicColor=noop
          CS={UnityEngine={RectTransform='rect',Vector2=Vector,Vector3=Vector,UI={
            Button='button', GridLayoutGroup={Constraint={FixedColumnCount=1}},
            LayoutRebuilder={ForceRebuildLayoutImmediate=noop}}}}
          bag={GetItemNumById=function() return 100000 end}
          mtItemData=function() return bag end
          level=50; mtPlayerData=function() return {GetLevel=function() return level end} end
          products={}
          shop={GetShopProductData=function(_,pid) return products[pid] end,
            GetDiamondProduct=function() return {m_sProductId='free'} end,
            GetDiamondProductShowPrice=function() return nil end,
            GetProductWCurrencyPrice=function() return 0 end}
          mtShopData=function() return shop end
          activityClass={CheckSkinShopHasProduct=function() return false end}
          activity=setmetatable({}, {__index=activityClass})
          mtActivityData=function() return activity end
          function node(width,height)
            local n={activeSelf=true,rect={width=width or 0,height=height or 0}}
            n.gameObject=n; n.transform=n; n.parent=n
            n.GetComponent=function(self) return self end
            n.SetActive=function(self,value) self.activeSelf=value end
            n.SetAsFirstSibling=noop; n.SetAsLastSibling=noop
            n.SetParent=function() error('native hierarchy must not be flattened') end
            return n
          end
          __WOR_MALL_PREDECESSORS={[1599004]=1599003,[1599005]=1599004}
        ''')
        self.service=self.lua.eval(b'load')(self.native)()
        self.lua.globals().service=self.service
        self.lua.execute(b'''
          service.RefreshCurrencyIcon=noop; service.RefreshCurrencyIconWithData=noop
          gift={_OnBindItem=noop}
          shelfService={RefreshShopShelfShowWithResource=noop}
          function require(name)
            if name=='UI/Panels/Shop/Panel_ShopShelf_Gift' then return gift end
            if name=='UI/Services/Shop/Service_Shop_Shelf' then return shelfService end
            return service
          end
        ''')
        self.patch=(ROOT/'_tools/mall_repair_patch.lua').read_bytes()

    def install(self):
        self.lua.execute(self.patch)
        return self.lua.globals()[b'__WOR_MALL_REPAIR']

    def test_native_free_price_nil_is_replaced_without_changing_paid_price(self):
        self.lua.execute(b"product={Id=199001,MainProductId='free',PriceIdAndNum={},StoreConfig={m_sProductId='free'}}; image=node(); text={}")
        g=self.lua.globals()
        self.service.RefreshProductPrice(g.product,g.image,g.text)
        self.assertIsNone(g.text.text)
        self.install()
        self.service.RefreshProductPrice(g.product,g.image,g.text)
        self.assertEqual(g.text.text,b'free')
        self.assertFalse(g.image.activeSelf)
        self.lua.execute(b"product.PriceIdAndNum={{iID=31011,iNum=299}}")
        self.service.RefreshProductPrice(g.product,g.image,g.text)
        self.assertEqual(g.text.text,b'299')

    def test_free_detection_never_waives_explicit_price(self):
        state=self.install()
        for code,expected in ((b"{MainProductId='free'}",True),
                              (b"{MainProductId='free',PriceIdAndNum={{iID=31011,iNum=1}}}",False),
                              (b"{MainProductId='free',vTokenPrice={{iID=31011,iNum=1}}}",False),
                              (b"{MainProductId='diamond_9.99'}",False)):
            self.assertEqual(state.isFree(self.lua.eval(code)),expected)

    def test_native_card_price_refresh_shows_free_and_hides_currency(self):
        self.install()
        self.lua.execute(b'''
          entries={}
          cache={}
          function cache:GameObject(name)
            entries[name]=entries[name] or node(100,30)
            return entries[name]
          end
          cache.RectTransform=cache.GameObject; cache.Text=cache.GameObject; cache.Image=cache.GameObject
          p={Id=199001,MainProductId='free',PriceIdAndNum={},StoreConfig={m_sProductId='free'}}
        ''')
        g=self.lua.globals()
        self.service.RefreshProductPriceWithWCurrency(g.p,g.cache)
        self.assertEqual(g.entries[b'c_Text_Price'].text,b'free')
        self.assertFalse(g.entries[b'c_Image_Currency_Icon'].activeSelf)
        self.assertFalse(g.entries[b'c_Text_WCurrency'].activeSelf)

    def test_template_chain_and_sold_out_gate(self):
        state=self.install()
        self.lua.execute(b"p={Id=1599004,OptProductType=1,LimitNum=1,BuyNum=0}; products[1599003]={BuyNum=0,LimitNum=1}")
        g=self.lua.globals()
        self.assertFalse(state.canBuy(g.p))
        self.lua.execute(b'products[1599003].BuyNum=1')
        self.assertTrue(state.canBuy(g.p))
        self.lua.execute(b'p.BuyNum=1')
        self.assertFalse(state.canBuy(g.p))

    def test_level_gate_and_historical_date_policy(self):
        state=self.install()
        p=self.lua.eval(b'{Id=1599004,OptProductType=1,BuyMinLevel=60,BuyMaxLevel=100,BeginTime=1,EndTime=2,RealEndTime=2}')
        self.assertFalse(state.canBuy(p))
        state.prepareProduct(p)
        self.assertEqual(p.PreProduct,1599003)
        self.assertEqual(p.BuyMinLevel,60)
        self.assertEqual(p.EndTime,0)

    def test_skin_store_direct_buy_ignores_expired_activity_metadata(self):
        patch=(ROOT/'_tools/skin_store_purchase_patch.lua').read_bytes()
        self.lua.execute(b'''
          captured=nil; directCalls=0
          CS.UnityEngine.Time={realtimeSinceStartup=1}
          product={Id=1701032,ShopTypeId=170,ShopShelfId=1701,BuyNum=0,
            CanBuyWithToken=true,iActivityId=1900000001,PriceIdAndNum={},
            vTokenPrice={},StoreConfig={m_voucherprice='31011 3999'}}
          products[1701032]=product
          __WOR_TOKEN_SHOP_LOCAL={prices=function(p)
            if p.StoreConfig.m_voucherprice=='31011 3999' then
              return {{iID=31011,iNum=3999}}
            end
          end}
          local function wrap(send)
            return function(self,...) return send(self,...) end
          end
          local class={SendMessage_Shop_Buy=wrap(wrap(function(self,...)
            captured=table.pack(...); return 'sent'
          end))}
          setmetatable(shop,{__index=class})
          shop.GetShopProductData=function(_,pid) return products[pid] end
          service.DirectBuy=function(...) directCalls=directCalls+1; return 'native-direct' end
        ''')
        self.lua.execute(patch)
        self.lua.execute(b"assert(service.DirectBuy(product)==true)")
        self.lua.execute(b'''
          assert(captured and captured[1]==1701032 and captured[2]==1)
          assert(captured[3]==31011 and captured[4]==true and captured[5]==0)
          assert(product.iActivityId==1900000001)
          assert(__WOR_SKIN_STORE_PURCHASE.last.pid==1701032)
          local other={Id=1899001,ShopTypeId=180,ShopShelfId=1899}
          assert(service.DirectBuy(other)=='native-direct' and directCalls==1)
        ''')

    def test_skin_store_purchase_gate_bypasses_only_store_skin_products(self):
        patch=(ROOT/'_tools/skin_store_purchase_patch.lua').read_bytes()
        self.lua.execute(b'''
          activityClass={CheckSkinShopHasProduct=function(_,pid) return pid==1901001 end}
          activity=setmetatable({}, {__index=activityClass})
          function mtActivityData() return activity end
          products[1701032]={Id=1701032,ShopTypeId=170,ShopShelfId=1701}
          products[1701033]={Id=1701033,ShopTypeId=170,ShopShelfId=1702}
          products[1901001]={Id=1901001,ShopTypeId=190,ShopShelfId=1901}
        ''')
        self.lua.execute(patch)
        self.lua.execute(b'''
          assert(__WOR_SKIN_STORE_PURCHASE.expiryGateInstalled)
          assert(activity:CheckSkinShopHasProduct(1701032)==true)
          assert(activity:CheckSkinShopHasProduct(1701033)==false)
          assert(activity:CheckSkinShopHasProduct(1901001)==true)
          assert(activity:CheckSkinShopHasProduct(1901002)==false)
        ''')


    def test_idempotent_install(self):
        self.install()
        self.lua.execute(b'patched=service.RefreshProductPrice')
        self.lua.execute(self.patch)
        self.lua.execute(b'assert(patched==service.RefreshProductPrice)')

    def test_native_layout_is_not_replaced_by_synthetic_detail(self):
        state=self.install()
        self.assertIsNone(state.fit)
        self.assertIsNone(state.prepareDetail)


    def test_final_paired_startup_compiles_and_contains_template_edges(self):
        import stage366
        import dlc_delivery
        with tempfile.TemporaryDirectory(prefix='mall_lua_') as folder:
            with patch.dict(os.environ,{'LOCALAPPDATA':folder}):
                source=dlc_delivery.compose(ROOT,stage366.patch_with_shop_state()).encode('utf-8')
        self.assertIn(b'[1599004]=1599003',source)
        self.assertIn(self.patch.strip(),source)
        loaded=self.lua.eval(b'load')(source)
        self.assertFalse(isinstance(loaded,tuple),loaded)


if __name__=='__main__':unittest.main(verbosity=2)
