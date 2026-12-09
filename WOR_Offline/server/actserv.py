# -*- coding: utf-8 -*-
"""活动列表（50001/50002）—— 召唤卡池的真正载体（阶段479b）。

【为什么要它】用户实测：点召唤按钮，面板「上下浮动一下」就退回主城。
客户端 Flog 给出决定性证据：

    [Error]-没有卡池
    source:.../UI/Form_Lottery.lua, line:191

反汇编 Form_Lottery 得到它取卡池的路径：
    mtActivityData():GetLotteryPoolById(self.m_CurrentPool.m_PoolId)
⇒ **卡池属于「活动」（activity type = 54）**，是服务端下发的活动数据，
   而不是本地配置表。我们此前对 50001 回的是空对象 → 活动列表空 →
   GetLotteryPoolById 返回 nil → 面板自己关掉。**与抽卡逻辑无关**。

【三条链路（全在 Lua 侧取证，dump.cs 里没有这些 wire struct）】
  50001 Cmd_Act_GetList_CS          客户端要活动列表（登录后必发，见总进度索引 §四的 34 条）
  50002 Cmd_Act_GetList_SC          vActivity: vec<CmdActivityData> + vStatusData: vec<CmdActivityStatus>
  CmdActivityData 里三个字段装 **序列化 blob**（活动 54 的卡池配置）：
      sCommParamLua  / sCommParamSdp   → sdp.pack(ActCommonCfgLotteryPool)
      sClientParamLua/ sClientParamSdp → sdp.pack(ActClientCfgLotteryPool)
  CmdActivityStatus.sStatusDataSdp     → sdp.pack(CmdActLotteryPool_Status)

【blob 的字段表怎么来的】客户端 Lua 里有这些结构的 Definition（chunk @17406527），
形态是 `{tag, flag, typecode, default}`。我写了一个小解析器把定义 chunk 的指令流
还原成表（`_tools/_q_actdef4.py`），产物在 `_docs/gacha/act_lottery_defs.json`。
本模块把它注册进 proto2 的 struct 表，于是 proto2.enc_struct() 就能直接编 blob ——
**不需要任何手写字节**。

【为什么 blob 要带 SBeg/SEnd 外框】客户端 `def.pack(def.new())` 实测输出 `70 80`
（见 role_init_v2 的注释），即「pack 一个结构 = SBeg(0)+字段+SEnd(0)」。
blob 是同一个 pack 的产物，所以照这个形态写。若将来发现客户端不认，
把 `WOR_ACT_BLOB_FRAME=0` 一改即可（见 blob()）。

自检：python actserv.py
"""
import io
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")

import proto2  # noqa: E402
from sdp import w_sbeg, w_send  # noqa: E402

ACT_TYPE_LOTTERY_POOL = 54
OP_ACT_GETLIST_CS, OP_ACT_GETLIST_SC = 50001, 50002
OP_ACT_STATUS_CS, OP_ACT_STATUS_SC = 50003, 50004
OP_ACT_DEFERRED_CS, OP_ACT_DEFERRED_SC = 50005, 50006

_HERE = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(os.path.dirname(_HERE))
DEFS_JSON = os.environ.get(
    "WOR_ACT_DEFS",
    os.path.join(_PROJECT_ROOT, "_docs", "gacha", "act_lottery_defs.json"))
LOTTERY_DETAILS_JSON = os.environ.get(
    "WOR_LOTTERY_DETAILS",
    os.path.join(_PROJECT_ROOT, "_docs", "muf_export", "LotteryDetails.json"))
CFG_GACHA_JSON = os.environ.get(
    "WOR_CFG_GACHA",
    os.path.join(_PROJECT_ROOT, "_docs", "gacha", "cfg_gacha.json"))

# 兜底：DEFS_JSON 丢了也能跑（内容与它一致，来自 _q_actdef4.py 的解析结果）
FALLBACK_DEFS = {
    "ActClientLotteryPoolmModuleCfg": [
        ["iType", 0, "8"], ["sTitle", 1, "13"], ["sContent", 2, "13"]],
    "ActClientLotteryPoolmGruaranteeModuleCfg": [
        ["sTitle", 0, "13"], ["sContent", 1, "13"]],
    "ActClientCfgLotteryPool": [
        ["sGruaranteeDetail", 0, "13"], ["iSoftId", 1, "8"],
        ["mModuleCfg", 2, "map:8,ActClientLotteryPoolmModuleCfg"],
        ["LotteryBG", 3, "13"], ["FactionHeroShow", 4, "vec:8"],
        ["LimitedQualityPool", 5, "13"], ["LimitedHeroPool", 6, "13"],
        ["LimitedSpecialPool", 7, "8"], ["HeroTag", 8, "vec:8"],
        ["iShowLord", 9, "8"],
        ["mGruaranteeModuleCfg", 10, "map:8,ActClientLotteryPoolmGruaranteeModuleCfg"],
        ["sCollaborationCDN", 11, "13"]],
    "ActCommonCfgLotteryPool": [
        ["iPoolId", 0, "8"], ["isShow", 1, "8"], ["iLimitNum", 2, "8"],
        ["iDecideType", 3, "8"], ["vOrderIds", 4, "vec:8"],
        ["iLinkRandomPoolId", 5, "8"], ["vLimitOrderIds", 6, "vec:8"],
        ["iDefaultRandom", 7, "8"], ["iLimitRandom", 8, "8"],
        ["iRandomStartTime", 9, "8"], ["iRandomEndTime", 10, "8"],
        ["isShowFiveStar", 11, "8"], ["iGruaranteeCount", 12, "8"],
        ["iOptionalUpWeight", 13, "8"], ["bIsComebackAct", 14, "8"],
        ["uiSpecialPoolUpType", 15, "8"], ["vFactionHeroShow", 16, "vec:8"],
        ["vLimitChooseHeroList", 17, "vec:8"], ["vLimitChooseGroupIds", 18, "vec:8"],
        ["sChooseHeroResource", 19, "13"], ["uiCampLordChoose", 20, "8"],
        ["bCollaboration", 21, "8"], ["vCollaborationHeroes", 22, "vec:CmdIDNum"]],
    "CmdActLotteryPool_Status": [["uiPoolRedfractionWeight", 0, "8"]],
}


def _load_defs():
    """读定义表；同时把「解析器给的 dict 形态」和「兜底的 list 形态」统一成 list。"""
    raw = None
    if os.path.exists(DEFS_JSON):
        try:
            raw = json.load(io.open(DEFS_JSON, encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            print("[act] 定义表读取失败，用内置兜底: %r" % (e,), file=sys.stderr)
    if not raw:
        return {k: [tuple(x) for x in v] for k, v in FALLBACK_DEFS.items()}
    out = {}
    for sname, fields in raw.items():
        rows = []
        if isinstance(fields, dict):
            for fname, spec in fields.items():
                tc = _tc_of(spec.get("type"))
                rows.append((fname, int(spec.get("tag") or 0), tc))
        else:
            rows = [tuple(x) for x in fields]
        rows.sort(key=lambda x: x[1])
        out[sname] = rows
    return out


def _tc_of(t):
    """定义里的类型 → proto2 的 tc 写法。

    解析器给的是 8 / 13 / 'SdpVector()' / 'SdpMap(ActClientLotteryPoolmModuleCfg)' /
    'SdpVector(CmdIDNum)' 这几种；这里映射成 '8' / '13' / 'vec:8' / 'map:8,X'。
    容器元素类型没解出来时按 8（int）—— 与定义里 `SdpVector` 后紧跟的 LOADK 8 一致。
    """
    if isinstance(t, int):
        return str(t)
    s = str(t or "8")
    if s.startswith("SdpVector"):
        inner = s[s.find("(") + 1:s.rfind(")")].strip()
        return "vec:%s" % (inner or "8")
    if s.startswith("SdpMap"):
        inner = s[s.find("(") + 1:s.rfind(")")].strip()
        kt, sep, vt = inner.partition(",")
        # 客户端定义的单参数 SdpMap(X) 表示 map<uint, X>，不是 map<X, uint>。
        # 这些详情映射过去始终为空，因此旧方向错误一直没有触发编码异常。
        if not sep:
            return "map:8,%s" % (kt or "8")
        return "map:%s,%s" % (kt or "8", vt or "8")
    return "8"


_DEFS = None
_REGISTERED = 0


def defs():
    global _DEFS
    if _DEFS is None:
        _DEFS = _load_defs()
    return _DEFS


def register():
    """把定义注册进 proto2 的 struct 表（幂等）。

    注册后 proto2.enc_struct('ActCommonCfgLotteryPool', {...}) 就能用，
    所以 blob 的字节完全由既有的、与客户端逐字节对账过的编码器产出。
    """
    global _REGISTERED
    st = proto2._doc.get("struct")
    if not st:
        return 0
    key = len(st)
    if _REGISTERED == key and all(n in st for n in defs()):
        return 0
    n = 0
    for sname, rows in defs().items():
        if sname in st and st[sname]:
            continue
        st[sname] = [{"name": f, "tag": t, "tc": tc} for f, t, tc in rows]
        n += 1
    _REGISTERED = key
    return n


def framed():
    """blob 是否带 SBeg(0)/SEnd(0) 外框。**默认带**（阶段482 实测定案）。

    🚨 这里改过一次方向，两版结论都留着，别再翻回去：
      阶段479b 推断「不带」—— 依据是「客户端把 5 条活动全跳过」，于是设了 0。
      阶段482 实机用**客户端自己的 sdp** 直接 pack 了一次，输出是：

          sdp.pack(D:new() + {iPoolId=2, isShow=1})  ->  70 00 02 01 01 80

      即 `SBeg(0) + Pos(0,2) + Pos(1,1) + SEnd(0)` —— **外框就在里面**。
      所以 479b 那次「活动被跳过」不是外框的问题，而是**字段名**的问题（见下）。

    另一个 482 的实锤：客户端活动记录里，四个承载容器的键名是
        CommonParamLua / ClientParamLua / sStatusData
    而 dump.cs / proto2 的 CmdActivityData 叫
        sCommParamLua  / sClientParamLua  / sStatusDataSdp
    Lua 侧是**另一套名字**（少了 s 前缀、Comm 写成 Common）。用 dump.cs 的名字去
    索引 Lua 对象只会拿到 nil —— 这也是「探针说总池 0」的一半原因。

    WOR_ACT_BLOB_FRAME=0 可切回不带框（排障用）。
    """
    return os.environ.get("WOR_ACT_BLOB_FRAME", "1") == "1"


def blob(struct_name, values):
    """编一个 blob（默认**不带**外框，见 framed() 的实测结论）。"""
    register()
    body = proto2.enc_struct(struct_name, values or {})
    return (w_sbeg(0) + body + w_send(0)) if framed() else body


# ---------------------------------------------------------------- 卡池 → 活动
# 阶段485：20021「惊喜召唤」已并入 1「天降传说」（见 gacha.MERGE_POOLS），
#   两者英雄取并集后只剩一个池，所以这里不再下发 20021。
#   留着它会变成「有活动ID、但池查不到」的空壳活动（面板那栏点进去是空的）。
#
# 阶段5xx（用户报障「召唤只有 3 个卡池 / 英雄不全」）：
#   把池 2「英灵召唤」加回下发名单 —— 它是官服的常驻蓝抽主池
#   （PoolType=[200]、官方 1.6.46 表 141 英雄，是英雄最全的标准池），
#   之前因 20021 覆盖链连带被移除后，玩家能看到的只有 3 个池、且蓝抽主池缺位。
#   现在 20021 仍并入池 1，池 2 独立下发，客户端展示 4 个池：
#     2 英灵召唤 / 1 天降传说 / 30 神圣召唤 / 40001 远古召唤
#   与官方常驻布局一致（20021 活动期官方是用它顶掉池 2 的位置，这里不追求）。
#   环境变量 WOR_ACT_POOLS 仍可整组覆盖（如 WOR_ACT_POOLS=2,30,40001）。
DEFAULT_POOLS = (2, 1, 20149, 30, 40001, 49067)


def _swap_beginner_into_tutorial_slot(ids, beginner_id, rotation_specs):
    """把新手推荐池与当天蓝抽限定池互换，适配客户端的固定栏位教程。"""
    ordered = list(ids)
    blue_id = next((int(pid) for pid, spec in rotation_specs.items()
                    if str((spec or {}).get("rotation_group") or "") == "blue"), None)
    beginner_id = int(beginner_id)
    if blue_id in ordered and beginner_id in ordered:
        blue_index = ordered.index(blue_id)
        beginner_index = ordered.index(beginner_id)
        ordered[blue_index], ordered[beginner_index] = (
            ordered[beginner_index], ordered[blue_index])
    return ordered


def _pool_ids():
    import gacha_preview
    preview = gacha_preview.pool_ids()
    if preview:
        import gacha
        return [pid for pid in preview if gacha.pool(pid) and gacha.pool(pid).get('heroes')]
    env = os.environ.get("WOR_ACT_POOLS")
    if env is not None and env.strip():
        ids = []
        for x in env.split(","):
            try:
                ids.append(int(x.strip()))
            except ValueError:
                pass
    else:
        ids = list(DEFAULT_POOLS)
    # 兜底过滤：只下发 gacha 里**真实存在**的池。
    #   WOR_ACT_POOLS 手写了被合并掉的 id 时也不漏出空壳活动。
    try:
        import gacha as _g
        rotation_specs = {}
        # 未使用环境变量覆盖时，把固定活动和今日轮换的限定池加入活动列表。
        if env is None or not env.strip():
            for row in _g.event_config().get("limited_pools") or []:
                try:
                    pid = int((row or {}).get("pool_id") or 0)
                except (AttributeError, TypeError, ValueError):
                    continue
                if pid and pid not in ids:
                    ids.append(pid)
            rotation_specs = _g.active_rotation_pool_specs()
            for pid in rotation_specs.keys():
                if int(pid) not in ids:
                    ids.append(int(pid))
            # N1-9 后的原生新手池只做追加；默认、限定和轮换池均原样保留。
            for pid in _g.active_beginner_pool_ids():
                if int(pid) not in ids:
                    ids.append(int(pid))
        ids = [p for p in ids if _g.pool(p) and _g.pool_activity_available(p)[0]]
        if env is None or not env.strip():
            # 1.6.39 的 N1-9 强制教程按活动栏位点击，不会按 PoolType=299
            # 搜索目标。新手推荐池因此要占用当天蓝抽限定池原来的栏位；限定池
            # 则移动到新手池原位置，其他活动的相对顺序保持不变。
            ids = _swap_beginner_into_tutorial_slot(
                ids, _g.BEGINNER_RECOMMENDED_POOL_ID, rotation_specs)
    except Exception:  # noqa: BLE001
        pass
    return ids


def _soft_id_for(pid):
    """池 → softId（卡池组）。

    ⚠️ **推断**：客户端配置里没有「池 → softId」的列（阶段479 已取证）。
    这里按 id 族给：2xxxx（英灵）/ 3xxxx（神圣）/ 4xxxx（远古）→ 13 / 101 / 201，
    与 CommonConfig 的 `vSummonGuaranteedNum='13,200;101,20;201,150,200;'` 三个键对应。
    不确定时宁可给 0（客户端只会少显示一栏保底进度，不会报错）。
    WOR_ACT_SOFTID=0 可整体关掉。
    """
    if os.environ.get("WOR_ACT_SOFTID", "1") == "0":
        return 0
    pid = int(pid)
    if pid == 99001:   # 全五星池按远古族处理（水晶 37 / softId 201）
        return 201
    fam = pid // 10000
    return {2: 13, 3: 101, 4: 201}.get(fam, 13 if pid < 10000 else 0)


def _five_star_weight(pid):
    """界面上那个「概率%」的分子：uiPoolRedfractionWeight（万分比）。

    客户端算的是 `roundfloor(weight/10000 × m_LordProbability, 2)`，
    所以这里直接给「5★概率 × 10000」（我们自定的品质概率，见 gacha_rates.json）。
    """
    try:
        import gacha
        pool = gacha.pool(pid)
        if not pool:
            return 0
        tiers = gacha.pool_probabilities(pool)["tiers"]
        return int(round(float(tiers.get("5", 0)) * 100))
    except Exception:  # noqa: BLE001
        return 0


def _hero_names(gacha, ids):
    out = []
    for bid in ids:
        item = gacha.gamedata_items_cache().get(int(bid) + gacha.HERO_ITEM_OFFSET) or {}
        out.append(str(item.get("name") or bid))
    return out


_OFFICIAL_DETAIL_ROWS = None


def _official_detail_row(pool_id):
    """Return the bundled client's native LotteryDetails type-3 payload.

    The two native columns have separate consumers and must not be swapped:
    ``m_LotteryGroup`` is sent through ``LimitedHeroPool`` and expanded by
    ``_GetHeroListFromGroup``; each entry there is ``heroId,groupId`` because
    the lottery tab also reads the first column as a Unit ID. ``m_HeroShow``
    is the type-3 module payload and uses ``itemId,count,weight`` rows just
    like the type-2 UP cards.
    """
    global _OFFICIAL_DETAIL_ROWS
    if _OFFICIAL_DETAIL_ROWS is None:
        result = {}
        try:
            with io.open(LOTTERY_DETAILS_JSON, "r", encoding="utf-8-sig") as f:
                raw = json.load(f)
            for row in raw.get("rows") or []:
                if not isinstance(row, list) or len(row) < 7 or int(row[2] or 0) != 3:
                    continue
                groups = []
                for entry in str(row[5] or "").split(";"):
                    try:
                        value = int(entry.strip())
                    except (TypeError, ValueError):
                        continue
                    if value and value not in groups:
                        groups.append(value)
                parsed = []
                for entry in str(row[6] or "").split(";"):
                    parts = [x.strip() for x in entry.split(",")]
                    if len(parts) < 3:
                        continue
                    try:
                        parsed.append((int(parts[0]), max(1, int(parts[2]))))
                    except (TypeError, ValueError):
                        continue
                if groups or parsed:
                    result[int(row[0])] = {"groups": groups, "heroes": parsed}
        except (OSError, TypeError, ValueError, json.JSONDecodeError):
            result = {}
        _OFFICIAL_DETAIL_ROWS = result
    row = _OFFICIAL_DETAIL_ROWS.get(int(pool_id)) or {}
    return {"groups": list(row.get("groups") or []),
            "heroes": list(row.get("heroes") or [])}


def _official_hero_rows(pool_id):
    return _official_detail_row(pool_id)["heroes"]


def _official_group_content(pool):
    template_id = _detail_template_pool_id(pool)
    groups = _official_detail_row(template_id)["groups"]
    return ";".join(str(int(group_id)) for group_id in groups)


def _limited_hero_group_content(pool):
    """Encode ``heroId,groupId`` rows shared by two client consumers.

    The main lottery tab treats column one as a base hero ID, while the detail
    page treats column two as a CData_Group ID.  Zero is a valid "no extra UP
    card" sentinel for the first consumer, so groups after the native limited
    heroes are paired with zero.
    """
    groups = [int(x) for x in _official_group_content(pool).split(";") if x]
    hero_ids = []
    for entry in str(pool.get("limited_hero_pool") or "").split(";"):
        parts = [x.strip() for x in entry.split(",")]
        try:
            hero_id = int(parts[0])
        except (IndexError, TypeError, ValueError):
            continue
        if hero_id > 0 and hero_id not in hero_ids:
            hero_ids.append(hero_id)
    return ";".join("%d,%d" % (hero_ids[i] if i < len(hero_ids) else 0, group_id)
                    for i, group_id in enumerate(groups))


_CLIENT_GROUP_IDS = None


def _client_group_ids():
    """Return Group IDs that this bundled client's CData_Group can resolve."""
    global _CLIENT_GROUP_IDS
    if _CLIENT_GROUP_IDS is None:
        result = set()
        try:
            with io.open(CFG_GACHA_JSON, "r", encoding="utf-8-sig") as f:
                raw = json.load(f)
            groups = ((raw.get("refs") or {}).get("groups") or {})
            for value in groups:
                try:
                    result.add(int(value))
                except (TypeError, ValueError):
                    continue
        except (OSError, TypeError, ValueError, json.JSONDecodeError):
            result = set()
        _CLIENT_GROUP_IDS = result
    return set(_CLIENT_GROUP_IDS)


def _detail_template_pool_id(pool):
    """Map a rotating pool to the matching official resource-family roster."""
    cost = pool.get("cost") or []
    item_id = int(cost[0]) if cost else 0
    if item_id == 37:
        return 40001
    if item_id == 22:
        return 30
    return 2


def _format_probability(value):
    value = round(float(value), 4)
    if value.is_integer():
        return "%d%%" % int(value)
    return ("%.4f" % value).rstrip("0").rstrip(".") + "%"


def _quality_probability_content(gacha, pool):
    """Encode the quality rows consumed by LotteryDetail_HeroListItem.

    This payload is not a hero roster.  Its first column is the quality key
    used to look up ``m_ShowHeroList`` and its second column is display text.
    Supplying hero item IDs here leaves ``m_HeroDesData`` empty and crashes the
    client later in ``RefreshHeroListItem``.
    """
    tiers = gacha.pool_probabilities(pool).get("tiers") or {}
    rows = []
    for quality in sorted((int(x) for x in tiers), reverse=True):
        rows.append("%d,%s" % (quality, _format_probability(tiers[str(quality)])))
    return ";".join(rows)


def _up_description(gacha, pool):
    import global54_summon
    scoped = global54_summon.description(gacha, pool)
    if scoped is not None:
        return scoped
    share = int(round(float(pool.get("activity_up_share", 0.5)) * 100))
    names = "、".join(_hero_names(gacha, gacha.fixed_activity_up_ids(pool)))
    if gacha.choose_hero_ids(pool):
        return ("固定UP：%s。另可选择一名自选UP；固定UP与当前自选UP共同占五星传说英雄约%d%%，"
                "不同UP英雄均分该份额，重复选择固定UP不会叠加。" % (names or "无", share))
    if names:
        candidates = gacha._tier_candidates(pool, 5)
        total = sum(weight for _, weight in candidates)
        up_set = set(gacha.effective_up_ids(pool))
        actual = sum(weight for hero, weight in candidates if int(hero[1]) in up_set)
        percent = _format_probability(100.0 * actual / total) if total else "0%"
        return "当期UP：%s。获得五星传说英雄时，上述英雄合计占%s，名单内英雄均分该份额。" % (names, percent)
    return ""


def _pool_detail(gacha, pool):
    """生成概率页的简短说明；完整保底规则只放在保底页。"""
    import global54_summon
    scoped = global54_summon.description(gacha, pool)
    if scoped is not None:
        return scoped
    ups = gacha.effective_up_ids(pool)
    choose = gacha.choose_hero_ids(pool)
    if choose or ups:
        return ("本池各品质基础出现概率固定，UP仅调整五星传说英雄内部的分配。"
                + str(pool.get("activity_detail") or ""))
    return ""


def _guarantee_detail(gacha, pool):
    """保底模块完整文本；与服务端实际使用的共享计数和重置规则一致。"""
    pid = int(pool["id"])
    soft = int(_soft_id_for(pid))
    parts = []
    limited = gacha.limited_guarantee_spec(pid)
    if limited:
        parts.append("本期专属保证：召唤%d次内必得限定五星英雄%s；提前获得后该保证完成。"
                     % (int(limited["count"]), str(limited.get("name") or limited["hero_id"])))
    if soft == 201:
        parts.append("远古召唤拥有两条独立保底：150抽内必得普通五星传说英雄，获得任意五星后仅重置该进度；"
                     "200抽内必得传说领主英雄或不可名者，获得领主五星或不可名者后仅重置该进度。"
                     "所有使用远古水晶的普通池、限定池和自选池共享这两条进度，切换卡池不会重置。")
    elif soft == 101:
        parts.append("神圣召唤：20抽内必得五星传说英雄；所有使用神圣召唤水晶的活动池共享保底进度。")
    else:
        parts.append("英灵召唤：200抽内必得五星传说英雄；所有使用英灵召唤水晶的活动池共享保底进度。")
    return "".join(parts)


def _choose_hero_resource(pool, choose_ids):
    """Encode the hero-to-prefab mapping expected by ActivityData_LotteryPool.lua."""
    raw = str(pool.get("choose_hero_resource") or "")
    if not raw or not choose_ids:
        return ""
    # A pre-encoded mapping from a future event config is preserved verbatim.
    if "," in raw:
        return raw
    resource_ids = list(choose_ids)
    if int(pool.get("id") or 0) == 29882:
        import gacha
        # A grandfathered, locked hero still needs art, but is not selectable.
        chosen = gacha.chosen_up_base_id(pool)
        if chosen and chosen not in resource_ids:
            resource_ids.append(chosen)
    return ";".join("%d,%s" % (int(hero_id), raw) for hero_id in resource_ids)


def activity_records(pool_ids=None, now=None):
    """构造 CmdActivityData 列表（活动 54 = 卡池）。"""
    import gacha
    now = int(now or time.time())
    rotation_specs = gacha.active_rotation_pool_specs(now)
    out = []
    for pid in (pool_ids or _pool_ids()):
        pool = gacha.pool(pid)
        if pool is None or not pool["heroes"]:
            continue
        event_status = gacha.pool_activity_status(pid, now)
        if event_status.get("configured") and not event_status.get("available"):
            continue
        is_event = bool(event_status.get("configured"))
        begin = int(event_status.get("begin") or (now - 86400))
        end = int(event_status.get("end") or (now + 86400 * 3650))
        pool = dict(pool)
        rotation_spec = rotation_specs.get(int(pid)) or {}
        event_spec = gacha.pool_event(pid, now) or {}
        choose_ids = gacha.choose_hero_ids(pool)
        up_ids = gacha.effective_up_ids(pool)
        display_up_ids = gacha.display_up_ids(pool)
        guarantee = _guarantee_detail(gacha, pool)
        limited_guarantee = gacha.limited_guarantee_snapshot(pid)
        # Keep the dedicated guarantee widget configured after it has fired.
        # The runtime counter is reset to zero by gacha.lottery_init_map(), so
        # hiding the widget here loses the useful 0/250 completion state and
        # makes the client look as if this pool never had a guarantee.
        show_limited_guarantee = int(bool(limited_guarantee))
        guarantee_count = (int(limited_guarantee["maximum"])
                           if limited_guarantee else 0)
        is_beginner_sacred = int(pid) == gacha.BEGINNER_SACRED_POOL_ID
        if is_beginner_sacred:
            show_limited_guarantee = 1
            guarantee_count = 1
        # Type 3 describes quality groups. LimitedHeroPool separately supplies
        # the native LotteryGroup IDs used to build the actual hero list.
        all_heroes_content = _quality_probability_content(gacha, pool)
        all_heroes_groups = _limited_hero_group_content(pool)
        up_heroes_content = _up_description(gacha, pool) if up_ids else ""
        module_cfg = {}
        module_index = 1
        probability_detail = _pool_detail(gacha, pool)
        if probability_detail:
            module_cfg[module_index] = {"iType": 1, "sTitle": "召唤规则",
                                        "sContent": probability_detail}
            module_index += 1
        if up_heroes_content:
            module_cfg[module_index] = {"iType": 2, "sTitle": "概率提升",
                                        "sContent": up_heroes_content}
            module_index += 1
        module_cfg[module_index] = {"iType": 3, "sTitle": "可获得英雄",
                                    "sContent": all_heroes_content}
        # Native layout ignores unknown module types. The presentation adapter
        # uses this versioned, nonvisual module instead of stale Group tables.
        module_cfg[module_index + 1] = {
            "iType": 99, "sTitle": "wor-roster-v1",
            "sContent": ",".join(str(int(hero[1])) for hero in pool["heroes"]),
        }
        import shape_currency
        token_family = shape_currency.family(pool)
        if token_family:
            item_id, threshold = shape_currency.RULES[token_family]
            token_name = '\u8f89\u5149\u4e4b\u8bc1' if item_id == 251 else '\u8fdc\u53e4\u4e4b\u8bc1'
            summon_name = {13: '\u82f1\u7075', 101: '\u795e\u5723', 201: '\u8fdc\u53e4'}[token_family]
            module_cfg[module_index + 2] = {
                'iType': 1, 'sTitle': token_name + '\u83b7\u53d6\u89c4\u5219',
                'sContent': ('%s\u53ec\u5524\u6bcf\u7d2f\u8ba1%d\u6b21\u989d\u5916\u83b7\u5f97%s\u00d71\uff1b'
                             '\u6240\u6709\u540c\u7c7b\u53ec\u5524\u5361\u6c60\u5171\u4eab\u7d2f\u8ba1\u6b21\u6570\u3002')
                            % (summon_name, threshold, token_name),
            }
        optional_weight = 0
        if up_ids:
            candidates = gacha._tier_candidates(pool, 5)
            optional_weight = max([int(w) for h, w in candidates
                                   if int(h[1]) in set(up_ids)] or [0])
        common = blob("ActCommonCfgLotteryPool", {
            "iPoolId": int(pid),
            "isShow": 1,
            "iLimitNum": 1 if is_beginner_sacred and not event_status.get('preview') else 0,
            "iDecideType": 1 if choose_ids else 0,
            # 这两个字段必须成对出现；Show=1 且上限=0 会让客户端显示负数/0。
            "isShowFiveStar": show_limited_guarantee,
            "iGruaranteeCount": guarantee_count,
            "iOptionalUpWeight": int(optional_weight),
            "bIsComebackAct": 0,
            "uiSpecialPoolUpType": 0,
            # 1.6.39 discards client.FactionHeroShow while parsing activity 54.
            # Always send the cover roster through the common field instead.
            "vFactionHeroShow": proto2.force0([int(x) for x in display_up_ids]),
            # Form_ChooseHero passes these values straight to CData_Unit, whose
            # keys are base hero IDs (for example 2004), not item IDs (20004).
            "vLimitChooseHeroList": [int(x) for x in choose_ids],
            "sChooseHeroResource": _choose_hero_resource(pool, choose_ids),
            "uiCampLordChoose": 0,
            "bCollaboration": int(bool(pool.get("activity_collaboration"))),
        })
        client = blob("ActClientCfgLotteryPool", {
            # This field is a fixed-height summary above the probability
            # modules.  Multi-line text overlaps the next module in 1.6.39.
            # Full text belongs to mGruaranteeModuleCfg below.
            "sGruaranteeDetail": "",
            "iSoftId": int(_soft_id_for(pid)),
            "mModuleCfg": module_cfg,
            "LotteryBG": pool.get("bg") or "",
            "FactionHeroShow": [int(x) for x in display_up_ids],
            "LimitedQualityPool": pool.get("limited_quality_pool") or "",
            "LimitedHeroPool": all_heroes_groups,
            "LimitedSpecialPool": int(pool.get("limited_special") or 0),
            "HeroTag": [],
            "iShowLord": 0,
            "mGruaranteeModuleCfg": {
                1: {"sTitle": "保底规则", "sContent": guarantee},
            },
            "sCollaborationCDN": "",
        })
        out.append({
            "iActivityId": int(pid),
            "iActivityType": ACT_TYPE_LOTTERY_POOL,
            "sTitle": (event_spec.get("sTitle") or rotation_spec.get("sTitle")
                       or pool.get("sTitle")
                       or pool.get("name") or ("卡池 %d" % pid)),
            "sBriefDesc": "召唤",
            "sIcon": "",
            "iBeginTime": begin,
            "iEndTime": end,
            "iShowTimeBegin": begin,
            "iShowTimeEnd": end,
            "iMinLevel": 1,
            "iMaxLevel": 999,
            "bShowInList": 1,
            "bIsTop": 1,
            "iActivityPriority": 100,
            "iActivityCategory": 1,
            "bShowReddot": 0,
            "bShowTimer": 1 if is_event and not event_status.get('preview') else 0,
            "iEntry": 0,
            "sCommParamLua": common,
            "sCommParamSdp": common,
            "sClientParamLua": client,
            "sClientParamSdp": client,
        })
    return out


def status_records(pool_ids=None):
    """构造 CmdActivityStatus 列表（卡池状态：那个百分比就在这）。"""
    out = []
    for pid in (pool_ids or _pool_ids()):
        st = blob("CmdActLotteryPool_Status",
                  {"uiPoolRedfractionWeight": _five_star_weight(pid)})
        out.append({"iActivityId": int(pid), "iActivityType": ACT_TYPE_LOTTERY_POOL,
                    "sStatusDataSdp": st})
    return out


def sc_get_list(pool_ids=None, extra=None, extra_status=None):
    """50002 Cmd_Act_GetList_SC。

    extra：额外活动记录（阶段485b：商店活动 type=44）。
      为什么从这里加而不是各自造 50002：
        客户端把 vActivity 当**整表**处理，两个模块各发一份会互相覆盖
        （最后一次覆盖前一次，表现为「卡池没了」或「商店没了」）。
        所以只留一个出口，调用方把额外记录拼进来。
    """
    register()
    recs = activity_records(pool_ids)
    if extra:
        # [阶段485b] 额外活动**排在前面**：客户端处理 vActivity 时按顺序建数据对象，
        #   前一条处理异常会让后面的被跳过（实机排障时的怀疑点之一）。
        #   商店活动排第一，能排除「被卡池活动带崩」这种可能。
        recs = [r for r in extra if r] + list(recs)
    sts = status_records(pool_ids)
    # [阶段485b] 状态也要拼：客户端建「活动数据对象」时找不到对应 CmdActivityStatus
    #   会跳过整条活动（实机排障时怀疑并要验证的点）。商店活动靠这条带上 type=44。
    if extra_status:
        sts = list(sts) + [r for r in extra_status if r]
    return proto2.enc_wrap(OP_ACT_GETLIST_SC, {
        "vActivity": recs,
        "vStatusData": sts,
        "iPushVersion": 1,
        "bOnlyStatusData": 0,
    })


def sc_get_status(ids=None):
    """50004 Cmd_Act_GetStatusById_SC（客户端按活动 id 单独问状态时用）。"""
    register()
    want = [int(x) for x in (ids or [])] or list(_pool_ids())
    keep = [r for r in status_records() if int(r["iActivityId"]) in want]
    return proto2.enc_wrap(OP_ACT_STATUS_SC, {"vStatus": keep or status_records(want)})


def summary():
    """面板/日志用的一句话。"""
    ids = _pool_ids()
    return "活动卡池 %s（type=%d，softId=%s）" % (
        ids, ACT_TYPE_LOTTERY_POOL,
        [_soft_id_for(p) for p in ids])


# ---------------------------------------------------------------- 自检
def _selftest():
    import gacha
    from sdp import parse_struct, T_SBEG
    fails = []

    def ck(cond, label, extra=""):
        print("   [%s] %s %s" % ("OK" if cond else "!!", label, extra))
        if not cond:
            fails.append(label)

    print("① 定义表")
    d = defs()
    ck(len(d) == 5, "5 个结构", str(list(d.keys())))
    ck(len(d.get("ActCommonCfgLotteryPool") or []) == 23, "ActCommonCfgLotteryPool 23 字段",
       str(len(d.get("ActCommonCfgLotteryPool") or [])))
    ck(len(d.get("ActClientCfgLotteryPool") or []) == 12, "ActClientCfgLotteryPool 12 字段",
       str(len(d.get("ActClientCfgLotteryPool") or [])))
    ck(len(d.get("CmdActLotteryPool_Status") or []) == 1, "Status 1 字段")
    ck(register() >= 0, "注册进 proto2")

    print("② blob 编码（**带**外框，见 framed() / 阶段482 实测）")
    b = blob("ActCommonCfgLotteryPool", {"iPoolId": 2, "isShow": 1})
    # ★ 482 实机基线：客户端 `sdp.pack(D:new() + {iPoolId=2,isShow=1})`
    #   输出的就是这 6 个字节。把它钉成断言 —— 以后谁改 framed() 都会先红。
    ck(b == bytes.fromhex("7000020101800"[:0] + "700002010180"),
       "blob == 客户端 pack 的 70 00 02 01 01 80", b.hex(" "))
    ck(b[:1] == b"\x70" and b[-1:] == b"\x80", "带 SBeg(0)/SEnd(0) 外框", b.hex(" "))
    ck(b[1:3] == b"\x00\x02", "首字段 iPoolId=2", b.hex(" "))
    st = blob("CmdActLotteryPool_Status", {"uiPoolRedfractionWeight": 250})
    ck(st == bytes.fromhex("7000fa0180"), "status blob = 70 00 fa 01 80", st.hex(" "))
    fs, used = parse_struct(b)
    ck(used == len(b), "blob 回读自洽", "%dB" % len(b))

    print("③ 50002 应答")
    choose_ok, _choose_raw, choose_base = gacha.set_chosen_up(49067, 20233)
    ck(choose_ok and choose_base == 2233,
       "自检存档已选择远古自选英雄 2233")
    body = sc_get_list()
    fs, used = parse_struct(body)
    ck(used == len(body), "50002 回读自洽", "%dB" % len(body))
    top = fs[0].value if (fs and fs[0].typ == T_SBEG) else fs
    vals = {f.tag: f.value for f in top}
    ck(0 in vals, "有 vActivity(tag0)")
    recs = activity_records()
    ck(len(recs) > 0, "活动记录 %d 条" % len(recs),
       str([r["iActivityId"] for r in recs]))
    rec_ids = [int(r["iActivityId"]) for r in recs]
    active_blue = next((int(pid) for pid, spec in
                        gacha.active_rotation_pool_specs().items()
                        if str((spec or {}).get("rotation_group") or "") == "blue"), None)
    if (active_blue in rec_ids
            and gacha.BEGINNER_RECOMMENDED_POOL_ID in rec_ids):
        ck(rec_ids.index(gacha.BEGINNER_RECOMMENDED_POOL_ID)
           < rec_ids.index(active_blue),
           "新手推荐召唤占用蓝抽限定池原栏位，N1-9 教程固定点击可命中",
           str(rec_ids))
    ck(all(r["iActivityType"] == 54 for r in recs), "全部 type=54")
    ck(all(r["sCommParamLua"] for r in recs), "每个都有 comm blob")
    ck(all(r["sClientParamLua"] for r in recs), "每个都有 client blob")
    ck(all(r["sCommParamSdp"] for r in recs), "Sdp 变体也有")

    choose_pool = gacha.pool(49067)
    choose_ids = gacha.choose_hero_ids(choose_pool)
    choose_resource = _choose_hero_resource(choose_pool, choose_ids)
    choose_map = dict(x.split(",", 1) for x in choose_resource.split(";") if "," in x)
    ck(set(choose_map) == {str(x) for x in choose_ids},
       "远古自选池为每位候选英雄下发界面资源映射",
       "%d/%d" % (len(choose_map), len(choose_ids)))
    ck(bool(choose_map) and all(v == choose_pool["bg"] for v in choose_map.values()),
       "远古自选池的界面资源均非空")
    choose_record = next(r for r in recs if r["iActivityId"] == 49067)
    common_fields, _used = parse_struct(choose_record["sCommParamLua"])
    common_top = (common_fields[0].value
                  if common_fields and common_fields[0].typ == T_SBEG else common_fields)
    choose_field = next(f for f in common_top if f.tag == 17)
    choose_wire_ids = [int(f.value) for f in choose_field.value[1]]
    ck(choose_wire_ids == choose_ids,
       "远古自选名单使用 baseId，客户端可直接读取 CData_Unit",
       "范围 %d..%d" % (min(choose_wire_ids), max(choose_wire_ids)))

    init_choose = gacha.lottery_init_map().get(49067) or {}
    ck(init_choose.get("iChooseUpHero") == 20233,
       "登录初始化使用 itemId 回显远古自选英雄", str(init_choose))

    def decoded_values(raw):
        fields, _n = parse_struct(raw)
        fields = (fields[0].value
                  if fields and fields[0].typ == T_SBEG else fields)
        return {f.tag: f.value for f in fields}

    def decoded_modules(record):
        client_values = decoded_values(record["sClientParamLua"])
        map_value = client_values.get(2) or (0, [])
        items = map_value[1]
        modules = {}
        for idx in range(0, len(items) - 1, 2):
            key = int(items[idx].value)
            value_fields = items[idx + 1].value
            modules[key] = {f.tag: f.value for f in value_fields}
        return modules

    fei_record = next(r for r in recs if r["iActivityId"] == 20048)
    fei_common = decoded_values(fei_record["sCommParamLua"])
    ck(fei_common.get(11) == 1 and fei_common.get(12) == 250,
       "绯尔沙页面下发专属保证 250，绝不再出现显示开启但上限为 0",
       "show=%s max=%s" % (fei_common.get(11), fei_common.get(12)))
    fei_guarantee = gacha.limited_guarantee_snapshot(20048)
    fei_saved_state = dict(fei_guarantee["_state"])
    try:
        fei_guarantee["_state"].update({"count": 0, "claimed": True})
        fei_claimed_record = activity_records([20048])[0]
        fei_claimed_common = decoded_values(fei_claimed_record["sCommParamLua"])
        fei_claimed_init = gacha.lottery_init_map().get(20048) or {}
        fei_claimed_progress = gacha._must_five_one(20048)
        ck(fei_claimed_common.get(11) == 1
           and fei_claimed_common.get(12) == 250
           and fei_claimed_progress.get("iID") == 1
           and fei_claimed_progress.get("iNum") == 250,
           "抽到绯尔沙后专属进度归零为 0/250，有效标识保持组件显示",
           "show=%s max=%s poolNum=%s progress=%s" %
           (fei_claimed_common.get(11), fei_claimed_common.get(12),
            fei_claimed_init.get("iLotteryNum"), fei_claimed_progress))
    finally:
        fei_guarantee["_state"].clear()
        fei_guarantee["_state"].update(fei_saved_state)

    all_module_types = {}
    all_have_roster = True
    all_module_keys_contiguous = True
    for record in recs:
        modules = decoded_modules(record)
        types = {int(v.get(0) or 0) for v in modules.values()}
        all_module_types[int(record["iActivityId"])] = sorted(types)
        roster = next((v.get(2) for v in modules.values() if int(v.get(0) or 0) == 3), "")
        all_have_roster = all_have_roster and bool(roster)
        all_module_keys_contiguous = (all_module_keys_contiguous
                                      and sorted(modules) == list(range(1, len(modules) + 1)))
    ck(all_have_roster, "所有展示池都下发非空的可获得英雄模块(type=3)",
       str(all_module_types))
    ck(all_module_keys_contiguous, "详情模块编号连续，客户端不会留下空布局位")
    ck(all(1 in all_module_types[pool_id] for pool_id in (49067, 20048)),
       "有限定/自选说明的概率页使用可自动排版的规则模块(type=1)")

    choose_modules = decoded_modules(choose_record)
    choose_up = next((v.get(2) for v in choose_modules.values()
                      if int(v.get(0) or 0) == 2), "")
    def text_value(value):
        if isinstance(value, bytes):
            return value.decode("utf-8", "replace")
        return str(value or "")
    choose_up = text_value(choose_up)
    ck("20021" not in choose_up and "20362" not in choose_up and "%" in choose_up,
       "远古 UP 模块只下发概率说明，不再把英雄 ID 当正文显示", str(choose_up))
    choose_client = decoded_values(choose_record["sClientParamLua"])
    ck(not text_value(choose_client.get(0)),
       "固定高度的顶部说明保持为空，长规则不会再压住下一个标题")
    guarantee_map = choose_client.get(10) or (0, [])
    guarantee_items = guarantee_map[1]
    guarantee_modules = {}
    for idx in range(0, len(guarantee_items) - 1, 2):
        key = int(guarantee_items[idx].value)
        value_fields = guarantee_items[idx + 1].value
        guarantee_modules[key] = {f.tag: f.value for f in value_fields}
    choose_guarantee = text_value(next(iter(guarantee_modules.values())).get(1))
    ck(all(x in choose_guarantee for x in ("150", "200", "独立", "共享")),
       "保底页文本包含双保底、独立计数和跨池共享说明")

    choose_roster = next((text_value(v.get(2)) for v in choose_modules.values()
                          if int(v.get(0) or 0) == 3), "")
    choose_roster_rows = [x.split(",") for x in choose_roster.split(";") if x]
    item_ids = set(int(x) for x in gacha.gamedata_items_cache())
    choose_qualities = {int(h[2]) for h in choose_pool.get("heroes") or []}
    roster_rows_valid = bool(choose_roster_rows)
    for row in choose_roster_rows:
        try:
            roster_rows_valid = (roster_rows_valid and len(row) == 2
                                 and int(row[0]) in choose_qualities
                                 and row[1].endswith("%")
                                 and float(row[1][:-1]) >= 0)
        except (TypeError, ValueError):
            roster_rows_valid = False
    ck(roster_rows_valid,
       "远古可获得英雄使用客户端要求的 品质,概率 格式",
       "rows=%d" % len(choose_roster_rows))
    ck({int(row[0]) for row in choose_roster_rows} == choose_qualities,
       "远古详情的每个英雄品质都有对应说明行，m_HeroDesData 不会为空")

    official_ancient_groups = _official_detail_row(40001)["groups"]
    choose_group_content = text_value(choose_client.get(6))
    choose_group_rows = [x.split(",") for x in choose_group_content.split(";") if x]
    choose_group_rows_valid = bool(choose_group_rows)
    choose_group_hero_ids = []
    choose_group_ids = []
    for row in choose_group_rows:
        try:
            hero_id = int(row[0])
            group_id = int(row[1])
            choose_group_rows_valid = (choose_group_rows_valid and len(row) >= 2
                                       and (hero_id == 0
                                            or hero_id + gacha.HERO_ITEM_OFFSET in item_ids))
            choose_group_hero_ids.append(hero_id)
            choose_group_ids.append(group_id)
        except (IndexError, TypeError, ValueError):
            choose_group_rows_valid = False
    known_group_ids = _client_group_ids()
    ck(choose_group_rows_valid
       and choose_group_hero_ids[:1] == [2362]
       and all(hero_id == 0 for hero_id in choose_group_hero_ids[1:])
       and choose_group_ids == official_ancient_groups
       and all(group_id in known_group_ids for group_id in choose_group_ids),
       "远古池通过 LimitedHeroPool 下发合法 heroId,LotteryGroup 双列数据",
       str(choose_group_rows))

    print("④ 每个 blob 都能被「客户端定义」回读")
    for r in recs[:2]:
        for nm, key in (("ActCommonCfgLotteryPool", "sCommParamLua"),
                        ("ActClientCfgLotteryPool", "sClientParamLua")):
            raw = r[key]
            fs, used = parse_struct(raw)
            ck(used == len(raw), "%s/%s 自洽" % (r["iActivityId"], nm),
               "%dB" % len(raw))
    for s in status_records()[:2]:
        raw = s["sStatusDataSdp"]
        fs, used = parse_struct(raw)
        ck(used == len(raw), "status/%d 自洽" % s["iActivityId"], "%dB" % len(raw))

    print()
    if fails:
        print("FAILED %d: %s" % (len(fails), fails))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(_selftest())
