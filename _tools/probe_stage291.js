// 阶段291：加载流程节点 —— RoleInit 节点的真正阻塞点
//
// 【本轮静态突破（logic.bin 解密流）】
//   Job_LoadingFlow_RoleInit_Impl 是加载流程图的一个**可阻塞节点**：
//     if mtActivityData:ModuleControl_IsUnderAgeProtectBlocked() then
//         log.info("Job_LoadingFlow_RoleInit_Impl blocked by underage protect")
//         ...
//         return  -- Status 保持非 Success，节点不完成
//     end
//     if mtActivityData:ModuleControl_IsUnderAgeProtectPending() then
//         ModuleControl_AddUnderAgeProtectDecisionCallback(...)
//         log.info("Job_LoadingFlow_RoleInit_Impl waiting underage protect decision")
//         ...
//     end
//
//   _TryCompleteRoleInit:
//     requestId = mtPlayerData:SendMessage_Role_Init()   -- 发 10101
//     roleInitRequestId = requestId
//     ... 等 requestId 的回调 ...
//     BuglyProManager:PutUserData("loading_step", "role_init_done")
//
// 【本探针】
//   ① LuaEventCenterImpl.PreBroadcast(ecx=this, edx=eventId)  RVA 0xFE3080
//      -> 看 _RoleInit 是否广播了 CmdId_Role_Init_SC(10102)
//   ② ModuleControl_IsUnderAgeProtectBlocked / Pending 是否有 C# 实现
//      （若为 Lua 函数则 hook 不到，靠 ① 间接判断）
(function () {
  function apply(exportsObj) {
    exportsObj.arm291 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L291 = [];
      var seq = 0;
      var L = function (o) { o.t = Date.now() - T0; o.s = (++seq); globalThis.__L291.push(o); return o; };
      var n = 0;

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // ① PreBroadcast(int eventId): rcx=this, edx=eventId
        Interceptor.attach(A(0xFE3080), {
          onEnter: function () {
            if (n >= 80) return;
            n++;
            var o = { k: 'PB', n: n };
            try { o.eid = this.context.rdx.toInt32(); } catch (e) {}
            L(o);
          }
        });
        L({ k: 'arm', n: 'PreBroadcast@0xFE3080' });

        // ② DoInvoke(int argc) —— Lua 函数真正被调用的点，能看到调用频度
        var d2 = 0;
        Interceptor.attach(A(0xFE2F30), {
          onEnter: function () {
            d2++;
          }
        });
        L({ k: 'arm', n: 'DoInvoke@0xFE2F30' });

        out.ok = true;
        out.note = 'armed291(加载流程节点)';
        out.log = globalThis.__L291;
        globalThis.__STAT291 = function () { return { doInvoke: d2, pb: n }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L291;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain291 = function () {
      var a = globalThis.__L291 || [];
      globalThis.__L291 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT291 ? globalThis.__STAT291() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
