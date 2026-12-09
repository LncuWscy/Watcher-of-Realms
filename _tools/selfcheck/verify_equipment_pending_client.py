"""Native first-mutation popup, confirmation, relog and paid state regression."""
import copy
import json
import re
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lupa.lua53 import LuaRuntime
from verify_equip_dungeon_client import ROOT, standard_chunk
import equip_workshop as W
import equip_store as S
import gamedata as G
import state
import proto2


class EquipmentPendingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw=(ROOT/'Watcher of Realms_Data/StreamingAssets/lua/logic.bin').read_bytes()
        raw=raw.translate(bytes(i^42 for i in range(256)))
        offsets=[m.start()for m in re.finditer(rb'\x1bLua\x53',raw)]+[len(raw)]
        cls.chunks={}
        for a,b in zip(offsets,offsets[1:]):
            name=re.search(rb'/([^/]+)\.lua',raw[a+30:a+500])
            if name and name[1]in(b'EquipData',b'Form_EquipGemSuccess',b'Form_EquipGemSuccess3'):
                cls.chunks[name[1]]=standard_chunk(raw[a:b])

    def setUp(self):
        self.player=G._defaults()
        self.player.update(equips=[],heroes=[],tutorial_mode=False)
        self.player['currency']['coin']=10000000
        self.player['items']['10010']=100
        for context in (patch.object(G,'_D',self.player),patch.object(state,'_data',state._defaults()),
                        patch.object(state,'_loaded',True),patch.object(G,'flush')):
            context.start();self.addCleanup(context.stop)
        self.equip=S.create(711021,star=8,level=16,_persist=False)
        self.old=copy.deepcopy(self.equip)
        ctx={'cs':proto2.enc_wrap(21003,{'uiEquipUid':self.equip['iItemUid']})}
        _,label=W.h_bless_effect(ctx)
        self.assertNotIn('response_code',ctx,label)
        self.paid=copy.deepcopy(W.pending())
        self.gold=G.currency()['coin']
        self.materials=copy.deepcopy(G.items())
        self.lua=LuaRuntime(encoding=None,unpack_returned_tuples=True)
        self.lua.execute(b'''
          function noop()end
          function class(name,super) local t={super=super};t.__index=t;t.new=function()return t end;return t end
          function require(name)return {OnActive=noop,OnInactive=noop,Refresh=function(self,cache,row)
            cache.rendered=row end}end
          function LoadPartialClass()end
          function RawInterface()end;function RegisterLuaUI()end
          CS={UnityEngine={PlayerPrefs={}},UI={UILocker={Instance={Lock=noop}},HeroHeadSpriteManager={Instance={}}}};MTTDProto={CmdId_Equip_BlessAdvance_SC=21002,CmdId_Equip_BlessEffect_SC=21004,
            Cmd_Equip_BlessEffect_Choose_CS=function()return{}end}
          DocDefines=setmetatable({},{__index=function(_,key)return key end})
          EquipGemType={Sublimation2=2,Mutation3=3};EBackspaceBehav={Block=1}
          EquipType={Arms=1,Breastplate=2,Helmet=3,Gloves=4,Shoes=5}
          UIDefines={ID_FORM_COMMONPOPUP=1,ID_FORM_EQUIPGEMSUCCESS=2,ID_FORM_EQUIPGEMSUCCESS3=3}
          MTTD={Function_EquipGem=1};AutoPlayAudio=noop;GetCommonText=function(x)return x end
          GetUIInstanceLua=function()return nil end
          mtFunctionData=function()return {FunctionType={Base=1},IsUnlock=function()return true end}end
          mtArtifactData=function()return {GetTmpArtifactData=function()return nil end}end
          CData_ItemQuality={GetValue_ByQualityId=function()return{GetError=function()return false end,m_mQualityName='quality'}end}
          CustomizeReplace=function(x)return x end
          function widget()
            return {SetActive=noop,text='',SetAtlasSprite=noop}
          end
          function panel(cls)
            return setmetatable({m_IsSkipAnim=true,m_MainFrame_Animations={},
              _SetAnimationsPlay=noop,_RefreshMutation=noop,KillTimer=noop,
              SetTimer=function(self,id,time,cb)self.timer=cb end,
              Hide=function(self)self.hidden=true end},
              {__index=function(self,key)
                if cls[key]then return cls[key]end
                if key:match('^m_')then local w=widget();rawset(self,key,w);return w end
              end})
          end
          UIHelper={GetTemplateCache=function(w)return w end}
        ''')
        self.data=self.lua.eval(b'load')(self.chunks[b'EquipData'])()
        self.first=self.lua.eval(b'load')(self.chunks[b'Form_EquipGemSuccess'])()
        self.final=self.lua.eval(b'load')(self.chunks[b'Form_EquipGemSuccess3'])()
        self.lua.globals()[b'data']=self.data
        self.lua.globals()[b'firstForm']=self.first
        self.lua.globals()[b'finalForm']=self.final
        self.lua.globals()[b'original']=self.table(self.native(self.old))
        self.lua.globals()[b'candidate']=self.table(self.native(self.paid['equip']))
        self.lua.globals()[b'confirmServer']=self.confirm
        self.lua.execute(b'''
          data.GetEquipByUid=function(self,uid)if original.iItemUid==uid then return original end end
          data._UpdateCache=function(self,row) original=row end
          data.CreateEquip=function(self,row)return row end
          data.GetEquipGemSkipAnim=function()return true end
          data.GetEquipGemChangeViceAttr=function()return nil end
          data.GetRecastChooseEquip=function()return nil end
          mtEquipData=function()return data end
          callbacks={};requests=0
          mtNetworkManager=function()return {SendGameMessageAsync=function(self,msg,success,fail)
            requests=requests+1;callbacks[#callbacks+1]={msg=msg,success=success,fail=fail}
          end}end
          function answer(ok)
            local call=table.remove(callbacks,1)
            if ok then confirmServer(call.msg.bTheNewOne);call.success({})else call.fail()end
          end
          function pending()
            data.m_EquipGemNewEquip={EquipData=candidate,EquipGemType=3}
          end
          function ShowUI(id,...)
            if id==1 then popup={args={...}};return end
            if id==2 then firstPanel=panel(firstForm);firstForm.OnActive(firstPanel);return end
            if id==3 then finalPanel=panel(finalForm);finalForm.SetInitParam(finalPanel,...);finalForm.OnActive(finalPanel)end
          end
        ''')

    def native(self,row):
        return dict(row,iQuality=8,vItemConfig={'m_mItemName':'equipment'},
            iVaryEffectId=int(row.get('iVaryEffectId')or 0))

    def table(self,value):
        if isinstance(value,dict):return self.lua.table_from({k.encode()if isinstance(k,str)else k:self.table(v)for k,v in value.items()})
        if isinstance(value,list):return self.lua.table_from([self.table(v)for v in value])
        return value.encode()if isinstance(value,str)else value

    def confirm(self,take):
        ctx={'cs':proto2.enc_wrap(21043,{'bTheNewOne':bool(take)})}
        _,label=W.h_bless_effect_choose(ctx)
        self.assertNotIn('response_code',ctx,label)
        self.assertEqual(G.currency()['coin'],self.gold)
        self.assertEqual(G.items(),self.materials)

    def install(self):
        self.lua.execute(b'require=function(name)assert(name=="UI/EquipGem/Form_EquipGemSuccess3");return finalForm end')
        self.lua.execute((ROOT/'_tools/equipment_pending_result_patch.lua').read_bytes())

    def navigate(self):
        self.lua.execute(b'data:ShowEquipGemTip();popup.args[6]()')

    def test_original_native_go_to_reproduces_unconfirmed_first_result_loop(self):
        self.lua.execute(b'pending()')
        self.navigate()
        self.assertTrue(self.lua.globals()[b'finalPanel'][b'hidden'])
        self.assertEqual(self.lua.globals()[b'requests'],0)
        self.assertEqual(W.pending(),self.paid)

    def test_fixed_relogin_go_to_sends_real_confirmation_then_renders_and_closes(self):
        self.lua.execute(b'pending()')
        self.install();self.navigate()
        self.assertEqual(self.lua.globals()[b'requests'],1)
        self.assertEqual(W.pending(),self.paid)
        self.lua.execute(b'answer(true);finalPanel.timer();finalForm.OnBtnCloseClicked(finalPanel)')
        self.assertFalse(W.pending())
        self.assertEqual(self.equip['iVaryEffectId'],self.paid['equip']['iVaryEffectId'])
        panel=self.lua.globals()[b'finalPanel']
        self.assertTrue(panel[b'hidden'])
        self.assertEqual(panel[b'm_TargetEquip_TemplateCache'][b'rendered'][b'iVaryEffectId'],self.equip['iVaryEffectId'])
        self.assertIsNone(self.data[b'm_EquipGemNewEquip'])

    def test_fresh_first_roll_container_also_uses_the_paid_candidate(self):
        self.install()
        self.lua.execute(b'finalPanel=panel(finalForm);finalForm.SetInitParam(finalPanel,{m_CurrentEquipSelected=original,[21004]={stTmpEquipData=candidate}});finalForm.OnActive(finalPanel);answer(true)')
        self.assertFalse(W.pending())
        self.assertEqual(self.equip['iVaryEffectId'],self.paid['equip']['iVaryEffectId'])

    def test_failed_confirmation_retains_paid_result_and_can_retry(self):
        self.install();self.lua.execute(b'pending()');self.navigate()
        self.lua.execute(b'answer(false)')
        self.assertEqual(W.pending(),self.paid)
        self.assertTrue(self.lua.globals()[b'finalPanel'][b'hidden'])
        self.navigate();self.lua.execute(b'answer(true)')
        self.assertFalse(W.pending())
        self.assertEqual(self.lua.globals()[b'requests'],2)

    def test_duplicate_activation_cannot_send_two_confirmations(self):
        self.install();self.lua.execute(b'pending()');self.navigate()
        self.lua.execute(b'finalForm.OnActive(finalPanel)')
        self.assertEqual(self.lua.globals()[b'requests'],1)

    def test_already_mutated_equipment_is_not_automatically_chosen(self):
        self.install();self.lua.execute(b'original.iVaryEffectId=99;pending();finalPanel=panel(finalForm);finalForm.OnActive(finalPanel)')
        self.assertEqual(self.lua.globals()[b'requests'],0)
        self.assertEqual(W.pending(),self.paid)

    def test_other_workshop_family_is_not_automatically_chosen(self):
        self.install();self.lua.execute(b'pending();data.m_EquipGemNewEquip.EquipGemType=2;finalPanel=panel(finalForm);finalForm.OnActive(finalPanel)')
        self.assertEqual(self.lua.globals()[b'requests'],0)
        self.assertEqual(W.pending(),self.paid)

    def test_closed_form_does_not_render_after_late_success(self):
        self.install();self.lua.execute(b'pending()');self.navigate()
        self.lua.execute(b'finalForm.OnBtnCloseClicked(finalPanel);finalForm.OnInactive(finalPanel);answer(true)')
        self.assertFalse(W.pending())
        self.assertIsNone(self.lua.globals()[b'finalPanel'][b'timer'])
        self.assertIsNotNone(self.data[b'm_EquipGemNewEquipResult'])

    def test_patch_is_idempotent(self):
        self.install();self.lua.execute(b'saved=finalForm.OnActive')
        self.lua.execute((ROOT/'_tools/equipment_pending_result_patch.lua').read_bytes())
        self.assertTrue(self.lua.eval(b'saved==finalForm.OnActive'))

    def test_server_accept_and_discard_keep_original_resources_and_equipment_uid(self):
        self.confirm(False)
        self.assertFalse(W.pending())
        self.assertEqual(self.equip,self.old)
        G.doc()[W.KEY]['pending']=copy.deepcopy(self.paid)
        self.confirm(True)
        self.assertEqual(self.equip['iItemUid'],self.old['iItemUid'])
        self.assertEqual(self.equip['iVaryEffectId'],self.paid['equip']['iVaryEffectId'])

    def test_pending_survives_real_save_reload_and_choice_is_not_charged_again(self):
        with tempfile.TemporaryDirectory(prefix='wor-mutation-save-')as temp:
            path=Path(temp)/'save.json'
            saved=state._defaults();saved['player']=copy.deepcopy(self.player)
            path.write_text(json.dumps(saved),encoding='utf8')
            with patch.object(state,'SAVE_PATH',str(path)),patch.object(G,'flush',lambda:None):
                state.load(str(path));G._D=None;G.load()
                self.player=G.doc();self.equip=S.by_uid(self.old['iItemUid'])
                self.assertEqual(W.pending(),self.paid)
                fields=W.list_fields()
                self.assertEqual(fields['uiTmpBuildEquipSource'],3)
                self.assertEqual(fields['stCommonTmpBuildEquip']['iVaryEffectId'],self.paid['equip']['iVaryEffectId'])
                self.confirm(True)
                self.assertFalse(W.pending())

    def test_startup_includes_reviewed_patch_and_native_result_asset_exists(self):
        import stage366
        self.assertIn('__WOR_FIRST_EQUIPMENT_MUTATION',stage366.patch_with_shop_state())
        assets=ROOT/'Watcher of Realms_Data/StreamingAssets'
        self.assertTrue(any('form_equipgemsuccess3' in p.name.lower()for p in assets.rglob('*')))


if __name__=='__main__':unittest.main()
