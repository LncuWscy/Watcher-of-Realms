"""Interleaved foreground clears and background repeats retain real replays."""
import copy
import json
import unittest
from unittest.mock import patch

import gamedata as G
import handlers as H
import proto2
import test_auto_replay_team as fixture
import test_sweep_updates as finish_fixture


class ConcurrentReplayTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixture.ReplayTeamTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.ctx = {}
        self.frames = copy.deepcopy(self.fixture.record['frame_infos'])
        self.saved = {}
        for item in (
            patch.object(G, 'set_auto_challenge_record', side_effect=self.save_record),
            patch.object(G, 'flush'),
            patch.object(H.time, 'time', return_value=1795430000.0),
        ):
            item.start()
            self.addCleanup(item.stop)

    def save_record(self, stage, record):
        self.saved[int(stage)] = copy.deepcopy(record)
        return True

    def start(self, stage=4008019, auto=0, scene=0):
        self.ctx['seq'] = self.ctx.get('seq', 0) + 1
        self.ctx['cs'] = proto2.enc_wrap(10603, {
            'iStageId': stage, 'iAutoFightSetNum': auto, 'iFightSceneType': scene})
        H.h_stage_start(self.ctx)
        return copy.deepcopy(self.ctx['fight'])

    def restart(self, stage=4006019, auto=500, scene=1):
        self.ctx['seq'] += 1
        fields = {'iStageId': stage, 'iAutoFightSetNum': auto}
        if scene is not None:
            fields['iFightSceneType'] = scene
        self.ctx['cs'] = proto2.enc_wrap(10617, fields)
        H.h_stage_restart(self.ctx)
        return copy.deepcopy(self.ctx['fight'])

    def interleave(self):
        bg = self.start(4006019, 500, 1)
        fg = self.start()
        self.restart()
        return bg, fg

    def finish_record(self, fight, frames=None):
        return H._save_finish_auto_challenge(self.ctx, fight['stage'], fight['scene'], {
            'fight_uid': fight['uid'],
            'frame_infos': self.frames if frames is None else frames})

    def test_foreground_manual_frames_saved_after_background_restart(self):
        bg, fg = self.interleave()
        self.assertTrue(self.finish_record(fg))
        rec = self.saved[4008019]
        self.assertEqual(rec['fight_uid'], fg['uid'])
        self.assertEqual(rec['frame_infos'], self.frames)
        self.assertEqual(rec['hero_ids'], fg['heroes'])
        self.assertNotEqual(rec['hero_ids'], bg['heroes'])
        self.assertEqual(rec['team_id'], fg['team_id'])

    def test_background_restart_retains_its_own_formation(self):
        bg = self.start(4006019, 500, 1)
        self.start()
        repeat = self.restart()
        self.assertEqual(repeat['team_members'], bg['team_members'])
        self.assertEqual(repeat['heroes'], bg['heroes'])
        self.assertEqual(repeat['team_id'], bg['team_id'])
        self.assertTrue(repeat['auto'])

    def test_background_finish_does_not_replace_existing_record(self):
        bg, fg = self.interleave()
        self.saved[4006019] = copy.deepcopy(self.fixture.record)
        before = copy.deepcopy(self.saved[4006019])
        self.assertTrue(self.finish_record(fg))
        self.assertFalse(self.finish_record(bg))
        self.assertEqual(self.saved[4006019], before)

    def test_foreground_start_then_background_start_also_saves(self):
        fg = self.start()
        self.start(4006019, 500, 1)
        self.assertTrue(self.finish_record(fg))

    def test_same_stage_in_both_scenes_uses_uid_and_scene(self):
        bg = self.start(4008019, 500, 1)
        fg = self.start(4008019, 0, 0)
        self.restart(4008019)
        self.assertTrue(self.finish_record(fg))
        self.assertEqual(self.saved[4008019]['hero_ids'], fg['heroes'])
        self.assertFalse(self.finish_record(bg))

    def test_manual_retry_with_omitted_scene_does_not_inherit_background(self):
        _, fg = self.interleave()
        repeat = self.restart(4008019, 0, None)
        self.assertEqual(repeat['scene'], 0)
        self.assertFalse(repeat['auto'])
        self.assertEqual(repeat['heroes'], fg['heroes'])
        self.assertTrue(self.finish_record(repeat))

    def test_delayed_explicit_upload_uses_issued_formation(self):
        _, fg = self.interleave()
        self.ctx['cs'] = proto2.enc_wrap(10613, {
            'iStageId': fg['stage'], 'iFightUid': fg['uid'],
            'vFrameInfos': self.frames, 'iTeamPower': 1000})
        H.h_stage_save_auto_challenge(self.ctx)
        rec = self.saved[fg['stage']]
        self.assertEqual(rec['fight_heroes'], fg['team_members'])
        self.assertEqual(rec['fight_uid'], fg['uid'])

    def test_auto_frontend_finish_never_replaces_manual_record(self):
        fg = self.start(auto=1)
        self.start(4006019, 500, 1)
        self.assertFalse(self.finish_record(fg))
        self.assertFalse(self.saved)

    def test_empty_frames_do_not_invent_recording(self):
        _, fg = self.interleave()
        self.assertFalse(self.finish_record(fg, []))
        self.assertFalse(self.saved)

    def test_hundreds_of_background_repeats_preserve_pending_foreground(self):
        _, fg = self.interleave()
        for _ in range(510):
            self.restart()
        self.assertTrue(self.finish_record(fg))
        self.assertLessEqual(len(self.ctx['_stage_fight_history']), 128)
        self.assertLessEqual(len(self.ctx['_stage_fight_slots']), 64)
        self.assertLessEqual(len(self.ctx['_stage_entry_uids']), 64)

    def test_many_stage_lanes_are_bounded(self):
        for i in range(300):
            self.ctx['fight'] = dict(stage=4006000+i, scene=i % 3, uid=i+1)
            H._remember_stage_fight(self.ctx)
        self.assertLessEqual(len(self.ctx['_stage_fight_history']), 128)
        self.assertLessEqual(len(self.ctx['_stage_fight_slots']), 64)

    def test_uid_collision_does_not_overwrite_another_fight(self):
        fights = [self.start(4006019, 500, 1), self.start(), self.restart()]
        self.assertEqual(len({f['uid'] for f in fights}), 3)
        self.assertTrue(self.finish_record(fights[1]))

    def test_unknown_uid_or_wrong_stage_never_saves_wrong_formation(self):
        _, fg = self.interleave()
        wrong = dict(fg, uid=fg['uid']+100000)
        self.assertFalse(self.finish_record(wrong))
        wrong = dict(fg, stage=4008018)
        self.assertFalse(self.finish_record(wrong))
        self.assertFalse(self.saved)

    def test_snapshot_is_deep_and_contexts_are_isolated(self):
        fg = self.start()
        self.ctx['fight']['team_members'][0][0] = 987654
        other = {'fight': {'uid': 123}}
        self.assertFalse(H._select_stage_fight(other, fg['stage'], fg['uid'], 0))
        self.assertEqual(other['fight'], {'uid': 123})
        self.assertTrue(H._select_stage_fight(self.ctx, fg['stage'], fg['uid'], 0))
        self.assertEqual(self.ctx['fight']['team_members'], fg['team_members'])

    def test_dispatch_selects_before_feature_wrappers(self):
        _, fg = self.interleave()
        seen = []

        def wrapped(ctx):
            seen.append(copy.deepcopy(ctx['fight']))
            return b'', 'wrapper'

        cs = proto2.enc_wrap(10605, {'stCS': {'iStageId': fg['stage'],
            'iFightUid': fg['uid'], 'iScore': 3, 'vFrameInfos': self.frames}})
        with patch.dict(H.HANDLERS, {10605: wrapped}):
            H.dispatch(10605, 991, cs, self.ctx)
        self.assertEqual(seen, [fg])

    def test_dispatch_remembers_metadata_added_by_outer_start_wrapper(self):
        def wrapped(ctx):
            ctx['fight'] = dict(stage=4008019, uid=876543, scene=0, custom_flag=True)
            return b'', 'start'

        with patch.dict(H.HANDLERS, {10603: wrapped}):
            H.dispatch(10603, 992, b'', self.ctx)
        self.assertTrue(self.ctx['_stage_fight_history'][876543]['custom_flag'])

    def test_delayed_previous_foreground_uid_keeps_original_team(self):
        fg = self.start()
        self.fixture.player['selected'] = True
        G.team.return_value = (90, [[100121, 2, 1]])
        newer = self.start()
        self.assertTrue(self.finish_record(fg))
        self.assertEqual(self.saved[fg['stage']]['hero_ids'], fg['heroes'])
        self.assertNotEqual(fg['heroes'], newer['heroes'])

    def test_legacy_direct_context_without_cache_remains_supported(self):
        fg = self.start()
        self.ctx.pop('_stage_fight_history')
        self.ctx.pop('_stage_fight_slots')
        self.assertTrue(self.finish_record(fg))


class ConcurrentSettlementTests(unittest.TestCase):
    def setUp(self):
        self.fixture = finish_fixture.SweepUpdateTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.player = self.fixture.player
        self.fixture.hero['iStarLevel'] = 6
        self.frames = [{'iIdx': 12, 'iCmd': 1000,
                        'vParams': [2001, 1, 2, 180], 'iUid': 1}]
        self.ctx = {}
        for stage, uid, scene, auto in ((4008019, 111, 0, False), (4006019, 222, 1, True)):
            self.ctx['fight'] = dict(stage=stage, uid=uid, scene=scene, auto=auto,
                heroes=[100001], team_id=80, team_members=[[100001, 1, 0]])
            H._remember_stage_fight(self.ctx)

    def finish(self, score=3):
        self.ctx['cs'] = proto2.enc_wrap(10605, {'stCS': {
            'iStageId': 4008019, 'iFightUid': 111, 'iScore': score,
            'bSaveAutoChallenge': True, 'vFrameInfos': self.frames}})
        H.h_stage_finish(self.ctx)

    def test_real_manual_settlement_persists_replay_and_survives_reload(self):
        self.finish()
        self.assertEqual(G.auto_challenge_record(4008019)['fight_uid'], 111)
        self.assertEqual(G.auto_challenge_record(4008019)['frame_infos'], self.frames)
        reloaded = json.loads(json.dumps(self.player))
        with patch.object(G, '_D', reloaded):
            self.assertEqual(G.auto_challenge_record(4008019)['hero_ids'], [100001])
        self.assertEqual(self.ctx['finish']['score'], 3)

    def test_failed_manual_settlement_does_not_save_replay(self):
        self.finish(score=0)
        self.assertFalse(G.auto_challenge_record(4008019).get('frame_infos'))
        self.assertEqual(self.ctx['finish']['score'], 0)


if __name__ == '__main__':
    unittest.main()
