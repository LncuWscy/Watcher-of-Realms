// 阶段219：10008 在 Net 层的路由 —— 从 msgid 到 handler 的完整链路
//
// 【已知】
//   · 10008 确实到达客户端（probe218: recv ok=4, bytes 含 39/241）
//   · Unpack(0x2E54740) 与 Handler(0x11D9A50) 零命中
//   · 10002/10102 的 handler 命中 3 次（probe209）
//
// 【本探针】
//   在 Net 层分派的关键位置布点，看 10008 走到哪一步断掉：
//     0x16D4180  OnGameServerMsgReceive 入口     —— msgid 第一现场
//     0x21FCFF0  NetTcpSocket.HandleReturnMessage —— 出队
//     0x21FEE10  receiveCallback_imp              —— socket 交付
//   并把每次调用的 msgid 与 rspcode 记下来，形成完整链路。
(function () {
  function apply(exportsObj) {
    exportsObj.arm219 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L219 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L219.push(o); return o;
      };
      var c = { hr: 0, onrecv: 0 };
      var hrMsgs = [];
      var onrecvMsgs = [];

      function readMsgId(p) {
        try {
          if (!p || p.isNull()) return -1;
          return p.add(0x1c).readS32();
        } catch (e) {
          return -999;
        }
      }

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // ① HandleReturnMessage：队列里取出的 ReturnMsg
        try {
          Interceptor.attach(A(0x21FCFF0), {
            onEnter: function () {
              c.hr++;
              var self = this.context.rcx;
              var q = null, n = -1;
              try { q = self.add(0xa0).readPointer(); } catch (e) {}
              try {
                if (q && !q.isNull()) n = q.add(0x20).readS32();
              } catch (e) {}
              if (hrMsgs.length < 60) hrMsgs.push('n=' + n);
            }
          });
          L({ k: 'arm', n: 'HR@0x21FCFF0' });
        } catch (e) { L({ k: 'arm-fail', n: 'hr', e: '' + e }); }

        // ② OnGameServerMsgReceive：msgid 现场
        try {
          Interceptor.attach(A(0x16D4180), {
            onEnter: function () {
              c.onrecv++;
              var mid = readMsgId(this.context.rcx);
              if (onrecvMsgs.length < 60) onrecvMsgs.push(mid);
            }
          });
          L({ k: 'arm', n: 'ONRECV@0x16D4180' });
        } catch (e) { L({ k: 'arm-fail', n: 'onrecv', e: '' + e }); }

        out.ok = true;
        out.note = 'armed219(10008 路由链)';
        out.log = globalThis.__L219;
        globalThis.__STAT219 = function () {
          return { hrN: c.hr, hr: hrMsgs.slice(0, 60),
                   onrecvN: c.onrecv, ids: onrecvMsgs.slice(0, 60) };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L219;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain219 = function () {
      var a = globalThis.__L219 || [];
      globalThis.__L219 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT219 ? globalThis.__STAT219() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
