"""Exercise actual legacy art functions without any per-user cache or network."""
from pathlib import Path
import json
import unittest

import verify_mall_scoped_client as scoped
import shop_official

ROOT = scoped.ROOT


class PortableMallArtTests(unittest.TestCase):
    def setUp(self):
        harness = scoped.ScopedClientTest()
        harness.setUp()
        harness.install_art()
        self.lua = harness.lua
        self.lua.execute(b'''
          cacheChecks=0; bundleLoads=0
          CS.UnityEngine.Application.persistentDataPath='EMPTY_PLAYER_CACHE'
          CS.System.IO.File.Exists=function(path) cacheChecks=cacheChecks+1; return false end
          CS.UnityEngine.AssetBundle={LoadFromFile=function(path)
            bundleLoads=bundleLoads+1; error('Per-user bundle load: '..path) end}
          local loadedGiftArt={}
        ''')
        source = (ROOT / '_tools/stage366.py').read_text(encoding='utf-8')
        start = source.index('      local function loadGiftSprite(spec)')
        end = source.index('      local function applyLocalGiftArt', start)
        self.lua.execute(('local loadedGiftArt={}\n' + source[start:end] +
                          '\n_G.testGift=loadGiftSprite').encode())
        start = source.index('          local monthArtBundles = {')
        end = source.index('          local function monthRewardId', start)
        self.lua.execute(('local function monthGroup(pid) return math.floor(pid/1000) end\n'
                          + source[start:end] + '\n_G.testMonth=applyLocalMonthArt').encode())

    def test_all_published_product_art_is_packaged(self):
        manifest = json.loads((scoped.ART / 'manifest.json').read_text())
        paths = {row['path'] for row in manifest}
        checked = 0
        for product in shop_official.catalog(live_only=True):
            for path in product['art'].split(';'):
                if path.startswith('zgame/'):
                    self.assertIn(path, paths, product['productId'])
                    checked += 1
        self.assertGreater(checked, 10)

    def test_three_monthly_backgrounds_load_without_player_cache(self):
        self.lua.execute(b'''
          for _,pid in ipairs({501001,502001,503001}) do
            local image={}
            assert(testMonth(image,pid))
            assert(image.enabled and image.sprite)
            assert(__WOR_OFFLINE_MONTH_CARD_ART_PATH:find('/OfflineMallArt/',1,true))
          end
          assert(cacheChecks==0 and bundleLoads==0 and originalCalls==0 and loads==3)
        ''')

    def test_fixed_and_dynamic_gifts_use_the_exact_portable_sprites(self):
        manifest = json.loads((scoped.ART / 'manifest.json').read_text())
        for row in manifest:
            filename = Path(row['path']).stem.lower() + '_windows.unity3d'
            entry = self.lua.globals().testGift(self.lua.table_from({b'file': filename.encode()}))
            self.assertIsNotNone(entry, row['path'])
            self.assertTrue(entry[b'path'].endswith(row['file'].encode()), row['path'])
        self.lua.execute(b'assert(cacheChecks==0 and bundleLoads==0 and originalCalls==0)')

    def test_unknown_bundle_fails_without_attempting_unity_archive_load(self):
        self.lua.execute(b'''
          assert(not testGift({file='not_in_catalogue_windows.unity3d'}))
          assert(cacheChecks==1 and bundleLoads==0)
        ''')

    def test_unrelated_cdn_calls_stay_native(self):
        self.lua.execute(b'''
          assert(UIUtil.LoadSpriteFormCDN('zgame/shop/shop_monthcard_summon_bg_01_new_all.png')=='original')
          assert(originalCalls==1 and loads==0 and __WOR_MALL_NATIVE_ART.depth==0)
        ''')


if __name__ == '__main__':
    unittest.main(verbosity=2)
