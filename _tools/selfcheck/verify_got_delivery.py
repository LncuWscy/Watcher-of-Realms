"""Portable installed-update checks for the complete transplanted pool payload."""
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from _portroot import ROOT as _ROOT
from lupa.lua53 import LuaRuntime

ROOT=Path(_ROOT)
STREAM=ROOT/'Watcher of Realms_Data/StreamingAssets'
POOLS={29881:('blue',2340,2),29882:('blue',2338,2),
       49881:('ancient',2337,40001),49882:('ancient',2336,40001)}


class GotDeliveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.expected=json.loads((ROOT/'_tools/selfcheck/got_delivery_expected.json').read_text())['files']
        cls.events=json.loads((ROOT/'WOR_Offline/server/gacha_events.json').read_text())

    def test_01_all_transplanted_members_exact(self):
        self.assertEqual(len(self.expected),274)
        for name,digest in self.expected.items():
            self.assertEqual(hashlib.sha256((ROOT/name).read_bytes()).hexdigest(),digest,name)

    def test_02_nested_delivery_complete(self):
        delivery=json.loads((ROOT/'dlc-delivery.json').read_text())['files']
        for name,digest in self.expected.items():self.assertEqual(delivery[name],digest,name)

    def test_03_loader_preserves_recent_repairs(self):
        source=(ROOT/'_tools/stage366.py').read_text(encoding='utf-8-sig')
        compile(source,'stage366.py','exec')
        for name in ('got_content_patch.lua','equipment_pending_result_patch.lua',
                     'artifact_refine_result_patch.lua','quick_star_batch_patch.lua'):
            self.assertIn(name,source)
            self.assertTrue((ROOT/'_tools'/name).is_file())

    def test_04_runtime_resource_graph_closed(self):
        lua=LuaRuntime(unpack_returned_tuples=True)
        rows=lua.execute((ROOT/'_tools/got_resources.lua').read_text())
        keys={r['key']:r for r in rows.values()}
        self.assertEqual(len(keys),len(rows))
        bundles=set()
        names=set()
        for row in rows.values():
            names.add(row['name'])
            for dep in row['deps'].values():self.assertIn(dep,keys,row['name'])
            if row['name'].endswith('.unity3d'):
                self.assertTrue(row['name'].startswith('OfflineGoT/v1/'))
                self.assertTrue((STREAM/row['name']).is_file(),row['name'])
                bundles.add(row['name'])
        self.assertEqual(len(bundles),224)
        for hero in range(2336,2342):
            self.assertIn('unit_%d_high_show'%hero,names)
            self.assertIn('unit_%d_low_h'%hero,names)
        for name in ('scene_01_gl_heroshow_base','scene_01_gl02_heroshow_base',
                     'Panel_LotteryFaction_LimitUp_Arya_China',
                     'Panel_LotteryFaction_LimitUp_Melisandre_China',
                     'Panel_LotteryFaction_LimitUp_Lord_Targaryen_China',
                     'Panel_LotteryFaction_LimitUp_Lord_Snow_China'):
            self.assertIn(name,names)

    def test_05_localization_and_registration_execute(self):
        lua=LuaRuntime(unpack_returned_tuples=True)
        lua.globals().read_file=lambda path:(ROOT/'_tools'/str(path).rsplit('/',1)[-1]).read_text(encoding='ascii')
        lua.execute('''
          function typeof(x)return x end
          local function dict()return {ContainsKey=function(self,k)return rawget(self,k)~=nil end,
            Add=function(self,k,v)assert(rawget(self,k)==nil);self[k]=v end}end
          CS={UnityEngine={Application={dataPath='TEST/Watcher of Realms_Data'}},
            MUF={Resource={ResourceLocationHelper={Instance={Manifest={m_hashMap=dict(),m_assetDeps=dict()}}}}},
            System={Int32='int',Array={CreateInstance=function()return{}end},
              IO={File={ReadAllText=read_file,Exists=function()return true end}}}}
        ''')
        localized=lua.execute((ROOT/'_tools/got_localization.lua').read_text())
        for name,spec in localized.items():
            agent=lua.table()
            agent[spec['getter']]=lua.eval('function(self,...)return{GetError=function()return false end}end')
            lua.globals()['CData_'+name]=agent
        lua.execute((ROOT/'_tools/got_content_patch.lua').read_text())
        result=lua.globals()['__WOR_GOT_CONTENT']
        self.assertTrue(result['installed'])
        for hero in range(2336,2342):
            self.assertTrue(result['heroes'][hero])
            self.assertNotIn('*',result['heroes'][hero])

    def test_06_ten_day_windows_and_separate_rotation_families(self):
        fixed={row['pool_id']:row for row in self.events['limited_pools']}
        end='2026-12-01T22:05:41+08:00'
        for pid,(group,hero,base) in POOLS.items():
            row=fixed[pid]
            self.assertEqual(row['end'],end)
            self.assertEqual((dt.datetime.fromisoformat(end)-dt.datetime.fromisoformat(row['begin'])).total_seconds(),864000)
            self.assertEqual(row['up_hero_ids'],[hero])
            self.assertEqual(row['up_share'],0.5)
            self.assertEqual(row['base_pool_id'],base)
            self.assertEqual(row['min_stage'],1001009)
            for name,rows in self.events['rotation']['groups'].items():
                matches=[r for r in rows if r['pool_id']==pid]
                self.assertEqual(len(matches),int(name==group))
                for entry in matches:self.assertEqual(entry['rotation_begin'],end)

    def test_07_installed_server_draw_pity_and_activity(self):
        code='''import os,sys,json,copy
from pathlib import Path
from unittest.mock import patch
r=Path(sys.argv[1]);sys.path.insert(0,str(r/'WOR_Offline/server'))
os.environ.update(WOR_CFG469=str(r/'WOR_Offline/server/cfg469.json'),
 WOR_CFGDATA=str(r/'WOR_Offline/server/cfgdata.json'),WOR_GACHA_CFG=str(r/'WOR_Offline/server/gacha_cfg.json'),
 WOR_GACHA_EVENTS=str(r/'WOR_Offline/server/gacha_events.json'),WOR_GACHA_RATES=str(r/'WOR_Offline/server/gacha_rates.json'))
import gacha as g,actserv as a,gamedata as data,state,hero_roster
data._D=data._defaults();data._D.update(heroes=[],tutorial_mode=False)
state._data=state._defaults();state._loaded=True
with patch.object(data,'flush'),patch.object(data,'stage_score',return_value=1):
 for pid,hero,base,soft in ((29881,2340,2,13),(29882,2338,2,13),(49881,2337,40001,201),(49882,2336,40001,201)):
  p=g.pool(pid);b=g.pool(base)
  assert p['activity_up_ids']==[hero] and (hero+18000,hero,5,1) in p['ups'],pid
  assert p['cost']==b['cost'] and g.pool_tier_weights(p)==g.pool_tier_weights(b),pid
  assert g._soft_id_for(pid)==a._soft_id_for(pid)==soft,pid
  for fun in (g._pity_hard,g._pity_soft,g._pity_legend,g._pity_lord):assert fun(pid)==fun(base),pid
  if pid==29882:assert g.set_chosen_up(pid,g.choose_hero_ids(p)[0])[0]
  weights=g._tier_candidates(p,5);ups=set(g.effective_up_ids(p))
  share=sum(w for h,w in weights if h[1] in ups)/sum(w for _,w in weights)
  assert abs(share-0.5)<0.01,(pid,share)
  result=g.draw(pid,10,free=True)
  assert result['ok'] and len(result['got'])==10,(pid,result)
  assert g.sc_random(result),pid
 for hero in range(2336,2342):assert hero_roster.grantable(hero),hero
 for pid in (1,2,30,40001):assert not set(range(2336,2342)) & {h[1] for h in g.pool(pid)['heroes']},pid
 from datetime import datetime
 now=int(datetime.fromisoformat('2026-11-22T12:00:00+08:00').timestamp())
 assert {row['iActivityId'] for row in a.activity_records(pool_ids=[29881,29882,49881,49882],now=now)}=={29881,29882,49881,49882}
 end=int(datetime.fromisoformat('2026-12-01T22:05:41+08:00').timestamp())
 assert not set(g.active_rotation_pool_specs(end-1)) & {29881,29882,49881,49882}
 assert not g.pool(29882)['choose_all_five_star'] and len(g.choose_hero_ids(g.pool(29882)))==72
print('INSTALLED_GOT_DRAW_PITY_ACTIVITY_PASS')
'''
        with tempfile.TemporaryDirectory(prefix='wor-got-private-') as folder:
            env=dict(os.environ,WOR_SAVE_PATH=str(Path(folder)/'save.json'))
            result=subprocess.run([sys.executable,'-X','utf8','-c',code,str(ROOT)],env=env,capture_output=True)
            self.assertEqual(result.returncode,0,(result.stdout+result.stderr).decode('utf8','replace'))

    def test_08_gear_and_artifact_caches_have_all_heroes(self):
        equip=json.loads((ROOT/'WOR_Offline/server/equip_cfg.json').read_text())
        artifact=json.loads((ROOT/'WOR_Offline/server/artifact_cfg.json').read_text())
        for hero in range(2336,2342):
            for section in ('equip_combat','recommend'):self.assertTrue(equip[section][str(hero)])
            self.assertTrue(artifact['hero_prof'][str(hero)])

    def test_09_intro_movies_are_real_media(self):
        for hero in (2336,2337,2340,2341):
            path=STREAM/'Videos'/('unit_%d_Movie.mp4'%hero)
            with path.open('rb') as stream:self.assertEqual(stream.read(8)[4:],b'ftyp')
            self.assertGreater(path.stat().st_size,1000000)

    def test_10_all_changed_tables_and_runtime_bundles_present(self):
        names=('Awakening','BUFFAttribute','BUFFAttributeGroup','EquipCombat','EquipRecommend',
               'Growing','HeroAdvanced','HeroFactionKingSkill','HeroInfo','HeroStory','Item',
               'Lottery','Skill','SkillLevelUp','Skin','Unit')
        for name in names:
            self.assertIn('_docs/muf/'+name+'.bytes',self.expected)
            self.assertIn('_docs/muf_export/'+name+'.json',self.expected)
        for name in ('Document','statescripts'):
            with (STREAM/'Document'/(name+'.unity3d')).open('rb') as stream:
                self.assertEqual(stream.read(7),b'UnityFS')


if __name__=='__main__':unittest.main(verbosity=2)
