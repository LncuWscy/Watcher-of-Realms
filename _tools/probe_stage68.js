// 阶段68：free662 命中时直接读 [rbp+0x60] vs rcx，定位非零来源
//
// p104 关键矛盾：
//   slot-init(0x21FF4B0) 写 [rbp+0x60]=rdi，且 rdi 实测=0
//   但 free662 仍释放非零地址 0x26a6a65f4d0
//
// 反汇编清理块（铁证）：
//   0x21FF605  mov rsi,[rbp+0x98]
//   0x21FF632  call free(rsi)        ; free632
//   0x21FF638  mov rbx,[rbp+0x60]
//   0x21FF63c  test rbx,rbx
//   0x21FF63f  je 0x21FF668
//   0x21FF65f  mov rcx,rbx
//   0x21FF662  call free(rbx)        ; free662，rcx=rbx=[rbp+0x60]
//
// 如果 [rbp+0x60] 真的被写成 0，free662 不该被命中（je 跳过）。
// 但实测被命中且释放非零 → [rbp+0x60] 非零。
//
// 可能：
//   (a) free662 命中来自另一线程（threadId 不同）
//   (b) [rbp+0x60] 被 0x220062B 路径间接写入
//   (c) rbp 本身不同（free662 命中的是另一个栈帧）
//
// 本探针：free662 onEnter 直接读 rbp/rcx/rbx/[rbp+0x60]/[rbp+0x98]/threadId，
//   一次定位非零来源。
(function () {
  function apply(exportsObj) {
    exportsObj.arm68 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L68 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L68.push(o); return o; };

      var ga = null;
      var seq = 0;

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // free662：直接读所有相关寄存器/槽位
        try {
          Interceptor.attach(A(0x21FF662), {
            onEnter: function () {
              try {
                seq++;
                var rbp = this.context.rbp;
                var rcx = this.context.rcx;
                var rbx = this.context.rbx;
                var slot60 = rbp.add(0x60).readPointer();
                var slot98 = rbp.add(0x98).readPointer();
                var slot38 = rbp.add(0x38).readPointer();
                var rec = {
                  k: 'FREE662',
                  n: seq,
                  tid: Process.getCurrentThreadId(),
                  rbp: rbp.toString(),
                  rcx: rcx.toString(),
                  rbx: rbx.toString(),
                  slot60: slot60.isNull() ? 'NULL' : slot60.toString(),
                  slot98: slot98.isNull() ? 'NULL' : slot98.toString(),
                  slot38: slot38.isNull() ? 'NULL' : slot38.toString(),
                  rcxEqSlot60: (rcx.toString() === slot60.toString())
                };
                if (seq <= 30) L(rec);
              } catch (e) { L({ k: 'f662-err', e: '' + e }); }
            }
          });
          L({ k: 'arm', n: 'free662@0x21FF662', rva: '0x21ff662' });
        } catch (e) { L({ k: 'arm-fail', n: 'free662', e: '' + e }); }

        // slot-init：记录 threadId，对比 free662 是否同线程
        try {
          Interceptor.attach(A(0x21FF4B0), {
            onEnter: function () {
              try {
                var n = (globalThis.__si68 = (globalThis.__si68 || 0) + 1);
                if (n <= 10) L({
                  k: 'SLOT-INIT', n: n,
                  tid: Process.getCurrentThreadId(),
                  rbp: this.context.rbp.toString()
                });
              } catch (e) {}
            }
          });
          L({ k: 'arm', n: 'slot-init@0x21FF4B0', rva: '0x21ff4b0' });
        } catch (e) { L({ k: 'arm-fail', n: 'slot-init', e: '' + e }); }

        // Unpack 本体 0x181d77800 入口：确认是否真执行（可能内联/别处调用）
        try {
          Interceptor.attach(A(0x1d77800), {
            onEnter: function () {
              try {
                var n = (globalThis.__up68 = (globalThis.__up68 || 0) + 1);
                if (n <= 10) L({ k: 'UNPACK-BODY', n: n, tid: Process.getCurrentThreadId() });
              } catch (e) {}
            }
          });
          L({ k: 'arm', n: 'UnpackBody@0x1d77800', rva: '0x1d77800' });
        } catch (e) { L({ k: 'arm-fail', n: 'UnpackBody', e: '' + e }); }

        out.ok = true;
        out.note = 'armed68';
        out.log = globalThis.__L68;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L68;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain68 = function () {
      var a = globalThis.__L68 || [];
      globalThis.__L68 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
