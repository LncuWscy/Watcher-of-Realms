"""LittleSkeleton progression using source configuration and a caller-owned save.

Not registered by the normal launcher until the paired client is verified.
"""
from collections import Counter
import copy
import math


class Rejected(ValueError):
    pass


def integer(value):
    if type(value) is not int or value<0:raise Rejected('Expected unsigned integer')
    return value


def pairs(text):
    result=Counter()
    for segment in str(text or '').split(';'):
        if not segment:continue
        values=segment.split(',')
        if len(values)!=2:raise Rejected('Invalid configured item pair')
        iid,num=map(int,values)
        if iid<=0 or num<=0:raise Rejected('Invalid configured item quantity')
        result[iid]+=num
    return result


class Configuration:
    def __init__(self,document):
        if document.get('revision')!=1:raise Rejected('Unsupported skeleton configuration')
        self.tables={}
        for name,table in document['tables'].items():
            index={}
            for row in table['rows']:
                key=tuple(row[field] for field in table['keys'])
                if key in index:raise Rejected('Duplicate source key: '+name)
                index[key]=row
            self.tables[name]=index

    def get(self,name,*keys):
        row=self.tables.get(name,{}).get(tuple(keys))
        if row is None:raise Rejected('Missing source row: '+name+str(keys))
        return row

    def rows(self,name):return list(self.tables[name].values())


class Progress:
    def __init__(self,config,player,now,economy=None):
        self.config,self.player,self.now=config,player,now
        self.economy=economy

    def state(self):
        return self.player.setdefault('littleSkeletonV1',{
            'revision':1,'altar':{'level':0,'collectedAt':self.now()},
            'book':{},'blessings':[],'mounts':[],'mount':0,'riding':False,
            'master':{'hero':2901,'level':1},'copies':{},'transactions':0})

    def atomic(self,operation,*args):
        snapshot=copy.deepcopy(self.player)
        try:
            result=operation(*args)
            self.state()['transactions']+=1
            return result
        except BaseException:
            self.player.clear();self.player.update(snapshot)
            raise

    def wallet(self):return self.player.setdefault('items',{})

    def balance(self,iid):
        if self.economy:return self.economy['count'](iid)
        return int(self.wallet().get(str(iid),0))

    def charge(self,costs):
        costs=Counter(costs)
        for iid,count in costs.items():
            if integer(iid)==0 or integer(count)==0:raise Rejected('Invalid item cost')
            if self.balance(iid)<count:raise Rejected('Insufficient resources')
        for iid,count in costs.items():
            if self.economy:
                if not self.economy['spend'](iid,count):raise Rejected('Resource debit failed')
            else:self.wallet()[str(iid)]-=count

    def reward(self,rewards):
        for iid,count in rewards.items():
            if integer(iid)==0 or integer(count)==0:raise Rejected('Invalid item reward')
        for iid,count in rewards.items():
            if self.economy:self.economy['add'](iid,count)
            else:self.wallet()[str(iid)]=int(self.wallet().get(str(iid),0))+count

    def level_up_master(self):
        master=self.state()['master']
        item=int(self.config.get('CommonConfig','uiLittleSkeletonMasterExp')['m_Paramter'])
        levels={r['m_Level']:r for r in self.config.rows('LittleSkeletonlevel')}
        while master['level']+1 in levels:
            cost=integer(levels[master['level']+1]['m_Experience'])
            if not cost:raise Rejected('Invalid master experience cost')
            if self.balance(item)<cost:break
            self.charge({item:cost});master['level']+=1
        return master['level']

    def set_position(self,cid,position):
        world=self.open_copy(integer(cid))
        containers={c['uiContainerId']:c for c in world['vContainers']}
        container=integer(position['uiContainerId'])
        if container not in containers or not containers[container]['bReached']:
            raise Rejected('Container has not been reached')
        for key in ('dPositionX','dPositionY','dPositionZ','dRotation'):
            value=position[key]
            if type(value) not in (float,int) or not math.isfinite(value) or abs(value)>100000:
                raise Rejected('Invalid map coordinate')
        if container!=world['stPlayerPosition']['uiContainerId']:
            raise Rejected('Container changes require a portal')
        world['stPlayerPosition']=copy.deepcopy(position)
        return world['stPlayerPosition']

    def require_stage(self,stage):
        if stage and int(self.player.get('stages',{}).get(str(stage),0))<=0:
            raise Rejected('Required stage has not been cleared')

    def building_upgrade(self,building):
        if building not in (201,202):raise Rejected('Unknown skeleton building')
        key='altar' if building==201 else 'hall'
        current=self.state().get(key,{'level':0})
        level=integer(current['level'])+1
        row=self.config.get('LittleSkeletonBuildingUp',building,level)
        self.require_stage(row['m_UnlockStage'])
        self.charge(pairs(row['m_NeedItem']))
        self.reward(pairs(row['m_LevelReward']))
        # Collect production under the old rate before switching levels.
        if building==201 and level>1:self.collect_altar()
        current.update(level=level)
        if building==201:current.setdefault('collectedAt',self.now())
        self.state()[key]=current
        return copy.deepcopy(current)

    def collect_altar(self):
        altar=self.state()['altar']
        if altar['level']<1:raise Rejected('Altar is locked')
        row=self.config.get('LittleSkeletonPoutpost',altar['level'])
        interval=integer(row['m_Acquisition'])
        if interval==0:raise Rejected('Invalid production interval')
        now=self.now();last=altar['collectedAt']
        if now<last:raise Rejected('Server time moved backwards')
        elapsed=min(now-last,row['m_MaxStorage']*3600)
        cycles=int(elapsed//interval)
        rewards=Counter({iid:num*cycles for iid,num in pairs(row['m_Rewards']).items()})
        rewards=+rewards
        self.reward(rewards)
        # Preserve sub-interval progress, discard time past the storage cap.
        altar['collectedAt']=now-(elapsed%interval)
        return dict(rewards)

    def upgrade_talent(self,tid):
        integer(tid)
        levels=self.state()['book'];level=integer(levels.get(str(tid),0))+1
        row=self.config.get('LittleSkeletonBook',tid,level)
        hero=self.config.get('SkeletonUnit',self.state()['master']['hero'])
        if row['m_Type']!=hero['m_TalentType']:raise Rejected('Talent belongs to another profession')
        # Parse only the predecessor form verified from the source data.
        front=str(row['m_Front'] or '')
        if front:
            for segment in front.split(';'):
                if not segment:continue
                values=segment.split(',')
                if len(values) not in (2,3) or values[0]!='1':raise Rejected('Unsupported talent prerequisite')
                previous=int(values[1]);required=int(values[2]) if len(values)==3 else 1
                if int(levels.get(str(previous),0))<required:raise Rejected('Talent prerequisite not met')
        costs=Counter()
        for iid,num in row['m_Consume']:costs[iid]+=num
        self.charge(costs);levels[str(tid)]=level
        return level

    def select_mount(self,mid):
        integer(mid);self.config.get('LittleSkeletonMount',mid)
        if mid not in self.state()['mounts']:raise Rejected('Mount is not owned')
        self.state()['mount']=mid
        return mid

    def ride(self,cancel):
        if type(cancel) is not bool:raise Rejected('Invalid mount mode')
        if not cancel:
            mid=self.state()['mount']
            if mid not in self.state()['mounts']:raise Rejected('Selected mount is not owned')
        self.state()['riding']=not cancel
        return not cancel

    def claim_blessing(self,bid):
        integer(bid);row=self.config.get('LittleSkeletonBlessing',bid)
        if bid in self.state()['blessings']:raise Rejected('Blessing already claimed')
        if self.state()['master']['level']<row['m_Level']:raise Rejected('Master level is too low')
        self.reward(pairs(row['m_OnceItemReward']))
        self.state()['blessings'].append(bid)
        return bid

    @staticmethod
    def position(text,container):
        numbers=[float(value) for value in text.split(',')]
        if len(numbers)!=4 or not all(math.isfinite(value) for value in numbers):
            raise Rejected('Invalid map position')
        return dict(zip(('dPositionX','dPositionY','dPositionZ','dRotation'),numbers),uiContainerId=container)

    def open_copy(self,cid):
        integer(cid)
        row=next((r for r in self.config.rows('BigMapCopy') if r['m_CopyID']==cid),None)
        if not row or row['m_CopyTypeID'] not in (11,12):raise Rejected('Not a skeleton map')
        condition=row['m_UnlockCondition']
        if condition:
            values=condition.split(',')
            if len(values)!=2 or values[0]!='0':raise Rejected('Unsupported map prerequisite')
            self.require_stage(int(values[1]))
        saved=self.state()['copies'].get(str(cid))
        if saved:return saved
        containers=row['m_ContainerID']
        world={'uiCopyId':cid,'uiCopyType':row['m_CopyTypeID'],'uiCopyUid':cid,
            'stPlayerPosition':self.position(row['m_BornPosition'],containers[0]),
            'vContainers':[],'mActor':{},'mEventData':{},'vGetItem':[],
            'mBuff':{},'vLogs':[],'mActorRefreshTime':{}}
        spawned={op[1] for event in self.config.rows('BigMapEvent')
            for op in event['m_SuccessOperate'] if len(op)>1 and op[0]==2}
        for container in containers:
            cfg=self.config.get('BigMapContainer',container)
            low,high=cfg['m_PointRandomID']
            actors=[r['m_ID'] for r in self.config.rows('BigMapActor')
                if low<=r['m_ID']<=high and r['m_ID'] not in spawned]
            world['vContainers'].append({'uiContainerId':container,'vActor':actors,'bReached':container==containers[0]})
            for aid in actors:self.add_actor(world,aid,container)
        self.state()['copies'][str(cid)]=world
        return world

    def add_actor(self,world,aid,container):
        if str(aid) in world['mActor']:return
        row=self.config.get('BigMapActor',aid)
        actor={'uiActorId':aid,'uiActorType':aid,
            'stPosition':self.position(row['m_KeyActorPosition'],container),'vEvent':list(row['m_Event'])}
        world['mActor'][str(aid)]=actor
        for eid in actor['vEvent']:self.add_event(world,aid,eid)

    def add_event(self,world,aid,eid):
        row=self.config.get('BigMapEvent',eid)
        previous=world['mEventData'].get(str(eid))
        if previous:
            if previous['uiActorId']!=aid:raise Rejected('Event is attached to another actor')
            return
        world['mEventData'][str(eid)]={'uiEventType':eid,
            'uiEventStatus':20,'sExtData':'','uiActorId':aid,'uiEventId':eid}
        actor=world['mActor'][str(aid)]
        if eid not in actor['vEvent']:actor['vEvent'].append(eid)

    def trigger(self,cid,eid,confirmed=False):
        world=self.open_copy(cid);event=world['mEventData'].get(str(integer(eid)))
        if not event or event['uiEventStatus']!=20:raise Rejected('Event is unavailable')
        row=self.config.get('BigMapEvent',eid);kind,parameter=row['m_MutualType'][:2]
        if kind not in (1,2,6,11,12,22,23):
            raise Rejected('Native event type is not paired yet: '+str(kind))
        if type(confirmed) is not bool or not confirmed:raise Rejected('Native completion required')
        actor=world['mActor'].get(str(event['uiActorId']))
        if actor is None:raise Rejected('Event actor is unavailable')
        if row['m_Condition']==1:
            position=world['stPlayerPosition'];target=actor['stPosition']
            if position['uiContainerId']!=target['uiContainerId']:raise Rejected('Actor is in another scene')
            distance=math.dist([position[k] for k in ('dPositionX','dPositionZ')],
                [target[k] for k in ('dPositionX','dPositionZ')])
            if distance>row['m_Radius']+1:raise Rejected('Player is outside event radius')
        costs=Counter()
        for iid,num in row['m_DeductEnergy']:costs[iid]+=num
        self.charge(costs)
        rewards=pairs(self.config.get('BigMapMutualPickUp',parameter)['m_Rewards']) if kind==2 else Counter()
        self.reward(rewards)
        event['uiEventStatus']=40
        container=actor['stPosition']['uiContainerId']
        for operation in row['m_SuccessOperate']:
            code=operation[0]
            if code==1 and len(operation)==2:
                removed=world['mActor'].pop(str(operation[1]),None)
                for entry in world['vContainers']:
                    entry['vActor']=[aid for aid in entry['vActor'] if aid!=operation[1]]
                if removed:
                    for active in world['mEventData'].values():
                        if active['uiActorId']==operation[1]:active['uiEventStatus']=40
            elif code==2 and len(operation)==2:
                self.add_actor(world,operation[1],container)
                entry=next(c for c in world['vContainers'] if c['uiContainerId']==container)
                if operation[1] not in entry['vActor']:entry['vActor'].append(operation[1])
            elif code==3 and len(operation)==2:
                previous=world['mEventData'].get(str(operation[1]))
                if previous:previous['uiEventStatus']=40
            elif code==4 and len(operation)==3:
                self.add_event(world,operation[1],operation[2])
            else:raise Rejected('Unsupported success operation')
        return dict(rewards)
