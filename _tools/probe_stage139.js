// 阶段139：两套 TCP 实现对比 —— 游戏服可能走 MufTcpSocket 而非 NetTcpSocket
//
// probe138 决定性数据：
//   rawrcv = 3    NetTcpSocket.receiveCallback_imp 只被调用 3 次
//   lsMsgs = [2, 0, 8, 0, 6, 0]   全部是登录服的 msgid（Auth=2/公告=8/CheckUpgrade=6）
//   gssrv  = 0
//   而服务端在 4106 上发了 3 个握手包 -> 客户端一个都没读
//
// 关键线索：客户端有两套独立 TCP 实现（script.json 权威）：
//   NetTcpSocket.receiveCallback_imp  0x21FEE10
//   MufTcpSocket.receiveCallback_imp  0x111F4D0   ← 之前从未观测过
//   （MufTcpSocket 命名与 libmoba 的 MUF 网络栈对应，游戏服很可能用它）
//
// 本探针挂 2 点（不同模块区域，跨度极大）：
//   NETRCV  0x21FEE10  NetTcpSocket.receiveCallback_imp
//   MUF-RCV 0x111F4D0  MufTcpSocket.receiveCallback_imp
//
// 判定：
//   MUF-RCV 命中 -> 游戏服走 MUF 栈，之前所有基于 NetTcpSocket 的结论都要在新栈上重做
//   两者都零 -> 游戏服 socket 用的是第三种实现
(function () {
  function apply(exportsObj) {
    exportsObj.arm139 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L139 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L139.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };

      var ga = null;
      var c = { net: 0, muf: 0 };

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        try {
          Interceptor.attach(A(0x21FEE10), {
            onEnter: function () {
              c.net++;
              if (c.net <= 8) {
                var o = { k: 'NET-RECV', n: c.net, tid: tid() };
                try { o.len = this.context.rdx.toInt32(); } catch (e) {}
                L(o);
              }
            }
          });
          L({ k: 'arm', n: 'NetTcpSocket.receiveCallback_imp@0x21FEE10' });
        } catch (e) { L({ k: 'arm-fail', n: 'net', e: '' + e }); }

        try {
          Interceptor.attach(A(0x111F4D0), {
            onEnter: function () {
              c.muf++;
              if (c.muf <= 8) {
                var o = { k: 'MUF-RECV', n: c.muf, tid: tid() };
                try { o.len = this.context.rdx.toInt32(); } catch (e) {}
                L(o);
              }
            }
          });
          L({ k: 'arm', n: 'MufTcpSocket.receiveCallback_imp@0x111F4D0' });
        } catch (e) { L({ k: 'arm-fail', n: 'muf', e: '' + e }); }

        out.ok = true;
        out.note = 'armed139(两套TCP对比)';
        out.log = globalThis.__L139;
        globalThis.__STAT139 = function () { return { net: c.net, muf: c.muf }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L139;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain139 = function () {
      var a = globalThis.__L139 || [];
      globalThis.__L139 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT139 ? globalThis.__STAT139() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
