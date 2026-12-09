"""Native DLC secret stages and permanent final-boss entry unlocks."""
from collections import Counter

import dlc_config as cfg
import dlc_runtime as R
import dlc_season
import dlc_wire
import proto2
import union_state as us


def full_rows(name):
    table=cfg.extensions().get(name)
    return table['rows'] if table else cfg.rows(name)


def secret_layers(row):
    group=int(row['m_EventParameter'])
    layers=sorted((entry for entry in full_rows('DLC108SecretStage') if entry['m_StageGroupID']==group),
                  key=lambda entry:entry['m_LayerNum'])
    if not layers or [entry['m_LayerNum'] for entry in layers]!=list(range(1,len(layers)+1)):
        raise R.Rejected('Missing or nonsequential secret stage configuration')
    return layers


def secret_counts(event,row):
    group=int(row['m_EventParameter'])
    recovery=next((entry for entry in full_rows('DLC108SecretStageRecovery')
                   if entry['m_StageGroupID']==group),None)
    if not recovery or recovery['m_SweepInterval']<=0 or recovery['m_SweepMax']<=0:
        raise R.Rejected('Missing secret stage sweep recovery')
    refresh=int(event.get('uiEventParam',0))
    counts={int(item['iID']):int(item.get('iNum',0)) for item in event['vIdNumEventParam']}
    if len(counts)!=len(event['vIdNumEventParam']) or any(value<0 for value in counts.values()):
        raise R.Rejected('Invalid persisted secret stage progress')
    if refresh and refresh<=us.now():
        counts=dict.fromkeys(counts,0)
        periods=(us.now()-refresh)//(recovery['m_SweepInterval']*86400)+1
        event['uiEventParam']=refresh+periods*recovery['m_SweepInterval']*86400
        save_secret_counts(event,counts)
    if not refresh:event['uiEventParam']=us.now()+recovery['m_SweepInterval']*86400
    return counts,recovery['m_SweepMax']


def save_secret_counts(event,counts):
    event['vIdNumEventParam']=[{'iID':stage,'iNum':count} for stage,count in sorted(counts.items())]


def secret_battle(event,row,stage):
    layers=secret_layers(row)
    counts,_=secret_counts(event,row)
    entry=next((item for item in layers if item['m_StageID']==stage),None)
    if not entry or stage in counts:raise R.Rejected('Secret layer is unknown or already passed')
    if entry['m_LayerNum']>1 and layers[entry['m_LayerNum']-2]['m_StageID'] not in counts:
        raise R.Rejected('Secret layer predecessor has not been passed')
    return {'stage':stage,'difficulty':[int(value) for value in entry['m_DifficultyID'].split(';') if value],
            'rewards':cfg.pairs(entry['m_PassStageReward']),'secret':True,'energy':entry['m_EnergyCost']}


def secret_win(data,chess,event,row,stage,ctx):
    counts,_=secret_counts(event,row)
    if stage in counts:raise R.Rejected('Secret stage already settled')
    counts[stage]=0;save_secret_counts(event,counts)
    if all(item['m_StageID'] in counts for item in secret_layers(row)):
        R.complete_event(data,chess,event,ctx)
    else:
        event['uiEventStatus']=R.ACTIVE;R.emit_event(data,event,ctx)


def secret_event(mid,eid):
    _,data=R.active_map()
    if mid!=data['uiMapId']:raise R.Rejected('Map does not belong to active season')
    event=data['mEventData'].get(str(eid))
    if not event:raise R.Rejected('Unknown secret event')
    row=cfg.get('DLCEvent',event['uiEventCfgId'])
    chess=data['mChess'][str(event['uiChessId'])]
    if not row or row['m_EventTypeID']!=108 or chess.get('_deleted') or chess['uiStatus'] not in (1,3):
        raise R.Rejected('Secret event is not reachable')
    if event['uiEventStatus'] not in (R.ACTIVE,R.COMPLETED) or (
            event['uiEventStatus']!=R.COMPLETED and chess['uiCurEventId']!=eid):
        raise R.Rejected('Secret event cannot be swept while locked or running')
    return data,chess,event,row


@R.guarded(30943)
def h_secret_sweep(ctx):
    dlc_season.require_exploration()
    fields=R.top(ctx);mid=R.number(fields,0);eid=R.number(fields,1);stage=R.number(fields,2)
    data,chess,event,row=secret_event(mid,eid)
    counts,maximum=secret_counts(event,row)
    layers=secret_layers(row)
    available=[entry for entry in layers if entry['m_StageID'] in counts and counts[entry['m_StageID']]<maximum]
    selected=[entry for entry in available if not stage or entry['m_StageID']==stage]
    if not selected:raise R.Rejected('No passed secret layer has a remaining sweep')
    cost=sum(entry['m_EnergyCost'] for entry in selected)
    if cost<0:raise R.Rejected('Invalid configured secret sweep cost')
    rewards=Counter()
    for entry in selected:
        for iid,num in cfg.pairs(entry['m_PassStageReward']):rewards[iid]+=num
    R.charge([(int(cfg.value('uiDLCEnergyItemID')),cost)] if cost else [],ctx)
    R.reward(list(rewards.items()),ctx)
    for entry in selected:counts[entry['m_StageID']]+=1
    save_secret_counts(event,counts)
    R.emit_event(data,event,ctx);us.mark()
    return dlc_wire.encode(30944,{'uiMapId':mid,'uiEventId':eid,'uiStageId':proto2.force0(stage),
        'vReward':[{'iID':iid,'iNum':num} for iid,num in rewards.items()],
        'mapStageSweepCount':counts,'stEvent':R.wire_event(event)}),'DLC secret layers swept'


@R.guarded(30939)
def h_unlock(ctx):
    dlc_season.require_exploration()
    fields=R.top(ctx);sid=R.number(fields,0);mid=R.number(fields,1);eid=R.number(fields,2);did=R.number(fields,3)
    season=cfg.season(us.now())
    if sid!=season['m_SeasonID']:raise R.Rejected('Difficulty unlock season expired')
    data,chess,event,row=R.resolve_event(mid,eid)
    if row['m_EventTypeID']!=106 or event['uiEventStatus'] not in (R.ACTIVE,R.RUNNING):
        raise R.Rejected('Not an active final boss')
    boss_id=int(row['m_EventParameter'])
    boss=cfg.extension('DLC106FinalBossBase',boss_id) or cfg.get('DLC106FinalBossBase',boss_id)
    if not boss:raise R.Rejected('Missing final boss configuration')
    entry=cfg.extension('DLC106FinalBossDifficulty',boss['m_ShowDifficulty'],did)
    if not entry or did==boss.get('m_MonsterDifficulty'):
        raise R.Rejected('Not an item-unlock difficulty entry')
    costs=cfg.pairs(entry['m_UnlockItem'])
    if not costs:raise R.Rejected('Difficulty entry needs no permanent unlock')
    root=dlc_season.activate(season)
    unlocked=root.setdefault('finalBossUnlockedDifficulty',{}).setdefault(str(boss_id),[])
    if did not in unlocked:
        R.charge(costs,ctx);unlocked.append(did);unlocked.sort();us.mark()
    return dlc_wire.encode(30940,{'uiSeasonId':sid,'uiMapId':mid,'uiEventId':eid,
        'uiBossId':boss_id,'uiDifficultyId':did,'vUnlockedDifficulty':unlocked}), 'DLC permanent difficulty unlock'


@R.guarded(30933)
def h_shop_enter(ctx):
    fields=R.top(ctx);mid=R.number(fields,0);eid=R.number(fields,1)
    data,chess,event,row=R.resolve_event(mid,eid)
    if row['m_EventTypeID']!=308 or event['uiEventStatus'] in (R.LOCKED,R.COMPLETED):
        raise R.Rejected('Shop is not reachable')
    import dlc_events
    dlc_events.enter_shop(data,event,row,ctx)
    return dlc_wire.encode(30934,{'uiMapId':mid,'uiEventId':eid}),'DLC shop entry acknowledged without purchase'


def tower_layers(row):
    group=int(row['m_EventParameter'])
    layers=sorted((entry for entry in full_rows('DLC103TowerStage') if entry['m_StageGroupID']==group),
                  key=lambda entry:entry['m_LayerNum'])
    if not layers:raise R.Rejected('Missing tower group')
    return layers


def tower_claimed(event,layers):
    if event.get('vEventParam'):return set(event['vEventParam'])
    # Preserve earlier saves which only stored the number of consecutively cleared layers.
    cleared=int(event['uiEventParam'])
    claimed={entry['m_StageID'] for entry in layers if entry['m_LayerNum']<=cleared}
    event['vEventParam']=sorted(claimed)
    return claimed


def tower_battle(event,row,stage):
    layers=tower_layers(row);claimed=tower_claimed(event,layers)
    next_layer=next((entry for entry in layers if entry['m_StageID'] not in claimed),None)
    if not next_layer or next_layer['m_StageID']!=stage:raise R.Rejected('Tower layer is not the next unclaimed layer')
    return {'stage':stage,'difficulty':[int(value) for value in next_layer['m_DifficultyID'].split(';') if value],
            'rewards':cfg.pairs(next_layer['m_PassStageReward']),'tower':True,
            'layer':next_layer['m_LayerNum'],'maxLayer':len(layers),
            'towerDifficulty':next_layer.get('m_DifficultLevel',next_layer['m_LayerNum'])}


def tower_win(data,chess,event,row,stage,ctx,manual=True):
    layers=tower_layers(row);claimed=tower_claimed(event,layers)
    if stage in claimed:raise R.Rejected('Tower layer reward already granted')
    entry=next((entry for entry in layers if entry['m_StageID']==stage),None)
    if not entry:raise R.Rejected('Tower layer is not configured')
    claimed.add(stage);event['vEventParam']=sorted(claimed);event['uiEventParam']=len(claimed)
    root=dlc_season.activate(cfg.season(us.now()))
    if manual:
        root['maxTowerDifficulty']=max(root.get('maxTowerDifficulty',0),entry.get('m_DifficultLevel',entry['m_LayerNum']))
        dlc_season.push(ctx)
    if all(entry['m_StageID'] in claimed for entry in layers):R.complete_event(data,chess,event,ctx)
    else:event['uiEventStatus']=R.ACTIVE;R.emit_event(data,event,ctx)


@R.guarded(30941)
def h_tower_sweep(ctx):
    dlc_season.require_exploration()
    fields=R.top(ctx);mid=R.number(fields,0);eid=R.number(fields,1);stage=R.number(fields,2)
    data,chess,event,row=R.resolve_event(mid,eid)
    if row['m_EventTypeID']!=103 or event['uiEventStatus']!=R.ACTIVE:
        raise R.Rejected('Tower event is not sweepable')
    layers=tower_layers(row);claimed=tower_claimed(event,layers)
    entry=next((entry for entry in layers if entry['m_StageID']==stage),None)
    root=dlc_season.activate(cfg.season(us.now()))
    threshold=root.get('maxTowerDifficulty',0)+1-max(1,int(cfg.value('uiDLCLayerSweepDiff','2')))
    if not entry or stage in claimed or entry.get('m_DifficultLevel',entry['m_LayerNum'])>threshold:
        raise R.Rejected('Tower sweep difficulty is not earned or layer already claimed')
    energy=row['m_ConsumeEnergy']
    R.charge([(int(cfg.value('uiDLCEnergyItemID')),energy)] if energy else [],ctx)
    rewards=cfg.pairs(entry['m_PassStageReward']);R.reward(rewards,ctx)
    tower_win(data,chess,event,row,stage,ctx,manual=False);us.mark()
    return dlc_wire.encode(30942,{'uiMapId':mid,'uiEventId':eid,'uiStageId':stage,
        'vReward':[{'iID':iid,'iNum':num} for iid,num in rewards]}),'DLC earned lower difficulty tower layer swept'


@R.guarded(30945)
def h_book_claim(ctx):
    fields=R.top(ctx);group=R.number(fields,0);eid=R.number(fields,1)
    season,data=R.active_map()
    story=next((entry for entry in full_rows('DLCBookStory') if entry['m_StoryGroupID']==group
                and entry['m_SeasonMapID']==data['uiMapId']),None)
    entries=[entry for entry in full_rows('DLCBookStoryGroup') if entry['m_StoryGroupID']==group]
    if not story or not entries:raise R.Rejected('Unknown story collection in current season')
    root=dlc_season.activate(season);completed=set(root.get('completedEventCfgIds',[]))
    claims=root.setdefault('bookStoryClaimIds',{}).setdefault(str(group),[])
    if eid in claims:raise R.Rejected('DLC story book reward already claimed')
    if eid:
        entry=next((entry for entry in entries if entry['m_EventID']==eid),None)
        if not entry or eid not in completed:raise R.Rejected('DLC story book event is not completed')
        rewards=cfg.pairs(entry['m_Prize'])
    else:
        if any(entry['m_EventID'] not in completed for entry in entries):
            raise R.Rejected('DLC story collection is not complete')
        rewards=cfg.pairs(story['m_Prize'])
    if not rewards:raise R.Rejected('DLC story book reward is not configured')
    R.reward(rewards,ctx);claims.append(eid);claims.sort();us.mark()
    return dlc_wire.encode(30946,{'vReward':[{'iID':iid,'iNum':num} for iid,num in rewards]}),'DLC earned story book reward claimed'
