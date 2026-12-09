"""Unicode-path resource loaders, including exact binary Lua module preservation."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from lupa.lua53 import LuaRuntime
from verify_equip_dungeon_client import ROOT
import verify_mall_scoped_client as mall

TEXT_LOADERS = {
    '_tools/activity_art_patch.lua': 'OfflineActivityArtManifest',
    '_tools/camp_appearance_patch.lua': 'CampAppearanceSettings',
    '_tools/guild_boss_catalog_patch.lua': 'GuildBossCatalogData',
    '_tools/mall_native_offer_patch.lua': 'OfflineMallArt',
    '_tools/migration_content_catalog.lua': 'MigrationContentCatalogData',
    '_tools/migration_visual_patch.lua': 'OfficialCampCoordinates',
    '_tools/shape_isolated_resources.lua': 'IsolatedShapeResources',
    '_tools/shape_catalog_patch.lua': 'IsolatedShapeResourceLoader',
    '_tools/skin_sale_patch.lua': 'OfficialSkinPNGManifest',
}


class UnicodeResourcePathTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='wor_unicode_')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / '\u6f6e\u6c50 \u6d4b\u8bd5' / 'Watcher of Realms'
        self.root.mkdir(parents=True)
        self.lua = LuaRuntime(encoding=None, unpack_returned_tuples=True)
        self.reads = []
        self.lua.execute(b'CS={System={IO={File={}}}}')
        self.lua.globals().CS[b'System'][b'IO'][b'File'][b'ReadAllText'] = self.read_text
        self.lua.globals().CS[b'System'][b'IO'][b'File'][b'ReadAllBytes'] = self.read_bytes
        self.reader = self.lua.execute((ROOT / '_tools/runtime_file_reader.lua').read_bytes())

    def read_text(self, path):
        path = Path(path.decode('utf-8'))
        self.reads.append(path)
        return path.read_text(encoding='utf-8-sig').encode('utf-8')

    def read_bytes(self, path):
        data = Path(path.decode('utf-8')).read_bytes()
        return self.lua.table_from({b'Length': len(data), **dict(enumerate(data))})

    def place(self, relative, raw):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        return str(path).replace('\\', '/').encode('utf-8')

    def test_windows_lua_stdio_reproduces_unicode_missing_file(self):
        path = self.place('_tools/guild_boss_catalog_data.lua', b'return {}')
        result = self.lua.eval(b'io.open')(path, b'rb')
        self.assertIsInstance(result, tuple)
        self.assertIsNone(result[0])
        self.assertEqual(self.reader(path), b'return {}')

    def test_actual_dotnet_unicode_text_file_api_reads_the_same_catalogue(self):
        relative = '_tools/guild_boss_catalog_data.lua'
        raw = (ROOT / relative).read_bytes()
        path = self.place(relative, raw).decode('utf-8')
        script = '$v=[System.IO.File]::ReadAllText($env:WOR_UNICODE_TEST_FILE);' + \
                 '[Console]::Write([Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($v)))'
        import os
        run = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', script],
                             env={**os.environ, 'WOR_UNICODE_TEST_FILE': path}, capture_output=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        import base64
        self.assertEqual(base64.b64decode(run.stdout.strip()), raw)

    def test_binary_reader_preserves_all_byte_values_and_embedded_nuls(self):
        for raw in (b'', b'\x1bLua\x53\x00\x80\xff', bytes(range(256))*4+b'\x00'):
            with self.subTest(bytes=len(raw)):
                path = self.place('modules/test.luac', raw)
                self.assertEqual(self.reader(path), raw)

    def test_both_runtime_bytecode_sets_are_preserved_exactly(self):
        count = 0
        for folder in ('_docs/dlc-full-config/modules',
                       '_docs/compatible-extensions/skeleton-entry/modules'):
            for file in (ROOT / folder).rglob('*.luac'):
                raw = file.read_bytes()
                path = self.place(file.relative_to(ROOT), raw)
                self.assertEqual(hashlib.sha256(self.reader(path)).digest(), hashlib.sha256(raw).digest())
                count += 1
        self.assertEqual(count, 158)

    def test_xlua_binary_string_return_preserves_every_module(self):
        self.lua.globals().CS[b'System'][b'IO'][b'File'][b'ReadAllBytes'] = (
            lambda path: Path(path.decode('utf-8')).read_bytes())
        for raw in (b'', bytes(range(256))*4+b'\x00', b'\x1bLua\x53\x80\xff'):
            self.assertEqual(self.reader(self.place('string-return/test.luac', raw)), raw)
        for folder in ('_docs/dlc-full-config/modules',
                       '_docs/compatible-extensions/skeleton-entry/modules'):
            for file in (ROOT / folder).rglob('*.luac'):
                raw = file.read_bytes()
                self.assertEqual(self.reader(self.place(file.relative_to(ROOT), raw)), raw)

    def test_live_text_loaders_use_managed_io_and_still_compile(self):
        for relative, chunk in TEXT_LOADERS.items():
            with self.subTest(loader=relative):
                source = (ROOT / relative).read_bytes()
                self.assertNotIn(b'io.open(', source)
                self.assertIn(b'CS.System.IO.File.ReadAllText', source)
                self.assertIn(chunk.encode(), source)
                loaded = self.lua.eval(b'load')(source)
                self.assertFalse(isinstance(loaded, tuple), loaded)

    def test_dlc_and_skeleton_use_the_binary_safe_reader(self):
        for relative in ('_docs/dlc-full-config/bootstrap.lua',
                         '_docs/compatible-extensions/skeleton-entry/client.lua'):
            source = (ROOT / relative).read_bytes()
            self.assertNotIn(b'io.open(', source)
            self.assertIn(b'_tools/runtime_file_reader.lua', source)
            self.assertIn(b'return readFile(root..name)', source)
            loaded = self.lua.eval(b'load')(source)
            self.assertFalse(isinstance(loaded, tuple), loaded)

    def test_missing_files_remain_errors_instead_of_silent_empty_content(self):
        missing = str(self.root / 'missing.lua').encode('utf-8')
        with self.assertRaises(FileNotFoundError):
            self.reader(missing)

    def test_guild_boss_catalogue_installs_from_actual_unicode_directory(self):
        relative = '_tools/guild_boss_catalog_data.lua'
        self.place(relative, (ROOT / relative).read_bytes())
        self.lua.globals().game_data = str(self.root / 'Watcher of Realms_Data').replace('\\', '/').encode('utf-8')
        self.lua.execute(b'''
          function typeof(v) return v end
          local missing={GetError=function() return true end}
          local function native() return {GetValue_ByID=function() return missing end,
            GetAll=function() return {} end} end
          CData_BossBase=native();CData_NewBossBase=native()
          CData_Stage={GetValue_ByStageId=function() return {GetError=function() return false end} end}
          CS.UnityEngine={Application={dataPath=game_data}}
          CS.System.Int32={}
          CS.System.Array={CreateInstance=function(kind,size)
            return {Length=size,GetType=function() return {} end} end}
          CS.LanguageMgr={GetLanguageValue=function() return 'boss name' end}
          UIDefines={ID_FORM_UNIONBOSS=1,ID_FORM_UNIONWEEKBOSS=2}
          GetUIInstanceLua=function() return nil end
        ''')
        self.lua.execute((ROOT / '_tools/guild_boss_catalog_patch.lua').read_bytes())
        self.lua.execute(b'''
          assert(__WOR_GUILD_BOSS_CATALOG.version==2)
          assert(CData_BossBase:GetValue_ByID(8).m_ID==8)
          assert(CData_NewBossBase:GetValue_ByID(3).m_ID==3)
        ''')

    def test_shop_background_loader_installs_with_no_stdio_on_unicode_root(self):
        folder = 'Watcher of Realms_Data/StreamingAssets/OfflineMallArt'
        path = self.root / folder
        path.mkdir(parents=True)
        shutil.copy2(ROOT / folder / 'manifest.lua', path / 'manifest.lua')
        harness = mall.ScopedClientTest()
        harness.setUp()
        harness.install_art()
        lua = harness.lua
        lua.globals().unicode_streaming = str(path.parent).replace('\\', '/').encode('utf-8')
        lua.globals().CS[b'System'][b'IO'][b'File'][b'ReadAllText'] = (
            lambda p: Path(p.decode('utf-8')).read_bytes())
        lua.execute(b'CS.UnityEngine.Application.streamingAssetsPath=unicode_streaming; io.open=function() error("ANSI stdio must not run") end')
        lua.execute((ROOT / '_tools/mall_native_offer_patch.lua').read_bytes())
        lua.execute(b'''
          local state=__WOR_MALL_NATIVE_ART
          assert(state.installed and state.spriteForBundle('shop_monthcard_summon_bg_01_new_all_windows.unity3d'))
          assert(state.spriteForBundle('shop_bundle_pic_1_new_all_windows.unity3d'))
          assert(state.depth==0)
        ''')

    def test_isolated_shape_resource_plan_installs_from_unicode_root(self):
        relative = '_docs/dlc-full-config/shape-display/isolated-plan.lua'
        self.place(relative, (ROOT / relative).read_bytes())
        self.lua.globals().game_data = str(self.root / 'Watcher of Realms_Data').replace('\\', '/').encode('utf-8')
        self.lua.execute(b'''
          function typeof(v) return v end
          function dictionary()
            return {ContainsKey=function(self,k) return self[k]~=nil end,
              Add=function(self,k,v) self[k]=v end}
          end
          manifest={m_hashMap=dictionary(),m_assetDeps=dictionary()}
          CS.UnityEngine={Application={dataPath=game_data}}
          CS.MUF={Resource={ResourceLocationHelper={Instance={Manifest=manifest}}}}
          CS.System.Int32={}
          CS.System.Array={CreateInstance=function(kind,size) return {Length=size} end}
          CS.System.IO.File.Exists=function() return true end
          io.open=function() error('ANSI stdio must not run') end
        ''')
        loader = self.lua.execute((ROOT / '_tools/shape_isolated_resources.lua').read_bytes())
        result = loader()
        self.assertTrue(result[b'installed'])
        self.assertGreater(result[b'bundles'], 30)
        self.assertGreater(result[b'aliases'], 100)
        self.assertTrue(any(str(p).endswith('isolated-plan.lua') for p in self.reads))


if __name__ == '__main__':
    unittest.main(verbosity=2)
