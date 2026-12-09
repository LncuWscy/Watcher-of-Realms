# -*- coding: utf-8 -*-
"""item_guard.py —— 「这个 itemId 客户端认不认」的唯一权威（阶段512）。

## 为什么要有这个模块

客户端 `ItemData:GetItemCfgById(id)` 拿不到配置时会走
`DocAgentBase._LogConfigError`，在 Flog 里刷出：

```
[Error]-获取CData_Item表格配置失败，请找策划：孙景轩，主鍵 = 3000927
  ... GameData/ItemData.lua:242 in method 'GetItemCfgById'
  ... GameData/ItemData.lua:158 in method '_RefreshItem'
```

这不是"只是日志难看"：`_RefreshItem` 是 20007 推送的落库入口
（`m_Count = item.iNum`），配置查不到 ⇒ 那个格子**没有名字没有图标**，
玩家在背包里看到的是空白条目。

## 根因：官方配置表里有客户端 Item 表**不覆盖**的 id 段

实测（2026-10-25）：

* `cfg469.tables.Item` 里 **5743 个 id，最大 9999999**，但 `3000000..3010000`
  这个十万级区间**一个都没有**（0 个）。
* 而 `TowerClimbStage.m_DailyReward`（200 层，全层同一个值）
  原文是 `'16,1;3000927,1;'` —— `16` 有（体力），`3000927` **没有**。
  另外 4 个 `3000928/3000929/3000930/3001955` 也出现在这个字段里。
* `m_FirstReward` 的 `1003004` 同样不在 Item 表（`1003003` 在）。

也就是说：**配置表自己引用了一批客户端没有的 id**。
服务端照着配置发，客户端就在日志里刷错、背包里出空白格。

## 本模块提供什么

* `known(item_id)` —— 客户端 Item 表里有没有这个 id
* `filter_pairs(pairs)` —— 过滤掉无效 id（返回值里带被丢了哪些，便于打日志）
* `item_name(item_id)` —— 名字（缺配置时给 `物品<id>`，不返回 None）

## 别再来

| 弯路 | 为什么不通 |
|---|---|
| 直接相信配置里的 itemId | 配置是**策划口径**，客户端 Item 表是**发行口径**，两边不同步 |
| 把无效 id 静默丢掉不留痕 | 下次查「为什么这层塔没给东西」又要从零取证；一定要把丢掉的 id 打出来 |
| 给无效 id 造一个 Item 行塞进客户端 | 客户端 Item 表是 muf 二进制，改了要和图集/品质/类型一起对齐，代价远大于丢掉 |

证据：阶段512；`_tools/_s512_badids.py`（配置表引用 vs 客户端表覆盖的差集）。
"""
import threading

_LOCK = threading.RLock()
_CACHE = {}


def _cached(key, build):
    with _LOCK:
        if key in _CACHE:
            return _CACHE[key]
        v = build()
        _CACHE[key] = v
        return v


def _item_ids():
    """客户端 Item 表的 id 全集（cfg469 的 Item 表，5743 行）。"""
    def build():
        import cfg469
        ui = cfg469.idx("Item")
        i_id = ui["m_ItemId"]
        out = set()
        for r in cfg469.rows("Item"):
            try:
                out.add(int(r[i_id]))
            except Exception:  # noqa: BLE001
                continue
        return out
    return _cached("item_ids", build)


def known(item_id):
    """客户端 Item 表里有没有这个 id。"""
    try:
        return int(item_id) in _item_ids()
    except Exception:  # noqa: BLE001
        return False


def filter_pairs(pairs, label=""):
    """过滤 [(itemId, num), ...]，只留客户端认识的 id。

    返回 `(kept, dropped)`：
      kept    —— 保留下来的 [(id, num)]
      dropped —— 被丢掉的 [(id, num)]（**调用方要打日志**，否则无从排查）

    `label` 只用于日志前缀，不参与判断。
    """
    kept, dropped = [], []
    for p in (pairs or []):
        try:
            iid = int(p[0])
            num = int(p[1]) if len(p) > 1 else 1
        except Exception:  # noqa: BLE001
            continue
        if num <= 0:
            continue
        (kept if known(iid) else dropped).append((iid, num))
    if dropped:
        import sys as _sys
        print("[item_guard] %s 丢掉客户端不认的 itemId：%s"
              % (label or "?", [i for i, _n in dropped]), file=_sys.stderr)
    return kept, dropped


def item_name(item_id):
    """物品名；缺配置给 `物品<id>`（绝不返回 None —— 那会让下游 format 崩）。"""
    try:
        import cfg469
        ui = cfg469.idx("Item")
        i_id, i_name = ui["m_ItemId"], ui["m_mItemName"]
        iid = int(item_id)
        for r in cfg469.rows("Item"):
            if r[i_id] == iid:
                n = r[i_name]
                return str(n) if n else ("物品%d" % iid)
    except Exception:  # noqa: BLE001
        pass
    return "物品%d" % int(item_id)


def report():
    ids = _item_ids()
    return {"item_ids": len(ids), "min": min(ids) if ids else 0,
            "max": max(ids) if ids else 0}


# ------------------------------------------------------------------ 自检
def _selftest():
    fails = []

    def ck(cond, msg):
        if not cond:
            fails.append(msg)
            print("   [!!] %s" % msg)
        return bool(cond)

    rep = report()
    print("  Item 表 id 数 =", rep["item_ids"])
    print("  id 范围       =", rep["min"], "..", rep["max"])

    ck(rep["item_ids"] == 5743, "Item 表应为 5743 个 id，实际 %s" % rep["item_ids"])

    # ①② 已知的几个真物品
    for iid in (1, 2, 3, 4, 5, 8, 16, 1003003):
        ck(known(iid), "%d 应在 Item 表里" % iid)

    # ③ 塔爬奖励里那批坏 id 必须被判无效
    for iid in (3000927, 3000928, 3000929, 3000930, 3001955, 1003004):
        ck(not known(iid), "%d 不在 Item 表（配置表引用了但客户端没有）" % iid)

    # ④ filter_pairs 要把坏的挑出来、好的留住
    kept, dropped = filter_pairs([(16, 1), (3000927, 1), (1, 500), (0, 9)],
                                 label="selftest")
    ck([i for i, _ in kept] == [16, 1],
       "kept 应为 [16, 1]，实际 %s" % [i for i, _ in kept])
    ck([i for i, _ in dropped] == [3000927, 0],
       "dropped 应为 [3000927, 0]（0 也是客户端不认的 id），实际 %s"
       % [i for i, _ in dropped])
    ck(filter_pairs([]) == ([], []), "空输入应返回两个空表")
    ck(filter_pairs(None) == ([], []), "None 输入应返回两个空表")

    # ⑤ item_name 不返回 None（下游 format 会崩）
    ck(item_name(1) == "金币" or item_name(1).startswith("金币"),
       "item_name(1) 应是金币，实际 %r" % item_name(1))
    ck(item_name(3000927).startswith("物品"),
       "无效 id 应回落「物品<id>」，实际 %r" % item_name(3000927))

    if fails:
        print("  item_guard: FAIL %d 项" % len(fails))
        return False
    print("  item_guard: ALL PASS")
    return True


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(0 if _selftest() else 1)
