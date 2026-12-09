"""Exercise native card callbacks and squad refreshes, with reordered async loads."""
from pathlib import Path
import re
import unittest

from lupa.lua53 import LuaRuntime
from verify_equip_dungeon_client import standard_chunk

ROOT=Path(__file__).resolve().parents[2]


class SquadsRefreshTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw=(ROOT/'Watcher of Realms_Data/StreamingAssets/lua/logic.bin').read_bytes()
        raw=raw.translate(bytes(i^42 for i in range(256)))
        offsets=[m.start() for m in re.finditer(rb'\x1bLua\x53',raw)]+[len(raw)]
        cls.modules={}
        for a,b in zip(offsets,offsets[1:]):
            name=re.search(rb'/([A-Za-z0-9_]+)\.lua',raw[a+30:a+400])
            if name and name[1] in (b'HeroCardContent',b'Form_Squads',b'PVPData'):
                cls.modules[name[1]]=standard_chunk(raw[a:b])
        assert len(cls.modules)==3

    def setUp(self):
        self.lua=LuaRuntime(encoding=None,unpack_returned_tuples=True)
        self.lua.execute(b'''
          function noop()end
          function autoTable()return setmetatable({},{__index=function(self,k)
            local t=autoTable();rawset(self,k,t);return t end})end
          function class(n,s)local t={super=s};t.__index=t
            t.new=function()return setmetatable({},t)end;return t end
          function require(n)return package.loaded[n] or autoTable()end
          RawInterface=noop;RegisterLuaUI=noop;LoadPartialClass=noop
          CS=autoTable();MTTD=autoTable();MTTDProto=autoTable();EventDefine=autoTable()
          EventCenter={Broadcast=noop};DocDefines=autoTable();UIDefines=autoTable()
          pending={};loads=0;HeroCardSpritePool={}
          function sprite(name)return {name=name,Valid=function(self)return not self.dead end}end
          function image()return {Valid=function(self)return not self.dead end,
            SetAtlasSprite=function(self,atlas,name,done)
              loads=loads+1;pending[#pending+1]={self,atlas,name,done}end}end
          function complete(index,value)
            local row=pending[index];local s=value or sprite(row[2]..':'..row[3])
            row[1].sprite=s;row[4](row[2],s);return s end
          powerCalls=0;powerValue=10
          heroClass={GetHeroBasePowerById=function(_,id)
            powerCalls=powerCalls+1;return powerValue+id end,
            GetHeroPowerByID=function(_,id,levels)
              powerCalls=powerCalls+1;return powerValue+id+(levels[1] or 0),nil,4 end,
            GetLordSkillPowerBySkillId=function(_,id)return id*2 end}
          hero=setmetatable({},{__index=heroClass})
          function mtHeroData()return hero end
        ''')
        for name,raw in self.modules.items():
            obj=self.lua.eval(b'load')(raw)()
            obj=obj or self.lua.globals()[name]
            cls=self.lua.eval(b'getmetatable')(obj) or obj
            self.lua.globals()[name+b'Class']=cls
        self.lua.execute(b'''
          package.loaded['UI/Widgets/HeroCardContent']=HeroCardContentClass
          package.loaded['UI/Form_Squads']=Form_SquadsClass
          pvp=setmetatable({},{__index=PVPDataClass})
          function mtPVPData()return pvp end
          card=setmetatable({},{__index=HeroCardContentClass})
          form=setmetatable({MappingTeamDataToCandiate=noop,ShowAssistanceHero=noop,
            RefreshTeamTips=noop,ShowCandidateHeroList=noop,RefreshCandidateHeroCampEffect=noop,
            _CheckTeamHaveVacancy=noop,RefreshPvpAuto=noop,_RefreshFightButtons=noop,
            _RefreshSpecialHelpHeroInValid=noop},{__index=Form_SquadsClass})
          Form_SquadsClass.RefreshTeamPower=function(self)
            for i=1,20 do hero:GetHeroBasePowerById(2001)end
            self.power=hero:GetHeroBasePowerById(2001)
          end
        ''')

    def apply(self):self.lua.execute((ROOT/'_tools/squads_refresh_patch.lua').read_bytes())

    def test_native_reproduces_stale_async_profession_then_patch_keeps_latest(self):
        self.lua.execute(b'''
          icon=image();card:SetSprite(icon,'Atlas_HeroCard','fighter')
          card:SetSprite(icon,'Atlas_HeroCard','healer')
          complete(1);assert(icon.enabled==true and icon.sprite.name:match('fighter'))
        ''')
        self.apply()
        self.lua.execute(b'''
          icon=image();pending={};card:SetSprite(icon,'Atlas_HeroCard','fighter')
          card:SetSprite(icon,'Atlas_HeroCard','healer')
          complete(2);complete(1)
          assert(icon.enabled and icon.sprite.name=='Atlas_HeroCard:healer')
        ''')

    def test_same_pending_sprite_requested_once_and_destroyed_cells_ignored(self):
        self.apply()
        self.lua.execute(b'''
          icon=image();for i=1,100 do card:SetSprite(icon,'a','fighter')end
          assert(loads==1);icon.dead=true;complete(1)
        ''')

    def test_recycled_card_instances_and_old_completion_before_new(self):
        self.apply()
        self.lua.execute(b'''
          icon=image();card:SetSprite(icon,'a','old')
          other=setmetatable({},{__index=HeroCardContentClass})
          other:SetSprite(icon,'a','new');complete(1);assert(not icon.enabled)
          complete(2);assert(icon.enabled and icon.sprite.name=='a:new')
        ''')

    def test_atlas_is_part_of_cache_key_and_invalid_sprites_reload(self):
        self.apply()
        self.lua.execute(b'''
          a=image();card:SetSprite(a,'one','same');s=complete(1)
          b=image();card:SetSprite(b,'two','same');assert(loads==2);complete(2)
          c=image();card:SetSprite(c,'one','same');assert(loads==2 and c.sprite==s)
          s.dead=true;card:SetSprite(c,'one','same');assert(loads==3)
        ''')

    def test_native_team_refresh_reuses_calculations_only_within_one_edit(self):
        self.lua.execute(b'form:Squads_SynTeamHero({},{},{});assert(powerCalls==21)')
        self.apply()
        self.apply()
        self.lua.execute(b'''
          powerCalls=0;form:Squads_SynTeamHero({},{},{})
          assert(powerCalls==1 and form.power==2011)
          powerValue=100;form:Squads_SynTeamHero({},{},{})
          assert(powerCalls==2 and form.power==2101)
          hero:GetHeroBasePowerById(2001);hero:GetHeroBasePowerById(2001)
          assert(powerCalls==4)
        ''')

    def test_power_memo_keys_include_table_values_and_restore_after_error(self):
        self.lua.execute(b'''
          Form_SquadsClass.RefreshTeamPower=function(self)
            local a,b,c=hero:GetHeroPowerByID(1,{2})
            assert(a==13 and b==nil and c==4)
            hero:GetHeroPowerByID(1,{2});hero:GetHeroPowerByID(1,{3})
            assert(powerCalls==2)
            error('injected')
          end
        ''')
        self.apply()
        self.lua.execute(b'''
          assert(not pcall(form.RefreshTeamPower,form))
          hero:GetHeroPowerByID(1,{2});assert(powerCalls==3)
        ''')

    def test_real_native_start_path_transmits_current_manual_team_and_keeps_auto(self):
        self.lua.execute(b'''
          CHAPTERTYPE={Pvp=600,Other=1}
          BATTLE_PVP_TYPE={Normal=0,Defence=1}
          MTTDProto.Cmd_Stage_StartChallenge_CS=function()return {vChooseOpponent={}}end
          MTTDProto.PlayerIDType=function()return {}end
          MTTDProto.StartChallengeFightSceneType_Normal=0
          network={SendMessage=function(self,request)sent=request end}
          function mtNetworkManager()return network end
          function mtStageData()return {GetCurrentStageId=function()return 6001131 end}end
          pvp.GetFightMode=function()return 0 end;pvp.IsPractice=function()return false end
          pvp.GetFightOpponent=function()return {stRole={iUid=123,iZoneId=1}}end
          pvp.SetPVPFightNextWeek0ClcTime=noop;pvp.GetUseBasicPvpDoubleFight=function()return false end
          pvp.IsAutoBattle=function()return auto end;pvp.GetStageIdCanAutoFight=function()return 6001131 end
          CS.DataExchanger={Instance={SetAutoBattleTime=noop,SetStageId=noop}}
          function mtPvpCampMgr()return {StartCampArrange=noop}end
          function mtHeroData()return hero end;heroClass.ClearTeamNewHero=noop
          form.GetTeamHeroNums=function()return 2 end
          form.m_StageType=CHAPTERTYPE.Pvp;form.m_BattleStageId=6001131
          form.m_RemoveNewHero={};form.m_RestrictHeros=false
          form.m_TeamDataList={{{m_iHeroID=100002,m_IsLord=true}},{{m_iHeroID=100003}}}
          auto=false;form:OnStartGameButtonClicked()
          assert(sent.vFightHeros==nil)
        ''')
        self.apply()
        self.lua.execute(b'''
          form:OnStartGameButtonClicked()
          assert(sent.vFightHeros[1].iHeroId==100002 and sent.vFightHeros[1].iLordPosition==1)
          assert(sent.vFightHeros[2].iHeroId==100003 and sent.vFightHeros[2].iSquadId==2)
          auto=true;form.m_FormAutoStartButton=true
          form:OnStartGameButtonClicked();assert(sent.vFightHeros==nil and sent.iAutoFightSetNum==1)
          auto=false;pvp:SendStartChallenge(0);assert(sent.vFightHeros==nil)
          assert(rawget(network,'SendMessage')~=nil)
        ''')


if __name__=='__main__':unittest.main(verbosity=2)
