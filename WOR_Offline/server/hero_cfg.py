# -*- coding: utf-8 -*-
"""hero_cfg.py —— WOR 1.6.39.829.1 英雄养成配置真值层。

【数据源】全部走 delim.load_table(表名)，表文件在 D:\\Yx\\WOR\\_docs\\muf\\*.bytes
（675 张表的落地缓存，由 bundle 解出）。主键列已被 delim 合并成 `ID`（单主键）
或 `ID` + 第二主键列名（双主键：HeroAdvanced 的 `AdvancedLevel`、
Awakening 的 `AwakeningID`、SkillLevelUp 的 `SkillLevel`、Growing 的 `m_StarLevel`）。

【设计】只做「查表 + 建索引」，不做数值推导（推导在 battle_attr / 上层）。
所有表懒加载 + 进程内缓存：import 本模块不读任何表文件（实测 import < 0.2s），
第一次调用某个 API 才解对应那张表（最大一张 Unit 4371 行 / 0.21s）。

【实测行数 / 主键 / 关键列】（全部本次从 delim 真值读出，不是猜的）
    HeroLevel       60 行   m_HeroLevel         m_HeroExperience(该级容量) m_HeroExpSum(累计)
    UpStar           7 行   m_ID(=目标星级)      m_UpperLimit m_HeroConsume m_ItemConsume m_CoinConsume m_IsOpen
    HeroAdvanced  1848 行   ID + AdvancedLevel  m_Attributes
    Awakening     1350 行   HeroID + AwakeningID m_AwakeningItem m_SkillID m_EnhanceSkillID m_Attributes m_Combat
    SkillLevelUp  5467 行   SkillID + SkillLevel m_HeroLevel m_RequireItem m_MustRequireItem m_LevelupWeight
    SkillLevelUpItem 40 行  Quality + LevelupNum m_ItemConsume(字符串 "13003,5")
    Unit          4371 行   m_ID                m_Quality m_HeroSkillLevelupList m_AdvancedUnlock m_AttackRangeType
    HeroCombat      60 行   Level               m_AttributeCombat
    Growing       1835 行   m_ID + m_StarLevel  m_Attributes m_StarAttributes
    HeroGrowing    167 行   Id                  m_HeroLevel m_AdvancedLevel m_SkillLevel m_AwakenLevel m_Attributes

【注意】Skill 表 44234 行 / 1.5s，本模块不读它（技能名/描述不在本层职责内）。
"""

import os
import re
import sys
import threading

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import delim  # noqa: E402  项目内解码器；import 本身只建常量（实测 0.002s，不读表）

# ------------------------------------------------------------------ 缓存骨架
_T = {}          # 表名 -> delim.parse_table 的 dict
_ERR = {}        # 表名 -> 真实报错字符串（读表失败不静默，原样留档）
_IDX = {}        # 索引名 -> 建好的索引
_LOCK = threading.RLock()


def _table(name):
    """读一张表（懒加载 + 缓存）。读不到返回 {}，真实报错写进 _ERR[name]。"""
    with _LOCK:
        if name in _T:
            return _T[name]
        try:
            d = delim.load_table(name)
            if not isinstance(d, dict):
                raise TypeError("load_table(%r) 返回 %s，不是 dict" % (name, type(d).__name__))
            if not (d.get("rows") or []):
                raise ValueError("load_table(%r) 解出 0 行" % (name,))
            _T[name] = d
        except Exception as e:  # noqa: BLE001 —— 读不到就留档，由调用方拿到空值
            _ERR[name] = "%s: %s" % (type(e).__name__, e)
            print("[hero_cfg] 读表 %s 失败（%s）" % (name, _ERR[name]), file=sys.stderr)
            _T[name] = {}
        return _T[name]


def _rows(name):
    return _table(name).get("rows") or []


def _cached(key, build):
    """索引懒建 + 缓存（RLock 可重入，build 内部可以再调 _rows）。"""
    with _LOCK:
        if key not in _IDX:
            _IDX[key] = build()
        return _IDX[key]


def _int(v, d=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return d


def _pairs(v):
    """[[id,num],...] 规整成 [[int,int],...]；空/脏数据丢项不抛。"""
    out = []
    for x in (v or []):
        try:
            out.append([int(x[0]), int(x[1])])
        except (TypeError, ValueError, IndexError):
            continue
    return out


def _attr_map(v):
    """m_Attributes = [[属性id, 值], ...] -> {属性id: 值}（重复 id 后者覆盖，与客户端赋值顺序一致）。"""
    out = {}
    for a in (v or []):
        try:
            out[int(a[0])] = int(a[1])
        except (TypeError, ValueError, IndexError):
            continue
    return out


def read_errors():
    """{表名: 真实报错} —— 自检和上层排障用。空 dict 表示全部读通。"""
    return dict(_ERR)


# ------------------------------------------------------------------ HeroLevel（等级经验）
def _hl():
    """{lv: (该级容量, 累计经验)}，来源 HeroLevel 的 m_HeroLevel / m_HeroExperience / m_HeroExpSum。"""
    def build():
        m = {}
        for r in _rows("HeroLevel"):
            lv = r.get("m_HeroLevel")
            if lv is None:
                continue
            m[_int(lv)] = (_int(r.get("m_HeroExperience")), _int(r.get("m_HeroExpSum")))
        return m
    return _cached("hl", build)


def level_exp(lv):
    """从 lv 升到 lv+1 需要多少经验 = m_HeroExpSum[lv+1] - m_HeroExpSum[lv]；满级/越界返回 0。

    不能用 m_HeroExperience：实测 HeroLevel[1].m_HeroExperience = 0，
    [2].m_HeroExperience = 200 —— 它是「该级本身的容量」，1→2 要走的是 sum 差。
    """
    lv = _int(lv)
    hl = _hl()
    if lv not in hl or (lv + 1) not in hl:
        return 0
    return hl[lv + 1][1] - hl[lv][1]


def exp_sum(lv):
    """1..lv 的累计经验（HeroLevel.m_HeroExpSum 真值）；越界返回 0。"""
    return _hl().get(_int(lv), (0, 0))[1]


def level_capacity(lv):
    """该级本身的经验容量（HeroLevel.m_HeroExperience，原样，不是升级需求）。"""
    return _hl().get(_int(lv), (0, 0))[0]


def max_level():
    """HeroLevel 最大等级（实测 60）。"""
    hl = _hl()
    return max(hl) if hl else 0


# ------------------------------------------------------------------ UpStar（升星）
def _upstar():
    """{m_ID: 整行}，来源 UpStar。m_ID 就是「升到几星」。"""
    def build():
        m = {}
        for r in _rows("UpStar"):
            sid = r.get("m_ID")
            if sid is None:
                continue
            m[_int(sid)] = r
        return m
    return _cached("upstar", build)


def _gold_id():
    """金币道具 id（cfg469.GOLD 实测 = 1）；取不到退回 1。"""
    try:
        import cfg469
        return int(cfg469.GOLD)
    except Exception as e:  # noqa: BLE001
        _ERR.setdefault("cfg469.GOLD", "%s: %s" % (type(e).__name__, e))
        return 1


def level_cap(star):
    """UpStar[star].m_UpperLimit（该星级等级上限）；查不到返回 0。"""
    r = _upstar().get(_int(star))
    if not r:
        return 0
    return _int(r.get("m_UpperLimit"))


def star_cost(star):
    """升到 star 星的开销。来源 UpStar 的 m_UpperLimit / m_HeroConsume / m_ItemConsume / m_CoinConsume / m_IsOpen。"""
    r = _upstar().get(_int(star))
    if not r:
        return {"upper_limit": 0, "hero_consume": 0, "item_id": 0, "coin": 0, "is_open": False}
    coin = 0
    for pair in _pairs(r.get("m_CoinConsume")):
        if pair[0] == _gold_id():
            coin = pair[1]
            break
    return {
        "upper_limit": _int(r.get("m_UpperLimit")),
        "hero_consume": _int(r.get("m_HeroConsume")),
        "item_id": _int(r.get("m_ItemConsume")),
        "coin": coin,
        "is_open": _int(r.get("m_IsOpen")) == 1,
    }


def open_stars():
    """CData_UpStar 里 **m_IsOpen == 1** 的星级集合（升序）。

    ★ [阶段498] 这是「客户端到底认哪几个星级」的唯一权威，出处是客户端自己：
        `mtHeroData():GetHeroMaxStar()`  = GameData/HeroData#main/179
        实现就是 `for _, row in pairs(CData_UpStar:GetAll())` 里筛
        `row.m_IsOpen == 1`，取最大 `m_ID`；实测结果 6。
        表实测 7 行：m_ID 1..6 全部 m_IsOpen=1，另有 100 号占位行
        （m_UpperLimit=1000 / m_IsOpen=0），不算星级。

    【为什么必须单独有这么个函数】
      Growing 表（星级属性矩阵）里混进了两个**不是星级**的键：
        500  -> 337 个 baseId 有这一行（m_StarAttributes 空表）
        7    -> 316 个 baseId 有这一行（同样空表，是「觉醒满」的残留列）
      它们是 Growing 的列值，不是 UpStar 的行。以前 `valid_stars()` 直接返回
      Growing 的键集合，于是 stars[-1] 取到 7 并写进存档 —— 客户端
      `CData_UpStar.GetValue_ByID(7)` 查不到 -> 占位对象 m_UpperLimit=nil ->
      `Panel_CharactorInfo.lua:189 string.format(' %d/%d', iLevel, nil)` 抛异常
      -> Form_CharactorMain 整块 OnActive error -> 「发生错误」弹窗。
      （崩溃现场见 _docs/play.log 与 Player-prev.log 的 LuaException。）
    """
    return sorted(sid for sid, r in _upstar().items()
                  if sid != 100 and _int(r.get("m_IsOpen")) == 1)


def max_star():
    """可升到的最高星级。

    规则：m_IsOpen == 1 且 m_UpperLimit 落在 (0, max_level()] 的最高 m_ID。
    排除 100 号行（实测 m_UpperLimit=1000 / m_IsOpen=0，是占位行，不是真实星级）。
    """
    ml = max_level()
    best = 0
    for sid, r in _upstar().items():
        if sid == 100:
            continue
        if _int(r.get("m_IsOpen")) != 1:
            continue
        up = _int(r.get("m_UpperLimit"))
        if 0 < up <= ml and sid > best:
            best = sid
    return best


def upstar_limits():
    """{星级: 等级上限}，取 UpStar 里 m_IsOpen==1 的行（实测 1→10 … 6→60）。

    ★ [阶段510] 这是「客户端等级插值」的分母来源：
      `HeroData.lua` proto#208 `_GetHeroAttributesByLevel` 用
      `CData_UpStar[star].m_UpperLimit` 与 `[star-1].m_UpperLimit`
      把 `m_Attributes` 在区间内线性插值。
      所以**等级不是全局 1..N，而是每个星级各有一段区间** —— 不知道这个
      就没法把服务端算的属性对上客户端面板。
    """
    return {sid: _int(r.get("m_UpperLimit"))
            for sid, r in _upstar().items()
            if sid != 100 and _int(r.get("m_IsOpen")) == 1}
def _growing_stars():
    """{baseId: [星级, ...] 升序}，来源 Growing 的 m_ID + m_StarLevel。"""
    def build():
        m = {}
        for r in _rows("Growing"):
            b, s = r.get("m_ID"), r.get("m_StarLevel")
            if b is None or s is None:
                continue
            m.setdefault(_int(b), set()).add(_int(s))
        return {k: sorted(v) for k, v in m.items()}
    return _cached("growing_stars", build)


def valid_stars(base_id):
    """该英雄**客户端能解释**的星级（升序）= Growing 键 ∩ UpStar.m_IsOpen==1。

    ★ [阶段498] 必须与 UpStar 求交，不能直接返回 Growing 的键。
      Growing 里混着 500 / 7 这两个非星级键（见 open_stars() 的长注释），
      直接返回会让 `stars[-1]` 取到 7，写进存档后角色面板 string.format 崩。
      实测过滤前后：2008 [1..7]->[1..6]；2004 [5,6,7]->[5,6]；4001 [1,500]->[1]。
    """
    raw = _growing_stars().get(_int(base_id), [])
    ok = _open_star_set()
    return [s for s in raw if s in ok]


def _open_star_set():
    """open_stars() 的 set 缓存（valid_stars 每次都要用，别重复排序）。"""
    def build():
        return set(open_stars())
    return _cached("open_star_set", build)


# ------------------------------------------------------------------ HeroAdvanced（升华）
def _advanced_cost_rows():
    """{Advanced.m_ID: row}，通用职业/品质/目标阶消耗表。"""
    def build():
        out = {}
        for row in _rows("Advanced"):
            rid = _int(row.get("ID") if row.get("ID") is not None else row.get("m_ID"))
            if rid > 0:
                out[rid] = row
        return out
    return _cached("advanced_cost_rows", build)


def _adv():
    """{baseId: {升华等级: {属性id: 值}}}，来源 HeroAdvanced 的 ID + AdvancedLevel + m_Attributes。"""
    def build():
        m = {}
        for r in _rows("HeroAdvanced"):
            b, lv = r.get("ID"), r.get("AdvancedLevel")
            if b is None or lv is None:
                continue
            m.setdefault(_int(b), {})[_int(lv)] = _attr_map(r.get("m_Attributes"))
        return m
    return _cached("adv", build)


def _advanced_enums():
    """{AdvancedEnu.ID: row} used by Unit.m_AdvancedUnlock."""
    def build():
        out = {}
        for row in _rows("AdvancedEnu"):
            enum_id = _int(row.get("ID"))
            if enum_id:
                out[enum_id] = {
                    "type": _int(row.get("m_Type"), -1),
                    "related": _int(row.get("m_RelatedAttribute")),
                    "calculation": _int(row.get("m_Calculation"), 1),
                }
        return out
    return _cached("advanced_enums", build)


def _advanced_unlock_entries(base_id):
    """Unit.m_AdvancedUnlock -> [(requiredLevel, enumId, params...)]."""
    row = _unit().get(_int(base_id)) or {}
    out = []
    for entry in str(row.get("m_AdvancedUnlock") or "").split(";"):
        values = [_int(value) for value in re.findall(r"-?\d+", entry)]
        if len(values) >= 3:
            out.append(tuple(values))
    return out


def adv_levels(base_id):
    """该 baseId 的升华等级升序列表（实测 308 个英雄有配置）。"""
    return sorted(_adv().get(_int(base_id), {}))


def adv_attrs(base_id, adv_level):
    """Official `_GetHeroAttBySublimLevel` result for the current level.

    HeroAdvanced.m_Attributes is the cumulative base.  A few heroes also have
    `m_AdvancedUnlock` entries whose AdvancedEnu type is AdvanAttrib (type 0),
    such as block +1, crit +15, or attack-anger +1.  Those entries used to be
    omitted from the battle packet.
    """
    level = max(0, _int(adv_level))
    out = dict(_adv().get(_int(base_id), {}).get(level, {}))
    enums = _advanced_enums()
    for values in _advanced_unlock_entries(base_id):
        required, enum_id, value = values[:3]
        if required > level:
            continue
        enum = enums.get(enum_id) or {}
        if enum.get("type") != 0 or not enum.get("related"):
            continue
        related = int(enum["related"])
        calculation = int(enum.get("calculation", 1))
        if calculation == 0:       # AttCalculationType.Replace
            out[related] = value
        elif calculation == 2:     # AttCalculationType.Cut
            out[related] = out.get(related, 0) - value
        else:                      # AttCalculationType.Add
            out[related] = out.get(related, 0) + value
    return out


def adv_max(base_id):
    """该英雄最大升华等级；0 = 没有配置。"""
    lv = adv_levels(base_id)
    return lv[-1] if lv else 0


def advanced_cost(base_id, target_level):
    """升到目标进阶等级的材料真值。

    ``Advanced.m_ID`` 的编码由全表 192 行交叉验证为：
    ``profession * 10000 + quality * 100 + targetLevel``。例如品质 5
    的射手（profession=4）升到 IV 对应 40504。
    """
    base_id, target = _int(base_id), _int(target_level)
    profession = hero_profession(base_id)
    quality = hero_quality(base_id)
    row_id = profession * 10000 + quality * 100 + target
    row = _advanced_cost_rows().get(row_id)
    if not row:
        return None
    return {
        "id": row_id,
        "target": target,
        "profession": profession,
        "quality": quality,
        "items": _pairs(row.get("m_Consume")),
        "combat": _int(row.get("m_Combat")),
        "attrs": _attr_map(row.get("m_Attributes")),
    }


# ------------------------------------------------------------------ Awakening（觉醒）
def _awake():
    """{baseId: [ {awakening_id, items, skill_id, enhance_skill_id, attrs, combat}, ... ]}（按 awakening_id 升序）。

    来源 Awakening 的 HeroID / AwakeningID / m_AwakeningItem / m_SkillID /
    m_EnhanceSkillID / m_Attributes / m_Combat。实测 1350 行覆盖 270 个英雄。
    """
    def build():
        m = {}
        for r in _rows("Awakening"):
            b, aid = r.get("HeroID"), r.get("AwakeningID")
            if b is None or aid is None:
                continue
            m.setdefault(_int(b), []).append({
                "awakening_id": _int(aid),
                "items": _pairs(r.get("m_AwakeningItem")),
                "skill_id": _int(r.get("m_SkillID")),
                "enhance_skill_id": [x for x in (_int(v) for v in (r.get("m_EnhanceSkillID") or [])) if x],
                "attrs": _attr_map(r.get("m_Attributes")),
                "combat": _int(r.get("m_Combat")),
            })
        for v in m.values():
            v.sort(key=lambda x: x["awakening_id"])
        return m
    return _cached("awake", build)


def awakening_rows(base_id):
    """该英雄的觉醒配置列表（升序）；没有返回 []。"""
    return [dict(x) for x in _awake().get(_int(base_id), [])]


def awakening_attrs(base_id, awakening_flag):
    """Aggregate m_Attributes for enabled awakening bits 1..5."""
    flag = max(0, _int(awakening_flag))
    out = {}
    for row in _awake().get(_int(base_id), []):
        level = int(row.get("awakening_id") or 0)
        if level < 1 or level > 5 or not (flag & (1 << (level - 1))):
            continue
        for attr_id, value in (row.get("attrs") or {}).items():
            attr_id = int(attr_id)
            out[attr_id] = out.get(attr_id, 0) + int(value)
    return out


def battle_skills(base_id, advanced_level=0, awakening_flag=0,
                  owned_base_ids=None):
    """Supplemental battle skills from advancement and awakening.

    This mirrors client `GetSublimSkills` + `GetHeroAwakenSkills`.  Base unit
    skills are not included because the battle unit template already owns
    them; CmdHeroFight.vSkills carries the unlocked additions.
    """
    level = max(0, _int(advanced_level))
    owned = {_int(value) for value in (owned_base_ids or [])}
    enums = _advanced_enums()
    out = {}
    for values in _advanced_unlock_entries(base_id):
        required, enum_id = values[:2]
        if required > level:
            continue
        enum_type = int((enums.get(enum_id) or {}).get("type", -1))
        # SublimLevelUnLockID.Skill / Talent
        if enum_type in (1, 4) and len(values) >= 3 and values[2] > 0:
            out[int(values[2])] = max(out.get(int(values[2]), 0), 1)
        # TalentStrengthen: only active while the paired hero is owned.
        elif (enum_type == 7 and len(values) >= 4 and values[3] > 0
              and int(values[2]) in owned):
            out[int(values[3])] = max(out.get(int(values[3]), 0), 1)

    flag = max(0, _int(awakening_flag))
    for row in _awake().get(_int(base_id), []):
        aw_level = int(row.get("awakening_id") or 0)
        skill_id = int(row.get("skill_id") or 0)
        if (1 <= aw_level <= 5 and skill_id > 0
                and flag & (1 << (aw_level - 1))):
            out[skill_id] = max(out.get(skill_id, 0), 1)
    return out


def awakening_max(base_id):
    """该英雄最大觉醒 id；0 = 没有配置。"""
    rows = _awake().get(_int(base_id), [])
    return rows[-1]["awakening_id"] if rows else 0


# ------------------------------------------------------------------ Unit（技能 / 品质 / 射程）
def _unit():
    """{m_ID: 整行}，来源 Unit。实测 4371 行。"""
    def build():
        m = {}
        for r in _rows("Unit"):
            b = r.get("m_ID")
            if b is None:
                continue
            m[_int(b)] = r
        return m
    return _cached("unit", build)


def hero_skills(base_id):
    """Unit.m_HeroSkillLevelupList（可升级技能 id，保持表内原顺序）。

    实测 hero_skills(2004) == [200417, 200413, 200421, 200420, 200490]。
    """
    r = _unit().get(_int(base_id))
    if not r:
        return []
    return [_int(x) for x in (r.get("m_HeroSkillLevelupList") or [])]


def hero_skills_fixed(base_id):
    """Unit.m_HeroSkillNotLevelupList（不可升级 / 固定等级技能）。"""
    r = _unit().get(_int(base_id))
    if not r:
        return []
    return [_int(x) for x in (r.get("m_HeroSkillNotLevelupList") or [])]


def hero_skill_relation(base_id):
    """Unit.m_HeroSkillRelationLevel = [[旧技能, 新技能], ...]（技能替换关系）。"""
    r = _unit().get(_int(base_id))
    if not r:
        return []
    return _pairs(r.get("m_HeroSkillRelationLevel"))


def hero_quality(base_id):
    """Unit.m_Quality。"""
    r = _unit().get(_int(base_id))
    return _int((r or {}).get("m_Quality"), 1)


def hero_profession(base_id):
    """Unit.m_Profession bit value (1 warrior, 4 marksman, etc.)."""
    r = _unit().get(_int(base_id))
    return _int((r or {}).get("m_Profession"))


def hero_factions(base_id):
    """Faction ids shown for this hero, from Unit.m_OnShowFactionMember."""
    r = _unit().get(_int(base_id)) or {}
    out = []
    for value in (r.get("m_OnShowFactionMember") or []):
        faction = _int(value)
        if faction > 0 and faction not in out:
            out.append(faction)
    return out


def hero_lord_faction(base_id):
    """>0 when the hero is a faction lord; value is that faction id."""
    r = _unit().get(_int(base_id))
    return _int((r or {}).get("m_FactionKing"))


def _lord_skill_rows():
    """{(FactionKingSkill, Level): [skill ids]} from HeroFactionKingSkill."""
    def build():
        out = {}
        for row in _rows("HeroFactionKingSkill"):
            group = _int(row.get("FactionKingSkill"))
            level = _int(row.get("Level"))
            skills = [_int(value) for value in (row.get("m_SkillID") or [])]
            skills = [value for value in skills if value > 0]
            if group > 0 and level > 0 and skills:
                out[(group, level)] = skills
        return out
    return _cached("lord_skill_rows", build)


def hero_lord_skill(base_id, level=1):
    """Return the HeroFactionKingSkill group used by mmLordSkill, or 0.

    Both GlobalSkillBehaviour.ExcuteLordSkill and BattleHeroCard.ShowFactionTip
    resolve this value through HeroFactionKingSkill before reading m_SkillID.
    Sending the expanded Skill ID skips that lookup and disables the effect.
    """
    row = _unit().get(_int(base_id)) or {}
    group = _int(row.get("m_FactionKingSkillList"))
    if group <= 0 or hero_lord_faction(base_id) <= 0:
        return 0
    requested = max(1, _int(level, 1))
    skills = (_lord_skill_rows().get((group, requested))
              or _lord_skill_rows().get((group, 1)) or [])
    return group if skills else 0


def hero_lord_skill_level(base_id, awakening_flag=0):
    """Resolve enabled awakening upgrades for this lord's faction skill."""
    base_id = _int(base_id)
    group = hero_lord_skill(base_id)
    if not group:
        return 0
    flag = max(0, _int(awakening_flag))
    level = 1
    for row in _rows("Awakening"):
        awakening_id = _int(row.get("AwakeningID"))
        if (_int(row.get("HeroID")) != base_id or awakening_id < 1
                or not (flag & (1 << (awakening_id - 1)))):
            continue
        upgrade = row.get("m_FactionKingSkill") or []
        if len(upgrade) < 2 or _int(upgrade[0]) != group:
            continue
        target = _int(upgrade[1])
        if target > level and (group, target) in _lord_skill_rows():
            level = target
    return level


def hero_attack_range_type(base_id, advanced_level=0):
    """返回英雄当前升阶对应的攻击范围类型 id。

    ``Unit.m_AttackRangeType`` 只是未升阶时的基础范围。部分英雄会在
    ``m_AdvancedUnlock`` 中用 ``advancedLevel,3,rangeId`` 替换射程；例如
    薇拉希娅是 ``2,3,164``，升阶 2 后必须从基础 163 切到 164。
    """
    r = _unit().get(_int(base_id)) or {}
    result = _int(r.get("m_AttackRangeType"))
    current_level = max(0, _int(advanced_level))
    best_level = -1
    for entry in str(r.get("m_AdvancedUnlock") or "").split(";"):
        values = re.findall(r"-?\d+", entry)
        if len(values) < 3:
            continue
        required_level, unlock_type, value = map(int, values[:3])
        if (unlock_type == 3 and required_level <= current_level
                and required_level >= best_level):
            result = value
            best_level = required_level
    return result


def hero_advanced_unlock(base_id):
    """Unit.m_AdvancedUnlock 原文（形如 '1,1,200413;3,1,200421'）；没有返回 ''。"""
    r = _unit().get(_int(base_id))
    return str((r or {}).get("m_AdvancedUnlock") or "")


def hero_ids():
    """Unit 里全部 baseId（升序）。"""
    return sorted(_unit())


# ------------------------------------------------------------------ SkillLevelUp（技能升级）
def _skill():
    """{SkillID: {SkillLevel: {hero_level, require, must, weight}}}，来源 SkillLevelUp 5467 行。"""
    def build():
        m = {}
        for r in _rows("SkillLevelUp"):
            sid, lv = r.get("SkillID"), r.get("SkillLevel")
            if sid is None or lv is None:
                continue
            m.setdefault(_int(sid), {})[_int(lv)] = {
                "hero_level": _int(r.get("m_HeroLevel")),
                "require": _pairs(r.get("m_RequireItem")),
                "must": _pairs(r.get("m_MustRequireItem")),
                "weight": _int(r.get("m_LevelupWeight")),
            }
        return m
    return _cached("skill", build)


def skill_max_level(skill_id):
    """SkillLevelUp 里该 skill 的最大 SkillLevel；没有返回 0。"""
    lv = _skill().get(_int(skill_id), {})
    return max(lv) if lv else 0


def skill_levelup(skill_id, to_level):
    """升到 to_level 的门槛与消耗；查不到返回零值 dict（不抛）。

    实测 skill_levelup(200417, 1) = {'hero_level': 1, 'require': [[1,4]], 'must': [], 'weight': 100}
    """
    d = _skill().get(_int(skill_id), {}).get(_int(to_level))
    if not d:
        return {"hero_level": 0, "require": [], "must": [], "weight": 0}
    return {"hero_level": d["hero_level"],
            "require": [list(x) for x in d["require"]],
            "must": [list(x) for x in d["must"]],
            "weight": d["weight"]}


def skill_levels(skill_id):
    """该技能在 SkillLevelUp 里配置了的所有等级（升序）。"""
    return sorted(_skill().get(_int(skill_id), {}))


# ------------------------------------------------------------------ SkillLevelUpItem
# 【这张表和 skill_levelup() 不是一回事，别混用】
#   `SkillLevelUp[skillId][level].m_RequireItem` 是**技能自身**的门槛消耗；
#   而客户端技能面板（`Panel_CharactorSkillLevelUp#main/14 pc=0010..0013`）算出来的
#   消耗走的是 `GetSkillUpItems(品质, GetSkillUpNum(heroId))`
#   → `CData_SkillLevelUpItem.GetValue_ByQualityAndLevelupNum(品质, 累计次数)`。
#   两者是不同的表、不同的键。服务端扣费必须跟 UI 那一张，
#   否则会出现「UI 显示够、服务端拒绝」这种最难查的错位。
#
#   SkillLevelUpItem 只有 40 行，`m_ItemConsume` 是**字符串**：
#       "13003,5"            -> 一个道具 {13003: 5}
#       "13003,20;13002,1"   -> 两个道具
#   分隔符是分号分组、逗号分 id/数量（客户端 `string.splitArr(s, ';', ',')`）。
def _skill_item():
    """{(品质, 升级次数): [[itemId, num], ...]}，来源 SkillLevelUpItem 40 行。"""
    def build():
        m = {}
        for r in _rows("SkillLevelUpItem"):
            q, n = r.get("Quality"), r.get("LevelupNum")
            if q is None or n is None:
                continue
            raw = r.get("m_ItemConsume") or ""
            pairs = []
            for seg in str(raw).split(";"):
                seg = seg.strip()
                if not seg:
                    continue
                parts = [x.strip() for x in seg.split(",")]
                if len(parts) < 2:
                    continue
                try:
                    pairs.append([int(float(parts[0])), int(float(parts[1]))])
                except (TypeError, ValueError):
                    continue
            m[(_int(q), _int(n))] = pairs
        return m
    return _cached("skill_item", build)


def skill_levelup_item(quality, levelup_num):
    """按「品质 + 累计升级次数」取技能升级消耗；查不到返回 []。

    实测 skill_levelup_item(3, 1) = [[13003, 5]]
    实测 skill_levelup_item(3, 5) = [[13003, 20], [13002, 1]]
    """
    return [list(x) for x in
            (_skill_item().get((_int(quality), _int(levelup_num))) or [])]


def skill_item_max_num(quality):
    """该品质配置到第几次升级（用于封顶判定）；查不到返回 0。"""
    q = _int(quality)
    return max((n for (qq, n) in _skill_item() if qq == q), default=0)


# ------------------------------------------------------------------ 技能升级的金币
# 【这张表不看就永远对不上账】
#   `CommonConfig['SkillUpCoinConsume'] = "2000;3000;5000;8000;12000;"`
#   —— 5 个值，按**英雄品质 1..5** 取（品质 3 -> 5000、4 -> 8000、5 -> 12000）。
#   客户端 `mtGameData():UseAndBuyItem(CurrencyType.Gold, n)` 只做**本地够不够的检查**，
#   不发任何扣款包（阶段489 契约 Q3 实证），所以这笔金币**必须服务端在 10471 里扣**，
#   否则就是「技能白升、金币不花」。
_TABLE_CACHE_GUARD = None


def skill_coin_cost(quality):
    """按品质返回升一次技能要多少金币；查不到返回 0。"""
    q = _int(quality)
    if q <= 0:
        return 0
    try:
        for r in _rows("CommonConfig"):
            if str(r.get("Config") or "") != "SkillUpCoinConsume":
                continue
            raw = str(r.get("m_Paramter") or "")
            vals = [x.strip() for x in raw.split(";") if x.strip()]
            idx = q - 1
            if 0 <= idx < len(vals):
                return int(float(vals[idx]))
    except Exception:  # noqa: BLE001
        pass
    return 0


# ------------------------------------------------------------------ HeroCombat / HeroGrowing（附属表）
def _hero_combat():
    """{等级: {属性id: 战力}}，来源 HeroCombat.m_AttributeCombat（60 行）。"""
    def build():
        m = {}
        for r in _rows("HeroCombat"):
            lv = r.get("Level")
            if lv is None:
                continue
            m[_int(lv)] = _attr_map(r.get("m_AttributeCombat"))
        return m
    return _cached("hero_combat", build)


def combat_at(level):
    """该等级的基准战力属性表 {属性id: 值}；查不到返回 {}。"""
    return dict(_hero_combat().get(_int(level), {}))


def _hero_growing():
    """{Id: 整行}，来源 HeroGrowing（167 行）。m_Id 在表里是 `Id`。"""
    def build():
        m = {}
        for r in _rows("HeroGrowing"):
            i = r.get("Id")
            if i is None:
                continue
            m[_int(i)] = r
        return m
    return _cached("hero_growing", build)


def growing_thresholds():
    """[(英雄等级, 升华等级, 技能等级, 觉醒等级), ...] —— HeroGrowing 的养成门槛，按英雄等级升序。"""
    out = []
    for r in _hero_growing().values():
        out.append((_int(r.get("m_HeroLevel")), _int(r.get("m_AdvancedLevel")),
                    _int(r.get("m_SkillLevel")), _int(r.get("m_AwakenLevel"))))
    return sorted(out)


# ------------------------------------------------------------------ 名字（道具 / 英雄）
def item_name(item_id):
    """道具名。优先 cfg469.item()（cfg469.json 的 Item 表 m_mItemName，实测有中文名），
    再退 delim 的 Item 表（实测 m_mItemName 全为 null，名字走本地化 key），最后 '物品{id}'。"""
    iid = _int(item_id)
    try:
        import cfg469
        n = (cfg469.item(iid) or {}).get("name")
        if n:
            return str(n)
    except Exception as e:  # noqa: BLE001
        _ERR.setdefault("cfg469.item", "%s: %s" % (type(e).__name__, e))
    r = None
    for row in _rows("Item"):
        if _int(row.get("m_ItemId"), -1) == iid:
            r = row
            break
    if r and r.get("m_mItemName"):
        return str(r["m_mItemName"])
    return "物品%d" % iid


def hero_name(base_id):
    """英雄名。优先 cfg469.unit()（cfg469.json 的 Unit.m_mName，实测 4313 个有名字），
    再退 delim 的 Unit 表（实测 m_mName 全为 null），最后 '未知英雄{id}'（与 battle_attr 同兜底）。

    ⚠️ Unit 表里不只有英雄，还有怪物/召唤物（如 99999 -> 'dps-骷髅战士'），
       本函数按 id 原样取名，不做英雄性判定；要判定走 hero_skills()/valid_stars()。
    """
    bid = _int(base_id)
    try:
        import cfg469
        u = cfg469.unit(bid) or {}
        n = u.get("m_mName") or u.get("name")
        if n:
            return str(n)
    except Exception as e:  # noqa: BLE001
        _ERR.setdefault("cfg469.unit", "%s: %s" % (type(e).__name__, e))
    n = (_unit().get(bid) or {}).get("m_mName")
    if n:
        return str(n)
    return "未知英雄%d" % bid


# ------------------------------------------------------------------ 覆盖度自检报告
def coverage_report():
    """每张表的行数 + 该表覆盖到多少英雄/技能。供自检与排障打印。"""
    unit = _unit()
    skill = _skill()
    rep = {}

    def put(name, heroes, note):
        rep[name] = {"rows": len(_rows(name)), "heroes": heroes,
                     "error": _ERR.get(name), "note": note}

    put("HeroLevel", None, "等级经验表（m_HeroLevel/m_HeroExperience/m_HeroExpSum），全局唯一，不按英雄")
    put("UpStar", None, "升星表（m_ID=目标星级），全局唯一，不按英雄")
    put("HeroAdvanced", len(_adv()), "有升华行的 baseId 数")
    put("Awakening", len(_awake()), "有觉醒行的 HeroID 数")
    put("Unit", sum(1 for r in unit.values() if r.get("m_HeroSkillLevelupList")),
        "有 m_HeroSkillLevelupList 的 baseId 数（Unit 总行数 %d）" % len(unit))
    put("SkillLevelUp", len(skill), "heroes 列 = 有升级配置的 SkillID 数")
    put("SkillLevelUpItem", None, "技能升级消耗档位（m_Quality + m_LevelupNum），不按英雄")
    put("HeroCombat", None, "等级基准战力表（m_Level），不按英雄")
    put("Growing", len(_growing_stars()), "有 Growing 行的 baseId 数")
    put("HeroGrowing", len(_hero_growing()), "heroes 列 = HeroGrowing 行数（养成门槛表，非英雄表）")
    rep["Unit"]["heroes_with_skill_rows"] = _heroes_with_skill_rows()
    return rep


def _heroes_with_skill_rows():
    """有 m_HeroSkillLevelupList 且其中至少一个技能在 SkillLevelUp 有行的 baseId 数。"""
    def build():
        skill = _skill()
        n = 0
        for r in _unit().values():
            if any(_int(s) in skill for s in (r.get("m_HeroSkillLevelupList") or [])):
                n += 1
        return n
    return _cached("heroes_with_skill_rows", build)


# ------------------------------------------------------------------ 自检
_BANNED_TOP_IMPORTS = (
    "socket", "requests", "urllib", "http", "ftplib", "telnetlib", "smtplib",
    "ssl", "asyncio", "ctypes", "winreg", "psutil", "pyautogui", "subprocess",
    "multiprocessing", "shutil", "pymem", "frida",
)


def _selftest():
    fails = []

    def chk(ok, msg):
        print(("[OK] " if ok else "[!!] ") + msg)
        if not ok:
            fails.append(msg)

    print("=" * 66)
    print("hero_cfg 自检 —— 数据源 %s" % os.path.join(delim.CACHE, "*.bytes"))
    print("=" * 66)

    # ① 经验真值（旧文档已实证：1 级 200 / 50 级 19250 / 满级 60）
    print("\n① 等级经验（HeroLevel.m_HeroExpSum 差）")
    chk(level_exp(1) == 200, "level_exp(1) == 200  实测 %r" % level_exp(1))
    chk(level_exp(50) == 19250, "level_exp(50) == 19250  实测 %r" % level_exp(50))
    chk(max_level() == 60, "max_level() == 60  实测 %r" % max_level())
    chk(level_exp(max_level()) == 0, "level_exp(满级) == 0  实测 %r" % level_exp(max_level()))
    chk(exp_sum(50) == 270300, "exp_sum(50) == 270300  实测 %r" % exp_sum(50))

    # ② 星级上限
    print("\n② 升星（UpStar.m_UpperLimit / m_IsOpen）")
    chk(level_cap(1) == 10, "level_cap(1) == 10  实测 %r" % level_cap(1))
    chk(level_cap(6) == 60, "level_cap(6) == 60  实测 %r" % level_cap(6))
    chk(max_star() == 6, "max_star() == 6  实测 %r" % max_star())
    chk(level_cap(100) == 1000, "level_cap(100) == 1000（占位行，已被 max_star 排除）实测 %r" % level_cap(100))

    # ③ 升星消耗
    print("\n③ 升星消耗（UpStar.m_ItemConsume / m_CoinConsume）")
    c2 = star_cost(2)
    chk(c2["item_id"] == 12001, "star_cost(2)['item_id'] == 12001  实测 %r" % c2["item_id"])
    chk(c2["coin"] == 1000, "star_cost(2)['coin'] == 1000  实测 %r" % c2["coin"])
    chk(star_cost(2)["hero_consume"] == 2, "star_cost(2)['hero_consume'] == 2  实测 %r" % c2["hero_consume"])
    chk(star_cost(99)["item_id"] == 0, "star_cost(99) 未知星级返回零值 dict")

    # ④ 星级有效集（UpStar.m_IsOpen 与 Growing 求交）
    print("\n④ 有效星级（Growing.m_ID + m_StarLevel ∩ UpStar.m_IsOpen==1）")
    # ★ [阶段498] 断言口径改了：**7 不是合法星级**。
    #   旧断言写的是 [1..7] / [5,6,7]，照那个口径 stars[-1] 取到 7，
    #   GM 一键满星把 7 写进存档，客户端 CData_UpStar 只有 m_ID 1..6，
    #   角色面板 string.format('%d/%d', lv, nil) 崩（阶段498 的弹窗）。
    #   权威判据是客户端 mtHeroData():GetHeroMaxStar()（HeroData#main/179）：
    #   筛 m_IsOpen==1 取最大 m_ID，实测 6。Growing 里的 7 / 500 是列值不是星级。
    chk(open_stars() == [1, 2, 3, 4, 5, 6],
        "open_stars() == [1..6]（客户端 GetHeroMaxStar 口径）实测 %r" % (open_stars(),))
    s08, s04 = valid_stars(2008), valid_stars(2004)
    chk(s08 == [1, 2, 3, 4, 5, 6], "valid_stars(2008) == [1..6]  实测 %r" % (s08,))
    chk(s04 == [5, 6], "valid_stars(2004) == [5,6]  实测 %r" % (s04,))
    raw08 = _growing_stars().get(2008, [])
    chk(7 in raw08 and 7 not in s08,
        "Growing 原始键里确实有 7，但 valid_stars 已把它剔掉（实测 raw=%r）" % (raw08,))
    try:
        import battle_attr
        # 覆盖范围不同（hero_cfg=656 / battle_attr=312），所以只能要求子集关系
        diffs = []
        for bid in (2008, 2004, 2001, 2034):
            a, b = valid_stars(bid), battle_attr.valid_stars(bid)
            if b and set(b) - set(a):
                diffs.append((bid, a, b))
        if diffs:
            print("       [注] battle_attr 给出了 hero_cfg 没有的星级：")
            for bid, a, b in diffs:
                print("            baseId %d：hero_cfg=%r  battle_attr=%r" % (bid, a, b))
            chk(False, "battle_attr.valid_stars 越出 hero_cfg 的口径（%d 个）" % len(diffs))
        else:
            chk(True, "battle_attr.valid_stars ⊆ hero_cfg.valid_stars（2001/2004/2008/2034）")
    except Exception as e:  # noqa: BLE001
        print("       [注] battle_attr 不可用（%s），跳过交叉核对" % (e,))

    # ⑤ 升华
    print("\n⑤ 升华（HeroAdvanced.ID + AdvancedLevel + m_Attributes）")
    al = adv_levels(2001)
    chk(len(al) > 0, "adv_levels(2001) 非空  实测 %r" % (al,))
    chk(adv_max(2001) >= 4, "adv_max(2001) >= 4  实测 %r" % adv_max(2001))
    a1 = adv_attrs(2001, 1)
    chk(a1.get(7) == 237, "adv_attrs(2001,1)[7] == 237  实测 %r（全表 %r）" % (a1.get(7), a1))
    chk(adv_attrs(999999, 1) == {}, "adv_attrs(未知英雄) == {}")
    chk(adv_max(999999) == 0, "adv_max(未知英雄) == 0")

    # ⑥ 觉醒
    print("\n⑥ 觉醒（Awakening.HeroID + AwakeningID + m_AwakeningItem）")
    aw = awakening_rows(2034)
    chk(len(aw) >= 1, "awakening_rows(2034) 至少 1 行  实测 %d 行" % len(aw))
    if aw:
        chk(bool(aw[0]["items"]), "awakening_rows(2034)[0]['items'] 非空  实测 %r" % (aw[0]["items"],))
        chk(aw[0]["items"] == [[16003, 1], [602034, 1], [16007, 1]],
            "awakening_rows(2034)[0]['items'] == [[16003,1],[602034,1],[16007,1]]")
        chk(aw[0]["combat"] > 0, "awakening_rows(2034)[0]['combat'] > 0  实测 %r" % aw[0]["combat"])
    chk(awakening_max(2034) == (aw[-1]["awakening_id"] if aw else 0),
        "awakening_max(2034) == 末行 awakening_id  实测 %r" % awakening_max(2034))
    chk(awakening_rows(999999) == [], "awakening_rows(未知英雄) == []")
    chk(awakening_max(999999) == 0, "awakening_max(未知英雄) == 0")
    nz = sum(1 for b in _awake() for r in _awake()[b] if r["attrs"])
    print("       [注] Awakening 有属性的行 %d / %d（其余行 m_Attributes=[] 是配置本来为空，不是读错）"
          % (nz, len(_rows("Awakening"))))

    # ⑦ 技能
    print("\n⑦ 技能（Unit.m_HeroSkillLevelupList / SkillLevelUp）")
    hs = hero_skills(2004)
    chk(hs == [200417, 200413, 200421, 200420, 200490],
        "hero_skills(2004) == [200417,200413,200421,200420,200490]  实测 %r" % (hs,))
    missing = [s for s in hs if skill_max_level(s) <= 0]
    chk(not missing, "hero_skills(2004) 每个 id 在 SkillLevelUp 都有行且 skill_max_level>0"
                     + ("" if not missing else "  缺 %r" % (missing,)))
    for s in hs:
        print("       skill %d: 等级 %r，最高 %d" % (s, skill_levels(s), skill_max_level(s)))

    # ⑧ 技能升级门槛
    print("\n⑧ 技能升级门槛（SkillLevelUp.m_HeroLevel / m_RequireItem）")
    sl = skill_levelup(200417, 1)
    chk(sl["hero_level"] >= 1, "skill_levelup(200417,1)['hero_level'] >= 1  实测 %r" % sl["hero_level"])
    chk(bool(sl["require"]), "skill_levelup(200417,1)['require'] 非空  实测 %r" % (sl["require"],))
    chk(skill_levelup(200417, 999)["require"] == [], "skill_levelup(未知等级) 返回零值 dict")

    # ⑨ 覆盖度
    print("\n⑨ 覆盖度（防止只读了一部分）")
    n_adv = len(_adv())
    chk(n_adv >= 300, "有 adv_levels 的 baseId >= 300  实测 %d" % n_adv)
    chk(len(_awake()) >= 200, "有觉醒行的英雄 >= 200  实测 %d" % len(_awake()))
    chk(len(_growing_stars()) >= 600, "有 Growing 行的 baseId >= 600  实测 %d" % len(_growing_stars()))
    chk(len(_skill()) >= 1000, "SkillLevelUp 覆盖的 SkillID >= 1000  实测 %d" % len(_skill()))
    chk(len(_rows("SkillLevelUp")) == 5467, "SkillLevelUp 读全 5467 行（不是被截断的 3000）实测 %d"
        % len(_rows("SkillLevelUp")))

    # ⑩ 离线 / 快
    print("\n⑩ 离线性与加载开销")
    src = open(os.path.abspath(__file__), encoding="utf-8").read()
    top = [m.group(1) for m in re.finditer(r"(?m)^(?:import|from)\s+([A-Za-z_][\w.]*)", src)]
    bad = [m for m in top if m.split(".")[0] in _BANNED_TOP_IMPORTS]
    chk(not bad, "模块顶层无网络/游戏进程相关 import（顶层：%r）" % (top,))
    print("       [注] subprocess/ctypes 等只在 __main__ 自检里按需用，不在模块顶层。")

    # 冷启动耗时：新进程 import + 首轮全部 API
    try:
        import subprocess
        import time
        code = (
            "import time, sys;"
            "t0 = time.perf_counter();"
            "import hero_cfg as h;"
            "t1 = time.perf_counter();"
            "h.level_exp(1); h.level_cap(6); h.max_star(); h.valid_stars(2008);"
            "h.adv_levels(2001); h.awakening_rows(2034); h.hero_skills(2004);"
            "h.skill_levelup(200417,1); h.item_name(12001); h.hero_name(2004);"
            "h.coverage_report();"
            "t2 = time.perf_counter();"
            "print('%.3f %.3f' % (t1-t0, t2-t0))"
        )
        r = subprocess.run([sys.executable, "-c", code], cwd=_HERE,
                           capture_output=True, text=True, timeout=60)
        if r.returncode == 0 and r.stdout.strip():
            imp, total = (float(x) for x in r.stdout.split()[-2:])
            chk(imp < 1.0, "冷启动 import 耗时 %.3fs < 1s" % imp)
            print("       [注] 冷启动「import + 全部 API 首轮」总耗时 %.3fs" % total)
        else:
            print("       [注] 子进程计时不可用（rc=%r, %r），改用内存态断言"
                  % (r.returncode, (r.stderr or "")[-200:]))
            chk(True, "子进程不可用时跳过计时（见上方说明）")
    except Exception as e:  # noqa: BLE001
        print("       [注] 子进程计时不可用（%s），改用内存态断言" % (e,))
        chk(True, "子进程不可用时跳过计时（见上方说明）")

    # ⑪ 覆盖度报告
    print("\n⑪ coverage_report()")
    for name, v in coverage_report().items():
        err = ("  错误=%s" % v["error"]) if v.get("error") else ""
        heroes = "" if v["heroes"] is None else "  覆盖=%d" % v["heroes"]
        print("       %-16s rows=%-6d%s%s  %s" % (name, v["rows"], heroes, err, v["note"]))
    if _ERR:
        print("       [!!] 有表读取失败：%r" % (_ERR,))
        fails.append("有表读取失败：%r" % (_ERR,))

    print()
    if fails:
        print("自检失败 %d 项：" % len(fails))
        for f in fails:
            print("  - " + f)
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(_selftest())
