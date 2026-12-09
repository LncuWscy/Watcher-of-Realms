"""Independent source-configured mercenary ownership and recruitment."""
from collections import Counter
import copy
import random

from skeleton_state import Rejected,integer,pairs


class Hall:
    def __init__(self,progress,rng=None):
        self.p=progress
        self.rng=rng or random.SystemRandom()

    def state(self):
        hall=self.p.state().get('hall')
        if not hall or hall['level']<1:raise Rejected('Hero hall is locked')
        hall.setdefault('owned',[])
        hall.setdefault('offers',[])
        return hall

    def config(self):
        return self.p.config.get('LittleSkeletonHeroGallery',202,self.state()['level'])

    def refresh_day(self):
        hall=self.state();day=(self.p.now()+8*3600)//86400
        if hall.get('day')!=day:hall.update(day=day,refreshes=0)
        return hall

    def choose(self,weights):
        if not weights or any(type(v) is not int or v<=0 for v in weights.values()):
            raise Rejected('Invalid hall source weights')
        ticket=self.rng.randrange(sum(weights.values()))
        for key,weight in weights.items():
            ticket-=weight
            if ticket<0:return key
        raise Rejected('Invalid hall random draw')

    def refresh(self,initial=False):
        hall=self.refresh_day();cfg=self.config()
        if initial and hall['offers']:return hall['offers']
        if not initial:
            free=int(self.p.config.get('CommonConfig','uiLittleSkeletonRemainingFreeTimes')['m_Paramter'])
            used=integer(hall['refreshes'])
            if used>=free:
                text=self.p.config.get('CommonConfig','vLittleSkeletonProgressiveCost')['m_Paramter']
                entries=[entry for entry in text.split(';') if entry]
                if not entries:raise Rejected('Hall refresh cost is missing')
                self.p.charge(pairs(entries[min(used-free,len(entries)-1)]))
        pool=pairs(cfg['m_Mercenarys'])
        # Difficulty uses zero as the ordinary (non-flash) result, unlike item pairs.
        buffs={int(entry.split(',')[0]):int(entry.split(',')[1])
            for entry in cfg['m_Difficulty'].split(';') if entry}
        offers=[];units=set()
        for _ in range(integer(cfg['m_Column'])):
            available={cid:weight for cid,weight in pool.items()
                if self.p.config.get('LittleSkeletonMercenary',cid)['m_Unit'] not in units}
            cid=self.choose(available);row=self.p.config.get('LittleSkeletonMercenary',cid)
            units.add(row['m_Unit'])
            offers.append({'uiCfgId':cid,'uiBuffSkillId':self.choose(buffs) if row['m_FlashMark'] else 0})
        hall['offers']=offers
        if not initial:hall['refreshes']+=1
        return copy.deepcopy(offers)

    def hire(self,cid,inherit=False):
        integer(cid)
        if type(inherit) is not bool:raise Rejected('Invalid flash inheritance mode')
        hall=self.state()
        offer=next((r for r in hall['offers'] if r['uiCfgId']==cid),None)
        if offer is None:raise Rejected('Mercenary is not in the current offers')
        result=self.recruit(hall,offer,inherit)
        hall['offers'].remove(offer)
        return result

    def recruit(self,hall,offer,inherit=False):
        cid=offer['uiCfgId']
        row=self.p.config.get('LittleSkeletonMercenary',cid)
        existing=next((r for r in hall['owned']
            if self.p.config.get('LittleSkeletonMercenary',r['uiCfgId'])['m_Unit']==row['m_Unit']),None)
        if existing and existing['uiCfgId']==cid:raise Rejected('Mercenary is already owned')
        costs=pairs(row['m_consume'])
        if existing and existing['uiCfgId']!=cid:
            discount=int(self.p.config.get('CommonConfig','uiLittleSkeletonSoldierDiscount')['m_Paramter'])
            if not 0<=discount<=100:raise Rejected('Invalid mercenary discount')
            costs=Counter({iid:count*discount//100 for iid,count in costs.items() if count*discount//100})
        recruited=copy.deepcopy(offer)
        if inherit:
            if not existing or not existing['uiBuffSkillId']:raise Rejected('No flash buff to inherit')
            costs.update(pairs(self.p.config.get('CommonConfig','vLittleSkeletonFlashInheritConfig')['m_Paramter']))
            recruited['uiBuffSkillId']=existing['uiBuffSkillId']
        self.p.charge(costs)
        if existing:
            hall['owned'].remove(existing)
            self.p.state()['team']=[member for member in self.p.state().get('team',[])
                if member['uiId']!=existing['uiCfgId']]
        hall['owned'].append(recruited)
        return copy.deepcopy(hall['owned'])

    def recruit_from_event(self,cid,eid,mercenary):
        integer(mercenary)
        world,event,row,actor=self.p.event_target(cid,eid)
        if row['m_MutualType']!=[30,eid]:raise Rejected('Not a three-choice recruitment event')
        choices=self.p.config.get('BigMapThreeOptionsPick',eid)['m_MercenaryID']
        offer=next((entry for entry in choices if len(entry)==2 and entry[0]==mercenary),None)
        if offer is None:raise Rejected('Mercenary is not offered by this map event')
        if offer[1]:raise Rejected('Map recruitment buff contract is unavailable')
        hall=self.p.state().setdefault('hall',{'level':0,'owned':[],'offers':[]})
        costs=Counter()
        for iid,count in row['m_DeductEnergy']:costs[iid]+=count
        self.p.charge(costs)
        result=self.recruit(hall,{'uiCfgId':mercenary,'uiBuffSkillId':0})
        self.p.complete_event(world,event,row)
        return result

    def edit_team(self,members):
        if type(members) is not list:raise Rejected('Invalid exploration team')
        hall=self.state();owned={r['uiCfgId'] for r in hall['owned']}
        limit=min(integer(self.p.state().get('teamMaxHeroNum',1)),
            int(self.p.config.get('CommonConfig','uiLittleSkeletonFormationSize')['m_Paramter']))
        if len(members)>limit-1:raise Rejected('Exploration team is full')
        ids=set()
        for member in members:
            if set(member)!={'uiId','uiSquadId','uiLordPosition'}:raise Rejected('Invalid team member')
            cid=integer(member['uiId']);squad=integer(member['uiSquadId'])
            lord=integer(member['uiLordPosition'])
            if cid not in owned:raise Rejected('Mercenary is not owned')
            if cid in ids:raise Rejected('Duplicate exploration team member')
            if squad!=1 or lord!=0:raise Rejected('Invalid mercenary team position')
            ids.add(cid)
        self.p.state()['team']=copy.deepcopy(members)
        return copy.deepcopy(members)
