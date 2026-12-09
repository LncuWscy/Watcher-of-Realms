"""Equipment dungeon battle tests with private save and configured chapter gates."""
import copy
import time
import unittest
from unittest.mock import patch

import verify_guild_contract as G
import equip_dungeon as D
import equip_secret as E


class DungeonTest(unittest.TestCase):
    def setUp(self):
        data = G.gd._defaults()
        data.update(heroes=[], teams={}, items={}, equips=[], artifacts=[],
                    stages={str(s):3 for s in (4006018,4007018,4008018)},
                    tutorial_mode=False, skip_stage1=False)
        p=patch.object(G.gd,'_D',data);p.start();self.addCleanup(p.stop)
        self.now=[1794355200]
        p=patch.object(G.us,'now',side_effect=lambda:self.now[0]);p.start();self.addCleanup(p.stop)
        h=G.gd.add_hero(2001)
        h.update(iLevel=60,iStarLevel=6,iSublimLevel=6)
        G.gd.set_team(1,[[h['iHeroId'],1,0]])
        G.gd.set_currency(energy=1000,coin=10000,diamond=1000)
        for key in (214,215,216,217):G.gd.add_item(key,5)
        E.sync_period()
        self.sid=5009001

    def call(self,op,values,error=0,ctx=None,seq=0):
        ctx={} if ctx is None else ctx
        ctx.pop('response_code',None)
        raw,label=G.handlers.dispatch(op,seq=seq,cs=G.proto2.enc_wrap(op,values),ctx=ctx)
        self.assertEqual(ctx.get('response_code',0),error,label)
        from sdp import parse_struct
        fs,used=parse_struct(raw);self.assertEqual(used,len(raw))
        pushes=G.handlers.post_push(ctx,op)
        return ctx,fs,pushes

    def begin(self,error=0,ctx=None,seq=0,**extra):
        time.sleep(.003)
        value={'iStageId':self.sid,'iTeamId':1};value.update(extra)
        return self.call(10603,value,error,ctx,seq)[0]

    def finish(self,ctx,score=3,error=0,**extra):
        info={'iStageId':self.sid,'iFightUid':ctx['fight']['uid'],'iScore':score}
        info.update(extra)
        return self.call(10605,{'stCS':info,'iFightSceneType':ctx['fight'].get('scene',0)},error,ctx)[0]

    def resources(self):
        return copy.deepcopy({k:G.gd.doc().get(k) for k in ('currency','items','heroes','equips','artifacts','stages')})

    def test_all_three_chapters_can_start_and_receive_equipment(self):
        for self.sid,key in ((5009001,215),(5009101,216),(5009201,217)):
            before=self.resources()
            ctx=self.begin()
            self.assertEqual(G.gd.item_count(key),before['items'][str(key)])
            self.finish(ctx)
            self.assertEqual(G.gd.item_count(key),before['items'][str(key)]-1)
            self.assertEqual(G.gd.item_count(214),before['items']['214'])
            self.assertGreater(len(G.gd.equips()),len(before['equips']))
            self.assertEqual(G.gd.stage_score(self.sid),3)
            self.assertEqual(E.challenge_used(),(self.sid-5009001)//100+1)
            first_crystals=sum(n for i,n in D.cfg469.stage_rewards(self.sid)['first_drop'] if i==213)
            self.assertEqual(G.gd.item_count(213)-before['items'].get('213',0),10+first_crystals)

    def test_real_preconditions_are_required(self):
        G.gd.doc()['stages']={}
        before=self.resources();self.begin(error=3249);self.assertEqual(before,self.resources())
        G.gd.doc()['stages']={'4006018':3}
        # Function 128's OR gate is separate from the stage's configured AND.
        self.assertTrue(E.is_open())
        self.begin(error=3249)

    def test_screenshot_progress_in_raid_three_does_not_complete_raid_one_and_two(self):
        G.gd.doc()['stages']={'4008018':3}
        before=self.resources()
        for self.sid in (5009001,5009101,5009201):
            self.begin(error=3249)
            self.assertEqual(before,self.resources())

    def test_twenty_owned_keys_means_one_key_per_success_not_twenty(self):
        G.gd.doc()['items']={'217':20,'214':0}
        self.sid=5009201
        before=self.resources()
        ctx=self.begin()
        after=self.resources()
        for key in ('currency','items','stages','equips','artifacts'):
            self.assertEqual(before[key],after[key])
        self.finish(ctx)
        self.assertEqual(G.gd.item_count(217),19)
        self.assertEqual(G.gd.item_count(214),0)
        self.finish(ctx)
        self.assertEqual(G.gd.item_count(217),19)

    def test_all_current_dungeon_stages_follow_native_progression(self):
        stages=E.secret_stages()
        self.assertEqual(len(stages),39)
        for key in (215,216,217):G.gd.add_item(key,50)
        for number,self.sid in enumerate(stages,1):
            ctx=self.begin();self.finish(ctx)
            self.assertEqual(G.gd.stage_score(self.sid),3)
            self.assertEqual(E.challenge_used(),number)

    def test_other_chapters_key_does_not_allow_entry(self):
        G.gd.doc()['items']={'216':9}
        before=self.resources();self.begin(error=1200);self.assertEqual(before,self.resources())

    def test_permanent_key_fallback(self):
        G.gd.doc()['items']={'214':2,'216':9}
        ctx=self.begin();self.finish(ctx)
        self.assertEqual(G.gd.item_count(214),1)
        self.assertEqual(G.gd.item_count(216),9)

    def test_unlocked_stage_chain_uses_real_prerequisites(self):
        self.sid=5009007
        self.begin(error=3249)
        G.gd.set_stage_score(5009002,3)
        ctx=self.begin();self.finish(ctx)
        self.assertEqual(G.gd.stage_score(self.sid),3)

    def test_failure_and_practice_do_not_grant_or_spend_key(self):
        for practice,score in ((0,0),(1,3)):
            ctx=self.begin(iPractice=practice)
            before=self.resources()
            self.finish(ctx,score)
            self.assertEqual(before,self.resources())
            self.assertEqual(E.challenge_used(),0)

    def test_duplicate_result_does_not_duplicate_loot_or_key(self):
        ctx=self.begin();self.finish(ctx)
        before=self.resources()
        self.finish(ctx);self.assertEqual(before,self.resources())
        self.assertEqual(E.challenge_used(),1)
        self.finish(ctx,score=2,error=1358)

    def test_repeat_clear_only_grants_one_normal_crystal_reward(self):
        ctx=self.begin();self.finish(ctx)
        before=G.gd.item_count(213)
        ctx=self.begin();self.finish(ctx)
        self.assertEqual(G.gd.item_count(213)-before,10)

    def test_foreign_and_unissued_results_rejected(self):
        ctx=self.begin()
        with patch.object(G.us,'my_uid',return_value=999):
            self.finish(ctx,error=3201)
        with patch.object(G.us,'my_zone',return_value=999):
            self.finish(ctx,error=3201)
        self.call(10605,{'stCS':{'iStageId':self.sid,'iFightUid':999,'iScore':3}},error=3201)

    def test_zero_energy_is_allowed_without_stamina_cost(self):
        G.gd.doc()['currency']['energy']=0
        ctx=self.begin();self.finish(ctx)
        self.assertEqual(G.gd.doc()['currency']['energy'],0)

    def test_resource_failure_rolls_back_whole_entry(self):
        before=self.resources()
        with patch.object(G.gd,'spend_stage_energy',return_value={'ok':False,'reason':'injected'}):
            self.begin(error=1200)
        self.assertEqual(before,self.resources())
        self.assertEqual(D.fights(),{})

    def test_key_removed_before_settlement_rejects_without_rewards(self):
        ctx=self.begin()
        G.gd.doc()['items']={}
        before=self.resources();self.finish(ctx,error=1200);self.assertEqual(before,self.resources())

    def test_reward_failure_restores_key_progress_and_rewards(self):
        ctx=self.begin();before=self.resources()
        import equip_store
        with patch.object(equip_store,'create',side_effect=RuntimeError('injected')):
            self.finish(ctx,error=3201)
        self.assertEqual(before,self.resources())
        self.assertEqual(E.challenge_used(),0)
        self.finish(ctx)

    def test_partial_reward_failure_rolls_back_already_created_equipment(self):
        ctx=self.begin();before=self.resources()
        import equip_store
        import equip_drop
        create=equip_store.create
        calls=[]
        def partial(*args,**kwargs):
            calls.append(args)
            if len(calls)==2:raise RuntimeError('injected partial drop failure')
            return create(*args,**kwargs)
        roll=equip_drop.roll_equipment(self.sid)[0]
        with patch.object(equip_drop,'roll_equipment',return_value=[roll,roll]):
            with patch.object(equip_store,'create',side_effect=partial):
                self.finish(ctx,error=3201)
        self.assertEqual(len(calls),2)
        self.assertEqual(before,self.resources())
        self.assertEqual(E.challenge_used(),0)
        self.finish(ctx)

    def test_restart_has_independent_issue_and_settlement(self):
        ctx=self.begin();self.finish(ctx)
        old=ctx['fight']['uid']
        self.call(10617,{'iStageId':self.sid},ctx=ctx)
        self.assertNotEqual(ctx['fight']['uid'],old)
        self.finish(ctx)
        self.assertEqual(E.challenge_used(),2)
        self.assertEqual(G.gd.item_count(215),3)

    def test_closed_period_or_stale_finish_rejected(self):
        period=E.current_period()
        self.now[0]=period['iEndTime']-60
        ctx=self.begin()
        self.now[0]=period['iEndTime']+1
        G.gd.recover_energy()
        before=self.resources()
        self.finish(ctx,error=3256)
        self.begin(error=3256)
        self.assertEqual(before,self.resources())

    def test_period_limit_is_enforced_before_entry(self):
        G.us.equip_secret()['challengeTimes']=E.challenge_limit()
        self.begin(error=1200)

    def test_no_heroes_cannot_reuse_old_fight(self):
        ctx=self.begin()
        G.gd.doc()['heroes']=[];G.gd.doc()['teams']={}
        before=self.resources()
        self.begin(error=1200,ctx=ctx,seq=1)
        self.assertEqual(before,self.resources())
        self.assertEqual(len(D.fights()),1)

    def test_issued_and_settled_fights_survive_save_reload(self):
        ctx=self.begin()
        G.gd.flush();G.state.load(G.state.SAVE_PATH);G.gd._D=None;G.gd.load()
        self.finish(ctx)
        before=self.resources()
        G.gd.flush();G.state.load(G.state.SAVE_PATH);G.gd._D=None;G.gd.load()
        self.finish(ctx)
        self.assertEqual(before,self.resources())
        self.assertEqual(E.challenge_used(),1)

    def test_buff_is_awarded_once_and_preserves_first_time(self):
        self.sid=next(s for s in E.secret_stages() if E.stage_buffs(s))
        for sid in E._pre_ids(D.cfg469.stage(self.sid)):G.gd.set_stage_score(sid,3)
        ctx=self.begin();self.finish(ctx)
        buffs=copy.deepcopy(G.us.equip_secret()['buff'])
        self.assertTrue(buffs)
        self.now[0]+=5
        ctx=self.begin();self.finish(ctx)
        self.assertEqual(G.us.equip_secret()['buff'],buffs)

    def test_next_period_resets_count_and_rejects_old_fight(self):
        period=E.current_period()
        self.now[0]=period['iEndTime']-60
        old=self.begin()
        following=next(p for p in E.zone_periods() if p['iBeginTime']>period['iBeginTime'])
        self.now[0]=following['iBeginTime']+1
        self.finish(old,error=3256)
        G.us.equip_secret()['challengeTimes']=E.challenge_limit(period)
        ctx=self.begin();self.finish(ctx)
        self.assertEqual(E.challenge_used(),1)
        self.assertEqual(G.us.equip_secret()['periodId'],following['m_ID'])

    def test_generic_callback_cannot_fabricate_progress(self):
        before=self.resources()
        self.assertFalse(E.on_stage_finish(self.sid,3))
        self.assertEqual(before,self.resources())
        self.assertEqual(E.challenge_used(),0)

    def test_sweep_requires_real_stage_completion(self):
        self.begin(error=3249,iFightSceneType=2)
        G.gd.set_stage_score(self.sid,3)
        ctx=self.begin(iFightSceneType=2);self.finish(ctx)
        self.assertEqual(E.challenge_used(),1)


if __name__=='__main__':
    unittest.main(verbosity=2)
