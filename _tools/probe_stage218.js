// 阶段218：只盯登录服/游戏服两条连接 —— 排除噪音后对账
//
// 【probe217 结果】
//   recv 总调用 195049 次，其中 h=0x2038 占 194992 次（每次 ret=1）
//   → 这是 Wwise 音频的轮询 socket，不是游戏连接，把统计淹没了
//   ok=88 / zero=0 / err=194961
//   → 「zero=0」说明没有任何 socket 返回 0（EOF），
//     与 probe216 里 receiveCallback_imp 收到 0 字节的说法**矛盾**。
//     解释：receiveCallback_imp 的 r8 (nRetLen) 为 0 不代表 EOF，
//     它是异步回调的参数，0 可能是「本次未读到新数据」。
//
// 本探针：
//   只统计「返回值 != 1 的 h=0x2038」以及所有其它句柄，
//   并按句柄区分登录服/游戏服，看游戏服 socket 到底读到了什么。
(function () {
  function apply(exportsObj) {
    exportsObj.arm218 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L218 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L218.push(o); return o;
      };

      // 每个句柄：{ok, zero, err, bytes, first}
      var per = {};
      var c = { recv: 0 };

      var ws2 = null;
      try { ws2 = Process.getModuleByName('ws2_32.dll'); } catch (e) {
        try { ws2 = Process.getModuleByName('WS2_32.dll'); } catch (e2) {}
      }

      try {
        if (ws2) {
          var pRecv = ws2.getExportByName('recv');
          Interceptor.attach(pRecv, {
            onEnter: function (args) {
              this.__h = args[0].toString();
              c.recv++;
            },
            onLeave: function (retval) {
              var r = retval.toInt32();
              var h = this.__h;
              var e = per[h];
              if (!e) {
                e = per[h] = { ok: 0, zero: 0, err: 0, bytes: 0, first: [] };
              }
              if (r > 0) { e.ok++; e.bytes += r; }
              else if (r === 0) e.zero++;
              else e.err++;
              // 只记录「非 1 字节」的读取，作为证据
              if (r !== 1 && e.first.length < 8) {
                e.first.push(r);
              }
            }
          });
          L({ k: 'arm', n: 'recv@ws2_32' });
        }

        out.ok = true;
        out.note = 'armed218(按句柄对账)';
        out.log = globalThis.__L218;
        globalThis.__STAT218 = function () {
          var rows = [];
          for (var k in per) {
            var e = per[k];
            if (e.ok + e.zero + e.err > 20 || e.bytes > 50) {
              rows.push(k + ' ok=' + e.ok + ' zero=' + e.zero + ' err=' + e.err +
                        ' bytes=' + e.bytes + ' first=' + JSON.stringify(e.first));
            }
          }
          return { recv: c.recv, rows: rows.slice(0, 20) };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L218;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain218 = function () {
      var a = globalThis.__L218 || [];
      globalThis.__L218 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT218 ? globalThis.__STAT218() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
