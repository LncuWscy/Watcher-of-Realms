// 阶段72 v3：RtlValidateHeap 主动校验 —— 用 enumerateExports 定位导出
//
// v1/v2 报 TypeError: not a function，根因是 Module.findExportByName 在此 Frida 版本不可用。
// 本版改用 enumerateExports（probe_stage12 已证实可用）+ RVA 直算。
//
// RtlValidateHeap(HeapHandle, Flags, BaseAddress) -> BOOLEAN
//   BaseAddress=NULL 校验整个堆，返回 0 表示损坏
(function () {
  function apply(exportsObj) {
    exportsObj.arm72 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L72 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L72.push(o); return o; };

      var ga = null;
      var validateHeap = null, getProcessHeap = null;
      var checkCount = 0, failCount = 0;

      function findExport(modName, expName) {
        try {
          var m = Process.getModuleByName(modName);
          var found = null;
          m.enumerateExports().forEach(function (e) {
            if (e.name === expName) found = e.address;
          });
          return found;
        } catch (e) { return null; }
      }

      function tagAddr(f) {
        try {
          var m = Process.findModuleByAddress(f);
          return m ? m.name + '+0x' + f.sub(m.base).toInt32().toString(16) : f.toString();
        } catch (e) { return '?'; }
      }

      try {
        ga = Process.getModuleByName('GameAssembly.dll');

        var rv = findExport('ntdll.dll', 'RtlValidateHeap');
        var gp = findExport('kernel32.dll', 'GetProcessHeap');
        L({ k: 'export', rv: rv ? rv.toString() : 'NULL', gp: gp ? gp.toString() : 'NULL' });

        if (!rv || !gp) {
          out.note = 'EXPORT-MISSING';
          out.log = globalThis.__L72;
          return JSON.stringify(out);
        }

        validateHeap = new NativeFunction(rv, 'int', ['pointer', 'uint32', 'pointer']);
        getProcessHeap = new NativeFunction(gp, 'pointer', []);

        function checkHeap(tag, ctx) {
          checkCount++;
          try {
            var heap = getProcessHeap();
            var ok = validateHeap(heap, 0, ptr(0));
            if (ok === 0) {
              failCount++;
              var rec = { k: 'HEAP-CORRUPTED', tag: tag, n: failCount };
              try {
                rec.bt = Thread.backtrace(ctx, Backtracer.FUZZY)
                  .slice(0, 14).map(tagAddr);
              } catch (e) {}
              L(rec);
            }
          } catch (e) {
            if (checkCount <= 3) L({ k: 'check-err', tag: tag, e: '' + e });
          }
        }

        // free632 onLeave
        try {
          Interceptor.attach(ga.base.add(0x21FF632), {
            onLeave: function () { checkHeap('after-632', this.context); }
          });
          L({ k: 'arm', n: 'free632', rva: '0x21ff632' });
        } catch (e) { L({ k: 'arm-fail', n: '632', e: '' + e }); }

        // free662 onLeave
        try {
          Interceptor.attach(ga.base.add(0x21FF662), {
            onLeave: function () { checkHeap('after-662', this.context); }
          });
          L({ k: 'arm', n: 'free662', rva: '0x21ff662' });
        } catch (e) { L({ k: 'arm-fail', n: '662', e: '' + e }); }

        // 0x21FF668 onEnter
        try {
          Interceptor.attach(ga.base.add(0x21FF668), {
            onEnter: function () { checkHeap('at-668', this.context); }
          });
          L({ k: 'arm', n: 'after-free', rva: '0x21ff668' });
        } catch (e) { L({ k: 'arm-fail', n: '668', e: '' + e }); }

        out.ok = true;
        out.note = 'armed72';
        out.log = globalThis.__L72;
        globalThis.__STAT72 = function () { return { check: checkCount, fail: failCount }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L72;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain72 = function () {
      var a = globalThis.__L72 || [];
      globalThis.__L72 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT72 ? globalThis.__STAT72() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
