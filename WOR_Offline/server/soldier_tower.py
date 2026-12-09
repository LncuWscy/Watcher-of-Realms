# -*- coding: utf-8 -*-
"""阶段500 · **魔兵塔（SoldierTower）** 协议层。

=================================================================
【客户原话】「挑战要塞里面的」—— 九入口之一 `OnSoldierDungeonClicked`。
【客户端真值】数据层 `GameData/SoldierTowerData.lua`（模块 **649**，
  `_dump2.py 649` 可复现），协议定义模块 2284 之外的
  `sdplua/ProtoGameSoldierTower`；排行 UI 是 `UI/SoldierTower/Form_SoldierTowerRank`
  （模块 **3593**）。

=================================================================
【为什么以前面板是空的 —— 两个断点】
  ① `31101 GetInit_CS` 没有 handler ⇒ 客户端只收到 `70 80`。
     `HandlerMessage_SoldierTower_GetInit`（proto#20）走的是：
         if msg == nil or msg.stStatus == nil then
             m_HasInitStatus = **false**
             log.warn("HandlerMessage_SoldierTower_GetInit status missing")
             return
         end
     ⇒ `HasInitStatus()` 恒 false ⇒ `CanOpenEntrance()`（proto#47）
       要 `IsFunctionOpen() and HasInitStatus() and IsOpenChapterUnlocked()`
       三件全真 ⇒ **入口永远打不开**，连"空面板"都看不到。
     这就是本模块哪怕只发一个字段也必须发的理由。
  ② `31103 / 31105` 排行没有 handler ⇒ 排行榜页恒空。

=================================================================
【客户端怎么读 —— 反汇编得到的确切契约（不是猜的）】
  `CmdSoldierTowerStatus`（`proto2.struct_fields` 实测，**只有 1 个字段**）：
      uiMaxPassLayer(tag0)
  ★ 阶段489 的教训在这里**再次适用**：客户端 proto#26
        GetMaxPassLayer(): return self.status.uiMaxPassLayer or 0
     用 `or 0` 兜住了 nil，跟着 proto#27 `GetMaxLayer()` 也对 0 有兜底，
     所以看上去"缺字段也行"。但 proto#23 `_RefreshDisplayStatus` 是
        if status.uiMaxLayer <= 0 then status.uiMaxLayer = #m_TowerCfgList end
     —— **裸比较，没有 or**。`0 < nil` 在 Lua 5.3 直接抛错，而这个调用
     在 `HandlerMessage_SoldierTower_GetInit` 的**末尾无条件执行**，
     proto#20 的调用者又被 xpcall 包着 ⇒ 整个面板初始化被静默吞掉。
     ⇒ 因此本模块对 `uiMaxPassLayer` **一律 `proto2.force0(0)`**：
       0 也要**真的写进字节**，不能因为"值是默认值"被 enc 省略。

  `CmdSoldierTowerRankUnit`（proto2 实测 8 字段）：
      stRole(0) / uiFaceId(1) / uiFaceFrameId(2) / uiLevel(3) /
      uiCountryId(4) / sName(5) / sUnionBanner(6) / stContent(7)
      ★ 注意是 **uiCountryId**（不是 StrategyTower 那边的 uiCountry）——
        两张排行榜结构不同名，写错就静默不显示。

  `CmdSoldierTowerRankContent`（proto2 实测 3 字段，**tag 有跳号**）：
      uiMaxPassLayer(tag0) / uiFirstPassTime(tag**2**) / vUsedSoldier(tag3, tc=None)
      ★ tag1 不存在。按"字段顺序当 tag"写会把 uiFirstPassTime 写进 tag1，
        客户端 proto#13 读 `rankData.stContent.uiMaxPassLayer` 就拿到 nil。
      ★ `vUsedSoldier` 的元素类型在 proto2 里是 `tc=None`（客户端没导出），
        给普通 list 会走 `_enc_guessed_vec` 猜成 CmdIDNum 形态 ⇒ 客户端
        `mtSoldierData:GetSoldierConfig(v.uiSoldierId)` 拿到 nil ⇒ 头像空白。
        所以本模块用 `{"__raw": <元素字节>}`，元素结构明确为
        `CmdSoldierBriefData{ uiSoldierId(tag0), uiLevel(tag1) }`。

  客户端读的内容校验（proto#9 `_BuildSelfDisplayRankData`、proto#13、proto#15）：
      proto#13：`tostring(rankData.stContent and rankData.stContent.uiMaxPassLayer or 0)`
                —— 有判空，缺 stContent 只是显示 0，不崩。
      proto#15：`stContent.vUsedSoldier or {}` —— 同上。
  ⇒ 所以 stContent 是 **B 级**（可以不发）；`stStatus.uiMaxPassLayer` 是
    **A 级**（缺了面板初始化直接被吞）。

  `CmdSoldierTower_GetWorldRank_SC` 的 tag2 `vMyMaxLayerUsedSoldier`
  （vec<CmdSoldierBriefData>）来自 `GetWorldMyMaxLayerUsedSold()`（proto#65，
  恒返数组、nil 兜成 `{}`）⇒ 空数组合法，本模块按"有记录才发"处理。

=================================================================
【层数从哪来 —— 配置真值，不自造】
  客户端 `_InitConfig`（proto#10）读的是 **`CData_GVETower`** 全表，
  按 `GetAll()` 收集后 `table.sort(by m_ID)`，第 i 行就是第 i 层：
      `m_TowerCfgList[i] = { m_ID, m_StageId, m_StageType, m_IsBigReward }`
  `_docs/muf_export/GVETower.json`：**27 行**，m_ID 恰好 1..27 连续，
  m_StageType 分布 {2:12, 1:9, 3:6}（1=普通/2=精英/3=Boss 推断，客户端
  `IsBigReward` 只认 `m_IsBigReward == "1"` 那 6 行）。
  ⇒ `GetMaxLayer()` 的上限 = **27**。本模块一切"最高层"都夹到 `[0, 27]`。

  `IsLayerUnlocked(layer)`（proto#41）：
      layer <= 1                    -> true
      layer <= min(GetMaxPassLayer()+1, GetMaxLayer())  -> true
      else false
  ⇒ 服务端只要把 `uiMaxPassLayer` 说对，客户端自己会把"下一层"点亮。

=================================================================
【服务端数据模型（存档见 union_state.tower()["soldier"]）】
    maxLayer                 已通关的最高层 = 下发成 uiMaxPassLayer
    myMaxLayerUsedSoldier    [{"uiSoldierId":n,"uiLevel":n}]（最高层用过的魔兵）
    status                   原样保留的历史块（旧档兼容；本模块只读 maxLayer）
  ★ 三层兜底：`status["uiMaxPassLayer"]` 也在（老档可能只写过 status），
    取 `max(maxLayer, status.uiMaxPassLayer)`，绝不因为换实现把玩家进度清零。

=================================================================
【诚实标注 —— 以下三项是推断】
  1. 魔兵塔**没有** CS 侧的"打一层"协议（31101~31106 全是 Get），
     真正的关卡是走主线的 10603/10605 战斗链。所以本模块只提供
     `on_stage_finish(stage_id)` 供 Lead 在 `handlers.h_stage_finish` 里回调，
     不发任何 op。这一点跟战术塔不同（那个有 30305/30307）。
  2. 排行 `uiMyRank` 单服单人恒为 1；世界榜/公会榜在本地服是同一份数据。
  3. `stContent.uiFirstPassTime` 没有配置真值，填"首次通关该层的时间戳"，
     客户端 proto#13 只读 `uiMaxPassLayer`，这个字段纯展示备用。

=================================================================
【推送】本模块 **无推送**：31101~31106 是纯查询，客户端拿到 SC 后自己
  `EventCenter.Broadcast(SoldierTowerDataRefresh / SoldierTowerRankRefresh)`
  （proto#20 / #21 / #22 末尾都有这行）。`pushes()` 保留为空实现，
  但**仍然 pop 清账**（阶段487 纪律：不 pop 就会累积）。

自检：python soldier_tower.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import proto2
import union_cfg
import union_state as us
from proto2 import w_sbeg, w_send
from sdp import T_SBEG, parse_struct

sys.stdout.reconfigure(encoding="utf-8")

# ---------------------------------------------------------------- op 表
# CS -> SC 全部 +1
OP_INIT_CS, OP_INIT_SC = 31101, 31102
OP_WORLDRANK_CS, OP_WORLDRANK_SC = 31103, 31104
OP_UNIONRANK_CS, OP_UNIONRANK_SC = 31105, 31106

# 功能解锁 id（fase_unlock / ProtoGameFunction 全表：Function_SoldierTower = 206）
FUNCTION_ID = 206

# 层数兜底（配置读不到时用；真值来自 GVETower 的 27 行）
DEFAULT_MAX_LAYER = int(os.environ.get("WOR_SOLDIER_TOWER_MAX_LAYER", "27") or 27)


# ---------------------------------------------------------------- CS 解析
def _top(cs):
    if not cs:
        return []
    try:
        fs, _ = parse_struct(cs)
    except Exception:  # noqa: BLE001
        return []
    if len(fs) == 1 and fs[0].typ == T_SBEG:
        return fs[0].value
    return fs


def _int(fields, tag, default=0):
    for f in fields:
        if f.tag == tag:
            try:
                return int(f.value)
            except (TypeError, ValueError, AttributeError):
                return default
    return default


# ---------------------------------------------------------------- 配置层
def tower_rows():
    """`GVETower` 27 行 -> [{layer, stageId, stageType, big}]，按 m_ID 升序。

    这就是客户端 `m_TowerCfgList` 的对应物：**下标即层号**（proto#10 里
    `m_TowerCfgList[i] = cfg`，i 从 1 开始）。
    """
    out = []
    for d in union_cfg.dicts("GVETower"):
        try:
            lid = int(d.get("m_ID") or 0)
        except (TypeError, ValueError):
            continue
        if not lid:
            continue
        out.append({"layer": lid,
                    "stageId": int(d.get("m_StageId") or 0),
                    "stageType": int(d.get("m_StageType") or 0),
                    "big": 1 if str(d.get("m_IsBigReward") or "").strip() == "1" else 0})
    out.sort(key=lambda r: r["layer"])
    return out


_CACHE = {}


def max_layer_cfg():
    """`GetMaxLayer()` 的上限 = `#m_TowerCfgList`（配置 27）；读不到用兜底。"""
    if "max" not in _CACHE:
        _CACHE["max"] = len(tower_rows()) or DEFAULT_MAX_LAYER
    return _CACHE["max"]


def _by_stage():
    if "stages" not in _CACHE:
        _CACHE["stages"] = {r["stageId"]: r for r in tower_rows() if r["stageId"]}
    return _CACHE["stages"]


def reload_cfg():
    _CACHE.clear()
    union_cfg.reload()


# ---------------------------------------------------------------- 状态引擎
def st():
    """`union_state.tower()["soldier"]` 的活引用。"""
    return us.tower()["soldier"]


def _int_of(v, default=0):
    try:
        return int(v or default)
    except (TypeError, ValueError):
        return default


def max_pass_layer():
    """已通关的最高层（下发成 `stStatus.uiMaxPassLayer`）。

    ★ 两层兜底：老档可能只写过 `status.uiMaxPassLayer`（本模块以前的形状），
      直接读 `maxLayer` 会把玩家进度清零 —— 那是最容易被发现的假 bug。
    ★ 夹到 `[0, max_layer_cfg()]`：超过 27 客户端 `GetLayerByStageId` 查不到配置。
    """
    s = st()
    legacy = _int_of((s.get("status") or {}).get("uiMaxPassLayer"), 0)
    cur = max(_int_of(s.get("maxLayer"), 0), legacy)
    return max(0, min(cur, max_layer_cfg()))


def set_max_pass_layer(layer):
    """写进度（幂等：只增不减）。返回是否真的变了。"""
    s = st()
    want = max(0, min(int(layer or 0), max_layer_cfg()))
    cur = max_pass_layer()
    if want <= cur:
        return False
    s["maxLayer"] = want
    s.setdefault("status", {})["uiMaxPassLayer"] = want
    us.mark()
    return True


def used_soldiers():
    """最高层用过的魔兵 `[{"uiSoldierId","uiLevel"}]`（下发成 vUsedSoldier / tag2）。

    本地服没有"魔兵实例"表（魔兵是道具型的），所以这份数据由 GM/战斗链写入
    `union_state.tower()["soldier"]["myMaxLayerUsedSoldier"]`；没有就发空
    —— 客户端 proto#15 有 `or {}` 兜底，空数组安全。
    """
    out = []
    for x in (st().get("myMaxLayerUsedSoldier") or []):
        if not isinstance(x, dict):
            continue
        sid = _int_of(x.get("uiSoldierId"), 0)
        if not sid:
            continue
        out.append({"uiSoldierId": sid, "uiLevel": max(0, _int_of(x.get("uiLevel"), 1))})
    return out


def first_pass_time():
    """最高层的首次通关时间（`stContent.uiFirstPassTime`，纯展示）。"""
    return _int_of(st().get("firstPassTime"), 0)


def on_stage_finish(stage_id, now=None):
    """魔兵塔关卡通关的**唯一入口**（给 `handlers.h_stage_finish` 回调）。

    返回被推进的层 dict；`stage_id` 不是魔兵塔关卡就返回 None（**不报错** ——
    主线关卡天天走到这里）。幂等：重复打同一关不会把层号推上去两次。

    ★ 为什么不在这里"打一层"发 op：31101~31106 全是查询协议，魔兵塔没有
      CS 侧的战斗 op（见模块头"诚实标注 1"）。层号只是主线的副产物。
    """
    row = _by_stage().get(int(stage_id or 0))
    if not row:
        return None
    s = st()
    advanced = set_max_pass_layer(row["layer"])
    if not _int_of(s.get("firstPassTime"), 0):
        s["firstPassTime"] = int(now if now is not None else us.now())
        us.mark()
    return {"layer": row["layer"], "stageId": row["stageId"],
            "stageType": row["stageType"], "advanced": advanced,
            "maxPassLayer": max_pass_layer()}


# ---------------------------------------------------------------- SC 构造
def status_fields():
    """`CmdSoldierTowerStatus` 的字段体。

    ★ `force0`：值 0 也必须写进字节。理由见模块头 —— 客户端
      `_RefreshDisplayStatus` 裸比较 `status.uiMaxLayer <= 0`，
      缺字段/缺值都是 nil，`0 < nil` 会抛错并把整个面板初始化吞掉。
    """
    return {"uiMaxPassLayer": proto2.force0(max_pass_layer())}


def sc_init():
    """`31102`：只有 `stStatus(tag0)`。"""
    return proto2.enc_wrap(OP_INIT_SC, {"stStatus": status_fields()})


def _brief_raw(soldier):
    """一个 `CmdSoldierBriefData` 元素的原样字节（含内层 SBeg/SEnd）。

    `vUsedSoldier` / `vMyMaxLayerUsedSoldier` 的元素类型在 proto2 里是 `tc=None`，
    给 dict 会被 `_enc_guessed_vec` 猜成 `CmdIDNum`（iID/iNum/iParam）——
    客户端读 `uiSoldierId` 会拿到 nil。所以这里手工构造权威字节。
    """
    return (w_sbeg(0)
            + proto2.enc_struct("CmdSoldierBriefData", soldier)
            + w_send(0))


def _rank_unit(my=False):
    """`CmdSoldierTowerRankUnit` 的一行。

    字段名以 `proto2.struct_fields` 为准（8 个，注意 `uiCountryId`）：
        stRole(0) stContent(7) 是嵌套结构，其余全是标量。
    标量一律 `force0`：proto#13/#14 直接 `tostring(rankData.uiLevel)`、
    `SetPlayerIconData{ level = uiLevel }`，nil 会一路传到 UI 层。
    """
    row = {
        "stRole": {"iZoneId": us.my_zone(), "iUid": us.my_uid()},
        "uiFaceId": proto2.force0(0),
        "uiFaceFrameId": proto2.force0(0),
        "uiLevel": proto2.force0(us.my_level()),
        "uiCountryId": proto2.force0(0),
        "sName": us.my_name(),
    }
    content = {
        "uiMaxPassLayer": proto2.force0(max_pass_layer()),
        # tag2（tag1 不存在，见模块头）
        "uiFirstPassTime": proto2.force0(first_pass_time()),
    }
    solds = used_soldiers()
    if solds:
        content["vUsedSoldier"] = [{"__raw": _brief_raw(x)} for x in solds]
    row["stContent"] = content
    return row


def sc_world_rank():
    """`31104`：vRankList(tag0) / uiMyRank(tag1) / vMyMaxLayerUsedSoldier(tag2)。"""
    vals = {"vRankList": [_rank_unit()],
            "uiMyRank": proto2.force0(1)}
    solds = used_soldiers()
    if solds:
        vals["vMyMaxLayerUsedSoldier"] = [{"__raw": _brief_raw(x)} for x in solds]
    return proto2.enc_wrap(OP_WORLDRANK_SC, vals)


def sc_union_rank():
    """`31106`：vRankList(tag0) / uiMyRank(tag1)。**
    没有** tag2 —— 与 31104 差一个字段，别照抄。"""
    return proto2.enc_wrap(OP_UNIONRANK_SC, {
        "vRankList": [_rank_unit()],
        "uiMyRank": proto2.force0(1),
    })


# ---------------------------------------------------------------- handlers
def h_init(ctx):
    """31101 -> 31102：只发 `stStatus`。

    这一条是**入口能否打开**的闸门（`HasInitStatus()`，见模块头 ①）。
    """
    layer = max_pass_layer()
    ctx["soldier_tower"] = None          # 纯查询，无推送；键保留以便 pushes 统一 pop
    return (sc_init(), "SoldierTower_GetInit_SC(uiMaxPassLayer=%d 上限%d 魔兵%d件)"
            % (layer, max_layer_cfg(), len(used_soldiers())))


def h_world_rank(ctx):
    """31103 -> 31104：世界榜（本地服只有自己）。"""
    ctx["soldier_tower"] = None
    return (sc_world_rank(), "SoldierTower_GetWorldRank_SC(1行 层%d)" % max_pass_layer())


def h_union_rank(ctx):
    """31105 -> 31106：公会榜。

    客户端 proto#18 在**没有公会**时压根不发这个 CS（`IsHaveUnion` 先判），
    所以走到这里说明有公会；单人服仍只回自己一条。
    """
    ctx["soldier_tower"] = None
    return (sc_union_rank(), "SoldierTower_GetUnionRank_SC(1行 层%d)" % max_pass_layer())


def pushes(op, ctx):
    """本模块**没有推送**（三个 op 都是纯查询，客户端自己广播刷新事件）。

    但**仍然必须 pop 清账** —— `ctx` 是整条连接复用的同一个 dict
    （handlers.post_push 注释里那段 12 万条重复包的历史），
    任何本模块的键留在这里，下一个 op 还会看见它。
    """
    ctx.pop("soldier_tower", None)
    ctx.pop("soldier_tower_fail", None)
    return []


HANDLERS = {
    OP_INIT_CS: h_init,
    OP_WORLDRANK_CS: h_world_rank,
    OP_UNIONRANK_CS: h_union_rank,
}


# ---------------------------------------------------------------- 自检
def _proto_all(op):
    """从 `_docs/proto_all.json` 取 (name, [(tag, name), ...]) —— 协议真值。"""
    import io
    import json
    p = os.environ.get("WOR_PROTO_ALL", r"D:\Yx\WOR\_docs\proto_all.json")
    try:
        d = json.load(io.open(p, encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        print("[soldier_tower] 读 proto_all 失败: %r" % (e,))
        return None, []
    e = d.get(str(op)) or {}
    return e.get("name"), [(f["tag"], f["name"]) for f in (e.get("fields") or [])]


def _selftest():
    import tempfile
    import state as _state
    import sdp

    fails = []
    real = _state.SAVE_PATH
    tmp = tempfile.mkdtemp(prefix="s500_sol_")
    try:
        _state.SAVE_PATH = os.path.join(tmp, "save.json")
        try:
            import gamedata
            gamedata._D = None
        except Exception:  # noqa: BLE001
            pass
        reload_cfg()

        print("① 配置真值：GVETower 27 层，m_ID 1..27 连续（下标即层号）")
        rows = tower_rows()
        print("   行数 %d，层号 %s..%s，Boss 层（m_IsBigReward=1）%d 个"
              % (len(rows), rows[0]["layer"] if rows else "-",
                 rows[-1]["layer"] if rows else "-",
                 sum(r["big"] for r in rows)))
        if len(rows) != 27:
            fails.append("GVETower 行数 %d != 27" % len(rows))
        if [r["layer"] for r in rows] != list(range(1, len(rows) + 1)):
            fails.append("GVETower.m_ID 不是 1..N 连续")
        print("   GetMaxLayer() 上限 = %d（= #m_TowerCfgList）" % max_layer_cfg())
        if max_layer_cfg() != len(rows):
            fails.append("max_layer_cfg 与配置行数不一致")

        print()
        print("② 31102 字段 tag 与 proto_all.json / proto2 一致")
        name, want = _proto_all(OP_INIT_SC)
        print("   proto_all: %s -> %s" % (name, want))
        if want != [(0, "stStatus")]:
            fails.append("31102 字段与 proto_all 不一致: %s" % (want,))
        sp = proto2.sc_spec(OP_INIT_SC) or {}
        got = [(f["tag"], f["name"]) for f in (sp.get("fields") or [])]
        if got != [(0, "stStatus")]:
            fails.append("31102 proto2 侧字段不一致: %s" % (got,))
        sf = [(f["tag"], f["name"]) for f in (proto2.struct_fields("CmdSoldierTowerStatus") or [])]
        print("   CmdSoldierTowerStatus -> %s" % (sf,))
        if sf != [(0, "uiMaxPassLayer")]:
            fails.append("CmdSoldierTowerStatus 字段不一致: %s" % (sf,))
        for st_name, want2 in (
                ("CmdSoldierTowerRankUnit",
                 [(0, "stRole"), (1, "uiFaceId"), (2, "uiFaceFrameId"), (3, "uiLevel"),
                  (4, "uiCountryId"), (5, "sName"), (6, "sUnionBanner"), (7, "stContent")]),
                ("CmdSoldierTowerRankContent",
                 [(0, "uiMaxPassLayer"), (2, "uiFirstPassTime"), (3, "vUsedSoldier")]),
                ("CmdSoldierBriefData",
                 [(0, "uiSoldierId"), (1, "uiLevel")])):
            g2 = [(f["tag"], f["name"]) for f in (proto2.struct_fields(st_name) or [])]
            print("   %-26s %s" % (st_name, g2))
            if g2 != want2:
                fails.append("%s 字段不一致: %s" % (st_name, g2))
        print("   ★ CmdSoldierTowerRankContent 的 tag 是 0/2/3（tag1 不存在），按顺序当 tag 会写坏")

        print()
        print("③ 31102 字节：force0 让 0 也写进字节 + 能被 sdp 完整解析")
        body = sc_init()
        fs, used = sdp.parse_struct(body)
        print("   %dB 解析 %d/%d  字节 %s" % (len(body), used, len(body), body.hex(" ")))
        if used != len(body):
            fails.append("31102 解析长度不符 %d/%d" % (used, len(body)))
        # 剥两层 SBeg：外层(tag0) -> stStatus(tag0) -> uiMaxPassLayer(tag0)
        top = fs[0].value if fs and fs[0].typ == T_SBEG else fs
        stf = next((f for f in top if f.tag == 0), None)
        inner = stf.value if stf is not None and getattr(stf, "typ", None) == T_SBEG else []
        itags = [f.tag for f in inner]
        print("   stStatus 内层 tag %s（必须含 0）" % itags)
        if 0 not in itags:
            fails.append("stStatus.uiMaxPassLayer 没写进字节（客户端 0<nil 会抛错）")
        # 0 也要占字节：空档位（maxPassLayer=0）下字节长度必须是 6 而不是 4
        if max_pass_layer() == 0 and len(body) != 6:
            fails.append("uiMaxPassLayer=0 时字节 %d != 6（force0 没生效）" % len(body))

        print()
        print("④ 层号夹取：写超上限也不会越界（客户端 GetLayerByStageId 查不到配置）")
        mx = max_layer_cfg()
        set_max_pass_layer(mx + 99)
        print("   写 %d -> max_pass_layer()=%d（上限 %d）" % (mx + 99, max_pass_layer(), mx))
        if max_pass_layer() != mx:
            fails.append("层号没夹到上限: %d" % max_pass_layer())
        # 幂等：再写一次更小的值不能降
        if set_max_pass_layer(3):
            fails.append("set_max_pass_layer 允许降级")
        if max_pass_layer() != mx:
            fails.append("进度被降级了: %d" % max_pass_layer())

        print()
        print("⑤ on_stage_finish：认魔兵塔关卡、拒主线关卡、幂等")
        st()["maxLayer"] = 0                       # 先归零，否则下面的推进测不出来
        st().setdefault("status", {})["uiMaxPassLayer"] = 0
        us.mark()
        row = rows[6] if len(rows) > 6 else rows[-1]
        r1 = on_stage_finish(row["stageId"])
        r2 = on_stage_finish(row["stageId"])
        print("   第%d层 stage%s -> advanced=%s maxPassLayer=%s；再打一次 advanced=%s"
              % (row["layer"], row["stageId"], r1 and r1["advanced"],
                 r1 and r1["maxPassLayer"], r2 and r2["advanced"]))
        if not r1 or r1["layer"] != row["layer"]:
            fails.append("on_stage_finish 没认魔兵塔关卡 %s" % row["stageId"])
        if not (r1 and r1["advanced"]):
            fails.append("首次打通没有推进层号（maxPassLayer 还是 %d）" % max_pass_layer())
        if r1 and r1["maxPassLayer"] != row["layer"]:
            fails.append("推进后 maxPassLayer %d != 层号 %d"
                         % (r1["maxPassLayer"], row["layer"]))
        if r2 and r2["advanced"]:
            fails.append("重复打同一关又把层号推了一次")
        if on_stage_finish(1001003) is not None:
            fails.append("主线关卡 1001003 被魔兵塔认了")
        # GVETower 的 stageId 与 GVEStage 不是一张表 —— 这条要留个断言防以后混用
        gs = {int(d.get("m_StageId") or 0) for d in union_cfg.dicts("GVEStage")}
        overlap = set(_by_stage()) & gs
        print("   GVETower stageId 与 GVEStage 交集 %d 个（应为 0，两张表不是一张）"
              % len(overlap))
        if overlap:
            fails.append("GVETower 与 GVEStage 的 stageId 重了，层→关映射要用哪张需重查")

        print()
        print("⑥ 31104 / 31106 字节 + vUsedSoldier 用 __raw（不是猜的 CmdIDNum）")
        s = st()
        s["myMaxLayerUsedSoldier"] = [{"uiSoldierId": 12, "uiLevel": 30},
                                      {"uiSoldierId": 15, "uiLevel": 8}]
        us.mark()
        w = sc_world_rank()
        fw, uw = sdp.parse_struct(w)
        print("   31104 %dB 解析 %d/%d" % (len(w), uw, len(w)))
        if uw != len(w):
            fails.append("31104 解析不完整 %d/%d" % (uw, len(w)))
        u = sc_union_rank()
        fu, uu = sdp.parse_struct(u)
        print("   31106 %dB 解析 %d/%d" % (len(u), uu, len(u)))
        if uu != len(u):
            fails.append("31106 解析不完整 %d/%d" % (uu, len(u)))
        topw = fw[0].value if fw and fw[0].typ == T_SBEG else fw
        wtags = sorted({f.tag for f in topw})
        print("   31104 顶层 tag %s（应为 [0,1,2]）" % wtags)
        if wtags != [0, 1, 2]:
            fails.append("31104 字段不全: %s" % wtags)
        topu = fu[0].value if fu and fu[0].typ == T_SBEG else fu
        utags = sorted({f.tag for f in topu})
        print("   31106 顶层 tag %s（应为 [0,1]，**没有** tag2）" % utags)
        if utags != [0, 1]:
            fails.append("31106 字段不对（31104 有 tag2、31106 没有）: %s" % utags)
        # 元素字节必须是 CmdSoldierBriefData 形态：tag0/tag1 各一个 Pos
        el = _brief_raw({"uiSoldierId": 12, "uiLevel": 30})
        fs_el, used_el = sdp.parse_struct(el)
        e_in = fs_el[0].value if fs_el and fs_el[0].typ == T_SBEG else fs_el
        print("   元素字节 %s -> 内层 tag %s" % (el.hex(" "), [f.tag for f in e_in]))
        if [f.tag for f in e_in] != [0, 1]:
            fails.append("vUsedSoldier 元素不是 CmdSoldierBriefData 形态")
        if used_el != len(el):
            fails.append("元素字节解析不完整")

        print()
        print("⑦ stContent 的 tag 必须落到 0/2（不是 0/1）")
        unit = _rank_unit()
        print("   stContent = %s" % unit["stContent"])
        sp_unit = proto2.enc_struct("CmdSoldierTowerRankUnit", unit)
        # 直接解析单元素：外层 SBeg(0) + 内容
        fb, ub = sdp.parse_struct(w_sbeg(0) + sp_unit + w_send(0))
        b_in = fb[0].value if fb and fb[0].typ == T_SBEG else fb
        c = next((f for f in b_in if f.tag == 7), None)
        c_in = c.value if c is not None and getattr(c, "typ", None) == T_SBEG else []
        ctags = sorted({f.tag for f in c_in})
        print("   stContent 内层 tag %s（应为 [0, 2] 或 [0, 2, 3]）" % ctags)
        if 0 not in ctags or 2 not in ctags:
            fails.append("stContent tag 不对: %s" % ctags)
        if 1 in ctags:
            fails.append("stContent 写到了 tag1（该 tag 不存在）: %s" % ctags)

        print()
        print("⑧ handlers 契约 + pushes 幂等（第二次必须 0 条）")
        ctx = {"cs": b""}
        b, label = h_init(ctx)
        print("   h_init -> %s（%dB）" % (label, len(b)))
        if not isinstance(b, bytes):
            fails.append("h_init 没返回 bytes")
        o1 = pushes(OP_INIT_CS, ctx)
        o2 = pushes(OP_INIT_CS, ctx)
        print("   pushes 两次 -> %d / %d 条（本模块无推送，都应为 0）" % (len(o1), len(o2)))
        if o1 or o2:
            fails.append("pushes 产出了推送（本模块三个 op 都是纯查询）")
        leftover = [k for k in ctx if k.startswith("soldier_tower")]
        print("   ctx 残留键 %s（必须空）" % leftover)
        if leftover:
            fails.append("pushes 没清账，ctx 残留 %s" % leftover)
        for _h, _op in ((h_world_rank, OP_WORLDRANK_CS), (h_union_rank, OP_UNIONRANK_CS)):
            _c = {"cs": b""}
            _b, _l = _h(_c)
            print("   %s" % _l)
            if not isinstance(_b, bytes):
                fails.append("%s 没返回 bytes" % _l)
            if pushes(_op, _c):
                fails.append("%s 之后 pushes 非空" % _l)

        print()
        print("⑨ 老档兼容：只写过 status.uiMaxPassLayer 的存档不能把进度清零")
        s = st()
        s["maxLayer"] = 0
        s["status"] = {"uiMaxPassLayer": 11}
        us.mark()
        print("   maxLayer=0 / status.uiMaxPassLayer=11 -> max_pass_layer()=%d"
              % max_pass_layer())
        if max_pass_layer() != 11:
            fails.append("老档进度被清零了: %d" % max_pass_layer())

    finally:
        reload_cfg()
        try:
            import gamedata
            gamedata._D = None
        except Exception:  # noqa: BLE001
            pass
        _state.SAVE_PATH = real

    print()
    if fails:
        print("自检失败 %d 项：" % len(fails))
        for f in fails:
            print("   - %s" % f)
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(_selftest())
