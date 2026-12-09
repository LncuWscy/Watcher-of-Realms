"""Self-select roster, locked historical choice, draw safety and client art."""
import copy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from _portroot import ROOT as _ROOT
from lupa.lua53 import LuaRuntime
import actserv as A
import gacha as C
import gamedata as G
import state

ROOT = Path(_ROOT)


class GotChooseTests(unittest.TestCase):
    def setUp(self):
        self.player = G._defaults()
        for item in (patch.object(G, '_D', self.player), patch.object(G, 'flush'),
                     patch.object(state, '_data', state._defaults()),
                     patch.object(state, '_loaded', True), patch.object(state, '_dirty', False)):
            item.start()
            self.addCleanup(item.stop)
        self.pool = C.pool(29882)
        self.choices = C.choose_hero_ids(self.pool)

    def test_fixed_and_rotation_rosters_filter_to_real_pool_five_star_heroes(self):
        events = json.loads((ROOT/'WOR_Offline/server/gacha_events.json').read_text('utf8'))
        rows = [r for r in events['limited_pools'] if r['pool_id'] == 29882]
        rows += [r for r in events['rotation']['groups']['blue'] if r['pool_id'] == 29882]
        self.assertEqual(len(rows), 2)
        self.assertEqual(len(self.choices), 72)
        have = {h[1] for h in self.pool['heroes'] if h[2] == 5}
        for row in rows:
            self.assertFalse(row['choose_all_five_star'])
            self.assertEqual(len(row['choose_hero_ids']), 79)
            self.assertEqual([bid for bid in row['choose_hero_ids'] if bid in have], self.choices)
        self.assertTrue(set(self.choices) <= have)

    def test_before_draw_select_change_and_clear_remain_allowed(self):
        a, b = self.choices[:2]
        self.assertEqual(C.set_chosen_up(29882, a), (True, a, a))
        self.assertEqual(C.set_chosen_up(29882, b+18000), (True, b+18000, b))
        self.assertEqual(C.set_chosen_up(29882, 0), (True, 0, 0))
        self.assertEqual(C.chosen_up_base_id(self.pool), 0)

    def test_after_draw_choice_is_locked_but_same_acknowledgement_is_idempotent(self):
        a, b = self.choices[:2]
        C.set_chosen_up(29882, a)
        C.pool_state(29882)['num'] = 1
        self.assertFalse(C.set_chosen_up(29882, b)[0])
        self.assertFalse(C.set_chosen_up(29882, 0)[0])
        self.assertTrue(C.set_chosen_up(29882, a+18000)[0])
        self.assertEqual(C.chosen_up_base_id(self.pool), a)

    def test_no_selection_draw_does_not_charge_or_advance_counters(self):
        G.add_item(8, 20)
        C.pool_state(29882)
        before = copy.deepcopy(self.player)
        result = C.draw(29882, 10, strict_pay=True, used_items=[(8, 10)])
        self.assertFalse(result['ok'])
        self.assertEqual(result['count'], 0)
        self.assertEqual(G.item_count(8), 20)
        self.assertEqual(self.player, before)

    def test_legacy_drawn_choice_kept_and_resource_added_without_reenabling_selection(self):
        legacy = next(h[1] for h in self.pool['heroes'] if h[2] == 5 and h[1] not in self.choices)
        C.pool_state(29882).update(num=37, up=legacy+18000, upBaseId=legacy)
        self.assertEqual(C.chosen_up_base_id(self.pool), legacy)
        self.assertNotIn(legacy, C.choose_hero_ids(self.pool))
        mapping = A._choose_hero_resource(self.pool, self.choices)
        pairs = dict(part.split(',', 1) for part in mapping.split(';'))
        self.assertIn(str(legacy), pairs)
        self.assertEqual(len(pairs), len(self.choices)+1)
        self.assertFalse(C.set_chosen_up(29882, self.choices[0])[0])

    def test_legacy_item_id_without_base_id_survives_json_reload(self):
        legacy = next(h[1] for h in self.pool['heroes'] if h[2] == 5 and h[1] not in self.choices)
        C.pool_state(29882).update(num=37, up=legacy+18000)
        restored = json.loads(json.dumps(self.player))
        with patch.object(G, '_D', restored):
            self.assertEqual(C.chosen_up_base_id(self.pool), legacy)
            self.assertEqual(C.chosen_up_item_id(self.pool), legacy+18000)
            self.assertEqual(C.pool_state(29882)['num'], 37)

    def test_selected_draw_and_other_pools_keep_existing_rules(self):
        self.assertTrue(C.set_chosen_up(29882, self.choices[0])[0])
        result = C.draw(29882, 1, free=True)
        self.assertTrue(result['ok'])
        self.assertEqual(len(result['got']), 1)
        self.assertEqual(C.pool_state(29882)['num'], 1)
        self.assertFalse(C.set_chosen_up(29882, self.choices[1])[0])
        other = C.pool(20109)
        a, b = C.choose_hero_ids(other)[:2]
        C.set_chosen_up(20109, a)
        C.pool_state(20109)['num'] = 2
        self.assertTrue(C.set_chosen_up(20109, b)[0])

    def lua(self):
        lua = LuaRuntime(unpack_returned_tuples=True)
        lua.execute('''
          used=0;selected=0;calls=0;hidden=0
          function noop() calls=calls+1;return 7 end
          faction={_RefreshSelectHero=noop,_RefreshHeroShow=noop,
            OnGOTSelectClicked=noop,OnBtnSeclectHeroClicked=noop,OnBtnRefreshClicked=noop}
          choose={_OnBtnConfirmClicked=noop}
          function require(name) if name=='UI/Lottery/Form_ChooseHero' then return choose end return faction end
          function mtPlayerData()return{GetLotterUseNum=function()return used end}end
          function mtActivityData()return{GetSelectHeroId=function()return selected end}end
          function mtHeroData()return{GetHeroSkinID=function(_,id)return id*100 end}end
          CData_Skin={GetValue_BySkinId=function()return{GetError=function()return false end,m_HeroHead='head'}end}
          function go()return{SetActive=function(self,v)self.active=v end}end
          parent=go();image={transform={parent={gameObject=parent}},
            SetAtlasSprite=function(self,atlas,name)self.atlas=atlas;self.sprite=name end}
          view={m_LotteryCfg={m_ID=29882},m_GOTSelect=go(),m_BtnSeclectHero=go(),
            m_BtnRefresh=go(),m_starSalling=go(),m_HeroHead=go(),m_Image_herohead_Image=image}
        ''')
        text = (ROOT/'_tools/lottery_metadata_patch.lua').read_text('utf8')
        chunk = 'do\n  local previous=rawget' + text.rsplit('do\n  local previous=rawget', 1)[1]
        lua.execute(chunk)
        self.assertTrue(lua.eval('__WOR_GOT_CHOOSE_FIX.installed'), lua.eval('__WOR_GOT_CHOOSE_FIX.error'))
        return lua

    def test_client_selection_and_locked_portrait_refresh(self):
        lua = self.lua()
        lua.execute('__WOR_GOT_CHOOSE_FIX.refresh(view)')
        self.assertTrue(lua.eval('view.m_GOTSelect.active and not view.m_HeroHead.active'))
        lua.execute('selected=2338;__WOR_GOT_CHOOSE_FIX.refresh(view)')
        self.assertTrue(lua.eval('view.m_BtnRefresh.active and view.m_HeroHead.active'))
        self.assertTrue(lua.eval('parent.active and image.enabled and image.atlas=="Atlas_HeroCard" and image.sprite=="head"'))
        lua.execute('used=37;__WOR_GOT_CHOOSE_FIX.refresh(view)')
        self.assertFalse(lua.eval('view.m_BtnRefresh.active'))

    def test_client_locked_clicks_block_only_target_pool(self):
        lua = self.lua()
        lua.execute('used=37;selected=2338;calls=0;faction.OnGOTSelectClicked(view);faction.OnBtnRefreshClicked(view)')
        self.assertEqual(lua.eval('calls'), 0)
        lua.execute('view.m_LotteryCfg.m_ID=29881;faction.OnGOTSelectClicked(view)')
        self.assertEqual(lua.eval('calls'), 1)
        lua.execute('choose._OnBtnConfirmClicked({m_LotteryId=29882,Hide=function()hidden=hidden+1 end})')
        self.assertEqual(lua.eval('hidden'), 1)

    def test_client_refresh_keeps_original_return_and_unlocked_click(self):
        lua = self.lua()
        self.assertEqual(lua.eval('faction._RefreshSelectHero(view)'), 7)
        lua.execute('selected=2338;used=0;calls=0;faction.OnBtnRefreshClicked(view)')
        self.assertEqual(lua.eval('calls'), 1)


if __name__ == '__main__':
    unittest.main()
