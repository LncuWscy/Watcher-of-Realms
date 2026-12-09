"""Native dragon restart/settlement regressions; isolated save only."""
import copy
import time
import unittest

import verify_guild_contract as G


class DragonRestartTests(unittest.TestCase):
    def setUp(self):
        G.gd._D = G.gd._defaults()
        G.gd.doc()['stages'] = {'1003006': 3}
        G.gd.set_currency(diamond=1000, energy=1000)
        G.create('Restart test')
        hero = G.gd.add_hero(2001)
        G.gd.set_team(1, [[hero['iHeroId'], 1, 0]])
        G.gd.add_item(10, 10)
        self.ctx = {}
        self.sid = 5001001
        self.call(10603, {'iStageId': self.sid})

    def call(self, op, data, code=0, seq=None):
        self.ctx.pop('response_code', None)
        raw, label = G.handlers.dispatch(op, seq=int(seq or 0),
            cs=G.proto2.enc_wrap(op, data), ctx=self.ctx)
        self.assertEqual(self.ctx.get('response_code', 0), code, label)
        self.assertTrue(raw)
        G.handlers.post_push(self.ctx, op)
        return raw

    def finish(self, damage=1000, code=0, uid=None, finish_type=0):
        return self.call(10605, {'stCS': {'iStageId': self.sid,
            'iFightUid': uid or self.ctx['fight']['uid'], 'iScore': 3,
            'iFinishType': finish_type,
            'stBossData': {'iBossHp': damage}}}, code)

    def test_inbattle_restart_preserves_last_key_and_discards_interrupted_damage(self):
        G.gd.doc()['items']['10'] = 1
        before = copy.deepcopy(G.us.union()['boss'])
        used = G.S.personal()['dragonChallenge']['used']
        old = self.ctx['fight']['uid']
        self.finish(987654, finish_type=1)
        self.assertEqual(G.gd.item_count(10), 1)
        self.assertEqual(G.us.union()['boss'], before)
        self.assertEqual(G.S.personal()['dragonChallenge']['used'], used)
        self.assertEqual(G.us.union()['pendingBattles'][str(old)]['format'], 'restart-discarded')
        self.finish(987654, code=1358, finish_type=1)
        self.call(10617, {'iStageId': self.sid}, seq=110)
        self.assertNotEqual(self.ctx['fight']['uid'], old)
        self.finish(2345)
        self.assertEqual(G.gd.item_count(10), 0)
        self.assertEqual(G.us.union()['boss']['dailyRecords']['1']['damage'], 2345)
        self.assertEqual(G.S.personal()['dragonChallenge']['used'], used + 1)

    def test_five_restarts_still_allow_one_final_settlement(self):
        G.gd.doc()['items']['10'] = 1
        for index in range(5):
            self.finish(10000, finish_type=1)
            self.call(10617, {'iStageId': self.sid}, seq=120 + index)
            self.assertEqual(G.gd.item_count(10), 1)
        self.finish(6789, finish_type=2)
        self.assertEqual(G.gd.item_count(10), 0)
        self.assertEqual(G.us.union()['boss']['dailyRecords']['1']['damage'], 6789)

    def test_restart_marker_cannot_undo_an_already_paid_result(self):
        self.finish()
        wallet = G.gd.item_count(10)
        before = copy.deepcopy(G.us.union()['boss'])
        self.finish(code=1358, finish_type=1)
        self.assertEqual(G.gd.item_count(10), wallet)
        self.assertEqual(G.us.union()['boss'], before)

    def test_invalid_finish_type_rejected_without_charging(self):
        wallet = G.gd.item_count(10)
        self.finish(code=3201, finish_type=99)
        self.assertEqual(G.gd.item_count(10), wallet)

    def test_dragon_five_and_abyss_restart_share_the_same_contract(self):
        for sid in (5001005, 5001008):
            with self.subTest(stage=sid):
                self.sid = sid
                G.us.union()['boss']['progress'] = 8
                G.gd.doc()['items']['10'] = 1
                self.ctx = {}
                self.call(10603, {'iStageId': sid})
                self.finish(5555, finish_type=1)
                self.assertEqual(G.gd.item_count(10), 1)
                self.call(10617, {'iStageId': sid}, seq=sid)
                self.finish(1234)
                self.assertEqual(G.gd.item_count(10), 0)
                bid = G.B.stages()[sid]
                self.assertEqual(G.us.union()['boss']['dailyRecords'][str(bid)]['damage'], 1234)

    def test_actual_start_finish_restart_finish_and_duplicate_result(self):
        self.finish()
        remaining = G.gd.item_count(10)
        old = self.ctx['fight']['uid']
        self.call(10617, {'iStageId': self.sid}, seq=101)
        uid = self.ctx['fight']['uid']
        self.assertNotEqual(old, uid)
        rec = G.us.union()['pendingBattles'][str(uid)]
        self.assertEqual(rec['stage'], self.sid)
        self.assertFalse(rec.get('settled'))
        self.assertEqual(G.gd.item_count(10), remaining)
        self.finish(2345)
        self.assertEqual(G.gd.item_count(10), remaining - 1)
        self.assertEqual(G.us.union()['boss']['dailyRecords']['1']['damage'], 3345)
        self.finish(2345, code=1358)
        self.assertEqual(G.gd.item_count(10), remaining - 1)

    def test_same_restart_packet_is_idempotent(self):
        self.finish()
        self.call(10617, {'iStageId': self.sid}, seq=102)
        first = copy.deepcopy(G.us.union()['pendingBattles'])
        uid = self.ctx['fight']['uid']
        self.call(10617, {'iStageId': self.sid}, seq=102)
        self.assertEqual(self.ctx['fight']['uid'], uid)
        self.assertEqual(G.us.union()['pendingBattles'], first)

    def test_wrong_stage_or_missing_reservation_does_not_create_fight(self):
        before = copy.deepcopy(G.us.union()['pendingBattles'])
        self.call(10617, {'iStageId': 5001002}, code=3201, seq=103)
        self.assertEqual(G.us.union()['pendingBattles'], before)
        self.ctx['fight']['uid'] += 123
        self.call(10617, {'iStageId': self.sid}, code=3201, seq=104)
        self.assertEqual(G.us.union()['pendingBattles'], before)

    def test_no_keys_or_foreign_guild_rolls_back_context_and_reservation(self):
        G.gd.doc()['items']['10'] = 0
        previous = copy.deepcopy(self.ctx['fight'])
        self.call(10617, {'iStageId': self.sid}, code=1200, seq=105)
        self.assertEqual(self.ctx['fight'], previous)
        G.gd.add_item(10, 1)
        G.us.union()['pendingBattles'][str(previous['uid'])]['guildId'] += 1
        self.call(10617, {'iStageId': self.sid}, code=3201, seq=106)
        self.assertEqual(self.ctx['fight'], previous)

    def test_trial_restart_stays_training_without_cost_or_damage(self):
        G.us.union()['pendingBattles'][str(self.ctx['fight']['uid'])]['trial'] = True
        wallet = G.gd.item_count(10)
        self.finish()
        self.call(10617, {'iStageId': self.sid}, seq=107)
        self.assertTrue(G.us.union()['pendingBattles'][str(self.ctx['fight']['uid'])]['trial'])
        self.finish()
        self.assertEqual(G.gd.item_count(10), wallet)
        self.assertEqual(G.us.union()['boss']['dailyRecords']['1']['damage'], 0)

    def test_omitted_stage_uses_matching_previous_fight(self):
        self.finish()
        self.call(10617, {}, seq=108)
        self.finish(4321)
        self.assertEqual(G.us.union()['boss']['dailyRecords']['1']['damage'], 5321)

    def test_expired_reservation_cannot_restart(self):
        record = G.us.union()['pendingBattles'][str(self.ctx['fight']['uid'])]
        record['day'] -= 1
        self.call(10617, {'iStageId': self.sid}, code=3201, seq=109)


if __name__ == '__main__':
    unittest.main(verbosity=2)
