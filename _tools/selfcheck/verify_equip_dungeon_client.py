"""Execute original client Lua offline. Requires lupa's Lua 5.3 runtime."""
from pathlib import Path
import os
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

from lupa.lua53 import LuaRuntime

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / '_tools'))
sys.path.insert(0, str(ROOT / 'WOR_Offline/server'))
from lua53_dis import Reader
import cfg469


def standard_chunk(raw):
    # This client uses format 1 and 32-bit size_t, unlike stock Lua 5.3.
    r = Reader(raw)
    assert r.take(12) == b'\x1bLua\x53\x01\x19\x93\r\n\x1a\n'
    assert r.take(4) == bytes((4, 4, 8, 8))
    checks, nup = r.take(16), r.take(1)
    out = bytearray(b'\x1bLua\x53\0\x19\x93\r\n\x1a\n' +
                    bytes((4, 8, 4, 8, 8)) + checks + nup)

    def take(n):
        out.extend(r.take(n))

    def count():
        n = r.uint(4)
        out.extend(n.to_bytes(4, 'little'))
        return n

    def string():
        n = r.byte()
        out.append(n)
        if n == 255:
            n = r.uint(4)
            out.extend(n.to_bytes(8, 'little'))
        if n:
            take(n - 1)

    def proto():
        string()
        take(11)
        take(count() * 4)
        for _ in range(count()):
            tag = r.byte()
            out.append(tag)
            if tag == 1:
                take(1)
            elif tag in (3, 19):
                take(8)
            elif tag in (4, 20):
                string()
            else:
                assert tag == 0
        take(count() * 2)
        for _ in range(count()):
            proto()
        take(count() * 4)
        for _ in range(count()):
            string()
            take(8)
        for _ in range(count()):
            string()

    proto()
    assert r.pos == len(raw)
    return bytes(out)


def native_modules():
    raw = (ROOT / 'Watcher of Realms_Data/StreamingAssets/lua/logic.bin').read_bytes()
    raw = raw.translate(bytes(i ^ 42 for i in range(256)))
    offsets = [m.start() for m in re.finditer(rb'\x1bLua\x53', raw)] + [len(raw)]
    wanted = {b'Form_EquipSercet', b'EquipSecretData', b'StageData'}
    result = {}
    for start, end in zip(offsets, offsets[1:]):
        name = re.search(rb'/([a-zA-Z0-9_]+)\.lua', raw[start + 30:start + 400])
        if name and name[1] in wanted:
            result[name[1]] = standard_chunk(raw[start:end])
    assert set(result) == wanted
    return result


class ClientTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.modules = native_modules()

    def setUp(self):
        self.lua = LuaRuntime(encoding=None)
        self.lua.execute(b'''
            function noop() end
            function class(name, super)
              local t = {super = super}; t.__index = t
              t.new = function() return setmetatable({}, t) end
              return t
            end
            function require(name) return package.loaded[name] or {EnableUpdate=noop} end
            RawInterface=noop; RegisterLuaUI=noop
            UIUtil={Color=function(r,g,b) return r end}
            GetCommonText=function(v) return v end
            DocDefines={STR_HowToPlay='help', STR_EquipSecretRealm_11='rules'}
            function string.split(s, separator)
              local out={}
              for value in string.gmatch(s, '[^'..separator..']+') do out[#out+1]=value end
              return out
            end
            function string.splitToNumber(s, separator)
              local out=string.split(s,separator)
              for i,v in ipairs(out) do out[i]=tonumber(v) end
              return out
            end
            bag={}
            mtItemData=function() return {GetItemNumById=function(_,id) return bag[id] or 0 end} end
            CData_Item={GetValue_ByItemId=function(_,id) return {GetError=function() return false end,m_ItemRes=tostring(id)} end}
            CData_CommonConfig={GetValue_ByConfig=function(_,key)
              return {m_Paramter=common[key], GetError=function() return false end}
            end}
        ''')
        self.lua.globals().common = self.lua.table_from({
            key.encode(): cfg469.common_config(key).encode()
            for key in ('EquipSecretRealmBasicTicket', 'EquipSecretRealmPermanentTicket')})
        self.lua.globals().nativeForm = self.lua.eval(b'load')(self.modules[b'Form_EquipSercet'])()
        self.lua.globals().nativeData = self.lua.eval(b'load')(self.modules[b'EquipSecretData'])()
        self.lua.execute(b'''
            package.loaded['UI/Form_EquipSercet']=nativeForm
            mtEquipSecretData=function() return nativeData end
            function newForm(chapter)
              local image={SetAtlasSprite=function(self,atlas,sprite) self.sprite=sprite end}
              return setmetatable({m_ChapterId=chapter, m_TicketNum_Text={},
                m_TicketIcon_Image=image, m_ChapterBg_Image=image,
                m_TextContent_Image=image, m_RecommendContent_Image=image,
                m_ButtonBack={NewButtonHelp=noop}, _RefreshSkill=noop,
                RefreshEquipSecretRewards=noop, UpdateTime=noop},nativeForm)
            end
        ''')
        self.patch = (ROOT / '_tools/equip_dungeon_patch.lua').read_bytes()

    def install_patch(self):
        self.lua.execute(b'''
          local stages=mtStageData and mtStageData() or {}
          stages.HandlerMessage_Push_SetChapterChallengeTimes=stages.HandlerMessage_Push_SetChapterChallengeTimes or noop
          mtStageData=function()return stages end
          local back=mtBackBattleData and mtBackBattleData() or {}
          back.StartBackBattle=back.StartBackBattle or noop
          mtBackBattleData=function()return back end
          nativeData.m_EquipSecretConfs={{m_ID=1032,m_ChallengeCount=100}}
          nativeData.GetCurrentEquipSecretRealmChapterIds=function()return {3011,3012,3013},1 end
          package.loaded['UI/Form_SweepReward']={OnUpdateBySecond=noop}
        ''')
        self.lua.execute(self.patch)

    def test_original_sort_selects_wrong_stage_and_patch_preserves_id(self):
        rows = cfg469.rows('Stage')
        ix = cfg469.idx('Stage')
        selected = 5009007
        ids = sorted(int(r[ix['m_StageId']]) for r in rows if r[ix['m_ChapterId']] == 3011)
        orders = {sid: self.lua.table_from({b'm_StageOrder': cfg469.stage(sid)['m_StageOrder']}) for sid in ids}
        self.lua.globals().stageConfigs = self.lua.table_from(orders)
        self.lua.execute(b'mtStageData=function() return {GetStageCfg=function(_,sid) return stageConfigs[sid] end} end')
        form = self.lua.globals().newForm(3011)
        form.m_CurrentStageIndex = ids.index(selected) + 1
        original = self.lua.table_from(ids)
        self.lua.globals().nativeForm._SortStageList(form, original)
        self.assertNotEqual(original[form.m_CurrentStageIndex], selected)
        self.install_patch()
        for sid in ids:
            stages = self.lua.table_from(ids)
            form.m_CurrentStageIndex = ids.index(sid) + 1
            self.lua.globals().nativeForm._SortStageList(form, stages)
            self.assertEqual(stages[form.m_CurrentStageIndex], sid)

    def test_cost_is_one_not_inventory_and_icon_uses_available_key(self):
        form = self.lua.globals().newForm(3011)
        self.lua.globals().nativeForm.RefreshUI(form)
        self.assertEqual(form.m_TicketNum_Text.text, b'-1')
        self.install_patch()
        for cid, key in ((3011,215),(3012,216),(3013,217)):
            form = self.lua.globals().newForm(cid)
            bag = self.lua.table_from({214:2,key:20,999:50})
            self.lua.globals().bag = bag
            self.lua.globals().nativeForm.RefreshUI(form)
            self.assertEqual(form.m_TicketNum_Text.text, b'1')
            self.assertEqual(form.m_TicketNum_Text.color, 174)
            self.assertEqual(form.m_TicketIcon_Image.sprite, str(key).encode())
            self.assertEqual(bag[key], 20)
            bag[key] = 0
            self.lua.globals().nativeForm.OnUpdateBySecond(form)
            self.assertEqual(form.m_TicketNum_Text.text, b'1')
            self.assertEqual(form.m_TicketIcon_Image.sprite, b'214')
            self.assertEqual(form.m_TicketNum_Text.color, 174)
            bag[214] = 0
            self.lua.globals().nativeForm.RefreshUI(form)
            self.assertEqual(form.m_TicketNum_Text.text, b'1')
            self.assertEqual(form.m_TicketIcon_Image.sprite, str(key).encode())
            self.assertEqual(form.m_TicketNum_Text.color, 224)
            self.assertFalse(self.lua.globals().nativeData.IsEquipSecretRealmTicketEnough(
                self.lua.globals().nativeData,cid))

    def test_double_install_does_not_wrap_twice_or_bypass_native_checks(self):
        self.lua.execute(b'originalGate=nativeForm._CheckStageLock; originalStart=nativeForm.OnStartBattleClicked')
        self.install_patch()
        self.lua.execute(b'patchedSort=nativeForm._SortStageList; patchedGate=nativeForm._CheckStageLock')
        self.install_patch()
        self.lua.execute(b'assert(patchedSort==nativeForm._SortStageList); assert(patchedGate==nativeForm._CheckStageLock); assert(originalStart==nativeForm.OnStartBattleClicked)')

    def setup_entry(self):
        self.lua.globals().nativeStage = self.lua.eval(b'load')(self.modules[b'StageData'])()
        configs = {}
        for sid in (4006018,4007018,4008018,5009001,5009002,5009101,5009201):
            row = cfg469.stage(sid)
            previous = row['m_PreStageId']
            previous = previous if isinstance(previous, list) else [previous]
            array = dict(enumerate(previous))
            array[b'Length'] = len(previous)
            configs[sid] = self.lua.table_from({
                b'm_ChapterId':row['m_ChapterId'],
                b'm_PreStageId':self.lua.table_from(array),
                b'm_PreStageOrConditions':row['m_PreStageOrConditions'],
                b'm_mStageIdDesc':row['m_mStageIdDesc'].encode(),
            })
        self.lua.globals().stageConfigs = self.lua.table_from(configs)
        ix = cfg469.idx('Chapter')
        self.lua.globals().chapterConfigs = self.lua.table_from({
            row[ix['m_ChapterId']]:self.lua.table_from({
                b'm_mChapterName':(row[ix['m_mChapterName']] or '').encode()})
            for row in cfg469.rows('Chapter')})
        self.lua.execute(b'''
            passed={}; tips={}; shown={}; dailyLimit=0; dailyUsed=0; closing=false; busy=false
            nativeStage.GetStageCfg=function(_,id) return stageConfigs[id] end
            nativeStage.GetChapterCfg=function(_,id) return chapterConfigs[id] end
            nativeStage.IsStagePass=function(_,id) return (passed[id] or 0)>0 end
            nativeStage.GetChapterDailyLimitAndChallengedTimes_ByStageId=function() return dailyLimit,dailyUsed end
            nativeStage.SetCurrentStageId=function(_,id) currentStage=id end
            mtStageData=function() return nativeStage end
            nativeData.IsEquipSecretComingToEnd=function() return closing end
            nativeForm.PlayUISound=noop
            mtGameData=function() return {SetBattleFromType=function(_,v) battleFrom=v end} end
            mtBackBattleData=function() return {
                IsBackAndFrontBattleOpen=function() return false end,
                FightBackBattleIsRuning=function() return busy end} end
            BackBattleType={Normal=0,BackBattle=1,Sweep=2}
            BattleFromType={SuperDungeon=30}; UIDefines={ID_FORM_SQUADS='squads'}
            ShowUI=function(id) shown[#shown+1]=id end
            CS={LuaCallCS={ShowCommonTips=function(v) tips[#tips+1]=v end}}
            g_var={CommonTipsShowTime=3}
            DocDefines.STR_ChapterType_lock_2='Pass {0} to unlock'
            DocDefines.STR_DoubleStageUnlock='Pass {0}, {1} to unlock'
            DocDefines.STR_EquipSecretRealm_05='Closed'
            DocDefines.STR_TowerClimb_5='Limit'
            CustomizeReplace=function(text,keys,...)
              local values={...}; if type(keys)=='string' then keys={keys} end
              for i,key in ipairs(keys) do text=string.gsub(text,key,function() return values[i] end) end
              return text
            end
        ''')

    def test_native_lock_tip_is_ambiguous_and_silent_for_three_missing(self):
        self.setup_entry()
        self.lua.execute(b'''
            local f=newForm(3013)
            passed[4008018]=3
            assert(not f:_CheckStageLock(5009201)); assert(#tips==1)
            assert(not string.find(tips[1],chapterConfigs[3001].m_mChapterName,1,true))
            passed={}; tips={}
            assert(not f:_CheckStageLock(5009201)); assert(#tips==0)
        ''')

    def test_native_button_requires_all_three_and_opens_actual_squad_handoff(self):
        self.setup_entry()
        self.install_patch()
        self.lua.execute(b'''
            for _,pair in ipairs({{3011,5009001},{3012,5009101},{3013,5009201}}) do
              local f=newForm(pair[1]); f.m_StageIds={pair[2]}; f.m_CurrentStageIndex=1
              passed={[4008018]=3}; tips={}; shown={}; currentStage=nil
              f:OnStartBattleClicked()
              assert(#shown==0 and currentStage==nil and #tips==1)
              assert(string.find(tips[1],chapterConfigs[3001].m_mChapterName,1,true))
              assert(string.find(tips[1],chapterConfigs[3002].m_mChapterName,1,true))
              assert(not string.find(tips[1],chapterConfigs[3003].m_mChapterName,1,true))
              passed={}; tips={}; f:OnStartBattleClicked()
              assert(#shown==0 and #tips==1)
              for id=3001,3003 do assert(string.find(tips[1],chapterConfigs[id].m_mChapterName,1,true)) end
              passed={[4006018]=3,[4007018]=3,[4008018]=3}; tips={}
              f:OnStartBattleClicked()
              assert(#shown==1 and shown[1]=='squads' and currentStage==pair[2] and battleFrom==30)
              assert(#tips==0)
            end
        ''')

    def test_native_entry_still_obeys_period_daily_limit_and_background_guards(self):
        self.setup_entry()
        self.install_patch()
        self.lua.execute(b'''
            passed={[4006018]=3,[4007018]=3,[4008018]=3}
            local f=newForm(3011); f.m_StageIds={5009001}; f.m_CurrentStageIndex=1
            closing=true; f:OnStartBattleClicked(); assert(#shown==0 and tips[1]=='Closed')
            closing=false; dailyLimit=100; dailyUsed=100; tips={}
            f:OnStartBattleClicked(); assert(#shown==0 and tips[1]=='Limit')
            dailyUsed=0; busy=true; tips={}
            f:OnStartBattleClicked(); assert(#shown==0)
            busy=false; f.m_StageIds={5009002}; f:OnStartBattleClicked(); assert(#shown==0)
            passed[5009001]=3; f:OnStartBattleClicked(); assert(shown[1]=='squads')
        ''')

    def test_full_startup_patch_compiles_with_equipment_dungeon_patch(self):
        import stage366
        import dlc_delivery
        with tempfile.TemporaryDirectory(prefix='wor_lua_') as folder:
            with patch.dict(os.environ, {'LOCALAPPDATA':folder}):
                source = stage366.patch_with_shop_state().encode('utf-8')
        self.assertIn(self.patch.strip(), source)
        loaded = self.lua.eval(b'load')(source)
        self.assertFalse(isinstance(loaded, tuple), loaded)
        paired = dlc_delivery.compose(ROOT,source.decode('utf-8')).encode('utf-8')
        loaded = self.lua.eval(b'load')(paired)
        self.assertFalse(isinstance(loaded, tuple), loaded)


if __name__ == '__main__':
    unittest.main(verbosity=2)
