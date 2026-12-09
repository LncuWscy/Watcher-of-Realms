// 阶段194：读出越界时的 index 与两个数组长度（0x16D3B5B / 0x16D3B7D）
//
// 【栈铁证（probe193）】
//   GameAssembly+0x16d4162  <- 0x16d415d 就在 OnGameSocketConnect 内
//   GameAssembly+0x8b08a3   Delegate.Invoke
//   GameAssembly+0x21fe422  NetTcpSocket.Update
//   GameAssembly+0x16cd6fd  NetworkManager.Update
//   GameAssembly+0xec70b9   GameInit.Update
//
// 【静态定位（find_jump.py + dis_pe）】
//   0x16D3B47  mov rax, [rsi + 0xd0]      数组 A（8 字节元素）
//   0x16D3B4E  movsxd rcx, [rdi + 0x3c]   ★ index = ctx->[0x3c]
//   0x16D3B5B  cmp ecx, [rax + 0x18]      Array.Length
//   0x16D3B5E  jae 0x16D415B              越界 -> ThrowArgumentOutOfRange
//   0x16D3B68  mov r14, [rax + rcx*8 + 0x20]
//
//   0x16D3B6D  mov rax, [rsi + 0xd8]      数组 B（4 字节元素）
//   0x16D3B7D  cmp ecx, [rax + 0x18]
//   0x16D3B80  jae 0x16D415B
//   0x16D3B8A  mov ebx, [rax + rcx*4 + 0x20]
//
// 结论方向：[rdi+0x3c] 是「线路/服务器索引」，数组 A/B 是线路配置表。
// 服务端只给了 1 条线路，客户端却在用更大的 index 取表 → 越界。
//
// 本探针直读三个值，确认到底哪个超了。
(function () {
  function apply(exportsObj) {
    exportsObj.arm194 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L194 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L194.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };
      var c = { a: 0, badA: 0, badB: 0, b: 0 };
      var samples = [];

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 0x16D3B5B  cmp ecx, [rax+0x18]   （数组 A）
        Interceptor.attach(A(0x16D3B5B), {
          onEnter: function () {
            c.a++;
            var idx = -1, len = -1, arr = null;
            try { idx = this.context.rcx.toInt32(); } catch (e) {}
            try {
              arr = this.context.rax;
              if (arr && !arr.isNull()) len = arr.add(0x18).readS32();
            } catch (e) {}
            var bad = (idx < 0) || (len < 0) || (idx >= len);
            if (bad) c.badA++;
            if (samples.length < 10) {
              samples.push({ arr: 'A', idx: idx, len: len, bad: bad });
            }
            if (c.a <= 6) {
              L({ k: 'ARRAY-A', n: c.a, index: idx, length: len,
                outOfRange: bad, tid: tid() });
            }
          }
        });
        L({ k: 'arm', n: 'A@0x16D3B5B ([rsi+0xd0])' });

        // 0x16D3B7D  cmp ecx, [rax+0x18]   （数组 B）
        try {
          Interceptor.attach(A(0x16D3B7D), {
            onEnter: function () {
              c.b++;
              var idx = -1, len = -1;
              try { idx = this.context.rcx.toInt32(); } catch (e) {}
              try {
                var arr = this.context.rax;
                if (arr && !arr.isNull()) len = arr.add(0x18).readS32();
              } catch (e) {}
              var bad = (idx < 0) || (len < 0) || (idx >= len);
              if (bad) c.badB++;
              if (samples.length < 10) {
                samples.push({ arr: 'B', idx: idx, len: len, bad: bad });
              }
              if (c.b <= 6) {
                L({ k: 'ARRAY-B', n: c.b, index: idx, length: len,
                  outOfRange: bad, tid: tid() });
              }
            }
          });
          L({ k: 'arm', n: 'B@0x16D3B7D ([rsi+0xd8])' });
        } catch (e) { L({ k: 'arm-fail', n: 'b', e: '' + e }); }

        // 记录 index 来源 [rdi+0x3c]
        try {
          Interceptor.attach(A(0x16D3B4E), {
            onEnter: function () {
              var p = this.context.rdi;
              var v = -1;
              try { v = p.add(0x3c).readS32(); } catch (e) {}
              if (c.a <= 6) L({ k: 'INDEX-SRC', n: c.a, ctx_3c: v, tid: tid() });
            }
          });
          L({ k: 'arm', n: 'SRC@0x16D3B4E ([rdi+0x3c])' });
        } catch (e) {}

        out.ok = true;
        out.note = 'armed194(线路表越界直读)';
        out.log = globalThis.__L194;
        globalThis.__STAT194 = function () {
          return { a: c.a, badA: c.badA, b: c.b, badB: c.badB,
                   samples: samples.slice(0, 10) };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L194;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain194 = function () {
      var a = globalThis.__L194 || [];
      globalThis.__L194 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT194 ? globalThis.__STAT194() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
