"""Native dominance UI state and real server wire/configuration regression."""
import ast
import copy
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

from lupa.lua53 import LuaRuntime
from verify_equip_dungeon_client import ROOT, standard_chunk
import cfg469
import gamedata as G
import handlers as H
import proto2
import stage_dominance as D
from sdp import parse_struct, T_SBEG, T_POS


class StageDominanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw=(ROOT/'Watcher of Realms_Data/StreamingAssets/lua/logic.bin').read_bytes()
        raw=raw.translate(bytes(i^42 for i in range(256)))
        offsets=[m.start() for m in re.finditer(rb'\x1bLua\x53',raw)]+[len(raw)]
        cls.chunks={}
        for a,b in zip(offsets,offsets[1:]):
            name=re.search(rb'/([A-Za-z0-9_]+)\.lua',raw[a+30:a+400])
            if name and name[1] in (b'StageData',b'Form_SuperDungeon',b'StageDetail'):
                cls.chunks[name[1]]=standard_chunk(raw[a:b])

    def setUp(self):
        self.player=G._defaults()
        self.player.update(tutorial_mode=False,skip_stage1=False)
        for p in (patch.object(G,'doc',return_value=self.player),patch.object(G,'flush')):
            p.start();self.addCleanup(p.stop)
        self.sid=4006021
        self.lua=LuaRuntime(encoding=None,unpack_returned_tuples=True)
        self.lua.execute(b'''
          function noop()end
          function class(n,s)local c={super=s};c.__index=c;c.new=function()return c end;return c end
          function require()return {}end
          RawInterface=noop;RegisterLuaUI=noop
          StageType=setmetatable({},{__index=function(_,k)return k end})
          EventDefine={Stage_GodnessStateUpdate=1};EventCenter={Broadcast=noop}
          function widget()
            return {SetActive=function(s,v)s.active=v end,
              SetIsOnWithoutNotify=function(s,v)s.isOn=v end,SetGray=function(s,v)s.gray=v end}
          end
        ''')
        self.native=self.lua.eval(b'load')(self.chunks[b'StageData'])()
        self.detail=self.lua.eval(b'load')(self.chunks[b'StageDetail'])()
        self.lua.globals()[b'data']=self.native
        self.lua.execute(b'''
          rows={};configs={}
          data.GetChapterIdByStageId=function(_,s)return math.floor(s/1000)end
          data._GetAndCreateStageData=function(_,c,s)rows[s]=rows[s]or {};return rows[s]end
          data.GetStageData=function(_,s)return rows[s]end
          data.GetStageCfg=function(_,s)return configs[s]end
          data.GetChapterDailyLimitAndChallengedTimes_ByStageId=function()return 0,0 end
          data.IsStageProhibitAutoBattle=function()return false end
          mtStageData=function()return data end
          CData_Stage={GetValue_ByStageIdEx=function(_,s)return configs[s]end}
          function panel(cls,sid)
            local p={m_StageId=sid,m_AutoAttackExBtn=widget(),m_togEnableGoldess=widget(),
              m_togEnableGoldess_Toggle=widget(),m_AutoAttackExBtn_SubPrefabHolder={SubInstance=widget()},
              m_AutoFight=widget(),m_AutoStart=widget(),_RefreshSweep=noop,_SetAutoBattleStatus=noop}
            return setmetatable(p,{__index=cls})
          end
        ''')

    def table(self,x):
        if isinstance(x,dict):return self.lua.table_from({k.encode() if isinstance(k,str) else k:self.table(v) for k,v in x.items()})
        if isinstance(x,list):return self.lua.table_from([self.table(v) for v in x])
        return x.encode() if isinstance(x,str) else int(x) if isinstance(x,int) else x

    def clear(self,sid=None):
        self.player['stages'][str(sid or self.sid)]=3

    def sync(self,sid=None):
        sid=sid or self.sid
        cfg=cfg469.stage(sid) or {}
        ext=cfg.get('m_AutoAttackExtensionGroupId') or []
        self.lua.globals()[b'configs'][sid]=self.table({'m_AutoAttackExtensionGroupId':{'Length':len(ext)}})
        row=H._stage_row(sid)
        raw=proto2.enc_wrap(20275,{'vStageList':[row]})
        fs,used=parse_struct(raw)
        fs=fs[0].value[0].value[1][0].value
        names={f['tag']:f['name'] for f in proto2._doc['struct']['CmdStageData']}
        decoded={names[f.tag]:int(f.value) for f in fs if f.typ==T_POS and f.tag in names}
        self.native[b'HandlerMessage_Push_StageData'](self.native,self.table(decoded))
        return row

    def toggle(self,value,sid=None):
        ctx={'cs':proto2.enc_wrap(10619,{'iStageId':sid or self.sid,'iOpen':proto2.force0(value)})}
        body,label=H.HANDLERS[10619](ctx)
        fs,_=parse_struct(body)
        values={f.tag:int(f.value) for f in fs[0].value if f.typ==T_POS}
        if not ctx.get('response_code'):
            self.native[b'HandlerMessage_Stage_SetGodessState_SC'](self.native,
                self.table({'iStageId':values[0],'iOpen':values.get(1,0)}))
        return ctx,values

    def test_historical_three_star_row_unlocks_native_entry(self):
        self.clear();self.sync()
        self.assertTrue(self.native[b'IsAutoBattleUnlock'](self.native,self.sid))
        self.assertEqual(self.native[b'GetGodessState'](self.native,self.sid),1)

    def test_native_detail_displays_and_checks_toggle(self):
        self.clear();self.sync()
        panel=self.lua.globals().panel(self.detail,self.sid)
        self.detail[b'_SetAutoBattle'](panel)
        self.assertTrue(panel[b'm_AutoAttackExBtn'][b'active'])
        self.assertTrue(panel[b'm_togEnableGoldess'][b'active'])
        self.assertTrue(panel[b'm_togEnableGoldess_Toggle'][b'isOn'])

    def test_native_entry_remains_locked_before_three_stars(self):
        for stars in (0,1,2):
            self.player['stages'][str(self.sid)]=stars
            self.sync()
            self.assertFalse(self.native[b'IsAutoBattleUnlock'](self.native,self.sid))
            panel=self.lua.globals().panel(self.detail,self.sid)
            self.detail[b'_SetAutoBattle'](panel)
            self.assertFalse(panel[b'm_AutoAttackExBtn'][b'active'])

    def test_toggle_off_wire_updates_native_ui_and_survives_refresh(self):
        self.clear();self.sync();ctx,values=self.toggle(0)
        self.assertNotIn('response_code',ctx)
        self.assertEqual(values,{0:self.sid,1:0})
        self.sync()
        panel=self.lua.globals().panel(self.detail,self.sid)
        self.detail[b'_SetAutoBattle'](panel)
        self.assertFalse(panel[b'm_togEnableGoldess_Toggle'][b'isOn'])
        self.assertTrue(panel[b'm_AutoAttackExBtn'][b'gray'])

    def test_toggle_is_independent_for_each_stage(self):
        other=4006019;self.clear();self.clear(other)
        self.toggle(0);self.sync(other)
        self.assertFalse(D.enabled(self.sid))
        self.assertTrue(D.enabled(other))

    def test_invalid_and_unearned_toggle_changes_nothing(self):
        for sid,value in ((self.sid,1),(0,1),(4006021,2),(4006021,-1)):
            before=copy.deepcopy(self.player)
            ctx,_=self.toggle(value,sid)
            self.assertEqual(ctx['response_code'],1200)
            self.assertEqual(self.player,before)

    def test_invalid_toggle_is_rejected_even_after_qualification(self):
        self.clear()
        for value in (-1,2,99):
            before=copy.deepcopy(self.player)
            ctx,_=self.toggle(value)
            self.assertEqual(ctx['response_code'],1200)
            self.assertEqual(self.player,before)

    def test_toggle_round_trip_and_serialized_save_keep_only_new_state(self):
        self.clear();self.toggle(0)
        restored=json.loads(json.dumps(self.player))
        self.player.clear();self.player.update(restored)
        self.assertFalse(D.enabled(self.sid))
        self.toggle(1);self.assertTrue(D.enabled(self.sid))

    def test_real_unassisted_three_star_clear_qualifies(self):
        D.record_clear(self.sid,3,{'used_support':False},previous_score=0)
        self.clear();self.assertTrue(D.qualified(self.sid))

    def test_assisted_three_star_clear_is_not_backfilled_as_eligible(self):
        D.record_clear(self.sid,3,{'used_support':True},previous_score=0)
        self.clear();self.assertFalse(D.qualified(self.sid))

    def test_lower_star_clear_does_not_qualify(self):
        D.record_clear(self.sid,2,{},previous_score=0)
        self.player['stages'][str(self.sid)]=2
        self.assertFalse(D.qualified(self.sid))

    def test_later_unassisted_clear_upgrades_previous_assisted_clear(self):
        D.record_clear(self.sid,3,{'used_support':True},previous_score=0)
        self.clear()
        D.record_clear(self.sid,3,{},previous_score=3)
        self.assertTrue(D.qualified(self.sid))

    def test_later_assisted_clear_does_not_revoke_earned_qualification(self):
        D.record_clear(self.sid,3,{},previous_score=0)
        D.record_clear(self.sid,1,{'used_support':True},previous_score=3)
        self.assertTrue(D.qualified(self.sid))

    def test_qualification_read_does_not_mutate_save(self):
        self.clear();before=copy.deepcopy(self.player)
        D.qualified(self.sid);D.row_fields(self.sid);self.sync()
        self.assertEqual(self.player,before)

    def test_unsupported_stage_does_not_receive_entry_or_extensions(self):
        sid=next(s for s in (1001001,5001001,6001001) if not D.extensions(s))
        self.clear(sid)
        self.assertEqual(D.row_fields(sid),{})
        info={'iStageId':sid,'bAutoFight':1};D.apply_battle(info)
        self.assertNotIn('vExtensionGroup',info)

    def test_enabled_manual_battle_receives_configured_extension_once(self):
        self.clear();info={'iStageId':self.sid,'vExtensionGroup':[123]}
        D.apply_battle(info);D.apply_battle(info)
        self.assertEqual(info['vExtensionGroup'],[123,300052])

    def test_disabled_manual_battle_does_not_receive_blessing(self):
        self.clear();self.toggle(0)
        info={'iStageId':self.sid,'vExtensionGroup':[123]};D.apply_battle(info)
        self.assertEqual(info['vExtensionGroup'],[123])

    def test_disabling_manual_blessing_does_not_disable_auto_or_sweep(self):
        self.clear();self.toggle(0)
        for fields in ({'bAutoFight':1},{'iFightSceneType':1},{'iFightSceneType':2}):
            info={'iStageId':self.sid,**fields};D.apply_battle(info)
            self.assertEqual(info['vExtensionGroup'],[300052])

    def test_unearned_battle_never_receives_blessing(self):
        info={'iStageId':self.sid,'bAutoFight':1};D.apply_battle(info)
        self.assertNotIn('vExtensionGroup',info)

    def test_actual_start_reply_contains_blessing_and_tracks_support(self):
        import test_auto_replay_team as replay
        fixture=replay.ReplayTeamTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        fixture.player['stages']={str(fixture.stage):3}
        ctx,fields=fixture.begin(auto=1)
        info=next(f for f in fields[0].value if f.tag==1).value
        extension=next(f for f in info if f.tag==11)
        self.assertEqual([v.value for v in extension.value[1]],D.extensions(fixture.stage))
        self.assertFalse(ctx['fight']['used_support'])

    def test_actual_manual_start_and_restart_preserve_support_and_practice(self):
        import test_auto_replay_team as replay
        fixture=replay.ReplayTeamTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        name=proto2._doc['struct']['StructStartChallengeHireHero'][0]['name']
        ctx={'cs':proto2.enc_wrap(10603,{'iStageId':fixture.stage,'iPractice':1,
            'stHireHeroData':{name:123}})}
        H.h_stage_start(ctx)
        self.assertTrue(ctx['fight']['used_support'])
        self.assertTrue(ctx['fight']['practice'])
        ctx['cs']=proto2.enc_wrap(10617,{'iStageId':fixture.stage})
        H.h_stage_restart(ctx)
        self.assertTrue(ctx['fight']['used_support'])
        self.assertTrue(ctx['fight']['practice'])

    def test_practice_and_background_runs_do_not_earn_new_qualification(self):
        for fight,scene in (({'practice':True},0),({'auto':True},0),({},1),({},2)):
            D.record_clear(self.sid,3,fight,scene=scene)
            self.clear()
            self.assertFalse(D.qualified(self.sid))

    def test_support_field_decoding_and_empty_support(self):
        schema=proto2._doc['struct']['StructStartChallengeHireHero']
        field=schema[0]['name']
        for value,expected in ((0,False),(123,True)):
            raw=proto2.enc_wrap(10603,{'iStageId':self.sid,'stHireHeroData':{field:value}})
            fs,_=parse_struct(raw)
            self.assertEqual(D.used_support(fs[0].value),expected)

    def test_current_wire_uses_existing_native_30_percent_extension_config(self):
        import delim
        group=next(r for r in delim.load_table('ExtensionGroup')['rows'] if r['ExtensionGroupId']==300052)
        extension=next(r for r in delim.load_table('Extension')['rows'] if r['ExtensionId']==6)
        self.assertEqual(group['m_ExtensionGroupContent'],[6])
        self.assertEqual(extension['m_ExtensionSkillId'],[300052])
        self.assertIn('30%',extension['m_ExtensionDesc'])

    def test_handler_integration_is_present_before_start_and_finish_wire_encoding(self):
        import inspect
        start=inspect.getsource(H.h_stage_start)
        finish=inspect.getsource(H.h_stage_finish)
        self.assertLess(start.index('stage_dominance.apply_battle(st)'),start.index('body = proto2.enc_wrap(10604, {'))
        self.assertIn("stage_dominance.used_support(top)",start)
        self.assertIn("stage_dominance.record_clear(stage_id, score",finish)
        self.assertIs(H.HANDLERS[10619],D.set_state)

    def test_previous_stage_replay_uid_is_retained(self):
        self.clear()
        self.player['auto_challenge']={str(self.sid):{'fight_uid':814139707}}
        self.assertEqual(H._stage_row(self.sid)['iAutoChallengeFightUid'],814139707)


if __name__=='__main__':
    unittest.main(verbosity=2)
