// 阶段77：live 配对 + 跳过真 double-free（覆盖链 A + 链 B）
//
// 完整根因（反汇编铁证）：
//   链 A：receiveCallback 清理块 free662 double-free
//         0x21FF475 test sil,2 / jbe 0x21FF69F 跳过分配块时
//         [rbp+0x60] 残留上次 Unpack 输出对象 → 重复 free
//   链 B：xlua 字符串释放 double-free（probe73 抓到 GA+0x64a7ac 调用）
//
// probe76 只修链 A（skip662=1 稳定），但进程仍崩 → 链 B 未修。
// probe75 永久去重修链 B 失败（skip64a=1985，对象地址高频复用被误判）。
//
// 本探针用 probe73 的 live 配对逻辑 + 跳过修复：
//   - hook ntdll RtlAllocateHeap：返回地址加入 live 集合
//   - hook ntdll RtlFreeHeap：地址在 live → 正常（移出）；不在 live → 真 double-free（跳过）
//   - 只处理 GameAssembly 调用方（returnAddress 在 GA 范围内），不动系统 DLL 内部
//
// 跳过 double-free 的方法：把 rip 设到 returnAddress（跳过整个 RtlFreeHeap），
// 并置 rax=1（假装 free 成功）。
//
// 这样精确区分「地址复用」（alloc 后重置 live）和「真 double-free」（未重新分配）。
(function () {
  function apply(exportsObj) {
    var RTL_ALLOC_RVA = 0x2a9a0;
    var RTL_FREE_RVA = 0x24760;

    exportsObj.arm77 = function (fixMode) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L77 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L77.push(o); return o; };

      var FIX = (fixMode === true || fixMode === 'true' || fixMode === 1 || fixMode === '1');
      var ga = null;
      var live = {};          // 地址 -> { n }
      var allocCount = 0, normalFree = 0, trueDup = 0, skipped = 0;
      var dupByCaller = {};

      function tagAddr(f) {
        try {
          var m = Process.findModuleByAddress(f);
          return m ? m.name + '+0x' + f.sub(m.base).toInt32().toString(16) : f.toString();
        } catch (e) { return '?'; }
      }

      function inGA(p) {
        try {
          if (!p || p.isNull()) return false;
          return p.compare(ga.base) >= 0 && p.compare(ga.base.add(ga.size)) < 0;
        } catch (e) { return false; }
      }

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var nt = Process.getModuleByName('ntdll.dll');

        // RtlAllocateHeap：live 集合
        try {
          Interceptor.attach(nt.base.add(RTL_ALLOC_RVA), {
            onEnter: function (args) {
              this._fromGA = inGA(this.returnAddress);
              this._size = args[2];
            },
            onLeave: function (ret) {
              if (!this._fromGA) return;
              if (ret.isNull()) return;
              var key = ret.toString();
              if (live[key]) {
                live[key].n = (live[key].n || 0) + 1;
              } else {
                live[key] = { n: 1, size: this._size ? this._size.toInt32() : 0 };
                allocCount++;
              }
            }
          });
          L({ k: 'arm', n: 'RtlAllocateHeap', rva: '0x2a9a0' });
        } catch (e) { L({ k: 'arm-fail', n: 'alloc', e: '' + e }); }

        // RtlFreeHeap：live 配对 + 跳过
        try {
          Interceptor.attach(nt.base.add(RTL_FREE_RVA), {
            onEnter: function (args) {
              if (!inGA(this.returnAddress)) return;
              var p = args[2];
              if (p.isNull()) return;
              var key = p.toString();
              var caller = tagAddr(this.returnAddress);

              if (live[key]) {
                // 正常释放
                delete live[key];
                normalFree++;
              } else {
                // 真 double-free
                trueDup++;
                dupByCaller[caller] = (dupByCaller[caller] || 0) + 1;
                if (FIX) {
                  this.context.rax = ptr(1);          // 假装 free 成功
                  this.context.rip = this.returnAddress;  // 跳过 RtlFreeHeap
                  skipped++;
                }
                if (trueDup <= 10) {
                  var rec = { k: 'TRUE-DOUBLE-FREE', ptr: key, caller: caller, n: trueDup };
                  if (FIX) rec.skipped = true;
                  try {
                    rec.bt = Thread.backtrace(this.context, Backtracer.FUZZY)
                      .slice(0, 8).map(tagAddr);
                  } catch (e) {}
                  L(rec);
                }
              }
            }
          });
          L({ k: 'arm', n: 'RtlFreeHeap', rva: '0x24760', fix: FIX });
        } catch (e) { L({ k: 'arm-fail', n: 'free', e: '' + e }); }

        out.ok = true;
        out.note = 'armed77 ' + (FIX ? 'FIX-ON' : 'OBSERVE-ONLY');
        out.log = globalThis.__L77;
        globalThis.__STAT77 = function () {
          return {
            alloc: allocCount, normalFree: normalFree, trueDup: trueDup,
            skipped: skipped, live: Object.keys(live).length,
            dupByCaller: dupByCaller
          };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L77;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain77 = function () {
      var a = globalThis.__L77 || [];
      globalThis.__L77 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT77 ? globalThis.__STAT77() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
