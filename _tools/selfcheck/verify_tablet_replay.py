"""Native shared tablet replay IDs, actual wire data and safe empty re-entry."""
import copy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from _portroot import ROOT as _ROOT
from lupa.lua53 import LuaRuntime
import expedition_replay as R
import expedition_battle as B
import gamedata as G
import handlers as H
import proto2
import test_expedition_battle as fixture
from verify_equip_dungeon_client import standard_chunk
import re

ROOT = Path(_ROOT)


def recording(uid, hero=100001, stamp=1):
    return dict(fight_uid=uid, frame_infos=[{'iIdx':12,'iCmd':1000,'vParams':[2001,1,2,180],'iUid':1}],
        frame_state_infos=[], hero_ids=[hero], fight_heroes=[[hero,1,0]], team_id=8301,
        team_power=1000, updated_at=stamp)


class TabletReplayTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixture.TabletBattleTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.player, self.ctx, self.key = self.fixture.player, self.fixture.ctx, self.fixture.key

    def test_native_config_uses_shared_chapter_and_separate_hunt_slot(self):
        self.assertEqual(R.chapter_slots(), {8301:4809005, 8302:4909025})
        self.assertEqual(R.slot(4809002), 4809005)
        self.assertEqual(R.slot(4809009), 4809005)
        self.assertEqual(R.slot(4909021), 4909025)
        self.assertEqual(R.slot(4008001), 4008001)

    def test_old_per_stage_record_read_without_mutation_for_native_slot(self):
        rows = self.player.setdefault('auto_challenge', {})
        rows['4809002'] = recording(111)
        before = copy.deepcopy(rows)
        self.assertEqual(G.auto_challenge_record(4809005)['fight_uid'], 111)
        self.assertEqual(G.auto_challenge_record(4809009)['fight_uid'], 111)
        self.assertEqual(rows, before)

    def test_new_manual_record_updates_actual_and_native_shared_slot(self):
        self.assertTrue(G.set_auto_challenge_record(4809009, recording(222)))
        self.assertEqual(self.player['auto_challenge']['4809005']['fight_uid'], 222)
        self.assertEqual(self.player['auto_challenge']['4809009']['fight_uid'], 222)
        self.assertFalse(G.set_auto_challenge_record(4809005, {'frame_infos':[]}))
        self.assertEqual(G.auto_challenge_record(4809005)['fight_uid'], 222)

    def test_newest_real_record_selected_without_crossing_mode_or_ordinary_stage(self):
        rows = self.player.setdefault('auto_challenge', {})
        rows.update({'4809002':recording(111,stamp=1), '4809009':recording(222,stamp=2),
                     '4909025':recording(333,stamp=8), '4008001':recording(444,stamp=9),
                     '4809005':{'frame_infos':[],'updated_at':100}})
        self.assertEqual(G.auto_challenge_record(4809005)['fight_uid'], 222)
        self.assertEqual(G.auto_challenge_record(4909025)['fight_uid'], 333)
        self.assertEqual(G.auto_challenge_record(4008001)['fight_uid'], 444)

    def test_stage_list_and_10612_expose_same_real_record(self):
        G.set_auto_challenge_record(4809009, recording(222))
        row = H._stage_row(4809005)
        uid = row['iAutoChallengeFightUid']
        self.assertEqual(uid.get('value') if isinstance(uid,dict) else uid, 222)
        ctx = {'cs':proto2.enc_wrap(10611, {'iStageId':4809005})}
        body, _ = H.h_stage_get_auto_challenge(ctx)
        self.assertEqual(fixture.value(body,3), 222)
        self.assertTrue(fixture.value(body,2))
        frame=fixture.value(body,2)[1][0].value
        self.assertEqual({f.tag:f.value for f in frame}[1],1000)
        self.assertEqual(H._auto_replay_team(4809006), (8301, [[100001,1,0]]))
        self.assertFalse(H._auto_replay_missing(4809006))

    def test_missing_auto_record_rejected_without_spending_key_energy(self):
        self.ctx['cs'] = proto2.enc_wrap(10603, {'iStageId':4809009,'uiExpeditionKeyId':41,
                                              'iAutoFightSetNum':1,'iFightSceneType':1})
        _, label = H.h_stage_start(self.ctx)
        self.assertIn('replay missing', label)
        self.assertEqual(self.ctx['response_code'],1200)
        self.assertEqual(self.key['used'],0)
        self.assertEqual(B.state()['fights'],{})

    def test_auto_start_uses_same_recorded_team_in_both_modes_and_key_context(self):
        for scene in (0,1):
            with self.subTest(scene=scene):
                self.key.update(used=0)
                self.key.pop('activeFight',None)
                G.set_auto_challenge_record(4809002,recording(222))
                self.ctx['seq']+=1
                self.ctx['cs']=proto2.enc_wrap(10603,{'iStageId':4809009,'uiExpeditionKeyId':41,
                    'iAutoFightSetNum':1,'iFightSceneType':scene})
                body,_=H.h_stage_start(self.ctx)
                self.assertIsNone(self.ctx.get('response_code'))
                self.assertTrue(self.ctx['fight']['auto'])
                self.assertFalse(self.ctx['fight']['auto_replay_missing'])
                self.assertEqual(self.ctx['fight']['team_id'],8301)
                self.assertEqual(self.ctx['fight']['team_members'],[[100001,1,0]])
                self.assertEqual(fixture.value(body,1,32),41)
                self.assertEqual(self.key['used'],1)

    def test_explicit_native_canonical_save_keeps_finished_formation(self):
        self.ctx['fight']=dict(stage=4809002,expedition_key=41,team_id=8301,
                               team_members=[[100001,2,1]])
        self.ctx['cs']=proto2.enc_wrap(10613,{'iStageId':4809005,'iFightUid':222,
            'vFrameInfos':recording(222)['frame_infos'],'iTeamPower':1000})
        _,label=H.h_stage_save_auto_challenge(self.ctx)
        self.assertIn('ok=1',label)
        record=G.auto_challenge_record(4809009)
        self.assertEqual(record['fight_heroes'],[[100001,2,1]])
        self.assertEqual(record['frame_infos'],recording(222)['frame_infos'])

    def test_manual_finish_frames_are_saved_in_native_shared_slot(self):
        self.fixture.start()
        self.ctx['cs']=proto2.enc_wrap(10605,{'stCS':{'iStageId':4809009,
            'iFightUid':self.ctx['fight']['uid'],'iScore':3,'uiExpeditionPassWave':4,
            'uiExpeditionFinishPercentage':100,'bSaveAutoChallenge':True,
            'vFrameInfos':recording(222)['frame_infos']}})
        H.h_stage_finish(self.ctx)
        record=G.auto_challenge_record(4809005)
        self.assertEqual(record['frame_infos'],recording(222)['frame_infos'])
        self.assertEqual(record['fight_uid'],self.ctx['fight']['uid'])

    def test_empty_finished_attempt_can_reenter_without_claiming_or_refunding(self):
        self.fixture.start()
        self.fixture.finish(wave=0,percent=1)
        self.assertEqual(self.key['pending']['waves'],[])
        first = self.ctx['fight']['uid']
        self.fixture.start()
        self.assertIsNone(self.ctx.get('response_code'))
        self.assertNotEqual(self.ctx['fight']['uid'],first)
        self.assertEqual(self.key['used'],2)
        self.assertNotIn('pending',self.key)
        self.assertEqual(B.state()['challengeTimes'],0)

    def test_nonempty_pending_reward_still_requires_settlement(self):
        self.fixture.start()
        self.fixture.finish(wave=4)
        pending=copy.deepcopy(self.key['pending'])
        self.fixture.start()
        self.assertEqual(self.ctx['response_code'],1200)
        self.assertEqual(self.key['pending'],pending)
        self.assertEqual(self.key['used'],1)

    def test_empty_pending_does_not_bypass_monthly_limit_or_exhaustion(self):
        self.key.update(used=20,pending={'fight':1,'waves':[]})
        self.fixture.start()
        self.assertEqual(self.ctx['response_code'],1200)
        self.assertIn('pending',self.key)
        self.key['used']=1
        B.reset_month()['challengeTimes']=200
        self.fixture.start()
        self.assertEqual(self.ctx['response_code'],1200)
        self.assertEqual(self.key['used'],1)

    def test_reload_keeps_existing_real_replay_available(self):
        G.set_auto_challenge_record(4809002,recording(333))
        reloaded=json.loads(json.dumps(self.player))
        with patch.object(G,'_D',reloaded):
            self.assertEqual(G.auto_challenge_record(4809005)['fight_uid'],333)
            self.assertEqual(G.auto_challenge_record(4809006)['frame_infos'],recording(333)['frame_infos'])

    def test_native_expedition_requests_same_canonical_id_for_different_key_stages(self):
        raw=(ROOT/'Watcher of Realms_Data/StreamingAssets/lua/logic.bin').read_bytes()
        raw=raw.translate(bytes(i^42 for i in range(256)))
        offsets=[m.start() for m in re.finditer(rb'\x1bLua\x53',raw)]+[len(raw)]
        native=None
        for start,end in zip(offsets,offsets[1:]):
            if re.search(rb'/ExpeditionData\.lua',raw[start+30:start+400]):
                native=standard_chunk(raw[start:end]);break
        self.assertIsNotNone(native)
        lua=LuaRuntime(encoding=None,unpack_returned_tuples=True)
        lua.execute(b'''
          function class(n,s)local c={};c.__index=c;c.new=function()return setmetatable({},c)end;return c end
          function require(n)return{}end
          CHAPTERTYPE={YiJieShouLie=777}
          mtStageData=function()return{GetStageDungeonType=function()return 777 end,
            GetChapterIdByStageId=function(_,id)return id<4900000 and 8301 or 8302 end}end
          function string.split(s,sep)local out={};for x in s:gmatch('[^'..sep..']+')do out[#out+1]=x end;return out end
          CData_CommonConfig={GetValue_ByConfig=function()return{GetError=function()return false end,
            m_Paramter='8301,4809005;8302,4909025'}end}
        ''')
        data=lua.eval(b'load')(native)()
        for stage in (4809002,4809006,4809009,4909021):
            self.assertEqual(data[b'GetAutoFightStageID'](data,stage), R.slot(stage))


if __name__=='__main__':
    unittest.main()
