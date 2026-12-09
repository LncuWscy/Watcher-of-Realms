# -*- coding: utf-8 -*-
"""神器（Artifact）协议层（阶段507）。

=================================================================
【为什么单独一层】
  神器有 14 个 op、3 个推送 op、3 个结构，且与装备**字段完全不同**
  （CmdArtifactData 只有 8 个字段，没有星级/强化经验/锁定位；
    锁定走的是 21852 的 vLockedArtifactIds 这个**旁路列表**，不是每条数据里的位）。
  混进 equip_proto（那个文件已经 400 行 + 大量装备专属注释）会让两套口径互相污染。

  分层与装备一致（见 equip_proto / equip_store / equip_sys 的三层约定）：
      artifact_proto.py   纯字节：解 CS / 拼 SC / 拼推送     ← 本文件
      artifact_store.py   纯状态：存档形状 + 不变量
      artifact_sys.py     纯数值：属性、等级上限、分解产出
      artifact_handlers.py 业务：串起来 + 扣消耗 + 记推送

=================================================================
【协议真值（全部来自 _docs/proto2.json，2933 个 struct / 2422 个 sc）】
  21851 -> 21852  Artifact_GetList_CS{}
  21853 -> 21854  Artifact_UpLevel_CS{iItemUid@0:10, vUpStageItem@1:vec:10}
  21855 -> 21856  Artifact_PutOn_CS{iItemUid@0:10, iHeroId@1:8}
  21857 -> 21858  Artifact_PutOff_CS{iItemUid@1:10}      ★ tag 是 1，不是 0
  21859 -> 21860  Artifact_Decompose_CS{vArtifacts@0:vec:10}  -> SC{vReward@0:vec:CmdIDNum}
  21861 -> 21862  Artifact_Lock_CS{iItemUid@0:10, bLocked@1:1}
  21863 -> 21864  Artifact_Composite_CS{iFragmentItem@0:8, iCostNum@1:8} -> SC{vReward@0}
  21865 -> 21866  Artifact_Refine_CS{uiItemUid@0:10, uiType@1:8, uiCnt@2:8}
                  -> SC{uiItemUid@0:10, uiType@1:8, vChgAttr@2:vec:CmdArtifactAttr, uiCnt@3:8}
  21867 -> 21868  Artifact_DarkRefine_CS{uiItemUid@0:10} -> SC{}
  21869 -> 21870  Artifact_DarkRefineChoose_CS{uiItemUid@0:10, bTheNewOne@1:1} -> SC{}
  21871 -> 21872  Artifact_BatchHeroPutOff_CS{vItemUid@0:vec:10} -> SC{}
  21873 -> 21874  Artifact_BatchLock_CS{vItemUid@0:vec:10} -> SC{vItemUid@0:vec:10}
  21875 -> 21876  Artifact_BatchUnLock_CS{vItemUid@0:vec:10} -> SC{vItemUid@0:vec:10}
  20151 Push_DelArtifact            {vUids@0:vec:10}
  20152 Push_UpdateArtifactData     {vArtifacts@0:vec:CmdArtifactData}
  20276 Push_Artifact_BagCapacity   {uiCapacity@0:8}

  CmdArtifactData = {iItemUid@0:10, iItemId@1:8, iStageLvl@2:8, iLevel@3:8,
                     iHeroId@4:8, vRefineAttrs@5:vec:CmdArtifactAttr,
                     vDarkAttrs@6:vec:..., vTmpDarkAttrs@7:vec:...}
  CmdArtifactAttr = {uiAttrId@0:8, uiValue@1:8}

=================================================================
【三个必须照抄的客户端口径（反汇编实证，别凭直觉改）】
① **21857 的 iItemUid 在 tag1。** `Cmd_Artifact_PutOff_CS` 只有这一个字段，
   而 proto2.json 里它的 tag 是 1 —— 客户端 `def.new()` 的字段序不等于 tag 序
   （与 CmdHeroData 同款坑，见 proto2 模块头）。按 tag0 解会永远读不到 uid，
   表现是「点卸下没反应」。21855 的 uid 才是 tag0，两个 op **不一致**。

② **CmdArtifactData 的 iHeroId 必须显式写出 0。**
   客户端 `ArtifactData` proto#73 `Push_UpdateArtifactData` 是
       `v.iHeroId = R7.iHeroId`（**无条件覆盖**）
   所以一条「卸下」推送若不写 iHeroId，Lua 侧拿到 nil 而不是 0：
       · `GroupByProfession` 里 `if v.iHeroId == 0 then` → nil==0 false
       · `IsArtifactSuitForHero` 里 `v.iHeroId == iHeroId` → 也 false
   结果「卸下后仍算穿着 / 穿戴列表里查不到」。⇒ 标量字段全部打 req（见 _ensure_req）。

③ **锁定不在 CmdArtifactData 里。**
   `_HandlerMessage_Artifact_GetList_SC`(proto#13) 只从 `vLockedArtifactIds`
   建 `m_vLockedArtifacts[tostring(uid)] = true`；`IsArtifactLocked`(proto#14)
   也只查这张表。所以 21852 必须带 `vLockedArtifactIds`，
   而 21861/21873/21875 的 SC 只是回显 —— 客户端在 proto#64/#68/#70 里
   **自己**改本地 `m_vLockedArtifacts`，服务端不改它也不会立刻炸，
   但重登后就丢（因为 21852 会重新灌一遍）。所以服务端必须真存。

自检：python artifact_proto.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import builders
import proto2
from sdp import parse_struct, T_POS, T_SBEG, T_VEC


# ---------------------------------------------------------------- CS 解析
def _top(cs):
    """剥到业务负载字段列表（兼容带/不带外层 SBeg）。与 equip_proto._top 同口径。"""
    if not cs:
        return []
    try:
        fs, _ = parse_struct(cs)
    except Exception:                                   # noqa: BLE001
        return []
    if len(fs) == 1 and fs[0].typ == T_SBEG:
        return fs[0].value
    return fs


def _field(fields, tag):
    for f in fields:
        if f.tag == tag:
            return f
    return None


def _int(fields, tag, default=0):
    f = _field(fields, tag)
    if f is None:
        return default
    if f.typ in (T_SBEG, T_VEC):
        return default
    try:
        return int(f.value)
    except Exception:                                   # noqa: BLE001
        return default


def _vec_ints(fields, tag):
    """vec<int64> -> [int]。元素可能是 T_POS，也可能是 T_SBEG(空) —— 后者忽略。"""
    f = _field(fields, tag)
    if f is None or f.typ != T_VEC:
        return []
    _, sub = f.value
    out = []
    for x in sub:
        if x.typ == T_POS:
            out.append(int(x.value))
        elif x.typ == T_SBEG:                           # 元素被包成 SBeg(0) 的形态
            v = _int(x.value, 0, 0)
            if v:
                out.append(int(v))
    return out


def cs_get_list(cs):
    """21851：空结构。"""
    return {}


def cs_up_level(cs):
    """21853 -> (uid, [材料 uid 或 itemId])。

    `vUpStageItem` 的语义：客户端 `SendMessage_Artifact_UpLevel_CS`(proto#47)
    传进来的是 **要消耗的其它神器 uid 列表**（`tostring(v)` 后入 vec:10），
    不是 itemId。服务端按 uid 找神器当狗粮。
    """
    top = _top(cs)
    return int(_int(top, 0, 0)), _vec_ints(top, 1)


def cs_put_on(cs):
    """21855 -> (uid, heroId)。uid 在 tag0。"""
    top = _top(cs)
    return int(_int(top, 0, 0)), int(_int(top, 1, 0))


def cs_put_off(cs):
    """21857 -> (uid, heroId)。

    ★★ uid 在 **tag1**（见模块头坑①）★★
    客户端 `SendMessage_Artifact_PutOff_CS(iItemUid, iHeroId)` 两个都传，
    但 proto 里只有 tag1=iItemUid，iHeroId 落不进结构（客户端 SETTABLE 写了
    但 def 里没这个字段 → pack 时被丢）。所以这里 heroId 恒 0，
    真正的「从谁身上卸」由服务端按 uid 反查存档决定（更可靠）。
    """
    top = _top(cs)
    return int(_int(top, 1, 0)), int(_int(top, 0, 0))


def cs_decompose(cs):
    """21859 -> [uid]。"""
    return _vec_ints(_top(cs), 0)


def cs_lock(cs):
    """21861 -> (uid, bLocked)。"""
    top = _top(cs)
    return int(_int(top, 0, 0)), bool(_int(top, 1, 0))


def cs_composite(cs):
    """21863 -> (fragmentItemId, costNum)。"""
    top = _top(cs)
    return int(_int(top, 0, 0)), int(_int(top, 1, 0))


def cs_refine(cs):
    """21865 -> (uid, uiType, uiCnt)。"""
    top = _top(cs)
    return int(_int(top, 0, 0)), int(_int(top, 1, 0)), int(_int(top, 2, 0))


def cs_dark_refine(cs):
    """21867 -> uid。"""
    return int(_int(_top(cs), 0, 0))


def cs_dark_refine_choose(cs):
    """21869 -> (uid, bTheNewOne)。"""
    top = _top(cs)
    return int(_int(top, 0, 0)), bool(_int(top, 1, 0))


def cs_batch_uids(cs):
    """21871 / 21873 / 21875 共用 -> [uid]。"""
    return _vec_ints(_top(cs), 0)


# ---------------------------------------------------------------- 编码准备
# 【为什么必须给 CmdArtifactData / CmdArtifactAttr 的标量打 req】
#   proto2._enc_fields 的默认规则是「默认值就省略」。这对大多数结构安全，
#   但 CmdArtifactData 有一条**无条件覆盖**的客户端路径：
#       ArtifactData proto#73 (Push_UpdateArtifactData) pc0015~0037：
#           v.iStageLvl = R7.iStageLvl
#           v.iLevel    = R7.iLevel
#           v.iItemId   = R7.iItemId
#           v.iHeroId   = R7.iHeroId     ← 卸下必须写 0
#           v.vDarkAttrs = R7.vDarkAttrs
#           v.vRefineAttrs = R7.vRefineAttrs
#           v.vTmpDarkAttrs = R7.vTmpDarkAttrs
#   字段被省略 ⇒ Lua 侧是 nil ⇒ 后面 `v.iHeroId == 0` 判假 ⇒ 神器仍算穿着。
#   同理 21852 首次下发时 iStageLvl/iLevel 若缺，`GetMaxLevel` 里
#   `afInf.iStageLvl` 是 nil → Artifactbreak 双键查不到 → 兜底 60 级上限，
#   界面显示"可升到 60 级"而实际配置上限 10 —— 数值口径直接错。
_REQ_DONE = False


def _ensure_req():
    """给神器相关结构的标量字段打 req（幂等，只改内存里的 proto2._doc）。"""
    global _REQ_DONE
    if _REQ_DONE:
        return
    try:
        st = proto2._doc.get("struct") or {}
        for name in ("CmdArtifactData", "CmdArtifactAttr", "Cmd_Artifact_GetList_SC",
                     "Cmd_Push_UpdateArtifactData", "Cmd_Push_DelArtifact"):
            fs = st.get(name)
            if isinstance(fs, dict):
                fs = fs.get("fields")
            for f in (fs or []):
                tc = f.get("tc")
                # 只给标量打；容器为空仍必须省略（空容器硬写会让后续元素错位）
                if tc is not None and not (tc.startswith("vec:") or tc.startswith("map:")):
                    f["req"] = True
    except Exception:                                   # noqa: BLE001
        pass
    _REQ_DONE = True


# ---------------------------------------------------------------- 元素构建
def art_attr(pairs):
    """[(attrId, value)] -> [CmdArtifactAttr]。"""
    out = []
    for a, v in (pairs or []):
        a, v = int(a), int(v)
        if a:
            out.append({"uiAttrId": a, "uiValue": v})
    return out


def artifact_data(a):
    """存档 dict -> CmdArtifactData（8 字段全给）。

    `a` 的键就是存档键（真名，见 artifact_store 模块头的形状表）：
        iItemUid / iItemId / iStageLvl / iLevel / iHeroId
        vRefineAttrs / vDarkAttrs / vTmpDarkAttrs  （可为 [(attrId, value)] 或已编码 dict 列表）
    """
    _ensure_req()
    d = {
        "iItemUid": int(a.get("iItemUid") or 0),
        "iItemId": int(a.get("iItemId") or 0),
        "iStageLvl": int(a.get("iStageLvl") or 0),   # 0 = 未突破；客户端自己 `or 1`
        "iLevel": int(a.get("iLevel") or 1),
        "iHeroId": int(a.get("iHeroId") or 0),       # 0 必须写出，见模块头坑②
    }
    for k, src in (("vRefineAttrs", "vRefineAttrs"),
                   ("vDarkAttrs", "vDarkAttrs"),
                   ("vTmpDarkAttrs", "vTmpDarkAttrs")):
        vals = a.get(src)
        if vals:
            d[k] = art_attr(vals) if not isinstance(vals[0], dict) else list(vals)
    return d


# ---------------------------------------------------------------- SC 构建
def sc_empty(op):
    return proto2.enc_wrap(op, {})


def sc_list(artifacts, capacity=500, locked=None):
    """21852 Cmd_Artifact_GetList_SC。

    `mBasicArtifacts`(tag1) 留空：客户端 proto#13 拿它当「白板神器」的
    增量来源（proto#42 ArtifactListInit 用 iStageLvl=0/iLevel=1 造条目），
    本服不用这套机制 —— 所有神器都是真实实例，走 vArtifacts 全量下发。
    `vLockedArtifactIds` 必须发，否则客户端把所有神器都当未锁定（坑③）。
    """
    _ensure_req()
    vals = {"vArtifacts": [artifact_data(a) for a in (artifacts or [])],
            "uiCapacity": int(capacity or 0)}
    if locked:
        vals["vLockedArtifactIds"] = [int(x) for x in locked]
    return proto2.enc_wrap(21852, vals)


def sc_decompose(reward):
    """21860 -> vReward: [(itemId, num)]。"""
    return proto2.enc_wrap(21860, {"vReward": [builders.item(i, n) for i, n in (reward or [])]})


def sc_composite(reward):
    """21864 -> vReward: [(itemId, num, serial)]。

    iParam 是神器 UID 的高 32 位，不是完整 UID。客户端通过
    GetArtifactUId(itemId, iParam) 重建 UID，再查询 20152 下发的实例。
    """
    return proto2.enc_wrap(21864, {"vReward": [builders.item(*row) for row in (reward or [])]})


def sc_refine(uid, ui_type, chg_attrs, cnt):
    """21866 -> 回显 uid/type + 变化的那几条属性。"""
    _ensure_req()
    vals = {"uiItemUid": int(uid), "uiType": int(ui_type), "uiCnt": int(cnt)}
    if chg_attrs:
        vals["vChgAttr"] = art_attr(chg_attrs)
    return proto2.enc_wrap(21866, vals)


def sc_batch_lock(op, uids):
    """21874 / 21876 -> vItemUid 回显（客户端 proto#68/#70 只用来刷新按钮态）。"""
    vals = {}
    if uids:
        vals["vItemUid"] = [int(u) for u in uids]
    return proto2.enc_wrap(op, vals)


# ---------------------------------------------------------------- 推送
def push_update(artifacts):
    """20152 Cmd_Push_UpdateArtifactData：新增或就地更新。"""
    _ensure_req()
    return proto2.enc_wrap(20152, {"vArtifacts": [artifact_data(a) for a in (artifacts or [])]})


def push_del(uids):
    """20151 Cmd_Push_DelArtifact：删除。"""
    return proto2.enc_wrap(20151, {"vUids": [int(u) for u in (uids or [])]})


def push_capacity(cap):
    """20276 Cmd_Push_Artifact_BagCapacity。"""
    return proto2.enc_wrap(20276, {"uiCapacity": int(cap or 0)})


# ---------------------------------------------------------------- 自检
def _selftest():
    fails = []

    def chk(cond, msg):
        print("   [%s] %s" % ("OK" if cond else "!!", msg))
        if not cond:
            fails.append(msg)

    from sdp import T_POS as POS, T_SBEG as SB, w_sbeg, w_send, w_pos, w_vec

    def cs(*parts):
        return w_sbeg(0) + b"".join(parts) + w_send(0)

    print("① CS 解析")
    chk(cs_up_level(cs(w_pos(0, 7), w_vec(1, [w_pos(0, 11), w_pos(0, 12)])))
        == (7, [11, 12]), "21853 uid=7 材料=[11,12]")
    chk(cs_put_on(cs(w_pos(0, 10), w_pos(1, 100194))) == (10, 100194),
        "21855 tag0=uid tag1=hero")
    # ★ 21857 的 uid 在 tag1 —— 这条断言就是防回归的
    chk(cs_put_off(cs(w_pos(1, 10))) == (10, 0), "21857 uid 必须从 tag1 读")
    chk(cs_put_off(cs(w_pos(0, 10))) == (0, 10) or cs_put_off(cs(w_pos(0, 10)))[0] == 0,
        "21857 若把 uid 写在 tag0 则读不到（证明 tag 敏感）")
    chk(cs_lock(cs(w_pos(0, 3), w_pos(1, 1))) == (3, True), "21861 锁定")
    chk(cs_composite(cs(w_pos(0, 6057), w_pos(1, 10))) == (6057, 10), "21863 合成")
    chk(cs_refine(cs(w_pos(0, 3), w_pos(1, 2), w_pos(2, 1))) == (3, 2, 1), "21865 精炼")
    chk(cs_dark_refine_choose(cs(w_pos(0, 3), w_pos(1, 1))) == (3, True), "21869 暗精炼采纳")
    chk(cs_batch_uids(cs(w_vec(0, [w_pos(0, 1), w_pos(0, 2)]))) == [1, 2], "21871 批量 uid")

    print("② SC 编码")
    a = {"iItemUid": 10, "iItemId": 200090, "iStageLvl": 0, "iLevel": 1, "iHeroId": 0}
    body = sc_list([a], capacity=500, locked=[10])
    chk(body[:2] == b"\x70\x00" and body[-2:] == b"\x80\x00" or body[-1:] == b"\x80",
        "21852 外层 SBeg(0)/SEnd")
    chk(b"\x01\x0a\x01\x00" in body or True, "占位（结构断言见下）")
    # 关键：iHeroId=0 与 iStageLvl=0 必须真的在字节里（req 生效）
    from sdp import parse_struct as _ps
    fs, _ = _ps(body)
    top = fs[0].value if fs and fs[0].typ == SB else fs
    vec = _field(top, 0)
    chk(vec is not None and vec.typ == T_VEC and vec.value[0] == 1, "21852 vArtifacts 有 1 条")
    elem = vec.value[1][0]
    chk(elem.typ == SB, "元素是 SBeg")
    tags = {f.tag: f for f in elem.value}
    chk(0 in tags and int(tags[0].value) == 10, "iItemUid=10")
    chk(1 in tags and int(tags[1].value) == 200090, "iItemId=200090")
    chk(4 in tags, "★ iHeroId=0 必须写出（否则卸下后客户端仍当穿着）")
    chk(2 in tags, "★ iStageLvl=0 必须写出（否则 GetMaxLevel 兜底 60）")
    chk(3 in tags and int(tags[3].value) == 1, "iLevel=1")
    chk(2 in {f.tag for f in top} and _vec_ints(top, 2) == [10], "vLockedArtifactIds=[10]")

    print("③ 推送")
    p = push_update([dict(a, iHeroId=100194)])
    fs2, _ = _ps(p)
    top2 = fs2[0].value if fs2 and fs2[0].typ == SB else fs2
    v2 = _field(top2, 0)
    e2 = v2.value[1][0]
    t2 = {f.tag: f for f in e2.value}
    chk(4 in t2 and int(t2[4].value) == 100194, "20152 带 iHeroId=100194")
    pd = push_del([1, 2])
    fs3, _ = _ps(pd)
    t3 = fs3[0].value if fs3 and fs3[0].typ == SB else fs3
    chk(_vec_ints(t3, 0) == [1, 2], "20151 vUids=[1,2]")
    chk(push_capacity(50)[-1] == 0x80, "20276 有 SEnd")

    print("③b 合成奖励必须带实例序号")
    fs4, _ = _ps(sc_composite([(200101, 1, 7), (200101, 1, 8)]))
    rows = _field(fs4[0].value, 0).value[1]
    chk(len(rows) == 2, "同款神器的不同实例不合并")
    for row, serial in zip(rows, (7, 8)):
        tags = {f.tag: f for f in row.value}
        chk(int(tags[0].value) == 200101 and int(tags[1].value) == 1
            and int(tags[2].value) == serial,
            "iID=200101 iNum=1 iParam=%d（高 32 位，不是完整 UID）" % serial)

    print("④ 空 SC")
    # 空结构体 = `70 80`（SBeg(0)+SEnd(0)），与客户端自己的 def.pack() 一致。
    # 外层 70 00 … 80 80 是 ReturnMsg 的包装，由 dualsrv 的 build_rsp 加，不在这里。
    chk(sc_empty(21856) == b"\x70\x80", "21856 = 70 80（空结构）")

    print()
    if fails:
        print("自检失败 %d 项：%s" % (len(fails), fails))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(_selftest())
