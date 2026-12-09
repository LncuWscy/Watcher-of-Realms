# -*- coding: utf-8 -*-
"""阶段469：客户端**真实配置表**的服务端访问层。

=================================================================
【这张表数据是怎么来的 —— 以及为什么以前以为它不存在】
=================================================================
阶段 463~467 有三处妥协（mAttr 手算 / 经验曲线近似 / 物品无名称图标），
共同前提是「CData_* 在客户端里是空表」。**这个前提是错的**，错在两处：

  ① 表数据一直在安装包里，只是不在被查的那个文件。
     675 张表封在
       Watcher of Realms_Data\\StreamingAssets\\Document\\Document.unity3d
     这个 UnityFS bundle 里（每个 TextAsset 以魔数 `$muf_table_1` 开头）。
     阶段466 只查了 BytesData\\Bytes.bin（那里是隐私政策 HTML），
     于是得出「表数据不在包里」。

  ② 「表 0 行」是**探针调错方法**造成的假象。
     431 个 CData 表里只有 135 个叫 `GetValue_ByID`：
         GetValue_ByID 135 / GetValue_ById 34 / GetValue_Byid 11
         GetValue_ByStageId 10 / GetValue_ByItemId 6 / GetValue_ByConditionID 1 …
     C# 没有该重载 → MissingMethodException → 被 pcall 吞掉 → 看起来像空表。
     完整映射：_docs/cdat_getters.json

  本模块的数据来自**运行时**（客户端自己把表解析好之后直读），
  所以它既是权威值，也和客户端实际使用的完全一致：
      _docs\\r469b.out  ->  parse469.py  ->  cfg469.json

=================================================================
【实测拿到的行数（与 bundle 基线对比）】
=================================================================
   表                 运行时    bundle
   Stage               2353      4548
   Chapter              209        73
   StageStarConditions  156        (未比对)
   Item                5743      2565
   EquipBase           1913       275
   Artifact             215       176
   Shop                 628        58
   Skin                4325     12924
   HeroLevel             60        60
   Growing              656       (按 baseId×星级)
   运行时比 bundle 多，是因为两者是不同版本的基线（热更覆盖）。
   **服务端只用运行时的那一份**，因为客户端实际用的就是它。

=================================================================
【主线章节结构的实测结果 —— 这是 A1「关卡链」的正解】
=================================================================
  Chapter 表里 m_ChapterTypeId == 10 的就是主线，共 11 章：
    章  id     名字      关数  关卡区间          maxStar  前置章节末关
    1   1001  章节 一     9    1001001..1001009   27      -
    2   1002  章节 二    12    1002001..1002012   36      1001009
    3   1003  章节 三    12    1003001..1003012   36      1002012
    4   1004  章节 四    15    1004001..1004015   45      1003012
    5   1005  章节 五    15    1005001..1005015   45      1004015
    6   1006  章节 六    16    1006001..1006016   48      1005015
    7   1007  章节 七    15    1007001..1007015   45      1006016
    8   1008  章节 八    14    1008001..1008014   42      1007015
    9   1009  章节 九-I   17    1009001..1009017   51      1008014
    10  1010  章节 九-II  12    1010001..1010012   36      1009016
    11  1011  章节 十    15    1011001..1011015   45      1010012
  合计 152 关。
  旧实现用 CHAPTER_STAGE_COUNT 硬编码了这 11 章，但只开放前 3 章（33 关）——
  数字对得上，范围没放开。本模块直接读表，不再硬编码。

用法：
    import cfg469
    cfg469.chapters()            # 主线章节（按 m_ChapterIndex 排序）
    cfg469.stage_ids()           # 主线全部 152 个关卡 id（有序）
    cfg469.stage(sid)            # 一关的字段 dict
    cfg469.stage_wave_ids(sid)   # 该关的 waveId
    cfg469.wave(wave_id)         # 波次行列表
    cfg469.star_conditions()     # {ConditionID: {...}}
    cfg469.item(iid)             # {id, name, res, quality, ...}
    cfg469.items()               # {id: {...}}
自检：python cfg469.py
"""
import io
import json
import os
import random
import sys

sys.stdout.reconfigure(encoding="utf-8")

_HERE = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(os.path.dirname(_HERE))
_MUF_DIR = os.path.join(_PROJECT_ROOT, "_docs", "muf_export")
CFG = os.environ.get("WOR_CFG469", os.path.join(_HERE, "cfg469.json"))

# 阵营纹章四章。掉落组的 m_DropGroupItemIcon 只描述展示物品及基准数量，
# 客户端预览中的实际数量区间来自 m_ItemIconNum。
EMBLEM_CHAPTERS = frozenset((2001, 2002, 2003, 2004))
_DROP_RNG = random.Random(os.environ.get("WOR_STAGE_DROP_SEED") or None)

# 主线的 ChapterTypeId（实测：1001..1011 全部是 10；其它 199 个章节是非主线）
MAIN_CHAPTER_TYPE = 10

_doc = {"meta": {}, "tables": {}}
_built = {}


def _apply_hero_localization(doc):
    """Refresh verified released names without changing gameplay columns."""
    path = os.path.join(_HERE, "hero_localization_updates.json")
    try:
        with io.open(path, encoding="utf-8") as source:
            updates = json.load(source).get("tables") or {}
    except (OSError, ValueError, AttributeError) as exc:
        print("[cfg469] hero localization unavailable: %s" % exc, file=sys.stderr)
        return
    for name in ("Unit", "Item"):
        table = (doc.get("tables") or {}).get(name) or {}
        columns = {key: i for i, key in enumerate(table.get("hdr") or [])}
        key_column = columns.get("m_ID" if name == "Unit" else "m_ItemId")
        if key_column is None:
            continue
        for row in table.get("rows") or []:
            fields = (updates.get(name) or {}).get(str(row[key_column])) or {}
            for key, value in fields.items():
                if key.startswith("m_m") and key in columns and isinstance(value, str):
                    row[columns[key]] = value


def _load(path=None):
    global _doc
    p = path or CFG
    try:
        _doc = json.load(io.open(p, encoding="utf-8"))
    except Exception as e:
        print("[cfg469] 载入 %s 失败: %s（先跑 _tools/parse469.py）"
              % (p, e), file=sys.stderr)
        _doc = {"meta": {}, "tables": {}}
    _apply_hero_localization(_doc)
    _built.clear()
    return _doc


_load()


def tables():
    return _doc.get("tables") or {}


def rows(name):
    t = tables().get(name)
    return (t or {}).get("rows") or []


def hdr(name):
    t = tables().get(name)
    return (t or {}).get("hdr") or []


def idx(name):
    """字段名 -> 列下标。表里没有该字段时返回 -1（调用方要能容忍）。"""
    h = hdr(name)
    d = {}
    for i, n in enumerate(h):
        d[n] = i
    return d


# ---------------------------------------------------------------- 通用索引
def _as_map(name, key_field):
    """把一张表按某个字段做成 {key: field_dict}。key 重复时后者覆盖前者。"""
    ik = idx(name)
    if key_field not in ik:
        return {}
    ki = ik[key_field]
    out = {}
    for r in rows(name):
        if ki >= len(r):
            continue
        k = r[ki]
        if k is None:
            continue
        out[int(k)] = {n: (r[ik[n]] if ik[n] < len(r) else None) for n in ik}
    return out


def _get(name, key_field):
    ck = (name, key_field)
    if ck not in _built:
        _built[ck] = _as_map(name, key_field)
    return _built[ck]


# ---------------------------------------------------------------- 章节 / 关卡
def chapters(main_only=True):
    """章节列表，按 m_ChapterIndex 排序。"""
    ik = idx("Chapter")
    out = []
    for r in rows("Chapter"):
        d = {n: (r[ik[n]] if ik[n] < len(r) else None) for n in ik}
        if main_only and d.get("m_ChapterTypeId") != MAIN_CHAPTER_TYPE:
            continue
        out.append(d)
    out.sort(key=lambda d: (d.get("m_ChapterIndex") or 0, d.get("m_ChapterId") or 0))
    return out


MUF_CHAPTER = os.environ.get(
    "WOR_MUF_CHAPTER", os.path.join(_MUF_DIR, "Chapter.json"))

_chapter_star_chest_cache = None


def chapter_star_chests(chapter_id):
    """Return ``[(drop_group_id, required_score)]`` from Chapter.json."""
    global _chapter_star_chest_cache
    if _chapter_star_chest_cache is None:
        cache = {}
        try:
            doc = json.load(io.open(MUF_CHAPTER, encoding="utf-8"))
            header = doc.get("hdr") or []
            chapter_col = header.index("m_ChapterId")
            reward_col = header.index("m_StarChestReward")
            for row in doc.get("rows") or []:
                if max(chapter_col, reward_col) >= len(row):
                    continue
                cache[int(row[chapter_col])] = row[reward_col] or ""
        except Exception as e:
            print("[cfg469] 读 Chapter 星级宝箱失败: %r" % (e,), file=sys.stderr)
        _chapter_star_chest_cache = cache

    raw = _chapter_star_chest_cache.get(int(chapter_id or 0), "")
    out = []
    for part in str(raw).split(";"):
        values = [value.strip() for value in part.split(",") if value.strip()]
        if len(values) < 2:
            continue
        try:
            group_id, score = int(values[0]), int(values[1])
        except (TypeError, ValueError):
            continue
        if group_id > 0 and score > 0:
            out.append((group_id, score))
    return out


def stages_of_chapter(chapter_id):
    """该章的全部关卡 id（升序）。来自 Stage 表的 m_ChapterId 反查，不是算出来的。"""
    ik = idx("Stage")
    ci, sid = ik.get("m_ChapterId", -1), ik.get("m_StageId", -1)
    if ci < 0 or sid < 0:
        return []
    out = []
    for r in rows("Stage"):
        if ci < len(r) and r[ci] == int(chapter_id):
            out.append(int(r[sid]))
    return sorted(out)


def stage_ids(main_only=True, chapters_limit=None):
    """主线全部关卡 id（按章节顺序拼起来）。

    ★ 这是 A1「关卡链只到 N1-9」的正解：
      旧实现硬编码 11 章但只开放前 3 章；这里直接读表，默认给全 11 章 152 关。
      `chapters_limit` 仍保留，用于「只放到第 N 章」的排障场景。
    """
    out = []
    chs = chapters(main_only=main_only)
    if chapters_limit:
        chs = chs[:int(chapters_limit)]
    for c in chs:
        out.extend(stages_of_chapter(c["m_ChapterId"]))
    return out


def stage(stage_id):
    return _get("Stage", "m_StageId").get(int(stage_id))


def stage_wave_ids(stage_id):
    """该关的波次 id。实测 m_StageWaveId 是单值（不是列表）。"""
    s = stage(stage_id)
    if not s:
        return []
    w = s.get("m_StageWaveId")
    try:
        return [int(w)] if w else []
    except (TypeError, ValueError):
        return []


def is_unlocked(stage_id, passed_scores):
    """按真实章节链判断解锁：第一关永远开；同章内要求前一关已通；
    跨章时要求上一章的最后一关（= 本章 m_PreStageId 指向的那关）已通。"""
    ids = stage_ids()
    try:
        i = ids.index(int(stage_id))
    except ValueError:
        return False
    if i == 0:
        return True
    prev = ids[i - 1]
    return int((passed_scores or {}).get(str(prev), 0)) > 0


# ---------------------------------------------------------------- 波次
def waves(wave_id):
    """该 waveId 的全部波次行（按 waveIndex 排序）。"""
    rows_ = _get_waves()
    return sorted(rows_.get(int(wave_id), []), key=lambda d: d.get("waveIndex") or 0)


def _get_waves():
    ck = ("waves", None)
    if ck not in _built:
        ik = idx("StageWave")
        m = {}
        for r in rows("StageWave"):
            d = {n: (r[ik[n]] if ik[n] < len(r) else None) for n in ik}
            wid = d.get("waveId")
            if wid is None:
                continue
            m.setdefault(int(wid), []).append(d)
        _built[ck] = m
    return _built[ck]


def has_wave_data():
    return bool(rows("StageWave"))


# ---------------------------------------------------------------- 星级条件
def star_conditions():
    """{ConditionID: {m_ConditionID, m_Desc, m_mConditionText, m_Type,
                     m_IsMust, m_StarCount, ...}}

    实测（156 行）：
        1 完成关卡         type=1 must=1 star=2  「通关」
        2 不损失基地生命   type=2 must=0 star=1  「不损失灵魂核心生命值」
        3 英雄不死亡       type=3 must=0 star=1  「不死亡任何英雄」
    ★ A2 的正解：客户端 10602/10606 的 vFinishedCondition 要填的就是这里的
      m_ConditionID（纯数字 id 列表），描述由客户端拿 id 去查这张表。
    """
    return _get("StageStarConditions", "m_ConditionID")


def stage_star_conditions(stage_id):
    """★ 本关在配置里挂的星级条件 id 列表（`CData_Stage.m_StarCondition`，int[]）。

    这是 A2 的**真值来源**，不是猜的：
      · dump.cs 实测 `CData_Stage_Element.m_StarCondition` 在 0x290，类型 int[]；
      · 客户端 UI 的用法（lua_dec.bin 反编译）：
            stageCfg = mtStageData.GetStageCfg(stageId)
            reach    = mtStageData.GetFinishedCondition(stageId)   -- 服务端下发的列表
            for i = 1, math.min(#stageCfg.m_StarCondition, #reach) do
                local cid = stageCfg.m_StarCondition[i]
                text = mtHeroData:StageStarConditionsDesMatchReplace(cid)  -- 取描述
                if table.indexof(reach, cid) then 亮星 else 灰星 end
            end
        证据位置：lua_dec.bin @29895862 / @33212790 / @18462022
      → 客户端**先读配置拿「要展示哪几条」**，再用服务端下发的列表**判是否达成**。
        所以服务端只要下发「已达成的 id」，面板就能显示 3 行、并逐行亮/灰。
    配置缺失时回落到按 m_IsMust 挑（不抛异常）。
    """
    s = stage(stage_id)
    if s:
        v = s.get("m_StarCondition")
        if isinstance(v, list) and v:
            return [int(x) for x in v if isinstance(x, (int, float))]
    return conditions_for_stage_fallback(stage_id)


def conditions_for_stage_fallback(stage_id, max_star=3):
    """配置里没有 m_StarCondition 时的兜底：必达条件 + 其余按 id 升序补足。

    ⚠️ 这是近似，只在 stage_star_conditions() 拿不到配置时才用。
    """
    cs = star_conditions()
    must = sorted(cid for cid, d in cs.items() if d.get("m_IsMust"))
    rest = [cid for cid in sorted(cs) if cid not in must]
    out = must[:]
    for cid in rest:
        if len(out) >= int(max_star or 3):
            break
        out.append(cid)
    return out[:int(max_star or 3)]


def conditions_for_stage(stage_id, max_star=3):
    """兼容旧调用：优先真值，缺了才兜底。"""
    v = stage_star_conditions(stage_id)
    return v[:int(max_star or 3)] if max_star else v


def achieved_conditions(stage_id, score):
    """按存档星级算出「已达成」的条件 id 列表。

    规则（与客户端 UI 的 min(#配置, #下发) 取行对齐）：
      · 第 1 条条件理解为「通关」本身（实测 m_StarCondition 第 1 条通常就是
        ConditionID 1 = 完成关卡，且 m_IsMust=1），score>=1 即达成；
      · score 达到几星，就再点亮前 (score-1) 条非必达条件。
    这样 0 星 → []、1 星 → [1]、3 星 → 满列表，面板会随进度逐条点亮。
    """
    import trial_conditions
    recorded = trial_conditions.saved_conditions(stage_id)
    if recorded is not None:
        return list(recorded) if int(score or 0) > 0 else []
    conds = stage_star_conditions(stage_id)
    if not conds:
        return []
    score = int(score or 0)
    if score <= 0:
        return []
    cs = star_conditions()
    must = [cid for cid in conds if (cs.get(cid) or {}).get("m_IsMust")]
    rest = [cid for cid in conds if cid not in must]
    out = list(must)
    for cid in rest[:max(0, score - 1)]:
        out.append(cid)
    return out


def stage_rewards(stage_id):
    """★ 本关的通关/首通奖励真值（CData_Stage 字段）。

    这些字段以前是「拿不到真值」的技术债（阶段463 C2/C3）：
        m_HeroExpUp         0x198 int     打这关给多少英雄经验
        m_GetCoin           0x1ac int     通关金币
        m_GetExp            0x1b0 int     通关指挥官经验
        m_DropGroupId       0x1c8 string  掉落组
        m_FirstDrop         0x1d0 string  首通奖励
        m_FirstThreeStarDrop 0x1d8 string 首通三星奖励
    字符串型奖励的统一格式是 `"itemId 数量 itemId 数量 …"`（空格分隔，
    末尾可能带空格），与 Shop.m_PriceIdAndNum / BMCommodity.m_Commodity 一致。

    ⚠️ 阶段493 更正：`cfg469.json` 的 Stage 表里这两列的**分隔符是逗号**，
    见下方 `parse_reward_list` 的说明；`m_CommonDrop` 则是第三种格式
    （四段式带权重），由 `parse_common_drop` 单独解析。
    """
    s = stage(stage_id) or {}
    sid = int(stage_id or 0)
    m = _load_stage_muf().get(sid) or {}
    return {
        "hero_exp": _i(s.get("m_HeroExpUp")),
        "coin": _i(s.get("m_GetCoin")),
        "cmd_exp": _i(s.get("m_GetExp")),
        "drop_group": s.get("m_DropGroupId"),
        "first_drop": parse_reward_list(s.get("m_FirstDrop")),
        "first_three_star_drop": parse_reward_list(s.get("m_FirstThreeStarDrop")),
        "star_condition_reward": parse_reward_list(s.get("m_StageStarConditionReward")),
        # m_CommonDrop 不在 cfg469 的 28 列里（阶段493 核对过），只能从 muf 权威表拿。
        "common_drop": parse_common_drop(m.get("m_CommonDrop") or s.get("m_CommonDrop")),
        # ★ [阶段493 补漏] v3DropReward 的配置真值来源：m_DropGroupId -> DropGroup 表
        #   见 drop_group_items() 的长注释。
        "drop_group_items": roll_drop_group_items(sid),
        "consume_sp": stage_energy_cost(sid),
    }


# ---------------------------------------------------------------- 体力消耗（阶段493）
# 【为什么必须有这一列】
#   客户端进战斗前会自己算一遍要花多少体力：
#       lua_dec.bin @18734467 / @27624703（Form_*StageDetail 的 _RefreshAgainEnough）：
#           stageCfg.m_ConsumeSp  *  mtActivityData:GetSuperStrikeEnergyCostWeight(chapterId)
#           -> delEnergy -> newConsumeSp
#           -> mtPlayerData:IsEnergyEnough(...) 判够不够
#   也就是说「这一关要 8 点体力」这件事**客户端自己从 m_ConsumeSp 读**，
#   服务端扣不扣它不管 —— 所以旧实现下：
#       · 界面显示要 8 点
#       · 进了战斗、打赢了、退出来，体力一点没少（服务端从不扣、也从不推 20006）
#   这就是用户报的「点进去之后小体力并不会消耗」。
#
#   真值来源：`muf_export/Stage.json` 的 `m_ConsumeSp`（第 62 列，int）。
#   cfg469.json 的 Stage 表**没有导这一列**（只有 m_OriginalEnrgey/m_MaxEnergy，
#   那两个是战斗内的能量条，不是玩家体力），所以这里从 muf 权威导出读，
#   读不到时回落到「主线默认 8」——8 是第 1 章实测值，宁可扣错也不要不扣。
MUF_STAGE = os.environ.get(
    "WOR_MUF_STAGE", os.path.join(_MUF_DIR, "Stage.json"))

_energy_cache = {}


def _load_stage_muf():
    """-> {stageId: {m_ConsumeSp, m_CommonDrop, m_ConsumeOtherItem}}（惰性、只读一次）。"""
    if _energy_cache:
        return _energy_cache
    try:
        with io.open(MUF_STAGE, encoding="utf-8") as fp:
            d = json.load(fp)
        hdr, rows = d["hdr"], d["rows"]
        ix = {h: i for i, h in enumerate(hdr)}
        si = ix.get("m_StageId")
        ci = ix.get("m_ConsumeSp")
        di = ix.get("m_CommonDrop")
        oi = ix.get("m_ConsumeOtherItem")
        if si is None:
            raise KeyError("Stage.json 缺 m_StageId")
        for r in rows:
            if si >= len(r):
                continue
            sid = r[si]
            if not isinstance(sid, int):
                continue
            _energy_cache[sid] = {
                "m_ConsumeSp": (r[ci] if ci is not None and ci < len(r) else None),
                "m_CommonDrop": (r[di] if di is not None and di < len(r) else None),
                "m_ConsumeOtherItem": (r[oi] if oi is not None and oi < len(r) else None),
            }
    except Exception as e:  # noqa: BLE001
        print("[cfg469] Stage 权威表读取失败（体力/掉落回落默认值）: %r" % (e,),
              file=sys.stderr)
    return _energy_cache


def stage_energy_cost(stage_id):
    """本关进战斗要消耗多少体力。

    优先级：muf 权威表 m_ConsumeSp -> cfg469 的 m_ConsumeSp（若日后导出）-> 8。
    返回 0 表示「本关不消耗体力」（配置真值就是 0，不是读不到）。
    """
    sid = int(stage_id or 0)
    m = _load_stage_muf().get(sid)
    if m is not None and m.get("m_ConsumeSp") is not None:
        try:
            return max(0, int(m["m_ConsumeSp"]))
        except (TypeError, ValueError):
            pass
    s = stage(sid) or {}
    if s.get("m_ConsumeSp") is not None:
        try:
            return max(0, int(s["m_ConsumeSp"]))
        except (TypeError, ValueError):
            pass
    return int(os.environ.get("WOR_STAGE_ENERGY_DEFAULT", "8") or 0)


def drop_group_items(stage_id):
    """本关 `m_DropGroupId` 指向的掉落组内容 -> [(itemId, num)]。

    ★★ [阶段493] 这是 10606 的 **`v3DropReward`** 唯一的配置来源 ★★

    【客户端怎么用它】（lua_dec.bin @27638390，BattleEnd 的 _SetBattleReward）
        for _, v in ipairs(stSC.v3DropReward) do
            item = mtItemData:GetItemCfgById(v.iID)
            m_NormalRewardList ...          -- 与 vReward 落到**同一张**常规奖励表
        end
        -- v3DropReward 与 vEquipReward 紧邻出现，同属「非首通/非三星的通用掉落」
    GameData 侧还有 `GetDropGroupItems` / `IsStageDropGroupHaveItemId` /
    `GetDropGroupSuits` 三个函数（@2498909 一带），都围绕 m_DropGroupId。

    【配置格式，实测两种】
        Stage.m_DropGroupId = "3000001 50000000;"
                              ^^^^^^^   ^^^^^^^^
                              掉落组 id  权重/概率阈值（不是数量！）
        DropGroup.m_DropGroupItemIcon = "6 2 100004 2 "
                                        ^ itemId ^ num …
    ⚠️ 三个坑（都实测过）：
      ① `m_DropGroupId` 的第二段是**权重**（常见 1e7 / 1e8 / 5e7），
         当数量解析会得出「一关掉 5000 万个」这种荒唐值。
      ② 分隔符是**空格**不是逗号（与 m_FirstDrop 的逗号相反）。
      ③ 主线 152 关里只有 5 个不同的掉落组，其中 **3 个的 Icon 列表是空的**
         （1001002 / 3000656 / 3000657）—— 空列表 = 本关没有额外掉落，
         不能当「查不到」去兜底发东西。
         实测有效的只有：
             1004016 -> 3000001 -> [(6, 2), (100004, 2)]
             1009901/3/4 -> 1000001 -> [(1, 1)]   （这三关是特殊关，不在主线链）

    【返回值语义】
      非空 = 本关除了 m_CommonDrop 之外**还会额外掉这些东西**（可重复刷）。
      空   = 本关没有额外掉落（**这是正常的**，不是配置缺失）。
    """
    s = stage(stage_id) or {}
    raw = s.get("m_DropGroupId")
    if not raw or not isinstance(raw, str):
        return []
    toks = raw.replace(";", " ").split()
    if not toks:
        return []
    try:
        gid = int(toks[0])
    except ValueError:
        return []
    if gid <= 0:
        return []
    row = _get("DropGroup", "m_DropGroupId").get(gid)
    if not row:
        return []
    icon = row.get("m_DropGroupItemIcon")
    if not icon or not isinstance(icon, str):
        return []
    parts = icon.split()
    out = []
    for i in range(0, len(parts) - 1, 2):
        try:
            iid, num = int(parts[i]), int(parts[i + 1])
        except ValueError:
            continue
        if iid > 0 and num > 0:
            out.append((iid, num))
    return out


def slab_drop_items(stage_id):
    """Return slab rewards from every configured stage drop group.

    Equipment dungeons put their normal equipment/material group first and
    the slab group later in m_DropGroupId.  The generic reward path only needs
    the slab subset, so merging all groups here avoids changing alternative
    equipment-drop semantics.
    """
    s = stage(stage_id) or {}
    raw = s.get('m_DropGroupId')
    if not isinstance(raw, str):
        return []
    out = []
    seen = set()
    for token in raw.replace(';', ' ').replace(',', ' ').split():
        try:
            gid = int(token)
        except (TypeError, ValueError):
            continue
        if gid in seen or gid <= 0:
            continue
        seen.add(gid)
        row = _get('DropGroup', 'm_DropGroupId').get(gid) or {}
        icon = row.get('m_DropGroupItemIcon')
        if not isinstance(icon, str):
            continue
        parts = icon.replace(';', ' ').replace(',', ' ').split()
        for i in range(0, len(parts) - 1, 2):
            try:
                iid, num = int(parts[i]), int(parts[i + 1])
            except (TypeError, ValueError):
                continue
            if 56300 <= iid <= 56317 and num > 0:
                out.append((iid, num))
    totals = {}
    for iid, num in out:
        totals[iid] = totals.get(iid, 0) + num
    return sorted(totals.items())


def drop_group_item_ranges(stage_id):
    """掉落预览的物品数量区间 -> ``{itemId: (min, max)}``。

    ``DropGroup.m_ItemIconNum`` 的格式是 ``itemId,min,max;``；运行时导出
    会被规范为空格分隔。它与客户端关卡详情显示的 ``3-9`` / ``1-2``
    完全一致，不能继续忽略并把图标字段里的基准 ``1`` 当成实际数量。
    """
    s = stage(stage_id) or {}
    if _i(s.get("m_ChapterId")) not in EMBLEM_CHAPTERS:
        return {}
    raw = s.get("m_DropGroupId")
    if not raw or not isinstance(raw, str):
        return {}
    toks = raw.replace(";", " ").replace(",", " ").split()
    try:
        gid = int(toks[0])
    except (IndexError, TypeError, ValueError):
        return {}
    row = _get("DropGroup", "m_DropGroupId").get(gid) or {}
    parts = str(row.get("m_ItemIconNum") or "").replace(";", " ").replace(",", " ").split()
    out = {}
    for i in range(0, len(parts) - 2, 3):
        try:
            iid, lo, hi = int(parts[i]), int(parts[i + 1]), int(parts[i + 2])
        except (TypeError, ValueError):
            continue
        if iid > 0 and lo > 0 and hi >= lo:
            out[iid] = (lo, hi)
    return out


def roll_drop_group_items(stage_id, rng=None):
    """按客户端预览区间生成本次实际掉落，未列区间的固定材料保持不变。"""
    base = drop_group_items(stage_id)
    ranges = drop_group_item_ranges(stage_id)
    if not base or not ranges:
        return base
    roller = rng or _DROP_RNG
    order, totals = [], {}
    for iid, num in base:
        iid, num = int(iid), int(num)
        if iid not in totals:
            order.append(iid)
            totals[iid] = 0
        totals[iid] += num
    for iid, (lo, hi) in ranges.items():
        if iid in totals:
            totals[iid] = int(roller.randint(int(lo), int(hi)))
    return [(iid, totals[iid]) for iid in order if totals[iid] > 0]




def parse_common_drop(s):
    """`m_CommonDrop` -> [(itemId, num)]，**必掉**部分（不含概率）。

    ★ 格式是四段式，与 m_FirstDrop 的两段式不同（阶段493 实测 650 行）：
          "1,250,250,0;"              -> itemId 1，min 250，max 250，weight 0
          "5,1150,1150,0;"            -> 必给的固定 1150
          "1,1,500,100000000;"        -> 区间 1..500（98 行是这种，全是活动关）
          "32002,1,1,0;5,1150,1150,0;1,250,250,0;"   -> 多条
      第 4 段是**权重**（0 / 1e8 / 2e7 …），不是数量。
    本函数按 min 取（宁少不多，绝不虚发），且**忽略 weight=0 且 min==max==0** 的行。

    主线 152 关实测：全部是 `itemId,1,1,0` 或 `itemId,N,N,0` 形态，
    也就是「确定性给 N 个」，没有概率抽取 —— 所以这里可以放心当必掉发。
    概率型（min != max）只在活动关出现，主线用不到；真有需要时按 min 发是安全的。
    """
    if not s or not isinstance(s, str):
        return []
    out = []
    for part in s.replace(";", "\n").split("\n"):
        part = part.strip()
        if not part:
            continue
        f = [x.strip() for x in part.split(",")]
        if len(f) < 2:
            continue
        try:
            iid = int(f[0])
            num = int(f[1])          # min；两段式时它就是数量
        except ValueError:
            continue
        if iid <= 0 or num <= 0:
            continue
        out.append((iid, num))
    return out


# ---------------------------------------------------------------- CommonConfig（阶段493）
# 客户端 `CData_CommonConfig:GetValue_ByConfig(key)` 读的就是这张表（718 行）。
# cfg469.json 没导它，所以要的键只能从 muf 权威导出拿。目前用到的是
#   EnergyRecovery  180     —— 每点体力恢复秒数（20006 的 iEnergyRecoverTime 用它）
#   DefeatDeductEnergy 0    —— 失败是否扣体力（0 = 不扣，与我们「失败不扣」一致）
MUF_COMMON = os.environ.get(
    "WOR_MUF_COMMON", os.path.join(_MUF_DIR, "CommonConfig.json"))

_common_cache = {}


def _load_common():
    if _common_cache:
        return _common_cache
    try:
        with io.open(MUF_COMMON, encoding="utf-8") as fp:
            d = json.load(fp)
        for r in d["rows"]:
            if len(r) >= 2 and isinstance(r[0], str):
                _common_cache[r[0]] = r[1]
    except Exception as e:  # noqa: BLE001
        print("[cfg469] CommonConfig 读取失败: %r" % (e,), file=sys.stderr)
    return _common_cache


def common_config(key, default=None):
    """取 CommonConfig 的 m_Paramter（原样返回字符串）。"""
    v = _load_common().get(str(key))
    return default if v is None else v


def energy_recover_seconds(default=180):
    """每点体力恢复需要多少秒（CommonConfig.EnergyRecovery）。"""
    try:
        v = common_config("EnergyRecovery")
        if v is not None:
            return max(1, int(float(v)))
    except (TypeError, ValueError):
        pass
    return int(default)


# ---------------------------------------------------------------- 体力上限（阶段493）
# 客户端 `PlayerData:UpdateMaxEnergy()`（lua_dec.bin @1824852）：
#     levelCfg = CData_RoleLevel:GetValue_ByRoleLevel(m_Level)
#     m_MaxEnergy = levelCfg.m_MaxPower   (有特权时取 m_PrivilegeMaxPower)
# 也就是说**上限按玩家等级**，1 级 = 70，100 级 = 280（RoleLevel 表实测）。
# cfg469.json 没导 RoleLevel，从 muf 权威导出读。
MUF_ROLE_LEVEL = os.environ.get(
    "WOR_MUF_ROLE_LEVEL", os.path.join(_MUF_DIR, "RoleLevel.json"))

_rolelevel_cache = []


def _load_role_levels():
    if _rolelevel_cache:
        return _rolelevel_cache
    try:
        with io.open(MUF_ROLE_LEVEL, encoding="utf-8") as fp:
            d = json.load(fp)
        hdr, rows = d["hdr"], d["rows"]
        ix = {h: i for i, h in enumerate(hdr)}
        li = ix.get("m_RoleLevel")
        ei = ix.get("m_RoleExperience")
        mi = ix.get("m_MaxPower")
        if li is None or ei is None or mi is None:
            raise KeyError("RoleLevel.json 缺列")
        for r in rows:
            if (li < len(r) and ei < len(r) and mi < len(r)
                    and r[li] is not None):
                _rolelevel_cache.append((int(r[li]), int(r[ei]), int(r[mi])))
        _rolelevel_cache.sort()
    except Exception as e:  # noqa: BLE001
        print("[cfg469] RoleLevel 读取失败（体力上限回落默认）: %r" % (e,),
              file=sys.stderr)
    return _rolelevel_cache


def max_energy_for_level(level, default=120):
    """该等级对应的体力上限（m_MaxPower）。"""
    lv = int(level or 1)
    best = None
    for row_lv, _need_exp, cap in _load_role_levels():
        if row_lv <= lv:
            best = cap
        else:
            break
    return int(best) if best else int(default)


def role_exp_for_level(level, default=0):
    """当前等级升到下一级所需的指挥官经验。"""
    lv = max(1, int(level or 1))
    for row_lv, need_exp, _cap in _load_role_levels():
        if row_lv == lv:
            return max(0, int(need_exp))
    return max(0, int(default))


def max_role_level(default=100):
    """RoleLevel 表里的最高玩家等级。"""
    rows = _load_role_levels()
    return int(rows[-1][0]) if rows else int(default)


def parse_reward_list(s):
    """奖励串 -> [(itemId, num)]。解析不出来就返回 []（不猜）。

    ★ 阶段493 更正：**两种分隔符都要认**，而且不能混。
      早期只按空格切（`s.split()`），但 `cfg469.json` 里 `m_FirstDrop` /
      `m_FirstThreeStarDrop` 的真实形态是**逗号分隔的成对**：
          1001001  m_FirstDrop = "20001,1;4,10;"     （; 分条，, 分 itemId/num）
          1001001  三星奖励     = "4,10;"
      按空格切时 "20001,1;4,10;" 是**一个** token，int() 抛错 → 直接 break
      → 返回 []。也就是说**首通奖励从来没被解析出来过**，
      这正是「胜利之后奖励也不会获得」的一半原因（另一半见 handlers）。

      客户端自己的解析（lua_dec.bin @2563516，GetFirst3StarDrop）就是
      `string.split(str, ';')` 再 `(' , ')` 拆两段，然后 tonumber 收进 ItemId/ItemNum。
      本函数与它对齐。

    兼容旧格式：纯空格分隔的 `"1 500 2 3 "`（历史上手写的数据）仍可解析。

    ★★ [阶段512] 出口处必须过 `item_guard`。
      官方配置表里确实引用了一批**客户端 Item 表不存在**的 id，实测：
          1002016.m_FirstDrop = '3000074,1'
          1004002.m_FirstDrop = '3001114,1'
          1005015.m_FirstDrop = '3000943,1'
          4006001.m_FirstDrop = '3001115,1'
          5106002.m_FirstDrop = '3001287,1'
      这 5 个 id 在 Item 表 5743 个 id 里**一个都没有**（3000000 段整段缺失）。
      不过滤的后果不是「少给一样东西」，而是客户端的
      `ItemData._RefreshItem` 拿 `GetItemCfgById` 查不到配置 →
      Flog 刷 `获取CData_Item表格配置失败 主鍵 = 3000074` →
      背包里那一格**空白无名字无图标**。
      过滤掉 = 少一格空气；不过滤 = 玩家看到坏数据 + 日志刷屏。

      ★ 只在这里过滤，不在调用方各写一遍：本函数是**所有**关卡奖励串的唯一解析入口
        （`stage_rewards` 的三列都走它），一处收口比散在 5 个 handler 里可靠。
    """
    if not s or not isinstance(s, str):
        return []
    txt = s.strip()
    if not txt:
        return []
    # 有 ; 或 , 就走「分号分条 + 逗号分列」；否则退回空格分列的旧格式。
    if ";" in txt or "," in txt:
        out = []
        for part in txt.replace(";", "\n").split("\n"):
            part = part.strip()
            if not part:
                continue
            f = [x.strip() for x in part.split(",") if x.strip()]
            if len(f) < 2:
                continue
            try:
                iid, num = int(f[0]), int(f[1])
            except ValueError:
                continue
            if iid > 0 and num > 0:
                out.append((iid, num))
        return _drop_unknown_items(out, s)
    parts = txt.split()
    out = []
    for i in range(0, len(parts) - 1, 2):
        try:
            out.append((int(parts[i]), int(parts[i + 1])))
        except ValueError:
            break
    return _drop_unknown_items([x for x in out if x[0] > 0 and x[1] > 0], s)


def _drop_unknown_items(pairs, raw):
    """[阶段512] 丢掉 `Item` 表里不存在的 itemId。模块不可用时原样返回。

    为什么单独一个函数而不是内联：`parse_reward_list` 有两个 return 出口，
    内联就要写两遍 —— 两遍就是将来只改一处的那种 bug。
    """
    try:
        import item_guard
    except Exception:  # noqa: BLE001
        return pairs
    kept, dropped = item_guard.filter_pairs(pairs, label="奖励串")
    if dropped:
        print("[cfg469] 奖励串丢掉客户端不认的 itemId %s（原文 %r）"
              % ([i for i, _n in dropped], raw[:80]))
    return kept


def _i(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


# ---------------------------------------------------------------- 物品
def items():
    """{itemId: {id, name, res, quality, itype, max_num, only_one, show_have, bag_type, bag_shown}}"""
    ck = ("items", None)
    if ck not in _built:
        ik = idx("Item")
        bags = item_bag_types()
        m = {}
        for r in rows("Item"):
            d = {n: (r[ik[n]] if ik[n] < len(r) else None) for n in ik}
            iid = d.get("m_ItemId")
            if iid is None:
                continue
            bt = bags.get(int(iid))
            m[int(iid)] = {
                "id": int(iid),
                "name": d.get("m_mItemName") or "",
                # m_ItemRes 是**图标资源名**（如 'Item_0001'），客户端按它取图
                "res": d.get("m_ItemRes") or "",
                "quality": d.get("m_Quality") or 0,
                "itype": d.get("m_ItemType") or 0,
                "param2": d.get("m_ItemParam2") or "",
                "max_num": d.get("m_MaxQuantiy") or 0,
                "only_one": d.get("m_OnlyOne") or 0,
                "show_have": d.get("m_ShowHaveNum") or 0,
                # bag_type=None 表示「权威表没读到」（拿不到就不过滤，不能误伤）；
                # bag_type=[] 才是配置明确写了「不进任何页签」。
                "bag_type": bt,
                "bag_shown": (True if bt is None else bool(bt)),
            }
        _built[ck] = m
    return _built[ck]


def item(item_id):
    return items().get(int(item_id))


# ---------------------------------------------------------------- m_BagType
# 【为什么必须单独补这一列】
#   cfg469.json 只导了 Item 的 10 列，**没有 m_BagType**。但客户端
#   `ItemData._NbgDoClassify`（proto main/33）就是按它把道具挂到背包页签的：
#       0028 GETTABLE  K9='m_BagType'
#       0033 FORPREP            -- for i = 1, #m_BagType
#       0035 GETTABLE  R15 = v[0]      -- mainTab
#       0043 GETTABLE  R15 = v[1]      -- subTab
#       0051 SELF      K13='_NbgAddItemToList'
#   空数组 => 循环一次都不执行 => 该道具不进 m_NewBagDicItems 的任何页签
#   => **背包里永远看不到**。客户端自己的诊断日志写得更直白（main/36）：
#        「[Backpack诊断] 道具m_BagType为空，不会显示在任何页签! itemId=」
#   实测分布（muf_export/Item.json，39 列权威导出）：
#        []      4651 种   ← 不可见（计数器/装备/神器/废弃行）
#        [[4,1]]  607 种   [[4,2]] 347 种   [[5,1]] 71 种   [[5,2]] 29 种
#        [[4,4]]   24 种   [[4,3]]  14 种   → 共 1092 种可见
#   所以「GM 发了物品、账号收不到」的第一大来源就是这 4651 种：
#   服务端写进了存档、也推了 20007，客户端的 m_Items 里也有，
#   但背包页签的分类表里没有它 ⇒ 画不出来。
MUF_ITEM = os.environ.get(
    "WOR_MUF_ITEM", os.path.join(_MUF_DIR, "Item.json"))


def item_bag_types():
    """{itemId: [[mainTab, subTab], ...]} —— 权威 m_BagType（读不到就返回 {}）。"""
    ck = ("bag_types", None)
    if ck in _built:
        return _built[ck]
    out = {}
    try:
        with io.open(MUF_ITEM, encoding="utf-8") as fp:
            raw = json.load(fp)
        hdr = raw["hdr"]
        bi = hdr.index("m_BagType")
        ii = hdr.index("m_ItemId")
        for r in raw["rows"]:
            try:
                v = r[bi]
                if v is None:
                    out[int(r[ii])] = []
                    continue
                out[int(r[ii])] = [[int(x[0]), int(x[1])] for x in v]
            except (TypeError, ValueError, IndexError):
                continue
    except Exception as e:  # noqa: BLE001
        print("[cfg469] 读 m_BagType 失败（%s）；本次不做背包可见性过滤" % (e,),
              file=sys.stderr)
        out = {}
    _built[ck] = out
    return out


def item_bag_shown(item_id):
    """该道具会不会出现在背包页签里。拿不到权威表时一律当可见（不误伤）。"""
    bt = item_bag_types().get(int(item_id))
    return True if bt is None else bool(bt)


def item_name(item_id):
    it = item(item_id)
    return (it or {}).get("name") or ("物品%d" % int(item_id))


def item_res(item_id):
    it = item(item_id)
    return (it or {}).get("res") or ""


# ---------------------------------------------------------------- 道具使用（阶段497）
# 【为什么需要这一组 —— 客户端「使用道具」是纯服务端结算】
#   `ItemData.HandlerMessage_Item_Use`（main/15，30 指令）只做两件事：
#       mtGameData:ShowItemRewrad(vItem)                 -- 弹「获得」窗
#       EventCenter:Broadcast(Item_UseItemSuccess, ...)  -- 通知面板刷新
#   **它自己一个数字都不改**。扣道具、加体力、加经验、开箱、给英雄，
#   全部要服务端算完再推送。所以 10303/10323 没 handler 时，
#   玩家点「使用」= 连弹窗都没有、道具不减、体力不涨。
#
# 结算规则全部来自 Item 表（muf 权威导出 39 列；cfg469 只导了 10 列）：
#   m_ItemUse            [[effectItemId, num], ...]  固定效果，按使用个数相乘
#   m_ItemUseToDropGroup [dropGroupId]               开箱：取 DropGroup 的固定掉落
#   m_HeroID             >0                          直接给英雄实例
#   m_ChooseNum          >0                          多选一（客户端给 vChooseItemId）
#   m_BatchOpen          >0                          允许批量开
#   m_OneTimeUseMaxNum   单次使用上限（0 = 不限）
#   m_ComboNum           合成一次需要的本体数量
#   m_ComboItem          [[itemId, num], ...]        合成一次的产物
# 实测分布：197 种有 m_ItemUse / 885 种有掉落组 / 431 种是英雄卡 / 783 种多选一。
# 体力药水就是最典型的一行：1001 -> m_ItemUse=[[3, 60]]（3 = CurrencyType.Energy）。
MUF_ITEM_USE_COLS = ("m_ItemUse", "m_ItemUseToDropGroup", "m_HeroID",
                     "m_ChooseNum", "m_BatchOpen", "m_OneTimeUseMaxNum",
                     "m_ComboNum", "m_ComboItem", "m_RoleBuffId",
                     "m_RoleBuffTimeNum")

_muf_item_cache = {}

# Hot-update rows may duplicate a usable box under a new inventory id while
# omitting the use columns. Keep the requested id for spending and pushes,
# but read the canonical row for effects, previews and drop groups.
ITEM_CONFIG_ALIASES = {35472: 228}


def _canonical_item_id(item_id):
    try:
        iid = int(item_id)
    except (TypeError, ValueError):
        return 0
    return int(ITEM_CONFIG_ALIASES.get(iid, iid))


def _muf_items():
    """{itemId: {列名: 值}} —— 只取「使用道具」需要的 6 列。

    与 `items()` 分开：那个走 cfg469 的 10 列（没有使用相关列），
    这里是 muf 权威导出的子集。读不到就返回 {}，调用方按「无效果」降级。
    """
    if _muf_item_cache:
        return _muf_item_cache
    try:
        with io.open(MUF_ITEM, encoding="utf-8") as fp:
            raw = json.load(fp)
        hdr = raw["hdr"]
        ii = hdr.index("m_ItemId")
        ix = {c: hdr.index(c) for c in MUF_ITEM_USE_COLS if c in hdr}
        for r in raw["rows"]:
            try:
                iid = int(r[ii])
            except (TypeError, ValueError, IndexError):
                continue
            _muf_item_cache[iid] = {
                c: (r[i] if i < len(r) else None) for c, i in ix.items()}
    except Exception as e:  # noqa: BLE001
        print("[cfg469] 读 Item 使用列失败（用道具将无效果）: %r" % (e,),
              file=sys.stderr)
    return _muf_item_cache


def _muf_item(item_id):
    return _muf_items().get(_canonical_item_id(item_id)) or {}


def item_role_buff(item_id):
    """Configured role buff ID and duration in seconds, not item-use rewards."""
    row = _muf_item(item_id)
    return (int(row.get("m_RoleBuffId") or 0),
            int(row.get("m_RoleBuffTimeNum") or 0))


def item_use_effects(item_id):
    """[(effectItemId, num)] —— 用 **1 个** 该道具产生的固定效果。

    1001 小型体力药水 -> [(3, 60)]   3 = CurrencyType.Energy
    12000 经验书      -> [(5, 1000)] 5 = CurrencyType.HeroExp
    4012              -> [(4011, 1)] 兑换型：给自己另一个道具
    """
    out = []
    for pair in (_muf_item(item_id).get("m_ItemUse") or []):
        try:
            eid, num = int(pair[0]), int(pair[1])
        except (TypeError, ValueError, IndexError):
            continue
        if eid > 0 and num > 0:
            out.append((eid, num))
    return out


def item_drop_groups(item_id):
    """[dropGroupId] —— 开箱类道具引用的掉落组（m_ItemUseToDropGroup）。"""
    out = []
    for gid in (_muf_item(item_id).get("m_ItemUseToDropGroup") or []):
        try:
            g = int(gid)
        except (TypeError, ValueError):
            continue
        if g > 0:
            out.append(g)
    return out


def drop_group_item_choices(group_id):
    """Return ``[(itemId, quantity, weight)]`` from ``m_ItemIconNum``.

    ``m_DropGroupItemIcon`` is the fixed/reward-preview column. The magic
    soldier boxes leave that column empty and store their candidate pool in
    ``m_ItemIconNum`` as triples. Keep this separate so existing fixed-drop
    groups retain their current behavior.
    """
    row = _get("DropGroup", "m_DropGroupId").get(int(group_id))
    if not row:
        return []
    raw = row.get("m_ItemIconNum")
    if not raw:
        return []
    if isinstance(raw, str):
        values = raw.replace(";", " ").replace(",", " ").split()
    elif isinstance(raw, (list, tuple)):
        values = [value for part in raw
                  for value in (part if isinstance(part, (list, tuple)) else [part])]
    else:
        return []
    out = []
    for index in range(0, len(values) - 2, 3):
        try:
            item_id = int(values[index])
            quantity = int(values[index + 1])
            weight = int(values[index + 2])
        except (TypeError, ValueError):
            continue
        if item_id > 0 and quantity > 0 and weight > 0:
            out.append((item_id, quantity, weight))
    return out


def drop_group_by_id(group_id):
    """DropGroup.m_DropGroupItemIcon -> [(itemId, num)]。

    ★ 这一列是**纯空格**分隔（`"6 2 100004 2 "`），与 m_FirstDrop 的逗号相反。
      空字符串 = 该组没有固定掉落（**这是正常配置**，不是缺数据）。
      主线只有 3000001 非空，活动箱 1010008 等 173 组非空。
    """
    row = _get("DropGroup", "m_DropGroupId").get(int(group_id))
    if not row:
        return []
    icon = row.get("m_DropGroupItemIcon")
    if not icon or not isinstance(icon, str):
        return []
    parts = icon.replace(";", " ").replace(",", " ").split()
    out = []
    for i in range(0, len(parts) - 1, 2):
        try:
            iid, num = int(parts[i]), int(parts[i + 1])
        except ValueError:
            continue
        if iid > 0 and num > 0:
            out.append((iid, num))
    return out


def item_hero_base(item_id):
    """英雄卡道具 -> 英雄 baseId（m_HeroID）；非英雄卡返回 0。

    实测 20010 -> 2010（m_HeroID 就是 Unit 表的 m_ID）。
    """
    try:
        row = _muf_item(item_id)
        # Soldier cards and shards also carry m_HeroID, but refer to soldier
        # units (8xxx), not roster heroes. Only ItemType.Hero (4) creates heroes.
        if int((item(item_id) or {}).get('itype') or 0) != 4:
            return 0
        return max(0, int(row.get("m_HeroID") or 0))
    except (TypeError, ValueError):
        return 0


def item_choose_num(item_id):
    """>0 = 多选一（客户端必须给 vChooseItemId）。"""
    try:
        return max(0, int(_muf_item(item_id).get("m_ChooseNum") or 0))
    except (TypeError, ValueError):
        return 0


def item_batch_open(item_id):
    """>0 = 允许批量开（走 10323）。"""
    try:
        return max(0, int(_muf_item(item_id).get("m_BatchOpen") or 0))
    except (TypeError, ValueError):
        return 0


def item_use_max_once(item_id):
    """单次使用上限（0 = 不限）。"""
    try:
        return max(0, int(_muf_item(item_id).get("m_OneTimeUseMaxNum") or 0))
    except (TypeError, ValueError):
        return 0


def item_composite(item_id):
    """背包道具的组合配方（Item.m_ComboNum / m_ComboItem）。

    返回 ``{"need": int, "items": [(itemId, num), ...]}``；没有可用配方
    时返回 None。这是 10313/10329 的唯一配置真值。
    """
    row = _muf_item(item_id)
    try:
        need = int(row.get("m_ComboNum") or 0)
    except (TypeError, ValueError):
        need = 0
    items = []
    for pair in (row.get("m_ComboItem") or []):
        try:
            iid, num = int(pair[0]), int(pair[1])
        except (TypeError, ValueError, IndexError):
            continue
        if iid > 0 and num > 0:
            items.append((iid, num))
    if need <= 0 or not items:
        return None
    return {"need": need, "items": items}


# ---------------------------------------------------------------- 买体力（阶段497）
# 客户端 `PlayerData._RefreshDiamondLimit`（main/11）：
#     times = mtPlayerData:GetEnergyBuyTimes()
#     cost  = CData_DiamondStrength:GetValue_ByCount(math.min(times + 1, ?)).m_Cost  -- 缺省 60
# 也就是**第 N 次买体力花多少钻石**由 DiamondStrength 按次数查表。
# 这张表 cfg469 没导（只有 23 张表），从 muf 权威导出读。
MUF_DIAMOND = os.environ.get(
    "WOR_MUF_DIAMOND", os.path.join(_MUF_DIR, "DiamondStrength.json"))

_diamond_cache = []


def _load_diamond_strength():
    if _diamond_cache:
        return _diamond_cache
    try:
        with io.open(MUF_DIAMOND, encoding="utf-8") as fp:
            d = json.load(fp)
        hdr, rows = d["hdr"], d["rows"]
        ix = {h: i for i, h in enumerate(hdr)}
        ci, ki = ix.get("m_Count"), ix.get("m_Cost")
        if ci is None or ki is None:
            raise KeyError("DiamondStrength.json 缺列")
        for r in rows:
            if ci < len(r) and ki < len(r) and r[ci] is not None:
                _diamond_cache.append((int(r[ci]), int(r[ki])))
        _diamond_cache.sort()
    except Exception as e:  # noqa: BLE001
        print("[cfg469] DiamondStrength 读取失败（买体力按 60 兜底）: %r" % (e,),
              file=sys.stderr)
    return _diamond_cache


def diamond_strength_table():
    """[(m_Count, m_Cost)] —— 实测 30 行：1..19 都是 60，20/21=80，
    22/23=120，24/25=180，26/27=260，28/29=380，30=540。"""
    return list(_load_diamond_strength())


def diamond_cost_for_buy(times_bought, default=60):
    """已买 `times_bought` 次之后，**下一次**买体力要花多少钻石。

    越界（表只有 30 行）时取最后一档 —— 比「回落到 60」更符合原意，
    否则第 31 次之后价格会突然跳水。
    """
    tab = _load_diamond_strength()
    if not tab:
        return int(default)
    n = int(times_bought or 0) + 1
    for cnt, cost in tab:
        if cnt >= n:
            return int(cost)
    return int(tab[-1][1])


def buy_stamina_tiers():
    """CommonConfig.vBuyStamina = '4,60;3,200;' -> [(4, 60), (3, 200)]。

    ⚠️ 语义**部分推断**（详见 `_docs/阶段497_用道具与体力购买.md` §二）：
      实测客户端发包 `10183{iCostNum=60, uiBuyNum=1}` 与 DiamondStrength
      第一档 60 完全一致，所以**钻石买体力走 DiamondStrength**（这是硬证据）；
      而 vBuyStamina 的两段更像「用道具换体力」的档位表
      （4=钻石 60 点 / 3=体力 200），本函数只如实暴露，不参与扣费。
    """
    raw = common_config("vBuyStamina") or ""
    out = []
    for part in str(raw).replace(";", "\n").split("\n"):
        f = [x.strip() for x in part.split(",") if x.strip()]
        if len(f) < 2:
            continue
        try:
            iid, num = int(f[0]), int(f[1])
        except ValueError:
            continue
        if iid > 0 and num > 0:
            out.append((iid, num))
    return out


def energy_daily_buy_limit(default=60):
    """CommonConfig.uiEnergyDailyBuyLimit = 60（每天最多买几次体力）。"""
    try:
        v = common_config("uiEnergyDailyBuyLimit")
        if v is not None:
            return max(0, int(float(v)))
    except (TypeError, ValueError):
        pass
    return int(default)


def friend_point_to_energy(default=(150, 30)):
    """CommonConfig.vFriendPointToEnergyNum = '150;30' -> (150, 30)。

    语义（字节码推断，见 §三）：
      · `FriendsData.GetFriendHertRate`（main/75）把这两段拆成
        `m_FriendHertRate1` / `m_FriendHertRate2`；
      · `PlayerData.SetFriendHeartNum`（main/130）里
        `Broadcast(FriendHeartNum_Changed, (旧-新) * GetFriendHertRate())`
        —— 第二段被当**换算比例**用；
      · `Form_UseEnergy._RefreshFriendHeart`（main/12）用 `math.floor` 算可换次数，
        说明第一段是「一次兑换消耗的友情点」。
      ⇒ 第一段 = 每次消耗的友情点，第二段 = 每次获得的体力。
      两个值都可用 `WOR_FRIEND_COST` / `WOR_FRIEND_ENERGY` 覆盖（万一实测反了，
      不用改代码）。
    """
    a, b = default
    raw = common_config("vFriendPointToEnergyNum")
    if raw:
        nums = []
        for part in str(raw).replace(";", " ").split():
            try:
                nums.append(int(float(part)))
            except ValueError:
                continue
        if len(nums) >= 2 and nums[0] > 0 and nums[1] > 0:
            a, b = nums[0], nums[1]
    try:
        a = int(os.environ.get("WOR_FRIEND_COST", a) or a)
        b = int(os.environ.get("WOR_FRIEND_ENERGY", b) or b)
    except (TypeError, ValueError):
        pass
    return max(1, int(a)), max(1, int(b))


# 实测的真实货币 id（Item 表前几行；名字与图标资源名都在表里）
# —— 旧实现用的 1001/1002 是自造的，客户端查不到 → 背包里只有数字、没名字图标。
#    这是 A3/A4 的根因，换成真值后名称与图标立刻就有了。
GOLD = 1            # 金币        m_ItemRes='Item_0001'
CMD_EXP = 2         # 指挥官经验   'Item_0002'
ENERGY = 3          # 体力        'Item_0003'
DIAMOND = 4         # 钻石        'Item_0004'
HERO_EXP_POTION = 5  # 英雄经验药水  'Item_0005'

# 常用货币/道具的真实 id（全部从 Item 表按名字核过，不再硬编码任何自造 id）
COMMON_IDS = {
    "金币": GOLD, "指挥官经验": CMD_EXP, "体力": ENERGY,
    "钻石": DIAMOND, "英雄经验药水": HERO_EXP_POTION,
    "稀有召唤水晶": 8, "传说召唤水晶": 22,
    "史诗觉醒币": 25, "传说觉醒币": 26,
    "稀有英雄魂石": 16001, "史诗英雄魂石": 16002, "传说英雄魂石": 16003,
    "稀有技能晶石": 13002, "史诗技能晶石": 14002, "传说技能晶石": 15002,
    "2星通灵体": 12001, "3星通灵体": 13001,
    "小型体力药水": 1001, "大型体力药水": 2001,
}


def currency_items():
    """{名字: itemId} —— 上层挑奖励一律走这里，避免再出现自造 id。"""
    return dict(COMMON_IDS)


# ---------------------------------------------------------------- 其它表
def equip(id_):
    return _get("EquipBase", "m_Equipid").get(int(id_))


def artifact(id_):
    return _get("Artifact", "m_Id").get(int(id_))


def shop_products():
    ik = idx("Shop")
    out = []
    for r in rows("Shop"):
        d = {n: (r[ik[n]] if ik[n] < len(r) else None) for n in ik}
        if d.get("m_PutOnShelf") in (0, None):
            continue
        out.append(d)
    out.sort(key=lambda d: (d.get("m_ShelfId") or 0, d.get("m_ProductIndex") or 0))
    return out


def skin(id_):
    return _get("Skin", "m_SkinId").get(int(id_))


def lottery(id_):
    return _get("Lottery", "m_ID").get(int(id_))


def hero_level(lv):
    return _get("HeroLevel", "m_HeroLevel").get(int(lv))


def unit(id_):
    return _get("Unit", "m_ID").get(int(id_))


# ---------------------------------------------------------------- 自检
def _selftest():
    fails = []
    T = tables()
    print("数据源 %s" % CFG)
    print("表数 %d，meta=%s" % (len(T), _doc.get("meta")))
    if len(T) < 10:
        fails.append("表太少(%d)" % len(T))

    print()
    print("① 主线章节（应为 11 章 / 152 关）")
    chs = chapters()
    n_stage = len(stage_ids())
    print("   章数=%d 关数=%d" % (len(chs), n_stage))
    for c in chs:
        st = stages_of_chapter(c["m_ChapterId"])
        print("   %-6s %-8s type=%-3s idx=%-3s stages=%-3d %s..%s"
              % (c["m_ChapterId"], (c["m_mChapterName"] or "").strip(),
                 c["m_ChapterTypeId"], c["m_ChapterIndex"], len(st),
                 st[0] if st else "-", st[-1] if st else "-"))
    if len(chs) != 11:
        fails.append("主线章数 %d != 11" % len(chs))
    if n_stage != 152:
        fails.append("主线关数 %d != 152" % n_stage)

    print()
    print("② 章节链自洽：本章 m_PreStageId 必须指向**更早章里真实存在的**关卡")
    # 注意：不是「等于上一章最后一关」——实测 1010(九-II) 的 m_PreStageId=1009016，
    # 而 1009(九-I) 的末关是 1009017。也就是说 1009 与 1010 是**并行支线**，
    # 从 1009016 分叉。第一版断言写成「等于上一章末关」，把这条真实设计判成了错误。
    seen = set()
    prev_last = None
    for c in chs:
        st = stages_of_chapter(c["m_ChapterId"])
        pre = c.get("m_PreStageId")
        if pre in (None, 0):
            ok = not seen                    # 首章无前置
            kind = "(首章)"
        else:
            # 前置必须是**已在更早章出现过**的关卡（否则链断了）。
            # 「等于上一章末关」= 线性；「指向上一章靠前的关」= 支线（实测 1010）。
            ok = pre in seen
            kind = "线性" if pre == prev_last else "支线"
        print("   [%s] ch=%-6s pre=%-9s prev_last=%-9s %s"
              % ("OK" if ok else "!!", c["m_ChapterId"], pre, prev_last, kind))
        if not ok:
            fails.append("章节链断了 ch=%s pre=%s" % (c["m_ChapterId"], pre))
        seen.update(st)
        prev_last = st[-1] if st else prev_last

    print()
    print("③ 关键关卡有真实字段")
    for sid in (1001001, 1001009, 1002001, 1011015):
        s = stage(sid)
        if not s:
            print("   [!!] %s 缺" % sid)
            fails.append("缺关卡 %s" % sid)
            continue
        print("   [OK] %-8s chapter=%-6s wave=%-9s hp=%-6s lv=%-4s desc=%s"
              % (sid, s.get("m_ChapterId"), s.get("m_StageWaveId"),
                 s.get("m_StageHp"), s.get("m_StageLv"), s.get("m_mStageIdDesc")))

    print()
    print("④ 星级条件（A2）")
    cs = star_conditions()
    print("   条件表 %d 行；CData_Stage.m_StarCondition 是**每关自己的**列表" % len(cs))
    for cid in sorted(cs)[:4]:
        d = cs[cid]
        print("   %-4s %-16s type=%-3s must=%-2s star=%-2s %s"
              % (cid, d.get("m_Desc"), d.get("m_Type"), d.get("m_IsMust"),
                 d.get("m_StarCount"), d.get("m_mConditionText")))
    if not cs:
        fails.append("无星级条件")
    for sid in (1001001, 1001002, 1002001, 1009001):
        v = stage_star_conditions(sid)
        print("   %-8s m_StarCondition = %s  → 达成(3星) %s"
              % (sid, v, achieved_conditions(sid, 3)))
        if not v:
            fails.append("关卡 %s 无 m_StarCondition" % sid)
    # 断言：达成列表必须是展示列表的子集，且 0 星为空、满星为全集
    for sid in (1001001, 1001002, 1002001):
        full = stage_star_conditions(sid)
        if achieved_conditions(sid, 0) != []:
            fails.append("%s 0 星不该有达成条件" % sid)
        got = achieved_conditions(sid, 3)
        if not set(got) <= set(full):
            fails.append("%s 达成条件不在展示列表里" % sid)

    print()
    print("⑤ 物品（A3/A4）")
    for iid in (GOLD, CMD_EXP, ENERGY, 8, 12001, 13001):
        it = item(iid)
        print("   %-6s %s" % (iid, ("%s / %s / q=%s" % (it["name"], it["res"], it["quality"]))
                              if it else "缺"))
    if not item(GOLD) or not item(GOLD)["res"]:
        fails.append("金币(id=1) 无名称/图标资源")

    print()
    print("⑥ 波次（A1 战斗数据）")
    print("   有 StageWave 数据: %s" % has_wave_data())
    miss = 0
    for sid in stage_ids():
        w = stage_wave_ids(sid)
        if w and not waves(w[0]):
            miss += 1
    print("   主线 152 关里没有波次行的: %d" % miss)

    print()
    if fails:
        print("自检失败 %d 项：%s" % (len(fails), fails))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(_selftest())
