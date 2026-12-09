"""Regression coverage for BossRush's ordinary 1-4 training stages."""
import os
import sys
import tempfile
import unittest


HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)


class BossBookStageChainTests(unittest.TestCase):
    def setUp(self):
        self.old_save = os.environ.get("WOR_SAVE_PATH")
        self.old_inf = os.environ.get("WOR_INF_ENERGY")
        os.environ["WOR_SAVE_PATH"] = os.path.join(
            tempfile.mkdtemp(prefix="wor_bossbook_stage_chain_"), "save.json")
        os.environ["WOR_INF_ENERGY"] = "1"
        import gamedata
        gamedata._D = None
        self.gamedata = gamedata
        import handlers
        self.handlers = handlers
        import proto2
        self.proto2 = proto2
        self.gamedata.load()
        self.gamedata.doc()["stages"] = {"1008004": 3}
        self.gamedata.doc()["heroes"] = []
        self.gamedata.doc()["teams"] = {"1": []}
        hero = self.gamedata.add_hero(2001)
        self.gamedata.set_team(1, [[hero["iHeroId"], 1, 0]])

    def tearDown(self):
        self.gamedata._D = None
        if self.old_save is None:
            os.environ.pop("WOR_SAVE_PATH", None)
        else:
            os.environ["WOR_SAVE_PATH"] = self.old_save
        if self.old_inf is None:
            os.environ.pop("WOR_INF_ENERGY", None)
        else:
            os.environ["WOR_INF_ENERGY"] = self.old_inf

    def _finish(self, stage_id, seq):
        ctx = {}
        self.handlers.dispatch(
            10603, seq=seq,
            cs=self.proto2.enc_wrap(10603, {"iStageId": stage_id, "iTeamId": 1}),
            ctx=ctx)
        self.assertNotIn("response_code", ctx)
        done = {}
        self.handlers.dispatch(
            10605, seq=seq + 100,
            cs=self.proto2.enc_wrap(10605, {"stCS": {
                "iStageId": stage_id, "iScore": 3,
                "iKillEnemyNum": 1, "uiPassWave": 1}}),
            ctx=done)
        self.assertNotIn("response_code", done)
        self.assertEqual(self.gamedata.stage_score(stage_id), 3)

    def test_training_rows_are_sent_and_progress_unlocks_next_node(self):
        rows = {int(row["iStageId"]): row for row in self.handlers.stage_rows()}
        self.assertTrue({5101001, 5101002, 5101003, 5101004, 5101005}.issubset(rows))
        self.assertNotIn("iScore", rows[5101002])
        self._finish(5101001, 1)
        rows = {int(row["iStageId"]): row for row in self.handlers.stage_rows()}
        self.assertEqual(rows[5101001]["iScore"], 3)
        self.assertNotIn("iScore", rows[5101002])
        self._finish(5101002, 2)
        rows = {int(row["iStageId"]): row for row in self.handlers.stage_rows()}
        self.assertEqual(rows[5101002]["iScore"], 3)


if __name__ == "__main__":
    unittest.main()
