# -*- coding: utf-8 -*-
"""Cmd_Stage_StartChallenge_SC(10604) 构造器（阶段415）。

【结构（游戏内实测）】
Cmd_Stage_StartChallenge_SC 5 字段：
    0 iId            8
    1 stInfo         Struct (CmdStartChallengeInfo, 54 字段)
    2 iChapterTeamId 8
    3 iFightSceneType 8
    4 iDeployNum     8

CmdStartChallengeInfo（stInfo）关键字段：
    0  iStageId       8    关卡 id（= 1001001）
    1  iRandomNum     8
    2  iRoleUid       10   Int64 角色 uid
    3  vHeroFight     14   Vector<CmdHeroFight> 上阵英雄
    4  iFightUid      10   Int64 战斗实例 uid
    5  stHireHeroData 17   Struct
    6  stBossData     17   Struct
    7  iPractice      8
    8  mEmbattleData  15   Struct
    9  mOpponentHeroFight 15 Struct
   10  iStageLevel    8
   11  vExtensionGroup 14  Vector
   12  vGlobalSkill   14   Vector
   13  mmLordSkill    15   Struct
   14  vRoleSkill     14   Vector
   15  iActivityId    8
   16  iAutoFightUseNum 8
   17  mOpponentFrameInfos 15 Struct
   18  bAutoFight     1
   19  mmLordSkillLevel 15 Struct
   20  iSRPGEventId   8
   21  iTeamId        8
   22  mEmbattleSoldierData 15 Struct
   23  iEnergyCost    8
   24  mFrameStateInfo 15 Struct
   25  iFightSceneType 8
   26  iMultiple      8
   27  vRaidCostTicket 14 Vector
   28  vDifficultyEntryId 14 Vector
   29  iTeamPower     8
   30  uiRoleZoneId   10  Int64
   ...

CmdHeroFight（vHeroFight 元素）17 字段：
    1  iHeroId        8
    2  iBaseId        8
    3  iLevel         8
    4  iPotentialLevel 8
    6  mSkillLevel    15
    8  iStarLevel     8
    9  iSublimLevel   8
   10  vSkills        14
   11  mAttr          15
   12  isNotHiredHero 1
   13  iSquadId       8
   14  iLordPosition  8
   15  iAwakeningFlag 8
   16  iPower         8
   17  iSkinId        8
   18  uiHeroShapeId  8
   19  bIsHiddenShape 1

【为什么之前会崩溃】
之前对 10603 用非 0 rspCode 拒绝，后来放开后返回空 SC（rspcode=0），
客户端拿不到 stInfo 战斗数据 -> 加载战斗场景原生崩溃。
本构造器给足 stInfo 关键字段，让客户端能正常进入战斗。
"""
import io
import os
import sys
import time
import threading

sys.path.insert(0, r"D:\WOR_Offline\server")
sys.stdout.reconfigure(encoding="utf-8")

from sdp import w_sbeg, w_send, w_pos, w_str, w_header, w_varint, w_map, w_vec, T_VEC, T_MAP
import battle_attr

OUT_SBEG = 0
OUT_SEND = 0

# 战斗实例 id 自增
_fight_uid_lock = threading.Lock()
_fight_uid = {"value": int(time.time() * 1000) % 1000000000}


def next_fight_uid():
    with _fight_uid_lock:
        _fight_uid["value"] = (_fight_uid["value"] + 1) % 900000000
        return 900000000 + _fight_uid["value"]


def hero_fight(iHeroId, iBaseId, iLevel=1, iStarLevel=1, iPower=0,
               iPotentialLevel=0, iSublimLevel=0, iAwakeningFlag=0,
               iSkinId=0, iSquadId=0, iLordPosition=0, mSkillLevel=None,
               vSkills=None, mAttr=None, isNotHiredHero=False, uiHeroShapeId=0,
               bIsHiddenShape=False):
    """构造一个 CmdHeroFight（元素体，不含外层 SBeg/SEnd）。

    注意：字段 tag 从 1 开始（iHeroId=tag1），与 Definition 一致。

    [阶段463 ★] tag11 = mAttr 是英雄战斗属性的**唯一来源**。
      `CreateBattleHero`(0x8723B0) 先用 CData_Unit 模板造一个
      iAtk=非数值 / iDef=0 / iHp=1 的空壳，再拿 mAttr 逐条 SetTableEnumAttr 覆盖；
      mAttr 为空时直接返回空壳（错误码 966，静默）。
      不下发 = 英雄 0 攻击、0 防御、1 血 -> 双方都不掉血、战斗打不完。
    """
    b = bytearray()
    b += w_pos(1, iHeroId)          # iHeroId
    b += w_pos(2, iBaseId)          # iBaseId
    if iLevel:
        b += w_pos(3, iLevel)       # iLevel
    if iPotentialLevel:
        b += w_pos(4, iPotentialLevel)
    # tag6 mSkillLevel: key 是 Unit.m_HeroSkillLevelupList 的 0-based 下标。
    # 省略它会让异常兜底战斗退回 1 级技能，与英雄详情显示不一致。
    if mSkillLevel:
        pairs = []
        for key, value in mSkillLevel.items():
            try:
                pairs.append((w_pos(0, int(key)), w_pos(0, int(value))))
            except (TypeError, ValueError):
                continue
        if pairs:
            b += w_map(6, pairs)
    if iStarLevel:
        b += w_pos(8, iStarLevel)   # iStarLevel
    if iSublimLevel:
        b += w_pos(9, iSublimLevel)
    # tag10 vSkills: supplemental advancement/awakening/gear skills.
    if vSkills:
        skill_items = vSkills.items() if isinstance(vSkills, dict) else vSkills
        encoded = []
        for item in skill_items:
            try:
                if isinstance(item, dict):
                    skill_id = int(item.get("iID") or 0)
                    skill_level = int(item.get("iNum") or 0)
                else:
                    skill_id, skill_level = int(item[0]), int(item[1])
            except (TypeError, ValueError, IndexError):
                continue
            if skill_id <= 0 or skill_level <= 0:
                continue
            encoded.append(w_sbeg(0) + w_pos(0, skill_id)
                           + w_pos(1, skill_level) + w_send(0))
        if encoded:
            b += w_vec(10, encoded)
    # tag11 mAttr: XDictionary<SdpUInt,SdpUInt>，键值各自带 tag0 头
    if mAttr is None and iBaseId:
        mAttr = battle_attr.attrs_for(
            iBaseId, iStarLevel or 1, iLevel or 1,
            sublim=iSublimLevel or 0,
        )
    if mAttr:
        b += w_map(11, [(w_pos(0, k), w_pos(0, v)) for k, v in mAttr.items()])
    if isNotHiredHero:
        b += w_pos(12, 1)
    if iSquadId:
        b += w_pos(13, iSquadId)
    if iLordPosition:
        b += w_pos(14, iLordPosition)
    if iAwakeningFlag:
        b += w_pos(15, iAwakeningFlag)
    if iPower:
        b += w_pos(16, iPower)      # iPower
    if iSkinId:
        b += w_pos(17, iSkinId)
    if uiHeroShapeId:
        b += w_pos(18, uiHeroShapeId)
    if bIsHiddenShape:
        b += w_pos(19, 1)
    return bytes(b)


def start_challenge_info(iStageId, roleUid, heroes, fightUid=None,
                         iTeamId=1, iStageLevel=1, iEnergyCost=6,
                         bAutoFight=False, iTeamPower=0):
    """构造 stInfo（CmdStartChallengeInfo，不含外层 SBeg/SEnd）。

    heroes: [(iHeroId, iBaseId, dict), ...] 上阵英雄
    """
    if fightUid is None:
        fightUid = next_fight_uid()

    b = bytearray()
    b += w_pos(0, iStageId)         # iStageId
    # [阶段427 ★ 逐字节对齐客户端权威]
    #   客户端 def.pack 出的 stInfo 只含：tag0(iStageId) tag2(iRoleUid)
    #   tag3(vHeroFight) tag4(iFightUid) tag10(iStageLevel) tag21(iTeamId)
    #   值为 0 的可选字段（iRandomNum / iEnergyCost）一律省略。
    #   之前多写 tag1(iRandomNum=0) 和 tag23(iEnergyCost) -> 客户端卡死。
    if roleUid:
        b += w_pos(2, roleUid)      # iRoleUid (Int64)
    # vHeroFight (tag3): Vector，元素 SBeg(0)/SEnd(0)
    if heroes:
        els = bytearray()
        for item in heroes:
            hid, bid = item[0], item[1]
            kw = item[2] if len(item) > 2 else {}
            els += w_sbeg(0) + hero_fight(hid, bid, **kw) + w_send(0)
        b += w_header(3, T_VEC) + w_varint(len(heroes)) + bytes(els)
    # [阶段456] iFightUid 可关闭：客户端拿它去做帧同步匹配，
    # 给错值可能导致战斗界面卡死（心跳停止）。
    # WOR_OMIT_FIGHTUID=1 时不写该字段，让客户端自行生成。
    if fightUid and os.environ.get("WOR_OMIT_FIGHTUID", "0") != "1":
        b += w_pos(4, fightUid)     # iFightUid (Int64)
    if iStageLevel:
        b += w_pos(10, iStageLevel) # iStageLevel
    if iTeamId:
        b += w_pos(21, iTeamId)     # iTeamId
    if bAutoFight:
        b += w_pos(18, 1)           # bAutoFight
    if iTeamPower:
        b += w_pos(29, iTeamPower)  # iTeamPower
    return bytes(b)


def build_start_challenge(iStageId, roleUid, heroes, fightUid=None,
                          chapter_team_id=0, fight_scene_type=0, deploy_num=0):
    """构造 Cmd_Stage_StartChallenge_SC(10604) 负载（不含外层 SBeg/SEnd）。

    [阶段432 ★ 修复战斗界面无英雄卡片]
        tag4 = iDeployNum（本场部署人数上限）必须下发！
        之前 deploy_num 默认 0 被省略 -> 客户端不知道能放几个 ->
        战斗界面「剩余可放置英雄：N」有数字但卡片列表空白。
        默认改为 len(heroes)（队伍几人就部署几人）。
    """
    if fightUid is None:
        fightUid = next_fight_uid()

    # 部署人数：不显式给就按上阵英雄数
    if not deploy_num:
        deploy_num = len(heroes) if heroes else 0

    out = bytearray()
    out += w_pos(0, fightUid)       # iId（用 fightUid 作为战斗实例 id）

    # stInfo (tag1): Struct
    st = start_challenge_info(iStageId, roleUid, heroes, fightUid)
    out += w_sbeg(1) + st + w_send(0)

    if chapter_team_id:
        out += w_pos(2, chapter_team_id)
    if fight_scene_type:
        out += w_pos(3, fight_scene_type)
    if deploy_num:
        out += w_pos(4, deploy_num)   # iDeployNum（部署人数上限）

    return bytes(out)


def wrap(payload, sbeg=OUT_SBEG, send=OUT_SEND):
    return w_sbeg(sbeg) + payload + w_send(send)


if __name__ == "__main__":
    from sdp import parse_struct, T_SBEG, T_VEC

    heroes = [(100001, 2004, {"iLevel": 1, "iStarLevel": 3, "iPower": 800}),
              (100002, 2005, {"iLevel": 1, "iStarLevel": 3, "iPower": 900})]
    p = build_start_challenge(1001001, 10001, heroes)
    full = wrap(p)
    print("战斗负载 %d 字节，整包 %d 字节" % (len(p), len(full)))
    print("前 48B:", full[:48].hex(" "))

    fs, _ = parse_struct(full)
    top = fs[0].value if (len(fs) == 1 and fs[0].typ == T_SBEG) else fs
    print("顶层字段 %d 个：" % len(top))
    for f in top:
        if f.typ == T_SBEG:
            print("  tag %-3d Struct（stInfo），字段数 %d" % (f.tag, len(f.value)))
            for g in f.value[:6]:
                gv = g.value
                if isinstance(gv, (bytes, bytearray)):
                    gv = gv.hex(' ')
                elif g.typ == T_VEC:
                    gv = "Vec(%d)" % g.value[0]
                print("      tag %-3d = %r" % (g.tag, gv))
        else:
            print("  tag %-3d = %r" % (f.tag, f.value))
