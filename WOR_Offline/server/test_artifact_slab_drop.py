"""Artifact slab misses must remain misses through settlement and reward pushes."""
import copy
import unittest
from unittest.mock import patch

import artifact_rewards as A
import cfg469
import gamedata as G
import gallery_bossrush as expedition
import handlers as H
import proto2 as P
import state


class ArtifactSlabTests(unittest.TestCase):
    def setUp(self):
        self.player=G._defaults()
        self.player.update(stages={'4009022':3,'1007009':3},heroes=[],teams={},
                           tutorial_mode=False,skip_stage1=False)
        for mock in (patch.object(G,'_D',self.player),patch.object(G,'flush'),
                     patch.object(state,'_loaded',True),patch.object(state,'_data',state._defaults()),
                     patch('quest_taps.emit')):
            mock.start();self.addCleanup(mock.stop)

    @staticmethod
    def slab_rewards(rewards):
        return [(i,n) for i,n in rewards if 56300<=int(i)<=56317]

    def finish(self,roll,sid=4009022,scene=1):
        self.player['stages'][str(sid)]=3
        ctx={'cs':P.enc_wrap(10605,{'stCS':{'iStageId':sid,'iScore':3},
                                   'iFightSceneType':scene})}
        with patch.object(A._rng,'randint',side_effect=lambda lo,hi:roll if hi==100000000 else lo):
            body,label=H.h_stage_finish(ctx)
        self.assertFalse(ctx.get('response_code'),label)
        return ctx,body

    def test_36_background_clears_with_35_misses_issue_only_one_slab(self):
        shown=0
        for index in range(36):
            ctx,_=self.finish(800000 if index==35 else 800001)
            shown+=sum(n for i,n in self.slab_rewards(ctx['finish']['reward']))
            H.post_push(ctx,10605)
        self.assertEqual(shown,1)
        self.assertEqual(len(expedition.expedition()['keys']),1)
        self.assertEqual(G.item_count(56308),0)

    def test_artifact22_configured_probability_is_08_percent_and_not_equipment_override(self):
        rows=[row for row in A.groups(4009022) if self.slab_rewards(row[3])]
        self.assertEqual([(w,s,icons) for _,w,s,icons,_ in rows],
                         [(800000,100000000,[(56308,1)])])
        with patch.object(A._rng,'randint',side_effect=lambda lo,hi:800001 if hi==100000000 else lo):
            self.assertEqual(self.slab_rewards(A.roll(4009022)),[])

    def test_misses_in_all_10_artifact_slab_layers_stay_misses_in_manual_background_and_sweep(self):
        checked=[]
        for sid,stage in A._tables()[0].items():
            if int(stage.get('m_ChapterId') or 0)!=3004:continue
            if not cfg469.slab_drop_items(sid):continue
            checked.append(sid)
            for scene in (0,1,2):
                with self.subTest(stage=sid,scene=scene):
                    ctx,_=self.finish(100000000,sid,scene)
                    self.assertEqual(self.slab_rewards(ctx['finish']['reward']),[])
                    self.assertNotIn(20246,[op for op,_,_ in H.post_push(ctx,10605)])
        self.assertEqual(len(checked),10)
        self.assertEqual(expedition.expedition()['keys'],{})

    def test_winning_roll_grants_once_and_repeated_push_does_not_duplicate(self):
        ctx,body=self.finish(800000)
        self.assertEqual(self.slab_rewards(ctx['finish']['reward']),[(56308,1)])
        self.assertEqual(G.item_count(56308),1)
        pushes=H.post_push(ctx,10605)
        self.assertEqual(sum(op==20246 for op,_,_ in pushes),1)
        self.assertEqual(len(expedition.expedition()['keys']),1)
        self.assertNotIn(20246,[op for op,_,_ in H.post_push(ctx,10605)])
        self.assertEqual(len(expedition.expedition()['keys']),1)

    def test_non_slab_artifact_materials_and_quantities_are_preserved(self):
        expected=[(18,21),(6060,5),(828002,4),(828003,4),(828004,1)]
        ctx,_=self.finish(800001)
        actual=[(i,n) for i,n in ctx['finish']['reward'] if i in {i for i,n in expected}]
        self.assertEqual(sorted(actual),expected)


if __name__=='__main__':unittest.main(verbosity=2)
