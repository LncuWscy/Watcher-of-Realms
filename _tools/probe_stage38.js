// 阶段38（修正）：验证 8 号帧是否被分片到达
//
// 上版失败原因：在 onEnter 里读 this.context.ebx，Frida 报
// "cannot read property 'toInt32' of undefined"。
// 改用另一种方式：不去读寄存器快照，而是在**前一条指令**（0x21FF29C）读内存，
// 并在 0x21FF2A1（写回之后）读内存里的新值。内存读取不依赖 context 完整性。
//
// 静态：
//   21FF291  lea r8,[rsi+0x18]      ; &RecvBytes
//   21FF295  mov [rbp+0x88],r8      ; ★ 把 &RecvBytes 存到栈上，后续可读
//   21FF29C  mov edx,[r8]           ; 旧 RecvBytes
//   21FF29F  add edx, ebx           ; + 本次字节数
//   21FF2A1  mov [r8], edx          ; 写回
//   21FF2B7  cmp edx,4
//   21FF2BA  jl  0x2200000
//
// 本探针：
//   在 0x21FF2A1 读 [r8] 的**旧值**（此时尚未执行写回），
//   在 0x21FF2B0 读 [r8] 的**新值**，两者之差就是本次 recv 的字节数。
// 只读。
(function () {
  function apply(exportsObj) {
    exportsObj.arm38 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L38 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L38.push(o); return o; };
      var lastOld = null;

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 写回之前：记录旧 RecvBytes（r8 指向它）
        Interceptor.attach(A(0x21FF2A1), {
          onEnter: function () {
            try {
              var r8 = this.context.r8;
              lastOld = r8.add(0).readS32();
              L({ k: 'PRE', oldRecv: lastOld, r8: r8.toString() });
            } catch (e) { L({ k: 'pre-err', e: '' + e }); }
          }
        });
        L({ k: 'arm', n: 'write-back 前', rva: '0x21FF2A1' });

        // 写回之后：读新值，差值 = 本次字节数
        Interceptor.attach(A(0x21FF2B7), {
          onEnter: function () {
            try {
              // 从 [rbp+0x88] 取回 &RecvBytes
              var rbp = this.context.rbp;
              var p = rbp.add(0x88).readPointer();
              var now = p.add(0).readS32();
              var add = (lastOld === null) ? -1 : (now - lastOld);
              L({ k: 'ACCUM', oldRecv: lastOld, newRecv: now,
                  add: add, tooSmall: now < 4 });
            } catch (e) { L({ k: 'accum-err', e: '' + e }); }
          }
        });
        L({ k: 'arm', n: 'cmp edx,4', rva: '0x21FF2B7' });

        out.ok = true;
        out.note = 'armed38b';
        out.log = globalThis.__L38;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L38;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain38 = function () {
      var a = globalThis.__L38 || [];
      globalThis.__L38 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
