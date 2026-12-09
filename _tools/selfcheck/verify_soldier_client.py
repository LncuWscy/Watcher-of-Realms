"""Execute shipped Lua soldier methods offline, without attaching to a game."""
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import patch

from lupa.lua53 import LuaRuntime

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / '_tools/selfcheck'), str(ROOT / 'WOR_Offline/server')]
from verify_equip_dungeon_client import standard_chunk
import gamedata as G
import proto2 as P
import soldier as S
from sdp import parse_struct


def native_modules():
    raw = (ROOT / 'Watcher of Realms_Data/StreamingAssets/lua/logic.bin').read_bytes()
    raw = raw.translate(bytes(i ^ 42 for i in range(256)))
    offsets = [m.start() for m in re.finditer(rb'\x1bLua\x53', raw)] + [len(raw)]
    result = {}
    for start, end in zip(offsets, offsets[1:]):
        name = re.search(rb'/([a-zA-Z0-9_]+)\.lua', raw[start + 30:start + 400])
        if name and name[1] in (b'SoldierData', b'SoldierLotteryData', b'GVGData'):
            result[name[1]] = standard_chunk(raw[start:end])
    return result


def decoded(name, fs):
    result = {}
    present = {f.tag: f for f in fs}
    def value(tc, field):
        if tc.startswith('map:'):
            kt, vt = tc[4:].split(',', 1)
            xs = field.value[1] if field else []
            return {value(kt, k): value(vt, v) for k, v in zip(xs[::2], xs[1::2])}
        if tc.startswith('vec:'):
            return [value(tc[4:], f) for f in field.value[1]] if field else []
        if tc.startswith('T:') or not tc.isdigit():
            return decoded(tc.removeprefix('T:'), field.value if field else [])
        return field.value if field else 0
    for field in P.struct_fields(name) or []:
        if field['tc'] is not None:
            result[field['name']] = value(field['tc'], present.get(field['tag']))
    return result


class NativeSoldierTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.modules = native_modules()

    def setUp(self):
        self.lua = LuaRuntime(encoding=None, unpack_returned_tuples=True)
        self.doc = {'items': {}, 'heroes': [{'iHeroId': 100001, 'iBaseId': 2001, 'iPower': 20000}],
                    'stages': {}, 'currency': {'coin': 0, 'diamond': 0}, 'quests': []}
        for p in (patch.object(G, 'doc', return_value=self.doc), patch.object(G, 'flush'),
                  patch.object(G, 'inf_on', return_value=False), patch('quest_taps.emit')):
            p.start()
            self.addCleanup(p.stop)
        self.lua.execute(b'''
            function noop() end
            function class(name, super)
              local t={super=super}; t.__index=t
              t.new=function() return setmetatable({},t) end
              return t
            end
            function require(name) return package.loaded[name] or {} end
            function string.split(s, separator)
              local out={}
              for v in string.gmatch(s,'[^'..separator..']+') do out[#out+1]=v end
              return out
            end
            function string.splitToNumber(s, separator)
              local out=string.split(s,separator)
              for i,v in ipairs(out) do out[i]=tonumber(v) end
              return out
            end
            function string.IsNullOrEmpty(s) return s==nil or s=='' end
            log={error=noop,warn=noop,assert=assert}
            EventCenter={Broadcast=noop}; EventDefine={}
            AttType={SoldierMoveSpeed=90001,SoldierWaveNum=90002,SoldierUseLimit=90003}
            PropertyShowType={TenThousandPercent=1}
            RawInterface=noop
            CS={BattleView={AutoFightManager={Instance={}},VideoRecordManager={Instance={}}}}
            CHAPTERTYPE={GVG=62,GVGTeaching=63,SparringGVG=65,SparringGVGTop=76,
                         GVEBaseStage=66,GVGPeak=77}
        ''')
        for name, chunk in self.modules.items():
            self.lua.globals()[name] = self.lua.eval(b'load')(chunk)()
        self.lua.execute(b'''
            soldier=SoldierData
            soldier.m_OwnAllSoldier={}; soldier.m_RecordHeroData={}
            soldier._GetRecordPowerIfUsed=function() return nil end
            gvg=GVGData; gvg.m_HeroTeamMap={}; gvg.m_SoldierTeamMap={}
            gvg.m_GVGBriefData={iIssueId=0}; gvg.m_GVGGlobalData={iFightingRound=0}
            lottery=SoldierLotteryData
            soldier.UpdateAllSoldierBindPower=noop
            mtSoldierData=function() return soldier end
            mtSoldierLotteryData=function() return lottery end
            mtGVGData=function() return gvg end
            mtGVGPeakData=function() return {} end
            mtHeroData=function() return {
              GetCharactorByUid=function(_,id) return heroes[id] end,
              GetHeroIsLordByBaseId=function() return false end,
              GetHeroAwakenedNumByFlag=function() return 0 end
            } end
            CData_CommonConfig={GetValue_ByConfig=function(_,key)
              return {m_Paramter=common[key],GetError=function() return false end}
            end}
            CData_GVGArmyLevelUp={GetValue_ByUnitIDAndArmyLevel=function(_,sid,lv)
              return levelRows[sid][lv] end, GetAll=function() return levelRows end}
            CData_GVGArmyLv={GetAll=function() return armyLv end}
            CData_EnemyGrowing={GetValue_ByID=function(_,id) return growth[id] end}
            CData_Attribute={GetValue_ByID=function(_,id) return attrs[id] end}
            soldier.GetSoldierConfig=function(_,id) return unitRows[id] end
            soldier.GetBeastAddPowerValue=function() return 0 end
            CData_EquipCombat={GetValue_ByID=function(_,id) return combatRows[id] end}
            CData_Skill={GetValue_ByIDAndSkillLevel=function(_,id,lv)
              return {m_PowerCoefficient=skillCoefficients[id] or 0,
                      GetError=function() return false end} end}
        ''')
        g = self.lua.globals()
        g.heroes = self.table({h['iHeroId']: h for h in self.doc['heroes']})
        g.common = self.table({'iGVGArmyLvLimit': '20'})
        level_rows, growth = {}, {}
        for (sid, lv), row in S.levels().items():
            level_rows.setdefault(sid, {})[lv] = row
        for row in S.rows('EnemyGrowing'):
            values = row['m_Attributes']
            native_row = dict(row, m_Attributes={'Length': len(values), **{
                i: {0: a, 1: n} for i, (a, n) in enumerate(values)}})
            growth.setdefault(int(row['m_ID']), []).append(native_row)
        g.levelRows, g.growth = self.table(level_rows), self.table(growth)
        g.armyLv = self.table(S.rows('GVGArmyLv'))
        g.attrs = self.table({int(r['m_ID']): r for r in S.rows('Attribute')})
        g.unitRows = self.table(S.units())
        combat = {}
        for row in S.rows('EquipCombat'):
            values = row['m_AttributeCombat']
            combat[int(row['m_ID'])] = {'GetError': self.lua.eval(b'function() return false end'),
                'm_AttributeCombat': {'Length': len(values), **{
                    i: {0: a, 1: n, 'Length': 2} for i, (a, n) in enumerate(values)}}}
        g.combatRows, g.skillCoefficients = self.table(combat), self.table(S.skill_coefficients())
        g.soldier.m_AllSoldier = self.table(list(S.army()))
        self.lua.execute(b'for _,row in pairs(unitRows) do row.GetError=function() return false end end')

    def table(self, obj):
        if isinstance(obj, dict):
            return self.lua.table_from({k.encode() if isinstance(k, str) else k: self.table(v)
                                       for k, v in obj.items() if v is not None})
        if isinstance(obj, (list, tuple)):
            return self.lua.table_from([self.table(x) for x in obj])
        return obj.encode() if isinstance(obj, str) else obj

    def test_native_upgrade_materials_match_backend_for_all_soldiers_and_levels(self):
        soldier = self.lua.globals().soldier
        for sid in S.army():
            if S.main_id(sid) != sid:
                continue
            for current in range(20):
                soldier.m_OwnAllSoldier = self.table({sid: {'level': current}} if current else {})
                result = soldier.GetSoldierUpgradeNeed(soldier, sid)
                got = [(int(x[b'id']), int(x[b'count'])) for _, x in result.items()]
                self.assertEqual(got, S.pairs(S.levels()[(sid, current + 1)]['m_ArmyUpgradeNeed']))

    def test_native_stationing_attributes_match_backend(self):
        S._new(8001)
        S.own(8001)['iHeroSlot'] = 100001
        soldier = self.lua.globals().soldier
        soldier.m_OwnAllSoldier = self.table({8001: {'level': 1, 'bindHeroId': 100001}})
        expected = S.attributes(8001)
        for attr in (1, 2, 5, 7, 20, 29):
            actual = soldier.GetSoldierAttributeValue(soldier, 8001, attr)
            self.assertAlmostEqual(actual, expected.get(attr, 0), delta=1)

    def test_native_power_includes_level_unlocked_skill_coefficients(self):
        soldier = self.lua.globals().soldier
        for level in (1, 3, 20):
            S._new(8001)['iLevel'] = level
            soldier.m_OwnAllSoldier = self.table({8001: {'level': level, 'bindHeroId': 0}})
            actual = soldier.GetSoldierPower(soldier, 8001)
            expected = S.power(S.attributes(8001), 8001, level)
            self.assertEqual(actual, expected)

    def test_native_barracks_handler_consumes_nested_teams_and_roster(self):
        S._new(8001)
        S.state()['teams']['101'] = [8001]
        S.state()['heroTeams']['6201001'] = {'1': [{'iHeroId': 100001, 'iPosX': 1, 'iPosY': 2}]}
        body, label = S.h_barracks({})
        fs, used = parse_struct(body)
        self.assertEqual(used, len(body), label)
        packet = decoded('Cmd_GVG_GetBarracksInfo_SC', fs[0].value)
        for key in ('vNewSoldierTeams', 'vRecordHeroData'):
            packet.setdefault(key, [])
        gvg = self.lua.globals().gvg
        gvg.HandlerMessage_GVG_GetBarracksInfo(gvg, self.table(packet), 0)
        self.assertTrue(gvg.m_HasReceiveBarracksInfo)
        self.assertEqual(gvg.m_SoldierTeamMap[101][1], 8001)
        self.assertEqual(gvg.m_HeroTeamMap[6201001][1][1].iHeroId, 100001)
        self.assertEqual(self.lua.globals().soldier.m_OwnAllSoldier[8001].level, 1)

    def test_native_empty_barracks_response_sets_received_flag(self):
        body, label = S.h_barracks({})
        fs, used = parse_struct(body)
        self.assertEqual(used, len(body), label)
        packet = decoded('Cmd_GVG_GetBarracksInfo_SC', fs[0].value)
        # Empty vectors are meaningful here: the shipped handler uses ipairs
        # on vNewSoldierTeams without checking for nil.
        self.assertEqual(packet.get('vNewSoldierTeams'), [])
        gvg = self.lua.globals().gvg
        gvg.HandlerMessage_GVG_GetBarracksInfo(gvg, self.table(packet), 0)
        self.assertTrue(gvg.m_HasReceiveBarracksInfo)
        self.assertEqual(list(gvg.m_SoldierTeamMap.items()), [])

    def test_expired_summon_schedule_patch_preserves_server_pool_and_cost(self):
        g = self.lua.globals()
        g.poolRows = self.table(S.rows('SoldierLottery'))
        self.lua.execute(b'''
            package.loaded['GameData/SoldierLotteryData']=SoldierLotteryData
            mtPlayerData=function() return {GetZoneId=function() return 60059 end} end
            mtTimeData=function() return {GetServerTimeS=function() return 2000000000 end,
              GetServerTimesByStrYMDHMS=function(_,s)
                return string.find(s,'2025') and 1 or 2 end} end
            CData_SoldierLottery={GetAll=function() return poolRows end}
        ''')
        self.assertIsNone(g.lottery.GetSoldierLotteryCfg(g.lottery))
        patch = (ROOT / '_tools/soldier_repair_patch.lua').read_bytes()
        self.lua.execute(patch)
        cfg = g.lottery.GetSoldierLotteryCfg(g.lottery)
        self.assertEqual(cfg.m_Describe, 1001)
        self.assertEqual(g.lottery.GetLotteryCostItemId(g.lottery), 8)
        self.assertEqual(g.lottery.GetLotteryPoolId(g.lottery), 1001)
        self.lua.execute(patch)
        self.assertEqual(g.lottery.GetLotteryCostItemId(g.lottery), 8)

    def test_soldier_ui_patch_guards_duplicate_requests_and_card_rebinds(self):
        g = self.lua.globals()
        self.lua.execute(b'''
            local gvgFake = {
              sends = 0, handles = 0,
              SendMessage_GetBarracksInfo = function(self) self.sends = self.sends + 1 end,
              HandlerMessage_GVG_GetBarracksInfo = function(self)
                self.handles = self.handles + 1
              end
            }
            local uiSoldier = {
              levels = {[8001] = 1}, own = {[8001] = true},
              GetAllSoldierData = function() return {8001} end,
              IsOwnSoldier = function(self, id) return self.own[id] end,
              GetSoldierLevel = function(self, id) return self.levels[id] or 0 end
            }
            package.loaded['GameData/GVGData'] = gvgFake
            package.loaded['UI/Widgets/Union/GVG/Panel_GVGSoldierBarracks'] = {
              RefreshFilter = function(self) self.refreshes = (self.refreshes or 0) + 1 end,
              _OnBindCardGridItem = function(self) self.binds = (self.binds or 0) + 1 end
            }
            mtSoldierData = function() return uiSoldier end
            uiGvgFake = gvgFake
            uiPanelFake = package.loaded['UI/Widgets/Union/GVG/Panel_GVGSoldierBarracks']
            uiGoFake = {GetInstanceID = function() return 77 end}
            uiSoldierFake = uiSoldier
            uiPanelFake.m_AllSoldierData = {8001}
        ''')
        patch_source = (ROOT / '_tools/soldier_repair_patch.lua').read_bytes()
        self.lua.execute(patch_source)
        self.lua.execute(b'''
            uiGvgFake:SendMessage_GetBarracksInfo()
            uiGvgFake:SendMessage_GetBarracksInfo()
            uiGvgFake:HandlerMessage_GVG_GetBarracksInfo()
            uiGvgFake:SendMessage_GetBarracksInfo()
            uiPanelFake:RefreshFilter()
            uiPanelFake:RefreshFilter()
            uiPanelFake:_OnBindCardGridItem({}, uiGoFake, 0)
            uiPanelFake:_OnBindCardGridItem({}, uiGoFake, 0)
            uiSoldierFake.levels[8001] = 2
            uiPanelFake:_OnBindCardGridItem({}, uiGoFake, 0)
        ''')
        self.assertEqual(g.uiGvgFake.sends, 2)
        self.assertEqual(g.uiGvgFake.handles, 1)
        self.assertEqual(g.uiPanelFake.refreshes, 1)
        self.assertEqual(g.uiPanelFake.binds, 2)

    def test_magic_box_ids_are_recognized_by_item_data_patch(self):
        self.lua.execute(b'''
            package.loaded['GameData/ItemData'] = {
              IsMagicBox = function(_, id) return tonumber(id) == 35465 end
            }
            itemDataFake = package.loaded['GameData/ItemData']
        ''')
        patch_source = (ROOT / '_tools/soldier_repair_patch.lua').read_bytes()
        self.lua.execute(patch_source)
        g = self.lua.globals().itemDataFake
        self.assertTrue(g.IsMagicBox(g, 35465))
        for item_id in (228, 230, 35472):
            self.assertTrue(g.IsMagicBox(g, item_id), item_id)
        self.assertFalse(g.IsMagicBox(g, 999999))


if __name__ == '__main__':
    unittest.main()
