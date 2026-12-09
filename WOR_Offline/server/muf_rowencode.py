# -*- coding: utf-8 -*-
"""行编码器：按 schema 把 {字段: 值} 编回行字节。与 delim._read_value 严格互逆。"""
import struct

SCALAR = {
    "int": ("<i", 4), "uint": ("<I", 4), "float": ("<f", 4),
    "short": ("<h", 2), "ushort": ("<H", 2), "byte": ("<B", 1),
    "sbyte": ("<b", 1), "bool": ("<B", 1), "long": ("<q", 8),
    "ulong": ("<Q", 8), "double": ("<d", 8),
}

def _pack_scalar(sub, v):
    fmt, sz = SCALAR[sub]
    if sub in ("float", "double"):
        return struct.pack(fmt, float(v or 0))
    if sub == "bool":
        return struct.pack(fmt, 1 if v else 0)
    return struct.pack(fmt, int(v or 0))

def encode_row(schema, values, pool_index):
    """schema = [(offset, type, name, kind, sub)]（delim.build_schema 的输出）
    values = {字段名: 值}；缺失字段写默认值（与 _default 一致）。
    pool_index = {字符串: 池下标}
    """
    out = bytearray()
    for (off, ty, nm, kind, sub) in schema:
        v = values.get(nm)
        if kind == "skip":
            continue
        if kind == "scalar":
            out += _pack_scalar(sub, v)
        elif kind == "poolstr":
            if v is None or v == "":
                idx = 0 if 0 in pool_index.values() else 0xFFFFFFFF
                # 空串/None：若池里有空串则用它的下标，否则写越界下标（读端返回 None）
                idx = pool_index.get("", 0xFFFFFFFF)
            else:
                if v not in pool_index:
                    raise KeyError("字符串不在池里: %r" % v)
                idx = pool_index[v]
            out += struct.pack("<I", idx & 0xFFFFFFFF)
        elif kind in ("arr", "arr2"):
            items = v or []
            if len(items) > 255:
                raise ValueError("数组过长 %s" % nm)
            out.append(len(items))
            if kind == "arr":
                for x in items:
                    out += _pack_scalar(sub, x)
            else:
                for inner in items:
                    inner = inner or []
                    out.append(len(inner))
                    for x in inner:
                        out += _pack_scalar(sub, x)
        elif kind in ("pstrarr", "pstrarr2"):
            items = v or []
            out.append(len(items))
            def _pidx(s):
                if s is None or s == "":
                    return pool_index.get("", 0xFFFFFFFF)
                if s not in pool_index:
                    raise KeyError("字符串不在池里: %r" % s)
                return pool_index[s]
            if kind == "pstrarr":
                for s in items:
                    out += struct.pack("<I", _pidx(s) & 0xFFFFFFFF)
            else:
                for inner in items:
                    inner = inner or []
                    out.append(len(inner))
                    for s in inner:
                        out += struct.pack("<I", _pidx(s) & 0xFFFFFFFF)
        else:
            raise ValueError("未知字段类型 %s (%s)" % (kind, nm))
    return bytes(out)
