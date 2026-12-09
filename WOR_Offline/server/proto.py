"""WOR 本地私服 —— 协议结构定义。

field 顺序 = SDP tag 顺序，全部由 dump.cs 的声明顺序核对过。
"""
import struct
from sdp import (w_sbeg, w_send, w_pos, w_neg, w_str, w_f32, w_dbl,
                 w_header, w_varint, T_VEC, T_MAP)

# ---------- 描述式构建 ----------
# ('struct', tag, children) / ('pos',tag,v) / ('neg',tag,v) / ('str',tag,v)
# ('vec',tag,count,children) / ('map',tag,count,children) / ('f32',tag,v) / ('dbl',tag,v)

def build(desc):
    kind, tag = desc[0], desc[1]
    if kind == 'struct':
        out = bytearray(w_sbeg(tag))
        for it in desc[2]:
            if it is not None:
                out += build(it)
        # [阶段163] 结构体收口 tag：Cmd_Net_Connect_SC.Pack 实测 EndStruct(tag=8)
        end_tag = desc[3] if len(desc) > 3 else 0
        out += w_send(end_tag)
        return bytes(out)
    if kind == 'pos':
        return w_pos(tag, desc[2])
    if kind == 'neg':
        return w_neg(tag, desc[2])
    if kind == 'str':
        return w_str(tag, desc[2])
    if kind == 'f32':
        return w_f32(tag, desc[2])
    if kind == 'dbl':
        return w_dbl(tag, desc[2])
    if kind in ('vec', 'map'):
        typ = T_VEC if kind == 'vec' else T_MAP
        body = bytearray()
        for it in desc[3]:
            if it is not None:
                body += build(it)
        if not desc[3]:
            body += w_send(0)   # 空容器必须写 SEnd，否则后续字段被吞
        return w_header(tag, typ) + w_varint(desc[2]) + bytes(body)
    raise ValueError('未知描述: %r' % (desc,))


def S(tag, *children, end=0):
    """结构体描述。end = 收口 SEnd 的 tag（默认 0）。

    [阶段163b] Cmd_Net_Connect_SC.Pack 实测 EndStruct(tag=8)，
    因此需要能指定收口 tag，而不是固定 0。
    """
    return ('struct', tag, [c for c in children if c is not None], end)


def P(tag, v):
    return ('pos', tag, v)


def N(tag, v):
    return ('neg', tag, v)


def T(tag, v):
    return ('str', tag, v)


def F(tag, v):
    return ('f32', tag, v)


def V(tag, count, *children):
    return ('vec', tag, count, [c for c in children if c is not None])


def M(tag, count, *children):
    return ('map', tag, count, [c for c in children if c is not None])


# ---------- 具体结构（字段顺序已核对 dump.cs） ----------

def CmdZoneInfo(tag=0, zone_id=60059, name='LOCAL', version='1.6.46.841.1',
                channel='win_usa', status=1, flag=0, merge_to=0, is_merge=False,
                config_id=1):
    """CmdZoneInfo —— 12 字段。tag 为外层字段 tag，默认 0。"""
    return S(tag,
             P(0, zone_id),          # iZoneId
             T(1, name),             # sZoneName
             P(2, status),           # iStatus
             P(3, flag),             # iFlag
             T(4, version),          # sVersion
             T(5, channel),          # sChannel
             P(6, merge_to),         # iMergeToZone
             P(7, 1 if is_merge else 0),  # bIsMergeZone
             P(8, 0),                # iLastReportTime
             P(9, 0),                # iLastGameTime
             P(10, 0),               # bIsTestZone
             P(11, config_id),       # iConfigId
             )


def CmdAccountInfo(tag=0, account_name='Player', data=None):
    """CmdAccountInfo —— 2 字段：sAccountName + mData(字典)。"""
    items = []
    if data:
        for k, v in data.items():
            items.append(M(0, 2, T(0, k), T(0, v)))
    return S(tag,
             T(0, account_name),
             M(1, len(items), *items) if items else None,
             )


def Cmd_Net_Connect_SC(session_key='', exchange_interval=6):
    """Cmd_Net_Connect_SC —— 2 字段。

    [阶段163] 按 Pack/Unpack 反汇编修正：
      SBeg tag = 7   （0x2E53940 mov r8d,7 / Unpack 0x2E53ADB cmp ecx,7）
      sNewSessionKey      = StringWrapper，线上 Str tag=0
      iExchangeInterval   = uint，       线上 Pos tag=0   ★ 不是 tag=1
    """
    return S(7,
             T(0, session_key),        # sNewSessionKey   (tag 0)
             P(1, exchange_interval),  # iExchangeInterval(tag 1) ★ 阶段204 修正
             end=8,                    # SEnd tag=8
             )


def Cmd_Net_EchoNew_SC(v=0):
    """Cmd_Net_EchoNew_SC —— 1 字段。

    [阶段165] Net 族统一 SBeg(7) / SEnd(8)。
    """
    return S(7, P(0, v), end=8)


def Cmd_Net_Exchange_SessionKey_SC(key=''):
    """Cmd_Net_Exchange_SessionKey_SC —— 1 字段 sNewSessionKey。

    [阶段220] 三种形态可切（WOR_EXKEY_MODE）：

      客户端发的 10007 明文是 70 00 | 97 4e 01 | 02 | 45 02 70 80 | 80，
      其中 '70 80' = SBeg(0) SEnd(0)，即**空结构用 tag 0/0**。

      若 SC 的 Unpack 也期望 SBeg(0)，那 SBeg(7) 会导致整个结构被跳过。

      A（默认）：S(0, T(0,key), end=0)   与客户端 CS 的 0/0 写法对齐
      B        ：S(7, T(0,key), end=8)   原实现（阶段165）
      C        ：S(0, end=0)             完全空结构
    """
    import os as _os
    _m = _os.environ.get("WOR_EXKEY_MODE", "B")
    if _m == "B":
        return S(7, T(0, key), end=8)
    if _m == "C":
        return S(0, end=0)
    return S(0, T(0, key), end=0)


def Cmd_Login_Auth_SC(account_id=16319843, session_key='', zone_id=60059,
                      zone_name='LOCAL', account_name='Player',
                      server_time_ms=0, gmt_offset=8, new_account=False,
                      channel='win_usa'):
    """Cmd_Login_Auth_SC —— 26 字段。
    wire tag = 声明顺序：0=iAccountId,1=sSessionKey,2=stZone,3=vAccountInfo,
    7=sUserIP,8=sAccountName,9=sCountry,10=iServerTimeMS,11=iTimeGmtOff,...
    """
    return S(0,
             P(0, account_id),                     # iAccountId
             T(1, session_key),                    # sSessionKey
             CmdZoneInfo(tag=2, zone_id=zone_id, name=zone_name,
                         channel=channel),         # stZone
             V(3, 0),                              # vAccountInfo
             T(7, '127.0.0.1'),                    # sUserIP
             T(8, account_name),                   # sAccountName
             T(9, 'SG'),                           # sCountry
             P(10, server_time_ms),                # iServerTimeMS
             P(11, gmt_offset),                     # iTimeGmtOff (GMT+8 = 正数)
             P(12, 0),                             # iNextFreshTime
             P(13, 0),                             # bLocalZoneHasMerged
             P(14, 1 if new_account else 0),       # bNewAccount
             P(15, 0),                             # iAccountFlag
             P(16, 0),                             # uiCreateAlt
             P(19, 0),                             # bSecurityLockFirstReward
             P(21, 0),                             # bEmailBindReward
             P(24, 0),                             # bOpenEncryptAccount
             )


if __name__ == '__main__':
    from sdp import parse_struct
    b = build(S(0, P(0, 1001001), V(2, 1, S(0, P(0, 1), P(1, 2015)))))
    print('构建:', b.hex(' '))
    f, _ = parse_struct(b)
    print('回读:', f)

    z = build(CmdZoneInfo())
    f2, _ = parse_struct(z)
    print()
    print('ZoneInfo:', [(x.tag, x.typ, x.value) for x in f2])

    a = build(Cmd_Login_Auth_SC(server_time_ms=1760000000000))
    print()
    print('Cmd_Login_Auth_SC 长度:', len(a), '字节')
    f3, _ = parse_struct(a)
    for x in f3:
        print('  ', x)


def Cmd_Net_Empty_SC():
    """无字段的 Net SC 结构（Net_Idle_SC / DisConnect_SC 等）。

    [阶段165] Pack RVA 0x2062B70：BeginStruct(7) ... EndStruct(8)。
    """
    return S(7, end=8)


# [阶段235/236] 业务首包（空列表版本）—— 验证客户端在等什么
#   V(tag, count, *children)：count 是元素个数，空列表就传 0
def Cmd_SRPG_GetInit_SC():
    """Cmd_SRPG_GetInit_SC：11 个列表字段全空（count=0）。"""
    return S(7,
             V(0, 0),    # vCopys
             V(1, 0),    # vContainers
             V(2, 0),    # vActors
             V(3, 0),    # vEvents
             V(4, 0),    # vFinishCopy
             V(5, 0),    # vHasDrawRewardCopy
             V(6, 0),    # vCopyTypes
             V(7, 0),    # vFirstClearId
             V(8, 0),    # vHasDrawRewardFirstClearId
             V(9, 0),    # vUnlockMountId
             V(10, 0),   # mActorBaseData
             end=8)


def Cmd_BigMap_GetInit_SC():
    """Cmd_BigMap_GetInit_SC —— 先给最小空结构，字段待实测。"""
    return S(7, end=8)
