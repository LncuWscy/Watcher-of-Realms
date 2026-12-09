# -*- coding: utf-8 -*-
"""任务事件打点层（阶段479b）—— 把服务器各处的业务事件翻译成 questengine.track()。

=================================================================
【这一层在任务系统里的位置】
=================================================================
    questcfg.py     配置层：3325 条任务 / 630 条条件定义 → 结构化（谁在做、要多少）
    questengine.py  引擎层：状态条件直接读存档；**计数条件**靠 track() 打进周期桶
    quest_taps.py   【本层】打点层：业务事件 → track() / manual()
                    handler 层（handlers/quest_handlers）只负责把「刚才发生了什么」交出来

本层不判断任务、不发奖、不改存档 —— 只做「记账」这一件事。

=================================================================
【三条铁律】
=================================================================
① **打点绝不能影响主流程**。`emit / tap / on_login` 内部全员 try/except，
   异常只 print 一行 `[quest_taps] ...`。任务统计是附属功能，不能因为它
   挂了把游戏服带崩（本项目已经因为「附属逻辑抛异常」崩过好几次）。

② **同一笔事件只有一个责任层**（见下面的 _OWNER 表）。最容易踩的坑是：
   handler 发了 5000 金币 + gamedata.add_currency(coin=5000) 又记一次 ——
   所以货币/物品一律**只在 gamedata 那一层打点**，handler 侧绝不再打同一笔。

③ **每个数字都要能追到字段**。每个 track 调用旁边都写了「这个数字是哪来的」，
   估算的地方明确标了「⚠ 估算」。

    ┌─────────────── 责任层分工表 ───────────────┬──────────────────────────────┐
    │ 事件（key）                                │ 唯一责任层 / 触发函数        │
    ├────────────────────────────────────────────┼──────────────────────────────┤
    │ coin_gain / coin_spend / diamond_spend /   │ gamedata.add_currency /      │
    │ energy_spend（真扣）                       │ spend_currency（货币唯一出口）│
    │ item_get / item_get_chapter                │ gamedata.add_item（含邮件附件、│
    │                                            │ 任务奖、首通奖、抽卡累计奖）  │
    │ exp_gain / hero_levelup                    │ gamedata.add_hero_exp         │
    │ equip_get_dungeon                          │ gamedata.add_equip            │
    │ stage_clear / _id / _chaptertype /         │ handlers.tap(10605)（只在该关  │
    │ _dungeon / stage_star / stage_star_all /   │ 胜利时；gamedata.set_stage_score│
    │ stage_star_chaptertype / kill              │ 只写上下文，**不计数**）       │
    │ energy_spend（代理）                       │ handlers.tap(10603) 进战斗    │
    │ lottery / hero_get_id / hero_get_quality   │ handlers.tap(10701 等抽卡)     │
    │ equip_auto_equip                           │ handlers.tap(21325 带 bShortcut)│
    │ signin_days                                │ 真实 51551 签到领取协议       │
    │ use_item / manual                          │ quest_handlers（10521 / 10507）│
    │ quest_claim                                │ **questengine.claim() 自己**  │
    │ shop_buy                                   │ shop_sys.buy 成功路径         │
    │ hero_star / hero_advance / skill_up        │ hero_growth 成功路径          │
    │ equip_intensify*                           │ equip_handlers 成功路径       │
    │ hero_sell                                  │ hero_growth.layoff 成功路径   │
    │ equip_sell / use_exp_book                  │ 暂无可靠入口                  │
    └────────────────────────────────────────────┴──────────────────────────────┘

=================================================================
【几个「数字从哪来」的定案（都是查表/查代码得的，不是感觉）】
=================================================================
· 章节与章节类型：`Stage.m_ChapterId`（真表）→ `Chapter.m_ChapterTypeId`。
  兜底用 `stageId // 1000`（主线的 1001002//1000 = 1001 就是它的真章节号，
  副本关 4008001//1000 = 4008 是关卡前缀）。主线 11 章实测 type=10，
  配置里 `stage_star_chaptertype` 的条件正好用 10（普通）/11（困难）。
· 杀敌数：**⚠ 估算** = Σ `StageWave.monsterNum`（该关波次表逐行求和）。
  10606 应答里的 iKillEnemyNum 是写死的 10，不能当证据；结算请求里的
  iKillEnemyNum 也没被 handler 存进 ctx —— 只能从波次表求和。
· 体力：本服**不真实扣体力**（stage_start 不发消耗、货币里 energy 只增不减）。
  进战斗（10603）按「每场 WOR_QUEST_ENERGY_PER_STAGE=6 点」代理打点，
  默认 6 是 battle_build.py 的 iEnergyCost=6（配置里唯一出现的每场体力消耗）。
  `WOR_QUEST_ENERGY_ON_START=0` 可关；**一旦有人真的走 spend_currency(energy=…)
  扣体力，代理会自己关掉**（_REAL_ENERGY），不会双计。
· 抽卡：`gacha.draw()` 返回的 dict 里就有 pool / count / got[]（baseId+quality），
  所以 pool_id 不需要回头解析请求体。事件打两条：
    pool_id=0      —— 配置里 12801/12804 的过滤值是 `[0]`（描述：排除[卡池ID]，
                      0 = 不排除任何池 = 全计），命中这批 44 条条件；
    pool_id=真池号  —— 命中 17201 那种「在 X（lotteryID）的卡池内抽卡 Y 次」。
  代价：`lottery|*` 会记成 2/抽 —— 当前配置里**没有任何** lottery 条件用全量维度
  （39 种过滤值全非空），所以不影响判定。
· 未接的 key（服务端确实没有入口，别让它们看着像接了）：
    equip_sell / use_exp_book /
    stage_clear_dungeon（副本关不在下发关卡表里）
  —— 见 `uncovered()`，自检里会断言这份清单没有意外变化。

自检：python quest_taps.py   （逐条断言「某事件 → 某条真实任务的条件被推进」）
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if __name__ == "__main__":
    # `python quest_taps.py` 时本模块叫 __main__；而 gamedata 里的 hook 是
    # `import quest_taps`。不登记的话会**存在两份模块副本**（_CTX / _REAL_ENERGY
    # 各一份，直接导致上下文分叉）。登记成同一个对象，自检才与线上同构。
    sys.modules.setdefault("quest_taps", sys.modules[__name__])

TAG = "[quest_taps]"

# ---------------------------------------------------------------- 开关
def _flag(name, default="1"):
    return os.environ.get(name, default) != "0"


def per_stage_energy():
    """进一次战斗代理打点记几点体力。默认 6（battle_build.iEnergyCost）。"""
    try:
        return max(1, int(os.environ.get("WOR_QUEST_ENERGY_PER_STAGE", "6")))
    except (TypeError, ValueError):
        return 6


# 运行时上下文：最近一次「在哪一关 / 哪一章」。
# 用途：item_get_chapter（章节维度）、equip_get_dungeon（副本维度）需要知道
# 「这件东西是在哪打的」—— 而 add_item / add_equip 本身不带关卡信息。
_CTX = {"stage": 0, "chapter": 0, "chapter_type": 0, "star": 0, "ts": 0}

# 是否发生过「真扣体力」。一旦有人接了真实消耗，代理打点自动让位（防双计）。
_REAL_ENERGY = False

# 同一个 key 的告警只打一次，避免刷屏
_WARNED = set()


def _log(msg):
    print("%s %s" % (TAG, msg))


def _warn_once(msg):
    if msg not in _WARNED:
        _WARNED.add(msg)
        _log(msg)


def _i(v, d=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return d


# ---------------------------------------------------------------- 引擎入口（懒加载）
_QE = None


def _QE_get():
    """懒加载 questengine。

    ⚠ 必须懒加载：quest_taps → questengine → gamedata → quest_taps 是个环，
    在 gamedata 的 hook 里 import 本模块时，顶层 import questengine 会炸。
    """
    global _QE
    if _QE is None:
        import questengine
        _QE = questengine
    return _QE


def _keys():
    """引擎当前认识的 key 集合（以 FILTER_FIELDS 为准）。"""
    return _QE_get().FILTER_FIELDS


def _t(key, amount=1, **filt):
    """打一次点。返回 1/0（成功/未记）。异常与非白名单 key 一律静默丢弃。"""
    try:
        QE = _QE_get()
        if key not in QE.FILTER_FIELDS:
            _warn_once("引擎 FILTER_FIELDS 里没有 %r，本次打点被丢弃" % key)
            return 0
        bad = [k for k in filt if k not in QE.FILTER_FIELDS[key]]
        if bad:
            _warn_once("%s 不接受过滤字段 %s，已剔除" % (key, bad))
            filt = {k: v for k, v in filt.items() if k in QE.FILTER_FIELDS[key]}
        return 1 if QE.track(key, amount, **filt) else 0
    except Exception as e:  # noqa: BLE001
        _log("track(%s) 异常已吞: %r" % (key, e))
        return 0


# ---------------------------------------------------------------- 表查询
_CHAP_TYPE = None


def _chapter_type(chapter_id):
    """章节 id → 章节类型 id（Chapter.m_ChapterTypeId）。缺表返回 0。"""
    global _CHAP_TYPE
    if _CHAP_TYPE is None:
        try:
            import cfg469
            _CHAP_TYPE = {int(r["m_ChapterId"]): _i(r.get("m_ChapterTypeId"))
                          for r in cfg469.chapters(main_only=False)}
        except Exception as e:  # noqa: BLE001
            _log("读 Chapter 表失败，章节类型退化为 0: %r" % (e,))
            _CHAP_TYPE = {}
    return int(_CHAP_TYPE.get(_i(chapter_id)) or 0)


def _stage_facts(stage_id):
    """关卡 id → (主线化 base_id, chapter_id, chapter_type)。

    base_id：`stage_alias.resolve_progress_id` 与 10605 结算同一套归一
             （客户端点 N1-6 发上来的可能是剧情关 1001061，条件里写的是主线关 1001006）。
    chapter_id：Stage.m_ChapterId（真表）；缺表退 stageId//1000。
    chapter_type：Chapter.m_ChapterTypeId；主线 11 章实测 10。
    """
    sid = _i(stage_id)
    base = sid
    try:
        import stage_alias
        base = _i(stage_alias.resolve_progress_id(sid)) or sid
    except Exception:  # noqa: BLE001
        pass
    ch = 0
    try:
        import cfg469
        row = cfg469.stage(base) or cfg469.stage(sid) or {}
        ch = _i(row.get("m_ChapterId"))
    except Exception:  # noqa: BLE001
        pass
    if not ch:
        ch = base // 1000
    ct = _chapter_type(ch)
    if not ct and 1001 <= ch <= 1011:
        ct = 10                     # 主线章节；实验值见模块头
    return base, ch, ct


def _kill_count(base_id):
    """⚠ 估算：该关波次表的怪物总数 = Σ StageWave.monsterNum。

    波次表结构（cfg469 的 StageWave 表实测）：
        waveId / waveIndex / waveCount / monsterId / monsterNum / startTime ...
    一关的所有波次行都在 `stage.m_StageWaveId` 指向的那个 waveId 下。
    「通关」= 全部波次打完，所以直接求和；不是实测击杀数。
    """
    n = 0
    try:
        import cfg469
        for wid in cfg469.stage_wave_ids(base_id):
            for w in cfg469.waves(wid):
                n += _i(w.get("monsterNum"))
    except Exception as e:  # noqa: BLE001
        _log("算杀敌数失败（本次不计 kill）: %r" % (e,))
        return 0
    return n


def _set_ctx(stage_id, star=0):
    base, ch, ct = _stage_facts(stage_id)
    _CTX.update({"stage": base, "chapter": ch, "chapter_type": ct,
                 "star": _i(star), "ts": int(time.time())})
    return base, ch, ct


# ---------------------------------------------------------------- 各事件的处理
def _currency_delta(coin=0, diamond=0, energy=0):
    """货币的增/减 —— 只由 gamedata.add_currency / spend_currency 调。

    数字来源：kw 的键值（add_currency 是正数、spend_currency 传的是要扣的量）。
    没有 diamond_gain / energy_gain 这两个 key（questcfg 里也没有对应条件）。
    """
    global _REAL_ENERGY
    n = 0
    coin, dia, en = _i(coin), _i(diamond), _i(energy)
    if coin > 0:
        n += _t("coin_gain", coin)          # 25301 累计获得X个金币
    elif coin < 0:
        n += _t("coin_spend", -coin)        # 13100/13101/13104 消耗金币
    if dia < 0:
        n += _t("diamond_spend", -dia)      # 13201 消耗钻石
    if en < 0:
        _t("energy_spend", -en, stage_id=_CTX.get("stage") or None)
        if not _REAL_ENERGY:
            _REAL_ENERGY = True             # 真扣体力出现 → 关掉 10603 的代理
            _log("检测到真实体力扣减，10603 的代理打点自动关闭（防双计）")
        n += 1
    return n


def _item_gain(item_id, num=1, chapter_id=None):
    """道具入包 —— 只由 gamedata.add_item 调。

    负数是**消耗**（gacha.draw 扣卡池消耗品走 add_item(iid, -num)），
    引擎没有 item_spend 这个 key，所以消耗不计。
    """
    iid, num = _i(item_id), _i(num)
    if iid > 0 and num < 0:
        import quest_progress
        quest_progress.record('item_spent', -num, item_id=iid)
    if iid <= 0 or num <= 0:
        return 0
    import quest_progress
    import cfg469
    item_type = _i((cfg469.item(iid) or {}).get('itype'))
    quest_progress.record('item_type_gain', num, item_type=item_type)
    n = _t("item_get", num, item_id=iid)    # 28300 获得[Y1..]其中任一类型道具x次
    ch = _i(chapter_id) or _i(_CTX.get("chapter"))
    if ch:
        # 15300「从Z章节获得道具[X..]Y个」——过滤值是**道具列表**，
        # 引擎 counter 逐字段试（chapter_id 先、item_id 后），所以两个维度都写上。
        n += _t("item_get_chapter", num, chapter_id=ch, item_id=iid)
    return n


def _hero_exp(hero_id, base_id, ups=0, gain=0):
    """英雄经验/升级 —— 战斗经验、实际药水升级和直升书共用的事件入口。

    gain：本次加的经验值（battle_attr.apply_exp 的入参 gain，真值来自
          CData_Stage.m_HeroExpUp）。
    ups ：升了几级（apply_exp 的返回值第 1 项）。11100「升级任意英雄达到X级」与
          18000「任意英雄升级X级」在引擎里共用 hero_levelup 这一个键，
          这里按「升级级数」累加（前者语义是等级本身，存在口径差，已在文档标注）。
    """
    n = 0
    gain, ups = _i(gain), _i(ups)
    if gain > 0:
        n += _t("exp_gain", gain)           # 25401 累计获得X点经验
    if ups > 0:
        n += _t("hero_levelup", ups, hero_id=hero_id or None, base_id=base_id or None)
    return n


def _hero_get(base_id, quality=None):
    """获得英雄（抽卡）—— hero_get_id / hero_get_quality。

    数字来源：gacha.draw() 的 got[] 里每一条的 baseId / quality。
    重复 base 也算一次「获得」：服务端确实每次抽取都建了实例（gacha 的 add_hero），
    与原作「重复给魂石」不同 —— 按服务端实际行为打点。
    """
    bid = _i(base_id)
    if bid <= 0:
        return 0
    q = _i(quality)
    if not q:
        try:
            import battle_attr
            q = _i(battle_attr.hero_quality(bid))
        except Exception:  # noqa: BLE001
            q = 0
    n = _t("hero_get_id", 1, base_id=bid)   # 13400 获得指定ID的英雄1次
    if q:
        n += _t("hero_get_quality", 1, base_id=bid, quality=q)  # 17800 获得X品质Y个
    return n


def _stage_enter(stage_id):
    """进入战斗（10603）：更新上下文 + 体力代理打点。"""
    base, ch, ct = _set_ctx(stage_id)
    if _REAL_ENERGY or not _flag("WOR_QUEST_ENERGY_ON_START"):
        return 0
    per = per_stage_energy()
    # ⚠ 代理打点：本服不真实扣体力（见模块头），按每场 6 点计。
    return _t("energy_spend", per, stage_id=base)


def _stage_score_set(stage_id, score):
    """写星级（gamedata.set_stage_score）——**只更新上下文，不计数**。

    为什么不在这里打 stage_clear：写星级的调用方不止结算，
    GM 工具/自检（reset_progress、stage_audit、questengine._selftest）也写。
    在这里计数会让「用 GM 拉进度」污染统计。通关计数的唯一责任层是
    handler 层的 tap(10605)。
    """
    _set_ctx(stage_id, score)
    return 0


def _stage_finish(stage_id, score=0, win=True, base_id=0):
    """通关结算（10605）——**只有 win 才打点**。

    [阶段477] 客户端把本局星级放在 stCS.iScore：通关 ≥1、失败 = 0
    （0 值字段被省略 → 解析成 0）。旧代码 `score or 3` 把失败当三星，
    这里不再退化：score<=0 或 win=False 时只更新上下文，一个点都不打。
    """
    score = _i(score)
    base, ch, ct = _set_ctx(base_id or stage_id, score)
    if not win or score <= 0:
        return 0
    star = max(1, min(3, score))
    n = 0
    # 10100/10101/10104/10105/21200 通关任意关卡X次
    n += _t("stage_clear", 1, stage_id=base, chapter_id=ch, chapter_type=ct,
            dungeon_id=ch, star=star)
    # 13500/13504/19904/21500 完成X（关卡编号）关卡Y次 / 通关[X1,X2..]关卡
    n += _t("stage_clear_id", 1, stage_id=base, star=star)
    # 12000~12005 完成任意X（章节类型ID）关卡Y次
    n += _t("stage_clear_chaptertype", 1, chapter_type=ct, stage_id=base)
    # 16800/16802 通关X副本某难度Y次
    n += _t("stage_clear_dungeon", 1, dungeon_id=ch, stage_id=base)
    # 23700/23800 通关[Y..]关卡以x星评价
    n += _t("stage_star", 1, stage_id=base, star=star, chapter_type=ct)
    # 23700 在引擎里已改成 stage_star_all（目标=列出的关数）；引擎登记了才打
    if "stage_star_all" in _keys():
        n += _t("stage_star_all", 1, stage_id=base, star=star)
    # 24300 在[X]章节类型中获得[Y]颗以上的星 —— 数量就是**星数**
    n += _t("stage_star_chaptertype", star, chapter_type=ct, star=star)
    # 10200/10204/10205 击杀怪物X只（⚠ 估算，见 _kill_count）
    k = _kill_count(base)
    if k > 0:
        n += _t("kill", k, stage_id=base)
    return n


def _lottery_draw(pool_id=0, count=0, got=None):
    """抽卡（10701 等）—— lottery + 新英雄 hero_get_id / hero_get_quality。

    数字来源：gacha.draw() 返回 dict 的 count / pool / got[]。
    """
    cnt = max(1, _i(count, 1))
    pool = _i(pool_id)
    import quest_progress
    import hero_cfg
    quest_progress.record('lottery_batch', pool_id=pool, count=cnt)
    n = _t("lottery", cnt, pool_id=0)       # 12800~12805 的过滤值 [0] = 不排除任何池
    if pool:
        n += _t("lottery", cnt, pool_id=pool)   # 17201 在X（lotteryID）卡池内抽卡Y次
    for g in (got or []):
        if isinstance(g, dict):
            n += _hero_get(g.get("baseId"), g.get("quality"))
            quest_progress.record('summon_hero', pool_id=pool,
                                  star=_i(g.get('quality')),
                                  profession=hero_cfg.hero_profession(g.get('baseId')))
    return n


def _equip_gain(item_id, level=1, star=1, equip=None):
    """拿到装备（gamedata.add_equip）—— equip_get_dungeon。

    副本 id 的两种形态（都在配置里出现过，所以两种都打）：
      · 章节形态：`[3001,3002,3003,3011,3012,3013]`（15700/15701/15702），
        3001 = 装备副本I 的 Chapter.m_ChapterId；
      · 关卡区间形态：`[4006001,4006024]`（21600，区间端点）——
        引擎把端点当字面值比，所以给 副本关自己的 stageId 才能命中端点。
    代价：`equip_get_dungeon|*` 在副本关会记 2/件；当前配置里它的过滤值全都非空。
    """
    iid = _i(item_id)
    if iid <= 0:
        return 0
    ch, ct, sid = _i(_CTX.get("chapter")), _i(_CTX.get("chapter_type")), _i(_CTX.get("stage"))
    st = _i(star, 1)
    if sid and equip:
        import quest_progress
        import equip_cfg
        row = equip_cfg.equip_base(iid) or {}
        quest_progress.record('equip_drop', stage_id=sid, chapter_id=ch,
                              part=_i(row.get('m_EquipType')), star=st,
                              suit=_i(row.get('m_EquipSuitid')),
                              master=[_i(a.get('iAttrId')) for a in equip.get('vMasterAttrList', [])],
                              vice=[_i(a.get('iAttrId')) for a in equip.get('vViceAttrList', [])])
    n = _t("equip_get_dungeon", 1, item_id=iid, dungeon_id=ch or None, star=st)
    if sid and ct and ct != 10:             # 副本关（主线章节类型是 10）
        n += _t("equip_get_dungeon", 1, item_id=iid, dungeon_id=sid, star=st)
    return n


def _equip_auto_equip():
    return _t("equip_auto_equip")           # 22300 使用一键穿戴为一个角色穿上装备


def _shop_buy(shelf_id, item_id=0, count=1):
    n = _t("shop_buy", max(1, _i(count, 1)), shelf_id=shelf_id or None,
           item_id=item_id or None)
    return n


def _hero_star(hero_id=0, base_id=0, star=0):
    """一次成功升星；star 是成功后的星级，用于“升到 Y 星”条件。"""
    return _t("hero_star", 1, hero_id=hero_id or None,
              base_id=base_id or None, star=_i(star) or None)


def _skill_up(hero_id=0, base_id=0):
    """一次成功技能升级。"""
    return _t("skill_up", 1, hero_id=hero_id or None,
              base_id=base_id or None)


def _hero_advance(hero_id=0, base_id=0, profession=0):
    """一次成功英雄进阶。"""
    return _t("hero_advance", 1, hero_id=hero_id or None,
              base_id=base_id or None, profession=_i(profession) or None)


def _equip_intensify(item_id=0, before=0, after=0):
    """一次成功装备强化，同时记录操作数、提升等级数和跨过的目标等级。"""
    old, new = _i(before), _i(after)
    up = max(0, new - old)
    if up <= 0:
        return 0
    iid = _i(item_id) or None
    n = _t("equip_intensify", 1, item_id=iid, level=new)
    n += _t("equip_intensify_lvl", up, item_id=iid, level=new)
    # “强化 X 件装备到 Y 级”只应在本次操作真正跨过 Y 时计数。
    # 快速强化可能一次跨多级，因此逐级留目标维度；每个目标等级仍只计 1 件。
    for level in range(old + 1, new + 1):
        n += _t("equip_intensify_to", 1, item_id=iid, level=level)
    return n


def _signin():
    return _t("signin_days")                # 25603/25604 累计签到X天


# ---------------------------------------------------------------- 最底层入口
def emit(kind, **kw):
    """把一次业务事件翻译成 track 调用。返回打点条数。**异常一律吞掉**。

    支持的 kind（内部事件名，不是任务 key）：
      currency_delta(coin=, diamond=, energy=)   —— ±都要带符号
      item_gain(item_id=, num=, chapter_id=)
      hero_exp(hero_id=, base_id=, ups=, gain=)
      hero_get(base_id=, quality=)
      stage_enter(stage_id=)                     —— 10603
      stage_score_set(stage_id=, score=)         —— 只写上下文
      stage_finish(stage_id=, score=, win=, base_id=)
      lottery_draw(pool_id=, count=, got=[{baseId,quality}])
      equip_gain(item_id=, level=, star=)
      equip_auto_equip()
      shop_buy(shelf_id=, item_id=, count=)
      hero_star(hero_id=, base_id=, star=)
      hero_advance(hero_id=, base_id=, profession=)
      skill_up(hero_id=, base_id=)
      equip_intensify(item_id=, before=, after=)
      signin()
      quest_claim()                              —— 空实现（引擎自己打，见防重表）
    """
    try:
        if kind in ("hero_exp", "hero_star", "hero_advance", "skill_up"):
            import event_activity
            event_activity.record_event(kind, **kw)
    except Exception as exc:
        _log("native activity scoring failed: %r" % exc)
    try:
        if kind == "currency_delta":
            return _currency_delta(**kw)
        if kind == "item_gain":
            return _item_gain(**kw)
        if kind == "hero_exp":
            return _hero_exp(**kw)
        if kind == "hero_get":
            return _hero_get(**kw)
        if kind == "stage_enter":
            return _stage_enter(**kw)
        if kind == "stage_score_set":
            return _stage_score_set(**kw)
        if kind == "stage_finish":
            return _stage_finish(**kw)
        if kind == "lottery_draw":
            return _lottery_draw(**kw)
        if kind == "equip_gain":
            return _equip_gain(**kw)
        if kind == "equip_auto_equip":
            return _equip_auto_equip(**kw)
        if kind == "shop_buy":
            return _shop_buy(**kw)
        if kind == "hero_star":
            return _hero_star(**kw)
        if kind == "hero_advance":
            return _hero_advance(**kw)
        if kind == "skill_up":
            return _skill_up(**kw)
        if kind == "equip_intensify":
            return _equip_intensify(**kw)
        if kind == "signin":
            return _signin(**kw)
        if kind == "quest_claim":
            # 领任务奖由 questengine.claim() 自己 track("quest_claim",…)，本层不打
            return 0
        _warn_once("未知的 emit kind=%r（已忽略）" % kind)
        return 0
    except Exception as e:  # noqa: BLE001
        _log("emit(%s) 异常已吞: %r" % (kind, e))
        return 0


# ---------------------------------------------------------------- handler 层钩子
def begin(op, ctx):
    # Source dimensions apply only to rewards granted in this settlement.
    _CTX.update(stage=0, chapter=0, chapter_type=0, star=0)
    if int(op) == 10605:
        import union_handlers as wire
        payload = wire._sub(wire._top(ctx.get('cs') or b''), 1)
        sid = wire._int(payload, 0)
        if sid:
            _set_ctx(sid)


def _top(cs):
    """把请求体解成字段列表（与 handlers._top 同一套语义，本模块自带一份，
    避免 import handlers 造成循环依赖）。"""
    if not cs:
        return []
    try:
        from sdp import parse_struct, T_SBEG
        fs, _ = parse_struct(cs)
    except Exception:  # noqa: BLE001
        return []
    if len(fs) == 1 and fs[0].typ == T_SBEG:
        return fs[0].value
    return fs


def _field_int(fields, tag, default=0):
    try:
        from sdp import T_POS
    except Exception:  # noqa: BLE001
        return default
    for f in fields or []:
        if f.tag == tag and f.typ == T_POS:
            return _i(f.value, default)
    return default


def _op_10605(ctx):
    fin = ctx.get("finish") or {}
    if not fin:
        return 0
    score = _i(fin.get("score"))
    if fin.get('win') is False or score <= 0:
        return 0
    payload = next((f.value for f in _top(ctx.get('cs')) if f.tag == 1), [])
    uid = _field_int(payload, 8)
    if uid:
        actions = _QE_get().tick().setdefault('stage_actions', [])
        if uid in actions:
            return 0
        actions.append(uid)
        del actions[:-2048]
    return emit("stage_finish", stage_id=fin.get("stage") or fin.get("base"),
                score=score, win=(score > 0), base_id=fin.get("base") or 0)


def _op_10603(ctx):
    fid = ctx.get("fight") or {}
    sid = _i(fid.get("stage"))
    if not sid:
        return 0
    return emit("stage_enter", stage_id=sid)


def _op_lottery(ctx):
    lot = ctx.get("lottery") or {}
    if not lot or lot.get("ok") is False:
        return 0
    return emit("lottery_draw", pool_id=lot.get("pool") or 0,
                count=lot.get("count") or len(lot.get("got") or []),
                got=lot.get("got") or [])


def _op_21325(ctx):
    """穿上装备（21325）。请求体 tag2 是 bShortcut —— 一键穿戴才记 22300。"""
    cs = ctx.get("cs")
    if not cs:
        return 0
    succeeded = int(ctx.pop('quest_equip_put_on', 0) or 0)
    if succeeded > 0 and _field_int(_top(cs), 2, 0):
        return emit("equip_auto_equip")
    return 0


def tap(op, ctx):
    """handler 层统一钩子：`handlers.dispatch` 里 handler 成功返回后调一次。

    只处理「handler 层是唯一责任层」的那几个 op；货币/物品/经验/装备
    已经在 gamedata 那一层打过了，这里绝不再打（防重）。
    """
    try:
        op = _i(op)
        ctx = ctx or {}
        if op == 10605:
            return _op_10605(ctx)
        if op == 10603:
            return _op_10603(ctx)
        if op == 10701 or ctx.get("lottery"):
            return _op_lottery(ctx)
        if op == 21325:
            return _op_21325(ctx)
        return 0
    except Exception as e:  # noqa: BLE001
        _log("tap(%s) 异常已吞: %r" % (op, e))
        return 0


def on_login():
    """登录时调（dualsrv 收到 10101 之后由上层转调）。

    这里只记录登录天数。签到任务必须由真实的 51551 签到领取协议推进，
    登录和打开任务面板都不能冒充签到。
    """
    try:
        QE = _QE_get()
        fn = getattr(QE, "on_login_once", None) or QE.on_login
        info = dict(fn() or {})
        info["taps"] = 0
        return info
    except Exception as e:  # noqa: BLE001
        _log("on_login() 异常已吞: %r" % (e,))
        return {"days": 0, "level": 0, "taps": 0, "error": True}


# ---------------------------------------------------------------- GM / 调试
def force(key, n=1, **kw):
    """GM/调试用：直接打点。返回是否成功；失败时打印中文原因。

    与 emit 的区别：**不吞异常、不说谎** —— GM 要能看见「这个 key 引擎不认」。
    """
    QE = _QE_get()
    if key not in QE.FILTER_FIELDS:
        print("%s force 失败：key %r 不在引擎 FILTER_FIELDS 里（合法 key 见 questengine）"
              % (TAG, key))
        return False
    bad = [k for k in kw if k not in QE.FILTER_FIELDS[key]]
    if bad:
        print("%s force 失败：%s 不接受过滤字段 %s（允许：%s）"
              % (TAG, key, bad, list(QE.FILTER_FIELDS[key])))
        return False
    amt = _i(n, 1)
    if amt <= 0:
        print("%s force 失败：次数必须 > 0（收到 %r）" % (TAG, n))
        return False
    ok = bool(QE.track(key, amt, **kw))
    if not ok:
        print("%s force 失败：track(%s, %d) 返回 False" % (TAG, key, amt))
    return ok


def covered():
    """当前服务端**真的能推进**的 key（有入口，或本层代理接了）。

    stage_star_all：23700 的新 key，本层在 _stage_finish 里**先查引擎登记**再打
    （引擎没登记就不打，不会静默丢点）。
    """
    return sorted({
        'arena_result',  # basic_pvp.finish owns this event.
        'achievement_counter', 'frame_change', 'energy_empty', 'balance_low',
        'road_counter', 'equip_sell',
        'stage_clear_dungeon',
        "stage_clear", "stage_clear_id", "stage_clear_chaptertype",
        "stage_star", "stage_star_all", "stage_star_chaptertype", "kill",
        "energy_spend", "coin_gain", "coin_spend", "diamond_spend", "exp_gain",
        "hero_levelup", "hero_get_id", "hero_get_quality", "hero_star",
        "hero_advance",
        "hero_sell", "skill_up",
        "item_get", "item_get_chapter", "lottery", "equip_get_dungeon",
        "equip_auto_equip", "equip_intensify", "equip_intensify_lvl",
        "equip_intensify_to", "shop_buy", "signin_days",
        # 下面三个由别的责任层打的，本层不打但确实会推进
        "quest_claim", "use_item", "manual",
    })


def uncovered():
    """服务端**没有入口**的 key（未接）。任何一条都不该在自检里被当成已接。"""
    return sorted(set(_keys()) - set(covered()))


# ---------------------------------------------------------------- 自检
def _selftest():
    import tempfile
    import state as _state

    tmp = tempfile.mkdtemp(prefix="wor_qt_")
    _state.SAVE_PATH = os.path.join(tmp, "save.json")

    import gamedata
    import questcfg
    gamedata._D = None
    gamedata.load()
    gamedata.seed_heroes()
    gamedata.seed_gear()
    QE = _QE_get()

    fails = []
    n_assert = [0]

    def ck(cond, msg):
        n_assert[0] += 1
        if not cond:
            fails.append(msg)
        return bool(cond)

    def ctr(key, dim=None, tag="p"):
        """读周期桶里的计数（dim=None 读 `<key>|*` 全量）。"""
        k = "%s|*" % key if dim is None else "%s|%s" % (key, dim)
        b = (QE._store()["c"].get(QE.period_key(tag)) or {})
        return int(b.get(k, 0))

    def st(qid):
        return QE.status(qid)["state"]

    def one_cond(qid):
        cs = questcfg.conds(qid)
        return cs[0] if len(cs) == 1 else None

    def tgt(qid):
        """取该任务单条件的目标值 —— 阈值一律**从配置读**，不写死。

        questcfg 是配置层（可随时按真配置修正映射），本层不该把阈值钉死；
        真钉死的只有少数几条「语义必须正确」的口径（例如 10019 的过滤值形态）。
        """
        c = one_cond(qid)
        return int(c["target"]) if c else 0

    def reach(qid, key, dim=None, **filt):
        """把某个 key 补到该任务达标为止（走 force —— 这就是 GM 的那条路）。"""
        t = tgt(qid)
        need = t - ctr(key, dim)
        if need > 0:
            return force(key, need, **filt)
        return True

    print("① force 的白名单 / 过滤字段校验（写错 key 必须被挡下，不能静默）")
    ck(force("no_such_task_key") is False, "force 接受了不存在的 key")
    ck(force("energy_spend", 1, bad_field=1) is False, "force 接受了非法过滤字段")
    ck(force("energy_spend", 0) is False, "force 接受了 0 次")
    ck(force("energy_spend", 1) is True, "force 合法打点被拒")
    print("   合法/非法都按预期拒绝或通过")

    print()
    print("② 体力：emit('stage_enter') → 每日 10007「消耗体力X点」")
    c0 = one_cond(10007)
    ck(c0 is not None and c0["key"] == "energy_spend", "10007 不是单条件 energy_spend 任务")
    ck(c0["target"] == 50, "10007 目标变了（%s）—— 变了就同步本自检的口径" % (c0 and c0["target"]))
    ck(st(10007) == QE.ST_DOING, "10007 起始不是 DOING")
    e0 = ctr("energy_spend")
    n = emit("stage_enter", stage_id=1001002)
    ck(n >= 1, "stage_enter 没打点")
    ck(ctr("energy_spend") - e0 == per_stage_energy(),
       "代理体力点数不是 %d（实际 +%d）" % (per_stage_energy(), ctr("energy_spend") - e0))
    ck(ctr("energy_spend", "stage_id=1001002") >= per_stage_energy(),
       "energy_spend 没带 stage_id 维度")
    reach(10007, "energy_spend")
    ck(st(10007) == QE.ST_DONE, "打点够了 10007 还没 DONE（cur=%s）"
       % QE.status(10007)["cur"])
    print("   10007: %d -> %d（%d/%d）" % (e0, ctr("energy_spend"),
                                          QE.status(10007)["cur"], c0["target"]))

    print()
    print("③ 通关结算：emit('stage_finish', win) → 10101/13500/12000/16800/23700/24300")
    s0 = ctr("stage_clear")
    k0 = ctr("kill")
    st0 = ctr("stage_star_chaptertype", "chapter_type=10")
    emit("stage_finish", stage_id=1001002, score=3, win=True)
    ck(ctr("stage_clear") - s0 == 1, "stage_clear 没 +1")
    ck(ctr("stage_clear", "stage_id=1001002") == 1, "stage_clear 没带主线化 stage_id")
    ck(ctr("stage_clear", "chapter_id=1001") == 1, "stage_clear 没带 chapter_id=1001")
    ck(ctr("stage_clear", "chapter_type=10") == 1, "stage_clear 没带 chapter_type=10")
    ck(ctr("stage_clear_id", "stage_id=1001002") == 1, "stage_clear_id 没打")
    ck(ctr("stage_clear_chaptertype", "chapter_type=10") == 1,
       "stage_clear_chaptertype 没打")
    ck(ctr("stage_star", "stage_id=1001002") == 1, "stage_star 没打")
    ck(ctr("stage_star_chaptertype", "chapter_type=10") - st0 == 3,
       "stage_star_chaptertype 的数量应该是星数（3）")
    ck(ctr("kill") - k0 == _kill_count(1001002),
       "杀敌数不等于波次表 ΣmonsterNum（估算口径）")
    ck(_kill_count(1001002) == 9, "1001002 的波次怪物总数变了（%d）" % _kill_count(1001002))
    # 再补 tgt(10001) 关 → 每日「通关X次」应 DONE（阈值读配置）
    ck(one_cond(10001)["key"] == "stage_clear", "10001 不是 stage_clear 条件")
    for i in range(max(0, tgt(10001) - 1)):
        emit("stage_finish", stage_id=1001002, score=3, win=True)
    ck(st(10001) == QE.ST_DONE, "每日 10001（通关%s次）没 DONE: %s"
       % (tgt(10001), QE.status(10001)))
    print("   10001（每日 通关%s次）-> DONE；kill 估算 +%d/关"
          % (tgt(10001), _kill_count(1001002)))

    print()
    print("④ 失败结算：一个点都不许打（阶段477「失败也算胜利」的回归防线）")
    sc, kc, wc = ctr("stage_clear"), ctr("kill"), ctr("stage_star")
    emit("stage_finish", stage_id=1001002, score=0, win=False)
    emit("stage_finish", stage_id=1001002, score=0, win=False)
    ck(ctr("stage_clear") == sc, "失败的结算也打了 stage_clear")
    ck(ctr("kill") == kc, "失败的结算也计了杀敌")
    ck(ctr("stage_star") == wc, "失败的结算也计了星级")
    ck(st(10001) == QE.ST_DONE, "失败把每日任务打回去了？")
    print("   失败两次：stage_clear/kill/stage_star 全部不变")

    print()
    print("⑤ 每周/每月累计：force('kill') 打到 50002 / 70002 的阈值")
    ck(one_cond(50002)["key"] == "kill", "50002 不是 kill 条件")
    ck(one_cond(50002)["target"] == 2000, "50002 目标变了（%s）" % one_cond(50002)["target"])
    reach(50002, "kill")
    ck(st(50002) == QE.ST_DONE, "每周 50002（杀敌%s）没 DONE" % tgt(50002))
    reach(70002, "kill")
    ck(st(70002) == QE.ST_DONE, "每月 70002（杀敌%s）没 DONE" % tgt(70002))
    print("   50002 / 70002 -> DONE")

    print()
    print("⑥ 星级条件：主线 61368（23700 → stage_star_all，通关列出的关卡）")
    if "stage_star_all" in QE.FILTER_FIELDS:
        c = one_cond(61368)
        sids = c['params'][0]
        ck(len(sids) >= 2, "61368 的过滤值不是关卡列表（%s）" % (c["filter"],))
        for sid in sids:
            gamedata.set_stage_score(sid, 3)
            emit("stage_finish", stage_id=sid, score=3, win=True)
        ck(ctr("stage_star_all", "stage_id=%s" % sids[0]) == 1,
           "stage_star_all 没带 stage_id 维度")
        ck(QE.is_done(61368), "61368（%d 关全通）没 DONE：%s"
           % (len(sids), QE.status(61368)))
        print("   61368 -> DONE（%d 关）" % len(sids))
    else:
        print("   （引擎还没登记 stage_star_all，跳过；本层已做条件判断不会误打）")
    import cfg469
    for chapter in cfg469.chapters(main_only=False):
        if int(chapter['m_ChapterTypeId']) == 10:
            for sid in cfg469.stages_of_chapter(chapter['m_ChapterId']):
                gamedata.set_stage_score(sid, 3)
    ck(QE.is_done(90451), "主线 90451（章节类型10 拿%s星）没 DONE" % tgt(90451))
    print("   90451（%s 星）-> DONE" % tgt(90451))

    print()
    print("⑦ 货币：gamedata.add_currency / spend_currency 的 hook")
    coin_t = tgt(90217)
    ck(gamedata.add_currency(coin=coin_t)["coin"] >= coin_t, "加金币失败")
    ck(ctr("coin_gain") == coin_t, "coin_gain 不是 %d（%d）" % (coin_t, ctr("coin_gain")))
    ck(QE.is_done(90217), "主线 90217（累计金币 %d）没 DONE" % coin_t)
    ck(gamedata.spend_currency(coin=500000) is True, "扣金币失败")
    ck(ctr("coin_spend") == 500000, "coin_spend 不是 500000（%d）" % ctr("coin_spend"))
    # 正式新档不再预置钻石；自检显式准备消费余额，避免依赖账号初始资源。
    gamedata.add_currency(diamond=300)
    ck(gamedata.spend_currency(diamond=300) is True, "扣钻石失败")
    ck(ctr("diamond_spend") == 300, "diamond_spend 不是 300")
    en0 = ctr("energy_spend")
    ck(gamedata.spend_currency(energy=10) is True, "扣体力失败（默认档里有 120）")
    ck(ctr("energy_spend") - en0 == 10, "真扣体力没计进 energy_spend")
    ck(_REAL_ENERGY is True, "真扣体力后 _REAL_ENERGY 没置位（代理会双计）")
    before = ctr("energy_spend")
    emit("stage_enter", stage_id=1001002)
    ck(ctr("energy_spend") == before, "真扣体力后 10603 代理仍在打点（双计）")
    print("   金币/钻石/体力三笔都对；代理打点已自动让位")

    print()
    print("⑧ 英雄经验：gamedata.add_hero_exp 的 hook → 25401 / 10013 / 50005")
    hid = gamedata.heroes()[0]["iHeroId"]
    x0 = ctr("exp_gain")
    ups, lv, ex = gamedata.add_hero_exp(hid, 300)
    ck(ctr("exp_gain") - x0 == 300, "exp_gain 没记 300（+%d）" % (ctr("exp_gain") - x0))
    ck(ctr("hero_levelup", "hero_id=%d" % hid) == ups,
       "hero_levelup 的次数不等于升级级数（%d vs %d）" % (ctr("hero_levelup"), ups))
    if ups:
        ck(st(10013) == QE.ST_DONE, "每日 10013（升级%s级）没 DONE" % tgt(10013))
    reach(90255, "exp_gain")
    ck(QE.is_done(90255), "主线 90255（累计经验%s）没 DONE" % tgt(90255))
    reach(50005, "hero_levelup")
    ck(st(50005) == QE.ST_DONE, "每周 50005（升级%s级）没 DONE" % tgt(50005))
    print("   hero_levelup 记了 %d 级；90255 / 50005 -> DONE" % ups)

    print()
    print("⑨ 道具：gamedata.add_item 的 hook → 28300（主线 90271）")
    c9 = one_cond(90271)
    iid9 = next(r['id'] for r in cfg469.items().values() if r['itype'] == c9['params'][0])
    n9 = int(c9['target'])
    i0 = ctr("item_get")
    gamedata.add_item(iid9, n9)
    ck(ctr("item_get") - i0 == n9, "item_get 没记 %d" % n9)
    ck(ctr("item_get", "item_id=%d" % iid9) == n9, "item_get 没带 item_id=%d 维度" % iid9)
    ck(QE.is_done(90271), "主线 90271（获得道具%d×%d）没 DONE：%s"
       % (iid9, n9, QE.status(90271)))
    ch = _CTX.get("chapter")
    ck(ch > 0, "上下文章节没建立（%s）" % ch)
    ck(ctr("item_get_chapter", "chapter_id=%d" % ch) == n9,
       "item_get_chapter 没带 chapter_id=%d 维度" % ch)
    print("   item_get +%d（item %d）；item_get_chapter 记到章节 %s" % (n9, iid9, ch))

    print()
    print("⑩ 邮件附件：走同一条 add_item，**不能**算两笔（防重）")
    m = gamedata.add_mail(title="测试", items=[(31, 5)])
    i1, ic1 = ctr("item_get"), ctr("item_get_chapter")
    begin(10810, {})
    got = gamedata.claim_mail(m["iMailId"])
    ck(list(got or []) == [[31, 5]], "邮件附件内容不对 %s" % (got,))
    ck(ctr("item_get") - i1 == 5, "邮件附件使 item_get 增加了 %d（应为 5）"
       % (ctr("item_get") - i1))
    ck(ctr("item_get_chapter") - ic1 == 0, "邮件附件 item_get_chapter 增加了 %d（应为 0）"
       % (ctr("item_get_chapter") - ic1))
    print("   邮件 +5 只记了一笔（handler 侧没有再打同一笔）")

    print()
    print("⑪ 抽卡：emit('lottery_draw') → 每日 10010 / 每周 50030 / 每月 70019")
    ck(one_cond(10010)["key"] == "lottery" and one_cond(10010)["filter"] == [0],
       "10010 不是 lottery/[0]（[0] 是全计语义，必须命中）")
    emit("lottery_draw", pool_id=1, count=1,
         got=[{"baseId": 2001, "quality": 4}])
    ck(ctr("lottery", "pool_id=0") == 1, "lottery|pool_id=0 没记（[0] 条件会全死）")
    ck(ctr("lottery", "pool_id=1") == 1, "lottery|pool_id=1 没记（17201 那类会死）")
    ck(ctr("hero_get_id", "base_id=2001") == 1, "hero_get_id 没打")
    ck(ctr("hero_get_quality", "quality=4") == 1, "hero_get_quality 没打")
    ck(st(10010) == QE.ST_DONE, "每日 10010（召唤%s次）没 DONE" % tgt(10010))
    # 一次补齐周/月阈值（阈值从配置读，本层不钉死）
    need = max(tgt(50030), tgt(70019)) - ctr("lottery", "pool_id=0")
    if need > 0:
        emit("lottery_draw", pool_id=1, count=need,
             got=[{"baseId": 2002, "quality": 3}] * need)
    ck(st(50030) == QE.ST_DONE, "每周 50030（累计召唤%s次）没 DONE" % tgt(50030))
    ck(st(70019) == QE.ST_DONE, "每月 70019（累计召唤%s次）没 DONE" % tgt(70019))
    print("   10010/50030/70019 -> DONE；两条 pool 维度都命中")

    print()
    print("⑫ 装备：gamedata.add_equip 的 hook → 15701（每日 10019，副本装备×3）")
    _set_ctx(4008001, 3)                    # 装备副本III 的关，章节 3003 / type 30
    b0 = ctr("equip_get_dungeon")
    gamedata.add_equip(16001, level=1, star=1)
    ck(ctr("equip_get_dungeon", "dungeon_id=3003") == 1,
       "装备没记到章节形态的副本 id（3003）")
    ck(ctr("equip_get_dungeon", "dungeon_id=4008001") == 1,
       "装备没记到关卡区间形态的副本 id（4008001）")
    ck(ctr("equip_get_dungeon") - b0 == 2, "一件装备应记 2 点（两种形态）")
    c19 = one_cond(10019)
    ck(isinstance(c19["filter"], list) and c19["filter"][0] == 3001,
       "10019 的过滤值不是装备副本章节列表（%s）" % (c19["filter"],))
    force("equip_get_dungeon", tgt(10019), item_id=16001, dungeon_id=c19["filter"][0])
    ck(st(10019) == QE.ST_DONE, "每日 10019（副本装备%s件）没 DONE" % tgt(10019))
    print("   10019 -> DONE；两种副本 id 形态都在桶里")

    print()
    print("⑬ 一键穿戴：tap(21325, 带 bShortcut) → 主线 61477")
    from sdp import w_sbeg, w_pos, w_vec, w_send
    cs_short = (w_sbeg(0) + w_vec(0, [w_pos(0, 1)]) + w_pos(1, hid) + w_pos(2, 1)
                + w_send(0))
    a0 = ctr("equip_auto_equip")
    tap(21325, {"cs": cs_short, 'quest_equip_put_on': 1})
    ck(ctr("equip_auto_equip") - a0 == 1, "带 bShortcut 的穿戴没记 equip_auto_equip")
    cs_manual = (w_sbeg(0) + w_vec(0, [w_pos(0, 1)]) + w_pos(1, hid) + w_pos(2, 0)
                 + w_send(0))
    tap(21325, {"cs": cs_manual, 'quest_equip_put_on': 1})
    ck(ctr("equip_auto_equip") - a0 == 1, "普通穿戴被误记成一键穿戴")
    print("   一键穿戴 +1；普通穿戴 +0")

    print()
    print("⑭ tap(10605)：handler 层钩子（ctx['finish']）")
    f0 = ctr("stage_clear")
    tap(10605, {"finish": {"stage": 1001005, "base": 1001005, "score": 3, "win": True}})
    ck(ctr("stage_clear") - f0 == 1, "tap(10605) 胜利没打点")
    tap(10605, {"finish": {"stage": 1001005, "score": 0, "win": False}})
    ck(ctr("stage_clear") - f0 == 1, "tap(10605) 失败也打了点")
    tap(10605, {})
    ck(ctr("stage_clear") - f0 == 1, "tap(10605) 空 ctx 也打了点")
    print("   ctx['finish'] 的三态（赢/输/空）都对")

    print()
    print("⑮ 签到：登录不冒充签到，真实协议由 daily_sign_handlers 负责")
    d0 = ctr("signin_days")
    on_login()
    on_login()
    tap(10501, {})
    ck(ctr("signin_days") == d0, "登录或任务面板错误地增加了签到")
    ck(QE.player_level() >= 1, "登录返回的等级不合法")
    print("   登录/任务面板均未增加 signin_days")

    print()
    print("⑯ 领奖的防重：quest_claim 只由引擎打，本层 emit 它为 no-op")
    c0 = ctr("quest_claim")
    ck(emit("quest_claim", quest_id=10013) == 0, "本层 emit('quest_claim') 竟然打了点")
    ck(ctr("quest_claim") == c0, "本层把 quest_claim 也计了（会双计）")
    reform = [q for q in questcfg.all_of_type(1)
              if st(q) == QE.ST_DONE and not QE.is_claimed(q)]
    ck(bool(reform), "每日任务里没有一条可领的（前面几步没推起来？）")
    if reform:
        qid = reform[0]
        ok, why, rw = QE.claim(qid)
        ck(ok, "引擎领奖失败 %s" % why)
        ck(ctr("quest_claim") - c0 == 1, "引擎领奖后 quest_claim 不是 +1（+%d）"
           % (ctr("quest_claim") - c0))
        coin0 = int(gamedata.currency().get("coin", 0))
        ck(coin0 >= 0, "领奖把金币搞成负数")
    print("   本层不打 quest_claim；引擎 claim 后 +1")

    print()
    print("⑰ 未接清单（服务端确实没有入口的 key，不能被当成已接）")
    unc = uncovered()
    print("   已接 %d 个 key / 未接 %d 个：%s" % (len(covered()), len(unc), unc))
    ck(set(unc) == {"use_exp_book"},
       "未接清单变了（新接了入口就该同步 covered()）: %s" % unc)
    for k in ("use_exp_book",):
        ck(k in unc, "%s 被错误标成已接（服务端没有这个入口）" % k)

    print()
    print("⑱ 异常隔离：坏输入不许把主流程带崩")
    ck(emit("不存在的 kind") == 0, "未知 kind 没被吞")
    ck(emit("stage_finish", stage_id=None, score=None, win=True) == 0,
       "stage_id=None 竟然打了点")
    ck(tap(None, None) == 0, "tap(None, None) 炸了")
    ck(tap("x", {"finish": "不是dict"}) == 0, "tap 坏 ctx 炸了")
    ck(emit("hero_get", base_id="不是数字") == 0, "坏 base_id 炸了")
    print("   5 种坏输入全部返回 0，无异常外泄")

    print()
    print("⑲ 落盘 + 重载（统计不能丢）")
    gamedata.flush()
    cnt_before = dict(QE._store()["c"].get(QE.period_key("p")) or {})
    gamedata._D = None
    gamedata.load()
    cnt_after = dict(QE._store()["c"].get(QE.period_key("p")) or {})
    ck(cnt_before == cnt_after, "重载后永久桶不一致")
    print("   永久桶 %d 项，重载后一致" % len(cnt_after))

    print()
    print("—— 断言 %d 条 ——" % n_assert[0])
    if fails:
        print("自检失败 %d 项：" % len(fails))
        for f in fails:
            print("   × %s" % f)
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(_selftest())
