// 阶段80：决定性对决 —— 复刻 probe60（只 free662 去重），连续验证稳定性
//
// 关键矛盾（p93 vs p115/p116）：
//   p93  probe60（只 free662 去重）→ 活21s，推进 msgid=5
//   p115 probe76（free632+free662 去重 + RtlValidateHeap）→ 5.3s 崩
//   p116 probe76 + REPLY_ONLY=1,7 → 6.17s 崩
//
// 假设：probe76 的额外 hook（free632 去重 + RtlValidateHeap）引入了新崩溃源，
//   或者破坏了时序。p93 的 probe60（单一 free662 去重）才是正确修复。
//
// 本探针：精确复刻 probe60 的 hook（只 free662 永久去重，无其他任何 hook），
//   用于与 p115/p116 做干净对照。
(function () {
  function apply(exportsObj) {
    exportsObj.arm80 = function (fixMode) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L80 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L80.push(o); return o; };

      var FIX = (fixMode === true || fixMode === 'true' || fixMode === 1 || fixMode === '1');
      var ga = null;
      var freed = {};
      var normalFree = 0, skipped = 0;

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 唯一 hook：free662 永久去重（与 probe60 完全一致）
        try {
          Interceptor.attach(A(0x21FF662), {
            onEnter: function () {
              try {
                var p = this.context.rcx;
                if (p.isNull()) return;
                var key = p.toString();
                if (freed[key]) {
                  if (FIX) this.context.rip = A(0x21FF668);
                  skipped++;
                  if (skipped <= 5) L({ k: 'SKIP-DUP', ptr: key, n: skipped });
                } else {
                  freed[key] = 1;
                  normalFree++;
                  if (normalFree <= 5) L({ k: 'NORMAL-FREE', ptr: key, n: normalFree });
                }
              } catch (e) {}
            }
          });
          L({ k: 'arm', n: 'free662去重(唯一hook)', rva: '0x21ff662', fix: FIX });
        } catch (e) { L({ k: 'arm-fail', n: '662', e: '' + e }); }

        out.ok = true;
        out.note = 'armed80 ' + (FIX ? 'FIX-ON' : 'OBSERVE-ONLY');
        out.log = globalThis.__L80;
        globalThis.__STAT80 = function () { return { normal: normalFree, skipped: skipped }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L80;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain80 = function () {
      var a = globalThis.__L80 || [];
      globalThis.__L80 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT80 ? globalThis.__STAT80() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
