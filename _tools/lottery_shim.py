# -*- coding: utf-8 -*-
"""召唤面板的「卡池注入」补丁（阶段479b）。

【它解决什么】
用户实测：主城点「召唤」→ 面板上下浮动一下 → 退回主城。
客户端 Flog 的判据：`[Error]-没有卡池 @ UI/Form_Lottery.lua:191`。
反汇编 Form_Lottery 得到取池路径：
    mtActivityData():GetLotteryPoolById(poolId)
即卡池不是本地配置，而是**活动数据（activity type=54）**，必须服务端下发。

【现在的状态——两层，别混】
1. 服务端已经会把活动卡池发过去（`WOR_Offline/server/actserv.py`，50001→50002）。
   探针实测：客户端的 `mtActivityData().m_ActData54.data` 里 5 条记录都在 ✅。
2. 但每条记录里的 `CommonParamLua` 是**序列化 blob**，客户端 `sdp.unpack` 对它返回 nil
   （反汇编 L147 那一句 `TEST R6 / JMP` 就是「解不出来就丢掉这条活动」），
   所以 `totalPool` 仍是空的。那个 blob 的线格式还差最后一步对拍。

⇒ 本补丁先把**面板**救活：直接替换 mtActivityData 的取池方法，返回我们自己构造的卡池表
   （形状照客户端 `_GenerateTotalPool` 拼出来的条目，字段名逐个来自反汇编）。
   纯 Lua、无副作用：只换两个纯查询方法，不动数据结构、不发包。

【什么时候可以删掉】
等 blob 线格式对拍成功（那时 `totalPool` 会自己填好），把 `WOR_LOTTERY_SHIM=0` 设上即可，
本文件与调用点留着当参考。

【为什么不直接改结构】试过了：往 `m_ActData54.totalPool/pool` 里写条目，
`GetAllLotteryPool()` 仍然返回 0（那个 getter 走的是另一条组装路径，不是这两张表）。
替换方法才是唯一稳定的入口。
"""

LUA_TMPL = r"""
local r = {}
local function A(k, v) r[#r + 1] = tostring(k) .. "=" .. tostring(v) end
local ok, err = pcall(function()
  local ad = mtActivityData()
  if ad == nil then error("no mtActivityData") end
  local mt = getmetatable(ad)
  local cls = (type(mt) == "table") and mt.__index or nil
  if type(cls) ~= "table" then error("no class table") end
  local now = os.time()
  local SPEC = __SPEC__
  local BYID = {}
  for _, s in ipairs(SPEC) do
    local pid, title, w, heroes, ups = s[1], s[2], s[3], s[4], s[5]
    local guaranteeMax, guaranteeText = s[6] or 0, s[7] or ""
    local beginS = now - 86400
    local endS = now + 86400 * 3650

    local cfg = nil
    pcall(function() cfg = CData_Lottery:GetValue_ByID(pid) end)
    -- 消耗物品：m_ItemExpend 形如 "8/1"（物品8 × 1）。
    --   ★ 面板 1453 行崩在 `tenItemCfg` = mtItemData():GetItemCfgById(m_ItemExpendType)
    --   的返回值上，所以 m_ItemExpendType（**物品 id**）必须是真的 id，不能是 nil/0；
    --   m_ItemExpendNum 是「一次抽的份数」，m_NextDrawCost 是十连要几份。
    local expItem, expNum, itemRes = 0, 1, ""
    if cfg then
      local es = tostring(cfg.m_ItemExpend or "")
      local a, b = es:match("^%s*(%d+)%s*/%s*(%d+)")
      if a then expItem, expNum = tonumber(a), tonumber(b) or 1 end
      pcall(function()
        local it = CData_Item:GetValue_ByItemId(expItem)
        if it then itemRes = it.m_ItemRes or "" end
      end)
    end
    if expItem == 0 then expItem = 8 end   -- 兜底：稀有召唤水晶（池 1/2 的消耗）

    local tenCost = (expNum * 10)
    if cfg and cfg.m_ItemExpend2 then
      -- ★ 必须先把 gsub 的返回值接住再 tonumber。
      --   `tonumber((s):gsub(..))` 会被当成 tonumber(x, base) —— gsub 返回两个值，
      --   第二个是「替换次数」，于是变成 tonumber(串, 次数) → base out of range。
      --   第一版就是栽在这（报错被 pcall 吞掉，表现成「补丁没打上」）。
      local _, tail = (cfg.m_ItemExpend2 or ""):gsub("^.*/", "")
      local n = tonumber(tail)
      if n then tenCost = n end
    end

    -- ★ 池内容（模块）必须自己造：它是线上 blob 里的 mModuleCfg，
    --   字段 {iType, sTitle, sContent}；sContent 的格式与 LotteryDetails.m_HeroShow
    --   完全一样（"itemId,1,权重;…"）。内容由服务端配置生成（build() 里从 gacha 格式化），
    --   所以面板上看到的英雄列表与服务器实际会抽到的池子是**同一份数据**。
    local modCfg = {}
    if heroes and #heroes > 0 then
      modCfg[1] = { iType = 3, sTitle = "可获得英雄", sContent = heroes }
    end
    if ups and #ups > 0 then
      modCfg[2] = { iType = 2, sTitle = "UP 英雄", sContent = ups }
    end

    BYID[pid] = {
      -- 活动层字段（客户端 GetLotteryPool 会把它们转成界面层 m_*）
      PoolId = pid,
      Show = 1,
      LimitNum = 0,
      BeginTime = beginS,
      EndTime = endS,
      ShowBeginTime = beginS,
      ActivityId = pid,
      bIsComebackAct = 0,
      iShowLord = 0,
      uiPoolRedfractionWeight = w,
      CampLordChoose = 0,
      ShowFiveStar = guaranteeMax > 0 and 1 or 0,
      isShowFiveStar = guaranteeMax > 0 and 1 or 0,
      iGruaranteeCount = guaranteeMax,
      bCollaboration = 0,
      LotteryBG = "Panel_LotteryBoxes",
      sTitle = title,
      sBriefDesc = "召唤",
      sRewardView = "",
      sGruaranteeDetail = guaranteeText,
      FactionHeroShow = {},

      -- 模块（GetLotteryPool 只做浅拷贝，这几个必须在这里就有）
      mModuleCfg = modCfg,
      mGruaranteeModuleCfg = guaranteeText ~= "" and {
        [1] = { sTitle = "保底规则", sContent = guaranteeText }
      } or {},
      mGruaranteeDetailCfg = {},
    }
  end

  -- ★ 只替换**数据源**（GetLotteryPoolById / GetAllLotteryPool），
  --   **不要**替换 GetLotteryPool —— 它是 ActivityData_LotteryPool 自己的转换函数：
  --   从上面这套无前缀字段生成界面层（m_cfg = CData_Lottery:GetValue_ByID(PoolId)、
  --   m_Text = m_mLotteryName、m_Order = m_DisplayWeight、m_ItemExpendType 从
  --   m_ItemExpend 按 '/' 拆…）。上一版把 GetLotteryPool 也换成了直返，
  --   转换全丢 → 面板拿到没有 m_cfg 的残缺表 → 原生崩溃（Invalid Layer Index）。
  cls.GetLotteryPoolById = function(self, pid) return BYID[tonumber(pid) or pid] end
  cls.GetLotteryPool1   = function(self, pid) return BYID[tonumber(pid) or pid] end
  cls.GetAllLotteryPool = function(self)
    local out = {}
    for _, v in pairs(BYID) do out[#out + 1] = v end
    table.sort(out, function(a, b) return (a.PoolId or 0) < (b.PoolId or 0) end)
    return out
  end
  cls.GetAllLotteryPoolByOrder = cls.GetAllLotteryPool
  A("patched", "ok")

  local ok1, t = pcall(function() return ad:GetAllLotteryPool() end)
  A("allpool_n", ok1 and #t or ("ERR:" .. tostring(t)))
  local ok2, p = pcall(function() return ad:GetLotteryPoolById(2) end)
  A("pool2", ok2 and (p and ("OK(" .. tostring(p.sTitle) .. "," .. tostring(#p.mModuleCfg) .. "模块)")
    or "nil") or ("ERR:" .. tostring(p)))
end)
A("outer", ok and "ok" or ("ERR:" .. tostring(err):sub(1, 160)))
return table.concat(r, " ; ")
"""


def _lua_str(s):
    """Lua 字符串字面量转义。"""
    return '"%s"' % (str(s or "").replace("\\", "\\\\").replace('"', '\\"'))


def build(pool_ids=None):
    """生成补丁 Lua：把服务端卡池配置（英雄串）编进去。

    这样面板上显示的「可获得英雄」与服务器实际抽的池子是同一份数据。
    读不到 gacha 配置时退化成只有池号+标题（面板可能只显示页签）。
    """
    spec = []
    try:
        import os
        import sys
        server_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                  "WOR_Offline", "server")
        if server_dir not in sys.path:
            sys.path.insert(0, server_dir)
        import gacha
        import actserv
        for pid in (pool_ids or actserv._pool_ids()):
            pool = gacha.pool(pid)
            if not pool or not pool["heroes"]:
                continue
            heroes = actserv._hero_show_content(gacha, pool)
            ups = actserv._hero_show_content(gacha, pool, gacha.effective_up_ids(pool))
            limited = gacha.limited_guarantee_snapshot(pid)
            guarantee_max = (int(limited["maximum"])
                             if limited and not limited["claimed"] else 0)
            guarantee_text = actserv._guarantee_detail(gacha, pool)
            spec.append((pid, pool.get("name") or ("卡池 %d" % pid), 250,
                         heroes, ups, guarantee_max, guarantee_text))
    except Exception as e:  # noqa: BLE001
        print("[lottery_shim] 读卡池配置失败，用最小集: %r" % (e,))
    if not spec:
        spec = [(2, "英灵召唤", 250, "", "", 0, ""),
                (1, "天降传说", 250, "", "", 0, ""),
                (30, "神圣召唤", 250, "", "", 0, ""),
                (40001, "远古召唤", 250, "", "", 0, "")]

    rows = []
    for pid, title, w, heroes, ups, guarantee_max, guarantee_text in spec:
        rows.append("{%d,%s,%d,%s,%s,%d,%s}" % (
            pid, _lua_str(title), w, _lua_str(heroes), _lua_str(ups),
            guarantee_max, _lua_str(guarantee_text)))
    return LUA_TMPL.replace("__SPEC__", "{" + ",".join(rows) + "}")


# 兼容：import lottery_shim.LUA 的老调用
LUA = build()
