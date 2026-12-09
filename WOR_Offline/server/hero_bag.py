# -*- coding: utf-8 -*-
"""英雄仓库容量与扩充（阶段 402；阶段 511 重构）。

【问题史】
402：UI 显示「英雄 3/0」，点「扩充」无效。
     根因是 `Cmd_Hero_GetList_SC`(10402) 的 tag2 `iHeroListLimit` 没下发。
511：容量默认 200，而配置里可拥有英雄 312+（图鉴口径 313），
     200 装不下 ⇒ 仓库满、新英雄进不来。用户要求扩到 500。

【★ 阶段 511 的两条真 bug ★】

  ① **本模块 import 就崩**：
     阶段506 的批量路径修复脚本把 `sys.path.insert(0, _SRV506)` 插到了
     文件**中间**（第 33 行），而 `_SRV506` 直到第 45 行才定义 ⇒
     `NameError: name '_SRV506' is not defined`。
     后果链：`handlers.h_hero_enlarge` 里 `import hero_bag` 抛错
     → `dispatch` 捕获 → 返回 None → 客户端点「扩充」拿到空应答，
     **扩容从来没成功过一次**。这也是「仓库卡在 200」的直接原因。

  ② **容量存在两本账**：
     本模块原来自己有 `_capacity = {"value": 200}`（进程内），
     而 `h_hero_list` 读的是 `gamedata.doc()["currency"]["hero_bag"]`，
     `h_hero_enlarge` 写的也是后者。两边**从未同步** ⇒
     扩完当次看着变了，重启后又回 200。

【现在的口径（单一真源）】
    容量真源 = 存档 `state.hero_bag.capacity`（经 `state.hero_bag_capacity()`）。
    本模块只负责：协议编码 + 上下限钳制，**不再自己存一份**。

【扩充协议（游戏内实测导出）】
    10489 Cmd_Hero_EnlargeBag_CS   { iGridNum: tag0 }
    10490 Cmd_Hero_EnlargeBag_SC   { iHeroBagCapacity: tag0 }
    20174 Cmd_Push_BeastAddHeroBagCapacity { iHeroBagCapacity: tag0 }

    客户端 `HeroDataEx_CharactorMain` proto#24（10490 的 handler）：
        m_CharactorHeroListLimit = msg.iHeroBagCapacity
        EventCenter:Broadcast(EventDefine.Charactor_BuyHeroBagSuccess)
    所以 10490 必须带**新容量**，否则 UI 不刷新。

【默认值与上限的真值】
    客户端 `GetDefaultHeroBagNum()` 读 `CData_CommonConfig.InitialHeroBagNum`
    = **200**（配置真值）；`GetMaxHeroBagNum()` 读 `iMaxHeroListNum` = **700**。
    我们的默认值取 500（用户要求，且 200 装不下 312 个英雄），
    上限取 700（= 客户端自己认为的满仓线，超过它客户端会显示「已满」）。
    两个都可用环境变量覆盖：WOR_HERO_BAG_CAPACITY / WOR_HERO_BAG_MAX。
"""
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

sys.stdout.reconfigure(encoding="utf-8")

import state                                  # noqa: E402  容量唯一真源
from sdp import w_sbeg, w_send, w_pos         # noqa: E402

OUT_SBEG = 0
OUT_SEND = 0

# 默认 500（用户要求）；上限 700 = 客户端 `iMaxHeroListNum` 真值。
DEFAULT_CAPACITY = int(os.environ.get("WOR_HERO_BAG_CAPACITY", "500"))
MAX_CAPACITY = int(os.environ.get("WOR_HERO_BAG_MAX", "700"))


def get_capacity():
    """当前容量（存档真源；老档缺键时回落 DEFAULT_CAPACITY）。"""
    import pantheon
    return state.hero_bag_capacity(DEFAULT_CAPACITY) + pantheon.bag_bonus()


def set_capacity(v):
    """直接设成 v（钳到 [0, MAX_CAPACITY]），返回生效值。"""
    import pantheon
    bonus = pantheon.bag_bonus()
    n = max(0, min(int(v) - bonus, MAX_CAPACITY))
    state.set_hero_bag_capacity(n)
    return n + bonus


def enlarge(grid_num):
    """扩充：加上 grid_num，返回 (新容量, 旧容量)。"""
    n = int(grid_num or 0)
    if n <= 0:
        n = 10          # 客户端没带数量时给个合理的默认增量
    cur = get_capacity()
    new = set_capacity(cur + n)
    return new, cur


def build_enlarge_sc(new_capacity):
    """Cmd_Hero_EnlargeBag_SC(10490)：{ iHeroBagCapacity }"""
    return w_sbeg(OUT_SBEG) + w_pos(0, int(new_capacity)) + w_send(OUT_SEND)


def build_push_capacity(new_capacity):
    """Cmd_Push_BeastAddHeroBagCapacity(20174)：{ iHeroBagCapacity }"""
    return w_sbeg(OUT_SBEG) + w_pos(0, int(new_capacity)) + w_send(OUT_SEND)


if __name__ == "__main__":
    import tempfile

    keep = state.SAVE_PATH
    state.SAVE_PATH = os.path.join(tempfile.mkdtemp(prefix="wor_bag_"), "s.json")
    try:
        print("① 默认容量 = %d（要求 500）" % get_capacity())
        assert get_capacity() == DEFAULT_CAPACITY == 500, get_capacity()

        b = build_enlarge_sc(500)
        print("② 10490 字节 =", b.hex(" "))
        # 外层 SBeg(0)/SEnd(0) + tag0 的 POS 字段，中间是 varint 编码的 500
        assert b[0] == 0x70 and b[-1] == 0x80, b.hex(" ")
        assert b[1] == 0x00, b.hex(" ")      # tag0
        assert build_enlarge_sc(700) == build_enlarge_sc(700)

        new, old = enlarge(50)
        print("③ 扩充 50: %d -> %d" % (old, new))
        assert (old, new) == (500, 550), (old, new)

        print("④ 落盘后重读 = %d（旧版这里会掉回 200）" % state.hero_bag_capacity())
        state.save()
        state.load()
        assert state.hero_bag_capacity() == 550, state.hero_bag_capacity()

        print("⑤ 钳制上限 = %d" % MAX_CAPACITY)
        hit, _ = enlarge(99999)
        assert hit == MAX_CAPACITY, hit
        assert set_capacity(-5) == 0

        print("⑥ 20174 字节 =", build_push_capacity(550).hex(" "))
        print("ALL PASS")
    finally:
        state.SAVE_PATH = keep
