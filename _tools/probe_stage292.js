// 阶段292：Lua 函数调用追踪 —— HandlerMessage_Role_Init 到底有没有进
//
// 【已知】
//   probe283：OnLuaNetworkEventCallback 收到 10102，并调用 Invoke(10102,0)
//   probe291：PreBroadcast 只出现 eid=25(NetConnectSuccess)、152，没有 RoleInit 事件
//   => 两种可能：
//        (a) Invoke 进去了，但 HandlerMessage_Role_Init 内部提前 return
//        (b) Invoke 的 function ref 不是 Role_Init 的 handler
//
// 【本探针】直接抓 xLua 的函数调用：
//   LuaEventCenterImpl.DoInvoke(int argc)  RVA 0xFE2F30  —— xLua 每次调 Lua 函数都过它
//   LuaEnv.lua_tostring / lua_gettop 无用；改用「统计 DoInvoke 的次数变化」+
//   「抓 Invoke 的 messageId 与 SdpString 长度」
//
// 另外一个更直接的观测点：
//   LuaNetworkManager.luaMessageCallback 是 MulticastDelegate，
//   在 Arm 后读它的 _invocationList 长度，看注册了几个 handler。
(function () {
  function apply(exportsObj) {
    exportsObj.arm292 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L292 = [];
      var seq = 0;
      var L = function (o) { o.t = Date.now() - T0; o.s = (++seq); globalThis.__L292.push(o); return o; };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };
        var doInvoke = 0;
        var pb = 0;
        var inv = 0;
        var lastD = 0;
        var lastPb = 0;

        // ① xLua 调用 Lua 函数的总入口
        Interceptor.attach(A(0xFE2F30), { onEnter: function () { doInvoke++; } });

        // ② 事件广播
        Interceptor.attach(A(0xFE3080), {
          onEnter: function () {
            pb++;
            try {
              var id = this.context.rdx.toInt32();
              if (pb <= 60) L({ k: 'PB', id: id, dInvoke: doInvoke });
            } catch (e) {}
          }
        });

        // ③ luaMessageCallback.Invoke：把 scBytes 的「真实长度」取对
        //    参数：rcx=this, rdx=messageId, r8=&scBytes(SdpString 值, 16B), r9=rspCode
        //    SdpString 布局按 dump 常见形态试两种：{len@0,data@8} 与 {data@0,len@8}
        Interceptor.attach(A(0x205D6E0), {
          onEnter: function () {
            inv++;
            if (inv > 20) return;
            var o = { k: 'INV', n: inv, dInvoke: doInvoke };
            try { o.mid = this.context.rdx.toInt32(); } catch (e) {}
            try { o.code = this.context.r9.toInt32(); } catch (e) {}
            try {
              var sp = this.context.r8;
              o.a0 = sp.readPointer().toString();       // 若 data 在 0
              o.a8 = sp.add(8).readPointer().toString(); // 若 data 在 8
            } catch (e) { o.ptr = 'ERR'; }
            L(o);
          }
        });

        // ④ 每秒采样 DoInvoke 增量（看 Lua 是否还在跑）
        globalThis.__T292 = setInterval(function () {
          if (doInvoke !== lastD || pb !== lastPb) {
            L({ k: 'TICK', dInvoke: doInvoke, dDelta: doInvoke - lastD, pb: pb });
            lastD = doInvoke;
            lastPb = pb;
          }
        }, 1000);

        out.ok = true;
        out.note = 'armed292(Lua 调用追踪)';
        out.log = globalThis.__L292;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L292;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain292 = function () {
      var a = globalThis.__L292 || [];
      globalThis.__L292 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
