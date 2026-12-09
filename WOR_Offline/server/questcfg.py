# -*- coding: utf-8 -*-
"""任务系统配置层（阶段479）—— 任务是**配置驱动**的，这一层把配置变成结构。

=================================================================
【这批数据是怎么来的 —— 以及为什么它才是真值】
=================================================================
`questcfg.json` 是客户端运行时的 CData_Quest / CData_QuestComplete /
CData_QuestTab ... 全列导出（`_tools/lua_cfg479.lua` + `lua_cfg479b.lua`
-> `run469.py` -> `parse479.py`）。实测规模：

    Quest            3325 行 × 21 列   （任务本体）
    QuestComplete     630 行 ×  7 列   （任务条件定义）
    QuestTab            4 行 ×  6 列   （任务面板页签）
    MultiDayQuest      28 行×  5 列    （多日任务）
    AdvanceDestinyTask 168 行          （命运之路）
    DestinyTask        18 行
    HeroBranchRreward   6 行
    Profession          9 行（职业名）  ChapterType 69 行（章节类型名）
    HeroFaction 15 行   HeroQuality 5 行   ItemQuality 14 行

=================================================================
【两个字符串语法的定案（都是从 3325 行里反推并被实测印证）】
=================================================================
① `m_QuestComplete` —— 这条任务要做什么：

        "15701/[3001,3002,3003]/3;17,2"        （实测原样，见 Quest 10019）
         └─┬──┘ └──────┬───────┘ └┬┘  └─┬─┘
        condId   params[0]=数组  params[1]  第二条条件
        用 `;` 分多条（**全部满足**才算完成），每条用 `/` 分「condId + 参数」，
        参数要么是整数、要么是 `[a,b,c]` 数组 —— 这一点与 QuestComplete 的
        `m_QuestDescribe`（"在X副本（副本类型ID可多选）中获得Y件装备"）逐字对应：
        描述里的 X/Y/Z 就是参数按序。
        实测分段数分布：1 段 15 条、2 段 1671 条、3 段 1194 条、最多 8 段。

② `m_QuestRewards` —— 完成后给什么：

        "1,5000;"  /  "100101,2,1;"
         └┬┘└─┬┘     └──┬──┘└┬┘└┬┘
        itemId num     itemId num param
        用 `;` 分段、`@` 无、每段 2 或 3 个字段（实测：2 字段 4050 段、3 字段 120 段）。
        三个字段与协议里的 **CmdIDNum{iID, iNum, iParam}** 一一对应 ——
        所以第 3 个值直接当 `iParam` 下发，不需要额外翻译。
        物品 id 用 cfg469.item() 能查到真名（1=金币 4=钻石 17=自动战斗次数 3001=体力药水样剂）。

=================================================================
【COND_SPEC：condId 的语义表 —— 本模块最需要人工判断的地方】
=================================================================
每个 condId 要知道三件事：**看什么（kind/key）**、**目标值取第几个参数**、
**事件要不要过滤**。这是从 630 条 `m_QuestDescribe` 文本 + 实际参数样例逐条对齐出来的，
不是猜的；对齐不了的一律标 `UNSUPPORTED`（诚实：那条任务在私服里不会自动完成）。

  kind 只有三种：
    's'  state    —— 直接读玩家当前状态（等级/星数/关卡是否已通），不需要事件累积
    'c'  counter  —— 需要在**统计周期内**累积事件（消耗体力、强化装备…）
    'u'  unsupported —— 私服没有对应玩法（公会战/爬塔/竞技场排名…）

  tuple = (kind, key, target_idx, filter_idx or None)
    target_idx  取 params[target_idx] 作为目标值（None 表示固定 1）
    filter_idx  取 params[filter_idx] 作为过滤条件（事件必须命中它）

自检：python questcfg.py
"""
import io
import json
import os
import re
import sys

sys.stdout.reconfigure(encoding="utf-8")

CFG = os.environ.get("WOR_QUESTCFG",
                     os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                  "questcfg.json"))

_doc = {"tables": {}}
_built = {}
# 解析结果的记忆表（定义必须在 `_load()` 之前 —— `_load` 里会清它们；
# 首版把定义写在文件中部，结果模块导入时 `_load()` 就先炸了 SyntaxError 之外的 NameError）。
_CONDS_CACHE = {}
_REWARDS_CACHE = {}


def _load(path=None):
    global _doc
    try:
        _doc = json.load(io.open(path or CFG, encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        print("[questcfg] 载入 %s 失败: %s（先跑 _tools/parse479.py）" % (path or CFG, e),
              file=sys.stderr)
        _doc = {"tables": {}}
    _built.clear()
    _CONDS_CACHE.clear()
    _REWARDS_CACHE.clear()
    return _doc


_load()


def _rows(name):
    t = _doc["tables"].get(name)
    if not t:
        return []
    return [dict(zip(t["hdr"], r)) for r in t["rows"]]


def _index(name, key):
    out = {}
    for r in _rows(name):
        out[int(r[key])] = r
    return out


# ---------------------------------------------------------------- 表
def _t_quests():
    return _index("Quest", "m_ID")


def _t_complete():
    return _index("QuestComplete", "m_CompleteId")


def _t_tabs():
    return sorted(_rows("QuestTab"), key=lambda r: int(r.get("m_Sort") or 0))


def _t_profession():
    return {int(r["m_ProfessionID"]): r for r in _rows("Profession")}


def _t_chaptertype():
    return {int(r["m_ChapterTypeId"]): r for r in _rows("ChapterType")}


def _t_itemquality():
    return {int(r["m_QualityId"]): r for r in _rows("ItemQuality")}


def _cached(k, fn):
    if k not in _built:
        _built[k] = fn()
    return _built[k]


QUESTS = lambda: _cached("quests", _t_quests)
COMPLETE = lambda: _cached("complete", _t_complete)
TABS = lambda: _cached("tabs", _t_tabs)
PROFESSION = lambda: _cached("profession", _t_profession)
CHAPTERTYPE = lambda: _cached("chaptertype", _t_chaptertype)
ITEMQUALITY = lambda: _cached("itemquality", _t_itemquality)


# ---------------------------------------------------------------- ① 条件语法
def parse_cond_text(s):
    """`"15701/[3001,3002]/3;17,2"` -> [ (15701, [[3001,3002], 3]), (17, [2]) ]

    空段、非法段一律跳过（配置里有脏数据，不能让一条坏配置毁掉整张列表）。
    """
    out = []
    for seg in (s or "").split(";"):
        seg = seg.strip()
        if not seg:
            continue
        parts = seg.split("/")
        head = parts[0].strip()
        if not head.lstrip("-").isdigit():
            continue
        params = []
        bad = False
        for p in parts[1:]:
            p = p.strip()
            if p.startswith("[") and p.endswith("]"):
                inner = [x.strip() for x in p[1:-1].split(",") if x.strip()]
                vals = []
                for x in inner:
                    if x.lstrip("-").isdigit():
                        vals.append(int(x))
                    else:
                        bad = True
                        break
                if bad:
                    break
                params.append(vals)
            elif p.lstrip("-").isdigit():
                params.append(int(p))
            elif p == "":
                continue
            else:
                bad = True
                break
        if bad:
            continue
        out.append((int(head), params))
    return out


def parse_reward_text(s):
    """`"1,5000;100101,2,1;"` -> [(1, 5000, 0), (100101, 2, 1)]"""
    out = []
    for seg in (s or "").split(";"):
        seg = seg.strip()
        if not seg:
            continue
        f = [x.strip() for x in seg.split(",")]
        if not f or not f[0].lstrip("-").isdigit():
            continue
        iid = int(f[0])
        num = int(f[1]) if len(f) > 1 and f[1].lstrip("-").isdigit() else 1
        param = int(f[2]) if len(f) > 2 and f[2].lstrip("-").isdigit() else 0
        out.append((iid, num, param))
    return out


# ---------------------------------------------------------------- ② 语义表
# 键说明（key 同时是引擎侧的事件名 / 状态名）：
#   事件（counter 用）：stage_clear / stage_clear_id / stage_clear_chaptertype
#                       kill / energy_spend / coin_spend / diamond_spend
#                       hero_levelup / hero_star / hero_advance / skill_up
#                       equip_intensify / equip_intensify_to / equip_get_dungeon
#                       equip_sell / hero_sell / lottery / shop_buy / item_get
#                       item_get_chapter / quest_claim / hero_get / manual
#   状态（state 用）  ：level / hero_distinct / stage_pass / total_stars
#                       login_days / quest_done / signin_days / platform_win
#                       hero_at_level / destiny_progress / rank_tier
_C = "c"
_S = "s"
_U = "u"

_RAW_SPEC = {
    # ---------------- 玩家基础状态 ----------------
    101: (_S, "level", 0),                 # 玩家等级达到X级
    102: (_S, "hero_distinct", 0),         # 获得不同的英雄X个
    103: (_S, "stage_pass", None, 0),       # 曾经通关过X关卡（目标恒为 1，关卡号在 params[0]）
    104: (_S, "total_stars", 0),           # 获得X颗星星
    106: (_S, "login_days", 0),            # 累计登陆
    100: (_S, "quest_done:1", 0),          # 完成每日任务
    10505: (_S, "quest_done:5", 0),        # 完成每周任务
    17101: (_S, "quest_done:7", 0),        # 完成X个每月任务
    30500: (_S, "platform_win", None),     # 用windows端登陆游戏（PC 上恒真）
    12600: (_S, "destiny_progress", 0),    # 命运之路任务进度达到X
    19500: (_S, "rank_tier", 0),           # 达成X段位
    11200: (_S, "hero_at_level_quality", 0),   # 拥有X个[Y]品质角色到Z级（参数感知：X / [Y] / Z）
    19200: (_S, "hero_at_level_prof", 0),      # 拥有X名[Y]职业角色到达Z级（参数感知）
    18600: (_S, "hero_at_level_id", 1, 0),     # 拥有指定X角色升级到Y级
    24700: (_S, "artifact_count", 0),          # 拥有[X]件[Y品质][Z级][A职业]的神器（参数感知）
    # ---------------- 关卡 ----------------
    10100: (_C, "stage_clear", 0),
    10101: (_C, "stage_clear", 0),
    10104: (_C, "stage_clear", 0),
    10105: (_C, "stage_clear", 0),
    13500: (_C, "stage_clear_id", 1, 0),       # 完成X（关卡编号）关卡Y次
    13504: (_C, "stage_clear_id", 1, 0),
    19904: (_C, "stage_clear_id", 1, 0),       # 关卡[x1..x4]之一通关y次
    21500: (_C, "stage_clear_id", None, 0),    # 通关[X1,X2,X3]关卡
    12000: (_C, "stage_clear_chaptertype", 1, 0),
    12001: (_C, "stage_clear_chaptertype", 1, 0),
    12002: (_C, "stage_clear_chaptertype", 1, 0),
    12004: (_C, "stage_clear_chaptertype", 1, 0),
    12005: (_C, "stage_clear_chaptertype", 1, 0),
    16800: (_C, "stage_clear_dungeon", 1, 0),  # 通关X副本某难度Y次
    16802: (_C, "stage_clear_dungeon", 1, 0),
    21200: (_C, "stage_clear", 0),             # 自动战斗通关（私服恒为自动）
    23700: (_C, "stage_star_all", 0, 0),       # 通关[y1,y2,y3]关卡以x星评价（目标=列出的关数）
    23800: (_C, "stage_star", 1, 0),           # 通关[y1或y2或y3]其中的A个以x星评价
    24300: (_C, "stage_star_chaptertype", 1, 0),
    28200: (_U, None, None),
    22000: (_U, None, None),                   # 需计时，私服不测
    # ---------------- 战斗产出 ----------------
    10200: (_C, "kill", 0),
    10204: (_C, "kill", 0),
    10205: (_C, "kill", 0),
    10300: (_C, "energy_spend", 0),
    10301: (_C, "energy_spend", 0),
    10304: (_C, "energy_spend", 0),
    10305: (_C, "energy_spend", 0),
    10306: (_C, "energy_spend", 0),
    10500: (_C, "use_exp_book", 0),
    12900: (_C, "use_item", 0, 1),
    1290001: (_C, "use_item", 0, 1),
    28300: (_C, "item_get", 1, 0),             # 获得[Y类型]道具 x 次
    15300: (_C, "item_get_chapter", 2, 0),     # 从 Z 章节（多选）获得道具[X…] 共 Y 个
    # ---------------- 货币 ----------------
    13100: (_C, "coin_spend", 0),
    13101: (_C, "coin_spend", 0),
    13104: (_C, "coin_spend", 0),
    13201: (_C, "diamond_spend", 0),
    25301: (_C, "coin_gain", 0),
    25401: (_C, "exp_gain", 0),
    # ---------------- 英雄成长 ----------------
    11100: (_C, "hero_levelup", 0),
    18000: (_C, "hero_levelup", 0),
    18001: (_C, "hero_levelup", 0),
    18002: (_C, "hero_levelup", 0),
    18004: (_C, "hero_levelup", 0),
    13400: (_C, "hero_get_id", None, 0),
    13900: (_C, "hero_star", 0, 1),
    13901: (_C, "hero_star", 0, 1),
    13904: (_C, "hero_star", 0, 1),
    14100: (_C, "hero_advance", 0),
    14200: (_C, "hero_advance", 0),            # X名Y[职业]英雄进阶到Z级
    17000: (_C, "hero_advance", 0),
    17600: (_C, "hero_advance", 0),
    18700: (_U, None, None),                   # 「进阶到Y级」不是 iLevel，服务端没有进阶等级
    10801: (_C, "skill_up", 0),
    10804: (_C, "skill_up", 0),
    14300: (_C, "skill_up", 0),
    22700: (_C, "skill_up", 0),
    17800: (_C, "hero_get_quality", 1, 0),
    17801: (_C, "hero_get_quality", 1, 0),
    17802: (_C, "hero_get_quality", 1, 0),
    19300: (_C, "hero_sell", 1, 0),
    # ---------------- 装备 ----------------
    14700: (_C, "equip_intensify", 0),
    14701: (_C, "equip_intensify", 0),
    14702: (_C, "equip_intensify", 0),
    14800: (_C, "equip_intensify_to", 0, 1),
    14802: (_C, "equip_intensify_to", 0, 1),
    19000: (_C, "equip_intensify_lvl", 0),
    19001: (_C, "equip_intensify_lvl", 0),
    19002: (_C, "equip_intensify_lvl", 0),
    19004: (_C, "equip_intensify_lvl", 0),
    22400: (_C, "equip_intensify_to", 0, 3),
    19400: (_C, "equip_sell", 0),
    15700: (_C, "equip_get_dungeon", 1, 0),
    15701: (_C, "equip_get_dungeon", 1, 0),
    15702: (_C, "equip_get_dungeon", 1, 0),
    21600: (_C, "equip_get_dungeon", 1, 0),
    22300: (_C, "equip_auto_equip", 0),
    31600: (_C, "equip_intensify_to", None, 0),
    # ---------------- 召唤 / 商店 / 其它 ----------------
    12800: (_C, "lottery", 0, 1),
    12801: (_C, "lottery", 0, 1),
    12802: (_C, "lottery", 0, 1),
    12804: (_C, "lottery", 0, 1),
    12805: (_C, "lottery", 0, 1),
    17201: (_C, "lottery", 1, 0),
    10600: (_C, "shop_buy", 0),
    17400: (_C, "shop_buy", 0),
    17401: (_C, "shop_buy", 0),
    17402: (_C, "shop_buy", 0),
    22100: (_C, "shop_buy", 1, 0),             # 在商店类型[Z]中购买[X]次物品（Z 在前）
    47000: (_C, "shop_buy", 0),
    15400: (_C, "quest_claim", 0, 1),
    # Basic arena PVPRankResult: 1=win, 2=loss, 3=draw, not ladder position.
    19600: (_C, "arena_result", 1, 0),
    19601: (_C, "arena_result", 1, 0),
    19602: (_C, "arena_result", 1, 0),
    19603: (_C, "arena_result", 1, 0),
    19604: (_C, "arena_result", 1, 0),
    # ---------------- 手动触发（"关注""绑定""改名"这类点一下就算的） ----------------
    11300: (_C, "manual", 0),      # 使用X次改名功能
    26200: (_C, "manual", 0),      # 修改x次个人签名
    26300: (_C, "manual", 0),      # 进行账号绑定
    29000: (_C, "manual", 0),      # 赠送友情点
    29100: (_C, "manual", 0),      # 收取友情点
    25603: (_C, "signin_days", 0),  # 累计签到X天
    25604: (_C, "signin_days", 0),
    16900: (_C, "manual", None),   # 关注FB
    26400: (_C, "manual", None),
    26500: (_C, "manual", None),
    26600: (_C, "manual", None),
    26700: (_C, "manual", None),
    30700: (_C, "manual", None),
    30800: (_C, "manual", None),
    36700: (_C, "manual", None),
    37500: (_C, "manual", None),
    30900: (_C, "manual", 0),      # 好友切磋
}

# These conditions need all parameters, not an unfiltered operation count.
_RAW_SPEC.update({
    18700: (_S, 'road_state', 1),
    14200: (_S, 'road_state', 0), 14300: (_S, 'road_state', 0),
    16200: (_S, 'road_state', 0), 17300: (_S, 'road_state', None),
    21300: (_S, 'road_state', 0), 21400: (_S, 'road_state', 0),
    21700: (_S, 'road_state', 0), 23900: (_S, 'road_state', 0),
    24000: (_S, 'road_state', 0),
    23700: (_S, 'road_state', 0), 23800: (_S, 'road_state', 1),
    24300: (_S, 'road_state', 1),
    23200: (_S, 'road_state', 1),
    15300: (_C, 'road_counter', 2), 16000: (_C, 'road_counter', 2),
    16800: (_C, 'road_counter', 1), 16802: (_C, 'road_counter', 1),
    17400: (_C, 'road_counter', 0), 21200: (_C, 'road_counter', 1),
    21600: (_C, 'road_counter', 1), 22100: (_C, 'road_counter', 1),
    22600: (_C, 'road_counter', 1), 22700: (_C, 'road_counter', 0),
    22900: (_C, 'road_counter', 0), 23000: (_C, 'road_counter', 1),
    23100: (_C, 'road_counter', 0), 24802: (_C, 'road_counter', 0),
    29300: (_C, 'road_counter', 0), 37600: (_C, 'road_counter', 0),
    22200: (_C, 'road_counter', 1), 24400: (_C, 'road_counter', 1),
    10900: (_C, 'road_counter', 3), 16100: (_C, 'road_counter', None),
    28200: (_C, 'road_counter', None), 31500: (_C, 'road_counter', None),
    22000: (_C, 'road_counter', None),
    12900: (_C, 'road_counter', 0), 1290001: (_C, 'road_counter', 0),
    41700: (_C, 'road_counter', 0), 28300: (_C, 'road_counter', 1),
    37800: (_C, 'road_counter', 0),
})

_RAW_SPEC.update({
    24500: (_S, 'achievement_state', 0), 24600: (_S, 'achievement_state', 0),
    27300: (_S, 'achievement_state', 0), 29800: (_S, 'achievement_state', 6),
    30100: (_S, 'achievement_state', 0), 26100: (_S, 'achievement_state', 0),
    24900: (_S, 'achievement_state', 0),
    40601: (_S, 'achievement_state', 1), 27400: (_S, 'achievement_state', 0),
    25200: (_S, 'achievement_state', 2), 29900: (_S, 'achievement_state', None),
    33900: (_S, 'achievement_state', 0), 33500: (_S, 'achievement_state', 0),
    24800: (_C, 'achievement_counter', 0), 34300: (_C, 'achievement_counter', 0),
    33600: (_C, 'achievement_counter', None),
    25300: (_C, 'coin_gain', 0), 25400: (_C, 'exp_gain', 0),
    25600: (_C, 'signin_days', 0), 27500: (_C, 'frame_change', 0),
    27800: (_C, 'energy_empty', 0),
    19903: (_C, 'stage_clear_id', 1, 0),
})
for _lottery_cid in (12800, 12801, 12802, 12804, 12805):
    _RAW_SPEC[_lottery_cid] = (_C, 'achievement_counter', 0)

# 其余一律 unsupported（诚实标注：私服没有对应玩法）
def spec(cid):
    """返回 (kind, key, target_idx, filter_idx)；未登记的 condId -> unsupported。"""
    t = _RAW_SPEC.get(int(cid))
    if t is None:
        return (_U, None, None, None)
    if len(t) == 3:
        return (t[0], t[1], t[2], None)
    return t


SUPPORTED = lambda: {k for k, v in _RAW_SPEC.items() if v[0] != _U}


# ---------------------------------------------------------------- ③ 对外查询
def tabs():
    """任务面板页签：[{type, name, refresh, sort, top, one_button}]"""
    out = []
    for r in TABS():
        out.append({
            "type": int(r["m_QuestType"]),
            "name": r["m_mTabName"],
            "refresh": int(r["m_QuestRefreshType"] or 0),
            "sort": int(r["m_Sort"] or 0),
            "top": list(r.get("m_TopQuest") or []),
            "one_button": int(r["m_OneButtonReward"] or 0),
        })
    return out


def tab_types():
    return [t["type"] for t in tabs()]


def refresh_of_type(t):
    for x in tabs():
        if x["type"] == int(t):
            return x["refresh"]
    return 0


# 主线任务的 QuestType：实测 6（第 1~8 章）与 9（第 9 章之后）
MAIN_TYPES = (6, 9)


def quest(qid):
    return QUESTS().get(int(qid))


# 少数条件的「目标值」不是某个参数，而是**参数里的列表长度**
# （例：23700「通关[y1,y2,y3]关卡以x星评价」= 把列出的关全打出来，目标 = 关数）
_LEN_TARGET_KEYS = {"stage_star_all"}


# 条件/奖励的解析结果**按 qid 记忆**：配置在进程内是不变的，而 10502 一次要问
# 1022 条任务、每条都要切一遍条件串 —— 不记忆的话这里就是面板打开慢的主因
# （实测 10502：260ms 量级 -> 30ms 量级）。定义在文件头，`_load()` 会清空它。
def conds(qid):
    """一条任务的全部条件：[{cid, params, desc, kind, key, target, filter}]（带记忆）"""
    key = int(qid)
    hit = _CONDS_CACHE.get(key)
    if hit is not None:
        return hit
    out = _conds_uncached(key)
    _CONDS_CACHE[key] = out
    return out


def _conds_uncached(qid):
    r = quest(qid)
    if not r:
        return []
    out = []
    for cid, params in parse_cond_text(r.get("m_QuestComplete")):
        kind, key, tidx, fidx = spec(cid)
        tv = params[tidx] if (tidx is not None and tidx < len(params)) else None
        if isinstance(tv, int):
            target = tv
        elif isinstance(tv, list) and key in _LEN_TARGET_KEYS:
            target = len(tv)
        else:
            target = 1
        filt = params[fidx] if (fidx is not None and fidx < len(params)) else None
        if cid == 23700:
            target = len(set(params[0]))
        d = COMPLETE().get(cid) or {}
        out.append({
            "cid": cid,
            "params": params,
            "desc": d.get("m_QuestDescribe") or "",
            "kind": kind,
            "key": key,
            "target": int(target),
            "filter": filt,
            "refresh": int(d.get("m_QuestRefreshType") or 0),
        })
    return out


def retired(qid):
    return int((quest(qid) or {}).get('m_EnableStage') or 0) == 99999999


def rewards(qid):
    """[(itemId, num, param)] —— 直接可做 CmdIDNum（带记忆）。"""
    key = int(qid)
    hit = _REWARDS_CACHE.get(key)
    if hit is not None:
        return hit
    r = quest(qid)
    out = parse_reward_text(r.get("m_QuestRewards")) if r else []
    _REWARDS_CACHE[key] = out
    return out


def raw_rewards(qid):
    r = quest(qid)
    return (r or {}).get("m_QuestRewards") or ""


def all_of_type(t):
    """某 QuestType 的全部任务 id（按 m_QuestOrder 升序）。"""
    t = int(t)
    rows = [r for r in QUESTS().values() if int(r["m_QuestType"]) == t]
    rows.sort(key=lambda r: (int(r["m_QuestOrder"] or 0), int(r["m_ID"])))
    return [int(r["m_ID"]) for r in rows]


def main_quests():
    """主线任务 id，按「章节 -> m_QuestOrder」排。

    主线任务 id 的段位就是章节（10018/10019… 是每日；主线是 6xxxx / 9xxxx 段），
    这里不靠 id 猜顺序，而是用 m_EnableStage（该任务在通关哪一关之后才出现）
    作为主排序键 —— 它就是「剧情推进到哪」的权威表达。
    """
    rows = [r for r in QUESTS().values() if int(r["m_QuestType"]) in MAIN_TYPES]
    rows.sort(key=lambda r: (int(r["m_EnableStage"] or 0),
                             int(r["m_QuestOrder"] or 0), int(r["m_ID"])))
    return [int(r["m_ID"]) for r in rows]


def quest_group_order(qtype):
    """主线/支线 UI 的官方任务组顺序。

    type 6 使用 ``DestinyTask`` 的 18 个英雄之路章节；type 9 使用
    ``AdvanceDestinyTask`` 的 168 个进阶之路节点。表中行顺序就是客户端进度顺序。
    """
    qtype = int(qtype)

    def build():
        table = ("DestinyTask" if qtype == 6
                 else "AdvanceDestinyTask" if qtype == 9 else None)
        if table is None:
            return []
        seen, out = set(), []
        for row in _rows(table):
            group = int(row.get("m_QuestGroup") or 0)
            if group and group not in seen:
                seen.add(group)
                out.append(group)
        return out

    return list(_cached(("quest_group_order", qtype), build))


def quests_in_group(qtype, group):
    """某个主线/支线组的任务，按组内顺序返回。"""
    qtype, group = int(qtype), int(group)

    def build():
        rows = [r for r in QUESTS().values()
                if int(r.get("m_QuestType") or 0) == qtype
                and int(r.get("m_QuestGroup") or 0) == group]
        rows.sort(key=lambda r: (int(r.get("m_QuestOrder") or 0), int(r["m_ID"])))
        return [int(r["m_ID"]) for r in rows]

    return list(_cached(("quests_in_group", qtype, group), build))


def destiny_milestone(group):
    """英雄之路章节的进度奖励任务（条件为 destiny_progress）。"""
    group = int(group)

    def build():
        for qid in quests_in_group(6, group):
            if any(c["key"] == "destiny_progress" for c in conds(qid)):
                return int(qid)
        return 0

    return int(_cached(("destiny_milestone", group), build))


def multi_day():
    """多日任务（新手 7 日 / 成长任务）：{page_index: [(questId, page_name)]}"""
    out = {}
    for r in _rows("MultiDayQuest"):
        p = int(r["m_MultiDayPageIndex"] or 0)
        out.setdefault(p, []).append((int(r["m_QuestId"]), r["m_MultiDayPageName"]))
    return out


# ---------------------------------------------------------------- 周期升华档位
# 【真值在哪】`CData_DayWeekMonthCount`（离线解码确认，见 parse479.py --muf）
#   m_PromoteLevel     升华等级（1,2,3,…）
#   m_QuestType        1=每日 5=每周 7=每月
#   m_QuestWhichCount  该档位关联的任务 id 列表（实测就是那批「完成N个每日任务」的档位任务）
#   m_QuestNum         达成该档位需要的**完成数**（每日 30/90/180，每周 8/24，每月 6/6）
#   m_QuestReward      该档位奖励（`4,100;` = 钻石 100），与任务自己的奖励是**两条独立奖励流**
#   m_QuestRewardOld/New 旧/新版本奖励（历史活动），当前生效的是 m_QuestReward
#
# 实测只有 10 行：每日 4 档、每周 3 档、每月 3 档；其中每类最后一档是**终止档**
# （m_QuestNum=0 且 m_QuestReward 为空），跳过。
def period_tiers(qtype):
    """该页签的升华档位：[(level, need, reward_text, which_count_ids)]，按 level 升序。"""
    out = []
    for r in _rows("DayWeekMonthCount"):
        if int(r["m_QuestType"] or 0) != int(qtype):
            continue
        need = int(r["m_QuestNum"] or 0)
        rw = (r["m_QuestReward"] or "").strip()
        if need <= 0 and not rw:
            continue                     # 终止档
        out.append({
            "level": int(r["m_PromoteLevel"] or 0),
            "need": need,
            "reward": parse_reward_text(rw),
            "reward_text": rw,
            "which": [int(x) for x in (r["m_QuestWhichCount"] or "").split(";")
                      if x.strip().isdigit()],
        })
    out.sort(key=lambda x: x["level"])
    return out


def period_quest_ids(qtype):
    """Return all top progress-reward quest variants for one period tab.

    The client data keeps historical rewards and every promotion level in the
    same Quest table.  The server must send only the currently active variant;
    sending this whole set produces several ordinary rows all named
    ``进度奖励``.  The set is also used to keep a top reward from counting
    itself toward its own "complete N quests" condition.
    """
    qtype = int(qtype)

    def _build_period_ids():
        ids = set()
        for tier in period_tiers(qtype):
            ids.update(int(x) for x in tier["which"])
        want = {1: 100, 5: 10505, 7: 17101}.get(qtype)
        if want:
            for qid in all_of_type(qtype):
                cs = conds(qid)
                if cs and all(int(c["cid"]) == want for c in cs):
                    ids.add(int(qid))
        return frozenset(ids)

    return set(_cached("period_quest_ids:%d" % qtype, _build_period_ids))


def period_top_candidates(qtype, level):
    """Top-reward quest ids configured for one promotion level.

    ``m_QuestWhichCount`` contains levels that can still be promoted.  The
    final level has no next promotion row, so its ids are the remaining
    ``QuestTab.m_TopQuest`` entries.  Stage gating is intentionally left to
    the quest engine because each level can have an early/mid/late-game row.
    """
    qtype = int(qtype)
    level = int(level)
    tab = next((x for x in tabs() if int(x["type"]) == qtype), None)
    top = [int(x) for x in ((tab or {}).get("top") or [])]
    if not top:
        return []

    tiers = period_tiers(qtype)
    tier = next((x for x in tiers if int(x["level"]) == level), None)
    if tier is not None:
        allowed = set(top)
        return [int(x) for x in tier["which"] if int(x) in allowed]

    last_level = max([int(x["level"]) for x in tiers] or [0]) + 1
    if level != last_level:
        return []
    assigned = {int(qid) for x in tiers for qid in x["which"]}
    return [qid for qid in top if qid not in assigned]


def max_period_level(qtype):
    """Highest top-reward level, including the terminal level."""
    tiers = period_tiers(qtype)
    return max([int(x["level"]) for x in tiers] or [0]) + (1 if tiers else 0)


def period_reward_text(qtype, level):
    for t in period_tiers(qtype):
        if t["level"] == int(level):
            return t
    return None


def summary():
    qs = QUESTS()
    by_type = {}
    for r in qs.values():
        by_type[int(r["m_QuestType"])] = by_type.get(int(r["m_QuestType"]), 0) + 1
    return {
        "quests": len(qs),
        "complete": len(COMPLETE()),
        "tabs": len(TABS()),
        "by_type": by_type,
        "supported_cond": len(SUPPORTED()),
    }


# ---------------------------------------------------------------- 自检
def _selftest():
    fails = []
    print("① 表规模")
    s = summary()
    print("   Quest %d / QuestComplete %d / QuestTab %d / 已映射 condId %d"
          % (s["quests"], s["complete"], s["tabs"], s["supported_cond"]))
    if s["quests"] < 3000:
        fails.append("Quest 行数异常 %d" % s["quests"])
    if s["complete"] < 600:
        fails.append("QuestComplete 行数异常 %d" % s["complete"])

    print()
    print("② 页签")
    for t in tabs():
        print("   type=%-4d %-8s refresh=%d sort=%d 一键=%d 置顶%d条"
              % (t["type"], t["name"], t["refresh"], t["sort"], t["one_button"],
                 len(t["top"])))
        if t["refresh"] not in (0, 1, 2, 3):
            fails.append("未知 refresh=%d" % t["refresh"])
    got = {t["type"] for t in tabs()}
    if got != {1, 3, 5, 7}:
        fails.append("页签集合变了: %s" % got)

    print()
    print("③ 条件语法（实测样本逐条对）")
    # 10019 -> "15701/[3001,3002,3003,3011,3012,3013]/3;"
    cs = conds(10019)
    print("   Quest 10019 ->", [(c["cid"], c["params"], c["target"], c["key"]) for c in cs])
    if not (cs and cs[0]["cid"] == 15701 and cs[0]["params"][0][0] == 3001
            and cs[0]["target"] == 3):
        fails.append("10019 条件解析错")
    # 70023 -> "31000/1/[0]/1"
    cs = conds(70023)
    print("   Quest 70023 ->", [(c["cid"], c["params"]) for c in cs])
    if not (cs and cs[0]["params"] == [1, [0], 1]):
        fails.append("70023 条件解析错")

    print()
    print("④ 奖励语法")
    for qid, want in ((10018, [(1, 5000, 0)]), (10019, [(17, 2, 0)])):
        got = rewards(qid)
        print("   Quest %d -> %s" % (qid, got))
        if got != want:
            fails.append("Quest %d 奖励解析错 %s" % (qid, got))

    print()
    print("⑤ 主线/支线任务组顺序")
    main_groups = quest_group_order(6)
    side_groups = quest_group_order(9)
    print("   主线组 %d 个：%s...%s" % (len(main_groups), main_groups[:2], main_groups[-2:]))
    print("   支线组 %d 个：%s...%s" % (len(side_groups), side_groups[:2], side_groups[-2:]))
    if len(main_groups) != 18 or main_groups[0] != 1001 or main_groups[-1] != 1018:
        fails.append("英雄之路组顺序错误 %s" % main_groups)
    if len(side_groups) != 168 or side_groups[0] != 10000 or side_groups[-1] != 184000:
        fails.append("进阶之路组顺序错误（%d）" % len(side_groups))
    if destiny_milestone(1001) != 61007:
        fails.append("英雄之路I里程碑任务错误 %s" % destiny_milestone(1001))

    print()
    print("⑥ 覆盖度（本模块只服务这四类页签 + 主线）")
    for t in tabs():
        ids = all_of_type(t["type"])
        cids = {c["cid"] for q in ids for c in conds(q)}
        sup = {c for c in cids if spec(c)[0] != _U}
        print("   %-8s 任务 %-4d condId %-3d 支持 %-3d (%.0f%%)"
              % (t["name"], len(ids), len(cids), len(sup),
                 100.0 * len(sup) / max(1, len(cids))))
    mq = main_quests()
    cids = {c["cid"] for q in mq for c in conds(q)}
    sup = {c for c in cids if spec(c)[0] != _U}
    print("   主线    任务 %-4d condId %-3d 支持 %-3d (%.0f%%)"
          % (len(mq), len(cids), len(sup), 100.0 * len(sup) / max(1, len(cids))))
    if len(mq) < 300:
        fails.append("主线任务数异常 %d" % len(mq))

    print()
    if fails:
        print("自检失败 %d 项：%s" % (len(fails), fails))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(_selftest())
