// 阶段241：谁在要求重连 —— 连接健康但业务层主动 Close
//
// 【probe240 快照（10008 时刻）】
//   state          = 2  (Connected)
//   connectFailed  = 0
//   recvFailed     = 0
//   sendFailed     = 0
//   socketNull     = 0
//   lifecycle      = 1
//   => 连接完全健康，不是网络故障
//
// 【结论】
//   客户端是「业务层判定握手不完整 → 主动重建连接」。
//   5 条消息都收到了，但内容不满足某个校验。
//
// 本探针：抓「主动 Close」的调用栈，看是哪个业务函数决定的。
(function () {
  function apply(exportsObj) {
    exportsObj.arm241 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L241 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L241.push(o); return o;
      };
      var c = { close: 0 };
      var stacks = [];

      function bt(ctx) {
        try {
          return Thread.backtrace(ctx, Backtracer.ACCURATE).map(function (a) {
            var m = null;
            try { m = Process.findModuleByAddress(a); } catch (e) {}
            return m ? (m.name + '+0x' + a.sub(m.base).toString(16)) : a.toString();
          }).slice(0, 12).join(' <- ');
        } catch (e) { return 'ERR'; }
      }

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // NetTcpSocket.Close / CloseSocket
        var SITES = [
          [0x21FAA20, 'CloseSocket'],
          [0x21FAB80, 'Close'],
          [0x21FAC00, 'Disconnect'],
        ];
        for (var i = 0; i < SITES.length; i++) {
          (function (rva, name) {
            try {
              Interceptor.attach(A(rva), {
                onEnter: function () {
                  c.close++;
                  if (stacks.length < 3) {
                    var s = bt(this.context);
                    stacks.push({ k: name, st: s });
                    L({ k: 'CLOSE-' + name, n: c.close, st: s });
                  }
                }
              });
              L({ k: 'arm', n: name + '@0x' + rva.toString(16) });
            } catch (e) {
              L({ k: 'arm-fail', n: name, e: '' + e });
            }
          })(SITES[i][0], SITES[i][1]);
        }

        out.ok = true;
        out.note = 'armed241(主动 Close 归因)';
        out.log = globalThis.__L241;
        globalThis.__STAT241 = function () { return { close: c.close, stacks: stacks.slice(0, 3) }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L241;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain241 = function () {
      var a = globalThis.__L241 || [];
      globalThis.__L241 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT241 ? globalThis.__STAT241() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
