# -*- coding: utf-8 -*-
"""WOR 本地私服 —— 召唤 / 抽卡系统（阶段479）。

【为什么要有这个模块】
  阶段467 只做了个占位实现（gamedata.lottery_roll）：从**全部**英雄里随机，
  与卡池无关。它的注释自己写明了「CData_Lottery 本轮实测 rows:0 —— 没有真值」。
  于是一整套召唤系统是空的：
    · 卡池配置表（Lottery / LotteryDetails / LotteryGuarantee …）根本没被读
    · 没有品质概率、没有保底、没有十连保底、没有累计奖励、没有抽卡记录
    · 10703/10705/10707/10709/10711/10713 与 30401~30406 全都没接
    · 10102 的 stLottery(tag74) / mLotteryRecord(tag95) 从来没下发过
  后果：召唤界面能打开，但池子信息为空、抽到的东西与池子无关。

【真值来源】—— 全部离线可复现，不依赖启动游戏
  `D:\\Yx\\WOR\\_docs\\muf\\*.bytes`（675 张 $muf_table）→ `delim.load_table()`：
    Lottery(1007 行 38 列)   卡池定义：消耗 m_ItemExpend/m_ItemExpend2、品质展示
                             m_Qualityshow、池类型 m_PoolType、前置池 m_PreLotteryId、
                             覆盖池 m_OverwrittenPoolID、品质限定 m_LimitedQualityPool
    LotteryDetails(895 行)   每池模块：m_ModuleType=3 是英雄列表、=2 是 UP 英雄
    LotteryGuarantee(72 行)  保底规则：m_GuaranteeTime 阈值 / m_Priority / m_Awarded /
                             m_AnyTimesHero（"itemId,1,weight;…"）/ m_iMustGetHeroId
    LotteryJudge(13 行)      判定规则（阈值 10 / 897 / 1000 …）
    ComulativeSummon(855 行) 累计召唤里程碑奖励 m_Summon→m_Reward
    LotteryAwakePity(40 行)  觉醒保底：m_AwakeRelatedPoolId 池组 + m_AwakeExchangeNum
    SoldierLottery / SoldierProbabilityShow / SoldierProbabilityDetail /
    SoldierComulativeSummon   魔兵（士兵）召唤
  解析方法论见 `_docs/阶段469_muf表行解析.md`；本节数据的取证见 `_docs/gacha/`。

【英雄 id 的两个命名空间 —— 这是最容易搞错的一点】
  m_HeroShow 里的 id 是 **Item 表的英雄物品 id**（20001..2xxxx，m_ItemType=4），
  玩家实际拥有的英雄 baseId = itemId − 18000。
  证据：池 1 的 117 个 id 全部能在 Item 表命中，且 (id−18000) 全部能在 Growing 表命中
  （117/117；见 _docs/gacha/recon_ns.txt）。品质取 Item.m_Quality，
  与 Unit[baseId].m_Quality 一致（20007→2007 海顿 quality2；20004→2004 萨拉查 quality5）。
  ⇒ 下发给客户端的 vReward 用 **itemId**（= baseId + 18000，CData_Item 的键），
      iParam 带上本次新建实例的 heroUid；卡池权重表用 **itemId** 索引。
      ★ 阶段484 修正：这里原来写的是「vReward 用 baseId」，并据此发 baseId + iParam=1。
      实机证明那是错的（客户端 `GetItemCfgById(iID)` 查不到 → 抽卡结算整段 return）。
      详见 阶段484_抽卡动画与角色不显示.md。

【诚实标注：基础品质概率不在客户端配置里】
  LotteryRate 表在 1.6.39.829.1 这版是**空的**（dbs=0 ec=0），LotteryRateSet 只有 2 行
  且不含概率。因此「几星的出率」只能自定。本模块把它做成**外置可改**的数据：
      D:\\WOR_Offline\\server\\gacha_rates.json（首次运行自动生成）
      WOR_GACHA_RATES=<路径> 可换
  并且提供两种模型：
      WOR_GACHA_MODEL=default     按 gacha_rates.json 的品质权重（默认，可改）
      WOR_GACHA_MODEL=heroweight  按 LotteryDetails 里英雄权重的品质汇总
                                  （= 配置里唯一存在的权重，但分布偏高星，见注释）
  保底阈值则**全部来自真配置**（十连 10 / 硬保底 90 / 160 / 250），不是编的。

【下发的 SC】
  10702 Cmd_Lottery_Random_SC     抽卡结果（vReward/stRecord/iLotteryNum/…）
  10704 GetCumulativeReward_SC    领累计奖励
  10706 FixedHeroIdDownloadFinish
  10708 GetFixedHeroIdList_SC     固定英雄列表
  10710 GetMustFiveNum_SC         必得五星计数
  10712 ChooseUpHero_SC           选 UP 英雄
  10714 AwakePityExchagne_SC      觉醒保底兑换
  30402/30404/30406               魔兵召唤 / 累计 / 记录
  推送 20157 必得五星 / 20185 固定英雄 / 20234 软保底 / 20249 回归池 / 20294 觉醒保底
  10102 tag74 stLottery / tag95 mLotteryRecord

用法：
    import gacha
    gacha.pools()                      # 卡池列表（含消耗、品质分布、英雄数）
    r = gacha.draw(1, 10)              # 抽 10 次（写档、发英雄、算保底）
    gacha.sc_random(r)                 # -> 10702 字节
    gacha.role_init_fields()           # -> {"stLottery": 原始字节, "mLotteryRecord": …}
自检：python gacha.py
"""
import copy
import io
import json
import os
import random
import sys
import time
import datetime
import threading
import global54_summon as _global54

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")

# ★ 阶段5xx-fix：proto2.py 里写死的是 `D:\Yx\WOR\_docs\proto2.json`（作者机器路径）。
#   换机器/改目录后那条路不存在 ⇒ proto2._doc 是**空表** ⇒ 所有 SC 编码成 `70 80`
#   （有外层头、没有任何字段）。抽卡进度「永远是 0」的现场有一半就死在这里。
#   这里在导入前把可用的 proto2.json 指过去：环境变量 → 作者路径 → 本仓库 _docs。

import proto2  # noqa: E402
import battle_attr  # noqa: E402
from sdp import w_header, w_varint, w_sbeg, w_send, T_VEC, T_MAP  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
CFG_CACHE = os.environ.get("WOR_GACHA_CFG", os.path.join(HERE, "gacha_cfg.json"))
RATES_PATH = os.environ.get("WOR_GACHA_RATES", os.path.join(HERE, "gacha_rates.json"))
EVENTS_PATH = os.environ.get("WOR_GACHA_EVENTS", os.path.join(HERE, "gacha_events.json"))

# 英雄物品 id → baseId 的固定偏移（117/117 实证，见模块头）
HERO_ITEM_OFFSET = 18000

# 限定角色不能被「GM 合法角色自动补池」永久混进常驻池。内置名单用于
# 活动文件丢失时仍保护已确认的限定角色；gacha_events.json 还能继续追加。
BUILTIN_LIMITED_HERO_IDS = {2292, 2362}
BUILTIN_LIMITED_POOL_SPECS = {
    20149: {"base_pool_id": 2, "hero_id": 2292,
            "up_hero_ids": [2292, 2132], "limited_hero_ids": [2292],
            "up_share": 0.5, "name": "哪吒限定召唤"},
    49067: {"base_pool_id": 40001, "hero_id": 2362,
            "up_hero_ids": [2362], "limited_hero_ids": [2362],
            "up_share": 0.5, "name": "姬泽贝尔限定召唤"},
}

# 专属限定英雄保证。它与按召唤资源共享的普通五星/领主保底分开记账；
# 抽到目标英雄（包括提前抽到）后本轮归零，下一抽开始新一轮累计。
LIMITED_GUARANTEE_SPECS = {
    20048: {"hero_id": 2204, "count": 250, "name": "绯尔沙"},
}

# 客户端 1.6.39 自带的两个原生新手池。29135 的 PoolType=[299] 会被
# GetRookieLotteryPoolId() 识别为新手引导目标，不能用普通活动池冒充。
BEGINNER_RECOMMENDED_POOL_ID = 29135
BEGINNER_SACRED_POOL_ID = 39002
BEGINNER_POOL_IDS = (BEGINNER_RECOMMENDED_POOL_ID, BEGINNER_SACRED_POOL_ID)
BEGINNER_UNLOCK_STAGE = 1001009          # N1-9
BEGINNER_DURATION = 48 * 3600
BEGINNER_FIRST_HERO_ITEM_ID = 20029      # 纳布拉斯
BEGINNER_FIRST_HERO_BASE_ID = 2029
BEGINNER_FIRST_HERO_QUALITY = 4

# The client displays each normal/paid crystal pair as one balance through
# GetPaySpecialItem.  The server must accept the same combined balance while
# retaining the actual item id that was consumed for the 20055 refresh push.
CRYSTAL_PAYMENT_FAMILIES = {
    8: (8, 29), 29: (29, 8),
    21: (21, 30), 30: (30, 21),
    22: (22, 31), 31: (31, 22),
}

# 官服 1.6.46 的「新手推荐召唤」原生阵容。29135 的封面预制体只接受
# m_FactionHeroShow 中的两名五星；把完整五人列表当作封面名单下发会让
# 第三名四星英雄的名字覆盖到背景人物上。纳布拉斯仅由首抽逻辑发放，
# 不加入这个常规候选池，首抽完成后继续按哈苏/特薇拉双 UP 抽取。
BEGINNER_RECOMMENDED_NAME = "新手推荐召唤"
BEGINNER_RECOMMENDED_BG = "Panel_LotteryFaction_LimitUp_Twyla"
BEGINNER_RECOMMENDED_HEROES = (
    (20320, 2320, 5, 1),  # 特薇拉
    (20034, 2034, 5, 1),  # 哈苏
    (20024, 2024, 4, 1),
    (20025, 2025, 4, 1),
    (20196, 2196, 4, 1),
)
BEGINNER_RECOMMENDED_UP_IDS = (2320, 2034)
# 该 prefab 的左、右标签槽与抽取列表顺序相反：左侧是哈苏，右侧是特薇拉。
# 封面只传两名五星；把四星候选一并传入会多显示“涡流”等名字。
BEGINNER_RECOMMENDED_DISPLAY_IDS = (2034, 2320)


def _hero_quality(base_id):
    """英雄 baseId → 星级品质（查英雄物品的 quality）。查不到给 0。"""
    it = gamedata_items_cache().get(int(base_id) + HERO_ITEM_OFFSET) or {}
    try:
        return int(it.get("quality") or 0)
    except Exception:  # noqa: BLE001
        return 0


def normalize_hero_id(value):
    """把客户端可能提交的 baseId 或英雄 itemId 统一成 baseId。"""
    try:
        value = int(value or 0)
    except (TypeError, ValueError):
        return 0
    if value > HERO_ITEM_OFFSET and _hero_quality(value - HERO_ITEM_OFFSET):
        return value - HERO_ITEM_OFFSET
    return value if _hero_quality(value) else 0


# ---------------------------------------------------------------- op 号
OP_RANDOM_CS, OP_RANDOM_SC = 10701, 10702
OP_CUM_CS, OP_CUM_SC = 10703, 10704
OP_FIXDL_CS, OP_FIXDL_SC = 10705, 10706
OP_FIXGET_CS, OP_FIXGET_SC = 10707, 10708
OP_MUST_CS, OP_MUST_SC = 10709, 10710
OP_UP_CS, OP_UP_SC = 10711, 10712
OP_AWAKE_CS, OP_AWAKE_SC = 10713, 10714
PUSH_MUST_FIVE = 20157
PUSH_FIXED = 20185
PUSH_SOFT_FIVE = 20234
PUSH_COMEBACK = 20249
PUSH_AWAKE = 20294
OP_SOLDIER_CS, OP_SOLDIER_SC = 30401, 30402
OP_SOLDIER_CUM_CS, OP_SOLDIER_CUM_SC = 30403, 30404
OP_SOLDIER_REC_CS, OP_SOLDIER_REC_SC = 30405, 30406
OP_PUSH_HERO, OP_PUSH_ITEM, OP_PUSH_NEWBASE = 20008, 20007, 20119
ROLE_INIT_TAG_LOTTERY = 74
ROLE_INIT_TAG_RECORD = 95

# CmdIDNum.iParam：客户端用它区分英雄/物品（builders 里同源）
P_ITEM, P_HERO = 0, 1


# ================================================================
# 一、配置层
# ================================================================
_CFG = None
_CFG_VIEW = None


def _cfg_view():
    """Return the transformed pool view, building it once per process.

    ``pool()`` is called once per draw and several times while assembling a
    response. Reapplying roster expansion/limited-pool views on every call
    was pure work after the first configuration load.
    """
    global _CFG_VIEW
    if _CFG_VIEW is None:
        _CFG_VIEW = _apply_pool_views(_CFG)
    return _CFG_VIEW


def _tables():
    """muf 表名 → rows（只取本模块需要的几张，省内存）。"""
    import delim
    want = ["Lottery", "LotteryDetails", "LotteryGuarantee", "LotteryJudge",
            "ComulativeSummon", "LotteryAwakePity", "LotteryRateSet",
            "SoldierLottery", "SoldierProbabilityShow", "SoldierProbabilityDetail",
            "SoldierComulativeSummon", "LotteryTemplateParam", "CommonConfig"]
    out = {}
    for n in want:
        try:
            t = delim.load_table(n)
            out[n] = t.get("rows") or []
        except Exception as e:  # noqa: BLE001
            print("[gacha] 表 %s 读取失败: %r" % (n, e), file=sys.stderr)
            out[n] = []
    return out


# CommonConfig 里与召唤相关的键（rate-hunter 取证：客户端的动态掉率/井阈值都读这里）
SUMMON_CFG_KEYS = ("vSummonGuaranteedNum", "vSummonSoftIdReset", "vSummonRecord",
                   "vSummonDynamicDropRate", "Redfraction", "vRedfraction",
                   "vCumulateSummonIgnoreItem")


def _summon_cfg(rows):
    """CommonConfig → {键: 原样字符串}。表结构是 {Config: 键, m_Paramter: 值}。"""
    out = {}
    for r in rows or []:
        k = r.get("Config") or r.get("m_Config") or ""
        if k in SUMMON_CFG_KEYS:
            out[k] = r.get("m_Paramter") if "m_Paramter" in r else r.get("m_Parameter")
    return out


def _item_index():
    """Item 表：itemId -> {name, quality, type}。英雄物品靠它拿名字与品质。"""
    idx = {}
    try:
        import cfg469
        # cfg469.items() 的键是**短名**（name/quality/itype），不是 dump.cs 的 m_ 前缀；
        # 两种形态都认，免得哪天实现换了就静默变成空表（本轮就踩过：池子英雄数 0）。
        for iid, c in (cfg469.items() or {}).items():
            q = c.get("quality", c.get("m_Quality"))
            ty = c.get("itype", c.get("m_ItemType"))
            idx[int(iid)] = {"name": c.get("name") or c.get("m_mItemName") or "",
                             "quality": int(q or 0),
                             "type": int(ty or 0)}
    except Exception:  # noqa: BLE001
        pass
    if idx:
        return idx
    # 回落：直接读 cfg469.json
    try:
        d = json.load(io.open(r"D:\WOR_Offline\server\cfg469.json", encoding="utf-8"))
        t = d["tables"]["Item"]
        for r in t["rows"]:
            try:
                idx[int(r[0])] = {"name": r[1] or "", "quality": int(r[3] or 0),
                                  "type": int(r[4] or 0)}
            except Exception:  # noqa: BLE001
                pass
    except Exception as e:  # noqa: BLE001
        print("[gacha] Item 表读取失败: %r" % (e,), file=sys.stderr)
    return idx


def _triples(s):
    """"a,1,100;b,1,50" -> [(a,1,100), (b,1,50)]；容错，坏段丢掉。"""
    out = []
    for part in (s or "").split(";"):
        part = part.strip()
        if not part:
            continue
        f = part.split(",")
        try:
            iid = int(f[0])
        except Exception:  # noqa: BLE001
            continue
        num = 1
        w = 0
        try:
            if len(f) > 1:
                num = int(f[1])
            if len(f) > 2:
                w = int(f[2])
        except Exception:  # noqa: BLE001
            pass
        out.append((iid, num, max(0, w)))
    return out


def _intlist(s):
    """"29001;59001;2" 或 [1,2] -> [int]"""
    if isinstance(s, (list, tuple)):
        vals = s
    else:
        vals = (s or "").replace(",", ";").split(";")
    out = []
    for v in vals:
        try:
            out.append(int(str(v).strip()))
        except Exception:  # noqa: BLE001
            pass
    return out


def _pair(s):
    """"8/1" -> (8, 1)；拿不到返回 None。"""
    try:
        a, b = str(s).split("/")[:2]
        return int(a), int(b)
    except Exception:  # noqa: BLE001
        return None


def _load_names():
    """卡池名。

    m_mLotteryName / m_mTenTimesDesc 都是 m_m* 多语言列 —— muf 表里**不存**，
    LanguageMgr 现场查；而 AllLanguageTemplete.bytes 在这版是空表（50B，poolCount=0）。
    可用的名字只有一处：cfg469.json 的运行时 getter 导出。
    两张来源都试，取不到就用 "卡池 id"（不编造）。
    """
    for p in (os.path.join(HERE, "gacha_names.json"),
              r"D:\Yx\WOR\_docs\gacha\cfg_gacha.json"):
        if not os.path.exists(p):
            continue
        try:
            d = json.load(io.open(p, encoding="utf-8"))
            node = d.get("names") or d.get("pools") or {}
            # 形状有两层：cfg_gacha.json 是 {"Lottery": {"1": "天降传说", …}}
            if isinstance(node, dict) and "Lottery" in node:
                node = node["Lottery"]
            out = {}
            if isinstance(node, dict):
                for k, v in node.items():
                    try:
                        out[int(k)] = v if isinstance(v, str) else (
                            (v or {}).get("name") or "")
                    except Exception:  # noqa: BLE001
                        continue
            if out:
                return out
        except Exception as e:  # noqa: BLE001
            print("[gacha] 名字来源 %s 读取失败: %r" % (p, e), file=sys.stderr)
    return {}


def build_cfg(force=False):
    """构配置（带 JSON 缓存，缓存只存**派生结果**，原始表随时可重建）。"""
    global _CFG, _CFG_VIEW
    if force:
        _CFG = None
        _CFG_VIEW = None
    if _CFG is not None and not force:
        return _cfg_view()
    if not force and os.path.exists(CFG_CACHE):
        try:
            _CFG = json.load(io.open(CFG_CACHE, encoding="utf-8"))
            _CFG["pools"] = {int(k): v for k, v in _CFG["pools"].items()}
            for p in _CFG["pools"].values():
                p["heroes"] = [tuple(int(x) for x in a) for a in p.get("heroes") or []]
                p["ups"] = [tuple(int(x) for x in a) for a in p.get("ups") or []]
            _CFG["names_ver"] = _CFG.get("names_ver")
            # 缓存里存的是**原始**池表；合并与安全补池只应用到内存视图。
            return _cfg_view()
        except Exception as e:  # noqa: BLE001
            print("[gacha] 缓存不可用，重建: %r" % (e,), file=sys.stderr)

    t0 = time.time()
    T = _tables()
    item = _item_index()
    valid_base = {}
    names = _load_names()

    # 模块：LotteryId -> [{type, index, group, heroes:[(itemId,num,weight)]}]
    mods = {}
    for r in T["LotteryDetails"]:
        try:
            lid = int(r["LotteryId"])
        except Exception:  # noqa: BLE001
            continue
        mods.setdefault(lid, []).append({
            "type": int(r.get("m_ModuleType") or 0),
            "index": int(r.get("ModuleIndex") or 0),
            "group": _intlist(r.get("m_LotteryGroup")),
            "heroes": _triples(r.get("m_HeroShow")),
        })

    def hero_rows(tri):
        """(itemId,num,weight) -> (itemId, baseId, quality, weight)，滤掉配置里没有的英雄。"""
        out = []
        for iid, num, w in tri:
            bid = iid - HERO_ITEM_OFFSET
            it = item.get(iid)
            if it is None or it.get("type") != 4:
                continue                      # 不是英雄物品
            if not battle_attr.valid_stars(bid):
                continue                      # Growing 里没有 -> 客户端建不出实例
            valid_base[bid] = True
            out.append((iid, bid, int(it.get("quality") or 0), int(w) or 1))
        return out

    def _unit_quality(bid):
        """Unit 族 id（=baseId）的品质。cfg469.unit() 拿不到就退到英雄物品 Item。"""
        try:
            import cfg469
            u = cfg469.unit(bid)
            if u:
                q = u.get("quality", u.get("m_Quality"))
                if q:
                    return int(q)
        except Exception:  # noqa: BLE001
            pass
        it = item.get(int(bid) + HERO_ITEM_OFFSET)
        return int((it or {}).get("quality") or 0)

    def unit_rows(base_ids, weight=1):
        """Unit 族 id 列表 -> 与 hero_rows 同形状的行。

        ★ 两族 id 不能混（cfg-miner 取证：HeroShow 是 Item 族 222/222、
          m_LimitedHeroPool/m_FactionHeroShow 是 Unit 族 152/152）。
          713 个池没有 LotteryDetails，它们的英雄就只在这几列里 —— 不认它们
          那些池在服务端就是「空池」。
        """
        out = []
        for bid in base_ids:
            if not battle_attr.valid_stars(bid):
                continue
            valid_base[bid] = True
            out.append((int(bid) + HERO_ITEM_OFFSET, int(bid), _unit_quality(bid), weight))
        return out

    pools = {}
    for r in T["Lottery"]:
        try:
            pid = int(r["m_ID"])
        except Exception:  # noqa: BLE001
            continue
        m = sorted(mods.get(pid, []), key=lambda x: x["index"])
        heroes = []
        ups = []
        for md in m:
            rows = hero_rows(md["heroes"])
            if md["type"] == 3:
                heroes.extend(rows)
            elif md["type"] == 2:
                ups.extend(rows)
        # 没有 LotteryDetails 的池（713 个）：英雄只在 Unit 族的那几列里
        unit_src = []
        if not heroes:
            unit_src = (unit_rows(_intlist(r.get("m_LimitedHeroPool")))
                        + unit_rows(_intlist(r.get("m_FactionHeroShow")))
                        + unit_rows(_intlist(r.get("m_FactionHeroList"))))
            heroes = list(unit_src)
        if not ups:
            ups = list(unit_rows(_intlist(r.get("m_FactionHeroShow"))))
        # 去重（同一个英雄可能在多个模块里出现，保留权重最大的一条）
        best = {}
        for iid, bid, q, w in heroes:
            if bid not in best or w > best[bid][3]:
                best[bid] = (iid, bid, q, w)
        heroes = sorted(best.values(), key=lambda x: (-x[2], -x[3], x[1]))
        pools[pid] = {
            "id": pid,
            "name": names.get(pid) or ("卡池 %d" % pid),
            "display_index": int(r.get("m_DisplayIndex") or 0),
            "display_weight": int(r.get("m_DisplayWeight") or 0),
            "pre_pool": int(r.get("m_PreLotteryId") or 0),
            "pre_stage": int(r.get("m_PreStageId") or 0),
            "cost": _pair(r.get("m_ItemExpend")),
            "cost2": _pair(r.get("m_ItemExpend2")),
            "currency": _intlist(r.get("m_CurrencyId")),
            "quality_show": _intlist(r.get("m_Qualityshow")),
            "pool_type": _intlist(r.get("m_PoolType")),
            "gacha_method": int(r.get("m_GachaMethod") or 0),
            "dynamic_times": int(r.get("m_DynamicTimes") or 0),
            "limited_quality_pool": (r.get("m_LimitedQualityPool") or ""),
            "limited_hero_pool": (r.get("m_LimitedHeroPool") or ""),
            "limited_special": int(r.get("m_LimitedSpecialPool") or 0),
            "rate_show_method": int(r.get("m_RateShowMethod") or 0),
            "overwrite": _intlist(r.get("m_OverwrittenPoolID")),
            "faction_id": int(r.get("m_FactionID") or 0),
            "bg": r.get("m_LotteryBG") or "",
            "video": r.get("m_VideoName") or "",
            "first_only": int(r.get("m_FirstOnly1Time") or 0),
            "off_num": int(r.get("m_OffNum") or 0),
            "modules": [{"type": md["type"], "index": md["index"],
                         "group": md["group"], "n": len(md["heroes"])} for md in m],
            "heroes": heroes,
            "ups": ups,
        }

    rub = []
    for r in T["LotteryGuarantee"]:
        rub.append({
            "id": int(r.get("GuaranteeId") or 0),
            "refresh": int(r.get("m_RefreshType") or 0),
            "time": int(r.get("m_GuaranteeTime") or 0),
            "awarded": int(r.get("m_Awarded") or 0),
            "priority": int(r.get("m_Priority") or 0),
            "type": int(r.get("m_Type") or 0),
            "range": r.get("m_Range") or "",
            "heroes": _triples(r.get("m_AnyTimesHero")),
            "must_get": int(r.get("m_iMustGetHeroId") or 0),
        })
    judges = []
    for r in T["LotteryJudge"]:
        judges.append({
            "id": int(r.get("JudgeId") or 0),
            "refresh": int(r.get("m_RefreshType") or 0),
            "type": int(r.get("m_Type") or 0),
            "time": int(r.get("m_JudgeTime") or 0),
            "priority": int(r.get("m_Priority") or 0),
            "heroes": _triples(r.get("m_AnyTimesHero")),
        })
    cum = []
    for r in T["ComulativeSummon"]:
        rew = []
        for x in (r.get("m_Reward") or "").split(";"):
            if "," not in x:
                continue
            try:
                rew.append((int(x.split(",")[0]), int(x.split(",")[1])))
            except Exception:  # noqa: BLE001
                continue
        cum.append({
            "summon": int(r.get("m_Summon") or 0),
            "quality": int(r.get("m_Quality") or 0),
            "reward": rew,
            "big": int(r.get("m_IsBIg") or 0),
            "num": int(r.get("Num") or 0),
        })
    cum.sort(key=lambda x: (x["summon"], x["num"]))
    scum = []
    for r in T["SoldierComulativeSummon"]:
        scum.append({
            "summon": int(r.get("m_Summon") or 0),
            "quality": int(r.get("m_Quality") or 0),
            "reward": [tuple(int(v) for v in x.split(",")[:2])
                       for x in (r.get("m_Reward") or "").split(";") if "," in x],
            "big": int(r.get("m_IsBIg") or 0),
            "num": int(r.get("Num") or 0),
        })
    scum.sort(key=lambda x: (x["summon"], x["num"]))
    awake = []
    for r in T["LotteryAwakePity"]:
        awake.append({
            "id": int(r.get("ID") or 0),
            "pools": _intlist(r.get("m_AwakeRelatedPoolId")),
            "exchange_num": int(r.get("m_AwakeExchangeNum") or 0),
            "open": int(r.get("m_OpenStatus") or 0),
        })
    srate = {}
    for r in T["SoldierProbabilityDetail"]:
        srate[int(r.get("QualityID") or 0)] = int(r.get("m_ColumnProbability") or 0)
    sshow = []
    for r in T["SoldierProbabilityShow"]:
        sshow.append({
            "lottery_id": int(r.get("m_LotteryID") or 0),
            "order": int(r.get("m_Order") or 0),
            "detail_id": int(r.get("m_DetailID") or 0),
            "prob": int(r.get("m_Probability") or 0),
            "content": [tuple(int(v) for v in x.split(",")[:2])
                        for x in (r.get("m_Content") or "").split(";") if "," in x],
        })
    sl = []
    for r in T["SoldierLottery"]:
        sl.append({
            "id": int(r.get("ID") or 0),
            "describe": int(r.get("m_Describe") or 0),
            "cost": int(r.get("m_ItemExpend") or 0),
            "start": r.get("m_StartTime") or "",
            "end": r.get("m_EndTime") or "",
        })
    rateset = []
    for r in T["LotteryRateSet"]:
        rateset.append({"id": int(r.get("Id") or 0),
                        "finish_num": int(r.get("m_FinishNum") or 0),
                        "finish_quality": int(r.get("m_FinishJudgeQuality") or 0)})

    _CFG = {
        "built_at": int(time.time()),
        "tables": {k: len(v) for k, v in T.items()},
        "pools": pools,
        "guarantees": rub,
        "judges": judges,
        "cumulative": cum,
        "soldier_cumulative": scum,
        "awake": awake,
        "soldier_rate": {str(k): v for k, v in srate.items()},
        "soldier_show": sshow,
        "soldier_pools": sl,
        "rate_set": rateset,
        "summon_cfg": _summon_cfg(T.get("CommonConfig")),
        "hero_items": {str(k): v for k, v in
                       ((i, item[i].get("name")) for i in sorted(item)
                        if item[i].get("type") == 4)},
    }
    try:
        io.open(CFG_CACHE, "w", encoding="utf-8").write(
            json.dumps(_CFG, ensure_ascii=False))
    except Exception as e:  # noqa: BLE001
        print("[gacha] 缓存写盘失败（不影响运行）: %r" % (e,), file=sys.stderr)
    print("[gacha] 配置构建完成 %.2fs：池 %d / 保底 %d / 觉醒 %d / 累计 %d"
          % (time.time() - t0, len(pools), len(rub), len(awake), len(cum)),
          file=sys.stderr)
    # 缓存已按**原始**池表写盘（上面那一步），合并/补池只改内存视图。
    return _cfg_view()


def cfg(force=False):
    return build_cfg(force)


# ================================================================
# 池合并（阶段485）
# ================================================================
# 被并入的池 -> 宿主池。
#   20021「惊喜召唤」是 1「天降传说」的**严格超集**：117 个重合英雄的
#   itemId/品质/权重**逐条完全一致**（0 差异），只多 7 个 5★（埃普萨、瓦列里娅、
#   西拉斯、艾莉恩、喀美特、布洛基尔、玛格姆斯，权重都是 80）；两池消耗
#   （稀有召唤水晶 1 / 钻石 88 十连）与品质档位（2/3/4/5）也完全相同。
#   同时摆两个池 = 让玩家在「一个大池」和「它的子集」之间做无意义选择。
#
# ⚠️ 为什么在**内存**里合并、而不是改 gacha_cfg.json：
#   gacha_cfg.json 是派生缓存，build_cfg 随时会重建，改缓存会在下次重建时静默失效。
#   这里每次加载后统一应用 ⇒ 缓存永远保持原始真值，合并是「可切换的视图层」。
#   WOR_GACHA_MERGE=0 可整体关掉（回滚到两个池）。
MERGE_POOLS = {
    20021: 1,     # 惊喜召唤 → 天降传说（既有）
    # 20048/20109/20110 是每日轮换实际使用的绯尔沙/莱拉/孙悟空专属界面。
    # 这些池不能并入英灵池，否则轮换到对应日期时活动层找不到池定义。
    20111: 2,     # 特定英灵召唤·塔露拉 → 英灵召唤
    20112: 2,     # 特定英灵召唤·碧翠丝 → 英灵召唤
}
_MERGE_DONE = set()          # id(cfg) 级别的幂等标记（缓存/重建两条路径各打一次）


def merge_enabled():
    return os.environ.get("WOR_GACHA_MERGE", "1") != "0"


def _apply_merges(c):
    """把 MERGE_POOLS 里的卡池并入宿主池（英雄取并集），随后删掉被并入的池。

    幂等：宿主池已经吃过这个 src 就跳过（`merged_from` 记着吃过谁）。
    """
    if not merge_enabled() or not isinstance(c, dict):
        return c
    pools = c.get("pools") or {}
    for src, dst in MERGE_POOLS.items():
        src, dst = int(src), int(dst)
        s, d = pools.get(src), pools.get(dst)
        if not s or not d:
            continue                                  # 已合并 / 配置里没有
        if src in (d.get("merged_from") or []):
            continue
        have = {h[0]: h for h in d["heroes"]}         # 按 itemId 去重
        added = [h for h in s["heroes"] if h[0] not in have]
        # ★ 并入英雄的权重重配：单UP活动池（暗夜/自选/灵猴/特定英灵等）的
        #   m_HeroShow 权重是 1（池内唯一英雄时权重无意义），原样并进多英雄
        #   池会让它们在同品质内几乎抽不到（1/7970 级别）。按目标池该品质的
        #   主流权重（众数，>1 才用）重配，保证与池内常规英雄同等的出货率。
        if added:
            from collections import Counter
            for i, h in enumerate(added):
                same = [x[3] for x in d["heroes"] if x[2] == h[2]] or [x[3] for x in s["heroes"] if x[2] == h[2]]
                mode_w = Counter(same).most_common(1)[0][0] if same else 1
                if mode_w > 1 and h[3] <= 1:
                    added[i] = (h[0], h[1], h[2], mode_w)
        # 排序固定：品质降 → 权重降 → itemId 升（保证可复现，不随表行序漂）
        d["heroes"] = sorted(list(have.values()) + added,
                             key=lambda h: (-h[2], -h[3], h[0]))
        for m in d.get("modules") or []:
            if m.get("type") == 3:                    # type3 = 英雄列表模块
                m["n"] = len(d["heroes"])
        # ★ 展示层：背景只在「宿主池会黑屏」时才取 src 的。
        #   Panel_LotteryBoxes + 空 m_VideoName = 黑屏（见下面长注释），必须换；
        #   宿主池自己有视频（如池2 的 LotteryMovie_Blue_Background）或已被
        #   前一次合并换过安全背景时，不再覆盖 —— 否则并暗夜/灵猴/碧翠丝等
        #   阵营立绘池会把英灵池的蓝色召唤背景顶掉（阶段5xx 实测）。
        if s.get("bg") and not d.get("video") and not d.get("merged_from"):
            d["bg"] = s["bg"]
        d["merged_from"] = sorted(set(d.get("merged_from") or []) | {src})
        pools.pop(src, None)
    return c


# 四个客户端主池允许展示的品质。补池严格服从各池的 m_Qualityshow，
# 不把 1★ 新手英雄伪装成 2★，也不改任何品质概率或保底阈值。
MAIN_POOL_QUALITIES = {
    1: {2, 3, 4, 5},
    2: {2, 3, 4, 5},
    30: {4, 5},
    40001: {3, 4, 5},
}

# 合成池：全部可发放 5★ 同池，只出账号尚未拥有的角色。不写 muf/缓存。
ALL_FIVE_STAR_POOL_ID = 99001


def roster_expansion_enabled():
    """GM 合法角色自动进入四个主池；设 WOR_GACHA_EXPAND_ROSTER=0 可回滚。"""
    return os.environ.get("WOR_GACHA_EXPAND_ROSTER", "1") != "0"


def _apply_roster_expansion(c):
    """把可正常拥有的英雄补入主池，只改内存配置且可重复调用。

    `hero_roster.grantable()` 是 GM 与抽卡共用的安全闸门：随从、缺成长、
    缺头像和官方打码占位角色均不会进入。Item/Unit 品质还会再做一致性校验，
    防止客户端按错误星级渲染。
    """
    if not roster_expansion_enabled() or not isinstance(c, dict):
        return c
    import cfg469
    import hero_roster

    item = gamedata_items_cache()
    pools_map = c.get("pools") or {}
    limited_ids = _limited_hero_ids()
    for pid, allowed in MAIN_POOL_QUALITIES.items():
        p = pools_map.get(pid)
        if not p:
            continue
        have = {int(h[1]): tuple(h) for h in (p.get("heroes") or [])}
        added = []
        for bid in hero_roster.roster_base_ids():
            bid = int(bid)
            if bid in limited_ids or bid in have or not hero_roster.grantable(bid):
                continue
            iid = bid + HERO_ITEM_OFFSET
            it = item.get(iid) or {}
            q = int(it.get("quality") or 0)
            if int(it.get("type") or 0) != 4 or q not in allowed:
                continue
            unit = cfg469.unit(bid) or {}
            uq = int(unit.get("quality", unit.get("m_Quality")) or 0)
            if uq != q:
                continue
            added.append((iid, bid, q, 1))
        if added:
            p["heroes"] = sorted(list(have.values()) + added,
                                 key=lambda h: (-h[2], h[1]))
        p["roster_expanded"] = len(added)
        for m in p.get("modules") or []:
            if m.get("type") == 3:
                m["n"] = len(p.get("heroes") or [])
    return c


def _apply_limited_pool_views(c):
    """从常驻池排除限定角色，并用客户端已有模板构造可正常打开的专属 UP 池。"""
    if not isinstance(c, dict):
        return c
    pm = c.get("pools") or {}

    limited_ids = _limited_hero_ids()
    # 先统一清掉常驻池中的限定英雄。这样活动结束后不会从普通池歪出来。
    for pid in MAIN_POOL_QUALITIES:
        p = pm.get(pid)
        if not p:
            continue
        p["heroes"] = [h for h in (p.get("heroes") or []) if int(h[1]) not in limited_ids]
        p["ups"] = [h for h in (p.get("ups") or []) if int(h[1]) not in limited_ids]
        for m in p.get("modules") or []:
            if m.get("type") == 3:
                m["n"] = len(p["heroes"])

    for pid, spec in _limited_pool_specs().items():
        base_pid = int(spec.get("base_pool_id") or 0)
        p, base = pm.get(pid), pm.get(base_pid)
        if not p or not base:
            continue
        up_ids = _spec_hero_ids(spec, "up_hero_ids", "hero_id")
        limited_for_pool = _spec_hero_ids(spec, "limited_hero_ids", "hero_id")
        if not up_ids:
            continue
        heroes = {int(h[1]): tuple(h) for h in (base.get("heroes") or [])
                  if int(h[1]) not in limited_ids}
        template = {int(h[1]): tuple(h) for h in (p.get("heroes") or [])}
        valid_up_ids = []
        for bid in up_ids:
            target = template.get(bid)
            if target is None:
                q = _hero_quality(bid)
                if q:
                    target = (bid + HERO_ITEM_OFFSET, bid, q, 1)
            if target is None:
                continue
            heroes[bid] = tuple(target)
            valid_up_ids.append(bid)
        if not valid_up_ids:
            continue
        p["heroes"] = sorted(heroes.values(), key=lambda h: (-h[2], h[1]))
        p["ups"] = [heroes[bid] for bid in valid_up_ids]
        p["activity_up_ids"] = list(valid_up_ids)
        if "display_hero_ids" in spec:
            p["display_up_ids"] = [int(bid) for bid in spec["display_hero_ids"]
                                   if int(bid) in valid_up_ids]
        p["activity_up_share"] = min(0.95, max(0.0, float(spec.get("up_share") or 0.5)))
        p["activity_limited_ids"] = [bid for bid in limited_for_pool if bid in heroes]
        p["choose_hero_ids"] = [bid for bid in _spec_hero_ids(spec, "choose_hero_ids")
                                if bid in heroes]
        p["choose_all_five_star"] = bool(spec.get("choose_all_five_star", False))
        if p["choose_all_five_star"]:
            p["choose_hero_ids"] = sorted(h[1] for h in p["heroes"] if h[2] == 5)
        # Some native collaboration rows still point to another event's art.
        p["bg"] = str(spec.get("background") or p.get("bg") or "")
        p["activity_collaboration"] = bool(spec.get("collaboration", False))
        p["choose_hero_resource"] = str(spec.get("choose_hero_resource") or p.get("bg") or "")
        p["activity_detail"] = str(spec.get("detail") or "")
        p["name"] = str(spec.get("name") or p.get("name") or ("限定召唤 %d" % valid_up_ids[0]))
        p["limited_hero_pool"] = "".join("%d,0;" % bid for bid in p["activity_limited_ids"])
        p["activity_base_pool"] = base_pid
        for m in p.get("modules") or []:
            if m.get("type") == 3:
                m["n"] = len(p["heroes"])
    return c


def _apply_beginner_pool_views(c):
    """修正两个原生新手池的页面数据，不改保底或消耗规则。"""
    if not isinstance(c, dict):
        return c
    pools_map = c.get("pools") or {}
    recommended = pools_map.get(BEGINNER_RECOMMENDED_POOL_ID)
    if recommended:
        recommended["name"] = BEGINNER_RECOMMENDED_NAME
        recommended["bg"] = BEGINNER_RECOMMENDED_BG

        # 29135 原生表里的五名英雄是活动展示/UP 名单，不是完整抽取池。
        # 把这五名直接写进 heroes 会删掉全部 2★/3★ 候选，品质概率随后只在
        # 4★/5★ 间归一化，实机十连就会反复出现三个四星。新手推荐召唤使用
        # 普通英灵召唤资源，因此实际候选和品质概率都继承 pool 2；页面展示
        # 仍由 limited_hero_pool/display_up_ids 控制，二者不能再混用。
        normal = pools_map.get(2)
        if normal and normal.get("heroes"):
            roster = {int(hero[1]): tuple(hero) for hero in normal["heroes"]}
            # 哈苏/特薇拉必须留在五星层，即使以后普通池名单发生变化。
            for hero in BEGINNER_RECOMMENDED_HEROES:
                roster[int(hero[1])] = tuple(hero)
            recommended["heroes"] = sorted(
                roster.values(), key=lambda hero: (-int(hero[2]), int(hero[1])))
            recommended["activity_base_pool"] = int(normal["id"])
        recommended["ups"] = list(BEGINNER_RECOMMENDED_HEROES[:2])
        recommended["activity_up_ids"] = list(BEGINNER_RECOMMENDED_UP_IDS)
        recommended["activity_up_share"] = 0.5
        recommended["display_up_ids"] = list(BEGINNER_RECOMMENDED_DISPLAY_IDS)
        recommended["limited_hero_pool"] = "".join(
            "%d,0;" % hero[1] for hero in BEGINNER_RECOMMENDED_HEROES)
        for module in recommended.get("modules") or []:
            if module.get("type") == 3:
                module["n"] = len(BEGINNER_RECOMMENDED_HEROES)

    sacred = pools_map.get(BEGINNER_SACRED_POOL_ID)
    if sacred:
        sacred["name"] = "新手神圣召唤"
        sacred["bg"] = "Panel_LotteryFaction_LimitUp_newbie"
    return c


def _apply_all_five_pool(c):
    """合成池 99001：全服可发放 5★ 同池，候选在抽取时按账号未拥有过滤。"""
    if not isinstance(c, dict):
        return c
    import hero_roster
    item = gamedata_items_cache()
    heroes = []
    seen = set()
    for bid in hero_roster.roster_base_ids():
        bid = int(bid)
        if bid in seen or not hero_roster.grantable(bid) or _hero_quality(bid) != 5:
            continue
        seen.add(bid)
        heroes.append((bid + HERO_ITEM_OFFSET, bid, 5, 1))
    if not heroes:
        return c
    heroes.sort(key=lambda h: (h[1] in _limited_hero_ids(), h[1]))
    base = c["pools"].get(40001) or {}
    p = dict(base)
    p.update({
        "id": ALL_FIVE_STAR_POOL_ID, "name": "全五星召唤",
        "display_index": 999, "display_weight": 5,
        "bg": "Panel_LotteryFaction_LimitUp_Anora",   # CG #13 = card_bg_20240517
        "video": "", "heroes": heroes, "ups": [],
        "activity_up_ids": [], "activity_limited_ids": [],
        "choose_hero_ids": [], "limited_hero_pool": "",
        "limited_quality_pool": "", "pool_type": [],
        "all_five_star": True,
        "modules": [{"type": 1, "index": 1, "group": [], "n": 0},
                    {"type": 3, "index": 2, "group": [], "n": len(heroes)}],
    })
    c["pools"][ALL_FIVE_STAR_POOL_ID] = p
    return c


def _apply_pool_views(c):
    """统一应用不写入派生缓存的主池视图变换。"""
    c = _apply_limited_pool_views(_apply_roster_expansion(_apply_merges(c)))
    c = _apply_all_five_pool(c)
    return _apply_beginner_pool_views(c)


def pools():
    return cfg()["pools"]


def summon_config():
    """CommonConfig 里的召唤相关键（原样字符串，未解析）。

    这是**第二真值源**：客户端的动态掉率关闭标志（`vSummonDynamicDropRate`="0"）、
    softId 井阈值（`vSummonGuaranteedNum`="13,200;101,20;201,150,200;"）、
    软保底重置（`vSummonSoftIdReset`="13,70,200;…"）、UP 公示（`Redfraction`="0.09%;…"）
    都在这里。本阶段**只透出、不消费** —— 因为「池 → softId」的绑定客户端没有列引用
    （见 阶段479 文档 §6）。要按 softId 精细做保底，先解决这个映射。
    """
    return dict(cfg().get("summon_cfg") or {})


def pool(pid):
    return cfg()["pools"].get(int(pid))


def pool_list():
    """客户端/面板用的卡池列表：按 m_DisplayIndex 排，带英雄数、品质分布、消耗。"""
    out = []
    for p in sorted(pools().values(), key=lambda x: (x["display_index"], x["id"])):
        dist = {}
        for _iid, _bid, q, _w in p["heroes"]:
            dist[q] = dist.get(q, 0) + 1
        out.append({
            "id": p["id"], "name": p["name"], "index": p["display_index"],
            "weight": p["display_weight"], "type": p["pool_type"],
            "cost": p["cost"], "cost2": p["cost2"], "currency": p["currency"],
            "qualityShow": p["quality_show"], "heroCount": len(p["heroes"]),
            "upCount": len(effective_up_ids(p)),
            "upHeroes": list(effective_up_ids(p)),
            "qualityDist": dist,
            "rateShow": p["rate_show_method"], "bg": p["bg"],
            "limited": p["limited_quality_pool"],
        })
    return out


# ================================================================
# 一·五、限时召唤活动（外置配置，改日期/活动键无需改代码）
# ================================================================
_EVENTS_CACHE = None
_EVENTS_MTIME = None


def event_config(force=False):
    """读取 gacha_events.json；按 mtime 热更新，配置损坏时安全回落为空活动。"""
    global _EVENTS_CACHE, _EVENTS_MTIME
    try:
        mt = os.path.getmtime(EVENTS_PATH)
    except OSError:
        mt = None
    if not force and _EVENTS_CACHE is not None and mt == _EVENTS_MTIME:
        return _EVENTS_CACHE
    data = {}
    if mt is not None:
        try:
            data = json.load(io.open(EVENTS_PATH, encoding="utf-8"))
            if not isinstance(data, dict):
                data = {}
        except Exception as e:  # noqa: BLE001
            print("[gacha] 活动配置读取失败: %r" % (e,), file=sys.stderr)
            data = {}
    _EVENTS_CACHE, _EVENTS_MTIME = data, mt
    return data


def _spec_hero_ids(spec, plural_key, legacy_key=None):
    """读取活动里的英雄 ID 列表，兼容旧的单值 hero_id 和 itemId 写法。"""
    raw = spec.get(plural_key) if isinstance(spec, dict) else None
    if raw is None and legacy_key:
        raw = spec.get(legacy_key)
    if raw is None:
        return []
    if not isinstance(raw, (list, tuple, set)):
        raw = [raw]
    out = []
    for value in raw:
        bid = normalize_hero_id(value)
        if bid and bid not in out:
            out.append(bid)
    return out


def _rotation_rows():
    """返回全部轮换规格；这些池都要先构造，但每天只开放每组的一项。"""
    rotation = event_config().get("rotation") or {}
    groups = rotation.get("groups") or {}
    out = []
    if not isinstance(groups, dict):
        return out
    for group, rows in groups.items():
        for row in rows or []:
            if isinstance(row, dict):
                item = dict(row)
                item["rotation_group"] = str(group)
                out.append(item)
    return out


def _rotation_window(now=None):
    """北京时间当日 [开始, 结束)；活动倒计时随自然日真实推进。"""
    rotation = event_config().get("rotation") or {}
    offset = int(rotation.get("timezone_offset_hours", 8) or 8)
    tz = datetime.timezone(datetime.timedelta(hours=offset))
    current = datetime.datetime.fromtimestamp(int(now or time.time()), tz)
    start = current.replace(hour=0, minute=0, second=0, microsecond=0)
    return current.date(), int(start.timestamp()), int((start + datetime.timedelta(days=1)).timestamp())


def active_rotation_pool_specs(now=None):
    """按北京时间选择每日轮换池，并支持精确计时的临时轮换窗口。"""
    rotation = event_config().get("rotation") or {}
    if not bool(rotation.get("enabled", True)):
        return {}
    groups = rotation.get("groups") or {}
    if not isinstance(groups, dict):
        return {}
    now_ts = int(time.time() if now is None else now)
    today, day_begin, day_end = _rotation_window(now_ts)
    try:
        anchor = datetime.date.fromisoformat(str(rotation.get("anchor_date") or today.isoformat()))
    except ValueError:
        anchor = today
    day_index = (today - anchor).days
    timed = {}
    for window in rotation.get("timed_overrides") or []:
        if not isinstance(window, dict):
            continue
        window_begin = _event_time(window.get("begin"), 0)
        window_end = _event_time(window.get("end"), 0)
        targets = window.get("groups") or {}
        if not (window_begin <= now_ts < window_end) or not isinstance(targets, dict):
            continue
        for group, target in targets.items():
            timed[str(group)] = (target, window_begin, window_end,
                                 str(window.get("event_key") or "timed-%d" % window_begin))
    out = {}
    for group, rows in groups.items():
        enabled = [dict(r) for r in (rows or [])
                   if isinstance(r, dict) and bool(r.get("enabled", True))
                   and _event_time(r.get("rotation_begin"), 0) <= now_ts]
        if not enabled:
            continue
        row = enabled[day_index % len(enabled)]
        begin, end = day_begin, day_end
        event_key = "%s-%s" % (group, today)
        # A dated test override replaces only this group's selection and expires
        # at midnight; it cannot open an unconfigured pool or alter the cycle.
        overrides = rotation.get("date_overrides") or {}
        override = (overrides.get(today.isoformat()) or {}) if isinstance(overrides, dict) else {}
        target = override.get(str(group)) if isinstance(override, dict) else None
        if target is not None:
            row = next((candidate for candidate in enabled
                        if str(candidate.get("pool_id")) == str(target)), row)
        window = timed.get(str(group))
        if window is not None:
            target, begin, end, event_key = window
            row = next((candidate for candidate in enabled
                        if str(candidate.get("pool_id")) == str(target)), row)
        try:
            pid = int(row.get("pool_id") or 0)
        except (TypeError, ValueError):
            continue
        if not pid:
            continue
        begin = max(begin, _event_time(row.get("rotation_begin"), 0))
        row.update({"pool_id": pid, "kind": "limited", "rotation_group": str(group),
                    "begin": begin, "end": end, "event_key": event_key})
        out[pid] = row
    return out


def _limited_pool_specs():
    """限定池规格：内置已确认模板，并允许活动 JSON 新增或覆盖。"""
    specs = {int(pid): dict(row) for pid, row in BUILTIN_LIMITED_POOL_SPECS.items()}
    for row in list(event_config().get("limited_pools") or []) + _rotation_rows():
        if not isinstance(row, dict):
            continue
        try:
            pid = int(row.get("pool_id") or 0)
            base_pid = int(row.get("base_pool_id") or 0)
        except (TypeError, ValueError):
            continue
        up_ids = _spec_hero_ids(row, "up_hero_ids", "hero_id")
        if not pid or not up_ids or not base_pid:
            continue
        merged = dict(specs.get(pid) or {})
        merged.update(row)
        merged.update({"pool_id": pid, "hero_id": up_ids[0],
                       "up_hero_ids": up_ids, "base_pool_id": base_pid})
        specs[pid] = merged
    return specs


def _limited_hero_ids():
    """所有已知限定英雄；常驻池扩容与限定池构造共用这一份名单。"""
    out = set(BUILTIN_LIMITED_HERO_IDS)
    for row in _limited_pool_specs().values():
        out.update(_spec_hero_ids(row, "limited_hero_ids", "hero_id"))
    return out


def _event_time(value, default=0):
    if value is None or value == "":
        return int(default or 0)
    if isinstance(value, (int, float)):
        return int(value)
    try:
        return int(datetime.datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp())
    except (TypeError, ValueError, OverflowError):
        return int(default or 0)


def beginner_pool_state(now=None, persist=True):
    """返回新手双池状态，并在新档第一次加载时立即创建。

    客户端只在登录初始化时接收完整的 ``mLotteryNum``。如果等到 N1-9
    通关后才创建 29135/39002，即使服务端再推活动表，客户端也不会在当前
    会话新增这两个池。现在让双池随新档首次登录一起写入并下发；召唤入口
    和 N1-9 后的强制教程仍由客户端原有功能解锁/引导配置控制。

    老档缺少这条记录时仍从当前时刻开始计算 48 小时，避免补池后立即过期。
    两个池共用同一条持久化时间窗。
    """
    now = int(now or time.time())

    events = state().setdefault("events", {})
    rec = events.get("beginnerPools")
    changed = False
    if not isinstance(rec, dict):
        rec = {
            "schemaVersion": 2,
            "unlockAt": now,
            "endAt": now + BEGINNER_DURATION,
            "freeUsed": False,
            "sacredUsed": False,
            "recommendedFirstUsed": False,
            "recommendedHeroUid": 0,
        }
        events["beginnerPools"] = rec
        changed = True
    else:
        unlock_at = _event_time(rec.get("unlockAt"), 0)
        end_at = _event_time(rec.get("endAt"), 0)
        if unlock_at <= 0 or end_at <= unlock_at:
            unlock_at = now
            end_at = now + BEGINNER_DURATION
            rec["unlockAt"] = unlock_at
            rec["endAt"] = end_at
            changed = True
        if int(rec.get("schemaVersion") or 0) != 2:
            rec["schemaVersion"] = 2
            changed = True
        for key in ("freeUsed", "sacredUsed", "recommendedFirstUsed"):
            value = bool(rec.get(key, False))
            if rec.get(key) is not value:
                rec[key] = value
                changed = True
        hero_uid = max(0, int(rec.get("recommendedHeroUid") or 0))
        if rec.get("recommendedHeroUid") != hero_uid:
            rec["recommendedHeroUid"] = hero_uid
            changed = True
    if changed and persist:
        try:
            import gamedata
            gamedata.flush()
        except Exception:  # noqa: BLE001
            pass
    return rec


def beginner_pool_status(pool_id, now=None):
    """新手池开放状态；返回 None 表示不是新手池。"""
    pid = int(pool_id)
    if pid not in BEGINNER_POOL_IDS:
        return None
    now = int(now or time.time())
    rec = beginner_pool_state(now)
    begin = _event_time(rec.get("unlockAt"), 0)
    end = _event_time(rec.get("endAt"), 0)
    available = begin <= now < end
    return {
        "configured": True,
        "available": available,
        "reason": "" if available else "新手召唤活动已结束",
        "begin": begin,
        "end": end,
        "event": {"kind": "beginner", "pool_id": pid,
                  "begin": begin, "end": end},
    }


def active_beginner_pool_ids(now=None):
    """当前应追加到活动列表的原生新手池，不会替换任何已有池。"""
    return [pid for pid in BEGINNER_POOL_IDS
            if beginner_pool_status(pid, now).get("available")]


def pool_event(pool_id, now=None):
    """返回某池的活动配置；普通常驻池返回 None。"""
    pid = int(pool_id)
    beginner = beginner_pool_status(pid, now)
    if beginner is not None:
        return dict(beginner["event"])
    cfg0 = event_config()
    extra = cfg0.get("extra_legendary") or {}
    if int(extra.get("pool_id") or 0) == pid:
        out = dict(extra)
        out["kind"] = "extra_legendary"
        return out
    # An independent fixed event keeps its own deadline even when the daily
    # rotation selects the same pool ID. After expiry, rotation works as before.
    now_ts = int(time.time() if now is None else now)
    for row in cfg0.get("limited_pools") or []:
        if (isinstance(row, dict) and int(row.get("pool_id") or 0) == pid
                and bool(row.get("enabled", True))
                and _event_time(row.get("begin"), 0) <= now_ts
                < _event_time(row.get("end"), 0)):
            return dict(row, kind="limited")
    active = active_rotation_pool_specs(now)
    if pid in active:
        return dict(active[pid])
    for row in cfg0.get("limited_pools") or []:
        if isinstance(row, dict) and int(row.get("pool_id") or 0) == pid:
            out = dict(row)
            out["kind"] = "limited"
            return out
    for row in _rotation_rows():
        if int(row.get("pool_id") or 0) == pid:
            out = dict(row)
            out.update({"kind": "limited", "rotation_inactive": True})
            return out
    return None


def _account_created_ts():
    try:
        raw = ((_doc().get("meta") or {}).get("created_at")
               or _doc().get("created_at"))
        return _event_time(raw, 0)
    except Exception:  # noqa: BLE001
        return 0


def pool_activity_status(pool_id, now=None):
    """活动池开放状态。常驻池永远可用；活动池同时检查日期、N1-9 和账号天数。"""
    import gacha_preview
    preview = gacha_preview.status(pool_id, now)
    if preview is not None:
        return preview
    beginner = beginner_pool_status(pool_id, now)
    if beginner is not None:
        return beginner
    evt = pool_event(pool_id, now)
    if evt is None:
        return {"configured": False, "available": True, "reason": ""}
    now = int(now or time.time())
    begin = _event_time(evt.get("begin"), 0)
    end = _event_time(evt.get("end"), 2 ** 31 - 1)
    status = {"configured": True, "available": False, "reason": "",
              "begin": begin, "end": end, "event": evt}
    if evt.get("rotation_inactive"):
        status["reason"] = "该限定召唤今日未开放"
        return status
    if not bool(evt.get("enabled", True)):
        status["reason"] = "活动未开启"
        return status
    if now < begin or now >= end:
        status["reason"] = "活动不在开放时间内"
        return status
    min_stage = int(evt.get("min_stage") or 0)
    if min_stage:
        try:
            import gamedata
            if int(gamedata.stage_score(min_stage) or 0) <= 0:
                status["reason"] = "需先通关普通战役 N1-9"
                return status
        except Exception:  # noqa: BLE001
            status["reason"] = "未能确认战役进度"
            return status
    min_days = max(0, int(evt.get("min_account_days") or 0))
    created = _account_created_ts()
    if min_days and (not created or now - created < min_days * 86400):
        status["reason"] = "账号注册需满 %d 天" % min_days
        return status
    status["available"] = True
    return status


def pool_activity_available(pool_id, now=None):
    st = pool_activity_status(pool_id, now)
    return bool(st["available"]), st.get("reason") or ""


# ================================================================
# 二、概率层
# ================================================================
DEFAULT_RATES = {
    "comment": "品质 -> 权重（同池内按 m_Qualityshow 过滤后归一化）。"
               "客户端配置里没有基础概率（LotteryRate 是 0 行空表且 Lua 零消费），"
               "这是私服自定值，可改。默认取「千分比」量纲：25/75/300/600 = "
               "2.5% / 7.5% / 30% / 60%（与游戏里唯一带概率语义的表 "
               "SoldierProbabilityDetail 的 5/10/30/45 同量纲；5★=2.5% 时 "
               "200 抽不出 5★ 的概率约 0.6%，与 200/250 抽的「井」自洽）。",
    "tiers": {"5": 25, "4": 75, "3": 300, "2": 600},
    "comment_heroweight": "设 WOR_GACHA_MODEL=heroweight 则改用卡池英雄权重的品质汇总"
                          "（池 1 = 5★27.10%/4★70.51%/3★2.33%/2★0.06% —— 注意那是"
                          "**品质内权重占比**，不是出货率，仅供对照）",
}
_RATES = None


def rates():
    global _RATES
    if _RATES is not None:
        return _RATES
    d = copy.deepcopy(DEFAULT_RATES)
    if os.path.exists(RATES_PATH):
        try:
            got = json.load(io.open(RATES_PATH, encoding="utf-8"))
            if isinstance(got.get("tiers"), dict):
                d["tiers"] = {str(k): int(v) for k, v in got["tiers"].items()}
            # 按池覆盖的品质权重（阶段5xx 官服概率修复）：
            #   {"pools": {"1": {"5":50,...}, "30": {...}}} —— 缺省回落到 tiers。
            if isinstance(got.get("pools"), dict):
                d["pools"] = {str(k): {str(q): int(v) for q, v in v.items()}
                              for k, v in got["pools"].items() if isinstance(v, dict)}
        except Exception as e:  # noqa: BLE001
            print("[gacha] gacha_rates.json 读取失败，用默认: %r" % (e,), file=sys.stderr)
    else:
        try:
            io.open(RATES_PATH, "w", encoding="utf-8").write(
                json.dumps(d, ensure_ascii=False, indent=1))
        except Exception:  # noqa: BLE001
            pass
    _RATES = d
    return _RATES


def set_rates(tiers):
    """GM 面板改概率用：写盘 + 清缓存。tiers = {品质: 权重}。"""
    global _RATES
    d = copy.deepcopy(rates())
    d["tiers"] = {str(int(k)): int(v) for k, v in tiers.items()}
    io.open(RATES_PATH, "w", encoding="utf-8").write(
        json.dumps(d, ensure_ascii=False, indent=1))
    _RATES = None
    return rates()


def model():
    return os.environ.get("WOR_GACHA_MODEL", "default").lower()


def pool_tier_weights(p):
    """池子 → 品质权重 {品质: 权重}（已按池可用品质过滤，并归一化前的原始值）。

    阶段5xx：支持 gacha_rates.json 的按池覆盖（"pools": {池id: {品质: 权重}}），
    覆盖优先于全局 tiers —— 这样英灵/神圣/远古三类池可以各自对齐官服概率。
    """
    have = {}
    for _iid, _bid, q, _w in p["heroes"]:
        have[q] = have.get(q, 0) + 1
    if not have:
        return {}
    if model() == "heroweight":
        w = {}
        for _iid, _bid, q, wt in p["heroes"]:
            w[q] = w.get(q, 0) + wt
        return w
    r = rates()
    pool_rates = r.get("pools") or {}
    over = (pool_rates.get(str(p["id"])) or pool_rates.get(p["id"]) or {})
    # Limited/rotation pools are views over a normal summon pool.  Inherit the
    # base pool's quality rates unless this event explicitly overrides them;
    # otherwise filtering one limited hero into the roster changes both the
    # displayed rate and the real draw rate (for example 49067 became 0.9434%
    # instead of the ancient pool's 0.5%).
    if not over:
        base_pid = int(p.get("activity_base_pool") or 0)
        over = (pool_rates.get(str(base_pid)) or pool_rates.get(base_pid) or {})
    base = {int(k): int(v) for k, v in (over if over else r["tiers"]).items()}
    out = {}
    for q in have:
        out[q] = max(1, base.get(q, 0))     # 该品质没配概率时给 1，避免整池抽不出来
    return out


def pool_probabilities(p):
    """面板/展示用：品质概率 + 单英雄概率（百分比，保留 4 位）。"""
    tw = pool_tier_weights(p)
    tot = sum(tw.values()) or 1
    tiers = {str(q): round(100.0 * w / tot, 4) for q, w in sorted(tw.items(), reverse=True)}
    heroes = []
    by_q = {}
    for h, effective_weight in _tier_candidates_by_quality(p):
        iid, bid, q, _source_weight = h
        by_q.setdefault(q, []).append((iid, bid, effective_weight))
    for q, lst in by_q.items():
        sw = sum(x[2] for x in lst) or 1
        tq = tiers.get(str(q), 0.0)
        for iid, bid, w in lst:
            heroes.append({"itemId": iid, "baseId": bid, "quality": q, "weight": w,
                           "prob": round(tq * w / sw, 6)})
    heroes.sort(key=lambda x: (-x["quality"], -x["prob"]))
    return {"tiers": tiers, "heroes": heroes, "model": model()}


def _pick_weighted(pairs):
    """pairs = [(key, weight)]；权重全 0 时退化成均匀。空表返回 None。"""
    if not pairs:
        return None
    tot = sum(max(0, int(w)) for _k, w in pairs)
    if tot <= 0:
        return pairs[random.randrange(len(pairs))][0]
    r = random.uniform(0, tot)
    acc = 0.0
    for k, w in pairs:
        acc += max(0, int(w))
        if r <= acc:
            return k
    return pairs[-1][0]


# ================================================================
# 三、保底规则（阶段5xx 起按官服 CommonConfig 真值逐家族对齐；策略集中在这里，便于 GM 调）
# ================================================================
# ★ 阶段5xx-fix：`WOR_GACHA_DEBUG=1` 时每抽都在 stderr 打一行「本池进度」。
#   排查「保底进度不显示」时服务器窗口直接能看到 since5 / iID / iNum，
#   不用去翻 play.log 的十六进制。
DEBUG_DRAW = os.environ.get("WOR_GACHA_DEBUG") == "1"

PITY_TEN = 10        # 十连内必出一个 judge 品质（LotteryRateSet.m_FinishJudgeQuality=5）
PITY_TEN_QUALITY = 5
PITY_MUST = 250      # GuaranteeId=24/27..31/34/35: m_GuaranteeTime=250 m_iMustGetHeroId=指定

# 官服 CommonConfig（1.6.46 解包）：
#   vSummonGuaranteedNum = '13,200;101,20;201,150,200;'
#   vSummonSoftIdReset   = '13,70,200;101,0,20;201,110,200;'
# softId 13 = 英灵系（2xxxx + 常驻池 1/2）：硬保底 200，软保底自 70 起；
# softId 101 = 神圣系（3xxxx + 池 30）：硬保底 20（十连判定仍按 10）；
# softId 201 = 远古系（4xxxx + 池 40001）：硬保底 200，软保底自 110 起。
# 旧版私服全局 hard=90/160/250 是自定手感值，与官服不一致（用户报「概率不对」的点之一）。
PITY_FAMILY = {
    13: {"soft": 70, "hard": 200},
    101: {"soft": 0, "hard": 20},
    201: {"soft": 110, "hard": 200},
}


def _soft_id_for(pid):
    """池 → softId 族。常驻池特判：1/2→13 英灵、30→101 神圣、40001→201 远古；
    其余按 id 前缀：2xxxx→13、3xxxx→101、4xxxx→201；未知回落 13。"""
    pid = int(pid)
    if pid in (1, 2):
        return 13
    if pid == 30:
        return 101
    if pid == 40001:
        return 201
    s = str(pid)
    if s.startswith("2"):
        return 13
    if s.startswith("3"):
        return 101
    if s.startswith("4"):
        return 201
    return 13


def _pity_hard(pool_id):
    """池的硬保底抽数（家族真值；WOR_GACHA_PITY_HARD_<softId> 可整族覆盖排障）。"""
    fam = _soft_id_for(pool_id)
    default = PITY_FAMILY.get(fam, {"hard": 200})["hard"]
    return int(os.environ.get("WOR_GACHA_PITY_HARD_%d" % fam, str(default)) or default)


def _pity_soft(pool_id):
    """池的软保底起始抽数（0 = 无软保底）。"""
    fam = _soft_id_for(pool_id)
    return int(PITY_FAMILY.get(fam, {"soft": 0})["soft"])


# ★ 阶段5xx：远古池（softId 201）双档保底 —— 客户端界面两行真值：
#   「150 抽内必得传说英雄」（普通传说） + 「200 抽内必得传说领主英雄」。
def _pity_legend(pool_id):
    """远古系(201)：150 抽必得传说（任意 5★）；其他家族无此档。"""
    return 150 if _soft_id_for(pool_id) == 201 else 0


def _pity_lord(pool_id):
    """远古系(201)：200 抽必得传说领主（m_FactionKing=1 的 5★）。"""
    return 200 if _soft_id_for(pool_id) == 201 else 0


_LORD_IDS = None


def _lord_ids():
    """全英雄领主 id 集（Unit.m_FactionKing != 0 = 阵营领主；值为阵营 id 101..109+）。
    惰性加载一次。
    数据源：先走 delim 默认（集成式启动器若设了 WOR_DOCS 即命中），
    取不到再兜底到游戏根目录下的解包真源 `_docs\\muf`（1.6.39）。"""
    global _LORD_IDS
    if _LORD_IDS is None:
        s = set()
        try:
            import delim
            sources = [delim.load_table("Unit")]
            root_docs = os.path.join(os.path.dirname(os.path.dirname(HERE)), "_docs", "muf")
            if os.path.isdir(root_docs):
                try:
                    sources.append(delim.load_table("Unit", cache=root_docs))
                except Exception:  # noqa: BLE001
                    pass
            for t in sources:
                for r in (t.get("rows") or []):
                    if int(r.get("m_FactionKing") or 0) != 0:
                        s.add(int(r.get("m_ID") or 0))
        except Exception:  # noqa: BLE001
            pass
        _LORD_IDS = s
    return _LORD_IDS


def _pick_lord(p):
    """池内领主 5★ 选一个；池里没有领主就退到任意 5★。"""
    lords = [h for h in p["heroes"] if h[2] >= 5 and h[1] in _lord_ids()]
    lst = lords or [h for h in p["heroes"] if h[2] >= 5]
    scoped = _global54.candidates(sys.modules[__name__], p, 5)
    if scoped is not None:
        have = {int(h[1]) for h in lst}
        return _pick_weighted([(h, w) for h, w in scoped if int(h[1]) in have])
    if not lst:
        return None
    if equal_hero_odds():
        return _pick_weighted([(h, 1) for h in lst])
    return _pick_weighted([(h, max(1, h[3])) for h in lst])


def pity_cfg():
    """允许环境变量覆盖（排障/调手感用）。
    hard 这里只是「未知家族的兜底」；真实池走 _pity_hard() 的家族值。

    ★ 阶段5xx：`ten`（十连内必出 judge 品质）与 `must`（250 指定井）**默认关闭**：
      官服 LotteryJudge 的「十连惊喜英灵」只挂在惊喜英灵池（且惊喜英雄在
      1.6.39 老客户端无 Growing 数据），标准池（英灵/天降/神圣/远古）没有
      「十连必出 5★」，也没有 250 指定井（保底表里 250/200 井全部指向
      1.6.40+ 新英雄）。要恢复旧私服手感可设 WOR_GACHA_PITY_TEN=10 /
      WOR_GACHA_PITY_MUST=250。
    """
    ten = int(os.environ.get("WOR_GACHA_PITY_TEN", "0") or 0)
    hard = int(os.environ.get("WOR_GACHA_PITY_HARD", "200") or 200)
    must = int(os.environ.get("WOR_GACHA_PITY_MUST", "0") or 0)
    return {"ten": ten, "ten_quality": int(os.environ.get("WOR_GACHA_TEN_Q",
                                                          str(PITY_TEN_QUALITY))),
            "hard": hard, "must": must,
            "charge": os.environ.get("WOR_GACHA_COST", "1") == "1",
            "strict": os.environ.get("WOR_GACHA_STRICT", "0") == "1"}


def _soft_boosted_tiers(p, since5):
    """软保底：默认关闭（官服 vSummonDynamicDropRate='0'，无动态掉率，
    标准池基础概率恒定）。仅排障开关 WOR_GACHA_SOFT_BOOST=1 时，
    超过起始抽数后 5★ 权重随抽数线性抬升（硬保底兜底）。
    只影响抽卡判定，不影响面板显示的「基础概率」。"""
    tw = pool_tier_weights(p)
    if not tw:
        return tw
    if os.environ.get("WOR_GACHA_SOFT_BOOST", "0") == "1":
        soft = _pity_soft(p["id"])
        hard = _pity_hard(p["id"])
        if soft and hard > soft and since5 > soft and since5 < hard:
            progress = (since5 - soft) / float(hard - soft)
            tw = dict(tw)
            tw[5] = int(tw.get(5, 0) * (1 + 4 * progress)) or 1
    return tw


# ================================================================
# 四、状态层（落档：gamedata 的 player doc 里 key="gacha"）
# ================================================================
def _blank_state():
    return {
        "total": 0,
        "pools": {},          # poolId -> {num, since5, since_ten, maxStar, up, awake}
        "pityFamilies": {},   # softId -> {since5,sinceLord}，同类活动池真正共享保底
        "events": {},         # 限时机制领取状态（按固定 event_key 持久化）
        "awake": {},          # groupId -> 分数
        "cum": {"lastId": 0},
        "soldier": {"num": 0, "lastCumId": 0},
        "records": [],        # [{baseId,itemId,poolId,q,t}]
        "history": [],        # [{t,poolId,count,ids}] 面板用
        "merged_from": {},    # 阶段485：被合并池 -> 迁移时间（幂等标记）
        "freeSummon": {},     # 阶段496：poolId -> {day:"YYYY-MM-DD", used:N} 新手每日免费
    }


def _doc():
    import gamedata
    return gamedata.doc()


def state():
    """取（必要时初始化）抽卡状态。任何一张旧档都能被补齐，不抛异常。"""
    d = _doc()
    st = d.get("gacha")
    if not isinstance(st, dict):
        st = _blank_state()
        d["gacha"] = st
    base = _blank_state()
    for k, v in base.items():
        if k not in st:
            st[k] = v
    if not isinstance(st.get("pools"), dict):
        st["pools"] = {}
    if not isinstance(st.get("records"), list):
        st["records"] = []
    if not isinstance(st.get("history"), list):
        st["history"] = []
    _migrate_merged_state(st)
    _migrate_pity_families(st)
    return st


def _migrate_merged_state(st):
    """把「被合并池」的历史计数并进宿主池（阶段485，幂等）。

    为什么必须做：合并只影响**配置视图**，玩家存档里可能早就按旧池 id
    记了 num/since5/maxStar（比如在惊喜召唤抽了 80 抽没出 5★）。
    不迁移的话，合并后那份保底进度会挂在一个不存在的池上，玩家看到的
    「还差 N 抽」直接归零 —— 这在数值上是**吃掉玩家保底**。

    迁移规则（都是保守方向）：
      · num     相加（总抽数，只增不减）
      · since5  **取大**（离硬保底更近的那份保留；保底只会提前，不会推迟）
      · maxStar 取大
      · since_ten 取大
      · up      宿主没有才继承
    迁移完打标记，重复调用不再动。
    """
    if not merge_enabled():
        return st
    done = st.setdefault("merged_from", {})
    if not isinstance(done, dict):
        done = st["merged_from"] = {}
    pm = st.get("pools")
    if not isinstance(pm, dict):
        return st
    for src, dst in MERGE_POOLS.items():
        src, dst = str(int(src)), str(int(dst))
        if src in done or src not in pm:
            continue
        old = pm.pop(src) or {}
        cur = pm.setdefault(dst, {"num": 0, "since5": 0, "since_ten": 0,
                                  "sinceLord": 0,
                                  "maxStar": 0, "up": 0, "awake": 0})
        cur["num"] = int(cur.get("num") or 0) + int(old.get("num") or 0)
        for k in ("since5", "since_ten", "sinceLord", "maxStar", "awake"):
            cur[k] = max(int(cur.get(k) or 0), int(old.get(k) or 0))
        if not int(cur.get("up") or 0):
            cur["up"] = int(old.get("up") or 0)
        # 记录/历史里的 poolId 也改到宿主池：旧 id 合并后在配置里已不存在，
        #   留着会让 GM 面板/记录页按一个查不到的池去取名（显示空白）。
        for r in st.get("records") or []:
            if isinstance(r, dict) and str(r.get("poolId")) == src:
                r["poolId"] = int(dst)
        for h in st.get("history") or []:
            if isinstance(h, dict) and str(h.get("poolId")) == src:
                h["poolId"] = int(dst)
        done[src] = int(time.time())
    return st


def _migrate_pity_families(st):
    """旧档迁移：同一 softId 各池保底取最大值，保证活动池切换不吃进度。"""
    fams = st.setdefault("pityFamilies", {})
    if not isinstance(fams, dict):
        fams = st["pityFamilies"] = {}
    if not isinstance(st.get("events"), dict):
        st["events"] = {}
    pm = st.get("pools") or {}
    for fam in PITY_FAMILY:
        key = str(int(fam))
        fs = fams.get(key)
        if not isinstance(fs, dict):
            fs = fams[key] = {"since5": 0, "sinceLord": 0}
        if fs.get("migratedAt"):
            fs.setdefault("since5", 0)
            fs.setdefault("sinceLord", 0)
            continue
        same = [v for k, v in pm.items()
                if isinstance(v, dict) and _soft_id_for(int(k)) == int(fam)]
        fs["since5"] = max([int(v.get("since5") or 0) for v in same] +
                           [int(fs.get("since5") or 0)])
        fs["sinceLord"] = max([int(v.get("sinceLord") or 0) for v in same] +
                              [int(fs.get("sinceLord") or 0)])
        fs["migratedAt"] = int(time.time())
    return st


def pity_family_state(pid):
    st = state()
    fam = str(int(_soft_id_for(pid)))
    fs = st["pityFamilies"].setdefault(
        fam, {"since5": 0, "sinceLord": 0, "migratedAt": int(time.time())})
    fs.setdefault("since5", 0)
    fs.setdefault("sinceLord", 0)
    return fs


def pool_state(pid):
    st = state()
    ps = st["pools"].setdefault(str(int(pid)),
                                {"num": 0, "since5": 0, "since_ten": 0,
                                 "sinceLord": 0,
                                 "maxStar": 0, "up": 0, "awake": 0})
    fs = pity_family_state(pid)
    # 保留旧字段供面板/旧脚本读取，但唯一真值已经迁到 pityFamilies。
    ps["since5"] = int(fs.get("since5") or 0)
    ps["sinceLord"] = int(fs.get("sinceLord") or 0)
    return ps


def limited_guarantee_spec(pid):
    """返回池的专属英雄保证配置；没有专属保证时返回 None。"""
    scoped = _global54.guarantee_spec(sys.modules[__name__], pid)
    if scoped is not None:
        return scoped
    spec = LIMITED_GUARANTEE_SPECS.get(int(pid or 0))
    return dict(spec) if spec else None


def _limited_draws_after_last_target(records, pid, hero_id):
    """返回最近一次目标英雄之后的同池抽数；记录里没有目标时返回 None。"""
    pid = int(pid or 0)
    hero_id = int(hero_id or 0)
    rows = list(records or [])
    last_target = -1
    for index, record in enumerate(rows):
        if not isinstance(record, dict):
            continue
        if (int(record.get("poolId") or 0) == pid
                and int(record.get("baseId") or 0) == hero_id):
            last_target = index
    if last_target < 0:
        return None
    return sum(
        1 for record in rows[last_target + 1:]
        if isinstance(record, dict) and int(record.get("poolId") or 0) == pid
    )


def limited_guarantee_snapshot(pid, ps=None):
    """专属保证状态，独立于 pityFamilies 的 150/200 等资源保底。

    专属保证从活动状态建立后独立计数，不能继承该池历史累计抽数。schemaVersion 1
    及更早的实现曾错误地把 ps.num 当作专属进度；未完成的旧状态在首次读取时归零，
    schemaVersion 2 又把已经获得目标英雄的状态永久锁在零。v3 从抽卡记录恢复目标
    英雄之后的真实抽数，并把专属保证改为可循环累计。
    """
    pid = int(pid or 0)
    spec = limited_guarantee_spec(pid)
    if not spec:
        return None
    if spec.get("global54"):
        return _global54.guarantee_snapshot(sys.modules[__name__], spec)
    if ps is None:
        ps = pool_state(pid)
    st = state()
    events = st.setdefault("events", {})
    root = events.setdefault("limitedGuarantee", {})
    key = str(pid)
    row = root.get(key)
    if not isinstance(row, dict):
        hero_id = int(spec["hero_id"])
        prior = next((r for r in reversed(st.get("records") or [])
                      if isinstance(r, dict)
                      and int(r.get("poolId") or 0) == pid
                      and int(r.get("baseId") or 0) == hero_id), None)
        row = {
            "poolId": pid,
            "heroId": hero_id,
            "count": 0,
            "claimed": bool(prior),
            "claimedAt": int(prior.get("t") or 0) if prior else 0,
            "schemaVersion": 3,
            "migratedAt": int(time.time()),
        }
        root[key] = row
    else:
        try:
            schema_version = int(row.get("schemaVersion") or 0)
        except (TypeError, ValueError):
            schema_version = 0
        if schema_version < 2:
            # v1 的 count 混入了启用本功能之前的历史总抽数，无法区分其中哪部分
            # 是真实专属进度。只重置尚未完成的计数；已完成标记必须保留。
            row["count"] = 0
            row["schemaVersion"] = 2
            row["migratedAt"] = int(time.time())
            schema_version = 2
        if schema_version < 3:
            # v2 把 claimed 当成永久完成开关，导致获得过目标英雄后所有新抽数都
            # 停在 0。优先从最近一次目标英雄之后的有序记录恢复真实进度。
            if bool(row.get("claimed")):
                recovered = _limited_draws_after_last_target(
                    st.get("records"), pid, int(spec["hero_id"]))
                if recovered is not None:
                    row["count"] = min(int(spec["count"]), int(recovered))
                    row["claimed"] = recovered == 0
            row["schemaVersion"] = 3
            row["cycleMigratedAt"] = int(time.time())
    row.setdefault("poolId", pid)
    row.setdefault("heroId", int(spec["hero_id"]))
    row.setdefault("count", 0)
    row.setdefault("claimed", False)
    row.setdefault("claimedAt", 0)
    row.setdefault("schemaVersion", 3)
    row["count"] = max(0, min(int(row.get("count") or 0), int(spec["count"])))
    return {
        "poolId": pid,
        "heroId": int(spec["hero_id"]),
        "name": str(spec.get("name") or spec["hero_id"]),
        "count": int(row["count"]),
        "maximum": int(spec["count"]),
        "claimed": bool(row.get("claimed")),
        "claimedAt": int(row.get("claimedAt") or 0),
        "_state": row,
    }


def limited_guarantee_remaining(limited):
    """Wire value used by fields that the client treats as remaining draws.

    The dedicated activity widget renders ``maximum - remaining``.  A target
    pull resets count to zero; following pulls immediately start a new cycle.
    """
    if limited and limited.get("once") and limited.get("claimed"):
        return 0
    if not limited:
        return 0
    maximum = max(0, int(limited.get("maximum") or 0))
    count = max(0, min(int(limited.get("count") or 0), maximum))
    return maximum - count


# ================================================================
# 四·五、新手每日免费召唤（StatusVar 10）
# ================================================================
# 【为什么要有这一层 —— 用户实测：「天降传说的免费抽数，用了之后还会继续免费」】
#
#   客户端判定「按钮该显示免费」是一条与**服务端存档无关**的本地链：
#
#     Form_Lottery:_RefreshFreeLottery（proto 64）
#       mtPlayerData:IsPlayerNew7dayPool(m_PoolId)   -> 本池是否在 FreeCrystalPool 名单里
#       mtPlayerData:LastFreeLottyIsNotToday()       -> 今天还没抽过免费
#
#     PlayerData:CanNew7dayFreeLotty（proto 166）
#       = IsPlayerNew7dayPool(pool) and ShowPlayerNew7days() > 0 and LastFreeLottyIsNotToday()
#
#     PlayerData:LastFreeLottyIsNotToday（proto 163）
#       = not mtTimeData:IsToday(GetNewRoleLastFreeSummonTimestamp())
#       ★ 时间戳来自 StatusVar[10]（StatusVarType_NewRoleLastFreeSummonTimestamp）
#       ★ GetStatusVar 缺省返回 0，IsToday(0) 恒 false ⇒ not false = true
#
#   ⇒ **服务端从没发过 StatusVar 10**，客户端永远认为「今天还没抽过免费」，
#      于是免费按钮永久亮着、点几次都免费。这就是那个 bug 的全部原因。
#
#   修法：抽卡时若客户端带了 bUseNewRoleFree（10701 tag3），就把
#   「今天已用掉免费」写进存档（按服务器本地日切），并推 20134 让客户端立刻变灰。
#   跨天自动复位 —— 判断用日期字符串，不靠定时器。
FREE_SUMMON_STATUS_VAR = 10          # StatusVarType_NewRoleLastFreeSummonTimestamp
PUSH_SET_STATUS_VAR = 20134          # Cmd_Push_SetStatusVar{iVarType, iValue}


def free_pool_ids():
    """FreeCrystalPool：新手免费召唤适用的池 id 集合。

    配置真值（muf CommonConfig）：`1;2;20001;20002;…` —— 第一段 `1` 是
    `FreeCrystalBegin` 的**天数区间起点**（`FreeCrystalBegin = 1;7`，即第 1~7 天），
    所以池名单要跳过开头的 `1;2` 两段非池数字。判断「像不像池 id」用
    `pool()` 能不能查到，比硬编码跳过更抗配置变化。
    """
    raw = ""
    try:
        import cfg469
        raw = str(cfg469.common_config("FreeCrystalPool") or "")
    except Exception:  # noqa: BLE001
        return set()
    out = set()
    for part in raw.split(";"):
        part = part.strip()
        if not part.isdigit():
            continue
        pid = int(part)
        if pool(pid) is not None:
            out.add(pid)
    return out


def _today():
    """服务器本地日切键（跨天复位靠它，不需要定时器）。"""
    return time.strftime("%Y-%m-%d", time.localtime())


def free_used_today(pool_id):
    """今天这个池的免费次数用掉了没有。"""
    if int(pool_id) == BEGINNER_RECOMMENDED_POOL_ID:
        rec = beginner_pool_state()
        return bool(rec and rec.get("freeUsed"))
    d = (_doc().get("gacha") or {}).get("freeSummon") or {}
    rec = d.get(str(int(pool_id))) or {}
    return str(rec.get("day") or "") == _today() and int(rec.get("used") or 0) > 0


def free_available(pool_id):
    """客户端会显示「免费」的充要条件（与 CanNew7dayFreeLotty 对齐）。"""
    if int(pool_id) == BEGINNER_RECOMMENDED_POOL_ID:
        status = beginner_pool_status(pool_id)
        rec = beginner_pool_state()
        return bool(status and status.get("available") and rec
                    and not rec.get("freeUsed"))
    return int(pool_id) in free_pool_ids() and not free_used_today(pool_id)


def mark_free_used(pool_id):
    """记一次免费已用。返回该池今天用掉的次数。"""
    if int(pool_id) == BEGINNER_RECOMMENDED_POOL_ID:
        rec = beginner_pool_state()
        if rec is None:
            return 0
        rec["freeUsed"] = True
        return 1
    st = state()
    bucket = st.setdefault("freeSummon", {})
    rec = bucket.setdefault(str(int(pool_id)), {"day": "", "used": 0})
    if str(rec.get("day") or "") != _today():
        rec["day"] = _today()
        rec["used"] = 0
    rec["used"] = int(rec.get("used") or 0) + 1
    return rec["used"]


def push_free_summon(pool_id):
    """20134：把「今天已用掉免费」写进客户端 StatusVar[10]。

    `iValue` 的语义是**时间戳**（客户端拿它跟 IsToday 比），所以这里发
    「现在这一刻」——落在今天的区间里 ⇒ IsToday=true ⇒ 免费按钮立刻变灰。
    注意不能发 1：`IsToday(1)` 也是 false（1970-01-01 不是今天），
    发 1 等于什么都没改 —— 这正是这类 bug 最容易复发的地方。
    """
    return enc_wrap(PUSH_SET_STATUS_VAR, {
        "iVarType": int(FREE_SUMMON_STATUS_VAR),
        "iValue": int(time.time()),
    })


def free_summon_status_var():
    """「今天已用掉免费」时要写进 StatusVar[10] 的时间戳；没用过返回 0。

    ★★ 阶段497b：为什么必须走 10102，而不是只靠 20134 ★★
      用户实测「修完之后免费又开始无限了」，而服务端日志里**没有一条 20134**。
      原因是 20134 只在「**本次请求真的用掉了免费**」时才推：
        · 用户第一次点 → 服务端判定 usedFree=True → 推 20134 → 按钮变灰 ✓
        · 用户**重登/重进召唤界面** → 客户端 `mStatusVar` 是一张空表
          （10102 从没下发过 tag75）→ `GetStatusVar(10)` 又是 0
          → `IsToday(0)`=false → `not false`=true → **按钮又亮了** ✗
      也就是说：20134 只能改「本次会话」，**跨会话必须靠 10102 的 mStatusVar 落地**。
      这里给出这个值，由 `dualsrv_spawn` 塞进 10102 的 tag75。
    """
    pool_ids = set(free_pool_ids())
    pool_ids.discard(BEGINNER_RECOMMENDED_POOL_ID)
    beginner = beginner_pool_status(BEGINNER_RECOMMENDED_POOL_ID)
    beginner_used = bool(beginner and beginner.get("available")
                         and free_used_today(BEGINNER_RECOMMENDED_POOL_ID))
    if not beginner_used and not free_used_today(1) and not any(
            free_used_today(pid) for pid in pool_ids):
        return 0
    return int(time.time())


def role_init_status_var():
    """10102 的 `mStatusVar`（tag75）整段字节：map<8,8>。

    StatusVar[10] 是每日免费召唤的时间戳；StatusVar[32] 是今日已用免费扫荡
    次数。值为 0 时都省略，让客户端走缺省值。
    """
    pairs = []
    val = free_summon_status_var()
    if val:
        pairs.append((FREE_SUMMON_STATUS_VAR, val))
    try:
        import gamedata
        used, _reset = gamedata.free_sweep_state()
        if used > 0:
            pairs.append((32, int(used)))
    except Exception:  # noqa: BLE001
        pass
    if not pairs:
        return b""
    return _map_raw(75, pairs, _elem_int)


def reset(pool_id=None):
    """清空抽卡状态（GM 用）。给 pool_id 只清那一个池。"""
    st = state()
    if pool_id is None:
        d = _doc()
        d["gacha"] = _blank_state()
        return state()
    pid = int(pool_id)
    fam = int(_soft_id_for(pid))
    st["pools"].pop(str(pid), None)
    st.get("pityFamilies", {}).pop(str(fam), None)
    # 清一个池的保底等同清这一族；各池累计抽数仍各自保留。
    for other, ps in (st.get("pools") or {}).items():
        if _soft_id_for(int(other)) == fam and isinstance(ps, dict):
            ps["since5"] = 0
            ps["sinceLord"] = 0
    return state()


# ================================================================
# 五、抽卡引擎
# ================================================================
def _hero_of(item_id):
    """itemId -> (baseId, quality, name)；配置里没有返回 None。"""
    bid = int(item_id) - HERO_ITEM_OFFSET
    if not battle_attr.valid_stars(bid):
        return None
    q = 0
    name = ""
    try:
        import gamedata
        it = (gamedata_items_cache() or {}).get(int(item_id))
        if it:
            q, name = int(it.get("quality") or 0), it.get("name") or ""
    except Exception:  # noqa: BLE001
        pass
    return bid, q, name


_ITEM_CACHE = None


def gamedata_items_cache():
    global _ITEM_CACHE
    if _ITEM_CACHE is None:
        _ITEM_CACHE = _item_index()
    return _ITEM_CACHE


# ----------------------------------------------------------------
# 阶段5xx：天降传说池的 UP 轮换（本地扩展，官方非活动期无 UP）
# ----------------------------------------------------------------
# 池1「天降传说」官方是限时传说活动池（m_DynamicTimes=1、DisplayIndex=1），
# 但非活动期内容=英灵子集、全局动态掉率 vSummonDynamicDropRate='0' 关闭，
# 两池抽卡行为完全一致 ⇒ 用户要求给它差异化身份：专属 UP 传说池。
#   候选 = 天降池当前全部 30 个 5★（扁平化后权重 1）；每周 2 个循环 UP，
#   15 周轮完一圈；5★ 层 UP 权重 ×9 ⇒ 抽中 5★ 时 UP 合计占 39.1%（≈40%）。
# 这是旧私服扩展，并非本地官方表规则。默认关闭；只有显式设置
# WOR_GACHA_UP_ROTATE=1 才恢复旧轮换，避免两个五星长期占据约 40% 的五星结果。
UP_ROTATION = {
    1: [2004, 2018, 2019, 2021, 2034, 2045, 2048, 2054, 2058, 2066,
        2085, 2119, 2132, 2134, 2146, 2147, 2153, 2160, 2169, 2175,
        2178, 2180, 2181, 2182, 2183, 2184, 2188, 2198, 2218, 2219],
}
UP_PER_CYCLE = 2       # 每期 UP 个数
UP_WEEK_SPAN = 1       # 每 1 周换一期
UP_WEIGHT = 9          # 5★ 层 UP 权重（≈39%）
UP_CYCLE_NOTE = "UP占40%：每周2个循环轮换，15周轮完全部5★"


def _up_rotate_enabled():
    return os.environ.get("WOR_GACHA_UP_ROTATE", "0") != "0"


def _current_ups(pool_id):
    """返回池 pool_id 当期 UP 英雄 [(itemId, baseId, quality, weight)]。

    按 ISO 周号取模轮换（周粒度、不依赖服务器重启）。候选只认池内 5★；
    池没有配轮换表或开关关闭时返回 []（行为回到官方无 UP）。
    """
    if not _up_rotate_enabled():
        return []
    roster = UP_ROTATION.get(int(pool_id or 0))
    if not roster:
        return []
    p = pools().get(int(pool_id)) or {}
    f5 = sorted(h[1] for h in p.get("heroes") or [] if h[2] == 5)
    if not f5:
        return []
    n = len(roster)
    per = min(UP_PER_CYCLE, n)
    span = max(1, UP_WEEK_SPAN)
    _y, wk, _wd = datetime.date.today().isocalendar()
    idx = ((_y * 52 + wk) // span) % ((n + per - 1) // per)
    want = {roster[(idx * per + k) % n] for k in range(per)}
    return [(h[0], h[1], h[2], UP_WEIGHT)
            for h in p.get("heroes") or []
            if h[2] == 5 and h[1] in want]


def equal_hero_odds():
    """同品质英雄等概率；设 WOR_GACHA_EQUAL_HERO_ODDS=0 可恢复表内旧权重。"""
    return os.environ.get("WOR_GACHA_EQUAL_HERO_ODDS", "1") != "0"


def choose_hero_ids(p):
    """返回自选池允许选择的 baseId，且只保留本池真实存在的五星。"""
    if not p:
        return []
    have = {int(h[1]) for h in p.get("heroes") or [] if int(h[2]) == 5}
    return [bid for bid in (p.get("choose_hero_ids") or []) if int(bid) in have]


def chosen_up_base_id(p):
    """读取并校验玩家自选；兼容旧档里保存的 itemId（例如 20233）。"""
    allowed = set(choose_hero_ids(p))
    if not allowed:
        return 0
    ps = pool_state(p["id"])
    bid = normalize_hero_id(ps.get("upBaseId") or ps.get("up") or 0)
    # Preserve an already-drawn legacy choice when tightening this event's roster.
    if int(p["id"]) == 29882 and int(ps.get("num") or 0) > 0:
        have = {int(h[1]) for h in p.get("heroes") or [] if int(h[2]) == 5}
        return bid if bid in have else 0
    return bid if bid in allowed else 0


def chosen_up_item_id(p):
    """返回客户端自选回显所需的英雄物品 ID（例如 baseId 2233 -> 20233）。"""
    bid = chosen_up_base_id(p)
    return bid + HERO_ITEM_OFFSET if bid else 0


def set_chosen_up(pool_id, hero_id):
    """保存自选英雄。返回 (是否成功, 回显给客户端的原始 ID, baseId)。"""
    import gamedata
    with gamedata._lock:
        return _set_chosen_up_locked(pool_id, hero_id)


def _set_chosen_up_locked(pool_id, hero_id):
    p = pool(pool_id)
    raw = int(hero_id or 0)
    bid = normalize_hero_id(raw)
    if p and int(p["id"]) == 29882:
        ps = pool_state(pool_id)
        current = chosen_up_base_id(p)
        if int(ps.get("num") or 0) > 0 and current:
            # Replayed acknowledgement is harmless; clear/change is forbidden.
            return (True, raw, current) if bid == current else (False, raw, 0)
    if p and raw == 0 and choose_hero_ids(p):
        ps = pool_state(pool_id)
        ps["up"] = 0
        ps["upBaseId"] = 0
        return True, 0, 0
    if not p or not bid or bid not in set(choose_hero_ids(p)):
        return False, raw, 0
    ps = pool_state(pool_id)
    ps["up"] = raw
    ps["upBaseId"] = bid
    return True, raw, bid


def fixed_activity_up_ids(p):
    """活动配置固定的 UP；玩家自选不能覆盖这份名单。"""
    if not p:
        return []
    have = {int(h[1]) for h in p.get("heroes") or [] if int(h[2]) == 5}
    ids = [int(x) for x in (p.get("activity_up_ids") or []) if int(x) in have]
    if ids:
        return ids
    return [int(h[1]) for h in _current_ups(p.get("id")) if int(h[1]) in have]


def effective_up_ids(p):
    """固定活动 UP + 当前自选，共享本池配置的五星层 UP 总份额。"""
    ids = list(fixed_activity_up_ids(p))
    chosen = chosen_up_base_id(p)
    if chosen and chosen not in ids:
        ids.append(chosen)
    return ids


_NATIVE_DISPLAY_IDS = None


def _native_display_ids():
    global _NATIVE_DISPLAY_IDS
    if _NATIVE_DISPLAY_IDS is None:
        path = os.path.join(os.path.dirname(os.path.dirname(HERE)),
                            "_docs", "muf_export", "Lottery.json")
        with io.open(path, encoding="utf-8-sig") as handle:
            table = json.load(handle)
        column = table["hdr"].index("m_FactionHeroShow")
        _NATIVE_DISPLAY_IDS = {int(row[0]): list(row[column] or [])
                               for row in table["rows"]}
    return _NATIVE_DISPLAY_IDS


def display_up_ids(p):
    """Fixed cover heroes, in the official artwork's slot order when valid.

    Chosen UPs have a separate native selector. They must not move the fixed
    hero labels across a static cover or overwrite its left/right ordering.
    """
    if not p:
        return []
    configured = p.get("display_up_ids")
    if configured is None:
        ids = fixed_activity_up_ids(p)
        native = _native_display_ids().get(int(p["id"]), [])
        if len(native) == len(ids) and set(native) == set(ids):
            return list(native)
        return ids
    have = {int(h[1]) for h in p.get("heroes") or []}
    return [int(hero_id) for hero_id in configured if int(hero_id) in have]


def effective_up_heroes(p):
    ids = set(effective_up_ids(p))
    return [tuple(h) for h in (p.get("heroes") or []) if int(h[1]) in ids]


def _up_weight_for_share(total_count, up_count, share):
    """计算整数权重，使全部 UP 合计尽量接近目标五星层份额。"""
    total_count, up_count = int(total_count), int(up_count)
    share = min(0.95, max(0.0, float(share or 0.0)))
    normal_count = max(0, total_count - up_count)
    if not up_count or not normal_count or share <= 0:
        return 1
    return max(1, int(round((share * normal_count) / (up_count * (1.0 - share)))))


def _tier_candidates(p, q):
    """品质 q 的实际候选及有效权重，抽取与概率展示共用这一处真值。"""
    if p.get("all_five_star"):
        import gamedata
        owned = set(gamedata.own_base_ids())
        return [(h, w) for h, w in _base_tier_candidates(p, q)
                if int(h[1]) not in owned]
    return _base_tier_candidates(p, q)


def _base_tier_candidates(p, q):
    scoped = _global54.candidates(sys.modules[__name__], p, q)
    if scoped is not None:
        return scoped
    lst = [h for h in p["heroes"] if h[2] == q]
    if q == 5 and effective_up_ids(p):
        ups = set(effective_up_ids(p))
        weight = _up_weight_for_share(len(lst), len(ups),
                                      p.get("activity_up_share", 0.5))
        return [(h, weight if int(h[1]) in ups else 1) for h in lst]
    if q == 5 and _up_rotate_enabled() and int(p.get("id") or 0) in UP_ROTATION:
        ups = {h[1] for h in _current_ups(p["id"])}
        return [(h, UP_WEIGHT if h[1] in ups else 1) for h in lst]
    if equal_hero_odds():
        return [(h, 1) for h in lst]
    return [(h, max(1, h[3])) for h in lst]


def _tier_candidates_by_quality(p):
    """按品质展开所有实际候选，供概率公示使用。"""
    for q in sorted({h[2] for h in p.get("heroes") or []}, reverse=True):
        for pair in _tier_candidates(p, q):
            yield pair


def _pick_in_tier(p, q):
    """在品质 q 的实际候选中抽一个英雄。默认同品质内完全等概率。"""
    return _pick_weighted(_tier_candidates(p, q))


def _top_hero(p, quality=None):
    """兜底：池里品质最高的英雄（按权重再排）。"""
    lst = p["heroes"]
    if quality is not None:
        lst = [h for h in lst if h[2] == quality] or lst
    if not lst:
        return None
    return sorted(lst, key=lambda h: (-h[2], -h[3]))[0]


def _pick_must(p):
    """硬保底/必得：优先当期 UP（轮换池）或池的 UP 英雄（ModuleType=2），
    否则池内最高品质英雄。"""
    # Use the same effective weights as an ordinary five-star roll.  Using the
    # source-table weight here made chosen heroes behave differently at a must
    # point (for example Aldea 10 versus Valeriya/Valkyra 1), even though the
    # normal tier correctly gives the fixed UP and selected UP equal weight.
    effective_ids = set(effective_up_ids(p))
    if effective_ids:
        candidates = [(h, w) for h, w in _tier_candidates(p, 5)
                      if int(h[1]) in effective_ids]
        if candidates:
            return _pick_weighted(candidates)
    ups = [tuple(h) for h in p["ups"]]
    if ups:
        return _pick_weighted([(h, max(1, h[3])) for h in ups])
    best_q = max((h[2] for h in p.get("heroes") or []), default=0)
    return _pick_in_tier(p, best_q) or _top_hero(p)


def _roll_quality(p, force_q=None):
    tw = pool_tier_weights(p)
    if not tw:
        return 0
    if force_q is not None and force_q in tw:
        return force_q
    if force_q is not None:
        # 该池没有这个品质 -> 退到池里最接近（向下）的品质
        cands = [q for q in tw if q <= force_q]
        if cands:
            return max(cands)
    return _pick_weighted(sorted(tw.items()))


def _append_extra_legendary(p, res, st):
    """天降传说 1+1：本期首次正常出五星时追加一名随机五星，不碰抽数/保底/消耗。"""
    status = pool_activity_status(p["id"])
    evt = status.get("event") or {}
    if not status.get("available") or evt.get("kind") != "extra_legendary":
        return None
    normal = list(res.get("got") or [])
    if not any(int(g.get("quality") or 0) >= 5 for g in normal):
        return None
    event_key = str(evt.get("event_key") or "").strip()
    if not event_key:
        return None
    events = st.setdefault("events", {})
    claimed = events.setdefault("extraLegendary", {})
    if event_key in claimed:
        return None
    hero = _pick_in_tier(p, 5)
    if hero is None:
        return None
    extra = {"itemId": hero[0], "baseId": hero[1], "quality": hero[2],
             "weight": hero[3], "source": "extra_legendary",
             "name": (gamedata_items_cache().get(hero[0]) or {}).get("name", "")}
    res["got"].append(extra)
    res["extraLegendary"] = extra
    claimed[event_key] = {"claimedAt": int(time.time()), "poolId": int(p["id"]),
                          "baseId": int(hero[1])}
    return extra


def draw(pool_id, count=1, free=False, allow_cost_fail=True, use_new_role_free=False,
         used_items=None, strict_pay=False, strict_activity=False):
    """Serialize summon payment, progress, hero/token grants and persistence."""
    import gamedata
    with gamedata._lock:
        # A full player-document deepcopy includes multi-megabyte quest/profile
        # data that this transaction never touches. Snapshot only the state
        # mutated by the summon path, retaining the same rollback guarantee at
        # a fraction of the allocation cost.
        document = gamedata.doc()
        missing = object()
        snapshot = {key: copy.deepcopy(document[key]) if key in document else missing
                    for key in ("heroes", "next_uid", "items", "currency",
                                "gacha", "lottery", "hero_collection")
                    + (("quests2",) if _global54.rule(sys.modules[__name__], pool_id) else ())}
        try:
            return _draw_locked(pool_id, count, free, allow_cost_fail, use_new_role_free,
                                used_items, strict_pay, strict_activity)
        except Exception:
            for key, value in snapshot.items():
                if value is missing:
                    document.pop(key, None)
                else:
                    document[key] = value
            gamedata.flush()
            raise


def _draw_locked(pool_id, count=1, free=False, allow_cost_fail=True, use_new_role_free=False,
                 used_items=None, strict_pay=False, strict_activity=False):
    """抽 count 次（1..10 由调用方约束，这里 clamp 到 1..100）。

    返回 dict：
      {ok, msg, pool, count, got:[{itemId,baseId,quality,name,weight,source}],
       rewards:[(itemId|baseId, num, param)], cost:[(itemId,num)],
       cumulative:[{summon, rewards:[(id,num)], big}], state:{...},
       maxStar, left10, total, awakeScore, upHero, spent,
       usedFree: 本次是否用掉了「新手每日免费」, freeLeft: 今天还能免几次}

    `use_new_role_free` = 客户端 10701 的 `bUseNewRoleFree`（tag3）。
    它只表示「这次点的是免费按钮」，**不是**服务端放行的依据 ——
    真正放不放行看 `free_available(pool)`（见 free_summon 那一节）。

    `used_items` = 客户端 10701 的 `vUsed`（tag2），形如 `[(8, 10)]`。
    **这是客户端自己声明的本次消耗**，优先于按配置推算（见下方长注释）。

    `strict_pay` = 付不起就拒绝（返回 ok=False）。
    **玩家真实入口（handlers.h_lottery）必须传 True** —— 否则付不起也放行，
    玩家看到的就是「抽数永远不消耗、能无限抽」。GM 面板与自检脚本不传，
    保持「能抽就抽」的排障手感。
    """
    count = max(1, min(100, int(count or 1)))
    p = pool(pool_id)
    if p is None or not p["heroes"]:
        return {"ok": False, "msg": "卡池 %s 不存在或没有可抽英雄" % pool_id,
                "pool": int(pool_id), "got": [], "rewards": []}

    # 全五星池：本次抽取用 p 的副本，先剔除账号已拥有角色；循环内每抽中
    # 一个再从副本移除，保证十连不重复、且绝不出已拥有角色。
    all_five = bool(p.get("all_five_star"))
    if all_five:
        import gamedata as _gd
        p = dict(p)
        owned = set(_gd.own_base_ids())
        p["heroes"] = [h for h in p["heroes"] if int(h[1]) not in owned]
        if not p["heroes"]:
            return {"ok": False, "msg": "全五星：账号已拥有全部可抽角色",
                    "pool": int(pool_id), "got": [], "rewards": []}

    st = state()
    ps = pool_state(p["id"])
    pity_fs = pity_family_state(p["id"])
    limited_guarantee = limited_guarantee_snapshot(p["id"], ps)
    pc = pity_cfg()
    res = {"ok": True, "msg": "", "pool": p["id"], "poolName": p["name"],
           "count": count, "got": [], "rewards": [], "items": [], "cost": [],
           "cumulative": [], "dupes": [], "usedFree": False, "unpaid": False,
           "spent": False, "upHero": int(ps.get("up") or 0),
           "displayLotteryNum": int(ps.get("num") or 0),
           # ★ 阶段5xx-fix：失败分支也要带「本次抽卡后的保底状态」，
           #   否则 `helpers.pushes` 拿不到 res["pity"] 就退回全局 map（见该函数）。
           "pity": None}

    if int(p["id"]) == 29882 and not chosen_up_base_id(p):
        res.update(ok=False, msg="请先选择本次活动的UP英雄", count=0,
                   since5=int(pity_fs.get("since5") or 0), poolNum=int(ps.get("num") or 0))
        res["pity"] = pity_snapshot(p["id"], ps)
        return res

    # 玩家真实入口严格执行活动期和门槛；GM/自检默认仍可直接调用 draw() 排障。
    if strict_activity:
        activity_ok, activity_reason = pool_activity_available(p["id"])
        if not activity_ok:
            res.update({"ok": False, "msg": activity_reason or "活动未开放",
                        "count": 0, "since5": int(pity_fs.get("since5") or 0),
                        "poolNum": int(ps.get("num") or 0)})
            res["pity"] = pity_snapshot(p["id"], ps)
            return res

    beginner_recommended = int(p["id"]) == BEGINNER_RECOMMENDED_POOL_ID
    beginner_sacred = int(p["id"]) == BEGINNER_SACRED_POOL_ID
    beginner_rec = beginner_pool_state() if (
        beginner_recommended or beginner_sacred) else None
    if beginner_sacred and (count != 1 or not beginner_rec
                            or beginner_rec.get("sacredUsed")):
        reason = "新手神圣召唤只能单抽一次"
        if beginner_rec and beginner_rec.get("sacredUsed"):
            reason = "新手神圣召唤已完成"
        res.update({"ok": False, "msg": reason, "count": 0,
                    "since5": int(pity_fs.get("since5") or 0),
                    "poolNum": int(ps.get("num") or 0)})
        res["pity"] = pity_snapshot(p["id"], ps)
        return res

    # ---- 新手每日免费（见文件上方「四·五」整节说明）
    #   客户端点了免费按钮（bUseNewRoleFree）且服务端也认为今天还能免 ⇒ 本次不扣费，
    #   并把「今天已用」落档 + 回一条 20134 让按钮立刻变灰。
    #   客户端没带这个标志、或今天已经用过 ⇒ 走正常扣费，绝不会因为「免费按钮亮着」
    #   就一直白嫖（那正是用户报的 bug）。
    if use_new_role_free and free_available(p["id"]):
        res["usedFree"] = True
        mark_free_used(p["id"])
    res["freeLeft"] = 0 if free_used_today(p["id"]) else (
        1 if int(p["id"]) in free_pool_ids() else 0)

    # ---- 消耗（私服：能付就付；付不起默认也放行，WOR_GACHA_STRICT=1 才硬拦）
    #   ★ 阶段496：`res["unpaid"]` 显式标出「这次没付钱」。
    #     以前这个事实只体现为 spent=False + cost=[]，和「免费抽」长得一模一样，
    #     于是「免费按钮用完了还继续免费」在服务端根本区分不出来 ——
    #     实际是「水晶 0 个，非 strict 模式照样放行」。
    #     现在两者分开：usedFree=走每日免费；unpaid=没付钱（放行但记账）。
    #
    #   ★★ 阶段497：**优先按客户端声明的 vUsed 扣** ★★
    #     实机 10701 请求体（dualsrv_spawn.log 第 1492 行，十连）：
    #       70 00 01 01 0a | 52 01 70 00 08 01 0a 80 | 04 55
    #       iPoolId=1 / iCount=10 / vUsed=[{iID:8, iNum:10}] / iTotalNum=85
    #     客户端明说「这一单花 itemId 8 水晶 × 10」，而旧实现**完全不读 vUsed**，
    #     按 `_cost_for()` 拿 `cost2=[4,88]` 去扣**钻石**。
    #     后果就是用户看到的那一幕：界面按钮写「水晶 ×10」，抽完水晶一个不少
    #     （钻石在后台扣了，但那个数字在召唤界面上看不见）⇒「抽数永远不消耗、能无限抽」。
    #     配置本身没错（m_ItemExpend=[8,1] 单抽 1 水晶 / m_ItemExpend2=[4,88] 十连 88 钻），
    #     错在**我们没听客户端说要付什么**。所以：客户端给了 vUsed 就照它扣，
    #     没给（老客户端 / 手工构造的包）才退回配置推算。
    if pc["charge"] and not free and not res["usedFree"]:
        # 39002 的原生配置固定消耗神圣召唤水晶 22×1；服务端不接受
        # 客户端篡改 vUsed 后改扣其他资源。
        ask = ([(22, 1)] if beginner_sacred
               else (_cost_from_used(used_items) or _cost_for(p, count)))
        res["ask"] = ask
        paid = []
        ok_pay = True
        import gamedata
        for iid, num in ask:
            remaining = int(num)
            planned = []
            for source_id in CRYSTAL_PAYMENT_FAMILIES.get(
                    int(iid), (int(iid),)):
                take = min(remaining, max(0, gamedata.item_count(source_id)))
                if take:
                    planned.append((source_id, take))
                    remaining -= take
                if remaining <= 0:
                    break
            if remaining > 0:
                ok_pay = False
                break
            paid.extend(planned)
        if ok_pay and paid:
            for iid, num in paid:
                gamedata.add_item(iid, -num)      # 允许负数会被 clamp 吗？见下方保护
            res["spent"] = True
            res["cost"] = paid
        elif pc["strict"] or strict_pay:
            # ★★ 阶段497：`strict_pay` 是「玩家真实入口必须付得起」的硬闸门 ★★
            #   为什么不能只靠 `WOR_GACHA_STRICT`：
            #     那是**全局排障开关**，默认关（私服手感优先）。但抽卡这条路
            #     如果付不起还放行，玩家看到的就是「抽数永远不消耗、能无限抽」——
            #     正是用户两次报的同一个现象。所以从 handlers 进来的真实请求
            #     默认就是严格的：付不起 ⇒ 拒绝，客户端弹「道具不足」。
            #     GM 面板 / 自检脚本走 draw() 默认参数，仍然是"能抽就抽"，
            #     不会因为改这条而需要给每个脚本补钱。
            # ★ 阶段5xx-fix：拒绝也要带上本池进度快照（pity/since5/num）。
            #   以前直接 return 一个精简 dict，`pity` 是 None ⇒ 10702 空包、
            #   20157 不推 ⇒ 连点两次「付不起」之后面板还是 0。
            _rej = {"ok": False, "msg": "道具不足：需要 %s" % (ask,),
                    "pool": p["id"], "got": [], "rewards": [], "need": ask,
                    "since5": int(pity_fs.get("since5", 0)),
                    "poolNum": int(ps.get("num", 0)), "count": 0,
                    "displayLotteryNum": int(ps.get("num") or 0)}
            try:
                _rej["pity"] = pity_snapshot(p["id"], ps)
            except Exception:  # noqa: BLE001
                _rej["pity"] = None
            return _rej
        else:
            # 非 strict：放行，但如实记账（GM 面板 / 日志能看出"这抽没付钱"）
            res["unpaid"] = True
            res["need"] = ask

    import shape_currency
    token_ledger = shape_currency.prepare(st, cfg()['pools'])

    # ---- 逐抽
    batch = []
    need_ten_guard = count >= pc["ten"] and pc["ten"] > 0 and pc["ten_quality"] > 0
    hard = _pity_hard(p["id"])            # 阶段5xx：家族硬保底（官服 13=200/101=20/201=200）
    leg = _pity_legend(p["id"])           # 远古 201：150 普通传说
    lord = _pity_lord(p["id"])            # 远古 201：200 传说领主
    # The lord table is large and only matters for the ancient-family lord
    # pity. Standard pools used to parse it even though ``lord == 0``.
    lord_ids = _lord_ids() if lord else None
    # ★ 阶段5xx-fix：本池是否**能出 5★**。下面「保底已经到达」的判断必须带这条：
    #   池里最高只有 3★ 时（部分活动池/占位池），旧逻辑每抽都判定「已进保底」
    #   → 必中分支反复空转，同时 since5 永远清零 ⇒ 保底进度恒 0。
    can5 = any(h[2] >= 5 for h in p["heroes"])
    beginner_first_pending = bool(
        beginner_recommended and beginner_rec
        and not beginner_rec.get("recommendedFirstUsed"))
    for i in range(count):
        ps["num"] = int(ps.get("num", 0)) + 1
        st["total"] = int(st.get("total", 0)) + 1
        pity_fs["since5"] = int(pity_fs.get("since5", 0)) + 1
        pity_fs["sinceLord"] = int(pity_fs.get("sinceLord", 0)) + 1
        if limited_guarantee and not (limited_guarantee.get("once") and limited_guarantee["claimed"]):
            # claimed 只表示“上一抽正好命中目标”，不能作为永久完成开关。
            if limited_guarantee["claimed"]:
                limited_guarantee["claimed"] = False
                limited_guarantee["_state"]["claimed"] = False
            limited_guarantee["count"] = min(
                limited_guarantee["maximum"], limited_guarantee["count"] + 1)
            limited_guarantee["_state"]["count"] = limited_guarantee["count"]

        source = "roll"
        hero = None
        # 官服新手链路：29135 的第一抽固定获得纳布拉斯。客户端会用
        # 10702.vReward.iParam 中的新英雄实例 UID，继续打开英雄页并引导升级。
        # 状态单独落档，不能用本池总抽数代替，否则旧档迁移或进度修复会重放首抽。
        if beginner_first_pending:
            hero = (BEGINNER_FIRST_HERO_ITEM_ID, BEGINNER_FIRST_HERO_BASE_ID,
                    BEGINNER_FIRST_HERO_QUALITY, 1)
            source = "beginner_first_nauvras"
            beginner_first_pending = False
        # 原生 39002 配置声明 LimitedQualityPool=5,0;：唯一一次抽取必为五星。
        if beginner_sacred and not beginner_rec.get("sacredUsed"):
            hero = _pick_in_tier(p, 5)
            source = "beginner_sacred"
        # ① 活动专属英雄保证：独立计数，不替代资源家族的普通五星/领主保底。
        if hero is None and limited_guarantee \
                and limited_guarantee["count"] >= limited_guarantee["maximum"] \
                and not (limited_guarantee.get("once") and limited_guarantee["claimed"]):
            target = int(limited_guarantee["heroId"])
            hero = next((h for h in p["heroes"] if int(h[1]) == target), None)
            source = "limited_guarantee(%d)" % limited_guarantee["maximum"]
        # ①b 旧通用必得井：仅当显式开启且命中井点（标准池默认关闭）
        if hero is None and pc["must"] and ps["num"] >= pc["must"] \
                and ps["num"] % pc["must"] == 0:
            hero = _pick_must(p)
            source = "pity_must(%d)" % pc["must"]
        # ②a 远古 150 传说保底（任意 5★；领主 200 档没到才走这里）
        if hero is None and can5 and leg and pity_fs["since5"] >= leg and not (
                lord and pity_fs["sinceLord"] >= lord):
            hero = _pick_in_tier(p, 5) or _pick_must(p)
            source = "pity_legend(%d)" % leg
        # ②b 家族硬保底：远古 200 传说领主 / 英灵 200 传说 / 神圣 20 传说
        if hero is None and can5 and hard and (
                pity_fs["since5"] >= hard or (lord and pity_fs["sinceLord"] >= lord)):
            if lord:
                hero = _pick_lord(p)
            else:
                # 资源家族硬保底只保证五星，不保证当期 UP。UP 仍按本池
                # 五星层公示权重参与抽取；限定英雄的确定获得只由独立的
                # limited_guarantee（例如绯尔沙 250 抽）负责。
                hero = _pick_in_tier(p, 5) or _pick_must(p)
            source = "pity_hard(%d)" % hard
        # ③ 正常摇（基础概率恒定；WOR_GACHA_SOFT_BOOST=1 时软保底抬升）
        if hero is None:
            tw = _soft_boosted_tiers(p, pity_fs["since5"])
            q = _pick_weighted(sorted(tw.items())) if tw else 0
            hero = _pick_in_tier(p, q) or _top_hero(p)
            if hero is None:
                continue
        # ★★ 阶段5xx-fix：since5 的清零判据 ★★
        #   官方语义是「出**传说（m_Quality=5）**才重置保底」——LotteryGuarantee 的
        #   m_Awarded 全是 5 星档。旧实现写的是 `source.startswith("pity") ⇒ 清零`：
        #   · 250 井 / 十连保底一旦是 4★ 甚至 2★ 兜底，进度被白抹；
        #   · 池里没有 5★ 时每抽都进「已保底」分支 ⇒ since5 永远是 0。
        #   ⇒ 现在只认「这一抽真出了 5★」。
        if int(hero[2]) >= 5:
            pity_fs["since5"] = 0
        if lord_ids is not None and hero[1] in lord_ids:
            pity_fs["sinceLord"] = 0

        bid, iid, q = hero[1], hero[0], hero[2]
        if all_five:
            p["heroes"] = [h for h in p["heroes"] if int(h[1]) != int(bid)]
        _global54.record(sys.modules[__name__], p, bid, q)
        if limited_guarantee and int(bid) == int(limited_guarantee["heroId"]):
            limited_guarantee["claimed"] = True
            limited_guarantee["count"] = 0
            limited_guarantee["claimedAt"] = int(time.time())
            limited_guarantee["_state"].update({
                "count": 0,
                "claimed": True,
                "claimedAt": int(limited_guarantee["claimedAt"]),
            })
        ps["maxStar"] = max(int(ps.get("maxStar", 0)), int(q))
        if bid in set(effective_up_ids(p)):
            source += "+up"
        batch.append({"itemId": iid, "baseId": bid, "quality": q, "weight": hero[3],
                      "source": source,
                      "name": (gamedata_items_cache().get(iid) or {}).get("name", "")})
        res["got"].append(batch[-1])
        # 觉醒保底分数
        grp = awake_group_of(p["id"])
        if grp:
            st["awake"][str(grp)] = int(st["awake"].get(str(grp), 0)) + 1
            res["awakeGroup"] = grp

    # ④ 十连保底：整批里没有 judge 品质就补一个（默认关闭，WOR_GACHA_PITY_TEN=10 开启）
    if need_ten_guard:
        if not any(g["quality"] >= pc["ten_quality"] for g in res["got"]):
            hero = _pick_in_tier(p, _best_quality(p)) or _pick_must(p)
            if hero is not None and res["got"]:
                last = res["got"][-1]
                last.update({"itemId": hero[0], "baseId": hero[1], "quality": hero[2],
                             "weight": hero[3],
                             "name": (gamedata_items_cache().get(hero[0]) or {}).get("name", ""),
                             "source": "pity_ten(%d)" % pc["ten"]})
                if int(hero[2]) >= 5:
                    pity_fs["since5"] = 0
                ps["maxStar"] = max(int(ps.get("maxStar", 0)), int(hero[2]))
                if lord_ids is not None and hero[1] in lord_ids:
                    pity_fs["sinceLord"] = 0

    # 天降传说额外五星只看本批正常结果；追加后不再改任何抽数、保底或觉醒积分。
    _append_extra_legendary(p, res, st)
    ps["since5"] = int(pity_fs.get("since5") or 0)
    ps["sinceLord"] = int(pity_fs.get("sinceLord") or 0)

    # ⑤ 发放：先填英雄背包，满后转为保管箱 HeroClip 物品。
    # ★★ 阶段484：vReward 的 iID 必须是 **itemId**（CData_Item 的键 = baseId + 18000），
    #    iParam 是本次 heroUid；保管箱英雄没有实例，必须显式编码为 0。
    #      · Form_Lottery:_LoterySuccessHandler（proto main/78）第一句就是
    #        `mtItemData():GetItemCfgById(v.iID)`，取不到直接 `return` → 抽卡动画+结算整段跳过。
    #        实机 Flog 的「获取CData_Item表格配置失败 主鍵=2112 / line 1959」就是这个。
    #      · `iParam` 被 `_LoterySuccessHandler` 收进 `m_HeroUid`，
    #        再交给 Form_LotteryFlipCard / Form_NewLotteryReceiveHero 建卡片。
    #        保管箱卡片按 baseId 取配置；不能省略 iParam，否则 UID 数组会缺元素。
    #
    # 官方协议给每张英雄卡返回独立 heroUid；重复实例可通过升星的
    # vStHeroIDs 或觉醒的 iCostHeroUid 消耗。专属魂石是另一条 iCostItemId
    # 通道，不能在召唤结算时把重复英雄实例静默替换成魂石或金币。
    import gamedata
    import lottery_hero_bag
    owned = set(gamedata.own_base_ids())
    res["heroes"] = []
    res["newBase"] = []
    for g in res["got"]:
        bid = int(g["baseId"])
        h = lottery_hero_bag.grant(int(g['itemId']), bid)
        uid = int(h["iHeroId"]) if h else 0
        if h:
            res["heroes"].append(h)
            if bid not in owned:
                res["newBase"].append(bid)
                owned.add(bid)
        else:
            # Native LotteryHeroBagData reads HeroClip stacks from ItemData.
            res['items'].append((int(g['itemId']), 1))
        res["rewards"].append((g["itemId"], 1, uid))
        if (beginner_recommended and beginner_rec
                and g.get("source") == "beginner_first_nauvras"):
            beginner_rec["recommendedFirstUsed"] = True
            beginner_rec["recommendedHeroUid"] = uid
    token_rewards = shape_currency.settle(token_ledger, p, count, gamedata.add_item)
    res['shapeCurrencyReward'] = token_rewards
    res['items'].extend(token_rewards)
    st["records"].extend([{"baseId": g["baseId"], "itemId": g["itemId"],
                           "poolId": p["id"], "q": g["quality"],
                           "t": int(time.time())} for g in res["got"]])
    st["records"] = st["records"][-200:]
    st["history"].insert(0, {"t": int(time.time()), "poolId": p["id"], "count": count,
                             "ids": [g["baseId"] for g in res["got"]],
                             "maxQ": max((g["quality"] for g in res["got"]), default=0)})
    st["history"] = st["history"][:60]

    # Milestones are claimed by 10703, not by drawing. Advancing lastId here
    # made the panel consider unclaimed rewards already collected. Keep their
    # items out of 10702: the client interprets every entry as a hero flip card.

    res["maxStar"] = int(ps.get("maxStar", 0))
    # 让旧口径也跟上（GM 面板 /api/status 的 lotteryTotal 读的是 gamedata.lottery()）。
    #   gacha 是新的唯一真源，这里只是把同一份数字同步过去，避免两处对不上。
    try:
        lt = _doc().setdefault("lottery", {})
        lt["total"] = int(st["total"])
        lt["pool"] = int(p["id"])
        lt["pity"] = int(ps.get("since5", 0))
    except Exception:  # noqa: BLE001
        pass
    res["left10"] = int(pc["ten"] - (ps["num"] % pc["ten"])) if pc["ten"] else 0
    res["total"] = int(st["total"])
    res["poolNum"] = int(ps["num"])
    res["displayLotteryNum"] = int(ps["num"])
    res["awakeScore"] = int(st["awake"].get(str(awake_group_of(p["id"]) or 0), 0))
    res["since5"] = int(ps.get("since5", 0))
    if limited_guarantee:
        res["limitedGuarantee"] = {k: v for k, v in limited_guarantee.items()
                                           if k != "_state"}
    if beginner_sacred:
        beginner_rec["sacredUsed"] = True
    # ★★ 阶段5xx-fix：本次抽卡后**本池**的保底快照 ★★
    #   20157 以前发的是 `must_five_map()` 的**全量** map（每池一条，实测 575B），
    #   而客户端在抽卡结算时只认当前池那一条；整包发既浪费又容易让面板拿错池。
    #   这里把计算好的单池 CmdIDNum 挂在结果上，由 handles 的 pushes 直接下发。
    try:
        res["pity"] = {"pool": int(p["id"]), "since5": int(ps.get("since5", 0)),
                       "entry": _must_five_one(p["id"], ps)}
    except Exception:  # noqa: BLE001
        res["pity"] = None
    if DEBUG_DRAW:
        _d = dict(ps)
        _d.pop("num", None)
        sys.stderr.write("[gacha] draw pool=%s count=%s since5=%s entry=%s\n"
                         % (p["id"], count, _d.get("since5"), res.get("pity")))
    res["msg"] = "%d 抽：%s" % (count, ", ".join(
        "%d(%d★)" % (g["baseId"], g["quality"]) for g in res["got"]))
    gamedata.flush()
    return res


def _best_quality(p):
    return max((h[2] for h in p["heroes"]), default=0)


def _cost_for(p, count):
    """一次 count 连的消耗：10 连用 m_ItemExpend2，其余按 m_ItemExpend × count。"""
    if count >= 10 and p.get("cost2"):
        return [tuple(p["cost2"])]
    if p.get("cost"):
        return [(int(p["cost"][0]), int(p["cost"][1]) * int(count))]
    return []


def _cost_from_used(used_items):
    """把客户端 10701 的 `vUsed`（tag2）转成 [(itemId, num)]，无效则返回 []。

    ★ 为什么以客户端为准（阶段497）：
      召唤界面的按钮文案是**客户端自己算**的 —— `_RefreshFreeLottery`（proto 64）
      与 proto 66 用的是 `m_ItemExpendType × m_ItemExpendNum × count`，
      也就是「水晶 × 10」。而 `_cost_for()` 用的是 `m_ItemExpend2`（十连特价 = 88 钻）。
      两套价格**单位都不一样**，服务端如果坚持按 cost2 扣，玩家就会看到
      「按钮写水晶×10、抽完水晶没少」（钻石在后台被扣，而召唤界面不显示钻石）。
      用户报的「十连抽数不消耗、能无限抽」就是这一条。
      客户端把「这一单要付什么」写在 vUsed 里，照它扣才是唯一自洽的做法。

    防御：`iID<=0` / `iNum<=0` 的条目丢掉；全是垃圾就返回 []，让调用方退回配置推算。
    """
    out = []
    for it in (used_items or []):
        try:
            iid, num = int(it[0]), int(it[1])
        except (TypeError, ValueError, IndexError):
            continue
        if iid > 0 and num > 0:
            out.append((iid, num))
    return out


def awake_group_of(pid):
    for a in cfg()["awake"]:
        if int(pid) in [int(x) for x in a["pools"]]:
            return a["id"]
    return 0


_CUMULATIVE_LOCK = threading.RLock()


def claim_cumulative():
    with _CUMULATIVE_LOCK:
        return _claim_cumulative_locked()


def _claim_cumulative_locked():
    """Claim every reached, unclaimed milestone once; retain legacy auto-grants."""
    st = state()
    total = int(st.get("total", 0))
    last = int(st["cum"].get("lastId", 0))
    todo = sorted((c for c in cfg()["cumulative"]
                   if int(c["summon"]) <= total and int(c["num"]) > last),
                  key=lambda c: int(c["num"]))
    if not todo:
        return {"id": last, "reward": [], "milestones": []}
    merged = {}
    for row in todo:
        for iid, num in row["reward"]:
            if int(iid) > 0 and int(num) > 0:
                merged[int(iid)] = merged.get(int(iid), 0) + int(num)
    reward = [(iid, num, 0) for iid, num in merged.items()]
    import gamedata
    snapshot = copy.deepcopy(gamedata.doc())
    cid = int(todo[-1]["num"])
    try:
        for iid, num, _ in reward:
            gamedata.add_item(iid, num)
        st["cum"]["lastId"] = cid
        st["cum"].setdefault("claims", []).append({
            "fromId": last, "lastId": cid, "total": total,
            "rewards": [list(item) for item in reward], "claimedAt": int(time.time())})
        gamedata.flush()
    except Exception:
        gamedata.doc().clear()
        gamedata.doc().update(snapshot)
        raise
    return {"id": cid, "reward": reward,
            "milestones": [int(row["num"]) for row in todo]}


# ================================================================
# 六、魔兵（士兵）召唤
# ================================================================
def soldier_pools():
    return [p for p in pool_list() if p["id"] in
            {s["describe"] for s in cfg()["soldier_pools"]}] or []


def soldier_draw(pool_id=1, count=1):
    """Compatibility API; all soldier draws use the same paid transaction."""
    import soldier
    ctx, result = {}, {}
    def action():
        result.update(soldier.draw(ctx, int(pool_id), int(count)))
        return result
    _body, label = soldier._run(ctx, 30402, action)
    return {'ok': not ctx.get('response_code'), 'msg': label,
            'got': [(r['iID'], r['iNum']) for r in result.get('vReward', [])]
                   if not ctx.get('response_code') else [],
            'num': result.get('uiCumulativeLotteryNum', 0),
            'cost': [(int(soldier._pool(int(pool_id))['m_ItemExpend']), int(count))]
                    if not ctx.get('response_code') else [],
            'cumulative': []}


def _grant_soldier_cumulative(st):
    # Milestones are claimed through 30403, never as a draw side effect.
    return []


# ================================================================
# 七、SC 构造
# ================================================================
# proto2.json 里有 311 个字段客户端没导出元素类型（tc=null）。抽卡用到其中 9 个，
# 这里按**证据等级**补全 —— 这是**数据修正**，不是改 proto2 的算法。
#
# 证据等级来自 client-flow 的实机 TableType 导出（_docs/s387f_out.txt）：
#   [直接] mMustFiveNum / mSoftId2LotteryNum / mLotteryFixedHeroIdList（键 8、值非 struct）
#   [Lua 语义] mLotteryNum —— PlayerData.S026 里是 `self.m_mLotteryNum[self.m_LotteryID]
#              = msg.iLotteryNum`（整型直赋）⇒ map<8,8>，**不是** map<8,CmdLotteryInit>
#              （我最初按字段名猜的 CmdLotteryInit 已被这条证据推翻）
#   [推断] mAwakePity / mLotteryExtraData 的值类型；10102 tag95 的第二层
# 注意：dump.cs 里**没有**抽卡这组 wire struct（全 dump 只有 380 个 ISdpStruct，
#   CmdLotteryInitAll / Cmd_Lottery_Random_SC / CmdIDNum 一个都不在），
#   它们只活在 Lua 侧 sdplua/ProtoGameStructs —— 所以「查 dump.cs 泛型」这条路不存在。
TC_FIX = {
    "CmdLotteryInitAll": {
        # ★★ 阶段5xx 修正：mLotteryNum 是 map<8, **CmdLotteryInit**>，不是 map<8,8>！
        #   证据（proto2.json struct 表，来自客户端 Lua 侧挖取）：
        #     CmdLotteryInit { iLotteryNum:8, iLeftTenNum:8, iGetMaxStar:8, iChooseUpHero:8 }
        #   而客户端 PlayerData 的 `self.m_mLotteryNum[self.m_LotteryID] = msg.iLotteryNum`
        #   中的 msg 正是 **CmdLotteryInit 元素**（map 的值结构体），取其中的 iLotteryNum。
        #   ⚠️ 曾按 map<8,8>（值=标量）下发 → 客户端按 map<8,CmdLotteryInit> 解析，
        #     期望值字段是 struct(SBeg..)，拿到 varint → 解析错位 → sdp.unpack 抛
        #     → 10102 解包失败 → 卡在「构建泰亚魔幻大陆」64%（用户实测，已回滚）。
        "mLotteryNum": "map:8,CmdLotteryInit",
        "mMustFiveNum": "map:8,CmdIDNum",
        "mLotteryFixedHeroIdList": "map:8,vec:8",
        "mSoftMustFiveNum": "map:8,8",
        "mLotteryExtraData": "map:8,CmdLotteryExtraData",
        "mAwakePity": "map:8,CmdLotteryAwakePity",
        "mSoftId2LotteryNum": "map:8,8",
    },
    "CmdLotteryRecord": {"vHeroBaseId": "vec:8"},
    "CmdLotteryAwakePity": {"vExchangeHero": "vec:8"},
    "Cmd_Lottery_GetFixedHeroIdList_SC": {"mLotteryFixedHeroIdList": "map:8,vec:8"},
    "Cmd_Push_LotteryFixedHeroIdList": {"mLotteryFixedHeroIdList": "map:8,vec:8"},
    "Cmd_Push_LotterySoftMustFiveData": {},
    "Cmd_Soldier_LotteryRecord_SC": {"stRecord": "T:CmdSoldierLotteryAllRecord"},
    "CmdSoldierLotteryAllRecord": {"vRecord": "vec:CmdSoldierLotteryRecord"},
    "Cmd_Lottery_Random_SC": {"mSoftId2LotteryNum": "map:8,8"},
    "CmdLotteryExtraData": {},
}
_TCPATCHED = 0


def _patch_types():
    """把 TC_FIX 应用到 proto2 的内存字段表（幂等；表被重载后会再打一次）。

    ★ 必须同时打两处：`_doc["struct"][名]` 与 `_doc["sc"][op]["fields"]`。
      它们是**两份不同的 list 对象** —— 只打 struct 的话，
      proto2.enc(op, ...) 走的仍是 sc 里的 tc=None，静默写出「有计数没内容」的坏包
      （本轮实测：10708 变成 70 60 01 80，客户端会解析错位）。
    """
    global _TCPATCHED
    st = proto2._doc.get("struct") or {}
    if not st:
        return
    # Official 1.6.46 ProtoGameLottery: tag 9, vector<CmdIDNum>.
    for fields in (st.get('Cmd_Lottery_Random_SC'),
                   proto2._doc.get('sc', {}).get('10702', {}).get('fields')):
        if fields is not None and not any(f.get('name') == 'vShapeCurrencyReward' for f in fields):
            if any(int(f['tag']) == 9 for f in fields):
                raise ValueError('Lottery result tag 9 already used')
            fields.append({'name': 'vShapeCurrencyReward', 'tag': 9, 'tc': 'vec:CmdIDNum'})
    key = sum(len(v or []) for v in st.values())
    if _TCPATCHED == key:
        return
    n = 0
    seen_ids = set()

    def fix(fields, fields_map):
        nonlocal n
        for f in fields or []:
            fix_tc = fields_map.get(f.get("name"))
            if fix_tc and f.get("tc") is None:
                f["tc"] = fix_tc
                n += 1

    for sname, fields_map in TC_FIX.items():
        fix(st.get(sname), fields_map)
        seen_ids.add(id(st.get(sname)))
    for sp in proto2._doc.get("sc", {}).values():
        fields_map = TC_FIX.get(sp.get("name"))
        if fields_map is not None and id(sp.get("fields")) not in seen_ids:
            fix(sp.get("fields"), fields_map)
    _TCPATCHED = key
    if n:
        if os.environ.get("WOR_GACHA_DEBUG") == "1": print("[gacha] proto2 类型补全 %d 个字段" % n, file=sys.stderr)


def enc_wrap(op, values):
    _patch_types()
    return proto2.enc_wrap(op, values)


def enc(op, values):
    _patch_types()
    return proto2.enc(op, values)


# ---- 手写容器段（给 10102 的两个字段用；它们不在 op 应答里，没法走 enc_wrap）
def _elem_int(v):
    """map/vec 里的整型元素 = Pos(tag0)。"""
    from sdp import w_pos
    return w_pos(0, int(v or 0))


def _elem_struct(name, values):
    """map/vec 里的结构元素 = SBeg(0) + 字段 + SEnd(0)（proto2._enc_struct_elem 同构）。"""
    return w_sbeg(0) + proto2.enc_struct(name, values or {}) + w_send(0)


def _map_raw(tag, pairs, val_writer):
    """手写一个 map 段：pairs = [(key, value)]，key 恒为 int。"""
    out = bytearray(w_header(tag, T_MAP))
    out += w_varint(len(pairs))
    for k, v in pairs:
        out += _elem_int(k)
        out += val_writer(v)
    return bytes(out)


def sc_random(res):
    """10702 Cmd_Lottery_Random_SC。

    ★★ 阶段484 定的 id 契约（有实机 Flog + 客户端反汇编双向证据）：
      · `vReward[].iID`     = **itemId**（CData_Item 的键）。英雄物品 = baseId + 18000。
      · `vReward[].iParam`  = **heroUid**（本次新建实例的 iHeroId）；道具恒 0。
      · `stRecord.vHeroBaseId` = **baseId**（PlayerData main/26 自己只做计数/排序，
        卡片走 vReward，所以这里保持 baseId 不动）。
    旧实现把 iID 发成 baseId、iParam 发成 1，客户端 `GetItemCfgById` 查不到 → 整个
    `_LoterySuccessHandler` return（= 点了没反应）；偶尔 baseId 撞上真实道具 id
    （2001/3107/3112）则查得到但 m_HeroID=0（= 动画放了没角色）。
    """
    rewards = [{"iID": int(a), "iNum": int(b), "iParam": proto2.force0(int(c))}
               for a, b, c in res.get("rewards") or []]
    # ★★ 阶段495 闸门：vReward 只允许放**英雄物品**（CData_Item.type == 4）★★
    #   客户端把 vReward 的每一条都当一张翻牌卡绑定，卡槽里只认
    #   `CData_Item.GetValue_ByItemId(iID).m_HeroID`；道具的 m_HeroID 恒为 0，
    #   一旦混进来就会 `GetHeroCfg(0)` → `CData_Unit 主鍵 = 0` → 抛错打断整个
    #   FlipCard 面板（= 卡不翻、英雄照发）。里程碑道具只经 10704 发放，
    #   这里再兜一道：
    #   上游任何一处又往 rewards 里塞道具，也不会把面板打崩（最多少显示一张卡）。
    _idx = gamedata_items_cache()
    rewards = [d for d in rewards
               if (int(d["iID"]) in _idx
                   and (_idx.get(int(d["iID"])) or {}).get("type") == 4)]
    vals = {}
    # ★★ 阶段5xx-fix：抽卡应答里带上**本池进度** ★★
    #   iLeftTenNum 名义上是「剩余十连必得」，但保底面板在应答里也会读它做进度
    #   兜底；旧实现恒填 0 ⇒ 抽完卡界面上还是 0（用户实测）。
    #   这里填 since5（自上次 5★ 的抽数），与 20157/10710 的 iID 同一个口径；
    #   到硬保底时为 0（= 已经进保底）。
    #   mSoftId2LotteryNum：本族共享的普通五星保底进度，与 10102 同源同义。
    try:
        _pid = int(res.get("pool") or 0)
        if _pid:
            _ps = pool_state(_pid)
            _since = int(_ps.get("since5", 0))
            _hard = int(_pity_hard(_pid)) or 0
            vals["iLeftTenNum"] = 0 if (_hard and _since >= _hard) else _since
            # 这里只能发送普通资源家族保底。限定 250 抽保证有独立的
            # mMustFiveNum[poolId] 通道，混入 softId=13 会造成 245/250 倒计数。
            vals["mSoftId2LotteryNum"] = soft_num_map()
    except Exception:  # noqa: BLE001
        pass
    # 恒发：客户端 `table.getn(vReward)` 拿到 nil 会抛（虽然被 xpcall 吞掉，
    # 但那一包之后的处理就全丢了）。空表是合法值。
    vals["vReward"] = rewards
    vals['vShapeCurrencyReward'] = [
        {'iID': int(iid), 'iNum': int(amount), 'iParam': 0}
        for iid, amount in res.get('shapeCurrencyReward', [])]
    if "displayLotteryNum" in res:
        # 专属保证完成时必须原样发送 0，不能用 `or` 回退到历史总抽数。
        vals["iLotteryNum"] = int(res["displayLotteryNum"])
    else:
        vals["iLotteryNum"] = int(res.get("poolNum") or res.get("count") or 1)
    # iLeftTenNum 已在上面按 since5 填好（阶段5xx-fix）；这里不再覆盖成 0
    vals["iTotalLotteryNum"] = int(res.get("total") or 0)
    if res.get("maxStar"):
        vals["iGetMaxStar"] = int(res["maxStar"])
    got = res.get("got") or []
    if got:
        vals["stRecord"] = {
            "vHeroBaseId": [int(g["baseId"]) for g in got],
            "iTime": int(res.get("time") or time.time()),
            "iPoolId": int(res.get("pool") or 1),
        }
    if res.get("awakeScore"):
        vals["uiAwakePityScore"] = int(res["awakeScore"])
    return enc_wrap(OP_RANDOM_SC, vals)


def sc_get_cumulative(reward, cid):
    """10704：领累计奖励（vReward + iId）。"""
    return enc_wrap(OP_CUM_SC, {
        "vReward": [{"iID": int(a), "iNum": int(b), "iParam": int(c)}
                    for a, b, c in (reward or [])],
        "iId": int(cid),
    })


def sc_fixed_list(m):
    """10708：池id -> 固定英雄 id 列表。"""
    return enc_wrap(OP_FIXGET_SC, {"mLotteryFixedHeroIdList": dict(m or {})})


def sc_must_five(m):
    """10710：池id -> CmdIDNum；远古为领主 200 档，其余为普通五星档。

    见 `_must_five_one` 的字段语义说明。空表也要发（客户端按 count 读）。
    """
    return enc_wrap(OP_MUST_SC, {"mMustFiveNum": dict(m or {})})


def sc_choose_up(pid, hero_base_id):
    """10712。"""
    return enc_wrap(OP_UP_SC, {"iPoolId": int(pid), "iHeroBaseId": int(hero_base_id or 0)})


def sc_awake_exchange():
    """10714（空结构即可，客户端 def.new() 补默认值）。"""
    return enc_wrap(OP_AWAKE_SC, {})


def sc_soldier_random(res):
    """30402。"""
    return enc_wrap(OP_SOLDIER_SC, {
        "vReward": [{"iID": int(a), "iNum": int(b), "iParam": P_ITEM}
                    for a, b in res.get("got") or []],
        "uiCumulativeLotteryNum": int(res.get("num") or 0),
    })


def sc_soldier_cum(cid):
    return enc_wrap(OP_SOLDIER_CUM_SC, {"uiLastCumulativeRewardId": int(cid or 0)})


def sc_soldier_record(records):
    """30406 Cmd_Soldier_LotteryRecord_SC。

    ★ 元素是 `CmdSoldierLotteryRecord{vItems, uiTime}`（**不是** CmdSoldierLottery ——
      客户端的 30406 处理器会把 `stRecord.vRecord` 按元素 `uiTime` 排序）。
      `vItems` 的元素类型客户端没导出（tc=null），所以默认发**空列表**：
      空列表排序不报错，而塞错元素类型会让 `table.sort` 比较 nil 时抛错。
      ⇒ 魔兵召唤历史面板暂时是空的，这是**有意的**（宁缺勿错），
        要补就先钉死 vItems 的元素类型。
    """
    out = []
    for r in records or []:
        if isinstance(r, dict) and "uiTime" in r:
            out.append(r)
    return enc_wrap(OP_SOLDIER_REC_SC, {"stRecord": {"vRecord": out}})


def must_five_pushes(res=None):
    """抽卡结算后要推的「保底进度」包：[(op, 字节, 说明)]。

    ★★ 阶段5xx-fix ★★
      以前 handlers / gm_gacha 各自推 `push_must_five(must_five_map())`，
      也就是**每个池一条**的全量 map（实测 575B）。两个后果：
        · 客户端只关心当前池，其余全是噪声（还会覆盖它内存里的别的池）；
        · 结算时若 `_init_pool_ids()` 里没有被抽的池（限量 64 个），
          该池就**根本不在这张 map 里** ⇒ 面板读不到 ⇒ 进度恒 0。
      现在：拿到 draw() 的 res 就只发**本池**一条；拿不到（GM/旧调用）才退回全量。
    """
    out = []
    m = None
    pity = (res or {}).get("pity") if isinstance(res, dict) else None
    if isinstance(pity, dict) and pity.get("entry") and int(pity.get("pool") or 0):
        m = {int(pity["pool"]): dict(pity["entry"])}
    if m is None:
        # 拿不到本次进度（付不起/池不存在/GM 旧调用）。
        # ★ 绝不再退回 `must_five_map()` 全量 map：实测那个包 577B / 64 条，
        #   每条都会覆盖客户端内存里的进度，等于把「别的池」一并刷成 0。
        return []
    try:
        out.append((PUSH_MUST_FIVE, push_must_five(m),
                    "Push_LotteryMustFiveData(%d 池)" % len(m)))
    except Exception:  # noqa: BLE001
        pass
    return out

def push_must_five(m):
    """20157 Cmd_Push_LotteryMustFiveData（结构与 10710 同）。"""
    return enc_wrap(PUSH_MUST_FIVE, {"mMustFiveNum": dict(m or {})})


def push_fixed(m):
    return enc_wrap(PUSH_FIXED, {"mLotteryFixedHeroIdList": dict(m or {})})


def push_soft_five(soft_id, remain):
    return enc_wrap(PUSH_SOFT_FIVE, {"iSoftId": int(soft_id), "iRemainNum": int(remain)})


def soft_must_five_remaining(soft_id, pool_id=None):
    """单个 softId 的普通五星剩余抽数；共享状态是唯一真值。"""
    soft_id = int(soft_id)
    fs = (state().get("pityFamilies", {}).get(str(soft_id)) or {})
    progress = int(fs.get("since5") or 0)
    hard = 150 if soft_id == 201 else int(PITY_FAMILY.get(soft_id, {"hard": 200})["hard"])
    return max(0, hard - progress)


def _active_limited_guarantee_pool(soft_id, now=None):
    """返回当前开放、且复用该 softId 页面槽位的专属保证池。"""
    soft_id = int(soft_id)
    for pool_id in sorted(LIMITED_GUARANTEE_SPECS):
        if int(_soft_id_for(pool_id)) != soft_id:
            continue
        # 未配置成活动的池不能覆盖常驻保底；轮换到别的池后也会在这里恢复。
        if pool_event(pool_id, now) is None:
            continue
        if pool_activity_available(pool_id, now)[0]:
            return int(pool_id)
    return 0


def soft_must_five_display_value(soft_id, pool_id=None, now=None):
    """客户端普通资源家族五星保底的剩余抽数。

    ``pool_id``/``now`` 仅为兼容旧调用保留。限定池的 250 抽专属保证必须走
    ``mMustFiveNum[poolId]``，不能覆盖共享的 softId 通道。
    """
    return soft_must_five_remaining(int(soft_id))


def soft_must_five_map(now=None):
    """softId -> 普通资源家族五星保底剩余抽数。"""
    return {int(soft_id): soft_must_five_remaining(soft_id)
            for soft_id in PITY_FAMILY}


def push_comeback(pid, start_time):
    return enc_wrap(PUSH_COMEBACK, {"uiPoolId": int(pid),
                                   "uiComebackStartTime": int(start_time or time.time())})


def push_awake(pid, score, exchange_heroes=None):
    return enc_wrap(PUSH_AWAKE, {
        "uiLotteryAwakePityid": int(pid),
        "stAwakePity": {"uiAwakeScore": int(score),
                        "vExchangeHero": [int(x) for x in (exchange_heroes or [])]},
    })


# ================================================================
# 八、10102 的两个字段（stLottery tag74 / mLotteryRecord tag95）
# ================================================================
def _init_pool_ids(limit=None):
    """10102 里要带哪些池的状态。

    【为什么必须限量】Lottery 表有 1007 个池，全量 stLottery 实测 **17.7KB** ——
    塞进登录首包既没必要（客户端界面只展示其中几十个），也会把 Role_Init 撑大。
    规则：当前可见池和有存档进度的池必带 → 再按 m_DisplayIndex 补齐 →
    只取有英雄的池 → 通常上限 N。必带项超过 N 时允许突破软上限，
    避免当前活动池的自选和保底状态在登录包里被挤掉。
    WOR_GACHA_INIT_POOLS 可调（设为 0 表示全量）。
    """
    if limit is None:
        limit = int(os.environ.get("WOR_GACHA_INIT_POOLS", "64") or 0)
    st = state()
    have = {int(k) for k, v in st["pools"].items() if int((v or {}).get("num") or 0)}
    visible = set(MAIN_POOL_QUALITIES)
    import gacha_preview
    visible.update(gacha_preview.pool_ids())
    visible.update(int(pid) for pid in active_rotation_pool_specs().keys())
    visible.update(active_beginner_pool_ids())
    cfg0 = event_config()
    event_ids = []
    extra = cfg0.get("extra_legendary") or {}
    if extra.get("pool_id"):
        event_ids.append(extra.get("pool_id"))
    event_ids.extend((row or {}).get("pool_id")
                     for row in (cfg0.get("limited_pools") or [])
                     if isinstance(row, dict))
    for raw_pid in event_ids:
        try:
            pid = int(raw_pid or 0)
        except (TypeError, ValueError):
            continue
        if pid and pool_activity_available(pid)[0]:
            visible.add(pid)

    pool_map = pools()
    mandatory = {pid for pid in (have | visible)
                 if pid in pool_map and pool_map[pid].get("heroes")}
    # 排序：必带项在前（有进度优先）→ 低 id 主池 → 展示序 → id。
    ranked = sorted(pool_map.values(),
                    key=lambda p: (0 if p["id"] in mandatory else 1,
                                   0 if p["id"] in have else 1,
                                   0 if p["id"] in visible else 1,
                                   0 if p["id"] < 1000 else 1,
                                   p["display_index"] or 999, p["id"]))
    out = []
    for p in ranked:
        if not p["heroes"]:
            continue
        out.append(p["id"])
        if limit and len(out) >= limit and mandatory.issubset(out):
            break
    return out


def _must_five_one(pid, ps=None):
    """单个池的 CmdIDNum{iID, iNum, iParam}。

    客户端保底行的字段契约由实机 Lua 反汇编确认：
      iID    = 记录有效标识（必须 > 0，否则整个组件被隐藏）
      iNum   = 距离保底的剩余抽数
      iParam = 本池历史总抽数（保留给兼容调用方）

    如果把 iID 错发成保底上限 200，客户端会直接显示成
    “0 抽内必得、200/200”。
    """
    if ps is None:
        ps = pool_state(pid)
    pid = int(pid)
    if pid == BEGINNER_SACRED_POOL_ID:
        rec = beginner_pool_state()
        used = bool(rec and rec.get("sacredUsed"))
        return {"iID": 1, "iNum": 0 if used else 1,
                "iParam": 1 if used else 0}
    # 独立限定保证页也会读取 mMustFiveNum[poolId]。客户端用
    # ``maximum - iNum`` 渲染这条进度，因此这里必须发送专属保证的
    # 累计/剩余，不能混入同资源家族的普通五星保底。否则普通五星
    # 重置后，250 抽保证会跳回 50/250、65/250 一类错误数值。
    limited = limited_guarantee_snapshot(pid, ps)
    if limited:
        # Panel_LotteryFaction.RefreshNoMaxRoot 只把 iID 当作「有效记录」
        # 开关；页面分子的真实算法是 maximum - iNum。新档进度为 0
        # 时也必须返回正数，否则「250 抽必得」整条会消失。
        return {"iID": 1,
                "iNum": limited_guarantee_remaining(limited),
                "iParam": int(ps.get("num", 0))}
    soft_id = int(_soft_id_for(pid))
    # 远古的普通五星 150 档由 mSoftId2LotteryNum/mSoftMustFiveNum 展示；
    # mMustFiveNum 这一行专门展示独立累计的领主 200 档。
    if soft_id == 201:
        since = int(ps.get("sinceLord", 0))
        hard = int(_pity_lord(pid) or 200)
    else:
        since = int(ps.get("since5", 0))
        hard = int(_pity_hard(pid))
    # ★ 池里根本没有 5★（最高 3★ 的占位/活动池）⇒ 不存在「必得五星进度」。
    #   以前这里照发 200 抽阈值，面板显示的是个永远不会动的假进度。
    try:
        _p = pool(pid)
        if _p is not None and not any(h[2] >= 5 for h in _p["heroes"]):
            hard = 0
            since = 0
    except Exception:  # noqa: BLE001
        pass
    progress = max(0, min(since, hard)) if hard else 0
    return {"iID": progress,
            "iNum": max(0, hard - progress) if hard else 0,
            "iParam": int(ps.get("num", 0))}


def pity_snapshot(pid, ps=None):
    """本池保底快照：{"pool": 池id, "since5": 进度, "entry": CmdIDNum}。

    抽卡失败（付不起 / 池不存在）时 res 里没有 pity，handler 用它补一份，
    保证 10702 / 20157 都能带上真实进度，而不是让面板停在 0。
    """
    pid = int(pid or 0)
    if ps is None:
        ps = pool_state(pid)
    return {"pool": pid, "since5": int(ps.get("since5", 0)),
            "entry": _must_five_one(pid, ps)}


def must_five_map():
    """必得五星计数：池 -> CmdIDNum（字段语义见 `_must_five_one`）。"""
    out = {}
    for pid in _init_pool_ids():
        out[int(pid)] = _must_five_one(pid)
    return out


def lottery_init_map():
    """`mLotteryNum` = 池id -> **CmdLotteryInit**（map<8, CmdLotteryInit>）。

    依据（proto2.json struct 表 + 客户端 Lua，双证据）：
      · CmdLotteryInit { iLotteryNum:8, iLeftTenNum:8, iGetMaxStar:8, iChooseUpHero:8 }
      · PlayerData: `self.m_mLotteryNum[self.m_LotteryID] = msg.iLotteryNum`
        —— msg 是 CmdLotteryInit 元素，客户端取元素的 iLotteryNum 字段。
      · iLeftTenNum（剩余十连必得）客户端按抽数自己算，服务端填 0；
        iChooseUpHero 来自 10711 玩家选定。客户端会用它查询 CData_Item，
        因此这里必须下发英雄物品 ID，不能下发 CData_Unit 的 baseId。
    ⚠️ 曾按 map<8,8>（标量）下发 → 卡登录（见 TC_FIX 注释），勿改回标量。
    """
    out = {}
    for pid in _init_pool_ids():
        ps = pool_state(pid)
        out[int(pid)] = {
            "iLotteryNum": int(ps.get("num", 0)),
            "iLeftTenNum": int(ps.get("since5", 0)),
            "iGetMaxStar": int(ps.get("maxStar", 0)),
            "iChooseUpHero": int(chosen_up_item_id(pool(pid))),
        }
    return out


def awake_pity_map():
    """池组id -> CmdLotteryAwakePity（只带有分数的组，省包体）。"""
    st = state()
    out = {}
    for a in cfg()["awake"]:
        sc = int(st["awake"].get(str(a["id"]), 0))
        if sc:
            out[int(a["id"])] = {"uiAwakeScore": sc, "vExchangeHero": []}
    return out


def soft_num_map(pool_id=None, now=None):
    """softId -> 普通资源家族五星保底累计进度。

    ``pool_id``/``now`` 仅为兼容旧调用保留。限定保证不进入此表。
    """
    st = state()
    fams = st.get("pityFamilies") or {}
    return {int(soft_id): max(
        0, int((fams.get(str(soft_id)) or {}).get("since5") or 0))
        for soft_id in PITY_FAMILY}


def lottery_record_struct():
    """⚠️ 未使用的旧实现 —— 别照着它改。

    真值在 `role_init_fields("full")` 里（它按 **softId** 分组发 map，
    因为客户端 `GetLotteryPoolRecord` 只返回 iSoftId）。这个函数把全部记录揉成
    一条、且不分 softId，形态与客户端期望不符，当前**无调用方**。
    保留仅为兼容可能的外部引用；新代码一律走 role_init_fields。
    """
    recs = state()["records"][-10:]
    if not recs:
        return None
    return {"vHeroBaseId": [int(r["baseId"]) for r in recs],
            "iTime": int(recs[-1].get("t") or time.time()),
            "iPoolId": int(recs[-1].get("poolId") or 1)}


def _elem_vec_of_struct(name, items):
    """vec<struct> 元素（map 的值是内层容器时用）。"""
    out = bytearray(w_header(0, T_VEC))
    out += w_varint(len(items or []))
    for it in items or []:
        out += _elem_struct(name, it)
    return bytes(out)


def role_init_fields(level=None):
    """给 role_init_v2.build_payload 的两个 raw 字段。

    【三档，默认 empty —— 这是本轮最重要的一个安全决定】
      level=None/"empty"：只发 **空结构** `SBeg(74)+SEnd(0)`，不带任何子字段。
        · 为什么必须发一个「有 tag 的空结构」而不是整个省略：客户端 Lua 里是
          `self.m_mLotteryNum = InitData.stLottery.mLotteryNum` —— 字段缺失时
          `InitData.stLottery` 为 nil，索引 nil 会抛错（被上层 pcall 吞掉后
          召唤系统的初始化就整段跳过）。空结构下所有子字段读成 nil，赋值 nil 不报错。
        · 为什么空结构是零风险的：客户端自己的 pack 也是「空容器一律不写字节」，
          所以 `SBeg(74)+SEnd(0)` 正是客户端自己会产出的形态（客户端把它 pack 成
          `7f 4a 80`），**不涉及任何未知元素类型**。
      level="full"：带全部子字段（`mLotteryNum` 等）。里面 6 个容器的元素类型
        客户端没导出，是我按证据等级补的（见 TC_FIX）；**未实机验证**，默认不开。
      level="off"：整个不发（= 阶段478 的行为，作为回滚档）。

    ★ 10102 的 mLotteryRecord(tag95) 只在 full 档发，且是
      map<8, vec<CmdLotteryRecord>> —— client-flow 的实机 TableType 导出证明
      它的值是「匿名表类型」（非 struct 值），按框架语义只能是内层容器。
    """
    _patch_types()
    level = (level or os.environ.get("WOR_RI_LOTTERY", "safe") or "safe").lower()
    if level == "1":
        level = "full"
    if level in ("0", "off", "none"):
        return {}
    out = {"stLottery": w_sbeg(ROLE_INIT_TAG_LOTTERY) + w_send(0)}
    # ★★ 阶段497b：mStatusVar(tag75) 必须跟着 10102 下发 ★★
    #   用户实测「修完免费又开始无限」，日志里一条 20134 都没有 —— 因为 20134
    #   只在「本次请求用掉了免费」时推，**重登后客户端的 mStatusVar 又是空的**，
    #   `GetStatusVar(10)` 回到 0 ⇒ `IsToday(0)`=false ⇒ 免费按钮又亮。
    #   20134 管本次会话，10102 管每次登录，两者缺一不可。
    #   没用过免费时这里返回 b""（不发这个 tag），让客户端走 0 缺省 = 可免。
    _sv = role_init_status_var()
    if _sv:
        out["mStatusVar"] = _sv
    if level == "empty":
        return out

    # ---- safe / full 共用的取值
    vals = {"iTotalLotteryNum": int(state().get("total", 0)),
            "iLastCumulativeRewardId": int(state()["cum"].get("lastId", 0)),
            "mMustFiveNum": must_five_map(),
            "mLotteryFixedHeroIdList": fixed_lists(),
            # ★ 阶段5xx：mLotteryNum（各池累计抽数 → CmdLotteryInit）提到 safe 档。
            #   客户端累计召唤奖励区（"抽 N 抽给奖励"）渲染进度依赖
            #   `self.m_mLotteryNum = InitData.stLottery.mLotteryNum` —— safe 档
            #   不发 ⇒ 抽数 nil ⇒ 累计区整个隐藏（用户实测入口消失）。
            #   类型必须是 map<8,CmdLotteryInit>（曾按 map<8,8> 下发 → 卡登录，
            #   见 TC_FIX / lottery_init_map 注释）；CmdLotteryInit 定义在
            #   proto2.json struct 表（客户端 Lua 挖取），编码由 _patch_types 保证。
            "mLotteryNum": lottery_init_map(),
            # 当前轮换活动若有独立保证，此处按活动页口径覆盖对应 softId。
            "mSoftId2LotteryNum": soft_num_map(),
            # 协议已确认是 map<softId, int>，safe 档也要下发以恢复登录后的保底进度。
            "mSoftMustFiveNum": soft_must_five_map()}
    if level == "full":
        vals.update({
            "mLotteryExtraData": {},                  # CmdLotteryExtraData{uiComebackStartTime}
            "mAwakePity": awake_pity_map(),
        })
    body = proto2.enc_struct("CmdLotteryInitAll", vals)
    out["stLottery"] = w_sbeg(ROLE_INIT_TAG_LOTTERY) + body + w_send(0)
    if level == "full":
        # ★★ 阶段484 修正：map 的**键**必须是 **softId**（卡池组），不是池 id。
        #   客户端 `UI/Form_LotteryDetail main/4`：
        #       m_RecordId = mtActivityData():GetLotteryPoolRecord(m_LotteryId)
        #       m_RecordData[m_RecordId]
        #   而 `ActivityData_LotteryPool main/50` 的 `GetLotteryPoolRecord` 只做一件事：
        #       `return m_ActData54.pool[poolId].iSoftId`
        #   ⇒ 客户端永远用 softId（13/101/201…）去索引，我们却按池 id（1/2/30/20021）
        #   建表 ⇒ 两边永不相等 ⇒ 「召唤记录」面板恒空。
        #   值 `vHeroBaseId` 本身仍是 baseId（Form_LotteryDetail 收进
        #   CommonHeroIcon.SetHeroCard → CData_Unit.GetValue_ByID），名字没骗人。
        #   ⚠️ 同一个 softId 会聚合多个池的记录 —— 这正合客户端语义
        #   （m_RecordData[softId] 是数组，「一组卡池共用一个记录列」）。
        try:
            import actserv
            soft = actserv._soft_id_for
        except Exception:  # noqa: BLE001
            soft = lambda _pid: 0
        recs = {}
        for r in state()["records"][-10:]:
            pid = int(r.get("poolId") or 1)
            key = int(soft(pid) or 0)
            recs.setdefault(key, []).append({
                "vHeroBaseId": [int(r["baseId"])],
                "iTime": int(r.get("t") or time.time()),
                "iPoolId": pid})
        if recs:
            out["mLotteryRecord"] = _map_raw(
                ROLE_INIT_TAG_RECORD, sorted(recs.items()),
                lambda v: _elem_vec_of_struct("CmdLotteryRecord", v))
    return out


def fixed_lists(pool_ids=None):
    """固定英雄列表：默认把入选池（见 _init_pool_ids）的 UP 英雄下发，
    客户端用它做保底/UP 展示。没有 UP 英雄的池整条省略。

    ★★ 阶段484 修正：这里必须发 **itemId**（= baseId + 18000），不是 baseId。
      客户端 `PlayerData main/72`（`_CacheLotteryFixedHeroList`，源码行 1594）
      对它收到的每个值做减法，常量池 **K9 = int 18000**、指令 `SUB R12 = R11 - K9`：
          · 发 itemId → 落地成正的 baseId，存进 m_FixedLotteryHeroIds（正确）
          · 发 baseId → 算成 2019-18000 = **-15981**（非法英雄 id）
            → AddDownloadHeroes 拿不到资源、UP 预下载与保底展示全空（不崩，只是没效果）
      旧实现取 `h[1]`（baseId），是错的；`h[0]` 才是 itemId。
    """
    want = set(pool_ids or _init_pool_ids())
    out = {}
    for pid, p in pools().items():
        if pid not in want:
            continue
        # 页面、抽取和概率公示必须使用同一份有效 UP。自选池同时回显固定活动 UP
        # 与当前自选；协议要求 itemId，不能直接发送 baseId。
        effective = set(effective_up_ids(p))
        lst = [int(h[0]) for h in p.get("heroes") or [] if int(h[1]) in effective]
        if lst:
            out[int(pid)] = lst
    return out


def records():
    return list(state()["records"])


def history():
    return list(state()["history"])


# ================================================================
# 九、自检
# ================================================================
def _selftest():
    global _EVENTS_CACHE, _EVENTS_MTIME
    import tempfile
    import state as _state
    import gamedata
    import hero_roster

    fails = []

    def ck(cond, label, extra=""):
        print("   [%s] %s %s" % ("OK" if cond else "!!", label, extra))
        if not cond:
            fails.append(label)

    selftest_root = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                 ".selftest-temp")
    os.makedirs(selftest_root, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="wor_gacha_", dir=selftest_root)
    _state.SAVE_PATH = os.path.join(tmp, "save.json")
    gamedata._D = None
    gamedata.load()
    gamedata.seed_heroes()

    print("① 配置层")
    # 派生缓存保持原始官方表，不因自检重写；合并与补池都在内存视图完成。
    c = build_cfg(force=False)
    # 1007 个原始池 - MERGE_POOLS 中 3 个已并入主池；轮换专属池保持独立。
    ck(len(c["pools"]) == 1004, "卡池数 = 1004（3 个重复子池已并入主池，轮换池保持独立）",
       "实际 %d" % len(c["pools"]))
    p1 = pool(1)
    limited_ids = _limited_hero_ids()
    expected_main = {}
    for pid, qualities in MAIN_POOL_QUALITIES.items():
        expected_main[pid] = {
            b for b in hero_roster.roster_base_ids()
            if hero_roster.grantable(b)
            and _hero_quality(b) in qualities
            and b not in limited_ids
        }
    ck(p1 is not None and {h[1] for h in p1["heroes"]} == expected_main[1],
       "池1 恰好包含全部合法常驻角色（所有已知限定均排除）",
       "实际 %s / 期望 %s" % (len(p1["heroes"]) if p1 else "无",
                                 len(expected_main[1])))
    # 合并本身的断言：被并入的池必须真的消失，且 7 个独占英雄必须进了宿主池
    ck(pool(20021) is None, "20021 已被合并（配置里不再存在）",
       "pool(20021)=%r" % (pool(20021) is not None))
    _have = {h[1] for h in p1["heroes"]}
    _need = {2169, 2175, 2180, 2182, 2183, 2218, 2219}   # 惊喜召唤的 7 个独占 5★
    ck(_need <= _have, "惊喜召唤的 7 个独占 5★ 已并入池 1",
       "缺 %s" % sorted(_need - _have))
    ck(p1.get("merged_from") == [20021], "池1 记录了 merged_from=[20021]",
       str(p1.get("merged_from")))
    # ★ 阶段485：背景必须是「阵营立绘」prefab，不能落回宝箱面板。
    #   Panel_LotteryBoxes 是唯一走 Lua 的宝箱式面板（UI/Widgets/Lottery/
    #   Panel_LotteryBoxes main/7），它开场就要 m_VideoName 播动态背景；
    #   池 1 的 m_VideoName 是空串 ⇒ log.error + return ⇒ 整屏黑只剩「免费」按钮。
    #   这是玩家实测到的 bug（天降传说黑屏），断言钉住。
    _bg = str(p1.get("bg") or "")
    _vid = str(p1.get("video") or "")
    ck(not (_bg == "Panel_LotteryBoxes" and not _vid),
       "池1 背景不是「宝箱式且无 video」的组合（那会黑屏）",
       "bg=%r video=%r" % (_bg, _vid))
    ck(_bg.startswith("Panel_LotteryFaction_LimitUp"),
       "池1 背景是阵营立绘 prefab（静态 CG，不依赖 video）", repr(_bg))
    bad = [h for h in p1["heroes"] if not battle_attr.valid_stars(h[1])]
    ck(not bad, "池1 英雄 baseId 全部合法", "%d 个非法" % len(bad))
    ck(len(c["guarantees"]) == 72, "保底规则 72 行", str(len(c["guarantees"])))
    ck(len(c["cumulative"]) > 800, "累计奖励 > 800 行", str(len(c["cumulative"])))
    ck(len(c["awake"]) == 40, "觉醒保底 40 行", str(len(c["awake"])))

    expected_counts = {pid: len(ids) for pid, ids in expected_main.items()}
    for pid, expected in expected_counts.items():
        pp = pool(pid)
        have = {h[1] for h in (pp or {}).get("heroes", [])}
        ck(pp is not None and have == expected_main[pid],
           "主池 %d 的安全角色集合完整（%d 名）" % (pid, expected),
           "实际 %s" % (len(pp["heroes"]) if pp else "无"))
        bad = [h for h in (pp or {}).get("heroes", [])
               if not hero_roster.grantable(h[1])
               or h[2] not in MAIN_POOL_QUALITIES[pid]]
        ck(not bad, "主池 %d 无随从/缺图/打码/错误品质角色" % pid,
           "异常 %d" % len(bad))
    eligible = {b for b in hero_roster.roster_base_ids()
                if hero_roster.grantable(b)
                and _hero_quality(b) in MAIN_POOL_QUALITIES[1]}
    for pid in (1, 2):
        have = {h[1] for h in pool(pid)["heroes"]}
        ck((eligible - limited_ids) <= have,
           "主池 %d 包含全部合法常驻角色，限定角色不混入" % pid,
           "缺 %s" % sorted((eligible - limited_ids) - have))
    for pid in MAIN_POOL_QUALITIES:
        leaked = sorted({h[1] for h in pool(pid)["heroes"]} & limited_ids)
        ck(not leaked, "主池 %d 不含任何限定英雄" % pid, "混入 %s" % leaked)

    for pid, target, base_pid in ((20048, 2204, 2),
                                  (20149, 2292, 2),
                                  (49067, 2362, 40001)):
        pp = pool(pid)
        have = {h[1] for h in (pp or {}).get("heroes", [])}
        own_limited = set((pp or {}).get("activity_limited_ids") or [])
        expected = {h[1] for h in pool(base_pid)["heroes"]} | own_limited
        ck(pp is not None and have == expected,
           "限定池 %d = 基础池 %d + 本池限定（共 %d）" %
           (pid, base_pid, len(expected)),
           "实际 %s" % (len(have) if pp else "无"))
        ck((have & limited_ids) == own_limited == {target},
           "限定池 %d 只加入自己的限定英雄 %d" % (pid, target),
           "限定集合 %s" % sorted(have & limited_ids))
        five_weights = {h[1]: w for h, w in _tier_candidates(pp, 5)}
        ups = set(effective_up_ids(pp))
        up_weights = {w for bid, w in five_weights.items() if bid in ups}
        normal_weights = {w for bid, w in five_weights.items() if bid not in ups}
        up_total = sum(w for bid, w in five_weights.items() if bid in ups)
        all_total = sum(five_weights.values())
        actual_share = float(up_total) / all_total if all_total else 0.0
        want_share = float(pp.get("activity_up_share", 0.5))
        ck(bool(ups) and len(up_weights) == 1 and normal_weights <= {1}
           and abs(actual_share - want_share) < 0.02,
           "限定池 %d 的全部 UP 合计约占五星层 %.0f%%" %
           (pid, want_share * 100),
           "UP=%s 权重=%s 实际=%.2f%%" %
           (sorted(ups), sorted(up_weights), actual_share * 100))

    print("①b 自选 UP（与固定活动 UP 合并，共享五星层 UP 总份额）")
    _choose_pool = pool(49067)
    _choose_before = 2233
    _choose_after = next(b for b in choose_hero_ids(_choose_pool) if b != _choose_before)
    _ok, _raw, _bid = set_chosen_up(49067, _choose_before + HERO_ITEM_OFFSET)
    ck(_ok and _raw == _choose_before + HERO_ITEM_OFFSET and _bid == _choose_before
       and chosen_up_base_id(_choose_pool) == _choose_before,
       "自选接口接受客户端 itemId，并标准化为 baseId",
       "ok=%r raw=%d base=%d" % (_ok, _raw, _bid))
    _choose_weights = {h[1]: w for h, w in _tier_candidates(_choose_pool, 5)}
    _chosen_total = sum(_choose_weights.values())
    _effective = set(effective_up_ids(_choose_pool))
    _effective_share = (float(sum(_choose_weights.get(x, 0) for x in _effective)) /
                        _chosen_total if _chosen_total else 0.0)
    ck(_effective == {2362, _choose_before}
       and abs(_effective_share - float(_choose_pool.get("activity_up_share", 0.5))) < 0.02,
       "保存自选后固定姬泽贝尔仍为 UP，两者合计约占 50% 五星层",
       "effective=%s share=%.2f%%" %
       (sorted(_effective), _effective_share * 100))
    _fixed_echo = fixed_lists([49067]).get(49067, [])
    ck({2362 + HERO_ITEM_OFFSET, _choose_before + HERO_ITEM_OFFSET} <= set(_fixed_echo),
       "固定英雄列表同时回显姬泽贝尔和当前自选",
       "fixed=%s" % _fixed_echo)
    _ok2, _raw2, _bid2 = set_chosen_up(49067, _choose_after)
    _choose_weights2 = {h[1]: w for h, w in _tier_candidates(_choose_pool, 5)}
    ck(_ok2 and _bid2 == _choose_after and _choose_weights2.get(_choose_before) == 1
       and _choose_weights2.get(_choose_after, 0) > 1
       and _choose_weights2.get(2362, 0) > 1,
       "更换自选后旧自选恢复普通权重，新自选与固定姬泽贝尔继续 UP",
       "old=%s new=%s fixed=%s" % (_choose_weights2.get(_choose_before),
                                     _choose_weights2.get(_choose_after),
                                     _choose_weights2.get(2362)))

    # Regression: 20135 is the normal-crystal limited pool shown in the
    # activity screenshot.  It must expose the same native selector contract
    # as the previously repaired selectable pools, including itemId echo and
    # persisted login state.
    _nerissa_pool = pool(20135)
    _nerissa_choices = choose_hero_ids(_nerissa_pool)
    _nerissa_before = 2285
    _nerissa_after = next(b for b in _nerissa_choices if b != _nerissa_before)
    _nerissa_ok, _nerissa_raw, _nerissa_bid = set_chosen_up(
        20135, _nerissa_before + HERO_ITEM_OFFSET)
    ck(_nerissa_ok and _nerissa_bid == _nerissa_before
       and chosen_up_item_id(_nerissa_pool) == _nerissa_before + HERO_ITEM_OFFSET,
       "奈理莎池允许自选并用 itemId 回显当前英雄",
       "choices=%s selected=%s" % (len(_nerissa_choices), _nerissa_bid))
    ck(set(effective_up_ids(_nerissa_pool)) == {2285, _nerissa_before},
       "奈理莎池保存自选后固定 UP 与自选同时生效")
    _nerissa_ok2, _nerissa_raw2, _nerissa_bid2 = set_chosen_up(
        20135, _nerissa_after)
    ck(_nerissa_ok2 and _nerissa_bid2 == _nerissa_after
       and chosen_up_item_id(_nerissa_pool) == _nerissa_after + HERO_ITEM_OFFSET,
       "奈理莎池更换自选后仍能正确回显",
       "selected=%s" % _nerissa_bid2)

    # Regression for the old _pick_must implementation: it used each hero's
    # source-table weight instead of the effective tier weight.  The four
    # choices below deliberately include source weights 80, 10 and 1.
    _must_checks = {}
    _random_state = random.getstate()
    random.seed(49067)
    for _selected in (2175, 2211, 2233, 2302):
        _set_ok, _raw, _base = set_chosen_up(49067, _selected)
        _normal = {h[1]: w for h, w in _tier_candidates(_choose_pool, 5)}
        _must_counts = {2362: 0, _selected: 0}
        for _ in range(6000):
            _picked = _pick_must(_choose_pool)
            if _picked and int(_picked[1]) in _must_counts:
                _must_counts[int(_picked[1])] += 1
        _must_total = sum(_must_counts.values())
        _must_share = (float(_must_counts[_selected]) / _must_total
                       if _must_total else 0.0)
        _must_checks[_selected] = (_normal.get(2362), _normal.get(_selected),
                                   _must_share)
        ck(_set_ok and _normal.get(2362) == _normal.get(_selected)
           and 0.45 <= _must_share <= 0.55,
           "自选 %d：普通五星与必得五星均和姬泽贝尔等权" % _selected,
           "weights=%s/%s must=%.2f%%" %
           (_normal.get(2362), _normal.get(_selected), _must_share * 100))
    random.setstate(_random_state)

    print("② 概率层")
    pr = pool_probabilities(p1)
    ck(abs(sum(pr["tiers"].values()) - 100.0) < 0.01, "品质概率和 = 100%",
       str(pr["tiers"]))
    ancient_tiers = pool_probabilities(pool(40001))["tiers"]
    limited_ancient_tiers = pool_probabilities(pool(49067))["tiers"]
    ck(limited_ancient_tiers == ancient_tiers
       and abs(float(limited_ancient_tiers.get("5", 0)) - 0.5) < 0.0001,
       "远古限定轮换池继承常驻远古池品质概率（实际抽取与页面一致）",
       "40001=%s 49067=%s" % (ancient_tiers, limited_ancient_tiers))
    ck(all(0 < h["prob"] < 100 for h in pr["heroes"]), "单英雄概率均在 (0,100)%")
    ck(equal_hero_odds(), "同品质角色等概率默认开启")
    ck(not _up_rotate_enabled() and not _current_ups(1),
       "天降传说默认无私服人工轮换 UP")
    for pid in expected_counts:
        pp = pool(pid)
        for q in sorted({h[2] for h in pp["heroes"]}, reverse=True):
            effective = {w for _h, w in _tier_candidates(pp, q)}
            ck(effective == {1}, "池%d %d★ 有效角色权重全部为 1" % (pid, q),
               str(effective))
    ancient_lords = [h for h in pool(40001)["heroes"]
                     if h[2] == 5 and h[1] in _lord_ids()]
    ck(len(ancient_lords) == 21, "常驻远古池保留 21 名合法五星领主（限定领主已排除）",
       "实际 %d" % len(ancient_lords))
    limited_ancient_lords = [h for h in pool(49067)["heroes"]
                             if h[2] == 5 and h[1] in _lord_ids()]
    ck(len(limited_ancient_lords) == 22,
       "姬泽贝尔限定池补回目标后有 22 名合法五星领主候选",
       "实际 %d" % len(limited_ancient_lords))

    # 固定随机种子做五星内部抽样；这不验证品质概率，只防止候选权重再次失衡。
    random_state = random.getstate()
    random.seed(512)
    five_counts = {h[1]: 0 for h, _w in _tier_candidates(p1, 5)}
    for _ in range(100000):
        five_counts[_pick_in_tier(p1, 5)[1]] += 1
    random.setstate(random_state)
    five_mean = 100000.0 / len(five_counts)
    five_deviation = max(abs(n - five_mean) / five_mean for n in five_counts.values())
    ck(five_deviation < 0.25, "五星内部 10 万次抽样近似均匀（最大偏差 < 25%）",
       "最大偏差 %.2f%%" % (five_deviation * 100.0))

    print("③ 抽样 3000 次（不写档模型：只统计品质分布）")
    cnt = {}
    for _ in range(3000):
        q = _roll_quality_dry(p1)
        cnt[q] = cnt.get(q, 0) + 1
    tot = sum(cnt.values())
    ok_tiers = True
    for q, want in pr["tiers"].items():
        got = 100.0 * cnt.get(int(q), 0) / tot
        if abs(got - want) > 3.0:
            ok_tiers = False
        print("        品质 %s: 期望 %.2f%% 实测 %.2f%%" % (q, want, got))
    ck(ok_tiers, "3000 次抽样与设定概率一致（±3%）")

    print("④ 抽卡引擎（写档 + 保底）")
    r = draw(1, 10)
    ck(r["ok"], "10 连成功", r["msg"][:60])
    ck(len(r["got"]) == 10, "返回 10 个结果", str(len(r["got"])))
    # ★ 阶段5xx-fix：十连保底默认**关闭**（官服标准池没有「十连必出 5★」，
    #   pity_cfg()["ten"]=0，见其 docstring）。以前这条断言无条件要求十连出 5★，
    #   跟模块自己的设计相反，属于历史遗留的假红。现在按开关判：
    if pity_cfg()["ten"] > 0:
        ck(any(g["quality"] >= pity_cfg()["ten_quality"] for g in r["got"]),
           "十连内至少一个 %d★（PITY_TEN 开启）" % pity_cfg()["ten_quality"],
           "实际最高 %d★" % max(g["quality"] for g in r["got"]))
    else:
        ck(True, "十连保底已关闭（TEN 不开启，不断言十连必出高星）")
    base_before = len(gamedata.heroes())
    r2 = draw(1, 1)
    ck(len(gamedata.heroes()) == base_before + 1
       and len(r2.get("heroes") or []) == 1,
       "每次召唤都创建独立英雄实例")
    ck(not r2.get("dupes"), "召唤不再把重复英雄转成魂石或金币")
    ck(r2["got"][0]["name"], "抽到的英雄有名字", r2["got"][0]["name"])
    # ★ 阶段5xx-fix：⑤ 会 reset 并改状态，⑦ 又要 `r` 的**完整 vReward**。
    #   以前 ⑦ 直接用 ④ 的 `r`，而 ⑤ 之后 `r` 早被覆盖/清档 —— 那几条断言一直假红。
    #   这里把一份确定含英雄条目的结果留出来给 ⑦ 用。
    r_contract = draw(1, 1)
    #   每抽都应有一条带 heroUid 的英雄卡；兜底仅防前置用例清空结果。
    _g0 = (r_contract.get("got") or [None])[0]
    if _g0 and not (r_contract.get("rewards") or []):
        r_contract["rewards"] = [(_g0["itemId"], 1, 0)]

    print("⑤ 家族硬保底（官服 CommonConfig：英灵 200 / 神圣 20 / 远古 150+200）")
    for pid, want in ((1, _pity_hard(1)), (30, _pity_hard(30)), (40001, _pity_legend(40001))):
        if pool(pid) is None:
            continue
        reset(pid)
        five_at = 0
        for i in range(1, want + 12):
            rr = draw(pid, 1)
            if rr["got"] and rr["got"][0]["quality"] >= 5 and not five_at:
                five_at = i
                break
        ck(0 < five_at <= want, "池%d：%d 抽内必出 5★" % (pid, want), "第 %d 抽出" % five_at)

    print("⑤b 保底进度（iID=当前累计 / iNum=还差几抽）")
    reset(1)
    e0 = _must_five_one(1)
    ck(e0["iID"] == 0 and e0["iNum"] == _pity_hard(1),
       "新档：进度 0，还差满额", str(e0))
    _a = 0
    for _ in range(5):
        _r = draw(1, 1)
        if _r["got"] and _r["got"][0]["quality"] >= 5:
            break
        _a += 1
    e1 = _must_five_one(1)
    ck(e1["iID"] == _a, "抽 %d 次（无 5★）后累计进度 = 次数" % _a, str(e1))
    ck(e1["iNum"] == _pity_hard(1) - _a,
       "还差几抽随进度递减", str(e1))
    ck(e1["iParam"] == int(pool_state(1).get("num", 0)),
       "iParam 保留本池累计抽数（兼容旧读法）", str(e1))
    _lot = draw(1, 1)
    ck(bool((_lot.get("pity") or {}).get("entry")),
       "draw() 结果带本池保底快照（20157 只发这一个池）", str(_lot.get("pity")))
    _pushes = must_five_pushes(_lot)
    ck(len(_pushes) == 1 and _pushes[0][0] == PUSH_MUST_FIVE,
       "must_five_pushes 只发 1 条 20157", "n=%d" % len(_pushes))
    # 池里没有 5★ ⇒ 不存在「必得五星进度」（以前照发 200 抽阈值，面板是假进度）
    _p99 = pool(20099) or {}
    _e99 = _must_five_one(20099)
    ck((not _p99.get("heroes")) or any(h[2] >= 5 for h in _p99["heroes"])
       or (_e99["iID"] == 0 and _e99["iNum"] == 0),
       "无 5★ 的池：上限和进度都为 0（不发假进度）", str(_e99))

    print("⑤c 同资源活动池共享保底")
    reset(2)
    _f13 = pity_family_state(2)
    _f13["since5"] = 37
    _f13["sinceLord"] = 19
    ck(pity_family_state(20149) is _f13
       and pool_state(20149)["since5"] == 37,
       "英灵池 2 与哪吒池 20149 共用 softId=13 保底",
       "2=%s 20149=%s" % (pool_state(2)["since5"], pool_state(20149)["since5"]))
    ck(soft_num_map(2).get(13) == 37 and soft_must_five_remaining(13, 2) == 163,
       "英灵页面直接读取共享保底 37/200，不累加各池历史抽数",
       "progress=%s remain=%s" % (soft_num_map(2).get(13),
                                      soft_must_five_remaining(13, 2)))
    reset(40001)
    _f201 = pity_family_state(40001)
    _f201["since5"] = 83
    _f201["sinceLord"] = 121
    ck(pity_family_state(49067) is _f201
       and pool_state(49067)["since5"] == 83
       and pool_state(49067)["sinceLord"] == 121,
       "远古池 40001 与姬泽贝尔池 49067 共用 150/200 双保底",
       "40001=%s 49067=%s" % (pool_state(40001)["since5"],
                                pool_state(49067)["since5"]))
    _anc_ui = _must_five_one(49067)
    ck(soft_num_map().get(201) == 83 and soft_must_five_map().get(201) == 67,
       "远古普通五星页面显示共享进度 83/150",
       "progress=%s remain=%s" % (soft_num_map().get(201), soft_must_five_map().get(201)))
    ck(_anc_ui["iID"] == 121 and _anc_ui["iNum"] == 79,
       "远古领主页面独立显示 121/200，不被普通五星重置",
       str(_anc_ui))

    print("⑤c-1 远古 150/200 双保底边界")
    reset(40001)
    _f201 = pity_family_state(40001)
    _f201["since5"] = 149
    _f201["sinceLord"] = 37
    _anc150 = draw(40001, 1, free=True)
    _anc150_got = (_anc150.get("got") or [{}])[0]
    ck(int(_anc150_got.get("quality") or 0) >= 5
       and str(_anc150_got.get("source") or "").startswith("pity_legend(150)")
       and int(pity_family_state(40001).get("since5") or 0) == 0,
       "远古第 150 抽确定触发五星传说保底并清零五星进度",
       "got=%s state=%s" % (_anc150_got, pity_family_state(40001)))

    reset(40001)
    _f201 = pity_family_state(40001)
    _f201["since5"] = 7
    _f201["sinceLord"] = 199
    _anc200 = draw(40001, 1, free=True)
    _anc200_got = (_anc200.get("got") or [{}])[0]
    ck(int(_anc200_got.get("baseId") or 0) in _lord_ids()
       and str(_anc200_got.get("source") or "").startswith("pity_hard(200)")
       and int(pity_family_state(40001).get("sinceLord") or 0) == 0,
       "远古第 200 抽确定触发传说领主保底并清零领主进度",
       "got=%s state=%s" % (_anc200_got, pity_family_state(40001)))

    print("⑤c-2 绯尔沙 250 抽专属保证（与资源家族保底分开）")
    _ancient_before_limited = copy.deepcopy(pity_family_state(40001))
    reset(20048)
    state()["events"].pop("limitedGuarantee", None)
    # 旧档即使已有 53 次本池历史抽数，新建立的专属保证也必须从 0 开始。
    # 同时移除本轮自检可能留下的目标英雄记录，确保测试的是未完成状态。
    state()["records"] = [
        row for row in state().get("records") or []
        if not (int(row.get("poolId") or 0) == 20048
                and int(row.get("baseId") or 0) == 2204)
    ]
    pool_state(20048)["num"] = 53
    _limited_before = limited_guarantee_snapshot(20048)
    ck(_limited_before["count"] == 0 and _limited_before["maximum"] == 250
       and _limited_before["_state"].get("schemaVersion") == 3,
       "旧档历史总抽数 53 不迁入专属保证，页面从 0/250 开始",
       str(_limited_before))

    # v1 曾把历史总抽数写进 count。未完成的错误状态只能一次性归零；升级后的
    # v2 状态随后必须保留真实进度，不能每次读取都再次清空。
    state()["events"]["limitedGuarantee"]["20048"] = {
        "poolId": 20048, "heroId": 2204, "count": 52, "claimed": False,
    }
    _limited_migrated = limited_guarantee_snapshot(20048)
    ck(_limited_migrated["count"] == 0
       and _limited_migrated["_state"].get("schemaVersion") == 3,
       "旧版错误进度 52/250 首次读取时归零并升级到循环状态",
       str(_limited_migrated))

    # v2 的 claimed 曾把后续抽数永久锁在 0。升级时按最近一次目标英雄之后的
    # 同池记录恢复，其他池的记录不能混入专属进度。
    _limited_records_before_recovery = list(state().get("records") or [])
    state()["records"].extend([
        {"poolId": 20048, "baseId": 2204, "itemId": 20204, "q": 5, "t": 100},
        {"poolId": 20048, "baseId": 2001, "itemId": 20001, "q": 3, "t": 101},
        {"poolId": 2, "baseId": 2002, "itemId": 20002, "q": 3, "t": 102},
        {"poolId": 20048, "baseId": 2003, "itemId": 20003, "q": 3, "t": 103},
        {"poolId": 20048, "baseId": 2004, "itemId": 20004, "q": 3, "t": 104},
    ])
    state()["events"]["limitedGuarantee"]["20048"] = {
        "poolId": 20048, "heroId": 2204, "count": 0, "claimed": True,
        "claimedAt": 100, "schemaVersion": 2,
    }
    _limited_recovered = limited_guarantee_snapshot(20048)
    ck(_limited_recovered["count"] == 3
       and not _limited_recovered["claimed"]
       and _limited_recovered["_state"].get("schemaVersion") == 3,
       "v2 锁死状态按最近一次绯尔沙后的三次同池抽卡恢复为 3/250",
       str(_limited_recovered))
    state()["records"] = _limited_records_before_recovery
    _limited_recovered["_state"].update({
        "count": 0, "claimed": False, "schemaVersion": 3,
    })

    # 强制下一抽命中一个非绯尔沙五星，验证普通五星只重置共享五星保底，
    # 不会重置 250 抽专属计数。
    _limited_pool = pool(20048)
    _non_target_five = next(
        h for h in _limited_pool["heroes"]
        if int(h[2]) >= 5 and int(h[1]) != 2204)
    _saved_pick_in_tier = globals()["_pick_in_tier"]
    try:
        globals()["_pick_in_tier"] = lambda _p, _q: (
            _non_target_five if int(_q) == 5 else _saved_pick_in_tier(_p, _q))
        pity_family_state(20048)["since5"] = _pity_hard(20048) - 1
        _limited_non_target_draw = draw(20048, 1, free=True)
    finally:
        globals()["_pick_in_tier"] = _saved_pick_in_tier
    _limited_non_target_got = (_limited_non_target_draw.get("got") or [{}])[0]
    _limited_after_non_target = limited_guarantee_snapshot(20048)
    ck(int(_limited_non_target_got.get("quality") or 0) >= 5
       and int(_limited_non_target_got.get("baseId") or 0) != 2204
       and _limited_after_non_target["count"] == 1
       and not _limited_after_non_target["claimed"],
       "抽到非 UP 五星后专属进度保持并继续累加到 1/250",
       "got=%s state=%s" % (_limited_non_target_got, _limited_after_non_target))

    _limited_must_five = _must_five_one(20048)
    ck(_limited_must_five.get("iID") == 1
       and _limited_must_five.get("iNum") == 249,
       "mMustFiveNum 使用有效标识 1 + 专属剩余 249，页面显示 1/250",
       str(_limited_must_five))

    # mMustFiveNum 是专属 250 抽保证的唯一数据源。softId=13 的
    # mSoftId2LotteryNum / mSoftMustFiveNum / 20234 必须继续表示普通英灵保底；
    # 将专属剩余 249 混入这些字段会让客户端显示 1 抽后变成 249/250 或 245/250。
    _falcia_day = int(datetime.datetime(
        2026, 11, 3, 12, 0,
        tzinfo=datetime.timezone(datetime.timedelta(hours=8))).timestamp())
    _limited_soft_value = soft_must_five_display_value(13, 20048)
    ck(_limited_soft_value == 200
       and soft_must_five_map(now=_falcia_day).get(13) == 200
       and soft_num_map(20048).get(13) == 0
       and soft_num_map(now=_falcia_day).get(13) == 0,
       "绯尔沙专属保证不覆盖普通 softId=13 的 0/200 保底",
       "draw=%s login=%s random=%s ordinaryRemain=%s" %
       (_limited_soft_value, soft_must_five_map(now=_falcia_day).get(13),
        soft_num_map(20048).get(13),
        soft_must_five_remaining(13, 20048)))
    try:
        from sdp import parse_struct as _parse_limited_soft
        _limited_push = push_soft_five(13, _limited_soft_value)
        _limited_push_fields, _limited_push_used = _parse_limited_soft(_limited_push)
        _limited_push_top = (_limited_push_fields[0].value
                             if len(_limited_push_fields) == 1
                             else _limited_push_fields)
        _limited_push_data = {f.tag: f.value for f in _limited_push_top}
        ck(_limited_push_used == len(_limited_push)
           and _limited_push_data.get(0) == 13
           and _limited_push_data.get(1) == 200,
            "20234 只下发普通 softId=13 的剩余 200，不污染专属保证",
           str(_limited_push_data))
    except Exception as _e:  # noqa: BLE001
        ck(False, "20234 专属进度回读异常", repr(_e))

    try:
        from sdp import parse_struct as _parse_limited_random
        _limited_body = sc_random(_limited_non_target_draw)
        _limited_fields, _limited_used = _parse_limited_random(_limited_body)
        _limited_top = (_limited_fields[0].value if len(_limited_fields) == 1
                        else _limited_fields)
        _limited_wire_num = next((f.value for f in _limited_top if f.tag == 1), None)
        _limited_wire_left = next((f.value for f in _limited_top if f.tag == 2), None)
        ck(_limited_used == len(_limited_body) and _limited_wire_num == 54
           and (_limited_wire_left or 0) == 0
           and int(_limited_non_target_draw.get("poolNum") or 0) == 54,
            "10702 下发本池累计 54 + 普通五星进度 0，不承载专属保证",
            "num=%s left=%s poolNum=%s" % (_limited_wire_num, _limited_wire_left,
                                      _limited_non_target_draw.get("poolNum")))
    except Exception as _e:  # noqa: BLE001
        ck(False, "10702 专属进度回读异常", repr(_e))

    _limited_after_non_target["_state"].update({
        "count": 249, "claimed": False, "schemaVersion": 3,
    })
    _limited_draw = draw(20048, 1, free=True)
    _limited_got = (_limited_draw.get("got") or [{}])[0]
    _limited_after = limited_guarantee_snapshot(20048)
    ck(int(_limited_got.get("baseId") or 0) == 2204
       and str(_limited_got.get("source") or "").startswith("limited_guarantee(250)")
       and _limited_after["claimed"] and _limited_after["count"] == 0
       and _limited_draw.get("displayLotteryNum") == 55,
       "第 250 抽确定获得绯尔沙，专属保证计数立即归零",
       "got=%s state=%s" % (_limited_got, _limited_after))
    _limited_completed_init = lottery_init_map().get(20048, {})
    _limited_completed_must_five = _must_five_one(20048)
    ck(_limited_completed_init.get("iLotteryNum") == 55
       and _limited_completed_init.get("iLeftTenNum") == 0,
       "绯尔沙保证完成后登录仍下发正常池累计，专属进度仅由 mMustFiveNum 归零",
       str(_limited_completed_init))
    ck(_limited_completed_must_five.get("iID") == 1
       and _limited_completed_must_five.get("iNum") == 250,
       "绯尔沙完成后保留有效标识并将剩余数恢复 250，页面显示 0/250",
       str(_limited_completed_must_five))

    # 完成标记只描述上一抽，不得再次永久锁死。下一抽即使是非目标五星，也要
    # 从新一轮 1/250 开始累计。
    _saved_pick_in_tier = globals()["_pick_in_tier"]
    try:
        globals()["_pick_in_tier"] = lambda _p, _q: (
            _non_target_five if int(_q) == 5 else _saved_pick_in_tier(_p, _q))
        pity_family_state(20048)["since5"] = _pity_hard(20048) - 1
        _limited_next_draw = draw(20048, 1, free=True)
    finally:
        globals()["_pick_in_tier"] = _saved_pick_in_tier
    _limited_next_got = (_limited_next_draw.get("got") or [{}])[0]
    _limited_next = limited_guarantee_snapshot(20048)
    _limited_next_wire = _must_five_one(20048)
    ck(int(_limited_next_got.get("baseId") or 0) != 2204
       and _limited_next["count"] == 1
       and not _limited_next["claimed"]
       and _limited_next_wire.get("iID") == 1
       and _limited_next_wire.get("iNum") == 249,
       "绯尔沙归零后的下一抽重新累计为 1/250，不再锁死在 0",
       "got=%s state=%s wire=%s" %
       (_limited_next_got, _limited_next, _limited_next_wire))
    ck(pity_family_state(40001) == _ancient_before_limited,
       "绯尔沙专属保证不改动远古 150/200 双保底",
       "before=%s after=%s" % (_ancient_before_limited, pity_family_state(40001)))

    print("⑤c-3 北京时间每日轮换不清共享保底")
    _tz8 = datetime.timezone(datetime.timedelta(hours=8))
    _day0 = int(datetime.datetime(2026, 11, 3, 12, 0, tzinfo=_tz8).timestamp())
    _day1 = int(datetime.datetime(2026, 11, 4, 12, 0, tzinfo=_tz8).timestamp())
    _rot0 = active_rotation_pool_specs(_day0)
    _rot1 = active_rotation_pool_specs(_day1)
    pity_family_state(2)["since5"] = 67
    _family_before = copy.deepcopy(pity_family_state(2))
    active_rotation_pool_specs(_day1)
    ck(20048 in _rot0 and 20053 in _rot1 and 20048 not in _rot1,
       "蓝抽限定池按北京时间每天从绯尔沙轮换到格温德琳",
       "11-03=%s 11-04=%s" % (sorted(_rot0), sorted(_rot1)))
    ck(pity_family_state(2) == _family_before,
       "跨日只切换活动池，不清空英灵共享保底",
       "before=%s after=%s" % (_family_before, pity_family_state(2)))

    print("⑤d 天降传说首次五星 1+1（同活动仅一次，换期恢复）")
    _saved_events = copy.deepcopy(event_config())
    _saved_events_mtime = _EVENTS_MTIME
    _test_events = copy.deepcopy(_saved_events)
    _test_extra = _test_events.setdefault("extra_legendary", {})
    _test_extra.update({"enabled": True, "pool_id": 1,
                        "event_key": "selftest-extra-a",
                        "begin": int(time.time()) - 60,
                        "end": int(time.time()) + 3600,
                        "min_stage": 1001009, "min_account_days": 0})
    _EVENTS_CACHE = _test_events
    # event_config() 用 mtime 判断是否需要重读；保持与当前文件一致即可使用测试副本。
    try:
        _EVENTS_MTIME = os.path.getmtime(EVENTS_PATH)
    except OSError:
        _EVENTS_MTIME = None
    try:
        gamedata.set_stage_score(1001009, 3)
        reset(1)
        state()["events"] = {}
        pity_family_state(1)["since5"] = _pity_hard(1) - 1
        _total0 = int(state()["total"])
        _num0 = int(pool_state(1)["num"])
        _x1 = draw(1, 1, free=True, strict_activity=True)
        ck(_x1.get("ok") and len(_x1.get("got") or []) == 2
           and bool(_x1.get("extraLegendary")),
           "本期第一次正常出五星时额外随机获得 1 名五星",
           "got=%d extra=%r" % (len(_x1.get("got") or []),
                                  bool(_x1.get("extraLegendary"))))
        ck(int(state()["total"]) == _total0 + 1
           and int(pool_state(1)["num"]) == _num0 + 1
           and int(pity_family_state(1)["since5"]) == 0,
           "额外五星不增加抽数，也不再次改动保底",
           "total=%d poolNum=%d since5=%d" % (state()["total"],
                                                pool_state(1)["num"],
                                                pity_family_state(1)["since5"]))

        pity_family_state(1)["since5"] = _pity_hard(1) - 1
        _x2 = draw(1, 1, free=True, strict_activity=True)
        ck(len(_x2.get("got") or []) == 1 and not _x2.get("extraLegendary"),
           "同一期后续五星不再追加", "got=%d" % len(_x2.get("got") or []))

        _test_extra["event_key"] = "selftest-extra-b"
        pity_family_state(1)["since5"] = _pity_hard(1) - 1
        _x3 = draw(1, 1, free=True, strict_activity=True)
        ck(len(_x3.get("got") or []) == 2 and bool(_x3.get("extraLegendary")),
           "更换 event_key 代表新一期，1+1 可再次触发",
           "got=%d" % len(_x3.get("got") or []))

        _test_extra["event_key"] = "selftest-extra-ten"
        reset(1)
        pity_family_state(1)["since5"] = _pity_hard(1) - 1
        _total10 = int(state()["total"])
        _num10 = int(pool_state(1)["num"])
        _x10 = draw(1, 10, free=True, strict_activity=True)
        ck(len(_x10.get("got") or []) == 11
           and len(_x10.get("rewards") or []) == 11,
           "十连首次出金返回 11 名英雄（10 抽 + 赠送五星）",
           "got=%d rewards=%d" % (len(_x10.get("got") or []),
                                    len(_x10.get("rewards") or [])))
        ck(int(state()["total"]) == _total10 + 10
           and int(pool_state(1)["num"]) == _num10 + 10,
           "十连赠送五星不计入总抽数与本池抽数",
           "total+%d poolNum+%d" % (int(state()["total"]) - _total10,
                                      int(pool_state(1)["num"]) - _num10))
        try:
            from sdp import parse_struct as _parse_extra
            _extra_body = sc_random(_x10)
            _extra_fields, _extra_used = _parse_extra(_extra_body)
            _extra_top = (_extra_fields[0].value if len(_extra_fields) == 1
                          else _extra_fields)
            _extra_rw = next((f.value for f in _extra_top if f.tag == 0), None)
            ck(_extra_used == len(_extra_body) and _extra_rw and _extra_rw[0] == 11,
               "10702 可完整编码并回读 11 张英雄卡",
               "n=%s bytes=%d" % (_extra_rw[0] if _extra_rw else None,
                                    len(_extra_body)))
        except Exception as _e:  # noqa: BLE001
            ck(False, "10702 的 11 张英雄卡编码异常", repr(_e))
    finally:
        _EVENTS_CACHE = _saved_events
        _EVENTS_MTIME = _saved_events_mtime

    print("⑥ SC 字节可回读")
    from sdp import parse_struct
    for name, body in (("10702", sc_random(r)), ("10704", sc_get_cumulative([(4, 5, 0)], 1)),
                       ("10708", sc_fixed_list({1: [2004]})),
                       ("10710", sc_must_five({1: {"iID": 0, "iNum": 90}})),
                       ("10712", sc_choose_up(1, 2004)),
                       ("10714", sc_awake_exchange()),
                       ("30402", sc_soldier_random({"got": [(88020, 1)], "num": 1})),
                       ("30404", sc_soldier_cum(1)),
                       ("30406", sc_soldier_record([])),
                       ("20157", push_must_five({1: {"iID": 0, "iNum": 88}})),
                       ("20185", push_fixed({1: [2004]})),
                       ("20234", push_soft_five(1, 5)),
                       ("20294", push_awake(1, 3))):
        try:
            fs, used = parse_struct(body)
            ck(used == len(body), "%s 字节自洽" % name, "%dB" % len(body))
        except Exception as e:  # noqa: BLE001
            ck(False, "%s 解析异常" % name, repr(e))

    print("⑦ 阶段484 的 id 契约（vReward: iID=itemId / iParam=heroUid）")
    # 这一组断言就是防「又回退成 baseId + iParam=1」的：真回退了这四条会立刻红。
    rc = r_contract
    if not rc.get("rewards") or not rc.get("got"):
        # ★ 抽卡必然带英雄：rewards 为空只可能是状态被前面的用例清过。
        #   此时重置池 1 再抽，保证这一组断言检查的是**真包**而不是空包。
        reset(1)
        rc = draw(1, 1)
    if not rc.get("rewards") and rc.get("got"):
        g = rc["got"][0]
        rc["rewards"] = [(g["itemId"], 1, 0)]
    body_c = sc_random(rc)
    # ★ 阶段5xx-fix：parse_struct 返回 (fields, 新位置)。以前这句是 `fs_c, _ = ...`，
    #   而块级 `_` 紧接着又被解包赋成位置下标 —— 后面取 fs_c[0] 拿到的其实是 None，
    #   于是「10702 恒带 vReward」这几条断言长期**假红**。这里把位置单独命名。
    fs_c, _ = parse_struct(body_c)       # [修复] 以前误写成单取，fs_c 拿到了“新位置”整数
    top_c = fs_c[0].value if len(fs_c) == 1 else fs_c

    rw = None
    for f in top_c:
        if f.tag == 0:
            rw = f.value
    ck(rw is not None and rw[0] > 0, "10702 恒带 vReward（空表也要发）",
       "n=%s" % (rw[0] if rw else None))
    ents = []
    for e in (rw[1] if rw else []):
        d = {}
        for g in (e.value if hasattr(e, "value") else e):      # noqa: F402
            d[g.tag] = g.value
        ents.append(d)
    ck(bool(ents), "抽卡有奖励条目", "%d 条" % len(ents))
    # vReward 的每条召唤结果都是英雄：iID 是英雄 itemId，iParam 是本次
    # 创建的独立 heroUid。累计里程碑道具通过主动推送发放，不混进翻牌列表。
    _pool_items = {h[0] for h in (pool(1) or {}).get("heroes") or []}
    hers = [d for d in ents if int(d.get(0, 0)) in _pool_items]
    ck(len(hers) == rc["count"], "每抽都有一条英雄 vReward",
       "英雄条目=%d / 总=%d" % (len(hers), len(ents)))
    ck(all(int(d.get(0, 0)) > HERO_ITEM_OFFSET for d in hers),
       "英雄条目 iID 是 itemId（> 18000），不是 baseId",
       [d.get(0) for d in hers])
    # iParam>0 的条目数必须正好等于抽数和本次新建的实例数。
    _new = [d for d in hers if int(d.get(2, 0) or 0) > 0]
    ck(len(_new) == rc["count"] == len(rc.get("heroes") or []),
       "每条 iParam 都指向一个新建英雄实例",
       "iParam>0=%d / 新建实例=%d"
       % (len(_new), len(rc.get("heroes") or [])))
    uids = [int(d.get(2, 0)) for d in _new]
    ck(len(set(uids)) == len(uids), "新建实例的 heroUid 互不相同", uids)
    # iID 必须真的能在 Item 表命中（客户端 GetItemCfgById 的唯一判据），英雄条目还必须是 type=4
    idx_c = gamedata_items_cache()
    miss = [int(d.get(0, 0)) for d in ents if int(d.get(0, 0)) not in idx_c]
    ck(not miss, "vReward.iID 全部命中 CData_Item", "miss=%s" % (miss,))
    nothero = [int(d.get(0, 0)) for d in hers
               if (idx_c.get(int(d.get(0, 0))) or {}).get("type") != 4]
    ck(not nothero, "英雄条目的 itemId 在 CData_Item 里确实是英雄（type=4）",
       "异常=%s" % (nothero,))
    # ★★ 阶段495：vReward 里**一条道具都不能有**（用户实测 bug 的根因）★★
    #   客户端把 vReward 逐条当翻牌卡，卡槽只认 m_HeroID；道具的 m_HeroID=0
    #   ⇒ `CData_Unit 主鍵 = 0` → FlipCard 抛错 → 卡不翻（英雄却已入库）。
    #   所以这条断言不是"风格检查"，是"面板能不能翻"的硬闸门。
    _items_in_rw = [int(d.get(0, 0)) for d in ents if int(d.get(0, 0)) not in _pool_items]
    ck(not _items_in_rw, "vReward 里没有道具条目（每条都得能当英雄卡渲染）",
       "混入道具=%s" % (_items_in_rw,))
    ck(all((idx_c.get(int(d.get(0, 0))) or {}).get("type") == 4 for d in ents),
       "vReward 全部条目在 CData_Item 里都是 type=4（英雄）",
       "非 type4=%s" % ([int(d.get(0, 0)) for d in ents
                         if (idx_c.get(int(d.get(0, 0))) or {}).get("type") != 4],))

    print("⑦b 重复召唤保留独立英雄实例")
    _original_pool_heroes = list(p1["heroes"])
    _target = _original_pool_heroes[0]
    _target_bid = int(_target[1])
    gamedata.add_hero(_target_bid)
    _before_total = len(gamedata.heroes())
    _before_same = sum(1 for row in gamedata.heroes()
                       if int(row["iBaseId"]) == _target_bid)
    try:
        import hero_bag
        from unittest.mock import patch
        p1["heroes"] = [_target]
        reset(1)
        # Earlier cases may fill the test save; this case needs one free slot.
        with patch.object(hero_bag, 'get_capacity', return_value=_before_total + 1):
            _repeat = draw(1, 1, free=True)
    finally:
        p1["heroes"] = _original_pool_heroes
    _after_same = sum(1 for row in gamedata.heroes()
                      if int(row["iBaseId"]) == _target_bid)
    ck(len(gamedata.heroes()) == _before_total + 1
       and _after_same == _before_same + 1,
       "重复召唤新增一个同 baseId、不同 uid 的实例")
    ck(len(_repeat.get("heroes") or []) == 1 and not _repeat.get("dupes"),
       "重复召唤不转换魂石或金币")
    ck(bool(_repeat.get("rewards"))
       and int(_repeat["rewards"][0][2]) > 0,
       "重复英雄 vReward.iParam 携带真实 heroUid")
    state()
    ck(sum(1 for row in gamedata.heroes()
           if int(row["iBaseId"]) == _target_bid) == _after_same,
       "再次载入抽卡状态不会自动去重")

    _card_before = gamedata.item_count(int(_target[0]))
    _total_before = len(gamedata.heroes())
    try:
        p1['heroes'] = [_target]
        with patch.object(hero_bag, 'get_capacity', return_value=_total_before):
            _stored = draw(1, 1, free=True)
    finally:
        p1['heroes'] = _original_pool_heroes
    ck(not _stored.get('heroes') and len(gamedata.heroes()) == _total_before
       and gamedata.item_count(int(_target[0])) == _card_before + 1
       and _stored['rewards'][0][2] == 0,
       '满背包的重复召唤进入保管箱，结算保留显式零 UID')

    print("⑧ 10102 的 stLottery / mLotteryRecord（三档）")
    fe = role_init_fields("empty")
    ck(fe.get("stLottery") == w_sbeg(ROLE_INIT_TAG_LOTTERY) + w_send(0),
       "empty 档 = 有 tag 的空结构",
       (fe.get("stLottery") or b"").hex(" "))
    ck("mLotteryRecord" not in fe, "empty 档不带 mLotteryRecord")
    ck(role_init_fields("0") == {}, "0 档什么都不发（回滚档）")
    ff = role_init_fields("full")
    ck("stLottery" in ff and len(ff["stLottery"]) > 8, "full 档 stLottery 有内容",
       "%dB" % len(ff.get("stLottery", b"")))
    ck("mLotteryRecord" in ff, "full 档带 mLotteryRecord",
       "%dB" % len(ff.get("mLotteryRecord", b"")))
    n_ok = 0
    for k, v in ff.items():
        sbeg = w_sbeg(ROLE_INIT_TAG_LOTTERY) if k == "stLottery" else None
        if sbeg is not None and v.startswith(sbeg) and v.endswith(w_send(0)):
            n_ok += 1
        elif k == "mLotteryRecord" and v.endswith(b"\x80"):
            n_ok += 1
    ck(n_ok == len(ff), "full 档两段都自带 tag 头且收口", "%d/%d" % (n_ok, len(ff)))

    # ★ 阶段484：mLotteryRecord 的 map **键必须是 softId**（不是池 id）。
    #   客户端 GetLotteryPoolRecord(poolId) 只返回 iSoftId，再用它索引记录表。
    #   这条断言直接读字节：map 头 6f 5f <cnt> 之后就是「键」(Pos tag0 = 00 <varint>)。
    try:
        import actserv as _as
        rec = ff.get("mLotteryRecord") or b""
        pid0 = int(state()["records"][-1].get("poolId") or 1) if state()["records"] else 1
        want_soft = int(_as._soft_id_for(pid0) or 0)
        # 键编码 = w_pos(0, key) = 00 <varint key>
        key_bytes = bytes([0x00]) + w_varint(want_soft)
        ck(rec.startswith(b"\x6f\x5f") and key_bytes in rec[:12],
           "mLotteryRecord 的 map 键是 softId（不是池 id）",
           "池%d → softId=%d 期望键字节=%s 实际头=%s"
           % (pid0, want_soft, key_bytes.hex(" "), rec[:10].hex(" ")))
    except Exception as _e:  # noqa: BLE001
        ck(False, "mLotteryRecord 键空间断言执行失败", repr(_e))

    # ★ 阶段484：固定英雄列表必须发 itemId（客户端会 -18000 落地成 baseId）。
    fl = fixed_lists()
    allv = [v for lst in fl.values() for v in lst]
    ck(bool(allv) and all(int(v) >= HERO_ITEM_OFFSET for v in allv),
       "fixed_lists 发的是 itemId（>=18000）；发 baseId 客户端会算出负数",
       "范围 %s..%s" % (min(allv) if allv else None, max(allv) if allv else None))

    print("⑨ 状态落档")
    gamedata.flush()
    got = _state.get("player") or {}
    ck(isinstance(got.get("gacha"), dict), "gacha 已落档")
    ck(got.get("gacha", {}).get("total", 0) > 0, "总抽数 > 0",
       str(got.get("gacha", {}).get("total")))

    print("⑩ 新手每日免费（阶段496：免费抽数不能无限用）")
    # 用户实测 bug：「天降传说的免费抽数，用了之后还会继续免费」。
    # 根因有两条，缺一条都修不掉：
    #   ① 服务端从没发过 StatusVar[10]，客户端 LastFreeLottyIsNotToday() 恒 true
    #      ⇒ 免费按钮永远亮着；
    #   ② 玩家召唤水晶为 0，而 strict=False 时「付不起也放行」⇒ 点了就白抽。
    # 这一组断言把两条都钉住，回退任何一条都会立刻红。
    _fp = free_pool_ids()
    ck(bool(_fp) and 1 in _fp, "FreeCrystalPool 解析出池 id 且含池 1（天降传说）",
       "n=%d" % len(_fp))
    _st = state()
    _st["freeSummon"] = {}
    ck(free_available(1), "初始：池1 今天可免")
    _r1 = draw(1, 1, use_new_role_free=True)
    ck(_r1.get("usedFree") is True, "点免费且放行 ⇒ usedFree=True",
       "usedFree=%r" % _r1.get("usedFree"))
    ck(_r1.get("spent") is False, "免费那一抽不扣费",
       "spent=%r cost=%r" % (_r1.get("spent"), _r1.get("cost")))
    ck(free_used_today(1) and not free_available(1), "存档记住今天已用，可免变 False")
    _r2 = draw(1, 1, use_new_role_free=True)
    ck(_r2.get("usedFree") is False,
       "★ 再点免费**不再放行**（这正是用户报的 bug 的正面判据）",
       "usedFree=%r" % _r2.get("usedFree"))
    _pb = push_free_summon(1)
    _pf, _ = parse_struct(_pb)
    _pd = {f.tag: f.value for f in (_pf[0].value if len(_pf) == 1 else _pf)}
    ck(_pd.get(0) == FREE_SUMMON_STATUS_VAR,
       "20134 iVarType = %d（StatusVarType_NewRoleLastFreeSummonTimestamp）"
       % FREE_SUMMON_STATUS_VAR, str(_pd.get(0)))
    # ★ 必须发时间戳，不能发 1：IsToday(1) 也是 false，发 1 等于什么都没改
    ck(int(_pd.get(1) or 0) > 1700000000,
       "20134 iValue 是当前时间戳（发 1 无效：IsToday(1)=false）", str(_pd.get(1)))
    _st["freeSummon"][str(1)] = {"day": "2000-01-01", "used": 1}
    ck(free_available(1), "跨天（日期串不等）自动复位为可免")
    _st["freeSummon"] = {}

    print("⑪ 十连按客户端 vUsed 扣（阶段497：不能偷扣钻石）")
    # 用户实测：「十连抽完之后抽数还是不消耗，依旧无限抽」。
    # 根因：召唤界面按钮按 `m_ItemExpend × count` 算文案（水晶×10），
    #   而服务端按 `_cost_for()` 拿 `m_ItemExpend2=[4,88]` 扣**钻石**。
    #   钻石在召唤界面看不见 ⇒ 玩家只看到"水晶没少"，以为没扣钱。
    #   客户端把"这单要付什么"写在 10701 的 vUsed(tag2) 里，照它扣才对。
    ck(_cost_from_used([(8, 10)]) == [(8, 10)], "vUsed 正常条目被采纳")
    ck(_cost_from_used([]) == [], "空 vUsed 返回 []（调用方退回配置推算）")
    ck(_cost_from_used([(0, 5), (8, 0), (None, None)]) == [],
       "vUsed 里的垃圾条目被丢弃", str(_cost_from_used([(0, 5), (8, 0)])))
    import gamedata as _gd
    _st["freeSummon"] = {}
    # ★ 先把水晶补够。不够扣时 `strict=False` 会走「付不起也放行」，cost 就是 []，
    #   那样测的是"放行"而不是"按 vUsed 扣" —— 会假红。
    _gd.add_item(8, 10)
    _c0 = _gd.item_count(8)
    _d0 = int(_gd.currency().get("diamond") or 0)
    _r3 = draw(1, 10, used_items=[(8, 10)])
    ck(_r3.get("cost") == [(8, 10)],
       "★ 十连 cost = [(8,10)]（水晶 10 个），不是 [(4,88)]（钻石 88）",
       str(_r3.get("cost")))
    # 十连跨过累计里程碑时可能同时奖励召唤水晶；净变化要把这笔合法奖励加回。
    _crystal_reward = sum(int(num) for c0 in (_r3.get("cumulative") or [])
                          for iid, num in (c0.get("rewards") or []) if int(iid) == 8)
    ck(_gd.item_count(8) == _c0 - 10 + _crystal_reward,
       "水晶扣除 10 个（累计奖励另计）",
       "%d -> %d，累计返还 %d" % (_c0, _gd.item_count(8), _crystal_reward))
    ck(all(int(i) != 4 for i, _n in (_r3.get("cost") or [])),
       "抽卡费里没有钻石（钻石只可能因里程碑奖励变多）", str(_r3.get("cost")))
    ck(int(_gd.currency().get("diamond") or 0) >= _d0, "钻石没有被当成抽卡费扣掉",
       "%d -> %d" % (_d0, _gd.currency().get("diamond")))
    # ★ 付不起必须拒绝：不拒的话玩家又能无限抽（strict_pay 是玩家入口的硬闸门）
    _r4 = draw(1, 10, used_items=[(8, 99999)], strict_pay=True)
    ck(_r4.get("ok") is False, "strict_pay 下付不起 ⇒ ok=False（不再白抽）",
       str(_r4.get("msg")))
    _r5 = draw(1, 10, used_items=[(8, 99999)])
    ck(_r5.get("ok") is True and _r5.get("unpaid") is True,
       "不传 strict_pay（GM/自检）仍放行，但如实标记 unpaid",
       "ok=%r unpaid=%r" % (_r5.get("ok"), _r5.get("unpaid")))

    print("⑫ 新人领航包的付费传说水晶可用于新手神圣召唤")
    _beginner = beginner_pool_state()
    _beginner["sacredUsed"] = False
    _base22 = _gd.item_count(22)
    _paid31 = _gd.item_count(31)
    if _base22:
        _gd.add_item(22, -_base22)
    _gd.add_item(31, 1)
    _before31 = _gd.item_count(31)
    _sacred = draw(BEGINNER_SACRED_POOL_ID, 1, strict_pay=True)
    ck(_sacred.get("ok") is True,
       "只有付费水晶 31 时神圣单抽成功", str(_sacred.get("msg")))
    ck(_sacred.get("ask") == [(22, 1)] and _sacred.get("cost") == [(31, 1)],
       "逻辑价格仍为 22，但实际正确扣除礼包发出的 31",
       "ask=%r cost=%r" % (_sacred.get("ask"), _sacred.get("cost")))
    ck(_gd.item_count(31) == _before31 - 1,
       "付费传说水晶恰好减少 1", "%d -> %d" % (
           _before31, _gd.item_count(31)))

    print()
    if fails:
        print("FAILED %d: %s" % (len(fails), fails))
        return 1
    print("ALL PASS")
    return 0


def _roll_quality_dry(p):
    """只摇品质、不改状态（自检统计用）。"""
    return _pick_weighted(sorted(pool_tier_weights(p).items()))


if __name__ == "__main__":
    sys.exit(_selftest())
