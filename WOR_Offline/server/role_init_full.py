# -*- coding: utf-8 -*-
"""Cmd_Role_Init_SC 全字段生成器（阶段285）。

按 role_init_fields.json 的 116 字段表，自动给每个字段填类型零值：
  i/ui/ul -> Pos 0
  b       -> Pos 0
  s       -> Str ""
  st      -> 空结构 SBeg+SEnd
  v       -> 空 vector
  m       -> 空 map
例外：几个关键字段给有意义的值（uid/name/level/bNewRole 等）。

目的：排除「Lua 侧读某字段 nil 解引用被 pcall 吞掉」这条假设。
"""
import io
import json
import sys

sys.path.insert(0, r"D:\WOR_Offline\server")
sys.stdout.reconfigure(encoding="utf-8")

from sdp import (w_sbeg, w_send, w_pos, w_str, w_header, w_varint,
                 T_VEC, T_MAP)

FIELDS_JSON = r"D:\Yx\WOR\_docs\role_init_fields.json"

# 关键字段的真实值（其余填零）
IMPORTANT = {
    "iUid": 10001,
    "sName": "Player",
    "iExp": 0,
    "iLevel": 1,
    "iCoin": 100000,
    "iDiamond": 100000,
    "iEnergy": 120,
    "iFaceId": 1,
    "iVipLevel": 0,
    "iGender": 1,
    "iConfigId": 1,
    "iRegionId": 1,
    "iAllianceId": 0,
    "iAllianceLevel": 0,
    "sAllianceName": "",
    "sFacePath": "",
    "sFBFaceId": "",
    "sCreateRoleCountry": "",
    "sSignatureInfo": "",
    "bNewRole": 0,
    "bNeedRealNameAuth": 0,
    "bHasSetRoleName": 1,
    "iHeroExp": 0,
    "uiBattleNetType": 0,
    "iMaxBoss2Damage": 0,
    "iChatFrameId": 0,
    "iFaceFrameId": 0,
    "iCommonFuncFlag": 0,
    "ulCommonFlag": 0,
    "uiNewActListCmdFlag": 0,
    "uiEnergyBuyTimes": 0,
    "uiEnergyBuyResetTime": 0,
    "uiArmyCumulativeCnt": 0,
    "uiLastArmyCumulativeRewardId": 0,
    "uiBirthModifyCount": 0,
}

# 明确跳过不发的字段（太复杂且可选）
SKIP = {
    "stServerConfigData",   # 内部还有一堆字段，空结构有风险，先不发
}


def kind(name):
    if name.startswith(("ui", "ul")):
        return "u"
    if name.startswith("st"):
        return "st"
    if name.startswith("i"):
        return "i"
    if name.startswith("b"):
        return "b"
    if name.startswith("s"):
        return "s"
    if name.startswith("v"):
        return "v"
    if name.startswith("m"):
        return "m"
    return "i"


def build_full(server_time_ms=0):
    fs = json.load(io.open(FIELDS_JSON, encoding="utf-8"))["fields"]
    out = bytearray()
    sent = []
    skipped = []
    for tag, name in enumerate(fs):
        if name in SKIP:
            skipped.append((tag, name))
            continue
        k = kind(name)
        try:
            if k == "s":
                out += w_str(tag, str(IMPORTANT.get(name, "")))
            elif k == "st":
                out += w_sbeg(tag) + w_send(0)
            elif k in ("v", "m"):
                typ = T_VEC if k == "v" else T_MAP
                out += w_header(tag, typ) + w_varint(0)
            else:
                out += w_pos(tag, int(IMPORTANT.get(name, 0)))
            sent.append((tag, name))
        except Exception as e:
            skipped.append((tag, name))
            print("  跳过 tag %d %s: %s" % (tag, name, e))
    return bytes(out), sent, skipped


def wrap_full(payload, tag=7, end=8):
    return w_sbeg(tag) + payload + w_send(end)


if __name__ == "__main__":
    from sdp import parse_struct, T_SBEG
    p, sent, skipped = build_full(server_time_ms=1760000000000)
    full = wrap_full(p)
    print("全字段负载 %d 字节，整包 %d 字节" % (len(p), len(full)))
    print("已发 %d 个字段，跳过 %d 个" % (len(sent), len(skipped)))
    if skipped:
        print("跳过:", skipped)
    fs, _ = parse_struct(full)
    top = fs[0].value if (len(fs) == 1 and fs[0].typ == T_SBEG) else fs
    print("回读顶层字段数 %d" % len(top))
    # 抽查几个
    for want in (0, 1, 3, 40, 113, 115):
        got = [f for f in top if f.tag == want]
        print("   tag %-3d -> %s" % (want, repr(got[0].value)[:40] if got else "缺失"))
