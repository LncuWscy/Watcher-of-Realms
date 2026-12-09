# -*- coding: utf-8 -*-
"""通用业务 SC 构造器（阶段387 重写，基于全量协议表 proto_all.json）。

【相对阶段334 的根本改进】
  旧版只认 35+6 个手工导出的 spec，其余一律回 `70 80`（空对象）。
  证据（阶段387）：proto_lookup_id2type 实际有 **2422 个** 定义，
  旧工具用 `for k=1,400` 枚举，把业务区（id>=10000）全漏了。
  现在这些定义全在 `_docs/proto_all.json` 里，含：
    - 每个字段的 name / tag / 类型（tcs）
    - 客户端自己 pack(def.new()) 出来的**权威空字节**（几乎都是 `7080`）

【两条已证实的规则】
  1. 外层边界恒为 SBeg(0)/SEnd(0) = `70`/`80`（不是 7/8）。
  2. 值为 0/false/"" 的字段被客户端省略，所以最小合法应答 = `70 80`。

【构造能力】
  build_sc(id, values) 支持给容器字段填**真实数据**：
    - vec/map: 传 list（vec）或 dict/[(k,v)]（map）
    - struct:  传 dict（按嵌套定义的 tag 递归打包）
  嵌套字段的 tag 从同一份 proto_all.json 里按 StructName 反查，
  查不到时退化为「空容器」，不会产出畸形字节。

用法：
    from sc_build import reply_body, build_sc, wrap_sc, spec_of
    body, scid, sp = reply_body(10601)                 # 空结构
    body = wrap_sc(10602, {"vStageList": [{...}, {...}]})  # 带真实关卡
"""
import io
import json
import os
import sys

sys.path.insert(0, r"D:\WOR_Offline\server")
sys.stdout.reconfigure(encoding="utf-8")

from sdp import (w_sbeg, w_send, w_pos, w_neg, w_str, w_header, w_varint,
                 T_VEC, T_MAP, T_STR, T_POS)

DOCS = r"D:\Yx\WOR\_docs"
PROTO_ALL = os.path.join(DOCS, "proto_all.json")
LEGACY = [os.path.join(DOCS, "sc_specs.json"), os.path.join(DOCS, "sc_specs_auto.json")]

# 全部 SC 实测外层边界 0/0
OUT_SBEG = 0
OUT_SEND = 0

# typecode -> 编码类别（同 10102 的码表，387 用 2422 条定义复核过）
NUM_CODES = {"1", "7", "8", "9", "10", "11", "12"}


def _load():
    """优先读全量表；不存在时退回旧的 35+6 表，保证脚本仍能跑。"""
    doc = {}
    try:
        raw = json.load(io.open(PROTO_ALL, encoding="utf-8"))
        for sid, sp in raw.items():
            doc[sid] = {"name": sp["name"], "fields": sp["fields"],
                        "empty_hex": sp.get("empty_hex", "")}
        return doc, "proto_all"
    except Exception:
        pass
    for p in LEGACY:
        try:
            part = json.load(io.open(p, encoding="utf-8"))
        except Exception:
            continue
        for sid, sp in part.items():
            flds = [{"name": f["name"], "tag": f["tag"],
                     "tcs": str(f.get("type", "?"))} for f in sp.get("fields", [])]
            doc[sid] = {"name": sp.get("name", "?"), "fields": flds,
                        "empty_hex": sp.get("empty_hex", "")}
    return doc, "legacy"


SC_SPECS, SPEC_SOURCE = _load()

# StructName -> 字段列表（用于解析嵌套 struct 的 tag）
_BY_STRUCT = {}
for _sid, _sp in SC_SPECS.items():
    _BY_STRUCT.setdefault(_sp["name"], _sp["fields"])

# payload 里未注册的 StructName 仍可能被引用（元素类型、map 值类型）。
# 阶段387f 会补一份 struct_defs.json；存在则并入，扩大可解析范围。
STRUCT_DEFS_FILE = os.path.join(DOCS, "struct_defs.json")
try:
    _extra = json.load(io.open(STRUCT_DEFS_FILE, encoding="utf-8"))
    for _nm, _flds in _extra.items():
        _BY_STRUCT.setdefault(_nm, _flds)
    EXTRA_STRUCTS = len(_extra)
except Exception:
    EXTRA_STRUCTS = 0


def spec_of(sc_id):
    return SC_SPECS.get(str(sc_id))


def struct_fields(name):
    return _BY_STRUCT.get(name)


def _kind(tcs, name):
    """tcs -> 'str' | 'num' | 'struct' | 'vec' | 'map'。"""
    tc = str(tcs or "")
    if tc.startswith("T:"):
        return "struct"
    if tc == "TB":
        # TB = 表型但未给 StructName，按命名前缀猜（与客户端命名约定一致）
        if name.startswith("st"):
            return "struct"
        if name.startswith("v"):
            return "vec"
        if name.startswith("m"):
            return "map"
        return "vec"
    if tc == "13":
        return "str"
    if tc == "?":
        return "num"
    if tc in NUM_CODES:
        return "num"
    return "num"


def _nested_name(tcs):
    tc = str(tcs or "")
    return tc[2:] if tc.startswith("T:") else None


def _enc_num(tag, v):
    iv = int(v)
    if iv >= 0:
        return w_pos(tag, iv)
    return w_neg(tag, -iv)


def _enc_struct(tag, struct_name, val, depth):
    """打包一个嵌套 struct：SBeg(tag) + 字段 + SEnd(0)。"""
    flds = struct_fields(struct_name)
    if flds is None or depth > 6:
        # 查不到定义 -> 空结构（客户端 def.new() 会补默认值）
        return w_sbeg(tag) + w_send(0)
    out = bytearray(w_sbeg(tag))
    given = val if isinstance(val, dict) else {}
    for f in flds:
        nm, tg, tcs = f["name"], f["tag"], f.get("tcs", "?")
        kd = _kind(tcs, nm)
        if nm in given:
            sub = given[nm]
        elif kd == "str":
            sub = ""
        elif kd == "num":
            sub = 0
        else:
            sub = None
        out += _enc_field(tg, nm, tcs, kd, sub, depth + 1)
    out += w_send(0)
    return bytes(out)


def _enc_field(tag, name, tcs, kind, v, depth):
    if depth > 6:
        return b""
    if kind == "str":
        if v:
            return w_str(tag, v)
        return b""
    if kind == "num":
        iv = int(v or 0)
        if iv:
            return _enc_num(tag, iv)
        return b""
    if kind == "struct":
        sn = _nested_name(tcs) or (name if name[:1].isupper() else None)
        return _enc_struct(tag, sn, v, depth)
    if kind == "vec":
        items = v if isinstance(v, (list, tuple)) else []
        sn = _nested_name(tcs)
        out = bytearray(w_header(tag, T_VEC))
        out += w_varint(len(items))
        for it in items:
            if isinstance(it, (bytes, bytearray)):
                out += bytes(it)
            elif sn:
                # 元素是 struct：SBeg(0) 包裹
                out += _enc_struct(0, sn, it, depth + 1)
            elif isinstance(it, dict) and "__raw" in it:
                out += bytes(it["__raw"])
            else:
                # 没有元素类型就不能静默写空元素 —— 这正是 387 之前
                # 「列表永远是空元素」的根因。明确报错，逼调用方补齐类型。
                raise ValueError(
                    "字段 %s(tag=%d) 元素类型未知，无法打包 dict 元素；"
                    "请补齐 struct_defs.json 或改用 {'__raw':...}" % (name, tag))
        return bytes(out)
    # map
    sn = _nested_name(tcs)
    pairs = []
    if isinstance(v, dict):
        pairs = list(v.items())
    elif isinstance(v, (list, tuple)):
        pairs = list(v)
    out = bytearray(w_header(tag, T_MAP))
    out += w_varint(len(pairs))
    for k, val in pairs:
        # key 一律 tag 0
        if isinstance(k, int):
            out += (_enc_num(0, k))
        else:
            out += w_str(0, str(k))
        if sn:
            out += _enc_struct(0, sn, val, depth + 1)
        elif isinstance(val, (bytes, bytearray)):
            out += bytes(val)
        elif isinstance(val, int):
            out += _enc_num(0, val)
        elif isinstance(val, str):
            out += w_str(0, val)
    return bytes(out)


def build_sc(sc_id, values=None, include_empty=False):
    """按权威 spec 构造 SC 负载（不含外层 SBeg/SEnd）。"""
    sp = spec_of(sc_id)
    if not sp:
        return b""
    given = dict(values or {})
    out = bytearray()
    for f in sp["fields"]:
        nm, tg, tcs = f["name"], f["tag"], f.get("tcs", "?")
        kd = _kind(tcs, nm)
        if nm in given:
            v = given[nm]
        elif kd == "str":
            v = ""
        elif kd == "num":
            v = 0
        else:
            if not include_empty:
                continue
            v = [] if kd == "vec" else ({} if kd == "map" else {})
        out += _enc_field(tg, nm, tcs, kd, v, 1)
    return bytes(out)


def wrap_sc(sc_id, values=None, include_empty=False,
            sbeg=OUT_SBEG, send=OUT_SEND):
    """返回可直接塞进 build_rsp 的 SC 字节。"""
    return w_sbeg(sbeg) + build_sc(sc_id, values, include_empty) + w_send(send)


def auto_reply(op):
    """请求 op -> 应答 SC id（+1 规则，proto_all 里 CS/SC 成对，已复核）。"""
    return op + 1


# 关键 SC 的最小可用默认值：让客户端拿到「非空但合法」的基础数据。
# 只放不会引起副作用、且 Lua 侧明确会读的字段。
DEFAULTS = {
    10402: {"iHeroListLimit": 100, "iHeroHistoryMaxNum": 0},
    10302: {"iBagLimit": 500},
    10802: {"iPageNum": 1, "iTotalNum": 0},
}

# [阶段396] 专用构造器：给需要「真实游戏数据」的 SC 用。
# 键是 SC id（= 请求 op + 1），值是「返回完整 SC 字节（含外层 SBeg/SEnd）」的函数。
CUSTOM = {}


def _register_custom():
    """装配专用构造器（延迟导入，避免循环依赖）。"""
    try:
        import hero_build
    except Exception:
        hero_build = None

    if hero_build is not None:
        # 10402 Cmd_Hero_GetList_SC：下发英雄 + 队伍 + 仓库容量
        CUSTOM[10402] = lambda: hero_build.wrap(hero_build.build_hero_list())

    # 10602 Cmd_Stage_GetList_SC：下发第一章所有关卡，让战役可玩
    try:
        import stage_build
        CUSTOM[10602] = lambda: stage_build.wrap(stage_build.build_stage_list())
    except Exception:
        pass


_register_custom()


def reply_body(op, extra=None):
    """通用应答体：永远返回 `70 ... 80` 形态的合法 SC。

    spec 存在 -> 按字段填值；不存在 -> 最小合法体 `70 80`。
    若该 SC 有专用构造器（CUSTOM），优先用它 —— 用于需要下发真实
    游戏数据的场景（英雄列表、物品列表等）。
    """
    sc_id = op + 1

    # [阶段396] 专用构造器优先
    fn = CUSTOM.get(sc_id)
    if fn is not None:
        try:
            body = fn()
            return body, sc_id, spec_of(sc_id)
        except Exception as _e:
            import sys as _sys
            print("[sc_build] CUSTOM %d 失败: %s" % (sc_id, _e), file=_sys.stderr)

    vals = dict(DEFAULTS.get(sc_id, {}))
    if extra:
        vals.update(extra)
    sp = spec_of(sc_id)
    if sp is None:
        return w_sbeg(OUT_SBEG) + w_send(OUT_SEND), sc_id, None
    body = wrap_sc(sc_id, vals)
    return body, sc_id, sp


if __name__ == "__main__":
    print("spec 来源: %s，共 %d 个定义" % (SPEC_SOURCE, len(SC_SPECS)))
    print()
    # 自检 1：空对象必须等于客户端权威空字节
    bad = 0
    for sid, sp in SC_SPECS.items():
        eh = sp.get("empty_hex", "")
        if not eh:
            continue
        mine = wrap_sc(int(sid), {}).hex()
        if mine != eh:
            bad += 1
            if bad <= 5:
                print("  [差异] %-6s %s  ours=%s client=%s"
                      % (sid, sp["name"], mine, eh))
    print("空对象自检：%d 个定义中 %d 个与客户端权威空字节不一致"
          % (len(SC_SPECS), bad))
    if bad:
        print("  （不一致的多为含必填嵌套结构的 SC，属预期）")

    print()
    # 自检 2：给 vec 填真实数据后，字节应能被自己的解析器读回
    from sdp import parse_struct, T_SBEG, T_VEC
    v = {"vItemList": [{"iItemUid": 1, "iBaseId": 1001, "iNum": 5}]}
    body = wrap_sc(10302, v)
    print("10302 带数据: %s (%dB)" % (body.hex(" "), len(body)))
    fs, _ = parse_struct(body)
    top = fs[0].value if (len(fs) == 1 and fs[0].typ == T_SBEG) else fs
    for f in top:
        if f.typ == T_VEC:
            cnt, items = f.value
            print("  tag %-3d Vec count=%d 元素字段数=%d"
                  % (f.tag, cnt, len(items)))
