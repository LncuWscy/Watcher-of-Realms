"""DLC auto battles only use replay data bound to earned settlements."""
import copy

import dlc_config as cfg
import dlc_runtime as R
import gamedata
import proto2
import union_state as us


def get(stage):
    row=R.state().get('replays',{}).get(str(stage))
    if not row or row['owner']!=us.my_uid() or row['season']!=cfg.season(us.now())['m_SeasonID']:
        raise R.Rejected('No earned DLC replay in the current season')
    if any(not gamedata.hero(hero) for hero in row['heroes']):raise R.Rejected('Replay hero is no longer owned')
    deck=[{'iID':base,'iNum':R.state()['cards'][str(base)]} for base in R.state()['cardPlan'] if base]
    if deck!=row['cards']:raise R.Rejected('Replay card deck changed; a new manual record is needed')
    return row


def validate(stage,config,heroes,formation):
    row=get(stage)
    if row['difficulty']!=config['difficulty'] or row.get('multiplicities',{})!=config.get('multiplicities',{}):
        raise R.Rejected('Replay difficulty does not match this battle')
    if row['heroes']!=heroes or [list(member) for member in formation]!=row['formation']:
        raise R.Rejected('Replay formation does not match this battle')
    return row


def eligible(record):
    return record.get('settled') and not record['practice'] and not record.get('auto') and (
        record.get('score',0)>0 or record.get('damage',0)>0)


def save(record,uid,frames,states,ctx):
    if not eligible(record) or not frames:return False
    row={'owner':record['uid'],'season':record['season'],'fight':uid,'stage':record['stage'],
         'heroes':copy.deepcopy(record['heroes']),'formation':[list(member) for member in record['formation']],
         'cards':copy.deepcopy(record['cards']),'difficulty':record['config']['difficulty'],
         'multiplicities':record['config'].get('multiplicities',{}),
         'frames':frames,'states':states,'updated':us.now()}
    R.state().setdefault('replays',{})[str(record['stage'])]=row
    ctx.setdefault('dlc_push',[]).append((20275,{'vStageList':[{
        'iStageId':record['stage'],'iAutoChallengeFightUid':uid,'bCanAutoChallenge':1,
        'bSweepValid':proto2.force0(0)}]}))
    us.mark();return True


def capture(record,uid,fields,ctx):
    import handlers
    if not eligible(record):return False
    values=list(fields.values())
    return save(record,uid,handlers._frame_infos(values,14),handlers._frame_state_infos(values,30),ctx)


@R.guarded(10611)
def read(ctx):
    import dlc_battle
    if not dlc_battle.enabled():raise R.Rejected('DLC map runtime is not enabled')
    stage=R.number(R.top(ctx),0);row=get(stage)
    fights=gamedata.hero_fights(row['heroes'])
    if len(fights)!=len(row['heroes']):raise R.Rejected('Replay hero attributes unavailable')
    import handlers
    handlers._apply_team_battle_context(fights,row['formation'],us.my_uid())
    return proto2.enc_wrap(10612,{'iStageId':stage,'iFightUid':row['fight'],
        'vFrameInfos':row['frames'],'stFrameStateInfo':{'vFrameStateInfos':row['states']},
        'vFightHeros':[dict(zip(('iHeroId','iSquadId','iLordPosition'),member)) for member in row['formation']],
        'vHeroFight':fights,'iDeployNum':len(fights),'uiTeamPower':sum(hero.get('iPower',0) for hero in fights)}),'DLC earned auto replay'


@R.guarded(10613)
def upload(ctx):
    import dlc_battle
    if not dlc_battle.enabled():raise R.Rejected('DLC map runtime is not enabled')
    fields=R.top(ctx);stage=R.number(fields,0);uid=R.number(fields,1)
    record=R.state().get('pendingBattles',{}).get(str(uid))
    if not record or record['uid']!=us.my_uid() or record['season']!=cfg.season(us.now())['m_SeasonID'] or record['stage']!=stage:
        raise R.Rejected('Replay has no matching owned battle settlement')
    import handlers
    values=list(fields.values())
    if not save(record,uid,handlers._frame_infos(values,2),handlers._frame_state_infos(values,3),ctx):
        raise R.Rejected('Replay requires real frames and an earned manual battle result')
    return proto2.enc_wrap(10614,{'iErrorCode':proto2.force0(0)}),'DLC settlement replay saved'


def wrap(previous,fn):
    def handler(ctx):
        import dlc_battle
        if dlc_battle.is_dlc_stage(R.number(R.top(ctx),0)):return fn(ctx)
        return previous(ctx)
    return handler
