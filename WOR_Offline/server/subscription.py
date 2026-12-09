# -*- coding: utf-8 -*-
"""特权卡订阅状态：购买、存档、Role_Init 回放与即时推送。"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import gamedata
import proto2
from sdp import T_MAP, w_header, w_pos, w_sbeg, w_send, w_str, w_varint


PRODUCTS = {
    702001: ("realmscard_9.99", 30),
    702003: ("realmscard_9.99", 30),
    702002: ("realmscard_49.99", 180),
    702004: ("realmscard_49.99", 180),
}

CLIENT_PRODUCT_IDS = {
    "realmscard_9.99": "com.zgame.realmscard_9.99",
    "realmscard_49.99": "com.zgame.realmscard_49.99",
}

SHARED_TIMELINE_VERSION = 1
SHARED_TIMELINE_KEY = "subscription_shared_timeline_v1"


def _client_product_id(value):
    """Return the StoreKit id expected by PlayerData.SetPrivilegeData."""
    product = str(value or "")
    bare = product.removeprefix("com.zgame.")
    return CLIENT_PRODUCT_IDS.get(bare, product)


def _stores():
    d = gamedata.doc()
    subs = d.setdefault("subscriptions", {})
    nums = d.setdefault("subscription_num", {})
    if not isinstance(subs, dict):
        subs = d["subscriptions"] = {}
    if not isinstance(nums, dict):
        nums = d["subscription_num"] = {}
    return subs, nums


def _ensure_shared_timeline(now=None):
    """Merge legacy per-SKU clocks into the single privilege entitlement.

    Both products grant the same privilege.  Older offline builds renewed each
    SKU independently, so a 30-day purchase made while the 180-day SKU was
    active was hidden behind the latter's later end time.  Preserve every
    active paid interval once, then keep all purchased plans on one end time.
    """
    now = int(now if now is not None else time.time())
    doc = gamedata.doc()
    subs, _nums = _stores()
    if int(doc.get(SHARED_TIMELINE_KEY) or 0) >= SHARED_TIMELINE_VERSION:
        return False

    active_rows = []
    for key, raw in subs.items():
        if not isinstance(raw, dict) or bool(raw.get("bCancel")):
            continue
        begin = max(0, int(raw.get("iBeginTime") or 0))
        end = max(0, int(raw.get("iEndTime") or 0))
        if end <= now or end <= begin:
            continue
        active_rows.append((str(key), raw, begin, end))

    if active_rows:
        shared_begin = min(row[2] for row in active_rows)
        paid_seconds = sum(row[3] - row[2] for row in active_rows)
        shared_end = max(
            max(row[3] for row in active_rows),
            shared_begin + paid_seconds,
        )
        for key, raw, _begin, _end in active_rows:
            raw["sProductId"] = _client_product_id(
                raw.get("sProductId") or key
            )
            raw["iBeginTime"] = shared_begin
            raw["iEndTime"] = shared_end
            raw["bCancel"] = False

    doc[SHARED_TIMELINE_KEY] = SHARED_TIMELINE_VERSION
    return True


def purchase(product_id, num=1, now=None, flush=True):
    """激活或续期特权卡；重复购买从当前有效结束时间继续累加。"""
    pid = int(product_id or 0)
    count = max(1, int(num or 1))
    if pid not in PRODUCTS:
        return None
    key, days = PRODUCTS[pid]
    now = int(now if now is not None else time.time())
    _ensure_shared_timeline(now)
    subs, nums = _stores()
    active = [raw for raw in subs.values()
              if isinstance(raw, dict)
              and not bool(raw.get("bCancel"))
              and int(raw.get("iEndTime") or 0) > now]
    begin = min((int(raw.get("iBeginTime") or now) for raw in active),
                default=now)
    old_end = max((int(raw.get("iEndTime") or 0) for raw in active),
                  default=now)
    end = max(now, old_end) + days * 86400 * count
    row = {
        "sProductId": _client_product_id(key),
        "iBeginTime": begin,
        "iEndTime": end,
        "bCancel": False,
    }
    subs[key] = row
    # Once either plan has been purchased, both records describe the same
    # entitlement.  Advancing every active row keeps all client-side product
    # indices valid until the shared subscription actually expires.
    for other_key, other in subs.items():
        if not isinstance(other, dict) or bool(other.get("bCancel")):
            continue
        if int(other.get("iEndTime") or 0) <= now and other_key != key:
            continue
        other["sProductId"] = _client_product_id(
            other.get("sProductId") or other_key
        )
        other["iBeginTime"] = begin
        other["iEndTime"] = end
        other["bCancel"] = False
    nums[key] = max(0, int(nums.get(key) or 0)) + count
    if flush:
        gamedata.flush()
    return dict(row)


def rows(now=None):
    """返回仍有效的客户端订阅表，不把过期卡误报为生效。"""
    now = int(now if now is not None else time.time())
    if _ensure_shared_timeline(now):
        gamedata.flush()
    subs, _nums = _stores()
    out = {}
    for key, raw in subs.items():
        if not isinstance(raw, dict):
            continue
        end = int(raw.get("iEndTime") or 0)
        if end <= now or bool(raw.get("bCancel")):
            continue
        # Early offline builds persisted the bare SKU.  The 1.6.39 client
        # keeps that row but does not set m_Privilege_IndexMap unless the
        # StoreKit prefix is present, so normalize both old and new saves.
        product = _client_product_id(raw.get("sProductId") or key)
        out[str(key)] = {
            "sProductId": product,
            "iBeginTime": max(0, int(raw.get("iBeginTime") or now)),
            "iEndTime": end,
            "bCancel": False,
        }
    return out


def numbers():
    _subs, nums = _stores()
    out = {}
    for key, value in nums.items():
        try:
            value = int(value)
        except (TypeError, ValueError):
            continue
        if value > 0:
            out[str(key)] = value
    return out


def active(now=None):
    return bool(rows(now))


def _subscription_map(tag, values):
    out = bytearray(w_header(tag, T_MAP))
    out += w_varint(len(values))
    for key, row in values.items():
        out += w_str(0, str(key))
        out += w_sbeg(0)
        out += w_str(0, str(row.get("sProductId") or key))
        out += w_pos(1, max(0, int(row.get("iBeginTime") or 0)))
        out += w_pos(2, max(0, int(row.get("iEndTime") or 0)))
        if row.get("bCancel"):
            out += w_pos(3, 1)
        out += w_send(0)
    return bytes(out)


def _number_map(tag, values):
    out = bytearray(w_header(tag, T_MAP))
    out += w_varint(len(values))
    for key, value in values.items():
        out += w_str(0, str(key))
        out += w_pos(0, max(0, int(value)))
    return bytes(out)


def role_init_fields():
    """role_init_v2 接受已含字段头的 raw bytes。空订阅不下发覆盖客户端。"""
    current = rows()
    if not current:
        return {}
    result = {"mSubscriptions": _subscription_map(79, current)}
    counts = numbers()
    if counts:
        result["mSubscriptionNum"] = _number_map(80, counts)
    return result


def push_body():
    return proto2.enc_wrap(20061, {"mSubscriptions": rows()})
