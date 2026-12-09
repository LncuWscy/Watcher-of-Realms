# -*- coding: utf-8 -*-
"""Official ActivityType 44 shop definitions loaded from the client cache.

The activity blob contains every product definition the client knows about;
it is not the server's current on-sale list.  Current products must also be
present in ``shop_live_catalog.json``.  Missing or invalid live data fails
closed so historical/test products can never fill an otherwise empty shelf.
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sdp import T_MAP, T_POS, T_SBEG, T_STR, T_VEC, parse_struct


ACTIVITY_ID = 2024022112
ACTIVITY_TYPE = 44
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_HERE))
CACHE_PATH = os.environ.get(
    "WOR_OFFICIAL_ACTIVITY_CACHE",
    os.path.join(_ROOT, "_docs", "shop", "activity-definitions.bin"),
)
LIVE_CATALOG_PATH = os.environ.get(
    "WOR_OFFICIAL_SHOP_LIVE_CATALOG",
    os.path.join(_HERE, "shop_live_catalog.json"),
)

_DATA = None


def _top(blob):
    fields, used = parse_struct(blob)
    if used != len(blob):
        raise ValueError("SDP length mismatch: %d/%d" % (used, len(blob)))
    if len(fields) == 1 and fields[0].typ == T_SBEG:
        return fields[0].value
    return fields


def _field(fields, tag):
    return next((f for f in (fields or []) if f.tag == tag), None)


def _num(fields, tag, default=0):
    f = _field(fields, tag)
    return int(f.value) if f is not None and f.typ == T_POS else int(default)


def _bytes(fields, tag, default=b""):
    f = _field(fields, tag)
    return bytes(f.value) if f is not None and f.typ == T_STR else default


def _text(fields, tag, default=""):
    raw = _bytes(fields, tag, b"")
    return raw.decode("utf-8", "replace") if raw else default


def _container(fields, tag, typ):
    f = _field(fields, tag)
    if f is None or f.typ != typ:
        return []
    return f.value[1]


def _pairs(fields, tag):
    items = _container(fields, tag, T_MAP)
    return list(zip(items[0::2], items[1::2]))


def _struct_value(field):
    return field.value if field is not None and field.typ == T_SBEG else []


def _id_nums(fields, tag):
    out = []
    for elem in _container(fields, tag, T_VEC):
        row = _struct_value(elem)
        iid = _num(row, 0)
        num = _num(row, 1)
        param = _num(row, 2)
        if iid > 0 and num > 0:
            out.append((iid, num, param))
    return out


def _parse():
    with open(CACHE_PATH, "rb") as fh:
        cache = fh.read()
    root = _top(cache)
    activities = _container(root, 0, T_VEC)
    activity_fields = None
    for elem in activities:
        fields = _struct_value(elem)
        if _num(fields, 0) == ACTIVITY_ID and _num(fields, 1) == ACTIVITY_TYPE:
            activity_fields = fields
            break
    if activity_fields is None:
        raise RuntimeError("official ActivityType 44 (%d) not found" % ACTIVITY_ID)

    languages = {}
    for key, value in _pairs(activity_fields, 26):
        if key.typ == T_STR and value.typ == T_STR:
            languages[bytes(key.value)] = bytes(value.value)

    common_blob = _bytes(activity_fields, 51)
    client_blob = _bytes(activity_fields, 52)
    common = _top(common_blob)

    product_types = {}
    shop_types = {}
    shelves = {}
    products = []

    for key, value in _pairs(common, 2):
        if key.typ != T_POS or value.typ != T_SBEG:
            continue
        fields = value.value
        shop_types[int(key.value)] = {
            "name": _text(fields, 0),
            "putOnOpen": _num(fields, 1),
            "order": _num(fields, 2),
        }

    for key, value in _pairs(common, 3):
        if key.typ != T_POS or value.typ != T_SBEG:
            continue
        fields = value.value
        shelves[int(key.value)] = {
            "shopType": _num(fields, 0),
            "regDayMin": _num(fields, 1),
            "regDayMax": _num(fields, 2),
            "index": _num(fields, 3),
            "putOnOpen": _num(fields, 4),
            "name": _text(fields, 5),
            "currencies": [int(x.value) for x in _container(fields, 6, T_VEC)
                           if x.typ == T_POS],
            "refreshType": _num(fields, 7),
            "label": _text(fields, 8),
            "openStageId": _num(fields, 10),
        }

    for key, value in _pairs(common, 0):
        if key.typ != T_POS or value.typ != T_SBEG:
            continue
        type_id = int(key.value)
        type_fields = value.value
        product_types[type_id] = {"name": _text(type_fields, 0)}
        group = _field(type_fields, 1)
        group_fields = _struct_value(group)
        for product_key, product_value in _pairs(group_fields, 0):
            if product_key.typ != T_POS or product_value.typ != T_SBEG:
                continue
            fields = product_value.value
            product_id = int(product_key.value)
            rewards = _id_nums(fields, 28)
            discount = _struct_value(_field(fields, 40))
            discount_prices = {int(k.value): {'sku': _text(_struct_value(v), 0),
                                'display': _text(_struct_value(v), 1)}
                               for k, v in _pairs(discount, 0) if k.typ == T_POS}
            if not rewards:
                iid, num = _num(fields, 15), _num(fields, 16)
                if iid > 0 and num > 0:
                    rewards = [(iid, num, 0)]
            products.append({
                "productId": product_id,
                "productType": type_id,
                "shelfId": _num(fields, 0),
                "index": _num(fields, 2),
                "preProduct": _num(fields, 3),
                "putOnShelf": _num(fields, 4),
                "beginTime": _num(fields, 5),
                "endTime": _num(fields, 6),
                "storeProductId": _text(fields, 10),
                "discountPrices": discount_prices,
                "soldOutStatus": _num(fields, 14),
                "buyMinLevel": _num(fields, 22, 1),
                "buyMaxLevel": _num(fields, 23, 100),
                "showMinLevel": _num(fields, 24, 1),
                "showMaxLevel": _num(fields, 25, 100),
                "itemId": _num(fields, 15),
                "itemNum": _num(fields, 16),
                "prices": _id_nums(fields, 17),
                "limitType": _num(fields, 18),
                "limitNum": _num(fields, 19),
                "art": _text(fields, 26),
                "rewards": rewards,
                "name": _text(fields, 29) or _text(fields, 1),
                "desc": _text(fields, 30) or _text(fields, 27),
                "tokenPrices": _id_nums(fields, 31),
                "optProductType": _num(fields, 35),
                "canBuyWithToken": _num(fields, 36),
            })

    _restore_template_predecessors(products)
    products.sort(key=lambda p: (p["shelfId"], p["index"], p["productId"]))
    ids = [p["productId"] for p in products]
    if len(ids) != len(set(ids)):
        raise RuntimeError("official shop contains duplicate product ids")
    return {
        "activity": {
            "iActivityId": ACTIVITY_ID,
            "iActivityType": ACTIVITY_TYPE,
            "bShowInList": _num(activity_fields, 16),
            "mMultiLanguage": languages,
            "sCommParamSdp": common_blob,
            "sClientParamSdp": client_blob,
        },
        "common": common_blob,
        "client": client_blob,
        "languages": languages,
        "productTypes": product_types,
        "shopTypes": shop_types,
        "shelves": shelves,
        "products": products,
    }


def _restore_template_predecessors(products):
    """Recover chain edges omitted by the reusable activity-shelf templates.

    Only accept an unambiguous edge from an authored historical chain with
    identical localized name, artwork and complete reward vector. Never infer
    a predecessor from consecutive numeric product IDs or translated titles.
    """
    def signature(row):
        return (row['name'], row['art'], tuple(row['rewards']))

    by_id = {row['productId']: row for row in products}
    templates = {}
    for row in products:
        if row['shelfId'] == 1599:
            templates.setdefault(signature(row), []).append(row)
    edges = {}
    for row in products:
        previous = by_id.get(row['preProduct'])
        if row['optProductType'] != 1 or previous is None:
            continue
        targets = templates.get(signature(row), [])
        parents = templates.get(signature(previous), [])
        if len(targets) == len(parents) == 1:
            edges.setdefault(targets[0]['productId'], set()).add(parents[0]['productId'])
    for pid, candidates in edges.items():
        row = by_id[pid]
        if len(candidates) == 1 and not row['preProduct']:
            previous = next(iter(candidates))
            if previous != pid:
                row['preProduct'] = previous


def data():
    global _DATA
    if _DATA is None:
        _DATA = _parse()
    return _DATA


def activity_record():
    return dict(data()["activity"])


def activity_status():
    return {"iActivityId": ACTIVITY_ID, "iActivityType": ACTIVITY_TYPE,
            "sStatusDataSdp": b""}


def live_product_ids():
    """Return the explicitly captured server-side on-sale product ids.

    Never fall back to all client definitions.  A malformed, missing or empty
    file intentionally means that the server advertises no products.
    """
    try:
        with open(LIVE_CATALOG_PATH, "r", encoding="utf-8-sig") as fh:
            payload = json.load(fh)
        values = payload.get("productIds", []) if isinstance(payload, dict) else payload
        if not isinstance(values, list):
            return set()
        return {int(value) for value in values if int(value) > 0}
    except (OSError, ValueError, TypeError):
        return set()


def live_catalog_revision():
    """Cache key component used by shop_sys when the live list is edited."""
    try:
        stat = os.stat(LIVE_CATALOG_PATH)
        return (LIVE_CATALOG_PATH, stat.st_mtime_ns, stat.st_size)
    except OSError:
        return (LIVE_CATALOG_PATH, 0, 0)


def catalog(now=None, active_only=True, live_only=False):
    now = int(time.time() if now is None else now)
    rows = data()["products"]
    if active_only:
        # The live list is an explicit server-side allowlist.  It may select a
        # product whose original event window has ended, which is intentional
        # for the offline server.  Applying the newer official cache's clock
        # window here would silently remove old-client-compatible products.
        live_ids = live_product_ids() if live_only else set()
        rows = [p for p in rows
                if p["productId"] in live_ids
                or p["beginTime"] <= now <= p["endTime"]]
    if live_only:
        live_ids = live_product_ids()
        rows = [p for p in rows if p["productId"] in live_ids]
    return [dict(p) for p in rows]


def by_id(product_id, now=None, active_only=True, live_only=False):
    pid = int(product_id)
    return next((p for p in catalog(now, active_only, live_only)
                 if p["productId"] == pid), None)


def stats(now=None):
    d = data()
    active = catalog(now, True, False)
    live = catalog(now, True, True)
    return {
        "activityId": ACTIVITY_ID,
        "languages": len(d["languages"]),
        "productTypes": len(d["productTypes"]),
        "shopTypes": len(d["shopTypes"]),
        "shelves": len(d["shelves"]),
        "products": len(d["products"]),
        "activeProducts": len(active),
        "activeShelves": len({p["shelfId"] for p in active}),
        "liveProducts": len(live),
        "liveShelves": len({p["shelfId"] for p in live}),
        "commonBytes": len(d["common"]),
        "clientBytes": len(d["client"]),
    }


if __name__ == "__main__":
    print(stats())
