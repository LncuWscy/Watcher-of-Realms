"""Boss book periods, actual integral and economy tests on a private save."""
import copy
from collections import Counter
import json
import os
from pathlib import Path
import time
import unittest
from unittest.mock import patch

import verify_guild_contract as G
import bossbook as B

WIRES=[]


class BossBookTest(unittest.TestCase):
    def setUp(self):
        data=G.gd._defaults()
        data.update(heroes=[],teams={},items={},equips=[],artifacts=[],
                    # The dedicated score stage is entered only after the
                    # four ordinary training nodes have been cleared.
                    stages={'1008004':3, '5101004':3},
                    tutorial_mode=False,skip_stage1=False)
        p=patch.object(G.gd,'_D',data);p.start();self.addCleanup(p.stop)
        self.now=[B.settings()['anchor']+3600]
        p=patch.object(G.us,'now',side_effect=lambda:self.now[0]);p.start();self.addCleanup(p.stop)
        self.hero=G.gd.add_hero(2001)
        self.hero.update(iLevel=60,iStarLevel=6,iSublimLevel=6)
        G.gd.set_team(1,[[self.hero['iHeroId'],1,0]])
        G.gd.set_currency(coin=100000,diamond=10000,energy=1000)
        self.issue=B.schedule()['id'];self.bid=B.schedule()['bosses'][0]
        # BossRush bookkeeping belongs to the configured fifth/boss stage.
        # The chapter's first four nodes are ordinary training stages and are
        # covered by the generic stage-chain test instead.
        self.sid=int(B.legacy.bossrush_base()[self.bid]['m_BossStage'])
        previous = int((B.cfg469.stage(self.sid) or {}).get('m_PreStageId') or 0)
        if previous:
            G.gd.doc()['stages'][str(previous)] = 3

    def call(self,op,values=None,error=0,ctx=None,seq=0):
        ctx={} if ctx is None else ctx
        ctx.pop('response_code',None)
        raw,label=G.handlers.dispatch(op,seq=seq,cs=G.proto2.enc_wrap(op,values or {}),ctx=ctx)
        self.assertEqual(ctx.get('response_code',0),error,label)
        from sdp import parse_struct
        fields,used=parse_struct(raw);self.assertEqual(used,len(raw))
        pushes=G.handlers.post_push(ctx,op)
        if not error:
            WIRES.append((op+1,raw.hex()))
            WIRES.extend((p[0],p[1].hex()) for p in pushes)
        return ctx,fields,pushes

    def begin(self,error=0,**extra):
        time.sleep(.003)
        values={'iStageId':self.sid,'iTeamId':1,'uiBossRushIssue':B.schedule()['id']}
        values.update(extra)
        ctx,_,_=self.call(10603,values,error)
        return (ctx.get('fight') or {}).get('uid'),ctx

    def finish(self,uid,score=100000,stars=3,error=0,**extra):
        payload={'iStageId':self.sid,'iFightUid':uid,'iScore':stars,'iFinishTotalTime':43123,
                 'mCommonScore':{1:score}}
        payload.update(extra)
        return self.call(10605,{'stCS':payload},error)

    def finish_fields(self,uid,score=100000,stars=3):
        payload={'iStageId':self.sid,'iFightUid':uid,'iScore':stars,'iFinishTotalTime':43123,
                 'mCommonScore':{1:score}}
        return self.call(10605,{'stCS':payload})[1]

    def best(self):
        return B.period(self.issue)['best'].get(str(self.bid),{})

    def test_three_day_unique_issues_and_all_templates(self):
        conf=B.settings();self.assertEqual(conf['periodSeconds'],3*86400)
        for kind,key in ((1,'normalTemplates'),(3,'hardTemplates')):
            seen=[]
            for cycle in range(len(conf[key])*2):
                first=conf['anchor']+cycle*conf['periodSeconds']
                left=B.schedule(kind,first);right=B.schedule(kind,first+259199)
                self.assertEqual(left,right)
                self.assertEqual(left['templateId'],conf[key][cycle%len(conf[key])])
                self.assertEqual(B.schedule(kind,first+259200)['id'],left['id']+1)
                seen.append(left['id'])
            self.assertEqual(len(seen),len(set(seen)))

    def test_gate_and_stage_prerequisites_not_bypassed(self):
        G.gd.doc()['stages']={}
        self.begin(error=3249)
        G.gd.doc()['stages']={'1008004':1}
        self.begin(error=3249)
        previous = int((B.cfg469.stage(self.sid) or {}).get('m_PreStageId') or 0)
        G.gd.doc()['stages'][str(previous)] = 1
        self.begin()

    def test_wrong_issue_and_inactive_boss_rejected(self):
        self.begin(uiBossRushIssue=self.issue+1,error=3201)
        other=next(b for b in B.legacy.bossrush_base() if b<100 and b not in B.schedule()['bosses'])
        sid=B.legacy.bossrush_base()[other]['m_BossStage']
        self.begin(iStageId=sid,error=3256)

    def test_integral_is_not_stars_and_real_report(self):
        uid,_=self.begin();fields=self.finish_fields(uid,score=1234567,stars=2)
        self.assertEqual(self.best()['score'],1234567)
        self.assertEqual(G.gd.stage_score(self.sid),2)
        report=self.best()['report']
        self.assertEqual(report['iUsedTime'],43123)
        self.assertEqual(report['vHeroProfileData'][0]['iBaseId'],2001)
        # The battle-end UI gets the BossRush integral from mCommonScore[1],
        # while iScore remains the ordinary star count.
        from sdp import T_SBEG, T_MAP
        top=fields[0].value if len(fields)==1 and fields[0].typ==T_SBEG else fields
        stsc=next(f for f in top if f.tag==1 and f.typ==T_SBEG)
        common=next(f for f in stsc.value if f.tag==34 and f.typ==T_MAP)
        pairs=common.value[1]
        self.assertEqual([(pairs[i].value,pairs[i+1].value) for i in range(0,len(pairs),2)],[(1,1234567)])

    def test_duplicate_finish_and_reopened_fight_rejected(self):
        uid,ctx=self.begin();self.finish(uid)
        before=copy.deepcopy(B.period(self.issue))
        self.finish(uid)
        self.assertEqual(before,B.period(self.issue))
        self.finish(uid,score=100001,error=1358)
        self.call(10603,{'iStageId':self.sid,'iTeamId':1},ctx=ctx,error=1358)

    def test_missing_integral_cannot_be_replaced_by_stars(self):
        uid,_=self.begin();self.finish(uid,mCommonScore={},error=3201)
        self.assertFalse(self.best())

    def test_practice_has_no_points_or_unlock(self):
        uid,_=self.begin(iPractice=1);self.finish(uid)
        self.assertFalse(self.best());self.assertEqual(G.gd.stage_score(self.sid),0)

    def test_auto_restart_issues_a_settleable_fight(self):
        uid,ctx=self.begin();self.finish(uid)
        self.call(10617,{'iStageId':self.sid},ctx=ctx)
        new=ctx['fight']['uid'];self.assertNotEqual(new,uid)
        self.finish(new,score=200000)
        self.assertEqual(self.best()['score'],200000)

    def test_cross_period_score_shop_claims_are_separate(self):
        uid,_=self.begin();self.finish(uid)
        before=copy.deepcopy(B.period(self.issue))
        self.now[0]=B.schedule()['end']
        self.finish(uid,error=3201)
        current=B.period(B.schedule()['id'])
        self.assertEqual(current['best'],{});self.assertEqual(current['shop'],{})
        self.assertEqual(before,B.period(self.issue))
        self.assertEqual(B.state()['book'][str(self.bid)]['iScore'],100000)

    def test_reward_claim_is_immediate_cumulative_and_idempotent(self):
        from sdp import T_SBEG, T_VEC
        uid,_=self.begin();score=100000000
        before=copy.deepcopy(G.gd.doc()['items'])
        _,fields,_=self.finish(uid,score=score)
        row=B.period(self.issue)
        tiers=B.reward_rows(row,self.bid)
        expected=[r['dan'] for r in tiers if r['score']<=score]
        self.assertEqual(row['claims'][str(self.bid)],expected)
        self.assertTrue(row['receipts']['rewards'][-1]['automatic'])
        selected=[r for r in tiers if r['dan'] in expected]
        expected_items=[{'iID':iid,'iNum':num} for tier in selected for iid,num in tier['items']]
        top=fields[0].value if len(fields)==1 and fields[0].typ==T_SBEG else fields
        stsc=next(f for f in top if f.tag==1 and f.typ==T_SBEG)
        rewards=next(f for f in stsc.value if f.tag==2 and f.typ==T_VEC)
        self.assertEqual([(x.value[0].value,x.value[1].value) for x in rewards.value[1]],
                         [(r['iID'],r['iNum']) for r in expected_items])
        credited=Counter()
        for iid,num in row['receipts']['rewards'][-1]['items']:
            credited[iid]+=num
        for iid,num in credited.items():
            self.assertEqual(G.gd.item_count(iid)-before.get(str(iid),0),num)
        economy=copy.deepcopy(G.gd.doc()['items'])
        # Some client builds still send a separate claim RPC after settlement.
        # It must become a harmless no-op after automatic settlement.
        self.call(22605,{'iIssueId':self.issue,'vBossId':[self.bid]})
        self.assertEqual(row['claims'][str(self.bid)],expected)
        _,retry_fields,_=self.finish(uid,score=score)
        retry_top=retry_fields[0].value if len(retry_fields)==1 and retry_fields[0].typ==T_SBEG else retry_fields
        retry_sc=next(f for f in retry_top if f.tag==1 and f.typ==T_SBEG)
        retry_rewards=next(f for f in retry_sc.value if f.tag==2 and f.typ==T_VEC)
        self.assertEqual(len(retry_rewards.value[1]),len(expected_items))
        self.assertEqual(economy,G.gd.doc()['items'])
        self.call(22601);self.assertEqual(economy,G.gd.doc()['items'])
        self.call(22605,{'iIssueId':self.issue,'vBossId':[self.bid]})

    def test_unclaimed_normal_rewards_are_auto_granted_at_rollover(self):
        uid,_=self.begin();score=100000000;self.finish(uid,score=score)
        self.now[0]=B.schedule()['end']
        self.call(22601)
        row=B.period(self.issue)
        tiers=B.reward_rows(row,self.bid)
        self.assertEqual(row['claims'][str(self.bid)],[r['dan'] for r in tiers if r['score']<=score])

    def test_shop_negative_overlimit_and_retransmit(self):
        product=B.legacy.bossrush_shop(B.schedule()['shopId'])[0];pid=product['productId']
        for iid,n in product['price']:G.gd.add_item(iid,n*10)
        self.call(22615,{'iProductId':pid,'iNum':-1},error=3201)
        self.call(22615,{'iProductId':pid,'iNum':10001},error=3201)
        ctx={};self.call(22615,{'iProductId':pid,'iNum':1},ctx=ctx,seq=42)
        before=copy.deepcopy({k:G.gd.doc()[k] for k in ('currency','items','heroes','equips','artifacts')})
        self.call(22615,{'iProductId':pid,'iNum':1},ctx=ctx,seq=42)
        self.assertEqual(before,{k:G.gd.doc()[k] for k in before})
        self.assertEqual(B.period(self.issue)['shop'][str(pid)],1)

    def test_reward_transaction_rolls_back(self):
        uid,_=self.begin()
        before=G.economy()
        import shop_sys
        with patch.object(shop_sys,'grant',side_effect=RuntimeError('injected')):
            self.finish(uid,score=100000000,error=3201)
        self.assertEqual(before,G.economy())
        self.assertFalse(B.period(self.issue)['best'])

    def test_hard_gate_no_auto_unlock(self):
        self.assertFalse(B.hard_open())
        hard=B.schedule(3)['bosses'][0]
        sid=B.legacy.bossrush_base()[hard]['m_BossStage']
        self.begin(iStageId=sid,error=3249)

    def use_hard(self):
        B.state()['hardOpen']=1
        self.issue=B.schedule(3)['id'];self.bid=B.schedule(3)['bosses'][0]
        self.sid=int(B.legacy.bossrush_base()[self.bid]['m_BossStage'])

    def test_hard_rewards_are_cumulative_and_not_duplicated(self):
        self.use_hard()
        uid,_=self.begin(uiBossRushIssue=self.issue);self.finish(uid,score=300000)
        self.assertEqual(B.period(self.issue)['claims'][str(self.bid)],[1,2,3])
        self.call(22619,{'uiIssueId':self.issue,'uiBossId':self.bid})
        self.assertEqual(B.period(self.issue)['claims'][str(self.bid)],[1,2,3])
        self.call(22619,{'uiIssueId':self.issue,'uiBossId':self.bid})
        uid,_=self.begin(uiBossRushIssue=self.issue);self.finish(uid,score=400000)
        self.assertEqual(B.period(self.issue)['claims'][str(self.bid)],[1,2,3,4])
        self.call(22619,{'uiIssueId':self.issue,'uiBossId':self.bid})
        self.assertEqual(B.period(self.issue)['claims'][str(self.bid)],[1,2,3,4])

    def test_unclaimed_hard_rewards_survive_rollover(self):
        self.use_hard()
        uid,_=self.begin(uiBossRushIssue=self.issue);self.finish(uid,score=300000)
        self.now[0]=B.schedule(3)['end']
        self.call(22601)
        self.assertEqual(B.period(self.issue)['claims'][str(self.bid)],[1,2,3])
        before=G.economy();self.call(22601);self.assertEqual(before,G.economy())

    def test_hard_gate_requires_five_distinct_ss_normal_records(self):
        root=B.state();normal=[b for b in B.legacy.bossrush_base() if b<100]
        for bid in normal[:4]:
            root['book'][str(bid)]={'iScore':100000000,'iIssueId':self.issue}
        self.assertFalse(B.hard_open())
        root['book'][str(normal[4])]={'iScore':100000000,'iIssueId':self.issue}
        self.assertTrue(B.hard_open())

    def test_foreign_account_or_fight_uid_cannot_settle(self):
        uid,_=self.begin()
        self.finish(uid+123,error=3201)
        with patch.object(G.us,'my_uid',return_value=999):self.finish(uid,error=3201)
        with patch.object(G.us,'my_zone',return_value=999):self.finish(uid,error=3201)
        self.assertFalse(self.best())

    def test_practice_restart_stays_practice(self):
        uid,ctx=self.begin(iPractice=1);self.finish(uid)
        self.call(10617,{'iStageId':self.sid},ctx=ctx)
        self.finish(ctx['fight']['uid'])
        self.assertFalse(self.best())

    def test_hero_damage_only_includes_owned_team(self):
        uid,_=self.begin()
        hid=self.hero['iHeroId']
        self.finish(uid,mmHeroDamageData={G.us.my_uid():{hid:{'iDamageNum':12345},999:{'iDamageNum':100000}}},error=3201)
        self.finish(uid,mmHeroDamageData={G.us.my_uid():{hid:{'iDamageNum':12345}}})
        self.assertEqual(set(self.best()['damage']),{str(hid)})
        self.assertEqual(self.best()['report']['vHeroProfileData'][0]['iDamageNum'],12345)

    def test_best_hero_snapshot_is_immutable(self):
        # Use a real configured equipment ID, not a generated fixture ID.
        row=next(iter(G.cfg.dicts('EquipBase')))
        eid=int(row['m_Equipid'])
        G.gd.add_equip(eid,iHeroId=self.hero['iHeroId'])
        uid,_=self.begin();self.finish(uid)
        snap=copy.deepcopy(self.best()['report']['vHeroProfileData'][0]['_detail'])
        G.gd.equips()[0]['iLevel']=10
        self.hero['iLevel']=1
        self.assertEqual(snap,self.best()['report']['vHeroProfileData'][0]['_detail'])
        self.assertEqual(len(snap['vEquipData']),1)
        self.call(22611,{'iZoneId':G.us.my_zone(),'iRoleId':G.us.my_uid(),'iHeroId':self.hero['iHeroId'],
                        'iIssueId':self.issue,'iBossId':self.bid})

    def test_real_auto_frames_are_saved(self):
        uid,_=self.begin()
        self.finish(uid,bSaveAutoChanllege=True,vFrameInfos=[{'iIdx':1,'iCmd':1,'vParams':[2],'iUid':self.hero['iHeroId']}])
        record=G.gd.auto_challenge_record(self.sid)
        self.assertEqual(record['frame_infos'][0]['iIdx'],1)
        self.assertEqual(record['hero_ids'],[self.hero['iHeroId']])

    def test_rank_report_book_and_hero_snapshot_wires(self):
        uid,_=self.begin();self.finish(uid)
        for op,values in ((22601,{}),(22603,{'iIssueId':self.issue,'iBossId':self.bid}),
             (22607,{'iIssueId':self.issue,'vBossId':[self.bid]}),
             (22609,{'uiIssueId':self.issue,'iBossId':self.bid}),
             (22611,{'iZoneId':G.us.my_zone(),'iRoleId':G.us.my_uid(),'iHeroId':self.hero['iHeroId'],
                     'iIssueId':self.issue,'iBossId':self.bid}), (22613,{}),(22617,{})):
            self.call(op,values)

    def test_persists_across_save_reload(self):
        uid,_=self.begin();self.finish(uid)
        before=copy.deepcopy(B.state())
        G.gd.flush();G.state.load();G.gd._D=None;G.gd.load()
        self.assertEqual(before,B.state())


if __name__=='__main__':
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(BossBookTest))
    if os.environ.get('WOR_BOSSBOOK_WIRES'):
        Path(os.environ['WOR_BOSSBOOK_WIRES']).write_text(json.dumps(WIRES)+'\n',encoding='ascii')
    raise SystemExit(not result.wasSuccessful())
