"""DLC boss reservations, bounded damage, personal records and earned claims."""
import copy
from functools import lru_cache

import dlc_config as cfg
import dlc_runtime as R
import dlc_season
import dlc_wire
import gamedata
import proto2
import union_state as us
from sdp import T_MAP,T_POS,T_SBEG


def boss_config(row):
    name='DLC105BossBase' if row['m_EventTypeID']==105 else 'DLC106FinalBossBase'
    bid=int(row['m_EventParameter'])
    result=cfg.extension(name,bid) or cfg.get(name,bid)
    if not result:raise R.Rejected('Missing DLC boss configuration')
    return result


@lru_cache(maxsize=None)
def stage_hp(stage):
    config=cfg.get('Stage',stage)
    if not config:raise R.Rejected('Missing boss stage')
    waves=[wave for wave in cfg.rows('StageWave') if wave['m_WaveId']==config['m_StageWaveId']
           and wave['m_MonsterNum'] and cfg.get('Unit',wave['m_MonsterId'])
           and cfg.get('Unit',wave['m_MonsterId'])['m_HealthBarType']==2]
    if len(waves)!=1 or waves[0]['m_MonsterNum']!=1:
        raise R.Rejected('Boss stage must identify a single main boss health bar')
    unit=waves[0]['m_MonsterId'];level=config['m_StageLv']
    growth=sorted((entry for entry in cfg.rows('EnemyGrowing') if entry['m_ID']==unit),
                  key=lambda entry:entry['m_Level'])
    lower=next((entry for entry in reversed(growth) if entry['m_Level']<=level),None)
    upper=next((entry for entry in growth if entry['m_Level']>level),None)
    if not lower:raise R.Rejected('Missing boss health growth')
    hp=dict(lower['m_Attributes']).get(7,0)
    if upper:
        high=dict(upper['m_Attributes']).get(7,hp)
        delta=upper['m_Level']-lower['m_Level']
        # GrowingData interpolates using 12-bit Fix64 and floors the added stat.
        slope=(high-hp)*4096//delta
        hp+=slope*(level-lower['m_Level'])//4096
    correction=cfg.get('UnitAttributeCorrect',stage,unit)
    if correction and any(attribute[0]==7 for attribute in correction['m_Attributes']):
        raise R.Rejected('Boss health override needs explicit interpretation')
    if hp<=0:raise R.Rejected('Boss health is not positive')
    return unit,hp


def initialize_small(event,row):
    if event.get('vEventParamLong'):return
    boss=boss_config(row)
    _,hp=stage_hp(boss['m_StageID'])
    event['vEventParamLong']=[0 if event['uiEventStatus']==R.COMPLETED else hp,hp]
    if not event['vEventParam']:event['vEventParam']=[0,0]


def int_map(fields,tag):
    field=fields.get(tag)
    if field is None:return {}
    if field.typ!=T_MAP:raise R.Rejected('Expected difficulty multiplicity map')
    count,values=field.value
    if count>100 or len(values)!=count*2:raise R.Rejected('Invalid difficulty multiplicity map')
    result={}
    for key,value in zip(values[::2],values[1::2]):
        if key.typ!=T_POS or value.typ!=T_POS or key.value in result:
            raise R.Rejected('Invalid or repeated difficulty multiplicity')
        result[int(key.value)]=int(value.value)
    return result


def snapshot(formation,cards,multiplicities,fights=()):
    by_id={int(hero['iHeroId']):hero for hero in fights}
    heroes=[]
    for member in formation:
        hero=dict(gamedata.hero(member[0]) or {})
        hero.update(by_id.get(member[0],{}))
        heroes.append({'uiHeroUid':member[0],'uiBaseId':int(hero.get('iBaseId',0)),
            'uiSkinId':int(hero.get('iSkinId',0)),'uiStarLevel':int(hero.get('iStarLevel',0)),
            'uiAwakeningFlag':int(hero.get('iAwakeningFlag',0)),'uiLevel':int(hero.get('iLevel',0)),
            'uiSublimLevel':int(hero.get('iSublimLevel',0)),
            'iSquadId':member[1] if len(member)>1 else 1,'iLordPosition':member[2] if len(member)>2 else 0})
    return {'vHero':heroes,'vCardDeck':[{'uiBaseId':card['iID'],'uiLevel':card['iNum']} for card in cards],
            'mDifficultyEntryIdNum':copy.deepcopy(multiplicities)}


def battle(event,row,fields):
    boss=boss_config(row);stage=boss['m_StageID']
    if row['m_EventTypeID']==105:
        initialize_small(event,row)
        remain,total=event['vEventParamLong']
        if remain<=0:raise R.Rejected('DLC small boss is defeated')
        return {'stage':stage,'difficulty':[int(value) for value in boss['m_ShowDifficulty'].split(';') if value],
                'rewards':[],'smallBoss':boss['m_ID'],'remainHp':remain,'totalHp':total}
    source=cfg.extensions().get('DLC106FinalBossDifficulty')
    entries={entry['m_DifficultyID']:entry for entry in (source['rows'] if source else cfg.rows('DLC106FinalBossDifficulty'))
             if entry['m_ID']==boss['m_ShowDifficulty']}
    requested=[int(field.value) for field in R.vector(fields,14) if field.typ==T_POS]
    if len(requested)!=len(R.vector(fields,14)) or len(set(requested))!=len(requested):
        raise R.Rejected('Invalid or repeated boss difficulty entry')
    fixed=boss.get('m_MonsterDifficulty',0)
    selected=[did for did in requested if did!=fixed]
    if len(selected)>boss['m_MaxChooseDifficultyNum'] or (fixed and fixed not in requested):
        raise R.Rejected('Invalid final boss fixed entry or selection count')
    unlocked=us.dungeon()['dlc'].get('finalBossUnlockedDifficulty',{}).get(str(boss['m_ID']),[])
    teams=set();bonus=0
    for did in requested:
        entry=entries.get(did);difficulty=cfg.get('Difficulty',did)
        if not difficulty:raise R.Rejected('Unknown final boss entry')
        if did==fixed:continue
        if not entry:raise R.Rejected('Unknown final boss optional entry')
        if entry.get('m_UnlockItem') and did not in unlocked:raise R.Rejected('Final boss entry is not permanently unlocked')
        if entry.get('m_UnlockStageID'):
            if not any(item['uiEventStatus']==R.COMPLETED and item['uiEventCfgId']==entry['m_UnlockStageID']
                       for item in R.active_map()[1]['mEventData'].values()):
                raise R.Rejected('Final boss legacy entry prerequisite is not complete')
        team=difficulty['m_TeamID']
        if team and team in teams:raise R.Rejected('Conflicting final boss entry group')
        if team:teams.add(team)
        bonus+=entry['m_BuffPlusScore']
    multiplicities=int_map(fields,23)
    fixed_row=cfg.get('Difficulty',fixed) if fixed else None
    level=multiplicities.get(fixed,1)
    limit=max(1,fixed_row['m_SRPGExtensionTimesLimit']) if fixed_row else 1
    if set(multiplicities)-{fixed} or not 1<=level<=limit:
        raise R.Rejected('Invalid final boss level multiplicity')
    base=boss['m_BasicScore']+(level-1)*int(fixed_row['m_AttackParam'] if fixed_row else 0)
    return {'stage':stage,'difficulty':requested,'rewards':[],'finalBoss':boss['m_ID'],
            'potentialScore':base*(100+bonus)//100,'multiplicities':multiplicities,'bossLevel':level}


def remaining_hp(values,config):
    field=values.get(15)
    if not field or field.typ!=T_SBEG:raise R.Rejected('Missing DLC boss health settlement')
    boss={item.tag:item for item in field.value}
    total=R.number(boss,3);remain=R.number(boss,4)
    if total!=config['totalHp'] or not 0<=remain<=config['remainHp']:
        raise R.Rejected('DLC boss health does not match reservation')
    return remain


def settle_small(data,chess,event,row,record,values,ctx):
    config=record['config'];remain=remaining_hp(values,config)
    if event['vEventParamLong']!=[config['remainHp'],config['totalHp']]:
        raise R.Rejected('DLC small boss reservation health was superseded')
    boss=boss_config(row);total=config['totalHp'];damage=config['remainHp']-remain
    event['vEventParamLong']=[remain,total]
    root=dlc_season.activate(cfg.season(us.now()))
    root.setdefault('bossDamage',{})[str(boss['m_ID'])]=total-remain
    root.setdefault('smallBossDmg',{})[str(boss['m_ID'])]=(total-remain)*10000//total
    event['_challengeCount']=event.get('_challengeCount',0)+1
    event['_lastDamageRatio']=damage*10000//total
    if damage>event.get('_bestSingleDamage',-1):
        event['_bestSingleDamage']=damage;event['_bestSnapshot']=copy.deepcopy(record.get('snapshot',{}))
    rewards=[];claimed=event['vEventParam'][0] if event['vEventParam'] else 0
    for index,part in enumerate(filter(None,boss['m_SelfHPReward'].split(';')),1):
        percent,group=map(int,part.split(','))
        if index>claimed and remain*100<=total*percent:
            import dlc_events
            rewards.extend(dlc_events.drop_rewards('%d,1'%group));claimed=index
    while len(event['vEventParam'])<2:event['vEventParam'].append(0)
    event['vEventParam'][0]=claimed
    R.reward(rewards,ctx);dlc_season.push(ctx)
    if not remain:R.complete_event(data,chess,event,ctx)
    else:event['uiEventStatus']=R.ACTIVE;R.emit_event(data,event,ctx)
    record['damage']=damage
    return rewards,{}


def settle_final(data,event,record,score,ctx):
    root=dlc_season.activate(cfg.season(us.now()))
    bid=str(record['config']['finalBoss'])
    result=record['config']['potentialScore'] if score>0 else 0
    history=root.setdefault('finalBossRecords',{}).setdefault(bid,{'bestScore':0,'reports':[]})
    previous=history['bestScore']
    if result>previous:
        history.update(bestScore=result,finishTime=us.now(),difficulty=record['config']['difficulty'],
                       snapshot=copy.deepcopy(record.get('snapshot',{})))
    history['reports'].append({'uiChallengeTime':record['started'],'ulScore':result,
        'uiFinishTime':us.now(),'vDifficulty':record['config']['difficulty'],
        'stSnapshot':copy.deepcopy(record.get('snapshot',{}))})
    history['reports']=history['reports'][-50:]
    event['uiEventStatus']=R.ACTIVE;R.emit_event(data,event,ctx)
    return [],{'mCommonScore':{3:result},'vDifficultyEntryId':record['config']['difficulty'],
               'mDifficultyEntryIdNum':record['config']['multiplicities']}


def event_at(mid,eid,kind):
    _,data=R.active_map()
    event=data['mEventData'].get(str(eid))
    if mid!=data['uiMapId'] or not event:raise R.Rejected('Unknown DLC boss event')
    row=cfg.get('DLCEvent',event['uiEventCfgId'])
    chess=data['mChess'][str(event['uiChessId'])]
    if row['m_EventTypeID']!=kind or chess.get('_deleted') or chess['uiStatus'] not in (1,3):
        raise R.Rejected('DLC boss event is not reachable')
    if event['uiEventStatus']==R.LOCKED or (event['uiEventStatus']!=R.COMPLETED and chess['uiCurEventId']!=eid):
        raise R.Rejected('DLC boss event is locked')
    return data,event,row,boss_config(row)


def parameters(event):
    while len(event['vEventParam'])<2:event['vEventParam'].append(0)
    return event['vEventParam']


@R.guarded(30913)
def h_small_rank(ctx):
    fields=R.top(ctx);mid=R.number(fields,0);eid=R.number(fields,1)
    data,event,row,boss=event_at(mid,eid,105);initialize_small(event,row)
    remain,total=event['vEventParamLong'];ratio=(total-remain)*10000//total
    rank=[]
    if us.union()['id'] and (ratio or event.get('_challengeCount')):
        rank=[{'stRole':{'iUid':us.my_uid(),'iZoneId':us.my_zone()},'uiDamageHpRatio':ratio,
               'uiSingleDmgRatio':event.get('_bestSingleDamage',0)*10000//total,'sRoleName':us.my_name(),
               'uiRoleLevel':us.my_level(),'uiChallengeCount':event.get('_challengeCount',0),
               'stSnapshot':event.get('_bestSnapshot',{})}]
    # A local server has no external guild contributions; this counter is earned locally.
    total_items=us.dungeon()['dlc'].get('guildAccItems',{}).get(str(boss['m_GuildRewardItemID']),0) if us.union()['id'] else 0
    return dlc_wire.encode(30914,{'uiEventId':eid,'vRank':rank,'uiAccItemTotal':proto2.force0(total_items)}),'DLC small boss local rank'


def final_history(boss):
    root=dlc_season.activate(cfg.season(us.now()))
    return root.get('finalBossRecords',{}).get(str(boss['m_ID']),{'bestScore':0,'reports':[]})


@R.guarded(30927)
def h_final_rank(ctx):
    fields=R.top(ctx);mid=R.number(fields,0);eid=R.number(fields,1);kind=R.number(fields,2)
    data,event,row,boss=event_at(mid,eid,106)
    if kind not in (1,2,3):raise R.Rejected('Unknown DLC final boss rank type')
    history=final_history(boss);score=history['bestScore']
    union=us.union();guild_score=score if union['id'] else 0
    profile={'stRole':{'iUid':us.my_uid(),'iZoneId':us.my_zone()},'sName':us.my_name(),'iLevel':us.my_level()}
    rank=[{'stProfile':profile,'uiUnionId':union['id'],'sUnionName':union['name'],
           'uiRank':1,'ulScore':score,'uiFinishTime':history.get('finishTime',0),
           'vDifficulty':history.get('difficulty',[]),'stSnapshot':history.get('snapshot',{})}] if score else []
    ranked=bool(score and (kind==1 or union['id']))
    if not ranked:rank=[]
    return dlc_wire.encode(30928,{'uiMapId':mid,'uiEventId':eid,'uiRankType':kind,'vRank':rank,
        'uiSelfRank':proto2.force0(1 if ranked else 0),'ulSelfScore':proto2.force0(score if ranked else 0),
        'ulGuildScore':proto2.force0(guild_score),'ulGuildRewardScore':proto2.force0(guild_score),
        'uiSelfFinishTime':proto2.force0(history.get('finishTime',0) if ranked else 0)}),'DLC final boss earned local rank'


@R.guarded(30931)
def h_reports(ctx):
    fields=R.top(ctx);mid=R.number(fields,0);eid=R.number(fields,1)
    data,event,row,boss=event_at(mid,eid,106)
    return dlc_wire.encode(30932,{'uiMapId':mid,'uiEventId':eid,
        'vFightReport':final_history(boss)['reports']}),'DLC final boss local fight reports'


@R.guarded(30929)
def h_final_claim(ctx):
    fields=R.top(ctx);mid=R.number(fields,0);eid=R.number(fields,1);kind=R.number(fields,2)
    data,event,row,boss=event_at(mid,eid,106)
    if kind not in (1,2):raise R.Rejected('Unknown DLC final boss reward type')
    if kind==2 and not us.union()['id']:raise R.Rejected('DLC guild reward requires guild membership')
    score=final_history(boss)['bestScore'];params=parameters(event);rewards=[]
    if kind==1:
        rows=sorted((entry for entry in cfg.rows('DLC106FinalBossReward') if entry['m_ID']==boss['m_RewardID']),
                    key=lambda entry:entry['m_Score'])
        earned=[entry for entry in rows if params[0]<entry['m_Score']<=score]
        if not earned:raise R.Rejected('No earned unclaimed personal boss reward')
        for entry in earned:rewards.extend(cfg.pairs(entry['m_Reward']))
        params[0]=earned[-1]['m_Score']
    else:
        import dlc_events
        for index,part in enumerate(filter(None,boss['m_GuildReward'].split(';')),1):
            threshold,group=map(int,part.split(','))
            if index>params[1] and score>=threshold:
                rewards.extend(dlc_events.drop_rewards('%d,1'%group));params[1]=index
        if not rewards:raise R.Rejected('No earned unclaimed guild boss reward')
    R.reward(rewards,ctx);R.emit_event(data,event,ctx);us.mark()
    return dlc_wire.encode(30930,{'uiMapId':mid,'uiEventId':eid,'uiRewardType':kind,
        'vReward':[{'iID':iid,'iNum':num} for iid,num in rewards],
        'ulGuildScore':score if us.union()['id'] else 0,
        'ulGuildRewardScore':score if us.union()['id'] else 0}),'DLC earned final boss rewards claimed'


@R.guarded(30915)
def h_small_claim(ctx):
    fields=R.top(ctx);mid=R.number(fields,0);eid=R.number(fields,1)
    if R.number(fields,2)!=1:raise R.Rejected('Unknown small boss reward type')
    if not us.union()['id']:raise R.Rejected('DLC guild reward requires guild membership')
    data,event,row,boss=event_at(mid,eid,105)
    earned=us.dungeon()['dlc'].get('guildAccItems',{}).get(str(boss['m_GuildRewardItemID']),0)
    params=parameters(event);rewards=[]
    import dlc_events
    for index,part in enumerate(filter(None,boss['m_GuildReward'].split(';')),1):
        threshold,group=map(int,part.split(','))
        if index>params[1] and earned>=threshold:
            rewards.extend(dlc_events.drop_rewards('%d,1'%group));params[1]=index
    if not rewards:raise R.Rejected('No earned unclaimed small boss guild reward')
    R.reward(rewards,ctx);R.emit_event(data,event,ctx);us.mark()
    return dlc_wire.encode(30916,{}),'DLC earned small boss guild rewards claimed'


HANDLERS={30913:h_small_rank,30915:h_small_claim,30927:h_final_rank,30929:h_final_claim,30931:h_reports}


def role_progress():
    root=dlc_season.activate(cfg.season(us.now()))
    return {'uiSeasonId':root['season'],'uiSeasonRankId':root['seasonRankId'],
            'mapSmallBossDamageRatio':{int(key):value for key,value in root.get('smallBossDmg',{}).items()},
            'mapFinalBossScore':{int(key):value['bestScore'] for key,value in root.get('finalBossRecords',{}).items()}}


def member_request(ctx):
    fields=R.top(ctx);sid=R.number(fields,0);mid=R.number(fields,1)
    season,data=R.active_map()
    if sid!=season['m_SeasonID'] or mid!=data['uiMapId']:raise R.Rejected('DLC member season or map does not match')
    return fields,sid,mid


@R.guarded(30935)
def h_members(ctx):
    fields,sid,mid=member_request(ctx)
    union=us.union();members=[]
    if union['id']:
        scores=role_progress()['mapFinalBossScore']
        members=[{'stProfile':{'stRole':{'iUid':us.my_uid(),'iZoneId':us.my_zone()},
                    'sName':us.my_name(),'iLevel':us.my_level()},'uiPost':union['post'],'stDLCData':role_progress(),
                  'mapFinalBossUnionRank':{key:1 for key,value in scores.items() if value},
                  'mapFinalBossUnionScore':scores}]
    return dlc_wire.encode(30936,{'uiSeasonId':sid,'uiMapId':mid,'uiUnionId':proto2.force0(union['id']),
        'vMember':members}),'DLC locally recorded guild participants'


@R.guarded(30937)
def h_member_detail(ctx):
    fields,sid,mid=member_request(ctx)
    role=fields.get(2)
    if not role or role.typ!=T_SBEG:raise R.Rejected('DLC member role missing')
    values={item.tag:item for item in role.value}
    if R.number(values,0)!=us.my_zone() or R.number(values,1)!=us.my_uid() or not us.union()['id']:
        raise R.Rejected('DLC member has no local recorded data')
    season,data=R.active_map();small={};final={}
    for event in data['mEventData'].values():
        row=cfg.get('DLCEvent',event['uiEventCfgId'])
        if row['m_EventTypeID'] not in (105,106):continue
        chess=data['mChess'][str(event['uiChessId'])]
        status=0 if chess.get('_deleted') or chess['uiStatus'] not in (1,3) else 2 if event['uiEventStatus']==R.COMPLETED else 1
        (small if row['m_EventTypeID']==105 else final)[int(row['m_EventParameter'])]=status
    runtime=R.state()
    deck=[R.card(base,runtime['cards'][str(base)]) for base in runtime['cardPlan'] if base]
    return dlc_wire.encode(30938,{'uiSeasonId':sid,'uiMapId':mid,'stDetail':{
        'stDLCData':role_progress(),'vCardPlan':deck,'mapSmallBossStatus':small,'mapFinalBossStatus':final}}), 'DLC recorded member detail'


HANDLERS.update({30935:h_members,30937:h_member_detail})
