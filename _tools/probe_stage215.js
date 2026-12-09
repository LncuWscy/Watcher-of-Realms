// 阶段215：为什么 10102 之后客户端关 socket
//
// 【probe214 铁证】
//   客户端 receiveCallback_imp 的 lens 序列：
//      117, 37, 117, 0, 0, 0, 0, ...
//   前三个是登录服的三条消息；从第 4 个开始全是 0 = EOF（对端关闭）。
//
//   服务端日志显示 4106 连接一直活着，所以关闭是**客户端主动发起**的。
//   时序：10101(341B) -> 服务端回 10102 -> 客户端读到后关闭。
//
// 【假设】Net_Connect_SC 的内容让客户端判定「连接不可用」而 CloseSocket。
//   已知 handler(0x11D93A0) 会被调用 3 次（10002 一次 + 10102 两次），
//   说明分派正常，问题在 handler 内部判定。
//
// 本探针：
//   ① 挂 NetTcpSocket.CloseSocket(0x21FAA20) 抓是谁关的、什么时机
//   ② 挂 OnGameSocketConnect 的失败分支（0x16D40C3）看 bSuccess
//   ③ 记录 CloseSocket 的调用栈
(function () {
  function apply(exportsObj) {
    exportsObj.arm215 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L215 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L215.push(o); return o;
      };
      var c = { close: 0, failBr: 0 };
      var stacks = [];

      function bt(ctx) {
        try {
          return Thread.backtrace(ctx, Backtracer.ACCURATE).map(function (a) {
            var m = null;
            try { m = Process.findModuleByAddress(a); } catch (e) {}
            return m ? (m.name + '+0x' + a.sub(m.base).toString(16)) : a.toString();
          }).slice(0, 9).join(' <- ');
        } catch (e) { return 'ERR'; }
      }

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // CloseSocket
        try {
          Interceptor.attach(A(0x21FAA20), {
            onEnter: function () {
              c.close++;
              if (stacks.length < 6) {
                var s = bt(this.context);
                stacks.push({ k: 'CLOSE', n: c.close, st: s });
                L({ k: 'CLOSE', n: c.close, st: s });
              }
            }
          });
          L({ k: 'arm', n: 'CLOSE@0x21FAA20' });
        } catch (e) { L({ k: 'arm-fail', n: 'close', e: '' + e }); }

        // OnGameSocketConnect 失败分支
        try {
          Interceptor.attach(A(0x16D40C3), {
            onEnter: function () {
              c.failBr++;
              if (c.failBr <= 4) {
                var bl = -1;
                try { bl = this.context.rbx.and(0xff).toInt32(); } catch (e) {}
                L({ k: 'FAIL-BRANCH', n: c.failBr, bSuccess: bl });
              }
            }
          });
          L({ k: 'arm', n: 'FAIL@0x16D40C3' });
        } catch (e) { L({ k: 'arm-fail', n: 'fail', e: '' + e }); }

        out.ok = true;
        out.note = 'armed215(CloseSocket 归因)';
        out.log = globalThis.__L215;
        globalThis.__STAT215 = function () {
          return { close: c.close, failBr: c.failBr, stacks: stacks.slice(0, 6) };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L215;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain215 = function () {
      var a = globalThis.__L215 || [];
      globalThis.__L215 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT215 ? globalThis.__STAT215() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
