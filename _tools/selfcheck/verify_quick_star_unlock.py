"""Exercise quick-star gates through the original shipped client Lua."""
import copy
import os
import unittest
from unittest.mock import patch

from lupa.lua53 import LuaRuntime
from verify_lottery_hero_bag_client import modules
import func_unlock as U


class QuickStarUnlockTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.native = modules()

    def setUp(self):
        self.env = patch.dict(os.environ, {'WOR_FUNC_UNLOCK': 'progressive'})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.ids_env = patch.dict(os.environ)
        self.ids_env.start()
        self.addCleanup(self.ids_env.stop)
        os.environ.pop('WOR_FUNC_IDS', None)
        self.scores = {}
        self.stage_patch = patch('gamedata.stage_scores', side_effect=lambda: dict(self.scores))
        self.stage_patch.start()
        self.addCleanup(self.stage_patch.stop)
        self.lua = LuaRuntime(encoding=None, unpack_returned_tuples=True)
        self.lua.execute(b'''
          function noop()end
          function class(name,super)
            local t={super=super};t.__index=t
            t.new=function()return setmetatable({},t)end
            return t
          end
          require=function()return {EnableUpdate=noop}end
          CS={UnityEngine={PlayerPrefs={}}}
          MTTD={ActivityType_FuncEntranceControl=34,Function_QuickUpStar=56}
          FunctionUnLockCond={StageId=0,RoleLevel=1,QuestId=2,GuideId=3,
            CampsiteProsperity=4,StageIdsUnlockOne=5,ActivityId=6,FunctionUnlockId=7,
            CampsiteFarmLand=8,CampsiteGoldMine=9,ServerOpenDay=10,ActivityType=11}
          table.indexof=function(t,k)
            for i,v in ipairs(t)do if v==k then return i end end
          end
          table.unserialize=function(s)return assert(load('return '..s))()end
          function string.split(s,sep)
            local t={};for v in tostring(s):gmatch('[^'..sep..']+')do t[#t+1]=v end;return t
          end
          stageScores={}
          mtStageData=function()return {
            GetScoreByStageId=function(_,id)return stageScores[id]or 0 end,
            IsStagePass=function(_,id)return(stageScores[id]or 0)>0 end}end
          mtPlayerData=function()return {GetLevel=function()return 60 end}end
          mtTimeData=function()return {
            GetServerTimesByStrYMDHMS=function(_,s)return s:sub(1,4)=='2020'and 0 or 2000 end,
            GetServerTimeS=function()return 1000 end}end
          RawInterface=noop;RegisterLuaUI=noop
          UIDefines={ID_FORM_QUICKUPSTAR=1,ID_FORM_QUICKUPSTARPRO=2}
          CData_CommonConfig={GetNumber=function(_,key)
            assert(key=='iQuickUpStarToOneKey');return 1105014 end}
          ShowUI=function(id,...)opened=id end
        ''')
        for name, export in ((b'FunctionData', b'fn'),
                             (b'ActivityData_FuncEntranceControl', b'activity'),
                             (b'HeroDataEx_CharactorMain', b'hero')):
            self.lua.globals()[export] = self.lua.eval(b'load')(self.native[name])()
        self.lua.execute(b'''
          mtFunctionData=function()return fn end
          mtActivityData=function()return activity end
          mtHeroData=function()return hero end
          fn._CheckForceCloseZone=function()return false end
          fn.m_Init=true
        ''')

    def apply_activity(self, text=None):
        text = text if text is not None else U.activity_row()['sClientParamLua']
        self.lua.globals().funcText = text.encode()
        for key, value in self.scores.items():
            self.lua.globals().stageScores[int(key)] = value
        self.lua.execute(b'''
          activity.m_ActData34={ClientParamLua=funcText}
          activity:__ParseSelfData()
        ''')

    def unlocked(self):
        return bool(self.lua.execute(b'return hero:IsQuickUPStarFuncUnLock()'))

    def test_official_n5_1_rule_and_explicit_timeline_are_present(self):
        self.assertEqual((0, '0,1005001'), U.OFFICIAL_UNLOCK_RULES[56])
        self.apply_activity()
        cfg = self.lua.execute(b'return activity:GetFunctionData(56)')
        self.assertIsNotNone(cfg)
        self.assertEqual(1005001, cfg[b'vCondition'][1][2])
        self.assertIsNotNone(self.lua.globals().fn[b'm_TimelineData'][56])

    def test_original_missing_row_reproduces_locked_button_after_n5_1(self):
        self.scores[1005001] = 3
        ids = [fid for fid in U.target_ids() if fid != 56]
        self.apply_activity(U.client_param_lua(ids))
        self.assertFalse(self.unlocked())

    def test_new_account_and_unrelated_stages_remain_locked(self):
        for scores in ({}, {1005001: 0}, {1004012: 3}, {1105001: 3}, {1105014: 3}):
            with self.subTest(scores=scores):
                self.scores.clear()
                self.scores.update(scores)
                self.lua.execute(b'stageScores={}')
                self.apply_activity()
                self.assertFalse(self.unlocked())
                self.assertNotIn(56, U.target_ids())

    def test_any_positive_n5_1_score_opens_existing_account(self):
        for score in (1, 2, 3):
            with self.subTest(score=score):
                self.scores[1005001] = score
                self.apply_activity()
                self.assertTrue(self.unlocked())
                self.assertIn(56, U.target_ids())

    def test_clearing_n5_1_opens_in_same_session_without_relogin(self):
        self.apply_activity()
        self.assertFalse(self.unlocked())
        self.lua.globals().stageScores[1005001] = 1
        self.assertTrue(self.unlocked())

    def test_quick_and_advanced_panel_selection_preserves_original_h5_14_gate(self):
        self.scores[1005001] = 3
        self.apply_activity()
        self.assertTrue(self.unlocked())
        self.lua.execute(b'hero:ShowQuickStarUp()')
        self.assertEqual(1, self.lua.globals().opened)
        self.lua.globals().stageScores[1105014] = 1
        self.lua.execute(b'hero:ShowQuickStarUp()')
        self.assertEqual(2, self.lua.globals().opened)

    def test_other_function_progression_is_unchanged_and_inputs_are_not_mutated(self):
        old_rules = {fid: rule for fid, rule in U.OFFICIAL_UNLOCK_RULES.items() if fid != 56}
        for scores in ({}, {'1005001': 1}, {1001009: 3},
                       {1005001: 3, 1007008: 3, 1008004: 3}):
            before = copy.deepcopy(scores)
            actual = set(U.progressive_ids(scores))
            with patch.object(U, 'OFFICIAL_UNLOCK_RULES', old_rules):
                previous = set(U.progressive_ids(scores))
            self.assertEqual(actual - {56}, previous)
            self.assertEqual(before, scores)

    def test_explicit_modes_keep_their_original_scope(self):
        for mode in ('off', '0', 'quest'):
            with patch.dict(os.environ, {'WOR_FUNC_UNLOCK': mode}):
                self.assertNotIn(56, U.target_ids())
        with patch.dict(os.environ, {'WOR_FUNC_UNLOCK': 'all'}):
            self.assertIn(56, U.target_ids())
        with patch.dict(os.environ, {'WOR_FUNC_IDS': '8,12'}):
            self.assertEqual([8, 12], U.target_ids())


if __name__ == '__main__':
    unittest.main()
