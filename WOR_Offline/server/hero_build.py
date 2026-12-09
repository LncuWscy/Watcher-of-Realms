# -*- coding: utf-8 -*-
"""Cmd_Hero_GetList_SC(10402) 的真实数据构造器（阶段 396）。

【结构（游戏内实测导出）】
Cmd_Hero_GetList_SC 12 字段：
    0 vHeroList      -> [CmdHeroData]
    1 vHeroTeam      -> [CmdHeroTeamData]
    2 iHeroListLimit
    3 iPickOneInThreeFlag
    4 mBaseIdHero
    5 mHeroLock
    6 vOwnHeroBaseId
    7 vHeroStoryGetReward
    8 mHeroTeamName
    9 vCampHeroPerfectReward
   10 vSetShowHeroId
   11 iHeroHistoryMaxNum

CmdHeroData 17 字段（tag:名字:类型码:默认）：
    0  iHeroId       8  实例唯一 id
    1  iBaseId       8  配置 id（有效范围 2001.. 实测 311 个）
    2  iLevel        8
    3  iExp          8
    5  iLastFightTime 8
    6  iPower        8
   10  iHeroRewardFlag 8
   11  iGetTime      8
   12  iStarLevel    8
   13  iSublimLevel  8
   16  mSkillLevel   15 (Struct)
   17  iAwakeningFlag 8
   18  iSkinId       8
   19  bLike         1 (Bool)
   20  vEquipSlot    14 (Vector)
   21  uiHeroShapeId 8
   22  bIsHiddenShape 1 (Bool)

CmdHeroTeamData：1 iTeamId(8) / 2 vHeroId(14 Vector)

【客户端实测依据】
- GetAllHeroList / GetHeroDataListByBaseId 都返回空 -> 因为没有下发实例
- GetHeroBasePowerById(2001)=831，有效 baseId 共 311 个
- GetHeroAllAttrsByUid(任意) 返回空表 -> 说明它按 iHeroId 查实例
"""
import io
import json
import os
import sys

sys.path.insert(0, r"D:\WOR_Offline\server")
sys.stdout.reconfigure(encoding="utf-8")

from sdp import w_sbeg, w_send, w_pos, w_str, w_header, w_varint, T_VEC, T_MAP

# 外层边界：与所有 SC 一致，SBeg(0)/SEnd(0)
OUT_SBEG = 0
OUT_SEND = 0

# 实测有效的英雄 baseId（阶段394 扫描 1..4000 得到的 311 个）
# 这里挑前 10 个做默认阵容
DEFAULT_BASE_IDS = [2004, 2005, 2002, 2001, 2003, 2006, 2007, 2008, 2009, 2010]

# [阶段441 ★ 修复战斗无英雄卡片 / 战斗无法结束]
# 每个英雄在 CData_Growing 里**只有特定星级**有配置，星级填错会导致：
#   "获取CData_Growing表格配置失败，主鍵=2004, 副键=1"
#   -> 客户端算不出英雄属性 -> 战斗布阵界面卡片空白 -> 战斗无法结束
# 实测各 baseId 的合法星级（游戏内 CData_Growing.GetValue_ByID 遍历）：
VALID_STARS = {
    2001: (3, 7),
    2002: (4, 7),
    2003: (3, 7),
    2004: (5, 7),
    2005: (3, 7),
    2006: (4, 7),
    2007: (2, 7),
    2008: (1, 7),
    2009: (4, 7),
    2010: (3, 7),
}


def min_star(base_id):
    """返回该英雄在配置里存在的最低星级（安全默认值）。"""
    rng = VALID_STARS.get(base_id)
    return rng[0] if rng else 1

# [阶段402] 仓库容量默认值。
# 这两个字段不写 -> 客户端视为 0 -> UI 显示「英雄 N/0」，占满且扩充无效。
# [阶段511] 200 -> 500，并改成从 hero_bag 取（单一真源），这里只留兜底常量。
DEFAULT_LIST_LIMIT = 500
DEFAULT_HISTORY_MAX = 500


def hero_data(hero_id, base_id, level=1, exp=0, power=0, star=1,
              get_time=None, hero_shape_id=0, skin_id=0, extra=None):
    """构造一个 CmdHeroData（不含外层 Vector 元素包装）。

    [阶段396 实测对齐] 客户端 def.pack 一个只设了 iHeroId/iBaseId/iLevel/
    iStarLevel/iPower 的英雄，字节是：
        70 00 a18d06 01 d40f 02 01 06 a006 0c 03 80
        即 tag0=100001  tag1=2004  tag2=1  tag6=800  tag12=3
    **注意它没有写 tag11(iGetTime)** —— 值为 0 的字段会被省略，
    所以这里 get_time 默认 None（不写），避免与客户端行为不一致。
    """
    b = bytearray()
    b += w_pos(0, hero_id)          # iHeroId
    b += w_pos(1, base_id)          # iBaseId
    if level:
        b += w_pos(2, level)        # iLevel
    if exp:
        b += w_pos(3, exp)          # iExp
    if power:
        b += w_pos(6, power)        # iPower
    if get_time:
        b += w_pos(11, get_time)    # iGetTime（默认不写，与客户端一致）
    if star:
        b += w_pos(12, star)        # iStarLevel
    if skin_id:
        b += w_pos(18, skin_id)     # iSkinId
    if hero_shape_id:
        b += w_pos(21, hero_shape_id)  # uiHeroShapeId
    # mSkillLevel / vEquipSlot 留空（客户端会补默认）
    if extra:
        for tag, val in extra:
            b += w_pos(tag, val)
    return bytes(b)


def build_hero_list(heroes=None, list_limit=None,
                    history_max=None,
                    teams="auto", own_base_ids=None):
    """构造 Cmd_Hero_GetList_SC 负载（不含外层 SBeg/SEnd）。

    heroes: [(hero_id, base_id, kwargs), ...]，默认用 DEFAULT_BASE_IDS 造 10 个
    teams:  "auto" = 自动组一队；None = 不写；列表 = 按给定写
    own_base_ids: None = 不写（与客户端 def.pack 默认行为一致）

    [阶段396 逐字节对齐依据]
        客户端 def.pack(只设 5 个字段的英雄) =
            70 50 01 70 00 a18d06 01 d40f 02 01 06 a006 0c 03 80 80
        即：外层 SBeg(0)，Vector(0)=count 1，元素 SBeg(0)...SEnd(0)。
        值为 0 的可选字段（如 iGetTime）**一律省略**。

    [阶段402 ★ 修复仓库容量 bug]
        list_limit 必须显式下发！
        之前为对齐空对象字节把它默认成 None（不写 tag2），结果客户端把
        iHeroListLimit 当成 0 -> UI 显示「英雄 3/0」，3 个英雄直接占满，
        点扩充也没用（因为服务端从不更新这个值）。
        实测：`m_CharactorHeroListLimit` 会直接取这个字段的值。
        tag2 = iHeroListLimit，tag11 = iHeroHistoryMaxNum。
    """
    # [阶段402] 容量从 hero_bag 统一取，保证「扩充」后下次拉列表也是新值。
    # [阶段511] `build_hero_list()` 的默认参数是 DEFAULT_LIST_LIMIT(500)，
    #   永远不是 None —— 于是这个 if 从来没生效过，容量恒为常量。
    #   改成「未显式传就取真源」，判据用 sentinel 而不是 None。
    try:
        import hero_bag as _hb
        if list_limit is None or list_limit == DEFAULT_LIST_LIMIT:
            list_limit = _hb.get_capacity()
    except Exception:
        if list_limit is None:
            list_limit = DEFAULT_LIST_LIMIT

    if heroes is None:
        # [阶段441] 星级必须用该英雄配置里真实存在的值，
        # 否则 CData_Growing 查不到 -> 布阵卡片空白、战斗无法结束。
        heroes = [(100001 + i, bid,
                   {"power": 800 + i * 137, "star": min_star(bid)})
                  for i, bid in enumerate(DEFAULT_BASE_IDS)]

    out = bytearray()

    # --- 0 vHeroList: Vector，元素用 SBeg(0)/SEnd(0) 包 ---
    els = bytearray()
    for item in heroes:
        hid, bid = item[0], item[1]
        kw = item[2] if len(item) > 2 else {}
        els += w_sbeg(0) + hero_data(hid, bid, **kw) + w_send(0)
    out += w_header(0, T_VEC) + w_varint(len(heroes)) + bytes(els)

    # --- 1 vHeroTeam: Vector of CmdHeroTeamData ---
    # [阶段418 ★ 修复队伍成员为空 -> 战斗无角色]
    #   之前为对齐字节把 vHeroId 砍掉，只发队号 -> 客户端队伍为空 ->
    #   点「开始」时 vFightHeros=0 -> 战斗界面没角色可放、无法结束。
    #   实测 vHeroId 的元素是 CmdHeroTeam 结构（不是整数）：
    #       CmdHeroTeam{ iHeroId(tag0), iSquadId(tag1), iLordPosition(tag2) }
    #   正确编码：vHeroTeam 元素 = SBeg(0) + iTeamId(tag1) + vHeroId(tag2=Vector)
    #             每个 Vector 元素再 SBeg(0) + iHeroId + iSquadId + iLordPosition + SEnd(0)
    if teams == "auto":
        # [阶段459] 队伍只放前 TEAM_SIZE 个英雄（第一关 maxHero=2）。
        # 之前把 10 个全塞进队伍，客户端按 maxHero=2 截断，
        # 造成 squad 分配错乱，布阵卡片出不来。
        _tsz = int(os.environ.get("WOR_TEAM_SIZE", "2"))
        teams = [(1, [h[0] for h in heroes[:_tsz]])]
    if teams:
        tel = bytearray()
        for item in teams:
            tid = item[0]
            hids = item[1] if len(item) > 1 else []
            t = bytearray()
            t += w_pos(1, tid)                                   # iTeamId (tag1)
            if hids:
                inner = bytearray()
                for idx, h in enumerate(hids):
                    # CmdHeroTeam: iHeroId(tag0), iSquadId(tag1), iLordPosition(tag2)
                    # [阶段459] 全部英雄同属 squad 1 —— 实测客户端对 squad 的分配
                    # 有自己的规则，我们统一给 1 最安全（第一关 maxHero=2 也够）。
                    inner += w_sbeg(0)
                    inner += w_pos(0, h)          # iHeroId
                    inner += w_pos(1, 1)          # iSquadId = 1
                    inner += w_send(0)
                t += w_header(2, T_VEC) + w_varint(len(hids)) + bytes(inner)
            tel += w_sbeg(0) + bytes(t) + w_send(0)
        out += w_header(1, T_VEC) + w_varint(len(teams)) + bytes(tel)

    # --- 2 iHeroListLimit ---
    if list_limit:
        out += w_pos(2, list_limit)

    # --- 6 vOwnHeroBaseId ---
    if own_base_ids:
        inner = bytearray()
        for bid in own_base_ids:
            inner += w_pos(0, bid)
        out += w_header(6, T_VEC) + w_varint(len(own_base_ids)) + bytes(inner)

    # --- 11 iHeroHistoryMaxNum ---
    if history_max:
        out += w_pos(11, history_max)

    return bytes(out)


def wrap(payload, sbeg=OUT_SBEG, send=OUT_SEND):
    return w_sbeg(sbeg) + payload + w_send(send)


if __name__ == "__main__":
    from sdp import parse_struct, T_SBEG, T_VEC

    p = build_hero_list()
    full = wrap(p)
    print("英雄列表负载 %d 字节，整包 %d 字节" % (len(p), len(full)))
    print("前 48B:", full[:48].hex(" "))
    print("末 8B :", full[-8:].hex(" "))

    fs, _ = parse_struct(full)
    top = fs[0].value if (len(fs) == 1 and fs[0].typ == T_SBEG) else fs
    print()
    print("顶层字段 %d 个：" % len(top))
    for f in top:
        if f.typ == T_VEC:
            cnt, sub = f.value
            print("  tag %-3d Vec  count=%d  元素字段数=%d" % (f.tag, cnt, len(sub)))
            # 展开第一个元素
            if sub and sub[0].typ == T_SBEG:
                el = sub[0].value
                print("        元素0 字段: %s"
                      % ", ".join("t%d=%r" % (x.tag, x.value) for x in el[:8]))
        else:
            print("  tag %-3d %s = %r" % (f.tag, "Pos" if f.typ == 0 else f.typ, f.value))

    # [阶段511] 容量断言：默认下发必须是 500，且必须来自 hero_bag 真源。
    tag2 = [f for f in top if f.tag == 2]
    assert tag2, "10402 缺 tag2 iHeroListLimit（客户端会显示 N/0）"
    cap = tag2[0].value
    import hero_bag
    assert cap == hero_bag.get_capacity(), (cap, hero_bag.get_capacity())
    assert cap >= 500, "容量 %d < 500，装不下 312 个 baseId" % cap
    print("\n[OK] tag2 iHeroListLimit = %d（>= 312 个英雄，且等于 hero_bag 真源）" % cap)
