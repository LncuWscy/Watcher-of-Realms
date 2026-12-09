"""Opt-in mechanics for the four announced v54 pools; existing pools are untouched."""
POOL_IDS=frozenset((29203,29204,39204,49082))
LEGENDARY_UP_PERCENT={29203:50,29204:50,49082:30}


def rule(gacha,pid):
    pid=int(pid or 0)
    if pid not in POOL_IDS:
        return None
    return next((r for r in gacha.event_config().get('limited_pools',[])
                 if int(r.get('pool_id') or 0)==pid and r.get('source_version')=='1.6.54.853.1'),None)


def ledger(gacha,spec,create=False):
    events=gacha.state()['events']
    root=events.setdefault('global54',{}) if create else events.get('global54',{})
    key=spec['event_key']+':'+str(spec['pool_id'])
    if create:
        return root.setdefault(key,dict(count=0,claimed=False,claimedAt=0,misses=0,boostComplete=False))
    return root.get(key,{})


def candidates(gacha,pool,quality):
    spec=rule(gacha,pool.get('id'))
    if spec is None:
        return None
    ups=set(map(int,spec['up_hero_ids']))
    heroes=[h for h in pool['heroes'] if int(h[2])==int(quality)]
    share=LEGENDARY_UP_PERCENT.get(int(spec['pool_id'])) if int(quality)==5 else None
    if share is not None:
        up_count=sum(int(h[1]) in ups for h in heroes)
        other_count=len(heroes)-up_count
        if not up_count or not other_count:
            return [(h,1) for h in heroes]
        # Scale each group's individual weights so its total is exactly its share.
        return [(h,share*other_count if int(h[1]) in ups else (100-share)*up_count)
                for h in heroes]
    progress=ledger(gacha,spec)
    extra=0
    if int(quality)==5 and not progress.get('boostComplete'):
        extra=max(0,int(progress.get('misses') or 0))*int(spec.get('progressive_up_step') or 0)
    weight=int(spec['relative_up_weight'])+extra
    return [(h,weight if int(h[1]) in ups else 1)
            for h in heroes]


def record(gacha,pool,hero_id,quality):
    spec=rule(gacha,pool.get('id'))
    if spec is None or int(quality)!=5 or not int(spec.get('progressive_up_step') or 0):
        return
    if int(spec['pool_id']) in LEGENDARY_UP_PERCENT:
        return
    row=ledger(gacha,spec,True)
    if row.get('boostComplete'):
        return
    if int(hero_id) in set(map(int,spec['up_hero_ids'])):
        # The one boost opportunity is consumed only after it has been activated.
        if int(row.get('misses') or 0)>0:
            row.update(boostComplete=True,misses=0)
    else:
        row['misses']=max(0,int(row.get('misses') or 0))+1


def guarantee_spec(gacha,pid):
    spec=rule(gacha,pid)
    if spec is None or not spec.get('single_hero_guarantee'):
        return None
    single=spec['single_hero_guarantee']
    return dict(hero_id=int(single['hero_id']),count=int(single['count']),
                name='\u6781\u5fc3',global54=True,once=True,event=spec)


def guarantee_snapshot(gacha,spec):
    row=ledger(gacha,spec['event'],True)
    maximum=int(spec['count'])
    row['count']=max(0,min(int(row.get('count') or 0),maximum))
    return dict(poolId=int(spec['event']['pool_id']),heroId=int(spec['hero_id']),name=spec['name'],
        count=row['count'],maximum=maximum,claimed=bool(row.get('claimed')),
        claimedAt=int(row.get('claimedAt') or 0),once=True,_state=row)


def description(gacha,pool):
    spec=rule(gacha,pool.get('id'))
    if spec is None:
        return None
    share=LEGENDARY_UP_PERCENT.get(int(spec['pool_id']))
    if share is None:
        text=('\u5404\u54c1\u8d28\u5185UP\u82f1\u96c4\u7684\u521d\u59cb\u76f8\u5bf9\u6743\u91cd\u4e3a%d\u500d\u3002'
              %int(spec['relative_up_weight']))
    else:
        text=('\u5e38\u89c4\u83b7\u5f97\u4f20\u8bf4\u82f1\u96c4\u65f6\uff0cUP\u4f20\u8bf4\u5408\u8ba1\u6982\u7387\u4e3a%d%%\u3002'
              '\u6307\u5b9a\u82f1\u96c4\u4e0e\u9886\u4e3b\u4fdd\u5e95\u6309\u539f\u89c4\u5219\u7ed3\u7b97\u3002'%share)
    step=int(spec.get('progressive_up_step') or 0)
    if step and share is None:
        text+=('\u9996\u6b21\u83b7\u5f97\u975eUP\u4f20\u8bf4\u540e\uff0c\u6bcf\u6b21\u518d\u83b7\u5f97\u975eUP\u4f20\u8bf4\uff0c'
               '\u4f20\u8bf4UP\u76f8\u5bf9\u6743\u91cd\u589e\u52a0%d\u500d\uff0c\u76f4\u5230\u83b7\u5f97\u4f20\u8bf4UP\u3002'
               '\u8be5\u9012\u589e\u673a\u5236\u672c\u671f\u4ec5\u751f\u6548\u4e00\u6b21\u3002'%step)
    if spec.get('single_hero_guarantee'):
        text+='\u6781\u5fc3200\u62bd\u4fdd\u8bc1\u4ec5\u751f\u6548\u4e00\u6b21\uff0c\u63d0\u524d\u83b7\u5f97\u540e\u5b8c\u6210\u3002'
    return text
