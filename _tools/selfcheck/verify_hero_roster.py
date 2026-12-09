"""Native recycled hero-card binding and safe four-star dismissal regressions."""
from pathlib import Path
import re
import unittest
from unittest.mock import patch

from lupa.lua53 import LuaRuntime
from verify_equip_dungeon_client import ROOT, standard_chunk
from verify_lottery_hero_bag_client import function_chunk
import verify_quick_star_unlock as gates
import hero_dismiss_patch as repair
import func_unlock as U


def chunks():
    raw = (ROOT/'Watcher of Realms_Data/StreamingAssets/lua/logic.bin').read_bytes()
    raw = raw.translate(bytes(i ^ 42 for i in range(256)))
    offsets = [m.start() for m in re.finditer(rb'\x1bLua\x53',raw)]+[len(raw)]
    wanted = {b'CharactorMainEx_HeroList',b'Panel_CharactorLayOffHero',b'Form_CharactorMain'}
    result = {}
    for a,b in zip(offsets,offsets[1:]):
        m = re.search(rb'/([^/]+)\.lua',raw[a+30:a+500])
        if m and m[1] in wanted:
            result[m[1]] = standard_chunk(raw[a:b])
    assert set(result) == wanted
    return result


class RosterBindingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.native = chunks()

    def setUp(self):
        self.lua = LuaRuntime(encoding=None,unpack_returned_tuples=True)
        self.lua.execute(b'''
          function noop()end
          function class()local c={};c.__index=c;return c end
          function require()return{}end
          heroClass={IsLayOffHeroTurnOn=function()return false end}
          hero=setmetatable({},{__index=heroClass})
          mtHeroData=function()return hero end
        ''')
        self.lua.globals().native = self.lua.eval(b'load')(self.native[b'CharactorMainEx_HeroList'])()
        self.lua.execute(b'''
          function require(path)
            if path=='UI/Widgets/CharactorMain/CharactorMainEx_HeroList'then return native end
            return{}
          end
          form=setmetatable({m_bSingleSelect=true,m_PlayBindCardAnim=false},{__index=native})
          form._UpdateStarUpInfo=noop;form.HasFrameTimer=function()return false end
          form.RefreshRedPoint=noop
          renders=0
          function form:_RefreshCardInfo(cache,go,index,data)
            renders=renders+1
            cache.rendered=data.iHeroId;cache.base=data.iBaseId
            cache.quality=data.config and data.config.m_Quality or data.m_Quality
            cache.star=data.iStarLevel;cache.skin=data.iSkinId;cache.shape=data.uiHeroShapeId
          end
          function cell(id)
            local t={};t.transform={GetInstanceID=function()return id end}
            local node={transform={SetAnchoredPositionY=noop},SetActive=noop}
            t.GetComponent=function()return{alpha=1}end
            t.GameObject=function()return node end
            t.CanvasGroup=function()return{alpha=1}end
            return t
          end
          slot=cell(1);slot2=cell(2)
          A={iHeroId=101,iBaseId=2001,iLevel=1,iStarLevel=3,config={m_Quality=3}}
          B={iHeroId=202,iBaseId=2201,iLevel=1,iStarLevel=5,config={m_Quality=5}}
          function bind(data,widget)
            widget=widget or slot;form:_OnBindCharactorCard(widget,widget,0,data)
          end
        ''')

    def apply(self):
        self.lua.execute(repair.LUA.encode())
        self.assertTrue(self.lua.globals()[b'__WOR_HERO_ROSTER_BIND'])

    def test_original_native_redpoint_only_rebind_reproduces_wrong_hero_and_color(self):
        self.lua.execute(b'bind(A);form.m_InfinityGridDirtyMap={RedPoint=true};bind(B)')
        self.assertEqual(101,self.lua.globals().slot[b'rendered'])
        self.assertEqual(3,self.lua.globals().slot[b'quality'])

    def test_new_hero_in_recycled_cell_updates_portrait_and_quality(self):
        self.apply()
        self.lua.execute(b'bind(A);form.m_InfinityGridDirtyMap={RedPoint=true};bind(B)')
        self.assertEqual(202,self.lua.globals().slot[b'rendered'])
        self.assertEqual(5,self.lua.globals().slot[b'quality'])
        self.assertTrue(self.lua.globals().form[b'm_InfinityGridDirtyMap'][b'RedPoint'])

    def test_unchanged_hero_keeps_native_redpoint_only_fast_path(self):
        self.apply()
        self.lua.execute(b'bind(A);form.m_InfinityGridDirtyMap={RedPoint=true};bind(A)')
        self.assertEqual(1,self.lua.globals().renders)

    def test_same_hero_growth_skin_and_shape_changes_are_fully_rebound(self):
        self.apply()
        self.lua.execute(b'bind(A);form.m_InfinityGridDirtyMap={RedPoint=true}')
        for key,value in ((b'iStarLevel',4),(b'iLevel',2),(b'iSkinId',201501),
                          (b'uiHeroShapeId',12),(b'iAwakeningFlag',31),(b'iSublimLevel',1)):
            before = self.lua.globals().renders
            self.lua.globals().A[key] = value
            self.lua.execute(b'bind(A)')
            self.assertEqual(before+1,self.lua.globals().renders)

    def test_visual_identity_snapshot_does_not_alias_mutated_data_table(self):
        self.apply()
        self.lua.execute(b'bind(A);form.m_InfinityGridDirtyMap={RedPoint=true};A.iBaseId=2300;bind(A)')
        self.assertEqual(2300,self.lua.globals().slot[b'base'])

    def test_two_visible_cells_track_their_own_heroes(self):
        self.apply()
        self.lua.execute(b'bind(A,slot);bind(B,slot2);form.m_InfinityGridDirtyMap={RedPoint=true};bind(B,slot);bind(A,slot2)')
        self.assertEqual(202,self.lua.globals().slot[b'rendered'])
        self.assertEqual(101,self.lua.globals().slot2[b'rendered'])

    def test_many_draw_and_dismiss_reorders_do_not_retain_old_card(self):
        self.apply()
        self.lua.execute(b'''
          bind(A);form.m_InfinityGridDirtyMap={RedPoint=true}
          for i=1,500 do
            local row={iHeroId=10000+i,iBaseId=2000+i,iLevel=1,iStarLevel=3,config={m_Quality=i%3+3}}
            bind(row);assert(slot.rendered==row.iHeroId and slot.quality==row.config.m_Quality)
          end
        ''')
        self.assertEqual(10500,self.lua.globals().slot[b'rendered'])

    def test_native_bind_failure_restores_dirty_map_and_does_not_cache_success(self):
        self.apply()
        self.lua.execute(b'''
          bind(A);form.m_InfinityGridDirtyMap={RedPoint=true}
          savedRefresh=form._RefreshCardInfo
          form._RefreshCardInfo=function()error('render failed')end
          assert(not pcall(bind,B));assert(form.m_InfinityGridDirtyMap.RedPoint)
          form._RefreshCardInfo=savedRefresh;bind(B)
        ''')
        self.assertEqual(202,self.lua.globals().slot[b'rendered'])

    def test_patch_is_idempotent_and_preserves_dismissal_unlock(self):
        self.apply()
        self.lua.execute(b'patched=native._OnBindCharactorCard')
        self.assertEqual(b'state=already',self.lua.execute(repair.LUA.encode()))
        self.assertTrue(self.lua.execute(b'return patched==native._OnBindCharactorCard and hero:IsLayOffHeroTurnOn()'))

    def test_normal_full_rebind_without_dirty_map_keeps_original_behavior(self):
        self.apply()
        self.lua.execute(b'bind(A);bind(B)')
        self.assertEqual(2,self.lua.globals().renders)
        self.assertEqual(202,self.lua.globals().slot[b'rendered'])

    def test_preloaded_form_with_copied_native_mixin_is_also_patched(self):
        self.lua.execute(b"package.loaded['UI/Form_CharactorMain']={_OnBindCharactorCard=native._OnBindCharactorCard}")
        self.apply()
        self.assertTrue(self.lua.execute(b"return package.loaded['UI/Form_CharactorMain']._OnBindCharactorCard==native._OnBindCharactorCard"))

    def test_changed_quality_config_for_same_instance_is_rebound(self):
        self.apply()
        self.lua.execute(b'bind(A);form.m_InfinityGridDirtyMap={RedPoint=true};A.config.m_Quality=5;bind(A)')
        self.assertEqual(5,self.lua.globals().slot[b'quality'])

    def test_missing_mixin_can_retry_after_dismissal_unlock_already_applied(self):
        self.lua.execute(b'savedRequire=require;require=function()return{}end')
        self.lua.execute(repair.LUA.encode())
        self.assertFalse(self.lua.globals()[b'__WOR_HERO_ROSTER_BIND'])
        self.lua.execute(b'require=savedRequire')
        self.apply()
        self.lua.execute(b'bind(A);form.m_InfinityGridDirtyMap={RedPoint=true};bind(B)')
        self.assertEqual(202,self.lua.globals().slot[b'rendered'])


class FourStarDismissTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        gates.QuickStarUnlockTests.setUpClass()
        cls.native = chunks()

    def setUp(self):
        self.fixture = gates.QuickStarUnlockTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.lua = self.fixture.lua

    def unlocked(self):
        return bool(self.lua.execute(b'''
          MTTD.Function_MainScene=138;MTTD.Function_UnlockMax=139
          fn.m_InitForceCloseZone=true
          local unlocked=fn:_GetAllUnlock_Base();local cached={}
          for id,value in pairs(unlocked)do if value then cached[#cached+1]=id end end
          fn.m_UnlockStates={[fn.FunctionType.Base]=cached}
          return fn:IsUnlock(138,fn.FunctionType.Base)
        '''))

    def test_missing_original_four_star_control_row_reproduces_locked_button(self):
        ids = [fid for fid in U.target_ids() if fid != 138]
        self.fixture.apply_activity(U.client_param_lua(ids))
        self.assertFalse(self.unlocked())

    def test_default_open_switch_reaches_actual_native_function_data(self):
        self.fixture.apply_activity()
        self.assertTrue(self.unlocked())
        self.assertIsNotNone(self.lua.globals().fn[b'm_TimelineData'][138])

    def test_all_mode_includes_four_star_but_explicit_modes_keep_scope(self):
        for mode in ('off','0','quest'):
            with patch.dict(U.os.environ,{'WOR_FUNC_UNLOCK':mode}):
                self.assertNotIn(138,U.target_ids())
        with patch.dict(U.os.environ,{'WOR_FUNC_UNLOCK':'all'}):
            self.assertIn(138,U.target_ids())
        with patch.dict(U.os.environ,{'WOR_FUNC_IDS':'8,12'}):
            self.assertEqual([8,12],U.target_ids())

    def test_native_four_star_confirmation_is_not_bypassed(self):
        self.lua.globals().panel = self.lua.eval(b'load')(self.native[b'Panel_CharactorLayOffHero'])()
        self.lua.execute(b'''
          panel.m_LayOffHeroDatas={};panel.m_OneClickSelect4_Image={}
          panel.m_OneClick4Star=false
          hero.GetLayOffHeroNum=function()return 100 end
          events=0;panel._ClickLayOffBroadCast=function()events=events+1 end
          UIDefines.ID_FORM_COMMONPOPUP=99
          DocDefines={STR_SellFourStarChamp_01=1,STR_Cancel=2,STR_Comfirm=3}
          GetCommonText=function()return'confirm'end
          ShowUI=function(id,args)popup=id;popupArgs=args end
          panel:OnOneClickSale4Clicked()
          assert(popup==99 and events==0)
        ''')

    def test_native_eligibility_keeps_lock_team_equipment_and_growth_protections(self):
        leaf = function_chunk(self.native[b'Form_CharactorMain'],2478)
        self.lua.globals().eligible = self.lua.eval(b'load')(leaf)
        self.lua.execute(b'''
          h={iHeroId=101,iBaseId=2001,iLevel=1,iStarLevel=4,iSublimLevel=0,iAwakeningFlag=0}
          cfg={m_Quality=4};form={includedFourStarHeroList={[2001]=true},excludedFourStarHeroList={},lockedFourStarHeroList={}}
          hero.GetCharactorByUid=function()return h end;hero.GetHeroCfg=function()return cfg end
          hero.GetHeroMaxSkillLevel=function()return 1 end;hero.IsHeroHasEquip=function()return false end
          hero.HasHeroInTeam=function()return false end;hero.IsHeroLock=function()return false end
          hero.GetHeroAwakenedNumByFlag=function(_,flag)return flag==31 and 5 or 0 end
          assert(eligible(form,101))
          h.iLevel=2;assert(not eligible(form,101));h.iLevel=1
          hero.HasHeroInTeam=function()return true end;assert(not eligible(form,101))
          hero.HasHeroInTeam=function()return false end
          hero.IsHeroHasEquip=function()return true end;assert(not eligible(form,101))
          hero.IsHeroHasEquip=function()return false end
          h.iSublimLevel=1;assert(not eligible(form,101));h.iSublimLevel=0
          h.iAwakeningFlag=31;assert(not eligible(form,101));h.iAwakeningFlag=0
          form.includedFourStarHeroList[2001]=false;assert(not eligible(form,101))
        ''')


if __name__ == '__main__':
    unittest.main()
