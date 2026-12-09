# -*- coding: utf-8 -*-
"""章节关卡进度别名层（阶段477）—— 剧情关 ↔ 主线关。

【这一层解决什么】
  客户端 `CData_Stage` 里有两组字段（dump.cs `CData_Stage_Element`，偏移 0x28/0x30）：
      m_StoryStageId          int[]  主线关挂了哪些「剧情变体」
      m_StoryAffiliateStageId int    剧情变体属于哪个主线关
  实测全表 2353 行只有 5 条非零（阶段477 全表扫，见 stage477.json）：
      1001061 N1-6 ch=9999 type=16  affiliate=1001006  pre=[1001005]
      1001062 N1-6 ch=9999 type=16  affiliate=1001006  pre=[1001061]
      1001091 N1-9 ch=9999 type=16  affiliate=1001009  pre=[1001008]
      1001092 N1-9 ch=9999 type=16  affiliate=1001009  pre=[1001008]
      1001006 N1-6 ch=1001 type=5   story=[1001061]

【为什么必须做】
  用户在战役界面点 N1-6，客户端发的 10603 是 **iStageId=1001061**（剧情关），
  不是 1001006。旧版服务端照单全收，把星级记在 1001061 上；
  而客户端判「N1-7 是否解锁」用的是 1001006 的 `IsStagePass` ——
  于是永远卡在 N1-6，表现为「只能打到 N1-6，后面的关卡全锁」。
  实机存档铁证：stages = {1001001..1001005: 3, **1001061: 3**}，1001006 缺失。
  N1-9 同理会卡（1001091/1001092 → 1001009）。

【判据（可复跑）】
  stage477.json 里 main 152 关、story_affiliate 4 条、story_of_main 1 条；
  本模块把它们整理成读取组，但写入必须有方向：
    · 剧情关完成 -> 写剧情关自身 + 所属主线；
    · 主线关完成 -> 只写主线自身；
    · 同一主线下的两段剧情互不伪造完成状态。

自检：python stage_alias.py
"""
import io
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.environ.get("WOR_STAGE477",
                      os.path.join(_HERE, "stage477.json"))

_doc = None
_group = {}       # stageId -> tuple(同组的全部 id，含自己)
_affil = {}       # 剧情关 -> 主线关
_story = {}       # 主线关 -> [剧情关]


def _fallback():
    """表读不到时的硬编码兜底（值来自阶段477 全表扫，不是猜的）。

    私服不能因为表缺失就把 N1-6 卡死，所以留这一份最小事实。
    """
    return {
        "main": {},
        "story_affiliate": {
            "1001061": {"m_StoryAffiliateStageId": 1001006},
            "1001062": {"m_StoryAffiliateStageId": 1001006},
            "1001091": {"m_StoryAffiliateStageId": 1001009},
            "1001092": {"m_StoryAffiliateStageId": 1001009},
        },
        "story_of_main": {
            "1001006": {"m_StoryStageId": [1001061]},
        },
    }


def load(path=None):
    """装载并构建进度组。幂等。"""
    global _doc, _group, _affil, _story
    p = path or PATH
    try:
        d = json.load(io.open(p, encoding="utf-8"))
        if not isinstance(d, dict) or "story_affiliate" not in d:
            raise ValueError("结构不符")
    except Exception as e:  # noqa: BLE001
        print("[stage_alias] %s 读取失败（%r），用硬编码兜底" % (p, e),
              file=sys.stderr)
        d = _fallback()
    _doc = d

    _affil = {}
    for sid, v in (d.get("story_affiliate") or {}).items():
        try:
            aff = int(v.get("m_StoryAffiliateStageId") or 0)
        except (TypeError, ValueError):
            aff = 0
        if aff:
            _affil[int(sid)] = aff

    _story = {}
    for sid, v in (d.get("story_of_main") or {}).items():
        lst = v.get("m_StoryStageId") or []
        ids = []
        for x in lst:
            try:
                ids.append(int(x))
            except (TypeError, ValueError):
                pass
        if ids:
            _story[int(sid)] = ids

    # 进度组：{主线: [主线] + 它的剧情关}
    _group = {}
    for sid in set(list(_affil.values()) + list(_story.keys())):
        grp = {int(sid)}
        grp.update(_story.get(int(sid)) or [])
        for s2, a2 in _affil.items():
            if a2 == int(sid):
                grp.add(int(s2))
        g = tuple(sorted(grp))
        for m in g:
            _group[m] = g
    return d


def _ensure():
    if _doc is None:
        load()


def group(stage_id):
    """返回该关所属的完整别名组；用于主线兼容读取和进度去重。"""
    _ensure()
    try:
        sid = int(stage_id)
    except (TypeError, ValueError):
        return ()
    return _group.get(sid, (sid,))


def read_candidates(stage_id):
    """返回读取星级时允许参考的关卡 id。

    主线关可参考所属剧情关，兼容早期只写了剧情 id 的旧档；剧情关必须只读
    自身，否则主线已通会被误判成剧情已通，客户端将跳过官方剧情和结算引导。
    """
    _ensure()
    try:
        sid = int(stage_id)
    except (TypeError, ValueError):
        return ()
    if sid in _affil:
        return (sid,)
    return _group.get(sid, (sid,))


def write_targets(stage_id):
    """返回真实通关后应写入的 id，保持剧情 -> 主线的单向同步。"""
    _ensure()
    try:
        sid = int(stage_id)
    except (TypeError, ValueError):
        return ()
    aff = int(_affil.get(sid, 0))
    return (sid, aff) if aff else (sid,)


def affiliate_of(stage_id):
    """剧情关 → 主线关；不是剧情关返回 0。"""
    _ensure()
    try:
        return int(_affil.get(int(stage_id), 0))
    except (TypeError, ValueError):
        return 0


def story_stages_of(main_id):
    """主线关 → 它的剧情关列表（可能为空）。"""
    _ensure()
    try:
        return list(_story.get(int(main_id)) or [])
    except (TypeError, ValueError):
        return []


def alias_ids():
    """所有参与别名的关卡 id（剧情关 + 有剧情变体的主线关）。"""
    _ensure()
    return sorted(_group)


def resolve_progress_id(stage_id):
    """把客户端可能发来的任意 id 归一成「主线关 id」。

    剧情关 -> 它的 affiliate；其它原样返回。用于奖励/经验/解锁判定取配置。
    """
    a = affiliate_of(stage_id)
    return a or int(stage_id)


def _pre_of(stage_id):
    _ensure()
    m = (_doc or {}).get("main") or {}
    d = m.get(str(int(stage_id))) or {}
    return [int(x) for x in (d.get("m_PreStageId") or [])]


def ordered_stage_ids(fallback=None):
    """按客户端真实的 preStage 链排出关卡顺序。

    【为什么要这一步】
      `cfg469.stage_ids()` 是按 id 升序的，而第 9 章的幕序与 id 序**不一致**：
          1009007 (N9-7) -> 1009017 (N9-8) -> 1009008 (N9-9) -> ...
      也就是说 1009017 的 id 比 1009008 大，但排在它前面。
      （证据：stage477.json 里 1009017.pre=[1009007]、1009008.pre=[1009017]；
        客户端自己也是用 `SortStagesByPreStageId` 排的，见 lua_dec.bin @2496714。）

      按 id 序排会让「第 9 章后半段」的推进顺序错位；虽然客户端会自己排，
      但服务端凡是按顺序做判定/展示的地方都该跟客户端一致。

    实现在每章内部做拓扑排序（父在前），断链的关卡追加到章尾（不丢关）。
    表读不到时返回 fallback（通常是 cfg469.stage_ids() 的结果）。
    """
    _ensure()
    m = (_doc or {}).get("main") or {}
    if not m:
        return list(fallback or [])

    by_ch = {}
    for k, v in m.items():
        try:
            sid = int(k)
        except (TypeError, ValueError):
            continue
        by_ch.setdefault(int(v.get("m_ChapterId") or 0), []).append(sid)

    out = []
    for ch in sorted(by_ch):
        ids = by_ch[ch]
        ins = set(ids)
        placed, done = [], set()
        # 反复扫：把「preStage 全已就位（或为空）」的关依次放进去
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
        # 断链/成环的残余：按 id 追加到章尾，保证一关都不丢
        rest = [s for s in sorted(ids) if s not in done]
        if rest:
            print("[stage_alias] ch=%s 有 %d 关 preStage 成环或断链，按 id 追加: %s"
                  % (ch, len(rest), rest), file=sys.stderr)
            placed.extend(rest)
        out.extend(placed)

    # 兜底表里没有的关卡（例如换了配置表版本）追加到最后，绝不少关
    fb = list(fallback or [])
    missing = [s for s in fb if int(s) not in {int(x) for x in out}]
    if missing:
        print("[stage_alias] %d 关不在 stage477.json 里，追加到末尾: %s"
              % (len(missing), missing[:8]), file=sys.stderr)
        out.extend(missing)
    return out


# ---------------------------------------------------------------- 自检
def _selftest():
    import tempfile
    fails = []

    print("① 装载 stage477.json")
    d = load()
    ok_file = os.path.exists(PATH)
    print("   文件 %s 存在=%s" % (PATH, ok_file))
    if ok_file:
        mains = d.get("main") or {}
        print("   主线 %d 关 / 剧情关 %d 条 / story_of_main %d 条"
              % (len(mains), len(d.get("story_affiliate") or {}),
                 len(d.get("story_of_main") or {})))
        if len(mains) != 152:
            fails.append("主线关卡数 %d != 152" % len(mains))
        if len(d.get("story_affiliate") or {}) != 4:
            fails.append("剧情关数 != 4")

    print()
    print("② 官方映射（真值，来自客户端全表扫）")
    want = {1001061: 1001006, 1001062: 1001006,
            1001091: 1001009, 1001092: 1001009}
    for sid, aff in sorted(want.items()):
        got = affiliate_of(sid)
        ok = got == aff
        print("   [%s] %-9s affiliate=%-9s（期望 %s）"
              % ("OK" if ok else "!!", sid, got, aff))
        if not ok:
            fails.append("%s affiliate=%s != %s" % (sid, got, aff))

    print()
    print("③ 读取组与单向写入目标")
    g = group(1001006)
    print("   group(1001006) = %s" % (g,))
    if 1001061 not in g or 1001062 not in g:
        fails.append("N1-6 的进度组缺剧情关")
    g2 = group(1001061)
    print("   group(1001061) = %s" % (g2,))
    if g2 != g:
        fails.append("1001061 与 1001006 不同组")
    r_main = read_candidates(1001006)
    r_story = read_candidates(1001061)
    w_main = write_targets(1001006)
    w_story1 = write_targets(1001061)
    w_story2 = write_targets(1001062)
    print("   read main=%s story=%s" % (r_main, r_story))
    print("   write main=%s story1=%s story2=%s"
          % (w_main, w_story1, w_story2))
    if r_story != (1001061,):
        fails.append("剧情关读取被主线/相邻剧情污染")
    if w_main != (1001006,):
        fails.append("主线写入错误地反向同步剧情关")
    if w_story1 != (1001061, 1001006):
        fails.append("1001061 未单向同步所属主线")
    if 1001062 in w_story1 or 1001061 in w_story2:
        fails.append("同一主线下的剧情段被横向同步")
    g3 = group(1001007)
    print("   group(1001007) = %s（普通关，应只有自己）" % (g3,))
    if g3 != (1001007,):
        fails.append("普通关被误并入别名组")
    g4 = group(1001009)
    print("   group(1001009) = %s" % (g4,))
    if 1001091 not in g4:
        fails.append("N1-9 的进度组缺 1001091")

    print()
    print("④ resolve_progress_id（奖励/经验取哪一关的配置）")
    for sid, want_id in ((1001061, 1001006), (1001006, 1001006),
                         (1001007, 1001007), (1001092, 1001009)):
        got = resolve_progress_id(sid)
        ok = got == want_id
        print("   [%s] %-9s -> %s（期望 %s）"
              % ("OK" if ok else "!!", sid, got, want_id))
        if not ok:
            fails.append("resolve_progress_id(%s)=%s" % (sid, got))

    print()
    print("⑤ 兜底路径（表读不到也能正确分组）")
    tmp = os.path.join(tempfile.mkdtemp(prefix="wor_alias_"), "nope.json")
    try:
        load(tmp)                      # 不存在 -> 走硬编码兜底
        g5 = group(1001061)
        print("   无表时 group(1001061) = %s" % (g5,))
        if 1001006 not in g5:
            fails.append("兜底路径分组错误")
        if resolve_progress_id(1001061) != 1001006:
            fails.append("兜底路径 affiliate 错误")
    finally:
        load(PATH)                     # 还原真实表

    print()
    print("⑥ 真实幕序（第 9 章的 id 序 ≠ 幕序）")
    ordr = ordered_stage_ids()
    print("   总关卡数 = %d" % len(ordr))
    if len(ordr) != 152:
        fails.append("ordered_stage_ids 返回 %d 关（期望 152）" % len(ordr))
    if len(set(ordr)) != len(ordr):
        fails.append("ordered_stage_ids 有重复")
    try:
        i7 = ordr.index(1009007)
        i8 = ordr.index(1009017)
        i9 = ordr.index(1009008)
        print("   第9章顺序: N9-7(%d) < N9-8(%d) < N9-9(%d)  %s"
              % (i7, i8, i9, "OK" if i7 < i8 < i9 else "!!"))
        if not (i7 < i8 < i9):
            fails.append("第9章幕序不对")
    except ValueError:
        fails.append("第9章关卡缺失")
    # 每章首关必须是上一章末关的后继
    print("   ch1001 前 3 关: %s" % ordr[:3])
    if ordr[:3] != [1001001, 1001002, 1001003]:
        fails.append("第1章顺序不对")

    print()
    print("⑦ 全链 preStage 单调性（ordered 序下每关的 pre 必须已出现过）")
    pre_map = {}
    for k, v in ((_doc or {}).get("main") or {}).items():
        pre_map[int(k)] = [int(x) for x in (v.get("m_PreStageId") or [])]
    seen, bad = set(), []
    for sid in ordr:
        for p in pre_map.get(sid, []):
            if p not in seen:
                bad.append((sid, p))
        seen.add(sid)
    print("   前置未出现的关卡: %d %s" % (len(bad), bad[:6]))
    if bad:
        fails.append("幕序下前置未出现 %d 处" % len(bad))

    print()
    if fails:
        print("自检失败 %d 项：%s" % (len(fails), fails))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(_selftest())
