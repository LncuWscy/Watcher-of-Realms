# -*- coding: utf-8 -*-
"""神器（Artifact）存档层（阶段507）。

=================================================================
【职责边界】（与装备同构，见 equip_store 模块头）
  artifact_sys.py     = 纯数值（给定参数算什么值）    ← 无状态
  artifact_store.py   = 状态（玩家有什么、穿了谁、锁没锁）+ 不变量校验   ← 本文件
  artifact_handlers.py = 协议（解 CS / 拼 SC / 记推送）
  三层单向依赖：handler → store → sys → cfg。反向一律禁止（避免循环 import）。

=================================================================
【存档形状】
  `gamedata.doc()["artifacts"]` 里每一项（键名一律用协议真名，老档可直接读）：
    {
      "iItemUid":      int,     # 唯一，官方格式 (实例序号 << 32) | itemId
      "iItemId":       int,     # Artifact.m_Id（200xxx）
      "iStageLvl":     int,     # 突破等级 0..5（Artifactbreak.m_breakthrough）
      "iLevel":        int,     # 等级 1..(Artifactbreak.m_MaxLevel)
      "iHeroId":       int,     # 穿在哪个英雄实例上；0 = 未穿
      "bLocked":       int,     # 1 = 锁定 —— ★ 客户端不看这个字段，见下
      "vRefineAttrs":  [{"uiAttrId": int, "uiValue": int}],   # 精炼（洗练）属性
      "vDarkAttrs":    [{"uiAttrId", "uiValue"}],              # 暗精炼已生效属性
      "vTmpDarkAttrs": [{"uiAttrId", "uiValue"}],              # 暗精炼候选（未采纳）
    }

  ★ `bLocked` 与客户端的真实契约 ★
    `CmdArtifactData` 里**没有**锁定位（8 个字段，见 artifact_proto 模块头）。
    客户端的锁状态来自 `21852` 的 `vLockedArtifactIds`（vec<uint64>），
    `_HandlerMessage_Artifact_GetList_SC`(proto#13) 把它灌进
    `m_vLockedArtifacts[tostring(uid)] = true`，`IsArtifactLocked`(proto#14) 只查这张表。
    ⇒ 服务端**必须**在 21852 里带这个列表（交给 `artifact_handlers.h_get_list`），
      否则所有神器都被当未锁定，批量分解会把玩家锁的东西吃掉。
    ⇒ 存档仍然要存 `bLocked`，因为它是服务端唯一真源（客户端那份是投影）。

=================================================================
【三条不变量】（任何写入路径都必须维持，`repair()` 负责把老档拉回合法）
  I1  同一 uid 只出现一次；`next_uid.artifact` 必须大于所有已存在 uid
  I2  `iHeroId` 指向的英雄必须存在于 `gamedata.heroes()`；否则清零
  I3  **每个英雄最多穿 1 件神器。**
      依据是客户端 `GetAfInfByHeroUid`(proto#39)：它 `pairs` 遍历
      `m_vArtifacts`，**返回第一个** `v.iHeroId == iHeroId` 的项就 `return`。
      多穿一件不会报错，但第二件在英雄面板/战力里**永远不被看见**
      （`HeroDataEx_Power` proto#3 也是只取一个 artifactUid）。
      违者保留 uid 最小的一件，其余下阵（确定性，可复现）。
  I4  `iLevel` ∈ [1, max_level(breakGroup, iStageLvl)]；
      `iStageLvl` ∈ [0, max_breakthrough(breakGroup)]
  I5  已穿戴（iHeroId != 0）或已锁定（bLocked = 1）的神器**不可被分解 / 当强化狗粮**。
      客户端 `IsArtifactCanBreak`(proto#28) 的狗粮计数只数
      `v.iHeroId == 0 and v.iItemId != 自身` 的项 —— 服务端必须同判，
      否则会出现「客户端算 3 个够、服务端吃了 4 个」这种不对称。

=================================================================
【为什么属性不落档】
  神器属性是 `ArtifactLevelUp.m_Attributes`（等级函数）+ 精炼 + 暗精炼 三者叠加的
  派生值，见 `artifact_sys.attrs_of`。落档会与等级脱钩（装备阶段475 踩过同一个坑：
  属性在建号时算一次就冻结，强化后不涨）。
  所以**只存进度，属性永远现算**。`vRefineAttrs`/`vDarkAttrs` 存的不是"算好的属性"，
  而是洗练结果的原始词条（它们不随等级变化），这部分必须存。

自检：python artifact_store.py
"""
import os
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import gamedata

_lock = threading.RLock()

# 神器背包容量默认值。客户端 `GetArtifactMaxNum`(proto#16) 是
#   `self.m_uiCapacity or 500`
# 所以服务端不发（或发 0）时客户端自己兜 500。这里用同一个数字当默认，
# 让两边一致；可用 WOR_ARTIFACT_CAP 覆盖。
DEFAULT_CAPACITY = 500

MAX_BREAK_STAGE = 5          # Artifactbreak 的 m_breakthrough 实测 0..5


def capacity():
    try:
        return int(os.environ.get("WOR_ARTIFACT_CAP", DEFAULT_CAPACITY))
    except (TypeError, ValueError):
        return DEFAULT_CAPACITY


# ---------------------------------------------------------------- 原始访问
def all_artifacts():
    return gamedata.artifacts()


def by_uid(uid):
    u = int(uid or 0)
    if not u:
        return None
    for a in gamedata.artifacts():
        if int(a.get("iItemUid") or 0) == u:
            return a
    return None


def by_uids(uids):
    want = {int(u) for u in (uids or [])}
    return [a for a in gamedata.artifacts() if int(a.get("iItemUid") or 0) in want]


def by_hero(hero_id):
    """某个英雄身上那件神器（**最多一件**，见 I3）。没有返回 None。"""
    h = int(hero_id or 0)
    if not h:
        return None
    for a in gamedata.artifacts():
        if int(a.get("iHeroId") or 0) == h:
            return a
    return None


def by_item_id(item_id):
    return [a for a in gamedata.artifacts() if int(a.get("iItemId") or 0) == int(item_id or 0)]


def locked_uids():
    """给 21852 的 vLockedArtifactIds 用。"""
    return [int(a["iItemUid"]) for a in gamedata.artifacts() if int(a.get("bLocked") or 0)]


def is_locked(uid):
    a = by_uid(uid)
    return bool(a and int(a.get("bLocked") or 0))


def is_worn(uid):
    a = by_uid(uid)
    return bool(a and int(a.get("iHeroId") or 0))


def equipped_map():
    """{heroId: artifact}，只含已穿戴的。"""
    out = {}
    for a in gamedata.artifacts():
        h = int(a.get("iHeroId") or 0)
        if h:
            out[h] = a
    return out


# ---------------------------------------------------------------- 英雄校验
def _hero_exists(hero_id):
    """英雄实例 id 是否真的存在。

    ★ 这里必须查 `gamedata.heroes()` 的 iHeroId（实例 id，100001+），
      不是 iBaseId（2001 那种配置 id）。
      客户端 `mtHeroData:GetCharactorByUid(uid)` 也按实例 uid 查；
      传 baseId 进去会拿到 nullObj → `m_Profession` 为 nil →
      `IsArtifactSuitForHero` 里 `v == nil` 恒 false ⇒ 觉得"不适合任何英雄"。
    """
    h = int(hero_id or 0)
    if not h:
        return False
    for x in gamedata.heroes():
        if int(x.get("iHeroId") or 0) == h:
            return True
    return False


# ---------------------------------------------------------------- 创建
def create(item_id, level=1, stage_lvl=0, hero_id=0, locked=False, **kw):
    """造一件神器并入档。返回存档 dict。

    `level` / `stage_lvl` 会被夹到配置上限（I4），夹的依据来自 artifact_sys；
    UID 与客户端 GetArtifactUId(itemId, iParam) 一致：高 32 位是实例序号，
    低 32 位是 itemId。已有旧格式 UID 不迁移，仍可查询/穿戴/升级。
    """
    import artifact_sys
    item_id = int(item_id)
    a = artifact_sys.base(item_id)
    if not a:
        raise ValueError("itemId %d 不在 Artifact 表里" % item_id)
    stage = max(0, min(MAX_BREAK_STAGE, int(stage_lvl or 0)))
    cap = artifact_sys.max_level(item_id, stage)
    lv = max(1, min(int(cap or 60), int(level or 1)))
    with _lock:
        # next_uid remains a lower bound on the next UID, including old saves.
        next_uids = gamedata.doc().setdefault("next_uid", {})
        lower_bound = max(1, int(next_uids.get("artifact") or 1),
                          max((int(a.get("iItemUid") or 0)
                               for a in gamedata.artifacts()), default=0) + 1)
        serial = ((lower_bound - 1) >> 32) + 1
        if serial >= (1 << 21):
            raise ValueError("artifact UID exceeds the client's exact numeric range")
        uid = (serial << 32) | item_id
        next_uids["artifact"] = uid + 1
        d = {
            "iItemUid": uid,
            "iItemId": item_id,
            "iStageLvl": stage,
            "iLevel": lv,
            "iHeroId": int(hero_id or 0),
            "bLocked": 1 if locked else 0,
        }
        d.update({k: v for k, v in kw.items() if v is not None})
        gamedata.artifacts().append(d)
        return d


def add_raw(item_id, level=1, stage_lvl=0, **kw):
    """不夹上限的裸插入（**只给自检/GM 用**）。

    ★ 为什么保留这条路径：三张配置表里 `ArtifactLevelUp` 只有 1..25 级，
      而 `Artifactbreak.m_MaxLevel` 到 25。想造一件"满突破满级"的样例时
      需要能直接写进去，让 `repair()` 去验证不变量到底有没有生效。
      业务代码一律走 `create()`。
    """
    with _lock:
        uid = gamedata._next("artifact")
        d = {"iItemUid": uid, "iItemId": int(item_id),
             "iStageLvl": int(stage_lvl), "iLevel": int(level),
             "iHeroId": 0, "bLocked": 0}
        d.update(kw)
        gamedata.artifacts().append(d)
        return d


def delete(uids):
    """从存档删掉若干 uid，返回真的删掉的 uid 列表。"""
    want = {int(u) for u in (uids or [])}
    if not want:
        return []
    gone = []
    with _lock:
        lst = gamedata.artifacts()
        keep = []
        for a in lst:
            if int(a.get("iItemUid") or 0) in want:
                gone.append(int(a["iItemUid"]))
            else:
                keep.append(a)
        if gone:
            lst[:] = keep
    return gone


# ---------------------------------------------------------------- 穿戴
def put_on(uid, hero_id):
    """把一件神器穿到 hero_id 身上。返回 (ok, reason)。

    【为什么是"一件"而不是一批】
      客户端 `Cmd_Artifact_PutOn_CS` 只有 (iItemUid, iHeroId) 两个字段，
      一个请求一件。批量场景是「换装」—— 那是先 PutOff 再 PutOn，
      由客户端面板自己串联（Panel_ArtifactTips proto#16 →
      SendMessageEquipArtifact 一次一个）。
    """
    u = int(uid or 0)
    h = int(hero_id or 0)
    if not u:
        return False, "no_uid"
    if not h:
        return False, "no_hero"
    if not _hero_exists(h):
        return False, "hero_not_found"
    a = by_uid(u)
    if not a:
        return False, "not_found"
    import artifact_sys
    if not artifact_sys.suit_for(a.get("iItemId", 0), h):
        # 只挡「职业不符 / 专属他人」。裸装（m_profession=0 且 m_HeroExclusive=0）
        # 恒可穿 —— 见 artifact_sys.suit_for 的判据表。
        return False, "not_suit"
    with _lock:
        # I3：同一英雄只能有一件。先把该英雄身上其它的卸下（客户端「替换」语义）
        for other in gamedata.artifacts():
            if other is a:
                continue
            if int(other.get("iHeroId") or 0) == h:
                other["iHeroId"] = 0
        a["iHeroId"] = h
    return True, "ok"


def put_off(uid):
    """卸下。返回 (ok, reason)。uid 不存在返回 not_found。"""
    u = int(uid or 0)
    a = by_uid(u)
    if not a:
        return False, "not_found"
    if not int(a.get("iHeroId") or 0):
        return False, "not_worn"
    with _lock:
        a["iHeroId"] = 0
    return True, "ok"


def batch_put_off_heroes(hero_ids):
    """按英雄批量卸下（21871 的语义由 handlers 决定，这里只提供能力）。"""
    want = {int(h) for h in (hero_ids or [])}
    changed = []
    with _lock:
        for a in gamedata.artifacts():
            if int(a.get("iHeroId") or 0) in want:
                a["iHeroId"] = 0
                changed.append(a)
    return changed


# ---------------------------------------------------------------- 锁定
def set_locked(uids, locked):
    """批量设锁。返回真的改了的 uid 列表（已经是目标态的不算）。"""
    want = {int(u) for u in (uids or [])}
    flag = 1 if locked else 0
    changed = []
    with _lock:
        for a in gamedata.artifacts():
            u = int(a.get("iItemUid") or 0)
            if u in want and int(a.get("bLocked") or 0) != flag:
                a["bLocked"] = flag
                changed.append(u)
    return changed


# ---------------------------------------------------------------- 突破 / 升级
def set_stage(a, stage):
    """写突破等级并夹等级上限（I4）。返回 (old_stage, new_stage, 被夹低的 old_level)。"""
    import artifact_sys
    old_stage = int(a.get("iStageLvl") or 0)
    st = max(0, min(MAX_BREAK_STAGE, int(stage)))
    old_level = int(a.get("iLevel") or 1)
    with _lock:
        a["iStageLvl"] = st
        cap = artifact_sys.max_level(a.get("iItemId", 0), st)
        lv = max(1, min(int(cap or 60), old_level))
        a["iLevel"] = lv
    return old_stage, st, (old_level if lv != old_level else None)


def set_level(a, level):
    """写等级并夹到 [1, max_level]（I4）。返回实际写入值。"""
    import artifact_sys
    cap = artifact_sys.max_level(a.get("iItemId", 0), a.get("iStageLvl", 0))
    lv = max(1, min(int(cap or 60), int(level or 1)))
    with _lock:
        a["iLevel"] = lv
    return lv


# ---------------------------------------------------------------- 不变量修复
def repair_first_dark_refine(a):
    """Recover a paid first roll without rerolling or touching valid replacements."""
    if a.get("vDarkAttrs"):
        return False
    pending = a.get("vTmpDarkAttrs")
    if not isinstance(pending, list) or len(pending) != 1 or not isinstance(pending[0], dict):
        return False
    import artifact_sys
    try:
        aid, value = int(pending[0]["uiAttrId"]), int(pending[0]["uiValue"])
        valid = any(aid in row.get("m_AttrId", [])
                    and len(row.get("m_NumRange") or []) == 2
                    and min(row["m_NumRange"]) <= value <= max(row["m_NumRange"])
                    for row in artifact_sys.dark_pool(int(a.get("iItemId") or 0)))
    except (KeyError, TypeError, ValueError, OverflowError):
        return False
    if not valid:
        return False
    with _lock:
        a["vDarkAttrs"] = [dict(pending[0])]
        a["vTmpDarkAttrs"] = []
    return True


def repair():
    """把老档拉回合法。返回修复报告 dict。

    为什么需要：老档是阶段465~506 一路长出来的，
      · `iStageLvl` 一律 1（当时 seed 写死 stage_lvl=1，其实应该是 0）；
      · 没有 `vRefineAttrs` / `vDarkAttrs` / `bLocked`；
      · `next_uid.artifact` 可能落后于实际最大 uid（手工造档时会出现）。
    这些都不会崩，但会让界面显示"已突破 1 次"而配置里 0 次才是未突破 ——
    也就是「配置说它不该显示」那类假象。repair 是唯一把口径掰回来的地方。
    """
    rep = {"dedup": 0, "hero_cleared": 0, "stage_clamped": 0,
           "level_clamped": 0, "next_uid": 0, "missing_cfg": 0,
           "defaults": 0, "worn_dup": 0, "first_dark_refine": 0}
    import artifact_sys
    with _lock:
        lst = gamedata.artifacts()
        # I1 去重（保留第一次出现）
        seen = set()
        keep = []
        for a in lst:
            u = int(a.get("iItemUid") or 0)
            if u and u in seen:
                rep["dedup"] += 1
                continue
            if u:
                seen.add(u)
            keep.append(a)
        if rep["dedup"]:
            lst[:] = keep

        # 缺省字段补齐
        for a in lst:
            if "bLocked" not in a:
                a["bLocked"] = 0
                rep["defaults"] += 1
            if "iStageLvl" not in a:
                a["iStageLvl"] = 0
                rep["defaults"] += 1
            if "iLevel" not in a:
                a["iLevel"] = 1
                rep["defaults"] += 1

        # 配置里不存在的神器：不删（玩家资产），但统计出来给人看
        for a in lst:
            if not artifact_sys.base(a.get("iItemId", 0)):
                rep["missing_cfg"] += 1

        # I2 / I3
        worn = {}
        for a in sorted(lst, key=lambda x: int(x.get("iItemUid") or 0)):
            h = int(a.get("iHeroId") or 0)
            if not h:
                continue
            if not _hero_exists(h):
                a["iHeroId"] = 0
                rep["hero_cleared"] += 1
                continue
            if h in worn:
                a["iHeroId"] = 0
                rep["worn_dup"] += 1
                continue
            worn[h] = a

        # I4
        for a in lst:
            st_old = int(a.get("iStageLvl") or 0)
            st = max(0, min(MAX_BREAK_STAGE, st_old))
            if st != st_old:
                a["iStageLvl"] = st
                rep["stage_clamped"] += 1
            cap = artifact_sys.max_level(a.get("iItemId", 0), st)
            lv = int(a.get("iLevel") or 1)
            want = max(1, min(int(cap or 60), lv))
            if want != lv:
                a["iLevel"] = want
                rep["level_clamped"] += 1

        # I1 后半：next_uid 必须 > 最大 uid
        mx = max([int(a.get("iItemUid") or 0) for a in lst] or [0])
        nu = gamedata.doc().setdefault("next_uid", {})
        cur = int(nu.get("artifact") or 1)
        if cur <= mx:
            nu["artifact"] = mx + 1
            rep["next_uid"] = mx + 1 - cur
        recovered_heroes = set()
        for a in lst:
            if repair_first_dark_refine(a):
                rep["first_dark_refine"] += 1
                if int(a.get("iHeroId") or 0):
                    recovered_heroes.add(int(a["iHeroId"]))
        if recovered_heroes:
            rep["first_dark_refine_heroes"] = sorted(recovered_heroes)
    return rep


# ---------------------------------------------------------------- 自检
def _selftest():
    """在临时存档上跑（绝不碰真实 save.json）。"""
    import tempfile
    import state
    tmp = tempfile.mkdtemp(prefix="wor_art_")
    state.SAVE_PATH = os.path.join(tmp, "save.json")
    state._data = None
    state._loaded = False
    gamedata._D = None
    gamedata.load()

    fails = []

    def chk(cond, msg):
        print("   [%s] %s" % ("OK" if cond else "!!", msg))
        if not cond:
            fails.append(msg)

    print("① 创建与 I4 夹值")
    gamedata.seed_heroes()
    a = create(200090)                       # 坚壁徽章，breakGroup 10003
    chk(int(a["iStageLvl"]) == 0, "新建神器 stageLvl=0（未突破）")
    chk(int(a["iLevel"]) == 1, "新建神器 level=1")
    chk(int(a["bLocked"]) == 0 and "bLocked" in a, "bLocked 有默认值")
    chk(int(a["iItemUid"]) & 0xffffffff == 200090,
        "UID 低 32 位 = itemId，与客户端 GetArtifactUId 一致")
    chk(int(a["iItemUid"]) >> 32 > 0, "UID 高 32 位是正的实例序号")
    big = create(200090, level=999, stage_lvl=99)
    chk(int(big["iStageLvl"]) == MAX_BREAK_STAGE, "stageLvl 夹到 5")
    chk(int(big["iLevel"]) <= 60, "level 被夹到配置上限内")
    try:
        create(999999)
        chk(False, "不存在的 itemId 应抛错")
    except ValueError:
        chk(True, "不存在的 itemId 抛 ValueError")

    print("② I3：一个英雄只能穿一件")
    hid = int(gamedata.heroes()[0]["iHeroId"])
    b = create(200091)
    ok1, r1 = put_on(a["iItemUid"], hid)
    ok2, r2 = put_on(b["iItemUid"], hid)
    chk(ok1 and r1 == "ok", "第一件穿上")
    chk(ok2 and r2 == "ok", "第二件也穿上（替换语义）")
    chk(int(a["iHeroId"]) == 0, "第一件被自动卸下（I3）")
    chk(int(b["iHeroId"]) == hid, "第二件在位")
    chk(by_hero(hid) is b, "by_hero 返回第二件")
    chk(len([x for x in all_artifacts() if int(x.get("iHeroId") or 0) == hid]) == 1,
        "该英雄身上恰好 1 件")

    print("③ 穿戴闸门")
    ok, why = put_on(b["iItemUid"], 999999)
    chk(not ok and why == "hero_not_found", "不存在的英雄被拒")
    ok, why = put_on(999999, hid)
    chk(not ok and why == "not_found", "不存在的神器被拒")
    ok, why = put_off(b["iItemUid"])
    chk(ok and int(b["iHeroId"]) == 0, "卸下成功")
    ok, why = put_off(b["iItemUid"])
    chk(not ok and why == "not_worn", "重复卸下报 not_worn")

    print("④ 职业/专属适配（suit_for）")
    import artifact_sys
    # 200090 m_profession=0 → 任何人可穿
    chk(artifact_sys.suit_for(200090, hid), "裸装（profession=0）谁都能穿")
    # 200093 是守护者(2)专属随机神器；找个非守护者英雄
    hero_prof = {}
    for x in gamedata.heroes():
        hero_prof[int(x["iHeroId"])] = artifact_sys.hero_profession(int(x["iBaseId"]))
    other = next((h for h, p in hero_prof.items() if p != 2), None)
    if other:
        chk(not artifact_sys.suit_for(200093, other),
            "守护者神器穿不上非守护者（hero=%s prof=%s）" % (other, hero_prof.get(other)))
    # 专属神器只能给对应 baseId
    import artifact_cfg
    ex = artifact_cfg.exclusive_artifact()
    if ex:
        aid, base = ex
        owner = next((int(x["iHeroId"]) for x in gamedata.heroes()
                      if int(x["iBaseId"]) == base), None)
        if owner:
            chk(artifact_sys.suit_for(aid, owner), "专属神器能穿给本人（base=%d）" % base)
            ok, why = put_on(create(aid)["iItemUid"], owner)
            chk(ok, "专属神器 put_on 通过")

    print("⑤ 锁定")
    chk(set_locked([a["iItemUid"]], True) == [a["iItemUid"]], "上锁返回变更")
    chk(set_locked([a["iItemUid"]], True) == [], "重复上锁无变更")
    chk(a["iItemUid"] in locked_uids(), "locked_uids 含它")
    chk(set_locked([a["iItemUid"]], False) == [a["iItemUid"]], "解锁")

    print("⑥ 突破与等级联动（I4）")
    c = create(200090, level=10, stage_lvl=0)
    old, new, clamped = set_stage(c, 5)
    chk(new == 5, "突破到 5")
    chk(int(c["iLevel"]) >= 1, "等级仍在合法区间")

    print("⑦ I1 / I2 / 修复")
    lst = all_artifacts()
    dup = dict(lst[0])
    lst.append(dup)                                   # 人为造重复 uid
    lst.append({"iItemUid": 9001, "iItemId": 200090, "iStageLvl": 9,
                "iLevel": 999, "iHeroId": 999999})    # 越界 + 幽灵英雄
    rep = repair()
    chk(rep["dedup"] == 1, "去重 1 条")
    chk(rep["hero_cleared"] == 1, "幽灵英雄被清零")
    chk(rep["stage_clamped"] >= 1, "stage 被夹")
    chk(rep["level_clamped"] >= 1, "level 被夹")
    uid9001 = by_uid(9001)
    chk(uid9001 and int(uid9001["iStageLvl"]) == 5 and int(uid9001["iLevel"]) <= 60,
        "9001 修好后 stage=5 level<=60")
    chk(int(gamedata.doc()["next_uid"]["artifact"]) > max(
        int(x["iItemUid"]) for x in all_artifacts()), "next_uid 大于最大 uid")

    print("⑦b 老档迁移边界：stageLvl 合法时**不许**擅改玩家进度")
    # 阶段507 之前 seed_gear 把神器写成 stage_lvl=1。那本身是**合法状态**
    #   （突破档 1，等级上限 10→13），不是坏数据 —— 所以 repair 不该把它改回 0。
    #   乱改会把玩家真突破过的档也一起降档，那是另一个方向的假 bug。
    #   判据：只夹**越界**的值（>5 或 <0），不动合法值。
    old = create(200090, level=1, stage_lvl=1)
    rep2 = repair()
    chk(int(old["iStageLvl"]) == 1, "★ stageLvl=1 被保留（合法值不擅改）")
    chk(rep2["stage_clamped"] == 0, "stage_clamped = 0（无可夹）")
    # 越界才夹
    bad = add_raw(200090, level=1, stage_lvl=99)
    repair()
    chk(int(bad["iStageLvl"]) == MAX_BREAK_STAGE, "stageLvl=99 被夹到 5")
    delete([bad["iItemUid"]])

    print("⑧ 删除")
    before = len(all_artifacts())
    gone = delete([uid9001["iItemUid"]])
    chk(len(gone) == 1 and len(all_artifacts()) == before - 1, "删除 1 件")
    chk(delete([999999]) == [], "删不存在的返回空")

    print()
    if fails:
        print("自检失败 %d 项：%s" % (len(fails), fails))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(_selftest())
