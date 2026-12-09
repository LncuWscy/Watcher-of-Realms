// 阶段223：10102 之后客户端等 3 秒再断开 —— 它在等什么
//
// 【probe222 时序铁证】
//   4.054  <= 10001 (180B)  -> 10002
//   4.111  <= 10101 (341B)  -> 10102
//   7.210  peer closed       ← 3 秒后客户端主动断开
//   7.210  CONN             ← 立刻重连，循环
//
// 3 秒 = 某种超时。客户端发完 10101 后进入「等某条消息」状态，
// 3 秒收不到就断开重连。
//
// 候选：
//   · Net_Exchange_SessionKey_SC(10008) —— 服务端只在收 10007 时才回，但客户端没先发 10007
//   · Net_SetSkeyExpireTime_SC(10010)
//   · 某条 Game_Push
//
// 本探针：
//   ① 记录客户端在 10102 之后**发出的**所有 msgid（含被 block 的）
//   ② 记录 3 秒超时的判定点（找 Update 里的计时器）
(function () {
  function apply(exportsObj) {
    exportsObj.arm223 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L223 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L223.push(o); return o;
      };
      var sent = [];
      var c = { snd: 0 };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 客户端所有发出的 msgid
        try {
          Interceptor.attach(A(0x16D7A20), {
            onEnter: function () {
              c.snd++;
              var mid = -1;
              try { mid = this.context.rcx.toInt32(); } catch (e) {}
              if (sent.length < 100) sent.push(mid);
            }
          });
          L({ k: 'arm', n: 'SEND@0x16D7A20' });
        } catch (e) { L({ k: 'arm-fail', n: 'snd', e: '' + e }); }

        // OnGameSocketConnect 失败分支（3 秒超时后关连接时可能走这里）
        try {
          Interceptor.attach(A(0x16D40C3), {
            onEnter: function () {
              L({ k: 'SOCKET-CONNECT-FAIL-BRANCH' });
            }
          });
          L({ k: 'arm', n: 'FAILBR@0x16D40C3' });
        } catch (e) {}

        out.ok = true;
        out.note = 'armed223(10102 后的等待)';
        out.log = globalThis.__L223;
        globalThis.__STAT223 = function () {
          return { sndN: c.snd, sent: sent.slice(0, 100) };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L223;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain223 = function () {
      var a = globalThis.__L223 || [];
      globalThis.__L223 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT223 ? globalThis.__STAT223() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
