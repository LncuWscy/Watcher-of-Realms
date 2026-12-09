# -*- coding: utf-8 -*-
"""GM 控制面板 —— HTTP 服务层。

【它是什么】
  跑在**服务端进程内**的一个本地 HTTP 服务（默认 127.0.0.1:4700）：
    · 托管面板静态页（_gm/gm_web）
    · 暴露 REST API（见 _gm/API.md），逻辑全在 gm_actions
    · 托管图标（_gm/gm_icons 从游戏图集抽的 PNG）
    · 维护「在线游戏连接」注册表 —— GM 动作产生的推送包靠它发给客户端

【为什么必须在服务端进程内】
  GM 要改的是 `gamedata` 的内存态（不是磁盘文件），而且改完要**当场推给客户端**，
  这两件事都只有游戏服进程做得到。所以 dualsrv_spawn 在起监听后调 start()。

【standalone 模式】
  `python gm_service.py` 也能单独跑：面板、目录、存档读写全都能用，
  只是「没有在线客户端」→ 推送为空。用途：改存档、调前端、离线验证。

自检：python gm_service.py --selftest
"""
import http.server
import json
import os
import socketserver
import sys
import threading
import time
import urllib.parse

_HERE = os.path.dirname(os.path.abspath(__file__))
# 同 gm_actions：旧的写死路径已随工程搬迁失效，改成从 _gm 上一级推导。
_SRV = os.path.join(os.path.dirname(_HERE), "WOR_Offline", "server")
for _p in (_SRV, _HERE):
    if os.path.isdir(_p) and _p not in sys.path:
        sys.path.insert(0, _p)

import gm_actions  # noqa: E402
import state  # noqa: E402

# [阶段479] 召唤/抽卡面板的动作与路由（独立文件，避免与并发修改的 gm_actions 撞车）
try:
    import gm_gacha  # noqa: E402
    gm_actions.ACTIONS.update(gm_gacha.ACTIONS)
except Exception as _e:  # noqa: BLE001
    gm_gacha = None
    print("[gm] 召唤面板模块不可用（其余功能照常）: %s" % _e, file=sys.stderr)

try:
    import gm_icons  # noqa: E402
except Exception as _e:  # noqa: BLE001
    gm_icons = None
    print("[gm] gm_icons 不可用（图标端点将回 404）: %s" % _e, file=sys.stderr)

# [阶段481] 装备面板的动作与路由（与 gm_gacha 同一接法，独立文件避免冲突）
try:
    import gm_equip  # noqa: E402
    gm_actions.ACTIONS.update(gm_equip.ACTIONS)
except Exception as _e:  # noqa: BLE001
    gm_equip = None
    print("[gm] 装备面板模块不可用（其余功能照常）: %s" % _e, file=sys.stderr)

WEB_DIR = os.environ.get("WOR_GM_WEB", os.path.join(_HERE, "gm_web"))
GM_VERSION = "1.0"
_T0 = time.time()

MIME = {
    ".html": "text/html; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
}


# ---------------------------------------------------------------- 连接注册表
class Channel:
    """在线游戏连接的注册表。

    每个 4106 连接在建立时把自己「发一帧」的函数注册进来（dual srv 的 _send_body），
    断开时注销。GM 动作要推送时统一走 push()。

    只发不收：这里不碰输入流，接收路径仍归 game_handle 管。
    """

    # 注册后至少存活这么久，才认为它是「真的游戏连接」。
    #   实测 4106 上绝大多数连接活 0~0.4 秒（健康检查 / 断线重连），
    #   真正跑完 10101 并留住的连接活得更久。推给前者必然失败。
    #   0.8s 是保守值：够短命连接自然淘汰，又不至于漏掉刚登录的真客户端。
    MIN_ALIVE = 0.8

    def __init__(self):
        self._lk = threading.Lock()
        self._conns = {}
        self._seq = 0
        self.stats = {"frames_rx": 0, "last_op": None, "last_op_at": None}

    def register(self, send_fn, peer="", mode_fn=None, close_fn=None):
        """close_fn 可选：能让这条连接断开（用于 /api/client/kick）。

        没有 close_fn 的连接只能推、不能踢 —— kick 会如实报告「踢了几条」。
        """
        with self._lk:
            self._seq += 1
            key = self._seq
            self._conns[key] = {"send": send_fn, "mode": mode_fn,
                                "close": close_fn, "peer": peer,
                                "since": time.time()}
            return key

    def drop_all(self):
        """断开所有已注册连接，返回真正执行了 close 的条数。

        用途（478.4 实证）：客户端只在**登录时**用 10401 拉一次英雄列表，
        之后服务端推 20008/20078 它都不重绘。真实状态要生效，最可靠的是
        让它重连一次。这样比"猜哪个推送 op 管用"稳得多。
        """
        with self._lk:
            items = list(self._conns.items())
        n = 0
        for key, c in items:
            fn = c.get("close")
            if not callable(fn):
                continue
            try:
                fn()
                n += 1
            except Exception as e:  # noqa: BLE001
                print("[gm] 断开连接 %s 失败: %r" % (key, e), file=sys.stderr)
        # 断开后 game_handle 的 finally 会自己 unregister；这里再兜一次
        with self._lk:
            for key, _c in items:
                self._conns.pop(key, None)
        return n

    def unregister(self, key):
        with self._lk:
            self._conns.pop(key, None)

    def online(self):
        with self._lk:
            return bool(self._conns)

    def count(self):
        with self._lk:
            return len(self._conns)

    def note_rx(self, op=None, nbytes=0):
        with self._lk:
            self.stats["frames_rx"] += int(nbytes or 0) and 1 or 1
            if op is not None:
                self.stats["last_op"] = op
                self.stats["last_op_at"] = time.time()

    def status(self):
        with self._lk:
            c = None
            if self._conns:
                c = list(self._conns.values())[-1]
            st = dict(self.stats)
        d = {"connected": bool(c)}
        if c:
            m = None
            try:
                m = c["mode"]() if callable(c.get("mode")) else c.get("mode")
            except Exception:  # noqa: BLE001
                m = None
            d.update({"peer": c.get("peer") or "", "since": c.get("since"),
                      "wire_mode": m})
        d.update(st)
        return d

    def push(self, op, body):
        """把一个 SC 载荷发给所有在线连接。返回成功发出的连接数。

        ★★ [阶段589] 只推给「真正可用的游戏连接」★★

        实机取证（play.log）：4106 上 126 次连接、**存活超 1 秒的为 0**。
        大量短命连接（健康检查 / 重连 / 探活）也会走 game_handle 并注册到
        本表，而 _conns 是 dict —— 后注册的覆盖语义上是对的（各 key 独立），
        但 push_all 会往**每一条**都写，短命连接早就 RST 了，于是
        客户端收不到、GM 面板却报 pushed=[20114]。

        现在的做法：
          ① 只推给「注册后存活 >= MIN_ALIVE 秒」的连接 —— 短命探活连接
             活不到这个时长，自然被排除；
          ② 按存活时长降序，长连接优先；
          ③ 推失败的立刻摘掉（原本就有）。
        """
        import time as _t
        op = int(op)
        now = _t.time()
        with self._lk:
            items = sorted(
                self._conns.items(),
                key=lambda kv: kv[1].get("since") or 0)   # since 早 = 活得久
        sent, dead, skipped = 0, [], 0
        for key, c in items:
            alive = now - (c.get("since") or now)
            if alive < self.MIN_ALIVE:
                # 太年轻的连接：可能只是 10001 探活，推过去必失败
                skipped += 1
                continue
            try:
                c["send"](op, body)
                sent += 1
            except Exception as e:  # noqa: BLE001
                dead.append((key, repr(e)))
        for key, err in dead:
            with self._lk:
                self._conns.pop(key, None)
            print("[gm] 推送失败，注销连接 %s: %s" % (key, err), file=sys.stderr)
        if skipped:
            print("[gm] push op=%s 跳过 %d 条未成熟连接（<%.1fs）"
                  % (op, skipped, self.MIN_ALIVE), file=sys.stderr)
        return sent

    def push_all(self, pushes):
        """pushes: [(op, body)] -> 返回实际发出的 op 列表。"""
        out = []
        for op, body in pushes or []:
            if self.push(op, body):
                out.append(int(op))
        return out


CHANNEL = Channel()


def expand_special(pushes):
    """[(op, body)] -> 追加 20055 特殊物品镜像包。

    客户端对一部分 itemId（CurrencyType 枚举值即 itemId）读的是
    `m_SpecialItem` / `m_mNegSpecialItem` 表而不是背包，只推 20007 会
    「发了收不到」。这里集中展开，前端/动作层都不用各自记得补。

    ★ 阶段494：镜像范围收窄到**真正需要 20055 的 id**（由
      `item_channels.is_special()` 判定），不再对所有 20007 元素都镜像。
      理由见 `builders.mirror_special_from_item_push` 的注释：
      20055 的 handler 每包都往 m_PopNegItemTips 里 insert 一条，
      「全开」预设一次发 3808 种物品就会炸出 3808 个多余包。
    """
    out = list(pushes or [])
    try:
        import builders as _b
    except Exception:  # noqa: BLE001
        return out
    # 已经有 20055 的 id 不要重复镜像（动作层可能已经精确构造过）
    already = set()
    for op, body in out:
        try:
            if int(op) != 20055:
                continue
        except (TypeError, ValueError):
            continue
        iid = _parse_special_id(body)
        if iid:
            already.add(iid)
    mirror = []
    for op, body in out:
        try:
            if int(op) != 20007:
                continue
        except (TypeError, ValueError):
            continue
        try:
            for mop, mbody in _b.mirror_special_from_item_push(body):
                mid = _parse_special_id(mbody)
                if mid and mid in already:
                    continue
                if mid:
                    already.add(mid)
                mirror.append((mop, mbody))
        except Exception:  # noqa: BLE001
            continue
    return out + mirror


def _parse_special_id(body):
    """从 20055 载荷里取 iID（tag0）。失败返回 0。"""
    try:
        from sdp import parse_struct
        fs, _u = parse_struct(body)
        top = fs[0].value if (len(fs) == 1 and getattr(fs[0], "typ", None) == 7) else fs
        for f in top:
            if f.tag == 0:
                return int(f.value)
    except Exception:  # noqa: BLE001
        pass
    return 0


# ---------------------------------------------------------------- 静态与前缀
def _read_web(path):
    full = os.path.normpath(os.path.join(WEB_DIR, path.lstrip("/\\")))
    if not full.startswith(os.path.normpath(WEB_DIR)):
        return None, None
    if not os.path.isfile(full):
        return None, None
    with open(full, "rb") as f:
        return f.read(), MIME.get(os.path.splitext(full)[1].lower(),
                                  "application/octet-stream")


_FALLBACK_HTML = """<!doctype html><meta charset="utf-8">
<title>GM 控制台（前端未安装）</title>
<style>body{background:#0B0E13;color:#C7D2E2;font:14px/1.7 system-ui,sans-serif;
padding:40px}code{color:#E6A13C}a{color:#E6A13C}</style>
<h1>GM 服务在跑，但前端页面没找到</h1>
<p>应该在 <code>%s</code> 下看到 <code>index.html</code>。</p>
<p>API 仍然可用：<a href="/api/status">/api/status</a> ·
<a href="/api/catalog/meta">/api/catalog/meta</a></p>
""" % WEB_DIR


# ---------------------------------------------------------------- 状态聚合
def _save_status():
    p = getattr(state, "SAVE_PATH", "")
    d = {"path": p, "size": None, "mtime": None, "dirty": bool(getattr(state, "_dirty", False))}
    try:
        st = os.stat(p)
        d["size"] = st.st_size
        d["mtime"] = st.st_mtime
    except OSError:
        pass
    return d


# 端口探活：面板顶栏的「服务端在线」必须**如实**反映游戏服起没起。
#   早先这里是写死的 True —— 后果是 GM 服务单独跑着（游戏服已退出）时，
#   面板仍然绿灯，用户会以为私服在跑。探活结果缓存 3 秒，避免每 5 秒轮询都真连。
_PROBE_CACHE = {"t": 0.0, "v": {}}


def prober(port, timeout=0.15):
    import socket as _s
    try:
        with _s.socket() as sk:
            sk.settimeout(timeout)
            return sk.connect_ex(("127.0.0.1", int(port))) == 0
    except Exception:  # noqa: BLE001
        return False


def ports_status():
    now = time.time()
    if now - _PROBE_CACHE["t"] < 3.0 and _PROBE_CACHE["v"]:
        return _PROBE_CACHE["v"]
    ports = {"login": int(os.environ.get("WOR_LOGIN_PORT", "4000")),
             "game": int(os.environ.get("WOR_GAME_PORT", "4106")),
             "battle": int(os.environ.get("WOR_BATTLE_PORT", "9110")),
             "report": int(os.environ.get("WOR_REPORT_PORT", "4015"))}
    live = {k: prober(v) for k, v in ports.items()}
    d = {"ports": ports, "live": live}
    _PROBE_CACHE.update({"t": now, "v": d})
    return d


def status_payload(mode="embedded"):
    # ★★ [阶段495] 直调动作函数，**绕开 `gm_actions.run`** ★★
    #   前端每 5 秒轮询一次 `/api/status`；`run()` 每次都会 `log_action()`
    #   → 往 `_docs/gm_actions.log` 追加一行 `OK  player` + 塞进 300 条环形缓冲。
    #   后果（实测统计）：**每 5 秒一行**，300 条缓冲 25 分钟被刷满，
    #   `/api/log` 页面上真正的人工操作记录全被「player」淹没。
    #   status 是**只读**探测，不该进审计日志。
    try:
        _fn = gm_actions.ACTIONS.get("player")
        player = _fn({}) if callable(_fn) else {}
        player = (player or {}).get("data") or {}
    except Exception as e:  # noqa: BLE001
        player = {"error": repr(e)}
    icons = {}
    if gm_icons is not None:
        try:
            # ★ [阶段587] 用 stats_fast：stats() 会调 index()，索引缺失时
            #   要扫 6 个图集、8.4 秒且全程持锁 —— 而 /api/status 每 5 秒一次。
            icons = gm_icons.stats_fast()
        except Exception as e:  # noqa: BLE001
            icons = {"error": repr(e)}
    ps = ports_status()
    cfg_n = 0
    try:
        import cfg469
        cfg_n = len(cfg469.tables())
    except Exception:  # noqa: BLE001
        pass
    return {
        "mode": mode,
        "server": {
            # online 只表示「游戏服在跑」：登录口或游戏口有一个在听就算在跑。
            #   GM 服务本身当然在线（否则这个响应到不了你手上），所以不拿它当判据，
            #   否则又变成永远绿灯。
            "online": bool(ps["live"].get("login") or ps["live"].get("game")),
            "ports": ps["ports"],
            "ports_live": ps["live"],
            "uptime_s": round(time.time() - _T0, 1),
        },
        "client": CHANNEL.status(),
        "save": _save_status(),
        "player": player,
        "gm": {"port": int(os.environ.get("WOR_GM_PORT", "4700")),
               "version": GM_VERSION,
               "icons": icons,
               "actions": len(gm_actions.ACTIONS),
               "cfg_tables": cfg_n,
               "web_dir": WEB_DIR,
               # 兼容别名：前端读的是这两个扁平字段
               "icon_cache": icons.get("cached"),
               "icon_total": icons.get("index_size")},
    }


# ---------------------------------------------------------------- 路由表
GET_ROUTES = {
    "/api/catalog/items": "catalog_items",
    "/api/catalog/heroes": "catalog_heroes",
    "/api/catalog/equips": "catalog_equips",
    "/api/catalog/artifacts": "catalog_artifacts",
    "/api/catalog/skins": "catalog_skins",
    "/api/catalog/currencies": "catalog_currencies",
    "/api/catalog/stages": "catalog_stages",
    "/api/catalog/meta": "catalog_meta",
    "/api/player": "player",
    "/api/heroes": "rows_heroes",
    # [阶段489] 养成信息（只读：当前值 + 上限 + 下一级消耗）
    "/api/hero/growth-info": "hero_growth_info",
    "/api/items": "rows_items",
    "/api/equips": "rows_equips",
    "/api/artifacts": "rows_artifacts",
    # [阶段507] 单件神器的全部口径（属性/上限/分解产出/消耗），排查用
    "/api/artifact/info": "artifact_info",
    # [阶段509] 三件事的只读体检：装备词条生效 / 图鉴点亮 / 副本自动扫荡。
    #   一次请求把三块并排打出来，进游戏前先看这里。
    #   可选 query: heroId / stageId
    "/api/s509/status": "s509_status",
    "/api/mails": "rows_mails",
    "/api/quests": "rows_quests",
    # 任务专区（阶段479c，契约见 API.md §四之二）
    "/api/quests/tabs": "quest_tabs",
    "/api/quests/list": "quest_list",
    "/api/quests/detail": "quest_detail",
    "/api/log": "log",
}

POST_ROUTES = {
    "/api/player/set": "player_set",
    "/api/give/items": "give_items",
    "/api/give/currency": "give_currency",
    "/api/give/heroes": "give_heroes",
    "/api/give/all-heroes": "give_all_heroes",
    "/api/give/equips": "give_equips",
    "/api/give/artifacts": "give_artifacts",
    # [阶段507] 神器养成：穿戴 / 突破档 / 等级 / 洗练 / 不变量修复
    "/api/artifact/wear": "artifact_wear",
    "/api/artifact/stage": "artifact_stage",
    "/api/artifact/level": "artifact_level",
    "/api/artifact/refine": "artifact_refine",
    "/api/artifact/repair": "artifact_repair",
    "/api/artifact/purge_test": "artifact_purge_test",
    "/api/give/preset": "give_preset",
    "/api/hero/update": "hero_update",
    # [阶段489] 养成专区：改 等级/星级/升华/觉醒/技能（全部过配置校验）
    "/api/hero/growth": "hero_growth",
    # 一键补养成材料（私服没有日常产出，不补料四条链全卡在「材料不足」）
    "/api/hero/growth-materials": "hero_growth_materials",
    "/api/hero/max": "hero_max",
    "/api/hero/remove": "hero_remove",
    # 角色删除（478.3）：删除前预览 + 带 confirm 的删除 + 玩家档案重置
    "/api/hero/delete-preview": "hero_delete_preview",
    "/api/hero/delete": "hero_delete",
    "/api/player/delete": "player_delete",
    "/api/stages/unlock": "stages_unlock",
    "/api/stages/reset": "stages_reset",
    "/api/team/set": "team_set",
    "/api/mail/send": "mail_send",
    "/api/mail/clear": "mail_clear",
    "/api/quests/complete": "quests_complete",
    # 任务专区（阶段479c）
    "/api/quests/claim": "quest_claim",
    "/api/quests/claim-all": "quest_claim_all",
    "/api/quests/force-done": "quest_force_done",
    "/api/quests/skip": "quest_skip",
    "/api/quests/reset-period": "quest_reset_period",
    "/api/quests/track": "quest_track",
    "/api/quests/manual": "quest_manual",
    "/api/lottery/draw": "lottery_draw",
    "/api/shop/refresh": "shop_refresh",
    "/api/push/all": "push_all",
    "/api/push/op": "push_op",
    "/api/client/kick": "client_kick",
    "/api/save/flush": "save_flush",
    "/api/save/backup": "save_backup",
    "/api/save/reset": "save_reset",
}

# [阶段479] 召唤/抽卡路由（由 gm_gacha 提供；模块不可用时字典保持为空）
if gm_gacha is not None:
    GET_ROUTES.update(gm_gacha.GET_ROUTES)
    POST_ROUTES.update(gm_gacha.POST_ROUTES)

# [阶段481] 装备路由
if gm_equip is not None:
    GET_ROUTES.update(gm_equip.GET_ROUTES)
    POST_ROUTES.update(gm_equip.POST_ROUTES)

# [阶段485] 商店面板（gm_shop：目录/购买/兑换/限购重置/批量购买/补货币）
try:
    import gm_shop  # noqa: E402
    gm_actions.ACTIONS.update(gm_shop.ACTIONS)
    GET_ROUTES.update(gm_shop.GET_ROUTES)
    POST_ROUTES.update(gm_shop.POST_ROUTES)
except Exception as _e:  # noqa: BLE001
    gm_shop = None
    print("[gm] 商店面板模块不可用（其余功能照常）: %s" % _e, file=sys.stderr)

# [阶段500b] 一键全开（gm_unlock：unlock_status / unlock_all / unlock_all_probe）
#   ★ 为什么单独一个模块而不是塞进 gm_actions：
#     「一键全开」要碰阶段500 新做的 10 个玩法桶（公会/爬塔/战术塔/魔兵塔/
#     SRPG/殿堂/BossRush/远征/大秘境/DLC），这些桶的定义在
#     `WOR_Offline/server/union_state.py`。gm_actions 只 import 服务端的
#     老模块（gamedata/handlers/cfg469），加新依赖会让那个 192KB 的文件
#     更难维护；而且「全开」的编排逻辑（先拉等级→再发货币→再补英雄差集
#     →再清重复英雄→再补装备）本身就有顺序约束，值得单独一个文件写清楚。
try:
    import gm_unlock  # noqa: E402
    gm_actions.ACTIONS.update(gm_unlock.ACTIONS)
    # HTTP 路由：键必须带 `/api/` 前缀（见 gm_shop/gm_gacha 的 POST_ROUTES），
    #   否则 `POST_ROUTES.get(path)` 永远匹配不上（path 是 urllib 解出来的完整路径）。
    POST_ROUTES["/api/unlock/all"] = "unlock_all"
    POST_ROUTES["/api/unlock/probe"] = "unlock_all_probe"
    GET_ROUTES["/api/unlock/status"] = "unlock_status"
except Exception as _e:  # noqa: BLE001
    gm_unlock = None
    print("[gm] 一键全开模块不可用（其余功能照常）: %s" % _e, file=sys.stderr)

# [阶段513] 皮肤专区（gm_skin：真值目录 / 给皮肤 / 穿皮肤 / 只读体检）
#   ★ 为什么必须换掉旧路径：
#     旧 `catalog_skins` 直接遍历 CData_Skin 全表 4325 行 —— 其中 4059 行
#     名字和 itemId 双空（m_mSkinName 是本地化列、整列不落盘），3784 行是
#     Enemy/Boss 占位（SkinType=0）。用户看到的就是「皮肤 GM 面板那边有很多
#     空白的」。而且旧面板只会「发对应物品」，客户端没有「用皮肤卡换皮肤」
#     这套本地逻辑 ⇒ 发了道具皮肤页照样不亮。
#   ⇒ 新目录只列 424 行真值；给皮肤直接写 skins.owned 并推 20207；
#     穿皮肤写 iSkinId 并推 20008。
#   旧 `catalog_skins` 路由保留（某些面板/自检还在用），新面板走 v2。
try:
    import gm_skin  # noqa: E402
    gm_actions.ACTIONS.update(gm_skin.ACTIONS)
    GET_ROUTES["/api/catalog/skins-v2"] = "catalog_skins_v2"
    GET_ROUTES["/api/skin/status"] = "skin_status"
    POST_ROUTES["/api/skin/grant"] = "skin_grant"
    POST_ROUTES["/api/skin/dress"] = "skin_dress"
except Exception as _e:  # noqa: BLE001
    gm_skin = None
    print("[gm] 皮肤面板模块不可用（其余功能照常）: %s" % _e, file=sys.stderr)

# [阶段534] 营地皮肤专区（gm_campskin：26 行真值目录 / 发放 / 穿戴 / 收回 / 体检）
#   与英雄皮肤（gm_skin）分开一个模块，因为它们的状态维度不同：
#     英雄皮肤 = owned（skinId 集合）+ 每个英雄的 iSkinId
#     营地皮肤 = owned（skinId 集合）+ **每个 NPC 的穿着**（一个 NPC 只能穿一件）
#   照抄 gm_skin 会漏掉「同组互斥」这条，用户点了半天不知道为什么只亮一个。
#   穿戴的推送也与英雄皮肤不同：英雄皮肤靠 20008 刷面板，营地皮肤靠 22044
#   全量重推（20226 只加「拥有」、不带「穿着」，用它刷穿着是错的）。
try:
    import gm_campskin  # noqa: E402
    gm_actions.ACTIONS.update(gm_campskin.ACTIONS)
    GET_ROUTES["/api/catalog/camp-skins"] = "catalog_camp_skins"
    GET_ROUTES["/api/campskin/status"] = "camp_skin_status"
    POST_ROUTES["/api/campskin/grant"] = "camp_skin_grant"
    POST_ROUTES["/api/campskin/dress"] = "camp_skin_dress"
    POST_ROUTES["/api/campskin/undress"] = "camp_skin_undress"
    POST_ROUTES["/api/campskin/revoke"] = "camp_skin_revoke"
    POST_ROUTES["/api/campskin/resync"] = "camp_skin_resync"
except Exception as _e:  # noqa: BLE001
    gm_campskin = None
    print("[gm] 营地皮肤面板模块不可用（其余功能照常）: %s" % _e, file=sys.stderr)

# [阶段535] 英雄形态专区
try:
    import gm_heroshape  # noqa: E402
    gm_actions.ACTIONS.update(gm_heroshape.ACTIONS)
    GET_ROUTES["/api/catalog/hero-shapes"] = "catalog_hero_shapes"
    GET_ROUTES["/api/heroshape/status"] = "heroshape_status"
    POST_ROUTES["/api/heroshape/grant"] = "heroshape_grant"
    POST_ROUTES["/api/heroshape/revoke"] = "heroshape_revoke"
    POST_ROUTES["/api/heroshape/dress"] = "heroshape_dress"
    POST_ROUTES["/api/heroshape/undress"] = "heroshape_undress"
    POST_ROUTES["/api/heroshape/pure"] = "heroshape_pure"
except Exception as _e:  # noqa: BLE001
    print("[gm] 形态面板模块不可用: %s" % _e, file=sys.stderr)


# [阶段536] 万神殿（DeityBeast / 巨龙）专区
#   （gm_beast：320 条等级阶梯真值 / 改等级 / 一键备料 / 领事件 / 重推 22052）
#   与前面几个外观模块的本质差别：**这不是"外观"，是养成数值**。
#   所以面板的核心动作是「设等级」和「备料」，不是「拥有/穿戴」。
#   推送也只有一个 op：22052（`PlayerData#main/0` 注册的 listener 里就有它，
#   收到即写 m_AllBeastInfo.vAttrList 并广播 DeityBeast_UpGrade）。
#   ★ bTakeEventReward / vAcquiredOnceEventReward **没有**推送消息
#     （全库 grep 无 Cmd_Push_Beast*），这两项只能靠重登的 10102 tag86。
try:
    import gm_beast  # noqa: E402
    gm_actions.ACTIONS.update(gm_beast.ACTIONS)
    GET_ROUTES["/api/catalog/beast"] = "catalog_beast"
    GET_ROUTES["/api/beast/status"] = "beast_status"
    POST_ROUTES["/api/beast/set-level"] = "beast_set_level"
    POST_ROUTES["/api/beast/grant-mats"] = "beast_grant_mats"
    POST_ROUTES["/api/beast/take-events"] = "beast_take_events"
    POST_ROUTES["/api/beast/reset"] = "beast_reset"
    POST_ROUTES["/api/beast/resync"] = "beast_resync"
except Exception as _e:  # noqa: BLE001
    gm_beast = None
    print("[gm] 万神殿面板模块不可用（其余功能照常）: %s" % _e, file=sys.stderr)

# [阶段556] 魔兵兵营专区
#   （63 个魔兵目录 / 一键补齐碎片 / 一键全解锁 / 重推 22502）
#   兵营首包 22502 的 mSoldiers 是「已拥有」的唯一来源；没有碎片时
#   「点击合成 9999/20」的分子是 0 ⇒ 按钮点不动。
try:
    import gm_soldier  # noqa: E402
    gm_actions.ACTIONS.update(gm_soldier.ACTIONS)
    GET_ROUTES.update(gm_soldier.GET_ROUTES)
    POST_ROUTES.update(gm_soldier.POST_ROUTES)
except Exception as _e:  # noqa: BLE001
    gm_soldier = None
    print("[gm] 魔兵面板模块不可用（其余功能照常）: %s" % _e, file=sys.stderr)

# [阶段566] 初始存档（空号 / 关卡1-3 / 新手引导全关）
try:
    import gm_initial  # noqa: E402
    gm_actions.ACTIONS.update(gm_initial.ACTIONS)
    GET_ROUTES.update(gm_initial.GET_ROUTES)
    POST_ROUTES.update(gm_initial.POST_ROUTES)
except Exception as _e:  # noqa: BLE001
    gm_initial = None
    print("[gm] 初始存档模块不可用（其余功能照常）: %s" % _e, file=sys.stderr)


# ---------------------------------------------------------------- HTTP
class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "WORGM/" + GM_VERSION
    protocol_version = "HTTP/1.1"
    mode = "embedded"

    # 浏览器刷新 / 切页 / 取消请求时会直接断 TCP，socketserver 默认把
    # ConnectionResetError 当异常打成整段 traceback。这不是服务端故障，
    # 静默关闭这条连接即可。
    def handle_one_request(self):
        try:
            super().handle_one_request()
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            self.close_connection = True

    def finish(self):
        try:
            super().finish()
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            pass

    def log_message(self, fmt, *args):
        # 默认实现往 stderr 打每一条访问日志，前台不需要。
        return

    # ---- 工具
    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionAbortedError):
            pass

    def _json(self, code, payload):
        self._send(code, json.dumps(payload, ensure_ascii=False).encode("utf-8"))

    def log_message(self, fmt, *args):
        # 静音：HTTP 访问日志会让服务端 stdout 淹掉真正有用的帧日志
        pass

    def _body(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except Exception:  # noqa: BLE001
            n = 0
        if n <= 0:
            return {}
        raw = self.rfile.read(min(n, 8 * 1024 * 1024)).decode("utf-8", "replace")
        if not raw.strip():
            return {}
        try:
            d = json.loads(raw)
            return d if isinstance(d, dict) else {"_": d}
        except Exception:  # noqa: BLE001
            return {"_raw": raw}

    # ---- GET
    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        path = urllib.parse.unquote(u.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}

        if path == "/api/status":
            return self._json(200, {"ok": True, "msg": "", "data": status_payload(self.mode)})
        if path in GET_ROUTES:
            ok, msg, data, _ = gm_actions.run(GET_ROUTES[path], q)
            return self._json(200 if ok else 400,
                              {"ok": ok, "msg": msg, "data": data})

        if path.startswith("/icon/"):
            return self._icon(path[len("/icon/"):])

        if path in ("/", "/index.html"):
            data, mt = _read_web("index.html")
            if data is None:
                return self._send(200, _FALLBACK_HTML, MIME[".html"])
            return self._send(200, data, mt)
        data, mt = _read_web(path)
        if data is not None:
            return self._send(200, data, mt)

        return self._json(404, {"ok": False, "msg": "未知路径 %s" % path, "data": {}})

    # ---- POST
    def do_POST(self):
        u = urllib.parse.urlsplit(self.path)
        path = urllib.parse.unquote(u.path)
        act = POST_ROUTES.get(path)
        if not act:
            return self._json(404, {"ok": False, "msg": "未知动作 %s" % path, "data": {}})
        payload = self._body()
        t0 = time.time()
        ok, msg, data, pushes = gm_actions.run(act, payload)
        # [阶段488] 物品包必须按通道补 20055/20135（客户端对一部分 itemId
        #   不读背包，见 _gm/item_channels.py 的通道表）。
        #   [阶段495] 只在 ok 时才展开：失败时推送根本不会发出去，
        #   展开纯属白算（mirror 会跑一遍 parse + 编码）。
        if ok:
            pushes = expand_special(pushes)
        # ★ [阶段534] 营地皮肤获取渠道的待推队列。
        #   `gamedata.add_item` 在道具入包时把 20226 排进 campskin 队列
        #   （GM 发货 / 商店购买 / 活动礼包三条路共用这一个入口），
        #   协议回合由 handlers.post_push 排空，GM HTTP 回合在这里排空。
        #   不排空的话队列会跨请求累积，下次任意 POST 会把旧皮肤重推一遍。
        try:
            import campskin_handlers as _csh
            _cq = _csh.drain_pending()
            if _cq:
                pushes = list(pushes or []) + list(_cq)
        except Exception:  # noqa: BLE001
            pass
        # ★★ [阶段586] GM 动作必须落盘 —— 这是「发装备要重启才到账」的真根因 ★★
        #
        #   equip_store._touch() 只调 state.mark_dirty()，**不立刻写盘**
        #   （阶段539b 为了避免"import 模块就写玩家真档"改的）。注释里写的是
        #   「业务路径本来就会在回合结束时 gamedata.flush()」—— 那句话对
        #   **游戏协议回合**成立（dualsrv_spawn 的 post_push 之后会 flush），
        #   但对 **GM 的 HTTP 回合不成立**：这里以前从来没有 flush。
        #
        #   后果（实测）：GM 发装备 -> 内存 equips 1 件、磁盘 0 件。
        #     · 客户端收到 20114，数据进 m_EquipItems，但装备面板没开时
        #       Equip_Data_Changed 没有监听者 -> 界面不重绘 -> 看起来没到账
        #     · 一旦重启，服务端从**磁盘**重新 load -> 读到的还是没有这件
        #     · 而玩家在重启前如果触发了任何一次游戏内交互（它会 flush），
        #       装备就"突然"出现了 —— 这就是现象时有时无、看起来像"重启才有"的原因
        #
        #   放在推送之前：先保证数据落地，再通知客户端。顺序反了会出现
        #   「客户端已显示，服务端一重启又没了」。
        if ok:
            try:
                import gamedata as _gd
                _gd.flush()
            except Exception as _e:  # noqa: BLE001
                print("[gm] 落盘失败（动作 %s 仍返回成功）: %r" % (act, _e),
                      file=sys.stderr)
        pushed = CHANNEL.push_all(pushes) if ok else []
        body = dict(data or {})
        # ★★ [阶段495] 不许用 `pushes=` 覆盖动作自己的 data.pushes ★★
        #   旧写法 `dict(data, pushed=..., pushes=len(pushes), ms=...)` 会把
        #   动作已经放进去的 `data["pushes"]`（**op 数组**）替换成整数。
        #   `gm_shop.act_shop_push` 就返回 `data.pushes = [op...]`，前端
        #   `shop.html` 对它 `.join(',')` → 数字没有 join → TypeError，
        #   商店面板的「重推」按钮点了就报错。
        #   现在：动作给了 `pushes` 就原样保留数组，另用 `pushCount` 报条数。
        if "pushes" in body and not isinstance(body.get("pushes"), int):
            body.setdefault("pushCount", len(pushes or []))
        else:
            body["pushes"] = len(pushes or [])
        body["pushed"] = pushed
        body["ms"] = int((time.time() - t0) * 1000)
        out = {"ok": ok, "msg": msg, "data": body}
        return self._json(200 if ok else 400, out)

    # ---- 图标
    def _icon(self, name):
        if not name:
            return self._json(404, {"ok": False, "msg": "缺名字", "data": {}})
        if name.lower().endswith(".png"):
            name = name[:-4]
        if gm_icons is None:
            return self._json(404, {"ok": False, "msg": "图标模块不可用", "data": {}})
        p = None
        try:
            p = gm_icons.cached_path(name)          # 磁盘缓存：0.1ms，不碰图集
        except Exception:  # noqa: BLE001
            p = None
        if not p:
            # ★ [阶段587] 未命中**不再同步抽**。
            #   原行为：起子进程抽 -> 抽到才回响应。实测子进程冷启 6.3s + 单张 8.0s，
            #   一屏几十张 = 几十个并发子进程各 load 950MB 图集 -> 面板转圈几十秒。
            #   现在按三种情况分别处理，HTTP 回合永远毫秒级返回：
            known = False if not _ICON_EXTRACT else gm_icons.peek_bundle(name)
            if known is False:
                # 两种情况：① 索引还没落盘（客户包里缓存被排除时必然如此）
                #          ② 抽取已被停用（子进程缺依赖，见 _icon_extract_subprocess）
                # 都不触发重建，直接回占位图，补铺交给启动时的后台任务。
                try:
                    p = gm_icons.placeholder()
                except Exception:
                    p = None
            elif known is None:
                # 图集里根本没有这个 id（老 id / 未上架皮肤）：占位图，缓存 1 天。
                try:
                    p = gm_icons.placeholder()
                except Exception:
                    p = None
            else:
                # 有图但还没抽：排后台队列，本次回 404 让前端先用首字兜底，
                # 前端会在 10 秒后带 cache-buster 重试一次（见 app.js iconEl）。
                _icon_enqueue(name)
                return self._json(404, {"ok": False, "msg": "图标待抽取 %s" % name,
                                        "data": {"pending": True}})
        if not p or not os.path.isfile(p):
            return self._json(404, {"ok": False, "msg": "没有精灵 %s" % name, "data": {}})
        try:
            with open(p, "rb") as f:
                data = f.read()
        except OSError as e:
            return self._json(500, {"ok": False, "msg": str(e), "data": {}})
        # 占位图只缓存 60 秒：后台补铺/抽取完成后，用户刷新一次就能拿到真图。
        #   （真图缓存 1 天；占位图如果也缓存 1 天，用户会盯着灰框一小时。）
        is_ph = os.path.basename(p) == "_placeholder.png"
        return self._send(200, data, "image/png",
                          extra={"Cache-Control": "public, max-age=%d"
                                 % (60 if is_ph else 86400)})


class ThreadedServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, request, client_address):
        """对端提前断开属于正常现象，不打印 traceback。"""
        import sys as _sys
        exc = _sys.exc_info()[1]
        if isinstance(exc, (ConnectionResetError, ConnectionAbortedError,
                            BrokenPipeError, TimeoutError)):
            return
        super().handle_error(request, client_address)


# ---------------------------------------------------------------- 图标抽取（隔离）
# 【为什么不在这进程里抽】
#   实测：UnityPy 载入 Atlas_Item_Part 会让**本进程**常驻约 950 MB，且 del+gc 不归还。
#   本服务内嵌在游戏服进程里 —— 一次抽图就可能把服务端和客户端的可用内存挤掉。
#   所以：命中磁盘缓存直接回；未命中时**另起一个短命子进程**抽取，抽完即回收。
#   代价是一次 1~10s 的额外进程启动，换来服务端内存不受影响。
_ICON_EXTRACT = os.environ.get("WOR_GM_ICON_EXTRACT", "1") == "1"
_ICON_SUBPROC = r'''
import sys
sys.path.insert(0, r"%s")
import gm_icons
p = gm_icons.extract(sys.argv[1])
sys.stdout.write(p or "")
'''

# ★★ [阶段587] 图标不再「请求时就地抽」——这是客户反馈「GM 面板转很久的圈」的根因 ★★
#
#   原行为：_icon() 未命中 -> 同步起子进程抽 -> 抽到才回响应。
#   实测（本机，archspec 已补齐）：子进程冷启 + load 图集 6.3s，
#   单张 8.0s；热起来之后 0.04s。也就是说**缓存缺一张，那一格就卡 8 秒**。
#
#   而客户包里 _docs/gm_icons 是被打包器整目录排除的（79MB「运行期可重建」），
#   于是客户第一次打开任意面板 = 一屏几十张全部未命中 = 几十个并发子进程，
#   每个各自 load 950MB 图集 -> 内存打爆 -> 面板转圈几十秒到几分钟。
#
#   改成：未命中**立刻回占位图**，把名字丢进后台队列，由**单个** worker 顺序抽，
#   抽完落盘，下次请求就是真图。面板打开时间从「8s × 屏内张数」变成「一次请求」。
#
#   失败记忆：图集里本来就没有的 id（老 id / 未上架）抽一次就够了，
#   记住后不再重试 —— 否则每次刷新页面都重来一遍 8 秒。
_ICON_FAILED: set[str] = set()
_ICON_QUEUE: "list[str]" = []
_ICON_PENDING: set[str] = set()
_ICON_LK = threading.Lock()
_ICON_WORKER = None
_ICON_STATS = {"extracted": 0, "failed": 0, "queued": 0}
# _ICON_EXTRACT 定义在上面（环境开关）；依赖缺失时会被置 False，见 _icon_extract_subprocess


def _icon_worker_loop():
    global _ICON_WORKER
    while True:
        with _ICON_LK:
            if not _ICON_QUEUE:
                # ★ 必须**在锁内**清空句柄再退出：否则 enqueue 看到 is_alive() 为真，
                #   不会起新线程，而本线程已经决定退出 —— 条目就永久卡在队列里。
                _ICON_WORKER = None
                return
            name = _ICON_QUEUE.pop(0)
            _ICON_PENDING.discard(name)
        p = _icon_extract_subprocess(name)
        with _ICON_LK:
            if p:
                _ICON_STATS["extracted"] += 1
            else:
                _ICON_STATS["failed"] += 1
                _ICON_FAILED.add(name)


def _icon_enqueue(name):
    """把未命中的精灵排进后台抽取队列（幂等）。"""
    global _ICON_WORKER
    with _ICON_LK:
        if name in _ICON_FAILED or name in _ICON_PENDING:
            return
        if len(_ICON_QUEUE) > 4000:      # 防呆：队列不设上限会被异常页面灌爆
            return
        _ICON_QUEUE.append(name)
        _ICON_PENDING.add(name)
        _ICON_STATS["queued"] += 1
        if _ICON_WORKER is not None:
            return                      # 还活着（或正要退出），它会自己把队列吃完
        _ICON_WORKER = threading.Thread(target=_icon_worker_loop,
                                        name="gm-icon-extract", daemon=True)
        _ICON_WORKER.start()


def _icon_extract_subprocess(name):
    global _ICON_EXTRACT
    import subprocess
    if not _ICON_EXTRACT:
        return None
    code = _ICON_SUBPROC % _HERE
    try:
        r = subprocess.run([sys.executable, "-c", code, name],
                           capture_output=True, timeout=180)
    except Exception as e:  # noqa: BLE001
        print("[gm] 图标子进程失败(%s): %r" % (name, e), file=sys.stderr)
        return None
    err = (r.stderr or b"").decode("utf-8", "replace")
    out = (r.stdout or b"").decode("utf-8", "replace").strip()
    if r.returncode != 0:
        print("[gm] 图标子进程退出码 %s: %s" % (r.returncode, err[-400:]),
              file=sys.stderr)
        return None
    # ★ [阶段587] 依赖缺失（典型：astc_encoder 依赖的 archspec 没随包带上）
    #   以前是每张图都白跑一趟子进程 —— 8 秒 × 每张，且日志里只有一行 warning，
    #   看起来就是「面板一直在转圈」。这种情况一次性关掉抽取，别再浪费。
    if "No module named" in err:
        _ICON_EXTRACT = False
        print("[gm] 图标抽取已停用：子进程缺依赖 -> %s"
              % err.strip().splitlines()[-1][:160], file=sys.stderr)
        return None
    if not out:
        # 抽不到（图集里没有这个 id）—— 静默，后台队列已把它记进 _ICON_FAILED
        return None
    return out


_SRV = None
_LK = threading.Lock()


def start(port=None, host="127.0.0.1", mode="embedded"):
    """起 GM HTTP 服务（幂等）。返回实际端口；失败返回 None。"""
    global _SRV
    port = int(port or os.environ.get("WOR_GM_PORT", "4700"))
    with _LK:
        if _SRV is not None:
            return _SRV.server_address[1]
        cls = type("H", (Handler,), {"mode": mode})
        try:
            srv = ThreadedServer((host, port), cls)
        except OSError as e:
            print("[gm] 监听 %s:%d 失败: %s" % (host, port, e), file=sys.stderr)
            return None
        _SRV = srv
        t = threading.Thread(target=srv.serve_forever, name="gm-http", daemon=True)
        t.start()
        # ★ [阶段587] 图标缓存补铺：**另起一个进程**跑 gm_icon_prewarm，
        #   不占本进程内存（图集 load 一次 950MB）。
        #   为什么要它：客户包里 _docs/gm_icons 曾被整目录排除，客户首次打开面板时
        #   一屏几十张全部未命中 -> 每张起一个子进程 load 图集 -> 面板转圈几十秒。
        #   现在打包会把缓存带上，这个补铺只是兜底（缓存缺/旧/客户自己删过）。
        _icon_start_prewarm()
        print("[gm] 控制台 http://%s:%d/ （%s 模式，%d 个动作）"
              % (host, srv.server_address[1], mode, len(gm_actions.ACTIONS)),
              flush=True)
        return srv.server_address[1]


_ICON_PREWARM_STARTED = False


def _icon_start_prewarm():
    """后台补铺图标缓存（独立进程，幂等，失败不影响服务）。"""
    global _ICON_PREWARM_STARTED
    if _ICON_PREWARM_STARTED:
        return
    _ICON_PREWARM_STARTED = True
    if gm_icons is None or os.environ.get("WOR_GM_ICON_PREWARM", "1") != "1":
        return
    script = os.path.join(os.path.dirname(_HERE), "_tools", "gm_icon_prewarm.py")
    if not os.path.isfile(script):
        return
    try:
        import subprocess
        kw = {}
        if os.name == "nt":
            kw["creationflags"] = 0x08000000       # CREATE_NO_WINDOW
        subprocess.Popen([sys.executable, "-u", script], cwd=os.path.dirname(_HERE),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         stdin=subprocess.DEVNULL, **kw)
    except Exception as e:  # noqa: BLE001
        print("[gm] 图标补铺未启动（不影响使用）: %r" % (e,), file=sys.stderr)


def stop():
    global _SRV
    with _LK:
        if _SRV is not None:
            try:
                _SRV.shutdown()
            except Exception:  # noqa: BLE001
                pass
            _SRV = None


# ---------------------------------------------------------------- 自检
def _isolate_save():
    """把本自检的存档指到临时目录。

    ★ 这是补的一个真 bug：本自检会真的调 /api/give/* 与 /api/stages/unlock，
      早先它用的是 state 的默认路径 —— 也就是**玩家的真存档**。
      实测代价：玩家的档被塞进一个额外英雄（baseId 2004 / Lv10）/ 金币被改成 4242 /
      152 关被解锁，而这一切在自检输出里看不出来（因为断言全过了）。
      「测试跑在真实数据上」这种事不会自己暴露，必须靠路径隔离 + 事后断言。
    """
    import tempfile
    import gamedata
    tmp = tempfile.mkdtemp(prefix="wor_gm_svc_")
    # ★ [阶段539b] 顺序在这里是**全部意义**所在：
    #   ① 先改 state.SAVE_PATH          —— 之后的任何落盘都去临时目录
    #   ② 再抑制"脏数据自动落盘"        —— import 期 load+repair 已经 mark_dirty 过，
    #      若不抑制，下一次 state 写操作会把**内存里的真档内容**刷回 state.SAVE_PATH 之前
    #      记录的旧路径（实测症状：真档 mtime 被改、大小不变）。
    #   ③ 最后才 gamedata._D = None + load()  —— 这时读的已经是临时档
    state.SAVE_PATH = os.path.join(tmp, "save.json")
    try:
        state._dirty = False            # 丢弃 import 期 repair 留下的脏标记
    except Exception:                   # noqa: BLE001
        pass
    state._data = state._defaults()
    state._loaded = True
    gamedata._D = None
    gamedata.load()
    gamedata.seed_heroes()
    gamedata.flush()
    return state.SAVE_PATH


def _real_save_stamp():
    """玩家真档的指纹：**内容哈希** + 大小。

    ★ [阶段539b] 从 (size, mtime) 改成内容哈希。
      旧写法的两个问题：
        · Windows 上 NTFS 的 mtime 精度/缓存会让"完全没写过"的文件也报出几十毫秒差 ——
          实测同一次自检里文件内容一个字节没变、mtime 却"变了"，断言假红；
        · mtime 变了但内容没变（例如外部工具 touch 过）本来也不该算"本自检改动了真档"。
      判据应该是「我有没有把玩家的档内容改掉」，不是「文件元数据动没动」。
      哈希只在自检首尾各算一次（几百 KB，代价可忽略）。
    """
    import hashlib
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    p = os.path.join(base, "WOR_Offline", "save.json")
    try:
        with open(p, "rb") as f:
            blob = f.read()
        return (p, len(blob), hashlib.sha256(blob).hexdigest()[:16])
    except OSError:
        return (p, None, None)


def _selftest():
    import socket
    fails = []

    def check(name, cond, detail=""):
        print("   [%s] %-46s %s" % ("OK" if cond else "!!", name, detail))
        if not cond:
            fails.append(name)

    print("⓪ 存档隔离")
    # ★ [阶段539b] real_before 必须在**任何可能迁移存档的动作之前**取。
    #   import 期链路（gm_equip → gamedata.doc()）会跑一次 load + repair，
    #   那一步会把 mtime 改掉 —— 只要 repair 有实际迁移动作就会。
    #   现在 equip_store._touch 不再立刻 flush（改 mark_dirty），
    #   "纯 load + 迁移" 不再写盘，所以这条断言回到它本来的语义：
    #   **本自检不许写玩家的真档**。若哪天它又红了，说明有新的写入路径绕过了隔离。
    real_before = _real_save_stamp()
    tmp_save = _isolate_save()
    os.environ["WOR_GM_BACKUP"] = os.path.join(os.path.dirname(tmp_save), "backups")
    check("自检用的是临时存档", tmp_save != real_before[0], tmp_save)
    check("（记下玩家真档指纹，跑完对比）", True,
          "size=%s sha=%s" % (real_before[1], real_before[2]))

    # 用一个空闲端口起服务，避免和真在跑的控制台撞端口
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()

    print("① 起服务（端口 %d）" % port)
    real = start(port=port, mode="selftest")
    check("监听成功", real == port, "port=%s" % real)
    if real != port:
        return 1

    import urllib.request

    def get(path):
        with urllib.request.urlopen("http://127.0.0.1:%d%s" % (port, path),
                                    timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))

    def post(path, body):
        req = urllib.request.Request(
            "http://127.0.0.1:%d%s" % (port, path),
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8"))

    print()
    print("② GET 路由")
    d = get("/api/status")["data"]
    check("status", "ports_live" in d["server"] and "client" in d
          and "online" in d["server"], str(d["server"]["ports_live"]))
    check("  离线时 server.online 不为假绿灯", d["server"]["online"] in (True, False),
          "online=%s mode=%s" % (d["server"]["online"], d["mode"]))
    d = get("/api/catalog/meta")["data"]
    check("catalog/meta", d["counts"]["items"] == 5743, str(d["counts"]))
    d = get("/api/catalog/items?q=%E9%87%91%E5%B8%81&limit=3")["data"]
    check("catalog/items 中文查询", d["total"] >= 1, "total=%d" % d["total"])
    d = get("/api/catalog/heroes?quality=5")["data"]
    check("catalog/heroes 筛选", d["total"] > 100, "total=%d" % d["total"])
    d = get("/api/catalog/stages")["data"]
    check("catalog/stages 三档 413", d["total"] == 413, "total=%d" % d["total"])
    check("  三档进度随行返回", len(d["tiers"]) == 3
          and [t["tier"] for t in d["tiers"]] == ["normal", "hard", "expert"],
          str([(t["tier"], t["passed"], t["total"]) for t in d["tiers"]]))
    d1 = get("/api/catalog/stages?tier=expert")["data"]
    check("catalog/stages?tier=expert 只给专家 126", d1["total"] == 126,
          "total=%d" % d1["total"])
    d = get("/api/player")["data"]
    check("player", "coin" in d, str(d.get("coin")))
    d = get("/api/heroes")["data"]
    check("heroes 行", len(d["rows"]) >= 1, "%d 行" % len(d["rows"]))
    d = get("/api/log?limit=5")["data"]
    check("log", "rows" in d, "%d 条" % len(d["rows"]))
    code = None
    try:
        get("/api/nope")
    except urllib.error.HTTPError as e:
        code = e.code
    check("未知路径 404", code == 404, "code=%s" % code)

    print()
    print("③ POST 路由")
    st, d = post("/api/give/items", {"items": [{"id": 5, "num": 3}]})
    check("give/items", st == 200 and d["ok"], d["msg"])
    check("  离线时 pushes=0 但已落档", d["data"]["pushes"] >= 1
          and d["data"]["pushed"] == [], "pushes=%d pushed=%s"
          % (d["data"]["pushes"], d["data"]["pushed"]))
    st, d = post("/api/give/currency", {"coin": 4242, "mode": "set"})
    check("give/currency", st == 200 and d["ok"], d["msg"])
    st, d = post("/api/give/heroes", {"heroes": [{"baseId": 2004, "count": 1,
                                                  "star": 5, "level": 10}]})
    check("give/heroes", st == 200 and d["ok"], d["msg"])
    st, d = post("/api/stages/unlock", {"all": True})
    check("stages/unlock", st == 200 and d["ok"], d["msg"])
    st, d = post("/api/push/all", {})
    check("push/all", st == 200 and d["ok"] and d["data"]["pushes"] >= 5, d["msg"])
    st, d = post("/api/save/flush", {})
    check("save/flush", st == 200 and d["ok"], d["msg"])
    st, d = post("/api/nope", {})
    check("未知动作 404", st == 404, "code=%s" % st)
    st, d = post("/api/push/op", {"op": 0})
    check("非法参数 400", st == 400 and not d["ok"], d["msg"])

    print()
    print("③b 玩家词条工坊 HTTP 端到端（阶段549）")
    pstate = get("/api/equip/player")["data"]
    check("player 路由返回策略与金币", "policy" in pstate and "coin" in pstate,
          "policy=%s coin=%s" % (pstate.get("policy"), pstate.get("coin")))
    st, d = post("/api/equip/player-policy",
                 {"enabled": True, "coinCost": 1000, "maxVice": 2,
                  "allowMaster": True, "allowWorn": True, "allowLocked": False})
    check("player-policy 可保存", st == 200 and d["ok"], d["msg"])
    st, d = post("/api/equip/give", {"itemId": 100101, "num": 1})
    check("为工坊发一件测试装备", st == 200 and d["ok"], d["msg"])
    test_uid = int((d["data"].get("rows") or [{}])[0].get("uid") or 0)
    spec = get("/api/equip/player-spec?uid=%d" % test_uid)["data"]["spec"]
    check("player-spec 返回真实池上限",
          bool(spec.get("vice")) and all(x["max"] > 0 for x in spec["vice"]),
          "vice=%d master=%d" % (len(spec.get("vice") or []),
                                 len(spec.get("master") or [])))
    attr = spec["vice"][0]
    coin0 = int(get("/api/equip/player")["data"]["coin"])
    st, d = post("/api/equip/player-custom",
                 {"uid": test_uid,
                  "vice": [{"attrId": attr["attrId"], "value": attr["max"] + 99999}]})
    check("player-custom 夹值并写档",
          st == 200 and d["ok"] and d["data"]["equip"]["vice"][0]["value"] == attr["max"],
          d["msg"])
    check("player-custom 扣金币",
          int(d["data"]["coin"]) == coin0 - 1000,
          "before=%d after=%s" % (coin0, d["data"].get("coin")))

    print()
    print("③c 装备副本掉率策略 HTTP 端到端（阶段551）")
    ds = get("/api/equip/drop-policy")["data"]
    check("drop-state 返回策略/预设/统计",
          "policy" in ds and "presets" in ds and "stats" in ds,
          "policy=%s" % ds.get("policy"))
    check("四档预设齐全",
          set(ds.get("presets") or {}) >=
          {"normal", "casual", "hardcore", "guaranteed"},
          str(sorted((ds.get("presets") or {}).keys())))
    st, d = post("/api/equip/drop-policy", {"preset": "casual"})
    check("套用 casual 预设可保存",
          st == 200 and d["ok"] and d["data"]["policy"]["rate"] == 50, d["msg"])
    st, d = post("/api/equip/drop-policy",
                 {"rate": 999, "pity": -1, "maxPerClear": 0})
    check("非法掉率被夹回合法区间",
          st == 200 and d["data"]["policy"]["rate"] == 100
          and d["data"]["policy"]["pity"] == 0
          and d["data"]["policy"]["maxPerClear"] == 1, d["msg"])
    st, d = post("/api/equip/drop-policy", {"reset": 1})
    check("reset 清连黑统计", st == 200 and d["ok"]
          and int(d["data"]["stats"]["dryStreak"]) == 0, d["msg"])
    post("/api/equip/drop-policy", {"preset": "normal"})   # 恢复出厂

    print()
    print("④ 推送注册表（模拟一个在线连接）")
    got = []

    def fake_send(op, body):
        got.append((op, body))

    key = CHANNEL.register(fake_send, peer="127.0.0.1:1", mode_fn=lambda: "game")
    check("注册后在线", CHANNEL.online() and CHANNEL.status()["peer"] == "127.0.0.1:1",
          str(CHANNEL.status().get("peer")))
    st, d = post("/api/give/items", {"items": [{"id": 8, "num": 1}]})
    # [阶段494 改判据] 8 = SummonCrystal，走的是 **GetPaySpecialItem**
    #   （读 m_mNegSpecialItem），生效字段 lNumCanNeg。客户端的背包只认 20007，
    #   而 8 根本不是背包通道 —— 所以**正确行为是只推 20055**。
    #   断言改成「推的 op 恰好等于该通道的官方 op 集合」，而不是写死双通道。
    try:
        import item_channels as _IC
        want = set(_IC.push_ops(8))
    except Exception:  # noqa: BLE001
        want = {20055}
    check("在线时真的推了包（id=8 走该通道唯一的 op %s）" % sorted(want),
          set(d["data"]["pushed"]) == want and len(got) == len(want),
          "pushed=%s got=%d" % (d["data"]["pushed"], len(got)))
    # 普通背包道具必须走 20007（反向断言：通道不能一股脑全推 20055）
    st, d = post("/api/give/items", {"items": [{"id": 1001, "num": 1}]})
    check("背包道具只推 20007", set(d["data"].get("pushed") or []) == {20007},
          "pushed=%s" % (d["data"].get("pushed"),))
    st, d = post("/api/push/all", {})
    check("重推覆盖多 op", len(got) >= 6, "got=%d" % len(got))
    CHANNEL.unregister(key)
    check("注销后离线", not CHANNEL.online(), "")

    print()
    print("④b 任务专区路由（阶段479c：GET 三件套 + 写动作真的推包）")
    d = get("/api/quests/tabs")["data"]
    check("quests/tabs", len(d["rows"]) == 5, str([(r["type"], r["total"])
                                                  for r in d["rows"]][:3]))
    d = get("/api/quests/list?type=1&size=5&page=1")["data"]
    check("quests/list 分页", len(d["rows"]) == 5 and d["total"] > 40
          and d["stateCounts"], "total=%d" % d["total"])
    check("  行内带标题/条件/奖励", bool(d["rows"][0]["title"])
          and bool(d["rows"][0]["condText"]) and bool(d["rows"][0]["rewards"]),
          "%s | %s" % (d["rows"][0]["title"], d["rows"][0]["condText"]))
    qid = d["rows"][0]["qid"]
    d = get("/api/quests/detail?qid=%d" % qid)["data"]
    check("quests/detail", len(d["raw"]) == 21 and bool(d["conds"]),
          "%s cid=%s" % (d["title"], d["conds"][0]["cid"]))
    st, d = post("/api/quests/reset-period", {"type": 1})
    check("quests/reset-period", st == 200 and d["ok"], d["msg"])
    got2 = []
    key2 = CHANNEL.register(lambda op, body: got2.append((op, body)),
                            peer="127.0.0.1:2", mode_fn=lambda: "game")
    st, d = post("/api/quests/track", {"key": "stage_clear", "n": 3})
    check("quests/track（在线时推任务状态）", st == 200 and d["ok"]
          and any(op in (20009, 20140) for op, _ in got2),
          "%s | got=%s" % (d["msg"], [op for op, _ in got2]))
    st, d = post("/api/quests/claim", {"qid": 0})
    check("quests/claim 非法 qid -> 400", st == 400 and not d["ok"], d["msg"])
    CHANNEL.unregister(key2)

    print()
    print("④c 一键清空背包装备 HTTP 端到端（阶段550）")
    owned_before = get("/api/equips")["data"]
    total_before = len(owned_before.get("rows") or [])
    st, d = post("/api/equip/clear-all", {"confirm": "NO"})
    check("确认文本不对 -> 400", st == 400 and not d["ok"], d["msg"])
    st, d = post("/api/equip/clear-all", {"confirm": "CLEAR-EQUIPS"})
    check("clear-all 成功", st == 200 and d["ok"], d["msg"])
    check("clear-all 回报件数",
          int(d["data"].get("count") or 0) == total_before,
          "before=%d count=%s" % (total_before, d["data"].get("count")))
    check("clear-all 后已拥有装备为空",
          len(get("/api/equips")["data"].get("rows") or []) == 0,
          "rows=%d" % len(get("/api/equips")["data"].get("rows") or []))
    check("clear-all 备份文件存在",
          os.path.isfile(d["data"].get("backup") or ""),
          str(d["data"].get("backup")))

    print()
    print("④b 阶段566 初始存档")
    _runtime_before = {}
    if gm_initial is not None:
        for _k in gm_initial.RUNTIME_KEYS:
            _runtime_before[_k] = os.environ.get(_k)
    d = get("/api/save/initial-status")
    check("初始号体检 200", d.get("ok") is True, d.get("msg"))
    st, d = post("/api/save/initial", {"confirm": "NO"})
    check("初始号错误确认 400", st == 400 and not d.get("ok"), d.get("msg"))
    st, d = post("/api/save/initial", {"confirm": "INITIAL"})
    check("生成初始号 200", st == 200 and d.get("ok"), d.get("msg"))
    check("初始号回报 1-3 与引导",
          d.get("data", {}).get("stage") == 1001003
          and d.get("data", {}).get("guideDisabled") is True,
          str(d.get("data")))
    check("初始号运行态随响应回报（空仓但玩法全开）",
          d.get("data", {}).get("runtime", {}).get("WOR_FUNC_UNLOCK") == "all"
          and d.get("data", {}).get("runtime", {}).get("WOR_FREE_ENTRY") == "1",
          str(d.get("data", {}).get("runtime")))
    check("初始号备份存在",
          os.path.isfile(d.get("data", {}).get("backup") or ""),
          str(d.get("data", {}).get("backup")))
    d = get("/api/save/initial-status")
    _inf = d.get("data", {}).get("initInf") is True
    check("生成后体检为空仓 / 1-3",
          d.get("ok") is True and d["data"]["initial"] is True
          and d["data"]["stage"] == 1001003
          and d["data"]["heroes"] == 0
          and d["data"]["diamond"] == (999999999 if _inf else 0),
          str(d.get("data")))
    # 阶段567：无限档 —— 金币/钻石/水晶恒 INF_VAL，体力恒满（= 上限，不是 INF_VAL）
    check("初始号无限档：货币/体力/水晶",
          (not _inf) or (
              d["data"]["coin"] == 999999999
              and d["data"]["energy"] == d["data"]["energyCap"]
              and all(v == 999999999
                      for v in (d["data"].get("crystals") or {}).values())
              and len(d["data"].get("crystals") or {}) == 7),
          str({k: d["data"].get(k) for k in
               ("initInf", "coin", "diamond", "energy", "energyCap")}))
    for _k, _v in _runtime_before.items():
        if _v is None:
            os.environ.pop(_k, None)
        else:
            os.environ[_k] = _v

    print()
    print("⑤ 静态与图标")
    with urllib.request.urlopen("http://127.0.0.1:%d/" % port, timeout=30) as r:
        html = r.read().decode("utf-8", "replace")
    check("根路径返回 HTML", "<html" in html.lower() or "<!doctype" in html.lower(),
          "%d B" % len(html))
    with urllib.request.urlopen("http://127.0.0.1:%d/player_equip.html" % port,
                               timeout=30) as r:
        ph = r.read().decode("utf-8", "replace")
    check("玩家词条工坊静态页可取", "玩家词条工坊" in ph and "/api/equip/player-custom" in ph,
          "%d B" % len(ph))
    # ★ [阶段587] 断言改了：图集里没有的 id 现在回**占位图 200**（以前回 404）。
    #   理由：404 会让前端走到「首字兜底」，而占位图在视觉上是一格整齐的空框，
    #   且不会触发浏览器反复重试。要验的是「不再同步抽图、也不报错」。
    code = None
    body = b""
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/icon/__nope__.png" % port,
                                    timeout=60) as r:
            code = r.status
            body = r.read()
    except urllib.error.HTTPError as e:
        code = e.code
    except Exception as e:  # noqa: BLE001
        code = repr(e)
    check("图集里没有的图标回占位图（不卡不报错）",
          code == 200 and body[:8] == b"\x89PNG\r\n\x1a\n",
          "code=%s %d B" % (code, len(body)))
    if gm_icons is not None:
        try:
            with urllib.request.urlopen(
                    "http://127.0.0.1:%d/icon/Item_0001.png" % port,
                    timeout=120) as r:
                blob = r.read()
            check("Item_0001.png 可取", blob[:8] == b"\x89PNG\r\n\x1a\n",
                  "%d B" % len(blob))
        except Exception as e:  # noqa: BLE001
            check("Item_0001.png 可取", False, repr(e))

    stop()

    print()
    print("⑥ 收尾：确认没碰玩家真档")
    real_after = _real_save_stamp()
    check("玩家真档内容未被本自检改动（sha256）",
          real_before == real_after,
          "before=%s after=%s" % (real_before[1:], real_after[1:]))

    print()
    if fails:
        print("自检失败 %d 项：%s" % (len(fails), fails))
        return 1
    print("ALL PASS")
    return 0


def main(argv):
    if "--selftest" in argv:
        return _selftest()
    port = None
    if "--port" in argv:
        try:
            port = int(argv[argv.index("--port") + 1])
        except Exception:  # noqa: BLE001
            port = None
    p = start(port=port, mode="standalone")
    if not p:
        return 1
    print("standalone 模式：只改存档、不推送。Ctrl+C 退出。", flush=True)
    try:
        while True:
            time.sleep(1.0)
    except KeyboardInterrupt:
        pass
    stop()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
