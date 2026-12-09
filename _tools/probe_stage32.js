// 阶段32：验证 PackUtil.DecodeMsgBody 的 length-4 是否为负数（越界根源）
//
// 静态（0x220F040 PackUtil.DecodeMsgBody，签名 DecodeMsgBody(byte[] data, ?, ?)）：
//
//   220F060  mov r14d,r8d          ; r8d = 参数3
//   220F063  mov rdi,rdx           ; rdi = 参数2（byte[]）
//   220F066  mov rbx,rcx           ; rbx = 参数1
//   220F0DE  test r14d,r14d
//   220F0E1  je 0x220F0E8          ; 参数3==0 的分支
//   220F0E8  test rdi,rdi
//   220F0EB  je 0x220F380          ; data==null → 退出
//   220F0F1  mov r14d,[rdi+0x18]   ; r14d = data.Length（托管数组长度）
//   220F0F5  add r14d,-4           ; ★ r14d = Length - 4，无下界检查
//   220F0F9  mov edx,r14d
//   220F103  call alloc(len=r14d)  ; 若为负 → 无符号巨大值
//   220F110  mov [rsp+0x20],r14d   ; count = r14d
//   220F123  call Array.Copy(src=data, 4, dst=new, 0, count=r14d)
//
// 若 data.Length < 4，则 count 为负 → Array.Copy 抛异常或分配巨块 → 堆破坏。
//
// 本探针读入口的真实参数与长度。只读。
(function () {
  function apply(exportsObj) {
    exportsObj.arm32 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L32 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L32.push(o); return o; };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 入口：读三个参数
        Interceptor.attach(A(0x220F040), {
          onEnter: function (args) {
            var rec = { k: 'DECODE-enter' };
            try {
              var p1 = args[0], data = args[1];
              var p3 = args[2].toInt32();
              rec.p1 = p1.toString();
              rec.dataNull = data.isNull();
              rec.p3 = p3;
              if (!data.isNull()) {
                try { rec.dataLen = data.add(0x18).readS32(); } catch (e) { rec.lenErr = '' + e; }
              }
            } catch (e) { rec.err = '' + e; }
            L(rec);
          }
        });
        L({ k: 'arm', n: 'DecodeMsgBody', rva: '0x220F040' });

        // 关键点：length-4 之后
        Interceptor.attach(A(0x220F0F5), {
          onEnter: function () {
            try {
              var len = this.context.r14d.toInt32();
              L({ k: 'LEN-4', lenBefore: len, invalid: len < 4 });
            } catch (e) {}
          }
        });

        // 分配：记录请求的字节数
        Interceptor.attach(A(0x220F103), {
          onEnter: function () {
            try {
              L({ k: 'ALLOC', reqBytes: this.context.edx.toInt32() });
            } catch (e) {}
          }
        });

        // Array.Copy 的 count
        Interceptor.attach(A(0x220F110), {
          onEnter: function () {
            try {
              L({ k: 'COPY-count', count: this.context.r14d.toInt32() });
            } catch (e) {}
          }
        });

        out.ok = true;
        out.note = 'armed32';
        out.log = globalThis.__L32;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L32;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain32 = function () {
      var a = globalThis.__L32 || [];
      globalThis.__L32 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
