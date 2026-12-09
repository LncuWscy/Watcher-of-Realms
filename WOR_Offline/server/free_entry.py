# -*- coding: utf-8 -*-
"""阶段501：**进本不收费** —— 全服唯一的「免费进关」判定层。

=================================================================
【客户诉求】
=================================================================
「把副本之类的需要付费进入的副本，全部都改成免费。只要是关卡需要付费的都改成免费。」

这句话在本服里落在**六个不同的扣费点**上，少一处玩家就会撞墙：

    ① 体力        主线/剧情/资源本/装备本 —— `Stage.m_ConsumeSp`（1~30 点）
    ② 额外入场道具 `Stage.m_ConsumeOtherItem`：14 竞技入场券（章6001）、
                  60 巅峰竞技场入场券（章6901）、81 战斗士气（章8501~8514）
    ③ 大秘境钥匙  215/216/217 地下城之钥 + 214 万能钥匙 + 每期 100 次
    ④ 公会 Boss 票 10 讨伐符文石（公会龙）/ 49 机械城钥匙（周Boss）/ 84 侵蚀之面（双子）
    ⑤ 次数/耐久    爬塔每日 3 次、远征月 200 次 + 钥匙耐久、装备本票每日限购
    ⑥ 前置解锁     `m_UnlockCondition` / `m_PreposeCopy` / `m_SweepUnlock` / 塔层顺序

=================================================================
【为什么单独一个模块，而不是在各处写 `if os.environ...`】
=================================================================
· 六个扣费点分布在 9 个文件里，各写一份开关 = 迟早有一处漏（阶段486 的
  `h_act_list` 重复定义、阶段487 的 `skill_slots` 改一半，都是这个形态）。
· 判据要能**一处关掉**：实机出问题时 `WOR_FREE_ENTRY=0` 就能整服回到收费形态，
  不用改代码、不用重新备份存档。
· **留痕**：每放行一次打一行 `[free_entry] 放行 …`。本项目最贵的教训是
  「静默 continue」——「东西没到账」查了三天才发现是某个判据静默早退
  （阶段494 无限键封顶、阶段496b `num<=0` 丢消耗事件）。放行必须看得见。

=================================================================
【开关】
=================================================================
    WOR_FREE_ENTRY=0        总闸：整服回到「按配置收费」
    WOR_FREE_ENERGY=0       只关体力免费
    WOR_FREE_TICKET=0       只关门票/钥匙免费
    WOR_FREE_LIMIT=0        只关次数/耐久免费
    WOR_FREE_UNLOCK=0       只关「前置解锁放行」（回到必须按进度解锁）
    WOR_FREE_EXTRACOST=0    只关「额外入场道具免费」（对应上面 ②）

默认保留门票、次数与解锁等免费便利，但**体力按关卡配置正常消耗**。
`WOR_FREE_ENERGY=1` 可单独重新开启体力免费。

=================================================================
【调用契约】
=================================================================
本模块**不 import 任何 server 模块**（避免循环导入），只做判定 + 打日志：

    import free_entry
    if free_entry.energy_free():          # 体力不扣
    if free_entry.ticket_free():          # 门票/钥匙不扣
    if free_entry.limit_free():           # 次数/耐久不限
    if free_entry.unlock_free():          # 前置解锁放行
    if free_entry.extra_cost_free():      # 额外入场道具不查

`zero_energy(stage_id)` / `free_ticket_reason(tag, iid, num)` /
`free_limit_reason(tag, used, limit)` / `free_unlock_reason(tag, detail)` 是给调用方的
语法糖，顺便把「放行了哪一关/哪张票」写进日志（同一 key 只打一次，
同一 tag 最多 24 行 —— 体力是按关卡打的，2353 关不能把 play.log 刷满）。

=================================================================
【改了哪些文件（每一个都必须能单独回退）】
=================================================================
    gamedata.py        stage_energy_cost          ① 体力
    equip_secret.py    is_attacking / challenge_limit / on_stage_finish  ③
    union_boss.py      fight（票） / buy_ticket（免钻）                  ④
    union_weekboss.py  周Boss（票+解锁+英雄一周一次）/ 双子（票）          ④⑤⑥
    tower_climb.py     on_stage_finish（次数 + 层序）                    ⑤⑥
    gallery_bossrush.py expedition_draw（耐久 + 月次数）                 ⑤
    equip_drop.py      exchange_ticket（免钻 + 次数不限）/ has_ticket     ③⑤
    srpg_dungeon.py    unlock_ok / prepose_ok / sweep_unlocked            ⑥
    dlc_min.py         sync_state（体力与刷新票顶满）                      ⑤

★ 各模块的 `_selftest()` 开头统一调 `paid_mode()` 钉回收费形态 ——
  它们测的是收费行为，免费形态的断言在 `_selftest_free501.py`（另一张网）。
"""
import os
import sys

TAG = "[free_entry]"

# ---------------------------------------------------------------- 开关


def _on(name, default="1"):
    """读一个布尔开关。`0`/`off`/`false`/`no` 视为关。"""
    v = os.environ.get(name, default)
    return str(v).strip().lower() not in ("0", "off", "false", "no", "")


def enabled():
    """总闸。官方规则默认关闭；仅显式设为 1 才启用便利模式。"""
    return _on("WOR_FREE_ENTRY", "0")


def energy_free():
    """① 体力免费（进战斗不扣 m_ConsumeSp）。"""
    # Stamina is a normal progressing resource by default.  The broader
    # WOR_FREE_ENTRY switch may still waive tickets, limits and unlock gates.
    return enabled() and _on("WOR_FREE_ENERGY", "0")


def ticket_free():
    """③④ 门票/钥匙免费（大秘境钥匙、公会龙票、周Boss票、双子票）。"""
    return enabled() and _on("WOR_FREE_TICKET", "1")


def limit_free():
    """⑤ 次数/耐久免费（爬塔每日次数、远征月次数与耐久、装备本票每日限购、大秘境次数）。"""
    return enabled() and _on("WOR_FREE_LIMIT", "1")


def unlock_free():
    """⑥ 前置解锁放行（副本前置关、扫荡解锁、塔层顺序）。

    ★ 默认开。用户的原话是「全部都改成免费」，而实测「点进去发现前一关没打」
      和「弹体力不足」在玩家眼里是同一件事：**进不去**。
      要回到「必须按进度解锁」：`WOR_FREE_UNLOCK=0`。
    """
    return enabled() and _on("WOR_FREE_UNLOCK", "1")


def extra_cost_free():
    """② 额外入场道具免费（14 竞技入场券 / 60 巅峰入场券 / 81 战斗士气）。

    服务端**从来没有扣过**这一列（`Stage.m_ConsumeOtherItem` 只在 muf 权威表里，
    cfg469.json 没导），真正拦人的是客户端 `GetExtraCostItem` → `GetItemNumById`。
    这个开关给客户端补丁与自检共用，让两侧口径一致。
    """
    return enabled() and _on("WOR_FREE_EXTRACOST", "1")


def gate_unlock():
    """⑦ **玩法入口的门槛放行**（阶段502，客户第 1 条反馈）。

    【和 ⑥ `unlock_free` 的区别 —— 这两个不是一回事】
        `unlock_free`  = 「进这本要不要先打通某关」（副本内部门槛，SRPG/塔层）
        `gate_unlock`  = 「**这个玩法入口本身**要不要先打到某关」
                        实例：公会战 = `UnionConfig.iUnionBattlePlayerStageLimit`
                        = 1105014（H5-14），且还要 `iUnionBattleUnionLevelLimit`
                        = 4 级公会。

    【为什么必须单独一个开关】
        客户说「公会战没有解锁，直接把它解锁了」。
        但 H5-14 在困难章节 1105 —— 从零打到那儿要连通 61 关
        （H1-1..H5-13 全通）。把玩家的 61 关**假装打过**是错的：
        那会在地图上点亮一堆他没打的关，而且他会真的去打那些关。
        正确做法是**只让入口本身不看这条门槛**，玩家进度保持真实。

        实现：客户端 `IsGVGEntranceOpen` 读
            `GetUnionInf().iLevel >= iUnionBattleUnionLevelLimit`
            `mtStageData:IsStagePass(iUnionBattlePlayerStageLimit)`
        前者本档已满足（公会 10 级 > 4 级），后者由客户端补丁放行
        （见 `_tools/free_entry_patch.py` 的 Q 段）。

    开关：`WOR_GATE_UNLOCK=0` 恢复「必须打到 H5-14」。
    """
    return enabled() and _on("WOR_GATE_UNLOCK", "1")


def gate_unlock_reason(tag, detail=""):
    """入口门槛放行时的日志；返回 True 表示调用方应跳过该门槛。"""
    if not gate_unlock():
        return False
    note("入口解锁", "%s %s" % (tag, detail), key=("gate", tag, detail))
    return True


# ---------------------------------------------------------------- 语法糖
# 日志去重：同一 (tag, key) 只打一次，避免「刷一次本刷 20 行日志」把 play.log 淹了。
# 另一个上限：**同一 tag 最多打 N 行** —— 体力免费是按关卡打的，
# 2353 关逐个打会把 play.log 撑成几千行「不扣体力」，把真正的错埋掉。
_seen = {}
_TAG_MAX = 24
_tag_count = {}


def _once(tag, key, msg):
    k = (tag, str(key))
    if k in _seen:
        return
    n = _tag_count.get(tag, 0)
    if n >= _TAG_MAX:
        return
    _seen[k] = 1
    _tag_count[tag] = n + 1
    if n + 1 == _TAG_MAX:
        msg = "%s（本类日志已达上限 %d 条，后续同类不再打印）" % (msg, _TAG_MAX)
    try:
        print("%s %s %s" % (TAG, tag, msg))
    except Exception:  # noqa: BLE001
        pass


def note(tag, msg, key=None):
    """打一行放行日志（同一 key 只打一次）。tag 用中文短语，便于 grep play.log。"""
    _once(tag, key if key is not None else msg, msg)


# ---------------------------------------------------------------- 自检前提
# 【为什么需要这两个函数】
#   阶段501 之后，各模块的 `_selftest()` 里那批「没票必须被拒」「次数用光不推进」
#   断言**天然会红** —— 它们测的是「收费形态」的行为，而现在是免费形态。
#   本项目对这件事有明确纪律（见 procedures / 阶段496b）：
#   **自检必须钉住自己的前提，不能取决于调用者的 shell 环境**。
#   所以每个 `_selftest()` 开头调 `paid_mode()` 把自己切回收费形态，
#   `finally` 里 `restore(keep)` 还原。免费形态的断言另有专项自检
#   （`_selftest_free501.py`），两边互不掩盖。
_FREE_ENVS = ("WOR_FREE_ENTRY", "WOR_FREE_ENERGY", "WOR_FREE_TICKET",
              "WOR_FREE_LIMIT", "WOR_FREE_UNLOCK", "WOR_FREE_EXTRACOST",
              "WOR_GATE_UNLOCK")


def paid_mode():
    """临时切回「按配置收费」，返回环境快照给 `restore()`。"""
    keep = {}
    for k in _FREE_ENVS:
        keep[k] = os.environ.get(k)
    os.environ["WOR_FREE_ENTRY"] = "0"
    for k in _FREE_ENVS[1:]:
        os.environ.pop(k, None)
    _seen.clear()
    return keep


def restore(keep):
    """还原 `paid_mode()` 拿到的快照。"""
    for k in _FREE_ENVS:
        v = (keep or {}).get(k)
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    _seen.clear()


def zero_energy(stage_id=0):
    """体力扣费上限 —— 免费返回 0。调用方 `if cost <= 0` 即自然走「免费」分支。"""
    if not energy_free():
        return None            # None = 「我没意见，按配置算」
    note("体力免费", "关卡 %s 不扣体力" % (stage_id,), key=("energy", stage_id))
    return 0

def free_ticket_reason(tag, item_id=0, num=0):
    """门票免费时的日志；返回 True 表示调用方应跳过扣票。"""
    if not ticket_free():
        return False
    note("门票免费", "%s 不扣 item %s ×%s" % (tag, item_id, num),
         key=("ticket", tag, item_id))
    return True


def free_limit_reason(tag, used=0, limit=0):
    """次数免费时的日志；返回 True 表示调用方应忽略上限。"""
    if not limit_free():
        return False
    note("次数免费", "%s 忽略上限（已用 %s / 上限 %s）" % (tag, used, limit),
         key=("limit", tag))
    return True


def free_unlock_reason(tag, detail=""):
    """前置解锁放行时的日志；返回 True 表示调用方应跳过解锁判定。"""
    if not unlock_free():
        return False
    note("解锁放行", "%s %s" % (tag, detail), key=("unlock", tag, detail))
    return True


# ---------------------------------------------------------------- 自检
def _selftest():
    """`python free_entry.py` —— 六个开关与三个语法糖的断言。"""
    fails = []

    def ck(cond, msg):
        if not cond:
            fails.append(msg)
            print("   FAIL %s" % msg)
        else:
            print("   ok  %s" % msg)

    keep = dict(os.environ)

    def env(**kw):
        for k in ("WOR_FREE_ENTRY", "WOR_FREE_ENERGY", "WOR_FREE_TICKET",
                  "WOR_FREE_LIMIT", "WOR_FREE_UNLOCK", "WOR_FREE_EXTRACOST"):
            os.environ.pop(k, None)
        for k, v in kw.items():
            os.environ[k] = str(v)

    print("① 默认全部按官方规则收费")
    env()
    ck(enabled() is False, "总闸默认关")
    ck(energy_free() is False, "体力默认收费")
    for name, fn in (("门票", ticket_free), ("次数", limit_free),
                     ("解锁", unlock_free), ("额外道具", extra_cost_free)):
        ck(fn() is False, "%s默认收费" % name)

    print("② 总闸关掉后全部失效")
    env(WOR_FREE_ENTRY="0")
    ck(enabled() is False, "WOR_FREE_ENTRY=0 -> 总闸关")
    for name, fn in (("体力", energy_free), ("门票", ticket_free),
                     ("次数", limit_free), ("解锁", unlock_free),
                     ("额外道具", extra_cost_free)):
        ck(fn() is False, "总闸关 -> %s也关" % name)

    print("③ 分开关只影响自己")
    env(WOR_FREE_ENTRY="1", WOR_FREE_ENERGY="0")
    ck(energy_free() is False, "WOR_FREE_ENERGY=0 -> 体力不免费")
    ck(ticket_free() is True, "……但门票仍免费")
    ck(limit_free() is True, "……且次数仍免费")
    env(WOR_FREE_ENTRY="1", WOR_FREE_TICKET="0")
    ck(ticket_free() is False, "WOR_FREE_TICKET=0 -> 门票不免费")
    ck(energy_free() is False, "……体力仍按默认收费")

    print("④ 语法糖：zero_energy 关闸时返回 None（= 按配置算）")
    env(WOR_FREE_ENTRY="1", WOR_FREE_ENERGY="1")
    ck(zero_energy(1001001) == 0, "开闸 -> 体力上限 0")
    env(WOR_FREE_ENTRY="1", WOR_FREE_ENERGY="0")
    ck(zero_energy(1001001) is None, "关闸 -> None（调用方按配置）")

    print("⑤ 语法糖：门票/次数/解锁的布尔返回值")
    env(WOR_FREE_ENTRY="1")
    ck(free_ticket_reason("公会龙", 10, 1) is True, "开闸 -> 门票跳过扣")
    ck(free_limit_reason("爬塔", 3, 3) is True, "开闸 -> 次数跳过上限")
    ck(free_unlock_reason("SRPG", "前置 101") is True, "开闸 -> 解锁放行")
    env(WOR_FREE_ENTRY="1", WOR_FREE_TICKET="0")
    ck(free_ticket_reason("公会龙", 10, 1) is False, "关闸 -> 门票照扣")

    print("⑥ 日志去重：同一 key 第二次不再打")
    env()
    _seen.clear()

    class _Cap(object):
        def __init__(self):
            self.lines = []

        def write(self, s):
            self.lines.append(s)

        def flush(self):
            pass

    cap = _Cap()
    old = sys.stdout
    sys.stdout = cap
    try:
        note("测试", "第一条", key="k1")
        note("测试", "第二条", key="k1")
        note("测试", "第三条", key="k2")
    finally:
        sys.stdout = old
    n = len([ln for ln in cap.lines if "第一条" in ln or "第三条" in ln])
    ck(n == 2, "同 key 去重、不同 key 保留（打出 %d 行）" % n)

    print("⑦ 每类日志有上限（体力按关卡打，2353 关不能刷满 play.log）")
    env()
    _seen.clear()
    _tag_count.clear()
    cap2 = _Cap()
    old = sys.stdout
    sys.stdout = cap2
    try:
        for i in range(_TAG_MAX + 40):
            note("体力免费", "关卡 %d 不扣体力" % i, key=("energy", i))
        note("门票免费", "另一类不受影响", key="t1")
    finally:
        sys.stdout = old
    n1 = len([ln for ln in cap2.lines if "体力免费" in ln])
    n2 = len([ln for ln in cap2.lines if "另一类不受影响" in ln])
    ck(n1 == _TAG_MAX, "同类日志被夹在 %d 行（实际 %d）" % (_TAG_MAX, n1))
    ck(n2 == 1, "别的 tag 不受影响（实际 %d）" % n2)

    # 还原环境
    os.environ.clear()
    os.environ.update(keep)
    _seen.clear()
    _tag_count.clear()

    print()
    if fails:
        print("SELFTEST FAIL %d 项：" % len(fails))
        for f in fails:
            print("  - %s" % f)
        return 1
    print("ALL PASS（free_entry）")
    return 0


if __name__ == "__main__":
    sys.exit(_selftest())
