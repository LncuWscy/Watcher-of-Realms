"""Native main-road selection and real server prerequisite/claim regressions."""
import copy
import re
import unittest
from unittest.mock import patch

from lupa.lua53 import LuaRuntime
from verify_equip_dungeon_client import ROOT, standard_chunk
from verify_lottery_hero_bag_client import function_chunk
import gamedata as G
import questcfg
import questengine as Q
import quest_handlers as H


def native_modules():
    raw = (ROOT / 'Watcher of Realms_Data/StreamingAssets/lua/logic.bin').read_bytes()
    raw = raw.translate(bytes(i ^ 42 for i in range(256)))
    offsets = [m.start() for m in re.finditer(rb'\x1bLua\x53', raw)] + [len(raw)]
    result = {}
    for start, end in zip(offsets, offsets[1:]):
        match = re.search(rb'/([^/]+)\.lua', raw[start+30:start+500])
        if match and match[1] in (b'QuestData', b'DestinyMainView'):
            result[match[1]] = standard_chunk(raw[start:end])
    return result


class DestinySelectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.modules = native_modules()

    def setUp(self):
        player = G._defaults()
        player.update(heroes=[], items={}, equips=[], artifacts=[], stages={},
                      tutorial_mode=False, skip_stage1=False)
        for p in (patch.object(G, '_D', player), patch.object(G, 'flush'),
                  patch.object(Q, 'player_level', return_value=60)):
            p.start()
            self.addCleanup(p.stop)
        self.player = player
        st = Q.tick()
        claimed = [questcfg.destiny_milestone(g) for g in (1001, 1002, 1003, 1004)]
        claimed += [61570, 61477, 61608, 61479, 61480, 61481, 61482]
        for qid in claimed:
            st['st'][str(qid)] = {'cl': 1, 'period': 'p', 'ts': 1}
        G.set_stage_score(1004012, 3)
        for bid in (2001, 2358, 2320, 2015):
            G.add_hero(bid)['iLevel'] = 60
        self.lua = LuaRuntime(encoding=None, unpack_returned_tuples=True)
        self.lua.execute(b'''
          function noop()end
          RewardState={Not=1,Can=2,Got=3};QuestTyupe={DestinyRoad=6}
          table.MergeTables=noop
          data={GetQuestListByType=function()return quests end,
            GetQuestRewardByID=function()return {}end,
            GetAllDestinyRoadQuest=function()
              local out={};for i,q in ipairs(quests)do out[i]=q.m_Config end;return out end}
          mtQuestData=function()return data end
          view={};require=function(name)
            assert(name=='UI/View/Destiny/DestinyMainView');return view end
          function selectionProbe(list)
            local target={m_View={m_DestinyMain={SetActive=noop}},
              _RefreshCurrentQuest=function(self)
                chosen=self.m_Quest;chosenIndex=self.m_QuestIndex
                error('selection-reached')
              end}
            local ok,why=pcall(view._Refresh,target,list)
            assert(not ok and tostring(why):find('selection%-reached'),why)
            return chosen.m_Config.m_ID
          end
        ''')
        helper = self.lua.eval(b'load')(function_chunk(self.modules[b'DestinyMainView'], 4))
        self.lua.globals().isMilestone = helper
        for table, name, module, line in ((b'view', b'_Refresh', b'DestinyMainView', 112),
                (b'data', b'GetCurrentDestinyQuest', b'QuestData', 1978)):
            fn = self.lua.eval(b'load')(function_chunk(self.modules[module], line))
            self.lua.globals()[table][name] = fn
            self.lua.globals().fn = fn
            self.lua.execute(b'debug.setupvalue(fn,2,isMilestone)')
        self.patch = (ROOT / '_tools/destiny_quest_selection_patch.lua').read_bytes()
        self.refresh_rows()

    def refresh_rows(self):
        rows = []
        for qid in questcfg.quests_in_group(6, 1005):
            cfg = questcfg.quest(qid)
            cid = questcfg.conds(qid)[0]['cid']
            conf = {b'm_ID': qid, b'm_QuestGroup': 1005, b'm_QuestOrder': cfg['m_QuestOrder'],
                    b'm_QuestComplete': self.lua.table_from({0: self.lua.table_from({0: cid})})}
            rows.append(self.lua.table_from({b'm_Config': self.lua.table_from(conf),
                b'm_State': H._state_of(Q.status(qid))}))
        self.lua.globals().quests = self.lua.table_from(rows)

    def run_lua(self, code):
        return self.lua.execute(code.encode())

    def test_original_ui_reproduces_locked_61559_while_hero_condition_is_satisfied(self):
        self.assertTrue(Q.is_done(61559))
        self.assertEqual(Q.ST_LOCKED, Q.status(61559)['state'])
        self.assertEqual(Q.ST_DONE, Q.status(62007)['state'])
        self.assertEqual(61559, self.run_lua('return selectionProbe(quests)'))
        self.assertEqual(61559, self.run_lua('return data:GetCurrentDestinyQuest().m_Config.m_ID'))

    def test_patched_native_page_and_hud_show_the_actual_claimable_prerequisite(self):
        before = copy.deepcopy(self.player)
        self.lua.execute(self.patch)
        self.assertEqual(62007, self.run_lua('return selectionProbe(quests)'))
        self.assertEqual(62007, self.run_lua('return data:GetCurrentDestinyQuest().m_Config.m_ID'))
        self.assertEqual(before, self.player)

    def test_normal_claims_unblock_each_prerequisite_then_show_3_of_3(self):
        self.lua.execute(self.patch)
        self.assertTrue(Q.claim(62007)[0])
        self.refresh_rows()
        self.assertEqual(62008, self.run_lua('return selectionProbe(quests)'))
        condition = questcfg.conds(62008)[0]
        Q.track('stage_clear_id', 2, stage_id=condition['filter'][0])
        self.assertTrue(Q.claim(62008)[0])
        self.refresh_rows()
        self.assertEqual(62009, self.run_lua('return selectionProbe(quests)'))
        self.assertTrue(Q.claim(62009)[0])
        self.refresh_rows()
        self.assertEqual(61559, self.run_lua('return selectionProbe(quests)'))
        status = Q.status(61559)
        self.assertEqual(Q.ST_DONE, status['state'])
        self.assertEqual([3], status['steps'])
        before = G.item_count(5)
        self.assertTrue(Q.claim(61559)[0])
        self.assertEqual(before + 10000, G.item_count(5))
        self.assertFalse(Q.claim(61559)[0])
        self.assertEqual(before + 10000, G.item_count(5))

    def test_locked_reward_cannot_be_claimed_or_force_completed(self):
        before = copy.deepcopy(self.player)
        ok, reason, rewards = Q.claim(61559)
        self.assertFalse(ok)
        self.assertEqual('locked', reason)
        self.assertEqual([], rewards)
        self.assertEqual(before, self.player)

    def test_doing_prerequisite_is_selectable_even_when_not_done(self):
        self.player['stages'].clear()
        self.refresh_rows()
        self.lua.execute(self.patch)
        self.assertEqual(Q.ST_DOING, Q.status(62007)['state'])
        self.assertEqual(62007, self.run_lua('return selectionProbe(quests)'))

    def test_all_rows_claimed_counts_order_and_object_identity_are_preserved(self):
        self.lua.execute(self.patch)
        self.run_lua('''
          local ordered=__WOR_DESTINY_QUEST_SELECTION.ordered(quests)
          assert(#ordered==#quests)
          local ids={};for i,q in ipairs(quests)do ids[q]=true end
          for _,q in ipairs(ordered)do assert(ids[q]);ids[q]=nil end
          assert(next(ids)==nil)
          assert(quests[8].m_Config.m_ID==61559)
          assert(quests[8].m_State==-1)
        ''')

    def test_existing_unlocked_hud_and_milestone_selection_are_unchanged(self):
        self.run_lua('''
          data.GetCurrentDestinyQuest=function()return quests[1]end
        ''')
        self.lua.execute(self.patch)
        self.run_lua('assert(data:GetCurrentDestinyQuest()==quests[1])')

    def test_no_unlocked_candidate_keeps_original_selection_and_install_is_idempotent(self):
        self.lua.execute(self.patch)
        self.run_lua('patched=view._Refresh;hud=data.GetCurrentDestinyQuest')
        self.lua.execute(self.patch)
        self.run_lua('''
          assert(patched==view._Refresh and hud==data.GetCurrentDestinyQuest)
          for _,q in ipairs(quests)do q.m_State=-1 end
          assert(data:GetCurrentDestinyQuest().m_Config.m_ID==61570)
        ''')

    def test_full_startup_contains_patch_and_compiles(self):
        import stage366
        source = stage366.patch_with_shop_state().encode('utf8')
        self.assertIn(self.patch.strip(), source)
        loaded = self.lua.eval(b'load')(source)
        self.assertFalse(isinstance(loaded, tuple), loaded)


if __name__ == '__main__':
    unittest.main()
