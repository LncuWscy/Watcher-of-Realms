// 阶段27：实测帧解析的分配分支 —— 为什么 cmdId=8 的帧会让堆坏掉
//
// 静态已确证的机制（receiveCallback_imp, 0x21FEE10）：
//
//   0x21FF2B0  movsxd r14,r13d          ; r14d = 当前帧长度?
//   0x21FF2B7  cmp edx,4 / jl 0x2200000 ; 不足 4 字节 → 去搬缓冲
//   0x21FF2F4  call BitConverter.ToInt32(m_Buffer, startPos)   ; 读头 4 字节
//   0x21FF31D  call IPAddress.NetworkToHostOrder(len)          ; 字节序
//   0x21FF327  and r8d,0xffffff         ; 有效长度 = 低 24 位
//   0x21FF33A  mov [rbx],r8d            ; 写回 MsgLength(§+0x1C)
//   0x21FF363  cmp ecx,[rax+0x18]       ; MsgLength vs m_Buffer.Length
//   0x21FF366  jl 0x21FF3CF             ; 够 → 继续
//   0x21FF3CF  mov ebx,[rbx]            ; ebx = MsgLength
//   0x21FF3E0  lea r12d,[rbx-4]         ; r12d = 负载长度（去掉 4 字节头）
//   0x21FF3FF  cmp ebx,0x100 / jg 0x21FF431
//       ≤0x100 → 0x21FF427 call BufferPool.GetBuffer()      ; 固定 256B 池
//       >0x100 → 0x21FF43B call il2cpp_array_new(ebx)       ; 按需分配
//   0x21FF44A  lea edx,[rdi+4]          ; srcOffset = StartPos+4
//   0x21FF454  mov [rsp+0x20],r12d      ; count = 负载长度
//   0x21FF459  xor r9d,r9d              ; dstOffset = 0
//   0x21FF45F  rcx = recvBuffer.m_Buffer
//   0x21FF467  call Array.Copy(src, srcOffset, dst, dstOffset, count)
//
// 疑点：BufferPool.BufferLength 固定 256，但 count = MsgLength-4。
//       当 MsgLength 落在 (256, 260] 区间时：
//         * cmp ebx,0x100 → ebx>256 → 走按需分配，安全
//       当 MsgLength == 256 时：走池，count=252 < 256，安全。
//       → 这个边界本身看着自洽，需要用实测值验证 8 号帧的真实数字。
//
// 本探针把上面每一个值都读出来。只读。
(function () {
  function apply(exportsObj) {
    exportsObj.arm27 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L27 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L27.push(o); return o; };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var base = ga.base;
        var A = function (r) { return base.add(r); };
        var hit = 0;

        // 1) 读头 4 字节之后：拿到说明有完整帧头
        Interceptor.attach(A(0x21FF2F9), {
          onEnter: function () {
            try { this.lenAt = this.context.rax.toInt32(); } catch (e) {}
          },
          onLeave: function () {
            L({ k: 'hdr-int32', v: this.lenAt });
          }
        });

        // 2) 字节序转换后的有效长度
        Interceptor.attach(A(0x21FF327), {
          onEnter: function () {
            try {
              L({ k: 'msg-length', ebx: this.context.ebx.toInt32(),
                  len24: (this.context.ebx.toInt32() & 0xffffff) });
            } catch (e) {}
          }
        });

        // 3) 容量比较：MsgLength vs m_Buffer.Length
        Interceptor.attach(A(0x21FF363), {
          onEnter: function () {
            try {
              var need = this.context.ecx.toInt32();
              var cap = this.context.rax.add(0x18).readS32();
              L({ k: 'cap-check', need: need, cap: cap, fits: need < cap });
            } catch (e) {}
          }
        });

        // 4) 分配分支：<=0x100 走池，>0x100 走数组
        Interceptor.attach(A(0x21FF3FF), {
          onEnter: function () {
            try {
              var ebx = this.context.ebx.toInt32();
              L({ k: 'alloc-branch', msgLen: ebx, payload: ebx - 4,
                  usePool: ebx <= 0x100 });
            } catch (e) {}
          }
        });

        // 5) Array.Copy 的实际参数（越界会在这里爆）
        Interceptor.attach(A(0x21FF467), {
          onEnter: function () {
            try {
              var src = this.context.rcx;
              var srcOff = this.context.rdx.toInt32();
              var dst = this.context.r8;
              var dstOff = this.context.r9.toInt32();
              var count = this.context.rsp.add(0x20).readS32();
              var srcLen = -1, dstLen = -1;
              try { srcLen = src.add(0x18).readS32(); } catch (e) {}
              try { dstLen = dst.add(0x18).readS32(); } catch (e) {}
              L({ k: 'ArrayCopy', srcLen: srcLen, srcOff: srcOff,
                  dstLen: dstLen, dstOff: dstOff, count: count,
                  srcOverflow: (srcOff + count) > srcLen,
                  dstOverflow: (dstOff + count) > dstLen });
              hit++;
            } catch (e) { L({ k: 'ArrayCopy-err', e: '' + e }); }
          }
        });

        out.ok = true;
        out.note = 'armed27';
        out.log = globalThis.__L27;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L27;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain27 = function () {
      var a = globalThis.__L27 || [];
      globalThis.__L27 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
