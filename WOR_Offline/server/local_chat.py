"""Local offline world chat with deterministic script bots.

The client already ships the native chat UI.  This module only supplies the
local channel data and never opens a network connection.
"""
import copy
import re
import time

import gamedata as G
import proto2
import union_state as us
from sdp import T_POS, T_SBEG, T_STR, parse_struct

CHANNEL = 10  # observed native world-channel id; guild chat remains channel 2
MAX_MESSAGES = 120
MIN_SEND_INTERVAL = 2
KEY = "local_chat"

BOTS = ((910001, "小潮助手", 2001),)

_BOT_RULES = (
    (re.compile(r"有人吗|有人在吗|在吗|在不在|hello|hi\b", re.I), (
        "在呢，想聊游戏还是问攻略？",
        "在的。你最近在打哪个副本？")),
    (re.compile(r"你在说什么|听不懂|答非所问|没听懂|什么回复|说人话"), (
        "抱歉，刚才答偏了。你是想问哪个玩法？",
        "确实没接好你的话。你说一下具体卡在哪，我重新回答。")),
    (re.compile(r"谢谢|谢了|多谢|感谢"), (
        "不客气，游戏里遇到问题再喊我。",
        "不用谢，祝你今天出货。")),
    (re.compile(r"神器|精炼|打造"), (
        "你问的是神器打造还是精炼？把神器名称和当前阶段告诉我，我帮你一起看。",
        "是打造材料不够，还是精炼没反应？说下神器名称和你点到哪一步。")),
    (re.compile(r"试炼|副本|关卡|首领之书"), (
        "你说的是哪一类试炼？发副本名字或关卡号，我帮你看具体情况。",
        "卡在哪个副本、哪一关？告诉我关卡号，我好对着帮你查。")),
    (re.compile(r"英雄|形态|皮肤"), (
        "你是问哪个英雄的形态？想看获取方式、显示还是副本里是否生效？",
        "告诉我英雄名字和形态名称，我再帮你看获取或穿戴问题。")),
    (re.compile(r"商城|商店|礼包"), (
        "你找的是活动商城还是矮人商店？把礼包名字发来，我帮你对入口。",
        "哪个礼包有问题？说下礼包名和所在商店，我帮你确认。")),
    (re.compile(r"海盗|宝藏|活动"), (
        "你说的是海盗入侵还是宝藏海岸？具体是入口、奖励还是关卡问题？",
        "是哪个活动遇到问题了？告诉我活动名和现象，我来对一下。")),
    (re.compile(r"哈哈|笑死|好玩|有意思"), (
        "哈哈，今天打本顺利吗？",
        "这游戏有时候确实挺有节目效果。")),
)

_FALLBACK = (
    "我在呢。你具体想聊哪个玩法？",
    "这个我还没听明白，可以多说一点吗？",
    "你把英雄名、副本名或者关卡号发来，我好接着聊。",
    "嗯嗯，后来怎么样了？",
)

_WELCOME = (
    "在呢，欢迎来聊天。攻略、阵容或者日常闲聊都可以。",
)


def _state():
    data = G.doc()
    bucket = data.setdefault(KEY, {})
    if not isinstance(bucket, dict):
        bucket = {}
        data[KEY] = bucket
    bucket.setdefault("sequence", 0)
    bucket.setdefault("messages", [])
    bucket.setdefault("lastSend", 0)
    return bucket


def _field_map(ctx):
    fields, _ = parse_struct(ctx.get("cs") or b"")
    if len(fields) == 1 and fields[0].typ == T_SBEG:
        fields = fields[0].value
    return {f.tag: f for f in fields}


def channel(ctx):
    f = _field_map(ctx).get(0)
    return int(f.value) if f is not None and f.typ == T_POS else 0


def _message(ctx):
    f = _field_map(ctx).get(1)
    if f is None or f.typ != T_STR:
        return ""
    value = f.value
    if isinstance(value, bytes):
        value = value.decode("utf-8", "replace")
    return str(value).strip()


def _role_base():
    profile = (G.doc().get("player_profile") or {})
    return {
        "iUid": us.my_uid(),
        "sName": us.my_name(),
        "iLevel": us.my_level(),
        "iFaceId": int(profile.get("face_id") or 2001),
        "iFaceFrameId": int(profile.get("face_frame_id") or 0),
        "iZoneId": us.my_zone(),
        "iUnionId": 0,
    }


def _entry(role, message, bot=False):
    bucket = _state()
    bucket["sequence"] = int(bucket.get("sequence") or 0) + 1
    item = dict(role)
    item.update({
        "iChannel": CHANNEL,
        "sMessage": str(message),
        "iTime": int(time.time()),
        "iChatUid": bucket["sequence"],
        "iUnionId": 0,
        "vUnionChatType": [1],
        "stSharedRole": {
            "stRoleId": {"iZoneId": int(role.get("iZoneId") or 0),
                         "iUid": int(role.get("iUid") or 0)},
            "sName": str(role.get("sName") or ""),
            "iLevel": int(role.get("iLevel") or 1),
            "iFaceId": int(role.get("iFaceId") or 0),
            "iUnionId": 0,
            "iFaceFrameId": int(role.get("iFaceFrameId") or 0),
        },
        "stSharedAlliance": {
            "iAllianceId": 0,
            "stMaster": {"iZoneId": int(role.get("iZoneId") or 0),
                         "iUid": int(role.get("iUid") or 0)},
        },
        "stToRoleId": {"iZoneId": 0, "iUid": 0},
    })
    if bot:
        item["bIsRobot"] = 1
    bucket["messages"].append(item)
    del bucket["messages"][:-MAX_MESSAGES]
    return item


def _bot_reply(message, index=0):
    for pattern, replies in _BOT_RULES:
        if pattern.search(message):
            return replies[int(index) % len(replies)]
    return _FALLBACK[int(index) % len(_FALLBACK)]


def _bot(index):
    uid, name, face = BOTS[index % len(BOTS)]
    return {"iUid": uid, "sName": name, "iLevel": 30,
            "iFaceId": face, "iFaceFrameId": 0,
            "iZoneId": us.my_zone(), "iUnionId": 0}


def guild_reply(ctx):
    """Add one local bot response alongside the existing guild chat flow."""
    message = _message(ctx)
    if not message or len(message) > 300:
        return
    bucket = _state()
    reply = _bot_reply(message, int(bucket.get("sequence") or 0))
    bot = _entry(_bot(bucket.get("sequence", 0)), reply, bot=True)
    bucket["messages"].pop()
    guild = us.union()
    log = guild.setdefault("chat", [])
    bot["iChannel"] = 2
    bot["iUnionId"] = int(guild.get("id") or 0)
    bot["stSharedRole"]["iUnionId"] = bot["iUnionId"]
    bot["sAlliance"] = str(guild.get("name") or "")
    bot["vUnionChatType"] = [1]
    bot["iChatUid"] = int(guild.get("chatSequence") or 0) + 1
    guild["chatSequence"] = bot["iChatUid"]
    log.append(bot)
    del log[:-100]
    G.flush()
    ctx.setdefault("local_chat_pushes", []).append(bot)
    ctx.setdefault("local_chat_guild_notify", []).append({
        "stRoleBase": {"iUid": bot["iUid"], "iZoneId": bot["iZoneId"],
                       "sName": bot["sName"], "iLevel": bot["iLevel"],
                       "iFaceId": bot["iFaceId"]},
        "sMessage": reply, "iChatUid": bot["iChatUid"],
        "iTime": bot["iTime"], "vUnionChatType": [1],
    })


def init(ctx):
    bucket = _state()
    if not bucket.get("messages"):
        for index, message in enumerate(_WELCOME):
            _entry(_bot(index), message, bot=True)
        G.flush()
    rows = copy.deepcopy(_state().get("messages") or [])
    return proto2.enc_wrap(11002, {
        "vChatInfo": rows,
        "mChatTime": {},
        "vChatGroup": [],
        "bShowCrossChat": 0,
        "vPersonalChat": [],
        "vShieldRole": [],
    }), "Chat_GetInit_SC(local=%d)" % len(rows)


def send(ctx):
    message = _message(ctx)
    if not message or len(message) > 300 or any(ord(c) < 32 for c in message):
        ctx["response_code"] = 1
        return proto2.enc_wrap(11004, {"iChannel": CHANNEL}), "Local chat rejected"
    bucket = _state()
    now = int(time.time())
    if now < int(bucket.get("lastSend") or 0) + MIN_SEND_INTERVAL:
        ctx["response_code"] = 1
        return proto2.enc_wrap(11004, {"iChannel": CHANNEL}), "Local chat cooldown"
    bucket["lastSend"] = now
    entry = _entry(_role_base(), message)
    bot = _entry(_bot(0), _bot_reply(message, entry["iChatUid"]), bot=True)
    G.flush()
    ctx.setdefault("local_chat_pushes", []).extend([entry, bot])
    return proto2.enc_wrap(11004, {"iChannel": CHANNEL, "iTime": now}), "Local chat sent"


def read(ctx):
    rows = copy.deepcopy(_state().get("messages") or [])
    return proto2.enc_wrap(11010, {
        "iChannel": CHANNEL,
        "vChatInfo": rows,
        "stToRoleId": {"iZoneId": 0, "iUid": 0},
        "iChatType": 0,
    }), "Chat_GetChannel_SC(local=%d)" % len(rows)


def pushes(ctx):
    rows = ctx.pop("local_chat_pushes", [])
    out = []
    for row in rows:
        out.append((20014, proto2.enc_wrap(20014, {"stChatInfo": row}),
                    "Local chat message"))
    for row in ctx.pop("local_chat_guild_notify", []):
        out.append((20127, proto2.enc_wrap(20127, {"stChatInfo": row}),
                    "Local guild bot notification"))
    return out


def selftest():
    bucket = _state()
    bucket["messages"] = []
    bucket["lastSend"] = 0
    # Captured native world SendChat request from dualsrv_spawn.log.
    ctx = {"cs": bytes.fromhex(
        "70 00 0a 41 09 e6 9c 89 e4 ba ba e5 90 97 7f 18")}
    body, label = send(ctx)
    fs, _ = parse_struct(body)
    fields = {f.tag: f for f in fs[0].value}
    assert fields[0].value == CHANNEL and fields[1].value == int(time.time())
    assert label == "Local chat sent"
    assert len(bucket["messages"]) == 2
    assert bucket["messages"][0]["sName"] == us.my_name()
    assert bucket["messages"][1]["bIsRobot"] == 1
    # Captured native world GetChat request includes channel 10 and tag-6 meta.
    read_body, _ = read({"cs": bytes.fromhex("70 00 0a 76 00 00 01 00 80 80")})
    fs, _ = parse_struct(read_body)
    fields = {f.tag: f for f in fs[0].value}
    assert fields[0].value == CHANNEL and fields[6].typ == T_SBEG
    print("LOCAL_CHAT_OK")


if __name__ == "__main__":
    selftest()
