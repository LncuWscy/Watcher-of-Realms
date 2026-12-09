// 阶段193：在 ThrowArgumentOutOfRangeException 三个重载上抓栈
//
// probe191 已证明 0x16D12B0 处 idx=0/len=3 合法，所以越界发生在别处。
// 直接挂 System.ThrowHelper 的三个 ThrowArgumentOutOfRangeException 重载：
//   0x02361930 / 0x02361A50 / 0x02361BB0
// 命中即记录调用栈，定位到具体 RVA。
(function () {
  function apply(exportsObj) {
    exportsObj.arm193 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L193 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L193.push(o); return o;
      };
      var c = { a: 0, b: 0, d: 0 };
      var stacks = [];

      function bt(ctx) {
        try {
          return Thread.backtrace(ctx, Backtracer.ACCURATE).map(function (a) {
            var m = null;
            try { m = Process.findModuleByAddress(a); } catch (e) {}
            if (m) return m.name + '+0x' + a.sub(m.base).toString(16);
            return a.toString();
          }).slice(0, 10);
        } catch (e) {
          return ['ERR ' + e];
        }
      }

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        var HOOKS = [
          [0x2361930, 'TOOR_1', 'a'],
          [0x2361A50, 'TOOR_2', 'b'],
          [0x2361BB0, 'TOOR_3', 'd'],
        ];

        for (var i = 0; i < HOOKS.length; i++) {
          (function (rva, tag, key) {
            try {
              Interceptor.attach(A(rva), {
                onEnter: function () {
                  c[key]++;
                  if (stacks.length < 8) {
                    var s = bt(this.context);
                    stacks.push({ which: tag, st: s });
                    L({ k: 'THROW', which: tag, n: c[key], stack: s.join(' <- ') });
                  }
                }
              });
              L({ k: 'arm', n: tag + '@0x' + rva.toString(16) });
            } catch (e) {
              L({ k: 'arm-fail', n: tag, e: '' + e });
            }
          })(HOOKS[i][0], HOOKS[i][1], HOOKS[i][2]);
        }

        out.ok = true;
        out.note = 'armed193(ThrowHelper 三重重载)';
        out.log = globalThis.__L193;
        globalThis.__STAT193 = function () {
          return { a: c.a, b: c.b, d: c.d, stacks: stacks.slice(0, 8) };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L193;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain193 = function () {
      var a = globalThis.__L193 || [];
      globalThis.__L193 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT193 ? globalThis.__STAT193() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
