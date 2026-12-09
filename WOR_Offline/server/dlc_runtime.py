"""Persistent DLC cards and map events with native protocol and configuration.

Unsupported event types fail explicitly before charging or advancing a flag.
No battle is completed by accepting a client-supplied event parameter.
"""
import copy
import math
import random
import re
import struct
import json
import os
from collections import Counter
from functools import wraps

import builders
import dlc_config as cfg
import gamedata
import proto2
import union_state as us
from sdp import parse_struct,T_SBEG,T_VEC,T_POS,T_NEG

LOCKED,ACTIVE,RUNNING,COMPLETED=10,20,30,40

HERE=os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE,'dlc_rotation_config.json'),encoding='utf-8') as _rotation_file:
    DLC_ROTATION=json.load(_rotation_file)
if not isinstance(DLC_ROTATION.get('period_days'),int) or DLC_ROTATION['period_days']<=0:
    raise ValueError('Invalid DLC rotation period')


def rotation_groups(map_id):
    """Return configured hero-story/shop pairs that exist in the native map."""
    configured=DLC_ROTATION.get('maps',{}).get(str(map_id),[])
    flags={}
    for flag in cfg.rows('SLGMapFlag'):
        if flag['m_SLGID']!=map_id:continue
        for value in str(flag.get('m_Event') or '').split(';'):
            if value.strip():flags[int(value)]=flag['m_FlagID']
    result=[];seen=set()
    for entry in configured:
        story=int(entry.get('story_event',0));shop=int(entry.get('shop_event',0) or 0)
        if not story or story not in flags or story in seen:continue
        if shop and shop not in flags:shop=0
        result.append({'story_event':story,'story_flag':flags[story],
                       'shop_event':shop,'shop_flag':flags.get(shop)})
        seen.add(story)
    return result


def rotation_period(now=None):
    """Four-day slots use the same 05:00 China reset as the rest of the game."""
    now=us.now() if now is None else int(now)
    reset=int(DLC_ROTATION.get('reset_hour_china',5))
    day=(now+(8-reset)*3600)//86400
    size=int(DLC_ROTATION['period_days'])
    return day//size, day*86400-(8-reset)*3600


def rotation_open_flag(map_id,flag_id,now=None):
    """Whether a configured hero entry is allowed to be unlocked this period."""
    groups=rotation_groups(map_id)
    if not groups:return True
    period,_=rotation_period(now)
    selected=groups[period%len(groups)]
    restricted={item['story_flag'] for item in groups}
    restricted.update(item['shop_flag'] for item in groups if item.get('shop_flag'))
    return flag_id not in restricted or flag_id in {selected['story_flag'],selected.get('shop_flag')}


def apply_rotation(data,map_id):
    groups=rotation_groups(map_id)
    if not groups:return None
    period,period_start=rotation_period()
    root=us.dungeon()['dlc']
    rotation=root.setdefault('rotation',{})
    selected=period%len(groups)
    changed=(rotation.get('version')!=DLC_ROTATION.get('version') or
             rotation.get('map_id')!=map_id or rotation.get('period')!=period or
             rotation.get('group')!=selected)
    rotation.update(version=DLC_ROTATION.get('version',1),map_id=map_id,
                    period=period,period_start=period_start,group=selected,
                    group_count=len(groups))
    current=groups[selected]
    target_flags={current['story_flag']}
    if current.get('shop_flag'):target_flags.add(current['shop_flag'])
    for group in groups:
        for flag_id in (group['story_flag'],group.get('shop_flag')):
            if not flag_id:continue
            chess=data['mChess'].get(str(flag_id))
            if not chess or chess.get('_deleted'):continue
            event=data['mEventData'].get(str(chess.get('uiCurEventId')))
            complete=bool(event and event.get('uiEventStatus')==COMPLETED)
            if flag_id in target_flags:
                if chess['uiStatus'] in (0,2) and not complete:
                    chess['uiStatus']=1
                    if event:event['uiEventStatus']=ACTIVE
                    changed=True
            elif chess['uiStatus'] in (1,3):
                chess['uiStatus']=0
                # Keep completed event markers and shop stock intact while
                # hiding the finished node during another group's period.
                if event and not complete:event['uiEventStatus']=LOCKED
                changed=True
    if changed:us.mark()
    return current


class Rejected(ValueError):
    pass


def state():
    root=us.dungeon().setdefault('dlc',{})
    runtime=root.setdefault('runtimeV1',{})
    runtime.setdefault('cards',{})
    runtime.setdefault('cardPlan',[0]*len(cfg.slots()))
    runtime.setdefault('seasons',{})
    return runtime


def top(ctx):
    import dlc_wire
    fields,end=dlc_wire.parse_fields(ctx.get('cs') or b'\x70\x80')
    if end!=len(ctx.get('cs') or b'\x70\x80'):raise Rejected('Trailing request bytes')
    return {field.tag:field for field in fields}


def number(fields,tag,default=0):
    field=fields.get(tag)
    if field is None:return default
    if field.typ not in (T_POS,T_NEG):raise Rejected('Expected integer field')
    return int(field.value)


def vector(fields,tag):
    field=fields.get(tag)
    if field is None:return []
    if field.typ!=T_VEC:raise Rejected('Expected vector')
    count,values=field.value
    if count!=len(values) or count>100:raise Rejected('Invalid vector length')
    return values


def guarded(op):
    def decorate(fn):
        @wraps(fn)
        def handle(ctx):
            with gamedata._lock:
                player=gamedata.doc()
                snapshot=copy.deepcopy(player) if op not in (30905,30909,30919) else None
                try:return fn(ctx)
                except Exception as exc:
                    if snapshot is not None:
                        player.clear();player.update(snapshot)
                    ctx.pop('dlc_push',None);ctx.pop('dlc_items',None)
                    if not isinstance(exc,(Rejected,ValueError,KeyError)):raise
                    ctx['response_code']=-1
                    ctx['dlc_failure']=str(exc)
                    fields={'uiEventId':proto2.force0(0),'iErrorRet':-1} if op==30903 else {}
                    return proto2.enc_wrap(op+1,fields),'DLC rejected: '+str(exc)
        return handle
    return decorate


def card(base,level):
    if not cfg.get('Card',base) or not cfg.get('CardAdvanced',base,level):
        raise Rejected('Unknown card or level')
    return {'uiBaseId':base,'uiLevel':level}


def grant_card(base,level,ctx):
    result=card(base,level)
    cards=state()['cards']
    previous=int(cards.get(str(base),0))
    if previous>=level:raise Rejected('Card already owned at this level')
    cards[str(base)]=level
    ctx.setdefault('dlc_push',[]).append((20371 if previous else 20364,
        {'stCard':result} if previous else {'vCards':[result]}))
    us.mark()
    return result


def charge(costs,ctx):
    total=Counter()
    for iid,num in costs:
        if not isinstance(iid,int) or not isinstance(num,int) or iid<=0 or num<=0:
            raise Rejected('Invalid configured cost')
        total[iid]+=num
    if total.get(int(cfg.value('uiDLCEnergyItemID'))):
        import dlc_season
        dlc_season.recover(ctx)
    if any(gamedata.item_count(iid)<num for iid,num in total.items()):
        raise Rejected('Insufficient DLC resources')
    for iid,num in total.items():
        if not gamedata.spend_item(iid,num):raise RuntimeError('DLC wallet changed while locked')
        ctx.setdefault('dlc_items',[]).append((iid,-num))


def card_candidates(group_id,count,rng=random):
    group=cfg.extension('CardGroup',group_id) or cfg.get('CardGroup',group_id)
    if not group or group['m_CardGroupType'] not in (1,2) or not 1<=count<=9:
        raise Rejected('Unsupported configured card group')
    candidates=[]
    for segment in group['m_CardList'].split(';'):
        if not segment:continue
        values=[int(value) for value in segment.split(',')]
        if len(values)!=3:raise Rejected('Invalid card group entry')
        base,level,weight=values
        card(base,level)
        if weight<=0:raise Rejected('Invalid card group weight')
        if int(state()['cards'].get(str(base),0))<level:candidates.append((base,level,weight))
    result=[]
    while candidates and len(result)<count:
        chosen=rng.choices(candidates,weights=[row[2] for row in candidates],k=1)[0]
        result.append({'iID':chosen[0],'iNum':chosen[1]})
        candidates=[row for row in candidates if row[0]!=chosen[0]]
    return result


def event_card_candidates(event,row):
    if row['m_EventTypeID'] not in (302,303):raise Rejected('Not a card choice event')
    if '_cardChoices' not in event:
        values=[int(value) for value in row['m_EventParameter'].split(';') if value]
        if len(values)!=2:raise Rejected('Unsupported card choice parameters')
        event['_cardChoices']=card_candidates(values[1],values[0])
        us.mark()
    return event['_cardChoices']


def reward(pairs,ctx):
    for iid,num in pairs:
        if iid<=0 or num<=0:raise Rejected('Invalid configured reward')
    for iid,num in pairs:
        gamedata.add_item(iid,num)
        ctx.setdefault('dlc_items',[]).append((iid,num))
        if iid==int(cfg.value('uiDLCAExpItem')):
            import dlc_season
            dlc_season.add_exp(num,ctx)
        if any(row['m_GuildRewardItemID']==iid for row in cfg.rows('DLC105BossBase')):
            import dlc_season
            root=dlc_season.activate(cfg.season(us.now()))
            totals=root.setdefault('guildAccItems',{})
            totals[str(iid)]=int(totals.get(str(iid),0))+num


@guarded(30905)
def h_cards(ctx):
    cards=[card(int(base),level) for base,level in sorted(state()['cards'].items(),key=lambda p:int(p[0]))]
    return proto2.enc_wrap(30906,{'vCards':cards}),'DLC card bag: %d'%len(cards)


@guarded(30907)
def h_upgrade(ctx):
    base=number(top(ctx),0)
    previous=state()['cards'].get(str(base))
    if previous is None:raise Rejected('Card not owned')
    following=cfg.get('CardAdvanced',base,previous+1)
    if not following:raise Rejected('Card is at maximum level')
    costs=[tuple(pair) for pair in following['m_Consume']]
    if any(len(pair)!=2 for pair in costs):raise Rejected('Unsupported card upgrade cost')
    result=card(base,previous+1)
    charge(costs,ctx)
    state()['cards'][str(base)]=previous+1
    ctx.setdefault('dlc_push',[]).append((20371,{'stCard':result}))
    us.mark()
    return proto2.enc_wrap(30908,{'stCard':result}),'DLC card upgraded'


@guarded(30909)
def h_plan(ctx):
    return proto2.enc_wrap(30910,{'vBaseIds':list(state()['cardPlan'])}),'DLC card plan'


@guarded(30911)
def h_save_plan(ctx):
    values=vector(top(ctx),0)
    if any(field.typ!=T_POS for field in values):raise Rejected('Invalid card identifier')
    plan=[int(field.value) for field in values]
    slots=cfg.slots()
    if len(plan)!=len(slots):raise Rejected('Card plan slot count mismatch')
    equipped=set()
    for rarity,base in zip(slots,plan):
        if base==0:continue
        if base in equipped or str(base) not in state()['cards']:raise Rejected('Duplicate or unowned card')
        row=cfg.get('Card',base)
        if not row or row['m_Rarity']!=rarity:raise Rejected('Card rarity does not match slot')
        equipped.add(base)
    state()['cardPlan']=plan
    us.mark()
    return proto2.enc_wrap(30912,{'vBaseIds':plan}),'DLC card plan saved'


@guarded(30919)
def h_card_choices(ctx):
    fields=top(ctx);mid=number(fields,0);uid=number(fields,1)
    data,chess,event,row=resolve_event(mid,uid)
    choices=event_card_candidates(event,row)
    return proto2.enc_wrap(30920,{'uiMapId':mid,'uiEventId':uid,'vCardList':choices}),'DLC stable card choices'


@guarded(30921)
def h_item_choices(ctx):
    iid=number(top(ctx),0)
    mapping=cfg.get('DLCItemToEvent',iid)
    if not mapping or gamedata.item_count(iid)<1:raise Rejected('Card choice item not owned')
    row=cfg.get('DLCEvent',mapping['m_EventID'])
    if not row or row['m_EventTypeID'] not in (302,303):raise Rejected('Unsupported item card event')
    runtime=state()
    choices=runtime.setdefault('itemChoices',{})
    if str(iid) not in choices:
        record={}
        candidates=event_card_candidates(record,row)
        if not candidates:raise Rejected('Card group exhausted; no item was consumed')
        choices[str(iid)]=candidates
    runtime['activeChoiceItem']=iid
    us.mark()
    return proto2.enc_wrap(30922,{'vCardList':choices[str(iid)]}),'DLC item choices reserved without consuming item'


@guarded(30923)
def h_item_select(ctx):
    selected=number(top(ctx),0)
    runtime=state()
    iid=runtime.get('activeChoiceItem',0)
    choices=runtime.get('itemChoices',{}).get(str(iid),[])
    if not 1<=selected<=len(choices):raise Rejected('No matching pending item choice')
    mapping=cfg.get('DLCItemToEvent',iid)
    row=cfg.get('DLCEvent',mapping['m_EventID']) if mapping else None
    if not row:raise Rejected('Pending item configuration unavailable')
    choice=choices[selected-1]
    if int(runtime['cards'].get(str(choice['iID']),0))>=choice['iNum']:
        raise Rejected('Selected card is already owned')
    costs=[(iid,1)]
    if row['m_ConsumeEnergy']:costs.append((int(cfg.value('uiDLCEnergyItemID')),row['m_ConsumeEnergy']))
    charge(costs,ctx)
    grant_card(choice['iID'],choice['iNum'],ctx)
    del runtime['itemChoices'][str(iid)]
    runtime.pop('activeChoiceItem',None)
    us.mark()
    return proto2.enc_wrap(30924,{}),'DLC item consumed and card granted'


def choice_slot():
    runtime=state()
    iid=runtime.get('activeChoiceItem')
    choices=runtime.get('itemChoices',{}).get(str(iid))
    if not iid or not choices:return None
    return {'uiItemBaseId':iid,'vCardList':copy.deepcopy(choices)}


def active_map():
    season=cfg.season(us.now())
    import dlc_season
    dlc_season.activate(season)
    sid=season['m_SeasonID'];mid=season['m_SeasonMapID']
    maps=state()['seasons'].setdefault(str(sid),{})
    if str(mid) not in maps:
        flags=[row for row in cfg.rows('SLGMapFlag') if row['m_SLGID']==mid]
        if not flags or not cfg.get('SLGMapData',mid):raise Rejected('Missing configured DLC map')
        result={'uiMapId':mid,'uiIncr':0,'mChess':{},'mEventData':{}}
        for flag in flags:
            chain=[int(value) for value in flag['m_Event'].split(';') if value.strip()]
            if any(not cfg.get('DLCEvent',eid) for eid in chain):raise Rejected('Map references unknown event')
            status=flag['m_DefaultActive']
            chess={'uiChessId':flag['m_FlagID'],'uiChessType':1,'uiStatus':status,
                   'vEventChain':chain,'uiCurEventIdx':1,'vCompleteEvent':[],'uiCurEventId':0,'_eventUids':[]}
            result['mChess'][str(flag['m_FlagID'])]=chess
            for eid in chain:
                result['uiIncr']+=1
                uid=result['uiIncr']
                event={'uiEventId':uid,'uiEventCfgId':eid,'uiEventStatus':ACTIVE if status in (1,3) else LOCKED,
                       'uiChessId':flag['m_FlagID'],'uiEventParam':0,'vEventParam':[],
                       'vIdNumEventParam':[],'vEventParamLong':[]}
                event['vEventParam']=initial_event_params(cfg.get('DLCEvent',eid))
                if cfg.get('DLCEvent',eid)['m_EventTypeID'] in (201,202,203) and event['vEventParam']:
                    event['uiEventParam']=event['vEventParam'][-1]
                result['mEventData'][str(uid)]=event
                chess['_eventUids'].append(uid)
                if not chess['uiCurEventId']:chess['uiCurEventId']=uid
        maps[str(mid)]=result
        us.mark()
    apply_rotation(maps[str(mid)],mid)
    return season,maps[str(mid)]


def initial_event_params(row,select_random=False):
    if row['m_EventTypeID'] in (201,202,203):
        values=[int(value) for value in re.split('[;,]',row['m_EventParameter']) if value.strip()]
        if len(values)>=2 and values[0]==2:return [values[1]]
        if len(values)>=2 and values[0]==1:
            if not select_random:return []
            source=cfg.extensions().get('DLC201StoryGroup')
            group=[item for item in (source['rows'] if source else cfg.rows('DLC201StoryGroup'))
                   if item['m_StoryGroupID']==values[1]]
            visited=set(us.dungeon()['dlc'].get('visitedStoryIds',[]))
            eligible=[item for item in group if item['m_Probability']>0 and
                      (not item['m_ProStory'] or item['m_ProStory'] in visited)]
            if not eligible:raise Rejected('No eligible configured story in random group')
            selected=random.choices(eligible,weights=[item['m_Probability'] for item in eligible],k=1)[0]
            if not cfg.get('DLCStory',selected['m_StoryID']):raise Rejected('Selected story not available')
            return [selected['m_StoryID']]
        return []
    return []


def initialize_story(event,row,required=True):
    if row['m_EventTypeID'] not in (201,202,203) or event['uiEventParam'] or event['vEventParam']:return
    try:values=initial_event_params(row,select_random=True)
    except Rejected:
        if required:raise
        return
    if not values:raise Rejected('No configured story parameters')
    event['vEventParam']=values;event['uiEventParam']=values[-1];us.mark()


def initialize_event(event,row,required=True):
    initialize_story(event,row,required)
    if row['m_EventTypeID']==308:
        import dlc_events
        previous=copy.deepcopy(event)
        dlc_events.shop_state(event,int(row['m_EventParameter']))
        if event!=previous:us.mark()


def wire_event(event):
    return {key:proto2.force0(value) if isinstance(value,int) and value==0 else value
            for key,value in event.items() if not key.startswith('_')}


def wire_chess(chess):
    # Save state follows SLGMapFlag.m_DefaultActive; the native wire uses 0=open.
    status={0:1,1:0,2:2,3:0}.get(chess['uiStatus'])
    if status is None:raise Rejected('Unknown persisted DLC chess activation state')
    return {key:proto2.force0(value) if isinstance(value,int) and value==0 else value
            for key,value in dict(chess,uiStatus=status).items() if not key.startswith('_')}


def wire_map(data):
    result={'uiMapId':data['uiMapId'],'uiIncr':proto2.force0(data['uiIncr']),
            'mChess':{int(key):wire_chess(value) for key,value in data['mChess'].items() if not value.get('_deleted')},
            'mEventData':{int(key):wire_event(value) for key,value in data['mEventData'].items()}}
    if data.get('_position'):result['stPosition']=dict(data['_position'])
    return result


def init_fields():
    import dlc_season
    season,data=active_map()
    root=us.dungeon()['dlc']
    for chess in data['mChess'].values():
        if chess.get('_deleted') or chess['uiStatus'] not in (1,3):continue
        event=data['mEventData'].get(str(chess['uiCurEventId']))
        if event:initialize_event(event,cfg.get('DLCEvent',event['uiEventCfgId']),required=False)
    import dlc_bosses
    for event in data['mEventData'].values():
        row=cfg.get('DLCEvent',event['uiEventCfgId'])
        if row['m_EventTypeID']==105:dlc_bosses.initialize_small(event,row)
    result={'uiCurSeasonId':season['m_SeasonID'],'mMap':{data['uiMapId']:wire_map(data)},
            'uiRefreshTicket':proto2.force0(int(root.get('refreshTicket',3))),
            'uiLastRefreshTicketTime':proto2.force0(int(root.get('lastRefreshTicketTime',0))),
            'uiLastEnergyRecoverTime':proto2.force0(int(root.get('lastRecover',us.now()))),
            'mEnergyRecoverTime':{int(cfg.value('uiDLCEnergyItemID')):0},
            'stSeasonData':dlc_season.fields(),
            'mFinalBossUnlockedDifficulty':{int(key):value for key,value in root.get('finalBossUnlockedDifficulty',{}).items()},
            'uiMaxTowerDifficulty':proto2.force0(root.get('maxTowerDifficulty',0)),
            'vVisitedStoryId':root.get('visitedStoryIds',[]),
            'mBookStoryClaimIds':{int(key):value for key,value in root.get('bookStoryClaimIds',{}).items()},
            'vCompletedEventCfgId':root.get('completedEventCfgIds',[])}
    pending=choice_slot()
    if pending:result['stCardChooseSlot']=pending
    return result


@guarded(30901)
def h_init(ctx):
    _,data=active_map()
    import dlc_battle
    dlc_battle.recover_interrupted(ctx,data)
    runtime=state()
    if not runtime.get('energyMigrated'):
        iid=int(cfg.value('uiDLCEnergyItemID'))
        if str(iid) not in gamedata.items():
            amount=int(us.dungeon()['dlc'].get('energy',cfg.value('uiDLCInitEnergy')))
            reward([(iid,amount)],ctx)
        runtime['energyMigrated']=True;us.mark()
    import dlc_season
    remaining=dlc_season.recover(ctx)
    fields=init_fields()
    fields['mEnergyRecoverTime']={int(cfg.value('uiDLCEnergyItemID')):remaining}
    import dlc_wire
    return dlc_wire.initialization(fields),'DLC configured map and event state'


def resolve_event(mid,uid):
    _,data=active_map()
    if mid!=data['uiMapId']:raise Rejected('Map does not belong to active season')
    event=data['mEventData'].get(str(uid))
    if not event:raise Rejected('Unknown DLC event')
    chess=data['mChess'][str(event['uiChessId'])]
    if chess.get('_deleted') or chess['uiStatus'] not in (1,3) or chess['uiCurEventId']!=uid:
        raise Rejected('Event is not reachable')
    row=cfg.get('DLCEvent',event['uiEventCfgId'])
    initialize_event(event,row)
    return data,chess,event,row


def emit_event(data,event,ctx):
    ctx.setdefault('dlc_push',[]).append((20360,{'uiMapId':data['uiMapId'],'vEvent':[wire_event(event)]}))


def complete_event(data,chess,event,ctx):
    if event['uiEventStatus']==COMPLETED:raise Rejected('Event already completed')
    event['uiEventStatus']=COMPLETED
    completed=us.dungeon()['dlc'].setdefault('completedEventCfgIds',[])
    if event['uiEventCfgId'] not in completed:completed.append(event['uiEventCfgId'])
    chess['vCompleteEvent'].append(event['uiEventCfgId'])
    next_index=chess['uiCurEventIdx']+1
    chess['uiCurEventIdx']=next_index
    pending=[row for row in data['mEventData'].values() if row['uiChessId']==chess['uiChessId']
             and row['uiEventStatus']!=COMPLETED]
    if pending:
        following=data['mEventData'][str(event_uids(data,chess)[next_index-1])]
        chess['uiCurEventId']=following['uiEventId'];following['uiEventStatus']=ACTIVE
        initialize_event(following,cfg.get('DLCEvent',following['uiEventCfgId']),required=False)
        emit_event(data,following,ctx)
    else:chess['uiCurEventId']=0
    changes=[wire_chess(chess)]
    if not pending:changes.extend(unlock_neighbors(data,chess['uiChessId'],ctx))
    emit_event(data,event,ctx)
    ctx.setdefault('dlc_push',[]).append((20358,{'uiMapId':data['uiMapId'],'vChess':changes}))
    row=cfg.get('DLCEvent',event['uiEventCfgId'])
    if row['m_MapFlagChangeEvent']:
        import dlc_events
        dlc_events.change_flags(data,row['m_MapFlagChangeEvent'],ctx)
    us.mark()


def unlock_neighbors(data,source,ctx):
    targets=set()
    for flag in cfg.rows('SLGMapFlag'):
        if flag['m_SLGID']!=data['uiMapId']:continue
        for target,direction,*_ in flag['m_Connections']:
            if flag['m_FlagID']==source:targets.add(target)
            if target==source and direction==0:targets.add(flag['m_FlagID'])
    changes=[]
    for target_id in sorted(targets):
        target=data['mChess'].get(str(target_id))
        if (target and target['uiStatus'] in (0,2) and not target.get('_deleted')
                and rotation_open_flag(data['uiMapId'],target_id)):
            target['uiStatus']=1;changes.append(wire_chess(target))
            following=data['mEventData'].get(str(target['uiCurEventId']))
            if following:
                following['uiEventStatus']=ACTIVE
                initialize_event(following,cfg.get('DLCEvent',following['uiEventCfgId']),required=False)
                emit_event(data,following,ctx)
    return changes


def option_params(fields):
    params=[]
    for field in vector(fields,2):
        if field.typ!=T_SBEG:raise Rejected('Expected event parameter structure')
        values={item.tag:item for item in field.value}
        params.append((number(values,0),number(values,1)))
    return params


def advance_story(row,event,params,ctx):
    import dlc_events
    return dlc_events.story(row,event,params,ctx)


def append_event(data,chess,event_cfg):
    row=cfg.get('DLCEvent',event_cfg)
    if not row:raise Rejected('Unknown event branch')
    data['uiIncr']+=1
    uid=data['uiIncr']
    ordered=event_uids(data,chess)
    event={'uiEventId':uid,'uiEventCfgId':event_cfg,'uiEventStatus':LOCKED,
           'uiChessId':chess['uiChessId'],'uiEventParam':0,
           'vEventParam':initial_event_params(row),'vIdNumEventParam':[],'vEventParamLong':[]}
    if row['m_EventTypeID'] in (201,202,203) and event['vEventParam']:
        event['uiEventParam']=event['vEventParam'][-1]
    chess['vEventChain'].insert(chess['uiCurEventIdx'],event_cfg)
    ordered.insert(chess['uiCurEventIdx'],uid)
    data['mEventData'][str(uid)]=event
    return event


def event_uids(data,chess):
    if '_eventUids' not in chess:
        candidates=sorted((row for row in data['mEventData'].values() if row['uiChessId']==chess['uiChessId']),
                          key=lambda row:row['uiEventId'])
        ordered=[]
        for config_id in chess['vEventChain']:
            matching=next((row for row in candidates if row['uiEventCfgId']==config_id),None)
            if matching is None:raise Rejected('Saved event chain cannot be reconstructed')
            ordered.append(matching['uiEventId']);candidates.remove(matching)
        if candidates:raise Rejected('Saved event chain contains untracked branches')
        chess['_eventUids']=ordered
    return chess['_eventUids']


def _legacy_advance_story(row,event,params,ctx):
    if not event['vEventParam']:raise Rejected('Unsupported random story group')
    story_id=event['vEventParam'][-1]
    story=cfg.get('DLCStory',story_id)
    if not story:raise Rejected('Story not migrated into this client')
    option=params[0][0] if params else 1
    if not 1<=option<=4:raise Rejected('Invalid story option')
    value=story['m_Option%dParameter'%option]
    parts=[int(v) for v in re.split('[;,]',value) if v.strip()]
    if not parts or parts[0] not in (1,4):raise Rejected('Story branch requires unimplemented battle or dice flow')
    if parts[0]==1 and (len(parts)!=2 or not cfg.get('DLCStory',parts[1])):
        raise Rejected('Story target is unavailable')
    costs=[]
    energy=story['m_EnergyCost%d'%option]
    if energy:costs.append((int(cfg.value('uiDLCEnergyItemID')),energy))
    rewards=cfg.pairs(story['m_StoryReward'])
    charge(costs,ctx);reward(rewards,ctx)
    if parts[0]==1:event['vEventParam'].append(parts[1]);event['uiEventStatus']=RUNNING
    return parts[0]==4


@guarded(30903)
def h_event(ctx):
    import dlc_season
    dlc_season.require_exploration()
    fields=top(ctx);mid=number(fields,0);uid=number(fields,1)
    data,chess,event,row=resolve_event(mid,uid)
    if event['uiEventStatus']==COMPLETED:raise Rejected('Event already completed')
    params=option_params(fields)
    kind=row['m_EventTypeID'];parameter=row['m_EventParameter']
    base_cost=[(int(cfg.value('uiDLCEnergyItemID')),row['m_ConsumeEnergy'])] if row['m_ConsumeEnergy'] else []
    if kind in (201,202,203):
        if not event.get('_basePaid'):
            charge(base_cost,ctx);event['_basePaid']=True
        done=advance_story(row,event,params,ctx)
        if done:complete_event(data,chess,event,ctx)
        else:emit_event(data,event,ctx)
    elif kind==301:
        box=cfg.get('DLC301BoxReward',int(parameter))
        if not box:raise Rejected('Missing chest reward configuration')
        rewards=cfg.pairs(box['m_BoxReward'])
        charge(base_cost,ctx);reward(rewards,ctx);complete_event(data,chess,event,ctx)
        import dlc_quests
        dlc_quests.count('chests')
    elif kind==402:
        submit=cfg.get('DLC402ItemSubmit',int(parameter))
        if not submit:raise Rejected('Missing item submission configuration')
        costs=cfg.pairs(submit['m_SubmitItem'])+base_cost
        rewards=cfg.pairs(submit['m_SubmitReward'])
        charge(costs,ctx);reward(rewards,ctx);complete_event(data,chess,event,ctx)
    elif kind==305:
        energy=cfg.get('DLC305EnergyReward',int(parameter))
        if not energy or energy['m_EnergyGet']<=0:raise Rejected('Missing energy reward configuration')
        charge(base_cost,ctx)
        reward([(int(cfg.value('uiDLCEnergyItemID')),energy['m_EnergyGet'])],ctx)
        complete_event(data,chess,event,ctx)
    elif kind in (302,303):
        choices=event_card_candidates(event,row)
        if not choices and not params:
            group_id=int(row['m_EventParameter'].split(';')[1])
            group=cfg.extension('CardGroup',group_id) or cfg.get('CardGroup',group_id)
            fallback=int(group.get('m_NoCardCanGetToEventID',0)) if group else 0
            if not fallback or not cfg.get('DLCEvent',fallback):
                raise Rejected('Exhausted card group has no configured fallback')
            charge(base_cost,ctx)
            append_event(data,chess,fallback)
            complete_event(data,chess,event,ctx)
            us.mark()
            return proto2.enc_wrap(30904,{'uiEventId':uid,'iErrorRet':proto2.force0(0)}),'DLC exhausted card choice routed to configured fallback'
        selected=params[0][0] if len(params)==1 else 0
        if not 1<=selected<=len(choices):raise Rejected('Invalid or exhausted card selection')
        choice=choices[selected-1]
        if int(state()['cards'].get(str(choice['iID']),0))>=choice['iNum']:
            raise Rejected('Selected card is already owned')
        charge(base_cost,ctx)
        grant_card(choice['iID'],choice['iNum'],ctx)
        complete_event(data,chess,event,ctx)
    elif kind==401:
        import dlc_events
        dlc_events.handle(data,chess,event,row,params,base_cost,ctx)
    else:
        import dlc_events
        dlc_events.handle(data,chess,event,row,params,base_cost,ctx)
    us.mark()
    return proto2.enc_wrap(30904,{'uiEventId':uid,'iErrorRet':proto2.force0(0)}),'DLC event advanced'


@guarded(30917)
def h_position(ctx):
    fields=top(ctx);mid=number(fields,0)
    _,data=active_map()
    if mid!=data['uiMapId']:raise Rejected('Unknown map position')
    field=fields.get(1)
    if not field or field.typ!=T_SBEG:raise Rejected('Missing position')
    values={item.tag:item for item in field.value}
    position={}
    for tag,name in enumerate(['fPosX','fPosY','fPosZ']):
        value=values.get(tag)
        if value is None:coordinate=0.0
        elif value.typ not in (2,3):raise Rejected('Position must use native floating point fields')
        else:
            coordinate=struct.unpack('<f' if value.typ==2 else '<d',
                                     value.value.to_bytes(4 if value.typ==2 else 8,'little'))[0]
        if not math.isfinite(coordinate) or abs(coordinate)>100000:raise Rejected('Invalid position')
        position[name]=coordinate
    last=number(values,3)
    if last and str(last) not in data['mChess']:raise Rejected('Unknown position flag')
    if last:
        chess=data['mChess'][str(last)]
        if chess.get('_deleted') or chess['uiStatus'] not in (1,3):raise Rejected('Position flag is locked')
        event=data['mEventData'].get(str(chess['uiCurEventId']))
        row=cfg.get('DLCEvent',event['uiEventCfgId']) if event else None
        if not chess['vEventChain'] or (row and row['m_EventTypeID'] in (308,310)):
            changes=unlock_neighbors(data,last,ctx)
            if changes:ctx.setdefault('dlc_push',[]).append((20358,{'uiMapId':mid,'vChess':changes}))
    position['uiLastOperateChess']=last
    data['_position']=position;us.mark()
    return proto2.enc_wrap(30918,{}),'DLC position saved'


def pushes(op,ctx):
    result=[]
    items=ctx.pop('dlc_items',[])
    if items:result.extend(builders.reward_pushes(items))
    import dlc_wire
    for mid,fields in ctx.pop('dlc_push',[]):
        body=dlc_wire.encode(mid,fields) if str(mid) in dlc_wire.schemas()['sc'] else proto2.enc_wrap(mid,fields)
        result.append((mid,body,'DLC runtime update'))
    return result


@guarded(30925)
def h_pass_rewards(ctx):
    import dlc_season
    return dlc_season.claim(ctx)


HANDLERS={30901:h_init,30903:h_event,30905:h_cards,30907:h_upgrade,
          30909:h_plan,30911:h_save_plan,30917:h_position,30919:h_card_choices,
          30921:h_item_choices,30923:h_item_select,30925:h_pass_rewards}


def advanced(op):
    def handler(ctx):
        import dlc_advanced
        import dlc_bosses
        if op in dlc_bosses.HANDLERS:return dlc_bosses.HANDLERS[op](ctx)
        return {30933:dlc_advanced.h_shop_enter,30939:dlc_advanced.h_unlock,
                30941:dlc_advanced.h_tower_sweep,30943:dlc_advanced.h_secret_sweep,
                30945:dlc_advanced.h_book_claim}[op](ctx)
    return handler


HANDLERS.update({op:advanced(op) for op in (30913,30915,30927,30929,30931,30933,30935,30937,30939,30941,30943,30945)})
