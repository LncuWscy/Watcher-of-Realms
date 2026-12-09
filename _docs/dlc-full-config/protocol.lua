return function(prefix,target)
local sdp=require("sdp")
local p={}
prefix=prefix or ""
p["CmdDLCEventData"]=(target and target["CmdDLCEventData"]) or sdp.SdpStruct(prefix.."CmdDLCEventData")
p["CmdDLCChess"]=(target and target["CmdDLCChess"]) or sdp.SdpStruct(prefix.."CmdDLCChess")
p["CmdDLCCard"]=(target and target["CmdDLCCard"]) or sdp.SdpStruct(prefix.."CmdDLCCard")
p["CmdDLCBossSnapshotHero"]=(target and target["CmdDLCBossSnapshotHero"]) or sdp.SdpStruct(prefix.."CmdDLCBossSnapshotHero")
p["CmdDLCBossSnapshot"]=(target and target["CmdDLCBossSnapshot"]) or sdp.SdpStruct(prefix.."CmdDLCBossSnapshot")
p["CmdDLCFinalBossFightReportUnit"]=(target and target["CmdDLCFinalBossFightReportUnit"]) or sdp.SdpStruct(prefix.."CmdDLCFinalBossFightReportUnit")
p["CmdDLCFinalBossRankEntry"]=(target and target["CmdDLCFinalBossRankEntry"]) or sdp.SdpStruct(prefix.."CmdDLCFinalBossRankEntry")
p["CmdDLCPosition"]=(target and target["CmdDLCPosition"]) or sdp.SdpStruct(prefix.."CmdDLCPosition")
p["CmdDLCMap"]=(target and target["CmdDLCMap"]) or sdp.SdpStruct(prefix.."CmdDLCMap")
p["CmdDLCCardChooseSlot"]=(target and target["CmdDLCCardChooseSlot"]) or sdp.SdpStruct(prefix.."CmdDLCCardChooseSlot")
p["CmdDLCSeasonData"]=(target and target["CmdDLCSeasonData"]) or sdp.SdpStruct(prefix.."CmdDLCSeasonData")
p["CmdDLC"]=(target and target["CmdDLC"]) or sdp.SdpStruct(prefix.."CmdDLC")
p["Cmd_Push_DLC_ChessUpdate"]=(target and target["Cmd_Push_DLC_ChessUpdate"]) or sdp.SdpStruct(prefix.."Cmd_Push_DLC_ChessUpdate")
p["Cmd_Push_DLC_ChessDelete"]=(target and target["Cmd_Push_DLC_ChessDelete"]) or sdp.SdpStruct(prefix.."Cmd_Push_DLC_ChessDelete")
p["Cmd_Push_DLC_EventUpdate"]=(target and target["Cmd_Push_DLC_EventUpdate"]) or sdp.SdpStruct(prefix.."Cmd_Push_DLC_EventUpdate")
p["Cmd_Push_DLC_EventDelete"]=(target and target["Cmd_Push_DLC_EventDelete"]) or sdp.SdpStruct(prefix.."Cmd_Push_DLC_EventDelete")
p["Cmd_Push_DLC_Roll_Dice"]=(target and target["Cmd_Push_DLC_Roll_Dice"]) or sdp.SdpStruct(prefix.."Cmd_Push_DLC_Roll_Dice")
p["Cmd_Push_DLC_Card_Delete"]=(target and target["Cmd_Push_DLC_Card_Delete"]) or sdp.SdpStruct(prefix.."Cmd_Push_DLC_Card_Delete")
p["Cmd_Push_DLC_Card_Add"]=(target and target["Cmd_Push_DLC_Card_Add"]) or sdp.SdpStruct(prefix.."Cmd_Push_DLC_Card_Add")
p["Cmd_Push_DLC_Card_Update"]=(target and target["Cmd_Push_DLC_Card_Update"]) or sdp.SdpStruct(prefix.."Cmd_Push_DLC_Card_Update")
p["Cmd_Push_DLC_Card_Transfer"]=(target and target["Cmd_Push_DLC_Card_Transfer"]) or sdp.SdpStruct(prefix.."Cmd_Push_DLC_Card_Transfer")
p["Cmd_Push_DLC_Season_Update"]=(target and target["Cmd_Push_DLC_Season_Update"]) or sdp.SdpStruct(prefix.."Cmd_Push_DLC_Season_Update")
p["Cmd_Push_DLC_RevealFog"]=(target and target["Cmd_Push_DLC_RevealFog"]) or sdp.SdpStruct(prefix.."Cmd_Push_DLC_RevealFog")
p["Cmd_DLC_GetInit_CS"]=(target and target["Cmd_DLC_GetInit_CS"]) or sdp.SdpStruct(prefix.."Cmd_DLC_GetInit_CS")
p["Cmd_DLC_GetInit_SC"]=(target and target["Cmd_DLC_GetInit_SC"]) or sdp.SdpStruct(prefix.."Cmd_DLC_GetInit_SC")
p["Cmd_DLC_TriggerEvent_CS"]=(target and target["Cmd_DLC_TriggerEvent_CS"]) or sdp.SdpStruct(prefix.."Cmd_DLC_TriggerEvent_CS")
p["Cmd_DLC_TriggerEvent_SC"]=(target and target["Cmd_DLC_TriggerEvent_SC"]) or sdp.SdpStruct(prefix.."Cmd_DLC_TriggerEvent_SC")
p["Cmd_DLC_CardShopEnter_CS"]=(target and target["Cmd_DLC_CardShopEnter_CS"]) or sdp.SdpStruct(prefix.."Cmd_DLC_CardShopEnter_CS")
p["Cmd_DLC_CardShopEnter_SC"]=(target and target["Cmd_DLC_CardShopEnter_SC"]) or sdp.SdpStruct(prefix.."Cmd_DLC_CardShopEnter_SC")
p["Cmd_DLC_CardBag_Get_CS"]=(target and target["Cmd_DLC_CardBag_Get_CS"]) or sdp.SdpStruct(prefix.."Cmd_DLC_CardBag_Get_CS")
p["Cmd_DLC_CardBag_Get_SC"]=(target and target["Cmd_DLC_CardBag_Get_SC"]) or sdp.SdpStruct(prefix.."Cmd_DLC_CardBag_Get_SC")
p["Cmd_DLC_Card_Upgrade_CS"]=(target and target["Cmd_DLC_Card_Upgrade_CS"]) or sdp.SdpStruct(prefix.."Cmd_DLC_Card_Upgrade_CS")
p["Cmd_DLC_Card_Upgrade_SC"]=(target and target["Cmd_DLC_Card_Upgrade_SC"]) or sdp.SdpStruct(prefix.."Cmd_DLC_Card_Upgrade_SC")
p["Cmd_DLC_CardPlan_Get_CS"]=(target and target["Cmd_DLC_CardPlan_Get_CS"]) or sdp.SdpStruct(prefix.."Cmd_DLC_CardPlan_Get_CS")
p["Cmd_DLC_CardPlan_Get_SC"]=(target and target["Cmd_DLC_CardPlan_Get_SC"]) or sdp.SdpStruct(prefix.."Cmd_DLC_CardPlan_Get_SC")
p["Cmd_DLC_CardPlan_Save_CS"]=(target and target["Cmd_DLC_CardPlan_Save_CS"]) or sdp.SdpStruct(prefix.."Cmd_DLC_CardPlan_Save_CS")
p["Cmd_DLC_CardPlan_Save_SC"]=(target and target["Cmd_DLC_CardPlan_Save_SC"]) or sdp.SdpStruct(prefix.."Cmd_DLC_CardPlan_Save_SC")
p["CmdDLCBossRankEntry"]=(target and target["CmdDLCBossRankEntry"]) or sdp.SdpStruct(prefix.."CmdDLCBossRankEntry")
p["Cmd_DLC_BossGetRank_CS"]=(target and target["Cmd_DLC_BossGetRank_CS"]) or sdp.SdpStruct(prefix.."Cmd_DLC_BossGetRank_CS")
p["Cmd_DLC_BossGetRank_SC"]=(target and target["Cmd_DLC_BossGetRank_SC"]) or sdp.SdpStruct(prefix.."Cmd_DLC_BossGetRank_SC")
p["Cmd_DLC_BossOneClickDrawReward_CS"]=(target and target["Cmd_DLC_BossOneClickDrawReward_CS"]) or sdp.SdpStruct(prefix.."Cmd_DLC_BossOneClickDrawReward_CS")
p["Cmd_DLC_BossOneClickDrawReward_SC"]=(target and target["Cmd_DLC_BossOneClickDrawReward_SC"]) or sdp.SdpStruct(prefix.."Cmd_DLC_BossOneClickDrawReward_SC")
p["Cmd_DLC_ReportPosition_CS"]=(target and target["Cmd_DLC_ReportPosition_CS"]) or sdp.SdpStruct(prefix.."Cmd_DLC_ReportPosition_CS")
p["Cmd_DLC_ReportPosition_SC"]=(target and target["Cmd_DLC_ReportPosition_SC"]) or sdp.SdpStruct(prefix.."Cmd_DLC_ReportPosition_SC")
p["Cmd_DLC_CardChooseViewList_CS"]=(target and target["Cmd_DLC_CardChooseViewList_CS"]) or sdp.SdpStruct(prefix.."Cmd_DLC_CardChooseViewList_CS")
p["Cmd_DLC_CardChooseViewList_SC"]=(target and target["Cmd_DLC_CardChooseViewList_SC"]) or sdp.SdpStruct(prefix.."Cmd_DLC_CardChooseViewList_SC")
p["Cmd_DLC_ItemCardChooseViewList_CS"]=(target and target["Cmd_DLC_ItemCardChooseViewList_CS"]) or sdp.SdpStruct(prefix.."Cmd_DLC_ItemCardChooseViewList_CS")
p["Cmd_DLC_ItemCardChooseViewList_SC"]=(target and target["Cmd_DLC_ItemCardChooseViewList_SC"]) or sdp.SdpStruct(prefix.."Cmd_DLC_ItemCardChooseViewList_SC")
p["Cmd_DLC_ItemCardChooseSelect_CS"]=(target and target["Cmd_DLC_ItemCardChooseSelect_CS"]) or sdp.SdpStruct(prefix.."Cmd_DLC_ItemCardChooseSelect_CS")
p["Cmd_DLC_ItemCardChooseSelect_SC"]=(target and target["Cmd_DLC_ItemCardChooseSelect_SC"]) or sdp.SdpStruct(prefix.."Cmd_DLC_ItemCardChooseSelect_SC")
p["Cmd_DLC_ClaimPassAllReward_CS"]=(target and target["Cmd_DLC_ClaimPassAllReward_CS"]) or sdp.SdpStruct(prefix.."Cmd_DLC_ClaimPassAllReward_CS")
p["Cmd_DLC_ClaimPassAllReward_SC"]=(target and target["Cmd_DLC_ClaimPassAllReward_SC"]) or sdp.SdpStruct(prefix.."Cmd_DLC_ClaimPassAllReward_SC")
p["Cmd_DLC_FastPassMultiLayer_CS"]=(target and target["Cmd_DLC_FastPassMultiLayer_CS"]) or sdp.SdpStruct(prefix.."Cmd_DLC_FastPassMultiLayer_CS")
p["Cmd_DLC_FastPassMultiLayer_SC"]=(target and target["Cmd_DLC_FastPassMultiLayer_SC"]) or sdp.SdpStruct(prefix.."Cmd_DLC_FastPassMultiLayer_SC")
p["Cmd_DLC_FastPassSecretStage_CS"]=(target and target["Cmd_DLC_FastPassSecretStage_CS"]) or sdp.SdpStruct(prefix.."Cmd_DLC_FastPassSecretStage_CS")
p["Cmd_DLC_FastPassSecretStage_SC"]=(target and target["Cmd_DLC_FastPassSecretStage_SC"]) or sdp.SdpStruct(prefix.."Cmd_DLC_FastPassSecretStage_SC")
p["Cmd_DLC_FinalBossUnlockDifficulty_CS"]=(target and target["Cmd_DLC_FinalBossUnlockDifficulty_CS"]) or sdp.SdpStruct(prefix.."Cmd_DLC_FinalBossUnlockDifficulty_CS")
p["Cmd_DLC_FinalBossUnlockDifficulty_SC"]=(target and target["Cmd_DLC_FinalBossUnlockDifficulty_SC"]) or sdp.SdpStruct(prefix.."Cmd_DLC_FinalBossUnlockDifficulty_SC")
p["Cmd_DLC_FinalBossGetRank_CS"]=(target and target["Cmd_DLC_FinalBossGetRank_CS"]) or sdp.SdpStruct(prefix.."Cmd_DLC_FinalBossGetRank_CS")
p["Cmd_DLC_FinalBossGetRank_SC"]=(target and target["Cmd_DLC_FinalBossGetRank_SC"]) or sdp.SdpStruct(prefix.."Cmd_DLC_FinalBossGetRank_SC")
p["Cmd_DLC_FinalBossOneClickDrawReward_CS"]=(target and target["Cmd_DLC_FinalBossOneClickDrawReward_CS"]) or sdp.SdpStruct(prefix.."Cmd_DLC_FinalBossOneClickDrawReward_CS")
p["Cmd_DLC_FinalBossOneClickDrawReward_SC"]=(target and target["Cmd_DLC_FinalBossOneClickDrawReward_SC"]) or sdp.SdpStruct(prefix.."Cmd_DLC_FinalBossOneClickDrawReward_SC")
p["Cmd_DLC_FinalBossGetSelfFightReport_CS"]=(target and target["Cmd_DLC_FinalBossGetSelfFightReport_CS"]) or sdp.SdpStruct(prefix.."Cmd_DLC_FinalBossGetSelfFightReport_CS")
p["Cmd_DLC_FinalBossGetSelfFightReport_SC"]=(target and target["Cmd_DLC_FinalBossGetSelfFightReport_SC"]) or sdp.SdpStruct(prefix.."Cmd_DLC_FinalBossGetSelfFightReport_SC")
p["CmdDLCRoleData"]=(target and target["CmdDLCRoleData"]) or sdp.SdpStruct(prefix.."CmdDLCRoleData")
p["CmdDLCUnionMemberData"]=(target and target["CmdDLCUnionMemberData"]) or sdp.SdpStruct(prefix.."CmdDLCUnionMemberData")
p["CmdDLCUnionMemberDetail"]=(target and target["CmdDLCUnionMemberDetail"]) or sdp.SdpStruct(prefix.."CmdDLCUnionMemberDetail")
p["Cmd_DLC_ViewUnionMemberData_CS"]=(target and target["Cmd_DLC_ViewUnionMemberData_CS"]) or sdp.SdpStruct(prefix.."Cmd_DLC_ViewUnionMemberData_CS")
p["Cmd_DLC_ViewUnionMemberData_SC"]=(target and target["Cmd_DLC_ViewUnionMemberData_SC"]) or sdp.SdpStruct(prefix.."Cmd_DLC_ViewUnionMemberData_SC")
p["Cmd_DLC_ViewUnionMemberDetail_CS"]=(target and target["Cmd_DLC_ViewUnionMemberDetail_CS"]) or sdp.SdpStruct(prefix.."Cmd_DLC_ViewUnionMemberDetail_CS")
p["Cmd_DLC_ViewUnionMemberDetail_SC"]=(target and target["Cmd_DLC_ViewUnionMemberDetail_SC"]) or sdp.SdpStruct(prefix.."Cmd_DLC_ViewUnionMemberDetail_SC")
p["Cmd_DLC_ClaimBookStory_CS"]=(target and target["Cmd_DLC_ClaimBookStory_CS"]) or sdp.SdpStruct(prefix.."Cmd_DLC_ClaimBookStory_CS")
p["Cmd_DLC_ClaimBookStory_SC"]=(target and target["Cmd_DLC_ClaimBookStory_SC"]) or sdp.SdpStruct(prefix.."Cmd_DLC_ClaimBookStory_SC")
p["CmdDLCEventData"].Definition={"uiEventId","uiEventCfgId","uiEventStatus","uiChessId","uiEventParam","vEventParam","vIdNumEventParam","vEventParamLong",["uiEventId"]={0,0,8,0},["uiEventCfgId"]={1,0,8,0},["uiEventStatus"]={2,0,8,0},["uiChessId"]={3,0,8,0},["uiEventParam"]={4,0,8,0},["vEventParam"]={5,0,sdp.SdpVector(8),nil},["vIdNumEventParam"]={6,0,sdp.SdpVector((p["CmdIDNum"] or assert(MTTDProto["CmdIDNum"]))),nil},["vEventParamLong"]={7,0,sdp.SdpVector(10),nil}}
p["CmdDLCChess"].Definition={"uiChessId","uiChessType","uiStatus","vEventChain","uiCurEventIdx","vCompleteEvent","uiCurEventId",["uiChessId"]={0,0,8,0},["uiChessType"]={1,0,8,0},["uiStatus"]={2,0,8,0},["vEventChain"]={4,0,sdp.SdpVector(8),nil},["uiCurEventIdx"]={5,0,8,0},["vCompleteEvent"]={6,0,sdp.SdpVector(8),nil},["uiCurEventId"]={7,0,8,0}}
p["CmdDLCCard"].Definition={"uiBaseId","uiLevel",["uiBaseId"]={0,0,8,0},["uiLevel"]={1,0,8,0}}
p["CmdDLCBossSnapshotHero"].Definition={"uiHeroUid","uiBaseId","uiSkinId","uiStarLevel","uiAwakeningFlag","ulDamageNum","ulTreatNum","ulSufferNum","uiLevel","uiSublimLevel","iSquadId","iLordPosition",["uiHeroUid"]={0,0,8,0},["uiBaseId"]={1,0,8,0},["uiSkinId"]={2,0,8,0},["uiStarLevel"]={3,0,8,0},["uiAwakeningFlag"]={4,0,8,0},["ulDamageNum"]={5,0,10,"0"},["ulTreatNum"]={6,0,10,"0"},["ulSufferNum"]={7,0,10,"0"},["uiLevel"]={8,0,8,0},["uiSublimLevel"]={9,0,8,0},["iSquadId"]={10,0,8,0},["iLordPosition"]={11,0,8,0}}
p["CmdDLCBossSnapshot"].Definition={"vHero","vCardDeck","mDifficultyEntryIdNum",["vHero"]={0,0,sdp.SdpVector((p["CmdDLCBossSnapshotHero"] or assert(MTTDProto["CmdDLCBossSnapshotHero"]))),nil},["vCardDeck"]={1,0,sdp.SdpVector((p["CmdDLCCard"] or assert(MTTDProto["CmdDLCCard"]))),nil},["mDifficultyEntryIdNum"]={2,0,sdp.SdpMap(8,8),nil}}
p["CmdDLCFinalBossFightReportUnit"].Definition={"uiChallengeTime","ulScore","uiFinishTime","vDifficulty","stSnapshot",["uiChallengeTime"]={0,0,8,0},["ulScore"]={1,0,10,"0"},["uiFinishTime"]={2,0,8,0},["vDifficulty"]={3,0,sdp.SdpVector(8),nil},["stSnapshot"]={4,0,(p["CmdDLCBossSnapshot"] or assert(MTTDProto["CmdDLCBossSnapshot"])),nil}}
p["CmdDLCFinalBossRankEntry"].Definition={"stProfile","uiUnionId","sUnionName","sUnionBanner","uiRank","ulScore","uiFinishTime","ulDamageNum","uiDamageRatio","vDifficulty","stSnapshot",["stProfile"]={0,0,(p["CmdRankProfile"] or assert(MTTDProto["CmdRankProfile"])),nil},["uiUnionId"]={1,0,8,0},["sUnionName"]={2,0,13,""},["sUnionBanner"]={3,0,13,""},["uiRank"]={4,0,8,0},["ulScore"]={5,0,10,"0"},["uiFinishTime"]={6,0,8,0},["ulDamageNum"]={7,0,10,"0"},["uiDamageRatio"]={8,0,8,0},["vDifficulty"]={9,0,sdp.SdpVector(8),nil},["stSnapshot"]={10,0,(p["CmdDLCBossSnapshot"] or assert(MTTDProto["CmdDLCBossSnapshot"])),nil}}
p["CmdDLCPosition"].Definition={"fPosX","fPosY","fPosZ","uiLastOperateChess",["fPosX"]={0,0,11,0},["fPosY"]={1,0,11,0},["fPosZ"]={2,0,11,0},["uiLastOperateChess"]={3,0,8,0}}
p["CmdDLCMap"].Definition={"uiMapId","uiIncr","mChess","mEventData","stPosition",["uiMapId"]={0,0,8,0},["uiIncr"]={1,0,8,0},["mChess"]={2,0,sdp.SdpMap(8,(p["CmdDLCChess"] or assert(MTTDProto["CmdDLCChess"]))),nil},["mEventData"]={3,0,sdp.SdpMap(8,(p["CmdDLCEventData"] or assert(MTTDProto["CmdDLCEventData"]))),nil},["stPosition"]={4,0,(p["CmdDLCPosition"] or assert(MTTDProto["CmdDLCPosition"])),nil}}
p["CmdDLCCardChooseSlot"].Definition={"uiItemBaseId","vCardList",["uiItemBaseId"]={0,0,8,0},["vCardList"]={1,0,sdp.SdpVector((p["CmdIDNum"] or assert(MTTDProto["CmdIDNum"]))),nil}}
p["CmdDLCSeasonData"].Definition={"uiSeasonRankId","uiSeasonExp","uiMaxStageLevel","mSmallBossCumulativeDmg","uiExploreExp","uiClaimedMaxPassId",["uiSeasonRankId"]={0,0,8,0},["uiSeasonExp"]={1,0,8,0},["uiMaxStageLevel"]={2,0,8,0},["mSmallBossCumulativeDmg"]={3,0,sdp.SdpMap(8,8),nil},["uiExploreExp"]={4,0,8,0},["uiClaimedMaxPassId"]={5,0,8,0}}
p["CmdDLC"].Definition={"uiCurSeasonId","mMap","uiRefreshTicket","uiLastRefreshTicketTime","mEnergyRecoverTime","stCardChooseSlot","stSeasonData","uiLastEnergyRecoverTime","mFinalBossUnlockedDifficulty","uiMaxTowerDifficulty","vVisitedStoryId","mBookStoryClaimIds","vCompletedEventCfgId",["uiCurSeasonId"]={0,0,8,0},["mMap"]={1,0,sdp.SdpMap(8,(p["CmdDLCMap"] or assert(MTTDProto["CmdDLCMap"]))),nil},["uiRefreshTicket"]={2,0,8,0},["uiLastRefreshTicketTime"]={3,0,8,0},["mEnergyRecoverTime"]={4,0,sdp.SdpMap(8,8),nil},["stCardChooseSlot"]={5,0,(p["CmdDLCCardChooseSlot"] or assert(MTTDProto["CmdDLCCardChooseSlot"])),nil},["stSeasonData"]={6,0,(p["CmdDLCSeasonData"] or assert(MTTDProto["CmdDLCSeasonData"])),nil},["uiLastEnergyRecoverTime"]={7,0,8,0},["mFinalBossUnlockedDifficulty"]={8,0,sdp.SdpMap(8,sdp.SdpVector(8)),nil},["uiMaxTowerDifficulty"]={9,0,8,0},["vVisitedStoryId"]={10,0,sdp.SdpVector(8),nil},["mBookStoryClaimIds"]={11,0,sdp.SdpMap(8,sdp.SdpVector(8)),nil},["vCompletedEventCfgId"]={12,0,sdp.SdpVector(8),nil}}
p["Cmd_Push_DLC_ChessUpdate"].Definition={"uiMapId","vChess",["uiMapId"]={0,0,8,0},["vChess"]={1,0,sdp.SdpVector((p["CmdDLCChess"] or assert(MTTDProto["CmdDLCChess"]))),nil}}
p["Cmd_Push_DLC_ChessDelete"].Definition={"uiMapId","vChess",["uiMapId"]={0,0,8,0},["vChess"]={1,0,sdp.SdpVector(8),nil}}
p["Cmd_Push_DLC_EventUpdate"].Definition={"uiMapId","vEvent",["uiMapId"]={0,0,8,0},["vEvent"]={1,0,sdp.SdpVector((p["CmdDLCEventData"] or assert(MTTDProto["CmdDLCEventData"]))),nil}}
p["Cmd_Push_DLC_EventDelete"].Definition={"uiMapId","vEvent",["uiMapId"]={0,0,8,0},["vEvent"]={1,0,sdp.SdpVector(8),nil}}
p["Cmd_Push_DLC_Roll_Dice"].Definition={"uiMapId","uiEventId","uiDiceNum","bSuccess",["uiMapId"]={0,0,8,0},["uiEventId"]={1,0,8,0},["uiDiceNum"]={2,0,8,0},["bSuccess"]={3,0,8,0}}
p["Cmd_Push_DLC_Card_Delete"].Definition={"vBaseIds",["vBaseIds"]={0,0,sdp.SdpVector(8),nil}}
p["Cmd_Push_DLC_Card_Add"].Definition={"vCards",["vCards"]={0,0,sdp.SdpVector((p["CmdDLCCard"] or assert(MTTDProto["CmdDLCCard"]))),nil}}
p["Cmd_Push_DLC_Card_Update"].Definition={"stCard",["stCard"]={0,0,(p["CmdDLCCard"] or assert(MTTDProto["CmdDLCCard"])),nil}}
p["Cmd_Push_DLC_Card_Transfer"].Definition={"vReard",["vReard"]={0,0,sdp.SdpVector((p["CmdIDNum"] or assert(MTTDProto["CmdIDNum"]))),nil}}
p["Cmd_Push_DLC_Season_Update"].Definition={"stSeasonUpdate","uiMaxTowerDifficulty",["stSeasonUpdate"]={0,0,(p["CmdDLCSeasonData"] or assert(MTTDProto["CmdDLCSeasonData"])),nil},["uiMaxTowerDifficulty"]={1,0,8,0}}
p["Cmd_Push_DLC_RevealFog"].Definition={"uiMapId","uiEventCfgId","uiChessId",["uiMapId"]={0,0,8,0},["uiEventCfgId"]={1,0,8,0},["uiChessId"]={2,0,8,0}}
p["Cmd_DLC_GetInit_CS"].Definition={"bEnterMap",["bEnterMap"]={0,0,1,false}}
p["Cmd_DLC_GetInit_SC"].Definition={"stDLC",["stDLC"]={0,0,(p["CmdDLC"] or assert(MTTDProto["CmdDLC"])),nil}}
p["Cmd_DLC_TriggerEvent_CS"].Definition={"uiMapId","uiEventId","vParam",["uiMapId"]={0,0,8,0},["uiEventId"]={1,0,8,0},["vParam"]={2,0,sdp.SdpVector((p["CmdIDNum"] or assert(MTTDProto["CmdIDNum"]))),nil}}
p["Cmd_DLC_TriggerEvent_SC"].Definition={"uiEventId","iErrorRet",["uiEventId"]={0,0,8,0},["iErrorRet"]={1,0,7,0}}
p["Cmd_DLC_CardShopEnter_CS"].Definition={"uiMapId","uiEventId",["uiMapId"]={0,0,8,0},["uiEventId"]={1,0,8,0}}
p["Cmd_DLC_CardShopEnter_SC"].Definition={"uiMapId","uiEventId",["uiMapId"]={0,0,8,0},["uiEventId"]={1,0,8,0}}
p["Cmd_DLC_CardBag_Get_CS"].Definition={}
p["Cmd_DLC_CardBag_Get_SC"].Definition={"vCards",["vCards"]={0,0,sdp.SdpVector((p["CmdDLCCard"] or assert(MTTDProto["CmdDLCCard"]))),nil}}
p["Cmd_DLC_Card_Upgrade_CS"].Definition={"uiBaseId",["uiBaseId"]={0,0,8,0}}
p["Cmd_DLC_Card_Upgrade_SC"].Definition={"stCard",["stCard"]={0,0,(p["CmdDLCCard"] or assert(MTTDProto["CmdDLCCard"])),nil}}
p["Cmd_DLC_CardPlan_Get_CS"].Definition={}
p["Cmd_DLC_CardPlan_Get_SC"].Definition={"vBaseIds",["vBaseIds"]={0,0,sdp.SdpVector(8),nil}}
p["Cmd_DLC_CardPlan_Save_CS"].Definition={"vBaseIds",["vBaseIds"]={0,0,sdp.SdpVector(8),nil}}
p["Cmd_DLC_CardPlan_Save_SC"].Definition={"vBaseIds",["vBaseIds"]={0,0,sdp.SdpVector(8),nil}}
p["CmdDLCBossRankEntry"].Definition={"stRole","uiDamageHpRatio","uiSingleDmgRatio","sRoleName","uiRoleLevel","uiFaceId","uiFaceFrameId","stSnapshot","uiChallengeCount",["stRole"]={0,0,(p["PlayerIDType"] or assert(MTTDProto["PlayerIDType"])),nil},["uiDamageHpRatio"]={1,0,8,0},["uiSingleDmgRatio"]={2,0,8,0},["sRoleName"]={3,0,13,""},["uiRoleLevel"]={4,0,8,0},["uiFaceId"]={5,0,8,0},["uiFaceFrameId"]={6,0,8,0},["stSnapshot"]={7,0,(p["CmdDLCBossSnapshot"] or assert(MTTDProto["CmdDLCBossSnapshot"])),nil},["uiChallengeCount"]={8,0,8,0}}
p["Cmd_DLC_BossGetRank_CS"].Definition={"uiMapId","uiEventId",["uiMapId"]={0,0,8,0},["uiEventId"]={1,0,8,0}}
p["Cmd_DLC_BossGetRank_SC"].Definition={"uiEventId","vRank","uiAccItemTotal",["uiEventId"]={0,0,8,0},["vRank"]={1,0,sdp.SdpVector((p["CmdDLCBossRankEntry"] or assert(MTTDProto["CmdDLCBossRankEntry"]))),nil},["uiAccItemTotal"]={2,0,8,0}}
p["Cmd_DLC_BossOneClickDrawReward_CS"].Definition={"uiMapId","uiEventId","uiRewardType",["uiMapId"]={0,0,8,0},["uiEventId"]={1,0,8,0},["uiRewardType"]={2,0,8,0}}
p["Cmd_DLC_BossOneClickDrawReward_SC"].Definition={}
p["Cmd_DLC_ReportPosition_CS"].Definition={"uiMapId","stPosition",["uiMapId"]={0,0,8,0},["stPosition"]={1,0,(p["CmdDLCPosition"] or assert(MTTDProto["CmdDLCPosition"])),nil}}
p["Cmd_DLC_ReportPosition_SC"].Definition={}
p["Cmd_DLC_CardChooseViewList_CS"].Definition={"uiMapId","uiEventId",["uiMapId"]={0,0,8,0},["uiEventId"]={1,0,8,0}}
p["Cmd_DLC_CardChooseViewList_SC"].Definition={"uiMapId","uiEventId","vCardList",["uiMapId"]={0,0,8,0},["uiEventId"]={1,0,8,0},["vCardList"]={2,0,sdp.SdpVector((p["CmdIDNum"] or assert(MTTDProto["CmdIDNum"]))),nil}}
p["Cmd_DLC_ItemCardChooseViewList_CS"].Definition={"uiItemBaseId",["uiItemBaseId"]={0,0,8,0}}
p["Cmd_DLC_ItemCardChooseViewList_SC"].Definition={"vCardList",["vCardList"]={0,0,sdp.SdpVector((p["CmdIDNum"] or assert(MTTDProto["CmdIDNum"]))),nil}}
p["Cmd_DLC_ItemCardChooseSelect_CS"].Definition={"uiIdx",["uiIdx"]={0,0,8,0}}
p["Cmd_DLC_ItemCardChooseSelect_SC"].Definition={}
p["Cmd_DLC_ClaimPassAllReward_CS"].Definition={}
p["Cmd_DLC_ClaimPassAllReward_SC"].Definition={"vReward",["vReward"]={0,0,sdp.SdpVector((p["CmdIDNum"] or assert(MTTDProto["CmdIDNum"]))),nil}}
p["Cmd_DLC_FastPassMultiLayer_CS"].Definition={"uiMapId","uiEventId","uiStageId",["uiMapId"]={0,0,8,0},["uiEventId"]={1,0,8,0},["uiStageId"]={2,0,8,0}}
p["Cmd_DLC_FastPassMultiLayer_SC"].Definition={"uiMapId","uiEventId","uiStageId","vReward",["uiMapId"]={0,0,8,0},["uiEventId"]={1,0,8,0},["uiStageId"]={2,0,8,0},["vReward"]={3,0,sdp.SdpVector((p["CmdIDNum"] or assert(MTTDProto["CmdIDNum"]))),nil}}
p["Cmd_DLC_FastPassSecretStage_CS"].Definition={"uiMapId","uiEventId","uiStageId",["uiMapId"]={0,0,8,0},["uiEventId"]={1,0,8,0},["uiStageId"]={2,0,8,0}}
p["Cmd_DLC_FastPassSecretStage_SC"].Definition={"uiMapId","uiEventId","uiStageId","vReward","mapStageSweepCount","stEvent",["uiMapId"]={0,0,8,0},["uiEventId"]={1,0,8,0},["uiStageId"]={2,0,8,0},["vReward"]={3,0,sdp.SdpVector((p["CmdIDNum"] or assert(MTTDProto["CmdIDNum"]))),nil},["mapStageSweepCount"]={4,0,sdp.SdpMap(8,8),nil},["stEvent"]={5,0,(p["CmdDLCEventData"] or assert(MTTDProto["CmdDLCEventData"])),nil}}
p["Cmd_DLC_FinalBossUnlockDifficulty_CS"].Definition={"uiSeasonId","uiMapId","uiEventId","uiDifficultyId",["uiSeasonId"]={0,0,8,0},["uiMapId"]={1,0,8,0},["uiEventId"]={2,0,8,0},["uiDifficultyId"]={3,0,8,0}}
p["Cmd_DLC_FinalBossUnlockDifficulty_SC"].Definition={"uiSeasonId","uiMapId","uiEventId","uiBossId","uiDifficultyId","vUnlockedDifficulty",["uiSeasonId"]={0,0,8,0},["uiMapId"]={1,0,8,0},["uiEventId"]={2,0,8,0},["uiBossId"]={3,0,8,0},["uiDifficultyId"]={4,0,8,0},["vUnlockedDifficulty"]={5,0,sdp.SdpVector(8),nil}}
p["Cmd_DLC_FinalBossGetRank_CS"].Definition={"uiMapId","uiEventId","uiRankType",["uiMapId"]={0,0,8,0},["uiEventId"]={1,0,8,0},["uiRankType"]={2,0,8,0}}
p["Cmd_DLC_FinalBossGetRank_SC"].Definition={"uiMapId","uiEventId","uiRankType","vRank","uiSelfRank","ulSelfScore","ulGuildScore","ulGuildRewardScore","uiSelfFinishTime",["uiMapId"]={0,0,8,0},["uiEventId"]={1,0,8,0},["uiRankType"]={2,0,8,0},["vRank"]={3,0,sdp.SdpVector((p["CmdDLCFinalBossRankEntry"] or assert(MTTDProto["CmdDLCFinalBossRankEntry"]))),nil},["uiSelfRank"]={4,0,8,0},["ulSelfScore"]={5,0,10,"0"},["ulGuildScore"]={6,0,10,"0"},["ulGuildRewardScore"]={7,0,10,"0"},["uiSelfFinishTime"]={8,0,8,0}}
p["Cmd_DLC_FinalBossOneClickDrawReward_CS"].Definition={"uiMapId","uiEventId","uiRewardType",["uiMapId"]={0,0,8,0},["uiEventId"]={1,0,8,0},["uiRewardType"]={2,0,8,0}}
p["Cmd_DLC_FinalBossOneClickDrawReward_SC"].Definition={"uiMapId","uiEventId","uiRewardType","vReward","ulGuildScore","ulGuildRewardScore",["uiMapId"]={0,0,8,0},["uiEventId"]={1,0,8,0},["uiRewardType"]={2,0,8,0},["vReward"]={3,0,sdp.SdpVector((p["CmdIDNum"] or assert(MTTDProto["CmdIDNum"]))),nil},["ulGuildScore"]={4,0,10,"0"},["ulGuildRewardScore"]={5,0,10,"0"}}
p["Cmd_DLC_FinalBossGetSelfFightReport_CS"].Definition={"uiMapId","uiEventId",["uiMapId"]={0,0,8,0},["uiEventId"]={1,0,8,0}}
p["Cmd_DLC_FinalBossGetSelfFightReport_SC"].Definition={"uiMapId","uiEventId","vFightReport",["uiMapId"]={0,0,8,0},["uiEventId"]={1,0,8,0},["vFightReport"]={2,0,sdp.SdpVector((p["CmdDLCFinalBossFightReportUnit"] or assert(MTTDProto["CmdDLCFinalBossFightReportUnit"]))),nil}}
p["CmdDLCRoleData"].Definition={"uiSeasonId","mapSmallBossDamageRatio","mapFinalBossScore","uiSeasonRankId",["uiSeasonId"]={0,0,8,0},["mapSmallBossDamageRatio"]={1,0,sdp.SdpMap(8,8),nil},["mapFinalBossScore"]={2,0,sdp.SdpMap(8,10),nil},["uiSeasonRankId"]={3,0,8,0}}
p["CmdDLCUnionMemberData"].Definition={"stProfile","uiPost","stDLCData","mapFinalBossUnionRank","mapFinalBossUnionScore",["stProfile"]={0,0,(p["CmdRankProfile"] or assert(MTTDProto["CmdRankProfile"])),nil},["uiPost"]={1,0,8,0},["stDLCData"]={2,0,(p["CmdDLCRoleData"] or assert(MTTDProto["CmdDLCRoleData"])),nil},["mapFinalBossUnionRank"]={3,0,sdp.SdpMap(8,8),nil},["mapFinalBossUnionScore"]={4,0,sdp.SdpMap(8,10),nil}}
p["CmdDLCUnionMemberDetail"].Definition={"stDLCData","vCardPlan","mapSmallBossStatus","mapFinalBossStatus",["stDLCData"]={0,0,(p["CmdDLCRoleData"] or assert(MTTDProto["CmdDLCRoleData"])),nil},["vCardPlan"]={1,0,sdp.SdpVector((p["CmdDLCCard"] or assert(MTTDProto["CmdDLCCard"]))),nil},["mapSmallBossStatus"]={2,0,sdp.SdpMap(8,8),nil},["mapFinalBossStatus"]={3,0,sdp.SdpMap(8,8),nil}}
p["Cmd_DLC_ViewUnionMemberData_CS"].Definition={"uiSeasonId","uiMapId",["uiSeasonId"]={0,0,8,0},["uiMapId"]={1,0,8,0}}
p["Cmd_DLC_ViewUnionMemberData_SC"].Definition={"uiSeasonId","uiMapId","uiUnionId","vMember",["uiSeasonId"]={0,0,8,0},["uiMapId"]={1,0,8,0},["uiUnionId"]={2,0,8,0},["vMember"]={3,0,sdp.SdpVector((p["CmdDLCUnionMemberData"] or assert(MTTDProto["CmdDLCUnionMemberData"]))),nil}}
p["Cmd_DLC_ViewUnionMemberDetail_CS"].Definition={"uiSeasonId","uiMapId","stRole",["uiSeasonId"]={0,0,8,0},["uiMapId"]={1,0,8,0},["stRole"]={2,0,(p["PlayerIDType"] or assert(MTTDProto["PlayerIDType"])),nil}}
p["Cmd_DLC_ViewUnionMemberDetail_SC"].Definition={"uiSeasonId","uiMapId","uiUnionId","stProfile","stDetail",["uiSeasonId"]={0,0,8,0},["uiMapId"]={1,0,8,0},["uiUnionId"]={2,0,8,0},["stProfile"]={3,0,(p["CmdRankProfile"] or assert(MTTDProto["CmdRankProfile"])),nil},["stDetail"]={4,0,(p["CmdDLCUnionMemberDetail"] or assert(MTTDProto["CmdDLCUnionMemberDetail"])),nil}}
p["Cmd_DLC_ClaimBookStory_CS"].Definition={"uiStoryGroupId","uiEventId",["uiStoryGroupId"]={0,0,8,0},["uiEventId"]={1,0,8,0}}
p["Cmd_DLC_ClaimBookStory_SC"].Definition={"vReward",["vReward"]={0,0,sdp.SdpVector((p["CmdIDNum"] or assert(MTTDProto["CmdIDNum"]))),nil}}
p["CmdId_Push_DLC_ChessUpdate"]=20358
p["CmdId_Push_DLC_ChessDelete"]=20359
p["CmdId_Push_DLC_EventUpdate"]=20360
p["CmdId_Push_DLC_EventDelete"]=20361
p["CmdId_Push_DLC_Roll_Dice"]=20362
p["CmdId_Push_DLC_Card_Delete"]=20363
p["CmdId_Push_DLC_Card_Add"]=20364
p["CmdId_Push_DLC_Card_Update"]=20371
p["CmdId_Push_DLC_Card_Transfer"]=20372
p["CmdId_Push_DLC_Season_Update"]=20365
p["CmdId_Push_DLC_RevealFog"]=20373
p["CmdId_DLC_GetInit_CS"]=30901
p["CmdId_DLC_GetInit_SC"]=30902
p["CmdId_DLC_TriggerEvent_CS"]=30903
p["CmdId_DLC_TriggerEvent_SC"]=30904
p["CmdId_DLC_CardShopEnter_CS"]=30933
p["CmdId_DLC_CardShopEnter_SC"]=30934
p["CmdId_DLC_CardBag_Get_CS"]=30905
p["CmdId_DLC_CardBag_Get_SC"]=30906
p["CmdId_DLC_Card_Upgrade_CS"]=30907
p["CmdId_DLC_Card_Upgrade_SC"]=30908
p["CmdId_DLC_CardPlan_Get_CS"]=30909
p["CmdId_DLC_CardPlan_Get_SC"]=30910
p["CmdId_DLC_CardPlan_Save_CS"]=30911
p["CmdId_DLC_CardPlan_Save_SC"]=30912
p["CmdId_DLC_BossGetRank_CS"]=30913
p["CmdId_DLC_BossGetRank_SC"]=30914
p["CmdId_DLC_BossOneClickDrawReward_CS"]=30915
p["CmdId_DLC_BossOneClickDrawReward_SC"]=30916
p["CmdId_DLC_ReportPosition_CS"]=30917
p["CmdId_DLC_ReportPosition_SC"]=30918
p["CmdId_DLC_CardChooseViewList_CS"]=30919
p["CmdId_DLC_CardChooseViewList_SC"]=30920
p["CmdId_DLC_ItemCardChooseViewList_CS"]=30921
p["CmdId_DLC_ItemCardChooseViewList_SC"]=30922
p["CmdId_DLC_ItemCardChooseSelect_CS"]=30923
p["CmdId_DLC_ItemCardChooseSelect_SC"]=30924
p["CmdId_DLC_ClaimPassAllReward_CS"]=30925
p["CmdId_DLC_ClaimPassAllReward_SC"]=30926
p["CmdId_DLC_FastPassMultiLayer_CS"]=30941
p["CmdId_DLC_FastPassMultiLayer_SC"]=30942
p["CmdId_DLC_FastPassSecretStage_CS"]=30943
p["CmdId_DLC_FastPassSecretStage_SC"]=30944
p["CmdId_DLC_FinalBossUnlockDifficulty_CS"]=30939
p["CmdId_DLC_FinalBossUnlockDifficulty_SC"]=30940
p["CmdId_DLC_FinalBossGetRank_CS"]=30927
p["CmdId_DLC_FinalBossGetRank_SC"]=30928
p["CmdId_DLC_FinalBossOneClickDrawReward_CS"]=30929
p["CmdId_DLC_FinalBossOneClickDrawReward_SC"]=30930
p["CmdId_DLC_FinalBossGetSelfFightReport_CS"]=30931
p["CmdId_DLC_FinalBossGetSelfFightReport_SC"]=30932
p["CmdId_DLC_ViewUnionMemberData_CS"]=30935
p["CmdId_DLC_ViewUnionMemberData_SC"]=30936
p["CmdId_DLC_ViewUnionMemberDetail_CS"]=30937
p["CmdId_DLC_ViewUnionMemberDetail_SC"]=30938
p["CmdId_DLC_ClaimBookStory_CS"]=30945
p["CmdId_DLC_ClaimBookStory_SC"]=30946
p["DLCFinalBossRankType_PersonalWorld"]=1
p["DLCFinalBossRankType_GuildWorld"]=2
p["DLCFinalBossRankType_GuildInner"]=3
p["DLCFinalBossRewardType_Personal"]=1
p["DLCFinalBossRewardType_Guild"]=2
p["DLCBossViewStatus_Locked"]=0
p["DLCBossViewStatus_Open"]=1
p["DLCBossViewStatus_Completed"]=2
return p
end
