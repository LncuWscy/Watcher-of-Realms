# -*- coding: utf-8 -*-
"""玩家档案（GM 可控的等级 / 名字 / 经验）。

【为什么不塞进 gamedata】
  gamedata 是「玩家拥有什么」的真源，结构一动全链都要跟着核对。
  GM 的等级/名字是**另一类**数据（角色外观属性，不进任何业务下发链），
  单独存一个 save 键更干净，也避免和正在并行开发的服务端模块抢同一个文件。

【存哪】
  save.json 的顶层键 `player_profile`：{"level": int, "name": str, "exp": int}
  由 state 统一落盘，和 gamedata 共用同一份存档文件但互不干扰。

【初始值从哪来】
  level=0 / name="" 表示「还没被设定过」→ 首次取用时用环境变量播种：
    WOR_ROLE_LEVEL / WOR_ROLE_NAME / WOR_ROLE_UID
  这样既保留了「用环境变量起一个指定形态」的既有做法，
  又让 GM 改过之后以存档为准（改完重启不丢）。

自检：python gm_profile.py
"""
import os
import sys


import state  # noqa: E402

KEY = "player_profile"
DEFAULTS = {"level": 0, "name": "", "exp": 0, "birth_month": 0, "birth_day": 0,
            "face_id": 1, "face_frame_id": 0}


def _env_int(name, default):
    try:
        return int(os.environ.get(name, "") or default)
    except Exception:  # noqa: BLE001
        return default


def profile():
    """当前档案（已播种）。返回的是**内存对象的副本**，改它不会生效 —— 用 set_profile。"""
    raw = state.get(KEY) or {}
    p = dict(DEFAULTS)
    if isinstance(raw, dict):
        p.update({k: raw.get(k, DEFAULTS[k]) for k in DEFAULTS})
    changed = False
    if not p.get("level"):
        p["level"] = max(1, _env_int("WOR_ROLE_LEVEL", 1))
        changed = True
    if not p.get("name"):
        p["name"] = os.environ.get("WOR_ROLE_NAME") or "Player"
        changed = True
    if changed:
        state.set(KEY, p)
    return p


def set_profile(level=None, name=None, exp=None):
    """改档案并落盘。返回新档案。"""
    p = profile()
    if level not in (None, ""):
        p["level"] = max(1, int(level))
    if name not in (None, ""):
        p["name"] = str(name)[:32]
    if exp not in (None, ""):
        p["exp"] = max(0, int(exp))
    state.set(KEY, p)
    # 历史代码还有体力上限等路径读取 state.meta。档案改动必须同步过去，
    # 否则 GM 改过等级后登录显示新等级，服务端体力上限却仍按旧等级计算。
    meta = state.meta() or {}
    meta["level"] = int(p["level"])
    meta["exp"] = int(p["exp"])
    if p.get("name"):
        meta["name"] = p["name"]
    state.set("meta", meta)
    state.save()
    return p


def uid():
    return _env_int("WOR_ROLE_UID", 10001)


def _selftest():
    import tempfile
    fails = []

    def check(name, cond, detail=""):
        print("   [%s] %-40s %s" % ("OK" if cond else "!!", name, detail))
        if not cond:
            fails.append(name)

    tmp = tempfile.mkdtemp(prefix="wor_prof_")
    state.SAVE_PATH = os.path.join(tmp, "save.json")
    state._data = state._defaults()
    state._loaded = True

    os.environ.pop("WOR_ROLE_LEVEL", None)
    os.environ.pop("WOR_ROLE_NAME", None)
    p = profile()
    check("未设定时用默认值", p["level"] == 1 and p["name"] == "Player", str(p))

    os.environ["WOR_ROLE_LEVEL"] = "7"
    os.environ["WOR_ROLE_NAME"] = "EnvName"
    state.set(KEY, None)
    p = profile()
    check("空档时用环境变量播种", p["level"] == 7 and p["name"] == "EnvName", str(p))
    os.environ.pop("WOR_ROLE_LEVEL", None)

    p = set_profile(level=42, name="GM改的", exp=9)
    check("设定生效", p["level"] == 42 and p["name"] == "GM改的", str(p))
    state.load()
    p = profile()
    check("落盘后重载仍在（不被环境变量覆盖）",
          p["level"] == 42 and p["name"] == "GM改的", str(p))
    check("名字长度限制", len(set_profile(name="x" * 99)["name"]) == 32, "")
    check("等级下限 1", set_profile(level=-5)["level"] == 1, "")

    print()
    if fails:
        print("自检失败 %d 项：%s" % (len(fails), fails))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(_selftest())
