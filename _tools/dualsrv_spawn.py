# -*- coding: utf-8 -*-
"""WOR 本地私服 —— spawn 模式双服（4000 登录 + 4015 上报）。

时序问题（本轮实测确认）：
  客户端一启动立刻连 4000，此时进程还没 attach 完。
  解法：frida spawn 挂起 -> 注入 wor_rpc.js -> 起端口 -> resume。

流程：
  1. spawn 挂起游戏进程
  2. 注入加密桥脚本（暴露 encrypt/decrypt）
  3. 起 4000 / 4015 监听
  4. resume 进程
  5. 4000 收到 Auth_CS -> 解密 -> 回 Auth_SC -> 重新加密发送
"""
import sys, os, socket, threading, time, json

# 包根按 __file__ 推，不写死 D:\Yx\WOR / D:\WOR_Offline。
#   搬到别人机器后旧前缀全失效，且崩溃是静默的（父进程只看 play.log、继续等满 120s）。
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _portroot  # noqa: E402
sys.path.insert(0, _portroot.SERVER)
sys.stdout.reconfigure(encoding="utf-8")
import dlc_delivery as _dlc_delivery  # noqa: E402

import frida  # noqa: E402
from sdp import (w_sbeg, w_send, w_pos, w_neg, w_str, w_vec, w_map, w_header,
                 w_varint,
                 parse_struct, T_SBEG, T_POS, T_NEG, T_F32, T_F64,
                 T_STR, T_VEC, T_MAP, T_SEND, r_varint)  # noqa: E402
from proto import (build, S, P, T, V, M,
                   Cmd_Net_Connect_SC, Cmd_Net_Exchange_SessionKey_SC,
                   Cmd_Net_EchoNew_SC, Cmd_Net_Empty_SC,
                   Cmd_SRPG_GetInit_SC, Cmd_BigMap_GetInit_SC)  # noqa: E402
import wire  # noqa: E402
try:
    from role_init import role_init_sc as _role_init_sc, wrap as _ri_wrap
except Exception:  # role_init.py 缺失时退化为空结构
    _role_init_sc = None
    _ri_wrap = None
try:
    from role_init_full import build_full as _ri_full, wrap_full as _ri_full_wrap
except Exception:
    _ri_full = None
    _ri_full_wrap = None
# [阶段330] V2：按游戏内 def.Definition 实测 spec 构造，外层边界 SBeg(0)/SEnd(0)
try:
    from role_init_v2 import build_payload as _ri2_payload, wrap as _ri2_wrap
except Exception:
    _ri2_payload = None
    _ri2_wrap = None
# [阶段334] 通用业务 SC 构造器（35 个 SC 的权威 spec）
try:
    import sc_build as _sc_build
except Exception:
    _sc_build = None

# [GM 控制台] 本地 HTTP 管理面板（发布/改档/推送），跑在本进程内。
#   sys.path 里加 _gm 目录；失败只打一行日志，绝不影响服务端启动。
# Public channel never imports or starts the GM control service.
_GM = None
_GM_PROFILE = None
try:
    import sys as _sys_gm
    _gm_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '_gm')
    if os.path.isdir(_gm_dir) and _gm_dir not in _sys_gm.path:
        _sys_gm.path.append(_gm_dir)
    import gm_service as _GM
    import gm_profile as _GM_PROFILE
except Exception:
    _GM = None
    _GM_PROFILE = None

# [阶段467 ★] 权威协议表 + 业务构造器 + 真实配置 + 存档。
# 这一组是「48 个 SC 只有 3 个有数据」的正解：
#   proto2     —— 2933 个定义（含容器元素结构），2422/2422 与客户端 def.pack() 逐字节一致
#   builders   —— 抽卡/邮件/任务/装备/神器/商店/推送 的 SC 构造器
#   gamedata   —— 玩家运行时数据（英雄/货币/邮件/任务/抽卡/装备），底层用 state 落盘
#   battle_attr—— 真实属性矩阵 + 真实经验曲线（替代阶段463 的手算表）
#   state      —— 进程外 JSON 存档（重启不丢档）
sys.path.insert(0, _portroot.SERVER)
_p2 = _bd = _ba = _st = _gdata = None
for _name, _var in (("proto2", "_p2"), ("builders", "_bd"),
                    ("battle_attr", "_ba")):
    try:
        _m = __import__(_name)
        globals()[_var] = _m
    except Exception as _e:  # noqa: BLE001
        log_early = "[init] %s 载入失败: %s" % (_name, _e)
        print(log_early, file=sys.stderr)
try:
    import state as _st
    _st.load()
except Exception as _e:
    _st = None
    print("[init] state 载入失败: %s" % _e, file=sys.stderr)
try:
    import gamedata as _gdata
except Exception as _e:
    _gdata = None
    print("[init] gamedata 载入失败: %s" % _e, file=sys.stderr)
try:
    import handlers as _HANDLERS
except Exception as _e:
    _HANDLERS = None
    print("[init] handlers 载入失败: %s" % _e, file=sys.stderr)
try:
    import guide_store as _guide
except Exception as _e:
    _guide = None
    print("[init] guide_store 载入失败: %s" % _e, file=sys.stderr)

# 每个游戏连接一份 handler ctx（handler 用它把「本回合发生了什么」传给 post_push）。
# game_reply 是纯函数式签名（op/seq/cs），拿不到连接对象，所以用 thread-local 传递。
import threading as _thr
_CTX_CURRENT = _thr.local()


def _is_new_role():
    """Role_Init 的新角色标记以当前存档为准，显式环境变量仅用于排障。"""
    override = os.environ.get("WOR_NEWROLE")
    if override is not None:
        return override == "1"
    try:
        return bool(_gdata is not None and _gdata.doc().get("tutorial_mode", False))
    except Exception:  # noqa: BLE001
        return False


def handler_ctx(conn_key=None):
    """取/建当前线程的 handler ctx。"""
    c = getattr(_CTX_CURRENT, "c", None)
    if c is None:
        c = {}
        _CTX_CURRENT.c = c
    return c


def _init_player_data():
    """装载玩家数据；新号资源只允许由原生教程和实际玩法产出。"""
    if _gdata is None or _st is None:
        return
    try:
        _gdata.load()
        # [阶段475] 老档里的装备是「没有属性的摆件」——补上主/副属性。
        #   判据只看字段空不空，幂等，每次启动都跑一遍也不会重复加。
        try:
            _nfill = _gdata.backfill_equip_attrs()
            if _nfill:
                print("[init] 为 %d 件老装备补上属性" % _nfill)
                _gdata.flush()
        except Exception as _e:  # noqa: BLE001
            print("[init] 装备属性补齐失败: %s" % _e)
        _gdata.flush()
        print("[init] 读取存档：英雄 %d 个，关卡 %d 个，抽卡 %d 次"
              % (len(_gdata.heroes()), len(_gdata.stage_scores()),
                 _gdata.lottery().get("total", 0)))
    except Exception as _e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        print("[init] 玩家数据初始化失败: %s" % _e, file=sys.stderr)


_init_player_data()

EXE = _portroot.EXE
CWD = _portroot.ROOT
JS = os.path.join(_portroot.SERVER, "wor_rpc.js")
LOG = os.path.join(_portroot.DOCS, "dualsrv_spawn.log")

# 字段填充档位，用于二分定位哪一个字段让客户端报 got wrong type：
#   0 只有 iAccountId / 1 +sSessionKey / 2 +stZone / 3 全部
MODE = int(os.environ.get("WOR_MODE", "3"))

T0 = time.time()
_lk = threading.Lock()
_LAST_ST = None
_LOG_WRITE_WARNING = False


def log(m):
    global _LOG_WRITE_WARNING
    line = "%8.3f %s" % (time.time() - T0, m)
    print(line, flush=True)
    error = _dlc_delivery.append_log(LOG, line, _lk)
    if error is not None and not _LOG_WRITE_WARNING:
        _LOG_WRITE_WARNING = True
        print("[log] append failed; continuing without file logging: %r" % (error,),
              file=sys.stderr, flush=True)


class Bridge:
    """同步封装 frida RPC 加解密。

    attach 模式要求「先起端口、再启动客户端」，因此端口线程可能比注入更早
    调用本对象；script 通过 bind() 后绑定，绑定前一律阻塞等待。
    """

    def __init__(self, script=None):
        self.script = script
        self.lock = threading.Lock()
        self.ready = False
        self._bound = threading.Event()
        if script is not None:
            self._bound.set()

    def bind(self, script):
        self.script = script
        self._bound.set()

    def wait_ready(self, timeout=40):
        t = time.time()
        while time.time() - t < timeout:
            if not self._bound.is_set():
                time.sleep(0.05)
                continue
            try:
                r = json.loads(self.script.exports_sync.cryptoready())
                if r.get("ready") is True:
                    self.ready = True
                    return True
            except Exception:
                pass
            time.sleep(0.3)
        return False

    def _call(self, name, hexstr):
        if not self._bound.is_set():
            self._bound.wait(25)
        with self.lock:
            r = json.loads(getattr(self.script.exports_sync, name)(hexstr))
        if r["rc"] <= 0 or not r["hex"]:
            raise RuntimeError("%s 失败 rc=%s" % (name, r["rc"]))
        return bytes.fromhex(r["hex"])

    def encrypt(self, plain):
        return self._call("encrypt", plain.hex())

    def decrypt(self, cipher):
        return self._call("decrypt", cipher.hex())


# ---------- SDP 构造 ----------

def bt_zone_info(zone_id, name, version, channel, tag=3):
    """CmdZoneInfo 作为 Auth_SC 的 stZone 字段。

    与 _docs/frame_payload.json 里那份已知良好样本逐字节对齐：
      SBeg(tag) / Pos(0)=iZoneId / Str(1)=name / Pos(2)=iStatus
      / Str(4)=version / Str(5)=channel
    注意：**不写 SEnd**。样本里 StZone 之后直接接下一个字段（0b 01 = Pos(11)），
    末尾三个 80 由外层与字段序列共同收口。多写一个 SEnd 会让客户端错位。
    """
    z = bytearray()
    z += w_sbeg(tag)
    z += w_pos(0, zone_id)      # iZoneId
    z += w_str(1, name)         # sZoneName
    z += w_pos(2, 1)            # iStatus
    z += w_str(4, version)      # sVersion
    z += w_str(5, channel)      # sChannel
    z += w_send(0)              # 必须有边界，否则下一字段会被 CmdZoneInfo 当成自己的
    return bytes(z)


def bt_auth_sc(account_id=16319843, zone_id=60059):
    """Cmd_Login_Auth_SC 的 SDP 载荷。

    对照实验：WOR_REPLAY=1 时，直接把真实 Auth_CS 的 351 字节 bt 原样返回。
    由于 Auth_CS 与 Auth_SC 是两个不同的类，这个包必然不是合法 Auth_SC，
    但若客户端不再抛 got wrong type，就证明外层结构正确、问题只在内层 tag。

    tag 基准来自 Auth_SC.Unpack 反汇编（RVA 0x2E4E630）：
      mov edi,1 / mov edx,edi   → 从 tag 1 开始遍历
      tag n → 跳表 [r15+rax*4+0x2e4ec1c] 分派（tag<=0x32）
    """
    if os.environ.get("WOR_REPLAY") == "1":
        raw = open(os.path.join(_portroot.DOCS, "auth_cs_plain.bin"), "rb").read()
        b1, b2 = raw[4], raw[5]
        ln = (b1 & 0x7f) | ((b2 & 0x7f) << 7)
        return raw[6:6 + ln]

    bt = bytearray()
    bt += w_sbeg(0)
    bt += w_pos(0, account_id)                  # iAccountId   tag 0
    if MODE >= 1:
        bt += w_str(1, "LOCALKEY")              # sSessionKey  tag 1
    if MODE >= 2:
        bt += bt_zone_info(zone_id, "LOCAL", "1.6.39.829.1", "win_usa", tag=2)  # stZone tag 2
    if MODE >= 3:
        # tag 映射全部来自 Auth_SC.Pack 反汇编（RVA 0x2E4DF60）：
        #   7 sUserIP / 8 sAccountName / 9 sCountry / 10 iServerTimeMS(ulong 毫秒)
        #   11 或 27 iTimeGmtOff（正负分支）/ 12 iNextFreshTime
        #   13 bLocalZoneHasMerged / 14 bNewAccount / 15 iAccountFlag
        #   22 sRealAccountName / 23 sEncryptAccountName / 24 bOpenEncryptAccount
        bt += w_str(7, "127.0.0.1")             # sUserIP
        bt += w_str(8, "local")                 # sAccountName
        bt += w_str(9, "CN")                    # sCountry
        # iServerTimeMS 是 ulong 毫秒。原先写死 1 会让客户端的时间计算失效，
        # 实测表现为登录流程在数秒后主动退出。这里给真实当前时间。
        # [阶段312] iServerTimeMS 名字带 MS，但客户端 Lua 把它当**秒**用：
        #   PlayerData.lua:337 -> TimeData.lua:89 os.date('*t', t)
        #   传毫秒会报 "time result cannot be represented in this installation"，
        #   异常被 pcall 吞掉 -> HandlerMessage_Role_Init 整段不执行
        #   -> 后续 23 条 SendMessage_*_GetList 一条都不发。
        #   这已在游戏内实测确认：时间字段填 os.time() 后 call_ok=true。
        bt += w_pos(10, int(time.time()))
        bt += w_pos(11, 8)  # Preserve the local server's UTC+8 login offset.
        bt += w_str(22, "local")                # sRealAccountName（日志里一直是空）
        # [阶段275] vAccountInfo（tag 3）—— Lua 的 HandlerMessage_Role_Init 从这里读
        #   CPlayerData:HandlerMessage_Role_Init 开头就取
        #       mtAccountData.InitData.uiAge
        #       mtAccountData.InitData.uiBattleNetType
        #   取不到就只打一行 "uiAge missing, keep cached age" 然后跳过，
        #   后续 _RoleInit / 那 23 条 SendMessage_*_GetList 全部不发。
        #
        #   CmdAccountInfo 结构（dump.cs）：
        #       sAccountName : StringWrapper          -> tag 0
        #       mData        : XDictionary<str,str>   -> tag 1
        #   字典元素是 key/value 两个字段，都用 tag 0。
        if os.environ.get("WOR_ACCINFO", "1") == "1":
            _kv = os.environ.get("WOR_ACCINFO_KV",
                                 "uiAge=25,uiBattleNetType=1")
            _am = os.environ.get("WOR_ACCINFO_MODE", "empty")
            _items = []
            for _pair in _kv.split(","):
                if "=" not in _pair:
                    continue
                _k, _v = _pair.split("=", 1)
                _items.append(M(0, 2, T(0, _k.strip()), T(0, _v.strip())))
            if _am == "omit":
                # 只发 sAccountName，不给 mData 字段本身
                bt += build(V(3, 1, S(7, T(0, "Player"), end=8)))
            elif _am == "empty":
                bt += build(V(3, 1, S(7, T(0, "Player"), M(1, 0), end=8)))
            elif _am == "sbeg" and _items:
                _it2 = [S(0, T(0, k), T(1, v))
                        for k, v in (p.split("=", 1) for p in _kv.split(",") if "=" in p)]
                bt += build(V(3, 1, S(7, T(0, "Player"),
                                      M(1, len(_it2), *_it2), end=8)))
            elif _am in ("e", "f"):
                # [阶段281] 剩余两种元素形态：
                #   e：字典 SBeg(6) + count，key/value 都用 tag 0
                #   f：字典标准 Map(0x61) + count，元素用 SBeg(0)
                _pairs = [(p.split("=", 1)[0].strip(), p.split("=", 1)[1].strip())
                          for p in _kv.split(",") if "=" in p]
                if _am == "e":
                    _d = bytearray()
                    _d += w_sbeg(1)
                    _d += w_sbeg(6)
                    _d += w_varint(len(_pairs))
                    for _k, _v in _pairs:
                        _d += w_str(0, _k)
                        _d += w_str(0, _v)
                    _d += w_send(0)
                    bt += build(V(3, 1, S(7, T(0, "Player"), end=8)))[:-1] \
                        + bytes(_d) + w_send(8)
                else:
                    _els = [S(0, T(0, k), T(0, v)) for k, v in _pairs]
                    bt += build(V(3, 1, S(7, T(0, "Player"),
                                          M(1, len(_els), *_els), end=8)))
            elif _am == "dict6":
                # [阶段279] XDictionary<StringWrapper,StringWrapper>.Pack(0x2A31F50) 实证：
                #   0x2A32087 mov r8d,6 -> PackHeader(tag,6)   = SBeg(6)  ★ 元素边界
                #   0x2A320A0 call SdpPacker.Pack(tag=0, value) = 元素个数（varint）
                #   然后每个元素 key/value 用 StringWrapper.Pack
                # 也就是说：字典在线上根本不是 Map(0x6_) 头，而是 SBeg(6)+count+...！
                _pairs = [(p.split("=", 1)[0].strip(), p.split("=", 1)[1].strip())
                          for p in _kv.split(",") if "=" in p]
                _d = bytearray()
                _d += w_sbeg(1)                       # 字段 tag=1
                _d += w_sbeg(6)                       # 字典本体 SBeg(6)
                _d += w_varint(len(_pairs))           # 元素个数
                for _i, (_k, _v) in enumerate(_pairs):
                    _d += w_str(0, _k)
                    _d += w_str(1, _v)
                _d += w_send(0)                       # 字典 SEnd
                bt += build(V(3, 1, S(7, T(0, "Player"),
                                      end=8)))[:-1] + bytes(_d) + w_send(8)
            elif _items:
                # [阶段275b] CmdAccountInfo.Pack(0x2065F20) 实证：
                #   0x2065FD0 mov r8d,7  -> PackHeader(tag,7) = SBeg(7)   ★ 不是 0
                #   0x2066004 StringWrapper.Pack(tag=0)  sAccountName
                #   0x206601B XDictionary.Pack(tag=1)    mData
                #   0x2066082 mov r8d,8  -> PackHeader(tag,8) = SEnd(8)   ★
                bt += build(V(3, 1, S(7,
                                      T(0, "Player"),        # sAccountName
                                      M(1, len(_items), *_items),   # mData
                                      end=8)))
    bt += w_send(0) * 2                         # bt 内两个 SEnd（第三个由外层补）
    return bytes(bt)


def build_rsp(msgid, data=b"", seq=0, rspcode=0):
    """外层 RspProto 封装。

    RspProto.Pack 反汇编实证（RVA 0x294EB60）：
      0x294ec67 xor edx,edx    -> tag 0  iRspCmdId  (uint)
      0x294ec9e mov dl,1       -> tag 1  iRspCmdSeq (uint)
      0x294ecd4 mov dl,2       -> tag 2  iPushSeqId (uint)
      0x294ed0c mov dl,5       -> tag 5  iRspCode   (int，正数)
      0x294ed2c mov dl,0x15    -> tag 21 iRspCode   (负数走 21 并取负)
      0x294ed7e mov dl,0x46    -> tag 70 sRspData   (SdpString)

    RspProto.Unpack 反汇编（RVA 0x294EE30）：
      0x294ef77 cmp ecx,6 / ja default   -> 只处理 tag 0..6
      0x294f07f tag 6 -> lea rdx,[r14+0x10] / call 0x1803d6530  (SdpString)
    因此线上 sRspData 用 **tag 6**（Unpack 认的），Pack 侧的 70 是它自己的内部编号。
    类型是 SdpString，线上形式与 String 一致（len + bytes），用 w_str 正确。

    [阶段260] seq 必须回填客户端请求的 Pos(1)。
      客户端 10101 请求头实测：70 00 | f5 4e 01 | 01 45 cb 02 | 70 40 07 ...
      = SBeg(0) Pos(0,10101) Pos(1,回调序号) Str(5,负载)
      RspProto.Pack 的 +0x04 (tag 1) 就是 iRspCmdSeq。
      旧实现恒发 0 → 客户端 SortedSet<cachedMessages> 里那条
      seq=172/173 的待应答消息永远不会被 RemoveCachedMessage 移走，
      CheckCachedMsgTimeout 在 MSG_SEND_TIMEOUT=6s 后判超时 → 关连接重连。
      这正是「每轮恰好 6.000s 断开」的成因。
    """
    stag = int(os.environ.get("WOR_SDATA_TAG", "6"))
    out = bytearray()
    out += w_sbeg(0)
    out += w_pos(0, msgid)
    out += w_pos(1, seq)
    out += w_pos(2, 0)
    # iRspCode 的编码分正负两支（RspProto.Pack 反汇编实证）：
    #   正数 -> tag 5  (Positive)
    #   负数 -> tag 21 (Negative，值取绝对值)
    # 原实现直接 w_pos(5, 负数) 会抛异常并被上层 try 吞掉，
    # 表现为「收了包却没回」——阶段13 用 rspCode=-1 时就是这个假象。
    if rspcode < 0:
        out += w_neg(21, -rspcode)
    else:
        out += w_pos(5, rspcode)
    if data:
        out += w_str(stag, data)
    out += w_send(0)
    return bytes(out)


def _ordered_action_pushes(pushes, request_op):
    """Order state pushes so native action callbacks see fresh hero data first.

    Lottery/star-up callbacks clear their busy state and redraw from the hero
    cache.  Activity/quest/pass notifications are optional for that redraw and
    have historically appeared before the hero/material packets.  If one of
    those auxiliary payloads is rejected by a client build, the later hero
    packet is never applied and the button remains in its spinner state.
    Keep the normal order for all other operations and only prioritize the
    shared hero actions.
    """
    rows = list(pushes or [])
    if int(request_op or 0) not in (10701, 10479):
        return rows
    priority = {
        20115: 0,  # consumed hero instances first
        20008: 1,  # updated/new hero objects
        20060: 1,  # full hero list for direct upgrades
        20119: 2,  # newly discovered base hero marker
        20004: 3, 20005: 3, 20006: 3, 20007: 3, 20055: 3, 20135: 3,
    }
    return [row for _, row in sorted(
        enumerate(rows),
        key=lambda pair: (priority.get(int(pair[1][0]), 10), pair[0]),
    )]


def frame(payload):
    return bytes([0x02]) + (len(payload) + 4).to_bytes(3, "big") + payload


GAME_PORT = int(os.environ.get("WOR_GAME_PORT", "4106"))
# 战斗代理服端口。netstat 实测客户端会向 127.0.0.1:9110 发起 SYN_SENT。
BATTLE_PORT = int(os.environ.get("WOR_BATTLE_PORT", "9110"))


# ---------- 登录后消息载荷 ----------

def bt_getbulletin():
    """Cmd_Login_GetBulletin_SC：SBeg(7) + Pack<XList<CmdBulletinInfo>>(tag0) + Str(50, sExt) + SEnd。

    tag 表由反汇编确认：
      GetBulletin_SC.Pack 0x2E512A0
        0x2E51350  mov r8d,7      -> 结构本体 SBeg（tag=7）
        0x2E5139C  call 0x2187EF0 -> SdpPacker.Pack<XList<CmdBulletinInfo>>(tag=0, required=false)
        0x2E513B6  call 0x140E2B0 -> StringWrapper.Pack(tag=0x32=50) 即 sExt
      GetBulletin_SC.Unpack 0x2E51430
        0x2E514DC  cmp ecx,7      -> 结构本体 SBeg 期望 tag=7
      CmdBulletinInfo.Pack 0x206F500
        0=iBulletinId 1=sTitle 2=sContent 3=iDisplayNum
        4=iDisplayGrade 5=sLinkURL 6=iEndTime
      CmdBulletinInfo.Unpack 0x206F780
        0x206F82D  cmp ecx,7      -> SBeg 期望 tag=7

    注意：GetBulletin_SC 和 CmdBulletinInfo 的 SBeg tag 都是 7（不是 0）。
    之前用 w_sbeg(0) 导致客户端 cmp ecx,7 不匹配 → Invalid decode。

    WOR_BULLETIN 三态：
      empty  : 合法空列表（客户端会停在公告环节，实测不走 CheckUpgrade）
      one    : 一条合法公告（会弹窗等玩家关闭）
      broken : vInfo 写成 Positive（类型错），客户端解析抛异常后跳过继续
    """
    mode = os.environ.get("WOR_BULLETIN", "empty")

    def bulletin(bid, title, content, end_time=4102416000):
        b = bytearray()
        b += w_sbeg(7)                    # CmdBulletinInfo SBeg = tag 7
        if bid:
            b += w_pos(0, bid)          # iBulletinId
        b += w_str(1, title)            # sTitle
        b += w_str(2, content)          # sContent
        if end_time:
            b += w_pos(6, end_time)     # iEndTime
        return bytes(b)

    bt = bytearray()
    bt += w_sbeg(7)                      # GetBulletin_SC SBeg = tag 7
    if mode == "broken":
        # vInfo 写成 Positive，客户端期望 Vector -> 抛异常后跳过公告环节
        bt += w_pos(0, 0)
    elif mode == "one":
        bt += w_vec(0, [bulletin(1, "LOCAL", "local server")])
        bt += w_str(50, "LOCAL")        # sExt（tag 50，不是 1）
    elif mode == "m8_auth":
        # 对照实验：msgid=8 但 payload 用 Auth_SC，用于判定分发是否到达该 handler
        return bt_auth_sc()
    elif mode == "pad":
        # 长度实验：sExt 填充到 ~100 字节，使整包密文达到 Auth_SC 的量级。
        # Auth_SC(113B 密文) 稳定受理，GetBulletin_SC(33B 密文) 不被受理，
        # 用本模式判定是否存在短包问题。
        bt += w_vec(0, [])
        bt += w_str(50, "P" * 100)
    elif mode == "nul":
        # 极简对照：完全不写 sRspData，只留外层 RspProto。
        # 用于判定崩溃是「sRspData 内容」还是「有无 sRspData」引起。
        pass
    elif mode == "raw1":
        # 只写一个字节的 sRspData，最小非空载荷。
        bt += b"\x00"
    elif mode == "bare":
        # 省略 vInfo，只写 sExt（验证「空列表是否可直接省略」）
        bt += w_str(50, "LOCAL")
    else:
        # 必须显式写空的 vInfo(tag0)：客户端 Unpack 后可能直接访问 vInfo.Count，
        # 省略 tag0 会让该字段保持默认值，后续解引用可能抛异常。
        bt += w_vec(0, [])              # vInfo 空列表
        bt += w_str(50, "LOCAL")        # sExt
    if mode == "nul":
        # 外层连 SEnd 也只留一个，返回真正的空结构
        return b""
    bt += w_send(0) * 2
    return bytes(bt)


def bt_checkupgrade_ext(ret=-1, cdn_host=None):
    """Cmd_Login_CheckUpgrade_SC_Ext —— sExt 字段必须装的嵌套 SDP 结构。

    这是 initGame=0 的真正根因修复（阶段114~116 定位链）：

      委托体 <PackLoginCheckUpgradeExt>b__33_0 (0x1594DC0, 2663B)
        -> 0x1594F08 call 0x2E1560（字符串转 SdpUnpacker + 尾调用）
        -> 0x2E1560 尾调用 SdpUnpacker.Unpack<Cmd_Login_CheckUpgrade_SC_Ext> (0x1054160)
        -> 0x10542CC 尾调用 Cmd_Login_CheckUpgrade_SC_Ext.Unpack (0x2E50690)
        -> 0x2E5073B cmp ecx,7 / jne 0x2E50992  ★ 首个 tag 必须是 7 (SBeg)
        -> 0x2E506FF test rbx,rbx / je 0x2E509CB（unpacker 为 null 直接抛异常）

    实测证据（全部多次重复）：
      probe116  0x2E1560 in/out = 2/0        <- 卡在这里
      probe117  AssetValid 66/66、ThreadLocal 35/35 全部正常进出
      probe119  尾调用目标 2/2 = 0x1054160（Unpack<..._Ext>）
      probe113  委托体 in 3 / out 0；probe110 HandleMessage 也不返回
    => 此前服务端把 sExt 写成字符串 "0"，客户端把它当 SDP 字节流去解
       Cmd_Login_CheckUpgrade_SC_Ext，读到非法 tag，于是整个登录链停住。

    字段 tag 表（0x2E507E2 处跳表 mov ecx,[rbp+rax*4+0x2E509E4] 解码所得，
    与 dump.cs 里 struct Cmd_Login_CheckUpgrade_SC_Ext 的字段偏移逐项吻合）：
      0 iFileSize(u32,+0x0)   1 sZipMD5(str,+0x8)     2 sResMD5(str,+0x18)
      3 iVersion(u32,+0x28)   4 sTGRPInfo(str,+0x30)  5 vClientParseRes(list,+0x40)
      6 sClientParseResAddr(str,+0x50)                 7 vClientParseData(list,+0x60)
      8 iRet(int,+0x70)       9 sSocialMedia(str,+0x78) 10 sLink(str,+0x88)
      11 vClientParseResAddr(list,+0x98)
    tag 上限 11（0x2E507D7 cmp ecx,0xb / ja 默认分支）。

    iRet 语义：客户端读它判断扩展解析结果。给 -1 表示「本地无扩展数据」，
    走 0x1594F48 test rax,rax / je 0x15957F1 之外的正常路径。
    """
    bt = bytearray()
    bt += w_sbeg(7)                              # ★ 首个 tag 必须是 7
    bt += w_pos(0, 0)                            # iFileSize = 0
    bt += w_str(1, "")                           # sZipMD5
    bt += w_str(2, "")                           # sResMD5
    bt += w_pos(3, 0)                            # iVersion = 0
    bt += w_str(4, "")                           # sTGRPInfo
    bt += w_vec(5, [])                           # vClientParseRes（空）
    bt += w_str(6, "")                           # sClientParseResAddr
    bt += w_vec(7, [])                           # vClientParseData（空）
    if ret < 0:
        bt += w_neg(8, -ret)                     # iRet 负数走 Negative 编码
    else:
        bt += w_pos(8, ret)
    bt += w_str(9, "")                           # sSocialMedia
    bt += w_str(10, "")                          # sLink
    bt += w_vec(11, [])                          # vClientParseResAddr（空）
    bt += w_send(0)                              # SEnd 收口（0x2E507CE cmp edi,8 期望 8）
    return bytes(bt)


def bt_checkupgrade(zone_id=60059, version="1.6.39.829.1", game_port=None):
    """Cmd_Login_CheckUpgrade_SC。

    tag 来自 Cmd_Login_CheckUpgrade_SC.Pack 反汇编（RVA 0x2E4F900），字段 tag 从 1 起：
      1 iZoneId / 2 sClientVersion / 3 vResPatch / 4 vResVersion
      / 5 vConnServer / 6 iRetryNum / 7 sSignature / 8 vFaceCdnHost
      / 9 sActivityPictureAddr / 10 sCdnVersion / 11 sApkUpdateAddr
      / 12 sForceVersion / 13 sFaceCdnHost

    vConnServer（tag 5）是游戏服地址列表，元素**必须是 "ip:port" 形式**。

    InitGameServer（RVA 0xFD16E0）实证：
      FD17E0  call IndexOf(vConnServer, ":")   -> ebx
      FD1889  test eax,eax
      FD188B  jle  <官方 fallback>             ; 没有冒号 => 返回 -1 => 直接放弃本机地址
      FD19AD  lea  edx,[rbx+1]                 ; host = Substring(0, idx)
      FD19B0  mov  r8d,[str+0x10] / sub r8d,edx; 残留 = 总长 - (idx+1)
      FD19BA  call Substring(start=rbx+1,len=残留) -> 端口串
      FD19E5  call int.Parse(端口串)
      FD1A00  mov  [rdi+0xc8],ebx              ; m_iGameServerPort
    所以裸 IP（无冒号）一定掉 fallback，这就是上一轮"填了仍连官方"的原因。

    元素编码本身是正确的裸字符串：StringWrapper.Pack（RVA 0x140E2B0）
      mov r8d,4 -> Begin(tag, Str) + varint 长度 + 字节，与 w_str 完全一致。
    """
    port = game_port or int(os.environ.get("WOR_GAME_PORT", "4106"))
    host = os.environ.get("WOR_GAME_HOST", "127.0.0.1")
    full = os.environ.get("WOR_CU_FULL", "0") == "1"
    bt = bytearray()
    bt += w_sbeg(7)                      # CheckUpgrade_SC SBeg = tag 7（Unpack cmp ecx,7）
    bt += w_pos(1, zone_id)             # iZoneId（客户端仅非 0 才写）
    bt += w_str(2, version)             # sClientVersion
    if full:
        # 补全所有字段，防止 Unpack 后 NULL 字段被 HandleMessage 解引用。
        # tag 映射（Pack 反汇编 + dump.cs 字段顺序）：
        #   3 vResPatch / 4 vResVersion / 6 iRetryNum / 7 sSignature
        #   8 vFaceCdnHost / 9 sActivityPictureAddr / 10 sCdnVersion
        #   11 sApkUpdateAddr / 12 sForceVersion / 13 sFaceCdnHost
        #   14 sFaceUploadHost / 15 sPhotoCdnHost / 16 sForceUpdateUrl
        #   17 vBattleProxy（XList）
        bt += w_vec(3, [])              # vResPatch
        bt += w_vec(4, [])              # vResVersion
    # [补丁201] iRetryNum 必须无条件下发：
    #   InitGameServer 0xFD1AA1 处 cmp [r12+0x58],0 / jbe 会跳过代理列表填充，
    #   不发这个字段客户端读到 0 → m_lGameServerProxyIP 永远为空 → 越界。
    bt += w_pos(6, int(os.environ.get("WOR_RETRY_NUM", "3")))
    fmt = os.environ.get("WOR_CONN_FMT", "ipport")
    if fmt != "none":
        bt += w_vec(5, [w_str(0, "%s:%d" % (host, port))])
    # sExt（tag 50）必须写非空字符串：StringWrapper.Pack 对空串且非 required
    # 会省略字段（反汇编 0x140E344 cmp len,0 / je 省略），导致 sExt 不进线上流。
    # CheckUpgrade_SC.Pack 反汇编：0x2E4FBC4 lea rcx,[rdi+0x110] + tag 0x32=50。
    #
    # 阶段116 定案：sExt 的内容不是普通字符串，而是一个嵌套的
    # Cmd_Login_CheckUpgrade_SC_Ext SDP 结构（客户端会二次 Unpack）。
    # WOR_CU_SEXT_MODE=struct（默认）写合法结构；=raw 保留旧的字符串写法做对照。
    sext_mode = os.environ.get("WOR_CU_SEXT_MODE", "struct")
    if sext_mode == "struct":
        bt += w_str(50, bt_checkupgrade_ext(
            ret=int(os.environ.get("WOR_CU_EXT_RET", "-1"))))
    elif full or os.environ.get("WOR_CU_SEXT", "0") == "1":
        bt += w_str(50, os.environ.get("WOR_CU_SEXT_VAL", "0"))  # sExt（tag 50，非空）
    if full:
        bt += w_str(7, "")              # sSignature
        bt += w_vec(8, [])              # vFaceCdnHost
        bt += w_str(9, "")              # sActivityPictureAddr
        bt += w_str(10, "")             # sCdnVersion
        bt += w_str(11, "")             # sApkUpdateAddr
        bt += w_str(12, "")             # sForceVersion
        bt += w_str(13, "")             # sFaceCdnHost
        bt += w_str(14, "")             # sFaceUploadHost
        bt += w_str(15, "")             # sPhotoCdnHost
        bt += w_str(16, "")             # sForceUpdateUrl
    # vBattleProxy（tag 17）—— 战斗代理服地址列表。
    #
    # 阶段139 决定性发现（netstat 实测）：客户端连上 4106 后，还会向
    # 127.0.0.1:9110 持续 SYN_SENT。9110 就是它内置的默认战斗代理端口。
    # 该列表为空时客户端仍按默认值去连，导致流程卡在代理连接上。
    #
    # 元素形态与 vConnServer 一致："ip:port"（InitGameServer 同款切分逻辑）。
    bp_host = os.environ.get("WOR_BATTLE_HOST", "127.0.0.1")
    bp_port = int(os.environ.get("WOR_BATTLE_PORT", "9110"))
    if os.environ.get("WOR_BATTLE_PROXY", "1") == "1":
        bt += w_vec(17, [w_str(0, "%s:%d" % (bp_host, bp_port))])
    elif full:
        bt += w_vec(17, [])
    bt += w_send(0) * int(os.environ.get("WOR_SEND_COUNT", "3"))
    return bytes(bt)


def bt_getzone(zone_id=60059, region_id=1):
    """Cmd_Login_GetZone_SC：vZoneList / vRoleList / iRegionId / sExt。"""
    z = bt_zone_info(zone_id, "LOCAL", "1.6.39.829.1", "win_usa", tag=0)
    bt = bytearray()
    bt += w_sbeg(0)
    bt += w_vec(0, [z])                 # vZoneList
    bt += w_vec(1, [])                  # vRoleList
    bt += w_pos(2, region_id)           # iRegionId
    bt += w_send(0) * 2
    return bytes(bt)


# ---------- 自检 ----------

def selftest():
    """不启动客户端，断言 vConnServer 的线上字节与客户端切分语义一致。

    注意：不借用 parse_struct 递归解析 Vector——它对 count>0 的 XList 会把
    后续字段一起吞进元素里，只适合判定外层 msgid。这里直接按字节断言。
    """
    os.environ["WOR_GAME_HOST"] = "127.0.0.1"
    os.environ["WOR_GAME_PORT"] = "4107"
    os.environ["WOR_CONN_FMT"] = "ipport"

    bt = bt_checkupgrade()
    elem = b"127.0.0.1:4107"
    expect = w_header(5, 5) + b"\x01" + w_header(0, 4) + bytes([len(elem)]) + elem
    assert expect in bt, "vConnServer 字节不符\n期望 %s\n实际 %s" % (expect.hex(" "), bt.hex(" "))
    # 空 XList 必须完全省略（客户端 Pack 在 !required && count==0 时不写字节）
    for empty_tag in (3, 4, 8):
        assert w_header(empty_tag, 5) + b"\x00" not in bt, \
            "空列表 tag=%d 不应写字节" % empty_tag
    assert bt.endswith(b"\x80"), "结构必须以单个 SEnd 收口"

    idx = elem.find(b":")                  # 对应客户端 string.IndexOf(":")
    assert idx > 0, "元素不含冒号，客户端 IndexOf 返回 -1 会直接 fallback 到官方地址"
    host, port_s = elem[:idx], elem[idx + 1:]   # 对应两处 string.Substring
    assert host == b"127.0.0.1", host
    assert int(port_s) == 4107, port_s     # 对应 int.Parse -> m_iGameServerPort

    # 反证：裸 IP（无冒号）必须被 IndexOf 判负，这正是上一轮失败的机理
    assert b"127.0.0.1".find(b":") < 0, "反证用例失效"

    # 游戏服应答表：每个关键 opcode 必须给出 op+1 的应答且 bt 可解
    for op, want in ((10001, 10002), (10005, 10006), (10007, 10008),
                     (10101, 10102), (10013, 10014)):
        body, label = game_reply(op)
        fs, _ = parse_struct(body)
        top = fs[0].value if (len(fs) == 1 and fs[0].typ == T_SBEG) else fs
        got = next(f.value for f in top
                   if f.tag == 0 and isinstance(f.value, int) and not isinstance(f.value, bool))
        assert got == want, "%s: op=%s 回包 msgid=%s，应为 %s" % (label, op, got, want)
        assert frame(body)[0] == 0x02, "帧头必须是 0x02"

        # [阶段260] 应答必须原样回填客户端序号（Pos tag=1），否则客户端
        # cachedMessages 无法销账，6 秒后判超时重连。
        body2, _ = game_reply(op, 172)
        fs2, _ = parse_struct(body2)
        top2 = fs2[0].value if (len(fs2) == 1 and fs2[0].typ == T_SBEG) else fs2
        seq2 = next((f.value for f in top2 if f.tag == 1), None)
        assert seq2 == 172, "op=%s 的应答序号未回填：%r" % (op, seq2)

    # BlackMarket_BuyItem is deliberately numbered in reverse.  Keep this
    # outside the op+1 table so a future generic response refactor cannot
    # silently route successful purchases to Cmd_BlackMarket_ListPresetPlan_CS.
    buy_rsp, buy_label = game_reply(21510, 173)
    buy_fields, _ = parse_struct(buy_rsp)
    buy_top = (buy_fields[0].value
               if len(buy_fields) == 1 and buy_fields[0].typ == T_SBEG
               else buy_fields)
    buy_msgid = next(f.value for f in buy_top if f.tag == 0)
    buy_seq = next(f.value for f in buy_top if f.tag == 1)
    assert buy_msgid == 21509, "%s: 购买响应 msgid=%s，应为 21509" % (
        buy_label, buy_msgid)
    assert buy_seq == 173, "21510 的应答序号未回填：%r" % buy_seq

    # sExt 必须是合法的嵌套 Ext 结构：客户端 Ext.Unpack 首个 tag 断言为 7（SBeg）
    # （0x2E5073B cmp ecx,7 / jne 0x2E50992），末尾必须是 SEnd（0x2E507CE cmp edi,8）。
    ext = bt_checkupgrade_ext(ret=-1)
    assert ext[0] == w_sbeg(7)[0], "Ext 首字节必须是 SBeg(tag=7)，实际 0x%02X" % ext[0]
    assert ext[-1] == w_send(0)[0], "Ext 必须以 SEnd 收口，实际 0x%02X" % ext[-1]
    # iRet=-1 必须走 Negative 编码（tag 8, type 1），客户端按 int 读
    assert w_header(8, T_NEG) in ext, "iRet=-1 应编码为 Negative(tag=8)"
    # tag 上限 11：不得出现 tag>11 的字段头（0x2E507D7 cmp ecx,0xb / ja 默认分支）
    fs, _ = parse_struct(ext)
    top = fs[0].value if (len(fs) == 1 and fs[0].typ == T_SBEG) else fs
    assert max(f.tag for f in top) <= 11, "Ext 字段 tag 超出客户端分派上限 11"
    # 结构内部不能再出现嵌套 SBeg（否则客户端会把内层当新结构）
    assert sum(1 for f in top if f.typ == T_SBEG) == 0, "Ext 内层不应再有 SBeg"

    print("selftest OK: vConnServer=[%r] -> host=%s port=%s (%dB); 游戏服应答表 5 项通过; "
          "Ext 结构 %dB 首字节 SBeg(7) 收口 SEnd 字段数=%d" %
          (elem.decode(), host.decode(), port_s.decode(), len(elem), len(ext), len(top)))


def vec_marker_checkout(bt):
    """vConnServer 前一个字段必须是 vResVersion 的空 Vector(4)。"""
    return (w_header(4, 5) + b"\x00") in bt


# ---------- 端口处理 ----------

def dump_stacks(script):
    """抓取客户端全部线程栈，用于判定阻塞点。"""
    if script is None:
        log("[栈] 脚本未就绪，跳过")
        return
    try:
        r = json.loads(script.exports_sync.stacks())
    except Exception as e:
        log("[栈] 抓取失败: %s" % e)
        return
    if r.get("err"):
        log("[栈] 错误: %s" % r["err"])
        return
    ths = r.get("threads") or []
    log("=== 客户端线程栈 (%d 个线程) ===" % len(ths))
    for t in ths:
        bt = t.get("bt") or []
        # 只打印栈里含 GameAssembly / 网络相关的前几层，避免刷屏
        interesting = [x for x in bt if "GameAssembly" in x or "Unity" in x
                       or "ws2_32" in x.lower() or "WS2_32" in x]
        head = interesting[:5] if interesting else bt[:3]
        if not head:
            continue
        log("  [tid %s] %s" % (t.get("tid"), (t.get("name") or "")[:28]))
        for line in head:
            log("      %s" % line)


def extract_msgid(plain):
    """轻量提取 ReturnMsg 的 messageid 与 reqseq，不递归解析嵌套结构。

    外层格式（ReturnMsg.pack 实证）：
      SBeg(0) + Pos(0,msgid) + [Pos(1,rspcode)] + [Pos(2,rspseq)]
      + [Pos(3,reqseq)] + [Str(5,bt)] + [Str(6,errorbt)] + SEnd(0)
    但客户端请求侧的实际字段顺序与 tag 可能不同，因此这里只做
    线性扫描：遇到 Pos 就按 tag 收集，遇到 SBeg 则下钻一层，遇到
    Str/Vec/Map 则跳过其长度，不递归解析内容。
    """
    msgid = None
    reqseq = 0

    def scan(buf, i, depth):
        nonlocal msgid, reqseq
        n = len(buf)
        while i < n:
            hdr = buf[i]
            i += 1
            typ = (hdr >> 4) & 0x0F
            tag = hdr & 0x0F
            if typ > 8:
                return i  # 非法头，停止
            if tag == 0x0F:
                tag, i = r_varint(buf, i)
            if typ == T_POS:
                v, i = r_varint(buf, i)
                if tag == 0 and msgid is None:
                    msgid = v
                elif tag == 5 and reqseq == 0:
                    reqseq = v
            elif typ == T_NEG:
                _, i = r_varint(buf, i)
            elif typ == T_F32:
                i += 4
            elif typ == T_F64:
                i += 8
            elif typ == T_STR:
                ln, i = r_varint(buf, i)
                i += ln
            elif typ in (T_VEC, T_MAP):
                # 跳过 count + 子结构（不做递归解析，避免越界）
                cnt, i = r_varint(buf, i)
                # 子结构跳过：逐字段浅层扫描
                i = scan(buf, i, depth + 1)
            elif typ == T_SBEG:
                i = scan(buf, i, depth + 1)
            elif typ == T_SEND:
                return i
        return i

    scan(plain, 0, 0)
    return msgid, reqseq


def login_handle(c, a, br):
    log("[4000] CONN from %s:%d" % (a[0], a[1]))
    rd = wire.FrameReader()
    c.settimeout(180)
    try:
        while True:
            try:
                d = c.recv(65536)
            except socket.timeout:
                log("[4000] timeout")
                return
            if not d:
                log("[4000] peer closed")
                return
            rd.feed(d)
            while True:
                try:
                    enc = rd.pop()
                except ValueError as e:
                    log("[4000] 帧错误: %s" % e)
                    return
                if enc is None:
                    break
                log("[4000] <= 密文 %dB head=%s" % (len(enc), enc[:12].hex(" ")))
                # attach 模式下客户端可能先于加密桥就绪就发出首包：
                # 此时阻塞等桥，而不是丢弃这个包。
                if not br.ready:
                    log("[4000] 等待加密桥就绪后再解密...")
                    if not br.wait_ready(20):
                        log("[4000] 加密桥超时，丢弃该包")
                        return
                try:
                    plain = br.decrypt(enc)
                except Exception as e:
                    log("[4000] 解密失败: %s" % e)
                    return
                log("[4000] 明文 %dB head=%s" % (len(plain), plain[:12].hex(" ")))
                # 只提取 msgid/reqseq，不做完整递归解析。
                # 完整 parse_struct 会把 ReturnMsg 的 SBeg 递归解析，
                # 遇到 Vector/截断数据时越界崩溃（阶段80 发现的服务端 bug）。
                msgid, reqseq = extract_msgid(plain)
                log("[4000] msgid = %s  reqseq = %s" % (msgid, reqseq))

                # 保存真实明文样本，用于反推 bt 内部结构（必须在 msgid 解析之后）
                try:
                    if msgid == 7:
                        _d7 = os.path.join(_portroot.DOCS, "bulletin_cs_plain.bin")
                        if not os.path.exists(_d7):
                            with open(_d7, "wb") as fp:
                                fp.write(plain)
                            log("[4000] 已保存公告请求 -> bulletin_cs_plain.bin (%dB)" % len(plain))
                    elif msgid == 1:
                        _d1 = os.path.join(_portroot.DOCS, "auth_cs_plain.bin")
                        if not os.path.exists(_d1):
                            with open(_d1, "wb") as fp:
                                fp.write(plain)
                            log("[4000] 已保存 Auth_CS -> auth_cs_plain.bin (%dB)" % len(plain))
                except Exception:
                    pass

                # 对照实验：只收不回。
                # 客户端实测以 0xc0000374（STATUS_HEAP_CORRUPTION）崩溃，
                # 必须先分清「我方回包破坏堆」还是「客户端自身走外部 SDK 崩」。
                # 不回包时若仍崩，崩溃与我方数据无关。
                if os.environ.get("WOR_NOREPLY") == "1":
                    log("[4000] WOR_NOREPLY=1：本包不回，继续读")
                    continue
                # 精细对照：WOR_REPLY_ONLY=1,7 只对这些 msgid 回包，其余静默。
                # 用来二分「哪个回包把堆写坏」。
                _only = os.environ.get("WOR_REPLY_ONLY", "")
                if _only and msgid not in [int(x) for x in _only.split(",") if x.strip()]:
                    log("[4000] WOR_REPLY_ONLY 不含 %s：不回" % msgid)
                    continue

                if msgid == 1:      # Login_Auth_CS -> Auth_SC
                    body = build_rsp(2, bt_auth_sc(), seq=reqseq)
                    label = "Auth_SC"
                elif msgid == 7:    # Login_GetBulletin_CS -> GetBulletin_SC
                    if os.environ.get("WOR_BULLETIN") == "as_auth":
                        # 对照实验：把第二个包换成已知可用的 Auth_SC。
                        # 客户端若能认出（第二次 cmdId=2），说明链路正常、问题在分发；
                        # 若认不出，说明从第二个包起加解密链路就已失效。
                        body = build_rsp(2, bt_auth_sc(), seq=reqseq)
                        label = "Auth_SC(对照)"
                    elif os.environ.get("WOR_BULLETIN") == "probe":
                        # 穷举：同一份空载荷分别用 8/9/10/6 发出，观察客户端认哪个 msgid
                        for probe_id in (8, 9, 10, 6, 11, 12):
                            pb = build_rsp(probe_id, bt_getbulletin(), seq=reqseq)
                            try:
                                c.sendall(frame(br.encrypt(pb)))
                                log("[4000] -> probe msgid=%d seq=%d" % (probe_id, reqseq))
                            except Exception as e:
                                log("[4000] probe 发送失败: %s" % e)
                                return
                            time.sleep(0.15)
                        continue
                    else:
                        body = build_rsp(8, bt_getbulletin(), seq=reqseq,
                                         rspcode=int(os.environ.get("WOR_BULLETIN_RSP", "0")))
                        label = "GetBulletin_SC"
                elif msgid == 5:    # Login_CheckUpgrade_CS -> CheckUpgrade_SC
                    body = build_rsp(6, bt_checkupgrade(), seq=reqseq)
                    label = "CheckUpgrade_SC"
                elif msgid == 3:    # Login_GetZone_CS -> GetZone_SC
                    body = build_rsp(4, bt_getzone(), seq=reqseq)
                    label = "GetZone_SC"
                else:
                    body = build_rsp((msgid or 0) + 1, seq=reqseq)
                    label = "generic_SC(%s)" % ((msgid or 0) + 1)

                try:
                    enc_out = br.encrypt(body)
                except Exception as e:
                    log("[4000] 加密失败: %s" % e)
                    return
                out = frame(enc_out)
                # 可调响应延迟：客户端刚发完请求时若尚未进入等待态，回包可能被丢弃。
                # 实测同一份字节有推进/不推进两种结果，属于时序竞态。
                dly = float(os.environ.get("WOR_RSP_DELAY", "0"))
                # 公告响应单独可调：客户端启动后在加载资源，过早回包会被丢弃。
                # 实测同一字节时好时坏，属于就绪竞态。
                if msgid == 7:
                    dly = float(os.environ.get("WOR_BULLETIN_DELAY", "0"))
                if dly > 0:
                    time.sleep(dly)
                c.sendall(out)
                log("[4000] -> %s 明文%dB 密文%dB 帧%dB (延迟%.0fms)"
                    % (label, len(body), len(enc_out), len(out), dly * 1000))

                # 阶段12：从公告包发出这一刻起，开始记录堆分配/释放的调用方 RVA。
                # 崩溃紧随其后，抓到的序列就能对齐到具体哪一步把堆写坏。
                # 阶段15：主动触发 CheckUpgrade，抢在 10 秒超时之前。
                # CheckUpgrade 若在超时后才发，客户端此时已回落官方地址，
                # vConnServer 会应用到废弃连接上（阶段11 已实证）。
                if armed55 and msgid == 1:
                    def _fire55():
                        time.sleep(1.5)
                        try:
                            rr = json.loads(br.script.exports_sync.fireNow())
                            log("[4000] [p55] IL2CPP 触发 CheckUpgrade: %s"
                                % json.dumps(rr, ensure_ascii=False))
                        except Exception as e:
                            log("[4000] [p55] fireNow 失败: %s" % e)
                    threading.Thread(target=_fire55, daemon=True).start()
                if armed54 and msgid == 1:
                    # 阶段54：Auth 后延迟 1.5s 触发 CheckUpgrade，绕开公告
                    def _fire54():
                        time.sleep(1.5)
                        try:
                            rr = json.loads(br.script.exports_sync.fireNow())
                            log("[4000] [p54] 主动触发 CheckUpgrade: %s"
                                % json.dumps(rr, ensure_ascii=False))
                        except Exception as e:
                            log("[4000] [p54] fireNow 失败: %s" % e)
                    threading.Thread(target=_fire54, daemon=True).start()
                if msgid == 1 and os.environ.get("WOR_FIRE_CU") == "1":
                    time.sleep(float(os.environ.get("WOR_FIRE_DELAY", "0.25")))
                    try:
                        r = json.loads(br.script.exports_sync.fireCU())
                        log("[4000] [p15] 主动触发 CheckUpgrade: %s"
                            % json.dumps(r, ensure_ascii=False))
                    except Exception as e:
                        log("[4000] [p15] fireCU 失败: %s" % e)

                if msgid == 7 and br.script is not None:
                    try:
                        br.script.exports_sync.heapOn()
                        log("[4000] [p12] 堆记录已开启")
                    except Exception as e:
                        log("[4000] [p12] heapOn 失败: %s" % e)

                # 重发实验：客户端的网络读线程要等 Unity 初始化才就绪（实测可能晚到 3.8s），
                # 早发的响应只会在 socket 缓冲里躺着。因此对登录关键包做持续重发，
                # 直到它被读取为止。重复包若被丢弃也不影响状态机。
                if os.environ.get("WOR_RESEND") == "1" and msgid in (7, 5):
                    gap = float(os.environ.get("WOR_RESEND_GAP", "0.5"))
                    times = int(os.environ.get("WOR_RESEND_TIMES", "8"))
                    blob = frame(br.encrypt(body))
                    c.setblocking(False)     # 客户端断开后 sendall 会永久阻塞，改非阻塞
                    for k in range(times):
                        time.sleep(gap)
                        try:
                            c.send(blob)
                            log("[4000] -> %s 重发 %d/%d (间隔%.0fms)"
                                % (label, k + 1, times, gap * 1000))
                        except BlockingIOError:
                            pass                  # 缓冲满，跳过这轮
                        except OSError:
                            log("[4000] 重发中断：连接已断")
                            break
                    c.setblocking(True)

                # 抓一次客户端全线程栈：判定它到底是卡在网络等待、UI 协程还是别处
                if os.environ.get("WOR_STACK_AFTER") == str(msgid):
                    time.sleep(float(os.environ.get("WOR_STACK_DELAY", "1.0")))
                    dump_stacks(br.script)

                # 心跳唤醒实验：客户端读线程迟迟不就绪，推测与主线程调度有关。
                # 这里在等待窗口内周期性调用一次轻量 RPC，观察是否会推进流程。
                if os.environ.get("WOR_POKE") == "1" and msgid == 7:
                    n = int(os.environ.get("WOR_POKE_TIMES", "6"))
                    gap = float(os.environ.get("WOR_POKE_GAP", "0.3"))
                    for k in range(n):
                        time.sleep(gap)
                        try:
                            script = br.script
                            if script is not None:
                                script.exports_sync.dump6()
                                log("[4000] poke %d/%d" % (k + 1, n))
                        except Exception as e:
                            log("[4000] poke 失败: %s" % e)
                            break
    finally:
        try:
            c.close()
        except Exception:
            pass


def battle_handle(c, a, br):
    """战斗代理服（默认 9110）—— 实为 HTTP 服务，不是 SDP 二进制协议。

    阶段139 netstat：客户端连上 4106 后会向 127.0.0.1:9110 发起连接。
    阶段140 实测首包内容：
        50 4f 53 54 20 2f 67 61 6d 65 2f 77 61 74 63 68 65 72 6f 66 72 65 61 6c 6d 73 ...
        = "POST /game/watcherofrealms/..."   ← ★ HTTP 请求

    之前用「原样回显」导致客户端收到非法 HTTP 响应后立即断开重连。
    正确做法是回一个最小的合法 HTTP 响应（200 + JSON 空体），让客户端解析通过。

    响应体给 `{}`：BattleProxyConnectComp 期望拿到代理 IP 列表，
    给空对象让它走「无可用代理」分支，而不是解析失败。
    """
    log("[%d] CONN(战斗代理/HTTP) from %s:%d" % (BATTLE_PORT, a[0], a[1]))
    c.settimeout(60)
    buf = bytearray()
    try:
        # 读取完整的 HTTP 请求头（直到 \r\n\r\n）
        while b"\r\n\r\n" not in buf:
            d = c.recv(65536)
            if not d:
                log("[%d] peer closed（请求未完成，已收 %dB）" % (BATTLE_PORT, len(buf)))
                return
            buf += d
            if len(buf) > 1 << 20:
                log("[%d] 请求过大，丢弃" % BATTLE_PORT)
                return

        head = bytes(buf)
        first = head.split(b"\r\n", 1)[0]
        log("[%d] <= %s" % (BATTLE_PORT, first.decode("latin-1", "replace")))
        # 完整请求头记一次，便于后续按真实字段构造响应
        try:
            htxt = head.decode("latin-1", "replace")
            for line in htxt.split("\r\n"):
                if line.strip():
                    log("[%d]    | %s" % (BATTLE_PORT, line.strip()[:200]))
        except Exception:
            pass

        # 若有 Content-Length，把 body 也读干净
        body = b""
        try:
            txt = head.decode("latin-1", "replace")
            for line in txt.split("\r\n"):
                if line.lower().startswith("content-length:"):
                    need = int(line.split(":", 1)[1].strip())
                    have = len(buf) - (buf.find(b"\r\n\r\n") + 4)
                    if have < need:
                        more = c.recv(need - have)
                        body = more or b""
                    break
        except Exception:
            pass
        if body:
            log("[%d] 请求体 %dB head=%s" % (BATTLE_PORT, len(body), body[:48].hex(" ")))

        payload = b"{}"
        resp = (
            b"HTTP/1.1 200 OK\r\n"
            b"Content-Type: application/json\r\n"
            b"Content-Length: " + str(len(payload)).encode() + b"\r\n"
            b"Connection: close\r\n"
            b"\r\n" + payload
        )
        c.sendall(resp)
        log("[%d] -> HTTP 200 {} (%dB)" % (BATTLE_PORT, len(resp)))
    except socket.timeout:
        log("[%d] timeout（已收 %dB）" % (BATTLE_PORT, len(buf)))
    except Exception as e:
        log("[%d] 异常: %s" % (BATTLE_PORT, e))
    finally:
        try:
            c.close()
        except Exception:
            pass


def _request_header(plain):
    """Validate the complete flat ReqProto envelope without SDP self-healing."""
    if plain[:1] != b"\x70":
        return None
    pos = 1
    values = {}
    try:
        while pos < len(plain):
            header = plain[pos]
            pos += 1
            if header == 0x80:
                if pos != len(plain) or 0 not in values:
                    return None
                op, seq = values[0], values.get(1, 0)
                if not (0 < op < 0xFFFFFFFF and 0 <= seq <= 0xFFFFFFFF):
                    return None
                return op, seq
            typ, tag = header >> 4, header & 15
            if tag == 15:
                tag, pos = r_varint(plain, pos)
            if tag in values:
                return None
            # ReqProto has unsigned opcode/sequence and an opaque string body.
            if (tag in (0, 1) and typ != T_POS) or (tag == 5 and typ != T_STR):
                return None
            if typ in (T_POS, T_NEG, T_F32, T_F64):
                value, pos = r_varint(plain, pos)
                values[tag] = -value if typ == T_NEG else value
            elif typ == T_STR:
                length, pos = r_varint(plain, pos)
                if length > len(plain) - pos:
                    return None
                values[tag] = None
                pos += length
            else:
                return None
    except (ValueError, IndexError):
        return None
    return None


def _peek_op(plain):
    header = _request_header(plain)
    return header[0] if header is not None else None


def _dump_enc_frame(enc, cnt):
    """[补丁453] WOR_GAME_DUMP_ENC=1 时落盘密文帧：留第一份 + 最新一份。"""
    try:
        _ed = os.path.join(_portroot.DOCS, "gameenc")
        os.makedirs(_ed, exist_ok=True)
        if cnt[0] == 0:
            with open(os.path.join(_ed, "enc_first_%dB.bin" % len(enc)), "wb") as _f:
                _f.write(enc)
        cnt[0] += 1
        _fn2 = os.path.join(_ed, "enc_%03d_%dB.bin" % (cnt[0], len(enc)))
        with open(_fn2, "wb") as _f:
            _f.write(enc)
        # 只保留最新一份 enc_NNN_*.bin，其余删掉
        for _old in os.listdir(_ed):
            _p = os.path.join(_ed, _old)
            if (_old.startswith("enc_") and not _old.startswith("enc_first_")
                    and _p != _fn2):
                try:
                    os.remove(_p)
                except Exception:
                    pass
        log("[%d] 密文帧已落盘 %s" % (GAME_PORT, _fn2))
    except Exception as _e:
        log("[%d] 密文落盘失败: %s" % (GAME_PORT, _e))


def game_handle(c, a, br):
    """GameServer 专线。

    与登录线分开：登录线按 msgid 1/3/5/7 走登录协议，游戏线只有 Net_* 系列。
    未知 opcode 一律回 (opcode+1, 空 bt)，保持连接不死，便于观察客户端后续要什么。

    阶段117 关键修正（initGame=0 打通后的新现象）：
      客户端连上 4106 后**一个字节都不发**，静置约 20s 后断开重连。
      说明它进入「等服务端握手」状态，而不是主动发 Cmd_Net_Connect_CS。
      所以连接一建立就必须由服务端先行下发 Cmd_Net_Connect_SC（msgid=10002）。
    """
    log("[%d] CONN from %s:%d" % (GAME_PORT, a[0], a[1]))
    # [补丁453] 帧格式自适应。实测（play.log 675.479）：
    #   进战斗结算时客户端把 10605 FinishChallenge_CS 换成登录服线格式
    #   02 00 01 95 | 401B 密文（405B），而平时是 4B 长度 + 明文 SDP。
    #   旧实现按 len4 读会把 02 00 01 95 当 33554581 字节，死等 33MB ->
    #   客户端 6s 超时踢线 -> 「打怪不掉血 / 战斗无法结束 / 网络连接失败」。
    # AUTOFRAME=1（默认）时逐帧识别；=0 时退回旧的单一模式（WOR_GAME_PLAIN 生效）。
    _auto = os.environ.get("WOR_GAME_AUTOFRAME", "1") == "1"
    rd = wire.FrameReader(mode="game-auto" if _auto else "game")
    # [补丁158] 4106 recv 原始字节打点
    _rx_total = [0]
    # [补丁160] 4106 载荷默认明文 SDP（无加密）；现仅在 AUTOFRAME=0 时决定发/收形态
    _game_plain = os.environ.get("WOR_GAME_PLAIN", "1") == "1"
    # 上一个请求的帧形态，回包必须跟随它（wire.MODE_LOGIN / wire.MODE_GAME）
    _last_fmt = [wire.MODE_GAME]
    # [补丁453] 密文帧落盘诊断：只留第一份与最后一份，便于离线复现
    _dump_enc = os.environ.get("WOR_GAME_DUMP_ENC", "0") == "1"
    _enc_n = [0]
    plog_samples = []

    def _wire_mode():
        """本连接当前应使用的回包形态。

        'login' = 02|len3|密文，'game' = len4|明文。
        """
        if _auto:
            return _last_fmt[0]
        return wire.MODE_GAME if _game_plain else wire.MODE_LOGIN

    def _send_body(body):
        """按当前形态发一帧并返回实际发出的字节。

        [GM 控制台] 这里必须持锁：GM 面板在**另一个线程**里推送（GM 线程
        → channel.push → 本函数），而 game_handle 线程也在发应答。
        两个线程同时 sendall 会让两次写入交错，帧就废了。
        """
        mode = _wire_mode()
        if mode == wire.MODE_LOGIN:
            blob = wire.pack_frame(br.encrypt(body))
        else:
            blob = wire.pack_frame_game_plain(body)
        with _send_lock:
            c.sendall(blob)
        return blob

    _send_lock = threading.Lock()

    # [GM 控制台] 把本连接的发送能力注册给 GM 面板：
    #   面板里的「发放/改档」动作产生的推送包，靠这个回调发到客户端。
    #   断开时（finally）注销；推送失败时 channel 也会自己摘掉这条连接。
    # [阶段478.4] 额外给一个 close 回调：GM 面板的「让客户端重登」要真的断开本连接。
    #   依据（实机 Flog）：客户端整个会话只在登录时发过一次 10401（拉英雄列表），
    #   之后服务端推 20008/20078 它都不重绘 —— 唯一可靠的办法是让它重连一次。
    _gm_key = None
    if _GM is not None:
        try:
            def _gm_send(op, gbody):
                # 复用 _send_body：它知道本连接当前的帧形态，也已持发送锁
                _send_body(build_rsp(op, gbody))

            def _gm_close():
                # 只关 socket，实际清理仍由下面的 finally 负责
                try:
                    c.shutdown(socket.SHUT_RDWR)
                except Exception:
                    pass
                try:
                    c.close()
                except Exception:
                    pass

            _gm_key = _GM.CHANNEL.register(
                _gm_send, peer="%s:%d" % (a[0], a[1]), mode_fn=_wire_mode,
                close_fn=_gm_close)
            log("[%d] GM 控制台已接管本连接（可推送 / 可断开）" % GAME_PORT)
        except Exception as _e:  # noqa: BLE001
            _gm_key = None
            log("[%d] GM 连接注册失败: %s" % (GAME_PORT, _e))

    c.settimeout(180)
    # 主动握手：客户端连上后不会先说话（实测 20s 静默后断开），必须由服务端起头。
    #
    # 阶段122 实测：AESDecrypt 被调用 5 次且全部成功（dec=5, decOk=5），
    # 但 OnGameServerMsgReceive 零命中（recv=0）。
    # => 包能解密，但没投递到游戏服处理器。最可能是发送时机太早：
    #    客户端刚 connect 完，读线程/识别状态尚未就绪，包被丢弃。
    # 因此改为「延迟 + 多次重发」，直到客户端响应为止。
    # [补丁164] 客户端会自己先发 Net_Connect_CS(10101)，无需服务端抢跑；
    #           需要主动握手时也必须用游戏服明文帧格式。
    if os.environ.get("WOR_GAME_HANDSHAKE", "0") == "1":
        hs_delay = float(os.environ.get("WOR_GAME_HS_DELAY", "0.6"))
        hs_times = int(os.environ.get("WOR_GAME_HS_TIMES", "6"))
        hs_gap = float(os.environ.get("WOR_GAME_HS_GAP", "1.0"))

        def _handshake():
            time.sleep(hs_delay)
            try:
                hs = build_rsp(10002, build(Cmd_Net_Connect_SC(
                    os.environ.get("WOR_SESSION_KEY", "LOCALKEY"), 6)))
            except Exception as e:
                log("[%d] 握手载荷构造失败: %s" % (GAME_PORT, e))
                return
            for k in range(hs_times):
                try:
                    # [补丁453] 握手走当前形态（缺省仍是 len4 + 明文 SDP）
                    blob = _send_body(hs)
                    log("[%d] -> Net_Connect_SC 握手 %d/%d 明文%dB 帧%dB fmt=%s frame=%s"
                        % (GAME_PORT, k + 1, hs_times, len(hs), len(blob),
                           _wire_mode(), blob[:8].hex(" ")))
                except Exception as e:
                    log("[%d] 握手发送失败: %s" % (GAME_PORT, e))
                    return
                time.sleep(hs_gap)

        threading.Thread(target=_handshake, daemon=True).start()
    try:
        while True:
            try:
                d = c.recv(65536)
            except socket.timeout:
                log("[%d] timeout" % GAME_PORT)
                return
            except OSError as _e:
                # [阶段486] GM 面板的「让客户端重登」是从**另一个线程**
                #   shutdown+close 本 socket 的。此时 recv 会抛 WinError 10038
                #   （"在一个非套接字上进行操作"）。原来只捕 socket.timeout，
                #   于是这条异常直接穿透 game_handle 线程 → 线程带 traceback 死掉，
                #   进程退出时还会被判为 fail-fast（0xC0000409），
                #   连带把 _selftest_integration 的退出码搞得像失败（输出其实是 ALL PASS）。
                #   kick 是**预期路径**，不是异常，静默收尾即可。
                log("[%d] 连接已被本端关闭（%r），正常退出" % (GAME_PORT, _e))
                return
            if not d:
                log("[%d] peer closed (rx_total=%dB)" % (GAME_PORT, _rx_total[0]))
                return
            # [补丁158] 拿到原始字节立刻记录，先于任何解析
            _rx_total[0] += len(d)
            log("[%d] <= raw %dB (累计%dB) head=%s" % (
                GAME_PORT, len(d), _rx_total[0], d[:32].hex(" ")))
            rd.feed(d)
            while True:
                try:
                    enc, fmt = rd.pop_ex()
                except ValueError as e:
                    log("[%d] 帧错误: %s" % (GAME_PORT, e))
                    return
                if enc is None:
                    break
                # Login-format frames are encrypted even when their random IV
                # starts with 0x70. Only a complete game envelope is plaintext.
                plain = None
                _is_plain = fmt != wire.MODE_LOGIN and _peek_op(enc) is not None
                log("[%d] <= 帧 fmt=%s 载荷%dB 首字节=%s 判为%s"
                    % (GAME_PORT, fmt, len(enc),
                       enc[:1].hex() or "--", "明文" if _is_plain else "密文"))
                if _is_plain:
                    plain = enc
                if plain is None:
                    # 密文帧：必须走 frida 桥解密。桥没就绪就等一会儿（对端在等结果，
                    # 丢掉会让客户端 6s 超时），等不到才丢帧。
                    if not br.ready:
                        log("[%d] 密文帧等待加密桥就绪..." % GAME_PORT)
                        br.wait_ready(20)
                    try:
                        plain = br.decrypt(enc)
                    except Exception as e:
                        log("[%d] 解密失败(丢弃该帧, 不断连): %s" % (GAME_PORT, e))
                        continue
                    log("[%d] 解密成功 密文%dB -> 明文%dB head=%s"
                        % (GAME_PORT, len(enc), len(plain), plain[:28].hex(" ")))
                    if plain[:1] != b"\x70":
                        log("[%d] 警告: 解出来首字节 %s 不是 0x70（疑似密钥/格式不符）"
                            % (GAME_PORT, plain[:1].hex() or "--"))
                    if _dump_enc:
                        _dump_enc_frame(enc, _enc_n)
                else:
                    # [补丁162] 完整明文落盘，供字段级解析
                    if len(plog_samples) < 6:
                        plog_samples.append(len(plain))
                        try:
                            _d = os.path.join(_portroot.DOCS, "gameplain")
                            os.makedirs(_d, exist_ok=True)
                            _fn = os.path.join(_d, "cs_%03d_%dB.bin" % (
                                len(plog_samples), len(plain)))
                            with open(_fn, "wb") as _f:
                                _f.write(plain)
                            log("[%d] 已落盘 %s" % (GAME_PORT, _fn))
                        except Exception as _e:
                            log("[%d] 落盘失败: %s" % (GAME_PORT, _e))
                header = _request_header(plain)
                if header is None:
                    log("[%d] 非法请求封装(丢弃该帧, 不断连) 明文%dB"
                        % (GAME_PORT, len(plain)))
                    continue
                _last_fmt[0] = fmt
                msgid, reqseq = header
                log("[%d] <= op=%s seq=%s 明文%dB %s"
                    % (GAME_PORT, msgid, reqseq, len(plain), plain[:24].hex(" ")))

                # [阶段374] ★ 关键时序修正：Push_ServerTime 必须抢在 Role_Init_SC 之前发
                # 依据（阶段372 日志实证）：
                #   NetworkEventCallback 10102 一跑完，各业务模块立刻做
                #   RegisterMonthCrossZero；此时若 m_ServerTimeSync 还是 nil，
                #   remainTime 算成 -55727 -> "reset immediately" 无限递归 ->
                #   error: [ExpeditionData] RegisterMonthCrossZero: over recursion limit
                #   -> 时间相关初始化全部放弃 -> CG 播完黑屏。
                if (msgid == 10101
                        and os.environ.get("WOR_PUSH_SERVERTIME", "1") == "1"):
                    try:
                        _ms = int(time.time() * 1000)
                        _st_body = w_sbeg(0) + w_pos(0, _ms) + w_send(0)
                        _st = build_rsp(20223, _st_body)
                        _stblob = _send_body(_st)
                        log("[%d] -> 抢先推 Push_ServerTime(20223) ms=%d 明文%dB 帧%dB fmt=%s"
                            % (GAME_PORT, _ms, len(_st), len(_stblob), _wire_mode()))
                    except Exception as e:
                        log("[%d] 抢先推 ServerTime 失败: %s" % (GAME_PORT, e))

                # [阶段471] 把请求体也传进去：扩充仓库(10489) 需要读 iGridNum，
                #   引导上报(10103) 需要读 mGuide。
                _cs_payload = b""
                try:
                    _cs_payload = _extract_cs_payload(plain)
                except Exception:
                    _cs_payload = b""

                # [阶段471 ★] 引导进度落库。
                #   客户端每次登录都会发 10103 上报「哪些引导已完成」（实测两条：
                #   key39=空结构、key19={mInfo:[111]}），并期望 10102 的 mGuide
                #   把这份进度发回来。旧版既不存也不回，于是每进一次游戏剧情重播一遍。
                if msgid == 10103 and _guide is not None and _gdata is not None:
                    try:
                        _sent = _guide.parse_bt(_cs_payload)
                        if _sent:
                            _n = _gdata.guide_merge(_sent)
                            _gdata.flush()
                            log("[%d] <= 引导上报 %d 条（新变化 %d）：%s"
                                % (GAME_PORT, len(_sent), _n,
                                   ",".join(str(k) for k in sorted(_sent))))
                    except Exception as e:
                        log("[%d] 引导上报处理失败: %s" % (GAME_PORT, e))

                try:
                    body, label = game_reply(msgid, reqseq, _cs_payload)
                except Exception as _re:
                    # [阶段593] 应答异常 = 客户端收不到这条 SC = 卡在加载条上
                    #   （Role_Init 就是「64%」那一下）。10101 必须给个能用的包。
                    import traceback as _tb
                    log("[%d] !! 处理 op=%d 抛异常（已兜住）: %r"
                        % (GAME_PORT, msgid, _re))
                    _tb.print_exc()
                    if int(msgid) != 10101:
                        raise
                    body, label = _fallback_role_init(seq=reqseq), "Role_Init_FALLBACK(标量兜底)"
                # Some success handlers redraw immediately from the client cache,
                # so their state push must arrive before the matching SC reply.
                #
                # Equipment intensify (21323/21397): proto#8 cp104 compares the
                # cached new level while handling 21324.  A late 20114 therefore
                # takes the failure branch even though storage was updated.
                #
                # Hero level-up (10465): the open detail form redraws while
                # handling 10466.  If 20008 arrives after that redraw, the hero
                # model is replaced but the already-open form keeps showing the
                # old level/attributes until it is reopened.  Pre-pushing both
                # 20008 and the material mirror lets the native success callback
                # render one coherent, current snapshot.
                # Star/skill-up has the same cache timing: 10480/10472 redraws
                # the open form immediately, so 20008 must already be applied.
                # Guild reward callbacks rebuild the panel immediately. Apply
                # claimed-state/removal pushes before broadcasting success.
                # Equipment rewards must be cached before the reward card binds its UID.
                # Tide upgrades/sweeps also redraw on SC; their point balance
                # must already be current when those callbacks run.
                # Artifact growth/refinement and GroupStore success callbacks
                # also read cached inventory immediately, before reopening UI.
                # Artifact craft results bind sold-state from the inventory cache.
                # Push new instances before SC, including when reveal is skipped;
                # the native reveal animation depends on vReward, not cache state.
                _prepushes = None
                _guild_quest_pre = (msgid in (10503, 10513, 10605)
                                   and (handler_ctx().get('union_quest_claimed')
                                        or handler_ctx().get('equip_push')))
                # Stored-hero dismissal rebuilds its grid in the success callback.
                if _HANDLERS is not None and (_guild_quest_pre or msgid in (10303, 10311, 10315, 10323, 10325, 10405, 10407, 10409, 10465,
                                                       10471, 10479, 10481, 10485,
                                                       10497, 10621, 21039, 21323,
                                                       21325, 21327, 21345, 21397,
                                                       21331, 21333, 21337, 21339, 21341, 21347,
                                                       21001, 21003, 21005, 21007, 21009,
                                                       21011, 21041, 21043,
                                                       21951, 21953, 21443, 22001, 22005,
                                                       22007, 22009, 22011, 22019, 22023,
                                                       22025, 22027, 22029, 22033, 22035, 22041,
                                                       22051, 22053, 22055,
                                                       21461, 21463, 21467, 21469, 21471, 21475,
                                                       21485, 21487, 21489,
                                                       22601, 22605, 22615, 22619,
                                                       21801, 21803, 21805, 21811,
                                                       21853, 21859, 21863, 21865, 21867, 21869,
                                                       31003, 31005, 31009, 31011, 31013,
                                                       31310,
                                                       31403, 31405, 31407, 31409)):
                    _hc = handler_ctx()
                    try:
                        _prepushes = _ordered_action_pushes(
                            _HANDLERS.post_push(_hc, msgid), msgid)
                        for _pop, _pbody, _plab in _prepushes:
                            _pblob = _send_body(build_rsp(_pop, _pbody))
                            log("[%d] -> prepush %s %dB" % (GAME_PORT, _plab, len(_pbody)))
                    except Exception as e:
                        log("[%d] prepush fail: %s" % (GAME_PORT, e))

                # [补丁453] 回包形态跟随请求形态：请求 02|len3|密文 -> 回 02|len3|密文；
                #   请求 len4|明文 -> 回 len4|明文。缺省 len4|明文（旧行为）。
                try:
                    _mode = _wire_mode()
                    blob = _send_body(body)
                    log("[%d] -> %s 明文%dB 帧%dB fmt=%s"
                        % (GAME_PORT, label, len(body), len(blob), _mode))
                except Exception as e:
                    log("[%d] 发送失败: %s" % (GAME_PORT, e))
                    return

                # [阶段467 ★] handler 处理完之后的主动推送。
                #   抽卡 -> 推新英雄(20008) + 新 baseId(20119)
                #   结算 -> 推英雄经验(20008) + 掉落(20007) + 关卡星级(20275)
                #   这些推送必须紧跟应答发出：客户端在收到应答后立即刷新面板，
                #   推送晚到会让面板显示旧数据（抽卡后英雄列表不变）。
                if _HANDLERS is not None:
                    _hc = handler_ctx()
                    try:
                        # prepush already consumed this request's event queues.
                        # Running post_push again re-evaluates quests and can
                        # emit the same full status snapshots a second time.
                        _pushes = ([] if _prepushes is not None else
                                   _ordered_action_pushes(
                                       _HANDLERS.post_push(_hc, msgid), msgid))
                        for _pop, _pbody, _plab in _pushes:
                            _pblob = _send_body(build_rsp(_pop, _pbody))
                            log("[%d] -> 推送 %s 明文%dB 帧%dB"
                                % (GAME_PORT, _plab, len(_pbody), len(_pblob)))
                    except Exception as e:
                        log("[%d] 推送失败: %s" % (GAME_PORT, e))
                    # 每次业务交互后落盘（幂等 + 只在脏时写，开销可忽略）
                    if _gdata is not None:
                        try:
                            _gdata.flush()
                        except Exception as e:
                            log("[%d] 落盘失败: %s" % (GAME_PORT, e))
                # [补丁225] 10102 之后主动推 Exchange_SessionKey_SC
                #   客户端拿到 sNewSessionKey 后不再自己发 10007，
                #   改为等服务端主动下发密钥交换结果。
                # [补丁237] 10102 之后主动下发业务首包
                if (msgid == 10101
                        and os.environ.get("WOR_PUSH_BIZ", "1") == "1"):
                    for _bid, _bfn, _bname in (
                            (22402, Cmd_SRPG_GetInit_SC, "SRPG_GetInit_SC"),
                            (30602, Cmd_BigMap_GetInit_SC, "BigMap_GetInit_SC")):
                        try:
                            _bb = build_rsp(_bid, build(_bfn()))
                            _blob = _send_body(_bb)
                            log("[%d] -> 主动推 %s 明文%dB 帧%dB fmt=%s"
                                % (GAME_PORT, _bname, len(_bb), len(_blob), _wire_mode()))
                        except Exception as e:
                            log("[%d] 主动推 %s 失败: %s" % (GAME_PORT, _bname, e))
                # [公会回退修复] 登录握手后主动推一次 21402。
                #   客户端是否重新发 21401 不确定（日志里重登后从没有 21401），
                #   本地缓存会显示旧公会/空公会。这里直接把服务端 meta500.union 推过去，
                #   让 IsHaveUnion 三件（iUnionId/iPostId/#vMembers）一次到位。
                #   只在真有公会时推，新建档/退会状态不发，避免空面板误判。
                if (msgid == 10101
                        and os.environ.get("WOR_PUSH_UNION_INIT", "1") == "1"):
                    try:
                        import union_handlers as _uh
                        _uid = int((_uh.us.union().get("id") or 0))
                        if _uid > 0:
                            _ubody, _ulabel = _uh.h_init({})
                            _ublob = _send_body(build_rsp(21402, _ubody))
                            log("[%d] -> 主动推 %s 明文%dB 帧%dB fmt=%s"
                                % (GAME_PORT, _ulabel, len(_ubody), len(_ublob), _wire_mode()))
                    except Exception as e:
                        log("[%d] 主动推 Union_GetInit(21402) 失败: %s" % (GAME_PORT, e))
                # [阶段434 ★] 主动推 Cmd_Push_StageData(20275)
                #   证据（游戏内实测）：
                #     mtStageData().GetStageEnemysByStageId(1001001) = tbl/0
                #     mtStageData().GetFinishedCondition(1001001)    = tbl/0
                #   说明 m_StageDatas 空 -> 战斗不知道波次与通关条件 ->
                #   ① 布阵界面「剩余可放置英雄」有数字但英雄卡片空白
                #   ② 战斗打完不会结束退出
                if (msgid == 10101
                        and os.environ.get("WOR_PUSH_STAGEDATA", "1") == "1"):
                    try:
                        # [阶段467] 用 handlers 的行，与 10602 应答共用同一份数据：
                        #   第一关常驻 3 星（引导关跳过）、其余关卡带存档星级。
                        #   旧版 stage_push.build_push_stage_data() 是硬编码
                        #   {1001001:3}，玩家通关进度推不进去。
                        if _HANDLERS is not None:
                            _rows = _HANDLERS.stage_rows()
                            _pd = _p2.enc_wrap(20275, {"vStageList": _rows}) \
                                if _p2 is not None else None
                        else:
                            _pd = None
                        if _pd is None:
                            import stage_push as _sp
                            _pd = _sp.wrap(_sp.build_push_stage_data())
                        _pblob = _send_body(build_rsp(20275, _pd))
                        log("[%d] -> 主动推 Push_StageData(20275) 明文%dB 帧%dB fmt=%s"
                            % (GAME_PORT, len(_pd), len(_pblob), _wire_mode()))
                    except Exception as e:
                        log("[%d] 主动推 StageData 失败: %s" % (GAME_PORT, e))
                # [阶段492] 抽卡水晶走 m_SpecialItem 表（客户端 GetItemNumById 的
                #   if-elseif 对 SummonCrystal=8 / LordCrystal=21 / GoldCrystal=23 /
                #   GoldLordCrystal=37 直接 GetSpecialItem(id)，**根本不看背包**），
                #   写它的唯一 op 是 20055 Cmd_Push_SetSpecialItem{iID,iNum}。
                #   ⇒ 只推 20007 背包，召唤界面上那个数字永远是 0（这就是「三池都显示 0」）。
                #   这里在 10102 之后把 INF_SPECIAL 全部推一遍（8/21/22/29/30/31/37）。
                #   不再塞进 10102 的 mSpecialItem(tag42) —— 那个 map 元素类型是推断的，
                #   实测塞进去导致客户端 Role_Init 解析失败断开重连。
                #   [阶段494 更正] 分派链真相（见 _gm/item_channels.py）：
                #     8/22/29/30/31/37 的比较分支汇聚到 GetPaySpecialItem，
                #     读的是 **m_mNegSpecialItem**，生效字段是 lNumCanNeg；
                #     21 才走 GetSpecialItem 读 m_SpecialItem，生效字段是 iNum。
                #     builders.push_special 两个字段填同一个数，两条路都覆盖。
                if (msgid == 10101
                        and os.environ.get("WOR_PUSH_SPECIAL", "1") == "1"
                        and _gdata is not None and _bd is not None):
                    try:
                        _ids = (getattr(_gdata, "inf_special_ids", lambda: [])() or [])
                        _rows = []
                        for _sid in _ids:
                            _sv = int(_gdata.item_count(int(_sid)) or 0)
                            if _sv > 0:
                                _rows.append((int(_sid), _sv))
                        if _rows:
                            for _sop, _sbod in _bd.push_special(_rows):
                                _sblob = _send_body(build_rsp(_sop, _sbod))
                                log("[%d] -> 主动推 Push_SetSpecialItem 明文%dB 帧%dB"
                                    % (GAME_PORT, len(_sbod), len(_sblob)))
                            log("[%d] -> 特殊物品表已推 %s"
                                % (GAME_PORT, dict(_rows)))
                    except Exception as e:
                        log("[%d] 主动推 SpecialItem 失败: %s" % (GAME_PORT, e))
                # [阶段494 ★] 英雄经验药水走 **20135 Cmd_Push_SetHeroExp{iHeroExp}**。
                #   客户端 `GetItemNumById(5)`（CurrencyType.HeroExp）走 `GetExpItem()`
                #   读 `PlayerData.m_ExpItem`，而写 m_ExpItem 的唯一入口就是
                #   `HandlerMessage_Push_SetHeroExp`（PlayerData main/12 -> SetExpItem）。
                #   10102 的 tag76 只在登录那一刻生效；登录后 GM 改药水数量、
                #   或养成扣料，都必须靠这条推送刷新，否则界面数字不动。
                if (msgid == 10101
                        and os.environ.get("WOR_PUSH_HEROEXP", "1") == "1"
                        and _gdata is not None and _bd is not None):
                    try:
                        _hev = int(_gdata.item_count(5) or 0)
                        if _hev > 0:
                            _hbod = _bd.push_hero_exp(_hev)
                            _hblob = _send_body(build_rsp(20135, _hbod))
                            log("[%d] -> 主动推 Push_SetHeroExp(20135) 值=%d 明文%dB 帧%dB"
                                % (GAME_PORT, _hev, len(_hbod), len(_hblob)))
                    except Exception as e:
                        log("[%d] 主动推 HeroExp 失败: %s" % (GAME_PORT, e))
                # [阶段374] ServerTime 已提前到 Role_Init_SC 之前发送（见上）。
                #   这里保留「事后补推一次」的开关，仅供对比测试，默认关闭。
                if (msgid == 10101
                        and os.environ.get("WOR_PUSH_SERVERTIME_LATE", "0") == "1"):
                    # [阶段346] 主动推 Cmd_Push_ServerTime(20223)
                    # 结构：SBeg(0) + Pos(0, iServerTimeMS) + SEnd(0)，int64 毫秒
                    # 依据（游戏内实测）：_SetServerTime(ms, gmtoff) 把 ms 原样存进
                    #   m_ServerTimeSync，GetServerTimeS() 才做 /1000。
                    # 传秒会让 GetServerTimeS 变成 1792336.243（缩小 1000 倍），
                    # 进而让 TimeData.lua:89 的 os.date 抛
                    #   "time result cannot be represented"，
                    # _RoleInit 整段被 pcall 吞掉 —— 这就是业务闸门。
                    try:
                        _ms = int(time.time() * 1000)
                        _st_body = w_sbeg(0) + w_pos(0, _ms) + w_send(0)
                        _st = build_rsp(20223, _st_body)
                        _stblob = _send_body(_st)
                        log("[%d] -> 补推 Push_ServerTime(20223) ms=%d 明文%dB 帧%dB fmt=%s"
                            % (GAME_PORT, _ms, len(_st), len(_stblob), _wire_mode()))
                    except Exception as e:
                        log("[%d] 补推 ServerTime 失败: %s" % (GAME_PORT, e))
                if (msgid == 10101
                        and os.environ.get("WOR_PUSH_EXKEY", "1") == "1"):
                    try:
                        ex = build_rsp(
                            int(os.environ.get("WOR_EXKEY_SC_ID", "10008")),
                            build(Cmd_Net_Exchange_SessionKey_SC(_session_key())))
                        blob2 = _send_body(ex)
                        log("[%d] -> 主动推 Exchange_SessionKey_SC 明文%dB 帧%dB fmt=%s"
                            % (GAME_PORT, len(ex), len(blob2), _wire_mode()))
                    except Exception as e:
                        log("[%d] 主动推密钥交换失败: %s" % (GAME_PORT, e))
    finally:
        # [GM 控制台] 注销本连接，之后的 GM 推送就不会再往这条死连接上写。
        if _GM is not None and _gm_key is not None:
            try:
                _GM.CHANNEL.unregister(_gm_key)
                log("[%d] GM 控制台已释放本连接" % GAME_PORT)
            except Exception:
                pass
        try:
            c.close()
        except Exception:
            pass


def _session_key():
    """会话密钥：32 位小写 hex（可用 WOR_SESSION_KEY 覆盖）。"""
    v = os.environ.get("WOR_SESSION_KEY")
    if v:
        return v
    try:
        import hashlib
        seed = os.environ.get("WOR_SESSION_SEED", "WOR-LOCAL-SESSION")
        return hashlib.md5(seed.encode("utf-8")).hexdigest()
    except Exception:
        return "0123456789abcdef0123456789abcdef"


def _exchange_interval():
    """iExchangeInterval：秒。太小会让客户端立刻再换一次密钥。"""
    try:
        return int(os.environ.get("WOR_EXKEY_INTERVAL", "300"))
    except Exception:
        return 300


def _extract_cs_payload(plain):
    """从请求明文里取出业务负载（RspProto/ReqProto 的 tag 5，类型 Str）。

    [阶段402] 新增。客户端请求外层形如：
        70 00 <op> 01 <seq> 45 <len> <payload> 80
        tag5 是 SdpString，内容才是业务 CS 结构的 SDP 字节。
    用于读 10489 的 iGridNum 这类参数。
    """
    try:
        fs, _ = parse_struct(plain)
        top = fs[0].value if (len(fs) == 1 and fs[0].typ == T_SBEG) else fs
        for f in top:
            if f.tag == 5 and isinstance(f.value, (bytes, bytearray)):
                return bytes(f.value)
    except Exception:
        pass
    return b""


def _fallback_role_init(seq=0):
    """10102 的最低可用形态：**只发标量**，不含任何存档派生的容器。

    [阶段593] 为什么需要它：10101 的应答一旦抛异常，game_handle 的 finally
    会关掉连接，客户端收不到 10102 → 永远停在「正在为您构建泰亚魔幻大陆 64%」。
    客户存档是旧版本时（字段形状变了）最容易走到这里。宁可字段少一点，
    也要让玩家进得去；少掉的那些靠后续业务包/日志再补。
    """
    try:
        import time as _t2
        _now2 = int(_t2.time())
        vals = {
            "iUid": int(os.environ.get("WOR_ROLE_UID", "10001")),
            "sName": os.environ.get("WOR_ROLE_NAME", "Player"),
            "iLevel": 1, "iCoin": 0, "iDiamond": 0, "iEnergy": 120,
            "iExp": 0, "iHeroExp": 0,
            "iFaceId": 1, "iFaceFrameId": 0, "iConfigId": 1, "iRegionId": 1,
            "iGender": 1, "uiAge": 25, "uiBattleNetType": 1,
            "bHasSetRoleName": True, "bNewRole": True,
            "iPublishTime": _now2, "iRoleRegTime": _now2,
            "iLastLoginTime": _now2, "iThisLoginTime": _now2,
            "iEnergyRecoverTime": _now2, "iSetCountryTime": _now2,
            "iNextWatchAdTime": _now2, "iLastClaimTimeRewardTime": _now2,
        }
        _pfb, _ = _ri2_payload(vals, include_empty_structs=False)
        return build_rsp(10102, _ri2_wrap(_pfb, sbeg=0, send=0), seq=seq)
    except Exception as _e:  # noqa: BLE001
        log("[%d] !! 兜底 Role_Init 也失败: %r" % (GAME_PORT, _e))
        return build_rsp(10102, w_sbeg(0) + w_send(0), seq=seq)


def game_reply(op, seq=0, cs_body=b""):
    """游戏服应答表。返回 (明文, 标签)。

    [阶段260] seq = 客户端请求的 Pos(1)，必须原样回填到应答的 Pos(1)。
      客户端把每次发送的序号放进了 SortedSet<cachedMessages>，
      只有收到同序号的应答才会 RemoveCachedMessage 销账；
      否则 CheckCachedMsgTimeout 在 MSG_SEND_TIMEOUT=6s 后判超时，
      关闭 socket 并重连 —— 这就是「每轮恰好 6.000s 断开」的成因。
      RspProto.Pack 的 +0x04（线上 tag 1）就是 iRspCmdSeq。

    [补丁161] 实测编号（阶段160 服务端日志 + 阶段152 客户端入参）：
      10101 = Net_Connect_CS          341B，载 win_usa/deviceId/客户端版本
      10007 = Exchange_SessionKey_CS   11B，极简
      10005 = Net_Idle_CS              心跳
    dump.cs 枚举里 Connect 是 10001，游戏服在线用 10101（+100）；
    Exchange 仍 10007 不变。旧表把 10101 当成 Exchange 是错的。
    """
    if (not isinstance(op, int) or isinstance(op, bool) or not 0 < op < 0xFFFFFFFF
            or not isinstance(seq, int) or isinstance(seq, bool) or not 0 <= seq <= 0xFFFFFFFF):
        raise ValueError('invalid unsigned request opcode or sequence')
    # [补丁166] Net 族 SC 结构体一律 SBeg(7)/SEnd(8)；空结构用 Cmd_Net_Empty_SC
    # [补丁205] 10001 与 10101 是两条不同的消息，不能混答
    if op == 10001:                                   # Net_Connect_CS
        _sc_id = int(os.environ.get("WOR_NET_CONNECT_SC_ID", "10002"))
        return (build_rsp(_sc_id,
                          build(Cmd_Net_Connect_SC(_session_key(), _exchange_interval())),
                          seq=seq),
                "Net_Connect_SC(%d)" % _sc_id)
    if op == 10101:                                   # 游戏服侧握手（Role_Init_CS 编号）
        import equipment_confirm_recovery as _equipment_confirm_recovery
        _equipment_confirm_recovery.begin_client_session()
        # [补丁226] 应答内容三形态可切
        # [阶段271] 新增 D 形态：真实 Cmd_Role_Init_SC（116 字段表关键子集）
        # [阶段330] 新增 V2 形态：权威 spec + 外层 SBeg(0)/SEnd(0)
        #   证据：游戏内 def.pack(def.new()) 输出 "70 80"，
        #   完整对象是 "70 ... 80"。7/8 是从 Bulletin 那套误推广的。
        _m = os.environ.get("WOR_RL102_MODE", "V2")
        if _m == "V2" and _ri2_payload is not None:
            import time as _t
            _now = int(_t.time())               # 秒！客户端 Lua 用秒

            # ★★ [阶段593 ★ 客户端「卡在构建泰亚魔幻大陆 64%」的根治点] ★★
            #   game_handle 的 try/finally 只负责关连接：**10101 的应答抛一次异常，
            #   客户端就永远收不到 10102，加载条死在 64%**（不是超时、不是重连，
            #   就是没有应答）。所以 Role_Init 里每一段「可选组」都必须自己兜住。
            #   客户存档是旧版本、字段形状变了的时候，最容易在这里炸：
            #     实测 profile.medals 若是旧形态 {勋章id: 次数}（int 而不是时间戳数组）
            #     → role_init_fields() 抛 TypeError: 'int' object is not iterable
            #     → 整个 10102 没了 → 64% 卡死。
            def _ri_group(label, fn):
                """构造一段可选字段；炸了只丢这一段，登录继续。"""
                try:
                    fn()
                except Exception as _e:  # noqa: BLE001
                    log("[%d] Role_Init 可选组 %s 构造失败（已跳过，登录继续）: %r"
                        % (GAME_PORT, label, _e))

            def _ri_aligns(body):
                """应答能否被自己的 sdp 完整解析？解不开的包客户端也会卡 64%。"""
                try:
                    from sdp import parse_struct as _ps
                    _f2, _u2 = _ps(body)
                    return _u2 == len(body)
                except Exception:  # noqa: BLE001
                    return False
            # [GM 控制台] 角色名/等级/货币改为**读存档**。
            #   原因：GM 面板「发放金币 / 改等级」改的是存档，而这里原先写死
            #   100000/100000/120 与环境变量 —— 结果「面板里改了，重登又变回去」。
            #   环境变量仍可用（gm_profile 播种时的初值），但一旦设定过就以存档为准。
            _prof = {"name": os.environ.get("WOR_ROLE_NAME", "Player"),
                     "level": int(os.environ.get("WOR_ROLE_LEVEL", "1")),
                     "exp": 0}
            _cur = {"coin": 100000, "diamond": 100000, "energy": 120}
            try:
                if _GM_PROFILE is not None:
                    _p = _GM_PROFILE.profile()
                    _prof = {"name": _p.get("name") or _prof["name"],
                             "level": int(_p.get("level") or _prof["level"])}
                    # 生日只有存档里**真设过**才读。
                    #   判据是月份/日非 0（客户端 HasSetBirthday() 同样看
                    #   SystemData.m_BirthMonth != 0）。旧写法判
                    #   "birth_month" in _prof —— gm_profile.profile() 当时压根
                    #   不返回这个键，条件恒假 ⇒ 客户端永远认为没设过生日，
                    #   每次上线都弹「设置生日」。见 gm_profile.DEFAULTS。
                    if _GM_PROFILE.is_birthday_set(_p):
                        _prof["birth_month"] = int(_p.get("birth_month") or 0)
                        _prof["birth_day"] = int(_p.get("birth_day") or 0)
                    # 头像和头像框
                    if _p.get("face_id") is not None:
                        _prof["face_id"] = int(_p.get("face_id"))
                    if _p.get("face_frame_id") is not None:
                        _prof["face_frame_id"] = int(_p.get("face_frame_id"))
            except Exception as _e:  # noqa: BLE001
                log("[%d] 读取角色档案失败，回落环境变量: %s" % (GAME_PORT, _e))
            try:
                if _gdata is not None:
                    _c = _gdata.currency() or {}
                    for _k in _cur:
                        if _c.get(_k) is not None:
                            _cur[_k] = int(_c[_k])
                    _rp = _gdata.role_progress()
                    _prof["level"] = int(_rp.get("level") or 1)
                    _prof["exp"] = int(_rp.get("exp") or 0)
                    _cur["cmd_exp"] = _prof["exp"]
            except Exception as _e:  # noqa: BLE001
                log("[%d] 读取存档货币失败，用默认值: %s" % (GAME_PORT, _e))
            _vals = {
                "iUid": int(os.environ.get("WOR_ROLE_UID", "10001")),
                "sName": _prof["name"],
                "iLevel": _prof["level"],
                "iCoin": _cur["coin"], "iDiamond": _cur["diamond"],
                "iEnergy": _cur["energy"],
                # [经验 ★] 客户端 PlayerData proto main/55 把这两条分别落到
                #   m_Exp / m_ExpItem：
                #     tag 2  iExp      -> m_Exp       （顶栏指挥官经验）
                #     tag 76 iHeroExp  -> m_ExpItem   （英雄经验药水数量）
                #   原实现两条都不发 -> 顶栏经验恒 0、经验药水数量恒 0。
                #   GM 面板再怎么推 20002，重登一次又归零（这就是「改了重登没了」）。
                #   iExp 取 cmd_exp 与 gm_profile.exp 的最大值：两处都可能被改过，
                #   取大不取小是为了「面板改了就一定看得到」。
                "iExp": max(0, int(_cur.get("cmd_exp") or 0),
                            int(_prof.get("exp") or 0)),
                "iFaceId": int(_prof.get("face_id") or 1),
                "iFaceFrameId": int(_prof.get("face_frame_id") or 0),
                "iConfigId": 1, "iRegionId": 1, "iGender": 1,
                "uiAge": 25, "uiBattleNetType": 1, "bHasSetRoleName": True,
                "iPublishTime": _now, "iRoleRegTime": _now,
                "iLastLoginTime": _now, "iThisLoginTime": _now,
                "iEnergyRecoverTime": _now, "iSetCountryTime": _now,
                "iNextWatchAdTime": _now, "iLastClaimTimeRewardTime": _now,
                "bGPRecommendRedPoint": False,
                "bNeedRealNameAuth": False,
                "bShowInNotice": False,
                "bHasZendeskMessage": False,
                "bHasEvlaMessage": False,
                "bNewRole": False,
            }
            # 设置入口等一次性红点由客户端通过 10229 上传完整 uint64 位图。
            # 登录时必须回放同一个值，否则每次重登都会回到 0 并重新亮红点。
            try:
                if _gdata is not None:
                    _vals["ulCommonFlag"] = max(
                        0, min(int(_gdata.doc().get("common_flag") or 0),
                               (1 << 64) - 1))
            except Exception:  # noqa: BLE001
                _vals["ulCommonFlag"] = 0
            import player_profile as _player_profile
            _ri_group("stAllMedalInfo/sSignatureInfo",
                      lambda: _vals.update(_player_profile.role_init_fields()))
            # 只有存档里**真设过**生日才下发这两条；不设则整段省略，
            #   客户端 SystemData.m_BirthMonth 落默认 0 → HasSetBirthday() false
            #   → 正常弹设置生日。反之若下发 0，客户端会当成「已设成 0 月」。
            if "birth_month" in _prof:
                def _ri_birthday():
                    _vals["iBirthMonth"] = int(_prof["birth_month"])
                    _vals["iBirthDay"] = int(_prof["birth_day"])
                    # 已设置时把修改次数一并回放：10102 的 uiBirthModifyCount 若不发，
                    # 客户端 m_BirthModifyCount 每次重登归 0，「还剩几次修改」跟着重置。
                    _vals["uiBirthModifyCount"] = int(_prof.get("birth_modify_count") or 0)
                    # 客户报「每次上线都要设生日」时，看这一行就够：
                    #   有这行 = 登录包确实带了生日，客户端 HasSetBirthday() 会是 true；
                    #   没有这行 = 存档里生日是 0，客户端必然再弹一次设置。
                    log("[%d] Role_Init 回放生日 %d-%d（修改 %d 次）"
                        % (GAME_PORT, _vals["iBirthMonth"], _vals["iBirthDay"],
                           _vals["uiBirthModifyCount"]))
                _ri_group("birthday", _ri_birthday)
            else:
                log("[%d] Role_Init 未设生日（存档 birth_month=0，客户端会弹设置）"
                    % GAME_PORT)
            try:
                if _gdata is not None:
                    _vals["iHeroExp"] = int(_gdata.item_count(5))   # 英雄经验药水
                    _vals["iAutoFightNum"] = int(_gdata.auto_fight_num())
                    _vals["iAutoFightNumRecoverTime"] = int(_gdata.auto_fight_recover_time())
            except Exception:  # noqa: BLE001
                pass
            # Item 4011 is represented by the client's native RoleBuff list.
            # Both fields use milliseconds: active iff
            # iLastTriggerTime + iCalculateParam > GetServerTimeMS().
            try:
                import shop_sys as _shop_sys
                _until = int(_shop_sys.hero_exp_boost_until() or 0)
                # Use the function-local alias declared above. A later debug-only
                # ``import time`` makes ``time`` local to game_reply(), so using
                # the module name here raises UnboundLocalError before that import.
                _trigger_ms = int(_t.time() * 1000)
                _duration_ms = max(0, _until * 1000 - _trigger_ms)
                if _duration_ms > 0 and _p2 is not None:
                    _vals["vBuffs"] = _p2.enc(10102, {"vBuffs": [{
                        "iBuffId": 1,
                        "iLastTriggerTime": _trigger_ms,
                        "iCalculateParam": _duration_ms,
                    }]})
                    log("[%d] Role_Init 带英雄经验 RoleBuff，剩余 %d 秒"
                        % (GAME_PORT, _duration_ms // 1000))
            except Exception as e:  # noqa: BLE001
                log("[%d] 英雄经验 RoleBuff 构造失败（跳过）: %s" % (GAME_PORT, e))
            _vals["bNewRole"] = _is_new_role()
            # mGuide 曾因非空 CmdGuide 没有独立 SEnd 而在多条记录时吞掉后续
            # pair，导致 64% 解包失败；guide_store 现在按 map value 逐条闭合。
            if os.environ.get("WOR_RI_MGUIDE", "0") == "1" and _guide is not None and _gdata is not None:
                try:
                    _guide.set_rows(_gdata.guide_rows())
                    _gf = _guide.role_init_field()
                    if _gf:
                        _vals["mGuide"] = _gf
                        log("[%d] Role_Init 带 mGuide %dB（%d 条，实验开关）"
                            % (GAME_PORT, len(_gf), len(_gdata.guide_rows())))
                except Exception as e:
                    log("[%d] mGuide 构造失败: %s" % (GAME_PORT, e))
            # 登录剧情观看记录与战斗引导进度是两条独立状态链。客户端通过
            # 10233 增量上报，这里在 Role_Init tag109 回放，保证重登后续接。
            if _gdata is not None:
                try:
                    _cg = list(_gdata.doc().get("login_cg_records") or [])
                    _vals["vLoginCGRecords"] = (
                        w_header(109, T_VEC)
                        + w_varint(len(_cg))
                        + b"".join(w_pos(0, int(x)) for x in _cg)
                    )
                except Exception as e:
                    log("[%d] vLoginCGRecords 构造失败: %s" % (GAME_PORT, e))
            # [阶段479 ★] 召唤/抽卡：stLottery(tag74) / mLotteryRecord(tag95，仅 full 档)。
            #   默认 "empty" = 只发**有 tag 的空结构**。理由（client-flow 的实机 Lua 取证）：
            #     客户端是 `self.m_mLotteryNum = InitData.stLottery.mLotteryNum`
            #     —— 字段整段缺失时 InitData.stLottery 为 nil，索引 nil 抛错，
            #        被上层 pcall 吞掉后召唤系统的初始化整段跳过；
            #     空结构下子字段全读成 nil、赋值 nil 不报错，界面走空态。
            #   为什么空结构是零风险：客户端自己 pack 空容器也**不写任何字节**，
            #     所以 `SBeg(74)+SEnd(0)` 正是客户端会产出的形态，不涉及任何未知元素类型。
            #   WOR_RI_LOTTERY=full 才带全部子字段（6 个容器的元素类型是推断补的，未实机验证）
            #   WOR_RI_LOTTERY=0 整个不发（= 阶段478 行为，出问题就退这一档）
            if _gdata is not None:
                try:
                    import gacha as _gacha
                    _lf = _gacha.role_init_fields()
                    if _lf:
                        _vals.update(_lf)
                        log("[%d] Role_Init 带召唤状态 %s (level=%s)"
                            % (GAME_PORT, {k: len(v) for k, v in _lf.items()},
                               os.environ.get("WOR_RI_LOTTERY", "empty")))
                        # ★ 阶段497b：把「今天免费是否已用」打进日志。
                        #   用户排查时只要看这一行：True = 登录后免费按钮应该变灰。
                        #   没有这行的话，「免费又变无限」只能靠抓 Flog 才看得出来。
                        try:
                            log("[%d] 新手每日免费：池1 今天已用=%s，可免=%s"
                                % (GAME_PORT, _gacha.free_used_today(1),
                                   _gacha.free_available(1)))
                        except Exception:  # noqa: BLE001
                            pass
                except Exception as e:
                    log("[%d] 召唤状态构造失败（跳过，不影响登录）: %s" % (GAME_PORT, e))
            try:
                import subscription as _subscription
                _sf = _subscription.role_init_fields()
                if _sf:
                    _vals.update(_sf)
                    log("[%d] Role_Init 带特权卡订阅 %s"
                        % (GAME_PORT, list(_sf)))
            except Exception as e:  # noqa: BLE001
                log("[%d] 特权卡订阅构造失败（跳过）: %s" % (GAME_PORT, e))
            # [阶段482] 功能开关走**活动 34**（见 func_unlock 模块头），不走 10102。
            #   这里保留一个默认关闭的对照入口（WOR_FUNC_UNLOCK=ri 才发），
            #   因为实测 10102.vFunctionControl 进的是 PlayerData.m_FunctionControlMap，
            #   而解锁判定读的是 mtActivityData —— 两条不同的表。
            try:
                import func_unlock as _func
                _ff = _func.role_init_fields()      # 默认 {}（mode != 'ri'）
                if _ff:
                    _vals.update(_ff)
                    log("[%d] Role_Init 带 vFunctionControl（对照实验，%dB）"
                        % (GAME_PORT, len(list(_ff.values())[0])))
            except Exception as e:
                log("[%d] vFunctionControl 构造失败（跳过）: %s" % (GAME_PORT, e))
            # [阶段493 ★★★ 根因] mSpecialItem(tag42) / mNegSpecialItem(tag112)
            #   这两个 **map 容器** 一旦在 10102 里以「空 map」下发，客户端
            #   Role_Init handler 会用它们**整表覆盖**已有内容 ⇒ 我们随后用
            #   20055 推进去的 8/21/22/37 全被清空，GetItemNumById 恒 0。
            #   实测证据（同一次会话）：
            #     · 只发 20055、10102 不带标签  -> 水晶 999999999 ✓（旧 V2，23 字段）
            #     · 10102 带空 mNegSpecialItem -> 水晶 0 ✗（全字段 st=on）
            #   修法：把两张表按**真实值**编成 raw 段塞进 10102，
            #        既不空覆盖，也让登录首包就带对数量。
            if _gdata is not None:
                try:
                    _ids = getattr(_gdata, "inf_special_ids", lambda: [])() or []
                    _rows = [(int(i), int(_gdata.item_count(int(i)) or 0))
                             for i in _ids]
                    _rows = [(i, n) for i, n in _rows if i > 0 and n > 0]
                    if _rows:
                        # map<int,int>：header(T_MAP) + count + (pos(0,key) pos(0,val))*
                        def _mk(tag):
                            b = bytearray(w_header(tag, T_MAP))
                            b += w_varint(len(_rows))
                            for _i, _n in _rows:
                                b += w_pos(0, _i) + w_pos(0, _n)
                            return bytes(b)
                        _vals["mSpecialItem"] = _mk(42)
                        _vals["mNegSpecialItem"] = _mk(112)
                        log("[%d] Role_Init 带特殊物品表 %s（tag42/112）"
                            % (GAME_PORT, dict(_rows)))
                except Exception as e:  # noqa: BLE001
                    log("[%d] 特殊物品表构造失败: %s" % (GAME_PORT, e))
            # [阶段493 ★★★ 定案] 不发空容器（include_empty_structs=False）。
            #   这是实测跑通的唯一组合：
            #     · 发空容器（st=on，53 字段）-> 水晶对，但 uid/coin 全丢
            #     · 不发空容器（st=off，23 字段）-> uid/coin 对，水晶也对 ✓
            #   原因（两条一起看才通）：
            #     ① 客户端 Role_Init handler 对收到的容器是**整表覆盖**；
            #        空 mSpecialItem(42)/mNegSpecialItem(112) 会把 20055 推的值清空。
            #        不发它们 -> 保留 20055 写入的结果。
            #     ② 全字段包里某些容器让客户端 unpack 走异常分支 -> Role_Init 整段跳过
            #        （现象：GetUid() 报错、GetCoin() 恒 0）。
            #   ⇒ 只发标量关键字段，特殊物品表靠 20055 推。
            #   注意：上面那段「把 tag42/112 塞真实值」在 st=off 时不会生效
            #   （build_payload 见到 include_empty_structs=False 会跳过未显式给的容器），
            #   保留它只是给 WOR_RI2_EMPTYST=1 的对照场景用，不影响默认路径。
            _empty_st = os.environ.get("WOR_RI2_EMPTYST", "0") == "1"
            import camp_skin as _camp_skin
            _ri_group("campSkin", lambda: _vals.update(_camp_skin.role_init_fields()))
            import camp_building as _camp_building
            _ri_group("campBuilding", lambda: _vals.update(_camp_building.role_init_fields()))
            import pantheon as _pantheon
            _ri_group("pantheon", lambda: _vals.update(_pantheon.role_init_fields()))
            import equip_secret as _equip_secret
            _ri_group("equipSecret", lambda: _vals.update(_equip_secret.fields_for_role_init()))

            def _ri_titan():
                import titan_ruins as _titan_ruins
                _vals['iMaxBoss2Damage'] = _titan_ruins.max_boss2_blood()
            _ri_group("titanMaxBoss2", _ri_titan)

            _p, _em = _ri2_payload(_vals, include_empty_structs=_empty_st)
            # [阶段493] 外层边界可切换：默认 0/0（= 客户端 def.pack(def.new()) 的 70 80），
            #   但实测 0/0 + 全字段时客户端 uid 读不到（Role_Init 走异常分支）。
            #   WOR_RI2_FRAME=7/8 切到 FULL 模式一直在用的外框（那边实测能落地）。
            _fr = os.environ.get("WOR_RI2_FRAME", "0/0")
            try:
                _fb, _fe = [int(x) for x in _fr.split("/")]
            except Exception:  # noqa: BLE001
                _fb, _fe = 0, 0
            _ri_body = _ri2_wrap(_p, sbeg=_fb, send=_fe)
            # 最后一道闸：发出去的 10102 必须能被自己的 sdp 完整解析。
            #   不通过就退回「只发标量」（丢掉所有 raw/容器字段）再编一次 ——
            #   宁可少推几个容器，也不能给客户端一个解不开的包（那是 64% 卡死）。
            if not _ri_aligns(_ri_body):
                log("[%d] Role_Init 字节自检不通过（%dB），退回只发标量重编"
                    % (GAME_PORT, len(_ri_body)))
                _scalar = dict((k, v) for k, v in _vals.items()
                               if isinstance(v, (int, float, str, bool)))
                _p, _em = _ri2_payload(_scalar, include_empty_structs=False)
                _ri_body = _ri2_wrap(_p, sbeg=_fb, send=_fe)
            return (build_rsp(10102, _ri_body, seq=seq),
                    "Role_Init_V2(%dB,%d字段,frame=%d/%d,st=%s)"
                    % (len(_p), len(_em), _fb, _fe, "on" if _empty_st else "off"))
        if _m == "FULL" and _ri2_payload is not None:
            # [阶段493 ★★] FULL 模式过去走 role_init_full.build_full，而它是
            #   `for tag, name in enumerate(fs)` —— **把数组下标当 tag**。
            #   role_init_fields.json 只是 116 个名字的数组，真实 tag 有 3 处空档
            #   （54 / 64-65 / 68 缺），所以从 idx=53 起整段错位：
            #       uiBattleNetType 真 tag=118，FULL 发成 113 ✗
            #   后果（本阶段实测）：客户端 Role_Init 落地后
            #       GetUid()=ERR、GetCoin/GetDiamond/GetEnergy 全 0 ——
            #   即「顶栏三货币永远是 0」，而水晶（走 20055）反而正常。
            #   ⇒ 改成与 V2 同一套权威 spec（role_init_spec.json 的 lua_tag）构造，
            #     并带全字段（include_empty_structs=True 让容器段都在）。
            import time as _t
            _now = int(_t.time())
            _prof = {"name": os.environ.get("WOR_ROLE_NAME", "Player"),
                     "level": int(os.environ.get("WOR_ROLE_LEVEL", "1")),
                     "exp": 0,
                     # 0/0 = 未设置（与 gm_profile.DEFAULTS 一致）
                     "birth_month": 0, "birth_day": 0,
                     "birth_modify_count": 0}
            try:
                if _GM_PROFILE is not None:
                    _pp = _GM_PROFILE.profile()
                    _prof = {"name": _pp.get("name") or _prof["name"],
                             "level": int(_pp.get("level") or _prof["level"]),
                             "birth_month": int(_pp.get("birth_month") or 0),
                             "birth_day": int(_pp.get("birth_day") or 0),
                             "birth_modify_count": int(_pp.get("birth_modify_count") or 0)}
            except Exception:  # noqa: BLE001
                pass
            _cur = {"coin": 100000, "diamond": 100000, "energy": 120}
            try:
                if _gdata is not None:
                    _c = _gdata.currency() or {}
                    for _k in _cur:
                        if _c.get(_k) is not None:
                            _cur[_k] = int(_c[_k])
                    _rp = _gdata.role_progress()
                    _prof["level"] = int(_rp.get("level") or 1)
                    _prof["exp"] = int(_rp.get("exp") or 0)
                    _cur["cmd_exp"] = _prof["exp"]
            except Exception:  # noqa: BLE001
                pass
            _vals = {
                "iUid": int(os.environ.get("WOR_ROLE_UID", "10001")),
                "sName": _prof["name"], "iLevel": _prof["level"],
                # 0 = 未设置；role_init_v2.build_payload 对数字 0 不编码，
                # 等价于「这两条不发」，客户端 HasSetBirthday() 才会是 false。
                "iBirthMonth": _prof["birth_month"],
                "iBirthDay": _prof["birth_day"],
                "uiBirthModifyCount": _prof["birth_modify_count"],
                "iCoin": _cur["coin"], "iDiamond": _cur["diamond"],
                "iEnergy": _cur["energy"],
                "iExp": max(0, int(_cur.get("cmd_exp") or 0),
                            int(_prof.get("exp") or 0)),
                "iFaceId": int(_prof.get("face_id") or 1),
                "iFaceFrameId": int(_prof.get("face_frame_id") or 0),
                "iConfigId": 1, "iRegionId": 1, "iGender": 1,
                "uiAge": 25, "uiBattleNetType": 1, "bHasSetRoleName": True,
                "bNewRole": _is_new_role(),
                "iPublishTime": _now, "iRoleRegTime": _now,
                "iLastLoginTime": _now, "iThisLoginTime": _now,
                "iEnergyRecoverTime": _now, "iSetCountryTime": _now,
                "iNextWatchAdTime": _now, "iLastClaimTimeRewardTime": _now,
                "bGPRecommendRedPoint": False,
                "bNeedRealNameAuth": False,
                "bShowInNotice": False,
                "bHasZendeskMessage": False,
                "bHasEvlaMessage": False,
            }
            try:
                if _gdata is not None:
                    _vals["ulCommonFlag"] = max(
                        0, min(int(_gdata.doc().get("common_flag") or 0),
                               (1 << 64) - 1))
            except Exception:  # noqa: BLE001
                _vals["ulCommonFlag"] = 0
            try:
                if _gdata is not None:
                    _vals["iHeroExp"] = int(_gdata.item_count(5))
                    _vals["iAutoFightNum"] = int(_gdata.auto_fight_num())
                    _vals["iAutoFightNumRecoverTime"] = int(_gdata.auto_fight_recover_time())
            except Exception:  # noqa: BLE001
                pass
            # 召唤状态（stLottery / mLotteryRecord）
            if _gdata is not None:
                try:
                    import gacha as _gacha
                    _lf = _gacha.role_init_fields()
                    if _lf:
                        _vals.update(_lf)
                except Exception as e:  # noqa: BLE001
                    log("[%d] FULL 召唤状态构造失败: %s" % (GAME_PORT, e))
            try:
                import subscription as _subscription
                _vals.update(_subscription.role_init_fields())
            except Exception as e:  # noqa: BLE001
                log("[%d] FULL 特权卡订阅构造失败: %s" % (GAME_PORT, e))
            import camp_skin as _camp_skin
            _vals.update(_camp_skin.role_init_fields())
            import camp_building as _camp_building
            _vals.update(_camp_building.role_init_fields())
            import pantheon as _pantheon
            _vals.update(_pantheon.role_init_fields())
            import equip_secret as _equip_secret
            _vals.update(_equip_secret.fields_for_role_init())
            import titan_ruins as _titan_ruins
            _vals['iMaxBoss2Damage'] = _titan_ruins.max_boss2_blood()
            _p, _em = _ri2_payload(_vals, include_empty_structs=True)
            _body_bytes = _ri2_wrap(_p)
            log("[%d] Role_Init FULL 改用权威 spec：%d 字段 %dB"
                % (GAME_PORT, len(_em), len(_p)))
            return (build_rsp(10102, _body_bytes, seq=seq),
                    "Role_Init_FULL2(%dB,%d字段,真tag)" % (len(_p), len(_em)))
        if _m == "D" and _role_init_sc is not None:
            _p = _role_init_sc(
                uid=int(os.environ.get("WOR_ROLE_UID", "10001")),
                name=os.environ.get("WOR_ROLE_NAME", "Player"),
                level=int(os.environ.get("WOR_ROLE_LEVEL", "1")),
                new_role=_is_new_role(),
                server_time_ms=int(time.time() * 1000),
            )
            return (build_rsp(10102, _ri_wrap(7, _p, 8), seq=seq),
                    "Cmd_Role_Init_SC(%dB)" % len(_p))
        if _m == "A":
            return (build_rsp(10102, build(Cmd_Net_Empty_SC()), seq=seq),
                    "10102(empty)")
        if _m == "C":
            # 先 Net_Connect_SC，再 Empty（双发，看会不会被连读）
            body = (build(Cmd_Net_Connect_SC(_session_key(), _exchange_interval())) +
                    build(Cmd_Net_Empty_SC()))
            return (build_rsp(10102, body, seq=seq), "10102(connect+empty)")
        return (build_rsp(10102,
                          build(Cmd_Net_Connect_SC(_session_key(), _exchange_interval())),
                          seq=seq),
                "Net_Connect_SC(10102)")
    if op == 10005:                                   # Net_Idle_CS 心跳
        return (build_rsp(10006, build(Cmd_Net_Empty_SC()), seq=seq), "Net_Idle_SC(empty)")
    if op == 10007:                                   # Exchange_SessionKey_CS
        # [补丁222] 可切换应答 msgid，用于验证 10008 是否被客户端接受
        _eid = int(os.environ.get("WOR_EXKEY_SC_ID", "10008"))
        return (build_rsp(_eid, build(Cmd_Net_Exchange_SessionKey_SC(_session_key())), seq=seq),
                "Exchange_SessionKey_SC(%d)" % _eid)
    if op == 10013:                                   # Net_EchoNew_CS
        stamp = 0
        try:
            fields, _ = parse_struct(cs_body)
            top = fields[0].value if len(fields) == 1 and fields[0].typ == T_SBEG else fields
            stamp = next(int(field.value) for field in top if field.tag == 0)
        except (ValueError, TypeError, StopIteration, IndexError):
            pass
        return build_rsp(10014, build(Cmd_Net_EchoNew_SC(stamp)), seq=seq), "Net_EchoNew_SC"
    if op == 10403:
        # [阶段426] 编辑队伍 Cmd_Hero_EditTeam_CS。
        #   客户端点「开始任务」前发这个，把队伍英雄告诉服务端。
        #   之前没处理 -> 队伍丢失 -> 10603 vFightHeros=0 -> 战斗无角色。
        #
        # [阶段473 ★ 修复「编队 4 个、战斗只有 2 个」]
        #   这段是**提前 return** 的，所以 handlers.h_hero_edit_team 根本不会跑；
        #   而它只写了内存里的 team_store，没写存档的 gamedata.team()。
        #   10603 的 h_stage_start 读的是 gamedata.team() —— 于是永远拿到
        #   播种时那份 2 人队伍（[[100001,1,0],[100002,1,0]]），
        #   跟界面上编好的 4 个毫无关系。
        #   修法：这里同时写 gamedata 并 flush，让「存档的队伍」= 「客户端刚编的队伍」。
        try:
            import team_store as _ts
            _tid, _heroes = _ts.parse_edit_team(cs_body or b"")
            if _tid is not None:
                _ts.set_team(_tid, _heroes)
                if _gdata is not None:
                    _gdata.set_team(_tid, _heroes)
                    _gdata.flush()
                log("[%d] 保存队伍 team=%s heroes=%s（%d 人）"
                    % (GAME_PORT, _tid, [h[0] for h in _heroes], len(_heroes)))
        except Exception as _e:
            log("[%d] 解析编辑队伍失败: %s" % (GAME_PORT, _e))
        # 回空 SC（mErrorCode 空结构即成功）
        return (build_rsp(10404, w_sbeg(0) + w_send(0), seq=seq, rspcode=0),
                "Hero_EditTeam_SC")
    if op == 10603:
        # [阶段415] 真正进入战斗。
        # 请求体（tag5 业务负载）里含 iStageId(tag0)/iTeamId(tag1)/vFightHeros(tag2)。
        # 之前用非 0 rspCode 拒绝，或回空 SC，都会让客户端崩溃/卡死。
        # 现在解析请求，构造完整 10604（含 stInfo 战斗数据）。
        #
        # [阶段467 ★] handlers 可用时整条交给 handlers.h_stage_start：
        #   它从**存档**取队伍 + 真实属性矩阵算 mAttr，
        #   旧分支只能从请求体/team_store 拿 heroId 再猜属性，
        #   实机日志里 `heroes=0` 就是这个原因（客户端本次没发 10403）。
        #   WOR_DENY_CHALLENGE 仍优先，保留给排障用。
        _deny = int(os.environ.get("WOR_DENY_CHALLENGE", "0"))
        if _deny:
            return (build_rsp(10604, w_sbeg(0) + w_send(0), seq=seq, rspcode=_deny),
                    "StartChallenge_DENY(rsp=%d)" % _deny)
        if _HANDLERS is not None:
            _body, _label = _HANDLERS.dispatch(10603, seq, cs_body or b"",
                                               handler_ctx())
            if _body is not None:
                _guild_code = int(handler_ctx().pop("response_code", 0))
                return (build_rsp(10604, _body, seq=seq, rspcode=_guild_code), _label)
        _stage_id = 0
        _team_id = 0
        _heroes = []
        try:
            _fs, _ = parse_struct(cs_body or b"")
            _top = _fs[0].value if (len(_fs) == 1 and _fs[0].typ == T_SBEG) else _fs
            for _f in _top:
                if _f.tag == 0 and _f.typ == 0:
                    _stage_id = _f.value
                elif _f.tag == 1 and _f.typ == 0:
                    _team_id = _f.value
                elif _f.tag == 2 and _f.typ == T_VEC:
                    # vFightHeros: 元素是 SBeg(0) 包一层的 hero
                    _cnt, _sub = _f.value
                    for _el in _sub:
                        if _el.typ == T_SBEG:
                            _hid = _bid = 0
                            for _g in _el.value:
                                if _g.tag == 1 and _g.typ == 0:
                                    _hid = _g.value
                                elif _g.tag == 2 and _g.typ == 0:
                                    _bid = _g.value
                            if _hid and _bid:
                                _heroes.append((_hid, _bid, {}))
        except Exception as _e:
            log("[%d] 解析 10603 失败: %s" % (GAME_PORT, _e))
        log("[%d] StartChallenge stageId=%s teamId=%s heroes=%d 请求体=%s"
            % (GAME_PORT, _stage_id, _team_id, len(_heroes), (cs_body or b"").hex(" ")))
        try:
            import battle_build as _bb
            import team_store as _ts
            _role_uid = int(os.environ.get("WOR_ROLE_UID", "10001"))
            # [阶段426] 队伍英雄优先从 team_store 取（10403 保存的），
            # 若没有再用请求体里的（兜底）。
            if not _heroes:
                _tid2, _stored = _ts.get_team()
                _heroes = [(h, 0, {}) for (h, _sq, _lp) in _stored]
                log("[%d] 使用保存的队伍 heroIds=%s"
                    % (GAME_PORT, [h[0] for h in _heroes]))
            # [阶段460 ★] 第三层兜底：team_store 也为空（客户端本次没发 10403，
            #   因为队伍已在本地），直接用 10402 下发的英雄列表。
            if not _heroes:
                try:
                    import hero_build as _hb2
                    _tsz = int(os.environ.get("WOR_TEAM_SIZE", "2"))
                    _def = _hb2.DEFAULT_BASE_IDS[:_tsz]
                    _heroes = [(100001 + i, bid, {"iLevel": 1,
                                                  "iStarLevel": _hb2.min_star(bid)})
                               for i, bid in enumerate(_def)]
                    log("[%d] 队伍为空，回退 10402 默认阵容 heroIds=%s"
                        % (GAME_PORT, [h[0] for h in _heroes]))
                except Exception as _e3:
                    log("[%d] 兜底阵容失败: %s" % (GAME_PORT, _e3))
            # [战斗养成一致性] handlers 不可用时也必须从存档补齐真实战斗数据。
            # 旧兜底只保留 heroId/baseId，battle_build 因而按 1级/1星/1级技能
            # 构造，等级、升星、升华、觉醒和技能升级都会在实战中静默失效。
            if _gdata is not None and _heroes:
                try:
                    _fight_rows = _gdata.hero_fights([int(h[0]) for h in _heroes])
                    _fight_by_id = {int(f["iHeroId"]): f for f in _fight_rows}
                    _hydrated = []
                    for _hid, _bid, _kw in _heroes:
                        _fight = _fight_by_id.get(int(_hid))
                        if not _fight:
                            _hydrated.append((_hid, _bid, _kw))
                            continue
                        _fight = dict(_fight)
                        _fight.pop("iHeroId", None)
                        _real_bid = int(_fight.pop("iBaseId", 0) or _bid)
                        _hydrated.append((int(_hid), _real_bid, _fight))
                    _heroes = _hydrated
                    log("[%d] 战斗兜底已补真实养成 hero=%s"
                        % (GAME_PORT, [
                            "%s:Lv%s/S%s/A%s" % (
                                h[0], h[2].get("iLevel", 1),
                                h[2].get("iStarLevel", 1),
                                h[2].get("iAwakeningFlag", 0))
                            for h in _heroes]))
                except Exception as _e4:
                    log("[%d] 战斗兜底补真实养成失败: %s" % (GAME_PORT, _e4))
            _body = _bb.wrap(_bb.build_start_challenge(
                _stage_id or 1001001, _role_uid, _heroes))
            # [阶段434 ★] 同时在 10604 应答里附带 Push_StageData 的结构说明：
            #   证据（游戏内实测）：
            #     GetStageEnemysByStageId(1001001) = tbl/0
            #     GetFinishedCondition(1001001)    = tbl/0
            #   说明 m_StageDatas 没有数据 -> 战斗不知道波次与通关条件 ->
            #   界面「剩余可放置英雄」有数字但卡片空白、战斗结束不退出。
            #   这里先用 build_rsp 只回 10604；Push_StageData 由外层按需另发。
            return (build_rsp(10604, _body, seq=seq, rspcode=0),
                    "StartChallenge_SC(%dB,stage=%s,heroes=%d)"
                    % (len(_body), _stage_id, len(_heroes)))
        except Exception as _e:
            log("[%d] 构造战斗响应失败: %s" % (GAME_PORT, _e))
            return (build_rsp(10604, w_sbeg(0) + w_send(0), seq=seq, rspcode=0),
                    "StartChallenge_EMPTY(fallback)")
    if op == 10605:
        # [阶段467 ★] 结算改由 handlers.h_stage_finish 统一处理。
        #   旧分支（阶段423 的 finish_build）在这里**先把请求吃掉**，
        #   导致 handlers 的结算逻辑（写星级 / 发经验 / 首3星奖 / 三条推送）
        #   永远执行不到 —— 实机日志证据：
        #       FinishChallenge stageId=1001002 score=2
        #       -> FinishChallenge_SC(21B,stage=1001002)   ← 旧 finish_build
        #   现在直接交给 handlers，这里只保留一个兜底（handlers 不可用时）。
        if _HANDLERS is None:
            _stage_id = 0
            _score = 0
            try:
                _fs, _ = parse_struct(cs_body or b"")
                _top = _fs[0].value if (len(_fs) == 1 and _fs[0].typ == T_SBEG) else _fs
                # 业务负载 stCS 在 tag1（Struct），里面 iStageId=tag0 / iScore=tag1
                for _f in _top:
                    if _f.tag == 1 and _f.typ == T_SBEG:
                        for _g in _f.value:
                            if _g.tag == 0 and _g.typ == 0:
                                _stage_id = _g.value
                            elif _g.tag == 1 and _g.typ == 0:
                                _score = _g.value
            except Exception as _e:
                log("[%d] 解析 10605 失败: %s" % (GAME_PORT, _e))
            log("[%d] FinishChallenge(兜底) stageId=%s score=%s"
                % (GAME_PORT, _stage_id, _score))
            try:
                import finish_build as _fb
                # [阶段477 ★ 修复「失败也算胜利」]
                #   `_score or 3` 把失败(0)当成「客户端没给分」→ 按三星通关回包。
                #   主链路（handlers.h_stage_finish）已改成 0=失败，
                #   这条兜底分支必须同语义，否则 handlers 一挂就退回老 bug。
                if _score <= 0:
                    _body = _fb.wrap(_fb.build_finish_challenge(
                        _stage_id or 1001001, 0, bFirst3Star=False,
                        iKillEnemyNum=0, uiPassWave=0, iChapterTotalScore=0))
                    return (build_rsp(10606, _body, seq=seq, rspcode=0),
                            "FinishChallenge_SC(兜底失败,stage=%s)" % _stage_id)
                _score = max(1, min(3, _score))
                _body = _fb.wrap(_fb.build_finish_challenge(
                    _stage_id or 1001001, _score))
                return (build_rsp(10606, _body, seq=seq, rspcode=0),
                        "FinishChallenge_SC(兜底,%dB,stage=%s)"
                        % (len(_body), _stage_id))
            except Exception as _e:
                log("[%d] 构造结算响应失败: %s" % (GAME_PORT, _e))
                return (build_rsp(10606, w_sbeg(0) + w_send(0), seq=seq, rspcode=0),
                        "FinishChallenge_SC(兜底fallback)")
    if op == 10631:
        # [阶段435] 战斗加载失败上报 Cmd_Stage_LoadFailed_CS { iStageId }
        #   这是客户端的「正规退出战斗」通道。
        #   当战斗卡住（英雄卡片不显示 / 无法结束）时，
        #   客户端会发这个请求，服务端回 10632（空 SC）后客户端退回主城。
        return (build_rsp(10632, w_sbeg(0) + w_send(0), seq=seq, rspcode=0),
                "Stage_LoadFailed_SC")
    if op == 10489:
        # [阶段402] 英雄仓库扩充 Cmd_Hero_EnlargeBag_CS { iGridNum: tag0 }
        #   客户端点「扩充」-> 发 10489 -> 期待 10490 带回 iHeroBagCapacity。
        #   之前没处理，客户端拿不到新容量，UI 永远显示旧值（点扩充没反应）。
        #
        # [阶段467] handlers 可用时交给它 —— 它会把新容量写进存档，
        #   否则重启后又变回 200，玩家白花资源。
        if _HANDLERS is not None:
            _hb_body, _hb_label = _HANDLERS.dispatch(
                10489, seq, cs_body or b"", handler_ctx())
            if _hb_body is not None:
                return (build_rsp(10490, _hb_body, seq=seq), _hb_label)
        _n = 0
        try:
            _fs, _ = parse_struct(cs_body or b"")
            for _f in _fs:
                if _f.tag == 0 and _f.typ == 0:
                    _n = _f.value
                    break
        except Exception:
            _n = 0
        if not _n:
            _n = int(os.environ.get("WOR_HERO_BAG_STEP", "10"))
        try:
            import hero_bag as _hb
            _new, _old = _hb.enlarge(_n)
            _body = _hb.build_enlarge_sc(_new)
            log("[%d] 英雄仓库扩充 %d -> %d (iGridNum=%d)"
                % (GAME_PORT, _old, _new, _n))
            return (build_rsp(10490, _body, seq=seq),
                    "Hero_EnlargeBag_SC(%d)" % _new)
        except Exception as _e:
            log("[%d] 扩充处理失败: %s" % (GAME_PORT, _e))
            return (build_rsp(10490, w_sbeg(0) + w_send(0), seq=seq),
                    "Hero_EnlargeBag_SC(fallback)")
    if op in (10003, 10011, 10015, 10009):            # 断开/推送/过期
        return (build_rsp((op or 0) + 1, build(Cmd_Net_Empty_SC()), seq=seq),
                "acks(%s)" % op)

    # [阶段467 ★] 业务 op 先走 handlers（抽卡/邮件/任务/装备/商店/结算…）。
    #   这些 handler 全部用 proto2 的权威 tag 表构造，容器元素能填实。
    #   返回 None 表示本模块不认这个 op，继续往下走通用应答。
    _ctx = _CTX_CURRENT.c if getattr(_CTX_CURRENT, "c", None) is not None else {}

    # 调试日志：记录所有收到的 op code
    try:
        import time
        with open(os.path.join(_portroot.DOCS, "op_debug.log"), "a", encoding="utf-8") as logf:
            logf.write("%s op=%d seq=%d body_len=%d\n" % (time.strftime("%H:%M:%S"), op, seq, len(cs_body or b"")))
    except Exception:
        pass

    if _HANDLERS is not None:
        _body, _label = _HANDLERS.dispatch(op, seq, cs_body or b"", _ctx)
        if _body is not None:
            # BlackMarket_BuyItem is the one reversed CS/SC pair in this
            # protocol family: CS=21510, SC=21509.  Sending it as the generic
            # op+1 (21511) dispatches the payload to the preset-list handler,
            # so the purchase succeeds server-side but the active shelf never
            # marks the item sold out.
            _rsp_op = 21509 if op == 21510 else op + 1
            _response_code = int(_ctx.pop("response_code", 0) or _ctx.pop("profile_rspcode", 0))
            return (build_rsp(_rsp_op, _body, seq=seq, rspcode=_response_code), _label)

    # 未知 op：一律按「请求 id + 1」回对应 SC（阶段336 通用规则）
    #   实测空对象 pack 就是 `70 80`，客户端 def.new() 会补默认值，
    #   因此任何新业务 op 都能被正确应答，不再落到 generic 兜底。
    #   [阶段467] 优先用 proto2（2933 个定义，含容器元素），
    #   它比 sc_build 的 35+6 个手工 spec 覆盖广得多。
    if _p2 is not None:
        _sp = _p2.sc_spec(op + 1)
        if _sp is not None:
            _body = _p2.enc_wrap(op + 1, {})
            return (build_rsp(op + 1, _body, seq=seq),
                    "%s(%d,%dB)" % (_sp["name"], op + 1, len(_body)))
    if _sc_build is not None:
        _body, _scid, _sp = _sc_build.reply_body(op)
        _nm = _sp["name"] if _sp else "auto_SC"
        return (build_rsp(_scid, _body, seq=seq),
                "%s(%d,%dB)" % (_nm, _scid, len(_body)))
    return (build_rsp(10102 if op > 10100 else (op or 0) + 1,
                      build(Cmd_Net_Empty_SC()), seq=seq),
            "generic_SC(%s)" % op)


def report_handle(c, a):
    log("[4015] CONN from %s:%d" % (a[0], a[1]))
    c.settimeout(90)
    n = 0
    try:
        while True:
            try:
                d = c.recv(65536)
            except socket.timeout:
                log("[4015] timeout after %dB" % n)
                return
            if not d:
                log("[4015] closed after %dB" % n)
                return
            n += len(d)
            log("[4015] <= %dB head=%s" % (len(d), d[:16].hex(" ")))
    finally:
        try:
            c.close()
        except Exception:
            pass


def serve(port, handler, br=None):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("127.0.0.1", port))
    s.listen(32)
    log("LISTEN %d" % port)
    while True:
        c, a = s.accept()
        args = (c, a, br) if br else (c, a)
        threading.Thread(target=handler, args=args, daemon=True).start()


def launch_pid(dev):
    """启动客户端并返回 pid。

    spawn 与 attach 的差别是决定性的（实测）：
      spawn : 进程被挂起注入后，**不会创建任何窗口**（枚举顶层窗口数 = 0），
              UI 消息循环不运行，GetBulletin_SC / CheckUpgrade_SC 这类异步回调
              永远得不到派发，只能看到 Auth_SC 被处理。
      attach: 正常启动（窗口标题 = "Watcher of Realms"），UI 循环正常运行，
              所有异步响应可正常派发。

    因此默认用 attach：先正常拉起进程，再注入加密桥。
    """
    mode = os.environ.get("WOR_SPAWN_MODE", "attach")
    if os.environ.get("WOR_REUSE_CLIENT", "0") == "1":
        exe_name = os.path.basename(EXE).lower()
        running = [p for p in dev.enumerate_processes()
                   if (p.name or "").lower() == exe_name]
        if running:
            pid = running[-1].pid
            log("热重启：复用现有客户端 pid = %d" % pid)
            return pid, False
        log("热重启：未找到现有客户端，回退为正常启动")
    if mode == "spawn":
        pid = dev.spawn([EXE], cwd=CWD)
        log("spawn %s -> pid = %d（已挂起，无窗口）" % (os.path.basename(EXE), pid))
        return pid, True

    import subprocess
    # [阶段382] 清掉进程级代理环境变量。
    # 依据：系统代理 ProxyEnable=1 / ProxyServer=127.0.0.1:7897（Clash Verge），
    # hades 资源下载器走该代理后 DownloadSetting 连续失败：
    #   x-net-info.remoteaddr = 127.0.0.1:7897
    #   DownloadSetting, request failed, err = -1
    # 结果主城场景/UI 图集拿不到 -> CG 播完黑屏。
    _env = dict(os.environ)
    if os.environ.get("WOR_NO_PROXY", "1") == "1":
        for _k in ("http_proxy", "https_proxy", "all_proxy",
                   "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY",
                   "ftp_proxy", "FTP_PROXY"):
            _env.pop(_k, None)
        _env["no_proxy"] = "*"
        _env["NO_PROXY"] = "*"
    exe_name = os.path.basename(EXE).lower()
    before = {p.pid for p in dev.enumerate_processes()
              if (p.name or "").lower() == exe_name}
    proc = subprocess.Popen([EXE], cwd=CWD, env=_env)
    pid = proc.pid
    wait = float(os.environ.get("WOR_ATTACH_DELAY", "4.0"))
    log("正常启动 %s -> pid = %d，最多 %.1fs 内识别真实游戏进程" %
        (os.path.basename(EXE), pid, wait))

    # 某些机器会先启动一个短生命周期的同名外层进程，再由它拉起真正带
    # Unity 窗口的游戏进程。若仍附加外层进程，加密桥永远不会就绪，外层
    # 退出后服务端也会误判游戏已关闭。轮询本次新出现的同名进程并跟随后继
    # PID；登录首包在桥就绪前会由 login_handle 缓冲，因此这里可以安全等待。
    deadline = time.time() + max(1.2, wait)
    target_pid = pid
    while time.time() < deadline:
        current = [p.pid for p in dev.enumerate_processes()
                   if (p.name or "").lower() == exe_name and p.pid not in before]
        successors = [p for p in current if p != pid]
        if successors:
            target_pid = successors[-1]
            log("检测到真实游戏进程切换: %d -> %d" % (pid, target_pid))
            break
        time.sleep(0.1)
    if target_pid == pid:
        log("未发生进程切换，继续附加 pid = %d" % pid)
    return target_pid, False


def emit10(it):
    """阶段10 探针事件 -> 单行日志。

    st 事件（状态位快照）只在变化时打印一次，否则 100ms 一条会淹掉真正的信号。
    """
    k = it.get("k")
    t = it.get("t", 0)
    if k == "st":
        sig = (it.get("ret"), it.get("auth"), it.get("zone"), it.get("up"))
        global _LAST_ST
        if _LAST_ST == sig:
            return
        _LAST_ST = sig
        log("    [p10] %7dms ST ret=%s auth=%s zone=%s up=%s m_LoginTime=%.2f"
            % (t, sig[0], sig[1], sig[2], sig[3], it.get("t_ms") or 0))
        return
    if k in ("recv", "wsarecv"):
        log("    [p10] %7dms NET %s port=%s n=%s rc=%s async=%s port_hint=%s"
            % (t, k, it.get("port"), it.get("n"), it.get("rc"),
               it.get("async"), it.get("hex")))
        return
    if k in ("connect", "connect-ret", "send", "wsasend", "recv-none"):
        log("    [p10] %7dms NET %s %s" % (t, k, json.dumps(
            {x: it[x] for x in it if x not in ("k", "t")}, ensure_ascii=False)))
        return
    log("    [p10] %7dms %s" % (t, json.dumps(
        {x: it[x] for x in it if x not in ("k", "t")}, ensure_ascii=False)))


def emit12(it):
    """阶段12 事件 -> 单行日志。堆损坏的调用栈单独铺开打印。"""
    k = it.get("k")
    t = it.get("t", 0)
    if k == "HEAP_CORRUPT":
        log("    [p12] %7dms *** HEAP_CORRUPT %s addr=%s" % (t, it.get("code"), it.get("addr")))
        for i, f in enumerate(it.get("frames") or []):
            log("    [p12]        #%-2d %-24s +%s %s"
                % (i, f.get("m"), f.get("o"), ("rva=0x" + f["rva"]) if f.get("rva") else ""))
        return
    log("    [p12] %7dms %s" % (t, json.dumps(
        {x: it[x] for x in it if x not in ("k", "t")}, ensure_ascii=False)))


def emit13(it):
    """阶段13：枚举/IsInst 事件。dump 多行折叠成一行，避免刷屏。"""
    k = it.get("k")
    t = it.get("t", 0)
    if k == "enum":
        d = (it.get("dump") or "").replace("\n", " | ")
        log("    [p13] %7dms ENUM el=%s %s" % (t, it.get("el"), d[:220]))
        return
    if k == "isinst":
        log("    [p13] %7dms ISINST #%s obj=%s typ=%s onull=%s tnull=%s %s"
            % (t, it.get("n"), it.get("obj"), it.get("typ"),
               it.get("onull"), it.get("tnull"), it.get("info")))
        return
    log("    [p13] %7dms %s" % (t, json.dumps(
        {x: it[x] for x in it if x not in ("k", "t")}, ensure_ascii=False)))


def emit17(it):
    """阶段17：发包事件。"""
    k = it.get("k")
    t = it.get("t", 0)
    if k == "send":
        log("    [p17] %7dms SEND msgid=%s ra=%s n=%s %s"
            % (t, it.get("msgid"), it.get("ra"), it.get("n"),
               " | ".join(it.get("frames") or [])))
        return
    log("    [p17] %7dms %s" % (t, json.dumps(
        {x: it[x] for x in it if x not in ("k", "t")}, ensure_ascii=False)))


def main():
    global armed54, armed55
    armed54 = False
    armed55 = False
    open(LOG, "w").close()

    # [★ 启动闸门] 先把「客户端会不会连本机」这件事验一遍。
    #   2026-10-20 事故：hosts 里 13 条 WOR 域名全被注释（17:07:51），注册表
    #   Last_Login_Success_IP 还停在官方 54.176.187.52 ⇒ 客户端连公网、官方回
    #   「地区不支持」，而本机 4000/4015/4106 全部 LISTEN、日志里一条业务 op 都没有。
    #   看着像「服务端起不来」，实际是「路断了」。修好的 hosts 只动 WOR 自己的行。
    #   WOR_NETFIX=0 可跳过（不推荐：跳过就等于允许连官方）。
    if os.environ.get("WOR_NETFIX", "1") == "1":
        try:
            import netfix
            netfix.ensure()
        except Exception as _e:  # noqa: BLE001
            log("[netfix] !! 网络重定向未通过：%r" % (_e,))
            log("[netfix] !! 客户端很可能连官方服务器（表现为「地区不提供服务」）")
            log("[netfix] !! 修法：python %s\\netfix.py --apply"
                % os.path.dirname(os.path.abspath(__file__)))
    else:
        log("[netfix] 已按 WOR_NETFIX=0 跳过")

    dev = frida.get_local_device()

    # 端口必须先于客户端启动：attach 模式没有「挂起」窗口期，
    # 客户端会在 Unity 初始化后立刻连 4000，晚起监听会让首包落到连接失败分支
    # （实测表现为客户端自己生成 rspCode=-22 的 Auth 失败响应）。
    br = Bridge()
    # 4015 是数据上报端口，客户端会持续高频写入。实测它会与登录线程抢锁/抢时隙，
    # 影响登录流程的可复现性，因此允许用 WOR_REPORT=0 关掉做干净对照。
    if os.environ.get("WOR_REPORT", "1") == "1":
        threading.Thread(target=serve, args=(4015, report_handle), daemon=True).start()
        time.sleep(0.15)
    else:
        log("[4015] 已按 WOR_REPORT=0 关闭上报端口")
    threading.Thread(target=serve, args=(4000, login_handle, br), daemon=True).start()
    time.sleep(0.15)
    game_port = GAME_PORT
    threading.Thread(target=serve, args=(game_port, game_handle, br), daemon=True).start()
    time.sleep(0.15)
    # 战斗代理服（9110）：netstat 实测客户端连上 4106 后会向 127.0.0.1:9110
    # 持续 SYN_SENT。vBattleProxy 为空时它仍按内置默认端口去连。
    # 这里一并监听，让该连接能建立，避免流程卡在代理连接上。
    battle_port = int(os.environ.get("WOR_BATTLE_PORT", "9110"))
    if os.environ.get("WOR_BATTLE_LISTEN", "1") == "1" and battle_port != game_port:
        threading.Thread(target=serve, args=(battle_port, battle_handle, br),
                         daemon=True).start()
        time.sleep(0.15)

    # [GM 控制台] 起本地 HTTP 面板（默认 127.0.0.1:4700）。
    #   为什么放在这里：端口已监听、玩家数据已 init，面板一起来就能用；
    #   而它注册的「推送通道」要等客户端连上 4106 才真正有连接可推
    #   （game_handle 建立连接时会自己 channel.register）。
    #   WOR_GM=0 可整块关掉，做纯净对照时用。
    if _GM is not None and os.environ.get("WOR_GM", "1") == "1":
        try:
            _port = _GM.start(port=int(os.environ.get("WOR_GM_PORT", "4700")))
            log("[GM] 控制台已启动 http://127.0.0.1:%s/" % _port)
        except Exception as _e:  # noqa: BLE001
            log("[GM] 控制台启动失败（不影响服务端）: %s" % _e)
    elif _GM is None:
        log("[GM] 控制台模块未加载，面板不可用")
    else:
        log("[GM] 已按 WOR_GM=0 关闭控制台")

    import daily_resource_mail
    daily_resource_mail.start(_GM.CHANNEL.push if _GM is not None else None)

    pid, suspended = launch_pid(dev)

    # 慢机器上 Unity 进程刚起来时 Frida agent 还没就绪，直接 attach 会被拒。
    # 进程还活着就重试，避免 ProcessNotRespondingError 让整个登录流程失败。
    for _attempt in range(20):
        try:
            session = dev.attach(pid, persist_timeout=300)
            break
        except Exception:
            # 不要用 dev.enumerate_processes()：失败的 attach 会关掉设备连接，
            # 再枚举就抛 TransportError。用 OS 层判断进程是否还活着。
            import ctypes
            _h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
            _alive = bool(_h)
            if _h:
                ctypes.windll.kernel32.CloseHandle(_h)
            if not _alive or _attempt == 19:
                raise
            time.sleep(.5)

    # 把加密桥与 Unpack 诊断 hook 合并注入：登录包一发出就要能抓到解析过程
    rpc_src = open(JS, encoding="utf-8").read()
    here = os.path.dirname(os.path.abspath(__file__))
    hook_src = open(os.path.join(here, "hook_rsp2.js"), encoding="utf-8").read()
    # WOR_MINIMAL=1：只注入加密桥，不加载任何诊断 hook。
    # 诊断 hook 会 Hook RspProto.Unpack / MessageHandler / WSARecv，
    # 这些都会改变客户端线程时序，需保留一个纯净对照组。
    if os.environ.get("WOR_MINIMAL") == "1":
        hook_src = ""
    extra = ""
    if os.environ.get("WOR_HOOK_BULLETIN") == "1":
        extra = "\n;\n" + open(os.path.join(here, "hook_bulletin.js"),
                               encoding="utf-8").read()
    if os.environ.get("WOR_HOOK_STACKS") == "1":
        extra += "\n;\n" + open(os.path.join(here, "hook_stacks.js"),
                                encoding="utf-8").read()
    # 阶段10 观测探针：只读时间戳/状态位，不写任何客户端内存。
    # 与 WOR_MINIMAL 正交——MINIMAL 关的是诊断 hook，探针是新的观测通道。
    probe10 = os.environ.get("WOR_PROBE10") == "1"
    if probe10:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage10.js"),
                                encoding="utf-8").read()
    # 阶段11：堆损坏定位探针（分配器打点 + handler 生命周期）
    probe11 = os.environ.get("WOR_PROBE11") == "1"
    if probe11:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage11.js"),
                                encoding="utf-8").read()
    # 阶段12：直接捕获 0xc0000374 抛出点与调用栈
    probe12 = os.environ.get("WOR_PROBE12") == "1"
    if probe12:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage12.js"),
                                encoding="utf-8").read()
    # 阶段13：验证 msgid=8 的 handler 注册项类型元数据
    probe13 = os.environ.get("WOR_PROBE13") == "1"
    if probe13:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage13.js"),
                                encoding="utf-8").read()
    # 阶段14：清公告回调槽，迫使走同步分支
    probe14 = os.environ.get("WOR_PROBE14") == "1"
    if probe14:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage14.js"),
                                encoding="utf-8").read()
    # 阶段15：公告发送链定位 + 主动触发 CheckUpgrade
    probe15 = os.environ.get("WOR_PROBE15") == "1"
    if probe15:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage15.js"),
                                encoding="utf-8").read()
    # 阶段16：在公告真正发出点吞掉发包
    probe16 = os.environ.get("WOR_PROBE16") == "1"
    if probe16:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage16.js"),
                                encoding="utf-8").read()
    # 阶段17：hook 发包函数本体
    probe17 = os.environ.get("WOR_PROBE17") == "1"
    if probe17:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage17.js"),
                                encoding="utf-8").read()
    # 阶段18：replace 发包函数，按 msgid 过滤
    probe18 = os.environ.get("WOR_PROBE18") == "1"
    if probe18:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage18.js"),
                                encoding="utf-8").read()
    # 阶段20：观测 InitGameServer.IndexOf 真实返回值
    probe20 = os.environ.get("WOR_PROBE20") == "1"
    if probe20:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage20.js"),
                                encoding="utf-8").read()
    # 阶段21：检查 InitGameServer 收到的 ack 真实内容
    probe21 = os.environ.get("WOR_PROBE21") == "1"
    if probe21:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage21.js"),
                                encoding="utf-8").read()
    # 阶段22：实测 msgid=8 分派链每一层（只读探针，不写客户端内存）
    probe22 = os.environ.get("WOR_PROBE22") == "1"
    if probe22:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage22.js"),
                                encoding="utf-8").read()
    # 阶段23：钉死 msgid=8 死在哪一层（只读）
    probe23 = os.environ.get("WOR_PROBE23") == "1"
    if probe23:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage23.js"),
                                encoding="utf-8").read()
    # 阶段24：单点验证 cmdId=8 是否到达 GetBulletin 的 Slot4（只读，最小侵入）
    probe24 = os.environ.get("WOR_PROBE24") == "1"
    if probe24:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage24.js"),
                                encoding="utf-8").read()
    # 阶段26：帧解析核心实测值（只读）
    probe26 = os.environ.get("WOR_PROBE26") == "1"
    if probe26:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage26.js"),
                                encoding="utf-8").read()
    # 阶段27：帧解析分配分支实测（只读）
    probe27 = os.environ.get("WOR_PROBE27") == "1"
    if probe27:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage27.js"),
                                encoding="utf-8").read()
    # 阶段28：越界写候选点验证（只读）
    probe28 = os.environ.get("WOR_PROBE28") == "1"
    if probe28:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage28.js"),
                                encoding="utf-8").read()
    # 阶段29：栈错误码数组索引越界验证（只读）
    probe29 = os.environ.get("WOR_PROBE29") == "1"
    if probe29:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage29.js"),
                                encoding="utf-8").read()
    # 阶段30：抓崩溃瞬间真实地址 + 可疑调用链（只读）
    probe30 = os.environ.get("WOR_PROBE30") == "1"
    if probe30:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage30.js"),
                                encoding="utf-8").read()
    # 阶段31：Lua 侧 msgid 注册表枚举（只读）
    probe31 = os.environ.get("WOR_PROBE31") == "1"
    if probe31:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage31.js"),
                                encoding="utf-8").read()
    # 阶段32：DecodeMsgBody 的 length-4 越界验证（只读）
    probe32 = os.environ.get("WOR_PROBE32") == "1"
    if probe32:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage32.js"),
                                encoding="utf-8").read()
    # 阶段33：DisPatch 注册表枚举 + Auth 对照（只读）
    probe33 = os.environ.get("WOR_PROBE33") == "1"
    if probe33:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage33.js"),
                                encoding="utf-8").read()
    # 阶段34：队列积压验证（只读）
    probe34 = os.environ.get("WOR_PROBE34") == "1"
    if probe34:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage34.js"),
                                encoding="utf-8").read()
    # 阶段35：消费循环逐点 + 注册表枚举（只读）
    probe35 = os.environ.get("WOR_PROBE35") == "1"
    if probe35:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage35.js"),
                                encoding="utf-8").read()
    # 阶段36：提交入口读 ReturnMsg.messageid（只读）
    probe36 = os.environ.get("WOR_PROBE36") == "1"
    if probe36:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage36.js"),
                                encoding="utf-8").read()
    # 阶段37：逐帧统计（只读）
    probe37 = os.environ.get("WOR_PROBE37") == "1"
    if probe37:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage37.js"),
                                encoding="utf-8").read()
    # 阶段38：RecvBytes 累加过程（只读）
    probe38 = os.environ.get("WOR_PROBE38") == "1"
    if probe38:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage38.js"),
                                encoding="utf-8").read()
    # 阶段39：帧头 4 字节算术链（只读）
    probe39 = os.environ.get("WOR_PROBE39") == "1"
    if probe39:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage39.js"),
                                encoding="utf-8").read()
    # 阶段41：抓崩溃精确 RIP（RVA 定位，绕开导出名）（只读）
    probe41 = os.environ.get("WOR_PROBE41") == "1"
    if probe41:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage41.js"),
                                encoding="utf-8").read()
    # 阶段42：白名单校验的异常记录读取（只读）
    probe42 = os.environ.get("WOR_PROBE42") == "1"
    if probe42:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage42.js"),
                                encoding="utf-8").read()
    # 阶段43：只挂 KUD，抓致命异常 RIP + 调用栈（只读）
    probe43 = os.environ.get("WOR_PROBE43") == "1"
    if probe43:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage43.js"),
                                encoding="utf-8").read()
    # 阶段44：观测出站连接目标（只读）
    probe44 = os.environ.get("WOR_PROBE44") == "1"
    if probe44:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage44.js"),
                                encoding="utf-8").read()
    # 阶段45：ws2_32!connect 层改连接目标（绕开消息链路）
    probe45 = os.environ.get("WOR_PROBE45") == "1"
    if probe45:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage45.js"),
                                encoding="utf-8").read()
    # 阶段46：ws2_32 connect 改写（RVA 定位）
    probe46 = os.environ.get("WOR_PROBE46") == "1"
    if probe46:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage46.js"),
                                encoding="utf-8").read()
    # 阶段47：追官方地址的来源（DNS / IP 解析层）
    probe47 = os.environ.get("WOR_PROBE47") == "1"
    if probe47:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage47.js"),
                                encoding="utf-8").read()
    # 阶段48：按端口重定向官方连接到本机（真正的接管）
    probe48 = os.environ.get("WOR_PROBE48") == "1"
    if probe48:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage48.js"),
                                encoding="utf-8").read()
    # 阶段49：跳过公告发送（绕开 msgid=8 崩溃）
    probe49 = os.environ.get("WOR_PROBE49") == "1"
    if probe49:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage49.js"),
                                encoding="utf-8").read()
    # 阶段50：SendData 全消息记录 + 跳过公告
    probe50 = os.environ.get("WOR_PROBE50") == "1"
    if probe50:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage50.js"),
                                encoding="utf-8").read()
    # 阶段51：追 msgid=7 发送调用栈
    probe51 = os.environ.get("WOR_PROBE51") == "1"
    if probe51:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage51.js"),
                                encoding="utf-8").read()
    # 阶段52：SendData 层拦掉 msgid=7
    probe52 = os.environ.get("WOR_PROBE52") == "1"
    if probe52:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage52.js"),
                                encoding="utf-8").read()
    # 阶段53：全 SendData 精确观测
    probe53 = os.environ.get("WOR_PROBE53") == "1"
    if probe53:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage53.js"),
                                encoding="utf-8").read()
    # 阶段54：绕开公告，主动触发 CheckUpgrade
    probe54 = os.environ.get("WOR_PROBE54") == "1"
    if probe54:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage54.js"),
                                encoding="utf-8").read()
    # 阶段55：IL2CPP 正确调用 LoginCheckUpgradeCS 绕开公告
    probe55 = os.environ.get("WOR_PROBE55") == "1"
    if probe55:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage55.js"),
                                encoding="utf-8").read()
    # 阶段56：InitGameServer 解析 vConnServer 观测
    probe56 = os.environ.get("WOR_PROBE56") == "1"
    if probe56:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage56.js"),
                                encoding="utf-8").read()
    # 阶段57：ReceiveBuffer 跨包状态观测
    probe57 = os.environ.get("WOR_PROBE57") == "1"
    if probe57:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage57.js"),
                                encoding="utf-8").read()
    # 阶段58：double-free 实锤观测
    probe58 = os.environ.get("WOR_PROBE58") == "1"
    if probe58:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage58.js"),
                                encoding="utf-8").read()
    # 阶段59：double-free 修复（释放后清空 [rbp+0x60]）
    probe59 = os.environ.get("WOR_PROBE59") == "1"
    if probe59:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage59.js"),
                                encoding="utf-8").read()
    # 阶段60：double-free 去重修复
    probe60 = os.environ.get("WOR_PROBE60") == "1"
    if probe60:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage60.js"),
                                encoding="utf-8").read()
    # 阶段61：CheckUpgrade_SC 字段观测
    probe61 = os.environ.get("WOR_PROBE61") == "1"
    if probe61:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage61.js"),
                                encoding="utf-8").read()
    # 阶段62：全局 RtlFreeHeap double-free 检测
    probe62 = os.environ.get("WOR_PROBE62") == "1"
    if probe62:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage62.js"),
                                encoding="utf-8").read()
    # 阶段63：双释放点分配-释放配对 + 根治清空
    probe63 = os.environ.get("WOR_PROBE63") == "1"
    if probe63:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage63.js"),
                                encoding="utf-8").read()
    # 阶段64：跳过 0x21FF662 的 free（解密输出指针跨迭代共享不该 free）
    probe64 = os.environ.get("WOR_PROBE64") == "1"
    if probe64:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage64.js"),
                                encoding="utf-8").read()
    # 阶段65：AllocHGlobal + IL2CPP free 精确配对，定位所有 double-free 源
    probe65 = os.environ.get("WOR_PROBE65") == "1"
    if probe65:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage65.js"),
                                encoding="utf-8").read()
    # 阶段66：Unpack 输出地址 vs free662 地址（复用 vs 残留）
    probe66 = os.environ.get("WOR_PROBE66") == "1"
    if probe66:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage66.js"),
                                encoding="utf-8").read()
    # 阶段67：精确修复 0x21FF4B0 强制 rdi=0（编译器寄存器分配 bug）
    probe67 = os.environ.get("WOR_PROBE67") == "1"
    if probe67:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage67.js"),
                                encoding="utf-8").read()
    # 阶段68：free662 命中读 [rbp+0x60]/rcx/threadId，定位非零来源
    probe68 = os.environ.get("WOR_PROBE68") == "1"
    if probe68:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage68.js"),
                                encoding="utf-8").read()
    # 阶段69：AllocHGlobal + free 精确配对，跳过真 double-free
    probe69 = os.environ.get("WOR_PROBE69") == "1"
    if probe69:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage69.js"),
                                encoding="utf-8").read()
    # 阶段70：定位 slot60 的真实写入点
    probe70 = os.environ.get("WOR_PROBE70") == "1"
    if probe70:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage70.js"),
                                encoding="utf-8").read()
    # 阶段71：修正 probe60 去重（AllocHGlobal 重置 freed 集合）
    probe71 = os.environ.get("WOR_PROBE71") == "1"
    if probe71:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage71.js"),
                                encoding="utf-8").read()
    # 阶段72：RtlValidateHeap 主动校验（即时检测堆损坏）
    probe72 = os.environ.get("WOR_PROBE72") == "1"
    if probe72:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage72.js"),
                                encoding="utf-8").read()
    # 阶段73：全量 RtlAllocateHeap/RtlFreeHeap 配对，抓第二个 double-free
    probe73 = os.environ.get("WOR_PROBE73") == "1"
    if probe73:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage73.js"),
                                encoding="utf-8").read()
    # 阶段74：全局 RtlFreeHeap 去重修复（覆盖 free662 + xlua 两条 double-free 链）
    probe74 = os.environ.get("WOR_PROBE74") == "1"
    if probe74:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage74.js"),
                                encoding="utf-8").read()
    # 阶段75：精确双点去重（free662 + xlua free 封装）
    probe75 = os.environ.get("WOR_PROBE75") == "1"
    if probe75:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage75.js"),
                                encoding="utf-8").read()
    # 阶段76：最终收敛（free632+free662 双点永久去重 + 清理点 RtlValidateHeap）
    probe76 = os.environ.get("WOR_PROBE76") == "1"
    if probe76:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage76.js"),
                                encoding="utf-8").read()
    # 阶段77：live 配对 + 跳过真 double-free（覆盖链 A + 链 B）
    probe77 = os.environ.get("WOR_PROBE77") == "1"
    if probe77:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage77.js"),
                                encoding="utf-8").read()
    # 阶段78：清理块第二入口 slot60 残留验证 + 修复
    probe78 = os.environ.get("WOR_PROBE78") == "1"
    if probe78:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage78.js"),
                                encoding="utf-8").read()
    # 阶段79：free 前读堆块 header，当场抓被写坏的块
    probe79 = os.environ.get("WOR_PROBE79") == "1"
    if probe79:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage79.js"),
                                encoding="utf-8").read()
    # 阶段80：复刻 probe60（只 free662 去重），干净对照
    probe80 = os.environ.get("WOR_PROBE80") == "1"
    if probe80:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage80.js"),
                                encoding="utf-8").read()
    # 阶段81：动态 dump 堆块内容找越界写痕迹
    probe81 = os.environ.get("WOR_PROBE81") == "1"
    if probe81:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage81.js"),
                                encoding="utf-8").read()
    # 阶段82：观测 CheckUpgrade 发送 + InitGameServer（验证 SBeg=7 推进）
    probe82 = os.environ.get("WOR_PROBE82") == "1"
    if probe82:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage82.js"),
                                encoding="utf-8").read()
    # 阶段83：stacks() 方法（抓客户端全线程栈）
    probe83 = os.environ.get("WOR_PROBE83") == "1"
    if probe83:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage83.js"),
                                encoding="utf-8").read()
    # 阶段143：接收循环是否被驱动（Update / readData / BeginReceive）
    probe143 = os.environ.get("WOR_PROBE143") == "1"
    if probe143:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage143.js"),
                                encoding="utf-8").read()
    # 阶段144（自动接线）
    probe144 = os.environ.get("WOR_PROBE144") == "1"
    if probe144:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage144.js"),
                                encoding="utf-8").read()
    # 阶段145（自动接线）
    probe145 = os.environ.get("WOR_PROBE145") == "1"
    if probe145:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage145.js"),
                                encoding="utf-8").read()
    # 阶段146（自动接线）
    probe146 = os.environ.get("WOR_PROBE146") == "1"
    if probe146:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage146.js"),
                                encoding="utf-8").read()
    # 阶段147（自动接线）
    probe147 = os.environ.get("WOR_PROBE147") == "1"
    if probe147:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage147.js"),
                                encoding="utf-8").read()
    # 阶段148（自动接线）
    probe148 = os.environ.get("WOR_PROBE148") == "1"
    if probe148:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage148.js"),
                                encoding="utf-8").read()
    # 阶段149（自动接线）
    probe149 = os.environ.get("WOR_PROBE149") == "1"
    if probe149:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage149.js"),
                                encoding="utf-8").read()
    # 阶段150（自动接线）
    probe150 = os.environ.get("WOR_PROBE150") == "1"
    if probe150:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage150.js"),
                                encoding="utf-8").read()
    # 阶段151（自动接线）
    probe151 = os.environ.get("WOR_PROBE151") == "1"
    if probe151:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage151.js"),
                                encoding="utf-8").read()
    # 阶段152（自动接线）
    probe152 = os.environ.get("WOR_PROBE152") == "1"
    if probe152:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage152.js"),
                                encoding="utf-8").read()
    # 阶段153（自动接线）
    probe153 = os.environ.get("WOR_PROBE153") == "1"
    if probe153:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage153.js"),
                                encoding="utf-8").read()
    # 阶段154（自动接线）
    probe154 = os.environ.get("WOR_PROBE154") == "1"
    if probe154:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage154.js"),
                                encoding="utf-8").read()
    # 阶段167（自动接线）
    probe167 = os.environ.get("WOR_PROBE167") == "1"
    if probe167:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage167.js"),
                                encoding="utf-8").read()
    # 阶段168（自动接线）
    probe168 = os.environ.get("WOR_PROBE168") == "1"
    if probe168:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage168.js"),
                                encoding="utf-8").read()
    # 阶段173（自动接线）
    probe173 = os.environ.get("WOR_PROBE173") == "1"
    if probe173:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage173.js"),
                                encoding="utf-8").read()
    # 阶段184（自动接线）
    probe184 = os.environ.get("WOR_PROBE184") == "1"
    if probe184:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage184.js"),
                                encoding="utf-8").read()
    # 阶段188（自动接线）
    probe188 = os.environ.get("WOR_PROBE188") == "1"
    if probe188:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage188.js"),
                                encoding="utf-8").read()
    # 阶段190（自动接线）
    probe190 = os.environ.get("WOR_PROBE190") == "1"
    if probe190:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage190.js"),
                                encoding="utf-8").read()
    # 阶段191（自动接线）
    probe191 = os.environ.get("WOR_PROBE191") == "1"
    if probe191:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage191.js"),
                                encoding="utf-8").read()
    # 阶段193（自动接线）
    probe193 = os.environ.get("WOR_PROBE193") == "1"
    if probe193:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage193.js"),
                                encoding="utf-8").read()
    # 阶段194（自动接线）
    probe194 = os.environ.get("WOR_PROBE194") == "1"
    if probe194:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage194.js"),
                                encoding="utf-8").read()
    # 阶段195（自动接线）
    probe195 = os.environ.get("WOR_PROBE195") == "1"
    if probe195:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage195.js"),
                                encoding="utf-8").read()
    # 阶段196（自动接线）
    probe196 = os.environ.get("WOR_PROBE196") == "1"
    if probe196:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage196.js"),
                                encoding="utf-8").read()
    # 阶段197（自动接线）
    probe197 = os.environ.get("WOR_PROBE197") == "1"
    if probe197:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage197.js"),
                                encoding="utf-8").read()
    # 阶段198（自动接线）
    probe198 = os.environ.get("WOR_PROBE198") == "1"
    if probe198:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage198.js"),
                                encoding="utf-8").read()
    # 阶段199（自动接线）
    probe199 = os.environ.get("WOR_PROBE199") == "1"
    if probe199:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage199.js"),
                                encoding="utf-8").read()
    # 阶段203（自动接线）
    probe203 = os.environ.get("WOR_PROBE203") == "1"
    if probe203:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage203.js"),
                                encoding="utf-8").read()
    # 阶段207（自动接线）
    probe207 = os.environ.get("WOR_PROBE207") == "1"
    if probe207:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage207.js"),
                                encoding="utf-8").read()
    # 阶段208（自动接线）
    probe208 = os.environ.get("WOR_PROBE208") == "1"
    if probe208:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage208.js"),
                                encoding="utf-8").read()
    # 阶段209（自动接线）
    probe209 = os.environ.get("WOR_PROBE209") == "1"
    if probe209:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage209.js"),
                                encoding="utf-8").read()
    # 阶段210（自动接线）
    probe210 = os.environ.get("WOR_PROBE210") == "1"
    if probe210:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage210.js"),
                                encoding="utf-8").read()
    # 阶段211（自动接线）
    probe211 = os.environ.get("WOR_PROBE211") == "1"
    if probe211:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage211.js"),
                                encoding="utf-8").read()
    # 阶段214（自动接线）
    probe214 = os.environ.get("WOR_PROBE214") == "1"
    if probe214:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage214.js"),
                                encoding="utf-8").read()
    # 阶段215（自动接线）
    probe215 = os.environ.get("WOR_PROBE215") == "1"
    if probe215:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage215.js"),
                                encoding="utf-8").read()
    # 阶段216（自动接线）
    probe216 = os.environ.get("WOR_PROBE216") == "1"
    if probe216:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage216.js"),
                                encoding="utf-8").read()
    # 阶段217（自动接线）
    probe217 = os.environ.get("WOR_PROBE217") == "1"
    if probe217:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage217.js"),
                                encoding="utf-8").read()
    # 阶段218（自动接线）
    probe218 = os.environ.get("WOR_PROBE218") == "1"
    if probe218:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage218.js"),
                                encoding="utf-8").read()
    # 阶段219（自动接线）
    probe219 = os.environ.get("WOR_PROBE219") == "1"
    if probe219:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage219.js"),
                                encoding="utf-8").read()
    # 阶段223（自动接线）
    probe223 = os.environ.get("WOR_PROBE223") == "1"
    if probe223:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage223.js"),
                                encoding="utf-8").read()
    # 阶段227（自动接线）
    probe227 = os.environ.get("WOR_PROBE227") == "1"
    if probe227:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage227.js"),
                                encoding="utf-8").read()
    # 阶段229（自动接线）
    probe229 = os.environ.get("WOR_PROBE229") == "1"
    if probe229:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage229.js"),
                                encoding="utf-8").read()
    # 阶段230（自动接线）
    probe230 = os.environ.get("WOR_PROBE230") == "1"
    if probe230:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage230.js"),
                                encoding="utf-8").read()
    # 阶段231（自动接线）
    probe231 = os.environ.get("WOR_PROBE231") == "1"
    if probe231:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage231.js"),
                                encoding="utf-8").read()
    # 阶段232（自动接线）
    probe232 = os.environ.get("WOR_PROBE232") == "1"
    if probe232:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage232.js"),
                                encoding="utf-8").read()
    # 阶段234（自动接线）
    probe234 = os.environ.get("WOR_PROBE234") == "1"
    if probe234:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage234.js"),
                                encoding="utf-8").read()
    # 阶段240（自动接线）
    probe240 = os.environ.get("WOR_PROBE240") == "1"
    if probe240:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage240.js"),
                                encoding="utf-8").read()
    # 阶段241（自动接线）
    probe241 = os.environ.get("WOR_PROBE241") == "1"
    if probe241:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage241.js"),
                                encoding="utf-8").read()
    # 阶段242（自动接线）
    probe242 = os.environ.get("WOR_PROBE242") == "1"
    if probe242:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage242.js"),
                                encoding="utf-8").read()
    # 阶段244（自动接线）
    probe244 = os.environ.get("WOR_PROBE244") == "1"
    if probe244:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage244.js"),
                                encoding="utf-8").read()
    # 阶段245（自动接线）
    probe245 = os.environ.get("WOR_PROBE245") == "1"
    if probe245:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage245.js"),
                                encoding="utf-8").read()
    # 阶段250：WatchDog 失败分支的真实对象身份
    probe250 = os.environ.get("WOR_PROBE250") == "1"
    if probe250:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage250.js"),
                                encoding="utf-8").read()
    # 阶段258：NetworkUtilContext 状态机全景
    probe258 = os.environ.get("WOR_PROBE258") == "1"
    if probe258:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage258.js"),
                                encoding="utf-8").read()
    # 阶段274：10102 分发路径
    probe274 = os.environ.get("WOR_PROBE274") == "1"
    if probe274:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage274.js"),
                                encoding="utf-8").read()
    # 阶段283：Lua 侧 msgid 序列
    probe283 = os.environ.get("WOR_PROBE283") == "1"
    if probe283:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage283.js"),
                                encoding="utf-8").read()
    # 阶段286：EventCenter 事件序列
    probe286 = os.environ.get("WOR_PROBE286") == "1"
    if probe286:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage286.js"),
                                encoding="utf-8").read()
    # 阶段291：加载流程节点
    probe291 = os.environ.get("WOR_PROBE291") == "1"
    if probe291:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage291.js"),
                                encoding="utf-8").read()
    # 阶段292：Lua 调用追踪
    probe292 = os.environ.get("WOR_PROBE292") == "1"
    if probe292:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage292.js"),
                                encoding="utf-8").read()
    # 阶段294：游戏内执行 Lua
    probe294 = os.environ.get("WOR_PROBE294") == "1"
    if probe294:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage294.js"),
                                encoding="utf-8").read()
    # 阶段142：帧解析模式位
    probe142 = os.environ.get("WOR_PROBE142") == "1"
    if probe142:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage142.js"),
                                encoding="utf-8").read()
    # 阶段141：接收委托观测
    probe141 = os.environ.get("WOR_PROBE141") == "1"
    if probe141:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage141.js"),
                                encoding="utf-8").read()
    # 阶段140：socket 读层观测
    probe140 = os.environ.get("WOR_PROBE140") == "1"
    if probe140:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage140.js"),
                                encoding="utf-8").read()
    # 阶段139：两套 TCP 实现对比
    probe139 = os.environ.get("WOR_PROBE139") == "1"
    if probe139:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage139.js"),
                                encoding="utf-8").read()
    # 阶段138：游戏服接收路径对比
    probe138 = os.environ.get("WOR_PROBE138") == "1"
    if probe138:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage138.js"),
                                encoding="utf-8").read()
    # 阶段137：socket 层实写验证
    probe137 = os.environ.get("WOR_PROBE137") == "1"
    if probe137:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage137.js"),
                                encoding="utf-8").read()
    # 阶段136：patch m_bNetConnectSuccess 判定
    probe136 = os.environ.get("WOR_PROBE136") == "1"
    if probe136:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage136.js"),
                                encoding="utf-8").read()
    # 阶段135：真正的发送循环
    probe135 = os.environ.get("WOR_PROBE135") == "1"
    if probe135:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage135.js"),
                                encoding="utf-8").read()
    # 阶段134：闸三定性（缓存字典为何为空）
    probe134 = os.environ.get("WOR_PROBE134") == "1"
    if probe134:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage134.js"),
                                encoding="utf-8").read()
    # 阶段133：缓存窗口刷出验证
    probe133 = os.environ.get("WOR_PROBE133") == "1"
    if probe133:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage133.js"),
                                encoding="utf-8").read()
    # 阶段132：追踪唯一一次真正发送
    probe132 = os.environ.get("WOR_PROBE132") == "1"
    if probe132:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage132.js"),
                                encoding="utf-8").read()
    # 阶段131：缓存判定观测
    probe131 = os.environ.get("WOR_PROBE131") == "1"
    if probe131:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage131.js"),
                                encoding="utf-8").read()
    # 阶段130：发包链路观测
    probe130 = os.environ.get("WOR_PROBE130") == "1"
    if probe130:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage130.js"),
                                encoding="utf-8").read()
    # 阶段129：patch interval 闸门
    probe129 = os.environ.get("WOR_PROBE129") == "1"
    if probe129:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage129.js"),
                                encoding="utf-8").read()
    # 阶段128：读 xmm0 数值
    probe128 = os.environ.get("WOR_PROBE128") == "1"
    if probe128:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage128.js"),
                                encoding="utf-8").read()
    # 阶段127：单锁闸门2（间隔比较）
    probe127 = os.environ.get("WOR_PROBE127") == "1"
    if probe127:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage127.js"),
                                encoding="utf-8").read()
    # 阶段126：只挂闸门（不挂高频函数入口）
    probe126 = os.environ.get("WOR_PROBE126") == "1"
    if probe126:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage126.js"),
                                encoding="utf-8").read()
    # 阶段125：NetworkUtilContext 状态读取
    probe125 = os.environ.get("WOR_PROBE125") == "1"
    if probe125:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage125.js"),
                                encoding="utf-8").read()
    # 阶段124：游戏服收发总闸
    probe124 = os.environ.get("WOR_PROBE124") == "1"
    if probe124:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage124.js"),
                                encoding="utf-8").read()
    # 阶段123：游戏服连接回调观测
    probe123 = os.environ.get("WOR_PROBE123") == "1"
    if probe123:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage123.js"),
                                encoding="utf-8").read()
    # 阶段122：游戏服解密入口观测
    probe122 = os.environ.get("WOR_PROBE122") == "1"
    if probe122:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage122.js"),
                                encoding="utf-8").read()
    # 阶段121：游戏服连接后客户端收发观测
    probe121 = os.environ.get("WOR_PROBE121") == "1"
    if probe121:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage121.js"),
                                encoding="utf-8").read()
    # 阶段120：InitGameServer 链路验证
    probe120 = os.environ.get("WOR_PROBE120") == "1"
    if probe120:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage120.js"),
                                encoding="utf-8").read()
    # 阶段119：尾调用目标抓取（修正 hook 点）
    probe119 = os.environ.get("WOR_PROBE119") == "1"
    if probe119:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage119.js"),
                                encoding="utf-8").read()
    # 阶段118：尾调用真实目标抓取
    probe118 = os.environ.get("WOR_PROBE118") == "1"
    if probe118:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage118.js"),
                                encoding="utf-8").read()
    # 阶段117：0x2E1560 内部阻塞点定位
    probe117 = os.environ.get("WOR_PROBE117") == "1"
    if probe117:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage117.js"),
                                encoding="utf-8").read()
    # 阶段116：委托体阻塞点二分
    probe116 = os.environ.get("WOR_PROBE116") == "1"
    if probe116:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage116.js"),
                                encoding="utf-8").read()
    # 阶段115：委托体卡点终局三分（异常/循环/返回）
    probe115 = os.environ.get("WOR_PROBE115") == "1"
    if probe115:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage115.js"),
                                encoding="utf-8").read()
    # 阶段114：委托体内部卡点定位
    probe114 = os.environ.get("WOR_PROBE114") == "1"
    if probe114:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage114.js"),
                                encoding="utf-8").read()
    # 阶段113：三点极远布点（入口/委托体/出口）
    probe113 = os.environ.get("WOR_PROBE113") == "1"
    if probe113:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage113.js"),
                                encoding="utf-8").read()
    # 阶段112：4 点稀疏配置（110 基线 + INVOKE）
    probe112 = os.environ.get("WOR_PROBE112") == "1"
    if probe112:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage112.js"),
                                encoding="utf-8").read()
    # 阶段111：委托链路五分（定位 HandleMessage 不返回的层级）
    probe111 = os.environ.get("WOR_PROBE111") == "1"
    if probe111:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage111.js"),
                                encoding="utf-8").read()
    # 阶段110：稀疏四点定性（避开同函数密集 hook 覆写）
    probe110 = os.environ.get("WOR_PROBE110") == "1"
    if probe110:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage110.js"),
                                encoding="utf-8").read()
    # 阶段109：HandleMessage 前段入口/Unpack 定性
    probe109 = os.environ.get("WOR_PROBE109") == "1"
    if probe109:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage109.js"),
                                encoding="utf-8").read()
    # 阶段108：HandleMessage 出口定性（一次判定 卡死/异常/更新分支/进游戏服）
    probe108 = os.environ.get("WOR_PROBE108") == "1"
    if probe108:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage108.js"),
                                encoding="utf-8").read()
    # 阶段107：跳过委托调用并设置 rax=0
    probe107 = os.environ.get("WOR_PROBE107") == "1"
    if probe107:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage107.js"),
                                encoding="utf-8").read()
    # 阶段106：单点 hook CheckForceUpdate 返回
    probe106 = os.environ.get("WOR_PROBE106") == "1"
    if probe106:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage106.js"),
                                encoding="utf-8").read()
    # 阶段105：最小侵入观测委托返回 + CheckForceUpdate 返回
    probe105 = os.environ.get("WOR_PROBE105") == "1"
    if probe105:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage105.js"),
                                encoding="utf-8").read()
    # 阶段104：HandleMessage 全链一次性观测
    probe104 = os.environ.get("WOR_PROBE104") == "1"
    if probe104:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage104.js"),
                                encoding="utf-8").read()
    # 阶段103：委托函数入口直接返回0，绕过sExt解析
    probe103 = os.environ.get("WOR_PROBE103") == "1"
    if probe103:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage103.js"),
                                encoding="utf-8").read()
    # 阶段102：委托函数外层循环定位
    probe102 = os.environ.get("WOR_PROBE102") == "1"
    if probe102:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage102.js"),
                                encoding="utf-8").read()
    # 阶段101：委托函数内部死循环定位
    probe101 = os.environ.get("WOR_PROBE101") == "1"
    if probe101:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage101.js"),
                                encoding="utf-8").read()
    # 阶段99：读 m_ParseLoginCheckUpgradeExtFunc 委托 method_ptr
    probe99 = os.environ.get("WOR_PROBE99") == "1"
    if probe99:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage99.js"),
                                encoding="utf-8").read()
    # 阶段98：一次运行全点打点 J→K
    probe98 = os.environ.get("WOR_PROBE98") == "1"
    if probe98:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage98.js"),
                                encoding="utf-8").read()
    # 阶段97：HandleMessage J 点读 r14
    probe97 = os.environ.get("WOR_PROBE97") == "1"
    if probe97:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage97.js"),
                                encoding="utf-8").read()
    # 阶段96：强制跳过 m_ParseLoginCheckUpgradeExtFunc 委托调用
    probe96 = os.environ.get("WOR_PROBE96") == "1"
    if probe96:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage96.js"),
                                encoding="utf-8").read()
    # 阶段95：HandleMessage J→K 段逐指令打点
    probe95 = os.environ.get("WOR_PROBE95") == "1"
    if probe95:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage95.js"),
                                encoding="utf-8").read()
    # 阶段94：观测 m_ParseLoginCheckUpgradeExtFunc 委托调用
    probe94 = os.environ.get("WOR_PROBE94") == "1"
    if probe94:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage94.js"),
                                encoding="utf-8").read()
    # 阶段93：HandleMessage 卡死点精确定位（心跳打点）
    probe93 = os.environ.get("WOR_PROBE93") == "1"
    if probe93:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage93.js"),
                                encoding="utf-8").read()
    # 阶段92：定位 HandleMessage 卡死的字段处理函数
    probe92 = os.environ.get("WOR_PROBE92") == "1"
    if probe92:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage92.js"),
                                encoding="utf-8").read()
    # 阶段91：HandleMessage 内部寄存器精确观测
    probe91 = os.environ.get("WOR_PROBE91") == "1"
    if probe91:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage91.js"),
                                encoding="utf-8").read()
    # 阶段90：主动初始化 GameServerConfig，突破 m_loginReceiveMessage=null
    probe90 = os.environ.get("WOR_PROBE90") == "1"
    if probe90:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage90.js"),
                                encoding="utf-8").read()
    # 阶段89：观测 GameServerConfig 生命周期（ctor/Init/Parse*）
    probe89 = os.environ.get("WOR_PROBE89") == "1"
    if probe89:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage89.js"),
                                encoding="utf-8").read()
    # 阶段88：观测 GameServerConfig.Init 是否创建 m_loginReceiveMessage
    probe88 = os.environ.get("WOR_PROBE88") == "1"
    if probe88:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage88.js"),
                                encoding="utf-8").read()
    # 阶段87：观测 HandleMessage(CheckUpgrade_SC) 内部路径
    probe87 = os.environ.get("WOR_PROBE87") == "1"
    if probe87:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage87.js"),
                                encoding="utf-8").read()
    # 阶段86：清理块三槽（slot38/60/98）观测 + 清空
    probe86 = os.environ.get("WOR_PROBE86") == "1"
    if probe86:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage86.js"),
                                encoding="utf-8").read()
    # [阶段382] 网络探针：抓 DNS / connect / WinHTTP 目标，定位资源下载域名
    if os.environ.get("WOR_NETPROBE") == "1":
        try:
            extra += "\n;\n" + open(os.path.join(here, "probe_net382.js"),
                                    encoding="utf-8").read()
        except Exception as _e:
            log("网络探针加载失败: %s" % _e)
    # 阶段85：分发链全链路打点（接收入口→入队→出队→登录回调→分发→handler）
    probe85 = os.environ.get("WOR_PROBE85") == "1"
    if probe85:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage85.js"),
                                encoding="utf-8").read()
    # 阶段84：修正 CheckUpgrade_SC 字段观测（rbp+b8）
    probe84 = os.environ.get("WOR_PROBE84") == "1"
    if probe84:
        extra += "\n;\n" + open(os.path.join(here, "probe_stage84.js"),
                                encoding="utf-8").read()
    cover_path = os.path.join(_portroot.DOCS, 'login-cover-dynamic.json')
    cover_enabled = (os.environ.get('WOR_LOGIN_COVER', '1') != '0' and
                     os.path.isfile(cover_path))
    if os.path.isfile(cover_path) and not cover_enabled:
        log('Dynamic login background disabled by WOR_LOGIN_COVER=0')
    if cover_enabled:
        extra += '\n;\n' + open(os.path.join(here, 'login_cover_bridge.js'), encoding='utf-8').read()
    merged = rpc_src + "\n;\n" + hook_src + extra
    script = session.create_script(merged)
    errors = []

    def on_msg(m, d):
        if m.get("type") == "error":
            errors.append(m)
        elif m.get("type") == "send" and isinstance(m.get("payload"), dict):
            p = m["payload"].get("probe")
            if p is not None:
                log("    [探针] " + json.dumps(p, ensure_ascii=False))

    script.on("message", on_msg)
    script.load()
    if cover_enabled:
        try:
            cover_lua = open(os.path.join(here, 'login_dynamic.lua'), encoding='utf-8').read()
            script.exports_sync.attach312()
            script.exports_sync.arm312()
            script.exports_sync.set312(cover_lua)
            log('Queued the native dynamic login background; legacy login protocol is unchanged')
        except Exception as exc:
            log('Login cover initialization failed: %r' % (exc,))
    log("加密脚本 + 诊断 hook 已注入" + ("（含公告探针）" if extra else ""))

    br.bind(script)

    if suspended:
        log("resume 主线程")
        dev.resume(pid)
    else:
        log("attach 模式：进程已在运行，无需 resume")

    # 加密模块要等 il2cpp 初始化；桥未就绪时先缓冲
    log("等待加密桥就绪...")
    if not br.wait_ready(45):
        log("[!] 加密桥超时未就绪")
        for m in errors[:5]:
            log("    脚本错误: %s" % (m.get("description") or m.get("stack")))
    else:
        log("加密桥就绪")
        # 往返自检会额外消耗 AES 状态；实测开启后客户端不再受理 GetBulletin_SC，
        # 因此默认关闭，仅在 WOR_CRYPTO_SELFTEST=1 时用于单独排查加密层。
        if os.environ.get("WOR_CRYPTO_SELFTEST") == "1":
            try:
                probes = [b"\x00", b"A" * 23, b"B" * 100,
                          bt_getbulletin(), bt_checkupgrade(), bt_auth_sc()]
                for i, p in enumerate(probes):
                    enc = br.encrypt(p)
                    dec = br.decrypt(enc)
                    ok = (dec == p)
                    log("[crypto] #%d 明文%dB -> 密文%dB -> 明文%dB  %s"
                        % (i, len(p), len(enc), len(dec), "OK" if ok else "MISMATCH"))
            except Exception as e:
                log("[crypto] 往返自检异常: %s" % e)

    # il2cpp 就绪后再挂 hook（类查找依赖运行时）
    armed = False
    if hook_src:
        t_arm = time.time()
        while time.time() - t_arm < 30:
            try:
                r = json.loads(script.exports_sync.arm6())
                if r.get("ok"):
                    armed = True
                    log("诊断 hook 已挂载: %s" % r.get("note"))
                    break
            except Exception:
                pass
            time.sleep(0.5)
        if not armed:
            log("[!] 诊断 hook 未能挂载")
    else:
        log("WOR_MINIMAL=1：未加载任何诊断 hook")

    armed9 = False
    if extra:
        skip_bulletin = (os.environ.get("WOR_SKIP_BULLETIN") == "1")
        if os.environ.get("WOR_HOOK_BULLETIN") == "1":
            t9 = time.time()
            while time.time() - t9 < 20:
                try:
                    r = json.loads(script.exports_sync.arm9(skip_bulletin))
                    if r.get("ok"):
                        armed9 = True
                        log("公告探针已挂载: %s%s" % (r.get("note"),
                            "（绕过公告）" if skip_bulletin else ""))
                        for it in (r.get("log") or []):
                            log("    [探针] " + json.dumps(it, ensure_ascii=False))
                        break
                except Exception:
                    pass
                time.sleep(0.4)
            if not armed9:
                log("[!] 公告探针未能挂载")

    armed10 = False
    if probe10:
        t10 = time.time()
        while time.time() - t10 < 20:
            try:
                r = json.loads(script.exports_sync.arm10())
                if r.get("ok"):
                    armed10 = True
                    log("阶段10 探针已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p10] " + json.dumps(it, ensure_ascii=False))
                    break
                else:
                    log("[p10] arm 失败: %s" % r.get("note"))
                    break
            except Exception:
                pass
            time.sleep(0.4)
        if not armed10:
            log("[!] 阶段10 探针未能挂载")

    armed11 = False
    if probe11:
        t11 = time.time()
        while time.time() - t11 < 20:
            try:
                r = json.loads(script.exports_sync.arm11())
                if r.get("ok"):
                    armed11 = True
                    log("阶段11 探针已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p11] " + json.dumps(it, ensure_ascii=False))
                    break
                else:
                    log("[p11] arm 失败: %s" % r.get("note"))
                    break
            except Exception:
                pass
            time.sleep(0.4)
        if not armed11:
            log("[!] 阶段11 探针未能挂载")

    armed12 = False
    if probe12:
        t12 = time.time()
        while time.time() - t12 < 20:
            try:
                r = json.loads(script.exports_sync.arm12())
                if r.get("ok"):
                    armed12 = True
                    log("阶段12 探针已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p12] " + json.dumps(it, ensure_ascii=False))
                    break
                else:
                    log("[p12] arm 失败: %s" % r.get("note"))
                    break
            except Exception:
                pass
            time.sleep(0.4)
        if not armed12:
            log("[!] 阶段12 探针未能挂载")

    armed13 = False
    if probe13:
        t13 = time.time()
        while time.time() - t13 < 20:
            try:
                r = json.loads(script.exports_sync.arm13())
                if r.get("ok"):
                    armed13 = True
                    log("阶段13 探针已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p13] " + json.dumps(it, ensure_ascii=False))
                    break
                else:
                    log("[p13] arm 失败: %s" % r.get("note"))
                    break
            except Exception:
                pass
            time.sleep(0.4)
        if not armed13:
            log("[!] 阶段13 探针未能挂载")

    armed14 = False
    if probe14:
        t14 = time.time()
        while time.time() - t14 < 20:
            try:
                r = json.loads(script.exports_sync.arm14())
                if r.get("ok"):
                    armed14 = True
                    log("阶段14 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p14] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception:
                pass
            time.sleep(0.4)
        if not armed14:
            log("[!] 阶段14 未能挂载")

    armed15 = False
    if probe15:
        t15 = time.time()
        while time.time() - t15 < 20:
            try:
                r = json.loads(script.exports_sync.arm15())
                if r.get("ok"):
                    armed15 = True
                    log("阶段15 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p15] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception:
                pass
            time.sleep(0.4)
        if not armed15:
            log("[!] 阶段15 未能挂载")

    armed16 = False
    if probe16:
        t16 = time.time()
        while time.time() - t16 < 20:
            try:
                r = json.loads(script.exports_sync.arm16())
                if r.get("ok"):
                    armed16 = True
                    log("阶段16 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p16] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception:
                pass
            time.sleep(0.4)
        if not armed16:
            log("[!] 阶段16 未能挂载")

    armed17 = False
    if probe17:
        t17 = time.time()
        while time.time() - t17 < 20:
            try:
                r = json.loads(script.exports_sync.arm17())
                if r.get("ok"):
                    armed17 = True
                    log("阶段17 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p17] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception:
                pass
            time.sleep(0.4)
        if not armed17:
            log("[!] 阶段17 未能挂载")

    armed18 = False
    if probe18:
        t18 = time.time()
        while time.time() - t18 < 20:
            try:
                r = json.loads(script.exports_sync.arm18())
                if r.get("ok"):
                    armed18 = True
                    log("阶段18 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p18] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception:
                pass
            time.sleep(0.4)
        if not armed18:
            log("[!] 阶段18 未能挂载")

    armed20 = False
    if probe20:
        t20 = time.time()
        while time.time() - t20 < 20:
            try:
                r = json.loads(script.exports_sync.arm20())
                if r.get("ok"):
                    armed20 = True
                    log("阶段20 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p20] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception:
                pass
            time.sleep(0.4)
        if not armed20:
            log("[!] 阶段20 未能挂载")

    armed21 = False
    if probe21:
        t21 = time.time()
        while time.time() - t21 < 20:
            try:
                r = json.loads(script.exports_sync.arm21())
                if r.get("ok"):
                    armed21 = True
                    log("阶段21 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p21] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception:
                pass
            time.sleep(0.4)
        if not armed21:
            log("[!] 阶段21 未能挂载")

    armed22 = False
    if probe22:
        t22 = time.time()
        while time.time() - t22 < 20:
            try:
                r = json.loads(script.exports_sync.arm22())
                if r.get("ok"):
                    armed22 = True
                    log("阶段22 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p22] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception:
                pass
            time.sleep(0.4)
        if not armed22:
            log("[!] 阶段22 未能挂载")

    armed23 = False
    if probe23:
        t23 = time.time()
        while time.time() - t23 < 20:
            try:
                r = json.loads(script.exports_sync.arm23())
                if r.get("ok"):
                    armed23 = True
                    log("阶段23 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p23] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception:
                pass
            time.sleep(0.4)
        if not armed23:
            log("[!] 阶段23 未能挂载")

    armed24 = False
    if probe24:
        t24 = time.time()
        while time.time() - t24 < 20:
            try:
                r = json.loads(script.exports_sync.arm24())
                if r.get("ok"):
                    armed24 = True
                    log("阶段24 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p24] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception:
                pass
            time.sleep(0.4)
        if not armed24:
            log("[!] 阶段24 未能挂载")

    armed26 = False
    if probe26:
        t26 = time.time()
        while time.time() - t26 < 20:
            try:
                r = json.loads(script.exports_sync.arm26())
                if r.get("ok"):
                    armed26 = True
                    log("阶段26 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p26] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception:
                pass
            time.sleep(0.4)
        if not armed26:
            log("[!] 阶段26 未能挂载")

    armed27 = False
    if probe27:
        t27 = time.time()
        while time.time() - t27 < 20:
            try:
                r = json.loads(script.exports_sync.arm27())
                if r.get("ok"):
                    armed27 = True
                    log("阶段27 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p27] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception:
                pass
            time.sleep(0.4)
        if not armed27:
            log("[!] 阶段27 未能挂载")

    armed28 = False
    if probe28:
        t28 = time.time()
        while time.time() - t28 < 20:
            try:
                r = json.loads(script.exports_sync.arm28())
                if r.get("ok"):
                    armed28 = True
                    log("阶段28 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p28] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception:
                pass
            time.sleep(0.4)
        if not armed28:
            log("[!] 阶段28 未能挂载")

    armed29 = False
    if probe29:
        t29 = time.time()
        while time.time() - t29 < 20:
            try:
                r = json.loads(script.exports_sync.arm29())
                if r.get("ok"):
                    armed29 = True
                    log("阶段29 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p29] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception:
                pass
            time.sleep(0.4)
        if not armed29:
            log("[!] 阶段29 未能挂载")

    armed30 = False
    if probe30:
        t30 = time.time()
        while time.time() - t30 < 20:
            try:
                r = json.loads(script.exports_sync.arm30())
                if r.get("ok"):
                    armed30 = True
                    log("阶段30 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p30] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception:
                pass
            time.sleep(0.4)
        if not armed30:
            log("[!] 阶段30 未能挂载")

    armed31 = False
    if probe31:
        t31 = time.time()
        while time.time() - t31 < 20:
            try:
                r = json.loads(script.exports_sync.arm31())
                if r.get("ok"):
                    armed31 = True
                    log("阶段31 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p31] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception:
                pass
            time.sleep(0.4)
        if not armed31:
            log("[!] 阶段31 未能挂载")

    armed32 = False
    if probe32:
        t32 = time.time()
        while time.time() - t32 < 20:
            try:
                r = json.loads(script.exports_sync.arm32())
                if r.get("ok"):
                    armed32 = True
                    log("阶段32 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p32] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception:
                pass
            time.sleep(0.4)
        if not armed32:
            log("[!] 阶段32 未能挂载")

    armed33 = False
    if probe33:
        t33 = time.time()
        while time.time() - t33 < 20:
            try:
                r = json.loads(script.exports_sync.arm33())
                if r.get("ok"):
                    armed33 = True
                    log("阶段33 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p33] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception:
                pass
            time.sleep(0.4)
        if not armed33:
            log("[!] 阶段33 未能挂载")

    armed34 = False
    if probe34:
        t34 = time.time()
        while time.time() - t34 < 20:
            try:
                r = json.loads(script.exports_sync.arm34())
                if r.get("ok"):
                    armed34 = True
                    log("阶段34 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p34] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception:
                pass
            time.sleep(0.4)
        if not armed34:
            log("[!] 阶段34 未能挂载")

    armed35 = False
    if probe35:
        t35 = time.time()
        while time.time() - t35 < 20:
            try:
                r = json.loads(script.exports_sync.arm35())
                if r.get("ok"):
                    armed35 = True
                    log("阶段35 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p35] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception:
                pass
            time.sleep(0.4)
        if not armed35:
            log("[!] 阶段35 未能挂载")

    armed36 = False
    if probe36:
        t36 = time.time()
        while time.time() - t36 < 20:
            try:
                r = json.loads(script.exports_sync.arm36())
                if r.get("ok"):
                    armed36 = True
                    log("阶段36 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p36] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception:
                pass
            time.sleep(0.4)
        if not armed36:
            log("[!] 阶段36 未能挂载")

    armed37 = False
    if probe37:
        t37 = time.time()
        while time.time() - t37 < 20:
            try:
                r = json.loads(script.exports_sync.arm37())
                if r.get("ok"):
                    armed37 = True
                    log("阶段37 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p37] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception:
                pass
            time.sleep(0.4)
        if not armed37:
            log("[!] 阶段37 未能挂载")

    armed38 = False
    if probe38:
        t38 = time.time()
        while time.time() - t38 < 20:
            try:
                r = json.loads(script.exports_sync.arm38())
                if r.get("ok"):
                    armed38 = True
                    log("阶段38 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p38] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception:
                pass
            time.sleep(0.4)
        if not armed38:
            log("[!] 阶段38 未能挂载")

    armed39 = False
    if probe39:
        t39 = time.time()
        while time.time() - t39 < 20:
            try:
                r = json.loads(script.exports_sync.arm39())
                if r.get("ok"):
                    armed39 = True
                    log("阶段39 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p39] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception:
                pass
            time.sleep(0.4)
        if not armed39:
            log("[!] 阶段39 未能挂载")

    armed41 = False
    if probe41:
        t41 = time.time()
        while time.time() - t41 < 20:
            try:
                r = json.loads(script.exports_sync.arm41())
                if r.get("ok"):
                    armed41 = True
                    log("阶段41 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p41] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception:
                pass
            time.sleep(0.4)
        if not armed41:
            log("[!] 阶段41 未能挂载")

    armed42 = False
    if probe42:
        t42 = time.time()
        while time.time() - t42 < 20:
            try:
                r = json.loads(script.exports_sync.arm42())
                if r.get("ok"):
                    armed42 = True
                    log("阶段42 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p42] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception:
                pass
            time.sleep(0.4)
        if not armed42:
            log("[!] 阶段42 未能挂载")

    armed43 = False
    if probe43:
        t43 = time.time()
        while time.time() - t43 < 20:
            try:
                r = json.loads(script.exports_sync.arm43())
                if r.get("ok"):
                    armed43 = True
                    log("阶段43 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p43] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception:
                pass
            time.sleep(0.4)
        if not armed43:
            log("[!] 阶段43 未能挂载")

    armed44 = False
    if probe44:
        t44 = time.time()
        while time.time() - t44 < 20:
            try:
                r = json.loads(script.exports_sync.arm44())
                if r.get("ok"):
                    armed44 = True
                    log("阶段44 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p44] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception:
                pass
            time.sleep(0.4)
        if not armed44:
            log("[!] 阶段44 未能挂载")

    armed45 = False
    if probe45:
        t45 = time.time()
        _tgt = os.environ.get("WOR_P45_TARGET", "127.0.0.1:4106")
        _tip, _, _tport = _tgt.partition(":")
        _dry = os.environ.get("WOR_P45_DRY", "0") == "1"
        while time.time() - t45 < 20:
            try:
                r = json.loads(script.exports_sync.arm45(_tip, _tport, _dry))
                if not r.get("ok"):
                    log("    [p45] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed45 = True
                    log("阶段45 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p45] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p45] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed45:
            log("[!] 阶段45 未能挂载")

    armed46 = False
    if probe46:
        t46 = time.time()
        _tgt = os.environ.get("WOR_P46_TARGET", "127.0.0.1:4106")
        _tip, _, _tport = _tgt.partition(":")
        _dry = os.environ.get("WOR_P46_DRY", "0") == "1"
        while time.time() - t46 < 20:
            try:
                r = json.loads(script.exports_sync.arm46(_tip, _tport, _dry))
                if not r.get("ok"):
                    log("    [p46] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed46 = True
                    log("阶段46 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p46] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p46] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed46:
            log("[!] 阶段46 未能挂载")

    armed47 = False
    if probe47:
        t47 = time.time()
        while time.time() - t47 < 20:
            try:
                r = json.loads(script.exports_sync.arm47())
                if not r.get("ok"):
                    log("    [p47] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed47 = True
                    log("阶段47 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p47] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p47] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed47:
            log("[!] 阶段47 未能挂载")

    armed48 = False
    if probe48:
        t48 = time.time()
        _map = os.environ.get("WOR_P48_MAP", "")
        _dry = os.environ.get("WOR_P48_DRY", "0") == "1"
        while time.time() - t48 < 20:
            try:
                r = json.loads(script.exports_sync.arm48(_map, _dry))
                if not r.get("ok"):
                    log("    [p48] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed48 = True
                    log("阶段48 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p48] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p48] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed48:
            log("[!] 阶段48 未能挂载")

    armed49 = False
    if probe49:
        t49 = time.time()
        while time.time() - t49 < 20:
            try:
                r = json.loads(script.exports_sync.arm49(True))
                if not r.get("ok"):
                    log("    [p49] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed49 = True
                    log("阶段49 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p49] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p49] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed49:
            log("[!] 阶段49 未能挂载")

    armed50 = False
    if probe50:
        t50 = time.time()
        while time.time() - t50 < 20:
            try:
                r = json.loads(script.exports_sync.arm50())
                if not r.get("ok"):
                    log("    [p50] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed50 = True
                    log("阶段50 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p50] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p50] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed50:
            log("[!] 阶段50 未能挂载")

    armed51 = False
    if probe51:
        t51 = time.time()
        while time.time() - t51 < 20:
            try:
                r = json.loads(script.exports_sync.arm51())
                if not r.get("ok"):
                    log("    [p51] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed51 = True
                    log("阶段51 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p51] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p51] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed51:
            log("[!] 阶段51 未能挂载")

    armed52 = False
    if probe52:
        t52 = time.time()
        while time.time() - t52 < 20:
            try:
                r = json.loads(script.exports_sync.arm52("0x2172F95"))
                if not r.get("ok"):
                    log("    [p52] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed52 = True
                    log("阶段52 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p52] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p52] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed52:
            log("[!] 阶段52 未能挂载")

    armed53 = False
    if probe53:
        t53 = time.time()
        while time.time() - t53 < 20:
            try:
                r = json.loads(script.exports_sync.arm53())
                if not r.get("ok"):
                    log("    [p53] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed53 = True
                    log("阶段53 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p53] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p53] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed53:
            log("[!] 阶段53 未能挂载")

    if probe54:
        t54 = time.time()
        while time.time() - t54 < 20:
            try:
                r = json.loads(script.exports_sync.arm54())
                if not r.get("ok"):
                    log("    [p54] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed54 = True
                    log("阶段54 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p54] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p54] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed54:
            log("[!] 阶段54 未能挂载")

    armed55 = False
    if probe55:
        t55 = time.time()
        while time.time() - t55 < 20:
            try:
                r = json.loads(script.exports_sync.arm55())
                if not r.get("ok"):
                    log("    [p55] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed55 = True
                    log("阶段55 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p55] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p55] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed55:
            log("[!] 阶段55 未能挂载")

    armed56 = False
    if probe56:
        t56 = time.time()
        while time.time() - t56 < 20:
            try:
                r = json.loads(script.exports_sync.arm56())
                if not r.get("ok"):
                    log("    [p56] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed56 = True
                    log("阶段56 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p56] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p56] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed56:
            log("[!] 阶段56 未能挂载")

    armed57 = False
    if probe57:
        t57 = time.time()
        while time.time() - t57 < 20:
            try:
                r = json.loads(script.exports_sync.arm57())
                if not r.get("ok"):
                    log("    [p57] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed57 = True
                    log("阶段57 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p57] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p57] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed57:
            log("[!] 阶段57 未能挂载")

    armed58 = False
    if probe58:
        t58 = time.time()
        while time.time() - t58 < 20:
            try:
                r = json.loads(script.exports_sync.arm58())
                if not r.get("ok"):
                    log("    [p58] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed58 = True
                    log("阶段58 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p58] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p58] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed58:
            log("[!] 阶段58 未能挂载")

    armed59 = False
    if probe59:
        t59 = time.time()
        _fix59 = os.environ.get("WOR_P59_FIX", "0") == "1"
        while time.time() - t59 < 20:
            try:
                r = json.loads(script.exports_sync.arm59(_fix59))
                if not r.get("ok"):
                    log("    [p59] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed59 = True
                    log("阶段59 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p59] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p59] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed59:
            log("[!] 阶段59 未能挂载")

    armed60 = False
    if probe60:
        t60 = time.time()
        while time.time() - t60 < 20:
            try:
                r = json.loads(script.exports_sync.arm60())
                if not r.get("ok"):
                    log("    [p60] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed60 = True
                    log("阶段60 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p60] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p60] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed60:
            log("[!] 阶段60 未能挂载")

    armed61 = False
    if probe61:
        t61 = time.time()
        while time.time() - t61 < 20:
            try:
                r = json.loads(script.exports_sync.arm61())
                if not r.get("ok"):
                    log("    [p61] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed61 = True
                    log("阶段61 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p61] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p61] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed61:
            log("[!] 阶段61 未能挂载")

    armed62 = False
    if probe62:
        t62 = time.time()
        while time.time() - t62 < 20:
            try:
                r = json.loads(script.exports_sync.arm62())
                if not r.get("ok"):
                    log("    [p62] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed62 = True
                    log("阶段62 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p62] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p62] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed62:
            log("[!] 阶段62 未能挂载")

    armed63 = False
    if probe63:
        fix63 = os.environ.get("WOR_PROBE63_FIX", "1")
        pair63 = os.environ.get("WOR_PROBE63_PAIR", "0")
        t63 = time.time()
        while time.time() - t63 < 20:
            try:
                r = json.loads(script.exports_sync.arm63(fix63, pair63))
                if not r.get("ok"):
                    log("    [p63] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed63 = True
                    log("阶段63 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p63] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p63] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed63:
            log("[!] 阶段63 未能挂载")

    armed64 = False
    if probe64:
        skip64 = os.environ.get("WOR_PROBE64_SKIP", "1")
        t64 = time.time()
        while time.time() - t64 < 20:
            try:
                r = json.loads(script.exports_sync.arm64(skip64))
                if not r.get("ok"):
                    log("    [p64] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed64 = True
                    log("阶段64 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p64] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p64] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed64:
            log("[!] 阶段64 未能挂载")

    armed65 = False
    if probe65:
        t65 = time.time()
        while time.time() - t65 < 20:
            try:
                r = json.loads(script.exports_sync.arm65())
                if not r.get("ok"):
                    log("    [p65] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed65 = True
                    log("阶段65 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p65] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p65] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed65:
            log("[!] 阶段65 未能挂载")

    armed66 = False
    if probe66:
        t66 = time.time()
        while time.time() - t66 < 20:
            try:
                r = json.loads(script.exports_sync.arm66())
                if not r.get("ok"):
                    log("    [p66] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed66 = True
                    log("阶段66 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p66] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p66] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed66:
            log("[!] 阶段66 未能挂载")

    armed67 = False
    if probe67:
        fix67 = os.environ.get("WOR_PROBE67_FIX", "1")
        t67 = time.time()
        while time.time() - t67 < 20:
            try:
                r = json.loads(script.exports_sync.arm67(fix67))
                if not r.get("ok"):
                    log("    [p67] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed67 = True
                    log("阶段67 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p67] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p67] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed67:
            log("[!] 阶段67 未能挂载")

    armed68 = False
    if probe68:
        t68 = time.time()
        while time.time() - t68 < 20:
            try:
                r = json.loads(script.exports_sync.arm68())
                if not r.get("ok"):
                    log("    [p68] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed68 = True
                    log("阶段68 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p68] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p68] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed68:
            log("[!] 阶段68 未能挂载")

    armed69 = False
    if probe69:
        fix69 = os.environ.get("WOR_PROBE69_FIX", "1")
        t69 = time.time()
        while time.time() - t69 < 20:
            try:
                r = json.loads(script.exports_sync.arm69(fix69))
                if not r.get("ok"):
                    log("    [p69] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed69 = True
                    log("阶段69 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p69] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p69] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed69:
            log("[!] 阶段69 未能挂载")

    armed70 = False
    if probe70:
        t70 = time.time()
        while time.time() - t70 < 20:
            try:
                r = json.loads(script.exports_sync.arm70())
                if not r.get("ok"):
                    log("    [p70] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed70 = True
                    log("阶段70 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p70] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p70] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed70:
            log("[!] 阶段70 未能挂载")

    armed71 = False
    if probe71:
        fix71 = os.environ.get("WOR_PROBE71_FIX", "1")
        t71 = time.time()
        while time.time() - t71 < 20:
            try:
                r = json.loads(script.exports_sync.arm71(fix71))
                if not r.get("ok"):
                    log("    [p71] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed71 = True
                    log("阶段71 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p71] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p71] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed71:
            log("[!] 阶段71 未能挂载")

    armed72 = False
    if probe72:
        t72 = time.time()
        while time.time() - t72 < 20:
            try:
                r = json.loads(script.exports_sync.arm72())
                if not r.get("ok"):
                    log("    [p72] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed72 = True
                    log("阶段72 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p72] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p72] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed72:
            log("[!] 阶段72 未能挂载")

    armed73 = False
    if probe73:
        t73 = time.time()
        while time.time() - t73 < 20:
            try:
                r = json.loads(script.exports_sync.arm73())
                if not r.get("ok"):
                    log("    [p73] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed73 = True
                    log("阶段73 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p73] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p73] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed73:
            log("[!] 阶段73 未能挂载")

    armed74 = False
    if probe74:
        fix74 = os.environ.get("WOR_PROBE74_FIX", "1")
        t74 = time.time()
        while time.time() - t74 < 20:
            try:
                r = json.loads(script.exports_sync.arm74(fix74))
                if not r.get("ok"):
                    log("    [p74] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed74 = True
                    log("阶段74 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p74] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p74] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed74:
            log("[!] 阶段74 未能挂载")

    armed75 = False
    if probe75:
        fix75 = os.environ.get("WOR_PROBE75_FIX", "1")
        t75 = time.time()
        while time.time() - t75 < 20:
            try:
                r = json.loads(script.exports_sync.arm75(fix75))
                if not r.get("ok"):
                    log("    [p75] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed75 = True
                    log("阶段75 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p75] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p75] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed75:
            log("[!] 阶段75 未能挂载")

    armed76 = False
    if probe76:
        fix76 = os.environ.get("WOR_PROBE76_FIX", "1")
        t76 = time.time()
        while time.time() - t76 < 20:
            try:
                r = json.loads(script.exports_sync.arm76(fix76))
                if not r.get("ok"):
                    log("    [p76] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed76 = True
                    log("阶段76 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p76] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p76] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed76:
            log("[!] 阶段76 未能挂载")

    armed77 = False
    if probe77:
        fix77 = os.environ.get("WOR_PROBE77_FIX", "1")
        t77 = time.time()
        while time.time() - t77 < 20:
            try:
                r = json.loads(script.exports_sync.arm77(fix77))
                if not r.get("ok"):
                    log("    [p77] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed77 = True
                    log("阶段77 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p77] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p77] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed77:
            log("[!] 阶段77 未能挂载")

    armed78 = False
    if probe78:
        fix78 = os.environ.get("WOR_PROBE78_FIX", "1")
        t78 = time.time()
        while time.time() - t78 < 20:
            try:
                r = json.loads(script.exports_sync.arm78(fix78))
                if not r.get("ok"):
                    log("    [p78] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed78 = True
                    log("阶段78 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p78] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p78] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed78:
            log("[!] 阶段78 未能挂载")

    armed79 = False
    if probe79:
        t79 = time.time()
        while time.time() - t79 < 20:
            try:
                r = json.loads(script.exports_sync.arm79())
                if not r.get("ok"):
                    log("    [p79] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed79 = True
                    log("阶段79 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p79] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p79] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed79:
            log("[!] 阶段79 未能挂载")

    armed80 = False
    if probe80:
        fix80 = os.environ.get("WOR_PROBE80_FIX", "1")
        t80 = time.time()
        while time.time() - t80 < 20:
            try:
                r = json.loads(script.exports_sync.arm80(fix80))
                if not r.get("ok"):
                    log("    [p80] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed80 = True
                    log("阶段80 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p80] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p80] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed80:
            log("[!] 阶段80 未能挂载")

    armed81 = False
    if probe81:
        t81 = time.time()
        while time.time() - t81 < 20:
            try:
                r = json.loads(script.exports_sync.arm81())
                if not r.get("ok"):
                    log("    [p81] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed81 = True
                    log("阶段81 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p81] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p81] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed81:
            log("[!] 阶段81 未能挂载")

    armed82 = False
    if probe82:
        t82 = time.time()
        while time.time() - t82 < 20:
            try:
                r = json.loads(script.exports_sync.arm82())
                if not r.get("ok"):
                    log("    [p82] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed82 = True
                    log("阶段82 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p82] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p82] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed82:
            log("[!] 阶段82 未能挂载")

    if probe83:
        log("阶段83 已挂载（stacks 方法）")

    armed84 = False
    if probe84:
        t84 = time.time()
        while time.time() - t84 < 20:
            try:
                r = json.loads(script.exports_sync.arm84())
                if not r.get("ok"):
                    log("    [p84] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed84 = True
                    log("阶段84 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p84] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p84] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed84:
            log("[!] 阶段84 未能挂载")

    armed85 = False
    if probe85:
        t85 = time.time()
        while time.time() - t85 < 20:
            try:
                r = json.loads(script.exports_sync.arm85())
                if not r.get("ok"):
                    log("    [p85] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed85 = True
                    log("阶段85 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p85] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p85] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed85:
            log("[!] 阶段85 未能挂载")

    armed86 = False
    if probe86:
        fix86 = os.environ.get("WOR_PROBE86_FIX", "0")
        t86 = time.time()
        while time.time() - t86 < 20:
            try:
                r = json.loads(script.exports_sync.arm86(fix86))
                if not r.get("ok"):
                    log("    [p86] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed86 = True
                    log("阶段86 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p86] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p86] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed86:
            log("[!] 阶段86 未能挂载")

    armed87 = False
    if probe87:
        t87 = time.time()
        while time.time() - t87 < 20:
            try:
                r = json.loads(script.exports_sync.arm87())
                if not r.get("ok"):
                    log("    [p87] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed87 = True
                    log("阶段87 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p87] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p87] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed87:
            log("[!] 阶段87 未能挂载")

    armed88 = False
    if probe88:
        t88 = time.time()
        while time.time() - t88 < 20:
            try:
                r = json.loads(script.exports_sync.arm88())
                if not r.get("ok"):
                    log("    [p88] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed88 = True
                    log("阶段88 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p88] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p88] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed88:
            log("[!] 阶段88 未能挂载")

    armed89 = False
    if probe89:
        t89 = time.time()
        while time.time() - t89 < 20:
            try:
                r = json.loads(script.exports_sync.arm89())
                if not r.get("ok"):
                    log("    [p89] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed89 = True
                    log("阶段89 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p89] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p89] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed89:
            log("[!] 阶段89 未能挂载")

    armed90 = False
    if probe90:
        t90 = time.time()
        while time.time() - t90 < 20:
            try:
                r = json.loads(script.exports_sync.arm90())
                if not r.get("ok"):
                    log("    [p90] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed90 = True
                    log("阶段90 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p90] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p90] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed90:
            log("[!] 阶段90 未能挂载")

    armed91 = False
    if probe91:
        t91 = time.time()
        while time.time() - t91 < 20:
            try:
                r = json.loads(script.exports_sync.arm91())
                if not r.get("ok"):
                    log("    [p91] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed91 = True
                    log("阶段91 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p91] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p91] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed91:
            log("[!] 阶段91 未能挂载")

    armed92 = False
    if probe92:
        t92 = time.time()
        while time.time() - t92 < 20:
            try:
                r = json.loads(script.exports_sync.arm92())
                if not r.get("ok"):
                    log("    [p92] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed92 = True
                    log("阶段92 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p92] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p92] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed92:
            log("[!] 阶段92 未能挂载")

    armed93 = False
    if probe93:
        t93 = time.time()
        while time.time() - t93 < 20:
            try:
                r = json.loads(script.exports_sync.arm93())
                if not r.get("ok"):
                    log("    [p93] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed93 = True
                    log("阶段93 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p93] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p93] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed93:
            log("[!] 阶段93 未能挂载")

    armed94 = False
    if probe94:
        t94 = time.time()
        while time.time() - t94 < 20:
            try:
                r = json.loads(script.exports_sync.arm94())
                if not r.get("ok"):
                    log("    [p94] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed94 = True
                    log("阶段94 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p94] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p94] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed94:
            log("[!] 阶段94 未能挂载")

    armed95 = False
    if probe95:
        t95 = time.time()
        while time.time() - t95 < 20:
            try:
                r = json.loads(script.exports_sync.arm95())
                if not r.get("ok"):
                    log("    [p95] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed95 = True
                    log("阶段95 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p95] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p95] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed95:
            log("[!] 阶段95 未能挂载")

    armed96 = False
    if probe96:
        fix96 = os.environ.get("WOR_PROBE96_FIX", "1")
        t96 = time.time()
        while time.time() - t96 < 20:
            try:
                r = json.loads(script.exports_sync.arm96(fix96))
                if not r.get("ok"):
                    log("    [p96] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed96 = True
                    log("阶段96 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p96] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p96] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed96:
            log("[!] 阶段96 未能挂载")

    armed97 = False
    if probe97:
        t97 = time.time()
        while time.time() - t97 < 20:
            try:
                r = json.loads(script.exports_sync.arm97())
                if not r.get("ok"):
                    log("    [p97] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed97 = True
                    log("阶段97 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p97] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p97] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed97:
            log("[!] 阶段97 未能挂载")

    armed98 = False
    if probe98:
        t98 = time.time()
        while time.time() - t98 < 20:
            try:
                r = json.loads(script.exports_sync.arm98())
                if not r.get("ok"):
                    log("    [p98] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed98 = True
                    log("阶段98 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p98] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p98] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed98:
            log("[!] 阶段98 未能挂载")

    armed99 = False
    if probe99:
        t99 = time.time()
        while time.time() - t99 < 20:
            try:
                r = json.loads(script.exports_sync.arm99())
                if not r.get("ok"):
                    log("    [p99] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed99 = True
                    log("阶段99 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p99] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p99] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed99:
            log("[!] 阶段99 未能挂载")

    armed101 = False
    if probe101:
        t101 = time.time()
        while time.time() - t101 < 20:
            try:
                r = json.loads(script.exports_sync.arm101())
                if not r.get("ok"):
                    log("    [p101] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed101 = True
                    log("阶段101 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p101] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p101] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed101:
            log("[!] 阶段101 未能挂载")

    armed102 = False
    if probe102:
        t102 = time.time()
        while time.time() - t102 < 20:
            try:
                r = json.loads(script.exports_sync.arm102())
                if not r.get("ok"):
                    log("    [p102] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed102 = True
                    log("阶段102 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p102] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p102] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed102:
            log("[!] 阶段102 未能挂载")

    armed103 = False
    if probe103:
        fix103 = os.environ.get("WOR_PROBE103_FIX", "1")
        t103 = time.time()
        while time.time() - t103 < 20:
            try:
                r = json.loads(script.exports_sync.arm103(fix103))
                if not r.get("ok"):
                    log("    [p103] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed103 = True
                    log("阶段103 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p103] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p103] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed103:
            log("[!] 阶段103 未能挂载")

    armed104 = False
    if probe104:
        t104 = time.time()
        while time.time() - t104 < 20:
            try:
                r = json.loads(script.exports_sync.arm104())
                if not r.get("ok"):
                    log("    [p104] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed104 = True
                    log("阶段104 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p104] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p104] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed104:
            log("[!] 阶段104 未能挂载")

    armed105 = False
    if probe105:
        t105 = time.time()
        while time.time() - t105 < 20:
            try:
                r = json.loads(script.exports_sync.arm105())
                if not r.get("ok"):
                    log("    [p105] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed105 = True
                    log("阶段105 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p105] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p105] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed105:
            log("[!] 阶段105 未能挂载")

    armed106 = False
    if probe106:
        t106 = time.time()
        while time.time() - t106 < 20:
            try:
                r = json.loads(script.exports_sync.arm106())
                if not r.get("ok"):
                    log("    [p106] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed106 = True
                    log("阶段106 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p106] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p106] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed106:
            log("[!] 阶段106 未能挂载")

    armed107 = False
    if probe107:
        fix107 = os.environ.get("WOR_PROBE107_FIX", "1")
        t107 = time.time()
        while time.time() - t107 < 20:
            try:
                r = json.loads(script.exports_sync.arm107(fix107))
                if not r.get("ok"):
                    log("    [p107] arm 失败: %s" % r.get("note"))
                if r.get("ok"):
                    armed107 = True
                    log("阶段107 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p107] " + json.dumps(it, ensure_ascii=False))
                    break
            except Exception as e:
                log("    [p107] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed107:
            log("[!] 阶段107 未能挂载")

    armed108 = False
    if probe108:
        t108 = time.time()
        while time.time() - t108 < 20:
            try:
                r = json.loads(script.exports_sync.arm108())
                if r.get("ok"):
                    armed108 = True
                    log("阶段108 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p108] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p108] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p108] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed108:
            log("[!] 阶段108 未能挂载")

    armed109 = False
    if probe109:
        t109 = time.time()
        while time.time() - t109 < 20:
            try:
                r = json.loads(script.exports_sync.arm109())
                if r.get("ok"):
                    armed109 = True
                    log("阶段109 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p109] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p109] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p109] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed109:
            log("[!] 阶段109 未能挂载")

    armed110 = False
    if probe110:
        t110 = time.time()
        while time.time() - t110 < 20:
            try:
                r = json.loads(script.exports_sync.arm110())
                if r.get("ok"):
                    armed110 = True
                    log("阶段110 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p110] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p110] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p110] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed110:
            log("[!] 阶段110 未能挂载")

    armed111 = False
    if probe111:
        t111 = time.time()
        while time.time() - t111 < 20:
            try:
                r = json.loads(script.exports_sync.arm111())
                if r.get("ok"):
                    armed111 = True
                    log("阶段111 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p111] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p111] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p111] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed111:
            log("[!] 阶段111 未能挂载")

    armed112 = False
    if probe112:
        t112 = time.time()
        while time.time() - t112 < 20:
            try:
                r = json.loads(script.exports_sync.arm112())
                if r.get("ok"):
                    armed112 = True
                    log("阶段112 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p112] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p112] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p112] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed112:
            log("[!] 阶段112 未能挂载")

    armed113 = False
    if probe113:
        t113 = time.time()
        while time.time() - t113 < 20:
            try:
                r = json.loads(script.exports_sync.arm113())
                if r.get("ok"):
                    armed113 = True
                    log("阶段113 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p113] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p113] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p113] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed113:
            log("[!] 阶段113 未能挂载")

    armed114 = False
    if probe114:
        t114 = time.time()
        while time.time() - t114 < 20:
            try:
                r = json.loads(script.exports_sync.arm114())
                if r.get("ok"):
                    armed114 = True
                    log("阶段114 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p114] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p114] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p114] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed114:
            log("[!] 阶段114 未能挂载")

    armed115 = False
    if probe115:
        t115 = time.time()
        while time.time() - t115 < 20:
            try:
                r = json.loads(script.exports_sync.arm115())
                if r.get("ok"):
                    armed115 = True
                    log("阶段115 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p115] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p115] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p115] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed115:
            log("[!] 阶段115 未能挂载")

    armed116 = False
    if probe116:
        half116 = os.environ.get("WOR_P116_HALF", "A")
        t116 = time.time()
        while time.time() - t116 < 20:
            try:
                r = json.loads(script.exports_sync.arm116(half116))
                if r.get("ok"):
                    armed116 = True
                    log("阶段116 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p116] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p116] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p116] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed116:
            log("[!] 阶段116 未能挂载")

    armed117 = False
    if probe117:
        t117 = time.time()
        while time.time() - t117 < 20:
            try:
                r = json.loads(script.exports_sync.arm117())
                if r.get("ok"):
                    armed117 = True
                    log("阶段117 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p117] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p117] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p117] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed117:
            log("[!] 阶段117 未能挂载")

    armed118 = False
    if probe118:
        t118 = time.time()
        while time.time() - t118 < 20:
            try:
                r = json.loads(script.exports_sync.arm118())
                if r.get("ok"):
                    armed118 = True
                    log("阶段118 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p118] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p118] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p118] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed118:
            log("[!] 阶段118 未能挂载")

    armed119 = False
    if probe119:
        t119 = time.time()
        while time.time() - t119 < 20:
            try:
                r = json.loads(script.exports_sync.arm119())
                if r.get("ok"):
                    armed119 = True
                    log("阶段119 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p119] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p119] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p119] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed119:
            log("[!] 阶段119 未能挂载")

    armed120 = False
    if probe120:
        t120 = time.time()
        while time.time() - t120 < 20:
            try:
                r = json.loads(script.exports_sync.arm120())
                if r.get("ok"):
                    armed120 = True
                    log("阶段120 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p120] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p120] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p120] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed120:
            log("[!] 阶段120 未能挂载")

    armed121 = False
    if probe121:
        t121 = time.time()
        while time.time() - t121 < 20:
            try:
                r = json.loads(script.exports_sync.arm121())
                if r.get("ok"):
                    armed121 = True
                    log("阶段121 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p121] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p121] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p121] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed121:
            log("[!] 阶段121 未能挂载")

    armed122 = False
    if probe122:
        t122 = time.time()
        while time.time() - t122 < 20:
            try:
                r = json.loads(script.exports_sync.arm122())
                if r.get("ok"):
                    armed122 = True
                    log("阶段122 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p122] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p122] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p122] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed122:
            log("[!] 阶段122 未能挂载")

    armed123 = False
    if probe123:
        t123 = time.time()
        while time.time() - t123 < 20:
            try:
                r = json.loads(script.exports_sync.arm123())
                if r.get("ok"):
                    armed123 = True
                    log("阶段123 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p123] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p123] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p123] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed123:
            log("[!] 阶段123 未能挂载")

    armed124 = False
    if probe124:
        t124 = time.time()
        while time.time() - t124 < 20:
            try:
                r = json.loads(script.exports_sync.arm124())
                if r.get("ok"):
                    armed124 = True
                    log("阶段124 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p124] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p124] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p124] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed124:
            log("[!] 阶段124 未能挂载")

    armed125 = False
    if probe125:
        t125 = time.time()
        while time.time() - t125 < 20:
            try:
                r = json.loads(script.exports_sync.arm125())
                if r.get("ok"):
                    armed125 = True
                    log("阶段125 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p125] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p125] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p125] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed125:
            log("[!] 阶段125 未能挂载")

    armed126 = False
    if probe126:
        t126 = time.time()
        while time.time() - t126 < 20:
            try:
                r = json.loads(script.exports_sync.arm126())
                if r.get("ok"):
                    armed126 = True
                    log("阶段126 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p126] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p126] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p126] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed126:
            log("[!] 阶段126 未能挂载")

    armed127 = False
    if probe127:
        t127 = time.time()
        while time.time() - t127 < 20:
            try:
                r = json.loads(script.exports_sync.arm127())
                if r.get("ok"):
                    armed127 = True
                    log("阶段127 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p127] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p127] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p127] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed127:
            log("[!] 阶段127 未能挂载")

    armed128 = False
    if probe128:
        t128 = time.time()
        while time.time() - t128 < 20:
            try:
                r = json.loads(script.exports_sync.arm128())
                if r.get("ok"):
                    armed128 = True
                    log("阶段128 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p128] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p128] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p128] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed128:
            log("[!] 阶段128 未能挂载")

    armed129 = False
    if probe129:
        iv129 = os.environ.get("WOR_ESK_INTERVAL", "1")
        t129 = time.time()
        while time.time() - t129 < 20:
            try:
                r = json.loads(script.exports_sync.arm129(iv129))
                if r.get("ok"):
                    armed129 = True
                    log("阶段129 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p129] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p129] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p129] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed129:
            log("[!] 阶段129 未能挂载")

    armed130 = False
    if probe130:
        t130 = time.time()
        while time.time() - t130 < 20:
            try:
                r = json.loads(script.exports_sync.arm130())
                if r.get("ok"):
                    armed130 = True
                    log("阶段130 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p130] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p130] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p130] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed130:
            log("[!] 阶段130 未能挂载")

    armed131 = False
    if probe131:
        t131 = time.time()
        while time.time() - t131 < 20:
            try:
                r = json.loads(script.exports_sync.arm131())
                if r.get("ok"):
                    armed131 = True
                    log("阶段131 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p131] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p131] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p131] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed131:
            log("[!] 阶段131 未能挂载")

    armed132 = False
    if probe132:
        t132 = time.time()
        while time.time() - t132 < 20:
            try:
                r = json.loads(script.exports_sync.arm132())
                if r.get("ok"):
                    armed132 = True
                    log("阶段132 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p132] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p132] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p132] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed132:
            log("[!] 阶段132 未能挂载")

    armed133 = False
    if probe133:
        t133 = time.time()
        while time.time() - t133 < 20:
            try:
                r = json.loads(script.exports_sync.arm133())
                if r.get("ok"):
                    armed133 = True
                    log("阶段133 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p133] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p133] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p133] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed133:
            log("[!] 阶段133 未能挂载")

    armed134 = False
    if probe134:
        t134 = time.time()
        while time.time() - t134 < 20:
            try:
                r = json.loads(script.exports_sync.arm134())
                if r.get("ok"):
                    armed134 = True
                    log("阶段134 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p134] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p134] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p134] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed134:
            log("[!] 阶段134 未能挂载")

    armed135 = False
    if probe135:
        t135 = time.time()
        while time.time() - t135 < 20:
            try:
                r = json.loads(script.exports_sync.arm135())
                if r.get("ok"):
                    armed135 = True
                    log("阶段135 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p135] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p135] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p135] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed135:
            log("[!] 阶段135 未能挂载")

    armed136 = False
    if probe136:
        fix136 = os.environ.get("WOR_FIX_NCS", "1")
        t136 = time.time()
        while time.time() - t136 < 20:
            try:
                r = json.loads(script.exports_sync.arm136(fix136))
                if r.get("ok"):
                    armed136 = True
                    log("阶段136 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p136] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p136] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p136] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed136:
            log("[!] 阶段136 未能挂载")

    armed137 = False
    if probe137:
        t137 = time.time()
        while time.time() - t137 < 20:
            try:
                r = json.loads(script.exports_sync.arm137())
                if r.get("ok"):
                    armed137 = True
                    log("阶段137 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p137] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p137] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p137] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed137:
            log("[!] 阶段137 未能挂载")

    armed138 = False
    if probe138:
        t138 = time.time()
        while time.time() - t138 < 20:
            try:
                r = json.loads(script.exports_sync.arm138())
                if r.get("ok"):
                    armed138 = True
                    log("阶段138 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p138] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p138] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p138] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed138:
            log("[!] 阶段138 未能挂载")

    armed139 = False
    if probe139:
        t139 = time.time()
        while time.time() - t139 < 20:
            try:
                r = json.loads(script.exports_sync.arm139())
                if r.get("ok"):
                    armed139 = True
                    log("阶段139 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p139] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p139] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p139] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed139:
            log("[!] 阶段139 未能挂载")

    armed140 = False
    if probe140:
        t140 = time.time()
        while time.time() - t140 < 20:
            try:
                r = json.loads(script.exports_sync.arm140())
                if r.get("ok"):
                    armed140 = True
                    log("阶段140 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p140] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p140] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p140] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed140:
            log("[!] 阶段140 未能挂载")

    armed141 = False
    if probe141:
        t141 = time.time()
        while time.time() - t141 < 20:
            try:
                r = json.loads(script.exports_sync.arm141())
                if r.get("ok"):
                    armed141 = True
                    log("阶段141 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p141] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p141] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p141] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed141:
            log("[!] 阶段141 未能挂载")

    armed143 = False
    if probe143:
        t143 = time.time()
        while time.time() - t143 < 20:
            try:
                r = json.loads(script.exports_sync.arm143(
                    os.environ.get("WOR_FIX143", "0")))
                if r.get("ok"):
                    armed143 = True
                    log("阶段143 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p143] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p143] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p143] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed143:
            log("[!] 阶段143 未能挂载")

    armed144 = False
    if probe144:
        t144 = time.time()
        while time.time() - t144 < 20:
            try:
                r = json.loads(script.exports_sync.arm144())
                if r.get("ok"):
                    armed144 = True
                    log("阶段144 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p144] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p144] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p144] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed144:
            log("[!] 阶段144 未能挂载")

    armed145 = False
    if probe145:
        t145 = time.time()
        while time.time() - t145 < 20:
            try:
                r = json.loads(script.exports_sync.arm145())
                if r.get("ok"):
                    armed145 = True
                    log("阶段145 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p145] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p145] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p145] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed145:
            log("[!] 阶段145 未能挂载")

    armed146 = False
    if probe146:
        t146 = time.time()
        while time.time() - t146 < 20:
            try:
                r = json.loads(script.exports_sync.arm146())
                if r.get("ok"):
                    armed146 = True
                    log("阶段146 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p146] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p146] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p146] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed146:
            log("[!] 阶段146 未能挂载")

    armed147 = False
    if probe147:
        t147 = time.time()
        while time.time() - t147 < 20:
            try:
                r = json.loads(script.exports_sync.arm147())
                if r.get("ok"):
                    armed147 = True
                    log("阶段147 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p147] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p147] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p147] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed147:
            log("[!] 阶段147 未能挂载")

    armed148 = False
    if probe148:
        t148 = time.time()
        while time.time() - t148 < 20:
            try:
                r = json.loads(script.exports_sync.arm148())
                if r.get("ok"):
                    armed148 = True
                    log("阶段148 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p148] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p148] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p148] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed148:
            log("[!] 阶段148 未能挂载")

    armed149 = False
    if probe149:
        t149 = time.time()
        while time.time() - t149 < 20:
            try:
                r = json.loads(script.exports_sync.arm149())
                if r.get("ok"):
                    armed149 = True
                    log("阶段149 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p149] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p149] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p149] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed149:
            log("[!] 阶段149 未能挂载")

    armed150 = False
    if probe150:
        t150 = time.time()
        while time.time() - t150 < 20:
            try:
                r = json.loads(script.exports_sync.arm150())
                if r.get("ok"):
                    armed150 = True
                    log("阶段150 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p150] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p150] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p150] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed150:
            log("[!] 阶段150 未能挂载")

    armed151 = False
    if probe151:
        t151 = time.time()
        while time.time() - t151 < 20:
            try:
                r = json.loads(script.exports_sync.arm151())
                if r.get("ok"):
                    armed151 = True
                    log("阶段151 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p151] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p151] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p151] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed151:
            log("[!] 阶段151 未能挂载")

    armed152 = False
    if probe152:
        t152 = time.time()
        while time.time() - t152 < 20:
            try:
                r = json.loads(script.exports_sync.arm152())
                if r.get("ok"):
                    armed152 = True
                    log("阶段152 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p152] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p152] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p152] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed152:
            log("[!] 阶段152 未能挂载")

    armed153 = False
    if probe153:
        t153 = time.time()
        while time.time() - t153 < 20:
            try:
                r = json.loads(script.exports_sync.arm153())
                if r.get("ok"):
                    armed153 = True
                    log("阶段153 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p153] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p153] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p153] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed153:
            log("[!] 阶段153 未能挂载")

    armed154 = False
    if probe154:
        t154 = time.time()
        while time.time() - t154 < 20:
            try:
                r = json.loads(script.exports_sync.arm154())
                if r.get("ok"):
                    armed154 = True
                    log("阶段154 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p154] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p154] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p154] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed154:
            log("[!] 阶段154 未能挂载")

    armed167 = False
    if probe167:
        t167 = time.time()
        while time.time() - t167 < 20:
            try:
                r = json.loads(script.exports_sync.arm167())
                if r.get("ok"):
                    armed167 = True
                    log("阶段167 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p167] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p167] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p167] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed167:
            log("[!] 阶段167 未能挂载")

    armed168 = False
    if probe168:
        t168 = time.time()
        while time.time() - t168 < 20:
            try:
                r = json.loads(script.exports_sync.arm168())
                if r.get("ok"):
                    armed168 = True
                    log("阶段168 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p168] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p168] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p168] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed168:
            log("[!] 阶段168 未能挂载")

    armed173 = False
    if probe173:
        t173 = time.time()
        while time.time() - t173 < 20:
            try:
                r = json.loads(script.exports_sync.arm173())
                if r.get("ok"):
                    armed173 = True
                    log("阶段173 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p173] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p173] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p173] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed173:
            log("[!] 阶段173 未能挂载")

    armed184 = False
    if probe184:
        t184 = time.time()
        while time.time() - t184 < 20:
            try:
                r = json.loads(script.exports_sync.arm184())
                if r.get("ok"):
                    armed184 = True
                    log("阶段184 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p184] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p184] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p184] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed184:
            log("[!] 阶段184 未能挂载")

    armed188 = False
    if probe188:
        t188 = time.time()
        while time.time() - t188 < 20:
            try:
                r = json.loads(script.exports_sync.arm188())
                if r.get("ok"):
                    armed188 = True
                    log("阶段188 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p188] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p188] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p188] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed188:
            log("[!] 阶段188 未能挂载")

    armed190 = False
    if probe190:
        t190 = time.time()
        while time.time() - t190 < 20:
            try:
                r = json.loads(script.exports_sync.arm190())
                if r.get("ok"):
                    armed190 = True
                    log("阶段190 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p190] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p190] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p190] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed190:
            log("[!] 阶段190 未能挂载")

    armed191 = False
    if probe191:
        t191 = time.time()
        while time.time() - t191 < 20:
            try:
                r = json.loads(script.exports_sync.arm191())
                if r.get("ok"):
                    armed191 = True
                    log("阶段191 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p191] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p191] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p191] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed191:
            log("[!] 阶段191 未能挂载")

    armed193 = False
    if probe193:
        t193 = time.time()
        while time.time() - t193 < 20:
            try:
                r = json.loads(script.exports_sync.arm193())
                if r.get("ok"):
                    armed193 = True
                    log("阶段193 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p193] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p193] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p193] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed193:
            log("[!] 阶段193 未能挂载")

    armed194 = False
    if probe194:
        t194 = time.time()
        while time.time() - t194 < 20:
            try:
                r = json.loads(script.exports_sync.arm194())
                if r.get("ok"):
                    armed194 = True
                    log("阶段194 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p194] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p194] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p194] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed194:
            log("[!] 阶段194 未能挂载")

    armed195 = False
    if probe195:
        t195 = time.time()
        while time.time() - t195 < 20:
            try:
                r = json.loads(script.exports_sync.arm195())
                if r.get("ok"):
                    armed195 = True
                    log("阶段195 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p195] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p195] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p195] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed195:
            log("[!] 阶段195 未能挂载")

    armed196 = False
    if probe196:
        t196 = time.time()
        while time.time() - t196 < 20:
            try:
                r = json.loads(script.exports_sync.arm196())
                if r.get("ok"):
                    armed196 = True
                    log("阶段196 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p196] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p196] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p196] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed196:
            log("[!] 阶段196 未能挂载")

    armed197 = False
    if probe197:
        t197 = time.time()
        while time.time() - t197 < 20:
            try:
                r = json.loads(script.exports_sync.arm197())
                if r.get("ok"):
                    armed197 = True
                    log("阶段197 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p197] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p197] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p197] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed197:
            log("[!] 阶段197 未能挂载")

    armed198 = False
    if probe198:
        t198 = time.time()
        while time.time() - t198 < 20:
            try:
                r = json.loads(script.exports_sync.arm198())
                if r.get("ok"):
                    armed198 = True
                    log("阶段198 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p198] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p198] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p198] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed198:
            log("[!] 阶段198 未能挂载")

    armed199 = False
    if probe199:
        t199 = time.time()
        while time.time() - t199 < 20:
            try:
                r = json.loads(script.exports_sync.arm199())
                if r.get("ok"):
                    armed199 = True
                    log("阶段199 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p199] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p199] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p199] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed199:
            log("[!] 阶段199 未能挂载")

    armed203 = False
    if probe203:
        t203 = time.time()
        while time.time() - t203 < 20:
            try:
                r = json.loads(script.exports_sync.arm203())
                if r.get("ok"):
                    armed203 = True
                    log("阶段203 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p203] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p203] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p203] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed203:
            log("[!] 阶段203 未能挂载")

    armed207 = False
    if probe207:
        t207 = time.time()
        while time.time() - t207 < 20:
            try:
                r = json.loads(script.exports_sync.arm207())
                if r.get("ok"):
                    armed207 = True
                    log("阶段207 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p207] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p207] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p207] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed207:
            log("[!] 阶段207 未能挂载")

    armed208 = False
    if probe208:
        t208 = time.time()
        while time.time() - t208 < 20:
            try:
                r = json.loads(script.exports_sync.arm208())
                if r.get("ok"):
                    armed208 = True
                    log("阶段208 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p208] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p208] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p208] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed208:
            log("[!] 阶段208 未能挂载")

    armed209 = False
    if probe209:
        t209 = time.time()
        while time.time() - t209 < 20:
            try:
                r = json.loads(script.exports_sync.arm209())
                if r.get("ok"):
                    armed209 = True
                    log("阶段209 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p209] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p209] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p209] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed209:
            log("[!] 阶段209 未能挂载")

    armed210 = False
    if probe210:
        t210 = time.time()
        while time.time() - t210 < 20:
            try:
                r = json.loads(script.exports_sync.arm210())
                if r.get("ok"):
                    armed210 = True
                    log("阶段210 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p210] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p210] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p210] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed210:
            log("[!] 阶段210 未能挂载")

    armed211 = False
    if probe211:
        t211 = time.time()
        while time.time() - t211 < 20:
            try:
                r = json.loads(script.exports_sync.arm211())
                if r.get("ok"):
                    armed211 = True
                    log("阶段211 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p211] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p211] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p211] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed211:
            log("[!] 阶段211 未能挂载")

    armed214 = False
    if probe214:
        t214 = time.time()
        while time.time() - t214 < 20:
            try:
                r = json.loads(script.exports_sync.arm214())
                if r.get("ok"):
                    armed214 = True
                    log("阶段214 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p214] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p214] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p214] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed214:
            log("[!] 阶段214 未能挂载")

    armed215 = False
    if probe215:
        t215 = time.time()
        while time.time() - t215 < 20:
            try:
                r = json.loads(script.exports_sync.arm215())
                if r.get("ok"):
                    armed215 = True
                    log("阶段215 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p215] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p215] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p215] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed215:
            log("[!] 阶段215 未能挂载")

    armed216 = False
    if probe216:
        t216 = time.time()
        while time.time() - t216 < 20:
            try:
                r = json.loads(script.exports_sync.arm216())
                if r.get("ok"):
                    armed216 = True
                    log("阶段216 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p216] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p216] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p216] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed216:
            log("[!] 阶段216 未能挂载")

    armed217 = False
    if probe217:
        t217 = time.time()
        while time.time() - t217 < 20:
            try:
                r = json.loads(script.exports_sync.arm217())
                if r.get("ok"):
                    armed217 = True
                    log("阶段217 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p217] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p217] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p217] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed217:
            log("[!] 阶段217 未能挂载")

    armed218 = False
    if probe218:
        t218 = time.time()
        while time.time() - t218 < 20:
            try:
                r = json.loads(script.exports_sync.arm218())
                if r.get("ok"):
                    armed218 = True
                    log("阶段218 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p218] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p218] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p218] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed218:
            log("[!] 阶段218 未能挂载")

    armed219 = False
    if probe219:
        t219 = time.time()
        while time.time() - t219 < 20:
            try:
                r = json.loads(script.exports_sync.arm219())
                if r.get("ok"):
                    armed219 = True
                    log("阶段219 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p219] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p219] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p219] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed219:
            log("[!] 阶段219 未能挂载")

    armed223 = False
    if probe223:
        t223 = time.time()
        while time.time() - t223 < 20:
            try:
                r = json.loads(script.exports_sync.arm223())
                if r.get("ok"):
                    armed223 = True
                    log("阶段223 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p223] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p223] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p223] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed223:
            log("[!] 阶段223 未能挂载")

    armed227 = False
    if probe227:
        t227 = time.time()
        while time.time() - t227 < 20:
            try:
                r = json.loads(script.exports_sync.arm227())
                if r.get("ok"):
                    armed227 = True
                    log("阶段227 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p227] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p227] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p227] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed227:
            log("[!] 阶段227 未能挂载")

    armed229 = False
    if probe229:
        t229 = time.time()
        while time.time() - t229 < 20:
            try:
                r = json.loads(script.exports_sync.arm229())
                if r.get("ok"):
                    armed229 = True
                    log("阶段229 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p229] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p229] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p229] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed229:
            log("[!] 阶段229 未能挂载")

    armed230 = False
    if probe230:
        t230 = time.time()
        while time.time() - t230 < 20:
            try:
                r = json.loads(script.exports_sync.arm230())
                if r.get("ok"):
                    armed230 = True
                    log("阶段230 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p230] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p230] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p230] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed230:
            log("[!] 阶段230 未能挂载")

    armed231 = False
    if probe231:
        t231 = time.time()
        while time.time() - t231 < 20:
            try:
                r = json.loads(script.exports_sync.arm231())
                if r.get("ok"):
                    armed231 = True
                    log("阶段231 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p231] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p231] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p231] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed231:
            log("[!] 阶段231 未能挂载")

    armed232 = False
    if probe232:
        t232 = time.time()
        while time.time() - t232 < 20:
            try:
                r = json.loads(script.exports_sync.arm232())
                if r.get("ok"):
                    armed232 = True
                    log("阶段232 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p232] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p232] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p232] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed232:
            log("[!] 阶段232 未能挂载")

    armed234 = False
    if probe234:
        t234 = time.time()
        while time.time() - t234 < 20:
            try:
                r = json.loads(script.exports_sync.arm234())
                if r.get("ok"):
                    armed234 = True
                    log("阶段234 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p234] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p234] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p234] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed234:
            log("[!] 阶段234 未能挂载")

    armed240 = False
    if probe240:
        t240 = time.time()
        while time.time() - t240 < 20:
            try:
                r = json.loads(script.exports_sync.arm240())
                if r.get("ok"):
                    armed240 = True
                    log("阶段240 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p240] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p240] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p240] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed240:
            log("[!] 阶段240 未能挂载")

    armed241 = False
    if probe241:
        t241 = time.time()
        while time.time() - t241 < 20:
            try:
                r = json.loads(script.exports_sync.arm241())
                if r.get("ok"):
                    armed241 = True
                    log("阶段241 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p241] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p241] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p241] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed241:
            log("[!] 阶段241 未能挂载")

    armed242 = False
    if probe242:
        t242 = time.time()
        while time.time() - t242 < 20:
            try:
                r = json.loads(script.exports_sync.arm242())
                if r.get("ok"):
                    armed242 = True
                    log("阶段242 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p242] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p242] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p242] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed242:
            log("[!] 阶段242 未能挂载")

    armed244 = False
    if probe244:
        t244 = time.time()
        while time.time() - t244 < 20:
            try:
                r = json.loads(script.exports_sync.arm244())
                if r.get("ok"):
                    armed244 = True
                    log("阶段244 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p244] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p244] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p244] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed244:
            log("[!] 阶段244 未能挂载")

    armed245 = False
    if probe245:
        t245 = time.time()
        while time.time() - t245 < 20:
            try:
                r = json.loads(script.exports_sync.arm245())
                if r.get("ok"):
                    armed245 = True
                    log("阶段245 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p245] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p245] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p245] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed245:
            log("[!] 阶段245 未能挂载")

    armed250 = False
    if probe250:
        t250 = time.time()
        while time.time() - t250 < 20:
            try:
                r = json.loads(script.exports_sync.arm250())
                if r.get("ok"):
                    armed250 = True
                    log("阶段250 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p250] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p250] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p250] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed250:
            log("[!] 阶段250 未能挂载")

    armed258 = False
    if probe258:
        t258 = time.time()
        while time.time() - t258 < 20:
            try:
                r = json.loads(script.exports_sync.arm258())
                if r.get("ok"):
                    armed258 = True
                    log("阶段258 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p258] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p258] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p258] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed258:
            log("[!] 阶段258 未能挂载")

    armed274 = False
    if probe274:
        t274 = time.time()
        while time.time() - t274 < 20:
            try:
                r = json.loads(script.exports_sync.arm274())
                if r.get("ok"):
                    armed274 = True
                    log("阶段274 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p274] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p274] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p274] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed274:
            log("[!] 阶段274 未能挂载")

    armed283 = False
    if probe283:
        t283 = time.time()
        while time.time() - t283 < 20:
            try:
                r = json.loads(script.exports_sync.arm283())
                if r.get("ok"):
                    armed283 = True
                    log("阶段283 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p283] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p283] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p283] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed283:
            log("[!] 阶段283 未能挂载")

    armed286 = False
    if probe286:
        t286 = time.time()
        while time.time() - t286 < 20:
            try:
                r = json.loads(script.exports_sync.arm286())
                if r.get("ok"):
                    armed286 = True
                    log("阶段286 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p286] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p286] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p286] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed286:
            log("[!] 阶段286 未能挂载")

    armed291 = False
    if probe291:
        t291 = time.time()
        while time.time() - t291 < 20:
            try:
                r = json.loads(script.exports_sync.arm291())
                if r.get("ok"):
                    armed291 = True
                    log("阶段291 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p291] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p291] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p291] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed291:
            log("[!] 阶段291 未能挂载")

    armed292 = False
    if probe292:
        t292 = time.time()
        while time.time() - t292 < 20:
            try:
                r = json.loads(script.exports_sync.arm292())
                if r.get("ok"):
                    armed292 = True
                    log("阶段292 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p292] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p292] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p292] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed292:
            log("[!] 阶段292 未能挂载")

    armed294 = False
    if probe294:
        t294 = time.time()
        while time.time() - t294 < 20:
            try:
                r = json.loads(script.exports_sync.arm294())
                if r.get("ok"):
                    armed294 = True
                    log("阶段294 已挂载: %s" % r.get("note"))
                    break
                log("    [p294] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p294] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed294:
            log("[!] 阶段294 未能挂载")

    armed142 = False
    if probe142:
        t142 = time.time()
        while time.time() - t142 < 20:
            try:
                r = json.loads(script.exports_sync.arm142())
                if r.get("ok"):
                    armed142 = True
                    log("阶段142 已挂载: %s" % r.get("note"))
                    for it in (r.get("log") or []):
                        log("    [p142] " + json.dumps(it, ensure_ascii=False))
                    break
                log("    [p142] arm 失败: %s" % r.get("note"))
            except Exception as e:
                log("    [p142] arm 异常: %s" % e)
            time.sleep(0.4)
        if not armed142:
            log("[!] 阶段142 未能挂载")

    log("运行中，Ctrl+C 结束")
    seen6 = 0
    try:
        while True:
            time.sleep(0.25)
            if armed:
                try:
                    d = json.loads(script.exports_sync.dump6())
                    items = d.get("log") or []
                    # 持续输出：只打印新增条目，避免 dumped 一次性截断后续事件
                    for it in items[seen6:]:
                        log("    [Rsp] " + json.dumps(it, ensure_ascii=False))
                    seen6 = max(seen6, len(items))
                except Exception:
                    pass
            if armed10:
                try:
                    d = json.loads(script.exports_sync.drain10())
                    for it in (d.get("log") or []):
                        emit10(it)
                except Exception:
                    pass
            if armed11:
                try:
                    d = json.loads(script.exports_sync.drain11())
                    for it in (d.get("log") or []):
                        log("    [p11] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed12:
                try:
                    d = json.loads(script.exports_sync.drain12())
                    for it in (d.get("log") or []):
                        emit12(it)
                    for h in (d.get("heap") or []):
                        log("    [p12] HEAP " + h)
                except Exception:
                    pass
            if armed13:
                try:
                    d = json.loads(script.exports_sync.drain13())
                    for it in (d.get("log") or []):
                        emit13(it)
                except Exception:
                    pass
            if armed14:
                try:
                    d = json.loads(script.exports_sync.drain14())
                    for it in (d.get("log") or []):
                        log("    [p14] %7dms %s" % (it.get("t",0), json.dumps(
                            {x: it[x] for x in it if x not in ("k","t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed15:
                try:
                    d = json.loads(script.exports_sync.drain15())
                    for it in (d.get("log") or []):
                        log("    [p15] %7dms %s" % (it.get("t",0), json.dumps(
                            {x: it[x] for x in it if x not in ("k","t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed16:
                try:
                    d = json.loads(script.exports_sync.drain16())
                    for it in (d.get("log") or []):
                        log("    [p16] %7dms %s" % (it.get("t",0), json.dumps(
                            {x: it[x] for x in it if x not in ("k","t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed17:
                try:
                    d = json.loads(script.exports_sync.drain17())
                    for it in (d.get("log") or []):
                        emit17(it)
                except Exception:
                    pass
            if armed18:
                try:
                    d = json.loads(script.exports_sync.drain18())
                    for it in (d.get("log") or []):
                        log("    [p18] %7dms %s" % (it.get("t",0), json.dumps(
                            {x: it[x] for x in it if x not in ("k","t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed20:
                try:
                    d = json.loads(script.exports_sync.drain20())
                    for it in (d.get("log") or []):
                        log("    [p20] %7dms %s" % (it.get("t",0), json.dumps(
                            {x: it[x] for x in it if x not in ("k","t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed21:
                try:
                    d = json.loads(script.exports_sync.drain21())
                    for it in (d.get("log") or []):
                        log("    [p21] %7dms %s" % (it.get("t",0), json.dumps(
                            {x: it[x] for x in it if x not in ("k","t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed22:
                try:
                    d = json.loads(script.exports_sync.drain22())
                    for it in (d.get("log") or []):
                        log("    [p22] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed23:
                try:
                    d = json.loads(script.exports_sync.drain23())
                    for it in (d.get("log") or []):
                        log("    [p23] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed24:
                try:
                    d = json.loads(script.exports_sync.drain24())
                    for it in (d.get("log") or []):
                        log("    [p24] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed26:
                try:
                    d = json.loads(script.exports_sync.drain26())
                    for it in (d.get("log") or []):
                        log("    [p26] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed27:
                try:
                    d = json.loads(script.exports_sync.drain27())
                    for it in (d.get("log") or []):
                        log("    [p27] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed28:
                try:
                    d = json.loads(script.exports_sync.drain28())
                    for it in (d.get("log") or []):
                        log("    [p28] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed29:
                try:
                    d = json.loads(script.exports_sync.drain29())
                    for it in (d.get("log") or []):
                        log("    [p29] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed30:
                try:
                    d = json.loads(script.exports_sync.drain30())
                    for it in (d.get("log") or []):
                        log("    [p30] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed31:
                try:
                    d = json.loads(script.exports_sync.drain31())
                    for it in (d.get("log") or []):
                        log("    [p31] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("registeredIds"):
                        log("    [p31] REGISTERED=%s has8=%s"
                            % (d["registeredIds"], d.get("has8")))
                except Exception:
                    pass
            if armed32:
                try:
                    d = json.loads(script.exports_sync.drain32())
                    for it in (d.get("log") or []):
                        log("    [p32] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed33:
                try:
                    d = json.loads(script.exports_sync.drain33())
                    for it in (d.get("log") or []):
                        log("    [p33] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("registered"):
                        log("    [p33] REGISTERED=%s has8=%s"
                            % (d["registered"], d.get("has8")))
                except Exception:
                    pass
            if armed34:
                try:
                    d = json.loads(script.exports_sync.drain34())
                    for it in (d.get("log") or []):
                        log("    [p34] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed35:
                try:
                    d = json.loads(script.exports_sync.drain35())
                    for it in (d.get("log") or []):
                        log("    [p35] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("lastOrder"):
                        log("    [p35] lastOrder=%s" % (d["lastOrder"],))
                except Exception:
                    pass
            if armed36:
                try:
                    d = json.loads(script.exports_sync.drain36())
                    for it in (d.get("log") or []):
                        log("    [p36] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("committedMsgIds"):
                        log("    [p36] COMMITTED=%s" % (d["committedMsgIds"],))
                except Exception:
                    pass
            if armed37:
                try:
                    d = json.loads(script.exports_sync.drain37())
                    for it in (d.get("log") or []):
                        log("    [p37] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("frames") is not None:
                        log("    [p37] FRAMES=%d" % d["frames"])
                except Exception:
                    pass
            if armed38:
                try:
                    d = json.loads(script.exports_sync.drain38())
                    for it in (d.get("log") or []):
                        log("    [p38] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed39:
                try:
                    d = json.loads(script.exports_sync.drain39())
                    for it in (d.get("log") or []):
                        log("    [p39] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed41:
                try:
                    d = json.loads(script.exports_sync.drain41())
                    for it in (d.get("log") or []):
                        log("    [p41] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed42:
                try:
                    d = json.loads(script.exports_sync.drain42())
                    for it in (d.get("log") or []):
                        log("    [p42] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed43:
                try:
                    d = json.loads(script.exports_sync.drain43())
                    for it in (d.get("log") or []):
                        log("    [p43] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed44:
                try:
                    d = json.loads(script.exports_sync.drain44())
                    for it in (d.get("log") or []):
                        log("    [p44] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed45:
                try:
                    d = json.loads(script.exports_sync.drain45())
                    for it in (d.get("log") or []):
                        log("    [p45] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p45] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed46:
                try:
                    d = json.loads(script.exports_sync.drain46())
                    for it in (d.get("log") or []):
                        log("    [p46] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p46] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed47:
                try:
                    d = json.loads(script.exports_sync.drain47())
                    for it in (d.get("log") or []):
                        log("    [p47] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed48:
                try:
                    d = json.loads(script.exports_sync.drain48())
                    for it in (d.get("log") or []):
                        log("    [p48] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p48] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed49:
                try:
                    d = json.loads(script.exports_sync.drain49())
                    for it in (d.get("log") or []):
                        log("    [p49] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p49] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed50:
                try:
                    d = json.loads(script.exports_sync.drain50())
                    for it in (d.get("log") or []):
                        log("    [p50] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p50] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed51:
                try:
                    d = json.loads(script.exports_sync.drain51())
                    for it in (d.get("log") or []):
                        log("    [p51] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed52:
                try:
                    d = json.loads(script.exports_sync.drain52())
                    for it in (d.get("log") or []):
                        log("    [p52] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p52] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed53:
                try:
                    d = json.loads(script.exports_sync.drain53())
                    for it in (d.get("log") or []):
                        log("    [p53] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed54:
                try:
                    d = json.loads(script.exports_sync.drain54())
                    for it in (d.get("log") or []):
                        log("    [p54] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed55:
                try:
                    d = json.loads(script.exports_sync.drain55())
                    for it in (d.get("log") or []):
                        log("    [p55] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed56:
                try:
                    d = json.loads(script.exports_sync.drain56())
                    for it in (d.get("log") or []):
                        log("    [p56] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed57:
                try:
                    d = json.loads(script.exports_sync.drain57())
                    for it in (d.get("log") or []):
                        log("    [p57] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed58:
                try:
                    d = json.loads(script.exports_sync.drain58())
                    for it in (d.get("log") or []):
                        log("    [p58] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed59:
                try:
                    d = json.loads(script.exports_sync.drain59())
                    for it in (d.get("log") or []):
                        log("    [p59] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("fixed"):
                        log("    [p59] FIXED=%d" % d["fixed"])
                except Exception:
                    pass
            if armed60:
                try:
                    d = json.loads(script.exports_sync.drain60())
                    for it in (d.get("log") or []):
                        log("    [p60] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p60] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed61:
                try:
                    d = json.loads(script.exports_sync.drain61())
                    for it in (d.get("log") or []):
                        log("    [p61] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed62:
                try:
                    d = json.loads(script.exports_sync.drain62())
                    for it in (d.get("log") or []):
                        log("    [p62] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p62] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed63:
                try:
                    d = json.loads(script.exports_sync.drain63())
                    for it in (d.get("log") or []):
                        log("    [p63] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p63] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed64:
                try:
                    d = json.loads(script.exports_sync.drain64())
                    for it in (d.get("log") or []):
                        log("    [p64] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p64] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed65:
                try:
                    d = json.loads(script.exports_sync.drain65())
                    for it in (d.get("log") or []):
                        log("    [p65] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p65] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed66:
                try:
                    d = json.loads(script.exports_sync.drain66())
                    for it in (d.get("log") or []):
                        log("    [p66] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed67:
                try:
                    d = json.loads(script.exports_sync.drain67())
                    for it in (d.get("log") or []):
                        log("    [p67] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p67] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed68:
                try:
                    d = json.loads(script.exports_sync.drain68())
                    for it in (d.get("log") or []):
                        log("    [p68] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed69:
                try:
                    d = json.loads(script.exports_sync.drain69())
                    for it in (d.get("log") or []):
                        log("    [p69] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p69] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed70:
                try:
                    d = json.loads(script.exports_sync.drain70())
                    for it in (d.get("log") or []):
                        log("    [p70] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed71:
                try:
                    d = json.loads(script.exports_sync.drain71())
                    for it in (d.get("log") or []):
                        log("    [p71] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p71] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed72:
                try:
                    d = json.loads(script.exports_sync.drain72())
                    for it in (d.get("log") or []):
                        log("    [p72] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p72] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed73:
                try:
                    d = json.loads(script.exports_sync.drain73())
                    for it in (d.get("log") or []):
                        log("    [p73] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p73] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed74:
                try:
                    d = json.loads(script.exports_sync.drain74())
                    for it in (d.get("log") or []):
                        log("    [p74] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p74] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed75:
                try:
                    d = json.loads(script.exports_sync.drain75())
                    for it in (d.get("log") or []):
                        log("    [p75] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p75] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed76:
                try:
                    d = json.loads(script.exports_sync.drain76())
                    for it in (d.get("log") or []):
                        log("    [p76] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p76] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed77:
                try:
                    d = json.loads(script.exports_sync.drain77())
                    for it in (d.get("log") or []):
                        log("    [p77] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p77] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed78:
                try:
                    d = json.loads(script.exports_sync.drain78())
                    for it in (d.get("log") or []):
                        log("    [p78] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p78] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed79:
                try:
                    d = json.loads(script.exports_sync.drain79())
                    for it in (d.get("log") or []):
                        log("    [p79] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p79] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed80:
                try:
                    d = json.loads(script.exports_sync.drain80())
                    for it in (d.get("log") or []):
                        log("    [p80] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p80] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed81:
                try:
                    d = json.loads(script.exports_sync.drain81())
                    for it in (d.get("log") or []):
                        log("    [p81] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p81] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed82:
                try:
                    d = json.loads(script.exports_sync.drain82())
                    for it in (d.get("log") or []):
                        log("    [p82] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p82] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed84:
                try:
                    d = json.loads(script.exports_sync.drain84())
                    for it in (d.get("log") or []):
                        log("    [p84] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p84] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed85:
                try:
                    d = json.loads(script.exports_sync.drain85())
                    for it in (d.get("log") or []):
                        if it.get("k") == "CRASH":
                            log("    [p85] %7dms CRASH %s" % (it.get("t", 0), it.get("code")))
                            for i, f in enumerate(it.get("bt") or []):
                                log("    [p85]        #%-2d %s" % (i, f))
                        else:
                            log("    [p85] %7dms %s" % (it.get("t", 0), json.dumps(
                                {x: it[x] for x in it if x not in ("k", "t", "s")},
                                ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p85] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed86:
                try:
                    d = json.loads(script.exports_sync.drain86())
                    for it in (d.get("log") or []):
                        log("    [p86] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p86] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed87:
                try:
                    d = json.loads(script.exports_sync.drain87())
                    for it in (d.get("log") or []):
                        log("    [p87] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p87] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed88:
                try:
                    d = json.loads(script.exports_sync.drain88())
                    for it in (d.get("log") or []):
                        log("    [p88] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p88] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed89:
                try:
                    d = json.loads(script.exports_sync.drain89())
                    for it in (d.get("log") or []):
                        log("    [p89] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p89] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed90:
                try:
                    d = json.loads(script.exports_sync.drain90())
                    for it in (d.get("log") or []):
                        log("    [p90] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed91:
                try:
                    d = json.loads(script.exports_sync.drain91())
                    for it in (d.get("log") or []):
                        log("    [p91] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p91] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed92:
                try:
                    d = json.loads(script.exports_sync.drain92())
                    for it in (d.get("log") or []):
                        log("    [p92] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p92] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed93:
                try:
                    d = json.loads(script.exports_sync.drain93())
                    for it in (d.get("log") or []):
                        log("    [p93] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p93] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed94:
                try:
                    d = json.loads(script.exports_sync.drain94())
                    for it in (d.get("log") or []):
                        log("    [p94] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p94] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed95:
                try:
                    d = json.loads(script.exports_sync.drain95())
                    for it in (d.get("log") or []):
                        log("    [p95] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p95] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed96:
                try:
                    d = json.loads(script.exports_sync.drain96())
                    for it in (d.get("log") or []):
                        log("    [p96] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p96] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed97:
                try:
                    d = json.loads(script.exports_sync.drain97())
                    for it in (d.get("log") or []):
                        log("    [p97] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p97] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed98:
                try:
                    d = json.loads(script.exports_sync.drain98())
                    for it in (d.get("log") or []):
                        log("    [p98] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p98] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed99:
                try:
                    d = json.loads(script.exports_sync.drain99())
                    for it in (d.get("log") or []):
                        log("    [p99] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p99] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed101:
                try:
                    d = json.loads(script.exports_sync.drain101())
                    for it in (d.get("log") or []):
                        log("    [p101] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p101] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed102:
                try:
                    d = json.loads(script.exports_sync.drain102())
                    for it in (d.get("log") or []):
                        log("    [p102] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p102] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed103:
                try:
                    d = json.loads(script.exports_sync.drain103())
                    for it in (d.get("log") or []):
                        log("    [p103] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p103] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed104:
                try:
                    d = json.loads(script.exports_sync.drain104())
                    for it in (d.get("log") or []):
                        log("    [p104] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p104] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed105:
                try:
                    d = json.loads(script.exports_sync.drain105())
                    for it in (d.get("log") or []):
                        log("    [p105] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p105] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed106:
                try:
                    d = json.loads(script.exports_sync.drain106())
                    for it in (d.get("log") or []):
                        log("    [p106] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p106] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed107:
                try:
                    d = json.loads(script.exports_sync.drain107())
                    for it in (d.get("log") or []):
                        log("    [p107] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p107] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed108:
                try:
                    d = json.loads(script.exports_sync.drain108())
                    for it in (d.get("log") or []):
                        log("    [p108] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p108] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed109:
                try:
                    d = json.loads(script.exports_sync.drain109())
                    for it in (d.get("log") or []):
                        log("    [p109] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p109] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed110:
                try:
                    d = json.loads(script.exports_sync.drain110())
                    for it in (d.get("log") or []):
                        log("    [p110] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p110] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed111:
                try:
                    d = json.loads(script.exports_sync.drain111())
                    for it in (d.get("log") or []):
                        log("    [p111] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p111] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed112:
                try:
                    d = json.loads(script.exports_sync.drain112())
                    for it in (d.get("log") or []):
                        log("    [p112] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p112] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed113:
                try:
                    d = json.loads(script.exports_sync.drain113())
                    for it in (d.get("log") or []):
                        log("    [p113] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p113] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed114:
                try:
                    d = json.loads(script.exports_sync.drain114())
                    for it in (d.get("log") or []):
                        log("    [p114] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p114] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed115:
                try:
                    d = json.loads(script.exports_sync.drain115())
                    for it in (d.get("log") or []):
                        log("    [p115] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p115] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed116:
                try:
                    d = json.loads(script.exports_sync.drain116())
                    for it in (d.get("log") or []):
                        log("    [p116] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p116] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed117:
                try:
                    d = json.loads(script.exports_sync.drain117())
                    for it in (d.get("log") or []):
                        log("    [p117] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p117] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed118:
                try:
                    d = json.loads(script.exports_sync.drain118())
                    for it in (d.get("log") or []):
                        log("    [p118] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p118] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed119:
                try:
                    d = json.loads(script.exports_sync.drain119())
                    for it in (d.get("log") or []):
                        log("    [p119] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p119] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed120:
                try:
                    d = json.loads(script.exports_sync.drain120())
                    for it in (d.get("log") or []):
                        log("    [p120] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p120] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed121:
                try:
                    d = json.loads(script.exports_sync.drain121())
                    for it in (d.get("log") or []):
                        log("    [p121] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p121] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed122:
                try:
                    d = json.loads(script.exports_sync.drain122())
                    for it in (d.get("log") or []):
                        log("    [p122] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p122] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed123:
                try:
                    d = json.loads(script.exports_sync.drain123())
                    for it in (d.get("log") or []):
                        log("    [p123] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p123] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed124:
                try:
                    d = json.loads(script.exports_sync.drain124())
                    for it in (d.get("log") or []):
                        log("    [p124] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p124] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed125:
                try:
                    d = json.loads(script.exports_sync.drain125())
                    for it in (d.get("log") or []):
                        log("    [p125] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p125] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed126:
                try:
                    d = json.loads(script.exports_sync.drain126())
                    for it in (d.get("log") or []):
                        log("    [p126] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p126] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed127:
                try:
                    d = json.loads(script.exports_sync.drain127())
                    for it in (d.get("log") or []):
                        log("    [p127] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p127] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed128:
                try:
                    d = json.loads(script.exports_sync.drain128())
                    for it in (d.get("log") or []):
                        log("    [p128] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p128] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed129:
                try:
                    d = json.loads(script.exports_sync.drain129())
                    for it in (d.get("log") or []):
                        log("    [p129] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p129] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed130:
                try:
                    d = json.loads(script.exports_sync.drain130())
                    for it in (d.get("log") or []):
                        log("    [p130] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p130] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed131:
                try:
                    d = json.loads(script.exports_sync.drain131())
                    for it in (d.get("log") or []):
                        log("    [p131] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p131] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed132:
                try:
                    d = json.loads(script.exports_sync.drain132())
                    for it in (d.get("log") or []):
                        log("    [p132] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p132] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed133:
                try:
                    d = json.loads(script.exports_sync.drain133())
                    for it in (d.get("log") or []):
                        log("    [p133] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p133] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed134:
                try:
                    d = json.loads(script.exports_sync.drain134())
                    for it in (d.get("log") or []):
                        log("    [p134] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p134] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed135:
                try:
                    d = json.loads(script.exports_sync.drain135())
                    for it in (d.get("log") or []):
                        log("    [p135] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p135] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed136:
                try:
                    d = json.loads(script.exports_sync.drain136())
                    for it in (d.get("log") or []):
                        log("    [p136] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p136] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed137:
                try:
                    d = json.loads(script.exports_sync.drain137())
                    for it in (d.get("log") or []):
                        log("    [p137] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p137] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed138:
                try:
                    d = json.loads(script.exports_sync.drain138())
                    for it in (d.get("log") or []):
                        log("    [p138] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p138] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed139:
                try:
                    d = json.loads(script.exports_sync.drain139())
                    for it in (d.get("log") or []):
                        log("    [p139] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p139] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed140:
                try:
                    d = json.loads(script.exports_sync.drain140())
                    for it in (d.get("log") or []):
                        log("    [p140] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p140] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed141:
                try:
                    d = json.loads(script.exports_sync.drain141())
                    for it in (d.get("log") or []):
                        log("    [p141] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p141] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed143:
                try:
                    d = json.loads(script.exports_sync.drain143())
                    for it in (d.get("log") or []):
                        log("    [p143] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p143] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed144:
                try:
                    d = json.loads(script.exports_sync.drain144())
                    for it in (d.get("log") or []):
                        log("    [p144] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p144] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed145:
                try:
                    d = json.loads(script.exports_sync.drain145())
                    for it in (d.get("log") or []):
                        log("    [p145] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p145] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed146:
                try:
                    d = json.loads(script.exports_sync.drain146())
                    for it in (d.get("log") or []):
                        log("    [p146] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p146] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed147:
                try:
                    d = json.loads(script.exports_sync.drain147())
                    for it in (d.get("log") or []):
                        log("    [p147] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p147] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed148:
                try:
                    d = json.loads(script.exports_sync.drain148())
                    for it in (d.get("log") or []):
                        log("    [p148] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p148] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed149:
                try:
                    d = json.loads(script.exports_sync.drain149())
                    for it in (d.get("log") or []):
                        log("    [p149] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p149] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed150:
                try:
                    d = json.loads(script.exports_sync.drain150())
                    for it in (d.get("log") or []):
                        log("    [p150] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p150] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed151:
                try:
                    d = json.loads(script.exports_sync.drain151())
                    for it in (d.get("log") or []):
                        log("    [p151] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p151] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed152:
                try:
                    d = json.loads(script.exports_sync.drain152())
                    for it in (d.get("log") or []):
                        log("    [p152] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p152] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed153:
                try:
                    d = json.loads(script.exports_sync.drain153())
                    for it in (d.get("log") or []):
                        log("    [p153] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p153] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed154:
                try:
                    d = json.loads(script.exports_sync.drain154())
                    for it in (d.get("log") or []):
                        log("    [p154] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p154] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed167:
                try:
                    d = json.loads(script.exports_sync.drain167())
                    for it in (d.get("log") or []):
                        log("    [p167] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p167] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed168:
                try:
                    d = json.loads(script.exports_sync.drain168())
                    for it in (d.get("log") or []):
                        log("    [p168] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p168] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed173:
                try:
                    d = json.loads(script.exports_sync.drain173())
                    for it in (d.get("log") or []):
                        log("    [p173] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p173] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed184:
                try:
                    d = json.loads(script.exports_sync.drain184())
                    for it in (d.get("log") or []):
                        log("    [p184] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p184] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed188:
                try:
                    d = json.loads(script.exports_sync.drain188())
                    for it in (d.get("log") or []):
                        log("    [p188] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p188] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed190:
                try:
                    d = json.loads(script.exports_sync.drain190())
                    for it in (d.get("log") or []):
                        log("    [p190] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p190] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed191:
                try:
                    d = json.loads(script.exports_sync.drain191())
                    for it in (d.get("log") or []):
                        log("    [p191] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p191] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed193:
                try:
                    d = json.loads(script.exports_sync.drain193())
                    for it in (d.get("log") or []):
                        log("    [p193] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p193] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed194:
                try:
                    d = json.loads(script.exports_sync.drain194())
                    for it in (d.get("log") or []):
                        log("    [p194] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p194] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed195:
                try:
                    d = json.loads(script.exports_sync.drain195())
                    for it in (d.get("log") or []):
                        log("    [p195] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p195] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed196:
                try:
                    d = json.loads(script.exports_sync.drain196())
                    for it in (d.get("log") or []):
                        log("    [p196] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p196] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed197:
                try:
                    d = json.loads(script.exports_sync.drain197())
                    for it in (d.get("log") or []):
                        log("    [p197] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p197] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed198:
                try:
                    d = json.loads(script.exports_sync.drain198())
                    for it in (d.get("log") or []):
                        log("    [p198] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p198] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed199:
                try:
                    d = json.loads(script.exports_sync.drain199())
                    for it in (d.get("log") or []):
                        log("    [p199] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p199] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed203:
                try:
                    d = json.loads(script.exports_sync.drain203())
                    for it in (d.get("log") or []):
                        log("    [p203] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p203] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed207:
                try:
                    d = json.loads(script.exports_sync.drain207())
                    for it in (d.get("log") or []):
                        log("    [p207] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p207] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed208:
                try:
                    d = json.loads(script.exports_sync.drain208())
                    for it in (d.get("log") or []):
                        log("    [p208] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p208] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed209:
                try:
                    d = json.loads(script.exports_sync.drain209())
                    for it in (d.get("log") or []):
                        log("    [p209] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p209] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed210:
                try:
                    d = json.loads(script.exports_sync.drain210())
                    for it in (d.get("log") or []):
                        log("    [p210] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p210] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed211:
                try:
                    d = json.loads(script.exports_sync.drain211())
                    for it in (d.get("log") or []):
                        log("    [p211] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p211] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed214:
                try:
                    d = json.loads(script.exports_sync.drain214())
                    for it in (d.get("log") or []):
                        log("    [p214] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p214] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed215:
                try:
                    d = json.loads(script.exports_sync.drain215())
                    for it in (d.get("log") or []):
                        log("    [p215] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p215] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed216:
                try:
                    d = json.loads(script.exports_sync.drain216())
                    for it in (d.get("log") or []):
                        log("    [p216] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p216] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed217:
                try:
                    d = json.loads(script.exports_sync.drain217())
                    for it in (d.get("log") or []):
                        log("    [p217] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p217] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed218:
                try:
                    d = json.loads(script.exports_sync.drain218())
                    for it in (d.get("log") or []):
                        log("    [p218] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p218] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed219:
                try:
                    d = json.loads(script.exports_sync.drain219())
                    for it in (d.get("log") or []):
                        log("    [p219] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p219] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed223:
                try:
                    d = json.loads(script.exports_sync.drain223())
                    for it in (d.get("log") or []):
                        log("    [p223] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p223] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed227:
                try:
                    d = json.loads(script.exports_sync.drain227())
                    for it in (d.get("log") or []):
                        log("    [p227] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p227] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed229:
                try:
                    d = json.loads(script.exports_sync.drain229())
                    for it in (d.get("log") or []):
                        log("    [p229] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p229] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed230:
                try:
                    d = json.loads(script.exports_sync.drain230())
                    for it in (d.get("log") or []):
                        log("    [p230] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p230] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed231:
                try:
                    d = json.loads(script.exports_sync.drain231())
                    for it in (d.get("log") or []):
                        log("    [p231] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p231] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed232:
                try:
                    d = json.loads(script.exports_sync.drain232())
                    for it in (d.get("log") or []):
                        log("    [p232] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p232] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed234:
                try:
                    d = json.loads(script.exports_sync.drain234())
                    for it in (d.get("log") or []):
                        log("    [p234] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p234] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed240:
                try:
                    d = json.loads(script.exports_sync.drain240())
                    for it in (d.get("log") or []):
                        log("    [p240] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p240] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed241:
                try:
                    d = json.loads(script.exports_sync.drain241())
                    for it in (d.get("log") or []):
                        log("    [p241] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p241] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed242:
                try:
                    d = json.loads(script.exports_sync.drain242())
                    for it in (d.get("log") or []):
                        log("    [p242] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p242] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed244:
                try:
                    d = json.loads(script.exports_sync.drain244())
                    for it in (d.get("log") or []):
                        log("    [p244] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p244] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed245:
                try:
                    d = json.loads(script.exports_sync.drain245())
                    for it in (d.get("log") or []):
                        log("    [p245] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p245] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            if armed258:
                try:
                    d = json.loads(script.exports_sync.drain258())
                    for it in (d.get("log") or []):
                        log("    [p258] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed250:
                try:
                    d = json.loads(script.exports_sync.drain250())
                    for it in (d.get("log") or []):
                        log("    [p250] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed274:
                try:
                    d = json.loads(script.exports_sync.drain274())
                    for it in (d.get("log") or []):
                        log("    [p274] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed283:
                try:
                    d = json.loads(script.exports_sync.drain283())
                    for it in (d.get("log") or []):
                        log("    [p283] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed286:
                try:
                    d = json.loads(script.exports_sync.drain286())
                    for it in (d.get("log") or []):
                        log("    [p286] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("hist"):
                        log("    [p286] HIST=%s" % json.dumps(d["hist"], ensure_ascii=False))
                except Exception:
                    pass
            if armed291:
                try:
                    d = json.loads(script.exports_sync.drain291())
                    for it in (d.get("log") or []):
                        log("    [p291] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p291] STAT=%s" % json.dumps(d["stat"], ensure_ascii=False))
                except Exception:
                    pass
            if armed292:
                try:
                    d = json.loads(script.exports_sync.drain292())
                    for it in (d.get("log") or []):
                        log("    [p292] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                except Exception:
                    pass
            if armed142:
                try:
                    d = json.loads(script.exports_sync.drain142())
                    for it in (d.get("log") or []):
                        log("    [p142] %7dms %s" % (it.get("t", 0), json.dumps(
                            {x: it[x] for x in it if x not in ("k", "t", "s")},
                            ensure_ascii=False)))
                    if d.get("stat"):
                        log("    [p142] STAT=%s" % (d["stat"],))
                except Exception:
                    pass
            alive = any(p.pid == pid for p in dev.enumerate_processes())
            if armed9:
                try:
                    d9 = json.loads(script.exports_sync.dump9())
                    for it in (d9.get("log") or []):
                        log("    [探针] " + json.dumps(it, ensure_ascii=False))
                    script.exports_sync.clear9()    # 清空缓冲，避免重复打印
                except Exception:
                    pass
            if not alive:
                log("目标进程已退出")
                break
    except KeyboardInterrupt:
        log("手动结束")
    finally:
        try:
            script.unload()
        except Exception:
            pass
        try:
            session.detach()
        except Exception:
            pass


if __name__ == "__main__":
    if os.environ.get("WOR_SELFTEST") == "1":
        selftest()
    else:
        main()





