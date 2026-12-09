# -*- coding: utf-8 -*-
"""英雄皮肤存档层（阶段513）。

=================================================================
【职责边界】
  skin_cfg.py    = 配置真值（哪些皮肤存在、叫什么、属于谁）   ← 无状态
  skin_store.py  = 状态（玩家拥有哪些、每个英雄穿了哪件）     ← 本文件
  skin_handlers.py = 协议（22301/22303/22305 + 推送 20207）
  三层单向依赖：handler → store → cfg。反向禁止。

=================================================================
【存档形状】—— 键名一律用协议真名，老档可直接读
  gamedata.doc()["skins"] = {
      "owned":   [skinId, ...],          # 已拥有（20207 加、20188 删）
      "dressed": {"<iHeroId>": skinId},  # 每个英雄实例当前穿的皮肤
      "story":   [skinId, ...],          # 已领过「皮肤故事」奖励
      "inited":  True,                   # 是否已做过一次「按配置播种」
  }

=================================================================
【★ 为什么 "owned" 不能只靠"穿着就算有"来推】
=================================================================
客户端 `GetSkinCanShow(heroId, skinId, baseId, hasAndShow)` 的判定顺序
（`GameData/HeroData/HeroDataEx_Skin` proto#16 反汇编 instr 0013~0056）：

    ① heroCfg 存在？
    ② `table.keyof(heroCfg.m_HeroAdvancedSkin, skinId)` 命中 → true（进阶皮肤恒可见）
    ③ `mtHeroData:GetHeroSkinData(skinId)` 非空 → true（**已拥有**）
    ④ `mtActivityData:IsInvisibleSkin(heroId, skinId)` → false（活动隐藏）

而 `GetHeroSkinData(skinId)` 读的就是 `m_CharactorSkinData[skinId]`，
`m_CharactorSkinData` 的**唯一全量写入点**是 22302 `_HandlerMessage_Skin_GetList`
（proto#4，反汇编 instr 0001/0008~0012：`m_CharactorSkinData = msg.mAllSkinData` 逐项拷贝），
增量写入点是 **20207 `_HandlerMessage_Push_Skin_Add`**
（`m_CharactorSkinData[iSkinId] = {}`）。

⇒ 所以「拥有」= **22302 的 map 里有这个 key**。服务端必须把 owned 全量发出去，
  一个都不能少，否则那个皮肤在面板上永远是灰的、点不动。

=================================================================
【★ 为什么穿着状态必须同时写进 CmdHeroData.iSkinId】
=================================================================
`Panel_HeroSkin:DressSkinClick`（proto#18）成功路径调的是
`mtHeroData:SetHeroSkin(false, iHeroId, m_DressSkinId)`（反汇编 instr 0071~0077），
而 `HeroDataEx_Skin:SetHeroSkin`（proto#11）只做一件事：**发 22303 包**。

它**不改本地任何一个字段**，也不等应答 —— 界面刷新靠的是
`DressSkinSuccess(heroId, skinId)` 这个回调（proto#17），而它的调用方
在成功路径里根本不存在（`DressSkinSuccess` 是留给外部调用的公开方法，
`Panel_HeroSkin` 自己没有调用点，反汇编全 chunk 只有 `SETTABLE` 注册一处）。

⇒ **换肤后客户端不会自己刷新**。它下一次刷新来自 20008 `Cmd_Push_SetHeroData`
  里的 `iSkinId`（tag18）—— `_HandlerMessage_Push_SetHeroData` 是整对象替换
  并 `Broadcast(Charactor_DataChange)`（`GameData/HeroData` proto#78 反汇编
  instr 0042/0165/0172 确证），角色主界面与面板都监听这个事件。
  ⇒ 22303 处理完**必须推 20008**，否则「点了穿衣，看着没变」。

  这也解释了用户看到的「角色界面都没有切皮肤的按钮」：按钮本身由
  `_CheckHeroSkinState` 控制（`Form_CharactorMain` proto#49/~170），
  它要求 `mtFunctionData:GetUnlocking(MTTD.Function_HeroSkin=103, Base)` 为真。
  103 在 `CData_Func` 里 `m_LockState=0`（默认开）**但** `FunctionData:_CheckUnlock`
  的第一步是 `_CheckTimelineWithCondition(funcId)`，没进活动 34 的
  `mTimeSwitchFunctionControl` 就返回 nil ⇒ 判未解锁 ⇒ 按钮不出现。
  `func_unlock.S500_SUBSYSTEM_IDS` 里没有 103 —— 这就是根因（本模块的
  `skin_cfg` 不管这事，它归 `func_unlock`）。见 `skin_handlers` 模块头的开关。

自检：python skin_store.py
"""
import os
import sys
import threading

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

sys.stdout.reconfigure(encoding="utf-8")

import gamedata
import skin_cfg

_lock = threading.RLock()

KEY = "skins"


def _int(v, d=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return d


# ---------------------------------------------------------------- 原始块
def _block():
    """存档里的 skins 块（就地可改；调用方必须持锁）。"""
    d = gamedata.doc()
    b = d.get(KEY)
    if not isinstance(b, dict):
        b = {}
        d[KEY] = b
    if not isinstance(b.get("owned"), list):
        b["owned"] = []
    if not isinstance(b.get("dressed"), dict):
        b["dressed"] = {}
    if not isinstance(b.get("story"), list):
        b["story"] = []
    return b


def _norm_ids(seq):
    out = []
    seen = set()
    for v in seq or []:
        n = _int(v)
        if n <= 0 or n in seen:
            continue
        seen.add(n)
        out.append(n)
    return out


# ---------------------------------------------------------------- 播种
def seed(force=False, flush=True):
    """首次建档：把「玩家本来就该有」的皮肤写进存档。返回新增条数。

    `flush=False` 供 `gamedata.load()` 内部调用 —— 那里统一 mark_dirty 后由
    主循环落盘，播种时自己再 flush 一次等于把半成品写盘。

    发什么、为什么：
      · **每个已拥有英雄的默认皮肤**（`baseId*1000`）——客户端
        `GetHeroSkinID` 在拿不到进阶皮肤时会退到这条，但它只在
        `m_HeroAdvancedSkin` 非空时才走那条路；对没有进阶皮肤的英雄
        （294 个里有 282 个），默认皮肤必须**显式存在于 map 里**，
        否则 `_RefreshSkinItemData` 里 `GetHeroSkinData(skinId)` 为 nil ⇒
        该项 `bHas=false` ⇒ 卡片显示「未拥有」并被 SetGray。
        用户看到的就是「我明明有这个角色，皮肤页却是灰的」。
      · **进阶皮肤**（`m_HeroAdvancedSkin`，12 个）—— 客户端自己就当它恒可见
        （`GetSkinCanShow` 步骤②），服务端也跟着给，两边口径一致。

    ★ 不给付费皮肤（SkinType=3，118 个）。它们要靠 GM 发放或商店购买，
      白送会让「皮肤」这个玩法失去意义，也会让用户分不清「发没发到」。
      要发就走 GM（`/api/give/skins`）或 `加所有皮肤`。
    """
    with _lock:
        b = _block()
        if b.get("inited") and not force:
            return 0
        owned = set(_norm_ids(b.get("owned")))
        added = 0
        heroes = gamedata.heroes() or []
        for h in heroes:
            bid = _int(h.get("iBaseId"))
            if bid <= 0 or not skin_cfg.is_hero(bid):
                continue
            for sid in skin_cfg.hero_skins(bid):
                # 默认皮肤恒给；其余只给「进阶」档（SkinType=2）
                if sid == skin_cfg.default_skin(bid) or \
                        _int(skin_cfg.skin_row(sid).get("m_SkinType")) == 2:
                    if sid not in owned:
                        owned.add(sid)
                        added += 1
        b["owned"] = sorted(owned)
        b["inited"] = True
        if flush:
            gamedata.flush()
        else:
            # 在 `gamedata.load()` 内部：不落盘，由调用方统一 mark_dirty。
            import state as _state
            _state.mark_dirty()
        return added


# ---------------------------------------------------------------- 查询
def owned_ids():
    with _lock:
        return _norm_ids(_block().get("owned"))


def owns(skin_id):
    sid = _int(skin_id)
    if sid <= 0:
        return False
    return sid in set(owned_ids())


def dressed_map():
    """{iHeroId(int): skinId(int)}。"""
    with _lock:
        raw = _block().get("dressed") or {}
        out = {}
        for k, v in raw.items():
            hid, sid = _int(k), _int(v)
            if hid > 0 and sid > 0:
                out[hid] = sid
        return out


def dressed_skin(hero_id):
    """该英雄实例当前穿的皮肤；0 = 穿默认。"""
    hid = _int(hero_id)
    sid = dressed_map().get(hid, 0)
    if sid:
        return sid
    h = gamedata.hero(hid)
    if not h:
        return 0
    # 存档里英雄自带的 iSkinId 才是真源（20008 就发它）
    return _int(h.get("iSkinId"))


def story_claimed():
    with _lock:
        return set(_norm_ids(_block().get("story")))


# ---------------------------------------------------------------- 写入
def grant(skin_ids):
    """发放皮肤。返回 (新增列表, 已拥有列表)。非法 id 直接丢。"""
    want = []
    for v in skin_ids or []:
        sid = _int(v)
        if not skin_cfg.is_grantable(sid):
            continue
        want.append(sid)
    if not want:
        return [], []
    with _lock:
        b = _block()
        owned = set(_norm_ids(b.get("owned")))
        added, already = [], []
        for sid in want:
            if sid in owned:
                already.append(sid)
            else:
                owned.add(sid)
                added.append(sid)
        if added:
            b["owned"] = sorted(owned)
            gamedata.flush()
        return added, already


def grant_all(hero_base_id=0):
    """把某个英雄（或全部英雄）的全部可穿戴皮肤发齐。返回新增列表。

    ★ 只发 `catalog()` 里的行（已被 Unit 声明或公式默认），
      不发 Skin 表里 3898 行 Enemy/Boss 占位 —— 见 `skin_cfg.is_grantable`。
    """
    targets = []
    if hero_base_id:
        targets = skin_cfg.hero_skins(hero_base_id)
    else:
        for r in skin_cfg.catalog():
            targets.append(r["skinId"])
    added, _ = grant(targets)
    return added


def dress(hero_id, skin_id):
    """穿皮肤。返回 (ok, 原因)。

    校验顺序与客户端 `_CheckHeroSkinState` / `GetSkinCanShow` 对齐：
      ① 英雄实例存在
      ② 皮肤属于该英雄的 `m_HeroAllSkin ∪ m_HeroAdvancedSkin ∪ {baseId*1000}`
      ③ 已拥有（或就是默认皮肤 —— 默认皮肤不需要"拥有"这个概念）
    成功后**同时**写两处：
      · `skins.dressed[iHeroId] = skinId`
      · `hero.iSkinId = skinId`   ← 20008 就发它，客户端只认这个
    """
    hid, sid = _int(hero_id), _int(skin_id)
    if hid <= 0:
        return False, "iHeroId 非法"
    h = gamedata.hero(hid)
    if not h:
        return False, "英雄 %d 不存在" % hid
    bid = _int(h.get("iBaseId"))
    if sid <= 0:
        return False, "iSkinId 非法"
    if not skin_cfg.skin_row(sid):
        return False, "皮肤 %d 配置里不存在" % sid
    allowed = set(skin_cfg.hero_skins(bid))
    if sid not in allowed:
        return False, "%d 不属于英雄 %d(base %d)" % (sid, hid, bid)
    is_default = sid == skin_cfg.default_skin(bid)
    if not is_default and not owns(sid):
        return False, "皮肤 %d 未拥有" % sid
    with _lock:
        b = _block()
        b["dressed"][str(hid)] = sid
        h["iSkinId"] = sid
        gamedata.flush()
    return True, ""


def undress(hero_id):
    """脱皮肤（回默认）。返回 (ok, 原因, 新皮肤 id)。"""
    hid = _int(hero_id)
    h = gamedata.hero(hid)
    if not h:
        return False, "英雄 %d 不存在" % hid, 0
    bid = _int(h.get("iBaseId"))
    d = skin_cfg.default_skin(bid)
    with _lock:
        b = _block()
        b["dressed"].pop(str(hid), None)
        h["iSkinId"] = d if skin_cfg.skin_row(d) else 0
        gamedata.flush()
        cur = _int(h.get("iSkinId"))
    return True, "", cur


def claim_story(skin_id):
    """领皮肤故事奖励。返回 (ok, 原因)。

    只记账、不发东西：奖励内容在 `CData_CommonConfig.iCheckSkinStoryReward`
    里配的是**道具**，客户端 `_RefreshSkinStoryRewardShow` 会自己读配置显示；
    真要给道具得走 `builders.reward_pushes`，见 `skin_handlers.h_claim_story`。
    这里先只保证「红点灭掉」这一件事成立（`bStoryRewardClaimed` 由 22306 回包写）。
    """
    sid = _int(skin_id)
    if sid <= 0 or not skin_cfg.skin_row(sid):
        return False, "皮肤 %d 不存在" % sid
    if not owns(sid):
        return False, "皮肤 %d 未拥有" % sid
    with _lock:
        b = _block()
        got = set(_norm_ids(b.get("story")))
        if sid in got:
            return False, "皮肤 %d 的故事奖励已领过" % sid
        got.add(sid)
        b["story"] = sorted(got)
        gamedata.flush()
    return True, ""


# ---------------------------------------------------------------- 迁移
def repair():
    """把老档拉回合法状态。返回 {"dropped": n, "dressed_fixed": n}。

    只做两件事（不变量）：
      I1  `owned` 里的 id 必须在 Skin 表里存在 —— 悬空 id 会让客户端
          `CValue_BySkinId` 拿到 `nullObj`，`m_mSkinName` 是 nil，
          面板里显示成空白卡片。丢弃。
      I2  `dressed` 的 heroId 必须存在，skinId 必须属于该英雄；否则清零。
    """
    dropped = 0
    fixed = 0
    with _lock:
        b = _block()
        owned = []
        for sid in _norm_ids(b.get("owned")):
            if skin_cfg.is_grantable(sid):
                owned.append(sid)
            else:
                dropped += 1
        b["owned"] = owned
        dressed = {}
        for k, v in (b.get("dressed") or {}).items():
            hid, sid = _int(k), _int(v)
            h = gamedata.hero(hid) if hid > 0 else None
            if not h:
                fixed += 1
                continue
            bid = _int(h.get("iBaseId"))
            if sid not in set(skin_cfg.hero_skins(bid)):
                fixed += 1
                continue
            dressed[str(hid)] = sid
        b["dressed"] = dressed
        story = [s for s in _norm_ids(b.get("story")) if skin_cfg.is_grantable(s)]
        if len(story) != len(b.get("story") or []):
            dropped += len(b.get("story") or []) - len(story)
        b["story"] = story
    return {"dropped": dropped, "dressed_fixed": fixed}


# ---------------------------------------------------------------- 自检
def _selftest():
    import tempfile
    import state

    fails = []
    keep = state.SAVE_PATH
    state.SAVE_PATH = os.path.join(tempfile.mkdtemp(prefix="wor_skin_"), "s.json")
    try:
        gamedata.load()
        gamedata.seed_heroes()
        print("① 播种")
        n = seed(force=True)
        print("   新增 %d 个；owned=%d" % (n, len(owned_ids())))
        if n <= 0:
            fails.append("播种没发出任何皮肤")
        heroes = gamedata.heroes()
        need = set()
        for h in heroes:
            bid = _int(h.get("iBaseId"))
            if skin_cfg.is_hero(bid):
                need.add(skin_cfg.default_skin(bid))
        missing = need - set(owned_ids())
        print("   英雄默认皮肤 %d 个，缺 %d 个" % (len(need), len(missing)))
        if missing:
            fails.append("默认皮肤没发全：%s" % sorted(missing)[:5])

        print()
        print("② 幂等")
        again = seed(force=True)
        print("   再播一次新增 = %d（应为 0）" % again)
        if again:
            fails.append("seed 不幂等，又发了 %d" % again)

        print()
        print("③ 发放 / 已拥有")
        a, y = grant([2004100])
        print("   grant(2004100) 新增=%s 已有=%s" % (a, y))
        if a != [2004100]:
            fails.append("grant 2004100 应该新增")
        a2, y2 = grant([2004100])
        print("   再 grant 同 id -> 新增=%s 已有=%s" % (a2, y2))
        if a2:
            fails.append("重复 grant 不该有新增")
        bad, _ = grant([1, 2, 0, -5, 99999999])
        print("   grant(垃圾 id) 新增=%s（应为空）" % bad)
        if bad:
            fails.append("垃圾 id 不该被接受")

        print()
        print("④ 穿戴")
        h = [x for x in gamedata.heroes() if _int(x.get("iBaseId")) == 2004]
        if not h:
            fails.append("存档里没有 base 2004 的英雄，无法测穿戴")
        else:
            hid = _int(h[0].get("iHeroId"))
            ok, why = dress(hid, 2004100)
            print("   dress(%d, 2004100) -> %s %s" % (hid, ok, why))
            if not ok:
                fails.append("dress 失败: %s" % why)
            print("   hero.iSkinId = %s" % (gamedata.hero(hid) or {}).get("iSkinId"))
            if _int((gamedata.hero(hid) or {}).get("iSkinId")) != 2004100:
                fails.append("dress 没写进 hero.iSkinId（20008 会发不出去）")
            print("   dressed_skin = %s" % dressed_skin(hid))
            # 未拥有的付费皮肤
            ok2, why2 = dress(hid, 2006100)
            print("   dress 别人的皮肤 -> %s %s" % (ok2, why2))
            if ok2:
                fails.append("不该允许穿别人的皮肤")
            # 脱
            ok3, why3, cur = undress(hid)
            print("   undress -> %s cur=%s" % (ok3, cur))
            if not ok3 or cur != 2004000:
                fails.append("undress 应回默认 2004000，实得 %s" % cur)

        print()
        print("⑤ 落盘重读")
        gamedata.flush()
        gamedata.load()
        print("   重读后 owned=%d dressed=%s" % (len(owned_ids()), dressed_map()))
        if 2004100 not in owned_ids():
            fails.append("重读后 owned 丢了 2004100")

        print()
        print("⑥ 故事奖励")
        ok, why = claim_story(2004100)
        print("   claim(2004100) -> %s %s" % (ok, why))
        if not ok:
            fails.append("首次领取应成功: %s" % why)
        ok2, why2 = claim_story(2004100)
        print("   再领 -> %s %s" % (ok2, why2))
        if ok2:
            fails.append("重复领取不该成功")

        print()
        print("⑦ 迁移（脏档）")
        d = gamedata.doc()
        d[KEY]["owned"] = list(d[KEY]["owned"]) + [99999999, 1]
        d[KEY]["dressed"]["999999"] = 2004100
        rep = repair()
        print("   %s" % rep)
        if 99999999 in owned_ids() or 1 in owned_ids():
            fails.append("repair 没剔掉悬空 id")
        if "999999" in _block().get("dressed", {}):
            fails.append("repair 没清掉不存在的 heroId")

        print()
        print("⑧ grant_all")
        before = set(owned_ids())
        n2 = len(grant_all(0))
        after = set(owned_ids())
        print("   grant_all(全部) 新增 %d，owned %d -> %d"
              % (n2, len(before), len(after)))
        print("   2004 的皮肤现在全有: %s"
              % [s for s in skin_cfg.hero_skins(2004) if owns(s)])
        if n2 <= 0:
            fails.append("grant_all(全部) 没发出东西")
        want = {r["skinId"] for r in skin_cfg.catalog() if skin_cfg.is_grantable(r["skinId"])}
        lost = want - after
        print("   目录里可发的 %d 个，发完仍缺 %d 个" % (len(want), len(lost)))
        if lost:
            fails.append("grant_all 漏发 %d 个：%s" % (len(lost), sorted(lost)[:5]))
    finally:
        state.SAVE_PATH = keep
        state.load()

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
