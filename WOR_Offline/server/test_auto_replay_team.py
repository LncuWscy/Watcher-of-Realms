"""Replay deployments must use the recorded formation, never default slot 1."""
import copy
import unittest
from unittest.mock import patch

import gamedata
import handlers
import proto2
import feature_gates
from sdp import parse_struct

REAL_STAGE_ENTRY_DENIAL = feature_gates.stage_entry_denial


class ReplayTeamTests(unittest.TestCase):
    def setUp(self):
        self.stage = 4008019
        self.recorded = [[119453, 1, 1], [100121, 1, 0], [119171, 2, 0]]
        self.record = {
            'team_id': 80, 'hero_ids': [row[0] for row in self.recorded],
            'fight_heroes': copy.deepcopy(self.recorded),
            'frame_infos': [
                {'iIdx': 62, 'iCmd': 1000, 'vParams': [2364, 6, 0, 270], 'iUid': 1},
                {'iIdx': 628, 'iCmd': 1000, 'vParams': [2238, 4, 1, 270], 'iUid': 1},
            ],
        }
        self.player = {'tutorial_mode': False}
        patches = [
            patch.object(gamedata, 'doc', return_value=self.player),
            patch.object(gamedata, 'auto_challenge_record', return_value=self.record),
            patch.object(gamedata, 'team', return_value=(1, [[100109, 1, 0]])),
            patch.object(gamedata, 'hero_fights', side_effect=self.hero_fights),
            patch.object(gamedata, 'spend_stage_energy', return_value={'ok': True}),
            patch('basic_pvp.is_replay_stage', return_value=False),
            patch('feature_gates.stage_entry_denial', return_value=None),
            patch('union_battle.start', return_value=None),
            patch('titan_ruins.start', return_value=None),
            patch('two_heads.start', return_value=None),
            patch('gallery_war.start'), patch('bossbook.start'),
            patch('best_records.team_snapshot', return_value=[]),
            patch.object(handlers, '_apply_team_battle_context', return_value=({}, {})),
        ]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)

    @staticmethod
    def hero_fights(ids):
        bases = {119453: 2253, 100121: 2364, 119171: 2238, 100109: 2034}
        return [{'iHeroId': hid, 'iBaseId': bases[hid], 'iPower': 1000,
                 'mAttr': {}, 'iSquadId': 1, 'iLordPosition': 0} for hid in ids]

    def begin(self, auto=1, scene=0):
        ctx = {'cs': proto2.enc_wrap(10603, {
            'iStageId': self.stage, 'iAutoFightSetNum': auto,
            'iFightSceneType': scene,
        })}
        body, label = handlers.h_stage_start(ctx)
        fields, used = parse_struct(body)
        self.assertEqual(used, len(body), label)
        return ctx, fields

    def test_replay_start_uses_recorded_team_when_client_omits_team_id(self):
        ctx, fields = self.begin()
        self.assertEqual(ctx['fight']['team_id'], 80)
        self.assertEqual(ctx['fight']['team_members'], self.recorded)
        self.assertEqual(ctx['fight']['heroes'], self.record['hero_ids'])
        self.assertTrue(ctx['fight']['auto'])
        info = next(f for f in fields[0].value if f.tag == 1)
        heroes = next(f for f in info.value if f.tag == 3)
        bases = {next(f.value for f in row.value if f.tag == 2)
                 for row in heroes.value[1]}
        self.assertIn(2238, bases)
        self.assertEqual(self.record['frame_infos'][-1]['iIdx'], 628)

    def test_changed_team_slot_does_not_replace_recorded_formation(self):
        ctx, _ = self.begin()
        self.assertNotIn(100109, ctx['fight']['heroes'])
        self.assertEqual(ctx['fight']['team_members'], self.recorded)

    def test_downloaded_replay_and_battle_response_have_the_same_heroes(self):
        body, _ = handlers.h_stage_get_auto_challenge({
            'cs': proto2.enc_wrap(10611, {'iStageId': self.stage})})
        fields = parse_struct(body)[0][0].value
        downloaded = next(f for f in fields if f.tag == 5).value[1]
        downloaded_ids = [next(f.value for f in row.value if f.tag == 0)
                          for row in downloaded]
        ctx, _ = self.begin()
        self.assertEqual(downloaded_ids, ctx['fight']['heroes'])

    def test_dictionary_formation_from_current_saves_is_supported(self):
        self.record['fight_heroes'] = [
            dict(zip(('iHeroId', 'iSquadId', 'iLordPosition'), row))
            for row in self.recorded]
        ctx, _ = self.begin()
        self.assertEqual(ctx['fight']['team_members'], self.recorded)

    def test_shared_start_uses_replay_team_across_campaign_and_raid_stages(self):
        for self.stage in (1002001, 4003001, 4006019, 4007019, 4008019,
                           5009001, 5009101, 5009201):
            with self.subTest(stage=self.stage):
                ctx, _ = self.begin()
                self.assertEqual(ctx['fight']['team_members'], self.recorded)

    def test_restart_retains_recorded_formation(self):
        ctx, _ = self.begin()
        ctx['cs'] = proto2.enc_wrap(10617, {'iStageId': self.stage})
        handlers.h_stage_restart(ctx)
        self.assertEqual(ctx['fight']['team_id'], 80)
        self.assertEqual(ctx['fight']['team_members'], self.recorded)

    def test_manual_retry_records_real_frames_for_next_frontend_auto_battle(self):
        self.stage = 4009019
        ctx, _ = self.begin(auto=0)
        ctx['cs'] = proto2.enc_wrap(10617, {'iStageId': self.stage})
        handlers.h_stage_restart(ctx)
        self.assertFalse(ctx['fight']['auto'])
        frames = copy.deepcopy(self.record['frame_infos'])
        saved = {}

        def save_record(stage, record):
            saved.update(record)
            return True

        with patch.object(gamedata, 'set_auto_challenge_record', side_effect=save_record), \
                patch.object(gamedata, 'flush'):
            self.assertTrue(handlers._save_finish_auto_challenge(
                ctx, self.stage, 0, {'frame_infos': frames}))
        self.assertEqual(saved['frame_infos'], frames)
        self.assertEqual(saved['hero_ids'], [100109])
        gamedata.auto_challenge_record.return_value = saved
        replay, _ = self.begin(auto=1)
        self.assertTrue(replay['fight']['auto'])
        self.assertEqual(replay['fight']['heroes'], [100109])
        self.assertEqual(replay['fight']['team_members'], [
            [row['iHeroId'], row['iSquadId'], row['iLordPosition']]
            for row in saved['fight_heroes']])

    def test_auto_retry_is_not_saved_as_new_manual_record(self):
        ctx, _ = self.begin(auto=1)
        ctx['cs'] = proto2.enc_wrap(10617, {
            'iStageId': self.stage, 'iAutoFightSetNum': 5})
        handlers.h_stage_restart(ctx)
        self.assertTrue(ctx['fight']['auto'])
        with patch.object(gamedata, 'set_auto_challenge_record') as save:
            self.assertFalse(handlers._save_finish_auto_challenge(
                ctx, self.stage, 0, {'frame_infos': self.record['frame_infos']}))
            save.assert_not_called()

    def test_equipment_dispatch_with_keys_does_not_require_marlik_slab(self):
        import equip_dungeon as dungeon
        period = {'m_ID': 42, 'iBeginTime': 100, 'iEndTime': 2000,
                  'iChapterList': [3011, 3012, 3013]}
        feature_gates.stage_entry_denial.side_effect = REAL_STAGE_ENTRY_DENIAL
        with patch.object(feature_gates, 'has_marlik_slab', return_value=False), \
                patch.object(dungeon.E, 'is_open', return_value=True), \
                patch.object(dungeon.E, 'current_period', return_value=period), \
                patch.object(dungeon.E, 'chapter_ticket', return_value=215), \
                patch.object(dungeon.E, 'challenge_left', return_value=100), \
                patch.object(dungeon.us, 'now', return_value=1000), \
                patch.object(gamedata, 'stage_score', return_value=3), \
                patch.object(dungeon, 'fights', return_value={}), \
                patch.object(gamedata, 'flush'):
            for sid in (5009001, 5009101, 5009201):
                with self.subTest(stage=sid):
                    dungeon.fights.return_value.clear()
                    ctx = {'cs': proto2.enc_wrap(10603, {
                        'iStageId': sid, 'iTeamId': 1})}
                    body, label = handlers.HANDLERS[10603](ctx)
                    self.assertEqual(ctx.get('response_code', 0), 0, label)
                    self.assertEqual(ctx['fight']['stage'], sid)
                    self.assertTrue(ctx['fight']['heroes'])

    def test_manual_battle_still_uses_the_selected_slot(self):
        ctx, _ = self.begin(auto=0)
        self.assertEqual(ctx['fight']['heroes'], [100109])
        self.assertFalse(ctx['fight']['auto'])

    def test_background_auto_battle_without_saved_frames_is_marked_for_safe_fallback(self):
        self.record['frame_infos'] = []
        ctx, _ = self.begin(auto=500, scene=1)
        self.assertTrue(ctx['fight']['auto'])
        self.assertTrue(ctx['fight']['auto_replay_missing'])
        self.assertEqual(ctx['fight']['team_members'], [[100109, 1, 0]])

    def test_every_artifact_material_stage_marks_missing_replay(self):
        import cfg469
        ix = cfg469.idx('Stage')
        stages = [int(row[ix['m_StageId']]) for row in cfg469.rows('Stage')
                  if int(row[ix['m_ChapterId']] or 0) == 3004]
        self.assertEqual(len(stages), 30)
        self.record['frame_infos'] = []
        for stage_id in stages:
            with self.subTest(stage=stage_id):
                self.stage = stage_id
                ctx, _ = self.begin(auto=500, scene=1)
                self.assertTrue(ctx['fight']['auto_replay_missing'])
                gamedata.spend_stage_energy.reset_mock()

    def test_background_auto_battle_with_saved_frames_uses_recorded_heroes(self):
        ctx, _ = self.begin(auto=500, scene=1)
        self.assertTrue(ctx['fight']['auto'])
        self.assertEqual(ctx['fight']['team_members'], self.recorded)

    def test_background_auto_restart_without_frames_keeps_fallback_marker(self):
        self.record['frame_infos'] = []
        ctx = {
            'cs': proto2.enc_wrap(10617, {
                'iStageId': self.stage,
                'iAutoFightSetNum': 500,
                'iFightSceneType': 1,
            }),
            'fight': {'stage': self.stage, 'heroes': list(self.record['hero_ids']),
                      'uid': 12345, 'scene': 1, 'auto': True,
                      'team_id': 80, 'team_members': copy.deepcopy(self.recorded)},
        }
        handlers.h_stage_restart(ctx)
        self.assertTrue(ctx['fight']['auto'])
        self.assertTrue(ctx['fight']['auto_replay_missing'])
        gamedata.spend_stage_energy.assert_called_once()

    def test_missing_recorded_hero_rejects_without_switching_teams(self):
        with patch.object(gamedata, 'hero_fights', return_value=[]):
            ctx, _ = self.begin()
        self.assertEqual(ctx['response_code'], 1200)
        self.assertNotIn('fight', ctx)
        gamedata.spend_stage_energy.assert_not_called()

    def test_legacy_list_formation_and_hero_ids_only_are_supported(self):
        self.record['fight_heroes'] = [list(row) for row in self.recorded]
        self.assertEqual(handlers._auto_replay_team(self.stage), (80, self.recorded))
        self.record['fight_heroes'] = []
        self.assertEqual(handlers._auto_replay_team(self.stage),
                         (80, [[hid, 1, 0] for hid in self.record['hero_ids']]))


if __name__ == '__main__':
    unittest.main(verbosity=2)
