# -*- coding: utf-8 -*-
"""Daily sign-in protocol handlers.

Only a real Cmd_Act_EveryDaySign_GetReward_CS request advances sign-in quests.
The successful day is persisted in the save so reconnects and server restarts
cannot count the same business day twice.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import proto2
import questengine as QE
from sdp import parse_struct, T_POS, T_SBEG


def _top(cs):
    if not cs:
        return []
    try:
        fields, _ = parse_struct(cs)
    except Exception:  # noqa: BLE001
        return []
    if len(fields) == 1 and fields[0].typ == T_SBEG:
        return fields[0].value
    return fields


def _int(fields, tag, default=0):
    for field in fields:
        if field.tag == tag and field.typ == T_POS:
            return int(field.value)
    return int(default)


def h_get_reward(ctx):
    activity_id = _int(_top(ctx.get("cs")), 0, 0)
    fresh, sign_times, reward_time = QE.record_signin(activity_id)
    if not reward_time:
        reward_time = int(time.time())
    return (proto2.enc_wrap(51552, {
        "vReward": [],
        "iRewardTime": reward_time,
        "iSignTimes": sign_times,
    }), "EveryDaySign_GetReward_SC(activity=%d %s times=%d)" % (
        activity_id, "success" if fresh else "duplicate", sign_times))
