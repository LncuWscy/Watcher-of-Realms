# -*- coding: utf-8 -*-
"""阶段555 · 魔兵（GVG 兵营 / Soldier）协议层。

=================================================================
【一句话根因】服务端从来没接过兵营整族，客户端点「合成」全落空
=================================================================
`_tools/dualsrv_spawn.game_reply` 末尾的通用兜底是「未知 op 按 id+1 回空 SC」：

    22501 GetBarracksInfo_CS -> 22502 `70 80`（空对象）
    22503 UpSoldierLevel_CS  -> 22504 `70 80`
    22505 SoldierInstallHero_CS -> 22506 `70 80`
    22507 EditHeroTeam_CS    -> 22508 `70 80`
    22509 EditSoldierTeam_CS -> 22510 `70 80`

而 22502 的客户端 handler（`GameData/GVGData#main/65` 反汇编实锤）是
**无条件**读 `stSoldierLottery` / `vNewSoldierTeams` 等字段的：

    0136 R6 = R1['stSoldierLottery']['uiCumulativeLotteryNum']   ← 空 SC 会抛
    0142 R6 = R1['stSoldierLottery']['uiLastCumulativeRewardId']
    0074 R4 = R1['vNewSoldierTeams'] ; ipairs(R4)                 ← nil 会抛
    0145 R4 = R1['vRecordHeroData']（这个有判空，安全）
    0049 R3 = R1['mSoldiers']（有判空，但为空 ⇒ 一个魔兵都不算拥有）

⇒ 空 SC 时整个 handler 被 xpcall 吞掉 ⇒ 面板永远「一个魔兵都没有」，
  且 `m_HasReceiveBarracksInfo` 永远置不上。这就是「解锁了也玩不了」的真因。

=================================================================
【客户端真链（逐条反汇编确证，不是猜）】
=================================================================
主城入口：
    Form_MainCity#main/63 IsFunctionUnlock_Soldier
      -> mtFunctionData():IsUnlock(MTTD.Function_Soldier=143, FunctionType.Base)
      -> true 时 mtGVGData():TryToOpenGVGBarracks()
      -> ShowUI(ID_FORM_GVGBARRACKS) = UI/Form_GVGBarracks
      143 已在 func_unlock.S500_SUBSYSTEM_IDS（活动 34 时间开关）里。

兵营主界面（用户截图那个）：
    Form_GVGBarracks#OnActive -> _SelectTab -> Panel_GVGSoldierBarracks
    Panel_GVGSoldierBarracks#_RefreshView
      -> mtGVGData():SendMessage_GetBarracksInfo()      = 22501
      -> mtSoldierData():SaveSoldierUpGradeRedPoint()
    ... 22502 回来 -> GVGData#main/65:
      mSoldiers --ConvertSoldierData--> mtSoldierData:SetOwnSoldierData(m_OwnAllSoldier)
      vNewSoldierTeams -> m_SoldierTeamMap[iTeamId] = {soldierId,...}
      stSoldierLottery -> mtSoldierLotteryData:UpdateAccumulateNum/AwardRecordId
      vRecordHeroData  -> mtSoldierData:SetRecordHeroData
      Broadcast(GVGSoldierDataInit / GVGCommonSortUpdate / GVGHeroTeamUpdate)
      m_HasReceiveBarracksInfo = 1

「点击合成」/「升级」按钮（截图里每张卡上的黄色闪电 9999/20）：
    Panel_GVGSoldierBarracks#_OnBtnUnlockClick (proto main/17)
      soldierId = m_AllSoldierData[idx]; 若 nil 只 log.error 不发包
      -> mtSoldierData():SendMessage_UpgradeSoldier(soldierId)  = 22503{iId}
    SoldierData#main/14 HandlerMessage_GVG_UpgradeSoldier（22504）：
      GetOwnSoldierDataById(msg.iId) 存在 -> .level = msg.iLevel
      不存在 -> ConvertSoldierData(msg) 新建进 m_OwnAllSoldier[msg.iId]
      Broadcast(GVGSoldierUpgrade, Charactor_HeroLevelUp)
    GameData/SoldierData#main/1 注册的 SC/Push：
      22504 / 22506 / 20208 / 22592(BatchBind)

「获取魔兵」按钮（截图左下）：
    Panel_GVGSoldierBarracks#_OnBtnGetPieceClick -> 跳召唤页
    （30401 Soldier_LotteryRandom 已在 gacha.py + handlers.py 里接好）

=================================================================
【存档形状】gamedata.doc()["soldiers"]
    owned   {"<soldierId>": {"level":int,"heroId":int,"power":int}}
            key 用字符串（与 gamedata.items() 同形，JSON 落盘不变）
    teams   {"<iTeamIdx>": [soldierId,...]}     士兵编队（22509）
    inited  True                                 是否已播种
★ 老档没有这个键 ⇒ 首次 22501 时播种（全 63 个魔兵 1 级、无绑定），
  这样用户一进兵营就能看到/合成/升级/绑定，不需要先抽卡。

【开关】WOR_SOLDIER=0 关掉整个模块（回落旧兜底，不写档）
【自检】python soldier_barracks.py
"""
import os
import sys
import threading

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
sys.stdout.reconfigure(encoding="utf-8")

import gamedata
import proto2
import soldier_cfg as cfg
import state

# ---- 协议号（proto2.json 权威） ----
OP_GET_BARRACKS_CS = 22501
OP_GET_BARRACKS_SC = 22502
OP_UP_LEVEL_CS     = 22503
OP_UP_LEVEL_SC     = 22504
OP_INSTALL_HERO_CS = 22505
OP_INSTALL_HERO_SC = 22506
OP_EDIT_HEROTEAM_CS = 22507
OP_EDIT_HEROTEAM_SC = 22508
OP_EDIT_SOLDIERTEAM_CS = 22509
OP_EDIT_SOLDIERTEAM_SC = 22510
OP_PUSH_SOLDIER_CHANGE = 20208      # Cmd_Push_SoldierChange{vSoldiers vec:CmdSoldier}
OP_BATCH_INSTALL_CS = 22591
OP_BATCH_INSTALL_SC = 22592
OP_GET_GLOBAL_CS = 22527         # Cmd_GVG_GetGlobalGVGInfo_CS
OP_GET_GLOBAL_SC = 22528         # stGVGGlobalData T:CmdUnionGVGGlobalData
OP_FIRST_SOLDIER_CS = 22529     # Cmd_GVG_GetFirstSoldierReward_CS
OP_FIRST_SOLDIER_SC = 22530     # 空 SC

# 22502 里这几个字段是客户端 handler 无条件读的，必须显式发（哪怕空）
# 见模块头 GVGData#main/65 反汇编 0133~0144 / 0073~0075。
KEY = "soldiers"

_lock = threading.RLock()


def enabled():
    return os.environ.get("WOR_SOLDIER", "1").strip().lower() not in (
        "0", "off", "false", "no", "")


def _int(v, d=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return d


# ---------------------------------------------------------------- 存档
def _block():
    """存档里的 soldiers 块（就地可改；调用方必须持锁）。"""
    d = gamedata.doc()
    b = d.get(KEY)
    if not isinstance(b, dict):
        b = {}
        d[KEY] = b
    if not isinstance(b.get("owned"), dict):
        b["owned"] = {}
    if not isinstance(b.get("teams"), dict):
        b["teams"] = {}
    return b


def all_unlocked_default():
    """默认是否把 63 个魔兵全解锁（WOR_SOLDIER_ALL）。

    ★★ [阶段556b] 默认改为 **1**：客户要求「默认存档就获取全魔兵」★★
      建档/加载时 `gamedata.load()` 就调 `seed(flush=False)`，把 63 个魔兵
      按 1 级、未绑定写进 `player.soldiers.owned`；22502 首包直接带到客户端，
      进兵营立刻 63 张全亮、可升级/绑定/编队，不用先抽卡或点合成。
      碎片与召唤水晶仍一并补足 9999，保留「获取魔兵」召唤与升级消耗。
    ★ 设 `WOR_SOLDIER_ALL=0` 可回到「63 张未拥有、点击合成」的截图形态
      （卡片清单由客户端 CData_GVGArmyItem:GetAll() 自己生成，空 mSoldiers
      时 handler 仍 SetOwnSoldierData({}) + 广播 + 置 m_HasReceiveBarracksInfo）。
    """
    return os.environ.get("WOR_SOLDIER_ALL", "1").strip().lower() not in (
        "0", "off", "false", "no", "")


def seed(force=False, flush=True):
    """首次建档：补齐 63 种碎片；按 all_unlocked_default() 决定是否全解锁。

    为什么碎片必给：截图「点击合成 9999/20」的分子是玩家手上的碎片数，
    只给卡不给碎片 ⇒ 按钮灰着、点了没反应，玩法照样是「没解锁」。
    分子来自 `mtItemData:GetItemNumById`（20007 落地），必须真发进背包。

    幂等：碎片靠 matsSeeded，全解锁靠 inited + all_unlocked；force=True 重灌。
    不碰真档以外的键，也不覆盖玩家自己攒的更多碎片（只在 < 9999 时补足）。
    """
    if gamedata.initial_mode() and not force:
        return 0
    # ★ [阶段584] 客户要「初始档什么都没有」—— 新档不再自动补 63 种碎片/全解锁。
    #   GM「一键全开」走 force=True 那条，不受影响。
    if not force:
        _se = getattr(gamedata, "starter_enabled", None)
        if callable(_se) and not _se():
            with _lock:
                _b = _block()
                _b["inited"] = True
                _b["matsSeeded"] = True
            return 0
    with _lock:
        b = _block()
        n = 0
        want_all = all_unlocked_default() or force
        if (not b.get("inited")) or (want_all and not b.get("allUnlocked")):
            if want_all:
                for sid in cfg.army_items():
                    k = str(sid)
                    if k not in b["owned"]:
                        b["owned"][k] = {"level": 1, "heroId": 0, "power": 0}
                        n += 1
                b["allUnlocked"] = True
            b["inited"] = True
        if (not b.get("matsSeeded")) or force:
            for sid in cfg.army_items():
                for iid, _num in cfg.compose_cost(sid):
                    gap = 9999 - gamedata.item_count(iid)
                    if gap > 0:
                        gamedata.add_item(iid, gap)
                        # 本次补的碎片要推 20007，否则玩家看到的分子还是旧值
                        b.setdefault("_matsPending", []).append((iid, gap))
            # 「获取魔兵」召唤消耗 SoldierLottery.m_ItemExpend=8（稀有召唤水晶）。
            # 不给水晶 ⇒ 召唤页弹「材料不足」，玩法还是没解锁。一并补足。
            gap8 = 9999 - gamedata.item_count(8)
            if gap8 > 0:
                gamedata.add_item(8, gap8)
                b.setdefault("_matsPending", []).append((8, gap8))
            b["matsSeeded"] = True
        if flush:
            state.mark_dirty()
            gamedata.flush()
        return n


def take_pending_mats():
    """取走并清空 seed() 补发的碎片 delta（供 post_push 转 20007）。"""
    with _lock:
        b = _block()
        out = list(b.get("_matsPending") or [])
        b.pop("_matsPending", None)   # 整个键删掉，别在存档里留空列表
        return out


def owned():
    """-> {soldierId:int -> dict}，深拷贝快照。"""
    with _lock:
        b = _block()
        return {int(k): dict(v) for k, v in b["owned"].items()}


def one(soldier_id):
    return owned().get(int(soldier_id))


def set_level(soldier_id, level, hero_id=None, power=None):
    """写单个魔兵的等级/绑定/战力，返回最新记录。"""
    with _lock:
        b = _block()
        k = str(int(soldier_id))
        rec = b["owned"].get(k) or {"level": 1, "heroId": 0, "power": 0}
        rec["level"] = int(level)
        if hero_id is not None:
            rec["heroId"] = int(hero_id)
        if power is not None:
            rec["power"] = int(power)
        b["owned"][k] = rec
        state.mark_dirty()
        return dict(rec)


def set_team(team_idx, soldier_ids):
    with _lock:
        b = _block()
        b["teams"][str(int(team_idx))] = [int(x) for x in (soldier_ids or [])]
        state.mark_dirty()
        return list(b["teams"][str(int(team_idx))])


def teams():
    with _lock:
        b = _block()
        return {int(k): list(v) for k, v in b["teams"].items()}


def grant_all(flush=True):
    """GM：重新灌满 63 个魔兵（幂等）。"""
    return seed(force=True, flush=flush)


def reset(flush=True):
    """GM：清空魔兵状态（保留碎片道具），下一次 22501 会重新播种。

    ★ 只清「已解锁」状态，不清 matsSeeded/_matsPending —— 碎片是玩家资产，
      reset 不该把背包里的碎片抹掉，也不该重复补发一次。
    """
    with _lock:
        b = _block()
        b["owned"] = {}
        b["teams"] = {}
        b["inited"] = False
        b["allUnlocked"] = False
        if flush:
            state.mark_dirty()
        return True


# ---------------------------------------------------------------- 协议编码
def cmd_soldier(sid, rec):
    """CmdSoldier 结构（proto2 struct 6 字段）。"""
    return {
        "iId": int(sid),
        "iLevel": int(rec.get("level", 1)),
        "iHeroSlot": int(rec.get("heroId", 0)),
        "iPower": int(rec.get("power", 0)),
        # vFightTime(tc=None)：客户端 ConvertSoldierData 对 nil 兜成 {}，省略安全
        "bUsedRecordHero": 0,
    }


def sc_barracks():
    """22502 全量兵营首包。

    ★ 三个必发字段（客户端 handler 无条件读，缺了整段被 xpcall 吞）：
      mSoldiers          map:8,CmdSoldier   拥有的魔兵
      vNewSoldierTeams   vec:CmdSoldierTeam 士兵编队（空也要显式写容器头）
      stSoldierLottery   T:CmdSoldierLottery 累计召唤状态
    proto2 的 vec:/T: 对空值会整个省略 ⇒ 必须用 force0 / 给非空占位。

    ★ 不在这里调 seed()：播种由 h_get_barracks / GM 显式触发，
      seed() 会把「本次补的碎片 delta」记进 _matsPending 供 20007 推送，
      sc 构造阶段再调一次会把那份账悄悄吃掉。
    """
    ow = owned()
    teams_map = teams()
    # vNewSoldierTeams：CmdSoldierTeam{iTeamId, vSoldiers(vec:8)}；
    # 空 vec 用 {"__raw": <容器字节>} 保证字段真的写出去（阶段517 同型坑）。
    vt = []
    for idx in sorted(teams_map):
        vt.append({"iTeamId": idx, "vSoldiers": teams_map[idx]})
    if not vt:
        vt = [{"iTeamId": 0, "vSoldiers": []}]
    try:
        import gacha
        st = gacha.state()
        sol = st.get("soldier") or {}
        cum = _int(sol.get("num", 0))
        last = _int(sol.get("lastCumId", 0))
    except Exception:  # noqa: BLE001
        cum, last = 0, 0
    body = {
        "mSoldiers": {int(sid): cmd_soldier(sid, rec) for sid, rec in ow.items()},
        "vNewSoldierTeams": vt,
        # mHeroTeams / vHeroTeams：tc=None，有判空，省略安全
        "mGVGSoldierFightTime": {},
        "iGVGSoldierFightTimeVersion": 0,
        "mGVGTopSoldierFightTime": {},
        "iGVGTopSoldierFightTimeVersion": 0,
        "stSoldierLottery": {
            "uiCumulativeLotteryNum": cum,
            "uiLastCumulativeRewardId": last,
        },
        # vRecordHeroData：有判空，省略安全
    }
    return proto2.enc_wrap(OP_GET_BARRACKS_SC, body)


def sc_up_level(sid, level):
    return proto2.enc_wrap(OP_UP_LEVEL_SC, {"iId": int(sid), "iLevel": int(level)})


def sc_install_hero(sid, hero_id):
    return proto2.enc_wrap(OP_INSTALL_HERO_SC,
                           {"iSoldierId": int(sid), "iHeroId": int(hero_id)})


def sc_edit_soldier_team(idx, ids):
    return proto2.enc_wrap(OP_EDIT_SOLDIERTEAM_SC,
                           {"iTeamIdx": int(idx), "vSoldierTeam": [int(x) for x in ids]})


def sc_batch_install(infos, used_record=0):
    return proto2.enc_wrap(OP_BATCH_INSTALL_SC,
                           {"vInfos": [{"uiSoldierId": int(a), "uiHeroUId": int(b)}
                                       for a, b in infos],
                            "bUsedRecordHero": int(used_record)})


def push_soldier_change(sids):
    """20208：把变更的魔兵整对象推下去（客户端 main/13 逐条落地）。"""
    ow = owned()
    v = [cmd_soldier(s, ow[s]) for s in sids if s in ow]
    if not v:
        return b""
    return proto2.enc_wrap(OP_PUSH_SOLDIER_CHANGE, {"vSoldiers": v})


# ---------------------------------------------------------------- handler（ctx 契约）
def _top(cs):
    """解 CS 顶层字段为 {tag: value}。沿用 handlers._top 的 sdp 解析。"""
    import handlers
    return handlers._top(cs)


def _arg(top, tag, default=0):
    import handlers
    return handlers._int(top, tag, default)


def h_get_barracks(ctx):
    seed()
    pending = take_pending_mats()
    if pending:
        ctx["soldier_push"] = {"cost": [(iid, int(num)) for iid, num in pending],
                              "sids": []}
    return (sc_barracks(), "GVG_GetBarracksInfo_SC(%d 魔兵, 补%d种碎片)"
            % (len(owned()), len(pending)))


def h_up_level(ctx):
    """22503：合成 / 升级同一个 op。

    - 未拥有（或等级 0）→ 视为「合成解锁」：扣一级升级需求，等级置 1。
    - 已拥有 → 「升级」：扣当前级+1 的升级需求，等级 +1。

    ★★ 两分支**同源**：都用 GVGArmyLevelUp.m_ArmyUpgradeNeed ★★
      客户端 `Panel_GVGSoldierBarracks#main/15` 的 c_PieceNum 分母、
      `SoldierData#main/54 CanUpgrade` 的按钮亮灭判据、
      `#main/57 GetSoldierUpgradeNeed` 的解析，三者全部读
      `GetValue_ByUnitIDAndArmyLevel(sid, level+1)`：
          未拥有 level=0 -> 读 level1 行（品质1=5 / 2,3=10 / 4=20）
          1 级 level=1   -> 读 level2 行（10/20/40）
      截图「9999/20、9999/10、9999/5」正是这些一级需求。
      `GVGArmyItem.m_ArmywholeCard` 的常量 10 是官方合成表的另一套口径，
      服务端若按它扣，玩家会看到「显示 20 只扣 10」—— 必须跟界面同源。
    扣不动（碎片不足 / 满级 / 非法 id）→ 回显当前状态、**不写档、不扣**。
    客户端 22504 handler 收到 iId/iLevel 就会落地并广播刷新。
    """
    top = _top(ctx.get("cs"))
    sid = _arg(top, 0, 0)
    if sid not in cfg.army_items():
        return (sc_up_level(sid, 0), "GVG_UpSoldierLevel_SC(非法 id %d)" % sid)
    rec = one(sid)
    cur = int(rec.get("level", 0)) if rec else 0
    cost = cfg.upgrade_cost(sid, cur)      # 与客户端 GetSoldierUpgradeNeed 同源
    new_level = cur + 1
    action = "合成" if cur <= 0 else "升级"
    if not cost:
        return (sc_up_level(sid, cur),
                "GVG_UpSoldierLevel_SC(%d %s失败: 满级或配置缺行)" % (sid, action))
    # 校验材料：全部够才扣，一个不够都不动（防「扣了一半」）
    lack = [(iid, num, gamedata.item_count(iid))
            for iid, num in cost if gamedata.item_count(iid) < num]
    if lack:
        return (sc_up_level(sid, cur),
                "GVG_UpSoldierLevel_SC(%d %s失败: 材料不足 %s)" % (sid, action, lack))
    for iid, num in cost:
        gamedata.spend_item(iid, num)
    set_level(sid, new_level)
    gamedata.flush()
    # 扣材料的数量变化要推给客户端（20007 等），走统一通道
    ctx["soldier_push"] = {"cost": [(iid, -int(num)) for iid, num in cost],
                           "sids": [sid]}
    return (sc_up_level(sid, new_level),
            "GVG_UpSoldierLevel_SC(%d %s→Lv%d 扣%s)" % (sid, action, new_level, cost))


def h_install_hero(ctx):
    """22505：把魔兵绑定到英雄（iHeroSlot）。回显 iSoldierId/iHeroId。"""
    top = _top(ctx.get("cs"))
    sid = _arg(top, 0, 0)
    hero_id = _arg(top, 1, 0)
    if sid not in cfg.army_items():
        return (sc_install_hero(sid, hero_id),
                "GVG_SoldierInstallHero_SC(非法 id %d)" % sid)
    rec = one(sid) or {"level": 1}
    set_level(sid, rec.get("level", 1), hero_id=hero_id)
    gamedata.flush()
    ctx["soldier_push"] = {"sids": [sid]}
    return (sc_install_hero(sid, hero_id),
            "GVG_SoldierInstallHero_SC(%d <- hero %d)" % (sid, hero_id))


def h_batch_install(ctx):
    """22591：批量绑定。vInfos 是 vec:CmdSoldierInstallInfo。

    ★ 空 CS 兜底：审计脚本会用 b"" 调每一个 op，`_top` 返回的是
      sdp.Field **列表**（不是 dict），直接 top.get(0) 会抛 AttributeError
      被 dispatch 吞成 None ⇒ 审计判「没 handler」。这里用 handlers._field
      拿 vec、再逐元素解 SBeg 结构，与 h_edit_soldier_team 同型。
    """
    import handlers
    top = _top(ctx.get("cs"))
    infos = []
    f = handlers._field(top, 0)
    if f is not None and f.typ == handlers.T_VEC:
        _cnt, sub = f.value
        for it in sub:
            if it.typ == handlers.T_SBEG:
                d = {x.tag: x.value for x in it.value if x.typ == handlers.T_POS}
                infos.append((_int(d.get(0), 0), _int(d.get(1), 0)))
    used = _arg(top, 1, 0)
    changed = []
    for sid, hero_id in infos:
        if sid in cfg.army_items():
            rec = one(sid) or {"level": 1}
            set_level(sid, rec.get("level", 1), hero_id=hero_id)
            changed.append(sid)
    if changed:
        gamedata.flush()
        ctx["soldier_push"] = {"sids": changed}
    return (sc_batch_install(infos, used),
            "GVG_BatchSoldierInstallHero_SC(%d 条)" % len(infos))


def h_edit_soldier_team(ctx):
    """22509：保存士兵编队。vSoldierTeam 是 vec:8。"""
    import handlers
    top = _top(ctx.get("cs"))
    idx = _arg(top, 0, 0)
    # vec:8 元素用 handlers._ints（它收 T_POS 标量，并把 SBeg 结构里的
    # tag0 也兜出来）。直接 top.get(1) 会拿到 sdp.Field 列表而崩。
    ids = handlers._ints(top, 1)
    ids = [int(x) for x in ids if int(x) in cfg.army_items()]
    set_team(idx, ids)
    gamedata.flush()
    return (sc_edit_soldier_team(idx, ids),
            "GVG_EditSoldierTeam_SC(队%d %d 兵)" % (idx, len(ids)))


def h_edit_hero_team(ctx):
    """22507：编辑英雄队伍（GVG 用）。tc=None 容器，原样回显即可。"""
    top = _top(ctx.get("cs"))
    idx = _arg(top, 0, 0)
    stage = _arg(top, 2, 0)
    # vHeroTeam(tc=None)：客户端 handler 只广播，不依赖内容，回显请求原样
    raw = ctx.get("cs")
    return (proto2.enc_wrap(OP_EDIT_HEROTEAM_SC,
                            {"iTeamIdx": idx, "iStageId": stage}),
            "GVG_EditHeroTeam_SC(队%d 关%d)" % (idx, stage))


def h_get_global(ctx):
    """22527/22528：GVG 全局数据。

    `GameData/GVGData#main/35/36` 用 `m_GVGGlobalData.iIssueId != 0`
    判「GVG 玩法是否开放」；`#main/65`（22502 handler）也用
    `m_GVGBriefData.iIssueId * 1000 + iFightingRound` 算 fightTimeVersion。
    给一组恒有效的赛季数据即可让所有下游判据过。
    """
    gv = {
        "iIssueId": 1,
        "iIssueCfg": 1,
        "iPeriodType": 1,
        "iNextChangeStateTime": 0,
        "iFightingRound": 1,
        "bIssueOpenMatchGrade": 0,
        "uiMatchGradeALastRankNum": 0,
        "iLastRankNum": 0,
    }
    return (proto2.enc_wrap(OP_GET_GLOBAL_SC, {"stGVGGlobalData": gv}),
            "GVG_GetGlobalGVGInfo_SC(赛季1 轮1)")


def h_first_soldier(ctx):
    """22529/22530：首次魔兵奖励。

    `GameData/GVGData#main/17/0`（TryToOpenGVGBarracks 下载回调）在
    `GetStatusVar(14) <= 0` 时发这个 op，**并且不 ShowUI** —— 要等
    22530 的 handler 才会再次打开兵营。所以这个空 SC 必须真的回，
    否则玩家第一次点「魔兵」会永远停在空白回调里。
    （10102 首包已把 StatusVar[14] 钉成 1，正常路径直接走 ShowUI；
      这里保留兜底，覆盖老档/补丁没打上的情形。）
    """
    return (proto2.enc_wrap(OP_FIRST_SOLDIER_SC, {}),
            "GVG_GetFirstSoldierReward_SC(首奖已领)")


def pushes(ctx):
    """把 ctx['soldier_push'] 转成 (op, bytes, label) 列表，由 post_push 调用。

    扣材料走 builders.reward_pushes（与全站经济同口径），魔兵本体变化走 20208。
    """
    if not isinstance(ctx, dict):
        return []
    box = ctx.pop("soldier_push", None) or {}
    out = []
    sids = box.get("sids") or []
    cost = box.get("cost") or []
    if cost:
        try:
            import builders
            out.extend(builders.reward_pushes(cost))
        except Exception:  # noqa: BLE001
            pass
    if sids:
        try:
            b = push_soldier_change(sids)
            if b:
                out.append((OP_PUSH_SOLDIER_CHANGE, b,
                            "Push_SoldierChange(%d 兵)" % len(sids)))
        except Exception:  # noqa: BLE001
            pass
    return out


# ---------------------------------------------------------------- GM / 只读
def status():
    ow = owned()
    return {
        "enabled": enabled(),
        "catalog": len(cfg.army_items()),
        "owned": len(ow),
        "maxLevelSample": cfg.max_level(8001),
        "teams": teams(),
        "sample": {k: ow[k] for k in sorted(ow)[:3]},
    }


def _selftest():
    # 用工作区内的隔离存档，绝不写真档（阶段521 事故）。
    # 不预创建空文件——state.load() 读到空 JSON 会报错并「隔离改名」，
    # 那个改名落在宿主机 temp 目录会被沙箱拒绝（实测 WinError 5）。
    _sandbox_dir = os.path.join(os.path.dirname(os.path.dirname(_HERE)),
                                "_docs", "_s555_sandbox")
    os.makedirs(_sandbox_dir, exist_ok=True)
    tmp = os.path.join(_sandbox_dir, "save_s555.json")
    if os.path.exists(tmp):
        os.remove(tmp)
    os.environ["WOR_SAVE_PATH"] = tmp
    state._data = None
    state._loaded = False
    state.SAVE_PATH = tmp
    gamedata._D = None

    def ck(cond, msg, detail=None):
        print(("  OK  " if cond else "  FAIL") + " " + msg +
              ("" if detail is None else "  " + repr(detail)[:160]))
        return bool(cond)

    ok = True
    # 配置层
    ok &= ck(len(cfg.army_items()) == 63, "63 魔兵配置")
    # 播种（阶段556b 默认 WOR_SOLDIER_ALL=1）：建档即全 63 个。
    os.environ.pop("WOR_SOLDIER_ALL", None)
    reset()
    n = seed()
    ok &= ck(n == 63, "默认档全解锁 63 个魔兵", n)
    ok &= ck(len(owned()) == 63 and all(v["level"] == 1 for v in owned().values()),
             "全部 1 级未绑定")
    ok &= ck(gamedata.item_count(808001) == 9999,
             "默认补齐 9999 碎片", gamedata.item_count(808001))
    ok &= ck(gamedata.item_count(8) == 9999,
             "默认补齐召唤水晶", gamedata.item_count(8))
    # 22502 字节（关键字段必须真的写进字节）
    b = sc_barracks()
    ok &= ck(b.startswith(b"\x70") and b.endswith(b"\x80"), "22502 外层 SBeg/SEnd", b[:8])
    ok &= ck(len(b) > 100, "22502 含 63 个 CmdSoldier", len(b))
    import sdp as _sdp
    _fs, _ = _sdp.parse_struct(b)
    _top = _fs[0].value if len(_fs) == 1 and _fs[0].typ == _sdp.T_SBEG else _fs
    _tags = set(f.tag for f in _top)
    ok &= ck(0 in _tags and 2 in _tags and 8 in _tags,
             "22502 mSoldiers/tag2/tag8 都在", sorted(_tags))
    # 第二档：WOR_SOLDIER_ALL=0 回到「63 张点击合成」形态
    os.environ["WOR_SOLDIER_ALL"] = "0"
    reset(); n2 = seed()
    ok &= ck(n2 == 0 and len(owned()) == 0,
             "WOR_SOLDIER_ALL=0 回到可合成形态", (n2, len(owned())))
    os.environ.pop("WOR_SOLDIER_ALL", None)
    reset(); seed()
    # 解包自洽
    import sdp
    try:
        parsed = sdp.parse_one(b, 0)
        ok &= ck(parsed is not None, "22502 可回解")
    except Exception as e:  # noqa: BLE001
        ok &= ck(False, "22502 可回解", repr(e))
    # 合成（未拥有）：reset 后**不 seed**，8001 不在 owned → 走合成分支。
    # 用相对差值断言：前面测 22502 时 seed() 已把碎片补到 9999（新行为）。
    reset()
    frag0 = gamedata.item_count(808001)
    ok &= ck(one(8001) is None, "reset 后 8001 未拥有")
    ctx = {"cs": proto2.enc(OP_UP_LEVEL_CS, {"iId": 8001})}
    r, label = h_up_level(ctx)
    ok &= ck(one(8001) is not None and one(8001)["level"] == 1,
             "合成后等级 1", one(8001))
    ok &= ck(("合成" in label), "走的是合成分支", label)
    _need = cfg.upgrade_cost(8001, 0)[0][1]   # 品质1 一级需求 = 5
    ok &= ck(gamedata.item_count(808001) == frag0 - _need,
             "合成扣费与界面显示同源（品质1 扣 %d 碎片）" % _need,
             (frag0, gamedata.item_count(808001)))
    ok &= ck("soldier_push" in ctx, "登记了扣材料/魔兵推送")
    # 升级 1→2（现在已拥有，走升级分支）
    frag1 = gamedata.item_count(808001)
    ctx = {"cs": proto2.enc(OP_UP_LEVEL_CS, {"iId": 8001})}
    r, label = h_up_level(ctx)
    ok &= ck(one(8001)["level"] == 2, "升级后等级 2", one(8001))
    ok &= ck(gamedata.item_count(808001) == frag1 - 10, "升级再扣 10 碎片",
             (frag1, gamedata.item_count(808001)))
    # 播种（GM 一键全解锁）后 63 个都在，界面直接可玩
    n2 = grant_all()
    ok &= ck(len(owned()) == 63, "GM 一键全解锁 63 个", len(owned()))
    # 材料不足拒绝
    gamedata.spend_item(808001, gamedata.item_count(808001))
    before = one(8001)["level"]
    ctx = {"cs": proto2.enc(OP_UP_LEVEL_CS, {"iId": 8001})}
    r, label = h_up_level(ctx)
    ok &= ck(one(8001)["level"] == before, "碎片不足不升级", label)
    # 满级拒绝
    set_level(8001, cfg.max_level(8001))
    ctx = {"cs": proto2.enc(OP_UP_LEVEL_CS, {"iId": 8001})}
    r, label = h_up_level(ctx)
    ok &= ck(one(8001)["level"] == cfg.max_level(8001), "满级不再升", label)
    # 绑定英雄
    ctx = {"cs": proto2.enc(OP_INSTALL_HERO_CS, {"iSoldierId": 8001, "iHeroId": 100194})}
    r, label = h_install_hero(ctx)
    ok &= ck(one(8001)["heroId"] == 100194, "绑定英雄写档", one(8001))
    # 编队
    ctx = {"cs": proto2.enc(OP_EDIT_SOLDIERTEAM_CS,
                            {"iTeamIdx": 0, "vSoldierTeam": [8001, 8002]})}
    r, label = h_edit_soldier_team(ctx)
    ok &= ck(teams().get(0) == [8001, 8002], "编队写档", teams())
    # 20208 推送
    b2 = push_soldier_change([8001])
    ok &= ck(b2 and b2.startswith(b"\x70"), "20208 可编码", b2[:12])
    # pushes 消费一次
    ctx = {"soldier_push": {"cost": [(808001, -5)], "sids": [8001]}}
    p1 = pushes(ctx)
    ok &= ck(len(p1) >= 1 and "soldier_push" not in ctx, "pushes 消费并产出推送", len(p1))
    print("ALL PASS" if ok else "HAS FAIL")
    try:
        os.remove(tmp)
    except OSError:
        pass
    return ok


if __name__ == "__main__":
    sys.exit(0 if _selftest() else 1)
