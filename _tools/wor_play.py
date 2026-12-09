# -*- coding: utf-8 -*-
"""WOR 本地私服 —— 一键启动（进主城）。

用法：
    python wor_play.py            # 起服务端 + 游戏 + 自动装补丁，常驻运行
    python wor_play.py --observe 120   # 只跑指定秒数后退出（用于回归测试）

它会：
  1. 清理旧进程
  2. 起 gsdk(443)
  3. 起 dualsrv_spawn（4000 登录 / 4015 上报 / 4106 游戏 / 9110 埋点）
  4. 等 10101 到达后 attach 游戏，装上 Lua 运行时补丁：
       - 修 TimeData 时间函数（含 GetServerTimeNextMonthFirstDay0Clock 递归根因）
       - 新档保留原生新手引导，老档屏蔽重复引导
  5. 常驻；Ctrl+C 退出并清理

前置（服务端侧已固化，无需手工操作）：
  - WOR_RL102_MODE=V2   : Cmd_Role_Init_SC 用权威 spec + 外层 SBeg(0)/SEnd(0)
  - Push_ServerTime(20223) 抢在 Role_Init_SC 之前推送（毫秒）
  - 10603 StartChallenge **正常应答**（阶段463 起战斗已闭环：能进、能掉血、能结算、能退回主城）
  - 业务 SC 按「请求 id+1」用真实结构应答
  - 阶段469：关卡范围/星级条件/物品名称图标/商店 全部改用客户端真实配置表
      · 主线 11 章 152 关（配置表读出，不再硬编码 3 章）
      · 背包/邮件/任务奖励用真实 itemId（1=金币 2=指挥官经验 3=体力 4=钻石 5=英雄经验药水）
      · 商店在售 626 件（CData_Shop）
      数据源：D:\\WOR_Offline\\server\\cfg469.json（导出流程见
      _docs/阶段469_真配置表与关卡链打通.md）
"""
import io
import json
import os
import re
import signal
import subprocess
import sys
import time

sys.stdout.reconfigure(encoding="utf-8")

TOOLS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TOOLS)

# 包根按 __file__ 推，不写死 D:\Yx\WOR（否则搬到别人机器就全线静默崩）
import _portroot
DOCS = _portroot.DOCS
ROOT = _portroot.ROOT

# playable139 profile
os.environ["WOR_SAVE_PATH"] = os.path.join(ROOT, "saves", "save.json")


def legacy_network_probes_enabled():
    """The stage 86/168 hooks contain RVAs that are valid only for 1.6.39."""
    assembly = os.path.join(ROOT, "GameAssembly.dll")
    try:
        return os.path.getsize(assembly) < 95_000_000
    except OSError:
        return False


def _save_path():
    return os.environ["WOR_SAVE_PATH"]


GUIDE_STEP = 999999      # 与 _gm/gm_initial 的 GUIDE_STEP 同值：这类引导已整体完成


def allow_tutorial():
    """要不要跑客户端原生新手教程。默认**不跑**。

    ★ [2026-12-07 客户实测 ★ 卡 64% 的真正共同点]
      客户「进不去，卡在『正在为您构建泰亚魔幻大陆 64%』」，
      并且：**旧存档不行；把存档剪切走（= 全新档）也不行**。
      两条路唯一的共同点就是 —— **原生教程是开着的**：
        · 全新档：没有存档 ⇒ 这里返回 True ⇒ 客户端 GameGuide 全程接管开场剧情；
        · 旧版本存档：里面就写着 tutorial_enabled=true ⇒ 同样 True。
      而客户端 GameGuide 必须跟服务端的 mGuide / 新手关一步步对上，
      任何一处不齐就停在那条加载条上 —— 不报错、不重连，
      只有服务端日志能看出客户端在反复重发 10101。
      我们自己机器的存档早就「跳过新手引导」了（guides 写满 + tutorial_enabled=false），
      所以本地一直复现不到 —— 这也是为什么这个问题一上线才炸。
    要恢复原生教程：设 WOR_ALLOW_TUTORIAL=1（此时退回原来的指纹判断）。
    """
    return str(os.environ.get("WOR_ALLOW_TUTORIAL") or "") == "1"


def all_guide_rows():
    """0..511 类引导一次性标成「已完成」——与 GM 面板「跳过新手引导」同一份数据。"""
    return {str(i): {"iMissionOrLevel": GUIDE_STEP, "iVersion": 999,
                     "iStep": GUIDE_STEP, "mInfo": []} for i in range(512)}


def disable_tutorial_in_save(path):
    """把存档里的原生教程关掉（= GM「跳过新手引导」的离线版）。

    只动教程/引导四个标记，英雄、货币、关卡、道具一律不碰。
    返回 (是否改动, 说明)。存档不存在时按「全新档」建一份最小档再写标记。
    """
    if os.environ.get("WOR_SKIP_TUTORIAL_SAVE") == "0":
        return False, "已被 WOR_SKIP_TUTORIAL_SAVE=0 关掉"
    try:
        doc = {}
        if os.path.exists(path):
            with io.open(path, encoding="utf-8-sig") as fh:
                doc = json.load(fh)
            if not isinstance(doc, dict):
                doc = {}
        player = doc.get("player")
        if not isinstance(player, dict):
            player = {}
        guides = player.get("guides")
        changed = (player.get("tutorial_enabled") is not False
                   or player.get("guideDisabled") is not True
                   or player.get("skip_stage1") is not True
                   or player.get("tutorial_mode") is not False
                   or not isinstance(guides, dict)
                   or len(guides) < 512)
        if not changed:
            return False, "已经是关闭状态"
        player["guides"] = all_guide_rows()
        player["guideDisabled"] = True
        player["skip_stage1"] = True
        player["tutorial_enabled"] = False
        player["tutorial_mode"] = False
        doc.setdefault("version", 1)
        doc["player"] = player
        directory = os.path.dirname(os.path.abspath(path))
        if directory:
            os.makedirs(directory, exist_ok=True)
        tmp = "%s.tutorial-%d" % (path, os.getpid())
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(doc, fh, ensure_ascii=False)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
        return True, "已写满引导并关闭教程"
    except Exception as exc:  # noqa: BLE001
        return False, "写入失败：%r" % (exc,)


def tutorial_mode_for_save(path=None):
    """当前存档要不要跑客户端原生新手教程。

    默认一律**不要**（原因见 allow_tutorial 的长注释）。关门的同时把存档改成
    「引导全完成」，客户端就不会再拉起 GameGuide，服务端也不必下发 mGuide。
    要原生教程：WOR_ALLOW_TUTORIAL=1，此时走下面的旧指纹判断。
    """
    path = path or _save_path()
    if not allow_tutorial():
        changed, why = disable_tutorial_in_save(path)
        if changed:
            print("    [教程] 原生新手教程已关闭，引导记录写满（%s）"
                  % why, flush=True)
            print("           要恢复原生教程：环境变量 WOR_ALLOW_TUTORIAL=1", flush=True)
        return False
    if not os.path.exists(path):
        return True
    try:
        with io.open(path, encoding="utf-8") as fh:
            saved = json.load(fh)
        player = saved.get("player") or {}
        if not player:
            return True
        if "tutorial_enabled" in player:
            return bool(player.get("tutorial_enabled"))
        stages = player.get("stages")
        heroes = player.get("heroes")
        post_stage1 = (
            int(player.get("official_starter_v1") or 0) == 1
            and player.get("tutorial_mode") is False
            and player.get("skip_stage1") is False
            and isinstance(stages, dict)
            and len(stages) == 1
            and int(stages.get("1001001", 0) or 0) >= 3
            and isinstance(heroes, list)
            and len(heroes) == 1
            and isinstance(heroes[0], dict)
            and int(heroes[0].get("iBaseId") or 0) == 2001
            and int(heroes[0].get("iLevel") or 0) == 1
            and int(heroes[0].get("iStarLevel") or 0) == 3
        )
        if post_stage1:
            return True
        return False
    except Exception as exc:  # noqa: BLE001
        print("    !! 存档教程状态读取失败，按老档保护处理：%r" % (exc,))
        return False

KILL_GAME = (
    "Get-CimInstance Win32_Process -Filter \"Name='Watcher of Realms.exe'\" | "
    "Where-Object {$_.ExecutablePath -and $_.ExecutablePath -ieq '"
    + os.path.join(ROOT, "Watcher of Realms.exe").replace("'", "''")
    + "'} | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
)
KILL_GS = (
    "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
    "Where-Object {$_.CommandLine -like '*gsdk_srv.py*'} | "
    "ForEach-Object { $_.ProcessId } | ForEach-Object { Stop-Process -Id $_ -Force }"
)


def ps(cmd):
    subprocess.run(["powershell", "-NoProfile", "-Command", cmd],
                   capture_output=True, encoding="utf-8", errors="replace")


def client_process_path(pid):
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD,
                                                wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x1000, False, int(pid))
    if not handle:
        return None
    try:
        path = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(path))
        return path.value if kernel.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size)) else None
    finally:
        kernel.CloseHandle(handle)


def select_owned_client(processes):
    expected = os.path.normcase(os.path.abspath(os.path.join(ROOT, "Watcher of Realms.exe")))
    for process in processes:
        if (process.name or "").lower() != "watcher of realms.exe":
            continue
        path = client_process_path(process.pid)
        if path and os.path.normcase(os.path.abspath(path)) == expected:
            return process
    return None


def apply_lottery_shim(script, tries=20, gap=3.0):
    """把召唤卡池补丁打进客户端（轮询重试，因为要等主城/活动数据就位）。

    返回一句话状态（也写进启动横幅）：
      ok(t+N) ...  打上了，N 秒后一次成功
      off          被 WOR_LOTTERY_SHIM=0 关掉
      timeout      尝试 tries 次都没等到有效结果

    ★ 阶段482 起**默认就是 off**：卡池由服务端 50001/50002 真正供给
    （blob 外框 + sdp.unpack 参数顺序都修对了，实机 4 个池全在、Flog 不再报
    「没有卡池」）。这个补丁只当回退手段：`WOR_LOTTERY_SHIM=1` 显式打开。
    """
    if os.environ.get("WOR_LOTTERY_SHIM", "0") == "0":
        return "off(默认，卡池走服务端活动链路)"
    try:
        from lottery_shim import LUA as SHIM
    except Exception as e:  # noqa: BLE001
        return "load-fail %r" % (e,)
    for i in range(max(1, tries)):
        try:
            script.exports_sync.set312(SHIM)
        except Exception as e:  # noqa: BLE001
            return "set-fail %r" % (e,)
        time.sleep(0.6)
        try:
            g = json.loads(script.exports_sync.get312())
        except Exception:  # noqa: BLE001
            g = {}
        res = g.get("result") or {}
        hx = res.get("hex") or ""
        out = bytes.fromhex(hx).decode("utf-8", "replace") if hx else ""
        if "patched=ok" in out and "pool2=OK" in out:
            return "ok(t+%ds) %s" % (int(i * (gap + 0.6)), out.replace("\n", " ")[:150])
        time.sleep(gap)
    return "timeout"


def apply_lottery_order_patch(script, tries=20, gap=1.0):
    """Put the beginner pool in the fixed second tab used by the N1-9 guide."""
    try:
        import lottery_order_patch
        lua = lottery_order_patch.build()
    except Exception as e:  # noqa: BLE001
        return "load-fail %r" % (e,)
    last = "-"
    for i in range(max(1, tries)):
        try:
            script.exports_sync.set312(lua)
        except Exception as e:  # noqa: BLE001
            return "set-fail %r" % (e,)
        time.sleep(0.25)
        try:
            g = json.loads(script.exports_sync.get312())
        except Exception:  # noqa: BLE001
            g = {}
        res = g.get("result") or {}
        hx = res.get("hex") or ""
        out = bytes.fromhex(hx).decode("utf-8", "replace") if hx else ""
        last = out.replace("\n", " ")[:240] or last
        if "state=patched" in out:
            return "ok(t+%.1fs) %s" % (i * (gap + 0.25), last)
        time.sleep(gap)
    return "timeout(%s)" % last


def apply_author_mark(script, tries=8, gap=1.5):
    """在游戏右上角打上作者署名（龙龙电玩）。

    返回一句话状态（也写进启动横幅）：
      ok(t+N) ...  打上了
      off          被 WOR_AUTHOR_MARK=0 关掉
      timeout      尝试 tries 次都没落地

    为什么重试：注入时客户端可能还停在 CG / 加载页，场景里一个 Text 都没有，
    此时偷不到 font；等主城起来再试一次就成了。已存在时重复调用只刷新文案。
    """
    if os.environ.get("WOR_AUTHOR_MARK", "0") != "1":
        return "off(WOR_AUTHOR_MARK!=1)"
    try:
        from author_mark import LUA as MARK
    except Exception as e:  # noqa: BLE001
        return "load-fail %r" % (e,)
    last = "-"
    for i in range(max(1, tries)):
        try:
            script.exports_sync.set312(MARK)
        except Exception as e:  # noqa: BLE001
            return "set-fail %r" % (e,)
        time.sleep(0.6)
        try:
            g = json.loads(script.exports_sync.get312())
        except Exception:  # noqa: BLE001
            g = {}
        res = g.get("result") or {}
        hx = res.get("hex") or ""
        out = bytes.fromhex(hx).decode("utf-8", "replace") if hx else ""
        last = out.replace("\n", " ")[:120] or last
        if "state=created" in out or "state=exists" in out:
            return "ok(t+%ds) %s" % (int(i * (gap + 0.6)), last)
        time.sleep(gap)
    return "timeout(%s)" % last


def apply_title_layout(script, tries=70, gap=0.5):
    """Wait for the first-stage title and separate its two overlapping lines."""
    try:
        from title_layout_patch import LUA
    except Exception as e:  # noqa: BLE001
        return "load-fail %r" % (e,)
    last = "-"
    for i in range(max(1, tries)):
        try:
            script.exports_sync.set312(LUA)
        except Exception as e:  # noqa: BLE001
            return "set-fail %r" % (e,)
        time.sleep(0.15)
        try:
            g = json.loads(script.exports_sync.get312())
        except Exception:  # noqa: BLE001
            g = {}
        res = g.get("result") or {}
        hx = res.get("hex") or ""
        out = bytes.fromhex(hx).decode("utf-8", "replace") if hx else ""
        last = out.replace("\n", " ")[:240] or last
        if "state=fixed" in out or "state=clean" in out or "state=already" in out:
            return "ok(t+%.1fs) %s" % (i * (gap + 0.15), last)
        time.sleep(gap)
    return "timeout(%s)" % last


def apply_dwarf_shop(script, tries=20, gap=2.0):
    """Optionally install the regular-Shop visibility compatibility experiment.

    The large stage366 patch is evaluated once immediately after 10101.  At
    that point Service_Shop_Product is not guaranteed to be loadable, so a
    swallowed require failure used to leave every normal shelf empty for the
    whole session.  This is deliberately disabled by default because
    BlackMarket has a different data model.
    """
    try:
        import dwarf_shop_patch
    except Exception as e:  # noqa: BLE001
        return "load-fail %r" % (e,)
    if not dwarf_shop_patch.enabled():
        return "off(WOR_DWARF_SHOP_PATCH=0)"
    last = "-"
    for i in range(max(1, tries)):
        try:
            script.exports_sync.set312(dwarf_shop_patch.LUA)
        except Exception as e:  # noqa: BLE001
            return "set-fail %r" % (e,)
        time.sleep(0.6)
        try:
            g = json.loads(script.exports_sync.get312())
        except Exception:  # noqa: BLE001
            g = {}
        res = g.get("result") or {}
        hx = res.get("hex") or ""
        out = bytes.fromhex(hx).decode("utf-8", "replace") if hx else ""
        last = out.replace("\n", " ")[:200] or last
        if "patched=ok" in out or "already=ok" in out:
            return "ok(t+%ds) %s" % (int(i * (gap + 0.6)), last)
        time.sleep(gap)
    return "timeout(%s)" % last


def apply_equip_fx_off(script, tries=8, gap=1.5):
    """阶段506：关掉装备边框的**粒子特效**（保留品质颜色）。

    为什么是客户端侧：粒子来自 `ItemQuality.m_QualityEffect`，客户端自己读
    （`EquipUIHelper` proto#4）。而边框**颜色**走另一条链
    （`c_Frame = "common_Image_Depot_110" .. quality`），所以把
    `SetEquipFrameEffect` 换成 no-op 只掉粒子、不掉颜色。

    实测：六档迁移后有 244/609 件带 `fx_ui_farme_*`（迁移前 0/609）。
    每个特效 = 5×ParticleSystem + 5×Material + 8×CanvasRenderer，
    卡片每次重建都要 Destroy+实例化 —— 这就是「切一个部位卡一下」的来源。
    """
    try:
        import equip_fx_patch
    except Exception as e:                              # noqa: BLE001
        return "load-fail %r" % (e,)
    if not equip_fx_patch.enabled():
        return "off(WOR_EQUIP_FX=0)"
    last = "-"
    for i in range(max(1, tries)):
        try:
            script.exports_sync.set312(equip_fx_patch.LUA)
        except Exception as e:                          # noqa: BLE001
            return "set-fail %r" % (e,)
        time.sleep(0.6)
        try:
            g = json.loads(script.exports_sync.get312())
        except Exception:                               # noqa: BLE001
            g = {}
        res = g.get("result") or {}
        hx = res.get("hex") or ""
        out = bytes.fromhex(hx).decode("utf-8", "replace") if hx else ""
        last = out.replace("\n", " ")[:200] or last
        if "patched=" in out or "already" in out:
            return "ok(t+%ds) %s" % (int(i * (gap + 0.6)), last)
        time.sleep(gap)
    return "timeout(%s)" % last


def apply_equip_gem_patch(script, tries=8, gap=1.0):
    """Enable the permanent-crystal toggle for offline equipment qualities."""
    try:
        import equip_gem_patch
    except Exception as e:                              # noqa: BLE001
        return "load-fail %r" % (e,)
    if not equip_gem_patch.enabled():
        return "off(WOR_EQUIP_GEM_PATCH=0)"
    last = "-"
    for i in range(max(1, tries)):
        try:
            script.exports_sync.set312(equip_gem_patch.LUA)
        except Exception as e:                          # noqa: BLE001
            return "set-fail %r" % (e,)
        time.sleep(0.4)
        try:
            result = json.loads(script.exports_sync.get312()).get("result") or {}
            raw = bytes.fromhex(result.get("hex") or "").decode("utf-8", "replace")
        except Exception:                               # noqa: BLE001
            raw = ""
        last = raw.replace("\n", " ")[:200] or last
        if "patched=IsEquipCanUseGem" in raw or "state=already" in raw:
            return "ok(t+%.1fs) %s" % (i * (gap + 0.4), last)
        time.sleep(gap)
    return "timeout(%s)" % last


def apply_expedition_quick_select_patch(script, tries=8, gap=0.5):
    """Expose destroyable molten-rock slab levels in the native fast selector."""
    try:
        import expedition_quick_select_patch
    except Exception as e:                              # noqa: BLE001
        return "load-fail %r" % (e,)
    if not expedition_quick_select_patch.enabled():
        return "off(WOR_EXPEDITION_QUICK_SELECT_PATCH=0)"
    last = "-"
    for i in range(max(1, tries)):
        try:
            script.exports_sync.set312(expedition_quick_select_patch.LUA)
            time.sleep(0.3)
            result = json.loads(script.exports_sync.get312()).get("result") or {}
            raw = bytes.fromhex(result.get("hex") or "").decode("utf-8", "replace")
        except Exception as e:                          # noqa: BLE001
            raw = ""
            last = repr(e)
        if raw:
            last = raw.replace("\n", " ")[:200]
        if "patched=kind2-destroyable-levels" in raw or "state=already" in raw:
            return "ok(t+%.1fs) %s" % (i * (gap + 0.3), last)
        time.sleep(gap)
    return "timeout(%s)" % last


def apply_hero_dismiss_patch(script, tries=8, gap=0.5):
    """The activity switch alone does not bypass SellHeroButtonLimit."""
    import hero_dismiss_patch
    last = '-'
    for i in range(max(1, tries)):
        try:
            script.exports_sync.set312(hero_dismiss_patch.LUA)
            time.sleep(0.3)
            result = json.loads(script.exports_sync.get312()).get('result') or {}
            raw = bytes.fromhex(result.get('hex') or '').decode('utf-8', 'replace')
        except Exception as exc:                        # noqa: BLE001
            raw = ''
            last = repr(exc)
        last = raw.replace('\n', ' ')[:200] or last
        if 'patched=hero-dismiss-open' in raw or 'state=already' in raw:
            return 'ok(t+%.1fs) %s' % (i * (gap + 0.3), last)
        time.sleep(gap)
    return 'timeout(%s)' % last


def apply_artifact_free(script, tries=8, gap=1.5):
    """阶段508：注入「神器强化免费」的客户端闸门补丁。

    返回一句话状态：
      ok(t+N) ...  打上了
      off          被 WOR_FREE_ARTIFACT=0 关掉（整服回收费形态）
      timeout      尝试 tries 次都没落地

    为什么要重试：`mtItemData()` 在 CG 阶段可能还没建好对象
    （与 `apply_author_mark` / `apply_free_entry` 同一个理由）。

    ★ 为什么和服务端 `artifact_free.py` 分开：
      服务端那份管「扣不扣」，这份管「客户端让不让点」——
      `Panel_Equip_Artifact_Enhanced` proto#24 的 L985 会先查
      `GetItemNumById(iId) < iNum`，不够就弹「材料不足」直接 return，
      根本不会发 21853。少一半的表现就是「按钮能点，一点弹材料不足」。
    """
    try:
        import artifact_free_patch
    except Exception as e:                              # noqa: BLE001
        return "load-fail %r" % (e,)
    if not artifact_free_patch.enabled():
        return "off(WOR_FREE_ARTIFACT=0)"
    last = "-"
    for i in range(max(1, tries)):
        try:
            script.exports_sync.set312(artifact_free_patch.LUA)
        except Exception as e:                          # noqa: BLE001
            return "set-fail %r" % (e,)
        time.sleep(0.6)
        try:
            g = json.loads(script.exports_sync.get312())
        except Exception:                               # noqa: BLE001
            g = {}
        res = g.get("result") or {}
        hx = res.get("hex") or ""
        out = bytes.fromhex(hx).decode("utf-8", "replace") if hx else ""
        last = out.replace(chr(10), " ")[:200] or last
        if "patched=" in out or "already" in out:
            return "ok(t+%ds) %s" % (int(i * (gap + 0.6)), last)
        time.sleep(gap)
    return "timeout(%s)" % last


def apply_free_entry(script, tries=10, gap=2.0):
    """阶段501：注入「进本不收费」的客户端闸门补丁。

    返回一句话状态（也写进启动横幅）：
      ok(t+N) ...  打上了
      off          被 WOR_FREE_ENTRY=0 关掉（整服回收费形态）
      timeout      尝试 tries 次都没落地

    ★ 为什么要重试：`mtPlayerData()` 这类访问器在 CG 阶段可能还没建好对象。
      和 `apply_author_mark` 同一个理由（那边注释写得更细）。
    ★ 为什么和 `free_entry.py` 分开：服务端那份管「扣不扣」，这份管「客户端让不让点」。
      两边开关同名（WOR_FREE_ENTRY），一起关才是真的回到官方形态。
    """
    try:
        import free_entry_patch
    except Exception as e:  # noqa: BLE001
        return "load-fail %r" % (e,)
    if not free_entry_patch.enabled():
        return "off(WOR_FREE_ENTRY=0)"
    last = "-"
    for i in range(max(1, tries)):
        try:
            script.exports_sync.set312(free_entry_patch.LUA)
        except Exception as e:  # noqa: BLE001
            return "set-fail %r" % (e,)
        time.sleep(0.6)
        try:
            g = json.loads(script.exports_sync.get312())
        except Exception:  # noqa: BLE001
            g = {}
        res = g.get("result") or {}
        hx = res.get("hex") or ""
        out = bytes.fromhex(hx).decode("utf-8", "replace") if hx else ""
        last = out.replace("\n", " ")[:200] or last
        # 判据：体力/票据入口里至少三条落地。D(UseAndBuyEnergy)刻意保留原函数，
        # 否则顶栏体力「+」号会被吞掉，点了没有任何反应。
        if out.count("=ok") >= 3 and "fatal" not in out:
            return "ok(t+%ds) %s" % (int(i * (gap + 0.6)), last)
        time.sleep(gap)
    return "timeout(%s)" % last


def main():
    observe = 0
    args = sys.argv[1:]
    if "--observe" in args:
        try:
            observe = int(args[args.index("--observe") + 1])
        except Exception:
            observe = 120

    # ★ 最外层提权兜底（2026-10-23）：
    #   这个私服必须在管理员下跑（改 hosts / 导证书 / 占 443 / 注入客户端）。
    #   以前靠「用户记得右键」和「exe 清单里写 requireAdministrator」，
    #   但对方手上常是旧包（asInvoker 版），双击不弹 UAC → 直接 PermissionError。
    #   所以在这里就地重开：不是管理员就请求 UAC，成功则本进程立刻退出。
    #   netfix.ensure() 里还有一层，两处都留着 —— 入口不同（启动器 / cmd / 手工跑）时都能兜住。
    try:
        import netfix
        if netfix.is_elevated_child():
            pass                                    # 已经是被提权拉起的那份，继续
        elif not netfix.is_admin():
            print("[0/6] 当前不是管理员，正在请求提权（会弹 UAC，请点「是」）...")
            if netfix.elevate():
                print("      已在新窗口以管理员身份启动，本窗口可以关掉。")
                return 0
            print("      !! 没拿到管理员权限，继续尝试（多半会失败）...")
    except Exception as e:  # noqa: BLE001
        print("      （提权检查失败：%r，继续尝试）" % (e,))

    from stage366 import patch_with_shop_state

    tutorial_mode = tutorial_mode_for_save()
    tutorial_flag = ("_G.__WOR_ENABLE_TUTORIAL = true\n" if tutorial_mode else
                     "_G.__WOR_ENABLE_TUTORIAL = false\n")

    # 首次运行：把运行期要写的目录建好（别人机器上包里可能没这些空目录）
    _portroot.ensure_dirs()

    # [★ 0/6 网络重定向闸门] 必须在**任何东西启动之前**：
    #   2026-10-20 事故的根因就是 hosts 里 13 条 WOR 域名被注释 + 注册表指着官方 IP，
    #   于是端口全 LISTEN、客户端却连了 54.176.187.52，官方回「地区不提供服务」。
    #   这一步修不好就直接中止（别让用户对着一个「启动成功了但不能玩」的窗口发呆）。
    #
    #   ★ 2026-10-23：权限不够时 netfix 会**自己重新请求 UAC**，成功后抛 _Elevated。
    #     那时本进程要安静退出（提权后的那份已经把活接过去了），不能报成失败。
    print("[0/6] 网络重定向体检 ...")
    try:
        import netfix
        netfix.ensure()
    except Exception as e:  # noqa: BLE001
        # 先判「是不是已经提权交接了」——这种不是失败
        try:
            import netfix as _nf
            if isinstance(e, _nf._Elevated):
                print("    [netfix] 已在新窗口以管理员身份继续，本进程退出。")
                return 0
        except Exception:  # noqa: BLE001
            pass

        print("    !! 重定向修不好，中止：%r" % (e,))
        # 退出前把「下一步该做什么」说死：对方机器上只看这一屏，别让他去猜。
        try:
            import netfix as _nf
            if not _nf.is_admin():
                print("    !! 现在不是管理员：关掉窗口，右键 启动游戏.cmd / WORServer.exe")
                print("       → 选「以管理员身份运行」，会弹 UAC 点「是」。")
            else:
                print("    !! 已是管理员仍写不进 hosts：关掉安全软件/火绒的「hosts 保护」后重试。")
        except Exception:  # noqa: BLE001
            pass
        print("    !! 手工修：python netfix.py --apply")
        return 2

    # [★ 0.5/6 证书信任闸门]
    #   开发机当年手工导过一次 gsdk.crt，所以本机一直好使；打包给别人时
    #   包里没有任何一步会导它。不导的后果不是「报个证书错误」——
    #   客户端 TLS 握手失败会卡在登录前，表现和「地区不提供服务」一模一样。
    #   gsdk_srv 自己只放 CurrentUser\My（供 http.server 取用），那不是信任链。
    print("[0.5/6] 证书信任体检 ...")
    try:
        import certfix
        certfix.ensure()
    except Exception as e:  # noqa: BLE001
        print("    !! 证书装不进受信任根，中止：%r" % (e,))
        print("    !! 手工修：以管理员身份运行 python certfix.py")
        return 3

    print("[1/6] 清理旧进程 ...")
    ps(KILL_GAME)
    ps(KILL_GS)
    time.sleep(1.0)

    # One-time data repair for the old 21863 bug. Run only after the old
    # service tree is gone so its in-memory save cannot overwrite the repair.
    print("[1.5/6] 检查神器误抽存档修复 ...")
    try:
        import artifact_save_repair
        repair = artifact_save_repair.apply(_save_path(), DOCS)
        if repair.get("status") == "applied":
            print("    已删除 40 件异常神器，6057=%d，备份=%s"
                  % (repair["item_6057_after"], repair["backup"]))
        elif repair.get("status") == "already_applied":
            print("    一次性修复已应用")
        else:
            print("    无需修复（%s）" % repair.get("reason", repair.get("status")))
    except Exception as e:  # noqa: BLE001
        print("    !! 神器存档修复失败，中止启动：%r" % (e,))
        return 4

    print("[2/6] 启动 gsdk(443) ...")
    go = os.path.join(DOCS, "gsdk_play.out")
    if os.path.exists(go):
        try:
            os.remove(go)
        except Exception:
            pass
    e0 = dict(os.environ)
    e0["PYTHONUNBUFFERED"] = "1"
    gs = subprocess.Popen([sys.executable, "-u", "gsdk_srv.py", "443"], cwd=TOOLS, env=e0,
                          stdout=open(go, "w", encoding="utf-8", errors="replace"),
                          stderr=subprocess.STDOUT)
    time.sleep(2.0)

    print("[3/6] 启动游戏服务端 + 客户端 ...")
    log = os.path.join(DOCS, "play.log")
    env = dict(os.environ)
    legacy_probes = "1" if legacy_network_probes_enabled() else "0"
    env.update({
        "WOR_MINIMAL": "1", "WOR_BULLETIN": "nul",
        "WOR_REPLY_ONLY": "1,7,5",  # Auth, empty bulletin, CheckUpgrade
        "WOR_PROBE55": "1",         # bypass the unstable bulletin renderer
        "WOR_CU_SEXT_MODE": "none", # 1.6.46 native minimal Pack omits sExt
        "WOR_RETRY_NUM": "0",       # omitted by the native minimal Pack
        "WOR_MODE": "2",            # 1.6.46 client-native minimal Auth_SC
        "WOR_PROBE86": legacy_probes, "WOR_PROBE86_FIX": legacy_probes,
        "WOR_PROBE168": legacy_probes,
        "WOR_BULLETIN_DELAY": "1.2", "WOR_CU_SEXT": "1",
        "WOR_RL102_MODE": "V2", "WOR_PUSH_SERVERTIME": "1",
        "WOR_ACCINFO_MODE": "empty", "PYTHONUNBUFFERED": "1",
        # mGuide 负责跨重登恢复后续战斗引导；每个 map value 已独立闭合。
        # mGuide 只在**跑原生教程**时才发；教程关着就别发 ——
        #   阶段471 的实测结论是「补 mGuide 会让 Role_Init 走异常分支卡加载 64%」，
        #   客户这次崩在同一个位置（见 2026-12-07 的 dmp 分析）。
        "WOR_RI_MGUIDE": ("1" if allow_tutorial() else "0"),
        # ↓ 阶段469：把「验收时用的那一组」固化成默认，免得手启的形态和验过的形态不一致。
        #   这三个本身就有相同的默认值，显式写出来只是让配置唯一、便于排查。
        "WOR_TEAM_SIZE": "2",        # 编队位
        "WOR_GAME_AUTOFRAME": "1",   # 4106 帧格式自适应（明文/密文混用）
        # ↓ 阶段479：召唤系统。stLottery 的三档——safe/empty/full/0（见阶段479 文档 §4）。
        #   safe = 只发「有实机直接证据」的那几个字段（保底计数就在其中）。
        #   万一卡登录：把这一行改成 "0"，登录路径就回到阶段478 的形态。
        "WOR_RI_LOTTERY": "safe",
        # ↓ 阶段482：卡池现在由服务端 50001/50002 真正供给（blob 外框 + unpack 顺序都修对了），
        #   实测不装客户端补丁也能拿到 4 个池、Flog 不再报「没有卡池」。
        #   所以 shim 关掉，走正规链路；真出问题再把它设成 "1" 当回退。
        "WOR_LOTTERY_SHIM": "0",
    })

    # Keep legacy login settings separate from the 1.6.46 experiment.
    env.update({'WOR_MODE': '3', 'WOR_BULLETIN': 'one', 'WOR_PROBE55': '0', 'WOR_REPLY_ONLY': '', 'WOR_CU_SEXT_MODE': 'struct', 'WOR_RETRY_NUM': '3', 'WOR_PROBE86': '1', 'WOR_PROBE86_FIX': '1', 'WOR_PROBE168': '1'})
    p = subprocess.Popen([sys.executable, "-u", "dualsrv_spawn.py"], cwd=TOOLS, env=env,
                         stdout=open(log, "w", encoding="utf-8", errors="replace"),
                         stderr=subprocess.STDOUT)

    # ---- 启动横幅：把「现在开的是什么形态」写清楚，出问题时有据可查 ----
    try:
        sys.path.insert(0, _portroot.SERVER)
        import cfg469 as _cfg
        _ids = _cfg.stage_ids()
        print("    配置表   : %d 张  (%s)" % (len(_cfg.tables()), _cfg.CFG))
        print("    主线     : %d 章 %d 关  (%s .. %s)"
              % (len(_cfg.chapters()), len(_ids), _ids[0], _ids[-1]))
        try:
            import shop469 as _shop
            print("    商店     : 在售 %d 件" % _shop.product_num())
        except Exception:  # noqa: BLE001
            pass
        _save = _save_path()
        print("    存档     : %s  %s"
              % (_save, "(已存在，会接着玩)" if os.path.exists(_save) else "(将新建)"))
        print("    新手流程 : %s" % ("新档，启用原生开场" if tutorial_mode else
                                  "老档，跳过重复教程"))
    except Exception as e:  # noqa: BLE001
        print("    （配置表摘要读取失败：%r）" % (e,))

    print("[4/6] 等待客户端握手 (op=10101) ...")
    t0 = time.time()
    ready = False
    while time.time() - t0 < 120:
        time.sleep(0.4)
        try:
            txt = io.open(log, encoding="utf-8", errors="replace").read()
        except Exception:
            continue
        if "op=10101" in txt:
            ready = True
            break
        if "目标进程已退出" in txt:
            print("    客户端已退出，中止")
            break
    print("    10101:", ready)

    session = None
    if ready:
        try:
            import frida
            dev = frida.get_local_device()
            target = select_owned_client(dev.enumerate_processes())
            if target:
                print("    附着 pid=%d" % target.pid)
                session = dev.attach(target.pid)
                src = io.open(os.path.join(TOOLS, "probe_stage312.js"),
                              encoding="utf-8").read()
                script = session.create_script(src)
                script.load()
                script.exports_sync.attach312()
                script.exports_sync.arm312()
                script.exports_sync.set312(tutorial_flag + patch_with_shop_state())
                # 等补丁落地
                for _ in range(60):
                    time.sleep(0.4)
                    g = json.loads(script.exports_sync.get312())
                    res = g.get("result") or {}
                    if res.get("loadRc") == 0:
                        break
                print("    Lua 补丁已注入")
                # Official N1-1 uses two Text objects for its opening title.
                # This build positions their rectangles on top of each other;
                # only move the subtitle when their actual bounds overlap.
                print("    修复开场标题排版...", apply_title_layout(script))
                # [署名] 右上角常驻「作者 · 龙龙电玩」。纯 UI 对象，不碰业务逻辑；
                #   换场景不掉（Canvas 走 DontDestroyOnLoad）。见 author_mark.py 文件头。
                print("    注入作者署名...", apply_author_mark(script))
                # [普通商城兼容实验] 不属于矮人商会 BlackMarket，默认关闭。
                print("    普通商城显示兼容实验...", apply_dwarf_shop(script))
                # [阶段479b] 召唤面板的卡池补丁：必须在**主城+活动数据就位之后**再打，
                #   所以这里轮询重试（每次 set312 = 在游戏线程跑一遍 Lua）。
                #   为什么要它、什么时候能删：见 lottery_shim.py 的文件头。
                print("    注入召唤卡池补丁...", apply_lottery_shim(script))
                # N1-9 的原生教程固定点击第二个可见页签。活动包的数组顺序不会
                # 影响客户端排序，因此只交换新手池和当天蓝池 UI 对象的 m_Order。
                print("    调整新手召唤页签...", apply_lottery_order_patch(script))
                # [阶段501] 进本不收费：客户端侧的体力/钥匙/票/次数闸门。
                #   服务端 free_entry.py 管「扣不扣」，这里管「让不让点」——
                #   少一半表现就是「按钮灰着、点了没反应」。两边开关同名 WOR_FREE_ENTRY。
                print("    注入免付费进本补丁...", apply_free_entry(script))
                # [阶段506] 装备边框粒子特效关掉（保留颜色）。
                #   六档迁移后 244/609 件带上 fx_ui_farme_* 粒子，
                #   每次切装备都要 Destroy+重建 → 卡顿。开关 WOR_EQUIP_FX=0 回退。
                print("    注入装备特效关闭...", apply_equip_fx_off(script))
                # 永固晶核：原客户端只允许红/神话品质，离线服的橙装会让复选框
                # 直接置灰，网络请求尚未发出。只放宽这一个客户端资格判断。
                print("    注入永固晶核选择修复...", apply_equip_gem_patch(script))
                # [阶段508] 神器强化免费（客户端侧）。
                #   服务端 artifact_free.py 管「扣不扣」，这里管「让不让点」：
                #   `Panel_Equip_Artifact_Enhanced` proto#24 在发 21853 之前有一道
                #   `GetItemNumById(iID) < iNum` 的判据（L985），判不过就弹
                #   「材料不足」并 return —— 只改服务端的话强化包永远发不出来。
                #   两边开关同名 WOR_FREE_ARTIFACT。
                print("    注入神器强化免费...", apply_artifact_free(script))
                print("    修复熔火岩板快捷分解筛选...",
                      apply_expedition_quick_select_patch(script))
                print("    开放英雄遣散...", apply_hero_dismiss_patch(script))
        except Exception as e:
            print("    补丁注入失败:", repr(e))

    print("[5/6] 运行中。等 CG 播完即可进主城（约 30-40s）。")
    last = 0
    if not observe:
        # 常驻模式：只报请求数，不自动截图。
        #   以前这里每 30s 截一张（单张 ~1.4MB，一天就能堆几百 MB），
        #   而 2026-10-20 刚因为 C 盘被 frida 残留占满导致补丁装不上，
        #   这类"顺手存证据"的行为默认关掉；要图就用 --observe 或 shot2.py。
        print("    按 Ctrl+C 退出")
        try:
            while True:
                time.sleep(30.0)
                try:
                    txt = io.open(log, encoding="utf-8", errors="replace").read()
                    n = len(re.findall(r"\[4106\] <= op=", txt))
                    if n != last:
                        print("    请求数=%d" % n)
                        last = n
                except Exception:
                    pass
        except KeyboardInterrupt:
            print()
            print("收到 Ctrl+C，清理 ...")
    else:
        print("    %d 秒后自动退出" % observe)
        t1 = time.time()
        last = 0
        while time.time() - t1 < observe:
            time.sleep(5.0)
            try:
                txt = io.open(log, encoding="utf-8", errors="replace").read()
                n = len(re.findall(r"\[4106\] <= op=", txt))
            except Exception:
                n = 0
            if n != last:
                print("    t=%3ds 请求=%d" % (int(time.time() - t1), n))
                last = n
        # 退出前自动截一张，留证据
        try:
            subprocess.run([sys.executable, "shot2.py", "play_end"], cwd=TOOLS,
                           capture_output=True, encoding="utf-8",
                           errors="replace", timeout=120)
            print("    退出前截图: _docs/shots/w_pw_play_end.png")
        except Exception:
            pass

    if session:
        try:
            session.detach()
        except Exception:
            pass
    ps(KILL_GAME)
    for x in (p, gs):
        try:
            x.terminate()
        except Exception:
            pass
    for x in (p, gs):
        try:
            x.wait(timeout=4)
        except Exception:
            try:
                x.kill()
            except Exception:
                pass
    print("已退出。")
    return 0


if __name__ == "__main__":
    # ★ 必须 sys.exit(main())，不能裸 main()：
    #   return 2/3 是给启动器看的（2=hosts 不通 / 3=证书不受信任），
    #   裸调用会把退出码丢成 0，启动器于是显示「服务端进程已退出（exit=0）」——
    #   用户只看到一行 0，永远不知道真实原因。见 procedures/工具-发给别人后一闪退出没权限.md
    sys.exit(main())
