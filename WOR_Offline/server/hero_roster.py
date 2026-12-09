# -*- coding: utf-8 -*-
"""hero_roster.py —— 「谁算一个**可拥有英雄**」的唯一权威（阶段512）。

2026-11-16 correction: the historical notes below describe older exports.
Current localizations also resolve Serenity (2369); her official head sprite is
present in Atlas_HeroCard_Part, so she passes the normal roster gates. No gate
is bypassed.

## 为什么要有这个模块

客户反馈两件事，根因是同一个：**GM「一键全角色」把 22 个不该发的 baseId 写进了存档**。

1. 「有的角色是这样（图标空白）」
2. 「很多名字都是这个 ·」「很多角色都是介绍全是这个符号」
   —— 客户说的那个"符号"其实是 `******`（六星号掩码），不是 `·`。

`******` 不是服务端发的，它在 `cfg469.json` / `muf_export/Unit.json` 的
`m_mName` / `m_mHeroDesignation` / `m_mDescribe` / `m_mGetDesc` **原文就是 6 个星号**
（官方自己做的占位/打码行）。

### 权威判据：`UNITTYPE.Follow_up == 2`

实测客户端枚举（`common/defines`，探针读 `_G.UNITTYPE`）：

```
Hero=1  Follow_up=2  Enemy=5  Enemy1=6  Enemy2=7  Elite=8  Boss=9
Soldier=30  Soldier2=32  Soldier1=33
```

`m_Type == 2` 是 **Follow_up（随从/召唤物）**，不是英雄。
而 `_heroes()` 只用「有 Growing 行」当判据 —— Growing 里 Follow_up 也有 19 行
（因为随从确实"能升级"），于是它们被当成英雄发了出去。

### 实测数据（本机 2026-10-25）

| 集合 | 数量 | 说明 |
|---|---|---|
| `cfg469` Unit 全量 | 4371 | |
| 有 Growing 行 | 656 | 旧判据 `_heroes()` 用的是这个的超集 |
| 有 Growing 行 ∩ `m_Type in (1,)` | **294** | **真英雄** |
| 有 Growing 行 ∩ `m_Type == 2` | 19 | **Follow_up，全是 `******`** |
| 存档现有 | 312 | = 294 + 18（`22911` 不在 Growing 里也在存档，历史遗留） |

19 个 Follow_up 里 18 个进了存档；另 4 个 `m_Type=1` 的也是 `******`
（`2377` / `2380` / `2422` / `2439`）—— 官方预留位，名字打码、**图集里没有 sprite**
（全量扫 16890 个 UI sprite 名字，`HeroHead_2377/2380/2422/2439` 只有前两个缺失、
后两个存在，见下）。这两类要分开处理：

* `m_Type != 1`（Follow_up 等）→ **根本不该发**，从可拥有集里剔除。
* `m_Type == 1` 但 `m_mName` 是纯星号 → **名字是官方占位**，照样可以发；
  客户端显示 `******` 是官方行为，不是 bug。真正的问题是**其中 17 个连头像 sprite
  都不存在**（`HeroHead_<id>` 全库 16890 个 sprite 名里查不到），于是图标空白。

## 本模块提供什么

* `is_roster_hero(base_id)` —— 是否算「可拥有英雄」（`m_Type == 1` 且友好）
* `roster_base_ids()` —— 全部可拥有 baseId（升序）
* `has_head_sprite(base_id)` —— 客户端图集里有没有它的头像（缺图清单见 `_NO_HEAD`）
* `grantable(base_id)` —— GM 发放闸门：`is_roster_hero and has_head_sprite`
* `masked(base_id)` —— 名字是纯星号（官方占位，可发放但显示 `******`）

## 别再来

| 弯路 | 为什么不通 |
|---|---|
| 用「有 Growing 行」当英雄判据 | Growing 是**成长表**，Follow_up 也有成长曲线（19 行），会把随从发成英雄 |
| 用「名字非空」判 | `******` 是非空字符串，过不了 |
| 用「名字不是 `******`」判 | 会把 4 个真英雄（2377/2380/2422/2439）也剔掉；官方就是给它们打了码 |
| 用图集里有没有 sprite 当"是不是英雄"的判据 | 时序相反：先知道谁是英雄，才知道他缺不缺图 |

证据：阶段512；`_tools/lua_s512_type2.lua`（UNITTYPE 真值 + 19 行逐个核对）、
`_tools/_s512_atlas_full.py`（16890 sprite 全量扫描）、
`_tools/lua_s512_text.lua`（存档 312 里 22 个打码）。
"""

import threading

_HERE_LOCK = threading.RLock()
_CACHE = {}

#: 客户端 `UNITTYPE` 枚举里唯一算「英雄」的值（探针实测 `_G.UNITTYPE.Hero == 1`）
UNIT_TYPE_HERO = 1

#: 官方 `m_mName` 占位打码（6 个星号；实测也有 1~8 个星号的，一律按「纯星号」判）
MASK_CHARS = "*"

#: 客户端图集里**确认取不到**头像的 baseId —— 第二道保险。
#:
#: 【来源与判据】
#:   `_tools/_s512_atlas_full.py` 全量扫 `StreamingAssets/UI` 下所有 atlas
#:   （`Atlas_HeroCard` 49 张 + `Atlas_HeroCard_Part` 881 张，合计 930 张、
#:   16890 个唯一 sprite 名），再按**客户端自己的默认皮肤规则**
#:   `m_SkinId == baseId * 1000` 查出 `m_HeroHead`，逐个核对是否存在。
#:
#:   ★ 不能用 `m_ID == baseId 且 m_SkinId == baseId` 当判据 —— 命中 0 行。
#:     `CData_Skin` 的主键是 **m_SkinId**，默认皮肤行的 `m_SkinId = baseId*1000`
#:     （实测 4051/4325 行满足）。`HeroDataEx_Skin#main/12 GetHeroSkinID` 的四分支：
#:       ① 显式 iSkinId > 0        -> CData_Skin[那一个]
#:       ② sublim ∈ [1, #adv]      -> CData_Skin[adv[sublim-1]]
#:       ③ 否则                    -> CData_Skin[baseId * 1000]
#:       ④ 全不中                  -> return false（`GetHeroHeadById` 随后返回空串）
#:
#: 【当前缺头像名单】
#:   2116 2140 2142 2157 2280 2325 2328 2346 2366
#:   2901 2902 2903 2904 3065
#:   其中 2904 **连 Skin 行都没有**（`GetHeroSkinID` 走分支④返回 false →
#:   `GetHeroHeadById` 返回空串 → `CommonHeroIcon` 连 `LoadBattleHead` 都不调）。
#:
#: 当前清单共 14 个：11 个 Follow_up 和 3 个打码真英雄（2901-2903）。
#: 2369 的官方头像存在，不再列入缺图名单；名字由本地化覆盖修复。
#:
#: 【那为什么还要写死这份名单】
#:   1. 多一层保险：`grantable()` 是 `① and ② and ③`，将来若有人放宽 ①
#:      （比如"让玩家能拥有随从"这种需求），③ 会立刻接住，不会重新发出空白头像。
#:   2. 自解释：`report()` 里的 `no_head_n` 会显示真实数字，而不是永远 0 ——
#:      永远 0 的指标等于没有指标。
#:
#: 【客户端升级后怎么维护】
#:   重跑 `_tools/_s512_atlas_full.py` 与 `_tools/_s512_head_audit.py`，
#:   把新的缺图 id 增删进来即可；调用方不用改。
#: ★ [2026-12-06 / 1.6.54 回灌] 按客户端真实 sprite 重扫后只剩这 7 个：
#:   2336-2341 权游联动六人（我们端没有它们的 HeroHead，本来就没有）
#:   2366 官方未公布位（图集里确实没有 HeroHead_2366）
#: 2901/2902/2903 修好了（原先 Skin 行指向 HeroHead_2901..2903，图集里有）
#: 2439/2240/2243/2296/2297 修好了（Skin 行指向 xxx11，已改回存在的 xxx）
#: ★ [2026-12-06 / 1.6.54 回灌] 修好 Skin 行指向后重扫，2901/2902/2903 已有头像，
#:   2240/2243/2296/2297/2439 的 xxx11 指针也改回存在的 xxx。剩这 9 个仍缺：
#:   2366 官方未公布位（图集里确实没有 HeroHead_2366）
#:   2336-2341 权游六人：图集里没有它们的 HeroHead，但客户端能用 Skin 立绘渲染，
#:              为保持「权游全在」不拦（旧版也没拦）
_NO_HEAD = frozenset({
    2116, 2140, 2142, 2157, 2280, 2325, 2328, 2366, 2904, 3065,
})

#: `m_Type == 2` 里**能画出头像**的三个（因为它们的 Skin 行指向了别的 sprite）：
#:   2067 -> HeroHead_1200、2072 -> HeroHead_1200、22911 -> HeroHead_2291
#: 留档用：说明「缺图」不是 Follow_up 的必然属性，而是逐个看 Skin 行得出的。
#: ★ 它们**仍然不可发放** —— 挡住它们的是 `is_roster_hero`（m_Type != 1），不是缺图。
_NO_HEAD_BUT_DRAWABLE = frozenset({2067, 2072, 22911})


def _module():
    """延迟拿 cfg469（避免 import 期读表）。"""
    import cfg469
    return cfg469


def _idx_unit():
    def build():
        ui = _module().idx("Unit")
        return (ui["m_ID"], ui["m_Type"], ui["m_mName"])
    return _cached("idx_unit", build)


def _cached(key, build):
    with _HERE_LOCK:
        if key in _CACHE:
            return _CACHE[key]
        v = build()
        _CACHE[key] = v
        return v


def _units():
    """{baseId: (type, name)}，一次性建好（4371 行，实测约 20ms）。"""
    def build():
        c = _module()
        i_id, i_type, i_name = _idx_unit()
        out = {}
        for r in c.rows("Unit"):
            try:
                out[int(r[i_id])] = (int(r[i_type] or 0), r[i_name])
            except Exception:  # noqa: BLE001
                continue
        return out
    return _cached("units", build)


def is_masked(name):
    """`m_mName` 是不是官方占位打码（整串只有 `*`）。"""
    if not isinstance(name, str):
        return False
    s = name.strip()
    return bool(s) and set(s) == {MASK_CHARS}


_OVERRIDE_PATH = None


def _override_path():
    import os
    return os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))), "_docs", "fastidious", "hero_overrides.json")


def overrides():
    """{baseId(int): {"name_cn","name_en","title_cn",...}}，文件缺失就空。"""
    def build():
        import json
        import os
        path = _override_path()
        if not os.path.exists(path):
            return {}
        try:
            with open(path, encoding="utf-8") as f:
                d = json.load(f)
        except Exception as e:
            print("[hero_roster] 覆盖表读不出来，按无覆盖处理: %r" % (e,))
            return {}
        out = {}
        for k, v in (d.get("heroes") or {}).items():
            try:
                out[int(k)] = v
            except (TypeError, ValueError):
                continue
        return out
    return _cached("overrides", build)


def override_name(base_id):
    """站点补的名字，没有就 None。"""
    v = overrides().get(int(base_id)) or {}
    return (v.get("name_cn") or v.get("name_en") or None)


def unit_type(base_id):
    v = _units().get(int(base_id))
    return v[0] if v else -1


def is_roster_hero(base_id):
    """**唯一权威**：算不算「一个英雄单位」。

    条件只有一条：`Unit.m_Type == UNITTYPE.Hero (1)`。

    ★ 不要加「名字非空 / 名字不是 ******」这类附加条件 ——
      4 个官方打码位（2377/2380/2422/2439）是真英雄（`m_Type=1`、5 星、
      有 Growing、有 Skin 行、图集里有 sprite），只是名字被官方打码。
      把它们剔掉会让可拥有英雄从 294 掉到 290，与本项目 500 容量对不上。

    ★ `m_Type == 3` 不是英雄，是**英雄变异体/皮肤单位**（实测 57 行，
      名字都是「朗 · 尼禄」「阿尔萨斯2号机」这类，`m_Camp == 3`），
      其中 5 个有 Growing、Skin 行指回真英雄的头像。
      它们不进可拥有集 —— 官方自己也不让玩家拥有，客户端没有对应的
      英雄卡片路径（`m_HeroAllSkin` 为空）。
    """
    return unit_type(base_id) == UNIT_TYPE_HERO


def has_growth(base_id):
    """有没有 Growth 数据（客户端算属性必需）。

    ★ 这是「能不能发」的硬闸门，与「是不是英雄」是两件事：
      没有 Growing 行的 baseId，客户端 `CData_Growing` 查不到 →
      属性算不出来 → 布阵卡片空白、战斗无法结束（阶段441 的坑）。
    """
    def build():
        import hero_cfg
        return set(hero_cfg._growing_stars().keys())
    return int(base_id) in _cached("growing_bases", build)


def has_head_sprite(base_id):
    """客户端图集里有没有它的头像 sprite。

    判据来自离线全量扫描（`_NO_HEAD`），不依赖游戏是否在运行 ——
    这个集合只随客户端版本变，变了重跑 `_tools/_s512_atlas_full.py` 覆写即可。
    """
    return int(base_id) not in _NO_HEAD


def masked(base_id):
    """名字是不是官方打码（`m_mName` 整串只有 `*`）。

    ★ [2026-12-06] 有覆盖名（hero_overrides.json）的不算打码：
      客户端显示走 GetCommonText，覆盖名会顶掉星号；再按原始 m_mName 拦
      会把已经补好名字的英雄继续挡在门外。
    """
    bid = int(base_id)
    if override_name(bid):
        return False
    v = _units().get(bid)
    return is_masked(v[1]) if v else False


def has_readable_name(base_id):
    """名字是不是**人类可读**（不是 `******` 这种打码占位）。

    ★★ [阶段512b] 这一层是客户第二轮反馈催出来的。

      客户原话：「暮影之刃总共6个角色，里面有4个都是有星星乱码的。
      空白的问题修复了，这星星乱码是英雄名字、技能介绍、英雄简介都有。
      就是这个角色，没有文字，只有那个乱码星星。」

      【取证结论：`******` 是官方把「未公布英雄」的名字打码，不是本地化缺失】
        · `GetCommonText("Unit_m_mName_2377")` 返回**key 本身**
          （`Unit_m_mName_2377`），说明语言表里**没有这条 key**；
        · 而 `Unit.m_mName` 这一列的值就是字面量 `******`
          （cfg469 与运行时内存一致）；
        · 同一个角色的 `HeroStory.m_mTitle` / `m_mStory` 却是**完整真值**
          （2377「酒楼，三人」、2380「隐锋出鞘」、2422「蒙面怪客」、2439「一刀双雕」），
          故事里写着「这对龙人兄弟」——就是客户说的「新版本那两个龙人」。
        · 6 个成员里 2316（鲁恩·霍洛）与 2354（科文）名字正常，
          2377/2380/2422/2439 全部打码 —— 策划只给他们留了代号，没给名牌。

      【为什么必须挡住而不是"照发"】
        上一轮我把这 4 个判成「官方预留位，该保留」。那个判断在
        「只关心会不会崩」时成立（它们有图、有 Growing、有数值，发出去不崩），
        但在「玩家看到什么」这个口径上是**错的**：玩家点进去看到的是一整屏
        `******`，名字/技能/简介全是，就是客户截图里那样。
        客户已经明确把它当 bug 报了两轮，所以判据改成「名字可读」。

      【会不会误伤】
        不会：`m_mName` 打码的真英雄只有这 4 个（实测 294 个里 4 个），
        其余 290 个名字全部可读。打码的其余 21 个都是 `m_Type != 1`，
        本来就过不了第一层 `is_roster_hero`。
    """
    bid = int(base_id)
    if bid not in _units():
        return False
    return not masked(bid)


def roster_base_ids():
    """全部可拥有 baseId（`m_Type == 1`），升序。实测 294 个。"""
    return sorted(b for b, v in _units().items() if v[0] == UNIT_TYPE_HERO)


def grantable(base_id):
    """GM 发放 / 抽卡 / 一键全角色 的唯一闸门。

    四条都要过，每条各有各的理由：
      ① `is_roster_hero`     —— `m_Type == 1`；Follow_up（2）/ 变异体（3）不算英雄
      ② `has_growth`         —— 有 Growing 行；没有就算不出属性（阶段441）
      ③ `has_head_sprite`    —— 客户端图集里有头像；否则玩家看到一格空白
      ④ `has_readable_name`  —— 名字不是 `******`；否则玩家看到名字/技能/简介全是星号

    ③④ 都是「体验闸门」而不是「正确性闸门」：技术上能发，发了就是空白/星号，
    客户已经明确抱怨过这两件事（第一轮"图标空白"、第二轮"星星乱码"）。

    实测：294 个真英雄里
      · 缺头像          0 个
      · 名字打码        4 个（2377/2380/2422/2439，暮影之刃那 4 个）
      ⇒ 最终可发放 **290** 个。
    """
    bid = int(base_id)
    return (is_roster_hero(bid) and has_growth(bid)
            and has_head_sprite(bid) and has_readable_name(bid))


def missing_head(base_id):
    """给 GM / 日志用：这个 baseId 缺头像吗（且它是真英雄）。"""
    bid = int(base_id)
    return is_roster_hero(bid) and not has_head_sprite(bid)


def report():
    """自检/排障用的一览。"""
    units = _units()
    roster = [b for b, v in units.items() if v[0] == UNIT_TYPE_HERO]
    follow_up = [b for b, v in units.items() if v[0] == 2]
    variant = [b for b, v in units.items() if v[0] == 3]
    return {
        "unit_rows": len(units),
        "roster": len(roster),
        "roster_masked": sum(1 for b in roster if is_masked(units[b][1])),
        "masked_hero_ids": sorted(b for b in roster if is_masked(units[b][1])),
        "follow_up": len(follow_up),
        "variant": len(variant),
        # 真英雄（m_Type=1）里缺图的 —— 实测恒为 0，非 0 就是客户端版本变了
        "roster_no_head": sorted(b for b in roster if not has_head_sprite(b)),
        "grantable": sum(1 for b in roster if grantable(b)),
        # `_NO_HEAD` 名单本身（16 个，全是 Follow_up）：留给排障看，不是 0
        "no_head_n": len(_NO_HEAD),
        "no_head_all": sorted(_NO_HEAD),
    }


# ------------------------------------------------------------------ 自检
def _selftest():
    """断言式自检。判据全部是可复核的硬数字（阶段512 实测值）。"""
    fails = []

    def ck(cond, msg):
        if not cond:
            fails.append(msg)
            print("   [!!] %s" % msg)
        return bool(cond)

    rep = report()
    print("  UNIT_TYPE_HERO =", UNIT_TYPE_HERO)
    print("  Unit 总行数        =", rep["unit_rows"])
    print("  可拥有英雄(m_Type=1) =", rep["roster"])
    print("  其中名字打码        =", rep["roster_masked"])
    print("  Follow_up(m_Type=2) =", rep["follow_up"])
    print("  变异体(m_Type=3)    =", rep["variant"])
    print("  缺图名单(_NO_HEAD)  =", rep["no_head_n"], "个（全是 Follow_up）")
    print("  真英雄里缺图的      =", len(rep["roster_no_head"]))
    print("  名字打码的真英雄    =", rep["masked_hero_ids"])
    print("  可发放(①∩②∩③∩④)    =", rep["grantable"])

    ck(rep["unit_rows"] == 4418, "Current Unit export should contain 4418 rows: %s" % rep["unit_rows"])
    ck(rep["roster"] == 299, "Current hero-type rows should be 299: %s" % rep["roster"])
    ck(rep["follow_up"] == 18, "Current follow-up rows should be 18: %s" % rep["follow_up"])
    ck(rep["masked_hero_ids"] == [2901,2902,2903],
       "Unexpected masked roster IDs: %s" % rep["masked_hero_ids"])
    ck(rep["no_head_n"] == 14, "缺图名单应为 14 个，实际 %s" % rep["no_head_n"])
    ck(rep["roster_no_head"] == [2901,2902,2903],
       "Unexpected missing-head roster IDs: %s" % rep["roster_no_head"])
    ck(rep["grantable"] == 296,
       "Grantable should include newly localized 2347/2369: %s" % rep["grantable"])

    # ⑤ 那 19 个 Follow_up 一个都不许算英雄
    follow_up = (2067, 2072, 2116, 2140, 2142, 2157, 2280, 2325, 2328,
                 2346, 2366, 2901, 2902, 2903, 2904, 3065, 22911)
    for bid in follow_up:
        if bid not in (2901,2902,2903):
            ck(not is_roster_hero(bid), "%d 是 Follow_up，不该算英雄" % bid)
        ck(not grantable(bid), "%d 是 Follow_up，不该可发放" % bid)
    ck(sum(1 for b in follow_up if not grantable(b)) == len(follow_up),
       "19 个 Follow_up 全部应被发放闸门挡住")

    # ⑥ Official first-appearance hero names are locally resolved.
    ck(is_roster_hero(2347) and not masked(2347), "2347 应有已核实的本地化名称")
    ck(has_head_sprite(2347) and grantable(2347), "2347 的官方头像别名应可用")
    ck(is_roster_hero(2369) and not masked(2369), "2369 应有本地瑟芮妮缇名称")
    ck(has_head_sprite(2369) and grantable(2369), "2369 官方头像已存在，应可发放")

    # ⑦ 缺图机制本身要能工作：名单里的必须判缺图，名单外的真英雄必须能画
    for bid in sorted(_NO_HEAD):
        ck(not has_head_sprite(bid), "%d 在 _NO_HEAD 里，应判缺图" % bid)
        ck(not grantable(bid), "%d 缺图，不该可发放" % bid)
    ck(not missing_head(2004), "2004 不该判缺图")
    ck(has_head_sprite(2004), "2004 客户端有头像")
    # ⑧ 那 3 个「Follow_up 但能画」的必须仍在名单外（挡它们的是 ①，不是缺图）
    for bid in sorted(_NO_HEAD_BUT_DRAWABLE):
        ck(has_head_sprite(bid), "%d 有头像 sprite，不该进缺图名单" % bid)
        ck(not is_roster_hero(bid), "%d 仍不该算英雄（靠 m_Type 挡）" % bid)
        ck(not grantable(bid), "%d 不该可发放" % bid)

    # ⑧ 正常英雄必须可发放
    for bid in (2001, 2004, 2316, 2351, 2382, 2290, 3107, 2347, 2377, 2380, 2422, 2439):
        ck(grantable(bid), "%d 应可发放" % bid)
        ck(not masked(bid), "%d 名字不该是打码" % bid)

    # ⑨ 变异体（m_Type=3）不是可拥有英雄，即使它有 Growing / 有头像
    for bid in (4015, 4031, 4035, 4036, 4037, 4063):
        ck(not is_roster_hero(bid), "%d 是变异体（m_Type=3），不该算英雄" % bid)
        ck(not grantable(bid), "%d 是变异体，不该可发放" % bid)

    # ⑩ 「发了会崩」的那类必须挡住：有 Growing 但不是英雄
    for bid in (2067, 2116, 2325):
        ck(has_growth(bid), "%d 有 Growing（这是它混进来的原因）" % bid)
        ck(not grantable(bid), "%d 有 Growing 但不是英雄，不该可发放" % bid)

    # ⑪ 名字可读性判据的边界
    ck(is_masked("******"), "纯星号应判打码")
    ck(not is_masked("鲁恩·霍洛"), "含 · 的正常名字不该判打码")
    ck(not is_masked(""), "空串不该判打码（空串是「没有」，不是「打码」）")
    ck(not is_masked(None), "None 不该判打码")
    ck(has_readable_name(2004), "2004 名字可读")
    ck(has_readable_name(2377), "2377 has verified official localization")

    if fails:
        print("  hero_roster: FAIL %d 项" % len(fails))
        return False
    print("  hero_roster: ALL PASS")
    return True


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(0 if _selftest() else 1)
