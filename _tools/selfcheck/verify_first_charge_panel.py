"""Exercise native first-charge async initialization, not a replacement panel."""
import re
from pathlib import Path
import unittest

from lupa.lua53 import LuaRuntime
from verify_equip_dungeon_client import standard_chunk

ROOT = Path(__file__).resolve().parents[2]


class FirstChargePanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = (ROOT / 'Watcher of Realms_Data/StreamingAssets/lua/logic.bin').read_bytes()
        raw = raw.translate(bytes(i ^ 42 for i in range(256)))
        offsets = [m.start() for m in re.finditer(rb'\x1bLua\x53', raw)] + [len(raw)]
        cls.modules = {}
        for a, b in zip(offsets, offsets[1:]):
            for name in ('Panel_ShopShelf_FirstCharge', 'Panel_ShopShelf_FirstCharge2'):
                if ('/' + name + '.lua').encode() in raw[a+30:a+400]:
                    cls.modules[name] = standard_chunk(raw[a:b])

    def setUp(self):
        self.lua = LuaRuntime(encoding=None, unpack_returned_tuples=True)
        self.lua.execute(b'''
          function noop() end
          function class(name, super)
            local t={super=super}; t.__index=t
            return setmetatable(t,{__index=super})
          end
          function require(n) return package.loaded[n] or {ctor=noop} end
          ResourceType={UI=1}; EventDefine={}; handlerEx=noop
          active=true
          cfg={m_ID=2358,m_mName='hero',m_Profession=1,m_Quality=4,
            m_HeroSkillNotLevelupList={[0]=235801,Length=1},
            m_HeroSkillLevelupList={[0]=235803,[1]=235801,Length=2},
            GetError=function() return false end}
          invalid={GetError=function() return true end}
          CData_Unit={GetValue_ByID=function(_,id) return id==2358 and cfg or invalid end}
          CData_Profession={GetValue_ByProfessionID=function() return {m_ProfessionIcon='icon'} end}
          activity={CheckFirstChargeData=function() return active end,
            GetFirstChargeRewards=function() return 2358,{} end,
            GetFirstChargeShopProductId=function() return 1101002 end}
          mtActivityData=function() return activity end
          shelfService={IsShopShelfShow=function(s) return s.IsShow end}
          package.loaded['UI/Services/Shop/Service_Shop_Shelf']=shelfService
          rendered={}
          CData_Skill={GetValue_ByIDAndSkillLevel=function(_,id)
            rendered[#rendered+1]=id; return {m_SkillIcon=tostring(id)} end}
          CS={TemplateCache={}}; typeof=function(x) return x end
          template={Image=function() return {SetAtlasSprite=noop} end,
            Button=function() return {onClick={AddListener=noop}} end}
          widget={GetComponent=function() return template end,
            transform={SetAsFirstSibling=noop}}
          instantiateToParent=function() return widget end
        ''')
        for name in ('Panel_ShopShelf_FirstCharge', 'Panel_ShopShelf_FirstCharge2'):
            panel = self.lua.eval(b'load')(self.modules[name])()
            self.lua.globals().package.loaded[('UI/Panels/Shop/' + name).encode()] = panel
        self.lua.execute(b'''
          panel=require('UI/Panels/Shop/Panel_ShopShelf_FirstCharge')
          instance=setmetatable({m_HeroBaseId=2358,m_ItemRewards={},m_ProductData={Id=1101002},
            m_HeroName_Text={},m_Profession_Image={SetAtlasSprite=noop},m_Stars_IconGrid={},
            m_Skill=widget,m_SkillContent={transform={}},
            SetActive=function(self,value) self.active=value end,
            _RefreshProductInfo=function(self) self.productRefreshed=true end,
            _RefreshHeroLordCamp=noop,_AddFormActiveEventListener=noop},panel)
        ''')

    def install(self):
        self.lua.execute((ROOT / '_tools/first_charge_panel_patch.lua').read_bytes())

    def run_init(self):
        self.lua.execute(b'instance:_OnAfterInit()')

    def test_native_invalid_hero_reproduces_reported_exception(self):
        self.lua.execute(b'instance.m_HeroBaseId=nil')
        with self.assertRaisesRegex(Exception, 'm_HeroSkillNotLevelupList'):
            self.run_init()

    def test_invalid_hero_cancels_initialization_instead_of_crashing(self):
        self.install()
        self.lua.execute(b'instance.m_HeroBaseId=nil')
        self.run_init()
        self.assertFalse(self.lua.eval(b'instance.active'))
        self.assertIsNone(self.lua.eval(b'instance.productRefreshed'))

    def test_inactive_activity_hides_shelf_and_cancels_pending_load(self):
        self.install()
        self.lua.execute(b'active=false')
        self.assertFalse(self.lua.eval(b'shelfService.IsShopShelfShow({Id=1101,IsShow=true})'))
        self.run_init()
        self.assertFalse(self.lua.eval(b'instance.active'))

    def test_missing_skill_config_does_not_invent_a_replacement_hero(self):
        self.install()
        self.lua.execute(b'cfg.m_HeroSkillNotLevelupList=nil')
        self.assertFalse(self.lua.eval(b'__WOR_FIRST_CHARGE_PANEL.available()'))
        self.run_init()
        self.assertFalse(self.lua.eval(b'instance.active'))
        self.assertEqual(self.lua.eval(b'instance.m_HeroBaseId'), 2358)

    def test_valid_activity_retains_native_skill_rendering_and_product(self):
        self.install()
        self.run_init()
        self.assertEqual(list(self.lua.globals().rendered.values()), [235803, 235801])
        self.assertTrue(self.lua.eval(b'instance.productRefreshed'))
        self.assertTrue(self.lua.eval(b'shelfService.IsShopShelfShow({Id=1101,IsShow=true})'))

    def test_other_shelves_keep_native_visibility(self):
        self.install()
        self.lua.execute(b'active=false')
        self.assertTrue(self.lua.eval(b'shelfService.IsShopShelfShow({Id=501,IsShow=true})'))
        self.assertFalse(self.lua.eval(b'shelfService.IsShopShelfShow({Id=501,IsShow=false})'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
