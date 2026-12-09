"""Pirate event integration tests; all writes are confined to a temporary save."""
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

TEMP = tempfile.TemporaryDirectory(prefix='wor-pirate-tests-')
os.environ['WOR_SAVE_PATH'] = str(Path(TEMP.name) / 'save.json')
os.environ['WOR_DLC_MAP_RUNTIME'] = '0'
ROOT = Path(__file__).resolve().parents[2]
source = json.loads((ROOT / 'saves/save.json').read_text(encoding='utf-8-sig'))
Path(os.environ['WOR_SAVE_PATH']).write_text(json.dumps(source), encoding='utf-8')
import gamedata as G
import handlers as H
import pirate_activity as E
import proto2 as P
import shop_sys
import quest_handlers
from sdp import w_sbeg, w_send, w_pos, w_vec


def request(op, values, ctx=None):
    fields = P.sc_spec(op)['fields']
    body = w_sbeg(0) + P._enc_fields(fields, values, 0) + w_send()
    ctx = {} if ctx is None else ctx
    ctx.pop('response_code', None)
    answer = H.dispatch(op, seq=int(ctx.get('seq', 1)), cs=body, ctx=ctx)
    return answer, ctx


def balance(iid):
    return G.item_count(iid)


class PirateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.baseline = copy.deepcopy(G.doc())

    def setUp(self):
        G._D = copy.deepcopy(self.baseline)
        G._D.pop(E.KEY, None)
        G._D.setdefault('gacha', {})['history'] = []
        for product_id in E.product_ids():
            G._D.get('shop', {}).get('buy', {}).pop(str(product_id), None)
        G._D['stages'].update({str(x): 3 for x in [1004001, *E.STAGES[:6]]})
        for sid in E.STAGES[-3:]:
            G._D['stages'].pop(str(sid), None)
        G._D['items']['3162'] = 10000
        G._D['items']['3163'] = 10000
        shop_sys._CAT = None

    def test_native_record_and_stage_list(self):
        record = E.activity_record()
        self.assertEqual(E.AID, record['iActivityId'])
        common = E.decode(E.cache._top(record['sCommParamSdp']), P.struct_fields('ActCommonCfgStage'))
        self.assertEqual(216, common['iChapterTypeId'])
        self.assertEqual(9052, common['iDamageChapterId'])
        self.assertEqual(16, len(common['vQuestIds']))
        self.assertEqual(20 * 86400, record['iEndTime'] - record['iBeginTime'])
        self.assertTrue(set(E.STAGES).issubset({r['iStageId'] for r in H.stage_rows()}))
        body, ctx = request(50001, {})
        self.assertIsNotNone(body[0])
        body, ctx = request(50003, {'vActivityId': [E.AID]})
        self.assertIsNotNone(body[0])

    def test_selection_persists_and_rejects_wrong_pool(self):
        values = {'uiActivityId': E.AID, 'stStageSelectDifficulty':
                  {'uiStageId': 9052001, 'vDifficultyId': [2100001,2101001]}}
        result, ctx = request(53082, values)
        self.assertFalse(ctx.get('response_code'))
        self.assertEqual([2100001,2101001], E.state()['selected']['9052001'])
        self.assertEqual(14000, E.challenge_score(9052001, [2100001,2101001]))
        saved = copy.deepcopy(E.state())
        values['stStageSelectDifficulty']['vDifficultyId'] = [2100001,2100002]
        request(53082, values, ctx)
        self.assertEqual(1, ctx['response_code'])
        self.assertEqual(saved, E.state())
        values['uiActivityId'] += 1
        request(53082, values, ctx)
        self.assertEqual(1, ctx['response_code'])

    def test_score_rewards_exactly_once(self):
        E.state()['scores']['9052001'] = 18000
        before = (balance(3162), balance(3163))
        result, ctx = request(53059, {'iActivityId': E.AID, 'iStageId': 9052001})
        self.assertFalse(ctx.get('response_code'))
        self.assertEqual((before[0]+400,before[1]+200), (balance(3162),balance(3163)))
        request(53059, {'iActivityId': E.AID, 'iStageId': 9052001}, ctx)
        self.assertEqual(1, ctx['response_code'])
        self.assertEqual((before[0]+400,before[1]+200), (balance(3162),balance(3163)))

    def test_quests_list_and_claim(self):
        result, ctx = request(10501, {})
        self.assertIsNotNone(result[0])
        rows = quest_handlers.build_rows()
        self.assertEqual(16, len([r for r in rows if r['qid'] in E.QUESTS]))
        before = balance(3162)
        result, ctx = request(10503, {'iQuestId': 200401, 'iActivityId': E.AID})
        self.assertFalse(ctx.get('response_code'))
        self.assertEqual(before + 200, balance(3162))
        request(10503, {'iQuestId': 200401, 'iActivityId': E.AID}, ctx)
        self.assertEqual(1, ctx['response_code'])
        self.assertEqual(before + 200, balance(3162))

    def test_summon_quest_counts_actual_pulls_for_any_pool(self):
        with patch.object(E, 'active', return_value=True):
            ctx = {'seq': 987, 'lottery': {'ok': True, 'unpaid': False,
                'pool': 20118, 'count': 10, 'got': [{} for _ in range(11)]}}
            pushes = E.pushes(10701, ctx)
            self.assertEqual(10, E.state()['summons'])
            rows = {row['iId']: row for row in E.quest_rows()}
            self.assertEqual(10, rows[200408]['iCurrStep'])
            self.assertEqual(2, rows[200408]['iState'])
            self.assertIn(20140, [op for op, _, _ in pushes])
            self.assertEqual([], E.pushes(10701, ctx))
            self.assertEqual(10, E.state()['summons'])

    def test_activity_recovers_summons_from_event_period_history(self):
        start, end = E.CONFIG['begin'], E.CONFIG['end']
        G.doc()['gacha']['history'] = [
            {'t': start - 1, 'poolId': 20118, 'count': 100},
            {'t': start, 'poolId': 20118, 'count': 10},
            {'t': start + 1, 'poolId': 20135, 'count': 200},
            {'t': end, 'poolId': 20135, 'count': 100},
        ]
        with patch.object(E, 'active', return_value=True):
            rows = {row['iId']: row for row in E.quest_rows()}
            self.assertEqual(210, E.state()['summons'])
            for qid, target in ((200408, 10), (200409, 50),
                                (200410, 100), (200411, 200)):
                self.assertEqual(target, rows[qid]['iCurrStep'])
                self.assertEqual(2, rows[qid]['iState'])
            E.quest_rows()
            self.assertEqual(210, E.state()['summons'])

    def test_unpaid_summons_do_not_advance_activity_quest(self):
        with patch.object(E, 'active', return_value=True):
            E.pushes(10701, {'seq': 988, 'lottery': {'ok': True,
                'unpaid': True, 'pool': 20118, 'count': 10, 'got': [{}]}})
            self.assertEqual(0, E.state()['summons'])

    def test_shop_currency_limit_and_no_other_shelf(self):
        products = E.products()
        self.assertEqual(13, len(products))
        self.assertEqual(E.product_ids(), {p['productId'] for p in shop_sys.catalog() if p['shelfId']==E.SHELF})
        before = balance(3162)
        result, ctx = request(11755, {'iProductId':3019007,'iNum':1,'iCostItemId':3162,'iActivityId':E.AID})
        self.assertEqual(before-200, balance(3162))
        self.assertEqual(1, shop_sys.bought(3019007))
        self.assertEqual(1, E.state()['purchases'])
        request(11755, {'iProductId':3019007,'iNum':1,'iCostItemId':3162,'iActivityId':E.AID}, ctx)
        self.assertEqual(before-200, balance(3162))

    def test_every_commodity_has_a_working_delivery_path(self):
        for product in E.products():
            pid = product['productId']
            check = shop_sys.can_buy(pid)
            if check['code'] in ('owned_skin', 'owned_camp_skin'):
                continue
            self.assertTrue(check['ok'], (pid, check))
            result, ctx = request(11755, {'iProductId':pid,'iNum':1,
                'iCostItemId':product['priceItemId'],'iActivityId':E.AID}, {'seq':pid})
            self.assertIsNotNone(result[0], (pid,result))
            self.assertEqual(1,shop_sys.bought(pid), (pid,result))

    def test_failed_battle_does_not_create_score(self):
        result, ctx = request(10603, {'iStageId':9052001,'iTeamId':1}, {'seq':501})
        uid = ctx['fight']['uid']
        request(10605, {'stCS': {'iStageId':9052001,'iScore':0,'iFightUid':uid}}, ctx)
        self.assertEqual({}, E.state()['scores'])
        self.assertEqual(0, E.state()['wins'])

    def test_story_uses_native_loans_without_changing_owned_heroes(self):
        before = copy.deepcopy(G.doc()['heroes'])
        result, ctx = request(10603, {'iStageId':9051001,'iTeamId':9051}, {'seq':601})
        self.assertFalse(ctx.get('response_code'), result)
        values = E.decode(E.cache._top(result[0]), P.sc_spec(10604)['fields'])
        fights = values['stInfo']['vHeroFight']
        self.assertEqual([2001,2024,2055,2038,2097,2267,2026], [f['iBaseId'] for f in fights])
        self.assertEqual(9051,values['iChapterTeamId'])
        self.assertTrue(all(f['iLevel']==60 and f['iStarLevel']==6 for f in fights))
        self.assertEqual(before,G.doc()['heroes'])

    def test_selection_survives_reload(self):
        request(53082, {'uiActivityId':E.AID,'stStageSelectDifficulty':
                {'uiStageId':9052001,'vDifficultyId':[2101001]}})
        expected = copy.deepcopy(E.state())
        G.flush()
        G._D = None
        G.load()
        self.assertEqual(expected, E.state())

    def test_battle_start_and_duplicate_finish(self):
        ctx = {'seq': 401}
        result, ctx = request(10603, {'iStageId':9052001,'iTeamId':1}, ctx)
        self.assertFalse(ctx.get('response_code'), result)
        self.assertEqual(9052001, ctx['fight']['stage'])
        fields = E.decode(E.cache._top(result[0]), P.sc_spec(10604)['fields'])
        self.assertEqual(E.AID, fields['stInfo']['iActivityId'])
        self.assertTrue(fields['stInfo']['vHeroFight'])
        uid = ctx['fight']['uid']
        finish = {'stCS': {'iStageId':9052001,'iScore':3,'iFightUid':uid,'iTeamId':1}}
        result, ctx = request(10605, finish, ctx)
        self.assertFalse(ctx.get('response_code'), result)
        self.assertEqual(10000,E.state()['scores']['9052001'])
        self.assertEqual(1,E.state()['wins'])
        request(10605, finish, ctx)
        self.assertEqual(1,E.state()['wins'])

    def test_invalid_finish_and_expiry_do_not_reward(self):
        before = copy.deepcopy(G.doc())
        result, ctx = request(10605, {'stCS': {'iStageId':9052001,'iScore':3,'iFightUid':123}})
        self.assertEqual(1,ctx['response_code'])
        self.assertEqual(before.get('items'), G.doc().get('items'))
        self.assertFalse(E.active(E.CONFIG['end']))
        self.assertEqual([],E.products(E.CONFIG['end']))

    def test_ten_day_extension_keeps_record_shop_and_progress_in_same_event(self):
        self.assertEqual(1796158800, E.CONFIG['end'])
        original_end = 1795294800
        self.assertEqual(10 * 86400, E.CONFIG['end'] - original_end)
        s = E.state()
        s.update(wins=7, purchases=3, summons=11, claimed_quests=[200401])
        s['scores']['9052001'] = 18000
        s['claimed_scores']['9052001'] = 10000
        s['selected']['9052001'] = [2101001]
        expected = copy.deepcopy(s)
        for now in (original_end, original_end + 5 * 86400, E.CONFIG['end'] - 1):
            with self.subTest(now=now), patch.object(E.time, 'time', return_value=now):
                self.assertTrue(E.active())
                self.assertTrue(E.products())
                record = E.activity_record()
                self.assertEqual(E.AID, record['iActivityId'])
                self.assertEqual(E.CONFIG['begin'], record['iBeginTime'])
                self.assertEqual(E.CONFIG['end'], record['iEndTime'])
                self.assertEqual(E.CONFIG['end'], record['iShowTimeEnd'])
                common = E.decode(E.cache._top(record['sCommParamSdp']),
                                  P.struct_fields('ActCommonCfgStage'))
                self.assertEqual(E.CONFIG['end'] + 86400, common['iRecycleEndTime'])
                self.assertEqual(expected, E.state())
        self.assertFalse(E.active(E.CONFIG['end']))
        self.assertEqual([], E.products(E.CONFIG['end']))


if __name__ == '__main__':
    unittest.main(verbosity=2)
