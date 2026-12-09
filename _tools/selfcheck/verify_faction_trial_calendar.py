"""Run native trial calendar/count handlers with an isolated Lua 5.3 clock."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
import sys
import unittest

from lupa.lua53 import LuaRuntime
from verify_equip_dungeon_client import standard_chunk

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'WOR_Offline/server'))
import faction_trial_limits as trials


def stamp(day, hour=0):
    return int(datetime(2026, 11, day, hour,
                        tzinfo=timezone(timedelta(hours=8))).timestamp())


class CalendarTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = (ROOT/'Watcher of Realms_Data/StreamingAssets/lua/logic.bin').read_bytes()
        raw = raw.translate(bytes(i ^ 42 for i in range(256)))
        offsets = [m.start() for m in re.finditer(rb'\x1bLua\x53', raw)] + [len(raw)]
        wanted = {b'RaidData', b'StageData', b'Form_FactionTrailMain', b'Form_FactionTrailDungeon'}
        cls.modules = {}
        for start, end in zip(offsets, offsets[1:]):
            name = re.search(rb'/([a-zA-Z0-9_]+)\.lua', raw[start+30:start+400])
            if name and name[1] in wanted:
                cls.modules[name[1]] = standard_chunk(raw[start:end])
        assert set(cls.modules) == wanted

    def setUp(self):
        self.lua = LuaRuntime(encoding=None, unpack_returned_tuples=True)
        self.lua.execute(b'''
          function noop()end
          function autoTable()return setmetatable({},{__index=function(self,k)
            local t=autoTable();rawset(self,k,t);return t end})end
          function class(n,s)local t={super=s};t.__index=t
            t.new=function()return setmetatable({},t)end;return t end
          function require(n)return package.loaded[n] or autoTable()end
          RawInterface=noop;RegisterLuaUI=noop;LoadPartialClass=noop
          CS=autoTable();MTTD=autoTable();MTTDProto=autoTable()
          DocDefines=autoTable();UIDefines=autoTable()
          EventDefine={Chapter_TodayChallengeTimes_Clear='clear',
            Chapter_ChallengeTime_Update='counts',Refresh_Raid_RedPoint='red',Raid_Update='raid'}
          events={};EventCenter={Broadcast=function(_,e)
            events[e]=(events[e] or 0)+1 end}
          table.empty=function(t)return next(t)==nil end
          function string.splitToNumber(s,separator)local t={}
            for n in s:gmatch('[^'..separator..']+')do t[#t+1]=tonumber(n)end
            return t end
          CData_CommonConfig={GetValue_ByConfig=function()
            return {m_Paramter='1668153600;7'}end}
          RaidOpenType={Close=0,Open=1,OpenWithLimit=2,CloseWithLimit=3}
          clock={GetServerTimeS=function()return now end}
          function mtTimeData()return clock end
        ''')
        for name, raw in self.modules.items():
            obj = self.lua.eval(b'load')(raw)()
            obj = obj or self.lua.globals()[name]
            cls = self.lua.eval(b'getmetatable')(obj) or obj
            self.lua.globals()[name+b'Class'] = cls
        self.lua.execute(b'''
          raid=setmetatable({},{__index=RaidDataClass})
          stages=setmetatable({m_ChapterTodayChallengedTimes={[9107]=1,[9109]=1,[3011]=42}},
            {__index=StageDataClass})
          function mtRaidData()return raid end
          function mtStageData()return stages end
          raid.GetOpenWeeksByChapterId=function(_,id)return chapterDays[id]end
          main=setmetatable({_UpdateCountdownText=noop},{__index=Form_FactionTrailMainClass})
          dungeon=setmetatable({super={OnUpdate=noop},_UpdateArrowAgent=noop},
            {__index=Form_FactionTrailDungeonClass})
          package.loaded['UI/Form_FactionTrailMain']=Form_FactionTrailMainClass
          package.loaded['UI/Form_FactionTrailDungeon']=Form_FactionTrailDungeonClass
        ''')
        self.lua.globals().chapterDays = self.lua.table_from({
            cid: self.lua.table_from(row['m_OpenTime']) for cid, row in trials.chapters().items()})
        self.lua.globals().now = stamp(26, 23)

    def apply(self):
        self.lua.execute((ROOT/'_tools/faction_trial_calendar_patch.lua').read_bytes())

    def test_native_old_anchor_repeats_secret_then_patch_rotates_at_midnight(self):
        self.lua.globals().now = stamp(27, 12)
        self.assertEqual(self.lua.eval(b'raid:GetFactionTrailPeriod(9107).OpenType'), 2)
        self.apply()
        self.assertEqual(self.lua.eval(b'raid:GetFactionTrailPeriod(9107).OpenType'), 3)
        self.assertEqual(self.lua.eval(b'raid:GetFactionTrailPeriod(9101).OpenType'), 2)

    def test_native_calendar_matches_server_all_days_and_boundaries(self):
        self.apply()
        for day in range(26, 33):
            # Cross into December without constructing an invalid November date.
            for seconds in (0, 1, 12*3600, 86399):
                now = stamp(26) + (day-26)*86400 + seconds
                self.lua.globals().now = now
                for cid in trials.chapters():
                    period = self.lua.eval(b'function(id)return raid:GetFactionTrailPeriod(id)end')(cid)
                    self.assertEqual(period[b'OpenType'] in (1, 2), trials.open_today(cid, now))
                    if period[b'OpenType'] == 2:
                        self.assertEqual((period[b'OpenBeginTime']+28800) % 86400, 0)
                        self.assertEqual((period[b'OpenEndTime']+28800) % 86400, 0)

    def test_open_main_refreshes_once_at_midnight_and_keeps_secret_counts(self):
        self.apply()
        self.lua.execute(b'main:OnUpdateBySecond()')
        self.assertIsNone(self.lua.eval(b'events.raid'))
        self.lua.globals().now = stamp(27)
        self.lua.execute(b'main:OnUpdateBySecond();main:OnUpdateBySecond()')
        self.assertEqual(self.lua.eval(b'events.raid'), 1)
        self.assertEqual(self.lua.eval(b'stages:GetChapterTodayChallengedTimes(9107)'), 0)
        self.assertEqual(self.lua.eval(b'stages:GetChapterTodayChallengedTimes(9109)'), 0)
        self.assertEqual(self.lua.eval(b'stages:GetChapterTodayChallengedTimes(3011)'), 42)

    def test_dungeon_also_refreshes_and_reapplying_patch_does_not_double_wrap(self):
        self.apply()
        self.apply()
        self.lua.globals().now = stamp(27)
        self.lua.execute(b'dungeon:OnUpdate(0.1);dungeon:OnUpdate(0.1)')
        self.assertEqual(self.lua.eval(b'events.raid'), 1)

    def test_first_new_day_packet_is_merged_after_reset_not_erased_by_next_query(self):
        self.apply()
        self.lua.globals().now = stamp(27)
        self.lua.execute(b'stages:HandlerMessage_Push_SetChapterChallengeTimes({[9101]=1},false)')
        self.assertEqual(self.lua.eval(b'stages:GetChapterTodayChallengedTimes(9101)'), 1)
        self.assertEqual(self.lua.eval(b'stages:GetChapterTodayChallengedTimes(9107)'), 0)
        self.assertEqual(self.lua.eval(b'stages:GetChapterTodayChallengedTimes(3011)'), 42)

    def test_native_buttons_exempt_first_clear_but_block_replays_at_daily_limit(self):
        self.apply()
        self.lua.execute(b'''
          function GetCommonText()return 'Start'end
          raid.GetRaidSubEntry=function()return {m_RelationChapterID=9107}end
          stages.GetChapterCfg=function()return {GetError=function()return false end,m_DailyCount=1}end
          stages.IsStagePass=function()return passed end
          stages.GetStageCfg=function()return {m_ConsumeSp=0}end
          stages.GetChapterDailyLimitAndChallengedTimes_ByStageId=function()return 1,1 end
          stages.GetStageCanAutoByID=function()return true end
          stages.IsStageLocked=function()return false end
          local control={SetActive=noop,SetGray=noop,SetButtonGray=noop}
          dungeon.m_StageIds={9107001};dungeon.m_CurrentStageIndex=1
          dungeon.m_StartCommBtn={SetText=noop,SetButtonGray=function(_,v)disabled=v end}
          dungeon.m_AutoStart=control;dungeon.m_CostSp=control;dungeon.m_AutoFight=control
          dungeon.m_AutoStarCommBtn=control;dungeon.m_AutoStartContent=control
          dungeon.m_StartContent=control;dungeon.m_AutoSpCost_Text={};dungeon.m_SpCost_Text={}
          dungeon.SetGray=noop;dungeon.RefreshSweep=noop;dungeon._RefreshAutoFightNum=noop
          passed=true;dungeon:_RefreshFightButtons();assert(disabled==true)
          passed=false;dungeon:_RefreshFightButtons();assert(disabled==false)
        ''')


if __name__ == '__main__':
    unittest.main(verbosity=2)
