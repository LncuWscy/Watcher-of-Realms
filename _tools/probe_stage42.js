// 阶段42：从 RtlRaiseException 正确读出 EXCEPTION_RECORD.ExceptionAddress
//
// 阶段41 的结果：
//   RAISE-FATAL code=0xc0000374 at=ntdll.dll+0x51030
//   ↑ "at" 读到的是 RtlRaiseException 自身地址，不是崩溃地址。
//
// 原因：args[0] 在该 hook 点拿到的不是 EXCEPTION_RECORD*（Frida 对
// 无符号的 ntdll 内部函数，参数推断可能失败）。
//
// 修正方案（三重保险，全部用 context 寄存器直读）：
//   1) this.context.rcx  —— x64 第一参数
//   2) this.context.rsp  —— 栈顶（RtlRaiseException 的 prologue 未执行前，
//                          返回值在 [rsp]，Shadow space 在 [rsp+8..0x28]）
//   3) this.context.rdx / r8 —— 备份
//
// EXCEPTION_RECORD 布局（winnt.h）：
//   +0x00 ExceptionCode      DWORD
//   +0x04 ExceptionFlags     DWORD
//   +0x08 ExceptionRecord    PTR（嵌套）
//   +0x10 ExceptionAddress   PTR   ★
//   +0x18 NumberParameters   DWORD
//   +0x20 ExceptionInformation[15] ULONG_PTR
//
// 判定有效记录的方法：ExceptionCode 必须是已知异常码（0xc0000374 / 0xc0000005 等），
// 否则说明指针认错了，直接丢弃 —— 不能拿垃圾数据当结论。
// 只读。
(function () {
  function apply(exportsObj) {
    var RRE_RVA = 0x51030;
    var KUD_RVA = 0xA0E90;

    exportsObj.arm42 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L42 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L42.push(o); return o; };

      var tagAny = function (p) {
        try {
          var m = Process.findModuleByAddress(p);
          if (m === null) return p.toString();
          return m.name + '+0x' + p.sub(m.base).toInt32().toString(16);
        } catch (e) { return '?'; }
      };

      // 已知异常码白名单 —— 只信白名单里的值
      var KNOWN = {
        'c0000374': 'HEAP_CORRUPTION',
        'c0000005': 'ACCESS_VIOLATION',
        'c00000fd': 'STACK_OVERFLOW',
        'e06d7363': 'CPP_EXCEPTION',
        'c000001d': 'ILLEGAL_INSTRUCTION',
        'c0000094': 'INT_DIVIDE_BY_ZERO',
        'c0000409': 'STACK_BUFFER_OVERRUN',
        'c0000420': 'ASSERTION_FAILURE'
      };

      var tryRead = function (ptrv, label) {
        try {
          if (ptrv.isNull()) return null;
          var code = ptrv.add(0x00).readU32() >>> 0;
          var hex = code.toString(16);
          if (!KNOWN[hex]) return null;      // 不在白名单 → 认错指针
          var addr = ptrv.add(0x10).readPointer();
          var nparam = ptrv.add(0x18).readU32();
          var rec = {
            k: 'EXC',
            via: label,
            code: '0x' + hex,
            name: KNOWN[hex],
            at: tagAny(addr),
            nparam: nparam
          };
          try {
            var ps = [];
            for (var i = 0; i < Math.min(nparam, 3); i++) {
              ps.push(ptrv.add(0x20 + i * 8).readPointer().toString());
            }
            rec.params = ps;
          } catch (e) {}
          return rec;
        } catch (e) {
          return null;
        }
      };

      try {
        var nt = Process.getModuleByName('ntdll.dll');

        // ---- RtlRaiseException：三路取 EXCEPTION_RECORD* ----
        Interceptor.attach(nt.base.add(RRE_RVA), {
          onEnter: function () {
            var got = null;
            var cands = [];
            try { cands.push(['rcx', this.context.rcx]); } catch (e) {}
            try { cands.push(['rdx', this.context.rdx]); } catch (e) {}
            try { cands.push(['r8', this.context.r8]); } catch (e) {}
            try { cands.push(['r9', this.context.r9]); } catch (e) {}
            // 栈上的 shadow space（x64 调用约定：前 4 个参数也会写进 [rsp+8..0x28]）
            try {
              var sp = this.context.rsp;
              cands.push(['s+8', sp.add(0x08).readPointer()]);
            } catch (e) {}

            for (var i = 0; i < cands.length; i++) {
              var r = tryRead(cands[i][1], cands[i][0]);
              if (r) { got = r; break; }
            }
            if (got) {
              L(got);
            } else {
              L({ k: 'RAISE-norec', cands: cands.map(function (c) {
                try { return c[0] + '=' + c[1].toString(); } catch (e) { return c[0] + '=?'; }
              }) });
            }
          }
        });
        L({ k: 'arm', n: 'RtlRaiseException(白名单校验)', rva: '0x' + RRE_RVA.toString(16) });

        // ---- KiUserExceptionDispatcher 双保险 ----
        Interceptor.attach(nt.base.add(KUD_RVA), {
          onEnter: function () {
            try {
              var r = tryRead(this.context.rcx, 'kud-rcx');
              if (r) { r.k = 'EXC-KUD'; L(r); }
            } catch (e) {}
          }
        });
        L({ k: 'arm', n: 'KiUserExceptionDispatcher', rva: '0x' + KUD_RVA.toString(16) });

        out.ok = true;
        out.note = 'armed42';
        out.log = globalThis.__L42;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L42;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain42 = function () {
      var a = globalThis.__L42 || [];
      globalThis.__L42 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
