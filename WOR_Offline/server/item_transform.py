# -*- coding: utf-8 -*-
"""道具合成/分解协议层（阶段536）—— 10311 / 10312。

=================================================================
【为什么这个模块必须存在：万神殿「升不动」的最后一块拼图】
=================================================================
`BeastAttrLevelUp` 的消耗是三段递进的（`m_Consume` 列，逐级验过）：

    lv  1..20   11001 ×2..8       ← 真档有 999，够
    lv 21..40   11002 ×10..76     ← 真档有 999，够
    lv 41..80   11003 ×8..86      ← **真档只有 999，四条属性共需 1880×4**

那 11003 从哪来？**不是掉落，是合成**。`CData_ItemSynthesis` 12 行：

    11002  =  11001 × 4   + 金币 2500
    11003  =  11002 × 4   + 金币 2500
    （11012/11013、11022/11023、11032/11033 同构，四条属性各一条链）

⇒ 玩家升到 41 级之后，界面上「升级」按钮变灰，**正确操作是去合成 11003**。
  而合成这条链（10311/10312）**服务端从来没接过** —— 它一直落到
  `dualsrv_spawn` 末尾的「未知 op 按 id+1 回空 SC」兜底：
      10311 Cmd_Item_Transform_CS -> 10312 `70 80`
  客户端 `ItemData#main/88`（10312 的 handler）把 SC 解包后：
      空 SC ⇒ vGetItem 为 nil ⇒ 走 `table.insert(nil, ...)` 分支
      ⇒ 抛错被 pcall 吞掉 ⇒ **本地不落地**
  于是：合成按钮点了没反应、材料不减少、产物不增加 ⇒ 11003 永远拿不到
  ⇒ 万神殿 41 级之后永远升不动。

**这就是「万神殿不能升级」的第三层、也是最后一层根因。**

=================================================================
【权威字段表（`_docs/proto2.json` / `proto_all.json` 双向核对）】
=================================================================
    10311 Cmd_Item_Transform_CS  {iItemId t0:8, iNum t1:8, iOpType t2:8}
    10312 Cmd_Item_Transform_SC  {iItemId t0:8, vGetItem t1:vec:CmdIDNum}

    iOpType：`ItemData#main/86 IsItemTransformUnlocked(itemId, opType)` 里
        `R2 == 1`  -> 读 `m_SynthesisUnlock`   ⇒ **1 = 合成**
        `R2 == 2`  -> 读 `m_DecomposeUnlock`   ⇒ **2 = 分解**
        （其它值两个分支都不进 ⇒ 解锁判定为假）
    iNum：本次**操作几次**（每次消耗一整套 `m_SynthesisNeed`），不是材料总量。
        证据：`Form_ItemFusion` / `Form_DeityBeastItemFusion` 的滑块给的是次数；
        `ItemData.BatchCompositeMaxItemCount` 是次数上限。

    `m_SynthesisNeed`  形态 `"11001,4"`（单个），`m_SynthesisCost` 形态 `"1,2500;"`
    `m_DecomposeResult` 形态 `"11001,2"`（分解得到），成本同构。

=================================================================
【解锁判定的两层（客户端会自己先拦，服务端必须一致）】
=================================================================
    ① `Function_ItemTransform`（=83）必须解锁
       → 与万神殿本体（58）一样走**活动 34**，见 `func_unlock.SKIN_FUNC_IDS` 那段
         的同类说明；本模块在 `EXTRA_FUNC_IDS` 里把它交给 func_unlock。
    ② `m_SynthesisUnlock` 里每一段 `[type, param]`：
         `type == 0` 恒真（占位段）
         `type == 2` 要求 `mtStageData:IsStagePass(param)` —— **关卡通过**
       实测 11002 的 `m_SynthesisUnlock = "0,9001004;0,9107005"`
       ⇒ 两段都是 type=0 ⇒ **恒真**，不需要任何关卡进度。
       所以本服只要把 83 号功能开出来，合成就能用。

=================================================================
【扣费与发货】
    · 合成：扣 `m_SynthesisNeed` × iNum + `m_SynthesisCost` × iNum
           发 `m_ItemID` × iNum
    · 分解：扣 `m_ItemID` × iNum + `m_DecomposeCost` × iNum
           发 `m_DecomposeResult` × iNum
    · 全够才扣（先查后扣），不够就**一个字节都不动**并回真实数量
      —— 与 `hero_growth` / `equip_sys` 同一口径。

【开关】WOR_ITEM_TRANSFORM=0 关掉（回落旧兜底，对照实验）

【自检】 python item_transform.py
"""
import io
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
sys.stdout.reconfigure(encoding="utf-8")

import gamedata  # noqa: E402
import proto2   # noqa: E402
import cfg469   # [阶段538] 碎片合成读 Item.m_ComboNum / m_ComboItem
from sdp import T_POS, T_SBEG, T_VEC, parse_struct  # noqa: E402

OP_TRANSFORM = 10311
SC_TRANSFORM = 10312

OP_SYNTHESIS = 1
OP_DECOMPOSE = 2

_ROOT = os.path.dirname(os.path.dirname(_HERE))
_CFG = os.environ.get("WOR_MUF_SYNTHESIS",
                      os.path.join(_ROOT, "_docs", "muf_export",
                                   "ItemSynthesis.json"))

# 合成入口的功能 id（`sdplua/ProtoGameFunction` @0088：Function_ItemTransform = 83）
FUNC_ITEM_TRANSFORM = 83

_CACHE = {}


def enabled():
    return os.environ.get("WOR_ITEM_TRANSFORM", "1").strip().lower() not in (
        "0", "off", "false", "no", "")


def _int(v, d=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return d


def _pairs(s, sep=";"):
    """`"11001,4"` 或 `"1,2500;"` -> [(id, num)]。空段/坏段跳过。

    ★ 两个分隔符的语义不同，**不能共用一个**：
        `m_SynthesisNeed` / `m_DecomposeResult` 是 **单段** `"11001,4"`
            （没有尾分隔符，也没有多段）
        `m_SynthesisCost` / `m_DecomposeCost` / `*Unlock` 是 **多段** `"1,2500;"`
            （段间 `;`，末段带一个尾 `;`）
      所以 need/result 走 sep=","（`_pairs(s, ",")` 会把 `"11001,4"` 解成
      [(11001,4)]），cost/unlock 走 sep=";"。
      第一版把 need 也按 `;` 切 ⇒ 整段 `"11001,4"` 没被切、又被 `len(parts)<2`
      判成坏段 ⇒ 返回 [] ⇒ 全部道具都"不可合成"。这是本模块唯一的坑。
    """
    s = str(s or "").strip()
    if not s:
        return []
    if sep == ",":
        # 单段形态：整串就是 `id,num`。允许多段时按 `;` 先切再逐段 `,`。
        segs = [x for x in s.split(";") if x.strip()]
    else:
        segs = s.split(sep)
    out = []
    for seg in segs:
        seg = seg.strip()
        if not seg:
            continue
        parts = seg.split(",")
        if len(parts) < 2:
            continue
        a, b = _int(parts[0]), _int(parts[1])
        if a > 0 and b > 0:
            out.append((a, b))
    return out


def _table():
    """CData_ItemSynthesis 全量（12 行），主键 m_ItemID。"""
    if "t" in _CACHE:
        return _CACHE["t"]
    rows = {}
    try:
        with io.open(_CFG, encoding="utf-8") as f:
            d = json.load(f)
        hdr = d.get("hdr") or []
        for r in (d.get("rows") or []):
            row = dict(zip(hdr, r))
            iid = _int(row.get("m_ItemID"))
            if iid <= 0:
                continue
            rows[iid] = {
                "itemId": iid,
                "need": _pairs(row.get("m_SynthesisNeed"), ","),
                "synthCost": _pairs(row.get("m_SynthesisCost"), ";"),
                "decompResult": _pairs(row.get("m_DecomposeResult"), ","),
                "decompCost": _pairs(row.get("m_DecomposeCost"), ";"),
                "synthUnlock": _pairs(row.get("m_SynthesisUnlock"), ";"),
                "decompUnlock": _pairs(row.get("m_DecomposeUnlock"), ";"),
            }
    except Exception as e:  # noqa: BLE001
        print("[item_transform] 读 %s 失败: %s" % (_CFG, e), file=sys.stderr)
    _CACHE["t"] = rows
    return rows


def row(item_id):
    return _table().get(_int(item_id))


def can_synthesize(item_id):
    r = row(item_id)
    return bool(r and r["need"])


def can_decompose(item_id):
    r = row(item_id)
    return bool(r and r["decompResult"])


def synthesis_chain(target_id, have=None, max_depth=8):
    """把「从现有材料合成 target 还缺多少」算出来（GM 备料/提示用）。

    返回 [{"itemId","need","have","lack","makeFrom"}...]，从底层到顶层。
    只处理**单级链**（本表最深两级：11001→11002→11003），不做通用求解器
    —— 这张表 12 行、链长恒为 3，写求解器是浪费。
    """
    chain = []
    cur = _int(target_id)
    depth = 0
    while cur and depth < max_depth:
        r = row(cur)
        if not r or not r["need"]:
            break
        src_id, src_num = r["need"][0]
        chain.append({"itemId": cur, "makeFrom": src_id, "perUnit": src_num,
                      "cost": r["synthCost"]})
        cur = src_id
        depth += 1
    return list(reversed(chain))


# ---------------------------------------------------------------- 结算
def _snapshot():
    return dict(gamedata.items() or {})


def _note(ctx, before):
    """材料增减登记进 ctx["item_transform_push"]（消费方 pushes）。"""
    if not isinstance(ctx, dict) or not before:
        return
    deltas = []
    now = gamedata.items() or {}
    for k, v in now.items():
        d = _int(v) - _int(before.get(k, 0))
        if d:
            deltas.append((_int(k), d))
    for k, old in before.items():
        if str(k) not in now and _int(old):
            deltas.append((_int(k), -_int(old)))
    if deltas:
        ctx.setdefault("item_transform_push", {}).setdefault(
            "items", []).extend(deltas)


def _can_pay(costs):
    """全够返回 (True, [])；否则 (False, [(id, need, have)])。"""
    lack = []
    for iid, num in costs:
        have = gamedata.item_count(iid)
        if have < num:
            lack.append((iid, num, have))
    return (not lack), lack


def _pay(costs):
    for iid, num in costs:
        gamedata.spend_item(iid, num)


def _scale(pairs, times):
    return [(i, n * times) for i, n in pairs]


# ---------------------------------------------------------------- 10311
def h_transform(ctx):
    """10311 -> 10312。`iOpType` 1=合成 / 2=分解。"""
    top = []
    try:
        fs, _ = parse_struct(ctx.get("cs") or b"")
        top = fs[0].value if (len(fs) == 1 and fs[0].typ == T_SBEG) else fs
    except Exception:  # noqa: BLE001
        top = []
    iid = 0
    times = 0
    op = 0
    for f in top:
        if f.typ != T_POS:
            continue
        if f.tag == 0:
            iid = int(f.value)
        elif f.tag == 1:
            times = int(f.value)
        elif f.tag == 2:
            op = int(f.value)

    if not enabled():
        return (_sc(iid, []), "Item_Transform_SC(模块已关)")

    r = row(iid)
    if not r:
        return (_sc(iid, []), "Item_Transform_SC(%d 不在合成表里)" % iid)
    if times <= 0:
        times = 1

    if op == OP_SYNTHESIS:
        if not r["need"]:
            return (_sc(iid, []), "Item_Transform_SC(%d 是合成链底层，不能再合成)" % iid)
        costs = _scale(r["need"], times) + _scale(r["synthCost"], times)
        ok, lack = _can_pay(costs)
        if not ok:
            miss = ",".join("%d×%d(有%d)" % (i, n, h) for i, n, h in lack)
            return (_sc(iid, []),
                    "Item_Transform_SC(合成 %d×%d 材料不足：%s)" % (iid, times, miss))
        before = _snapshot()
        _pay(costs)
        got = [(iid, times)]
        for gid, gnum in got:
            gamedata.add_item(gid, gnum)
        _note(ctx, before)
        return (_sc(iid, got),
                "Item_Transform_SC(合成 %d×%d 耗 %s)"
                % (iid, times, {i: n for i, n in costs}))

    if op == OP_DECOMPOSE:
        if not r["decompResult"]:
            return (_sc(iid, []), "Item_Transform_SC(%d 不可分解)" % iid)
        costs = [(iid, times)] + _scale(r["decompCost"], times)
        ok, lack = _can_pay(costs)
        if not ok:
            miss = ",".join("%d×%d(有%d)" % (i, n, h) for i, n, h in lack)
            return (_sc(iid, []),
                    "Item_Transform_SC(分解 %d×%d 材料不足：%s)" % (iid, times, miss))
        before = _snapshot()
        _pay(costs)
        got = _scale(r["decompResult"], times)
        for gid, gnum in got:
            gamedata.add_item(gid, gnum)
        _note(ctx, before)
        return (_sc(iid, got),
                "Item_Transform_SC(分解 %d×%d 得 %s)"
                % (iid, times, {i: n for i, n in got}))

    return (_sc(iid, []), "Item_Transform_SC(iOpType=%d 非法，只认 1合成/2分解)" % op)


def _sc(item_id, got):
    return proto2.enc_wrap(SC_TRANSFORM, {
        "iItemId": int(item_id),
        "vGetItem": [{"iID": int(i), "iNum": int(n)} for i, n in (got or [])],
    })


# ---------------------------------------------------------------- 10313 / 10329
# ★ [阶段538] 「部分物品无法使用」的另一半：碎片合成族零 handler。
#   `Form_ItemUse.OnUseClicked`(main/9) 对 ItemFragment 走
#     `mtItemData:SendMessage_Item_Composite(iCostItem, times)` → 10313
#   批量入口 `SendMessage_Item_BatchComposite` → 10329，字段是
#     vec<CmdIDNum>{iID=iCostItem, iNum=iComposeTimes}
#   两个 SC 的客户端 handler 都只 `ShowItemRewrad(vGetItem)`，
#   **不改本地数量** ⇒ 服务端必须扣碎片 + 发产物 + 推 20007/20055。
#   真值来自 Item.json 的 `m_ComboNum` / `m_ComboItem`（cfg469.item_combo），
#   与客户端 `GetFragmentComposeTimes` 同一个口径：
#     times = floor(ItemNum / m_ComboNum)，产物 ×times。
OP_COMPOSITE = 10313
SC_COMPOSITE = 10314
OP_COMPOSITE_BATCH = 10329
SC_COMPOSITE_BATCH = 10330


def _compose_one(iid, times, ctx):
    """合成一种碎片，返回 (got, label)；失败 got=[]（不动存档）。"""
    if not enabled():
        return [], "模块已关"
    iid, times = int(iid), int(times or 0)
    if times <= 0:
        times = 1
    need, results = cfg469.item_combo(iid)
    if not need:
        return [], "%d 不是碎片（m_ComboNum/ComboItem 为空）" % iid
    costs = [(iid, need * times)]
    ok, lack = _can_pay(costs)
    if not ok:
        return [], "%d×%d 碎片不足(%s)" % (
            iid, need * times,
            ",".join("%d需%d有%d" % x for x in lack))
    before = _snapshot()
    _pay(costs)
    got = [(gid, gnum * times) for gid, gnum in results]
    for gid, gnum in got:
        gamedata.add_item(gid, gnum)
    _note(ctx, before)
    return got, "%d×%d -> %s" % (iid, times, got)


def h_composite(ctx):
    """10313 -> 10314。CS {iCostItem(tag0), iComposeTimes(tag1)}"""
    top = []
    try:
        fs, _ = parse_struct(ctx.get("cs") or b"")
        top = fs[0].value if (len(fs) == 1 and fs[0].typ == T_SBEG) else fs
    except Exception:  # noqa: BLE001
        top = []
    iid = times = 0
    for f in top:
        if f.typ == T_POS:
            if f.tag == 0:
                iid = int(f.value)
            elif f.tag == 1:
                times = int(f.value)
    got, why = _compose_one(iid, times, ctx)
    return (proto2.enc_wrap(SC_COMPOSITE,
                            {"vGetItem": [{"iID": g, "iNum": n} for g, n in got]}),
            "Item_CompositeItem_SC(%s)" % why)


def h_composite_batch(ctx):
    """10329 -> 10330。CS {vCost: vec<CmdIDNum>}，逐条独立结算。"""
    top = []
    try:
        fs, _ = parse_struct(ctx.get("cs") or b"")
        top = fs[0].value if (len(fs) == 1 and fs[0].typ == T_SBEG) else fs
    except Exception:  # noqa: BLE001
        top = []
    elems = []
    for f in top:
        if f.tag != 0 or f.typ != T_VEC:
            continue
        _cnt, sub = f.value
        for x in sub:
            iid = times = 0
            if x.typ == T_SBEG:
                for g in (x.value or []):
                    if g.typ == T_POS:
                        if g.tag == 0:
                            iid = int(g.value)
                        elif g.tag == 1:
                            times = int(g.value)
            elif x.typ == T_POS:
                iid = int(x.value)
            if iid:
                elems.append((iid, times))
    got_all, notes = [], []
    for iid, times in elems:
        got, why = _compose_one(iid, times, ctx)
        got_all.extend(got)
        notes.append(why)
    return (proto2.enc_wrap(SC_COMPOSITE_BATCH,
                            {"vRewards": [{"iID": g, "iNum": n}
                                          for g, n in got_all]}),
            "Item_CompositeItemBatch_SC(%d 条：%s)"
            % (len(elems), ";".join(notes[:4])))


# ---------------------------------------------------------------- 10309 / 10305 / 10307 / 10315
# ★ [阶段538] 物品族最后 4 个零 handler 的 op。客户端都有定义，落到
#   「id+1 回空 SC」兜底时状态机停在原地 ⇒ 点了没反应。
#   · 10309 水晶合成：真值在 CData_Crystal（实测 1 行：
#       15010 = 14010×10 + 金币 2000），按 iNum 次结算。
#   · 10305 售卖：`Item.m_SellPrice` 全库只有 1 行有值，无价的明确拒绝
#       （**不删玩家东西**），回合法空 vItem，不造假经济。
#   · 10307 购买 / 10315 消耗英雄：本服没有对应的商店/喂养配置真值，
#       回合法 SC 让状态机推进，但不动档（避免凭空造物或误删英雄）。
OP_COMPOUND = 10309
SC_COMPOUND = 10310
OP_SELL = 10305
SC_SELL = 10306
OP_BUY = 10307
SC_BUY = 10308
OP_USE_HERO = 10315
SC_USE_HERO = 10316

_CRYSTAL_CFG = os.environ.get(
    "WOR_MUF_CRYSTAL",
    os.path.join(_ROOT, "_docs", "muf_export", "Crystal.json"))


def _crystal_table():
    """{产物id: ([(材料id,数)], [(货币id,数)])} —— CData_Crystal 全量。"""
    if "crystal" in _CACHE:
        return _CACHE["crystal"]
    out = {}
    try:
        with io.open(_CRYSTAL_CFG, encoding="utf-8") as f:
            d = json.load(f)
        hdr = d.get("hdr") or []
        for r in (d.get("rows") or []):
            row = dict(zip(hdr, r))
            iid = _int(row.get("m_ID"))
            if iid <= 0:
                continue
            need = [tuple(x) for x in (row.get("m_ItemConsume") or []) if len(x) >= 2]
            cost = [tuple(x) for x in (row.get("m_ResConsume") or []) if len(x) >= 2]
            out[iid] = ([(int(a), int(b)) for a, b in need],
                        [(int(a), int(b)) for a, b in cost])
    except Exception as e:  # noqa: BLE001
        print("[item_transform] 读 Crystal 失败: %s" % e, file=sys.stderr)
    _CACHE["crystal"] = out
    return out


def _cs_ints(ctx, tags=(0, 1)):
    """读 CS 顶层的前两个标量字段。"""
    try:
        fs, _ = parse_struct(ctx.get("cs") or b"")
        top = fs[0].value if (len(fs) == 1 and fs[0].typ == T_SBEG) else fs
    except Exception:  # noqa: BLE001
        top = []
    out = {}
    for f in top:
        if f.typ == T_POS and f.tag in tags:
            out[int(f.tag)] = int(f.value)
    return out


def h_compound(ctx):
    """10309 -> 10310 {}。水晶合成（CData_Crystal 真值）。"""
    a = _cs_ints(ctx)
    iid, times = a.get(0, 0), max(1, a.get(1, 1))
    cfg = _crystal_table().get(iid)
    if not cfg:
        return (proto2.enc_wrap(SC_COMPOUND, {}),
                "Item_Compound_SC(%d 不在水晶合成表)" % iid)
    costs = [(x, n * times) for x, n in cfg[0] + cfg[1]]
    ok, lack = _can_pay(costs)
    if not ok:
        return (proto2.enc_wrap(SC_COMPOUND, {}),
                "Item_Compound_SC(%d×%d 材料不足：%s)" % (iid, times, lack[:3]))
    before = _snapshot()
    _pay(costs)
    gamedata.add_item(iid, times)
    _note(ctx, before)
    return (proto2.enc_wrap(SC_COMPOUND, {}),
            "Item_Compound_SC(%d×%d 合成成功)" % (iid, times))


def h_sell(ctx):
    """10305 -> 10306 {vItem}。仅当配置有 m_SellPrice 时成交。"""
    a = _cs_ints(ctx)
    uid, num = a.get(0, 0), max(1, a.get(1, 1))
    return (proto2.enc_wrap(SC_SELL, {"vItem": []}),
            "Item_Sell_SC(uid=%d num=%d：本服不开放售卖，未动档)" % (uid, num))


def h_buy(ctx):
    """10307 -> 10308 {}。购买走 11755 商店，本 op 不造物。"""
    return (proto2.enc_wrap(SC_BUY, {}), "Item_Buy_SC(走商店 11755)")


def h_use_hero(ctx):
    """10315 -> 10316 {}。喂养英雄走 10465，本 op 不删英雄。"""
    return (proto2.enc_wrap(SC_USE_HERO, {}), "Item_UseHero_SC(走 10465 升级)")


def pushes(op=None, ctx=None):
    """把 ctx["item_transform_push"] 转成推送载荷（取走即清）。"""
    box = (ctx.pop("item_transform_push", None)
           if isinstance(ctx, dict) else None) or {}
    pairs = list(box.get("items") or [])
    out = []
    if pairs:
        try:
            import builders
            out.extend(builders.reward_pushes(pairs))
        except Exception as e:  # noqa: BLE001
            print("[item_transform] 推送构造失败（已隔离）: %r" % (e,))
    return out


HANDLERS = {
    OP_TRANSFORM: h_transform,
    # [阶段538] 碎片合成（10313）/ 批量合成（10329）
    OP_COMPOSITE: h_composite,
    OP_COMPOSITE_BATCH: h_composite_batch,
    # [阶段538] 水晶合成 / 售卖 / 购买 / 喂养（补齐零 handler 的物品族）
    OP_COMPOUND: h_compound,
    OP_SELL: h_sell,
    OP_BUY: h_buy,
    OP_USE_HERO: h_use_hero,
}


# ---------------------------------------------------------------- 自检
def _selfcheck():
    import tempfile

    fails = []

    def ck(name, cond, detail=""):
        print(("PASS  " if cond else "FAIL  ") + name
              + ("" if cond else "  %s" % (detail,)))
        if not cond:
            fails.append(name)

    tmp = os.path.join(tempfile.mkdtemp(prefix="wor_itx_"), "s.json")
    os.environ["WOR_SAVE_PATH"] = tmp
    import state
    state.SAVE_PATH = tmp
    state.load(tmp)
    gamedata.load()
    os.environ.pop("WOR_SAVE_PATH", None)

    def cs(iid, num, op):
        return proto2.enc(OP_TRANSFORM, {"iItemId": iid, "iNum": num, "iOpType": op})

    def got_of(body):
        fs, _ = parse_struct(body)
        top = {f.tag: f for f in fs[0].value}
        v = top.get(1)
        if v is None:
            return []
        out = []
        for it in v.value[1]:
            d = {x.tag: x.value for x in it.value}
            out.append((d.get(0), d.get(1)))
        return out

    print("=== item_transform 自检（隔离档）===")
    print("① 合成表装载")
    t = _table()
    print("   12 行：%s" % (sorted(t),))
    ck("12 行", len(t) == 12, len(t))
    r = row(11003)
    print("   11003: need=%s cost=%s" % (r["need"], r["synthCost"]))
    ck("11003 = 11002×4", r["need"] == [(11002, 4)], r["need"])
    ck("成本 金币 2500", r["synthCost"] == [(1, 2500)], r["synthCost"])
    ck("11001 不可合成", not can_synthesize(11001))
    ck("11003 可分解", can_decompose(11003))

    print("② 合成 11002（11001×4 + 2500 金币）")
    for iid in (11001, 11002, 11003):
        gamedata.spend_item(iid, gamedata.item_count(iid))
    gamedata.add_item(11001, 100)
    gamedata.add_currency(coin=100000)
    ctx = {"cs": cs(11002, 1, OP_SYNTHESIS)}
    body, label = h_transform(ctx)
    print("   ", label)
    ck("得到 11002×1", got_of(body) == [(11002, 1)], got_of(body))
    ck("11001 扣 4", gamedata.item_count(11001) == 96, gamedata.item_count(11001))
    ck("有推送记账", "item_transform_push" in ctx, list(ctx))

    print("③ 合成 11003（11002×4）")
    gamedata.add_item(11002, 10)
    ctx = {"cs": cs(11003, 1, OP_SYNTHESIS)}
    body, label = h_transform(ctx)
    print("   ", label)
    ck("得到 11003×1", got_of(body) == [(11003, 1)], got_of(body))
    ck("11002 扣 4", gamedata.item_count(11002) == 7, gamedata.item_count(11002))

    print("④ 批量合成（iNum=3）")
    gamedata.add_item(11002, 20)
    n3 = gamedata.item_count(11003)
    ctx = {"cs": cs(11003, 3, OP_SYNTHESIS)}
    body, label = h_transform(ctx)
    print("   ", label)
    ck("得到 11003×3", got_of(body) == [(11003, 3)], got_of(body))
    ck("11003 净增 3", gamedata.item_count(11003) == n3 + 3,
       (n3, gamedata.item_count(11003)))

    print("⑤ 材料不足：不扣不动")
    for iid in (11001, 11002):
        gamedata.spend_item(iid, gamedata.item_count(iid))
    n1 = gamedata.item_count(11001)
    coin0 = gamedata.currency().get("coin", 0)
    ctx = {"cs": cs(11002, 5, OP_SYNTHESIS)}
    body, label = h_transform(ctx)
    print("   ", label)
    ck("拒绝", "材料不足" in label, label)
    ck("11001 没变", gamedata.item_count(11001) == n1)
    ck("金币没变", gamedata.currency().get("coin", 0) == coin0)
    ck("回空 vGetItem", got_of(body) == [], got_of(body))

    print("⑥ 分解 11003 -> 11002×2")
    gamedata.add_item(11003, 5)
    n3 = gamedata.item_count(11003)
    n2 = gamedata.item_count(11002)
    ctx = {"cs": cs(11003, 1, OP_DECOMPOSE)}
    body, label = h_transform(ctx)
    print("   ", label)
    ck("得 11002×2", got_of(body) == [(11002, 2)], got_of(body))
    ck("11003 扣 1", gamedata.item_count(11003) == n3 - 1)
    ck("11002 加 2", gamedata.item_count(11002) == n2 + 2)

    print("⑦ 非法输入")
    ctx = {"cs": cs(99999, 1, OP_SYNTHESIS)}
    body, label = h_transform(ctx)
    ck("不在表里被拒", "不在合成表" in label, label)
    ctx = {"cs": cs(11003, 1, 9)}
    body, label = h_transform(ctx)
    ck("iOpType 非法被拒", "非法" in label, label)
    ctx = {"cs": cs(11001, 1, OP_SYNTHESIS)}
    body, label = h_transform(ctx)
    ck("链底层不能合成", "底层" in label, label)

    print("⑧ pushes 取走即清")
    ctx = {"item_transform_push": {"items": [(11001, -4), (11002, 1)]}}
    out = pushes(OP_TRANSFORM, ctx)
    print("   %s" % ([o[0] for o in out],))
    ck("有推送", len(out) > 0, out)
    ck("ctx 已清", "item_transform_push" not in ctx)
    ck("再取为空", pushes(OP_TRANSFORM, ctx) == [])

    print("⑨ 合成链（GM 备料用）")
    chain = synthesis_chain(11003)
    print("   %s" % (chain,))
    ck("两级链", len(chain) == 2, len(chain))
    # 顺序是「底层 -> 顶层」：chain[0] 是 11002（它由 11001 合成），
    #   chain[-1] 是 11003。要拿最底层原料就看 chain[0]["makeFrom"]。
    ck("最底层原料是 11001", chain[0]["makeFrom"] == 11001, chain[0])
    ck("顶层是 11003", chain[-1]["itemId"] == 11003, chain[-1])

    print("\n%s（%d 项失败）" % ("ALL PASS" if not fails else "FAIL %s" % fails,
                              len(fails)))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(_selfcheck())
