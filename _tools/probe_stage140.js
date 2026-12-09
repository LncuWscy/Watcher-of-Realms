// 阶段140：4106 上的字节客户端到底读没读 —— socket 读层直接观测
//
// probe137 重测（9110 已收敛）结果：
//   flag0 = 1782 / flag1 = 0    m_bNetConnectSuccess 依然恒 0
//   sdIn=1 rawIn=0                SendData 仍只被调用一次且未落 socket
//   4106 连接仍 6 秒断开重连      = RECONNECT_TIMEOUT，客户端在等服务端先说话
//
// 已知：服务端发出的握手包确实被 AESDecrypt 成功解密（probe122 decOk=6）。
// 问题只剩一个：解密后有没有被投递到游戏服消息处理。
//
// 本探针在 socket 读层观测，判定「字节被读进来了没有」：
//   NETRCV 0x21FEE10  NetTcpSocket.receiveCallback_imp   （已知仅 3 次，全是登录服）
//   MUFRCV 0x111F4D0  MufTcpSocket.receiveCallback_imp   （从未命中，复测）
//   LSRCV  0xFCC330   LoginSocketOnRecv                  （读进来的包走哪个回调）
//
// 同时记录每次收包的长度与耗时，区分登录服 3 包与 4106 的握手包。
(function () {
  function apply(exportsObj) {
    exportsObj.arm140 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L140 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L140.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };

      var ga = null;
      var c = { net: 0, muf: 0, ls: 0 };

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        try {
          Interceptor.attach(A(0x21FEE10), {
            onEnter: function () {
              c.net++;
              if (c.net <= 12) {
                var o = { k: 'NET-RECV', n: c.net, tid: tid() };
                try { o.len = this.context.rdx.toInt32(); } catch (e) {}
                try { o.this_sock = this.context.rcx.toString(); } catch (e) {}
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
              if (c.muf <= 12) {
                var o = { k: 'MUF-RECV', n: c.muf, tid: tid() };
                try { o.len = this.context.rdx.toInt32(); } catch (e) {}
                L(o);
              }
            }
          });
          L({ k: 'arm', n: 'MufTcpSocket.receiveCallback_imp@0x111F4D0' });
        } catch (e) { L({ k: 'arm-fail', n: 'muf', e: '' + e }); }

        try {
          Interceptor.attach(A(0xFCC330), {
            onEnter: function () {
              c.ls++;
              if (c.ls <= 12) L({ k: 'LS-RECV', n: c.ls, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'LoginSocketOnRecv@0xFCC330' });
        } catch (e) { L({ k: 'arm-fail', n: 'ls', e: '' + e }); }

        out.ok = true;
        out.note = 'armed140(socket读层)';
        out.log = globalThis.__L140;
        globalThis.__STAT140 = function () { return { net: c.net, muf: c.muf, ls: c.ls }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L140;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain140 = function () {
      var a = globalThis.__L140 || [];
      globalThis.__L140 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT140 ? globalThis.__STAT140() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
