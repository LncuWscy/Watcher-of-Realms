// 阶段154：把 send 的句柄与 socket 对象对上 —— 133 次写到底进了哪条连接
//
// probe153 硬数据：
//   send = 133, sendOk = 133, sendErr = 0   系统调用层全部成功
//   hex 抓到 '02 00 00 34 45 fd 22 79 ...'  即 len=0x34 的加密帧
//   wsas = 4, wsasOk = 4
// 但服务端 4106 从头到尾只记录 "peer closed"，一个字节都没收到。
//
// => 两种可能，必须分辨：
//   A) 这些 send 的对象是**登录服 4000**（登录服已关闭，send 仍返回成功但数据丢弃）
//   B) 游戏服 socket 的 send 成功了，但服务端读线程没在跑（服务端 bug）
//
// 判定手段：把 ws2_32!send 的第一个参数（SOCKET 句柄）与
//   NetTcpSocket._Socket 内部的 m_Handle 对账。
//   .NET Socket 包装类：_Socket(+0x78) -> 内部 SafeSocketHandle -> m_socket句柄
//   实际操作上更稳的办法：记录每个 send 的 SOCKET 句柄，同时记录
//   OnGameSocketConnect 时的 socket 句柄，再看 send 的句柄集合里有没有它。
//
// 另外同时验证：CheckSendMsgWindow 缓存去重是否把握手应答吞掉了
//   （probe131 曾测到 cache=24 hit=23）。
(function () {
  function apply(exportsObj) {
    exportsObj.arm154 = function (fixMode) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L154 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L154.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };
      var u8 = function (p, off) {
        try { if (p && !p.isNull()) return p.add(off).readU8(); } catch (e) {}
        return -1;
      };
      var hexp = function (p) { try { return p.toString(); } catch (e) { return '?'; } };
      var FIX = !(fixMode === false || fixMode === 'false' || fixMode === 0 || fixMode === '0');

      var c = { fix: 0, send: 0, gsend: 0 };
      var handles = {};       // SOCKET 句柄 -> 次数
      var frameHex = [];      // 记录 >=30B 的帧头（真协议帧）
      var gameSockHandle = null;

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // ① 强制同步读
        try {
          Interceptor.attach(A(0x21FD985), {
            onEnter: function () {
              var self = this.context.rdi;
              if (FIX && u8(self, 0x4e) === 0) {
                try { self.add(0x4e).writeU8(1); c.fix++; } catch (e) {}
              }
            }
          });
          L({ k: 'arm', n: 'FIX@0x21FD985', fix: FIX });
        } catch (e) { L({ k: 'arm-fail', n: 'fix', e: '' + e }); }

        // ② ws2_32!send：记录 SOCKET 句柄 + 帧头
        var ws2 = null;
        try { ws2 = Process.getModuleByName('ws2_32.dll'); } catch (e) {
          try { ws2 = Process.getModuleByName('WS2_32.dll'); } catch (e2) {}
        }
        if (ws2) {
          var pSend = null;
          try { pSend = ws2.getExportByName('send'); } catch (e) {}
          if (pSend) {
            Interceptor.attach(pSend, {
              onEnter: function (args) {
                c.send++;
                var h = hexp(args[0]);
                handles[h] = (handles[h] || 0) + 1;
                var len = -1;
                try { len = args[2].toInt32(); } catch (e) {}
                // 只记录像真协议帧的（>=28B，首字节 0x02）
                try {
                  if (len >= 28 && len <= 4096) {
                    var first = args[1].readU8();
                    if (first === 0x02 || first === 0x01 || first === 0x06) {
                      var buf = args[1].readByteArray(Math.min(len, 40));
                      var u8a = new Uint8Array(buf);
                      var s = '';
                      for (var i = 0; i < u8a.length; i++) {
                        s += (u8a[i] < 16 ? '0' : '') + u8a[i].toString(16) + ' ';
                      }
                      if (frameHex.length < 10) frameHex.push('h=' + h + ' len=' + len + ' ' + s.trim());
                    }
                  }
                } catch (e) {}
                if (c.send <= 10) {
                  L({ k: 'SEND', n: c.send, h: h, len: len, tid: tid() });
                }
              }
            });
            L({ k: 'arm', n: 'SEND@ws2_32!send (句柄对账)' });
          }
        }

        out.ok = true;
        out.note = 'armed154(发送句柄对账) ' + (FIX ? 'FIX-ON' : 'OBSERVE');
        out.log = globalThis.__L154;
        globalThis.__STAT154 = function () {
          var hs = [];
          for (var k in handles) { if (hs.length < 12) hs.push(k + ':' + handles[k]); }
          return { fix: c.fix, send: c.send, handles: hs,
                   frames: frameHex.slice(0, 10) };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L154;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain154 = function () {
      var a = globalThis.__L154 || [];
      globalThis.__L154 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT154 ? globalThis.__STAT154() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
