# -*- coding: utf-8 -*-
"""营地/建筑皮肤配置层（阶段534）——「哪些皮肤是真的、叫什么、属于谁」。

=================================================================
【真值来源（全部本地实证，不猜）】
=================================================================
`_docs/muf_export/CampNpcSkin.json`（26 行，主键 `m_SkinID`）是客户端
`CData_CampNpcSkin` 的全量导出。列：

    m_SkinID        皮肤 id（1..19 / 101..104 / 201..203 / 301..302）
    m_BelongNpc     所属营地 NPC id（配置列，不是建筑 id）
    m_Item          关联道具 id（0 = 默认皮肤，恒免费）
    m_Quality       卡片品质（3 默认 / 4 / 5）
    m_Icon          `Atlas_CallingStoneSkin` 图集 sprite 名
    m_NPCRes        场景资源名（如 scene_cd_summon_sktree）
    m_Root          场景挂点（Skin_Root/...）
    m_SkinType      4294967295 = SkinType.Default(-1)；1 = 普通付费皮
    m_mAccessDesc   本地化「获取途径」列，**整列不落盘**（m_m* 规则）
    m_OpenServerA~D / m_OpenTimeA~D   客户端可见性闸门（见模块尾注）

名字真源：`m_mName` 是本地化列、导出为 None。运行时由 `cfg469` 的 Item 表
`m_mItemName` 按 `m_Item` 关联（1201=芙蕾雅之树 / 1202=星门 /
1203=祈愿之树 / 1301=赫利俄斯 / 1302=覆海 / 1401=红胡子 / 1402=羽落 /
1501=胧烟阁）。默认皮肤（m_Item=0）没有道具，名字按截图与 NPC 语义补齐：
101=海伯利安（万神殿巨龙）、201=铜板与刀疤（矮人商会）、301=胧烟阁。
`_docs/cfg469/Item.json` 与 `WOR_Offline/server/cfg469.json` 双份互证。

=================================================================
【三个页签 / 四组 NPC 的映射（截图实证 + Panel_CampsiteNpcSkin#main/0）】
=================================================================
`UI/Campsite/Panel_CampsiteNpcSkin` proto main/0 instr 0030~0067 遍历
`CData_CampNpcSkin:GetAll()`，按 `m_BelongNpc` 分组；instr 0079~0141
给四组 NPC 分别找 `light/Point light*` 灯光对象，键为
`1001010 / 60141 / 20114 / 20130`。客户端可见性还要过
`mtActivityData:IsInvisibleCampsiteSkin(skinId)`（instr 0051~0057）。

    截图页签       NPC id      建筑/界面            截图 3 件          获取途径
    召唤石         1001010      ID_FORM_LOTTERY     2,3,4              巅峰商店购买获得
    万神殿         60141        ID_FORM_DEITYBEAST  101,102,103         参与限时活动获得
    矮人商会       20114        ID_FORM_UNITYSHOP   201,202,203         购买限时活动礼包获得
    （交易/商栈） 20130        ID_FORM_CAMPSITESHOP 301,302             （第四组，配置存在）

★ 注意 `m_Item` 与 skinId 不是同一个数：2→1201、3→1202、4→1203、
101→0、102→1301、103→1302、201→0、202→1401、203→1402。
「发放物品」按钮若按 skinId 发道具会发错东西（这是阶段513 踩过的坑）。

=================================================================
【为什么 10102 必须带两个字段】
=================================================================
`GameData/PlayerData#main/55` instr 0477~0517：
    `vSkinList`(tag101, vec<int>) -> m_CampsiteNpcSkinList  （拥有集合）
    `mNPCSkin` (tag102, map<int,int>) -> m_CampsiteNpcSkinMap（npcId→穿着）
`HasCampsiteNpcSkin(skinId)`（main/63）线性查前者；
`GetCampsiteNpcSkinId(npcId)`（main/64）查后者，查不到则按
`CData_CampNpcSkin` 里 `m_SkinType == SkinType.Default(-1)` 生成默认表。

缺省语义：10102 不带这两个 tag 时，`m_CampsiteNpcSkinList` / `m_CampsiteNpcSkinMap`
都是 nil ⇒ `HasCampsiteNpcSkin` 恒 false ⇒ 面板全灰「未拥有」（用户截图现状）。

=================================================================
【协议族（_docs/proto_all.json / proto2.json 逐字段核对）】
=================================================================
    22043 GetCampsiteSkinList_CS   {}
    22044 GetCampsiteSkinList_SC   {vSkinList: vec:8, mNPCSkin: map:8,8}
    22045 PutOnCampsiteSkin_CS    {iSkinId tag0:8}
    22046 PutOnCampsiteSkin_SC    {}   ← 但客户端 handler 解的是 CS 字节，见下
    22047 PutOffCampsiteSkin_CS   {iSkinId tag1:8}  ★ tag 是 1 不是 0
    22048 PutOffCampsiteSkin_SC   {}
    20226 Push_Campsite_Skin_Add  {iSkinId tag0:8}

`GameData/CampsiteData#main/80`（22046 的 handler）与 main/82（22048）：
    sdp.unpack(R3, MTTDProto.Cmd_CampBuilding_PutOnCampsiteSkin_CS)
    → iSkinId > 0 → CData_CampNpcSkin:GetValue_BySkinID → mtPlayerData:SetCampsiteNpcSkin(
        cfg.m_BelongNpc, iSkinId)   （脱：第三参数传 nil）
    → EventCenter:Broadcast(Campsite_Npc_Skin_Changed)
⇒ **SC 必须回显 CS 的字节**（否则 unpack 出 nil，本地不落地、UI 不刷）。
   这是与阶段513 的 22304（客户端完全不读）完全不同的坑。

`main/83` 是 20226 的 handler：AddCampsiteNpcSkin(iSkinId) + 同一广播；
`Panel_CampsiteNpcSkin#main/13` 的穿戴按钮还会二次判 `HasCampsiteNpcSkin`。

=================================================================
【自检】 python campskin_cfg.py
=================================================================
"""
import io
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_HERE))
sys.path.insert(0, _HERE)
sys.stdout.reconfigure(encoding="utf-8")

CFG = os.path.join(_ROOT, "_docs", "muf_export", "CampNpcSkin.json")
_ITEM_JSON = os.path.join(_HERE, "cfg469.json")
_FALLBACK_ITEM = os.path.join(_ROOT, "_docs", "cfg469", "Item.json")

# NPC -> 建筑信息（截图文案 + CampNpc.json 的 m_NPCAssociatedinterface/m_Root）
GROUPS = {
    1001010: {"slot": "summon", "tab": "召唤石", "building": "召唤石",
              "interface": "ID_FORM_LOTTERY", "root": "static_sunmmon_root",
              "access": "巅峰商店购买获得", "featured": (2, 3, 4)},
    60141: {"slot": "pantheon", "tab": "万神殿", "building": "万神殿",
            "interface": "ID_FORM_DEITYBEASTMAINNEW", "root": "character_root/60141",
            "access": "参与限时活动获得", "featured": (101, 102, 103)},
    20114: {"slot": "dwarf", "tab": "矮人商会", "building": "矮人商会",
            "interface": "ID_FORM_UNITYSHOP", "root": "character_root/20012",
            "access": "购买限时活动礼包获得", "featured": (201, 202, 203)},
    20130: {"slot": "trade", "tab": "商栈", "building": "营地商栈",
            "interface": "ID_FORM_CAMPSITESHOP", "root": "character_root/20130",
            "access": "限时活动获得", "featured": ()},
}

# 默认皮肤（m_Item=0）的名字：Item 表里没有，按客户端语义/截图补齐。
DEFAULT_NAMES = {
    1: "召唤石",         # 1001010 的初始召唤石（截图未出现，列表首项）
    101: "海伯利安",     # 万神殿巨龙，截图第二页首项
    201: "铜板与刀疤",   # 矮人商会，截图第三页首项
    301: "商栈·默认",    # 商栈（第四组，配置里 m_mName 不落盘）
}

QUALITY_NAME = {3: "稀有", 4: "史诗", 5: "传说", 6: "神话"}
SKINTYPE_DEFAULT = 4294967295  # uint32(-1) = SkinType.Default

_CACHE = {}


def _int(v, d=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return d


def _rows():
    """CData_CampNpcSkin 全行（dict），按 skinId 升序。"""
    if "rows" in _CACHE:
        return _CACHE["rows"]
    try:
        d = json.load(io.open(CFG, encoding="utf-8"))
        rows = [dict(zip(d["hdr"], r)) for r in d["rows"]]
    except Exception as e:  # noqa: BLE001
        print("[campskin_cfg] 读 CampNpcSkin 失败: %r" % (e,), file=sys.stderr)
        rows = []
    _CACHE["rows"] = sorted(rows, key=lambda r: _int(r.get("m_SkinID")))
    return _CACHE["rows"]


def _item_names():
    """{itemId: 中文名}。优先服务端 cfg469.json，回退 _docs/cfg469/Item.json。"""
    if "items" in _CACHE:
        return _CACHE["items"]
    out = {}
    try:
        d = json.load(io.open(_ITEM_JSON, encoding="utf-8"))
        t = (d.get("tables") or {}).get("Item") or {}
        h, rows = t.get("hdr") or [], t.get("rows") or []
        for r in rows:
            x = dict(zip(h, r))
            iid, nm = _int(x.get("m_ItemId")), x.get("m_mItemName")
            if iid > 0 and nm:
                out[iid] = nm
    except Exception as e:  # noqa: BLE001
        print("[campskin_cfg] cfg469.json 读名字失败: %r" % (e,), file=sys.stderr)
    if not out:
        try:
            d = json.load(io.open(_FALLBACK_ITEM, encoding="utf-8"))
            for r in d["rows"]:
                x = dict(zip(d["hdr"], r))
                iid, nm = _int(x.get("m_ItemId")), x.get("m_mItemName")
                if iid > 0 and nm:
                    out[iid] = nm
        except Exception as e:  # noqa: BLE001
            print("[campskin_cfg] Item.json 读名字失败: %r" % (e,), file=sys.stderr)
    _CACHE["items"] = out
    return out


def item_name(skin_id):
    """皮肤中文名。m_Item>0 走 Item 表；默认皮肤走 DEFAULT_NAMES；末级回退。"""
    r = skin_row(skin_id) or {}
    iid = _int(r.get("m_Item"))
    if iid > 0:
        nm = _item_names().get(iid)
        if nm:
            return nm
    sid = _int(skin_id)
    if sid in DEFAULT_NAMES:
        return DEFAULT_NAMES[sid]
    g = GROUPS.get(_int(r.get("m_BelongNpc"))) or {}
    return "%s·皮肤%d" % (g.get("tab") or "营地", sid)


def skin_row(skin_id):
    sid = _int(skin_id)
    for r in _rows():
        if _int(r.get("m_SkinID")) == sid:
            return r
    return {}


def is_valid(skin_id):
    return bool(skin_row(skin_id))


def is_default(skin_id):
    r = skin_row(skin_id)
    return bool(r) and (_int(r.get("m_SkinType")) == SKINTYPE_DEFAULT
                        or _int(r.get("m_Item")) == 0)


def default_map():
    """{npcId: 默认 skinId}。与 PlayerData#main/64 的生成规则一致。"""
    out = {}
    for r in _rows():
        if _int(r.get("m_SkinType")) == SKINTYPE_DEFAULT:
            out[_int(r.get("m_BelongNpc"))] = _int(r.get("m_SkinID"))
    return out


def group_of(skin_id):
    return GROUPS.get(_int((skin_row(skin_id) or {}).get("m_BelongNpc"))) or {}


def catalog(only_featured=False):
    """GM 面板目录：26 行全量（或只给截图 9 件）。

    每行字段与 `gm_skin.catalog()` 的口径对齐，前端可直接复用表格渲染：
      skinId / name / npcId / slot / tab / building / quality / qualityName /
      skinType / isDefault / itemId / icon / res / root / access / featured /
      openServers（可见性闸门原始串，供体检用）
    """
    out = []
    for r in _rows():
        sid = _int(r.get("m_SkinID"))
        npc = _int(r.get("m_BelongNpc"))
        g = GROUPS.get(npc) or {}
        feat = sid in (g.get("featured") or ())
        if only_featured and not feat:
            continue
        q = _int(r.get("m_Quality"))
        st = _int(r.get("m_SkinType"))
        out.append({
            "skinId": sid,
            "name": item_name(sid),
            "npcId": npc,
            "slot": g.get("slot", ""),
            "tab": g.get("tab", "未分组"),
            "building": g.get("building", ""),
            "quality": q,
            "qualityName": QUALITY_NAME.get(q, "品质%d" % q),
            "skinType": "Default" if st == SKINTYPE_DEFAULT else "Normal",
            "isDefault": st == SKINTYPE_DEFAULT,
            "itemId": _int(r.get("m_Item")),
            "icon": r.get("m_Icon") or "",
            "res": r.get("m_NPCRes") or "",
            "root": r.get("m_Root") or "",
            "access": g.get("access", ""),
            "featured": feat,
            "openServers": {
                "A": r.get("m_OpenServerA") or "", "B": r.get("m_OpenServerB") or "",
                "C": r.get("m_OpenServerC") or "", "D": r.get("m_OpenServerD") or ""},
        })
    return out


def item_to_skin(item_id):
    """获取渠道用：道具 id -> 皮肤 id（m_Item 反查）。0 / 未知返回 0。"""
    iid = _int(item_id)
    if iid <= 0:
        return 0
    for r in _rows():
        if _int(r.get("m_Item")) == iid:
            return _int(r.get("m_SkinID"))
    return 0


def summary():
    d = default_map()
    return {"rows": len(_rows()), "groups": len(GROUPS),
            "featured": len(catalog(True)), "defaults": d,
            "names": len(_item_names())}


if __name__ == "__main__":
    import campskin_store  # noqa: F401  自检里要用

    fails = []

    def ck(name, cond, detail=""):
        print(("PASS  " if cond else "FAIL  ") + name
              + ("" if cond else "  %s" % (detail,)))
        if not cond:
            fails.append(name)

    rows = _rows()
    print("=== 营地皮肤配置自检 ===")
    print("  %d 行 / %d 组 / 名字表 %d 项"
          % (len(rows), len(GROUPS), len(_item_names())))
    ck("配置 26 行", len(rows) == 26, len(rows))
    ck("4 组 NPC 都有默认皮肤", set(default_map()) == set(GROUPS),
       sorted(default_map()))
    ck("默认皮肤 id = 1/101/201/301",
       sorted(default_map().values()) == [1, 101, 201, 301], default_map())
    ck("截图 9 件齐全", len(catalog(True)) == 9,
       [(r["tab"], r["skinId"], r["name"]) for r in catalog(True)])
    print("  目录（截图 9 件）：")
    for r in catalog(True):
        print("    %-6s skin=%-4d %-8s item=%-5d %s"
              % (r["tab"], r["skinId"], r["name"], r["itemId"], r["access"]))
    ck("每个皮肤都有名字", all(r["name"] for r in catalog()))
    ck("每个付费皮肤都有 itemId",
       all(r["itemId"] > 0 for r in catalog() if not r["isDefault"]),
       [r["skinId"] for r in catalog() if not r["isDefault"] and r["itemId"] <= 0])
    ck("名字回退不重复", len({r["name"] for r in catalog()}) == len(catalog()),
       [r["name"] for r in catalog()])
    ck("item→skin 反查正确（1201→2 / 1301→102 / 1401→202）",
       (item_to_skin(1201), item_to_skin(1301), item_to_skin(1401)) == (2, 102, 202),
       (item_to_skin(1201), item_to_skin(1301), item_to_skin(1401)))
    print()
    print("FAIL (%d)" % len(fails) if fails else "ALL PASS")
    raise SystemExit(1 if fails else 0)
