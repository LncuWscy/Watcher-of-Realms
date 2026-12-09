# -*- coding: utf-8 -*-
"""全局存档层 —— 服务端唯一的一份进程内 JSON 存档。

【为什么要这个文件】
进度目前散在各模块的模块级变量里，进程一退全丢：
    team_store.py    _team = {"current_team_id": 1, "heroes": []}
                     heroes 是 [(iHeroId, iSquadId, iLordPosition), ...] 三元组
    hero_build.py    DEFAULT_BASE_IDS 造 10 个英雄，实例 id = 100001 + i
                     CmdHeroData 字段名见该文件顶部注释表
    hero_bag.py      _capacity = {"value": 200}，上限 MAX_CAPACITY(env WOR_HERO_BAG_MAX)
    stage_build.py   passed = {1001001: 3}（关卡 id -> 星级，N1-1 默认通关）
    battle_attr.py   ATTRS_BY_BASE 是手算常量表 —— **不存**

本模块把这些收成一份 save.json，重启后原样恢复。
存档字段一律用协议里的真名（iHeroId / iBaseId / iLevel ...），不另造名字。

【接回 hero_build 的唯一转换】（hero_build 要的是三元组 + hero_data 的 kwargs）
    heroes = [(h["iHeroId"], h["iBaseId"],
               {"level": h["iLevel"], "exp": h["iExp"], "power": h["iPower"],
                "star": h["iStarLevel"]}) for h in state.heroes()]

【并发】所有 mutation 走同一把 RLock；get/存取器一律返回深拷贝快照，
调用方拿到的对象改不动内部状态。
"""
import copy
import json
import os
import sys
import threading
import time

# ---------------------------------------------------------------- 常量 / 路径

SAVE_VERSION = 1
HERO_ID_START = 100001          # hero_build 的实例 id 起点（100001 + i）
# 官服新号的 InitialHeroBagNum 是 200。老档已经扩到 500 的值会原样保留；
# 这里只恢复新建/明确重置账号的初始容量。
DEFAULT_BAG_CAPACITY = 200
BAG_CAPACITY_VERSION = 2
CURRENCY_KEYS = ("coin", "diamond", "energy")

_lists = ("heroes", "mail", "quests")                 # 这三个位置必须存数组
_dicts = ("team", "hero_bag", "stage_scores",
          "currency", "lottery", "meta")              # 这几个位置必须存对象


def _default_path():
    """%LOCALAPPDATA%\\WOR_Offline\\save.json，可用 WOR_SAVE_PATH 覆盖。"""
    env = os.environ.get("WOR_SAVE_PATH")
    if env:
        return os.path.abspath(env)
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "WOR_Offline", "save.json")


SAVE_PATH = _default_path()


# ---------------------------------------------------------------- 小工具

def _as_int(value, default=0):
    """容错取整数；bool / None / 乱字符串一律回 default。"""
    if isinstance(value, bool):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _is_id(value):
    """id 类字段（hero id / stage id）：正整数或纯数字串。"""
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return value > 0
    return isinstance(value, str) and value.isdigit() and int(value) > 0


def _now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime())


def _rand_uid():
    """本地存档没有真实账号 uid，首次建默认档时随机一个 10 位数，之后持久化不变。"""
    return 1_000_000_000 + int.from_bytes(os.urandom(4), "big") % 9_000_000_000


def _defaults():
    """全新存档的完整形状。"""
    return {
        "version": SAVE_VERSION,
        "next_hero_id": HERO_ID_START,
        "heroes": [],                                  # [] = 尚未播种，由调用方灌默认英雄
        "team": {"current_team_id": 1, "heroes": []},   # heroes: [[hid, squad, lord], ...]
        "hero_bag": {"capacity": DEFAULT_BAG_CAPACITY},
        "stage_scores": {},                             # stageId(int) -> 星级
        "currency": {"coin": 0, "diamond": 0, "energy": 0},
        "mail": [],
        "quests": [],
        "lottery": {"total_draws": 0, "pity": {}},      # pity 里放各池计数器
        "meta": {"uid": _rand_uid(), "name": "玩家", "level": 1,
                 "exp": 0, "created_at": _now_iso()},
    }


def _resolve(path):
    return os.fspath(path) if path else SAVE_PATH


# ---------------------------------------------------------------- 进程状态

_lock = threading.RLock()      # RLock：load() 会在持有锁的路径里被再次调用
_save_lock = threading.RLock()
_data = _defaults()
_loaded = False                # 是否已经走过一次 load（含缺文件建默认档）
_dirty = False                 # 内存里有未落盘的改动
_last_save = 0.0               # 上次 save 的 monotonic 时刻，给 flush 限流
_warned = set()                # 已经打过 stderr 的消息，避免刷屏


def _touch_locked():
    """置脏标记。所有 mutation 都在持锁时调用它，避免各函数里重复写 global。"""
    global _dirty
    _dirty = True


def _warn(message):
    """同一条消息只打一次；stderr 是管道时用 UTF-8 直写，避免控制台编码把中文变乱码。"""
    with _lock:
        if message in _warned:
            return
        _warned.add(message)
    line = "[state] " + message + "\n"
    try:
        stream = getattr(sys.stderr, "buffer", None)
        if stream is not None:
            stream.write(line.encode("utf-8", "replace"))
            stream.flush()
        else:
            print(line, end="", file=sys.stderr)
    except Exception:
        pass


# ---------------------------------------------------------------- 规整 / 校验

def _norm_hero(hero):
    """规整一条英雄记录：补 CmdHeroData 的数值字段，其它键原样保留。"""
    src = dict(hero) if isinstance(hero, dict) else {}
    out = {
        "iHeroId": _as_int(src.pop("iHeroId", 0)),
        "iBaseId": _as_int(src.pop("iBaseId", 0)),
        "iLevel": _as_int(src.pop("iLevel", 1), 1),
        "iExp": _as_int(src.pop("iExp", 0)),
        "iStarLevel": _as_int(src.pop("iStarLevel", 1), 1),
        "iPower": _as_int(src.pop("iPower", 0)),
    }
    out.update(src)               # iGetTime / iSkinId / uiHeroShapeId / ... 全部保留
    return out


def _norm_team_heroes(seq):
    """[(hid, squad, lord)] -> [[hid, squad, lord]]；JSON 要数组，读回来再转元组。"""
    out = []
    for item in seq or []:
        if isinstance(item, (list, tuple)) and item:
            out.append([_as_int(item[0]),
                        _as_int(item[1], 1) if len(item) > 1 else 1,
                        _as_int(item[2]) if len(item) > 2 else 0])
    return out


def _norm_scores(raw):
    """关卡分：键统一成 int，值统一成 int，重复键取最大。"""
    out = {}
    if isinstance(raw, dict):
        for key, val in raw.items():
            sid = _as_int(key, -1)
            if sid < 0:
                continue
            score = _as_int(val, 0)
            out[sid] = max(out.get(sid, 0), score)
    return out


def _schema_error(data):
    """结构校验：返回第一处错误的中文说明，None 表示通过。"""
    if not isinstance(data, dict):
        return "顶层不是 JSON 对象"
    for key in _lists:
        if key in data and not isinstance(data[key], list):
            return "%s 不是数组" % key
    for key in _dicts:
        if key in data and not isinstance(data[key], dict):
            return "%s 不是对象" % key
    if "next_hero_id" in data and not (
            isinstance(data["next_hero_id"], int) and not isinstance(data["next_hero_id"], bool)):
        return "next_hero_id 不是整数"

    for i, hero in enumerate(data.get("heroes") or []):
        if not isinstance(hero, dict):
            return "heroes[%d] 不是对象" % i
        if not _is_id(hero.get("iHeroId")):
            return "heroes[%d].iHeroId 非法" % i
        if not _is_id(hero.get("iBaseId")):
            return "heroes[%d].iBaseId 非法" % i

    team = data.get("team")
    if isinstance(team, dict):
        members = team.get("heroes")
        if "heroes" in team and not isinstance(members, list):
            return "team.heroes 不是数组"
        for i, item in enumerate(members or []):
            if not isinstance(item, (list, tuple)) or not 1 <= len(item) <= 3:
                return "team.heroes[%d] 不是 [hero_id, squad, lord]" % i
            if not _is_id(item[0]):
                return "team.heroes[%d][0] 非法" % i

    for key, score in (data.get("stage_scores") or {}).items():
        if not _is_id(key):
            return "stage_scores 键非法: %r" % (key,)
        if not isinstance(score, int) or isinstance(score, bool):
            return "stage_scores[%s] 不是整数" % key

    for i, item in enumerate(data.get("mail") or []):
        if not isinstance(item, dict):
            return "mail[%d] 不是对象" % i
    return None


def _merge(default, cur):
    """default 提供缺省，cur 有值优先；两边都是对象则逐层合并，未知键全部保留。"""
    if isinstance(default, dict) and isinstance(cur, dict):
        out = dict(default)
        for key, val in cur.items():
            if key in out and isinstance(out[key], dict) and isinstance(val, dict):
                out[key] = _merge(out[key], val)
            else:
                out[key] = copy.deepcopy(val)
        return out
    return copy.deepcopy(cur) if cur is not None else copy.deepcopy(default)


def migrate(old):
    """旧档/半档 -> 完整档：补缺失键的默认值，保留所有未知键。"""
    if not isinstance(old, dict):
        return _defaults()
    out = _merge(_defaults(), old)
    # 合并后按职责再规整一次类型
    out["version"] = SAVE_VERSION
    out["heroes"] = [_norm_hero(h) for h in out["heroes"] if isinstance(h, dict)]
    team = out["team"] if isinstance(out["team"], dict) else {}
    out["team"] = {"current_team_id": _as_int(team.get("current_team_id"), 1),
                   "heroes": _norm_team_heroes(team.get("heroes"))}
    bag = out["hero_bag"] if isinstance(out["hero_bag"], dict) else {}
    bag["capacity"] = max(0, _as_int(bag.get("capacity"), DEFAULT_BAG_CAPACITY))
    # 保留旧版本标记；已有容量只升到当前官方初始值，绝不降低老档扩容。
    if _as_int(bag.get("v"), 1) < BAG_CAPACITY_VERSION:
        bag["capacity"] = max(bag["capacity"], DEFAULT_BAG_CAPACITY)
        bag["v"] = BAG_CAPACITY_VERSION
    out["hero_bag"] = bag
    out["stage_scores"] = _norm_scores(out["stage_scores"])
    cur = out["currency"] if isinstance(out["currency"], dict) else {}
    out["currency"] = {k: _as_int(cur.get(k), 0) for k in CURRENCY_KEYS}
    lot = out["lottery"] if isinstance(out["lottery"], dict) else {}
    lot["total_draws"] = _as_int(lot.get("total_draws"), 0)
    lot["pity"] = lot["pity"] if isinstance(lot.get("pity"), dict) else {}
    out["lottery"] = lot
    meta = out["meta"] if isinstance(out["meta"], dict) else {}
    meta["uid"] = _as_int(meta.get("uid"), 0) or _rand_uid()
    meta["level"] = _as_int(meta.get("level"), 1)
    meta["exp"] = _as_int(meta.get("exp"), 0)
    meta.setdefault("name", "玩家")
    meta.setdefault("created_at", _now_iso())
    out["meta"] = meta
    out["next_hero_id"] = max(_as_int(out.get("next_hero_id"), HERO_ID_START), HERO_ID_START)
    return out


# ---------------------------------------------------------------- 磁盘读写

def _quarantine(path):
    """把坏档改名成 save.json.bad-<ts>（内容一字不改，绝不删除）。"""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dest = "%s.bad-%s" % (path, stamp)
    n = 1
    while os.path.exists(dest):
        dest = "%s.bad-%s-%d" % (path, stamp, n)
        n += 1
    try:
        os.replace(path, dest)
    except OSError:
        return "%s（改名失败，原文件保留）" % path
    return dest


def load(path=None):
    """读盘并装入内存；文件缺失/损坏/结构非法 -> 用默认档（坏档改名留证）。"""
    global _data, _loaded
    target = _resolve(path)
    raw = None
    problem = None
    try:
        with open(target, "r", encoding="utf-8") as fp:
            raw = json.load(fp)
    except FileNotFoundError:
        problem = None                      # 首次启动，正常情况
    except (OSError, ValueError) as exc:    # ValueError 覆盖 JSON 语法错 + UnicodeDecodeError
        problem = "%s: %s" % (type(exc).__name__, exc)

    if problem is None and raw is not None:
        problem = _schema_error(raw)

    if problem is not None:
        _warn("存档不可用（%s），已隔离到 %s，本次改用默认档" % (problem, _quarantine(target)))
        data = _defaults()
        synthesized = True                  # 新生成的档需要落盘，uid/created_at 才稳定
    elif raw is None:
        data = _defaults()
        synthesized = True                  # 首次启动：先把默认档写下去
    else:
        data = migrate(raw)
        synthesized = False                 # 读到真档，内存与磁盘一致，不算脏

    with _lock:
        _data = data
        _loaded = True
        if synthesized:
            _touch_locked()
    return copy.deepcopy(data)


def save(path=None):
    # Serialize snapshots and replaces without holding the data lock during I/O.
    global _dirty
    with _save_lock:
        try:
            return _save_once(path)
        except OSError:
            with _lock:
                _dirty = True
            raise


def _save_once(path=None):
    """原子写：唯一临时文件 -> fsync -> os.replace -> 目录 fsync（尽力而为）。"""
    global _dirty, _last_save
    target = _resolve(path)
    with _lock:                             # 只在拷快照时持锁，I/O 放开，别卡住监听线程
        # Compact JSON uses the C encoder and avoids formatting megabytes of
        # unchanged inventory on every battle. Atomic replace/fsync stay intact.
        payload = json.dumps(_data, ensure_ascii=False, separators=(',', ':'))
        _dirty = False

    directory = os.path.dirname(os.path.abspath(target))
    os.makedirs(directory, exist_ok=True)
    # 唯一临时文件：并发 save/外部清理都可能拿走默认 .tmp，写盘到 replace 之间
    # 不能共享同一个名字。
    tmp = "%s.tmp-%d-%d" % (target, os.getpid(), threading.get_ident())
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as fp:
            fp.write(payload)
            fp.flush()
            os.fsync(fp.fileno())
        # Windows readers may briefly omit delete sharing; keep atomic replacement.
        for attempt in range(4):
            try:
                os.replace(tmp, target)
                break
            except OSError as exc:
                if getattr(exc, 'winerror', None) not in (5, 32, 33) or attempt == 3:
                    raise
                time.sleep(0.025 * 2 ** attempt)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    try:                                    # 目录项落盘；Windows 打不开目录，失败忽略
        handle = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(handle)
        finally:
            os.close(handle)
    except OSError:
        pass

    with _lock:
        _last_save = time.monotonic()
    return target


def _ensure_loaded():
    if not _loaded:                         # load 本身幂等，多线程同时进也只是重复读一次盘
        load()


# ---------------------------------------------------------------- 通用读写

def get(key, default=None):
    """按键取一份快照；键不存在返回 default。"""
    _ensure_loaded()
    with _lock:
        if key not in _data:
            return default
        return copy.deepcopy(_data[key])


def set(key, value):
    """改内存，不落盘（落盘交给 flush_if_dirty / save）。"""
    _ensure_loaded()
    with _lock:
        _data[key] = copy.deepcopy(value)
        _touch_locked()


def _changed_snapshot(previous, value):
    """Reuse private unchanged branches; copy only modified JSON subtrees."""
    if previous == value:
        return previous
    if isinstance(previous, dict) and isinstance(value, dict):
        return {k: _changed_snapshot(previous[k], v) if k in previous else copy.deepcopy(v)
                for k, v in value.items()}
    if isinstance(previous, list) and isinstance(value, list):
        return [_changed_snapshot(previous[i], v) if i < len(previous) else copy.deepcopy(v)
                for i, v in enumerate(value)]
    return copy.deepcopy(value)


def set_if_changed(key, value):
    """Keep an isolated snapshot, without copying/dirtying an unchanged value."""
    _ensure_loaded()
    with _lock:
        if key in _data and _data[key] == value:
            return False
        _data[key] = _changed_snapshot(_data.get(key), value)
        _touch_locked()
        return True


def transaction_snapshot(key, value):
    """Read-only rollback snapshot. Deep-copy it before restoring mutable data.

    Published state branches are private and replaced, never handed out for
    mutation. An unchanged branch can therefore be shared until rollback.
    """
    with _lock:
        return _changed_snapshot(_data.get(key) if _loaded else None, value)


def reset():
    """Replace the complete in-memory save with official fresh-account defaults."""
    global _data, _loaded
    with _lock:
        _data = _defaults()
        _loaded = True
        _touch_locked()
        return copy.deepcopy(_data)


def mark_dirty():
    with _lock:
        _touch_locked()


def flush_if_dirty(min_interval_s=0.0):
    """有改动且距上次写盘超过 min_interval_s 才写，返回是否真的写了。"""
    with _lock:
        if not _dirty:
            return False
        if min_interval_s > 0 and time.monotonic() - _last_save < min_interval_s:
            return False
    save()
    return True


# ---------------------------------------------------------------- 英雄

def _bump_next_id_locked():
    """保证 next_hero_id 永远大于现有最大 iHeroId（调用方必须持锁）。"""
    current = _as_int(_data.get("next_hero_id"), HERO_ID_START)
    top = 0
    for hero in _data.get("heroes") or []:
        top = max(top, _as_int(hero.get("iHeroId")))
    _data["next_hero_id"] = max(current, top + 1, HERO_ID_START)


def heroes():
    """全部英雄；[] 表示还没播种，由调用方灌默认英雄。"""
    _ensure_loaded()
    with _lock:
        return copy.deepcopy(_data["heroes"])


def set_heroes(heroes):
    _ensure_loaded()
    with _lock:
        _data["heroes"] = [_norm_hero(h) for h in heroes or [] if isinstance(h, dict)]
        _bump_next_id_locked()
        _touch_locked()


def add_hero(hero):
    """加一个英雄；iHeroId 已存在或非法返回 False。"""
    if not isinstance(hero, dict):
        return False
    _ensure_loaded()
    hero_id = _as_int(hero.get("iHeroId"), -1)
    if hero_id <= 0:
        return False
    with _lock:
        for exist in _data["heroes"]:
            if _as_int(exist.get("iHeroId")) == hero_id:
                return False
        _data["heroes"].append(_norm_hero(hero))
        _bump_next_id_locked()
        _touch_locked()
        return True


def next_hero_id():
    """分配下一个英雄 id：只增不减，跨重启单调（计数器已持久化）。"""
    _ensure_loaded()
    with _lock:
        _bump_next_id_locked()
        hero_id = _as_int(_data.get("next_hero_id"), HERO_ID_START)
        _data["next_hero_id"] = hero_id + 1
        _touch_locked()
        return hero_id


# ---------------------------------------------------------------- 队伍

def team():
    """返回 (队号, [(hero_id, squad, lord_pos), ...])，与 team_store.get_team 同形。"""
    _ensure_loaded()
    with _lock:
        block = _data.get("team") or {}
        team_id = _as_int(block.get("current_team_id"), 1)
        members = [(m[0], m[1], m[2]) for m in _norm_team_heroes(block.get("heroes"))]
        return team_id, members


def set_team(team_id, heroes):
    _ensure_loaded()
    with _lock:
        _data["team"] = {"current_team_id": _as_int(team_id, 1),
                         "heroes": _norm_team_heroes(heroes)}
        _touch_locked()


# ---------------------------------------------------------------- 仓库容量

def hero_bag_capacity(default=DEFAULT_BAG_CAPACITY):
    _ensure_loaded()
    with _lock:
        bag = _data.get("hero_bag") or {}
        if "capacity" not in bag:
            return default
        return _as_int(bag.get("capacity"), default)


def set_hero_bag_capacity(value):
    """只做非负钳制；上限仍由 hero_bag.MAX_CAPACITY（env）负责，避免两处政策打架。

    同时写入版本标记，避免迁移逻辑覆盖代码显式设置的容量。
    """
    _ensure_loaded()
    with _lock:
        bag = _data.setdefault("hero_bag", {})
        bag["capacity"] = max(0, _as_int(value, 0))
        bag["v"] = BAG_CAPACITY_VERSION
        _touch_locked()


# ---------------------------------------------------------------- 关卡

def stage_scores():
    """{stageId(int): 最高星级}"""
    _ensure_loaded()
    with _lock:
        return _norm_scores(_data.get("stage_scores"))


def set_stage_score(stage_id, score):
    """只涨不跌：已有更高分则保留原值。返回存下来的分数。"""
    _ensure_loaded()
    sid = _as_int(stage_id, -1)
    if sid < 0:
        return 0
    with _lock:
        scores = _norm_scores(_data.get("stage_scores"))
        best = max(scores.get(sid, 0), _as_int(score, 0))
        scores[sid] = best
        _data["stage_scores"] = scores
        _touch_locked()
        return best


# ---------------------------------------------------------------- 货币

def currency():
    _ensure_loaded()
    with _lock:
        block = _data.get("currency") or {}
        return {key: _as_int(block.get(key), 0) for key in CURRENCY_KEYS}


def set_currency(**kw):
    """按名字局部更新（coin/diamond/energy）；不认识的键忽略，拼错不会写入。"""
    _ensure_loaded()
    with _lock:
        block = _data.setdefault("currency", {})
        for key, val in kw.items():
            if key in CURRENCY_KEYS:
                block[key] = _as_int(val, 0)
        _touch_locked()


# ---------------------------------------------------------------- 邮件

def mail():
    _ensure_loaded()
    with _lock:
        return copy.deepcopy(_data["mail"])


def set_mail(items):
    _ensure_loaded()
    with _lock:
        _data["mail"] = [copy.deepcopy(m) for m in items or [] if isinstance(m, dict)]
        _touch_locked()


def add_mail(item):
    """追一封邮件；没带 mail_id 就自动编一个（现有最大值 + 1）。返回 mail_id。"""
    if not isinstance(item, dict):
        return None
    _ensure_loaded()
    with _lock:
        entry = copy.deepcopy(item)
        mail_id = _as_int(entry.get("mail_id"), -1)
        if mail_id <= 0:
            top = 0
            for exist in _data["mail"]:
                top = max(top, _as_int(exist.get("mail_id")))
            mail_id = top + 1
        entry["mail_id"] = mail_id
        _data["mail"].append(entry)
        _touch_locked()
        return mail_id


def del_mail(mail_id):
    """按 mail_id 删除；删到了返回 True。"""
    _ensure_loaded()
    target = _as_int(mail_id, -1)
    with _lock:
        before = len(_data["mail"])
        _data["mail"] = [m for m in _data["mail"] if _as_int(m.get("mail_id"), -1) != target]
        removed = before - len(_data["mail"])
        if removed:
            _touch_locked()
        return removed > 0


# ---------------------------------------------------------------- 任务 / 抽卡 / 元信息

def quests():
    _ensure_loaded()
    with _lock:
        return copy.deepcopy(_data["quests"])


def set_quests(items):
    _ensure_loaded()
    with _lock:
        _data["quests"] = copy.deepcopy(items) if isinstance(items, list) else []
        _touch_locked()


def lottery():
    """{"total_draws": int, "pity": {池名: 计数}}；要改就用 set("lottery", ...)。"""
    _ensure_loaded()
    with _lock:
        block = copy.deepcopy(_data.get("lottery") or {})
    block["total_draws"] = _as_int(block.get("total_draws"), 0)
    block["pity"] = block.get("pity") if isinstance(block.get("pity"), dict) else {}
    return block


def meta():
    """{"uid", "name", "level", "exp", "created_at"}"""
    _ensure_loaded()
    with _lock:
        return copy.deepcopy(_data["meta"])


# ---------------------------------------------------------------- 自检

def _selfcheck():
    import shutil
    import tempfile

    def check(name, cond, detail=""):
        if cond:
            print("PASS  %s" % name)
            return
        print("FAIL  %s  %s" % (name, detail))
        raise SystemExit(1)

    work = tempfile.mkdtemp(prefix="wor_state_")
    keep_save_path = SAVE_PATH
    try:
        path = os.path.join(work, "save.json")

        # 1. 空目录 -> 默认档
        load(path)
        check("fresh defaults: heroes 为空（待播种）", heroes() == [])
        check("fresh defaults: 队伍默认 1 号空队", team() == (1, []))
        check("fresh defaults: 货币归零", currency() == {"coin": 0, "diamond": 0, "energy": 0})
        check("fresh defaults: 仓库容量 200", hero_bag_capacity() == 200)
        check("fresh defaults: uid 非 0", meta()["uid"] > 0)

        # 2. 播种（形状对齐 hero_build：id 100001 起，星级用各自合法最低星）
        base_ids = [2004, 2005, 2002, 2001, 2003, 2006, 2007, 2008, 2009, 2010]
        min_stars = {2001: 3, 2002: 4, 2003: 3, 2004: 5,
                     2005: 3, 2006: 4, 2007: 2, 2008: 1, 2009: 4, 2010: 3}
        seed = [{"iHeroId": 100001 + i, "iBaseId": bid,
                 "iStarLevel": min_stars[bid], "iPower": 800 + i * 137}
                for i, bid in enumerate(base_ids)]
        set_heroes(seed)
        set_team(1, [(100001, 1, 0), (100002, 1, 0)])
        set_hero_bag_capacity(250)
        set_currency(coin=1000, diamond=50, energy=30)
        set_stage_score(1001001, 3)
        set_quests([{"id": 1, "state": 1}])
        set("lottery", {"total_draws": 7, "pity": {"epic": 3}})
        set("meta", {"uid": 1234567890, "name": "测试员", "level": 5,
                     "exp": 120, "created_at": "2026-10-19T00:00:00"})
        add_mail({"title": "补偿", "coin": 100})
        add_mail({"title": "公告"})
        check("add_mail 自动编号 1,2", [m["mail_id"] for m in mail()] == [1, 2])

        before = {"heroes": heroes(), "team": team(), "bag": hero_bag_capacity(),
                  "currency": currency(), "scores": stage_scores(),
                  "mail": mail(), "quests": quests(), "lottery": lottery(),
                  "meta": meta(), "next": get("next_hero_id")}

        # 3. 存盘
        written = save(path)
        check("save 返回存档路径", written == path, written)
        check("save 落盘存在", os.path.isfile(path))
        check("save 不留下 .tmp", not os.path.exists(path + ".tmp"))

        # 4. 重载 + 全量比对
        load(path)
        after = {"heroes": heroes(), "team": team(), "bag": hero_bag_capacity(),
                 "currency": currency(), "scores": stage_scores(),
                 "mail": mail(), "quests": quests(), "lottery": lottery(),
                 "meta": meta(), "next": get("next_hero_id")}
        for key in before:
            check("round-trip 一致: %s" % key, before[key] == after[key],
                  "%r != %r" % (before[key], after[key]))
        check("stage_scores 键是 int", all(isinstance(k, int) for k in stage_scores()))
        check("team 成员是三元组", team()[1] == [(100001, 1, 0), (100002, 1, 0)])

        # 5. 坏 JSON -> 默认档 + 坏档改名留证
        bad = os.path.join(work, "bad.json")
        with open(bad, "w", encoding="utf-8") as fp:
            fp.write('{"heroes": [ oops')
        load(bad)
        bad_files = [n for n in os.listdir(work) if n.startswith("bad.json.bad-")]
        check("corrupt: 回落到默认档", heroes() == [] and currency()["coin"] == 0)
        check("corrupt: 坏档被改名留证", len(bad_files) == 1, bad_files)
        check("corrupt: 原文件已不在原位", not os.path.exists(bad))
        with open(os.path.join(work, bad_files[0]), encoding="utf-8") as fp:
            check("corrupt: 坏档内容未丢", fp.read() == '{"heroes": [ oops')

        # 6. 结构非法（JSON 合法但 shapes 不对）-> 同样隔离
        schema_bad = os.path.join(work, "schema.json")
        with open(schema_bad, "w", encoding="utf-8") as fp:
            fp.write('{"heroes": "nope"}')
        load(schema_bad)
        check("schema-invalid: 回落到默认档", heroes() == [])
        check("schema-invalid: 也被隔离",
              any(n.startswith("schema.json.bad-") for n in os.listdir(work)))

        # 7. add_hero 重复拒绝 / 正常追加
        load(path)
        check("add_hero 重复 id 被拒", add_hero({"iHeroId": 100001, "iBaseId": 2004}) is False)
        check("add_hero 新 id 通过",
              add_hero({"iHeroId": 900001, "iBaseId": 2011, "iStarLevel": 1}) is True)
        check("add_hero 再加一次仍被拒",
              add_hero({"iHeroId": 900001, "iBaseId": 2011}) is False)
        check("add_hero 非法 id 被拒", add_hero({"iBaseId": 2004}) is False)
        check("add_hero 后数量 +1", len(heroes()) == len(seed) + 1)

        # 8. 关卡分只涨不跌
        set_stage_score(1001001, 1)
        check("stage score 低分不覆盖", stage_scores()[1001001] == 3)
        set_stage_score(1001001, 5)
        check("stage score 高分覆盖", stage_scores()[1001001] == 5)
        check("stage score 新关写入", set_stage_score(1001002, 2) == 2)

        # 9. next_hero_id 跨重启单调
        load(path)
        first = next_hero_id()
        save(path)
        load(path)
        second = next_hero_id()
        save(path)
        load(path)
        third = next_hero_id()
        check("next_hero_id 连续分配递增", first < second < third,
              "%d / %d / %d" % (first, second, third))
        check("next_hero_id 大于已有最大 id",
              first > max(h["iHeroId"] for h in heroes()))

        # 10. migrate 补默认值 + 保留未知键
        migrated = migrate({"heroes": [], "weird_key": 123,
                            "meta": {"name": "老档"}})
        check("migrate 保留未知键", migrated.get("weird_key") == 123)
        check("migrate 补全 currency", migrated["currency"] ==
              {"coin": 0, "diamond": 0, "energy": 0})
        check("migrate 补全 meta 其它字段",
              migrated["meta"]["name"] == "老档" and migrated["meta"]["uid"] > 0
              and "created_at" in migrated["meta"])
        check("migrate 非 dict 输入给默认档", isinstance(migrate(None), dict))
        check("migrate 保留旧值", migrate({"hero_bag": {"capacity": 777}})["hero_bag"]["capacity"] == 777)
        # 老档容量不降低；无标记档补上当前版本标记。
        old_bag = migrate({"hero_bag": {"capacity": 200}})["hero_bag"]
        check("migrate 老档容量保持 200", old_bag["capacity"] == 200, old_bag)
        check("migrate 写入容量版本标记", old_bag.get("v") == BAG_CAPACITY_VERSION, old_bag)
        keep_bag = migrate({"hero_bag": {"capacity": 210, "v": BAG_CAPACITY_VERSION}})["hero_bag"]
        check("migrate 已标记的档不覆盖", keep_bag["capacity"] == 210, keep_bag)

        # 11. dirty / flush 限流（flush_if_dirty 不带路径，走模块级默认 SAVE_PATH）
        flush_path = os.path.join(work, "flush.json")
        globals()["SAVE_PATH"] = flush_path          # 只重定向默认路径，别污染真实存档
        load()                                       # 无参 -> 用默认路径；文件不存在 -> 默认档
        check("flush: 默认路径可读", load()["heroes"] == [])
        flush_if_dirty()                             # 先把默认档写下去
        check("flush: 默认档已落盘", os.path.isfile(flush_path))
        check("flush: 干净时不写", flush_if_dirty() is False)
        set_currency(coin=1)
        check("flush: 脏文件时写成功", flush_if_dirty() is True)
        check("flush: 内容已更新", load()["currency"]["coin"] == 1)
        check("flush: 写完后不再重复写", flush_if_dirty() is False)
        set_currency(coin=2)
        check("flush: min_interval 内被限流", flush_if_dirty(min_interval_s=3600) is False)
        save()
        check("flush: 限流后手动 save 生效", load()["currency"]["coin"] == 2)

        # 12. 邮件增删 + set_mail + 容量缺省参数
        load(path)
        check("del_mail 命中返回 True", del_mail(1) is True)
        check("del_mail 未命中返回 False", del_mail(999) is False)
        check("del_mail 只删目标", [m["mail_id"] for m in mail()] == [2])
        save(path)
        load(path)
        check("删信结果跨进程持久", [m["mail_id"] for m in mail()] == [2])
        set_mail([{"mail_id": 42, "title": "重设"}])
        check("set_mail 整体替换", [m["mail_id"] for m in mail()] == [42])
        set("hero_bag", {})
        check("hero_bag_capacity 缺省参数生效", hero_bag_capacity(123) == 123)

        print("ALL PASS")
        return 0
    finally:
        globals()["SAVE_PATH"] = keep_save_path      # 还原本进程真实默认路径
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass
    raise SystemExit(_selfcheck())
