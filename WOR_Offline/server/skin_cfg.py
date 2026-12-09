# -*- coding: utf-8 -*-
"""英雄皮肤配置层（阶段513）—— 「哪些皮肤是真的、叫什么、属于谁」。

=================================================================
【这不是一个"新功能"，是补一条从来没接过的链】
=================================================================
客户端早就有完整的换肤 UI（`UI/Widgets/CharactorPanel/Panel_HeroSkin`），
协议也全在（22301~22306，见 `sdplua/ProtoGameSkin` 常量表逐条反汇编），
但服务端 **一个 handler 都没有** —— 22301/22303/22305 全落到
`dualsrv_spawn` 的「未知 op 按 id+1 回空 SC」兜底：

    22301 Cmd_Skin_GetList_CS      → 回 `70 80`（空 map）
    22303 Cmd_Skin_Operate_CS      → 回 `70 80`
    22305 Cmd_Skin_ClaimeStoryReward_CS → 回 `70 80`

于是客户端 `m_CharactorSkinData` 恒为空 ⇒ **一个皮肤都不算拥有** ⇒
`GetSkinCanShow` 里「已拥有」那条分支永远 false ⇒ 换肤面板里
除了默认皮肤和进阶皮肤，其余全是灰的。

=================================================================
【真值集合从哪来 —— 不用 Skin 表的 m_SkinType 猜，用 Unit 表反向引用】
=================================================================
`CData_Skin` 有 4325 行，其中 **3784 行 `m_SkinType=0`（NotHero）**，是怪物 /
建筑 / 特效用的占用行，`m_ID` 指向 Enemy/Boss 而不是英雄。拿 `m_ID` 当
「这是某个英雄的皮肤」会得到 2129 行假数据。

真正的事实来源是**英雄自己声明的两条皮肤列**（`CData_Unit`）：

    m_HeroAllSkin        vec<int>  这个英雄在「皮肤」页里能看到的皮肤
    m_HeroAdvancedSkin   vec<int>  进阶解锁的皮肤（长度固定 6 = 进阶 1..6 级）

实测（`_docs/muf_export/Unit.json`）：m_HeroAllSkin 引用 **122** 个 skinId
（112 个英雄，11 个双皮），m_HeroAdvancedSkin 引用 **12** 个，两者**零重叠**，
并集 **134**。另有 1 个悬挂引用（`2369100`，Skin 表无此行，宿主 `2369` 是
`m_Type=2` 召唤物），本模块直接丢弃。

再加一条客户端自己写死的规则（`GetHeroSkinID` proto#12 反汇编确证）：
**默认皮肤恒为 `heroBaseId * 1000`**，查不到就一路退到 `heroId*1000`。
所以默认皮肤不需要配置声明，按公式生成即可（实测 294 个 `m_Type=1` 英雄
的 `baseId*1000` **全部**在 Skin 表里，0 缺）。

=================================================================
【名字：Skin 表里 4071 行是空的，回退分三层】
=================================================================
`m_mSkinName` 以 `m_m` 开头 ⇒ 本地化文本，**整列不落盘**（见 `muf_table`
模块头的格式说明）。所以 `cfg469` 里那 254 个中文名是运行时从客户端语言表
抓下来的，不是配置真值 —— 换语言就变，且只覆盖被引用的一小部分。

三层回退（`display_name`）：
    L1  `cfg469` 有中文名       → 用它（`霹雳狂想`）
    L2  有宿主英雄名            → `<英雄名>·默认 / 进阶N / 皮肤N`
    L3  什么都没有              → `皮肤#<skinId>`
实测覆盖率：L1 111/134，L1+L2 133/134，L1+L2+L3 134/134。

自检：python skin_cfg.py
"""
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

sys.stdout.reconfigure(encoding="utf-8")

# SkinType 枚举（`common/defines` 主 proto 指令 4176~4186 逐条反汇编）：
#   Default=-1  NotHero=0  Normal=1  Sublim=2  Buy=3
SKINTYPE_NAME = {0: "NotHero", 1: "Normal", 2: "Sublim", 3: "Buy"}

_CACHE = {}


def _int(v, d=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return d


def _unit_rows():
    """`CData_Unit` 全行（delim 直接读客户端包里的真表）。失败返回 []。"""
    if "unit" in _CACHE:
        return _CACHE["unit"]
    rows = []
    try:
        import delim
        t = delim.load_table("Unit")
        rows = [r for r in (t.get("rows") or []) if isinstance(r, dict)]
    except Exception as e:  # noqa: BLE001
        print("[skin_cfg] 读 Unit 表失败（%r）" % (e,), file=sys.stderr)
    _CACHE["unit"] = rows
    return rows


def _unit(bid):
    """单个 Unit 行。delim 的 rows 是 list，这里建一次索引。"""
    if "by_bid" not in _CACHE:
        _CACHE["by_bid"] = {_int(r.get("m_ID")): r for r in _unit_rows()}
    return _CACHE["by_bid"].get(_int(bid))


def is_hero(bid):
    """`m_Type == 1` 才是英雄（Hero）。2=Follow_up 随从，40/41=场景/建筑。"""
    u = _unit(bid)
    return bool(u) and _int(u.get("m_Type")) == 1


def hero_name(bid):
    """英雄名。走 hero_cfg（它已处理 cfg469 → delim → 兜底三级）。"""
    try:
        import hero_cfg
        return hero_cfg.hero_name(bid)
    except Exception:  # noqa: BLE001
        return "英雄%d" % _int(bid)


def skin_row(skin_id):
    """`CData_Skin` 一整行（dict）。读不到返回 {}。"""
    if "skin" not in _CACHE:
        _CACHE["skin"] = {}
    sid = _int(skin_id)
    if sid in _CACHE["skin"]:
        return _CACHE["skin"][sid]
    row = {}
    try:
        import cfg469
        row = cfg469.skin(sid) or {}
    except Exception:  # noqa: BLE001
        row = {}
    _CACHE["skin"][sid] = row
    return row


def _skin_type(skin_id):
    return _int(skin_row(skin_id).get("m_SkinType", 0))


def owned_attribute_bonus(base_id):
    """GetExtraSkinId grants the first owned paid skin's stats, not its look."""
    import gamedata
    import hero_cfg
    import func_unlock
    ids = (func_unlock.progressive_ids(gamedata.doc().get("stages") or {})
           if func_unlock.mode() == "progressive" else func_unlock.target_ids())
    if 103 not in ids:
        return {}
    skins = (_unit(base_id) or {}).get("m_HeroAllSkin") or []
    # Unit.m_HeroAllSkin excludes the implicit base appearance. A single
    # entry can be an owned paid skin (2363 -> 2363100), with real stats.
    if not skins:
        return {}
    owned = {_int(value) for value in
             (gamedata.doc().get("skins") or {}).get("owned", [])}
    if "attribute_rows" not in _CACHE:
        _CACHE["attribute_rows"] = {
            _int(row.get("SkinId", row.get("m_SkinId"))): row
            for row in hero_cfg._rows("Skin")}
    for sid in skins:
        sid = _int(sid)
        row = _CACHE["attribute_rows"].get(sid) or {}
        if sid not in owned or _int(row.get("m_SkinType")) != 3:
            continue
        out = {}
        for segment in str(row.get("m_Attributes") or "").split(";"):
            pair = segment.split("/")
            if len(pair) == 2 and _int(pair[0]):
                aid, value = _int(pair[0]), _int(pair[1])
                out[aid] = out.get(aid, 0) + value
        return out
    return {}


def _host_of(skin_id):
    """skinId 的宿主 heroBaseId：`m_ID` 只在 SkinType 非 0 时可信。

    SkinType=0 的 3784 行 `m_ID` 指向 Enemy/Boss，不能当宿主 ——
    它们的宿主由 `declared_skins()` 反查。
    """
    return _int(skin_row(skin_id).get("m_ID"))


# ---------------------------------------------------------------- 真值集合
def declared_skins():
    """{skinId: {"heroBaseId": int, "kind": "all"|"adv", "index": int}}

    只收**宿真是英雄**的引用（`m_Type==1`）。悬挂引用（Skin 表无此行）丢弃。
    同一个 skinId 被多个英雄引用时取 id 最小的宿主（确定性）。
    """
    if "declared" in _CACHE:
        return _CACHE["declared"]
    out = {}
    dropped = []
    for r in _unit_rows():
        bid = _int(r.get("m_ID"))
        if not is_hero(bid):
            continue
        for sid in (r.get("m_HeroAllSkin") or []):
            sid = _int(sid)
            if sid <= 0 or not skin_row(sid):
                dropped.append(sid)
                continue
            cur = out.get(sid)
            if cur is None or bid < cur["heroBaseId"]:
                out[sid] = {"heroBaseId": bid, "kind": "all", "index": 0}
        # 下标即进阶等级-1（`GetHeroSkinID` 直接 `m_HeroAdvancedSkin[sublimLevel-1]`）
        for i, sid in enumerate(r.get("m_HeroAdvancedSkin") or []):
            sid = _int(sid)
            if sid <= 0 or not skin_row(sid):
                dropped.append(sid)
                continue
            cur = out.get(sid)
            if cur is None or bid < cur["heroBaseId"]:
                out[sid] = {"heroBaseId": bid, "kind": "adv", "index": int(i) + 1}
    _CACHE["declared"] = out
    _CACHE["declared_dropped"] = sorted(set(dropped))
    return out


def dropped_refs():
    """被 Unit 引用但 Skin 表里不存在的 skinId（悬挂引用，不发放）。"""
    declared_skins()
    return list(_CACHE.get("declared_dropped") or [])


def default_skin(hero_base_id):
    """默认皮肤 id = `heroBaseId * 1000`（`GetHeroSkinID` 公式，不是猜的）。"""
    return _int(hero_base_id) * 1000


def hero_skins(hero_base_id):
    """某个英雄的全部可穿戴皮肤 id（默认 + 声明 + 已拥有）。

    排序：默认在前，其次按 skinId 升序 —— 客户端 `SetSkinData` 用这个顺序
    建列表，`m_NormalSkinId = skinIdList[1]`（**下标 1，不是 0**，见
    `SetSkinData` 反汇编 instr 0013：`GETTABLE R7 := R3[K4=1]`）。
    所以**列表第一个元素必须是默认皮肤**，否则客户端会把某个付费皮肤
    当成"默认"，换肤面板上「恢复默认」会指向错的皮肤。
    """
    bid = _int(hero_base_id)
    if bid <= 0:
        return []
    d = default_skin(bid)
    out = [d] if skin_row(d) else []
    extra = sorted(sid for sid, info in declared_skins().items()
                   if info["heroBaseId"] == bid and sid != d)
    out.extend(extra)
    if not out:
        # 配置里完全没声明（SkinType=0 的英雄）也至少给一个公式默认值，
        # 否则客户端 SetSkinData 收到空列表 -> m_NormalSkinId=nil ->
        # `DressSkinClick` 里 `m_NormalSkinId` 比较 nil 抛错被吞 -> 按钮点不动。
        out = [d]
    return out


# ---------------------------------------------------------------- 名字
def display_name(skin_id):
    """三层回退名字。见模块头。"""
    sid = _int(skin_id)
    row = skin_row(sid)
    # L1 配置里的中文名（cfg469 运行时抓到的本地化文本）
    for k in ("m_mSkinName", "name"):
        n = row.get(k)
        if n and str(n).strip() and str(n) not in ("None", "默认"):
            return str(n)
    # L1.5 `m_mSourceDesc` 有时带名字（如 "皮肤商店"），不当名字用，跳过
    info = declared_skins().get(sid) or {}
    bid = info.get("heroBaseId") or _host_of(sid)
    hn = hero_name(bid) if bid > 0 and is_hero(bid) else ""
    st = _skin_type(sid)
    # L2 英雄名 + 档位
    if hn and not hn.startswith("英雄") and not hn.startswith("未知"):
        if st == 2 or info.get("kind") == "adv":
            idx = info.get("index") or 1
            return "%s·进阶%d" % (hn, idx)
        if sid == default_skin(bid):
            return "%s·默认" % hn
        if st == 3:
            return "%s·皮肤%d" % (hn, max(1, sid - bid * 1000 - 99))
        return "%s·皮肤#%d" % (hn, sid)
    # L3 兜底
    return "皮肤#%d" % sid


def is_grantable(skin_id):
    """这个 skinId 能不能发给玩家。

    ★ 为什么不能只判「Skin 表里有这行」★
      表里有一批 `m_SkinType=0`（NotHero）的占位行，`m_ID` 指向 Enemy/Boss，
      甚至有个 id 直接就是 `99999999`。它们**确实在表里**，但发出去之后：
        · 客户端 `GetHeroSkinID` 查不到宿主英雄 → 面板不显示（发了看不见）
        · `GetHeroSkinData(skinId)` 非空 ⇒ 客户端认为"拥有"，
          但英雄侧没有对应槽位 ⇒ 只是把 `m_CharactorSkinData` 撑大
      ⇒ 判据用 `SkinType ∈ {1,2,3}`（Normal/Sublim/Buy），0 一律不发。
    """
    sid = _int(skin_id)
    if sid <= 0 or not skin_row(sid):
        return False
    return _skin_type(sid) in (1, 2, 3)


def quality(skin_id):
    return _int(skin_row(skin_id).get("m_SkinQuality"))


def item_id(skin_id):
    """皮肤对应的道具 id（`ItemType=33` 皮肤卡）。0 = 没有对应道具。"""
    return _int(skin_row(skin_id).get("m_ItemId"))


def skin_id_for_item(item_base_id):
    """皮肤卡 itemId -> 可发放的 skinId；不是皮肤卡时返回 0。"""
    if "skin_by_item" not in _CACHE:
        _CACHE["skin_by_item"] = {
            item_id(row["skinId"]): row["skinId"]
            for row in catalog()
            if item_id(row["skinId"]) > 0 and is_grantable(row["skinId"])
        }
    return _int(_CACHE["skin_by_item"].get(_int(item_base_id)))


# ---------------------------------------------------------------- GM 目录
def catalog(only_real=True, q=""):
    """给 GM 面板用的完整目录（一次建好缓存，4325 行 → 真值集合）。

    `only_real=True` 只留**客户端真会显示**的那批：被英雄声明的皮肤 +
    所有英雄的公式默认皮肤。实测 427 行（424 个英雄皮 + 3 个被引用但
    宿主非英雄的），过滤掉 3898 行 Enemy/Boss 占位 —— 那正是用户报的
    「皮肤 GM 面板那边有很多空白的」。
    """
    key = ("catalog", bool(only_real))
    if key in _CACHE:
        rows = _CACHE[key]
    else:
        declared = declared_skins()
        heroes = [r for r in _unit_rows() if _int(r.get("m_Type")) == 1]
        seen = set()
        rows = []

        def push(sid, bid, kind):
            if sid in seen:
                return
            seen.add(sid)
            iid = item_id(sid)
            icon = ""
            if iid:
                # 图标就是皮肤卡道具的 res（`Item_310028` 这种 sprite 名）。
                # 默认/进阶皮没有皮肤卡 -> 空，前端会退成首字占位。
                try:
                    import cfg469
                    icon = (cfg469.item(iid) or {}).get("res") or ""
                except Exception:  # noqa: BLE001
                    icon = ""
            rows.append({
                "skinId": sid,
                "heroBaseId": _int(bid),
                "heroName": hero_name(bid),
                "name": display_name(sid),
                "quality": quality(sid),
                "skinType": _skin_type(sid),
                "skinTypeName": SKINTYPE_NAME.get(_skin_type(sid), "?"),
                "itemId": iid,
                "icon": icon,
                "kind": kind,
                "isDefault": sid == default_skin(bid),
            })

        # ① 公式默认皮肤（每个英雄一个）
        for r in heroes:
            bid = _int(r.get("m_ID"))
            push(default_skin(bid), bid, "default")
        # ② 配置声明的皮肤
        for sid, info in declared.items():
            push(sid, info["heroBaseId"], info["kind"])
        if not only_real:
            # ③ 全表（含 3898 行 Enemy/Boss 占位），给排查用
            try:
                import cfg469
                for r in cfg469.rows("Skin"):
                    push(_int(r[0]), _host_of(_int(r[0])), "raw")
            except Exception:  # noqa: BLE001
                pass
        rows.sort(key=lambda r: (r["heroBaseId"], r["skinId"]))
        _CACHE[key] = rows
    if not q:
        return list(rows)
    ql = str(q).strip().lower()
    return [r for r in rows
            if ql in r["name"].lower()
            or ql in str(r["skinId"])
            or ql in str(r["heroBaseId"])
            or ql in r["heroName"].lower()]


def summary():
    c = catalog()
    return {
        "total": len(c),
        "heroes": len({r["heroBaseId"] for r in c}),
        "declared": len(declared_skins()),
        "defaults": sum(1 for r in c if r["isDefault"]),
        "with_item": sum(1 for r in c if r["itemId"]),
        "dropped_refs": dropped_refs(),
        "by_type": {SKINTYPE_NAME[k]: sum(1 for r in c if r["skinType"] == k)
                    for k in sorted(SKINTYPE_NAME)},
    }


# ---------------------------------------------------------------- 自检
def _selftest():
    fails = []
    print("① Unit 表")
    units = _unit_rows()
    heroes = [r for r in units if _int(r.get("m_Type")) == 1]
    print("   Unit 行数=%d  英雄(m_Type=1)=%d" % (len(units), len(heroes)))
    if len(units) < 4000:
        fails.append("Unit 表行数异常 %d" % len(units))
    if len(heroes) < 200:
        fails.append("英雄数异常 %d" % len(heroes))

    print()
    print("② 声明集合")
    dec = declared_skins()
    print("   declared=%d  悬挂引用=%s" % (len(dec), dropped_refs()))
    if not (100 <= len(dec) <= 200):
        fails.append("declared 数量异常 %d" % len(dec))
    if 2369100 in dec:
        fails.append("悬挂引用 2369100 不该进集合")
    kinds = {}
    for v in dec.values():
        kinds[v["kind"]] = kinds.get(v["kind"], 0) + 1
    print("   分类: %s" % kinds)
    if kinds.get("all", 0) < 100 or kinds.get("adv", 0) < 5:
        fails.append("分类数量异常 %s" % kinds)

    print()
    print("③ 默认皮肤公式")
    miss = [r for r in heroes if not skin_row(default_skin(_int(r.get("m_ID"))))]
    print("   英雄 %d 个，缺默认皮肤 %d 个" % (len(heroes), len(miss)))
    if miss:
        fails.append("有 %d 个英雄缺 baseId*1000：%s"
                     % (len(miss), [_int(r.get("m_ID")) for r in miss[:5]]))

    print()
    print("④ 每个英雄的皮肤列表")
    bad = []
    for r in heroes[:40]:
        bid = _int(r.get("m_ID"))
        lst = hero_skins(bid)
        if not lst or lst[0] != default_skin(bid):
            bad.append((bid, lst[:3]))
    print("   抽查 40 个英雄，列表首元素不是默认皮肤: %d" % len(bad))
    if bad:
        fails.append("hero_skins 首元素错位: %s" % bad[:3])
    print("   样例 2004 -> %s" % (hero_skins(2004),))
    if hero_skins(2004)[:1] != [2004000]:
        fails.append("2004 首元素应为 2004000")

    print()
    print("⑤ 名字回退")
    for sid in (2004000, 2004001, 2004100):
        print("   %d -> %r" % (sid, display_name(sid)))
    if display_name(2004100) in ("皮肤#2004100", ""):
        fails.append("2004100 应该拿到中文名（霹雳狂想）")
    empties = [r for r in catalog() if not r["name"] or r["name"].startswith("皮肤#")]
    print("   目录里仍需 L3 兜底 = %d 行" % len(empties))
    if len(empties) > 10:
        fails.append("L3 兜底过多 %d 行：%s"
                     % (len(empties), [r["skinId"] for r in empties[:5]]))

    print()
    print("⑥ 目录")
    s = summary()
    print("   %s" % s)
    if (s["total"] != s["defaults"] + s["declared"] - 0
            and s["declared"] > s["total"]):
        fails.append("目录数量关系矛盾")
    hero_side = [r for r in catalog() if is_hero(r["heroBaseId"])]
    print("   宿主是英雄的行 = %d / %d" % (len(hero_side), s["total"]))
    if len(hero_side) < 300:
        fails.append("宿主是英雄的行太少 %d" % len(hero_side))

    print()
    if fails:
        print("FAIL")
        for f in fails:
            print("  -", f)
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(_selftest())
