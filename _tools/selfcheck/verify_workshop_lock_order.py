"""Workshop transactions must not deadlock with daily mail or guild updates."""
import copy
import threading
import unittest
from unittest.mock import patch

import daily_resource_mail as mail
import equip_workshop as W
import gamedata as G
import union_service as guild


class TimedLock:
    def __init__(self, name, events, on_attempt=None):
        self.lock = threading.RLock()
        self.name, self.events, self.on_attempt = name, events, on_attempt

    def __enter__(self):
        if self.on_attempt:
            self.on_attempt()
        if not self.lock.acquire(timeout=2):
            raise TimeoutError('lock inversion: ' + self.name)
        self.events.append((threading.current_thread().name, self.name))
        return self

    def __exit__(self, *args):
        self.lock.release()


class WorkshopLockOrderTests(unittest.TestCase):
    def setUp(self):
        self.doc = {'currency': {'coin': 100}, 'equips': [], 'mail': []}
        self.events = []
        self.guild_lock = TimedLock('guild', self.events)
        self.player_lock = TimedLock('player', self.events)
        for item in (patch.object(guild, 'LOCK', self.guild_lock),
                     patch.object(G, '_lock', self.player_lock),
                     patch.object(G, 'doc', return_value=self.doc),
                     patch.object(G.state, 'transaction_snapshot',
                                  side_effect=lambda key, value: copy.deepcopy(value))):
            item.start()
            self.addCleanup(item.stop)
        self.flush = patch.object(G, 'flush').start()
        self.addCleanup(patch.stopall)

    def test_transaction_acquires_guild_before_player(self):
        with W.transaction({}):
            pass
        self.assertEqual([name for _, name in self.events[:2]], ['guild', 'player'])
        self.flush.assert_called_once_with()

    def test_daily_mail_overlap_does_not_block_enhancement(self):
        mail_has_guild = threading.Event()
        workshop_wants_guild = threading.Event()
        errors, completed = [], []

        def attempted():
            if threading.current_thread().name == 'workshop':
                workshop_wants_guild.set()
        self.guild_lock.on_attempt = attempted

        def background_mail():
            try:
                with guild.LOCK:
                    mail_has_guild.set()
                    if not workshop_wants_guild.wait(2):
                        raise TimeoutError('workshop did not reach guild lock')
                    mail.ensure_due(now=1795488000)
                completed.append('mail')
            except BaseException as exc:
                errors.append(repr(exc))

        def enhance():
            try:
                with W.transaction({}):
                    with guild.LOCK:
                        self.doc['currency']['coin'] -= 10
                completed.append('workshop')
            except BaseException as exc:
                errors.append(repr(exc))

        # Mail is already delivered, but the real worker still takes both locks
        # once per second to check its ledger, exactly as during normal play.
        cfg = mail.config()
        self.doc['scheduled_mail'] = {cfg['rule_id']: {'last_date': '2099-01-01'}}
        worker = threading.Thread(target=background_mail, name='mail', daemon=True)
        action = threading.Thread(target=enhance, name='workshop', daemon=True)
        worker.start()
        self.assertTrue(mail_has_guild.wait(2))
        action.start()
        action.join(6)
        worker.join(6)
        self.assertFalse(action.is_alive() or worker.is_alive(), 'worker deadlocked')
        self.assertEqual(errors, [])
        self.assertCountEqual(completed, ['mail', 'workshop'])
        self.assertEqual(self.doc['currency']['coin'], 90)

    def test_nested_guild_updates_remain_reentrant(self):
        with guild.LOCK:
            with W.transaction({}):
                with guild.LOCK, G._lock:
                    self.doc['currency']['coin'] -= 10
        self.assertEqual(self.doc['currency']['coin'], 90)

    def test_action_failure_restores_money_equipment_and_context(self):
        before, ctx = copy.deepcopy(self.doc), {'existing': [1]}
        with self.assertRaisesRegex(ValueError, 'injected'):
            with W.transaction(ctx):
                self.doc['currency']['coin'] -= 50
                self.doc['equips'].append({'uid': 1})
                ctx['equip_cost'] = [(1, -50)]
                raise ValueError('injected')
        self.assertEqual(self.doc, before)
        self.assertEqual(ctx, {'existing': [1]})
        self.flush.assert_not_called()

    def test_save_failure_restores_and_releases_both_locks(self):
        before, ctx = copy.deepcopy(self.doc), {}
        self.flush.side_effect = OSError('save failure')
        with self.assertRaisesRegex(OSError, 'save failure'):
            with W.transaction(ctx):
                self.doc['currency']['coin'] -= 20
                ctx['equip_push'] = {'update': [1]}
        self.assertEqual(self.doc, before)
        self.assertEqual(ctx, {})
        acquired = []
        def check():
            with guild.LOCK, G._lock:
                acquired.append(True)
        worker = threading.Thread(target=check, daemon=True)
        worker.start()
        worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(acquired, [True])


if __name__ == '__main__':
    unittest.main()
