"""Native Frosthoof texture CAB and isolated summon registration regressions."""
import copy
import hashlib
import json
from pathlib import Path
import unittest

import UnityPy
from lupa.lua53 import LuaRuntime
from _portroot import ROOT as _ROOT

ROOT=Path(_ROOT)
STREAM=ROOT/'Watcher of Realms_Data/StreamingAssets'
NATIVE='AutoGen/Art/Characters/unit_223411_low_add.unity3d'
ISOLATED='OfflineGoT/v1/'+NATIVE
KEY=-1471697572
PRIVATE_KEY=1496564670


class FrosthoofSkinTests(unittest.TestCase):
    def register(self, native=True):
        lua=LuaRuntime(unpack_returned_tuples=True)
        lua.globals().read_file=lambda path:(ROOT/'_tools'/str(path).rsplit('/',1)[-1]).read_text(encoding='ascii')
        lua.execute('''
          function typeof(x)return x end
          local function dict()return {ContainsKey=function(self,k)return rawget(self,k)~=nil end,
            Add=function(self,k,v)assert(rawget(self,k)==nil);self[k]=v end}end
          manifest={m_hashMap=dict(),m_assetDeps=dict()}
          CS={UnityEngine={Application={dataPath='TEST/Watcher of Realms_Data'}},
            MUF={Resource={ResourceLocationHelper={Instance={Manifest=manifest}}}},
            System={Int32='int',Array={CreateInstance=function()return{}end},
              IO={File={ReadAllText=read_file,Exists=function()return true end}}}}
        ''')
        if native:
            lua.globals().manifest['m_hashMap'][KEY]=NATIVE
            lua.execute('manifest.m_assetDeps[-1471697572]={native_dependency=true}')
        localized=lua.execute((ROOT/'_tools/got_localization.lua').read_text())
        for name,spec in localized.items():
            agent=lua.table()
            agent[spec['getter']]=lua.eval('function(self,...)return{GetError=function()return false end}end')
            lua.globals()['CData_'+name]=agent
        lua.execute((ROOT/'_tools/got_content_patch.lua').read_text())
        return lua

    def test_native_texture_mapping_and_dependencies_are_not_overwritten(self):
        lua=self.register()
        manifest=lua.globals().manifest
        self.assertEqual(manifest['m_hashMap'][KEY],NATIVE)
        self.assertTrue(manifest['m_assetDeps'][KEY]['native_dependency'])
        self.assertTrue(lua.globals()['__WOR_GOT_CONTENT']['preservedNativeFrosthoofTextures'])

    def test_private_transplanted_texture_mapping_still_registers(self):
        lua=self.register()
        self.assertEqual(lua.globals().manifest['m_hashMap'][PRIVATE_KEY],ISOLATED)
        rows=lua.execute((ROOT/'_tools/got_resources.lua').read_text())
        dependents=[r for r in rows.values() if PRIVATE_KEY in list(r['deps'].values())]
        self.assertEqual(len(dependents),8)
        for row in dependents:
            self.assertIn('unit_22340',row['name'])
            self.assertEqual(lua.globals().manifest['m_hashMap'][row['key']],row['name'])

    def test_every_other_transplanted_mapping_and_dependency_is_unchanged(self):
        lua=self.register()
        rows=lua.execute((ROOT/'_tools/got_resources.lua').read_text())
        manifest=lua.globals().manifest
        for row in rows.values():
            if row['key']==KEY:continue
            self.assertEqual(manifest['m_hashMap'][row['key']],row['name'])
            deps=manifest['m_assetDeps'][row['key']]
            self.assertEqual([deps[i] for i in range(len(row['deps']))],list(row['deps'].values()))
        self.assertTrue(lua.globals()['__WOR_GOT_CONTENT']['installed'])

    def test_empty_manifest_remains_supported_without_inventing_native_dependencies(self):
        lua=self.register(False)
        self.assertEqual(lua.globals().manifest['m_hashMap'][KEY],ISOLATED)
        self.assertIsNone(lua.globals()['__WOR_GOT_CONTENT']['preservedNativeFrosthoofTextures'])

    def test_five_original_texture_pointers_match_the_native_cab_and_objects(self):
        model=UnityPy.load(str(STREAM/'Art/unit_223411_low_h.unity3d'))
        textures=UnityPy.load(str(STREAM/NATIVE))
        expected={o.path_id:o.read().m_Name for o in textures.objects if o.type.name=='Texture2D'}
        self.assertEqual(len(expected),5)
        cab=next(o for o in textures.objects if o.type.name=='AssetBundle').assets_file.name
        material=next(o for o in model.objects if o.type.name=='Material' and o.read().m_Name=='unit_223411_low_deer')
        rows=dict(material.read_typetree()['m_SavedProperties']['m_TexEnvs'])
        for prop,suffix in (('_MainTex','D'),('_BumpMap','N'),('_Depth','M1'),('_Gloss','M2'),('_Mask','M')):
            pointer=rows[prop]['m_Texture']
            external=material.assets_file.externals[pointer['m_FileID']-1].path
            self.assertEqual(external,'archive:/'+cab+'/'+cab)
            self.assertEqual(expected[pointer['m_PathID']],'unit_223411_low_deer_'+suffix)

    def test_isolated_texture_cab_is_distinct_and_kept_for_transplanted_summons(self):
        native=UnityPy.load(str(STREAM/NATIVE))
        isolated=UnityPy.load(str(STREAM/ISOLATED))
        nc=next(o for o in native.objects if o.type.name=='AssetBundle').assets_file.name
        ic=next(o for o in isolated.objects if o.type.name=='AssetBundle').assets_file.name
        self.assertNotEqual(nc,ic)
        for num in (223401,223402,223403,223404):
            env=UnityPy.load(str(STREAM/f'OfflineGoT/v1/Art/unit_{num}_low_h.unity3d'))
            externals={e.path for o in env.objects for e in o.assets_file.externals}
            self.assertIn('archive:/'+ic+'/'+ic,externals)

    def test_signed_native_and_isolated_resources_remain_byte_identical(self):
        integrity=json.loads((ROOT/'_license/integrity.json').read_bytes())['payload']['files']
        delivery=json.loads((ROOT/'dlc-delivery.json').read_bytes())['files']
        for relative in (NATIVE,ISOLATED,'Art/unit_223411_low_h.unity3d',
            'Art/unit_223411_high_show.unity3d','AutoGen/Mix/Effects/Charactors/war_unit_223411_add.unity3d'):
            name='Watcher of Realms_Data/StreamingAssets/'+relative
            digest=hashlib.sha256((ROOT/name).read_bytes()).hexdigest()
            self.assertEqual(digest,integrity[name])
            if name in delivery:self.assertEqual(digest,delivery[name])

    def test_original_skin_identity_models_stats_and_effect_replacements_are_preserved(self):
        config=json.loads((ROOT/'_docs/muf_export/Skin.json').read_bytes())
        row=next(dict(zip(config['hdr'],r)) for r in config['rows'] if r[0]==2234100)
        self.assertEqual(row['m_ID'],2234)
        self.assertEqual(row['m_Lmodel'],'unit_223411_low_h')
        self.assertEqual(row['m_Hmodel'],'unit_223411_high_show')
        self.assertEqual(row['m_Attributes'],'13/75;2/12;')
        self.assertEqual(len(row['m_LowFxReplace']),16)
        self.assertTrue(all(b.startswith('unit_223411_') for a,b in row['m_LowFxReplace']))


if __name__=='__main__':unittest.main()
