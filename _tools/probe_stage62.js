// 阶段62：全局 hook IL2CPP free，检测所有 double-free（不只 0x21FF662）
//
// 阶段60 修复了 0x21FF662 的 double-free，但崩溃仍在。
// 说明还有其它 double-free 点。本探针 hook IL2CPP 的底层 free 函数，
// 全局检测所有重复释放。
//
// 释放函数地址：0x21FF632/0x21FF662 的 GOT 槽 0x3ECB1D8 → 运行时函数。
// 但这个函数地址是运行时的（GOT 重定位后），静态拿不到。
// 改用：直接 hook 0x21FF632 和 0x21FF662 两个点，加上其它可能的释放点。
//
// 更全面：hook ntdll!RtlFreeHeap（所有 free 最终都走这里），
// 记录所有被释放的堆块，检测重复释放。
(function () {
  function apply(exportsObj) {
    exportsObj.arm62 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L62 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L62.push(o); return o; };

      var freed = {};      // 地址 -> 次数
      var dupCount = 0;

      try {
        // RtlFreeHeap(heap, flags, ptr) —— rcx=heap, r8=ptr
        // 用 RVA 定位（之前解析过 ntdll RVA，但 RtlFreeHeap 的 RVA 需重新算）
        // 简化：从磁盘 PE 解析 RtlFreeHeap 的 RVA
        var nt = Process.getModuleByName('ntdll.dll');
        
        // RtlFreeHeap RVA = 0x24760（磁盘 PE 解析，绕开 getExportByName）
        var freeHeapPtr = nt.base.add(0x24760);
        L({ k: 'addr', n: 'RtlFreeHeap', v: freeHeapPtr.toString() });

        Interceptor.attach(freeHeapPtr, {
          onEnter: function (args) {
            try {
              var p = args[2];   // r8 = 被释放的堆块指针
              if (p.isNull()) return;
              var key = p.toString();
              freed[key] = (freed[key] || 0) + 1;
              if (freed[key] >= 2) {
                dupCount++;
                L({ k: 'HEAP-DUP-FREE', ptr: key, times: freed[key], n: dupCount });
              }
            } catch (e) {}
          }
        });

        out.ok = true;
        out.note = 'armed62';
        out.log = globalThis.__L62;
        globalThis.__STAT62 = function () { return { dup: dupCount, tracked: Object.keys(freed).length }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L62;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain62 = function () {
      var a = globalThis.__L62 || [];
      globalThis.__L62 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT62 ? globalThis.__STAT62() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
