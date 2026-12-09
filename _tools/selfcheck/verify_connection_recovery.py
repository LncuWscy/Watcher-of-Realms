"""Real loopback reconnect/shutdown and shipped echo reply regressions."""
import ast
from pathlib import Path
import socket
import threading
import time
import unittest
from unittest.mock import Mock

from runtime_sockets import RuntimeSockets, cleanup_owned, LaunchOwner
from sdp import parse_struct, T_SBEG, w_sbeg, w_send, w_pos

ROOT = Path(__file__).resolve().parents[2]


class ConnectionRecoveryTests(unittest.TestCase):
    def test_cancel_before_launch_cannot_create_an_orphan_process(self):
        owner = LaunchOwner()
        self.assertIsNone(owner.stop())
        factory = Mock()
        with self.assertRaises(RuntimeError):
            owner.start(factory)
        factory.assert_not_called()

    def test_stop_during_process_creation_collects_the_created_owned_process(self):
        owner = LaunchOwner()
        entered, release, finished = threading.Event(), threading.Event(), threading.Event()
        process = object()
        collected = []
        def factory():
            entered.set()
            if not release.wait(2):
                raise TimeoutError('test factory was not released')
            return process
        starter = threading.Thread(target=owner.start, args=(factory,), daemon=True)
        def stop():
            collected.append(owner.stop())
            finished.set()
        stopper = threading.Thread(target=stop, daemon=True)
        starter.start()
        self.assertTrue(entered.wait(2))
        stopper.start()
        self.assertFalse(finished.wait(.05))
        release.set()
        starter.join(2)
        stopper.join(2)
        self.assertEqual(collected, [process])
        with self.assertRaises(RuntimeError):
            owner.start(Mock())

    def runtime(self):
        runtime = RuntimeSockets([0], lambda *_: None)
        self.addCleanup(runtime.close)
        listener = runtime.listeners[0]
        port = listener.getsockname()[1]
        return runtime, port

    def test_repeated_disconnect_and_reconnect_do_not_stop_listener(self):
        runtime, port = self.runtime()
        def handler(client, address):
            data = client.recv(100)
            if data:
                client.sendall(data)
        worker = threading.Thread(target=runtime.serve, args=(0, handler), daemon=True)
        worker.start()
        for index in range(12):
            with socket.create_connection(('127.0.0.1', port), timeout=2) as client:
                data = ('battle-%d' % index).encode()
                client.sendall(data)
                self.assertEqual(client.recv(100), data)
        runtime.close()
        worker.join(2)
        self.assertFalse(worker.is_alive())

    def test_shutdown_unblocks_idle_client_and_releases_actual_port(self):
        runtime, port = self.runtime()
        entered = threading.Event()
        def handler(client, address):
            entered.set()
            client.recv(100)
        worker = threading.Thread(target=runtime.serve, args=(0, handler), daemon=True)
        worker.start()
        with socket.create_connection(('127.0.0.1', port), timeout=2):
            self.assertTrue(entered.wait(2))
            runtime.close()
        worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertFalse(runtime.threads)
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', port))
            listener.listen()

    def test_listener_failure_does_not_close_another_programs_socket(self):
        with socket.socket() as foreign:
            foreign.bind(('127.0.0.1', 0))
            foreign.listen()
            port = foreign.getsockname()[1]
            with self.assertRaises(OSError):
                RuntimeSockets([port], lambda *_: None)
            self.assertEqual(foreign.getsockname()[1], port)

    def test_handler_exception_does_not_stop_next_connection(self):
        runtime, port = self.runtime()
        handler = Mock(side_effect=[ValueError('bad request'), None])
        worker = threading.Thread(target=runtime.serve, args=(0, handler), daemon=True)
        worker.start()
        for _ in range(2):
            with socket.create_connection(('127.0.0.1', port), timeout=2) as client:
                self.assertEqual(client.recv(1), b'')
        self.assertEqual(handler.call_count, 2)

    def test_cleanup_continues_after_process_flush_and_detach_errors(self):
        process = Mock()
        process.poll.return_value = None
        process.terminate.side_effect = OSError('already gone')
        sockets, session = Mock(), Mock()
        session.detach.side_effect = OSError('detached')
        flush = Mock(side_effect=OSError('disk unavailable'))
        errors = cleanup_owned(process, sockets, [session], flush)
        self.assertEqual(len(errors), 3)
        sockets.close.assert_called_once()
        flush.assert_called_once()
        session.detach.assert_called_once()

    def test_cleanup_kills_only_owned_process_after_terminate_timeout(self):
        process = Mock()
        process.poll.return_value = None
        process.wait.side_effect = [TimeoutError(), 0]
        sockets, flush = Mock(), Mock()
        self.assertFalse(cleanup_owned(process, sockets, [], flush))
        process.kill.assert_called_once()
        sockets.close.assert_called_once()
        flush.assert_called_once()

    def echo(self, timestamp):
        source = (ROOT/'_tools/dualsrv_spawn.py').read_text(encoding='utf-8-sig')
        reply = next(node for node in ast.parse(source).body
                     if isinstance(node, ast.FunctionDef) and node.name == 'game_reply')
        env = dict(parse_struct=parse_struct, T_SBEG=T_SBEG,
            build=lambda value: value, Cmd_Net_EchoNew_SC=lambda value: value,
            build_rsp=lambda op, data, seq=0: (op, seq, data))
        exec(compile(ast.Module(body=[reply], type_ignores=[]), 'shipped-game-reply', 'exec'), env)
        body = w_sbeg(0) + w_pos(0, timestamp) + w_send(0)
        return env['game_reply'](10013, 123, body)[0]

    def test_echo_preserves_millisecond_timestamp_and_request_sequence(self):
        self.assertEqual(self.echo(1795234594123), (10014, 123, 1795234594123))

    def test_echo_zero_is_still_valid(self):
        self.assertEqual(self.echo(0), (10014, 123, 0))

    def test_launcher_keeps_cleanup_and_stop_during_initial_handshake(self):
        source = (ROOT/'_tools/wor_migrated.py').read_text(encoding='utf8')
        tree = ast.parse(source)
        self.assertTrue(any(isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                            and node.func.id == 'cleanup_owned' for node in ast.walk(tree)))
        wait = next(node for node in ast.walk(tree) if isinstance(node, ast.While)
                    and 'time.monotonic() < deadline' in ast.unparse(node.test))
        self.assertIn('if stop.exists():', ast.unparse(wait))


if __name__ == '__main__':
    unittest.main()
