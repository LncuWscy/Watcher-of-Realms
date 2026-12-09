# -*- coding: utf-8 -*-
"""阶段502：**把「客户端看不到的关卡」补齐下发**（实机四反馈的统一根因）。

=================================================================
【四反馈 → 一个根因】
=================================================================
客户实机报的四个问题，查下来是同一件事：**`10602 Cmd_Stage_GetList_SC` 里没有那些关**。

    ① 公会战「通关 H5-14 开启」灰着
       → `UnionConfig.iUnionBattlePlayerStageLimit = 1105014`（= H5-14）
         而 1105014 属于**困难章节 1105（ChapterTypeId=11）**，
         困难章节 135 关**一关都没下发** ⇒ 客户端 `IsStagePass(1105014)` 永远 false。

    ② 「抵御魔潮」显示已通关、不可重复游玩
       → 这一条与「没下发」无关（章节 7001「魔潮守卫战」200 关**是**下发的），
         根因是**服务端的爬塔层进度被 GM 一键全开写成了 200/200**
         （`meta500.tower.climb.maxLevel = 200`，见阶段500b 的 `unlock_all`）。
         200 = `max_level()` ⇒ 面板认为整塔已通 ⇒ 按钮变「已通关」+ 扫荡倒计时。

    ③ 英雄「堕天孪骸」进战斗一会儿就自动胜利
       → 4601001（章节 4601「堕天孪骸」, ChapterTypeId=46）**4 关全没下发**。
         日志实证：10603 与 10605 之间只隔 **6.3 秒**，10605 回来 `star=3 首3星=True`。
         也就是说客户端根本进不了战斗场景，被某种兜底直接判胜。

    ④ 「虚空裂隙」序章1 点不进去 / 序章2 锁
       → 章节 5001~5007（普通/困难/噩梦/精英/序章1/序章2/终章，164 关）
         **全没下发**。`SRPGCopy` 只有 8 行（1001/1002/101/102/103/104/2001/3001），
         序章2 = copyId 1002 依赖 `m_PreposeCopy=1001`，而 1001 又是「需通关 0,1006004」。

=================================================================
【为什么不能「把 1617 关全发」】
=================================================================
全表 2353 关，已下发 736，未下发 1617。全发 = 10602 从 9KB 涨到 ~29KB。
阶段500 有过实证：`10602` 从 3KB 撑到 15KB 时客户端明显变慢，
所以口径必须是「**只补这四个玩法真正需要的章节**」，不是全发。

本模块按**章节类型白名单**补齐，每一类都有它服务的玩法：

| ChapterTypeId | 章节 | 关数 | 服务的玩法 |
|---|---|---|---|
| 11 | 困难章节 1101~1110 | 135 | 公会战门槛（H5-14）+ 困难主线本身可玩 |
| 500 | 虚空裂隙 5001~5007 | 164 | SRPG 秘境（序章1/2 + 普通/困难/噩梦/精英/终章） |
| 46 | 堕天孪骸 4601 | 4 | 该英雄的活动关（客户点名） |
| 12 | 精英章节 1201~ | 126 | 与困难同族，`ChapterIndex` 接在困难之后 |
| 70 | 魔潮守卫战 7001 | 200 | **已在 raid 下发**，列在这里只为说明它不缺 |

合计新增 429 关（135+164+4+126），10602 约 9KB → 14KB（每行 12.5B）。

★ 开关：`WOR_STAGE_EXTRA=0` 关掉本模块（回到阶段501 的 736 关）。
  也可以只关单类：`WOR_STAGE_EXTRA_TYPES=11,500`（只补困难与虚空裂隙）。

=================================================================
【为什么不顺手把 1617 关全发】
=================================================================
剩下约 1188 关是「测试文本」「好友切磋」「竞猜玩法」「国服跨服PVP占位」
这类**本服没有对应玩法**的章节。发下去只会：
  · 撑大 10602（每次登录 + 每次结算都发一次）
  · 在客户端地图/列表里画出空壳入口
  · 让「未解锁」的判定链多出一堆永远 false 的项

**宁可少发，不补无关**。真要全发：`WOR_STAGE_EXTRA_TYPES=all`。
"""
import os

# 章节类型 -> 为什么需要它（这段就是上面那张表的代码版，改的时候两边一起改）
WANT_TYPES = {
    13: "主线试炼（独立候选英雄与专用编队）",
    11: "困难主线（公会战门槛 H5-14 = 1105014 在这里）",
    12: "精英主线（与困难同族，索引接续）",
    500: "虚空裂隙（SRPG 秘境：序章1/2 + 普通/困难/噩梦/精英/终章）",
    46: "堕天孪骸（客户点名的英雄活动关）",
    70: "魔潮守卫战（抵御魔潮；本已在 raid 下发，列此作对照）",
    63: "魔兵练兵关卡",
    66: "魔兵副本与复刷关卡",
    75: "魔兵塔",
}


def enabled():
    return os.environ.get("WOR_STAGE_EXTRA", "1") != "0"


def want_types():
    """本次要补的章节类型集合。`WOR_STAGE_EXTRA_TYPES` 可精确覆盖。

    支持三种写法：
        all              全发（含测试章节，不推荐）
        11,500           只发这两类
        none / 0         一类都不补（等价于关闭）
    """
    raw = os.environ.get("WOR_STAGE_EXTRA_TYPES")
    if raw is None:
        return set(WANT_TYPES)
    raw = str(raw).strip().lower()
    if raw in ("all", "*"):
        return None                    # None = 全发（调用方自己解释）
    if raw in ("none", "0", "off", ""):
        return set()
    out = set()
    for part in raw.replace(";", ",").split(","):
        part = part.strip()
        if part.lstrip("-").isdigit():
            out.add(int(part))
    return out


def extra_stage_ids():
    """要补下发的关卡 id（升序去重）。读配置真值，不硬编码关卡号。

    ★ 踩过的坑（写在这里免得下次再犯）：第一版按 `Stage.m_StageRes` 非空过滤，
      结果清单是 0 条 —— 因为**这一列在 2353 行里全是空**（它是本地化 key，
      cfg469 导出时没落值）。判「这一行是不是真关卡」要看
      `m_StageHp` / `m_StageWaveId`，不是 `m_StageRes`。
      现在的判据：`m_StageWaveId` 必须 > 0（没有波次表 = 进不去战斗）。
    """
    try:
        import cfg469
    except Exception as e:  # noqa: BLE001
        print("[stage_extra] cfg469 不可用（不补关）: %r" % (e,))
        return []

    types = want_types()
    if types is not None and not types:
        return []

    # 章节 -> 类型（含非主线章节，`chapters(main_only=False)`）
    try:
        chs = cfg469.chapters(main_only=False)
    except Exception as e:  # noqa: BLE001
        print("[stage_extra] Chapter 表读取失败（不补关）: %r" % (e,))
        return []
    pick = set()
    for c in chs:
        t = c.get("m_ChapterTypeId")
        if types is not None and t not in types:
            continue
        # ★ 活动章节（`m_IsActivity=1`）不补：它们由「活动开关 + 时间窗」控制，
        #   硬发到 10602 会在列表里画出一个永远打不开的活动入口
        #   （实例：章节 9030「齐天·主线」type=500，跟虚空裂隙同类但属活动）。
        if c.get("m_IsActivity"):
            continue
        cid = c.get("m_ChapterId")
        if cid:
            pick.add(int(cid))
    if not pick:
        return []

    ik = cfg469.idx("Stage")
    ci = ik.get("m_ChapterId")
    wi = ik.get("m_StageWaveId")
    if ci is None:
        print("[stage_extra] Stage 表缺 m_ChapterId 列（不补关）")
        return []

    out = []
    skipped_nostage = 0
    for r in cfg469.rows("Stage"):
        try:
            sid = int(r[0])
        except (TypeError, ValueError, IndexError):
            continue
        if ci >= len(r) or r[ci] not in pick:
            continue
        # 没有波次表的行不是真关卡（分不出怪、进不去战斗）
        if wi is not None and wi < len(r):
            try:
                if int(r[wi] or 0) <= 0:
                    skipped_nostage += 1
                    continue
            except (TypeError, ValueError):
                skipped_nostage += 1
                continue
        out.append(sid)
    out = sorted(set(out))
    if out:
        print("[stage_extra] 补下发 %d 关（章节类型 %s%s）%s"
              % (len(out), sorted(types) if types is not None else "all",
                 "，跳过无波次表 %d 关" % skipped_nostage if skipped_nostage else "",
                 "：%s .. %s" % (out[0], out[-1])))
    return out


# ---------------------------------------------------------------- 自检
def _selftest():
    """`python stage_extra.py` —— 断言「该补的都补了、不该补的没补」。"""
    import sys
    import cfg469
    fails = []

    def ck(cond, msg, detail=None):
        if not cond:
            fails.append(msg)
            print("   FAIL %s%s" % (msg, "" if detail is None else "  实测=%r" % (detail,)))
        else:
            print("   ok  %s" % msg)

    keep = dict(os.environ)
    for k in ("WOR_STAGE_EXTRA", "WOR_STAGE_EXTRA_TYPES"):
        os.environ.pop(k, None)

    print("① 四个反馈涉及的关键关卡都在补发清单里")
    ids = set(extra_stage_ids())
    ck(1105014 in ids, "H5-14（1105014，公会战门槛）")
    ck(4601001 in ids, "堕天孪骸 4601001")
    ck(4509001 in ids, "虚空裂隙·序章1 首关 4509001")
    ck(4609001 in ids, "虚空裂隙·序章2 首关 4609001")
    ck(4109001 in ids, "虚空裂隙·普通 首关 4109001")
    for sid in (1101001, 1105014, 1110001):
        ck(sid in ids, "困难章节关卡 %s" % sid)
    ck(1105015 not in ids, "1105015 不存在（章节 1105 只有 14 关），不该出现")

    print("② 无关章节**没有**被补进来（包体积）")
    for sid, why in ((999, "不存在"), (6001001, "竞技场(60)"), (6601001, "公会战(65)"),
                     (9030001, "活动章节 9030（m_IsActivity=1）")):
        ck(sid not in ids, "%s 不在清单（%s）" % (sid, why))
    print("   补发 %d 关，约占 %.1f KB（12.5B/行）" % (len(ids), len(ids) * 12.5 / 1024))
    ck(len(ids) < 700, "补发量 %d < 700 关（不给客户端塞 1617 关）" % len(ids))

    print("③ 没有波次表的占位行被跳过")
    wi = cfg469.idx("Stage").get("m_StageWaveId")
    ci = cfg469.idx("Stage").get("m_ChapterId")
    chips = (1101, 1105, 5005, 4601)
    nostage = [int(r[0]) for r in cfg469.rows("Stage")
               if wi is not None and wi < len(r) and not r[wi]
               and ci is not None and ci < len(r) and r[ci] in chips]
    print("   样本章节里的无波次行：%s" % (nostage[:5] or "无"))
    ck(not (set(nostage) & ids), "无波次行一个都没进清单", nostage[:3])
    print("   对照：这些行的 m_StageRes 也是空 —— 那一列在 2353 行里全空，不能当判据")

    print("④ 开关")
    os.environ["WOR_STAGE_EXTRA"] = "0"
    ck(enabled() is False, "WOR_STAGE_EXTRA=0 关闭")
    os.environ.pop("WOR_STAGE_EXTRA")
    os.environ["WOR_STAGE_EXTRA_TYPES"] = "11,500"
    t = want_types()
    ck(t == {11, 500}, "只列两类 -> %s" % sorted(t))
    sub = set(extra_stage_ids())
    ck(1105014 in sub, "两类模式下 H5-14 仍在")
    ck(4601001 not in sub, "两类模式下堕天孪骸**不**补（46 没列）")
    os.environ["WOR_STAGE_EXTRA_TYPES"] = "none"
    ck(extra_stage_ids() == [], "none -> 空清单")
    os.environ["WOR_STAGE_EXTRA_TYPES"] = "all"
    ck(want_types() is None, "all -> None（调用方解释为全发）")

    os.environ.clear()
    os.environ.update(keep)
    print()
    if fails:
        print("SELFTEST FAIL %d 项" % len(fails))
        return 1
    print("ALL PASS（stage_extra）")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(_selftest())
