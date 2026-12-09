// 阶段210：客户端在 10102 之后到底想发什么（全量 outbound msgid）
//
// 【已确证】
//   · 10001 -> 10002   Net_Connect_SC   ✅ handler 被调用
//   · 10101 -> 10102   Net_Connect_SC   ✅ handler 被调用（3 次）
//   · 10007 发送后被客户端自己 block  →  Player.log: "SendGameMessage 10007 was blocked!"
//   · 其余业务 handler（BigMap/SRPG/Stage）全部 0
//
// 需要看清：客户端「试图发」的完整 msgid 序列，包括被 block 的那些。
//
// 做法：hook NetworkUtils.SendGameData<T> 的共享实现，以及
//       NetworkBridgeImp.SendGameData（Lua 桥），两者都记录。
//       被 block 的会出现在「调用但没到 socket」的差额里。
(function () {
  function apply(exportsObj) {
    exportsObj.arm210 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L210 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L210.push(o); return o;
      };

      var rawCount = {};
      var rawOrder = [];
      var sndCount = {};
      var sndOrder = [];
      var c = { raw: 0, snd: 0 };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // ① 底层真实发送
        try {
          Interceptor.attach(A(0x16D7A20), {
            onEnter: function () {
              c.raw++;
              var mid = -1;
              try { mid = this.context.rcx.toInt32(); } catch (e) {}
              rawCount[mid] = (rawCount[mid] || 0) + 1;
              if (rawOrder.length < 200) rawOrder.push(mid);
            }
          });
          L({ k: 'arm', n: 'RAW@0x16D7A20' });
        } catch (e) { L({ k: 'arm-fail', n: 'raw', e: '' + e }); }

        // ② NetTcpSocket.SendData（更底层，含被缓存去重前的）
        try {
          Interceptor.attach(A(0x2201EF0), {
            onEnter: function () {
              c.snd++;
              var mid = -1;
              try { mid = this.context.rdx.toInt32(); } catch (e) {}
              sndCount[mid] = (sndCount[mid] || 0) + 1;
              if (sndOrder.length < 200) sndOrder.push(mid);
            }
          });
          L({ k: 'arm', n: 'SND@0x2201EF0' });
        } catch (e) { L({ k: 'arm-fail', n: 'snd', e: '' + e }); }

        out.ok = true;
        out.note = 'armed210(outbound msgid 全量)';
        out.log = globalThis.__L210;
        globalThis.__STAT210 = function () {
          return { rawN: c.raw, sndN: c.snd,
                   raw: rawOrder.slice(0, 40), snd: sndOrder.slice(0, 40),
                   rawHist: rawCount, sndHist: sndCount };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L210;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain210 = function () {
      var a = globalThis.__L210 || [];
      globalThis.__L210 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT210 ? globalThis.__STAT210() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
