"""Regression tests for equipment-secret-dungeon entry ticket handling."""
import unittest
from unittest.mock import patch
import copy
import time

import equip_dungeon as D
import feature_gates


class EntryTicketTest(unittest.TestCase):
    def test_rejection_log_retains_reason_and_rolls_back_changes(self):
        player = {'items': {'215': 1}}
        ctx = {'seq': 80}

        def denied(ctx):
            player['items']['215'] = 0
            ctx['fight'] = {'stage': 5009001}
            D.require_entry(False, 1200, 'period challenge limit reached: 100/100')

        before = copy.deepcopy(player)
        with patch.object(D.gamedata, 'doc', return_value=player), \
                patch.object(D.gamedata, 'flush'):
            body, label = D.guarded(10603, denied)(ctx)
        self.assertIn('period challenge limit reached: 100/100', label)
        self.assertEqual(player, before)
        self.assertEqual(ctx, {'seq': 80, 'response_code': 1200})

    def test_shared_entry_failure_preserves_its_code_and_reason(self):
        ctx = {'cs': D.proto2.enc_wrap(10603, {'iStageId': 5009001, 'iTeamId': 101})}

        def rejected(ctx):
            ctx['response_code'] = 3249
            return b'', 'specific original entry failure'

        with patch.object(D, 'gate', return_value={'m_ID': 42}), \
                self.assertRaises(D.S.GuildError) as raised:
            D.start(ctx, rejected)
        self.assertEqual(raised.exception.code, 3249)
        self.assertIn('specific original entry failure', raised.exception.reason)

    def test_all_configured_equipment_stages_skip_only_the_marlik_gate(self):
        with patch.object(feature_gates, 'has_marlik_slab', return_value=False):
            count = 0
            for start, end in feature_gates.MARLIK_TRIAL_STAGE_RANGES:
                for sid in range(start, end + 1):
                    if D.chapter(sid):
                        self.assertIsNone(feature_gates.stage_entry_denial(sid))
                        count += 1
            self.assertGreater(count, 0)

    def test_non_equipment_legacy_trial_still_checks_slab(self):
        with patch.object(feature_gates, 'has_marlik_slab', return_value=False), \
                patch.object(D.cfg469, 'stage', return_value={'m_ChapterId': 8301}), \
                patch.object(feature_gates, 'expedition_stage_locked', return_value=False):
            self.assertIsNotNone(feature_gates.stage_entry_denial(5009001))

    def test_missing_ticket_falls_back_to_free_entry(self):
        with patch.object(D.free_entry, 'ticket_free', return_value=False), \
                patch.object(D.E, 'chapter_ticket', return_value=0):
            self.assertEqual(D.entry_ticket(3012), 0)

    def test_global_free_ticket_mode_does_not_look_up_inventory(self):
        with patch.object(D.free_entry, 'ticket_free', return_value=True), \
                patch.object(D.E, 'chapter_ticket', side_effect=AssertionError('unexpected lookup')):
            self.assertEqual(D.entry_ticket(3012), 0)

    def test_existing_chapter_or_permanent_ticket_is_recorded(self):
        for item_id in (216, 214):
            with self.subTest(item_id=item_id), \
                    patch.object(D.free_entry, 'ticket_free', return_value=False), \
                    patch.object(D.E, 'chapter_ticket', return_value=item_id):
                self.assertEqual(D.entry_ticket(3012), item_id)

    def test_chapter_or_permanent_ticket_allows_fight_and_sweep(self):
        for chapter, sid in ((3011, 5009001), (3012, 5009101), (3013, 5009201)):
            with self.subTest(chapter=chapter):
                period = {'m_ID': 42, 'iBeginTime': 100, 'iEndTime': 2000,
                          'iChapterList': [chapter]}
                stage = {'m_ChapterId': chapter, 'm_PreStageId': [],
                         'm_PreStageOrConditions': 0}
                with patch.object(D.E, 'is_open', return_value=True), \
                        patch.object(D.E, 'current_period', return_value=period), \
                        patch.object(D.us, 'now', return_value=1000), \
                        patch.object(D.cfg469, 'stage', return_value=stage), \
                        patch.object(D.E, '_pre_ids', return_value=[]), \
                        patch.object(D.E, 'challenge_left', return_value=7845), \
                        patch.object(D.free_entry, 'ticket_free', return_value=False), \
                        patch.object(D.E, 'chapter_ticket', return_value=214), \
                        patch.object(D.gamedata, 'stage_score', return_value=3):
                    self.assertIs(D.gate(sid, 0), period)
                    self.assertIs(D.gate(sid, 2), period)

    def test_missing_ticket_is_rejected_unless_free_entry_is_enabled(self):
        period = {'m_ID': 42, 'iBeginTime': 100, 'iEndTime': 2000,
                  'iChapterList': [3012]}
        stage = {'m_ChapterId': 3012, 'm_PreStageId': [],
                 'm_PreStageOrConditions': 0}
        base = [patch.object(D.E, 'is_open', return_value=True),
                patch.object(D.E, 'current_period', return_value=period),
                patch.object(D.us, 'now', return_value=1000),
                patch.object(D.cfg469, 'stage', return_value=stage),
                patch.object(D.E, '_pre_ids', return_value=[]),
                patch.object(D.E, 'challenge_left', return_value=7845),
                patch.object(D.E, 'chapter_ticket', return_value=0)]
        with base[0], base[1], base[2], base[3], base[4], base[5], base[6], \
                patch.object(D.free_entry, 'ticket_free', return_value=False), \
                self.assertRaises(D.S.GuildError):
            D.gate(5009101, 0)

        with base[0], base[1], base[2], base[3], base[4], base[5], base[6], \
                patch.object(D.free_entry, 'ticket_free', return_value=True):
            self.assertIs(D.gate(5009101, 0), period)

    def test_chapter_and_limit_gates_are_unchanged(self):
        period = {'m_ID': 42, 'iBeginTime': 100, 'iEndTime': 2000,
                  'iChapterList': [3011]}
        stage = {'m_ChapterId': 3012, 'm_PreStageId': [],
                 'm_PreStageOrConditions': 0}
        with patch.object(D.E, 'is_open', return_value=True), \
                patch.object(D.E, 'current_period', return_value=period), \
                patch.object(D.us, 'now', return_value=1000), \
                patch.object(D.cfg469, 'stage', return_value=stage), \
                self.assertRaises(D.S.GuildError):
            D.gate(5009101, 0)

        period['iChapterList'] = [3012]
        with patch.object(D.E, 'is_open', return_value=True), \
                patch.object(D.E, 'current_period', return_value=period), \
                patch.object(D.us, 'now', return_value=1000), \
                patch.object(D.cfg469, 'stage', return_value=stage), \
                patch.object(D.E, '_pre_ids', return_value=[]), \
                patch.object(D.E, 'challenge_left', return_value=0), \
                self.assertRaises(D.S.GuildError):
            D.gate(5009101, 0)


class PeriodSettlementTest(unittest.TestCase):
    def setUp(self):
        import handlers
        self.handlers = handlers
        keep = D.free_entry.paid_mode()
        self.addCleanup(D.free_entry.restore, keep)
        data = D.gamedata._defaults()
        data.update(heroes=[], teams={}, items={}, equips=[], artifacts=[],
                    stages={str(s): 3 for s in (4006018, 4007018, 4008018, 5009001)},
                    tutorial_mode=False, skip_stage1=False)
        saved = patch.object(D.gamedata, '_D', data)
        saved.start()
        self.addCleanup(saved.stop)
        clock = patch.object(D.us, 'now', return_value=1795180000)
        clock.start()
        self.addCleanup(clock.stop)
        hero = D.gamedata.add_hero(2001)
        hero.update(iLevel=60, iStarLevel=6, iSublimLevel=6)
        D.gamedata.set_team(1, [[hero['iHeroId'], 1, 0]])
        D.gamedata.set_currency(energy=1000, coin=10000, diamond=1000)
        D.gamedata.add_item(215, 13)
        D.E.sync_period()
        D.us.equip_secret()['challengeTimes'] = 99

    def call(self, op, values, ctx=None, code=0):
        from sdp import parse_struct
        ctx = {} if ctx is None else ctx
        ctx.pop('response_code', None)
        raw, label = self.handlers.dispatch(op, seq=0,
            cs=D.proto2.enc_wrap(op, values), ctx=ctx)
        self.assertEqual(ctx.get('response_code', 0), code, label)
        fields, length = parse_struct(raw)
        self.assertEqual(length, len(raw))
        return ctx, fields, raw

    def begin(self):
        time.sleep(.003)
        return self.call(10603, {'iStageId': 5009001, 'iTeamId': 1, 'iFightSceneType': 2})[0]

    def finish(self, ctx, code=0):
        return self.call(10605, {'stCS': {'iStageId': 5009001,
            'iFightUid': ctx['fight']['uid'], 'iScore': 3}, 'iFightSceneType': 2}, ctx, code)

    def resources(self):
        return copy.deepcopy(({k: D.gamedata.doc().get(k) for k in
            ('heroes', 'items', 'equips', 'artifacts', 'currency', 'stages')}, D.us.equip_secret()))

    def count_map(self, fields, tag):
        values = next(f.value[1] for f in fields if f.tag == tag)
        return {k.value: v.value for k, v in zip(values[::2], values[1::2])}

    def expected_counts(self, used):
        import faction_trial_limits
        return {**dict.fromkeys(faction_trial_limits.chapters(), 0),
                3011: used, 3012: used, 3013: used}

    def test_last_clear_sends_100_for_all_shared_chapters_and_duplicate_is_identical(self):
        ctx = self.begin()
        _, fields, raw = self.finish(ctx)
        info = next(f.value for f in fields[0].value if f.tag == 1)
        self.assertEqual(self.count_map(info, 25), self.expected_counts(100))
        self.assertEqual(D.E.challenge_used(), 100)
        self.assertEqual(D.gamedata.item_count(215), 12)
        before = self.resources()
        self.assertEqual(self.finish(ctx)[2], raw)
        self.assertEqual(self.resources(), before)

    def test_initial_and_restart_at_100_do_not_spend_keys_or_create_rewards(self):
        D.us.equip_secret()['challengeTimes'] = 100
        before = self.resources()
        for op in (10603, 10617):
            self.call(op, {'iStageId': 5009001, 'iTeamId': 1, 'iFightSceneType': 2}, code=1200)
            self.assertEqual(self.resources(), before)

    def test_failed_reward_rolls_back_advanced_count_then_retry_succeeds(self):
        import equip_store
        ctx = self.begin()
        before = self.resources()
        with patch.object(equip_store, 'create', side_effect=RuntimeError('injected reward failure')):
            self.finish(ctx, code=3201)
        self.assertEqual(self.resources(), before)
        self.assertEqual(D.E.challenge_used(), 99)
        self.finish(ctx)
        self.assertEqual(D.E.challenge_used(), 100)

    def test_login_serializer_emits_actual_typed_count_not_empty_map(self):
        import role_init_v2
        from sdp import parse_struct
        values = D.E.fields_for_role_init()
        payload, emitted = role_init_v2.build_payload(values, include_empty_structs=False)
        fields, length = parse_struct(b'\x70' + payload + b'\x80')
        self.assertEqual(self.count_map(fields[0].value, 87), self.expected_counts(99))

    def test_old_period_count_is_not_reused_and_other_chapters_not_overwritten(self):
        D.us.equip_secret()['periodId'] = 0
        self.assertEqual(D.E.chapter_challenge_counts(), self.expected_counts(0))


if __name__ == '__main__':
    unittest.main(verbosity=2)
