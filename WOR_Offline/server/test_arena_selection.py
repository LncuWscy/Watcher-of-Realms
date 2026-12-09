"""PVP manual request formation must not be replaced by saved replay heroes."""
import copy
import unittest
from unittest.mock import patch

import gamedata as G
import handlers as H
import basic_pvp as A
import proto2 as P
import state


class ArenaSelectionTests(unittest.TestCase):
    def setUp(self):
        self.player=G._defaults()
        self.player.update(tutorial_mode=False,skip_stage1=False)
        for mock in (patch.object(G,'_D',self.player),patch.object(G,'flush'),
                     patch.object(state,'_loaded',True),patch.object(state,'_data',state._defaults()),
                     patch.object(A,'stage_for_today',return_value=6001131),
                     patch.object(A,'opponent_map',return_value={})):
            mock.start();self.addCleanup(mock.stop)
        self.heroes=[G.add_hero(bid) for bid in (2001,2002,2003)]
        self.ids=[h['iHeroId'] for h in self.heroes]
        self.old=[[self.ids[0],1,0]]
        self.new=[[self.ids[1],1,1],[self.ids[2],2,0]]
        G.set_team(1,self.old)
        A.save_replay(6001131,dict(fight_uid=444,hero_ids=[self.ids[0]],
            fight_heroes=self.old,frame_infos=[dict(iIdx=1,iCmd=1000,vParams=[1],iUid=1)]))

    def start(self,members=None,auto=False,stage=6001131):
        values=dict(iStageId=stage,iTeamId=1,iAutoFightSetNum=int(auto))
        if members is not None:
            values['vFightHeros']=[dict(iHeroId=h,iSquadId=s,iLordPosition=l) for h,s,l in members]
            if not members:
                from sdp import w_vec
                values['vFightHeros']={'__raw':w_vec(2,[])}
        ctx=dict(seq=19,cs=P.enc_wrap(10603,values))
        _,label=H.HANDLERS[10603](ctx)
        return ctx,label

    def test_native_manual_request_beats_old_record_without_10403(self):
        ctx,label=self.start(self.new)
        self.assertFalse(ctx.get('response_code'),label)
        self.assertEqual(ctx['fight']['heroes'],self.ids[1:])
        self.assertEqual(ctx['fight']['team_members'],self.new)
        self.assertEqual(G.team(1)[1],self.old)
        for sid in A.replay_stages(6001131):
            self.assertEqual(G.team(sid)[1],self.new)
        self.assertEqual(A.replay_record(6001131)['hero_ids'],[self.ids[0]])

    def test_auto_still_uses_the_recorded_formation_not_manual_selection(self):
        self.start(self.new)
        ctx,label=self.start(self.new,auto=True)
        self.assertFalse(ctx.get('response_code'),label)
        self.assertEqual(ctx['fight']['heroes'],[self.ids[0]])
        self.assertEqual(ctx['fight']['team_members'],self.old)

    def test_manual_without_inline_heroes_uses_explicit_team_slot(self):
        G.set_team(2,self.new)
        ctx=dict(seq=20,cs=P.enc_wrap(10603,dict(iStageId=6001131,iTeamId=2)))
        _,label=H.HANDLERS[10603](ctx)
        self.assertFalse(ctx.get('response_code'),label)
        self.assertEqual(ctx['fight']['team_members'],self.new)

    def test_invalid_duplicate_or_empty_request_never_falls_back_to_starters(self):
        for members in ([],[[999999,1,0]],[self.new[0],self.new[0]]):
            before=copy.deepcopy({k:self.player[k] for k in ('teams','team','currency','heroes')})
            ctx,_=self.start(members)
            self.assertEqual(ctx.get('response_code'),1200)
            self.assertNotIn('fight',ctx)
            self.assertEqual({k:self.player[k] for k in before},before)

    def test_mode_change_only_updates_today_shared_slots_and_survives_json_reload(self):
        import json
        other=A.replay_stages(6001132)
        self.player['teams'].update({str(sid):copy.deepcopy(self.old) for sid in other})
        ctx,label=self.start(self.new,stage=6001531)
        self.assertFalse(ctx.get('response_code'),label)
        self.player.update(json.loads(json.dumps(self.player)))
        for sid in other:self.assertEqual(G.team(sid)[1],self.old)
        for sid in A.replay_stages(6001131):self.assertEqual(G.team(sid)[1],self.new)


if __name__=='__main__':unittest.main(verbosity=2)
