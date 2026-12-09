"""Issued replay combat snapshots survive equipment changes and save reloads."""
import copy
import json
import os
import unittest
from unittest.mock import patch

import gamedata as G
import handlers as H
import proto2
from sdp import parse_struct
import test_auto_replay_team as fixture


class ReplayLoadoutTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixture.ReplayTeamTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.records = {}
        self.saved = self.fixture.record
        self.frames = copy.deepcopy(self.saved['frame_infos'])
        self.ctx = {}
        self.power, self.attack, self.artifact = 50000, 8000, 200101
        self.lord = 234001
        self.owned = {hid: {'iHeroId':hid,'iBaseId':base} for hid,base in
                      ((119453,2253),(100121,2364),(119171,2238),(100109,2034))}
        G.auto_challenge_record.side_effect = lambda stage: self.records.get(int(stage), {})
        G.hero_fights.side_effect = self.hero_fights
        H._apply_team_battle_context.side_effect = self.formation
        for item in (patch.object(G,'hero',side_effect=lambda uid:self.owned.get(int(uid))),
                     patch.object(G,'set_auto_challenge_record',side_effect=self.save_record),
                     patch.object(G,'flush')):
            item.start()
            self.addCleanup(item.stop)

    def hero_fights(self, ids):
        return [dict(iHeroId=hid,iBaseId=self.owned[hid]['iBaseId'],iPower=self.power,
            iLevel=60,iStarLevel=6,iSublimLevel=6,iAwakeningFlag=31,iSkinId=0,uiHeroShapeId=0,
            mAttr={1:90000,2:self.attack,3:6000},mSkillLevel={0:5,1:4},
            vSkills=[{'iID':self.artifact,'iNum':5}],iSquadId=1,iLordPosition=0)
            for hid in ids if hid in self.owned]

    def formation(self, fights, team, role):
        for fight in fights:
            member = next((row for row in team if row[0] == fight['iHeroId']),[fight['iHeroId'],1,0])
            fight['iSquadId'],fight['iLordPosition'] = member[1:3]
        return {role:{1:self.lord}}, {role:{1:5}}

    def save_record(self, stage, row):
        self.records[int(stage)] = copy.deepcopy(row)
        return True

    def start(self, stage=4008019, auto=0, scene=0, ctx=None):
        ctx = self.ctx if ctx is None else ctx
        ctx['seq'] = ctx.get('seq',0)+1
        ctx['cs'] = proto2.enc_wrap(10603,{'iStageId':stage,'iAutoFightSetNum':auto,'iFightSceneType':scene})
        body,label = H.h_stage_start(ctx)
        self.assertNotIn('failed',label.lower())
        return body,copy.deepcopy(ctx.get('fight') or {})

    def save(self, fight=None):
        fight = fight or self.ctx['fight']
        return H._save_finish_auto_challenge(self.ctx,fight['stage'],0,
            {'fight_uid':fight['uid'],'frame_infos':self.frames})

    def record_manual(self, stage=4008019):
        _,fight = self.start(stage)
        self.assertTrue(self.save(fight))
        return fight

    def strip_gear(self):
        self.attack,self.artifact,self.power,self.lord = 100,0,1000,999999

    @staticmethod
    def fields(body):
        return {f.tag:f for f in parse_struct(body)[0][0].value}

    def test_entry_captures_combat_attributes_and_artifact_skills(self):
        _,fight = self.start()
        saved = fight['battle_snapshot']
        self.assertEqual(saved['heroes'][0]['mAttr'][2],8000)
        self.assertEqual(saved['heroes'][0]['vSkills'],[{'iID':200101,'iNum':5}])
        self.assertEqual(saved['lord_skills'],{1:234001})

    def test_settlement_uses_entry_snapshot_not_equipment_at_finish(self):
        _,fight = self.start()
        self.strip_gear()
        self.assertTrue(self.save(fight))
        self.assertEqual(self.records[4008019]['battle_snapshot'],fight['battle_snapshot'])
        self.assertEqual(self.records[4008019]['team_power'],50000)

    def test_foreground_auto_uses_recorded_loadout_after_gear_removed(self):
        original = self.record_manual()
        self.strip_gear()
        _,automatic = self.start(auto=1,ctx={})
        self.assertEqual(automatic['battle_snapshot'],original['battle_snapshot'])

    def test_background_auto_uses_recorded_loadout(self):
        original = self.record_manual()
        self.strip_gear()
        _,automatic = self.start(auto=500,scene=1,ctx={})
        self.assertEqual(automatic['battle_snapshot'],original['battle_snapshot'])

    def test_sweep_entry_uses_the_same_recorded_loadout(self):
        original = self.record_manual()
        self.strip_gear()
        _,automatic = self.start(auto=10,scene=2,ctx={})
        self.assertEqual(automatic['battle_snapshot'],original['battle_snapshot'])

    def test_downloaded_wire_contains_saved_attributes_skills_and_power(self):
        self.record_manual()
        self.strip_gear()
        body,_ = H.h_stage_get_auto_challenge({'cs':proto2.enc_wrap(10611,{'iStageId':4008019})})
        fields = self.fields(body)
        rows = fields[8].value[1]
        hero = {f.tag:f for f in rows[0].value}
        self.assertEqual(fields[10].value,50000)
        attr_fields = hero[11].value[1]
        attrs = {int(k.value):int(v.value) for k,v in zip(attr_fields[::2],attr_fields[1::2])}
        self.assertEqual(attrs[2],8000)
        skills = [{f.tag:f.value for f in row.value} for row in hero[10].value[1]]
        self.assertEqual(skills,[{0:200101,1:5}])

    def test_auto_start_does_not_recalculate_current_gear_or_lord_skills(self):
        self.record_manual()
        self.strip_gear()
        with patch.object(G,'hero_fights',side_effect=AssertionError('live gear read')), \
             patch.object(H,'_apply_team_battle_context',side_effect=AssertionError('live lord read')):
            body,_ = self.start(auto=1,ctx={})
        info = {f.tag:f for f in self.fields(body)[1].value}
        self.assertTrue(info)

    def test_json_reload_restores_numeric_map_keys(self):
        original = self.record_manual()
        self.records = {int(k):v for k,v in json.loads(json.dumps(self.records)).items()}
        snapshot = H._replay_battle_snapshot(4008019,original['heroes'])
        self.assertEqual(snapshot['heroes'][0]['mAttr'][2],8000)
        self.assertEqual(snapshot['heroes'][0]['mSkillLevel'][0],5)
        self.assertEqual(snapshot['lord_skills'][1],234001)
        self.start(auto=1,ctx={})

    def test_legacy_record_uses_live_gear_without_inventing_historical_snapshot(self):
        self.records[4008019] = copy.deepcopy(self.saved)
        before = copy.deepcopy(self.records)
        self.strip_gear()
        _,fight = self.start(auto=1,ctx={})
        self.assertEqual(fight['battle_snapshot']['heroes'][0]['mAttr'][2],100)
        self.assertEqual(before,self.records)

    def test_new_manual_clear_replaces_legacy_record_with_real_snapshot(self):
        self.records[4008019] = copy.deepcopy(self.saved)
        self.record_manual()
        self.assertEqual(self.records[4008019]['battle_snapshot']['version'],1)

    def test_each_stage_retains_its_own_equipment_snapshot(self):
        first = self.record_manual()
        self.strip_gear()
        second = self.record_manual(4006019)
        self.assertEqual(self.records[4008019]['battle_snapshot'],first['battle_snapshot'])
        self.assertNotEqual(first['battle_snapshot'],second['battle_snapshot'])

    def test_background_restarts_do_not_overwrite_pending_foreground_snapshot(self):
        self.record_manual(4006019)
        self.start(4006019,auto=500,scene=1)
        self.attack = 23456
        _,front = self.start()
        self.ctx['cs'] = proto2.enc_wrap(10617,{'iStageId':4006019,'iAutoFightSetNum':500,'iFightSceneType':1})
        H.h_stage_restart(self.ctx)
        self.strip_gear()
        self.assertTrue(self.save(front))
        self.assertEqual(self.records[4008019]['battle_snapshot']['heroes'][0]['mAttr'][2],23456)

    def test_manual_retry_preserves_issued_snapshot(self):
        _,first = self.start()
        self.strip_gear()
        self.ctx['cs'] = proto2.enc_wrap(10617,{'iStageId':4008019})
        H.h_stage_restart(self.ctx)
        self.assertTrue(self.save())
        self.assertEqual(self.records[4008019]['battle_snapshot'],first['battle_snapshot'])

    def test_automatic_retry_does_not_overwrite_saved_manual_record(self):
        self.record_manual()
        before = copy.deepcopy(self.records)
        self.start(auto=500,scene=1)
        self.strip_gear()
        self.ctx['cs'] = proto2.enc_wrap(10617,{'iStageId':4008019,'iAutoFightSetNum':500,'iFightSceneType':1})
        H.h_stage_restart(self.ctx)
        self.assertFalse(self.save())
        self.assertEqual(before,self.records)

    def test_explicit_upload_persists_the_original_entry_snapshot(self):
        _,fight = self.start()
        self.strip_gear()
        self.ctx['cs'] = proto2.enc_wrap(10613,{'iStageId':4008019,'iFightUid':fight['uid'],'vFrameInfos':self.frames})
        H.h_stage_save_auto_challenge(self.ctx)
        self.assertEqual(self.records[4008019]['battle_snapshot'],fight['battle_snapshot'])

    def test_delayed_upload_selects_the_original_fight(self):
        _,fight = self.start()
        self.strip_gear()
        self.start(4006019)
        self.ctx['cs'] = proto2.enc_wrap(10613,{'iStageId':4008019,'iFightUid':fight['uid'],'vFrameInfos':self.frames})
        H.h_stage_save_auto_challenge(self.ctx)
        self.assertEqual(self.records[4008019]['battle_snapshot'],fight['battle_snapshot'])

    def test_upload_after_context_expiry_preserves_same_uid_snapshot_and_formation(self):
        fight = self.record_manual()
        ctx = {'cs':proto2.enc_wrap(10613,{'iStageId':4008019,'iFightUid':fight['uid'],'vFrameInfos':self.frames})}
        G.team.return_value = (90,[[100121,2,1]])
        H.h_stage_save_auto_challenge(ctx)
        record = self.records[4008019]
        self.assertEqual(record['hero_ids'],fight['heroes'])
        self.assertEqual(record['battle_snapshot'],fight['battle_snapshot'])

    def test_wrong_uid_cannot_attach_an_unrelated_snapshot(self):
        _,fight = self.start()
        row = {}
        H._record_replay_battle(row,fight,4008019,fight['uid']+100)
        self.assertNotIn('battle_snapshot',row)

    def test_missing_owned_hero_cannot_be_resurrected_by_snapshot(self):
        fight = self.record_manual()
        del self.owned[fight['heroes'][0]]
        ctx = {}
        self.start(auto=1,ctx=ctx)
        self.assertEqual(ctx['response_code'],1200)

    def test_changed_hero_base_does_not_reuse_snapshot_for_another_hero(self):
        fight = self.record_manual()
        self.owned[fight['heroes'][0]]['iBaseId'] = 9999
        self.assertIsNone(H._replay_battle_snapshot(4008019,fight['heroes']))

    def test_malformed_or_unknown_snapshot_is_safely_legacy_compatible(self):
        fight = self.record_manual()
        row = self.records[4008019]
        for snapshot in ({'version':2},{'version':1,'heroes':None},
                         {'version':1,'heroes':[{}]}):
            row['battle_snapshot'] = snapshot
            self.assertIsNone(H._replay_battle_snapshot(4008019,fight['heroes']))

    def test_snapshots_are_deep_copies_on_capture_save_and_replay(self):
        fight = self.record_manual()
        fight['battle_snapshot']['heroes'][0]['mAttr'][2] = 1
        read = H._replay_battle_snapshot(4008019,fight['heroes'])
        read['heroes'][0]['mAttr'][2] = 2
        self.assertEqual(self.records[4008019]['battle_snapshot']['heroes'][0]['mAttr'][2],8000)

    def test_new_recording_with_changed_gear_replaces_old_snapshot(self):
        self.record_manual()
        self.strip_gear()
        self.record_manual()
        self.assertEqual(self.records[4008019]['battle_snapshot']['heroes'][0]['mAttr'][2],100)

    def test_empty_frames_do_not_create_snapshot_only_record(self):
        _,fight = self.start()
        self.assertFalse(H._save_finish_auto_challenge(self.ctx,4008019,0,{'fight_uid':fight['uid'],'frame_infos':[]}))
        self.assertFalse(self.records)

    def test_arena_replay_policy_is_not_frozen_by_ordinary_dungeon_change(self):
        fight = self.record_manual()
        with patch('basic_pvp.is_replay_stage',return_value=True):
            self.assertIsNone(H._replay_battle_snapshot(6001133,fight['heroes']))
            row = {}
            H._record_replay_battle(row,fight,6001133,fight['uid'])
            self.assertFalse(row)

    def test_capture_extracts_role_independent_lord_maps(self):
        info = {'iRoleUid':10001,'vHeroFight':[], 'mmLordSkill':{10001:{2:222}},'mmLordSkillLevel':{10001:{2:4}}}
        saved = H._capture_replay_battle(info)
        info['mmLordSkill'][10001][2] = 999
        self.assertEqual(saved['lord_skills'],{2:222})

    def test_no_equipment_ownership_or_live_team_is_mutated_by_replay(self):
        self.record_manual()
        before = copy.deepcopy((self.owned,self.fixture.player,G.team.return_value))
        self.start(auto=500,scene=1,ctx={})
        self.assertEqual(before,(self.owned,self.fixture.player,G.team.return_value))


if __name__ == '__main__':
    unittest.main()
