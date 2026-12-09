# -*- coding: utf-8 -*-
"""神器（Artifact）业务层（阶段507）—— 14 个 op 的服务端实现。

=================================================================
【为什么会有这个文件（真实故障现场）】
  用户报「神器无法装备到角色身上」。
  证据链（全部实测，不是推测）：
    1. `_docs/dualsrv_spawn.log` 第 276804 字节处：
         [4106] <= op=21855 seq=133 明文19B
                70 00 df aa 01 01 85 01 45 08 70 00 0a 01 e2 8e 06 80 80
       按 SDP 解开 = `SBeg(tag0){ tag0=10, tag1=100194 }`
       ⇒ 客户端**确实发了** `Cmd_Artifact_PutOn_CS{iItemUid=10, iHeroId=100194}`。
    2. `grep -rn "21855" WOR_Offline/server/*.py` → **零命中**。
       `HANDLERS` 里只有 `21851: h_artifact_list`，其它 13 个神器 op 一个都没有。
    3. 于是落到 `_tools/dualsrv_spawn.py:2204` 的通用兜底
       「未知 op 一律按请求 id+1 回对应 SC」，回了 `70 80`（空对象）。
       客户端 `_NetworkEventCallback`(NetworkManager proto#9) 拿空 SC 也没报错
       （而且 `_HandlerMessage_Artifact_PutOn_SC` 在 ArtifactData 的方法表里
        **根本不存在** —— proto#0 只有 91 个 SETTABLE，PutOn/PutOff 两个不在其中），
       所以「点了没反应、也没报错」。
    4. 存档 `%LOCALAPPDATA%\\WOR_Offline\\save.json` 里 33 件神器
       **全部没有 `iHeroId` 字段** ⇒ 从来没有任何一次穿戴被落库。

  ⇒ 本文件补上 21851~21876 全部 14 个 op + 20151/20152/20276 三个推送，
    并把「改存档 → 推 20152」这条链固化；另外给登录补一次全量落地。

=================================================================
【op 全景（_docs/proto2.json 实测存在）】
  查询    21851 -> 21852  GetList
  成长    21853 -> 21854  UpLevel            吃其它神器升等级
          21865 -> 21866  Refine             洗练（普通=1 / 高级=2）
          21867 -> 21868  DarkRefine         暗精炼（产生候选，存 vTmpDarkAttrs）
          21869 -> 21870  DarkRefineChoose   **采纳**候选（bTheNewOne）
  穿脱    21855 -> 21856  PutOn
          21857 -> 21858  PutOff
          21871 -> 21872  BatchHeroPutOff
  管理    21861 -> 21862  Lock
          21873 -> 21874  BatchLock
          21875 -> 21876  BatchUnLock
  产出    21859 -> 21860  Decompose          分解（SC 带 vReward）
          21863 -> 21864  Composite          碎片合成（SC 带 vReward）
  推送    20151 Push_DelArtifact / 20152 Push_UpdateArtifactData / 20276 Push_Artifact_BagCapacity

=================================================================
【与装备层的两条分工约定】
  ① 神器**不参与**装备的 20114 推送，装备**不参与**神器的 20152。
     两条链各走各的 ctx 键（`equip_push` vs `artifact_push`），
     在 `handlers.post_push` 里各自 pop，不会互相串。
  ② 神器**不进** `gamedata.items()` 的数量表。它的"拥有"表达在
     `artifacts` 数组里（一件一个 uid）。`h_artifact_list` 里那句
     `it.setdefault(a["iItemId"], 1)` 是给**客户端配置缓存**用的
     （mtItemData 要有这个 itemId 的配置行才画得出图标），不是数量。

=================================================================
【失败必须可解释】
  所有 handler 都返回 `(body, label)`，且**失败也回合法 SC**（回显当前真值）。
  「余额不足 / 职业不符 / 已满级」这类业务失败一律：不扣钱、不改档、
  SC 里回当前真值 ⇒ 客户端表现就是"没变化"，而不是"卡住"。
  （与 equip_handlers 的约定一致，理由见该文件模块头。）

自检：python artifact_handlers.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import artifact_cfg as C
import artifact_free
import artifact_proto as P
import artifact_store as S
import artifact_sys as SY
import builders
import gamedata

GOLD = 1
_rng = None


# ---------------------------------------------------------------- 推送记账
def _push(ctx, update=None, dele=None):
    """登记待推送的神器。

    ★ 键名 `artifact_push` 与装备的 `equip_push` **必须不同** ——
      两者在 `handlers.post_push` 里分别 pop 并转成 20152 / 20114。
      共用一个键会让装备被当成神器编码（结构不同，客户端 unpack 直接失败）。
    """
    if ctx is None:
        return
    box = ctx.setdefault("artifact_push", {})
    if update:
        box.setdefault("update", []).extend(update)
    if dele:
        box.setdefault("del", []).extend(dele)


def _note_cost(ctx, pairs):
    """把「本回合为了神器花掉了什么」记进 ctx，交给 builders.reward_pushes。

    为什么不用自己发 20007：通道分派（金币/钻石/体力/水晶/经验书…）
    全项目唯一真源是 `builders.item_channel`。神器洗练要花
    金币(1) + 洗练石(10012~10014)，这三者通道不同，
    自己写 `if iid == 1` 必然漏掉一种（阶段495 已经在体力上犯过这个错）。
    """
    if ctx is None:
        return
    box = ctx.setdefault("artifact_cost", [])
    for iid, n in (pairs or []):
        iid, n = int(iid), int(n)
        if iid > 0 and n:
            box.append((iid, n))


def _can_pay(cost):
    """整笔校验（不允许部分扣）。返回 (ok, 缺什么)。"""
    need = {}
    for iid, n in (cost or []):
        iid, n = int(iid), int(n)
        if iid > 0 and n > 0:
            need[iid] = need.get(iid, 0) + n
    for iid, n in need.items():
        if iid == GOLD:
            if int(gamedata.currency().get("coin", 0)) < n:
                return False, (iid, n)
            continue
        if int(gamedata.item_count(iid)) < n:
            return False, (iid, n)
    return True, None


def _pay(cost, ctx=None):
    """扣费。调用前必须 `_can_pay` 过一遍。返回实际扣掉的 [(itemId, num)]。"""
    done = []
    for iid, n in (cost or []):
        iid, n = int(iid), int(n)
        if iid <= 0 or n <= 0:
            continue
        if iid == GOLD:
            if gamedata.spend_currency(coin=n):
                done.append((iid, n))
        else:
            gamedata.add_item(iid, -n)
            done.append((iid, n))
    if ctx is not None and done:
        _note_cost(ctx, [(i, -n) for i, n in done])
    return done


def _elite_count():
    """CurrencyType.ArtifactElite（itemId 19）的持有量。proto#28 的狗粮计数会加它。"""
    try:
        return int(gamedata.item_count(SY.ARTIFACT_ELITE))
    except Exception:                                   # noqa: BLE001
        return 0


def _label(name, a=None):
    if a is None:
        return name
    return "%s(uid=%s item=%s lv=%s st=%s hero=%s)" % (
        name, a.get("iItemUid"), a.get("iItemId"), a.get("iLevel"),
        a.get("iStageLvl"), a.get("iHeroId") or 0)


# ---------------------------------------------------------------- 查询
def h_get_list(ctx):
    """21851 -> 21852。全量 + 锁定列表 + 容量。

    ★ 为什么必须带 `vLockedArtifactIds`：客户端 `_HandlerMessage_Artifact_GetList_SC`
      (proto#13) 用 `m_vLockedArtifacts = {}` **先清空再重建**，
      `IsArtifactLocked`(proto#14) 只查这张表。不发 = 全部当未锁定。
    ★ 为什么 `refresh` 不必做：神器属性是纯函数（等级→属性），
      没有缓存在存档里，见 artifact_store 模块头「为什么属性不落档」。
    """
    arts = list(gamedata.artifacts())
    return (P.sc_list(arts, capacity=S.capacity(), locked=S.locked_uids()),
            "Artifact_GetList_SC(%d 件 锁 %d)" % (len(arts), len(S.locked_uids())))


# ---------------------------------------------------------------- 穿脱
def h_put_on(ctx):
    """21855 -> 21856。**这就是用户报的那个功能。**

    校验顺序（照客户端的判据排，见 artifact_sys 模块头 ⑧）：
      1. 神器存在
      2. 英雄存在（实例 id，不是 baseId）
      3. 适配：职业 / 专属 / 裸装
      4. I3：该英雄原有神器自动卸下（客户端「替换」语义）
    成功后推 20152（含被换下的那件，否则客户端还画着旧的）。
    """
    uid, hero_id = P.cs_put_on(ctx.get("cs") or b"")
    a = S.by_uid(uid)
    if not a:
        return (P.sc_empty(21856), "Artifact_PutOn_SC(uid=%s 不存在)" % uid)
    if not hero_id:
        return (P.sc_empty(21856), "Artifact_PutOn_SC(uid=%s 没给 iHeroId)" % uid)
    if not S._hero_exists(hero_id):
        return (P.sc_empty(21856),
                "Artifact_PutOn_SC(英雄 %s 不存在)" % hero_id)
    item_id = int(a.get("iItemId") or 0)
    ok, reason, why = SY.suit_reason(item_id, hero_id)
    if not ok:
        # 不改档、回空 SC：客户端自己会按 IsArtifactSuitForHero 置灰/tips，
        # 真到了这一步说明客户端没挡住 —— 服务端不配合，但也不报错。
        return (P.sc_empty(21856),
                "Artifact_PutOn_SC(拒绝 %s：%s)" % (_label("器", a), why))
    source_hero = int(a.get("iHeroId") or 0)
    prev = S.by_hero(hero_id)                      # 换下旧的那件
    okk, r = S.put_on(uid, hero_id)
    if not okk:
        return (P.sc_empty(21856), "Artifact_PutOn_SC(失败 %s)" % r)
    upd = [a]
    if prev is not None and int(prev.get("iItemUid") or 0) != int(a.get("iItemUid") or 0):
        upd.append(prev)
    _push(ctx, update=upd)
    # ★ [阶段509] 神器属性折进英雄战力 => 穿戴后重算并重推 20008
    _hero_refresh(ctx, [source_hero, hero_id])
    return (P.sc_empty(21856),
            "Artifact_PutOn_SC(%s -> hero=%s%s)"
            % (_label("穿上", a), hero_id,
               "" if len(upd) == 1 else "，换下 uid=%s" % prev.get("iItemUid")))


def _hero_refresh(ctx, hero_ids):
    """登记「这些英雄的战力要重算重推」（20008）。

    ★ [阶段509] 为什么：神器的基础属性 + 洗练 + 暗精炼全部会并进 mAttr
      与 iPower（见 `hero_gear_attr`）。不推 20008 的话客户端列表里的战力
      一动不动 —— 玩家看到的就是「神器词条没生效」。
      与 `equip_handlers._hero_push` 同一个契约，但必须使用独立队列；
      总推送链先消费装备队列，若共用键会把 20008 发到 20152 前面。
    """
    if ctx is None:
        return
    box = ctx.setdefault("artifact_hero_refresh", [])
    for hid in hero_ids or []:
        hid = int(hid or 0)
        if hid and hid not in box:
            box.append(hid)


def _hero_refresh_for_artifacts(ctx, artifacts):
    """Refresh owners of worn artifacts whose effective attributes changed."""
    _hero_refresh(ctx, [int(a.get("iHeroId") or 0)
                        for a in (artifacts or []) if a])


def h_put_off(ctx):
    """21857 -> 21858。

    ★ 这个 op 的 uid 在 **tag1**（见 artifact_proto 模块头坑①）。
    ★ 客户端 proto#15 `SendMessage_Artifact_PutOff_CS(iItemUid, iHeroId)` 里
      iHeroId 落不进结构（proto 只有 tag1=iItemUid），所以 heroId 恒 0；
      真正的"从谁身上卸"由服务端按 uid 反查存档。
    """
    uid, _ = P.cs_put_off(ctx.get("cs") or b"")
    a = S.by_uid(uid)
    if not a:
        return (P.sc_empty(21858), "Artifact_PutOff_SC(uid=%s 不存在)" % uid)
    hero_was = int(a.get("iHeroId") or 0)
    ok, r = S.put_off(uid)
    if not ok:
        return (P.sc_empty(21858), "Artifact_PutOff_SC(uid=%s 未穿戴:%s)" % (uid, r))
    _push(ctx, update=[a])
    if hero_was:
        _hero_refresh(ctx, [hero_was])
    return (P.sc_empty(21858),
            "Artifact_PutOff_SC(%s 从 hero=%s 卸下)" % (_label("卸下", a), hero_was))


def h_batch_hero_put_off(ctx):
    """21871 -> 21872 批量卸下。

    `vItemUid` 装的是**神器的 uid**（不是英雄 uid）。判据两条：
      · 字段名是 `vItemUid`（21855 里的 `iItemUid` 才是"一件神器"的单数形）；
      · 客户端 `Send_Artifact_BatchHeroPutOff_CS`(proto#65) 里没有 iHeroId 字段，
        只有 `vItemUid` —— 想按英雄批量卸下就无处传英雄 id。
    语义 = "把这些 uid 的神器全部卸下"（名字里的 Hero 指"从英雄身上"，不是"按英雄"）。
    """
    uids = P.cs_batch_uids(ctx.get("cs") or b"")
    changed = []
    owners = []
    for u in uids:
        a = S.by_uid(u)
        if a and int(a.get("iHeroId") or 0):
            owners.append(int(a.get("iHeroId") or 0))
            S.put_off(u)
            changed.append(a)
    if changed:
        _push(ctx, update=changed)
        _hero_refresh(ctx, owners)
    return (P.sc_empty(21872),
            "Artifact_BatchHeroPutOff_SC(卸下 %d/%d 件)" % (len(changed), len(uids)))


# ---------------------------------------------------------------- 锁定
def h_lock(ctx):
    """21861 -> 21862。单件上/解锁。

    ★ SC 必须**回显** iItemUid/bLocked：客户端 proto#64 `_HandlerMessage_Artifact_Lock_SC`
      用它改本地 `m_vLockedArtifacts` 并弹提示。回空 SC 的话
      本地状态不变（点锁图标没反应），虽然服务端存对了。
    """
    uid, locked = P.cs_lock(ctx.get("cs") or b"")
    a = S.by_uid(uid)
    if not a:
        return (P.sc_empty(21862), "Artifact_Lock_SC(uid=%s 不存在)" % uid)
    S.set_locked([uid], locked)
    vals = {"iItemUid": int(uid), "bLocked": 1 if locked else 0}
    import proto2
    return (proto2.enc_wrap(21862, vals),
            "Artifact_Lock_SC(uid=%s %s)" % (uid, "锁定" if locked else "解锁"))


def _batch_lock(ctx, op_sc, locked, name):
    uids = P.cs_batch_uids(ctx.get("cs") or b"")
    changed = S.set_locked(uids, locked)
    return (P.sc_batch_lock(op_sc, uids),
            "%s(%s %d/%d 件)" % (name, "锁定" if locked else "解锁",
                                 len(changed), len(uids)))


def h_batch_lock(ctx):
    """21873 -> 21874。"""
    return _batch_lock(ctx, 21874, True, "Artifact_BatchLock_SC")


def h_batch_unlock(ctx):
    """21875 -> 21876。"""
    return _batch_lock(ctx, 21876, False, "Artifact_BatchUnLock_SC")


# ---------------------------------------------------------------- 升级（吃神器）
def h_up_level(ctx):
    """21853 -> 21854。**这一个 op 承担两件事：突破（喂神器）与强化（纯道具）。**

    ★ 依据是客户端自己的一段分派（ArtifactData proto#47 / #48）★
      proto#47 `SendMessage_Artifact_UpLevel_CS(iItemUid, vUpStageItem)` 只发包；
      真正的语义在 proto#48（成功回调）里 —— 它按 **vUpStageItem 是否为空**
      广播两个不同事件：

          L1458  LEN  R1 := #vUpStageItem
          L1458  LT   if (0 < #vUpStageItem) then pc++      -- 非空 → 不跳
          L1458  JMP  -> pc 19                              -- 空   → 跳
          L1459  ... Broadcast(EventDefine.Equip_Af_Break_Succeed, iItemUid)     ← feed 非空
          L1461  ... Broadcast(EventDefine.Equip_Af_Intensify_Succeed, iItemUid) ← feed 空

      字段名 `vUpStageItem` 本身也是判据：**Stage** = 突破档，不是 level。
      ⇒ **feed 非空 = 突破**（把这几件神器当突破材料烧掉），
        **feed 空  = 强化**（只花道具，等级 +1）。

      ★ 曾经按相反方向实现过一次（feed 非空当强化），
        表现在自检里就是「提交 3 件狗粮，等级没涨」——
        因为强化分支要求的是道具（4 个突破石），而那批狗粮根本不该是强化材料。

    【两张消耗表分属两个结构，最容易搞混】
      `ArtifactLevelUp.m_Consume` = **背包道具** [[itemId, num]]（实测 [[18,4]]）
                                    → 强化一次花 4 个突破石
      `Artifactbreak.m_Consume`   = **神器件数** 裸 int（实测 1）
                                    → 突破一次烧 1 件神器
      `Artifactbreak.m_ExtraCost` = **背包道具** [[itemId, num]]（实测 [[18,10]]）
      判据：前者是 [id, num] 二元组、能丢给 `gamedata.item_count()`
            查；后者是裸 int，**不能**（它是件数，不是 itemId）。

    【突破前置：必须先满级】
      `IsArtifactCanBreak`(proto#28) pc0019~0021：
          iLevel < GetMaxLevel()  → return false
      而 `IsMaxStageLv`(proto#18) = `iLevel >= GetMaxLevel()`。
    """
    uid, feed = P.cs_up_level(ctx.get("cs") or b"")
    a = S.by_uid(uid)
    if not a:
        return (P.sc_empty(21854), "Artifact_UpLevel_SC(uid=%s 不存在)" % uid)
    item_id = int(a.get("iItemId") or 0)
    lv = int(a.get("iLevel") or 1)
    st = int(a.get("iStageLvl") or 0)
    cap = SY.max_level(item_id, st)

    if feed:
        # ---------------- 突破分支（vUpStageItem 非空）
        if lv < cap:
            return (P.sc_empty(21854),
                    "Artifact_UpLevel_SC(%s 未满级 %d/%d，突破需要先满级)"
                    % (_label("器", a), lv, cap))
        nxt = SY.next_stage_cost(item_id, st)
        if nxt is None:
            return (P.sc_empty(21854),
                    "Artifact_UpLevel_SC(%s 已到顶突破 %d/%d"
                    % (_label("器", a), st, SY.max_breakthrough(item_id)))
        gone, why = _advance(a, nxt, feed, ctx)
        if why:
            return (P.sc_empty(21854),
                    "Artifact_UpLevel_SC(%s 突破失败：%s" % (_label("器", a), why))
        _push(ctx, update=[a], dele=gone)
        _hero_refresh_for_artifacts(ctx, [a])
        return (P.sc_empty(21854),
                "Artifact_UpLevel_SC(%s 突破 %d->%d 烧掉 %d 件 -> 上限 %d（道具%s）"
                % (_label("突", a), st, int(a.get("iStageLvl") or 0), len(gone),
                   SY.max_level(item_id, int(a.get("iStageLvl") or 0)),
                   "免费" if artifact_free.break_free() else "已扣"))

    # ---------------- 强化分支（vUpStageItem 为空）
    if lv >= cap:
        return (P.sc_empty(21854),
                "Artifact_UpLevel_SC(%s 已满级 %d/%d（再进一步要走突破：带 vUpStageItem）"
                % (_label("器", a), lv, cap))
    cost = SY.levelup_cost(item_id, lv + 1) or {}
    need_items = [[int(x[0]), int(x[1])] for x in (cost.get("consume") or [])
                  if isinstance(x, (list, tuple)) and len(x) >= 2]
    # ★ [阶段508] 强化免费（默认开，WOR_FREE_ARTIFACT=0 回收费）。
    #   判据收口在 artifact_free.cost_to_pay —— 这里只拿"实际要扣什么"，
    #   不写 `if free: need=[]`，这样开关一关就整体回收费，不会漏一处。
    #   实测强化材料只有 itemId 18（突破石），组 1005 满级前一级要 375 个。
    need_items = artifact_free.cost_to_pay("uplevel", need_items,
                                           uid=int(a.get("iItemUid") or 0),
                                           item_id=item_id)
    if need_items:
        ok_pay, miss = _can_pay(need_items)
        if not ok_pay:
            return (P.sc_empty(21854),
                    "Artifact_UpLevel_SC(%s 强化道具不足，缺 itemId=%s（需要 %s）"
                    % (_label("器", a), miss, need_items))
        _pay(need_items, ctx)
    new_lv = S.set_level(a, lv + 1)
    _push(ctx, update=[a])
    _hero_refresh_for_artifacts(ctx, [a])
    return (P.sc_empty(21854),
            "Artifact_UpLevel_SC(%s 强化 lv %d->%d/%d（%s）"
            % (_label("升", a), lv, new_lv, cap,
               ("花掉 %s" % (need_items,)) if need_items else "免费"))


def _advance(a, nxt, feed, ctx):
    """执行突破（h_up_level 的 feed 非空分支）。返回 (删掉的 uid 列表, 失败原因或 None)。

    消耗两笔（并列，不是"或"）：
      · `Artifactbreak.m_Consume` 件神器 —— 从客户端提交的 `feed` 里挑可用的
      · `Artifactbreak.m_ExtraCost` 背包道具 —— [[itemId, num]]

    ★ 只用玩家**提交的** feed，不自己去仓库里凑。
      客户端 `Form_ArtifactBuildUpSelect` 是让玩家先勾选再确认的，
      服务端"自动凑材料"会烧掉玩家没勾的东西（那是灾难，不是功能）。
    """
    item_id = int(a.get("iItemId") or 0)
    uid = int(a.get("iItemUid") or 0)
    extra = [[int(x[0]), int(x[1])] for x in (nxt.get("extra") or [])
             if isinstance(x, (list, tuple)) and len(x) >= 2]
    # ★ [阶段508] 突破的**道具**免费（默认开，与强化同口径）。
    #   这一处第一版漏了 —— 客户端把 18 号抬到 2000 之后，突破界面不再显示
    #   "400/500"，玩家点下去却仍然失败：因为这里从来没走免费层。
    #   症状是「显示够、点了说材料不足」，比原来的"显示不够"更难查。
    #   ★ 只免道具：下面 `nxt["consume"]`（要烧几件神器）**始终要付** ——
    #     那是突破的玩法核心（截图底部「吞噬同名神器可突破」）。
    extra = artifact_free.cost_to_pay("break", extra, uid=uid, item_id=item_id)
    if extra:
        ok, miss = _can_pay(extra)
        if not ok:
            return [], "道具不足，缺 itemId=%s（需要 %s）" % (miss, extra)
    need = int(nxt.get("consume") or 0)

    allowed = [int(x) for x in (C.artifact(item_id) or {}).get("m_BreakArtifact") or []]
    usable, seen, mats = [], set(), []

    def _as_artifact(x):
        """解析官方 64 位实例 UID、旧 itemId 输入和普通道具 ID。"""
        v = int(x or 0)
        if v <= 0:
            return None, "none"
        # Captured 21853: feed=[223338513293], an exact selected artifact UID.
        # A missing/locked/worn instance must never fall back to another copy.
        if v > 0xffffffff:
            candidate = S.by_uid(v)
            if candidate and (v & 0xffffffff) == int(candidate.get("iItemId") or 0):
                return candidate, "uid"
            return None, "uid"
        if C.artifact(v) is None:
            # Keep small material IDs distinct from colliding legacy UIDs.
            return None, "item_uid"
        cands = [b for b in S.by_item_id(v)
                 if int(b.get("iItemUid") or 0) != uid
                 and int(b.get("iItemUid") or 0) not in seen
                 and not int(b.get("iHeroId") or 0)
                 and not int(b.get("bLocked") or 0)]
        return (min(cands, key=lambda b: int(b["iItemUid"])) if cands else None), "item"

    for x in feed:
        b, kind = _as_artifact(x)
        if b is None:
            if kind == "item_uid":
                # Only configured materials may replace an artifact slot below.
                mats.append(int(x))
            continue
        u = int(b.get("iItemUid") or 0)
        if u == uid or u in seen:
            continue
        if int(b.get("iItemId") or 0) not in allowed:
            continue
        if int(b.get("iHeroId") or 0) or int(b.get("bLocked") or 0):
            continue
        seen.add(u)
        usable.append(b)
    # Plan both costs before paying either; an incomplete selection spends nothing.
    need_more = need - len(usable)
    spend = []
    if need_more > 0 and mats:
        planned = {}
        for m in mats:
            if m in allowed and int(gamedata.item_count(m)) > planned.get(m, 0):
                planned[m] = planned.get(m, 0) + 1
                need_more -= 1
                if need_more == 0:
                    break
        spend = sorted(planned.items())
    if need_more > 0:
        return [], ("突破件数不足：还差 %d 件。提交的 feed=%s 里识别到可用神器 %s、"
                    "可用材料 %s（材料必须是 m_BreakArtifact 列明的：%s）"
                    % (need_more, list(feed),
                       [int(b.get("iItemUid") or 0) for b in usable],
                       [int(x) for x in (mats or [])], allowed if need_more > 0 else []))
    ok, miss = _can_pay(extra + spend)
    if not ok:
        return [], "道具不足，缺 itemId=%s" % (miss,)
    _pay(extra + spend, ctx)
    gone = S.delete([b["iItemUid"] for b in usable[:need]])
    S.set_stage(a, nxt["stage"])
    return gone, None


def h_advance(ctx):
    """突破的独立入口（GM / 内部调用用）。

    ★ 客户端**没有**独立的突破 op —— 它就是 21853 + 非空 `vUpStageItem`
      （见 h_up_level 的长注释）。这个函数只是把「不够就逐件凑」的 GM 语义包一层，
      业务路径一律走 `h_up_level`。
    """
    uid = int(ctx.get("uid") or 0)
    a = S.by_uid(uid)
    if not a:
        return None, "advance(uid=%s 不存在)" % uid
    item_id = int(a.get("iItemId") or 0)
    st = int(a.get("iStageLvl") or 0)
    nxt = SY.next_stage_cost(item_id, st)
    if nxt is None:
        return None, "advance(%s 已到顶突破 %d)" % (_label("器", a), st)
    feed = [int(x.get("iItemUid") or 0) for x in gamedata.artifacts()
            if int(x.get("iItemUid") or 0) != uid
            and not int(x.get("iHeroId") or 0)
            and not int(x.get("bLocked") or 0)
            and int(x.get("iItemId") or 0) != item_id]
    gone, why = _advance(a, nxt, feed, ctx)
    if why:
        return None, "advance(%s 失败：%s)" % (_label("器", a), why)
    _push(ctx, update=[a], dele=gone)
    _hero_refresh_for_artifacts(ctx, [a])
    return a, "advance(%s 突破到 %d，烧掉 %d 件)" % (
        _label("器", a), int(a.get("iStageLvl") or 0), len(gone))


# ---------------------------------------------------------------- 分解
def h_decompose(ctx):
    """21859 -> 21860（vReward）。

    ★ 客户端 `_HandlerMessage_Artifact_Decompose_SC`(proto#62) 只做三件事：
      `ResetArtifactLastItemUid` + Broadcast(`Equip_Af_Decompose_Succeed`, vReward)
      + `ShowUI(ID_FORM_ARTIFACTITEMREWARD)`
      —— **一件都不从本地删**。所以服务端必须推 20151，
      否则分解完界面里神器还在，点它又报"找不到"。
    """
    uids = P.cs_decompose(ctx.get("cs") or b"")
    if not uids:
        return (P.sc_decompose([]), "Artifact_Decompose_SC(没给 uid)")
    reward = {}
    gone = []
    for u in dict.fromkeys(uids):
        a = S.by_uid(u)
        if not a:
            continue
        if int(a.get("bLocked") or 0):
            continue                                  # 锁定的不分解
        if int(a.get("iHeroId") or 0):
            continue                                  # 穿着的不分解
        num, iid = SY.decompose_yield(int(a.get("iItemId") or 0),
                                      int(a.get("iLevel") or 1))
        if not iid or num <= 0:
            continue
        reward[iid] = reward.get(iid, 0) + int(num)
        gone.append(int(u))
    if gone:
        S.delete(gone)
        for iid, n in reward.items():
            gamedata.add_item(iid, n)
        _note_cost(ctx, sorted(reward.items()))
        _push(ctx, dele=gone)
    pairs = sorted(reward.items())
    return (P.sc_decompose(pairs),
            "Artifact_Decompose_SC(分解 %d/%d 件 -> %s)"
            % (len(gone), len(uids), pairs))


# ---------------------------------------------------------------- 合成（碎片）
def h_composite(ctx):
    """21863 -> 21864（vReward）。

    客户端 `SendMessage_Artifact_Composite_CS(iFragmentItem, iCostNum)`：
      · iFragmentItem = 碎片 itemId（ArtifactFragment.m_Id，如 6057）
      · iCostNum     = **本次实际消耗的碎片数**（抽取次数 * m_Num）
     成功回调（proto#56）只广播 `Artifact_Composite(vReward)`，同样不改本地
     ⇒ 服务端推 20152（新神器）+ 20007（扣掉的碎片）。

    抓包实证：6054 单抽发 20、五连发 100；6057 单抽发 40、四连发 160、
    十连发 400、五十连发 2000。次数 = 总消耗 / m_Num；不同碎片池的批次数不同，
    服务端按配置折算并允许 1-50 件，不能只硬编码其中几档。
    整批抽取、创建成功后才扣费和登记推送，失败不得留下部分奖励。
    """
    frag, cost_num = P.cs_composite(ctx.get("cs") or b"")
    cost_num = int(cost_num or 0)
    need_each = SY.fragment_need(frag)
    if not need_each:
        return (P.sc_composite([]), "Artifact_Composite_SC(碎片 %s 不在配置里)" % frag)

    draw_count = cost_num // need_each if need_each else 0
    if cost_num <= 0 or cost_num % need_each or not 1 <= draw_count <= 50:
        return (P.sc_composite([]),
                "Artifact_Composite_SC(非法消耗数 %d，单次要求 %d，单批支持1-50件)"
                % (cost_num, need_each))
    have = int(gamedata.item_count(frag))
    if have < cost_num:
        return (P.sc_composite([]),
                "Artifact_Composite_SC(碎片不足 %d/%d)" % (have, cost_num))
    item_ids = [SY.composite_pick(frag) for _ in range(draw_count)]
    if not all(item_ids):
        return (P.sc_composite([]), "Artifact_Composite_SC(官方掉落池无可用神器)")
    made = []
    try:
        for iid in item_ids:
            made.append(S.create(iid, level=1, stage_lvl=0))
    except ValueError:
        S.delete([a["iItemUid"] for a in made])
        return (P.sc_composite([]), "Artifact_Composite_SC(没造出神器)")
    _pay([[frag, cost_num]], ctx)
    import quest_progress
    quest_progress.record('artifact_craft', draw_count, fragment_id=int(frag))
    # Keep artifact-count achievement candidates precise; the generic
    # operation hook intentionally avoids scanning unrelated achievements.
    import questengine
    questengine.mark_dirty('artifact_count')
    _push(ctx, update=made)
    return (P.sc_composite([(int(a["iItemId"]), 1, int(a["iItemUid"]) >> 32)
                            for a in made]),
            "Artifact_Composite_SC(碎片 %d -%d -> %d 件%s)"
            % (frag, cost_num, draw_count, item_ids))


# ---------------------------------------------------------------- 精炼（洗练）
def h_refine(ctx):
    """21865 -> 21866。

    CS: `uiItemUid`, `uiType`（1=普通 2=高级）, `uiCnt`（连洗几次）
    SC: `uiItemUid`, `uiType`, `vChgAttr`（这次变化的词条）, `uiCnt`

    ★ 客户端 `Panel_Equip_Artifact_Refine` 的发包点（proto#26 pc0081 附近）
      用 `Cmd_Artifact_Refine_CS{uiItemUid=data.iItemUid, uiType=…, uiCnt=…}`；
      成功回调里它会把 `vChgAttr` 应用到本地 `vRefineAttrs`（**本地会改**），
      所以这条 SC 的 `vChgAttr` **必须给全**，缺了客户端就是"洗了但没变"。
      为稳妥仍然同时推 20152（幂等：客户端 `Push_UpdateArtifactData` 是整条覆盖）。
    """
    uid, ui_type, cnt = P.cs_refine(ctx.get("cs") or b"")
    a = S.by_uid(uid)
    if not a:
        ctx['response_code'] = 1
        return (P.sc_refine(uid, ui_type, [], cnt),
                "Artifact_Refine_SC(uid=%s 不存在)" % uid)
    ui_type = int(ui_type or 1)
    if ui_type not in (1, 2):
        ctx['response_code'] = 1
        return (P.sc_refine(uid, ui_type, [], cnt),
                "Artifact_Refine_SC(uiType=%s 不支持，只有 1/2)" % ui_type)
    times = int(cnt or 0)
    if not 1 <= times <= 1000 or not SY.refine_pool(int(a.get("iItemId") or 0), ui_type):
        ctx['response_code'] = 1
        return P.sc_refine(uid, ui_type, [], cnt), 'Artifact_Refine_SC(invalid count or empty pool)'
    cost = [[int(i), int(n)] for i, n in (SY.refine_cost(int(a.get("iItemId") or 0),
                                                        ui_type) or [])]
    total = [[int(i), int(n) * times] for i, n in cost]
    # ★ [阶段508] 洗练免费（默认开）。金币(1) **不免** —— 那是全局经济，
    #   artifact_free.NEVER_FREE 会把它留在 keep 里，所以这里拿到的
    #   仍是 [[1, 25000]] 这种"只扣金币"的清单。
    total = artifact_free.cost_to_pay("refine", total, uid=uid,
                                     item_id=int(a.get("iItemId") or 0))
    if total:
        ok, miss = _can_pay(total)
        if not ok:
            ctx['response_code'] = 1
            return (P.sc_refine(uid, ui_type, [], cnt),
                    "Artifact_Refine_SC(消耗不足，缺 %s)" % (miss,))

    # Keep the best value per attribute across the existing roll and every
    # roll in this batch.  The client receives the full final list, so a low
    # random result can never overwrite an already higher refined attribute.
    best = {}
    for row in a.get("vRefineAttrs") or []:
        try:
            aid, value = int(row.get("uiAttrId")), int(row.get("uiValue"))
        except (AttributeError, TypeError, ValueError):
            continue
        best[aid] = max(best.get(aid, 0), value)
    for _ in range(times):
        rolled = SY.refine_roll(int(a.get("iItemId") or 0), ui_type)
        if not rolled:
            ctx['response_code'] = 1
            return P.sc_refine(uid, ui_type, [], cnt), 'Artifact_Refine_SC(no valid result)'
        for aid, value in rolled:
            aid, value = int(aid), int(value)
            best[aid] = max(best.get(aid, value), value)
    result = sorted(best.items())
    _pay(total, ctx)
    a["vRefineAttrs"] = [{"uiAttrId": int(i), "uiValue": int(v)} for i, v in result]
    _push(ctx, update=[a])
    _hero_refresh_for_artifacts(ctx, [a])
    return (P.sc_refine(uid, ui_type, result, cnt),
            "Artifact_Refine_SC(%s type=%d x%d -> %s)"
            % (_label("洗", a), ui_type, times, result))


# ---------------------------------------------------------------- 暗精炼
def h_dark_refine(ctx):
    """21867 -> 21868: first roll applies; later rolls await explicit selection."""
    uid = P.cs_dark_refine(ctx.get("cs") or b"")
    a = S.by_uid(uid)
    if not a:
        ctx['response_code'] = 1
        return (P.sc_empty(21868), "Artifact_DarkRefine_SC(uid=%s 不存在)" % uid)
    item_id = int(a.get("iItemId") or 0)
    if not C.dark_refine_of(item_id):
        ctx['response_code'] = 1
        return (P.sc_empty(21868),
                "Artifact_DarkRefine_SC(%s 配置 m_DarkRefine=0，不支持暗精炼)"
                % _label("器", a))
    # An already-paid pending result must never be overwritten or charged again.
    if a.get("vTmpDarkAttrs"):
        if S.repair_first_dark_refine(a):
            _hero_refresh_for_artifacts(ctx, [a])
        elif not a.get("vDarkAttrs"):
            ctx['response_code'] = 1
            return P.sc_empty(21868), 'Artifact_DarkRefine_SC(invalid first pending result; preserved)'
        _push(ctx, update=[a])
        return P.sc_empty(21868), 'Artifact_DarkRefine_SC(existing paid result; no additional cost)'
    cost = [[int(i), int(n)] for i, n in (SY.dark_refine_cost(item_id) or [])]
    cost = artifact_free.cost_to_pay("dark_refine", cost, uid=uid, item_id=item_id)
    if cost:
        ok, miss = _can_pay(cost)
        if not ok:
            ctx['response_code'] = 1
            return (P.sc_empty(21868),
                    "Artifact_DarkRefine_SC(消耗不足，缺 %s)" % (miss,))
    roll = SY.dark_roll(item_id)
    if not roll:
        ctx['response_code'] = 1
        return (P.sc_empty(21868), "Artifact_DarkRefine_SC(暗精炼池为空)")
    _pay(cost, ctx)
    result = [{"uiAttrId": int(i), "uiValue": int(v)} for i, v in roll]
    first = not a.get("vDarkAttrs")
    if first:
        # Native Form_ArtifactRefineSuccess reads vDarkAttrs on the first roll.
        a["vDarkAttrs"], a["vTmpDarkAttrs"] = result, []
        _hero_refresh_for_artifacts(ctx, [a])
    else:
        a["vTmpDarkAttrs"] = result
    _push(ctx, update=[a])
    return (P.sc_empty(21868),
            "Artifact_DarkRefine_SC(%s %s %s)"
            % (_label("暗洗", a), 'first applied' if first else 'pending selection', roll))


def h_dark_refine_choose(ctx):
    """21869 -> 21870。`bTheNewOne`：
      true  → 采纳候选：vDarkAttrs = vTmpDarkAttrs，清空候选
      false → 保留旧的：清空候选
    """
    uid, take_new = P.cs_dark_refine_choose(ctx.get("cs") or b"")
    a = S.by_uid(uid)
    if not a:
        ctx['response_code'] = 1
        return (P.sc_empty(21870), "Artifact_DarkRefineChoose_SC(uid=%s 不存在)" % uid)
    if S.repair_first_dark_refine(a):
        _push(ctx, update=[a])
        _hero_refresh_for_artifacts(ctx, [a])
        return P.sc_empty(21870), 'Artifact_DarkRefineChoose_SC(recovered first result; no additional cost)'
    tmp = a.get("vTmpDarkAttrs") or []
    if take_new and tmp:
        a["vDarkAttrs"] = [dict(x) for x in tmp]
    a["vTmpDarkAttrs"] = []
    _push(ctx, update=[a])
    if take_new and tmp:
        _hero_refresh_for_artifacts(ctx, [a])
    return (P.sc_empty(21870),
            "Artifact_DarkRefineChoose_SC(%s %s)"
            % (_label("器", a), "采纳新词条" if take_new else "保留旧词条"))


# ---------------------------------------------------------------- 推送汇总
def pushes(op, ctx):
    """把 ctx 里的 artifact_push / artifact_cost 转成 [(op, body, label)]。

    ★ `pop` 不是 `get`：ctx 是**整条连接复用**的同一个 dict
      （见 handlers.post_push 的长注释），只读不清会让每条改动被重推 N 次。
    """
    out = []
    box = (ctx.pop("artifact_push", None) if isinstance(ctx, dict) else None) or {}
    cost = (ctx.pop("artifact_cost", None) if isinstance(ctx, dict) else None) or []
    upd = box.get("update") or []
    dele = box.get("del") or []
    if upd:
        seen, lst = set(), []
        for a in upd:
            u = int(a.get("iItemUid") or 0)
            if u and u not in seen:
                seen.add(u)
                lst.append(a)
        if lst:
            out.append((20152, P.push_update(lst),
                        "Push_UpdateArtifactData(%d 件)" % len(lst)))
    if dele:
        out.append((20151, P.push_del(dele),
                    "Push_DelArtifact(%d 件)" % len(dele)))
    if cost:
        agg = {}
        for iid, n in cost:
            agg[int(iid)] = agg.get(int(iid), 0) + int(n)
        out.extend(builders.reward_pushes(sorted(agg.items())))
    # ★ [阶段509] 神器的属性也会折进英雄战力（hero_gear_attr.collect_artifact_pairs），
    #   所以穿/卸/升级/洗练之后必须重算并重推 20008 —— 否则列表里的战力不动，
    #   玩家看到的还是「神器词条没生效」。顺序同装备侧：数据包先、战力包后。
    heroes = (ctx.pop("artifact_hero_refresh", None)
              if isinstance(ctx, dict) else None) or []
    if heroes:
        try:
            import gamedata
            import hero_growth
            for hid in heroes:
                h = gamedata.hero(hid)
                if h:
                    hero_growth._refresh_power(h)
            out.extend(hero_growth.push_bodies(heroes))
        except Exception as e:                          # noqa: BLE001
            print("[artifact] 英雄战力重推失败（已隔离）: %r" % (e,))
    return out


# ---------------------------------------------------------------- 登录落地
def login_payload():
    """登录时把神器全量落地。

    为什么需要：客户端只在**打开神器面板**时发 21851（用户不点就永远不会拿），
    而英雄面板/战力计算要读 `mtArtifactData:m_vArtifacts`。
    不落地 ⇒ 进游戏看到的英雄战力不含神器、英雄身上也不显示神器图标。
    ⇒ 在 10102 (`Role_Init`) 之后由 post_push 挂一次 21852。

    返回 (op, body, label) 或 None（没神器就不发，省一个包）。
    """
    arts = list(gamedata.artifacts())
    if not arts:
        return None
    return (21852, P.sc_list(arts, capacity=S.capacity(), locked=S.locked_uids()),
            "登录落地 Artifact_GetList_SC(%d 件)" % len(arts))


# ---------------------------------------------------------------- op 表
HANDLERS = {
    21851: h_get_list,
    21853: h_up_level,
    21855: h_put_on,
    21857: h_put_off,
    21859: h_decompose,
    21861: h_lock,
    21863: h_composite,
    21865: h_refine,
    21867: h_dark_refine,
    21869: h_dark_refine_choose,
    21871: h_batch_hero_put_off,
    21873: h_batch_lock,
    21875: h_batch_unlock,
}


# ---------------------------------------------------------------- 自检
def _selftest():
    """在临时存档上跑（绝不碰真实 save.json）。

    ★ 自检的三个纪律（都是本工程踩过的坑）：
      1. **钉住自己的前提**：这里显式把存档重定向到临时目录，
         并在 `repair` 相关断言里用 `WOR_ARTIFACT_LENIENT_SUIT=0` 的默认值，
         不让断言跟着调用者的 shell 环境走（阶段496b 的假红教训）。
      2. **每个用例自己造前置**：需要特定职业的英雄、需要满级的神器，
         都自己建，不复用别的用例的产物（阶段496b 的"跳过=假绿"教训）。
      3. **断言要打在"为什么"上**：例如「推 20152」之后一定要再检查
         载荷里 `iHeroId` 的**值**，因为客户端是无条件覆盖的，
         只检查"发了一个包"挡不住坑。
    """
    import tempfile
    import state
    tmp = tempfile.mkdtemp(prefix="wor_arth_")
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

    from sdp import parse_struct as _ps, T_SBEG as SB, T_VEC, T_POS
    from sdp import w_sbeg, w_send, w_pos, w_vec

    def mk(kv):
        """按 tag 升序拼 CS（SDP 顺序解析，tag 必须升序）。参数是 dict，tag 是 int。"""
        out = b""
        for t in sorted(kv):
            v = kv[t]
            if isinstance(v, list):
                out += w_vec(t, [w_pos(0, x) for x in v])
            else:
                out += w_pos(t, v)
        return w_sbeg(0) + out + w_send(0)

    def C_(op, cs_map):
        """造一个 handler ctx（每回合新建，模拟客户端一次请求）。"""
        return {"op": op, "cs": mk(cs_map)}

    def top_of(body):
        fs, _ = _ps(body)
        return fs[0].value if fs and fs[0].typ == SB else fs

    def tag_map(fields):
        return {f.tag: f for f in fields}

    def vec_of(fields, tag):
        f = tag_map(fields).get(tag)
        if f is None or f.typ != T_VEC:
            return []
        return f.value[1]

    print("① 分发表完整性（★ 用户报的就是这里缺 13 个）")
    for op in (21851, 21853, 21855, 21857, 21859, 21861, 21863,
               21865, 21867, 21869, 21871, 21873, 21875):
        chk(op in HANDLERS, "HANDLERS 有 %d" % op)
    chk(21854 not in HANDLERS and 21856 not in HANDLERS, "没有把 SC 号错登进分发表")

    gamedata.seed_heroes()
    hero = int(gamedata.heroes()[0]["iHeroId"])

    print("② 21855 穿戴（端到端）")
    a = S.create(200090, level=1, stage_lvl=0)
    c = C_(21855, {0: int(a["iItemUid"]), 1: hero})
    body, lab = h_put_on(c)
    chk(body == b"\x70\x80", "21856 回空结构")
    chk(int(a.get("iHeroId") or 0) == hero, "★ 存档 iHeroId 落库 = %s" % a.get("iHeroId"))
    chk("穿上" in lab, "日志：%s" % lab)
    up = pushes(21855, c)
    # ★ [阶段509] 现在推两个：20152（神器数据）+ 20008（英雄战力）。
    #   神器属性已折进 iPower（hero_gear_attr / hero_growth._refresh_power），
    #   不重推 20008 = 列表战力不动 = 玩家看到的「神器词条没生效」。
    chk(len(up) == 2 and up[0][0] == 20152,
        "推了 20152 + 20008（实得 %s）" % [p[0] for p in up])
    chk(len(up) > 1 and up[1][0] == 20008, "第 2 个包是 20008（战力）")
    chk(len(vec_of(top_of(up[0][1]), 0)) == 1, "20152 带 1 条更新")
    elem = tag_map(vec_of(top_of(up[0][1]), 0)[0].value)
    chk(4 in elem and int(elem[4].value) == hero,
        "★ 推送里 iHeroId = %s（客户端无条件覆盖这个字段）" % (elem.get(4) and elem[4].value))

    print("③ 重复穿戴 = 替换（I3）")
    b2 = S.create(200091)
    c = C_(21855, {0: int(b2["iItemUid"]), 1: hero})
    h_put_on(c)
    chk(int(a.get("iHeroId") or 0) == 0, "旧的被卸下")
    chk(int(b2.get("iHeroId") or 0) == hero, "新的在位")
    items = vec_of(top_of(pushes(21855, c)[0][1]), 0)
    chk(len(items) == 2, "★ 20152 同批推 2 条（新的 + 被换下的），否则客户端还画着旧的")

    print("④ 21857 卸下（uid 在 tag1）")
    c = C_(21857, {1: int(b2["iItemUid"])})
    body, lab = h_put_off(c)
    chk(int(b2.get("iHeroId") or 0) == 0, "★ 卸下后 iHeroId=0")
    elem = tag_map(vec_of(top_of(pushes(21857, c)[0][1]), 0)[0].value)
    chk(4 in elem and int(elem[4].value) == 0,
        "★ 推送里显式 iHeroId=0（不写的话客户端 nil==0 为假，仍算穿着）")
    # 若把 uid 错写进 tag0，应该读不到 —— 证明 tag 敏感
    body, lab = h_put_off(C_(21857, {0: int(b2["iItemUid"])}))
    chk("不存在" in lab, "★ 把 uid 写在 tag0 读不到（tag 敏感）")

    print("⑤ 拒绝路径：不改档、不报错")
    other = next(int(h["iHeroId"]) for h in gamedata.heroes()
                 if SY.hero_profession(int(h["iBaseId"])) != 2)
    guard_art = S.create(200093)
    c = C_(21855, {0: int(guard_art["iItemUid"]), 1: other})
    body, lab = h_put_on(c)
    chk(int(guard_art.get("iHeroId") or 0) == 0, "职业不符：没穿上")
    chk(pushes(21855, c) == [], "职业不符：没有推送")
    chk(body == b"\x70\x80", "职业不符：仍回合法空 SC（不抛异常）")
    chk("拒绝" in lab, "日志说明原因：%s" % lab)
    body, lab = h_put_on(C_(21855, {0: 999999, 1: hero}))
    chk("不存在" in lab, "uid 不存在：%s" % lab)
    body, lab = h_put_on(C_(21855, {0: int(a["iItemUid"]), 1: 999999}))
    chk("英雄" in lab and "不存在" in lab, "英雄不存在：%s" % lab)
    body, lab = h_put_on(C_(21855, {0: int(a["iItemUid"])}))
    chk("没给 iHeroId" in lab, "缺 iHeroId：%s" % lab)

    print("⑥ 21871 批量卸下")
    S.put_on(a["iItemUid"], hero)
    c = C_(21871, {0: [int(a["iItemUid"])]})
    h_batch_hero_put_off(c)
    chk(int(a.get("iHeroId") or 0) == 0, "批量卸下生效")
    batch_off_ops = [x[0] for x in pushes(21871, c)]
    chk(batch_off_ops == [20152, 20008],
        "推了 20152 + 20008（神器数据与英雄战力同回合刷新）")

    print("⑦ 锁定（21861/21873/21875）")
    bd, lab = h_lock(C_(21861, {0: int(a["iItemUid"]), 1: 1}))
    chk(int(a.get("bLocked") or 0) == 1, "锁定落库")
    t = tag_map(top_of(bd))
    chk(0 in t and 1 in t and int(t[0].value) == int(a["iItemUid"]) and int(t[1].value) == 1,
        "★ SC 回显 uid+bLocked（客户端靠它改本地 m_vLockedArtifacts）")
    c = C_(21875, {0: [int(a["iItemUid"])]})
    h_batch_unlock(c)
    chk(int(a.get("bLocked") or 0) == 0, "批量解锁")
    bd, _ = h_batch_unlock(C_(21875, {0: [int(a["iItemUid"])]}))
    chk(len(vec_of(top_of(bd), 0)) == 1, "21876 回显 vItemUid")
    c = C_(21873, {0: [int(a["iItemUid"])]})
    h_batch_lock(c)
    chk(int(a.get("bLocked") or 0) == 1, "批量上锁")
    h_batch_unlock(C_(21875, {0: [int(a["iItemUid"])]}))

    print("⑧ 21853 强化 —— 显式开启旧免费实验（默认仍是官方收费）")
    # 免费模式只保留为隔离的兼容用例；正常启动固定 WOR_FREE_ARTIFACT=0。
    _env_save = os.environ.get("WOR_FREE_ARTIFACT")
    _env_save2 = os.environ.pop("WOR_FREE_ARTIFACT_UPLEVEL", None)
    os.environ["WOR_FREE_ARTIFACT"] = "1"
    import artifact_free
    artifact_free.reset_log()
    gamedata.add_item(18, -int(gamedata.item_count(18)))    # 先清空，证明不靠存量
    chk(int(gamedata.item_count(18)) == 0, "背包里 0 个突破石")
    tgt = S.create(200090, level=1, stage_lvl=0)
    c = C_(21853, {0: int(tgt["iItemUid"]), 1: []})
    body, lab = h_up_level(c)
    chk(int(tgt.get("iLevel") or 1) == 2, "★ 一颗材料都没有也能升到 2 级（实际 %s）"
        % tgt.get("iLevel"))
    chk(int(gamedata.item_count(18)) == 0, "★ 也没扣成负数")
    chk("免费" in lab, "日志说明免费：%s" % lab)
    ops = sorted(x[0] for x in pushes(21853, c))
    chk(20152 in ops, "推了 20152（界面刷新）")
    chk(20007 not in ops, "★ 没有 20007（本来就没扣东西，推一个 0 是白流量）")

    print("⑧b 满级前 375 个材料也免费（组 1005 最贵的一级）")
    big = S.create(200111) if C.artifact(200111) else S.create(200090)
    top_lv = SY.max_level(int(big["iItemId"]), 0)
    S.set_level(big, top_lv - 1)
    before = int(gamedata.item_count(18))
    body, lab = h_up_level(C_(21853, {0: int(big["iItemUid"]), 1: []}))
    chk(int(big.get("iLevel") or 1) == top_lv,
        "★ %d 级 -> %d 级（满级）" % (top_lv - 1, top_lv))
    chk(int(gamedata.item_count(18)) == before, "材料数量没变（%d）" % before)

    print("⑨ 关掉开关 -> 回到收费形态（同一条网的另一半）")
    os.environ["WOR_FREE_ARTIFACT"] = "0"
    try:
        gamedata.add_item(18, 100)
        tgt2 = S.create(200090, level=1, stage_lvl=0)
        c = C_(21853, {0: int(tgt2["iItemUid"]), 1: []})
        body, lab = h_up_level(c)
        chk(int(tgt2.get("iLevel") or 1) == 2, "收费形态也能升（有料）")
        chk(int(gamedata.item_count(18)) == 96, "★ 扣了 4 个突破石，剩 %s"
            % gamedata.item_count(18))
        ops = sorted(x[0] for x in pushes(21853, c))
        chk(20055 in ops, "★ 也推了 20055 Push_SetSpecialItem（扣掉 18 号材料）")

        print("⑨b 收费形态下没料 -> 不改档")
        gamedata.add_item(18, -int(gamedata.item_count(18)))
        tgt3 = S.create(200090, level=1, stage_lvl=0)
        c = C_(21853, {0: int(tgt3["iItemUid"]), 1: []})
        body, lab = h_up_level(c)
        chk(int(tgt3.get("iLevel") or 1) == 1, "没升级")
        chk(pushes(21853, c) == [], "没有推送")
        chk("道具不足" in lab, "日志：%s" % lab)
    finally:
        os.environ.pop("WOR_FREE_ARTIFACT", None)
        if _env_save is not None:
            os.environ["WOR_FREE_ARTIFACT"] = _env_save
        if _env_save2 is not None:
            os.environ["WOR_FREE_ARTIFACT_UPLEVEL"] = _env_save2
        artifact_free.reset_log()
    gamedata.add_item(18, 100)

    print("⑨b 21853 突破（vUpStageItem 非空 = 烧神器）")
    bt = S.create(200090, level=10, stage_lvl=0)   # 0 档上限 10 -> 满级
    chk(SY.max_level(200090, 0) == 10 and int(bt["iLevel"]) == 10, "先造一件满级神器")
    f1 = S.create(200101)
    # Compatibility with old itemId input; the live client's packed-UID path
    # is covered by selfcheck/verify_artifact_breakthrough.py.
    c = C_(21853, {0: int(bt["iItemUid"]), 1: [int(f1["iItemId"])]})
    body, lab = h_up_level(c)
    chk(int(bt.get("iStageLvl") or 0) == 1, "★ 突破到 1 档（实际 %s）" % bt.get("iStageLvl"))
    chk(SY.max_level(200090, 1) == 13, "上限从 10 变 13")
    chk(S.by_uid(f1["iItemUid"]) is None, "★ 材料神器被烧掉")
    # 突破石按当前形态判：默认免费（阶段508），关掉开关才扣
    if artifact_free.break_free():
        chk(int(gamedata.item_count(18)) == 100, "道具免费：突破石仍 100")
    else:
        chk(int(gamedata.item_count(18)) < 100, "收费形态：扣了突破石")
    ops = sorted(x[0] for x in pushes(21853, c))
    chk(20151 in ops and 20152 in ops, "同批推 20151 + 20152")
    # 未满级时不能突破
    low = S.create(200090, level=1, stage_lvl=0)
    f2 = S.create(200101)
    body, lab = h_up_level(C_(21853, {0: int(low["iItemUid"]), 1: [int(f2["iItemId"])]}))
    chk(int(low.get("iStageLvl") or 0) == 0, "未满级：突破被拒")
    chk("未满级" in lab, "日志：%s" % lab)
    chk(S.by_uid(f2["iItemUid"]) is not None, "被拒时材料一件没烧")

    print("⑨c 官方收费：400/500 必须拒绝，补足后才突破")
    bl = S.create(205401, level=13, stage_lvl=1)
    mat = S.create(205401)
    gamedata.add_item(18, -int(gamedata.item_count(18)))
    gamedata.add_item(18, 400)
    nxt = SY.next_stage_cost(205401, 1)
    chk(nxt is not None and [list(x) for x in nxt["extra"]] == [[18, 500]],
        "1 档突破要 500 个 18 号（实测）")
    c = C_(21853, {0: int(bl["iItemUid"]), 1: [int(mat["iItemId"])]})
    body, lab = h_up_level(c)
    chk(int(bl.get("iStageLvl") or 0) == 1, "★ 400/500 时不突破")
    chk(int(gamedata.item_count(18)) == 400, "★ 失败不扣材料（仍 %s）"
        % gamedata.item_count(18))
    chk(S.by_uid(mat["iItemUid"]) is not None, "★ 失败不吞同名神器")
    chk("道具不足" in lab, "日志说明缺料：%s" % lab)
    gamedata.add_item(18, 100)
    body, lab = h_up_level(c)
    chk(int(bl.get("iStageLvl") or 0) == 2, "★ 补足 500 后突破成功")
    chk(SY.max_level(205401, 2) == 16, "★ 上限 13 -> 16")
    chk(int(gamedata.item_count(18)) == 0, "★ 正常扣掉 500 个突破石")
    chk(S.by_uid(mat["iItemUid"]) is None, "★ 正常吞掉同名神器")

    print("⑨d ★ 材料型突破（复刻 2026-10-24 01:33 的假成功现场）")
    # 现场：极寒烈火 uid=26 唯一一件、+13/13（1 档满级），手上有 999 个 16102，
    # 客户端提交 vUpStageItem=[16102]（**道具 id，不是神器 uid**）。
    # 旧实现只 `by_uid(16102)` ⇒ 0 命中 ⇒ 服务端拒绝，
    # 但客户端 rspcode=0 照样播成功动画 ⇒ 用户看到的「假成功」。
    for _ in range(30):
        S.create(200090)                       # 垫高 uid，尽量贴近现场
    gamedata.add_item(18, 1000)
    gamedata.add_item(16102, 999)
    ma = S.create(205401, level=13, stage_lvl=1)
    chk(SY.max_level(205401, 1) == 13 and int(ma["iLevel"]) == 13,
        "先造一件 1 档满级（%d/13）" % ma["iLevel"])
    cs_raw = w_sbeg(0) + w_pos(0, int(ma["iItemUid"])) + w_vec(1, [w_pos(0, 16102)]) + w_send(0)
    body, lab = h_up_level({"op": 21853, "cs": cs_raw})
    chk(int(ma.get("iStageLvl") or 0) == 2,
        "★ 用材料 16102 顶件数，突破成功（stage=%s）" % ma.get("iStageLvl"))
    chk(SY.max_level(205401, 2) == 16, "★ 上限 13 -> 16")
    chk(int(gamedata.item_count(16102)) == 998, "★ 扣了 1 个 16102（剩 %s）"
        % gamedata.item_count(16102))
    # 不在 m_BreakArtifact 里的道具不能顶
    ma2 = S.create(205401, level=13, stage_lvl=1)
    cs2 = w_sbeg(0) + w_pos(0, int(ma2["iItemUid"])) + w_vec(1, [w_pos(0, 18)]) + w_send(0)
    body, lab = h_up_level({"op": 21853, "cs": cs2})
    chk(int(ma2.get("iStageLvl") or 0) == 1, "★ 18 号（不在 m_BreakArtifact 里）不能顶件数")

    print("⑩ 突破时穿着/锁定 的材料不能用")
    tgt3 = S.create(200090, level=10, stage_lvl=0)
    # ★ 两件材料必须是**不同 itemId**：`_as_artifact` 按 itemId 找候选时会
    #   优先挑未穿戴未锁的那件 —— 同款两件会造成"穿着的被排除、另一件顶上"，
    #   那是正确行为，但会让这条断言测不到"穿着中不能吃"。
    # 选两个**前面用例没造过**的 itemId，避免"同款还有一件未穿戴的顶上"
    worn = S.create(200301)
    S.put_on(worn["iItemUid"], hero)
    locked = S.create(200401)
    S.set_locked([locked["iItemUid"]], True)
    c = C_(21853, {0: int(tgt3["iItemUid"]),
                  1: [int(worn["iItemId"]), int(locked["iItemId"])]})
    body, lab = h_up_level(c)
    chk(int(tgt3.get("iStageLvl") or 0) == 0, "两件都不可用 -> 没突破")
    chk("不足" in lab, "日志：%s" % lab)
    chk(S.by_uid(worn["iItemUid"]) is not None, "穿着的那件还在")
    chk(S.by_uid(locked["iItemUid"]) is not None, "锁定的那件还在")

    print("⑪ 21859 分解（客户端本地不删，必须推 20151）")
    d1 = S.create(200090, level=1, stage_lvl=0)
    c = C_(21859, {0: [int(d1["iItemUid"])]})
    body, lab = h_decompose(c)
    chk(S.by_uid(d1["iItemUid"]) is None, "存档里删掉了")
    ops = sorted(x[0] for x in pushes(21859, c))
    chk(20151 in ops, "★ 推了 20151")
    chk(len(vec_of(top_of(body), 0)) >= 1, "SC 带 vReward")
    d2 = S.create(200090)
    S.set_locked([d2["iItemUid"]], True)
    h_decompose(C_(21859, {0: [int(d2["iItemUid"])]}))
    chk(S.by_uid(d2["iItemUid"]) is not None, "锁定的分不掉")
    d3 = S.create(200090)
    S.put_on(d3["iItemUid"], hero)
    h_decompose(C_(21859, {0: [int(d3["iItemUid"])]}))
    chk(S.by_uid(d3["iItemUid"]) is not None, "穿着中的分不掉")

    print("⑫ 21863 碎片合成")
    gamedata.add_item(6057, 100)
    c = C_(21863, {0: 6057, 1: 40})
    before = len(gamedata.artifacts())
    body, lab = h_composite(c)
    chk(len(gamedata.artifacts()) == before + 1,
        "★ iCostNum=40 只合出 1 件（%d -> %d）" % (before, len(gamedata.artifacts())))
    chk(int(gamedata.item_count(6057)) == 60,
        "★ 正常扣 40 个碎片，剩 %s" % gamedata.item_count(6057))
    ops = sorted(x[0] for x in pushes(21863, c))
    chk(20152 in ops, "推了 20152")
    chk(20007 in ops, "★ 也推了 20007（扣掉的碎片）")
    chk(len(vec_of(top_of(body), 0)) == 1, "单抽 SC 带 1 条奖励")

    print("⑫a 四连：160 碎片 -> 4 件")
    gamedata.add_item(6057, 160)
    before = len(gamedata.artifacts())
    balance = int(gamedata.item_count(6057))
    c = C_(21863, {0: 6057, 1: 160})
    body, lab = h_composite(c)
    chk(len(gamedata.artifacts()) == before + 4, "四连入库恰好 4 件")
    chk(int(gamedata.item_count(6057)) == balance - 160, "四连恰好扣 160")
    chk(len(vec_of(top_of(body), 0)) == 4, "四连 SC 带 4 条独立奖励")
    upd = pushes(21863, c)
    chk([p[0] for p in upd] == [20152, 20007]
        and len(vec_of(top_of(upd[0][1]), 0)) == 4, "四连同批推送 4 件实例及扣料")

    print("⑫b 十连：400 碎片 -> 10 件，不把总消耗当次数")
    gamedata.add_item(6057, 400)
    before = len(gamedata.artifacts())
    balance = int(gamedata.item_count(6057))
    c = C_(21863, {0: 6057, 1: 400})
    body, lab = h_composite(c)
    chk(len(gamedata.artifacts()) == before + 10, "十连入库恰好 10 件")
    chk(int(gamedata.item_count(6057)) == balance - 400, "十连恰好扣 400")
    chk(len(vec_of(top_of(body), 0)) == 10, "十连 SC 带 10 条奖励，重复款也不合并")
    upd = pushes(21863, c)
    chk([p[0] for p in upd] == [20152, 20007], "十连先推神器再推扣料")
    chk(len(vec_of(top_of(upd[0][1]), 0)) == 10, "20152 同批带 10 件实例")
    uids = [int(a["iItemUid"]) for a in gamedata.artifacts()[before:]]
    chk(len(set(uids)) == 10, "10 件神器 UID 各不相同")
    reward_rows = vec_of(top_of(body), 0)
    for row, artifact in zip(reward_rows, gamedata.artifacts()[before:]):
        tags = tag_map(row.value)
        reward_id, param = int(tags[0].value), int(tags[2].value)
        reconstructed = param * (1 << 32) + reward_id
        chk(reconstructed == int(artifact["iItemUid"]) and S.by_uid(reconstructed) is artifact,
            "奖励 iParam 重建 UID=%d，与真实实例匹配，不误报已售出" % reconstructed)

    print("⑫b2 五十连：2000 碎片 -> 50 件")
    gamedata.add_item(6057, 2000)
    before = len(gamedata.artifacts())
    balance = int(gamedata.item_count(6057))
    c = C_(21863, {0: 6057, 1: 2000})
    body, lab = h_composite(c)
    chk(len(gamedata.artifacts()) == before + 50, "五十连入库恰好 50 件")
    chk(int(gamedata.item_count(6057)) == balance - 2000, "五十连恰好扣 2000")
    chk(len(vec_of(top_of(body), 0)) == 50, "五十连 SC 带 50 条独立奖励")
    upd = pushes(21863, c)
    chk([p[0] for p in upd] == [20152, 20007]
        and len(vec_of(top_of(upd[0][1]), 0)) == 50, "五十连同批推送 50 件实例及扣料")
    chk(len({int(a["iItemUid"]) for a in gamedata.artifacts()[before:]}) == 50,
        "50 件神器 UID 各不相同")

    before = len(gamedata.artifacts())
    balance = int(gamedata.item_count(6057))
    for invalid in (0, 2, 39, 41, 80, 440):
        c = C_(21863, {0: 6057, 1: invalid})
        body, lab = h_composite(c)
        chk("非法消耗数" in lab and len(gamedata.artifacts()) == before
            and int(gamedata.item_count(6057)) == balance and not pushes(21863, c),
            "非法消耗 %d：不产出、不扣料、不推送" % invalid)
    for cost in (2000, 400, 40):
        gamedata.add_item(6057, -int(gamedata.item_count(6057)))
        gamedata.add_item(6057, cost - 1)
        c = C_(21863, {0: 6057, 1: cost})
        body, lab = h_composite(c)
        chk("不足" in lab and len(gamedata.artifacts()) == before
            and int(gamedata.item_count(6057)) == cost - 1 and not pushes(21863, c),
            "缺 1 碎片（%d）：不产出、不扣料、不推送" % cost)

    print("⑫c 整批失败不留部分神器、不扣料")
    gamedata.add_item(6057, 400)
    balance = int(gamedata.item_count(6057))
    original_create, original_pick = S.create, SY.composite_pick
    calls = []
    def fail_third_create(*args, **kwargs):
        calls.append(1)
        if len(calls) == 3:
            raise ValueError("injected creation failure")
        return original_create(*args, **kwargs)
    try:
        S.create = fail_third_create
        c = C_(21863, {0: 6057, 1: 400})
        body, lab = h_composite(c)
        chk("没造出" in lab and len(gamedata.artifacts()) == before
            and int(gamedata.item_count(6057)) == balance and not pushes(21863, c),
            "第 3 件创建失败：回收本次临时实例，不扣料、不推送")
        S.create = original_create
        SY.composite_pick = lambda frag: 0
        c = C_(21863, {0: 6057, 1: 400})
        body, lab = h_composite(c)
        chk("无可用" in lab and len(gamedata.artifacts()) == before
            and int(gamedata.item_count(6057)) == balance and not pushes(21863, c),
            "空掉落池：不产出、不扣料、不推送")
    finally:
        S.create, SY.composite_pick = original_create, original_pick

    print("⑬ 21865 洗练")
    # ★ 三种洗练材料各备一份：10012=普通 / 10013=高级 / 10014=暗精炼
    #   （ArtifactRefineCost 三档消耗各不相同，只备 10012 会让高级洗练"消耗不足"）
    gamedata.set_currency(coin=10 ** 7)
    for _mid in (10012, 10013, 10014):
        gamedata.add_item(_mid, 100)
    r1 = S.create(200090)
    c = C_(21865, {0: r1["iItemUid"], 1: 1, 2: 1})
    body, lab = h_refine(c)
    chk(r1.get("vRefineAttrs") and len(r1["vRefineAttrs"]) == 4, "★ 洗出 4 条词条并落档")
    t = tag_map(top_of(body))
    chk(2 in t and t[2].typ == T_VEC and t[2].value[0] == 4,
        "★ SC 的 vChgAttr 有 4 条（客户端靠它改本地）")
    coin_before = int(gamedata.currency().get("coin", 0))
    h_refine(C_(21865, {0: r1["iItemUid"], 1: 2, 2: 1}))
    chk(int(gamedata.currency().get("coin", 0)) < coin_before, "高级洗练扣了金币")
    body, lab = h_refine(C_(21865, {0: r1["iItemUid"], 1: 9, 2: 1}))
    chk("不支持" in lab, "非法 uiType 被拒：%s" % lab)

    print("⑭ 洗练消耗不足不改档")
    gamedata.set_currency(coin=0)
    r2 = S.create(200090)
    h_refine(C_(21865, {0: r2["iItemUid"], 1: 1, 2: 1}))
    chk(not r2.get("vRefineAttrs"), "没钱：vRefineAttrs 没写")
    gamedata.set_currency(coin=10 ** 7)
    for _mid in (10012, 10013, 10014):
        gamedata.add_item(_mid, 100)

    print("⑮ 21867/21869 暗精炼")
    dk = S.create(200090)
    c = C_(21867, {0: dk["iItemUid"]})
    body, lab = h_dark_refine(c)
    chk(dk.get("vDarkAttrs") and not dk.get("vTmpDarkAttrs"),
        "First dark refine applies immediately")
    h_dark_refine(C_(21867, {0: dk["iItemUid"]}))
    chk(dk.get("vTmpDarkAttrs") and len(dk["vTmpDarkAttrs"]) == 1,
        "Subsequent dark refine creates one candidate")
    h_dark_refine_choose(C_(21869, {0: dk["iItemUid"], 1: 1}))
    chk(dk.get("vDarkAttrs") and len(dk["vDarkAttrs"]) == 1, "采纳后进 vDarkAttrs")
    chk(dk.get("vTmpDarkAttrs") == [], "候选清空")
    r3 = S.create(200090)
    h_dark_refine(C_(21867, {0: r3["iItemUid"]}))
    original_dark = [dict(x) for x in r3["vDarkAttrs"]]
    h_dark_refine(C_(21867, {0: r3["iItemUid"]}))
    h_dark_refine_choose(C_(21869, {0: r3["iItemUid"], 1: 0}))
    chk(r3.get("vDarkAttrs") == original_dark and not r3.get("vTmpDarkAttrs"),
        "Rejecting replacement preserves the original dark attribute")

    print("⑯ 21851 列表带锁定列表")
    S.set_locked([r1["iItemUid"]], True)
    body, lab = h_get_list({"op": 21851, "cs": b""})
    t = tag_map(top_of(body))
    chk(0 in t and t[0].typ == T_VEC, "vArtifacts 在")
    lk = [int(x.value) for x in vec_of(top_of(body), 2) if x.typ == T_POS]
    chk(int(r1["iItemUid"]) in lk, "★ vLockedArtifactIds 含锁定的 uid %s" % lk)
    chk(3 in t, "uiCapacity 在")
    chk(len(vec_of(top_of(body), 0)) == len(gamedata.artifacts()),
        "条数 = 存档神器数")

    print("⑰ 登录落地")
    lp = login_payload()
    chk(lp is not None and lp[0] == 21852, "login_payload 给 21852")
    n = len(vec_of(top_of(lp[1]), 0))
    chk(n == len(gamedata.artifacts()), "条数 = 存档神器数 %d" % n)

    print("⑱ ctx 消费只发一次（跨回合不重复）")
    c = C_(21855, {0: int(a["iItemUid"]), 1: hero})
    S.put_off(a["iItemUid"])
    h_put_on(c)
    first = pushes(21855, c)
    second = pushes(21855, c)
    chk(len(first) >= 1, "第一回合有推送")
    chk(second == [], "★ 第二回合为空（pop 清账）")

    print("⑲ 与装备层不串键")
    c = C_(21855, {0: int(a["iItemUid"]), 1: hero})
    S.put_off(a["iItemUid"])
    h_put_on(c)
    pushes(21855, c)
    chk("equip_push" not in c, "★ 没有污染 equip_push")
    chk("artifact_push" not in c, "artifact_push 已被 pop")

    print("⑳ 空 ctx 不炸（dispatch 可能给 {} ）")
    ok = True
    for op, fn in HANDLERS.items():
        try:
            fn({"op": op, "cs": b""})
        except Exception as e:                         # noqa: BLE001
            ok = False
            chk(False, "%d 空 CS 抛异常: %r" % (op, e))
    chk(ok, "★ 14 个 handler 收到空 cs 全部安全返回")

    print()
    if fails:
        print("自检失败 %d 项：%s" % (len(fails), fails))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(_selftest())
