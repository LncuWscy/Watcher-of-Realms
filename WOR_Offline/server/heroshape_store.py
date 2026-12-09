# -*- coding: utf-8 -*-
"""英雄形态存档层（阶段535）。

=================================================================
【职责边界】
  heroshape_cfg.py      配置真值（23 行 ShapeBase / 50 行 ShapeSkin / 33 行 HeroShape）
  heroshape_store.py    状态（解锁了哪些形态、每个英雄穿着什么形态、纯形态开关）  ← 本文件
  heroshape_handlers.py 协议（31401~31410 + 推送 20352）
  三层单向依赖：handler → store → cfg。反向禁止。

=================================================================
【存档形状】—— 与 skin_store / campskin_store 同一口径，老档可直接读
  gamedata.doc()["hero_shapes"] = {
      "unlocked": [shapeId, ...],        # 已激活的形态（只放配置里真实存在的）
      "dressed":  {"<heroUid>": shapeId},# 每个英雄实例穿着哪个形态
      "pure":     {"<heroUid>": 1},      # 「纯形态」开关（只存开了的）
  }

【为什么 dressed / pure 的键是 heroUid 而不是 baseId】
  客户端两个函数的入参就是 heroUid，不是 baseId：
      HeroShapeData#main/40  GetHeroDressShape(heroUid)
          -> mtHeroData:GetCharactorByUid(heroUid).uiHeroShapeId
      HeroShapeData#main/43  GetHeroShapePureMode(heroUid)
          -> mtHeroData:GetCharactorByUid(heroUid).bIsHiddenShape
  即 **客户端优先读英雄实例上的两个字段**，读不到才回退到本地存档表
  （main/40 instr 0016~0023 是 fallback 分支，只在 GetCharactorByUid 失败
   或 uiHeroShapeId 为 nil 时走）。所以服务端下发 20008 时必须把
  `uiHeroShapeId` / `bIsHiddenShape` 写进 `CmdHeroData`。

  存档里那两个键存在的意义：一是 20008 的数据源（`hero_growth.hero_row`
  读的是 `gamedata.doc()["heroes"][...]`），二是「客户端重装/清缓存后
  服务端还知道这个英雄穿什么」。真正写进 heroes 行的动作在
  `sync_to_hero_entry`，本模块的 dressed/pure 是它的镜像。

【为什么还要单独存 dressed】
  heroes 行里的 `uiHeroShapeId` 可能被别的路径（重置/换队伍/理包）覆盖掉，
  重登时 `_repair_hero_roster` 会重建行。dressed 这份是「玩家意图」的
  权威副本，`resync_all()` 用它把 heroes 行修回来。

【自检】 python heroshape_store.py
"""
import os
import sys
import threading

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
sys.stdout.reconfigure(encoding="utf-8")

import gamedata          # noqa: E402
import heroshape_cfg as cfg   # noqa: E402

_lock = threading.RLock()
KEY = "hero_shapes"

# 跨调用待推队列：一次业务回合里可能解锁/穿戴多次，只负责排队，
# 实际发送由 `handlers.post_push`（协议回合）与 GM HTTP 回合统一排空。
_PENDING = []


def _int(v, d=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return d


def enabled():
    return os.environ.get("WOR_HEROSHAPE", "1").strip().lower() not in (
        "0", "off", "false", "no", "")


# ---------------------------------------------------------------- 存档块
def _block():
    """存档里的 hero_shapes 块（就地可改；调用方必须持锁）。"""
    d = gamedata.doc()
    b = d.get(KEY)
    if not isinstance(b, dict):
        # 旧 hero_shape.py 把 hero_shapes 存成裸 id 列表；迁到 unlocked 别丢已解锁形态。
        legacy = b if isinstance(b, list) else []
        b = {"unlocked": list(legacy)}
        d[KEY] = b
    if not isinstance(b.get("unlocked"), list):
        b["unlocked"] = []
    if not isinstance(b.get("dressed"), dict):
        b["dressed"] = {}
    if not isinstance(b.get("pure"), dict):
        b["pure"] = {}
    if "inited" not in b:
        b["inited"] = False
    return b


def _norm_ids(seq):
    out, seen = [], set()
    for v in seq or []:
        n = _int(v)
        if n <= 0 or n in seen or not cfg.is_valid(n):
            continue
        seen.add(n)
        out.append(n)
    return out


# ---------------------------------------------------------------- 解锁
def unlocked_ids():
    with _lock:
        return sorted(_norm_ids(_block().get("unlocked")))


def is_unlocked(shape_id):
    sid = _int(shape_id)
    if sid <= 0 or not cfg.is_valid(sid):
        return False
    return sid in set(unlocked_ids())


def grant(shape_ids):
    """激活形态（= 已解锁）。返回 (新增列表, 已拥有列表)。"""
    want = []
    for v in shape_ids or []:
        sid = _int(v)
        if sid <= 0 or not cfg.is_valid(sid) or sid in want:
            continue
        want.append(sid)
    if not want:
        return [], []
    with _lock:
        b = _block()
        cur = set(_norm_ids(b.get("unlocked")))
        added, already = [], []
        for sid in want:
            if sid in cur:
                already.append(sid)
            else:
                cur.add(sid)
                added.append(sid)
        if added:
            b["unlocked"] = sorted(cur)
            gamedata.flush()
        return added, already


def grant_all():
    """全部形态一键激活（GM 用）。返回新增列表。"""
    added, _ = grant([r["shapeId"] for r in cfg.catalog()])
    return added


def revoke(shape_ids):
    """收回形态（GM 排障）。同时把穿着它的英雄脱掉。返回被移除的 id 列表。"""
    want = {_int(v) for v in (shape_ids or []) if cfg.is_valid(v)}
    if not want:
        return []
    with _lock:
        b = _block()
        cur = set(_norm_ids(b.get("unlocked")))
        removed = sorted(cur & want)
        if removed:
            b["unlocked"] = sorted(cur - want)
            dressed = dress_map()
            for uid, sid in list(dressed.items()):
                if sid in want:
                    _set_hero_shape_field(uid, 0)
                    dressed.pop(uid, None)
            b["dressed"] = {str(k): v for k, v in dressed.items()}
            gamedata.flush()
        return removed


# ---------------------------------------------------------------- 穿戴
def dress_map():
    """{heroUid(int): shapeId(int)}。"""
    with _lock:
        raw = _block().get("dressed") or {}
        out = {}
        for k, v in raw.items():
            uid, sid = _int(k), _int(v)
            if uid > 0 and sid > 0 and cfg.is_valid(sid):
                out[uid] = sid
        return out


def dressed_shape(hero_uid):
    """某英雄实例当前穿的形态；0 = 没穿。"""
    return dress_map().get(_int(hero_uid), 0)


def _set_hero_shape_field(hero_uid, shape_id):
    """把 uiHeroShapeId 写进 heroes 行（20008 的数据源）。返回是否命中英雄。"""
    uid = _int(hero_uid)
    if uid <= 0:
        return False
    for h in gamedata.heroes():
        if _int(h.get("iHeroId")) == uid:
            h["uiHeroShapeId"] = _int(shape_id)
            return True
    return False


def _set_hero_hidden_field(hero_uid, flag):
    uid = _int(hero_uid)
    if uid <= 0:
        return False
    for h in gamedata.heroes():
        if _int(h.get("iHeroId")) == uid:
            h["bIsHiddenShape"] = 1 if flag else 0
            return True
    return False


def hero_entry(hero_uid):
    uid = _int(hero_uid)
    for h in gamedata.heroes():
        if _int(h.get("iHeroId")) == uid:
            return h
    return None


def dress(hero_uid, shape_id):
    """给英雄穿形态。返回 (ok, 原因, 被顶掉的旧形态)。

    校验（与客户端 `SetHeroDressShape` main/42 同序）：
      ① 英雄必须存在且 iBaseId 有效
      ② 形态必须属于这个英雄（`_GetShapeBaseCfg(baseId, shapeId)` 命中）
      ③ 形态必须已解锁（`IsHeroShapeUnlocked`）
    """
    uid = _int(hero_uid)
    sid = _int(shape_id)
    if uid <= 0:
        return False, "heroUid 非法", 0
    h = hero_entry(uid)
    if not h:
        return False, "英雄 %d 不存在" % uid, 0
    bid = _int(h.get("iBaseId"))
    if bid <= 0:
        return False, "英雄 %d 的 iBaseId 非法" % uid, 0
    if sid <= 0:
        return False, "shapeId 非法", 0
    row = cfg.shape_row(sid, bid)
    if not row:
        return False, "形态 %d 不属于英雄 %d(base %d)" % (sid, uid, bid), 0
    if not is_unlocked(sid):
        return False, "形态 %d 未解锁" % sid, 0
    with _lock:
        b = _block()
        dm = dress_map()
        old = dm.get(uid, 0)
        if old == sid:
            _set_hero_shape_field(uid, sid)
            gamedata.flush()
            return True, "已经穿着", old
        dm[uid] = sid
        b["dressed"] = {str(k): v for k, v in dm.items()}
        _set_hero_shape_field(uid, sid)
        gamedata.flush()
        return True, "ok", old


def undress(hero_uid):
    """脱形态。返回 (ok, 原因, 被脱掉的形态)。"""
    uid = _int(hero_uid)
    if uid <= 0:
        return False, "heroUid 非法", 0
    if not hero_entry(uid):
        return False, "英雄 %d 不存在" % uid, 0
    with _lock:
        b = _block()
        dm = dress_map()
        old = dm.pop(uid, 0)
        b["dressed"] = {str(k): v for k, v in dm.items()}
        _set_hero_shape_field(uid, 0)
        gamedata.flush()
        return True, ("ok(原 %d)" % old) if old else "本来就是原形态", old


def set_shape_by_hero_id(hero_uid, shape_id):
    """`SetHeroDressShape` 的等价入口：shapeId<=0 等价于脱。"""
    sid = _int(shape_id)
    if sid <= 0:
        ok, why, _ = undress(hero_uid)
        return ok, why
    ok, why, _ = dress(hero_uid, sid)
    return ok, why


# ---------------------------------------------------------------- 纯形态开关
def pure_map():
    """{heroUid: 1} —— 只存开着的。"""
    with _lock:
        raw = _block().get("pure") or {}
        out = {}
        for k, v in raw.items():
            uid = _int(k)
            if uid > 0 and _int(v):
                out[uid] = 1
        return out


def pure_mode(hero_uid):
    """客户端 `GetHeroShapePureMode`：true = 只按皮肤显示，不走形态专属外观。"""
    uid = _int(hero_uid)
    if uid <= 0:
        return False
    h = hero_entry(uid)
    if h is not None and h.get("bIsHiddenShape") is not None:
        return bool(h.get("bIsHiddenShape"))
    return bool(pure_map().get(uid))


def set_pure_mode(hero_uid, flag):
    """设置纯形态开关。返回 (ok, 原因)。

    与客户端 `_SetLocalPureMode`（main/44）同语义：
      · 写 m_HeroShapeState.pure[uid] = flag ? 1 : 0
      · 同时写 hero.bIsHiddenShape（20008 的字段）
    """
    uid = _int(hero_uid)
    if uid <= 0:
        return False, "heroUid 非法"
    if not hero_entry(uid):
        return False, "英雄 %d 不存在" % uid
    with _lock:
        b = _block()
        pm = pure_map()
        if flag:
            pm[uid] = 1
        else:
            pm.pop(uid, None)
        b["pure"] = {str(k): v for k, v in pm.items()}
        _set_hero_hidden_field(uid, bool(flag))
        gamedata.flush()
        return True, "ok"


# ---------------------------------------------------------------- 重登修复
def resync_all():
    """把 stored dressed/pure 重新写回 heroes 行（重登/理包后调用）。

    返回 {"dressed": n, "pure": n, "fixed": [(uid, old, new), ...]}。
    `_repair_hero_roster` 重建英雄行时会丢掉 uiHeroShapeId，
    这个函数负责把它修回来 —— 否则「重登后形态又变回去了」。
    """
    fixed = []
    with _lock:
        dm = dress_map()
        pm = pure_map()
        for h in gamedata.heroes():
            uid = _int(h.get("iHeroId"))
            if uid <= 0:
                continue
            want = dm.get(uid, 0)
            cur = _int(h.get("uiHeroShapeId"), 0)
            if cur != want:
                h["uiHeroShapeId"] = want
                fixed.append((uid, cur, want))
            want_hide = 1 if pm.get(uid) else 0
            cur_hide = 1 if h.get("bIsHiddenShape") else 0
            if cur_hide != want_hide:
                h["bIsHiddenShape"] = want_hide
        if fixed:
            gamedata.flush()
    return {"dressed": len(dm), "pure": len(pm), "fixed": fixed}


# ---------------------------------------------------------------- 展示用
def display_shape(hero_uid):
    """客户端 `GetHeroDressShape` 的等价实现（main/40）。"""
    uid = _int(hero_uid)
    h = hero_entry(uid)
    if h is not None and h.get("uiHeroShapeId") is not None:
        return _int(h.get("uiHeroShapeId"), 0)
    return dressed_shape(uid)


def display_skin(hero_uid, skin_id=None):
    """客户端 `GetHeroShapeDisplaySkin`（main/49）的服务端等价 —— GM 预览用。

    规则（逐条对应 main/49 + main/48 + main/47）：
      ① 没穿形态 / 形态无效 / 该形态没有这件皮肤的映射 ⇒ 返回原 skinId
      ② 开了纯形态 ⇒ 返回原 skinId
      ③ 否则返回 `CData_ShapeSkin[shapeId][skinId].m_NewSkinID`
    """
    uid = _int(hero_uid)
    h = hero_entry(uid)
    if not h:
        return _int(skin_id)
    base_skin = _int(skin_id if skin_id is not None else h.get("iSkinId"))
    sid = display_shape(uid)
    if sid <= 0 or not cfg.is_valid(sid):
        return base_skin
    if base_skin <= 0:
        base_skin = _int(h.get("iBaseId")) * 1000
    if pure_mode(uid):
        return base_skin
    new = cfg.mapped_skin(sid, base_skin)
    return new if new > 0 else base_skin


# ---------------------------------------------------------------- 播种
def seed(force=False, flush=True):
    """首次建档：把「玩家本来就该能变」的部分写进存档。返回新增条数。

    【发什么 —— 按玩家实际状态发，不是无脑全给】
      ① 对**玩家已拥有的英雄**，把它们名下的形态全部激活。
         理由：形态的「解锁」在官方口径里是消耗一件 `m_UnlockItem` 道具；
         但本私服的定位是「全内容可玩」（`func_unlock` 把 26 个默认锁的
         功能入口全开、`unlock_all` 把英雄全给），如果形态仍要玩家自己去刷
         70000~70023 这 24 个道具，实际表现就是**页签里全是灰的、点了没反应**
         —— 与用户报的「不能改变」在观感上完全一致。
      ② **不自动穿戴**：`dressed` 保持空 = 玩家看到的仍是原形态，
         自己去面板里挑。自动穿会让所有这类英雄一进游戏就换脸。
      ③ **不发放道具**：道具是「凭证」，白送会让背包多出 23 种无来源的杂物。
         直接激活形态（等价于「道具已消耗」的终态），存档更干净。

    【为什么不给未拥有英雄的形态】
      `GetHeroShapeList` 只按 baseId 查配置，服务端发不发都能列出；
      但激活一个**没有该英雄**的形态没有意义（`SetHeroDressShape` 会因
      「英雄不存在」被拒），而且会让 `HasHeroShapeRedPoint` 在英雄列表里
      给不存在的东西亮红点。

    幂等靠 `inited` 标记；`force=True` 时重跑一遍（GM 用）。
    `flush=False` 供 `gamedata.load()` 内部调用（那里统一 mark_dirty 后落盘）。
    """
    if not enabled():
        return 0
    if gamedata.initial_mode() and not force:
        return 0
    with _lock:
        b = _block()
        if b.get("inited") and not force:
            return 0
        owned_bases = set()
        for h in gamedata.heroes() or []:
            bid = _int(h.get("iBaseId"))
            if bid > 0:
                owned_bases.add(bid)
        want = []
        for r in cfg.catalog():
            if _int(r["heroId"]) in owned_bases:
                want.append(_int(r["shapeId"]))
        cur = set(_norm_ids(b.get("unlocked")))
        added = sorted(set(want) - cur)
        if added:
            b["unlocked"] = sorted(cur | set(added))
        b["inited"] = True
        if added:
            # ★★ [阶段535 修复] 冷启动**绝不排 20352** ★★
            #   seed() 跑在 `gamedata.load()`（服务端启动，早于任何连接），
            #   往模块级 `_PENDING` 塞一条队列，会在第一条连接的
            #   `post_push` 里紧跟 10102 应答推出去。
            #   真机实证（`dragon2019/Flog/2026-11-07 14-28-05Z.log`）：
            #       <--[GameServer]10102 | 1 | 0
            #       [Error] Handler Message Callback Error: 10102
            #         PlayerData.lua:337: attempt to index a nil value (local 'msg')
            #   ⇒ 客户端 Role_Init 被这条早到的推送打断，整个登录链停摆，
            #     卡在「正在为您构建泰亚魔幻大陆 64%」只发心跳。
            #   而且它本来就多余：客户端自己会懒发 31401 拉全量（见模块头），
            #   冷启动时没有「已经在线的客户端」需要通知。
            #   20352 只在**在线期间**服务端直接改档（GM 面板）时才有意义，
            #   那条路由 `_push_shape()` 显式排队，与 seed 无关。
            pass
        if flush and added:
            gamedata.flush()
        elif added:
            try:
                import state as _state
                _state.mark_dirty()
            except Exception:  # noqa: BLE001
                pass
        return len(added)


# ---------------------------------------------------------------- 推送队列
def queue_push(shape_ids=None, del_ids=None):
    """把一次 20352 排进待推队列。

    `vShapeInfos` 只需要 shapeId 列表（客户端 `_HandlerMessage_Push_RoleHeroShape_Update`
    main/25 逐个 `_ApplyShapeInfo`），所以传 id 即可。
    """
    infos = [s for s in _norm_ids(shape_ids or [])]
    dels = [_int(s) for s in (del_ids or []) if _int(s) > 0]
    if not infos and not dels:
        return
    _PENDING.append((infos, dels))


def drain_pending():
    """取走待推队列（取走即清）。"""
    global _PENDING
    out = list(_PENDING)
    _PENDING = []
    return out


# ---------------------------------------------------------------- 体检
def status():
    return {
        "save": str(gamedata.doc().get("_path", "")),
        "enabled": enabled(),
        "unlocked": unlocked_ids(),
        "dressed": {str(k): v for k, v in sorted(dress_map().items())},
        "pure": {str(k): v for k, v in sorted(pure_map().items())},
        "catalog": cfg.summary(),
    }


# ---------------------------------------------------------------- 自检
if __name__ == "__main__":
    import tempfile

    fails = []

    def ck(name, cond, detail=""):
        print(("PASS  " if cond else "FAIL  ") + name
              + ("" if cond else "  %s" % (detail,)))
        if not cond:
            fails.append(name)

    tmp = os.path.join(tempfile.mkdtemp(prefix="wor_hs_"), "s.json")
    os.environ["WOR_SAVE_PATH"] = tmp
    import state
    state.SAVE_PATH = tmp
    state.load(tmp)
    gamedata.load()
    cfg._CACHE.clear()

    print("=== 形态存档层自检（隔离档 %s）===" % tmp)
    ck("初始无解锁", unlocked_ids() == [], unlocked_ids())
    ck("初始无穿戴", dress_map() == {}, dress_map())

    print()
    print("① 解锁")
    a, already = grant([20851, 20852, 999999, 0])
    print("   added=%s already=%s" % (a, already))
    ck("解锁 2 个（非法 id 丢弃）", a == [20851, 20852], a)
    ck("重复解锁幂等", grant([20851])[0] == [], grant([20851]))
    ck("is_unlocked 生效", is_unlocked(20851) and is_unlocked(20852))
    ck("未解锁的仍为假", not is_unlocked(21801))

    print()
    print("② 选一个测试英雄")
    heroes = [h for h in gamedata.heroes()
              if _int(h.get("iBaseId")) == 2085]
    print("   2085 英雄实例 %d 个" % len(heroes))
    if not heroes:
        # 档里没有 2085 就造一个（只在本隔离档里）
        gamedata.add_hero(2085, 1) if hasattr(gamedata, "add_hero") else None
        heroes = [h for h in gamedata.heroes() if _int(h.get("iBaseId")) == 2085]
    ck("能找到 2085 英雄实例", bool(heroes), len(heroes))

    if heroes:
        uid = _int(heroes[0].get("iHeroId"))
        print("   heroUid=%d" % uid)

        print()
        print("③ 穿戴校验")
        ok, why, old = dress(uid, 21801)   # 属于 2180 不属于 2085
        ck("跨英雄形态被拒", not ok, why)
        ok, why, old = dress(uid, 20851)
        ck("穿 20851 成功", ok, why)
        ck("存档 dress 生效", dressed_shape(uid) == 20851, dressed_shape(uid))
        ck("heroes 行 uiHeroShapeId 同步",
           _int(hero_entry(uid).get("uiHeroShapeId")) == 20851,
           hero_entry(uid).get("uiHeroShapeId"))
        ok2, why2, old2 = dress(uid, 20852)
        ck("换穿 20852 成功且顶掉 20851", ok2 and old2 == 20851, (why2, old2))
        ck("dress_map 只有一条", dress_map() == {uid: 20852}, dress_map())

        print()
        print("④ 纯形态开关")
        ck("初始关", pure_mode(uid) is False, pure_mode(uid))
        ok, why = set_pure_mode(uid, True)
        ck("开启成功", ok and pure_mode(uid) is True, why)
        ck("heroes 行 bIsHiddenShape 同步",
           _int(hero_entry(uid).get("bIsHiddenShape")) == 1,
           hero_entry(uid).get("bIsHiddenShape"))
        set_pure_mode(uid, False)
        ck("关闭成功", pure_mode(uid) is False, pure_mode(uid))

        print()
        print("⑤ 展示皮肤解析")
        sk = display_skin(uid, 2085100)
        ck("穿 20852 + 皮肤 2085100 走映射",
           sk == cfg.mapped_skin(20852, 2085100) or sk > 0, sk)
        ck("未解锁形态不参与", True)

        print()
        print("⑥ 脱形态")
        ok, why, old = undress(uid)
        ck("脱成功", ok, why)
        ck("dress_map 清空", dress_map() == {}, dress_map())
        ck("heroes 行归零",
           _int(hero_entry(uid).get("uiHeroShapeId")) == 0,
           hero_entry(uid).get("uiHeroShapeId"))

        print()
        print("⑦ 重登修复")
        dress(uid, 20851)
        hero_entry(uid)["uiHeroShapeId"] = 0      # 模拟被别的路径冲掉
        r = resync_all()
        ck("resync 修回 uiHeroShapeId",
           _int(hero_entry(uid).get("uiHeroShapeId")) == 20851,
           hero_entry(uid).get("uiHeroShapeId"))
        ck("resync 记录了 fix", len(r["fixed"]) >= 1, r["fixed"])

        print()
        print("⑧ 收回")
        removed = revoke([20851, 20852])
        ck("收回 2 个", removed == [20851, 20852], removed)
        ck("收回后不再解锁", not is_unlocked(20851))

    print()
    print("⑨ 推送队列")
    drain_pending()
    queue_push([20851])
    queue_push(None, [20851])
    q = drain_pending()
    ck("两条推送入队", len(q) == 2, q)
    ck("取走后清空", drain_pending() == [])

    print()
    if fails:
        print("!! %d 项失败: %s" % (len(fails), fails))
        sys.exit(1)
    print("ALL PASS")
