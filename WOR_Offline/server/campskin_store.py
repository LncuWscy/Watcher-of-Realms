# -*- coding: utf-8 -*-
"""营地皮肤存档层（阶段534）。

=================================================================
【职责边界】
  campskin_cfg.py    = 配置真值（26 行 / 4 组 NPC / 名字 / itemId）
  campskin_store.py  = 状态（拥有哪些、每个 NPC 穿着什么）   ← 本文件
  campskin_handlers.py = 协议（22043/22045/22047 + 推送 20226）
  三层单向依赖：handler → store → cfg。反向禁止。

=================================================================
【存档形状】—— 与 skin_store 同一口径，老档可直接读
  gamedata.doc()["camp_skins"] = {
      "owned":   [skinId, ...],          # 已拥有（只放非默认皮肤）
      "dressed": {"<npcId>": skinId},    # 每个 NPC 当前穿的皮肤
      "inited":  True,                   # 是否做过一次播种
  }

【为什么 owned 不放默认皮肤】
`GameData/PlayerData#main/63 HasCampsiteNpcSkin` 对 `m_Item<=0` 的行
在 UI 侧（`Panel_CampsiteNpcSkin#main/10` instr 0025~0037、
`Form_CampsiteNpcSkin#main/11` instr 0099~0111）直接视为「恒拥有」；
默认皮肤 1/101/201/301 的 m_Item=0，不需要下发给 HasCampsiteNpcSkin。
但 **22044 / 10102 的 vSkinList 仍会把它们一起发出去** —— 因为服务端
下发的是「拥有集合」这个语义，客户端拿到后 `HasCampsiteNpcSkin` 对
默认皮肤本来就等于 true，重复发不会制造新状态，也不会让默认皮变灰。

【为什么 dressed 用 NPC id 而不是皮肤 id】
`GameData/CampsiteData#main/80` 的落地是
    mtPlayerData:SetCampsiteNpcSkin(cfg.m_BelongNpc, iSkinId)
即 `m_CampsiteNpcSkinMap[npcId] = skinId`（main/65）。
一个 NPC 同时只能穿一件；穿上新皮肤要自动脱掉该组旧皮肤。

【自检】 python campskin_store.py
"""
import os
import sys
import threading

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
sys.stdout.reconfigure(encoding="utf-8")

import campskin_cfg  # noqa: E402
import gamedata  # noqa: E402

_lock = threading.RLock()
KEY = "camp_skins"


def _int(v, d=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return d


def _block():
    """存档里的 camp_skins 块（就地可改；调用方必须持锁）。"""
    d = gamedata.doc()
    b = d.get(KEY)
    if not isinstance(b, dict):
        b = {}
        d[KEY] = b
    if not isinstance(b.get("owned"), list):
        b["owned"] = []
    if not isinstance(b.get("dressed"), dict):
        b["dressed"] = {}
    return b


def _norm(seq):
    out, seen = [], set()
    for v in seq or []:
        n = _int(v)
        if n <= 0 or n in seen or not campskin_cfg.is_valid(n):
            continue
        seen.add(n)
        out.append(n)
    return out


def seed(force=False, flush=True):
    """首次建档播种。返回新增条数。

    ★★ [阶段547] 客户需求：默认存档就**拥有全营地皮肤** ★★
       · 拥有：catalog 里 26 行全给（含默认皮，客户端 owned_ids(True) 也会并）；
       · 穿戴：dressed 保持空 —— 开局不自动穿任何营地皮肤；
       幂等靠 inited；force=True 可重灌（老档补发）。
    """
    if gamedata.initial_mode() and not force:
        return 0
    with _lock:
        b = _block()
        if b.get("inited") and not force:
            return 0
        owned = set(_norm(b.get("owned")))
        added = 0
        for row in campskin_cfg.catalog():
            sid = _int(row["skinId"])
            if sid <= 0 or not campskin_cfg.is_valid(sid):
                continue
            if sid not in owned:
                owned.add(sid)
                added += 1
        b["owned"] = sorted(owned)
        b["inited"] = True
        if flush:
            gamedata.flush()
        else:
            import state as _state
            _state.mark_dirty()
        return added


def owned_ids(include_defaults=False):
    """已拥有皮肤 id（升序）。include_defaults=True 时把 4 个默认皮也并进去。"""
    with _lock:
        owned = _norm(_block().get("owned"))
    if include_defaults:
        owned = sorted(set(owned) | set(campskin_cfg.default_map().values()))
    return owned


def owns(skin_id):
    sid = _int(skin_id)
    if sid <= 0 or not campskin_cfg.is_valid(sid):
        return False
    if campskin_cfg.is_default(sid):
        return True                      # 默认皮肤恒拥有（客户端同口径）
    return sid in set(owned_ids())


def dressed_map():
    """{npcId(int): skinId(int)}。"""
    with _lock:
        raw = _block().get("dressed") or {}
        out = {}
        for k, v in raw.items():
            npc, sid = _int(k), _int(v)
            if npc > 0 and sid > 0 and campskin_cfg.is_valid(sid):
                out[npc] = sid
        return out


def dressed_skin(npc_id):
    """某 NPC 当前穿的皮肤；0 = 穿默认。"""
    npc = _int(npc_id)
    return dressed_map().get(npc, 0)


def grant(skin_ids):
    """发放皮肤。返回 (新增列表, 已拥有列表)；非法/默认皮肤直接丢。"""
    want = []
    for v in skin_ids or []:
        sid = _int(v)
        if sid <= 0 or not campskin_cfg.is_valid(sid) or campskin_cfg.is_default(sid):
            continue
        want.append(sid)
    if not want:
        return [], []
    with _lock:
        b = _block()
        owned = set(_norm(b.get("owned")))
        added, already = [], []
        for sid in want:
            if sid in owned:
                already.append(sid)
            else:
                owned.add(sid)
                added.append(sid)
        if added:
            b["owned"] = sorted(owned)
            gamedata.flush()
        return added, already


def grant_all():
    """全部非默认皮肤（18 件）。GM 一键全给用。"""
    targets = [r["skinId"] for r in campskin_cfg.catalog()
               if not r["isDefault"]]
    added, _ = grant(targets)
    return added


def revoke(skin_ids):
    """收回皮肤（GM 排障用）。同时脱掉该皮肤。返回被移除的 id 列表。"""
    want = {_int(v) for v in (skin_ids or []) if campskin_cfg.is_valid(v)}
    if not want:
        return []
    with _lock:
        b = _block()
        owned = set(_norm(b.get("owned")))
        removed = sorted(owned & want)
        if removed:
            b["owned"] = sorted(owned - want)
            dressed = dressed_map()
            for npc, sid in list(dressed.items()):
                if sid in want:
                    dressed.pop(npc, None)
            b["dressed"] = {str(k): v for k, v in dressed.items()}
            gamedata.flush()
        return removed


def dress(skin_id):
    """穿皮肤。返回 (ok, 原因, npcId, 被顶掉的旧皮肤 id)。

    一个 NPC 同时只能穿一件；同组旧皮肤自动脱下。
    穿默认皮肤等价于「脱」——清掉该 npc 的 dressed 项即可。
    """
    sid = _int(skin_id)
    r = campskin_cfg.skin_row(sid)
    if not r:
        return False, "皮肤 %d 不在 CData_CampNpcSkin 里" % sid, 0, 0
    npc = _int(r.get("m_BelongNpc"))
    if npc <= 0:
        return False, "皮肤 %d 没有 m_BelongNpc" % sid, 0, 0
    if not owns(sid):
        return False, "皮肤 %d 未拥有" % sid, npc, 0
    with _lock:
        b = _block()
        dressed = dressed_map()
        old = dressed.get(npc, 0)
        if old == sid and not campskin_cfg.is_default(sid):
            return True, "已经穿着", npc, old
        if campskin_cfg.is_default(sid):
            dressed.pop(npc, None)
        else:
            dressed[npc] = sid
        b["dressed"] = {str(k): v for k, v in dressed.items()}
        gamedata.flush()
        return True, "ok", npc, old


def undress(skin_id):
    """脱皮肤：按 skinId 找到所属 NPC，清掉它的穿着。返回 (ok, 原因, npcId)。"""
    sid = _int(skin_id)
    r = campskin_cfg.skin_row(sid)
    npc = _int((r or {}).get("m_BelongNpc"))
    if npc <= 0:
        return False, "皮肤 %d 无效" % sid, 0
    with _lock:
        b = _block()
        dressed = dressed_map()
        if npc not in dressed:
            return True, "本来就是默认", npc
        old = dressed.pop(npc)
        b["dressed"] = {str(k): v for k, v in dressed.items()}
        gamedata.flush()
        return True, "ok(原 %d)" % old, npc


def status():
    """只读体检：拥有/穿着/默认表/配置摘要。"""
    d = campskin_cfg.default_map()
    dressed = dressed_map()
    effective = dict(d)
    effective.update(dressed)
    return {"save": str(gamedata.doc().get("_path", "")),
            "owned": owned_ids(),
            "ownedWithDefault": owned_ids(True),
            "dressed": dressed,
            "effective": {str(k): v for k, v in sorted(effective.items())},
            "defaults": d,
            "catalog": campskin_cfg.summary()}


if __name__ == "__main__":
    import tempfile

    fails = []

    def ck(name, cond, detail=""):
        print(("PASS  " if cond else "FAIL  ") + name
              + ("" if cond else "  %s" % (detail,)))
        if not cond:
            fails.append(name)

    tmp = os.path.join(tempfile.mkdtemp(prefix="wor_campskin_"), "s.json")
    os.environ["WOR_SAVE_PATH"] = tmp
    import state
    state.SAVE_PATH = tmp
    state.load(tmp)
    gamedata.load()
    campskin_cfg._CACHE.clear()
    seed(force=True)

    print("=== 营地皮肤存档自检（隔离档 %s）===" % tmp)
    # [阶段547] 默认存档拥有全皮肤；验「目录全覆盖」+「开局不自动穿」
    _want = {r["skinId"] for r in campskin_cfg.catalog()}
    ck("★ 默认拥有全营地皮肤", _want <= set(owned_ids()), len(owned_ids()))
    ck("★ 开局不自动穿营地皮肤", not dressed_map(), dressed_map())
    ck("默认皮肤恒拥有", all(owns(s) for s in (1, 101, 201, 301)))
    ck("★ 付费皮肤开局也已拥有", owns(2) and owns(102) and owns(202))
    print()
    print("① 发放")
    a, already = grant([2, 3, 102, 999999])
    print("   added=%s already=%s" % (a, already))
    ck("发放 3 件：全量已拥有故判 already", a == [] and 999999 not in already, (a, already))
    ck("重复发放幂等", grant([2, 3])[0] == [], grant([2, 3]))
    ck("owns 生效", owns(2) and owns(102) and owns(4) and not owns(999999))
    print()
    print("② 穿戴/互斥")
    ok, why, npc, old = dress(2)
    ck("穿 2 成功", ok and npc == 1001010, (ok, why, npc))
    ok2, why2, npc2, old2 = dress(3)
    ck("同组穿 3 顶掉 2", ok2 and old2 == 2, (ok2, why2, old2))
    ck("dressed_map 只有一条召唤石", dressed_map() == {1001010: 3}, dressed_map())
    ok3, _, _, _ = dress(999999)
    ck("非法皮肤不能穿", not ok3, ok3)
    print()
    print("③ 脱/回默认")
    ok4, why4, npc4 = undress(3)
    ck("脱 3 成功", ok4 and npc4 == 1001010, (ok4, why4, npc4))
    ck("脱后回默认 1", not dressed_skin(1001010), dressed_skin(1001010))
    ok5, _, _, _ = dress(1)
    ck("穿默认皮肤 = 脱", ok5 and not dressed_skin(1001010))
    print()
    print("④ 全给 / 收回")
    added = grant_all()
    print("   grant_all 新增 %d 件" % len(added))
    ck("grant_all 在全量已拥有时新增 0", len(added) == 0, len(added))
    dress(102)
    removed = revoke([102])
    ck("收回 102", removed == [102], removed)
    ck("收回后自动脱下", dressed_skin(60141) == 0, dressed_map())
    print()
    print("⑤ 状态")
    st = status()
    ck("状态含默认表与配置摘要", len(st["defaults"]) == 4 and st["catalog"]["rows"] == 26)
    print()
    print("FAIL (%d)" % len(fails) if fails else "ALL PASS")
    raise SystemExit(1 if fails else 0)
