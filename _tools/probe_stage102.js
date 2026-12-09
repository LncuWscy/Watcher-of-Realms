// 阶段102：委托函数外层循环定位 —— hook 正确循环入口 0x1595390
//
// 委托函数 <PackLoginCheckUpgradeExt>b__33_0 (0x1594DC0) 主循环：
//   1595390 movsxd rsi,ebx          ← 循环入口（每次迭代）
//   159539E call 0x2d1b40            ← 集合枚举
//   15953A3 test al,al / je 0x15956aa ← 枚举结束跳出
//   ...
//   15956A5 jmp 0x1595390            ← 回跳（下一迭代）
//
// 本探针 hook 循环入口 0x1595390 和跳出点 0x15956AA，
// 计数迭代次数，确认死循环。
(function () {
  function apply(exportsObj) {
    exportsObj.arm102 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L102 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L102.push(o); return o; };

      var ga = null;
      var loopIter = 0, breakHit = 0;

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        Interceptor.attach(A(0x1595390), {
          onEnter: function () {
            loopIter++;
            if (loopIter > 2000000) {
              if (loopIter === 2000001) L({ k: 'LOOP-OVERFLOW', n: loopIter });
              return;
            }
            if (loopIter <= 3 || loopIter % 1000 === 0) L({ k: 'LOOP', n: loopIter });
          }
        });

        Interceptor.attach(A(0x15956AA), {
          onEnter: function () {
            breakHit++;
            if (breakHit <= 5) L({ k: 'BREAK', n: breakHit });
          }
        });

        L({ k: 'arm', n: '外层循环@0x1595390', rva: '0x1595390' });

        out.ok = true;
        out.note = 'armed102';
        out.log = globalThis.__L102;
        globalThis.__STAT102 = function () { return { loopIter: loopIter, breakHit: breakHit }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L102;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain102 = function () {
      var a = globalThis.__L102 || [];
      globalThis.__L102 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT102 ? globalThis.__STAT102() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
