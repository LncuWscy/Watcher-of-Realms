// 阶段12：直接捕获堆损坏异常的抛出点与调用栈。
//
// 依据：0xc0000374 = STATUS_HEAP_CORRUPTION，由 ntdll 的堆管理器在
// 检测到堆元数据被破坏时抛出。它与其他 SEH 异常一样经 ntdll!RtlRaiseException。
// 因此在其 onEnter 读 ExceptionRecord->ExceptionCode，命中目标码时抓栈，
// 就能拿到「谁把堆写坏」而不是继续猜。
//
// 同时挂一个「探针自检」：Auth 路径的 handler（0xFD0CD0）必须被触发，
// 否则说明地址或挂载时机有问题，本探针的沉默不代表崩溃点在别处。
(function () {
  function apply(exportsObj) {
    exportsObj.arm12 = function () {
      var out = { ok: false, note: '', log: [] };
      var T0 = Date.now();
      globalThis.__L12 = [];
      var L = function (o) { o.t = Date.now() - T0; globalThis.__L12.push(o); return o; };

      try {
        var ga = Process.getModuleByName('GameAssembly.dll');

        // ---------- 1) 探针自检：Auth 路径必须命中 ----------
        // Handler_Login_Auth_SC.HandleMessage (RVA 0xFD0CD0)
        // 该 handler 是 IMessageHandler（非泛型基类），msgid=2 必然经过。
        try {
          Interceptor.attach(ga.base.add(0xFD0CD0), {
            onEnter: function () { L({ k: 'selftest', n: 'AuthHandler', ok: 1 }); }
          });
          L({ k: 'arm', n: 'AuthHandler', rva: '0xFD0CD0' });
        } catch (e) { L({ k: 'err', w: 'auth', e: '' + e }); }

        // ---------- 2) 捕获异常抛出点 ----------
        // RtlRaiseException(EXCEPTION_RECORD*)
        //   [0] UINT32 ExceptionCode
        //   [4] UINT32 ExceptionFlags
        //   [8] PEXCEPTION_RECORD ExceptionRecord
        //   [16] void* ExceptionAddress
        var ntdll = Process.getModuleByName('ntdll.dll');
        var rre = null;
        ntdll.enumerateExports().forEach(function (e) {
          if (e.name === 'RtlRaiseException') rre = e.address;
        });
        if (!rre) { L({ k: 'err', w: 'RtlRaiseException 未找到' }); }
        else {
          L({ k: 'arm', n: 'RtlRaiseException', addr: rre.toString() });
          Interceptor.attach(rre, {
            onEnter: function (args) {
              try {
                var rec = args[0];
                var code = rec.readU32();
                if (code !== 0xc0000374) {
                  // 其它异常（含 C++ 异常 0xe06d7363）只记码，不抓栈
                  globalThis.__OTHER = (globalThis.__OTHER || 0) + 1;
                  if (globalThis.__OTHER <= 5) L({ k: 'exc-other', code: '0x' + code.toString(16) });
                  return;
                }
                // 命中堆损坏：抓完整栈
                var frames = [];
                try {
                  frames = Thread.backtrace(this.context, Backtracer.ACCURATE).slice(0, 24);
                } catch (e1) {
                  try {
                    frames = Thread.backtrace(this.context, Backtracer.FUZZY).slice(0, 24);
                  } catch (e2) { frames = []; }
                }
                var syms = frames.map(function (f) {
                  var mod = '?', off = '?';
                  try {
                    var m = Process.findModuleByAddress(f);
                    if (m) { mod = m.name; off = '0x' + f.sub(m.base).toString(16); }
                  } catch (e) {}
                  var rva = '';
                  try {
                    if (mod === 'GameAssembly.dll') {
                      rva = String(ptr(f).sub(ga.base).toInt32 ? (f.sub(ga.base)).toString(16) : '');
                    }
                  } catch (e) {}
                  return { m: mod, o: off, rva: rva };
                });
                L({ k: 'HEAP_CORRUPT', code: '0xc0000374',
                    addr: rec.add(0x10).readPointer().toString(),
                    frames: syms });
              } catch (e) { L({ k: 'err', w: 'exc', e: '' + e }); }
            }
          });
        }

        // ---------- 3) 备份：kernel32!RaiseException ----------
        try {
          var k32 = Process.getModuleByName('kernel32.dll');
          var re = null;
          k32.enumerateExports().forEach(function (e) {
            if (e.name === 'RaiseException') re = e.address;
          });
          if (re) {
            Interceptor.attach(re, {
              onEnter: function (args) {
                var code = args[0].toInt32() >>> 0;
                if (code === 0xc0000374) L({ k: 'K32_HEAP_CORRUPT', code: '0x' + code.toString(16) });
              }
            });
            L({ k: 'arm', n: 'RaiseException', addr: re.toString() });
          }
        } catch (e) { L({ k: 'err', w: 'k32', e: '' + e }); }

        // ---------- 4) 堆操作打点：只盯 GetBulletin 之后 ----------
        // RtlFreeHeap / RtlAllocateHeap 只记录调用方 RVA，用于对齐崩溃前最后几步。
        ['RtlAllocateHeap', 'RtlFreeHeap', 'RtlReAllocateHeap'].forEach(function (nm) {
          var a = null;
          ntdll.enumerateExports().forEach(function (e) { if (e.name === nm) a = e.address; });
          if (!a) return;
          try {
            Interceptor.attach(a, {
              onEnter: function () {
                if (!globalThis.__PROBE_HEAP) return;
                var ra = 0;
                try { ra = this.returnAddress.sub(ga.base).toInt32(); } catch (e) { return; }
                var arr = globalThis.__HEAPLOG = globalThis.__HEAPLOG || [];
                if (arr.length < 400) arr.push(nm + '@' + (ra >= 0 && ra < 0x8000000
                  ? '0x' + ra.toString(16) : 'ext'));
              }
            });
          } catch (e) {}
        });

        out.ok = true;
        out.note = 'armed12';
        out.log = globalThis.__L12;
        return JSON.stringify(out);
      } catch (e) {
        out.note = 'EXC ' + e;
        out.log = globalThis.__L12;
        return JSON.stringify(out);
      }
    };

    // 开始记录堆操作（收到 GetBulletin_SC 回包后由 Python 侧调用）
    exportsObj.heapOn = function () {
      globalThis.__PROBE_HEAP = true;
      globalThis.__HEAPLOG = [];
      return JSON.stringify({ ok: true });
    };

    exportsObj.drain12 = function () {
      var a = globalThis.__L12 || [];
      globalThis.__L12 = [];
      var h = globalThis.__HEAPLOG || [];
      globalThis.__HEAPLOG = [];
      return JSON.stringify({ log: a, heap: h });
    };
  }
  if (typeof rpc !== 'undefined') {
    rpc.exports = rpc.exports || {};
    apply(rpc.exports);
  }
})();
