// 阶段37：统计 receiveCallback_imp 实际处理了多少帧、每帧长度与 msgid
//
// 阶段21 的核心疑问：
//   同样的 8 号帧，约 90% 的情况下连 ReturnMsg 都构造不出来。
//   到底是「帧没被读进来」，还是「读进来了但解析失败」？
//
// 关键观测点（receiveCallback_imp = 0x21FEE10，GameMsgRecvBuffer）：
//   GameMsgRecvBuffer 布局（dump.cs 权威）：
//     +0x10 m_Buffer (byte[])
//     +0x18 RecvBytes   (int)
//     +0x1C MsgLength   (int)
//     +0x20 StartPos    (int)
//
//   0x21FF2B0  movsxd r14,r13d        ; 取当前长度
//   0x21FF2C0  mov rbx,[rsi+0x10]     ; m_Buffer
//   0x21FF2CC  mov edi,[rax]          ; rax=[rsi+0x20] → StartPos
//   0x21FF2F4  call BitConverter.ToInt32(m_Buffer, StartPos)
//   0x21FF31D  call NetworkToHostOrder → 有效长度
//   0x21FF33A  mov [rbx],r8d          ; 写 MsgLength
//   0x21FF363  cmp MsgLength vs m_Buffer.Length
//
// 本探针：在 0x21FF2F4 前后读三元组，把每一帧都记下来。
// 只读。
(function () {
  function apply(exportsObj) {
    exportsObj.arm37 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L37 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L37.push(o); return o; };
      var frames = 0;
      globalThis.__FRAMES37 = function () { return frames; };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 帧解析开始：读三元组
        Interceptor.attach(A(0x21FF2C0), {
          onEnter: function () {
            try {
              var buf = this.context.rsi;
              var rec = { k: 'FRAME' };
              try { rec.recvBytes = buf.add(0x18).readS32(); } catch (e) {}
              try { rec.msgLength = buf.add(0x1c).readS32(); } catch (e) {}
              try { rec.startPos  = buf.add(0x20).readS32(); } catch (e) {}
              try {
                var arr = buf.add(0x10).readPointer();
                if (!arr.isNull()) rec.bufLen = arr.add(0x18).readS32();
              } catch (e) {}
              L(rec);
            } catch (e) { L({ k: 'FRAME-err', e: '' + e }); }
          }
        });
        L({ k: 'arm', n: 'frame-begin(read triple)', rva: '0x21FF2C0' });

        // 长度解析完成
        Interceptor.attach(A(0x21FF327), {
          onEnter: function () {
            try {
              var raw = this.context.ebx.toInt32();
              frames++;
              L({ k: 'LEN', raw: raw, eff: raw & 0xffffff, n: frames });
            } catch (e) {}
          }
        });
        L({ k: 'arm', n: 'len-parsed', rva: '0x21FF327' });

        // 是否通过容量检查
        Interceptor.attach(A(0x21FF366), {
          onEnter: function () {
            try {
              L({ k: 'PASS-CAP', need: this.context.ecx.toInt32() });
            } catch (e) {}
          }
        });
        L({ k: 'arm', n: 'cap-pass-branch', rva: '0x21FF366' });

        // 缓冲搬移（帧不完整/需压缩时走这里）
        Interceptor.attach(A(0x2200000), {
          onEnter: function () {
            try {
              var p = this.context.rsi;
              L({ k: 'COMPACT', startPos: p.add(0x20).readS32(),
                  msgLength: p.add(0x1c).readS32(),
                  recvBytes: p.add(0x18).readS32() });
            } catch (e) {}
          }
        });
        L({ k: 'arm', n: 'buffer-compact', rva: '0x2200000' });

        out.ok = true;
        out.note = 'armed37';
        out.log = globalThis.__L37;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L37;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain37 = function () {
      var a = globalThis.__L37 || [];
      globalThis.__L37 = [];
      return JSON.stringify({
        log: a,
        frames: (globalThis.__FRAMES37 ? globalThis.__FRAMES37() : null)
      });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
