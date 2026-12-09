// 阶段191：钉住 OnServerConnected 里的越界数组（0x16D12B3 jae）
//
// 【静态定位（dis_pe 直读）】
//   NetworkReport.OnServerConnected(0x16D11A0)：
//     0x16D1246  call 0x2547F30            取时间戳
//     0x16D124E  cmp ebp, 2 / je           按 ebp 选分支
//     0x16D126E  mov r14, [rsi + 0x10]     ★ r14 = 某集合/表
//     0x16D1282  mov rcx, [rax + 0x18]
//     0x16D1286  mov rax, [rcx + 0xc0]
//     0x16D128D  mov r8,  [rax + 0x78]
//     0x16D1296  mov rcx, r14
//     0x16D1299  call rax                  ★ 虚调用，返回值当索引
//     0x16D129B  test eax,eax / js         负数走 0x16D136F
//     0x16D12A3  mov rdx, [r14 + 0x18]     ★ 数组
//     0x16D12B0  cmp eax, [rdx + 0x18]     ★ 与 Length 比较
//     0x16D12B3  jae 0x16D13DD             ★ 越界 -> ThrowArgumentOutOfRange
//
// 越界条件：eax >= Length。要么数组长度为 0，要么虚调用返回了超出范围的 idx。
//
// 本探针在 0x16D12B0 处读 eax / Length / r14 对象，直接看差值。
(function () {
  function apply(exportsObj) {
    exportsObj.arm191 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L191 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L191.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };
      var c = { chk: 0, oob: 0, inrange: 0 };
      var samples = [];

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 0x16D12B0  cmp eax, [rdx+0x18]
        Interceptor.attach(A(0x16D12B0), {
          onEnter: function () {
            c.chk++;
            var idx = -1, len = -1;
            try { idx = this.context.rax.toInt32(); } catch (e) { idx = -999999; }
            try {
              var rd = this.context.rdx;
              if (rd && !rd.isNull()) len = rd.add(0x18).readS32();
              else len = -1;
            } catch (e) { len = -2; }
            var bad = (idx < 0) || (len < 0) || (idx >= len);
            if (bad) c.oob++; else c.inrange++;

            if (samples.length < 12) {
              samples.push({ idx: idx, len: len, bad: bad });
            }
            if (c.chk <= 8) {
              L({ k: 'IDX-CHECK', n: c.chk, index: idx, length: len,
                outOfRange: bad, tid: tid() });
            }
          }
        });
        L({ k: 'arm', n: 'IDX@0x16D12B0 (cmp eax,[rdx+0x18])' });

        // 同时挂 r14 赋值点，看集合对象
        try {
          Interceptor.attach(A(0x16D126E), {
            onEnter: function () {
              var rsi = this.context.rsi;
              var r14 = null, l10 = -1;
              try { r14 = rsi.add(0x10).readPointer(); } catch (e) {}
              try {
                if (r14 && !r14.isNull()) l10 = r14.add(0x18).readS32();
              } catch (e) {}
              L({ k: 'COLLECT', r14: (r14 && !r14.isNull()) ? r14.toString() : 'NULL',
                len18: l10, ebp: this.context.rbp.toInt32() });
            }
          });
          L({ k: 'arm', n: 'COLLECT@0x16D126E' });
        } catch (e) { L({ k: 'arm-fail', n: 'collect', e: '' + e }); }

        out.ok = true;
        out.note = 'armed191(越界数组直读)';
        out.log = globalThis.__L191;
        globalThis.__STAT191 = function () {
          return { chk: c.chk, oob: c.oob, inrange: c.inrange, samples: samples.slice(0, 12) };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L191;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain191 = function () {
      var a = globalThis.__L191 || [];
      globalThis.__L191 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT191 ? globalThis.__STAT191() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
