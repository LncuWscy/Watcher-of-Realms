# -*- coding: utf-8 -*-
"""装备系统协议层（阶段481）。

=================================================================
【职责】
  只做两件事：**把 CS 字节解成参数** / **把参数拼成 SC 字节**。
  业务判断一律在 equip_store，数值一律在 equip_sys。
  这样协议改动不会波及数值，数值调整不用碰字节。

【op 全景（来自 _docs/proto2.json，全部实测存在）】
  查询
    21321 -> 21322  Equip_GetList
  养成
    21323 -> 21324  Equip_Intensify            强化（吃经验）
    21397 -> 21398  Equip_Batch_Intensify      批量强化
    21333 -> 21334  Equip_Advance              升星（CS 只有 uid，全服务端定）
    21335 -> 21336  Equip_Reforge              整体重铸（副属性全换）
    21337 -> 21338  Equip_Reforge_Choose       采纳/放弃重铸结果
    21347 -> 21348  Equip_ReforgeOne           单条重铸（返回新值）
  穿脱/管理
    21325 -> 21326  Equip_PutOn
    21327 -> 21328  Equip_PutOff
    21039 -> 21040  Equip_BatchHeroPutOff      按英雄批量卸下
    21329 -> 21330  Equip_Lock                 单件锁
    21035 -> 21036  Equip_BatchLock            批量锁
    21037 -> 21038  Equip_BatchUnLock          批量解锁
  产出/消耗
    21331 -> 21332  Equip_Decompose            分解
    21341 -> 21342  Equip_Identify             鉴定（CS 只有 itemId）
    21339 -> 21340  Equip_Forge                锻造
    21343 -> 21344  Equip_ShopInfo             装备商店
    21345 -> 21346  Equip_ShopBuy              装备商店购买
  图鉴/方案
    21349/21381/21033  SaveEquipScheme / DelEquipScheme / EditSchemeGroupName
    21383..21396    Thumb（图鉴缩略）
  推送
    20113  Push_DelEquip        删除的 uid 列表
    20114  Push_UpdateEquipData 变更的装备数据
    20152  Push_UpdateArtifactData

【协议要点（踩过的坑）】
  1. CS 体可能有两种形态：带外层 SBeg(0) 的，或直接字段列表的。
     `_top()` 两种都吃（与 handlers.py 同一实现口径）。
  2. 空容器**一个字节都不写**：`proto2.enc_wrap(op, {})` 只出 `70 80`。
     给空 vec 硬写 header+count 会让客户端后续元素错位（阶段269 的教训）。
  3. tag >= 15 用扩展头 `(type<<4)|0x0F` + tag 字节。proto2 已处理，不要手写字节。
  4. **SC 里不要塞 nil**：proto2 的 `_enc_fields` 遇到 None 会跳过该 tag（正确行为），
     但**不要显式塞 0 去"占位"**——标量 0 会真写一个 0 字节，客户端读到的是"有值且为 0"，
     与"字段不存在"语义不同（装备的 iHeroId=0 就是这个差别，必须写，表示未穿戴）。

自检：python equip_proto.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import builders
import proto2
from sdp import parse_struct, T_SBEG, T_VEC, T_MAP, T_POS, T_STR


# ---------------------------------------------------------------- CS 解析
def _top(cs):
    """剥到业务负载字段列表（兼容带/不带外层 SBeg）。"""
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
    if f.typ == T_POS:
        return int(f.value)
    if f.typ == T_SBEG or f.typ == T_VEC:
        return default
    try:
        return int(f.value)
    except Exception:                                   # noqa: BLE001
        return default


def _vec_ints(fields, tag):
    f = _field(fields, tag)
    if f is None or f.typ != T_VEC:
        return []
    _, sub = f.value
    return [int(x.value) for x in sub if x.typ == T_POS]


def _vec_idnum(fields, tag):
    """vec<CmdIDNum> -> [(iID, iNum)]"""
    f = _field(fields, tag)
    if f is None or f.typ != T_VEC:
        return []
    _, sub = f.value
    out = []
    for it in sub:
        if it.typ != T_SBEG:
            continue
        iid = _int(it.value, 0, 0)
        num = _int(it.value, 1, 0)
        if iid:
            out.append((int(iid), int(num)))
    return out


# ---- 各 CS 的形状（与 proto2.json 对齐）
def cs_uids_hero(cs):
    """PutOn/PutOff: {vItemUids(tag0 vec:8), stHeroId(tag1:8), bShortcut(tag2:1)}"""
    top = _top(cs)
    return (_vec_ints(top, 0), _int(top, 1, 0), bool(_int(top, 2, 0)))


def cs_intensify(cs):
    """Intensify_CS {iItemUid(0), vItemMaterial(1 vec:CmdIDNum), vEquipMaterial(2 vec:8), iTargetLevel(3)}"""
    top = _top(cs)
    return {
        "uid": _int(top, 0, 0),
        "item_material": _vec_idnum(top, 1),
        "equip_material": _vec_ints(top, 2),
        "target_level": _int(top, 3, 0),
    }


def cs_batch_intensify(cs):
    """Batch_Intensify_CS {vItemUid(0 vec:8), uiTargetLevel(1)}"""
    top = _top(cs)
    return {"uids": _vec_ints(top, 0), "target_level": _int(top, 1, 0)}


def cs_advance(cs):
    """Advance_CS {iEquipUid(0)}"""
    return {"uid": _int(_top(cs), 0, 0)}


def cs_reforge(cs):
    """Reforge_CS {iEquipUid(0), iReforgeType(1)}"""
    top = _top(cs)
    return {"uid": _int(top, 0, 0), "reforge_type": _int(top, 1, 0)}


def cs_reforge_choose(cs):
    """Reforge_Choose_CS {bTheNewOne(0 bool)}"""
    return {"the_new_one": bool(_int(_top(cs), 0, 0))}


def cs_reforge_one(cs):
    """ReforgeOne_CS {iEquipUid(0), iAttrId(1)}"""
    top = _top(cs)
    return {"uid": _int(top, 0, 0), "attr_id": _int(top, 1, 0)}


def cs_lock(cs):
    """Lock_CS {iItemUid(0), bLocked(1)}"""
    top = _top(cs)
    return {"uid": _int(top, 0, 0), "locked": bool(_int(top, 1, 0))}


def cs_batch_lock(cs):
    """BatchLock/BatchUnLock_CS —— 形状未在 proto2 里给出字段名，按 vec<8> 解。"""
    top = _top(cs)
    uids = _vec_ints(top, 0)
    if not uids:
        # 有些批量 CS 直接是裸 vec（无外层 struct）
        if len(top) == 1 and top[0].typ == T_VEC:
            _, sub = top[0].value
            uids = [int(x.value) for x in sub if x.typ == T_POS]
    return {"uids": uids}


def cs_decompose(cs):
    """Decompose_CS {vEquipList(0 vec:8)}"""
    return {"uids": _vec_ints(_top(cs), 0)}


def cs_identify(cs):
    """Identify_CS {iItemId(0)}"""
    return {"item_id": _int(_top(cs), 0, 0)}


def cs_forge(cs):
    """Forge_CS {iForgeId(0), iNum(1)}"""
    top = _top(cs)
    return {"forge_id": _int(top, 0, 0), "num": _int(top, 1, 0)}


def cs_shop_buy(cs):
    """ShopBuy_CS {iGridId(0), iNum(1)}"""
    top = _top(cs)
    return {"grid_id": _int(top, 0, 0), "num": _int(top, 1, 0)}


# ---------------------------------------------------------------- SC 构建
def _eq_name(equip):
    """装备的日志名（GM/服务端日志用，不上下行）。"""
    import equip_sys
    return "%s(%s %d星%d级)" % (
        equip_sys.suit_info(equip.get("iItemId", 0)).get("name") or "装备",
        equip_sys.base(equip.get("iItemId", 0)) and
        equip_sys.attr_name(equip_sys.base(equip["iItemId"]).get("m_EquipType", 0)) or "",
        int(equip.get("iStarLvl") or 1), int(equip.get("iLevel") or 1))


# ---------------------------------------------------------------- 必写字段时间戳
# 【为什么必须在内存里给 CmdEquipData 打 req】
#   proto2._enc_fields 的默认规则是「值为默认值（0/空）就整个省略字段」，
#   这条规则本身是对的（来自客户端 def.pack() 的实测），对**大多数**结构安全。
#
#   但 CmdEquipData 被一个特定路径破了功：CommonItemNew:_RefreshIcon（模块 234，
#   proto#86）开头写着
#       L3942  GETTABLE R2 := EquipData.iVaryEffectId
#       L3942  TEST if R2(==0) then pc++
#       L3942  JMP  -> pc 103            ← 非 0 → 用通用图标 m_ItemRes
#       L3942  LT   if (0 < R2) ~= 0 then pc++
#       L3942  JMP  -> pc 103
#   当 iVaryEffectId 被省略时，Lua 侧拿到的是 **nil**：
#     `nil == 0` → false ⇒ 不进 pc103
#     `0 < nil`  → 运行期错误（被外层 xpcall 吞掉）⇒ 该函数半途返回
#   结果：**装备格子不画图标，只留一个可点击的空白方块**；
#   而右侧详情走 GetEquipAttrDetail（另一条读法，不依赖这些字段）→ 正常显示。
#   这就是「仓库装备没图标、点空白能选中、右边小窗有图标」的成因。
#
#   ⇒ 给 CmdEquipData 的标量字段统一打 req=True：
#     值即使是 0 也写出去（SDP 里 0 与「字段缺失」语义不同）。
#   只改内存里的 _doc，不动 proto2.py 文件（它是全局共享的，gacha 也在用）。
_EQUIP_REQ_DONE = False


def _ensure_equip_req():
    """给 CmdEquipData 的标量字段打 req 标记（幂等，只做一次）。"""
    global _EQUIP_REQ_DONE
    if _EQUIP_REQ_DONE:
        return
    try:
        st = proto2._doc.get("struct") or {}
        fields = st.get("CmdEquipData")
        if isinstance(fields, dict):
            fields = fields.get("fields")
        for f in (fields or []):
            tc = f.get("tc")
            # 只给标量打；容器为空必须仍然省略（否则元素错位，阶段269 的教训）
            if tc is not None and not (tc.startswith("vec:") or tc.startswith("map:")):
                f["req"] = True
    except Exception:                                   # noqa: BLE001
        pass
    _EQUIP_REQ_DONE = True


def equip_data(equip):
    """存档 dict -> CmdEquipData（完整 15 字段）。

    ★★★ 这里有一处极易踩错、且**不会报错**的坑：`iAttrId` 填什么 ★★★
    客户端 proto#27（_CreateEquip 的读取侧）常量序：
        CData_EquipMasterAttrPool | GetValue_ByID | iAttrId | iId | m_MainStateTypeid | iValue
        CData_EquipViceAttrPool   | GetValue_ByID | iAttrId | iId | m_ViceStateTypeid | iValue
    即客户端把 `iAttrId` **当池 id** 去 `GetValue_ByID` 查池，再从池行取
    `m_MainStateTypeid` 才是真正的属性 id。

    如果这里填 Attribute id（1..72），后果不是崩溃而是**静默错乱**：
      · 主属性 池103(攻击 m_MainStateTypeid=1) → 发 1 → 客户端查**池1=生命** →
        背包格子/详情显示成「生命 15」，且池 1 的数组恰好也取值成功，一点都不报错
      · 副属性 发 9 → 客户端查**副属性池9=暴击率** → 把物理防御词条显示成暴击率
    所以一律走 equip_sys.wire_master / wire_vice 转成 (poolId, value)。

    另外：调用前会打 req 标记（见 _ensure_equip_req 的注释），
    保证 0 值字段也被写出去 —— 否则客户端读到 nil，格子图标会空白。
    """
    import equip_sys
    _ensure_equip_req()
    e = equip
    ma = [(int(pid), int(val)) for pid, val in equip_sys.wire_master(e)]
    va = [(int(pid), int(val)) for pid, val in equip_sys.wire_vice(e)]
    result = builders.equip(
        int(e.get("iItemUid") or 0), int(e.get("iItemId") or 0),
        level=int(e.get("iLevel") or 0),
        star=int(e.get("iStarLvl") or 1),
        hero_id=int(e.get("iHeroId") or 0),
        locked=bool(int(e.get("bLocked") or 0)),
        master_attr=ma,
        vice_attr=va,
        intensify_exp=int(e.get("iIntensifyExp") or 0),
        vary_effect=int(e.get("iVaryEffectId") or 0),
        exclusive_effect=int(e.get("iExclusiveEffectId") or 0),
        extra_master=int(e.get("iExtraMasterAttrValue") or 0),
        reforge_attr=int(e.get("iReforgeOneAttrId") or 0),
    )
    result['uiViceChangeAttrId'] = int(e.get('uiViceChangeAttrId') or 0)
    return result


def cs_scheme(cs):
    top = _top(cs)
    field = _field(top, 3)
    name = field.value.decode('utf-8') if field and field.typ == T_STR else ''
    vector = _field(top, 2)
    if (not vector or vector.typ != T_VEC or
            vector.value[0] != len(vector.value[1]) or
            any(f.typ != T_POS or f.value <= 0 for f in vector.value[1])):
        raise ValueError('invalid equipment preset vector')
    return (_int(top, 0), _int(top, 1), [f.value for f in vector.value[1]],
            name, _int(top, 4))


def cs_scheme_group(cs):
    top = _top(cs)
    field = _field(top, 1)
    name = field.value.decode('utf-8') if field and field.typ == T_STR else ''
    return _int(top, 0), name


def sc_list(equips, reforge_equip=None, schemes=None, group_names=None, workshop_fields=None):
    """21322 Equip_GetList_SC {vEquipList(0)}"""
    vals = {"vEquipList": [equip_data(e) for e in (equips or [])]}
    if reforge_equip:
        vals["stReforgeEquip"] = equip_data(reforge_equip)
    vals['vEquipScheme'] = schemes or []
    vals['mEquipSchemeGroupName'] = group_names or {}
    vals.update(workshop_fields or {})
    return proto2.enc_wrap(21322, vals)


def sc_scalar(op, **kw):
    """只有几个标量字段的应答。空则 70 80。"""
    vals = {k: v for k, v in kw.items() if v is not None}
    return proto2.enc_wrap(op, vals)


def sc_intensify(total, failed, cost_gold, cur_level, must_gem=0):
    """21324 Equip_Intensify_SC"""
    vals = {"iTotalNum": int(total), "iFailedNum": int(failed),
            "iCostGoldNum": int(cost_gold), "iCurLevel": int(cur_level)}
    if must_gem:
        vals["iCostMustSucGemNum"] = int(must_gem)
    return proto2.enc_wrap(21324, vals)


def sc_batch_intensify(ret, total, cost_gold, must_gem=0):
    """21398 Equip_Batch_Intensify_SC {iRet(0 tc=7 结构), uiTotalNum(1), ...}"""
    vals = {"uiTotalNum": int(total), "uiCostGoldNum": int(cost_gold)}
    if must_gem:
        vals["uiCostMustSucGemNum"] = int(must_gem)
    # iRet 是 tag0 但 tc=7（SBeg 结构）；给空结构表示成功
    body = proto2.enc_wrap(21398, vals)
    return body


def sc_reward(op, reward):
    """带 vReward(vec<CmdIDNum>, tag0) 的应答：21332 / 21340 / 21342。"""
    items = [builders.item(int(i), int(n)) for i, n in (reward or [])]
    return proto2.enc_wrap(op, {"vReward": items})


def sc_forge(reward, extra=None):
    """21340 Equip_Forge_SC {vCmdReward(0), vCmdExtraReward(1)}"""
    vals = {"vCmdReward": [builders.item(int(i), int(n)) for i, n in (reward or [])]}
    if extra:
        vals["vCmdExtraReward"] = [builders.item(int(i), int(n)) for i, n in extra]
    return proto2.enc_wrap(21340, vals)


def sc_reforge_one(new_value):
    """21348 Equip_ReforgeOne_SC {iNewValue(0)}"""
    return proto2.enc_wrap(21348, {"iNewValue": int(new_value)})


def sc_reforge_equip(equip):
    """21336 Equip_Reforge_SC {stReforgeEquip(0 T:CmdEquipData)}"""
    return proto2.enc_wrap(21336, {"stReforgeEquip": equip_data(equip)})


def sc_empty(op):
    return proto2.enc_wrap(op, {})


# ---- 推送
def push_del_equip(uids):
    """20113 Cmd_Push_DelEquip {vItemUidList(0 vec:8)}"""
    return proto2.enc_wrap(20113, {"vItemUidList": [int(u) for u in (uids or [])]})


def push_update_equip(equips):
    """20114 Cmd_Push_UpdateEquipData {vEquipList(0 vec:CmdEquipData)}"""
    return proto2.enc_wrap(20114, {"vEquipList": [equip_data(e) for e in (equips or [])]})


# ---------------------------------------------------------------- 自检
def _selftest():
    fails = []

    def chk(cond, msg):
        if not cond:
            fails.append(msg)
            print("   FAIL %s" % msg)
        else:
            print("   ok   %s" % msg)

    print("① 空应答字节")
    b = sc_empty(21326)
    print("   21326 ->", b.hex(" "))
    chk(b == bytes.fromhex("7080"), "空 struct 应答 = 70 80")

    print("② CS 解析：PutOn(21325)")
    # 手工构造 {vItemUids:[11,22], stHeroId:100001, bShortcut:1}
    raw = proto2.enc(21325, {"vItemUids": [11, 22], "stHeroId": 100001, "bShortcut": 1})
    uids, hid, shortcut = cs_uids_hero(raw)
    print("   uids=%s hero=%s shortcut=%s" % (uids, hid, shortcut))
    chk(uids == [11, 22], "uids 解对")
    chk(hid == 100001, "heroId 解对")
    chk(shortcut is True, "shortcut 解对")

    print("③ CS 解析：Intensify(21323)")
    raw = proto2.enc(21323, {"iItemUid": 7, "vItemMaterial": [{"iID": 10005, "iNum": 3}],
                             "vEquipMaterial": [8], "iTargetLevel": 5})
    d = cs_intensify(raw)
    print("   ", d)
    chk(d["uid"] == 7, "uid")
    chk(d["item_material"] == [(10005, 3)], "材料解成 (id,num)")
    chk(d["equip_material"] == [8], "装备材料 uid")
    chk(d["target_level"] == 5, "目标等级")

    print("④ CS 解析：Decompose(21331)")
    raw = proto2.enc(21331, {"vEquipList": [3, 4, 5]})
    chk(cs_decompose(raw)["uids"] == [3, 4, 5], "分解列表")

    print("⑤ CS 解析：Forge(21339) / ShopBuy(21345)")
    raw = proto2.enc(21339, {"iForgeId": 12, "iNum": 2})
    chk(cs_forge(raw) == {"forge_id": 12, "num": 2}, "锻造参数")
    raw = proto2.enc(21345, {"iGridId": 3, "iNum": 1})
    chk(cs_shop_buy(raw) == {"grid_id": 3, "num": 1}, "商店参数")

    print("⑥ SC 构建：装备数据往返")
    e = {"iItemUid": 1, "iItemId": 100101, "iLevel": 3, "iStarLvl": 2,
         "iHeroId": 100001, "bLocked": 1,
         "vMasterAttrList": [{"iAttrId": 1, "iValue": 100}],
         "vViceAttrList": [{"iAttrId": 7, "iValue": 50}]}
    body = sc_list([e])
    print("   21322 ->", body.hex(" ")[:120], "...")
    chk(len(body) > 8, "列表非空")
    fs, _ = parse_struct(body)
    chk(len(fs) == 1 and fs[0].typ == T_SBEG, "外层 SBeg")
    inner = fs[0].value
    vec = _field(inner, 0)
    chk(vec is not None and vec.typ == T_VEC, "vEquipList 是 vec")
    cnt, items = vec.value
    chk(cnt == 1 and len(items) == 1, "1 件装备")
    one = items[0]
    chk(int(_int(one.value, 0)) == 1, "iItemUid 回流")
    chk(int(_int(one.value, 9)) == 3, "iLevel 回流")
    chk(int(_int(one.value, 2)) == 2, "iStarLvl 回流")
    chk(int(_int(one.value, 7)) == 100001, "iHeroId 回流")

    print("⑦ 推送字节")
    b1 = push_del_equip([9, 8])
    print("   20113 ->", b1.hex(" "))
    chk(len(b1) > 4, "删除推送非空")
    b2 = push_update_equip([e])
    chk(len(b2) > len(b1), "更新推送含装备体")

    print("⑧ 奖励应答")
    b = sc_reward(21332, [(1, 500), (10005, 2)])
    print("   21332 ->", b.hex(" ")[:100], "...")
    chk(len(b) > 8, "分解应答非空")

    print("⑨ 强化应答")
    b = sc_intensify(10, 2, 3000, 5)
    print("   21324 ->", b.hex(" "))
    fs, _ = parse_struct(b)
    inner = fs[0].value
    chk(int(_int(inner, 0)) == 10, "iTotalNum=10")
    chk(int(_int(inner, 3)) == 5, "iCurLevel=5")

    print("⑩ iAttrId 必须是池 id，不是 Attribute id（历史 bug 固化）")
    # 形态：主属性 池103(攻击 attr=1)、副属性 池9(暴击率 attr=24)
    # 若发出去的是 attrId(1/24)，客户端 GetValue_ByID 会查到池1(生命)/池24 —— 静默错乱
    e2 = {"iItemUid": 2, "iItemId": 100101, "iLevel": 0, "iStarLvl": 1,
          "iMasterPoolId": 103,
          "vMasterAttrList": [{"iAttrId": 1, "iValue": 15}],
          "vViceAttrList": [{"iAttrId": 24, "iValue": 159, "iPoolId": 9}]}
    body = sc_list([e2])
    fs, _ = parse_struct(body)
    inner = fs[0].value
    vec = _field(inner, 0)
    _cnt, items = vec.value
    one = items[0].value
    mvec = _field(one, 6)          # vMasterAttrList
    vvec = _field(one, 4)          # vViceAttrList
    chk(mvec is not None and mvec.typ == T_VEC, "有 vMasterAttrList")
    _c1, mlist = mvec.value
    mid = int(_int(mlist[0].value, 0))
    print("   主属性下发 iAttrId =", mid, "（应为池 103，不是 Attribute 1）")
    chk(mid == 103, "主属性 iAttrId = 池 id 103")
    chk(vvec is not None and vvec.typ == T_VEC, "有 vViceAttrList")
    _c2, vlist = vvec.value
    vid = int(_int(vlist[0].value, 0))
    print("   副属性下发 iAttrId =", vid, "（应为池 9，不是 Attribute 24）")
    chk(vid == 9, "副属性 iAttrId = 池 id 9")
    # 反向：用池 id 查配置，必须能取到行（客户端就是这么做的）
    import equip_sys as _es
    chk(_es._cfg().master_attr_pool(mid) is not None, "池 %d 在 EquipMasterAttrPool 里存在" % mid)
    chk(_es._cfg().vice_attr_pool(vid) is not None, "池 %d 在 EquipViceAttrPool 里存在" % vid)
    # 且池行里的 attr 必须与存档内部 attrId 一致（错位检测）
    row = _es._cfg().vice_attr_pool(vid)
    chk(int(row.get("m_ViceStateTypeid")) == 24,
        "池9 的 m_ViceStateTypeid = 24（与内部 attrId 一致）")

    print("⑪ 0 值标量字段必须写出（否则客户端读到 nil，格子图标空白）")
    # 客户端 CommonItemNew:_RefreshIcon 开头直接读 EquipData.iVaryEffectId 并做
    # `if R2 == 0` / `0 < R2` 判断；字段被省略时 Lua 拿到 nil，
    # 既不等于 0 也不能比较大小 → 图标分支被跳过 / 半途抛错。
    e3 = {"iItemUid": 3, "iItemId": 100101, "iLevel": 0, "iStarLvl": 1,
          "iMasterPoolId": 103,
          "vMasterAttrList": [{"iAttrId": 1, "iValue": 15}],
          "vViceAttrList": [{"iAttrId": 24, "iValue": 159, "iPoolId": 9}],
          "iHeroId": 0, "bLocked": 0, "iIntensifyExp": 0,
          "iVaryEffectId": 0, "iReforgeOneAttrId": 0,
          "iExclusiveEffectId": 0, "iExtraMasterAttrValue": 0}
    body = sc_list([e3])
    fs, _ = parse_struct(body)
    one = _field(fs[0].value, 0).value[1][0].value
    present = {f.tag for f in one}
    print("   实际写出的 tag:", sorted(present))
    for tag, nm in ((7, "iHeroId"), (8, "bLocked"), (9, "iLevel"),
                    (10, "iVaryEffectId"), (11, "iReforgeOneAttrId"),
                    (12, "iExclusiveEffectId"), (13, "iExtraMasterAttrValue")):
        chk(tag in present, "0 值字段 %s(tag%d) 被写出" % (nm, tag))
    # 而空**容器**必须仍然省略（写空容器会让后续元素错位，阶段269 的教训）
    chk(5 not in present, "空容器 vViceAttrMilepostCnt(tag5) 仍未写（正确）")
    # tag14 uiViceChangeAttrId 是标量（tc=8），0 值写出是正确的
    chk(14 in present, "标量 uiViceChangeAttrId(tag14) 0 值也写出（正确）")
    # 值确实是 0 而不是别的
    for tag in (10, 11, 12, 13):
        f = _field(one, tag)
        chk(f is not None and int(f.value) == 0, "tag%d 值为 0" % tag)

    print("\n%s（%d 处失败）" % ("ALL PASS" if not fails else "FAILED", len(fails)))
    return fails


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    _selftest()
