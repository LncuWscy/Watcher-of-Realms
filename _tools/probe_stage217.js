// 阶段217：游戏服 socket 的生命周期 —— 谁在读、谁在关
//
// 【probe216 铁证】
//   登录服 socket 0x27f359dc850：收到 117/37/117（正常）
//   游戏服 socket 0x27f35a0bdd0：收到 0/0/0/...（全 EOF）
//   => 游戏服 socket 从未拿到过服务端发的任何字节
//
// 【但服务端日志显示】
//   10002/10102/10008 都 sendall 成功，连接保持到会话结束
//   => 客户端读的那个 socket 与服务端写的那个不是同一条连接，
//      或者客户端在读时连接已被自己关闭
//
// 本探针：
//   ① 挂 ws2_32!recv / WSARecv，记录每次读取的返回值和 socket 句柄
//   ② 挂 ws2_32!closesocket，看谁关的
//   → 对账：服务端写的字节 vs 客户端读的返回值
(function () {
  function apply(exportsObj) {
    exportsObj.arm217 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L217 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L217.push(o); return o;
      };
      var c = { recv: 0, recvOk: 0, recvZero: 0, recvErr: 0, close: 0 };
      var handles = {};
      var samples = [];

      var ws2 = null;
      try { ws2 = Process.getModuleByName('ws2_32.dll'); } catch (e) {
        try { ws2 = Process.getModuleByName('WS2_32.dll'); } catch (e2) {}
      }

      try {
        if (ws2) {
          // recv(s, buf, len, flags)
          try {
            var pRecv = ws2.getExportByName('recv');
            Interceptor.attach(pRecv, {
              onEnter: function (args) {
                this.__h = args[0].toString();
                this.__n = ++c.recv;
              },
              onLeave: function (retval) {
                var r = retval.toInt32();
                handles[this.__h] = (handles[this.__h] || 0) + 1;
                if (r > 0) c.recvOk++;
                else if (r === 0) c.recvZero++;
                else c.recvErr++;
                if (samples.length < 40) {
                  samples.push('h=' + this.__h + ' ret=' + r);
                }
              }
            });
            L({ k: 'arm', n: 'recv@ws2_32' });
          } catch (e) { L({ k: 'arm-fail', n: 'recv', e: '' + e }); }

          // WSARecv
          try {
            var pWR = ws2.getExportByName('WSARecv');
            Interceptor.attach(pWR, {
              onEnter: function (args) {
                this.__h = args[0].toString();
                this.__n = ++c.recv;
              },
              onLeave: function (retval) {
                var r = retval.toInt32();
                handles[this.__h] = (handles[this.__h] || 0) + 1;
                if (r === 0) c.recvOk++;
                else c.recvErr++;
                if (samples.length < 40) {
                  samples.push('WR h=' + this.__h + ' ret=' + r);
                }
              }
            });
            L({ k: 'arm', n: 'WSARecv@ws2_32' });
          } catch (e) { L({ k: 'arm-fail', n: 'wsarecv', e: '' + e }); }

          // closesocket
          try {
            var pClose = ws2.getExportByName('closesocket');
            Interceptor.attach(pClose, {
              onEnter: function (args) {
                c.close++;
                var h = args[0].toString();
                if (c.close <= 12) L({ k: 'CLOSESOCK', n: c.close, h: h });
              }
            });
            L({ k: 'arm', n: 'closesocket@ws2_32' });
          } catch (e) { L({ k: 'arm-fail', n: 'close', e: '' + e }); }
        } else {
          L({ k: 'arm-fail', n: 'ws2_32 未找到' });
        }

        out.ok = true;
        out.note = 'armed217(socket 层读写对账)';
        out.log = globalThis.__L217;
        globalThis.__STAT217 = function () {
          var hs = [];
          for (var k in handles) {
            if (hs.length < 12) hs.push(k + ':' + handles[k]);
          }
          return { recv: c.recv, ok: c.recvOk, zero: c.recvZero,
                   err: c.recvErr, close: c.close, handles: hs,
                   samples: samples.slice(0, 40) };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L217;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain217 = function () {
      var a = globalThis.__L217 || [];
      globalThis.__L217 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT217 ? globalThis.__STAT217() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
