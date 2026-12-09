"""Native selectable batch UI -> SDP request -> paid growth and refresh tests."""
import copy
import re
import unittest
from unittest.mock import patch

import verify_quick_star_unlock as unlock
from verify_equip_dungeon_client import ROOT, standard_chunk
import gamedata as G
import hero_cfg
import hero_growth as Growth
import hero_handlers as H
import proto2
from sdp import w_header, w_varint, w_pos, T_VEC, parse_struct


def packet(rows):
    encoded = []
    for row in rows:
        row = dict(row)
        dogs = row.get('vDogFoodHeroList', [])
        row['vDogFoodHeroList'] = {'__raw': w_header(2, T_VEC) + w_varint(len(dogs))
                                 + b''.join(w_pos(0, int(uid)) for uid in dogs)}
        encoded.append(row)
    return proto2.enc_wrap(10497, {'vOneClickStarLevelupHero': encoded})


def decode(raw):
    def value(field):
        if field.typ == 7:
            return {f.tag: value(f) for f in field.value}
        if field.typ == 5:
            return [value(f) for f in field.value[1]]
        return field.value
    return value(parse_struct(raw)[0][0])


class NativeQuickStarBatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        unlock.QuickStarUnlockTests.setUpClass()
        raw = (ROOT / 'Watcher of Realms_Data/StreamingAssets/lua/logic.bin').read_bytes()
        raw = raw.translate(bytes(i ^ 42 for i in range(256)))
        starts = [m.start() for m in re.finditer(rb'\x1bLua\x53', raw)] + [len(raw)]
        cls.form_chunk = next(standard_chunk(raw[a:b]) for a, b in zip(starts, starts[1:])
                              if b'/Form_QuickUpStarPro.lua' in raw[a+30:a+500])
        cls.patch = (ROOT / '_tools/quick_star_batch_patch.lua').read_bytes()

    def setUp(self):
        self.fixture = unlock.QuickStarUnlockTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.lua = self.fixture.lua
        self.player = G._defaults()
        self.player.update(heroes=[], equips=[], artifacts=[], items={'5': 1000000},
                           team=[1, []], currency={'coin': 1000000, 'diamond': 0})
        for mock in (patch.object(G, '_D', self.player), patch.object(G, 'flush'),
                     patch.object(G, 'inf_on', return_value=False), patch('quest_taps.emit')):
            mock.start()
            self.addCleanup(mock.stop)
        self.lua.globals().formClass = self.lua.eval(b'load')(self.form_chunk)()
        self.lua.execute(b'''
          table.empty=function(t)return not t or not next(t)end
          table.values=function(t)local out={};for _,v in pairs(t)do out[#out+1]=v end;return out end
          CurrencyType={Gold=1,HeroExp=5};QuickUpStarStatus={MaxStar=3}
          balances={[1]=1000000,[5]=1000000};heroes={}
          mtItemData=function()return {GetItemNumById=function(_,id)return balances[id]or 0 end}end
          hero.GetMaxStarLevelUpNum=function()return 10 end
          hero.GetCharactorByUid=function(_,id)return heroes[id]end
          hero.GetHeroMaxLevel=function(_,star)return star*10 end
          MTTDProto={Cmd_Hero_OneClickStarLevelUp_CS=function()return {}end,
            OneClickStarLevelUpHeroInfo=function()return {}end}
          mtNetworkManager=function()return {SendMessage=function(_,msg)captured=msg end}end
          form=formClass.new();form.m_iCurStar=2;form.m_CoinCost=1000
          form.m_vCurUpStar={};form.m_bSelectAllHero=true
          form._RefreshCostResourceBar=noop
        ''')

    def lt(self, value):
        if isinstance(value, dict):
            return self.lua.table_from({k.encode() if isinstance(k, str) else k: self.lt(v)
                                        for k, v in value.items()})
        if isinstance(value, (tuple, list)):
            return self.lua.table_from([self.lt(v) for v in value])
        return value.encode() if isinstance(value, str) else value

    def seed(self, level=1, star=2, items=0):
        h = G.add_hero(2007, star=star)
        h.update(iLevel=level, iExp=0, bLocked=0)
        dogs = [G.add_hero(2013, star=star)['iHeroId'] for _ in range(star-items)]
        if items:
            G.add_item(hero_cfg.star_cost(star)['item_id'], items)
        return h, dogs

    def row(self, h, dogs, count=0, level=None):
        return dict(iHeroId=h['iHeroId'], iLevelupToLevel=level if level is not None else
                    hero_cfg.level_cap(h['iStarLevel']), vDogFoodHeroList=list(dogs), iUseItemNum=count)

    def call(self, rows):
        ctx = {'cs': packet(rows)}
        body, label = H.h_oneclick_star(ctx)
        return ctx, decode(body), label

    def test_unlocked_entry_opens_native_batch_even_without_h5_14(self):
        self.fixture.scores[1005001] = 3
        self.fixture.apply_activity()
        self.lua.execute(b'hero:ShowQuickStarUp()')
        self.assertEqual(1, self.lua.globals().opened)
        self.lua.execute(self.patch)
        self.lua.execute(b'hero:ShowQuickStarUp()')
        self.assertEqual(2, self.lua.globals().opened)

    def test_entry_patch_keeps_locked_gate_and_is_idempotent(self):
        self.fixture.apply_activity()
        self.lua.execute(self.patch)
        self.assertFalse(self.fixture.unlocked())
        self.lua.execute(b'hero:ShowQuickStarUp();saved=hero.ShowQuickStarUp')
        self.assertEqual(1, self.lua.globals().opened)
        self.lua.execute(self.patch)
        self.assertTrue(self.lua.execute(b'return saved==hero.ShowQuickStarUp'))

    def test_native_select_all_submit_costs_and_selected_heroes_roundtrip(self):
        plans, all_dogs, targets = [], [], []
        for _ in range(3):
            h, dogs = self.seed()
            targets.append(h['iHeroId'])
            all_dogs.extend(dogs)
            self.lua.globals().heroes[h['iHeroId']] = self.lt(h)
            plans.append(dict(iHeroId=h['iHeroId'], dogs=dogs, items={'iNum': 0},
                              expCost=7050, state=-1))
        self.lua.globals().form[b'm_vCurUpStar'] = self.lt(plans)
        self.lua.execute(b'''
          form:_SelectItemDataByResource()
          assert(form.m_vRemainItems[1]==997000 and form.m_vRemainItems[5]==978850)
          form.m_vSelectList=form:_ConvertSelectItemToList()
          form._CheckItemHeroCanStarUp=function()return true end
          form:_SendMessageQuickUpStarBatch()
        ''')
        request = self.lua.globals().captured[b'vOneClickStarLevelupHero']
        rows = [dict(iHeroId=v[b'iHeroId'], iLevelupToLevel=v[b'iLevelupToLevel'],
                     iUseItemNum=v[b'iUseItemNum'], vDogFoodHeroList=list(v[b'vDogFoodHeroList'].values()))
                for v in request.values()]
        self.assertEqual(3, len(rows))
        ctx, response, _ = self.call(rows)
        self.assertEqual(targets, response[0])
        self.assertEqual(997000, G.currency()['coin'])
        self.assertEqual(978850, G.item_count(5))
        self.assertTrue(all(G.hero(hid)['iLevel']==20 and G.hero(hid)['iStarLevel']==3 for hid in targets))
        self.assertTrue(all(G.hero(hid) is None for hid in all_dogs))
        ops = [op for op, _, _ in H.pushes(10497, ctx)]
        self.assertIn(20115, ops)
        self.assertIn(20008, ops)
        self.assertIn(20004, ops)
        self.assertIn(20135, ops)
        self.assertLess(ops.index(20115), ops.index(20008))
        self.lua.globals().response = self.lt({'vHeroIdList': targets, 'iErrorCode': 0})
        self.lua.execute(b'''
          EventDefine={Charactor_QuickUpStarLevelUp='batch'}
          EventCenter={Broadcast=function(_,event,ids,code)
            assert(event=='batch'and code==0);returned=ids end}
          hero:_HandlerMessage_OneClickStarLevelUp(response)
        ''')
        self.assertEqual(targets, list(self.lua.globals().returned.values()))

    def test_native_selection_honors_experience_gold_and_ten_row_batch_cap(self):
        plans = [dict(iHeroId=i, expCost=7050, state=-1) for i in range(1, 13)]
        self.lua.globals().form[b'm_vCurUpStar'] = self.lt(plans)
        for gold, exp, expected in ((1000000, 1000000, 10), (2000, 1000000, 2),
                                    (1000000, 7050, 1), (1000000, 0, 0)):
            self.lua.globals().balances[1] = gold
            self.lua.globals().balances[5] = exp
            self.lua.execute(b'form:_SelectItemDataByResource()')
            selected = self.lua.globals().form[b'm_vSelectItem']
            self.assertEqual(expected, len(list(selected.values())))

    def test_rare_hero_material_toggle_uses_native_refresh_path(self):
        self.lua.execute(b'''
          mtPlayerRecord=function()return {SetIntPrefs=noop}end
          PlayerRecordDefine={QuickUpStar_ToggleSelect3Star=1}
          form._CheckLevelUpAndStarUp=noop;form.Refresh=noop
          form:_OnToggle3StarClicked(true);assert(form.m_bUse3StarHero==true)
          form:_OnToggle3StarClicked(false);assert(form.m_bUse3StarHero==false)
        ''')

    def test_original_candidate_planner_assigns_disjoint_heroes_and_materials(self):
        for _ in range(3):
            self.seed()
        rows = {}
        exp = {}
        for h in G.heroes():
            rows[h['iHeroId']] = dict(h, iSublimLevel=0, iAwakeningFlag=0, mSkillLevel={},
                config={'m_Quality': hero_cfg.hero_quality(h['iBaseId'])})
            exp[h['iHeroId']] = Growth.level_up_cost(h, Growth.level_cap(h))[0]
        self.lua.globals().heroes = self.lt(rows)
        self.lua.globals().expCosts = self.lt(exp)
        upstar = {i: {'m_ItemConsume': hero_cfg.star_cost(i)['item_id'],
                      'm_HeroConsume': hero_cfg.star_cost(i)['hero_consume']} for i in range(1, 5)}
        self.lua.globals().starConfig = self.lt(upstar)
        self.lua.execute(b'''
          hero.m_CharactorDatas=heroes;hero.m_TeamData={};hero.m_QuickStar_MaxStarLevel=4
          hero.IsHeroActiveLock=function(_,id)return heroes[id].bLocked==1 end
          hero.GetUpStarWhiteList=function()return {}end
          hero.GetHeroExpToMaxLevel=function(_,id)return expCosts[id]end
          mtEquipData=function()return {GetEquipsByHeroId=function()return nil end}end
          mtArtifactData=function()return {GetAfInfByHeroUid=function()return nil end}end
          mtBackBattleData=function()return {IsHeroInFightBackBattle=function()return false end}end
          CData_UpStar={GetValue_ByID=function(_,star)
            local r=starConfig[star];r.GetError=function()return false end;return r end}
          log={error=error,warn=error}
          generated=hero:GetQuickUpStarList(false,2)
          assert(#generated[2]==3)
          local used={}
          for _,row in ipairs(generated[2])do
            assert(not used[row.iHeroId]);used[row.iHeroId]=true
            assert(row.expCost==7050 and #row.dogs==2)
            for _,id in ipairs(row.dogs)do assert(not used[id]);used[id]=true end
          end
        ''')

    def test_native_result_callback_finishes_and_refreshes_the_open_batch_panel(self):
        self.lua.execute(b'''
          form.m_vCurUpStar={{iHeroId=1,state=0,expCost=0}}
          form.m_vSelectItem={[1]=1};form.m_starTabDirty={};form.m_vCanUpStarNum={}
          form.m_UpStarList_InfinityGrid={GetItem=noop,ReBind=noop,
            ReBindAll=function()rebound=true end}
          form._RefreshUpStarDataDirty=noop;form._UpdateTabContent=noop
          form.SetBlockUI=function(_,blocked)lastBlocked=blocked end
          form.SetTimer=function(self,name,delay,callback)if callback then callback()end end
          WwiseMusicPlayer={LoadBankAsyn=noop}
          form:_OnQuickUpStarBatchSuccess({1},0)
          assert(form.m_vCurUpStar[1].state==QuickUpStarStatus.MaxStar)
          assert(lastBlocked==false and rebound==true)
        ''')

    def test_level_one_hero_and_spirit_materials_upgrade_together(self):
        h, dogs = self.seed(items=2)
        _, response, _ = self.call([self.row(h, dogs, count=2)])
        self.assertEqual([h['iHeroId']], response[0])
        self.assertEqual((3, 20), (h['iStarLevel'], h['iLevel']))
        self.assertEqual(0, G.item_count(12001))
        self.assertEqual(992950, G.item_count(5))

    def test_max_level_does_not_spend_experience_again(self):
        h, dogs = self.seed(level=20)
        _, response, _ = self.call([self.row(h, dogs)])
        self.assertEqual([h['iHeroId']], response[0])
        self.assertEqual(1000000, G.item_count(5))

    def test_insufficient_resources_do_not_partially_level_or_consume_food(self):
        for kind, value in (('coin', 999), ('exp', 7049)):
            h, dogs = self.seed()
            if kind == 'coin':
                self.player['currency']['coin'] = value
            else:
                self.player['currency']['coin'] = 1000000
                self.player['items']['5'] = value
            before = copy.deepcopy(self.player)
            _, response, _ = self.call([self.row(h, dogs)])
            self.assertEqual(1, response[1])
            self.assertEqual(before, self.player)

    def test_invalid_or_repeated_food_and_wrong_level_are_rejected_without_cost(self):
        h, dogs = self.seed()
        cases = [self.row(h, [dogs[0], dogs[0]]), self.row(h, [h['iHeroId'], dogs[0]]),
                 self.row(h, [dogs[0], 999999999]), self.row(h, dogs, level=60)]
        for row in cases:
            before = copy.deepcopy(self.player)
            _, response, _ = self.call([row])
            self.assertEqual(1, response[1])
            self.assertEqual(before, self.player)

    def test_locked_or_wrong_star_food_is_not_consumed(self):
        h, dogs = self.seed()
        for attrs in ({'bLocked': 1}, {'bLocked': 0, 'iStarLevel': 3}):
            G.hero(dogs[0]).update(attrs)
            before = copy.deepcopy(self.player)
            _, response, _ = self.call([self.row(h, dogs)])
            self.assertEqual(1, response[1])
            self.assertEqual(before, self.player)

    def test_retrying_same_request_cannot_charge_twice(self):
        h, dogs = self.seed()
        row = self.row(h, dogs)
        self.call([row])
        before = copy.deepcopy(self.player)
        _, response, _ = self.call([row])
        self.assertEqual(1, response[1])
        self.assertEqual(before, self.player)

    def test_commit_failure_rolls_back_experience_and_hero_state(self):
        h, dogs = self.seed()
        before = copy.deepcopy(self.player)
        with patch.object(Growth, 'star_up', return_value={'ok': False, 'reason': 'injected'}):
            _, response, _ = self.call([self.row(h, dogs)])
        self.assertEqual(1, response[1])
        self.assertEqual(before, self.player)

    def test_partial_batch_returns_only_success_and_preserves_failed_target(self):
        h, dogs = self.seed()
        second, food = self.seed()
        G.hero(food[0])['bLocked'] = 1
        original = copy.deepcopy(second)
        _, response, _ = self.call([self.row(h, dogs), self.row(second, food)])
        self.assertEqual([h['iHeroId']], response[0])
        self.assertEqual(original, G.hero(second['iHeroId']))
        self.assertEqual(999000, G.currency()['coin'])
        self.assertEqual(992950, G.item_count(5))

    def test_startup_embeds_patch_and_native_batch_assets_exist(self):
        import stage366
        source = stage366.patch_with_shop_state().encode('utf8')
        self.assertIn(self.patch.strip(), source)
        self.assertFalse(isinstance(self.lua.eval(b'load')(source), tuple))
        for name in ('Form_QuickUpStarPro', 'Atlas_QuickUpStar'):
            self.assertTrue((ROOT / ('Watcher of Realms_Data/StreamingAssets/UI/'+name+'.unity3d')).is_file())


if __name__ == '__main__':
    unittest.main()
