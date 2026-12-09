# -*- coding: utf-8 -*-
"""Cmd_Stage_GetList_SC(10602) 真实关卡数据（阶段 404 重写）。

【上一版错在哪】
用「100100 + i」猜 id（100101/100102…），客户端完全不认：
    m_StageDatas 一直是 0
    m_CurrentStageId = 1001001（客户端自己算的目标关）
    点「开始」时 iStageId = 0xa98c3d（11110781）——未初始化的垃圾值
    -> 空战斗数据 -> 原生崩溃

【真实 id（游戏内 GetChapterStagesById 实测）】
章节 id = 1001, 1002, ...（1001 + 章序）
关卡 id = 章节id*1000 + 关序  ->  1001001 = N1-1, 1002001 = N2-1

实测各章关数：
    1001:9   1002:12  1003:12  1004:15  1005:15  1006:16
    1007:15  1008:14  1009:17  1010:12  1011:15  ...

【结构】
Cmd_Stage_GetList_SC 6 字段：
    0 vStageList        -> [CmdStageData]
    1 iChallengeChapterFreshTime
    2 mChapterTotalScoreRewardRecord
    3 mChapterTeamIds
    4 mChapterTypeTotalScoreRewardRecord
    5 uiMainStoryExtendUnlockTs

CmdStageData 15 字段：
    0  iStageId            8
    1  iScore              8
    2  bCanAutoChallenge   1
    3  iFaildTime          8    (客户端拼写如此)
    4  iLowScoreTime       8
    5  iAutoChallengeFightUid 10
    6  iEverCanAutoChallenge 8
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

# 实测各章关数（前 11 章）
CHAPTER_STAGE_COUNT = {
    1001: 9, 1002: 12, 1003: 12, 1004: 15, 1005: 15, 1006: 16,
    1007: 15, 1008: 14, 1009: 17, 1010: 12, 1011: 15,
}

# 默认下发前几章
DEFAULT_MAX_CHAPTER = int(os.environ.get("WOR_STAGE_CHAPTERS", "3"))


def stage_id(chapter, index):
    """章节 id + 关序 -> 关卡 id。1001, 1 -> 1001001"""
    return chapter * 1000 + index


def default_stage_ids(max_chapter=None):
    """生成关卡 id 列表。

    环境变量覆盖：
        WOR_STAGE_IDS="1001001,1001002,..."
        WOR_STAGE_CHAPTERS=3        只下发前 3 章
    """
    env = os.environ.get("WOR_STAGE_IDS")
    if env:
        out = []
        for x in env.split(","):
            x = x.strip()
            if x.isdigit():
                out.append(int(x))
        if out:
            return out

    if max_chapter is None:
        max_chapter = DEFAULT_MAX_CHAPTER

    out = []
    for i, (ch, cnt) in enumerate(sorted(CHAPTER_STAGE_COUNT.items())):
        if i >= max_chapter:
            break
        for k in range(1, cnt + 1):
            out.append(stage_id(ch, k))
    return out


def stage_data(sid, score=0, can_auto=True, sweep_valid=True,
               goddess_state=0, kill_num=0, ever_can_auto=True, extra=None):
    """构造一个 CmdStageData（元素体，不含外层 SBeg/SEnd）。"""
    b = bytearray()
    b += w_pos(0, sid)                          # iStageId
    if score:
        b += w_pos(1, score)                    # iScore
    b += w_pos(2, 1 if can_auto else 0)         # bCanAutoChallenge
    if ever_can_auto:
        b += w_pos(6, 1)                        # iEverCanAutoChallenge
    if goddess_state:
        b += w_pos(10, goddess_state)           # iGodessState
    if kill_num:
        b += w_pos(13, kill_num)                # iKillMonsterNum
    b += w_pos(14, 1 if sweep_valid else 0)     # bSweepValid
    if extra:
        for tag, val in extra:
            b += w_pos(tag, val)
    return bytes(b)


def build_stage_list(stage_ids=None, chapter_fresh_time=0,
                     extend_unlock_ts=0, max_chapter=None, passed=None):
    """构造 Cmd_Stage_GetList_SC 负载（不含外层 SBeg/SEnd）。

    [阶段453] passed: 已通关的关卡集合 {stageId: score}。
    第一关 N1-1(1001001) 是新手引导关，需要引导英雄才能过；
    但引导英雄依赖 Guide/gen/level_1 脚本，服务端无法完整复现。
    对策：直接把 1001001 标记为 3 星通关，让玩家直接打第二关。
    """
    if stage_ids is None:
        stage_ids = default_stage_ids(max_chapter)
    if passed is None:
        import os as _os
        if _os.environ.get("WOR_SKIP_STAGE1", "0") == "1":
            # 默认把新手引导关标记为已通关
            passed = {1001001: 3}
        else:
            passed = {}

    out = bytearray()

    # --- 0 vStageList ---
    els = bytearray()
    for sid in stage_ids:
        sc = passed.get(sid, 0)
        els += w_sbeg(0) + stage_data(sid, score=sc) + w_send(0)
    out += w_header(0, T_VEC) + w_varint(len(stage_ids)) + bytes(els)

    # --- 1 iChallengeChapterFreshTime ---
    if chapter_fresh_time:
        out += w_pos(1, chapter_fresh_time)

    # --- 5 uiMainStoryExtendUnlockTs ---
    if extend_unlock_ts:
        out += w_pos(5, extend_unlock_ts)

    return bytes(out)


def wrap(payload, sbeg=OUT_SBEG, send=OUT_SEND):
    return w_sbeg(sbeg) + payload + w_send(send)


if __name__ == "__main__":
    from sdp import parse_struct, T_SBEG, T_VEC

    ids = default_stage_ids()
    print("关卡 id 共 %d 个，前 12 个：" % len(ids))
    print("  ", ids[:12])
    print("  末 5 个：", ids[-5:])

    p = build_stage_list()
    full = wrap(p)
    print()
    print("负载 %d 字节，整包 %d 字节" % (len(p), len(full)))
    print("前 40B:", full[:40].hex(" "))

    fs, _ = parse_struct(full)
    top = fs[0].value if (len(fs) == 1 and fs[0].typ == T_SBEG) else fs
    for f in top:
        if f.typ == T_VEC:
            cnt, sub = f.value
            print("  tag %-3d Vec count=%d" % (f.tag, cnt))
            if sub and sub[0].typ == T_SBEG:
                el = sub[0].value
                print("        元素0: %s"
                      % ", ".join("t%d=%r" % (x.tag, x.value) for x in el))
