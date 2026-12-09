"""DLC event transitions, persistent shop stock, and server-owned dice results."""
import random
import re
from datetime import datetime

import dlc_config as cfg
import gamedata
import proto2
import union_state as us


def core():
    import dlc_runtime
    return dlc_runtime


def integers(text):
    return [int(value) for value in re.split('[;,]',str(text)) if value.strip()]


def roll(goal,probability,rng=random):
    face=int(cfg.value('uiDLCDiceFace','20'))
    if not 1<goal<=face or not 0<=probability<=100:raise core().Rejected('Invalid configured dice rule')
    success=rng.randrange(100)<probability
    return rng.randint(goal,face) if success else rng.randint(1,goal-1),success


def push_dice(data,event,point,success,ctx):
    ctx.setdefault('dlc_push',[]).append((20362,{'uiMapId':data['uiMapId'],
        'uiEventId':event['uiEventId'],'uiDiceNum':point,'bSuccess':proto2.force0(int(success))}))


def story(row,event,params,ctx):
    R=core()
    if event.get('_storyBattle'):raise R.Rejected('Story battle must be settled before continuing')
    story_id=event['uiEventParam'] or (event['vEventParam'][-1] if event['vEventParam'] else 0)
    entry=cfg.get('DLCStory',story_id)
    if not entry:raise R.Rejected('Story configuration unavailable')
    option=params[0][0] if len(params)==1 else 1
    if not 1<=option<=4:raise R.Rejected('Invalid story option')
    values=integers(entry['m_Option%dParameter'%option])
    if not values:raise R.Rejected('Story option is not configured')
    kind=values[0]
    costs=cfg.option_costs('DLCStory',story_id,option,entry)
    rewards=cfg.pairs(entry['m_StoryReward'])
    if kind==1:
        if len(values)!=2 or not cfg.get('DLCStory',values[1]):raise R.Rejected('Missing story destination')
    elif kind in (2,3):
        expected=4 if kind==2 else 5
        if len(values)!=expected:raise R.Rejected('Invalid story branch parameters')
        if not all(cfg.get('DLCStory',target) for target in values[-2:]):raise R.Rejected('Story result unavailable')
        if kind==2 and not cfg.get('Stage',values[1]):raise R.Rejected('Story battle stage unavailable')
    elif kind!=4:raise R.Rejected('Unknown story option type')
    R.charge(costs,ctx)
    visited=us.dungeon()['dlc'].setdefault('visitedStoryIds',[])
    if story_id not in visited:visited.append(story_id)
    claimed=event.setdefault('_storyRewards',[])
    if story_id not in claimed:
        R.reward(rewards,ctx);claimed.append(story_id)
    event['uiEventStatus']=R.RUNNING
    event['uiEventParam']=story_id
    if kind==1:
        event['uiEventParam']=values[1];event['vEventParam'].append(values[1])
        event['vIdNumEventParam']=[]
    elif kind==2:
        event['_storyBattle']={'stage':values[1],'win':values[-2],'lose':values[-1]}
        event['vIdNumEventParam']=[{'iID':2,'iNum':values[1],'iParam':option}]
    elif kind==3:
        point,success=roll(values[1],values[2])
        target=values[-2] if success else values[-1]
        event['uiEventParam']=target;event['vEventParam'].append(target)
        event['vIdNumEventParam']=[{'iID':3,'iNum':point,'iParam':option}]
        data=R.active_map()[1]
        push_dice(data,event,point,success,ctx)
    return kind==4


def dice(data,chess,event,row,params,cost,ctx):
    R=core()
    entry=cfg.get('DLC401DiceEvent',int(row['m_EventParameter']))
    if not entry:raise R.Rejected('Dice configuration unavailable')
    if event.get('_diceResult'):
        point,success,target=event['_diceResult']
    else:
        point,success=roll(entry['m_GoalNum'],entry['m_GoalNumProbability'])
        target=entry['m_WinEvent'] if success else entry['m_LoseEvent']
        if target and not cfg.get('DLCEvent',target):raise R.Rejected('Missing dice outcome event')
        R.charge(cost,ctx)
        event['_diceResult']=[point,success,target]
    if target:R.append_event(data,chess,target)
    push_dice(data,event,point,success,ctx)
    R.complete_event(data,chess,event,ctx)


def shelves(shop_id):
    shop=cfg.get('DLC308CardShop',shop_id)
    if not shop:raise core().Rejected('Shop configuration unavailable')
    shelf_id=int(shop['m_ShelfID'])
    return sorted((row for row in cfg.rows('DLC308CardShopShelf') if row['m_ShelfID']==shelf_id),
                  key=lambda row:row['m_ShopCloumnsID'])


def shop_state(event,shop_id):
    rows=shelves(shop_id)
    if not rows:raise core().Rejected('Shop has no configured shelves')
    stock=event.setdefault('_shopStock',{})
    for row in rows:
        key=str(row['m_ShopCloumnsID'])
        if key not in stock:
            discount=10000
            if row['m_Discount']:
                options=row['m_Discount']
                if any(len(pair)!=2 or not 0<pair[0]<=10000 or pair[1]<=0 for pair in options):
                    raise core().Rejected('Invalid configured discount')
                discount=random.choices(options,weights=[pair[1] for pair in options],k=1)[0][0]
            stock[key]={'bought':0,'discount':discount}
    event['vIdNumEventParam']=[{'iID':row['m_ShopCloumnsID'],
        'iNum':proto2.force0(stock[str(row['m_ShopCloumnsID'])]['bought']),
        'iParam':stock[str(row['m_ShopCloumnsID'])]['discount']} for row in rows]
    return rows,stock


def fallback(group_id):
    R=core()
    group=cfg.get('CardGroup',group_id)
    event=cfg.get('DLCEvent',group['m_NoCardCanGetToEventID']) if group else None
    box=cfg.get('DLC301BoxReward',int(event['m_EventParameter'])) if event and event['m_EventTypeID']==301 else None
    if not box:raise R.Rejected('No configured exhausted-card compensation')
    return cfg.pairs(box['m_BoxReward'])


def enter_shop(data,event,row,ctx):
    R=core()
    shop_state(event,int(row['m_EventParameter']))
    if event['uiEventParam']!=1:
        cost=int(row['m_ConsumeEnergy'])
        R.charge([(int(cfg.value('uiDLCEnergyItemID')),cost)] if cost else [],ctx)
        event['uiEventParam']=1
    event['uiEventStatus']=R.RUNNING
    R.emit_event(data,event,ctx);us.mark()


def shop(data,chess,event,row,params,cost,ctx):
    R=core()
    rows,stock=shop_state(event,int(row['m_EventParameter']))
    if not params:
        enter_shop(data,event,row,ctx)
        return
    if event['uiEventParam']!=1:raise R.Rejected('Shop must be entered before purchasing')
    if len(params)!=1 or params[0][1]!=1:raise R.Rejected('Shop purchases must request exactly one unit')
    column=params[0][0]
    entry=next((item for item in rows if item['m_ShopCloumnsID']==column),None)
    if not entry:raise R.Rejected('Unknown shop column')
    record=stock[str(column)]
    if record['bought']>=entry['m_LimitNum']:raise R.Rejected('Shop column sold out')
    costs=[]
    for iid,num in entry['m_Price']:
        price=num*record['discount']//10000
        if price>0:costs.append((iid,price))
    rewards=cfg.pairs(entry['m_Commodity'])
    chosen=None
    if entry['m_CardGroupID']:
        candidates=R.card_candidates(entry['m_CardGroupID'],1)
        if candidates:chosen=candidates[0]
        else:rewards=fallback(entry['m_CardGroupID'])
    if not chosen and not rewards:raise R.Rejected('Shop commodity has no deliverable content')
    R.charge(costs,ctx)
    if chosen:R.grant_card(chosen['iID'],chosen['iNum'],ctx)
    if rewards:R.reward(rewards,ctx)
    record['bought']+=1
    shop_state(event,int(row['m_EventParameter']))
    event['uiEventStatus']=R.RUNNING
    if all(stock[str(item['m_ShopCloumnsID'])]['bought']>=item['m_LimitNum'] for item in rows):
        R.complete_event(data,chess,event,ctx)
    else:R.emit_event(data,event,ctx)


def presentation(data,chess,event,row,params,cost,ctx):
    R=core()
    R.charge(cost,ctx)
    if row['m_EventTypeID']==406:
        ctx.setdefault('dlc_push',[]).append((20373,{'uiMapId':data['uiMapId'],
            'uiEventCfgId':event['uiEventCfgId'],'uiChessId':chess['uiChessId']}))
    R.complete_event(data,chess,event,ctx)


def configured_reward(data,chess,event,row,params,cost,ctx):
    R=core()
    kind=row['m_EventTypeID']
    table,field={304:('DLC304GetRewardNoUI','m_Reward'),
                 307:('DLC307TowerReward','m_TowerReward')}[kind]
    entry=cfg.get(table,int(row['m_EventParameter']))
    if not entry:raise R.Rejected('Missing configured event reward')
    rewards=cfg.pairs(entry[field])
    R.charge(cost,ctx);R.reward(rewards,ctx)
    R.complete_event(data,chess,event,ctx)


def drop_rewards(text):
    result=[]
    for group_id,count in cfg.pairs(text):
        group=cfg.get('DropGroup',group_id)
        if not group:raise core().Rejected('Reward drop group unavailable')
        if group['m_ItemIconNum'] or group['m_EquipSuitIcon'] or group['m_FirstDropSpecialLimit']:
            raise core().Rejected('Drop group requires an unsupported random equipment rule')
        for iid,num in cfg.pairs(group['m_DropGroupItemIcon']):
            if not cfg.get('Item',iid):raise core().Rejected('Drop group references unknown item')
            result.append((iid,num*count))
    return result


def resource(data,chess,event,row,params,cost,ctx):
    R=core()
    if params:raise R.Rejected('Resource claim does not accept client-selected rewards')
    entry=cfg.get('DLC306ResourceReward',int(row['m_EventParameter']))
    if not entry:raise R.Rejected('Resource configuration unavailable')
    season=cfg.season(us.now())
    limits=integers(season['m_ResourceBigPrizeCount'])
    if len(limits)!=2 or not 0<limits[0]<=limits[1]:raise R.Rejected('Invalid resource jackpot interval')
    meter=R.state().setdefault('resourcePrize',{}).setdefault(str(season['m_SeasonID']),{'count':0})
    if 'target' not in meter:meter['target']=random.randint(*limits)
    big=meter['count']+1>=meter['target']
    rewards=drop_rewards(entry['m_BigPrizeReward'] if big else entry['m_NormalReward'])
    energy=entry['m_EnergyCost1']
    R.charge(cost+([(int(cfg.value('uiDLCEnergyItemID')),energy)] if energy else []),ctx)
    R.reward(rewards,ctx)
    meter['count']+=1
    if big:meter.update(count=0,target=random.randint(*limits))
    event['_resourcePrize']=big
    ctx.setdefault('dlc_push',[]).append((20178,{'iTipsType':18 if big else 1,
        'vCmdReward':[{'iID':iid,'iNum':num} for iid,num in rewards]}))
    R.complete_event(data,chess,event,ctx)


def choose(data,chess,event,row,params,cost,ctx):
    R=core()
    if len(params)!=1 or not 1<=params[0][0]<=4:raise R.Rejected('Invalid event choice')
    entry=cfg.get('DLC404EventChoose',int(row['m_EventParameter']))
    if not entry:raise R.Rejected('Missing choice configuration')
    option=params[0][0]
    target=entry['m_OptionEvent%d'%option]
    if not target or not cfg.get('DLCEvent',target):raise R.Rejected('Unavailable choice branch')
    R.charge(cost+cfg.option_costs('DLC404EventChoose',entry['m_ID'],option,entry),ctx)
    R.append_event(data,chess,target)
    R.complete_event(data,chess,event,ctx)


def level_up(data,chess,event,row,params,cost,ctx):
    R=core()
    if len(params)!=1:raise R.Rejected('One owned card must be selected')
    base=params[0][0];owned=int(R.state()['cards'].get(str(base),0))
    advanced=cfg.get('CardAdvanced',base,owned)
    if not advanced or cfg.get('Card',base)['m_Rarity']!=int(row['m_EventParameter']):
        raise R.Rejected('Card is not eligible for this upgrade event')
    if not cfg.get('CardAdvanced',base,owned+1):raise R.Rejected('Card already at maximum level')
    R.charge(cost,ctx);R.grant_card(base,owned+1,ctx)
    R.complete_event(data,chess,event,ctx)


def exchange_target(event,entry):
    R=core()
    choices=R.card_candidates(entry['m_CardDrop'],1)
    event['vIdNumEventParam']=choices[:1]
    event['vEventParam']=[us.now(),event.get('_refreshCount',0),0 if choices else 1,0]


def exchange(data,chess,event,row,params,cost,ctx):
    R=core()
    key=int(row['m_EventParameter'])
    entry=cfg.extension('DLC310CardExchange',key) or cfg.get('DLC310CardExchange',key)
    if not entry or len(params)>1:raise R.Rejected('Invalid exchange configuration or request')
    now=us.now()
    old=event['vEventParam'][0] if event['vEventParam'] else 0
    cross_day=not old or (old+8*3600)//86400!=(now+8*3600)//86400
    if not params:
        # Native entry checks are read/refresh operations, never purchases or paid rerolls.
        if cross_day:
            event['_refreshCount']=0
            exchange_target(event,entry)
        event['uiEventStatus']=R.RUNNING
        R.emit_event(data,event,ctx)
        return
    sacrifice,currency=params[0]
    if sacrifice==0 and currency==0:
        state=event['vEventParam']
        count=0 if cross_day else int(state[1] if len(state)>1 else event.get('_refreshCount',0))+1
        if count>entry['m_ChangeCnt']:raise R.Rejected('Daily exchange refresh limit reached')
        if not cross_day:
            if len(state)>2 and state[2]:raise R.Rejected('Exchange card pool exhausted')
            R.charge(cfg.pairs(entry.get('m_ChangePrice','')),ctx)
        event['_refreshCount']=count
        exchange_target(event,entry)
    else:
        if currency not in (0,1,2) or cross_day or not event['vIdNumEventParam']:
            raise R.Rejected('Exchange target must be refreshed before purchase')
        if len(event['vEventParam'])>3 and event['vEventParam'][3]:
            raise R.Rejected('Current exchange chance already used; refresh required')
        target=event['vIdNumEventParam'][0]
        owned=int(R.state()['cards'].get(str(sacrifice),0))
        source=cfg.get('Card',sacrifice)
        wanted=cfg.get('Card',target['iID'])
        if not owned or not source or not wanted or source['m_Rarity']!=wanted['m_Rarity'] or sacrifice==target['iID']:
            raise R.Rejected('Sacrifice card does not match target rarity')
        full=cfg.extensions().get('DLC310CardExchangePrice')
        prices=[item for item in (full['rows'] if full else cfg.rows('DLC310CardExchangePrice'))
                if item['m_id']==entry['m_Price']]
        if not prices:raise R.Rejected('Exchange price unavailable')
        eligible=[item for item in prices if item['m_PurchaseCnt']<=event['uiEventParam']+1]
        price=max(eligible,key=lambda item:item['m_PurchaseCnt']) if eligible else min(prices,key=lambda item:item['m_PurchaseCnt'])
        choices=cfg.pairs(price['m_Cost%d'%wanted['m_Rarity']])
        energy=int(cfg.value('uiDLCEnergyItemID'))
        # The native 1.6.46 request omits iNum. Infer only an unambiguous configured cost.
        costs=choices if currency==0 else [pair for pair in choices if (pair[0]==energy)==(currency==1)]
        if len(costs)!=1:raise R.Rejected('Selected exchange payment option is not configured')
        R.charge(cost+costs,ctx)
        del R.state()['cards'][str(sacrifice)]
        R.state()['cardPlan']=[0 if item==sacrifice else item for item in R.state()['cardPlan']]
        ctx.setdefault('dlc_push',[]).append((20363,{'vBaseIds':[sacrifice]}))
        R.grant_card(target['iID'],target['iNum'],ctx)
        event['uiEventParam']+=1
        event['vEventParam']=[now,event.get('_refreshCount',0),0,1]
    event['uiEventStatus']=R.RUNNING
    R.emit_event(data,event,ctx)


def minigame(data,chess,event,row,params,cost,ctx):
    R=core()
    kind=row['m_EventTypeID']
    name={501:'DLC501WhackAMoleStage',502:'DLC502BackpackStage',503:'DLC503ElementLinkStage'}[kind]
    entry=cfg.get(name,int(row['m_EventParameter']))
    if not entry or len(params)!=1:raise R.Rejected('Invalid configured minigame request')
    action,value=params[0]
    if kind==501:
        if action==0 and value==1:
            if not event.get('_gameStart'):
                R.charge(cost,ctx);event['_gameStart']=us.now()
            event['uiEventStatus']=R.RUNNING;R.emit_event(data,event,ctx)
            return
        if value!=0 or not -(2**31)<=action<2**31 or not event.get('_gameStart'):
            raise R.Rejected('Minigame result without a matching start')
        if action>=entry['m_GoalScore'] and us.now()-event['_gameStart']<entry['m_Time']:
            raise R.Rejected('Timed minigame has not finished')
        target=entry['m_WinEvent'] if action>=entry['m_GoalScore'] else entry['m_LoseEvent']
        if target:R.append_event(data,chess,target)
        event['_gameScore']=action
        event['uiEventParam']=max(0,action)
    else:
        # Native puzzle controllers only send this request after local validation.
        if (action,value)!=(1,0):raise R.Rejected('Invalid native puzzle completion request')
        rewards=cfg.pairs(entry['m_RewardItem'])
        R.charge(cost,ctx);R.reward(rewards,ctx)
    R.complete_event(data,chess,event,ctx)


def change_flags(data,text,ctx):
    R=core()
    changes=[];deleted=[]
    for operation,fid in cfg.pairs(text):
        chess=data['mChess'].get(str(fid))
        if not chess or operation not in (1,2,3,4):raise R.Rejected('Invalid configured flag operation')
        if not R.rotation_open_flag(data['uiMapId'],fid):
            # The four-day hero rotation owns its entry flags. Story branches
            # must not reopen a different hero's entry mid-period.
            continue
        if operation==1:
            chess['_deleted']=True;chess['uiStatus']=2;deleted.append(fid)
        else:
            chess.pop('_deleted',None)
            chess['uiStatus']=0 if operation==4 else 1
            event=data['mEventData'].get(str(chess['uiCurEventId']))
            if event:
                event['uiEventStatus']=R.LOCKED if operation==4 else R.ACTIVE
                if operation!=4:
                    R.initialize_event(event,cfg.get('DLCEvent',event['uiEventCfgId']),required=False)
                R.emit_event(data,event,ctx)
            changes.append(R.wire_chess(chess))
    if deleted:ctx.setdefault('dlc_push',[]).append((20359,{'uiMapId':data['uiMapId'],'vChess':deleted}))
    if changes:ctx.setdefault('dlc_push',[]).append((20358,{'uiMapId':data['uiMapId'],'vChess':changes}))


def flag_choice(data,chess,event,row,params,cost,ctx):
    R=core()
    if len(params)!=1 or not 1<=params[0][0]<=4:raise R.Rejected('Invalid flag choice')
    entry=cfg.get('DLC403FlagChangeEvent',int(row['m_EventParameter']))
    if not entry:raise R.Rejected('Missing flag choice configuration')
    option=params[0][0]
    operations=entry['m_OptionFlagChange%d'%option]
    if not operations:raise R.Rejected('Flag choice is not configured')
    energy=entry['m_EnergyCost%d'%option]
    R.charge(cost+([(int(cfg.value('uiDLCEnergyItemID')),energy)] if energy else []),ctx)
    change_flags(data,operations,ctx)
    event['uiEventParam']=option
    R.complete_event(data,chess,event,ctx)


HANDLERS={401:dice,308:shop,405:presentation,406:presentation,
          304:configured_reward,307:configured_reward,404:choose,309:level_up,310:exchange,
          501:minigame,502:minigame,503:minigame,403:flag_choice,306:resource}


def handle(data,chess,event,row,params,cost,ctx):
    handler=HANDLERS.get(row['m_EventTypeID'])
    if handler is None:raise core().Rejected('DLC event type %d is not implemented'%row['m_EventTypeID'])
    return handler(data,chess,event,row,params,cost,ctx)
