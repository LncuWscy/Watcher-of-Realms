"""Equipment reroll transactions and six-artifact dependency delivery regressions."""
import copy
import hashlib
import json
from pathlib import Path
import random
import unittest
from unittest.mock import patch

from _portroot import ROOT as _ROOT
from lupa.lua53 import LuaRuntime
import equip_cfg as C
import equip_handlers as H
import equip_sys as E
import equip_workshop as W
import gamedata as G
import proto2
from sdp import parse_struct
import test_equip_workshop as fixture_tests

ROOT=Path(_ROOT)
ARTIFACTS={216301:2337,216401:2339,216501:2341,217701:2336,217801:2338,217901:2340}


class LowRandom:
    def __init__(self):self.calls=[]
    def randrange(self,n):self.calls.append(n);return 0
    def randint(self,a,b):return a


class EquipmentArtifactSyncTests(unittest.TestCase):
    def setUp(self):
        self.fixture=fixture_tests.EquipmentTests();self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        self.player=self.fixture.player

    def test_all_modern_attribute_pools_include_base_and_keep_weights(self):
        for pool in range(301,315):
            row=C.vice_attr_pool(pool)
            for star in (3,6,8,13):
                key=E._star_key(star)
                base=sorted(E._range_of(row['m_Star%sBaseState'%key]))[0]
                low=sorted(E._range_of(row['m_Star%sLevelupState'%key][0]))[0]
                rng=LowRandom()
                value=E.vice_value(711001,star,16,pool,rng=rng,deterministic=False)
                self.assertEqual(value,max(1,base+low),(pool,star))
                self.assertEqual(rng.calls[0],sum(row['m_MilepostWeighted']))

    def test_new_defence_percent_lowest_is_three_percent(self):
        for pool in (306,308):
            self.assertEqual(E.vice_value(711001,6,16,pool,rng=LowRandom(),deterministic=False),300)

    def test_modern_values_follow_configured_step_and_cap(self):
        for pool in range(301,315):
            row=C.vice_attr_pool(pool)
            for seed in range(20):
                value=E.vice_value(711001,6,16,pool,rng=random.Random(seed),deterministic=False)
                base=E._range_of(row['m_StarSixBaseState'])[0]
                step=max(1,row['m_LevelupStateMinNum'])
                self.assertEqual((value-base)%step,0)
                self.assertLessEqual(value,E.vice_show_max(pool,6))

    def test_legacy_pool_calculation_is_not_changed(self):
        row=copy.deepcopy(C.vice_attr_pool(308))
        with patch.object(E,'vice_attr_of',return_value=(17,row)):
            self.assertEqual(E.vice_value(711001,6,16,100,rng=LowRandom(),deterministic=False),1)

    def test_recast_and_advanced_recast_keep_types_pools_and_order(self):
        for func,star in ((7,6),(8,8),(9,6),(10,8)):
            equip=self.fixture.equip(star=star)
            old=copy.deepcopy(equip)
            self.fixture.call(21335,{'iEquipUid':equip['iItemUid'],'iReforgeType':func})
            candidate=W.pending()['equip']
            signature=lambda e:[(r['iPoolId'],r['iAttrId']) for r in e['vViceAttrList']]
            self.assertEqual(signature(candidate),signature(old))
            self.assertEqual(equip,old)
            self.fixture.call(21337,{'bTheNewOne':True})
            self.assertEqual(signature(equip),signature(old))

    def test_single_reforge_changes_only_selected_attribute_with_correct_formula(self):
        for kind in (0,1):
            equip=self.fixture.equip(star=6 if kind==0 else 8)
            # Use real modern pools and attributes, not arbitrary unknown types.
            pools=(301,302,306,308)
            equip['vViceAttrList']=[dict(iPoolId=p,iAttrId=E.vice_attr_from_pool(p),iValue=3000) for p in pools]
            before=copy.deepcopy(equip['vViceAttrList']);selected=306
            raw=proto2.enc_wrap(21347,{'iEquipUid':equip['iItemUid'],'iAttrId':selected,'uiType':kind})
            with patch.object(W,'_rng',LowRandom()):
                ctx={'cs':raw};_,label=W.h_reforge_one(ctx)
            self.assertNotIn('response_code',ctx,label)
            for old,new in zip(before,equip['vViceAttrList']):
                if old['iPoolId']==selected:
                    # LowRandom selects the advanced hammer's new max-roll ticket.
                    expected=E.vice_show_max(selected,8) if kind else 300
                    self.assertEqual(new['iValue'],expected)
                else:self.assertEqual(new,old)

    def test_darknight_gem_disk_failure_rolls_back_every_mutation(self):
        equip=self.fixture.equip(star=8)
        for kind in (0,1):
            before=copy.deepcopy(self.player)
            ctx={'cs':proto2.enc_wrap(21005,{'uiEquipUid':equip['iItemUid'],'uiType':kind})}
            with patch.object(G,'flush',side_effect=OSError('injected disk failure')):
                _,label=H.h_master_attr_grow(ctx)
            self.assertEqual(ctx.get('response_code'),1,label)
            self.assertEqual(self.player,before)
            self.assertNotIn('equip_cost',ctx)
            self.assertNotIn('equip_push',ctx)

    def test_darknight_and_perfect_gem_charge_native_plan_once(self):
        import equip_gem
        for kind in (0,1):
            equip=self.fixture.equip(star=8)
            plan=equip_gem.plan(equip,kind)
            before={i:G.item_count(i) for i,n in plan['cost']}
            ctx={'cs':proto2.enc_wrap(21005,{'uiEquipUid':equip['iItemUid'],'uiType':kind})}
            _,label=H.h_master_attr_grow(ctx)
            self.assertNotIn('response_code',ctx,label)
            for i,n in plan['cost']:self.assertEqual(G.item_count(i),before[i]-n)

    def test_declining_recast_keeps_existing_equipment(self):
        equip=self.fixture.equip();before=copy.deepcopy(equip)
        self.fixture.call(21335,{'iEquipUid':equip['iItemUid'],'iReforgeType':7})
        self.fixture.call(21337,{'bTheNewOne':False})
        self.assertEqual(equip,before)

    def test_confirmation_recovery_wrapper_remains_installed(self):
        source=(ROOT/'WOR_Offline/server/equip_workshop.py').read_text(encoding='utf-8-sig')
        self.assertIn('from equipment_confirm_recovery import install',source)
        self.assertTrue((ROOT/'WOR_Offline/server/equipment_confirm_recovery.py').is_file())

    def test_all_reviewed_dependency_members_are_exact_and_nested(self):
        expected=json.loads((ROOT/'_tools/selfcheck/equipment_artifact_sync_expected.json').read_bytes())
        delivery=json.loads((ROOT/'dlc-delivery.json').read_bytes())['files']
        for name,digest in expected['files'].items():
            self.assertEqual(hashlib.sha256((ROOT/name).read_bytes()).hexdigest(),digest,name)
            self.assertEqual(delivery[name],digest,name)

    def test_six_artifact_server_and_export_hero_mapping(self):
        cache=json.loads((ROOT/'WOR_Offline/server/artifact_cfg.json').read_bytes())
        table=json.loads((ROOT/'_docs/muf_export/Artifact.json').read_bytes())
        columns=[c[0] if isinstance(c,list) else c for c in table['hdr']]
        for iid,hero in ARTIFACTS.items():
            self.assertEqual(cache['artifact'][str(iid)]['m_HeroExclusive'],hero)
        # Exports have the same source rows; lookup via column names, never row offsets.
        self.assertTrue(columns)
        rows=[dict(zip(columns,r)) for r in table['rows']]
        for iid,hero in ARTIFACTS.items():
            row=next(r for r in rows if r.get('m_Id')==iid)
            self.assertEqual(row['m_HeroExclusive'],hero)

    def test_six_artifact_localization_and_icon_dependencies(self):
        lua=LuaRuntime(unpack_returned_tuples=True)
        text=lua.execute((ROOT/'_tools/got_localization.lua').read_text())
        graph=lua.execute((ROOT/'_tools/got_resources.lua').read_text())
        names={r['name']:r for r in graph.values()}
        keys={r['key'] for r in graph.values()}
        for iid in ARTIFACTS:
            name=text['Artifact']['rows'][str(iid)]['m_mName']
            self.assertTrue(name);self.assertNotIn('测试',name)
            for symbol in ('Atlas_Item/Item_','Atlas_Item_Part/Item_','Atlas_Skill/skill_','Atlas_Skill_Part/skill_'):
                row=names[symbol+str(iid)]
                for dep in row['deps'].values():self.assertIn(dep,keys)

    def test_six_artifact_shop_keeps_source_disabled_state(self):
        import got_artifact_shop as shop
        cfg=shop.config()
        self.assertFalse(cfg['enabled'])
        self.assertEqual({r['m_ItemId'] for r in cfg['products']},set(ARTIFACTS))
        self.assertEqual(shop.products(),[])
        original={'sCommParamSdp':b'inactive data'}
        self.assertIs(shop.extend_record(original),original)


if __name__=='__main__':unittest.main(verbosity=2)
