"""Native hero-story activity entry (ActivityType 77).

The client uses ActivityType 77 for the limited-time chapter pages that pair
story battles with activity rewards/shop data.  Keep the wire shape from the
official cache and rotate the chapter family independently of the ordinary
activity calendar.
"""
import copy
import os
import time

import shop_official
from sdp import (T_F32, T_F64, T_MAP, T_NEG, T_POS, T_SBEG, T_STR, T_VEC,
                 w_dbl, w_f32, w_header, w_map, w_neg, w_pos, w_sbeg,
                 w_send, w_str, w_varint, w_vec)

ACTIVITY_ID = 2610261099
ACTIVITY_TYPE = 77
CHAPTER_TYPE = 201
CHAPTERS = tuple(range(9011, 9030))
BEGIN = 1577836800
END = 2145916799


def _field(fields, tag):
    return next((f for f in fields if f.tag == tag), None)


def _official_template():
    with open(shop_official.CACHE_PATH, "rb") as fh:
        root = shop_official._top(fh.read())
    for elem in shop_official._container(root, 0, T_VEC):
        row = shop_official._struct_value(elem)
        if shop_official._num(row, 0) == 2610261019 and shop_official._num(row, 1) == ACTIVITY_TYPE:
            return row
    raise RuntimeError("official ActivityType 77 template missing")


def _active_chapter():
    # Keep the activity page on the same 05:00 China-time four-day cadence as
    # the existing rotation runtime.  The 19 authored chapters are cycled in
    # config order; each slot exposes one complete story page.
    import dlc_runtime
    period, _ = dlc_runtime.rotation_period()
    return CHAPTERS[period % len(CHAPTERS)]


def _transform_value(value, chapter_id):
    """Change only chapter-family identifiers; preserve the official schema."""
    if value == 216:
        return CHAPTER_TYPE
    if 9052001 <= value <= 9052999:
        return chapter_id * 1000 + (value - 9052000)
    if value == 9052:
        return chapter_id
    return value


def _encode_field(field, chapter_id):
    tag, typ, value = field.tag, field.typ, field.value
    if typ == T_POS:
        return w_pos(tag, _transform_value(int(value), chapter_id))
    if typ == T_NEG:
        return w_neg(tag, _transform_value(int(value), chapter_id))
    if typ == T_STR:
        return w_str(tag, bytes(value))
    if typ == T_F32:
        return w_f32(tag, value)
    if typ == T_F64:
        return w_dbl(tag, value)
    if typ == T_SBEG:
        return w_sbeg(tag) + b"".join(_encode_field(x, chapter_id) for x in value) + w_send(0)
    if typ == T_VEC:
        count, items = value
        return w_header(tag, T_VEC) + w_varint(count) + b"".join(_encode_field(x, chapter_id) for x in items)
    if typ == T_MAP:
        count, items = value
        return w_header(tag, T_MAP) + w_varint(count) + b"".join(_encode_field(x, chapter_id) for x in items)
    raise ValueError("unsupported SDP field type %s" % typ)


def _blob(row, tag, chapter_id):
    raw = shop_official._bytes(row, tag)
    fields, used = __import__("sdp").parse_struct(raw)
    if used != len(raw):
        raise ValueError("official activity blob is truncated")
    return b"".join(_encode_field(x, chapter_id) for x in fields)


def activity_record(now=None):
    row = _official_template()
    now = int(time.time() if now is None else now)
    chapter_id = _active_chapter()
    common = _blob(row, 51, chapter_id)
    client = shop_official._bytes(row, 52)
    download = {}
    raw_download = shop_official._field(row, 58)
    if raw_download is not None and raw_download.typ == shop_official.T_MAP:
        items = raw_download.value[1]
        for key, value in zip(items[0::2], items[1::2]):
            if key.typ == shop_official.T_STR and value.typ == shop_official.T_STR:
                download[bytes(key.value)] = bytes(value.value)
    return {
        "iActivityId": ACTIVITY_ID,
        "iActivityType": ACTIVITY_TYPE,
        "sTitle": "英雄剧情活动 %d" % chapter_id,
        "sBriefDesc": "限时剧情副本与活动商店",
        "iBeginTime": now - 60,
        "iEndTime": now + 4 * 86400,
        "iShowTimeBegin": now - 60,
        "iShowTimeEnd": now + 4 * 86400,
        "iMinLevel": 1,
        "iMaxLevel": 999,
        "bShowInList": 1,
        "bIsTop": 1,
        "iActivityPriority": 120,
        "iActivityCategory": 1,
        "bShowTimer": 1,
        "iActivityPicPos": shop_official._num(row, 36),
        "sActivityPic": shop_official._bytes(row, 36),
        "sActBanner": shop_official._bytes(row, 45),
        "iRegDayBegin": shop_official._num(row, 49),
        "iRegDayEnd": shop_official._num(row, 50),
        "sRewardView": shop_official._bytes(row, 56),
        "mDownloadPictureCDN": download,
        "sCommParamLua": common,
        "sCommParamSdp": common,
        "sClientParamLua": client,
        "sClientParamSdp": client,
        "iShowActivityControl": 1,
    }


def activity_status():
    return {"iActivityId": ACTIVITY_ID, "iActivityType": ACTIVITY_TYPE,
            "sStatusDataSdp": b"\x70\x80"}


def selftest():
    import sdp
    record = activity_record(now=1_800_000_000)
    for key in ("sCommParamLua", "sCommParamSdp", "sClientParamLua", "sClientParamSdp"):
        assert record[key]
    fields, used = sdp.parse_struct(record["sCommParamSdp"])
    assert used == len(record["sCommParamSdp"])
    top = fields[0].value
    assert any(f.tag == 0 and f.value == CHAPTER_TYPE for f in top)
    chapter_id = _active_chapter()
    assert any(f.tag == 9 and f.value == chapter_id for f in top)
    def numbers(items):
        out = []
        for item in items:
            if item.typ in (sdp.T_POS, sdp.T_NEG):
                out.append(int(item.value))
            elif item.typ == sdp.T_SBEG:
                out.extend(numbers(item.value))
            elif item.typ in (sdp.T_VEC, sdp.T_MAP):
                out.extend(numbers(item.value[1]))
        return out
    assert chapter_id * 1000 + 1 in numbers(fields)
    return record


if __name__ == "__main__":
    r = selftest()
    print("HERO_ACTIVITY PASS", r["iActivityId"], r["iActivityType"], len(r["sCommParamSdp"]))
