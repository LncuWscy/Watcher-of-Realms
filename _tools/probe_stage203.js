// 阶段203：客户端收到 Net_Connect_SC(10002) 后做了什么
//
// 【当前状态（stage189 实测）】
//   · 服务端回 10002（27B 明文，Cmd_Net_Connect_SC(SBeg7, Str0=LOCALKEY, Pos0=6, SEnd8)）
//   · 客户端每 6 秒重发一次 10001（180~183B，seq 递增），不再发心跳
//   · Player.log 无任何异常
//   => 应答结构被接受了（不抛异常），但业务状态没有推进（仍在等）
//
// 需要确认：
//   A) Handler_Net_Connect_SC.HandleMessage(0x11D93A0) 是否被调用
//   B) NetworkUtils.OnGameServerMsgReceive(0x16D4180) 是否收到 10002
//   C) NetTcpSocket.receiveCallback_imp(0x21FEE10) 是否交付
//
// 挂 3 点（跨函数，间距大）：
//   ONRECV 0x16D4180
//   HND    0x11D93A0
//   RCV    0x21FEE10
(function () {
  function apply(exportsObj) {
    exportsObj.arm203 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L203 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L203.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };
      var c = { rcv: 0, onrecv: 0, hnd: 0 };
      var lens = [];

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // ① socket 交付
        try {
          Interceptor.attach(A(0x21FEE10), {
            onEnter: function () {
              c.rcv++;
              var n = -1;
              try { n = this.context.r8.toInt32(); } catch (e) {}
              if (lens.length < 20) lens.push(n);
              if (c.rcv <= 10) L({ k: 'RCV', n: c.rcv, bytes: n, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'RCV@0x21FEE10' });
        } catch (e) { L({ k: 'arm-fail', n: 'rcv', e: '' + e }); }

        // ② Net 层分发
        try {
          Interceptor.attach(A(0x16D4180), {
            onEnter: function () {
              c.onrecv++;
              var mid = -1;
              try {
                var p = this.context.rcx;
                if (p && !p.isNull()) mid = p.add(0x1c).readS32();
              } catch (e) {}
              if (c.onrecv <= 12) L({ k: 'ONRECV', n: c.onrecv, msgid: mid, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'ONRECV@0x16D4180' });
        } catch (e) { L({ k: 'arm-fail', n: 'onrecv', e: '' + e }); }

        // ③ 业务 handler
        try {
          Interceptor.attach(A(0x11D93A0), {
            onEnter: function () {
              c.hnd++;
              if (c.hnd <= 6) L({ k: 'HANDLE-SC', n: c.hnd, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'HND@0x11D93A0' });
        } catch (e) { L({ k: 'arm-fail', n: 'hnd', e: '' + e }); }

        out.ok = true;
        out.note = 'armed203(10002 到达链)';
        out.log = globalThis.__L203;
        globalThis.__STAT203 = function () {
          return { rcv: c.rcv, onrecv: c.onrecv, hnd: c.hnd, lens: lens.slice(0, 20) };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L203;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain203 = function () {
      var a = globalThis.__L203 || [];
      globalThis.__L203 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT203 ? globalThis.__STAT203() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
