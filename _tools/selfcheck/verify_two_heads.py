"""Two Heads lifecycle and protocol regressions; temporary saves only."""
import copy
import json
import os
from pathlib import Path
import time
import unittest
from unittest.mock import patch

import verify_guild_contract as G
import two_heads as T
from sdp import parse_struct

WIRES = []


class TwoHeadsTest(unittest.TestCase):
    def setUp(self):
        data = G.gd._defaults()
        data.update(heroes=[], items={}, equips=[], artifacts=[],
                    stages={'1003006': 3, '1008004': 3}, tutorial_mode=False, skip_stage1=False)
        p = patch.object(G.gd, '_D', data)
        p.start(); self.addCleanup(p.stop)
        G.gd.set_currency(diamond=10000, energy=1000)
        self.now = [1794288000]
        p = patch.object(G.us, 'now', side_effect=lambda: self.now[0])
        p.start(); self.addCleanup(p.stop)
        G.create('Twins test')
        G.us.union()['boss'].update(progress=8, killed=list(range(1,8)))
        self.hero = G.gd.add_hero(2001)
        G.gd.set_team(1, [[self.hero['iHeroId'],1,0]])
        self.uid = str(G.us.my_uid())

    def call(self, op, values=None, error=0):
        ctx = {}
        body, label = G.handlers.dispatch(op, cs=G.proto2.enc_wrap(op, values or {}), ctx=ctx)
        self.assertEqual(ctx.get('response_code', 0), error, label)
        fields, used = parse_struct(body)
        self.assertEqual(used, len(body))
        pushes = G.handlers.post_push(ctx, op)
        if not error:
            WIRES.append((op+1, body.hex()))
            WIRES.extend((code, raw.hex()) for code, raw, _ in pushes if code in (20366,20367,20368))
        return ctx, fields[0].value, pushes

    def begin(self):
        time.sleep(.003)
        ctx, fields, _ = self.call(10603, {'iStageId': 4601001,
            'vFightHeros': [{'iHeroId': self.hero['iHeroId'], 'iSquadId': 1}]})
        return ctx['fight']['uid'], fields

    def confirm(self, uid, damage, error=0, **extra):
        values = {'uiStageId': 4601001, 'uiBossId': 1, 'ulFightUid': uid,
                  'stBossData': {'iBossHp': damage},
                  'vHeroFight': [{'iHeroId': self.hero['iHeroId'], 'iBaseId': 2001, 'iPower': 999999999}]}
        values.update(extra)
        return self.call(21485, values, error)

    def seed_reward(self, damage=300000000, claimed=False):
        T.sync()
        row = T.record(1)
        row['damage'] = damage
        row['selfDamage'][self.uid] = damage
        row['members'][self.uid] = {'damage': damage, 'fightNum': 1, 'lastDamage': damage}
        if claimed:
            row['claimed'][self.uid] = True
        return row

    def protected_state(self):
        result = {key: G.gd.doc().get(key) for key in ('items','currency','heroes','stages','equips','artifacts')}
        result['twins'] = G.us.union()['twoHeads']
        return copy.deepcopy(result)

    def test_both_unlock_conditions_and_membership_are_enforced(self):
        G.us.union()['boss']['progress'] = 7
        self.call(10603, {'iStageId': 4601001}, error=3249)
        self.assertFalse(T.unlocked())
        self.assertEqual(T.info_map(), {})
        G.us.union()['boss']['progress'] = 8
        G.gd.doc()['stages'].pop('1008004')
        self.call(21487, {'uiBossId': 1}, error=3249)
        self.assertEqual(G.gd.item_count(84), 0)
        G.gd.doc()['stages']['1008004'] = 1
        self.call(21487, {'uiBossId': 1})
        self.assertEqual(G.gd.item_count(84), 1)
        G.us.union()['id'] = 0
        self.call(21489, {'uiBossId': 1}, error=3227)

    def test_stale_refresh_time_and_weekly_allowance_recover_once(self):
        G.us.union()['twoHeads']['refreshTime'] = 1794128128
        self.call(21401)
        self.assertEqual(G.gd.item_count(84), 1)
        self.assertEqual(G.us.union()['twoHeads']['refreshTime'], T.end_time())
        G.gd.spend_item(84, 1)
        for _ in range(3): self.call(21487, {'uiBossId': 1})
        self.assertEqual(G.gd.item_count(84), 0)
        self.now[0] = T.end_time()+1
        self.call(21487, {'uiBossId': 1})
        self.assertEqual(G.gd.item_count(84), 1)

    def test_banked_tickets_are_not_erased(self):
        G.gd.add_item(84, 4)
        self.call(21401)
        self.assertEqual(G.gd.item_count(84), 4)
        self.now[0] = T.end_time()+1
        self.call(21487)
        self.assertEqual(G.gd.item_count(84), 4)

    def test_entry_sends_real_hp_without_spending(self):
        uid, fields = self.begin()
        self.assertEqual(G.gd.item_count(84), 1)
        pending = G.us.union()['twoHeads']['pending'][str(uid)]
        self.assertEqual(pending['hp'], 450000000000)
        self.assertEqual(pending['heroes'], [self.hero['iHeroId']])
        info = next(f.value for f in fields if f.tag == 1)
        boss = next(f.value for f in info if f.tag == 6)
        self.assertTrue(boss)
        self.assertEqual(T.record(1)['damage'], 0)

    def test_actual_damage_not_power_and_duplicate_confirmation_denied(self):
        uid, _ = self.begin()
        self.confirm(uid, 12345678)
        self.assertEqual(T.record(1)['damage'], 12345678)
        self.assertEqual(G.gd.item_count(84), 0)
        self.confirm(uid, 12345678, error=1358)
        self.assertEqual(T.record(1)['damage'], 12345678)
        self.assertEqual(G.gd.stage_score(4601001), 0)

    def test_finish_is_preview_and_confirm_must_match(self):
        uid, _ = self.begin()
        self.call(10605, {'stCS': {'iStageId': 4601001, 'iFightUid': uid, 'iScore': 3,
                                  'stBossData': {'iBossHp': 45000000}}})
        self.assertEqual(T.record(1)['damage'], 0)
        self.assertEqual(G.gd.item_count(84), 1)
        self.confirm(uid, 10, error=3201)
        self.confirm(uid, 45000000)
        self.assertEqual(T.record(1)['damage'], 45000000)

    def test_forged_stage_boss_fight_and_hp_rejected_without_charge(self):
        self.confirm(123, 999, error=3201)
        uid, _ = self.begin()
        self.confirm(uid, 1, error=3201, uiBossId=2)
        self.confirm(uid, 1, error=3201, uiStageId=4601002)
        self.confirm(uid, 450000000001, error=3201)
        self.confirm(uid, -1, error=3201)
        self.assertEqual(G.gd.item_count(84), 1)
        self.assertEqual(T.record(1)['damage'], 0)

    def test_zero_damage_consumes_one_legitimate_attempt(self):
        uid, _ = self.begin()
        self.confirm(uid, 0)
        self.assertEqual(T.record(1)['damage'], 0)
        self.assertEqual(G.gd.item_count(84), 0)
        self.call(21489, {'uiBossId': 1}, error=1200)

    def test_modern_total_and_remaining_health(self):
        uid, _ = self.begin()
        self.confirm(uid, 0, stBossData={'iBossTotalHp': 450000000000, 'iBossRemainHp': 449000000000})
        self.assertEqual(T.record(1)['damage'], 1000000000)

    def test_daily_refresh_does_not_reset_battle_damage_or_ticket_usage(self):
        uid, _ = self.begin()
        self.confirm(uid, 12345678)
        self.now[0] += 86400
        self.call(21487)
        self.assertEqual(T.record(1)['damage'], 12345678)
        self.assertEqual(G.gd.item_count(84), 0)
        self.assertEqual(T.record(1)['members'][self.uid]['fightNum'], 1)

    def test_expired_and_foreign_guild_results_rejected(self):
        uid, _ = self.begin()
        G.us.union()['twoHeads']['pending'][str(uid)]['guild'] += 1
        self.confirm(uid, 123, error=3201)
        G.us.union()['twoHeads']['pending'][str(uid)]['guild'] = G.us.union()['id']
        self.now[0] = T.end_time()+1
        self.confirm(uid, 123, error=3201)

    def test_reward_is_one_highest_tier_with_three_distinct_extra_draws(self):
        self.seed_reward(1050000000)
        self.call(21489, {'uiBossId': 1})
        row = T.record(1)
        receipt = row['receipts'][self.uid]
        self.assertEqual(receipt['tier'], 6)
        self.assertEqual(len(receipt['additional']), 3)
        self.assertEqual(len({i for i,n in receipt['additional']}), 3)
        self.assertEqual(len(receipt['items']), 22)
        self.assertFalse(any(9401 <= i <= 9612 for i,n in receipt['items']))
        self.assertTrue(row['claimed'][self.uid])
        before = G.economy()
        self.call(21489, {'uiBossId': 1}, error=1200)
        self.assertEqual(G.economy(), before)

    def test_nonexistent_reward_boss_cannot_use_another_boss_damage(self):
        self.seed_reward(5000000000)
        before = self.protected_state()
        self.call(21489, {'uiBossId': 2}, error=3201)
        self.assertEqual(self.protected_state(), before)

    def test_reward_failure_rolls_back_all_items_and_claim_state(self):
        self.seed_reward()
        before = self.protected_state()
        original = G.S.grant
        def interrupted(ctx, rewards):
            original(ctx, rewards)
            raise RuntimeError('interrupted delivery')
        with patch.object(G.S, 'grant', side_effect=interrupted):
            self.call(21489, {'uiBossId': 1}, error=3201)
        self.assertEqual(self.protected_state(), before)

    def test_previous_week_unclaimed_reward_can_be_claimed_only_once(self):
        self.seed_reward()
        self.now[0] = T.end_time()+1
        self.call(21487)
        self.assertEqual(T.record(1)['damage'], 0)
        self.call(21489, {'uiBossId': 1})
        self.assertTrue(T.previous_record(1)['claimed'][self.uid])
        self.call(21489, {'uiBossId': 1}, error=1200)

    def test_login_contains_native_member_map_and_claim_boolean(self):
        self.seed_reward(claimed=True)
        _, fields, pushes = self.call(21401)
        members = next(f for f in fields if f.tag == 1)
        member = members.value[1][0].value
        two = next(f for f in member if f.tag == 8)
        values = two.value[1][1].value
        self.assertEqual(next(f.value for f in values if f.tag == 5), 1)
        self.assertEqual(next(f.value for f in values if f.tag == 1), 300000000)
        self.assertTrue(any(code == 20367 for code,_,_ in pushes))

    def test_claim_and_damage_survive_save_reload(self):
        self.seed_reward()
        self.call(21489, {'uiBossId': 1})
        receipt = copy.deepcopy(T.record(1)['receipts'][self.uid])
        G.gd.flush()
        G.state.load()
        G.gd._D = None
        G.gd.load()
        self.assertEqual(T.record(1)['receipts'][self.uid], receipt)
        self.call(21489, {'uiBossId': 1}, error=1200)

    def test_display_maps_cannot_bypass_formal_entry(self):
        for sid in T.display_stages():
            self.call(10603, {'iStageId': sid}, error=3256)

    def test_old_unclaimed_week_survives_multiple_week_rollovers_and_reload(self):
        self.seed_reward()
        for _ in range(3):
            self.now[0] = T.end_time()+1
            self.call(21487)
        self.assertIsNotNone(T.reward_record(1))
        self.call(21489, {'uiBossId': 1})
        G.gd.flush(); G.state.load(); G.gd._D = None; G.gd.load()
        self.call(21489, {'uiBossId': 1}, error=1200)

    def test_claimed_previous_week_cannot_create_a_false_reward_redpoint(self):
        self.seed_reward(claimed=True)
        self.now[0] = T.end_time()+1
        self.call(21487)
        T.record(1)['selfDamage'][self.uid] = 10
        self.assertEqual(T.member_data(1)['ulPrevDamageNum']['value'], 0)
        self.assertIsNone(T.reward_record(1))

    def test_duplicate_base_heroes_cannot_enter_across_two_teams(self):
        duplicate = G.gd.add_hero(2001)
        G.gd.set_team(4601001, [[self.hero['iHeroId'],1,0], [duplicate['iHeroId'],2,0]])
        self.call(10603, {'iStageId': 4601001, 'iTeamId': 4601001}, error=3256)

    def test_legacy_damage_claims_and_spent_weekly_attempt_are_preserved(self):
        root = G.us.union()['twoHeads']
        root.clear()
        root.update(bossId=1, damage=300000000, selfDamage={self.uid: 300000000},
                    members={self.uid: {'damage': 300000000, 'fightNum': 1}}, selfReward={'1': [1,2,3]})
        self.call(21401)
        self.assertEqual(T.record(1)['damage'], 300000000)
        self.assertTrue(T.record(1)['claimed'][self.uid])
        self.assertEqual(G.gd.item_count(84), 0)
        self.call(21489, {'uiBossId': 1}, error=1200)

    def test_missing_health_struct_cannot_consume_a_ticket(self):
        uid, _ = self.begin()
        self.call(21485, {'uiStageId': 4601001, 'uiBossId': 1, 'ulFightUid': uid}, error=3201)
        self.assertEqual(G.gd.item_count(84), 1)
        self.assertEqual(T.record(1)['damage'], 0)

    def test_old_parallel_reservation_cannot_overwrite_new_hp(self):
        first, _ = self.begin()
        second, _ = self.begin()
        G.gd.add_item(84, 1)
        self.confirm(first, 500)
        self.confirm(second, 1000, error=3201)
        self.assertEqual(T.record(1)['damage'], 500)
        self.assertEqual(G.gd.item_count(84), 1)

    def test_rank_uses_recorded_damage_and_fights(self):
        uid, _ = self.begin()
        self.confirm(uid, 1234567)
        self.call(21491, {'uiBossId': 1})
        self.call(21491, {'uiBossId': 2}, error=3201)

    def test_selected_two_team_slot_and_best_record_keep_squads(self):
        second = G.gd.add_hero(2015)
        G.gd.set_team(4601001, [[self.hero['iHeroId'],1,0], [second['iHeroId'],2,0]])
        G.gd.set_team(1, [[self.hero['iHeroId'],1,0]])
        ctx, fields, _ = self.call(10603, {'iStageId': 4601001, 'iTeamId': 4601001})
        uid = ctx['fight']['uid']
        team = G.us.union()['twoHeads']['pending'][str(uid)]['honor_team']
        self.assertEqual([m['iSquadId'] for m in team], [1,2])
        self.confirm(uid, 123)
        import best_records
        best = best_records.store()['4601001']
        self.assertEqual(best['_fight_uid'], uid)
        self.assertEqual([m['iSquadId'] for m in best['vFightHero']], [1,2])


if __name__ == '__main__':
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(TwoHeadsTest)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    path = os.environ.get('WOR_TWO_HEADS_WIRE_OUT')
    if path:
        Path(path).write_text(json.dumps(WIRES) + '\n', encoding='ascii')
    raise SystemExit(not result.wasSuccessful())
