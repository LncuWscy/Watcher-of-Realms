"""All player mutations in these regressions are isolated in memory."""
import copy
import unittest
from unittest.mock import patch

import gamedata as G
import proto2 as P
import soldier as S
import soldier_battle as B
import soldier_tower as T
from sdp import parse_struct


def fields(body):
    return {f.tag: f for f in parse_struct(body)[0][0].value}


class SoldierTests(unittest.TestCase):
    def setUp(self):
        self.doc = {'items': {}, 'heroes': [
            {'iHeroId': 100001, 'iBaseId': 2001, 'iPower': 25000},
            {'iHeroId': 100002, 'iBaseId': 2015, 'iPower': 50000}],
            'currency': {'coin': 0, 'diamond': 0, 'energy': 100, 'cmd_exp': 0},
            'stages': {}, 'quests': [], 'gacha': {'total': 77}}
        for p in (patch.object(G, 'doc', return_value=self.doc), patch.object(G, 'flush'),
                  patch.object(G, 'inf_on', return_value=False), patch('quest_taps.emit'),
                  patch('quest_progress.record'), patch('questengine.track'),
                  patch.object(G, 'spend_stage_energy', return_value={'ok': True, 'cost': 0, 'skipped': 'free'})):
            p.start()
            self.addCleanup(p.stop)
        S._rng.seed(1234)

    def call(self, op, values=None, success=True, ctx=None):
        ctx = {} if ctx is None else ctx
        ctx.pop('response_code', None)
        ctx['cs'] = P.enc_wrap(op, values or {})
        body, label = S.HANDLERS[op](ctx)
        self.assertEqual(not ctx.get('response_code'), success, label)
        self.assertEqual(parse_struct(body)[1], len(body))
        return body, ctx

    def unchanged(self, op, values=None):
        before = copy.deepcopy(self.doc)
        _body, ctx = self.call(op, values, False)
        self.assertEqual(self.doc, before)
        self.assertNotIn('soldier_items', ctx)
        self.assertNotIn('soldier_changed', ctx)

    def test_empty_barracks_and_initial_reward_are_native_and_once_only(self):
        body, ctx = self.call(22501)
        self.assertGreaterEqual(len(body), 10)
        self.assertIn(2, fields(body))
        _body, ctx = self.call(22529)
        self.assertEqual(set(S.state()['owned']), {'8002', '8006', '8013', '8008'})
        self.assertEqual(G.item_count(808001), 15)
        self.assertFalse(any(G.item_count(int(r['m_ArmyItemID'])) for r in S.army().values()))
        pushes = S.pushes(22529, ctx)
        self.assertIn(20208, [p[0] for p in pushes])
        self.assertFalse(S.pushes(22529, ctx))
        before = copy.deepcopy(self.doc)
        self.call(22529)
        self.assertEqual(before, self.doc)

    def test_legacy_whole_cards_unlock_and_duplicates_become_configured_fragments(self):
        self.doc['items']['88001'] = 3
        _body, ctx = self.call(22501)
        self.assertEqual(S.own(8001)['iLevel'], 1)
        self.assertEqual(G.item_count(808001), 20)
        self.assertEqual(G.item_count(88001), 0)
        before = copy.deepcopy(self.doc)
        self.call(22501)
        self.assertEqual(before, self.doc)
        self.assertTrue(S.pushes(22501, ctx))

    def test_unlock_and_every_configured_upgrade_use_target_level_costs(self):
        for sid in S.army():
            if S.main_id(sid) != sid:
                continue
            self.doc.pop(S.KEY, None)
            self.doc['items'] = {str(i): 100000 for level in range(1, 21)
                for i, n in S.pairs(S.levels()[(sid, level)]['m_ArmyUpgradeNeed'])}
            for level in range(1, 21):
                costs = S.pairs(S.levels()[(sid, level)]['m_ArmyUpgradeNeed'])
                before = {i: G.item_count(i) for i, n in costs}
                self.call(22503, {'iId': sid})
                self.assertEqual(S.own(sid)['iLevel'], level)
                for i, n in costs:
                    self.assertEqual(G.item_count(i), before[i] - n)
            self.unchanged(22503, {'iId': sid})

    def test_insufficient_cost_unknown_id_and_flush_failure_rollback(self):
        self.unchanged(22503, {'iId': 8001})
        self.unchanged(22503, {'iId': 9999})
        self.doc['items']['808001'] = 10
        with patch.object(G, 'flush', side_effect=OSError('injected save failure')):
            self.unchanged(22503, {'iId': 8001})

    def test_upgrade_stones_only_substitute_for_owned_soldier_fragments(self):
        S._new(8002)
        need = S.pairs(S.levels()[(8002, 2)]['m_ArmyUpgradeNeed'])[0][1]
        self.doc['items'].update({'808002': 2, '828002': need - 2})
        self.call(22503, {'iId': 8002})
        self.assertEqual(S.own(8002)['iLevel'], 2)
        self.assertEqual(G.item_count(828002), 0)
        self.doc.pop(S.KEY)
        self.doc['items']['828002'] = 1000
        self.unchanged(22503, {'iId': 8002})

    def test_twin_soldiers_share_level_and_do_not_generate_unusable_fragments(self):
        self.doc['items']['88055'] = 2
        _body, ctx = self.call(22501)
        self.assertEqual(S.own(8054), S.own(8055))
        self.assertEqual(G.item_count(808054), 10)
        self.assertEqual(G.item_count(808055), 0)
        self.assertEqual(ctx['soldier_changed'], [8054])
        self.unchanged(22509, {'iTeamIdx': 101, 'vSoldierTeam': [8054, 8055]})

    def test_bind_transfer_unbind_record_and_invalid_batch_atomicity(self):
        S._new(8001)
        S._new(8002)
        baseline = S.attributes(8001)
        self.call(22505, {'iSoldierId': 8001, 'iHeroId': 100001})
        self.assertGreater(S.attributes(8001)[7], baseline[7])
        self.call(22505, {'iSoldierId': 8002, 'iHeroId': 100001})
        self.assertEqual(S.own(8001)['iHeroSlot'], 0)
        self.unchanged(22591, {'vInfos': [
            {'uiSoldierId': 8001, 'uiHeroUId': 100001},
            {'uiSoldierId': 8002, 'uiHeroUId': 999999}]})
        self.call(22591, {'vInfos': [{'uiSoldierId': 8001, 'uiHeroUId': 100001}],
                         'bUsedRecordHero': True})
        self.assertTrue(S.own(8001)['bUsedRecordHero'])
        self.call(22505, {'iSoldierId': 8001, 'iHeroId': 0})
        self.assertEqual(S.attributes(8001), baseline)

    def test_team_save_roundtrip_and_unowned_duplicate_rejection(self):
        S._new(8001)
        S._new(8002)
        self.call(22509, {'iTeamIdx': 101, 'vSoldierTeam': [8001, 8002]})
        body, _ctx = self.call(22501)
        team = fields(body)[2].value[1][0].value
        self.assertEqual(next(f.value for f in team if f.tag == 0), 101)
        self.assertEqual(next(f.value[0] for f in team if f.tag == 1), 2)
        for ids in ([8001, 8001], [9999], [8003]):
            self.unchanged(22509, {'iTeamIdx': 101, 'vSoldierTeam': ids})
        self.call(22509, {'iTeamIdx': 101, 'vSoldierTeam': []})
        self.assertEqual(S.state()['teams']['101'], [])

    def test_summon_cost_count_history_and_hero_gacha_independence(self):
        self.doc['items']['8'] = 10
        body, ctx = self.call(30401, {'uiPoolId': 1, 'uiCount': 10})
        self.assertEqual(G.item_count(8), 0)
        self.assertEqual(fields(body)[1].value, 10)
        self.assertEqual(fields(body)[0].value[0], 10)
        self.assertEqual(self.doc['gacha']['total'], 77)
        self.assertEqual(S.lottery().get('lastCumId', 0), 0)
        history, _ctx = self.call(30405)
        self.assertGreater(len(history), 30)
        self.assertIn(0, fields(history))
        self.assertTrue(S.pushes(30401, ctx))
        self.assertFalse(S.pushes(30401, ctx))
        self.unchanged(30401, {'uiPoolId': 1, 'uiCount': 1})
        for pid, count in ((0, 1), (99999, 1), (1, 0), (1, 2), (1, 1000)):
            self.unchanged(30401, {'uiPoolId': pid, 'uiCount': count})

    def test_configured_summon_guarantee_and_draw_rollback(self):
        self.doc['items']['8'] = 2
        S.lottery()['pity'] = {'4': 199}
        body, _ctx = self.call(30401, {'uiPoolId': 1, 'uiCount': 1})
        self.assertEqual(S.lottery()['pity']['4'], 0)
        self.assertTrue(any(S.own(i) for i in (8020, 8027)))
        with patch.object(S, '_grant', side_effect=ValueError('injected reward failure')):
            self.unchanged(30401, {'uiPoolId': 1, 'uiCount': 1})

    def test_cumulative_threshold_once_only_and_preserved_legacy_claims(self):
        self.unchanged(30403)
        S.lottery()['num'] = 10
        self.call(30403)
        self.assertEqual(G.item_count(4), 5)
        self.unchanged(30403)
        S.lottery()['lastCumId'] = 2
        S.lottery()['num'] = 20
        self.unchanged(30403)

    def battle(self, sid, selected=None, ctx=None, success=True):
        ctx = {} if ctx is None else ctx
        ctx.pop('response_code', None)
        ctx['seq'] = ctx.get('seq', 0) + 1
        ctx['cs'] = P.enc_wrap(10603, {'iStageId': sid, 'iTeamId': 101,
                                      'vFightSoldier': selected or []})
        body, label = B.start(ctx, sid)
        self.assertEqual(not ctx.get('response_code'), success, label)
        return body, ctx

    def finish(self, sid, ctx, score=3, success=True):
        ctx.pop('response_code', None)
        uid = (ctx.get('fight') or {}).get('uid', 0)
        ctx['cs'] = P.enc_wrap(10605, {'stCS': {'iStageId': sid, 'iScore': score, 'iFightUid': uid}})
        body, label = B.finish(ctx, sid)
        self.assertEqual(not ctx.get('response_code'), success, label)
        return body

    def test_fixed_training_and_tower_battles_need_no_owned_heroes_or_soldiers(self):
        self.doc['heroes'] = []
        for sid in (6301001, 6601001, 7501001):
            body, ctx = self.battle(sid)
            info = fields(body)[1].value
            self.assertTrue(any(f.tag == 22 for f in info))
            self.assertTrue(any(f.tag == 9 for f in info))
            self.assertFalse(any(f.tag == 3 for f in info))
            self.finish(sid, ctx)
            self.assertEqual(G.stage_score(sid), 3)
        self.assertEqual(T.max_pass_layer(), 1)
        self.assertEqual([x['uiSoldierId'] for x in T.used_soldiers()], [8006, 8023])

    def test_tower_cannot_skip_layers_and_invalid_roster_is_atomic(self):
        before = copy.deepcopy(self.doc)
        self.battle(7501003, success=False)
        self.assertEqual(self.doc, before)
        self.battle(7501001, [9999], success=False)
        self.assertEqual(self.doc, before)

    def test_battle_loss_replay_and_first_rewards(self):
        _body, ctx = self.battle(7501001)
        self.finish(7501001, ctx, score=0)
        self.assertEqual(G.stage_score(7501001), 0)
        self.assertEqual(T.max_pass_layer(), 0)
        _body, ctx = self.battle(7501001)
        finish_cs = P.enc_wrap(10605, {'stCS': {'iStageId': 7501001, 'iScore': 3,
                                             'iFightUid': ctx['fight']['uid']}})
        self.finish(7501001, ctx)
        paid = copy.deepcopy(self.doc['items'])
        ctx['cs'] = finish_cs
        B.finish(ctx, 7501001)
        self.assertTrue(ctx['response_code'])
        self.assertEqual(paid, self.doc['items'])
        _body, ctx = self.battle(7501001)
        self.finish(7501001, ctx)
        self.assertEqual(paid, self.doc['items'])

    def test_owned_gve_stage_uses_saved_soldiers_not_normal_hero_team(self):
        self.doc['stages']['6601001'] = 3
        S._new(8001)
        S.state()['teams']['101'] = [8001]
        _body, ctx = self.battle(6601002)
        self.assertEqual(ctx['fight']['soldiers'], [{'uiSoldierId': 8001, 'uiLevel': 1}])
        self.finish(6601002, ctx)
        self.assertEqual(G.stage_score(6601002), 3)

    def test_battle_reward_failure_rolls_back_progress_pending_and_inventory(self):
        _body, ctx = self.battle(7501001)
        before = copy.deepcopy(self.doc)
        with patch.object(S, '_grant', side_effect=ValueError('injected reward failure')):
            self.finish(7501001, ctx, success=False)
        self.assertEqual(before, self.doc)
        self.assertIn('fight', ctx)

    def test_repeat_gve_daily_limit_is_shared_by_difficulties_and_resets(self):
        G.set_stage_score(6601010, 3)
        G.set_stage_score(6701001, 3)
        S._new(8001)
        S.state()['teams']['101'] = [8001]
        _body, ctx = self.battle(6701001)
        self.finish(6701001, ctx)
        self.battle(6701002, success=False)
        S.state()['daily']['day'] = '2000-01-01'
        self.battle(6701002)


if __name__ == '__main__':
    unittest.main()
