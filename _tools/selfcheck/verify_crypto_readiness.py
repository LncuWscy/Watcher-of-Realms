"""Exercise the real Bridge class without importing the server or opening saves."""
import ast
import json
from pathlib import Path
import threading
from types import SimpleNamespace
import unittest


SOURCE = Path(__file__).resolve().parents[1] / 'dualsrv_spawn.py'
tree = ast.parse(SOURCE.read_text(encoding='utf-8'))
bridge_class = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'Bridge')


class Clock:
    now = 0

    def time(self):
        return self.now

    def sleep(self, duration):
        self.now += duration


class Exports:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.polls = 0

    def cryptoready(self):
        self.polls += 1
        response = next(self.responses, {'ready': False})
        if isinstance(response, Exception):
            raise response
        return json.dumps(response)

    def encrypt(self, value):
        raise AssertionError('Readiness must not call encrypt on the RPC thread')


class ReadinessTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        scope = {'json': json, 'threading': threading, 'time': self.clock}
        exec(compile(ast.Module(body=[bridge_class], type_ignores=[]), str(SOURCE), 'exec'), scope)
        self.Bridge = scope['Bridge']

    def test_delayed_runtime_is_polled_without_test_encryption(self):
        rpc = Exports([{'ready': False}, RuntimeError('Module not loaded'), {'ready': True}])
        bridge = self.Bridge(SimpleNamespace(exports_sync=rpc))
        self.assertTrue(bridge.wait_ready(2))
        self.assertTrue(bridge.ready)
        self.assertEqual(rpc.polls, 3)

    def test_timeout_does_not_mark_unavailable_runtime_ready(self):
        rpc = Exports([{'ready': False}])
        bridge = self.Bridge(SimpleNamespace(exports_sync=rpc))
        self.assertFalse(bridge.wait_ready(.7))
        self.assertFalse(bridge.ready)
        self.assertGreaterEqual(rpc.polls, 2)

    def test_waits_for_script_binding_without_any_rpc_call(self):
        bridge = self.Bridge()
        self.assertFalse(bridge.wait_ready(.2))
        rpc = Exports([{'ready': True}])
        bridge.bind(SimpleNamespace(exports_sync=rpc))
        self.assertTrue(bridge.wait_ready(1))
        self.assertEqual(rpc.polls, 1)

    def test_unexpected_response_is_not_readiness(self):
        rpc = Exports([{'rc': 16}, {}, {'ready': False}])
        bridge = self.Bridge(SimpleNamespace(exports_sync=rpc))
        self.assertFalse(bridge.wait_ready(.7))
        self.assertFalse(bridge.ready)


if __name__ == '__main__':
    unittest.main()
