"""Faction trial rewards, daily caps, midnight rotation and reload regressions."""
import copy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import faction_trial_limits as T
import gamedata as G
import handlers as H
import proto2 as P
import state
from sdp import parse_struct

REAL_FLUSH = G.flush


def stamp(day, hour=12):
    return datetime(2026,11,day,hour,tzinfo=timezone(timedelta(hours=8))).timestamp()


class FactionTrialTests(unittest.TestCase):
    def setUp(self):
        self.player=G._defaults()
        self.player.update(tutorial_mode=False,skip_stage1=False,
                           stages={'1007008':3,'9101001':3})
        self.now=stamp(27)
        self.next_uid=100
        self.credit=Mock()
        for item in (patch.object(G,'_D',self.player),patch.object(state,'_data',state._defaults()),
                     patch.object(state,'_loaded',True),patch.object(G,'flush'),
                     patch.object(T.time,'time',side_effect=lambda:self.now)):
            item.start()
            self.addCleanup(item.stop)
        self.ctx={}

    def issue(self, ctx, sid=9101001, scene=0, practice=False, restart=False):
        args={'iStageId':sid,'iFightSceneType':scene}
        if not restart:args['iPractice']=int(practice)
        ctx['cs']=P.enc_wrap(10617 if restart else 10603,args)
        ctx.pop('response_code',None)
        def original(c):
            self.next_uid+=1
            c['fight']=dict(stage=sid,uid=self.next_uid,scene=scene,heroes=[100001])
            return P.enc_wrap(10618 if restart else 10604,{}),'issued'
        return T.guarded(10617 if restart else 10603,
            lambda c:T.begin(c,original,restart=restart))(ctx)

    def finish(self, ctx=None, score=3, raw=None, fail=False):
        ctx=self.ctx if ctx is None else ctx
        fight=ctx['fight']
        ctx['cs']=raw or P.enc_wrap(10605,{'stCS':{'iStageId':fight['stage'],
            'iScore':score,'iFightUid':fight['uid']},'iFightSceneType':fight['scene']})
        ctx.pop('response_code',None)
        def reward(c):
            self.credit()
            G.add_item(11001,5)
            c['finish']={'stage':fight['stage'],'score':score,'reward':[(11001,5)]}
            if fail:raise OSError('injected settlement failure')
            return P.enc_wrap(10606,{'stSC':{'iStageId':fight['stage'],'iScore':score,
                'mChapterChallengeTimes':T.counts()}}),'settled'
        return T.guarded(10605,lambda c:T.finish(c,reward))(ctx)

    def test_secret_switches_to_watchers_at_midnight_not_four_pm(self):
        self.assertTrue(T.open_today(9107,stamp(26,23)))
        self.assertFalse(T.open_today(9101,stamp(26,23)))
        self.assertFalse(T.open_today(9107,stamp(27,0)))
        self.assertTrue(T.open_today(9101,stamp(27,0)))
        self.assertTrue(T.open_today(9101,stamp(27,23)))

    def test_all_eight_faction_days_match_config_and_basic_always_open(self):
        anchor,length=T.cycle()
        for day in range(length):
            now=(anchor+day)*T.DAY-T.OFFSET+1
            for cid,row in T.chapters().items():
                self.assertEqual(T.open_today(cid,now),row['m_OpenTime']==[0] or day+1 in row['m_OpenTime'])

    def test_win_decrements_daily_chapter_count_and_blocks_other_stage(self):
        self.player['stages']['9101002']=3
        self.issue(self.ctx)
        self.finish()
        self.assertEqual(T.counts()[9101],1)
        self.assertEqual(G.item_count(11001),5)
        self.issue({},sid=9101002)
        second={}
        self.issue(second,sid=9101002)
        self.assertEqual(second.get('response_code'),1200)
        self.credit.assert_called_once()

    def test_first_clear_progression_is_free_but_repeated_rewards_use_daily_cap(self):
        self.player['stages'].pop('9101001')
        hero=G.add_hero(2001)
        G.set_team(1,[[hero['iHeroId'],1,0]])
        ctx={}
        for seq,sid,expected in ((1,9101001,0),(2,9101001,1),(3,9101002,1)):
            ctx.update(seq=seq,cs=P.enc_wrap(10603,{'iStageId':sid,'iTeamId':1}))
            _,label=H.HANDLERS[10603](ctx)
            self.assertFalse(ctx.get('response_code'),label)
            ctx['cs']=P.enc_wrap(10605,{'stCS':{'iStageId':sid,
                'iFightUid':ctx['fight']['uid'],'iScore':3,'iKillEnemyNum':1,'uiPassWave':1}})
            _,label=H.HANDLERS[10605](ctx)
            self.assertFalse(ctx.get('response_code'),label)
            self.assertEqual(T.counts()[9101],expected)
            self.assertEqual(G.stage_score(sid),3)
        denied={}
        self.issue(denied,sid=9101002)
        self.assertEqual(denied.get('response_code'),1200)

    def test_same_finish_twice_returns_identical_reply_without_extra_reward(self):
        self.issue(self.ctx)
        first=self.finish()[0]
        self.assertEqual(self.finish()[0],first)
        self.credit.assert_called_once()
        self.assertEqual(G.item_count(11001),5)
        self.assertNotIn('finish',self.ctx)

    def test_two_parallel_fights_cannot_collect_two_rewards(self):
        a,b={},{}
        self.issue(a)
        self.issue(b)
        self.finish(a)
        self.finish(b)
        self.assertEqual(b.get('response_code'),1200)
        self.assertEqual(T.counts()[9101],1)
        self.assertEqual(G.item_count(11001),5)

    def test_closed_faction_cannot_start_or_settle_unsolicited_rewards(self):
        ctx={}
        self.issue(ctx,sid=9107001)
        self.assertEqual(ctx.get('response_code'),1200)
        ctx['fight']={'stage':9101001,'uid':900,'scene':0}
        self.finish(ctx)
        self.assertEqual(ctx.get('response_code'),1200)
        self.credit.assert_not_called()

    def test_failure_and_practice_do_not_charge_or_grant_rewards(self):
        for score,practice in ((0,False),(3,True)):
            ctx={}
            self.issue(ctx,practice=practice)
            self.finish(ctx,score=score)
        self.assertEqual(T.counts()[9101],0)
        self.credit.assert_not_called()

    def test_sweep_and_background_finish_charge_same_chapter_cap(self):
        for scene in (1,2):
            self.player.pop(T.SAVE_KEY,None)
            ctx={}
            self.issue(ctx,scene=scene)
            self.finish(ctx)
            self.assertEqual(T.counts()[9101],1)
            other={}
            self.issue(other,scene=scene,restart=True)
            self.assertEqual(other.get('response_code'),1200)

    def test_finish_uid_stage_scene_and_signature_must_match(self):
        self.issue(self.ctx)
        fight=self.ctx['fight']
        for sid,uid,scene in ((9101002,fight['uid'],0),(9101001,9999,0),(9101001,fight['uid'],2)):
            raw=P.enc_wrap(10605,{'stCS':{'iStageId':sid,'iFightUid':uid,'iScore':3},'iFightSceneType':scene})
            self.finish(raw=raw)
            self.assertEqual(self.ctx.get('response_code'),1200)
        self.finish()
        self.finish(score=2)
        self.assertEqual(self.ctx.get('response_code'),1200)
        self.assertEqual(G.item_count(11001),5)

    def test_daily_rollover_clears_counts_and_old_fights_not_saved_progress(self):
        self.issue(self.ctx)
        self.finish()
        self.player['stages']['9101001']=3
        self.now=stamp(28,0)
        self.assertEqual(T.counts()[9101],0)
        self.assertEqual(G.stage_score(9101001),3)
        self.assertFalse(T.open_today(9101))
        self.assertTrue(T.open_today(9102))
        self.finish()
        self.assertEqual(self.ctx.get('response_code'),1200)
        self.assertEqual(G.item_count(11001),5)

    def test_persisted_fight_and_count_survive_reconnect(self):
        self.issue(self.ctx)
        self.finish()
        saved=copy.deepcopy(self.player[T.SAVE_KEY])
        self.player[T.SAVE_KEY]=copy.deepcopy(saved)
        ctx={'fight':copy.deepcopy(self.ctx['fight'])}
        self.finish(ctx)
        self.assertEqual(T.counts()[9101],1)
        self.assertEqual(G.item_count(11001),5)

    def test_real_atomic_save_and_reload_preserve_counter_and_duplicate_guard(self):
        with tempfile.TemporaryDirectory(prefix='trial-save-') as directory:
            with patch.object(state,'SAVE_PATH',str(Path(directory)/'save.json')), \
                 patch.object(state,'_dirty',False), patch.object(state,'_last_save',0), \
                 patch.object(G,'flush',REAL_FLUSH):
                self.issue(self.ctx)
                self.finish()
                fight=copy.deepcopy(self.ctx['fight'])
                state.load()
                G._D=None
                G.load()
                self.assertEqual(T.counts()[9101],1)
                self.assertEqual(G.item_count(11001),5)
                self.finish({'fight':fight})
                self.credit.assert_called_once()
                self.assertEqual(G.item_count(11001),5)

    def test_real_start_restart_and_finish_use_same_cap_for_all_scenes(self):
        hero=G.add_hero(2001)
        G.set_team(1,[[hero['iHeroId'],1,0]])
        for scene in (0,1,2):
            self.player.pop(T.SAVE_KEY,None)
            ctx={'seq':scene+1,'cs':P.enc_wrap(10603,{'iStageId':9101001,
                'iTeamId':1,'iFightSceneType':scene})}
            body,label=H.HANDLERS[10603](ctx)
            self.assertFalse(ctx.get('response_code'),label)
            self.assertEqual(ctx['fight']['scene'],scene)
            uid=ctx['fight']['uid']
            ctx['cs']=P.enc_wrap(10605,{'stCS':{'iStageId':9101001,'iFightUid':uid,
                'iScore':3,'iKillEnemyNum':1,'uiPassWave':1},'iFightSceneType':scene})
            body,label=H.HANDLERS[10605](ctx)
            self.assertFalse(ctx.get('response_code'),label)
            self.assertEqual(T.counts()[9101],1)
            before=copy.deepcopy(self.player)
            ctx['cs']=P.enc_wrap(10617,{'iStageId':9101001,'iFightSceneType':scene})
            H.HANDLERS[10617](ctx)
            self.assertEqual(ctx.get('response_code'),1200)
            self.assertEqual(self.player,before)

    def test_reward_exception_rolls_back_counter_and_inventory(self):
        self.issue(self.ctx)
        before=copy.deepcopy(self.player)
        self.finish(fail=True)
        self.assertEqual(self.ctx.get('response_code'),1200)
        self.assertEqual(self.player,before)
        self.assertNotIn('finish',self.ctx)

    def test_failed_final_flush_rolls_back_reward_and_counter(self):
        self.issue(self.ctx)
        before=copy.deepcopy(self.player)
        with patch.object(G,'flush',side_effect=OSError('injected disk failure')):
            self.finish()
        self.assertEqual(self.player,before)
        self.assertEqual(self.ctx.get('response_code'),1200)

    def test_role_init_map_preserves_secret_counts_and_includes_trial_counts(self):
        import equip_secret as E
        self.issue(self.ctx)
        self.finish()
        with patch.object(E,'challenge_used',return_value=42):
            counts=E.chapter_challenge_counts({'iChapterList':[3011,3012,3013]})
        self.assertEqual(counts[3011],42)
        self.assertEqual(counts[9101],1)
        self.assertEqual(counts[9107],0)

    def test_real_shared_finish_returns_counter_map_and_only_pays_once(self):
        self.player['stages']['9101001']=3
        self.issue(self.ctx)
        fight=self.ctx['fight']
        self.ctx['cs']=P.enc_wrap(10605,{'stCS':{'iStageId':9101001,'iFightUid':fight['uid'],
            'iScore':3,'iKillEnemyNum':1,'uiPassWave':1}})
        self.ctx.pop('response_code',None)
        body,label=H.HANDLERS[10605](self.ctx)
        self.assertFalse(self.ctx.get('response_code'),label)
        core=next(f for f in parse_struct(body)[0][0].value if f.tag==1)
        counter=next(f for f in core.value if f.tag==25)
        self.assertTrue(counter)
        before=copy.deepcopy(self.player)
        second,_=H.HANDLERS[10605](self.ctx)
        self.assertEqual(body,second)
        self.assertEqual(self.player,before)
        self.assertEqual(T.counts()[9101],1)


if __name__=='__main__':
    unittest.main(verbosity=2)
