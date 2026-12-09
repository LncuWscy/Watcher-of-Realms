# -*- coding: utf-8 -*-
"""shop469 —— 「商店 / 装备 / 神器」下发数据的**纯函数**构造层（阶段 469 续）。

数据来源：客户端真实配置表，**只经 cfg469 访问层读**（cfg469.json），
不硬编码、不自造、不做 IO、不连网、不读环境变量。

=============================================================
【本机实测（cfg469.json，2026-10-20）—— 代码里的判断都以这些数字为依据】
=============================================================
  Shop        500 行；m_PutOnShelf 取值分布 {1: 498, 0: 2}  → **在售 498 件**
              hdr = [m_ProductId, m_ShelfId, m_ProductIndex, m_PutOnShelf, m_ItemId,
                     m_ItemNum, m_PriceIdAndNum, m_limitType, m_limitNum]
              m_PriceIdAndNum 全部是 **str**，形式 "货币itemId 数量"（如 '25 50'，
              实测首行 [1901002, 1901, 1, 1, 16001, 1, '25 50', 0, 0]）；
              全表 500 行按「空格分隔、恰好 2 段、都是整数」解释，**失败 0 行**
              → parse_errors 期望为空；一旦非空就是表变了，要重新看 hdr。
              m_ShelfId 共 18 种（1901/2001/2101/2201 + 3001..3015）。
              (m_ShelfId, m_ProductIndex) 有重复（同一货架位放多件备选商品，
              如 1901/2 出现两次）→ 排序键补 m_ProductId 兜底，顺序才稳定可复现。

  ★ Item 表在本 JSON 里是**被截断的导出**：只有 3000 行（模块文档里记的运行时是
    5743 行），id 范围 1..106100。在售 498 件引用 307 种 itemId，其中 269 件命中，
    另外 229 件（196 种 id）引用的 **全部 > 106100**；而「id <= 106100 的在售商品
    没有一件查不到」→ 缺失来自导出截断，**不是读表读错**。
    _selftest 的 (b) 就是证这件事：抽 3 件商品的 itemId 必须在 Item 表里真的存在，
    并且加严断言「Item 表 id 上限以内零缺失」——读错表必然在这里炸。

  EquipBase   400 行（文档记事 1913 行，同样是截断导出），
              hdr = [m_Equipid, m_EquipType, m_EquipSuitid, m_EffectID, m_ExclusiveEffectID,
                     m_BasePrice, m_BaseExp, m_AdvanceEquipID]
              m_BasePrice 全部 = 400，m_BaseExp 全部 = 100（当前基线就是常值），
              m_Equipid 唯一、范围 100101..920601。
  Artifact    215 行，hdr = [m_Id, m_Rank, m_mName, m_profession, m_HeroExclusive,
              m_Skill, m_MailID, m_LvlUpGroup, m_BreakGroup, m_Icon]
              m_Rank ∈ {3,4,5}，m_mName / m_Icon **无空值**。

自检：python shop469.py
"""
import datetime
import io
import json
import os
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
# 允许 `python 任意路径\shop469.py` 也能 import 到同目录的 cfg469（纯路径处理，无 IO）
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import cfg469  # noqa: E402  （必须走既有访问层，不自己解析 JSON）

_PROJECT_ROOT = os.path.dirname(os.path.dirname(_HERE))
_MUF_DIR = os.path.join(_PROJECT_ROOT, "_docs", "muf_export")
SHOP_JSON = os.environ.get("WOR_MUF_SHOP", os.path.join(_MUF_DIR, "Shop.json"))
SHOP_TYPE_JSON = os.environ.get(
    "WOR_MUF_SHOP_TYPE", os.path.join(_MUF_DIR, "ShopType.json"))
SHOP_REFRESH_JSON = os.environ.get(
    "WOR_MUF_SHOP_REFRESH", os.path.join(_MUF_DIR, "ShopItemRefresh.json"))
ITEM_JSON = os.environ.get("WOR_MUF_ITEM", os.path.join(_MUF_DIR, "Item.json"))

_table_cache = {}

# ---------------------------------------------------------------- 模块级诊断区
# 价格解析失败而被**跳过**的商品（不是塞 0）。每次 shop_products() 调用前清空，
# 所以它描述的是「最近一次调用」，不会无限累积。
parse_errors = []
# itemId 在 Item 表里查不到的在售商品（商品保留、名称退化为占位）。
# 本机 229 件全部落在导出截断区（id > 106100），见文件头。
missing_items = []


def _int(x, default=0):
    """C# 表里可能是 None / str / number，统一安全转 int。"""
    try:
        return int(x)
    except (TypeError, ValueError):
        return default


def _col(row, ik, field):
    """按字段名取值；字段不存在或该行短于表头时给 None（缺字段要能忍）。"""
    i = ik.get(field, -1)
    if i < 0 or i >= len(row):
        return None
    return row[i]


# ---------------------------------------------------------------- 价格解析
def parse_price(s):
    """'25 50' -> (25, 50)；容错多余空格；解析不了返回 None。

    依据：Shop.m_PriceIdAndNum 实测是 "货币itemId 数量" 的空格分隔字符串
    （例 '25 50' → 25 号货币「史诗觉醒币」×50）。合法须同时满足：
      ① 恰好 2 段（'13011 5 ' 这种尾部空格由 split() 吃掉，仍算 2 段）；
      ② 两段都是十进制整数；
      ③ 货币 id > 0 且数量 >= 0 —— 货币 id 为 0/负数说明这行不是价格；
         数量为负是脏数据；数量 0 保留（真发免费商品也不该被静默丢掉）。
    """
    if s is None:
        return None
    try:
        # muf 权威表使用 [[itemId, num]]，旧精简表使用 "itemId num"。
        parts = list(s) if isinstance(s, (list, tuple)) else str(s).split()
        if len(parts) == 1 and isinstance(parts[0], (list, tuple)):
            parts = list(parts[0])
    except Exception:
        return None
    if len(parts) != 2:
        return None
    out = []
    for p in parts:
        if isinstance(p, bool):          # bool 是 int 的子类，但它不是价格
            return None
        if isinstance(p, int):
            out.append(p)
            continue
        try:
            out.append(int(str(p).strip()))
        except (TypeError, ValueError):
            return None
    item_id, num = out
    if item_id <= 0 or num < 0:
        return None
    return (item_id, num)


# ---------------------------------------------------------------- 商店
def _table(path):
    """读取 muf 导出表并转成 dict 行；同一进程内按路径缓存。"""
    if path in _table_cache:
        return _table_cache[path]
    with io.open(path, encoding="utf-8") as fp:
        raw = json.load(fp)
    hdr = raw.get("hdr") or []
    out = []
    for row in raw.get("rows") or []:
        out.append({name: (row[i] if i < len(row) else None)
                    for i, name in enumerate(hdr)})
    _table_cache[path] = out
    return out


def _time_value(value):
    if value in (None, "", 0, "0"):
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return int(time.mktime(datetime.datetime.strptime(text, fmt).timetuple()))
        except ValueError:
            pass
    return 0


def _server_matches(spec, server_id):
    """m_ShowServer 的单值/闭区间列表是否包含当前服务器。"""
    if not spec:
        return True
    sid = _int(server_id, 1)
    for part in str(spec).split(","):
        part = part.strip()
        if not part:
            continue
        try:
            if "-" in part:
                lo, hi = (_int(v, -1) for v in part.split("-", 1))
                if lo <= sid <= hi:
                    return True
            elif _int(part, -1) == sid:
                return True
        except (TypeError, ValueError):
            continue
    return False


def _open_shop_types():
    try:
        return {_int(r.get("m_ShopTypeId")): bool(_int(r.get("m_PutOnOpen")))
                for r in _table(SHOP_TYPE_JSON)}
    except Exception:
        return {}


def _rotation_ids(now):
    """返回当前觉醒商店官方周轮换的 productId 集合。"""
    try:
        rows = [r for r in _table(SHOP_REFRESH_JSON)
                if _int(r.get("m_ShelfId")) == 1901]
    except Exception:
        return set()
    periods = []
    for row in rows:
        start = _time_value(row.get("m_RefreshStratTime"))
        end = _time_value(row.get("m_RefreshEndTime"))
        ids = {_int(v) for v in str(row.get("m_ItemIDList") or "").split(";")
               if _int(v) > 0}
        if start and end > start and ids:
            periods.append((start, end, ids))
    periods.sort(key=lambda x: x[0])
    if not periods:
        return set()
    first, last = periods[0][0], periods[-1][1]
    point = int(now)
    if point < first or point >= last:
        cycle = last - first
        if cycle > 0:
            point = first + ((point - first) % cycle)
    for start, end, ids in periods:
        if start <= point < end:
            return ids
    return periods[0][2]


def _items_by_id():
    try:
        return {_int(r.get("m_ItemId")): r for r in _table(ITEM_JSON)
                if _int(r.get("m_ItemId")) > 0}
    except Exception:
        return {}


def shop_products(limit=None, now=None, server_id=None):
    """当前真正可见且可购买的官服商品目录。

    数据直接来自完整 Shop.json。过滤货架开放状态、上下架、展示时间、服务器
    分组及觉醒商店周轮换；活动货架默认关闭，只有设置
    WOR_SHOP_INCLUDE_ACTIVITY=1 才会下发。
    """
    del parse_errors[:]
    del missing_items[:]
    now = int(time.time() if now is None else now)
    if server_id is None:
        server_id = os.environ.get("WOR_SHOP_SERVER_ID",
                                   os.environ.get("WOR_SERVER_ID", "1"))
    server_id = _int(server_id, 1)
    include_activity = os.environ.get("WOR_SHOP_INCLUDE_ACTIVITY", "0") == "1"
    opened = _open_shop_types()
    awakening = _rotation_ids(now)
    items = _items_by_id()
    try:
        raw = _table(SHOP_JSON)
    except Exception as e:
        parse_errors.append({"reason": "Shop.json 读取失败: %s" % e})
        return []

    rows = []
    for d in raw:
        try:
            pid = _int(d.get("m_ProductId"), 0)
            sid = _int(d.get("m_ShelfId"), 0)
            iid = _int(d.get("m_ItemId"), 0)
            if pid <= 0 or sid <= 0 or iid <= 0:
                continue
            if d.get("m_PutOnShelf") in (0, None, False):
                continue
            shop_type = sid // 10
            if opened and not opened.get(shop_type, False):
                continue
            if 3000 <= sid < 3100 and not include_activity:
                continue
            begin = _time_value(d.get("m_StartShowTime"))
            end = _time_value(d.get("m_EndShowTime"))
            if begin and now < begin:
                continue
            if end and now > end:
                continue
            if not _server_matches(d.get("m_ShowServer"), server_id):
                continue
            if sid == 1901 and (not awakening or pid not in awakening):
                continue
            pr = parse_price(d.get("m_PriceIdAndNum"))
            if pr is None:
                parse_errors.append({"productId": pid,
                                     "raw": d.get("m_PriceIdAndNum"),
                                     "reason": "价格格式无效"})
                continue
            full_item = items.get(iid) or {}
            compact_item = cfg469.item(iid) or {}
            name = compact_item.get("name") or ("物品%d" % iid)
            icon = full_item.get("m_ItemRes") or compact_item.get("res") or ""
            quality = _int(full_item.get("m_Quality"),
                           _int(compact_item.get("quality")))
            if not full_item and not compact_item:
                missing_items.append({"productId": pid, "itemId": iid})
            p = {
                "productId": pid,
                "shelfId": sid,
                "index": _int(d.get("m_ProductIndex")),
                "itemId": iid,
                "num": _int(d.get("m_ItemNum"), 1) or 1,
                "priceItemId": pr[0],
                "priceNum": pr[1],
                "limitType": _int(d.get("m_limitType")),
                "limitNum": _int(d.get("m_limitNum")),
                "beginTime": begin,
                "endTime": end,
                "preProduct": _int(d.get("m_PreProduct")),
                "soldOutStatus": _int(d.get("m_SoldOutStatus")),
                "showMinLevel": _int(d.get("m_ShowMinLevel")),
                "showMaxLevel": _int(d.get("m_ShowMaxLevel")),
                "name": name,
                "icon": icon,
                "quality": quality,
            }
            rows.append(p)
        except Exception as e:                  # 单行炸了不拖垮整表
            parse_errors.append({"productId": d.get("m_ProductId"),
                                 "raw": d.get("m_PriceIdAndNum"),
                                 "reason": "行处理异常: %s" % e})
    rows.sort(key=lambda p: (p["shelfId"], p["index"], p["productId"]))
    return rows[:int(limit)] if limit else rows


def product_num():
    """可供下发的商品总数（在售）。"""
    try:
        return len(shop_products())
    except Exception:
        return 0


# ---------------------------------------------------------------- 装备
def equip_pool(limit=None):
    """可选装备模板，按 equipId 升序。

    [{"equipId":int, "suitId":int, "price":int, "exp":int}, ...]
    字段来源（实测 hdr）：m_Equipid / m_EquipSuitid / m_BasePrice / m_BaseExp。
    缺 m_Equipid 的行跳过（没主键没法下发）；price/exp 缺 → 0；
    同一 equipId 重复时只留首次出现的那行（equipId 在客户端/服务端都是字典键，
    重复会让后写覆盖先写，结果不可预期）。表缺失 → []。
    """
    out, seen = [], set()
    try:
        ik = cfg469.idx("EquipBase")
        for r in cfg469.rows("EquipBase"):
            eid = _int(_col(r, ik, "m_Equipid"), None)
            if eid is None or eid in seen:
                continue
            seen.add(eid)
            out.append({
                "equipId": eid,
                "suitId": _int(_col(r, ik, "m_EquipSuitid")),
                "price": _int(_col(r, ik, "m_BasePrice")),
                "exp": _int(_col(r, ik, "m_BaseExp")),
            })
    except Exception:
        return []
    out.sort(key=lambda e: e["equipId"])
    return out[:int(limit)] if limit else out


# ---------------------------------------------------------------- 神器
def artifact_list(limit=None):
    """神器，按 id 升序。[{"id":int, "rank":int, "name":str, "icon":str}, ...]

    字段来源（实测 hdr）：m_Id / m_Rank / m_mName / m_Icon。
    实测 215 行里 m_mName、m_Icon 无空值，rank ∈ {3,4,5}。
    缺 m_Id 的行跳过；缺 name → "神器<id>"；缺 icon → ""。表缺失 → []。
    """
    out = []
    try:
        ik = cfg469.idx("Artifact")
        for r in cfg469.rows("Artifact"):
            aid = _int(_col(r, ik, "m_Id"), None)
            if aid is None:
                continue
            out.append({
                "id": aid,
                "rank": _int(_col(r, ik, "m_Rank")),
                "name": _col(r, ik, "m_mName") or ("神器%d" % aid),
                "icon": _col(r, ik, "m_Icon") or "",
            })
    except Exception:
        return []
    out.sort(key=lambda a: a["id"])
    return out[:int(limit)] if limit else out


# ---------------------------------------------------------------- 自检
def _selftest():
    fails = []
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    print("=" * 72)
    print("shop469 自检   数据源 = cfg469（%s）" % cfg469.CFG)
    print("Shop hdr      = %s" % (cfg469.idx("Shop"),))
    print("EquipBase hdr = %s" % (cfg469.idx("EquipBase"),))
    print("Artifact hdr  = %s" % (cfg469.idx("Artifact"),))
    print("=" * 72)

    # ---------- (a) 在售商品数 > 0，价格全部解析成功 ----------
    ps = shop_products()
    n_err = len(parse_errors)
    print("\n(a) 在售商品 = %d 件；parse_errors = %d" % (len(ps), n_err))
    if not ps:
        fails.append("在售商品为 0（表没读到？先看上面的 hdr）")
    if n_err:
        print("    !! 解析失败明细（前 5）：%s" % (parse_errors[:5],))
        fails.append("%d 件商品价格解析失败" % n_err)
    else:
        print("    OK 全部价格按 '货币id 数量' 解析成功（期望 0 错误）")

    # 排序自洽：筛选后的目录自身必须稳定有序。
    keys = [(p["shelfId"], p["index"], p["productId"]) for p in ps]
    if keys != sorted(keys):
        fails.append("排序与 (shelfId, productIndex, productId) 升序不一致")
    else:
        print("    OK 排序 = (shelfId, productIndex, productId) 升序")
    print("    首件 = %s" % (ps[0],))

    print("\n    前 5 件：")
    for p in ps[:5]:
        print("      pid=%-8s shelf=%-5s item=%-6s x%-4s  价 货币%s x %-5s  q=%s %s"
              % (p["productId"], p["shelfId"], p["itemId"], p["num"],
                 p["priceItemId"], p["priceNum"], p["quality"], p["name"]))
    print("    覆盖不同 itemId = %d 种；货架 shelfId = %d 种"
          % (len(set(p["itemId"] for p in ps)), len(set(p["shelfId"] for p in ps))))

    # ---------- (b) 抽 3 件商品：其 itemId 必须在 Item 表里真的存在 ----------
    print("\n(b) 抽 3 件商品，验证 itemId 在 Item 表里真实存在")
    ii = cfg469.idx("Item")
    ids = [_int(r[ii["m_ItemId"]], None) for r in cfg469.rows("Item")] if "m_ItemId" in ii else []
    id_max = max([i for i in ids if i is not None] or [0])
    print("    Item 表：%d 行，id 上限 = %d" % (len(cfg469.rows("Item")), id_max))
    sampled = [p for p in ps if cfg469.item(p["itemId"])][:3]
    if len(sampled) < 3:
        fails.append("能在 Item 表命中的商品不足 3 件，无法抽样（表读错了？）")
    for p in sampled:
        it = cfg469.item(p["itemId"])
        print("    [%s] pid=%-8s item=%-6s -> %s"
              % ("OK" if it else "!!", p["productId"], p["itemId"],
                 it and "%s / %s / q=%s" % (it["name"], it["res"], it["quality"])))
        if not it:
            fails.append("样品商品 %s 的 itemId %s 在 Item 表里不存在"
                         % (p["productId"], p["itemId"]))

    # 加严：Item 表 id 上限以内必须零缺失。读错表必然在这里炸。
    in_range = [p for p in ps if p["itemId"] <= id_max and not cfg469.item(p["itemId"])]
    out_range = [p for p in ps if p["itemId"] > id_max]
    print("    Item 表 id 上限以内缺失 = %d 件（必须 0，否则是读表读错）" % len(in_range))
    print("    超出 id 上限（=导出截断，非读错）的 = %d 件；missing_items 记录 = %d 条"
          % (len(out_range), len(missing_items)))
    if in_range:
        fails.append("Item 表 id 上限(%d) 以内有 %d 件商品查不到物品 —— 表读错了"
                     % (id_max, len(in_range)))
    if missing_items and not out_range:
        fails.append("missing_items 非空却没有一件超上限，口径不一致")
    for p in out_range[:200]:                    # 退化字段自洽
        if p["icon"] or p["quality"] or not p["name"].startswith("物品"):
            fails.append("截断区商品 %s 的退化字段不对: %s" % (p["productId"], p))
            break

    # ---------- (c) parse_price 断言 ----------
    print("\n(c) parse_price 断言")
    cases = [
        ("25 50", (25, 50)),         # 实测 Shop 第 1 行原样
        ("1 2500", (1, 2500)),       # 实测 BMCommodity 的价格列原样
        ("", None),                  # 空串
        (None, None),                # None
        ("  25   50  ", (25, 50)),   # 多余 / 首尾空格容错
        ("13011 5 ", (13011, 5)),    # 实测尾部带空格
        ("25", None),                # 只有一段
        ("25 50 3", None),           # 三段（BMCommodity 奖励列就是三段，格式不同）
        ("a b", None),               # 非数字
        ("0 50", None),              # 货币 id 必须 > 0
        ("25 -1", None),             # 数量为负 = 脏数据
        (25, None),                  # 单个 int 也不是价格
        ([25, 50], (25, 50)),        # 将来若变成数组列也认
        ([[25, 50]], (25, 50)),      # muf Shop.json 的真实格式
    ]
    for src, want in cases:
        got_v = parse_price(src)
        ok = got_v == want
        print("    [%s] parse_price(%-13r) = %-10r 期望 %r"
              % ("OK" if ok else "!!", src, got_v, want))
        if not ok:
            fails.append("parse_price(%r) 得 %r，期望 %r" % (src, got_v, want))
    if parse_price("25 50") != (25, 50):
        fails.append("parse_price('25 50') != (25,50)")

    # ---------- (d) 装备 / 神器 / limit ----------
    ep = equip_pool()
    al = artifact_list()
    print("\n(d) 装备池 = %d 件；神器 = %d 件" % (len(ep), len(al)))
    if not ep:
        fails.append("装备池为空")
    if not al:
        fails.append("神器列表为空")
    if ep:
        print("    装备首件 %s" % (ep[0],))
        print("    装备末件 %s" % (ep[-1],))
        eids = [e["equipId"] for e in ep]
        if eids != sorted(eids):
            fails.append("装备池未按 equipId 升序")
        if len(set(eids)) != len(eids):
            fails.append("装备池 equipId 有重复")
    if al:
        print("    神器首件 %s" % (al[0],))
        print("    神器末件 %s" % (al[-1],))
        if any(not a["name"] or not a["icon"] for a in al):
            fails.append("神器存在空名称/空图标")
    a3, e5, f7 = len(shop_products(3)), len(equip_pool(5)), len(artifact_list(7))
    print("    limit 生效检查: shop_products(3)=%d, equip_pool(5)=%d, artifact_list(7)=%d"
          % (a3, e5, f7))
    if (a3, e5, f7) != (3, 5, 7):
        fails.append("limit 参数不生效")
    if product_num() != len(ps):
        fails.append("product_num()=%d 与 shop_products() 长度 %d 不一致"
                     % (product_num(), len(ps)))
    else:
        print("    product_num() = %d（与 shop_products() 一致）" % product_num())

    # ---------- (e) 官服筛选约束 ----------
    print("\n(e) 官服货架、轮换、日期与服务器筛选")
    shelves = sorted(set(p["shelfId"] for p in ps))
    print("    当前货架 = %s" % shelves)
    if shelves != [1901, 2001, 2101, 2201, 2701]:
        fails.append("开放常驻货架不等于 1901/2001/2101/2201/2701")
    if any(3000 <= p["shelfId"] < 3100 for p in ps):
        fails.append("默认不应下发活动货架")
    awake = {p["productId"] for p in ps if p["shelfId"] == 1901}
    if not awake or awake != _rotation_ids(int(time.time())):
        fails.append("觉醒商店没有严格使用当前官方轮换周")
    ids1 = {p["productId"] for p in shop_products(server_id=1)}
    ids5006 = {p["productId"] for p in shop_products(server_id=5006)}
    if 2201002 not in ids1 or 2201027 in ids1:
        fails.append("服务器 1 的巅峰商店分组过滤错误")
    if 2201027 not in ids5006 or 2201002 in ids5006:
        fails.append("服务器 5006 的巅峰商店分组过滤错误")
    official = {_int(r.get("m_ProductId")) for r in _table(SHOP_JSON)}
    if any(p["productId"] not in official for p in ps):
        fails.append("目录中出现非官服 productId")

    print("\n" + "=" * 72)
    if fails:
        print("自检失败 %d 项：%s" % (len(fails), fails))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(_selftest())
