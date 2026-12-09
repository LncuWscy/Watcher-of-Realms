# -*- coding: utf-8 -*-
"""Official ActivityType 47 first-charge data from the client cache."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import shop_official
import proto2
from sdp import T_MAP, T_POS, T_SBEG, T_STR, T_VEC, parse_struct


ACTIVITY_TYPE = 47
EXPECTED_ACTIVITY_ID = 2609071005
_DATA = None


def _top(raw):
    fields, used = parse_struct(raw)
    if used != len(raw):
        raise RuntimeError("first-charge blob length mismatch")
    if len(fields) == 1 and fields[0].typ == T_SBEG:
        return fields[0].value
    return fields


def _reward_rows(raw):
    """Decode CommonParam tag 5: vec<struct{itemId(tag0), num(tag1)}>."""
    fields = _top(raw)
    vec = next((f for f in fields if f.tag == 5 and f.typ == T_VEC), None)
    if vec is None:
        raise RuntimeError("official first-charge reward vector is missing")
    out = []
    for elem in vec.value[1]:
        if elem.typ != T_SBEG:
            continue
        item = next((f.value for f in elem.value
                     if f.tag == 0 and f.typ == T_POS), 0)
        num = next((f.value for f in elem.value
                    if f.tag == 1 and f.typ == T_POS), 0)
        if int(item) > 0 and int(num) > 0:
            out.append((int(item), int(num), 0))
    if not out:
        raise RuntimeError("official first-charge reward vector is empty")
    return out


def _string_map(fields, tag):
    result = {}
    for key, value in shop_official._pairs(fields, tag):
        if key.typ == T_STR and value.typ == T_STR:
            result[bytes(key.value)] = bytes(value.value)
    return result


def _load():
    with open(shop_official.CACHE_PATH, "rb") as fh:
        root = shop_official._top(fh.read())

    matches = []
    for elem in shop_official._container(root, 0, T_VEC):
        fields = shop_official._struct_value(elem)
        if shop_official._num(fields, 1) == ACTIVITY_TYPE:
            matches.append(fields)
    if len(matches) != 1:
        raise RuntimeError("expected one official ActivityType 47, found %d" % len(matches))

    fields = matches[0]
    activity_id = shop_official._num(fields, 0)
    if activity_id != EXPECTED_ACTIVITY_ID:
        raise RuntimeError("unexpected first-charge activity id %d" % activity_id)

    common = shop_official._bytes(fields, 51)
    client = shop_official._bytes(fields, 52)
    if not common or not client:
        raise RuntimeError("official first-charge activity blobs are empty")
    for name, raw in (("common", common), ("client", client)):
        _fields, used = parse_struct(raw)
        if used != len(raw):
            raise RuntimeError("first-charge %s blob length mismatch" % name)

    return {
        "iActivityId": activity_id,
        "iActivityType": ACTIVITY_TYPE,
        "sTitle": shop_official._bytes(fields, 2),
        "sBriefDesc": shop_official._bytes(fields, 3),
        "iBeginTime": shop_official._num(fields, 10),
        "iEndTime": shop_official._num(fields, 11),
        "iShowTimeBegin": shop_official._num(fields, 12),
        "iShowTimeEnd": shop_official._num(fields, 13),
        "bShowInList": shop_official._num(fields, 16),
        "sCommParamSdp": common,
        "sClientParamSdp": client,
        "mDownloadPictureCDN": _string_map(fields, 58),
    }


def activity_record():
    global _DATA
    if os.environ.get("WOR_FIRST_CHARGE_ACT", "1") != "1":
        return None
    if _DATA is None:
        _DATA = _load()
    record = dict(_DATA)
    record['sStatusDataSdp'] = _status_blob()
    return record


def _status_blob():
    """Activity 47 reads its own status, not the legacy shop-list flags."""
    import gamedata
    shop = gamedata.doc().get('shop') or {}
    purchase = (shop.get('buy') or {}).get('1101002') or {}
    fulfilled = (int(shop.get('first_got') or 0) > 0 or
                 (int(purchase.get('n') or 0) > 0 and
                  int(shop.get('first_charge_reward_v') or 0) >= 1))
    proto2.ST().setdefault('CmdActFirstCharge_Status', [
        {'name': 'iGetReward', 'tag': 0, 'tc': '8'}])
    return (b'\x70' + proto2.enc_struct('CmdActFirstCharge_Status', {
        'iGetReward': int(fulfilled)}) + b'\x80')


def activity_status():
    rec = activity_record()
    if rec is None:
        return None
    return {
        "iActivityId": rec["iActivityId"],
        "iActivityType": rec["iActivityType"],
        "sStatusDataSdp": rec['sStatusDataSdp'],
    }


def rewards():
    """Return the authoritative legacy first-charge rewards as shop tuples."""
    return list(_reward_rows(activity_record()["sCommParamSdp"]))


def _selftest():
    rec = activity_record()
    status = activity_status()
    assert rec["iActivityType"] == ACTIVITY_TYPE
    assert rec["iActivityId"] == EXPECTED_ACTIVITY_ID
    assert rec["iBeginTime"] == 1790064000
    assert rec["sCommParamSdp"] and rec["sClientParamSdp"]
    assert rewards() == [(20358, 1, 0), (4, 50, 0), (5, 10000, 0),
                         (14011, 15, 0), (1, 5000, 0)]
    assert status["iActivityId"] == rec["iActivityId"]
    assert status["iActivityType"] == rec["iActivityType"]
    print({
        "activityId": rec["iActivityId"],
        "activityType": rec["iActivityType"],
        "beginTime": rec["iBeginTime"],
        "commonBytes": len(rec["sCommParamSdp"]),
        "clientBytes": len(rec["sClientParamSdp"]),
    })
    return 0


if __name__ == "__main__":
    raise SystemExit(_selftest())
