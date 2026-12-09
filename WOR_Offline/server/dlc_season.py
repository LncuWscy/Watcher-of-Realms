"""Season archives, configured stamina recovery, and earned pass rewards."""
import copy
from datetime import datetime

import dlc_config as cfg
import gamedata
import proto2
import union_state as us


PROGRESS=('seasonExp','seasonRankId','maxStageLevel','exploreExp','claimedMaxPassId',
          'smallBossDmg','bossDamage','rewardTaken','finalBossUnlockedDifficulty',
          'maxTowerDifficulty','bookStoryClaimIds','visitedStoryIds','completedEventCfgIds','finalBossRecords',
          'guildAccItems','questCounters','claimedQuestIds')


def require_exploration():
    import dlc_runtime as R
    season=cfg.season(us.now())
    end=datetime.fromisoformat(season['m_EndTime']).timestamp()
    settlement=max(0,season['m_RestTime'])*86400
    if us.now()>=end-settlement:raise R.Rejected('DLC season is in settlement; new exploration is closed')


def activate(season):
    root=us.dungeon().setdefault('dlc',{})
    previous=int(root.get('season',0))
    current=season['m_SeasonID']
    if previous!=current:
        if previous:
            snapshot={key:copy.deepcopy(value) for key,value in root.items()
                      if key not in ('seasonArchive','runtimeV1')}
            root.setdefault('seasonArchive',{}).setdefault(str(previous),snapshot)
            for key in PROGRESS:root.pop(key,None)
        root['season']=current;us.mark()
    root.setdefault('seasonExp',0);root.setdefault('seasonRankId',1)
    root.setdefault('maxStageLevel',0);root.setdefault('exploreExp',0)
    root.setdefault('claimedMaxPassId',0)
    return root


def recover(ctx):
    root=activate(cfg.season(us.now()))
    iid=int(cfg.value('uiDLCEnergyItemID'));maximum=int(cfg.value('uiDLCMaxEnergy'))
    count=gamedata.item_count(iid)
    limits=cfg.value('vDLCEnergyRecovery').split(',')
    minutes,amount=map(int,limits)
    if minutes<=0 or amount<=0:raise ValueError('Invalid configured DLC energy recovery')
    interval=minutes*60;now=us.now();last=int(root.get('lastRecover',0))
    if not last or count>=maximum:
        root['lastRecover']=now
        return 0
    steps=max(0,(now-last)//interval)
    if steps:
        added=min(maximum-count,steps*amount)
        if added>0:
            gamedata.add_item(iid,added);ctx.setdefault('dlc_items',[]).append((iid,added))
        root['lastRecover']=now if count+added>=maximum else last+steps*interval
        us.mark()
    return max(0,int(root['lastRecover'])+interval-now) if gamedata.item_count(iid)<maximum else 0


def fields():
    root=activate(cfg.season(us.now()))
    result={wire:proto2.force0(int(root.get(key,0))) for wire,key in (
        ('uiSeasonRankId','seasonRankId'),('uiSeasonExp','seasonExp'),
        ('uiMaxStageLevel','maxStageLevel'),('uiExploreExp','exploreExp'),
        ('uiClaimedMaxPassId','claimedMaxPassId'))}
    result['mSmallBossCumulativeDmg']={int(key):value for key,value in root.get('smallBossDmg',{}).items()}
    return result


def push(ctx):
    root=activate(cfg.season(us.now()))
    ctx.setdefault('dlc_push',[]).append((20365,{'stSeasonUpdate':fields(),
        'uiMaxTowerDifficulty':proto2.force0(root.get('maxTowerDifficulty',0))}))


def add_exp(amount,ctx):
    if not isinstance(amount,int) or amount<=0:raise ValueError('Invalid DLC season experience')
    season=cfg.season(us.now());root=activate(season)
    root['seasonExp']+=amount
    ranks=sorted((row for row in cfg.rows('DLCRank') if row['m_PassPeriod']==season['m_PassPeriod']),
                 key=lambda row:row['m_EventID'])
    if not ranks:raise ValueError('Missing DLC pass configuration')
    remaining=root['seasonExp']
    for rank in ranks:
        root['seasonRankId']=rank['m_EventID']
        threshold=max(0,rank['m_UpRankExp'])
        if remaining<threshold:break
        remaining-=threshold
    push(ctx)


def claim(ctx):
    import dlc_runtime as R
    season=cfg.season(us.now());root=activate(season)
    current=root['seasonRankId'];last=root['claimedMaxPassId']
    if current<=last:raise R.Rejected('DLC pass rewards already claimed')
    rows=sorted((row for row in cfg.rows('DLCRank') if row['m_PassPeriod']==season['m_PassPeriod']
                 and last<row['m_EventID']<=current),key=lambda row:row['m_EventID'])
    if not rows:raise R.Rejected('No earned DLC pass reward')
    rewards=[pair for row in rows for pair in cfg.pairs(row['m_RankReward'])]
    R.reward(rewards,ctx)
    root['claimedMaxPassId']=current;push(ctx);us.mark()
    return proto2.enc_wrap(30926,{'vReward':[{'iID':iid,'iNum':num} for iid,num in rewards]}),'DLC earned pass rewards claimed'
