"""Fresh-save soldier dispatch, wire, reward and persistence regressions. No ports."""
import copy
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
TEMP = tempfile.TemporaryDirectory(prefix='wor_soldier_')
os.environ['WOR_SAVE_PATH'] = str(Path(TEMP.name) / 'save.json')
os.environ['LOCALAPPDATA'] = TEMP.name
os.environ['WOR_FREE_ENTRY'] = '0'
os.environ['WOR_INF_RES'] = '0'
sys.path.insert(0, str(ROOT / 'WOR_Offline/server'))
import gamedata as G
import handlers as H
import proto2 as P
import soldier as S
import soldier_battle as B
import soldier_tower as T
from sdp import parse_struct


def call(op, values=None, ctx=None, error=False):
    ctx = {} if ctx is None else ctx
    ctx['test_seq'] = ctx.get('test_seq', 0) + 1
    body, label = H.dispatch(op, seq=ctx['test_seq'], cs=P.enc_wrap(op, values or {}), ctx=ctx)
    assert body is not None, label
    assert bool(ctx.get('response_code')) == error, (label, ctx.get('response_code'))
    assert parse_struct(body)[1] == len(body), label
    pushes = H.post_push(ctx, op)
    for pid, payload, desc in pushes:
        assert parse_struct(payload)[1] == len(payload), (pid, desc)
    assert not S.pushes(op, ctx), 'soldier pushes leaked into next request'
    return body, pushes, ctx


def main():
    G.doc()['stages'] = {}
    _, pushes, _ctx = call(22529)
    assert 20208 in [x[0] for x in pushes]
    first = copy.deepcopy(S.state())
    call(22529)
    assert S.state() == first
    call(22503, {'iId': 8001})
    hero = G.add_hero(2001)
    call(22505, {'iSoldierId': 8001, 'iHeroId': hero['iHeroId']})
    call(22507, {'iTeamIdx': 1, 'iStageId': 6201001,
                 'vHeroTeam': [{'iHeroId': hero['iHeroId'], 'iPosX': 1, 'iPosY': 2}]})
    call(22509, {'iTeamIdx': 101, 'vSoldierTeam': [8001, 8002]})
    call(22501)
    G.add_item(8, 10)
    _, pushes, _ctx = call(30401, {'uiPoolId': 1, 'uiCount': 10})
    assert 20055 in [x[0] for x in pushes], 'summon cost not pushed'
    assert S.lottery()['num'] == 10
    call(30403)
    call(30403, error=True)
    call(30405)
    print('PASS: barracks, first reward, progression, stationing, teams, paid summons and claim replay')

    for sid, stage in sorted(B.stages().items()):
        previous = int(stage.get('m_PreStageId') or 0)
        if previous:
            G.set_stage_score(previous, 3)
        if int(stage['m_ChapterId']) == 6701:
            G.set_stage_score(6601010, 3)
            S.state().pop('daily', None)  # Each difficulty is tested as a separate day.
        if sid in T._by_stage():
            T.set_max_pass_layer(T._by_stage()[sid]['layer'] - 1)
        fixed = B.fixed_roster(stage)
        selected = list(fixed)[:3] if fixed else [8001, 8002]
        _, _pushes, ctx = call(10603, {'iStageId': sid, 'iTeamId': 101,
                                      'vFightSoldier': selected})
        uid = ctx['fight']['uid']
        values = {'stCS': {'iStageId': sid, 'iScore': 3, 'iFightUid': uid}}
        call(10605, values, ctx)
        assert G.stage_score(sid) > 0, sid
        inventory = copy.deepcopy(G.doc()['items'])
        call(10605, values, ctx, error=True)
        assert G.doc()['items'] == inventory, 'replay paid a second time'
    print('PASS: all %d configured training/GVE/tower stages enter, settle and reject replay' % len(B.stages()))

    saved_soldiers = copy.deepcopy(S.state())
    saved_lottery = copy.deepcopy(S.lottery())
    G.flush()
    assert Path(os.environ['WOR_SAVE_PATH']).is_file()
    G._D = None
    assert S.state() == saved_soldiers
    assert S.lottery() == saved_lottery
    print('PASS: fresh private save reload preserves soldier ownership, stationing, teams, claims and history')
    assert Path(os.environ['WOR_SAVE_PATH']).is_relative_to(Path(TEMP.name))
    print('ALL PASS; only temporary save used, no game/server connection or process control')


if __name__ == '__main__':
    main()
