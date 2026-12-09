// 阶段28（修正版）：验证 0x21FF5AF 处的「写错误码到栈数组」是否越界
//
// 静态依据（receiveCallback_imp）：
//   0x21FF2B3  mov [rbp+0x50], r14d     ; 保存索引（初始 r13d）
//   0x21FF599  call Marshal.Copy
//   0x21FF5A0  inc r13d
//   0x21FF5A7  movsxd rax, [rbp+0x50]   ; rax = 索引
//   0x21FF5AB  mov rcx, [rbp+0x30]      ; rcx = 栈上 int 数组对象
//   0x21FF5AF  mov [rcx+rax*4+4], 0x41b ; ★ 越界写候选
//
// 托管数组布局（IL2CPP）：+0x18 = 长度(元素数)，+0x20 = 首个元素
// 因此写入偏移 = index*4 + 4，若 >= length*4 就越界。
//
// 注意：只读寄存器与内存，不修改。
(function () {
  function apply(exportsObj) {
    exportsObj.arm28 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L28 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L28.push(o); return o; };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        function attachWrite(rva, name) {
          Interceptor.attach(A(rva), {
            onEnter: function () {
              var rec = { k: 'W', n: name };
              try {
                var idx = this.context.rax.toInt32();
                var arr = this.context.rcx;
                rec.idx = idx;
                rec.arr = arr.toString();
                if (!arr.isNull()) {
                  try { rec.len = arr.add(0x18).readS32(); } catch (e) { rec.lenErr = '' + e; }
                  if (typeof rec.len === 'number') {
                    var off = idx * 4 + 4;
                    rec.off = off;
                    rec.bytes = rec.len * 4;
                    rec.oob = (idx < 0) || (off >= rec.bytes);
                  }
                }
              } catch (e) { rec.err = '' + e; }
              L(rec);
            }
          });
          L({ k: 'arm', n: name, rva: '0x' + rva.toString(16) });
        }

        attachWrite(0x21FF5AF, 'W1_0x41b');
        attachWrite(0x21FFF69, 'W2_0x4e3');

        Interceptor.attach(A(0x21FF467), {
          onEnter: function () {
            try {
              L({ k: 'Copy', count: this.context.rsp.add(0x20).readS32(),
                  srcOff: this.context.rdx.toInt32(),
                  dstLen: this.context.r8.add(0x18).readS32() });
            } catch (e) {}
          }
        });

        // 扩容分支：容量不足时走这里（+0x400）
        Interceptor.attach(A(0x21FF388), {
          onEnter: function () {
            try {
              L({ k: 'GROW', add: this.context.rdx.toInt32() });
            } catch (e) {}
          }
        });

        out.ok = true;
        out.note = 'armed28';
        out.log = globalThis.__L28;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L28;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain28 = function () {
      var a = globalThis.__L28 || [];
      globalThis.__L28 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
