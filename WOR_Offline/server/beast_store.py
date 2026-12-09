# -*- coding: utf-8 -*-
"""万神殿（DeityBeast）存档层 —— 四条属性各自的等级 + 事件领取状态。

=================================================================
【三层单向依赖】
    beast_cfg.py      配置真值（消耗/效果/事件档位）       只读
    beast_store.py    状态（每条属性到几级、领过哪些事件）   ← 本文件
    beast_handlers.py 协议（22051/22053/22055 + 首包 tag86）

=================================================================
【存档形状】—— 挂在 `gamedata.doc()["beast"]`，与 camp_skins 同一口径
    {
      "levels": {"101": 5, "102": 1, ...},   # 属性 id -> 等级（键是字符串，
                                              #   JSON 落地后整数键会变成字符串，
                                              #   所以入口统一 _norm 成 str）
      "taken":  [1001, 1002],                # 已领的**一次性**事件奖励 id（永久）
      "big_day": "2026-11-07"                # 大奖（22053）是**每日一次**，
                                              #   记的是领取当天的日期串
    }

=================================================================
【★ 大奖为什么是"每日"而不是"永久"—— 反汇编确证】
=================================================================
`bTakeEventReward` 这个字段的**唯一自动写点**是
`PlayerData#main/246 RefreshBeastStatusAtZero`：
    total >= m_Level[1](20)  ->  bTakeEventReward = 0      ← 又变成"可领"
    total <  20              ->  bTakeEventReward = 1
而它的**唯一调用点**是 `main/201`（ServerCrossZero 处理）instr 0082：
    `self:RefreshBeastStatusAtZero()`
⇒ 每个跨天（每日重置）都会把"已领"状态刷回"可领"。
  ⇒ 大奖 = **每日一次**，不是一次性。这正好对上 `m_Level` 的第一档 20 级门槛
     （"龙养到 20 级之后，每天来领一次"）。

反面对照（`main/257 CanGetEventOnceReward` + `main/258 IsGetEventOnceReward`）
用的是 `vAcquiredOnceEventReward` **数组**，那条**不参与**跨天重置
（main/246 只碰 bTakeEventReward，不碰这个数组）⇒ 逐条事件奖励才是永久的。
两套状态必须分开存，混成一个"已领"会把每日大奖变成一次性（少发 364 次/年）。

=================================================================
【为什么等级存"每条属性"而不是"巨龙总等级"】
=================================================================
客户端 `GameData/PlayerData#main/243 GetBeastAttrLevel(beastId, attrId)` 是
**线性查 vAttrList 找 iAttrId 相同的那条**，返回它的 iLevel；查不到返回 0。
`main/244 GetBeastLevel(beastId)` 才是把 vAttrList 的 iLevel **全加起来**
（反汇编 RETURN R2 之前的 ADD 在 main/244 的循环里）。

⇒ 服务端唯一真源必须是"每条属性的等级"，总等级是**派生量**。
   反过来存（只存总和）没法还原每条的等级，22052 里就要现编一个分法。

=================================================================
【上限与合法性】
=================================================================
  · 属性等级 1..`beast_cfg.max_level(attrId)`（= 80，表里行数）
  · `set_level` **允许 0**：0 表示"还没升过"，与客户端 `GetBeastAttrLevel`
    查不到时的返回值一致。首包下发时 level=0 的属性**照样要发**
    （`vAttrList` 里缺这一条与"有一条 iLevel=0"在客户端是一个意思，
      但发出来更可控 —— 面板的 `m_NowLevelText` 会显示"等级.0"）。

【开关】WOR_BEAST=0 时 `seed_levels` 返回空、写操作全部 no-op（改档不落地）。

【自检】 python beast_store.py
"""
import os
import sys
import threading

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
sys.stdout.reconfigure(encoding="utf-8")

import beast_cfg  # noqa: E402
import gamedata  # noqa: E402

_lock = threading.RLock()
KEY = "beast"


def _int(v, d=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return d


def _block(create=True):
    """存档里的 beast 块（就地可改；调用方必须持锁）。

    ★★ create=False 是**只读路径**必须用的形态 ★★
      第一版无条件 `d[KEY] = {}` —— 于是「跑一次只读体检」也会往真档里
      写一个 `beast` 键（实测发生过：真档多出
      `{"levels":{},"taken":[],"big_day":""}`）。虽然内容无害，但它违反了
      「只读脚本不写真档」这条硬纪律（阶段521 的事故就是这条线的另一端）。
      现在：读接口一律 `_block(create=False)`，拿不到就返回一个**临时空块**，
      绝不落到存档里；只有真正要写的接口才 create=True。
    """
    d = gamedata.doc()
    b = d.get(KEY)
    if not isinstance(b, dict):
        if not create:
            return {"levels": {}, "taken": [], "big_day": ""}
        b = {}
        d[KEY] = b
    if not isinstance(b.get("levels"), dict):
        b["levels"] = {}
    if not isinstance(b.get("taken"), list):
        b["taken"] = []
    if not isinstance(b.get("big_day"), str):
        # 老档可能存着 bool 的 "big"（本模块第一版的字段），迁移成日期串：
        #   True -> 记成"很久以前"（= 今天可领，因为跨天就该重置）；
        #   False/缺失 -> 空串（同样可领）。两种都等价于"没领过今天"。
        b["big_day"] = ""
        b.pop("big", None)
    return b


# ---------------------------------------------------------------- 读
def levels(beast_id=None):
    """{attrId(int): level}，已补齐 BeastBase 里列的全部属性（缺的补 0）。"""
    bid = beast_id if beast_id is not None else beast_cfg.default_beast_id()
    want = beast_cfg.attr_ids(bid)
    with _lock:
        b = _block(create=False)
        raw = b["levels"]
        out = {}
        for aid in want:
            out[aid] = _int(raw.get(str(aid)), 0)
        return out


def level_of(attr_id, beast_id=None):
    bid = beast_id if beast_id is not None else beast_cfg.default_beast_id()
    with _lock:
        return _int(_block(create=False)["levels"].get(str(int(attr_id))), 0)


def total_level(beast_id=None):
    return sum(levels(beast_id).values())


def taken_events(beast_id=None):
    with _lock:
        return sorted(_int(x) for x in _block(create=False)["taken"] if _int(x) > 0)


def _today():
    """服务端"今天"（本地时区 YYYY-MM-DD）。跨天重置的判据就用它。"""
    import time as _t
    return _t.strftime("%Y-%m-%d", _t.localtime())


def big_taken(beast_id=None):
    """今天的大奖（22053）领过没有。跨天自动变回 False（见模块头）。"""
    with _lock:
        return _block(create=False)["big_day"] == _today()


def snapshot(beast_id=None):
    """给 GM 面板 / 首包用的完整状态。"""
    bid = beast_id if beast_id is not None else beast_cfg.default_beast_id()
    lv = levels(bid)
    tot = sum(lv.values())
    return {
        "beastId": bid,
        "levels": lv,
        "totalLevel": tot,
        "maxTotalLevel": beast_cfg.max_total_level(bid),
        "taken": taken_events(bid),
        "big": big_taken(bid),
        "bigDay": _block(create=False)["big_day"],
        "unlockedEvents": beast_cfg.unlocked_event_ids(bid, tot),
        "pendingEvents": [e for e in beast_cfg.unlocked_event_ids(bid, tot)
                          if e not in taken_events(bid)],
    }


# ---------------------------------------------------------------- 写
def set_level(attr_id, level, beast_id=None):
    """直接设某属性等级（GM / 播种用）。会被钳到 [0, max]，返回落地值。"""
    if not beast_cfg.enabled():
        return 0
    aid = _int(attr_id)
    if aid <= 0:
        return 0
    mx = beast_cfg.max_level(aid)
    lv = max(0, min(_int(level), mx))
    with _lock:
        _block()["levels"][str(aid)] = lv
    return lv


def set_levels(mapping, beast_id=None):
    out = {}
    for k, v in (mapping or {}).items():
        out[_int(k)] = set_level(k, v, beast_id)
    return out


def mark_big_taken(beast_id=None):
    """记「今天的大奖领了」。跨天自动失效（见模块头）。"""
    if not beast_cfg.enabled():
        return False
    with _lock:
        _block()["big_day"] = _today()
    return True


def mark_taken(event_ids, beast_id=None):
    if not beast_cfg.enabled():
        return []
    added = []
    with _lock:
        t = _block()["taken"]
        for e in (event_ids or []):
            ei = _int(e)
            if ei > 0 and ei not in t:
                t.append(ei)
                added.append(ei)
    return added


def reset(beast_id=None):
    """清空（排障 / GM 回到初始）。"""
    if not beast_cfg.enabled():
        return False
    with _lock:
        d = gamedata.doc()
        d[KEY] = {"levels": {}, "taken": [], "big_day": ""}
    return True


def seed_levels(force=False, beast_id=None):
    """建档播种：给每条属性写 1 级（表里 lv1 是真实起点）。

    ★ 为什么是 1 而不是 0：`BeastAttrEffect` 的 lv1 行就带属性（101 lv1 =
      [[19,50]]），客户端面板 `RefreshAttributeLevel` 读到 0 时
      `main/10` pc0006 的分支是「m_AttributeLevel<=0 → 取 R1[1] 当 now」，
      即面板会把"0 级"渲染成 lv1 的数值 —— 显示与数据对不上。
      ⇒ 从 1 级开始，与客户端渲染一致。

    force=False 时只在完全没有记录时播种（老档升级过的不能被打回 1 级）。
    """
    if not beast_cfg.enabled():
        return {}
    if gamedata.initial_mode() and not force:
        return {}
    bid = beast_id if beast_id is not None else beast_cfg.default_beast_id()
    with _lock:
        b = _block()
        if b["levels"] and not force:
            return levels(bid)
        for aid in beast_cfg.attr_ids(bid):
            b["levels"][str(aid)] = 1
        return levels(bid)


def status():
    return snapshot()


# ---------------------------------------------------------------- 自检
def _selfcheck():
    import tempfile

    fails = []

    def ck(name, cond, detail=""):
        print(("PASS  " if cond else "FAIL  ") + name
              + ("" if cond else "  %s" % (detail,)))
        if not cond:
            fails.append(name)

    tmp = os.path.join(tempfile.mkdtemp(prefix="wor_beast_store_"), "s.json")
    os.environ["WOR_SAVE_PATH"] = tmp
    import state
    state.SAVE_PATH = tmp
    state.load(tmp)
    gamedata.load()
    os.environ.pop("WOR_SAVE_PATH", None)

    print("=== beast_store 自检（隔离档 %s）===" % tmp)
    print("① 空档 → levels 全 0")
    lv = levels()
    print("   %s" % (lv,))
    ck("四条属性都出现且为 0", lv == {101: 0, 102: 0, 103: 0, 104: 0}, lv)

    print("② seed_levels（播种 1 级）")
    s = seed_levels()
    print("   %s" % (s,))
    ck("播种后全 1", s == {101: 1, 102: 1, 103: 1, 104: 1}, s)
    ck("总等级 = 4", total_level() == 4, total_level())

    print("③ seed 幂等（不覆盖已有进度）")
    set_level(101, 7)
    s2 = seed_levels()
    ck("101 仍是 7", s2[101] == 7, s2)

    print("④ 钳位")
    ck("set_level(101, 999) -> 80", set_level(101, 999) == 80)
    ck("set_level(101, -5) -> 0", set_level(101, -5) == 0)
    set_level(101, 7)

    print("⑤ 总等级派生")
    set_levels({101: 20, 102: 20, 103: 20, 104: 20})
    ck("总等级 80", total_level() == 80, total_level())

    print("⑥ 事件解锁")
    snap = snapshot()
    print("   unlocked=%s" % (snap["unlockedEvents"],))
    ck("总 80 → 解锁 4 档(20/40/60/80)", len(snap["unlockedEvents"]) == 4,
       snap["unlockedEvents"])

    print("⑦ 领取记录")
    ck("mark_taken 1001", mark_taken([1001]) == [1001])
    ck("重复领取不重复记", mark_taken([1001]) == [])
    ck("taken=[1001]", taken_events() == [1001], taken_events())
    ck("big 初始 false", big_taken() is False)
    mark_big_taken()
    ck("mark_big_taken 后 true", big_taken() is True)
    # 跨天重置：把日期串改成昨天，应立刻变回"可领"
    with _lock:
        _block()["big_day"] = "2000-01-01"
    ck("跨天后自动变回可领", big_taken() is False, _block()["big_day"])

    print("⑧ reset")
    reset()
    ck("reset 后 levels 全 0", levels() == {101: 0, 102: 0, 103: 0, 104: 0}, levels())
    ck("reset 后 taken 空", taken_events() == [], taken_events())

    print("\n%s（%d 项失败）" % ("ALL PASS" if not fails else "FAIL %s" % fails, len(fails)))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(_selfcheck())
