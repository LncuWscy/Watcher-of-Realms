// 阶段64：彻底跳过 0x21FF662 的 free（解密输出指针不该 free）
//
// p100 决定性证据：
//   free@0x21FF632 每次释放不同指针（正常，Marshal.AllocHGlobal 每次新分配）
//   free@0x21FF662 每次释放同一个指针（times=2 DUP）
//   且清空 [rbp+0x60] 后，下一次迭代解密函数 0x181d77800 又主动写回同一指针
//
// 结论：0x21FF662 释放的「解密输出指针」跨迭代共享（0x181d77800 复用同一块），
//   它根本不该 free。第一次 free 就破坏堆，第二次 free 是同一错误重复。
//
// 修复：hook 0x21FF662 onEnter，记录后直接把 rip 跳到 0x21FF668，跳过 free。
//   - 保留 0x21FF632 的 free（正常的 Marshal 缓冲释放）
//   - 观测跳过次数，验证稳定性
(function () {
  function apply(exportsObj) {
    exportsObj.arm64 = function (skipMode) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L64 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L64.push(o); return o; };

      var SKIP = (skipMode === true || skipMode === 'true' || skipMode === 1 || skipMode === '1');
      var ga = null;
      var freed632 = {}, freed662 = {};
      var skipped = 0;

      try {
        ga = Process.getModuleByName('GameAssembly.dll');

        // 观测 free@0x21FF632（正常释放点，不干预）
        try {
          Interceptor.attach(ga.base.add(0x21FF632), {
            onEnter: function () {
              try {
                var p = this.context.rcx;
                if (p.isNull()) return;
                var key = p.toString();
                freed632[key] = (freed632[key] || 0) + 1;
                var rec = { k: 'GA-FREE632', ptr: key, times: freed632[key] };
                if (freed632[key] >= 2) rec.DUP = true;
                if (freed632[key] >= 2 || Object.keys(freed632).length <= 6) L(rec);
              } catch (e) {}
            }
          });
          L({ k: 'arm', n: 'free@0x21FF632', rva: '0x21ff632' });
        } catch (e) { L({ k: 'arm-fail', n: '632', e: '' + e }); }

        // 单点 hook 0x21FF662：记录 + 可选跳过
        try {
          Interceptor.attach(ga.base.add(0x21FF662), {
            onEnter: function () {
              try {
                var p = this.context.rcx;
                var key = p.isNull() ? 'null' : p.toString();
                freed662[key] = (freed662[key] || 0) + 1;
                var rec = { k: 'GA-FREE662', ptr: key, times: freed662[key] };
                if (freed662[key] >= 2) rec.DUP = true;
                if (freed662[key] >= 2 || Object.keys(freed662).length <= 6) L(rec);

                if (SKIP && !p.isNull()) {
                  this.context.rip = ga.base.add(0x21FF668);
                  skipped++;
                  if (skipped <= 5) L({ k: 'SKIP-FREE662', ptr: key, n: skipped });
                }
              } catch (e) { L({ k: 'err662', e: '' + e }); }
            }
          });
          L({ k: 'arm', n: 'free@0x21FF662', rva: '0x21ff662', skip: SKIP });
        } catch (e) { L({ k: 'arm-fail', n: '662', e: '' + e }); }

        out.ok = true;
        out.note = 'armed64 ' + (SKIP ? 'SKIP-662-ON' : 'OBSERVE-ONLY');
        out.log = globalThis.__L64;
        globalThis.__STAT64 = function () {
          return {
            f632: Object.keys(freed632).length,
            f632dup: Object.keys(freed632).filter(function (k) { return freed632[k] >= 2; }).length,
            f662: Object.keys(freed662).length,
            f662dup: Object.keys(freed662).filter(function (k) { return freed662[k] >= 2; }).length,
            skipped: skipped
          };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L64;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain64 = function () {
      var a = globalThis.__L64 || [];
      globalThis.__L64 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT64 ? globalThis.__STAT64() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
