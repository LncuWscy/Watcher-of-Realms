"""Native campsite and boss book unlock regressions, using an isolated save."""
import copy
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'WOR_Offline/server'))
TEMP = tempfile.TemporaryDirectory(prefix='wor_bossbook_unlock_')
os.environ['WOR_SAVE_PATH'] = str(Path(TEMP.name) / 'save.json')
os.environ['WOR_FUNC_UNLOCK'] = 'progressive'
os.environ.pop('WOR_FUNC_IDS', None)
import func_unlock as F
import gamedata as G
import gallery_bossrush as B
import bossbook as R
import handlers as H
import proto2


def main():
    for stages in ({}, {1008003: 3}, {1108004: 3}, {1008004: 1}):
        before = copy.deepcopy(stages)
        assert (135 in F.progressive_ids(stages)) == (stages.get(1008004, 0) > 0)
        assert stages == before
    assert set(F.progressive_ids({})) == {12, 81, 82, 106, 132}
    assert 10005 not in F.progressive_ids({1006001: 3})
    assert 10005 in F.progressive_ids({1007001: 1})
    print('PASS: exact normal N7-1 / N8-4 gates, no fabricated stage completion')
    G.load()
    G.doc()['stages'] = {}
    for op in range(22601, 22620, 2):
        ctx = {}
        H.dispatch(op, cs=proto2.enc_wrap(op, {}), ctx=ctx)
        assert ctx.get('response_code') == 3249, (op, ctx)
    schedule = R.schedule()
    assert schedule
    start, end = schedule['start'], schedule['end']
    bid = schedule['bosses'][0]
    try:
        R.gate(bid)
        raise AssertionError('Boss book accepted locked N8-4')
    except R.S.GuildError as exc:
        assert exc.code == 3249
    G.doc()['stages']['1008004'] = 1
    for when, issue in ((start-1,schedule['id']-1),(start,schedule['id']),
                        (end-1,schedule['id']),(end,schedule['id']+1)):
        assert R.schedule(now=when)['id']==issue
    assert R.schedule(3)['id'] != schedule['id']
    stage = B.bossrush_base()[bid]['m_BossStage']
    with patch.object(R.us, 'now', return_value=start):
        G.doc()['stages']={}
        for sid in (stage, stage//1000*1000+1):
            ctx = {}
            H.dispatch(10603, cs=proto2.enc_wrap(10603, {'iStageId': sid}), ctx=ctx)
            assert ctx.get('response_code') == 3249, ctx
        before = copy.deepcopy(R.state())
        assert B.on_stage_finish(stage, 99999, {})
        assert R.state() == before
    with patch.object(R.us, 'now', return_value=start):
        G.doc()['stages']['1008004']=1
        before=copy.deepcopy(R.state())
        assert B.on_stage_finish(stage, 12345, {})
        assert R.state()==before
        assert not R.hard_open()
    print('PASS: three-day boundaries, separate hard schedules, no unlock bypass or star-to-points scoring')
    print('ALL PASS; isolated save:', TEMP.name)


if __name__ == '__main__':
    main()
