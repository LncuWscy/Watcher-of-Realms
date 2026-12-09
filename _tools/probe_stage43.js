// 阶段43：只挂 KiUserExceptionDispatcher，只信 rcx，抓崩溃 RIP
//
// 阶段41/42 的教训：
//   * RtlRaiseException 被 C++ 异常高频调用，其参数不是 EXCEPTION_RECORD
//     （白名单校验全部拒绝），**不要再用它**。
//   * KiUserExceptionDispatcher 的 rcx 一定是合法的 EXCEPTION_RECORD*，
//     不需要白名单，但它是「用户态异常派发」的总入口，任何被 catch 的异常
//     也会经过 —— 所以要按 ExceptionCode 过滤，只关心致命码。
//
// 本探针：
//   1) 只挂 KiUserExceptionDispatcher（RVA 0xA0E90）
//   2) 只记录 code ∈ {0xc0000374, 0xc0000005, 0xc00000fd, 0xc0000409}
//   3) 记录 ExceptionAddress（+0x10）与调用栈（Thread.backtrace）
//   4) 不做任何白名单外的过滤，保证不丢事件
//
// 只读，不改内存。
(function () {
  function apply(exportsObj) {
    var KUD_RVA = 0xA0E90;

    exportsObj.arm43 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L43 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L43.push(o); return o; };

      var tagAny = function (p) {
        try {
          var m = Process.findModuleByAddress(p);
          if (m === null) return p.toString();
          return m.name + '+0x' + p.sub(m.base).toInt32().toString(16);
        } catch (e) { return '?'; }
      };

      var FATAL = { 'c0000374': 1, 'c0000005': 1, 'c00000fd': 1, 'c0000409': 1 };
      var seq = 0;

      try {
        var nt = Process.getModuleByName('ntdll.dll');
        var kud = nt.base.add(KUD_RVA);

        Interceptor.attach(kud, {
          onEnter: function (args) {
            try {
              var er = this.context.rcx;       // 只信 rcx
              if (er.isNull()) return;
              var code = er.add(0x00).readU32() >>> 0;
              var hex = code.toString(16);
              if (!FATAL[hex]) return;         // 只关心致命码

              seq++;
              var addr = er.add(0x10).readPointer();
              var nparam = er.add(0x18).readU32();
              var rec = {
                k: 'FATAL',
                n: seq,
                code: '0x' + hex,
                at: tagAny(addr),
                addrRaw: addr.toString(),
                nparam: nparam
              };
              // 异常参数（读/写地址等）
              try {
                var ps = [];
                var lim = Math.min(nparam, 3);
                for (var i = 0; i < lim; i++) {
                  ps.push(er.add(0x20 + i * 8).readPointer().toString());
                }
                rec.params = ps;
              } catch (e) {}
              // 调用栈（这是关键：谁在那一刻操作堆）
              try {
                rec.bt = Thread.backtrace(this.context, Backtracer.FUZZY)
                  .slice(0, 12).map(tagAny);
              } catch (e) { rec.btErr = '' + e; }
              L(rec);
            } catch (e) {
              L({ k: 'kud-err', e: '' + e });
            }
          }
        });
        L({ k: 'arm', n: 'KiUserExceptionDispatcher(仅致命码)', rva: '0x' + KUD_RVA.toString(16) });

        out.ok = true;
        out.note = 'armed43';
        out.log = globalThis.__L43;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L43;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain43 = function () {
      var a = globalThis.__L43 || [];
      globalThis.__L43 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== "undefined") {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
