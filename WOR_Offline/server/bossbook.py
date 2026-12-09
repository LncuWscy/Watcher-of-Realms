"""Boss book settlement and rewards, scoped to issued three-day periods."""
import copy
import functools
import json
from pathlib import Path

import cfg469
import gamedata
import gallery_bossrush as legacy
import gallery_war
import item_guard
import proto2
import union_cfg as cfg
import union_service as S
import union_state as us
from sdp import T_MAP, T_POS


def settings():
    path=Path(__file__).resolve().parents[2]/'_tools/bossbook_rotation.json'
    value=json.loads(path.read_text(encoding='utf-8'))
    if value.get('revision')!=1:
        raise ValueError('Unknown boss book rotation')
    for key in ('anchor','periodSeconds','normalBase','hardBase'):
        if type(value.get(key)) is not int or value[key]<=0:
            raise ValueError('Invalid boss book '+key)
    for key in ('normalTemplates','hardTemplates'):
        if not value.get(key) or any(type(v) is not int or v<=0 for v in value[key]):
            raise ValueError('Invalid boss book templates')
    return value


def schedule(kind=1, now=None):
    conf=settings()
    timestamp=us.now() if now is None else int(now)
    cycle=(timestamp-conf['anchor'])//conf['periodSeconds']
    prefix='hard' if kind==3 else 'normal'
    templates=conf[prefix+'Templates']
    template=templates[cycle%len(templates)]
    source=next(r for r in cfg.dicts('BossRushActivitySchedule') if int(r['m_ScheduleID'])==template)
    S.require(int(source['m_BossType'])==kind)
    issue=conf[prefix+'Base']+cycle
    S.require(0<issue<=0x7fffffff)
    ids=[int(r['m_BossID']) for r in sorted(cfg.dicts('BossRushActivityBossTime'),key=lambda r:r['m_Order'])
         if int(r['m_ScheduleID'])==template]
    S.require(ids and all(legacy.bossrush_base()[bid]['m_Type']==kind for bid in ids))
    start=conf['anchor']+cycle*conf['periodSeconds']
    return dict(id=issue,kind=kind,templateId=template,bosses=ids,start=start,
                end=start+conf['periodSeconds'],scoreSign=int(source['m_BossScoreSign']),shopId=int(source['m_ShopID']))


def state():
    root=us.dungeon()['bossRush']
    if not root.get('version'):
        root['legacyBeforeRepair']=copy.deepcopy(root)
        root.update(version=1,periods={},fights={},book=copy.deepcopy(root.get('book') or {}))
    for kind in (1,3):
        current=schedule(kind)
        root['periods'].setdefault(str(current['id']),dict(schedule=current,best={},claims={},reports={},
                                                         shop={},receipts={},daily={}))
    cutoff=us.now()-2*settings()['periodSeconds']
    root['fights']={key:value for key,value in root['fights'].items()
                    if value.get('started',0)>=cutoff}
    us.mark()
    return root


def period(issue):
    S.require(str(issue) in state()['periods'])
    return state()['periods'][str(issue)]


def gate(bid=None):
    S.require(legacy.enabled() and gamedata.stage_score(1008004)>0,3249)
    if bid is not None:
        S.require(bid in legacy.bossrush_base())
        kind=legacy.bossrush_base()[bid]['m_Type']
        S.require(bid in schedule(kind)['bosses'],3256)
        S.require(kind!=3 or hard_open(),3249)


def hard_open():
    root=state()
    if root.get('hardOpen'):
        return True
    limits=cfg.split_ints(S.common('vBossRushHardModeCondition'))
    if len(limits)!=2:
        return False
    required,dan=limits
    qualified=0
    for bid,record in root['book'].items():
        if int(bid)>=100:
            continue
        issue=root['periods'].get(str(record.get('iIssueId'))) or {}
        sign=issue.get('schedule',{}).get('scoreSign',1)
        earned=max((r['dan'] for r in legacy.bossrush_score_award(sign,int(bid))
                    if int(record.get('iScore') or 0)>=r['score']),default=0)
        qualified+=earned>=dan
    if qualified>=required:
        root['hardOpen']=1
        return True
    return False


def detail(row,bid):
    best=int(row['best'].get(str(bid),{}).get('score') or 0)
    claimed=row['claims'].get(str(bid)) or []
    rewards=reward_rows(row,bid)
    claimed_score=max((r['score'] for r in rewards if r['dan'] in claimed),default=0)
    today=row['daily'].get(str(bid)) or {}
    return {'iMaxScore':proto2.force0(best),'iMaxScoreToday':proto2.force0(
        today.get('score',0) if today.get('day')==us.day_index(us.now()) else 0),
        'iRefreshTime':us.now(),'bRankReward':bool(claimed),
        'mRankScoreRewardEveryDay':{},'uiManualRewardScore':proto2.force0(claimed_score)}


def init_values():
    root=state()
    units=[]
    for row in root['periods'].values():
        sch=row['schedule']
        units.append({'iIssueId':sch['id'],'mBossDetail':{bid:detail(row,bid) for bid in sch['bosses']},
                      'bRewardBatch':all(row['claims'].get(str(bid)) or not row['best'].get(str(bid))
                                        for bid in sch['bosses'])})
    return {'vBossRushUnit':units,'bOpenHardMode':hard_open()}


def publish(ctx):
    S.add_push(ctx,22602,init_values(),'Boss book absolute period and reward state')


def guarded(op,fn):
    @functools.wraps(fn)
    def call(ctx):
        with S.LOCK:
            key=(op,int(ctx.get('seq') or 0),ctx.get('cs'),us.my_uid(),schedule()['id'])
            replies=ctx.setdefault('_bossbook_rpc_replies',{})
            replayable=op in (22605,22615,22619) and key[1]>0
            if replayable and key in replies:
                return replies[key]
            snapshot,original=copy.deepcopy(gamedata.doc()),copy.deepcopy(ctx)
            try:
                gate()
                result=fn(ctx)
                gamedata.flush()
                if replayable:
                    replies[key]=result
                    while len(replies)>64:
                        replies.pop(next(iter(replies)))
                return result
            except S.GuildError as exc:
                code=exc.code
            except Exception as exc:
                print('[bossbook] op=%s failed: %r'%(op,exc))
                code=3201
            gamedata.doc().clear();gamedata.doc().update(snapshot)
            ctx.clear();ctx.update(original);ctx['response_code']=code
            return proto2.enc_wrap(op+1,{}),'Boss book rejected %s'%code
    return call


def stage_boss(sid):
    return legacy.bossrush_stage_boss(int(sid))


def start(ctx,info,fights):
    bid=stage_boss(info['iStageId'])
    if not bid:
        return
    gate(bid)
    sid=info['iStageId']
    stage=cfg469.stage(sid)
    S.require(stage and fights,1200)
    previous=int(stage.get('m_PreStageId') or 0)
    S.require(not previous or gamedata.stage_score(previous)>0,3249)
    fields=S.fields(ctx)
    kind=legacy.bossrush_base()[bid]['m_Type']
    sch=schedule(kind)
    requested=S.number(fields,22)
    S.require(requested in (0,sch['id']))
    S.require(not int(info.get('iFightSceneType') or 0),3256)
    root=state()
    existing=root['fights'].get(str(info['iFightUid']))
    if existing:
        S.require(existing['stage']==sid and existing['issue']==sch['id'] and
                  existing['uid']==us.my_uid() and 'result' not in existing,1358)
        info['uiBossRushIssue']=sch['id']
        return
    profile=[]
    for h in fights:
        S.require(gamedata.hero(h['iHeroId']) is not None,1200)
        profile.append({'iHeroId':h['iHeroId'],'iBaseId':h['iBaseId'],
            **{key:h.get(key,0) for key in ('iLevel','iStarLevel','iAwakeningFlag','iSublimLevel',
                                           'iSkinId','uiHeroShapeId','bIsHiddenShape')},
            '_detail':{'iHeroId':h['iBaseId'],'iHeroUId':h['iHeroId'],
                       **{key:h.get(key,0) for key in ('iLevel','iStarLevel','iAwakeningFlag',
                           'iSublimLevel','iSkinId','iPower','mSkillLevel','uiHeroShapeId','bIsHiddenShape')}}})
        import equip_proto
        import artifact_proto
        profile[-1]['_detail']['vEquipData']=[equip_proto.equip_data(e) for e in gamedata.equips()
                                            if int(e.get('iHeroId') or 0)==h['iHeroId']]
        artifact=next((a for a in gamedata.artifacts() if int(a.get('iHeroId') or 0)==h['iHeroId']),None)
        if artifact:
            profile[-1]['_detail']['stArtifact']=artifact_proto.artifact_data(artifact)
    root['fights'][str(info['iFightUid'])]=dict(stage=sid,boss=bid,issue=sch['id'],uid=us.my_uid(),
        zone=us.my_zone(),heroes=copy.deepcopy(profile),practice=bool(info.get('_practice',S.number(fields,4))),
        formation=[{k:h.get(k,1 if k=='iSquadId' else 0) for k in ('iHeroId','iSquadId','iLordPosition')}
                   for h in fights],started=us.now())
    info['uiBossRushIssue']=sch['id']


def integral(payload):
    field=S.core()._field(payload,29)
    S.require(field is not None and field.typ==T_MAP)
    values=field.value[1]
    pairs={int(values[i].value):values[i+1] for i in range(0,len(values),2)}
    S.require(1 in pairs and pairs[1].typ==T_POS)
    score=int(pairs[1].value)
    S.require(0<=score<=0x7fffffff)
    return score


def finish(ctx):
    payload=S.core()._sub(S.fields(ctx),1)
    sid,uid=S.number(payload,0),S.number(payload,8)
    fight=state()['fights'].get(str(uid))
    S.require(fight and fight['uid']==us.my_uid() and fight['zone']==us.my_zone() and fight['stage']==sid)
    S.require(not S.number(S.fields(ctx),2),3256)
    bid=fight['boss'];gate(bid)
    sch=schedule(legacy.bossrush_base()[bid]['m_Type'])
    S.require(fight['issue']==sch['id'])
    points=integral(payload)
    stars=S.number(payload,1)
    used=S.number(payload,10)
    S.require(0<=stars<=3 and 0<=used<=86400000)
    signature=[points,stars,used]
    if 'result' in fight:
        S.require(fight['result']==signature,1358)
        return proto2.enc_wrap(10606,{'stSC':{'iStageId':sid,'iScore':stars,
                                               'mCommonScore':{1:points},
                                               'vReward':copy.deepcopy(fight.get('settlementRewards') or [])}}),'Boss book duplicate result'
    fight['result']=signature
    if not fight['practice'] and not S.number(payload,16):
        row=period(sch['id'])
        damage=gallery_war.hero_damage(payload,[{'uiHeroId':h['iHeroId']} for h in fight['heroes']])
        heroes=copy.deepcopy(fight['heroes'])
        for hero in heroes:
            values=damage.get(str(hero['iHeroId'])) or {}
            hero.update(iDamageNum=values.get('iDamageNum',0),iSufferNum=values.get('iSufferNum',0),
                        iTreatNum=values.get('iTreatNum',0),
                        ulOverflowDamageNum=values.get('ulOverflowDamageNum',0),
                        ulOverflowTreatNum=values.get('ulOverflowTreatNum',0))
            hero['_detail'].update({k:hero[k] for k in ('iDamageNum','iSufferNum','iTreatNum',
                                                       'ulOverflowDamageNum','ulOverflowTreatNum')})
        report={'iChallengeTime':us.now(),'iUsedTime':used,'iScore':points,'vHeroProfileData':heroes}
        row['reports'].setdefault(str(bid),[]).append(report)
        row['reports'][str(bid)]=row['reports'][str(bid)][-10:]
        old=row['best'].get(str(bid))
        if old is None or points>old['score']:
            row['best'][str(bid)]={'score':points,'report':report,'damage':damage}
        daily=row['daily'].get(str(bid)) or {}
        row['daily'][str(bid)]={'day':us.day_index(us.now()),'score':max(points,
            int(daily.get('score') or 0) if daily.get('day')==us.day_index(us.now()) else 0)}
        old=state()['book'].get(str(bid)) or {}
        if points>int(old.get('iScore') or 0):
            state()['book'][str(bid)]={'iBossId':bid,'iIssueId':sch['id'],'iScore':points,
                'iChallengeTime':us.now(),'vHero':[{'iBaseId':h['iBaseId'],'iLevel':h['iLevel'],
                    'iSublimLevel':h['iSublimLevel'],'iAwakeningFlag':h['iAwakeningFlag'],
                    'iSkinId':h['iSkinId'],'uiHeroShapeId':h['uiHeroShapeId'],
                    'bIsHiddenShape':h['bIsHiddenShape']} for h in heroes]}
        selected=grant_unclaimed(ctx,row,[bid],automatic=True)
        fight['settlementRewards']=[{'iID':iid,'iNum':num}
            for _,tier in selected for iid,num in tier['items']]
        if stars:
            gamedata.doc().setdefault('stages',{})[str(sid)]=max(stars,gamedata.stage_score(sid))
        if stars and S.number(payload,13):
            import handlers
            auto=handlers._parse_finish_auto_data(ctx['cs'])
            if auto['frame_infos']:
                gamedata.set_auto_challenge_record(sid,{
                    'fight_uid':uid,'frame_infos':auto['frame_infos'],
                    'frame_state_infos':auto['frame_state_infos'],
                    'hero_ids':[h['iHeroId'] for h in heroes],
                    'fight_heroes':fight['formation'],
                    'team_power':sum(h['_detail'].get('iPower',0) for h in heroes),
                    'updated_at':us.now()})
        S.add_push(ctx,20209,{'iBossId':bid,'stCmdFightReportUnit':report},'Boss book actual fight report')
        publish(ctx)
    # CmdFinishChallengeInfoSC.iScore is the ordinary 0-3 star result.  The
    # BossRush client reads its actual integral from mCommonScore[BossRush=1].
    # Omitting this map makes the battle-end UI fall back to 0 even though the
    # server has already persisted the correct score.
    return proto2.enc_wrap(10606,{'stSC':{'iStageId':sid,'iScore':stars,
                                           'mCommonScore':{1:points},
                                           'vReward':copy.deepcopy(fight.get('settlementRewards') or [])}}),'Boss book measured integral'


def reward_rows(row,bid):
    if row['schedule']['kind']==3:
        return [dict(dan=r['dan'],score=r['hpRange'],items=r['items']) for r in legacy.bossrush_hard_award(bid)]
    return legacy.bossrush_score_award(row['schedule']['scoreSign'],bid)


def grant(ctx,pairs):
    import shop_handlers
    import shop_sys
    grants=[]
    for iid,num in pairs:
        S.require(item_guard.known(iid) and num>0)
        kind,detail=shop_sys.grant(iid,num)
        grants.append(dict(itemId=iid,num=num,kind=kind,detail=detail))
    temp={'shop_push':shop_handlers._grant_box(grants)}
    pushes=shop_handlers.pushes(0,temp)
    if temp.get('equip_push'):
        import equip_handlers
        pushes.extend(equip_handlers.pushes(0,temp))
    ctx.setdefault('union_service_push',[]).extend(pushes)


def grant_unclaimed(ctx,row,boss_ids,automatic=False):
    """Credit newly earned score tiers exactly once and persist a receipt."""
    selected=[]
    for bid in boss_ids:
        S.require(bid in row['schedule']['bosses'])
        best=int(row['best'].get(str(bid),{}).get('score') or 0)
        if best<=0:
            continue
        claimed=row['claims'].get(str(bid)) or []
        for tier in reward_rows(row,bid):
            if tier['score']<=best and tier['dan'] not in claimed:
                selected.append((bid,tier))
    if not selected:
        return []
    items=[pair for _,tier in selected for pair in tier['items']]
    grant(ctx,items)
    for bid,tier in selected:
        row['claims'].setdefault(str(bid),[]).append(tier['dan'])
    row['receipts'].setdefault('rewards',[]).append({
        'time':us.now(),
        'tiers':[[bid,tier['dan']] for bid,tier in selected],
        'items':[list(pair) for pair in items],
        'automatic':bool(automatic),
    })
    return selected


def h_claim(ctx,hard=False):
    fields=S.fields(ctx)
    issue=S.number(fields,0)
    row=period(issue)
    S.require(row['schedule']['kind']==(3 if hard else 1))
    S.require(not hard or hard_open(),3249)
    ids=[S.number(fields,1)] if hard else S.core()._vec_ints(fields,2)
    S.require(ids and len(set(ids))==len(ids))
    selected=grant_unclaimed(ctx,row,ids,automatic=False)
    publish(ctx)
    return proto2.enc_wrap(22620 if hard else 22606,{}),'Boss book claim'


def h_shop(ctx,buy=False):
    sch=schedule();row=period(sch['id'])
    products=legacy.bossrush_shop(sch['shopId'])
    if not buy:
        return proto2.enc_wrap(22614,{'iIssueId':sch['id'],'vShopLimit':[
            {'iProductId':p['productId'],'iBoughtNum':proto2.force0(row['shop'].get(str(p['productId']),0))}
            for p in products]}),'Boss book shop'
    fields=S.fields(ctx)
    pid,num=S.number(fields,0),S.number(fields,1)
    product=next((p for p in products if p['productId']==pid),None)
    S.require(product and 0<num<=10000)
    old=row['shop'].get(str(pid),0)
    S.require(not product['limitNum'] or old+num<=product['limitNum'],1200)
    costs=[(i,n*num) for i,n in product['price']]
    S.require(all(gamedata.item_count(i)>=n for i,n in costs),1200)
    import builders
    for iid,n in costs:
        S.require(gamedata.spend_item(iid,n),1200)
    ctx.setdefault('union_service_push',[]).extend(builders.reward_pushes([(i,-n) for i,n in costs]))
    grant(ctx,[(i,n*num) for i,n in product['item']])
    row['shop'][str(pid)]=old+num
    return proto2.enc_wrap(22616,{}),'Boss book shop purchase'


def rank_unit(row,bid):
    best=row['best'].get(str(bid)) or {}
    return {'stRole':S.core()._player_dict(us.my_zone(),us.my_uid()),'iScore':best.get('score',0),
            'iRoleLevel':us.my_level(),'sRoleName':us.my_name(),
            'iUnionId':int(us.union().get('id') or 0),
            'vHeroData':[h['_detail'] for h in best.get('report',{}).get('vHeroProfileData',[])]}


def h_rpc(ctx,op):
    fields=S.fields(ctx)
    if op==22601:
        # Repair eligible rewards from prior settlements on refresh, including
        # an active period whose client omitted the separate claim request.
        for row in state()['periods'].values():
            grant_unclaimed(ctx,row,row['schedule']['bosses'],automatic=True)
        return proto2.enc_wrap(22602,init_values()),'Boss book init'
    if op==22617:
        return proto2.enc_wrap(22618,{'mBossRushBook':state()['book']}),'Boss book best records'
    if op==22613 or op==22615:
        return h_shop(ctx,buy=op==22615)
    if op in (22605,22619):
        return h_claim(ctx,hard=op==22619)
    issue=S.number(fields,1 if op==22609 else 3 if op==22611 else 0)
    row=period(issue)
    if op==22607:
        ids=S.core()._vec_ints(fields,1) or row['schedule']['bosses']
        S.require(all(b in row['schedule']['bosses'] for b in ids))
        ranks={b:rank_unit(row,b) for b in ids if row['best'].get(str(b))}
        return proto2.enc_wrap(22608,{'iIssueId':issue,'vTopRank':ranks,
            'mSelfRank':{b:1 for b in ranks},'mSelfPercent':{b:100 for b in ranks}}),'Boss book local first rank'
    bid=S.number(fields,0 if op==22609 else 4 if op==22611 else 1)
    S.require(bid in row['schedule']['bosses'])
    if op==22609:
        return proto2.enc_wrap(22610,{'vFightReport':row['reports'].get(str(bid),[])}),'Boss book real reports'
    best=row['best'].get(str(bid)) or {}
    if op==22603:
        return proto2.enc_wrap(22604,{'vRankList':[rank_unit(row,bid)] if best else [],
            'iSelfRank':proto2.force0(1 if best else 0),'iBestScore':proto2.force0(best.get('score',0)),
            'iSelfPercent':proto2.force0(100 if best else 0),'mDamageEx':best.get('damage') or {},
            'vBestRecord':[h['iBaseId'] for h in best.get('report',{}).get('vHeroProfileData',[])]}),'Boss book local rank'
    S.require(S.number(fields,0)==us.my_zone() and S.number(fields,1)==us.my_uid())
    requested=S.number(fields,2);when=S.number(fields,5)
    reports=([best['report']] if not when and best else list(reversed(row['reports'].get(str(bid),[]))))
    hero=next((h['_detail'] for r in reports if when in (0,r['iChallengeTime'])
               for h in r['vHeroProfileData'] if requested in (h['iHeroId'],h['iBaseId'])),None)
    S.require(hero is not None,1200)
    return proto2.enc_wrap(22612,{'stHeroData':hero}),'Boss book saved hero snapshot'


def install(handlers):
    for op in range(22601,22620,2):
        handlers[op]=guarded(op,functools.partial(h_rpc,op=op))
    old_start,old_finish=handlers[10603],handlers[10605]
    old_restart=handlers[10617]
    begin=guarded(10603,old_start)
    end=guarded(10605,finish)
    handlers[10603]=lambda ctx: (begin(ctx) if stage_boss(S.number(S.fields(ctx),0)) else old_start(ctx))
    handlers[10605]=lambda ctx: (end(ctx) if stage_boss(S.number(S.core()._sub(S.fields(ctx),1),0)) else old_finish(ctx))
    restart=guarded(10617,old_restart)
    handlers[10617]=lambda ctx: (restart(ctx) if stage_boss(S.number(S.fields(ctx),0) or
        (ctx.get('fight') or {}).get('stage',0)) else old_restart(ctx))
