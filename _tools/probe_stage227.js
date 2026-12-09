// 阶段227：10101 的发送者是谁 —— 找重发源头
//
// 【事实】
//   · 10101 每 6 秒发一次，内容每次都完全一样（341B，字节完全相同）
//   · 10001 每 6 秒发一次，seq 递增（180→206→207）
//   · 10101 的应答（10102）无论回什么，都不改变重发节奏
//   => 10101 不是被 10102 触发的重试，而是某个 Update 驱动的周期性动作
//
// 本探针：
//   在 SendGameRawDataWithSeqId(0x16D7A20) 命中 10101 时抓调用栈，
//   直接看是谁在发它。
(function () {
  function apply(exportsObj) {
    exportsObj.arm227 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L227 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L227.push(o); return o;
      };
      var stacks = [];
      var c = { n: 0 };

      function bt(ctx) {
        try {
          return Thread.backtrace(ctx, Backtracer.ACCURATE).map(function (a) {
            var m = null;
            try { m = Process.findModuleByAddress(a); } catch (e) {}
            return m ? (m.name + '+0x' + a.sub(m.base).toString(16)) : a.toString();
          }).slice(0, 12);
        } catch (e) { return ['ERR']; }
      }

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        Interceptor.attach(A(0x16D7A20), {
          onEnter: function () {
            var mid = -1;
            try { mid = this.context.rcx.toInt32(); } catch (e) {}
            c.n++;
            if (mid === 10101 && stacks.length < 4) {
              var st = bt(this.context);
              stacks.push(st);
              L({ k: 'SEND-10101', n: c.n, st: st.join(' <- ') });
            }
          }
        });
        L({ k: 'arm', n: 'SEND@0x16D7A20 (只抓 10101)' });

        out.ok = true;
        out.note = 'armed227(10101 源头)';
        out.log = globalThis.__L227;
        globalThis.__STAT227 = function () { return { n: c.n, stacks: stacks.slice(0, 4) }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L227;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain227 = function () {
      var a = globalThis.__L227 || [];
      globalThis.__L227 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT227 ? globalThis.__STAT227() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
