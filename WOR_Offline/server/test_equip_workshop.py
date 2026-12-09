"""Equipment repair regressions. All mutations use in-memory player state."""
import ast
import copy
import json
from pathlib import Path
import random
import unittest
from unittest.mock import patch

import equip_cfg as C
import equip_handlers as H
import equip_inventory as I
import equip_proto as P
import equip_rank
import equip_store as S
import equip_sys as E
import equip_workshop as W
import func_unlock
import gamedata as G
import proto2
from sdp import parse_struct


def fields(body):
    return {f.tag: f for f in parse_struct(body)[0][0].value}


def rewards(body):
    vec = fields(body).get(0)
    if not vec:
        return []
    return [(dict((f.tag, f.value) for f in item.value)[0],
             dict((f.tag, f.value) for f in item.value)[1]) for item in vec.value[1]]


class EquipmentTests(unittest.TestCase):
    def setUp(self):
        self.player = {'equips': [], 'heroes': [{'iHeroId': 100001, 'iBaseId': 2004},
                                               {'iHeroId': 100002, 'iBaseId': 2005}],
                       'currency': {'coin': 10000000, 'diamond': 0, 'energy': 0},
                       'items': {str(i): 100 for i in (3502, 3508, 3701, 3703, 3706,
                                  3708, 3711, 3712, 10001, 10004, 10005, 10006,
                                  10007, 10008, 10009, 10010, 10011, 10016, 10017,
                                  10018, 10019)}, 'next_uid': {'equip': 300001},
                       'quests': [], 'stages': {}}
        for p in (patch.object(G, 'doc', return_value=self.player),
                  patch.object(G, 'flush'), patch.object(G, 'inf_on', return_value=False),
                  patch('quest_taps.emit'), patch('quest_progress.record'),
                  patch('questengine.track')):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(W._table.cache_clear)
        W._rng.seed(1234)
        H._rng.seed(1234)

    def equip(self, iid=711001, star=6, level=16, **values):
        return S.create(iid, star=star, level=level, _persist=False, **values)

    def call(self, op, values=None, success=True, ctx=None):
        ctx = {} if ctx is None else ctx
        ctx.pop('response_code', None)
        ctx['cs'] = proto2.enc_wrap(op, values or {})
        fn = H.HANDLERS.get(op) or W.HANDLERS[op]
        body, label = fn(ctx)
        self.assertEqual('response_code' not in ctx, success, label)
        self.assertEqual(parse_struct(body)[1], len(body), label)
        return body, ctx

    def unchanged_call(self, op, values):
        before = copy.deepcopy(self.player)
        _body, ctx = self.call(op, values, success=False)
        self.assertEqual(self.player, before)
        self.assertNotIn('equip_cost', ctx)
        self.assertNotIn('equip_push', ctx)

    def test_forge_native_recipes_costs_and_reward_uids(self):
        for recipe, material in ((102, 3502), (402, 3508)):
            before = len(self.player['equips'])
            body, ctx = self.call(21339, {'iForgeId': recipe, 'iNum': 1})
            made = self.player['equips'][before:]
            self.assertEqual(rewards(body), [(e['iItemId'], e['iItemUid']) for e in made])
            self.assertEqual(self.player['items'][str(material)], 80)
            self.assertEqual(ctx['equip_cost'], [(material, -20)])
            self.assertEqual(ctx['equip_push']['update'], made)

    def test_forge_batch_and_real_pools(self):
        self.player['items']['3502'] = 1000
        body, _ctx = self.call(21339, {'iForgeId': 102, 'iNum': 50})
        self.assertEqual(len(rewards(body)), 50)
        self.assertEqual(len({uid for iid, uid in rewards(body)}), 50)
        self.assertEqual(self.player['items']['3502'], 0)
        rule = W._table('Forge', 'm_RuleId')[102]
        pool = set(W.forge_pool(rule)) | {v[0] for v in W.segments(rule['m_ExclusiveEquip']) if E.base(v[0])}
        self.assertTrue(all(e['iItemId'] in pool for e in self.player['equips']))

    def test_forge_empty_balance_bad_ids_and_counts_are_atomic(self):
        for recipe, count in ((100101, 1), (0, 1), (102, 0), (102, -1), (102, 9999)):
            self.unchanged_call(21339, {'iForgeId': recipe, 'iNum': count})
        self.player['items']['3502'] = 19
        self.unchanged_call(21339, {'iForgeId': 102, 'iNum': 1})

    def test_forge_failure_rolls_back_cost_equipment_uid_and_quests(self):
        self.player['items']['3502'] = 1000
        original = S.create
        def create(*args, **kw):
            if self.player['equips']:
                raise ValueError('injected equipment creation failure')
            self.player['quests'].append({'test': 'creation side effect'})
            return original(*args, **kw)
        with patch.object(S, 'create', side_effect=create):
            self.unchanged_call(21339, {'iForgeId': 102, 'iNum': 10})

    def test_forge_capacity_before_spending(self):
        row = copy.deepcopy(W._table('CommonConfig', 'm_Config'))
        row['EquipBagMaxNum']['m_Paramter'] = '1'
        original = W._table
        def table(name, key):
            return row if name == 'CommonConfig' else original(name, key)
        self.equip()
        with patch.object(W, '_table', side_effect=table):
            self.unchanged_call(21339, {'iForgeId': 102, 'iNum': 1})

    def test_identify_all_six_tokens_part_cost_and_uid(self):
        for token in (3701, 3703, 3706, 3708, 3711, 3712):
            body, ctx = self.call(21341, {'iItemId': token})
            iid, uid = rewards(body)[0]
            self.assertEqual(S.by_uid(uid)['iItemId'], iid)
            self.assertEqual(E.equip_type_of(iid), 0 if token in (3701, 3706) else 2)
            self.assertEqual(self.player['items'][str(token)], 99)
            self.assertIn((token, -1), ctx['equip_cost'])

    def test_identify_bad_token_or_insufficient_items_never_spends(self):
        self.unchanged_call(21341, {'iItemId': 10008})
        self.player['items']['3706'] = 0
        self.unchanged_call(21341, {'iItemId': 3706})

    def test_sublimation_changes_configured_id_not_arbitrary_star(self):
        e = self.equip(iHeroId=100001, bLocked=1)
        vice = copy.deepcopy(e['vViceAttrList'])
        master_pool, uid = e['iMasterPoolId'], e['iItemUid']
        self.player['items']['10001'] = 250
        body, ctx = self.call(21333, {'iEquipUid': uid})
        self.assertEqual(e['iItemId'], 711301)
        self.assertEqual(e['iStarLvl'], 10)
        self.assertEqual(e['iLevel'], 16)
        self.assertEqual(e['iItemUid'], uid)
        self.assertEqual(e['iHeroId'], 100001)
        self.assertEqual(e['bLocked'], 1)
        self.assertEqual(e['iMasterPoolId'], master_pool)
        self.assertEqual(e['vViceAttrList'], vice)
        self.assertCountEqual(ctx['equip_cost'], [(1, -300000), (10001, -200)])
        self.assertEqual(self.player['items']['10001'], 50)
        self.assertEqual(ctx['equip_hero_refresh'], [100001])

    def test_sublimation_ancient_and_mutation_quality_transitions(self):
        for iid, star, target, new_star in ((711021, 8, 711321, 11), (811021, 12, 811321, 13)):
            self.player['items']['10001'] = 1000
            e = self.equip(iid, star)
            self.call(21333, {'iEquipUid': e['iItemUid']})
            self.assertEqual((e['iItemId'], e['iStarLvl']), (target, new_star))

    def test_sublimation_rejects_low_level_no_rule_or_insufficient_cost(self):
        for iid, level in ((711001, 15), (100101, 16), (711301, 16)):
            e = self.equip(iid, level=level)
            self.unchanged_call(21333, {'iEquipUid': e['iItemUid']})
        e = self.equip()
        self.player['currency']['coin'] = 0
        self.unchanged_call(21333, {'iEquipUid': e['iItemUid']})

    def test_native_gem_plans_all_functions_and_quality_restrictions(self):
        e = self.equip()
        for func in (1, 2, 5, 7, 9, 11):
            row, costs = W.gem_plan(e, func)
            self.assertEqual(costs[0][0], row['m_Item'])
        for func in (3, 4, 6, 8, 10):
            with self.assertRaises(ValueError):
                W.gem_plan(e, func)
        e['iStarLvl'] = 8
        for func in (1, 2, 3, 4, 6, 8, 10, 11):
            W.gem_plan(e, func)
        e['iItemId'] = 711002
        with self.assertRaises(ValueError):
            W.gem_plan(e, 3)

    def test_transmutation_preview_accept_persistent_and_once_only(self):
        e = self.equip()
        old = copy.deepcopy(e)
        _body, ctx = self.call(21001, {'uiEquipUid': e['iItemUid']})
        self.assertEqual(e, old)
        self.assertEqual(self.player['items']['10009'], 99)
        self.assertEqual(W.pending()['kind'], 'advance')
        self.player.update(json.loads(json.dumps(self.player)))
        preview = copy.deepcopy(W.pending()['equip'])
        # New connection, not the request context used to generate the result.
        self.call(21041, {'bTheNewOne': 1})
        e = S.by_uid(old['iItemUid'])
        self.assertEqual(e['iItemId'], preview['iItemId'])
        self.assertEqual(e['vViceAttrList'], old['vViceAttrList'])
        self.assertFalse(W.pending())
        self.unchanged_call(21041, {'bTheNewOne': 1})

    def test_preview_discard_does_not_refund_paid_attempt(self):
        e = self.equip()
        old = copy.deepcopy(e)
        self.call(21001, {'uiEquipUid': e['iItemUid']})
        self.call(21041, {'bTheNewOne': 0})
        self.assertEqual(e, old)
        self.assertEqual(self.player['items']['10009'], 99)
        self.assertFalse(W.pending())

    def test_pending_preview_prevents_overwrite_and_stale_apply(self):
        e = self.equip()
        self.call(21001, {'uiEquipUid': e['iItemUid']})
        self.unchanged_call(21001, {'uiEquipUid': e['iItemUid']})
        self.unchanged_call(21323, {'iItemUid': e['iItemUid']})
        e['vViceAttrList'][0]['iValue'] += 1
        self.unchanged_call(21041, {'bTheNewOne': 1})
        self.call(21041, {'bTheNewOne': 0})

    def test_mutation_effect_uses_configured_weighted_pool(self):
        e = self.equip(711021, 8)
        options = W.effect_options(e)
        self.assertTrue(options)
        old = copy.deepcopy(e)
        self.call(21003, {'uiEquipUid': e['iItemUid']})
        p = W.pending()['equip']
        group, index = E.unpack_effect_id(p['iVaryEffectId'])
        self.assertEqual(group, W._suit(e)['m_BlessEffectID'])
        self.assertIn(index, dict(options))
        self.assertEqual(p['vViceAttrList'], old['vViceAttrList'])
        self.call(21043, {'bTheNewOne': 1})
        self.assertEqual(e['iStarLvl'], 12)
        self.assertEqual(self.player['items']['10010'], 99)

    def test_mutation_wrong_slot_quality_and_insufficient_cost(self):
        for iid, star in ((711002, 8), (711001, 6)):
            e = self.equip(iid, star)
            self.unchanged_call(21003, {'uiEquipUid': e['iItemUid']})
        e = self.equip(711021, 8)
        self.player['items']['10010'] = 0
        self.unchanged_call(21003, {'uiEquipUid': e['iItemUid']})

    def test_secondary_change_uses_pool_id_not_attribute_id(self):
        e = self.equip(711021, 8)
        source = e['vViceAttrList'][0]['iPoolId']
        reply, _ctx = self.call(21007, {'uiEquipUid': e['iItemUid'], 'uiAttrId': source})
        p = copy.deepcopy(W.pending())
        self.assertEqual(fields(reply)[2].value, p['index'])
        body, _ctx = self.call(21321)
        self.assertIn(3, fields(body))
        restored = {f.tag: f.value for f in fields(body)[3].value}
        self.assertEqual(restored[1], p['index'])
        self.call(21009, {'bTheNewOne': 1})
        changed = e['vViceAttrList'][p['index']]
        self.assertEqual(changed, p['equip']['vViceAttrList'][p['index']])
        self.assertEqual(e['uiViceChangeAttrId'], changed['iPoolId'])
        self.assertEqual(P.equip_data(e)['uiViceChangeAttrId'], changed['iPoolId'])
        self.assertEqual(changed['iAttrId'], E.vice_attr_from_pool(changed['iPoolId']))
        self.assertEqual(len({v['iAttrId'] for v in e['vViceAttrList']}), 4)

    def test_secondary_conversion_preview_is_free_and_matches_guaranteed_choice(self):
        e = self.equip(711021, 8)
        source = e['vViceAttrList'][0]['iPoolId']
        _index, options = W.vice_options(e, source)
        target = options[0][0]
        before = copy.deepcopy(self.player)
        body, _ctx = self.call(21013, {'uiEquipUid': e['iItemUid'],
                             'uiChangeSourceViceAttId': source, 'uiChangTargetViceAttId': target})
        self.assertEqual(before, self.player)
        self.player['items']['6101'] = 10
        self.call(21011, {'uiBlessOp': 4, 'uiEquipUid': e['iItemUid'],
                          'uiChangeSourceViceAttId': source, 'uiChangTargetViceAttId': target})
        new = next(v for v in e['vViceAttrList'] if v['iPoolId'] == target)
        self.assertEqual(fields(body)[3].value, new['iValue'])
        self.assertEqual(self.player['items']['6101'], 0)

    def test_native_guaranteed_attribute_id_resolves_pool_and_pays_displayed_cost(self):
        e = self.equip(711021, 8)
        source = e['vViceAttrList'][0]['iPoolId']
        _index, options = W.vice_options(e, source)
        pool = options[0][0]
        attribute = E.vice_attr_from_pool(pool)
        body, _ctx = self.call(21013, {'uiEquipUid': e['iItemUid'],
                       'uiChangeSourceViceAttId': source, 'uiChangTargetViceAttId': attribute})
        self.assertEqual(fields(body)[2].value, attribute)
        self.player['items']['6101'] = 10
        _body, ctx = self.call(21011, {'uiBlessOp': 4, 'uiEquipUid': e['iItemUid'],
                       'uiChangeSourceViceAttId': source, 'uiChangTargetViceAttId': attribute})
        self.assertIn(pool, [v['iPoolId'] for v in e['vViceAttrList']])
        self.assertEqual(e['uiViceChangeAttrId'], pool)
        self.assertCountEqual(ctx['equip_cost'], [(1, -200000), (10011, -1), (6101, -10)])

    def test_guaranteed_choice_does_not_spend_progress_without_materials(self):
        e = self.equip()
        self.player['items']['6100'] = 15
        self.player['items']['10009'] = 0
        self.unchanged_call(21011, {'uiBlessOp': 2, 'uiEquipUid': e['iItemUid'],
                                 'uiAdvanceEquipBaseId': W.advance_options(e)[0][0]})

    def test_secondary_conversion_rejects_duplicate_pool_and_wrong_locked_attribute(self):
        e = self.equip(711021, 8)
        source = e['vViceAttrList'][0]['iPoolId']
        self.unchanged_call(21013, {'uiEquipUid': e['iItemUid'],
                            'uiChangeSourceViceAttId': source, 'uiChangTargetViceAttId': source})
        e['uiViceChangeAttrId'] = e['vViceAttrList'][1]['iPoolId']
        self.unchanged_call(21007, {'uiEquipUid': e['iItemUid'], 'uiAttrId': source})

    def test_hammer_costs_and_single_pool_restriction(self):
        for iid, star, mat, gold in ((711001, 6, 10006, 250000), (711021, 8, 10007, 500000)):
            e = self.equip(iid, star)
            old = copy.deepcopy(e)
            pool = e['vViceAttrList'][0]['iPoolId']
            _body, ctx = self.call(21347, {'iEquipUid': e['iItemUid'], 'iAttrId': pool})
            self.assertEqual(e['iReforgeOneAttrId'], pool)
            self.assertEqual(e['vViceAttrList'][1:], old['vViceAttrList'][1:])
            self.assertEqual(e['vViceAttrList'][0]['iPoolId'], pool)
            self.assertCountEqual(ctx['equip_cost'], [(mat, -1), (1, -gold)])
            self.unchanged_call(21347, {'iEquipUid': e['iItemUid'], 'iAttrId': e['vViceAttrList'][1]['iPoolId']})

    def test_hammer_missing_material_low_level_or_bad_pool_never_changes(self):
        e = self.equip()
        self.player['items']['10006'] = 0
        self.unchanged_call(21347, {'iEquipUid': e['iItemUid'], 'iAttrId': e['vViceAttrList'][0]['iPoolId']})
        self.player['items']['10006'] = 100
        self.unchanged_call(21347, {'iEquipUid': e['iItemUid'], 'iAttrId': 99999})
        e['iLevel'] = 15
        self.unchanged_call(21347, {'iEquipUid': e['iItemUid'], 'iAttrId': e['vViceAttrList'][0]['iPoolId']})

    def test_all_recast_material_variants_correct_and_durable(self):
        for func, star, material in ((7, 6, 10005), (8, 8, 10016), (9, 6, 10017), (10, 8, 10018)):
            e = self.equip(star=star)
            old = copy.deepcopy(e)
            body, ctx = self.call(21335, {'iEquipUid': e['iItemUid'], 'iReforgeType': func})
            self.assertEqual(e, old)
            self.assertIn((material, -1), ctx['equip_cost'])
            self.assertIn('stReforgeEquip', W.list_fields())
            self.call(21337, {'bTheNewOne': 1})
            self.assertFalse(W.pending())
            self.assertEqual(e['iMasterPoolId'], old['iMasterPoolId'])
            self.assertEqual(e['iLevel'], old['iLevel'])
            self.unchanged_call(21337, {'bTheNewOne': 1})

    def test_legacy_recast_minimum_level_and_gem_quality(self):
        e = self.equip(level=3)
        self.unchanged_call(21335, {'iEquipUid': e['iItemUid'], 'iReforgeType': 1})
        e['iLevel'] = 4
        self.call(21335, {'iEquipUid': e['iItemUid'], 'iReforgeType': 1})
        self.call(21337, {'bTheNewOne': 0})
        self.unchanged_call(21335, {'iEquipUid': e['iItemUid'], 'iReforgeType': 8})

    def test_pending_list_has_native_preview_and_settings_fields(self):
        e = self.equip()
        self.call(21001, {'uiEquipUid': e['iItemUid']})
        body, _ctx = self.call(21321)
        self.assertTrue({0, 4, 6, 7} <= set(fields(body)))

    def test_intensify_settings_saved_and_validated(self):
        body, _ctx = self.call(21031, {'iBeginLv': 12, 'bWork': 1})
        self.assertEqual(fields(body)[0].value, 12)
        self.assertEqual(W.settings(), {'iBeginLv': 12, 'bWork': 1})
        self.unchanged_call(21031, {'iBeginLv': 99, 'bWork': 1})

    def test_guaranteed_choice_requires_progress_and_valid_target(self):
        e = self.equip()
        self.unchanged_call(21011, {'uiBlessOp': 2, 'uiEquipUid': e['iItemUid'], 'uiAdvanceEquipBaseId': 711301})
        self.player['items']['6100'] = 15
        self.unchanged_call(21011, {'uiBlessOp': 2, 'uiEquipUid': e['iItemUid'], 'uiAdvanceEquipBaseId': 100101})
        target = W.advance_options(e)[0][0]
        self.call(21011, {'uiBlessOp': 2, 'uiEquipUid': e['iItemUid'], 'uiAdvanceEquipBaseId': target})
        self.assertEqual(e['iItemId'], target)
        self.assertEqual(self.player['items']['6100'], 0)

    def test_pity_counter_increments_and_caps(self):
        e = self.equip()
        self.player['items']['6100'] = 29
        for _ in range(2):
            self.call(21001, {'uiEquipUid': e['iItemUid']})
            self.call(21041, {'bTheNewOne': 0})
        self.assertEqual(self.player['items']['6100'], 30)

    def test_batch_enhancement_uses_gold_not_recast_hammers(self):
        e = self.equip(level=0)
        before_items = copy.deepcopy(self.player['items'])
        self.call(21397, {'vItemUid': [e['iItemUid'], e['iItemUid']], 'uiTargetLevel': 4})
        self.assertEqual(e['iLevel'], 4)
        self.assertEqual(self.player['items'], before_items)
        self.assertLess(self.player['currency']['coin'], 10000000)

    def test_success_crystal_setting_actually_guarantees_and_reports_consumption(self):
        e = self.equip(level=15)
        self.player['items']['10015'] = 2
        self.call(21031, {'iBeginLv': 15, 'bWork': 1})
        with patch.object(H._rng, 'randrange', return_value=9999):
            body, ctx = self.call(21323, {'iItemUid': e['iItemUid']})
        self.assertEqual(e['iLevel'], 16)
        self.assertEqual(self.player['items']['10015'], 1)
        self.assertEqual(fields(body)[4].value, 1)
        self.assertIn((10015, -1), ctx['equip_cost'])

    def test_success_crystal_not_spent_when_disabled_below_threshold_or_unaffordable(self):
        e = self.equip(level=14)
        self.player['items']['10015'] = 3
        self.call(21031, {'iBeginLv': 15, 'bWork': 1})
        with patch.object(H._rng, 'randrange', return_value=9999):
            self.call(21323, {'iItemUid': e['iItemUid']})
        self.assertEqual(self.player['items']['10015'], 3)
        e['iLevel'] = 15
        self.player['currency']['coin'] = 0
        self.unchanged_call(21323, {'iItemUid': e['iItemUid']})

    def test_batch_success_crystal_uses_one_per_affordable_upgrade(self):
        a, b = self.equip(level=15), self.equip(level=15)
        self.player['items']['10015'] = 2
        self.call(21031, {'iBeginLv': 15, 'bWork': 1})
        body, ctx = self.call(21397, {'vItemUid': [a['iItemUid'], b['iItemUid']], 'uiTargetLevel': 16})
        self.assertEqual((a['iLevel'], b['iLevel']), (16, 16))
        self.assertEqual(self.player['items']['10015'], 0)
        self.assertEqual(fields(body)[3].value, 2)

    def test_success_crystal_not_wasted_on_existing_pity_guarantee(self):
        e = self.equip(level=15)
        e['_intensify_fail_level'] = 15
        e['_intensify_failures'] = E.intensify_guarantee(15, 6) - 1
        self.player['items']['10015'] = 2
        self.call(21031, {'iBeginLv': 15, 'bWork': 1})
        self.call(21323, {'iItemUid': e['iItemUid']})
        self.assertEqual(e['iLevel'], 16)
        self.assertEqual(self.player['items']['10015'], 2)

    def test_batch_enhancement_insufficient_gold_invalid_uid_is_atomic(self):
        e = self.equip(level=1)
        self.player['currency']['coin'] = 0
        self.unchanged_call(21397, {'vItemUid': [e['iItemUid']], 'uiTargetLevel': 4})
        self.player['currency']['coin'] = 10000000
        self.unchanged_call(21397, {'vItemUid': [e['iItemUid'], 999999], 'uiTargetLevel': 4})

    def test_batch_respects_configured_caps_and_stops_at_affordable_level(self):
        e = self.equip(star=3, level=0)
        self.player['currency']['coin'] = E.intensify_exp_need(0, 3)
        self.call(21397, {'vItemUid': [e['iItemUid']], 'uiTargetLevel': 16})
        self.assertEqual(e['iLevel'], 1)
        self.assertEqual(self.player['currency']['coin'], 0)

    def test_fodder_exp_is_computed_before_removal(self):
        e, food = self.equip(level=0), self.equip(710101, 3, 0)
        self.assertGreater(I.fodder_exp(food), 0)
        self.call(21323, {'iItemUid': e['iItemUid'], 'vEquipMaterial': [food['iItemUid']]})
        self.assertIsNone(S.by_uid(food['iItemUid']))
        self.assertGreater(e['iLevel'] + e.get('iIntensifyExp', 0), 0)

    def test_native_equipment_crystals_have_configured_experience(self):
        for iid, value in ((100000, 100), (100001, 500), (100002, 1000), (100003, 2000)):
            self.assertEqual(I.material_exp(iid), value)
            self.player['items'][str(iid)] = 3
            e = self.equip(level=1)
            self.call(21323, {'iItemUid': e['iItemUid'],
                             'vItemMaterial': [{'iID': iid, 'iNum': 2}]})
            self.assertEqual(self.player['items'][str(iid)], 1)
            self.assertGreater(e['iLevel'] + e['iIntensifyExp'], 1)

    def test_native_crystal_duplicates_are_aggregated_before_spending(self):
        e = self.equip(level=1)
        self.player['items']['100000'] = 1
        self.unchanged_call(21323, {'iItemUid': e['iItemUid'],
                          'vItemMaterial': [{'iID': 100000, 'iNum': 1}, {'iID': 100000, 'iNum': 1}]})

    def test_fodder_insufficient_gold_duplicate_locked_worn_self_never_consumed(self):
        e, food = self.equip(level=0), self.equip(710101, 3, 0)
        self.player['currency']['coin'] = 0
        self.unchanged_call(21323, {'iItemUid': e['iItemUid'], 'vEquipMaterial': [food['iItemUid']]})
        self.player['currency']['coin'] = 10000000
        for uids in ([food['iItemUid'], food['iItemUid']], [e['iItemUid']], [999999]):
            self.unchanged_call(21323, {'iItemUid': e['iItemUid'], 'vEquipMaterial': uids})
        for key in ('bLocked', 'iHeroId'):
            food[key] = 1
            self.unchanged_call(21323, {'iItemUid': e['iItemUid'], 'vEquipMaterial': [food['iItemUid']]})
            food[key] = 0

    def test_gems_and_recast_hammers_are_not_enhancement_fodder(self):
        e = self.equip(level=0)
        for iid in (10005, 10006, 10008, 10009, 10010, 10011):
            self.unchanged_call(21323, {'iItemUid': e['iItemUid'], 'vItemMaterial': [{'iID': iid, 'iNum': 1}]})

    def test_costs_aggregate_duplicate_item_entries(self):
        self.player['items']['10005'] = 1
        before = copy.deepcopy(self.player)
        self.assertFalse(H._pay_items([(10005, 1), (10005, 1)], {})[0])
        self.assertEqual(before, self.player)

    def test_sale_reward_matches_client_gold_preview_no_invented_hammers(self):
        for star in (3, 4, 5, 6, 8, 10, 11, 12, 13):
            for level in (0, E.max_level_of(star)):
                e = self.equip(star=star, level=level)
                q = equip_rank.quality_of_star(star)
                expected = C.intensify_exp_new(level)['m_EquipSoldMoney'][q - 1]
                self.assertEqual(E.sell_price(e), expected)
                self.assertEqual(E.decompose_reward(e), [(1, expected)])

    def test_sale_deduplicates_and_skips_locked_worn_and_pending(self):
        sale = self.equip()
        locked = self.equip(bLocked=1)
        worn = self.equip(iHeroId=100001)
        waiting = self.equip()
        self.call(21001, {'uiEquipUid': waiting['iItemUid']})
        gold = E.sell_price(sale)
        before = self.player['currency']['coin']
        body, ctx = self.call(21331, {'vEquipList': [e['iItemUid'] for e in (sale, sale, locked, worn, waiting)]})
        self.assertEqual(rewards(body), [(1, gold)])
        self.assertEqual(len(self.player['equips']), 3)
        self.assertEqual(self.player['currency']['coin'], before + gold)
        self.assertIn((1, gold), ctx['equip_cost'])

    def test_put_on_replacement_pushes_displaced_equipment(self):
        old = self.equip(iHeroId=100001)
        new = self.equip()
        body, ctx = self.call(21325, {'vItemUids': [new['iItemUid']], 'stHeroId': 100001})
        self.assertEqual(old['iHeroId'], 0)
        self.assertEqual(new['iHeroId'], 100001)
        self.assertCountEqual([e['iItemUid'] for e in ctx['equip_push']['update']], [old['iItemUid'], new['iItemUid']])

    def test_native_batch_hero_unequip_vector(self):
        first = self.equip(iHeroId=100001)
        second = self.equip(iHeroId=100002)
        self.call(21039, {'vHeroUid': [100001, 100002, 100001]})
        self.assertEqual((first['iHeroId'], second['iHeroId']), (0, 0))
        self.unchanged_call(21039, {'vHeroUid': [100001, 99999]})

    def test_equipment_pushes_are_consumed_once(self):
        body, ctx = self.call(21339, {'iForgeId': 102, 'iNum': 1})
        pushes = H.pushes(21339, ctx)
        self.assertIn(20114, [op for op, body, label in pushes])
        self.assertFalse(H.pushes(21339, ctx))

    def test_workshop_write_failure_restores_everything(self):
        e = self.equip()
        with patch.object(G, 'flush', side_effect=OSError('injected disk failure')):
            self.unchanged_call(21001, {'uiEquipUid': e['iItemUid']})

    def test_default_open_backend_switches_are_delivered(self):
        with patch.dict('os.environ', {'WOR_FUNC_UNLOCK': 'progressive'}):
            self.assertTrue({113, 133} <= set(func_unlock.target_ids()))
        self.assertTrue({113, 133} <= set(func_unlock.all_ids()))

    def test_all_workshop_rpcs_are_registered_in_main_dispatch(self):
        import handlers
        for op in W.HANDLERS:
            self.assertIs(handlers.HANDLERS[op], W.HANDLERS[op])

    def test_transport_prepushes_equipment_before_success_callback(self):
        root = Path(__file__).resolve().parents[2]
        tree = ast.parse((root / '_tools/dualsrv_spawn.py').read_text(encoding='utf-8-sig'))
        candidates = [node for node in ast.walk(tree) if isinstance(node, ast.If)
                      and 'prepush fail' in ast.unparse(node)]
        branch = min(candidates, key=lambda node: node.end_lineno - node.lineno)
        values = {node.value for node in ast.walk(branch.test) if isinstance(node, ast.Constant)}
        self.assertTrue({21339, 21341, 21333, 21347, 21009, 21041, 21043} <= values)


if __name__ == '__main__':
    unittest.main()
