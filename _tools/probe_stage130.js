// 阶段130：为什么补了 interval 仍不发包 —— 看 ConnectGameServer 与发包链路
//
// 阶段129 实测：
//   interval 补丁生效（old=3000 → now=1，写入 1434 次）
//   但服务端 4106 仍是 0 字节；且连接从"20s 断开"变成"6s 断开"
//   6 秒 = NetworkUtilContext.MSG_SEND_TIMEOUT = RECONNECT_TIMEOUT
//   => 客户端进入了「发送超时 -> 重连」循环，而不是「从未尝试发送」。
//
// 日志显示 6s 周期重连：3.636 CONN -> 9.696 closed -> 9.696 CONN -> 15.710 closed ...
// 这符合 CheckNetworkStatus / CheckCachedMsgTimeout 的超时判定。
//
// 需要确认的链路（NetworkUtils，script.json 权威）：
//   0x16D31B0 ConnectGameServer
//   0x16D78A0 SendData                统一发包入口
//   0x16D8440 SendGameRawData
//   0x16D8960 SendGameRawDataAsync
//   0x16D6BC0 CheckNetworkStatus
//   0x16D5F80 CheckCachedMsgTimeout
//   0x16D4F60 CheckWaitingUI
//
// 本探针挂 3 点（不同函数，跨度大）：
//   SD   0x16D78A0  SendData
//   RDD  0x16D8440  SendGameRawData
//   CMT  0x16D5F80  CheckCachedMsgTimeout
//
// 判定：
//   SD/RDD >0 -> 发包链路走了，问题在底层 socket 写或被丢弃
//   SD/RDD =0 -> 发包链路从未进入，卡在上游缓冲/等待 UI
(function () {
  function apply(exportsObj) {
    exportsObj.arm130 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L130 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L130.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };

      var ga = null;
      var c = { sd: 0, rdd: 0, cmt: 0 };

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        try {
          Interceptor.attach(A(0x16D78A0), {
            onEnter: function (args) {
              c.sd++;
              if (c.sd <= 6) L({ k: 'SEND-DATA', n: c.sd, tid: tid(),
                a0: args[0].toString(), a1: args[1].toString() });
            }
          });
          L({ k: 'arm', n: 'SendData@0x16D78A0' });
        } catch (e) { L({ k: 'arm-fail', n: 'sd', e: '' + e }); }

        try {
          Interceptor.attach(A(0x16D8440), {
            onEnter: function () {
              c.rdd++;
              if (c.rdd <= 6) L({ k: 'RAW-DATA', n: c.rdd, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'SendGameRawData@0x16D8440' });
        } catch (e) { L({ k: 'arm-fail', n: 'rdd', e: '' + e }); }

        try {
          Interceptor.attach(A(0x16D5F80), {
            onEnter: function () {
              c.cmt++;
              if (c.cmt <= 4) L({ k: 'CACHED-TIMEOUT', n: c.cmt, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'CheckCachedMsgTimeout@0x16D5F80' });
        } catch (e) { L({ k: 'arm-fail', n: 'cmt', e: '' + e }); }

        out.ok = true;
        out.note = 'armed130(发包链路)';
        out.log = globalThis.__L130;
        globalThis.__STAT130 = function () { return { sd: c.sd, rdd: c.rdd, cmt: c.cmt }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L130;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain130 = function () {
      var a = globalThis.__L130 || [];
      globalThis.__L130 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT130 ? globalThis.__STAT130() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
