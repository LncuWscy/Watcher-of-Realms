"""Exercise real StageData cache lookup across server stage refreshes."""
import copy
from pathlib import Path
import unittest
from unittest.mock import patch

from lupa.lua53 import LuaRuntime
import gamedata
import handlers
import proto2
from sdp import parse_struct
from verify_equip_dungeon_client import native_modules


class MultiStageReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.native = native_modules()[b'StageData']

    def setUp(self):
        self.player={'auto_challenge':{},'stages':{},'tutorial_mode':False}
        p=patch.object(gamedata,'doc',return_value=self.player)
        p.start();self.addCleanup(p.stop)
        self.lua=LuaRuntime(encoding=None,unpack_returned_tuples=True)
        self.lua.execute(b'''
          function noop()end
          function class(n,s)local t={super=s};t.__index=t;
            t.new=function()return setmetatable({},t)end;return t end
          function require()return {}end
          RawInterface=noop;RegisterLuaUI=noop
        ''')
        self.lua.globals().nativeStage=self.lua.eval(b'load')(self.native)()
        self.lua.execute(b'''
          rows={}; cache={}; requests={};existingHeroes={};
          nativeStage.GetChapterIdByStageId=function(_,sid)return math.floor(sid/1000)end
          nativeStage._GetAndCreateStageData=function(_,cid,sid)
            rows[sid]=rows[sid]or {};return rows[sid]end
          nativeStage.GetStageData=function(_,sid)return rows[sid]end
          nativeStage.GetStageDungeonType=function()return 0 end
          nativeStage.GetScoreByStageId=function(_,sid)return (rows[sid]or {}).m_Score or 0 end
          nativeStage.SendMessage_Stage_GetAutoChallenge=function(_,sid)requests[#requests+1]=sid end
          CHAPTERTYPE={Pvp=100,CrossPvp=101,BossRush=102}
          CS={DataExchanger={Instance={GetAutoChallengeBytes=function(_,sid,uid)
            return cache[tostring(sid)..':'..tostring(uid)]end}}}
          sdp={unpack=function(v)return v end}
          MTTDProto={Cmd_Stage_GetAutoChallenge_SC={}}
          mtHeroData=function()return {GetCharactorByUid=function(_,uid)return existingHeroes[uid]end}end
          function remember(sid,uid,hero)
            existingHeroes[hero]={};cache[tostring(sid)..':'..tostring(uid)]={
              iStageId=sid,iFightUid=uid,vFightHeros={{iHeroId=hero}},
              vHeroFight={{iHeroId=hero}},iDeployNum=1,uiTeamPower=1000}
          end
        ''')

    def record(self,sid,uid,hero=100109):
        record=dict(fight_uid=uid,hero_ids=[hero],fight_heroes=[[hero,1,0]],
                    frame_infos=[dict(iIdx=5,iCmd=1000,vParams=[2034,1,2,270],iUid=1)],
                    frame_state_infos=[],team_id=60,team_power=1000)
        self.assertTrue(gamedata.set_auto_challenge_record(sid,record))
        return record

    def push(self,sid):
        with patch.object(gamedata,'stage_score',return_value=3), \
                patch('basic_pvp.is_replay_stage',return_value=False):
            row=handlers._stage_row(sid)
        self.lua.globals().nativeStage.HandlerMessage_Push_StageData(
            self.lua.globals().nativeStage,self.lua.table_from({k.encode():v for k,v in row.items()
                if isinstance(v,(str,int,float,bool))}))
        return row

    def valid(self,sid):
        return self.lua.globals().nativeStage.CheckAutoBattleHeroData(self.lua.globals().nativeStage,sid)

    def test_finishing_second_equipment_stage_preserves_first_native_replay(self):
        a,b=4006001,4006013
        self.record(a,693046346);self.record(b,814139707)
        self.lua.globals().remember(a,693046346,100109)
        self.lua.globals().remember(b,814139707,100109)
        self.push(a);self.push(b)
        self.assertTrue(self.valid(a),'Stage refresh replaced first replay UID; native cache can no longer find it')
        self.assertTrue(self.valid(b))
        self.assertEqual(len(self.lua.globals().requests),0)

    def test_server_row_and_replay_download_advertise_same_uid(self):
        sid=4006013;record=self.record(sid,814139707)
        with patch.object(gamedata,'team',return_value=(60,[[100109,1,0]])), \
                patch.object(gamedata,'hero_fights',return_value=[dict(iHeroId=100109,iPower=1000)]), \
                patch.object(handlers,'_apply_team_battle_context'), \
                patch('basic_pvp.is_replay_stage',return_value=False):
            raw,_=handlers.h_stage_get_auto_challenge({'cs':proto2.enc_wrap(10611,{'iStageId':sid})})
        fields=parse_struct(raw)[0][0].value
        uid=next(f.value for f in fields if f.tag==3)
        self.assertEqual(uid,record['fight_uid'])
        self.assertEqual(self.push(sid)['iAutoChallengeFightUid'],uid)

    def test_record_uid_is_distinct_for_each_stage_across_chapters(self):
        for sid in (1002001,4006001,4006013,4007001,4008006,4009019,5009001):
            with self.subTest(stage=sid):
                uid=sid+800000000;self.record(sid,uid)
                self.assertEqual(self.push(sid)['iAutoChallengeFightUid'],uid)

    def test_resaving_one_stage_keeps_other_record_exact(self):
        a,b=4006001,4006013
        original=copy.deepcopy(self.record(a,693046346))
        self.record(b,814139707);self.record(b,814307724)
        self.assertEqual(gamedata.auto_challenge_record(a),original)
        self.assertEqual(gamedata.auto_challenge_record(b)['fight_uid'],814307724)
        self.assertEqual(self.push(a)['iAutoChallengeFightUid'],original['fight_uid'])

    def test_refresh_does_not_fabricate_frames_or_change_player_data(self):
        sid=4006001;self.record(sid,693046346)
        before=copy.deepcopy(self.player);self.push(sid)
        self.assertEqual(self.player,before)

    def test_unknown_stage_retains_existing_sweep_sentinel_policy(self):
        row=self.push(4006002)
        self.assertEqual(row['iAutoChallengeFightUid'],handlers.SWEEP_AUTOFIGHT_UID)
        self.assertEqual(row['bSweepValid'],1)
        self.assertEqual(gamedata.auto_challenge_record(4006002),{})

    def test_no_score_refresh_also_preserves_record_uid(self):
        sid=4006013;self.record(sid,814139707)
        with patch('basic_pvp.is_replay_stage',return_value=False):
            self.assertEqual(handlers._stage_row(sid,False)['iAutoChallengeFightUid'],814139707)

    def test_native_cache_still_rejects_missing_hero(self):
        sid=4006013;self.record(sid,814139707)
        self.lua.globals().remember(sid,814139707,100109);self.push(sid)
        self.lua.execute(b'existingHeroes[100109]=nil')
        self.assertFalse(self.valid(sid))

    def test_native_cache_still_rejects_different_uid(self):
        sid=4006013;self.record(sid,814139707)
        self.lua.globals().remember(sid,123,100109);self.push(sid)
        self.assertFalse(self.valid(sid))

    def test_native_sweep_hero_lookup_survives_other_stage_refresh(self):
        for sid,uid,hero in ((4006001,693046346,100109),(4006013,814139707,100121)):
            self.record(sid,uid,hero);self.lua.globals().remember(sid,uid,hero)
        self.push(4006001);self.push(4006013)
        heroes,count,fights,power=self.lua.globals().nativeStage.GetAutoBattleHeroData(
            self.lua.globals().nativeStage,4006001)
        self.assertEqual(count,1);self.assertEqual(heroes[1][b'iHeroId'],100109)
        self.assertEqual(fights[1][b'iHeroId'],100109);self.assertEqual(power,1000)
