# -*- coding: utf-8 -*-
"""阶段500 · 公会/副本族 **状态层**：所有新玩法共用的存档形状 + 迁移。

=================================================================
【为什么不各写各的】
  13 个子系统，如果每个都自己 `doc()["xxx"] = {...}`，会重复踩三个坑：
    ① 迁移：老档没有这个键 → `.get()` 到处判空 → 某处漏判就 KeyError
    ② 并发：`gamedata.doc()` 是**进程内同一个 dict**，两边同时
       `d[k] = d.get(k, {})` 再分别改子键，会互相覆盖
    ③ 形状漂移：一个说 `{"boss": {"1": {...}}}`、另一个说 `{"boss": [{...}]}`，
       JSON 存回去再读出来，int 键变 str 键（`json` 就是这样），第二个进程就崩

  所以：**键名与类型在本模块集中定义，任何模块通过 `bucket()` 取，不直接摸 doc()**。

=================================================================
【键名规约 —— 全部挂在 gamedata.doc()["meta500"] 下】
  ★ 为什么不散在 doc() 顶层：
    `state.py` 的 `migrate()` 会**重建 meta**（只保留 uid/name/level/exp/created_at），
    但 doc() 的顶层未知键是**原样保留**的。而 `gamedata` 的 `load()` 也是
    「未知键一律保留」。所以顶层与 gamedata 子级都安全，meta 不安全。
    阶段496 的 `starterCrystal` 就是写在 `gacha` 子结构里、刻意避开 meta 的。
    这里统一收在 `meta500` 一个命名空间，好处是：**一键清空/备份/比对指纹**
    都只碰一个键，不会误伤已有数据。

  结构（首层固定，子层由各模块自己定）：
    doc["meta500"] = {
        "version": 1,
        "union": {                    # 公会（T1~T4 共用）
            "id": 0,                  # 0 = 无公会
            "name": "", "tag": "", "banner": 0, "bulletin": "",
            "level": 1, "exp": 0, "weekExp": 0,
            "createTime": 0, "post": 0,
            "members": [],            # [{uid, zone, name, level, post, joinTime, sevenActive[], totalActive, lastExit}]
            "applyList": [],          # [{uid, zone, name, level, power, time}]
            "inviteList": [], "beInviteList": [],
            "boss": {...},            # 公会龙（T2）
            "weekBoss": {...},        # 周 Boss（T3）
            "twoHeads": {...},        # 双子 Boss（T3）
            "treasure": {...}, "raise": {...}, "shop": {...},
            "items": {},              # 公会币等公会内货币（vItem）
            "firstPass": {},          # 首通奖励领取记录
            "maxBoss2Damage": 0,
            "lastWeekActive": 0, "welfareFlag": 0,
            "dissolveTime": 0,
            "meta": {...},            # 自由扩展位
        },
        "tower": {...},               # 爬塔 / 战术塔 / 魔兵塔（T5~T7）
        "srpg": {...},                # SRPG 秘境（T8）
        "dungeon": {...},             # 殿堂 / BossRush / 远征 / DLC（T9）
        "equipDrop": {...},           # 装备产出链（T10）
        "equipSecret": {...},         # 大秘境（T11）
    }

=================================================================
【JSON 键类型 —— 必须记住的一条】
  `json.dump` 会把 int 键写成字符串，读回来是 **str**。
  所以本模块**所有以 id 为键的容器，一律用 `str(id)` 作键**，
  并且提供 `key()` 统一转换。任何模块都不要写 `d[1234]`。

=================================================================
【用法】
    import union_state as us
    u = us.union()                  # 取（必要时初始化）公会状态，返回的是**活引用**
    u["exp"] += 100
    us.mark()                       # 标脏（main 循环会 flush）

    us.union()["boss"]              # 公会龙子状态
    us.bucket("tower")              # 爬塔 / 战术塔 / 魔兵塔共用桶
    us.reset_all()                  # 清空 meta500（GM 用）

自检：python union_state.py（用临时存档，不碰玩家真档）
"""
import copy
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import gamedata

sys.stdout.reconfigure(encoding="utf-8")

# 本命名空间的版本号。改结构时 +1，并在 `_migrate()` 里补迁移。
VERSION = 1
ROOT = "meta500"

# 首层固定桶（顺序即初始化顺序，便于日志与指纹稳定）
BUCKETS = ("union", "tower", "srpg", "dungeon", "equipDrop", "equipSecret")


# ---------------------------------------------------------------- 小工具
def key(v):
    """任何 id -> 存档里的键。**统一 str**，理由见模块头「JSON 键类型」。"""
    return str(int(v))


def ki(d):
    """把 str 键的 dict 读成 int 键（只读场景用，例如遍历）。"""
    out = {}
    for k, v in (d or {}).items():
        try:
            out[int(k)] = v
        except (TypeError, ValueError):
            continue
    return out


def now():
    return int(time.time())


def day_index(ts=None):
    """UTC 天数（每日重置的判据）。"""
    return int((ts if ts is not None else time.time()) // 86400)


def week_index(ts=None):
    """UTC 周数（每周重置的判据；以周一为界）。"""
    return int(((ts if ts is not None else time.time()) // 86400 + 3) // 7)


def month_index(ts=None):
    t = time.gmtime(ts if ts is not None else time.time())
    return t.tm_year * 12 + t.tm_mon


# ---------------------------------------------------------------- 默认形状
def _blank_union():
    return {
        "id": 0,
        "name": "",
        "tag": "",
        "banner": 0,
        "bannerBg": 0,
        "joinType": 0,
        "languageId": 0,
        "bulletin": "",
        "innerMessage": "",
        "joinPowerLimit": 0,
        "level": 1,
        "exp": 0,
        "weekExp": 0,
        "weekActive": 0,
        "sevenTotalActive": 0,
        "curDayTotalActive": 0,
        "totalFightPower": 0,
        "createTime": 0,
        "dissolveTime": 0,
        "post": 0,
        "lastExitTime": 0,
        "lastWeekActive": 0,
        "welfareFlag": 0,
        "lastMailTime": 0,
        "mailTimes": 0,
        "maxProgressBoss": 0,
        "maxBoss2Damage": 0,
        "members": [],
        "applyList": [],
        "inviteList": [],
        "beInviteList": [],
        "items": {},
        "firstPass": {},
        "boss": _blank_boss(),
        "pendingBattles": {},  # {fightUid: pending guild-dragon settlement}
        "weekBoss": _blank_week_boss(),
        "twoHeads": _blank_two_heads(),
        "treasure": {"keys": 0, "opened": 0, "day": 0, "contribution": 0},
        "raise": {"day": 0, "slots": [], "commit": {}},
        "shop": {"refreshTime": 0, "bought": {}},
        "quest": {},
        "gvg": {"score": 0, "division": 0, "issueId": 0},
        "meta": {},
    }


def _blank_boss():
    """公会龙（UnionBoss）状态。

    `progress` 是**当前档位**（1..8，对应 BossBase.m_ID）。
    `hp` 是当前档位剩余血量（服务端权威，客户端只显示）。
    `damage` 是**当前档位**累计伤害；`total` 是从头累计（决定可领档位）。
    `members` 用玩家 uid 作键（str），存每人伤害/领取标记 —— 因为推送
    `Cmd_Push_Union_MemberBossData` 是**按玩家**发的（tag0 stPlayerIdType）。
    """
    return {
        "progress": 1,
        "hp": 0,               # 0 = 未初始化，读配置 m_Hp 填
        "prevHp": 0,
        "totalDamage": 0,
        "damage": 0,
        "refreshTime": 0,      # 下一次刷新（重置）的时间戳
        "day": 0,
        "killCount": 0,
        "tickets": 0,          # 已购票（BossKeyRefresh）
        "ticketsDay": 0,
        "selfDamage": {},
        "selfDamagePrev": {},
        "selfUseItem": {},
        "selfBossReward": {},  # {bossId: 已领档位 list}
        "selfPersonalReward": {},
        "members": {},         # {uid: {damage, prevDamage, useItem, fightData[], rewardFlag, personalFlag, lastDamage, lastFightTime}}
        "killed": [],          # 已击杀的 bossId
        "firstPass": {},       # {bossId: [已领档位 index]}
        "dailyRecords": {},    # {bossId: {damage, members, injured, dragonBlood}}
        "bestSelfDamage": {},
        "rewardReceipts": {},  # {day: {bossId: receipt}}
    }


def _blank_week_boss():
    return {
        "progress": 1,
        "hp": 0,
        "prevHp": 0,
        "damage": 0,
        "refreshTime": 0,
        "day": 0,
        "usedHeroBaseId": [],   # 本周已上阵的英雄 baseId（一英雄每周一次）
        "fought3StageIds": [],  # BOSS3 已打过的关卡
        "equipPlan": {}, "equipPlanPower": {},
        "selfDamage": {}, "selfKillReward": {}, "selfReward": {},
        "members": {},
        "killed": [],
    }


def _blank_two_heads():
    return {
        "bossId": 0,
        "hp": 0,
        "prevHp": 0,
        "damage": 0,
        "refreshTime": 0,
        "day": 0,
        "deferredBossIds": [],
        "selfDamage": {}, "selfReward": {},
        "members": {},
    }


def _blank_tower():
    """爬塔 / 战术塔 / 魔兵塔共用（各自子键）。"""
    return {
        # —— TowerClimb（21801）
        "climb": {"maxLevel": 0, "challengeNum": 0, "lastRewardTime": 0,
                  "lastRewardLevel": 0, "talent": {}, "talentItem": 0,
                  "place": [], "resetNum": 0, "finishTotalTime": 0,
                  "completeTime": 0, "timeMaxLevel": {}, "totalTalent": 0,
                  "day": 0},
        # —— StrategyTower（30301）
        "strategy": {"season": 0, "stageInfo": {}, "lastSeasonMaxLayer": 0,
                     "fullStarIdx": [], "rewardTaken": {}, "fastPass": {},
                     "dailyDay": 0, "dailyCount": 0},
        # —— SoldierTower（31101）
        "soldier": {"maxLayer": 0, "myMaxLayerUsedSoldier": [], "status": {}},
    }


def _blank_srpg():
    """SRPG 秘境（22401）—— 副本选择 / 容器 / 事件 / 坐骑 / 首通。"""
    return {
        "copyType": 0,
        "copyId": 0,
        "mountId": 0,
        "finishCopy": [],
        "hasDrawRewardCopy": [],
        "firstClearId": [],
        "hasDrawRewardFirstClear": [],
        "unlockMountId": [],
        "containers": {},
        "actors": {},
        "events": {},
        "copyItem": {},
        "copyBuff": {},
    }


def _blank_dungeon():
    """战功殿堂 / BossRush / 远征 / DLC（T9）。"""
    return {
        "gallery": {"status": {}, "pending": None, "record": [], "rewardTaken": []},
        "bossRush": {"issueId": 0, "bossBest": {}, "rewardTaken": {}, "book": {},
                     "hardOpen": 0, "shopBought": {}},
        "expedition": {"keys": {}, "challengeTimes": 0, "nextReset": 0,
                       "waveReward": [], "usedRank": []},
        "dlc": {"season": 0, "phase": 0, "bossDamage": {}, "rewardTaken": {}},
    }


def _blank_equip_drop():
    """装备产出链（T10）。"""
    return {
        "ticket": 0,          # 装备本票（10641 换票后的余量）
        "ticketDay": 0,
        "ticketBought": 0,
        "boxes": {},          # 待开的装备宝箱 {itemId: num}（仅统计用）
        "lastDrop": {},
    }


def _blank_equip_secret():
    """大秘境（T11）。"""
    return {
        "periodId": 0,
        "periodStart": 0,
        "chapterIds": [],
        "challengeTimes": 0,
        "lastChallenge": 0,
        "buff": {},
        "redDot": 0,
        "shop": {"periodId": 0, "bought": {}, "refreshTime": 0},
    }


def _blank_all():
    return {
        "version": VERSION,
        "union": _blank_union(),
        "tower": _blank_tower(),
        "srpg": _blank_srpg(),
        "dungeon": _blank_dungeon(),
        "equipDrop": _blank_equip_drop(),
        "equipSecret": _blank_equip_secret(),
    }


# ---------------------------------------------------------------- 迁移
def _deep_fill(default, cur):
    """`default` 提供缺省，`cur` 有值优先；两边都是 dict 则逐层补。"""
    if isinstance(default, dict) and isinstance(cur, dict):
        out = dict(cur)
        for k, dv in default.items():
            if k in out:
                if isinstance(dv, dict) and isinstance(out[k], dict):
                    out[k] = _deep_fill(dv, out[k])
            else:
                out[k] = copy.deepcopy(dv)
        return out
    return cur


def _migrate(blob):
    """把任意旧形状补齐到 VERSION 的完整形状。

    ★ 只补不改：已有值一律保留（玩家进度不能因为改代码被抹）。
      `version` 只用于记录，不是迁移分支的依据 ——
      每个桶的 `_deep_fill` 本身就是幂等的补齐。
    """
    if not isinstance(blob, dict):
        blob = {}
    out = _deep_fill(_blank_all(), blob)
    out["version"] = VERSION
    # 公会成员列表：JSON 往返后一定是 list；若被写成 dict（历史脏档）转回 list
    u = out.get("union") or {}
    for k in ("members", "applyList", "inviteList", "beInviteList"):
        if not isinstance(u.get(k), list):
            u[k] = []
    if not isinstance(u.get("items"), dict):
        u["items"] = {}
    if not isinstance(u.get("firstPass"), dict):
        u["firstPass"] = {}
    out["union"] = u
    return out


# ---------------------------------------------------------------- 对外 API
def root():
    """取 `meta500` 的活引用（必要时初始化并标脏）。"""
    d = gamedata.doc()
    blob = d.get(ROOT)
    if not isinstance(blob, dict):
        blob = _blank_all()
        d[ROOT] = blob
        mark()
    else:
        fixed = _migrate(blob)
        if fixed != blob:
            d[ROOT] = fixed
            blob = fixed
            mark()
    return blob


def bucket(name):
    """取一个顶层桶的活引用。名字必须在 BUCKETS 里（防手滑写错键名）。"""
    if name not in BUCKETS:
        raise KeyError("union_state: 未知桶 %r（可选 %s）" % (name, ", ".join(BUCKETS)))
    return root()[name]


def union():
    return bucket("union")


def tower():
    return bucket("tower")


def srpg():
    return bucket("srpg")


def dungeon():
    return bucket("dungeon")


def equip_drop():
    return bucket("equipDrop")


def equip_secret():
    return bucket("equipSecret")


def mark():
    """标脏。`gamedata.flush()` 会把它写盘（main 循环按间隔调）。"""
    try:
        import state as _state
        _state.mark_dirty()
    except Exception:  # noqa: BLE001
        pass


def save():
    """立刻落盘（自检与 GM 用；正常路径不要每个 op 都调）。"""
    try:
        gamedata.flush()
        return True
    except Exception as e:  # noqa: BLE001
        print("[union_state] 落盘失败: %r" % (e,), file=sys.stderr)
        return False


def reset_all():
    """清空整个 meta500（GM 用）。玩家真档请先备份。"""
    d = gamedata.doc()
    d[ROOT] = _blank_all()
    mark()
    return d[ROOT]


def fingerprint(blob=None):
    """结构指纹：只取「形状 + 标量」的可哈希摘要，用于自检里比对「有没有被意外改」。

    刻意**不**用 hash() —— 它按进程加盐，跨进程不可比。
    """
    import hashlib
    b = root() if blob is None else blob

    def walk(v):
        if isinstance(v, dict):
            return {k: walk(v[k]) for k in sorted(v)}
        if isinstance(v, list):
            return [walk(x) for x in v]
        return v

    raw = repr(walk(b)).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


# ---------------------------------------------------------------- 公会成员工具
def my_uid():
    """Public role UID, matching Role_Init and battle protocol identity."""
    try:
        return int(os.environ.get("WOR_ROLE_UID", "10001"))
    except (TypeError, ValueError):
        return 10001


def my_name():
    try:
        import state as _state
        return str((_state.get("meta") or {}).get("name") or "玩家")
    except Exception:  # noqa: BLE001
        return "玩家"


def my_level():
    try:
        import state as _state
        return int((_state.get("meta") or {}).get("level") or 1)
    except Exception:  # noqa: BLE001
        return 1


def my_zone():
    try:
        import os as _os
        return int(_os.environ.get("WOR_ZONE_ID", "60059"))
    except (TypeError, ValueError):
        return 60059


def find_member(uid=None):
    uid = my_uid() if uid is None else int(uid)
    for m in union().get("members") or []:
        try:
            if int((m.get("stPlayerIdType") or {}).get("iUid") or m.get("uid") or 0) == uid:
                return m
        except (TypeError, ValueError):
            continue
    return None


def self_member():
    """取「我」的成员行；没有就按当前角色补一条（会长）。

    为什么自动补：全新档第一次进公会界面时，公会是我自己建的，
    成员表必须有我，否则客户端 `IsHaveUnion()` 的第三条 `#m_vMembers > 0` 判假
    （反汇编见 `GameData/UnionData#1 IsHaveUnion`：iUnionId + iPostId + 成员数，三件全要）。
    """
    u = union()
    m = find_member()
    if m is not None:
        return m
    m = {
        "uid": my_uid(),
        "zone": my_zone(),
        "name": my_name(),
        "level": my_level(),
        "post": int(u.get("post") or 1),
        "joinTime": now(),
        "sevenActive": [0] * 7,
        "totalActive": 0,
        "lastExit": 0,
        "power": 0,
    }
    m["stPlayerIdType"] = {"iZoneId": m["zone"], "iUid": m["uid"]}
    u.setdefault("members", []).append(m)
    mark()
    return m


def member(uid):
    """{uid: member} 视图（按 int 键），只读遍历用。"""
    out = {}
    for m in union().get("members") or []:
        try:
            u = int((m.get("stPlayerIdType") or {}).get("iUid") or m.get("uid") or 0)
        except (TypeError, ValueError):
            continue
        if u:
            out[u] = m
    return out


def max_members():
    import union_cfg
    return int(union_cfg.union_config("iUnionMaxPeople", 30) or 30)


# ---------------------------------------------------------------- 自检
def _selftest():
    """用**临时存档**跑，绝不碰玩家真档（阶段478 的教训：自检写进真档）。"""
    import tempfile
    import json
    import state as _state

    fails = []
    real = _state.SAVE_PATH
    tmp = tempfile.mkdtemp(prefix="s500_us_")
    try:
        _state.SAVE_PATH = os.path.join(tmp, "save.json")
        # 让 gamedata 重新从空档装载
        gamedata._D = None
        _state.reset_for_test() if hasattr(_state, "reset_for_test") else None

        print("① 初始形状")
        blob = root()
        print("   version=%s 桶=%s" % (blob.get("version"), [k for k in BUCKETS if k in blob]))
        for b in BUCKETS:
            if b not in blob:
                fails.append("缺桶 %s" % b)
        if blob.get("version") != VERSION:
            fails.append("version != %d" % VERSION)

        print()
        print("② 各桶关键子键")
        checks = {
            "union": ["id", "members", "boss", "weekBoss", "twoHeads",
                      "treasure", "raise", "shop", "items", "firstPass"],
            "tower": ["climb", "strategy", "soldier"],
            "srpg": ["copyId", "finishCopy", "containers"],
            "dungeon": ["gallery", "bossRush", "expedition", "dlc"],
            "equipDrop": ["ticket", "boxes"],
            "equipSecret": ["periodId", "shop"],
        }
        for b, ks in checks.items():
            miss = [k for k in ks if k not in blob[b]]
            print("   %-12s %s%s" % (b, "OK" if not miss else "缺 %s" % miss, ""))
            if miss:
                fails.append("%s 缺子键 %s" % (b, miss))

        print()
        print("③ 公会龙初始值（读配置真值，不自造）")
        import union_cfg
        bb = union_cfg.boss_base()
        boss = union()["boss"]
        print("   progress=%s hp=%s（未初始化时 hp=0，由 handler 读配置填）"
              % (boss["progress"], boss["hp"]))
        if boss["progress"] not in bb:
            fails.append("progress=%s 不是有效 bossId" % boss["progress"])

        print()
        print("④ key() 一律 str（JSON 键类型）")
        print("   key(1234)=%r ki({'1234':1})=%r" % (key(1234), ki({"1234": 1})))
        if key(1234) != "1234":
            fails.append("key() 不是 str")
        if list(ki({"1234": 1})) != [1234]:
            fails.append("ki() 不还原 int")

        print()
        print("⑤ 成员自动补齐（IsHaveUnion 三件全要）")
        m = self_member()
        print("   uid=%s zone=%s post=%s members=%d"
              % (m["uid"], m["zone"], m["post"], len(union()["members"])))
        if not m.get("uid"):
            fails.append("self_member 没有 uid")
        if len(union()["members"]) < 1:
            fails.append("成员表仍为空")
        # 幂等：再取一次不能多一条
        n1 = len(union()["members"])
        self_member()
        if len(union()["members"]) != n1:
            fails.append("self_member 不幂等（多加了成员）")
        # IsHaveUnion 三条判据
        u = union()
        u["id"], u["post"] = 1, 1
        ok = bool(u["id"]) and bool(u["post"]) and len(u["members"]) > 0
        print("   IsHaveUnion 判据 = %s（iUnionId + iPostId + #members>0）" % ok)
        if not ok:
            fails.append("IsHaveUnion 判据不满足")

        print()
        print("⑥ 落盘 -> 读回 -> 形状不变")
        u["exp"] = 1234
        u["boss"]["progress"] = 3
        u["boss"]["selfDamage"] = {key(10001): 555}
        save()
        fp1 = fingerprint()
        gamedata._D = None                    # 强制重新装载
        fp2 = fingerprint()
        u2 = union()
        print("   指纹 %s -> %s（必须相等）" % (fp1, fp2))
        if fp1 != fp2:
            fails.append("落盘读回指纹变了")
        if u2["exp"] != 1234:
            fails.append("exp 没持久化: %r" % (u2["exp"],))
        if u2["boss"]["progress"] != 3:
            fails.append("boss.progress 没持久化")
        if ki(u2["boss"]["selfDamage"]).get(10001) != 555:
            fails.append("selfDamage 没持久化: %r" % (u2["boss"]["selfDamage"],))

        print()
        print("⑦ 迁移幂等：跑两遍 _migrate 结果相同")
        b1 = copy.deepcopy(root())
        m1 = _migrate(b1)
        m2 = _migrate(copy.deepcopy(m1))
        print("   两遍结果相等: %s" % (m1 == m2))
        if m1 != m2:
            fails.append("_migrate 不幂等")

        print()
        print("⑧ 老档（只有部分键）能被补齐")
        gamedata.doc()[ROOT] = {"union": {"id": 7, "exp": 99}}
        mark()
        u3 = union()
        print("   id=%s exp=%s level=%s members=%d"
              % (u3["id"], u3["exp"], u3["level"], len(u3["members"])))
        if u3["id"] != 7 or u3["exp"] != 99:
            fails.append("老档已有值被覆盖")
        if "boss" not in u3:
            fails.append("老档没补出 boss")
        if union()["level"] != 1:
            fails.append("老档没补出 level=1")

        print()
        print("⑨ 未知桶名必须报错（防手滑）")
        try:
            bucket("union2")
            fails.append("bucket('union2') 没报错")
        except KeyError:
            print("   OK: KeyError")

        print()
        print("⑩ 真档未被触碰")
        print("   真档路径 %s" % real)
        if os.path.exists(real):
            print("   （存在，但本轮全部操作都在 %s）" % tmp)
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
