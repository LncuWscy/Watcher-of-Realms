// 阶段101：委托函数内部死循环定位 —— 读循环迭代计数和字符串
//
// 委托函数 <PackLoginCheckUpgradeExt>b__33_0 (0x1594DC0) 有经典死循环：
//   1595490 mov rdx,[rip+...]
//   159549B call 0x252650        ; 字符串比较
//   15954A0 test al,al
//   15954A2 je 0x15954cf        ; false 跳出
//   15954C8 call 0x250aa0        ; 追加
//   15954CD jmp 0x1595490        ; ★ 回跳
//
// 本探针 hook 循环关键点，计数循环次数。若循环 > N 次仍未跳出，
// 确认死循环。
(function () {
  function apply(exportsObj) {
    exportsObj.arm101 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L101 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L101.push(o); return o; };

      var ga = null;
      var loopIter = 0, cmpTrue = 0, cmpFalse = 0, maxIter = 0;

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 循环入口 0x1595490
        Interceptor.attach(A(0x1595490), {
          onEnter: function () {
            loopIter++;
            if (loopIter > 1000000) {
              // 防探针自身拖垮：超过阈值记录后不再处理
              if (loopIter === 1000001) L({ k: 'LOOP-OVERFLOW', n: loopIter });
              return;
            }
            if (loopIter <= 3) L({ k: 'LOOP-ITER', n: loopIter });
          }
        });

        // 比较结果 0x15954A0（test al,al 后）
        Interceptor.attach(A(0x15954A2), {
          onEnter: function () {
            var al = this.context.rax.toInt32() & 0xff;
            if (al) cmpTrue++; else cmpFalse++;
          }
        });

        L({ k: 'arm', n: '死循环定位@0x1595490', rva: '0x1595490' });

        out.ok = true;
        out.note = 'armed101';
        out.log = globalThis.__L101;
        globalThis.__STAT101 = function () {
          return { loopIter: loopIter, cmpTrue: cmpTrue, cmpFalse: cmpFalse };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L101;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain101 = function () {
      var a = globalThis.__L101 || [];
      globalThis.__L101 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT101 ? globalThis.__STAT101() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
