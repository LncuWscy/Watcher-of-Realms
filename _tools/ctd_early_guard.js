// CTD 早期安全桩 —— 抢在 main.lua:108 的第一次 ShowUI 之前立桩。
// 崩溃链（客户 dump）：main.lua:108 -> ShowUI:380 -> mtCTDData -> CTDData.ctor:38
//   -> SetMatchState:331 -> 0xC0000005 -> 卡在加载条 64%。
// 这个脚本在游戏进程刚 spawn 时 attach（launch 阶段），只 hook LuaEnv.Tick，
// 第一次 Tick 就把 CTD 桩 load+pcall 进去，随后立刻 detach —— 不留常驻 hook，
// 避免和握手后 probe_stage312.js 的 hook 叠加。
(function () {
  function ga() { return Process.getModuleByName('GameAssembly.dll'); }
  function layout() {
    var size = ga().size;
    if (size === 99524608) {  // 1.6.46
      return { version:'1.6.46', tick: 0x24BF020, doInvoke: 0xEEA540, preBroadcast: 0xEEA690,
               load: 0x353F230, pcall: 0x353E250, gettop: 0x353D900, tolstring: 0x353E5C0 };
    }
    return { version:'1.6.39', tick: 0x1D713C0, doInvoke: 0xFE2F30, preBroadcast: 0xFE3080,
             load: 0x1D6CDD0, pcall: 0x1D6BDF0, gettop: 0x1D6B4A0, tolstring: 0x1D6C160 };  // 1.6.39
  }
  var LUA_SOURCE = '------------------------------------------------------------------------------\n-- CTD / 协作房间（Cooperate）安全桩 —— 2026-12-07 客户「卡 64%」的真正原因\n--\n-- 【证据】客户 dump（Watcher of Realms.exe.14384.dmp）里挖出来的 Lua traceback：\n--     UI/Common/UIStatic.lua:380      in function \'ShowUI\'\n--     common/Managers.lua:779         in function \'mtCTDData\'\n--     common/RequireEx.lua:44         in function \'require\'\n--     [C]                             in upvalue \'oldRequire\'\n--     GameData/CTDData.lua:38         in method \'ctor\'\n--     GameData/CTDData.lua:331        in method \'SetMatchState\'   <-- 崩在这里\n--   紧接着是 0xC0000005（读 0x7ff86d2eba10）@ 0x7ff81f7d5afe，进程直接死。\n--\n-- 【机制】UIStatic.ShowUI 每次开界面都会执行\n--     if mtCTDData():TryToBlockFormSquads() then ... end\n--   于是第一次 ShowUI 就把 CTDData 懒加载起来；ctor 里 SetMatchState 打到 nil，\n--   客户端在「正在为您构建泰亚魔幻大陆」那一步（加载条 64%）直接崩 ——\n--   玩家看到的不是「报错」，而是画面永远停住。\n--\n-- 【为什么可以直接空实现】离线私服一条 CTD 协议都没实现（服务端全库没有 CTD /\n--   Cooperate 的任何 op），这个模块本来就没有任何可用数据。与其让它半死不活地\n--   构造然后崩进程，不如让它「功能关闭 + 方法齐全、全部返回 nil」：\n--     · TryToBlockFormSquads 返回 false ⇒ 不拦编队（ShowUI 里那句条件直接跳过）\n--     · IsCTDFuncOpen / IsCTDCalendarOpen / … 全 false ⇒ 入口不显示、不拉起协作战\n--   注意 __index 故意返回「一个返回 nil 的函数」而不是 nil：这样任何漏写的方法\n--   被 :调用() 也只是拿到 nil，不会抛 "attempt to call a nil value"（那就是这次崩溃的形态）。\n------------------------------------------------------------------------------\ndo\n  if not rawget(_G, \'__WOR_CTD_SAFE\') then\n    local stub = {}\n\n    -- 入口 / 状态判定：一律关闭\n    stub.IsCTDFuncOpen           = function() return false end\n    stub.IsCTDCalendarOpen       = function() return false end\n    stub.IsCTDShopOpen           = function() return false end\n    stub.IsCTDActivityHallOpen   = function() return false end\n    stub.IsCTDStage              = function() return false end\n    stub.IsNeedShowMatchDetail   = function() return false end\n    stub.TryToBlockFormSquads    = function() return false end\n\n    -- 行为入口：全部空转\n    stub.TryToOpenCTD            = function() return end\n    stub.TryToStartBattle        = function() return end\n    stub.SetMatchState           = function() return end\n    stub.SetBeginType            = function() return end\n    stub.CheckMatchState         = function() return end\n    stub.CheckStageEndlessMode   = function() return end\n    stub.Reset                   = function() return end\n    stub.RefreshCurrentRoomIndexAndData = function() return end\n    stub.RefreshCurrentRoomDamage = function() return end\n    stub.RefreshPassStages       = function() return end\n    stub.SetCurrentSelectedIndex = function() return end\n    stub.SetInviteLoc            = function() return end\n    stub.InitData                = function() return end\n\n    -- 查询类：返回无害的空值\n    stub.GetCurrentCTDGroupExtensionId = function() return nil end\n    stub.GetRewardTimesAvailable = function() return 0 end\n    stub.GetCurrentRoomInfo      = function() return nil end\n    stub.GetCurrentRoomIndex     = function() return 0 end\n    stub.GetCurrentMaxIndex      = function() return 0 end\n    stub.GetCurrentRoomId        = function() return 0 end\n    stub.GetCurrentRoomDamage    = function() return 0 end\n    stub.GetCurrentSelectedIndex = function() return 0 end\n    stub.GetPassedIndex          = function() return 0 end\n    stub.GetRoomIndexByRoomId    = function() return 0 end\n    stub.GetCurrentRoomConfigs   = function() return nil end\n    stub.GetCurrentScheduleData  = function() return nil end\n    stub.GetCurrentSysInfo       = function() return nil end\n    stub.GetShopData             = function() return nil, nil end\n    stub.GetBattleSettlement     = function() return nil end\n    stub.GetMessageCTDGetInit    = function() return nil end\n    stub.GetRoleProfile          = function() return nil end\n    stub.GetRecruitmentList      = function() return nil, nil end\n    stub.GetInviteLockList       = function() return nil end\n\n    -- 发协议：全部丢弃（服务端本来也没实现）\n    stub.SendMessageCTDGetInit           = function() return end\n    stub.SendMessage_CTD_TriggerSettlementAsync = function() return end\n    stub.SendMessageCTDCreateRoom        = function() return end\n    stub.SendMessageCTDLeaveRoom         = function() return end\n    stub.SendMessageCTDPostRecruitment   = function() return end\n    stub.SendMessageCTDGetInviteList     = function() return end\n    stub.SendMessageCTDInviteToRoom      = function() return end\n    stub.SendMessageCTDJoinRoom          = function() return end\n    stub.SendMessageCTDStartMatch        = function() return end\n    stub.SendMessageCTDStartBattle       = function() return end\n    stub.SendMessageCTDKickPlayer        = function() return end\n    stub.SendMessageCTDChangeStage       = function() return end\n    stub.SendMessageCTDCancelMatch       = function() return end\n    stub.SendMessageCTDGetRank           = function() return end\n    stub.SendMessageCTDGetShop           = function() return end\n    stub.SendMessageCTDGetRecruitmentList = function() return end\n    stub.SendMessage_CTD_ShopBuyAsync    = function() return end\n    stub.ClearCurrentRoomId              = function() return end\n    stub.ClearCurrentRoomInfo            = function() return end\n\n    setmetatable(stub, {__index = function() return function() return nil end end})\n\n    local function getStub() return stub end\n    -- Managers.lua 里 mtCTDData 是**全局函数**（同 mtStageData / mtPlayerData 一族），\n    -- 覆盖全局即可让所有调用点（82 处）全部命中桩。\n    _G.mtCTDData = getStub\n    -- 兜底：万一某个模块把 Managers 表缓存下来了，也把它那份换掉。\n    pcall(function()\n      local mm = rawget(_G, \'Managers\')\n      if type(mm) == \'table\' and rawget(mm, \'mtCTDData\') ~= nil then\n        mm.mtCTDData = getStub\n      end\n    end)\n\n    -- ★2026-12-08 复发根因：崩溃链这次走 functions.lua:334 → require("GameData/CTDData")\n    --   → ctor:38 → SetMatchState:331，绕过了 mtCTDData 全局桩。把 package.loaded\n    --   里的 CTDData 类也换成安全类，任何 require 路径都拿不到真类。\n    pcall(function()\n      local function safeClass()\n        local cls = {}\n        cls.__index = cls\n        -- 单例：new()/GetInstance() 都返回同一个安全实例\n        local inst = setmetatable({}, {__index = function(_, k)\n          if k == \'ctor\' then return function() return end end\n          return function() return nil end\n        end})\n        inst.ctor = function() return end\n        inst.SetMatchState = function() return end\n        inst.TryToBlockFormSquads = function() return false end\n        function cls:new(...) return inst end\n        function cls.ctor(self, ...) return end\n        function cls.GetInstance() return inst end\n        setmetatable(cls, {__index = function(_, k) return function() return nil end end})\n        return cls\n      end\n      local SC = safeClass()\n      local loaded = package and package.loaded\n      if loaded then\n        -- 覆盖所有可能的 require key（斜杠/点/短名）\n        for _, key in ipairs({\n          \'GameData/CTDData\', \'GameData.CTDData\', \'CTDData\',\n          \'GameData/CTDData.lua\', \'Lua/GameData/CTDData\'\n        }) do\n          loaded[key] = SC\n        end\n      end\n      -- 有些 require 包装器缓存到全局，也一并换掉\n      if rawget(_G, \'CTDData\') ~= nil then _G.CTDData = SC end\n    end)\n\n    rawset(_G, \'__WOR_CTD_SAFE\', {version = 1})\n  end\nend\n';
  // ★修复：游戏刚 spawn 时 GameAssembly.dll 还没加载，直接 ga().base 会抛异常
  //   （旧版就是在这里静默失败，桩没装上却报告"已挂载"）。用模块观察器等它加载。
  var done = false, installed = false, armed = false;
  function mark(msg) { console.log('[ctd_early] ' + msg); }
  function armHooks() {
    if (armed) return;
    try {
      // ★先确认 GameAssembly.dll 已加载再锁 armed：程序刚 spawn 时模块还没进来，
      //   ga() 会抛异常。原版在 try 之前就 armed=true，导致 onAdded 回调被
      //   if(armed)return 直接吞掉，桩永远装不上 —— 客户机照样卡 64%。
      var b = ga().base, o = layout();
      armed = true;  // 到这里模块确实在，才允许后续回调跳过
      var load = new NativeFunction(b.add(o.load), 'int', ['pointer','pointer','int','pointer']);
      var pcall = new NativeFunction(b.add(o.pcall), 'int', ['pointer','int','int','int']);
      var gettop = new NativeFunction(b.add(o.gettop), 'int', ['pointer']);
      var tolstring = new NativeFunction(b.add(o.tolstring), 'pointer', ['pointer','int','pointer']);
      function toUtf8(s) {
        var out = [];
        for (var i = 0; i < s.length; i++) {
          var c = s.charCodeAt(i);
          if (c < 0x80) out.push(c);
          else if (c < 0x800) out.push(0xC0|(c>>6), 0x80|(c&0x3F));
          else out.push(0xE0|(c>>12), 0x80|((c>>6)&0x3F), 0x80|(c&0x3F));
        }
        return out;
      }
      function install(L, tag) {
        // 入参 L 已由 hook 的 ctx.rcx.add(0x10).readPointer() 取出（与旧版一致）。
        if (installed || !L || L.isNull()) return;
        var top = gettop(L);
        var bytes = toUtf8(LUA_SOURCE);
        var buf = Memory.alloc(0x20 + bytes.length + 8);
        for (var i = 0; i < bytes.length; i++) buf.add(0x20 + i).writeU8(bytes[i]);
        var rc = load(L, buf, bytes.length, Memory.allocUtf8String('@ctd_early'));
        if (rc !== 0) { mark('load failed rc=' + rc + ' @' + tag); return; }
        var prc = pcall(L, 0, 0, 0);
        if (prc !== 0) {
          try {
            var lb=Memory.alloc(8); lb.writeU64(0);
            var sp=tolstring(L,-1,lb); var n=lb.readU64().toNumber();
            var msg=(sp&&!sp.isNull()&&n>0&&n<4096)?Array.from(new Uint8Array(sp.readByteArray(n))).map(function(x){return String.fromCharCode(x);}).join(''):'';
            mark('pcall failed @' + tag + ': ' + msg);
          } catch(e0) {}
          return;
        }
        installed = true;
        mark('OK stub installed @' + tag + ' (ver=' + o.version + ')');
      }
      // 三个高频入口，谁先来用谁；装完即停，不与 probe_stage312 冲突。
      Interceptor.attach(b.add(o.tick), { onEnter: function(ctx){
        if (!installed) install(ctx.rcx.add(0x10).readPointer(), 'Tick');
      }});
      Interceptor.attach(b.add(o.doInvoke), { onEnter: function(ctx){
        if (!installed) try { install(ctx.rcx.add(0x10).readPointer(), 'DoInvoke'); } catch(e){}
      }});
      Interceptor.attach(b.add(o.preBroadcast), { onEnter: function(ctx){
        if (!installed) try { install(ctx.rcx.add(0x10).readPointer(), 'PreBroadcast'); } catch(e){}
      }});
      mark('hooks armed');
    } catch (e) { mark('arm error: ' + e); }
  }
  // 立即试一次；失败则等模块加载事件
  try { armHooks(); } catch (e) { mark('init error: ' + e); }
  try {
    Process.attachModuleObserver({ onAdded: function(module) {
      if (module.name.toLowerCase() === 'gameassembly.dll') {
        try { armHooks(); } catch (e) { mark('onAdded arm error: ' + e); }
      }
    }});
  } catch (e) { mark('observer error: ' + e); }
})();
