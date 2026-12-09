"""Encrypted-frame collisions, bounded encoding and reconnect regressions."""
import ast
import os
from pathlib import Path
import socket
import tempfile
import threading
import types
import unittest
from unittest.mock import Mock, patch

import sdp
import wire
from runtime_sockets import RuntimeSockets

ROOT = Path(__file__).resolve().parents[2]
CAPTURED = bytes.fromhex(
    '7055e7d2c2cc101d5b70a4e6b4812a343fcc439e005d30b9fadfd810864c7418dc8d'
    'c951c3a71e0c0d56faf683f9676cb0e51cfeda2b083d93a0273516041156c19b8d0d'
    '74151bbcfa91aff4cfd8af76e2484c2bbb4bd4918ecdee32324f5f7c03cf43669b950'
    '4c85dc07d2d15aa8882286f18a86a0a1b009b1d06068bf1f75a76efd16c33e2d3ba'
    '8173c823d8eaa045f341c6743ccc6e01f0282e74cc1a6c02789e1a55037a11fdeff'
    '961c78912e620234c418076fb2a35e9ed2121e2e04818bb5b951efe2ff9eadf1355c1'
    'cede3218d9bed5e2f037b437b530d5416ee7cde8078488b5dd0538dbbaab1ca115cff'
    '1c838cb9b515579c151b69c1e9bc95b3d63d0db43ccfae4fccd50c1520e5a334a3fd'
    '91930ada540979584234733c17c0022c7277e55dd43c698213cf3d962aeb71a4a75f6'
    'ccbb4423c6709d82043474334a6608fa819b8c4eab731468d7d1b297e337575ca63d8'
    'd691fbfa7d77823a366e75f306be09de49a9b5608addd7ff5bc12bb0d4eacd3be240'
    '8965ab6ef826737984aca75af9b7e06e887208d5be8f27aa726f3361b1b53a7d6379'
    'd39beeec0bf1e104e552af17eaaade058855a1c861a49399424e7a9f845d6eee761363'
    'd0e650d0d038c2c329c128b62e7091cad03b388b4dd21416e817148a8ab91f7e3efc'
    '7765294479b512e2756a9ce279a1c8d0bfa692a0f8b4e984c903abfc0bb86c21dfb4'
    'b82f95011824e2f875a1951c7ffe88907bfc7e451f90c6df9dba4b0da310256d481b'
    '28fe3d53ba4c1f7b26f847d3e9605')


def request(op=10605, seq=1480, body=b'\x70\x80'):
    return b'\x70' + sdp.w_pos(0, op) + sdp.w_pos(1, seq) + sdp.w_str(5, body) + b'\x80'


class NetworkFrameTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(prefix='wor-network-frames-')
        self.addCleanup(self.folder.cleanup)
        tree = ast.parse((ROOT/'_tools/dualsrv_spawn.py').read_text(encoding='utf-8-sig'))
        names = {'_request_header', '_peek_op', '_extract_cs_payload', 'game_handle', 'game_reply', 'build_rsp'}
        self.env = {name: getattr(sdp, name) for name in dir(sdp) if not name.startswith('__')}
        self.env.update(os=os, socket=socket, threading=threading, wire=wire, log=Mock(),
            GAME_PORT=34106, _GM=None, _HANDLERS=None, _gdata=None, _guide=None,
            _portroot=types.SimpleNamespace(DOCS=self.folder.name), handler_ctx=lambda: {})
        exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n, ast.FunctionDef)
            and n.name in names], type_ignores=[]), 'shipped-network-functions', 'exec'), self.env)
        self.real_reply = self.env['game_reply']
        self.reply = Mock(side_effect=lambda op, seq, body: (self.env['build_rsp'](op+1, body, seq), 'test reply'))
        self.env['game_reply'] = self.reply
        self.bridge = Mock(ready=True)
        self.bridge.decrypt.return_value = request()
        self.bridge.encrypt.side_effect = lambda raw: b'cipher-response:' + raw
        self.settings = patch.dict(os.environ, {'WOR_GAME_AUTOFRAME': '1', 'WOR_GAME_HANDSHAKE': '0'})
        self.settings.start()
        self.addCleanup(self.settings.stop)

    def handle(self, packets, bridge=None):
        client = Mock()
        client.recv.side_effect = [*packets, b'']
        self.env['game_handle'](client, ('127.0.0.1', 12345), bridge or self.bridge)
        client.close.assert_called_once()
        return [call.args[0] for call in client.sendall.call_args_list]

    def test_captured_ciphertext_is_not_a_plaintext_envelope(self):
        self.assertEqual(len(CAPTURED), 561)
        self.assertIsNone(self.env['_request_header'](CAPTURED))
        self.assertIsNone(self.env['_peek_op'](CAPTURED))

    def test_actual_collision_frame_is_decrypted_before_dispatch(self):
        sent = self.handle([wire.pack_frame(CAPTURED)])
        self.bridge.decrypt.assert_called_once_with(CAPTURED)
        self.reply.assert_called_once_with(10605, 1480, b'\x70\x80')
        self.assertEqual(sent[0][0], 2)

    def test_login_format_always_decrypts_even_valid_looking_ciphertext(self):
        raw = request(10005, 7)
        self.handle([wire.pack_frame(raw)])
        self.bridge.decrypt.assert_called_once_with(raw)
        self.reply.assert_called_once_with(10605, 1480, b'\x70\x80')

    def test_all_256_ciphertext_prefixes_use_decryption(self):
        packets = [wire.pack_frame(bytes([prefix])+CAPTURED[1:]) for prefix in range(256)]
        self.handle(packets)
        self.assertEqual(self.bridge.decrypt.call_count, 256)
        self.assertEqual(self.reply.call_count, 256)

    def test_plain_game_request_keeps_sequence_and_opaque_body(self):
        body = b'\x70\x00\x80\x00\xff\x80'
        sent = self.handle([wire.pack_frame_game_plain(request(10617, 1473, body))])
        self.bridge.decrypt.assert_not_called()
        self.bridge.encrypt.assert_not_called()
        self.reply.assert_called_once_with(10617, 1473, body)
        self.assertEqual(int.from_bytes(sent[0][:4], 'big'), len(sent[0]))

    def test_mixed_split_and_coalesced_frames_keep_response_formats(self):
        game = wire.pack_frame_game_plain(request(10005, 99))
        login = wire.pack_frame(CAPTURED)
        sent = self.handle([game[:3], game[3:]+login[:17], login[17:]+game])
        self.assertEqual([call.args[:2] for call in self.reply.call_args_list],
                         [(10005, 99), (10605, 1480), (10005, 99)])
        self.assertEqual([raw[0] for raw in sent], [0, 2, 0])

    def test_legacy_game_framed_ciphertext_falls_back_to_decryption(self):
        self.handle([wire.pack_frame_game_plain(CAPTURED)])
        self.bridge.decrypt.assert_called_once_with(CAPTURED)
        self.reply.assert_called_once_with(10605, 1480, b'\x70\x80')

    def test_invalid_decrypted_envelope_is_dropped_then_heartbeat_succeeds(self):
        self.bridge.decrypt.return_value = b'\x70\x10\x4e\x80'
        sent = self.handle([wire.pack_frame(CAPTURED), wire.pack_frame_game_plain(request(10005, 9))])
        self.reply.assert_called_once_with(10005, 9, b'\x70\x80')
        self.assertEqual(len(sent), 1)

    def test_decryption_error_does_not_poison_next_frame(self):
        self.bridge.decrypt.side_effect = ValueError('test invalid cipher')
        self.handle([wire.pack_frame(CAPTURED), wire.pack_frame_game_plain(request(10005, 10))])
        self.reply.assert_called_once_with(10005, 10, b'\x70\x80')

    def test_missing_sequence_still_defaults_to_zero(self):
        raw = b'\x70'+sdp.w_pos(0, 10005)+sdp.w_str(5, b'\x70\x80')+b'\x80'
        self.assertEqual(self.env['_request_header'](raw), (10005, 0))

    def test_even_request_opcode_and_uint32_sequence_are_accepted(self):
        self.assertEqual(self.env['_request_header'](request(21510, 0xFFFFFFFF)), (21510, 0xFFFFFFFF))

    def test_truncated_trailing_and_duplicate_envelopes_are_rejected(self):
        good = request()
        cases = [good[:-1], good+b'\x00', good[:-1]+sdp.w_pos(0, 10005)+b'\x80',
                 b'\x70'+sdp.w_pos(1, 1)+b'\x80', b'\x70\x45\x7f\x80',
                 b'\x70\x00'+b'\xff'*11+b'\x80', b'\x70\x70\x80\x80']
        for raw in cases:
            with self.subTest(raw=raw.hex()):
                self.assertIsNone(self.env['_request_header'](raw))

    def test_negative_zero_and_overflow_request_identifiers_are_rejected(self):
        invalid = [b'\x70'+sdp.w_neg(0, 78)+b'\x80', request(0), request(0xFFFFFFFF),
                   request(1 << 32), request(10005, 1 << 32),
                   b'\x70'+sdp.w_pos(0, 10005)+sdp.w_neg(1, 1)+b'\x80']
        for raw in invalid:
            with self.subTest(raw=raw.hex()):
                self.assertIsNone(self.env['_request_header'](raw))

    def test_header_does_not_call_forgiving_diagnostic_parser(self):
        with patch.dict(self.env, parse_struct=Mock(side_effect=AssertionError('must not self-heal'))):
            self.assertEqual(self.env['_request_header'](request()), (10605, 1480))

    def test_unsigned_encoder_rejects_negative_values_without_allocation_loop(self):
        for value in (-1, -77, -430, -3550591):
            with self.subTest(value=value), self.assertRaises(ValueError):
                sdp.w_varint(value)

    def test_unsigned_encoder_preserves_boundary_bytes_and_signed_encoding(self):
        for value in (0, 1, 127, 128, (1 << 32)-1, (1 << 64)-1):
            raw = sdp.w_varint(value)
            self.assertEqual(sdp.r_varint(raw, 0), (value, len(raw)))
        self.assertEqual(sdp.w_neg(0, -78), b'\x10\x4e')

    def test_reply_dispatch_rejects_invalid_identifiers_before_handlers(self):
        for op, seq in ((-78, 0), (0, 0), (True, 0), (0xFFFFFFFF, 0), (10005, -1), (10005, 1 << 32)):
            with self.subTest(op=op, seq=seq), self.assertRaises(ValueError):
                self.real_reply(op, seq)
        with self.assertRaises(ValueError):
            self.env['build_rsp'](-77)

    def test_repeated_real_loopback_reconnects_replay_collision_successfully(self):
        runtime = RuntimeSockets([0], lambda *_: None)
        self.addCleanup(runtime.close)
        port = runtime.listeners[0].getsockname()[1]
        worker = threading.Thread(target=runtime.serve, args=(0, self.env['game_handle'], self.bridge), daemon=True)
        worker.start()
        try:
            for _ in range(12):
                with socket.create_connection(('127.0.0.1', port), timeout=2) as client:
                    client.sendall(wire.pack_frame(CAPTURED))
                    reader = wire.FrameReader(wire.MODE_LOGIN)
                    while reader.pop() is None:
                        raw = client.recv(4096)
                        self.assertTrue(raw)
                        reader.feed(raw)
            self.assertEqual(self.reply.call_count, 12)
            self.assertTrue(all(call.args[:2] == (10605, 1480) for call in self.reply.call_args_list))
        finally:
            runtime.close()
            worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertFalse(runtime.threads)


if __name__ == '__main__':
    unittest.main()
