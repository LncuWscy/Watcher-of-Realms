"""Equipment sweeps and ordinary affix candidates, isolated player save."""
import collections
import copy
import json
import os
import random
from pathlib import Path
from unittest.mock import patch

import verify_guild_contract as G
import equip_cfg as C
import equip_drop as D
import equip_store as S
import equip_sys as E
from sdp import parse_struct


def fields(raw):
    fs, used = parse_struct(raw)
    assert used == len(raw)
    return {f.tag:f.value for f in fs[0].value}


def main():
    expected=[(400011,1,10006),(400011,1,10008),(35170,1,0)]
    assert D._drop_icon_rows('400011 1 10006 400011 1 10008 35170 1 ') == expected
    assert D._drop_icon_rows('400011,1,10006;400011,1,10008;35170,1;') == expected
    assert D._drop_icon_rows('400011 1 10006;400011 1 10008;35170 1;') == expected
    assert D._drop_icon_rows([[400011,1,10006],[400011,1,10008],[35170,1]]) == expected
    assert D._number_rows('710100 1 710200 1 ',2) == [(710100,1),(710200,1)]
    assert D._number_rows('710100,1;710200,1;',2) == [(710100,1),(710200,1)]
    assert D._number_rows('6 2 4 ',3) == [(6,2,4)]
    try:
        D._drop_icon_rows('400011 1')
    except ValueError:
        pass
    else:
        raise AssertionError('malformed rarity reference must not become silent empty rewards')
    assert D.material_rewards_for_stage(4006018) == [(35170,1)]
    assert D.material_rewards_for_stage(5009001) == [(3706,1),(3708,1)]
    assert D.cfg469.stage_rewards(5009001)['common_drop'].count((213,10)) == 1
    print('PASS mixed material/equipment preview rows in native, delimited and structured formats')

    ordinary=set(D._ordinary_drop_ids())
    assert D._suit_drop_ids(710800)==[710801,710802]
    scripted=set(C.equips_by_suit(710800))-{710801,710802}
    assert len(scripted)==14
    assert not scripted.intersection(D._pool_of(400013,()))
    # Explicit reward IDs remain valid, including intentionally fixed gear.
    assert D._pool_of(710821,()) == [710821]
    before=copy.deepcopy(G.gd.doc())
    for sid in D._stage_map():
        if not D.is_equip_stage(sid):
            continue
        for iid,_num,_gid in D._drop_icon_rows(D.drop_group_of(sid).get('m_DropGroupItemIcon')):
            if D.is_equipment_selector(iid):
                assert set(D._pool_of(iid,D.stage_suits(sid))) <= ordinary
        assert D.roll_equipment(sid), sid
    assert G.gd.doc()==before, 'configuration queries must not rewrite existing equipment'
    print('PASS all stage selector pools use official suit members; 14 scripted variants excluded, explicit rewards preserved')

    D._rng.seed(20261109)
    E._rng.seed(20261109)
    combinations=collections.Counter()
    all_offensive=0
    # Three/four ordinary lines may be good by chance, but not because every
    # selected item is a scripted CR/CD/ATK preset.
    for _ in range(2000):
        vices=E.roll_vice(710801,6,0)
        pools=tuple(sorted(pid for pid,_aid,_value in vices))
        combinations[pools]+=1
        if set(pools)=={304,309,310,311}:
            all_offensive+=1
        assert len({aid for _pid,aid,_value in vices})==4
        assert all(pid in dict(E.vice_pool_choices(710801)) for pid,_aid,_value in vices)
    assert len(combinations)>50
    assert all_offensive/2000<0.02, all_offensive
    print('PASS 2000 ordinary affix rolls: combinations=%d, fixed offensive quartet=%d (test sample, not claimed official backend odds)' % (len(combinations),all_offensive))

    G.gd.doc().update(tutorial_mode=False,skip_stage1=True,equips=[],heroes=[])
    G.gd.doc()['currency']['energy']=10000
    G.gd.set_stage_score(4006018,3)
    G.gd.set_stage_score(1002004,3)
    wires=[]
    for index in range(6):
        before_count=len(G.gd.doc()['equips'])
        start_ctx={}
        _raw,_label=G.handlers.dispatch(10603,
            cs=G.proto2.enc_wrap(10603,{'iStageId':4006018,'iFightSceneType':2}),ctx=start_ctx)
        assert start_ctx.get('response_code',0)==0, start_ctx
        G.handlers.post_push(start_ctx,10603)
        finish_ctx={}
        raw,label=G.handlers.dispatch(10605,cs=G.proto2.enc_wrap(10605,{
            'stCS':{'iStageId':4006018,'iScore':3},'iFightSceneType':2}),ctx=finish_ctx)
        assert finish_ctx.get('response_code',0)==0, (label,finish_ctx)
        outer=fields(raw)
        assert outer[2]==2
        inner={f.tag:f.value for f in outer[1]}
        assert inner[0]==4006018 and inner[1]>0, inner
        rows=[{f.tag:f.value for f in entry.value} for entry in inner[18][1]]
        assert rows and len(G.gd.doc()['equips'])==before_count+len(rows)
        for row in rows:
            e=S.by_uid(row[1])
            assert e and e['iItemId']==row[0] and e['iItemId'] in ordinary
            assert e['iLevel']==0 and e['iHeroId']==0
        pushes=G.handlers.post_push(finish_ctx,10605)
        assert any(op==20114 for op,_body,_label in pushes)
        assert G.gd.item_count(400011)==0
        wires.append({'finish':raw.hex(),'equip_push':next(body.hex()for op,body,_ in pushes if op==20114),
                      'expected_uids':[row[1]for row in rows]})
    saved=copy.deepcopy(G.gd.doc()['equips'])
    G.gd.flush();G.state.load(G.state.SAVE_PATH);G.gd._D=None;G.gd.load()
    assert G.gd.doc()['equips']==saved
    print('PASS six real sweep settlements: nonempty UID rewards, inventory pushes, no selector placeholders, persistent equipment')
    output=os.environ.get('WOR_EQUIPMENT_SWEEP_OUT')
    if output:
        Path(output).write_text(json.dumps(wires),encoding='ascii')
        Path(output).with_suffix('.txt').write_text('\n'.join(
            row['finish']+' '+row['equip_push']+' '+','.join(map(str,row['expected_uids']))
            for row in wires),encoding='ascii')
    print('ALL PASS (temporary save only)')


if __name__=='__main__':
    main()
