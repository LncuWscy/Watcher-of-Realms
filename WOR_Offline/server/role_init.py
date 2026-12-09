# -*- coding: utf-8 -*-
"""Cmd_Role_Init_SC(10102) 的真实结构（阶段271）。

【字段来源】
  Lua 字节码 logic.bin 解密后 @0x111C653 起，共 116 个字段（tag 0..115）：
  见 D:\\Yx\\WOR\\_docs\\role_init_fields.json

【为什么必须自己构造】
  dump.cs 里查不到 Cmd_Role_Init_SC 的 ISdpStruct —— 它在 Lua 侧编解码，
  但线上仍是标准 SDP，tag 顺序 = 上表顺序。

【实测关键字段】
  tag 40  bNewRole      —— 新角色标志（Lua 里走 create_role 分支）
  tag 43  iGender
  tag 93  iChatFrameId  / tag 9 iFaceId
  tag 8   stServerConfigData（struct，必须给空结构，不能省略）
  tag 113 uiBattleNetType —— Role_Init 会读它
"""
import sys

sys.path.insert(0, r"D:\WOR_Offline\server")
sys.stdout.reconfigure(encoding="utf-8")

from sdp import w_sbeg, w_send, w_pos, w_str, w_header, w_varint, T_VEC, T_MAP

# 字段表（tag -> 名字），索引即 tag
FIELDS = [
    "iUid", "sName", "iExp", "iLevel", "iCoin", "iDiamond", "iEnergy",
    "iEnergyRecoverTime", "stServerConfigData", "iFaceId", "iCountryId",
    "iAllianceId", "iVipLevel", "bLuaCommMD5Mismatch", "bDisplayVip",
    "iPublishTime", "iRoleRegTime", "sAllianceName", "iLastLoginTime",
    "iThisLoginTime", "iTotalRecharge", "iVipExpence", "iTotalRechargeDiamond",
    "mPushOption", "iJoinAllianceTime", "iAllianceLevel", "bTurnOnClientDetailLog",
    "mClientParseConfigStr", "bHasMerge", "bRoleNameChanged", "bAllianceNameChanged",
    "bZoneMergeTipRead", "vMergedZone", "bOnlyCanRecharge", "bShowInNotice",
    "bLuaCommSvnRevMismatch", "sFacePath", "vClientParseDataStrut",
    "iPreviousFaceUploadTime", "iBanFaceUploadTime", "bNewRole",
    "bNeedRealNameAuth", "mSpecialItem", "iGender", "iBirthMonth", "iBirthDay",
    "bHasEvlaMessage", "iDailyRMBRecharge", "vMergedRole", "bCrossChatOpen",
    "bAllianceSignIn", "iClaimedTimeReward", "iLastClaimTimeRewardTime",
    "bHasSetRoleName", "iNextWatchAdTime", "bHasMLA", "sFBFaceId",
    "iSetCountryTime", "iLeftWatchAdNum", "bGPRecommendRedPoint", "iConfigId",
    "iTotalVipLevel", "iFreeVipExp", "mGuide", "iIncreDownloadNum",
    "iCanSaleMyInfo", "stIpinfo", "iTavernRecruitCnt", "iTavernRecruitTime",
    "iFaceFrameId", "stLottery", "mStatusVar", "iHeroExp", "iAutoFightNum",
    "iAutoFightNumRecoverTime", "mSubscriptions", "mSubscriptionNum",
    "iTowerClimbTalentItem", "iOnlineTotalTime", "vBuffs", "sCreateRoleCountry",
    "vUnlockedBuildingId", "mAllBeastInfo", "mChapterChallengeTimes", "iRegionId",
    "bDevMode", "stChampionshipWebConfig", "stAllMedalInfo", "sSignatureInfo",
    "iFriendPoint", "vNewHeroShowList", "mLotteryRecord", "stCampVisitInfo",
    "iChatFrameId", "iCommonFuncFlag", "vPlayerNickName", "vFunctionControl",
    "vSkinList", "mNPCSkin", "iBasicPVPMaxRankId", "vTimeSwitchFunctionControl",
    "stActNewHeroShow", "ulCommonFlag", "uiNewActListCmdFlag",
    "bOpenComplianceGrey", "vLoginCGRecords", "uiEnergyBuyTimes",
    "uiEnergyBuyResetTime", "mNegSpecialItem", "vClientParseRes", "iMaxBoss2Damage",
    "uiArmyCumulativeCnt", "uiLastArmyCumulativeRewardId", "uiBattleNetType",
    "bHasZendeskMessage", "uiBirthModifyCount",
]

assert len(FIELDS) == 116, len(FIELDS)


def role_init_sc(uid=10001, name="Player", level=1, zone_id=60059,
                 zone_name="LOCAL", new_role=False, server_time_ms=0):
    """构造 10102 负载。

    只发关键字段（SDP 允许省略），但「客户端会读且解空会崩」的几个必须给：
      stServerConfigData(8) / stIpinfo(66) / stLottery(70)
      / stChampionshipWebConfig(86) / stAllMedalInfo(87)
      / stCampVisitInfo(92) / stActNewHeroShow(101)
    这些是 struct 类型，给空结构 SBeg+SEnd。
    """
    b = bytearray()
    b += w_pos(0, uid)               # iUid
    b += w_str(1, name)              # sName
    b += w_pos(2, 0)                 # iExp
    b += w_pos(3, level)             # iLevel
    b += w_pos(4, 1000)              # iCoin
    b += w_pos(5, 1000)              # iDiamond
    b += w_pos(6, 100)               # iEnergy
    b += w_pos(7, server_time_ms)    # iEnergyRecoverTime
    b += w_sbeg(8) + w_send(0)       # stServerConfigData（空结构）
    b += w_pos(9, 1)                 # iFaceId
    b += w_pos(10, 0)                # iCountryId
    b += w_pos(11, 0)                # iAllianceId
    b += w_pos(12, 0)                # iVipLevel
    b += w_pos(15, server_time_ms)   # iPublishTime
    b += w_pos(16, server_time_ms)   # iRoleRegTime
    b += w_str(17, "")               # sAllianceName
    b += w_pos(18, server_time_ms)   # iLastLoginTime
    b += w_pos(19, server_time_ms)   # iThisLoginTime
    b += w_pos(25, 0)                # iAllianceLevel
    b += w_str(36, "")               # sFacePath
    b += w_pos(40, 1 if new_role else 0)   # bNewRole  ★
    b += w_pos(43, 1)                # iGender
    b += w_str(56, "")               # sFBFaceId
    b += w_pos(60, 1)                # iConfigId
    b += w_sbeg(66) + w_send(0)      # stIpinfo
    b += w_pos(69, 0)                # iFaceFrameId
    b += w_sbeg(70) + w_send(0)      # stLottery
    b += w_pos(72, 0)                # iHeroExp
    b += w_str(80, "")               # sCreateRoleCountry
    b += w_pos(84, 1)                # iRegionId
    b += w_sbeg(86) + w_send(0)      # stChampionshipWebConfig
    b += w_sbeg(87) + w_send(0)      # stAllMedalInfo
    b += w_str(88, "")               # sSignatureInfo
    b += w_pos(93, 0)                # iChatFrameId
    b += w_pos(94, 0)                # iCommonFuncFlag
    b += w_sbeg(92) + w_send(0)      # stCampVisitInfo
    b += w_sbeg(101) + w_send(0)     # stActNewHeroShow
    b += w_pos(113, 0)               # uiBattleNetType  ★
    return bytes(b)


def wrap(tag=7, payload=b"", end=8):
    """外层：Cmd_Role_Init_SC 本体 SBeg(tag)/SEnd(end)。"""
    return w_sbeg(tag) + payload + w_send(end)


if __name__ == "__main__":
    from sdp import parse_struct, T_SBEG
    p = role_init_sc(server_time_ms=1760000000000)
    full = wrap(7, p, 8)
    print("Role_Init_SC 负载 %d 字节，整包 %d 字节" % (len(p), len(full)))
    print(full[:64].hex(" "))
    fs, _ = parse_struct(full)
    top = fs[0].value if (len(fs) == 1 and fs[0].typ == T_SBEG) else fs
    print("解析出 %d 个顶层字段：" % len(top))
    for f in top[:20]:
        v = f.value
        if isinstance(v, (bytes, bytearray)):
            v = v[:16]
        print("   tag %-3d %-22s %r" % (f.tag, FIELDS[f.tag] if f.tag < 116 else "?", v))
