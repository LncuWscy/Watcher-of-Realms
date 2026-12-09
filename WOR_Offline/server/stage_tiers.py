# -*- coding: utf-8 -*-
"""主线三档难度注册表（阶段503）—— 普通 / 困难 / 专家。

=================================================================
【为什么需要这一层】
=================================================================
主线在客户端是**三个难度页签**，数据上就是 `Chapter.m_ChapterTypeId` 的三个取值：

    | 档位 | ChapterTypeId | 章节          | 关数 |
    |------|---------------|---------------|------|
    | 普通 | 10            | 1001 ~ 1011   | 152  |
    | 困难 | 11            | 1101 ~ 1110   | 135  |
    | 专家 | 12            | 1201 ~ 1210   | 126  |

配置真值来自 `questcfg.CHAPTERTYPE()`（`10 普通 / 11 困难 / 12 专家`），不是猜的。

在此之前的服务端只有「主线 = type 10」这一种概念（`cfg469.MAIN_CHAPTER_TYPE = 10`，
`handlers.stage_ids()` 也只返回 152 关），于是出现两个后果：

  ① GM 面板的关卡页只列普通 152 关，「全部解锁并 3 星」也只写这 152 条
     ⇒ 困难与专家在存档里永远是 0 星 ⇒ 客户端上这两档一直是空的。
  ② 困难/专家的关卡**已经**在 `10602` 里下发（阶段502 的 `stage_extra` 补的 261 关），
     所以问题不在下发，而在「没人给它们写进度」。

=================================================================
【三档是链式解锁的（配置真值）】
=================================================================
    困难首关 1101001.m_PreStageId = 1005001   （普通 N5-1）
    专家首关 1201001.m_PreStageId = 1105013   （困难 H5-13）

也就是说：想进困难，普通至少要打到 N5-1；想进专家，困难至少要打到 H5-13。
这就是 `gate()` / `cascade` 的来源 —— 「只解困难」这种操作在前置没满足时
等于往存档里写了客户端根本看不到的进度（玩家点不进那一档），
所以 `plan(cascade=...)` 会把「为满足入口而必须一起解的前置」算进来。

=================================================================
【对外接口】
=================================================================
    tiers()                     三档元信息（含关数 / 章节）
    stage_ids(tier)             某档的全部关卡（按幕序，不是 id 序）
    all_stage_ids()             三档合起来
    tier_of(stage_id)           某关属哪档（不在三档内返回 None）
    entry(tier)                 该档首关
    gate(tier)                  该档入口前置关（跨档的那一条）
    progress(tier, scores)      该档进度（已通 / 星级 / 第一个未通关）
    plan(tiers, cascade)        解锁计划（纯计算，不写盘）
    selftest()                  `python stage_tiers.py`

★ 本模块**不写任何数据**。它是「三档是什么」的唯一事实来源，
  写盘由 `gamedata.set_stage_score()` 负责，两者分开才有得测。
"""
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import cfg469  # noqa: E402

# 档位键 -> ChapterTypeId（顺序即客户端页签顺序）
TIER_TYPE = {
    "normal": 10,
    "hard": 11,
    "expert": 12,
}
TIER_ORDER = ("normal", "hard", "expert")
TIER_NAME = {"normal": "普通", "hard": "困难", "expert": "专家"}
TIER_CODE = {"normal": "N", "hard": "H", "expert": "E"}
TIER_TYPE_NAME = {v: TIER_NAME[k] for k, v in TIER_TYPE.items()}

_CACHE = {}


# ---------------------------------------------------------------- 基础查询
def _chapters():
    """{tier: [chapter_dict, ...]}，按 m_ChapterIndex 排序（客户端页签顺序）。"""
    if "chapters" in _CACHE:
        return _CACHE["chapters"]
    out = {t: [] for t in TIER_ORDER}
    try:
        for c in cfg469.chapters(main_only=False):
            t = int(c.get("m_ChapterTypeId") or 0)
            for k, v in TIER_TYPE.items():
                if t == v:
                    out[k].append(c)
    except Exception as e:  # noqa: BLE001
        print("[stage_tiers] Chapter 表读取失败: %r" % (e,))
    for k in out:
        out[k].sort(key=lambda d: (int(d.get("m_ChapterIndex") or 0),
                                  int(d.get("m_ChapterId") or 0)))
    _CACHE["chapters"] = out
    return out


def _by_chapter():
    """{chapterId: [stage_id, ...]}（升序）。"""
    if "by_ch" in _CACHE:
        return _CACHE["by_ch"]
    by = {}
    try:
        ik = cfg469.idx("Stage")
        ci, si = ik.get("m_ChapterId"), ik.get("m_StageId")
        if ci is not None and si is not None:
            for r in cfg469.rows("Stage"):
                if ci >= len(r) or si >= len(r):
                    continue
                try:
                    by.setdefault(int(r[ci]), []).append(int(r[si]))
                except (TypeError, ValueError):
                    continue
    except Exception as e:  # noqa: BLE001
        print("[stage_tiers] Stage 表读取失败: %r" % (e,))
    for k in by:
        by[k].sort()
    _CACHE["by_ch"] = by
    return by


def _pre_of(stage_id):
    """该关的 m_PreStageId（数组或标量，两种形态都容忍）。"""
    st = cfg469.stage(stage_id) or {}
    v = st.get("m_PreStageId")
    if isinstance(v, (list, tuple)):
        return [int(x) for x in v if isinstance(x, (int, float))]
    try:
        iv = int(v)
    except (TypeError, ValueError):
        return []
    return [iv] if iv else []


def _topo(ids):
    """章内按 preStage 拓扑排序；断链/成环的残余按 id 追加（一关不丢）。

    困难/专家的 id 序恰好等于幕序（实测 0 处违例），
    但普通档第 9 章不是（1009007 → 1009017 → 1009008），
    所以这里统一走拓扑，而不是「id 序看起来对就用 id 序」。
    """
    ins = set(ids)
    done, placed = set(), []
    changed = True
    while changed:
        changed = False
        for sid in sorted(ids):
            if sid in done:
                continue
            pre = [p for p in _pre_of(sid) if p in ins]
            if all(p in done for p in pre):
                placed.append(sid)
                done.add(sid)
                changed = True
    rest = [s for s in sorted(ids) if s not in done]
    if rest:
        print("[stage_tiers] 有 %d 关 preStage 成环或断链，按 id 追加: %s"
              % (len(rest), rest[:6]))
        placed.extend(rest)
    return placed


def chapters_of(tier):
    """某档的章节列表（每项带 stageIds，已按幕序排好）。"""
    t = _norm(tier)
    if t is None:
        return []
    by = _by_chapter()
    out = []
    for c in _chapters().get(t) or []:
        cid = int(c.get("m_ChapterId") or 0)
        ids = _topo(by.get(cid) or [])
        if not ids:
            continue
        out.append({
            "id": cid,
            "tier": t,
            "tierName": TIER_NAME[t],
            "index": int(c.get("m_ChapterIndex") or 0),
            "name": (c.get("m_mChapterName") or "").strip() or ("章节 %d" % cid),
            "maxStar": int(c.get("m_ChapterMaxStar") or 0),
            "stageIds": ids,
        })
    return out


def stage_ids(tier):
    """某档的全部关卡 id（按章节顺序 + 章内幕序）。"""
    out = []
    for c in chapters_of(tier):
        out.extend(c["stageIds"])
    return out


def all_stage_ids(tiers=None):
    out = []
    for t in (tiers or TIER_ORDER):
        out.extend(stage_ids(t))
    return out


_OWNER = {}


def tier_of(stage_id):
    """某关属哪档；不在三档里返回 None。"""
    try:
        sid = int(stage_id)
    except (TypeError, ValueError):
        return None
    if not _OWNER:
        for t in TIER_ORDER:
            for sid2 in stage_ids(t):
                _OWNER.setdefault(sid2, t)
    return _OWNER.get(sid)


def tier_of_chapter(chapter_id):
    try:
        cid = int(chapter_id)
    except (TypeError, ValueError):
        return None
    for t in TIER_ORDER:
        for c in _chapters().get(t) or []:
            if int(c.get("m_ChapterId") or 0) == cid:
                return t
    return None


def _norm(tier):
    """把 'hard' / '困难' / 11 统一成内部键；不认识返回 None。"""
    if tier is None:
        return None
    s = str(tier).strip().lower()
    if s in TIER_TYPE:
        return s
    if s.isdigit():
        v = int(s)
        for k, tv in TIER_TYPE.items():
            if v == tv:
                return k
        # 也允许直接给档位序号 1/2/3
        if 1 <= v <= len(TIER_ORDER):
            return TIER_ORDER[v - 1]
        return None
    for k, n in TIER_NAME.items():
        if s == n:
            return k
    return None


def norm(tier):
    """对外暴露的归一化（gm_actions 用）。"""
    return _norm(tier)


# ---------------------------------------------------------------- 入口门槛
def entry(tier):
    """该档首关（= 页签里第一个可点的关）。"""
    ids = stage_ids(tier)
    return ids[0] if ids else 0


def gate(tier):
    """该档入口前置关。

    返回 {"stageId", "tier", "from"}：
        stageId = 首关的 m_PreStageId（跨档那一条），没有则 0
        tier    = 那个前置关属哪档（普通档首关无前置 → None）
        from    = "cfg"（读配置真值） / "none"
    """
    t = _norm(tier)
    sid = entry(t) if t else 0
    if not sid:
        return {"stageId": 0, "tier": None, "from": "none"}
    pre = [p for p in _pre_of(sid) if _norm(tier_of(p)) != t]
    if not pre:
        return {"stageId": 0, "tier": None, "from": "none",
                "note": "首关没有跨档前置"}
    g = pre[0]
    return {"stageId": g, "tier": tier_of(g), "from": "cfg"}


def cascade_ids(tier, mode="chain"):
    """为满足「档位入口」，在**前置档**里必须解锁到哪一关。

    mode:
        "none"  什么都不补（只解本档，前置没满足时玩家点不进去）
        "chain" 只补前置档从首关到入口门槛关这一串（默认）
        "tier"  把前置档整档补满（最保险，写得多）

    返 {"mode", "tier", "stageIds", "gateStageId", "gateTier"}；
    前置已经满足或本档无前置时 stageIds 为空。
    """
    t = _norm(tier)
    g = gate(t) if t else {"stageId": 0, "tier": None}
    out = {"mode": mode, "tier": t, "stageIds": [], "gateStageId": g.get("stageId") or 0,
           "gateTier": g.get("tier")}
    if mode == "none" or not g.get("stageId"):
        return out
    gt = g.get("tier")
    if not gt:
        return out
    gsid = int(g["stageId"])
    if mode == "tier":
        ids = list(stage_ids(gt))
    else:  # chain
        ids = []
        for sid in stage_ids(gt):
            ids.append(sid)
            if sid == gsid:
                break
    out["stageIds"] = ids
    return out


# ---------------------------------------------------------------- 进度
def progress(tier, score_fn):
    """某档进度。

    `score_fn(stage_id) -> 星级`：调用方传 `gamedata.stage_score`
    （它会处理剧情关别名组，不能在这里裸查存档字典）。
    """
    t = _norm(tier)
    if not t:
        return {}
    ids = stage_ids(t)
    if not ids:
        return {"tier": t, "total": 0}
    stars = 0
    passed = 0
    first_unpassed = 0
    for sid in ids:
        try:
            sc = int(score_fn(sid) or 0)
        except Exception:  # noqa: BLE001
            sc = 0
        stars += sc
        if sc > 0:
            passed += 1
        elif not first_unpassed:
            first_unpassed = sid
    g = gate(t)
    gate_ok = True
    if g.get("stageId"):
        try:
            gate_ok = int(score_fn(int(g["stageId"])) or 0) > 0
        except Exception:  # noqa: BLE001
            gate_ok = False
    return {
        "tier": t,
        "name": TIER_NAME[t],
        "code": TIER_CODE[t],
        "chapterType": TIER_TYPE[t],
        "chapters": len(chapters_of(t)),
        "total": len(ids),
        "passed": passed,
        "stars": stars,
        "maxStars": len(ids) * 3,
        "firstUnpassed": first_unpassed,
        "entry": entry(t),
        "gate": g,
        "gateSatisfied": bool(gate_ok),
        "playable": bool(gate_ok),
        "done": passed >= len(ids),
    }


def tiers():
    """三档元信息（不含进度，进度要传 score_fn）。"""
    out = []
    for t in TIER_ORDER:
        ids = stage_ids(t)
        out.append({
            "tier": t,
            "name": TIER_NAME[t],
            "code": TIER_CODE[t],
            "chapterType": TIER_TYPE[t],
            "chapters": len(chapters_of(t)),
            "total": len(ids),
            "entry": ids[0] if ids else 0,
            "gate": gate(t),
        })
    return out


# ---------------------------------------------------------------- 解锁计划
def plan(tiers=None, cascade="chain"):
    """纯计算：解这些档需要写哪些关卡。

    返 {"stageIds":[...], "tiers":{tier:{count}}, "cascade":{tier:[...]}, "skipped":[]}
    **不写盘、不判星级** —— 星级由调用方给。
    """
    want = _as_list(tiers)
    ids, seen = [], set()
    per, cas = {}, {}
    for t in want:
        c = cascade_ids(t, cascade)
        cas[t] = c["stageIds"]
        own = stage_ids(t)
        per[t] = len(own)
        for sid in list(c["stageIds"]) + own:
            if sid in seen:
                continue
            seen.add(sid)
            ids.append(sid)
    return {"stageIds": ids, "tiers": per, "cascade": cas}


def _as_list(tiers):
    """把 'all' / ['hard','expert'] / 'hard,expert' / None 统一成档位键列表。"""
    if tiers is None:
        return list(TIER_ORDER)
    if isinstance(tiers, (list, tuple, set)):
        raw = list(tiers)
    else:
        raw = [x for x in str(tiers).replace(";", ",").split(",")]
    out = []
    for x in raw:
        s = str(x).strip().lower()
        if s in ("", "all", "*", "全部"):
            return list(TIER_ORDER)
        t = _norm(s)
        if t and t not in out:
            out.append(t)
    return out or list(TIER_ORDER)


def parse_list(tiers):
    """严格解析（fail closed）：返回 {"tiers":[键], "unknown":[原始串], "all":bool, "mixed":bool}。

    ★ 与 `_as_list` 的差别就是「认不出来时报错，而不是退回全部」。
      GM 面板的 `tiers:"hrad"`（打错一个字）如果被当成 all，会一次性写 413 关，
      而调用方以为自己只动了一档 —— 这是最贵的一类缺省值事故（阶段478.2 同源）。

    ★ `mixed`：`"all,hard"` 这种「通配与具体混用」也算调用方意图不明，同样要报错。
      不拦的话它会**静默退化成 all**（写 413 关），而用户以为只动了困难。
    """
    res = {"tiers": [], "unknown": [], "all": False, "mixed": False}
    if tiers is None:
        res["all"] = True
        res["tiers"] = list(TIER_ORDER)
        return res
    raw = list(tiers) if isinstance(tiers, (list, tuple, set)) else \
        [x for x in str(tiers).replace(";", ",").split(",")]
    if not raw or all(str(x).strip() == "" for x in raw):
        res["all"] = True
        res["tiers"] = list(TIER_ORDER)
        return res
    explicit = []
    for x in raw:
        s = str(x).strip().lower()
        if s in ("", "all", "*", "全部"):
            res["all"] = True
            continue
        t = _norm(s)
        if t:
            if t not in explicit:
                explicit.append(t)
        else:
            res["unknown"].append(str(x).strip())
    res["mixed"] = bool(res["all"] and explicit)
    res["tiers"] = list(TIER_ORDER) if res["all"] else explicit
    return res


def order_tiers(tiers):
    """按客户端页签顺序排（normal → hard → expert），便于 UI 稳定。"""
    want = set(_as_list(tiers))
    return [t for t in TIER_ORDER if t in want]


# ---------------------------------------------------------------- 自检
def _selftest():
    fails = []

    def ck(cond, msg, detail=None):
        print("   [%s] %-52s %s"
              % ("OK" if cond else "!!", msg, "" if detail is None else detail))
        if not cond:
            fails.append(msg)

    print("① 三档与配置真值对齐（关卡数 / 章节数）")
    meta = {m["tier"]: m for m in tiers()}
    for t, n, ch in (("normal", 152, 11), ("hard", 135, 10), ("expert", 126, 10)):
        ck(meta[t]["total"] == n, "%s 关数 = %d" % (TIER_NAME[t], n),
           "实测 %d" % meta[t]["total"])
        ck(meta[t]["chapters"] == ch, "%s 章节数 = %d" % (TIER_NAME[t], ch),
           "实测 %d" % meta[t]["chapters"])
    ck(sum(m["total"] for m in meta.values()) == 413, "三档合计 413 关",
       "实测 %d" % sum(m["total"] for m in meta.values()))

    print()
    print("② 档位归属（tier_of）")
    ck(tier_of(1001006) == "normal", "1001006 (N1-6) → 普通")
    ck(tier_of(1101001) == "hard", "1101001 (H1-1) → 困难")
    ck(tier_of(1201001) == "expert", "1201001 (E1-1) → 专家")
    ck(tier_of(4006001) is None, "4006001（装备本）不在三档内", tier_of(4006001))
    ck(tier_of_chapter(1105) == "hard", "章节 1105 → 困难")

    print()
    print("③ 幕序（章内 preStage 拓扑，一关不丢、不重复）")
    for t in TIER_ORDER:
        ids = stage_ids(t)
        ck(len(ids) == len(set(ids)), "%s 无重复" % TIER_NAME[t], "%d 关" % len(ids))
        ck(len(ids) == meta[t]["total"], "%s 关数一致" % TIER_NAME[t])
    n = stage_ids("normal")
    try:
        i7, i8, i9 = n.index(1009007), n.index(1009017), n.index(1009008)
        ck(i7 < i8 < i9, "普通第9章幕序 N9-7 < N9-8 < N9-9", "%d/%d/%d" % (i7, i8, i9))
    except ValueError:
        ck(False, "普通第9章三关缺失")

    print()
    print("④ 入口门槛（配置真值）")
    g_h = gate("hard")
    ck(g_h["stageId"] == 1005001 and g_h["tier"] == "normal",
       "困难入口 = 普通 1005001 (N5-1)", g_h)
    g_e = gate("expert")
    ck(g_e["stageId"] == 1105013 and g_e["tier"] == "hard",
       "专家入口 = 困难 1105013 (H5-13)", g_e)
    ck(gate("normal")["stageId"] == 0, "普通档无跨档前置")

    print()
    print("⑤ cascade：为满足入口要一起解到哪")
    c = cascade_ids("hard", "chain")
    ck(len(c["stageIds"]) > 0 and c["stageIds"][-1] == 1005001,
       "困难 chain 补到 N5-1 为止", "%d 关，末关 %s"
       % (len(c["stageIds"]), c["stageIds"][-1:] or None))
    ct = cascade_ids("hard", "tier")
    ck(len(ct["stageIds"]) == 152, "困难 tier 整档补满 152", "%d" % len(ct["stageIds"]))
    cn = cascade_ids("hard", "none")
    ck(cn["stageIds"] == [], "困难 none 一关不补")
    ce = cascade_ids("expert", "chain")
    ck(ce["stageIds"][-1] == 1105013 and len(ce["stageIds"]) < 135,
       "专家 chain 补到 H5-13 为止", "%d 关" % len(ce["stageIds"]))
    ck(cascade_ids("normal", "chain")["stageIds"] == [], "普通档不需要补前置")

    print()
    print("⑥ plan：三档 / 单档 / 解析各种写法")
    p = plan(None, "none")
    ck(len(p["stageIds"]) == 413, "全部三档 413", "%d" % len(p["stageIds"]))
    ck(len(set(p["stageIds"])) == 413, "  无重复 id")
    p1 = plan(["hard"], "none")
    ck(len(p1["stageIds"]) == 135, "只解困难 = 135", "%d" % len(p1["stageIds"]))
    p2 = plan("expert", "chain")
    ck(len(p2["stageIds"]) == 126 + len(ce["stageIds"]),
       "专家 + 前置链", "%d" % len(p2["stageIds"]))
    p3 = plan("hard,expert", "tier")
    ck(len(p3["stageIds"]) == 152 + 135 + 126,
       "困难+专家(tier 级联) = 413", "%d" % len(p3["stageIds"]))
    for raw, want in (("all", list(TIER_ORDER)), ("困难", ["hard"]),
                      (11, ["hard"]), ("2", ["hard"]), (["expert"], ["expert"])):
        ck(_as_list(raw) == want, "解析 %r → %s" % (raw, want), str(_as_list(raw)))
    ck(order_tiers("expert,normal") == ["normal", "expert"], "档位按页签序排")

    print()
    print("⑥之二 严格解析（打错字要报错，不能退回全部）")
    r = parse_list("hrad")
    ck(r["tiers"] == [] and r["unknown"] == ["hrad"] and not r["all"],
       "hrad → 认不出，不落 all", str(r))
    r2 = parse_list("hard,hrad")
    ck(r2["tiers"] == ["hard"] and r2["unknown"] == ["hrad"],
       "hard,hrad → 只取 hard 并报出 hrad", str(r2))
    ck(parse_list(None)["all"] is True, "None → all")
    ck(parse_list("")["all"] is True, "空串 → all")
    ck(parse_list("all")["all"] is True, "all → all")
    ck(parse_list("12")["tiers"] == ["expert"], "12（ChapterTypeId）→ expert")
    ck(parse_list("all,hard")["mixed"] is True, "all,hard 标为 mixed（不许静默退化成全部）")
    ck(parse_list("hard,expert")["mixed"] is False, "hard,expert 不是 mixed")

    print()
    print("⑦ progress：靠 score_fn 注入，本模块不读存档")
    fake = dict((sid, 3) for sid in stage_ids("normal"))
    st = progress("normal", lambda s: fake.get(int(s), 0))
    ck(st["passed"] == 152 and st["stars"] == 456, "普通全 3 星 → 456",
       "%s/%s" % (st["passed"], st["stars"]))
    ck(st["done"] is True, "  标记 done")
    st2 = progress("hard", lambda s: 3 if tier_of(s) == "normal" else 0)
    ck(st2["passed"] == 0 and st2["firstUnpassed"] == 1101001, "困难空档 → 首关未通",
       "%s/%s" % (st2["passed"], st2["firstUnpassed"]))
    ck(st2["gateSatisfied"] is True, "  入口已满足（普通全通 → N5-1 已过）")
    st3 = progress("hard", lambda s: 3 if int(s) < 1005001 else 0)
    ck(st3["gateSatisfied"] is False, "  普通没打到 N5-1 时入口不满足")
    st4 = progress("expert", lambda s: 3 if tier_of(s) == "hard" else 0)
    ck(st4["gateSatisfied"] is True, "  困难全通 → 专家入口满足")
    st5 = progress("expert", lambda s: 3 if (tier_of(s) == "hard" and int(s) < 1105013) else 0)
    ck(st5["gateSatisfied"] is False, "  困难没到 H5-13 → 专家入口不满足")

    print()
    if fails:
        print("SELFTEST FAIL %d 项：%s" % (len(fails), fails))
        return 1
    print("ALL PASS（stage_tiers）")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(_selftest())
