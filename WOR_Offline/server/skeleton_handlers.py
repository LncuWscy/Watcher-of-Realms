"""Opt-in LittleSkeleton RPCs; no registration in the normal launch chain yet."""
from pathlib import Path
import copy
import json
import os
import math
import struct
import sys

from skeleton_state import Configuration,Progress,Rejected


def install(handlers,folder,mode='validation'):
    import gamedata,proto2,union_state
    from dlc_wire import parse_fields
    from sdp import T_SBEG,T_POS,T_NEG
    folder=Path(folder)
    config=Configuration(json.loads((folder/'config.json').read_text()))
    protocol=json.loads((folder/'protocol.json').read_text())
    if mode not in ('validation','entry'):raise ValueError('Unknown skeleton server mode')
    owned=(31501,) if mode=='entry' else tuple(range(31501,31538,2))+(30601,30603,30605)
    conflicts=sorted(set(handlers).intersection(owned))
    if conflicts:raise RuntimeError('Exploration handler conflict: '+repr(conflicts))
    proto2.SC()
    # Keep unrelated legacy schemas intact; only add the new exploration RPCs.
    for name,fields in protocol['struct'].items():
        if name not in proto2._doc['struct']:proto2._doc['struct'][name]=fields
    for op,spec in protocol['sc'].items():
        if 31501<=int(op)<=31538 or 20375<=int(op)<=20380:proto2._doc['sc'][op]=spec
    def progress(ctx=None):
        economy=None
        if ctx is not None:
            def spend(iid,count):
                if not gamedata.spend_item(iid,count):return False
                ctx.setdefault('skeleton_items',[]).append((iid,-count));return True
            def add(iid,count):
                gamedata.add_item(iid,count)
                ctx.setdefault('skeleton_items',[]).append((iid,count))
            economy={'count':gamedata.item_count,'spend':spend,'add':add}
        return Progress(config,gamedata.doc(),union_state.now,economy)
    def request(ctx):
        fields,end=parse_fields(ctx['cs'])
        if end!=len(ctx['cs']):raise Rejected('Trailing exploration request data')
        return {field.tag:field for field in fields}
    def number(fields,tag,default=0):
        field=fields.get(tag)
        if field is None:return default
        if field.typ not in (T_POS,T_NEG) or type(field.value) is not int or field.value<0:
            raise Rejected('Invalid exploration integer')
        return field.value
    def info(p):
        root=p.state();altar=root['altar'];hall=root.get('hall',{'level':0})
        master=root['master']
        return {'stDeadAltar':{'uiLevel':proto2.force0(altar['level']),
            'uiSoulPoints':proto2.force0(0),'uiLastCollectTime':altar['collectedAt']},
            'stHeroHall':{'uiLevel':proto2.force0(hall['level']),'vOwnHero':[],
                'vEmployableHero':[],'uiDayRefreshNum':proto2.force0(0)},
            'stUnderworldBook':{'mAttrLevels':{int(k):v for k,v in root['book'].items()}},
            'stMemoryGallery':{'vNodes':[]},'stGodBlessing':{'vUnlockedRewards':root['blessings'],
                'uiPoints':proto2.force0(0)},'uiStageTeamMaxHeroNum':1,'vTeamHeroId':[],
            'stMountInfo':{'uiSelectMount':proto2.force0(root['mount']),
                'bRide':root['riding'],'vOwnMount':root['mounts']},
            'stMasterInfo':{'uiHeroBaseId':master['hero'],'uiLevel':master['level'],
                'uiStarLevel':1,'uiSublimLevel':proto2.force0(0),'mSkillLevel':{},'uiHeroUid':proto2.force0(0)}}
    actions={31503:lambda p,f:p.building_upgrade(201),31505:lambda p,f:p.building_upgrade(201),
        31507:lambda p,f:p.collect_altar(),31511:lambda p,f:p.building_upgrade(202),
        31513:lambda p,f:p.building_upgrade(202),31517:lambda p,f:p.upgrade_talent(number(f,0)),
        31523:lambda p,f:p.claim_blessing(number(f,0)),31525:lambda p,f:p.select_mount(number(f,0)),
        31535:lambda p,f:p.ride(bool(number(f,0))),31527:lambda p,f:p.level_up_master()}
    response_keys={31503:'stDeadAltar',31505:'stDeadAltar',31507:'stDeadAltar',
        31511:'stHeroHall',31513:'stHeroHall',31517:'stUnderworldBook',31523:'stGodBlessing',31535:'stMountInfo'}
    def handle(op,ctx):
        with gamedata._lock:
            player=gamedata.doc();before=copy.deepcopy(player);eid=0
            try:
                p=progress(ctx);fields=request(ctx)
                if op==30601:
                    worlds=[]
                    for cid in (301,302):
                        try:world=copy.deepcopy(p.open_copy(cid))
                        except Rejected:continue
                        world['mActor']={int(k):v for k,v in world['mActor'].items()}
                        world['mEventData']={int(k):v for k,v in world['mEventData'].items()}
                        worlds.append(world)
                    body={'stBigMap':{'vCopies':worlds,'mResourceGroup':{}}}
                elif op==31501:body=info(p)
                elif op==30603:
                    cid=number(fields,0);world=p.open_copy(cid)
                    if number(fields,1)!=world['uiCopyUid']:raise Rejected('Copy UID mismatch')
                    eid=number(fields,3);field=fields.get(4)
                    if not field or field.typ!=5 or field.value[0]!=1:
                        raise Rejected('Missing native event completion')
                    entry=field.value[1][0]
                    if entry.typ!=T_SBEG:raise Rejected('Invalid native event completion')
                    values={item.tag:item for item in entry.value}
                    if number(values,0)!=1 or number(values,1)!=1:
                        raise Rejected('Unsupported native event result')
                    old=copy.deepcopy(world)
                    p.trigger(cid,eid,True)
                    pushes=ctx.setdefault('skeleton_push',[])
                    removed=[int(k) for k in old['mActor'] if k not in world['mActor']]
                    if removed:pushes.append((20258,{'uiCopyId':cid,'vActor':removed}))
                    added=[v for k,v in world['mActor'].items() if old['mActor'].get(k)!=v]
                    if added:pushes.append((20259,{'uiCopyId':cid,'vActor':added}))
                    events=[v for k,v in world['mEventData'].items() if old['mEventData'].get(k)!=v]
                    if events:pushes.append((20260,{'uiCopyId':cid,'vEvent':events}))
                    body={'uiEventId':eid,'iErrorRet':proto2.force0(0)}
                elif op==30605:
                    field=fields.get(0)
                    if not field or field.typ!=T_SBEG:raise Rejected('Missing map position')
                    values={item.tag:item for item in field.value}
                    position={}
                    for tag,name in enumerate(('dPositionX','dPositionY','dPositionZ','dRotation')):
                        value=values.get(tag)
                        if value is None:coordinate=0.0
                        elif value.typ not in (2,3):raise Rejected('Invalid coordinate wire type')
                        else:
                            coordinate=struct.unpack('<f' if value.typ==2 else '<d',
                                value.value.to_bytes(4 if value.typ==2 else 8,'little'))[0]
                        position[name]=coordinate
                    position['uiContainerId']=number(values,4)
                    cid=number(fields,1);world=p.open_copy(cid)
                    if number(fields,2)!=world['uiCopyUid']:raise Rejected('Copy UID mismatch')
                    p.set_position(cid,position);body={'iRet':proto2.force0(0)}
                elif op in actions:
                    p.require_stage(1005003)
                    if op in (31503,31511):
                        key='altar' if op==31503 else 'hall'
                        if p.state().get(key,{}).get('level',0)!=0:raise Rejected('Building already unlocked')
                    if op in (31505,31513):
                        key='altar' if op==31505 else 'hall'
                        if p.state().get(key,{}).get('level',0)==0:raise Rejected('Building is locked')
                    if op==31535 and number(fields,0) not in (0,1):raise Rejected('Invalid mount toggle')
                    master_before=copy.deepcopy(p.state()['master'])
                    actions[op](p,fields)
                    if op==31525:body={'uiMountId':p.state()['mount']}
                    elif op==31527:
                        body={}
                        if master_before!=p.state()['master']:
                            ctx.setdefault('skeleton_push',[]).append((20376,{'stMasterInfo':info(p)['stMasterInfo']}))
                    else:
                        key=response_keys[op];body={key:info(p)[key]}
                    union_state.mark()
                else:raise Rejected('Exploration operation is not paired yet')
                result=proto2.enc_wrap(op+1,body)
                union_state.mark()
                return result,'LittleSkeleton source-configured response'
            except (Rejected,ValueError,KeyError) as exc:
                player.clear();player.update(before)
                ctx.pop('skeleton_items',None);ctx.pop('skeleton_push',None)
                ctx['response_code']=-1;ctx['skeleton_failure']=str(exc)
                body={'uiEventId':eid,'iErrorRet':-1} if op==30603 else {}
                return proto2.enc_wrap(op+1,body),'LittleSkeleton rejected: '+str(exc)
    for op in owned:
        handlers[op]=lambda ctx,op=op:handle(op,ctx)
    return {'config':config,'progress':progress,'info':info}


def pushes(ctx):
    import builders,proto2
    result=builders.reward_pushes(ctx.pop('skeleton_items',[]))
    for op,body in ctx.pop('skeleton_push',[]):
        result.append((op,proto2.enc_wrap(op,body),'LittleSkeleton progress update'))
    return result
