// 阶段59：确认 double-free 的「释放后未清空」假设 + 直接修复
//
// 阶段31 已实锤：对象 0x16cf3ec0860 在 0x21FF662 被释放两次。
// 释放点代码：
//   21FF638  mov rbx,[rbp+0x60]
//   21FF63C  test rbx,rbx
//   21FF63F  je   0x21FF668        ; NULL 跳过
//   21FF65F  mov rcx,rbx
//   21FF662  call free(rbx)        ; 释放，但 [rbp+0x60] 未清空
//   21FF668  mov rax,[rbp+0x38]    ; 崩溃栈 #9
//
// 假设：释放后 [rbp+0x60] 未清空，下次响应又读它 → 再次 free → double-free。
//
// 本探针做两件事（可开关）：
//   A. OBSERVE：在 0x21FF668 读 [rbp+0x60]，看释放后是否还是旧指针
//   B. FIX：在 0x21FF662 的 onLeave 里把 [rbp+0x60] 清零（写入 NULL）
//
// 修复方式 B 是最干净的：释放后立即清零，第二次走到 test rbx,rbx 时 rbx=NULL 跳过。
(function () {
  function apply(exportsObj) {
    exportsObj.arm59 = function (fixMode) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L59 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L59.push(o); return o; };

      var FIX = (fixMode === true || fixMode === 'true' || fixMode === 1);
      var freed = {};
      var fixed = 0;

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 释放点 2：0x21FF662，onEnter 记录，onLeave 清空
        Interceptor.attach(A(0x21FF662), {
          onEnter: function () {
            try {
              var p = this.context.rcx;
              var key = p.toString();
              freed[key] = (freed[key] || 0) + 1;
              if (freed[key] >= 2) {
                L({ k: 'DOUBLE-FREE-BEFORE-FIX', ptr: key, times: freed[key] });
              }
            } catch (e) {}
          },
          onLeave: function () {
            if (!FIX) return;
            try {
              // 释放后清空 [rbp+0x60]
              this.context.rbp.add(0x60).writePointer(ptr(0));
              fixed++;
              if (fixed <= 5) L({ k: 'FIX-CLEAR', n: fixed });
            } catch (e) { L({ k: 'fix-err', e: '' + e }); }
          }
        });
        L({ k: 'arm', n: 'free@0x21FF662', rva: '0x21FF662', fix: FIX });

        // 释放后的下一条：0x21FF668，读 [rbp+0x60] 看是否已清空
        Interceptor.attach(A(0x21FF668), {
          onEnter: function () {
            try {
              var v = this.context.rbp.add(0x60).readPointer();
              if (!v.isNull()) {
                L({ k: 'NOT-CLEARED', ptr: v.toString() });
              }
            } catch (e) {}
          }
        });
        L({ k: 'arm', n: 'after-free@0x21FF668', rva: '0x21FF668' });

        out.ok = true;
        out.note = 'armed59 ' + (FIX ? 'FIX-ON' : 'OBSERVE-ONLY');
        out.log = globalThis.__L59;
        globalThis.__FIXED59 = fixed;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L59;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain59 = function () {
      var a = globalThis.__L59 || [];
      globalThis.__L59 = [];
      return JSON.stringify({ log: a, fixed: globalThis.__FIXED59 || 0 });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
