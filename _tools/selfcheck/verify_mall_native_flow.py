"""Native mall shelves, real catalogue, official-reference parity and purchase state."""
from pathlib import Path
import re
import unittest

from lupa.lua53 import LuaRuntime
from verify_equip_dungeon_client import ROOT, standard_chunk
import shop_official as O
import shop_sys as S
import stage366

OFFICIAL = Path(r'D:/BaiduNetdiskDownload/Client/Watcher of Realms/WOR')
MODULES = {
    'Service_Shop_Product':'UI/Services/Shop/Service_Shop_Product',
    'Service_Shop_Shelf':'UI/Services/Shop/Service_Shop_Shelf',
    'ShopData':'GameData/ShopData',
    'Panel_ShopShelf_Gift':'UI/Panels/Shop/Panel_ShopShelf_Gift',
    'Form_Shop':'UI/Form_Shop',
}


def chunks(root):
    raw=(root/'Watcher of Realms_Data/StreamingAssets/lua/logic.bin').read_bytes()
    raw=raw.translate(bytes(i^42 for i in range(256)))
    offsets=[m.start() for m in re.finditer(rb'\x1bLua\x53',raw)]+[len(raw)]
    out={}
    for start,end in zip(offsets,offsets[1:]):
        name=re.search(rb'/([a-zA-Z0-9_]+)\.lua',raw[start+30:start+400])
        if name and name[1].decode() in MODULES:
            out[name[1].decode()]=standard_chunk(raw[start:end])
    assert set(out)==set(MODULES)
    return out


class NativeMallTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.local=chunks(ROOT)
        cls.official=chunks(OFFICIAL)
        cls.source=(ROOT/'_tools/stage366.py').read_text(encoding='utf-8')

    def table(self,value):
        if isinstance(value,dict):
            return self.lua.table_from({k.encode() if isinstance(k,str) else k:self.table(v)
                                        for k,v in value.items()})
        if isinstance(value,(list,tuple)):
            return self.lua.table_from([self.table(v) for v in value])
        return value.encode() if isinstance(value,str) else value

    def setUp(self):
        self.lua=LuaRuntime(encoding=None)
        self.lua.execute(b'''
          function noop() end
          function class(name, super)
            local c={super=super}; c.__index=c
            if super then setmetatable(c,{__index=super}) end
            c.new=function(...) return setmetatable({},c) end
            return c
          end
          modules={}; fallback={EnableUpdate=noop, AddSku=noop}
          function require(name) return modules[name] or fallback end
          function typeof(v) return v end
          function IsZGame_CN() return false end
          function IsWindowsStandAlone() return true end
          function RawInterface() end
          function RegisterLuaUI() end
          function GetCommonText(v) return v end
          function Vector(x,y,z) return {x=x,y=y,z=z} end
          Vector2={New=Vector}
          CS={UnityEngine={PlayerPrefs={},UI={Text='text',LayoutRebuilder={ForceRebuildLayoutImmediate=noop}}}}
          ShopType={Banner=10,Activity=150,NewbieCN=90,BlackFriday=180,GPReward=240,
            Gift=30,Common=40,Skin=170,WCoin=160,Christmas=90,OpenServicePackage=80}
          ShopLimitType={NoLimit=0,Perpetual=4}
          ShopSoldOutStatus={Delete=2,Quest=3,MoveToEnd=1}
          ShopOptProductType={Common=999,Chained=1,Quest=3,Gift_18=4,Gift_18_Free=5}
          ShopProductType={Cash=4,Jump=5}; ShopShelfType={WCoinGiftShop=1602}
          setmetatable(ShopShelfType,{__index=function() return -9999 end})
          resourcesReady=true; resourceRequests={}
          DownloadManager={DownloadFileOnDepend=function() return resourcesReady end,
            DownloadFileOnDepends=function(names,kind)
              resourceRequests[#resourceRequests+1]=names; return resourcesReady end}
          ResourceType={UI=1,Texture=2,Atlas=3}
          CurrencyType={WCurrency=31011}; ShopStatuType={Normal=0,Hot=1,New=2}
          RedPointImageType={Reward=1}; UIHelper={SetRedPointImage=noop}
          UIUtil={SetDiscountColor=noop}; ResourceNumFormat=tostring; SetGraphicColor=noop
          DocDefines={STR_Shop_Free='Free',STR_Shop_Buy_SoldOut='Sold Out',STR_Shop_lock='Locked'}
          function string.split(s,sep)
            local t={}; for v in string.gmatch(s,'[^'..sep..']+') do t[#t+1]=v end; return t
          end
          function string.IsNullOrEmpty(s) return s==nil or s=='' end
          table.getn=function(t) return #t end
          table.empty=function(t) return not t or next(t)==nil end
          log={error=function(v) error(v) end,warn=noop,info=noop}
          now=1794355200; level=50
          mtTimeData=function() return {GetServerTimeS=function() return now end,
            GetServerTimeNextDay0Clock=function() return now+86400 end} end
          mtPlayerData=function() return {GetLevel=function() return level end,
            GetTotalTotalRecharge=function() return 0 end} end
          mtItemData=function() return {GetItemNumById=function() return 1000000 end} end
          EventCenter={Broadcast=noop}; EventDefine={Form_Shop_Refresh=1}
          function CustomizeReplace(text,keys,...) return text end
        ''')
        for name in MODULES:
            result=self.lua.eval(b'load')(self.local[name])()
            self.lua.globals().modules[MODULES[name].encode()]=result
            self.lua.globals()[name.encode()]=result
        self.lua.execute(b'''
          shop=ShopData; mtShopData=function() return shop end
          local shopIndex=getmetatable(shop).__index
          shopIndex._ScondUpdateAboutSkinShop=function(self)
            if self.m_bRefreshShop then return end
          end
          shop.GetDiamondProduct=function(_,sku) return {m_sProductId=sku,m_Hide=0} end
          shop.GetProductWCurrencyPrice=function(_,p)
            return p.vTokenPrice[1] and p.vTokenPrice[1].iNum or 0 end
          shop.GetDiamondProductShowPrice=function() return '9.99' end
          shop.GetShopShelfIdByProductId=function(_,pid) return productShelves[pid] end
          shop.GetShopTypeIdByShelfId=function(_,sid) return shelfTypes[sid] end
          mtActivityData=function() return {GetShopData=function() return configs end,
            GetCurrentActWCoinRecharge=function() return nil end} end
        ''')
        data=O.data(); configs={}; p_shelves={}; s_types={}
        for tid in (10,30,150,170,180,240,940):
            cfg=data['shopTypes'][tid]
            configs[tid]={'Id':tid,'Name':cfg['name'],'IsOpen':bool(cfg['putOnOpen']),
                          'ShopTypeOrder':cfg['order'],'Shelfs':{}}
        fields={'Id':'productId','Index':'index','PreProduct':'preProduct',
                'BeginTime':'beginTime','EndTime':'endTime','RealEndTime':'endTime',
                'SoldOutStatus':'soldOutStatus','LimitType':'limitType','LimitNum':'limitNum',
                'BuyMinLevel':'buyMinLevel','BuyMaxLevel':'buyMaxLevel',
                'ShowMinLevel':'showMinLevel','ShowMaxLevel':'showMaxLevel',
                'ItemsName':'name','ItemsDesc':'desc','ProductArt':'art',
                'OptProductType':'optProductType'}
        for sid,sh in data['shelves'].items():
            tid=sh['shopType']
            if tid not in configs:continue
            s_types[sid]=tid
            prods={}
            for row in data['products']:
                if row['shelfId']!=sid:continue
                p={k:row[v] for k,v in fields.items()}
                p.update(IsOpen=bool(row['putOnShelf']),ShowEndTime=False,
                         MainProductId=row['storeProductId'].split('&')[0],
                         ProductId=row['storeProductId'],CanBuyWithToken=bool(row['canBuyWithToken']),
                         PriceIdAndNum=[{'iID':i,'iNum':n} for i,n,_ in row['prices']],
                         vTokenPrice=[{'iID':i,'iNum':n} for i,n,_ in row['tokenPrices']],
                         Items=[{'iID':i,'iNum':n} for i,n,_ in row['rewards']],
                         HotStatus=0,Discount='',RefreshProduct=0,TotalRecharge=0,ProductType=4)
                prods[row['productId']]=p; p_shelves[row['productId']]=sid
            configs[tid]['Shelfs'][sid]={'Id':sid,'Name':sh['name'],'IsOpen':bool(sh['putOnOpen']),
                'RefreshType':sh['refreshType'],'iRegDayMin':sh['regDayMin'],
                'iRegDayMax':sh['regDayMax'],'SortIndex':sh['index'],'Products':prods}
        g=self.lua.globals()
        g.configs=self.table(configs); g.productShelves=self.table(p_shelves); g.shelfTypes=self.table(s_types)
        self.lua.execute(b'shop:_InitShopData()')
        self.lua.execute(b'Service_Shop_Product.RefreshCurrencyIconWithData=noop; Service_Shop_Product.RefreshCurrencyIcon=noop')
        self.lua.execute(stage366.mall_repair_patch().encode())
        offers = stage366.mall_native_offer_patch().split('-- Keep the native SetImage', 1)[0]
        self.lua.execute(offers.encode())
        start=self.source.index('do\n  pcall(function()\n    local sd = mtShopData()')
        end=self.source.index('-- ============================================================\n-- \u9636\u6bb5485d\uff1a',start)
        self.lua.execute(self.source[start:end].encode())

    def refresh(self):
        return self.lua.eval(b'shop:GetShopTypeDataList()')

    def test_three_requested_categories_have_real_products_not_empty_tabs(self):
        self.refresh()
        for tid,sid,total in ((180,1899,16),(240,2499,24),(940,9401,9)):
            sh=self.lua.globals().shop.m_ShopDataMap[tid].ShopShelfList[1]
            self.assertEqual(sh.Id,sid)
            self.assertEqual(len(sh.ProductList),total)
            self.assertTrue(sh.CheckResource)
            self.assertTrue(self.lua.globals().shop.m_ShopDataMap[tid].CheckResource)
            self.assertEqual(self.lua.globals().shop.m_ShopDataMap[tid].EndTime,0)

    def test_skin_store_is_visible_and_hides_ungrantable_legacy_cards(self):
        self.refresh()
        listed = [int(row.ShopTypeId) for row in self.refresh().values()]
        self.assertIn(170, listed)
        self.assertLess(listed.index(170), listed.index(180))
        shop = self.lua.globals().shop.m_ShopDataMap[170]
        shelf = shop.ShopShelfList[1]
        self.assertEqual(shelf.Id, 1701)
        self.assertTrue(shop.IsShow and shelf.IsShow)
        self.assertEqual(len(shelf.ProductList), 38)
        for pid in (1701001, 1701028, 1701037, 1701059, 1701061,
                    1701085, 1701088, 1701091, 1701095, 1701098, 1701111):
            self.assertFalse(shelf.ProductMap[pid].IsShow)

    def test_skin_store_second_update_repairs_stale_expired_shelf(self):
        self.refresh()
        self.lua.execute(b'''
          local shopIndex=getmetatable(shop).__index
          local nativeUpdate=function(self)
            if self.m_bRefreshShop then return end
          end
          shopIndex._ScondUpdateAboutSkinShop=nativeUpdate
          assert(mtShopData()==shop)
          assert(shopIndex._ScondUpdateAboutSkinShop~=nativeUpdate)
          local category=shop.m_ShopDataMap[170]
          local shelf=category.ShopShelfMapWithIdType[ShopShelfIdType.Static][1701]
          category.m_bRefreshShop=true
          category.IsShow=false
          category.ShopShelfList=nil
          shelf.IsShow=false
          shelf.ProductList=nil
          shop:_ScondUpdateAboutSkinShop()
          assert(category.m_bRefreshShop)
          assert(category.IsShow and shelf.IsShow)
          assert(#shelf.ProductList==38)
          assert(shelf.ProductMap[1701032].IsShow)
        ''')

    def test_sold_out_history_remains_visible_and_counts_are_not_reset(self):
        self.lua.execute(b'''
          for _,tid in ipairs({180,240,940}) do
            for _,sh in pairs(shop.m_ShopDataMap[tid].ShopShelfMapWithIdType[1]) do
              for _,p in pairs(sh.ProductMap) do p.BuyNum=p.LimitNum end
            end
          end
        ''')
        self.refresh()
        for tid,total in ((180,16),(240,24),(940,9)):
            products=self.lua.globals().shop.m_ShopDataMap[tid].ShopShelfList[1].ProductList
            self.assertEqual(len(products),total)
            for p in products.values():
                self.assertEqual(p.BuyNum,p.LimitNum)
                self.assertFalse(self.lua.globals()[b'__WOR_MALL_REPAIR'].canBuy(p))

    def test_hidden_chain_steps_and_unsupported_products_are_not_forced_open(self):
        self.refresh()
        self.lua.execute(b'''
          local sh=shop.m_ShopDataMap[150].ShopShelfMapWithIdType[1][1599]
          for _,p in ipairs(sh.ProductList) do assert(p.Id~=1599004 and p.Id~=1599005) end
          assert(not shop.m_ShopDataMap[940].ShopShelfList[1].ProductMap[9401009].IsShow)
          sh.ProductMap[1599003].BuyNum=1
          shop:GetShopTypeDataList()
          assert(sh.ProductMap[1599004].IsShow)
        ''')

    def test_native_factory_fallback_constructs_each_real_shelf_without_synthetic_detail(self):
        self.refresh()
        start=self.source.index('do\n  if not _G.__WOR_SHOP_SHELF_FALLBACK then')
        end=self.source.index('-- ============================================================\n-- \u9636\u6bb5485d-b',start)
        self.lua.execute(self.source[start:end].encode())
        self.lua.execute(b'''
          local gift=Panel_ShopShelf_Gift
          gift.new=function(form,parent,shelf) return {kind='native-gift',shelf=shelf,parent=parent} end
          modules['UI/Widgets/Shop/Panel_GiftPushShop']={new=function(form,parent,cb,shelf)
            return {kind='native-banner',shelf=shelf,parent=parent,callback=cb} end}
          local form=setmetatable({m_ShopContent={transform='content'}},Form_Shop)
          for _,tid in ipairs({10,150,180,240,940}) do
            local shelf=shop.m_ShopDataMap[tid].ShopShelfList[1]
            local panel=form:_CreateShopShelf(shelf,shelf.Id,ShopShelfIdType.Static)
            local expected=(tid==10 or tid==150) and 'native-banner' or 'native-gift'
            assert(panel.kind==expected and panel.shelf==shelf and panel.parent=='content')
            assert(not panel.m_OfflineLargeGiftDetail)
          end
          local shelf=shop.m_ShopDataMap[30].ShopShelfMapWithIdType[1][304]
          local panel=form:_CreateShopShelf(shelf,304,ShopShelfIdType.Static)
          assert(panel.kind=='native-gift' and panel.shelf==shelf)
        ''')

    def test_resource_gate_checks_native_card_and_detail_instead_of_missing_category(self):
        self.lua.execute(b'resourcesReady=false')
        self.refresh()
        self.assertFalse(self.lua.globals().shop.m_ShopDataMap[940].CheckResource)
        self.lua.execute(b'resourcesReady=true')
        self.refresh()
        self.lua.execute(b'''
          for _,tid in ipairs({180,240,940}) do
            assert(shop.m_ShopDataMap[tid].ShopShelfList[1].CheckResource)
            assert(shop.m_ShopDataMap[tid].CheckResource)
          end
          local last=resourceRequests[#resourceRequests]
          assert(last[1]=='Panel_ShopShelf_Gift' and last[2]=='Form_ConstGiftDetail')
        ''')

    def test_native_content_initialization_can_select_all_three_requested_shelves(self):
        self.refresh()
        self.lua.execute(b'''
          shop.GetProductsCurrency=function() return nil end
          shop.IsShowWCurrency=function() return false end
          local f=setmetatable({m_Shelf_InfinityPageListProxy={ClearAllSelect=noop},
            m_Shielf_InfinityGrid={gameObject={SetActive=noop}},
            m_Content_Root_VerticalLayoutGroup={padding={}},
            m_ResourceBar={RefreshVisiable=noop},_RefreshResourceBarWidth=noop,
            _InitShopShelf=function(self,shelf) self.selected=shelf end},Form_Shop)
          for _,tid in ipairs({180,240,940}) do
            f.m_CurrentShopType=tid
            f:_InitShop(shop.m_ShopDataMap[tid])
            assert(f.selected and f.m_CurrentShopShelfId==f.selected.Id)
            assert(#f.selected.ProductList>0)
          end
        ''')

    def test_native_daily_binder_uses_distinct_atlas_art_and_real_soldout_state(self):
        self.refresh()
        self.lua.execute(b'''
          function cache()
            local nodes={}
            local function node(name)
              if nodes[name] then return nodes[name] end
              local n={activeSelf=true,enabled=true,rect={width=120,height=40}}
              nodes[name]=n; n.gameObject=n; n.transform=n; n.parent=n
              n.SetActive=function(self,v) self.activeSelf=v end
              n.SetAutoSprite=function(self,s) self.art=s end
              n.GetComponent=function(self) return self end
              n.Find=function(self) return node('soldout-label') end
              return n
            end
            return {GameObject=function(_,n) return node(n) end,Text=function(_,n) return node(n) end,
              Image=function(_,n) return node(n) end,RectTransform=function(_,n) return node(n) end},nodes
          end
          local shelf=shop.m_ShopDataMap[30].ShopShelfMapWithIdType[1][304]
          -- Normal native shelf filtering is used for the daily categories.
          Service_Shop_Shelf._RefreshShopProductsShow(shelf,true)
          local p=shelf.ProductMap[304002]
          local form=setmetatable({m_Products={p},IsActive=function() return true end,
            _PushProductCountdown=noop},Panel_ShopShelf_Gift)
          local c,n=cache(); form:_OnBindItem(c,nil,0)
          assert(not n.c_Image_Soldout.activeSelf and n.c_Price.activeSelf)
          assert(n.c_Image_Gift_Icon.art=='shop_daypackage_07')
          p.BuyNum=p.LimitNum; form:_OnBindItem(c,nil,0)
          assert(n.c_Image_Soldout.activeSelf and not n.c_Price.activeSelf)
          assert(n['soldout-label'].text=='Sold Out')
          p.BuyNum=0; form:_OnBindItem(c,nil,0)
          assert(not n.c_Image_Soldout.activeSelf and n.c_Price.activeSelf)
        ''')

    def test_no_selector_overlay_or_one_year_countdown_in_final_patch(self):
        self.assertNotIn('largeGiftPanel._OnBindItem =',self.source)
        self.assertNotIn('styleGiftSelector',self.source)
        self.assertNotIn('syntheticShelves',self.source)
        self.assertNotIn('art == "" then return FALLBACK_GIFT_ART',self.source)

    def test_scoped_banner_views_use_native_negative_product_keys_and_real_product_objects(self):
        self.refresh()
        self.lua.execute(b'''
          for _,tid in ipairs({10,150}) do
            local seen={}
            for _,shelf in ipairs(shop.m_ShopDataMap[tid].ShopShelfList) do
              assert(shelf.OfflineNativeOffer and #shelf.ProductList==1)
              local p=shelf.ProductList[1]
              assert(shelf.Id==nil and shelf.ShopShelfGiftPushId==-p.Id)
              assert(not seen[p.Id]); seen[p.Id]=true
              assert(shelf.ProductMap[p.Id]==p and p.ShopTypeId==tid)
              assert(shop:GetShopProductData(p.Id)==p)
            end
          end
        ''')

    def test_banner_refresh_preserves_view_identity_and_purchase_counters(self):
        self.refresh()
        self.lua.execute(b'''
          local first=shop.m_ShopDataMap[10].ShopShelfList[1]
          local p=first.ProductList[1]; p.BuyNum=1
          shop:GetShopTypeDataList()
          local next=shop.m_ShopDataMap[10].ShopShelfList[1]
          assert(first==next and next.ProductList[1]==p and p.BuyNum==1)
        ''')

    def test_banner_resources_use_the_native_large_panel_without_affecting_daily_resources(self):
        self.refresh()
        self.lua.execute(b'''
          local source=shop.m_ShopDataMap[10].ShopShelfMapWithIdType[1][199]
          assert(__WOR_MALL_REPAIR.checkResources(source))
          assert(resourceRequests[#resourceRequests][1]=='Panel_ShopGiftPush')
          assert(#resourceRequests[#resourceRequests]==1)
          local daily=shop.m_ShopDataMap[30].ShopShelfMapWithIdType[1][304]
          local before=Service_Shop_Shelf.RefreshShopShelfShowWithResource
          assert(before==__WOR_MALL_REPAIR.checkResources)
          assert(not daily.OfflineNativeOffer)
        ''')

    def test_official_gift_binder_and_layout_logic_match_local_reference(self):
        for name in ('Panel_ShopShelf_Gift','Service_Shop_Product'):
            # Native build paths differ; compare executable functions without debug metadata.
            runtimes=[]
            for source in (self.local,self.official):
                lua=LuaRuntime(encoding=None)
                lua.execute(b'function class() return {} end; function require() return {} end')
                module=lua.eval(b'load')(source[name])()
                dumps={k:lua.eval(b'function(f) return string.dump(f,true) end')(v)
                       for k,v in module.items() if lua.eval(b'type')(v)==b'function'}
                runtimes.append(dumps)
            self.assertEqual(runtimes[0],runtimes[1],name)


if __name__=='__main__':unittest.main(verbosity=2)
