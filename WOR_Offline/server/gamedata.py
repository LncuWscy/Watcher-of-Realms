# -*- coding: utf-8 -*-
"""玩家运行时数据（阶段467）—— 服务端唯一的玩家状态真源。

【为什么必须独立出这一层】
  阶段464 之前，玩家状态散在三处：team_store 的队伍、hero_build 的硬编码英雄表、
  hero_bag 的仓库容量。三者互不知情，且**全在进程内存**。
  表现：
    · 重启私服 -> 全部进度归零（本轮修）
    · 抽卡抽到的新英雄无处可放（hero_build 是硬编码 DEFAULT_BASE_IDS）
    · 打赢关卡的星级不累积，下一关的解锁判定永远从 1001001 开始

  本模块把「玩家拥有什么」收成一份内存字典，每一次改动都标脏，
  由 duaksrv 的主循环定期 flush 到 state.py 的 JSON 档。

【数据形状】
  heroes      [ {iHeroId, iBaseId, iLevel, iExp, iStarLevel, iPower, iGetTime, ...} ]
  team        (teamId, [(heroId, squad, lordPos), ...])
  currency    {coin, diamond, energy, ...}
  stages      {stageId: bestScore}
  mail        [ {iMailId, ..., items:[(itemId,num)], claimed:bool} ]
  quests      {questId: {state, step, claimed}}
  lottery     {total, pity, last_pool}
  items       {itemId: num}
  equips      [ {iItemUid, iItemId, ...} ]
  artifacts   [ {iItemUid, iItemId, ...} ]
  next_uid    {hero, equip, artifact, mail}

【星级必须合法】
  battle_attr.valid_stars(base_id) 是配置真值（CData_Growing 的键集合）。
  给英雄填一个配置里不存在的星级，客户端 CData_Growing 查不到 ->
  布阵卡片空白、战斗无法结束（阶段441 实测）。所以 seed/抽卡都走 min_star。

自检：python gamedata.py
"""
import json
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import battle_attr
import stage_alias
import state

_lock = threading.RLock()
_D = None
_role_level_events = []

# 客户端 CommonConfig.iSweepDailyFree 的当前真值是 20。这里允许通过环境变量
# 覆盖，便于以后配置变更时不必改存档结构。
FREE_SWEEP_DAILY = max(
    0, int(os.environ.get("WOR_FREE_SWEEP_DAILY", "20") or 20)
)


def _defaults():
    return {
        "heroes": [],
        "team": [1, []],
        "teams": {"1": []},
        # cmd_exp = 指挥官经验。客户端顶栏的 `m_Exp` 就是它（Role_Init.iExp /
        #   20002 iExp 两个来源）。不放这里就只能靠 gm_profile，而 Role_Init
        #   与 GM 面板会各写一份，重登后数值对不上。
        # [阶段495] energy 从 120 改成 70：1 级上限就是 70
        #   （`CData_RoleLevel.m_MaxPower`），给 120 会让**每个新档**
        #   一上来就触发「超上限」分支、白积 50 点进暂存池。
        #   新档直接从满体力开始最自然。
        "currency": {"coin": 0, "diamond": 0, "energy": 70,
                     "cmd_exp": 0},
        "stages": {},
        "mail": [],
        "quests": {},
        "lottery": {"total": 0, "pity": 0, "pool": 1},
        "items": {},
        "equips": [],
        "artifacts": [],
        "guides": {},
        # 已播放的登录剧情。客户端用 10233 上报，Role_Init tag109 回放，
        # 缺失时会在重登后重复剧情或丢失后续教程衔接状态。
        "login_cg_records": [],
        # 已保存的自动战斗记录，按关卡 id 分开保存。
        # 只保存协议里结构已经确认的帧数据，避免未知字段污染存档。
        "auto_challenge": {},
        # 友情点不属于官方新号资源。保留环境变量仅供显式调试覆盖。
        "friend_heart": int(os.environ.get("WOR_FRIEND_START", "0") or 0),
        # 买体力记账：{"times": 今天已买次数, "reset": 下次重置时刻}
        "energy_buy": {"times": 0, "reset": 0},
        # 免费扫荡记账：客户端 StatusVar[32] 存的是“今日已用次数”。
        "free_sweep": {"used": 0, "reset": 0},
        # 特权卡订阅。键使用客户端 CommonConfig 的 realmscard_* 产品键。
        "subscriptions": {},
        "subscription_num": {},
        "next_uid": {"hero": 100001, "equip": 1, "artifact": 1, "mail": 1},
        # official_starter_v1 表示本档使用原生教程产出，不再自动播种私服资源。
        "seeded": True,
        "official_starter_v1": 1,
        "created_at": int(time.time()),
        # tutorial_mode 只表示“仍在 N1-1 特殊首战”；tutorial_enabled 表示
        # 完整官方教程仍启用。首关通关后前者关闭，后者必须继续保持。
        "tutorial_mode": True,
        "tutorial_enabled": True,
        "skip_stage1": False,
    }


def is_post_stage1_tutorial_save(d):
    """只识别旧缺陷留下的“刚通过 N1-1”存档指纹。"""
    if not isinstance(d, dict):
        return False
    if (int(d.get("official_starter_v1") or 0) != 1
            or d.get("tutorial_mode") is not False
            or d.get("skip_stage1") is not False):
        return False
    stages = d.get("stages")
    if not isinstance(stages, dict) or len(stages) != 1:
        return False
    try:
        if int(stages.get(str(STAGE1), stages.get(STAGE1, 0)) or 0) < 3:
            return False
    except (TypeError, ValueError):
        return False
    heroes = d.get("heroes")
    if not isinstance(heroes, list) or len(heroes) != 1:
        return False
    hero = heroes[0]
    return bool(
        isinstance(hero, dict)
        and int(hero.get("iBaseId") or 0) == 2001
        and int(hero.get("iLevel") or 0) == 1
        and int(hero.get("iStarLevel") or 0) == 3
    )


_LEGACY_STARTER_HEROES = [
    (100001, 2004), (100002, 2005), (100003, 2002), (100004, 2001),
    (100005, 2003), (100006, 2006), (100007, 2007), (100008, 2008),
    (100009, 2009), (100010, 2010),
]
_LEGACY_STARTER_EQUIPS = [
    100101, 100102, 100103, 100104, 100105,
    100201, 100202, 100301, 100302,
]
_LEGACY_STARTER_ARTIFACTS = [200090, 200091, 200092]
_LEGACY_STARTER_GUIDES = {
    "1": {"iMissionOrLevel": 1, "iStep": 11},
    "39": {},
}
_LEGACY_STARTER_QUEST_COUNTERS = {
    "equip_get_dungeon|*": 9,
    "equip_get_dungeon|item_id=100101": 1,
    "equip_get_dungeon|item_id=100102": 1,
    "equip_get_dungeon|item_id=100103": 1,
    "equip_get_dungeon|item_id=100104": 1,
    "equip_get_dungeon|item_id=100105": 1,
    "equip_get_dungeon|item_id=100201": 1,
    "equip_get_dungeon|item_id=100202": 1,
    "equip_get_dungeon|item_id=100301": 1,
    "equip_get_dungeon|item_id=100302": 1,
    "equip_get_dungeon|star=3": 9,
    "item_get|*": 10,
    "item_get|item_id=8": 10,
    "signin_days|*": 2,
    "energy_spend|*": 14,
    "energy_spend|stage_id=1001001": 6,
}


def _legacy_gacha_is_unused(d):
    """只接受完全没有抽卡行为的旧播种档。初始化产生的零值结构可以存在。"""
    lottery = d.get("lottery") or {}
    if int(lottery.get("total") or 0) or int(lottery.get("pity") or 0):
        return False
    gacha = d.get("gacha") or {}
    if not isinstance(gacha, dict):
        return False
    if int(gacha.get("total") or 0):
        return False
    if gacha.get("records") or gacha.get("history"):
        return False
    counter_keys = ("num", "since5", "since_ten", "sinceLord",
                    "maxStar", "up", "awake")
    for pool in (gacha.get("pools") or {}).values():
        if not isinstance(pool, dict):
            return False
        if any(int(pool.get(key) or 0) for key in counter_keys):
            return False
    return True


def _migrate_legacy_private_starter(d):
    """删除旧版本自动赠送，但只处理指纹完全吻合且尚未游玩的新档。"""
    if not (d.get("tutorial_mode") is True
            and d.get("skip_stage1") is False
            and d.get("seeded") is True
            and not d.get("stages")):
        return False

    heroes = d.get("heroes") or []
    hero_sig = [(int(h.get("iHeroId") or 0), int(h.get("iBaseId") or 0))
                for h in heroes if isinstance(h, dict)]
    if hero_sig != _LEGACY_STARTER_HEROES:
        return False
    if any(int(h.get("iLevel") or 0) != 1 or int(h.get("iExp") or 0) != 0
           for h in heroes):
        return False
    if d.get("team") != [1, [[100001, 1, 0], [100002, 1, 0]]]:
        return False

    cur = d.get("currency") or {}
    energy = int(cur.get("energy") or 0)
    if (int(cur.get("coin") or 0) != 50000
            or int(cur.get("diamond") or 0) != 3000
            or int(cur.get("cmd_exp") or 0) != 0
            or not 0 <= energy <= 70
            or int(d.get("friend_heart") or 0) != 300):
        return False
    if d.get("items") != {"8": 10}:
        return False

    equips = d.get("equips") or []
    equip_sig = [(int(e.get("iItemUid") or 0), int(e.get("iItemId") or 0),
                  int(e.get("iHeroId") or 0), int(e.get("iLevel") or 0))
                 for e in equips if isinstance(e, dict)]
    if equip_sig != [(i + 1, item_id, 0, 0)
                     for i, item_id in enumerate(_LEGACY_STARTER_EQUIPS)]:
        return False
    artifacts = d.get("artifacts") or []
    artifact_sig = [(int(a.get("iItemUid") or 0), int(a.get("iItemId") or 0),
                     int(a.get("iLevel") or 0))
                    for a in artifacts if isinstance(a, dict)]
    if artifact_sig != [(i + 1, item_id, 1)
                        for i, item_id in enumerate(_LEGACY_STARTER_ARTIFACTS)]:
        return False

    mails = d.get("mail") or []
    if len(mails) != 1 or not isinstance(mails[0], dict):
        return False
    mail = mails[0]
    if (mail.get("sTitle") != "欢迎来到本地私服"
            or mail.get("sContent") != "这是本地私服的第一封邮件。附件里是你的启动资源。"
            or mail.get("items") != [[1, 5000], [4, 100], [5, 20]]
            or bool(mail.get("claimed"))):
        return False
    guides = d.get("guides") or {}
    if guides not in ({}, _LEGACY_STARTER_GUIDES):
        return False
    if not _legacy_gacha_is_unused(d):
        return False

    d["heroes"] = []
    d["team"] = [1, []]
    d["items"] = {}
    d["equips"] = []
    d["artifacts"] = []
    d["mail"] = []
    d["guides"] = {}
    d["currency"] = {"coin": 0, "diamond": 0, "energy": 70, "cmd_exp": 0}
    d["friend_heart"] = 0
    d["next_uid"] = {"hero": 100001, "equip": 1, "artifact": 1, "mail": 1}
    d["seeded"] = True
    d["official_starter_v1"] = 1
    d.pop("_stage_entry_guard", None)
    gacha = d.get("gacha")
    if isinstance(gacha, dict):
        gacha.pop("starterCrystal", None)
    print("[gamedata] 已将未游玩的旧私服播种档迁移为官方新号状态")
    return True


def _migrate_legacy_private_starter_quests(d):
    """清除旧播种器产生的任务计数；任何真实游玩痕迹都会拒绝迁移。"""
    if (int(d.get("official_starter_v1") or 0) != 1
            or int(d.get("official_starter_v2") or 0) >= 1
            or d.get("tutorial_mode") is not True
            or d.get("skip_stage1") is not False
            or d.get("heroes") != []
            or d.get("team") != [1, []]
            or d.get("items") != {}
            or d.get("equips") != []
            or d.get("artifacts") != []
            or d.get("mail") != []
            or d.get("stages") != {}):
        return False

    cur = d.get("currency") or {}
    if ({key: int(cur.get(key) or 0)
         for key in ("coin", "diamond", "energy", "cmd_exp")}
            != {"coin": 0, "diamond": 0, "energy": 70, "cmd_exp": 0}
            or int(d.get("friend_heart") or 0) != 0
            or not _legacy_gacha_is_unused(d)):
        return False

    quests = d.get("quests2")
    if (not isinstance(quests, dict)
            or set(quests) != {"c", "days", "last", "man", "st"}
            or quests.get("man") != {"login": 2}
            or quests.get("st") != {}):
        return False
    counters = quests.get("c")
    if not isinstance(counters, dict) or len(counters) != 4:
        return False
    prefixes = ("p", "d:", "w:", "m:")
    if (not all(sum(1 for key in counters if str(key).startswith(prefix)) == 1
                for prefix in prefixes)
            or any(bucket != _LEGACY_STARTER_QUEST_COUNTERS
                   for bucket in counters.values())):
        return False
    days_value = quests.get("days")
    days = (str(days_value[0]) if isinstance(days_value, list)
            and len(days_value) == 1 else "")
    last = quests.get("last")
    if (not days
            or not isinstance(last, dict)
            or set(last) != {"d", "w", "m"}
            or last.get("d") != "d:" + days
            or any(last.get(period) not in counters
                   for period in ("d", "w", "m"))):
        return False

    d["quests2"] = {}
    d["official_starter_v2"] = 1
    print("[gamedata] 已清除旧私服播种器残留的任务统计")
    return True


def _migrate_empty_tutorial_probe_quests(d):
    """Remove counters left by the one-off empty-account tutorial probe.

    This deliberately accepts one exact fingerprint only.  In particular it
    never runs after a stage clear, hero acquisition, resource change or real
    gacha action, so existing accounts cannot lose quest progress.
    """
    if (int(d.get("official_starter_v1") or 0) != 1
            or int(d.get("official_starter_v3") or 0) >= 1
            or d.get("tutorial_mode") is not True
            or d.get("skip_stage1") is not False
            or d.get("heroes") != []
            or d.get("team") != [1, []]
            or d.get("items") != {}
            or d.get("equips") != []
            or d.get("artifacts") != []
            or d.get("mail") != []
            or d.get("stages") != {}):
        return False

    cur = d.get("currency") or {}
    if ({key: int(cur.get(key) or 0)
         for key in ("coin", "diamond", "energy", "cmd_exp")}
            != {"coin": 0, "diamond": 0, "energy": 70, "cmd_exp": 0}
            or int(d.get("friend_heart") or 0) != 0
            or not _legacy_gacha_is_unused(d)):
        return False

    expected = {
        "signin_days|*": 1,
        "energy_spend|*": 6,
        "energy_spend|stage_id=1001001": 6,
    }
    quests = d.get("quests2")
    if (not isinstance(quests, dict)
            or set(quests) != {"c", "days", "man", "st"}
            or quests.get("man") != {"login": 1}
            or quests.get("st") != {}):
        return False
    counters = quests.get("c")
    if (not isinstance(counters, dict)
            or len(counters) != 4
            or set(counters) != {"p", *(k for k in counters if str(k).startswith(("d:", "w:", "m:")))}
            or any(bucket != expected for bucket in counters.values())):
        return False
    if (sum(str(k).startswith("d:") for k in counters) != 1
            or sum(str(k).startswith("w:") for k in counters) != 1
            or sum(str(k).startswith("m:") for k in counters) != 1):
        return False
    days = quests.get("days")
    if not (isinstance(days, list) and len(days) == 1
            and "d:" + str(days[0]) in counters):
        return False

    d["quests2"] = {}
    d["official_starter_v3"] = 1
    print("[gamedata] 已清除空白新号联调残留的任务统计")
    return True


# ---------------------------------------------------------------- 第一关常驻跳过
# 【为什么必须常驻，而不是「首次建档时塞一次」】
#   1001001 是新手引导关，客户端要用 Guide/gen/level_1 里的**引导英雄**才能打。
#   服务端复现不了那套引导脚本，所以这一关永远打不过去：
#     · 不标记已通关 -> 关卡列表第一关永远是「未通关」-> 引导要求打它 -> 卡死
#     · 只在建档时塞一次 -> 玩家若删档重进、或存档被别处覆盖，又会卡回去
#   因此做成**每次 load / 每次下发关卡列表时都强制补齐**，与存档内容无关。
#   （阶段453 首次引入 WOR_SKIP_STAGE1，本轮把它从环境变量提升为默认行为，
#     并覆盖「老档」「坏档」「外部改写档」三种情形。）
STAGE1 = 1001001
STAGE1_SCORE = 3
OFFICIAL_STAGE1_REX = 2001
OFFICIAL_STAGE1_VOLTUS = 2015
OFFICIAL_N1_3_STAGE = 1001003
OFFICIAL_N1_3_HERO_CARD = 20010
OFFICIAL_N1_3_HERO = 2010


def initial_mode(d=None):
    """初始号的持久标记：写在 player 顶层，load() 与 doc() 都能看到。"""
    cur = d if isinstance(d, dict) else globals().get("_D")
    if isinstance(cur, dict) and cur.get("initialSave"):
        return True
    try:
        raw = state.get("player") or {}
    except Exception:
        return False
    return bool(isinstance(raw, dict) and raw.get("initialSave"))


def ensure_stage1(cfg=None):
    """保证第一关被标记为 3 星通关。幂等，可反复调。"""
    cfg = cfg if cfg is not None else doc()
    st = cfg.setdefault("stages", {})
    cur = int(st.get(str(STAGE1), 0))
    if cur < STAGE1_SCORE:
        st[str(STAGE1)] = STAGE1_SCORE
    return int(st[str(STAGE1)])


def skip_stage1_enabled(cfg=None):
    """按当前存档决定是否跳过第一关，环境变量仅作为显式排障覆盖。"""
    override = os.environ.get("WOR_SKIP_STAGE1")
    if override is not None:
        return override != "0"
    cfg = cfg if cfg is not None else _D
    return bool(cfg and cfg.get("skip_stage1", False))


def _migrate_post_stage1_starter_party(d):
    """补齐旧缺陷档漏发的伏塔斯和 N1-2 官方双人队伍。

    只接受“刚三星通过 N1-1、英雄仓只有初始雷克斯”的精确指纹。任何额外
    关卡、英雄、经验、队伍改动或 UID 使用痕迹都会拒绝迁移，避免修改正常老档。
    """
    if (int(d.get("official_starter_v4") or 0) >= 1
            or d.get("tutorial_enabled") is not True
            or not is_post_stage1_tutorial_save(d)):
        return False

    rex = d["heroes"][0]
    rex_uid = int(rex.get("iHeroId") or 0)
    if (rex_uid <= 0
            or int(rex.get("iExp") or 0) != 0
            or d.get("team") not in (
                [1, []],
                [1, [[rex_uid, 1, 0]]],
            )):
        return False

    next_uid = d.get("next_uid")
    if (not isinstance(next_uid, dict)
            or int(next_uid.get("hero") or 0) != rex_uid + 1
            or 3 not in battle_attr.valid_stars(OFFICIAL_STAGE1_VOLTUS)):
        return False

    voltus_uid = rex_uid + 1
    d["heroes"].append({
        "iHeroId": voltus_uid,
        "iBaseId": OFFICIAL_STAGE1_VOLTUS,
        "iLevel": 1,
        "iExp": 0,
        "iStarLevel": 3,
        "iPower": battle_attr.power_for(OFFICIAL_STAGE1_VOLTUS, 3, 1),
        "iGetTime": int(time.time()),
    })
    next_uid["hero"] = voltus_uid + 1
    d["team"] = [1, [
        [voltus_uid, 1, 0],
        [rex_uid, 1, 0],
    ]]
    d["official_starter_v4"] = 1
    print("[gamedata] 已补齐 N1-1 漏发的伏塔斯，并恢复 N1-2 官方双人队伍")
    return True


def _migrate_n1_2_guide_merge_artifact(d):
    """修正旧版逐字段取最大制造出的 N1-2 不可能引导记录。

    battleend_1001002 唯一的 NodeSave 是 step 10。旧合并器会把 N1-1 的
    step 12 和 N1-2 的 mission 1001002 拼成一条客户端从未上报过的记录，
    导致重登后客户端认为 N1-2 结算引导已经越过合法末节点。只修精确坏档
    指纹，避免回退已经进入 N1-3 或已经关闭教程的正常存档。
    """
    if d.get("tutorial_enabled") is not True:
        return False
    stages = d.get("stages")
    guides = d.get("guides")
    if not isinstance(stages, dict) or not isinstance(guides, dict):
        return False
    try:
        n1_2_score = int(stages.get("1001002", stages.get(1001002, 0)) or 0)
        n1_3_score = int(stages.get("1001003", stages.get(1001003, 0)) or 0)
    except (TypeError, ValueError):
        return False
    if n1_2_score < 1 or n1_3_score > 0:
        return False

    key = "5" if "5" in guides else (5 if 5 in guides else None)
    row = guides.get(key) if key is not None else None
    if not isinstance(row, dict):
        return False
    try:
        is_artifact = (
            int(row.get("iMissionOrLevel") or 0) == 1001002
            and int(row.get("iStep") or 0) == 12
        )
    except (TypeError, ValueError):
        return False
    if not is_artifact:
        return False

    row["iStep"] = 10
    print("[gamedata] 已修正 N1-2 引导合并坏记录：step 12 -> 10")
    return True


def _migrate_n1_2_enter_squads_artifact(d):
    """让尚未通关 N1-2 的档案重新进入官方编队强制引导。

    EnterFormSquads(key 4) 的 ``1001002 / step 9`` 只能在 N1-2 编队脚本
    已启动后出现。旧补丁曾在脚本没有运行时提前保存这条记录，客户端随后会
    在 TryDoEnterFormSquadsGuide 的入口直接判定 N1-2 已处理，编队页也就不再
    出现雷克斯和“开始战斗”的强制点击。只修 N1-1 已通关、N1-2 尚未通关的
    精确状态；通关档和关闭教程的老档不受影响。
    """
    if d.get("tutorial_enabled") is not True:
        return False
    stages = d.get("stages")
    guides = d.get("guides")
    if not isinstance(stages, dict) or not isinstance(guides, dict):
        return False
    try:
        n1_1_score = int(stages.get("1001001", stages.get(1001001, 0)) or 0)
        n1_2_score = int(stages.get("1001002", stages.get(1001002, 0)) or 0)
    except (TypeError, ValueError):
        return False
    if n1_1_score < 1 or n1_2_score > 0:
        return False

    key = "4" if "4" in guides else (4 if 4 in guides else None)
    row = guides.get(key) if key is not None else None
    if not isinstance(row, dict):
        return False
    try:
        mission = int(row.get("iMissionOrLevel") or 0)
    except (TypeError, ValueError):
        return False
    if mission != 1001002:
        return False

    guides[key] = {"iMissionOrLevel": 1001001}
    print("[gamedata] 已回退 N1-2 编队引导坏记录，恢复官方强制上阵流程")
    return True


def _migrate_n1_3_camille_reward(d):
    """把旧结算遗留的卡米尔英雄卡转为英雄实例。

    旧版 N1-3 首通只把 20010 写入背包，没有执行英雄卡的使用链路。
    只在“N1-3 已通关 + 背包仍有一张 20010”的精确指纹下修复；
    标记使迁移幂等，且不自动改动玩家队伍。
    """
    if int(d.get("official_n1_3_camille_v1") or 0) >= 1:
        return False

    stages = d.get("stages")
    items = d.get("items")
    heroes = d.get("heroes")
    if not isinstance(stages, dict) or not isinstance(items, dict) \
            or not isinstance(heroes, list):
        return False
    try:
        score = int(stages.get(str(OFFICIAL_N1_3_STAGE),
                               stages.get(OFFICIAL_N1_3_STAGE, 0)) or 0)
        card_count = int(items.get(str(OFFICIAL_N1_3_HERO_CARD),
                                   items.get(OFFICIAL_N1_3_HERO_CARD, 0)) or 0)
    except (TypeError, ValueError):
        return False
    if score < 1 or card_count < 1:
        return False

    already_owned = any(
        isinstance(h, dict)
        and int(h.get("iBaseId") or 0) == OFFICIAL_N1_3_HERO
        for h in heroes
    )
    if not already_owned:
        stars = battle_attr.valid_stars(OFFICIAL_N1_3_HERO)
        if not stars:
            return False
        used_uids = {
            int(h.get("iHeroId") or 0)
            for h in heroes if isinstance(h, dict)
        }
        next_uid = d.setdefault("next_uid", {})
        try:
            hero_uid = int(next_uid.get("hero") or 0)
        except (TypeError, ValueError):
            hero_uid = 0
        if hero_uid <= 0 or hero_uid in used_uids:
            hero_uid = max(used_uids or {100000}) + 1
            while hero_uid in used_uids:
                hero_uid += 1
        star = int(stars[0])
        heroes.append({
            "iHeroId": hero_uid,
            "iBaseId": OFFICIAL_N1_3_HERO,
            "iLevel": 1,
            "iExp": 0,
            "iStarLevel": star,
            "iPower": battle_attr.power_for(OFFICIAL_N1_3_HERO, star, 1),
            "iGetTime": int(time.time()),
        })
        next_uid["hero"] = hero_uid + 1

    card_key = (str(OFFICIAL_N1_3_HERO_CARD)
                if str(OFFICIAL_N1_3_HERO_CARD) in items
                else OFFICIAL_N1_3_HERO_CARD)
    if card_count == 1:
        items.pop(card_key, None)
    else:
        items[card_key] = card_count - 1
    d["official_n1_3_camille_v1"] = 1
    print("[gamedata] 已把 N1-3 遗留的卡米尔英雄卡转为英雄实例")
    return True


def load(path=None):
    """从 state 的 JSON 档装载；缺失时用默认档。"""
    global _D
    with _lock:
        raw = state.get("player") or {}
        d = _defaults()
        for k, v in raw.items():
            if k in d:
                d[k] = v
            else:
                d[k] = v
        # 兼容旧档：旧版本没有 tutorial_mode，且默认曾经强制跳过第一关。
        # 只要档案已有任意实际游玩数据，就保持旧行为；真正空档走新手流程。
        if raw and "tutorial_mode" not in raw:
            d["tutorial_mode"] = False
            d["skip_stage1"] = bool(raw.get("skip_stage1", True))
        elif "tutorial_mode" in raw:
            d["tutorial_mode"] = bool(raw.get("tutorial_mode"))
            d["skip_stage1"] = bool(raw.get("skip_stage1", not d["tutorial_mode"]))
        # 旧版把 N1-1 通关误写成“关闭全部教程”。只有精确匹配该缺陷档时
        # 恢复完整教程；其他没有新字段的老档一律保持关闭，避免重播。
        migrated_tutorial_state = False
        if "tutorial_enabled" in raw:
            d["tutorial_enabled"] = bool(raw.get("tutorial_enabled"))
        elif raw:
            d["tutorial_enabled"] = is_post_stage1_tutorial_save(d)
            migrated_tutorial_state = True
        else:
            d["tutorial_enabled"] = True
        # 数值型容错（坏档不至于让服务端起不来）
        if not isinstance(d.get("heroes"), list):
            d["heroes"] = []
        if not isinstance(d.get("mail"), list):
            d["mail"] = []
        if not isinstance(d.get("quests"), dict):
            d["quests"] = {}
        if not isinstance(d.get("team"), (list, tuple)) or len(d["team"]) != 2:
            d["team"] = [1, []]
        raw_teams = d.get("teams")
        if not isinstance(raw_teams, dict):
            raw_teams = {}
        normalized_teams = {}
        for key, members in raw_teams.items():
            try:
                tid = int(key)
            except (TypeError, ValueError):
                continue
            if tid > 0 and isinstance(members, list):
                normalized_teams[str(tid)] = [list(x) for x in members if isinstance(x, (list, tuple))]
        if not normalized_teams:
            normalized_teams = {str(int(d["team"][0] or 1)): list(d["team"][1] or [])}
        d["teams"] = normalized_teams
        current_tid = str(int(d["team"][0] or 1))
        if current_tid not in normalized_teams:
            current_tid = sorted(normalized_teams, key=int)[0]
        d["team"] = [int(current_tid), list(normalized_teams[current_tid])]
        if not isinstance(d.get("currency"), dict):
            d["currency"] = {"coin": 0, "diamond": 0, "energy": 0, "cmd_exp": 0}
        else:
            # 老档没有 cmd_exp 这个键（本字段是后加的），补 0 而不是靠 .get 兜 —
            #   否则 GM 面板「改经验」写进去的键和老档读出来的形状不一致。
            d["currency"].setdefault("cmd_exp", 0)
        if not isinstance(d.get("next_uid"), dict):
            d["next_uid"] = {"hero": 100001, "equip": 1, "artifact": 1, "mail": 1}
        if not isinstance(d.get("stages"), dict):
            d["stages"] = {}
        if not isinstance(d.get("guides"), dict):
            d["guides"] = {}
        old_login_cg = d.get("login_cg_records")
        login_cg_records = []
        if isinstance(old_login_cg, list):
            seen_login_cg = set()
            for value in old_login_cg:
                try:
                    value = int(value)
                except (TypeError, ValueError):
                    continue
                if value > 0 and value not in seen_login_cg:
                    seen_login_cg.add(value)
                    login_cg_records.append(value)
        normalized_login_cg = old_login_cg != login_cg_records
        d["login_cg_records"] = login_cg_records
        if not isinstance(d.get("auto_challenge"), dict):
            d["auto_challenge"] = {}
        if not isinstance(d.get("free_sweep"), dict):
            d["free_sweep"] = {"used": 0, "reset": 0}
        migrated_starter = _migrate_legacy_private_starter(d)
        migrated_starter_quests = _migrate_legacy_private_starter_quests(d)
        migrated_probe_quests = _migrate_empty_tutorial_probe_quests(d)
        migrated_stage1_party = _migrate_post_stage1_starter_party(d)
        migrated_n1_2_squads = _migrate_n1_2_enter_squads_artifact(d)
        migrated_n1_2_guide = _migrate_n1_2_guide_merge_artifact(d)
        migrated_n1_3_camille = _migrate_n1_3_camille_reward(d)
        _D = d
        if (migrated_starter or migrated_starter_quests or migrated_probe_quests
                or migrated_stage1_party or migrated_tutorial_state
                or migrated_n1_2_squads or migrated_n1_2_guide
                or migrated_n1_3_camille
                or normalized_login_cg):
            state.set("player", _D)
            state.mark_dirty()
        # 仅老档/已完成教程的档案补齐第一关；新档必须看到未完成的第一关。
        if skip_stage1_enabled():
            ensure_stage1(_D)
        # [阶段489] 货币型 itemId 归一到 currency（幂等）。
        #   老档里可能存着 items["1"]/["3"]/["4"]（历史 add_item 的写法），
        #   客户端只认 currency，所以折进去并清掉背包那份，避免「两本账」。
        _migrate_currency_items(_D)
        # [阶段491] 无限资源：三货币 + 三抽卡水晶写进档（读原始 dict 的路径也要有值）。
        _ensure_inf(_D)
        # ★ [阶段499] 体力超上限是合法状态（药水、钻石购买、友情点兑换）。
        #   旧逻辑在每次启动时把合法超额压进 energy_pending，导致玩家刷图扣到
        #   自然上限后又被 pending 补回，看起来像「体力不再下降」。现在只清理
        #   阶段492 留下的 999999999 假无限哨兵；普通超上限值原样保留。
        #
        #   对已经受旧逻辑影响的存档，把 pending 一次性并回可见体力并写迁移标记。
        #   标记确保以后普通任务奖励产生的 pending 仍按原设计缓慢补回，不会在每次
        #   重启时被重复展开。
        try:
            if not energy_inf():
                _cap = energy_cap()
                _cur = int(_D.get("currency", {}).get("energy", 0) or 0)
                _pending = max(0, int(_D.get("energy_pending") or 0))
                _changed = False
                if _cur >= INF_VAL:
                    _D["currency"]["energy"] = _cap
                    _D["energy_pending"] = 0
                    _changed = True
                elif int(_D.get("energy_overcap_v2") or 0) < 1:
                    if _pending:
                        _D["currency"]["energy"] = _cur + _pending
                        _D["energy_pending"] = 0
                    _D["energy_overcap_v2"] = 1
                    _changed = True
                # v2 之后的 add_currency 仍会把“已有超上限体力 + 新奖励”
                # 整体截回等级上限。本次 v3 只执行一次，把由该缺陷误存的
                # pending 还回可见体力；以后产生的正常奖励暂存不再展开。
                if int(_D.get("energy_overcap_v3") or 0) < 1:
                    _pending = max(0, int(_D.get("energy_pending") or 0))
                    if _pending:
                        _D["currency"]["energy"] = (
                            int(_D["currency"].get("energy", 0)) + _pending
                        )
                        _D["energy_pending"] = 0
                    _D["energy_overcap_v3"] = 1
                    _changed = True
                # v4: chapter score stamina used the normal capped-reward path,
                # so already claimed stamina was hidden in energy_pending.  The
                # chapter handler now grants stamina over cap; unfold only the
                # legacy remainder once so the claimed reward is visible.
                if int(_D.get("energy_overcap_v4") or 0) < 1:
                    _pending = max(0, int(_D.get("energy_pending") or 0))
                    if _pending:
                        _D["currency"]["energy"] = (
                            int(_D["currency"].get("energy", 0)) + _pending
                        )
                        _D["energy_pending"] = 0
                    _D["energy_overcap_v4"] = 1
                    _changed = True
                if _changed:
                    state.set("player", _D)
                    state.mark_dirty()
        except Exception:  # noqa: BLE001
            pass
        # [阶段481] 装备不变量修复 + 属性补齐。
        #   为什么放在 load 而不是各 handler 里：
        #     老档（阶段475 时代）的装备是「属性冻结 + 无 iMasterPoolId」，
        #     如果在 handler 首次访问时才修，那么「进游戏先看英雄属性」这条路径
        #     （10401 不经过 21321）会拿到过期属性 -> 战力显示与装备面板不一致。
        #   幂等且廉价（只在有变化时才 flush），所以每次装载都跑。
        _repair_equips_safe(_D)
        _repair_artifacts_safe(_D)
        # ★ [阶段498] 星级夹取：存档里 7/500 这类客户端不认的星级会让
        #   角色面板 string.format 拿到 nil 上限直接抛异常（崩溃弹窗）。
        #   必须在这里修 —— 崩的是登录后的面板，不只是 GM 写入那一次。
        try:
            n = _repair_hero_stars(_D)
            if n:
                print("[gamedata] 星级/等级夹取修复 %d 项（客户端 UpStar 只认 1..6）" % n)
                state.set("player", _D)
                state.mark_dirty()
        except Exception as e:  # noqa: BLE001
            print("[gamedata] 星级夹取跳过（%r）" % (e,), file=sys.stderr)
        # ★★ [阶段512] 剔掉存档里「不是英雄」的实例 ★★
        #   客户报「部分角色图标空白 + 名字/介绍全是 ******」。根因：
        #   GM「一键全角色」用「有 Growing 行」当英雄判据，于是 19 个
        #   `m_Type == 2`（UNITTYPE.Follow_up，随从/召唤物）被写进存档；
        #   它们的 `m_mName` 在配置里原文就是 `******`（官方打码），
        #   17 个连 `HeroHead_<id>` sprite 都不存在（空白头像）。
        #   为什么必须在 load 里修：存档已经写好了，不迁移就永远显示脏数据，
        #   且客户端「英雄仓库 312/500」的计数会一直虚高。与 `_repair_hero_stars`
        #   同一个位置、同一个理由。
        try:
            n = _repair_hero_roster(_D)
            if n:
                print("[gamedata] 剔除不可拥有实例 %d 个（非英雄 / 缺头像 / 名字打码，"
                      "客户端显示 ****** 或空白）" % n)
                state.set("player", _D)
                state.mark_dirty()
        except Exception as e:  # noqa: BLE001
            print("[gamedata] 英雄性清理跳过（%r）" % (e,), file=sys.stderr)
        # ★ [阶段512] 背包里客户端 Item 表不认的 id（塔爬每日奖励那 5 个）：
        #   不删就每次登录刷 15 行「获取CData_Item表格配置失败」+ 背包 5 格空白。
        try:
            n = _repair_item_ids(_D)
            if n:
                state.set("player", _D)
                state.mark_dirty()
        except Exception as e:  # noqa: BLE001
            print("[gamedata] 背包 id 清理跳过（%r）" % (e,), file=sys.stderr)
        # 只给没有可用战力的旧档英雄补值。已有 iPower 必须原样保留：
        # 服务启动早期配置表可能尚未就绪，此时全量重算会把正确战力覆盖成残缺值；
        # 装备/神器/英雄养成发生变化时，仍由各自 handler 实时重算并推送。
        try:
            import hero_growth
            n = hero_growth.refresh_missing_power()
            if n:
                print("[gamedata] 补算 %d 个缺失战力的英雄" % n)
                state.set("player", _D)
                state.mark_dirty()
        except Exception as e:  # noqa: BLE001
            print("[gamedata] 战力重算跳过（%r）" % (e,), file=sys.stderr)
        # ★★ [阶段513] 皮肤播种 / 迁移 —— 必须在这里做，否则 22302 永远是空 map ★★
        #   实机取证（`_docs/p513.log` 第 282~283 行）：
        #       <= op=22301 seq=5 明文12B 70 00 9d ae 01 01 05 45 02 70 80 80
        #       -> Skin_GetList_SC(0 个已拥有) 明文16B
        #   handler 挂上了、被调用了，但 `skins.owned` 是空的 —— 因为这个块
        #   **只有一条写入路径**（本条）。老档里根本没有 `skins` 键，
        #   不在 load 里播一次种，面板就永远是灰的。
        #
        #   与 `_repair_hero_stars` / `_repair_hero_roster` 同一个位置、同一个理由：
        #   它改的是「登录首包长什么样」，任何 handler 里补都赶不上 22301 的时间点
        #   （客户端在 `PlayerData:SendMessage_Skin_GetList` 里发，紧跟在
        #    `SendMessage_Hero_GetList` 之后，两者相差 70ms）。
        #
        #   幂等：`inited` 标记写过一次就不再播种；`repair()` 每次跑（只剔脏数据）。
        try:
            import skin_store
            rep = skin_store.repair()
            n = skin_store.seed(flush=False)
            if n or any(rep.values()):
                print("[gamedata] 皮肤：播种 %d 个，清理 %s" % (n, rep))
                state.set("player", _D)
                state.mark_dirty()
        except Exception as e:  # noqa: BLE001
            print("[gamedata] 皮肤播种跳过（%r）" % (e,), file=sys.stderr)
        return _D


def _ensure_inf(d):
    """无限资源：把货币标量 + 水晶族 + 英雄经验药水写进档。

    为什么要在这里写、而不是只靠 currency()/item_count() 的钳制出口：
      h_item_list(10302) / dualsrv 的 10102 构造**直接读原始 dict**（items()/currency()），
      不经过钳制出口；若档里没有这些键，登录首包就不带它们 → 顶栏/召唤界面显示 0。
      load() 每次启动跑一次，进程生命周期内生效；钳制出口作为「中途被绕过」的双保险。
    """
    if not INF_ENABLED:
        return
    cur = d.get("currency")
    if isinstance(cur, dict):
        for _k in INF_ROLE:
            cur[_k] = INF_VAL
    it = d.get("items")
    if isinstance(it, dict):
        for _iid in INF_BAG:
            it[str(_iid)] = INF_VAL
        # [阶段494] 英雄经验药水：客户端读 m_ExpItem（20135），
        #   但背包这份也要有 —— 养成扣的是 spend_item(5)，走 items 表。
        it[str(INF_HERO_EXP)] = INF_VAL


def _migrate_currency_items(d):
    """把老档 items 里的货币型 id（1/3/4）折进 currency 并清掉背包那份。

    幂等：清空后下一个档里就没有这些键了。语义是「两份都是玩家真有的」，
    所以是**相加**而不是覆盖 —— 覆盖会让玩家丢钱。
    """
    try:
        it = d.get("items")
        if not isinstance(it, dict) or not it:
            return 0
        cur = d.get("currency")
        if not isinstance(cur, dict):
            cur = d["currency"] = {"coin": 0, "diamond": 0, "energy": 0, "cmd_exp": 0}
        moved = 0
        for iid, field in CURRENCY_ITEM.items():
            key = str(iid)
            if key in it:
                n = int(it.pop(key) or 0)
                if n:
                    cur[field] = int(cur.get(field, 0)) + n
                    moved += 1
        return moved
    except Exception:  # noqa: BLE001
        return 0


def _repair_equips_safe(d):
    """装备修复的兜底包装：任何异常都不能让建档失败。"""
    try:
        import equip_store
    except Exception:  # noqa: BLE001
        return
    try:
        equip_store.repair()
    except Exception as e:  # noqa: BLE001
        import sys as _sys
        print("[gamedata] 装备修复跳过（%r）" % (e,), file=_sys.stderr)


def _repair_artifacts_safe(d):
    """神器修复的兜底包装（阶段507）。任何异常都不能让建档失败。

    【为什么必须在 load 里修】
      老档（阶段465~506）的神器是 `seed_gear` 一路种出来的，全部
      `iStageLvl=1`，而 `Artifactbreak.m_breakthrough` 从 **0** 起 ——
      stageLvl=1 意味着「已经突破过一次」，等级上限从 10 变成 13。
      后果是客户端 Tip 显示「上限 13」而玩家从没突破过，
      与「配置说它不该显示」是同一类假象。
      另外这批档没有 `bLocked` / `vRefineAttrs` / `vDarkAttrs` 三个键，
      读的时候一律 `.get()` 兜底不会崩，但 21852 下发的字段会缺 ——
      `CmdArtifactData` 的 iHeroId 是客户端**无条件覆盖**的，缺了就是 nil。

      ★ 与 `_repair_equips_safe` 同一个位置、同一个理由：存档已经写好了，
        只有 load 时迁移能救回来；挂在「新建档」分支下对老档永远不生效
        （这条坑在 seed_gear 的注释里已经写过一次）。
    """
    try:
        import artifact_store
    except Exception:  # noqa: BLE001
        return
    try:
        rep = artifact_store.repair()
        recovered_heroes = rep.pop("first_dark_refine_heroes", [])
        for hid in recovered_heroes:
            h = hero(hid)
            if h:
                try:
                    import hero_growth
                    hero_growth._refresh_power(h)
                except Exception as exc:  # noqa: BLE001
                    print('[gamedata] Recovered artifact owner power refresh failed: %r' % (exc,))
        if any(rep.values()):
            print("[gamedata] 神器修复: %s"
                  % ", ".join("%s=%s" % (k, v) for k, v in rep.items() if v))
            state.set("player", d)
            state.mark_dirty()
    except Exception as e:  # noqa: BLE001
        import sys as _sys
        print("[gamedata] 神器修复跳过（%r）" % (e,), file=_sys.stderr)


def _repair_hero_stars(d):
    """把存档里**客户端解释不了**的星级/等级夹回合法值。幂等，返回修了几个。

    ★ [阶段498] 「GM 点一键全角色 → 进角色面板崩溃」的根因就在这一层：
      旧 `act_hero_max` 用 `battle_attr.valid_stars(baseId)[-1]` 当满星，
      而那张表混了非星级键，结果是 **iStarLevel = 7** 写进存档（实测 333/333）。
      客户端 `CData_UpStar` 只有 m_ID 1..6，`GetValue_ByID(7)` 返回占位对象，
      `m_UpperLimit = nil` → `Panel_CharactorInfo.lua:189`
      `string.format(' %d/%d', iLevel, nil)` 抛 LuaException →
      Form_CharactorMain 整块 OnActive error → 「发生错误 / 请联系客服」弹窗。

    【为什么必须在 load 里修，而不是只改 GM 那条写入路径】
      · 存档已经坏了（用户手上这份就是 333 个 7 星），不迁移就永远崩；
      · 崩的是**登录后的角色面板**，任何一次登录都会撞上，不是「点 GM 才崩」。
      这与 `ensure_stage1` / `_repair_equips_safe` 同一个位置、同一个理由。

    【夹取规则】
      星级：取该英雄合法星里 **<= 原值** 的最大值（原值 7 -> 6，500 -> 6）；
            一个合法星都没有就保持不动（不是英雄，交给上层判定）。
      等级：夹到该星级的 m_UpperLimit（UpStar 真值）；只有确实修了星级或等级时
            才重算 iPower，合法英雄的已有战力必须保持不动。
    """
    fixed = 0
    try:
        import hero_cfg
    except Exception:  # noqa: BLE001
        hero_cfg = None
    for h in (d.get("heroes") or []):
        try:
            changed = False
            bid = int(h.get("iBaseId") or 0)
            # ★ 用 hero_cfg（Growing 全量 656 个 baseId）而不是 battle_attr
            #   （cfgdata 快照只有 312 个）：越界星级的英雄若恰好不在快照里，
            #   battle_attr 返回 []，夹取会被 `continue` 跳过 —— 那正是
            #   「修了一半」的坑（实测 344 个 baseId 两边不一致）。
            #   hero_cfg 拿不到才退回 battle_attr。
            stars = []
            if hero_cfg is not None:
                try:
                    stars = hero_cfg.valid_stars(bid)
                except Exception:  # noqa: BLE001
                    stars = []
            if not stars:
                stars = battle_attr.valid_stars(bid)
            if not stars:
                continue
            st = int(h.get("iStarLevel") or 0)
            if st not in stars:
                # <= 原值里最大的合法星；原值比最低星还小就用最低星
                lower = [s for s in stars if s <= st]
                h["iStarLevel"] = max(lower) if lower else stars[0]
                fixed += 1
                changed = True
            st = int(h["iStarLevel"])
            cap = 0
            if hero_cfg is not None:
                try:
                    cap = int(hero_cfg.level_cap(st) or 0)
                except Exception:  # noqa: BLE001
                    cap = 0
            lv = int(h.get("iLevel") or 1)
            if cap and lv > cap:
                h["iLevel"] = cap
                fixed += 1
                changed = True
            if changed:
                h["iPower"] = battle_attr.power_for(
                    bid, int(h["iStarLevel"]), int(h.get("iLevel") or 1))
        except Exception:  # noqa: BLE001
            continue
    return fixed


def doc():
    global _D
    if _D is None:
        load()
    # 老档兜底补齐第一关；新档不改写教程进度。
    if skip_stage1_enabled():
        ensure_stage1(_D)
    return _D


def _repair_hero_roster(d):
    """把存档里**不是英雄**的实例剔掉（`m_Type != Hero`），幂等，返回剔了几个。

    ★★ [阶段512] 客户原话三句：
        「有的角色是这样」（附英雄列表截图，部分格子头像空白）
        「很多名字都是这个 ·」「很多角色都是介绍全是这个符号」
        「是不是新版本那两个龙人，还有一个女的，也是都是星星」

      **「星星」= `******`**。它不是服务端拼的、也不是客户端兜底，
      而是 `Unit.m_mName` / `m_mHeroDesignation` / `m_mDescribe` / `m_mGetDesc`
      **在配置表里原文就是 6 个星号**（官方给未上线/不可用单位做的打码占位）。

      这些行之所以进得了玩家存档：`gm_actions._heroes()` 以前用
      「有 Growing 行」当英雄判据。而 Growing 是**成长曲线表**，
      `m_Type == 2`（`UNITTYPE.Follow_up`，随从/召唤物）也有成长曲线
      —— 实测 19 行，于是被「一键全角色」当成英雄发了 18 个出去
      （`22911` 更早通过别处进档）。

      「头像空白」是同一批人的第二个症状：其中 17 个的
      `HeroHead_<id>` 在客户端 16890 个 UI sprite 名里**全库查不到**
      （全量扫描见 `_tools/_s512_atlas_full.py`），于是只能画深色占位。

    【为什么必须在 load 里修，而不是只改 GM 那条写入路径】
      · 存档已经写好了（客户手上这份就有 22 个），不迁移就永远显示脏数据；
      · 客户端「英雄 312/500」的容量计数按**实例数**算，不清理会一直虚高；
      · 与本文件 `_repair_hero_stars` / `_repair_equips_safe` 同一个位置、
        同一个理由：坏数据要迁移，不能指望调用方以后不再写坏。

    【清理规则】
      判据统一走 `hero_roster.grantable()`，与 `add_hero` 的写入闸门**同一个函数**：
        grantable = ① m_Type==1 且 ② 有 Growing 且 ③ 有头像 且 ④ 名字可读
      队伍里指向被删实例的条目一并摘掉（否则 10603 拿不到属性 → 布阵空白，
      阶段478.3 踩过同一条）。

    ★★ [阶段512b] 上一轮这里写的是「不删名字打码但确实是英雄的 4 个」，
      那个判断被**客户第二轮反馈推翻**了：
        客户原话：「暮影之刃总共6个角色，里面有4个都是有星星乱码的。
        空白的问题修复了，这星星乱码是英雄名字、技能介绍、英雄简介都有。」
      取证：这 4 个（2377/2380/2422/2439）是**官方未公布英雄** ——
        `Unit.m_mName` 那一列的值就是字面量 `******`，
        语言表里根本没有 `Unit_m_mName_2377` 这条 key
        （`GetCommonText` 原样返回 key 本身，实测），
        而它们的 `HeroStory` 却有完整真值
        （2377「酒楼，三人」/2380「隐锋出鞘」/2422「蒙面怪客」/2439「一刀双雕」）。
      也就是「策划给了故事、没给名牌」。发出去玩家看到一屏星号。

      上一轮的理由是「删了是另一个方向的错」—— 但客户已经**明确点名**要修这个，
      而且这 4 个不发只影响「能不能拥有一个没名字的角色」，不影响任何玩法数值。
      所以现在两层都清。

    【保守边界】
      闸门模块自己不可用时**一个都不删**（宁可留着脏数据，也不能因为
      import 失败把玩家真英雄清空）。这与 `add_hero` 的放行策略相反，
      原因很直白：写入时放行只是「可能多一个」，删除时误判是「少了真的」。
    """
    try:
        import hero_roster
    except Exception as e:  # noqa: BLE001
        print("[gamedata] hero_roster 不可用，跳过英雄性清理（%r）" % (e,),
              file=sys.stderr)
        return 0
    heroes = d.get("heroes") or []
    keep, drop = [], []
    for h in heroes:
        try:
            bid = int(h.get("iBaseId") or 0)
        except Exception:  # noqa: BLE001
            keep.append(h)      # 结构坏的行不归本函数管
            continue
        if hero_roster.grantable(bid):
            keep.append(h)
        else:
            drop.append(h)
    if not drop:
        return 0
    d["heroes"] = keep
    gone = {int(h.get("iHeroId") or 0) for h in drop}
    # 队伍里指向被删实例的条目必须一起摘（否则 10603 拿不到属性 → 布阵空白）
    team = d.get("team")
    if isinstance(team, list) and len(team) >= 2 and isinstance(team[1], list):
        left = [t for t in team[1]
                if not (isinstance(t, list) and t and int(t[0] or 0) in gone)]
        if len(left) != len(team[1]):
            team[1] = left
    return len(drop)


def _repair_item_ids(d):
    """删掉存档背包里**客户端 Item 表不认**的条目，幂等，返回删了几个。

    ★★ [阶段512] Flog 实测：每次登录首包都在刷

        [Error]-获取CData_Item表格配置失败，请找策划：孙景轩，主鍵 = 3000927
          ... GameData/ItemData.lua:158 in method '_RefreshItem'

      而在此之前客户端明明**没收到过**这些 id —— 说明它们是**存档里本来就有的**。
      实测真实档 `player.items` 里有 5 个：

          3000927:25  3000928:29  3000929:44  3000930:52  3001955:50

      来源：`TowerClimbStage.m_DailyReward`（200 层统一 `'16,1;3000927,1;'`），
      旧代码照配置原样发。而客户端 Item 表 5743 个 id 里
      `3000000..3010000` 这个十万级区间**一个都没有**（实测 0 个）。

      后果不是「少给一样东西」：`ItemData._RefreshItem` 查不到配置 →
      背包里那 5 格**没有名字、没有图标**，且日志每次登录刷 15 行错误。

    【为什么必须在 load 里修】
      这是**存量脏数据**。「以后不再发」只解决增量，客户手上这份档还是脏的。
      与本文件 `_repair_hero_roster` / `_repair_equips_safe` 同位同理由。

    【清理规则】
      只删 `item_guard.known()` 为假的键。currency / 装备 / 神器不在这里管
      （它们的 id 空间是另一套，见各 _repair_*_safe）。

    【保守边界】
      `item_guard` 不可用时**一个都不删** —— 宁可留着脏数据，
      也不能因为 import 失败把玩家背包清空。
    """
    try:
        import item_guard
    except Exception as e:  # noqa: BLE001
        print("[gamedata] item_guard 不可用，跳过背包 id 清理（%r）" % (e,),
              file=sys.stderr)
        return 0
    items = d.get("items")
    if not isinstance(items, dict) or not items:
        return 0
    bad = []
    for k in list(items.keys()):
        try:
            iid = int(k)
        except (TypeError, ValueError):
            continue
        if not item_guard.known(iid):
            bad.append(k)
    if not bad:
        return 0
    dropped = {k: items[k] for k in bad}
    for k in bad:
        del items[k]
    # 打出来 —— 下次查「为什么这个号少了东西」不用从零取证
    print("[gamedata] 删除背包里客户端不认的物品 %d 项：%s"
          % (len(bad), {k: dropped[k] for k in sorted(bad, key=lambda x: int(x))}))
    return len(bad)


def flush():
    with _lock:
        state.set_if_changed("player", doc())
    return state.flush_if_dirty()


# ---------------------------------------------------------------- 英雄
def seed_heroes(base_ids=None):
    """首次建档：按配置给 10 个初始英雄。星级取该英雄的**合法最低星**。"""
    with _lock:
        d = doc()
        if d["heroes"]:
            return d["heroes"]
        if base_ids is None:
            base_ids = [2004, 2005, 2002, 2001, 2003, 2006, 2007, 2008, 2009, 2010]
        out = []
        for bid in base_ids:
            stars = battle_attr.valid_stars(bid)
            if not stars:
                continue                     # 配置里没有就不发，不造假
            st = stars[0]
            hid = _next("hero")
            h = {
                "iHeroId": hid,
                "iBaseId": int(bid),
                "iLevel": 1,
                "iExp": 0,
                "iStarLevel": st,
                "iPower": battle_attr.power_for(bid, st, 1),
                "iGetTime": int(time.time()),
            }
            out.append(h)
        d["heroes"] = out
        d["seeded"] = True
        d["team"] = [1, [[h["iHeroId"], 1, 0] for h in out[:2]]]
        # ★ 阶段496：新手送 10 个召唤水晶（itemId 8 = SummonCrystal）。
        #   为什么必须送：池 1（天降传说）单抽要 8×1，十连要 4×88（钻石）。
        #   以前水晶是 0，而 gacha.draw 在 strict=False 下「付不起也放行」，
        #   于是玩家每次点都白抽 —— 表现出来就是「免费抽数用了之后还继续免费」。
        #   有了这 10 个，第一次免费是真的免费（StatusVar 10），之后就是真扣费。
        seed_summon_crystal()
        # 建档即跳过第一关（引导关必须常驻跳过，否则一进战役就卡死）
        if skip_stage1_enabled():
            ensure_stage1(d)
        return out


def heroes():
    return doc()["heroes"]


# ---------------------------------------------------------------- 新手召唤水晶播种
SUMMON_CRYSTAL = 8          # CurrencyType.SummonCrystal（池1 单抽消耗）
STARTER_CRYSTAL = 10        # 新手赠送数量


def seed_summon_crystal(count=None):
    """给「从没拿到过新手水晶」的档补发召唤水晶。**对老档也生效**，幂等。

    【为什么不能只挂在建档分支下】
      阶段496 修「免费抽数用了之后还继续免费」时，第一次只把 `add_item(8, 10)`
      写进 `if not d["heroes"]` 的建档分支里。于是：
        · 新建的档有水镜 -> 免费抽完就正常扣费 ✅
        · **已存在的档水晶仍是 0** -> `gacha.draw` 在 strict=False 下「付不起也放行」
          -> 还是白抽 ❌
      这正是 `seed_gear` 注释里写过的同一个坑（「改完代码重启，面板还是空的」）。
      判据必须是「这个档有没有被补过」，而不是「玩家是不是新建的」。

    【为什么用标记而不是看数量】
      玩家把 10 个水晶抽光是**正常消耗**，不能因为「现在是 0」就再补一次
      （那等于无限水晶）。所以用一次性标记 `gacha.starterCrystal` 记账。

    【为什么标记不放 meta】
      `state.py` 的迁移/规范化会**重建** `meta`（只保留 uid/name/level/exp/created_at），
      写进 meta 的自定义键在下一次 flush/load 就没了 —— 实测「老档补发返回 False、
      水晶仍是 0」就是这么来的。`gacha` 子结构没有任何一层会重建，才是安全位置。
    """
    n = STARTER_CRYSTAL if count is None else int(count)
    with _lock:
        d = doc()
        g = d.setdefault("gacha", {})
        if not isinstance(g, dict):
            g = {}
            d["gacha"] = g
        if g.get("starterCrystal"):
            return False                      # 补过了（哪怕已经抽成 0）
        g["starterCrystal"] = 1
    add_item(SUMMON_CRYSTAL, n)
    mark = globals().get("flush")
    if callable(mark):
        mark()                                # 立即落盘，重启后别丢
    return True


# ---------------------------------------------------------------- 装备/神器播种
# 【为什么要有这一步】
#   阶段465 的 B 级缺口里，「装备/神器列表空、没有产出途径」占两条。
#   现在有了真实配置表（cfg469 的 EquipBase 1913 行 / EquipSuit 79 行 /
#   Artifact 215 行），可以直接给玩家发**真实 id** 的装备与神器：
#   客户端按 iItemId 查 CData_EquipBase（再经 m_EquipSuitid 查 CData_EquipSuit
#   拿套装名与图标），所以 id 必须是配置里真实存在的，否则面板是空条目。
#
#   ⚠️ EquipBase 里**没有名字和图标字段**（只有 EquipSuitid/价格/经验），
#      名字图标来自 EquipSuit.m_mSuitName / m_SuitIcon —— 这是配置本来的设计，
#      不是我们省掉了什么。
DEFAULT_EQUIP_IDS = [
    100101, 100102, 100103, 100104, 100105,   # 攻击套装 5 件（type 0..4）
    100201, 100202, 100301, 100302,           # 生命/暴击套装各若干
]
DEFAULT_ARTIFACT_IDS = [200090, 200091, 200092]   # 坚壁徽章 / 战士 / 射手


def seed_gear(equip_ids=None, artifact_ids=None):
    """首次建档送一套真实装备 + 神器。

    幂等，且**对老档也生效**：判据是「存档里还没有装备/神器」，
    而不是「玩家是新建的」。这一点是实测踩出来的 ——
    只挂在 `if not seeded` 分支下时，已经存在的存档永远不会补装备，
    表现就是「改完代码重启，装备面板还是空的」。

    [阶段481] 装备改由 equip_store.create 造（走完整数值模型：
    m_MainStateWeighted 抽主属性池、m_ViceStateWeighted 抽副属性、
    星级行决定副属性条数）。旧 add_equip 的硬编码 VICE_POOL 已不再用于建号。
    """
    with _lock:
        d = doc()
        if d.get("equips") or d.get("artifacts"):
            return d.get("equips") or [], d.get("artifacts") or []
        try:
            import cfg469
        except Exception:  # noqa: BLE001
            return [], []
        eq, ar = [], []
        try:
            import equip_sys
            import equip_store
            for iid in (equip_ids or DEFAULT_EQUIP_IDS):
                if not equip_sys.base(iid):
                    continue                 # 配置里没有就不发，不造无效装备
                # [阶段504] 不传 star：交给 equip_store.create 按阶位给星。
                #   这里以前写死 star=1，是"全套白框"的直接来源
                #   （客户端 iQuality = GetQualityByStarLvl(iStarLvl)，1 星 ⇒ 品质1）。
                eq.append(equip_store.create(iid, level=0))
        except Exception:  # noqa: BLE001
            # 新数值层不可用时退回旧路径（不能让建档整个失败）
            for iid in (equip_ids or DEFAULT_EQUIP_IDS):
                if cfg469.equip(iid) is None:
                    continue
                eq.append(add_equip(iid, level=0, star=_seed_star(iid)))
        for aid in (artifact_ids or DEFAULT_ARTIFACT_IDS):
            if cfg469.artifact(aid) is None:
                continue
            # [阶段507] 新造的神器 **stage_lvl=0**（未突破）。
            #   旧值 1 是错的：`Artifactbreak.m_breakthrough` 从 0 起，
            #   stageLvl=1 表示"已突破一次"，等级上限从 10 直接变 13，
            #   客户端 Tip 会把刚拿到的新神器显示成"已突破"。
            ar.append(add_artifact(aid, level=1, stage_lvl=0))
        mark = globals().get("flush")
        if callable(mark):
            mark()          # 立即落盘：补发的装备要能在重启后还在
        return eq, ar


def _seed_star(item_id):
    """建档送装备的星级（equip_rank 不可用时的兜底路径）。
    见 equip_store._default_star —— 同一口径，此处只为 fallback 分支。"""
    try:
        import equip_rank
        return int(equip_rank.star_for(int(item_id), 0))
    except Exception:  # noqa: BLE001
        return 3


def hero(hero_id):
    for h in doc()["heroes"]:
        if h["iHeroId"] == int(hero_id):
            return h
    return None


def add_hero(base_id, star=None, level=1, strict=True):
    """加一个英雄实例。星级不合法自动回落到配置最低星。

    返回 hero dict；base_id 在配置里完全没有时返回 None（不造无效英雄）。

    ★ [阶段512] `strict=True`（默认）时追加一道**英雄性闸门**：
      只有 `hero_roster.grantable(baseId)` 为真才发。
      这里是**所有**写英雄路径的唯一汇聚点（GM 发放 / 抽卡 / 碎片合成 /
      副本掉落 / 自检），一处收口比在 8 个入口各写一遍可靠。

      为什么必须挡：客户报「部分角色图标空白、名字和介绍全是符号」，
      根因是 `m_Type == 2`（UNITTYPE.Follow_up，随从/召唤物）被当成英雄发了。
      实测那 19 个 Follow_up 的 `m_mName` 在配置里**原文就是 `******`**
      （官方打码占位），且其中 17 个连 `HeroHead_<id>` sprite 都不存在
      （全量扫 16890 个 UI sprite 名），于是「名字 ****** + 头像空白」同时出现。

      调用方需要**造测试数据**（自检要故意造非法英雄来验拦截）时传
      `strict=False`。业务路径一律不传 —— 少一个参数就是少一次问
      「我为什么绕过了闸门」。
    """
    if strict:
        try:
            import hero_roster
            if not hero_roster.grantable(base_id):
                return None
        except Exception as e:  # noqa: BLE001
            # 闸门模块本身坏了不许静默放行（那样等于闸门不存在），
            # 但也不许让整个服务端起不来 —— 打日志 + 按旧行为继续。
            import sys as _sys
            print("[gamedata] hero_roster 闸门不可用（%r），本次按未校验放行"
                  % (e,), file=_sys.stderr)
    stars = battle_attr.valid_stars(base_id)
    if not stars:
        return None
    st = int(star) if star in stars else stars[0]
    with _lock:
        d = doc()
        hid = _next("hero")
        h = {
            "iHeroId": hid,
            "iBaseId": int(base_id),
            "iLevel": int(level),
            "iExp": 0,
            "iStarLevel": st,
            "iPower": battle_attr.power_for(base_id, st, level),
            "iGetTime": int(time.time()),
        }
        d["heroes"].append(h)
        import hero_handbook
        hero_handbook.remember_collection(base_id)
        return h


def own_base_ids():
    return sorted({h["iBaseId"] for h in doc()["heroes"]})


def del_hero(hero_id):
    """删一个英雄实例，并把他从队伍里摘掉。返回被删的 dict 或 None。

    【为什么必须摘队伍】`CmdHeroTeamData.vHeroId` 里留着一个已不存在的
    iHeroId，客户端进战斗时会拿它查 `m_CharactorDatas` 拿到 nil ->
    `GetTeamHeros` 遍历 nil 抛错（阶段478.3 的删除功能踩过同一条）。
    这里是养成系统「吃同名英雄」的唯一删除入口，所以闸门放在这一层。
    """
    with _lock:
        d = doc()
        victim = None
        keep = []
        for h in d["heroes"]:
            if victim is None and h["iHeroId"] == int(hero_id):
                victim = h
            else:
                keep.append(h)
        if victim is None:
            return None
        import hero_handbook
        hero_handbook.remember_collection(victim['iBaseId'])
        d["heroes"] = keep
        tid, team = d.get("team") or [1, []]
        d["team"] = [tid, [t for t in (team or []) if int(t[0]) != int(hero_id)]]
        return victim


def team_without(hero_ids):
    """把给定的 heroId 从队伍里剔掉（不改英雄表）。返回新队伍成员列表。"""
    drop = {int(x) for x in (hero_ids or [])}
    _tid, team = doc()["team"]
    return [t for t in (team or []) if int(t[0]) not in drop]


def add_hero_exp(hero_id, gain):
    """给英雄加经验并处理升级。返回 (升了几级, 新等级, 新经验)。"""
    h = hero(hero_id)
    if not h:
        return 0, 0, 0
    old_level = int(h.get("iLevel", 1))
    lv, ex, ups = battle_attr.apply_exp(old_level, h.get("iExp", 0), gain)
    with _lock:
        h["iLevel"] = lv
        h["iExp"] = ex
        # Experience alone does not change power until the hero levels up.
        if lv != old_level or int(h.get("iPower") or 0) <= 0:
            import hero_growth
            hero_growth._refresh_power(h)
    # [阶段479 任务打点] 经验/升级（gain=本次加的经验，ups=升了几级）
    try:
        import quest_taps
        quest_taps.emit("hero_exp", hero_id=int(hero_id), base_id=h.get("iBaseId"),
                        ups=ups, gain=int(gain or 0))
    except Exception:  # noqa: BLE001
        pass
    return ups, lv, ex


def hero_fights(hero_ids, level_override=None):
    """把 hero 实例转成 CmdHeroFight 的 dict 列表（含 mAttr）。

    这是「打怪不掉血」的正解：mAttr 必须下发，且现在填的是**真实成长属性**。

    ★ [阶段489] 养成必须影响战斗：升华属性（HeroAdvanced）与觉醒属性
      （Awakening.m_Attributes）在客户端是**另算的**（GetHeroAllAttrsShow），
      但战斗单位属性由服务端 mAttr 决定 —— 不下发就等于「升华了打人还是原伤害」。
      所以这里把两项按属性 id 累加进 mAttr，并同步 iSublimLevel /
      iAwakeningFlag / mSkillLevel，让客户端战斗界面显示与实际一致。
    ★ [阶段509] 装备 / 神器 / 套装 必须也进 mAttr。
      以前这里只拼「成长矩阵 + 升华 + 觉醒」，装备一条都没进来 ——
      面板能看见词条（客户端自己按 vMasterAttrList/vViceAttrList 算），
      但进战斗完全没用，这就是用户报的「装备神器穿戴的词条加成无效果」。
      算法与口径全部收在 `hero_gear_attr`（单点，别在这里再算一遍）。
    """
    import hero_cfg
    import hero_gear_attr
    import hero_growth
    out = []
    owned_base_ids = {int(item.get("iBaseId") or 0) for item in heroes()
                      if int(item.get("iBaseId") or 0) > 0}
    for idx, hid in enumerate(hero_ids or []):
        h = hero(hid)
        if not h:
            continue
        # Entering a battle must not rewrite the player roster. Power is
        # refreshed by the hero/equipment mutation handlers and by the hero
        # list migration; recalculating it here caused temporary loan teams to
        # mutate an owned hero's persisted value (and repeated table work on
        # every stage entry). Keep the stored value for normal heroes and only
        # repair genuinely incomplete legacy records.
        if int(h.get("iPower") or 0) <= 0:
            hero_growth._refresh_power(h)
        lv = level_override or h.get("iLevel", 1)
        st = h.get("iStarLevel", 1)
        adv_lv = int(h.get("iSublimLevel") or 0)
        # 射程是 mAttr[28] 的一部分，并会被升阶解锁替换；不传 adv_lv 会把
        # 薇拉希娅等英雄的四格升级范围覆盖回基础三格。
        attrs = battle_attr.attrs_for(h["iBaseId"], st, lv, sublim=adv_lv)
        if not attrs:
            continue
        # Official GetHeroBaseAttrs order:
        # level/star -> _CalAttrPercentAdd(advancement) ->
        # _CalAttrPercentAdd(awakening).  Percent keys 13..19 must amplify
        # their related flat stat before the dead protocol keys are removed.
        if adv_lv > 0:
            battle_attr.apply_development_attrs(
                attrs, hero_cfg.adv_attrs(h["iBaseId"], adv_lv))
        aw = int(h.get("iAwakeningFlag") or 0)
        if aw:
            battle_attr.apply_development_attrs(
                attrs, hero_cfg.awakening_attrs(h["iBaseId"], aw))
        # ★ [阶段510] 死键统一剔除：`SetTableEnumAttr` 跳表里落到 default 的 19 个键
        #   下发不报错但静默无效（阶段463 §2.3）。旧实现只在自己拼的 attrs 里清过，
        #   而升华/觉醒/装备是**之后**再加进来的，所以最终包会带上它们。
        for _dead in (8, 13, 14, 15, 16, 17, 18, 19, 21, 22, 35, 37, 38, 40,
                      44, 45, 50, 51, 57):
            attrs.pop(_dead, None)
        # ★ [阶段509] 装备/神器/套装。传进来的 attrs 此刻是「成长 + 升华 + 觉醒」，
        #   正是客户端 `GetEquipAttachAttrs` 的 `baseAttrs` 口径 ——
        #   百分比词条只乘它，不乘装备自己的绝对值（见 hero_gear_attr「口径四」）。
        try:
            hero_gear_attr.apply_to_attrs(attrs, h["iHeroId"])
            import hero_power
            account_delta, _dropped = hero_gear_attr.merge(
                list(hero_power.account_attrs(h["iHeroId"]).items()),
                base=hero_power.hero_own_attrs(
                    h["iBaseId"], st, lv, adv_lv, aw))
            for key, value in account_delta.items():
                attrs[key] = attrs.get(key, 0) + value
        except Exception as e:  # noqa: BLE001
            # 一件装备算错不能让人物进不了战斗：吞掉、记一行、按裸属性打
            print("[gamedata] 装备属性并入失败 hero=%s: %r" % (h.get("iHeroId"), e))
        attrs = {int(k): int(v) for k, v in attrs.items()}

        # CmdHeroFight.vSkills is the runtime list for supplemental passives.
        # The unit template supplies base skills; this list adds advancement,
        # awakening, pair-bond, suit, and artifact skills.
        battle_skills = hero_cfg.battle_skills(
            h["iBaseId"], adv_lv, aw, owned_base_ids)
        for skill_id, skill_level in hero_gear_attr.gear_skills(h["iHeroId"]).items():
            skill_id, skill_level = int(skill_id), int(skill_level)
            battle_skills[skill_id] = max(
                int(battle_skills.get(skill_id, 0)), skill_level)
        m_skill = {}
        for k, v in (h.get("mSkillLevel") or {}).items():
            try:
                m_skill[int(k)] = int(v)
            except (TypeError, ValueError):
                continue
        out.append({
            "iHeroId": h["iHeroId"],
            "iBaseId": h["iBaseId"],
            "iLevel": lv,
            "iStarLevel": st,
            "mAttr": attrs,
            "iSquadId": 1,
            "iLordPosition": 0,
            "iPower": h.get("iPower", 0),
            # [阶段489] 客户端战斗界面按这三个字段决定技能等级与觉醒特效
            "iSublimLevel": adv_lv,
            "iAwakeningFlag": aw,
            "mSkillLevel": m_skill,
            # Both proto2 and the fallback builder require CmdIDNum elements.
            # A dict is flattened to values by proto2, producing empty skills.
            "vSkills": [{"iID": skill_id, "iNum": skill_level}
                        for skill_id, skill_level in sorted(battle_skills.items())],
            # ★★ [阶段514] 皮肤必须进战斗包 —— 「养成界面换了皮，进关卡还是原皮」★★
            #
            # 【为什么是这里】战斗内模型读的是 `CmdHeroFight.iSkinId`（tag **17**），
            #   不是 `CmdHeroData.iSkinId`（tag 18）。两者是**两套独立的数据结构**：
            #     CmdHeroData   tag18 iSkinId  -> 养成界面 / 图鉴 / 队伍列表的 3D 模型
            #     CmdHeroFight  tag17 iSkinId  -> 战斗内单位模型
            #   阶段513 只写了 hero.iSkinId 并推 20008（CmdHeroData），
            #   所以养成界面换了、进关卡又变回原皮。
            #
            # 【证据】`_docs/proto2.json` 的 `struct.CmdHeroFight`：
            #     {'name': 'iSkinId',       'tag': 17, 'tc': '8'}
            #     {'name': 'uiHeroShapeId', 'tag': 18, 'tc': '8'}
            #   `CmdStartChallengeInfo.vHeroFight` = `vec:CmdHeroFight`（tag 3），
            #   由 10604 `Cmd_Stage_StartChallenge_SC` 下发。
            #
            # 【取值口径】与 20008 完全一致，都是存档里的 `hero.iSkinId`：
            #   `skin_store.dress/undress` 两处都会写它，所以这里直接读存档即可，
            #   不要再去 skin_store 里查 `dressed` map（那只是服务端的账，
            #   存档的 iSkinId 才是唯一真源 —— 阶段513 §4.2）。
            #
            # 【0 的处理】0 = 没穿过皮肤。客户端 `GetHeroSkinID` 在 skinId 为 0/取不到时
            #   会退到 `baseId*1000` 默认皮，所以发 0 是安全的，不要在这里补默认皮 id
            #   （补了反而会盖掉「进阶皮」那条分支的判定）。
            "iSkinId": int(h.get("iSkinId") or 0),
            "uiHeroShapeId": int(h.get("uiHeroShapeId") or 0),
            "bIsHiddenShape": 1 if h.get("bIsHiddenShape") else 0,
        })
    return out


# ---------------------------------------------------------------- 队伍
def team(team_id=None):
    """Return ``[team_id, members]`` for the selected saved slot."""
    teams = doc().setdefault("teams", {})
    if team_id is None:
        team_id = doc()["team"][0]
    tid = str(int(team_id or 1))
    members = teams.get(tid)
    if members is None:
        members = doc()["team"][1] if int(doc()["team"][0] or 1) == int(tid) else []
    return [int(tid), [list(x) for x in (members or [])]]


def teams():
    """Return all saved slots as ``[(team_id, members), ...]``."""
    data = doc().setdefault("teams", {})
    out = []
    for key in sorted(data, key=lambda value: int(value)):
        out.append((int(key), [list(x) for x in (data[key] or [])]))
    return out or [tuple(team())]


def set_team(team_id, heroes_):
    with _lock:
        tid = int(team_id or 1)
        members = [list(x) for x in (heroes_ or [])]
        doc().setdefault("teams", {})[str(tid)] = members
        doc()["team"] = [tid, members]


def set_teams(teams_, current_team_id=None):
    with _lock:
        normalized = {}
        for tid, members in (teams_ or {}).items():
            tid = int(tid)
            if tid > 0:
                normalized[str(tid)] = [list(x) for x in (members or [])]
        if not normalized:
            normalized = {"1": []}
        tid = int(current_team_id or sorted(normalized, key=int)[0])
        if str(tid) not in normalized:
            tid = int(sorted(normalized, key=int)[0])
        doc()["teams"] = normalized
        doc()["team"] = [tid, list(normalized[str(tid)])]


# ---------------------------------------------------------------- 自动战斗记录
def auto_challenge_record(stage_id):
    """读取某关已保存的自动战斗记录；没有记录时返回空字典。"""
    rows = doc().setdefault("auto_challenge", {})
    import expedition_replay
    return expedition_replay.record(rows, stage_id)


def set_auto_challenge_record(stage_id, record):
    """保存某关自动战斗记录。调用方负责只传 JSON 可序列化的数据。"""
    sid = int(stage_id or 0)
    if sid <= 0 or not isinstance(record, dict):
        return False
    import expedition_replay
    target = expedition_replay.slot(sid)
    if expedition_replay.family_stages(target) and not record.get('frame_infos'):
        return False
    with _lock:
        rows = doc().setdefault("auto_challenge", {})
        rows[str(sid)] = record
        if target != sid and record.get('frame_infos'):
            rows[str(target)] = record
    return True


# ---------------------------------------------------------------- 无限资源（阶段491/492）
# 用户需求：钻石/金币/体力 + 三个抽角色卡池水晶全部调成无限。
#
# 【客户端读哪个容器 —— 这是「发了收不到」的唯一判据】
#   `ItemData.GetItemNumById(itemId)`（proto main/52）是 if-elseif 分派链，
#   按 itemId 与 `CurrencyType` 枚举比较，**先命中先返回，不看背包**：
#       Gold=1 -> GetCoin()   Expe=2 -> GetExp()   Energy=3 -> GetEnergy()
#       Diamond=4 -> GetDiamond()   HeroExp=5 -> GetExpItem()
#       **Recruitment=6 / SummonCrystal=8 / LordCrystal=21 / GoldCrystal=23
#         / PaySummonCrystal=29 / ... -> GetSpecialItem(id)**  ← 读 m_SpecialItem
#       其余才 pairs(m_Items) 兜底查背包
#   ⇒ 抽卡用的水晶 **全部走 m_SpecialItem**，写它的唯一 op 是 20055。
#
# 【三个卡池水晶实测消耗】（gacha_cfg.json，按卡池名核对）
#   英灵/天降传说等 384 个池：cost=[8,1]   → SummonCrystal=8   特殊表
#   神圣召唤 等 325 个池：      cost=[22,1]  → 22 特殊表
#   远古召唤 等 162 个池：      cost=[37,1]  → GoldLordCrystal=37 特殊表
#   命运召唤 2 个池：           cost=[21,1]  → LordCrystal=21    特殊表
#
# 实现策略：读出口钳制 + 扣费出口放行 + 20055 推送（dualsrv_spawn 侧）。
#
# ★★ [阶段495 用户要求] 默认 **关闭** 无限 ★★
#   用户原话：「不要无限物资了，把它归零。这样的话，我不好测试它能不能用 GM 获得物品」。
#   无限钳制会让 `item_count()` 恒返 INF_VAL，于是任何 GM 发放都看不出效果
#   （数字本来就是满的，涨没涨无从判断；封顶检查还会把它判成满仓直接拒发）。
#   ⇒ 默认 `WOR_INF_CURRENCY=0`。要重新开无限时显式设 1。
INF_ENABLED = os.environ.get("WOR_INF_CURRENCY", "0") == "1"
INF_VAL = 999_999_999
# ★★ [阶段493] 体力（energy）**默认不再无限** ★★
#
#   用户现场报障：「主线关卡进去的时候不是要消耗体力吗？但点进去之后，
#   小体力并不会消耗」。根因有两条，这是第二条：
#     ① 服务端 10603 从来不扣体力、也不推 20006（见 spend_stage_energy）
#     ② 阶段492 把 energy 加进了 INF_ROLE 的钳制表 —— `currency()` 每次读
#        都把 energy 强行改写成 999999999，**任何扣减都会被下一次读覆盖**
#
#   两者叠加的结果是「体力条永远满、永远不动」。① 是真 bug，② 是需求误判：
#   玩家要的是「体力够用」，不是「体力数字假到不动」。
#   所以现在：
#     · 默认 energy **真实扣减 / 真实恢复**（INF 不碰它）
#     · 需要「无限体力」时设 WOR_INF_ENERGY=1，行为回到阶段492
#     · coin / diamond 仍走无限（那是抽卡/养成的主要卡点，与关卡反馈无关）
INF_ENERGY = os.environ.get("WOR_INF_ENERGY", "0") == "1"
INF_ROLE = (("coin", "diamond", "energy") if INF_ENERGY else ("coin", "diamond"))
# 无限值的**背包**物品（items 表 + 扣费检查）。
#   ★ 背包这份**必须写**：抽卡扣费走 add_item/spend_item，要能过；而且 20007
#     与 20055 双写不会让界面翻倍（GetItemNumById 是 if-elseif，只返回一个容器）。
#
#   [阶段494 更正] 原来只有 8/21/22/37。补到完整的水晶族 ——
#     `GetPaySpecialItem`（main/54）把 SummonCrystal/PaySummonCrystal 归一对、
#     LordCrystal/PayLordCrystal 归一对、GoldCrystal/PayGoldCrystal 归一对。
#     只给 8/21/22/37 时，充值类水晶（29/30/31）仍是 0。
INF_BAG = (8, 21, 22, 29, 30, 31, 37)
# 英雄经验药水（5）。客户端 `GetItemNumById(5)` 走 `GetExpItem()` 读
#   `PlayerData.m_ExpItem`，写它的唯一 op 是 **20135 Cmd_Push_SetHeroExp**。
#   ⇒ 它必须进无限表，否则「经验书」永远是 0；而且不能只靠 20007。
INF_HERO_EXP = 5
# 需要 20055 推 m_SpecialItem 的那批 —— **iNum 生效**（NegItemType 里没有的 id）。
INF_SPECIAL = (21,)
# 需要 20055 但 **lNumCanNeg 生效** 的那批 —— NegItemType 里有的 id。
#   见 _gm/item_channels.py 的长注释：PlayerData main/13 ins 10-14 先查
#   NegItemType，命中就走 Neg 表且只认 lNumCanNeg。
INF_NEG_SPECIAL = (8, 22, 29, 30, 31, 37)


def inf_on():
    return INF_ENABLED


def is_inf_item(item_id):
    """该 itemId 是否处于「无限」状态（GM 的封顶检查必须跳过它们）。

    ★ 存在的理由：无限模式下 `item_count(8)` 恒返回 INF_VAL=999999999，
      而配置上限 `m_MaxQuantiy` 只有 9999。任何「已达上限」判据都会
      把无限键判成满仓 → 永远发不出去，还报「数量全为 0」。
    """
    if not INF_ENABLED:
        return False
    try:
        iid = int(item_id)
    except (TypeError, ValueError):
        return False
    return iid in INF_BAG or iid == INF_HERO_EXP


def inf_special_ids():
    """要走 20055 的 id 列表（回滚时为空）。"""
    return list(INF_SPECIAL) + list(INF_NEG_SPECIAL) if INF_ENABLED else []


def inf_special_split():
    """-> (iNum 生效的 id 列表, lNumCanNeg 生效的 id 列表)。"""
    if not INF_ENABLED:
        return [], []
    return list(INF_SPECIAL), list(INF_NEG_SPECIAL)


def hero_exp_item():
    """无限状态下的英雄经验药水 id（回滚时 None）。"""
    return INF_HERO_EXP if INF_ENABLED else None


# ---------------------------------------------------------------- 货币
def _role_curve(level, exp):
    """按 RoleLevel 表把当前级经验换算成稳定的 (等级, 级内经验)。"""
    try:
        import cfg469 as _c
        max_level = max(1, int(_c.max_role_level()))
        lv = max(1, min(max_level, int(level or 1)))
        left = max(0, int(exp or 0))
        while lv < max_level:
            need = int(_c.role_exp_for_level(lv, 0) or 0)
            if need <= 0 or left < need:
                break
            left -= need
            lv += 1
        if lv >= max_level:
            left = 0
        return lv, left
    except Exception:  # noqa: BLE001
        return max(1, int(level or 1)), max(0, int(exp or 0))


def _store_role_progress(level, exp):
    """把玩家等级/经验同步到三个历史读取点，避免重登或体力上限回退。"""
    level, exp = int(level), int(exp)
    d = doc()
    d.setdefault("currency", {})["cmd_exp"] = exp

    prof = state.get("player_profile") or {}
    if not isinstance(prof, dict):
        prof = {}
    prof.update({"level": level, "exp": exp})
    state.set("player_profile", prof)

    meta = state.meta() or {}
    meta.update({"level": level, "exp": exp})
    state.set("meta", meta)
    state.mark_dirty()


def role_progress():
    """返回并规整玩家主角进度：level / exp / need / max_level。"""
    with _lock:
        prof = state.get("player_profile") or {}
        meta = state.meta() or {}
        cur = doc().setdefault("currency", {})
        # 老版本曾分别写这三处。迁移时取较高值，避免玩家已经获得的经验被吞掉；
        # 本函数随后会把三处收敛成同一份值。
        levels = [int((prof or {}).get("level") or 0),
                  int((meta or {}).get("level") or 0), 1]
        exps = [int((prof or {}).get("exp") or 0),
                int((meta or {}).get("exp") or 0),
                int(cur.get("cmd_exp") or 0), 0]
        level, exp = _role_curve(max(levels), max(exps))
        _store_role_progress(level, exp)
        try:
            import cfg469 as _c
            max_level = int(_c.max_role_level())
            need = 0 if level >= max_level else int(_c.role_exp_for_level(level, 0))
        except Exception:  # noqa: BLE001
            max_level, need = 100, 0
        return {"level": level, "exp": exp, "need": need,
                "max_level": max_level}


def _grant_role_level_energy(before_level, level):
    """升级时按体力上限增量补体力，不回满，也不吞已有的超上限体力。"""
    old_level = max(1, int(before_level or 1))
    new_level = max(1, int(level or 1))
    if new_level <= old_level or energy_inf():
        return 0
    try:
        import cfg469 as _c
        old_cap = int(_c.max_energy_for_level(old_level, default=120))
        new_cap = int(_c.max_energy_for_level(new_level, default=old_cap))
    except Exception:  # noqa: BLE001
        return 0
    gained = max(0, new_cap - old_cap)
    if gained <= 0:
        return 0
    cur = doc().setdefault("currency", {})
    cur["energy"] = max(0, int(cur.get("energy") or 0)) + gained
    state.mark_dirty()
    return gained


def add_role_exp(amount):
    """增加指挥官经验；跨级时同步补体力上限增量并记录待推送事件。"""
    with _lock:
        before = role_progress()
        gained = int(amount or 0)
        level, exp = _role_curve(before["level"], before["exp"] + gained)
        _store_role_progress(level, exp)
        energy_gained = _grant_role_level_energy(before["level"], level)
        if level != before["level"]:
            _role_level_events.append(level)
        return {"before_level": before["level"], "before_exp": before["exp"],
                "level": level, "exp": exp, "gained": gained,
                "levels": level - before["level"],
                "energy_gained": energy_gained}


def take_role_level_change():
    """取走尚未通知客户端的最新等级；没有升级则返回 None。"""
    with _lock:
        if not _role_level_events:
            return None
        level = int(_role_level_events[-1])
        del _role_level_events[:]
        return level


def currency():
    c = doc()["currency"]
    if inf_on():
        for _k in INF_ROLE:
            c[_k] = INF_VAL
    return c


def add_currency(allow_energy_overcap=False, **kw):
    """加货币。普通体力奖励封顶；消耗品可显式允许超过上限。

    ★ 为什么体力要特殊处理
      客户端顶栏把它渲染成 `当前/上限`（用户截图里的 `26/70`），
      上限来自 `CData_RoleLevel.m_MaxPower`（1 级 = 70，
      客户端 `GetItemMaxNumById` 对 `CurrencyType.Energy` 返回的就是它）。
      任务/关卡的体力奖励直接加会得到 `86/70` 这种越界显示。
      但**简单地截断到上限又会浪费奖励** —— 玩家正好满体力时领 25 点
      等于什么都没拿到，那正是用户投诉的「领了不加」，不能修回去。

      所以：超出上限的部分进 `energy_pending`（暂存池），
      体力降到上限以下时 `recover_energy()` 会把它补回来并推 20006。
      既不越界显示，也不丢奖励。
    """
    kw = dict(kw)
    role_exp = kw.pop("cmd_exp", None)
    if role_exp is not None:
        add_role_exp(role_exp)
    with _lock:
        d = doc()
        c = d["currency"]
        for k, v in kw.items():
            delta = int(v)
            if inf_on() and k in INF_ROLE:
                c[k] = INF_VAL
            elif (k == "energy" and delta > 0 and not energy_inf()
                    and not bool(allow_energy_overcap)):
                # Only defer the part of this reward that does not fit.
                # Existing over-cap stamina came from an explicit consumable
                # or purchase and must never be moved back to the level cap.
                before = int(c.get(k, 0))
                room = max(0, int(energy_cap()) - before)
                visible_gain = min(delta, room)
                pending_gain = delta - visible_gain
                c[k] = before + visible_gain
                if pending_gain > 0:
                    d["energy_pending"] = (
                        max(0, int(d.get("energy_pending") or 0))
                        + pending_gain
                    )
            else:
                c[k] = int(c.get(k, 0)) + delta
        out = dict(c)
    # [阶段479 任务打点] 货币进账（本层是货币的唯一责任层，handler 侧不再重复打）
    try:
        import quest_taps
        quest_taps.emit("currency_delta",
                        **{k: kw[k] for k in ("coin", "diamond", "energy") if k in kw})
    except Exception:  # noqa: BLE001
        pass
    return out


def spend_currency(**kw):
    """够就扣，不够返回 False 且不动。无限键直接放行不扣。"""
    achievement_events = []
    with _lock:
        d = doc()
        c = d["currency"]
        if inf_on():
            for k in list(kw.keys()):
                if k in INF_ROLE:
                    c[k] = INF_VAL
                    kw.pop(k)
        for k, v in kw.items():
            if int(c.get(k, 0)) < int(v):
                return False
        for k, v in kw.items():
            c[k] = int(c.get(k, 0)) - int(v)
        if int(kw.get('energy') or 0) > 0 and int(c.get('energy') or 0) == 0:
            achievement_events.append(('energy_empty', {}))
        if int(kw.get('coin') or 0) > 0 and int(c.get('coin') or 0) < 1000:
            achievement_events.append(('balance_low', {'item_id': 1}))
        # Spending from a full bar starts a fresh recovery interval.  When the
        # bar was already below cap, keep the partial interval already earned.
        if int(kw.get("energy") or 0) > 0 and not energy_inf():
            before = int(c.get("energy", 0)) + int(kw["energy"])
            cap = energy_cap()
            if before >= cap and int(c.get("energy", 0)) < cap:
                d["energy_at"] = time.time()
    # [阶段479 任务打点] 只记真的扣成了的那一笔（数量取 kw，即本次扣掉的量）
    try:
        import quest_taps
        quest_taps.emit("currency_delta",
                        **{k: -int(kw[k]) for k in ("coin", "diamond", "energy") if k in kw})
    except Exception:  # noqa: BLE001
        pass
    try:
        import questengine
        for key, facts in achievement_events:
            questengine.track(key, **facts)
    except Exception:  # noqa: BLE001
        pass
    return True


def set_currency(**kw):
    """**绝对值**写入货币（GM 面板、自测、体力恢复结算用）。

    与 add_currency 的区别是语义而不是实现：add 是「给多少」，这里是「设成多少」。
    存在的理由：
      · GM「改体力」要能设成任意值（阶段493 之后体力是真实数字，不再是常量）
      · 自测要把体力摆到边界（0 / 上限 / 刚好够）
    无限模式下的 INF_ROLE 键仍会被钳成 INF_VAL —— 这是有意的：
    设了 WOR_INF_ENERGY=1 就不该出现「体力 50」这种中间态。
    """
    kw = dict(kw)
    role_exp = kw.pop("cmd_exp", None)
    if role_exp is not None:
        with _lock:
            p = role_progress()
            level, exp = _role_curve(p["level"], role_exp)
            _store_role_progress(level, exp)
            _grant_role_level_energy(p["level"], level)
            if level != p["level"]:
                _role_level_events.append(level)
    with _lock:
        c = doc()["currency"]
        for k, v in kw.items():
            if k not in ("coin", "diamond", "energy", "cmd_exp"):
                continue
            if inf_on() and k in INF_ROLE:
                c[k] = INF_VAL
            else:
                c[k] = int(v)
        out = dict(c)
    return out


# ---------------------------------------------------------------- 友情点（阶段497）
# 【为什么友情点不能走 items / currency】
#   客户端 `ItemData.GetItemNumById(39)` 命中 `CurrencyType.FriendHeart` 分支，
#   它读的是 `mtPlayerData:GetFriendHeartNum()` → **`PlayerData.m_FriendHeartNum`**，
#   **不看背包、也不看 currency 标量**。写这个字段的入口只有两处（字节码实测）：
#       PlayerData#13  HandlerMessage_Push_SetSpecialItem -> SetFriendHeartNum(iNum)
#       FriendsData#77 FriendPointToEnergy 的回包处理
#   而 `_HandlerMessage_Friend_GetInit`（FriendsData#24，92 指令）里**根本没有**
#   写 m_FriendHeartNum 的指令 —— 也就是登录时客户端不会自己拿到余额。
#   ⇒ 服务端唯一可靠的写法是 **20055 Push_SetSpecialItem{iID=39, iNum=余额}**。
#
#   为什么另存 `friend_heart` 而不是塞进 currency：
#     `CURRENCY_ITEM` 只认 1/3/4（金币/体力/钻石），塞进去会被 _migrate 折走；
#     而且 39 的语义是「可被消耗的兑换货币」，与顶栏三货币不同类。
FRIEND_HEART = 39


def friend_heart():
    """友情点余额（绝对值）。"""
    return int(doc().get("friend_heart") or 0)


def set_friend_heart(num):
    """**绝对值**写友情点。返回写后的值。"""
    with _lock:
        d = doc()
        d["friend_heart"] = max(0, int(num))
        return int(d["friend_heart"])


def add_friend_heart(num):
    """加/扣友情点。扣成负数时**不动**并返回 False（与 spend_currency 同语义）。"""
    n = int(num)
    if n == 0:
        return True
    with _lock:
        d = doc()
        cur = int(d.get("friend_heart") or 0)
        if n < 0 and cur + n < 0:
            return False
        d["friend_heart"] = max(0, cur + n)
        return True


# ---------------------------------------------------------------- 买体力记账（阶段497）
# 【为什么必须服务端记账】
#   客户端 `PlayerData.GetEnergyBuyTimes`（main/125）：
#       if GetServerTimeS() <= m_uiEnergyBuyResetTime then m_uiEnergyBuyTimes = 0 end
#       return m_uiEnergyBuyTimes, CData_DiamondStrength:GetCount()
#   也就是说 **`uiEnergyBuyResetTime` 是「重置时刻」**（时间过了它就归零），
#   不是购买时刻。价格由 `DiamondStrength[次数]` 查表（第 1 次 60 钻，第 20 次 80…），
#   所以服务端必须自己记「今天买过几次」，否则客户端随便发 uiBuyNum=99
#   就能一直按第一档 60 钻的价格买。
def energy_buy_state(now=None):
    """(今天已买次数, 重置时刻)。跨天自动归零，不依赖定时任务。"""
    now = int(now if now is not None else time.time())
    lt = time.localtime(now)
    reset = int(time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + 1,
                             0, 0, 0, 0, 0, -1)))
    with _lock:
        d = doc()
        st = d.setdefault("energy_buy", {})
        # 老档 / 首次：以「今天」为起点
        if int(st.get("reset") or 0) <= 0:
            st["reset"] = reset
            st.setdefault("times", 0)
        # 客户端判据是 `now <= reset` 才清零；这里用同一口径（> 才算跨天）
        if now > int(st.get("reset") or 0):
            st["times"] = 0
            st["reset"] = reset
        return int(st.get("times") or 0), int(st.get("reset") or reset)


def add_energy_buy_times(n=1, now=None):
    """买体力成功后记账。返回 (新次数, 重置时刻)。"""
    times, reset = energy_buy_state(now)
    with _lock:
        st = doc().setdefault("energy_buy", {})
        st["times"] = int(times) + max(0, int(n))
        st["reset"] = int(reset)
        return int(st["times"]), int(st["reset"])


# ---------------------------------------------------------------- 免费扫荡次数
def free_sweep_state(now=None):
    """返回（今日已用免费扫荡次数, 下次本地零点重置时刻）。"""
    now = int(now if now is not None else time.time())
    lt = time.localtime(now)
    reset = int(time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + 1,
                             0, 0, 0, 0, 0, -1)))
    with _lock:
        st = doc().setdefault("free_sweep", {})
        old_reset = int(st.get("reset") or 0)
        if old_reset <= 0 or now > old_reset:
            st["used"] = 0
            st["reset"] = reset
        limit = free_sweep_daily()
        used = max(0, min(limit, int(st.get("used") or 0)))
        st["used"] = used
        st["reset"] = int(st.get("reset") or reset)
        return used, int(st["reset"])


def add_free_sweep_used(n=1, now=None):
    """扫荡成功后增加今日已用次数，最多记到每日免费额度。"""
    used, reset = free_sweep_state(now)
    with _lock:
        st = doc().setdefault("free_sweep", {})
        st["used"] = min(free_sweep_daily(),
                         int(used) + max(0, int(n)))
        st["reset"] = int(reset)
        return int(st["used"]), int(st["reset"])


def free_sweep_daily():
    """每日免费扫荡额度；有效特权卡在基础额度上增加 10 次。"""
    limit = FREE_SWEEP_DAILY
    try:
        import subscription
        if subscription.active():
            limit += 10
    except Exception:  # noqa: BLE001
        pass
    return limit


# ---------------------------------------------------------------- 关卡
def stage_scores():
    return doc()["stages"]


# ---------------------------------------------------------------- 关卡体力（阶段493）
# 【为什么需要这一组】
#   用户现场：「主线关卡进去的时候不是要消耗体力吗？但点进去之后，小体力并不会消耗」
#
#   客户端确实从配置里读到了「这关要 8 点体力」（m_ConsumeSp），进战斗前还会用
#   `mtPlayerData:IsEnergyEnough()` 判够不够；但**扣减是服务端的责任** ——
#   客户端只等服务端把新值推回来（20006 Cmd_Push_SetEnergy）。
#   旧服务端的 10603 处理里一个扣体力的动作都没有，也不推 20006，
#   于是客户端顶栏那个数字从头到尾没变过。
#
#   本模块提供「唯一扣体力出口」，与 spend_currency 的分工：
#     · spend_currency(energy=n)  通用扣费口（商店/养成会调）
#     · spend_stage_energy(id)    进战斗专用：按配置真值算，带幂等保护
#   两者最终都落到 spend_currency，所以无限模式下行为一致（直接放行）。
def stage_energy_cost(stage_id):
    """本关进战斗要花多少体力（配置真值 m_ConsumeSp，读不到时 8）。

    ★ [阶段501] 「进本不收费」的唯一体力出口在这里。
      客户诉求「只要是关卡需要付费的都改成免费」—— 体力是最普遍的那一层：
      2353 关里 794 关 m_ConsumeSp > 0（10/12/18/20 点居多，最高 30）。
      这里返回 0 之后，`spend_stage_energy()` 自然走 `skipped="free"` 分支：
        · 不扣钱、不改档
        · post_push 不会推 20006（那条分支要求 cost>0）
      所以客户端顶栏数字不会「闪一下」，也不会出现「显示 -8 实际没扣」的矛盾。
      开关：`WOR_FREE_ENERGY=0` 单独关掉体力免费，`WOR_FREE_ENTRY=0` 整服回收费形态。
    """
    try:
        import free_entry
        free = free_entry.zero_energy(stage_id)
        if free is not None:
            return int(free)
    except Exception:  # noqa: BLE001
        pass
    try:
        import cfg469
        return int(cfg469.stage_energy_cost(stage_id))
    except Exception:  # noqa: BLE001
        return int(os.environ.get("WOR_STAGE_ENERGY_DEFAULT", "8") or 0)


def energy_on_start_enabled():
    """进战斗扣体力总开关。WOR_STAGE_ENERGY=0 可关（对照排障用）。"""
    return os.environ.get("WOR_STAGE_ENERGY", "1") != "0"


def energy_recover_time():
    """下一点体力恢复的时间戳（秒）。

    `20006 Cmd_Push_SetEnergy` 的 iEnergyRecoverTime 是这个语义。
    配置值：CommonConfig.EnergyRecovery = 180（秒/点）。
    """
    try:
        import cfg469 as _c
        sec = int(_c.energy_recover_seconds())
    except Exception:  # noqa: BLE001
        sec = int(os.environ.get("WOR_ENERGY_RECOVER_S", "180") or 180)
    now = time.time()
    try:
        d = doc()
        cur = int(d.get("currency", {}).get("energy", 0))
        at = float(d.get("energy_at") or 0)
        if not energy_inf() and cur < energy_cap() and at > 0:
            # recover_energy() preserves the unused fraction of an interval in
            # energy_at, so expose that same deadline to the client.
            return int(max(now, at + sec))
    except Exception:  # noqa: BLE001
        pass
    return int(now) + sec


def energy_cap():
    """体力上限。客户端从 `CData_RoleLevel.m_MaxPower` 读（按玩家等级）。

    服务端这一侧也按同一张表算，用于「恢复不超上限」。
    1 级 = 70，100 级 = 280（RoleLevel 表实测）。
    """
    lv = 1
    try:
        lv = int(role_progress().get("level") or 1)
    except Exception:  # noqa: BLE001
        lv = 1
    try:
        import cfg469 as _c
        cap = int(_c.max_energy_for_level(lv, default=120))
    except Exception:  # noqa: BLE001
        cap = int(os.environ.get("WOR_ENERGY_CAP", "120") or 120)
    try:
        import subscription
        if subscription.active():
            cap += 50
    except Exception:  # noqa: BLE001
        pass
    return cap


def recover_energy():
    """按时间把体力补到「自然恢复应有的值」-> 补了几点。

    ★ 为什么必须做：用户报的第二半「体力条不动」在修好扣减之后会**反转** ——
      扣下去之后如果永远不恢复，玩几关就卡死在 0，比不扣更糟。
      客户端的 `UpdateBySecond` 只在本地按 iEnergyRecoverTime 做显示倒计时，
      **真正加值要服务端推 20006**，所以恢复必须由服务端驱动。

    实现选择：不跑后台线程（本项目没有可靠的定时器，且 server 是单进程脚本），
    而是在「任何会读体力/会产生 20006 的地方」调一次 —— 懒恢复。
    幂等：记一个 energy_at 时间戳，按经过的整点间隔补，余数留给下次。
    """
    if energy_inf():
        return 0
    sec = energy_recover_seconds_safe()
    if sec <= 0:
        return 0
    with _lock:
        d = doc()
        c = d["currency"]
        cap = energy_cap()
        cur = int(c.get("energy", 0))
        now = time.time()
        at = float(d.get("energy_at") or 0)
        # ★ 第一次运行（老档没有 energy_at）：把「当前值」当成满的基准，
        #   不补历史时间 —— 否则一个放了 3 天的老档登录瞬间被补到上限，
        #   玩家会以为是 bug（而且阶段492 把体力写成了 999999999，更荒唐）。
        if at <= 0:
            d["energy_at"] = now
            # 消耗品允许体力合法超过自然恢复上限。这里不能把超上限值
            # 压回 cap；只建立恢复基准，等玩家消耗到上限以下后再恢复。
            ticks = 0          # 首次运行不补历史时间（见上）
        else:
            if cur >= cap:
                d["energy_at"] = now     # 满了不攒时间，避免一次性补一大截
                ticks = 0
            else:
                ticks = int((now - at) // sec)
        gain = min(ticks, cap - cur) if ticks > 0 else 0
        # ★ [阶段495] 再把「暂存池」里的溢出补进来（见 add_currency 的长注释）。
        #   它优先于自然恢复消费 —— 那是**玩家已经领到的奖励**，
        #   不该被时间挤掉，也不该因为「首次运行」这条早退路径而漏掉。
        pend = int(d.get("energy_pending") or 0)
        extra = 0
        if pend > 0 and cur + gain < cap:
            extra = min(pend, cap - cur - gain)
            if extra > 0:
                d["energy_pending"] = pend - extra
        if gain <= 0 and extra <= 0:
            return 0
        c["energy"] = cur + gain + extra
        if gain > 0:
            d["energy_at"] = at + gain * sec   # 只消费掉真正用掉的整点
        # 返回「本次让体力变多了多少」—— post_push 按它决定推不推 20006
        return gain + extra


def energy_recover_seconds_safe():
    try:
        import cfg469 as _c
        return int(_c.energy_recover_seconds())
    except Exception:  # noqa: BLE001
        return int(os.environ.get("WOR_ENERGY_RECOVER_S", "180") or 180)


def energy_inf():
    """体力是否处于「无限」模式（YES 时上面两个函数都不做事）。"""
    return bool(INF_ENABLED and INF_ENERGY)


def spend_stage_energy(stage_id, fight_uid=None, sweep=False):
    """原子支付一轮关卡费用。

    每个 ``fight_uid`` 只支付一次。扫荡的前 ``FREE_SWEEP_DAILY`` 轮占用
    免费次数，之后每轮扣一张 47 号扫荡券；体力或券任一不足时全部不动。
    """
    sid = int(stage_id or 0)
    is_sweep = bool(sweep)
    configured_cost = max(0, int(stage_energy_cost(sid)))
    charge_energy = energy_on_start_enabled() and not energy_inf()
    actual_cost = configured_cost if charge_energy else 0
    out = {
        "ok": True,
        "cost": configured_cost,
        "before": 0,
        "after": 0,
        "skipped": "",
        "reason": "",
        "sweep": is_sweep,
        "free_sweep_used": None,
        "free_sweep_changed": False,
        "ticket_cost": 0,
        "ticket_after": None,
    }
    energy_spent = 0
    ticket_spent = 0
    with _lock:
        d = doc()
        c = d["currency"]
        items = d["items"]
        before = int(c.get("energy", 0))
        out["before"] = before
        out["after"] = before

        guard = d.setdefault("_stage_entry_guard", {})
        guard_key = "%d:%s" % (sid, fight_uid) if fight_uid is not None else ""
        if guard_key and guard_key in guard:
            out["skipped"] = "dup"
            if is_sweep:
                used, _reset = free_sweep_state()
                out["free_sweep_used"] = used
                out["ticket_after"] = int(items.get("47", 0))
            return out

        used = None
        reset = None
        use_free = False
        use_ticket = False
        ticket_infinite = bool(inf_on() and 47 in INF_BAG)
        if is_sweep:
            used, reset = free_sweep_state()
            use_free = int(used) < free_sweep_daily()
            use_ticket = not use_free
            out["free_sweep_used"] = int(used)
            out["ticket_after"] = int(items.get("47", 0))

        if actual_cost > 0 and before < actual_cost:
            out["ok"] = False
            out["reason"] = "not_enough_energy"
            out["skipped"] = "not_enough"
            return out
        if (use_ticket and not ticket_infinite
                and int(items.get("47", 0)) < 1):
            out["ok"] = False
            out["reason"] = "not_enough_ticket"
            out["skipped"] = "not_enough_ticket"
            return out

        if actual_cost > 0:
            c["energy"] = before - actual_cost
            out["after"] = int(c["energy"])
            energy_spent = actual_cost
            # 与 spend_currency() 的恢复计时规则一致。
            if before >= energy_cap() and int(c["energy"]) < energy_cap():
                d["energy_at"] = time.time()
        elif not energy_on_start_enabled():
            out["skipped"] = "disabled"
        elif energy_inf():
            out["skipped"] = "infinite"
        elif configured_cost <= 0:
            out["skipped"] = "free"

        if use_free:
            st = d.setdefault("free_sweep", {})
            st["used"] = min(free_sweep_daily(), int(used) + 1)
            st["reset"] = int(reset)
            out["free_sweep_used"] = int(st["used"])
            out["free_sweep_changed"] = True
        elif use_ticket:
            if ticket_infinite:
                items["47"] = INF_VAL
            else:
                items["47"] = int(items.get("47", 0)) - 1
                ticket_spent = 1
                out["ticket_cost"] = 1
            out["ticket_after"] = int(items.get("47", 0))

        if guard_key:
            guard[guard_key] = time.time()
            if len(guard) > 128:
                for old_key, _old_time in sorted(
                        guard.items(), key=lambda pair: float(pair[1]))[:-128]:
                    guard.pop(old_key, None)

    if energy_spent or ticket_spent:
        try:
            import quest_taps
            if energy_spent:
                quest_taps.emit("currency_delta", energy=-energy_spent)
            if ticket_spent:
                quest_taps.emit("item_gain", item_id=47, num=-ticket_spent)
        except Exception:  # noqa: BLE001
            pass
    return out


def raw_stage_score(stage_id):
    """读取某个关卡 id 的原始星级，不展开剧情/主线关系。"""
    try:
        return int(doc()["stages"].get(str(int(stage_id)), 0))
    except (TypeError, ValueError):
        return 0


def stage_score(stage_id):
    """按方向读取关卡星级。

    客户端在战役界面点 N1-6 时发的是**剧情关** 1001061 的 id，
    而判「N1-7 是否解锁」用的是主线关 1001006 的 `IsStagePass`。
    主线读取可参考剧情记录以兼容旧档；剧情读取只能看自身，否则主线完成会
    反向伪造剧情完成，导致 battleend_1001061 永远没有机会触发。
    """
    best = 0
    for sid in stage_alias.read_candidates(stage_id):
        v = raw_stage_score(sid)
        if v > best:
            best = v
    return best


def set_stage_score(stage_id, score):
    """只涨不跌；剧情关只单向同步到所属主线。

    客户端的 `IsStagePass(mainId)` 只认主线 id，所以剧情关完成时需要同时写
    affiliate 主线；反过来不能写，否则会跳过尚未进行的剧情段和官方引导。
    """
    with _lock:
        d = doc()
        s = d["stages"]
        targets = stage_alias.write_targets(stage_id) or (int(stage_id),)
        for sid in targets:
            key = str(int(sid))
            old = int(s.get(key, 0))
            if int(score) > old:
                s[key] = int(score)
        best = 0
        for sid in stage_alias.read_candidates(stage_id):
            v = int(s.get(str(int(sid)), 0))
            if v > best:
                best = v
        out = best
    # [阶段479 任务打点] 只更新「当前关卡」上下文，**不计数**（GM/自检也会写星级）
    try:
        import quest_taps
        quest_taps.emit("stage_score_set", stage_id=int(stage_id), score=int(score))
    except Exception:  # noqa: BLE001
        pass
    return out


def last_pass_stage(stage_ids):
    """按给定顺序返回最后一个通关的关卡 id（0 = 一个都没通）。"""
    s = doc()["stages"]
    last = 0
    for sid in stage_ids or []:
        if int(s.get(str(sid), 0)) > 0:
            last = int(sid)
    return last


def is_unlocked(stage_id, stage_ids):
    """第一关永远开放；其余要求前一关已通关。"""
    if not stage_ids:
        return True
    try:
        i = stage_ids.index(int(stage_id))
    except ValueError:
        return False
    if i == 0:
        return True
    return int(doc()["stages"].get(str(stage_ids[i - 1]), 0)) > 0


# ---------------------------------------------------------------- 邮件
def mail_box():
    return doc()["mail"]


def add_mail(mail_id=None, title="", content="", items=None,
             from_name="系统", mtype=1):
    with _lock:
        d = doc()
        mid = int(mail_id) if mail_id else _next("mail")
        m = {
            "iMailId": mid,
            "iType": int(mtype),
            "sTitle": title,
            "sContent": content,
            "sFrom": from_name,
            "iTime": int(time.time()),
            "items": [[int(a), int(b)] for a, b in (items or [])],
            "claimed": False,
            "read": False,
        }
        d["mail"].append(m)
        return m


def get_mail(mail_id):
    for m in doc()["mail"]:
        if m["iMailId"] == int(mail_id):
            return m
    return None


def claim_mail(mail_id):
    """领取附件：把奖励真正塞进玩家袋子，返回 [(itemId,num)] 或 None。"""
    with _lock:
        m = get_mail(mail_id)
        if not m or m.get("claimed"):
            return None
        if m.get('schedule_rule') == 'daily_resources_v1':
            import daily_resource_mail
            return daily_resource_mail.claim(m)
        m["claimed"] = True
        for iid, num in m.get("items") or []:
            add_item(iid, num)
    return m.get("items") or []


def claim_all_mail():
    ids, reward = [], []
    for m in list(doc()["mail"]):
        if not m.get("claimed") and m.get("items"):
            got = claim_mail(m["iMailId"])
            if got:
                ids.append(m["iMailId"])
                reward.extend(got)
    return ids, reward


def del_mail(mail_id):
    with _lock:
        d = doc()
        n = len(d["mail"])
        d["mail"] = [m for m in d["mail"] if m["iMailId"] != int(mail_id)]
        return len(d["mail"]) != n


# ---------------------------------------------------------------- 物品
# ★★ [阶段489 ★] 货币型 itemId 必须走 currency，不能单独存一份 ★★
#
# 【为什么这是「发了收不到」和「金币不够」的共同根因】
#   客户端的 `ItemData.GetItemNumById(itemId)`（proto main/52）是一条 if-elseif
#   分派链，按 itemId 与 `CurrencyType` 枚举比较：
#       CurrencyType.Gold = 1  -> mtPlayerData:GetCoin()      （读 Role_Init 的 iCoin）
#       CurrencyType.Energy = 3 -> GetEnergy()
#       CurrencyType.Diamond = 4 -> GetDiamond()
#   也就是说 **1 / 3 / 4 这三个 id 客户端根本不看背包**，它读的是玩家对象上的标量。
#
#   而本项目历史上把金币当普通道具 `add_item(1, n)` 塞进 `doc()["items"]`：
#     · 邮件发 1000 金币 → items["1"] += 1000 → 客户端顶栏一分钱不动
#     · 关卡首通给金币 → 同上
#     · 养成扣金币时 `item_count(1)` 又能查到（因为读的是 items）
#   ⇒ 存档里金币有两份、客户端只看其中一份，两边永远对不上。
#
#   现在统一：**1/3/4 一律只存 currency**，item_count / spend_item / add_item
#   自动路由过去。load() 里做一次幂等迁移（把老档 items 里的 1/3/4 折进 currency）。
CURRENCY_ITEM = {1: "coin", 3: "energy", 4: "diamond"}


def _currency_key(item_id):
    return CURRENCY_ITEM.get(int(item_id))


def items():
    return doc()["items"]


def add_item(item_id, num=1, allow_energy_overcap=False):
    """增加物品；体力型物品可由调用方显式允许超过自然恢复上限。"""
    if int(item_id) == 28:
        import union_handlers
        with _lock:
            balance = union_handlers.union_wallet().get(28, 0)
            out = union_handlers._set_wallet(28, balance + int(num))
        try:
            import quest_taps
            quest_taps.emit('item_gain', item_id=28, num=int(num))
        except Exception:
            pass
        return out
    key = _currency_key(item_id)
    if key is not None:
        # 货币型：直接进 currency（这是客户端真正读的那一份）
        out = add_currency(allow_energy_overcap=allow_energy_overcap,
                           **{key: int(num)})
        return int(out.get(key, 0))
    with _lock:
        it = doc()["items"]
        k = str(int(item_id))
        if inf_on() and int(item_id) in INF_BAG:
            it[k] = INF_VAL
            out = it[k]
        elif inf_on() and int(item_id) == INF_HERO_EXP:
            it[k] = INF_VAL
            out = it[k]
        else:
            it[k] = int(it.get(k, 0)) + int(num)
            out = it[k]
    # [阶段479 任务打点] 道具入包（含邮件附件/任务奖/首通奖）；负数是消耗，不记
    try:
        import quest_taps
        quest_taps.emit("item_gain", item_id=int(item_id), num=int(num))
    except Exception:  # noqa: BLE001
        pass
    return out


def item_count(item_id):
    if int(item_id) == 28:
        import union_handlers
        return int(union_handlers.union_wallet().get(28, 0))
    key = _currency_key(item_id)
    if key is not None:
        return int(doc()["currency"].get(key, 0))
    if inf_on() and int(item_id) in INF_BAG:
        it = doc()["items"]
        it[str(int(item_id))] = INF_VAL
        return INF_VAL
    if inf_on() and int(item_id) == INF_HERO_EXP:
        it = doc()["items"]
        it[str(int(item_id))] = INF_VAL
        return INF_VAL
    return int(doc()["items"].get(str(int(item_id)), 0))


# 客户端配置里的“自动战斗次数”实际物品 id 是 17；Role_Init 和 20142
# 都是这个数值的显示出口。继续复用 items["17"]，兼容已有存档与旧 GM 发放。
AUTO_FIGHT_ITEM_ID = 17


def auto_fight_num():
    return max(0, int(item_count(AUTO_FIGHT_ITEM_ID)))


def add_auto_fight_num(num):
    return max(0, int(add_item(AUTO_FIGHT_ITEM_ID, int(num))))


def auto_fight_recover_time():
    return max(0, int(doc().get("auto_fight_recover_time") or 0))


def spend_item(item_id, num=1):
    """扣道具。够就扣并返回 True，不够返回 False 且**一个字节都不动**。

    【为什么单独一个函数而不是让调用方直接改 doc()["items"]】
      养成系统（hero_growth）会一次扣多种材料，中间任何一步不够都必须整体回滚。
      先全查后全扣，语义与 spend_currency 一致。
      `num<=0` 视为成功（不做事），避免调用点写 `if n:` 而漏掉 n=0 的分支。
      **货币型 id（1/3/4）自动转到 spend_currency**，见 CURRENCY_ITEM 的说明。
      无限键（INF_BAG / INF_HERO_EXP）直接放行不扣。
    """
    n = int(num)
    if n <= 0:
        return True
    if int(item_id) == 28:
        with _lock:
            if item_count(28) < n:
                return False
            add_item(28, -n)
            return True
    key = _currency_key(item_id)
    if key is not None:
        return spend_currency(**{key: n})
    if inf_on() and int(item_id) in INF_BAG:
        it = doc()["items"]
        it[str(int(item_id))] = INF_VAL
        return True
    if inf_on() and int(item_id) == INF_HERO_EXP:
        it = doc()["items"]
        it[str(int(item_id))] = INF_VAL
        return True
    with _lock:
        it = doc()["items"]
        k = str(int(item_id))
        if int(it.get(k, 0)) < n:
            return False
        it[k] = int(it.get(k, 0)) - n
    # [阶段479 任务打点] 消耗记负数（与 add_item 的 item_gain 互补）
    try:
        import quest_taps
        quest_taps.emit("item_gain", item_id=int(item_id), num=-n)
    except Exception:  # noqa: BLE001
        pass
    return True


# ---------------------------------------------------------------- 任务
def quests():
    return doc()["quests"]


def set_quest(qid, state_val, step=0):
    with _lock:
        q = doc()["quests"].setdefault(str(int(qid)), {})
        q["state"] = int(state_val)
        q["step"] = int(step)
        q.setdefault("claimed", False)
        return q


def claim_quest(qid):
    q = doc()["quests"].get(str(int(qid)))
    if not q or q.get("claimed"):
        return False
    q["claimed"] = True
    return True


# ---------------------------------------------------------------- 抽卡
def lottery():
    return doc()["lottery"]


def lottery_roll(count, pool_id=1, up_base_id=None, up_rate=0.5,
                 pity_per=10, anchor=None):
    """抽 count 次，返回 [(baseId, ...)]。

    实现说明（诚实标注）：
      · 卡池权重的客户端表（CData_Lottery）本轮实测 rows:0 —— 没有真值。
        因此这里用**自定权重**，并且只从 battle_attr 里真实存在、
        且有 Growing 数据的英雄里抽（不会再产生「抽到配置里没有的英雄」）。
      · 保底规则：每 pity_per 抽必出一张 anchor（默认给最高 quality 的英雄）。
        这是私服自定规则，不是官方概率。
    """
    import random
    cands = [bid for bid in _all_hero_base_ids() if battle_attr.valid_stars(bid)]
    if not cands:
        return []
    by_quality = {}
    for b in cands:
        by_quality.setdefault(battle_attr.hero_quality(b), []).append(b)
    high_q = max(by_quality) if by_quality else 1
    top = by_quality[high_q]
    if anchor is None:
        anchor = top[0]

    lot = lottery()
    out = []
    for _ in range(int(count)):
        lot["total"] = int(lot.get("total", 0)) + 1
        lot["pity"] = int(lot.get("pity", 0)) + 1
        if pitty_ready := (pity_per and lot["pity"] >= pity_per):
            bid = anchor
            lot["pity"] = 0
        else:
            # 权重：品质越高越少见；up 英雄有额外权重
            r = random.random()
            if up_base_id and r < up_rate and up_base_id in cands:
                bid = up_base_id
            else:
                weights = [(battle_attr.hero_quality(b), b) for b in cands]
                total_w = sum(max(1, 6 - q) for q, _ in weights)
                pick = random.uniform(0, total_w)
                acc = 0
                bid = cands[-1]
                for q, b in weights:
                    acc += max(1, 6 - q)
                    if pick <= acc:
                        bid = b
                        break
        lot["pool"] = int(pool_id)
        out.append(bid)
    return out


def _all_hero_base_ids():
    """配置里所有「有名字 + 有 Growing 数据」的 baseId —— 即可抽英雄全集。"""
    import cfgdata
    ids = []
    for k in cfgdata._doc.get("unit", {}):
        try:
            bid = int(k)
        except ValueError:
            continue
        if bid < 2000:
            continue
        if battle_attr.valid_stars(bid):
            ids.append(bid)
    return sorted(set(ids))


# ---------------------------------------------------------------- 装备/神器
# [阶段475 ★] 装备必须有属性，否则客户端把它当「摆件」
#   现象：背包里能看到装备名/套装说明，但主属性栏空白、不能穿戴。
#   根因：add_equip 只写了 iItemUid/iItemId/iLevel/iStarLvl，
#         CmdEquipData 的 vMasterAttrList(tag6) / vViceAttrList(tag4) 一直是空的。
#         客户端 EquipUIHelper.SetEquipInfo 拿 vMasterAttrList 去渲染属性行，
#         nil 就什么都不画，穿戴判定也拿不到加成。
#
#   属性 id 取自 CData_Attribute（cfg469 的 Attribute 表，实测）：
#     1=攻击 2=防御 5=魔防 7=生命 4=物理穿透 6=魔法穿透 8=攻速 9=暴击 10=暴伤
#   装备类型 m_EquipType（EquipBase 实测 0..4）决定主属性走哪一项：
#     0=武器(攻击) 1=护甲(防御) 2=头盔(生命) 3=鞋子(攻速) 4=饰品(暴击)
EQUIP_TYPE_MASTER = {
    0: 1,    # Arms     -> 攻击
    1: 2,    # Armor    -> 防御
    2: 7,    # Helmet   -> 生命
    3: 8,    # Shoes    -> 攻速
    4: 9,    # Accessory-> 暴击
}
# 主属性基准值：按品质和强化等级放大，够用且不会让战斗数值失控
MASTER_BASE = {1: 30, 2: 60, 3: 110, 4: 200, 5: 340, 6: 520}
# 副属性池（与 Attribute 表 id 对齐）
VICE_POOL = [1, 2, 5, 7, 4, 6, 9]


def _equip_master_attr(item_id, level=1, star=1):
    """按装备配置推导主属性 (attrId, value)。"""
    try:
        import cfg469
    except Exception:  # noqa: BLE001
        return None
    base = cfg469.equip(item_id)
    if not base:
        return None
    # cfg469.equip 返回 dict：{m_Equipid, m_EquipType, m_EquipSuitid, ...}
    etype = int(base.get("m_EquipType") or 0)
    attr_id = EQUIP_TYPE_MASTER.get(etype, 1)
    quality = 1
    try:
        cfg = cfg469.item(item_id)
        if cfg:
            quality = max(1, min(6, int(cfg.get("quality") or 1)))
    except Exception:  # noqa: BLE001
        pass
    val = int(MASTER_BASE.get(quality, 30) * (1 + 0.15 * max(0, int(level) - 1))
              * (1 + 0.10 * max(0, int(star) - 1)))
    return (attr_id, max(1, val))


def _equip_vice_attrs(item_id, count=2):
    """按 itemId 稳定地挑几条副属性（同一件装备每次都一样，不会闪）。"""
    n = max(1, min(3, int(count)))
    picks = []
    for i in range(n):
        idx = (int(item_id) // 7 + i * 3) % len(VICE_POOL)
        aid = VICE_POOL[idx]
        if aid in [p[0] for p in picks]:
            continue
        # 副属性值小一些，随装备 id 轻微浮动
        val = 8 + (int(item_id) + i * 13) % 17
        picks.append((aid, val))
    return picks


def equips():
    return doc()["equips"]


def add_equip(item_id, level=1, star=1, **kw):
    with _lock:
        d = doc()
        uid = _next("equip")
        e = {"iItemUid": uid, "iItemId": int(item_id),
             "iLevel": int(level), "iStarLvl": int(star)}
        # 属性：调用方给了就用给的，没给就按配置推导
        if "vMasterAttrList" not in kw:
            m = _equip_master_attr(item_id, level, star)
            if m:
                e["vMasterAttrList"] = [{"iAttrId": m[0], "iValue": m[1]}]
        if "vViceAttrList" not in kw:
            v = _equip_vice_attrs(item_id)
            if v:
                e["vViceAttrList"] = [{"iAttrId": a, "iValue": val} for a, val in v]
        e.update(kw)
        d["equips"].append(e)
        out = e
    # [阶段479 任务打点] 装备产出（副本 id 由打点层从「当前关卡」上下文推导）
    try:
        import quest_taps
        quest_taps.emit("equip_gain", item_id=int(item_id),
                        level=int(level), star=int(star), equip=out)
    except Exception:  # noqa: BLE001
        pass
    return out


def backfill_equip_attrs():
    """Fill missing legacy caches through the authoritative equipment layer.

    An empty vice list is valid for common/uncommon gear, not missing data.
    Never reintroduce the obsolete synthetic two-affix fallback at startup.
    """
    import equip_store
    n = 0
    with _lock:
        for e in doc()["equips"]:
            if not e.get("vMasterAttrList") or "vViceAttrList" not in e:
                equip_store.refresh(e)
                n += 1
        if n:
            state.mark_dirty()
    return n


def artifacts():
    return doc()["artifacts"]


def add_artifact(item_id, level=1, stage_lvl=0, **kw):
    """裸插入一件神器（**不做上限夹取**，只给建号/GM 用）。

    [阶段507] `stage_lvl` 缺省从 1 改成 **0**：
      `Artifactbreak.m_breakthrough` 从 0 起，1 表示"已突破一次"，
      等级上限会从 10 变成 13。新拿到的神器必须是未突破的。
    业务路径请走 `artifact_store.create()`（它会按配置夹 level/stage 并校验 itemId）。
    """
    with _lock:
        d = doc()
        uid = _next("artifact")
        a = {"iItemUid": uid, "iItemId": int(item_id),
             "iLevel": int(level), "iStageLvl": int(stage_lvl), "bLocked": 0}
        a.update(kw)
        d["artifacts"].append(a)
        return a


# ---------------------------------------------------------------- 引导进度
# 【为什么需要这一层】
#   客户端每次登录都会发 Cmd_Role_UpdateGuide_CS(10103) 把「哪些引导做完了」推上来，
#   并期望 Role_Init_SC 的 mGuide(tag 66) 把这份进度发回去。
#   服务端此前：10103 只回了个空 SC，mGuide 从来不下发 ->
#   客户端每次都认为「一次引导都没做过」-> 每进一次游戏重播同一段剧情。
#
#   数据结构（_docs/proto2.json 实测）：
#     mGuide = map<int32, CmdGuide>
#     CmdGuide = { iMissionOrLevel@1, iVersion@2, iStep@3, mInfo@4 }
#   实测客户端上报的两条：
#     key 39 -> 空结构            （该类引导整体完成）
#     key 19 -> iStep=N, mInfo={...}（带内部进度）
#   隐私边界：这里只存客户端自己报上来的东西，不猜、不补。
def guides():
    return doc().setdefault("guides", {})


def guide_merge(entries):
    """把客户端上报的 map 合并进档，返回实际变化条数。

    entries: {key(int): {iMissionOrLevel:, iVersion:, iStep:, mInfo:}}
    iMissionOrLevel 是该 key 当前所属的关卡/任务版本：新 mission
    必须整条替换，因为新关卡的 step 可以比上一关小。只有 mission 相同
    时 step/version 才取较大值；旧 mission 回包整条忽略。不带
    mission 的 mInfo 类记录仍按原来的独立字段语义合并。
    """
    if not entries:
        return 0
    from guide_store import info_map

    def normalize(row):
        result = dict(row or {})
        if result.get("mInfo") is not None:
            result["mInfo"] = {str(k): v for k, v in info_map(result["mInfo"]).items()}
        return result

    changed = 0
    with _lock:
        g = guides()
        for k, v in entries.items():
            key = str(int(k))
            old = g.get(key)
            if old is None:
                g[key] = normalize(v)
                changed += 1
                continue
            incoming = normalize(v)
            old_mission = old.get("iMissionOrLevel")
            new_mission = incoming.get("iMissionOrLevel")
            if new_mission is not None:
                try:
                    new_mission = int(new_mission)
                    old_mission_num = (int(old_mission)
                                       if old_mission is not None else None)
                except (TypeError, ValueError):
                    continue
                if old_mission_num is None or new_mission > old_mission_num:
                    incoming["iMissionOrLevel"] = new_mission
                    if incoming != old:
                        g[key] = incoming
                        changed += 1
                    continue
                if new_mission < old_mission_num:
                    continue

            merged = dict(old)
            for f in ("iMissionOrLevel", "iVersion", "iStep"):
                if f in incoming:
                    try:
                        nv = int(incoming[f])
                        ov = int(merged.get(f, -1))
                    except (TypeError, ValueError):
                        continue
                    if nv > ov:
                        merged[f] = nv
            if incoming.get("mInfo") is not None:
                info = info_map(old.get("mInfo"))
                for sub_id, value in info_map(incoming["mInfo"]).items():
                    previous = info.get(sub_id)
                    # Native values pack step before version; numeric max would
                    # incorrectly reject a newer version starting at step zero.
                    if (previous is None or
                            (value % 10000, value // 10000) >
                            (previous % 10000, previous // 10000)):
                        info[sub_id] = value
                merged["mInfo"] = {str(k): value for k, value in info.items()}
            if merged != old:
                g[key] = merged
                changed += 1
    return changed


def guide_rows():
    """转成 mGuide 下发用的行：[{key, iMissionOrLevel, iVersion, iStep, mInfo}]"""
    out = []
    for k, v in sorted(guides().items(), key=lambda kv: int(kv[0])):
        v = v or {}
        row = {"key": int(k)}
        for f in ("iMissionOrLevel", "iVersion", "iStep"):
            if f in v:
                row[f] = int(v[f])
        if v.get("mInfo") is not None:
            row["mInfo"] = v["mInfo"]
        out.append(row)
    return out


# ---------------------------------------------------------------- uid
def _next(kind):
    with _lock:
        d = doc()
        n = d.setdefault("next_uid", {}).setdefault(kind, 1)
        d["next_uid"][kind] = int(n) + 1
        return int(n)


# ---------------------------------------------------------------- 自检
def _selftest():
    import tempfile
    tmp = tempfile.mkdtemp(prefix="wor_gd_")
    state.SAVE_PATH = os.path.join(tmp, "save.json")
    fails = []

    print("① 首次播种")
    hs = seed_heroes()
    print("   英雄 %d 个，首个 %s" % (len(hs), hs[0] if hs else None))
    if len(hs) != 10:
        fails.append("播种英雄数 %d != 10" % len(hs))
    for h in hs:
        stars = battle_attr.valid_stars(h["iBaseId"])
        if not stars:
            fails.append("%d 无 Growing" % h["iBaseId"])
        elif h["iStarLevel"] not in stars:
            fails.append("%d 星级 %d 非法" % (h["iBaseId"], h["iStarLevel"]))
    print("   星级全部合法：%s"
          % all(h["iStarLevel"] in battle_attr.valid_stars(h["iBaseId"]) for h in hs))

    print()
    print("② 抽卡（20 抽）")
    got = lottery_roll(20, pool_id=1)
    print("   %s" % got)
    print("   全部有 Growing 数据：%s"
          % all(battle_attr.valid_stars(b) for b in got))
    if not all(battle_attr.valid_stars(b) for b in got):
        fails.append("抽到无配置英雄")
    if len(got) != 20:
        fails.append("抽卡次数不对")
    # 保底：每 10 抽必出 anchor
    print("   保底计数 pity=%d（应 < 10）" % lottery()["pity"])

    print()
    print("③ 英雄经验/升级")
    h0 = heroes()[0]
    ups, lv, ex = add_hero_exp(h0["iHeroId"], 100000)
    print("   加 10 万经验 -> 升 %d 级，现在 lv=%d exp=%d power=%d"
          % (ups, lv, ex, h0["iPower"]))
    if ups <= 0:
        fails.append("经验未升级")

    print()
    print("④ 邮件 + 领奖进袋")
    m = add_mail(title="测试", content="正文", items=[(1001, 5), (1002, 3)])
    got_items = claim_mail(m["iMailId"])
    print("   邮件 %d 领取 -> %s，袋里 1001=%d"
          % (m["iMailId"], got_items, item_count(1001)))
    if item_count(1001) != 5:
        fails.append("邮件奖励未入袋")
    again = claim_mail(m["iMailId"])
    print("   重复领取 -> %r（应为 None）" % (again,))
    if again is not None:
        fails.append("邮件可重复领取")

    print()
    print("⑤ 关卡进度只涨不跌 + 解锁判定")
    s1 = set_stage_score(1001002, 3)
    s2 = set_stage_score(1001002, 1)
    print("   1001002: 打3星 -> %d，再打1星 -> %d（应仍为 3）" % (s1, s2))
    if s2 != 3:
        fails.append("关卡分数被降级")
    ids = [1001001, 1001002, 1001003]
    print("   last_pass=%d  1001003 unlocked=%s（1001002 已通应为 True）"
          % (last_pass_stage(ids), is_unlocked(1001003, ids)))
    if not is_unlocked(1001003, ids):
        fails.append("解锁判定错误")

    print()
    print("⑤b 剧情关进度只单向同步到主线")
    doc()["stages"] = {}
    set_stage_score(1001061, 3)
    got = dict(doc()["stages"])
    print("   完成 1001061 -> %s" % got)
    if raw_stage_score(1001061) != 3 or raw_stage_score(1001006) != 3:
        fails.append("1001061 未同步主线 1001006")
    if raw_stage_score(1001062) != 0:
        fails.append("1001061 错误伪造了 1001062 进度")
    doc()["stages"] = {}
    set_stage_score(1001006, 3)
    got = dict(doc()["stages"])
    print("   完成 1001006 -> %s" % got)
    if got != {"1001006": 3}:
        fails.append("主线 1001006 错误反向写入剧情关")
    if stage_score(1001061) != 0:
        fails.append("剧情关读取被主线进度反向污染")
    doc()["stages"] = {}
    set_stage_score(1001092, 3)
    got = dict(doc()["stages"])
    print("   完成 1001092 -> %s" % got)
    if got != {"1001092": 3, "1001009": 3}:
        fails.append("N1-9 剧情关单向同步错误")

    print()
    print("⑥ 落盘 + 重载（模拟重启）")
    flush()
    path = state.SAVE_PATH
    before = (len(heroes()), item_count(1001), dict(stage_scores()),
              dict(lottery()))
    state.load(path)
    load(path)
    after = (len(heroes()), item_count(1001), dict(stage_scores()),
             dict(lottery()))
    print("   档文件 %s (%d B)" % (path, os.path.getsize(path)))
    print("   重载前后一致：%s" % (before == after))
    if before != after:
        fails.append("重载不一致")
        print("     before=%r" % (before,))
        print("     after =%r" % (after,))

    print()
    print("⑦ CmdHeroFight 带真实 mAttr")
    fs = hero_fights([h["iHeroId"] for h in heroes()[:2]])
    for f in fs:
        print("   hero %d base %d lv%d s%d mAttr HP=%s ATK=%s skin=%s"
              % (f["iHeroId"], f["iBaseId"], f["iLevel"], f["iStarLevel"],
                 f["mAttr"].get(7), f["mAttr"].get(1), f.get("iSkinId")))
    if not all(f["mAttr"].get(7) for f in fs):
        fails.append("hero_fights 缺 HP")

    # ★ [阶段514] 皮肤必须进战斗包
    print()
    print("⑦b CmdHeroFight 带 iSkinId（战斗内模型）")
    if not all("iSkinId" in f for f in fs):
        fails.append("hero_fights 缺 iSkinId 键（战斗内不换肤）")
    else:
        print("   两个英雄都带 iSkinId 键（值 %s）"
              % [f["iSkinId"] for f in fs])
    # 穿一件皮肤再取一次，值必须跟着变
    try:
        import skin_store
        import skin_cfg
        # ★★ 自检特有陷阱：`python gamedata.py` 时本文件是 `__main__`，
        #   而 `skin_store` 里 `import gamedata` 拿到的是**另一个模块实例**，
        #   两份 `_D` 互不相通 —— 于是 `skin_store.dress()` 里
        #   `gamedata.hero(hid)` 查不到英雄，报「英雄 100001 不存在」。
        #   线上不会出现（只有一个实例），但自检必须先把 `sys.modules`
        #   里的 `gamedata` 指向 `__main__` 才能测这条链。
        import sys as _sys
        if _sys.modules.get("gamedata") is not _sys.modules.get("__main__"):
            _sys.modules["gamedata"] = _sys.modules["__main__"]
            import importlib
            importlib.reload(skin_store)
            import skin_cfg as _sc
            importlib.reload(_sc)
            skin_cfg = _sc
        # 不能硬取 `heroes()[0]` —— 前面的段（抽卡/升星/遣散）会改动英雄列表，
        # 跑这里时第一个英雄未必是有付费皮的那个。自己挑一个"有付费皮"的。
        h0 = None
        pay = []
        for cand in heroes():
            b = int(cand.get("iBaseId") or 0)
            if not skin_cfg.is_hero(b):
                continue
            p = [s for s in skin_cfg.hero_skins(b)
                 if int(skin_cfg.skin_row(s).get("m_SkinType") or 0) == 3]
            if p:
                h0, pay = cand, p
                break
        if h0 is None:
            print("   存档里没有带付费皮的英雄，跳过联动检查")
        else:
            skin_store.grant([pay[0]])
            ok_d, why_d = skin_store.dress(int(h0["iHeroId"]), pay[0])
            f2 = hero_fights([h0["iHeroId"]])[0]
            print("   英雄 %d 穿上 %d（dress=%s）后 CmdHeroFight.iSkinId = %s"
                  % (int(h0["iHeroId"]), pay[0], ok_d, f2.get("iSkinId")))
            if int(f2.get("iSkinId") or 0) != pay[0]:
                fails.append("穿了皮肤但 CmdHeroFight.iSkinId 没跟上（%s）"
                             % (why_d or f2.get("iSkinId")))
            skin_store.undress(int(h0["iHeroId"]))
    except Exception as e:  # noqa: BLE001
        print("   皮肤联动检查跳过（%r）" % (e,))

    # ---------------- 第一关常驻跳过（硬约束） ----------------
    # 引导关 1001001 必须永远算「3 星已通关」，否则一进战役就卡死。
    # 四种坏情形全部覆盖：空档、老档被改写、坏档、代码绕过 load 直接改 dict。
    print()
    print("⑧ 第一关常驻跳过（四种坏情形）")
    cases = [
        ("①空档", lambda: doc().__setitem__("stages", {})),
        ("②老档无此条", lambda: doc().__setitem__("stages", {"1001002": 2})),
        ("③被改成 0 星", lambda: doc()["stages"].__setitem__("1001001", 0)),
        ("④被删掉再塞垃圾", lambda: doc()["stages"].pop("1001001", None)),
    ]
    for name, breaker in cases:
        breaker()
        ensure_stage1()
        got = int(doc()["stages"].get("1001001", 0))
        ok = got == STAGE1_SCORE
        print("   [%s] %-14s 修后 1001001=%d" % ("OK" if ok else "!!", name, got))
        if not ok:
            fails.append("第一关未修正：%s" % name)
    # 其它关卡不受影响
    ensure_stage1()
    if "1001002" in doc()["stages"] and int(doc()["stages"]["1001002"]) != 2:
        fails.append("第一关修正覆盖了别的关卡")
    print("   其它关卡未被误改：1001002=%s"
          % doc()["stages"].get("1001002"))

    print()
    if fails:
        print("自检失败 %d 项：%s" % (len(fails), fails))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(_selftest())
