"""Scoped background routing, real PNGs and native fund display, offline only."""
import hashlib
import json
from pathlib import Path
import re
import unittest
from unittest.mock import patch

from PIL import Image
from lupa.lua53 import LuaRuntime
from verify_equip_dungeon_client import ROOT, standard_chunk
import growth_fund as F
import shop_official as O
from sdp import T_NEG, T_POS

ART = ROOT / 'Watcher of Realms_Data/StreamingAssets/OfflineMallArt'


def native_chunks():
    raw = (ROOT / 'Watcher of Realms_Data/StreamingAssets/lua/logic.bin').read_bytes()
    raw = raw.translate(bytes(i ^ 42 for i in range(256)))
    starts = [m.start() for m in re.finditer(rb'\x1bLua\x53', raw)] + [len(raw)]
    out = {}
    for start, end in zip(starts, starts[1:]):
        match = re.search(rb'/([a-zA-Z0-9_]+)\.lua', raw[start+30:start+400])
        if match and match[1] in (b'ActivityData_GrowthFund', b'Panel_GiftPushShop'):
            out[match[1].decode()] = standard_chunk(raw[start:end])
    return out


class ScopedClientTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.native = native_chunks()

    def setUp(self):
        self.lua = LuaRuntime(encoding=None)
        self.lua.execute(b'''
          function noop() end
          function class(name,super)
            local c={super=super}; c.__index=c
            if super then for k,v in pairs(super) do if c[k]==nil then c[k]=v end end end
            return c
          end
          function typeof(v) return v end
          modules={}; function require(n) return modules[n] or {} end
          function string.split(s,sep)
            local t={}; for value in string.gmatch(s,'[^'..sep..']+') do t[#t+1]=value end; return t
          end
          mtFunctionData=function() return {GetUnlocking=function() return true end,
            FunctionType={Base=1}} end
          MTTD={Function_GrowthFund=1,ActivityType_GrowthFund=52}
          GrowthFundQuestType={LoginDays=1}
          table.empty=function(t) return not t or next(t)==nil end
          table.getn=function(t) return #t end
          table.unserialize=function(t) return assert(load('return '..t,'fund','t',{}))() end
          level=55
          mtPlayerData=function() return {GetLevel=function() return level end} end
          ShopShelfType={GrowthFundShelfId3=823,GrowthFundShelfId4=824,GrowthFundShelfId5=825}
          EventCenter={Broadcast=noop}; EventDefine={}
          mtStageData=function() return {IsStagePass=function() return true end} end
          modules['Activity/ActBaseData']={new=function()
            return {parse_base=function(self,record)
              for k,v in pairs(record) do self[k]=v end
              self.checkCondition=function(self) return level>=(self.iMinLevel or 1) end
            end}
          end}
        ''')

    def table(self, value):
        if isinstance(value, dict):
            return self.lua.table_from({k.encode() if isinstance(k, str) else k: self.table(v) for k, v in value.items()})
        if isinstance(value, (list, tuple)):
            return self.lua.table_from([self.table(v) for v in value])
        return value.encode() if isinstance(value, str) else value

    def install_funds(self, records=None):
        def unpack(data, _definition):
            fields = O._top(data)
            values = {f.tag: f.value for f in fields}
            return self.table({'bUnlock': bool(values.get(0, 0)),
                               'vPayReward': [int(f.value) for f in values.get(1, (None, []))[1]],
                               'vFreeReward': [int(f.value) for f in values.get(2, (None, []))[1]]})
        self.lua.globals().sdp = self.lua.table_from({b'unpack': unpack})
        self.lua.execute(b'MTTDProto={CmdActGrowthFund_Status={}}')
        module = self.lua.eval(b'load')(self.native['ActivityData_GrowthFund'])()
        self.lua.globals().activity = module
        self.lua.execute(b'activity:__ResetData()')
        if records is None:
            records = [dict(fund['record'], sStatusDataSdp=b'\x70\x80') for fund in F.FUNDS.values()]
        for record in records:
            module[b'__ParseBaseData'](module, self.table(record))
        module[b'__ParseSelfData'](module)
        return module

    def test_server_status_bytes_drive_native_paid_and_claimed_checks(self):
        doc = {'growth_funds': {'240626001': {'free': [22], 'paid': [20]}}}
        with patch.object(F, 'paid', return_value=True), patch.object(F.gamedata, 'doc', return_value=doc):
            activity = self.install_funds(F.activity_records())
        self.assertTrue(activity.IsGrowthFundPayed(activity, 821))
        # Native flag=false selects the paid track, true the free track.
        self.assertTrue(activity.IsGrowthRewardReceived(activity, 821, 20, False))
        self.assertTrue(activity.IsGrowthRewardReceived(activity, 821, 22, True))
        self.assertFalse(activity.IsGrowthRewardReceived(activity, 821, 25, False))

    def test_native_banner_constructor_refresh_and_buy_keep_the_original_product(self):
        self.lua.execute(b'''
          modules['UI/Widgets/Shop/Panel_GiftPushBase']={ctor=function(self,form,parent,cb)
            self.m_Form=form; self.m_Parent=parent; self.m_BuyCb=cb end}
          mtActivityData=function() return {GetGiftPushsById=function() return nil,nil end} end
          CashBuyFormType={Shop=1}
          mtShopData=function() return {CheckCanBuyGiftPush=function(_,p,id,flag,kind)
            boughtProduct=p; boughtShelf=id; boughtKind=kind end} end
        ''')
        module = self.lua.eval(b'load')(self.native['Panel_GiftPushShop'])()
        self.lua.globals().banner = module
        self.lua.execute(b'''
          product={Id=1599001,BuyNum=0,StoreConfig={m_sProductId='diamond_9.99'}}
          shelf={ShopShelfGiftPushId=-product.Id,ProductMap={[product.Id]=product}}
          panel={}; banner.ctor(panel,'form','content',nil,shelf)
          banner._GetShopData(panel)
          assert(panel.m_GiftPushData==product and panel.m_Parent=='content')
          banner.OnBuyPushGiftClicked(panel)
          assert(boughtProduct==product and boughtShelf==-1599001 and boughtKind==1)
          assert(product.BuyNum==0)
        ''')

    def test_scoped_native_banner_buys_use_existing_offline_purchase_route_only(self):
        self.install_art()
        self.lua.execute(b'''
          local panel=modules['UI/Widgets/Shop/Panel_GiftPushBase']
          local legacyCalls=0
          panel.OnBuyPushGiftClicked=function() legacyCalls=legacyCalls+1 end
          panel.new=function(form,parent,cb,shelf) return setmetatable({m_ShopShelfData=shelf},{__index=panel}) end
          modules['UI/Widgets/Shop/Panel_GiftPushShop']=panel
          __WOR_MALL_REPAIR.canBuy=function(p) return p.BuyNum<p.LimitNum end
          CashBuyFormType={Shop=1}
          mtShopData=function() return {CashPurchaseByProductId=function(_,id,kind)
            boughtId=id; boughtKind=kind end} end
          local p={Id=1599001,BuyNum=0,LimitNum=1}
          local view={OfflineNativeOffer=true,ProductList={p}}
          local instance=__WOR_MALL_REPAIR.createNativeOfferPanel({m_ShopContent={transform={}}},view)
          instance:OnBuyPushGiftClicked()
          assert(boughtId==1599001 and boughtKind==1 and legacyCalls==0)
          boughtId=nil; p.BuyNum=1; instance:OnBuyPushGiftClicked()
          assert(boughtId==nil and legacyCalls==0)
          instance.m_ShopShelfData={ShopTypeId=90}
          instance:OnBuyPushGiftClicked()
          assert(legacyCalls==1)
        ''')

    def test_real_native_fund_filters_show_all_three_at_the_original_level_gates(self):
        activity = self.install_funds()
        for level, expected in ((19, [True, False, False]), (20, [True, True, False]), (35, [True, True, True])):
            self.lua.globals().level = level
            self.assertEqual([activity.JudgeDisplayGrowthFund(activity, sid) for sid in (820,821,822)], expected)

    def test_real_native_fund_panel_data_contains_exact_official_free_and_paid_rewards(self):
        activity = self.install_funds()
        levels = activity.GetGrowthFundRewards(activity, 821)
        self.assertEqual(list(levels.values()), [20,22,25,27,30,32,35])
        paid, free = activity.GetGrowthFundRewards(activity, 821, 20)
        self.assertEqual(paid[1][1], 8)
        self.assertEqual(paid[1][2], 8)
        self.assertIsNone(free)
        self.assertFalse(activity.IsGrowthFundPayed(activity, 821))
        self.assertEqual(activity.GetGrowthFundIconCDNPic(activity, 821),
                         b'zgame/activity/GrowthFund/shop_growthfund_bg_2_all.png')

    def install_art(self):
        self.lua.globals().streamingPath = str(ART.parent).replace('\\', '/').encode()
        self.lua.execute(b'''
          __WOR_MALL_REPAIR={}
          ShopStatuType={New=2,Hot=1}; ShopShelfIdType={GiftPush=2}
          modules['UI/Services/Shop/Service_Shop_Shelf']={RefreshShopShelfShowWithResource=noop}
          originalCalls=0; requests={}; loads=0
          UIUtil={ParseLanguageUrl=function(p) return p end,
            LoadSpriteFormCDN=function(path,cb) originalCalls=originalCalls+1; return 'original' end}
          function request(self)
            UIUtil.LoadSpriteFormCDN(self.path,function(ok,sprite,w,h)
              self.result={ok=ok,sprite=sprite,width=w,height=h}
            end)
            if self.fail then error('native refresh failure') end
          end
          modules['UI/Widgets/Shop/Panel_GiftPushBase']={_RefreshGiftPush=request}
          modules['UI/Widgets/Shop/Panel_ShopShelf_ChainedGift_Pop']={_RefreshView=request}
          modules['UI/Widgets/Shop/Panel_GrowthFund']={_InitUI=request,_RefreshTitleImage=request}
          modules['UI/Panels/Shop/Panel_ShopShelf_SkinStore']={
            _SetGiftIcon=function(self,image,path,isover) return 'native' end}
          CS={System={IO={File={ReadAllBytes=function(path) return path end}}},UnityEngine={
            Application={streamingAssetsPath=streamingPath},TextureFormat={RGBA32=1},
            Texture2D=function() return {} end,
            ImageConversion={LoadImage=function(texture,data)
              loads=loads+1; texture.width=920; texture.height=524; return true end},
            Rect=function(x,y,w,h) return {width=w,height=h} end,
            Vector2=function(x,y) return {x=x,y=y} end,
            Sprite={Create=function(texture,rect) return {rect=rect} end}}}
        ''')
        self.lua.globals().CS[b'System'][b'IO'][b'File'][b'ReadAllText'] = (
            lambda path: Path(path.decode('utf-8')).read_bytes())
        self.lua.execute((ROOT / '_tools/mall_native_offer_patch.lua').read_bytes())

    def test_scoped_background_loader_calls_native_callbacks_without_changing_layout(self):
        self.install_art()
        self.lua.execute(b'''
          local p={m_ShopShelfData={ShopTypeId=150},
            path='zgame/shop/pushgift_New/Pushgift_Heropack_Lord_01_New_all.png'}
          modules['UI/Widgets/Shop/Panel_GiftPushBase']._RefreshGiftPush(p)
          assert(p.result.ok and p.result.width==920 and p.result.height==524)
          assert(originalCalls==0 and loads==1)
          modules['UI/Widgets/Shop/Panel_GiftPushBase']._RefreshGiftPush(p)
          assert(loads==1 and __WOR_MALL_NATIVE_ART.depth==0)
        ''')

    def test_skin_store_uses_local_product_art_without_changing_native_binder(self):
        self.install_art()
        self.lua.execute(b'''
          local image={}
          local panel=modules['UI/Panels/Shop/Panel_ShopShelf_SkinStore']
          local result=panel._SetGiftIcon({},image,
            'zgame/activity/SkinShop/shop_skincard_skin2264_all.png',false)
          assert(result==true and image.enabled and image.sprite~=nil)
          assert(originalCalls==0 and loads==1)
        ''')

    def test_daily_cards_monthly_privilege_diamonds_and_wcoin_keep_original_art_loader(self):
        self.install_art()
        self.lua.execute(b'''
          local path='zgame/shop/pushgift_New/Pushgift_Heropack_Lord_01_New_all.png'
          for _,tid in ipairs({30,50,70,40,130,160}) do
            local p={m_ShopShelfData={ShopTypeId=tid},path=path}
            modules['UI/Widgets/Shop/Panel_GiftPushBase']._RefreshGiftPush(p)
            assert(p.result==nil)
          end
          assert(originalCalls==6 and loads==0)
          UIUtil.LoadSpriteFormCDN(path)
          assert(originalCalls==7 and loads==0)
        ''')

    def test_native_refresh_errors_restore_scope_and_unknown_art_uses_original_loader(self):
        self.install_art()
        self.lua.execute(b'''
          local p={m_ShopShelfData={ShopTypeId=90},path='unknown.png',fail=true}
          assert(not pcall(modules['UI/Widgets/Shop/Panel_GiftPushBase']._RefreshGiftPush,p))
          assert(__WOR_MALL_NATIVE_ART.depth==0 and originalCalls==1)
        ''')

    def test_all_backgrounds_are_real_nonblank_pngs_with_matching_hashes(self):
        manifest = json.loads((ART / 'manifest.json').read_text())
        self.assertGreaterEqual(len(manifest), 264)
        skin_paths = {row['path'] for row in manifest
                      if '/SkinShop/' in row.get('path', '')}
        self.assertGreaterEqual(len(skin_paths), 38)
        for row in manifest:
            self.assertTrue(row['ok'], row)
            file = ART / row['file']
            self.assertEqual(hashlib.sha256(file.read_bytes()).hexdigest(), row['sha256'])
            with Image.open(file) as image:
                self.assertEqual(image.size, (row['width'], row['height']))
                extrema = image.convert('RGB').getextrema()
                self.assertTrue(any(low != high for low, high in extrema), row['path'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
