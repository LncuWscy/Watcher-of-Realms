# -*- coding: utf-8 -*-
"""副本扫荡字段层（阶段509）—— 修「副本自动扫荡不行」。

=================================================================
【扫荡是谁在算 —— 先定清楚，否则改错地方】

  客户端的「扫荡」**不是**服务端发奖的 op，而是 **C# 后台战斗**：

      GameData/BackBattleData/BackBattleData
          CheckStageCanSweep(stageId)  -> m_SweepSlot:CheckStageCanSweep(...)
          StartBackBattle({stageId, maxTimes, autoFightUid,
                           backBattleType=BackBattleType.Sweep, ...})
              -> BackBattleManager.Instance:StartBackBattle(params)   ← C# 侧
      C# 侧（dump.cs:676105 `BackBattleManager`）
          _RunSlot / _StartSlot / EndFightBackBattle
              -> 到点回调 Lua 的 SweepSlot.OnReward / OnFinished

  也就是说：**扫荡战斗由客户端自己跑、自己结算**，服务端既不收
  「扫荡请求」，也不发「扫荡奖励」。服务端唯一的杠杆是
  **让 gating 放行** —— 而 gating 的全部输入都来自服务端下发的字段。

  这与 SRPG 秘境不同：那条是 `22419 Cmd_SRPG_Sweep_CS` 真的发给服务端
  （`srpg_dungeon.h_sweep` 已实现），是**另一套**机制，别混。

=================================================================
【gating 链 —— 逐条都是反汇编解出来的】

  ① `UI/Widgets/StageDetail` proto#66 `_RefreshSweep`：
         flag = IsStageProhibitAutoBattle(stageId) 为假
         若 flag 仍为假 再试 CheckStageCanSweep(stageId)
         m_Sweep:SetActive(flag)
     ⇒ 两条路任一放行，扫荡按钮就亮。

  ② `SweepSlot.CheckStageCanSweep`（proto#6）四个 false 出口：
         a) stageId 为空
         b) `BackBattleHelp.IsBackBattleOpen(BackBattleType.Sweep)` 为假
         c) `mtStageData:GetStageCfg(stageId)` / `GetChapterCfg(...)` 查不到
         d) `chapter.m_SweepSwitch ~= 1`
         （e) `mtItemData:AnalysisRewardStr(...)` —— 见 §四）

  ③ `BackBattleHelp.IsBackBattleOpen(Sweep)`（proto#0，Sweep 分支）：
         t = CData_CommonConfig.GetValue_ByConfig('iSweepStartTime')
         若 t > 0 且 not mtStageData:IsStagePass(t)  ->  false
     客户端原表误配为 1003012（N3-12）；离线兼容层修正为
     1002004（N2-4），仍由 IsStagePass 校验真实通关状态。

  ④ `StageData.CheckResourceStageCanSweep`（proto#242）：
         若 stageType ∈ {Exp(10), Gold(11)}：
             需要 stageData.m_iKillMonsterNum >= Σ StageWave.m_MonsterNum
         否则（非 GuadTaya）：
             需要 stageData.m_bSweepValid 为真

=================================================================
【服务端本来的漏洞 —— 就是本模块要补的两样】

  ★ 缺 1：`m_iKillMonsterNum`（CmdStageData tag13）**从来没下发过**。
      `grep -n iKillMonsterNum WOR_Offline/server/` 只在
      `h_stage_finish` 的**应答**（10606）里出现过，10602/20275 的**关卡行**
      里一个都没有。
      客户端读法（proto#242 L0048~L0052）：
          R7 = d['m_iKillMonsterNum']       -- 没发就是 nil
          if R7 < need then return false end -- nil < number 在 Lua 5.3 抛错
      ⇒ **所有 Exp/Gold 资源本的扫荡按钮恒灰**，一次都点不了。
      这不是"配置没开"，是「服务端少发一个字段」。

      修法：`stage_row_extra()` 按 `Stagewave` 配置算出该关的怪物总数并下发。
      注意是**配置真值**（Σ m_MonsterNum），不是"已杀数"——
      客户端把它当"这一关有多少怪"，用来判「有没有打过」。

  ★ 缺 2：`bSweepValid`（tag14）只在 `_stage_row` 里写死 1，
      但**只有走过 `_stage_row` 的关卡才有**。副本关（4006001 起）走的是
      `stage_extra` / raid 分支，那些行有没有这个字段取决于各自实现。
      本模块统一提供，避免"某些本能扫、某些不能"这种半残状态。

  ★ 缺 3（可选，默认不动）：`m_SweepReel` 是 Stage 表的**配置列**，
      服务端发不了也不该发 —— 它是客户端 `CData_Stage` 自己读的。
      1444/2353 行为空，能不能扫由 §四 的判断决定，不是服务端能改的。

=================================================================
【为什么不直接给 10602 加满 15 个字段】

  `CmdStageData` 有 15 个字段，其中 tag3/4/5/8/9/10/11/12 这一批
  （iFaildTime / iLowScoreTime / iAutoChallengeFightUid / iAutoFightTime /
   iAutoFightData / iGodessState / vBranchReward / iRewardedScore）都有
  各自的业务含义，**填一个假值比不填更糟**：
  例如 `iAutoChallengeFightUid` 给非 0 会让客户端认为"已有一场自动挑战在跑"，
  `iGodessState` 非 0 会点亮女神像。

  ⇒ 本模块只补「扫荡 gating 真正读的两个字段」（tag13 / tag14），
    其余一律留空（proto2 会整字段省略，客户端读到 nil 时那些分支本来也不走）。

自检：python sweep_fields.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")

# StageType 枚举（common/defines 实测：Exp=10 / Gold=11）
STAGE_TYPE_EXP = 10
STAGE_TYPE_GOLD = 11

# 扫荡 gating 只读这两个字段（CmdStageData tag13 / tag14）
TAG_KILL = 13
TAG_SWEEP_VALID = 14

_monster_cache = {"by_wave": None}
_stage_cache = {}


def _int(v, d=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return d


def monster_by_wave():
    """{waveId: 该波次怪物总数}（StageWave 表按 m_WaveId 累加 m_MonsterNum）。

    ★ 为什么是"累加"而不是"取一行"：
      StageWave 是**逐波逐怪**的明细表（50467 行），同一 m_WaveId 下有多行
      （每行一个 m_WaveIndex / m_MonsterId 组合）。客户端 proto#242 也是
      `for i = 1, #waves do sum += waves[i].m_MonsterNum end`。
      只取第一行会得到 1，而 Exp 本实际是 50 —— 差 50 倍。

    实测：1002997 -> 50（Exp 本）、1002996 -> 50（Gold 本）、1001012 -> 24。
    """
    if _monster_cache["by_wave"] is not None:
        return _monster_cache["by_wave"]
    out = {}
    try:
        import delim
        rows = delim.load_table("StageWave")["rows"]
        for r in rows:
            wid = r.get("m_WaveId")
            if wid is None:
                continue
            w = _int(wid)
            if w <= 0:
                continue
            out[w] = out.get(w, 0) + _int(r.get("m_MonsterNum"))
    except Exception as e:                              # noqa: BLE001
        print("[sweep_fields] StageWave 读表失败（将不下发 iKillMonsterNum）: %r" % (e,))
        out = {}
    _monster_cache["by_wave"] = out
    return out


def stage_cfg_row(stage_id):
    """Stage 表的一行（按 m_StageId）。取不到返回 {}。"""
    sid = _int(stage_id)
    if sid in _stage_cache:
        return _stage_cache[sid]
    row = {}
    try:
        import delim
        # 先走 cfg469（快、已索引）；没有再回退 delim 全扫
        import cfg469
        row = cfg469.stage(sid) or {}
    except Exception:                                   # noqa: BLE001
        row = {}
    if not row:
        try:
            import delim
            idx = delim.load_table("Stage")["rows"]
            for r in idx:
                if _int(r.get("m_StageId")) == sid:
                    row = r
                    break
        except Exception:                               # noqa: BLE001
            row = {}
    _stage_cache[sid] = row
    return row


def is_resource_stage(stage_id):
    """该关是不是 Exp / Gold 资源本（扫荡判据走"怪物数"而不是 bSweepValid）。"""
    t = _int(stage_cfg_row(stage_id).get("m_StageTypeId"))
    return t in (STAGE_TYPE_EXP, STAGE_TYPE_GOLD)


def kill_monster_num(stage_id):
    """该关的怪物总数（= CmdStageData.iKillMonsterNum 要发的值）。

    非资源本、或配置里查不到波次时返回 0（0 会让字段省略，
    但非资源本的判据走 bSweepValid，不吃这个值）。
    """
    row = stage_cfg_row(stage_id)
    if not row:
        return 0
    wid = _int(row.get("m_StageWaveId"))
    if wid <= 0:
        return 0
    return _int(monster_by_wave().get(wid))


def row_fields(stage_id, sweep_valid=1):
    """10602 / 20275 的一行里，扫荡 gating 需要的字段。

    返回 dict（可能为空 —— 空表示"这一关没有任何可用信息"，不是错误）：
        iKillMonsterNum  资源本的怪物总数（> 0 才写）
        bSweepValid      1 时写（写 0 会被 proto2 省略，与客户端 def.pack 一致）
    """
    out = {}
    n = kill_monster_num(stage_id)
    if n > 0:
        out["iKillMonsterNum"] = int(n)
    if int(sweep_valid or 0):
        out["bSweepValid"] = 1
    return out


def gating_report(stage_id):
    """把该关的扫荡 gating 逐条判给自己看（GM 页 / 日志用）。

    返回 {ok, reasons[], detail{}}。**只读、无副作用**。
    """
    import gamedata
    sid = _int(stage_id)
    reasons = []
    detail = {}
    ok = True

    row = stage_cfg_row(sid)
    detail["stageId"] = sid
    detail["stageTypeId"] = _int(row.get("m_StageTypeId"))
    detail["waveId"] = _int(row.get("m_StageWaveId"))
    detail["sweepReel"] = row.get("m_SweepReel")
    if not row:
        ok = False
        reasons.append("Stage 表里查不到该关")

    # ②b iSweepStartTime
    gate_stage = _sweep_start_stage()
    detail["iSweepStartTime"] = gate_stage
    if gate_stage > 0:
        passed = _int(gamedata.stage_score(gate_stage)) > 0
        detail["gateStagePassed"] = passed
        if not passed:
            ok = False
            reasons.append("未通关 iSweepStartTime 关卡 %d" % gate_stage)

    # ②d Chapter.m_SweepSwitch
    ch = _int(row.get("m_ChapterId"))
    detail["chapterId"] = ch
    sw = _chapter_sweep_switch(ch)
    detail["m_SweepSwitch"] = sw
    if ch and sw != 1:
        ok = False
        reasons.append("Chapter %d 的 m_SweepSwitch=%s（不是 1）" % (ch, sw))

    # ④ 资源本判据
    detail["isResourceStage"] = is_resource_stage(sid)
    detail["iKillMonsterNum"] = kill_monster_num(sid)
    if detail["isResourceStage"] and detail["iKillMonsterNum"] <= 0:
        ok = False
        reasons.append("资源本但算不出怪物总数（StageWave 缺行）")

    detail["stageScore"] = _int(gamedata.stage_score(sid))
    if detail["stageScore"] <= 0:
        reasons.append("本关未通关（扫荡前置通常是已通关，客户端不强制）")

    return {"ok": ok, "reasons": reasons, "detail": detail}


def _chapter_sweep_switch(chapter_id):
    """Chapter.m_SweepSwitch。查不到返回 -1（不等于 1 ⇒ 保守当"未开"）。"""
    cid = _int(chapter_id)
    if cid <= 0:
        return -1
    try:
        import delim
        for r in delim.load_table("Chapter")["rows"]:
            if _int(r.get("m_ID") or r.get("m_ChapterId")) == cid:
                return _int(r.get("m_SweepSwitch"), -1)
    except Exception:                                   # noqa: BLE001
        return -1
    return -1


SWEEP_UNLOCK_STAGE = 1002004


def _sweep_start_stage():
    """离线服采用的正确扫荡解锁关：N2-4（1002004）。"""
    return SWEEP_UNLOCK_STAGE


# ---------------------------------------------------------------- 自检
def _selftest():
    fails = []

    def chk(cond, msg, extra=""):
        if cond:
            print("   [OK] %s %s" % (msg, extra))
        else:
            print("   [!!] %s %s" % (msg, extra))
            fails.append(msg)

    print("① StageWave 累加（Config 真值）")
    by = monster_by_wave()
    chk(len(by) > 1000, "波次表行数合理", len(by))
    chk(by.get(1002997) == 50, "Exp 本波次 1002997 = 50", by.get(1002997))
    chk(by.get(1002996) == 50, "Gold 本波次 1002996 = 50", by.get(1002996))

    print()
    print("② StageType 判据：Exp=10 / Gold=11")
    # 配置实测：1002006 / 1102006
    chk(is_resource_stage(1002006), "1002006 是资源本")
    chk(is_resource_stage(1102006), "1102006 是资源本")
    chk(not is_resource_stage(1001001), "1001001（主线普通关）不是资源本")

    print()
    print("③ kill_monster_num 按配置真值给出")
    chk(kill_monster_num(1002006) == 50, "1002006 -> 50 只", kill_monster_num(1002006))
    chk(kill_monster_num(1102006) == 50, "1102006 -> 50 只", kill_monster_num(1102006))
    chk(kill_monster_num(9999999) == 0, "未知关卡 -> 0（不造假）")

    print()
    print("④ row_fields：怪物数按配置给，bSweepValid=1 恒写")
    f = row_fields(1002006)
    chk(f.get("iKillMonsterNum") == 50, "资源本带怪物数", f)
    chk(f.get("bSweepValid") == 1, "带 bSweepValid=1")
    # ★ 非资源本**也有**波次（1001001 有 8 只怪）。
    #   下发它不影响扫荡判据（proto#242 只在 Exp/Gold 分支读），
    #   所以这里断言的是「按配置真值给」，而不是「非资源本不给」。
    f2 = row_fields(1001001)
    chk(f2.get("iKillMonsterNum") == 8,
        "1001001 的怪物数也按配置给（8 只）", f2.get("iKillMonsterNum"))
    f3 = row_fields(1001001, sweep_valid=0)
    chk("bSweepValid" not in f3, "sweep_valid=0 时不写 bSweepValid", f3)
    # 真·无配置的关卡才该是空
    f4 = row_fields(99999999)
    chk("iKillMonsterNum" not in f4, "配置里没有的关卡不写怪物数", f4)

    print()
    print("⑤ gating_report 逐条给出理由（不瞎猜）")
    # gating_report 只需要 stage_score；自检用内存桩，绝不导入会加载并
    # 规范化真实 save.json 的 gamedata 模块。
    import types
    old_gamedata = sys.modules.get("gamedata")
    sys.modules["gamedata"] = types.SimpleNamespace(
        stage_score=lambda sid: 3 if _int(sid) == SWEEP_UNLOCK_STAGE else 0)
    try:
        rep = gating_report(1002006)
    finally:
        if old_gamedata is None:
            sys.modules.pop("gamedata", None)
        else:
            sys.modules["gamedata"] = old_gamedata
    print("   1002006 %s" % {k: v for k, v in rep["detail"].items()
                             if k in ("stageTypeId", "waveId", "m_SweepSwitch",
                                      "iKillMonsterNum", "isResourceStage",
                                      "iSweepStartTime", "gateStagePassed")})
    chk(rep["detail"]["m_SweepSwitch"] == 1, "章节 m_SweepSwitch=1")
    chk(rep["detail"]["iKillMonsterNum"] == 50, "怪物数正确")
    chk(rep["detail"]["iSweepStartTime"] == SWEEP_UNLOCK_STAGE,
        "门槛为 N2-4")
    chk(rep["detail"]["gateStagePassed"], "N2-4 已通关时门槛放行")
    chk(isinstance(rep["reasons"], list), "reasons 是列表")

    print()
    print("⑥ iSweepStartTime 离线修正值")
    chk(_sweep_start_stage() == 1002004, "iSweepStartTime = 1002004 (N2-4)",
        _sweep_start_stage())

    print()
    print("⑦ 编码：iKillMonsterNum 真的写进字节（tag13）")
    import proto2
    from sdp import parse_struct, T_POS
    body = proto2.enc_wrap(10602, {"vStageList": [dict({"iStageId": 1002006},
                                                       **row_fields(1002006))]})
    want = ((T_POS << 4) | 13) & 0xFF
    chk(want in bytes(body), "字节里出现 tag13 POS header 0x%02x" % want,
        "len=%d" % len(body))
    try:
        fs, used = parse_struct(body)
        chk(used == len(body), "能完整反解", "%d/%d" % (used, len(body)))
    except Exception as e:                              # noqa: BLE001
        chk(False, "反解异常", repr(e))

    print()
    if fails:
        print("自检失败 %d 项：%s" % (len(fails), fails))
        sys.exit(1)
    print("ALL PASS")


if __name__ == "__main__":
    _selftest()
