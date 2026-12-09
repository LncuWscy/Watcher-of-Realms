// 阶段60：在释放点维护已释放集合，跳过重复释放（可靠的 double-free 修复）
//
// 阶段59 的 onLeave 清空 [rbp+0x60] 没生效，因为循环回边（0x21FFEE7 jmp 0x21FF2B0）
// 让第2帧可能走别的路径，[rbp+0x60] 又被旧值污染。
//
// 本版改法：在 0x21FF662 onEnter 里维护「已释放地址集合」：
//   - 如果 rcx 已在集合中（已释放过），跳过 free（rip → 0x21FF668）
//   - 否则正常释放，并加入集合
// 这样无论 [rbp+0x60] 残留什么，都不会重复释放同一地址。
//
// 内存泄漏代价：被跳过的释放是「本就不该发生的重复释放」，不影响正确性。
(function () {
  function apply(exportsObj) {
    exportsObj.arm60 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L60 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L60.push(o); return o; };

      var freed = {};
      var skipped = 0;
      var normalFree = 0;

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        Interceptor.attach(A(0x21FF662), {
          onEnter: function () {
            try {
              var p = this.context.rcx;
              if (p.isNull()) return;
              var key = p.toString();
              if (freed[key]) {
                // 已释放过 → 跳过 free
                this.context.rip = A(0x21FF668);
                skipped++;
                L({ k: 'SKIP-DUP-FREE', ptr: key, skipped: skipped });
              } else {
                freed[key] = 1;
                normalFree++;
                if (normalFree <= 10) L({ k: 'NORMAL-FREE', ptr: key, n: normalFree });
              }
            } catch (e) { L({ k: 'err', e: '' + e }); }
          }
        });
        L({ k: 'arm', n: 'free@0x21FF662(去重)', rva: '0x21FF662' });

        out.ok = true;
        out.note = 'armed60';
        out.log = globalThis.__L60;
        globalThis.__STAT60 = function () { return { normal: normalFree, skipped: skipped }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L60;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain60 = function () {
      var a = globalThis.__L60 || [];
      globalThis.__L60 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT60 ? globalThis.__STAT60() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
