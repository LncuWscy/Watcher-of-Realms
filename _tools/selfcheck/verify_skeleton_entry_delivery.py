"""Exercise the production nested startup guard without loading a player save."""
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

from verify_equip_dungeon_client import ROOT
import skeleton_entry_launch as entry

MARKER = '_docs/compatible-extensions/skeleton-entry/delivery.json'
CLIENT = '_docs/compatible-extensions/skeleton-entry/client.lua'
READER = '_tools/runtime_file_reader.lua'


class SkeletonEntryDeliveryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='wor_entry_guard_')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.document = json.loads((ROOT / MARKER).read_bytes())
        for name in (*self.document['files'], MARKER):
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / name, target)
        self.functions = types.SimpleNamespace(
            progressive_ids=lambda scores=None: [1],
            progressive_locked_conditions=lambda scores=None: {216: 'locked', 999: 'keep'},
            _normalized_stage_scores=lambda scores: scores or {})
        self.handlers = types.SimpleNamespace(HANDLERS={})
        self.server = types.SimpleNamespace(install=Mock())

    def install(self):
        with patch.object(entry, 'ROOT', self.root), patch.dict(sys.modules, {
                'handlers': self.handlers, 'skeleton_handlers': self.server}):
            entry.install(self.functions)

    def test_all_nested_hashes_and_shared_reader_are_current(self):
        self.assertIn(CLIENT, self.document['files'])
        self.assertIn(READER, self.document['files'])
        for name, expected in self.document['files'].items():
            self.assertEqual(hashlib.sha256((self.root / name).read_bytes()).hexdigest(), expected, name)

    def test_real_startup_guard_installs_entry_without_changing_unlock_rules(self):
        self.install()
        self.server.install.assert_called_once_with(self.handlers.HANDLERS,
            self.root / '_docs/compatible-extensions/skeleton-entry', mode='entry')
        self.assertEqual(self.functions.progressive_ids({}), [1])
        self.assertEqual(self.functions.progressive_ids({1005003: 1}), [1, 216])
        self.assertIn(216, self.functions.progressive_locked_conditions({}))
        self.assertEqual(self.functions.progressive_locked_conditions({1005003: 1}), {999: 'keep'})

    def test_changed_client_is_still_rejected_before_server_install(self):
        (self.root / CLIENT).write_bytes(b'changed-client-fixture')
        with self.assertRaisesRegex(ValueError, 'Skeleton entry file changed'):
            self.install()
        self.server.install.assert_not_called()

    def test_missing_shared_reader_is_still_rejected(self):
        (self.root / READER).unlink()
        with self.assertRaises(FileNotFoundError):
            self.install()
        self.server.install.assert_not_called()

    def test_previous_manifest_reproduces_exact_reported_error(self):
        self.document['files'][CLIENT] = '73a8cf19eb76b46050bd811b3a542d29c90d5fc9591985cd907bc20be92e9bb8'
        (self.root / MARKER).write_text(json.dumps(self.document), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'Skeleton entry file changed: ' + CLIENT):
            self.install()
        self.server.install.assert_not_called()


if __name__ == '__main__':
    unittest.main()
