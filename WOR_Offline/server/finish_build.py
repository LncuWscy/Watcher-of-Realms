# -*- coding: utf-8 -*-
"""Cmd_Stage_FinishChallenge_SC(10606) 构造器（阶段423）。

【结构（游戏内实测）】
Cmd_Stage_FinishChallenge_SC 2 字段：
    1 stSC           Struct (CmdFinishChallengeInfoSC, 38 字段)
    2 iFightSceneType 8

CmdFinishChallengeInfoSC 关键字段：
    0  iStageId         8    关卡 id
    1  iScore           8    分数（三星判定）
    2  vReward          14   Vector 掉落奖励
    6  bDailyFirstFail  1    每日首败
    14 bFirst3Star      1    是否首次三星
    15 v3StarReward     14   三星奖励
    16 iChapterTotalScore 8  章节总分
    17 v3ChapterTotalStarReward 14
    ...
    44 bSweepValid      1
    46 uiPassWave       8    通过波数

【结算逻辑】
客户端打完发 10605（含 iStageId/iScore/iFightUid/iFinishType 等），
服务端回 10606，客户端据此显示结算界面并退出战斗。
最小合法响应：stSC 里给 iStageId + iScore + bFirst3Star + uiPassWave。
"""
import io
import os
import sys

sys.path.insert(0, r"D:\WOR_Offline\server")
sys.stdout.reconfigure(encoding="utf-8")

from sdp import w_sbeg, w_send, w_pos, w_str, w_header, w_varint, T_VEC, T_MAP

OUT_SBEG = 0
OUT_SEND = 0


def build_finish_challenge(iStageId, iScore=3, bFirst3Star=True,
                           bDailyFirstFail=False, iKillEnemyNum=10,
                           uiPassWave=1, iChapterTotalScore=3,
                           iFightSceneType=0):
    """构造 Cmd_Stage_FinishChallenge_SC(10606) 负载（不含外层 SBeg/SEnd）。"""
    out = bytearray()

    # stSC (tag1): Struct = CmdFinishChallengeInfoSC
    st = bytearray()
    st += w_pos(0, iStageId)              # iStageId
    if iScore:
        st += w_pos(1, iScore)            # iScore
    # 掉落奖励留空（vReward 省略）
    if bDailyFirstFail:
        st += w_pos(6, 1)                 # bDailyFirstFail
    if bFirst3Star:
        st += w_pos(14, 1)                # bFirst3Star
    if iChapterTotalScore:
        st += w_pos(16, iChapterTotalScore)  # iChapterTotalScore
    if iKillEnemyNum:
        st += w_pos(43, iKillEnemyNum)    # iKillEnemyNum (tag43)
    if uiPassWave:
        st += w_pos(46, uiPassWave)       # uiPassWave (tag46)
    out += w_sbeg(1) + st + w_send(0)

    if iFightSceneType:
        out += w_pos(2, iFightSceneType)

    return bytes(out)


def wrap(payload, sbeg=OUT_SBEG, send=OUT_SEND):
    return w_sbeg(sbeg) + payload + w_send(send)


if __name__ == "__main__":
    from sdp import parse_struct, T_SBEG, T_VEC

    p = build_finish_challenge(1001001)
    full = wrap(p)
    print("结算负载 %d 字节，整包 %d 字节" % (len(p), len(full)))
    print("hex:", full.hex(" "))

    fs, _ = parse_struct(full)
    top = fs[0].value if (len(fs) == 1 and fs[0].typ == T_SBEG) else fs
    for f in top:
        if f.typ == T_SBEG:
            print("  tag %-3d Struct(stSC) 字段 %d 个:" % (f.tag, len(f.value)))
            for g in f.value:
                print("      tag %-3d = %r" % (g.tag, g.value))
        else:
            print("  tag %-3d = %r" % (f.tag, f.value))
