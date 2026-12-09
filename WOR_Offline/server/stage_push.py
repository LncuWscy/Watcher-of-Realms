# -*- coding: utf-8 -*-
"""Cmd_Push_StageData(20275) 构造器（阶段434）。

【为什么需要它】
客户端点「开始任务」进入战斗时，除了 10604(StartChallenge_SC)，
还需要 **20275 Cmd_Push_StageData** 推送关卡数据。

证据（logic.bin 反汇编）：
    StageData.lua 里有 HandlerMessage_Push_StageData
    紧跟在 HandlerMessage_Push_MainStoryExtend_Unlock 附近
    和 GetFinishedCondition / SetStageScore 同一批 API

战斗界面卡片空白、战斗无法结束，很可能是因为客户端拿不到关卡的
「通关条件 / 波次 / 掉落」等数据 —— 这些在 CmdStageData 里。

【结构（阶段369 实测）】
Cmd_Push_StageData {
    0 vStageList -> [CmdStageData]
}

CmdStageData 15 字段（同 10602 的元素结构）：
    0  iStageId            8
    1  iScore              8
    2  bCanAutoChallenge   1
    3  iFaildTime          8
    4  iLowScoreTime       8
    5  iAutoChallengeFightUid 10
    6  iEverCanAutoChallenge  8
    7  vFinishedCondition  14
    8  iAutoFightTime      8
    9  iAutoFightData      8
    10 iGodessState        8
    11 vBranchReward       14
    12 iRewardedScore      8
    13 iKillMonsterNum     8
    14 bSweepValid         1
"""
import io
import os
import sys

sys.path.insert(0, r"D:\WOR_Offline\server")
sys.stdout.reconfigure(encoding="utf-8")

from sdp import w_sbeg, w_send, w_pos, w_str, w_header, w_varint, T_VEC, T_MAP

OUT_SBEG = 0
OUT_SEND = 0


def build_push_stage_data(stage_ids=None, scores=None):
    """构造 Cmd_Push_StageData(20275) 负载（不含外层 SBeg/SEnd）。

    stage_ids: 要推送的关卡 id 列表
    scores: {stageId: score} 可选，表示该关的星级

    [阶段453] 默认把新手引导关 1001001 标记为 3 星通关 —— 该关需要引导英雄，
    服务端无法完整复现 Guide/gen/level_1 脚本，直接跳过它去打第二关。
    """
    if stage_ids is None:
        try:
            import stage_build
            stage_ids = stage_build.default_stage_ids()
        except Exception:
            stage_ids = [1001001]

    if scores is None:
        import os as _os
        scores = {1001001: 3} if _os.environ.get("WOR_SKIP_STAGE1", "0") == "1" else {}

    out = bytearray()
    els = bytearray()
    for sid in stage_ids:
        sc = scores.get(sid, 0)
        b = bytearray()
        b += w_pos(0, sid)                      # iStageId
        if sc:
            b += w_pos(1, sc)                   # iScore
        b += w_pos(2, 1)                        # bCanAutoChallenge
        b += w_pos(6, 1)                        # iEverCanAutoChallenge
        b += w_pos(14, 1)                       # bSweepValid
        els += w_sbeg(0) + bytes(b) + w_send(0)

    out += w_header(0, T_VEC) + w_varint(len(stage_ids)) + bytes(els)
    return bytes(out)


def wrap(payload, sbeg=OUT_SBEG, send=OUT_SEND):
    return w_sbeg(sbeg) + payload + w_send(send)


if __name__ == "__main__":
    from sdp import parse_struct, T_SBEG, T_VEC

    p = build_push_stage_data([1001001, 1001002])
    full = wrap(p)
    print("Push_StageData 负载 %d 字节，整包 %d 字节" % (len(p), len(full)))
    print("hex:", full.hex(" "))

    fs, _ = parse_struct(full)
    top = fs[0].value if (len(fs) == 1 and fs[0].typ == T_SBEG) else fs
    for f in top:
        if f.typ == T_VEC:
            cnt, sub = f.value
            print("  tag %d Vec count=%d" % (f.tag, cnt))
            if sub and sub[0].typ == T_SBEG:
                print("        元素0:", [(x.tag, x.value) for x in sub[0].value])
