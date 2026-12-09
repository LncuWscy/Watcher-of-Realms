# -*- coding: utf-8 -*-
"""shop_sys —— 商店系统（阶段485）的**业务与存档层**。

=============================================================
【一句话】
  客户端 11751 要「哪些 productId 在售」，11755 说「买哪个」。
  本模块负责后者要的一切判断：在售、限购、价格、扣费、发货、记账。
  它不碰任何协议字节 —— 那是 shop_handlers 的事。

【为什么单独一层（而不是塞进 handlers）】
  和 equip 的分层同一个理由：商店是**唯一会让「货币变少」**的业务，
  最容易出「扣了钱没发货 / 发了货没扣钱 / 重启后又变回能买」。
  把「商品目录 → 限购记账 → 支付 → 发货」收在一个可单测的模块里，
  每条不变量都能用离线自检钉死（见 _selftest）。

【数据源：客户端真实配置表 CData_Shop】
  表 = cfg469.json → tables.Shop，628 行，hdr：
      m_ProductId, m_ShelfId, m_ProductIndex, m_PutOnShelf,
      m_ItemId, m_ItemNum, m_PriceIdAndNum, m_limitType, m_limitNum
  实测（2026-10-20）：
      · 在售 494 件（m_PutOnShelf 非 0），26 个货架
      · m_PriceIdAndNum = "货币itemId 数量"（'26 120' = 传说觉醒币×120）
      · 价格货币共 40 种，绝大多数是活动货币（26 传说觉醒币 / 25 史诗觉醒币 /
        52 巅峰币 / 28 公会币…），只有 2 件用金币（各 100000）、1 件用钻石（60）
  ⇒ **商品内容由客户端自己的表决定**（客户端查 productId 得图标与价格），
     服务端只报「在售」并校验「你能不能买」。所以本模块绝不臆造 productId。

【限购（m_limitType / m_limitNum）语义】
  这是唯一没有配置真值的字段，表里没有 ShopType 明细行可以对照。
  实测取值分布只有 0 / 1 / 2 / 4 四种，配合 m_limitNum 呈明显的
  「不限 / 每日 / 每周 / 终身（活动期内合计）」形态：

      limitType 0, limitNum 0   → 不限（205 行的 1901 货架几乎全是这类）
      limitType 1, limitNum 1   → 每日 1 次（2001 货架）
      limitType 2, limitNum 50  → 每周期 50 次（2101 货架）
      limitType 4, limitNum 1/6 → 活动期内合计（2201 / 3001..3022 货架）

  映射是**推断**，不是实测证据 —— 所以：
    · 默认周期表就是上面这四条，写死在 LIMIT_PERIOD；
    · 但允许用环境变量覆盖：WOR_SHOP_PERIOD_MAP="0=none,1=day,2=week,4=ever"；
    · 客户端侧的 iHasBuyNum 也有两种口径（已买 / 剩余），
      用 WOR_SHOP_HASBUY=left 可切，默认 sold（已买）——
      理由是字段名 iHasBuyNum 直译「已有购买数」。
  实机验收（run_shop.py）会打印两种口径下的客户端显示，便于定案。

【存档形状】
  gamedata.doc()["shop"] = {
      "buy":     {"<productId>": {"key": "<周期键>", "n": 已买次数}},
      "refresh": 上次 11753 的 unix 时间,
      "exch":    {"<兑换id>": 已兑次数},          # 私服兑换（见 EXCHANGE）
  }
  周期键一变（跨天 / 跨周），旧计数**当场作废**（读时清理，不用定时任务）。

【支付口径：与抽卡对齐，但修了它的一个洞】
  角色货币（金币 1 / 指挥官经验 2 / 体力 3 / 钻石 4）的**真源是
  gamedata.currency()**（顶栏靠 20004/20005 推送），不是背包 items。
  gacha.py 的扣费只查 items（`item_count(4)` → 永远是 0），
  这是它 `allow_cost_fail` 存在的原因 —— 商店不重复这个错：
  货币类走 spend_currency，其余道具走 items。

自检：python shop_sys.py
"""
import copy
import hashlib
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cfg469
import equip_store
import first_charge_activity
import gamedata
import shop_official
import shop469
import skin_cfg
import skin_store

# ---------------------------------------------------------------- 常量
# 角色货币 itemId → gamedata.currency 字段名（cfg469 里已核过名字与图标）
MONEY = {1: "coin", 2: "cmd_exp", 3: "energy", 4: "diamond"}

# Product 304001 is resolved by the official server. The old client only has
# an unusable descriptor item (31036) whose local drop group is empty. Resolve
# a small useful reward deterministically per day so reconnects and repairs
# agree on that day's result.
DAILY_FREE_GIFT_PRODUCT_ID = 304001
DAILY_FREE_GIFT_PLACEHOLDER_ID = 31036
DAILY_FREE_GIFT_REWARD_VERSION = 1
DAILY_FREE_GIFT_REWARD_POOL = (
    ((1, 5000),),
    ((3, 30),),
    ((4, 20),),
    ((17, 5),),
)

# These products are time-based entitlements.  The old 1.6.39 table maps all
# of them to item 49 (Mechanical City Key), which is not a purchase reward.
MONTHLY_CARD_CONFIG = {
    "501": {
        "activity_id": 2023120129,
        "products": (501001, 501002),
        "purchase": ((8, 10),),
        "daily": ((8, 1),),
    },
    "502": {
        "activity_id": 2506262001,
        "products": (502001, 502002),
        "purchase": ((4, 500),),
        "daily": ((4, 80),),
    },
    "503": {
        "activity_id": 2023120131,
        "products": (503001,),
        "purchase": ((3, 600), (17, 30)),
        "daily": ((3, 300), (17, 20)),
    },
}
MONTHLY_CARD_PRODUCTS = {
    pid for cfg in MONTHLY_CARD_CONFIG.values() for pid in cfg["products"]
}
MONTHLY_CARD_KIND = {
    pid: kind for kind, cfg in MONTHLY_CARD_CONFIG.items()
    for pid in cfg["products"]
}
MONTHLY_CARD_ACTIVITY_KIND = {
    cfg["activity_id"]: kind for kind, cfg in MONTHLY_CARD_CONFIG.items()
}
MONTHLY_CARD_DAYS = 30
MONTHLY_CARD_REWARD_VERSION = 1

# These products are seven-day login entitlements.  Their configured Shop
# rewards (31044..31050 / 31060..31066) are UI descriptors whose m_ItemParam1
# points at the real quest.  Granting those descriptors as inventory items
# produces unusable "delay gift" boxes, so purchases activate quests instead.
DELAY_GIFT_CONFIG = {
    892001: {
        "tasks": tuple(range(540035, 540042)),
        "placeholder_items": tuple(range(31044, 31051)),
    },
    893001: {
        "tasks": tuple(range(540042, 540049)),
        "placeholder_items": tuple(range(31060, 31067)),
    },
}
DELAY_GIFT_PRODUCTS = frozenset(DELAY_GIFT_CONFIG)
DELAY_GIFT_MIGRATION_VERSION = 1
DELAY_GIFT_ENERGY_REPAIR_VERSION = 1
DELAY_GIFT_QUEST_PRODUCT = {
    qid: pid for pid, cfg in DELAY_GIFT_CONFIG.items()
    for qid in cfg["tasks"]
}

# Products present in this client build but omitted by the captured live-list.
# These products are valid in the client definitions but can be absent from a
# captured live-list. Without compatibility inclusion the UI renders them but
# protocol 11755 refuses the purchase as no_product.
COMPAT_PRODUCT_IDS = {1101002, 817001, 817002}
FIRST_CHARGE_PRODUCT_IDS = {1101002}
FIRST_CHARGE_REWARD_VERSION = 1
LEGACY_FIRST_CHARGE_PLACEHOLDER = (47, 1)

# ActivityType 44 also contains historical entitlements and test rows.  Only
# ordinary gift-shop families whose complete rewards can be serviced by this
# build are auto-published.  Hidden inventory rows are rejected unless they
# have an explicit live consumer/push channel below; paid skin cards are
# converted to skin ownership instead of becoming inert bag items.
# SkinStore (170) uses the same ActivityType-44 product transport as the
# historical gift shelves.  Keep the normal reward/payment checks below so
# old placeholder cards without a grantable skin remain hidden.
SAFE_GIFT_SHOP_TYPES = frozenset((10, 30, 90, 150, 170, 180, 240, 940))
SAFE_HIDDEN_GIFT_ITEMS = frozenset((10, 17, 31, 4011))

# The old client exposes these platform-store SKUs as strings. Offline mode
# routes them through reserved numeric product ids so they can reuse 11755.
# Reward = base + recurring bonus, plus first-purchase bonus once per SKU.
DIAMOND_SKU_PRODUCTS = {
    9900001: {"sku": "diamond_50_1", "base": 150, "extra": 50, "first": 150},
    9900002: {"sku": "diamond_100_1", "base": 300, "extra": 100, "first": 300},
    9900003: {"sku": "diamond_200_1", "base": 600, "extra": 200, "first": 600},
    9900004: {"sku": "diamond_300_1", "base": 900, "extra": 300, "first": 900},
    9900005: {"sku": "diamond_500_1", "base": 1500, "extra": 500, "first": 1500},
    9900006: {"sku": "diamond_1000_1", "base": 3000, "extra": 1000, "first": 3000},
}

HERO_EXP_BOOST_PRODUCT_ID = 401010
HERO_EXP_BOOST_ITEM_ID = 4011
HERO_EXP_BOOST_SECONDS = 86400
# Item 4011 is a duration entitlement, not a usable inventory stack.  Keep the
# known legacy products here so saves written before that rule can be repaired.
HERO_EXP_BOOST_PRODUCT_UNITS = {
    401010: 1,
    817001: 10,
}

# Newer catalogue rows reference art bundles that Android_1.6.39 does not ship.
# Reuse this build's existing shop artwork so those shelves do not render white.
LEGACY_PRODUCT_ART = {
    308005: "zgame/shop/shop_dailyvalue_gift1_all.png",
    501001: "zgame/shop/shop_dailyvalue_gift1_all.png",
    501002: "zgame/shop/shop_dailyvalue_gift1_all.png",
    502001: "zgame/shop/shop_dailyvalue_gift2_all.png",
    502002: "zgame/shop/shop_dailyvalue_gift2_all.png",
    503001: "zgame/shop/shop_dailyvalue_gift4_all.png",
    817001: "zgame/shop/pushgift_New/Pushgift_Heropack_Ain_New_New_all.png",
    817002: "zgame/shop/pushgift_New/Pushgift_Heropack_Nauvras_New_all.png",
}

# Native shop reset periods: daily, weekly, monthly, then perpetual.
LIMIT_PERIOD = {0: "none", 1: "day", 2: "week", 3: "month", 4: "ever"}
DEFAULT_PERIOD = "none"

# 单次购买上限（防「iNum=999999」这类客户端/手搓请求把背包刷爆）
MAX_BUY = 99
CASSANDRA_STATUE_PRODUCT_ID = 1599150

# 私服兑换：钻石 → 抽卡资源 / 经验书。
# 依据：Lottery.m_ItemExpend 实测是 "8/1"（稀有召唤水晶×1）或 "4/88"（钻石×88），
#   所以「1 个稀有召唤水晶 ≈ 88 钻石」是客户端自己给出的汇率，不是我们拍的。
#   iCost/iGet 都是 (itemId, num)。
EXCHANGE = {
    "crystal_rare": {"name": "钻石 → 稀有召唤水晶",
                     "cost": (4, 88),  "get": (8, 1),   "limit": 0},
    "crystal_leg": {"name": "钻石 → 传说召唤水晶",
                    "cost": (4, 880), "get": (22, 1),  "limit": 0},
    "exp_potion": {"name": "钻石 → 英雄经验药水×10",
                   "cost": (4, 30),  "get": (5, 10),  "limit": 0},
    "gold_pack": {"name": "钻石 → 金币×5000",
                  "cost": (4, 50),  "get": (1, 5000), "limit": 0},
    "energy_pack": {"name": "钻石 → 体力×60",
                    "cost": (4, 40),  "get": (3, 60), "limit": 0},
}

_CAT = None          # [(row dict)]，按 (shelfId, productIndex, productId) 升序
_BY_ID = None        # {productId: row dict}
_CAT_KEY = None      # 日期/服务器/活动开关变化时自动重建


# ---------------------------------------------------------------- 小工具
def _flag(name, default="1"):
    return os.environ.get(name, default) != "0"


def _period_map():
    """limitType → 周期种类。环境变量可整表覆盖（排障/定案用）。"""
    raw = os.environ.get("WOR_SHOP_PERIOD_MAP", "").strip()
    if not raw:
        return dict(LIMIT_PERIOD)
    out = dict(LIMIT_PERIOD)
    for part in raw.split(","):
        k, _, v = part.partition("=")
        try:
            out[int(k.strip())] = v.strip() or DEFAULT_PERIOD
        except ValueError:
            continue
    return out


def _now():
    return int(time.time())


def _period_key(kind, now=None):
    """周期键。**只由种类与当前时间决定**，同一天/同一周内稳定可复现。"""
    now = int(now if now is not None else _now())
    if kind == "day":
        return "d:%s" % time.strftime("%Y%m%d", time.localtime(now))
    if kind == "week":
        # struct_time 没有 isocalendar()，直接借 strftime 的 ISO 周编号（%G 年 + %V 周）。
        # 用 ISO 而不是 %U：ISO 周从周一开始，与「每周一刷新」的游戏惯例一致。
        lt = time.localtime(now)
        return "w:%s-%s" % (time.strftime("%G", lt), int(time.strftime("%V", lt)))
    if kind == "ever":
        return "e"
    if kind == "month":
        return "m:%s" % time.strftime("%Y%m", time.localtime(now))
    return "n"


def _period_end(kind, now=None):
    """本周期结束的 unix 秒（给客户端 iNextFreshTime 画倒计时）。none 返回 0。"""
    now = int(now if now is not None else _now())
    lt = time.localtime(now)
    if kind == "day":
        y, m, d = lt.tm_year, lt.tm_mon, lt.tm_mday
        nxt = time.mktime((y, m, d + 1, 0, 0, 0, 0, 0, -1))
        return int(nxt)
    if kind == "week":
        # ISO 周：周一=1..周日=7（strftime %u）。下周一 0 点 = 今天 + (8 - 周几)。
        wd = int(time.strftime("%u", lt))
        days_to_mon = 8 - wd
        y, m, d = lt.tm_year, lt.tm_mon, lt.tm_mday
        nxt = time.mktime((y, m, d + days_to_mon, 0, 0, 0, 0, 0, -1))
        return int(nxt)
    if kind == "month":
        year, month = lt.tm_year + (lt.tm_mon == 12), lt.tm_mon % 12 + 1
        return int(time.mktime((year, month, 1, 0, 0, 0, 0, 0, -1)))
    return 0


def _int(x, d=0):
    try:
        return int(x)
    except (TypeError, ValueError):
        return d


# ---------------------------------------------------------------- 商品目录
def _kind_of(item_id):
    """该送什么东西：货币 / 装备 / 神器 / 普通道具。

    判据优先级（都是查表，不猜）：
      1) MONEY         —— 1..4 是角色货币，走 currency 字段
      2) EquipBase     —— 装备必须 add_equip（走 items 会变成一件查不到图标的道具）
      3) Artifact      —— 神器同理
      4) 其余          —— 普通道具/魂石/材料
    """
    iid = _int(item_id)
    if iid in MONEY:
        return "currency"
    if skin_cfg.skin_id_for_item(iid):
        return "skin"
    import camp_skin
    if iid in camp_skin.BY_ITEM:
        return 'camp_skin'
    try:
        if cfg469.item_hero_base(iid):
            return "hero"
    except Exception:  # noqa: BLE001
        pass
    try:
        if cfg469.equip(iid):
            return "equip"
    except Exception:  # noqa: BLE001
        pass
    try:
        if cfg469.artifact(iid):
            return "artifact"
    except Exception:  # noqa: BLE001
        pass
    return "item"


def _gift_prices(row):
    """Match the client's vTokenPrice -> Store.m_voucherprice fallback."""
    prices = row.get("prices") or []
    if prices or not row.get("canBuyWithToken"):
        return prices
    if row.get("tokenPrices"):
        return row["tokenPrices"]
    import hero_cfg
    stores = hero_cfg._cached("shop_store_prices", lambda: {
        r["m_sProductId"]: r for r in hero_cfg._rows("Store")})
    sku = str(row.get("storeProductId") or "").split("&", 1)[0]
    voucher = stores.get(sku, {}).get("m_voucherprice") or ""
    return [(iid, amount, 0) for iid, amount in cfg469.parse_reward_list(voucher)]


def _gift_payment(row):
    if _gift_prices(row):
        return "asset"
    sku = str(row.get("storeProductId") or "")
    return "free" if sku.startswith("free&") or not sku else "cash"


def _gift_reward_supported(item_id):
    iid = _int(item_id)
    import camp_skin
    if iid in camp_skin.BY_ITEM:
        return True
    if iid in MONEY or skin_cfg.skin_id_for_item(iid):
        return True
    if cfg469.item_hero_base(iid) or cfg469.equip(iid) or cfg469.artifact(iid):
        return True
    if not cfg469.item(iid):
        return False
    return cfg469.item_bag_shown(iid) or iid in SAFE_HIDDEN_GIFT_ITEMS


def is_safe_gift_product(row):
    """Whether a dynamic gift can be displayed and fully delivered."""
    try:
        shelf = shop_official.data()["shelves"].get(_int(row.get("shelfId")), {})
        rewards = row.get("rewards") or []
        return (shelf.get("shopType") in SAFE_GIFT_SHOP_TYPES
                and _int(row.get('putOnShelf')) > 0
                and (_gift_payment(row) in ("cash", "free")
                     or (row.get("canBuyWithToken") and _gift_prices(row)
                         and all(iid == 31011 for iid, _n, _p in _gift_prices(row))))
                and bool(rewards)
                and all(_int(iid) > 0 and _int(num) > 0
                        and _gift_reward_supported(iid)
                        for iid, num, _param in rewards))
    except Exception:  # noqa: BLE001
        return False


def _build_catalog(now=None):
    """Join the live list with supported ordinary and historical gift offers."""
    out = []
    try:
        rows = shop_official.catalog(now=now, active_only=True, live_only=True)
    except Exception:  # noqa: BLE001
        return []
    seen = {_int(row.get("productId")) for row in rows}
    try:
        # Historical gifts are intentionally available offline; closed/test
        # definitions and rewards without a supported delivery path stay out.
        for row in shop_official.catalog(now=now, active_only=False, live_only=False):
            pid = _int(row.get("productId"))
            if (pid in COMPAT_PRODUCT_IDS or is_safe_gift_product(row)) and pid not in seen:
                rows.append(row)
                seen.add(pid)
    except Exception:  # noqa: BLE001
        pass
    pmap = _period_map()
    import skin_sale
    sale_products = skin_sale.products()
    sale_ids = {r['productId'] for r in sale_products}
    rows = [r for r in rows if r['productId'] not in skin_sale.EVENT_PRODUCTS
            and r['productId'] != skin_sale.FALLBACK
            and r['productId'] not in skin_sale.COMPANION_PRODUCTS
            and r['productId'] not in sale_ids]
    rows.extend(sale_products)
    import battle_pass
    rows = [r for r in rows if r.get('productType') != 120]
    rows.extend(battle_pass.products(now))
    import pirate_activity
    pirate_ids = pirate_activity.product_ids()
    rows = [r for r in rows if r['productId'] not in pirate_ids]
    rows.extend(pirate_activity.products(now))
    import got_artifact_shop
    got_ids = got_artifact_shop.product_ids()
    rows = [r for r in rows if r['productId'] not in got_ids]
    rows.extend(got_artifact_shop.products())
    for src in rows:
        try:
            p = dict(src)
            pid = _int(p.get("productId"))
            if pid in LEGACY_PRODUCT_ART:
                p["art"] = LEGACY_PRODUCT_ART[pid]
            lt = _int(p.get("limitType"))
            if pid == CASSANDRA_STATUE_PRODUCT_ID:
                lt = 4
                p.update(limitType=4, limitNum=1)
            rewards = [(int(i), int(n), int(param))
                       for i, n, param in (p.get("rewards") or [])
                       if int(i) > 0 and int(n) > 0]
            # Type-44 carries 47x1 (a sweep-ticket placeholder).  The actual
            # legacy first-charge bundle is the structured reward vector in
            # ActivityType 47 CommonParam tag 5.
            if pid in FIRST_CHARGE_PRODUCT_IDS:
                rewards = first_charge_activity.rewards()
            # Official token/coupon shops store their price in
            # ``tokenPrices`` and mark the row ``canBuyWithToken``.  The old
            # parser only read ``prices`` (cash SKU metadata), turning these
            # products into free purchases and never calling ``pay``.
            raw_prices = _gift_prices(p)
            prices = [(int(i), int(n), int(param))
                      for i, n, param in raw_prices
                      if int(i) > 0 and int(n) > 0]
            if pid in MONTHLY_CARD_PRODUCTS:
                p["itemId"] = 0
                p["itemNum"] = 0
                rewards = []
            iid = rewards[0][0] if rewards else _int(p.get("itemId"))
            give_num = rewards[0][1] if rewards else _int(p.get("itemNum"))
            price_id = prices[0][0] if prices else 0
            price_num = prices[0][1] if prices else 0
            price_item = cfg469.item(price_id) or {}
            store_product_id = str(p.get("storeProductId") or "")
            if prices:
                payment = "asset"
            elif store_product_id.startswith("free&") or not store_product_id:
                payment = "free"
            else:
                payment = "cash"
            p.update({
                "period": pmap.get(lt, DEFAULT_PERIOD),
                "kind": _kind_of(iid),
                "itemId": iid,
                "num": give_num,
                "prices": prices,
                "rewards": rewards,
                "priceItemId": price_id,
                "priceNum": price_num,
                "payment": payment,
                "priceName": (price_item.get("name") or ("货币%d" % price_id)
                              if prices else ("现金直购" if payment == "cash" else "免费")),
                "priceIcon": price_item.get("res") or "",
            })
            out.append(p)
        except Exception:  # noqa: BLE001
            continue
    # Native awakening/arena shelves use Shop definitions, not platform gifts.
    have = {p["productId"] for p in out}
    import shape_shop
    shape_products = shape_shop.product_ids(now)
    for source in shop469.shop_products(now=now):
        awakening = source['shelfId'] == 1901 and source['priceItemId'] in (25, 26)
        shape_product = source['shelfId'] == shape_shop.SHELF_ID and source['productId'] in shape_products
        if (not awakening and not shape_product and source["priceItemId"] not in (15, 52)) or source["productId"] in have:
            continue
        p = dict(source)
        p.update(prices=[(p["priceItemId"], p["priceNum"], 0)],
                 rewards=[(p["itemId"], p["num"], 0)],
                 payment="asset", kind=_kind_of(p["itemId"]),
                 period=pmap.get(p["limitType"], DEFAULT_PERIOD))
        out.append(p)
    out.sort(key=lambda d: (d["shelfId"], d["index"], d["productId"]))
    return out


def catalog(force=False):
    """在售商品全表（缓存；GM 改档后可 force=True 重读）。"""
    global _CAT, _BY_ID, _CAT_KEY
    now = _now()
    import skin_sale
    import battle_pass
    key = (now // 60, shop_official.CACHE_PATH,
           shop_official.live_catalog_revision(), skin_sale.catalog_token(),
           battle_pass.month_window(now)['key'],
           __import__('pirate_activity').token(now))
    if _CAT is None or force or key != _CAT_KEY:
        _CAT = _build_catalog()
        _BY_ID = {d["productId"]: d for d in _CAT}
        _CAT_KEY = key
    return _CAT


def by_id(product_id, force=False):
    catalog(force)
    pid = _int(product_id)
    return _BY_ID.get(pid)


def shelves():
    """{shelfId: [商品…]}（按 shelfId 升序）。"""
    out = {}
    for p in catalog():
        out.setdefault(p["shelfId"], []).append(p)
    return dict(sorted(out.items()))


# ---------------------------------------------------------------- 限购记账
def _store():
    """取（必要时建立）存档里的 shop 节点。旧档没有该键也能直接用。"""
    d = gamedata.doc()
    s = d.get("shop")
    if not isinstance(s, dict):
        s = {}
        d["shop"] = s
    if not isinstance(s.get("buy"), dict):
        s["buy"] = {}
    if not isinstance(s.get("exch"), dict):
        s["exch"] = {}
    if not isinstance(s.get("monthly_cards"), dict):
        s["monthly_cards"] = {}
    if not isinstance(s.get("diamond_sku_buy"), dict):
        s["diamond_sku_buy"] = {}
    if not isinstance(s.get("delay_gifts"), dict):
        s["delay_gifts"] = {}
    if not isinstance(s.get("daily_free_gifts"), dict):
        s["daily_free_gifts"] = {}
    s.setdefault("refresh", 0)
    return s


def compensate_first_charge():
    """Repair purchases made before the type-47 reward fix, exactly once.

    The broken build recorded the purchase and granted one item 47.  A version
    marker distinguishes repaired saves from both new purchases and repeated
    shop-list requests.
    """
    st = _store()
    version = _int(st.get("first_charge_reward_v"))
    if version >= FIRST_CHARGE_REWARD_VERSION:
        return {"applied": False, "grants": [], "got": [], "removed": []}
    if not any(bought(pid) > 0 for pid in FIRST_CHARGE_PRODUCT_IDS):
        return {"applied": False, "grants": [], "got": [], "removed": []}

    snapshot = copy.deepcopy(gamedata.doc())
    grants, got, removed = [], [], []
    try:
        iid, count = LEGACY_FIRST_CHARGE_PLACEHOLDER
        take = min(count, max(0, gamedata.item_count(iid)))
        if take:
            gamedata.add_item(iid, -take)
            removed.append((iid, -take))
        for give_item, give_num, _param in first_charge_activity.rewards():
            kind, detail = grant(give_item, give_num)
            grants.append({"kind": kind, "itemId": int(give_item),
                           "num": int(give_num), "detail": detail})
            got.append((int(give_item), int(give_num)))
        st = _store()
        st["first_charge"] = 1
        st["first_got"] = 1
        st["first_charge_reward_v"] = FIRST_CHARGE_REWARD_VERSION
        gamedata.flush()
    except Exception:
        live = gamedata.doc()
        live.clear()
        live.update(snapshot)
        gamedata.flush()
        raise
    return {"applied": True, "grants": grants, "got": got,
            "removed": removed}


def _boosts():
    d = gamedata.doc()
    boosts = d.get("boosts")
    if not isinstance(boosts, dict):
        boosts = {}
        d["boosts"] = boosts
    return boosts


def _hero_exp_boost_applied_purchases():
    """Per-product purchase counts already converted into duration."""
    st = _store()
    applied = st.get("hero_exp_boost_applied_purchases")
    if not isinstance(applied, dict):
        applied = {}
        st["hero_exp_boost_applied_purchases"] = applied
    # Preserve the marker used by the first implementation for product 401010.
    legacy = max(0, _int(st.get("exp_boost_applied_purchases")))
    if legacy:
        key = str(HERO_EXP_BOOST_PRODUCT_ID)
        applied[key] = max(legacy, max(0, _int(applied.get(key))))
    return applied


def hero_exp_boost_until():
    """Return the expiry while preserving saves made by the old implementation."""
    boosts = _boosts()
    return max(0, _int(boosts.get("hero_exp_until")),
               _int(boosts.get("commander_exp_until")))


def hero_exp_boost_active(now=None):
    ts = int(now if now is not None else _now())
    return hero_exp_boost_until() > ts


def activate_hero_exp_boost(count=1, now=None):
    """Add 24 hours per purchase, extending any currently active duration."""
    n = max(1, _int(count, 1))
    ts = int(now if now is not None else _now())
    boosts = _boosts()
    until = max(ts, hero_exp_boost_until()) + HERO_EXP_BOOST_SECONDS * n
    boosts["hero_exp_until"] = until
    boosts.pop("commander_exp_until", None)
    return {"until": until, "seconds": HERO_EXP_BOOST_SECONDS * n}


def apply_hero_exp_boost(exp, now=None):
    value = max(0, _int(exp))
    import pantheon
    percent = (100 if hero_exp_boost_active(now) else 0) + pantheon.permanent_percent(1)
    return value * (100 + percent) // 100


def gold_boost_until():
    return max(0, _int(_boosts().get("gold_until")))


def gold_boost_active(now=None):
    ts = int(now if now is not None else _now())
    return gold_boost_until() > ts


def activate_gold_boost(count=1, now=None):
    """Item 4021 extends buff 2; repeat uses add time, not percentage."""
    n = int(count)
    buff_id, seconds = cfg469.item_role_buff(4021)
    if n <= 0 or buff_id != 2 or not 0 < seconds < 4294967295:
        raise ValueError("Invalid gold boost count or configuration")
    ts = int(now if now is not None else _now())
    until = max(ts, gold_boost_until()) + seconds * n
    _boosts()["gold_until"] = until
    return {"until": until, "seconds": seconds * n}


def apply_gold_boost(gold, now=None, privilege_percent=0):
    """Battle gold bonuses are additive, as in native GetCurResourceAddNum."""
    percent = 100 if gold_boost_active(now) else 0
    import pantheon
    percent += pantheon.permanent_percent(2)
    return max(0, _int(gold)) * (100 + percent + int(privilege_percent)) // 100


def compensate_gold_boost(now=None):
    """Activate hidden gold effects stranded by the old card-use/grant path."""
    with gamedata._lock:
        units = max(0, gamedata.item_count(4021))
        if not units:
            return {"applied": False, "removed": 0}
        live = gamedata.doc()
        snapshot = copy.deepcopy(live)
        try:
            if not gamedata.spend_item(4021, units):
                raise RuntimeError("Gold entitlement changed during repair")
            detail = activate_gold_boost(units, now)
            _store()["gold_boost_legacy_effect_repair"] = {
                "units": units, "at": int(now if now is not None else _now()),
                "until": detail["until"],
            }
            gamedata.flush()
        except Exception:
            live.clear()
            live.update(snapshot)
            gamedata.flush()
            raise
        return {"applied": True, "removed": units, "until": detail["until"]}


def compensate_hero_exp_boost(now=None):
    """Convert legacy inert item-4011 purchases into duration exactly once."""
    st = _store()
    applied = _hero_exp_boost_applied_purchases()
    pending = []
    total_units = 0
    for pid, units_per_purchase in HERO_EXP_BOOST_PRODUCT_UNITS.items():
        rec = st["buy"].get(str(pid))
        purchased = max(0, _int(rec.get("n"))) if isinstance(rec, dict) else 0
        converted = max(0, _int(applied.get(str(pid))))
        missing_purchases = max(0, purchased - converted)
        if missing_purchases:
            pending.append((pid, purchased, missing_purchases))
            total_units += missing_purchases * int(units_per_purchase)
    if total_units <= 0:
        boosts = _boosts()
        legacy = max(0, _int(boosts.get("commander_exp_until")))
        if legacy and not boosts.get("hero_exp_until"):
            boosts["hero_exp_until"] = legacy
            boosts.pop("commander_exp_until", None)
            gamedata.flush()
        return {"applied": False, "count": 0, "products": [],
                "until": hero_exp_boost_until(), "removed": 0}

    snapshot = copy.deepcopy(gamedata.doc())
    try:
        removed = min(total_units,
                      max(0, gamedata.item_count(HERO_EXP_BOOST_ITEM_ID)))
        if removed:
            gamedata.add_item(HERO_EXP_BOOST_ITEM_ID, -removed)
        detail = activate_hero_exp_boost(total_units, now)
        applied = _hero_exp_boost_applied_purchases()
        for pid, purchased, _missing in pending:
            applied[str(pid)] = purchased
        if str(HERO_EXP_BOOST_PRODUCT_ID) in applied:
            _store()["exp_boost_applied_purchases"] = applied[
                str(HERO_EXP_BOOST_PRODUCT_ID)]
        gamedata.flush()
    except Exception:
        live = gamedata.doc()
        live.clear()
        live.update(snapshot)
        gamedata.flush()
        raise
    return {"applied": True, "count": total_units,
            "products": [pid for pid, _purchased, _missing in pending],
            "until": detail["until"], "removed": removed}


# Compatibility aliases for older maintenance scripts and external callers.
COMMANDER_EXP_BOOST_PRODUCT_ID = HERO_EXP_BOOST_PRODUCT_ID
COMMANDER_EXP_BOOST_ITEM_ID = HERO_EXP_BOOST_ITEM_ID
COMMANDER_EXP_BOOST_SECONDS = HERO_EXP_BOOST_SECONDS
commander_exp_boost_until = hero_exp_boost_until
commander_exp_boost_active = hero_exp_boost_active
activate_commander_exp_boost = activate_hero_exp_boost
apply_commander_exp_boost = apply_hero_exp_boost
compensate_commander_exp_boost = compensate_hero_exp_boost


def _monthly_grant_rows(rewards, multiplier=1):
    grants, got = [], []
    for item_id, amount in rewards:
        total = int(amount) * int(multiplier)
        kind, detail = grant(item_id, total)
        grants.append({"kind": kind, "itemId": int(item_id),
                       "num": total, "detail": detail})
        got.append((int(item_id), total))
    return grants, got


def purchase_monthly_card(product_id, num=1, now=None):
    """Activate/extend a monthly card and grant its official purchase reward."""
    pid = _int(product_id)
    kind = MONTHLY_CARD_KIND.get(pid)
    count = max(1, _int(num, 1))
    if kind is None:
        return None
    ts = int(now if now is not None else _now())
    snapshot = copy.deepcopy(gamedata.doc())
    try:
        cards = _store()["monthly_cards"]
        rec = cards.get(kind)
        if not isinstance(rec, dict):
            rec = {}
        begin = max(0, _int(rec.get("begin"))) or ts
        old_end = max(0, _int(rec.get("end")))
        base = old_end if old_end > ts else ts
        grants, got = _monthly_grant_rows(
            MONTHLY_CARD_CONFIG[kind]["purchase"], count)
        rec.update({
            "begin": begin if old_end > ts else ts,
            "end": base + MONTHLY_CARD_DAYS * 86400 * count,
            "purchases": max(0, _int(rec.get("purchases"))) + count,
            "productId": pid,
            "reward_version": MONTHLY_CARD_REWARD_VERSION,
        })
        cards[kind] = rec
        gamedata.flush()
    except Exception:
        live = gamedata.doc()
        live.clear()
        live.update(snapshot)
        gamedata.flush()
        raise
    out = dict(rec)
    out.update({"grants": grants, "got": got, "kind": kind})
    return out


def compensate_monthly_cards(now=None):
    """Grant rewards missed by the old duration-only implementation once."""
    ts = int(now if now is not None else _now())
    cards = _store()["monthly_cards"]
    pending = []
    for kind, cfg in MONTHLY_CARD_CONFIG.items():
        rec = cards.get(kind)
        if (isinstance(rec, dict)
                and _int(rec.get("end")) > ts
                and _int(rec.get("reward_version")) < MONTHLY_CARD_REWARD_VERSION):
            pending.append((kind, cfg, max(1, _int(rec.get("purchases"), 1))))
    if not pending:
        return {"applied": False, "grants": [], "got": [], "kinds": []}

    snapshot = copy.deepcopy(gamedata.doc())
    grants, got, kinds = [], [], []
    try:
        for kind, cfg, count in pending:
            new_grants, new_got = _monthly_grant_rows(cfg["purchase"], count)
            grants.extend(new_grants)
            got.extend(new_got)
            cards[kind]["reward_version"] = MONTHLY_CARD_REWARD_VERSION
            kinds.append(kind)
        gamedata.flush()
    except Exception:
        live = gamedata.doc()
        live.clear()
        live.update(snapshot)
        gamedata.flush()
        raise
    return {"applied": True, "grants": grants, "got": got, "kinds": kinds}


def claim_monthly_cards(activity_ids, now=None):
    """Claim each requested active card once per local calendar day."""
    ts = int(now if now is not None else _now())
    day_key = _period_key("day", ts)
    if activity_ids is None:
        requested = list(MONTHLY_CARD_CONFIG)
    else:
        requested = []
        for value in activity_ids or []:
            ivalue = _int(value)
            kind = MONTHLY_CARD_ACTIVITY_KIND.get(ivalue) or MONTHLY_CARD_KIND.get(ivalue)
            if kind and kind not in requested:
                requested.append(kind)

    cards = _store()["monthly_cards"]
    eligible = []
    for kind in requested:
        rec = cards.get(kind)
        if (isinstance(rec, dict) and _int(rec.get("end")) > ts
                and rec.get("last_claim_day") != day_key):
            eligible.append(kind)
    if not eligible:
        return {"grants": [], "got": [], "kinds": [], "activity_ids": []}

    snapshot = copy.deepcopy(gamedata.doc())
    grants, got, claimed_ids = [], [], []
    try:
        for kind in eligible:
            cfg = MONTHLY_CARD_CONFIG[kind]
            new_grants, new_got = _monthly_grant_rows(cfg["daily"])
            grants.extend(new_grants)
            got.extend(new_got)
            cards[kind]["last_claim_day"] = day_key
            claimed_ids.append(cfg["activity_id"])
        gamedata.flush()
    except Exception:
        live = gamedata.doc()
        live.clear()
        live.update(snapshot)
        gamedata.flush()
        raise
    return {"grants": grants, "got": got, "kinds": eligible,
            "activity_ids": claimed_ids}


def claim_all_active_monthly_cards(now=None):
    """Settle every active card once for the current day."""
    return claim_monthly_cards(None, now)


def _delay_day_key(now=None):
    """Quest business day, using the same default reset hour as questengine."""
    ts = int(now if now is not None else _now())
    try:
        reset_hour = int(os.environ.get("WOR_QUEST_RESET_HOUR", "5"))
    except ValueError:
        reset_hour = 5
    shifted = ts - reset_hour * 3600
    return time.strftime("%Y-%m-%d", time.localtime(shifted))


def _activate_delay_gift(product_id, now=None, migrated=False):
    """Create the entitlement record without granting descriptor items."""
    pid = _int(product_id)
    if pid not in DELAY_GIFT_PRODUCTS:
        return None
    ts = int(now if now is not None else _now())
    day = _delay_day_key(ts)
    gifts = _store()["delay_gifts"]
    rec = gifts.get(str(pid))
    if not isinstance(rec, dict):
        rec = {
            "productId": pid,
            "purchase_ts": ts,
            "purchase_day": day,
            "login_days": [day],
            "version": DELAY_GIFT_MIGRATION_VERSION,
        }
    else:
        days = rec.get("login_days")
        if not isinstance(days, list):
            days = []
        if day not in days:
            days.append(day)
        rec["login_days"] = sorted(set(str(x) for x in days))[:7]
        rec.setdefault("productId", pid)
        rec.setdefault("purchase_ts", ts)
        rec.setdefault("purchase_day", day)
        rec["version"] = DELAY_GIFT_MIGRATION_VERSION
    if migrated:
        rec["migrated"] = True
    gifts[str(pid)] = rec
    return rec


def note_delay_gift_login(now=None):
    """Count one distinct login business day for every purchased delay gift."""
    day = _delay_day_key(now)
    changed = []
    gifts = _store()["delay_gifts"]
    for pid in DELAY_GIFT_PRODUCTS:
        rec = gifts.get(str(pid))
        if not isinstance(rec, dict):
            continue
        days = rec.get("login_days")
        if not isinstance(days, list):
            days = []
        if day in days or len(days) >= 7:
            continue
        days.append(day)
        rec["login_days"] = sorted(set(str(x) for x in days))[:7]
        changed.append(pid)
    if changed:
        gamedata.flush()
    return changed


def delay_gift_quest_ids(active_only=False):
    """Return configured quest ids, optionally restricted to purchased gifts."""
    gifts = _store()["delay_gifts"]
    out = []
    for pid, cfg in DELAY_GIFT_CONFIG.items():
        if active_only and not isinstance(gifts.get(str(pid)), dict):
            continue
        out.extend(cfg["tasks"])
    return out


def delay_gift_quest_state(qid, now=None):
    """Return None for unrelated quests, otherwise entitlement/day state."""
    iqid = _int(qid)
    pid = DELAY_GIFT_QUEST_PRODUCT.get(iqid)
    if pid is None:
        return None
    cfg = DELAY_GIFT_CONFIG[pid]
    day_index = cfg["tasks"].index(iqid)
    rec = _store()["delay_gifts"].get(str(pid))
    active = isinstance(rec, dict)
    days = rec.get("login_days") if active else []
    if not isinstance(days, list):
        days = []
    unlocked_days = min(7, len(set(str(x) for x in days)))
    return {
        "productId": pid,
        "qid": iqid,
        "day": day_index + 1,
        "active": active,
        "unlocked": active and unlocked_days > day_index,
        "login_days": unlocked_days,
    }


def compensate_delay_gifts(now=None):
    """Migrate old purchases and remove exactly one set of descriptor items.

    A per-entitlement version makes this idempotent.  Starting migrated gifts
    on the current business day avoids treating an old account's total login
    count as seven post-purchase logins.
    """
    st = _store()
    pending = []
    for pid, cfg in DELAY_GIFT_CONFIG.items():
        rec = st["delay_gifts"].get(str(pid))
        if (bought(pid, now) > 0
                and (not isinstance(rec, dict)
                     or _int(rec.get("version")) < DELAY_GIFT_MIGRATION_VERSION)):
            pending.append((pid, cfg))
    if not pending:
        return {"applied": False, "products": [], "removed": []}

    snapshot = copy.deepcopy(gamedata.doc())
    removed = []
    try:
        for pid, cfg in pending:
            for iid in cfg["placeholder_items"]:
                if gamedata.item_count(iid) > 0:
                    gamedata.add_item(iid, -1)
                    removed.append((iid, -1))
            _activate_delay_gift(pid, now, migrated=True)
        _store()["delay_gift_migration_v"] = DELAY_GIFT_MIGRATION_VERSION
        gamedata.flush()
    except Exception:
        live = gamedata.doc()
        live.clear()
        live.update(snapshot)
        gamedata.flush()
        raise
    return {"applied": True, "products": [x[0] for x in pending],
            "removed": removed}


def compensate_delay_gift_energy():
    """Move stamina hidden by the old capped quest path back into view once."""
    st = _store()
    if _int(st.get("delay_gift_energy_repair_v")) >= DELAY_GIFT_ENERGY_REPAIR_VERSION:
        return {"applied": False, "moved": 0, "claimed_energy": 0}

    doc = gamedata.doc()
    snapshot = copy.deepcopy(doc)
    try:
        import questcfg

        claimed = ((doc.get("quests2") or {}).get("st") or {})
        claimed_energy = 0
        for qid in DELAY_GIFT_QUEST_PRODUCT:
            rec = claimed.get(str(int(qid)))
            if not isinstance(rec, dict) or not rec.get("cl"):
                continue
            claimed_energy += sum(
                int(num) for iid, num, _param in questcfg.rewards(qid)
                if int(iid) == 3 and int(num) > 0)

        pending = max(0, _int(doc.get("energy_pending")))
        moved = min(pending, claimed_energy)
        if moved:
            currency = doc.setdefault("currency", {})
            currency["energy"] = _int(currency.get("energy")) + moved
            doc["energy_pending"] = pending - moved
        st["delay_gift_energy_repair_v"] = DELAY_GIFT_ENERGY_REPAIR_VERSION
        gamedata.flush()
    except Exception:
        live = gamedata.doc()
        live.clear()
        live.update(snapshot)
        gamedata.flush()
        raise
    return {"applied": bool(moved), "moved": moved,
            "claimed_energy": claimed_energy}


def _purchase_key(p, now=None):
    if p.get('pirateEvent'):
        return 'pirate:%d' % __import__('pirate_activity').CONFIG['begin']
    # One native SKU may represent several offline return skins on different days.
    if p.get('skinSaleKey'):
        return 'skin_return:' + p['skinSaleKey']
    return _period_key(p['period'], now)


def bought(product_id, now=None):
    """当前周期已买次数。周期键不匹配 ⇒ 0（并顺手把这行清掉）。"""
    p = by_id(product_id)
    if p is None:
        return 0
    if p.get('passKind'):
        import battle_pass
        row = battle_pass.season(p['passKind'], now)
        return int(bool(row and int(product_id) in row['bought_products']))
    key = _purchase_key(p, now)
    st = _store()
    rec = st["buy"].get(str(int(product_id)))
    if int(product_id) == CASSANDRA_STATUE_PRODUCT_ID:
        import camp_skin
        owned = camp_skin.owns(camp_skin.BY_ITEM[1217])
        count = max(int(owned), max(0, _int(rec.get('n'))) if isinstance(rec, dict) else 0)
        if count:
            fixed = {'key': 'e', 'n': count}
            if rec != fixed:
                st['buy'][str(int(product_id))] = fixed
                gamedata.state.mark_dirty()
            return count
    if not isinstance(rec, dict):
        return 0
    if p['period'] == 'month' and rec.get('key') == 'e':
        # Preserve purchases made before monthly limits were decoded correctly.
        rec['key'] = key
    if rec.get("key") != key:
        st["buy"].pop(str(int(product_id)), None)
        return 0
    return max(0, _int(rec.get("n")))


def limit_of(product_id):
    """(limitType, limitNum, period)。limitNum<=0 表示不限。"""
    p = by_id(product_id)
    if p is None:
        return (0, 0, "none")
    return (p["limitType"], p["limitNum"], p["period"])


def left(product_id, now=None):
    """当前周期还能买几次；None = 不限。"""
    lt, ln, _ = limit_of(product_id)
    if ln <= 0:
        return None
    return max(0, ln - bought(product_id, now))


def daily_free_gift_rewards(now=None):
    """Return stable server-resolved contents for product 304001 on one day."""
    key = _period_key("day", now)
    digest = hashlib.sha256(key.encode("ascii", "strict")).digest()
    index = int.from_bytes(digest[:4], "big") % len(DAILY_FREE_GIFT_REWARD_POOL)
    return DAILY_FREE_GIFT_REWARD_POOL[index]


def _mark_daily_free_gift(now, rewards):
    key = _period_key("day", now)
    _store()["daily_free_gifts"][key] = {
        "version": DAILY_FREE_GIFT_REWARD_VERSION,
        "rewards": [[int(i), int(n)] for i, n in rewards],
    }


def compensate_daily_free_gift(now=None):
    """Replace today's unusable 31036 purchase with its real reward once."""
    ts = int(now if now is not None else _now())
    key = _period_key("day", ts)
    st = _store()
    marker = st["daily_free_gifts"].get(key)
    count = bought(DAILY_FREE_GIFT_PRODUCT_ID, ts)
    if (count <= 0 or (isinstance(marker, dict)
                      and _int(marker.get("version")) >=
                      DAILY_FREE_GIFT_REWARD_VERSION)):
        return {"applied": False, "grants": [], "got": [], "removed": []}

    snapshot = copy.deepcopy(gamedata.doc())
    rewards = daily_free_gift_rewards(ts)
    removed = min(count, gamedata.item_count(DAILY_FREE_GIFT_PLACEHOLDER_ID))
    try:
        if removed:
            gamedata.add_item(DAILY_FREE_GIFT_PLACEHOLDER_ID, -removed)
        grants, got = _monthly_grant_rows(rewards, count)
        resolved = [(iid, amount * count) for iid, amount in rewards]
        _mark_daily_free_gift(ts, resolved)
        gamedata.flush()
    except Exception:
        live = gamedata.doc()
        live.clear()
        live.update(snapshot)
        gamedata.flush()
        raise
    return {"applied": True, "grants": grants, "got": got,
            "removed": ([(DAILY_FREE_GIFT_PLACEHOLDER_ID, -removed)]
                        if removed else [])}


def _record(product_id, num, now=None, product=None):
    p = product if product is not None else by_id(product_id)
    key = _purchase_key(p, now)
    st = _store()
    k = str(int(product_id))
    rec = st["buy"].get(k)
    if not isinstance(rec, dict) or rec.get("key") != key:
        rec = {"key": key, "n": 0}
    rec["n"] = _int(rec.get("n")) + _int(num)
    st["buy"][k] = rec
    return rec["n"]


def reset(product_id=None, shelf_id=None, all_=False):
    """清限购记账。GM 面板 / 11753 刷新 / 排障都用它。返回清掉的条数。"""
    st = _store()
    buy = st["buy"]
    if all_:
        n = len(buy)
        buy.clear()
        return n
    ids = []
    if product_id is not None:
        ids = [str(_int(product_id))]
    elif shelf_id is not None:
        sid = _int(shelf_id)
        ids = [str(p["productId"]) for p in catalog() if p["shelfId"] == sid]
    n = 0
    for k in ids:
        if k in buy:
            buy.pop(k, None)
            n += 1
    return n


# ---------------------------------------------------------------- 余额 / 支付 / 发货
def balance(item_id):
    """某 itemId 的可用余额（货币查 currency，其余查背包）。"""
    iid = _int(item_id)
    field = MONEY.get(iid)
    if field:
        return _int((gamedata.currency() or {}).get(field))
    return gamedata.item_count(iid)


def pay(item_id, num):
    """扣费。成功 True；余额不足 False（且不动任何数）。"""
    iid, n = _int(item_id), _int(num)
    if n < 0:
        return False
    if n == 0:
        return True
    field = MONEY.get(iid)
    if field:
        return bool(gamedata.spend_currency(**{field: n}))
    if gamedata.item_count(iid) < n:
        return False
    gamedata.add_item(iid, -n)
    return True


def refund(item_id, num):
    """回滚一次失败支付的扣款（发货炸了的时候用）。"""
    iid, n = _int(item_id), _int(num)
    if n <= 0:
        return
    field = MONEY.get(iid)
    if field:
        try:
            gamedata.add_currency(**{field: n})
        except Exception:  # noqa: BLE001
            pass
        return
    try:
        gamedata.add_item(iid, n)
    except Exception:  # noqa: BLE001
        pass


def grant(item_id, num):
    """发货。返回 (kind, 实际发出的描述 dict)。

    装备/神器走各自 store（会自动算属性、给 uid），普通道具进 items，
    角色货币写 currency 字段。
    """
    iid, n = _int(item_id), _int(num)
    if n <= 0:
        return ("none", {})
    kind = _kind_of(iid)
    if kind == "currency":
        field = MONEY[iid]
        gamedata.add_currency(allow_energy_overcap=True, **{field: n})
        return (kind, {"field": field, "num": n})
    if kind == "skin":
        skin_id = skin_cfg.skin_id_for_item(iid)
        if not skin_id:
            raise RuntimeError("skin item %d has no grantable skin" % iid)
        added, already = skin_store.grant([skin_id])
        if not added and not already:
            raise RuntimeError("skin %d could not be granted" % skin_id)
        return (kind, {"skinIds": added, "already": already})
    if kind == 'camp_skin':
        import camp_skin
        return (kind, {'campSkinIds': [camp_skin.grant_item(iid)]})
    if kind == "hero":
        base_id = int(cfg469.item_hero_base(iid) or 0)
        was_owned = base_id in set(gamedata.own_base_ids())
        made = []
        for _ in range(n):
            hero = gamedata.add_hero(base_id)
            if not hero:
                raise RuntimeError("hero item %d maps to unavailable base %d" %
                                   (iid, base_id))
            made.append(hero)
        return (kind, {
            "heroes": made,
            "new_base": ([] if was_owned else
                         [(base_id, int(made[0].get("iHeroId") or 0))]),
        })
    if kind == "equip":
        made = []
        for _ in range(n):
            # Store-created equipment carries the rank-derived star, master
            # attribute and vice pools.  gamedata.add_equip() is only the
            # legacy low-level shell and defaults every reward to one star.
            e = equip_store.create(iid)
            if e:
                made.append(e)
        if len(made) != n:
            raise RuntimeError("equipment %d could not be granted" % iid)
        return (kind, {"count": len(made), "uids": [x.get("iItemUid") for x in made]})
    if kind == "artifact":
        made = []
        for _ in range(n):
            a = gamedata.add_artifact(iid)
            if a:
                made.append(a)
        if len(made) != n:
            raise RuntimeError("artifact %d could not be granted" % iid)
        return (kind, {"count": len(made), "uids": [x.get("iItemUid") for x in made]})
    gamedata.add_item(iid, n)
    return (kind, {"itemId": iid, "num": n})


# ---------------------------------------------------------------- 购买（核心）
def can_buy(product_id, num=1, now=None, ignore_money=False):
    """只判断，不改档。返回 dict{ok, code, msg, product, unit, total, left}。"""
    pid = _int(product_id)
    n = _int(num, 1) or 1
    p = by_id(pid)
    if p is None:
        return {"ok": False, "code": "no_product",
                "msg": "商品 %d 不在售" % pid, "product": None}
    if p.get('passKind'):
        import battle_pass
        return battle_pass.product_check(p, _int(num), now, ignore_money)
    import union_state
    level = union_state.my_level()
    if pid in (820005, 821001, 822001):
        import growth_fund
        if level < growth_fund.purchase_level(pid):
            return {'ok': False, 'code': 'level', 'msg': 'Growth fund level requirement not met', 'product': p}
    if not _int(p.get('buyMinLevel'), 1) <= level <= _int(p.get('buyMaxLevel'), 100):
        return {'ok': False, 'code': 'level', 'msg': 'Purchase level requirement not met', 'product': p}
    previous = _int(p.get('preProduct'))
    if previous and p.get('optProductType') == 1:
        parent = by_id(previous)
        if (not parent or parent['limitNum'] <= 0 or
                bought(previous, now) < parent['limitNum']):
            return {'ok': False, 'code': 'chain_locked',
                    'msg': 'Previous gift must be purchased first', 'product': p}
    skin_ids = {skin_cfg.skin_id_for_item(r[0]) for r in p.get('rewards', [])}
    skin_ids.discard(0)
    import camp_skin
    camp_ids = {camp_skin.BY_ITEM[r[0]] for r in p.get('rewards', []) if r[0] in camp_skin.BY_ITEM}
    if camp_ids and (n != 1 or any(camp_skin.owns(sid) for sid in camp_ids)):
        return {'ok': False, 'code': 'owned_camp_skin' if n == 1 else 'bad_num',
                'msg': 'Campsite skin already owned or invalid purchase quantity', 'product': p}
    if skin_ids and (n != 1 or any(skin_store.owns(sid) for sid in skin_ids)):
        return {'ok': False, 'code': 'owned_skin' if n == 1 else 'bad_num',
                'msg': 'Skin already owned or invalid purchase quantity', 'product': p}
    if n < 1 or n > MAX_BUY:
        return {"ok": False, "code": "bad_num",
                "msg": "数量必须在 1..%d 之间（收到 %d）" % (MAX_BUY, n),
                "product": p}
    lf = left(pid, now)
    if lf is not None and n > lf:
        return {"ok": False, "code": "limit",
                "msg": "限购：本周期还剩 %d 次，请求 %d 次" % (lf, n),
                "product": p, "left": lf}
    totals = [(iid, amount * n) for iid, amount, _param in p.get("prices") or []]
    if not ignore_money:
        for iid, total in totals:
            have = balance(iid)
            if have < total:
                name = (cfg469.item(iid) or {}).get("name") or ("货币%d" % iid)
                return {"ok": False, "code": "no_money",
                        "msg": "余额不足：需要 %s×%d，现有 %d"
                               % (name, total, have),
                        "product": p, "total": total, "have": have,
                        "left": lf, "costs": totals}
    return {"ok": True, "code": "ok", "msg": "可购买",
            "product": p, "unit": p["priceNum"],
            "total": sum(x[1] for x in totals), "costs": totals, "left": lf}


def buy(product_id, num=1, now=None, free=False, strict=True):
    """买一次（可多件）。返回结果 dict；**所有分支都带 ok/code/msg**。

    free=True   —— 免单（GM 面板自测用；仍走限购与发放，只跳过扣费）
    strict=False —— 扣费失败也发货（排障用，默认关；线上不要开）
    """
    # Balance, grant and purchase count must be one transaction, including
    # simultaneous clicks from separate connections.
    with gamedata._lock:
        return _buy_locked(product_id, num, now, free, strict)


def _buy_locked(product_id, num=1, now=None, free=False, strict=True):
    pid = _int(product_id)
    product = by_id(pid)
    if product and product.get('passKind'):
        import battle_pass
        return battle_pass.purchase(product, _int(num), now, free, strict)
    n = _int(num, 1) or 1
    chk = can_buy(pid, n, now, ignore_money=free or not strict)
    if not chk["ok"] and not (chk["code"] == "no_money" and not strict):
        return chk
    p = chk["product"] or by_id(pid)
    if p is None:
        return {"ok": False, "code": "no_product", "msg": "商品 %d 不在售" % pid}

    snapshot = copy.deepcopy(gamedata.doc())
    costs = [] if free else [(iid, amount * n)
                             for iid, amount, _param in p.get("prices") or []]
    paid = []
    try:
        for cost_item, total in costs:
            if total > 0 and pay(cost_item, total):
                paid.append((cost_item, total))
            elif total > 0 and strict:
                raise RuntimeError("insufficient asset %d x%d" % (cost_item, total))

        grants = []
        got = []
        boost_units = 0
        delay_gift = None
        if pid in DELAY_GIFT_PRODUCTS:
            delay_gift = _activate_delay_gift(pid, now)
        else:
            reward_rows = p.get("rewards") or []
            if pid == DAILY_FREE_GIFT_PRODUCT_ID:
                reward_rows = [(iid, amount, 0)
                               for iid, amount in daily_free_gift_rewards(now)]
            if p['shelfId'] == 3101:
                import shape_shop
                reward_rows = [(iid, quantity, 0) for box_id, amount, _param in reward_rows
                               for iid, quantity in shape_shop.box_rewards(box_id, int(amount) * n)]
                n_multiplier = 1
            else:
                n_multiplier = n
            for give_item, unit_num, _param in reward_rows:
                give_num = int(unit_num) * n_multiplier
                if int(give_item) == HERO_EXP_BOOST_ITEM_ID:
                    kind = "boost"
                    detail = activate_hero_exp_boost(give_num, now)
                    boost_units += give_num
                elif int(give_item) == 4021:
                    kind = "boost"
                    detail = activate_gold_boost(give_num, now)
                else:
                    kind, detail = grant(give_item, give_num)
                grants.append({"kind": kind, "itemId": int(give_item),
                               "num": give_num, "detail": detail})
                got.append((int(give_item), give_num))
    except Exception as e:  # noqa: BLE001
        live = gamedata.doc()
        live.clear()
        live.update(snapshot)
        try:
            gamedata.flush()
        except Exception:  # noqa: BLE001
            pass
        return {"ok": False, "code": "grant_failed",
                "msg": "购买失败，已回滚：%r" % (e,), "product": p}

    rec_n = _record(pid, n, now, product=p)
    if pid == DAILY_FREE_GIFT_PRODUCT_ID:
        _mark_daily_free_gift(now, got)
    if boost_units:
        applied = _hero_exp_boost_applied_purchases()
        applied[str(pid)] = rec_n
        if pid == HERO_EXP_BOOST_PRODUCT_ID:
            _store()["exp_boost_applied_purchases"] = rec_n
    if pid in FIRST_CHARGE_PRODUCT_IDS:
        st = _store()
        st["first_charge"] = 1
        st["first_got"] = 1
        st["first_charge_reward_v"] = FIRST_CHARGE_REWARD_VERSION
    try:
        gamedata.flush()
    except Exception:  # noqa: BLE001
        pass
    # 任务打点（「在商店类型 X 中购买 N 次」这类条件靠它推进）
    try:
        import quest_taps
        for give_item, _give_num in got:
            quest_taps.emit("shop_buy", shelf_id=p["shelfId"],
                            item_id=give_item, count=n)
    except Exception:  # noqa: BLE001
        pass

    total = sum(x[1] for x in paid)
    first = grants[0] if grants else {"kind": "none", "detail": {}}
    res = {
        "ok": True, "code": "ok",
        "msg": "购买成功：%s（%d 项奖励，支付 %d）"
               % (p["name"], len(got), total),
        "product": p, "num": n,
        "got": got, "paid": paid, "grants": grants,
        "kind": first["kind"], "detail": first["detail"],
        "delayGift": delay_gift,
        "bought": rec_n, "left": left(pid, now),
        "free": bool(free or p.get("payment") == "free"),
        "cash": bool(p.get("payment") == "cash"),
    }
    return res


def purchase_diamond_sku(product_id, num=1):
    """Fulfil an offline platform-store diamond SKU through protocol 11755."""
    pid = _int(product_id)
    n = _int(num, 1)
    sku = DIAMOND_SKU_PRODUCTS.get(pid)
    if sku is None:
        return {"ok": False, "code": "no_product",
                "msg": "充值商品 %d 不存在" % pid, "product": None}
    if n < 1 or n > MAX_BUY:
        return {"ok": False, "code": "bad_num",
                "msg": "数量必须在 1..%d 之间（收到 %d）" % (MAX_BUY, n),
                "product": None}

    st = _store()
    bought_map = st["diamond_sku_buy"]
    previous = max(0, _int(bought_map.get(sku["sku"])))
    first_bonus = sku["first"] if previous == 0 else 0
    amount = (sku["base"] + sku["extra"]) * n + first_bonus
    product = {
        "productId": pid,
        "shelfId": 401,
        "name": sku["sku"],
        "prices": [],
        "rewards": [(4, amount, 0)],
        "payment": "offline_topup",
        "priceItemId": 0,
    }
    snapshot = copy.deepcopy(gamedata.doc())
    try:
        kind, detail = grant(4, amount)
        bought_map[sku["sku"]] = previous + n
        gamedata.flush()
    except Exception as e:  # noqa: BLE001
        live = gamedata.doc()
        live.clear()
        live.update(snapshot)
        try:
            gamedata.flush()
        except Exception:  # noqa: BLE001
            pass
        return {"ok": False, "code": "grant_failed",
                "msg": "充值发货失败，已回滚：%r" % (e,), "product": product}

    grant_row = {"kind": kind, "itemId": 4, "num": amount, "detail": detail}
    return {
        "ok": True, "code": "ok", "msg": "充值钻石到账",
        "product": product, "num": n, "got": [(4, amount)], "paid": [],
        "grants": [grant_row], "kind": kind, "detail": detail,
        "bought": previous + n, "left": None, "free": True, "cash": False,
        "offline_topup": True, "first_bonus": first_bonus,
    }


# ---------------------------------------------------------------- 私服兑换（钻石 → 资源）
def exchange(exid, times=1, now=None):
    """按 EXCHANGE 表做钻石兑换。返回与 buy 同形状的结果。

    为什么要这个：CData_Shop 里**几乎没有**「钻石换抽卡资源」的商品
    （全表只有 1 件 60 钻石的商品），而客户端的商店只能显示它自己表里的
    productId —— 服务端凭空造一个 productId 客户端查不到、不渲染。
    所以「钻石换抽卡资源」做成服务端直兑，由 GM 面板触发（/api/shop/exchange），
    不进客户端货架。
    """
    ex = EXCHANGE.get(str(exid))
    if not ex:
        return {"ok": False, "code": "no_exchange",
                "msg": "没有兑换项 %r（可选：%s）" % (exid, ",".join(EXCHANGE))}
    n = max(1, _int(times, 1))
    st = _store()
    done = _int(st["exch"].get(str(exid)))
    lim = _int(ex.get("limit"))
    if lim > 0 and done + n > lim:
        return {"ok": False, "code": "limit",
                "msg": "「%s」限兑 %d 次，已兑 %d" % (ex["name"], lim, done)}
    ci, cn = ex["cost"]
    gi, gn = ex["get"]
    total = cn * n
    if balance(ci) < total:
        return {"ok": False, "code": "no_money",
                "msg": "钻石不足：需要 %d，现有 %d" % (total, balance(ci))}
    if not pay(ci, total):
        return {"ok": False, "code": "no_money", "msg": "扣费失败"}
    try:
        kind, detail = grant(gi, gn * n)
    except Exception as e:  # noqa: BLE001
        refund(ci, total)
        return {"ok": False, "code": "grant_failed", "msg": "兑换发货失败，已退款：%r" % (e,)}
    st["exch"][str(exid)] = done + n
    gamedata.flush()
    return {"ok": True, "code": "ok",
            "msg": "%s ×%d：花钻石%d → %s×%d"
                   % (ex["name"], n, total,
                      (cfg469.item(gi) or {}).get("name") or gi, gn * n),
            "got": [(gi, gn * n)], "paid": [(ci, total)],
            "kind": kind, "detail": detail, "times": done + n}


def exchange_list():
    out = []
    for k, v in EXCHANGE.items():
        ci, cn = v["cost"]
        gi, gn = v["get"]
        out.append({
            "id": k, "name": v["name"], "limit": _int(v.get("limit")),
            "cost": {"itemId": ci, "num": cn,
                     "name": (cfg469.item(ci) or {}).get("name") or ci,
                     "icon": (cfg469.item(ci) or {}).get("res") or ""},
            "get": {"itemId": gi, "num": gn,
                    "name": (cfg469.item(gi) or {}).get("name") or gi,
                    "icon": (cfg469.item(gi) or {}).get("res") or ""},
            "done": _int(_store()["exch"].get(k)),
        })
    return out


# ---------------------------------------------------------------- 客户端下发用
def has_buy_num(product_id):
    """iHasBuyNum 的值（两种口径可切，见模块头）。

    默认 sold（已买次数）；WOR_SHOP_HASBUY=left 时给「剩余次数」。
    """
    mode = os.environ.get("WOR_SHOP_HASBUY", "sold").strip().lower()
    if mode == "left":
        lf = left(product_id)
        return 0 if lf is None else lf
    return bought(product_id)


def next_fresh_time(product_id):
    p = by_id(product_id)
    if p is None:
        return 0
    if p.get('passKind'):
        import battle_pass
        return battle_pass.month_window()['end']
    return _period_end(p["period"])


def client_rows(limit=0, shelf_id=None, product_ids=None):
    """给 11752 的 CmdShopItem 列表（[{"iProductId", "iHasBuyNum", "iNextFreshTime"}]）。"""
    rows = []
    selected = set(product_ids) if product_ids is not None else None
    products = catalog()
    for p in products:
        if selected is not None and p["productId"] not in selected:
            continue
        if shelf_id is not None and p["shelfId"] != _int(shelf_id):
            continue
        owned_skin = (not p.get('passKind') and any(
            skin_store.owns(skin_cfg.skin_id_for_item(r[0]))
            for r in p.get('rewards', []) if skin_cfg.skin_id_for_item(r[0])))
        if owned_skin:
            # ActivityType 44 / shelf 1599 is built from a static client
            # product map.  Omitting an owned skin bundle from 11752 leaves
            # that static row at BuyNum=0, so the UI keeps showing 0/1.  Send
            # the authoritative sold-out count for this finite shelf; the
            # client then removes the card through its normal sold-out path.
            # Other skin shelves use different ownership/UI semantics and keep
            # the old omission behavior.
            if p.get('shelfId') != 1599 or _int(p.get('limitNum')) <= 0:
                continue
            owned_num = max(_int(p.get('limitNum')), has_buy_num(p['productId']))
        else:
            owned_num = has_buy_num(p['productId'])
        rows.append({
            "iProductId": p["productId"],
            "iHasBuyNum": owned_num,
            "iNextFreshTime": next_fresh_time(p["productId"]),
        })
        if limit and len(rows) >= limit:
            break
    return rows


def snapshot(query="", shelf_id=None, limit=200, offset=0):
    """GM 面板用：商品 + 限购状态 + 余额，可搜索。"""
    q = (query or "").strip()
    rows = []
    for p in catalog():
        if shelf_id is not None and p["shelfId"] != _int(shelf_id):
            continue
        if q:
            hay = "%s %s %s %s" % (p["productId"], p["name"], p["shelfId"], p["itemId"])
            if q.lower() not in hay.lower():
                continue
        d = dict(p)
        d["bought"] = bought(p["productId"])
        d["left"] = left(p["productId"])
        d["have"] = (balance(p["priceItemId"])
                     if p.get("priceItemId") else 0)
        d["affordable"] = (p.get("payment") != "asset" or all(
            balance(iid) >= amount
            for iid, amount, _param in (p.get("prices") or [])))
        rows.append(d)
    total = len(rows)
    off = max(0, _int(offset))
    lim = max(1, _int(limit, 200))
    return {"total": total, "rows": rows[off:off + lim],
            "shelves": sorted(set(p["shelfId"] for p in catalog()))}


# ---------------------------------------------------------------- 自检
def _selftest():
    """离线自检：不联网、不起游戏、**用临时存档**（绝不碰真档）。"""
    import json
    import tempfile

    import state

    # ★ [阶段494] 本自检断言的是**有限经济语义**（「金币 = 起始 − 400」「超额扣费失败」），
    #   而无限资源模式（默认开）会让 currency() 恒返回 INF_VAL、spend 直接放行 ——
    #   于是这些断言必然失败。那不是 bug，是**测试与运行模式不匹配**。
    #   这里显式切到有限模式，跑完恢复。
    _inf_saved = gamedata.INF_ENABLED
    gamedata.INF_ENABLED = False

    fails = []

    def chk(cond, msg, extra=""):
        if cond:
            print("   ok   %s" % msg)
        else:
            fails.append(msg)
            print("   FAIL %s %s" % (msg, extra))

    tmp = tempfile.mkdtemp(prefix="wor_shop_")
    state.SAVE_PATH = os.path.join(tmp, "save.json")
    gamedata._D = None
    gamedata.load()

    print("=" * 74)
    print("shop_sys 自检   存档沙箱 = %s" % state.SAVE_PATH)
    print("=" * 74)

    print("\n① 商品目录")
    cat = catalog(force=True)
    chk(len(cat) > 0, "官服筛选后仍有在售商品", "得 %d" % len(cat))
    shelf_ids = sorted(set(p["shelfId"] for p in cat))
    chk(shelf_ids == [1901, 2001, 2101, 2201, 2701],
        "只下发五个开放常驻货架", shelf_ids)
    chk(not any(3000 <= p["shelfId"] < 3100 for p in cat),
        "未启用活动生命周期时不下发活动货架")
    awake = [p for p in cat if p["shelfId"] == 1901]
    chk(bool(awake) and {p["productId"] for p in awake} == shop469._rotation_ids(_now()),
        "觉醒商店仅含当前官方轮换周", len(awake))
    chk(all(p["priceItemId"] > 0 and p["priceNum"] >= 0 for p in cat),
        "每件商品都有合法价格")
    kinds = {}
    for p in cat:
        kinds[p["kind"]] = kinds.get(p["kind"], 0) + 1
    print("      商品种类分布 = %s" % kinds)
    chk(kinds.get("item", 0) > 0 and (kinds.get("equip", 0) > 0 or kinds.get("artifact", 0) > 0),
        "商品里同时有普通道具与装备/神器（发放要分流）", kinds)
    chk(by_id(cat[0]["productId"]) is not None, "by_id 命中首个商品")
    chk(by_id(0) is None and by_id(999999999) is None, "by_id 不存在的 id 返回 None")

    print("\n② 周期键 / 周期结束时间")
    import time as _t
    base = _t.mktime((2026, 10, 20, 12, 0, 0, 0, 0, -1))     # 2026-10-20 周二
    k1 = _period_key("day", base)
    k2 = _period_key("day", base + 86400)
    chk(k1 != k2, "跨天后日键不同 (%s / %s)" % (k1, k2))
    chk(_period_key("day", base) == k1, "同日日键稳定")
    e = _period_end("day", base)
    chk(e > base and e - base <= 86400, "日周期结束在上限内", e - base)
    wk = _period_key("week", base)
    chk(wk.startswith("w:"), "周键形状 %s" % wk)
    chk(_period_end("week", base) >= e, "周周期结束不早于日周期")
    chk(_period_key("none", base) == "n" and _period_end("none", base) == 0,
        "不限购周期键为 n、结束时间为 0")

    print("\n③ 无限购商品：连买 3 次不拦")
    free_item = next((p for p in cat if p["limitNum"] <= 0), None)
    if free_item is None:
        chk(False, "找不到 limitNum=0 的商品（表变了？）")
    else:
        pid = free_item["productId"]
        print("      选中 pid=%s %s 价格 %s×%s limitType=%s"
              % (pid, free_item["name"], free_item["priceName"],
                 free_item["priceNum"], free_item["limitType"]))
        reset(all_=True)
        gamedata.add_currency(coin=10 ** 9, diamond=10 ** 9, energy=10 ** 6)
        if free_item["priceItemId"] not in MONEY:
            gamedata.add_item(free_item["priceItemId"], 10 ** 6)
        for i in range(3):
            r = buy(pid, 1)
            chk(r["ok"], "第 %d 次购买成功" % (i + 1), r.get("msg"))
        chk(left(pid) is None, "无限购商品 left=None")
        chk(bought(pid) == 3, "记账为 3 次", bought(pid))

    print("\n④ 限购商品：买到上限后被拦")
    lim_item = next((p for p in cat if p["limitNum"] == 1), None)
    if lim_item is None:
        chk(False, "找不到 limitNum=1 的商品")
    else:
        pid = lim_item["productId"]
        reset(all_=True)
        if lim_item["priceItemId"] not in MONEY:
            gamedata.add_item(lim_item["priceItemId"], 10 ** 5)
        r1 = buy(pid, 1)
        r2 = buy(pid, 1)
        chk(r1["ok"], "第一次买成功", r1.get("msg"))
        chk(not r2["ok"] and r2["code"] == "limit", "第二次被限购拦住", r2.get("msg"))
        chk(left(pid) == 0, "剩余次数 0", left(pid))
        reset(pid)
        chk(left(pid) == 1 and bought(pid) == 0, "reset 后恢复可买")

    print("\n⑤ 余额不足：不扣钱也不发货")
    item_p = next((p for p in cat
                   if p["priceItemId"] not in MONEY and p["limitNum"] <= 0), None)
    if item_p is None:
        chk(False, "找不到用道具支付的商品")
    else:
        pid = item_p["productId"]
        reset(all_=True)
        cur_item = item_p["priceItemId"]
        have0 = balance(cur_item)
        if have0 > 0:                            # 先清干净再测
            gamedata.add_item(cur_item, -have0)
        bag0 = dict(gamedata.items())
        r = buy(pid, 1)
        chk(not r["ok"] and r["code"] == "no_money", "余额不足被拦", r.get("msg"))
        chk(balance(cur_item) == 0, "余额没被扣成负数", balance(cur_item))
        chk(dict(gamedata.items()) == bag0, "背包没被改动")

    print("\n⑥ 数量上限 / 不存在商品 / 数量 0")
    any_pid = cat[0]["productId"]
    chk(not buy(any_pid, 0)["ok"], "数量 0 被拒")
    chk(not buy(any_pid, MAX_BUY + 1)["ok"], "数量 > MAX_BUY 被拒")
    chk(not buy(0, 1)["ok"], "productId=0 被拒")
    chk(not buy(123456789, 1)["ok"], "不存在商品被拒")

    print("\n⑦ 发放分流：道具 / 货币 / 装备 / 神器")
    for iid, want in ((999001, "item"), (4, "currency"), (100101, "equip"),
                      (204301, "artifact")):
        k = _kind_of(iid)
        chk(k == want, "itemId=%s 判为 %s" % (iid, want), "得 %s" % k)

    print("\n⑦b 商城装备：按阶位造星级和完整属性")
    import equip_rank
    kind, detail = grant(922552, 1)
    equip = equip_store.by_uid(detail.get("uids", [0])[0])
    chk(kind == "equip" and equip is not None, "商城发放得到装备实例", detail)
    if equip is not None:
        expected_star = equip_rank.star_for(922552, equip["iItemUid"])
        chk(equip.get("iStarLvl") == expected_star,
            "星级来自装备阶位（不是旧路径固定 1 星）",
            "%s != %s" % (equip.get("iStarLvl"), expected_star))
        chk(bool(equip.get("vMasterAttrList")), "主属性已生成")
        chk(bool(equip.get("vViceAttrList")), "副属性已生成")

    print("\n⑧ 货币支付走 currency，不走 items")
    # 用相对量断言：前面几步已经给过巨额金币，写死绝对值会误报。
    c0 = int(gamedata.currency()["coin"])
    bag_before = dict(gamedata.items())
    ok = pay(1, 400)
    chk(ok, "扣金币 400 成功")
    chk(int(gamedata.currency()["coin"]) == c0 - 400, "金币 = 起始 - 400",
        gamedata.currency()["coin"])
    chk(dict(gamedata.items()) == bag_before, "背包 items 未变（货币不落 items）")
    c1 = int(gamedata.currency()["coin"])
    chk(not pay(1, c1 + 10 ** 6), "超额扣金币失败")
    chk(int(gamedata.currency()["coin"]) == c1, "失败不改余额")

    print("\n⑨ 兑换：钻石 → 稀有召唤水晶")
    gamedata.add_currency(diamond=1000)
    d0 = int(gamedata.currency()["diamond"])
    c0 = gamedata.item_count(8)
    r = exchange("crystal_rare", 1)
    chk(r["ok"], "兑换成功", r.get("msg"))
    chk(int(gamedata.currency()["diamond"]) == d0 - 88, "钻石 -88",
        gamedata.currency()["diamond"])
    chk(gamedata.item_count(8) == c0 + 1, "稀有召唤水晶 +1",
        gamedata.item_count(8))
    chk(not exchange("nope")["ok"], "未知兑换项被拒")
    chk([x["id"] for x in exchange_list()] == list(EXCHANGE),
        "兑换列表包含全部定义项")

    print("\n⑩ 落盘 / 重载：限购记账不丢")
    reset(all_=True)
    if free_item is not None:
        # ⑤ 步为了测「余额不足」把某个货币清空了，这里先补足再买 ——
        # 否则 buy 静默失败、n_before=0，这条断言会「假通过」（实测踩过）。
        ci = free_item["priceItemId"]
        if ci in MONEY:
            gamedata.add_currency(**{MONEY[ci]: 10 ** 6})
        else:
            gamedata.add_item(ci, 10 ** 6)
        r = buy(free_item["productId"], 1)
        chk(r["ok"], "补足货币后购买成功", r.get("msg"))
        n_before = bought(free_item["productId"])
        chk(n_before >= 1, "购买后已购次数 >= 1", n_before)
        gamedata.flush()
        was = state.get("player") or {}
        chk(isinstance((was.get("shop") or {}).get("buy"), dict)
            and bool((was.get("shop") or {}).get("buy")),
            "存档里真的有 shop.buy 节点", list(((was.get("shop") or {}).get("buy") or {}))[:3])
        gamedata._D = None
        gamedata.load()
        chk(bought(free_item["productId"]) == n_before,
            "重载后已购次数仍为 %d" % n_before, bought(free_item["productId"]))

    print("\n⑪ 客户端行结构（CmdShopItem）")
    rows = client_rows(limit=5)
    chk(len(rows) == 5, "client_rows(limit=5) 给 5 条", len(rows))
    chk(all(set(r) == {"iProductId", "iHasBuyNum", "iNextFreshTime"} for r in rows),
        "每条只含 CmdShopItem 的三个字段")
    chk(all(r["iProductId"] > 0 for r in rows), "iProductId 全为正")
    os.environ["WOR_SHOP_HASBUY"] = "left"
    lf_item = next((p for p in catalog() if p["limitNum"] > 0), None)
    if lf_item:
        reset(all_=True)
        chk(has_buy_num(lf_item["productId"]) == lf_item["limitNum"],
            "left 口径下未买时 = limitNum", has_buy_num(lf_item["productId"]))
    os.environ.pop("WOR_SHOP_HASBUY", None)

    print("\n⑫ 五个货架端到端购买：扣费、到账、记账")
    for sid in shelf_ids:
        # 避免奖励与支付使用同一 itemId，保证余额断言没有歧义。
        p = next((x for x in cat
                  if x["shelfId"] == sid
                  and x["itemId"] != x["priceItemId"]), None)
        if p is None:
            chk(False, "货架 %d 找不到可验收商品" % sid)
            continue
        reset(all_=True)
        cost = p["priceNum"]
        if p["priceItemId"] in MONEY:
            gamedata.add_currency(**{MONEY[p["priceItemId"]]: cost + 123})
        else:
            gamedata.add_item(p["priceItemId"], cost + 123)
        cost_before = balance(p["priceItemId"])
        if p["kind"] == "equip":
            reward_before = len(gamedata.equips())
        elif p["kind"] == "artifact":
            reward_before = len(gamedata.artifacts())
        else:
            reward_before = balance(p["itemId"])
        r = buy(p["productId"], 1)
        if p["kind"] == "equip":
            reward_after = len(gamedata.equips())
        elif p["kind"] == "artifact":
            reward_after = len(gamedata.artifacts())
        else:
            reward_after = balance(p["itemId"])
        chk(r["ok"], "货架 %d 商品 %d 购买成功" % (sid, p["productId"]),
            r.get("msg"))
        chk(balance(p["priceItemId"]) == cost_before - cost,
            "货架 %d 正确扣费 %d" % (sid, cost), balance(p["priceItemId"]))
        chk(reward_after == reward_before + p["num"],
            "货架 %d 正确到账 %s x%d" % (sid, p["kind"], p["num"]),
            "%d -> %d" % (reward_before, reward_after))
        chk(bought(p["productId"]) == 1,
            "货架 %d 已购次数记为 1" % sid, bought(p["productId"]))

    print("\n⑬ 下架 / 过期 / 跨服商品不能绕过目录购买")
    raw_shop = shop469._table(shop469.SHOP_JSON)
    visible_ids = {p["productId"] for p in cat}
    now_ts = int(_now())
    excluded = {
        "下架": next((_int(x.get("m_ProductId")) for x in raw_shop
                    if not _int(x.get("m_PutOnShelf"))
                    and _int(x.get("m_ProductId")) > 0), 0),
        "过期": next((_int(x.get("m_ProductId")) for x in raw_shop
                    if _int(x.get("m_PutOnShelf"))
                    and shop469._time_value(x.get("m_EndShowTime"))
                    and shop469._time_value(x.get("m_EndShowTime")) < now_ts), 0),
        "跨服": next((_int(x.get("m_ProductId")) for x in raw_shop
                    if _int(x.get("m_PutOnShelf"))
                    and x.get("m_ShowServer")
                    and not shop469._server_matches(x.get("m_ShowServer"), 1)), 0),
    }
    for reason, pid in excluded.items():
        chk(pid > 0, "官服表中找到%s测试样本" % reason)
        if pid > 0:
            chk(pid not in visible_ids, "%s商品 %d 未进入展示目录" % (reason, pid))
            r = buy(pid, 1, free=True)
            chk(not r["ok"] and r["code"] == "no_product",
                "%s商品 %d 返回 no_product" % (reason, pid), r)

    print("\n" + "=" * 74)
    gamedata.INF_ENABLED = _inf_saved      # 恢复运行模式，别把副作用留给调用方
    if fails:
        print("自检失败 %d 项：%s" % (len(fails), fails))
        return 1
    print("ALL PASS（含五货架购买与无效商品拦截）")
    return 0


def _official_selftest():
    """Smoke test live-list filtering plus asset/cash purchase paths."""
    import json
    import tempfile
    import state

    tmp = tempfile.mkdtemp(prefix="wor_shop_")
    state.SAVE_PATH = os.path.join(tmp, "save.json")
    gamedata._D = None
    gamedata.INF_ENABLED = False
    gamedata.load()
    old_live_path = shop_official.LIVE_CATALOG_PATH
    test_live_path = os.path.join(tmp, "shop_live_catalog.json")
    shop_official.LIVE_CATALOG_PATH = test_live_path
    try:
        definitions = shop_official.catalog(active_only=True, live_only=False)
        safe_gift_ids = {p["productId"] for p in definitions
                         if is_safe_gift_product(p)}
        # Audited W-coin gifts also use the compatibility path, but are paid
        # purchases even when their voucher price comes from Store metadata.
        assert {1599001, 1599002, 1599003, 9401003}.issubset(safe_gift_ids)
        assert not safe_gift_ids.intersection({199062, 199186, 199187,
                                               1899018, 1899019, 1899020,
                                               1899021, 1899022, 9401009})

        # Missing and malformed captured lists still publish the audited gift
        # families plus explicit compatibility products. Other historical
        # activity rows remain fail-closed.
        import skin_sale
        rotated_ids = skin_sale.EVENT_PRODUCTS | skin_sale.COMPANION_PRODUCTS | {skin_sale.FALLBACK}
        published_gift_ids = safe_gift_ids - rotated_ids
        default_ids = (safe_gift_ids | COMPAT_PRODUCT_IDS) - rotated_ids
        assert {p["productId"] for p in catalog(force=True)} == default_ids
        with open(test_live_path, "w", encoding="utf-8") as fh:
            fh.write("not json")
        assert {p["productId"] for p in catalog(force=True)} == default_ids

        asset_def = next(p for p in definitions
                         if p.get("prices") and p.get("rewards"))
        token_def = next(p for p in definitions
                         if p.get("tokenPrices") and p.get("rewards"))
        cash_def = next(p for p in definitions
                        if p.get("storeProductId")
                        and not p["storeProductId"].startswith("free&")
                        and not _gift_prices(p)
                        and p.get("rewards"))
        live_ids = [asset_def["productId"], cash_def["productId"],
                    token_def["productId"]]
        with open(test_live_path, "w", encoding="utf-8") as fh:
            json.dump({"productIds": live_ids}, fh)

        rows = catalog(force=True)
        assert {p["productId"] for p in rows} == set(live_ids) | default_ids
        asset = next(p for p in rows if p["productId"] == asset_def["productId"])
        for iid, amount, _param in asset["prices"]:
            if iid in MONEY:
                gamedata.add_currency(**{MONEY[iid]: amount})
            else:
                gamedata.add_item(iid, amount)
        result = buy(asset["productId"])
        assert result["ok"] and result["got"] == [
            (iid, amount) for iid, amount, _param in asset["rewards"]]

        # Token-priced products expose ``tokenPrices`` rather than ordinary
        # ``prices``. They must enter the same atomic payment path and consume
        # the corresponding point item (31011/W coins).
        token = next(p for p in rows if p["productId"] == token_def["productId"])
        assert token["priceItemId"] == token_def["tokenPrices"][0][0]
        token_cost = token["priceNum"]
        gamedata.add_item(token["priceItemId"], token_cost + 1)
        token_before = balance(token["priceItemId"])
        token_result = buy(token["productId"])
        assert token_result["ok"] and token_result["paid"] == [
            (token["priceItemId"], token_cost)]
        assert balance(token["priceItemId"]) == token_before - token_cost

        cash = next(p for p in rows if p["productId"] == cash_def["productId"])
        result = buy(cash["productId"])
        assert result["ok"] and result["cash"] and not result["paid"]
        assert len(result["got"]) == len(cash["rewards"])

        # The recommended starter bundles use platform-store SKU strings in
        # the old client. They must remain buyable through numeric protocol
        # 11755, grant the exact definition rewards, and enforce the 2-buy cap.
        expected_gifts = {
            817001: {
                "sku": "diamond_29.99&45",
                "art": "zgame/shop/pushgift_New/Pushgift_Heropack_Ain_New_New_all.png",
                "rewards": [(8, 10), (31, 1), (4011, 10), (14001, 4),
                            (13002, 5), (13003, 250), (5, 40000), (4, 400)],
            },
            817002: {
                "sku": "diamond_49.99&63",
                "art": "zgame/shop/pushgift_New/Pushgift_Heropack_Nauvras_New_all.png",
                "rewards": [(8, 16), (31, 2), (15001, 1), (14002, 3),
                            (13004, 120), (5, 60000), (4, 600), (1, 300000)],
            },
        }
        rows_by_id = {p["productId"]: p for p in rows}
        for gift_pid, expected in expected_gifts.items():
            gift = rows_by_id[gift_pid]
            assert gift["storeProductId"] == expected["sku"]
            assert gift["art"] == expected["art"]
            assert gift["limitNum"] == 2 and gift["payment"] == "asset"
            assert [(iid, amount) for iid, amount, _param in gift["rewards"]] == \
                expected["rewards"]

            reset(gift_pid)
            money_before = {iid: balance(iid) for iid in MONEY}
            purchase_now = _now()
            boost_before = max(purchase_now, hero_exp_boost_until())
            boost_item_before = gamedata.item_count(HERO_EXP_BOOST_ITEM_ID)
            token_before = balance(31011)
            gamedata.add_item(31011, gift["priceNum"] * 2)
            first = buy(gift_pid, now=purchase_now)
            assert first["ok"] and not first["cash"]
            assert first["paid"] == [(31011, gift["priceNum"])]
            assert first["got"] == expected["rewards"]
            assert first["bought"] == 1 and first["left"] == 1
            reward_money = dict((iid, amount) for iid, amount in expected["rewards"]
                                if iid in MONEY)
            for iid, amount in money_before.items():
                assert balance(iid) == amount + reward_money.get(iid, 0)
            if gift_pid == 817001:
                assert balance(4) == money_before[4] + 400
                assert gamedata.item_count(HERO_EXP_BOOST_ITEM_ID) == boost_item_before
                assert hero_exp_boost_until() == \
                    boost_before + 10 * HERO_EXP_BOOST_SECONDS

            second = buy(gift_pid, now=purchase_now)
            assert second["ok"] and second["got"] == expected["rewards"]
            assert balance(31011) == token_before
            assert second["bought"] == 2 and second["left"] == 0
            if gift_pid == 817001:
                assert balance(4) == money_before[4] + 800
                assert gamedata.item_count(HERO_EXP_BOOST_ITEM_ID) == boost_item_before
                assert hero_exp_boost_until() == \
                    boost_before + 20 * HERO_EXP_BOOST_SECONDS
            full_snapshot = copy.deepcopy(gamedata.doc())
            blocked = buy(gift_pid)
            assert not blocked["ok"] and blocked["code"] == "limit"
            assert gamedata.doc() == full_snapshot

        # Every auto-published gift must complete the actual grant transaction.
        # Restore the same baseline before each purchase so duplicate skins and
        # product limits cannot hide an ordering-dependent failure.
        gift_baseline = copy.deepcopy(gamedata.doc())
        gifts_by_id = {p["productId"]: p for p in definitions
                       if p["productId"] in safe_gift_ids}
        for gift_pid in sorted(published_gift_ids):
            live = gamedata.doc()
            live.clear()
            live.update(copy.deepcopy(gift_baseline))
            reset(gift_pid)
            gift = gifts_by_id[gift_pid]
            for iid, amount, _param in _gift_prices(gift):
                if iid in MONEY:
                    gamedata.add_currency(**{MONEY[iid]: amount})
                else:
                    gamedata.add_item(iid, amount)
            result = buy(gift_pid)
            assert result["ok"], (gift_pid, result.get("code"), result.get("msg"))
            expected = [(iid, amount) for iid, amount, _param in gift["rewards"]]
            if gift_pid == DAILY_FREE_GIFT_PRODUCT_ID:
                expected = list(daily_free_gift_rewards())
            assert result["got"] == expected, (gift_pid, result["got"], expected)
            assert len(result["grants"]) == len(expected)
            for grant_row in result["grants"]:
                if grant_row["kind"] == "skin":
                    sid = skin_cfg.skin_id_for_item(grant_row["itemId"])
                    assert sid and skin_store.owns(sid), (gift_pid, grant_row)
        live = gamedata.doc()
        live.clear()
        live.update(gift_baseline)

        # String platform SKUs are routed to reserved ids in offline mode.
        # Every SKU gets its first bonus once; subsequent purchases do not.
        for sku_pid, sku in DIAMOND_SKU_PRODUCTS.items():
            before = balance(4)
            first = purchase_diamond_sku(sku_pid)
            recurring = sku["base"] + sku["extra"]
            assert first["ok"] and first["first_bonus"] == sku["first"]
            assert first["got"] == [(4, recurring + sku["first"])]
            second = purchase_diamond_sku(sku_pid)
            assert second["ok"] and second["first_bonus"] == 0
            assert second["got"] == [(4, recurring)]
            assert balance(4) == before + recurring * 2 + sku["first"]
            assert _store()["diamond_sku_buy"][sku["sku"]] == 2

        # A save produced by the broken build has a purchase record plus one
        # sweep ticket. Repair it once and verify every authoritative reward.
        reset(1101002)
        st = _store()
        st.pop("first_charge_reward_v", None)
        _record(1101002, 1)
        sweep_before = gamedata.item_count(47)
        gamedata.add_item(47, 1)
        diamond_before = balance(4)
        coin_before = balance(1)
        exp_before = balance(5)
        emblem_before = balance(14011)
        heroes_before = len([h for h in gamedata.heroes()
                             if int(h.get("iBaseId") or 0) == 2358])
        repair = compensate_first_charge()
        assert repair["applied"] and repair["got"] == [
            (20358, 1), (4, 50), (5, 10000), (14011, 15), (1, 5000)]
        assert gamedata.item_count(47) == sweep_before
        assert balance(4) == diamond_before + 50
        assert balance(1) == coin_before + 5000
        assert balance(5) == exp_before + 10000
        assert balance(14011) == emblem_before + 15
        assert len([h for h in gamedata.heroes()
                    if int(h.get("iBaseId") or 0) == 2358]) == heroes_before + 1
        snapshot = copy.deepcopy(gamedata.doc())
        assert not compensate_first_charge()["applied"]
        assert gamedata.doc() == snapshot

        # A save produced before the entitlement fix has a purchase record and
        # ten inert 4011 items. Repair exactly once and preserve the exact unit
        # count from the starter bundle.
        reset(817001)
        st = _store()
        _hero_exp_boost_applied_purchases().pop("817001", None)
        _record(817001, 1)
        stale = gamedata.item_count(HERO_EXP_BOOST_ITEM_ID)
        gamedata.add_item(HERO_EXP_BOOST_ITEM_ID, 10)
        repair_base = 2000000000
        repair = compensate_hero_exp_boost(repair_base)
        assert repair["applied"] and repair["count"] == 10
        assert repair["products"] == [817001] and repair["removed"] == 10
        assert gamedata.item_count(HERO_EXP_BOOST_ITEM_ID) == stale
        assert hero_exp_boost_until() == repair_base + 10 * HERO_EXP_BOOST_SECONDS
        snapshot = copy.deepcopy(gamedata.doc())
        assert not compensate_hero_exp_boost(repair_base)["applied"]
        assert gamedata.doc() == snapshot

        # Focused regression set for the store bugs fixed after the original
        # live-list smoke test.
        regression_ids = [304001, 401002, 501001, 502001, 503001,
                          892001, 893001]
        with open(test_live_path, "w", encoding="utf-8") as fh:
            json.dump({"productIds": regression_ids}, fh)
        assert set(regression_ids).issubset(
            {p["productId"] for p in catalog(force=True)})

        # The daily free purchase must resolve to useful contents, never 31036.
        test_now = int(_now())
        reset(DAILY_FREE_GIFT_PRODUCT_ID)
        _store()["daily_free_gifts"].clear()
        placeholder_before = gamedata.item_count(DAILY_FREE_GIFT_PLACEHOLDER_ID)
        free_result = buy(DAILY_FREE_GIFT_PRODUCT_ID, now=test_now)
        expected_free = list(daily_free_gift_rewards(test_now))
        assert free_result["ok"] and free_result["got"] == expected_free
        assert gamedata.item_count(DAILY_FREE_GIFT_PLACEHOLDER_ID) == placeholder_before

        # Repair a save made by the broken build exactly once.
        _store()["daily_free_gifts"].clear()
        gamedata.add_item(DAILY_FREE_GIFT_PLACEHOLDER_ID, 1)
        reward_before = {iid: balance(iid) for iid, _amount in expected_free}
        repaired = compensate_daily_free_gift(test_now)
        assert repaired["applied"] and repaired["got"] == expected_free
        assert repaired["removed"] == [(DAILY_FREE_GIFT_PLACEHOLDER_ID, -1)]
        for iid, amount in expected_free:
            assert balance(iid) == reward_before[iid] + amount
        snapshot = copy.deepcopy(gamedata.doc())
        assert not compensate_daily_free_gift(test_now)["applied"]
        assert gamedata.doc() == snapshot

        # The diamond-shop stamina potion remains a real item reward.
        reset(401002)
        gamedata.add_currency(diamond=60)
        potion_before = gamedata.item_count(2001)
        potion_result = buy(401002, now=test_now)
        assert potion_result["ok"] and potion_result["got"] == [(2001, 1)]
        assert gamedata.item_count(2001) == potion_before + 1

        # All three monthly cards settle once on shop open semantics.
        _store()["monthly_cards"] = {}
        for monthly_pid in (501001, 502001, 503001):
            purchase_monthly_card(monthly_pid, now=test_now)
        daily_before = {iid: balance(iid) for iid in (3, 4, 8, 17)}
        daily = claim_all_active_monthly_cards(test_now)
        assert daily["got"] == [(8, 1), (4, 80), (3, 300), (17, 20)]
        assert balance(8) == daily_before[8] + 1
        assert balance(4) == daily_before[4] + 80
        assert balance(3) == daily_before[3] + 300
        assert balance(17) == daily_before[17] + 20
        snapshot = copy.deepcopy(gamedata.doc())
        assert not claim_all_active_monthly_cards(test_now)["got"]
        assert gamedata.doc() == snapshot

        # Seven-day gifts already work through quests; pin both day-one paths.
        import questengine
        expected_delay = {
            892001: (540035, [(31, 1, 0), (4, 400, 0),
                              (1, 210000, 0), (3, 100, 0)]),
            893001: (540042, [(3, 600, 0), (17, 40, 0)]),
        }
        delay_energy_total = 0
        for gift_pid, (qid, expected) in expected_delay.items():
            reset(gift_pid)
            _store()["delay_gifts"].pop(str(gift_pid), None)
            gamedata.add_item(31011, by_id(gift_pid)["priceNum"])
            gift_result = buy(gift_pid, now=test_now)
            assert gift_result["ok"] and gift_result["delayGift"]
            assert not gift_result["got"]
            energy_before = balance(3)
            pending_before = _int(gamedata.doc().get("energy_pending"))
            ok, _why, rewards = questengine.claim(qid, test_now)
            assert ok and rewards == expected
            energy_reward = sum(n for iid, n, _param in expected if iid == 3)
            delay_energy_total += energy_reward
            assert balance(3) == energy_before + energy_reward
            assert _int(gamedata.doc().get("energy_pending")) == pending_before
            snapshot = copy.deepcopy(gamedata.doc())
            ok, why, rewards = questengine.claim(qid, test_now)
            assert not ok and why == "already" and not rewards
            assert gamedata.doc() == snapshot

        # Repair saves written by the capped implementation without creating
        # stamina: the amount moves from pending to visible exactly once.
        visible_before = balance(3)
        pending_before = _int(gamedata.doc().get("energy_pending"))
        gamedata.doc()["currency"]["energy"] = visible_before - delay_energy_total
        gamedata.doc()["energy_pending"] = pending_before + delay_energy_total
        _store().pop("delay_gift_energy_repair_v", None)
        repaired_energy = compensate_delay_gift_energy()
        assert repaired_energy["moved"] == delay_energy_total
        assert balance(3) == visible_before
        assert _int(gamedata.doc().get("energy_pending")) == pending_before
        assert not compensate_delay_gift_energy()["applied"]

        # Equipment rewards must be born with the same full shape used by
        # ordinary equipment drops.  The legacy gamedata.add_equip path made
        # every shop reward one-star and omitted the configured vice pools.
        import equip_rank
        kind, detail = grant(922552, 1)
        assert kind == "equip" and len(detail.get("uids") or []) == 1
        equip = equip_store.by_uid(detail["uids"][0])
        assert equip and equip["iStarLvl"] == \
            equip_rank.star_for(922552, equip["iItemUid"])
        assert equip.get("vMasterAttrList") and equip.get("vViceAttrList")
        print("ALL PASS: fail-closed live list; %d whitelisted products" % len(rows))
        return 0
    finally:
        shop_official.LIVE_CATALOG_PATH = old_live_path
        catalog(force=True)


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    sys.exit(_official_selftest())
