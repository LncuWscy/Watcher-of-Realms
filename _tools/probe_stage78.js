// 阶段78：清理块第二入口 0x21FF5B9 的 slot60 残留验证 + 修复
//
// 根因（反汇编铁证，本阶段确认）：
//   receiveCallback 清理块有**两个入口**：
//   入口1（正常）：0x21FF4B0 写 slot60=0 → 0x21FF532 Unpack 写回 → 0x21FF605 清理
//   入口2（0x21FF5B9）：跳过 slot60 初始化，直接 0x21FF605 清理
//
//   从入口2进入时，[rbp+0x60] 残留上一次 Unpack 写回的对象指针，
//   0x21FF662 再次 free 同一地址 → double-free → 堆损坏。
//
// 这解释了所有矛盾：
//   p104 强制 rdi=0 无效（走入口2，不执行 0x21FF4B0）
//   p107 slot-init 零命中但 free662 命中（入口2）
//   p105 同一 rbp/slot60/rcx（栈帧复用 + slot60 残留）
//
// 本探针：
//   1. 观测 0x21FF5B9（入口2）和 0x21FF605（清理块）的命中 + slot60 值
//   2. 修复：hook 0x21FF5B9 onEnter 清空 slot60（从入口2进入时 slot60 应为 0）
(function () {
  function apply(exportsObj) {
    exportsObj.arm78 = function (fixMode) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L78 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L78.push(o); return o; };

      var FIX = (fixMode === true || fixMode === 'true' || fixMode === 1 || fixMode === '1');
      var ga = null;
      var entry2 = 0, cleanup = 0, fixCount = 0;
      var slot60AtCleanup = {};

      function readSlot(rbp) {
        try {
          var v = rbp.add(0x60).readPointer();
          return v.isNull() ? 'NULL' : v.toString();
        } catch (e) { return 'ERR'; }
      }

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 1. 入口2 0x21FF5B9：观测 + 可选清空 slot60
        try {
          Interceptor.attach(A(0x21FF5B9), {
            onEnter: function () {
              try {
                entry2++;
                var slot60 = readSlot(this.context.rbp);
                if (FIX) {
                  this.context.rbp.add(0x60).writePointer(ptr(0));
                  fixCount++;
                }
                if (entry2 <= 20) {
                  var rec = { k: 'ENTRY2', n: entry2, slot60: slot60 };
                  if (FIX) rec.fixed = true;
                  L(rec);
                }
              } catch (e) { L({ k: 'e2-err', e: '' + e }); }
            }
          });
          L({ k: 'arm', n: 'entry2@0x21FF5B9', rva: '0x21ff5b9', fix: FIX });
        } catch (e) { L({ k: 'arm-fail', n: 'entry2', e: '' + e }); }

        // 2. 清理块 0x21FF605：观测 slot60（修复前）
        try {
          Interceptor.attach(A(0x21FF605), {
            onEnter: function () {
              try {
                cleanup++;
                var slot60 = readSlot(this.context.rbp);
                slot60AtCleanup[slot60] = (slot60AtCleanup[slot60] || 0) + 1;
                if (cleanup <= 20) L({ k: 'CLEANUP', n: cleanup, slot60: slot60 });
              } catch (e) { L({ k: 'cl-err', e: '' + e }); }
            }
          });
          L({ k: 'arm', n: 'cleanup@0x21FF605', rva: '0x21ff605' });
        } catch (e) { L({ k: 'arm-fail', n: 'cleanup', e: '' + e }); }

        // 3. free662：观测（确认 double-free 是否消除）
        try {
          Interceptor.attach(A(0x21FF662), {
            onEnter: function () {
              try {
                var p = this.context.rcx;
                var key = p.isNull() ? 'NULL' : p.toString();
                L({ k: 'FREE662', ptr: key });
              } catch (e) {}
            }
          });
          L({ k: 'arm', n: 'free662', rva: '0x21ff662' });
        } catch (e) { L({ k: 'arm-fail', n: 'f662', e: '' + e }); }

        out.ok = true;
        out.note = 'armed78 ' + (FIX ? 'FIX-ON' : 'OBSERVE-ONLY');
        out.log = globalThis.__L78;
        globalThis.__STAT78 = function () {
          return { entry2: entry2, cleanup: cleanup, fixCount: fixCount };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L78;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain78 = function () {
      var a = globalThis.__L78 || [];
      globalThis.__L78 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT78 ? globalThis.__STAT78() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
