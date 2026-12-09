"""Gallery lifecycle regressions. All changes use private temporary saves."""
import copy
import json
import os
from pathlib import Path
import time
import unittest
from unittest.mock import patch

import verify_guild_contract as G
import gallery_war as W

WIRES = []
REAL_ROTATION_SETTINGS = W.legacy.gallery_rotation_settings


class GalleryTest(unittest.TestCase):
    def setUp(self):
        p = patch.object(W.legacy, 'gallery_rotation_settings', return_value={'enabled': False})
        p.start(); self.addCleanup(p.stop)
        data = G.gd._defaults()
        data.update(heroes=[], teams={}, items={}, equips=[], artifacts=[],
                    stages={'1008004': 3}, tutorial_mode=False, skip_stage1=False)
        p = patch.object(G.gd, '_D', data)
        p.start(); self.addCleanup(p.stop)
        p = patch.dict(os.environ, {'WOR_ZONE_ID': '11'})
        p.start(); self.addCleanup(p.stop)
        self.now = [1794288000]
        p = patch.object(G.us, 'now', side_effect=lambda: self.now[0])
        p.start(); self.addCleanup(p.stop)
        bases = [2001,2015,2014,2004,2005,2003] + [2001]*12
        self.heroes = [G.gd.add_hero(b) for b in bases]
        for h in self.heroes:
            h.update(iLevel=60, iStarLevel=6, iSublimLevel=6)
        self.team(0)
        G.gd.set_currency(coin=10000, diamond=10000, energy=1000)

    def team(self, index):
        G.gd.set_team(W.TEAM_ID, [[self.heroes[index]['iHeroId'],1,0]])

    def protected(self):
        result={key: G.gd.doc().get(key) for key in (
            'currency','items','heroes','equips','artifacts','profile','next_uid')}
        result['gallery']=W.state()
        return copy.deepcopy(result)

    def call(self, op, values=None, error=0, ctx=None, seq=0):
        ctx = {} if ctx is None else ctx
        ctx.pop('response_code', None)
        raw, label = G.handlers.dispatch(op, seq=seq,
            cs=G.proto2.enc_wrap(op, values or {}), ctx=ctx)
        self.assertEqual(ctx.get('response_code', 0), error, label)
        from sdp import parse_struct
        fields, used = parse_struct(raw)
        self.assertEqual(used, len(raw))
        pushes = G.handlers.post_push(ctx, op)
        if not error:
            WIRES.append((op+1, raw.hex()))
        return ctx, fields[0].value, pushes

    def begin(self, error=0, **extra):
        time.sleep(.003)
        g = W.state()
        values = {'iStageId': 5401001, 'iTeamId': W.TEAM_ID,
                  'stGalleryOfWarStartContext': {'uiIssueId': g['issueId'],
                   'uiBossProgressId': g['bossProgressId'], 'uiBuffId': 1,
                   'ulCurrentBossHp': W.hp(g)}}
        values.update(extra)
        ctx, fields, _ = self.call(10603, values, error)
        return (ctx.get('fight') or {}).get('uid'), fields

    def finish(self, uid, kills=1, remain=0, maximum=0, points=10000, error=0, **extra):
        payload = {'iStageId': 5401001, 'iFightUid': uid, 'iScore': 3,
                   'stGalleryOfWarFinishContext': {'uiKillBossNum': kills,
                    'ulCurrentBossHp': remain, 'ulCurrentBossMaxHp': maximum,
                    'uiGalleryScore': points}}
        payload.update(extra)
        return self.call(10605, {'stCS': payload}, error)

    def saved(self, index=0, points=10000):
        self.team(index)
        uid, _ = self.begin()
        self.finish(uid, points=points)
        self.call(31304)
        return uid

    def test_native_schedule_zone_and_time_boundaries(self):
        self.assertEqual(W.activity()['id'], 5002)
        act = W.activity()
        self.now[0] = act['start']-1
        self.assertIsNone(W.activity())
        self.now[0] = act['start']
        self.assertEqual(W.activity()['id'], 5002)
        self.now[0] = act['end']
        self.assertEqual(W.activity()['id'], 5002)
        self.now[0] += 1
        self.assertIsNone(W.activity())
        with patch.dict(os.environ, {'WOR_ZONE_ID': '60059'}):
            self.now[0] = 1794288000
            self.assertIsNone(W.activity())
            self.begin(error=1)

    def test_rotation_has_unique_issues_every_five_days_and_cycles_native_templates(self):
        settings=REAL_ROTATION_SETTINGS()
        self.assertEqual(settings['periodSeconds'],5*86400)
        with patch.object(W.legacy,'gallery_rotation_settings',return_value=settings), \
             patch.dict(os.environ,{'WOR_ZONE_ID':'60059'}):
            seen=[]
            for cycle in range(12):
                start=settings['anchor']+cycle*settings['periodSeconds']
                for now in (start,start+settings['periodSeconds']-1):
                    self.now[0]=now
                    act=W.activity()
                    self.assertEqual(act['id'],settings['issueBase']+cycle)
                    self.assertEqual(act['templateId'],settings['templates'][cycle % len(settings['templates'])])
                    self.assertEqual(act['end'],start+5*86400)
                seen.append(act['id'])
            self.assertEqual(len(set(seen)),12)
            self.begin()

    def test_rotation_archives_old_run_claims_and_rejects_cross_period_fights(self):
        with patch.object(W.legacy,'gallery_rotation_settings',return_value=REAL_ROTATION_SETTINGS()):
            first=W.activity()
            uid=self.saved()
            self.call(31310,{'uiRewardId':1})
            before=copy.deepcopy(W.state())
            self.now[0]=first['end']-1
            self.call(31302)
            self.assertEqual(W.state(),before)
            self.team(1)
            stale,_=self.begin()
            self.now[0]=first['end']
            self.call(31302)
            self.assertEqual(W.state()['issueId'],first['id']+1)
            self.assertEqual(W.state()['record'],[])
            self.assertEqual(W.state()['drawnReward'],[])
            self.assertEqual(W.state()['bestRecord'],[])
            self.assertEqual(W.state()['history'][str(first['id'])]['drawnReward'],[1])
            self.finish(stale,error=3201)
            self.call(31310,{'uiRewardId':1},error=1200)
            self.saved()
            self.call(31310,{'uiRewardId':1})
            self.call(31310,{'uiRewardId':1},error=1200)

    def test_rotation_does_not_bypass_normal_unlocks(self):
        with patch.object(W.legacy,'gallery_rotation_settings',return_value=REAL_ROTATION_SETTINGS()):
            G.gd.doc()['stages']={}
            self.begin(error=3249)
            G.gd.doc()['stages']={'1008004':1}
            G.gd.heroes().pop()
            self.begin(error=3249)

    def test_rotation_keeps_legacy_issue_as_archive_and_survives_restart(self):
        self.saved()
        self.call(31310,{'uiRewardId':1})
        with patch.object(W.legacy,'gallery_rotation_settings',return_value=REAL_ROTATION_SETTINGS()):
            self.call(31302)
            self.assertEqual(W.state()['history']['5002']['drawnReward'],[1])
            issue=W.state()['issueId']
            G.gd.flush();G.state.load();G.gd._D=None;G.gd.load()
            self.call(31302)
            self.assertEqual(W.state()['issueId'],issue)
            self.assertEqual(W.state()['history']['5002']['drawnReward'],[1])

    def test_rotation_cannot_replay_a_cached_status_from_the_previous_issue(self):
        with patch.object(W.legacy,'gallery_rotation_settings',return_value=REAL_ROTATION_SETTINGS()):
            self.saved()
            ctx={}
            self.call(31304,ctx=ctx,seq=42)
            old=W.activity()
            self.now[0]=old['end']
            _,fields,_=self.call(31304,ctx=ctx,seq=42)
            status=next(f.value for f in fields if f.tag==0)
            self.assertEqual(next(f.value for f in status if f.tag==0),old['id']+1)

    def test_closed_native_init_returns_zero_issue_without_clearing_progress(self):
        self.saved()
        before=copy.deepcopy(W.state())
        with patch.dict(os.environ,{'WOR_ZONE_ID':'60059'}):
            _,fields,_=self.call(31302)
            status=next(f.value for f in fields if f.tag==0)
            self.assertEqual(next(f.value for f in status if f.tag==0),0)
            self.assertEqual(W.state(),before)
            self.call(31310,{'uiRewardId':1},error=1)

    def test_function_and_exact_18_hero_gate(self):
        G.gd.doc()['stages'] = {'1108004': 3}
        self.begin(error=3249)
        G.gd.doc()['stages'] = {'1008004': 1}
        hid=self.heroes[-1]['iHeroId']
        G.gd.hero(hid)['iLevel'] = 59
        self.begin(error=3249)
        G.gd.hero(hid).update(iLevel=60, iSublimLevel=5)
        self.begin(error=3249)
        G.gd.hero(hid)['iSublimLevel'] = 6
        self.begin()

    def test_entry_has_native_progress_hp_buff_and_no_resource_cost(self):
        before = copy.deepcopy(G.gd.currency())
        uid, fields = self.begin()
        info = next(f.value for f in fields if f.tag == 1)
        context = next(f.value for f in info if f.tag == 49)
        self.assertEqual({f.tag:f.value for f in context}[3], 10000)
        self.assertEqual(W.state()['fights'][str(uid)]['team'][0]['uiBaseId'], 2001)
        self.assertEqual(G.gd.currency(), before)
        self.assertEqual(G.gd.stage_score(5401001), 0)

    def test_invalid_context_buff_team_practice_and_sweep_rejected(self):
        self.begin(error=3201, stGalleryOfWarStartContext={'uiIssueId': 5002, 'uiBossProgressId': 1, 'uiBuffId': 99, 'ulCurrentBossHp':10000})
        self.begin(error=3201, stGalleryOfWarStartContext={'uiIssueId': 1, 'uiBossProgressId': 1, 'uiBuffId': 1, 'ulCurrentBossHp':10000})
        self.begin(error=3201, stGalleryOfWarStartContext={'uiIssueId': 5002, 'uiBossProgressId': 2, 'uiBuffId': 1, 'ulCurrentBossHp':10000})
        self.begin(error=1200, iTeamId=1)
        self.begin(error=3256, iPractice=1)
        self.begin(error=3256, iFightSceneType=2)
        self.call(10617, {'iStageId':5401001}, error=3256)

    def test_finish_is_pending_only_and_save_is_idempotent(self):
        uid, _ = self.begin()
        self.finish(uid)
        self.assertEqual(W.state()['record'], [])
        self.assertEqual(W.state()['bossProgressId'], 1)
        self.assertEqual(W.state()['bestScore'], 0)
        self.call(31304)
        self.call(31304)
        self.assertEqual(len(W.state()['record']), 1)
        self.assertEqual(W.state()['bossProgressId'], 2)
        self.assertEqual(W.score(W.state()['bestRecord']), 10000)
        self.assertEqual(G.gd.stage_score(5401001), 0)

    def test_duplicate_and_forged_finish_cannot_change_preview(self):
        self.finish(12345, error=3201)
        uid, _ = self.begin()
        self.finish(uid)
        before = copy.deepcopy(W.state()['pending'])
        self.finish(uid)
        self.assertEqual(W.state()['pending'], before)
        self.finish(uid, kills=2, points=20000, error=1358)
        self.call(31304)
        self.finish(uid, error=3201)

    def test_native_normalized_hp_carries_to_next_team_without_scaling(self):
        uid, _ = self.begin()
        self.finish(uid, kills=0, remain=6667, points=3333)
        self.call(31304)
        self.assertEqual(W.hp(W.state()), 6667)
        self.team(1)
        uid, _ = self.begin()
        self.finish(uid, kills=1, points=6667)
        self.call(31304)
        self.assertEqual(W.score(W.state()['bestRecord']), 10000)
        self.assertEqual(W.state()['bossProgressId'], 2)

    def test_multi_boss_result_and_partial_next_boss(self):
        uid, _ = self.begin()
        self.finish(uid, kills=3, remain=5000, points=35000)
        record = W.state()['pending']['stRecord']
        self.assertEqual(len(record['vBossProgress']), 4)
        self.assertEqual([r['uiBossId'] for r in record['vBossProgress']], [1,2,3,4])
        self.call(31304)
        self.assertEqual(W.state()['bossProgressId'], 4)
        self.assertEqual(W.hp(W.state()), 5000)

    def test_inconsistent_health_kills_score_and_missing_context_rejected(self):
        uid, _ = self.begin()
        for values in ({'points':99999999}, {'kills':61}, {'remain':10001},
                       {'kills':0,'remain':0}, {'remain':-1}, {'maximum':100000}, {'points':3}):
            self.finish(uid, error=3201, **values)
        self.finish(uid, error=3201, stGalleryOfWarFinishContext=None)
        self.assertIsNone(W.state()['pending'])
        self.assertEqual(W.state()['record'], [])

    def test_zero_damage_attempt_can_be_discarded_without_a_fake_kill(self):
        uid, _ = self.begin()
        self.finish(uid, kills=0, remain=0, maximum=0, points=0)
        self.assertEqual(W.state()['pending']['uiTotalKillBossNum'], 0)
        self.call(31306)
        self.assertIsNone(W.state()['pending'])
        self.assertEqual(W.state()['record'], [])

    def test_retry_pending_preserves_saved_records(self):
        self.saved()
        self.team(1)
        uid, _ = self.begin()
        self.finish(uid)
        self.call(31306)
        self.assertEqual(len(W.state()['record']), 1)
        self.assertEqual(W.state()['bossProgressId'], 2)

    def test_retry_saved_record_restores_hp_and_releases_hero(self):
        self.saved()
        self.call(31306)
        self.assertEqual(W.state()['record'], [])
        self.assertEqual(W.state()['bossProgressId'], 1)
        self.assertEqual(W.hp(W.state()), 10000)
        self.assertEqual(W.score(W.state()['bestRecord']), 10000)
        self.begin()

    def test_saved_heroes_and_same_base_duplicate_cannot_be_reused(self):
        self.saved()
        self.begin(error=3256)
        self.team(8)
        self.begin(error=3256)
        self.call(31308)
        G.gd.set_team(W.TEAM_ID, [[self.heroes[0]['iHeroId'],1,0], [self.heroes[8]['iHeroId'],1,0]])
        self.begin(error=3256)

    def test_six_team_limit_and_cumulative_best_snapshot(self):
        for index in range(6):
            self.saved(index)
        self.assertEqual(W.score(W.state()['bestRecord']), 60000)
        self.assertEqual(len(W.state()['bestRecord']), 6)
        self.begin(error=3256)

    def test_reset_keeps_best_and_claims_but_invalidates_old_fights(self):
        self.saved()
        self.call(31310, {'uiRewardId':1})
        self.team(1)
        uid, _ = self.begin()
        self.call(31308)
        self.finish(uid, error=3201)
        self.assertEqual(W.state()['record'], [])
        self.assertEqual(W.state()['totalKill'], 0)
        self.assertEqual(W.score(W.state()['bestRecord']), 10000)
        self.assertEqual(W.state()['drawnReward'], [1])

    def test_rewards_use_saved_total_once_and_push_real_items(self):
        uid, _ = self.begin()
        self.finish(uid)
        self.call(31310, {'uiRewardId':1}, error=1200)
        self.call(31304)
        _, _, pushes = self.call(31310, {'uiRewardId':1})
        self.assertTrue(pushes)
        before = self.protected()
        self.call(31310, {'uiRewardId':1}, error=1200)
        self.call(31310, {'uiRewardId':2}, error=1200)
        self.call(31310, {'uiRewardId':999}, error=1200)
        self.assertEqual(self.protected(), before)

    def test_reward_interruption_rolls_back_all_grants_and_claim(self):
        self.saved()
        import shop_sys
        original = shop_sys.grant
        before = self.protected()
        def fail(*args):
            original(*args)
            raise RuntimeError('interrupted reward')
        with patch.object(shop_sys, 'grant', side_effect=fail):
            self.call(31310, {'uiRewardId':1}, error=3201)
        self.assertEqual(self.protected(), before)

    def test_pending_and_best_snapshot_survive_save_reload(self):
        uid, _ = self.begin()
        self.finish(uid)
        G.gd.flush(); G.state.load(); G.gd._D=None; G.gd.load()
        self.call(31304)
        self.assertEqual(W.score(W.state()['bestRecord']), 10000)
        self.call(31310, {'uiRewardId':1})
        G.gd.flush(); G.state.load(); G.gd._D=None; G.gd.load()
        self.call(31310, {'uiRewardId':1}, error=1200)

    def test_period_rollover_archives_old_claims_without_reusing_score(self):
        self.saved()
        self.call(31310, {'uiRewardId':1})
        new = dict(W.activity(), id=9001)
        with patch.object(W, 'activity', return_value=new):
            self.call(31302)
            self.assertEqual(W.state()['bestRecord'], [])
            self.assertEqual(W.state()['drawnReward'], [])
            self.assertEqual(W.state()['history']['5002']['drawnReward'], [1])
            self.call(31310, {'uiRewardId':1}, error=1200)

    def test_legacy_state_is_backed_up_and_claims_not_cleared(self):
        g=G.us.dungeon()['gallery']
        g.update(issueId=5002, bestScore=3, drawnReward=[1], record=[], pending={'uiScore':3})
        self.call(31302)
        self.assertEqual(W.state()['drawnReward'], [1])
        self.assertEqual(W.state()['legacyBeforeRepair']['pending']['uiScore'], 3)
        self.assertIsNone(W.state()['pending'])

    def test_world_rank_uses_full_best_run_and_union_rank_needs_membership(self):
        self.saved()
        self.saved(1)
        self.call(31312)
        self.call(31314, error=3227)
        self.call(31308)
        self.assertEqual(W.score(W.state()['bestRecord']), 20000)

    def test_old_generic_finish_callback_cannot_fabricate_progress(self):
        W.state()
        before=copy.deepcopy(W.state())
        self.assertTrue(W.legacy.on_stage_finish(5401001, 999999, {}))
        self.assertEqual(W.state(), before)

    def test_superseded_reservation_and_changed_account_cannot_settle(self):
        first,_=self.begin()
        second,_=self.begin()
        self.finish(first,error=3201)
        W.state()['fights'][str(second)]['uid'] += 1
        self.finish(second,error=3201)

    def test_all_bosses_cleared_cannot_start_past_the_end(self):
        uid,_=self.begin()
        self.finish(uid,kills=60,points=600000)
        self.call(31304)
        self.assertEqual(W.state()['bossProgressId'],61)
        self.assertEqual(W.hp(W.state()),0)
        self.team(1)
        self.begin(error=3256)

    def test_owned_hero_damage_is_present_in_record(self):
        uid,_=self.begin()
        hero=self.heroes[0]['iHeroId']
        self.finish(uid,mmHeroDamageData={G.us.my_uid():{hero:{'iDamageNum':12345}}})
        self.assertEqual(W.state()['pending']['stRecord']['mHeroDamageEx'][str(hero)]['iDamageNum'],12345)

    def test_retransmitted_retry_packet_does_not_remove_two_saved_teams(self):
        self.saved()
        self.saved(1)
        ctx={}
        self.call(31306,ctx=ctx,seq=42)
        self.call(31306,ctx=ctx,seq=42)
        self.assertEqual(len(W.state()['record']),1)
        self.call(31306,ctx=ctx,seq=43)
        self.assertEqual(len(W.state()['record']),0)

    def test_all_40_configured_reward_tiers_have_real_grants_and_receipts(self):
        uid,_=self.begin()
        self.finish(uid,kills=40,points=400000)
        self.call(31304)
        rows=W.legacy.gallery_reward_rows(W.activity()['rewardGroup'])
        self.assertEqual(len(rows),40)
        for row in rows:
            self.call(31310,{'uiRewardId':row['id']})
        self.assertEqual(len(W.state()['drawnReward']),40)
        self.assertEqual(len(W.state()['receipts']),40)


if __name__ == '__main__':
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(GalleryTest))
    if os.environ.get('WOR_GALLERY_WIRES'):
        Path(os.environ['WOR_GALLERY_WIRES']).write_text(json.dumps(WIRES)+'\n',encoding='ascii')
    raise SystemExit(not result.wasSuccessful())
