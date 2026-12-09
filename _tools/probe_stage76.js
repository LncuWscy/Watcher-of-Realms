// 阶段76：最终收敛 —— free632+free662 双点永久去重 + 清理点 RtlValidateHeap
//
// 铁证链（p100~p114 累积）：
//   1. free662 确定性 double-free：同一 rbp/slot60/rcx，跨响应残留
//   2. free662 对象非 AllocHGlobal 分配（resetOnAlloc=0）
//   3. probe60 永久去重 = 十轮唯一突破（p93 活21s推进msgid=5）
//   4. probe73 的 xlua「double-free」= 误报（地址非 RtlAllocateHeap）
//   5. probe71 引入 AllocHGlobal 重置反而破坏 free662 去重（p108 崩）
//
// 正确修复 = probe60 逻辑（永久去重，不联动 AllocHGlobal）+ free632 也去重
//   + 清理点 0x21FF668 即时 RtlValidateHeap 校验（确认还有没有别的源）
//
// 关键：free662 对象不是 AllocHGlobal 分配，所以 freed 集合永远不需要重置。
//       probe71 的「AllocHGlobal 重置」是画蛇添足，反而引入新 bug。
(function () {
  function apply(exportsObj) {
    var RTL_VALIDATE_RVA = 0x5e160;

    exportsObj.arm76 = function (fixMode) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L76 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L76.push(o); return o; };

      var FIX = (fixMode === true || fixMode === 'true' || fixMode === 1 || fixMode === '1');
      var ga = null;
      var freed632 = {}, freed662 = {};
      var skip632 = 0, skip662 = 0, normal632 = 0, normal662 = 0;
      var validateHeap = null, getProcessHeap = null;
      var checkCount = 0, failCount = 0;

      function findExport(modName, expName) {
        try {
          var m = Process.getModuleByName(modName);
          var found = null;
          m.enumerateExports().forEach(function (e) { if (e.name === expName) found = e.address; });
          return found;
        } catch (e) { return null; }
      }

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // free632 去重（观测为主，阶段31 数据显示它正常，但保险起见也去重）
        try {
          Interceptor.attach(A(0x21FF632), {
            onEnter: function () {
              try {
                var p = this.context.rcx;
                if (p.isNull()) return;
                var key = p.toString();
                if (freed632[key]) {
                  if (FIX) this.context.rip = A(0x21FF638);  // 跳过 free632
                  skip632++;
                  if (skip632 <= 5) L({ k: 'SKIP-632', ptr: key, n: skip632 });
                } else {
                  freed632[key] = 1;
                  normal632++;
                  if (normal632 <= 5) L({ k: 'NORMAL-632', ptr: key, n: normal632 });
                }
              } catch (e) {}
            }
          });
          L({ k: 'arm', n: 'free632去重', rva: '0x21ff632', fix: FIX });
        } catch (e) { L({ k: 'arm-fail', n: '632', e: '' + e }); }

        // free662 去重（probe60 逻辑，永久集合）
        try {
          Interceptor.attach(A(0x21FF662), {
            onEnter: function () {
              try {
                var p = this.context.rcx;
                if (p.isNull()) return;
                var key = p.toString();
                if (freed662[key]) {
                  if (FIX) this.context.rip = A(0x21FF668);  // 跳过 free662
                  skip662++;
                  if (skip662 <= 5) L({ k: 'SKIP-662', ptr: key, n: skip662 });
                } else {
                  freed662[key] = 1;
                  normal662++;
                  if (normal662 <= 5) L({ k: 'NORMAL-662', ptr: key, n: normal662 });
                }
              } catch (e) {}
            }
          });
          L({ k: 'arm', n: 'free662去重', rva: '0x21ff662', fix: FIX });
        } catch (e) { L({ k: 'arm-fail', n: '662', e: '' + e }); }

        // 清理点 0x21FF668 即时 RtlValidateHeap 校验
        try {
          var rv = findExport('ntdll.dll', 'RtlValidateHeap');
          var gp = findExport('kernel32.dll', 'GetProcessHeap');
          if (rv && gp) {
            validateHeap = new NativeFunction(rv, 'int', ['pointer', 'uint32', 'pointer']);
            getProcessHeap = new NativeFunction(gp, 'pointer', []);
            Interceptor.attach(A(0x21FF668), {
              onEnter: function () {
                checkCount++;
                try {
                  var heap = getProcessHeap();
                  var ok = validateHeap(heap, 0, ptr(0));
                  if (ok === 0) {
                    failCount++;
                    var rec = { k: 'HEAP-CORRUPTED', at: '668', n: failCount };
                    try {
                      rec.bt = Thread.backtrace(this.context, Backtracer.FUZZY)
                        .slice(0, 12).map(function (f) {
                          try {
                            var m = Process.findModuleByAddress(f);
                            return m ? m.name + '+0x' + f.sub(m.base).toInt32().toString(16) : f.toString();
                          } catch (e) { return '?'; }
                        });
                    } catch (e) {}
                    L(rec);
                  }
                } catch (e) {}
              }
            });
            L({ k: 'arm', n: 'RtlValidateHeap@668', rva: '0x21ff668' });
          } else {
            L({ k: 'arm-fail', n: 'validate', e: 'export missing' });
          }
        } catch (e) { L({ k: 'arm-fail', n: 'validate', e: '' + e }); }

        out.ok = true;
        out.note = 'armed76 ' + (FIX ? 'FIX-ON' : 'OBSERVE-ONLY');
        out.log = globalThis.__L76;
        globalThis.__STAT76 = function () {
          return {
            normal632: normal632, skip632: skip632,
            normal662: normal662, skip662: skip662,
            check: checkCount, fail: failCount
          };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L76;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain76 = function () {
      var a = globalThis.__L76 || [];
      globalThis.__L76 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT76 ? globalThis.__STAT76() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
