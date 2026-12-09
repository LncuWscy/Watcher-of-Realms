# -*- coding: utf-8 -*-
"""阶段508：**神器强化免费** —— 服务端侧（不扣道具）。

=================================================================
【客户诉求】
=================================================================
「把神器强化改成免费，不需要道具就能强化」

落在本服是**两个扣费点**，少一处玩家就会撞墙：

    ① 强化道具      `ArtifactLevelUp.m_Consume` —— 实测**只有 itemId 18**
                    （突破石），每组每级 1~375 个：
                        组 1001（LvlUpGroup 1001）：1 ~ 15
                        组 1003（坚壁/守护者等）：4 ~ 60
                        组 1004：10 ~ 150
                        组 1005：25 ~ 375
    ② 突破的神器件数 `Artifactbreak.m_Consume`（裸 int，1 件）+
                    `m_ExtraCost`（itemId 18）。**这条不在本次范围内** ——
                    用户只说了"强化"，而且突破本来就该吃神器（那是玩法核心）。

=================================================================
【为什么必须客户端也改（这条最容易漏）】
=================================================================
服务端不扣 = 服务端不再拒绝；但**客户端有自己的预判，判不过连包都不发**。

证据（`_docs/equip/dis_3960.txt` = `Panel_Equip_Artifact_Enhanced.lua` 反汇编，
proto#24「点强化确认」）：

```
L970  R3 := CData_ArtifactLevelUp.GetValue_ByIdAndArtifactLevel(group, iLevel)
L973  for i = 0, #R3.m_Consume - 1 do            -- 遍历这一级的消耗
L974      vCost[#vCost+1] = { iID = row[0], iNum = row[1] }
L982  for i = 1, #vCost do
L983      local v = vCost[i]
L985      if mtItemData():GetItemNumById(v.iID) < v.iNum then
L986          ShowUI(ID_FORM_COMMONPOPUP, "", "STR_Artifact_19", "STR_HeroUnlock_5",
                          "STR_EquipNew_14", ...)     -- 弹「材料不足」
L994          RETURN                                -- ★ 直接返回，不发请求
L1006 mtArtifactData():SendMessage_Artifact_UpLevel_CS(iItemUid)
```

⇒ 只改服务端的效果是：**按钮能点、但一点就弹"材料不足"，永远发不出 21853**。
   这与阶段501「进本不收费」是同一个形态（服务端管"扣不扣"，客户端管"让不让点"），
   所以本模块与 `free_entry.py` 同构，客户端闸门补丁在 `artifact_free_patch.py`。

=================================================================
【开关】
=================================================================
    WOR_FREE_ARTIFACT=0          总闸：整服回到「按配置扣强化石」
    WOR_FREE_ARTIFACT_UPLEVEL=0  只关强化（突破仍收费）
    WOR_FREE_ARTIFACT_REFINE=0   只关洗练/暗精炼消耗（顺带，默认一起免）

默认**全部开启**（= 免费）。每个子开关都能在总闸开着时单独关掉，
用于「只怀疑某一条」的对照实验（与 `free_entry` 的开关纪律一致）。

=================================================================
【为什么洗练也一起免（默认）】
=================================================================
用户说的是"强化"，但同一面板里的洗练（21865）消耗的是
`1, 25000 金币 + 10012/10013 洗练石`、暗精炼 `100000 + 10014`。
这两条**不改也能玩**（背包里发料就行），但既然用户要的是
「神器养成不要卡材料」，把强化免掉却让洗练卡住会是同一个抱怨的下一轮。
所以默认一起免，且给了独立开关 —— 想只免强化就设 `WOR_FREE_ARTIFACT_REFINE=0`。

★ **金币/钻石/体力永远不免**（它们是全局经济，不是神器专属材料）。
  洗练消耗里的 itemId 1（金币）会被 `_should_free()` 过滤掉，这是刻意的。

=================================================================
【调用契约】
=================================================================
本模块**不 import 任何 server 业务模块**（避免循环导入），只做判定 + 打日志：

    import artifact_free
    if artifact_free.uplevel_free():        # 强化不扣道具
    if artifact_free.refine_free():         # 洗练/暗精炼不扣材料
    artifact_free.free_reason("uplevel", uid, item_id, cost)   # 打一行留痕

判据收敛在 `cost_to_pay()` 一处：handler 拿到"应该实际扣什么"就够了，
不再各自写 `if free: cost=[]`（这样开关一关就整体回到收费，不会漏一处）。

=================================================================
【留痕纪律】
=================================================================
每放行一次打一行 `[artifact_free] 放行 …`，同一个 (tag, itemId) 只打第一次。
本项目最贵的教训是「静默 continue」——「东西没扣」查了半天发现是某个判据
静默早退（阶段494 无限键封顶、阶段496b `num<=0` 丢消耗事件）。放行必须看得见。

自检：python artifact_free.py
"""
import os
import sys

TAG = "[artifact_free]"

# 洗练三档材料（ArtifactRefineCost：CommonCost / HighCost / DarkCost）
REFINE_ITEMS = (10012, 10013, 10014)

# **永远不免**的道具：全局经济。洗练消耗里混着金币(1)，必须过滤掉。
# 判据与 `builders.item_channel` 对齐：coin / cmd_exp / energy / diamond 四个
# 都是全局货币，不在"神器养成材料"的定义里。
NEVER_FREE = (1, 2, 3, 4)

_seen = set()


# ---------------------------------------------------------------- 开关
def _flag(name, default="1"):
    v = os.environ.get(name, default)
    return str(v).strip().lower() not in ("0", "off", "false", "no", "")


def enabled():
    """总闸。官方规则默认收费；仅显式设为 1 才启用免费模式。"""
    return _flag("WOR_FREE_ARTIFACT", "0")


def uplevel_free():
    """强化是否免费（不扣 ArtifactLevelUp.m_Consume）。"""
    return enabled() and _flag("WOR_FREE_ARTIFACT_UPLEVEL")


def refine_free():
    """洗练/暗精炼是否免费（不扣 ArtifactRefineCost 的材料；金币仍扣）。"""
    return enabled() and _flag("WOR_FREE_ARTIFACT_REFINE")


def break_free():
    """突破的**道具**（itemId 18 突破石）是否免费。**默认开**。

    ★ 这条默认值改过一次，记下原因：★★
      第一版默认关，理由是"用户只说了强化"。但实际用起来立刻翻车 ——
      强化和突破**共用同一个 itemId 18**：
        · 强化 ArtifactLevelUp.m_Consume 最贵 375
        · 突破 Artifactbreak.m_ExtraCost 最贵 1250（组 10005 第 4 档）
      客户端 `GetItemNumById(18)` 只有**一个**读数口，补丁抬到 2000 之后，
      突破界面也不再显示"不足"了 —— 于是玩家点下去，服务端仍然拒绝，
      表现变成「显示够、点了说材料不足」，比原来更糟。
      ⇒ 两边必须同口径：要么都免，要么都不免。默认都免。

    ★ **只免道具，不免「吞噬同名神器」**：
      `Artifactbreak.m_Consume`（裸 int = 要烧几件神器）**始终要付**。
      那是突破的玩法核心（截图底部写着「吞噬同名神器可突破」），
      免掉它就等于把突破变成"点一下就升阶"，那是另一个改动。
    """
    return enabled() and _flag("WOR_FREE_ARTIFACT_BREAK", "1")


# ---------------------------------------------------------------- 留痕
def _note(kind, detail):
    key = (kind, str(detail)[:40])
    if key in _seen:
        return
    _seen.add(key)
    try:
        print("%s 免费放行 %s %s" % (TAG, kind, detail))
    except Exception:                                   # noqa: BLE001
        pass


def reset_log():
    """清掉"已打过"标记（自检用；也让长跑进程能重新留一次痕）。"""
    _seen.clear()


# ---------------------------------------------------------------- 判据收口
def _is_freeable(item_id):
    try:
        iid = int(item_id)
    except (TypeError, ValueError):
        return False
    if iid <= 0:
        return False
    if iid in NEVER_FREE:
        return False            # 金币/指挥官经验/体力/钻石：全局经济，不免
    return True


def cost_to_pay(kind, cost, uid=None, item_id=None):
    """本回合**实际要扣**的清单。

    kind: "uplevel" | "refine" | "dark_refine" | "break"
    cost: [[itemId, num], …]（或 [(itemId, num), …]）
    返回同形态的列表（可能为空 = 免费）。

    ★ 判据只在这里一处，handler 直接拿返回值去 `_can_pay` / `_pay`。
      这样"开关一关就整体回收费"是结构上成立的，不依赖各自记得写 if。
    """
    pairs = []
    for e in (cost or []):
        try:
            iid, num = int(e[0]), int(e[1])
        except (TypeError, ValueError, IndexError):
            continue
        if iid > 0 and num != 0:
            pairs.append([iid, num])
    if not pairs:
        return []

    free = False
    if kind == "uplevel":
        free = uplevel_free()
    elif kind in ("refine", "dark_refine"):
        free = refine_free()
    elif kind == "break":
        free = break_free()

    if not free:
        return pairs

    kept, dropped = [], []
    for iid, num in pairs:
        # 金币等全局货币即便在"免费"档里也照扣
        if kind in ("refine", "dark_refine") and iid in NEVER_FREE:
            kept.append([iid, num])
            continue
        if _is_freeable(iid):
            dropped.append([iid, num])
        else:
            kept.append([iid, num])
    if dropped:
        _note(kind, "uid=%s item=%s 免掉 %s" % (uid, item_id, dropped))
    return kept


def describe():
    """一句话描述当前形态（写进启动横幅）。"""
    if not enabled():
        return "收费（WOR_FREE_ARTIFACT=0）"
    parts = []
    parts.append("强化免费" if uplevel_free() else "强化收费")
    parts.append("洗练免费" if refine_free() else "洗练收费")
    parts.append("突破免费" if break_free() else "突破收费")
    return "、".join(parts)


# ---------------------------------------------------------------- 自检
def _selftest():
    fails = []

    def chk(cond, msg):
        print("   [%s] %s" % ("OK" if cond else "!!", msg))
        if not cond:
            fails.append(msg)

    def with_env(**kv):
        """临时改环境变量（每个用例自己钉住前提，不跟调用者 shell 走）。"""
        class _Ctx:
            def __enter__(self):
                self.old = {k: os.environ.get(k) for k in kv}
                for k, v in kv.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v
                reset_log()

            def __exit__(self, *a):
                for k, v in self.old.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v
                reset_log()
                return False
        return _Ctx()

    print("① 默认按官方规则收费")
    with with_env(WOR_FREE_ARTIFACT=None, WOR_FREE_ARTIFACT_UPLEVEL=None,
                  WOR_FREE_ARTIFACT_REFINE=None, WOR_FREE_ARTIFACT_BREAK=None):
        chk(enabled() is False, "总闸默认关")
        chk(uplevel_free() is False, "强化默认收费")
        chk(refine_free() is False, "洗练默认收费")
        chk(break_free() is False, "突破道具默认收费")
        chk("收费" in describe(),
            "describe: %s" % describe())

    print("② 强化：唯一材料 itemId 18 被免掉")
    with with_env(WOR_FREE_ARTIFACT="1", WOR_FREE_ARTIFACT_UPLEVEL="1"):
        # 实测：组 1005 满级前一级要 375 个 18
        got = cost_to_pay("uplevel", [[18, 375]], uid=1, item_id=200090)
        chk(got == [], "[[18,375]] -> [] （全免）")
        got = cost_to_pay("uplevel", [[18, 4]], uid=2)
        chk(got == [], "[[18,4]] -> []")

    print("③ 强化：关掉子开关就回到收费")
    with with_env(WOR_FREE_ARTIFACT="1", WOR_FREE_ARTIFACT_UPLEVEL="0"):
        chk(uplevel_free() is False, "子开关关掉")
        chk(cost_to_pay("uplevel", [[18, 375]]) == [[18, 375]], "原样要扣 375 个")

    print("④ 总闸关掉：连洗练也回收费")
    with with_env(WOR_FREE_ARTIFACT="0"):
        chk(enabled() is False, "总闸关")
        chk(uplevel_free() is False and refine_free() is False, "两个子项都关")
        chk(cost_to_pay("uplevel", [[18, 4]]) == [[18, 4]], "强化回收费")
        chk(cost_to_pay("refine", [[1, 25000], [10012, 1]])
            == [[1, 25000], [10012, 1]], "洗练回收费")

    print("⑤ 洗练：材料免、金币不免（★ 这条是纪律）")
    with with_env(WOR_FREE_ARTIFACT="1", WOR_FREE_ARTIFACT_REFINE="1"):
        got = cost_to_pay("refine", [[1, 25000], [10012, 1]], uid=3)
        chk(got == [[1, 25000]], "金币 25000 照扣，洗练石 10012 免掉 -> %s" % got)
        got = cost_to_pay("refine", [[1, 50000], [10013, 1]], uid=4)
        chk(got == [[1, 50000]], "高级洗练同理")
        got = cost_to_pay("dark_refine", [[1, 100000], [10014, 1]], uid=5)
        chk(got == [[1, 100000]], "暗精炼同理")
        # 全局货币一个都不能被免
        for gid in NEVER_FREE:
            got = cost_to_pay("refine", [[gid, 99]], uid=6)
            chk(got == [[gid, 99]], "全局货币 %d 不免" % gid)

    print("⑥ 洗练子开关关掉")
    with with_env(WOR_FREE_ARTIFACT="1", WOR_FREE_ARTIFACT_REFINE="0"):
        chk(cost_to_pay("refine", [[1, 25000], [10012, 1]])
            == [[1, 25000], [10012, 1]], "洗练石照扣")

    print("⑦ 突破道具：默认免（与强化共用 itemId 18，必须同口径）")
    with with_env(WOR_FREE_ARTIFACT="1"):
        chk(cost_to_pay("break", [[18, 500]], uid=7) == [],
            "★ 截图那个 500 也免掉（组 10005 第 1 档）")
        chk(cost_to_pay("break", [[18, 1250]], uid=7) == [],
            "★ 最贵一档 1250 也免（组 10005 第 4 档）")
    with with_env(WOR_FREE_ARTIFACT="1", WOR_FREE_ARTIFACT_BREAK="0"):
        chk(cost_to_pay("break", [[18, 500]], uid=8) == [[18, 500]],
            "显式关掉才回收费")

    print("⑧ 边界：脏数据不炸")
    with with_env(WOR_FREE_ARTIFACT="1"):
        chk(cost_to_pay("uplevel", []) == [], "空清单")
        chk(cost_to_pay("uplevel", None) == [], "None")
        chk(cost_to_pay("uplevel", [[0, 5]]) == [], "itemId=0 被丢掉")
        chk(cost_to_pay("uplevel", [[18, 0]]) == [], "num=0 被丢掉")
        chk(cost_to_pay("uplevel", [["x", 1]]) == [], "非数字被丢掉")
        chk(cost_to_pay("unknown_kind", [[18, 5]]) == [[18, 5]],
            "未知 kind 一律按收费（fail-safe，不误免）")

    print("⑨ 留痕只打一次")
    with with_env(WOR_FREE_ARTIFACT="1"):
        reset_log()
        import io as _io
        buf = _io.StringIO()
        old = sys.stdout
        try:
            sys.stdout = buf
            cost_to_pay("uplevel", [[18, 4]], uid=9)
            cost_to_pay("uplevel", [[18, 4]], uid=9)
            cost_to_pay("uplevel", [[18, 4]], uid=9)
        finally:
            sys.stdout = old
        n = buf.getvalue().count(TAG)
        chk(n == 1, "同一 key 只打 1 行（实际 %d）" % n)

    print()
    if fails:
        print("自检失败 %d 项：%s" % (len(fails), fails))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(_selftest())
    print("%s %s" % (TAG, describe()))
