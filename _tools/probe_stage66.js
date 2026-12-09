// 阶段66：Unpack 输出地址 vs free662 地址 —— 坐实「复用 vs 残留」
//
// 事实链：
//   free632(0x21FF632) 释放 [rbp+0x98]（AllocHGlobal 输入缓冲），每次不同地址，正常
//   free662(0x21FF662) 释放 [rbp+0x60]（Unpack 输出对象），跨响应同一地址（DUP）
//   probe63 清空 [rbp+0x60] 后仍 dup → 不是简单残留
//
// 待证假设：
//   (A) Unpack(0x21FF532) 每次写回 [rbp+0x60] 同一地址（对象复用，不该重复 free）
//   (B) sil bit1=0 时跳过 Unpack，[rbp+0x60] 残留上次地址
//
// 观测：
//   1. Unpack 调用点 0x21FF532 onLeave → 读 [rbp+0x60]，记录写回地址
//   2. free662 0x21FF662 onEnter → 记录 free 地址，对比最后 Unpack 写回地址
//   3. 0x21FF4B0（mov [rbp+0x60],rdi）→ 记录 slot 初始化次数（sil bit1=1 分支）
(function () {
  function apply(exportsObj) {
    exportsObj.arm66 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L66 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L66.push(o); return o; };

      var ga = null;
      var unpkSeq = 0, lastUnpk = null, freeSeq = 0;

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 1. Unpack 写回观测
        try {
          Interceptor.attach(A(0x21FF532), {
            onLeave: function () {
              try {
                var v = this.context.rbp.add(0x60).readPointer();
                unpkSeq++;
                var key = v.isNull() ? 'NULL' : v.toString();
                var prev = lastUnpk;
                if (unpkSeq <= 20) L({ k: 'UNPK', n: unpkSeq, ptr: key });
                if (prev !== null && prev !== key) {
                  L({ k: 'UNPK-CHANGED', n: unpkSeq, from: prev, to: key });
                }
                lastUnpk = key;
              } catch (e) { L({ k: 'unpk-err', e: '' + e }); }
            }
          });
          L({ k: 'arm', n: 'Unpack@0x21FF532', rva: '0x21ff532' });
        } catch (e) { L({ k: 'arm-fail', n: 'Unpack', e: '' + e }); }

        // 2. free662 观测 + 对比 Unpack
        try {
          Interceptor.attach(A(0x21FF662), {
            onEnter: function () {
              try {
                var p = this.context.rcx;
                freeSeq++;
                var key = p.isNull() ? 'NULL' : p.toString();
                var rec = { k: 'FREE662', n: freeSeq, ptr: key };
                if (lastUnpk !== null) rec.unpkEqFree = (key === lastUnpk);
                if (freeSeq > 1) {
                  rec.sameAsPrevFree = (key === globalThis.__prevF662);
                }
                globalThis.__prevF662 = key;
                if (freeSeq <= 20) L(rec);
              } catch (e) { L({ k: 'f662-err', e: '' + e }); }
            }
          });
          L({ k: 'arm', n: 'free662@0x21FF662', rva: '0x21ff662' });
        } catch (e) { L({ k: 'arm-fail', n: 'free662', e: '' + e }); }

        // 3. slot 初始化计数
        try {
          Interceptor.attach(A(0x21FF4B0), {
            onEnter: function () {
              try {
                var n = (globalThis.__slotInit = (globalThis.__slotInit || 0) + 1);
                if (n <= 20) L({ k: 'SLOT-INIT', n: n });
              } catch (e) {}
            }
          });
          L({ k: 'arm', n: 'slot-init@0x21FF4B0', rva: '0x21ff4b0' });
        } catch (e) { L({ k: 'arm-fail', n: 'slot-init', e: '' + e }); }

        out.ok = true;
        out.note = 'armed66';
        out.log = globalThis.__L66;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L66;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain66 = function () {
      var a = globalThis.__L66 || [];
      globalThis.__L66 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
