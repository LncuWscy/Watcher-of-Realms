# -*- coding: utf-8 -*-
"""阶段500 · **公会核心协议**（21401/21402 + 建会 / 入会 / 成员 / 详情 / 排行）。

=================================================================
【一句话】客户说「公会里面的龙什么都没有」，第一层原因**不在龙，在这里**：
  只要 `IsHaveUnion()` 判假，公会面板连 DataInit 都不会跑，Boss 页根本不存在。

【客户端判据 —— `GameData/UnionData` 反汇编（lua chunk 常量池，A 级证据）】
    IsHaveUnion() =  m_UnionInfo.iUnionId ~= nil
                 and m_SelfUnionInfo.iPostId ~= nil
                 and #m_vMembers > 0
  ★ 三件**全要**。少一件 = 公会面板打不开 = 「公会里什么都没有」。
  ★ 注意 `~= nil`：`iPostId = 0` 在 Lua 里也是「有值」。
    所以服务端**不能**用「写个 0 占位」糊弄第二件 —— 那会让客户端以为自己在公会里，
    然后拿 post=0 去查 CData_Union[0] 的权限表，又是一堆 nil 索引。
    本模块的纪律：**没有公会就整个 stUnionInfo/stSelfUnionInfo 都不发**。

【数据入口对照表（同一份反汇编里 DataInit 分支的原文顺序）】
    stUnionInfo        -> m_UnionInfo            （CmdUnionBriefData）
    stSelfUnionInfo    -> m_SelfUnionInfo        （CmdUnionSelfData）
    iLastWeekActive    -> mtUnionDividendData:SetLastWeekActive
    iUnionWelfareFlag  -> SetUnionWelFareFlag
    selfInfo.iLastExitTime -> m_iLastExitTime
    ipairs(vMembers)   -> m_vMembers             （按 stPlayerIdType.iUid 入表）
    vApplyerList       -> m_vApplyList / mtUnionData:GetUnionApolicationTime(iTime)
    vInviteList        -> m_vInviteList
    vBeInviteList      -> m_vBeInviteList
    mBossInfo          -> mtUnionBossData:SetBossInfoGroup
    mWeekBossInfo      -> mtUnionWeekBossData:SetBossInfoGroup
    mTwoHeadsBossData  -> mtUnionTwoHeadsBossData
    mvWeekBossUsedHeroBaseId / vWeekBoss3StageIds / mUnionEquipPlan / mUnionEquipPlanPower
                       -> SetWeekBossUsedHeroes / SetFightedStageIdsBoss3 / SetSavedTeamEquipsBoss3
    stGVGBrief.iScore  -> CData_UnionConfig:GetNumber(iUnionBattleInitialScore)
    vItem              -> _RefreshItem -> RefreshLocalFlagData
  ⇒ 这张表就是本模块 `sc_fields()` 的**验收清单**：每个键都得有值或显式省略。

【建会/改名的字段来源也是反汇编，不是猜的】
  `Cmd_Union_Create_CS.stBaseAttr` 的读写顺序在常量池里是
      sUnionName / sUnionSecondName / iJoinType / iLanguageId / iTagId /
      sBulletin / sInnerMessage / iBannerBgId / iBannerId / iJoinFightPowerLimit
  —— 与 proto2 的 `UnionBaseAttr` 十个字段**逐个对得上**（tag 0..9）。
  所以本模块按 **字段名** 从 proto2 查 tag，不手抄 tag 号。

=================================================================
【为什么 21402 里有一半字段是「空着也不报错」的】
  proto2 的写字节规则是「默认值整段省略」（见 proto2.enc 的注释）。
  容器空 = 一个字节不写 = 客户端读到 nil。
  对 `mBossInfo` 这种 map，客户端 `SetBossInfoGroup(msg)` 拿到 nil 会自己兜底成 `{}`；
  但对 `vMembers` 这类**要被 `#` 取长度**的容器，nil 会直接抛 Lua 错误
  —— 而客户端 handler 外面包着 xpcall，错误被吞 = 面板静默不刷新。
  所以下面每个字段都标了「A 级（有直接证据）/ B 级（推断）」，并按开关决定发不发。

【开关】
    WOR_UNION_RI=minimal   （默认）只发 A 级字段
    WOR_UNION_RI=full      额外发推断字段（vSevenActive / mBossData / mBossFirstPass）
    WOR_UNION_RI=0         整个公会不发（回到阶段499 行为，出问题退这一档）

=================================================================
【分层纪律】
    配置层 union_cfg    只读 muf 表
    状态层 union_state  只动 gamedata.doc()["meta500"]["union"]
    协议层 **本文件**    CS 解析 -> 调状态层 -> 造 SC + 塞 ctx 推送
    线路层 handlers.py  只做 HANDLERS 合并与 post_push 转发（Lead 独占）

  本文件**只写自己**：不改 handlers.py / 不改 union_state / 不改 union_boss。
  21402 里属于别人（公会龙 tag6、周Boss tag9、双子 tag13）的字段，
  用 `_extra_sc_fields()` 去问对应模块要 `sc_init_fields()` —— 谁有就用谁的。

自检：python union_handlers.py（临时存档，绝不碰玩家真档）
"""
import os
import sys
import copy
import random

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import gamedata
import proto2
import union_cfg
import union_state as us
from sdp import (T_MAP, T_NEG, T_POS, T_SBEG, T_SEND, T_STR, T_VEC,
                 parse_struct, w_header, w_pos, w_sbeg, w_send, w_varint)

sys.stdout.reconfigure(encoding="utf-8")

# ---------------------------------------------------------------- op 表
# CS -> SC 全部 +1（阶段336 实测 46/46 命中）
OP_INIT_CS, OP_INIT_SC = 21401, 21402          # Union_GetInit   ← 全公会面板的闸门
OP_CREATE_CS, OP_CREATE_SC = 21403, 21404      # Union_Create
OP_JOIN_CS, OP_JOIN_SC = 21405, 21406          # Union_Join
OP_HANDLEJOIN_CS, OP_HANDLEJOIN_SC = 21407, 21408   # Union_HandleJoin（会长审批）
OP_QUIT_CS, OP_QUIT_SC = 21409, 21410          # Union_Quit
OP_UPDATEATTR_CS, OP_UPDATEATTR_SC = 21411, 21412   # Union_UpdateAttr
OP_APPOINT_CS, OP_APPOINT_SC = 21413, 21414    # Union_Appoint（改职位）
OP_DISSOLVE_CS, OP_DISSOLVE_SC = 21415, 21416  # Union_Dissolve
OP_KICK_CS, OP_KICK_SC = 21417, 21418          # Union_KickOut
OP_SEARCH_CS, OP_SEARCH_SC = 21425, 21426      # Union_Search
OP_RECOMMEND_CS, OP_RECOMMEND_SC = 21427, 21428     # Union_Recommend
OP_RANK_CS, OP_RANK_SC = 21429, 21430          # Union_Rank
OP_DETAIL_CS, OP_DETAIL_SC = 21431, 21432      # Union_GetDetail
OP_REFUSEINVITE_CS, OP_REFUSEINVITE_SC = 21435, 21436   # Union_RefuseInvite
OP_SHOP_INFO_CS, OP_SHOP_INFO_SC = 21461, 21462         # Union_ShopInfo
OP_SHOP_BUY_CS, OP_SHOP_BUY_SC = 21463, 21464           # Union_ShopBuy

# 推送（本模块只发「公会本体」那一族；Boss 族的 20130/20131/20220/20366 归 union_boss/union_weekboss）
PUSH_APPLY = 20121        # Cmd_Push_Union_ApplyListUpdate
PUSH_MEMBER_POST = 20122  # Cmd_Push_Union_MemberPostUpdate
PUSH_INVITE = 20123       # Cmd_Push_Union_InviteListUpdate
PUSH_BASE_ATTR = 20124    # Cmd_Push_Union_BaseAttrUpdate
PUSH_EXTRA_ATTR = 20125   # Cmd_Push_Union_ExtraAttrUpdate
PUSH_BEINVITE = 20126     # Cmd_Push_Union_BeInviteListUpdate
PUSH_DISSOLVE = 20128     # Cmd_Push_Union_Dissolve
PUSH_MEMBER_LIST = 20129  # Cmd_Push_Union_MemberListUpdate

# 公会币（`Item` 表 id=28「公会币」，见 cfg469.item(28)；`UnionRaise.m_RaiseReward` 发的就是它）
UNION_COIN = 28
# 公会活跃度（`Item` 表 id=12；vItem 里也带上，客户端公会页的经验条要读）
UNION_ACTIVE = 12

# 名字长度上下限来自 `UnionConfig.iUnionName`（实测 "4;20"）
NAME_MIN, NAME_MAX = 4, 20


def mode():
    """见模块头【开关】。"""
    return os.environ.get("WOR_UNION_RI", "minimal").strip().lower()


def _off():
    return mode() in ("0", "off", "none", "false")


def _full():
    return mode() in ("full", "all", "1", "true")


# ---------------------------------------------------------------- proto2 反射
def _tags(sc_or_struct):
    """{字段名: tag}。SC 传 int，结构传名字。**不手抄 tag 号**（dump.cs 有跳号）。"""
    if isinstance(sc_or_struct, int):
        spec = proto2.sc_spec(sc_or_struct) or {}
        fields = spec.get("fields") or []
    else:
        fields = proto2.struct_fields(sc_or_struct) or []
    return {f["name"]: int(f["tag"]) for f in fields}


ATTR_TAG = _tags("UnionBaseAttr")
BRIEF_TAG = _tags("CmdUnionBriefData")
MEMBER_TAG = _tags("CmdUnionMemberData")
SELF_TAG = _tags("CmdUnionSelfData")
SIMPLE_TAG = _tags("CmdUnionSimpleData")
PLAYER_TAG = _tags("PlayerIDType")
TIME_TAG = _tags("CmdPlayerTimeData")

NAMES_21402 = set(_tags(OP_INIT_SC))
NAMES_21404 = set(_tags(OP_CREATE_SC))


# ---------------------------------------------------------------- CS 解析
def _top(cs):
    """CS 字节 -> 顶层字段列表（剥掉外层 SBeg）。"""
    if not cs:
        return []
    try:
        fs, _ = parse_struct(cs)
    except Exception:  # noqa: BLE001
        return []
    if len(fs) == 1 and fs[0].typ == T_SBEG:
        return fs[0].value
    return fs


def _field(fields, tag):
    for f in fields or []:
        if f.tag == tag:
            return f
    return None


def _sub(fields, tag):
    """取一个嵌套结构（T:xxx）的子字段列表。"""
    f = _field(fields, tag)
    if f is not None and f.typ == T_SBEG:
        return f.value
    return []


def _int(fields, tag, default=0):
    f = _field(fields, tag)
    if f is None:
        return default
    try:
        return int(f.value)
    except (TypeError, ValueError):
        return default


def _str(fields, tag, default=""):
    f = _field(fields, tag)
    if f is None:
        return default
    v = f.value
    if isinstance(v, (bytes, bytearray)):
        try:
            return bytes(v).decode("utf-8")
        except UnicodeDecodeError:
            return default
    return str(v)


def _vec_ints(fields, tag):
    f = _field(fields, tag)
    if f is None or f.typ != T_VEC:
        return []
    out = []
    for it in f.value[1]:
        try:
            out.append(int(it.value))
        except (TypeError, ValueError):
            continue
    return out


def _player(fields, tag):
    """T:PlayerIDType -> (zoneId, uid)。"""
    sub = _sub(fields, tag)
    return _int(sub, PLAYER_TAG["iZoneId"], 0), _int(sub, PLAYER_TAG["iUid"], 0)


def _player_dict(zone=0, uid=0):
    """PlayerIDType 两个字段都是 req（必写），所以永远带上 zone/uid 两个键。"""
    return {"iZoneId": int(zone or 0), "iUid": int(uid or 0)}


# ---------------------------------------------------------------- 手工 map 写字节
# 【为什么要手写】
#   proto2.json 里有一批字段的元素类型是 `TB`（客户端没导出 InnerType），
#   其中包括 `CmdUnionMemberData.mBossData` 与 `CmdUnionMemberData.vSevenActive`。
#   对 TB 字段，proto2 只认 `{"__raw": bytes}`（见 proto2._enc_fields 第一段注释）；
#   给 dict 会被当 map 编码、给 list 会被当 CmdIDNum 猜 —— 两种都会写出坏结构。
def raw_map(tag, pairs):
    """map<uint, struct> 的权威字节。pairs = [(int 键, 结构体字节)]。"""
    out = bytearray(w_header(tag, T_MAP))
    out += w_varint(len(pairs))
    for k, body in pairs:
        out += w_pos(0, int(k))
        out += body
    return bytes(out)


def raw_struct(name, values):
    """一个完整结构元素：SBeg(0) + 字段 + SEnd(0)。"""
    return w_sbeg(0) + proto2.enc_struct(name, values) + w_send(0)


def raw_vec_struct(tag, name, rows):
    """vec<struct> 的权威字节。"""
    out = bytearray(w_header(tag, T_VEC))
    out += w_varint(len(rows))
    for r in rows:
        out += raw_struct(name, r)
    return bytes(out)


# ---------------------------------------------------------------- 小工具
def _member_uid(m):
    try:
        return int((m.get("stPlayerIdType") or {}).get("iUid") or m.get("uid") or 0)
    except (TypeError, ValueError):
        return 0


def _member_zone(m):
    try:
        return int((m.get("stPlayerIdType") or {}).get("iZoneId") or m.get("zone") or 0)
    except (TypeError, ValueError):
        return 0


def my_power():
    """本角色战力 = 编队里每个英雄的 iPower 之和。

    ★ 不自己算属性：`hero.iPower` 是战斗属性管线（battle_attr）算好的权威值，
      这里只做求和。算不出来就 0 —— 公会总战力显示 0 比显示一个错数好。
    """
    total = 0
    try:
        _tid, team = gamedata.team()
        for t in team or []:
            h = gamedata.hero(t[0]) if not isinstance(t, dict) else None
            if h:
                total += int(h.get("iPower") or 0)
    except Exception:  # noqa: BLE001
        return 0
    return total


def _clamp_name(name):
    """公会名长度夹到 `UnionConfig.iUnionName`（4;20）。空名给默认名。"""
    name = (name or "").strip()
    if not name:
        name = _default_name()
    if len(name) < NAME_MIN:
        name = (name + "同盟公会")[:NAME_MIN] if len(name) < NAME_MIN else name
        while len(name) < NAME_MIN:
            name += "盟"
    return name[:NAME_MAX]


def _default_name():
    env = os.environ.get("WOR_UNION_NAME")
    if env:
        return env.strip()
    # 单人本地服：默认用「<角色名>的同盟」，长度不够由 _clamp_name 补
    return "%s的同盟" % (us.my_name() or "玩家")


def _default_tag():
    """公会简称（`sUnionSecondName`）。长度取 `UnionConfig.iUnionAbbreviation`（实测 4）。"""
    n = union_cfg.union_config("iUnionAbbreviation", 4)
    n = int(n) if isinstance(n, int) and n > 0 else 4
    return (_clamp_name(_default_name())[:n]).ljust(n, "盟")


def _guild_shop_state():
    """Persist one weighted offer per column, with personal weekly limits."""
    personal = us.root().setdefault('unionPersonal', {})
    shop = personal.get('shop')
    if not isinstance(shop, dict):
        shop = copy.deepcopy(us.union().get('shop') or {})
        personal['shop'] = shop
    week = us.week_index()
    if shop.get('schema') != 2 or shop.get('week') != week:
        groups = {}
        for pid, row in sorted(union_cfg.guild_shop().items()):
            if int(row.get('m_PutOnShelf') or 0) > 0 and int(row.get('m_Weights') or 0) > 0:
                groups.setdefault(int(row['m_ShopColumnsID']), []).append(row)
        old_bought = (shop.get('bought') or {}) if shop.get('week') == week else {}
        legacy = shop.get('schema') != 2
        rng = random.Random('guild-shop:%d:%d' % (us.my_uid(), week))
        selections, discounts, bought = {}, {}, {}
        for column, candidates in sorted(groups.items()):
            # Keep successful purchases made by the old product-id protocol.
            prior = [r for r in candidates if int(old_bought.get(str(r['m_ID']), 0)) > 0] if legacy else []
            row = prior[0] if prior else rng.choices(
                candidates, weights=[int(r['m_Weights']) for r in candidates])[0]
            key = str(column)
            selections[key] = int(row['m_ID'])
            weighted = row.get('m_Discount') or [[10000, 1]]
            discounts[key] = int(rng.choices(weighted, weights=[int(d[1]) for d in weighted])[0][0])
            bought[key] = sum(int(old_bought.get(str(r['m_ID']), 0)) for r in candidates) if legacy else 0
        shop.clear()
        shop.update(schema=2, week=week, selections=selections, discounts=discounts,
                    bought=bought, refreshTime=(week * 7 - 3) * 86400)
        us.mark()
    us.union()['shop'] = shop
    return shop


def _guild_shop_grids():
    """GridId is m_ShopColumnsID, ProductId is the selected GuildShop.m_ID."""
    shop = _guild_shop_state()
    return [{'iGridId': int(key), 'iProductId': int(pid),
             'iBoughtNum': proto2.force0(int(shop['bought'].get(key, 0))),
             'iDiscount': int(shop['discounts'][key])}
            for key, pid in sorted(shop['selections'].items(), key=lambda p: int(p[0]))]


def _guild_shop_row(grid_id):
    pid = _guild_shop_state()['selections'].get(str(int(grid_id)))
    return union_cfg.guild_shop().get(int(pid or 0))


def _guild_shop_pairs(value):
    """解析 GuildShop 的 "itemId,num;..." 奖励/价格串。"""
    out = []
    for part in str(value or "").split(";"):
        if not part.strip():
            continue
        bits = part.split(",")
        if len(bits) < 2:
            return []
        try:
            item_id, count = int(bits[0]), int(bits[1])
        except (TypeError, ValueError):
            return []
        if item_id <= 0 or count <= 0:
            return []
        out.append((item_id, count))
    return out


def h_shop_buy(ctx):
    """21463 purchases the selected column, never an arbitrary candidate product."""
    fields = _top((ctx or {}).get("cs") or b"")
    grid_id = _int(fields, 0, 0)
    count = _int(fields, 1, 0)
    result_num = 0
    with gamedata._lock:
        row = _guild_shop_row(grid_id)
        if row and 0 < count <= 99 and int(us.union()['level']) >= int(row['m_GuildLevel']):
            shop = _guild_shop_state()
            key = str(grid_id)
            already = int(shop['bought'].get(key, 0))
            goods = _guild_shop_pairs(row['m_Commodity'])
            price_item, base_price = map(int, row['m_Price'][0])
            discount = int(shop['discounts'][key])
            price = (base_price * discount // 10000) * count
            balance = union_wallet().get(UNION_COIN, 0)
            if (int(row['m_limitType']) == 2 and goods and price_item == UNION_COIN
                    and price > 0 and count <= int(row['m_limitNum']) - already
                    and balance >= price):
                snapshot = copy.deepcopy(gamedata.doc())
                try:
                    import shop_sys
                    import shop_handlers
                    _set_wallet(UNION_COIN, balance - price)
                    grants = []
                    for iid, amount in goods:
                        kind, detail = shop_sys.grant(iid, amount * count)
                        grants.append({'kind': kind, 'itemId': iid, 'num': amount * count, 'detail': detail})
                    box = shop_handlers._grant_box(grants)
                except Exception:
                    gamedata.doc().clear()
                    gamedata.doc().update(snapshot)
                    raise
                shop['bought'][key] = already + count
                us.mark()
                ctx['shop_push'] = box
                ctx['union_shop_purchase_push'] = {'wallet': balance - price}
                result_num = count
    body = proto2.enc_wrap(OP_SHOP_BUY_SC,
                           {"iGridId": grid_id, "iNum": proto2.force0(result_num)})
    return body, "Union_ShopBuy_SC(%d x%d)" % (grid_id, result_num)


def h_shop_info(ctx):
    """21461 -> 21462 公会商店货架。配置行按分类由客户端筛选。"""
    grids = _guild_shop_grids()
    shop = _guild_shop_state()
    return (proto2.enc_wrap(OP_SHOP_INFO_SC,
                       {"vShopGrid": grids,
                        "iLastRefreshTime": int(shop.get("refreshTime") or 0)}),
            "Union_ShopInfo_SC(%d 件商品)" % len(grids))


# ---------------------------------------------------------------- 状态迁移
def _sync_self(u=None):
    """把「我」的成员行与 u["post"] 对齐，并刷新公会总战力。

    幂等：反复调用不会多出成员、不会改别人的 post。
    """
    u = us.union() if u is None else u
    m = us.self_member()
    post = int(u.get("post") or m.get("post") or union_cfg.POST_MASTER)
    if int(m.get("post") or 0) != post:
        m["post"] = post
        us.mark()
    if not int(u.get("post") or 0):
        u["post"] = post
        us.mark()
    pw = my_power()
    if int(m.get("power") or 0) != pw:
        m["power"] = pw
    u["totalFightPower"] = sum(int(x.get("power") or 0)
                               for x in (u.get("members") or []))
    return u


def ensure_union(name=None, tag=None):
    """Refresh existing membership; reading guild data never creates one."""
    u = us.union()
    if int(u.get("id") or 0) > 0:
        _sync_self(u)
        return u
    return u


def _next_union_id(u):
    """公会 id：单人服只需要「非 0 且稳定」。

    取分钟级时间戳会让每次重建都换 id（客户端会把旧 id 的缓存全丢掉）；
    用 `createTime` 派生的固定值更稳，但同时要避开 0/1（1 常被配置当哨兵）。
    """
    base = int(u.get("createTime") or 0) or us.now()
    return max(2, 100000 + base % 900000)


def create_union(name=None, tag=None, attr=None):
    """建会（幂等：已在公会里就直接返回，不重建、不清成员）。

    `attr` 是 21403 CS 的 stBaseAttr 原文（{sUnionName: ...} 这种客户端真名）。
    """
    u = us.union()
    if int(u.get("id") or 0) > 0:
        _sync_self(u)
        return u

    attr = dict(attr or {})
    nm = _clamp_name(attr.get("sUnionName") or name or "")
    tg = (attr.get("sUnionSecondName") or tag or _default_tag())
    tg = (tg or "").strip()[:8] or _default_tag()

    u["id"] = _next_union_id(u)
    u["name"] = nm
    u["tag"] = tg
    u["banner"] = int(attr.get("iBannerId") or 0)
    u["bannerBg"] = int(attr.get("iBannerBgId") or 0)
    u["joinType"] = int(attr.get("iJoinType") or 0)
    u["languageId"] = int(attr.get("iLanguageId") or 0)
    u["bulletin"] = str(attr.get("sBulletin") or "")
    u["innerMessage"] = str(attr.get("sInnerMessage") or "")
    u["joinPowerLimit"] = int(attr.get("iJoinFightPowerLimit") or 0)
    u.setdefault("meta", {})["tagId"] = int(attr.get("iTagId") or 0)
    u["level"] = int(u.get("level") or 1)
    u["createTime"] = int(u.get("createTime") or 0) or us.now()
    u["dissolveTime"] = 0
    u["post"] = union_cfg.POST_MASTER
    u["members"] = list(u.get("members") or [])
    # 成员表里「我」这一条必须存在且是会长（IsHaveUnion 第三件）
    _sync_self(u)
    union_wallet(u)
    us.mark()
    print("[union_handlers] 建会 id=%s name=%s 成员=%d"
          % (u["id"], u["name"], len(u["members"])))
    return u


def union_wallet(u=None):
    """公会内货币（21402 tag7 `vItem`）活引用：{itemId(int): num}。

    ★ 为什么至少有公会币 0 这一条：
      客户端 `_RefreshItem(msg.vItem)` 之后拿 `GetItemNumById(28)` 去写公会页的
      公会币数字。整个 vItem 省略时它拿到 nil，`tonumber(nil)` 之后加/减会 NaN。
      给一条 `iItemId=28, iNum=0`（用 force0 显式写 0）比省略安全。
    """
    u = us.union() if u is None else u
    box = u.setdefault("items", {})
    if not isinstance(box, dict):
        box = {}
        u["items"] = box
    # Old generic rewards stored guild coins in the bag, apart from the guild
    # wallet. Move that real stack once; subsequent reads cannot credit it twice.
    with gamedata._lock:
        legacy = int(gamedata.items().pop(str(UNION_COIN), 0) or 0)
        if legacy > 0:
            box[str(UNION_COIN)] = int(box.get(str(UNION_COIN), 0)) + legacy
            us.mark()
        out = {}
        for k, v in box.items():
            try:
                out[int(k)] = int(v)
            except (TypeError, ValueError):
                continue
        out.setdefault(UNION_COIN, 0)
    return out


def _set_wallet(item_id, num, u=None):
    with gamedata._lock:
        u = us.union() if u is None else u
        box = u.setdefault("items", {})
        box[str(int(item_id))] = max(0, int(num))
        us.mark()
    return max(0, int(num))


def quit_union():
    """退会（21409）。会长退 = 解散并留快照。返回 {ok, id, snapshot}。

    ★ 快照的意义：单人服里「退会」之后要想「再加入」，必须有东西可恢复。
      不存快照的话，21405 只能凭空建一个新会 —— 名字/公告/等级全丢，
      玩家看到的就是「退了一次，公会重置了」。
    """
    u = us.union()
    old_id = int(u.get("id") or 0)
    if old_id <= 0:
        return {"ok": False, "reason": "当前没有公会", "id": 0}
    post = int(u.get("post") or 0)
    if post and post != union_cfg.POST_MASTER:
        # 非会长：只把自己从成员表摘掉
        uid = us.my_uid()
        u["members"] = [m for m in (u.get("members") or [])
                        if _member_uid(m) != uid]
        u["post"] = 0
        u["lastExitTime"] = us.now()
        us.mark()
        return {"ok": True, "id": 0, "oldId": old_id, "snapshot": None,
                "dissolved": False}

    snap = {"id": old_id, "name": u.get("name") or "", "tag": u.get("tag") or "",
            "banner": int(u.get("banner") or 0), "bannerBg": int(u.get("bannerBg") or 0),
            "joinType": int(u.get("joinType") or 0),
            "languageId": int(u.get("languageId") or 0),
            "bulletin": u.get("bulletin") or "",
            "innerMessage": u.get("innerMessage") or "",
            "joinPowerLimit": int(u.get("joinPowerLimit") or 0),
            "level": int(u.get("level") or 1), "exp": int(u.get("exp") or 0),
            "createTime": int(u.get("createTime") or 0),
            "tagId": int((u.get("meta") or {}).get("tagId") or 0)}
    u.setdefault("meta", {})["lastUnion"] = snap
    # 清本会状态（公会龙/周Boss/宝库这些随会走，不清就是"新会带着旧会的进度"）
    u["id"] = 0
    u["post"] = 0
    u["name"] = ""
    u["tag"] = ""
    u["members"] = []
    u["applyList"] = []
    u["inviteList"] = []
    u["beInviteList"] = []
    u["items"] = {}
    u["totalFightPower"] = 0
    u["dissolveTime"] = 0
    u["lastExitTime"] = us.now()
    us.mark()
    print("[union_handlers] 退会/解散 id=%s（已留快照）" % old_id)
    return {"ok": True, "id": 0, "oldId": old_id, "snapshot": snap,
            "dissolved": True}


def join_union(union_id=0):
    """入会（21405）。幂等：已经在会里就原样返回，不动任何状态。

    单人服的语义：
      · 有快照（刚退过的那个会） -> 恢复它
      · 没有快照               -> 现建一个（名字走默认）
      · 请求 id 非 0           -> 把它当成本会的 id（客户端后续按这个 id 校验）
    """
    u = us.union()
    want = int(union_id or 0)
    cur = int(u.get("id") or 0)
    if cur > 0:
        # 已在会里：只要请求的 id 不是"别人的会"，就当重复入会 -> 幂等
        _sync_self(u)
        return {"ok": True, "id": cur, "already": True,
                "match": (want == 0 or want == cur)}

    snap = (u.get("meta") or {}).get("lastUnion") or None
    if snap:
        u["name"] = snap.get("name") or _default_name()
        u["tag"] = snap.get("tag") or _default_tag()
        u["banner"] = int(snap.get("banner") or 0)
        u["bannerBg"] = int(snap.get("bannerBg") or 0)
        u["joinType"] = int(snap.get("joinType") or 0)
        u["languageId"] = int(snap.get("languageId") or 0)
        u["bulletin"] = snap.get("bulletin") or ""
        u["innerMessage"] = snap.get("innerMessage") or ""
        u["joinPowerLimit"] = int(snap.get("joinPowerLimit") or 0)
        u["level"] = int(snap.get("level") or 1)
        u["exp"] = int(snap.get("exp") or 0)
        u["createTime"] = int(snap.get("createTime") or 0) or us.now()
        u.setdefault("meta", {})["tagId"] = int(snap.get("tagId") or 0)
        u["id"] = want or int(snap.get("id") or 0) or _next_union_id(u)
        u["post"] = union_cfg.POST_MASTER
        u["dissolveTime"] = 0
        _sync_self(u)
        union_wallet(u)
        us.mark()
        print("[union_handlers] 恢复公会 id=%s name=%s" % (u["id"], u["name"]))
        return {"ok": True, "id": int(u["id"]), "restored": True}

    u = create_union()
    if want and int(u.get("id") or 0) != want:
        u["id"] = want
        us.mark()
    _sync_self(u)
    return {"ok": True, "id": int(u.get("id") or 0), "created": True}


def handle_join(zone=0, uid=0, accept=0, all_=0):
    """会长审批入会申请（21407）。

    单人服里 applyList 基本都是空的。这里的语义：
      · accept=1 且申请人在表里 -> 收为成员（受人数上限约束）
      · accept=1 且 all_=1      -> 一次收全部
      · accept=0                -> 拒绝（从表里删）
    """
    u = us.union()
    if int(u.get("id") or 0) <= 0:
        return {"ok": False, "reason": "当前没有公会", "accepted": [], "refused": []}
    applies = list(u.get("applyList") or [])
    accepted, refused = [], []
    if accept:
        for a in applies:
            auid = int((a.get("stPlayerIdType") or {}).get("iUid") or a.get("uid") or 0)
            if not all_ and uid and auid != int(uid):
                continue
            if len(u.get("members") or []) >= us.max_members():
                break
            if any(_member_uid(m) == auid for m in (u.get("members") or [])):
                refused.append(auid)
                continue
            row = {"uid": auid,
                   "zone": int((a.get("stPlayerIdType") or {}).get("iZoneId")
                               or a.get("zone") or 0),
                   "name": a.get("name") or "玩家",
                   "level": int(a.get("level") or 1),
                   "post": union_cfg.POST_MEMBER,
                   "joinTime": us.now(),
                   "sevenActive": [0] * 7,
                   "totalActive": 0,
                   "lastExit": 0,
                   "power": int(a.get("power") or 0)}
            row["stPlayerIdType"] = {"iZoneId": row["zone"], "iUid": auid}
            u.setdefault("members", []).append(row)
            accepted.append(auid)
    else:
        for a in applies:
            auid = int((a.get("stPlayerIdType") or {}).get("iUid") or a.get("uid") or 0)
            if all_ or not uid or auid == int(uid):
                refused.append(auid)
    drop = set(accepted) | set(refused)
    u["applyList"] = [a for a in applies
                      if int((a.get("stPlayerIdType") or {}).get("iUid")
                             or a.get("uid") or 0) not in drop]
    _sync_self(u)
    us.mark()
    return {"ok": True, "accepted": accepted, "refused": refused}


def update_attr(attr=None, flags=None):
    """改会名/公告/入会方式等（21411）。`attr` 是 stBaseAttr 原文。

    返回 `extraTouched`：客户端手上的 20125 数值是否已经过期（见 `extra_dirty`）。
    `h_update_attr` 用它决定要不要发 20125（20124 无条件发，见那里的注释）。
    """
    u = us.union()
    if int(u.get("id") or 0) <= 0:
        return {"ok": False, "reason": "当前没有公会", "changed": [],
                "extraTouched": False}
    attr = dict(attr or {})
    changed = []
    mapping = (("sUnionName", "name", "str"), ("sUnionSecondName", "tag", "str"),
               ("sBulletin", "bulletin", "str"), ("sInnerMessage", "innerMessage", "str"),
               ("iJoinType", "joinType", "int"), ("iLanguageId", "languageId", "int"),
               ("iBannerId", "banner", "int"), ("iBannerBgId", "bannerBg", "int"),
               ("iJoinFightPowerLimit", "joinPowerLimit", "int"))
    for src, dst, kind in mapping:
        if src not in attr:
            continue
        val = attr[src]
        if kind == "str":
            val = _clamp_name(val) if src == "sUnionName" else str(val or "")
        else:
            val = int(val or 0)
        if u.get(dst) != val:
            u[dst] = val
            changed.append(src)
    if "iTagId" in attr:
        u.setdefault("meta", {})["tagId"] = int(attr["iTagId"] or 0)
        changed.append("iTagId")
    if changed:
        us.mark()
    return {"ok": True, "changed": changed, "flags": [int(x) for x in (flags or [])]}


def _extra_snapshot(u=None):
    """20125 那 12 个标量里**有变化来源**的 11 个快照。

    刻意**不含** `iLowActive`（第 12 个）：那是服务端按「公会是否死会」自动判定的
    展示位（`UnionConfig.iLowActiveUnionStartWeek` = 3 周），没有玩家动作会改它，
    放进来只会让「第二次调用 0 条」这条纪律变脆。
    """
    u = us.union() if u is None else u
    return (int(u.get("totalFightPower") or 0),
            int(u.get("sevenTotalActive") or 0),
            int(u.get("dissolveTime") or 0),
            int(u.get("curDayTotalActive") or 0),
            int(u.get("exp") or 0),
            int(u.get("level") or 1),
            int(u.get("weekActive") or 0),
            int(u.get("weekExp") or 0),
            int(u.get("lastMailTime") or 0),
            int(u.get("mailTimes") or 0),
            int(u.get("weekQuestExp") or 0))


def _extra_pushed(u=None):
    """**上一次真正推给客户端**的 20125 快照（记在 `meta.extraPushed`）。

    ★ 为什么需要这个而不是「本次 handler 前后比一比」：
      20125 管的这些数（战力 / 经验 / 等级 / 活跃）**根本不是 21411 改的** ——
      它们是公会龙结算、公会任务、捐献、成员进出这些流程顺手改的，
      而那些流程大多不发 20125。拿「21411 前后」当判据 ⇒ 公会经验涨了一大截，
      公会页那条经验条纹丝不动（下次登录才补上）。
      用持久快照当判据 ⇒ 不管是哪条流程改的，下一次公会 op 都会把差异补推过去。
    """
    u = us.union() if u is None else u
    v = (u.get("meta") or {}).get("extraPushed")
    if not isinstance(v, (list, tuple)) or len(v) != 11:
        return None
    out = []
    for x in v:
        try:
            out.append(int(x))
        except (TypeError, ValueError):
            return None
    return tuple(out)


def _mark_extra_pushed(u=None):
    """记账：当前值已经/即将发到客户端。"""
    u = us.union() if u is None else u
    u.setdefault("meta", {})["extraPushed"] = [int(x) for x in _extra_snapshot(u)]
    us.mark()


def extra_dirty(u=None):
    """20125 的 11 个标量里有没有「客户端还不知道」的变化。"""
    u = us.union() if u is None else u
    return _extra_snapshot(u) != (_extra_pushed(u) or ())


def appoint(zone=0, uid=0, post=0):
    """改职位（21413）。`post` 取 `Union` 表 1..4（1=会长 / 2=副会长 / 3=精英 / 4=成员）。"""
    u = us.union()
    if int(u.get("id") or 0) <= 0:
        return {"ok": False, "reason": "当前没有公会"}
    post = int(post or 0)
    posts = union_cfg.union_posts()
    if post not in posts:
        return {"ok": False, "reason": "职位 %d 不在 Union 表里" % post,
                "posts": sorted(posts)}
    uid = int(uid or 0) or us.my_uid()
    target = us.find_member(uid)
    if target is None:
        return {"ok": False, "reason": "成员 %d 不在公会里" % uid}
    # 人数上限（Union.m_Quantity）：会长唯一，副会长/精英有名额
    cap = int(posts[post].get("m_Quantity") or 0)
    have = sum(1 for m in (u.get("members") or [])
               if int(m.get("post") or 0) == post and _member_uid(m) != uid)
    if cap and have >= cap:
        return {"ok": False, "reason": "职位 %d 已满（%d/%d）" % (post, have, cap)}
    target["post"] = post
    if uid == us.my_uid():
        u["post"] = post
    us.mark()
    return {"ok": True, "uid": uid, "post": post}


def dissolve(flag=1):
    """解散公会（21415）。`iDissolve`=1 立即解散；0 取消解散倒计时。

    ★ 原版是「发起解散 -> 等 iDisbandUnionTime（259200 秒）-> 真解散」。
      单人服没必要让玩家等三天：1 就是立即解散（退还快照，可重新建）。已诚实标注。
    """
    u = us.union()
    if int(u.get("id") or 0) <= 0:
        return {"ok": False, "reason": "当前没有公会"}
    if int(flag or 0) and int(flag) == 0:
        if int(u.get("dissolveTime") or 0):
            u["dissolveTime"] = 0
            us.mark()
            return {"ok": True, "cancelled": True, "id": int(u.get("id") or 0)}
        return {"ok": True, "cancelled": False, "id": int(u.get("id") or 0)}
    old = int(u.get("id") or 0)
    for m in (u.get("members") or []):
        m["post"] = 0
    quit_union()
    return {"ok": True, "dissolved": True, "id": 0, "oldId": old}


def kick(zone=0, uid=0):
    """踢人（21417）。"""
    u = us.union()
    if int(u.get("id") or 0) <= 0:
        return {"ok": False, "reason": "当前没有公会"}
    uid = int(uid or 0)
    if not uid or uid == us.my_uid():
        return {"ok": False, "reason": "不能踢自己（%s）" % uid}
    before = len(u.get("members") or [])
    u["members"] = [m for m in (u.get("members") or []) if _member_uid(m) != uid]
    if len(u["members"]) == before:
        return {"ok": False, "reason": "成员 %d 不在公会里" % uid}
    _sync_self(u)
    us.mark()
    return {"ok": True, "uid": uid}


def refuse_invite(union_id=0, all_=0):
    """拒绝邀请（21435）：把 unionId 从 beInviteList 里摘掉（all_=1 清空）。"""
    u = us.union()
    ids = [int(x) for x in (u.get("beInviteList") or [])]
    if all_:
        u["beInviteList"] = []
        us.mark()
        return {"ok": True, "removed": ids}
    wid = int(union_id or 0)
    if wid in ids:
        ids.remove(wid)
        u["beInviteList"] = ids
        us.mark()
        return {"ok": True, "removed": [wid]}
    return {"ok": False, "reason": "没有来自 %d 的邀请" % wid, "removed": []}


# ---------------------------------------------------------------- SC 字段构造
def union_brief(u=None):
    """21402 tag0 `CmdUnionBriefData`。字段名全部来自 proto2，不手抄 tag。"""
    u = us.union() if u is None else u
    if int(u.get("id") or 0) <= 0:
        return None
    g = u.get("gvg") or {}
    return {
        "iUnionId": int(u.get("id") or 0),
        "stBaseAttr": {
            "sUnionName": u.get("name") or "",
            "sUnionSecondName": u.get("tag") or "",
            "iJoinType": int(u.get("joinType") or 0),
            "iLanguageId": int(u.get("languageId") or 0),
            "iTagId": int((u.get("meta") or {}).get("tagId") or 0),
            "sBulletin": u.get("bulletin") or "",
            "sInnerMessage": u.get("innerMessage") or "",
            "iBannerId": int(u.get("banner") or 0),
            "iJoinFightPowerLimit": int(u.get("joinPowerLimit") or 0),
            "iBannerBgId": int(u.get("bannerBg") or 0),
        },
        "iCreateTime": int(u.get("createTime") or 0),
        "iDissolveTime": int(u.get("dissolveTime") or 0),
        "iTotalFightPower": int(u.get("totalFightPower") or 0),
        "iSevenTotalActive": int(u.get("sevenTotalActive") or 0),
        "iCurDayTotalActive": int(u.get("curDayTotalActive") or 0),
        "iExp": int(u.get("exp") or 0),
        "iLevel": int(u.get("level") or 1),
        "iWeekActive": int(u.get("weekActive") or 0),
        "iWeekExp": int(u.get("weekExp") or 0),
        "iLastSendUnionMailTime": int(u.get("lastMailTime") or 0),
        "iUnionMailSendTimes": int(u.get("mailTimes") or 0),
        "iMaxProgressBoss": int(u.get("maxProgressBoss") or 0),
        "iWeekQuestExp": int(u.get("weekQuestExp") or 0),
        "stGVGBrief": {"iScore": int(g.get("score") or 0),
                       "iDivision": int(g.get("division") or 0),
                       "iIssueId": int(g.get("issueId") or 0)},
    }


def self_data(u=None):
    """21402 tag2 `CmdUnionSelfData`。

    ★ `iPostId` 是 IsHaveUnion 的第二件。**没有公会时整个结构不返回**（见模块头）。
    """
    u = us.union() if u is None else u
    post = int(u.get("post") or 0)
    if int(u.get("id") or 0) <= 0 or post <= 0:
        return None
    out = {"iPostId": post,
           "iLastExitTime": int(u.get("lastExitTime") or 0)}
    wb = u.get("weekBoss") or {}
    if _full():
        used = [int(x) for x in (wb.get("usedHeroBaseId") or [])]
        if used:
            out["mvWeekBossUsedHeroBaseId"] = used
        stages = [int(x) for x in (wb.get("fought3StageIds") or [])]
        if stages:
            out["vWeekBoss3StageIds"] = stages
        deferred = [int(x) for x in ((u.get("twoHeads") or {}).get("deferredBossIds") or [])]
        if deferred:
            out["vTwoHeadsDeferredBossIds"] = deferred
    return out


def _seven_active_raw(m):
    """成员「近7日活跃」(tag4 `vSevenActive`) 的权威字节。

    元素结构 = `UnionMemberActiveDay{iTime(tag0), iActive(tag1)}`
    （proto2 里有这个结构，字段名就是 iTime/iActive）。
    ★ 这是 **B 级推断**：字段 tc 是 TB，元素类型没被导出。
      依据：客户端 `_CalculateUnionMemberActiveDayList` 遍历它并取 iTime/iActive，
      且 proto2 里存在恰好叫这名、恰好两字段的 `UnionMemberActiveDay`。
      对不上时的后果是「成员活跃那几格不显示」（xpcall 吞掉），不是面板打不开，
      所以只在 full 模式发。
    """
    days = m.get("sevenActive") or []
    if not isinstance(days, (list, tuple)) or not days:
        return b""
    rows = []
    base = (us.day_index() - 6) * 86400
    for i, v in enumerate(list(days)[:7]):
        try:
            act = int(v or 0)
        except (TypeError, ValueError):
            act = 0
        rows.append({"iTime": base + i * 86400, "iActive": act})
    return raw_vec_struct(MEMBER_TAG["vSevenActive"], "UnionMemberActiveDay", rows)


def _member_boss_raw(m):
    """成员的公会龙伤害 (tag3 `mBossData`) 的权威字节：map<iProgress, UnionMemberBossData>。

    结构 `UnionMemberBossData` 在 proto2 里是**已知**的（8 个字段），
    但 21402 里外面这层字段是 TB，所以要自己写 map 头。
    ★ B 级推断：键是 iProgress（依据 `mtUnionBossData` 那段反汇编里
      `mBossData || iProgress || iDamageNum` 的读法）。
    """
    uid = _member_uid(m)
    if not uid:
        return b""
    import union_battle
    if (us.union().get('boss') or {}).get('dailyRecords') is not None:
        return union_battle.member_raw(m)
    b = us.union().get("boss") or {}
    prog = int(b.get("progress") or 1)
    row = (b.get("members") or {}).get(us.key(uid)) or {}
    if not row:
        return b""
    body = raw_struct("UnionMemberBossData", {
        "iDamageNum": int(row.get("damage") or 0),
        "iPrevDamageNum": int(row.get("prevDamage") or 0),
        "iUseItemNum": int(row.get("useItem") or 0),
        "iBossGetRewardFlag": int(bool((b.get("selfBossReward") or {}).get(str(prog)) or [])),
        "iPersonalGetRewardFlag": len((b.get("selfPersonalReward") or {}).get(str(prog)) or []),
        "iLastDamageNum": int(row.get("lastDamage") or 0),
        "iLastFightTime": int(row.get("lastFightTime") or 0),
    })
    return raw_map(MEMBER_TAG["mBossData"], [(prog, body)])


def member_rows(with_active=None, with_boss=None):
    """21402 tag1 `vMembers`：vec<CmdUnionMemberData>。

    ★ 这是 IsHaveUnion 的第三件（`#m_vMembers > 0`），**必须非空**。
    ★ 会长排第一：客户端「成员管理」默认按战力/等级排，会长被人挤到第二页
      会让「转让会长」按钮找不到人。
    """
    u = us.union()
    if int(u.get("id") or 0) <= 0:
        return []
    with_active = True if with_active is None else with_active
    with_boss = True if with_boss is None else with_boss
    members = list(u.get("members") or [])
    members.sort(key=lambda m: (int(m.get("post") or 99), -int(m.get("power") or 0),
                                _member_uid(m)))
    rows = []
    for m in members:
        uid = _member_uid(m)
        if not uid:
            continue
        row = {
            "stPlayerIdType": _player_dict(_member_zone(m) or us.my_zone(), uid),
            "iPostId": int(m.get("post") or union_cfg.POST_MEMBER),
            "iTotalHistoryActive": int(m.get("totalActive") or 0),
            "iJoinTime": int(m.get("joinTime") or 0),
        }
        if with_active:
            raw = _seven_active_raw(m)
            if raw:
                row["vSevenActive"] = {"__raw": raw}
        if with_boss:
            raw = _member_boss_raw(m)
            if raw:
                row["mBossData"] = {"__raw": raw}
        rows.append(row)
    return rows


def _time_rows(src):
    """申请/邀请列表（`CmdPlayerTimeData{stPlayerIdType, iTime}`）。"""
    out = []
    for a in src or []:
        zone = int((a.get("stPlayerIdType") or {}).get("iZoneId") or a.get("zone") or 0)
        uid = int((a.get("stPlayerIdType") or {}).get("iUid") or a.get("uid") or 0)
        if not uid:
            continue
        out.append({"stPlayerIdType": _player_dict(zone or us.my_zone(), uid),
                    "iTime": int(a.get("time") or a.get("iTime") or 0)})
    return out


def _raise_rows(u):
    """21402 tag8 `vRaiseField`：vec<CmdUnionRaiseField{iId, iCommitNum}>。

    `UnionRaise` 21 行（配置真值），每个任务一行；`iCommitNum` 用 force0 显式写 0
    —— 省略的话客户端读到 nil，募集页的进度条 `nil / 5` 直接抛。
    """
    import union_service
    return union_service.raise_rows()


def _item_rows(u):
    """21402 tag7 `vItem`：vec<CmdItemData{iItemId, iNum}>。见 union_wallet 的注释。"""
    out = []
    wallet = union_wallet(u)
    wallet[10] = gamedata.item_count(10)
    for iid, num in sorted(wallet.items()):
        out.append({"iItemId": int(iid), "iNum": proto2.force0(int(num))})
    return out


def _boss_first_pass(u):
    """21402 tag12 `mBossFirstPass`：map<bossId, CmdUnionBossFirstPass>。

    结构在 proto2 里是已知的（`ulDamageForDraw` tag0 / `vAwardIndex` tag1）。
    只有真有领取记录时才发（空 map 会被 proto2 整段省略，行为相同）。
    ★ `vAwardIndex` 的元素类型仍是 TB（推断成 vec<int>），所以只在 full 模式发。
    """
    if not _full():
        return None
    b = u.get("boss") or {}
    fp = b.get("firstPass") or {}
    if not fp:
        return None
    out = {}
    for bid, idxs in fp.items():
        try:
            k = str(int(bid))
        except (TypeError, ValueError):
            continue
        out[k] = {"ulDamageForDraw": int(b.get("totalDamage") or 0),
                  "vAwardIndex": [int(x) for x in (idxs or [])]}
    return out or None


def _extra_sc_fields():
    """去问别的阶段500 模块要 21402 里属于它们的字段。

    ★ 为什么不在本文件里直接读 weekBoss/twoHeads 的状态：
      那些字段的**口径**归各自模块（union_weekboss 才知道 mWeekBossInfo 该发哪一档）。
      本文件只负责「谁有 sc_init_fields() 就用谁的」，避免两边各写一份口径。
    ★ 为什么不硬 import：handlers.py 用的是 try/except 逐个载入的同一套纪律 ——
      一个模块坏了不能把公会核心一起拖死。
    """
    out = {}
    for name in ("union_boss", "union_weekboss", "union_misc"):
        mod = sys.modules.get(name)
        if mod is None:
            try:
                mod = __import__(name)
            except Exception:  # noqa: BLE001
                continue
        fn = getattr(mod, "sc_init_fields", None)
        if not callable(fn):
            continue
        try:
            d = fn()
        except Exception as e:  # noqa: BLE001
            print("[union_handlers] %s.sc_init_fields() 失败：%r" % (name, e))
            continue
        if isinstance(d, dict):
            for k, v in d.items():
                if k in NAMES_21402:
                    out[k] = v
    return out


def sc_fields(u=None):
    """21402 / 21404 共用的**规范字段字典**（键 = proto 字段名）。

    返回后由 `_wrap()` 按目标 SC 的字段名过滤 —— 两个 SC 的 tag 号不一样
    （21404 没有 vItem/vRaiseField，tag8 是 mWeekBossInfo），按名字过滤才不会串。
    """
    u = us.union() if u is None else u
    if _off():
        return {}
    out = {}
    brief = union_brief(u)
    if brief is None:
        return {}
    out["stUnionInfo"] = brief
    out["vMembers"] = member_rows()
    selfd = self_data(u)
    if selfd:
        out["stSelfUnionInfo"] = selfd
    apply_rows = _time_rows(u.get("applyList"))
    if apply_rows:
        out["vApplyerList"] = apply_rows
    inv = _time_rows(u.get("inviteList"))
    if inv:
        out["vInviteList"] = inv
    be = [int(x) for x in (u.get("beInviteList") or []) if int(x or 0) > 0]
    if be:
        out["vBeInviteList"] = be
    out["vItem"] = _item_rows(u)
    out["vRaiseField"] = _raise_rows(u)
    if int(u.get("lastWeekActive") or 0):
        out["iLastWeekActive"] = int(u["lastWeekActive"])
    if int(u.get("welfareFlag") or 0):
        out["iUnionWelfareFlag"] = int(u["welfareFlag"])
    fp = _boss_first_pass(u)
    if fp:
        out["mBossFirstPass"] = fp
    # 别的模块的字段（公会龙 mBossInfo / 周Boss / 双子）—— 后写覆盖，以它们为准
    out.update(_extra_sc_fields())
    return out


def _wrap(op, fields):
    """按 op 的字段名过滤后编码（**不含**外层 SBeg/SEnd）。"""
    names = NAMES_21402 if int(op) == OP_INIT_SC else NAMES_21404
    vals = {k: v for k, v in (fields or {}).items() if k in names and v not in (None,)}
    return proto2.enc_wrap(int(op), vals)


def simple_row(u=None):
    """`CmdUnionSimpleData`（搜索/推荐/排行三个列表的元素）。"""
    u = us.union() if u is None else u
    if int(u.get("id") or 0) <= 0:
        return None
    master = None
    for m in (u.get("members") or []):
        if int(m.get("post") or 0) == union_cfg.POST_MASTER:
            master = m
            break
    g = u.get("gvg") or {}
    row = {
        "iUnionId": int(u.get("id") or 0),
        "stBaseAttr": (union_brief(u) or {}).get("stBaseAttr") or {},
        "iMemberNum": len(u.get("members") or []),
        "iTotalFightPower": int(u.get("totalFightPower") or 0),
        "iSevenTotalActive": int(u.get("sevenTotalActive") or 0),
        "iCurDayTotalActive": int(u.get("curDayTotalActive") or 0),
        "iLevel": int(u.get("level") or 1),
        "iMaxProgressBoss": int(u.get("maxProgressBoss") or 0),
        "stGVGBrief": {"iScore": int(g.get("score") or 0),
                       "iDivision": int(g.get("division") or 0),
                       "iIssueId": int(g.get("issueId") or 0)},
    }
    if master is not None:
        row["stMaster"] = _player_dict(_member_zone(master) or us.my_zone(),
                                       _member_uid(master))
    # `vMemberSevenActive`（vec<UnionMemberSevenActive>）刻意**不发**：
    #   它和成员行的 `vSevenActive` 是两个不同字段（一个内层是 vec<int>，
    #   一个外层还带 stRoleId），而这两个的元素类型在 proto2 里**都是 TB**。
    #   没有 A 级证据就写字节 = 可能整包 unpack 失败 = 面板打不开，
    #   而它的价值只是"排行里显示每人近 7 日活跃" —— 收益远小于风险。
    return row


# ---------------------------------------------------------------- 推送载荷
def push_base_attr(change=1):
    """20124 `Cmd_Push_Union_BaseAttrUpdate{iChange}`。"""
    return proto2.enc_wrap(PUSH_BASE_ATTR, {"iChange": int(change or 0)})


def push_extra_attr(u=None):
    """20125 `Cmd_Push_Union_ExtraAttrUpdate`。

    ★ 11 个标量**全部用 force0 显式写**，哪怕值是 0 —— 少一个就出事。
      理由（同 proto2.force0 的注释）：客户端的推送 handler 是「整对象赋值」，
      字段缺失 = Lua 里拿到 nil；公会页的等级/经验/活跃/邮件次数这些格子
      直接拿它做 `+` 或 `<` 比较，nil 在 Lua 5.3 里直接抛
      （`attempt to perform arithmetic on a nil value`），外面 xpcall 一吞，
      表现就是「公会页打开是空白格子」。
      proto2 的默认规则是「默认值整段省略」，这条规则只适合客户端自己发包，
      不适合服务端下发的整对象替换型推送。
    """
    u = us.union() if u is None else u
    f = proto2.force0
    return proto2.enc_wrap(PUSH_EXTRA_ATTR, {
        "iTotalFightPower": f(int(u.get("totalFightPower") or 0)),
        "iSevenTotalActive": f(int(u.get("sevenTotalActive") or 0)),
        "iDissolveReqTime": f(int(u.get("dissolveTime") or 0)),
        "iCurDayTotalActive": f(int(u.get("curDayTotalActive") or 0)),
        "iExp": f(int(u.get("exp") or 0)),
        "iLevel": f(int(u.get("level") or 1)),
        "iWeekActive": f(int(u.get("weekActive") or 0)),
        "iWeekExp": f(int(u.get("weekExp") or 0)),
        "iLastUnionMailSendTime": f(int(u.get("lastMailTime") or 0)),
        "iUnionMailTimes": f(int(u.get("mailTimes") or 0)),
        "iWeekQuestExp": f(int(u.get("weekQuestExp") or 0)),
        "iLowActive": f(int(u.get("lowActive") or 0)),
    })


def push_member_list(join=1, uids=None, post=0, killed=None):
    """20129 `Cmd_Push_Union_MemberListUpdate`。"""
    u = us.union()
    ulist = [int(x) for x in (uids or [])]
    if not ulist:
        ulist = [_member_uid(m) for m in (u.get("members") or []) if _member_uid(m)]
    return proto2.enc_wrap(PUSH_MEMBER_LIST, {
        "iJoin": int(join),
        "vStPlayerIdType": [_player_dict(us.my_zone(), x) for x in ulist],
        "iUnionId": int(u.get("id") or 0),
        "iPost": int(post or 0),
        "iUnionLevel": int(u.get("level") or 1),
        "vKilledBoss": [int(x) for x in ((u.get("boss") or {}).get("killed") or [])],
    })


def push_member_post(rows=None):
    """20122 `Cmd_Push_Union_MemberPostUpdate`（职位变了）。"""
    u = us.union()
    rows = rows if rows is not None else [
        {"stPlayerIdType": _player_dict(_member_zone(m) or us.my_zone(), _member_uid(m)),
         "iPostId": int(m.get("post") or 0)}
        for m in (u.get("members") or []) if _member_uid(m)]
    return proto2.enc_wrap(PUSH_MEMBER_POST, {
        "vCmdMemberPostUpdate": rows or None,
    })


def push_dissolve(union_id=0):
    """20128 `Cmd_Push_Union_Dissolve{iUnionId}`（字段是 tag1，不是 0）。"""
    return proto2.enc_wrap(PUSH_DISSOLVE, {"iUnionId": int(union_id or 0)})


def push_apply(apply=1, zone=0, uid=0, time_=0, all_=0):
    """20121 `Cmd_Push_Union_ApplyListUpdate`。"""
    return proto2.enc_wrap(PUSH_APPLY, {
        "iApply": int(apply),
        "stPlayerIdType": _player_dict(zone or us.my_zone(), uid),
        "iTime": int(time_ or 0),
        "iAll": int(all_ or 0),
    })


def push_invite(invite=1, zone=0, uid=0, all_=0):
    """20123 `Cmd_Push_Union_InviteListUpdate`。"""
    return proto2.enc_wrap(PUSH_INVITE, {
        "iInvite": int(invite),
        "stPlayerIdType": _player_dict(zone or us.my_zone(), uid),
        "iAll": int(all_ or 0),
    })


def push_be_invite(add=1, union_id=0, all_=0):
    """20126 `Cmd_Push_Union_BeInviteListUpdate`。"""
    return proto2.enc_wrap(PUSH_BEINVITE, {
        "iAdd": int(add),
        "iUnionId": int(union_id or 0),
        "iAll": int(all_ or 0),
    })


def _queue(ctx, **kw):
    """把「本回合要推什么」塞进 ctx 的**单一**键。

    ★ 为什么只用一个键：`pushes()` 里 pop 一次就清干净 ——
      阶段487 的 12 万条重复推送，根因就是多个键漏 pop 其中一个。
    """
    if ctx is None:
        return
    box = ctx.get("union_core_push")
    if not isinstance(box, dict):
        box = {}
    for k, v in kw.items():
        if v is None:
            continue
        box[k] = v
    ctx["union_core_push"] = box


# ---------------------------------------------------------------- handlers
def h_init(ctx):
    """21401 -> 21402：**公会面板的总闸门**。

    没公会就自动建一个（单人服，见 ensure_union），然后按 DataInit 的读法把
    stUnionInfo / vMembers / stSelfUnionInfo / mBossInfo / vItem / vRaiseField 全填实。
    """
    if _off():
        return (proto2.enc_wrap(OP_INIT_SC, {}),
                "Union_GetInit_SC(开关=0，不发公会)")
    u = ensure_union()
    fields = sc_fields(u)
    body = _wrap(OP_INIT_SC, fields)
    # 21402 里 `stUnionInfo` 已经把这 11 个数值全带着（iExp/iLevel/iWeekActive/
    # iWeekExp/iTotalFightPower/iSevenTotalActive/iCurDayTotalActive/iWeekQuestExp…）。
    # 所以这里记一次账：客户端现在是最新的，别让下一个 21411 再补推一遍 20125。
    _mark_extra_pushed(u)
    return (body, "Union_GetInit_SC(id=%s %s 成员%d 龙%d 币%d 募集%d)"
            % (u.get("id"), u.get("name"),
               len(fields.get("vMembers") or []),
               1 if fields.get("mBossInfo") else 0,
               len(fields.get("vItem") or []),
               len(fields.get("vRaiseField") or [])))


def h_create(ctx):
    """21403 -> 21404：建会。

    客户端已经显示「我的公会」时再点创建（存档回退 / 进程重启导致服务端 id=0），
    不能凭空再建一个会：恢复快照或重发当前公会，让 UI 回到已有公会。
    """
    top = _top(ctx.get("cs"))
    attr = _attr_from_cs(top)
    before = int(us.union().get("id") or 0)
    u = us.union()
    snap = (u.get("meta") or {}).get("lastUnion") or None
    # 只要还有「已有公会」的痕迹（退会快照，或 id 被清但名字/成员还在），重复建会
    # 就不是真建会，而是把客户端已经显示的那一个恢复/重发。
    if before <= 0 and (snap or u.get("name") or u.get("members") or
                        int(u.get("post") or 0) > 0):
        if snap:
            join_union()
        else:
            # id 丢了但身份还在：补回 id 与会长职位，不换名字、不清成员。
            u["id"] = _next_union_id(u)
            u["post"] = union_cfg.POST_MASTER
            _sync_self(u)
            union_wallet(u)
            us.mark()
        u = us.union()
        fields = sc_fields(u)
        if int(u.get("id") or 0) > 0:
            _queue(ctx, base=1, extra=1,
                   member={"join": 1,
                           "uids": [_member_uid(x) for x in (u.get("members") or [])]})
        return (_wrap(OP_CREATE_SC, fields),
                "Union_Create_SC(id=%s name=%s（恢复旧公会，未重复建会）)"
                % (u.get("id"), u.get("name")))
    u = create_union(attr=attr)
    fields = sc_fields(u)
    if int(u.get("id") or 0) > 0:
        _queue(ctx, base=1, extra=1,
               member={"join": 1, "uids": [_member_uid(x) for x in (u.get("members") or [])]})
    return (_wrap(OP_CREATE_SC, fields),
            "Union_Create_SC(id=%s name=%s%s)"
            % (u.get("id"), u.get("name"),
               "（本来就在会里 %d，幂等返回）" % before if before else ""))


def h_join(ctx):
    """21405 -> 21406：入会。SC 只有一个字段 `iUnionId`（**tag1**）。"""
    top = _top(ctx.get("cs"))
    want = _int(top, _tags("Cmd_Union_Join_CS").get("iUnionId", 1), 0)
    res = join_union(want)
    if res.get("ok"):
        _queue(ctx, base=1, extra=1,
               member={"join": 1, "uids": [_member_uid(x)
                                           for x in (us.union().get("members") or [])]})
    return (proto2.enc_wrap(OP_JOIN_SC, {"iUnionId": int(res.get("id") or 0)}),
            "Union_Join_SC(id=%s%s)" % (res.get("id"),
                                        " 已在会里" if res.get("already") else ""))


def h_handle_join(ctx):
    """21407 -> 21408：会长审批入会申请（SC 空结构，结果靠推送）。"""
    top = _top(ctx.get("cs"))
    zone, uid = _player(top, 0)
    accept = _int(top, 1, 0)
    all_ = _int(top, 2, 0)
    res = handle_join(zone, uid, accept, all_)
    if res.get("accepted"):
        _queue(ctx, member={"join": 1, "uids": res["accepted"]},
               apply={"iApply": 2, "uid": uid, "all": 1 if all_ else 0})
    if res.get("refused"):
        _queue(ctx, apply={"iApply": 2, "uid": uid, "all": 1 if all_ else 0})
    return (proto2.enc_wrap(OP_HANDLEJOIN_SC, {}),
            "Union_HandleJoin_SC(%s 收%s 拒%s)"
            % ("通过" if accept else "拒绝",
               res.get("accepted"), res.get("refused")))


def h_quit(ctx):
    """21409 -> 21410：退会。SC 空结构；解散时靠 20128 通知客户端。"""
    old = int(us.union().get("id") or 0)
    res = quit_union()
    if res.get("ok"):
        _queue(ctx, base=1, extra=1, member={"join": 0, "uids": []})
        if res.get("dissolved"):
            _queue(ctx, dissolve=old)
    return (proto2.enc_wrap(OP_QUIT_SC, {}),
            "Union_Quit_SC(%s)" % ("退会成功 id=%s" % old if res.get("ok")
                                   else res.get("reason")))


def h_update_attr(ctx):
    """21411 -> 21412：改会名/公告/入会方式。

    ★ 20124 `Cmd_Push_Union_BaseAttrUpdate{iChange}` **无条件发**：
      它是"公会基础属性变过，重画那一块"的信号。客户端在
      `HandlerMessage_Union_UpdateAttr_SC` 里先看 `vDirtyContent`（哪些项脏了），
      再等 20124 决定重画 —— 收不到 20124 时字段值虽然早就在 21412 里回过了，
      界面却停在旧值上（这就是"改了公会宣言，面板不变"）。
      所以哪怕本次一个字段都没变（客户端提交了与现在相同的值），也照样发 20124。
    ★ 20125 只在**那 12 个标量真变了**时才发（照 Lead 的口径）：
      数值没变还推 20125 只会让公会页的经验条/等级闪一下。
    """
    top = _top(ctx.get("cs"))
    attr = _attr_from_cs(top)
    flags = _vec_ints(top, _tags("Cmd_Union_UpdateAttr_CS").get("vChangeFlag", 1))
    res = update_attr(attr, flags)
    if res.get("ok"):
        _queue(ctx, base=1,
               extra=1 if extra_dirty() else None)
        # 注意：这里**不**发明 `iJoin=2` 这种值去推 20129。
        #   20129 的 `iJoin` 只证实了「1=加入」；「改名」这件事由 20124 通知客户端
        #   重画，客户端自己会补一次 21401 拿新的 stBaseAttr（反汇编里 `m_bGetUnionInit`
        #   开关就是干这个的）。编一个没证实的枚举 = 客户端按 2 走错分支。
    return (proto2.enc_wrap(OP_UPDATEATTR_SC, {
        "vChangeFlag": [int(x) for x in (flags or res.get("flags") or [])] or None,
    }), "Union_UpdateAttr_SC(改 %s%s)" % (
        res.get("changed") or "无字段变化",
        "；数值项待刷" if extra_dirty() else ""))


def h_appoint(ctx):
    """21413 -> 21414：改职位。SC 空结构；职位靠 20122 推。"""
    top = _top(ctx.get("cs"))
    zone, uid = _player(top, 0)
    post = _int(top, 1, 0)
    res = appoint(zone, uid, post)
    if res.get("ok"):
        _queue(ctx, post=[{"stPlayerIdType": _player_dict(zone or us.my_zone(),
                                                         res.get("uid")),
                           "iPostId": int(res.get("post") or 0)}])
    return (proto2.enc_wrap(OP_APPOINT_SC, {}),
            "Union_Appoint_SC(%s)" % (
                "uid%s -> 职位%d" % (res.get("uid"), res.get("post"))
                if res.get("ok") else res.get("reason")))


def h_dissolve(ctx):
    """21415 -> 21416：解散公会。"""
    top = _top(ctx.get("cs"))
    flag = _int(top, _tags("Cmd_Union_Dissolve_CS").get("iDissolve", 1), 1)
    res = dissolve(flag)
    if res.get("ok"):
        _queue(ctx, extra=1 if res.get("cancelled") else None,
               dissolve=(res.get("oldId") if res.get("dissolved") else None))
    return (proto2.enc_wrap(OP_DISSOLVE_SC, {}),
            "Union_Dissolve_SC(%s)" % (
                "取消解散" if res.get("cancelled") else
                ("已解散 id=%s" % res.get("oldId") if res.get("dissolved")
                 else res.get("reason"))))


def h_kick(ctx):
    """21417 -> 21418：踢人。"""
    top = _top(ctx.get("cs"))
    zone, uid = _player(top, 0)
    res = kick(zone, uid)
    if res.get("ok"):
        _queue(ctx, member={"join": 0, "uids": [int(res.get("uid") or 0)]},
               extra=1)
    return (proto2.enc_wrap(OP_KICK_SC, {}),
            "Union_KickOut_SC(%s)" % (
                "踢出 uid%s" % res.get("uid") if res.get("ok") else res.get("reason")))


def h_search(ctx):
    """21425 -> 21426：按名字搜索。单人服只有自己一个会。"""
    top = _top(ctx.get("cs"))
    want = _str(top, _tags("Cmd_Union_Search_CS").get("sUnionName", 0), "")
    row = simple_row()
    rows = []
    if row and (not want or want.strip() in str(us.union().get("name") or "")):
        rows = [row]
    return (proto2.enc_wrap(OP_SEARCH_SC, {"vUnionInfo": rows or None}),
            "Union_Search_SC(搜「%s」%d 条)" % (want, len(rows)))


def h_recommend(ctx):
    """21427 -> 21428：推荐公会列表（8 个筛选字段，单人服全部忽略）。"""
    row = simple_row()
    rows = [row] if row else []
    return (proto2.enc_wrap(OP_RECOMMEND_SC, {"vUnionInfos": rows or None}),
            "Union_Recommend_SC(%d 条)" % len(rows))


def h_rank(ctx):
    """21429 -> 21430：公会排行（`iSelfUnionRank` 必须给，否则自己那一行高亮不上）。"""
    row = simple_row()
    rows = [row] if row else []
    u = us.union()
    return (proto2.enc_wrap(OP_RANK_SC, {
        "vUnionInfos": rows or None,
        "iSelfUnionRank": 1 if rows else 0,
        "iLanguageId": int(u.get("languageId") or 0),
    }), "Union_Rank_SC(%d 条 自排名%s)"
        % (len(rows), 1 if rows else 0))


def h_get_detail(ctx):
    """21431 -> 21432：看某公会的详情（`stUnionInfo` + `vMembers`）。"""
    top = _top(ctx.get("cs"))
    want = _int(top, _tags("Cmd_Union_GetDetail_CS").get("iUnionId", 0), 0)
    u = us.union()
    mine = int(u.get("id") or 0)
    if mine <= 0 or (want and want != mine):
        # 单人服没有"别人的会"可看：回空结构（客户端按 FAKE_UNION_ID 处理，见反汇编）
        return (proto2.enc_wrap(OP_DETAIL_SC, {}),
                "Union_GetDetail_SC(没有 id=%s 的公会，回空)" % want)
    brief = union_brief(u)
    rows = member_rows()
    return (proto2.enc_wrap(OP_DETAIL_SC, {
        "stUnionInfo": brief,
        "vMembers": rows or None,
    }), "Union_GetDetail_SC(id=%s 成员%d)" % (mine, len(rows)))


def h_refuse_invite(ctx):
    """21435 -> 21436：拒绝公会邀请。"""
    top = _top(ctx.get("cs"))
    tags = _tags("Cmd_Union_RefuseInvite_CS")
    uid_ = _int(top, tags.get("iUnionId", 0), 0)
    all_ = _int(top, tags.get("iAll", 1), 0)
    res = refuse_invite(uid_, all_)
    if res.get("removed"):
        _queue(ctx, beinvite={"iAdd": 0, "iUnionId": uid_, "iAll": 1 if all_ else 0})
    return (proto2.enc_wrap(OP_REFUSEINVITE_SC, {}),
            "Union_RefuseInvite_SC(%s)" % (
                "移除 %s" % res.get("removed") if res.get("ok") else res.get("reason")))


def _attr_from_cs(top):
    """`UnionBaseAttr`（21403/21411 的 tag0）-> {客户端字段名: 值}。"""
    sub = _sub(top, 0)
    out = {}
    for name, tag in ATTR_TAG.items():
        f = _field(sub, tag)
        if f is None:
            continue
        if name.startswith("s"):
            out[name] = _str(sub, tag, "")
        else:
            out[name] = _int(sub, tag, 0)
    return out


# ---------------------------------------------------------------- 推送转发
def pushes(op, ctx):
    """post_push 转发。**必须 pop 清账**（阶段487：一次领奖推 12 万条）。

    本模块只发「公会本体」那一族；Boss 族的 20130/20131/20220/20366 归各自模块。
    """
    out = []
    purchase = ctx.pop("union_shop_purchase_push", None) if isinstance(ctx, dict) else None
    if isinstance(purchase, dict):
        try:
            out.append((20206, proto2.enc_wrap(20206, {
                "vItem": [{"iItemId": UNION_COIN,
                           "iNum": proto2.force0(int(purchase.get("wallet") or 0))}]
            }), "Push_Union_ItemChange(公会币)"))
            import builders
            out.extend((op, raw, 'Guild coin absolute balance')
                       for op, raw in builders.push_special([(UNION_COIN, int(purchase.get('wallet') or 0))]))
        except Exception as e:  # noqa: BLE001
            print("[union_handlers] 推送公会币失败: %r" % (e,))
        try:
            import builders
            out.extend(builders.reward_pushes(purchase.get("rewards") or []))
        except Exception as e:  # noqa: BLE001
            print("[union_handlers] 推送公会商店奖励失败: %r" % (e,))
    box = ctx.pop("union_core_push", None) if isinstance(ctx, dict) else None
    fail = ctx.pop("union_core_fail", None) if isinstance(ctx, dict) else None
    if fail:
        print("[union_handlers] 被拒: %s" % fail)
    if not isinstance(box, dict):
        return out
    if op in (OP_INIT_CS,):
        # 初始化不需要任何推送：21402 已经是全量
        return out
    if box.get("base"):
        try:
            out.append((PUSH_BASE_ATTR, push_base_attr(1), "Push_Union_BaseAttrUpdate"))
        except Exception as e:  # noqa: BLE001
            print("[union_handlers] 推送 20124 失败: %r" % (e,))
    if box.get("extra"):
        try:
            out.append((PUSH_EXTRA_ATTR, push_extra_attr(), "Push_Union_ExtraAttrUpdate"))
            # 记账：这 11 个值现在客户端知道了。不记的话下一次任何公会 op 都会重推一遍
            #   （而且 `pushes` 就永远不满足"第二次 0 条"那条纪律）。
            _mark_extra_pushed()
        except Exception as e:  # noqa: BLE001
            print("[union_handlers] 推送 20125 失败: %r" % (e,))
    mem = box.get("member")
    if isinstance(mem, dict):
        try:
            out.append((PUSH_MEMBER_LIST,
                        push_member_list(int(mem.get("join") or 0), mem.get("uids")),
                        "Push_Union_MemberListUpdate(%d 人)" % len(mem.get("uids") or [])))
        except Exception as e:  # noqa: BLE001
            print("[union_handlers] 推送 20129 失败: %r" % (e,))
    post = box.get("post")
    if post:
        try:
            out.append((PUSH_MEMBER_POST, push_member_post(post),
                        "Push_Union_MemberPostUpdate"))
        except Exception as e:  # noqa: BLE001
            print("[union_handlers] 推送 20122 失败: %r" % (e,))
    ap = box.get("apply")
    if isinstance(ap, dict):
        try:
            out.append((PUSH_APPLY, push_apply(int(ap.get("iApply") or 0),
                                              uid=int(ap.get("uid") or 0),
                                              all_=int(ap.get("all") or 0)),
                        "Push_Union_ApplyListUpdate"))
        except Exception as e:  # noqa: BLE001
            print("[union_handlers] 推送 20121 失败: %r" % (e,))
    bi = box.get("beinvite")
    if isinstance(bi, dict):
        try:
            out.append((PUSH_BEINVITE, push_be_invite(int(bi.get("iAdd") or 0),
                                                      bi.get("iUnionId"),
                                                      int(bi.get("iAll") or 0)),
                        "Push_Union_BeInviteListUpdate"))
        except Exception as e:  # noqa: BLE001
            print("[union_handlers] 推送 20126 失败: %r" % (e,))
    dis = box.get("dissolve")
    if dis:
        try:
            out.append((PUSH_DISSOLVE, push_dissolve(int(dis)), "Push_Union_Dissolve"))
        except Exception as e:  # noqa: BLE001
            print("[union_handlers] 推送 20128 失败: %r" % (e,))
    return out


HANDLERS = {
    OP_INIT_CS: h_init,
    OP_CREATE_CS: h_create,
    OP_JOIN_CS: h_join,
    OP_HANDLEJOIN_CS: h_handle_join,
    OP_QUIT_CS: h_quit,
    OP_UPDATEATTR_CS: h_update_attr,
    OP_APPOINT_CS: h_appoint,
    OP_DISSOLVE_CS: h_dissolve,
    OP_KICK_CS: h_kick,
    OP_SEARCH_CS: h_search,
    OP_RECOMMEND_CS: h_recommend,
    OP_RANK_CS: h_rank,
    OP_DETAIL_CS: h_get_detail,
    OP_REFUSEINVITE_CS: h_refuse_invite,
    OP_SHOP_INFO_CS: h_shop_info,
    OP_SHOP_BUY_CS: h_shop_buy,
}


# ---------------------------------------------------------------- 自检
def _selftest():
    """临时存档自检。**绝不碰玩家真档**（%LOCALAPPDATA%\\WOR_Offline\\save.json）。"""
    import tempfile
    import state as _state
    import sdp

    fails = []
    real = _state.SAVE_PATH
    tmp = tempfile.mkdtemp(prefix="s500_uh_")
    try:
        _state.SAVE_PATH = os.path.join(tmp, "save.json")
        gamedata._D = None

        print("① 21401 -> 21402 能被 sdp.parse_struct 完整解回")
        ctx = {}
        HANDLERS[OP_INIT_CS](ctx)
        if int(us.union().get('id') or 0):
            fails.append('Reading guild init implicitly created a guild')
        gamedata.doc()['stages']['1102001'] = 3
        create_union(name='Test Guild')
        body, label = HANDLERS[OP_INIT_CS](ctx)
        fs, used = sdp.parse_struct(body)
        print("   %s  %dB 解析 %d/%d" % (label, len(body), used, len(body)))
        if used != len(body):
            fails.append("21402 解析不完整 %d/%d" % (used, len(body)))
        top = fs[0].value if (len(fs) == 1 and fs[0].typ == T_SBEG) else fs
        tags = {f.tag: f for f in top}
        print("   顶层 tag %s（期望含 0/1/2/6/7/8）" % sorted(tags))
        for t in (0, 1, 2, 6, 7, 8):
            if t not in tags:
                fails.append("21402 缺 tag%d（%s）"
                             % (t, [k for k, v in _tags(OP_INIT_SC).items() if v == t]))

        print()
        print("② IsHaveUnion 三条件（iUnionId / iPostId / #vMembers>0）")
        uid = _int(tags[0].value, BRIEF_TAG["iUnionId"], 0) if 0 in tags else 0
        post = _int(tags[2].value, SELF_TAG["iPostId"], 0) if 2 in tags else 0
        nmem = int(tags[1].value[0]) if (1 in tags and tags[1].typ == T_VEC) else 0
        print("   iUnionId=%s iPostId=%s #vMembers=%s -> %s"
              % (uid, post, nmem, bool(uid) and bool(post) and nmem > 0))
        if not uid:
            fails.append("IsHaveUnion 第1件：iUnionId 为空")
        if not post:
            fails.append("IsHaveUnion 第2件：iPostId 为空")
        if nmem <= 0:
            fails.append("IsHaveUnion 第3件：#vMembers 为空")
        # 成员行里的 iPostId 也必须真有值（客户端成员管理按它分组）
        mem0 = tags[1].value[1][0]
        mrow = mem0.value if mem0.typ == T_SBEG else []
        print("   首名成员 tag%d(iPostId)=%s tag%d(iJoinTime)=%s"
              % (MEMBER_TAG["iPostId"], _int(mrow, MEMBER_TAG["iPostId"], 0),
                 MEMBER_TAG["iJoinTime"], _int(mrow, MEMBER_TAG["iJoinTime"], 0)))
        if not _int(mrow, MEMBER_TAG["iPostId"], 0):
            fails.append("成员行 iPostId=0（客户端成员管理按 iPostId 分组，0 会落空组）")

        print()
        print("②-1 21461 -> 21462 返回配置中的公会商店商品")
        shop_body, shop_label = HANDLERS[OP_SHOP_INFO_CS]({})
        shop_fs, shop_used = sdp.parse_struct(shop_body)
        shop_top = shop_fs[0].value if (shop_fs and shop_fs[0].typ == T_SBEG) else shop_fs
        shop_fields = {f.tag: f for f in shop_top}
        shop_vec = shop_fields.get(0)
        nshop = int(shop_vec.value[0]) if shop_vec and shop_vec.typ == T_VEC else 0
        print("   %s；解析 %d/%d；商品数=%d" %
              (shop_label, shop_used, len(shop_body), nshop))
        if shop_used != len(shop_body):
            fails.append("21462 解析不完整")
        if nshop != 17:
            fails.append("21462 must select exactly 17 configured columns: %d" % nshop)
        if not shop_vec or shop_vec.typ != T_VEC:
            fails.append("21462 缺少 vShopGrid")
        else:
            grid_ids = set()
            valid_rows = 0
            config_ids = {int(r.get("m_ID") or 0)
                          for r in union_cfg.dicts("GuildShop")
                          if int(r.get("m_PutOnShelf") or 0) >= 1}
            for entry in shop_vec.value[1]:
                elem = entry.value if entry.typ == T_SBEG else []
                vals = {f.tag: int(f.value) for f in elem
                        if f.typ in (T_POS, T_NEG)}
                if vals.get(0, 0) and vals.get(2, 0):
                    valid_rows += 1
                    grid_ids.add(vals[0])
                    if (vals[2] not in config_ids or
                            int(union_cfg.guild_shop()[vals[2]]['m_ShopColumnsID']) != vals[0]):
                        fails.append("21462 商品格/配置主键映射错误：%s" % vals)
            if valid_rows != nshop or len(grid_ids) != nshop:
                fails.append("21462 商品格/商品 ID 解码异常：%d/%d，有效格 %d" %
                             (len(grid_ids), nshop, valid_rows))

        print()
        print("②-2 21463 -> 21464 购买：成功发奖扣公会币，失败不改状态")
        shop_state = us.union().setdefault("shop", {})
        shop_state["week"] = us.week_index()
        shop_state["bought"] = {}
        us.union()["level"] = 1
        _set_wallet(UNION_COIN, 1000)
        before_reward = gamedata.item_count(1)
        buy_ctx = {"cs": proto2.enc_wrap(OP_SHOP_BUY_CS,
                                          {"iGridId": 1003, "iNum": 1})}
        buy_body, buy_label = HANDLERS[OP_SHOP_BUY_CS](buy_ctx)
        buy_fs, buy_used = sdp.parse_struct(buy_body)
        buy_top = buy_fs[0].value if buy_fs and buy_fs[0].typ == T_SBEG else buy_fs
        buy_vals = {f.tag: int(f.value) for f in buy_top
                    if f.typ in (T_POS, T_NEG)}
        wallet_after = union_wallet().get(UNION_COIN, 0)
        reward_after = gamedata.item_count(1)
        push_rows = pushes(OP_SHOP_BUY_CS, buy_ctx)
        print("   %s；响应=%s；公会币=%d；奖励道具1=%d；推送=%s" %
              (buy_label, buy_vals, wallet_after, reward_after - before_reward,
               [p[0] for p in push_rows]))
        if buy_used != len(buy_body) or buy_vals.get(1) != 1:
            fails.append("21464 成功购买响应错误")
        if wallet_after != 940 or reward_after - before_reward != 10000:
            fails.append("公会商店购买未正确扣款/发奖")
        if 20206 not in [p[0] for p in push_rows]:
            fails.append("公会商店购买未推送公会币")
        if pushes(OP_SHOP_BUY_CS, buy_ctx):
            fails.append("购买推送重复消费")

        for grid, qty, wallet, level, label in (
                (1003, 1, 0, 1, "余额不足"),
                (1001, 1, 1000, 1, "等级不足"),
                (999999, 1, 1000, 8, "无效商品"),
                (1003, 0, 1000, 1, "非法数量")):
            us.union()["level"] = level
            _set_wallet(UNION_COIN, wallet)
            before_reward = gamedata.item_count(1)
            before_bought = dict((us.union().get("shop") or {}).get("bought") or {})
            fail_ctx = {"cs": proto2.enc_wrap(OP_SHOP_BUY_CS,
                                               {"iGridId": grid, "iNum": qty})}
            fail_body, _ = HANDLERS[OP_SHOP_BUY_CS](fail_ctx)
            fail_fs, fail_used = sdp.parse_struct(fail_body)
            fail_top = fail_fs[0].value if fail_fs and fail_fs[0].typ == T_SBEG else fail_fs
            fail_vals = {f.tag: int(f.value) for f in fail_top
                         if f.typ in (T_POS, T_NEG)}
            if (fail_used != len(fail_body) or fail_vals.get(1, 0) != 0
                    or union_wallet().get(UNION_COIN, 0) != wallet
                    or gamedata.item_count(1) != before_reward
                    or (us.union().get("shop") or {}).get("bought") != before_bought):
                fails.append("%s 时购买产生副作用或响应错误" % label)

        print()
        print("③ mBossInfo（tag6）形状：键=iProgress，值=UnionBossData")
        if 6 in tags and tags[6].typ == T_MAP:
            cnt, pairs = tags[6].value
            print("   %d 对；键=%s" % (cnt, [p.value for p in pairs[0::2]]))
            if cnt <= 0:
                fails.append("mBossInfo 为空（龙面板显示未解锁）")
            else:
                val = pairs[1].value if pairs[1].typ == T_SBEG else []
                hp = _int(val, 1, -1)
                rt = _int(val, 0, 0)
                print("   iCurBossHp=%s iRefreshTime=%s" % (hp, rt))
                if hp < 0:
                    fails.append("mBossInfo 值缺 iCurBossHp")
                if rt <= 0:
                    fails.append("mBossInfo 值 iRefreshTime<=0（客户端 IsBossUnlock 判假）")
        else:
            fails.append("21402 没有 mBossInfo（tag6）")

        print()
        print("④ 建会 -> 退会 -> 再加入：状态迁移正确且幂等")
        # The test explicitly created its fixture guild above.
        id1 = int(us.union().get("id") or 0)
        n1 = len(us.union().get("members") or [])
        # 重复建会必须幂等
        ctx2 = {}
        b2, l2 = HANDLERS[OP_CREATE_CS](ctx2)
        id2 = int(us.union().get("id") or 0)
        print("   重复建会: id %s -> %s 成员 %d -> %d  %s"
              % (id1, id2, n1, len(us.union().get("members") or []), l2))
        if id2 != id1:
            fails.append("重复建会换了 id（不幂等）")
        if len(us.union().get("members") or []) != n1:
            fails.append("重复建会多加了成员")
        # 退会
        ctx3 = {}
        b3, l3 = HANDLERS[OP_QUIT_CS](ctx3)
        print("   退会: %s -> id=%s 成员=%d"
              % (l3, us.union().get("id"), len(us.union().get("members") or [])))
        if int(us.union().get("id") or 0) != 0:
            fails.append("退会后 id 没清零")
        if us.union().get("members"):
            fails.append("退会后成员表没清空")
        out3 = pushes(OP_QUIT_CS, ctx3)
        print("   退会推送 %s" % [o[0] for o in out3])
        # 退会后 21402 不能再声称"有公会"（否则 IsHaveUnion 判真 = 空面板）
        b4, l4 = HANDLERS[OP_INIT_CS]({})
        fs4, u4 = sdp.parse_struct(b4)
        t4 = {f.tag: f for f in (fs4[0].value if fs4 and fs4[0].typ == T_SBEG else fs4)}
        print("   退会后 21401 保持未入会: id=%s 成员=%s"
              % (_int(t4[0].value, BRIEF_TAG["iUnionId"], 0) if 0 in t4 else 0,
                 int(t4[1].value[0]) if 1 in t4 and t4[1].typ == T_VEC else 0))
        # 再加入
        ctx5 = {}
        b5, l5 = HANDLERS[OP_JOIN_CS](ctx5)
        id5 = int(us.union().get("id") or 0)
        # 再 join 一次：必须幂等（列表长度不变）
        n_before = len(us.union().get("members") or [])
        b6, l6 = HANDLERS[OP_JOIN_CS]({})
        n_after = len(us.union().get("members") or [])
        print("   重复加入: 成员 %d -> %d（%s）" % (n_before, n_after, l6))
        if n_after != n_before:
            fails.append("重复加入多加了成员（不幂等）")
        if int(us.union().get("id") or 0) != id5:
            fails.append("重复加入换了 id（不幂等）")

        print()
        print("⑤ pushes() 连调两次，第二次必须 0 条（阶段487 教训）")
        ctx7 = {}
        HANDLERS[OP_INIT_CS](ctx7)

        # ⑤-1 只改「基础属性」（公告）-> 20124 必须发，20125 可以不发
        cs7 = proto2.enc(OP_UPDATEATTR_CS,
                         {"stBaseAttr": {"sBulletin": "自检公告-%d" % us.now()},
                          "vChangeFlag": [1, 2]})
        ctx7["cs"] = cs7
        b7, l7 = HANDLERS[OP_UPDATEATTR_CS](ctx7)
        print("   %s" % l7)
        outa = pushes(OP_UPDATEATTR_CS, ctx7)
        outb = pushes(OP_UPDATEATTR_CS, ctx7)
        ops_a = [o[0] for o in outa]
        print("   只改公告 -> 推送 %s；第二次 %d 条" % (ops_a, len(outb)))
        if PUSH_BASE_ATTR not in ops_a:
            fails.append("20124 没发（客户端不会重画公会属性）")
        if outb:
            fails.append("pushes 没清账（第二次仍 %d 条）" % len(outb))

        # ⑤-2 造一个**数值项**变化（公会见习经验）-> 20125 必须发（Lead 口径）
        us.union()["exp"] = int(us.union().get("exp") or 0) + 100
        us.union()["weekExp"] = int(us.union().get("weekExp") or 0) + 10
        us.mark()
        ctx8 = {}
        ctx8["cs"] = proto2.enc(OP_UPDATEATTR_CS, {"stBaseAttr": {}})
        HANDLERS[OP_UPDATEATTR_CS](ctx8)
        out8 = pushes(OP_UPDATEATTR_CS, ctx8)
        ops8 = [o[0] for o in out8]
        print("   数值项变化 -> 推送 %s" % ops8)
        if PUSH_EXTRA_ATTR not in ops8:
            fails.append("20125 没发（公会经验/等级不会刷）")
        for _op, _b, _lab in (outa + out8):
            _fs, _used = sdp.parse_struct(_b)
            if _used != len(_b):
                fails.append("%s 解析不完整" % _lab)
        # 20125 的 12 个标量一个不能少（少一个客户端那一格不刷）
        e25 = [x for x in out8 if x[0] == PUSH_EXTRA_ATTR]
        if e25:
            _fs, _ = sdp.parse_struct(e25[0][1])
            _top25 = _fs[0].value if _fs and _fs[0].typ == T_SBEG else _fs
            n25 = len(_top25)
            print("   20125 实际写了 %d 个标量（必须 = 12，少一个客户端那格读到 nil）" % n25)
            if n25 < 12:
                fails.append("20125 只写了 %d 个标量（应 12）" % n25)

        print()
        print("⑥ 其余 12 个 op 的 SC 字节都能完整解析")
        cases = [
            (OP_CREATE_CS, b"", "建会"),
            (OP_JOIN_CS, b"", "加入"),
            (OP_UPDATEATTR_CS, b"", "改属性"),
            (OP_APPOINT_CS, b"", "改职位"),
            (OP_KICK_CS, b"", "踢人"),
            (OP_SEARCH_CS, proto2.enc(OP_SEARCH_CS, {"sUnionName": "测"}), "搜索"),
            (OP_RECOMMEND_CS, b"", "推荐"),
            (OP_RANK_CS, b"", "排行"),
            (OP_DETAIL_CS, proto2.enc(OP_DETAIL_CS, {"iUnionId": 0}), "详情"),
            (OP_REFUSEINVITE_CS, b"", "拒邀请"),
            (OP_HANDLEJOIN_CS, b"", "审批"),
        ]
        for op, cs, name in cases:
            b, lab = HANDLERS[op]({"cs": cs})
            fsx, usedx = sdp.parse_struct(b)
            ok = (usedx == len(b))
            print("   %-6s op%-6d %-4dB %s" % (name, op, len(b),
                                               "OK" if ok else "★解析不完整"))
            if not ok:
                fails.append("%s(%d) 解析不完整" % (name, op))
            pushes(op, {})      # 顺带确认任意 op 调 pushes 不炸

        print()
        print("⑦ 排行/详情里的字段名与 proto_all 一致（不许自造）")
        row = simple_row()
        bad = [k for k in (row or {}) if k not in SIMPLE_TAG and k != "stMaster"]
        print("   CmdUnionSimpleData 多余键: %s" % (bad or "无"))
        if bad:
            fails.append("CmdUnionSimpleData 出现自造字段 %s" % bad)
        brief = union_brief()
        bad2 = [k for k in (brief or {}) if k not in BRIEF_TAG]
        print("   CmdUnionBriefData 多余键: %s" % (bad2 or "无"))
        if bad2:
            fails.append("CmdUnionBriefData 出现自造字段 %s" % bad2)
        sdata = self_data()
        bad3 = [k for k in (sdata or {}) if k not in SELF_TAG]
        print("   CmdUnionSelfData 多余键: %s" % (bad3 or "无"))
        if bad3:
            fails.append("CmdUnionSelfData 出现自造字段 %s" % bad3)

        print()
        print("⑧ 真档未被触碰")
        print("   真档路径 %s" % real)
        print("   本轮全部操作都在 %s" % tmp)
        if real and os.path.exists(real):
            print("   （真档存在，但 SAVE_PATH 全程指向临时目录）")
    finally:
        gamedata._D = None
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
