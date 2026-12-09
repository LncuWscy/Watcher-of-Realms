"""Hassut cosmetic shader binding, unchanged payload and wire regressions."""
import copy
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import UnityPy
from lupa.lua53 import LuaRuntime
from _portroot import ROOT as _ROOT
import gamedata as G
import hero_growth
import proto2
from sdp import parse_struct

ROOT = Path(_ROOT)
STREAM = ROOT / 'Watcher of Realms_Data/StreamingAssets'


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def material_digest(obj):
    tree = obj.read_typetree()
    tree.pop('m_Shader')
    return digest(json.dumps(tree, sort_keys=True, separators=(',', ':')).encode())


class HassutSkinCompatibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.expected = json.loads((ROOT / '_tools/selfcheck/hassut_skin_compat_expected.json').read_bytes())
        lua = LuaRuntime(unpack_returned_tuples=True)
        cls.rows = [dict(key=r['key'], name=r['name'], deps=list(r['deps'].values()), root=r['root'])
                    for r in lua.execute((ROOT / '_tools/got_resources.lua').read_text()).values()]
        cls.keys = {r['key']: r for r in cls.rows}

    def test_exact_files_and_signed_delivery(self):
        delivery = json.loads((ROOT / 'dlc-delivery.json').read_bytes())['files']
        self.assertEqual(len(self.expected['files']), 5)
        for name, expected in self.expected['files'].items():
            self.assertEqual(digest((ROOT / name).read_bytes()), expected, name)
            self.assertEqual(delivery[name], expected, name)

    def test_six_materials_reference_the_verified_legacy_shaders(self):
        legacy = UnityPy.load(str(STREAM / self.expected['legacy']))
        legacy_object = next(o for o in legacy.objects if o.type.name == 'AssetBundle')
        cab = legacy_object.assets_file.name
        shader_ids = {info.asset.m_PathID for name, info in legacy_object.read().m_Container
                      if name.startswith('zgame/characters/')}
        count = 0
        for name, expected in self.expected['objects'].items():
            env = UnityPy.load(str(ROOT / name))
            for obj in env.objects:
                if obj.type.name == 'Material' and str(obj.path_id) in expected['bindings']:
                    m = obj.read()
                    self.assertIn(m.m_Shader.m_PathID, shader_ids)
                    self.assertEqual(obj.assets_file.externals[m.m_Shader.m_FileID - 1].path,
                                     'archive:/' + cab + '/' + cab)
                    self.assertEqual(m.m_Shader.m_PathID, expected['bindings'][str(obj.path_id)])
                    count += 1
        self.assertEqual(count, 6)

    def test_no_mesh_texture_animation_or_other_material_changes(self):
        for name, expected in self.expected['objects'].items():
            env = UnityPy.load(str(ROOT / name))
            actual = {}
            for obj in env.objects:
                key = obj.type.name + ':' + str(obj.path_id)
                actual[key] = material_digest(obj) if obj.type.name == 'Material' else digest(obj.get_raw_data())
            self.assertEqual(actual, expected['unchanged_payloads'], name)

    def test_only_eight_bundle_dependency_entries_change(self):
        rows = copy.deepcopy(self.rows)
        changed = 0
        for row in rows:
            if row['name'] in self.expected['changed_bundles']:
                self.assertEqual(row['deps'][-1], self.expected['legacy_key'])
                row['deps'].pop()
                changed += 1
        self.assertEqual(changed, 8)
        self.assertEqual(digest(json.dumps(rows, sort_keys=True, separators=(',', ':')).encode()),
                         self.expected['original_plan_semantic_sha256'])

    def test_all_alias_dependencies_exist_and_legacy_implementation_matches_native(self):
        visited = set()
        def visit(key):
            if key in visited:
                return
            visited.add(key)
            row = self.keys[key]
            if row['name'].endswith('.unity3d'):
                self.assertTrue((STREAM / row['name']).is_file(), row['name'])
            for dep in row['deps']:
                visit(dep)
        for row in self.rows:
            if row['name'] in ('unit_203411_high_show', 'unit_203411_low_h',
                               'unit_203412_high_show', 'unit_203412_low_h'):
                visit(row['key'])
        self.assertIn(self.expected['legacy_key'], visited)
        legacy = UnityPy.load(str(STREAM / self.expected['legacy']))
        native = UnityPy.load(str(STREAM / 'Art/ShaderVariants.unity3d'))
        old = {o.path_id: o.get_raw_data() for o in native.objects if o.type.name == 'Shader'}
        checked = 0
        for obj in legacy.objects:
            if obj.type.name == 'Shader' and str(obj.path_id) in self.expected['shader_ids']:
                self.assertEqual(obj.get_raw_data(), old[obj.path_id])
                checked += 1
        self.assertEqual(checked, 3)

    def test_customer_skin_state_survives_both_hero_and_battle_packets(self):
        player = copy.deepcopy(G._defaults())
        player['heroes'] = [dict(iHeroId=101978, iBaseId=2034, iLevel=60, iExp=0,
            iStarLevel=6, iPower=64210, iGetTime=1795187482, iSkinId=2034101,
            iSublimLevel=6, bLocked=1, mSkillLevel={'0':5,'1':5,'2':5,'3':5},
            bIsHiddenShape=False)]
        with patch.object(G, '_D', player):
            for sid in (2034100, 2034101):
                player['heroes'][0]['iSkinId'] = sid
                hero = hero_growth.hero_row(player['heroes'][0])
                fights = G.hero_fights([101978])
                self.assertEqual(fights[0]['iSkinId'], sid)
                self.assertEqual(fights[0]['uiHeroShapeId'], 0)
                self.assertEqual(fights[0]['bIsHiddenShape'], 0)
                for kind, row, tag in (('CmdHeroData', hero, 18), ('CmdHeroFight', fights[0], 17)):
                    raw = b'\x70' + proto2.enc_struct(kind, row) + b'\x80'
                    fs, end = parse_struct(raw)
                    self.assertEqual(end, len(raw))
                    self.assertEqual(next(f.value for f in fs[0].value if f.tag == tag), sid)


if __name__ == '__main__':
    unittest.main()
