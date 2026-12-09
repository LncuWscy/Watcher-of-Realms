"""Committed-but-unacknowledged mutations, retries and authoritative UI recovery."""
import copy
import importlib.util
import json
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch

import verify_equipment_pending_client as native
import equip_workshop as W
import gamedata as G
import state
import proto2


class EquipmentConfirmationRecoveryTests(native.EquipmentPendingTests):
    # Reuse the native bytecode/server harness, not its inherited test collection.
    pass


for _name in dir(native.EquipmentPendingTests):
    if _name.startswith('test_'):
        setattr(EquipmentConfirmationRecoveryTests, _name, None)


class ConfirmationRegressionTests(EquipmentConfirmationRecoveryTests):
    def choose(self, seq=89, take=True):
        ctx={'cs':proto2.enc_wrap(21043,{'bTheNewOne':take}),'seq':seq}
        body,label=W.h_bless_effect_choose(ctx)
        return body,ctx,label

    def test_lost_success_reply_then_same_request_on_new_socket(self):
        body,ctx,label=self.choose()
        self.assertNotIn('response_code',ctx,label)
        left,right=socket.socketpair()
        right.close()
        left.close()
        try:
            with self.assertRaises(OSError):left.sendall(body)
        finally:left.close()
        paid_equipment=copy.deepcopy(self.equip)
        replay,newctx,label=self.choose()
        self.assertNotIn('response_code',newctx,label)
        self.assertEqual(replay,body)
        self.assertTrue(newctx['equipment_confirmation_replayed'])
        self.assertEqual(newctx['equip_push']['update'],[paid_equipment])
        self.assertEqual(self.equip,paid_equipment)
        self.assertEqual(G.currency()['coin'],self.gold)
        self.assertEqual(G.items(),self.materials)
        self.assertFalse(W.pending())

    def test_manual_retry_with_new_sequence_replays_without_spending(self):
        body,_,_=self.choose()
        again,ctx,label=self.choose(99)
        self.assertNotIn('response_code',ctx,label)
        self.assertEqual(again,body)
        self.assertEqual(G.items(),self.materials)

    def test_receipt_survives_actual_json_save_reload(self):
        body,_,_=self.choose()
        with tempfile.TemporaryDirectory(prefix='wor-choice-receipt-')as folder:
            path=Path(folder)/'save.json'
            document=state._defaults();document['player']=copy.deepcopy(self.player)
            path.write_text(json.dumps(document),encoding='utf8')
            with patch.object(state,'SAVE_PATH',str(path)):
                state.load(str(path));G._D=None;G.load()
                again,ctx,label=self.choose()
                self.assertNotIn('response_code',ctx,label)
                self.assertEqual(again,body)
                self.assertFalse(W.pending())

    def test_new_paid_preview_is_not_consumed_by_old_duplicate(self):
        self.choose()
        old=self.player[W.KEY]['effect_confirmation_requests'][:]
        W._preview('effect',self.equip,copy.deepcopy(self.equip))
        pending=copy.deepcopy(W.pending())
        _,ctx,_=self.choose()
        self.assertIn('response_code',ctx)
        self.assertEqual(W.pending(),pending)
        self.assertEqual(self.player[W.KEY]['effect_confirmation_requests'],old)
        self.assertNotIn('effect_confirmation',self.player[W.KEY])

    def test_other_pending_family_cannot_be_consumed(self):
        self.choose();W._preview('advance',self.equip,copy.deepcopy(self.equip))
        expected=copy.deepcopy(W.pending())
        _,ctx,_=self.choose(100)
        self.assertIn('response_code',ctx)
        self.assertEqual(W.pending(),expected)

    def test_manual_retry_sequence_cannot_confirm_a_later_roll(self):
        self.choose();self.choose(99)
        W._preview('effect',self.equip,copy.deepcopy(self.equip))
        expected=copy.deepcopy(W.pending())
        _,ctx,_=self.choose(99)
        self.assertIn('response_code',ctx)
        self.assertEqual(W.pending(),expected)

    def test_no_receipt_does_not_fabricate_success(self):
        self.player[W.KEY].pop('pending')
        _,ctx,_=self.choose()
        self.assertIn('response_code',ctx)

    def test_changed_equipment_or_opposite_decision_rejects_replay(self):
        self.choose()
        _,ctx,_=self.choose(90,False)
        self.assertIn('response_code',ctx)
        self.equip['iLevel']+=1
        _,ctx,_=self.choose(91)
        self.assertIn('response_code',ctx)

    def test_discard_is_replayable_but_never_turned_into_accept(self):
        body,ctx,label=self.choose(take=False)
        self.assertNotIn('response_code',ctx,label)
        self.assertEqual(self.equip,self.old)
        again,ctx,label=self.choose(take=False)
        self.assertNotIn('response_code',ctx,label)
        self.assertEqual(body,again)
        _,ctx,_=self.choose(90,True)
        self.assertIn('response_code',ctx)

    def test_transaction_write_failure_retains_paid_pending(self):
        before=copy.deepcopy(self.player)
        with patch.object(G,'flush',side_effect=OSError('injected disk write failure')):
            _,ctx,_=self.choose()
        self.assertIn('response_code',ctx)
        self.assertEqual(self.player,before)

    def test_native_lost_callback_can_retry_original_paid_candidate(self):
        self.install();self.lua.execute(b'pending()');self.navigate()
        self.choose()
        self.lua.execute(b'callbacks={};finalForm.OnInactive(finalPanel)')
        self.navigate()
        self.lua.execute(b'answer(true);finalPanel.timer();finalForm.OnBtnCloseClicked(finalPanel)')
        self.assertTrue(self.lua.globals()[b'finalPanel'][b'hidden'])
        self.assertIsNone(self.data[b'm_EquipGemNewEquip'])

    def authoritative_list(self):
        def current_list():
            fields=W.list_fields()
            fields['vEquipList']=[self.native(self.equip)]
            return self.table(fields)
        self.lua.globals()[b'currentList']=current_list
        self.lua.execute(b'''
          listRequests=0
          data._UpdateEquips=function(self,rows)original=rows[1]end
          data._UpdateEquipScheme=noop;data.InitIntensifySet=noop
          data._CreateEquip=function(self,row)return row end
          data.SendMessage_Equip_GetList=function(self)
            listRequests=listRequests+1
            self:HandlerMessage_Equip_GetList(currentList(),0)
          end
        ''')

    def test_legacy_committed_result_without_receipt_clears_only_via_native_list(self):
        self.choose();self.player[W.KEY].pop('effect_confirmation')
        self.authoritative_list()
        self.install();self.lua.execute(b'pending()');self.navigate()
        self.lua.execute(b'answer(false)')
        self.assertEqual(self.lua.globals()[b'listRequests'],1)
        self.assertIsNone(self.data[b'm_EquipGemNewEquip'])
        self.assertFalse(W.pending())

    def test_failed_confirmation_refresh_retains_real_paid_pending(self):
        self.authoritative_list()
        self.install();self.lua.execute(b'pending()');self.navigate()
        self.lua.execute(b'answer(false)')
        self.assertEqual(self.lua.globals()[b'listRequests'],1)
        self.assertIsNotNone(self.data[b'm_EquipGemNewEquip'])
        self.assertEqual(W.pending(),self.paid)

    def test_already_pushed_result_resyncs_without_choosing_again(self):
        self.choose();self.authoritative_list()
        self.install();self.lua.execute(b'pending();original=candidate;finalPanel=panel(finalForm);finalForm.OnActive(finalPanel)')
        self.assertEqual(self.lua.globals()[b'listRequests'],1)
        self.assertEqual(self.lua.globals()[b'requests'],0)
        self.assertIsNone(self.data[b'm_EquipGemNewEquip'])

    def test_broken_native_render_hides_and_reload_is_authoritative(self):
        self.authoritative_list()
        self.lua.execute(b'finalForm.OnActive=function()error("injected comparison render failure")end')
        self.install();self.lua.execute(b'pending()');self.navigate()
        self.lua.execute(b'answer(true)')
        self.assertTrue(self.lua.globals()[b'finalPanel'][b'hidden'])
        self.assertEqual(self.lua.globals()[b'listRequests'],1)
        self.assertIsNone(self.data[b'm_EquipGemNewEquip'])
        self.assertFalse(W.pending())


    def test_new_full_login_resets_sequence_history_but_keeps_receipt(self):
        import equipment_confirm_recovery as recovery
        self.choose()
        receipt=copy.deepcopy(self.player[W.KEY]['effect_confirmation'])
        recovery.begin_client_session()
        self.assertNotIn('effect_confirmation_requests',self.player[W.KEY])
        self.assertEqual(self.player[W.KEY]['effect_confirmation'],receipt)
        W._preview('effect',self.equip,copy.deepcopy(self.equip))
        _,ctx,label=self.choose()
        self.assertNotIn('response_code',ctx,label)


if __name__=='__main__':unittest.main()
