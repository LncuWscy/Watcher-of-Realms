// 阶段71：修正 probe60 去重 —— AllocHGlobal 时重置 freed 集合（区分地址复用 vs 真 double-free）
//
// 根因已锁定（p100~p107 铁证）：
//   free662(0x21FF662) 确定性 double-free：跨响应残留同一 [rbp+0x60] 指针
//   free632(0x21FF632) 正常：每次 AllocHGlobal 新分配
//   probe60 去重能推进（p93 活 21s），但 p96 4.9s 崩
//
// probe60 的缺陷：
//   freed[key]=1 永久保留，若地址「释放→AllocHGlobal 重新分配→再释放」，
//   第二次正常释放被误跳过 → 内存泄漏 → 泄漏累积触发崩溃
//
// 本探针修正：
//   - hook AllocHGlobal（RVA 0x22d52b0）：返回地址从 freed 集合移除（地址复用重置）
//   - hook free662：若地址在 freed 集合 → 跳过（真 double-free）；否则正常释放并加入集合
//
// 这样精确区分：
//   (a) 真 double-free：free 后未重新分配就再次 free → 跳过第二次
//   (b) 地址复用：free 后重新分配 → freed 已重置 → 正常释放
(function () {
  function apply(exportsObj) {
    var ALLOC_RVA = 0x22d52b0;   // Marshal.AllocHGlobal

    exportsObj.arm71 = function (fixMode) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L71 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L71.push(o); return o; };

      var FIX = (fixMode === true || fixMode === 'true' || fixMode === 1 || fixMode === '1');
      var ga = null;
      var freed = {};          // 地址 -> 释放次数
      var skipped = 0, normalFree = 0, resetOnAlloc = 0;
      var freed662 = {};

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // hook AllocHGlobal：重置 freed 集合（地址复用）
        try {
          Interceptor.attach(A(ALLOC_RVA), {
            onLeave: function (ret) {
              try {
                if (ret.isNull()) return;
                var key = ret.toString();
                if (freed[key]) {
                  delete freed[key];
                  resetOnAlloc++;
                  if (resetOnAlloc <= 10) L({ k: 'RESET-ON-ALLOC', ptr: key, n: resetOnAlloc });
                }
              } catch (e) {}
            }
          });
          L({ k: 'arm', n: 'AllocHGlobal(reset)', rva: '0x22d52b0' });
        } catch (e) { L({ k: 'arm-fail', n: 'AllocHGlobal', e: '' + e }); }

        // hook free662：精确去重（含地址复用重置）
        try {
          Interceptor.attach(A(0x21FF662), {
            onEnter: function () {
              try {
                var p = this.context.rcx;
                if (p.isNull()) return;
                var key = p.toString();
                freed662[key] = (freed662[key] || 0) + 1;
                if (freed[key]) {
                  // 真 double-free：跳过
                  if (FIX) this.context.rip = A(0x21FF668);
                  skipped++;
                  if (skipped <= 10) L({ k: 'SKIP-DUP', ptr: key, n: skipped });
                } else {
                  // 正常释放
                  freed[key] = 1;
                  normalFree++;
                  if (normalFree <= 10) L({ k: 'NORMAL-FREE', ptr: key, n: normalFree });
                }
              } catch (e) { L({ k: 'f662-err', e: '' + e }); }
            }
          });
          L({ k: 'arm', n: 'free662(精确去重)', rva: '0x21ff662', fix: FIX });
        } catch (e) { L({ k: 'arm-fail', n: 'free662', e: '' + e }); }

        out.ok = true;
        out.note = 'armed71 ' + (FIX ? 'FIX-ON' : 'OBSERVE-ONLY');
        out.log = globalThis.__L71;
        globalThis.__STAT71 = function () {
          return {
            normalFree: normalFree, skipped: skipped, resetOnAlloc: resetOnAlloc,
            freedCount: Object.keys(freed).length,
            f662: Object.keys(freed662).length,
            f662dup: Object.keys(freed662).filter(function (k) { return freed662[k] >= 2; }).length
          };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L71;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain71 = function () {
      var a = globalThis.__L71 || [];
      globalThis.__L71 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT71 ? globalThis.__STAT71() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
