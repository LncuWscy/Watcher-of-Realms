// 阶段74：全局 RtlFreeHeap 去重修复 —— 同时覆盖 free662 和 xlua 两条 double-free 链
//
// p112 铁证：全量配对抓到 3 个真 double-free，释放点都在 GA+0x64a7ac（xlua 路径），
// 与 free662 是两条独立的 double-free 链。
//
// 本探针在 ntdll RtlFreeHeap 层做全局去重：
//   - 维护「已释放集合」freed（地址 -> 释放次数）
//   - free 时若地址在 freed 集合 → 真 double-free → 跳过（返回 1 假装成功）
//   - 否则正常释放并加入 freed 集合
//
// 关键：区分地址复用（alloc 后重置）
//   - hook RtlAllocateHeap：返回地址从 freed 集合移除
//   - 这样「释放→重新分配→再释放」不会被误跳过
//
// 覆盖所有调用点，包括：
//   A. free662（receiveCallback_imp，KERNEL32 free 封装）
//   B. GA+0x64a7ac（xlua free 封装）
//
// 注意：RtlFreeHeap 是底层，free 成功返回 1。跳过 double-free 时直接返回 1，
// 避免上层检测到失败后走异常路径。
(function () {
  function apply(exportsObj) {
    var RTL_ALLOC_RVA = 0x2a9a0;
    var RTL_FREE_RVA = 0x24760;

    exportsObj.arm74 = function (fixMode) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L74 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L74.push(o); return o; };

      var FIX = (fixMode === true || fixMode === 'true' || fixMode === 1 || fixMode === '1');
      var ga = null;
      var freed = {};          // 地址 -> 释放次数
      var skipped = 0, normalFree = 0, resetOnAlloc = 0;
      var dupByCaller = {};

      function tagAddr(f) {
        try {
          var m = Process.findModuleByAddress(f);
          return m ? m.name + '+0x' + f.sub(m.base).toInt32().toString(16) : f.toString();
        } catch (e) { return '?'; }
      }

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var nt = Process.getModuleByName('ntdll.dll');

        // RtlAllocateHeap：地址复用重置
        try {
          Interceptor.attach(nt.base.add(RTL_ALLOC_RVA), {
            onLeave: function (ret) {
              if (ret.isNull()) return;
              var key = ret.toString();
              if (freed[key]) {
                delete freed[key];
                resetOnAlloc++;
              }
            }
          });
          L({ k: 'arm', n: 'RtlAllocateHeap(reset)', rva: '0x2a9a0' });
        } catch (e) { L({ k: 'arm-fail', n: 'alloc', e: '' + e }); }

        // RtlFreeHeap：全局去重
        try {
          Interceptor.attach(nt.base.add(RTL_FREE_RVA), {
            onEnter: function (args) {
              var p = args[2];
              if (p.isNull()) return;
              var key = p.toString();
              var caller = tagAddr(this.returnAddress);

              if (freed[key]) {
                // 真 double-free
                freed[key] = (freed[key] || 0) + 1;
                dupByCaller[caller] = (dupByCaller[caller] || 0) + 1;
                if (FIX) {
                  // 跳过 free：直接返回 1（假装成功）
                  this.context.rax = ptr(1);
                  // 关键：把 rip 直接设到返回地址，跳过整个 RtlFreeHeap 执行
                  this.context.rip = this.returnAddress;
                  skipped++;
                }
                if (skipped <= 10) L({ k: 'SKIP-DUP', ptr: key, caller: caller, n: skipped });
              } else {
                freed[key] = 1;
                normalFree++;
                if (normalFree <= 10) L({ k: 'NORMAL-FREE', ptr: key, caller: caller, n: normalFree });
              }
            }
          });
          L({ k: 'arm', n: 'RtlFreeHeap(全局去重)', rva: '0x24760', fix: FIX });
        } catch (e) { L({ k: 'arm-fail', n: 'free', e: '' + e }); }

        out.ok = true;
        out.note = 'armed74 ' + (FIX ? 'FIX-ON' : 'OBSERVE-ONLY');
        out.log = globalThis.__L74;
        globalThis.__STAT74 = function () {
          return {
            normalFree: normalFree, skipped: skipped, resetOnAlloc: resetOnAlloc,
            freedCount: Object.keys(freed).length,
            dupByCaller: dupByCaller
          };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L74;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain74 = function () {
      var a = globalThis.__L74 || [];
      globalThis.__L74 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT74 ? globalThis.__STAT74() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
