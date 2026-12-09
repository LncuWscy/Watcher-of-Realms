"""Save isolation, rollback and single-pass sweep transport regressions."""
import ast
import copy
import json
import os
from pathlib import Path
import socket
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import equip_workshop
import gamedata
import quest_progress
import questengine
import state
from sdp import parse_struct, r_varint, w_sbeg, w_send, w_pos, w_str, T_SBEG, T_POS, T_NEG, T_F32, T_F64, T_STR


class SaveSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.saved = {'player': {'heroes': [{'uid': 1, 'attrs': [2, 3]}],
                                'quests': {'day': {'a': 5}, 'permanent': {'b': 7}},
                                'currency': {'coin': 100}}}
        for p in (patch.object(state, '_data', self.saved), patch.object(state, '_loaded', True),
                  patch.object(state, '_dirty', False), patch.object(state, '_last_save', 0)):
            p.start()
            self.addCleanup(p.stop)

    def test_small_update_reuses_only_private_unchanged_branches(self):
        before = self.saved['player']
        incoming = copy.deepcopy(before)
        incoming['quests']['day']['a'] += 1
        self.assertTrue(state.set_if_changed('player', incoming))
        after = self.saved['player']
        self.assertIs(after['heroes'], before['heroes'])
        self.assertIs(after['quests']['permanent'], before['quests']['permanent'])
        self.assertIsNot(after['quests']['day'], incoming['quests']['day'])
        incoming['quests']['day']['a'] = 999
        incoming['heroes'][0]['attrs'].append(99)
        self.assertEqual(after['quests']['day']['a'], 6)
        self.assertEqual(after['heroes'][0]['attrs'], [2, 3])
        self.assertEqual(before['quests']['day']['a'], 5)

    def test_list_edits_append_delete_and_nested_values_are_isolated(self):
        incoming = copy.deepcopy(self.saved['player'])
        incoming['heroes'][0]['attrs'][1] = 20
        incoming['heroes'].append({'uid': 2, 'attrs': [8]})
        state.set_if_changed('player', incoming)
        expected = copy.deepcopy(incoming)
        incoming['heroes'][1]['attrs'].append(9)
        self.assertEqual(state.get('player'), expected)
        expected['heroes'].pop(0)
        state.set_if_changed('player', expected)
        self.assertEqual(state.get('player')['heroes'], [{'uid': 2, 'attrs': [8]}])

    def test_unchanged_value_does_not_dirty_or_copy(self):
        with patch.object(state.copy, 'deepcopy', side_effect=AssertionError('unneeded copy')):
            self.assertFalse(state.set_if_changed('player', self.saved['player']))
        self.assertFalse(state._dirty)

    def test_read_only_rollback_snapshot_survives_future_commits(self):
        incoming = copy.deepcopy(self.saved['player'])
        frozen = state.transaction_snapshot('player', incoming)
        self.assertIs(frozen['heroes'], self.saved['player']['heroes'])
        incoming['quests']['day']['a'] = 9
        state.set_if_changed('player', incoming)
        self.assertEqual(frozen['quests']['day']['a'], 5)
        incoming['heroes'][0]['attrs'][0] = 100
        self.assertEqual(frozen['heroes'][0]['attrs'], [2, 3])

    def test_workshop_error_restores_data_without_aliasing_private_save(self):
        doc = copy.deepcopy(self.saved['player'])
        ctx = {'before': [1]}
        with patch.object(gamedata, 'doc', return_value=doc), patch.object(gamedata, 'flush'):
            with self.assertRaisesRegex(ValueError, 'rollback'):
                with equip_workshop.transaction(ctx):
                    doc['currency']['coin'] = 0
                    doc['heroes'][0]['attrs'].append(99)
                    ctx['before'].append(2)
                    raise ValueError('rollback')
        self.assertEqual(doc, self.saved['player'])
        self.assertEqual(ctx, {'before': [1]})
        doc['heroes'][0]['attrs'].append(50)
        self.assertEqual(self.saved['player']['heroes'][0]['attrs'], [2, 3])

    def test_compact_save_is_valid_and_still_fsyncs_and_atomically_replaces(self):
        self.saved['player']['name'] = '\u8bd5\u70bc'
        with tempfile.TemporaryDirectory(prefix='wor_save_perf_') as folder:
            target = Path(folder) / 'save.json'
            with patch.object(state, 'SAVE_PATH', str(target)), \
                    patch.object(state.os, 'replace', wraps=os.replace) as replace, \
                    patch.object(state.os, 'fsync', wraps=os.fsync) as sync:
                state.save()
            self.assertEqual(json.loads(target.read_text(encoding='utf-8')), self.saved)
            replace.assert_called_once_with(str(target) + '.tmp', str(target))
            self.assertGreaterEqual(sync.call_count, 1)
            self.assertNotIn('\n  ', target.read_text(encoding='utf-8'))

    def test_failed_replace_preserves_old_file_and_dirty_state(self):
        with tempfile.TemporaryDirectory(prefix='wor_save_perf_') as folder:
            target = Path(folder) / 'save.json'
            target.write_text('{"old":true}', encoding='utf-8')
            with patch.object(state, 'SAVE_PATH', str(target)), \
                    patch.object(state.os, 'replace', side_effect=OSError('blocked')):
                with self.assertRaises(OSError):
                    state.save()
            self.assertEqual(json.loads(target.read_text(encoding='utf-8')), {'old': True})
            self.assertTrue(state._dirty)

    def test_update_during_disk_write_remains_dirty_for_next_save(self):
        with tempfile.TemporaryDirectory(prefix='wor_save_perf_') as folder:
            target = Path(folder) / 'save.json'
            real_sync = os.fsync
            def sync(fd):
                state.set('later', 2)
                return real_sync(fd)
            with patch.object(state, 'SAVE_PATH', str(target)), patch.object(state.os, 'fsync', sync):
                state.save()
            self.assertNotIn('later', json.loads(target.read_text(encoding='utf-8')))
            self.assertTrue(state._dirty)
            with patch.object(state, 'SAVE_PATH', str(target)):
                state.flush_if_dirty()
            self.assertEqual(json.loads(target.read_text(encoding='utf-8'))['later'], 2)


class SweepDirtyTests(unittest.TestCase):
    def test_sweep_entry_and_sale_keep_counters_without_unrelated_hero_scans(self):
        for op, ctx in ((10617, {'fight': {'scene': 2}}), (10603, {'fight': {'scene': 2}}),
                        (21331, {})):
            with self.subTest(op=op), patch.object(questengine, 'mark_dirty') as mark:
                quest_progress.on_handled(op, ctx)
                mark.assert_called_once_with('achievement_counter')

    def test_normal_entry_finish_and_hero_actions_still_refresh_owned_state(self):
        for op in (10603, 10617, 10605, 10465, 10479):
            with self.subTest(op=op), patch.object(questengine, 'mark_dirty') as mark:
                quest_progress.on_handled(op, {})
                mark.assert_called_once_with('road_state', 'achievement_state', 'achievement_counter')


class SweepTransportTests(unittest.TestCase):
    def run_request(self, op, equipment=False):
        source = Path(__file__).resolve().parents[2] / '_tools/dualsrv_spawn.py'
        tree = ast.parse(source.read_text(encoding='utf-8'))
        handler = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'game_handle')
        context = {'equip_push': {'update': [1]}} if equipment else {}
        plain = w_sbeg(0) + w_pos(0, op) + w_pos(1, 9) + w_str(5, b'\x70\x80') + w_send(0)
        frames = iter(((plain, 'game'), (None, 'game')))
        reader = SimpleNamespace(feed=lambda _: None, pop_ex=lambda: next(frames))
        conn = Mock()
        conn.recv.side_effect = [b'one request', b'']
        callbacks = SimpleNamespace(post_push=Mock(return_value=[(20275, b'push', 'stage')]))
        data = SimpleNamespace(flush=Mock())
        with tempfile.TemporaryDirectory(prefix='wor_sweep_wire_') as folder:
            env = {'log': Mock(), 'GAME_PORT': 34106, 'os': os, 'socket': socket,
                   'threading': threading, '_GM': None, '_guide': None, '_gdata': data,
                   '_HANDLERS': callbacks, 'parse_struct': parse_struct, 'T_SBEG': T_SBEG,
                   '_portroot': SimpleNamespace(DOCS=folder),
                   'wire': SimpleNamespace(FrameReader=lambda **kw: reader, MODE_LOGIN='login',
                        MODE_GAME='game', pack_frame_game_plain=lambda x: x),
                   '_peek_op': lambda _: op, 'handler_ctx': lambda: context,
                   'r_varint': r_varint, 'T_POS': T_POS, 'T_NEG': T_NEG,
                   'T_F32': T_F32, 'T_F64': T_F64, 'T_STR': T_STR,
                   '_extract_cs_payload': lambda _: b'\x70\x80',
                   'game_reply': lambda *a: (b'reply', 'SC'),
                   'build_rsp': lambda code, body, **kw: str(code).encode() + b':' + body,
                   '_ordered_action_pushes': lambda rows, code: rows}
            header = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == '_request_header')
            exec(compile(ast.Module(body=[header, handler], type_ignores=[]), str(source), 'exec'), env)
            with patch.dict(os.environ, {'WOR_GAME_HANDSHAKE': '0', 'WOR_GAME_DUMP_ENC': '0'}):
                env['game_handle'](conn, ('127.0.0.1', 1234), None)
        callbacks.post_push.assert_called_once_with(context, op)
        data.flush.assert_called_once()
        return [call.args[0] for call in conn.sendall.call_args_list]

    def test_finish_with_gear_sends_state_before_reply_only_once(self):
        self.assertEqual(self.run_request(10605, True), [b'20275:push', b'reply'])

    def test_auto_sale_sends_state_before_reply_only_once(self):
        self.assertEqual(self.run_request(21331), [b'20275:push', b'reply'])

    def test_restart_keeps_reply_before_state_and_one_push_collection(self):
        self.assertEqual(self.run_request(10617), [b'reply', b'20275:push'])

    def test_other_prepush_actions_keep_state_before_reply_without_second_pass(self):
        for op in (10315, 10465, 21853, 22001, 31403):
            with self.subTest(op=op):
                self.assertEqual(self.run_request(op), [b'20275:push', b'reply'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
