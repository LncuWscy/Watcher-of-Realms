"""Arena regressions using in-memory player data, never the real save."""
import copy
import os
import unittest
from datetime import datetime
from unittest.mock import patch

import basic_pvp as arena
import battle_attr
import gamedata
import proto2
import state as save_state
import questengine
import skin_sale
from sdp import parse_struct, T_VEC, T_MAP


def body_fields(body):
    return parse_struct(body)[0][0].value


def field(fields, tag):
    return next(x for x in fields if x.tag == tag)


class ArenaTests(unittest.TestCase):
    def setUp(self):
        self.player = {"items": {}, "currency": {}, "stages": {},
                       "team": [1, [[100001, 1, 0]]]}
        self.heroes = [{"iHeroId": 100001 + i, "iBaseId": 2015 + i,
                        "iLevel": 20, "iStarLevel": 3, "iPower": 1000}
                       for i in range(5)]
        self.player["heroes"] = self.heroes
        patches = (
            patch.object(gamedata, "doc", return_value=self.player),
            patch.object(gamedata, "heroes", return_value=self.heroes),
            patch.object(gamedata, "team", return_value=(1, [[100001, 1, 0]])),
            patch.object(gamedata, "flush"),
            patch.object(gamedata, "add_item"),
            patch.object(save_state, "get", return_value={"name": "Test", "level": 24}),
            patch.object(gamedata, "currency", return_value=self.player["currency"]),
            patch.object(gamedata, "energy_recover_time", return_value=0),
            patch.object(gamedata, "stage_score", return_value=1),
            patch.object(skin_sale, "current", return_value={"source_id": 2601001}),
            patch.dict(os.environ, {"WOR_ROLE_UID": "10001", "WOR_ZONE_ID": "60059"}),
        )
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def test_starter_and_old_unplayed_score(self):
        self.assertEqual(arena.state()["score"], 900)
        self.assertEqual(arena.rank_id_for_score(900), 1)
        self.player["basicPvp"] = {"score": 1000}
        self.assertEqual(arena.state()["score"], 900)

    def test_migration_preserves_earned_points(self):
        self.player["basicPvp"] = {"score": 1000, "completedFights": 3}
        self.assertEqual(arena.state()["score"], 1000)

    def test_rank_boundaries(self):
        for score, rank in ((909, 1), (910, 2), (960, 4), (1000, 5), (2100, 14)):
            self.assertEqual(arena.rank_id_for_score(score), rank)

    def test_month_and_daily_rotation_at_year_boundary(self):
        before = datetime(2026, 12, 31, 23, 59, tzinfo=arena.SHANGHAI).timestamp()
        after = before + 60
        self.assertEqual(arena.season_key(before), 202612)
        self.assertEqual(arena.season_key(after), 202701)
        self.assertEqual(arena.mode_index(after), (arena.mode_index(before) + 1) % 3)

    def test_ordinary_player_push_does_not_start_settlement(self):
        fields = body_fields(arena.push_player())
        self.assertFalse(any(x.tag == 9 and x.value for x in fields))

    def test_win_pushes_unlock_result_and_typed_report(self):
        report = arena.finish(6001133, 3)
        own, enemy = report["vPlayerData"]
        self.assertEqual((own["iScore"], own["iRank"], enemy["iRank"]), (910, 1, 2))
        self.assertEqual(own["stRole"]["iUid"], 10001)
        self.assertEqual(own["vHeroData"][0]["iBaseId"], 2015)
        self.assertEqual(arena.state()["challengeNum"], 4)
        gamedata.add_item.assert_called_once_with(15, 80)
        self.player["items"]["15"] = 80
        pushes = arena.pushes(10605, {"arena_player": True, "arena_attack_result": True,
                                    "arena_report": report, "arena_reward": report["rewards"]})
        by_op = {op: body for op, body, _ in pushes}
        self.assertEqual(pushes[-1][0], 20145)
        self.assertEqual(field(body_fields(by_op[20147]), 9).value, 1)
        item = body_fields(by_op[20055])
        self.assertEqual((field(item, 0).value, field(item, 1).value), (15, 80))
        reward = field(body_fields(by_op[20218]), 0).value[1][0].value
        self.assertEqual((field(reward, 0).value, field(reward, 1).value), (15, 80))
        report_fields = field(body_fields(by_op[20145]), 0).value
        players = field(report_fields, 0)
        self.assertEqual(players.typ, T_VEC)
        rows = players.value[1]
        self.assertEqual(len(rows), 2)
        self.assertEqual(field(rows[0].value, 5).value, 1)
        self.assertEqual(field(rows[0].value, 4).value, 10)
        self.assertEqual(field(rows[0].value, 7).typ, T_VEC)
        # Reports remain encodable after a save/reload JSON round trip.
        import json
        loaded = json.loads(json.dumps(self.player))
        proto2.enc_wrap(21708, {"vReportData": loaded["basicPvp"]["reports"]})

    def test_loss_sends_ordinary_coins_but_no_peak_coins(self):
        report = arena.finish(6001133, 0)
        self.assertEqual(report["vPlayerData"][0]["iRank"], 2)
        self.assertEqual(arena.state()["score"], 900)
        gamedata.add_item.assert_called_once_with(15, 20)
        raw = proto2.enc_wrap(20145, {"stReportData": report})
        players = field(field(body_fields(raw), 0).value, 0).value[1]
        self.assertEqual(field(players[0].value, 4).value, 0)

    def test_ticket_balance_uses_item_14_even_at_zero(self):
        arena.state()["challengeNum"] = 0
        pushes = arena.pushes(21711, {"arena_player": True})
        ticket = next(body for op, body, _ in pushes if op == 20148)
        fields = body_fields(ticket)
        self.assertEqual(field(fields, 0).value, 14)
        self.assertEqual(field(fields, 1).value, 0)

    def test_ticket_purchase_debits_diamonds(self):
        with patch.object(gamedata, "spend_item", return_value=True) as spend:
            ctx = {"cs": proto2.enc_wrap(21717, {"iBuyNum": 2})}
            arena.h_buy_ticket(ctx)
            spend.assert_called_once_with(4, 20)
            self.assertEqual(arena.state()["challengeNum"], 7)

    def test_defence_keys_and_bot_result(self):
        with patch.object(gamedata, "hero_fights", return_value=copy.deepcopy(self.heroes[:1])):
            body, _ = arena.h_defence({})
        teams = field(body_fields(body), 0)
        self.assertEqual(teams.typ, T_MAP)
        self.assertEqual(teams.value[0], 3)
        for bot in arena.opponents():
            row = proto2.enc_struct("BasicPvpPlayerData", bot)
            self.assertEqual(field(parse_struct(row)[0], 9).value, 0)

    def test_robot_lobby_and_battle_team_scale_with_player_rank(self):
        s = arena.state()
        s["score"] = 900
        low = arena.opponents()
        s["selectedOpponent"] = arena.ROBOT_UID_BASE + 4
        low_map = arena.opponent_map()
        low_fights = low_map[s["selectedOpponent"]]

        s["score"] = 2100
        high = arena.opponents()
        high_map = arena.opponent_map()
        high_fights = high_map[s["selectedOpponent"]]

        self.assertEqual(len(low), len(high))
        self.assertTrue(all(a["iScore"] <= b["iScore"]
                            for a, b in zip(low, high)))
        self.assertEqual(len(low_fights), 2)
        self.assertEqual(len(high_fights), 5)
        self.assertGreater(sum(h["iPower"] for h in high_fights),
                           sum(h["iPower"] for h in low_fights))
        self.assertGreater(high_fights[0]["mAttr"][battle_attr.B_HP],
                           low_fights[0]["mAttr"][battle_attr.B_HP])
        self.assertEqual(high_fights[0]["iStarLevel"], 6)
        self.assertGreater(high_fights[0]["iLevel"], low_fights[0]["iLevel"])

        encoded = proto2.enc_wrap(10604, {"stInfo": {
            "mOpponentHeroFight": high_map}})
        self.assertTrue(encoded)

    def test_arena_win_tasks_count_wins_not_losses(self):
        arena.finish(6001133, 3, 123)
        arena.finish(6001133, 0, 124)
        for qid, target in ((2400005, 5), (2400008, 10)):
            condition = questengine.eval_conds(qid)[0]
            self.assertEqual((condition["cur"], condition["target"]), (1, target))
        self.assertEqual(questengine.counter("arena_result", [2], "p"), 1)
        self.assertEqual(questengine.eval_conds(90227)[0]["cur"], 1)

    def test_repeated_finish_does_not_double_reward_or_task_progress(self):
        first = arena.finish(6001133, 3, 123)
        second = arena.finish(6001133, 3, 123)
        self.assertEqual(first, second)
        self.assertEqual(arena.state()["score"], 910)
        self.assertEqual(arena.state()["challengeNum"], 4)
        self.assertEqual(questengine.counter("arena_result", [1], "p"), 1)
        gamedata.add_item.assert_called_once_with(15, 80)

    def test_legacy_reward_and_task_repair_runs_once(self):
        s = arena.state()
        s.update(score=930, completedFights=3)
        self.assertEqual(arena.repair_legacy_progress(), [(15, 240)])
        self.assertEqual(arena.repair_legacy_progress(), [])
        gamedata.add_item.assert_called_once_with(15, 240)
        self.assertEqual(questengine.counter("arena_result", [1], "p"), 3)
        # An unknown battle timestamp must not invent wins in today's tasks.
        self.assertEqual(questengine.counter("arena_result", [1], "d"), 0)

    def test_saved_replay_keeps_heroes_lord_and_shares_same_rule(self):
        record = {"fight_uid": 123, "hero_ids": [100001],
                  "fight_heroes": [[100001, 1, 1]],
                  "frame_infos": [{"iIdx": 100, "iCmd": 1, "vParams": [5, 6], "iUid": 100001}],
                  "updated_at": 1}
        self.assertTrue(arena.save_replay(6001233, record))
        self.assertEqual(arena.replay_record(6001133)["fight_uid"], 123)
        self.assertEqual(self.player["teams"]["6001533"], [[100001, 1, 1]])
        self.assertEqual(arena.replay_record(6001131), {})
        self.assertFalse(arena.save_replay(6001133, dict(record, frame_infos=[])))
        self.assertEqual(arena.replay_record(6001133)["frame_infos"], record["frame_infos"])

    def test_stage_rows_use_real_replay_uid_not_sweep_placeholder(self):
        import handlers
        with patch.object(gamedata, "stage_score", return_value=0):
            row = handlers._stage_row(6001133)
            self.assertEqual(row["iAutoChallengeFightUid"]["value"], 0)
            arena.save_replay(6001233, {"fight_uid": 123, "hero_ids": [100001],
                "fight_heroes": [[100001, 1, 1]], "frame_infos": [{"iIdx": 1}]})
            row = handlers._stage_row(6001133)
            self.assertEqual(row["iAutoChallengeFightUid"]["value"], 123)

    def test_arena_stages_are_included_at_login_without_clear_scores(self):
        import handlers
        with patch.object(gamedata, "skip_stage1_enabled", return_value=False), \
                patch.object(handlers, "stage_ids", return_value=[]), \
                patch.object(handlers, "raid_stage_ids", return_value=[]), \
                patch.dict(os.environ, {"WOR_STAGE_EXTRA": "0"}), \
                patch.object(gamedata, "stage_score", return_value=0):
            rows = handlers.stage_rows()
        ids = {r["iStageId"] for r in rows}
        self.assertTrue({6001131, 6001132, 6001133, 6002133} <= ids)

    def test_save_and_reload_replay_rpc_preserves_formation_and_frames(self):
        import handlers
        frames = [{"iIdx": 90, "iCmd": 1, "iUid": 100001, "vParams": [2, 3]}]
        ctx = {"cs": proto2.enc_wrap(10613, {"iStageId": 6001233,
            "iFightUid": 123, "vFrameInfos": frames, "iTeamPower": 1000,
            "iPvpSaveAutoChanllegeType": (1 << 1) | (1 << 2)})}
        with patch.object(gamedata, "team", return_value=(6001233, [[100001, 1, 1]])), \
                patch.object(gamedata, "hero_fights", return_value=copy.deepcopy(self.heroes[:1])):
            handlers.h_stage_save_auto_challenge(ctx)
            self.assertTrue(ctx["arena_auto"])
            self.assertEqual(arena.replay_record(6002133)["fight_uid"], 123)
            # Simulate a JSON save and a new process, then request another tier.
            import json
            self.player.update(json.loads(json.dumps(self.player)))
            body, _ = handlers.h_stage_get_auto_challenge({"cs": proto2.enc_wrap(
                10611, {"iStageId": 6001533})})
        fields = body_fields(body)
        self.assertEqual(field(fields, 3).value, 123)
        self.assertEqual(field(field(fields, 5).value[1][0].value, 2).value, 1)
        self.assertEqual(field(field(fields, 2).value[1][0].value, 0).value, 90)
        self.assertEqual(self.player["teams"]["6001533"], [[100001, 1, 1]])

    def test_arena_replay_uses_the_selected_stage_team(self):
        import handlers
        default_team = [[100001, 1, 0]]
        arena_team = [[100002, 2, 1]]

        def team_for_stage(stage_id=None):
            if stage_id == 6001233:
                return 6001233, arena_team
            return 1, default_team

        selected_contexts = []
        with patch.object(arena, "stage_for_today", return_value=6001233), \
             patch.object(arena, "replay_stages", return_value=[6001233]), \
             patch.object(arena, "select_opponent"), \
             patch.object(arena, "opponent_map", return_value={}), \
             patch.object(gamedata, "team", side_effect=team_for_stage), \
             patch.object(gamedata, "hero_fights", return_value=[{
                 "iHeroId": 100002, "iBaseId": 2016, "iPower": 1000,
                 "iSquadId": 2, "iLordPosition": 1, "mAttr": {},
             }]), \
             patch.object(gamedata, "spend_stage_energy", return_value={
                 "ok": True, "cost": 0, "after": 0,
             }), \
             patch.object(handlers, "_apply_team_battle_context",
                          side_effect=lambda fights, team, uid: (
                              selected_contexts.append(copy.deepcopy(team)) or ({}, {}))), \
             patch("gallery_war.start"), patch("bossbook.start"), \
             patch("best_records.team_snapshot", return_value=[]):
            ctx = {"seq": 998, "cs": proto2.enc_wrap(10603, {
                "iStageId": 6001233, "iTeamId": 1, "iAutoFightSetNum": 1,
            })}
            handlers.h_stage_start(ctx)
            self.assertEqual([arena_team], selected_contexts)
            self.assertEqual(arena_team, ctx["fight"]["team_members"])

            ctx["cs"] = proto2.enc_wrap(10613, {
                "iStageId": 6001233, "iFightUid": 998,
                "vFrameInfos": [{"iIdx": 1, "iCmd": 1000,
                                 "vParams": [1], "iUid": 1}],
            })
            handlers.h_stage_save_auto_challenge(ctx)
            record = arena.replay_record(6001233)
            self.assertEqual([100002], record["hero_ids"])
            self.assertEqual(arena_team, record["fight_heroes"])

    def test_manual_clear_saves_the_exact_selected_team_for_auto_battle(self):
        import handlers
        default_team = [[100001, 1, 0]]
        selected_team = [[100002, 2, 1], [100003, 2, 0]]
        fights = [
            {"iHeroId": hero_id, "iBaseId": hero_id - 100000,
             "iPower": 1000, "mAttr": {}}
            for hero_id in (100002, 100003)
        ]

        def team_by_id(team_id=None):
            if team_id == 2:
                return 2, selected_team
            return 1, default_team

        ctx = {"fight": {
            "stage": 1001002,
            "heroes": [100002, 100003],
            "uid": 123,
            "team_id": 2,
            "team_members": copy.deepcopy(selected_team),
        }}
        with patch.object(gamedata, "team", side_effect=team_by_id), \
                patch.object(gamedata, "hero_fights", return_value=fights), \
                patch.object(handlers, "_frame_infos", return_value=[{"iIdx": 1}]), \
                patch.object(gamedata, "flush"), \
                patch.object(arena, "is_replay_stage", return_value=False):
            saved = handlers._save_finish_auto_challenge(
                ctx, 1001002, 0, {"fight_uid": 123, "frame_infos": [{"iIdx": 1}]})

        record = gamedata.auto_challenge_record(1001002)
        self.assertTrue(saved)
        self.assertEqual(record["team_id"], 2)
        self.assertEqual(record["hero_ids"], [100002, 100003])
        self.assertEqual(record["fight_heroes"], [
            {"iHeroId": 100002, "iSquadId": 2, "iLordPosition": 1},
            {"iHeroId": 100003, "iSquadId": 2, "iLordPosition": 0},
        ])

    def test_finish_rpc_saves_arena_replay_before_returning(self):
        import handlers
        ctx = {"cs": proto2.enc_wrap(10605, {"stCS": {"iStageId": 6001133,
            "iScore": 3, "iFightUid": 123,
            "vFrameInfos": [{"iIdx": 90, "iCmd": 1, "iUid": 100001}]}}),
            "fight": {"stage": 6001133, "uid": 123, "heroes": [100001]}}
        with patch.object(gamedata, "hero_fights", return_value=copy.deepcopy(self.heroes[:1])):
            handlers.h_stage_finish(ctx)
        self.assertTrue(ctx["arena_auto"])
        self.assertEqual(ctx["arena_reward"], [(15, 80)])
        self.assertEqual(arena.replay_record(6001133)["fight_uid"], 123)

    def test_legacy_skin_event_progress_uses_dated_reports(self):
        s = arena.state()
        today = skin_sale.day()
        campaign = {'begin_day':today,'end_day':today+1,'counters':{}}
        self.player.setdefault('skin_sale', {})['native_campaign'] = campaign
        s.update(score=910, completedFights=1,
                 reports=[{"iTime": int(arena.time.time()), "vPlayerData": [
                     {"bAttack": 1, "iRank": 1}]}])
        arena.repair_legacy_progress()
        self.assertEqual(campaign["counters"]["arena_win"], 1)
        self.assertEqual(questengine.counter('arena_result', [1], 'p'), 1)

    def test_ordinary_reward_scales_with_trophies_and_caps(self):
        for points, coins in ((900, 80), (929, 80), (930, 82), (960, 84),
                              (1500, 120), (1950, 150), (2100, 160), (9999, 160)):
            self.assertEqual(arena.battle_rewards(points)[0], (15, coins))
            self.assertEqual(arena.battle_rewards(points, False), [(15, coins // 4)])

    def test_peak_reward_only_for_wins_in_eligible_tiers(self):
        for points, peak in ((900, 0), (1739, 0), (1740, 5), (1949, 5),
                             (1950, 12), (2099, 12), (2100, 40)):
            self.assertEqual(dict(arena.battle_rewards(points)).get(52, 0), peak)
            self.assertNotIn(52, dict(arena.battle_rewards(points, False)))
            self.assertNotIn(52, dict(arena.battle_rewards(points, True, defence=True)))

    def test_reward_uses_prebattle_rank_not_newly_promoted_rank(self):
        arena.state()["score"] = 1730
        report = arena.finish(6001433, 3, 123)
        self.assertEqual(arena.state()["score"], 1740)
        self.assertNotIn(52, dict(report["rewards"]))

    def test_v2_repair_subtracts_coins_already_credited_by_v1(self):
        arena.state().update(score=940, completedFights=4, battleRewardsV1=True)
        self.assertEqual(arena.repair_legacy_progress(), [(15, 310)])
        self.assertEqual(arena.repair_legacy_progress(), [])

    def test_defence_success_is_claimed_once_and_does_not_advance_attack_tasks(self):
        arena.state()["reports"] = [{"fight_uid": 123, "vPlayerData": [
            {"stRole": {"iUid": 10001}, "bAttack": 0, "iRank": 1, "iScore": 1950}]}]
        body, _ = arena.h_passive({})
        self.assertTrue(body_fields(body))
        arena.h_passive({})
        gamedata.add_item.assert_called_once_with(15, 150)
        self.assertEqual(questengine.counter("arena_result", [1], "p"), 0)

    def test_native_arena_shop_products_are_buyable_and_debit_real_coins(self):
        import shop_sys
        import builders
        with patch.object(skin_sale, "products", return_value=[]), \
                patch.object(skin_sale, "catalog_token", return_value=("test",)), \
                patch.object(shop_sys.shop_official, "catalog", return_value=[]):
            catalog = shop_sys.catalog(force=True)
            product = next(p for p in catalog if p["productId"] == 2001006)
            self.assertEqual(product["prices"], [(15, 12, 0)])
            self.player["items"]["15"] = 100
            def add_item(iid, num):
                items = self.player["items"]
                items[str(iid)] = items.get(str(iid), 0) + num
                return items[str(iid)]
            with patch.object(gamedata, "add_item", side_effect=add_item), \
                    patch.object(shop_sys, "catalog", return_value=catalog):
                result = shop_sys.buy(2001006)
            self.assertTrue(result["ok"], result)
            self.assertEqual(self.player["items"]["15"], 88)
            self.assertEqual(self.player["items"]["18"], 20)
            ops = [op for op, _, _ in builders.reward_pushes([(15, -12), (18, 20)])]
            self.assertEqual(ops, [20055, 20055])


if __name__ == "__main__":
    unittest.main()
