"""Real pirate starts and finishes retain reservations and the configured roster mode."""
import copy
import json
import unittest
from unittest.mock import patch

import gamedata as G
import handlers as H
import pirate_activity as E
import proto2 as P


class PirateStoryProgressTests(unittest.TestCase):
    def setUp(self):
        self.player = copy.deepcopy(G._defaults())
        for item in (patch.object(G, '_D', self.player), patch.object(G, 'flush'),
                     patch.object(E, 'active', return_value=True)):
            item.start()
            self.addCleanup(item.stop)
        self.hero = G.add_hero(2001)
        G.set_team(9051, [(self.hero['iHeroId'], 1, 0)])
        self.player['stages'].update({'1004001':3, '9051001':3})
        self.ctx = {}
        self.seq = 100

    def request(self, op, values, ctx=None):
        ctx = self.ctx if ctx is None else ctx
        ctx.pop('response_code', None)
        self.seq += 1
        result = H.dispatch(op, self.seq, P.enc_wrap(op, values), ctx)
        self.assertIsNotNone(result[0], result[1])
        self.assertFalse(ctx.get('response_code'), result[1])
        return result

    def start(self, stage=9051002, ctx=None):
        ctx = self.ctx if ctx is None else ctx
        result = self.request(10603, {'iStageId':stage,'iTeamId':9051,'iActivityId':E.AID},ctx)
        self.assertEqual(result[1], 'Pirate_Start')
        value = E.decode(E.cache._top(result[0]),P.sc_spec(10604)['fields'])
        return value['stInfo']

    def finish(self, info, score=3, ctx=None):
        return self.request(10605, {'stCS':{'iStageId':info['iStageId'],
            'iFightUid':info['iFightUid'],'iScore':score,'iTeamId':9051}},ctx)

    def test_pr2_uses_owned_heroes_not_invalid_story_loans(self):
        info=self.start()
        self.assertEqual([h['iHeroId'] for h in info['vHeroFight']],[self.hero['iHeroId']])
        self.assertEqual(info['iActivityId'],E.AID)

    def test_pr2_victory_saves_score_and_unlocks_pr3(self):
        info=self.start()
        self.finish(info)
        self.assertEqual(G.stage_score(9051002),3)
        self.assertTrue(E.state()['battles'][str(info['iFightUid'])]['settled'])
        self.start(9051003)

    def test_every_story_stage_reserves_then_finishes(self):
        for sid in E.STAGES[:6]:
            with self.subTest(stage=sid):
                info=self.start(sid)
                self.finish(info)
                self.assertEqual(G.stage_score(sid),3)

    def test_pr1_keeps_configured_native_loans(self):
        before=copy.deepcopy(self.player['heroes'])
        info=self.start(9051001)
        self.assertEqual([h['iBaseId'] for h in info['vHeroFight']],
                         [2001,2024,2055,2038,2097,2267,2026])
        self.assertEqual(self.player['heroes'],before)

    def test_losing_pr2_does_not_unlock_next_stage(self):
        self.finish(self.start(),0)
        self.assertEqual(G.stage_score(9051002),0)
        self.assertEqual(G.stage_score(9051003),0)

    def test_first_clear_rewards_are_not_duplicated(self):
        info=self.start()
        result=self.finish(info)
        before=copy.deepcopy((self.player['currency'],self.player['items']))
        repeated=self.finish(info)
        self.assertEqual(repeated[0],result[0])
        self.assertEqual((self.player['currency'],self.player['items']),before)

    def test_pr2_context_snapshot_matches_the_actual_issued_roster(self):
        info=self.start()
        self.assertEqual([h['iHeroId'] for h in self.ctx['fight']['battle_snapshot']['heroes']],
                         [h['iHeroId'] for h in info['vHeroFight']])

    def test_pr1_context_snapshot_matches_the_actual_issued_loans(self):
        info=self.start(9051001)
        self.assertEqual([h['iHeroId'] for h in self.ctx['fight']['battle_snapshot']['heroes']],
                         [h['iHeroId'] for h in info['vHeroFight']])

    def test_reservation_and_progress_survive_json_reload(self):
        info=self.start()
        reloaded=json.loads(json.dumps(self.player))
        with patch.object(G,'_D',reloaded):
            self.finish(info)
            self.assertEqual(G.stage_score(9051002),3)

    def test_forged_unreserved_finish_is_still_rejected(self):
        self.ctx['cs']=P.enc_wrap(10605,{'stCS':{'iStageId':9051002,'iFightUid':123,'iScore':3}})
        result=H.dispatch(10605,999,self.ctx['cs'],self.ctx)
        self.assertEqual(self.ctx.get('response_code'),1)
        self.assertIn('No matching pirate',result[1])
        self.assertEqual(G.stage_score(9051002),0)

    def test_three_challenge_stages_keep_score_and_reward_rules(self):
        self.player['stages'].update({str(s):3 for s in E.STAGES[:6]})
        for sid in E.STAGES[-3:]:
            with self.subTest(stage=sid):
                info=self.start(sid)
                self.finish(info)
                self.assertEqual(E.state()['scores'][str(sid)],E.challenge_score(sid,[]))
                before=copy.deepcopy((self.player['currency'],self.player['items'],E.state()))
                self.finish(info)
                self.assertEqual(before,(self.player['currency'],self.player['items'],E.state()))

    def test_challenge_failure_does_not_award_points(self):
        self.player['stages'].update({str(s):3 for s in E.STAGES[:6]})
        self.finish(self.start(9052001),0)
        self.assertEqual(E.state()['scores'],{})
        self.assertEqual(E.state()['wins'],0)


if __name__=='__main__':unittest.main(verbosity=2)
