// 阶段141：接收委托是否启动 —— 4106 的 socket 有没有开始收包
//
// probe140 硬数据：
//   net  = 3    NetTcpSocket.receiveCallback_imp 只被调用 3 次（登录服的 3 个包）
//   muf  = 0    未走另一套实现
//   4106 上服务端发了 6 次握手，客户端一次都没读
//
// 连接成功后启动接收回调的链路（script.json 权威 + 静态）：
//   0x21FB8D0  NetTcpSocket.ConnectServer
//   0x21FC130  NetTcpSocket.ConnectCB
//   0x21FC1E9  call 0x89D2F0   LogOnRecv.Invoke      ← 注册接收委托（已确认存在）
//   0x89D2F0   NetTcpSocket.LogOnRecv.Invoke
//   0x21FEA30  NetTcpSocket.receiveCallback
//   0x21FEE10  NetTcpSocket.receiveCallback_imp
//
// 本探针挂 2 点（不同函数，跨度大）：
//   LORINV  0x89D2F0   LogOnRecv.Invoke（接收委托被调用）
//   RCV     0x21FEA30  receiveCallback（含 _imp 外层）
//
// 判定：
//   LORINV 在 4106 连接后命中 -> 接收已注册，只是没有数据到达（服务端/网络侧问题）
//   LORINV 零命中             -> 接收委托从未启动，客户端根本没在这个 socket 上recv
(function () {
  function apply(exportsObj) {
    exportsObj.arm141 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L141 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L141.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };

      var ga = null;
      var c = { lorinv: 0, rcv: 0 };

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        try {
          Interceptor.attach(A(0x89D2F0), {
            onEnter: function () {
              c.lorinv++;
              if (c.lorinv <= 12) L({ k: 'LOGONRECV-INVOKE', n: c.lorinv, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'LogOnRecv.Invoke@0x89D2F0' });
        } catch (e) { L({ k: 'arm-fail', n: 'lorinv', e: '' + e }); }

        try {
          Interceptor.attach(A(0x21FEA30), {
            onEnter: function () {
              c.rcv++;
              if (c.rcv <= 12) L({ k: 'RECV-CB', n: c.rcv, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'receiveCallback@0x21FEA30' });
        } catch (e) { L({ k: 'arm-fail', n: 'rcv', e: '' + e }); }

        out.ok = true;
        out.note = 'armed141(接收委托)';
        out.log = globalThis.__L141;
        globalThis.__STAT141 = function () { return { lorinv: c.lorinv, rcv: c.rcv }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L141;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain141 = function () {
      var a = globalThis.__L141 || [];
      globalThis.__L141 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT141 ? globalThis.__STAT141() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
