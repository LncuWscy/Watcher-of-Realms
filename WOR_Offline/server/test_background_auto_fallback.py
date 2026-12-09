"""Missing-replay fallback is limited to previously cleared auto battles."""
import contextlib
import io
import unittest
from unittest.mock import patch

import cfg469
import gamedata
import handlers


class BackgroundAutoFallbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ix = cfg469.idx('Stage')
        cls.artifact_stages = [
            int(row[ix['m_StageId']])
            for row in cfg469.rows('Stage')
            if int(row[ix['m_ChapterId']] or 0) == 3004
        ]

    def test_every_artifact_material_stage_reuses_earned_stars_without_replay(self):
        self.assertEqual(len(self.artifact_stages), 30)
        with contextlib.redirect_stdout(io.StringIO()):
            for stage_id in self.artifact_stages:
                for earned, expected in ((1, 1), (2, 2), (3, 3)):
                    with self.subTest(stage=stage_id, earned=earned), \
                            patch.object(gamedata, 'stage_score', return_value=earned):
                        ctx = {'fight': {'auto': True, 'auto_replay_missing': True}}
                        self.assertEqual(
                            handlers._background_auto_fallback_score(ctx, stage_id, 1, 0),
                            expected)

    def test_missing_replay_does_not_turn_an_uncleared_stage_into_a_win(self):
        for earned in (0, -1):
            with self.subTest(earned=earned), \
                    patch.object(gamedata, 'stage_score', return_value=earned):
                ctx = {'fight': {'auto': True, 'auto_replay_missing': True}}
                self.assertEqual(
                    handlers._background_auto_fallback_score(ctx, 4009019, 1, 0), 0)

    def test_manual_sweep_and_recorded_auto_battles_keep_reported_results(self):
        cases = (
            ({'auto': True, 'auto_replay_missing': True}, 0, 0),
            ({'auto': False, 'auto_replay_missing': True}, 1, 0),
            ({'auto': True, 'auto_replay_missing': False}, 1, 0),
            ({'auto': True, 'auto_replay_missing': True}, 2, 2),
        )
        for fight, scene, score in cases:
            with self.subTest(fight=fight, scene=scene, score=score), \
                    patch.object(gamedata, 'stage_score', return_value=3):
                ctx = {'fight': fight}
                self.assertEqual(
                    handlers._background_auto_fallback_score(ctx, 4009019, scene, score),
                    score)

    def test_other_dungeon_chapters_do_not_use_artifact_fallback(self):
        for stage_id in (4008019, 5009001, 1001001):
            with self.subTest(stage=stage_id), \
                    patch.object(gamedata, 'stage_score', return_value=3):
                ctx = {'fight': {'auto': True, 'auto_replay_missing': True}}
                self.assertEqual(
                    handlers._background_auto_fallback_score(ctx, stage_id, 1, 0), 0)

    def test_fallback_caps_legacy_corrupt_scores_to_native_range(self):
        for prior, expected in ((7, 3), (2, 2)):
            with self.subTest(prior=prior), \
                    patch.object(gamedata, 'stage_score', return_value=prior):
                ctx = {'fight': {'auto': True, 'auto_replay_missing': True}}
                self.assertEqual(
                    handlers._background_auto_fallback_score(ctx, 4009019, 1, 0),
                    expected)


if __name__ == '__main__':
    unittest.main(verbosity=2)
