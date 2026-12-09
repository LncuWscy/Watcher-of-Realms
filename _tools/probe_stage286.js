// 阶段286：EventCenter.Broadcast 事件序列（确认 _RoleInit 是否走到广播）
//
// 【已知】
//   probe283：OnLuaNetworkEventCallback 收到 10102，并同步调用
//             luaMessageCallback.Invoke(10102, rspCode=0)
//   => HandlerMessage_Role_Init 必然被调用
//
// 【下一步要回答】
//   HandlerMessage_Role_Init 里最关键的一行是：
//       EventCenter.Broadcast(EventDefine.CmdId_Role_Init_SC, OnRoleInit)
//   若这条广播发生，说明 10102 业务侧已被接受，闸门在**广播之后**；
//   若没发生，说明 10102 的负载解析在 Lua 侧就失败了。
//
// 【静态】
//   EventCenterUtility.Broadcast(int eventId, object arg)   RVA 0xE192B0
//     ecx = eventId, rdx = arg
//
// 本探针：记录 Broadcast 的 eventId 序列（只记前 60 条，且只记 >=1000 的，
//         Lua 侧事件 ID 通常较大）
(function () {
  function apply(exportsObj) {
    exportsObj.arm286 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L286 = [];
      var seq = 0;
      var L = function (o) { o.t = Date.now() - T0; o.s = (++seq); globalThis.__L286.push(o); return o; };
      var n = 0;
      var hist = {};

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        Interceptor.attach(A(0xE192B0), {
          onEnter: function () {
            var id = this.context.rcx.toInt32();
            // 统计每个 eventId 出现次数
            hist[id] = (hist[id] || 0) + 1;
            // 只记录 5000 以上（Lua 事件区）或第一次出现的
            if (id < 0) return;
            if (n >= 60) return;
            n++;
            L({ k: 'BC', id: id, cnt: hist[id] });
          }
        });
        L({ k: 'arm', n: 'Broadcast@0xE192B0' });

        out.ok = true;
        out.note = 'armed286(EventCenter 事件序列)';
        out.log = globalThis.__L286;
        globalThis.__HIST286 = hist;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L286;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain286 = function () {
      var a = globalThis.__L286 || [];
      globalThis.__L286 = [];
      var h = globalThis.__HIST286 || {};
      // 只返回次数 >=2 的，避免噪声
      var big = {};
      for (var k in h) { if (h[k] >= 2) big[k] = h[k]; }
      return JSON.stringify({ log: a, hist: big });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
