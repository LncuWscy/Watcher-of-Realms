"""Optional startup measurements never change activation or launch outcomes."""
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]


class StartupBufferTests(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location('startup_timing_fixture', ROOT/'_tools/wor_migrated.py')
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)
        self.temp = tempfile.TemporaryDirectory(prefix='wor-startup-timing-')
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)/'timing.json'
        self.report = dict(revision=1,started_at=123,events=[])

    def mark(self,phase,native=None):
        with patch.object(self.module.time,'monotonic',return_value=15.12345):
            self.module.record_startup_timing(self.path,self.report,10,phase,native)

    def test_records_elapsed_time(self):
        self.mark('runtime_source_ready')
        value=json.loads(self.path.read_text())
        self.assertEqual(value['events'],[dict(phase='runtime_source_ready',elapsed_seconds=5.1235)])

    def test_appends_phases_in_order(self):
        self.mark('preflight_done');self.mark('runtime_installed')
        self.assertEqual([v['phase']for v in json.loads(self.path.read_text())['events']],
                         ['preflight_done','runtime_installed'])

    def test_native_metrics_exclude_addresses_and_source(self):
        self.mark('runtime_installed',dict(sourceBytes=55,timingMs=dict(buffer=1),
            self='native-address',rawL='pointer',hex='source-or-result'))
        self.assertEqual(json.loads(self.path.read_text())['native_script'],
                         dict(sourceBytes=55,timingMs=dict(buffer=1)))

    def test_write_denied_is_nonfatal(self):
        with patch.object(self.module,'atomic_json',side_effect=PermissionError('fixture')):
            self.mark('preflight_done')
        self.assertFalse(self.path.exists())

    def test_legacy_native_result_is_accepted(self):
        self.mark('runtime_installed',dict(loadRc=0,pcallRc=0))
        self.assertEqual(json.loads(self.path.read_text())['native_script'],{})

    def test_writes_only_specified_diagnostic(self):
        sentinel=Path(self.temp.name)/'save.json';sentinel.write_bytes(b'keep')
        self.mark('post_patches_done')
        self.assertEqual(sentinel.read_bytes(),b'keep')
        self.assertEqual({p.name for p in Path(self.temp.name).iterdir()},{'timing.json','save.json'})

    def test_native_rpc_buffer_contract(self):
        node=shutil.which('node')
        if not node:self.skipTest('Node is required only to run this isolated RPC regression')
        result=subprocess.run([node,str(Path(__file__).with_suffix('.js'))],capture_output=True,timeout=45)
        self.assertEqual(result.returncode,0,(result.stdout+result.stderr).decode('utf-8','replace'))
        self.assertIn(b'17 startup buffer checks passed',result.stdout)
