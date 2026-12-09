"""DLC-only adapters for the existing quest list, evaluation and claim pipeline."""
import copy
import os
import threading
from functools import lru_cache,wraps

import dlc_config as cfg
import dlc_runtime as R
import dlc_season
import gamedata
import union_state as us

_context=threading.local()
_installed=False


def enabled():
    return os.environ.get('WOR_DLC_MAP_RUNTIME','0')=='1'


@lru_cache(maxsize=1)
def definitions():
    return {row['m_ID']:row for row in cfg.rows('Quest') if row['m_QuestType']==63}


def selected():
    try:season=cfg.season(us.now())
    except ValueError:return set()
    source=cfg.extensions().get('DLCQuest')
    rows=source['rows'] if source else cfg.rows('DLCQuest')
    ids={row['questId'] for row in rows if row['passPeriod']==season['m_PassPeriod']}
    if ids-definitions().keys():raise R.Rejected('DLC quest list references missing definitions')
    return ids


def progress():
    return dlc_season.activate(cfg.season(us.now()))


def count(key,amount=1):
    root=progress();counters=root.setdefault('questCounters',{})
    counters[key]=counters.get(key,0)+amount;us.mark()


def conditions(qid):
    row=definitions().get(int(qid))
    if not row:return []
    root=progress();runtime=R.state();counters=root.get('questCounters',{});result=[]
    for text in row['m_QuestComplete'].split(';'):
        if not text:continue
        pieces=text.split('/');cid=int(pieces[0]);values=[int(value) for value in pieces[1:]]
        current=0;target=values[0] if values else 1;known=True
        if cid==49000:
            target=1;_,data=R.active_map();chess=data['mChess'].get(str(values[0]))
            if chess:
                event_ids=chess.get('_eventUids',[])
                for eid in event_ids:
                    event=data['mEventData'][str(eid)];event_row=cfg.get('DLCEvent',event['uiEventCfgId'])
                    if event_row['m_EventTypeID']==105 and event['uiEventStatus']==R.COMPLETED:current=1
                    if event_row['m_EventTypeID']==106 and root.get('finalBossRecords',{}).get(
                            event_row['m_EventParameter'],{}).get('bestScore',0)>0:current=1
            else:
                for event in data['mEventData'].values():
                    event_row=cfg.get('DLCEvent',event['uiEventCfgId'])
                    if event_row['m_EventTypeID']==105:
                        import dlc_bosses
                        boss=dlc_bosses.boss_config(event_row)
                        unit,_=dlc_bosses.stage_hp(boss['m_StageID'])
                        if unit==values[0] and event['uiEventStatus']==R.COMPLETED:current=1
        elif cid==49800:current=counters.get('towerChallenges',0)
        elif cid==49900:current=counters.get('chests',0)
        elif cid==50100 and len(values)==2:
            target=values[0]
            current=sum(1 for base in runtime['cards'] if cfg.get('Card',int(base))['m_Rarity']==values[1])
        elif cid==50200:current=sum(bool(base) for base in runtime['cardPlan'])
        elif cid==49200:
            target=1;_,data=R.active_map();chess=data['mChess'].get(str(values[0]))
            current=int(bool(chess) and not chess['uiCurEventId'])
        elif cid==49300:current=root['seasonRankId']
        else:known=False;target=1
        result.append({'cid':cid,'cur':current,'target':target,'ok':known and current>=target,
                       'kind':'s' if known else 'u','key':'dlc_season','desc':''})
    return result


def claim(qid):
    qid=int(qid)
    if qid not in selected():return False,'dlc_quest_not_in_active_pass',[]
    root=progress()
    if qid in root.get('claimedQuestIds',[]):return False,'already',[]
    checks=conditions(qid)
    if not checks or not all(value['ok'] for value in checks):return False,'not_done',[]
    player=gamedata.doc();before=copy.deepcopy(player);temporary={}
    try:
        rewards=cfg.pairs(definitions()[qid]['m_QuestRewards'])
        R.reward(rewards,temporary)
        root.setdefault('claimedQuestIds',[]).append(qid);us.mark()
    except Exception:
        player.clear();player.update(before)
        raise
    ctx=getattr(_context,'current',None)
    if ctx is not None:ctx.setdefault('dlc_push',[]).extend(temporary.get('dlc_push',[]))
    return True,'ok',[(iid,num,0) for iid,num in rewards]


def install():
    global _installed
    if _installed:return
    import questcfg
    import questengine as engine
    import quest_handlers
    original_quests=questcfg.QUESTS
    merged_cache=None
    def quests():
        nonlocal merged_cache
        original=original_quests()
        if not enabled():return original
        ids=frozenset(selected())
        cached=merged_cache
        if cached is not None and cached[0] is original and cached[1]==ids:
            return cached[2]
        merged={key:value for key,value in original.items() if int(value['m_QuestType'])!=63}|{
            qid:definitions()[qid] for qid in ids}
        # Cache definitions only; quest evaluation/claims still use live progress.
        # Replacing the base config or changing the active pass invalidates it.
        merged_cache=(original,ids,merged)
        return merged
    questcfg.QUESTS=quests
    def scope(qid):return enabled() and int(qid) in definitions()
    previous=engine.eval_conds
    def evaluate(qid,now=None):
        if not scope(qid):return previous(qid,now)
        if int(qid) not in selected():
            return [{'cid':0,'cur':0,'target':1,'ok':False,'kind':'u','key':'dlc_unavailable','desc':''}]
        return conditions(qid)
    engine.eval_conds=evaluate
    old_claimed=engine.is_claimed
    def is_claimed(qid):
        if not scope(qid):return old_claimed(qid)
        return int(qid) in selected() and int(qid) in progress().get('claimedQuestIds',[])
    engine.is_claimed=is_claimed
    old_locked=engine.locked
    def locked(qid,now=None):
        return int(qid) not in selected() if scope(qid) else old_locked(qid,now)
    engine.locked=locked
    old_visible=engine.visible
    def visible(qid,now=None):
        return int(qid) in selected() if scope(qid) else old_visible(qid,now)
    engine.visible=visible
    old_claim=engine._claim
    def take(qid,now=None):
        return claim(qid) if scope(qid) else old_claim(qid,now)
    engine._claim=take
    def contextual(fn):
        @wraps(fn)
        def wrapped(ctx,*args,**kwargs):
            previous=getattr(_context,'current',None);_context.current=ctx
            try:return fn(ctx,*args,**kwargs)
            finally:_context.current=previous
        return wrapped
    for name in ('h_take','h_take_all','h_period_take','h_special','h_submit_item'):
        setattr(quest_handlers,name,contextual(getattr(quest_handlers,name)))
    _installed=True
