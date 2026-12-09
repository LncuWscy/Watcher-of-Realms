"""Source-bound LittleSkeleton battle reservations, isolated from regular hero saves."""
from collections import Counter
import copy
import math

from skeleton_state import Configuration,Rejected,integer,pairs

MASTER_UID=90002901
TEAM_ID=5003000


class Battles:
    def __init__(self,configuration,progress):
        self.config=configuration
        self.p=progress

    def stage_for(self,cid,eid):
        world,event,row,actor=self.p.event_target(cid,eid)
        if row['m_MutualType']!=[4,eid]:raise Rejected('Not a skeleton battle event')
        stage=self.p.config.get('BigMapMutualFight',eid)['m_StageID']
        self.config.get('Stage',stage)
        return world,event,row,stage

    def offer(self,cid,eid):
        _,_,_,stage=self.stage_for(cid,eid)
        self.p.state()['battleOffer']={'copy':cid,'event':eid,'stage':stage,'at':self.p.now()}
        return stage

    def attrs(self,base,star,level,master_cap=True):
        row=self.config.get('Growing',base,star)
        result=Counter()
        for aid,value in row['m_StarAttributes']:result[aid]+=value
        next_row=self.config.tables['Growing'].get((base,star+1))
        if not next_row:raise Rejected('Source growth interpolation is unavailable')
        upper=self.config.get('UpStar',star)['m_UpperLimit']
        lower=self.config.get('UpStar',star-1)['m_UpperLimit'] if (base,star-1) in self.config.tables['Growing'] else 0
        if upper<=lower:raise Rejected('Invalid source growth interval')
        if level<1 or (master_cap and level>upper):raise Rejected('Master exceeds current source star level cap')
        current=row['m_Attributes'];following=next_row['m_Attributes']
        if [r[0] for r in current]!=[r[0] for r in following]:raise Rejected('Source growth attributes do not match')
        for (aid,value),(_,next_value) in zip(current,following):
            result[aid]+=value+(next_value-value)/(upper-lower)*(level-lower)
        return dict(result)

    def master_fight(self):
        master=self.p.state()['master'];base=master['hero']
        unit=self.config.get('Unit',base)
        star=integer(master.get('star',unit['m_Quality']))
        attrs=self.attrs(base,star,integer(master['level']))
        profession=self.p.config.get('SkeletonUnit',base)['m_TalentType']
        extra_skills={}
        for tid,level in self.p.state()['book'].items():
            row=self.p.config.get('LittleSkeletonBook',int(tid),integer(level))
            if row['m_Type']!=profession:raise Rejected('Learned talent belongs to another profession')
            if row['m_SkillID']:
                self.config.get('Skill',row['m_SkillID'],1)
                extra_skills[row['m_SkillID']]=1
            if row['m_AwakenSkillID']:
                # Official LittleSkeletonMutualManager:GetTalentSkillId uses
                # m_SkillID only. Awakening is unlocked by the separate hero
                # progression contract and must not be injected here.
                pass
            if row['m_ExtensionGroupID']:
                raise Rejected('Unsupported talent extension group')
            for aid,value in row['m_AttributeID']:
                integer(aid);integer(value)
                attrs[aid]=attrs.get(aid,0)+value
        attrs[28]=unit['m_AttackRangeType']
        if any(not math.isfinite(value) or value<0 for value in attrs.values()):
            raise Rejected('Invalid source master attribute')
        if any(h.get('iHeroId')==MASTER_UID for h in self.p.player.get('heroes',[])):
            raise Rejected('Reserved skeleton battle UID conflicts with an owned hero')
        skin=self.config.get('Skin',base*1000)
        if skin['m_ID']!=base:raise Rejected('Source master default skin does not match its unit')
        skills={index:integer(master.get('skills',{}).get(str(index),1))
            for index,_ in enumerate(unit['m_HeroSkillLevelupList'])}
        for index,level in skills.items():
            self.config.get('Skill',unit['m_HeroSkillLevelupList'][index],level)
        return {'iHeroId':MASTER_UID,'iBaseId':base,'iLevel':master['level'],'iStarLevel':star,
            'iSquadId':1,'iLordPosition':0,'iSublimLevel':0,'iAwakeningFlag':0,
            'iSkinId':skin['m_SkinId'],'mSkillLevel':skills,
            'mAttr':{aid:math.floor(value) for aid,value in attrs.items()},
            'vSkills':[{'iID':sid,'iNum':level} for sid,level in sorted(extra_skills.items())]}

    def add_attributes(self,attrs,bonuses):
        combined=Counter()
        for aid,value in bonuses:combined[aid]+=value
        bonuses=combined
        for aid,value in bonuses.items():
            related=self.config.get('Attribute',aid)['m_Related']
            if related and related in attrs:attrs[related]+=attrs[related]*value/10000
        for aid,value in bonuses.items():attrs[aid]=attrs.get(aid,0)+value

    def mercenary_fight(self,cid):
        hall=self.p.state().get('hall',{})
        owned=next((r for r in hall.get('owned',[]) if r['uiCfgId']==cid),None)
        if owned is None:raise Rejected('Battle mercenary is not owned')
        row=self.p.config.get('LittleSkeletonMercenary',cid)
        growth=self.config.get('HeroGrowing',row['m_HeroGrowingID'])
        unit=self.config.get('Unit',row['m_Unit'])
        star=max(unit['m_Quality'],growth['m_AdvancedLevel'])
        attrs=self.attrs(unit['m_ID'],star,growth['m_HeroLevel'],master_cap=False)
        attrs[28]=unit['m_AttackRangeType']
        advanced=growth['m_AdvancedLevel'];extra={}
        if advanced:
            self.add_attributes(attrs,self.config.get('HeroAdvanced',unit['m_ID'],advanced)['m_Attributes'])
            changes=Counter()
            for segment in unit['m_AdvancedUnlock'].split(';'):
                if not segment:continue
                values=list(map(int,segment.split(',')))
                required,enum_id=values[:2]
                if required>advanced:continue
                enum=self.config.get('AdvancedEnu',enum_id)
                kind=enum['m_Type']
                if kind in (1,4):extra[values[2]]=1
                elif kind==3:
                    aid=enum['m_RelatedAttribute'];value=values[2]
                    if enum['m_Calculation']==0:attrs[aid]=value
                    elif enum['m_Calculation']==1:changes[aid]+=value
                    elif enum['m_Calculation']==2:changes[aid]-=value
                    else:raise Rejected('Unknown advancement calculation')
            self.add_attributes(attrs,changes.items())
        awakening=growth['m_AwakenLevel']
        if not 0<=awakening<=5:raise Rejected('Invalid source mercenary awakening')
        awakened=Counter()
        for level in range(1,awakening+1):
            rule=self.config.get('Awakening',unit['m_ID'],level)
            for aid,value in rule['m_Attributes']:awakened[aid]+=value
            if rule['m_SkillID']:extra[rule['m_SkillID']]=1
            if rule['m_AttackRangeChange']:raise Rejected('Awakened mercenary range needs its source adapter')
        self.add_attributes(attrs,awakened.items())
        self.add_attributes(attrs,growth['m_Attributes'])
        if owned['uiBuffSkillId']:extra[owned['uiBuffSkillId']]=1
        for sid,level in growth['m_EquipSkill']:extra[sid]=max(extra.get(sid,0),level)
        skills={}
        for index,sid in enumerate(unit['m_HeroSkillLevelupList']):
            levels=[r['m_SkillLevel'] for r in self.config.rows('Skill') if r['m_ID']==sid]
            if not levels:raise Rejected('Source mercenary skill levels are missing')
            skills[index]=min(growth['m_SkillLevel'],max(levels))
        for sid,level in extra.items():self.config.get('Skill',sid,level)
        skin=self.config.get('Skin',unit['m_ID']*1000)
        if skin['m_ID']!=unit['m_ID']:raise Rejected('Mercenary skin does not match its source unit')
        for aid in (8,13,14,15,16,17,18,19,21,22,35,37,38,40,44,45,50,51,57):attrs.pop(aid,None)
        if any(not math.isfinite(value) or value<0 for value in attrs.values()):
            raise Rejected('Invalid source mercenary attribute')
        return {'iHeroId':cid,'iBaseId':unit['m_ID'],'iLevel':growth['m_HeroLevel'],
            'iStarLevel':star,'iSquadId':1,'iLordPosition':0,'iSublimLevel':advanced,
            'iAwakeningFlag':(1<<awakening)-1,'iSkinId':skin['m_SkinId'],'mSkillLevel':skills,
            'mAttr':{aid:math.floor(value) for aid,value in attrs.items()},
            'vSkills':[{'iID':sid,'iNum':level} for sid,level in sorted(extra.items())]}

    def roster(self):
        from skeleton_hall import Hall
        members=self.p.state().get('team',[])
        if members:Hall(self.p).edit_team(members)
        return [self.master_fight()]+[self.mercenary_fight(r['uiId']) for r in members]

    def reserve(self,cid,copy_uid,eid,stage,request_key,heroes):
        world,event,row,expected=self.stage_for(cid,eid)
        if copy_uid!=world['uiCopyUid'] or stage!=expected:raise Rejected('Battle stage or copy UID mismatch')
        root=self.p.state();pending=root.setdefault('battles',{})
        active=pending.get(str(event.get('battleUid',0)))
        if active and not active.get('settled') and active['request']==request_key:
            return active
        offer=root.get('battleOffer',{})
        if any(offer.get(k)!=v for k,v in (('copy',cid),('event',eid),('stage',stage))):
            raise Rejected('Battle was not opened through its map event')
        elapsed=self.p.now()-offer['at']
        if not 0<=elapsed<=300:raise Rejected('Battle selection has expired')
        fights=self.roster()
        if heroes!=[r['iHeroId'] for r in fights]:raise Rejected('Battle roster is not the configured skeleton team')
        costs=Counter()
        for iid,count in row['m_DeductEnergy']:costs[iid]+=count
        self.p.charge(costs)
        if active and not active.get('settled'):active.update(settled=True,abandoned=True)
        uid=max(100000000,root.get('battleCounter',100000000)+1)
        while str(uid) in pending:uid+=1
        root['battleCounter']=uid
        record={'uid':uid,'copy':cid,'copyUid':copy_uid,'event':eid,'stage':stage,
            'request':request_key,'started':self.p.now(),'heroes':fights,'settled':False}
        pending[str(uid)]=record;event['battleUid']=uid
        root.pop('battleOffer',None)
        return record

    def expected_kills(self,stage):
        """Return the exact monster counts declared by the source wave table."""
        stage_row=self.config.get('Stage',stage)
        expected=Counter()
        for wave in self.config.rows('StageWave'):
            if wave['m_WaveId']!=stage_row['m_StageWaveId']:continue
            monster=integer(wave['m_MonsterId']);count=integer(wave['m_MonsterNum'])
            if monster and count:expected[monster]+=count
        if not expected:raise Rejected('Source battle wave has no monster ledger')
        return dict(expected)

    @staticmethod
    def normalize_kill_ledger(ledger):
        """Normalize native kill results without accepting duplicate/negative rows."""
        if ledger is None:return None
        result=Counter()
        if isinstance(ledger,dict):
            entries=ledger.items()
        elif isinstance(ledger,list):
            entries=[]
            for row in ledger:
                if not isinstance(row,dict):raise Rejected('Invalid monster kill ledger row')
                mid=next((row[k] for k in ('monsterId','monster_id','uiMonsterId','iMonsterId') if k in row),None)
                count=next((row[k] for k in ('count','num','killCount','iKillNum') if k in row),None)
                if mid is None or count is None:raise Rejected('Incomplete monster kill ledger row')
                entries.append((mid,count))
        else:raise Rejected('Invalid monster kill ledger')
        for monster,count in entries:
            if type(monster) is not int or type(count) is not int or monster<=0 or count<0:
                raise Rejected('Invalid monster kill ledger value')
            result[monster]+=count
        return dict(result)

    def settle(self,uid,stage,score,kill_ledger=None):
        root=self.p.state();record=root.get('battles',{}).get(str(integer(uid)))
        if not record or record['stage']!=stage:raise Rejected('Unknown or mismatched skeleton battle')
        if record.get('settled'):raise Rejected('Skeleton battle already settled')
        world=self.p.open_copy(record['copy']);event=world['mEventData'].get(str(record['event']))
        if not event or event.get('battleUid')!=uid or event['uiEventStatus']!=20:
            raise Rejected('Skeleton battle reservation was superseded')
        if type(score) is not int or score not in (0,1,2,3):raise Rejected('Invalid skeleton battle score')
        if self.p.now()<record['started']:raise Rejected('Battle time moved backwards')
        rewards=Counter()
        if score:
            stage_row=self.config.get('Stage',stage)
            if not int(self.p.player.get('stages',{}).get(str(stage),0)):
                rewards.update(pairs(stage_row['m_FirstDrop']))
            # Monster drops are released only after the native result supplies an
            # exact per-monster ledger.  A score alone is never evidence of kills.
            configured=stage_row['m_CommonDrop'] or stage_row['m_SpecialDrop'] or stage_row['m_DropGroupId']
            ledger=self.normalize_kill_ledger(kill_ledger)
            if configured:
                if ledger is None:raise Rejected('Configured monster drops require a validated kill ledger')
                expected=self.expected_kills(stage)
                if ledger!=expected:raise Rejected('Monster kill ledger does not match source waves')
                # The LittleSkeleton source currently has no configured drop
                # groups.  Plain item pairs are supported for future revisions;
                # weighted/group syntax remains fail-closed until its table is
                # delivered with the source data.
                for field in ('m_CommonDrop','m_SpecialDrop'):
                    text=str(stage_row[field] or '')
                    if text:
                        rewards.update({iid:num*sum(ledger.values()) for iid,num in pairs(text).items()})
            self.p.reward(rewards)
            self.p.complete_event(world,event,self.p.config.get('BigMapEvent',record['event']))
            stages=self.p.player.setdefault('stages',{})
            stages[str(stage)]=max(int(stages.get(str(stage),0)),score)
        record.update(settled=True,score=score,finished=self.p.now(),rewards=dict(rewards))
        if kill_ledger is not None:record['killLedger']=self.normalize_kill_ledger(kill_ledger)
        event.pop('battleUid',None)
        return dict(rewards)

    def recover(self):
        for world in self.p.state()['copies'].values():
            for event in world['mEventData'].values():
                uid=event.pop('battleUid',None)
                if uid:
                    record=self.p.state().get('battles',{}).get(str(uid))
                    if record and not record.get('settled'):record.update(settled=True,abandoned=True)
        self.p.state().pop('battleOffer',None)


def install(registry,config,progress,emit,allowed_stages=None):
    """Wrap shared stage RPCs only for source-listed skeleton battle stages."""
    import gamedata,proto2,union_state
    from dlc_wire import parse_fields
    from sdp import T_SBEG,T_VEC,T_POS,T_NEG

    stages={r['m_StageId'] for r in config.rows('Stage')}

    def top(raw):
        fields,end=parse_fields(raw)
        if end!=len(raw):raise Rejected('Trailing skeleton battle wire data')
        return {f.tag:f for f in fields}

    def number(fields,tag,default=0):
        field=fields.get(tag)
        if field is None:return default
        if field.typ not in (T_POS,T_NEG):raise Rejected('Invalid skeleton battle integer')
        return integer(field.value)

    def guarded(op,ctx,action):
        with gamedata._lock:
            player=gamedata.doc();before=copy.deepcopy(player)
            previous=copy.deepcopy(ctx.get('fight'))
            try:
                result=action();union_state.mark();return result
            except (Rejected,ValueError,KeyError) as exc:
                player.clear();player.update(before)
                if previous is None:ctx.pop('fight',None)
                else:ctx['fight']=previous
                ctx.pop('skeleton_items',None);ctx.pop('skeleton_push',None)
                ctx['response_code']=-1;ctx['skeleton_failure']=str(exc)
                return proto2.enc_wrap(op+1,{}),'Skeleton battle rejected: '+str(exc)

    def start(ctx,fields):
        def action():
            if any(number(fields,tag) for tag in (4,6,9,11,27,28)):
                raise Rejected('Skeleton battle does not accept practice, replay or another mode')
            tid=number(fields,1)
            if tid!=TEAM_ID:raise Rejected('Skeleton battle requires its independent team')
            members=fields.get(2)
            if not members or members.typ!=T_VEC:raise Rejected('Missing skeleton master roster')
            heroes=[]
            for entry in members.value[1]:
                if entry.typ!=T_SBEG:raise Rejected('Invalid skeleton battle formation')
                member={f.tag:f for f in entry.value}
                if number(member,1)!=1 or number(member,2)!=0:raise Rejected('Invalid master battle position')
                heroes.append(number(member,0))
            p=progress(ctx);b=Battles(config,p)
            cid=number(fields,18);eid=number(fields,19);stage=number(fields,0)
            key=str(ctx.get('seq',0))+':'+ctx['cs'].hex()
            record=b.reserve(cid,number(fields,20),eid,stage,key,heroes)
            info={'iStageId':stage,'iRoleUid':union_state.my_uid(),'iFightUid':record['uid'],
                'iTeamId':tid,'vHeroFight':record['heroes'],'uiBigMapCopyId':cid,
                'uiBigMapCopyUid':record['copyUid'],'uiBigMapEventId':eid}
            ctx['fight']={'stage':stage,'uid':record['uid'],'heroes':heroes,'skeleton':True,'scene':0}
            return (proto2.enc_wrap(10604,{'iId':stage,'stInfo':info,'iChapterTeamId':tid,
                'iDeployNum':len(record['heroes'])}),
                'Skeleton battle source master reservation')
        return guarded(10603,ctx,action)

    def finish(ctx,fields,values):
        def action():
            if number(fields,2) or number(values,16):raise Rejected('Invalid skeleton settlement mode')
            uid=number(values,8);stage=number(values,0);score=number(values,1)
            kill_ledger=None
            # Newer native clients append a vector of {monsterId,count} rows to
            # the settlement envelope.  Keep this optional for old clients whose
            # LittleSkeleton stages have no monster-drop configuration.
            ledger_field=values.get(20) or values.get(21)
            if ledger_field:
                if ledger_field.typ!=T_VEC:raise Rejected('Invalid monster kill ledger wire type')
                rows=[]
                for entry in ledger_field.value[1]:
                    if entry.typ!=T_SBEG:raise Rejected('Invalid monster kill ledger row')
                    parts={item.tag:item for item in entry.value}
                    rows.append({'monsterId':number(parts,0),'count':number(parts,1)})
                kill_ledger=rows
            p=progress(ctx);b=Battles(config,p)
            record=p.state().get('battles',{}).get(str(uid))
            if not record:raise Rejected('Unknown skeleton battle')
            world=p.open_copy(record['copy']);before=copy.deepcopy(world)
            rewards=b.settle(uid,stage,score,kill_ledger)
            emit(before,world,record['copy'],ctx)
            body={'iStageId':stage,'iScore':proto2.force0(score),
                'vReward':[{'iID':iid,'iNum':count} for iid,count in rewards.items()]}
            return proto2.enc_wrap(10606,{'stSC':body}),'Skeleton battle source-configured settlement'
        return guarded(10605,ctx,action)

    previous_start=registry[10603];previous_finish=registry[10605]

    def wrap_start(ctx):
        fields=top(ctx['cs'])
        if ((number(fields,0) in stages and
             (allowed_stages is None or number(fields,0) in allowed_stages))
                or (allowed_stages is None and number(fields,18) in (301,302))):
            return start(ctx,fields)
        return previous_start(ctx)

    def wrap_finish(ctx):
        fields=top(ctx['cs']);entry=fields.get(1)
        if entry and entry.typ==T_SBEG:
            values={f.tag:f for f in entry.value}
            if number(values,0) in stages or (ctx.get('fight') or {}).get('skeleton'):
                return finish(ctx,fields,values)
        return previous_finish(ctx)

    registry[10603]=wrap_start;registry[10605]=wrap_finish
