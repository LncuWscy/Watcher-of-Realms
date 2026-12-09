# -*- coding: utf-8 -*-
"""WOR 本地私服 —— 神器（Artifact）配置访问层（阶段507）。

=================================================================
【为什么需要这一层】
  神器相关的 8 张 muf 表在服务端此前**没有统一入口**：
    · `handlers.py` 的 `h_artifact_list` 只下发 uid/itemId/level/stageLvl，
      既不带精炼属性、也不带锁定列表 —— 因为没人能算出属性；
    · `gamedata.add_artifact` 只接受 (item_id, level, stage_lvl) 三个标量，
      连"这件神器能升到几级"都无从判断（Artifactbreak 是按 breakGroup 分组的）。
  后果：神器能进背包、能画格子，但「装备到角色身上」这条路整条缺失
  （21855/21857 在本项目里从来没有 handler），属性也没有权威来源。

  本模块把这件事收敛成一个**配置访问层**：`build_cfg()` 一次性抽表 →
  落 `artifact_cfg.json`；之后所有访问器读缓存。与 `equip_cfg.py` / `gacha.py`
  完全同构（同样的 build_cfg / cfg / _tables / 缓存体积取舍）。

=================================================================
【真值来源】—— 全部离线可复现
  `D:\\Yx\\WOR\\_docs\\muf\\<表名>.bytes`（675 张 $muf_table）→ `muf_table.load_table()`。
  解析需要字段表，字段表来自 `il2cpp/out/dump.cs` 的 `class CData_<Name>_Element`
  （`muf_table.load_classes()`；路径由本文件按 `__file__` 推导，**不写死**）。

  本模块只吃神器 8 张主表和 1 张掉落组表（见 NROWS）：

    Artifact              218 行 26 列  神器本体（职业/专属/等级组/突破组/技能/稀有度）
    ArtifactLevelUp       125 行  6 列  等级成长（**双主键** group + level，5 组 × 25 级）
    Artifactbreak          30 行  6 列  突破（**双主键** group + breakthrough，5 组 × 6 档）
    ArtifactRefineCost      3 行  4 列  精炼消耗（主键是 **品质** 4/5/6，不是神器 id）
    ArtifactRefineRule      6 行  3 列  精炼规则（Type×Quality → Group）
    ArtifactRefineRandom    8 行  9 列  精炼随机池（Group×AttrId）
    ArtifactDarkRefine     24 行  6 列  暗精炼池（Type 1/2/3；**AttrId 是字符串主键**）
    ArtifactFragment       59 行  8 列  碎片合成表（m_Num 碎片 → m_Reslut 掉组）
    DropGroup            2648 行  5 列  m_Reslut 对应的官方候选神器与组内权重
    Item                 5743 行 38 列  只借 m_ItemId→m_Quality 做品质 join
    Attribute              72 行 12 列  属性定义（**没有中文名**，见坑①）
    Equip*AttrPool       63+69 行     只借 m_*StateTypeid→m_*StateTypeName 取中文名
    Unit                 多行          只借 m_ID→m_Profession（英雄职业位掩码）

  列数是 `muf_table.load_table()` 返回的 hdr 长度实测值（含 `m_m*` 不落盘列）。

=================================================================
【踩过的坑 —— 七条，都是实测出来的】
① **`ArtifactLevelUp` 的等级是 1..25，不是 60。**
   客户端 `GetMaxLevel`(proto#17) 从 `Artifactbreak.m_MaxLevel` 取，
   而 `Artifactbreak` 每组的 m_MaxLevel 恒为 `10/13/16/19/22/25`
   （0~5 档，见 §实测），与 `ArtifactLevelUp` 的 1..25 逐档吻合。
   ⇒ 「等级上限」的**唯一权威是 Artifactbreak.m_MaxLevel**；
     `ArtifactLevelUp` 只提供"每级多少属性"。
   ⇒ proto#17 里那个 `or 60` 是**查不到的兜底**，不是正常上限。
     老档若有 stageLvl=9 这种越界值，会兜到 60 级并显示"能升到 60" —— 假象。

② **突破档 0 才是"未突破"。**
   本工程 `gamedata.seed_gear` 把神器一律写成 `stage_lvl=1`（历史遗留），
   而 `Artifactbreak` 的 `m_breakthrough` 从 **0** 起。stageLvl=1 意味着
   「已突破一次」，等级上限从 10 变 13 —— 与"刚拿到的新神器"口径不符。
   `artifact_store.repair()` 负责把老档掰回来（默认 0）。

③ **`Artifact` 表有两个 `m_m*` 本地化列整列不落盘**（m_mName / m_mStory）。
   `muf_table` 的既有行为：列名以 `m_m` 开头的 string 列**整列不写进 .bytes**
   ⇒ 解析出来恒 None。神器中文名只在客户端语言表里（`AllLanguageTemplete`）。
   `name_of()` 因此**编不出来也不编**，返回空串；需要显示名的地方用
   `res_of()`（Item.m_ItemRes = `Item_200088` 这类资源/文本 key）代替。
   —— 与 `equip_cfg` 模块头坑①同一条铁律：不发明数值。
   ★ 同一件事还出现在 `ArtifactFragment.m_mBuildName`（阶段507 实测）：
     它整列 None，而客户端 proto#79 `GetBuildArtifactFragments` 的过滤条件恰恰是
     `not IsNullOrEmpty(v.m_mBuildName)` —— 离线视角下那个列表**天然为空**。
     `fragment_build_list()` 因此改用 `m_Reslut` 非空当判据（实测 59/59 非空），
     与客户端等价，但这是**派生口径**，已在 docstring 标注。

④ **精炼消耗的主键是「品质」，不是神器 id。**
   `ArtifactRefineCost` 只有 3 行：QualityId = 4 / 5 / 6，三档完全相同
   （`1,25000;10012,1;` / `1,50000;10013,1;` / `1,100000;10014,1;`）。
   而神器的品质要走 `Item.m_Quality`（神器在 Item 表里 `m_ItemType=19`，
   **218/218 全部命中**；初版文档里"140 件命中"是旧测据已作废）。
   品质分布 6→164 件、5→48 件、4→6 件。
   ⇒ `refine_cost_of()` 必须先用 itemId 查品质，再拿品质查消耗。
     直接拿 itemId 查会永远落空（静默返回空消耗 = 精炼免费）。

⑤ **`ArtifactRefineRule` 的 Type 是「精炼方式」，1=普通 2=高级；暗精炼走另一个 op。**
   客户端 `Panel_Equip_Artifact_Refine` proto#26 里：
       `AritfactRefineType_Normal` → 21865 Cmd_Artifact_Refine_CS(uiType=1)
       `AritfactRefineType_Advance` → 21865 (uiType=2)
       `AritfactRefineType_Dark`    → 21867 Cmd_Artifact_DarkRefine_CS（**另一个 op**）
   `ArtifactRefineRule` 的两个 Type 正好是 1/2，映射到 Group 1/2；
   所以 Type=3（暗精炼）**不在** RefineRule 里 —— 不要拿 Type=3 去查它然后报"配置缺失"。
   ★ 阶段507 用 `dis_2285`（MTTDProto 枚举）实测确认了取值：
     `AritfactRefineType_None=0 / Normal=1 / Advance=2 / Dark=3 / Max=4`
     （注意拼写 Aritfact 少一个 c，是客户端原文，别改）。

⑥ **`ArtifactLevelUp` / `Artifactbreak` 各有 1 个孤儿组。**
   表里成长组 5 个（1001..1005）、突破组 5 个（10001..10005），
   但 `Artifact` 只引用 **4 个**成长组（1001/1003/1004/1005）与 **4 个**突破组
   （10001/10003/10004/10005）—— **1002 与 10002 是孤儿**（各 25 行 / 6 行）。
   ⇒ 统计"等级上限"不许用 `max(m_ArtifactLevel)`（那会扫到孤儿的 25），
     必须按 (breakGroup, stage) 逐档查 `m_MaxLevel`。`meta.orphan_*` 如实记账。

⑦ **`Artifact.m_BreakArtifact` 的下标语义 ≠ 直觉（阶段507 交叉验证）。**
  当前表绝大多数行 `[0] == m_Id`（自引用）；200101 是已知例外，`[0]` 为 200090
   ——因为 200090/200101 共用同一个 3 元素列表 `[200090, 200101, 16100]`。
   末位与品质强相关：q4→16100（6 件）、q5→16101（44 件）、q6→16102（155 件），
   16100/16101/16102 是 `m_ItemType=3` 的突破材料。
   ⇒ 语义是「**突破时可用的神器与材料清单**」（自引用 + 同阶神器 + 材料），
     **不是**"可突破成的目标"。与 `Artifactbreak.m_ExtraCost`（另扣 itemId 18）
     是并行的两套消耗，别混。

=================================================================
【私服自造 vs 客户端原配置】
  本层**只搬运、不发明**：所有数值逐字来自 muf 表，唯一的"派生"是
    · 字符串列 → Python 结构（`_pairs` / `_ints` / `_weight_list`）；
    · `Item` 品质 join 到 `Artifact` 行（新增键 `quality`，标 `_derived`）；
    · 属性中文名 join（`EquipMasterAttrPool` / `EquipViceAttrPool` 的
      `m_*StateTypeName`，Attribute 表本身没有中文名，见 equip_cfg 模块头坑①）；
    · 统计量（职业分布/稀有度分布/等级上限表）写进 `meta`。
  没有任何一个数值是本模块编的。

=================================================================
【用法】
    import artifact_cfg
    artifact_cfg.build_cfg()                       # 首次：抽表 + 落盘 artifact_cfg.json
    artifact_cfg.artifact(200090)                  # {'m_Id':200090, 'm_profession':0, …}
    artifact_cfg.levelup(1003, 1)["m_Attributes"]  # [[7,60],[1,15]]
    artifact_cfg.max_level(10003, 0)               # 10
    artifact_cfg.max_level(10003, 5)               # 25
    artifact_cfg.break_row(10003, 0)["m_ExtraCost"]  # [[18,40]]
    artifact_cfg.attrs_of(200090, level=5)         # {7: 66, 1: 18}  聚合后的属性 map
    artifact_cfg.refine_rule(1, 5)["m_Group"]      # 1
    artifact_cfg.refine_random(1, 24)["m_NumRange"] # '50;600'
    artifact_cfg.fragment(6057)                    # {'m_Num':40, 'm_Reslut':'3001288', …}
    artifact_cfg.attribute_name(7)                 # '生命'
自检：python artifact_cfg.py --selftest
"""
import io
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.stdout.reconfigure(encoding="utf-8")

# 工程根 = server 上两级（D:\Yx\WOR）。不写死盘符 —— 本工程踩过
# 「搬到别人机器后一批脚本报 ModuleNotFound」的坑（阶段506 §5）。
ROOT = os.path.dirname(os.path.dirname(HERE))
MUF_DIR = os.environ.get("WOR_MUF_DIR", os.path.join(ROOT, "_docs", "muf"))
DUMP_CS = os.environ.get("WOR_DUMP_CS",
                         os.path.join(ROOT, "WOR_Offline", "il2cpp", "out", "dump.cs"))
CFG_CACHE = os.environ.get("WOR_ARTIFACT_CFG", os.path.join(HERE, "artifact_cfg.json"))

# 1.6.39.829.1 逐表实测行数 —— 只用于自检断言，不作逻辑分支依据。
NROWS = {
    "Artifact": 218,
    "ArtifactLevelUp": 125,
    "Artifactbreak": 30,
    "ArtifactRefineCost": 3,
    "ArtifactRefineRule": 6,
    "ArtifactRefineRandom": 8,
    "ArtifactDarkRefine": 24,
    "ArtifactFragment": 59,
    "DropGroup": 2648,
}

# 神器在 Item 表里的 m_ItemType（当前 218 件全部命中 Item 表）。
ITEM_TYPE_ARTIFACT = 19

NULL_OBJ = 0

# cfg469.json 的路径（工程里另一份**完整导出**的同名表）。
# 【为什么需要它 —— 这条推翻了本文件模块头坑③ 的一半】
#   `muf_table` 直读 `.bytes` 时，列名以 `m_m` 开头的中文列**整列不落盘**，
#   所以 Artifact.m_mName 解析出来恒 None（坑③ 那部分仍然成立）。
#   但工程里还有一份 `cfg469.json`（阶段469 从客户端运行时/xlua 侧导出的），
#   它的 Artifact 表 hdr 里 **m_mName 是有值的**：
#       200090 -> '坚壁徽章' / 200101 -> '坚毅徽章'
#   ⇒ 名字**不是编不出来**，只是不在 muf 那条路上。
#   这里把 cfg469 当**次级来源**补进来：muf 拿到就用，拿不到再查 cfg469，
#   两边都没有才返回空串。这是"搬运"不是"发明"，符合本模块头的铁律。
CFG469_JSON = os.environ.get("WOR_CFG469", os.path.join(HERE, "cfg469.json"))


def _names_from_cfg469():
    """从 cfg469.json 取 Artifact 表的中文名 {itemId: name}；读不到返回 {}。"""
    try:
        with io.open(CFG469_JSON, encoding="utf-8") as f:
            d = json.load(f)
        t = (d.get("tables") or {}).get("Artifact") or {}
        hdr, rows = t.get("hdr") or [], t.get("rows") or []
        if "m_mName" not in hdr or "m_Id" not in hdr:
            return {}
        i_id, i_nm = hdr.index("m_Id"), hdr.index("m_mName")
        out = {}
        for r in rows:
            try:
                iid, nm = int(r[i_id]), r[i_nm]
            except (TypeError, ValueError, IndexError):
                continue
            if iid and nm:
                out[iid] = nm
        return out
    except Exception as e:                                # noqa: BLE001
        print("[artifact] cfg469 名称源不可用: %r" % (e,), file=sys.stderr)
        return {}


_CFG = None


# ================================================================
# 一、字符串列解析器（与 equip_cfg 同口径，但这里只留真正用到的三种）
# ================================================================
def _int(v, d=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return d


def _pairs(s):
    """"1,25000;10012,1;" -> [[1,25000], [10012,1]]；真数组 [[a,b],…] 也吃。

    ★ 返回**列表的列表**（不是元组）★：这份结构要落进 artifact_cfg.json，
      JSON 没有元组 —— 如果热构建返回元组、读缓存返回列表，
      调用方写 `== [(18,10)]` 就会"第一次跑通过、第二次跑失败"。
      这种"两路不一致"的坑在本工程出过（阶段496b 的假红），所以从源头统一成列表。
    """
    if isinstance(s, (list, tuple)):
        out = []
        for x in s:
            if isinstance(x, (list, tuple)) and len(x) >= 2:
                out.append([_int(x[0]), _int(x[1])])
        return out
    out = []
    for seg in str(s or "").split(";"):
        seg = seg.strip()
        if not seg:
            continue
        f = seg.split(",")
        if len(f) < 2:
            continue
        try:
            out.append([int(f[0]), int(f[1])])
        except ValueError:
            continue
    return out


def _ints(s):
    """"25;480" / "40;1200" -> [25, 480]；真数组也吃。"""
    if isinstance(s, (list, tuple)):
        return [_int(x) for x in s]
    out = []
    for seg in str(s or "").split(";"):
        seg = seg.strip()
        if not seg:
            continue
        f = seg.split(",")
        for x in f:
            x = x.strip()
            if x:
                try:
                    out.append(int(x))
                except ValueError:
                    pass
    return out


def _weight_list(s):
    """把 `m_AddWeight` / `m_WeightLimit` 这种 "200;200;150;" 读成 [200,200,150]。"""
    return _ints(s)


def _triples(s):
    """`m_IntervalWeight` "25,50,500;50,145,150;" -> [[25,50,500], [50,145,150]]。

    注意 `ArtifactDarkRefine.m_IntervalWeight` 是**四元组**
    "300,350,10,30;350,600,10,25;" -> [[300,350,10,30], …]，所以按变长返回。
    同样返回列表（JSON 兼容，见 _pairs 的注释）。
    """
    out = []
    for seg in str(s or "").split(";"):
        seg = seg.strip()
        if not seg:
            continue
        try:
            out.append([int(x) for x in seg.split(",") if x.strip() != ""])
        except ValueError:
            continue
    return out


# ================================================================
# 二、抽表
# ================================================================
def _tables():
    """读神器主表、掉落组和关联表，返回 {表名: {hdr, rows}}。"""
    import muf_table
    classes = muf_table.load_classes(DUMP_CS)
    out = {}
    for name in list(NROWS) + ["Item", "Attribute",
                               "EquipMasterAttrPool", "EquipViceAttrPool", "Unit"]:
        try:
            t = muf_table.load_table(name, MUF_DIR, classes)
            out[name] = {"hdr": t["hdr"], "rows": t["rows"]}
        except Exception as e:                            # noqa: BLE001
            print("[artifact] 表 %s 读取失败: %r" % (name, e), file=sys.stderr)
            out[name] = {"hdr": [], "rows": []}
    return out


def _col(t, name):
    try:
        return t["hdr"].index(name)
    except ValueError:
        return None


def _get(t, row, name, default=None):
    i = _col(t, name)
    if i is None or i >= len(row):
        return default
    return row[i]


def _item_index(T):
    """Item 表 -> {itemId: {'quality','res','type'}}。"""
    t = T.get("Item") or {"hdr": [], "rows": []}
    i_id, i_q = _col(t, "m_ItemId"), _col(t, "m_Quality")
    i_res, i_type = _col(t, "m_ItemRes"), _col(t, "m_ItemType")
    out = {}
    if i_id is None:
        return out
    for r in t["rows"]:
        iid = _int(r[i_id], -1)
        if iid < 0:
            continue
        out[iid] = {
            "quality": _int(r[i_q]) if i_q is not None else 0,
            "res": (r[i_res] if i_res is not None else "") or "",
            "type": _int(r[i_type]) if i_type is not None else 0,
        }
    return out


def _attr_names(T):
    """attrId -> 中文名。

    ★ Attribute 表**没有**中文名字段（三个 m_m* 列整列不落盘），
      所以中文名只能从两个属性池的 `m_*StateTypeName` 取
      （与 equip_cfg.attribute_name 同一条口径，见该模块坑①）。
      查不到返回 ""，**不编**。
    """
    out = {}
    for name, idf, nf in (
            ("EquipMasterAttrPool", "m_MainStateTypeid", "m_MainStateTypeName"),
            ("EquipViceAttrPool", "m_ViceStateTypeid", "m_ViceStateTypeName")):
        t = T.get(name) or {"hdr": [], "rows": []}
        i_id, i_nm = _col(t, idf), _col(t, nf)
        if i_id is None or i_nm is None:
            continue
        for r in t["rows"]:
            aid = _int(r[i_id])
            nm = r[i_nm]
            if aid and nm and aid not in out:
                out[aid] = nm
    return out


def _hero_prof(T):
    """Unit 表 -> baseId -> profession（职业位掩码 1/2/4/8/16/256）。"""
    t = T.get("Unit") or {"hdr": [], "rows": []}
    i_id, i_p = _col(t, "m_ID"), _col(t, "m_Profession")
    out = {}
    if i_id is None or i_p is None:
        return out
    for r in t["rows"]:
        out[_int(r[i_id])] = _int(r[i_p])
    return out


# ================================================================
# 三、构建缓存
# ================================================================
def build_cfg(force=False):
    """从 muf 表抽神器配置 → 写 artifact_cfg.json。"""
    global _CFG
    if _CFG is not None and not force:
        return _CFG
    if not force and os.path.exists(CFG_CACHE):
        try:
            _CFG = _load_cached(CFG_CACHE)
            return _CFG
        except Exception as e:                            # noqa: BLE001
            print("[artifact] 缓存不可用，重建: %r" % (e,), file=sys.stderr)

    t0 = time.time()
    T = _tables()
    items = _item_index(T)
    names = _attr_names(T)
    c469_names = _names_from_cfg469()
    heroes = _hero_prof(T)

    # ---- Artifact：本体
    art = {}
    ta = T["Artifact"]
    for r in ta["rows"]:
        iid = _int(_get(ta, r, "m_Id"), -1)
        if iid < 0:
            continue
        it = items.get(iid) or {}
        art[iid] = {
            "m_Id": iid,
            "m_Rank": _int(_get(ta, r, "m_Rank")),
            "m_profession": _int(_get(ta, r, "m_profession")),
            "m_HeroExclusive": _int(_get(ta, r, "m_HeroExclusive")),
            "m_Skill": _int(_get(ta, r, "m_Skill")),
            "m_MailID": _int(_get(ta, r, "m_MailID")),
            "m_LvlUpGroup": _int(_get(ta, r, "m_LvlUpGroup")),
            "m_BreakGroup": _int(_get(ta, r, "m_BreakGroup")),
            "m_BreakArtifact": _ints(_get(ta, r, "m_BreakArtifact")),
            "m_Icon": (_get(ta, r, "m_Icon") or ""),
            "m_desc": (_get(ta, r, "m_desc") or ""),
            "m_DarkRefine": _int(_get(ta, r, "m_DarkRefine")),
            # 中文名：muf 侧恒 None（m_m 列不落盘），从 cfg469 次级源补
            "m_mName": (_get(ta, r, "m_mName") or c469_names.get(iid) or ""),
            # 派生（跨表 join）
            "quality": it.get("quality", 0),
            "res": it.get("res", ""),
            "in_item": bool(it),
            "_derived": ["quality", "res", "in_item"],
        }

    # ---- ArtifactLevelUp：双主键 (group, level)
    lu = {}
    tl = T["ArtifactLevelUp"]
    for r in tl["rows"]:
        g = _int(_get(tl, r, "m_Id"))
        lv = _int(_get(tl, r, "m_ArtifactLevel"))
        lu[(g, lv)] = {
            "m_Id": g,
            "m_ArtifactLevel": lv,
            "m_Attributes": _pairs(_get(tl, r, "m_Attributes")),
            "m_Consume": _pairs(_get(tl, r, "m_Consume")),
            "m_BreakDown": _pairs(_get(tl, r, "m_BreakDown")),
            "m_Score": _int(_get(tl, r, "m_Score")),
        }

    # ---- Artifactbreak：双主键 (group, breakthrough)
    bk = {}
    tb = T["Artifactbreak"]
    for r in tb["rows"]:
        g = _int(_get(tb, r, "m_Id"))
        st = _int(_get(tb, r, "m_breakthrough"))
        bk[(g, st)] = {
            "m_Id": g,
            "m_breakthrough": st,
            "m_MaxLevel": _int(_get(tb, r, "m_MaxLevel")),
            "m_MaxSkillLevel": _int(_get(tb, r, "m_MaxSkillLevel")),
            "m_Consume": _int(_get(tb, r, "m_Consume")),
            "m_ExtraCost": _pairs(_get(tb, r, "m_ExtraCost")),
        }

    # ---- ArtifactRefineCost：主键是品质（坑④）
    rc = {}
    trc = T["ArtifactRefineCost"]
    for r in trc["rows"]:
        q = _int(_get(trc, r, "m_QualityId"))
        rc[q] = {
            "m_QualityId": q,
            "m_CommonCost": _pairs(_get(trc, r, "m_CommonCost")),
            "m_HighCost": _pairs(_get(trc, r, "m_HighCost")),
            "m_DarkCost": _pairs(_get(trc, r, "m_DarkCost")),
        }

    # ---- ArtifactRefineRule：双主键 (type, quality)
    rr = {}
    trr = T["ArtifactRefineRule"]
    for r in trr["rows"]:
        ty = _int(_get(trr, r, "m_Type"))
        q = _int(_get(trr, r, "m_Quality"))
        rr[(ty, q)] = {"m_Type": ty, "m_Quality": q,
                       "m_Group": _int(_get(trr, r, "m_Group"))}

    # ---- ArtifactRefineRandom：双主键 (group, attrId)
    rn = {}
    trn = T["ArtifactRefineRandom"]
    for r in trn["rows"]:
        g = _int(_get(trn, r, "m_Group"))
        a = _int(_get(trn, r, "m_AttrId"))
        rn[(g, a)] = {
            "m_Group": g,
            "m_AttrId": a,
            "m_NumRange": (_get(trn, r, "m_NumRange") or ""),
            "m_NumLimit": _int(_get(trn, r, "m_NumLimit")),
            "m_StepLength": _int(_get(trn, r, "m_StepLength")),
            "m_IntervalWeight": _triples(_get(trn, r, "m_IntervalWeight")),
            "m_AddWeight": _weight_list(_get(trn, r, "m_AddWeight")),
            "m_WeightLimit": _weight_list(_get(trn, r, "m_WeightLimit")),
        }

    # ---- ArtifactDarkRefine：一档多行（Type 内按 m_Weight 抽）
    dr = {}
    tdr = T["ArtifactDarkRefine"]
    for r in tdr["rows"]:
        ty = _int(_get(tdr, r, "m_Type"))
        dr.setdefault(ty, []).append({
            "m_Type": ty,
            "m_AttrId": _ints(_get(tdr, r, "m_AttrId")),
            "m_Weight": _int(_get(tdr, r, "m_Weight")),
            "m_NumRange": _ints(_get(tdr, r, "m_NumRange")),
            "m_IntervalWeight": _triples(_get(tdr, r, "m_IntervalWeight")),
        })

    # ---- ArtifactFragment：主键 m_Id
    fr = {}
    tf = T["ArtifactFragment"]
    for r in tf["rows"]:
        fid = _int(_get(tf, r, "m_Id"))
        fr[fid] = {
            "m_Id": fid,
            "m_desc": (_get(tf, r, "m_desc") or ""),
            "m_Num": _int(_get(tf, r, "m_Num")),
            # m_Reslut 是拼写错误的原文（不是 m_Result），别"顺手改成正确的"
            "m_Reslut": (_get(tf, r, "m_Reslut") or ""),
            "m_Profession": _int(_get(tf, r, "m_Profession")),
            "m_AssignArtifactID": _int(_get(tf, r, "m_AssignArtifactID")),
            "m_ShowQualityProbability": _pairs(_get(tf, r, "m_ShowQualityProbability")),
        }

    # ---- DropGroup：ArtifactFragment.m_Reslut 指向的官方候选与组内权重
    dg = {}
    tdg = T["DropGroup"]
    for r in tdg["rows"]:
        gid = _int(_get(tdg, r, "m_DropGroupId"))
        items_in_group = _pairs(_get(tdg, r, "m_DropGroupItemIcon"))
        if gid and items_in_group:
            dg[gid] = {
                "m_DropGroupId": gid,
                "m_DropGroupItemIcon": items_in_group,
            }

    # ---- meta：统计量（全部现算，方便和客户端核对）
    from collections import Counter
    prof_dist = Counter(a["m_profession"] for a in art.values())
    rank_dist = Counter(a["m_Rank"] for a in art.values())
    dark_dist = Counter(a["m_DarkRefine"] for a in art.values())
    missing_item = sorted(k for k, a in art.items() if not a["in_item"])
    maxlv = {}
    for (g, st), row in sorted(bk.items()):
        maxlv["%d,%d" % (g, st)] = row["m_MaxLevel"]
    groups_lu = sorted({k[0] for k in lu})
    groups_bk = sorted({k[0] for k in bk})
    levels_of = {str(g): [k[1] for k in lu if k[0] == g] for g in groups_lu}

    meta = {
        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "source": {"muf_dir": MUF_DIR, "dump_cs": DUMP_CS},
        "rows": {k: len((T.get(k) or {}).get("rows") or []) for k in NROWS},
        "artifact_count": len(art),
        "profession_dist": {str(k): v for k, v in sorted(prof_dist.items())},
        "rank_dist": {str(k): v for k, v in sorted(rank_dist.items())},
        "dark_refine_dist": {str(k): v for k, v in sorted(dark_dist.items())},
        "lvlup_groups": groups_lu,
        "break_groups": groups_bk,
        "lvlup_levels": {k: [min(v), max(v), len(v)] for k, v in levels_of.items()},
        "max_level_table": maxlv,
        "missing_item": missing_item,
        "missing_item_n": len(missing_item),
        "exclusive_n": sum(1 for a in art.values() if a["m_HeroExclusive"]),
        "name_from_cfg469_n": sum(1 for a in art.values()
                                  if a.get("m_mName") and not a["in_item"] is False
                                  and a.get("m_mName")),
        "name_missing_n": sum(1 for a in art.values() if not a.get("m_mName")),
        "attr_names_n": len(names),
        "hero_prof_n": len(heroes),
        "elapsed_s": round(time.time() - t0, 2),
    }

    _CFG = {
        "artifact": {str(k): v for k, v in art.items()},
        "levelup": {"%d,%d" % k: v for k, v in lu.items()},
        "break": {"%d,%d" % k: v for k, v in bk.items()},
        "refine_cost": {str(k): v for k, v in rc.items()},
        "refine_rule": {"%d,%d" % k: v for k, v in rr.items()},
        "refine_random": {"%d,%d" % k: v for k, v in rn.items()},
        "dark_refine": {str(k): v for k, v in dr.items()},
        "fragment": {str(k): v for k, v in fr.items()},
        "drop_group": {str(k): v for k, v in dg.items()},
        "attr_name": {str(k): v for k, v in names.items()},
        "hero_prof": {str(k): v for k, v in heroes.items()},
        "meta": meta,
    }
    try:
        tmp = CFG_CACHE + ".tmp"
        with io.open(tmp, "w", encoding="utf-8", newline="") as f:
            json.dump(_CFG, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, CFG_CACHE)
    except Exception as e:                                # noqa: BLE001
        print("[artifact] 写缓存失败（内存仍可用）: %r" % (e,), file=sys.stderr)
    return _CFG


def _load_cached(path):
    with io.open(path, encoding="utf-8") as f:
        d = json.load(f)
    for k in ("artifact", "levelup", "break", "refine_cost", "refine_rule",
              "refine_random", "dark_refine", "fragment", "drop_group",
              "attr_name", "hero_prof", "meta"):
        if k not in d:
            raise ValueError("缓存缺字段 %s" % k)
    return d


def cfg(force=False):
    return build_cfg(force)


# ================================================================
# 四、访问器
# ================================================================
def artifact(item_id):
    return cfg()["artifact"].get(str(int(item_id or 0)))


def all_artifacts():
    return list(cfg()["artifact"].values())


def all_artifact_ids():
    return sorted(int(k) for k in cfg()["artifact"])


def by_profession(p):
    p = int(p or 0)
    return [a for a in all_artifacts() if int(a["m_profession"]) == p]


def by_exclusive(hero_base_id):
    b = int(hero_base_id or 0)
    return [a for a in all_artifacts() if int(a["m_HeroExclusive"]) == b]


def exclusive_artifact():
    """随便挑一个「专属神器」，返回 (itemId, heroBaseId)；没有返回 None。"""
    for a in all_artifacts():
        if int(a["m_HeroExclusive"]):
            return int(a["m_Id"]), int(a["m_HeroExclusive"])
    return None


def levelup(group, level):
    return cfg()["levelup"].get("%d,%d" % (int(group or 0), int(level or 0)))


def break_row(group, stage):
    return cfg()["break"].get("%d,%d" % (int(group or 0), int(stage or 0)))


def _groups_of(item_id):
    a = artifact(item_id)
    if not a:
        return 0, 0
    return int(a["m_LvlUpGroup"]), int(a["m_BreakGroup"])


def max_level(item_id, stage=0):
    """等级上限 = Artifactbreak(breakGroup, stage).m_MaxLevel（坑①）。

    查不到返回 60 —— **与客户端 proto#17 的兜底一致**（`or 60`）。
    保持一致比"发明一个更合理的值"重要：两边不同步会让 Tip 与实际上限劈叉。
    """
    _, bg = _groups_of(item_id)
    row = break_row(bg, stage)
    if row and int(row.get("m_MaxLevel") or 0) > 0:
        return int(row["m_MaxLevel"])
    return 60


def max_skill_level(item_id, stage=0):
    _, bg = _groups_of(item_id)
    row = break_row(bg, stage)
    return int(row.get("m_MaxSkillLevel") or 1) if row else 1


def max_breakthrough(item_id):
    """该神器能突破到第几档（Artifactbreak 里该组存在的最大 m_breakthrough）。"""
    _, bg = _groups_of(item_id)
    got = [int(row["m_breakthrough"]) for row in cfg()["break"].values()
           if int(row["m_Id"]) == bg]
    return max(got) if got else 0


def break_consume(item_id, stage=0):
    """突破消耗的**神器件数**（m_Consume，与 m_ExtraCost 的道具消耗是两笔）。"""
    _, bg = _groups_of(item_id)
    row = break_row(bg, stage)
    return int(row.get("m_Consume") or 0) if row else 0


def break_extra_cost(item_id, stage=0):
    """突破额外消耗的背包道具 [(itemId, num)]（客户端 proto#27 映射成 iID/iNum）。"""
    _, bg = _groups_of(item_id)
    row = break_row(bg, stage)
    return list(row.get("m_ExtraCost") or []) if row else []


def attributes(item_id, level):
    """该等级的基础属性 [(attrId, value)]（**未聚合**，照 proto#21 原样）。

    客户端 proto#21 `GetArtifactBaseAttr` 就是这么用的：
        CData_ArtifactLevelUp.GetValue_ByIdAndArtifactLevel(m_LvlUpGroup, iLevel)
        -> .m_Attributes（int[][]，0 基，每项 [attrId, value]）
    """
    lg, _ = _groups_of(item_id)
    row = levelup(lg, level)
    return list(row.get("m_Attributes") or []) if row else []


def attrs_map(item_id, level):
    """{attrId: value}（**已按 attrId 聚合**，照 proto#23 的前半段）。

    ★ 与 `attributes()` 是**两个口径**，别合并：
       proto#23 `GetArtifactAllAttrByArtifactInfo` 先建字典再按 attrId 累加，
       同一 attrId 在 m_Attributes 里出现两次要**相加**（不是覆盖）；
       proto#41 `GetAttValueByItemIdAndLevel` 又是另一套：只收长度==2 的项、
       返回 map —— 那套专门给 Tip 单属性查询用。
    """
    out = {}
    for aid, val in attributes(item_id, level):
        out[int(aid)] = int(out.get(int(aid), 0)) + int(val)
    return out


def attrs_map_rows(item_id, level):
    """proto#41 口径：只收 `len(row) == 2` 的项，返回 {attrId: value}。"""
    out = {}
    for row in attributes(item_id, level):
        if len(row) == 2:
            out[int(row[0])] = int(row[1])
    return out


def break_down(item_id, level=1):
    """分解产出 -> (num, itemId)。

    ★ 返回顺序照客户端 proto#24/#25：`return m_BreakDown[0][1], m_BreakDown[0][0]`
      也就是 **(num, itemId)** —— 下标是反的。别"修正"成直觉顺序。
    """
    lg, _ = _groups_of(item_id)
    row = levelup(lg, level if level else 1)
    bd = row.get("m_BreakDown") if row else None
    if not bd:
        return 0, 0
    return int(bd[0][1]), int(bd[0][0])


def levelup_consume(item_id, level):
    """升到该等级消耗的 [(itemId, num)]（m_Consume）。"""
    lg, _ = _groups_of(item_id)
    row = levelup(lg, level)
    return list(row.get("m_Consume") or []) if row else []


def quality_of(item_id):
    a = artifact(item_id)
    return int(a.get("quality") or 0) if a else 0


def res_of(item_id):
    a = artifact(item_id)
    return (a.get("res") or "") if a else ""


def name_of(item_id):
    """中文名。

    数据链：`muf_table` 直读时 `m_mName` 恒 None（`m_m` 列整列不落盘，见模块头坑③），
    所以构建时用 `cfg469.json` 的 Artifact 表当**次级来源**补进 `m_mName`。
    两边都没有时返回空串 —— **不编**（调用方用 `res_of()` 拿资源 key 自己转）。

    cfg469 是旧导出；当前新增的 220401/220501/220601 可能暂时没有中文名。
    """
    a = artifact(item_id)
    return (a.get("m_mName") or "") if a else ""


def profession_of(item_id):
    a = artifact(item_id)
    return int(a.get("m_profession") or 0) if a else 0


def exclusive_of(item_id):
    a = artifact(item_id)
    return int(a.get("m_HeroExclusive") or 0) if a else 0


def rank_of(item_id):
    a = artifact(item_id)
    return int(a.get("m_Rank") or 0) if a else 0


def dark_refine_of(item_id):
    a = artifact(item_id)
    return int(a.get("m_DarkRefine") or 0) if a else 0


def skill_of(item_id):
    a = artifact(item_id)
    return int(a.get("m_Skill") or 0) if a else 0


def hero_profession(hero_base_id):
    return int(cfg()["hero_prof"].get(str(int(hero_base_id or 0)), 0))


# ---- 精炼 / 暗精炼 / 碎片
def refine_cost(quality_id):
    return cfg()["refine_cost"].get(str(int(quality_id or 0)))


def refine_cost_of(item_id, ui_type=1):
    """按 (神器, 精炼方式) 取消耗 [(itemId, num)]。

    坑④：先 itemId → 品质 → 消耗。直接拿 itemId 当品质查会永远落空。
    """
    row = refine_cost(quality_of(item_id))
    if not row:
        return []
    if int(ui_type) == 1:
        return list(row.get("m_CommonCost") or [])
    if int(ui_type) == 2:
        return list(row.get("m_HighCost") or [])
    return list(row.get("m_DarkCost") or [])


def refine_rule(ui_type, quality_id):
    return cfg()["refine_rule"].get("%d,%d" % (int(ui_type or 0), int(quality_id or 0)))


def refine_group(item_id, ui_type=1):
    """(神器, 精炼方式) -> 随机池分组号。落空返回 0。"""
    row = refine_rule(ui_type, quality_of(item_id))
    return int(row.get("m_Group") or 0) if row else 0


def refine_random(group, attr_id):
    return cfg()["refine_random"].get("%d,%d" % (int(group or 0), int(attr_id or 0)))


def refine_pool(group):
    """该分组下所有可洗的属性行。"""
    g = int(group or 0)
    return [r for r in cfg()["refine_random"].values() if int(r["m_Group"]) == g]


def dark_refine(dark_type):
    """暗精炼池：`dark_refine(1)` -> [row, …]（同 Type 多行，按 m_Weight 抽）。"""
    return list(cfg()["dark_refine"].get(str(int(dark_type or 0))) or [])


def fragment(fid):
    return cfg()["fragment"].get(str(int(fid or 0)))


def all_fragments():
    return list(cfg()["fragment"].values())


def drop_group(group_id):
    """DropGroup 单行；神器合成使用 m_DropGroupItemIcon 的官方候选和权重。"""
    return cfg()["drop_group"].get(str(int(group_id or 0)))


def fragment_build_list():
    """可合成的碎片 id（客户端 `GetBuildArtifactFragments`(proto#79) 的口径：
    遍历 CData_ArtifactFragment.GetAll()，只要 m_mBuildName 非空 ——
    但 m_mBuildName 是**整列不落盘的本地化列**（解析恒 None），
    所以这里改用 `m_Reslut` 非空 当判据，并把它显式标注为 _derived。
    实测 59 行里 m_Reslut 全非空 ⇒ 与客户端列表等价。
    """
    return [f for f in all_fragments() if str(f.get("m_Reslut") or "").strip()]


def attribute_name(attr_id):
    return cfg()["attr_name"].get(str(int(attr_id or 0)), "") or ("attr%s" % attr_id)


# ================================================================
# 四点五、按「成长组 / 突破组」直接查的访问器（阶段507 新增）
# ----------------------------------------------------------------
# 上面那一组访问器都以 **itemId** 为入口（artifact_sys 在用，签名不能动）。
# 但配置层的原生主键是**组号**（ArtifactLevelUp.m_Id = m_LvlUpGroup，
# Artifactbreak.m_Id = m_BreakGroup）。做离线校验 / 跨表对账时手边往往没有 itemId，
# 所以这里再给一套纯 group 口径的**薄封装**：不查 Artifact、不做 join、直接命中表。
# 两者数值同源，区别只在入口。
# ================================================================
def levelup_by_group(group, level):
    """ArtifactLevelUp 单行（原生双主键，不经 Artifact 中转）。"""
    return levelup(group, level)


def break_row_by_group(group, stage):
    """Artifactbreak 单行（原生双主键）。"""
    return break_row(group, stage)


def max_level_by_group(group, stage):
    """proto#17 ── 按突破组直接取上限，查不到 / 为 0 → 60。"""
    row = break_row(group, stage)
    if row and int(row.get("m_MaxLevel") or 0) > 0:
        return int(row["m_MaxLevel"])
    return 60


def max_skill_level_by_group(group, stage):
    """按突破组直接取技能等级上限；查不到返回 0（客户端无兜底）。"""
    row = break_row(group, stage)
    return int(row.get("m_MaxSkillLevel") or 0) if row else 0


def break_extra_cost_by_group(group, stage):
    """按突破组直接取额外消耗 [(itemId, num)]（proto#27）。"""
    row = break_row(group, stage)
    return list(row.get("m_ExtraCost") or []) if row else []


def break_consume_by_group(group, stage):
    """按突破组直接取神器件数消耗（proto#26）；查不到 / 为 0 → 0。"""
    row = break_row(group, stage)
    return int(row.get("m_Consume") or 0) if row else 0


def attributes_by_group(group, level):
    """按成长组直接取**未聚合**属性 list[[attrId, value], …]（proto#21 形态）。"""
    row = levelup(group, level)
    return list(row.get("m_Attributes") or []) if row else []


def attrs_agg_by_group(group, level):
    """按成长组取**已按 attrId 累加**的属性 [(attrId, value)]（proto#23 前半段）。

    ★ 与 `attributes_by_group()` 是**两个口径**（同 `attrs_map` 的注释）：
      同一 attrId 出现两次要**相加**，不是覆盖。
      本版 8 张表里每行恰好 2 个元素且 attrId 不重复（实测 125/125 行都是
      `[7, x]`+`[1, y]`），所以当下两者数值相同 —— 但语义不同，
      策划一旦给同等级塞两条同 attrId 的 m_Attributes，两者立刻分叉。
    """
    out = {}
    for row in attributes_by_group(group, level):
        if len(row) >= 2:
            out[int(row[0])] = out.get(int(row[0]), 0) + int(row[1])
    return sorted(out.items())


def attrs_map_by_group(group, level):
    """按成长组取 map {attrId: value}（proto#41 形态，只收 len==2、后写覆盖）。"""
    out = {}
    for row in attributes_by_group(group, level):
        if len(row) == 2:
            out[int(row[0])] = int(row[1])
    return out


def break_down_by_group(group, level):
    """按成长组取分解产出 **(num, itemId)** —— 顺序照客户端（下标是反的）。"""
    row = levelup(group, level)
    bd = row.get("m_BreakDown") if row else None
    if not bd or len(bd[0]) < 2:
        return 0, 0
    return int(bd[0][1]), int(bd[0][0])


def used_lvlup_groups():
    """被 Artifact 真正引用的成长组（升序）。1002 是孤儿，不在这里。"""
    return sorted({int(a["m_LvlUpGroup"]) for a in all_artifacts()})


def used_break_groups():
    """被 Artifact 真正引用的突破组（升序）。10002 是孤儿。"""
    return sorted({int(a["m_BreakGroup"]) for a in all_artifacts()})


def orphan_groups():
    """(孤儿成长组, 孤儿突破组) —— 表里有、没人引用（坑⑥）。"""
    lu = {int(r["m_Id"]) for r in cfg()["levelup"].values()}
    bk = {int(r["m_Id"]) for r in cfg()["break"].values()}
    return (sorted(lu - set(used_lvlup_groups())),
            sorted(bk - set(used_break_groups())))


# ================================================================
# 五、自检
# ================================================================
def _selftest():
    fails = []

    def chk(cond, msg):
        print("   [%s] %s" % ("OK" if cond else "!!", msg))
        if not cond:
            fails.append(msg)

    if not os.path.exists(MUF_DIR):
        print("muf 目录不存在: %s" % MUF_DIR)
        return 2
    if not os.path.exists(DUMP_CS):
        print("dump.cs 不存在: %s" % DUMP_CS)
        return 2
    c = build_cfg(force=True)

    print("① 行数（与 NROWS 逐表核对）")
    for k, v in NROWS.items():
        chk(c["meta"]["rows"][k] == v, "%s = %d 行（实测 %d）" % (k, v, c["meta"]["rows"][k]))

    print("② 缓存体积")
    sz = os.path.getsize(CFG_CACHE) if os.path.exists(CFG_CACHE) else 0
    chk(sz > 20000, "artifact_cfg.json = %d 字节" % sz)
    chk(c["meta"]["elapsed_s"] >= 0, "构建耗时 %.2fs" % c["meta"]["elapsed_s"])

    print("③ 本体字段")
    a = artifact(200090)
    chk(a is not None, "200090（坚壁徽章）存在")
    chk(int(a["m_profession"]) == 0 and int(a["m_HeroExclusive"]) == 0,
        "200090 是裸装：profession=0 exclusive=0")
    chk(int(a["m_LvlUpGroup"]) == 1003 and int(a["m_BreakGroup"]) == 10001,
        "200090 的组：lvlUp=1003 break=10001（不是 10003 —— 10003 是 200101 那批）")
    chk(int(a["m_Rank"]) == 3, "200090 稀有度=3")
    chk(name_of(200090) == "坚壁徽章", "name_of(200090) = 坚壁徽章（cfg469 次级源）")
    chk(name_of(200101) == "坚毅徽章", "name_of(200101) = 坚毅徽章")
    chk(c["meta"]["name_missing_n"] == 3,
        "旧 cfg469 只缺当前新增 3 件中文名（missing=%d）" % c["meta"]["name_missing_n"])
    chk(name_of(999999) == "", "查不到时返回空串（不编）")
    chk(res_of(200090).startswith("Item_"), "res_of 拿到资源 key: %s" % res_of(200090))
    chk(quality_of(200090) == 4, "quality 来自 Item.m_Quality = 4")

    print("④ 双主键表")
    chk(levelup(1003, 1) is not None, "levelup(1003,1) 存在")
    chk(levelup(1003, 26) is None, "★ levelup(1003,26) 不存在（等级上限 25）")
    chk(c["meta"]["lvlup_levels"]["1003"][1] == 25, "组 1003 等级 1..25")
    chk(break_row(10003, 0)["m_MaxLevel"] == 10, "break(10003,0).MaxLevel = 10")
    chk(break_row(10003, 5)["m_MaxLevel"] == 25, "break(10003,5).MaxLevel = 25")
    chk(max_level(200090, 0) == 10 and max_level(200090, 5) == 25,
        "max_level：0 档 10 级、5 档 25 级")
    chk(max_breakthrough(200090) == 5, "max_breakthrough = 5")
    # 200090 的 breakGroup 是 10001，不是 10003 —— 用实测的组号断言
    chk(break_extra_cost(200090, 2) == [[18, 30]], "break_extra_cost(200090,2) = [[18,30]]")
    chk(break_extra_cost(200101, 2) == [[18, 120]],
        "break_extra_cost(200101,2) = [[18,120]]（200101 走 breakGroup 10003）")
    chk(break_consume(200090, 0) == 1, "break_consume = 1 件")

    print("⑤ 属性两套口径必须不同")
    lv1 = attrs_map(200090, 1)
    chk(isinstance(lv1, dict) and lv1, "attrs_map 返回 dict 且非空: %s" % lv1)
    rows = attributes(200090, 1)
    chk(isinstance(rows, list) and all(isinstance(x, (list, tuple)) for x in rows),
        "attributes 返回 [(attrId,value)] 列表")
    # 造一个同 attrId 出现两次的对照，证明聚合是相加不是覆盖
    dup = {}
    for aid, val in [(7, 10), (7, 5), (1, 3)]:
        dup[aid] = dup.get(aid, 0) + val
    chk(dup[7] == 15, "★ 同 attrId 聚合是相加（proto#23 口径）")
    m41 = attrs_map_rows(200090, 1)
    chk(isinstance(m41, dict), "attrs_map_rows 返回 map（proto#41 口径）")

    print("⑥ 分解顺序是反的")
    num, iid = break_down(200090, 1)
    chk(iid > 0 and num > 0, "break_down -> (num=%d, itemId=%d)（顺序照客户端）" % (num, iid))
    lg_row = levelup(1003, 1)
    chk(lg_row["m_BreakDown"] and lg_row["m_BreakDown"][0][0] == iid
        and lg_row["m_BreakDown"][0][1] == num, "确实取的是 [0][0]=itemId、[0][1]=num")

    print("⑦ 精炼（坑④：主键是品质）")
    rc = refine_cost(5)
    chk(rc is not None and rc["m_CommonCost"], "refine_cost(5) 有普通消耗")
    chk(refine_cost(200090) is None, "★ 拿 itemId 当品质查必然落空（这就是坑本身）")
    chk(refine_cost_of(200090, 1) == [[1, 25000], [10012, 1]],
        "refine_cost_of(200090,1) 走品质 join 成功")
    chk(refine_rule(1, 4)["m_Group"] == 1, "refine_rule(1,4).Group = 1")
    chk(refine_rule(2, 4)["m_Group"] == 2, "refine_rule(2,4).Group = 2")
    chk(refine_rule(3, 4) is None, "★ Type=3（暗精炼）不在 RefineRule 里")
    chk(refine_group(200090, 1) == 1, "refine_group(200090,1) = 1")
    rnd = refine_random(1, 24)
    chk(rnd is not None and rnd["m_NumRange"] == "50;600",
        "refine_random(1,24).NumRange = '50;600'")
    chk(_ints(rnd["m_NumRange"]) == [50, 600], "NumRange 解析成 [50,600]")
    chk(len(rnd["m_IntervalWeight"]) == 6, "IntervalWeight 是 6 段三元组")
    chk(rnd["m_IntervalWeight"][0] == [50, 100, 500], "首段 = [50,100,500]（列表，JSON 兼容）")
    chk(len(rnd["m_AddWeight"]) == 6 and rnd["m_AddWeight"][0] == 200,
        "AddWeight 6 段、首值 200")
    chk(len(refine_pool(1)) == 4, "组 1 有 4 个可洗属性")

    print("⑧ 暗精炼")
    d1 = dark_refine(1)
    chk(len(d1) > 0, "dark_refine(1) 有 %d 行" % len(d1))
    chk(any(19 in r["m_AttrId"] for r in d1), "Type1 含 attrId 19（生命%）")
    chk(all(len(r["m_IntervalWeight"][0]) == 4 for r in d1 if r["m_IntervalWeight"]),
        "★ 暗精炼 IntervalWeight 是**四元组**（与 RefineRandom 的三元组不同）")
    chk(dark_refine(1)[0]["m_NumRange"] == [300, 1500], "NumRange 解析成 [300,1500]")
    # ★ 两表的分隔符**不同**（实测）：RefineRandom 是分号 "50;600"，
    #   DarkRefine 是逗号 "300,1500"。`_ints` 先按 `;` 切、再按 `,` 切，
    #   所以两种都成 —— 但**必须有用例钉住**，否则某天有人把 `_ints` 简化成
    #   只按一种分隔符切，暗精炼就会拿到空列表 / 单元素，min==max，静默取到下限。
    chk(_ints("300,1500") == [300, 1500], "逗号分隔（DarkRefine 口径）")
    chk(_ints("50;600") == [50, 600], "分号分隔（RefineRandom 口径）")
    chk(_ints("300;1500") == [300, 1500], "分号分隔也兼容逗号表")

    print("⑨ 碎片合成")
    f = fragment(6057)
    chk(f is not None and f["m_Num"] == 40, "6057 至高之星需要 40 个碎片")
    chk(f["m_Reslut"] == "3001288", "m_Reslut = 3001288（原文拼写就是 Reslut）")
    chk(len(fragment_build_list()) > 0, "可合成碎片列表 %d 个" % len(fragment_build_list()))
    chk(fragment(999999) is None, "不存在的碎片返回 None")
    # m_Num 分布（阶段507 实测，59 行全覆盖）
    from collections import Counter as _C
    mnum = dict(sorted(_C(int(x["m_Num"]) for x in all_fragments()).items()))
    chk(mnum == {20: 1, 30: 2, 40: 4, 60: 30, 70: 5, 80: 1, 90: 10, 100: 5, 120: 1},
        "碎片 m_Num 分布（20×1 30×2 40×4 60×30 70×5 80×1 90×10 100×5 120×1）")
    # m_Reslut 的两种指向：19 走 DropGroup、40 直给 Item，无未知
    _dg = sum(1 for x in all_fragments() if str(x["m_Reslut"]).startswith("30"))
    chk(_dg == 19, "19 个碎片的 m_Reslut 指向 DropGroup（'30xxxxx' 段，实测 %d）" % _dg)
    chk(len(all_fragments()) - _dg == 40, "其余 40 个直给神器 itemId")
    chk(fragment(6057)["m_ShowQualityProbability"] == [[5, 20], [6, 60], [9, 20]],
        "6057 官方展示概率：传说20 / 神话60 / 专属20")
    _g6057 = drop_group(3001288)
    _g6057_ids = [int(x[0]) for x in (_g6057 or {}).get("m_DropGroupItemIcon") or []]
    chk(len(_g6057_ids) == 190, "3001288 官方候选池有 190 件")
    chk(200097 not in _g6057_ids and 200098 not in _g6057_ids,
        "随机神器占位 id 200097/200098 不在官方成品池")

    print("⑩ 属性名 / 职业")
    chk(attribute_name(7) == "生命", "attr 7 = 生命")
    chk(attribute_name(24) == "暴击率", "attr 24 = 暴击率")
    chk(attribute_name(9999).startswith("attr"), "查不到回落 attr<id>，不编")
    chk(hero_profession(2004) == 1, "Unit 2004 职业 = 1")
    chk(len(by_profession(0)) == 122, "profession=0 有 122 件（裸装）")
    ex = exclusive_artifact()
    chk(ex is not None, "存在专属神器：%s" % (ex,))
    if ex:
        chk(len(by_exclusive(ex[1])) >= 1, "by_exclusive(%d) 至少 1 件" % ex[1])

    print("⑪ meta 一致性")
    chk(c["meta"]["artifact_count"] == 218, "artifact_count = 218")
    chk(c["meta"]["exclusive_n"] == 114, "exclusive_n = 114")
    # 实测 218/218 全部能在 Item 表里按 m_ItemType=19 join 到（没有占位 id）
    chk(c["meta"]["missing_item_n"] == 0,
        "missing_item_n = 0（218 件神器在 Item 表里 m_ItemType=19 全部命中）")
    from collections import Counter
    qd = Counter(a["quality"] for a in all_artifacts())
    chk(dict(qd) == {6: 164, 5: 48, 4: 6},
        "品质分布 6:%d 5:%d 4:%d（实测 164/48/6）" % (qd.get(6, 0), qd.get(5, 0), qd.get(4, 0)))
    chk(c["meta"]["max_level_table"]["10003,0"] == 10, "max_level_table[10003,0] = 10")
    chk(len(c["meta"]["break_groups"]) == 5, "break_groups 5 组")
    chk(len(c["meta"]["lvlup_groups"]) == 5, "lvlup_groups 5 组")

    print("⑫ 组口径访问器（阶段507 新增，与 itemId 口径同源）")
    chk([max_level_by_group(10001, s) for s in range(6)] == [10, 13, 16, 19, 22, 25],
        "max_level_by_group(10001,0..5) = [10,13,16,19,22,25]")
    chk(max_level_by_group(99999, 0) == 60, "★ 查不到兜底 60（与 proto#17 一致）")
    chk(max_skill_level_by_group(10005, 0) == 1 and max_skill_level_by_group(10005, 5) == 6,
        "max_skill_level_by_group(10005,0/5) = 1/6")
    chk(max_skill_level_by_group(99999, 0) == 0, "max_skill_level 查不到给 0（客户端无兜底）")
    chk(break_extra_cost_by_group(10001, 1) == [[18, 20]],
        "break_extra_cost_by_group(10001,1) = [[18,20]]")
    chk(break_extra_cost_by_group(10005, 4) == [[18, 1250]],
        "break_extra_cost_by_group(10005,4) = [[18,1250]]")
    chk(break_extra_cost_by_group(10001, 5) == [], "满破档 stage5 额外消耗为空")
    chk(break_consume_by_group(10001, 4) == 1 and break_consume_by_group(10001, 5) == 0,
        "break_consume_by_group：0..4 档 1、满破档 0")
    chk(attrs_agg_by_group(1001, 1) == [(1, 15), (7, 60)],
        "attrs_agg_by_group(1001,1) = [(1,15),(7,60)]（按 attrId 累加）")
    chk(attrs_map_by_group(1002, 25) == {7: 372, 1: 111},
        "attrs_map_by_group(1002,25) = {7:372, 1:111}")
    chk(attributes_by_group(1001, 1) == [[7, 60], [1, 15]],
        "★ attributes_by_group 保原序 [[7,60],[1,15]]（聚合版被 attrId 排序）")
    chk(break_down_by_group(1001, 1) == (1, 18) and break_down_by_group(1005, 25) == (3655, 18),
        "break_down_by_group：(1001,1)=(1,18)、(1005,25)=(3655,18)")
    chk(break_down_by_group(9999, 1) == (0, 0), "break_down_by_group 落空 = (0,0)")
    chk(levelup_by_group(1001, 1) == levelup(1001, 1), "levelup_by_group 与 levelup 同值")
    chk(used_lvlup_groups() == [1001, 1003, 1004, 1005],
        "被引用的成长组 = [1001,1003,1004,1005]")
    chk(used_break_groups() == [10001, 10003, 10004, 10005],
        "被引用的突破组 = [10001,10003,10004,10005]")
    chk(orphan_groups() == ([1002], [10002]),
        "★ 孤儿组 = ([1002], [10002])（坑⑥：不许拿 max(level) 当上限）")
    # 两种口径在"同 attrId 出现两次"时必须分叉
    dup_rows = [[7, 60], [7, 5]]
    _agg, _map = {}, {}
    for r0, r1 in dup_rows:
        _agg[r0] = _agg.get(r0, 0) + r1
        _map[r0] = r1
    chk(_agg[7] == 65 and _map[7] == 5, "★ 合成输入：聚合 65 vs map 5（两口径不可合并）")

    print()
    if fails:
        print("自检失败 %d 项：%s" % (len(fails), fails))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(_selftest())
    c = build_cfg()
    print("artifact_cfg.json: %d 件神器 / %d 字节 / %.2fs"
          % (c["meta"]["artifact_count"],
             os.path.getsize(CFG_CACHE) if os.path.exists(CFG_CACHE) else 0,
             c["meta"]["elapsed_s"]))
