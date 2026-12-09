// 阶段29：验证「栈错误码数组」的索引是否会越过缓冲区容量
//
// 静态结构（receiveCallback_imp）：
//   21FEEE6  sub rsp,0x50            ; ★ 分配 0x50 字节局部缓冲
//   21FEEEA  lea rcx,[rsp+0x40]
//   21FEEEF  mov [rbp+0x30],rcx      ; rcx = 该缓冲区基址
//   21FEEF9  mov r13d,0xffffffff     ; 索引初值 -1
//   21FEFF0 / 21FF0D2 / 21FF5FB / 21FF981 / 21FFE90
//            mov [rbp+0x30],rax/... ; 基址会被反复重置
//
//   三处写入（IL2CPP 错误码数组模式）：
//   21FF5AF  mov [rcx+rax*4+4],0x41b   rax=[rbp+0x50]
//   21FF939  mov [r14+rax*4+4],0x6c8   rax=[rbp+0x50]
//   21FFF69  mov [r14+rax*4+4],0x4e3   rax=r13d
//
//   索引来源：
//   21FF2B3  mov [rbp+0x50],r14d   (r14d = r13d 副本)
//   21FF69F  mov [rbp+0x50],r13d
//   每次写入前都有 inc r13d
//
// 判定：缓冲区 = 0x50 字节 = 20 个 int。
//       写入偏移 = idx*4+4。若 idx >= 19 → 偏移 >= 80 = 缓冲区尾，越界。
//       （idx=-1 时偏移=0，正好是首元素，属正常）
//
// 本探针只读：记录每次写入的 idx，统计最大值。只读不改。
(function () {
  function apply(exportsObj) {
    exportsObj.arm29 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L29 = [];
      var maxIdx = -999;
      var samples = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L29.push(o); return o; };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 缓冲区容量：sub rsp,0x50 → 0x50 字节 → 20 个 int
        var BUF_BYTES = 0x50;
        var MAX_INT = BUF_BYTES / 4;   // 20

        function watch(rva, name) {
          Interceptor.attach(A(rva), {
            onEnter: function () {
              try {
                var idx = this.context.rax.toInt32();
                var base = this.context.rcx;
                var off = idx * 4 + 4;
                if (idx > maxIdx) maxIdx = idx;
                if (samples.length < 40) {
                  samples.push({ n: name, idx: idx, off: off });
                }
                // 越界判定：偏移超出 [0, BUF_BYTES)
                var oob = (off < 0) || (off + 4 > BUF_BYTES);
                if (oob) {
                  L({ k: 'OOB', n: name, idx: idx, off: off,
                      bufBytes: BUF_BYTES, base: base.toString() });
                }
              } catch (e) {}
            }
          });
          L({ k: 'arm', n: name, rva: '0x' + rva.toString(16) });
        }

        watch(0x21FF5AF, 'W_41b');
        watch(0x21FF939, 'W_6c8');
        watch(0x21FFF69, 'W_4e3');

        out.ok = true;
        out.note = 'armed29';
        out.log = globalThis.__L29;
        globalThis.__MAXIDX29 = function () { return maxIdx; };
        globalThis.__SAMPLES29 = samples;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L29;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain29 = function () {
      var a = globalThis.__L29 || [];
      globalThis.__L29 = [];
      return JSON.stringify({
        log: a,
        maxIdx: (globalThis.__MAXIDX29 ? globalThis.__MAXIDX29() : null),
        samples: (globalThis.__SAMPLES29 || [])
      });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
