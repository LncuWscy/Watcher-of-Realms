# -*- coding: utf-8 -*-
"""矮人商会协议处理器。数据只来自客户端导出的 BlackMarket 配置。"""
import os
import sys
import time
import math

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import cfg469
import equip_rank
import equip_store
import gamedata
import proto2
from sdp import parse_struct, T_SBEG, T_POS, T_VEC

_STATE_KEY = "black_market"
_MARKET_PATHS = (
    os.path.join(os.path.dirname(_HERE), "_docs", "muf_export", "BlackMarket.json"),
    os.path.join(os.path.dirname(os.path.dirname(_HERE)), "_docs", "muf_export", "BlackMarket.json"),
)
_COMMODITY_PATHS = (
    os.path.join(os.path.dirname(_HERE), "_docs", "muf_export", "BMCommodity.json"),
    os.path.join(os.path.dirname(os.path.dirname(_HERE)), "_docs", "muf_export", "BMCommodity.json"),
)
_PRESET_PATHS = (
    os.path.join(os.path.dirname(_HERE), "_docs", "muf_export", "BlackMarketCustomBuy.json"),
    os.path.join(os.path.dirname(os.path.dirname(_HERE)), "_docs", "muf_export", "BlackMarketCustomBuy.json"),
)
_MARKETS = None
_COMMODITIES = None
_PRESETS = None
_STATE_VERSION = 3

# One free refresh, six increasingly expensive coin refreshes, then diamonds.
# Diamond refreshes are intentionally unlimited: after the table is exhausted,
# the final price remains in force.
_REFRESH_PRICES = (
    (0, 0),
    (1, 2000), (1, 5000), (1, 10000),
    (1, 20000), (1, 40000), (1, 80000),
    (4, 5), (4, 5), (4, 10), (4, 10), (4, 15), (4, 20),
    (4, 40), (4, 60), (4, 80), (4, 100), (4, 150),
    (4, 200), (4, 300), (4, 400),
)
# The client owns a fixed 24-entry refresh-price table and derives the entry
# to render with: index = 24 - iValidCount + 1.  Our server ladder deliberately
# has one free entry, six coin entries and fourteen diamond entries, so map its
# consumed count to compatible client entries by currency group.  Keeping the
# last value at 1 also preserves the unlimited 400-diamond stage without ever
# hiding the refresh button (the client hides it when iValidCount <= 0).
_CLIENT_REFRESH_VALID_COUNTS = (
    24,                         # free: client entry 1
    21, 20, 19, 18, 17, 16,   # coin: client entries 4..9
    14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1,
)
_AUTO_REFRESH_SECONDS = 3600


def _json_table(paths, name):
    import json
    for path in paths:
        if os.path.isfile(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                hdr = data.get("hdr") or []
                return [dict(zip(hdr, row)) for row in data.get("rows") or []]
            except Exception as exc:
                print("[black_market] %s load failed: %r" % (name, exc), file=sys.stderr)
    return []


def _tables():
    global _MARKETS, _COMMODITIES, _PRESETS
    if _MARKETS is None:
        _MARKETS = _json_table(_MARKET_PATHS, "BlackMarket")
    if _COMMODITIES is None:
        # cfg469 is shipped with the server and uses the server's active client data.
        # The muf export supplements fields omitted by cfg469, notably selling ratio.
        _COMMODITIES = _json_table(_COMMODITY_PATHS, "BMCommodity")
        if not _COMMODITIES:
            hdr = cfg469.hdr("BMCommodity")
            _COMMODITIES = [dict(zip(hdr, row)) for row in cfg469.rows("BMCommodity")]
    if _PRESETS is None:
        _PRESETS = _json_table(_PRESET_PATHS, "BlackMarketCustomBuy")
    return _MARKETS or [], _COMMODITIES or [], _PRESETS or []


def _state():
    d = gamedata.doc().setdefault(_STATE_KEY, {})
    now = int(time.time())
    today = _day_key(now)
    d.setdefault("refresh_at", now)
    if _int(d.get("state_version")) < _STATE_VERSION:
        # Preserve the number of refreshes already consumed by the old five-
        # attempt implementation only when it belongs to today. An upgrade
        # after midnight starts a fresh daily ladder and discards stale goods.
        old_left = max(0, min(5, _int(d.get("valid_count"), 5)))
        same_day = _day_key(_int(d.get("refresh_at"), now)) == today
        d["manual_refresh_count"] = 5 - old_left if same_day else 0
        d["refresh_day"] = today
        if not same_day:
            d["goods"] = None
            d["refresh_at"] = now
        d["state_version"] = _STATE_VERSION
    d.setdefault("manual_refresh_count", 0)
    d.setdefault("refresh_day", today)
    d.setdefault("unlocked", [])
    d.setdefault("preset", [])
    d.setdefault("goods", None)
    if _int(d.get("refresh_day")) != today:
        d["refresh_day"] = today
        d["manual_refresh_count"] = 0
        d["refresh_at"] = now
        d["goods"] = None
    return d


def _int(value, default=0):
    try:
        return int(value)
    except (ValueError, TypeError):
        return default


def _day_key(timestamp=None):
    lt = time.localtime(int(timestamp if timestamp is not None else time.time()))
    return lt.tm_year * 10000 + lt.tm_mon * 100 + lt.tm_mday


def _refresh_cost(state=None):
    state = state or _state()
    used = max(0, _int(state.get("manual_refresh_count")))
    return _REFRESH_PRICES[min(used, len(_REFRESH_PRICES) - 1)]


def _next_auto_refresh(timestamp):
    """Match the client's hourly BlackMarketData refresh calculation."""
    timestamp = max(0, _int(timestamp))
    return ((timestamp // _AUTO_REFRESH_SECONDS) + 1) * _AUTO_REFRESH_SECONDS


def _parse_triplets(raw):
    """m_Commodity is itemId,count,param; entries are semicolon-delimited."""
    out = []
    for part in str(raw or "").strip().strip(";").split(";"):
        bits = part.strip().split(",")
        if len(bits) < 2:
            bits = part.strip().split()
        if len(bits) < 2:
            continue
        try:
            item_id, number = int(bits[0]), int(bits[1])
        except (TypeError, ValueError):
            continue
        param = _int(bits[2]) if len(bits) > 2 else 0
        if item_id > 0 and number > 0:
            out.append((item_id, number, param))
    return out


def _parse_cost(raw):
    """m_Price is a list of [currency item id, amount] pairs."""
    if not isinstance(raw, (list, tuple)):
        return []
    out = []
    for pair in raw:
        if not isinstance(pair, (list, tuple)) or len(pair) < 2:
            continue
        iid, num = _int(pair[0]), _int(pair[1])
        if iid > 0 and num > 0:
            out.append({"iID": iid, "iNum": num, "iParam": 0})
    return out


def _discount_ratio(raw, good_id, seed=0):
    if not isinstance(raw, (list, tuple)):
        return 10000
    pairs = []
    if len(raw) >= 2 and not isinstance(raw[0], (list, tuple)):
        raw = [raw[:2]]
    for pair in raw:
        if isinstance(pair, (list, tuple)) and len(pair) >= 2:
            ratio, weight = _int(pair[0], -1), _int(pair[1], 0)
            if 0 < ratio <= 10000 and weight > 0:
                pairs.append((ratio, weight))
    if not pairs:
        return 10000
    total = sum(weight for _, weight in pairs)
    pick = (_int(good_id) + _int(seed) * 7919) % total
    for ratio, weight in pairs:
        if pick < weight:
            return ratio
        pick -= weight
    return pairs[0][0]


def _client_good_price(original_price, selling_ratio=0, discount=0):
    """Mirror BlackMarketData.GetGoodPrice, including display rounding."""
    price = float(max(0, _int(original_price)))
    if _int(selling_ratio) > 0:
        price *= _int(selling_ratio) / 10000.0
    if _int(discount) > 0:
        price *= _int(discount) / 10000.0
    if price > 1000:
        price = math.floor(price / 100) * 100
    elif price > 100:
        price = math.floor(price / 10) * 10
    else:
        price = math.floor(price)
    return max(1, int(price))


def _normalize_cached_equip_prices(goods):
    """Upgrade cached shelves created with the equipment ratio applied twice."""
    changed = False
    for good in goods or []:
        if not isinstance(good, dict) or _int(good.get("type")) != 1:
            continue
        equip = cfg469.equip(_int(good.get("item_id"))) or {}
        base = _int(equip.get("m_BasePrice"))
        if base <= 0:
            continue
        ratio = _int(good.get("selling_ratio"))
        discount = _int(good.get("discount"))
        cost_id = _int((good.get("cost") or [{}])[0].get("iID"), 1)
        cost = [{"iID": cost_id, "iNum": _client_good_price(base, ratio, discount),
                 "iParam": 0}]
        if good.get("original_price") != base or good.get("cost") != cost:
            good["original_price"] = base
            good["cost"] = cost
            changed = True
    return changed


def _market_groups(market):
    """Return the configured commodity groups for one display slot.

    A BlackMarket row is one client slot.  ``m_RandomGroup`` contains fallback
    groups for different progression conditions; expanding every entry creates
    several goods for one slot and makes the client index them as unrelated
    BlackMarket rows.
    """
    out = []
    for entry in str(market.get("m_RandomGroup") or "").strip().strip(";").split(";"):
        parts = entry.split(",")
        group_id = _int(parts[0] if parts else 0)
        if group_id > 0:
            out.append(group_id)
    return out


def _pick_group_row(rows, market_id, group_id, seed=0):
    candidates = []
    for row in rows:
        content = _parse_triplets(row.get("m_Commodity"))
        if not content:
            continue
        weight = max(0, _int(row.get("m_Weights")))
        if weight:
            candidates.append((row, weight))
    if not candidates:
        candidates = [(r, 1) for r in rows if _parse_triplets(r.get("m_Commodity"))]
    if not candidates:
        return None
    total = sum(weight for _, weight in candidates)
    # Stable per market/group so reconnects don't silently reshuffle offers.
    pick = (market_id * 104729 + group_id * 7919 + _int(seed) * 15485863) % total
    for row, weight in candidates:
        if pick < weight:
            return row
        pick -= weight
    return candidates[0][0]


def _make_goods(force=False):
    markets, commodities, _ = _tables()
    state = _state()
    now = int(time.time())
    cached = state.get("goods")
    valid_slots = sorted(_int(m.get("m_ID")) for m in markets
                         if isinstance(m, dict) and _int(m.get("m_ID")) > 0)
    cached_slots = (sorted(_int(g.get("index")) for g in cached)
                    if (isinstance(cached, list)
                        and all(isinstance(g, dict) for g in cached)) else [])
    if cached and now >= _next_auto_refresh(state.get("refresh_at")):
        force = True
    native_cached = {}
    # Preserve other slots and their purchase counts during the one-time migration.
    if isinstance(cached, list) and any(isinstance(g, dict) and
            990000 <= _int(g.get('good_id')) <= 990045 for g in cached):
        if not force and cached_slots == valid_slots:
            native_cached = {_int(g.get('index')): g for g in cached
                             if not 990000 <= _int(g.get('good_id')) <= 990045}
        force = True
    if (not force and isinstance(cached, list)
            and cached_slots == valid_slots):
        changed = _normalize_cached_equip_prices(cached)
        if changed:
            gamedata.flush()
        return cached
    seed = _int(state.get("manual_refresh_count")) + _int(state.get("refresh_day"))

    by_group = {}
    for row in commodities:
        gid = _int(row.get("m_GroupID"))
        if gid > 0:
            by_group.setdefault(gid, []).append(row)

    goods = []
    unlocked = set(_int(x) for x in state.get("unlocked", []))
    for market in sorted(markets, key=lambda x: _int(x.get("m_ID"))):
        market_id = _int(market.get("m_ID"))
        if market_id <= 0:
            continue
        row = None
        gid = 0
        for candidate_gid in _market_groups(market):
            rows = sorted(by_group.get(candidate_gid, []), key=lambda x: _int(x.get("m_ID")))
            row = _pick_group_row(rows, market_id, candidate_gid, seed)
            if row is not None:
                gid = candidate_gid
                break
        if row is None:
            continue
        good_id = _int(row.get("m_ID"))
        content = _parse_triplets(row.get("m_Commodity"))
        typ = _int(row.get("m_Type"))
        discount = _discount_ratio(row.get("m_Discount"), good_id, seed)
        costs = _parse_cost(row.get("m_Price"))
        original_price = sum(x["iNum"] for x in costs)
        selling_ratio = 0
        if typ == 1 and not costs:
            equip = cfg469.equip(content[0][0]) or {}
            selling_ratio = _int(row.get("m_SellingPriceRatio"))
            base = _int(equip.get("m_BasePrice"))
            if selling_ratio > 0 and base > 0:
                original_price = base
                costs = [{"iID": 1,
                          "iNum": _client_good_price(base, selling_ratio, discount),
                          "iParam": 0}]
        elif costs and discount < 10000:
            costs = [dict(c, iNum=max(1, c["iNum"] * discount // 10000)) for c in costs]
        if not good_id or not content or not costs:
            continue
        item_id, number, param = content[0]
        unlock_cost = _parse_cost(market.get("m_Unlock"))
        goods.append({
            # CmdBlackMarketItemData carries no item ID.  The client resolves
            # it through the BlackMarket row selected by iIndex (1..12).
            "good_id": good_id, "market_id": market_id, "index": market_id,
            "item_id": item_id, "number": number, "param": param,
            "cost": costs, "type": typ, "selling_ratio": selling_ratio,
            "discount": discount, "original_price": original_price,
            "unlock_cost": unlock_cost,
            "unlocked": 1 if not unlock_cost or market_id in unlocked else 0,
            "buy_num": 0,
        })
    if native_cached:
        goods = [native_cached.get(_int(g.get('index')), g) for g in goods]
        _normalize_cached_equip_prices(goods)
    state["goods"] = goods
    state["refresh_at"] = now
    gamedata.flush()
    return goods


def _refresh_data():
    state = _state()
    item_id, price = _refresh_cost(state)
    used = max(0, _int(state.get("manual_refresh_count")))
    valid_count = _CLIENT_REFRESH_VALID_COUNTS[
        min(used, len(_CLIENT_REFRESH_VALID_COUNTS) - 1)]
    return {"iRefreshTime": _int(state.get("refresh_at")),
            "iValidCount": valid_count,
            "iDiamondPrice": price if item_id == 4 else 0}


def _item_data(good, index):
    # Despite its name, iNumber is the BMCommodity config ID.  The client uses
    # it to resolve both GoodId and GoodNum.  Sending the stack count here makes
    # common quantities (1/3/5) get treated as config IDs, producing GoodId=0
    # entries and crashing the BlackMarket shelf renderer.
    return {"iIndex": good["index"], "iNumber": good["good_id"],
            "iBuyNum": _int(good.get("buy_num")), "bUnlock": good["unlocked"],
            "iBuyType": good["cost"][0]["iID"],
            "iOriginalPrice": good["original_price"],
            "iDiscount": good["discount"], "vCost": good["cost"]}


def _equip_data(good, index):
    # UID 0 and BMCommodity's third value (which is not a star level) make the
    # client classify a fresh equipment offer as sold out. Build a deterministic
    # preview only; the purchased item gets a real persistent UID later.
    uid = 1000000000 + ((_int(good["index"]) * 1000003
                         + _int(good["good_id"])) % 900000000)
    star = equip_rank.star_for(good["item_id"], uid)
    preview = {"iItemUid": uid, "iItemId": good["item_id"],
               "iStarLvl": star, "iLevel": 0}
    equip_store.refresh(preview, force=True)
    return {"iIndex": good["index"], "iGoodId": good["item_id"],
            "iBuyNum": _int(good.get("buy_num")),
            "bUnlock": good["unlocked"], "iBuyType": good["cost"][0]["iID"],
            "iOriginalPrice": good["original_price"], "iDiscount": good["discount"],
            "iStarLvl": star, "vViceAttrList": preview.get("vViceAttrList") or [],
            "vMasterAttrList": preview.get("vMasterAttrList") or [],
            "vCost": good["cost"], "iUid": uid,
            "iSellingPriceRatio": good.get("selling_ratio", 0)}


def _wire_goods():
    goods = _make_goods()
    items, equips = [], []
    for index, good in enumerate(goods, 1):
        if good["type"] == 1:
            equips.append(_equip_data(good, index))
        else:
            items.append(_item_data(good, index))
    return items, equips


def _response(op):
    items, equips = _wire_goods()
    return proto2.enc_wrap(op, {"vBlackMarketItemData": items,
                                "stRefreshData": _refresh_data(),
                                "vBlackMarketEquipData": equips})


def _top(cs):
    if not cs:
        return []
    fields, _ = parse_struct(cs)
    return fields[0].value if len(fields) == 1 and fields[0].typ == T_SBEG else fields


def _int_field(fields, tag, default=0):
    for f in fields:
        if f.tag == tag and f.typ == T_POS:
            return f.value
    return default


def _vec_int(fields, tag):
    for f in fields:
        if f.tag == tag and f.typ == T_VEC:
            return [_int(x.value) for x in f.value[1] if x.typ == T_POS]
    return []


def _buy(good, index, ctx=None):
    # Validate the full transaction before mutating currency or inventory.
    if (not good or not good["unlocked"] or not good["cost"]
            or _int(good.get("buy_num")) > 0):
        return False
    totals = {}
    for cost in good["cost"]:
        item_id = _int(cost.get("iID"))
        totals[item_id] = totals.get(item_id, 0) + _int(cost.get("iNum"))
    if not all(item_id > 0 and number > 0
               and gamedata.item_count(item_id) >= number
               for item_id, number in totals.items()):
        return False
    if good["type"] == 1 and not cfg469.equip(good["item_id"]):
        return False
    hero_base = cfg469.item_hero_base(good["item_id"])
    if hero_base:
        import hero_roster
        if not hero_roster.grantable(hero_base):
            return False
    for item_id, number in totals.items():
        if not gamedata.spend_item(item_id, number):
            return False

    result = {"item_id": good["item_id"], "number": good["number"],
              "param": good.get("param", 0)}
    equip = None
    hero = None
    new_base = None
    granted_item = None
    if good["type"] == 1:
        equip = equip_store.create(good["item_id"])
        if not equip:
            for item_id, number in totals.items():
                gamedata.add_item(item_id, number)
            return False
        result["param"] = _int(equip.get("iItemUid"))
    elif hero_base:
        first_copy = hero_base not in set(gamedata.own_base_ids())
        hero = gamedata.add_hero(hero_base)
        if not hero:
            for item_id, number in totals.items():
                gamedata.add_item(item_id, number)
            return False
        hero_uid = _int(hero.get("iHeroId"))
        if first_copy:
            new_base = (hero_base, _int(hero.get("iHeroId")))
        result["param"] = hero_uid
    else:
        gamedata.add_item(good["item_id"], good["number"])
    # Each BlackMarket row is a single offer. Persist this before sending the
    # success response so reconnects cannot buy the same shelf item again.
    good["buy_num"] = 1
    import quest_progress
    quest_progress.record('black_market', item_id=good['item_id'],
                          equipment=bool(equip))
    quest_progress.record('black_market_item', good['number'], item_id=good['item_id'],
                          equipment=bool(equip))
    gamedata.flush()
    if isinstance(ctx, dict):
        box = ctx.setdefault("shop_push", {"items": [], "currency": {}, "equip": [],
                                             "artifact": [], "heroes": [],
                                             "new_base": [], "cost": [], "fresh": False})
        for key, default in (("items", []), ("currency", {}), ("equip", []),
                             ("artifact", []), ("heroes", []), ("new_base", []),
                             ("cost", [])):
            box.setdefault(key, default)
        box["cost"].extend((item_id, -number) for item_id, number in totals.items())
        if equip:
            box["equip"].append(equip)
        elif hero:
            box["heroes"].append(hero)
            if new_base:
                box["new_base"].append(new_base)
        elif granted_item and granted_item[0] in (1, 3, 4):
            key = {1: "coin", 3: "energy", 4: "diamond"}[granted_item[0]]
            box["currency"][key] = int(gamedata.currency().get(key, 0))
        elif granted_item:
            box["items"].append(granted_item)
        elif good["item_id"] in (1, 3, 4):
            key = {1: "coin", 3: "energy", 4: "diamond"}[good["item_id"]]
            box["currency"][key] = int(gamedata.currency().get(key, 0))
        else:
            box["items"].append((good["item_id"], good["number"]))
    return result


def h_open(ctx):
    return _response(21502), "BlackMarket_Open(%d goods)" % len(_make_goods())


def h_refresh(ctx):
    state = _state()
    item_id, price = _refresh_cost(state)
    if item_id and gamedata.item_count(item_id) < price:
        ctx["shop_push"] = {"skip": True}
        return _response(21504), "BlackMarket_Refresh(insufficient item %d)" % item_id
    if item_id and not gamedata.spend_item(item_id, price):
        ctx["shop_push"] = {"skip": True}
        return _response(21504), "BlackMarket_Refresh(spend failed item %d)" % item_id
    state["goods"] = None
    state["manual_refresh_count"] = _int(state.get("manual_refresh_count")) + 1
    state["refresh_at"] = int(time.time())
    if item_id:
        ctx["shop_push"] = {"cost": [(item_id, -price)]}
    else:
        ctx["shop_push"] = {"skip": True}
    return _response(21504), "BlackMarket_Refresh(item=%d price=%d count=%d)" % (
        item_id, price, state["manual_refresh_count"])


def h_refresh_time(ctx):
    # A refresh-time request can be the first packet after the hourly timer
    # expires. Rotate the cached shelf before returning the new timer anchor.
    _make_goods()
    return proto2.enc_wrap(21506, {"stRefreshData": _refresh_data()}), "BlackMarket_RefreshTime"


def h_unlock(ctx):
    fields = _top(ctx.get("cs") or b"")
    index = _int_field(fields, 0)
    goods = _make_goods()
    good = next((g for g in goods if g["index"] == index), None)
    cost = good.get("unlock_cost", []) if good else []
    can_unlock = bool(good) and (good["unlocked"] or
                                 all(gamedata.item_count(c["iID"]) >= c["iNum"]
                                     for c in cost))
    spent = []
    if can_unlock and not good["unlocked"]:
        for entry in cost:
            if not gamedata.spend_item(entry["iID"], entry["iNum"]):
                can_unlock = False
                break
            spent.append((entry["iID"], -entry["iNum"]))
    if can_unlock and good:
        good["unlocked"] = 1
        state = _state()
        state["unlocked"] = sorted(set(_int(x) for x in state.get("unlocked", [])) | {index})
        gamedata.flush()
        if spent:
            ctx["shop_push"] = {"cost": spent}
        else:
            ctx["shop_push"] = {"skip": True}
    else:
        ctx["shop_push"] = {"skip": True}
    return proto2.enc_wrap(21508, {}), "BlackMarket_UnlockIndex(%d)" % index


def h_buy(ctx):
    fields = _top(ctx.get("cs") or b"")
    index = _int_field(fields, 0)
    # tag 1 is uiShopSign, not a BlackMarket row id.
    goods = _make_goods()
    good = next((g for g in goods if g["index"] == index), None)
    result = _buy(good, index, ctx)
    bought = []
    if result:
        bought = [{"iID": result["item_id"], "iNum": result["number"],
                   "iParam": result["param"]}]
    else:
        ctx["shop_push"] = {"skip": True}
    return proto2.enc_wrap(21509, {"vBuyItem": bought}), "BlackMarket_BuyItem(%d,%s)" % (index, bool(result))


def h_preset_list(ctx):
    state = _state()
    ids = state.get("preset") or []
    return proto2.enc_wrap(21512, {"vPresetPlanGoodIds": ids}), "BlackMarket_ListPresetPlan"


def h_preset_update(ctx):
    fields = _top(ctx.get("cs") or b"")
    # The request contains BMCommodity.m_ID values, not preset-template IDs.
    valid_ids = set(_int(r.get("m_ID")) for r in _tables()[1])
    ids = [x for x in _vec_int(fields, 0) if x in valid_ids]
    _state()["preset"] = ids
    gamedata.flush()
    return proto2.enc_wrap(21514, {"vPresetPlanGoodIds": ids}), "BlackMarket_UpdatePresetPlan"


def h_preset_buy(ctx):
    fields = _top(ctx.get("cs") or b"")
    indexes = _vec_int(fields, 0)
    goods = _make_goods()
    bought = []
    for index in indexes:
        good = next((g for g in goods if g["index"] == index), None)
        result = _buy(good, index, ctx)
        if result:
            bought.append({"iID": result["item_id"], "iNum": result["number"],
                           "iParam": result["param"]})
    if not bought:
        ctx["shop_push"] = {"skip": True}
    return proto2.enc_wrap(21516, {"vBuyItems": bought}), "BlackMarket_BuyPresetItem(%d)" % len(bought)


HANDLERS = {
    21501: h_open, 21503: h_refresh, 21505: h_refresh_time,
    21507: h_unlock, 21510: h_buy, 21511: h_preset_list,
    21513: h_preset_update, 21515: h_preset_buy,
}


def _selftest():
    import tempfile

    import state
    from sdp import w_sbeg, w_send, w_pos, w_vec

    # Never let a module self-test touch the player's real save.
    state.SAVE_PATH = os.path.join(tempfile.mkdtemp(prefix="wor_black_market_"),
                                   "save.json")
    gamedata._D = None
    gamedata.load()

    sample = {
        "index": 4, "good_id": 286, "item_id": 1001, "number": 1,
        "buy_num": 0, "unlocked": 1, "type": 0,
        "original_price": 20, "discount": 10000,
        "cost": [{"iID": 4, "iNum": 20, "iParam": 0}],
    }

    def reward_ids(packet):
        fields, used = parse_struct(packet)
        assert used == len(packet)
        top = (fields[0].value
               if len(fields) == 1 and fields[0].typ == T_SBEG else fields)
        rewards = next((f for f in top if f.tag == 0 and f.typ == T_VEC), None)
        if rewards is None:
            return []
        result = []
        for entry in rewards.value[1]:
            if entry.typ != T_SBEG:
                continue
            item_id = next((f.value for f in entry.value
                            if f.tag == 0 and f.typ == T_POS), 0)
            result.append(item_id)
        assert rewards.value[0] == len(result)
        return result

    wire = _item_data(sample, 4)
    assert wire["iIndex"] == 4
    assert wire["iNumber"] == 286, "iNumber must be BMCommodity.m_ID"
    assert wire["iNumber"] != sample["number"], "stack count leaked into config ID"
    assert wire["iBuyType"] == 4, "iBuyType must be the payment item ID"
    assert _item_data(dict(sample, buy_num=1), 4)["iBuyNum"] == 1

    coin_sample = dict(sample, cost=[{"iID": 1, "iNum": 20, "iParam": 0}])
    assert _item_data(coin_sample, 4)["iBuyType"] == 1

    assert _client_good_price(400, 60000, 8000) == 1900
    cached_equip = {
        "type": 1, "item_id": 710201, "selling_ratio": 60000,
        "discount": 8000, "original_price": 2400,
        "cost": [{"iID": 1, "iNum": 1920, "iParam": 0}],
    }
    cached_base = _int((cfg469.equip(cached_equip["item_id"]) or {}).get("m_BasePrice"))
    assert cached_base > 0
    assert _normalize_cached_equip_prices([cached_equip])
    assert cached_equip["original_price"] == cached_base
    assert cached_equip["cost"][0]["iNum"] == _client_good_price(
        cached_base, 60000, 8000)
    assert not _normalize_cached_equip_prices([cached_equip])

    goods = _make_goods()
    assert len(goods) == len(_tables()[0]) == 12
    shape_goods = [g for g in goods if 70000 <= _int(g.get("item_id")) <= 70045]
    assert not shape_goods, "Shape boxes belong to official shelf 3101, not BlackMarket"
    equip_goods = [g for g in goods if g["type"] == 1]
    assert equip_goods, "active market roll must include equipment"
    for good in equip_goods:
        preview = _equip_data(good, good["index"])
        base = _int((cfg469.equip(good["item_id"]) or {}).get("m_BasePrice"))
        assert good["original_price"] == base
        assert good["cost"][0]["iNum"] == _client_good_price(
            base, good["selling_ratio"], good["discount"])
        assert preview["iUid"] > 0
        assert 1 <= preview["iStarLvl"] <= 13
        assert preview["vMasterAttrList"], "equipment preview needs a main attribute"
        assert preview["vViceAttrList"], "equipment preview needs vice attributes"
        assert preview["iBuyNum"] == 0
    open_packet, _ = h_open({})
    open_fields, used = parse_struct(open_packet)
    assert used == len(open_packet)
    open_top = (open_fields[0].value
                if len(open_fields) == 1 and open_fields[0].typ == T_SBEG
                else open_fields)
    equip_vec = next(f for f in open_top if f.tag == 2 and f.typ == T_VEC)
    assert equip_vec.value[0] == len(equip_goods)

    expected_costs = [
        (0, 0),
        (1, 2000), (1, 5000), (1, 10000),
        (1, 20000), (1, 40000), (1, 80000),
        (4, 5), (4, 5), (4, 10), (4, 10), (4, 15), (4, 20),
        (4, 40), (4, 60), (4, 80), (4, 100), (4, 150),
        (4, 200), (4, 300), (4, 400),
    ]
    assert list(_REFRESH_PRICES) == expected_costs
    assert len(_CLIENT_REFRESH_VALID_COUNTS) == len(_REFRESH_PRICES)
    assert _refresh_cost({"manual_refresh_count": 999}) == (4, 400)
    assert _CLIENT_REFRESH_VALID_COUNTS[0] == 24
    assert all(16 <= value <= 21
               for value in _CLIENT_REFRESH_VALID_COUNTS[1:7])
    assert all(1 <= value <= 14
               for value in _CLIENT_REFRESH_VALID_COUNTS[7:])

    daily = _state()
    daily.update({"refresh_day": _day_key(time.time() - 86400),
                  "manual_refresh_count": 20, "goods": ["stale"]})
    daily = _state()
    assert daily["manual_refresh_count"] == 0 and daily["goods"] is None
    goods = _make_goods()

    now = int(time.time())
    original_state = globals()["_state"]
    try:
        globals()["_state"] = lambda: {
            "refresh_at": now, "manual_refresh_count": 0,
        }
        refresh = _refresh_data()
    finally:
        globals()["_state"] = original_state
    assert refresh["iRefreshTime"] == now, "refresh time must be a Unix timestamp"
    assert refresh["iValidCount"] == 24
    assert refresh["iDiamondPrice"] == 0
    assert _next_auto_refresh(now) > now

    packet = proto2.enc_wrap(21502, {
        "vBlackMarketItemData": [wire],
        "stRefreshData": refresh,
        "vBlackMarketEquipData": [],
    })
    fields, _ = parse_struct(packet)
    top = fields[0].value if len(fields) == 1 and fields[0].typ == T_SBEG else fields
    item_vec = next(f for f in top if f.tag == 0 and f.typ == T_VEC)
    elements = [f for f in item_vec.value[1] if f.typ == T_SBEG]
    assert len(elements) == 1
    number_field = next(f for f in elements[0].value if f.tag == 1 and f.typ == T_POS)
    assert number_field.value == 286, "encoded iNumber must be BMCommodity.m_ID"
    buy_type_field = next(f for f in elements[0].value if f.tag == 4 and f.typ == T_POS)
    assert buy_type_field.value == 4, "encoded iBuyType must be the payment item ID"
    refresh_field = next(f for f in top if f.tag == 1 and f.typ == T_SBEG)
    refresh_time = next(f for f in refresh_field.value if f.tag == 0 and f.typ == T_POS)
    assert refresh_time.value == now
    valid_count_field = next(f for f in refresh_field.value
                             if f.tag == 1 and f.typ == T_POS)
    assert valid_count_field.value == 24

    refresh_state = {"manual_refresh_count": 0, "goods": ["cached"],
                     "refresh_at": now}
    original_response = globals()["_response"]
    original_item_count = gamedata.item_count
    original_spend_item = gamedata.spend_item
    balance = {1: 1000000, 4: 1000000}
    try:
        globals()["_state"] = lambda: refresh_state
        globals()["_response"] = lambda op: op
        gamedata.item_count = lambda item_id: balance.get(item_id, 0)

        def spend_refresh(item_id, number):
            if balance.get(item_id, 0) < number:
                return False
            balance[item_id] -= number
            return True

        gamedata.spend_item = spend_refresh
        for used, (item_id, price) in enumerate(expected_costs[:9]):
            assert refresh_state["manual_refresh_count"] == used
            refresh_state["goods"] = ["cached"]
            ctx = {}
            body, _ = h_refresh(ctx)
            assert body == 21504
            assert refresh_state["manual_refresh_count"] == used + 1
            assert refresh_state["goods"] is None
            refresh_wire = _refresh_data()
            assert refresh_wire["iValidCount"] == (
                _CLIENT_REFRESH_VALID_COUNTS[
                    min(used + 1, len(_CLIENT_REFRESH_VALID_COUNTS) - 1)])
            assert refresh_wire["iDiamondPrice"] == (
                _REFRESH_PRICES[min(used + 1, len(_REFRESH_PRICES) - 1)][1]
                if _REFRESH_PRICES[min(used + 1, len(_REFRESH_PRICES) - 1)][0] == 4
                else 0)
            if item_id:
                assert ctx["shop_push"]["cost"] == [(item_id, -price)]
            else:
                assert ctx["shop_push"]["skip"] is True

        refresh_state.update({"manual_refresh_count": 999, "goods": ["cached"]})
        ctx = {}
        h_refresh(ctx)
        assert refresh_state["manual_refresh_count"] == 1000
        assert ctx["shop_push"]["cost"] == [(4, -400)]
        assert _refresh_data()["iValidCount"] == 1

        balance[4] = 0
        refresh_state.update({"manual_refresh_count": 999, "goods": ["cached"]})
        ctx = {}
        h_refresh(ctx)
        assert refresh_state["manual_refresh_count"] == 999
        assert refresh_state["goods"] == ["cached"]
        assert ctx["shop_push"]["skip"] is True
    finally:
        globals()["_state"] = original_state
        globals()["_response"] = original_response
        gamedata.item_count = original_item_count
        gamedata.spend_item = original_spend_item

    wanted_preset = [910, 917, 732]
    preset_cs = (w_sbeg(0)
                 + w_vec(0, [w_pos(0, value) for value in wanted_preset])
                 + w_send(0))
    h_preset_update({"cs": preset_cs})
    assert _state()["preset"] == wanted_preset

    equip_good = dict(equip_goods[0], unlocked=1, buy_num=0)
    for cost in equip_good["cost"]:
        gamedata.add_item(cost["iID"], cost["iNum"])
    before_equips = len(gamedata.equips())
    equip_ctx = {}
    assert _buy(equip_good, equip_good["index"], equip_ctx)
    assert len(gamedata.equips()) == before_equips + 1
    assert equip_good["buy_num"] == 1
    bought_equip = equip_ctx["shop_push"]["equip"][0]
    assert bought_equip["iItemUid"] > 0
    assert bought_equip["vMasterAttrList"] and bought_equip["vViceAttrList"]

    # Equipment must stay in the success response so the client broadcasts the
    # shelf update. A client compatibility patch renders the real UID instead
    # of the generic reward form's maxed template.
    import equip_handlers
    import shop_handlers

    original_make_goods = globals()["_make_goods"]
    fixed_equip = dict(equip_good, index=6, good_id=198, item_id=710201,
                       number=1, param=10003, buy_num=0, unlocked=1, type=1,
                       cost=[{"iID": 1, "iNum": 20, "iParam": 0}])
    gamedata.add_item(1, 100)
    before_equips = len(gamedata.equips())
    try:
        globals()["_make_goods"] = lambda: [fixed_equip]
        buy_cs = w_sbeg(0) + w_pos(0, fixed_equip["index"]) + w_send(0)
        endpoint_ctx = {"cs": buy_cs}
        packet, _ = h_buy(endpoint_ctx)
        assert reward_ids(packet) == [710201]
        assert len(gamedata.equips()) == before_equips + 1
        endpoint_equip = endpoint_ctx["shop_push"]["equip"][0]
        assert endpoint_equip["iItemId"] == 710201
        assert endpoint_equip["iStarLvl"] == 5
        assert endpoint_equip["iLevel"] == 0
        shop_ops = [entry[0] for entry in shop_handlers.pushes(21510, endpoint_ctx)]
        equip_ops = [entry[0] for entry in equip_handlers.pushes(21510, endpoint_ctx)]
        assert 20004 in shop_ops and 20114 in equip_ops

        mixed_equip = dict(fixed_equip, index=7, buy_num=0)
        mixed_item = dict(sample, index=8, item_id=13016, number=3,
                          buy_num=0, cost=[{"iID": 1, "iNum": 20, "iParam": 0}])
        globals()["_make_goods"] = lambda: [mixed_equip, mixed_item]
        preset_cs = (w_sbeg(0)
                     + w_vec(0, [w_pos(0, mixed_equip["index"]),
                                 w_pos(0, mixed_item["index"])])
                     + w_send(0))
        preset_ctx = {"cs": preset_cs}
        packet, _ = h_preset_buy(preset_ctx)
        assert reward_ids(packet) == [710201, 13016]
        assert not preset_ctx["shop_push"].get("skip")
        assert len(preset_ctx["shop_push"]["equip"]) == 1
        preset_shop_ops = [entry[0] for entry in
                           shop_handlers.pushes(21515, preset_ctx)]
        preset_equip_ops = [entry[0] for entry in
                            equip_handlers.pushes(21515, preset_ctx)]
        assert 20004 in preset_shop_ops and 20007 in preset_shop_ops
        assert 20114 in preset_equip_ops
    finally:
        globals()["_make_goods"] = original_make_goods

    purchase = dict(sample, item_id=13016, number=3, param=0,
                    cost=[{"iID": 1, "iNum": 20, "iParam": 0}])
    balance = {1: 100, 13016: 0}
    original_gamedata = {
        name: getattr(gamedata, name)
        for name in ("item_count", "spend_item", "add_item", "flush")
    }
    try:
        gamedata.item_count = lambda item_id: balance.get(item_id, 0)

        def spend_item(item_id, number):
            if balance.get(item_id, 0) < number:
                return False
            balance[item_id] -= number
            return True

        gamedata.spend_item = spend_item
        gamedata.add_item = lambda item_id, number: balance.__setitem__(
            item_id, balance.get(item_id, 0) + number)
        gamedata.flush = lambda: None
        ctx = {}
        first = _buy(purchase, purchase["index"], ctx)
        second = _buy(purchase, purchase["index"], ctx)
        assert first and not second, "a shelf item must only be purchasable once"
        assert balance == {1: 80, 13016: 3}
        assert purchase["buy_num"] == 1
        assert ctx["shop_push"]["cost"] == [(1, -20)]
        assert ctx["shop_push"]["items"] == [(13016, 3)]
        assert "black_market_push" not in ctx
        assert "black_market_fresh" not in ctx
    finally:
        for name, function in original_gamedata.items():
            setattr(gamedata, name, function)

    # Hero offers are item IDs on the wire but must grant a persistent hero
    # instance. Repeat acquisitions keep their own UID, matching summons.
    import hero_roster

    owned_before = set(gamedata.own_base_ids())
    hero_count_before = len(gamedata.doc()["heroes"])
    hero_offer = None
    for row in _tables()[1]:
        content = _parse_triplets(row.get("m_Commodity"))
        if not content:
            continue
        item_id, number, param = content[0]
        base_id = cfg469.item_hero_base(item_id)
        if base_id and base_id not in owned_before and hero_roster.grantable(base_id):
            hero_offer = {
                "index": 1, "good_id": _int(row.get("m_ID")),
                "item_id": item_id, "number": number, "param": param,
                "buy_num": 0, "unlocked": 1, "type": 0,
                "original_price": 1, "discount": 10000,
                "cost": [{"iID": 1, "iNum": 1, "iParam": 0}],
            }
            break
    assert hero_offer, "BMCommodity needs at least one grantable hero offer"
    hero_base = cfg469.item_hero_base(hero_offer["item_id"])
    gamedata.add_item(1, 2)
    hero_ctx = {}
    first_hero = _buy(hero_offer, hero_offer["index"], hero_ctx)
    assert first_hero and first_hero["param"] > 0
    assert hero_base in set(gamedata.own_base_ids())
    assert len(gamedata.doc()["heroes"]) == hero_count_before + 1
    hero_ops = [entry[0] for entry in shop_handlers.pushes(21510, hero_ctx)]
    assert 20008 in hero_ops and 20119 in hero_ops and 20117 not in hero_ops

    hero_count = len(gamedata.doc()["heroes"])
    hero_offer["buy_num"] = 0
    gamedata.add_item(1, 1)
    duplicate_ctx = {}
    second_hero = _buy(hero_offer, hero_offer["index"], duplicate_ctx)
    assert second_hero and second_hero["param"] > 0
    assert second_hero["param"] != first_hero["param"]
    assert len(gamedata.doc()["heroes"]) == hero_count + 1
    duplicate_ops = [entry[0] for entry in shop_handlers.pushes(21510, duplicate_ctx)]
    assert 20008 in duplicate_ops and 20119 not in duplicate_ops
    assert not duplicate_ctx.get("shop_push")
    assert not _buy(hero_offer, hero_offer["index"], {})
    print("PASS black-market goods, equipment, purchase, preset and unlimited refresh")


if __name__ == "__main__":
    _selftest()
