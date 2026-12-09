// 阶段95：HandleMessage J→K 段逐指令打点 —— 定位卡死的精确指令
//
// probe93 已证：J(0xFD2609) 命中，K(0xFD2687) 零命中。
// probe94 已证：委托调用 0xFD2646 零命中。
// 执行流卡在 J 和 K 之间。
//
// 反汇编 J→K 段：
//   FD2609 test r14,r14          (J)
//   FD260C je 0xfd32b2           ; r14=null → 异常退出
//   FD2612 mov rcx,[r14+0x148]   ; 读委托
//   FD2619 test rcx,rcx
//   FD261C je 0xfd2668           ; 委托 null → 跳
//   FD261E mov rax,[rbp+0xb8]
//   FD2625 test rax,rax
//   FD2628 je 0xfd32b2
//   FD262E movups xmm0,[rax+0x110]  ; sExt
//   FD2646 call 0x2a6ce00           ; 委托调用
//   FD2668 mov rax,r12
//   FD266B mov rdx,rax
//   FD2672 cmp eax,-9
//   FD2681 jne 0xfd2ab6
//   FD2687 test rax,rax          (K)
//
// 本探针在这些指令打点，读关键寄存器，确定执行流停在哪。
(function () {
  function apply(exportsObj) {
    exportsObj.arm95 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L95 = [];
      var seq = 0;
      var L = function (o) { o.t = Date.now() - T0; o.s = (++seq); globalThis.__L95.push(o); return o; };

      var ga = null;
      var cnt = {};

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        function mk(rva, name, fn) {
          try {
            Interceptor.attach(A(rva), {
              onEnter: function () {
                cnt[name] = (cnt[name] || 0) + 1;
                var rec = { k: 'P', n: name, c: cnt[name] };
                if (fn) { try { fn.call(this, rec); } catch (e) { rec.e = '' + e; } }
                if (cnt[name] <= 4) L(rec);
              }
            });
          } catch (e) { L({ k: 'arm-fail', n: name, e: '' + e }); }
        }

        mk(0xFD2609, 'J-testR14');
        mk(0xFD260C, 'J-jeExit');
        mk(0xFD2612, 'M-movRcx', function (r) { r.r14 = this.context.r14.isNull() ? 'NULL' : this.context.r14.toString(); });
        mk(0xFD2619, 'N-testRcx', function (r) { r.rcx = this.context.rcx.isNull() ? 'NULL' : this.context.rcx.toString(); });
        mk(0xFD261C, 'N-jeSkip', function (r) { r.rcx = this.context.rcx.isNull() ? 'NULL' : this.context.rcx.toString(); });
        mk(0xFD2668, 'O-movRax', function (r) { r.r12 = this.context.r12.toString(); });
        mk(0xFD266B, 'O-movRdx');
        mk(0xFD2672, 'O-cmp');
        mk(0xFD2681, 'O-jne', function (r) { r.rax = this.context.rax.isNull() ? 'NULL' : this.context.rax.toString(); });
        mk(0xFD2687, 'K-testRax', function (r) { r.rax = this.context.rax.isNull() ? 'NULL' : this.context.rax.toString(); });

        L({ k: 'arm', n: 'J→K逐指令打点10点' });

        out.ok = true;
        out.note = 'armed95';
        out.log = globalThis.__L95;
        globalThis.__STAT95 = function () { return cnt; };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L95;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain95 = function () {
      var a = globalThis.__L95 || [];
      globalThis.__L95 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT95 ? globalThis.__STAT95() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
