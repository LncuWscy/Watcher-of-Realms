// 阶段107：跳过委托调用并设置 rax=0 —— 最终绕过 sExt 解析
//
// 阶段106 铁证：CheckForceUpdate（0xFD2832）和 InitGameServer（0xFD2A60）
// 都零命中，客户端稳定循环（cu=1）但 HandleMessage 卡在委托调用。
//
// 反汇编：
//   FD2646 call 0x2a6ce00   ← 委托 Func<StringWrapper,int>.Invoke（卡死）
//   FD264B mov [rbp+0xa8],r12  ← 返回后第一句
//
// 本探针 hook 0xFD2646，直接：
//   rax = 0（委托返回值 int = 0）
//   rip = 0xFD264B（跳过 call，落到返回后）
// 等效于委托正常返回 0（无扩展解析结果）。
//
// 之前 probe96 跳 0xFD2668 是错的（那是委托 null 分支，rax 语义不同）。
(function () {
  function apply(exportsObj) {
    exportsObj.arm107 = function (fixMode) {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L107 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L107.push(o); return o; };

      var FIX = (fixMode === true || fixMode === 'true' || fixMode === 1 || fixMode === '1');
      var ga = null;
      var hit = 0, skipped = 0, initHit = 0, cfuHit = 0;

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        // 委托调用点 0xFD2646
        Interceptor.attach(A(0xFD2646), {
          onEnter: function () {
            hit++;
            var rec = { k: 'SKIP-DELEG', n: hit };
            if (FIX) {
              this.context.rax = ptr(0);          // 委托返回值 int = 0
              this.context.rip = A(0xFD264B);     // 跳到 call 返回后
              skipped++;
              rec.skipped = true;
            }
            if (hit <= 8) L(rec);
          }
        });
        L({ k: 'arm', n: '跳过委托@0xFD2646', rva: '0xfd2646', fix: FIX });

        // CheckForceUpdate 返回观测
        try {
          Interceptor.attach(A(0xFD2832), {
            onEnter: function () {
              cfuHit++;
              var al = this.context.rax.toInt32() & 0xff;
              if (cfuHit <= 8) L({ k: 'CFU-RET', n: cfuHit, al: al });
            }
          });
          L({ k: 'arm', n: 'CFU返回@0xFD2832', rva: '0xfd2832' });
        } catch (e) { L({ k: 'arm-fail', n: 'cfu', e: '' + e }); }

        // InitGameServer 观测
        try {
          Interceptor.attach(A(0xFD2A60), {
            onEnter: function () {
              initHit++;
              if (initHit <= 8) L({ k: 'INIT', n: initHit });
            }
          });
          L({ k: 'arm', n: 'InitGameServer@0xFD2A60', rva: '0xfd2a60' });
        } catch (e) { L({ k: 'arm-fail', n: 'init', e: '' + e }); }

        out.ok = true;
        out.note = 'armed107 ' + (FIX ? 'FIX-ON' : 'OBSERVE-ONLY');
        out.log = globalThis.__L107;
        globalThis.__STAT107 = function () { return { hit: hit, skipped: skipped, initHit: initHit, cfuHit: cfuHit }; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L107;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain107 = function () {
      var a = globalThis.__L107 || [];
      globalThis.__L107 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT107 ? globalThis.__STAT107() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
