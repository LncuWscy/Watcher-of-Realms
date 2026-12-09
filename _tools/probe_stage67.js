// 阶段67：精确修复 —— 0x21FF4B0 强制 rdi=0（编译器寄存器分配 bug）
//
// p103 决定性坐实：
//   SLOT-INIT(0x21FF4B0) 执行 2 次，Unpack(0x21FF532) 执行 0 次
//   free662 释放同一地址 0x13ee4fbf4f0 两次
//   该地址来自 0x21FF4B0 写入 [rbp+0x60] 的 rdi 值
//
// 根因（反汇编铁证）：
//   0x21FF44D  xor edi,edi          ; 本意 rdi=0，用于 [rbp+0x60] 初始化
//   0x21FF467  call 0x182aa1f40     ; ← 破坏 rdi（caller-saved），rdi 变垃圾
//   0x21FF4B0  mov [rbp+0x60],rdi   ; ← 写入垃圾 rdi，而非 0
//   0x21FF51D  je 0x20062b          ; [rax+8]==0 时跳过 Unpack
//   0x21FF638  mov rbx,[rbp+0x60]   ; 读回垃圾值
//   0x21FF662  call free(rbx)       ; 重复 free 同一垃圾地址 → 堆损坏
//
// 这是 IL2CPP 编译器的寄存器分配 bug（rdi 生命周期被 call 打断仍被引用）。
//
// 精确修复：hook 0x21FF4B0 onEnter，强制 rdi=0。
//   - Unpack 正常执行时，[rbp+0x60] 被 Unpack 写回有效对象，free662 正常释放
//   - Unpack 跳过时，[rbp+0x60]=0，free662 走 je 跳过
//
// 同时观测 rdi 真实值验证假设。
(function () {
  function apply(exportsObj) {
    exportsObj.arm67 = function (fixMode) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L67 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L67.push(o); return o; };

      var FIX = (fixMode === true || fixMode === 'true' || fixMode === 1 || fixMode === '1');
      var ga = null;
      var slotInit = 0, rdiVal = null, fixCount = 0;
      var unpkSeq = 0, freeSeq = 0, lastUnpk = null;

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 1. 0x21FF4B0：观测 rdi + 可选强制清零
        try {
          Interceptor.attach(A(0x21FF4B0), {
            onEnter: function () {
              try {
                slotInit++;
                rdiVal = this.context.rdi.toString();
                var rec = { k: 'SLOT-INIT', n: slotInit, rdi: rdiVal };
                if (FIX) {
                  this.context.rdi = ptr(0);
                  fixCount++;
                  rec.fixed = true;
                }
                if (slotInit <= 20) L(rec);
              } catch (e) { L({ k: 'slot-err', e: '' + e }); }
            }
          });
          L({ k: 'arm', n: 'slot-init@0x21FF4B0', rva: '0x21ff4b0', fix: FIX });
        } catch (e) { L({ k: 'arm-fail', n: 'slot-init', e: '' + e }); }

        // 2. Unpack 0x21FF532 onLeave：观测写回
        try {
          Interceptor.attach(A(0x21FF532), {
            onLeave: function () {
              try {
                var v = this.context.rbp.add(0x60).readPointer();
                unpkSeq++;
                var key = v.isNull() ? 'NULL' : v.toString();
                lastUnpk = key;
                if (unpkSeq <= 20) L({ k: 'UNPK', n: unpkSeq, ptr: key });
              } catch (e) { L({ k: 'unpk-err', e: '' + e }); }
            }
          });
          L({ k: 'arm', n: 'Unpack@0x21FF532', rva: '0x21ff532' });
        } catch (e) { L({ k: 'arm-fail', n: 'Unpack', e: '' + e }); }

        // 3. free662 0x21FF662：观测
        try {
          Interceptor.attach(A(0x21FF662), {
            onEnter: function () {
              try {
                var p = this.context.rcx;
                freeSeq++;
                var key = p.isNull() ? 'NULL' : p.toString();
                var rec = { k: 'FREE662', n: freeSeq, ptr: key };
                if (lastUnpk !== null) rec.unpkEqFree = (key === lastUnpk);
                if (freeSeq > 1) rec.sameAsPrevFree = (key === globalThis.__prevF67);
                globalThis.__prevF67 = key;
                if (freeSeq <= 20) L(rec);
              } catch (e) { L({ k: 'f662-err', e: '' + e }); }
            }
          });
          L({ k: 'arm', n: 'free662@0x21FF662', rva: '0x21ff662' });
        } catch (e) { L({ k: 'arm-fail', n: 'free662', e: '' + e }); }

        out.ok = true;
        out.note = 'armed67 ' + (FIX ? 'FIX-RDI0-ON' : 'OBSERVE-ONLY');
        out.log = globalThis.__L67;
        globalThis.__STAT67 = function () {
          return { slotInit: slotInit, fixCount: fixCount, unpk: unpkSeq, free662: freeSeq };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L67;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain67 = function () {
      var a = globalThis.__L67 || [];
      globalThis.__L67 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT67 ? globalThis.__STAT67() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
