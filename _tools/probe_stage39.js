// 阶段39：直接读 8 号帧的头 4 字节，与 Auth_SC 对比
//
// 已确认：
//   * 8 号帧完整到达（add=37, tooSmall=false），Auth 是 117
//   * 但 8 号帧在 0x21FF2C0 之后没有走到 0x21FF327
//   * 中间只有三步：
//       21FF2CC  mov edi,[rsi+0x20]      ; edi = StartPos
//       21FF2F4  call BitConverter.ToInt32(m_Buffer, StartPos)
//       21FF31D  call NetworkToHostOrder(len)
//       21FF327  and r8d,0xffffff        ← 这里零命中
//
// 本探针在 0x21FF2CC 读完 StartPos、在 0x21FF2F4 入口读那 4 个原始字节，
// 在 0x21FF2F9 读 BitConverter 的返回值，在 0x21FF31D 读进参。
// 三个点都命中就能拼出完整算术链；若中间断了，就能指出断在哪。
// 只读。
(function () {
  function apply(exportsObj) {
    exportsObj.arm39 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L39 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L39.push(o); return o; };
      var seq = 0;

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 读 StartPos
        Interceptor.attach(A(0x21FF2CC), {
          onEnter: function () {
            try {
              var rax = this.context.rax;          // = &StartPos
              var sp = rax.add(0).readS32();
              var buf = this.context.rsi;
              var arr = buf.add(0x10).readPointer();
              var rec = { k: 'A-startPos', startPos: sp, n: ++seq };
              // 顺带读 m_Buffer 前 8 字节（用于对照）
              try {
                if (!arr.isNull()) {
                  var b = new Uint8Array(arr.add(0x20).readByteArray(8));
                  var hx = '';
                  for (var i = 0; i < b.length; i++) hx += ('0' + b[i].toString(16)).slice(-2) + ' ';
                  rec.bufHead = hx.trim();
                  rec.arrLen = arr.add(0x18).readS32();
                }
              } catch (e) { rec.bufErr = '' + e; }
              L(rec);
            } catch (e) { L({ k: 'A-err', e: '' + e }); }
          }
        });
        L({ k: 'arm', n: 'readStartPos', rva: '0x21FF2CC' });

        // BitConverter.ToInt32 入口：rdx = startIndex
        Interceptor.attach(A(0x21FF2F4), {
          onEnter: function () {
            try {
              L({ k: 'B-toInt32', arr: this.context.rcx.toString(),
                  idx: this.context.rdx.toInt32() });
            } catch (e) { L({ k: 'B-err', e: '' + e }); }
          },
          onLeave: function (ret) {
            try {
              L({ k: 'C-toInt32-ret', v: ret.toInt32(),
                  asHex: '0x' + (ret.toInt32() >>> 0).toString(16) });
            } catch (e) {}
          }
        });
        L({ k: 'arm', n: 'BitConverter.ToInt32', rva: '0x21FF2F4' });

        // NetworkToHostOrder 入口
        Interceptor.attach(A(0x21FF31D), {
          onEnter: function () {
            try {
              L({ k: 'D-n2h', in: this.context.ecx.toInt32(),
                  asHex: '0x' + (this.context.ecx.toInt32() >>> 0).toString(16) });
            } catch (e) {}
          },
          onLeave: function (ret) {
            try {
              L({ k: 'E-n2h-ret', v: ret.toInt32(), eff: ret.toInt32() & 0xffffff });
            } catch (e) {}
          }
        });
        L({ k: 'arm', n: 'NetworkToHostOrder', rva: '0x21FF31D' });

        out.ok = true;
        out.note = 'armed39';
        out.log = globalThis.__L39;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L39;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain39 = function () {
      var a = globalThis.__L39 || [];
      globalThis.__L39 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
