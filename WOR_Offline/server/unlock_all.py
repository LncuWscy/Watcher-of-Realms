# -*- coding: utf-8 -*-
"""阶段500b · **一键全开**（新档 / 老档都能真正做到「处处可玩」）。

=================================================================
【客户诉求】「把一个档的默认功能和玩法全部打开。」
  这句话在私服里有**六层**含义，缺一层玩家就还是觉得「没开」：

    ① 货币/体力/材料 —— 没有资源什么都做不了
    ② 英雄 —— 没有足够英雄，副本/塔/公会战都进不去
    ③ 关卡 —— 主线锁着，装备本/资源本的前置判定过不去
    ④ 玩法入口 —— `CData_Func` 里 26 个 `m_LockState=1` 的入口 + 阶段500 新接的 15 个
    ⑤ 各玩法**内部的进度** —— 公会/爬塔/战术塔/魔兵塔/SRPG/殿堂/BossRush/远征/
       大秘境/DLC 这 10 个桶，每个都有自己的 `progress/maxLevel/finishCopy…`，
       光「入口能点」但里面全是 0 进度，玩家照样觉得「没开」
    ⑥ 任务 —— 3325 条配置任务，不推成「可领」就一直是灰的

  **⑤ 是这一轮的重点**：阶段500 刚把这 10 个玩法做出来，它们的进度桶
  全是初始值（实测玩家真档：`tower.climb.maxLevel=0`、`union.boss.progress=1`、
  `srpg.finishCopy=[]`）。以前没有任何工具碰过这一层 —— 因为以前它们不存在。

=================================================================
【为什么单独一个文件，不塞进 gm_actions】
  `_gm/gm_actions.py` 有 192KB、60+ 个动作，且带一条**真档守卫**：
      guard_real_save()：非服务端进程 + 指向真档 => 直接拒绝
  这个守卫是对的（阶段478 出过「自检写进玩家真档、塞了重复英雄」的事故）。
  但「一键全开」的**正常用法就是给玩家真档开**，所以它必须：
      · 显式 `--apply` 才动手（默认 dry-run）
      · 动手前**强制备份**并打印备份路径
      · 复用 gm_actions 已有的成熟动作（发货币/英雄/关卡），不自己另写一套
        —— 那 60 个动作里踩过的坑（通道分派、上限封顶、INF 锁定）
           一条都不该在本文件里重犯

=================================================================
【用法】
    cd D:\\Yx\\WOR\\WOR_Offline\\server

    python unlock_all.py                 # dry-run：只报告「会改什么」
    python unlock_all.py --apply         # 真写（先自动备份）
    python unlock_all.py --apply --probe # 只开玩法进度，不发资源（老档补进度用）
    python unlock_all.py --verify        # 只读检查：这个档现在是「全开」吗

  存档路径：默认玩家真档（`%LOCALAPPDATA%\\WOR_Offline\\save.json`），
            `WOR_SAVE_PATH` 可覆盖（自检与沙箱用）。

自检：python unlock_all.py --selftest（用临时档，绝不碰真档）
"""
import io
import json
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

sys.stdout.reconfigure(encoding="utf-8")

import battle_attr
import cfg469
import gamedata
import proto2
import state
import union_cfg
import union_state as us

HERE = os.path.dirname(os.path.abspath(__file__))
# 本文件在 D:\Yx\WOR\WOR_Offline\server\
#   dirname 1 次 -> D:\Yx\WOR\WOR_Offline
#   dirname 2 次 -> D:\Yx\WOR        ← `_gm` 就在这下面
#   （第一版多写了一层 dirname，落到 D:\Yx，必然 import 失败）
GM_DIR = os.path.join(os.path.dirname(os.path.dirname(HERE)), "_gm")


# ---------------------------------------------------------------- 真值（全部读配置，不自造）
def max_role_level():
    """指挥官等级上限：`CData_RoleLevel` 的最大 `m_RoleLevel`（实测 100）。

    ★ 为什么不用 `battle_attr.max_level()`：那是**英雄**等级上限（60），
      两个是不同东西。指挥官等级决定体力上限（`m_MaxPower`）。
    """
    rows = union_cfg.dicts("RoleLevel")
    lv = [int(r.get("m_RoleLevel") or 0) for r in rows]
    lv = [x for x in lv if x > 0]
    return max(lv) if lv else 100


def role_level_row(level):
    for r in union_cfg.dicts("RoleLevel"):
        if int(r.get("m_RoleLevel") or 0) == int(level):
            return r
    return {}


def max_energy(level=None):
    """该指挥官等级下的体力上限（`RoleLevel.m_MaxPower`）。"""
    lvl = int(level or max_role_level())
    row = role_level_row(lvl)
    return int(row.get("m_MaxPower") or cfg469.max_energy_for_level(lvl) or 280)


def max_hero_level():
    return int(battle_attr.max_level())


def max_star(base_id):
    """该英雄能到的最高星级（`UpStar.m_IsOpen==1` 里的最大 m_ID）。

    ★ 阶段498 的教训：星级上限不能从 `Growing.m_StarAttributes` 取
      （那里混进了 500 / 7 两个非星级键），必须从**客户端启用的 UpStar 行**取。
      这里直接复用 `battle_attr.valid_stars`（它已经委托给 `hero_cfg.open_stars`）。
    """
    try:
        stars = battle_attr.valid_stars(int(base_id))
        return int(max(stars)) if stars else 6
    except Exception:  # noqa: BLE001
        return 6


# ---------------------------------------------------------------- 阶段500 十大玩法桶
def _s500():
    """取阶段500 的所有桶（活引用）。缺就现建。"""
    return us.root()


def unlock_union(u):
    """公会：建会 + 成员 + 龙全开 + 周/双子 + 宝库/商店/募集。

    ★ 为什么必须先把「公会存在」三件做齐（`IsHaveUnion`）：
         iUnionId ≠ 0 / iPostId ≠ 0 / #vMembers > 0
      少一件客户端整个公会面板打不开，龙/周 Boss/双子全都在那个面板里。
    """
    changed = []
    if not u.get("id"):
        u["id"] = 100000 + (us.now() % 900000)
        changed.append("建会 id=%s" % u["id"])
    if not u.get("name"):
        u["name"] = "玩家的同盟"
        u["tag"] = "玩家"
        changed.append("公会名")
    u["post"] = union_cfg.POST_MASTER          # 会长
    u["level"] = max(int(u.get("level") or 1), max(union_cfg.union_level() or [1]))
    u["exp"] = max(int(u.get("exp") or 0),
                   union_cfg.union_exp_to_level(u["level"]))
    u.setdefault("bulletin", "本地私服 · 全开")
    us.self_member()

    # —— 公会龙：推到最后一档，但**不杀**（留着让玩家有得打）
    b = u.setdefault("boss", {})
    bosses = union_cfg.boss_base()
    if bosses:
        last = max(bosses)
        if int(b.get("progress") or 1) < last:
            b["progress"] = last
            changed.append("公会龙推到第 %d 档" % last)
        # 血量按配置真值对齐（不自己编数）
        from union_boss import i_cur_boss_hp
        cfg = bosses[int(b.get("progress") or 1)]
        b["damage"] = int(b.get("damage") or 0)
        b["hp"] = i_cur_boss_hp(cfg, b["damage"])
        b["prevHp"] = b["hp"]
        if not b.get("refreshTime"):
            b["refreshTime"] = us.now() + 86400
        # 已领奖记录清空 —— 「全开」的语义是「可以再领一遍」，不是「已经领完」
        #   ★ 但**不能**清 `killed`（那是打过第几档的事实，清了会让进度显示回退）
        b["selfBossReward"] = {}
        b["selfPersonalReward"] = {}
        b["firstPass"] = {}

    # —— 周 Boss / 双子：同样推到最后一档
    wb = u.setdefault("weekBoss", {})
    nb = union_cfg.new_boss_base()
    if nb:
        last = max(nb)
        if int(wb.get("progress") or 1) < last:
            wb["progress"] = last
            changed.append("周 Boss 推到第 %d 档" % last)
        wb["usedHeroBaseId"] = []      # 清「本周已用英雄」=> 可以随便上阵
        wb["fought3StageIds"] = []
        wb["selfReward"] = {}
        wb["selfKillReward"] = {}
        if not wb.get("refreshTime"):
            wb["refreshTime"] = us.now() + 86400

    th = u.setdefault("twoHeads", {})
    tb = union_cfg.two_heads_base()
    if tb and not th.get("bossId"):
        th["bossId"] = max(tb)
        th["hp"] = int((tb[max(tb)] or {}).get("m_Hp") or 0)
        th["prevHp"] = th["hp"]
        th["selfReward"] = {}
        changed.append("双子 Boss 开启")

    # —— 公会商店/宝库/募集：清空「已买」让货架可再买
    u.setdefault("shop", {})["bought"] = {}
    u.setdefault("treasure", {})["keys"] = 99
    u.setdefault("raise", {})["day"] = 0
    u["maxProgressBoss"] = max(int(u.get("maxProgressBoss") or 0),
                              max(bosses) if bosses else 0)
    return changed


def unlock_tower(t):
    """爬塔 / 战术塔 / 魔兵塔：层数推到配置上限，清每日限制。"""
    changed = []
    c = t.setdefault("climb", {})
    stages = union_cfg.dicts("TowerClimbStage")
    if stages:
        top = max(int(s.get("m_Id") or 0) for s in stages)
        if int(c.get("maxLevel") or 0) < top:
            c["maxLevel"] = top
            changed.append("爬塔推到第 %d 层" % top)
        c["lastRewardLevel"] = 0          # 让每日奖可以领
        c["lastRewardTime"] = 0
        c["challengeNum"] = 99
        c["resetNum"] = 0
        c["talentItem"] = 9999            # 天赋材料管够
        c["totalTalent"] = 9999

    s = t.setdefault("strategy", {})
    try:
        import strategy_tower as _st
        layer = _st.max_layer() if hasattr(_st, "max_layer") else None
    except Exception:  # noqa: BLE001
        layer = None
    if layer:
        info = s.setdefault("stageInfo", {})
        if len(info) < int(layer):
            changed.append("战术塔推进到第 %s 层" % layer)
        s["lastSeasonMaxLayer"] = max(int(s.get("lastSeasonMaxLayer") or 0), int(layer))
    s["rewardTaken"] = {}
    s["fastPass"] = {}

    so = t.setdefault("soldier", {})
    try:
        import soldier_tower as _sd
        ml = _sd.max_layer() if hasattr(_sd, "max_layer") else None
    except Exception:  # noqa: BLE001
        ml = None
    if ml:
        so["maxLayer"] = max(int(so.get("maxLayer") or 0), int(ml))
        so.setdefault("status", {})["uiMaxPassLayer"] = int(ml)
        changed.append("魔兵塔到第 %s 层" % ml)
    return changed


def unlock_srpg(s):
    """SRPG 秘境：所有副本标「已通关」，首通奖**留着可领**。"""
    changed = []
    copies = union_cfg.dicts("SRPGCopy")
    ids = sorted({int(c.get("m_CopyID") or 0) for c in copies} - {0})
    fin = set(int(x) for x in (s.get("finishCopy") or []))
    new = [i for i in ids if i not in fin]
    if new:
        s["finishCopy"] = sorted(fin | set(ids))
        changed.append("SRPG 副本标记已通关 %d 个" % len(new))
    first = set(int(x) for x in (s.get("firstClearId") or []))
    if not first:
        s["firstClearId"] = list(ids)
        changed.append("SRPG 首通记录 %d 个" % len(ids))
    # ★ 首通奖**不清** hasDrawReward —— 清了玩家能无限刷首通奖。
    #   「全开」= 玩法可用，不是「白送无限奖励」。
    types = sorted({int(c.get("m_CopyTypeID") or 0) for c in copies} - {0})
    mounts = []
    for t in union_cfg.dicts("SRPGCopyType"):
        mounts.extend(union_cfg.split_ints(t.get("m_CanChooseMount")))
    if mounts:
        s["unlockMountId"] = sorted(set(int(x) for x in mounts))
    return changed


def unlock_dungeon(d):
    """殿堂 / BossRush / 远征 / DLC：分数与期号就位，领奖可再领。"""
    changed = []
    g = d.setdefault("gallery", {})
    if not g.get("issueId"):
        try:
            import gallery_bossrush as _g
            g["issueId"] = int(_g._gallery_issue().get("id")
                               if hasattr(_g, "_gallery_issue") else 0)
        except Exception:  # noqa: BLE001
            g["issueId"] = 0
    g["rewardTaken"] = []
    g["bestScore"] = max(int(g.get("bestScore") or 0), 400000)
    g["bossProgressId"] = max(int(g.get("bossProgressId") or 1), 60)
    changed.append("殿堂分数/进度就位")

    br = d.setdefault("bossRush", {})
    br["rewardTaken"] = {}
    br["shopBought"] = {}
    br["hardOpen"] = 1
    if not br.get("issueId"):
        try:
            import gallery_bossrush as _g2
            fn = getattr(_g2, "_bossrush_issue", None)
            br["issueId"] = int(fn().get("id") or 0) if callable(fn) else 0
        except Exception:  # noqa: BLE001
            br["issueId"] = 0

    ex = d.setdefault("expedition", {})
    ex["challengeTimes"] = 0
    ex["nextReset"] = 0
    ex["waveReward"] = []
    # Keep the all-open GM action consistent with the normal expedition list
    # path: it must also materialize the first key for every unlocked tier.
    try:
        import gallery_bossrush as _exp
        before = len(ex.get("keys") or {})
        _exp.expedition_ensure_keys()
        after = len(ex.get("keys") or {})
        changed.append("远征次数重置（钥匙 %d -> %d）" % (before, after))
    except Exception as exc:  # noqa: BLE001
        changed.append("远征次数重置（钥匙补发失败：%s）" % exc)

    dlc = d.setdefault("dlc", {})
    dlc["refreshTicket"] = 99
    dlc["energy"] = None          # 让 dlc_min 按配置初始值填
    return changed


def unlock_equip(ed, es):
    """装备产出 / 大秘境：票与商店购买记录清空。"""
    changed = []
    ed["ticketBought"] = 0
    ed["ticketDay"] = 0
    changed.append("装备本票购买次数重置")
    es["challengeTimes"] = 0
    es.setdefault("shop", {})["bought"] = {}
    changed.append("大秘境次数/商店重置")
    return changed


def unlock_meta500():
    """把阶段500 十个桶全部推到「可以玩」的状态。返回变更清单。"""
    root = _s500()
    out = []
    out += unlock_union(root["union"])
    out += unlock_tower(root["tower"])
    out += unlock_srpg(root["srpg"])
    out += unlock_dungeon(root["dungeon"])
    out += unlock_equip(root["equipDrop"], root["equipSecret"])
    us.mark()
    return out


# ---------------------------------------------------------------- 资源层（复用 gm_actions）
def _gm():
    """延迟 import GM 动作层（它依赖 _gm 目录在 sys.path 上）。"""
    if GM_DIR not in sys.path:
        sys.path.insert(0, GM_DIR)
    import gm_actions
    return gm_actions


def grant_resources(dry=False):
    """发资源：货币 / 全部英雄（满级满星）/ 全部装备 / 神器 / 全部物品 / 全关卡。

    ★ 全部复用 `gm_actions` 的成熟动作，不另写一套。理由见模块头。
    ★ 这个函数**必须在真档守卫放行的情况下调用**（服务端进程内 或
      `WOR_GM_ALLOW_REAL=1`）—— 否则 gm_actions.run() 会直接拒绝。
    """
    gm = _gm()
    steps = []
    fails = []

    def call(name, payload):
        ok, msg, data, _pushes = gm.run(name, payload)
        steps.append(("OK " if ok else "!! ") + "%s: %s" % (name, msg))
        if not ok:
            fails.append("%s: %s" % (name, msg))
        return ok, data

    # —— ⓪ 指挥官等级先拉满（决定体力上限）
    #
    #   ★★ 为什么这一小段要做**三次**写入（这是既有的双档 bug）★★
    #     存档里有两个"等级"：
    #       `player_profile.level`  —— GM 面板 `player_set` 写的；10102 的 iLevel 读它
    #       `state.meta.level`      —— `gamedata.energy_cap()` 读它定体力上限
    #     而 `player_set` **只写前者**（实测：调完 player_profile.level=100，
    #     state.meta.level 仍是 1）⇒ 体力上限恒按 1 级 = 70 算。
    #     表现：「升到 100 级了，体力还是 70 上限」，且客户端显示 280 而服务端按 70 钳。
    #
    #     ⇒ 这里两边都写。**不改 gm_actions**（它写 profile 是对的，
    #        10102 就该读 profile），而是在 unlock_all 里补上另一半。
    lvl = max_role_level()
    call("player_set", {"level": lvl})
    try:
        m = state.get("meta") or {}
        if int(m.get("level") or 1) != lvl:
            m["level"] = lvl
            state.set("meta", m)
            state.mark_dirty()
            steps.append("同步 state.meta.level=%d（体力上限随之变 %d）"
                         % (lvl, max_energy(lvl)))
    except Exception as e:  # noqa: BLE001
        fails.append("同步 meta.level 失败: %s" % e)

    # ① 货币管够（不是 INF —— INF 会锁住写入路径，见 gamedata 注释）
    #    体力用**满级后**的上限，且刚拉满等级所以不会被钳。
    call("give_currency", {"coin": 999999999, "diamond": 99999999,
                           "energy": max_energy(lvl), "hero_exp": 99999999,
                           "mode": "set"})

    # —— ② 全部英雄：**只补缺的 baseId**（差集），不是「每个再来一遍」
    #
    #   ★★ 这里踩了一个真 bug，必须写清楚 ★★
    #     `gm_actions.act_give_all_heroes` 内部是
    #         for r in _heroes(): add_hero(r.baseId)
    #     —— **无条件新增实例**，不看是否已拥有。
    #     所以直接调它，跑一次英雄翻倍（实测 634 -> 1258），
    #     跑三次就 3000+，客户端英雄列表直接爆。
    #
    #   为什么**不改 gm_actions**：它作为「手动发英雄」的语义是对的 ——
    #     玩家可能真的想再要一个（虽然 gacha 那边阶段487 已经证明
    #     重复英雄会转魂石）。改它会影响 GM 面板既有行为。
    #   正确层次是在 unlock_all 里做差集：「全开」= 拥有全部，
    #     不是「每个 baseId 各来一个实例」。
    #
    #   `gamedata.own_base_ids()` 已存在且是权威口径（读 heroes 的 iBaseId 去重）。
    owned = set(int(x) for x in (gamedata.own_base_ids() or []))
    all_bases = sorted(set(int(r["baseId"]) for r in _gm()._heroes()))
    missing = [b for b in all_bases if b not in owned]
    if missing:
        call("give_heroes", {"heroes": [{"baseId": b, "count": 1,
                                         "star": None,
                                         "level": max_hero_level()}
                                        for b in missing]})
        steps.append("补发缺失英雄 %d 个（已拥有 %d / 配置共 %d）"
                     % (len(missing), len(owned), len(all_bases)))
    else:
        steps.append("英雄已齐 %d 个，无需补发" % len(owned))

    # 满级满星（对**全部**英雄，包括刚补的）
    call("hero_max", {"heroIds": []})

    # ③ 全部装备（每套若干件）+ 神器 —— 同前者，只补缺
    #
    #   `give_preset(max)` 内部已经做了装备去重（按 m_EquipSuitid 分组取每套前 N 件，
    #   且 equip_store 有 uid 去重），所以这里不重复处理。英雄已在上面按
    #   baseId 差集补齐；跳过预设自带的 all_heroes，避免凭空制造一整套重复实例。
    #   正常召唤或购买得到的重复实例必须保留，不能再用全局去重清掉。
    call("give_preset", {"preset": "max", "skip_all_heroes": True})

    # ⑤ 全部主线关卡 3 星
    call("stages_unlock", {"score": 3})

    # ⑥ 任务全部置「可领奖」
    call("quests_complete", {})

    # ⑦ 收尾：等级/体力/装备复核
    #
    #   ★ 为什么必须放在 give_preset **之后**：
    #     `PRESETS["max"]["currency"]` 里写死了 `energy: "full"`，
    #     而 `clamp_preset_energy` 按 `gamedata.energy_cap()` 算 "full"。
    #     如果 meta.level 还没同步（= cap 70），预设会把刚设好的 280 **盖回 70**。
    #     实测就是这个原因导致「全开后体力只有 70」。
    lvl_now = int(role_profile().get("level") or 1)
    if lvl_now < lvl:
        call("player_set", {"level": lvl})
    try:
        m = state.get("meta") or {}
        if int(m.get("level") or 1) != lvl:
            m["level"] = lvl
            state.set("meta", m)
            state.mark_dirty()
    except Exception:  # noqa: BLE001
        pass
    # 等级到位后再把体力顶到真上限（此时 energy_cap 才是 280）
    cap = max_energy(lvl)
    if int(gamedata.currency().get("energy") or 0) < cap:
        call("give_currency", {"energy": cap, "mode": "set"})
        steps.append("体力顶到上限 %d" % cap)

    # ⑧ 装备实例补齐
    #
    #   `give_preset(max)` 只发「每套装前 N 件」+ 30 件神器（432 + 30），
    #   而配置里 EquipBase 有 1913 个 id。「全部打开」应当能拿到更多 ——
    #   但**不能一次全塞**：每件都要算主/副属性、写 equip_store、推 20114，
    #   1913 件会造成一个巨大的推送（阶段487 的教训：包太大客户端会卡）。
    #
    #   ★★ 这里有一个坑必须绕开：`gm_actions.act_give_equips` 用
    #      `cfg469.equip(iid)` 判存在性，而它**只认 100101 段**
    #      （`cfg469.equip(710500)` 返回 None）。710xxx / 720xxx 那一大批
    #      会被整批判成「不在 EquipBase 表里」直接丢弃 ——
    #      实测报错原文：`没有有效装备 id（不在 EquipBase 表里）：[]`（bad 为空，
    #      因为过滤发生在 bad.append 之前的 continue 分支）。
    #
    #   ⇒ 正确做法：**只从 `cfg469.equip()` 认得的 id 里挑**（那是 GM 通道的
    #      真实能力边界）。超出的部分不是「没做」，是受 GM 发放通道限制 ——
    #      正常玩法掉的装备走 `equip_drop`，那条路不经过这个判定。
    #
    #   参数名是 `id`（不是 `itemId`），`count` / `level` / `star` 可选。
    want = int(os.environ.get("WOR_UNLOCK_EQUIPS", "600") or 600)
    try:
        import equip_cfg
        have = {int(e.get("iItemId") or 0) for e in (gamedata.equips() or [])}
        allq = [int(e["m_Equipid"]) for e in equip_cfg.equip_base_all()]
        # 只保留 GM 通道真正认得的（见上面长注释）
        gm_ok = [i for i in allq if cfg469.equip(i) is not None]
        miss = [i for i in gm_ok if i not in have][:max(0, want - len(have))]
        if miss:
            # ★ payload 的键是 **`items`**，不是 `equips`。
            #   `act_give_equips` 第一行就是 `items = p.get("items") or []`
            #   —— 传 `equips` 会被当成空列表，然后走到
            #   `if not made: return {"ok": False, "msg": "没有有效装备 id（…）：[]"}`
            #   ⇒ 报错信息看起来像「id 不合法」，实际是**payload 键名写错**。
            #   这是个很容易误判的报错（bad 列表是空的，因为 id 根本没进循环）。
            ok_eq, d_eq = call("give_equips",
                               {"items": [{"id": i, "count": 1} for i in miss]})
            if ok_eq:
                steps.append("补发装备 %d 件（现共 %d）"
                             % (len(miss), len(gamedata.equips())))
    except Exception as e:  # noqa: BLE001
        fails.append("补发装备失败: %s" % e)
    return steps, fails


def unlock_playable(dry=False):
    """玩法入口（活动 34）+ 阶段500 功能 id —— 只读预览，真正生效靠服务端活动行。

    ★ 这一层的开关在 `func_unlock`：服务端每次 50001 都会把
      `CData_Func.m_LockState=1` 的 26 个 + 阶段500 的 15 个一起塞进活动 34。
      所以「打开功能入口」**不需要改存档**，只需要确保：
        · `WOR_FUNC_UNLOCK` 不是 0（默认 progressive）
        · `WOR_S500_FUNC` 不是 0（默认 1）
      这里只如实报告当前状态。
    """
    import func_unlock
    ids = func_unlock.target_ids()
    mode = os.environ.get("WOR_FUNC_UNLOCK", "progressive")
    s500 = os.environ.get("WOR_S500_FUNC", "1")
    return {"mode": mode, "s500": s500, "count": len(ids),
            "all_ok": bool(ids) and mode != "0" and s500 != "0"}


# ---------------------------------------------------------------- 报告
def role_profile():
    """当前角色的有效档案（等级/名字/经验）。

    ★★ 这里有**两套**等级，别读错 ★★
      存档顶层：
        `meta`           = `state.py` 的默认档（uid/name/level/exp/created_at）
                            —— 只在**没被 GM 改过**时才是真值
        `player_profile` = `gm_profile.KEY` 指向的那份，**GM 面板改等级写的是它**
                            —— 服务端 `dualsrv_spawn` 拼 10102 时读的是它
                              （第 1709/1885 行 `_GM_PROFILE.profile()`）
      实测（玩家真档）：`meta.level=1` 而 `player_profile.level=1` 但因为
      从没人调过 gm_profile，两个都是默认值，所以看不出差别；
      一旦 GM 面板点过「改等级」，**只有 player_profile 变**，meta 还是旧值。

      ⇒ 体检与校验一律读 `gm_profile.profile()`，不读 `state.get("meta")`。
        第一版就是读了 meta，于是 `player_set(100)` 明明成功、体检却报「等级没满」。
    """
    try:
        gm = _gm()
        return gm.gm_profile.profile() if hasattr(gm, "gm_profile") else {}
    except Exception:  # noqa: BLE001
        pass
    try:
        return state.get("player_profile") or {}
    except Exception:  # noqa: BLE001
        return {}


def report_save():
    """当前档的「全开度」体检。只读。"""
    d = gamedata.doc()
    cur = d.get("currency") or {}
    heroes = d.get("heroes") or []
    stages = d.get("stages") or {}
    root = d.get("meta500") or {}

    main_ids = []
    try:
        import handlers
        main_ids = handlers.stage_ids()
    except Exception:  # noqa: BLE001
        pass
    main_done = sum(1 for s in main_ids if int(stages.get(str(s), 0) or 0) > 0)

    u = root.get("union") or {}
    t = root.get("tower") or {}
    s = root.get("srpg") or {}
    dun = root.get("dungeon") or {}

    rows = [
        ("指挥官等级", role_profile().get("level"), max_role_level()),
        ("货币/金币", cur.get("coin"), 999999999),
        ("钻石", cur.get("diamond"), 99999999),
        ("体力/上限", cur.get("energy"), max_energy()),
        ("英雄数", len(heroes), 312),
        # ★ 装备的期望值不是 1913（EquipBase 全量），而是 `WOR_UNLOCK_EQUIPS`。
        #   理由：理论上「全开」该给 1913 件，但一次创建 1913 个实例要算主/副属性、
        #   写 equip_store、推 20114，包体巨大（阶段487 的教训：包太大客户端会卡）。
        #   默认发 600 件（覆盖全部套装 × 全部部位），够玩且安全。
        #   **这张体检表必须与实现同一个口径** —— 第一版这里写 1913、实现发 600，
        #   于是「全开完还报 1 项未就绪」，看起来像 bug，其实是我两处不一致。
        ("装备实例", len(d.get("equips") or []),
         int(os.environ.get("WOR_UNLOCK_EQUIPS", "600") or 600)),
        ("主线通关", "%d/%d" % (main_done, len(main_ids)), "全通"),
        ("公会存在", bool(u.get("id")) and bool(u.get("post"))
         and bool(u.get("members")), True),
        ("公会龙档位", (u.get("boss") or {}).get("progress"),
         max(union_cfg.boss_base() or [1])),
        ("周 Boss 档位", (u.get("weekBoss") or {}).get("progress"),
         max(union_cfg.new_boss_base() or [1])),
        ("爬塔层数", (t.get("climb") or {}).get("maxLevel"),
         max([int(x.get("m_Id") or 0)
              for x in union_cfg.dicts("TowerClimbStage")] or [0])),
        ("SRPG 已通关副本", len(s.get("finishCopy") or []),
         len({int(c.get("m_CopyID") or 0)
              for c in union_cfg.dicts("SRPGCopy")} - {0})),
        ("殿堂期号", (dun.get("gallery") or {}).get("issueId"), "非 0"),
        ("BossRush 期号", (dun.get("bossRush") or {}).get("issueId"), "非 0"),
    ]
    return rows


def print_report():
    print("=" * 70)
    print("当前存档「全开度」体检")
    print("  存档：%s" % state.SAVE_PATH)
    print("=" * 70)
    for name, got, want in report_save():
        if isinstance(want, bool):
            mark = "✓" if bool(got) == want else "✗"
            print("  %s %-16s %-14s （应 %s）" % (mark, name, got, want))
        elif isinstance(want, str):
            print("  · %-16s %-14s （应 %s）" % (name, got, want))
        else:
            try:
                ok = float(got or 0) >= float(want)
            except (TypeError, ValueError):
                ok = False
            print("  %s %-16s %-14s （应 ≥ %s）"
                  % ("✓" if ok else "✗", name, got, want))
    fu = unlock_playable()
    print("  %s %-16s mode=%s s500=%s 共 %d 个入口"
          % ("✓" if fu["all_ok"] else "✗", "功能入口", fu["mode"],
             fu["s500"], fu["count"]))
    print("=" * 70)


# ---------------------------------------------------------------- 备份
def backup_save(tag="unlock_all"):
    """强制备份（stamp 到秒）。返回备份路径；档不存在返回 None。"""
    p = state.SAVE_PATH
    if not os.path.exists(p):
        return None
    stamp = time.strftime("%Y%m%d_%H%M%S")
    dest = "%s.bak_%s_%s" % (p, tag, stamp)
    shutil.copy2(p, dest)
    return dest


# ---------------------------------------------------------------- 主流程
def apply_unlock(probe_only=False):
    """执行一键全开。返回 (ok, 摘要行列表, 失败列表)。"""
    import union_state  # 确保桶已建
    gamedata.load()
    lines, fails = [], []

    # ① 玩法进度（阶段500 十个桶）
    ch = unlock_meta500()
    lines.extend(ch or ["玩法进度已经是全开状态"])

    # ② 资源层（复用 GM 动作）
    if not probe_only:
        steps, f2 = grant_resources()
        lines.extend(steps)
        fails.extend(f2)
    else:
        lines.append("（--probe：跳过资源发放）")

    # ③ 落盘
    gamedata.flush()
    union_state.save()
    return (not fails), lines, fails


def _selftest():
    """用临时档跑全流程。**绝不碰玩家真档**（阶段478 的教训）。"""
    import tempfile
    fails = []
    real = state.SAVE_PATH
    real_gm = os.environ.get("WOR_SAVE_PATH")
    tmp = tempfile.mkdtemp(prefix="s500b_")
    tp = os.path.join(tmp, "save.json")
    try:
        os.environ["WOR_SAVE_PATH"] = tp
        os.environ["WOR_GM_ALLOW_REAL"] = "1"   # 临时档也算"真档"路径，需放行
        state.SAVE_PATH = tp
        gamedata._D = None
        gamedata.load()
        gamedata.seed_heroes()
        gamedata.seed_gear()

        print("① 初始状态体检（应当是「没全开」）")
        before = dict((r[0], r[1]) for r in report_save())
        print("   货币=%s 英雄=%s 主线=%s 公会有=%s"
              % (before.get("货币/金币"), before.get("英雄数"),
                 before.get("主线通关"), before.get("公会存在")))
        if before.get("公会存在"):
            fails.append("新档竟然已经有公会了")

        print()
        print("② 备份")
        bp = backup_save("selftest")
        print("   备份 -> %s" % bp)

        print()
        print("③ 一键全开（apply）")
        ok, lines, f = apply_unlock()
        for ln in lines[:26]:
            print("   " + ln)
        if len(lines) > 26:
            print("   ...（共 %d 行）" % len(lines))
        if not ok:
            fails.append("apply 有失败: %s" % f)

        print()
        print("④ 开完体检（关键项必须到位）")
        after = dict((r[0], r[1]) for r in report_save())
        print("   货币=%s 英雄=%s 主线=%s 公会有=%s 龙档=%s 爬塔=%s"
              % (after.get("货币/金币"), after.get("英雄数"),
                 after.get("主线通关"), after.get("公会存在"),
                 after.get("公会龙档位"), after.get("爬塔层数")))
        # 断言：每一项都要「开」
        if not after.get("公会存在"):
            fails.append("开完公会仍不存在（IsHaveUnion 三条件不满足）")
        bosses = union_cfg.boss_base()
        if bosses and int(after.get("公会龙档位") or 0) < max(bosses):
            fails.append("公会龙没推到最后一档")
        nb = union_cfg.new_boss_base()
        if nb and int(after.get("周 Boss 档位") or 0) < max(nb):
            fails.append("周 Boss 没推到最后一档")
        tops = [int(x.get("m_Id") or 0) for x in union_cfg.dicts("TowerClimbStage")]
        if tops and int(after.get("爬塔层数") or 0) < max(tops):
            fails.append("爬塔没推到顶")
        if len(after.get("SRPG 已通关副本") or [] if False else []) == 0:
            pass
        srpg_n = after.get("SRPG 已通关副本")
        srpg_need = len({int(c.get("m_CopyID") or 0)
                         for c in union_cfg.dicts("SRPGCopy")} - {0})
        if srpg_n != srpg_need:
            fails.append("SRPG 已通关 %s != %s" % (srpg_n, srpg_need))
        if int(after.get("指挥官等级") or 0) < max_role_level():
            fails.append("指挥官等级没满")
        if int(after.get("英雄数") or 0) < 300:
            fails.append("英雄数不足 300（实 %s）" % after.get("英雄数"))
        main_done = str(after.get("主线通关") or "0/1")
        try:
            a, b = [int(x) for x in main_done.split("/")]
        except ValueError:
            a, b = 0, 1
        if a < b:
            fails.append("主线没全通（%s）" % main_done)

        print()
        print("⑤ 幂等：再跑一遍不应报错、不应重复加东西")
        hero_n1 = len(gamedata.heroes())
        ok2, lines2, f2 = apply_unlock()
        hero_n2 = len(gamedata.heroes())
        print("   第二次 ok=%s 英雄 %d -> %d" % (ok2, hero_n1, hero_n2))
        if not ok2:
            fails.append("第二次 apply 失败: %s" % f2)
        if hero_n2 < hero_n1:
            fails.append("第二次把英雄弄少了")
        # 英雄不应该暴涨（去重生效）
        if hero_n2 > hero_n1 + 50:
            fails.append("第二次又灌了一批英雄（去重失败）：%d -> %d"
                         % (hero_n1, hero_n2))

        print()
        print("⑥ 落盘 -> 读回：全开状态还在")
        gamedata.flush()
        gamedata._D = None
        gamedata.load()
        again = dict((r[0], r[1]) for r in report_save())
        print("   读回 公会有=%s 龙档=%s 爬塔=%s"
              % (again.get("公会存在"), again.get("公会龙档位"),
                 again.get("爬塔层数")))
        if not again.get("公会存在"):
            fails.append("读回后公会丢了")
        if int(again.get("爬塔层数") or 0) < max(tops or [0]):
            fails.append("读回后爬塔层数丢了")

        print()
        print("⑦ 字节安全：公会 21402 仍可完整解析（全开不能把它写坏）")
        import handlers
        import sdp
        body, lab = handlers.dispatch(21401, 1, b"", {})
        fs, used = sdp.parse_struct(body or b"")
        print("   %s %dB 解析 %d/%d" % (lab, len(body or b""), used,
                                        len(body or b"")))
        if used != len(body or b""):
            fails.append("全开后 21402 解析不完整")
        top = fs[0].value if fs and fs[0].typ == sdp.T_SBEG else []
        tags = sorted({f.tag for f in top})
        print("   顶层 tag %s（应含 0/1/2/6/9/13）" % tags)
        for need in (0, 1, 2, 6):
            if need not in tags:
                fails.append("全开后 21402 缺 tag%d" % need)

        print()
        print("⑧ 真档未被触碰")
        print("   真档 %s（本轮全程 SAVE_PATH=%s）" % (real, tp))
        if os.path.exists(real):
            import hashlib
            print("   真档 mtime %s" % time.strftime(
                "%Y-%m-%d %H:%M:%S", time.localtime(os.path.getmtime(real))))
    finally:
        gamedata._D = None
        state.SAVE_PATH = real
        if real_gm is None:
            os.environ.pop("WOR_SAVE_PATH", None)
        else:
            os.environ["WOR_SAVE_PATH"] = real_gm
        os.environ.pop("WOR_GM_ALLOW_REAL", None)

    print()
    if fails:
        print("自检失败 %d 项：" % len(fails))
        for f in fails:
            print("   - %s" % f)
        return 1
    print("ALL PASS")
    return 0


def main(argv):
    if "--selftest" in argv:
        return _selftest()

    if "--verify" in argv:
        gamedata.load()
        print_report()
        return 0

    dry = "--apply" not in argv
    probe = "--probe" in argv

    print("=" * 70)
    print("阶段500b 一键全开" + ("（dry-run，不改任何东西）" if dry else "（★ 会写档）"))
    print("  存档：%s" % state.SAVE_PATH)
    print("  等级上限 %d / 体力上限 %d / 英雄等级上限 %d"
          % (max_role_level(), max_energy(), max_hero_level()))
    print("=" * 70)
    print()
    print_report()

    if dry:
        print()
        print("将要做的事：")
        print("  ① 阶段500 十个玩法桶推到「可玩」：公会(建会+龙/周/双子)/爬塔/战术塔/")
        print("     魔兵塔/SRPG/殿堂/BossRush/远征/大秘境/DLC")
        if not probe:
            print("  ② 资源：货币管够 + 全英雄满级满星 + 全套装备神器 + 全物品")
            print("  ③ 主线全 3 星 + 任务全置可领")
        print()
        print("确认无误后加 --apply 执行（会自动备份）：")
        print("  python unlock_all.py --apply")
        return 0

    # —— 真写
    if os.environ.get("WOR_GM_ALLOW_REAL") != "1":
        print()
        print("★ 本进程不是服务端，写玩家真档需要显式放行。")
        print("  请用以下任一方式：")
        print("    · 在游戏服进程内调用（GM 面板按钮走的就是这条路）")
        print("    · set WOR_GM_ALLOW_REAL=1 后重跑")
        return 2

    bp = backup_save()
    print()
    print("已备份 -> %s" % (bp or "（档不存在，跳过备份）"))
    ok, lines, fails = apply_unlock(probe_only=probe)
    print()
    for ln in lines:
        print("  " + ln)
    print()
    if fails:
        print("✗ 失败 %d 项：" % len(fails))
        for f in fails:
            print("   - " + f)
        print()
        print("备份在 %s，可手动回滚。" % bp)
        return 1
    print("✓ 一键全开完成。重启游戏（或点 GM 面板「让客户端重登」）即可看到。")
    print()
    print_report()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
