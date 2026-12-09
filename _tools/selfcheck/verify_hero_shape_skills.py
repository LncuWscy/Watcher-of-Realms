"""Native shape skill closure and unchanged original state-script regressions."""
import hashlib
import json
import os
from pathlib import Path
import unittest

import UnityPy
from _portroot import ROOT as _ROOT

ROOT = Path(_ROOT)
PAYLOAD = Path(os.environ.get('WOR_SHAPE_TEST_PAYLOAD', str(ROOT)))
MEMBER = 'Watcher of Realms_Data/StreamingAssets/Document/statescripts.unity3d'


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode('ascii')


class HeroShapeSkillsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.expected = json.loads((PAYLOAD/'_tools/selfcheck/hero_shape_skills_expected.json').read_bytes())
        cls.env = UnityPy.load(str(PAYLOAD/MEMBER))
        cls.assets = {}
        cls.paths = {}
        for obj in cls.env.objects:
            if obj.type.name == 'TextAsset':
                row = obj.read_typetree()
                name, raw = row['m_Name'], row['m_Script']
                if isinstance(raw,str):
                    raw = raw.encode('utf8','surrogateescape')
                assert name not in cls.assets, ('duplicate script name',name)
                cls.assets[name] = raw
                cls.paths[name] = obj.path_id
        cls.container = next(obj.read() for obj in cls.env.objects if obj.type.name == 'AssetBundle')

    def test_01_all_original_scripts_byte_identical(self):
        old = {name:digest(raw) for name,raw in self.assets.items() if name not in self.expected['added'] and name not in self.expected.get('replaced', {})}
        self.assertEqual(len(old),self.expected['baseline_count'])
        self.assertEqual(digest(canonical(old)),self.expected['baseline_asset_hashes_sha256'])

    def test_02_all_missing_skill_graphs_installed_exactly(self):
        self.assertEqual(len(self.expected['added']),self.expected['expected_added_count'])
        self.assertEqual(len(self.expected['affected_heroes']),14)
        for name,value in {**self.expected['added'], **self.expected.get('replaced', {})}.items():
            with self.subTest(script=name):
                self.assertEqual(digest(self.assets[name]),value)

    def test_03_all_hero_and_transitive_skill_references_present(self):
        self.assertEqual(self.expected['heroes'],305)
        self.assertGreaterEqual(self.expected['audited_skills'],6000)
        self.assertTrue(set(self.expected['required_scripts']) <= self.assets.keys())

    def test_04_all_shape_replacement_targets_resolve(self):
        self.assertEqual(len(self.expected['shapes']),45)
        for row in self.expected['shapes']:
            for change in row['m_changeskillID']:
                with self.subTest(hero=row['unitID'],shape=row['shapeID'],skill=change[-1]):
                    names = self.expected['shape_target_scripts'][str(change[-1])]
                    self.assertTrue(names)
                    for name in names:
                        self.assertTrue(name in self.assets,name)

    def test_05_vierna_torodor_attacks_and_followups_exist(self):
        for name in ('skill_21880101','skill_21880102','skill_21880132',
                     'skill_2058201','skill_2058205','skill_2058206',
                     'skill_2058106','skill_2058111','skill_21880207'):
            self.assertIn(name,self.expected['added'])
            self.assertGreater(len(self.assets[name]),100)
        for name in ('skill_205801','skill_218801'):
            self.assertTrue(name in self.assets,name)
            self.assertNotIn(name,self.expected['added'])

    def test_06_new_assets_have_unique_loadable_container_entries(self):
        entries = {}
        for name,entry in self.container.m_Container:
            entries.setdefault(name,[]).append(entry)
        for name in self.expected['added']:
            path = 'assets/bytesdata/statescripts/'+name+'.bytes'
            self.assertEqual(len(entries.get(path,[])),1,path)
            entry = entries[path][0]
            self.assertEqual(entry.asset.m_PathID,self.paths[name])
            self.assertEqual(entry.preloadSize,1)
            preload = self.container.m_PreloadTable[entry.preloadIndex]
            self.assertEqual(preload.m_PathID,self.paths[name])

    def test_07_bundle_and_prior_dependency_checksums_agree(self):
        checksum = digest((PAYLOAD/MEMBER).read_bytes())
        self.assertEqual(checksum,self.expected['bundle_sha256'])
        for name in ('got_delivery_expected.json','equipment_artifact_sync_expected.json'):
            table = json.loads((PAYLOAD/'_tools/selfcheck'/name).read_bytes())
            self.assertEqual(table['files'][MEMBER],checksum)

    def test_08_unit_skill_shape_rules_and_numbers_unchanged(self):
        for name,checksum in self.expected['unchanged_table_hashes'].items():
            self.assertEqual(digest((ROOT/'_docs/muf'/name).read_bytes()),checksum)


if __name__ == '__main__':
    unittest.main()
