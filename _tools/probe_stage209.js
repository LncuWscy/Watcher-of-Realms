// 阶段209：10102 到底被哪个 handler 接收
//
// 【当前时序（stage208）】
//   4.087  <= op=10001 (180B)   客户端发 Net_Connect_CS
//   4.087  -> Net_Connect_SC(10002)
//   4.146  <= op=10101 (341B)   客户端发未知消息（带完整客户端环境）
//   4.147  -> Net_Connect_SC(10102)
//   7.121  <= op=10007 (11B)    Exchange_SessionKey_CS
//   → 之后 Player.log: "SendGameMessage 10007 was blocked!"
//
// 要确认 10102 有没有被正确的 handler 消费。
// 挂全部 GameServer handler（43 个里的关键的几个）+ Net 层分发。
(function () {
  function apply(exportsObj) {
    exportsObj.arm209 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L209 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L209.push(o); return o;
      };
      var hits = {};
      var onrecvIds = [];

      function bt(ctx) {
        try {
          return Thread.backtrace(ctx, Backtracer.ACCURATE).map(function (a) {
            var m = null;
            try { m = Process.findModuleByAddress(a); } catch (e) {}
            return m ? (m.name + '+0x' + a.sub(m.base).toString(16)) : a.toString();
          }).slice(0, 8).join(' <- ');
        } catch (e) { return 'ERR'; }
      }

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // Net 层分发：记录所有 msgid
        try {
          Interceptor.attach(A(0x16D4180), {
            onEnter: function () {
              var mid = -1;
              try {
                var p = this.context.rcx;
                if (p && !p.isNull()) mid = p.add(0x1c).readS32();
              } catch (e) {}
              if (onrecvIds.length < 60) onrecvIds.push(mid);
              L({ k: 'ONRECV', msgid: mid });
            }
          });
          L({ k: 'arm', n: 'ONRECV@0x16D4180' });
        } catch (e) { L({ k: 'arm-fail', n: 'onrecv', e: '' + e }); }

        // 关键 handler
        var HOOKS = [
          [0x11D93A0, 'Net_Connect_SC'],
          [0x11D9A50, 'Net_Exchange_SessionKey_SC'],
          [0x11D8630, 'BigMap_GetInit_SC'],
          [0x11DD3B0, 'SRPG_GetInit_SC'],
          [0x11DD930, 'Stage_FinishChallenge_SC'],
          [0x11D8390, 'BasicPvp_FightVideoReq_SC'],
        ];

        for (var i = 0; i < HOOKS.length; i++) {
          (function (rva, name) {
            try {
              Interceptor.attach(A(rva), {
                onEnter: function () {
                  hits[name] = (hits[name] || 0) + 1;
                  if (hits[name] <= 3) {
                    L({ k: 'HANDLER', name: name, n: hits[name],
                      bt: bt(this.context) });
                  }
                }
              });
              L({ k: 'arm', n: name });
            } catch (e) {
              L({ k: 'arm-fail', n: name, e: '' + e });
            }
          })(HOOKS[i][0], HOOKS[i][1]);
        }

        out.ok = true;
        out.note = 'armed209(10102 handler 归属)';
        out.log = globalThis.__L209;
        globalThis.__STAT209 = function () {
          var o = { ids: onrecvIds.slice(0, 60) };
          for (var k in hits) o[k] = hits[k];
          return o;
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L209;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain209 = function () {
      var a = globalThis.__L209 || [];
      globalThis.__L209 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT209 ? globalThis.__STAT209() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
