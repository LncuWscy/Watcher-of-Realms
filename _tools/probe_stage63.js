// 阶段63：双释放点观测 + 根治清空（可选全局配对）
//
// 阶段60 只 hook 0x21FF662 去重，漏了 0x21FF632。p99 显示同地址 free 三次
// （skipped=2），说明是「双重所有权」而非简单二次释放。
//
// 反汇编确认（receiveCallback_imp 大循环，同一栈帧内处理多个消息）：
//   0x21FF4A1  call Marshal.AllocHGlobal  → rsi = 新缓冲，存 [rbp+0x98]
//   0x21FF4B0  mov [rbp+0x60], rdi        → [rbp+0x60] = 0（rdi 已 xor）
//   0x21FF532  call 0x181d77800           → 解密，lea r9,[rbp+0x60] 回写输出指针
//   0x21FF632  call free(rsi)             → 释放 [rbp+0x98]（Marshal 缓冲）
//   0x21FF662  call free([rbp+0x60])      → 释放解密输出缓冲
//   0x21FF668  mov rax,[rbp+0x38]         → 崩溃栈 #9（释放后读下一对象）
//
// 关键：0x21FF475 test sil,2 / jbe 0x21FF69f —— sil bit1=0 时跳过分配块
//   （0x21FF44D~0x21FF4B0），导致 [rbp+0x60]/[rbp+0x98] 跨迭代残留上一迭代指针，
//   清理块再次 free 同一地址 → double-free。
//
// 本探针：
//   A. 观测两个释放点（0x21FF632 + 0x21FF662），记录 rcx + 重复次数
//   C. 在 0x21FF668（两条 free 完成后的必经汇合点）清空两个槽，根治残留
//   B. [可选] 全局 RtlAllocateHeap/RtlFreeHeap 配对，找其它 double-free 源
//
// C 是根治：清空后下一迭代 test NULL 自然跳过 free，不依赖 JS 集合。
// A 是观测：确认根治后两个释放点不再重复。
// B 是后备：仅当 C 清空后仍崩才开启（代价大，默认关）。
(function () {
  function apply(exportsObj) {
    var RTL_ALLOC_RVA = 0x2a9a0;   // ntdll!RtlAllocateHeap
    var RTL_FREE_RVA  = 0x24760;   // ntdll!RtlFreeHeap

    exportsObj.arm63 = function (fixMode, pairMode) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L63 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L63.push(o); return o; };

      var FIX = (fixMode === true || fixMode === 'true' || fixMode === 1 || fixMode === '1');
      var PAIR = (pairMode === true || pairMode === 'true' || pairMode === 1 || pairMode === '1');
      var ga = null;
      var freed632 = {}, freed662 = {};
      var cleared60 = 0, cleared98 = 0, clearErr = 0;
      var live = {}, trueDup = 0, reuseAlloc = 0, gaFree = 0, gaAlloc = 0;

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var nt = Process.getModuleByName('ntdll.dll');

        function inGA(p) {
          try {
            if (!p || p.isNull()) return false;
            return p.compare(ga.base) >= 0 && p.compare(ga.base.add(ga.size)) < 0;
          } catch (e) { return false; }
        }

        // ---- A. 两个业务释放点观测 ----
        function watchFree(rva, name, map) {
          try {
            Interceptor.attach(ga.base.add(rva), {
              onEnter: function () {
                try {
                  var p = this.context.rcx;
                  if (p.isNull()) return;
                  var key = p.toString();
                  map[key] = (map[key] || 0) + 1;
                  var rec = { k: 'GA-FREE', at: name, ptr: key, times: map[key] };
                  if (map[key] >= 2) rec.DUP = true;
                  if (map[key] >= 2 || Object.keys(map).length <= 8) L(rec);
                } catch (e) { L({ k: 'free-err', e: '' + e }); }
              }
            });
            L({ k: 'arm', n: name, rva: '0x' + rva.toString(16) });
          } catch (e) { L({ k: 'arm-fail', n: name, e: '' + e }); }
        }
        watchFree(0x21FF632, 'free@0x21FF632', freed632);
        watchFree(0x21FF662, 'free@0x21FF662', freed662);

        // ---- C. 根治清空：0x21FF668 onEnter 清空两个槽 ----
        try {
          Interceptor.attach(ga.base.add(0x21FF668), {
            onEnter: function () {
              try {
                var rbp = this.context.rbp;
                var s60 = rbp.add(0x60);
                var s98 = rbp.add(0x98);
                if (FIX) {
                  var v60 = s60.readPointer();
                  var v98 = s98.readPointer();
                  if (!v60.isNull()) { s60.writePointer(ptr(0)); cleared60++; }
                  if (!v98.isNull()) { s98.writePointer(ptr(0)); cleared98++; }
                }
              } catch (e) { clearErr++; }
            }
          });
          L({ k: 'arm', n: 'after-free@0x21FF668', rva: '0x21ff668', fix: FIX });
        } catch (e) { L({ k: 'arm-fail', n: '0x21FF668', e: '' + e }); }

        // ---- B. [可选] 全局配对 ----
        if (PAIR) {
          try {
            var pAlloc = nt.base.add(RTL_ALLOC_RVA);
            var pFree = nt.base.add(RTL_FREE_RVA);

            Interceptor.attach(pAlloc, {
              onEnter: function (args) {
                this._fromGA = inGA(this.returnAddress);
              },
              onLeave: function (ret) {
                if (!this._fromGA) return;
                var p = ret;
                if (p.isNull()) return;
                var key = p.toString();
                if (live[key]) { reuseAlloc++; L({ k: 'REUSE-ALLOC', ptr: key, n: reuseAlloc }); }
                live[key] = 1;
                gaAlloc++;
              }
            });

            Interceptor.attach(pFree, {
              onEnter: function (args) {
                if (!inGA(this.returnAddress)) return;
                var p = args[2];
                if (p.isNull()) return;
                var key = p.toString();
                gaFree++;
                if (!live[key]) {
                  trueDup++;
                  var rec = { k: 'TRUE-DOUBLE-FREE', ptr: key, n: trueDup };
                  try {
                    rec.bt = Thread.backtrace(this.context, Backtracer.FUZZY)
                      .slice(0, 10).map(function (f) {
                        try {
                          var m = Process.findModuleByAddress(f);
                          return m ? m.name + '+0x' + f.sub(m.base).toInt32().toString(16)
                                   : f.toString();
                        } catch (e) { return '?'; }
                      });
                  } catch (e) {}
                  L(rec);
                } else {
                  delete live[key];
                }
              }
            });
            L({ k: 'arm', n: 'RtlHeap配对', alloc: '0x2a9a0', free: '0x24760' });
          } catch (e) { L({ k: 'arm-fail', n: 'RtlHeap', e: '' + e }); }
        }

        out.ok = true;
        out.note = 'armed63 ' + (FIX ? 'FIX-ON' : 'OBSERVE-ONLY')
                   + (PAIR ? ' PAIR-ON' : ' PAIR-OFF');
        out.log = globalThis.__L63;
        globalThis.__STAT63 = function () {
          return {
            f632: Object.keys(freed632).length,
            f632dup: Object.keys(freed632).filter(function (k) { return freed632[k] >= 2; }).length,
            f662: Object.keys(freed662).length,
            f662dup: Object.keys(freed662).filter(function (k) { return freed662[k] >= 2; }).length,
            cleared60: cleared60, cleared98: cleared98, clearErr: clearErr,
            gaAlloc: gaAlloc, gaFree: gaFree, trueDup: trueDup, reuseAlloc: reuseAlloc,
            live: Object.keys(live).length
          };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L63;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain63 = function () {
      var a = globalThis.__L63 || [];
      globalThis.__L63 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT63 ? globalThis.__STAT63() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
