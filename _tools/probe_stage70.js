// 阶段70：定位 slot60 的真实写入点
//
// 矛盾铁证：
//   probe67 强制 0x21FF4B0 的 rdi=0 → slot60 应=0
//   但 free662 仍释放非零（probe67 p104 / probe68 p105）
//   且 Unpack(0x21FF532) 执行 0 次（probe66 p103）
//
// 候选写入点（0x21FF4B0 之后、0x21FF638 之前）：
//   0x21FF4B0  mov [rbp+0x60], rdi      ← 已知，rdi=0
//   0x21FF4E2  call 0x1822d53c0          ← 未知，可能写 slot60
//   0x21FF532  call 0x181d77800          ← Unpack，r9=lea [rbp+0x60]
//
// 本探针：在三个点 onLeave 读 [rbp+0x60]，一次定位哪一步让 slot60 变非零。
(function () {
  function apply(exportsObj) {
    exportsObj.arm70 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L70 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L70.push(o); return o; };

      var ga = null;
      var seq = 0;

      function readSlot(rbp, tag) {
        try {
          var v = rbp.add(0x60).readPointer();
          return v.isNull() ? 'NULL' : v.toString();
        } catch (e) { return 'ERR'; }
      }

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 1. 0x21FF4B0 onLeave：读 slot60
        try {
          Interceptor.attach(A(0x21FF4B0), {
            onLeave: function () {
              seq++;
              if (seq <= 20) L({ k: 'AFTER-4B0', n: seq, slot60: readSlot(this.context.rbp, '4B0') });
            }
          });
          L({ k: 'arm', n: '0x21FF4B0 onLeave', rva: '0x21ff4b0' });
        } catch (e) { L({ k: 'arm-fail', n: '4B0', e: '' + e }); }

        // 2. 0x21FF4E2 onLeave：读 slot60（call 0x1822d53c0 之后）
        try {
          Interceptor.attach(A(0x21FF4E2), {
            onLeave: function () {
              seq++;
              if (seq <= 20) L({ k: 'AFTER-4E2', n: seq, slot60: readSlot(this.context.rbp, '4E2') });
            }
          });
          L({ k: 'arm', n: '0x21FF4E2 onLeave', rva: '0x21ff4e2' });
        } catch (e) { L({ k: 'arm-fail', n: '4E2', e: '' + e }); }

        // 3. 0x21FF532 onLeave：读 slot60（Unpack 之后）
        try {
          Interceptor.attach(A(0x21FF532), {
            onLeave: function () {
              seq++;
              if (seq <= 20) L({ k: 'AFTER-532', n: seq, slot60: readSlot(this.context.rbp, '532') });
            }
          });
          L({ k: 'arm', n: '0x21FF532 onLeave', rva: '0x21ff532' });
        } catch (e) { L({ k: 'arm-fail', n: '532', e: '' + e }); }

        // 4. free662 onEnter：读 slot60（对照）
        try {
          Interceptor.attach(A(0x21FF662), {
            onEnter: function () {
              seq++;
              if (seq <= 20) L({ k: 'AT-662', n: seq, slot60: readSlot(this.context.rbp, '662'), rcx: this.context.rcx.toString() });
            }
          });
          L({ k: 'arm', n: 'free662', rva: '0x21ff662' });
        } catch (e) { L({ k: 'arm-fail', n: '662', e: '' + e }); }

        out.ok = true;
        out.note = 'armed70';
        out.log = globalThis.__L70;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L70;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain70 = function () {
      var a = globalThis.__L70 || [];
      globalThis.__L70 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
