# -*- coding: utf-8 -*-
"""Cmd_Role_Init_SC(10102) 权威构造器（阶段330）。

【相对 role_init.py / role_init_full.py 的两个致命修正】

1. 外层边界 tag：**SBeg(0) / SEnd(0)**，不是 7/8。
   证据：游戏内 def.pack(def.new()) 输出 `70 80`（空对象 2 字节），
   完整对象输出 `70 ... 80`。7/8 是从 GetBulletin_SC / CmdBulletinInfo
   那套（那两个确实是 7/7）误推广过来的。

2. 字段 tag 必须用 Definition 的 spec[1]，不能拿数组下标当 tag。
   实测 tag 序列有 3 处空档：
       53 -> 55（54 缺）
       63 -> 66（64/65 缺）
       67 -> 69（68 缺）
   因此 uiAge 的真实 tag 是 **117**，uiBattleNetType 是 **118**，
   uiBirthModifyCount 是 **120**。旧表把它们当成 113/114/115，
   从 iNextWatchAdTime 开始整段错位。

【数据来源】
   _docs/role_init_spec.json（游戏内 def.Definition 实测导出）

【序列化规则（从客户端 pack 字节反推，已逐字节验证）】
  - 值为 0 / false / "" 的字段被**省略**（如 iExp=0 没出现在字节里）
  - 时间字段是**秒**（os.time()），不是毫秒
"""
import io
import json
import os
import sys

sys.path.insert(0, r"D:\WOR_Offline\server")
sys.stdout.reconfigure(encoding="utf-8")

from sdp import w_sbeg, w_send, w_pos, w_str, w_header, w_varint, T_VEC, T_MAP

_HERE_DIR = os.path.dirname(os.path.abspath(__file__))
_SRV_ROOT = os.path.dirname(_HERE_DIR)
SPEC_CANDIDATES = [
    os.environ.get("WOR_ROLE_INIT_SPEC") or "",
    os.path.join(os.path.dirname(_SRV_ROOT), "_docs", "role_init_spec.json"),
    os.path.join(_SRV_ROOT, "_docs", "role_init_spec.json"),
    r"D:\Yx\WOR\_docs\role_init_spec.json",
]
SPEC_JSON = next((path for path in SPEC_CANDIDATES
                  if path and os.path.isfile(path)), SPEC_CANDIDATES[1])

# 外层边界：实测为 0/0
OUT_SBEG = 0
OUT_SEND = 0


def load_spec(path=SPEC_JSON):
    doc = json.load(io.open(path, encoding="utf-8"))
    return doc["fields"]


def _kind(typecode, name):
    """typecode -> 编码类别。

    实测码表（与 sdp.py 类型码同源）：
      1  = boolean  -> Pos 0/1
      7  = int
      8  = int
      10 = int64    -> Pos（vint）
      13 = string   -> Str
      table        -> struct / vector / map
    """
    tc = str(typecode)
    if tc == "13":
        return "str"
    if tc in ("1", "7", "8", "10"):
        return "num"
    # table 型：按字段名前缀区分 struct / vector / map
    if name.startswith("st"):
        return "struct"
    if name.startswith("v"):
        return "vec"
    if name.startswith("m"):
        return "map"
    return "struct"


def build_payload(values=None, include_empty_structs=True, default_time=None):
    """按权威 spec 生成 10102 负载（不含外层 SBeg/SEnd）。

    values: {字段名: 值}，未给的用 default_time 或 0/""/空容器。
    include_empty_structs: 是否给 struct/vec/map 字段补空容器。
        实测空对象 pack 只有 2 字节（70 80），说明**全字段都可省略**，
        客户端 def.new() 会给默认值。所以默认给 False 更安全。
    """
    import time as _t
    if default_time is None:
        default_time = int(_t.time())

    fields = load_spec()
    given = dict(values or {})

    out = bytearray()
    emitted = []
    for f in fields:
        name = f["name"]
        tag = f["lua_tag"]
        kind = _kind(f["typecode"], name)

        if name in given:
            v = given[name]
        elif kind == "str":
            v = ""
        elif kind == "num":
            v = 0
        else:
            if not include_empty_structs:
                continue
            v = None  # 空容器

        if kind == "str":
            if v:
                out += w_str(tag, v)
                emitted.append((tag, name, "str"))
        elif kind == "num":
            iv = int(v or 0)
            if iv:
                out += w_pos(tag, iv)
                emitted.append((tag, name, "num"))
        else:
            # struct -> SBeg/SEnd；vec/map -> header + count 0
            # [阶段471] raw：调用方直接给「已经编码好的整段字节」（含自己的头），
            #   用于 mGuide 这种「内容由客户端上报、格式由 guide_store 保证」的字段。
            if isinstance(v, (bytes, bytearray)):
                out += v
                emitted.append((tag, name, "raw"))
                continue
            if kind == "struct":
                out += w_sbeg(tag) + w_send(0)
            else:
                out += w_header(tag, T_VEC if kind == "vec" else T_MAP) + w_varint(0)
            emitted.append((tag, name, kind))
    return bytes(out), emitted


def wrap(payload, sbeg=OUT_SBEG, send=OUT_SEND):
    return w_sbeg(sbeg) + payload + w_send(send)


DEFAULT_ROLE = {
    "iUid": 10001,
    "sName": "Player",
    "iLevel": 1,
    "iCoin": 100000,
    "iDiamond": 100000,
    "iEnergy": 120,
    "iFaceId": 1,
    "iConfigId": 1,
    "iRegionId": 1,
    "iGender": 1,
    "uiAge": 25,
    "uiBattleNetType": 1,
    "bHasSetRoleName": True,
}


def role_init_sc(**over):
    """常用入口：给一组关键字段，其余省略。"""
    import time as _t
    now = int(_t.time())
    vals = dict(DEFAULT_ROLE)
    # 时间字段全部秒级
    for k in ("iPublishTime", "iRoleRegTime", "iLastLoginTime",
              "iThisLoginTime", "iEnergyRecoverTime", "iSetCountryTime",
              "iNextWatchAdTime", "iLastClaimTimeRewardTime"):
        vals[k] = now
    vals.update(over)
    p, _ = build_payload(vals, include_empty_structs=False)
    return p


if __name__ == "__main__":
    from sdp import parse_struct, T_SBEG

    print("=== 空对象（对照游戏内 pack: 70 80）===")
    p0, e0 = build_payload({}, include_empty_structs=False)
    full0 = wrap(p0)
    print("  字节:", full0.hex(" "), "  (%d B)" % len(full0))

    print()
    print("=== 最小角色对象 ===")
    p1, e1 = build_payload(DEFAULT_ROLE, include_empty_structs=False,
                           default_time=1792335697)
    full1 = wrap(p1)
    print("  负载 %dB，整包 %dB" % (len(p1), len(full1)))
    print("  前 64B:", full1[:64].hex(" "))
    print("  末 8B :", full1[-8:].hex(" "))
    print("  字段数:", len(e1))

    fs, _ = parse_struct(full1)
    top = fs[0].value if (len(fs) == 1 and fs[0].typ == T_SBEG) else fs
    print()
    print("  回读 %d 个字段：" % len(top))
    for f in top:
        v = f.value
        if isinstance(v, (bytes, bytearray)):
            v = v.decode("utf-8", "replace")
        print("     tag %-4d %r" % (f.tag, v))

    print()
    print("=== 对照：客户端自己 pack 的权威字节 ===")
    print("  70 00 91 4e 41 06 506c61796572 03 01 04 a08d06 05 a08d06 06 78 09 01"
          " 0f0f d1bdd3d606 0f10 d1bdd3d606 0f12 d1bdd3d606 0f13 d1bdd3d606 80")
