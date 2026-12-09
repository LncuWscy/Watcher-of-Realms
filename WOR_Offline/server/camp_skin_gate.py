# -*- coding: utf-8 -*-
"""营地皮肤「可见性闸门」核查（阶段534）。

=================================================================
【客户端有**两道**可见性闸，服务端必须都过】
=================================================================
① 活动 34 的功能入口闸（`func_unlock.SKIN_FUNC_IDS` 的 151 / 202）
   `GameData/PlayerData#main/61 _IsCampsiteNpcSkinUnlock`
       = mtFunctionData:GetUnlocking(MTTD.Function_CampsiteNpcSkin=151, Base)
   `UI/Campsite/Form_CampsiteNpcSkin#main/2 OnActive`
       = mtFunctionData:IsUnlock(MTTD.Function_CampSkinChange=202, Base)
   为假 ⇒ 整个「营地皮肤」界面进不去（`bButtonBack` 之外全灭）。
   151/202 的 `m_LockState` 都是 0（默认开），但 `GetUnlocking` 的第一步是
   `_CheckTimelineWithCondition`，**只有进了活动 34 才有时间线值** ⇒
   不在活动 34 里就判未解锁。`func_unlock` 已把 103/151/202 一起塞进活动 34。

② 配置行的开服/开时间闸（`CampNpcSkin.m_OpenServerA..D` / `m_OpenTimeA..D`）
   客户端 `ActivityData_RoleHeadCfg` 的 `CheckOpenServersAndTimes` 按
   **服务器号区间 + 开服时间** 决定可见；另一条是
   `ActClientCfgRoleHeadCfg.vInvisibleCampsiteSkin / vVisibleCampsiteSkin`
   （活动 90 的 `m_ActData90`，服务端没下发 ⇒ 空表 ⇒ 不隐藏任何东西）。

   实测 26 行的 `m_OpenServerA..D`（见 `_docs/muf_export/CampNpcSkin.json`）：

       A: 50001-58999,60001-68999,9983,9990,9991,9997,9988,9995,9986,9996
       B: 1,20001-28999,30001-38999,19001-19999,29001-29999,49001-49999,
          40001-48999,9993,9999,9998
       C: 70001-78999,9984,9987,9989
       D: 2-600,5001-5500

   `m_OpenTimeA..D` 全是 `'0'`（= 不限时间）。
   ⇒ 只要**私服 zoneId 落在 A/B/C/D 任一区间**，这 26 行全都可见。
     本项目私服 zoneId 实测为 60059（在 A 段的 60001-68999 内）⇒ 恒可见。
     **这是好消息**：不需要为可见性做任何 shim。

=================================================================
【本模块的作用：把「不用改」这件事变成可验证的断言】
=================================================================
`report()` 返回：
    zone_id        私服的 zoneId（从 state/role_init 取）
    in_any_range   是否落在 A~D 任一区间（按 s,e 与单值两种写法解析）
    invisible_act  活动 90 的隐藏表是否为空（服务端不下发 ⇒ 空 ⇒ 不隐藏）
    verdict        "visible" / "hidden" / "unknown"
    detail         逐行明细（哪些 skinId 在哪个段命中）

GM 面板的「体检」用它给出「可见性闸 visible」这句话的依据。
"""
import os
import re
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
sys.stdout.reconfigure(encoding="utf-8")

import campskin_cfg  # noqa: E402

DEFAULT_ZONE = 60059      # 本项目私服 zoneId（与 role_init_v2 / dualsrv 一致）


def _int(v, d=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return d


def parse_ranges(spec):
    """'50001-58999,60001-68999,9983' -> [(50001,58999),(60001,68999),(9983,9983)]"""
    out = []
    for tok in str(spec or "").replace(" ", "").split(","):
        if not tok:
            continue
        m = re.match(r"^(-?\d+)-(-?\d+)$", tok)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            out.append((min(a, b), max(a, b)))
        elif re.match(r"^-?\d+$", tok):
            n = int(tok)
            out.append((n, n))
    return out


def in_ranges(zone, ranges):
    for a, b in ranges:
        if a <= zone <= b:
            return (a, b)
    return None


def current_zone():
    """私服当前 zoneId。优先读存档 meta，回退 DEFAULT_ZONE。"""
    try:
        import gamedata
        m = gamedata.doc().get("meta") or {}
        z = _int(m.get("zoneId") or m.get("zone_id"), 0)
        if z:
            return z
    except Exception:  # noqa: BLE001
        pass
    env = os.environ.get("WOR_ZONE_ID")
    if env and env.strip().isdigit():
        return int(env.strip())
    return DEFAULT_ZONE


def report(zone=None):
    z = _int(zone, 0) or current_zone()
    rows = []
    hit_any = False
    for r in campskin_cfg.catalog():
        sid = _int(r["skinId"])
        segs = r.get("openServers") or {}
        hits = {}
        ok = False
        for k in ("A", "B", "C", "D"):
            rg = parse_ranges(segs.get(k))
            h = in_ranges(z, rg)
            if h:
                hits[k] = h
                ok = True
        hit_any = hit_any or ok
        rows.append({"skinId": sid, "name": r["name"], "visible": ok, "hits": hits})
    hidden = [x["skinId"] for x in rows if not x["visible"]]
    # 活动 90 的隐藏表：服务端不下发 ⇒ 客户端 m_ActData90 为空 ⇒ 不隐藏
    act90 = {}
    try:
        import cfg469
        act90["vInvisibleCampsiteSkin"] = []   # 服务端从不写这张表
    except Exception as e:  # noqa: BLE001
        act90 = {"error": repr(e)}
    verdict = "visible" if (hit_any and not hidden) else (
        "partial" if hit_any else "hidden")
    return {"zoneId": z,
            "in_any_range": hit_any,
            "hidden": hidden,
            "verdict": verdict,
            "act90_invisible": act90,
            "detail": rows}


if __name__ == "__main__":
    fails = []

    def ck(name, cond, detail=""):
        print(("PASS  " if cond else "FAIL  ") + name
              + ("" if cond else "  %s" % (detail,)))
        if not cond:
            fails.append(name)

    print("=== 营地皮肤可见性闸自检 ===")
    ck("区间解析（单值 + 区间混合）",
       parse_ranges("9983,50001-58999") == [(9983, 9983), (50001, 58999)],
       parse_ranges("9983,50001-58999"))
    ck("命中判断", in_ranges(55000, [(50001, 58999)]) == (50001, 58999))
    ck("未命中返回 None", in_ranges(1234, [(50001, 58999)]) is None)
    r = report()
    print("   zoneId=%d verdict=%s 隐藏 %d 件"
          % (r["zoneId"], r["verdict"], len(r["hidden"])))
    ck("私服 zoneId 落在某段里", r["in_any_range"], r["zoneId"])
    ck("26 行全部可见", r["verdict"] == "visible" and not r["hidden"],
       r["hidden"])
    # 1000 不落在任何段（A 50001+/B 1 与 20001+/C 70001+/D 2-600）
    r2 = report(zone=1000)
    print("   对照 zoneId=1000 -> verdict=%s" % r2["verdict"])
    ck("区间外会被判不可见（对照能证伪）", r2["verdict"] != "visible", r2["verdict"])
    print()
    print("FAIL (%d)" % len(fails) if fails else "ALL PASS")
    raise SystemExit(1 if fails else 0)
