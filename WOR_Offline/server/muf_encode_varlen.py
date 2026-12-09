# -*- coding: utf-8 -*-
"""变长字典（string 主键）支持：rebuild 时按 varlen 重新编码字典项。"""
import struct
import muf_encode as E


def read_dict_varlen(b, lay, key_types):
    C, dbs, ec = lay["C"], lay["dbs"], lay["ec"]
    q = C + 8
    end = C + 8 + dbs
    out = []
    for _ in range(ec):
        keys = []
        for ty in key_types:
            if ty == "string":
                L, q2 = E._rdvar(b, q)
                keys.append(E._xor(b[q2:q2 + L]).decode("utf-8", "surrogateescape"))
                q = q2 + L
            else:
                keys.append(struct.unpack_from("<I", b, q)[0])
                q += 4
        off = struct.unpack_from("<I", b, q)[0]
        q += 4
        out.append({"key": keys, "off": off})
    out.sort(key=lambda e: e["off"])
    return out


def rebuild_varlen(b, lay, new_rows, new_pool, key_types, pool_index_fn=None):
    ents = read_dict_varlen(b, lay, key_types)
    old_data = b[lay["data_start"]:lay["C"]]

    pool_bytes = bytearray()
    for s in lay["pool"]:
        raw = s.encode("utf-8", "surrogateescape")
        pool_bytes += E._uvarint(len(raw)) + E._xor(raw)
    for s in new_pool:
        raw = s.encode("utf-8", "surrogateescape")
        pool_bytes += E._uvarint(len(raw)) + E._xor(raw)

    hdr_after_pool = E.POOL_AT + len(pool_bytes)
    data_start_new = hdr_after_pool + 13 + lay["extra"]
    delta = data_start_new - lay["data_start"]

    data = bytearray(old_data)
    new_ents = []
    for key, row in new_rows:
        new_ents.append({"key": list(key), "off": data_start_new + len(data)})
        data += row
    new_C = data_start_new + len(data)

    shifted = [{"key": e["key"], "off": e["off"] + delta} for e in ents]
    all_ents = sorted(shifted + new_ents, key=lambda e: e["off"])

    dict_bytes = bytearray()
    for e in all_ents:
        for i, ty in enumerate(key_types):
            if ty == "string":
                raw = str(e["key"][i]).encode("utf-8", "surrogateescape")
                dict_bytes += E._uvarint(len(raw)) + E._xor(raw)
            else:
                dict_bytes += struct.pack("<I", e["key"][i] & 0xFFFFFFFF)
        dict_bytes += struct.pack("<I", e["off"])
    dbs = len(dict_bytes)

    out = bytearray()
    out += E.MAGIC
    out.append(b[12])
    out += struct.pack("<I", len(lay["pool"]) + len(new_pool))
    out += pool_bytes
    out.append(lay["flags2"])
    out += struct.pack("<III", len(all_ents), lay["B"], new_C)
    if lay["extra"]:
        out += b[lay["pool_end"] + 13: lay["pool_end"] + 13 + lay["extra"]]
    out += data
    out += struct.pack("<II", dbs, len(all_ents))
    out += dict_bytes
    return bytes(out), delta

def build_fresh_varlen(b, lay, rows, new_pool, key_types):
    """整表重写（变长字典版）。"""
    pool_bytes = bytearray()
    for s in lay["pool"]:
        raw = s.encode("utf-8", "surrogateescape")
        pool_bytes += E._uvarint(len(raw)) + E._xor(raw)
    for s in new_pool:
        raw = s.encode("utf-8", "surrogateescape")
        pool_bytes += E._uvarint(len(raw)) + E._xor(raw)

    data_start = E.POOL_AT + len(pool_bytes) + 13 + lay["extra"]
    data = bytearray()
    ents = []
    for key, row in rows:
        ents.append({"key": list(key), "off": data_start + len(data)})
        data += row
    C = data_start + len(data)

    dict_bytes = bytearray()
    for e in ents:
        for i, ty in enumerate(key_types):
            if ty == "string":
                raw = str(e["key"][i]).encode("utf-8", "surrogateescape")
                dict_bytes += E._uvarint(len(raw)) + E._xor(raw)
            else:
                dict_bytes += struct.pack("<I", e["key"][i] & 0xFFFFFFFF)
        dict_bytes += struct.pack("<I", e["off"])
    dbs = len(dict_bytes)

    out = bytearray()
    out += E.MAGIC
    out.append(b[12])
    out += struct.pack("<I", len(lay["pool"]) + len(new_pool))
    out += pool_bytes
    out.append(lay["flags2"])
    out += struct.pack("<III", len(ents), lay["B"], C)
    if lay["extra"]:
        out += b[lay["pool_end"] + 13: lay["pool_end"] + 13 + lay["extra"]]
    out += data
    out += struct.pack("<II", dbs, len(ents))
    out += dict_bytes
    return bytes(out)
