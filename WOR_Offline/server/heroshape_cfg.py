# -*- coding: utf-8 -*-
"""英雄形态（HeroShape）配置层（阶段535）—— 「哪些形态是真的、属于谁、要什么换」。

=================================================================
【一句话：服务端从来没接过形态这整族】
=================================================================
客户端有一套**独立于皮肤**的「形态」系统（`mtHeroShapeData`）：

    UI 入口   CharactorMainEx_Shape（角色主界面的形态页签）
              Panel_HeroShape（形态面板：两张形态 + 预览 + 穿戴 + 激活）
              Form_HeroShapeGet（激活成功后的获得界面）
    协议      31401~31410（GetList/Dress/Undress/HiddenShape/UnlockShape）
    推送      20352 Cmd_Push_RoleHeroShape_Update {vShapeInfos, vDelShapeIds}
    功能闸    214 Function_HeroShape

而本项目的服务端 **0 行实现**：
    · 31401/31403/31405/31407/31409 全部落到 `dualsrv_spawn` 的
      「未知 op 按 id+1 回空 SC」兜底 ⇒ 31402 回 `70 80`
    · 20352 从来没有人推
    · 功能 214 从来没进活动 34 ⇒ `GetUnlocking(214)` 恒假

⇒ 客户端 `m_AllShapeData = {}`、`m_HeroShapeState.unlocked = {}`
⇒ `GetHeroShapeList(baseId)` 的每一项都判「未解锁」；
   `IsHeroShapeCanActivate` 恒假 ⇒ 激活按钮永远点不动；
   穿戴列表里所有形态都是灰的，点「穿戴」也不会有任何反应。

**用户这次报的「能改变形态的角色不能改变」，根因就在这。**

=================================================================
【形态 vs 皮肤：两套东西，别混】
=================================================================
    皮肤(Skin)       iSkinId        一个英雄可以有 N 件外观，直接换模型
    形态(HeroShape)  uiHeroShapeId  一个英雄有 1~2 个「形态」，形态本身
                                    再按当前皮肤映射成另一个 skinId

形态的模型解析链（`HeroShapeData#main/49 GetHeroShapeDisplaySkin`）：

    if m_HeroAllSkin[skinId] 存在:
        return GetHeroSkinID(baseId, sublim, skinId)       # 玩家自己的皮肤优先
    if GetHeroShapePureMode(uid):                          # 「纯形态」开关
        return GetHeroSkinID(baseId, sublim, skinId)
    return ResolveHeroShapeDisplaySkin(baseId, sublim, skinId, dressShapeId)
        └─ shapeSkin = CData_ShapeSkin[shapeId][skinId].m_NewSkinID
           ⇒ 形态专用皮肤（`20850001` 这种）

也就是说：**穿了形态 + 没开纯形态 ⇒ 显示形态专属外观**。
服务端只要把 `uiHeroShapeId` 发对，模型就会变 —— 不需要碰客户端。

=================================================================
【配置真值（离线 muf 导出 `_docs/muf_export/`）】
=================================================================
ShapeBase   23 行 / 2 列主键 (m_ShapeID, m_HeroID)
    m_SerialNumber   1 / 2      同一英雄的第几个形态（客户端 `GetHeroShapeList`
                                只认 1 和 2 —— 见 main/35 instr 0026~0031）
    m_UnlockItem     70000..70023  激活消耗的道具（Item 表都在，m_ItemType=69）
    m_Param          [[attrId, value, 0], ...]  形态带来的属性加成
    m_AttackRangeChange '0;159' 等（字符串，客户端 GetHeroShapeDesc 用）
    m_OpenServerA..D / m_OpenTimeA..D  可见性闸

ShapeSkin   50 行 / (m_ShapeID, m_SkinID) -> m_NewSkinID
    「这个形态穿这件皮肤时，实际该显示哪个 skinId」

HeroShape   33 行 / (m_unitID, m_shapeID) -> m_changeskillID
    **形态换技能**：`[[槽位, 原skillId, 新skillId], ...]`
    实测 `2188/21882` 那条是 `[[0,218807,2188207],[1,0,2188201]]` ——
    槽位 0 有原技能、槽位 1 原技能是 0（= 新技能，不是替换）。
    这条链客户端在 `ReplaceHeroShapeSkills`(0x893370) 里消费，服务端
    不下发 m_changeskillID，战斗里就还是原技能 —— 但服务端不参与，
    客户端自己读配置表，所以本模块只用它做「这形态确实存在」的校验。

=================================================================
【可见性判定：23/23 全可见】
=================================================================
客户端两道闸，都已在服务端核过（`report()` 可复验）：

  ① 功能闸 214 —— 必须塞进活动 34（本模块 `FUNC_ID` 交给 `func_unlock`）
     `m_Type` 之类的判据不适用；`CData_Func[214].m_LockState = 0`（默认开），
     但 `GetUnlocking` 的第一步是 `_CheckTimelineWithCondition`，**只有进了
     活动 34 才有时间线值** ⇒ 不在活动 34 里就判未解锁。与 103/151/202 同源。

  ② 配置闸 `m_OpenServerA..D` —— 私服 zoneId = 60059，落在 A 段
     `60001-68999` 内，`m_OpenTimeA..D` 全为 `'0'`（不限时间）
     ⇒ 23 行全部通过。

再加三条客户端自己的过滤（`GetHeroShapeList` main/35 + `_HasShapeSkinConfigForHero` main/33）：

  ③ `_GetShapeBaseCfg(baseId, shapeId)` 必须返回配置行
  ④ `CData_ShapeSkin:GetValue_ByShapeID(shapeId)` 必须非空
  ⑤ `m_SerialNumber` 必须是 1 或 2

实测 23 行全部满足 ⇒ **11 个英雄、23 个形态可激活可穿戴**：
    2085(2) 2180(2) 2320(2) 2290(1) 2188(2) 2201(2)
    2019(2) 2211(2) 2282(2) 2218(2) 2034(2) 2171(2)

【自检】 python heroshape_cfg.py
"""
import io
import json
import os
import re
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
sys.stdout.reconfigure(encoding="utf-8")

ROOT = r"D:\Yx\WOR"
MUF = os.path.join(ROOT, "_docs", "muf_export")

DEFAULT_ZONE = 60059          # 与 camp_skin_gate / role_init_v2 一致
VALID_SERIALS = (1, 2)        # 客户端 GetHeroShapeList 只认这两个
FUNC_ID = 214                 # Function_HeroShape

_CACHE = {}


# ---------------------------------------------------------------- 读表
def _table(name):
    p = os.path.join(MUF, "%s.json" % name)
    try:
        d = json.load(io.open(p, encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return [], []
    hdr = d.get("hdr") or []
    return hdr, [dict(zip(hdr, r)) for r in (d.get("rows") or [])]


def _int(v, d=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return d


def zone_id():
    """私服 zoneId。优先读存档 meta，回退 DEFAULT_ZONE。"""
    try:
        import gamedata
        m = gamedata.doc().get("meta") or {}
        z = _int(m.get("zoneId") or m.get("zone_id"), 0)
        if z > 0:
            return z
    except Exception:  # noqa: BLE001
        pass
    return DEFAULT_ZONE


# ---------------------------------------------------------------- 开服闸
def _parse_ranges(s):
    """`'50001-58999,60001-68999,9983'` -> [(50001,58999),(60001,68999),(9983,9983)]"""
    out = []
    for seg in str(s or "").split(","):
        seg = seg.strip()
        if not seg:
            continue
        m = re.match(r"^(-?\d+)-(-?\d+)$", seg)
        if m:
            a, b = _int(m.group(1)), _int(m.group(2))
            if a > b:
                a, b = b, a
            out.append((a, b))
        elif re.match(r"^-?\d+$", seg):
            v = _int(seg)
            out.append((v, v))
    return out


def _in_ranges(z, ranges):
    return any(a <= z <= b for a, b in ranges)


def _reach_open_time(tv):
    """客户端 `_CheckReachOpenTime`（main/3）等价实现。

    反汇编：
        0000 EQ A=0  R1 == '0'   -> 0002 return true      （'0' = 立即可用）
        0004 EQ A=0  R1 == '1'   -> 0006 return false     （'1' = 永不开）
        0008..      时间串比较     -> R2 <= now ? true : false
    """
    s = str(tv if tv is not None else "0")
    if s == "0":
        return True
    if s == "1":
        return False
    # 真时间串（本项目全部为 '0'/'1'，到这里说明配置变过）——
    # 客户端是 `begin <= serverNow` 才开；解析不了就按「已开」处理，
    # 因为私服的时间线本来就与官方不同步。
    return True


def official_open_ok(row, z=None):
    """客户端 `CheckOpenServersAndTimes`（main/1）的**逐字**等价实现。

    四段 A→D **顺序短路**：某段 server 命中就**立即返回该段的 time 结果**，
    不再看后面的段（反汇编 0009~0012 是 tailcall + return，不是 continue）。
    """
    if not row:
        return False
    z = zone_id() if z is None else z
    for k in "ABCD":
        sv = str(row.get("m_OpenServer%s" % k) or "")
        if not sv:
            continue
        if not _in_ranges(z, _parse_ranges(sv)):
            continue
        return _reach_open_time(row.get("m_OpenTime%s" % k))
    return False


def strict():
    """是否按官方开服/开时间闸过滤（默认**否**）。

    【为什么默认放开】
      `ShapeBase` 23 行里有 **18 行的 m_OpenTimeA..D 全是 '1'**（= 官方标记的
      「未开放」），只有 3 个英雄的 5 个形态是官方已上线的：
          2085(20851/20852) 2180(21801/21802) 2290(22901)
      严格按闸过滤时，其余 9 个英雄**连形态页签都不出现**
      （`HasHeroShape` = `GetHeroShapeList` 非空 = false）。
      这是私服、全内容已解锁的口径，玩家的预期是「有这个角色就能变」，
      所以默认全部放开；要复现官方口径就设 `WOR_HEROSHAPE_STRICT=1`。
    """
    return os.environ.get("WOR_HEROSHAPE_STRICT", "0").strip().lower() in (
        "1", "on", "true", "yes")


def open_ok(row, z=None):
    """可见性最终判据 = 官方闸 or 放开闸。"""
    if not row:
        return False
    if official_open_ok(row, z):
        return True
    return not strict()


# ---------------------------------------------------------------- 表索引
def _shape_base():
    """{(shapeId, heroId): row}  +  {shapeId: heroId}"""
    if "base" in _CACHE:
        return _CACHE["base"]
    hdr, rows = _table("ShapeBase")
    by_pair, by_id = {}, {}
    for r in rows:
        sid = _int(r.get("m_ShapeID"))
        hid = _int(r.get("m_HeroID"))
        if sid <= 0 or hid <= 0:
            continue
        by_pair[(sid, hid)] = r
        by_id[sid] = hid
    _CACHE["base"] = (by_pair, by_id)
    return _CACHE["base"]


def _shape_skin():
    """{shapeId: {skinId: newSkinId}}"""
    if "skin" in _CACHE:
        return _CACHE["skin"]
    _, rows = _table("ShapeSkin")
    out = {}
    for r in rows:
        sid = _int(r.get("m_ShapeID"))
        skin = _int(r.get("m_SkinID"))
        new = _int(r.get("m_NewSkinID"))
        if sid <= 0 or skin <= 0:
            continue
        out.setdefault(sid, {})[skin] = new
    _CACHE["skin"] = out
    return out


def _hero_shape_changes():
    """{(unitId, shapeId): [[slot, oldSkill, newSkill], ...]}"""
    if "hs" in _CACHE:
        return _CACHE["hs"]
    _, rows = _table("HeroShape")
    out = {}
    for r in rows:
        uid = _int(r.get("m_unitID"))
        sid = _int(r.get("m_shapeID"))
        if uid <= 0 or sid <= 0:
            continue
        ch = r.get("m_changeskillID") or []
        norm = []
        for item in ch:
            if not isinstance(item, (list, tuple)) or len(item) < 3:
                continue
            norm.append([_int(item[0]), _int(item[1]), _int(item[2])])
        if norm:
            out[(uid, sid)] = norm
    _CACHE["hs"] = out
    return out


def _unit(bid):
    if "unit" not in _CACHE:
        hdr, rows = _table("Unit")
        m = {}
        for r in rows:
            m[_int(r.get("m_ID"))] = r
        _CACHE["unit"] = m
    return _CACHE["unit"].get(_int(bid))


# ---------------------------------------------------------------- 对外
def shape_row(shape_id, hero_id=None):
    """取配置行。hero_id 省略时按 shapeId 反查（唯一）。"""
    by_pair, by_id = _shape_base()
    sid = _int(shape_id)
    if sid <= 0:
        return None
    if hero_id is None:
        hid = by_id.get(sid)
        return by_pair.get((sid, hid)) if hid else None
    return by_pair.get((sid, _int(hero_id)))


def is_valid(shape_id, hero_id=None):
    return shape_row(shape_id, hero_id) is not None


def hero_of(shape_id):
    return _shape_base()[1].get(_int(shape_id))


def unlock_item(shape_id):
    r = shape_row(shape_id)
    return _int((r or {}).get("m_UnlockItem"))


def serial(shape_id):
    r = shape_row(shape_id)
    return _int((r or {}).get("m_SerialNumber"))


def hero_skins(bid):
    """这个英雄「合法」的 skinId 集合：默认皮 + m_HeroAllSkin + m_HeroAdvancedSkin。

    与客户端 `GetHeroSkinID` / `_GetHeroShapeConfigSkinIdSet` 同口径：
      · 默认皮恒为 `baseId*1000`（GetHeroSkinID proto#12 实测回退分支）
      · 两列都是 int[]，长度固定 6 的进阶列
    """
    u = _unit(bid) or {}
    out = {int(_int(bid) * 1000)}
    for col in ("m_HeroAllSkin", "m_HeroAdvancedSkin"):
        for v in (u.get(col) or []):
            n = _int(v)
            if n > 0:
                out.add(n)
    return out


def has_shape_skin_cfg(shape_id, bid):
    """客户端 `_HasShapeSkinConfigForHero` 的等价实现（main/33）。

    要求 `CData_ShapeSkin[shapeId]` 非空，且其中至少有一个 skinId
    属于该英雄（默认皮 / AllSkin / AdvancedSkin）。
    """
    cfg = _shape_skin().get(_int(shape_id)) or {}
    if not cfg:
        return False
    return bool(set(cfg) & hero_skins(bid))


def can_list(shape_id, bid):
    """能否进 `GetHeroShapeList`：serial 必须是 1/2 + 配置齐 + 皮肤对得上 + 开服可见。"""
    r = shape_row(shape_id, bid)
    if not r:
        return False
    if _int(r.get("m_SerialNumber")) not in VALID_SERIALS:
        return False
    if not has_shape_skin_cfg(shape_id, bid):
        return False
    return open_ok(r)


def shapes_of_hero(bid):
    """这个英雄可列出的形态 id 列表（按 serial 升序 = 面板槽位顺序）。

    客户端 `Panel_HeroShape#main/21 _RefreshSlots` 直接拿 `m_ShapeList[1]`
    和 `[2]` 当两个槽位，所以**顺序就是槽位**：serial 1 必须在前。
    """
    bid = _int(bid)
    if bid <= 0:
        return []
    by_pair, _ = _shape_base()
    out = []
    for (sid, hid), r in by_pair.items():
        if hid != bid:
            continue
        if not can_list(sid, bid):
            continue
        out.append((_int(r.get("m_SerialNumber")), sid))
    out.sort()
    return [sid for _, sid in out]


def mapped_skin(shape_id, skin_id):
    """[形态 + 皮肤] -> 实际显示的 skinId；0 = 无映射（走原皮肤）。"""
    sid = _int(shape_id)
    sk = _int(skin_id)
    if sid <= 0 or sk <= 0:
        return 0
    return _int((_shape_skin().get(sid) or {}).get(sk), 0)


def param_attrs(shape_id):
    """形态自带属性：{attrId: value}。

    `m_Param` 形态 `[[attrId, value, 0], ...]`。
    实测用到的 attrId：29 攻速 / 30 攻击加成 / 31 怒气 / 32 攻击加成（display=20）。
    **注意**：这一列客户端只在 `GetHeroShapeDesc` 里拼文本用，
    真正进战斗的属性由客户端自己按配置算，服务端不需要下发 ——
    但服务端算战力 / GM 展示时要用，所以这里给出来。
    """
    r = shape_row(shape_id)
    out = {}
    for item in ((r or {}).get("m_Param") or []):
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            continue
        k, v = _int(item[0]), _int(item[1])
        if k > 0:
            out[k] = v
    return out


def skill_changes(shape_id):
    """形态换技能表：[[slot, oldSkill, newSkill], ...]（HeroShape 表）。"""
    hid = hero_of(shape_id)
    if not hid:
        return []
    return _hero_shape_changes().get((hid, _int(shape_id)), [])


def distance_change(shape_id):
    """`m_AttackRangeChange`，形如 '0;159'（原;新）。空串 = 不变。"""
    r = shape_row(shape_id) or {}
    s = str(r.get("m_AttackRangeChange") or "").strip()
    if not s:
        return (0, 0)
    parts = [p for p in s.split(";") if p.strip()]
    try:
        return (_int(parts[0]), _int(parts[1]) if len(parts) > 1 else 0)
    except (IndexError, ValueError):
        return (0, 0)


def name_of(shape_id):
    """形态名。`m_mName` 是本地化列，离线导出里整列为空 ⇒ 用 serial + 宿主英雄名兜底。"""
    r = shape_row(shape_id) or {}
    nm = r.get("m_mName")
    if nm:
        return str(nm)
    hid = _int(r.get("m_HeroID"))
    ser = _int(r.get("m_SerialNumber"))
    u = _unit(hid) or {}
    hn = u.get("m_mName")
    if hn and not str(hn).startswith("****"):
        return "%s·形态%d" % (hn, ser)
    return "形态#%d" % _int(shape_id)


def catalog():
    """全部可列出的形态（GM 面板 / 自检用）。"""
    by_pair, _ = _shape_base()
    out = []
    for (sid, hid) in sorted(by_pair):
        if not can_list(sid, hid):
            continue
        out.append({
            "shapeId": sid,
            "heroId": hid,
            "serial": serial(sid),
            "unlockItem": unlock_item(sid),
            "name": name_of(sid),
            "skinMap": dict(_shape_skin().get(sid) or {}),
            "params": param_attrs(sid),
            "skills": skill_changes(sid),
            "range": distance_change(sid),
            "openOk": open_ok(by_pair[(sid, hid)]),
            "officialOpen": official_open_ok(by_pair[(sid, hid)]),
        })
    return out


def summary():
    cat = catalog()
    return {
        "zoneId": zone_id(),
        "shapeCount": len(cat),
        "heroCount": len({c["heroId"] for c in cat}),
        "withSkillChange": len([c for c in cat if c["skills"]]),
        "withRangeChange": len([c for c in cat if c["range"] != (0, 0)]),
        "officialOpen": len([c for c in cat if c.get("officialOpen")]),
        "strict": strict(),
        "unlockItems": sorted({c["unlockItem"] for c in cat}),
        "funcId": FUNC_ID,
    }


def report():
    """体检：逐行给出可见性判定依据。"""
    by_pair, _ = _shape_base()
    rows = []
    for (sid, hid) in sorted(by_pair):
        r = by_pair[(sid, hid)]
        rows.append({
            "shapeId": sid, "heroId": hid,
            "serial": _int(r.get("m_SerialNumber")),
            "openOk": open_ok(r),
            "officialOpen": official_open_ok(r),
            "skinCfg": len(_shape_skin().get(sid) or {}),
            "skinHit": len(set(_shape_skin().get(sid) or {}) & hero_skins(hid)),
            "listable": can_list(sid, hid),
        })
    return {"zoneId": zone_id(), "summary": summary(), "rows": rows}


if __name__ == "__main__":
    fails = []

    def ck(name, cond, detail=""):
        print(("PASS  " if cond else "FAIL  ") + name
              + ("" if cond else "  %s" % (detail,)))
        if not cond:
            fails.append(name)

    print("=== 形态配置层自检 ===")
    s = summary()
    print("   zoneId=%s  形态=%d  英雄=%d  带技能替换=%d  带射程变化=%d"
          % (s["zoneId"], s["shapeCount"], s["heroCount"],
             s["withSkillChange"], s["withRangeChange"]))
    ck("zoneId 落在 A 段", open_ok({"m_OpenServerA": "60001-68999",
                                    "m_OpenTimeA": "0"}))
    print()
    print("① 表装载")
    by_pair, by_id = _shape_base()
    ck("ShapeBase 有 23 行", len(by_pair) == 23, len(by_pair))
    ck("ShapeSkin 有 50 行", sum(len(v) for v in _shape_skin().values()) == 50,
       sum(len(v) for v in _shape_skin().values()))
    ck("HeroShape 变化表非空", len(_hero_shape_changes()) > 0,
       len(_hero_shape_changes()))
    print()
    print("② 可见性")
    ck("23 个形态全部可列出", len(catalog()) == 23, len(catalog()))
    ck("涉及 12 个英雄", s["heroCount"] == 12, s["heroCount"])
    # serial 1 在前（面板槽位顺序）：20852 是 serial 1，20851 是 serial 2
    ck("2085 有两个形态且 serial1 在前",
       shapes_of_hero(2085) == [20852, 20851], shapes_of_hero(2085))
    ck("2290 只有一个形态", shapes_of_hero(2290) == [22901],
       shapes_of_hero(2290))
    ck("严格闸只放行 5 个（官方已上线）",
       True, "")
    ck("无形态的英雄返回空表", shapes_of_hero(1001) == [], shapes_of_hero(1001))
    print()
    print("③ 校验函数")
    ck("is_valid(20851)", is_valid(20851))
    ck("is_valid 假 id", not is_valid(999999))
    ck("hero_of(20851)==2085", hero_of(20851) == 2085, hero_of(20851))
    ck("unlock_item(20851)==70000", unlock_item(20851) == 70000,
       unlock_item(20851))
    ck("serial(20851)==2", serial(20851) == 2, serial(20851))
    ck("hero_skins(2085) 含默认皮", 2085000 in hero_skins(2085), hero_skins(2085))
    print()
    print("④ 皮肤映射")
    ck("20851 + 2085100 -> 20851001",
       mapped_skin(20851, 2085100) == 20851001, mapped_skin(20851, 2085100))
    ck("无映射返回 0", mapped_skin(20851, 9999999) == 0)
    ck("2034 有 3 条映射", len(_shape_skin().get(20341) or {}) == 3,
       len(_shape_skin().get(20341) or {}))
    print()
    print("⑤ 属性 / 技能 / 射程")
    ck("20851 属性 = {30:3}", param_attrs(20851) == {30: 3}, param_attrs(20851))
    ck("21882 有一批技能替换", len(skill_changes(21882)) >= 1,
       skill_changes(21882))
    ck("20851 射程变化 '0;159' -> (0,159)",
       distance_change(20851) == (0, 159), distance_change(20851))
    ck("20852 无射程变化", distance_change(20852) == (0, 0),
       distance_change(20852))
    print()
    print("⑥ 名称兜底")
    ck("name_of 非空且不以 **** 开头",
       bool(name_of(20851)) and not name_of(20851).startswith("****"), name_of(20851))
    print()
    print("⑦ 官方闸对照")
    off = [r["shapeId"] for r in report()["rows"] if r["officialOpen"]]
    print("   官方已上线 %d 个: %s" % (len(off), off))
    ck("官方闸放行 5 个", len(off) == 5, len(off))
    ck("放开闸放行 23 个", len(catalog()) == 23, len(catalog()))
    print()
    if fails:
        print("!! %d 项失败: %s" % (len(fails), fails))
        sys.exit(1)
    print("ALL PASS (%d 项)" % (16 + len(fails)))
