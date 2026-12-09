# -*- coding: utf-8 -*-
"""muf 表编码器：追加行 + 追加字符串池。

关键：池增长会让数据区整体后移，因此**所有旧行偏移必须同步平移 delta**。
行字节本身一个字节都不改，平移后逐字节可比对。
"""
import os, sys, struct

MAGIC = b"$muf_table_1"
POOL_AT = 17

def _uvarint(v):
    out = bytearray()
    while True:
        b = v & 0x7F
        v >>= 7
        if v:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)

def _xor(data):
    return bytes((c ^ (i & 0xFF)) & 0xFF for i, c in enumerate(data))

def _rdvar(b, i):
    val = 0; shift = 0
    while i < len(b):
        c = b[i]; i += 1
        val |= (c & 0x7F) << shift
        if c < 0x80: break
        shift += 7
    return val, i

def _read_pool(b):
    nstr = struct.unpack_from("<I", b, 13)[0]
    q = POOL_AT
    pool = []
    for _ in range(nstr):
        L, q = _rdvar(b, q)
        pool.append(_xor(b[q:q+L]).decode("utf-8", "surrogateescape"))
        q += L
    return pool, q

def parse_layout(b):
    pool, q = _read_pool(b)
    flags2 = b[q]
    A, B, C = struct.unpack_from("<III", b, q + 1)
    data_start = q + 13
    extra = 0
    # 头里的 C 只有在字典区完全放不下时才不可信；否则一律以头为准（允许文件尾有少量附加数据）
    fits = False
    if C + 8 <= len(b):
        dbs0 = struct.unpack_from("<I", b, C)[0]
        fits = C + 8 + dbs0 <= len(b)
    if flags2 & 4 and not fits:
        cand = struct.unpack_from("<I", b, q + 13)[0]
        if cand + 8 <= len(b) and struct.unpack_from("<I", b, cand)[0] + 8 + cand == len(b):
            extra = 4; C = cand; data_start = q + 13 + 4
    dbs, ec = struct.unpack_from("<II", b, C)
    return dict(pool=pool, pool_end=q, flags2=flags2, A=A, B=B, C=C,
                data_start=data_start, extra=extra, dbs=dbs, ec=ec)

def read_dict(b, lay, nkeys):
    C, dbs, ec = lay["C"], lay["dbs"], lay["ec"]
    per = dbs // ec
    ents = []
    for i in range(ec):
        vals = struct.unpack_from("<%dI" % (per // 4), b, C + 8 + per * i)
        ents.append({"key": list(vals[:nkeys]), "off": vals[nkeys]})
    ents.sort(key=lambda e: e["off"])
    return ents

def rebuild(b, lay, new_rows, new_pool, nkeys):
    ents = read_dict(b, lay, nkeys)
    old_data = b[lay["data_start"]:lay["C"]]

    pool_bytes = bytearray()
    for s in lay["pool"]:
        raw = s.encode("utf-8", "surrogateescape")
        pool_bytes += _uvarint(len(raw)) + _xor(raw)
    for s in new_pool:
        raw = s.encode("utf-8", "surrogateescape")
        pool_bytes += _uvarint(len(raw)) + _xor(raw)

    hdr_after_pool = POOL_AT + len(pool_bytes)
    data_start_new = hdr_after_pool + 13 + lay["extra"]
    delta = data_start_new - lay["data_start"]

    data = bytearray(old_data)
    new_ents = []
    for key, row in new_rows:
        new_ents.append({"key": list(key), "off": data_start_new + len(data)})
        data += row
    new_C = data_start_new + len(data)

    # ★ 旧条目偏移同步平移
    shifted = [{"key": e["key"], "off": e["off"] + delta} for e in ents]
    all_ents = sorted(shifted + new_ents, key=lambda e: e["off"])

    per = (nkeys + 1) * 4
    dbs = per * len(all_ents)
    dict_bytes = bytearray(struct.pack("<II", dbs, len(all_ents)))
    for e in all_ents:
        for k in e["key"][:nkeys]:
            dict_bytes += struct.pack("<I", k & 0xFFFFFFFF)
        dict_bytes += struct.pack("<I", e["off"])

    out = bytearray()
    out += MAGIC
    out.append(b[12])
    out += struct.pack("<I", len(lay["pool"]) + len(new_pool))
    out += pool_bytes
    out.append(lay["flags2"])
    out += struct.pack("<III", len(all_ents), lay["B"], new_C)
    if lay["extra"]:
        out += b[lay["pool_end"] + 13: lay["pool_end"] + 13 + lay["extra"]]
    out += data
    out += dict_bytes
    return bytes(out), delta

def build_fresh(b, lay, rows, new_pool, nkeys):
    """整表重写：丢弃旧数据区，只写 rows（全部行）。"""
    pool_bytes = bytearray()
    for s in lay["pool"]:
        raw = s.encode("utf-8", "surrogateescape")
        pool_bytes += _uvarint(len(raw)) + _xor(raw)
    for s in new_pool:
        raw = s.encode("utf-8", "surrogateescape")
        pool_bytes += _uvarint(len(raw)) + _xor(raw)

    data_start = POOL_AT + len(pool_bytes) + 13 + lay["extra"]
    data = bytearray()
    ents = []
    for key, row in rows:
        ents.append({"key": list(key), "off": data_start + len(data)})
        data += row
    C = data_start + len(data)

    per = (nkeys + 1) * 4
    dbs = per * len(ents)
    dict_bytes = bytearray(struct.pack("<II", dbs, len(ents)))
    for e in ents:
        for k in e["key"][:nkeys]:
            dict_bytes += struct.pack("<I", k & 0xFFFFFFFF)
        dict_bytes += struct.pack("<I", e["off"])

    out = bytearray()
    out += MAGIC
    out.append(b[12])
    out += struct.pack("<I", len(lay["pool"]) + len(new_pool))
    out += pool_bytes
    out.append(lay["flags2"])
    out += struct.pack("<III", len(ents), lay["B"], C)
    if lay["extra"]:
        out += b[lay["pool_end"] + 13: lay["pool_end"] + 13 + lay["extra"]]
    out += data
    out += dict_bytes
    return bytes(out)
