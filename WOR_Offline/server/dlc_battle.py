"""DLC battle reservations and exactly-once settlement through native stage RPCs."""
import copy
import os

import dlc_config as cfg
import dlc_runtime as R
import gamedata
import proto2
import union_state as us
from sdp import T_SBEG


def enabled():
    return os.environ.get('WOR_DLC_MAP_RUNTIME','0')=='1'


def battle_config(event,row,stage=0,fields=None):
    kind=row['m_EventTypeID']
    if event.get('_storyBattle'):
        return {'stage':event['_storyBattle']['stage'],'difficulty':[],'rewards':[],'story':True}
    values=[int(value) for value in row['m_EventParameter'].split(',') if value]
    if kind==108:
        import dlc_advanced
        return dlc_advanced.secret_battle(event,row,stage)
    if kind in (105,106):
        import dlc_bosses
        return dlc_bosses.battle(event,row,fields or {})
    if kind==101:return {'stage':values[0],'difficulty':[],'rewards':[]}
    if kind==102:return {'stage':values[0],'difficulty':values[1:],'rewards':[]}
    if kind==104:
        entry=cfg.get('DLC104FightEvent',values[0])
        if not entry:raise R.Rejected('Missing direct battle configuration')
        stage=entry['m_StageID']
        if not stage:raise R.Rejected('Direct battle has no configured stage')
        return {'stage':stage,'difficulty':[],'rewards':[],
                'winEvent':entry['m_WinEvent'],'loseEvent':entry['m_LoseEvent']}
    if kind==103:
        import dlc_advanced
        return dlc_advanced.tower_battle(event,row,stage)
    raise R.Rejected('Unsupported DLC battle event')


def request_heroes(fields,team_id):
    selected=[];formation=[]
    for field in R.vector(fields,2):
        if field.typ!=T_SBEG:raise R.Rejected('Invalid native hero formation')
        member={item.tag:item for item in field.value}
        hero=R.number(member,0)
        if hero in selected or not gamedata.hero(hero):raise R.Rejected('Unowned or duplicated battle hero')
        selected.append(hero)
        squad=R.number(member,1,1);lord=R.number(member,2)
        if squad not in (1,2) or not 0<=lord<=5:raise R.Rejected('Invalid native squad position')
        formation.append((hero,squad,lord))
    if not selected:
        formation=[item for item in gamedata.team(team_id)[1] if item[0]]
        selected=[int(item[0]) for item in formation]
    if len(set(selected))!=len(selected) or any(not gamedata.hero(hero) for hero in selected):
        raise R.Rejected('Invalid saved battle formation')
    if not selected:raise R.Rejected('No heroes selected for DLC battle')
    return selected,formation


@R.guarded(10603)
def start(ctx):
    if not enabled():raise R.Rejected('DLC map runtime is not enabled')
    import dlc_season
    dlc_season.require_exploration()
    fields=R.top(ctx)
    mid=R.number(fields,27);eid=R.number(fields,28);stage=R.number(fields,0)
    data,chess,event,row=R.resolve_event(mid,eid)
    if event['uiEventStatus'] in (R.LOCKED,R.COMPLETED):raise R.Rejected('Battle event is not active')
    config=battle_config(event,row,stage,fields)
    if config['stage']!=stage or not cfg.get('Stage',stage):raise R.Rejected('Battle stage does not match event')
    auto=R.number(fields,6)
    if R.number(fields,11)!=0 or auto not in (0,1):raise R.Rejected('Unsupported DLC background battle or auto count')
    requested=[int(item.value) for item in R.vector(fields,14)]
    if sorted(requested)!=sorted(config['difficulty']):raise R.Rejected('Battle difficulty entries do not match event')
    tid=R.number(fields,1,1)
    heroes,formation=request_heroes(fields,tid)
    if auto:
        import dlc_replay
        dlc_replay.validate(stage,config,heroes,formation)
    fights=gamedata.hero_fights(heroes)
    if len(fights)!=len(heroes):raise R.Rejected('Battle hero attributes unavailable')
    runtime=R.state()
    pending=runtime.setdefault('pendingBattles',{})
    signature={'request':ctx['cs'].hex(),'seq':int(ctx.get('seq',0))}
    previous=pending.get(str(event.get('_pendingFight',0)))
    if previous and not previous.get('settled') and previous.get('signature')==signature:
        return bytes.fromhex(previous['startBody']),'DLC repeated battle reservation'
    if event.get('_pendingFight'):
        previous=pending.get(str(event['_pendingFight']))
        if previous and not previous.get('settled'):
            previous['abandoned']=True;previous['settled']=True
    uid=max(100000000,int(runtime.get('fightCounter',us.now()%900000000))+1)
    while str(uid) in pending:uid+=1
    runtime['fightCounter']=uid
    mode=R.number(fields,4)
    if mode not in (0,1):raise R.Rejected('Invalid practice mode')
    practice=bool(mode)
    if practice and auto:raise R.Rejected('DLC auto replay cannot be used as practice')
    cost=[]
    energy=config.get('energy',row['m_ConsumeEnergy'])
    if energy and not practice and not config.get('story'):
        cost=[(int(cfg.value('uiDLCEnergyItemID')),energy)]
    R.charge(cost,ctx)
    import handlers
    lord,lord_levels=handlers._apply_team_battle_context(fights,formation,us.my_uid())
    deck=[{'iID':base,'iNum':runtime['cards'][str(base)]} for base in runtime['cardPlan'] if base]
    info={'iStageId':stage,'iRoleUid':us.my_uid(),'uiRoleZoneId':us.my_zone(),
          'iFightUid':uid,'iTeamId':tid,'vHeroFight':fights,'uiDLCMapId':mid,'uiDLCEventId':eid,
          'vDLCCardDeck':deck,'vDifficultyEntryId':config['difficulty'],
          'iTeamPower':sum(int(hero.get('iPower',0)) for hero in fights),
          'iPractice':proto2.force0(int(practice)),'mmLordSkill':lord,'mmLordSkillLevel':lord_levels}
    if auto:info.update(bAutoFight=1,iAutoFightUseNum=1)
    if config.get('smallBoss'):
        info['stBossData']={'iBossTotalHp':config['totalHp'],'iBossRemainHp':config['remainHp']}
    if config.get('multiplicities'):info['mDifficultyEntryIdNum']=config['multiplicities']
    body=proto2.enc_wrap(10604,{'iId':stage,'stInfo':info,'iChapterTeamId':tid,'iDeployNum':len(fights)})
    record={'map':mid,'event':eid,'stage':stage,'uid':us.my_uid(),'season':cfg.season(us.now())['m_SeasonID'],
            'practice':practice,'heroes':heroes,'formation':copy.deepcopy(formation),
            'cards':copy.deepcopy(deck),'started':us.now(),
            'config':config,'signature':signature,'settled':False,'startBody':body.hex(),'auto':bool(auto)}
    if config.get('smallBoss') or config.get('finalBoss'):
        import dlc_bosses
        record['snapshot']=dlc_bosses.snapshot(formation,deck,config.get('multiplicities',{}),fights)
    pending[str(uid)]=record
    if config.get('tower') and not practice:
        import dlc_quests
        dlc_quests.count('towerChallenges')
    event['_pendingFight']=uid
    event['uiEventStatus']=R.RUNNING
    ctx['fight']={'stage':stage,'heroes':heroes,'uid':uid,'scene':0,'dlc':True,'auto':bool(auto)}
    R.emit_event(data,event,ctx);us.mark()
    return body,'DLC battle reserved: stage=%d fight=%d'%(stage,uid)


def recover_interrupted(ctx,data):
    active=(ctx.get('fight') or {})
    current=active.get('uid') if active.get('dlc') else None
    pending=R.state().get('pendingBattles',{})
    for event in data['mEventData'].values():
        uid=event.get('_pendingFight')
        if not uid or uid==current:continue
        record=pending.get(str(uid))
        if record and not record.get('settled'):
            record.update(settled=True,abandoned=True,interruptedAt=us.now())
        event.pop('_pendingFight',None)
        if event['uiEventStatus']==R.RUNNING and not event.get('_storyBattle'):
            event['uiEventStatus']=R.ACTIVE
        us.mark()


@R.guarded(10605)
def finish(ctx):
    fields=R.top(ctx)
    if R.number(fields,2)!=0:raise R.Rejected('Invalid DLC battle scene')
    payload=fields.get(1)
    if not payload or payload.typ!=T_SBEG:raise R.Rejected('Missing battle settlement')
    values={item.tag:item for item in payload.value}
    uid=R.number(values,8);stage=R.number(values,0);score=R.number(values,1)
    record=R.state().get('pendingBattles',{}).get(str(uid))
    if not record or record.get('uid')!=us.my_uid() or record['stage']!=stage:
        raise R.Rejected('Unknown or mismatched DLC battle reservation')
    if record.get('settled'):raise R.Rejected('DLC battle already settled')
    if record['season']!=cfg.season(us.now())['m_SeasonID']:raise R.Rejected('DLC battle season expired')
    if score not in (0,1,2,3) or bool(R.number(values,16))!=record['practice']:
        raise R.Rejected('Invalid score or training flag')
    data,chess,event,row=R.resolve_event(record['map'],record['event'])
    if event.get('_pendingFight')!=uid:raise R.Rejected('DLC battle reservation was superseded')
    rewards=[];extras={}
    if not record['practice']:
        config=record['config']
        if config.get('smallBoss'):
            import dlc_bosses
            rewards,extras=dlc_bosses.settle_small(data,chess,event,row,record,values,ctx)
        elif config.get('finalBoss'):
            import dlc_bosses
            rewards,extras=dlc_bosses.settle_final(data,event,record,score,ctx)
        elif config.get('story'):
            branch=event.pop('_storyBattle')
            target=branch['win'] if score>0 else branch['lose']
            if not cfg.get('DLCStory',target):raise R.Rejected('Battle story result unavailable')
            event['uiEventParam']=target;event['vEventParam'].append(target)
            event['vIdNumEventParam']=[];event['uiEventStatus']=R.RUNNING
            R.emit_event(data,event,ctx)
        elif 'winEvent' in config:
            target=config['winEvent'] if score>0 else config['loseEvent']
            if target:R.append_event(data,chess,target)
            R.complete_event(data,chess,event,ctx)
        elif score>0:
            rewards=config['rewards'];R.reward(rewards,ctx)
            if config.get('secret'):
                import dlc_advanced
                dlc_advanced.secret_win(data,chess,event,row,stage,ctx)
            elif config.get('tower'):
                import dlc_advanced
                dlc_advanced.tower_win(data,chess,event,row,stage,ctx)
            else:R.complete_event(data,chess,event,ctx)
        else:
            event['uiEventStatus']=R.ACTIVE;R.emit_event(data,event,ctx)
    if record['practice']:
        event['uiEventStatus']=R.ACTIVE;R.emit_event(data,event,ctx)
    record.update(settled=True,score=score,finished=us.now(),rewards=rewards)
    import dlc_replay
    replay_saved=dlc_replay.capture(record,uid,values,ctx)
    if replay_saved:extras.update(iEverCanAutoChallenge=1,bSweepValid=proto2.force0(0))
    event.pop('_pendingFight',None)
    us.mark()
    return proto2.enc_wrap(10606,{'stSC':{'iStageId':stage,'iScore':proto2.force0(score),
                             'vReward':[{'iID':iid,'iNum':num} for iid,num in rewards],**extras}}),'DLC battle settled'


def wrap_start(previous):
    def handler(ctx):
        fields=R.top(ctx)
        if R.number(fields,27) or R.number(fields,28) or is_dlc_stage(R.number(fields,0)):return start(ctx)
        return previous(ctx)
    return handler


def wrap_finish(previous):
    def handler(ctx):
        fields=R.top(ctx);payload=fields.get(1)
        if payload and payload.typ==T_SBEG:
            values={item.tag:item for item in payload.value}
            uid=R.number(values,8)
            root=us.dungeon().get('dlc',{}).get('runtimeV1',{})
            if str(uid) in root.get('pendingBattles',{}) or is_dlc_stage(R.number(values,0)) or (ctx.get('fight') or {}).get('dlc'):
                return finish(ctx)
        return previous(ctx)
    return handler


def is_dlc_stage(stage):
    return 8600000<=stage<8700000


def install_replays(handlers):
    import dlc_replay
    handlers[10611]=dlc_replay.wrap(handlers[10611],dlc_replay.read)
    handlers[10613]=dlc_replay.wrap(handlers[10613],dlc_replay.upload)
