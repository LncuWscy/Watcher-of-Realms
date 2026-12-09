"""Official PhaseQuest stamina uses the current quest day, not an opening baseline."""
import copy
from datetime import datetime, timedelta, timezone
import json
import os
import unittest
from unittest.mock import patch

import gamedata as G
import newbie_official as N
import questengine as Q
import quest_handlers as H
import quest_taps as T


ZONE = timezone(timedelta(hours=8))


class LocalDateTime(datetime):
    @classmethod
    def fromtimestamp(cls, value, tz=None):
        return super().fromtimestamp(value, ZONE).replace(tzinfo=None)


class NewbieEnergyTests(unittest.TestCase):
    def setUp(self):
        self.clock = int(datetime(2026, 11, 23, 1, tzinfo=ZONE).timestamp())
        self.player = copy.deepcopy(G._defaults())
        self.player['stages']['1001009'] = 3
        self.player['stages'][str(N.CONFIG['activities'][str(N.TRIAL)]['common']['iPassStage'])] = 3
        begin = N.midnight(self.clock) - 6 * 86400
        self.player['official_newbie_activities'] = {
            'start': begin, 'phase_open': {
                str(day): {'time': begin + (day - 1) * 86400,
                           'baseline': {}, 'actions': {}, 'seen': []}
                for day in range(1, 8)},
            'phase_claimed': [], 'sign_logins': [], 'sign_claimed': [],
            'big_claimed': False, 'source_version': 1}
        self.phase = self.player['official_newbie_activities']['phase_open']['7']
        self.phase['time'] = self.clock
        for item in (patch.object(G, '_D', self.player), patch.object(G, 'flush'),
                     patch.object(N, 'now', lambda: self.clock),
                     patch.object(Q.time, 'time', lambda: self.clock),
                     patch.object(Q, 'datetime', LocalDateTime),
                     patch.dict(Q._TICK, at=0, p=None, clear=True),
                     patch.object(T, '_REAL_ENERGY', False),
                     patch.object(T, '_QE', Q),
                     patch.dict(os.environ, WOR_QUEST_RESET_HOUR='5', WOR_FREE_ENTRY='0',
                                WOR_INF='0', WOR_INF_ENERGY='0', WOR_STAGE_ENERGY='1')):
            item.start()
            self.addCleanup(item.stop)

    def spend(self, amount):
        self.assertTrue(Q.track('energy_spend', amount, stage_id=4008019))

    def condition(self):
        return N.quest_conditions(1320032)[0]

    def test_real_seventh_day_configuration(self):
        self.assertEqual(N.TASK_DAYS[1320032], 7)
        self.assertEqual(self.condition()['target'], 200)
        self.assertEqual(self.condition()['key'], 'energy_spend')

    def test_opening_day_baseline_must_not_erase_today(self):
        self.spend(200)
        self.phase['baseline']['10304'] = 200
        self.assertEqual(self.condition()['cur'], 200)
        self.assertTrue(self.condition()['ok'])

    def test_midnight_open_then_five_am_reset_does_not_subtract_yesterday(self):
        self.spend(1000)
        self.phase['baseline']['10304'] = 1000
        self.clock += 5 * 3600
        self.spend(200)
        self.assertEqual(Q.counter('energy_spend', None, 'p'), 1200)
        self.assertEqual(self.condition()['cur'], 200)
        self.assertTrue(self.condition()['ok'])

    def test_two_hundred_spent_before_panel_open_counts(self):
        self.spend(200)
        self.phase['time'] += 300
        self.phase['baseline']['10304'] = 200
        self.clock += 600
        self.assertTrue(self.condition()['ok'])

    def test_199_is_not_complete(self):
        self.spend(199)
        self.assertEqual(self.condition()['cur'], 199)
        self.assertFalse(self.condition()['ok'])

    def test_exactly_200_is_complete(self):
        self.spend(200)
        self.assertTrue(self.condition()['ok'])

    def test_more_than_200_is_complete(self):
        self.spend(220)
        self.assertTrue(self.condition()['ok'])

    def test_unclaimed_daily_progress_resets_at_quest_reset(self):
        self.spend(200)
        self.clock += 5 * 3600
        self.assertEqual(self.condition()['cur'], 0)
        self.assertFalse(self.condition()['ok'])

    def test_next_calendar_midnight_is_not_an_extra_reset(self):
        self.clock += 5 * 3600
        self.spend(200)
        self.clock = int(datetime(2026, 11, 24, 1, tzinfo=ZONE).timestamp())
        self.assertTrue(self.condition()['ok'])

    def test_permanent_history_does_not_complete_a_new_daily_counter(self):
        self.spend(2000)
        self.clock += 86400
        self.assertEqual(self.condition()['cur'], 0)

    def test_existing_baseline_survives_reload_but_no_longer_erases_progress(self):
        self.spend(200)
        self.phase['baseline']['10304'] = 4000
        self.player = json.loads(json.dumps(self.player))
        with patch.object(G, '_D', self.player):
            self.assertTrue(self.condition()['ok'])
            self.assertEqual(self.player['official_newbie_activities']['phase_open']['7']
                             ['baseline']['10304'], 4000)

    def test_expired_activity_does_not_become_claimable(self):
        self.spend(200)
        self.clock = self.player['official_newbie_activities']['start'] + 14 * 86400
        self.assertFalse(self.condition()['ok'])

    def test_other_phase_counters_still_subtract_their_opening_baseline(self):
        qid = 1320033
        self.phase['baseline']['19600'] = 10
        Q.track('arena_result', 12, result=1)
        self.assertEqual(N.quest_conditions(qid)[0]['cur'], 2)
        self.assertFalse(N.quest_conditions(qid)[0]['ok'])

    def test_real_currency_spend_is_counted_once(self):
        self.player['currency']['energy'] = 1000
        self.assertTrue(G.spend_currency(energy=200))
        self.assertEqual(self.condition()['cur'], 200)
        T.emit('stage_enter', stage_id=4008019)
        self.assertEqual(self.condition()['cur'], 200)

    def test_failed_currency_spend_does_not_progress(self):
        self.player['currency']['energy'] = 199
        self.assertFalse(G.spend_currency(energy=200))
        self.assertEqual(self.condition()['cur'], 0)

    def test_status_and_client_progress_are_complete(self):
        self.spend(200)
        self.phase['baseline']['10304'] = 3000
        status = Q.status(1320032)
        self.assertEqual(status['state'], Q.ST_DONE)
        self.assertEqual(status['steps'], [200])
        row = H.quest_row(status)
        self.assertTrue(row)

    def test_query_does_not_grant_rewards_or_change_real_inventory(self):
        self.spend(200)
        before = copy.deepcopy({k: self.player[k] for k in
                                ('heroes', 'items', 'currency', 'equips', 'artifacts')})
        for _ in range(3):
            self.assertTrue(self.condition()['ok'])
        self.assertEqual(before, {k: self.player[k] for k in before})


if __name__ == '__main__':
    unittest.main()
