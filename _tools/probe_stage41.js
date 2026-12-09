// 阶段41：抓崩溃瞬间的精确 RIP（绕开 getExportByName）
//
// 上一轮失败原因：Module.getExportByName('ntdll.dll','KiUserExceptionDispatcher')
// 在 Frida 里报 "not a function"。但该符号确实存在于导出表。
// 解法：从磁盘 PE 解析出 RVA（0xA0E90），用 ntdll.base + RVA 直接定位。
//
// KiUserExceptionDispatcher 的第一个参数（rcx）就是 EXCEPTION_RECORD*：
//   +0x00 ExceptionCode   (DWORD)
//   +0x08 ExceptionFlags  (DWORD)
//   +0x10 ExceptionAddress(PTR)   ← ★ 崩溃指令地址
//   +0x18 NumberParameters
//
// 注意：0xc0000374 是「延迟检测」的堆损坏。异常地址通常指向 ntdll 内部
// 检测点（RtlpHeapHandleError 之类），而不是真正的写坏指令。
// 但连续多次抓到同一个检测点、并配合调用栈，能定位「谁在那一刻操作堆」。
//
// 同时挂 RtlRaiseException（同样用 RVA 0x51030），双保险。
// 只读。
(function () {
  function apply(exportsObj) {
    var KUD_RVA = 0xA0E90;     // KiUserExceptionDispatcher
    var RRE_RVA = 0x51030;     // RtlRaiseException

    exportsObj.arm41 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L41 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L41.push(o); return o; };

      try {
        var nt = Process.getModuleByName('ntdll.dll');
        var ga = Process.getModuleByName('GameAssembly.dll');
        var tagAny = function (p) {
          try {
            var m = Process.findModuleByAddress(p);
            if (m === null) return p.toString();
            return m.name + '+0x' + p.sub(m.base).toInt32().toString(16);
          } catch (e) { return '?'; }
        };

        // ---- 主：KiUserExceptionDispatcher ----
        var kud = nt.base.add(KUD_RVA);
        L({ k: 'addr', n: 'KiUserExceptionDispatcher', v: kud.toString() });
        Interceptor.attach(kud, {
          onEnter: function (args) {
            try {
              var er = args[0];
              var code = er.add(0x00).readU32();
              var addr = er.add(0x10).readPointer();
              var nparam = er.add(0x18).readU32();
              var rec = {
                k: 'EXC',
                code: '0x' + code.toString(16),
                at: tagAny(addr),
                nparam: nparam
              };
              // 参数数组从 +0x20 开始（前 4 个）
              try {
                var ps = [];
                for (var i = 0; i < Math.min(nparam, 4); i++) {
                  ps.push(er.add(0x20 + i * 8).readPointer().toString());
                }
                rec.params = ps;
              } catch (e) {}
              L(rec);
            } catch (e) { L({ k: 'exc-err', e: '' + e }); }
          }
        });
        L({ k: 'arm', n: 'KiUserExceptionDispatcher', rva: '0x' + KUD_RVA.toString(16) });

        // ---- 辅：RtlRaiseException ----
        var rre = nt.base.add(RRE_RVA);
        Interceptor.attach(rre, {
          onEnter: function (args) {
            try {
              var er = args[0];
              var code = er.add(0x00).readU32();
              var addr = er.add(0x10).readPointer();
              if ((code >>> 0) === 0xc0000374 || (code >>> 0) === 0xc0000005) {
                L({ k: 'RAISE-FATAL', code: '0x' + code.toString(16),
                    at: tagAny(addr) });
              }
            } catch (e) {}
          }
        });
        L({ k: 'arm', n: 'RtlRaiseException', rva: '0x' + RRE_RVA.toString(16) });

        out.ok = true;
        out.note = 'armed41';
        out.log = globalThis.__L41;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L41;
        return JSON.stringify(out);
      }
    };

    exportsObj.drain41 = function () {
      var a = globalThis.__L41 || [];
      globalThis.__L41 = [];
      return JSON.stringify({ log: a });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
