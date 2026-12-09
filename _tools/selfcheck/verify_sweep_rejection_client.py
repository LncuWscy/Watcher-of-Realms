"""Rejected equipment sweeps quit only the matching native sweep slot."""
import unittest
from lupa.lua53 import LuaRuntime
from verify_equip_dungeon_client import ROOT, native_modules


class SweepRejectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.modules = native_modules()

    def setUp(self):
        self.lua = LuaRuntime(encoding=None, unpack_returned_tuples=True)
        self.lua.execute(b'''
          function noop()end
          UIUtil={Color=noop};form={_SortStageList=noop,RefreshUI=noop,
            OnUpdateBySecond=noop,_CheckStageLock=noop}
          reward={OnUpdateBySecond=function()rewardUpdates=(rewardUpdates or 0)+1 end}
          require=function(name) if name=='UI/Form_SweepReward' then return reward end;return form end
          request={iStageId=5009002,iFightSceneType=2}
          sdp={unpack=function(raw,kind) assert(raw=='request');return request end}
          MTTDProto={Cmd_Stage_ReStartChallenge_CS=1,Cmd_Stage_StartChallenge_CS=2}
          function class()local t={};t.new=function()return t end;return t end;RawInterface=noop
          EventCenter={Broadcast=noop};EventDefine={};CData_CommonConfig={}
          chapter=3011; stages={GetStageCfg=function()return {m_ChapterId=chapter}end}
          mtStageData=function()return stages end
          period={m_ID=1032,m_ChallengeCount=100}
          equipment={m_EquipSecretConfs={period},
            GetCurrentEquipSecretRealmChapterIds=function()return {3011,3012,3013},1 end,
            GetCurrentEquipSecretRealmChallengeTimes=function()return 13 end}
          mtEquipSecretData=function()return equipment end
          started=0;back={StartBackBattle=function(self,sid,times)
            started=started+1;requestedTimes=times;return true end}
          slot={m_Uid=42,IsRuning=function()return true end,
            GetCurFightStageID=function()return 5009002 end}
          back.m_SweepSlot=slot;mtBackBattleData=function()return back end
          native={StageID=5009002,iBattleId=42,m_state=1,m_failCondition=1,m_runingState=1,
            Quit=function(self)self.quit=(self.quit or 0)+1;self.m_state=3 end,
            GetType=function()return {GetField=function(self,name)
              return {GetValue=function(_,v)return v[name]end}end}end}
          manager={GetType=function()return {GetField=function(self,name,flags)
            assert(name=='m_SweepSlot' and flags==36)
            return {GetValue=function()return native end}end}end}
          CS={System={Convert={ToInt32=function(x)return x end},Reflection={BindingFlags={Instance=4,NonPublic=32}}},
            LuaCallCS={ShowCommonTips=function(s)tip=s end},
            MultithreadingBattle={BackBattleManager={Instance=manager}}}
          callbacks=0;network={_NetworkEventCallback=function(self,op,data,code,req)
            callbacks=callbacks+1;return 'original',code end}
          mtNetworkManager=function()return network end
          log={warn=function(s) warning=s end}
        ''')
        native = self.lua.eval(b'load')(self.modules[b'StageData'])()
        for name in (b'HandlerMessage_Push_SetChapterChallengeTimes',
                     b'GetChapterDailyLimitAndChallengedTimes_ByChapterID',
                     b'HandlerMessage_ServerCrossZero'):
            self.lua.globals().stages[name] = native[name]
        self.lua.execute(b'''
          stages.CheckStrategyChange=function()return false end
          stages.GetChapterCfg=function(_,id)return {m_DailyCount=5}end
          CData_Chapter={GetValue_ByChapterId=function()return {m_DailyCount=5,GetError=function()return false end}end}
          mtActivityData=function()return {SubData_Treasures={IsChaptersCanChallenge=function()return false end}}end
          equipment.isEquipSecretRealmChapter=function(_,id)return id>=3011 and id<=3013 end
        ''')
        self.lua.execute((ROOT / '_tools/equip_dungeon_patch.lua').read_bytes())

    def run_lua(self, source):
        self.lua.execute(source.encode())

    def test_1200_sweep_limit_quits_native_without_fabricating_rewards(self):
        self.run_lua("local a,b=network:_NetworkEventCallback(10618,nil,1200,request);assert(a=='original' and b==1200);assert(native.quit==1 and callbacks==1)")

    def test_binary_request_uses_actual_restart_schema(self):
        self.run_lua("network:_NetworkEventCallback(10618,nil,1200,'request');assert(native.quit==1)")

    def test_initial_entry_rejection_also_quits_matching_native_slot(self):
        self.run_lua("network:_NetworkEventCallback(10604,nil,1200,'request');assert(native.quit==1 and callbacks==1)")

    def test_csharp_only_rejection_recovers_without_lua_network_callback(self):
        self.run_lua("reward:OnUpdateBySecond();assert(native.quit==1 and rewardUpdates==1 and callbacks==0)")

    def test_pending_and_successful_settlements_are_never_aborted(self):
        self.run_lua('''
          for _,v in ipairs({{2,0,1},{2,0,2},{1,0,4},{1,1,2},{1,4,3}})do
            native.m_state=v[1];native.m_failCondition=v[2];native.m_runingState=v[3]
            reward:OnUpdateBySecond()
          end
          assert(not native.quit and rewardUpdates==5)
        ''')

    def test_private_native_fields_on_base_class_are_read_with_enum_conversion(self):
        self.run_lua('''
          local base=native:GetType()
          native.GetType=function()return {GetField=function()return nil end,BaseType=base}end
          CS.System.Convert.ToInt32=function(x)enumConverted=true;return x end
          reward:OnUpdateBySecond();assert(native.quit==1 and enumConverted)
        ''')

    def test_native_dialog_counter_is_zero_at_100_even_with_13_keys(self):
        self.run_lua('''
          stages:HandlerMessage_Push_SetChapterChallengeTimes({[3011]=100,[3012]=100,[3013]=100},true)
          local limit,used=stages:GetChapterDailyLimitAndChallengedTimes_ByChapterID(3011)
          assert(limit==0 and used==0)
          assert(back:StartBackBattle(5009002,13,1,2)==false and started==0 and tip)
        ''')

    def test_99_clears_allow_only_one_and_final_count_is_shared(self):
        self.run_lua('''
          stages:HandlerMessage_Push_SetChapterChallengeTimes({[3011]=99,[3012]=99,[3013]=99},true)
          assert(stages:GetChapterDailyLimitAndChallengedTimes_ByChapterID(3012)==1)
          assert(back:StartBackBattle(5009002,13,1,2) and requestedTimes==1)
          stages:HandlerMessage_Push_SetChapterChallengeTimes({[3011]=100,[3012]=100,[3013]=100})
          assert(stages:GetChapterDailyLimitAndChallengedTimes_ByChapterID(3013)==0)
        ''')

    def test_daily_reset_does_not_reset_period_but_new_period_does(self):
        self.run_lua('''
          stages:HandlerMessage_Push_SetChapterChallengeTimes({[3011]=100,[3012]=100,[3013]=100},true)
          stages:HandlerMessage_ServerCrossZero()
          assert(equipment:GetCurrentEquipSecretRealmChallengeTimes(3011)==0)
          period.m_ID=1033
          assert(equipment:GetCurrentEquipSecretRealmChallengeTimes(3011)==13)
        ''')

    def test_relogin_and_ordinary_chapters_keep_native_count_semantics(self):
        self.run_lua('''
          stages:HandlerMessage_Push_SetChapterChallengeTimes({[3011]=100},true)
          stages:HandlerMessage_Push_SetChapterChallengeTimes({[3011]=1,[1001]=3},true)
          assert(equipment:GetCurrentEquipSecretRealmChallengeTimes(3011)==13)
          local limit,used=stages:GetChapterDailyLimitAndChallengedTimes_ByChapterID(1001)
          assert(limit==5 and used==3)
        ''')

    def test_success_and_unrelated_packets_never_stop_a_sweep(self):
        self.run_lua("for _,v in ipairs({{10618,0},{10606,1200},{21332,1200}})do network:_NetworkEventCallback(v[1],'data',v[2],request)end;assert(not native.quit and callbacks==3)")

    def test_normal_battle_and_other_chapter_are_not_affected(self):
        self.run_lua("request.iFightSceneType=0;network:_NetworkEventCallback(10618,nil,1200,request);request.iFightSceneType=2;chapter=3001;network:_NetworkEventCallback(10618,nil,1200,request);assert(not native.quit)")

    def test_uid_and_stage_mismatch_never_quit_other_slot(self):
        self.run_lua("native.iBattleId=43;network:_NetworkEventCallback(10618,nil,1200,request);native.iBattleId=42;native.StageID=5009003;network:_NetworkEventCallback(10618,nil,1200,request);assert(not native.quit)")

    def test_missing_request_or_finished_slot_are_ignored(self):
        self.run_lua("network:_NetworkEventCallback(10618,nil,1200,nil);slot.IsRuning=function()return false end;network:_NetworkEventCallback(10618,nil,1200,request);assert(not native.quit)")

    def test_cleanup_failure_preserves_original_error_dispatch(self):
        self.run_lua("manager.GetType=function()error('test reflection failure')end;network:_NetworkEventCallback(10618,nil,1200,request);assert(callbacks==1 and warning:find('test reflection failure',1,true))")


if __name__ == '__main__':
    unittest.main()
