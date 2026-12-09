// 阶段119：尾调用目标抓取（修正 hook 点）—— 0x2E175A 不可 hook，改在 0x2E1741 读 rax
//
// 阶段118 教训：Frida 明确报错
//   "unable to intercept function at 0x...2E175A; please file a bug"
//   => 0x2E175A（jmp rax）本身是不可插桩点，tail=0 是工具限制，不是真实行为。
//   这类「探针自身失败」必须与「目标行为」严格区分，否则又会得出错误结论。
//
// 改在尾调用构造完成之后、寄存器恢复之前读 rax：
//   0x2E1731  mov rax, [rsi+0x30]
//   0x2E1735  mov r8,  [rax]
//   0x2E1738  mov rax, [r8]        ; ★ 此时 rax 已是最终跳转目标
//   0x2E173B  mov rdx, rdi
//   0x2E173E  mov rcx, r9
//   0x2E1741  lea r11, [rsp+0x90]  ; ★ hook 这里，rax 已定且不会被再改
//   0x2E1749~0x2E1759 恢复寄存器
//   0x2E175A  jmp rax
//
// 本探针只挂 2 点，相距 0x1E1 字节：
//   FN    0x2E1560  入口（对照，已验证可挂）
//   TGT   0x2E1741  尾调用目标读取
// 另加 1 点：0x2E175D 异常抛桩（若走异常分支说明尾调用前置的 null 检查失败）
(function () {
  function apply(exportsObj) {
    exportsObj.arm119 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L119 = [];
      var seq = 0;
      var L = function (o) {
        o.t = Date.now() - T0; o.s = (++seq);
        globalThis.__L119.push(o); return o;
      };
      var tid = function () { try { return Process.getCurrentThreadId(); } catch (e) { return 0; } };

      var ga = null;
      var c = { fn: 0, fnOut: 0, tgt: 0, exc: 0 };
      var tgtList = [];

      try {
        ga = Process.getModuleByName('GameAssembly.dll');
        var A = function (r) { return ga.base.add(r); };

        try {
          Interceptor.attach(A(0x2E1560), {
            onEnter: function () { c.fn++; if (c.fn <= 5) L({ k: 'FN-IN', n: c.fn, tid: tid() }); },
            onLeave: function () { c.fnOut++; if (c.fnOut <= 5) L({ k: 'FN-OUT', n: c.fnOut, tid: tid() }); }
          });
          L({ k: 'arm', n: 'FN@0x2E1560' });
        } catch (e) { L({ k: 'arm-fail', n: 'fn', e: '' + e }); }

        try {
          Interceptor.attach(A(0x2E1741), {
            onEnter: function () {
              c.tgt++;
              var t = this.context.rax;
              var rva = '?';
              try {
                if (!t.isNull()) rva = '0x' + t.sub(ga.base).toInt32().toString(16).toUpperCase();
              } catch (e) { rva = 'ERR'; }
              if (tgtList.length < 16) tgtList.push(rva);
              if (c.tgt <= 8) L({ k: 'TGT', n: c.tgt, tgt: t.toString(), rva: rva,
                rsi: this.context.rsi.toString(), r9: this.context.r9.toString(), tid: tid() });
            }
          });
          L({ k: 'arm', n: '尾目标读取@0x2E1741' });
        } catch (e) { L({ k: 'arm-fail', n: 'tgt', e: '' + e }); }

        try {
          Interceptor.attach(A(0x2E175D), {
            onEnter: function () { c.exc++; if (c.exc <= 5) L({ k: 'TAIL-EXC', n: c.exc, tid: tid() }); }
          });
          L({ k: 'arm', n: '尾异常桩@0x2E175D' });
        } catch (e) { L({ k: 'arm-fail', n: 'exc', e: '' + e }); }

        out.ok = true;
        out.note = 'armed119(修正尾目标)';
        out.log = globalThis.__L119;
        globalThis.__STAT119 = function () {
          return { fn: c.fn, fnOut: c.fnOut, tgt: c.tgt, exc: c.exc, targets: tgtList };
        };
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L119;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain119 = function () {
      var a = globalThis.__L119 || [];
      globalThis.__L119 = [];
      return JSON.stringify({ log: a, stat: globalThis.__STAT119 ? globalThis.__STAT119() : null });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
